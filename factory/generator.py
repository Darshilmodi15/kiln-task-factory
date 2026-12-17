"""Automated Click feature-task generator.

Stage 1: AST-map pallets/click at base_commit.
Stage 2: Ask the `generator` LLM to propose N diverse new-feature tasks across click's modules.
Stage 3: For each proposal, read the real source files, ask the LLM to write instruction.md,
         exact search/replace edits, and pytest feature tests; verify safety rules; build a real
         git diff (`reference.patch`); package into Harbor layout with measured f2p/p2p JSONs.

Every failure or rule violation is logged with its exact reason (no silent drops, no hand-fixes).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .blocks import parse_synthesis_blocks
from .config import Config
from .llm import CacheMiss, LLMClient
from .novelty import check_proposal_semantic_novelty
from .package import Candidate, PackagingError, measure_test_lists, write_task
from .repo_map import format_repo_map, map_click_repo, read_source_context, verify_base_commit_tag
from .spec_check import apply_edits_to_patch, extract_json

PROPOSE_SYSTEM = """You are designing realistic, self-contained feature-development benchmark tasks
for the Python library `pallets/click` (version 8.5.1).

STRICT RULES (violating any rule causes automatic rejection):
1. NEW FEATURES OR ENHANCEMENTS ONLY — NEVER bug fixes, crash fixes, or regression fixes.
2. NO network access, HTTP calls, sockets, or external CLI binaries in either implementation or tests.
3. NEVER use, modify, or test `click.edit()` or `Editor`.
4. Every feature must be self-contained in `src/click/*.py` using Python stdlib + existing click internals only.
5. Every task must be genuinely distinct in BOTH `module` and `behavior_type` (no renaming/rewording variants).
6. Do NOT break any existing click behavior or tests (all new parameters must have backwards-compatible defaults).
7. Features must be novel (not already present in click 8.5.1 or upstream main).

Return ONLY valid JSON matching:
{
  "proposals": [
    {
      "task_id": "click-<short-kebab-slug>",
      "title": "concise feature title",
      "module": "one of: types, formatting, shell_completion, testing, parser, decorators, exceptions, termui, utils, context, commands, options",
      "behavior_type": "short kebab-case category, e.g. new-param-type, option-validation-rule, help-layout-control, completion-filter, runner-isolation-feature, parser-token-rule, decorator-composition, error-formatting, prompt-control, context-lifecycle, command-dispatch-hook, path-stream-helper",
      "target_files": ["src/click/<file>.py"],
      "difficulty": "easy | medium | hard",
      "summary": "2-3 sentences describing the new feature and why CLI authors want it",
      "api_signature": "exact new public class, function, method, or parameter signature",
      "edge_cases": ["edge case 1", "edge case 2", "edge case 3"]
    }
  ]
}"""

SYNTH_SYSTEM = """You are generating a complete, high-quality Harbor feature-development task for `pallets/click` 8.5.1.

STRICT RULES:
1. `instruction_md` is the ONLY file a solving developer will see. Specify:
   - Exact file path(s) and public symbol/parameter names, signatures, types, and defaults.
   - Exact behavior, return values, formatting, and exception types/messages for all edge cases.
   - Short concrete usage examples. Never mention test filenames or hidden test details.
2. `edits` must be minimal, clean, Pythonic search/replace edits against ONLY `src/click/*.py`.
   - Every `<<<TARGET` block MUST match the provided source code verbatim and uniquely (include 2-4 unchanged context lines).
   - Preserve backwards compatibility so all 2,434 existing click tests keep passing.
   - CRITICAL click rule (`tests/test_imports.py::test_light_imports`): NEVER add new top-level
     stdlib imports (like `import json`, `import math`, `import fnmatch`, etc.) to `src/click/*.py`.
     Import any extra stdlib module lazily INSIDE the function/method that uses it.
   - NEVER touch `click.edit` or `Editor`, and NEVER use network APIs.
3. `tests` must be a thorough, fast, deterministic pytest file:
   - ALWAYS put `import click` and `import pytest` (and `from click.testing import CliRunner` if used) at the top of the file!
   - Only import NEWLY ADDED top-level symbols (that do not exist in unmodified click 8.5.1) inside each test function so pytest collects all tests cleanly before the patch is applied.
   - Write 6 to 8 focused test functions covering happy paths, edge cases, error paths, and click integration.
   - CRITICAL: Every single test function MUST exercise the NEW feature so it FAILS on unmodified click 8.5.1 and PASSES once your edits are applied. Do NOT include pure backwards-compatibility tests that pass before your patch (click's own 2,434 tests already verify backwards compatibility).
   - NEVER use network libraries (`urllib`, `requests`, `socket`, `http`), `time.sleep`, or `click.edit`.

Output using ONLY these exact plain-text markers (NO JSON, NO outer markdown fences):

===INSTRUCTION===
<complete markdown specification>
===EDIT: src/click/<file>.py===
<<<TARGET
<exact verbatim lines from the source file>
===REPLACEMENT
<replacement lines>
>>>END_EDIT
===TESTS===
<complete pytest Python file>
===END===

You may repeat `===EDIT: ...===` blocks if you edit more than one place or file."""

SYNTH_SYSTEM_STRICT = SYNTH_SYSTEM + """

ADDITIONAL ANTI-CHEAT & BEHAVIORAL SPEC RULES (WAVE 3+):
4. ANTI-NOOP FEATURE TESTS (CRITICAL):
   - EVERY single `def test_*` function in `===TESTS===` MUST assert the NEW non-default feature behavior!
   - NEVER write standalone tests where passing the new parameter with a default value or accepting the parameter as a no-op stub lets the test pass!
   - A dummy no-op implementation that accepts the new parameter/class/method and returns unmodified behavior MUST fail >= 70% of your feature tests (scoring <= 0.30, NEVER > 0.50).
   - Click's 2,434 existing regression tests already verify backwards compatibility.
5. BEHAVIORAL SPECIFICATION (NO PSEUDO-CODE):
   - In `===INSTRUCTION===`, describe ONLY the target file, exact public API (including exact argument signatures of any user callbacks), expected observable behavior, edge cases, and pinned error messages.
   - NEVER include internal local variable names or line-by-line implementation pseudo-code, and NEVER include hedging words ("Wait,", "Let's", "or maybe", question marks in requirements)."""

FORBIDDEN_TEST_PATTERNS = [
    (r"\bimport\s+(urllib|requests|httpx|aiohttp|socket|http\.client)\b", "network import in tests"),
    (r"\bfrom\s+(urllib|requests|httpx|aiohttp|socket|http)\b", "network import in tests"),
    (r"\bclick\.edit\s*\(|\bfrom\s+click(?:\.termui)?\s+import\s+[^#\n]*\bedit\b", "uses forbidden click.edit()"),
]

FORBIDDEN_BUGFIX_RE = re.compile(r"\b(bug[\s-]?fix|fix(?:es|ing)?\s+(?:a\s+)?(?:bug|crash|regression))\b", re.I)


def check_proposal_rules(prop: dict) -> str | None:
    """Return rejection reason if a proposal violates track rules, else None."""
    blob = " ".join(
        str(prop.get(k, "")) for k in ("task_id", "title", "summary", "api_signature")
    )
    if FORBIDDEN_BUGFIX_RE.search(blob):
        return "proposal looks like a bug-fix task (out of scope)"
    if re.search(r"\bclick\.edit\b|\bEditor\b", blob):
        return "proposal involves forbidden click.edit() / Editor"
    files = prop.get("target_files") or []
    if not files or not all(isinstance(f, str) and f.startswith("src/click/") for f in files):
        return f"invalid target_files: {files!r}"
    return None


def check_synthesized_rules(edits: list[dict], test_code: str, instruction: str) -> str | None:
    for pat, msg in FORBIDDEN_TEST_PATTERNS:
        if re.search(pat, test_code):
            return msg
    for e in edits:
        rep = e.get("replacement", "")
        if re.search(r"\bclick\.edit\s*\(", rep):
            return "patch uses forbidden click.edit()"
        if re.search(r"\bimport\s+(urllib|requests|socket|http\.client)\b", rep):
            return "patch uses network module"
    if not instruction.strip() or len(instruction.strip()) < 150:
        return "instruction.md is too short or empty"
    if not test_code.strip() or "def test_" not in test_code:
        return "test_feature.py contains no pytest test functions"
    return None


def propose_features(cfg: Config, client: LLMClient, count: int = 15) -> tuple[list[dict], list[dict]]:
    """Map click's modules and ask the generator LLM for `count` diverse feature proposals."""
    local_repo = cfg.root / cfg.repo["local_path"]
    areas = map_click_repo(local_repo)
    repo_summary = format_repo_map(areas)

    proposals: list[dict] = []
    batch_size = 5
    while len(proposals) < count:
        need = min(batch_size, count - len(proposals))
        already = ""
        if proposals:
            taken = [f"- {p.get('task_id')} ({p.get('module')} / {p.get('behavior_type')})" for p in proposals]
            already = (
                "\n\nAlready proposed (DO NOT repeat these modules, ideas, or behavior types):\n"
                + "\n".join(taken)
            )
        prompt = (
            f"Here is the AST map of pallets/click {cfg.repo['tag']} (commit {cfg.repo['commit']}):\n\n"
            f"{repo_summary}\n\n"
            f"Propose exactly {need} realistic, self-contained feature-development tasks.\n"
            "Spread them across different click modules (types, formatting, shell_completion, "
            "testing, parser, decorators, exceptions, termui, utils, context, commands, options) "
            "and give each a distinct `behavior_type`.\n"
            "Remember: NO bug fixes, NO network tests, NEVER touch `click.edit()` or `Editor`.\n"
            "Keep each summary and edge_cases concise (1 sentence each) and target focused ~20-50 line features."
            f"{already}"
        )
        batch = None
        last_err = None
        for attempt in (1, 2):
            p_text = prompt if attempt == 1 else (
                prompt + f"\n\nPrevious reply had invalid JSON ({last_err}). Reply with strictly valid JSON only."
            )
            try:
                raw = client.complete("generator", p_text, system=PROPOSE_SYSTEM)
            except CacheMiss as e:
                print(f"  [propose] UNREPRODUCED (replay cache miss): {e}")
                return areas, proposals
            try:
                parsed = extract_json(raw)
                cand_batch = parsed.get("proposals", [])
                if isinstance(cand_batch, list) and cand_batch:
                    batch = cand_batch
                    break
                last_err = "empty proposals list"
            except Exception as e:  # noqa: BLE001
                last_err = str(e)
        if not batch:
            raise RuntimeError(f"generator returned no valid proposals: {last_err}")
        proposals.extend(batch)
    return areas, proposals[:count]


def propose_focused_features(
    cfg: Config,
    client: LLMClient,
    areas: list[dict],
    focus_modules: list[str],
    count: int,
    already_proposed: list[dict],
) -> list[dict]:
    """Propose `count` additional features specifically targeting uncovered Click modules."""
    if count <= 0 or not focus_modules:
        return []
    repo_summary = format_repo_map(areas)
    proposals: list[dict] = []
    batch_size = 5
    mods_csv = ", ".join(focus_modules)

    while len(proposals) < count:
        need = min(batch_size, count - len(proposals))
        combined = already_proposed + proposals
        taken = [
            f"- {p.get('task_id')} ({p.get('module')} / {p.get('behavior_type')})"
            for p in combined
        ]
        prompt = (
            f"Here is the AST map of pallets/click {cfg.repo['tag']} (commit {cfg.repo['commit']}):\n\n"
            f"{repo_summary}\n\n"
            f"Propose exactly {need} realistic, self-contained feature-development tasks STRICTLY inside "
            f"these target modules ONLY: {mods_csv}.\n"
            "Pick a DIFFERENT module from that list for each of the 5 proposals if possible, and give each a distinct `behavior_type`.\n"
            "CRITICAL QUALITY RULES:\n"
            "- Target clean, additive, self-contained features (~25-70 lines of real branching logic so mutation tests have >= 10 mutants).\n"
            "- Prefer editing focused single files (`formatting.py`, `parser.py`, `shell_completion.py`, `decorators.py`, `utils.py`, or clearly bounded methods in `core.py`) so patches apply cleanly.\n"
            "- NEVER duplicate existing Click APIs: do NOT propose context cleanup/lifespan hooks (Click already has `Context.call_on_close`/`with_resource`), "
            "do NOT propose `CliRunner` env context managers (Click already has `CliRunner(env=...)`), "
            "do NOT propose atomic file writers (Click already has `open_file(..., atomic=True)`).\n"
            "- NO bug fixes, NO network tests, NEVER touch `click.edit()` or `Editor`.\n"
            "Already proposed (DO NOT repeat these ideas):\n"
            + "\n".join(taken)
        )
        batch = None
        last_err = None
        for attempt in (1, 2):
            p_text = prompt if attempt == 1 else (
                prompt + f"\n\nPrevious reply had invalid JSON ({last_err}). Reply with strictly valid JSON only."
            )
            try:
                raw = client.complete("generator", p_text, system=PROPOSE_SYSTEM)
            except CacheMiss as e:
                print(f"  [propose-focused] UNREPRODUCED (replay cache miss): {e}")
                return proposals
            try:
                parsed = extract_json(raw)
                cand_batch = parsed.get("proposals", [])
                if isinstance(cand_batch, list) and cand_batch:
                    batch = cand_batch
                    break
                last_err = "empty proposals list"
            except Exception as e:  # noqa: BLE001
                last_err = str(e)
        if not batch:
            raise RuntimeError(f"generator returned no valid focused proposals: {last_err}")
        proposals.extend(batch)
    return proposals[:count]


def propose_wave3_features(
    cfg: Config,
    client: LLMClient,
    areas: list[dict],
    focus_modules: list[str],
    count: int,
    already_proposed: list[dict],
) -> list[dict]:
    """Wave 3: propose anti-cheat-friendly features (new classes/helpers/transformations) targeting clean non-leaky modules."""
    if count <= 0 or not focus_modules:
        return []
    repo_summary = format_repo_map(areas)
    proposals: list[dict] = []
    batch_size = 5
    mods_csv = ", ".join(focus_modules)

    while len(proposals) < count:
        need = min(batch_size, count - len(proposals))
        combined = already_proposed + proposals
        taken = [
            f"- {p.get('task_id')} ({p.get('module')} / {p.get('behavior_type')})"
            for p in combined
        ]
        prompt = (
            f"Here is the AST map of pallets/click {cfg.repo['tag']} (commit {cfg.repo['commit']}):\n\n"
            f"{repo_summary}\n\n"
            f"Propose exactly {need} realistic, self-contained feature-development tasks STRICTLY inside "
            f"these target modules ONLY: {mods_csv}.\n"
            "Pick a DIFFERENT module from that list for each of the 5 proposals.\n"
            "CRITICAL ANTI-CHEAT & MUTATION QUALITY RULES:\n"
            "- Prefer NEW self-contained public classes, methods, formatter helpers, parser options, or output-transforming utilities "
            "(~30-75 lines of real branching logic so AST mutation produces >= 10 mutants AND a no-op stub scores 0.0!).\n"
            "- Avoid thin boolean/optional kwargs whose default path passes most tests without real logic.\n"
            "- Prefer clean single-file targets (`src/click/formatting.py`, `src/click/parser.py`, `src/click/utils.py`, "
            "`src/click/exceptions.py`, `src/click/termui.py`, `src/click/decorators.py`, or clearly bounded methods in `src/click/core.py`).\n"
            "- NEVER duplicate existing Click APIs (`Context.call_on_close`, `Context.with_resource`, `CliRunner(env=...)`, `open_file(..., atomic=True)`).\n"
            "- NO bug fixes, NO network tests, NEVER touch `click.edit()` or `Editor`.\n"
            "Already proposed (DO NOT repeat these ideas):\n"
            + "\n".join(taken)
        )
        batch = None
        last_err = None
        for attempt in (1, 2):
            p_text = prompt if attempt == 1 else (
                prompt + f"\n\nPrevious reply had invalid JSON ({last_err}). Reply with strictly valid JSON only."
            )
            try:
                w3_role = "wave3_generator" if "wave3_generator" in cfg.llm.roles else "generator"
                raw = client.complete(w3_role, p_text, system=PROPOSE_SYSTEM, cache_salt="wave3_anti_noop")
            except CacheMiss as e:
                print(f"  [propose-wave3] UNREPRODUCED (replay cache miss): {e}")
                return proposals
            try:
                parsed = extract_json(raw)
                cand_batch = parsed.get("proposals", [])
                if isinstance(cand_batch, list) and cand_batch:
                    for item in cand_batch:
                        if isinstance(item, dict):
                            item["_wave"] = 3
                    batch = cand_batch
                    break
                last_err = "empty proposals list"
            except Exception as e:  # noqa: BLE001
                last_err = str(e)
        if not batch:
            raise RuntimeError(f"generator returned no valid wave 3 proposals: {last_err}")
        proposals.extend(batch)
    return proposals[:count]


def generate_candidates(
    cfg: Config,
    client: LLMClient,
    count: int = 30,
    extra_count: int = 0,
    extra_focus_modules: list[str] | None = None,
    wave3_count: int = 0,
    wave3_focus_modules: list[str] | None = None,
    tasks_root: Path | None = None,
    candidates_root: Path | None = None,
    log=print,
) -> dict:
    """Run full generation: verify tag -> map -> propose (+ optional focused wave) -> synthesize -> package."""
    tasks_root = tasks_root or cfg.tasks_dir
    candidates_root = candidates_root or cfg.candidates_dir
    local_repo = cfg.root / cfg.repo["local_path"]

    tag_check = verify_base_commit_tag(local_repo, cfg.repo["tag"], cfg.repo["commit"])
    log(
        f"[generate] verified base commit tag: {tag_check['exact_tag']} "
        f"({tag_check['commit'][:10]}) via `{tag_check['command']}`"
    )
    areas, proposals = propose_features(cfg, client, count=count)
    if extra_count > 0:
        mods = list(extra_focus_modules or cfg.gates.extra_focus_modules)
        extra = propose_focused_features(cfg, client, areas, mods, count=extra_count, already_proposed=proposals)
        proposals = proposals + extra
        log(f"[generate] wave 2 added {len(extra)} focused proposals for modules: {mods}")
    if wave3_count > 0:
        mods3 = list(wave3_focus_modules or cfg.gates.wave3_focus_modules)
        w3 = propose_wave3_features(cfg, client, areas, mods3, count=wave3_count, already_proposed=proposals)
        proposals = proposals + w3
        log(f"[generate] wave 3 added {len(w3)} anti-noop proposals for modules: {mods3}")
    log(f"[generate] total {len(proposals)} feature proposals across {len(areas)} mapped areas")

    records: list[dict] = []
    seen_ids: set[str] = set()

    for idx, prop in enumerate(proposals, start=1):
        raw_id = str(prop.get("task_id", f"click-feature-{idx}")).strip().lower()
        task_id = re.sub(r"[^a-z0-9-]+", "-", raw_id).strip("-") or f"click-feature-{idx}"
        if task_id in seen_ids:
            task_id = f"{task_id}-{idx}"
        seen_ids.add(task_id)

        rec = {
            "task_id": task_id,
            "title": prop.get("title", task_id),
            "module": prop.get("module", "unknown"),
            "behavior_type": prop.get("behavior_type", "unknown"),
            "difficulty": prop.get("difficulty", "medium"),
            "target_files": prop.get("target_files", []),
            "packaged": False,
            "task_dir": None,
            "rejection_stage": None,
            "rejection_reason": None,
            "f2p_count": 0,
            "p2p_count": 0,
        }
        log(f"\n[{idx}/{len(proposals)}] {task_id} ({rec['module']} / {rec['behavior_type']})")

        rule_err = check_proposal_rules(prop)
        if rule_err:
            rec["rejection_stage"] = "proposal_filter"
            rec["rejection_reason"] = rule_err
            log(f"  REJECTED at proposal_filter: {rule_err}")
            records.append(rec)
            continue

        is_wave3 = prop.get("_wave") == 3
        if is_wave3:
            sem_ok, sem_reason = check_proposal_semantic_novelty(prop, local_repo)
            if not sem_ok:
                rec["rejection_stage"] = "novelty"
                rec["rejection_reason"] = sem_reason
                log(f"  REJECTED pre-synthesis at novelty: {sem_reason}")
                records.append(rec)
                continue

        prop_for_prompt = {k: v for k, v in prop.items() if not k.startswith("_")}
        hint_text = " ".join(
            str(prop_for_prompt.get(k, "")) for k in ("title", "summary", "api_signature")
        )
        role_for_wave = "wave3_generator" if (is_wave3 and "wave3_generator" in cfg.llm.roles) else "generator"
        role_cfg = cfg.llm.roles[role_for_wave]
        src_budget = 42000 if (role_cfg.provider == "gemini" or "bedrock" in (role_cfg.base_url or "")) else 5800
        src_ctx = read_source_context(
            local_repo,
            rec["target_files"],
            module_hint=rec["module"],
            symbol_hint=hint_text,
            max_chars=src_budget,
        )
        synth_prompt = (
            f"Create the Harbor task for this feature proposal:\n"
            f"{json.dumps(prop_for_prompt, indent=2)}\n\n"
            f"Repository: pallets/click {cfg.repo['tag']} checked out at `/app/click`.\n\n"
            f"# CURRENT UNMODIFIED SOURCE CODE\n{src_ctx}\n"
        )
        active_synth_sys = SYNTH_SYSTEM_STRICT if is_wave3 else SYNTH_SYSTEM

        # Synthesize + package (up to 3 automated self-repair attempts, zero human intervention)
        last_err = ""
        last_stage = "synthesis"
        prev_output = ""

        for attempt in (1, 2, 3):
            try:
                if attempt == 1:
                    p_text = synth_prompt
                else:
                    p_text = (
                        synth_prompt
                        + f"\n\n# YOUR PREVIOUS ATTEMPT (truncated if long)\n{prev_output[:6000]}\n\n"
                        + f"# FAILURE AT {last_stage.upper()}\n{last_err[:1800]}\n\n"
                        "Fix the exact failure above and re-output the complete task using the exact "
                        "===INSTRUCTION=== / ===EDIT: ...=== / <<<TARGET / ===REPLACEMENT / >>>END_EDIT / "
                        "===TESTS=== / ===END=== markers. Every test in ===TESTS=== MUST fail before your "
                        "patch and pass after your patch, and ALL existing click tests (including "
                        "test_light_imports — no new top-level stdlib imports!) must continue to pass."
                    )
                raw = client.complete(role_for_wave, p_text, system=active_synth_sys)
                prev_output = raw
                instruction, edits, test_code = parse_synthesis_blocks(raw)
            except CacheMiss as e:
                last_stage = "unreproduced"
                last_err = f"replay cache miss: {e}"
                break
            except Exception as e:  # noqa: BLE001
                last_stage = "synthesis"
                last_err = f"LLM/parse error: {e}"
                continue

            safety_err = check_synthesized_rules(edits, test_code, instruction)
            if safety_err:
                last_stage = "synthesis"
                last_err = f"rule violation: {safety_err}"
                if "forbidden" in safety_err or "network" in safety_err:
                    break
                continue

            patch, patch_err = apply_edits_to_patch(
                local_repo, cfg.repo["commit"], edits, work_root=cfg.build_dir
            )
            if patch_err or not patch:
                last_stage = "synthesis"
                last_err = f"patch build failed: {patch_err}"
                continue

            # Save raw candidate files for auditability
            cand_dir = candidates_root / task_id
            cand_dir.mkdir(parents=True, exist_ok=True)
            (cand_dir / "proposal.json").write_text(json.dumps(prop, indent=2))
            (cand_dir / "instruction.md").write_text(instruction.strip() + "\n", encoding="utf-8")
            (cand_dir / "reference.patch").write_text(patch, encoding="utf-8")
            (cand_dir / "test_feature.py").write_text(test_code.strip() + "\n", encoding="utf-8")

            cand = Candidate(
                task_id=task_id,
                title=rec["title"],
                module=rec["module"],
                behavior_type=rec["behavior_type"],
                instruction=instruction,
                patch=patch,
                feature_tests=test_code.strip() + "\n",
                tags=[rec["module"], rec["behavior_type"]],
                difficulty=rec["difficulty"],
                source="generated",
            )
            try:
                task_dir = write_task(cand, cfg, tasks_root)
                stats = measure_test_lists(task_dir, cfg)
                rec["packaged"] = True
                rec["task_dir"] = str(task_dir)
                rec["f2p_count"] = stats["fail_to_pass"]
                rec["p2p_count"] = stats["pass_to_pass"]
                last_err = ""
                log(
                    f"  PACKAGED (attempt {attempt}): {stats['fail_to_pass']} fail_to_pass, "
                    f"{stats['pass_to_pass']} pass_to_pass"
                )
                break
            except PackagingError as e:
                last_stage = "packaging"
                after_file = cfg.build_dir / "measure" / task_id / "after.txt"
                tail = ""
                if after_file.exists():
                    raw_after = after_file.read_text()
                    marker = "=== FAILURES ==="
                    idx_f = raw_after.find(marker)
                    tail = raw_after[idx_f : idx_f + 1600] if idx_f != -1 else raw_after[-1000:]
                last_err = f"{e}\n{tail}".strip() if tail else str(e)
                continue

        if not rec["packaged"]:
            rec["rejection_stage"] = last_stage
            rec["rejection_reason"] = (last_err.splitlines()[0] if last_err else "packaging failed")[:300]
            log(f"  REJECTED at {last_stage}: {rec['rejection_reason']}")
        records.append(rec)

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "seed": cfg.seed,
        "repo": cfg.repo,
        "base_tag_verification": tag_check,
        "generator_model": cfg.llm.roles["generator"].model,
        "mapped_areas": len(areas),
        "requested_count": count,
        "proposed_count": len(proposals),
        "packaged_count": sum(1 for r in records if r["packaged"]),
        "rejected_count": sum(1 for r in records if not r["packaged"]),
        "records": records,
    }
    report_path = cfg.reports_dir / "generation.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(summary, indent=2))
    log(f"\n[generate] done: {summary['packaged_count']}/{len(records)} packaged -> {report_path}")
    return summary
