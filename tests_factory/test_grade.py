"""Offline tests for the Innodata reward formula in grade.py."""

import importlib.util
import json
from pathlib import Path

GRADE_PATH = (
    Path(__file__).resolve().parent.parent / "factory" / "templates" / "tests" / "grade.py"
)
spec = importlib.util.spec_from_file_location("grade", GRADE_PATH)
grade = importlib.util.module_from_spec(spec)
spec.loader.exec_module(grade)


def _run_grade(tmp_path, results, f2p, p2p):
    res_p = tmp_path / "results.json"
    if results is not None:
        res_p.write_text(json.dumps(results))
    f2p_p = tmp_path / "fail_to_pass.json"
    p2p_p = tmp_path / "pass_to_pass.json"
    rew_p = tmp_path / "reward.txt"
    f2p_p.write_text(json.dumps(f2p))
    p2p_p.write_text(json.dumps(p2p))
    rc = grade.main(str(res_p), str(f2p_p), str(p2p_p), str(rew_p))
    return rc, (float(rew_p.read_text().strip()) if rew_p.exists() else None)


def test_nop_gives_zero(tmp_path):
    rc, rew = _run_grade(tmp_path, {"f1": "failed", "f2": "failed", "r1": "passed"}, ["f1", "f2"], ["r1"])
    assert rc == 0 and rew == 0.0


def test_oracle_gives_one(tmp_path):
    rc, rew = _run_grade(tmp_path, {"f1": "passed", "f2": "passed", "r1": "passed"}, ["f1", "f2"], ["r1"])
    assert rc == 0 and rew == 1.0


def test_partial_feature_credit(tmp_path):
    rc, rew = _run_grade(tmp_path, {"f1": "passed", "f2": "failed", "r1": "passed"}, ["f1", "f2"], ["r1"])
    assert rc == 0 and rew == 0.5


def test_any_regression_failure_zeroes_reward(tmp_path):
    rc, rew = _run_grade(tmp_path, {"f1": "passed", "f2": "passed", "r1": "failed"}, ["f1", "f2"], ["r1"])
    assert rc == 0 and rew == 0.0


def test_missing_results_leaves_reward_null(tmp_path):
    rc, rew = _run_grade(tmp_path, None, ["f1"], ["r1"])
    assert rc == 2 and rew is None
