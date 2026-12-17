"""Pluggable RepoAdapter contract for onboarding any codebase into Kiln.

Roughly 80% of Kiln (Harbor orchestration, flake verification, shallow-clone leak audits,
tamper/cheater integrity checks, deterministic diversity selection, SHA-256 offline replay,
SWE-bench manifest export, and the static Explorer) is language- and repo-agnostic.

Onboarding a new open-source or private enterprise repository requires implementing ONLY
this 6-hook `RepoAdapter` interface (~120-180 lines per language/repo):
  1. `spec`                 - language, build/test runner, mutation engine, editable source prefix
  2. `map_repository()`     - parse source files into functional areas & public symbols
  3. `validate_edit_paths()` & `check_code_safety()` - static scope & security guardrails
  4. `check_proposal_novelty()` - cheap pre-synthesis semantic duplicate check against existing APIs
  5. `render_dockerfile()` & `render_test_script()` - 1-commit shallow container + anti-tamper test harness
  6. `mutation_config()`    - patched-line mutation engine plan (Python AST / Stryker / Mull)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RepoAdapterSpec:
    repo_name: str
    language: str
    test_runner: str
    mutation_engine: str
    source_prefix: str
    test_prefix: str
    build_command: str
    test_command: str


class RepoAdapter(ABC):
    """Abstract adapter isolating the ~20% language/repository-specific logic in Kiln."""

    spec: RepoAdapterSpec

    @abstractmethod
    def map_repository(self, repo_dir: Path) -> list[dict[str, Any]]:
        """Return structured functional areas (module, file, classes, functions) for proposals."""

    def validate_edit_paths(self, rel_paths: list[str]) -> str | None:
        """Return an error message if any edited file leaves the allowed source tree."""
        if not rel_paths:
            return "no target files provided"
        prefix = self.spec.source_prefix
        for rel in rel_paths:
            if ".." in rel or not rel.startswith(prefix):
                return f"disallowed edit path {rel!r} (must start with {prefix!r})"
        return None

    @abstractmethod
    def check_proposal_novelty(self, proposal: dict[str, Any], repo_dir: Path) -> tuple[bool, str]:
        """Cheap pre-synthesis check rejecting proposals that duplicate existing repo APIs."""

    @abstractmethod
    def render_dockerfile(self, repo_url: str, base_commit: str) -> str:
        """Render a shallow 1-commit Dockerfile with zero future git history."""

    @abstractmethod
    def mutation_config(self, patched_files_and_lines: dict[str, list[int]]) -> dict[str, Any]:
        """Return language-specific patched-line mutation configuration."""
