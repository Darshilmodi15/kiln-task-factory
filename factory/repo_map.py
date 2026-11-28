"""AST-based module mapper for pallets/click.

Reads click's source tree at the pinned commit and produces a compact structural map
(modules, classes, public functions, line ranges) for the feature generator.
Explicitly excludes private/platform internals and click.edit / Editor.
"""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

EXCLUDED_FILES = {
    "__init__.py",
    "_compat.py",
    "_textwrap.py",
    "_utils.py",
    "_winconsole.py",
    "_termui_impl.py",
}

EXCLUDED_SYMBOLS = {"edit", "Editor"}

# Logical areas inside core.py (which is ~3800 lines)
CORE_SECTIONS = {
    "context": {"Context", "ParameterSource"},
    "commands": {"Command", "Group", "CommandCollection"},
    "options": {"Parameter", "Option", "Argument"},
}


def _first_docline(node: ast.AST) -> str:
    doc = ast.get_docstring(node) or ""
    for line in doc.splitlines():
        s = line.strip()
        if s:
            return s[:120]
    return ""


def _sig(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = [a.arg for a in fn.args.posonlyargs + fn.args.args]
    if fn.args.vararg:
        args.append(f"*{fn.args.vararg.arg}")
    args.extend(a.arg for a in fn.args.kwonlyargs)
    if fn.args.kwarg:
        args.append(f"**{fn.args.kwarg.arg}")
    return f"{fn.name}({', '.join(args[:8])}{', ...' if len(args) > 8 else ''})"


def verify_base_commit_tag(repo_dir: Path, expected_tag: str, expected_commit: str) -> dict:
    """Verify `git describe --tags --exact-match` at the base commit matches expected_tag."""
    proc = subprocess.run(
        ["git", "describe", "--tags", "--exact-match", expected_commit],
        cwd=repo_dir, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"base commit {expected_commit} is NOT an exact release tag: {proc.stderr.strip()}"
        )
    actual_tag = proc.stdout.strip()
    if actual_tag != expected_tag:
        raise RuntimeError(
            f"base commit tag mismatch: config has {expected_tag!r}, git describe returned {actual_tag!r}"
        )
    rev = subprocess.run(
        ["git", "rev-parse", f"{actual_tag}^{{commit}}"],
        cwd=repo_dir, capture_output=True, text=True, check=True,
    ).stdout.strip()
    if rev != expected_commit:
        raise RuntimeError(f"tag {actual_tag} points to {rev}, expected {expected_commit}")
    return {
        "command": f"git describe --tags --exact-match {expected_commit}",
        "exact_tag": actual_tag,
        "commit": expected_commit,
        "verified": True,
    }


def map_click_repo(repo_dir: Path) -> list[dict]:
    """Return a structured map of public click modules suitable for feature tasks."""
    src_dir = repo_dir / "src" / "click"
    if not src_dir.is_dir():
        raise FileNotFoundError(f"click source directory not found: {src_dir}")

    areas: list[dict] = []
    for path in sorted(src_dir.glob("*.py")):
        if path.name in EXCLUDED_FILES:
            continue
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
        rel = str(path.relative_to(repo_dir))
        total_lines = len(text.splitlines())

        if path.name == "core.py":
            for area_name, wanted_classes in CORE_SECTIONS.items():
                classes = []
                for node in tree.body:
                    if isinstance(node, ast.ClassDef) and node.name in wanted_classes:
                        methods = [
                            _sig(m)
                            for m in node.body
                            if isinstance(m, ast.FunctionDef) and not m.name.startswith("_")
                        ]
                        classes.append({
                            "name": node.name,
                            "lines": [node.lineno, node.end_lineno],
                            "doc": _first_docline(node),
                            "methods": methods[:20],
                        })
                areas.append({
                    "module": area_name,
                    "file": rel,
                    "total_lines": total_lines,
                    "classes": classes,
                    "functions": [],
                })
            continue

        classes = []
        functions = []
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                if node.name.startswith("_") or node.name in EXCLUDED_SYMBOLS:
                    continue
                methods = [
                    _sig(m)
                    for m in node.body
                    if isinstance(m, ast.FunctionDef) and not m.name.startswith("_")
                ]
                classes.append({
                    "name": node.name,
                    "lines": [node.lineno, node.end_lineno],
                    "doc": _first_docline(node),
                    "methods": methods[:15],
                })
            elif isinstance(node, ast.FunctionDef):
                if node.name.startswith("_") or node.name in EXCLUDED_SYMBOLS:
                    continue
                functions.append({
                    "sig": _sig(node),
                    "lines": [node.lineno, node.end_lineno],
                    "doc": _first_docline(node),
                })

        areas.append({
            "module": path.stem,
            "file": rel,
            "total_lines": total_lines,
            "classes": classes,
            "functions": functions,
        })
    return areas


def format_repo_map(areas: list[dict]) -> str:
    """Format the AST map as a compact summary for LLM prompts (~1k tokens)."""
    lines: list[str] = []
    for a in areas:
        lines.append(f"## `{a['module']}` ({a['file']}, {a['total_lines']}L)")
        for c in a["classes"]:
            method_names = [m.split("(", 1)[0] for m in c["methods"][:8]]
            suffix = f" [{', '.join(method_names)}]" if method_names else ""
            lines.append(f"  class {c['name']}{suffix}")
        if a["functions"]:
            fn_names = [f["sig"].split("(", 1)[0] for f in a["functions"][:12]]
            lines.append(f"  funcs: {', '.join(fn_names)}")
    return "\n".join(lines)


def read_source_context(
    repo_dir: Path,
    target_files: list[str],
    module_hint: str = "",
    symbol_hint: str = "",
    max_chars: int = 5800,
) -> str:
    """Read target source files, AST-slicing large files to keep prompts within token limits."""
    chunks: list[str] = []
    n_files = max(1, len(target_files))
    per_file = max(3500, max_chars // n_files)
    used = 0
    for rel in target_files:
        path = repo_dir / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        budget = min(per_file, max(2500, max_chars - used))
        if len(text) > budget:
            text = _slice_file(text, rel, module_hint, symbol_hint, budget)
        chunks.append(f"### FILE: {rel}\n```python\n{text}\n```")
        used += len(text)
    return "\n\n".join(chunks)


def _slice_file(text: str, rel: str, module_hint: str, symbol_hint: str, budget: int) -> str:
    """Keep imports, top-level definitions matching hint keywords, and the tail of the file."""
    lines = text.splitlines()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text[:budget]

    hint_lower = f"{module_hint} {symbol_hint}".lower()
    core_wanted = CORE_SECTIONS.get(module_hint, set()) if rel == "src/click/core.py" else set()

    # Keep imports / header (up to first class or def, capped at 55 lines)
    first_def = min(
        (n.lineno for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))),
        default=55,
    )
    header = "\n".join(lines[: min(55, first_def - 1)])
    tail = "\n".join(lines[-45:])
    parts = [header]
    used = len(header) + len(tail) + 200

    # Score top-level classes & functions by relevance to hint
    scored: list[tuple[int, ast.AST]] = []
    for node in tree.body:
        if not isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            continue
        name = node.name
        score = 0
        if name in core_wanted:
            score += 5
        if len(name) >= 3 and name.lower() in hint_lower:
            score += 10
        if isinstance(node, ast.ClassDef):
            for m in node.body:
                if isinstance(m, ast.FunctionDef) and len(m.name) >= 4 and m.name.lower() in hint_lower:
                    score += 4
        if score > 0:
            scored.append((score, node))

    scored.sort(key=lambda x: (-x[0], x[1].lineno))

    # Fallback: include first 2 public classes/functions if nothing matched explicitly
    if not scored:
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and not node.name.startswith("_"):
                scored.append((1, node))
                if len(scored) >= 3:
                    break

    for _, node in scored:
        if used >= budget:
            break
        start = max(0, node.lineno - 1)
        end = node.end_lineno or len(lines)
        seg_lines = lines[start:end]
        seg = "\n".join(seg_lines)
        rem = budget - used
        if len(seg) > rem:
            # For large classes, keep class header + __init__ + methods matching hint
            if isinstance(node, ast.ClassDef):
                chosen = list(seg_lines[: min(45, len(seg_lines))])
                for m in node.body:
                    if not isinstance(m, ast.FunctionDef):
                        continue
                    if m.name == "__init__" or (len(m.name) >= 4 and m.name.lower() in hint_lower):
                        ms = max(0, m.lineno - 1)
                        me = m.end_lineno or len(lines)
                        snippet = lines[ms:me]
                        if len("\n".join(chosen + snippet)) < rem:
                            chosen.append("    # ...")
                            chosen.extend(snippet)
                seg = "\n".join(chosen)
            if len(seg) > rem:
                seg = seg[:rem] + "\n# ... (truncated)"
        parts.append(f"# --- L{node.lineno}-L{end} ---\n{seg}")
        used += len(seg)

    parts.append(f"# --- end of file (last 45 lines) ---\n{tail}")
    return "\n\n".join(parts)
