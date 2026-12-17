"""pytest plugin: record the outcome of every test node id as JSON.

Loaded with `PYTHONPATH=/tests python -m pytest -p results_plugin ...`.
Output path comes from $RESULTS_PATH (default /logs/verifier/results.json).
"""

import json
import os

_results: dict[str, str] = {}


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
    path = os.environ.get("RESULTS_PATH", "/logs/verifier/results.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(dict(sorted(_results.items())), f, indent=1)
