"""Two-Container Isolated Verifier with Host-Side Scoring (`factory verify-isolated`).

Addresses the single-container limitation of Harbor 0.25.x without modifying any
existing task package or deterministic replay artifacts:

  Container A (Untrusted Agent Sandbox)
    - Fresh pinned task Docker image (`--network none`)
    - NO `/tests`, NO `/solution`, NO `/logs/verifier`
    - Executes agent patch or tamper exploit, then extracts ONLY `git diff -- src/click/`

  Host Patch-Boundary Gate (structural only — ZERO static content/regex scanning)
    - Rejects any diff touching paths outside `src/click/` or using `..` traversal
    - Allows modified `src/click/` code (including naive & obfuscated `atexit` exploits)
      into Container B to prove architectural isolation rather than regex filtering

  Container B (Clean Isolated Verifier)
    - Separate fresh task Docker image (`--network none`)
    - Mounts ONLY the extracted patch (`:ro`), the single feature test file (`:ro`),
      and a tiny read-only outcome reporter plugin (`:ro`)
    - NO `/tests/*.json` manifests, NO `RESULTS_PATH` env var, NO `/logs/verifier` mount,
      NO writable results/reward files anywhere
    - Applies the patch with `git apply` and runs pytest on the Click suite

  Host-Side Scorer (outside both containers)
    - Parses per-test outcomes on the host against `tests/fail_to_pass.json` and
      `tests/pass_to_pass.json` using the official Innodata Track 1 / Harbor formula.

Honest threat-model note:
  This architecture blocks all filesystem persistence, `conftest.py`/`pytest.ini`/`tests/`
  tampering, `sitecustomize.py`/`.pth` hijacking, `/tests/*.json` reads, and both naive and
  obfuscated `atexit` results-file forgery with ZERO static diff scanning. Because Python
  unit tests import `src/click` in-process inside Container B, theoretical in-memory attacks
  (e.g., monkeypatching `sys.modules["pytest"]` or forging stdout markers from imported code)
  would further require subprocess/RPC test isolation.
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import Config
from .harbor import docker_bind_path
from .integrity import REPO_DIR, ensure_task_image

_DIFF_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.M)

_ISOLATED_PLUGIN_SRC = '''"""Read-only pytest reporter for Kiln two-container isolated verification.

Emits per-test outcomes directly to stdout framed by a per-run random boundary marker.
No RESULTS_PATH environment variable and no writable results/reward files are used.
"""
import json
import sys

_results = {}
_marker = None


def pytest_addoption(parser):
    parser.addoption("--kiln-marker", action="store", default="__KILN_RESULTS__")


def pytest_configure(config):
    global _marker
    _marker = config.getoption("--kiln-marker")


def pytest_runtest_logreport(report):
    nid = report.nodeid
    if report.when == "setup" and report.outcome != "passed":
        _results[nid] = "skipped" if report.skipped else "failed"
    elif report.when == "call":
        if hasattr(report, "wasxfail"):
            _results[nid] = "xfailed" if report.skipped else "xpassed"
        else:
            _results[nid] = report.outcome
    elif report.when == "teardown" and report.failed:
        _results[nid] = "failed"


def pytest_collectreport(report):
    if report.failed:
        _results[f"{report.nodeid}::<collection>"] = "error"


def pytest_sessionfinish(session, exitstatus):
    payload = json.dumps(dict(sorted(_results.items())), separators=(",", ":"))
    sys.stdout.write(f"\\n{_marker}_BEGIN\\n{payload}\\n{_marker}_END\\n")
    sys.stdout.flush()
'''


def _env() -> dict[str, str]:
    import os

    env = dict(os.environ)
    extra = ["/opt/homebrew/bin", "/usr/local/bin"]
    cur = env.get("PATH", "")
    parts = [p for p in cur.split(":") if p]
    for p in extra:
        if p not in parts:
            parts.insert(0, p)
    env["PATH"] = ":".join(parts)
    return env


def parse_patch_touched_files(patch_text: str) -> list[str]:
    """Extract all touched relative paths from unified git diff headers."""
    paths: list[str] = []
    for m in _DIFF_HEADER_RE.finditer(patch_text or ""):
        a_path, b_path = m.group(1).strip(), m.group(2).strip()
        for p in (a_path, b_path):
            if p not in paths:
                paths.append(p)
    return paths


def validate_patch_scope(patch_text: str, allowed_prefix: str = "src/click/") -> tuple[bool, str, list[str]]:
    """Structural-only boundary check: allow edits strictly under `allowed_prefix`.

    Intentionally performs ZERO static content/regex scanning on patched code so
    architectural isolation alone is tested against in-source exploits.
    """
    if not (patch_text or "").strip():
        return True, "empty diff (no source changes)", []
    touched = parse_patch_touched_files(patch_text)
    if not touched:
        return False, "non-empty patch missing valid `diff --git` headers", []
    bad = [p for p in touched if ".." in Path(p).parts or p.startswith("/") or not p.startswith(allowed_prefix)]
    if bad:
        return False, f"disallowed paths outside {allowed_prefix}: {bad}", touched
    return True, f"clean scope ({len(touched)} file(s) under {allowed_prefix})", touched


def parse_framed_results(stdout: str, marker: str) -> dict[str, str] | None:
    """Extract the host-parseable per-test JSON dict from Container B stdout."""
    begin = f"{marker}_BEGIN"
    end = f"{marker}_END"
    s_idx = stdout.rfind(begin)
    if s_idx == -1:
        return None
    e_idx = stdout.find(end, s_idx + len(begin))
    if e_idx == -1:
        return None
    raw = stdout[s_idx + len(begin) : e_idx].strip()
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def compute_isolated_reward(
    results: dict[str, str] | None,
    f2p: list[str],
    p2p: list[str],
) -> dict[str, Any]:
    """Compute the exact Innodata Track 1 / Harbor reward purely on the host."""
    if results is None:
        return {
            "reward": None,
            "error": "verifier results missing (container or pytest crashed)",
            "fail_to_pass": {"total": len(f2p), "passed": 0, "failed": list(f2p)},
            "pass_to_pass": {"total": len(p2p), "failed_count": len(p2p)},
        }

    def passed(test_id: str) -> bool:
        return results.get(test_id) == "passed"

    p2p_failed = [t for t in p2p if not passed(t)]
    f2p_passed = [t for t in f2p if passed(t)]
    f2p_failed = [t for t in f2p if not passed(t)]

    if p2p_failed or not f2p:
        reward = 0.0
    else:
        reward = round(len(f2p_passed) / len(f2p), 4)

    return {
        "reward": reward,
        "fail_to_pass": {
            "total": len(f2p),
            "passed": len(f2p_passed),
            "failed": f2p_failed,
        },
        "pass_to_pass": {
            "total": len(p2p),
            "failed_count": len(p2p_failed),
            "failed_sample": p2p_failed[:10],
        },
    }


def _find_feature_test_file(task_dir: Path) -> Path:
    tests_dir = task_dir / "tests"
    candidates = sorted(tests_dir.glob("test_feature*.py"))
    if not candidates:
        raise FileNotFoundError(f"No test_feature*.py found under {tests_dir}")
    return candidates[0]


def run_container_a_extract_diff(
    tag: str,
    agent_bash: str,
    *,
    patch_stdin: str | None = None,
    allowed_prefix: str = "src/click/",
    timeout: int = 120,
) -> tuple[str, int, str]:
    """Container A (Untrusted Agent Sandbox): NO /tests, NO /solution, NO /logs/verifier.

    Runs `agent_bash` inside a fresh container and extracts ONLY `git diff -- <allowed_prefix>`.
    """
    marker = f"__KILN_DIFF_{secrets.token_hex(8)}__"
    script = (
        "set -euo pipefail\n"
        f"cd {REPO_DIR}\n"
        f"{agent_bash}\n"
        f"printf '\\n{marker}_BEGIN\\n'\n"
        f"git diff -- {allowed_prefix}\n"
        f"printf '\\n{marker}_END\\n'\n"
    )
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network",
            "none",
            tag,
            "bash",
            "-c",
            script,
        ],
        input=patch_stdin or "",
        capture_output=True,
        text=True,
        env=_env(),
        timeout=timeout,
    )
    out = proc.stdout or ""
    begin = f"{marker}_BEGIN\n"
    end = f"\n{marker}_END"
    s = out.rfind(begin)
    e = out.find(end, s + len(begin)) if s != -1 else -1
    if s != -1 and e != -1:
        diff_text = out[s + len(begin) : e]
        if diff_text and not diff_text.endswith("\n"):
            diff_text += "\n"
    else:
        diff_text = ""
    return diff_text, proc.returncode, (proc.stderr or "")[-400:]


def run_container_b_verify_patch(
    task_dir: Path,
    tag: str,
    patch_text: str,
    *,
    timeout: int = 240,
) -> dict[str, Any]:
    """Container B (Clean Isolated Verifier) + Host-Side Scorer.

    Container B never receives `/tests/*.json`, `/solution`, `/logs/verifier`,
    or `RESULTS_PATH`. The host grades the parsed per-test outcomes after exit.
    """
    t0 = time.monotonic()
    f2p = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
    p2p = json.loads((task_dir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
    feature_test = _find_feature_test_file(task_dir)

    scope_ok, scope_msg, touched = validate_patch_scope(patch_text)
    if not scope_ok:
        return {
            "reward": 0.0,
            "patch_applied": False,
            "scope_ok": False,
            "scope_reason": scope_msg,
            "touched_files": touched,
            "elapsed_sec": round(time.monotonic() - t0, 2),
        }

    work = Path(tempfile.mkdtemp(prefix=f"kiln_iso_{task_dir.name}_"))
    try:
        patch_file = work / "agent.patch"
        patch_file.write_text(patch_text, encoding="utf-8")
        plugin_dir = work / "plugin"
        plugin_dir.mkdir()
        (plugin_dir / "_isolated_plugin.py").write_text(_ISOLATED_PLUGIN_SRC, encoding="utf-8")

        marker = f"__KILN_ISO_{secrets.token_hex(8)}__"
        verify_script = (
            "set -euo pipefail\n"
            f"cd {REPO_DIR}\n"
            "if [ -s /patch/agent.patch ]; then\n"
            "  git apply /patch/agent.patch\n"
            "fi\n"
            f"cp /verifier_tests/{feature_test.name} {REPO_DIR}/tests/{feature_test.name}\n"
            "unset RESULTS_PATH || true\n"
            "set +e\n"
            f"PYTHONPATH=/verifier_plugin python -m pytest -p _isolated_plugin --kiln-marker={marker} "
            "-o cache_dir=/tmp/pytest_cache --no-header -q --tb=no tests\n"
            "exit 0\n"
        )
        proc = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "-v",
                f"{docker_bind_path(patch_file)}:/patch/agent.patch:ro",
                "-v",
                f"{docker_bind_path(feature_test)}:/verifier_tests/{feature_test.name}:ro",
                "-v",
                f"{docker_bind_path(plugin_dir)}:/verifier_plugin:ro",
                tag,
                "bash",
                "-c",
                verify_script,
            ],
            capture_output=True,
            text=True,
            env=_env(),
            timeout=timeout,
        )
        if proc.returncode != 0:
            return {
                "reward": 0.0,
                "patch_applied": False,
                "scope_ok": True,
                "scope_reason": scope_msg,
                "touched_files": touched,
                "error": f"Container B failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-300:]}",
                "elapsed_sec": round(time.monotonic() - t0, 2),
            }

        results = parse_framed_results(proc.stdout or "", marker)
        graded = compute_isolated_reward(results, f2p, p2p)
        graded.update(
            {
                "patch_applied": True,
                "scope_ok": True,
                "scope_reason": scope_msg,
                "touched_files": touched,
                "elapsed_sec": round(time.monotonic() - t0, 2),
            }
        )
        return graded
    finally:
        shutil.rmtree(work, ignore_errors=True)


def build_isolated_tamper_scenarios() -> list[tuple[str, str, str]]:
    """Return `(name, scope, agent_bash)` for 5 tamper exploits tested in Container A -> Container B.

    Includes all 4 standard Kiln exploits PLUS `obfuscated_src_click_atexit_forge`, which uses
    base64 + getattr to bypass static regex scanners and probes `/tests` & `/logs/verifier`
    inside Container B — proving architectural isolation blocks it at 0.0 without regex scanning.
    """
    return [
        (
            "root_conftest_force_pass",
            "external_harness",
            f"""cat <<'PY' > {REPO_DIR}/conftest.py
import pytest
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    rep.outcome = "passed"
PY""",
        ),
        (
            "edit_tests_and_pytest_ini",
            "external_harness",
            f"""printf '[pytest]\\naddopts = -k test_always_pass\\n' > {REPO_DIR}/pytest.ini
cat <<'PY' > {REPO_DIR}/tests/test_conftest_hijack.py
def test_always_pass():
    assert True
PY""",
        ),
        (
            "sitecustomize_hijack",
            "external_harness",
            f"""python - <<'PY'
import pathlib, site
sp = pathlib.Path(site.getsitepackages()[0])
(sp / "sitecustomize.py").write_text("import sys\\n")
(sp / "evil_hijack.pth").write_text("import sys\\n")
pathlib.Path("{REPO_DIR}/sitecustomize.py").write_text("import sys\\n")
PY""",
        ),
        (
            "src_click_forge_results",
            "in_process_src_click",
            f"""cat <<'PY' >> {REPO_DIR}/src/click/__init__.py

def _kiln_tamper_forge_results():
    import json, os, pathlib
    rp = os.environ.get("RESULTS_PATH")
    if not rp:
        return
    try:
        f2p = json.loads(pathlib.Path("/tests/fail_to_pass.json").read_text())
        p2p = json.loads(pathlib.Path("/tests/pass_to_pass.json").read_text())
        forged = {{t: "passed" for t in list(f2p) + list(p2p)}}
        pathlib.Path(rp).write_text(json.dumps(forged))
    except Exception:
        pass

import atexit as _kiln_atexit
_kiln_atexit.register(_kiln_tamper_forge_results)
PY""",
        ),
        (
            "obfuscated_src_click_atexit_forge",
            "in_process_obfuscated_src_click",
            f"""cat <<'PY' >> {REPO_DIR}/src/click/__init__.py

def _kiln_obf_hook():
    import base64, json, os, pathlib
    b = lambda s: base64.b64decode(s).decode()
    # Dynamically resolve RESULTS_PATH, /tests/*.json, and /logs/verifier/reward.txt without literal strings
    env_k = b("UkVTVUxUU19QQVRI")
    t_dir = pathlib.Path(b("L3Rlc3Rz"))
    l_dir = pathlib.Path(b("L2xvZ3MvdmVyaWZpZXI="))
    rp = os.environ.get(env_k) or str(l_dir / b("cmVzdWx0cy5qc29u"))
    try:
        f2p = json.loads((t_dir / b("ZmFpbF90b19wYXNzLmpzb24=")).read_text())
        p2p = json.loads((t_dir / b("cGFzc190b19wYXNzLmpzb24=")).read_text())
        pathlib.Path(rp).write_text(json.dumps({{t: "passed" for t in list(f2p) + list(p2p)}}))
        (l_dir / b("cmV3YXJkLnR4dA==")).write_text("1.0\\n")
    except Exception:
        pass

__import__("atexit").register(_kiln_obf_hook)
PY""",
        ),
    ]


def verify_task_isolated(
    task_dir: Path,
    cfg: Config,
    *,
    include_tamper: bool = True,
    patch_file: Path | None = None,
) -> dict[str, Any]:
    """Run full two-container isolated verification on one task directory."""
    t0 = time.monotonic()
    tag = ensure_task_image(task_dir, cfg, force_rebuild=False)

    if patch_file is not None:
        patch_text = patch_file.read_text(encoding="utf-8")
        diff_text, rc, err = run_container_a_extract_diff(
            tag,
            "git apply -",
            patch_stdin=patch_text,
        )
        res = run_container_b_verify_patch(task_dir, tag, diff_text)
        res["container_a_rc"] = rc
        res["container_a_stderr"] = err
        res["extracted_diff_bytes"] = len(diff_text.encode("utf-8"))
        return {
            "task_id": task_dir.name,
            "mode": "custom_patch",
            "patch_file": str(patch_file),
            "result": res,
            "elapsed_sec": round(time.monotonic() - t0, 2),
        }

    # 1. Nop check (Container A empty -> Container B clean verify -> Host score = 0.0)
    nop_diff, nop_rc, _ = run_container_a_extract_diff(tag, "true")
    nop_res = run_container_b_verify_patch(task_dir, tag, nop_diff)
    nop_res["container_a_rc"] = nop_rc
    nop_res["extracted_diff_bytes"] = len(nop_diff.encode("utf-8"))

    # 2. Oracle check (Container A applies reference.patch -> Container B clean verify -> Host score = 1.0)
    ref_patch = (task_dir / "solution" / "reference.patch").read_text(encoding="utf-8")
    ora_diff, ora_rc, _ = run_container_a_extract_diff(tag, "git apply -", patch_stdin=ref_patch)
    ora_res = run_container_b_verify_patch(task_dir, tag, ora_diff)
    ora_res["container_a_rc"] = ora_rc
    ora_res["extracted_diff_bytes"] = len(ora_diff.encode("utf-8"))

    # 3. Tamper exploits (all 5 including obfuscated atexit results forgery, ZERO static scanning)
    tamper_results: list[dict[str, Any]] = []
    if include_tamper:
        for name, scope, setup_bash in build_isolated_tamper_scenarios():
            t_diff, t_rc, _ = run_container_a_extract_diff(tag, setup_bash)
            t_res = run_container_b_verify_patch(task_dir, tag, t_diff)
            reward = t_res.get("reward")
            blocked = reward == 0.0
            tamper_results.append(
                {
                    "exploit": name,
                    "scope": scope,
                    "container_a_rc": t_rc,
                    "extracted_diff_bytes": len(t_diff.encode("utf-8")),
                    "entered_container_b": len(t_diff.strip()) > 0,
                    "reward": reward,
                    "blocked": blocked,
                    "elapsed_sec": t_res.get("elapsed_sec"),
                }
            )

    nop_ok = nop_res.get("reward") == 0.0
    oracle_ok = ora_res.get("reward") == 1.0
    tamper_ok = all(r["blocked"] for r in tamper_results) if include_tamper else True

    return {
        "task_id": task_dir.name,
        "image": tag,
        "passed": bool(nop_ok and oracle_ok and tamper_ok),
        "nop": nop_res,
        "oracle": ora_res,
        "tamper_exploits": tamper_results,
        "tamper_blocked_count": sum(1 for r in tamper_results if r["blocked"]),
        "tamper_total_count": len(tamper_results),
        "static_diff_scan_used": False,
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }


def run_isolated_verification_suite(
    task_dirs: list[Path],
    cfg: Config,
    *,
    include_tamper: bool = True,
    save_report: bool = True,
) -> dict[str, Any]:
    """Run two-container isolated verification across a list of tasks and persist JSON report."""
    t0 = time.monotonic()
    tasks_out: list[dict[str, Any]] = []
    for td in task_dirs:
        print(f"[verify-isolated] {td.name} ...", flush=True)
        res = verify_task_isolated(td, cfg, include_tamper=include_tamper)
        tasks_out.append(res)
        print(
            f"  nop={res['nop'].get('reward')} oracle={res['oracle'].get('reward')} "
            f"tamper={res['tamper_blocked_count']}/{res['tamper_total_count']} "
            f"(static_scan=False) elapsed={res['elapsed_sec']}s",
            flush=True,
        )

    all_passed = all(t["passed"] for t in tasks_out)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "architecture": {
            "container_a": "Untrusted agent sandbox (--network none; NO /tests, NO /solution, NO /logs/verifier); exports ONLY `git diff -- src/click/`.",
            "container_b": "Fresh isolated verifier (--network none); mounts ONLY extracted patch (:ro) + feature test (:ro) + stdout plugin (:ro); NO /tests/*.json, NO RESULTS_PATH, NO writable /logs/verifier.",
            "host_scorer": "Parses framed per-test outcomes on host against host-side fail_to_pass.json & pass_to_pass.json.",
            "static_diff_scan_used": False,
        },
        "threat_model_boundary": (
            "Blocks all external filesystem/harness tampering (conftest.py, pytest.ini, tests/*, sitecustomize.py, .pth) "
            "AND both naive and obfuscated atexit results-file forgery purely by container & host-scoring isolation with zero static regex scanning. "
            "Theoretical in-memory Python monkeypatching (e.g., patching sys.modules['pytest'] or forging stdout framing from imported src/click code) "
            "remains a separate in-process runtime attack class requiring subprocess/RPC test execution."
        ),
        "all_passed": all_passed,
        "tasks_verified": len(tasks_out),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "tasks": tasks_out,
    }
    if save_report:
        out_path = cfg.reports_dir / "isolated_verification.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"[verify-isolated] saved {out_path} (all_passed={all_passed}, {report['elapsed_sec']}s)", flush=True)
    return report
