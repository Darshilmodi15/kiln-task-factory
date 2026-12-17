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


DESPEC_SYSTEM = """You are refining a benchmark task specification (`instruction.md`) for `pallets/click` 8.5.1.
The reference implementation (`reference.patch`) and test suite are FIXED and CANNOT be changed.
The current `instruction.md` is OVER-SPECIFIED — it dictates internal implementation steps, local variable
names, or exact line-by-line call sequences from `reference.patch`.

Rewrite `instruction.md` into a crisp, behavioral engineering specification following ALL rules below:
1. STATE ONLY:
   - The target module file path (`src/click/<file>.py`).
   - The exact public API: class/function/method names, parameter names, types, defaults, and public attributes.
   - Exact parameter signatures of any user-supplied callable/callback argument (for example, if a user callback is invoked as `callback(ctx: click.Context, args: list[str])`, state the exact positional/keyword arguments and types the callback receives — NEVER omit callback arguments when stripping internal code!).
   - Expected behavior, return values, raised exception types, and edge cases in plain English.
   - Any exact strings, keys, repr formats, or error messages that callers/tests depend on (e.g., `"{value!r} is not a valid value."`, `"Maximum attempts exceeded."`, `"<Regexp ...>"`).
   - The Click lazy-import constraint (do not add new top-level stdlib imports to `src/click/*.py`).
2. STRICTLY FORBID:
   - Internal implementation steps, line-by-line pseudo-code, or exact internal call sequences (e.g., do NOT write `str_value = str(value)`, `self.pattern.search(str_value)`, `self.fail(message.format(...), param, ctx)`, `args[1:]`, `_process_result(ctx.invoke(...))`, `attempts = 0`, `attempts += 1`, `hint_val = ...`, or `value.split(self.delimiter)`).
   - Local variable names from the reference patch (e.g., `str_value`, `attempts`, `hint_val`, `sub_ctx`, `sub_rv`).
   - Instead, describe the observable behavior decisively in prose (e.g., "convert non-string inputs to strings and validate whether the pattern matches anywhere within the string (unanchored search)", "track failed attempts and raise `BadParameter` with message `\"Maximum attempts exceeded.\"` once the limit is reached").
3. ZERO hedging ("Wait,", "Let's", "or maybe", "perhaps", "or similar", question marks in prose) and ZERO test references (no pytest, test file names, test function names, or `assert` lines).
4. Output ONLY the clean markdown specification inside these exact markers:
===INSTRUCTION===
<behavioral specification>
===END==="""


# Threshold chosen from the observed 7-survivor distribution:
# Clean behavioral specs had 0-1 internal impl overlaps and 0 leaked local vars;
# over-specified pseudo-code specs had >=2 internal impl overlaps and/or >=1 leaked local var.
SPECIFICITY_MAX_IMPL_HITS = 1
SPECIFICITY_MAX_LOCAL_VARS = 0

_COMMON_PUBLIC_NAMES = {
    "self", "cls", "name", "ctx", "param", "value", "message", "args", "kwargs",
    "result", "pattern", "match", "delimiter", "max_attempts", "max_completions",
    "fallback_command", "invoke_without_command_order", "param_hint", "param_type",
    "help", "type", "completions", "rv",
}


def check_instruction_specificity(instruction: str, patch_text: str) -> dict:
    """Flag instructions that restate internal implementation steps, local variables, or call sequences from reference.patch."""
    added_lines: list[str] = []
    for ln in patch_text.splitlines():
        if ln.startswith("+") and not ln.startswith("+++"):
            s = ln[1:].strip()
            if s and not s.startswith("#") and not s.startswith('"""') and not s.startswith("'''"):
                added_lines.append(s)

    impl_lines = [
        ln
        for ln in added_lines
        if not ln.startswith(("def ", "class ", "@", "from ", "import ", ")", "]", "}"))
        and not re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*:\s*[^=]+$", ln)  # pure type annotations
        and len(ln) >= 10
    ]

    # Collect public parameter names declared in added `def` signatures so public params (e.g. `styles`) are never flagged as leaked locals
    patch_public_params: set[str] = set()
    for sig_m in re.finditer(r"^\+\s*def\s+[A-Za-z_][A-Za-z0-9_]*\s*\(([^)]*)\)", patch_text, flags=re.M | re.S):
        for p_m in re.finditer(r"\b([a-z_][a-z0-9_]*)\s*(?::|=|,|$)", sig_m.group(1)):
            patch_public_params.add(p_m.group(1))
    # Also catch multi-line added parameter lines like `+        styles: dict[...] = None,`
    for ln in added_lines:
        pm = re.match(r"^([a-z_][a-z0-9_]*)\s*:\s*[^=]+=\s*[^,]+,?$", ln)
        if pm:
            patch_public_params.add(pm.group(1))

    # Collect internal local variable names assigned inside patch body (excluding public param/attr names)
    patch_local_vars: set[str] = set()
    for ln in impl_lines:
        m = re.match(r"^([a-z_][a-z0-9_]*)\s*(?::[^=]+)?=\s*(.+)$", ln)
        if m:
            var = m.group(1)
            if var not in _COMMON_PUBLIC_NAMES and var not in patch_public_params and not var.startswith("__"):
                patch_local_vars.add(var)

    # Extract code spans & fenced code lines from instruction.md
    fenced_blocks = re.findall(r"```[^\n]*\n(.*?)```", instruction, flags=re.S)
    code_lines: list[str] = []
    for blk in fenced_blocks:
        for ln in blk.splitlines():
            s = ln.strip()
            if s and not s.startswith("#"):
                code_lines.append(s)
    prose_without_fenced = re.sub(r"```[\s\S]*?```", "", instruction)
    inline_spans = re.findall(r"`([^`\n]+)`", prose_without_fenced)

    impl_hits: list[str] = []
    for span in inline_spans + code_lines:
        s = span.strip()
        if len(s) < 8:
            continue
        # Skip public declarations, parameter annotations, pinned strings, and pinned CompletionItem literal
        if s.startswith(("def ", "class ", '_("', '"', "'", "CompletionItem(", "f\"<")):
            continue
        if re.match(r"^[a-z_][a-z0-9_]*\s*:\s*[^=]+=\s*[^(=]+$", s):
            # e.g. `max_attempts: int | None = None` or `invoke_without_command_order: str = "before"`
            continue
        if re.match(r"^name\s*=\s*['\"][^'\"]+['\"]$", s):
            # class attribute `name = "regexp"`
            continue
        is_impl_construct = bool(
            re.search(r"\b[a-z_][a-z0-9_]*\s*(?:\+|-)?=\s*\S", s)
            or re.search(r"(?:\.|^)(?:search|match|compile|split|fail|invoke|parse_args|get_error_hint|_process_result|_join_param_hints)\s*\(", s)
            or re.search(r"\breturn\s+\S", s)
            or re.search(r"\[\s*\d*\s*:\s*\d*\s*\]", s)
            or re.search(r"\bif\s+.+:", s)
        )
        if not is_impl_construct:
            continue
        for al in impl_lines:
            if s in al or al in s:
                impl_hits.append(s)
                break

    code_only_text = "\n".join(inline_spans + code_lines)
    impl_hits = list(dict.fromkeys(impl_hits))
    leaked_locals = [
        v for v in sorted(patch_local_vars) if re.search(rf"\b{re.escape(v)}\b", code_only_text)
    ]
    overlap_ratio = round(len(impl_hits) / max(1, len(impl_lines)), 3)
    flagged = (len(impl_hits) > SPECIFICITY_MAX_IMPL_HITS) or (
        len(leaked_locals) > SPECIFICITY_MAX_LOCAL_VARS
    )
    reason = (
        f"clean: {len(impl_hits)} impl overlaps (<= {SPECIFICITY_MAX_IMPL_HITS}), 0 leaked local vars"
        if not flagged
        else (
            f"over_specified: {len(impl_hits)} impl overlaps (>{SPECIFICITY_MAX_IMPL_HITS}) "
            f"and {len(leaked_locals)} leaked local vars {leaked_locals}"
        )
    )
    return {
        "passed": not flagged,
        "flagged": flagged,
        "reason": reason,
        "impl_lines_in_patch": len(impl_lines),
        "impl_hits_count": len(impl_hits),
        "impl_hits": impl_hits,
        "leaked_local_vars": leaked_locals,
        "overlap_ratio": overlap_ratio,
        "threshold": {
            "max_impl_hits": SPECIFICITY_MAX_IMPL_HITS,
            "max_leaked_local_vars": SPECIFICITY_MAX_LOCAL_VARS,
            "calibration_note": "Chosen from observed 7-survivor distribution (clean specs: 0-1 hits & 0 locals; pseudo-code specs: >=2 hits or >=1 leaked local var).",
        },
    }


def despecify_instruction(
    task_dir: Path, cfg: Config, client: LLMClient, *, max_attempts: int = 2
) -> dict:
    """Re-polish an over-specified instruction into a behavioral spec (strictly at most max_attempts=2)."""
    inst_path = task_dir / "instruction.md"
    old_inst = inst_path.read_text(encoding="utf-8")
    patch_text = (task_dir / "solution" / "reference.patch").read_text(encoding="utf-8")
    before_spec = check_instruction_specificity(old_inst, patch_text)
    before_lint = lint_instruction(old_inst)

    if before_spec["passed"] and before_lint["passed"]:
        return {
            "task_id": task_dir.name,
            "changed": False,
            "attempts_used": 0,
            "before_specificity": before_spec,
            "after_specificity": before_spec,
            "before_lint": before_lint,
            "after_lint": before_lint,
            "diff": "",
            "before_instruction": old_inst,
            "after_instruction": old_inst,
        }

    prompt = (
        f"Task: {task_dir.name}\n"
        f"Over-specification findings to remove:\n"
        f"- Implementation-line overlaps: {before_spec['impl_hits']}\n"
        f"- Leaked local variable names: {before_spec['leaked_local_vars']}\n\n"
        f"# CURRENT instruction.md\n{old_inst}\n\n"
        f"# REFERENCE PATCH (for verifying public API, behavior & pinned strings ONLY — do NOT copy implementation steps or local vars)\n"
        f"```diff\n{patch_text[:10000]}\n```\n"
    )

    new_inst = old_inst
    after_spec = before_spec
    after_lint = before_lint
    attempts_used = 0
    for attempt in range(1, max_attempts + 1):
        attempts_used = attempt
        salt = "instruction_despec_v1" if attempt == 1 else f"instruction_despec_v1_retry_{attempt}"
        extra = ""
        if attempt > 1:
            extra = (
                f"\nPrevious attempt still had issues: specificity={after_spec['reason']} "
                f"(hits={after_spec['impl_hits']}, locals={after_spec['leaked_local_vars']}), "
                f"lint={after_lint['reason']}. Remove ALL internal steps, local vars, and lint issues."
            )
        raw = client.complete("generator", prompt + extra, system=DESPEC_SYSTEM, cache_salt=salt)
        cand = strip_instruction_markers(raw)
        cand_lint = lint_instruction(cand)
        cand_spec = check_instruction_specificity(cand, patch_text)
        new_inst = cand
        after_lint = cand_lint
        after_spec = cand_spec
        if cand_lint["passed"] and cand_spec["passed"]:
            break

    inst_path.write_text(new_inst, encoding="utf-8")
    diff = "".join(
        difflib.unified_diff(
            old_inst.splitlines(keepends=True),
            new_inst.splitlines(keepends=True),
            fromfile=f"{task_dir.name}/instruction.md (before despec)",
            tofile=f"{task_dir.name}/instruction.md (after despec)",
        )
    )
    return {
        "task_id": task_dir.name,
        "despecified_at": datetime.now(timezone.utc).isoformat(),
        "changed": new_inst != old_inst,
        "attempts_used": attempts_used,
        "before_specificity": before_spec,
        "after_specificity": after_spec,
        "before_lint": before_lint,
        "after_lint": after_lint,
        "diff": diff,
        "before_instruction": old_inst,
        "after_instruction": new_inst,
    }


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
