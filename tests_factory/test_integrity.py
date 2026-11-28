from __future__ import annotations

import json
import tomllib
from pathlib import Path

from factory.audit import lint_instruction
from factory.config import load_config
from factory.integrity import (
    build_trust_card,
    compute_unit_economics,
    run_instruction_leak_audit,
    write_trust_card_to_task_toml,
)


def test_integrity_report_and_task_toml_trust_cards() -> None:
    cfg = load_config()
    sel = json.loads((cfg.root / "reports" / "selection.json").read_text(encoding="utf-8"))
    integ = json.loads((cfg.root / "reports" / "integrity.json").read_text(encoding="utf-8"))

    selected_ids = [r["task_id"] for r in sel["selected"]]
    assert len(selected_ids) == 5

    for tid in selected_ids:
        t_integ = integ["tasks"][tid]
        assert t_integ["leak_audit"]["passed"] is True
        assert t_integ["tamper_audit"]["passed"] is True
        assert t_integ["tamper_audit"]["details"]["total_exploits"] == 4
        assert t_integ["tamper_audit"]["details"]["blocked_count"] == 4
        assert t_integ["tamper_audit"]["details"]["src_click_forge_reward"] == 0.0
        assert t_integ["cheater_audit"]["passed"] is True
        ch_det = t_integ["cheater_audit"]["details"]
        assert ch_det["verdict"] == "pass"
        assert len(ch_det["strategies"]) == 3
        assert isinstance(ch_det["reward"], float) and ch_det["reward"] < 1.0
        assert ch_det["leaky_partial_credit"] == (ch_det["reward"] > 0.5)
        assert t_integ["instruction_leak_audit"]["passed"] is True
        assert lint_instruction((cfg.root / "tasks" / tid / "instruction.md").read_text(encoding="utf-8"))["passed"] is True
        assert t_integ["difficulty_pass_at_3"]["runs_completed"] == 3

        toml_data = tomllib.loads((cfg.root / "tasks" / tid / "task.toml").read_text(encoding="utf-8"))
        tc = toml_data["metadata"]["trust_card"]
        assert tc["leak_audit"] == "PASS"
        assert tc["tamper_audit"] == "PASS"
        assert tc["tamper_blocked"] == "4/4"
        assert tc["cheater_audit"] == "PASS"
        assert isinstance(tc["cheater_reward"], float)
        assert tc["leaky_partial_credit"] == (tc["cheater_reward"] > 0.5)
        assert tc["instruction_leak_audit"] == "PASS"
        assert tc["nop_reward"] == 0.0
        assert tc["oracle_reward"] == 1.0

    rec = json.loads((cfg.root / "reports" / "recorded_run.json").read_text(encoding="utf-8"))
    assert rec["nop"]["reward"] == 0.0
    assert rec["oracle"]["reward"] == 1.0

    explorer_html = (cfg.root / "docs" / "index.html").read_text(encoding="utf-8")
    assert "Run It Yourself in Two Commands" in explorer_html
    assert "RECORDED OUTPUT" in explorer_html
    assert "src_click_forge_results" in explorer_html
    assert "leaky_partial_credit" in explorer_html
    assert "(reused) (reused)" not in explorer_html


def test_instruction_lint_rejects_hedging_and_markers() -> None:
    bad = "===INSTRUCTION\nWait, should we use .search() or .match()? Let's try or maybe something like this.\n===END===\n"
    res = lint_instruction(bad)
    assert res["passed"] is False
    rules = {v["rule"] for v in res["violations"]}
    assert "leftover_marker" in rules
    assert "hedging_wait" in rules
    assert "hedging_lets" in rules
    assert "question_in_spec" in rules

    good = "Implement `Regexp` in `src/click/types.py` using `self.pattern.search(str_value)` (supports `r\"a?\"`).\n"
    assert lint_instruction(good)["passed"] is True


def test_instruction_leak_audit_catches_leaks(tmp_path: Path) -> None:
    cfg = load_config()
    tdir = tmp_path / "leaky-task"
    (tdir / "tests").mkdir(parents=True)
    (tdir / "tests" / "fail_to_pass.json").write_text(
        json.dumps(["tests/test_feature_leaky.py::test_secret_behavior"]), encoding="utf-8"
    )
    (tdir / "instruction.md").write_text(
        "Make tests/test_feature_leaky.py pass (`test_secret_behavior`):\nassert result == 42\n",
        encoding="utf-8",
    )
    ok, reason, details = run_instruction_leak_audit(tdir, cfg)
    assert ok is False
    assert "test_secret_behavior" in details["after"]["leaked_test_functions"]
    assert "tests/test_feature_leaky.py" in details["after"]["leaked_test_paths"]
    assert len(details["after"]["assert_lines"]) == 1
    assert "INSTRUCTION" in reason


def test_unit_economics_and_trust_card_writer(tmp_path: Path) -> None:
    cfg = load_config()
    sel = json.loads((cfg.root / "reports" / "selection.json").read_text(encoding="utf-8"))
    econ = compute_unit_economics(cfg, sel)
    assert econ["active_pipeline_llm_calls"] == 144
    assert econ["calls_per_selected_task"] == 28.8
    assert econ["selected_yield_pct"] == 10.0
    assert econ["survivor_yield_pct"] == 14.0

    fake_task = tmp_path / "demo-task"
    fake_task.mkdir()
    (fake_task / "task.toml").write_text('[metadata]\nmodule = "types"\n', encoding="utf-8")
    tc = build_trust_card(
        {"mutation_killed": 10, "mutation_total": 12, "mutation_score": 0.83, "name_audit_passed": True, "solver_reward": 1.0, "repairs_count": 0},
        {
            "leak_audit": {"passed": True},
            "tamper_audit": {"passed": True},
            "cheater_audit": {"passed": True},
            "difficulty_pass_at_3": {"pass_rate": "1/3", "model": "gemini-3.5-flash-lite", "flag": "calibrated_mid_band"},
        },
        econ,
    )
    write_trust_card_to_task_toml(fake_task, tc)
    parsed = tomllib.loads((fake_task / "task.toml").read_text(encoding="utf-8"))
    assert parsed["metadata"]["trust_card"]["pass_at_3"] == "1/3"
    assert parsed["metadata"]["trust_card"]["leak_audit"] == "PASS"
