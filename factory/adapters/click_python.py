"""Production RepoAdapter for `pallets/click` (Python / pytest / native 13-op AST mutation)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..novelty import check_proposal_semantic_novelty
from ..repo_map import map_click_repo
from .base import RepoAdapter, RepoAdapterSpec


class ClickPythonAdapter(RepoAdapter):
    spec = RepoAdapterSpec(
        repo_name="pallets/click",
        language="python",
        test_runner="pytest",
        mutation_engine="kiln-python-ast-13op",
        source_prefix="src/click/",
        test_prefix="tests/",
        build_command="pip install --no-cache-dir -e .",
        test_command="pytest -q",
    )

    def map_repository(self, repo_dir: Path) -> list[dict[str, Any]]:
        return map_click_repo(repo_dir)

    def check_proposal_novelty(self, proposal: dict[str, Any], repo_dir: Path) -> tuple[bool, str]:
        return check_proposal_semantic_novelty(proposal, repo_dir)

    def render_dockerfile(self, repo_url: str, base_commit: str) -> str:
        return (
            "FROM python:3.12.16-slim\n"
            "RUN apt-get update && apt-get install -y --no-install-recommends git less=668-1 \\\n"
            "    && rm -rf /var/lib/apt/lists/*\n"
            "WORKDIR /app/click\n"
            f"RUN git init -q && git remote add origin {repo_url} \\\n"
            f"    && git fetch --depth 1 --quiet origin {base_commit} \\\n"
            "    && git checkout --quiet FETCH_HEAD \\\n"
            "    && git remote remove origin && rm -rf .git/logs .git/packed-refs\n"
            "RUN pip install --no-cache-dir -e . pytest==8.4.1\n"
        )

    def mutation_config(self, patched_files_and_lines: dict[str, list[int]]) -> dict[str, Any]:
        return {
            "engine": self.spec.mutation_engine,
            "min_mutants": 8,
            "max_mutants": 16,
            "min_kill_score": 0.70,
            "operators": [
                "invert_if", "flip_ifexp", "flip_compare", "flip_boolop",
                "flip_unary", "flip_bool", "return_none", "flip_arith",
                "nudge_int", "mutate_str", "drop_raise", "drop_stmt", "flip_loop",
            ],
            "targets": patched_files_and_lines,
        }
