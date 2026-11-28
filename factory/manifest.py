from __future__ import annotations

import difflib
import json
from pathlib import Path
from typing import Any

from .config import Config


def _build_test_patch(task_dir: Path) -> str:
    """Render newly added feature test file(s) as a unified diff (SWE-bench test_patch)."""
    chunks: list[str] = []
    for tf in sorted((task_dir / "tests").glob("test_feature_*.py")):
        lines = tf.read_text(encoding="utf-8").splitlines(keepends=True)
        diff = "".join(
            difflib.unified_diff(
                [],
                lines,
                fromfile="/dev/null",
                tofile=f"b/tests/{tf.name}",
            )
        )
        chunks.append(f"diff --git a/tests/{tf.name} b/tests/{tf.name}\nnew file mode 100644\n{diff}")
    return "\n".join(chunks)


def build_swebench_manifest(cfg: Config, out_path: Path | None = None) -> Path:
    """Export the 5 selected tasks in standard SWE-bench JSONL format plus Kiln Trust Card extensions.

    Standard SWE-bench fields:
      instance_id, repo, base_commit, problem_statement, patch, test_patch, FAIL_TO_PASS, PASS_TO_PASS
    Kiln extension fields:
      trust_card, harbor_task_path, license
    """
    sel_path = cfg.reports_dir / "selection.json"
    if not sel_path.exists():
        sel_path = cfg.root / "reports" / "selection.json"
    selection = json.loads(sel_path.read_text(encoding="utf-8"))

    integ_path = cfg.reports_dir / "integrity.json"
    if not integ_path.exists():
        integ_path = cfg.root / "reports" / "integrity.json"
    integrity_tasks = (
        json.loads(integ_path.read_text(encoding="utf-8")).get("tasks", {})
        if integ_path.exists()
        else {}
    )

    repo_name = cfg.repo.get("name", "pallets/click")
    base_commit = cfg.repo.get("commit", "")
    target = out_path if out_path is not None else (cfg.reports_dir / "manifest.jsonl")
    target.parent.mkdir(parents=True, exist_ok=True)

    rows: list[str] = []
    for rec in selection.get("selected", []):
        tid = rec["task_id"]
        tdir = cfg.tasks_dir / tid
        if not tdir.is_dir():
            tdir = cfg.root / "tasks" / tid

        problem_statement = (tdir / "instruction.md").read_text(encoding="utf-8")
        patch = (tdir / "solution" / "reference.patch").read_text(encoding="utf-8")
        test_patch = _build_test_patch(tdir)
        f2p = json.loads((tdir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
        p2p = json.loads((tdir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
        trust_card: dict[str, Any] = (integrity_tasks.get(tid) or {}).get("trust_card", {})

        entry = {
            "instance_id": f"pallets__click-{tid}",
            "repo": repo_name,
            "base_commit": base_commit,
            "problem_statement": problem_statement,
            "patch": patch,
            "test_patch": test_patch,
            "FAIL_TO_PASS": f2p,
            "PASS_TO_PASS": p2p,
            "trust_card": trust_card,
            "harbor_task_path": f"tasks/{tid}",
            "license": "MIT (task package) / BSD-3-Clause (pallets/click)",
        }
        rows.append(json.dumps(entry, ensure_ascii=True))

    target.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return target
