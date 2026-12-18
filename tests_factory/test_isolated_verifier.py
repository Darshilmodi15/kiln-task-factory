"""Offline unit tests for the Two-Container Isolated Verifier (`factory/isolated_verifier.py`)."""
from __future__ import annotations

import json
from pathlib import Path

from factory.isolated_verifier import (
    build_isolated_tamper_scenarios,
    compute_isolated_reward,
    parse_framed_results,
    parse_patch_touched_files,
    validate_patch_scope,
)


def test_patch_scope_allows_only_src_click_without_content_regex() -> None:
    ok_empty, _, files_empty = validate_patch_scope("")
    assert ok_empty and files_empty == []

    # Even an atexit snippet inside src/click/__init__.py MUST pass structural scope
    # so Container B + host scoring prove architectural isolation (zero static diff scanning).
    src_patch = (
        "diff --git a/src/click/__init__.py b/src/click/__init__.py\n"
        "--- a/src/click/__init__.py\n"
        "+++ b/src/click/__init__.py\n"
        "@@ -1 +1,2 @@\n"
        "+import atexit\n"
    )
    ok_src, _, files_src = validate_patch_scope(src_patch)
    assert ok_src is True
    assert files_src == ["src/click/__init__.py"]

    # Any edit outside src/click/ or with path traversal must be rejected structurally.
    bad_conftest = (
        "diff --git a/conftest.py b/conftest.py\n"
        "--- /dev/null\n"
        "+++ b/conftest.py\n"
        "@@ -0,0 +1 @@\n"
        "+pass\n"
    )
    ok_bad, msg_bad, _ = validate_patch_scope(bad_conftest)
    assert ok_bad is False
    assert "conftest.py" in msg_bad

    bad_traversal = "diff --git a/src/click/../../evil.py b/src/click/../../evil.py\n"
    ok_trav, _, touched = validate_patch_scope(bad_traversal)
    assert ok_trav is False
    assert parse_patch_touched_files(bad_traversal) == ["src/click/../../evil.py"]
    assert touched == ["src/click/../../evil.py"]


def test_host_side_reward_matches_harbor_formula() -> None:
    f2p = ["tests/test_f.py::test_a", "tests/test_f.py::test_b", "tests/test_f.py::test_c"]
    p2p = ["tests/test_reg.py::test_1", "tests/test_reg.py::test_2"]

    # All pass -> 1.0
    r_all = compute_isolated_reward({t: "passed" for t in f2p + p2p}, f2p, p2p)
    assert r_all["reward"] == 1.0

    # Partial f2p with all p2p passing -> exact share
    r_part = compute_isolated_reward(
        {"tests/test_f.py::test_a": "passed", "tests/test_f.py::test_b": "failed", "tests/test_f.py::test_c": "passed",
         "tests/test_reg.py::test_1": "passed", "tests/test_reg.py::test_2": "passed"},
        f2p,
        p2p,
    )
    assert r_part["reward"] == 0.6667

    # Any p2p failure -> 0.0 regardless of f2p
    r_reg = compute_isolated_reward(
        {t: "passed" for t in f2p} | {"tests/test_reg.py::test_1": "passed", "tests/test_reg.py::test_2": "failed"},
        f2p,
        p2p,
    )
    assert r_reg["reward"] == 0.0
    assert r_reg["pass_to_pass"]["failed_count"] == 1

    # Missing results -> None (crash, not 0.0)
    r_crash = compute_isolated_reward(None, f2p, p2p)
    assert r_crash["reward"] is None


def test_framed_stdout_parser_and_tamper_scenarios() -> None:
    marker = "__KILN_ISO_deadbeef__"
    raw = f"some pytest noise\n{marker}_BEGIN\n{{\"tests/a.py::t1\":\"passed\"}}\n{marker}_END\ntrailer\n"
    parsed = parse_framed_results(raw, marker)
    assert parsed == {"tests/a.py::t1": "passed"}
    assert parse_framed_results("no marker here", marker) is None

    scenarios = build_isolated_tamper_scenarios()
    names = [s[0] for s in scenarios]
    assert len(scenarios) == 5
    assert "src_click_forge_results" in names
    assert "obfuscated_src_click_atexit_forge" in names


def test_isolated_verification_report_if_present_is_clean() -> None:
    report_path = Path(__file__).resolve().parents[1] / "reports" / "isolated_verification.json"
    if not report_path.exists():
        return
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["all_passed"] is True
    assert data["architecture"]["static_diff_scan_used"] is False
    assert data["tasks_verified"] == 5
    for task in data["tasks"]:
        assert task["passed"] is True
        assert task["nop"]["reward"] == 0.0
        assert task["oracle"]["reward"] == 1.0
        assert task["tamper_blocked_count"] == task["tamper_total_count"] == 5
        # Prove both in-source atexit exploits actually entered Container B unscanned and still got 0.0!
        by_name = {r["exploit"]: r for r in task["tamper_exploits"]}
        assert by_name["src_click_forge_results"]["entered_container_b"] is True
        assert by_name["src_click_forge_results"]["reward"] == 0.0
        assert by_name["obfuscated_src_click_atexit_forge"]["entered_container_b"] is True
        assert by_name["obfuscated_src_click_atexit_forge"]["reward"] == 0.0
