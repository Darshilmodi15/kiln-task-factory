"""Offline unit tests for repo mapping, mutation AST, name audit, semantic novelty, ranking & similarity."""

import json
from pathlib import Path

from factory.audit import audit_instruction_names
from factory.config import load_config
from factory.diversity import select_diverse_tasks
from factory.generator import check_proposal_rules, check_synthesized_rules
from factory.mutation import generate_mutants_for_file, parse_patched_lines
from factory.novelty import semantic_novelty_check
from factory.repo_map import format_repo_map, map_click_repo, verify_base_commit_tag
from factory.similarity import compute_similarity_report
from factory.spec_check import extract_json

ROOT = Path(__file__).resolve().parent.parent


def test_repo_map_and_exact_release_tag():
    click_dir = ROOT / "click"
    if not click_dir.exists():
        return
    cfg = load_config()
    tag_info = verify_base_commit_tag(click_dir, cfg.repo["tag"], cfg.repo["commit"])
    assert tag_info["exact_tag"] == "8.5.1"
    assert tag_info["verified"] is True

    areas = map_click_repo(click_dir)
    mods = {a["module"] for a in areas}
    assert {"types", "formatting", "shell_completion", "testing", "context", "options"}.issubset(mods)
    assert "edit" not in [f["sig"].split("(", 1)[0] for a in areas for f in a["functions"]]
    assert "Editor" not in [c["name"] for a in areas for c in a["classes"]]


def test_parse_patched_lines_and_rich_mutants_strictly_on_changed_lines():
    patch = (
        "diff --git a/src/click/utils.py b/src/click/utils.py\n"
        "--- a/src/click/utils.py\n"
        "+++ b/src/click/utils.py\n"
        "@@ -1,2 +1,11 @@\n"
        " def keep():\n"
        "     return 0\n"
        "+def format_count(count: int, singular: str, plural: str | None = None) -> str:\n"
        "+    \"\"\"Docstring should not be mutated.\"\"\"\n"
        "+    if count < 0:\n"
        "+        raise ValueError('negative')\n"
        "+    if plural is None:\n"
        "+        plural = f'{singular}s'\n"
        "+    label = singular if count == 1 else plural\n"
        "+    return f'{count} {label}'\n"
    )
    touched = parse_patched_lines(patch)
    assert touched == {"src/click/utils.py": {3, 4, 5, 6, 7, 8, 9, 10}}
    src = (
        "def keep():\n"
        "    return 0\n"
        "def format_count(count: int, singular: str, plural: str | None = None) -> str:\n"
        "    \"\"\"Docstring should not be mutated.\"\"\"\n"
        "    if count < 0:\n"
        "        raise ValueError('negative')\n"
        "    if plural is None:\n"
        "        plural = f'{singular}s'\n"
        "    label = singular if count == 1 else plural\n"
        "    return f'{count} {label}'\n"
    )
    mutants = generate_mutants_for_file("src/click/utils.py", src, touched["src/click/utils.py"], max_per_file=16)
    kinds = {m.kind for m in mutants}
    assert len(mutants) >= 8
    assert {"invert_if", "flip_compare", "return_none", "drop_raise", "flip_ifexp"}.issubset(kinds)
    assert all(m.line in touched["src/click/utils.py"] for m in mutants)
    # Line 4 is docstring — never mutated
    assert all(m.line != 4 for m in mutants)


def test_rule_filters_block_bugfix_network_and_edit():
    assert check_proposal_rules({
        "task_id": "click-fix-crash",
        "title": "Bug fix for crash",
        "target_files": ["src/click/utils.py"],
    }) is not None
    assert check_proposal_rules({
        "task_id": "click-edit-hook",
        "title": "Extend click.edit",
        "target_files": ["src/click/termui.py"],
    }) is not None
    assert check_synthesized_rules(
        [{"file": "src/click/utils.py", "target": "a", "replacement": "b"}],
        "import requests\ndef test_x(): pass\n",
        "x" * 200,
    ) is not None
    assert check_synthesized_rules(
        [{"file": "src/click/utils.py", "target": "a", "replacement": "b"}],
        "import click\ndef test_x(): click.edit('hi')\n",
        "x" * 200,
    ) is not None


def test_semantic_novelty_flags_existing_click_apis(tmp_path):
    cfg = load_config()
    if not (cfg.root / cfg.repo["local_path"]).exists():
        return
    for name, mod, inst in [
        ("click-ctx-cleanup", "context", "Add Context.defer_cleanup to run teardown callbacks."),
        ("click-env-iso", "testing", "Add CliRunner.isolated_env to temporarily set and unset environment variables."),
        ("click-atomic", "utils", "Add atomic_file utility context manager to write via temp file."),
    ]:
        tdir = tmp_path / name
        (tdir / "solution").mkdir(parents=True)
        (tdir / "task.toml").write_text(f'[metadata]\nmodule = "{mod}"\ntitle = "{name}"\n')
        (tdir / "instruction.md").write_text(inst)
        (tdir / "solution" / "reference.patch").write_text("")
        ok, reason, details = semantic_novelty_check(tdir, cfg)
        assert not ok, f"expected semantic duplicate for {name}"
        assert details["semantic_overlaps"]
        assert details["semantic_overlaps"][0]["existing_api_evidence"]


def test_static_name_audit_catches_missing_identifier(tmp_path):
    cfg = load_config(out_dir=tmp_path)
    if not (cfg.root / cfg.repo["local_path"]).exists():
        return
    tdir = tmp_path / "t-audit"
    (tdir / "solution").mkdir(parents=True)
    (tdir / "tests").mkdir(parents=True)
    patch = (ROOT / "examples" / "smoke_format_count" / "reference.patch").read_text()
    (tdir / "solution" / "reference.patch").write_text(patch)
    (tdir / "tests" / "test_feature_smoke.py").write_text(
        "def test_x():\n    from click.utils import format_count\n    assert format_count(1, 'a', plural='as') == '1 a'\n"
    )
    (tdir / "tests" / "fail_to_pass.json").write_text(json.dumps(["tests/test_feature_smoke.py::test_x"]))
    (tdir / "instruction.md").write_text("Add a helper function to click.utils (forgot to name it!).\n")
    res = audit_instruction_names(tdir, cfg)
    assert not res["passed"]
    assert "format_count" in res["missing_identifiers"]

    (tdir / "instruction.md").write_text("Add `format_count(count, singular, plural=None)` to `click.utils`.\n")
    res2 = audit_instruction_names(tdir, cfg)
    assert res2["passed"]


def test_selection_enforces_distinct_modules_then_ranks_by_spec_and_mutants():
    records = [
        {"task_id": "t_types_1", "title": "1", "module": "types", "behavior_type": "param", "accepted": True, "mutation_score": 0.9, "mutation_killed": 14, "mutation_total": 15, "spec_flagged": False, "solver_reward": 1.0},
        {"task_id": "t_types_2", "title": "2", "module": "types", "behavior_type": "param2", "accepted": True, "mutation_score": 0.95, "mutation_killed": 15, "mutation_total": 16, "spec_flagged": False, "solver_reward": 1.0},
        {"task_id": "t_fmt_1", "title": "3", "module": "formatting", "behavior_type": "help", "accepted": True, "mutation_score": 0.85, "mutation_killed": 10, "mutation_total": 12, "spec_flagged": True, "solver_reward": 0.0},
    ]
    sel = select_diverse_tasks(records, k=2)
    # Hard distinct-module constraint picks 1 from types (the stronger t_types_2) + 1 from formatting
    assert sel["distinct_modules_hard_constraint_met"] is True
    assert {r["task_id"] for r in sel["selected"]} == {"t_types_2", "t_fmt_1"}


def test_novelty_uses_pinned_upstream_commit():
    from factory.novelty import resolve_upstream_head

    cfg = load_config()
    assert resolve_upstream_head(cfg, fetch=False) == "08b803cf32ceb2ae6a772c62d5da42757a897d44"


def test_similarity_report(tmp_path):
    t1, t2 = tmp_path / "a", tmp_path / "b"
    for d, inst, patch in [
        (t1, "Add Regexp parameter type to click.types.", "+class Regexp(ParamType):\n+    name = 'regexp'\n"),
        (t2, "Add to_json formatting to ClickException in click.exceptions.", "+def to_json(self):\n+    return json.dumps({})\n"),
    ]:
        (d / "solution").mkdir(parents=True)
        (d / "instruction.md").write_text(inst)
        (d / "solution" / "reference.patch").write_text(patch)
    sim = compute_similarity_report([
        {"task_id": "a", "task_dir": str(t1)},
        {"task_id": "b", "task_dir": str(t2)},
    ])
    assert sim["patch_similarity"]["max_off_diagonal"] < 0.5
    assert sim["instruction_similarity"]["max_off_diagonal"] < 0.5


def test_extract_json_and_blocks():
    from factory.blocks import parse_synthesis_blocks

    assert extract_json("```json\n{\"a\": 1,}\n```") == {"a": 1}
    alt = (
        "===INSTRUCTION===\nSpec.\n"
        "===EDIT: src/click/types.py===\n"
        "<<<TARGET\nx = 1\n=======\nx = 2\n>>>>>>> REPLACE\n"
        "===TESTS===\ndef test_x(): assert True\n===END==="
    )
    _, edits2, _ = parse_synthesis_blocks(alt)
    assert len(edits2) == 1 and edits2[0]["replacement"] == "x = 2"
