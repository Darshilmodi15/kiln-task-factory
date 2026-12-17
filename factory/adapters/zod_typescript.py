"""TypeScript RepoAdapter blueprint for `colinhacks/zod` (pnpm / vitest / Stryker mutation).

Demonstrates how Kiln onboards a TypeScript repository by implementing the exact 6-hook
RepoAdapter contract without changing Harbor orchestration, integrity audits, diversity
selection, SHA-256 offline replay, or SWE-bench manifest export.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .base import RepoAdapter, RepoAdapterSpec

_ZOD_EXISTING_API_PATTERNS: list[tuple[str, str, str]] = [
    (
        "zod-safe-parse",
        r"\b(safeParse|safeParseAsync)\b",
        "Zod already provides `.safeParse()` and `.safeParseAsync()` on all schemas.",
    ),
    (
        "zod-brand-refine-transform",
        r"\b(superRefine|pipe|preprocess|coerce)\b",
        "Zod already provides `.superRefine()`, `.pipe()`, `z.preprocess()`, and `z.coerce`.",
    ),
]


class ZodTypeScriptAdapter(RepoAdapter):
    spec = RepoAdapterSpec(
        repo_name="colinhacks/zod",
        language="typescript",
        test_runner="vitest",
        mutation_engine="stryker-js",
        source_prefix="packages/zod/src/",
        test_prefix="packages/zod/src/",
        build_command="pnpm install --frozen-lockfile && pnpm build",
        test_command="pnpm vitest run --reporter=json",
    )

    def map_repository(self, repo_dir: Path) -> list[dict[str, Any]]:
        """Scan TypeScript source files under packages/zod/src/ (or src/) for exported symbols."""
        src_root = repo_dir / "packages" / "zod" / "src"
        if not src_root.is_dir():
            src_root = repo_dir / "src"
        if not src_root.is_dir():
            return []
        areas: list[dict[str, Any]] = []
        export_re = re.compile(r"export\s+(?:async\s+)?(?:function|class|const|interface|type)\s+([A-Za-z0-9_]+)")
        for ts_file in sorted(src_root.rglob("*.ts")):
            if ts_file.name.endswith(".test.ts") or ts_file.name.endswith(".d.ts"):
                continue
            text = ts_file.read_text(encoding="utf-8", errors="replace")
            symbols = sorted(set(export_re.findall(text)))[:40]
            rel = ts_file.relative_to(repo_dir).as_posix()
            areas.append({
                "module": ts_file.stem,
                "file": rel,
                "lines": len(text.splitlines()),
                "exports": symbols,
            })
        return areas

    def check_proposal_novelty(self, proposal: dict[str, Any], repo_dir: Path) -> tuple[bool, str]:
        blob = " ".join(str(proposal.get(k, "")) for k in ("task_id", "title", "summary", "api_signature"))
        for rule_id, pat, msg in _ZOD_EXISTING_API_PATTERNS:
            if re.search(pat, blob, flags=re.I):
                return False, f"semantic duplicate of existing Zod API ({rule_id}): {msg}"
        return True, "no semantic overlap with known existing Zod APIs"

    def render_dockerfile(self, repo_url: str, base_commit: str) -> str:
        return (
            "FROM node:22-slim\n"
            "RUN apt-get update && apt-get install -y --no-install-recommends git \\\n"
            "    && rm -rf /var/lib/apt/lists/* && corepack enable\n"
            "WORKDIR /app/zod\n"
            f"RUN git init -q && git remote add origin {repo_url} \\\n"
            f"    && git fetch --depth 1 --quiet origin {base_commit} \\\n"
            "    && git checkout --quiet FETCH_HEAD \\\n"
            "    && git remote remove origin && rm -rf .git/logs .git/packed-refs\n"
            "RUN pnpm install --frozen-lockfile && pnpm build\n"
        )

    def mutation_config(self, patched_files_and_lines: dict[str, list[int]]) -> dict[str, Any]:
        """Generate line-scoped Stryker config targeting ONLY patched TypeScript lines."""
        mutate_globs: list[str] = []
        for rel, lines in sorted(patched_files_and_lines.items()):
            if lines:
                mutate_globs.append(f"{rel}:{min(lines)}-{max(lines)}")
        return {
            "engine": self.spec.mutation_engine,
            "testRunner": "vitest",
            "checkers": ["typescript"],
            "mutate": mutate_globs,
            "thresholds": {"high": 80, "low": 70, "break": 70},
            "min_mutants": 8,
            "max_mutants": 16,
        }
