"""AST-based mutation testing strictly targeting lines changed by solution/reference.patch.

Enforces a minimum mutant count (`min_mutants = 8` by default) so tiny/trivial patches
cannot trivially score 1.00 on 1-2 mutants. Mutants are generated deterministically on
patched lines only and executed against the task's fail_to_pass tests inside Docker.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .harbor import _env, docker_bind_path
from .package import REPO_DIR, base_image


@dataclass
class Mutant:
    id: int
    file: str
    line: int
    kind: str
    description: str
    mutated_source: str


def parse_patched_lines(patch_text: str) -> dict[str, set[int]]:
    """Return {repo_relative_path: {1-based line numbers added in new file}} from a unified diff."""
    result: dict[str, set[int]] = {}
    current_file: str | None = None
    new_line = 0
    for raw in patch_text.splitlines():
        if raw.startswith("+++ b/"):
            current_file = raw[6:].strip()
            result.setdefault(current_file, set())
        elif raw.startswith("@@ "):
            m = re.search(r"\+(\d+)(?:,(\d+))?", raw)
            if m:
                new_line = int(m.group(1))
        elif current_file is not None:
            if raw.startswith("+") and not raw.startswith("+++"):
                result[current_file].add(new_line)
                new_line += 1
            elif raw.startswith("-") and not raw.startswith("---"):
                continue
            elif raw.startswith(" ") or raw == "":
                new_line += 1
    return {k: v for k, v in result.items() if v and k.endswith(".py")}


_CMP_SWAPS: dict[type[ast.cmpop], tuple[str, str]] = {
    ast.Eq: ("==", "!="),
    ast.NotEq: ("!=", "=="),
    ast.Lt: ("<", "<="),
    ast.LtE: ("<=", "<"),
    ast.Gt: (">", ">="),
    ast.GtE: (">=", ">"),
    ast.In: ("in", "not in"),
    ast.NotIn: ("not in", "in"),
    ast.Is: ("is", "is not"),
    ast.IsNot: ("is not", "is"),
}

_BIN_SWAPS: dict[type[ast.operator], tuple[str, str]] = {
    ast.Add: ("+", "-"),
    ast.Sub: ("-", "+"),
    ast.Mult: ("*", "//"),
    ast.Mod: ("%", "*"),
}


def _collect_skip_nodes(tree: ast.AST) -> set[int]:
    """Collect ids of docstring Expr/Constant nodes and type-annotation subtrees (never mutate those)."""
    skip: set[int] = set()

    def mark_subtree(n: ast.AST | None) -> None:
        if n is None:
            return
        for sub in ast.walk(n):
            skip.add(id(sub))

    for node in ast.walk(tree):
        # Docstrings
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                val = node.body[0].value
                if isinstance(val, ast.Constant) and isinstance(val.value, str):
                    mark_subtree(node.body[0])
        # Type annotations on functions / arguments / annotated assignments
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            mark_subtree(node.returns)
            for arg in (
                node.args.posonlyargs
                + node.args.args
                + node.args.kwonlyargs
                + ([node.args.vararg] if node.args.vararg else [])
                + ([node.args.kwarg] if node.args.kwarg else [])
            ):
                mark_subtree(arg.annotation)
        elif isinstance(node, ast.AnnAssign):
            mark_subtree(node.annotation)
    return skip


def _collect_function_body_stmts(tree: ast.AST) -> set[int]:
    """Collect ids of statements directly inside function/method bodies (safe for drop_stmt/drop_raise)."""
    stmts: set[int] = set()

    def walk_body(body: list[ast.stmt]) -> None:
        for st in body:
            stmts.add(id(st))
            for field in ("body", "orelse", "finalbody"):
                sub = getattr(st, field, None)
                if isinstance(sub, list):
                    walk_body(sub)
            if isinstance(st, ast.Try):
                for h in st.handlers:
                    walk_body(h.body)

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # skip docstring if present
            start = 1 if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value, str)
            ) else 0
            walk_body(node.body[start:])
    return stmts


def _replace_span(source: str, node: ast.AST, replacement: str) -> str | None:
    if not all(
        getattr(node, attr, None) is not None
        for attr in ("lineno", "col_offset", "end_lineno", "end_col_offset")
    ):
        return None
    lines = source.splitlines(keepends=True)
    start_l, start_c = node.lineno - 1, node.col_offset
    end_l, end_c = node.end_lineno - 1, node.end_col_offset
    prefix = "".join(lines[:start_l]) + lines[start_l][:start_c]
    suffix = lines[end_l][end_c:] + "".join(lines[end_l + 1 :])
    candidate = prefix + replacement + suffix
    try:
        ast.parse(candidate)
    except SyntaxError:
        return None
    return candidate


def _node_touches_patch(node: ast.AST, touched_lines: set[int]) -> bool:
    start = getattr(node, "lineno", None)
    if start is None:
        return False
    return start in touched_lines


def generate_mutants_for_file(
    rel_path: str, source: str, touched_lines: set[int], max_per_file: int = 16
) -> list[Mutant]:
    """Generate targeted AST mutants strictly on lines modified by the reference patch."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    skip_ids = _collect_skip_nodes(tree)
    fn_stmt_ids = _collect_function_body_stmts(tree)
    mutants: list[Mutant] = []
    seen_sources: set[str] = {source}

    def add(line: int, kind: str, desc: str, mutated: str | None) -> None:
        if not mutated or mutated in seen_sources:
            return
        seen_sources.add(mutated)
        mutants.append(Mutant(len(mutants) + 1, rel_path, line, kind, desc, mutated))

    # Deterministic traversal in source order
    nodes = sorted(
        (n for n in ast.walk(tree) if getattr(n, "lineno", None) is not None),
        key=lambda n: (n.lineno, getattr(n, "col_offset", 0), type(n).__name__),
    )

    for node in nodes:
        if id(node) in skip_ids or not _node_touches_patch(node, touched_lines):
            continue
        lineno = node.lineno

        # 1. Flip condition of if statement
        if isinstance(node, ast.If):
            seg = ast.get_source_segment(source, node.test)
            if seg:
                add(lineno, "invert_if", f"invert `if {seg[:40]}`", _replace_span(source, node.test, f"not ({seg})"))

        # 2. Flip ternary (IfExp) branches
        elif isinstance(node, ast.IfExp):
            body_s = ast.get_source_segment(source, node.body)
            test_s = ast.get_source_segment(source, node.test)
            else_s = ast.get_source_segment(source, node.orelse)
            if body_s and test_s and else_s:
                add(
                    lineno,
                    "flip_ifexp",
                    f"swap ternary branches on L{lineno}",
                    _replace_span(source, node, f"({else_s} if {test_s} else {body_s})"),
                )

        # 3. Flip single comparison operator
        elif isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
            op_t = type(node.ops[0])
            if op_t in _CMP_SWAPS:
                old_s, new_s = _CMP_SWAPS[op_t]
                left_s = ast.get_source_segment(source, node.left)
                right_s = ast.get_source_segment(source, node.comparators[0])
                if left_s and right_s:
                    add(
                        lineno,
                        "flip_compare",
                        f"flip `{old_s}` -> `{new_s}`",
                        _replace_span(source, node, f"({left_s} {new_s} {right_s})"),
                    )

        # 4. Flip boolean op (and <-> or)
        elif isinstance(node, ast.BoolOp) and len(node.values) >= 2:
            new_op = " or " if isinstance(node.op, ast.And) else " and "
            old_op = "and" if isinstance(node.op, ast.And) else "or"
            parts = [ast.get_source_segment(source, v) for v in node.values]
            if all(parts):
                add(
                    lineno,
                    "flip_boolop",
                    f"flip `{old_op}` -> `{new_op.strip()}`",
                    _replace_span(source, node, "(" + new_op.join(parts) + ")"),
                )

        # 5. Remove unary `not` or unary `-`
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.USub)):
            operand_s = ast.get_source_segment(source, node.operand)
            if operand_s:
                op_name = "not" if isinstance(node.op, ast.Not) else "-"
                add(lineno, "flip_unary", f"drop unary `{op_name}`", _replace_span(source, node, f"({operand_s})"))

        # 6. Flip boolean literal
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            rep = "False" if node.value else "True"
            add(lineno, "flip_bool", f"flip `{node.value}` -> `{rep}`", _replace_span(source, node, rep))

        # 7. Mutate return value -> None
        elif isinstance(node, ast.Return) and node.value is not None:
            if not (isinstance(node.value, ast.Constant) and node.value.value is None):
                add(lineno, "return_none", "replace return value with None", _replace_span(source, node, "return None"))

        # 8. Flip binary arithmetic (+ <-> -, * -> //, % -> *)
        elif isinstance(node, ast.BinOp) and type(node.op) in _BIN_SWAPS:
            old_s, new_s = _BIN_SWAPS[type(node.op)]
            left_s = ast.get_source_segment(source, node.left)
            right_s = ast.get_source_segment(source, node.right)
            if left_s and right_s:
                add(
                    lineno,
                    "flip_arith",
                    f"flip `{old_s}` -> `{new_s}`",
                    _replace_span(source, node, f"({left_s} {new_s} {right_s})"),
                )

        # 9. Nudge small integer constant (avoid bool subclass!)
        elif isinstance(node, ast.Constant) and type(node.value) is int and -10 <= node.value <= 1000:
            new_val = 1 if node.value == 0 else (0 if node.value == 1 else node.value + 1)
            add(
                lineno,
                "nudge_int",
                f"change int `{node.value}` -> `{new_val}`",
                _replace_span(source, node, str(new_val)),
            )

        # 10. Mutate string literal (non-docstring, non-annotation)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) <= 60:
            # Skip format placeholders like "{value}" if inside f-string JoinedStr? Constant inside JoinedStr is fine
            rep = repr("__MUTATED__" if node.value == "" else "")
            add(lineno, "mutate_str", f"mutate str {node.value[:20]!r} -> {rep}", _replace_span(source, node, rep))

        # 11. Suppress `raise` statement inside function body
        elif isinstance(node, ast.Raise) and id(node) in fn_stmt_ids:
            add(lineno, "drop_raise", f"suppress `raise` on L{lineno}", _replace_span(source, node, "pass"))

        # 12. Drop side-effecting statement (`Expr`, `Delete`, `AugAssign`, `Assign`) inside function body
        elif isinstance(node, (ast.Expr, ast.Delete, ast.AugAssign, ast.Assign)) and id(node) in fn_stmt_ids:
            seg = (ast.get_source_segment(source, node) or "").splitlines()[0][:45]
            # Avoid dropping pure `import ...` or trivial `pass`
            if seg and not seg.startswith(("pass", "import ", "from ")):
                add(lineno, "drop_stmt", f"drop `{seg}`", _replace_span(source, node, "pass"))

        # 13. Flip break <-> continue
        elif isinstance(node, ast.Break) and id(node) in fn_stmt_ids:
            add(lineno, "flip_loop", "replace `break` with `continue`", _replace_span(source, node, "continue"))
        elif isinstance(node, ast.Continue) and id(node) in fn_stmt_ids:
            add(lineno, "flip_loop", "replace `continue` with `break`", _replace_span(source, node, "break"))

    if len(mutants) <= max_per_file:
        return mutants

    # Deterministic round-robin by mutant kind, preferring spread across distinct lines
    priority = [
        "invert_if", "flip_compare", "return_none", "drop_raise", "flip_boolop",
        "flip_ifexp", "flip_unary", "flip_bool", "flip_arith", "drop_stmt",
        "nudge_int", "mutate_str", "flip_loop",
    ]
    by_kind: dict[str, list[Mutant]] = {}
    for m in mutants:
        by_kind.setdefault(m.kind, []).append(m)

    selected: list[Mutant] = []
    used_lines: set[int] = set()
    ordered_kinds = [k for k in priority if k in by_kind] + [k for k in sorted(by_kind) if k not in priority]

    # Pass 1: at most 1 mutant per line to maximize line coverage
    while len(selected) < max_per_file:
        progressed = False
        for kind in ordered_kinds:
            bucket = by_kind.get(kind, [])
            for idx, m in enumerate(bucket):
                if m.line not in used_lines:
                    selected.append(bucket.pop(idx))
                    used_lines.add(m.line)
                    progressed = True
                    break
            if len(selected) >= max_per_file:
                break
        if not progressed:
            break

    # Pass 2: fill remaining slots round-robin across kinds
    while len(selected) < max_per_file and any(by_kind.values()):
        for kind in ordered_kinds:
            bucket = by_kind.get(kind, [])
            if bucket:
                selected.append(bucket.pop(0))
            if len(selected) >= max_per_file:
                break

    selected.sort(key=lambda m: (m.file, m.line, m.kind, m.description))
    return selected


_MUTATION_DRIVER = """
import json, pathlib, subprocess, sys

repo = pathlib.Path(sys.argv[1])
work = pathlib.Path("/work")
manifest = json.loads((work / "mutants.json").read_text())

r = subprocess.run(["git", "apply", "--whitespace=nowarn", "/solution/reference.patch"], cwd=repo, capture_output=True, text=True)
if r.returncode != 0:
    (work / "report.json").write_text(json.dumps({"error": f"patch apply failed: {r.stderr}"}))
    sys.exit(0)

for p in pathlib.Path("/tests").glob("test_feature_*.py"):
    (repo / "tests" / p.name).write_text(p.read_text())

test_files = [str(p) for p in sorted((repo / "tests").glob("test_feature_*.py"))]

base = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-x", *test_files], cwd=repo, capture_output=True, text=True)
if base.returncode != 0:
    (work / "report.json").write_text(json.dumps({"error": f"baseline feature tests failed: {base.stdout[-800:]}"}))
    sys.exit(0)

results = []
for m in manifest:
    target = repo / m["file"]
    original = target.read_text(encoding="utf-8")
    mutated = (work / m["mutated_file"]).read_text(encoding="utf-8")
    try:
        target.write_text(mutated, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-x", *test_files],
            cwd=repo, capture_output=True, text=True, timeout=30,
        )
        killed = proc.returncode != 0
        note = "killed" if killed else "survived"
    except subprocess.TimeoutExpired:
        killed = True
        note = "killed (timeout)"
    finally:
        target.write_text(original, encoding="utf-8")
    results.append({
        "id": m["id"],
        "file": m["file"],
        "line": m["line"],
        "kind": m["kind"],
        "description": m["description"],
        "killed": killed,
        "status": note,
    })

(work / "report.json").write_text(json.dumps({"error": None, "results": results}, indent=2))
"""


def run_mutation_test(
    task_dir: Path,
    cfg: Config,
    min_mutants: int | None = None,
    max_mutants: int | None = None,
    min_score: float | None = None,
) -> tuple[bool, str, dict]:
    """Generate mutants strictly on reference.patch lines and execute them in Docker."""
    min_mutants = cfg.gates.mutation_min_mutants if min_mutants is None else min_mutants
    max_mutants = cfg.gates.mutation_max_mutants if max_mutants is None else max_mutants
    min_score = cfg.gates.mutation_min_score if min_score is None else min_score

    patch_file = task_dir / "solution" / "reference.patch"
    patch_text = patch_file.read_text(encoding="utf-8")
    touched = parse_patched_lines(patch_text)
    if not touched:
        return False, "reference.patch modifies no Python lines", {
            "total_mutants": 0, "killed": 0, "min_mutants": min_mutants, "mutation_score": 0.0
        }

    local_repo = cfg.root / cfg.repo["local_path"]
    work = cfg.build_dir / "mutation" / task_dir.name
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    tmp_repo = work / "tmp_src"
    tmp_repo.mkdir()
    for rel in sorted(touched):
        dst = tmp_repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        blob = subprocess.run(
            ["git", "show", f"{cfg.repo['commit']}:{rel}"],
            cwd=local_repo, capture_output=True, text=True, check=True,
        ).stdout
        dst.write_text(blob, encoding="utf-8")

    subprocess.run(["git", "init", "-q"], cwd=tmp_repo, check=True)
    app = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", str(patch_file.resolve())],
        cwd=tmp_repo, capture_output=True, text=True,
    )
    if app.returncode != 0:
        return False, f"patch failed to apply for mutation analysis: {app.stderr[:300]}", {}

    mutants: list[Mutant] = []
    per_file = max(min_mutants, max_mutants // max(1, len(touched)) + 4)
    for rel, lines in sorted(touched.items()):
        src = (tmp_repo / rel).read_text(encoding="utf-8")
        mutants.extend(generate_mutants_for_file(rel, src, lines, max_per_file=per_file))

    mutants = mutants[:max_mutants]
    for idx, m in enumerate(mutants, start=1):
        m.id = idx

    if len(mutants) < min_mutants:
        return (
            False,
            f"too few mutants on patched lines: {len(mutants)} < {min_mutants} required",
            {
                "total_mutants": len(mutants),
                "killed": 0,
                "survived": 0,
                "min_mutants": min_mutants,
                "min_score": min_score,
                "mutation_score": 0.0,
                "touched_lines": {k: sorted(v) for k, v in touched.items()},
                "results": [],
            },
        )

    manifest = []
    for m in mutants:
        fname = f"mutant_{m.id:02d}.py"
        (work / fname).write_text(m.mutated_source, encoding="utf-8")
        manifest.append({
            "id": m.id,
            "file": m.file,
            "line": m.line,
            "kind": m.kind,
            "description": m.description,
            "mutated_file": fname,
        })
    (work / "mutants.json").write_text(json.dumps(manifest, indent=2))
    (work / "driver.py").write_text(_MUTATION_DRIVER)

    image = base_image(task_dir, cfg)
    proc = subprocess.run(
        [
            "docker", "run", "--rm", "--network", "none",
            "-v", f"{docker_bind_path(task_dir / 'tests')}:/tests:ro",
            "-v", f"{docker_bind_path(task_dir / 'solution')}:/solution:ro",
            "-v", f"{docker_bind_path(work)}:/work",
            image, "python", "/work/driver.py", REPO_DIR,
        ],
        env=_env(), capture_output=True, text=True,
    )
    report_path = work / "report.json"
    if proc.returncode != 0 or not report_path.exists():
        return False, f"mutation container failed (exit {proc.returncode}): {proc.stderr[-400:]}", {}

    report = json.loads(report_path.read_text())
    if report.get("error"):
        return False, report["error"], report

    results = report["results"]
    killed = sum(1 for r in results if r["killed"])
    total = len(results)
    score = round(killed / total, 4) if total else 0.0
    survived = [r for r in results if not r["killed"]]
    details = {
        "total_mutants": total,
        "killed": killed,
        "survived": len(survived),
        "mutation_score": score,
        "min_mutants": min_mutants,
        "min_score": min_score,
        "touched_lines": {k: sorted(v) for k, v in touched.items()},
        "results": results,
    }
    passed = total >= min_mutants and score >= min_score
    reason = f"mutation_score={score:.2f} ({killed}/{total} killed; min_score={min_score:.2f}, min_mutants={min_mutants})"
    return passed, reason, details
