from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .config import Config
from .explorer import collect_explorer_data, render_explorer_html

LOCALHOST_ONLY = "127.0.0.1"
CONTAINER_HOST = "0.0.0.0"
ALLOWED_ACTIONS = frozenset({"nop", "oracle", "quick_replay", "unit_tests"})
DOCKER_REQUIRED_ACTIONS = frozenset({"nop", "oracle", "quick_replay"})
DEFAULT_TIMEOUTS = {
    "nop": 600,
    "oracle": 600,
    "quick_replay": 900,
    "unit_tests": 120,
}


def is_running_in_container() -> bool:
    """Detect if running inside a Docker/OCI container."""
    if os.environ.get("FACTORY_IN_CONTAINER") == "1":
        return True
    if Path("/.dockerenv").exists():
        return True
    cgroup = Path("/proc/1/cgroup")
    if cgroup.is_file():
        try:
            text = cgroup.read_text(encoding="utf-8", errors="ignore")
            if any(k in text for k in ("docker", "containerd", "kubepods")):
                return True
        except OSError:
            pass
    return False


def is_allowed_host_header(host_header: str | None, bound_port: int) -> bool:
    """Allow only localhost, 127.0.0.1, or [::1] (with the server's port, or bare for 80/443)."""
    if not host_header:
        return False
    h = host_header.strip().lower()
    allowed = {
        f"127.0.0.1:{bound_port}",
        f"localhost:{bound_port}",
        f"[::1]:{bound_port}",
    }
    if bound_port in (80, 443):
        allowed.update({"127.0.0.1", "localhost", "[::1]"})
    return h in allowed


def is_allowed_origin_header(origin_header: str | None, bound_port: int) -> bool:
    """If an Origin header is sent on a state-changing request, require localhost."""
    if not origin_header:
        return True
    o = origin_header.strip().lower()
    return o in {
        f"http://127.0.0.1:{bound_port}",
        f"http://localhost:{bound_port}",
        f"http://[::1]:{bound_port}",
    }


def check_docker_available() -> tuple[bool, str]:
    """Return (ok, message) indicating whether the Docker daemon is reachable."""
    try:
        proc = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
        )
    except FileNotFoundError:
        return False, "Docker CLI not found in PATH. Install Docker or run inside the factory image."
    except subprocess.TimeoutExpired:
        return False, "Docker daemon did not respond within 5s. Ensure Docker is running."
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        hint = detail[-1][:180] if detail else "daemon unreachable"
        return (
            False,
            f"Docker is not running or socket is unreachable ({hint}). "
            "Start Docker Desktop or mount -v /var/run/docker.sock:/var/run/docker.sock.",
        )
    return True, "ok"


def get_allowed_task_ids(cfg: Config) -> list[str]:
    """Return the exact list of selected task IDs from reports/selection.json."""
    for cand in (cfg.reports_dir / "selection.json", cfg.root / "reports" / "selection.json"):
        if cand.exists():
            data = json.loads(cand.read_text(encoding="utf-8"))
            ids = [r["task_id"] for r in data.get("selected", []) if r.get("task_id")]
            if ids:
                return ids
    return []


def build_allowed_command(
    action: str, task_id: str, cfg: Config
) -> tuple[list[str], dict[str, str], Path | None]:
    """Validate (action, task_id) against a strict allowlist and return (argv, env_overrides, harbor_out_dir)."""
    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"disallowed action: {action!r}")

    selected_ids = get_allowed_task_ids(cfg)

    if action in ("nop", "oracle"):
        if not task_id or task_id not in selected_ids:
            raise ValueError(f"task_id {task_id!r} is not in the selected allowlist")
        task_dir = cfg.tasks_dir / task_id
        if not task_dir.is_dir():
            task_dir = cfg.root / "tasks" / task_id
        if not task_dir.is_dir():
            raise ValueError(f"task directory not found: {task_id}")
        out_dir = cfg.jobs_dir / f"serve_{task_id}__{action}_{int(time.time())}"
        argv = [
            "harbor",
            "run",
            "-p",
            str(task_dir),
            "-a",
            action,
            "-k",
            "1",
            "-o",
            str(out_dir),
            "--no-delete",
            "-y",
        ]
        return argv, {}, out_dir

    if task_id:
        raise ValueError(f"action {action!r} does not accept a task_id")

    if action == "quick_replay":
        replay_out = cfg.jobs_dir / "serve_quick_replay"
        argv = [
            sys.executable,
            "-m",
            "factory.cli",
            "--out-dir",
            str(replay_out),
            "--seed",
            str(cfg.seed),
            "run",
            "--quick",
        ]
        return argv, {"FACTORY_LLM_MODE": "replay"}, None

    argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests_factory"]
    return argv, {}, None


def _extract_latest_reward(harbor_out_dir: Path | None) -> float | None:
    if harbor_out_dir is None or not harbor_out_dir.exists():
        return None
    candidates = sorted(
        harbor_out_dir.rglob("result.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for p in candidates:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        vr = data.get("verifier_result") or {}
        rewards = vr.get("rewards") or {}
        if "reward" in rewards and rewards["reward"] is not None:
            return float(rewards["reward"])
    return None


@dataclass
class JobState:
    job_id: str
    action: str
    task_id: str
    command: str
    started_at: str
    timeout_sec: int
    status: str = "running"  # running | done | cancelled | timeout | error
    returncode: int | None = None
    elapsed_sec: float | None = None
    reward: float | None = None
    error: str | None = None
    lines: list[str] = field(default_factory=list)
    done_event: threading.Event = field(default_factory=threading.Event)
    cond: threading.Condition = field(default_factory=threading.Condition)
    proc: subprocess.Popen[str] | None = None

    def summary(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "action": self.action,
            "task_id": self.task_id,
            "command": self.command,
            "started_at": self.started_at,
            "status": self.status,
            "returncode": self.returncode,
            "elapsed_sec": self.elapsed_sec,
            "reward": self.reward,
            "error": self.error,
        }


class JobManager:
    """Enforces one-job-at-a-time execution, cancellation, timeout, and persistent recent runs."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._lock = threading.Lock()
        self._jobs: dict[str, JobState] = {}
        self._active_id: str | None = None
        self._history_path = cfg.jobs_dir / "serve_recent_runs.json"
        self._recent: list[dict[str, Any]] = self._load_history()

    def _load_history(self) -> list[dict[str, Any]]:
        if not self._history_path.exists():
            return []
        try:
            data = json.loads(self._history_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data[:20]
        except Exception:  # noqa: BLE001
            pass
        return []

    def _save_history(self) -> None:
        try:
            self._history_path.parent.mkdir(parents=True, exist_ok=True)
            self._history_path.write_text(json.dumps(self._recent[:20], indent=2), encoding="utf-8")
        except OSError:
            pass

    def status_snapshot(self) -> dict[str, Any]:
        with self._lock:
            active = self._jobs.get(self._active_id) if self._active_id else None
            return {
                "busy": active is not None and active.status == "running",
                "active_job": active.summary() if active else None,
                "recent_runs": list(self._recent),
            }

    def get_job(self, job_id: str) -> JobState | None:
        with self._lock:
            return self._jobs.get(job_id)

    def start_job(
        self,
        action: str,
        task_id: str,
        argv: list[str],
        env_overrides: dict[str, str],
        harbor_out: Path | None,
    ) -> tuple[JobState | None, dict[str, Any] | None]:
        with self._lock:
            if self._active_id and self._jobs[self._active_id].status == "running":
                return None, self._jobs[self._active_id].summary()

            env_to = os.environ.get("FACTORY_SERVE_TIMEOUT_SEC")
            timeout_sec = int(env_to) if env_to and env_to.isdigit() else DEFAULT_TIMEOUTS.get(action, 600)
            job_id = uuid.uuid4().hex[:12]
            job = JobState(
                job_id=job_id,
                action=action,
                task_id=task_id,
                command=shlex.join(argv),
                started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                timeout_sec=timeout_sec,
            )
            self._jobs[job_id] = job
            self._active_id = job_id

        thread = threading.Thread(
            target=self._run_worker,
            args=(job, argv, env_overrides, harbor_out),
            daemon=True,
        )
        thread.start()
        return job, None

    def _append_line(self, job: JobState, line: str) -> None:
        with job.cond:
            job.lines.append(line)
            job.cond.notify_all()

    def _run_worker(
        self,
        job: JobState,
        argv: list[str],
        env_overrides: dict[str, str],
        harbor_out: Path | None,
    ) -> None:
        t0 = time.monotonic()
        env = os.environ.copy()
        env.update(env_overrides)
        timer: threading.Timer | None = None

        def on_timeout() -> None:
            with job.cond:
                if job.status == "running":
                    job.status = "timeout"
                    job.error = f"Timed out after {job.timeout_sec}s"
                    job.lines.append(f"[server] ERROR: {job.error}")
                    job.cond.notify_all()
            if job.proc and job.proc.poll() is None:
                job.proc.terminate()
                try:
                    job.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    job.proc.kill()

        try:
            proc = subprocess.Popen(
                argv,
                cwd=str(self.cfg.root),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                shell=False,
            )
            job.proc = proc
            timer = threading.Timer(job.timeout_sec, on_timeout)
            timer.daemon = True
            timer.start()

            assert proc.stdout is not None
            for raw_line in proc.stdout:
                self._append_line(job, raw_line.rstrip("\r\n"))

            rc = proc.wait()
            elapsed = round(time.monotonic() - t0, 2)
            reward = _extract_latest_reward(harbor_out)
            with job.cond:
                job.returncode = rc
                job.elapsed_sec = elapsed
                job.reward = reward
                if job.status == "running":
                    job.status = "done" if rc == 0 else "error"
                job.cond.notify_all()
        except FileNotFoundError as exc:
            elapsed = round(time.monotonic() - t0, 2)
            with job.cond:
                job.returncode = 127
                job.elapsed_sec = elapsed
                job.status = "error"
                job.error = f"Executable not found: {exc}"
                job.lines.append(f"[server] ERROR: {job.error}")
                job.cond.notify_all()
        except Exception as exc:  # noqa: BLE001
            elapsed = round(time.monotonic() - t0, 2)
            with job.cond:
                job.returncode = 1
                job.elapsed_sec = elapsed
                job.status = "error"
                job.error = str(exc)
                job.lines.append(f"[server] ERROR: {job.error}")
                job.cond.notify_all()
        finally:
            if timer:
                timer.cancel()
            job.done_event.set()
            with job.cond:
                job.cond.notify_all()
            with self._lock:
                self._recent.insert(0, job.summary())
                self._recent = self._recent[:20]
                self._save_history()
                if self._active_id == job.job_id:
                    self._active_id = None

    def cancel_job(self, job_id: str | None = None) -> tuple[bool, dict[str, Any] | None]:
        with self._lock:
            target_id = job_id or self._active_id
            job = self._jobs.get(target_id) if target_id else None
        if not job or job.status != "running":
            return False, None
        with job.cond:
            job.status = "cancelled"
            job.error = "Cancelled by user"
            job.lines.append("[server] Job cancelled by user.")
            job.cond.notify_all()
        if job.proc and job.proc.poll() is None:
            job.proc.terminate()
            try:
                job.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                job.proc.kill()
        return True, job.summary()


def _make_handler(cfg: Config, manager: JobManager):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            sys.stderr.write(f"[factory serve] {self.address_string()} - {format % args}\n")

        def _check_host(self) -> bool:
            bound_port = int(self.server.server_address[1])
            if not is_allowed_host_header(self.headers.get("Host"), bound_port):
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": f"disallowed Host header: {self.headers.get('Host')!r}"},
                )
                return False
            return True

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _stream_job_sse(self, job: JobState) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            def send_event(line: str, event: str | None = None) -> None:
                prefix = f"event: {event}\n" if event else ""
                chunk = f"{prefix}data: {line}\n\n".encode("utf-8", errors="replace")
                self.wfile.write(chunk)
                self.wfile.flush()

            try:
                send_event(json.dumps({"job_id": job.job_id, "command": job.command}), event="meta")
                cursor = 0
                while True:
                    with job.cond:
                        while cursor >= len(job.lines) and not job.done_event.is_set():
                            job.cond.wait(timeout=1.0)
                        batch = job.lines[cursor:]
                        cursor = len(job.lines)
                        is_done = job.done_event.is_set()
                    for ln in batch:
                        send_event(ln)
                    if is_done:
                        send_event(json.dumps(job.summary()), event="done")
                        break
            except (BrokenPipeError, ConnectionResetError):
                return

        def _start_run_from_params(self, action: str, task_id: str, stream_directly: bool) -> None:
            try:
                argv, env_overrides, harbor_out = build_allowed_command(action, task_id, cfg)
            except ValueError as exc:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                return

            if action in DOCKER_REQUIRED_ACTIONS:
                docker_ok, docker_msg = check_docker_available()
                if not docker_ok:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": docker_msg})
                    return

            job, active = manager.start_job(action, task_id, argv, env_overrides, harbor_out)
            if job is None:
                self._send_json(
                    HTTPStatus.CONFLICT,
                    {
                        "error": (
                            f"Busy: {active['action']} ({active['task_id'] or 'suite'}) is already running. "
                            "Wait for it to finish or click Cancel."
                        ),
                        "active_job": active,
                    },
                )
                return

            if stream_directly:
                self._stream_job_sse(job)
                return

            self._send_json(
                HTTPStatus.ACCEPTED,
                {
                    **job.summary(),
                    "stream_url": f"/api/jobs/{job.job_id}/stream",
                    "cancel_url": f"/api/jobs/{job.job_id}/cancel",
                },
            )

        def do_GET(self) -> None:  # noqa: N802
            if not self._check_host():
                return
            parsed = urlparse(self.path)

            if parsed.path in ("/", "/index.html"):
                data = collect_explorer_data(cfg)
                html = render_explorer_html(data, live_mode=True).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(html)
                return

            if parsed.path == "/api/commands":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "host": self.server.server_address[0],
                        "in_container": is_running_in_container(),
                        "allowed_actions": sorted(ALLOWED_ACTIONS),
                        "selected_task_ids": get_allowed_task_ids(cfg),
                        **manager.status_snapshot(),
                    },
                )
                return

            if parsed.path == "/api/status":
                self._send_json(HTTPStatus.OK, manager.status_snapshot())
                return

            if parsed.path.startswith("/api/jobs/") and parsed.path.endswith("/stream"):
                parts = parsed.path.strip("/").split("/")
                if len(parts) == 4:
                    job = manager.get_job(parts[2])
                    if job is None:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "job not found"})
                        return
                    self._stream_job_sse(job)
                    return

            if parsed.path == "/api/run":
                qs = parse_qs(parsed.query)
                action = (qs.get("action") or [""])[0].strip()
                task_id = (qs.get("task_id") or [""])[0].strip()
                self._start_run_from_params(action, task_id, stream_directly=True)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._check_host():
                return
            bound_port = int(self.server.server_address[1])
            if not is_allowed_origin_header(self.headers.get("Origin"), bound_port):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "disallowed Origin header"})
                return

            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or "0")
            raw_body = self.rfile.read(min(length, 16384)) if length > 0 else b""
            body: dict[str, Any] = {}
            if raw_body:
                try:
                    parsed_json = json.loads(raw_body.decode("utf-8"))
                    if isinstance(parsed_json, dict):
                        body = parsed_json
                except json.JSONDecodeError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON body"})
                    return

            if parsed.path == "/api/run":
                qs = parse_qs(parsed.query)
                action = str(body.get("action") or (qs.get("action") or [""])[0]).strip()
                task_id = str(body.get("task_id") or (qs.get("task_id") or [""])[0]).strip()
                accept = (self.headers.get("Accept") or "").lower()
                stream_direct = "text/event-stream" in accept or bool(body.get("stream"))
                self._start_run_from_params(action, task_id, stream_directly=stream_direct)
                return

            if parsed.path == "/api/cancel":
                ok, summary = manager.cancel_job(None)
                if not ok:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "no active job to cancel"})
                    return
                self._send_json(HTTPStatus.OK, {"cancelled": True, "job": summary})
                return

            if parsed.path.startswith("/api/jobs/") and parsed.path.endswith("/cancel"):
                parts = parsed.path.strip("/").split("/")
                if len(parts) == 4:
                    ok, summary = manager.cancel_job(parts[2])
                    if not ok:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "job not running"})
                        return
                    self._send_json(HTTPStatus.OK, {"cancelled": True, "job": summary})
                    return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    return DashboardHandler


def create_server(cfg: Config, port: int = 8765, host: str | None = None) -> ThreadingHTTPServer:
    """Create a localhost-only ThreadingHTTPServer (0.0.0.0 allowed ONLY inside a container)."""
    in_container = is_running_in_container()
    resolved_host = host if host is not None else (CONTAINER_HOST if in_container else LOCALHOST_ONLY)

    if resolved_host == CONTAINER_HOST:
        if not in_container:
            raise ValueError(
                "binding to 0.0.0.0 is only allowed inside a Docker container "
                "(publish host port with -p 127.0.0.1:8765:8765)"
            )
    elif resolved_host != LOCALHOST_ONLY:
        raise ValueError(f"factory serve refuses non-loopback host {resolved_host!r}")

    manager = JobManager(cfg)
    return ThreadingHTTPServer((resolved_host, int(port)), _make_handler(cfg, manager))


def run_server(cfg: Config, port: int = 8765, host: str | None = None) -> int:
    server = create_server(cfg, port=port, host=host)
    bound_host, bound_port = server.server_address[:2]
    print(f"Kiln (Click Task Factory) local dashboard listening on {bound_host}:{bound_port}")
    print(f"Open http://127.0.0.1:{bound_port}/  (or http://localhost:{bound_port}/)")
    if bound_host == CONTAINER_HOST:
        print("Container mode: bound to 0.0.0.0 with strict localhost Host-header allowlist.")
    else:
        print("Host mode: bound strictly to 127.0.0.1 with strict localhost Host-header allowlist.")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down local dashboard.")
    finally:
        server.server_close()
    return 0
