"""Static name audit & automated instruction-repair loop.

1. Static name audit:
   Extracts every new public identifier introduced by solution/reference.patch
   (new classes, functions, methods, parameters, and self.<attr> attributes) that is
   actually referenced by tests listed in tests/fail_to_pass.json, and checks that
   every such identifier appears verbatim in instruction.md.

2. Automated instruction repair:
   When a task fails the static name audit or fails the independent second-model solver,
   asks the generator LLM to clarify instruction.md (NEVER modifying reference.patch or
   tests, NEVER leaking test filenames), saves the exact before/after diff in
   reports/repairs/<task_id>.json, and re-runs the audit + solver.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .blocks import strip_think
from .config import Config
from .llm import LLMClient
from .mutation import parse_patched_lines

_IGNORE_NAMES = {
    "self", "cls", "args", "kwargs", "ctx", "param", "value", "return",
    "None", "True", "False", "str", "int", "float", "bool", "list", "dict", "set", "tuple",
    "__init__", "__enter__", "__exit__", "__repr__", "__str__", "__call__", "__all__",
}

REPAIR_SYSTEM = """You are repairing a benchmark task specification (`instruction.md`) for `pallets/click` 8.5.1.
The reference implementation (`reference.patch`) and test suite are FIXED and CANNOT be changed.
Your job is ONLY to rewrite `instruction.md` so an independent Python developer reading ONLY
`instruction.md` and click's unmodified source code can implement the feature cleanly and pass all tests.

STRICT RULES:
1. Explicitly state every required file path (`src/click/<file>.py`), class/function/method name,
   exact parameter names, defaults, type signatures, attribute names, return types, and exception types/messages.
2. Explicitly include EVERY missing identifier listed below if it is part of the public API.
3. Clarify any ambiguous edge cases that caused the independent solver to fail.
4. NEVER mention pytest, test file names, or hidden test cases; write a clean engineering spec with short examples.
5. Remind the developer not to add new top-level stdlib imports to `src/click/*.py` if lazy imports are needed.

Output ONLY the complete updated markdown specification inside these exact markers:
===INSTRUCTION===
<complete repaired instruction.md>
===END==="""


POLISH_SYSTEM = """You are polishing a benchmark task specification (`instruction.md`) for `pallets/click` 8.5.1.
The reference implementation (`reference.patch`) and test suite are FIXED and CANNOT be changed.
Your job is ONLY to rewrite `instruction.md` into a crisp, decisive, unambiguous engineering specification.

STRICT RULES (violating any rule fails the lint gate):
1. ZERO hedging, stream-of-consciousness, or undecided text. NEVER write "Wait,", "Let's", "or maybe",
   "perhaps", "something like", "or similar", "should we", or any question marks (`?`) in requirement prose.
2. Make EVERY design choice decisive and exact based on `reference.patch` (e.g., explicitly state whether
   `.search()` or `.match()` is used, the exact default error message string, exact parameter names,
   types, defaults, attributes, and return values).
3. Include every required file path (`src/click/<file>.py`) and remind the developer not to add new
   top-level stdlib imports to `src/click/*.py` (import extra stdlib modules lazily inside functions/methods).
4. NEVER mention pytest, test file names, test function names, or `assert` lines.
5. Output ONLY the clean markdown specification inside these exact markers:
===INSTRUCTION===
<clean decisive markdown specification>
===END==="""


_LINT_PATTERNS: list[tuple[str, str, bool]] = [
    ("leftover_marker", r"===(?:INSTRUCTION|END|EDIT)|<<<TARGET|>>>END_EDIT", False),
    ("hedging_wait", r"\bWait[,!.]|\bWait\s+(?:what|if|let)", False),
    ("hedging_lets", r"\bLet['’]s\b", False),
    ("hedging_uncertain", r"\b(?:or maybe|perhaps|something like|or similar|should we)\b", False),
    ("question_in_spec", r"\?", True),
]


def strip_instruction_markers(text: str) -> str:
    """Extract clean markdown body from ===INSTRUCTION=== ... ===END=== wrappers."""
    cleaned = strip_think(text).strip()
    m = re.search(r"===INSTRUCTION=*\s*\n(.*?)(?:\n===END=*|\Z)", cleaned, flags=re.S)
    body = m.group(1) if m else cleaned
    lines = [
        ln
        for ln in body.splitlines()
        if not re.match(r"^\s*===(?:INSTRUCTION|END)=*\s*$", ln)
    ]
    return "\n".join(lines).strip() + "\n"


def lint_instruction(text: str) -> dict:
    """Reject hedging, stream-of-consciousness prose, question marks in requirements, and leftover markers."""
    no_fenced = re.sub(r"```[\s\S]*?```", "", text)
    no_inline = re.sub(r"`[^`]+`", "", no_fenced)
    violations: list[dict[str, str]] = []
    for name, rx, prose_only in _LINT_PATTERNS:
        haystack = no_inline if prose_only else text
        matches = re.findall(rx, haystack, flags=re.I)
        if matches:
            violations.append({"rule": name, "count": str(len(matches)), "sample": matches[0][:60]})
    passed = len(violations) == 0
    reason = (
        "clean: 0 hedging phrases, 0 spec questions, 0 leftover markers"
        if passed
        else "lint failed: " + ", ".join(f"{v['rule']}({v['count']})" for v in violations)
    )
    return {"passed": passed, "reason": reason, "violations": violations}


def polish_instruction(task_dir: Path, cfg: Config, client: LLMClient) -> dict:
    """Rewrite instruction.md into a decisive, lint-clean spec without touching patch or tests."""
    inst_path = task_dir / "instruction.md"
    old_inst = inst_path.read_text(encoding="utf-8")
    before_lint = lint_instruction(old_inst)
    if before_lint["passed"]:
        return {
            "task_id": task_dir.name,
            "changed": False,
            "before_lint": before_lint,
            "after_lint": before_lint,
            "diff": "",
            "before_instruction": old_inst,
            "after_instruction": old_inst,
        }

    # Step 1: if only leftover wrapper markers failed lint, stripping them cleanly fixes the spec deterministically.
    stripped_inst = strip_instruction_markers(old_inst)
    stripped_lint = lint_instruction(stripped_inst)
    if stripped_lint["passed"]:
        inst_path.write_text(stripped_inst, encoding="utf-8")
        diff = "".join(
            difflib.unified_diff(
                old_inst.splitlines(keepends=True),
                stripped_inst.splitlines(keepends=True),
                fromfile=f"{task_dir.name}/instruction.md (before polish)",
                tofile=f"{task_dir.name}/instruction.md (after polish)",
            )
        )
        return {
            "task_id": task_dir.name,
            "polished_at": datetime.now(timezone.utc).isoformat(),
            "changed": stripped_inst != old_inst,
            "mode": "marker_strip",
            "before_lint": before_lint,
            "after_lint": stripped_lint,
            "diff": diff,
            "before_instruction": old_inst,
            "after_instruction": stripped_inst,
        }

    patch_text = (task_dir / "solution" / "reference.patch").read_text(encoding="utf-8")
    prompt = (
        f"Task: {task_dir.name}\n"
        f"Lint violations to eliminate: {before_lint['violations']}\n\n"
        f"# CURRENT instruction.md\n{old_inst}\n\n"
        f"# REFERENCE PATCH (source of truth for exact behavior, methods & messages — do NOT leak tests)\n"
        f"```diff\n{patch_text[:10000]}\n```\n"
    )

    new_inst = old_inst
    after_lint = before_lint
    for attempt in range(1, 3):
        salt = "instruction_polish_v1" if attempt == 1 else f"instruction_polish_v1_retry_{attempt}"
        extra = "" if attempt == 1 else f"\nPrevious rewrite still had lint violations: {after_lint['violations']}. Eliminate ALL of them."
        raw = client.complete("generator", prompt + extra, system=POLISH_SYSTEM, cache_salt=salt)
        candidate_inst = strip_instruction_markers(raw)
        cand_lint = lint_instruction(candidate_inst)
        new_inst = candidate_inst
        after_lint = cand_lint
        if cand_lint["passed"]:
            break

    inst_path.write_text(new_inst, encoding="utf-8")
    diff = "".join(
        difflib.unified_diff(
            old_inst.splitlines(keepends=True),
            new_inst.splitlines(keepends=True),
            fromfile=f"{task_dir.name}/instruction.md (before polish)",
            tofile=f"{task_dir.name}/instruction.md (after polish)",
        )
    )
    return {
        "task_id": task_dir.name,
        "polished_at": datetime.now(timezone.utc).isoformat(),
        "changed": new_inst != old_inst,
        "before_lint": before_lint,
        "after_lint": after_lint,
        "diff": diff,
        "before_instruction": old_inst,
        "after_instruction": new_inst,
    }


def _extract_public_symbols(source: str) -> set[str]:
    """Extract classes, functions, methods, parameter names, and self.<attr> names from Python source."""
    names: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return names

    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                names.add(node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                    if not a.arg.startswith("_"):
                        names.add(a.arg)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            if isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
                if not node.attr.startswith("_"):
                    names.add(node.attr)
    return names - _IGNORE_NAMES


def _extract_f2p_referenced_names(task_dir: Path) -> set[str]:
    """Extract identifiers referenced in fail_to_pass test functions."""
    f2p_file = task_dir / "tests" / "fail_to_pass.json"
    f2p_ids = json.loads(f2p_file.read_text()) if f2p_file.exists() else []
    wanted_funcs = {tid.split("::")[-1].split("[")[0] for tid in f2p_ids}

    referenced: set[str] = set()
    for test_file in sorted((task_dir / "tests").glob("test_feature_*.py")):
        src = test_file.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        target_nodes: list[ast.AST] = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not wanted_funcs or node.name in wanted_funcs or not node.name.startswith("test_"):
                    target_nodes.append(node)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                target_nodes.append(node)
        for root in target_nodes:
            for sub in ast.walk(root):
                if isinstance(sub, ast.ImportFrom):
                    for alias in sub.names:
                        if not alias.name.startswith("_"):
                            referenced.add(alias.name)
                elif isinstance(sub, ast.Attribute):
                    if not sub.attr.startswith("_"):
                        referenced.add(sub.attr)
                elif isinstance(sub, ast.Call):
                    for kw in sub.keywords:
                        if kw.arg and not kw.arg.startswith("_"):
                            referenced.add(kw.arg)
                elif isinstance(sub, ast.Name):
                    if not sub.id.startswith("_"):
                        referenced.add(sub.id)
    return referenced - _IGNORE_NAMES


def audit_instruction_names(task_dir: Path, cfg: Config) -> dict:
    """Verify every new public identifier introduced by reference.patch and used in fail_to_pass appears in instruction.md."""
    patch_file = task_dir / "solution" / "reference.patch"
    patch_text = patch_file.read_text(encoding="utf-8")
    touched = parse_patched_lines(patch_text)
    local_repo = cfg.root / cfg.repo["local_path"]

    tmp = cfg.build_dir / "_audit_tmp" / task_dir.name
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)

    base_symbols: set[str] = set()
    for rel in sorted(touched):
        blob = subprocess.run(
            ["git", "show", f"{cfg.repo['commit']}:{rel}"],
            cwd=local_repo, capture_output=True, text=True, check=True,
        ).stdout
        dst = tmp / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(blob, encoding="utf-8")
        base_symbols |= _extract_public_symbols(blob)

    subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
    subprocess.run(
        ["git", "apply", "--whitespace=nowarn", str(patch_file.resolve())],
        cwd=tmp, capture_output=True, text=True, check=True,
    )

    patched_symbols: set[str] = set()
    for rel in sorted(touched):
        patched_symbols |= _extract_public_symbols((tmp / rel).read_text(encoding="utf-8"))
    shutil.rmtree(tmp, ignore_errors=True)

    new_public = patched_symbols - base_symbols
    f2p_refs = _extract_f2p_referenced_names(task_dir)
    checked = sorted(new_public & f2p_refs)

    instruction = (task_dir / "instruction.md").read_text(encoding="utf-8")
    missing = [name for name in checked if not re.search(rf"\b{re.escape(name)}\b", instruction)]

    passed = len(missing) == 0
    reason = (
        f"all {len(checked)} new fail_to_pass identifiers appear in instruction.md"
        if passed
        else f"missing {len(missing)}/{len(checked)} new identifiers in instruction.md: {missing}"
    )
    return {
        "passed": passed,
        "reason": reason,
        "new_public_identifiers": sorted(new_public),
        "checked_identifiers": checked,
        "missing_identifiers": missing,
    }


def repair_instruction(
    task_dir: Path,
    cfg: Config,
    client: LLMClient,
    trigger_reason: str,
    missing_identifiers: list[str],
    solver_details: dict | None,
    attempt: int,
) -> dict:
    """Ask generator LLM to repair instruction.md; persist diff & log under reports/repairs/."""
    inst_path = task_dir / "instruction.md"
    old_inst = inst_path.read_text(encoding="utf-8")
    patch_text = (task_dir / "solution" / "reference.patch").read_text(encoding="utf-8")

    solver_note = ""
    if solver_details:
        grade = solver_details.get("grade") or {}
        f2p = grade.get("fail_to_pass") or {}
        err = solver_details.get("error") or ""
        solver_note = (
            f"\nIndependent solver ({solver_details.get('solver_model')}) result:\n"
            f"- reward: {solver_details.get('solver_reward')}\n"
            f"- error: {err}\n"
            f"- failed feature tests count: {len(f2p.get('failed', []))}/{f2p.get('total', 0)}\n"
        )

    prompt = (
        f"Task: {task_dir.name}\n"
        f"Repair attempt: {attempt}\n"
        f"Trigger reason: {trigger_reason}\n"
        f"Missing public identifiers that MUST be documented verbatim: {missing_identifiers}\n"
        f"{solver_note}\n"
        f"# CURRENT instruction.md\n{old_inst}\n\n"
        f"# REFERENCE PATCH (source of truth for API & behavior — do NOT leak patch/test internals)\n"
        f"```diff\n{patch_text[:10000]}\n```\n"
    )
    raw = client.complete("generator", prompt, system=REPAIR_SYSTEM)
    cleaned = strip_think(raw)
    m = re.search(r"===INSTRUCTION===\s*\n(.*?)(?=\n===END===|\Z)", cleaned, flags=re.S)
    new_inst = (m.group(1) if m else cleaned).strip() + "\n"

    diff = "".join(
        difflib.unified_diff(
            old_inst.splitlines(keepends=True),
            new_inst.splitlines(keepends=True),
            fromfile=f"{task_dir.name}/instruction.md (before repair #{attempt})",
            tofile=f"{task_dir.name}/instruction.md (after repair #{attempt})",
        )
    )
    changed = new_inst != old_inst and len(new_inst.strip()) >= 150
    if changed:
        inst_path.write_text(new_inst, encoding="utf-8")

    record = {
        "task_id": task_dir.name,
        "attempt": attempt,
        "repaired_at": datetime.now(timezone.utc).isoformat(),
        "trigger_reason": trigger_reason,
        "missing_identifiers": missing_identifiers,
        "changed": changed,
        "diff": diff,
    }
    repair_log = cfg.reports_dir / "repairs" / f"{task_dir.name}.json"
    repair_log.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(repair_log.read_text()) if repair_log.exists() else []
    existing.append(record)
    repair_log.write_text(json.dumps(existing, indent=2))
    return record
