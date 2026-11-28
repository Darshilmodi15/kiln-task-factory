from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .config import Config
from .explorer import collect_explorer_data, render_explorer_html

LOCALHOST_ONLY = "127.0.0.1"
ALLOWED_ACTIONS = frozenset({"nop", "oracle", "quick_replay", "unit_tests"})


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
        out_dir = cfg.jobs_dir / f"serve_{task_id}__{action}"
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

    # action == "unit_tests"
    argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests_factory"]
    return argv, {}, None


def _extract_latest_reward(harbor_out_dir: Path | None) -> float | None:
    if harbor_out_dir is None or not harbor_out_dir.exists():
        return None
    candidates = sorted(harbor_out_dir.rglob("result.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in candidates:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        vr = data.get("verifier_result") or {}
        rewards = vr.get("rewards") or {}
        if "reward" in rewards:
            return float(rewards["reward"])
    return None


def _make_handler(cfg: Config):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            sys.stderr.write(f"[factory serve] {self.address_string()} - {format % args}\n")

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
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
                        "host": LOCALHOST_ONLY,
                        "allowed_actions": sorted(ALLOWED_ACTIONS),
                        "selected_task_ids": get_allowed_task_ids(cfg),
                    },
                )
                return

            if parsed.path == "/api/run":
                qs = parse_qs(parsed.query)
                action = (qs.get("action") or [""])[0].strip()
                task_id = (qs.get("task_id") or [""])[0].strip()
                try:
                    argv, env_overrides, harbor_out = build_allowed_command(action, task_id, cfg)
                except ValueError as exc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                    return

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

                t0 = time.monotonic()
                env = os.environ.copy()
                env.update(env_overrides)
                proc: subprocess.Popen[str] | None = None
                try:
                    send_event(shlex.join(argv), event="meta")
                    proc = subprocess.Popen(
                        argv,
                        cwd=str(cfg.root),
                        env=env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                        shell=False,
                    )
                    assert proc.stdout is not None
                    for raw_line in proc.stdout:
                        send_event(raw_line.rstrip("\r\n"))
                    rc = proc.wait()
                    elapsed = round(time.monotonic() - t0, 2)
                    reward = _extract_latest_reward(harbor_out)
                    send_event(
                        json.dumps({"returncode": rc, "elapsed_sec": elapsed, "reward": reward}),
                        event="done",
                    )
                except (BrokenPipeError, ConnectionResetError):
                    if proc is not None and proc.poll() is None:
                        proc.terminate()
                except FileNotFoundError as exc:
                    send_event(f"ERROR: executable not found: {exc}")
                    send_event(
                        json.dumps({"returncode": 127, "elapsed_sec": round(time.monotonic() - t0, 2), "reward": None}),
                        event="done",
                    )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    return DashboardHandler


def create_server(cfg: Config, port: int = 8765, host: str = LOCALHOST_ONLY) -> ThreadingHTTPServer:
    """Create a localhost-only ThreadingHTTPServer for the dashboard."""
    if host != LOCALHOST_ONLY:
        raise ValueError(f"factory serve must bind to {LOCALHOST_ONLY} only, refused {host!r}")
    return ThreadingHTTPServer((LOCALHOST_ONLY, int(port)), _make_handler(cfg))


def run_server(cfg: Config, port: int = 8765) -> int:
    server = create_server(cfg, port=port, host=LOCALHOST_ONLY)
    bound_host, bound_port = server.server_address[:2]
    print(f"Click Task Factory local dashboard running at http://{bound_host}:{bound_port}/")
    print("Bound strictly to 127.0.0.1 (localhost only). Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down local dashboard.")
    finally:
        server.server_close()
    return 0
