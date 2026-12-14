"""Compute the Harbor reward from per-test results (regression-gated feature share).

- any pass_to_pass (regression) test not passing  -> 0.0
- otherwise                                       -> passing share of fail_to_pass tests
- no results file (environment crash)             -> no reward written (Harbor reports null)
"""

import json
import sys
from pathlib import Path


def main(results_path: str, f2p_path: str, p2p_path: str, reward_path: str) -> int:
    results_file = Path(results_path)
    if not results_file.exists():
        print(f"grade: {results_path} missing; test run crashed, no reward written")
        return 2

    results = json.loads(results_file.read_text())
    f2p = json.loads(Path(f2p_path).read_text())
    p2p = json.loads(Path(p2p_path).read_text())

    def passed(test_id: str) -> bool:
        return results.get(test_id) == "passed"

    p2p_failed = [t for t in p2p if not passed(t)]
    f2p_passed = [t for t in f2p if passed(t)]
    f2p_failed = [t for t in f2p if not passed(t)]

    if p2p_failed:
        reward = 0.0
    elif not f2p:
        reward = 0.0
    else:
        reward = round(len(f2p_passed) / len(f2p), 4)

    summary = {
        "reward": reward,
        "fail_to_pass": {"total": len(f2p), "passed": len(f2p_passed), "failed": f2p_failed},
        "pass_to_pass": {"total": len(p2p), "failed": p2p_failed},
    }
    Path(reward_path).write_text(f"{reward}\n")
    Path(reward_path).with_name("grade.json").write_text(json.dumps(summary, indent=2))
    print(
        f"grade: reward={reward} f2p={len(f2p_passed)}/{len(f2p)} "
        f"p2p_failed={len(p2p_failed)}/{len(p2p)}"
    )
    for t in p2p_failed[:20]:
        print(f"  regression FAILED: {t}")
    for t in f2p_failed[:20]:
        print(f"  feature FAILED: {t}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
