"""Turn a candidate (instruction + reference patch + feature tests) into a Harbor task package.

Candidate folder layout (produced by the generator, or by hand for examples):
    candidate.toml    task_id, title, module, behavior_type, tags, difficulty
    instruction.md    the only file the solving agent sees
    reference.patch   git diff against base_commit, touching src/ only
    test_feature.py   new pytest tests for the feature

fail_to_pass / pass_to_pass are never written by hand or by the model: they are measured by
running the full click suite in Docker before and after applying the reference patch.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config
from .harbor import _env, docker_bind_path

TEMPLATES = Path(__file__).parent / "templates"
REPO_DIR = "/app/click"
LICENSE = "BSD-3-Clause"


class PackagingError(RuntimeError):
    pass


@dataclass
class Candidate:
    task_id: str
    title: str
    module: str
    behavior_type: str
    instruction: str
    patch: str
    feature_tests: str
    tags: list[str] = field(default_factory=list)
    difficulty: str = "medium"
    source: str = "generated"

    @classmethod
    def load(cls, folder: Path) -> "Candidate":
        meta = tomllib.loads((folder / "candidate.toml").read_text())
        return cls(
            instruction=(folder / "instruction.md").read_text(),
            patch=(folder / "reference.patch").read_text(),
            feature_tests=(folder / "test_feature.py").read_text(),
            **meta,
        )


def _render(text: str, cfg: Config) -> str:
    repo = cfg.repo
    return (
        text.replace("{{BASE_COMMIT}}", repo["commit"])
        .replace("{{BASE_TAG}}", repo["tag"])
        .replace("{{REPO_NAME}}", repo["name"])
        .replace("{{REPO_URL}}", repo["url"])
        .replace("{{REPO_DIR}}", REPO_DIR)
    )


def _slug(task_id: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", task_id.lower())


def _check_patch(patch: str) -> None:
    files = re.findall(r"^diff --git a/(\S+) b/", patch, flags=re.M)
    if not files:
        raise PackagingError("reference.patch contains no file diffs")
    bad = [f for f in files if not f.startswith("src/click/")]
    if bad:
        raise PackagingError(f"reference.patch may only touch src/click/, also touches: {bad}")


def _task_toml(c: Candidate, cfg: Config) -> str:
    repo = cfg.repo
    tags = ", ".join(json.dumps(t) for t in [c.module, c.behavior_type, *c.tags])
    return f'''schema_version = "1.4"
artifacts = []

[metadata]
task_id = {json.dumps(c.task_id)}
title = {json.dumps(c.title)}
repo = {json.dumps(repo["name"])}
repo_url = {json.dumps(repo["url"])}
base_tag = {json.dumps(repo["tag"])}
base_commit = {json.dumps(repo["commit"])}
license = "{LICENSE}"
task_type = "feature"
module = {json.dumps(c.module)}
behavior_type = {json.dumps(c.behavior_type)}
difficulty = {json.dumps(c.difficulty)}
tags = [{tags}]
source = {json.dumps(c.source)}
generator = "click-task-factory"

[verifier]
timeout_sec = 900.0
# shared: the verifier must test the solver's modified repository in place
environment_mode = "shared"
collect = []

[verifier.env]

[agent]
timeout_sec = 1800.0

[environment]
network_mode = "no-network"
build_timeout_sec = 900.0
os = "linux"
mcp_servers = []

[environment.env]

[solution.env]
'''


def write_task(c: Candidate, cfg: Config, out_root: Path) -> Path:
    _check_patch(c.patch)
    task_dir = out_root / c.task_id
    if task_dir.exists():
        shutil.rmtree(task_dir)
    for sub in ("environment", "solution", "tests"):
        (task_dir / sub).mkdir(parents=True)

    (task_dir / "instruction.md").write_text(c.instruction.strip() + "\n")
    (task_dir / "task.toml").write_text(_task_toml(c, cfg))
    (task_dir / "environment" / "Dockerfile").write_text(
        _render((TEMPLATES / "environment" / "Dockerfile").read_text(), cfg)
    )
    (task_dir / "solution" / "reference.patch").write_text(c.patch)
    for name, sub in [("solve.sh", "solution"), ("test.sh", "tests")]:
        dst = task_dir / sub / name
        dst.write_text(_render((TEMPLATES / sub / name).read_text(), cfg))
        dst.chmod(0o755)
    for name in ("results_plugin.py", "grade.py"):
        shutil.copy(TEMPLATES / "tests" / name, task_dir / "tests" / name)
    (task_dir / "tests" / f"test_feature_{_slug(c.task_id)}.py").write_text(c.feature_tests)
    return task_dir


# ---- measuring fail_to_pass / pass_to_pass ----------------------------------------------------

_MEASURE_SCRIPT = f"""
set -u
cd {REPO_DIR}
cp /tests/test_feature_*.py tests/
run() {{
  RESULTS_PATH=/out/$1.json PYTHONPATH=/tests python -m pytest -p results_plugin \\
    -p no:cacheprovider -q --continue-on-collection-errors tests > /out/$1.txt 2>&1
}}
run before
git apply --whitespace=nowarn /solution/reference.patch 2> /out/apply.txt || exit 3
run after
exit 0
"""


def base_image(task_dir: Path, cfg: Config) -> str:
    tag = f"click-task-factory-base:{cfg.repo['commit'][:12]}"
    env = _env()
    proc = subprocess.run(
        ["docker", "build", "-q", "-t", tag, str(task_dir / "environment")],
        env=env, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise PackagingError(f"docker build failed:\n{proc.stderr[-2000:]}")
    return tag


def measure_test_lists(task_dir: Path, cfg: Config) -> dict:
    """Run the suite before/after the reference patch and write fail_to_pass / pass_to_pass."""
    image = base_image(task_dir, cfg)
    out = cfg.build_dir / "measure" / task_dir.name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    proc = subprocess.run(
        [
            "docker", "run", "--rm", "--network", "none",
            "-v", f"{docker_bind_path(task_dir / 'tests')}:/tests:ro",
            "-v", f"{docker_bind_path(task_dir / 'solution')}:/solution:ro",
            "-v", f"{docker_bind_path(out)}:/out",
            image, "bash", "-c", _MEASURE_SCRIPT,
        ],
        env=_env(), capture_output=True, text=True,
    )
    if proc.returncode == 3:
        raise PackagingError(f"reference.patch does not apply:\n{(out / 'apply.txt').read_text()[-2000:]}")
    if proc.returncode != 0 or not (out / "after.json").exists():
        after_txt = (out / "after.txt").read_text()[-500:] if (out / "after.txt").exists() else ""
        raise PackagingError(
            f"measurement run produced no results (exit {proc.returncode}): "
            f"{(after_txt or proc.stderr[-500:]).strip()}"
        )

    before = json.loads((out / "before.json").read_text())
    after = json.loads((out / "after.json").read_text())
    feature_prefix = "tests/test_feature_"
    feature_ids = sorted(t for t in after if t.startswith(feature_prefix))
    existing_ids = sorted(t for t in after if not t.startswith(feature_prefix))

    f2p = [t for t in feature_ids if before.get(t) != "passed" and after[t] == "passed"]
    feature_p2p = [t for t in feature_ids if before.get(t) == "passed" and after[t] == "passed"]
    p2p = sorted(
        [t for t in existing_ids if before.get(t) == "passed" and after[t] == "passed"]
        + feature_p2p
    )
    stats = {
        "feature_tests": len(feature_ids),
        "fail_to_pass": len(f2p),
        "pass_to_pass": len(p2p),
        "feature_pass_before_patch": feature_p2p,
        "feature_fail_after_patch": [t for t in feature_ids if after[t] != "passed"],
        "regressions_broken_by_patch": [
            t for t in existing_ids if before.get(t) == "passed" and after[t] != "passed"
        ],
        "measure_dir": str(out),
    }
    problems = []
    if not feature_ids:
        problems.append("no feature tests were collected")
    if len(f2p) < 4:
        problems.append(
            f"too few fail_to_pass tests ({len(f2p)} < 4; {len(feature_p2p)} already passed before patch)"
        )
    if stats["feature_fail_after_patch"]:
        problems.append(f"feature tests fail even with the patch: {stats['feature_fail_after_patch'][:5]}")
    if stats["regressions_broken_by_patch"]:
        problems.append(f"patch breaks existing tests: {stats['regressions_broken_by_patch'][:5]}")
    if problems:
        raise PackagingError("; ".join(problems))

    (task_dir / "tests" / "fail_to_pass.json").write_text(json.dumps(f2p, indent=1))
    (task_dir / "tests" / "pass_to_pass.json").write_text(json.dumps(p2p, indent=1))
    return stats
