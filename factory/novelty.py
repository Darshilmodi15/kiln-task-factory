"""Upstream & semantic novelty gate.

Two mandatory checks:
1. Upstream test check: run each task's fail_to_pass tests against upstream HEAD (origin/main).
   If any fail_to_pass test already passes upstream -> REJECT.
2. Semantic API-overlap check: grep/AST-verify Click's existing public API at base_commit
   (e.g. Context.call_on_close, Context.with_resource, CliRunner(env=...),
   click.open_file(..., atomic=...)) and drop tasks that duplicate already-existing Click features.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from .config import Config
from .harbor import _env, docker_bind_path
from .package import REPO_DIR

_UPSTREAM_DOCKERFILE = """FROM python:3.12-slim

RUN apt-get update \\
    && apt-get install -y --no-install-recommends git less \\
    && rm -rf /var/lib/apt/lists/*

ARG UPSTREAM_COMMIT
RUN git clone --quiet {repo_url} {repo_dir} \\
    && cd {repo_dir} \\
    && git -c advice.detachedHead=false checkout --quiet "${{UPSTREAM_COMMIT}}" \\
    && test "$(git rev-parse HEAD)" = "${{UPSTREAM_COMMIT}}"

RUN pip install --no-cache-dir -e {repo_dir} pytest==8.4.1

WORKDIR {repo_dir}
"""


def _grep_click_api(repo_dir: Path, rel_file: str, pattern: str) -> list[dict]:
    """Verify an existing Click API symbol actually exists in src/click/ and return file:line hits."""
    path = repo_dir / rel_file
    if not path.is_file():
        return []
    hits = []
    rx = re.compile(pattern)
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if rx.search(line):
            hits.append({"file": rel_file, "line": idx, "text": line.strip()})
    return hits


# Grounded semantic-overlap rules: each rule verifies the existing Click API via real source grep.
_SEMANTIC_RULES = [
    {
        "id": "context-cleanup-lifecycle",
        "modules": {"context", "core"},
        "task_patterns": [
            r"\b(defer_cleanup|on_close|add_cleanup|teardown|lifespan|exit_callback|cleanup\s+callback)\b",
        ],
        "existing_checks": [
            ("src/click/core.py", r"def call_on_close\("),
            ("src/click/core.py", r"def with_resource\("),
        ],
        "explanation": "Click Context already provides `Context.call_on_close(f)` and `Context.with_resource(cm)` for LIFO context teardown/cleanup hooks",
    },
    {
        "id": "clirunner-env-isolation",
        "modules": {"testing"},
        "task_patterns": [
            r"\b(isolated_env|env_context|environment_context|with_env|temporary\s+environment\s+var|temporarily\s+set(?:ting)?\s+(?:and\s+unsetting\s+)?environment\s+variables)\b",
        ],
        "existing_checks": [
            ("src/click/testing.py", r"class CliRunner"),
            ("src/click/testing.py", r"env:\s*cabc\.Mapping\[str,\s*str\s*\|\s*None\]"),
        ],
        "explanation": "Click `CliRunner(env=...)` and `CliRunner.invoke(..., env=...)` already support isolated temporary setting and unsetting (via None) of environment variables",
    },
    {
        "id": "atomic-file-writer",
        "modules": {"utils", "_compat"},
        "task_patterns": [
            r"\b(atomic_file|atomic_open|atomic\s+file\s+(?:write|writer|utility|context\s+manager))\b",
        ],
        "existing_checks": [
            ("src/click/utils.py", r"def open_file\("),
            ("src/click/utils.py", r"atomic:\s*bool\s*=\s*False"),
            ("src/click/_compat.py", r"class _AtomicFile"),
        ],
        "explanation": "Click already provides `click.open_file(..., atomic=True)` (backed by `_AtomicFile`) for atomic temp-file writes with cleanup on exception",
    },
]


def check_proposal_semantic_novelty(proposal: dict, local_repo: Path) -> tuple[bool, str]:
    """Cheap pre-synthesis check rejecting proposals that duplicate existing Click 8.5.1 APIs.

    Running this BEFORE synthesis saves wasted LLM synthesis calls and Docker packaging runs,
    while upstream commit test execution stays post-packaging (since fail_to_pass tests do not
    exist until after synthesis & Docker measurement).
    """
    module = str(proposal.get("module", "")).lower()
    blob = " ".join(
        str(proposal.get(k, "")) for k in ("task_id", "title", "summary", "api_signature")
    )
    for rule in _SEMANTIC_RULES:
        if module and module not in rule["modules"]:
            continue
        matched = [m.group(0) for pat in rule["task_patterns"] for m in re.finditer(pat, blob, flags=re.I)]
        if not matched:
            continue
        evidence: list[dict] = []
        for rel_file, grep_pat in rule["existing_checks"]:
            evidence.extend(_grep_click_api(local_repo, rel_file, grep_pat))
        if evidence:
            locs = ", ".join(f"{e['file']}:L{e['line']}" for e in evidence[:3])
            return (
                False,
                f"pre-synthesis semantic duplicate ({rule['id']}): {rule['explanation']} [{locs}]",
            )
    return True, "no pre-synthesis semantic overlap with existing Click API"


def semantic_novelty_check(task_dir: Path, cfg: Config) -> tuple[bool, str, dict]:
    """Check whether a task duplicates an existing public Click API feature."""
    local_repo = cfg.root / cfg.repo["local_path"]
    meta = tomllib.loads((task_dir / "task.toml").read_text()).get("metadata", {})
    module = str(meta.get("module", "")).lower()
    instruction = (task_dir / "instruction.md").read_text(encoding="utf-8")
    blob = f"{task_dir.name}\n{meta.get('title', '')}\n{instruction}"

    matches: list[dict] = []
    for rule in _SEMANTIC_RULES:
        if module and module not in rule["modules"]:
            continue
        matched_terms: list[str] = []
        for pat in rule["task_patterns"]:
            for m in re.finditer(pat, blob, flags=re.I):
                matched_terms.append(m.group(0))
        if not matched_terms:
            continue
        evidence: list[dict] = []
        for rel_file, grep_pat in rule["existing_checks"]:
            evidence.extend(_grep_click_api(local_repo, rel_file, grep_pat))
        if evidence:
            matches.append({
                "rule_id": rule["id"],
                "matched_terms": sorted(set(matched_terms))[:6],
                "explanation": rule["explanation"],
                "existing_api_evidence": evidence[:5],
            })

    # Also check direct top-level symbol collision in the target module at base_commit
    patch_text = (task_dir / "solution" / "reference.patch").read_text(encoding="utf-8")
    added_defs = re.findall(r"^\+(?:def|class)\s+([A-Za-z][A-Za-z0-9_]*)\b", patch_text, flags=re.M)
    target_files = sorted(set(re.findall(r"^\+\+\+ b/(src/click/\S+\.py)", patch_text, flags=re.M)))
    symbol_collisions: list[dict] = []
    for rel in target_files:
        p = local_repo / rel
        if not p.is_file():
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        existing_top = {
            n.name for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for sym in added_defs:
            if sym in existing_top:
                symbol_collisions.append({"symbol": sym, "file": rel})

    details = {
        "semantic_overlaps": matches,
        "symbol_collisions": symbol_collisions,
    }
    if matches:
        first = matches[0]
        locs = ", ".join(f"{e['file']}:L{e['line']}" for e in first["existing_api_evidence"][:3])
        return (
            False,
            f"semantic duplicate of existing Click API ({first['rule_id']}): {first['explanation']} [{locs}]",
            details,
        )
    if symbol_collisions:
        return (
            False,
            f"top-level symbol already exists in Click: {symbol_collisions}",
            details,
        )
    return True, "no semantic overlap with existing Click public API", details


def resolve_upstream_head(cfg: Config, fetch: bool = True) -> str:
    """Return the pinned 40-char upstream commit SHA (never drifting with origin/main)."""
    pinned = cfg.repo.get("upstream_commit")
    if pinned and len(pinned) == 40:
        return pinned
    local_repo = cfg.root / cfg.repo["local_path"]
    if fetch and cfg.llm.mode != "replay":
        subprocess.run(
            ["git", "fetch", "--quiet", "origin"],
            cwd=local_repo, capture_output=True, text=True,
        )
    for ref in ("origin/main", "origin/HEAD", "refs/remotes/origin/main", "HEAD"):
        p = subprocess.run(
            ["git", "rev-parse", "--verify", ref],
            cwd=local_repo, capture_output=True, text=True,
        )
        if p.returncode == 0 and len(p.stdout.strip()) == 40:
            return p.stdout.strip()
    return cfg.repo["commit"]


def upstream_image(cfg: Config, upstream_commit: str) -> str:
    """Build or reuse a Docker image pinned at upstream's latest commit."""
    tag = f"click-task-factory-upstream:{upstream_commit[:12]}"
    env = _env()
    check = subprocess.run(
        ["docker", "image", "inspect", tag], env=env, capture_output=True, text=True
    )
    if check.returncode == 0:
        return tag

    ctx = cfg.build_dir / "upstream_image"
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / "Dockerfile").write_text(
        _UPSTREAM_DOCKERFILE.format(repo_url=cfg.repo["url"], repo_dir=REPO_DIR)
    )
    proc = subprocess.run(
        [
            "docker", "build", "-q",
            "--build-arg", f"UPSTREAM_COMMIT={upstream_commit}",
            "-t", tag, str(ctx),
        ],
        env=env, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"upstream docker build failed:\n{proc.stderr[-1500:]}")
    return tag


def run_novelty_check(task_dir: Path, cfg: Config, fetch: bool = True) -> tuple[bool, str, dict]:
    """Run BOTH semantic API-overlap check and upstream HEAD test execution."""
    sem_ok, sem_reason, sem_details = semantic_novelty_check(task_dir, cfg)
    if not sem_ok:
        return False, sem_reason, {
            "base_commit": cfg.repo["commit"],
            "semantic_check": {"passed": False, "reason": sem_reason, **sem_details},
        }

    upstream_sha = resolve_upstream_head(cfg, fetch=fetch)
    image = upstream_image(cfg, upstream_sha)
    f2p = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text())

    out = cfg.build_dir / "novelty" / task_dir.name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    script = f"""
set -u
cd {REPO_DIR}
cp /tests/test_feature_*.py tests/
RESULTS_PATH=/out/upstream.json PYTHONPATH=/tests \\
  python -m pytest -p results_plugin -p no:cacheprovider -q \\
  --continue-on-collection-errors tests/test_feature_*.py > /out/pytest.txt 2>&1
exit 0
"""
    proc = subprocess.run(
        [
            "docker", "run", "--rm", "--network", "none",
            "-v", f"{docker_bind_path(task_dir / 'tests')}:/tests:ro",
            "-v", f"{docker_bind_path(out)}:/out",
            image, "bash", "-c", script,
        ],
        env=_env(), capture_output=True, text=True,
    )
    res_file = out / "upstream.json"
    if proc.returncode != 0 or not res_file.exists():
        return False, f"novelty run crashed (exit {proc.returncode})", {"stderr": proc.stderr[-500:]}

    results = json.loads(res_file.read_text())
    passed_on_upstream = [t for t in f2p if results.get(t) == "passed"]
    all_pass = len(passed_on_upstream) == len(f2p) and len(f2p) > 0
    any_pass = len(passed_on_upstream) > 0

    details = {
        "base_commit": cfg.repo["commit"],
        "upstream_commit": upstream_sha,
        "upstream_ahead_of_base": upstream_sha != cfg.repo["commit"],
        "fail_to_pass_total": len(f2p),
        "passed_on_upstream": len(passed_on_upstream),
        "passed_tests": passed_on_upstream,
        "semantic_check": {"passed": True, "reason": sem_reason, **sem_details},
    }
    if any_pass:
        reason = (
            f"{len(passed_on_upstream)}/{len(f2p)} fail_to_pass tests already pass on "
            f"upstream {upstream_sha[:10]}" + (" (ALL pass)" if all_pass else "")
        )
        return False, reason, details
    return (
        True,
        f"0/{len(f2p)} fail_to_pass pass on upstream {upstream_sha[:10]}; no semantic API overlap",
        details,
    )
