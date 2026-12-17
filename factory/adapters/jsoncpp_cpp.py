"""C++ RepoAdapter blueprint for `open-source-parsers/jsoncpp` (CMake / ctest / Mull LLVM mutation).

Demonstrates how Kiln onboards a compiled C++ repository by implementing the exact 6-hook
RepoAdapter contract while reusing Kiln's language-agnostic validation, replay, and reporting core.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .base import RepoAdapter, RepoAdapterSpec

_JSONCPP_EXISTING_API_PATTERNS: list[tuple[str, str, str]] = [
    (
        "jsoncpp-builder-stream",
        r"\b(CharReaderBuilder|StreamWriterBuilder|parseFromStream|writeString)\b",
        "JsonCpp already provides CharReaderBuilder, StreamWriterBuilder, parseFromStream, and writeString.",
    ),
]


class JsonCppAdapter(RepoAdapter):
    spec = RepoAdapterSpec(
        repo_name="open-source-parsers/jsoncpp",
        language="cpp",
        test_runner="ctest",
        mutation_engine="mull-llvm",
        source_prefix="src/lib_json/",
        test_prefix="src/test_lib_json/",
        build_command="cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j",
        test_command="ctest --test-dir build --output-on-failure",
    )

    def validate_edit_paths(self, rel_paths: list[str]) -> str | None:
        if not rel_paths:
            return "no target files provided"
        allowed = ("src/lib_json/", "include/json/")
        for rel in rel_paths:
            if ".." in rel or not rel.startswith(allowed):
                return f"disallowed edit path {rel!r} (must start with {allowed})"
        return None

    def map_repository(self, repo_dir: Path) -> list[dict[str, Any]]:
        """Scan C++ headers and implementation units under include/json/ and src/lib_json/."""
        areas: list[dict[str, Any]] = []
        sym_re = re.compile(r"\b(?:class|struct)\s+(?:JSON_API\s+)?([A-Za-z_][A-Za-z0-9_]*)\b")
        for sub in ("include/json", "src/lib_json"):
            d = repo_dir / sub
            if not d.is_dir():
                continue
            for fp in sorted(d.glob("*")):
                if fp.suffix not in (".h", ".cpp"):
                    continue
                text = fp.read_text(encoding="utf-8", errors="replace")
                areas.append({
                    "module": fp.stem,
                    "file": fp.relative_to(repo_dir).as_posix(),
                    "lines": len(text.splitlines()),
                    "symbols": sorted(set(sym_re.findall(text)))[:40],
                })
        return areas

    def check_proposal_novelty(self, proposal: dict[str, Any], repo_dir: Path) -> tuple[bool, str]:
        blob = " ".join(str(proposal.get(k, "")) for k in ("task_id", "title", "summary", "api_signature"))
        for rule_id, pat, msg in _JSONCPP_EXISTING_API_PATTERNS:
            if re.search(pat, blob, flags=re.I):
                return False, f"semantic duplicate of existing JsonCpp API ({rule_id}): {msg}"
        return True, "no semantic overlap with known existing JsonCpp APIs"

    def render_dockerfile(self, repo_url: str, base_commit: str) -> str:
        return (
            "FROM gcc:13-bookworm\n"
            "RUN apt-get update && apt-get install -y --no-install-recommends git cmake ninja-build \\\n"
            "    && rm -rf /var/lib/apt/lists/*\n"
            "WORKDIR /app/jsoncpp\n"
            f"RUN git init -q && git remote add origin {repo_url} \\\n"
            f"    && git fetch --depth 1 --quiet origin {base_commit} \\\n"
            "    && git checkout --quiet FETCH_HEAD \\\n"
            "    && git remote remove origin && rm -rf .git/logs .git/packed-refs\n"
            "RUN cmake -B build -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build -j\n"
        )

    def mutation_config(self, patched_files_and_lines: dict[str, list[int]]) -> dict[str, Any]:
        """Generate Mull LLVM bitcode mutation config scoped to patched C++ files."""
        return {
            "engine": self.spec.mutation_engine,
            "compiler_flags": ["-fpass-plugin=/usr/lib/mull-ir-frontend", "-g", "-grecord-command-line"],
            "mutators": ["cxx_eq_to_ne", "cxx_lt_to_ge", "cxx_add_to_sub", "cxx_remove_negation", "cxx_replace_scalar_call"],
            "include_paths": sorted(patched_files_and_lines.keys()),
            "patched_lines": patched_files_and_lines,
            "min_mutants": 8,
            "min_kill_score": 0.70,
        }
