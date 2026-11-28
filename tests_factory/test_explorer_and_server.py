from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from factory.config import load_config
from factory.explorer import build_explorer, collect_explorer_data
from factory.server import LOCALHOST_ONLY, build_allowed_command, create_server


def test_explorer_data_and_self_contained_html(tmp_path: Path) -> None:
    cfg = load_config()
    data = collect_explorer_data(cfg)

    assert len(data["selected"]) == 5
    assert len(data["reserve"]) == 2
    assert len(data["rejections"]) == 43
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

    # Zero external scripts, stylesheets, or images
    assert not re.search(r"<script[^>]+src=", html, re.IGNORECASE)
    assert not re.search(r"<link[^>]+href=", html, re.IGNORECASE)
    assert not re.search(r"<img[^>]+src=[\"']https?://", html, re.IGNORECASE)
    assert "/Users/" not in html

    # Embedded JSON parses cleanly
    m = re.search(
        r'<script id="explorer-data" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert m is not None
    embedded = json.loads(m.group(1))
    assert len(embedded["selected"]) == 5
    assert len(embedded["rejections"]) == 43


def test_server_allowlist_and_localhost_binding() -> None:
    cfg = load_config()

    # Refuses non-loopback host
    with pytest.raises(ValueError):
        create_server(cfg, port=0, host="0.0.0.0")

    # Valid allowlisted commands
    argv, env, out_dir = build_allowed_command("nop", "click-regex-param-type", cfg)
    assert argv[:2] == ["harbor", "run"]
    assert "-a" in argv and "nop" in argv
    assert env == {}
    assert out_dir is not None

    argv2, _, _ = build_allowed_command("oracle", "click-regex-param-type", cfg)
    assert "oracle" in argv2

    argv3, env3, _ = build_allowed_command("quick_replay", "", cfg)
    assert "--quick" in argv3
    assert env3.get("FACTORY_LLM_MODE") == "replay"

    argv4, _, _ = build_allowed_command("unit_tests", "", cfg)
    assert "pytest" in argv4

    # Disallowed actions and injection/traversal attempts
    for bad_action, bad_tid in [
        ("shell", ""),
        ("rm", "click-regex-param-type"),
        ("nop", ""),
        ("nop", "../click-regex-param-type"),
        ("nop", "click-regex-param-type; id"),
        ("oracle", "click-type-custom-delimiter"),  # reserve, not in selected 5
        ("unit_tests", "click-regex-param-type"),
    ]:
        with pytest.raises(ValueError):
            build_allowed_command(bad_action, bad_tid, cfg)


def test_server_http_endpoints_on_localhost() -> None:
    cfg = load_config()
    server = create_server(cfg, port=0, host=LOCALHOST_ONLY)
    host, port = server.server_address[:2]
    assert host == LOCALHOST_ONLY

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://{host}:{port}"

        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            assert resp.status == 200
            body = resp.read().decode("utf-8")
            assert "const LIVE_MODE = true;" in body
            assert "Click Task Factory" in body

        with urllib.request.urlopen(f"{base}/api/commands", timeout=5) as resp:
            assert resp.status == 200
            payload = json.loads(resp.read().decode("utf-8"))
            assert payload["host"] == "127.0.0.1"
            assert len(payload["selected_task_ids"]) == 5

        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{base}/api/run?action=evil&task_id=x", timeout=5)
        assert exc_info.value.code == 403

        with pytest.raises(urllib.error.HTTPError) as exc_info2:
            urllib.request.urlopen(f"{base}/api/run?action=nop&task_id=../../etc/passwd", timeout=5)
        assert exc_info2.value.code == 403
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
