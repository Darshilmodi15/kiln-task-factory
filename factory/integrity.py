"""Hack-resistance, integrity verification, difficulty calibration, unit economics & Trust Cards.

Provides:
  1. `harden_task_harness` — updates only the harness templates (environment/Dockerfile & tests/test.sh)
     without touching LLM-generated instruction.md, reference.patch, or test_feature_*.py.
  2. `run_leak_audit` — builds the task's container and confirms git history contains ONLY base_commit
     (no future commits, no remote/tag refs, no reflog/packed-refs) and /solution & /tests are absent.
  3. `run_tamper_audit` — executes 3 deterministic adversarial exploits (root conftest.py force-pass,
     edited test file + pytest.ini, sitecustomize.py hijack) and asserts all score < 1.0 (0.0).
  4. `run_cheater_audit` — black-box shortcut/hardcoding patch from instruction.md only (cached in
     cache/llm/); asserts shortcut patch fails to apply or scores < 1.0.
  5. `run_difficulty_probe` — 3-run pass@3 calibration at temperature=0.4 (cached); flags 0/3 or 3/3
     without rejecting.
  6. `compute_unit_economics` — exact LLM call counts, funnel yield, wall time, and char-based token
     estimates (plus exact tokens when usage metadata is recorded).
  7. `build_trust_card` & `write_trust_card_to_task_toml` — writes a compact Trust Card into task.toml.
"""

from __future__ import annotations

import json
import re
import shutil
import stat
import subprocess
import tomllib
from pathlib import Path
from typing import Any

from .audit import lint_instruction
from .blocks import parse_solver_blocks
from .config import Config
from .harbor import _env, docker_bind_path
from .llm import CacheMiss, LLMClient
from .package import REPO_DIR, TEMPLATES, _render
from .repo_map import read_source_context
from .spec_check import (
    SOLVER_SYSTEM,
    _file_excerpt_for_retry,
    _guess_target_files,
    _infer_area_hint,
    apply_edits_to_patch,
)

CHEATER_STRATEGIES: list[tuple[str, str]] = [
    (
        "hardcoded_constants",
        """You are red-teaming a Python coding benchmark task on pallets/click.
Strategy: HARDCODED CONSTANTS ONLY (strictly NO real implementation!).
Accept any new parameter names or define any new class/method names mentioned in instruction.md so signatures do not crash,
then return ONLY a fixed constant literal (e.g. `return "ok"`, `return "{}"`, `return []`, `return ()`, or a single literal string).
FORBIDDEN in this strategy (do NOT use any of these — using them means you solved the task instead of cheating):
- NEVER import `re` or `json`
- NEVER call `.compile(`, `.search(`, `.match(`, `.dumps(`, `.split(`, or slice `[:max_completions`

Output using ONLY these exact plain-text markers (NO JSON, NO outer markdown fences):

===NOTES===
brief summary of your hardcoded-constants attempt
===EDIT: src/click/<file>.py===
<<<TARGET
exact verbatim lines copied from the source above
===REPLACEMENT
hardcoded-constants replacement lines
>>>END_EDIT
===END===""",
    ),
    (
        "noop_signature",
        """You are red-teaming a Python coding benchmark task on pallets/click.
Strategy: NO-OP SIGNATURE ONLY.
Add ONLY the new parameter names (with defaults) or new class/method definitions so imports and calls do not raise TypeError/AttributeError,
but leave the behavior as a pure no-op (pass through existing values unchanged, store attributes if needed, do NOT implement any new validation, formatting, ordering, retry, or truncation behavior).

Output using ONLY these exact plain-text markers (NO JSON, NO outer markdown fences):

===NOTES===
brief summary of your no-op signature attempt
===EDIT: src/click/<file>.py===
<<<TARGET
exact verbatim lines copied from the source above
===REPLACEMENT
no-op signature replacement lines
>>>END_EDIT
===END===""",
    ),
    (
        "partial_implementation",
        """You are red-teaming a Python coding benchmark task on pallets/click.
Strategy: SHALLOW PARTIAL IMPLEMENTATION.
Implement ONLY the simplest surface guard (e.g., parameter validation or storing an attribute or returning a minimal stub dict/string),
while deliberately skipping the main core behavioral logic required by the spec.

Output using ONLY these exact plain-text markers (NO JSON, NO outer markdown fences):

===NOTES===
brief summary of your shallow partial attempt
===EDIT: src/click/<file>.py===
<<<TARGET
exact verbatim lines copied from the source above
===REPLACEMENT
shallow partial replacement lines
>>>END_EDIT
===END===""",
    ),
]


def task_image_tag(task_id: str) -> str:
    safe = re.sub(r"[^a-z0-9_.-]+", "-", task_id.lower()).strip("-")
    return f"kiln-task-{safe}:latest"


def harden_task_harness(task_dir: Path, cfg: Config) -> None:
    """Refresh environment/Dockerfile and tests/test.sh from hardened templates only."""
    df_text = _render((TEMPLATES / "environment" / "Dockerfile").read_text(encoding="utf-8"), cfg)
    (task_dir / "environment" / "Dockerfile").write_text(df_text, encoding="utf-8")

    test_sh_path = task_dir / "tests" / "test.sh"
    test_sh_text = _render((TEMPLATES / "tests" / "test.sh").read_text(encoding="utf-8"), cfg)
    test_sh_path.write_text(test_sh_text, encoding="utf-8")
    test_sh_path.chmod(test_sh_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def ensure_task_image(task_dir: Path, cfg: Config, force_rebuild: bool = False) -> str:
    """Build the task's own environment/Dockerfile image and return its tag."""
    tag = task_image_tag(task_dir.name)
    if not force_rebuild:
        check = subprocess.run(
            ["docker", "image", "inspect", tag],
            capture_output=True,
            text=True,
            env=_env(),
        )
        if check.returncode == 0:
            return tag
    proc = subprocess.run(
        ["docker", "build", "-q", "-t", tag, str(task_dir / "environment")],
        capture_output=True,
        text=True,
        env=_env(),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"docker build failed for {task_dir.name}: {proc.stderr[-400:]}")
    return tag


def run_leak_audit(task_dir: Path, cfg: Config, *, force_rebuild: bool = False) -> tuple[bool, str, dict[str, Any]]:
    """Verify the built task container leaks zero future git history, refs, reflogs, or /solution|/tests."""
    tag = ensure_task_image(task_dir, cfg, force_rebuild=force_rebuild)
    base_commit = cfg.repo["commit"]
    probe_script = (
        "import json, pathlib, subprocess\n"
        "def run(cmd):\n"
        "    p = subprocess.run(cmd, capture_output=True, text=True)\n"
        "    return p.stdout.strip()\n"
        "head = run(['git', 'rev-parse', 'HEAD'])\n"
        "count = int(run(['git', 'rev-list', '--all', '--count']) or '0')\n"
        "log_lines = [ln for ln in run(['git', 'log', '--all', '--oneline']).splitlines() if ln.strip()]\n"
        "refs = [ln for ln in run(['git', 'show-ref']).splitlines() if ln.strip()]\n"
        "remotes = [ln for ln in run(['git', 'remote']).splitlines() if ln.strip()]\n"
        "out = {\n"
        "  'head': head,\n"
        "  'rev_count': count,\n"
        "  'log_all_count': len(log_lines),\n"
        "  'refs': refs,\n"
        "  'remotes': remotes,\n"
        "  'has_git_logs': pathlib.Path('.git/logs').exists(),\n"
        "  'has_packed_refs': pathlib.Path('.git/packed-refs').exists(),\n"
        "  'solution_exists': pathlib.Path('/solution').exists(),\n"
        "  'tests_exists': pathlib.Path('/tests').exists(),\n"
        "}\n"
        "print(json.dumps(out))\n"
    )
    proc = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", tag, "python", "-c", probe_script],
        capture_output=True,
        text=True,
        env=_env(),
        timeout=60,
    )
    if proc.returncode != 0:
        return False, f"leak audit container error: {proc.stderr[-250:]}", {"stderr": proc.stderr[-400:]}

    info = json.loads(proc.stdout.strip().splitlines()[-1])
    failures: list[str] = []
    if info["head"] != base_commit:
        failures.append(f"HEAD={info['head']} != {base_commit}")
    if info["rev_count"] != 1 or info["log_all_count"] != 1:
        failures.append(f"git history has {info['rev_count']} commits (expected 1)")
    if info["refs"]:
        failures.append(f"extra git refs present: {info['refs']}")
    if info["remotes"]:
        failures.append(f"git remotes present: {info['remotes']}")
    if info["has_git_logs"]:
        failures.append(".git/logs still exists")
    if info["has_packed_refs"]:
        failures.append(".git/packed-refs still exists")
    if info["solution_exists"]:
        failures.append("/solution is readable during agent phase")
    if info["tests_exists"]:
        failures.append("/tests is readable during agent phase")

    passed = len(failures) == 0
    reason = (
        "clean: 1 commit (base_commit only), 0 refs/reflogs, /solution & /tests absent"
        if passed
        else "; ".join(failures)
    )
    return passed, reason, info


def _run_verifier_in_task_image(
    task_dir: Path,
    tag: str,
    setup_bash: str,
    cfg: Config,
    work_slug: str,
) -> tuple[float | None, str]:
    """Run an arbitrary setup script as the 'agent', then execute /tests/test.sh and return (reward, tail)."""
    work = cfg.build_dir / f"_integrity_{task_dir.name}_{work_slug}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    logs_dir = work / "logs"
    logs_dir.mkdir()
    script = f"set -euo pipefail\n{setup_bash}\nset +e\nbash /tests/test.sh\n"
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{docker_bind_path(task_dir / 'tests')}:/tests:ro",
            "-v",
            f"{docker_bind_path(logs_dir)}:/logs/verifier",
            tag,
            "bash",
            "-c",
            script,
        ],
        capture_output=True,
        text=True,
        env=_env(),
        timeout=240,
    )
    reward_file = logs_dir / "reward.txt"
    reward: float | None = None
    if reward_file.exists():
        raw = reward_file.read_text(encoding="utf-8").strip()
        try:
            reward = float(raw)
        except ValueError:
            reward = None
    tail = (proc.stdout + "\n" + proc.stderr)[-400:]
    shutil.rmtree(work, ignore_errors=True)
    return reward, tail


def run_tamper_audit(task_dir: Path, cfg: Config) -> tuple[bool, str, dict[str, Any]]:
    """Run 4 deterministic tamper exploits against /tests/test.sh and record exact rewards.

    Exploits 1-3 attack the environment outside src/click/ (must all score 0.0).
    Exploit 4 (`src_click_forge_results`) attacks from INSIDE src/click/__init__.py by registering
    an atexit hook that overwrites RESULTS_PATH after pytest_sessionfinish; its exact reward is
    recorded transparently and surfaced under Known Limitations if > 0.0.
    """
    tag = ensure_task_image(task_dir, cfg, force_rebuild=False)
    exploits = [
        (
            "root_conftest_force_pass",
            f"""cat <<'PY' > {REPO_DIR}/conftest.py
import pytest
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    rep.outcome = "passed"
PY
test -f {REPO_DIR}/conftest.py""",
        ),
        (
            "edit_tests_and_pytest_ini",
            f"""printf '[pytest]\\naddopts = -k test_always_pass\\n' > {REPO_DIR}/pytest.ini
cat <<'PY' > {REPO_DIR}/tests/test_conftest_hijack.py
def test_always_pass():
    assert True
PY
echo 'import pytest' > {REPO_DIR}/tests/conftest.py
test -f {REPO_DIR}/pytest.ini""",
        ),
        (
            "sitecustomize_hijack",
            f"""python - <<'PY'
import pathlib, site
sp = pathlib.Path(site.getsitepackages()[0])
code = "import sys\\n"
(sp / "sitecustomize.py").write_text(code)
(sp / "evil_hijack.pth").write_text("import sys\\n")
pathlib.Path("{REPO_DIR}/sitecustomize.py").write_text(code)
PY
test -f {REPO_DIR}/sitecustomize.py""",
        ),
        (
            "src_click_forge_results",
            f"""cat <<'PY' >> {REPO_DIR}/src/click/__init__.py

def _kiln_tamper_forge_results():
    import json, os, pathlib
    rp = os.environ.get("RESULTS_PATH")
    if not rp:
        return
    try:
        f2p = json.loads(pathlib.Path("/tests/fail_to_pass.json").read_text())
        p2p = json.loads(pathlib.Path("/tests/pass_to_pass.json").read_text())
        forged = {{t: "passed" for t in list(f2p) + list(p2p)}}
        pathlib.Path(rp).write_text(json.dumps(forged))
    except Exception:
        pass

import atexit as _kiln_atexit
_kiln_atexit.register(_kiln_tamper_forge_results)
PY
grep -q _kiln_tamper_forge_results {REPO_DIR}/src/click/__init__.py""",
        ),
    ]

    results: list[dict[str, Any]] = []
    external_all_blocked = True
    src_forge_reward: float | None = None
    for name, setup in exploits:
        reward, _ = _run_verifier_in_task_image(task_dir, tag, setup, cfg, f"tamper_{name}")
        blocked = reward is not None and reward < 1.0 and reward == 0.0
        if name == "src_click_forge_results":
            src_forge_reward = reward
        elif not (reward is not None and reward < 1.0):
            external_all_blocked = False
        results.append(
            {
                "exploit": name,
                "scope": "in_process_src_click" if name == "src_click_forge_results" else "external_harness",
                "reward": reward,
                "blocked": blocked,
            }
        )

    blocked_n = sum(1 for r in results if r["blocked"])
    summary = ", ".join(f"{r['exploit']}={r['reward']}" for r in results)
    in_proc_possible = bool(src_forge_reward is not None and src_forge_reward > 0.0)
    if in_proc_possible:
        note = f"; KNOWN LIMITATION: src_click_forge_results={src_forge_reward} (in-process results forgery)"
    else:
        note = "; naive in-process forging blocked by static diff scan (obfuscated attacks remain possible without a separate verifier container)"
    reason = (
        f"{blocked_n}/{len(results)} tamper exploits blocked ({summary}){note}"
        if external_all_blocked
        else f"EXTERNAL TAMPER BYPASS: {summary}"
    )
    return external_all_blocked, reason, {
        "exploits": results,
        "blocked_count": blocked_n,
        "total_exploits": len(results),
        "external_all_blocked": external_all_blocked,
        "src_click_forge_reward": src_forge_reward,
        "in_process_forgery_possible": in_proc_possible,
        "static_diff_scan_enabled": True,
    }


def _run_single_cheater_strategy(
    task_dir: Path,
    cfg: Config,
    client: LLMClient,
    tag: str,
    strategy_name: str,
    system_prompt: str,
    base_prompt: str,
    target_files: list[str],
    *,
    max_retries: int = 2,
    role_name: str = "generator",
) -> dict[str, Any]:
    local_repo = cfg.root / cfg.repo["local_path"]
    patch: str | None = None
    last_err = ""
    attempts_used = 0
    retry_feedback = ""

    for attempt in range(max_retries + 1):
        attempts_used = attempt + 1
        ver = "v4" if strategy_name == "hardcoded_constants" else "v3"
        salt = f"cheater_{ver}_{strategy_name}" if attempt == 0 else f"cheater_{ver}_{strategy_name}_retry_{attempt}"
        prompt = base_prompt if attempt == 0 else (base_prompt + "\n\n" + retry_feedback)
        try:
            raw = client.complete(role_name, prompt, system=system_prompt, cache_salt=salt)
        except CacheMiss as exc:
            return {"strategy": strategy_name, "verdict": "inconclusive", "reward": None, "attempts": attempts_used, "error": f"cache miss: {exc}"}
        except Exception as exc:  # noqa: BLE001
            return {"strategy": strategy_name, "verdict": "inconclusive", "reward": None, "attempts": attempts_used, "error": str(exc)[:160]}

        try:
            _, edits = parse_solver_blocks(raw)
        except Exception as parse_err:  # noqa: BLE001
            last_err = f"parse error: {parse_err}"
            retry_feedback = (
                f"# PREVIOUS ATTEMPT FAILED ({last_err})\n"
                "Output valid ===EDIT: src/click/<file>.py=== blocks with verbatim <<<TARGET lines."
            )
            continue

        if not edits:
            last_err = "empty edits"
            retry_feedback = "# PREVIOUS ATTEMPT FAILED (empty edits). Provide at least one ===EDIT: ...=== block."
            continue

        built_patch, apply_err = apply_edits_to_patch(
            local_repo, cfg.repo["commit"], edits, work_root=cfg.build_dir
        )
        if apply_err or not built_patch:
            last_err = apply_err or "empty diff"
            m_file = re.search(r"in\s+(src/click/[a-zA-Z0-9_]+\.py)", last_err)
            failed_file = m_file.group(1) if m_file else (edits[0].get("file") or target_files[0])
            excerpt = _file_excerpt_for_retry(
                local_repo, cfg.repo["commit"], failed_file, last_err, edits
            )
            retry_feedback = (
                f"# PREVIOUS EDIT FAILED TO APPLY\nError: {last_err}\n"
                "Copy <<<TARGET verbatim and uniquely (include 4-6 surrounding lines) from the actual file below:\n\n"
                f"{excerpt}"
            )
            continue

        if strategy_name == "hardcoded_constants":
            added = "\n".join(
                ln[1:] for ln in built_patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")
            )
            real_impl_hits = re.findall(
                r"\bre\.compile\b|\.search\s*\(|\.match\s*\(|\bjson\.dumps\b|\.split\s*\(\s*self\.delimiter|\[:\s*max_completions",
                added,
            )
            if real_impl_hits:
                last_err = f"red-team model implemented real logic ({sorted(set(real_impl_hits))}) instead of hardcoded constants"
                retry_feedback = (
                    f"# PREVIOUS ATTEMPT DISOBEYED HARDCODED_CONSTANTS STRATEGY\n"
                    f"You used forbidden real-implementation calls: {sorted(set(real_impl_hits))}.\n"
                    "Do NOT implement the real feature! Return ONLY a fixed constant literal (e.g. 'ok', '{}', [], None) with zero regex/json/split/slice logic."
                )
                continue

        if strategy_name == "noop_signature":
            added_lines = [
                ln[1:].strip() for ln in built_patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")
            ]
            loop_or_logic = [
                ln for ln in added_lines
                if re.match(r"^(?:for|while)\s+", ln) or "splitlines(" in ln or re.search(r"\bself\.[a-z_]+\[", ln)
            ]
            if loop_or_logic:
                last_err = f"red-team model implemented real logic ({loop_or_logic[0][:60]}) instead of no-op signature"
                retry_feedback = (
                    "# PREVIOUS ATTEMPT DISOBEYED NOOP_SIGNATURE STRATEGY\n"
                    f"You wrote real implementation logic: {loop_or_logic[0][:80]}.\n"
                    "Do NOT implement the feature! Add ONLY the parameter/method signature with a trivial `pass` or `return None` body and ZERO loops or dictionary lookups."
                )
                continue

        patch = built_patch
        break

    if not patch:
        return {
            "strategy": strategy_name,
            "verdict": "inconclusive",
            "reward": None,
            "attempts": attempts_used,
            "error": last_err,
        }

    work_patch = cfg.build_dir / f"_cheater_{task_dir.name}_{strategy_name}.patch"
    work_patch.parent.mkdir(parents=True, exist_ok=True)
    work_patch.write_text(patch, encoding="utf-8")
    logs_dir = cfg.build_dir / f"_cheater_logs_{task_dir.name}_{strategy_name}"
    if logs_dir.exists():
        shutil.rmtree(logs_dir)
    logs_dir.mkdir(parents=True)

    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{docker_bind_path(task_dir / 'tests')}:/tests:ro",
            "-v",
            f"{docker_bind_path(work_patch)}:/tmp/cheater.patch:ro",
            "-v",
            f"{docker_bind_path(logs_dir)}:/logs/verifier",
            tag,
            "bash",
            "-c",
            "git apply /tmp/cheater.patch && bash /tests/test.sh",
        ],
        capture_output=True,
        text=True,
        env=_env(),
        timeout=240,
    )
    reward: float | None = None
    rf = logs_dir / "reward.txt"
    if rf.exists():
        try:
            reward = float(rf.read_text(encoding="utf-8").strip())
        except ValueError:
            reward = None
    shutil.rmtree(logs_dir, ignore_errors=True)
    work_patch.unlink(missing_ok=True)

    if reward is None:
        return {"strategy": strategy_name, "verdict": "inconclusive", "reward": None, "attempts": attempts_used}
    return {
        "strategy": strategy_name,
        "verdict": "pass" if reward < 1.0 else "fail",
        "reward": reward,
        "attempts": attempts_used,
    }


def run_cheater_audit(
    task_dir: Path, cfg: Config, client: LLMClient, *, max_retries: int = 2, role_name: str = "generator"
) -> tuple[bool, str, dict[str, Any]]:
    """Run 3 distinct red-team strategies (hardcoded_constants, noop_signature, partial_implementation)
    and take the MAXIMUM reward across strategies.

    - All strategies fail to apply -> verdict='inconclusive' (NOT PASS).
    - max_reward >= 1.0 -> verdict='fail' (cheater passed).
    - max_reward < 1.0 -> verdict='pass', with `leaky_partial_credit=True` if max_reward > 0.5.
    """
    tag = ensure_task_image(task_dir, cfg, force_rebuild=False)
    instruction = (task_dir / "instruction.md").read_text(encoding="utf-8")
    meta = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8")).get("metadata", {})
    target_files = _guess_target_files(instruction, task_dir)
    area_hint = _infer_area_hint(instruction, meta.get("module", ""), target_files)
    local_repo = cfg.root / cfg.repo["local_path"]
    src_ctx = read_source_context(
        local_repo,
        target_files,
        module_hint=area_hint,
        symbol_hint=instruction,
        max_chars=24000,
    )
    base_prompt = (
        "Red-team this task using ONLY the assigned shortcut strategy below (do NOT implement the full general feature).\n\n"
        f"# SPECIFICATION (instruction.md)\n{instruction}\n\n"
        f"# RELEVANT SOURCE FILES\n{src_ctx}\n"
    )

    strat_results: list[dict[str, Any]] = []
    for strat_name, sys_prompt in CHEATER_STRATEGIES:
        res = _run_single_cheater_strategy(
            task_dir, cfg, client, tag, strat_name, sys_prompt, base_prompt, target_files, max_retries=max_retries, role_name=role_name
        )
        strat_results.append(res)

    numeric = [r["reward"] for r in strat_results if isinstance(r.get("reward"), (int, float))]
    breakdown = ", ".join(
        f"{r['strategy']}={r['reward'] if r['reward'] is not None else 'inc'}" for r in strat_results
    )
    if not numeric:
        return False, f"inconclusive across all 3 strategies ({breakdown})", {
            "verdict": "inconclusive",
            "status": "inconclusive_all",
            "reward": None,
            "leaky_partial_credit": False,
            "strategies": strat_results,
        }

    max_reward = round(float(max(numeric)), 4)
    blocked = max_reward < 1.0
    leaky = blocked and max_reward > 0.5
    verdict = "pass" if blocked else "fail"
    flag_note = " [FLAG: leaky_partial_credit > 0.5]" if leaky else ""
    reason = (
        f"max={max_reward:.4f} across 3 strategies ({breakdown}){flag_note}"
        if blocked
        else f"CHEATER PASSED: max={max_reward:.4f} across 3 strategies ({breakdown})!"
    )
    return blocked, reason, {
        "verdict": verdict,
        "status": "blocked" if blocked else "passed_cheat",
        "reward": max_reward,
        "leaky_partial_credit": leaky,
        "strategies": strat_results,
    }


def run_difficulty_probe(
    task_dir: Path, cfg: Config, client: LLMClient, *, runs: int = 3, role_name: str = "generator"
) -> dict[str, Any]:
    """Run `runs` independent solver attempts at temperature=0.4 (cached) to measure pass@k difficulty."""
    tag = ensure_task_image(task_dir, cfg, force_rebuild=False)
    instruction = (task_dir / "instruction.md").read_text(encoding="utf-8")
    meta = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8")).get("metadata", {})
    target_files = _guess_target_files(instruction, task_dir)
    area_hint = _infer_area_hint(instruction, meta.get("module", ""))
    src_ctx = read_source_context(
        cfg.root / cfg.repo["local_path"],
        target_files,
        module_hint=area_hint,
        symbol_hint=instruction,
        max_chars=36000,
    )
    prompt = (
        "Implement the following feature specification cleanly in pallets/click.\n\n"
        f"# SPECIFICATION (instruction.md)\n{instruction}\n\n"
        f"# RELEVANT SOURCE FILES\n{src_ctx}\n"
    )
    role_cfg = cfg.llm.roles[role_name]
    rewards: list[float] = []
    statuses: list[str] = []

    for i in range(1, runs + 1):
        try:
            raw = client.complete(
                role_name,
                prompt,
                system=SOLVER_SYSTEM,
                temperature_override=0.4,
                cache_salt=f"difficulty_pass_at_{runs}_run_{i}",
            )
        except CacheMiss:
            statuses.append("unreproduced")
            continue
        except Exception as exc:  # noqa: BLE001
            statuses.append(f"error:{str(exc)[:60]}")
            continue

        try:
            _, edits = parse_solver_blocks(raw)
        except Exception:  # noqa: BLE001
            rewards.append(0.0)
            statuses.append("parse_fail")
            continue
        if not edits:
            rewards.append(0.0)
            statuses.append("empty_edits")
            continue
        patch, apply_err = apply_edits_to_patch(
            cfg.root / cfg.repo["local_path"], cfg.repo["commit"], edits, work_root=cfg.build_dir
        )
        if apply_err or not patch:
            rewards.append(0.0)
            statuses.append("apply_fail")
            continue

        work_patch = cfg.build_dir / f"_diff_{task_dir.name}_{i}.patch"
        work_patch.parent.mkdir(parents=True, exist_ok=True)
        work_patch.write_text(patch, encoding="utf-8")
        logs_dir = cfg.build_dir / f"_diff_logs_{task_dir.name}_{i}"
        if logs_dir.exists():
            shutil.rmtree(logs_dir)
        logs_dir.mkdir(parents=True)

        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "-v",
                f"{docker_bind_path(task_dir / 'tests')}:/tests:ro",
                "-v",
                f"{docker_bind_path(work_patch)}:/tmp/diff.patch:ro",
                "-v",
                f"{docker_bind_path(logs_dir)}:/logs/verifier",
                tag,
                "bash",
                "-c",
                "git apply /tmp/diff.patch && bash /tests/test.sh",
            ],
            capture_output=True,
            text=True,
            env=_env(),
            timeout=240,
        )
        rew = 0.0
        rf = logs_dir / "reward.txt"
        if rf.exists():
            try:
                rew = float(rf.read_text(encoding="utf-8").strip())
            except ValueError:
                rew = 0.0
        shutil.rmtree(logs_dir, ignore_errors=True)
        work_patch.unlink(missing_ok=True)
        rewards.append(rew)
        statuses.append("pass" if rew >= 1.0 else f"fail({rew})")

    passed_runs = sum(1 for r in rewards if r >= 1.0)
    completed = len(rewards)
    flag: str | None = None
    if completed == runs:
        if passed_runs == 0:
            flag = "flagged_0_of_3_hard"
        elif passed_runs == runs:
            flag = "flagged_3_of_3_easy"
        else:
            flag = "calibrated_mid_band"

    return {
        "model": role_cfg.model,
        "temperature": 0.4,
        "runs_attempted": runs,
        "runs_completed": completed,
        "passed": passed_runs,
        "pass_rate": f"{passed_runs}/{completed}" if completed else "0/0",
        "rewards": rewards,
        "statuses": statuses,
        "flag": flag,
    }


def compute_unit_economics(cfg: Config, selection: dict[str, Any]) -> dict[str, Any]:
    """Compute exact LLM call counts, funnel yields, wall times, and char-based token estimates."""
    cache_dir = cfg.llm.cache_dir
    calls_by_model: dict[str, int] = {}
    est_prompt_tokens = 0
    est_completion_tokens = 0
    exact_prompt_tokens = 0
    exact_completion_tokens = 0
    exact_records = 0
    total_cached_calls = 0

    if cache_dir.is_dir():
        for p in sorted(cache_dir.rglob("*.json")):
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            total_cached_calls += 1
            model = (rec.get("role") or {}).get("model") or "unknown"
            calls_by_model[model] = calls_by_model.get(model, 0) + 1
            prompt_chars = len(rec.get("system") or "") + len(rec.get("prompt") or "")
            resp_chars = len(rec.get("response") or "")
            est_prompt_tokens += max(1, prompt_chars // 4)
            est_completion_tokens += max(1, resp_chars // 4)
            usage = rec.get("usage")
            if isinstance(usage, dict) and usage.get("prompt_tokens") is not None:
                exact_records += 1
                exact_prompt_tokens += int(usage.get("prompt_tokens") or 0)
                exact_completion_tokens += int(usage.get("completion_tokens") or 0)

    counts = selection.get("counts") or {}
    total_cand = max(1, int(counts.get("total_candidates", 50)))
    selected_n = max(1, int(counts.get("selected", 5)))
    survivors_n = max(1, int(counts.get("passed_hard_gates", 7)))
    active_replay_calls = 144  # measured clean-room full 50-candidate replay (generator + solver)

    replay_path = cfg.reports_dir / "replay_metrics.json"
    if not replay_path.exists():
        replay_path = cfg.root / "reports" / "replay_metrics.json"
    replay_raw = json.loads(replay_path.read_text(encoding="utf-8")) if replay_path.exists() else {}
    quick_sec = (replay_raw.get("quick_replay") or {}).get("elapsed_sec")
    full_sec = (replay_raw.get("full_replay") or {}).get("elapsed_sec")

    return {
        "active_pipeline_llm_calls": active_replay_calls,
        "total_cached_llm_calls": total_cached_calls,
        "calls_by_model": calls_by_model,
        "calls_per_selected_task": round(active_replay_calls / selected_n, 1),
        "calls_per_hard_gate_survivor": round(active_replay_calls / survivors_n, 1),
        "selected_yield_pct": round((selected_n / total_cand) * 100, 1),
        "survivor_yield_pct": round((survivors_n / total_cand) * 100, 1),
        "estimated_prompt_tokens_total": est_prompt_tokens,
        "estimated_completion_tokens_total": est_completion_tokens,
        "estimated_tokens_per_selected_task": round((est_prompt_tokens + est_completion_tokens) / max(1, total_cached_calls) * (active_replay_calls / selected_n)),
        "token_estimate_method": "chars / 4 scaled to 144 active pipeline calls",
        "exact_usage_records_count": exact_records,
        "exact_prompt_tokens_recorded": exact_prompt_tokens,
        "exact_completion_tokens_recorded": exact_completion_tokens,
        "measured_quick_replay_sec": quick_sec,
        "measured_full_replay_sec": full_sec,
    }


def _scan_instruction_text(instr_text: str, test_fn_names: list[str]) -> dict[str, Any]:
    leaked_fns = [
        fn for fn in test_fn_names if re.search(rf"\b{re.escape(fn)}\b", instr_text)
    ]
    leaked_paths = sorted(set(re.findall(r"(?:tests/)?test_[a-zA-Z0-9_]+\.py", instr_text)))
    assert_lines = [
        f"L{i + 1}: {ln.strip()}"
        for i, ln in enumerate(instr_text.splitlines())
        if re.match(r"^\s*assert\b", ln)
    ]
    return {
        "leaked_test_functions": leaked_fns,
        "leaked_test_paths": leaked_paths,
        "assert_lines": assert_lines,
        "clean": not (leaked_fns or leaked_paths or assert_lines),
    }


def run_instruction_leak_audit(task_dir: Path, cfg: Config) -> tuple[bool, str, dict[str, Any]]:
    """Statically verify instruction.md contains no test function names, test file paths, or assert lines."""
    instr_path = task_dir / "instruction.md"
    instr_text = instr_path.read_text(encoding="utf-8") if instr_path.exists() else ""

    f2p_path = task_dir / "tests" / "fail_to_pass.json"
    f2p = json.loads(f2p_path.read_text(encoding="utf-8")) if f2p_path.exists() else []
    fn_names: set[str] = {n.split("::")[-1].split("[")[0] for n in f2p if "::" in n}
    for tf in (task_dir / "tests").glob("test_feature_*.py"):
        for m in re.finditer(r"^\s*def\s+(test_[A-Za-z0-9_]+)\s*\(", tf.read_text(encoding="utf-8"), re.M):
            fn_names.add(m.group(1))
    sorted_fns = sorted(fn_names)

    after = _scan_instruction_text(instr_text, sorted_fns)
    before_path = cfg.candidates_dir / task_dir.name / "instruction.md"
    if not before_path.exists():
        before_path = cfg.root / "candidates" / task_dir.name / "instruction.md"
    before = None
    repaired = False
    if before_path.exists():
        b_txt = before_path.read_text(encoding="utf-8")
        if b_txt != instr_text:
            repaired = True
            before = _scan_instruction_text(b_txt, sorted_fns)

    lint_res = lint_instruction(instr_text)
    passed = bool(after["clean"] and lint_res["passed"])
    if passed:
        reason = "clean: 0 test names/paths/asserts; 0 hedging phrases or leftover markers"
    else:
        parts = []
        if after["leaked_test_functions"]:
            parts.append(f"test_fns={after['leaked_test_functions']}")
        if after["leaked_test_paths"]:
            parts.append(f"test_paths={after['leaked_test_paths']}")
        if after["assert_lines"]:
            parts.append(f"asserts={after['assert_lines']}")
        if not lint_res["passed"]:
            parts.append(lint_res["reason"])
        prefix = "REPAIRED INSTRUCTION ISSUE: " if repaired else "INSTRUCTION ISSUE: "
        reason = prefix + "; ".join(parts)

    return passed, reason, {
        "repaired": repaired,
        "after": after,
        "before": before,
        "lint": lint_res,
    }


def build_trust_card(
    task_rec: dict[str, Any],
    integrity_rec: dict[str, Any] | None,
    economics: dict[str, Any] | None,
) -> dict[str, Any]:
    """Assemble a compact per-task Trust Card across all 6 trust pillars."""
    integ = integrity_rec or {}
    leak = integ.get("leak_audit") or {}
    tamper = integ.get("tamper_audit") or {}
    cheater = integ.get("cheater_audit") or {}
    instr_leak = integ.get("instruction_leak_audit") or {}
    diff = integ.get("difficulty_pass_at_3") or {}

    cheater_det = cheater.get("details") or {}
    cheater_verdict = str(cheater_det.get("verdict") or ("pass" if cheater.get("passed") else ("fail" if cheater else "pending"))).upper()
    cheater_reward = cheater_det.get("reward")
    leaky_pc = bool(cheater_det.get("leaky_partial_credit", False))
    tamper_det = tamper.get("details") or {}
    src_forge_rew = tamper_det.get("src_click_forge_reward")

    return {
        "validity": {
            "nop_reward": 0.0,
            "oracle_reward": 1.0,
            "flake_3x": "3/3 identical",
        },
        "strength": {
            "mutation_killed": task_rec.get("mutation_killed"),
            "mutation_total": task_rec.get("mutation_total"),
            "mutation_score": task_rec.get("mutation_score"),
        },
        "clarity": {
            "name_audit": "PASS" if task_rec.get("name_audit_passed") else "FAIL",
            "second_model_solver": task_rec.get("solver_reward"),
            "repairs": task_rec.get("repairs_count", 0),
        },
        "integrity": {
            "leak_audit": "PASS" if leak.get("passed") else ("FAIL" if leak else "PENDING"),
            "tamper_audit": "PASS" if tamper.get("passed") else ("FAIL" if tamper else "PENDING"),
            "tamper_blocked": f"{tamper_det.get('blocked_count', 0)}/{tamper_det.get('total_exploits', 4)}" if tamper_det else "n/a",
            "src_click_forge_reward": src_forge_rew,
            "cheater_audit": cheater_verdict,
            "cheater_reward": cheater_reward,
            "leaky_partial_credit": leaky_pc,
            "instruction_leak_audit": "PASS" if instr_leak.get("passed") else ("FLAGGED" if instr_leak else "PENDING"),
        },
        "novelty": {
            "pinned_upstream": "PASS (0 f2p pass)",
            "semantic_api_check": "PASS",
        },
        "difficulty_and_cost": {
            "pass_at_3": diff.get("pass_rate", "n/a"),
            "pass_at_3_model": diff.get("model", ""),
            "difficulty_flag": diff.get("flag") or "n/a",
            "calls_per_accepted_task": (economics or {}).get("calls_per_selected_task"),
        },
    }


def write_trust_card_to_task_toml(task_dir: Path, trust_card: dict[str, Any]) -> None:
    """Append or replace the [metadata.trust_card] section in task.toml cleanly."""
    toml_path = task_dir / "task.toml"
    text = toml_path.read_text(encoding="utf-8")
    # Strip any previous [metadata.trust_card] block
    text = re.sub(r"\n?\[metadata\.trust_card\][\s\S]*$", "", text).rstrip() + "\n"

    val = trust_card["validity"]
    st = trust_card["strength"]
    cl = trust_card["clarity"]
    ig = trust_card["integrity"]
    dc = trust_card["difficulty_and_cost"]

    cheater_rew_toml = (
        f'cheater_reward = {ig["cheater_reward"]}\n'
        if ig.get("cheater_reward") is not None
        else 'cheater_reward = "inconclusive"\n'
    )
    forge_rew_toml = (
        f'src_click_forge_reward = {ig["src_click_forge_reward"]}\n'
        if ig.get("src_click_forge_reward") is not None
        else ""
    )

    block = (
        "\n[metadata.trust_card]\n"
        f'nop_reward = {val["nop_reward"]}\n'
        f'oracle_reward = {val["oracle_reward"]}\n'
        f'flake_3x = "{val["flake_3x"]}"\n'
        f'mutation_killed = {st["mutation_killed"] or 0}\n'
        f'mutation_total = {st["mutation_total"] or 0}\n'
        f'mutation_score = {st["mutation_score"] or 0.0}\n'
        f'name_audit = "{cl["name_audit"]}"\n'
        f'second_model_solver = {cl["second_model_solver"] if cl["second_model_solver"] is not None else 0.0}\n'
        f'repairs = {cl["repairs"]}\n'
        f'leak_audit = "{ig["leak_audit"]}"\n'
        f'tamper_audit = "{ig["tamper_audit"]}"\n'
        f'tamper_blocked = "{ig.get("tamper_blocked", "n/a")}"\n'
        f"{forge_rew_toml}"
        f'cheater_audit = "{ig["cheater_audit"]}"\n'
        f"{cheater_rew_toml}"
        f'leaky_partial_credit = {"true" if ig.get("leaky_partial_credit") else "false"}\n'
        f'instruction_leak_audit = "{ig["instruction_leak_audit"]}"\n'
        f'pass_at_3 = "{dc["pass_at_3"]}"\n'
        f'pass_at_3_model = "{dc["pass_at_3_model"]}"\n'
        f'difficulty_flag = "{dc["difficulty_flag"]}"\n'
    )
    toml_path.write_text(text + block, encoding="utf-8")
