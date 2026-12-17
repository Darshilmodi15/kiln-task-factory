"""Plain-text delimited block parser for LLM code/spec outputs.

Avoids JSON string-escaping failures when models emit raw Python code, docstrings,
backslashes, and Markdown code fences. Also tolerates minor marker variations
(e.g. `=======` / `>>>>>>> REPLACE` in addition to `===REPLACEMENT` / `>>>END_EDIT`).
"""

from __future__ import annotations

import re

_EDIT_RE = re.compile(
    r"===EDIT:\s*([^\n=]+?)\s*===\s*\n"
    r"(?:```[a-zA-Z0-9_-]*\n)?"
    r"<{3,}\s*(?:TARGET|SEARCH)?\s*\n"
    r"(.*?)\n"
    r"(?:===\s*REPLACEMENT|={5,})\s*\n"
    r"(.*?)\n"
    r">{3,}\s*(?:END_EDIT|REPLACE|END)?[^\n]*",
    flags=re.S,
)


def strip_think(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def _strip_code_fence(block: str) -> str:
    s = block.strip()
    m = re.match(r"^```[a-zA-Z0-9_-]*\n(.*)\n```$", s, flags=re.S)
    return m.group(1) if m else s


def parse_edits(text: str) -> list[dict]:
    cleaned = strip_think(text)
    edits: list[dict] = []
    for m in _EDIT_RE.finditer(cleaned):
        rel = m.group(1).strip().strip("`")
        target = m.group(2)
        replacement = m.group(3)
        edits.append({"file": rel, "target": target, "replacement": replacement})
    return edits


def parse_synthesis_blocks(text: str) -> tuple[str, list[dict], str]:
    """Return (instruction_md, edits, test_feature_py) from delimited synthesis output."""
    cleaned = strip_think(text)
    inst_m = re.search(
        r"===INSTRUCTION===\s*\n(.*?)(?=\n===EDIT:|\n===TESTS===|\n===END===|\Z)",
        cleaned,
        flags=re.S,
    )
    tests_m = re.search(
        r"===TESTS===\s*\n(.*?)(?=\n===END===|\n>{3,}\s*(?:END_EDIT|END_TESTS|END)\b|\Z)",
        cleaned,
        flags=re.S,
    )
    instruction = inst_m.group(1).strip() if inst_m else ""
    edits = parse_edits(cleaned)
    tests = _strip_code_fence(tests_m.group(1)) if tests_m else ""
    tests = re.sub(r"\n?`{0,3}\s*>{3,}\s*(?:END_EDIT|END_TESTS|END)[^\n]*$", "", tests).strip()
    return instruction, edits, tests


def parse_solver_blocks(text: str) -> tuple[str, list[dict]]:
    cleaned = strip_think(text)
    notes_m = re.search(
        r"===NOTES===\s*\n(.*?)(?=\n===EDIT:|\n===END===|\Z)",
        cleaned,
        flags=re.S,
    )
    notes = notes_m.group(1).strip() if notes_m else ""
    edits = parse_edits(cleaned)
    return notes, edits
