from __future__ import annotations

import json
import tomllib
from pathlib import Path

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
        assert t_integ["cheater_audit"]["passed"] is True
        assert t_integ["instruction_leak_audit"]["passed"] is True
        assert t_integ["difficulty_pass_at_3"]["runs_completed"] == 3

        toml_data = tomllib.loads((cfg.root / "tasks" / tid / "task.toml").read_text(encoding="utf-8"))
        tc = toml_data["metadata"]["trust_card"]
        assert tc["leak_audit"] == "PASS"
        assert tc["tamper_audit"] == "PASS"
        assert tc["cheater_audit"] == "PASS"
        assert tc["instruction_leak_audit"] == "PASS"
        assert tc["nop_reward"] == 0.0
        assert tc["oracle_reward"] == 1.0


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
    assert "INSTRUCTION LEAK" in reason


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
