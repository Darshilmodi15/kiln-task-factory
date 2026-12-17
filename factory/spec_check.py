"""Second-model spec sufficiency check with forgiving edit-harness retries.

Asks an independent model (`solver` role in config.toml) to implement the task using ONLY
instruction.md and unmodified source files (never reference.patch or tests). Runs the task's
own verifier in Docker.

When an edit block fails to parse or its target isn't found verbatim, feeds back the exact
error plus the real source file excerpt and allows up to `solver_max_harness_retries` retries.
These are logged as `harness_retries` (separate from instruction repairs) and every failure is
explicitly classified as `edits_not_applied`, `edits_applied_tests_failed`, or `unreproduced`.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
import uuid
from pathlib import Path

from .blocks import parse_solver_blocks
from .config import Config
from .harbor import _env, docker_bind_path
from .llm import CacheMiss, LLMClient
from .package import REPO_DIR, base_image
from .repo_map import read_source_context

SOLVER_SYSTEM = """You are an independent Python developer implementing a feature in pallets/click.
You are given ONLY the feature specification (instruction.md) and the current unmodified click source code.

Rules:
- Only edit files under src/click/.
- Each `<<<TARGET` block MUST be copied verbatim and uniquely from the `# RELEVANT SOURCE FILES` shown below (include 2-4 unchanged context lines).
- CRITICAL click rule: do NOT add new top-level stdlib imports (like `import json`) to `src/click/*.py`; import extra stdlib modules lazily inside functions/methods.

Output using ONLY these exact plain-text markers (NO JSON, NO outer markdown fences):

===NOTES===
brief summary of your implementation
===EDIT: src/click/<file>.py===
<<<TARGET
exact verbatim lines copied from the source above
===REPLACEMENT
new replacement lines
>>>END_EDIT
===END===

Repeat `===EDIT: ...===` blocks if you need multiple edits."""


def extract_json(text: str) -> dict:
    """Extract the first JSON object from an LLM response (handles <think>, fences, trailing commas)."""
    s = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, flags=re.S)
    if m:
        s = m.group(1)
    else:
        start = s.find("{")
        end = s.rfind("}")
        if start != -1 and end != -1 and end > start:
            s = s[start : end + 1]
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        cleaned = re.sub(r",(\s*[}\]])", r"\1", s)
        return json.loads(cleaned)


def _guess_target_files(instruction: str, task_dir: Path) -> list[str]:
    """Identify source files mentioned in instruction.md or implied by symbols (never peeking at reference.patch)."""
    found: set[str] = set(re.findall(r"src/click/[a-zA-Z0-9_]+\.py", instruction))
    meta = tomllib.loads((task_dir / "task.toml").read_text()).get("metadata", {})
    mod = meta.get("module", "")
    mod_to_file = {
        "context": "src/click/core.py",
        "commands": "src/click/core.py",
        "options": "src/click/core.py",
        "types": "src/click/types.py",
        "formatting": "src/click/formatting.py",
        "shell_completion": "src/click/shell_completion.py",
        "testing": "src/click/testing.py",
        "parser": "src/click/parser.py",
        "decorators": "src/click/decorators.py",
        "exceptions": "src/click/exceptions.py",
        "termui": "src/click/termui.py",
        "utils": "src/click/utils.py",
        "globals": "src/click/globals.py",
    }
    if not found and mod in mod_to_file:
        found.add(mod_to_file[mod])
        if re.search(r"\b(?:click\.)?(?:Group|Command|CommandCollection|Context|Option|Argument|Parameter)\b", instruction):
            found.add("src/click/core.py")
    if mod == "decorators" and re.search(r"\b(?:click\.)?(?:group|command|option|argument)\b", instruction):
        found.add("src/click/decorators.py")
    if not found:
        return ["src/click/core.py", "src/click/utils.py"]
    return sorted(found)


def _infer_area_hint(instruction: str, module_hint: str, target_files: list[str] | None = None) -> str:
    """Infer core.py area slice (commands/context/options) only when src/click/core.py is targeted."""
    if target_files and "src/click/core.py" not in target_files:
        return module_hint
    if module_hint in ("context", "commands", "options"):
        return module_hint
    if re.search(r"\b(?:Group|Command|CommandCollection)\b", instruction):
        return "commands"
    if re.search(r"\bContext\b", instruction):
        return "context"
    if re.search(r"\b(?:Option|Argument|Parameter)\b", instruction):
        return "options"
    return module_hint


def apply_edits_to_patch(
    repo_dir: Path,
    base_commit: str,
    edits: list[dict],
    work_root: Path | None = None,
) -> tuple[str | None, str | None]:
    """Apply search/replace edits against a clean temp copy at base_commit and return git diff."""
    if not edits:
        return None, "model returned empty edits list"
    tmp = (work_root or (repo_dir.parent / "build")) / f"_tmp_patch_{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)

    touched: set[str] = set()
    for e in edits:
        rel = e.get("file", "")
        if not rel.startswith("src/click/") or ".." in rel:
            return None, f"disallowed edit path: {rel!r}"
        if rel not in touched:
            blob = subprocess.run(
                ["git", "show", f"{base_commit}:{rel}"],
                cwd=repo_dir, capture_output=True, text=True,
            )
            if blob.returncode != 0:
                return None, f"file does not exist at base commit: {rel}"
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(blob.stdout, encoding="utf-8")
            touched.add(rel)

    subprocess.run(["git", "add", "-A"], cwd=tmp, check=True)
    subprocess.run(
        ["git", "-c", "user.name=factory", "-c", "user.email=f@local", "commit", "-q", "-m", "base"],
        cwd=tmp, check=True,
    )

    for idx, e in enumerate(edits):
        rel = e["file"]
        target = e.get("target", "")
        replacement = e.get("replacement", "")
        p = tmp / rel
        content = p.read_text(encoding="utf-8")
        count = content.count(target) if target else 0
        if count == 1:
            p.write_text(content.replace(target, replacement, 1), encoding="utf-8")
            continue
        if count > 1:
            return None, f"edit #{idx + 1} target matched {count} times in {rel} (not unique)"
        # Deterministic fallback: match exact line sequence ignoring trailing spaces
        c_lines = content.splitlines(keepends=True)
        t_lines = [ln.rstrip() for ln in target.splitlines()]
        if t_lines:
            hits = [
                i for i in range(len(c_lines) - len(t_lines) + 1)
                if [c_lines[i + j].rstrip() for j in range(len(t_lines))] == t_lines
            ]
            if len(hits) == 1:
                i = hits[0]
                rep_str = replacement + ("\n" if replacement and not replacement.endswith("\n") else "")
                new_content = "".join(c_lines[:i]) + rep_str + "".join(c_lines[i + len(t_lines) :])
                p.write_text(new_content, encoding="utf-8")
                continue
        return None, f"edit #{idx + 1} target not found verbatim in {rel}"

    diff = subprocess.run(["git", "diff"], cwd=tmp, capture_output=True, text=True, check=True).stdout
    shutil.rmtree(tmp, ignore_errors=True)
    if not diff.strip():
        return None, "edits produced an empty diff"
    return diff, None


def _file_excerpt_for_retry(
    repo_dir: Path, base_commit: str, failed_file: str, err_msg: str, failed_edits: list[dict], max_chars: int = 11000
) -> str:
    """Return the actual unmodified text of the file whose edit target failed, focused around failed targets."""
    blob = subprocess.run(
        ["git", "show", f"{base_commit}:{failed_file}"],
        cwd=repo_dir, capture_output=True, text=True,
    )
    if blob.returncode != 0:
        return ""
    text = blob.stdout
    if len(text) <= max_chars:
        return f"### ACTUAL FILE: {failed_file}\n```python\n{text}\n```"
    lines = text.splitlines()
    # Find lines matching non-trivial tokens from the failed target so the solver sees the exact real lines
    keywords: list[str] = []
    for e in failed_edits:
        if e.get("file") == failed_file:
            for ln in e.get("target", "").splitlines():
                m = re.search(r"\b(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", ln)
                if m:
                    keywords.append(m.group(1))
    windows: list[tuple[int, int]] = []
    for kw in keywords[:4]:
        rx = re.compile(rf"\b(?:def|class)\s+{re.escape(kw)}\b")
        for idx, ln in enumerate(lines):
            if rx.search(ln):
                windows.append((max(0, idx - 5), min(len(lines), idx + 90)))
                break
    if not windows:
        # Show head + tail
        half = max_chars // 2
        return (
            f"### ACTUAL FILE (head+tail): {failed_file}\n```python\n"
            + text[:half]
            + "\n# ... (middle omitted) ...\n"
            + text[-half:]
            + "\n```"
        )
    parts = []
    used = 0
    for s, e in sorted(set(windows)):
        chunk = f"# --- {failed_file} L{s + 1}-L{e} ---\n" + "\n".join(lines[s:e])
        if used + len(chunk) > max_chars:
            chunk = chunk[: max(1000, max_chars - used)]
        parts.append(chunk)
        used += len(chunk)
        if used >= max_chars:
            break
    return f"### ACTUAL EXCERPTS FROM {failed_file}\n```python\n" + "\n\n".join(parts) + "\n```"


def run_spec_check(
    task_dir: Path, cfg: Config, client: LLMClient, *, role: str = "solver"
) -> tuple[bool, bool, str, dict]:
    """Run independent solver check with up to `solver_max_harness_retries` edit-format retries.

    Returns (passed, flagged, reason, details).
    Note: `passed` is ALWAYS True because failures are flagged for review, not auto-rejected.
    """
    instruction = (task_dir / "instruction.md").read_text(encoding="utf-8")
    meta = tomllib.loads((task_dir / "task.toml").read_text()).get("metadata", {})
    target_files = _guess_target_files(instruction, task_dir)
    local_repo = cfg.root / cfg.repo["local_path"]
    solver_role = cfg.llm.roles[role]
    is_large_ctx = (
        solver_role.provider in ("gemini", "anthropic", "bedrock_converse")
        or "bedrock" in (solver_role.base_url or "")
    )
    if is_large_ctx:
        ctx_budget = 42000
    else:
        # Stay strictly below Groq 8,000 TPM ceiling: prompt + instruction + max_output_tokens < 7,000
        ctx_budget = max(3500, min(9500, 14000 - len(instruction)))
    area_hint = _infer_area_hint(instruction, meta.get("module", ""), target_files)
    src_ctx = read_source_context(
        local_repo,
        target_files,
        module_hint=area_hint,
        symbol_hint=instruction if "src/click/core.py" in target_files else instruction[:2000],
        max_chars=ctx_budget,
    )

    base_prompt = (
        "Implement the following feature specification cleanly in pallets/click.\n\n"
        f"# SPECIFICATION (instruction.md)\n{instruction}\n\n"
        f"# RELEVANT SOURCE FILES\n{src_ctx}\n"
    )

    max_harness_retries = cfg.gates.solver_max_harness_retries
    harness_retries: list[dict] = []
    details: dict = {
        "solver_provider": solver_role.provider,
        "solver_model": solver_role.model,
        "files_shown": target_files,
        "solver_reward": 0.0,
        "flagged": False,
        "failure_classification": None,
        "harness_retry_count": 0,
        "harness_retries": harness_retries,
    }

    patch: str | None = None
    solver_notes = ""
    last_err = ""
    last_edits: list[dict] = []

    for attempt in range(max_harness_retries + 1):
        if attempt == 0:
            prompt = base_prompt
        else:
            # Feed back the exact apply/parse error plus the real unmodified file excerpt
            m_file = re.search(r"(src/click/[a-zA-Z0-9_]+\.py)", last_err)
            failed_file = m_file.group(1) if m_file else target_files[0]
            retry_budget = 30000 if is_large_ctx else max(3500, min(8000, 12500 - len(instruction)))
            excerpt = _file_excerpt_for_retry(
                local_repo, cfg.repo["commit"], failed_file, last_err, last_edits, max_chars=retry_budget
            )
            uniq_note = (
                "IMPORTANT: One of your <<<TARGET blocks matched multiple times. Include 8-12 surrounding lines "
                "including the enclosing `class ...:` or method header so every <<<TARGET matches EXACTLY ONCE.\n"
                if "not unique" in last_err
                else ""
            )
            prompt = (
                "Your previous edit response could not be applied cleanly by the harness.\n"
                f"Harness error: {last_err}\n\n"
                f"{uniq_note}"
                "Re-output the COMPLETE set of edits using ONLY the exact markers:\n"
                "===NOTES===\n...\n===EDIT: src/click/<file>.py===\n<<<TARGET\n...\n"
                "===REPLACEMENT\n...\n>>>END_EDIT\n===END===\n"
                "Copy every <<<TARGET block VERBATIM from the actual file text below.\n\n"
                f"# SPECIFICATION (instruction.md)\n{instruction}\n\n"
                f"{excerpt or src_ctx}\n"
            )

        try:
            raw = client.complete(role, prompt, system=SOLVER_SYSTEM)
        except CacheMiss as e:
            details["flagged"] = True
            details["failure_classification"] = "unreproduced"
            details["error"] = f"replay cache miss: {e}"
            details["harness_retry_count"] = len(harness_retries)
            return True, True, f"UNREPRODUCED (replay cache miss): {e}", details
        except Exception as e:  # noqa: BLE001
            last_err = f"solver call failed: {e}"
            if attempt < max_harness_retries:
                harness_retries.append({"retry": attempt + 1, "error": last_err})
                continue
            details["flagged"] = True
            details["failure_classification"] = "edits_not_applied"
            details["error"] = last_err
            details["harness_retry_count"] = len(harness_retries)
            return True, True, f"FLAGGED [edits_not_applied]: {last_err}", details

        solver_notes, edits = parse_solver_blocks(raw)
        if not edits:
            try:
                parsed = extract_json(raw)
                edits = parsed.get("edits", [])
                solver_notes = parsed.get("notes", "")
            except Exception as e:  # noqa: BLE001
                last_err = f"solver output had no valid ===EDIT=== blocks ({e})"
                last_edits = []
                if attempt < max_harness_retries:
                    harness_retries.append({"retry": attempt + 1, "error": last_err})
                    continue
                details["flagged"] = True
                details["failure_classification"] = "edits_not_applied"
                details["error"] = last_err
                details["harness_retry_count"] = len(harness_retries)
                return True, True, f"FLAGGED [edits_not_applied]: {last_err}", details

        last_edits = edits
        patch, err = apply_edits_to_patch(local_repo, cfg.repo["commit"], edits, work_root=cfg.build_dir)
        if err or not patch:
            last_err = f"solver edits failed to apply: {err}"
            if attempt < max_harness_retries:
                harness_retries.append({"retry": attempt + 1, "error": last_err})
                continue
            details["flagged"] = True
            details["failure_classification"] = "edits_not_applied"
            details["error"] = last_err
            details["harness_retry_count"] = len(harness_retries)
            return True, True, f"FLAGGED [edits_not_applied]: {last_err}", details

        # Patch applied cleanly!
        last_err = ""
        break

    details["harness_retry_count"] = len(harness_retries)

    out = cfg.build_dir / "spec_check" / task_dir.name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "solver.patch").write_text(patch or "", encoding="utf-8")

    image = base_image(task_dir, cfg)
    script = f"""
set -u
mkdir -p /logs/verifier
cd {REPO_DIR}
git apply --whitespace=nowarn /logs/verifier/solver.patch > /logs/verifier/apply.txt 2>&1
if [ $? -ne 0 ]; then
  echo 0.0 > /logs/verifier/reward.txt
  exit 0
fi
bash /tests/test.sh
"""
    subprocess.run(
        [
            "docker", "run", "--rm", "--network", "none",
            "-v", f"{docker_bind_path(task_dir / 'tests')}:/tests:ro",
            "-v", f"{docker_bind_path(out)}:/logs/verifier",
            image, "bash", "-c", script,
        ],
        env=_env(), capture_output=True, text=True,
    )

    rew_file = out / "reward.txt"
    grade_file = out / "grade.json"
    reward = float(rew_file.read_text().strip()) if rew_file.exists() else 0.0
    grade = json.loads(grade_file.read_text()) if grade_file.exists() else None
    details["solver_reward"] = reward
    details["grade"] = grade
    details["solver_notes"] = solver_notes[:300]

    retry_note = f" (after {len(harness_retries)} harness retries)" if harness_retries else ""
    if reward >= 1.0:
        details["flagged"] = False
        details["failure_classification"] = "passed"
        return True, False, f"PASS: independent solver ({solver_role.model}) scored 1.0{retry_note}", details

    details["flagged"] = True
    details["failure_classification"] = "edits_applied_tests_failed"
    f2p_info = ""
    if grade:
        f2p = grade["fail_to_pass"]
        p2p = grade["pass_to_pass"]
        f2p_info = f" (f2p={f2p['passed']}/{f2p['total']}, p2p_failed={len(p2p['failed'])})"
    return (
        True,
        True,
        f"FLAGGED [edits_applied_tests_failed]: independent solver ({solver_role.model}) scored {reward}{f2p_info}{retry_note}",
        details,
    )
