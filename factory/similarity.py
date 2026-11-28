"""Pairwise patch and instruction similarity metrics for diversity evidence."""

from __future__ import annotations

import difflib
import math
import re
from collections import Counter
from pathlib import Path


def _word_tokens(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{1,}", text.lower())


def _patch_added_code(patch_text: str) -> str:
    lines = []
    for raw in patch_text.splitlines():
        if raw.startswith("+") and not raw.startswith("+++"):
            s = raw[1:].strip()
            if s and not s.startswith("#"):
                lines.append(s)
    return "\n".join(lines)


def _cosine_similarity(tokens_a: list[str], tokens_b: list[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    ca, cb = Counter(tokens_a), Counter(tokens_b)
    dot = sum(ca[k] * cb[k] for k in ca.keys() & cb.keys())
    na = math.sqrt(sum(v * v for v in ca.values()))
    nb = math.sqrt(sum(v * v for v in cb.values()))
    return round(dot / (na * nb), 4) if (na and nb) else 0.0


def _jaccard_similarity(tokens_a: list[str], tokens_b: list[str]) -> float:
    sa, sb = set(tokens_a), set(tokens_b)
    if not sa or not sb:
        return 0.0
    return round(len(sa & sb) / len(sa | sb), 4)


def compute_similarity_report(records: list[dict]) -> dict:
    """Compute pairwise patch similarity and instruction similarity across task records."""
    items = []
    for r in records:
        tdir = r.get("task_dir")
        if not tdir:
            continue
        p = Path(tdir)
        inst_file = p / "instruction.md"
        patch_file = p / "solution" / "reference.patch"
        if not (inst_file.exists() and patch_file.exists()):
            continue
        inst_text = inst_file.read_text(encoding="utf-8")
        patch_code = _patch_added_code(patch_file.read_text(encoding="utf-8"))
        items.append({
            "task_id": r["task_id"],
            "inst_tokens": _word_tokens(inst_text),
            "patch_tokens": _word_tokens(patch_code),
            "patch_code": patch_code,
        })

    ids = [it["task_id"] for it in items]
    n = len(items)
    patch_matrix: dict[str, dict[str, float]] = {tid: {} for tid in ids}
    inst_matrix: dict[str, dict[str, float]] = {tid: {} for tid in ids}
    patch_pairs: list[float] = []
    inst_pairs: list[float] = []

    for i in range(n):
        for j in range(n):
            ti, tj = ids[i], ids[j]
            if i == j:
                patch_matrix[ti][tj] = 1.0
                inst_matrix[ti][tj] = 1.0
                continue
            # Patch similarity: blend token Jaccard + SequenceMatcher on added lines
            pj = _jaccard_similarity(items[i]["patch_tokens"], items[j]["patch_tokens"])
            ps = difflib.SequenceMatcher(None, items[i]["patch_code"], items[j]["patch_code"]).ratio()
            p_sim = round(0.5 * pj + 0.5 * ps, 4)
            # Instruction similarity: word cosine
            i_sim = _cosine_similarity(items[i]["inst_tokens"], items[j]["inst_tokens"])
            patch_matrix[ti][tj] = p_sim
            inst_matrix[ti][tj] = i_sim
            if i < j:
                patch_pairs.append(p_sim)
                inst_pairs.append(i_sim)

    return {
        "task_ids": ids,
        "patch_similarity": {
            "metric": "0.5 * token_jaccard + 0.5 * sequence_ratio on added patch lines",
            "max_off_diagonal": round(max(patch_pairs), 4) if patch_pairs else 0.0,
            "mean_off_diagonal": round(sum(patch_pairs) / len(patch_pairs), 4) if patch_pairs else 0.0,
            "matrix": patch_matrix,
        },
        "instruction_similarity": {
            "metric": "word-token cosine similarity on instruction.md",
            "max_off_diagonal": round(max(inst_pairs), 4) if inst_pairs else 0.0,
            "mean_off_diagonal": round(sum(inst_pairs) / len(inst_pairs), 4) if inst_pairs else 0.0,
            "matrix": inst_matrix,
        },
    }
