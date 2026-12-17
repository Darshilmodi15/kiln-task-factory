from __future__ import annotations

import http.client
import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from factory import server as srv_mod
from factory.config import load_config
from factory.explorer import build_explorer, collect_explorer_data
from factory.server import LOCALHOST_ONLY, build_allowed_command, create_server


def test_explorer_data_and_self_contained_html(tmp_path: Path) -> None:
    cfg = load_config()
    data = collect_explorer_data(cfg)

    assert len(data["selected"]) == 5
    assert len(data["reserve"]) >= 2
    assert len(data["rejections"]) >= 43
    assert len(data["repairs"]) >= 1
    assert data["meta"]["base_tag"] == "8.5.1"

    for t in data["selected"]:
        assert t["instruction"].strip()
        assert t["patch"].strip()
        assert len(t["fail_to_pass"]) >= 4
        assert t["pass_to_pass_count"] >= 2434
        assert len(t["mutants"]) >= 8

    out_html = build_explorer(cfg, out_path=tmp_path / "index.html")
    html = out_html.read_text(encoding="utf-8")

    # Zero external scripts, stylesheets, or images (data: URIs allowed)
    assert not re.search(r"<script[^>]+src=", html, re.IGNORECASE)
    assert not re.search(r"<link[^>]+href=[\"']https?://", html, re.IGNORECASE)
    assert not re.search(r"<img[^>]+src=[\"']https?://", html, re.IGNORECASE)
    assert "/Users/" not in html

    # Polish & wording checks
    assert "Kiln: Click Task Factory — Results Explorer" in html
    assert "Active solver pass" in html
    assert "Solver Evidence per Selected Task" in html
    assert "Independent Solver Pass" not in html
    assert "5 distinct modules required:" in html
    assert "Run locally with <code>factory serve</code>" in html
    assert "overflow-wrap: anywhere" in html

    # No leftover demo placeholder strings
    for forbidden in ("Demo Video Space", "Video slot ready", "Recording Coming Soon", "Placeholder"):
        assert forbidden not in html, f"Leftover demo placeholder string found: {forbidden!r}"

    # Prototype banner + anchor to Run It Yourself box
    assert (
        "Prototype: the Kiln pipeline, which runs in Docker with no API keys "
        "(quick replay takes about 5 minutes). This page is its recorded evidence."
    ) in html
    assert 'href="#run-it-yourself"' in html
    assert 'id="run-it-yourself"' in html
    assert 'href="lab/index.html"' in html
    assert "Live Lab &rarr;" in html

    # Verify Live Lab artifacts exist and stay self-contained before Start click
    lab_dir = cfg.root / "docs" / "lab"
    if (lab_dir / "index.html").exists():
        lab_html = (lab_dir / "index.html").read_text(encoding="utf-8")
        assert "Browser demo of the verifier on the feature tests only. Official validation is Harbor in Docker (nop 0.0, oracle 1.0)." in lab_html
        assert not re.search(r"<script[^>]+src=", lab_html, re.IGNORECASE)
        lab_manifest = json.loads((lab_dir / "manifest.json").read_text(encoding="utf-8"))
        assert len(lab_manifest["tasks"]) >= 3
        assert (lab_dir / "click_base.json").is_file()

    # Embedded JSON parses cleanly
    m = re.search(
        r'<script id="explorer-data" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert m is not None
    embedded = json.loads(m.group(1))
    assert len(embedded["selected"]) == 5
    assert len(embedded["rejections"]) == len(data["rejections"])
    assert embedded["meta"]["demo_video_url"] == "https://youtu.be/N1PNW9S9vJg"


def test_server_allowlist_and_container_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = load_config()

    # On host (not in container), 0.0.0.0 must be refused
    monkeypatch.setattr(srv_mod, "is_running_in_container", lambda: False)
    with pytest.raises(ValueError):
        create_server(cfg, port=0, host="0.0.0.0")
    with pytest.raises(ValueError):
        create_server(cfg, port=0, host="192.168.1.5")

    # Inside container, 0.0.0.0 is allowed
    monkeypatch.setattr(srv_mod, "is_running_in_container", lambda: True)
    s_ctr = create_server(cfg, port=0, host="0.0.0.0")
    try:
        assert s_ctr.server_address[0] == "0.0.0.0"
    finally:
        s_ctr.server_close()

    # Valid allowlisted commands (dynamically using first selected task and first reserve task)
    sel_ids = [t["task_id"] for t in collect_explorer_data(cfg)["selected"]]
    res_ids = [t["task_id"] for t in collect_explorer_data(cfg)["reserve"]]
    valid_tid = sel_ids[0]
    reserve_tid = res_ids[0] if res_ids else "click-nonexistent-reserve"

    argv, env, out_dir = build_allowed_command("nop", valid_tid, cfg)
    assert argv[:2] == ["harbor", "run"]
    assert "-a" in argv and "nop" in argv
    assert env == {}
    assert out_dir is not None

    argv2, _, _ = build_allowed_command("oracle", valid_tid, cfg)
    assert "oracle" in argv2

    argv3, env3, _ = build_allowed_command("quick_replay", "", cfg)
    assert "--quick" in argv3
    assert env3.get("FACTORY_LLM_MODE") == "replay"

    argv4, _, _ = build_allowed_command("unit_tests", "", cfg)
    assert "pytest" in argv4

    # Disallowed actions and injection/traversal attempts
    for bad_action, bad_tid in [
        ("shell", ""),
        ("rm", valid_tid),
        ("nop", ""),
        ("nop", f"../{valid_tid}"),
        ("nop", f"{valid_tid}; id"),
        ("oracle", reserve_tid),
        ("unit_tests", valid_tid),
    ]:
        with pytest.raises(ValueError):
            build_allowed_command(bad_action, bad_tid, cfg)


def test_server_host_headers_docker_error_and_status(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = load_config(out_dir=tmp_path)
    monkeypatch.setattr(srv_mod, "is_running_in_container", lambda: False)
    server = create_server(cfg, port=0, host=LOCALHOST_ONLY)
    host, port = server.server_address[:2]
    assert host == LOCALHOST_ONLY

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # Both 127.0.0.1:<port> and localhost:<port> and [::1]:<port> Host headers accepted
        for ok_host in (f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"):
            conn = http.client.HTTPConnection(host, port, timeout=5)
            conn.request("GET", "/api/commands", headers={"Host": ok_host})
            resp = conn.getresponse()
            assert resp.status == 200, f"expected 200 for Host={ok_host}, got {resp.status}"
            resp.read()
            conn.close()

        # Disallowed Host header rejected with 403
        conn = http.client.HTTPConnection(host, port, timeout=5)
        conn.request("GET", "/api/commands", headers={"Host": f"evil.example:{port}"})
        resp = conn.getresponse()
        assert resp.status == 403
        resp.read()
        conn.close()

        base = f"http://localhost:{port}"
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            assert resp.status == 200
            body = resp.read().decode("utf-8")
            assert "const LIVE_MODE = true;" in body
            assert "Kiln: Click Task Factory" in body

        # Disallowed POST action returns 403
        req_bad = urllib.request.Request(
            f"{base}/api/run",
            data=json.dumps({"action": "evil", "task_id": "x"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req_bad, timeout=5)
        assert exc_info.value.code == 403

        # Docker not running returns readable 503
        monkeypatch.setattr(srv_mod, "check_docker_available", lambda: (False, "Docker is not running"))
        sel_tid0 = collect_explorer_data(cfg)["selected"][0]["task_id"]
        req_nop = urllib.request.Request(
            f"{base}/api/run",
            data=json.dumps({"action": "nop", "task_id": sel_tid0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info2:
            urllib.request.urlopen(req_nop, timeout=5)
        assert exc_info2.value.code == 503
        err_body = json.loads(exc_info2.value.read().decode("utf-8"))
        assert "Docker is not running" in err_body["error"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
