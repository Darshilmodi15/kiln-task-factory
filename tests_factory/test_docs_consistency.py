"""Single-source-of-truth & stale-figure regression tests for docs and explorer."""
from __future__ import annotations

import json
import re

from factory.config import load_config
from factory.metrics import EXPLORER_TABS, collect_canonical_metrics
from factory.sync_docs import render_readme, render_technical_report

KNOWN_STALE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("315.6", re.compile(r"\b315\.6\b")),
    ("1,827.2", re.compile(r"\b1,?827\.2\b")),
    ("162 hits", re.compile(r"\b162\s+(?:cache\s+)?hits\b", re.I)),
    ("28 tests", re.compile(r"\b28\+?\s+(?:offline\s+)?(?:unit\s+|automated\s+)?tests\b", re.I)),
    ("30+ unit tests", re.compile(r"\b30\+\s+(?:unit\s+)?tests\b", re.I)),
    ("31 automated/offline tests", re.compile(r"\b31\s+(?:offline\s+|automated\s+)?(?:unit\s+)?tests\b", re.I)),
    ("7 tabs", re.compile(r"\b7\s+tabs\b|\b7-panel\b", re.I)),
    ("old 278.8s timing", re.compile(r"\b278\.8\b")),
    ("old 1506.9s timing", re.compile(r"\b1,?506\.9\b")),
]


def test_no_known_stale_figures_in_docs_or_explorer() -> None:
    cfg = load_config()
    targets = {
        "README.md": (cfg.root / "README.md").read_text(encoding="utf-8"),
        "TECHNICAL_REPORT.md": (cfg.root / "TECHNICAL_REPORT.md").read_text(encoding="utf-8"),
        "docs/index.html": (cfg.root / "docs" / "index.html").read_text(encoding="utf-8"),
        "reports/integrity.json": (cfg.root / "reports" / "integrity.json").read_text(encoding="utf-8"),
    }

    for fname, text in targets.items():
        for label, pat in KNOWN_STALE_PATTERNS:
            m = pat.search(text)
            assert m is None, f"Stale figure ({label}) found in {fname}: {m.group(0)!r}"


def test_single_source_of_truth_parity_and_solver_evidence() -> None:
    cfg = load_config()
    metrics = collect_canonical_metrics(cfg)

    readme_text = (cfg.root / "README.md").read_text(encoding="utf-8")
    report_text = (cfg.root / "TECHNICAL_REPORT.md").read_text(encoding="utf-8")
    html_text = (cfg.root / "docs" / "index.html").read_text(encoding="utf-8")

    # Docs must match generator output from reports/*.json byte-for-byte
    assert readme_text == render_readme(metrics), (
        "README.md drifted from reports/*.json; run `factory sync-docs`"
    )
    assert report_text == render_technical_report(metrics), (
        "TECHNICAL_REPORT.md drifted from reports/*.json; run `factory sync-docs`"
    )

    # Explorer embedded DATA must agree on every canonical metric
    data_m = re.search(
        r'<script id="explorer-data" type="application/json">(.*?)</script>',
        html_text,
        flags=re.S,
    )
    assert data_m is not None
    data = json.loads(data_m.group(1))

    # Spotless 5/5 checks: 5/5 full-Flash solver PASS, 0/5 leaky_partial_credit, 5 distinct modules
    assert data["counts"]["selected_spec_passed"] == metrics["counts"]["selected_spec_passed"] == 5
    assert len(metrics["leaky_selected"]) == 0
    assert len(data["meta"]["tabs"]) == len(EXPLORER_TABS) == 8
    assert data["replay"]["quick_replay"]["elapsed_sec"] == metrics["replay"]["quick_replay"]["elapsed_sec"]
    assert data["replay"]["full_replay"]["elapsed_sec"] == metrics["replay"]["full_replay"]["elapsed_sec"]
    assert data["unit_tests"]["total_collected"] == metrics["unit_tests"]["total_collected"]

    # All 5 selected tasks verified on full-Flash gemini-3-flash-preview
    se = data["solver_evidence"]
    assert len(se) == 5
    for row in se:
        assert row["active_model"] == "gemini-3-flash-preview"
        assert row["passed"] is True

    # Multi-vendor benchmark embedded & synced across docs and explorer
    mb = data.get("model_benchmark") or {}
    assert len(mb.get("models") or []) >= 5
    assert len(mb.get("task_ids") or []) == 5
    for fname, content in (
        ("README.md", readme_text),
        ("TECHNICAL_REPORT.md", report_text),
        ("docs/index.html", html_text),
    ):
        assert "DeepSeek V3.2" in content, f"Missing cross-vendor benchmark in {fname}"
        assert "Kiln Hybrid" in content, f"Missing enterprise cost model in {fname}"

    # reports/integrity.json replay timings must match reports/replay_metrics.json
    integ = json.loads((cfg.root / "reports" / "integrity.json").read_text(encoding="utf-8"))
    assert integ["unit_economics"]["measured_quick_replay_sec"] == metrics["replay"]["quick_replay"]["elapsed_sec"]
    assert integ["unit_economics"]["measured_full_replay_sec"] == metrics["replay"]["full_replay"]["elapsed_sec"]
