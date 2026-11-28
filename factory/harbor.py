"""Thin wrapper around the Harbor CLI: run an agent on a task and collect per-trial rewards."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

DOCKER_DESKTOP_BIN = "/Applications/Docker.app/Contents/Resources/bin"


@dataclass
class TrialResult:
    trial: str
    reward: float | None
    grade: dict | None = None
    exception: str | None = None


@dataclass
class HarborRun:
    agent: str
    out_dir: Path
    command: str
    returncode: int
    duration_sec: float
    trials: list[TrialResult] = field(default_factory=list)

    @property
    def rewards(self) -> list[float | None]:
        return [t.reward for t in self.trials]


def _env() -> dict:
    env = dict(os.environ)
    extra = [str(Path.home() / ".local/bin"), DOCKER_DESKTOP_BIN]
    env["PATH"] = os.pathsep.join([env.get("PATH", "")] + extra)
    return env


def docker_bind_path(path: Path) -> str:
    """Resolve a bind-mount path for Docker-out-of-Docker when HOST_WORKSPACE is set."""
    resolved = path.resolve()
    host_ws = os.environ.get("HOST_WORKSPACE")
    container_ws = os.environ.get("CONTAINER_WORKSPACE")
    if host_ws and container_ws:
        try:
            rel = resolved.relative_to(Path(container_ws).resolve())
            return str(Path(host_ws) / rel)
        except ValueError:
            pass
    return str(resolved)


def harbor_bin(env: dict) -> str:
    found = shutil.which("harbor", path=env["PATH"])
    if not found:
        raise RuntimeError("harbor CLI not found; install with: uv tool install 'harbor==0.25.*'")
    return found


def run_agent(
    task_dir: Path,
    agent: str,
    jobs_dir: Path,
    run_name: str,
    attempts: int = 1,
    no_delete: bool = True,
) -> HarborRun:
    """Execute Harbor using the official guide command shape:
       harbor run -p <task_dir> -a <agent> -k <attempts> -o <out_dir> [--no-delete] -y
    """
    env = _env()
    out_dir = jobs_dir / run_name
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        harbor_bin(env), "run",
        "-p", str(task_dir),
        "-a", agent,
        "-k", str(attempts),
        "-o", str(out_dir),
    ]
    if no_delete:
        cmd.append("--no-delete")
    cmd.append("-y")

    display_cmd = shlex.join(["harbor", *cmd[1:]])
    start = time.monotonic()
    proc = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    duration = time.monotonic() - start
    (out_dir / "factory_harbor_stdout.txt").write_text(
        f"$ {display_cmd}\n\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )

    run = HarborRun(
        agent=agent,
        out_dir=out_dir,
        command=display_cmd,
        returncode=proc.returncode,
        duration_sec=duration,
    )
    # Harbor writes <out_dir>/<timestamp>/<trial_name>/result.json
    for result_file in sorted(out_dir.rglob("result.json")):
        try:
            data = json.loads(result_file.read_text())
        except json.JSONDecodeError:
            continue
        if "trial_name" not in data:
            continue
        trial_dir = result_file.parent
        reward_file = trial_dir / "verifier" / "reward.txt"
        grade_file = trial_dir / "verifier" / "grade.json"
        reward = None
        if reward_file.exists():
            try:
                reward = float(reward_file.read_text().strip())
            except ValueError:
                reward = None
        grade = json.loads(grade_file.read_text()) if grade_file.exists() else None
        exc = None
        if data.get("exception_info"):
            exc = str(data["exception_info"].get("exception_type") or data["exception_info"])[:300]
        run.trials.append(TrialResult(trial=trial_dir.name, reward=reward, grade=grade, exception=exc))
    return run
