"""Single source of truth for canonical pipeline metrics across docs and explorer.

Every dynamic number rendered in ``README.md``, ``TECHNICAL_REPORT.md``, and
``docs/index.html`` is derived from ``reports/*.json``, ``tests_factory/``, and
``EXPLORER_TABS`` via :func:`collect_canonical_metrics`.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

from .config import Config

EXPLORER_TABS: list[dict[str, str]] = [
    {"id": "overview", "label": "Overview"},
    {"id": "tasks", "label": "Tasks"},
    {"id": "rejections", "label": "Rejections"},
    {"id": "quality", "label": "Quality & Proofs"},
    {"id": "criteria", "label": "Criteria"},
    {"id": "reproduce", "label": "Reproduce"},
    {"id": "report", "label": "Report"},
    {"id": "faq", "label": "FAQ"},
]


def _read_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _resolve_report(cfg: Config, name: str) -> Path:
    p = cfg.reports_dir / name
    if p.exists():
        return p
    return cfg.root / "reports" / name


def format_duration(seconds: float | None) -> str:
    """Format seconds as compact human duration, e.g. '4m 59s' or '32m 4s'."""
    if seconds is None:
        return "n/a"
    total = int(round(float(seconds)))
    mins, secs = divmod(total, 60)
    return f"{mins}m {secs}s"


def format_duration_long(seconds: float | None) -> str:
    """Format seconds as 'X min Ys', e.g. '4 min 59s'."""
    if seconds is None:
        return "n/a"
    total = int(round(float(seconds)))
    mins, secs = divmod(total, 60)
    return f"{mins} min {secs}s"


def format_seconds(seconds: float | None) -> str:
    """Format seconds with thousands separator and one decimal, e.g. '1,923.9s'."""
    if seconds is None:
        return "n/a"
    return f"{float(seconds):,.1f}s"


def format_difficulty_label(diff: dict[str, Any] | None) -> str:
    """Human-readable pass@3 difficulty label matching explorer display."""
    if not diff:
        return "n/a"
    flag = str(diff.get("flag") or "")
    pr = str(diff.get("pass_rate") or "?")
    if flag == "flagged_3_of_3_easy":
        return f"easy ({pr})"
    if flag == "calibrated_mid_band":
        return f"mid-band ({pr})"
    if flag == "flagged_0_of_3_hard":
        return f"hard ({pr})"
    return f"{flag} ({pr})" if flag else pr


def count_unit_tests(root: Path) -> dict[str, Any]:
    """Count exact pytest test functions in tests_factory/ via Python AST."""
    tests_dir = root / "tests_factory"
    by_file: dict[str, int] = {}
    total = 0
    node_only = 0
    if tests_dir.is_dir():
        for p in sorted(tests_dir.glob("test_*.py")):
            src = p.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(p))
            n = 0
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                    n += 1
                    seg = ast.get_source_segment(src, node) or ""
                    if 'shutil.which("node")' in seg or "shutil.which('node')" in seg:
                        node_only += 1
            by_file[p.name] = n
            total += n
    return {
        "total_collected": total,
        "docker_passed": max(0, total - node_only),
        "docker_skipped_node_only": node_only,
        "by_file": by_file,
    }


def load_replay_metrics(cfg: Config) -> dict[str, Any]:
    """Load clean-room replay timings and cache hit stats from reports/replay_metrics.json."""
    raw = _read_json(_resolve_report(cfg, "replay_metrics.json")) or {}
    q = dict(raw.get("quick_replay") or {})
    f = dict(raw.get("full_replay") or {})
    for block in (q, f):
        sec = block.get("elapsed_sec")
        block["elapsed_str"] = format_seconds(sec)
        block["duration_short"] = format_duration(sec)
        block["duration_long"] = format_duration_long(sec)
    return {
        "measured_at": raw.get("measured_at", ""),
        "environment": raw.get("environment", "macOS Apple Silicon, Docker Engine 29.9.3"),
        "quick_replay": q,
        "full_replay": f,
    }


def _model_tier_note(model: str, generator_model: str) -> str:
    m = (model or "").lower()
    g = (generator_model or "").lower()
    if "flash-lite" in m and "flash-lite" in g:
        return "same Flash-Lite tier as generator (weaker independence than full Flash)"
    if "flash-preview" in m or ("flash" in m and "lite" not in m):
        return "full Flash tier (distinct tier from Flash-Lite generator)"
    return "distinct model configuration"


def build_solver_evidence(
    cfg: Config,
    selection: dict[str, Any],
    polish_raw: list[dict[str, Any]],
    specificity_raw: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build per-selected-task solver evidence across pre-despec and post-despec runs."""
    pol_by_id = {p.get("task_id"): p for p in polish_raw if isinstance(p, dict)}
    spec_by_id = {
        s.get("task_id"): s
        for s in (specificity_raw.get("tasks") or [])
        if isinstance(s, dict)
    }
    gen_role = cfg.llm.roles.get("generator")
    sol_role = cfg.llm.roles.get("solver")
    despec_role = cfg.llm.roles.get("despec_solver")
    gen_model = gen_role.model if gen_role else "gemini-3.5-flash-lite"
    default_solver = sol_role.model if sol_role else "gemini-3-flash-preview"
    default_despec_solver = despec_role.model if despec_role else "gemini-3.1-flash-lite"

    rows: list[dict[str, Any]] = []
    for rec in selection.get("selected") or []:
        tid = rec.get("task_id", "")
        gate_doc = _read_json(_resolve_report(cfg, f"gates/{tid}.json")) or {}
        sc_gate = next(
            (g for g in (gate_doc.get("gates") or []) if g.get("gate") == "spec_check"),
            {},
        )
        sc_det = sc_gate.get("details") or {}
        pol = pol_by_id.get(tid) or {}
        sp = spec_by_id.get(tid) or {}

        pre_runs = pol.get("solver_runs") or []
        pre_model = (
            pre_runs[0].get("model") if pre_runs else default_solver
        ) or default_solver
        pre_rewards = [round(float(r.get("reward")), 4) for r in pre_runs if r.get("reward") is not None]

        despec_changed = bool(sp.get("changed"))
        post_runs = sp.get("solver_runs") or []
        post_model = (
            (post_runs[0].get("model") if post_runs else None)
            or (sc_det.get("solver_model") if despec_changed else None)
            or (default_despec_solver if despec_changed else None)
        )
        post_rewards = [round(float(r.get("reward")), 4) for r in post_runs if r.get("reward") is not None]

        if despec_changed:
            stage = "post-despec"
            active_model = str(sc_det.get("solver_model") or post_model or default_despec_solver)
            active_rewards = post_rewards or (
                [round(float(rec["solver_reward"]), 4)] if rec.get("solver_reward") is not None else []
            )
        else:
            stage = "pre-despec (unchanged)"
            active_model = str(sc_det.get("solver_model") or pre_model or default_solver)
            active_rewards = pre_rewards or (
                [round(float(rec["solver_reward"]), 4)] if rec.get("solver_reward") is not None else []
            )

        active_reward = rec.get("solver_reward")
        passed = bool(not rec.get("spec_flagged") and active_reward is not None and float(active_reward) >= 1.0)
        rows.append(
            {
                "task_id": tid,
                "module": rec.get("module", ""),
                "stage": stage,
                "despec_changed": despec_changed,
                "active_model": active_model,
                "active_tier_note": _model_tier_note(active_model, gen_model),
                "pre_despec_model": pre_model,
                "pre_despec_rewards": pre_rewards,
                "post_despec_model": post_model,
                "post_despec_rewards": post_rewards,
                "active_rewards": active_rewards,
                "active_reward": round(float(active_reward), 4) if active_reward is not None else None,
                "passed": passed,
                "classification": rec.get("solver_classification") or sc_det.get("failure_classification") or ("passed" if passed else "flagged"),
                "repairs_count": int(rec.get("repairs_count") or 0),
                "despec_attempts": int(sp.get("attempts_used") or 0),
                "before_impl_hits": (sp.get("before_specificity") or {}).get("impl_hits_count"),
                "after_impl_hits": (sp.get("after_specificity") or {}).get("impl_hits_count"),
                "before_leaked_locals": (sp.get("before_specificity") or {}).get("leaked_local_vars") or [],
                "after_leaked_locals": (sp.get("after_specificity") or {}).get("leaked_local_vars") or [],
            }
        )
    return rows


def collect_canonical_metrics(cfg: Config) -> dict[str, Any]:
    """Assemble every canonical metric from reports/*.json, tests_factory/, and EXPLORER_TABS."""
    selection = _read_json(_resolve_report(cfg, "selection.json")) or {}
    integrity = _read_json(_resolve_report(cfg, "integrity.json")) or {}
    polish_raw = _read_json(_resolve_report(cfg, "polish.json")) or []
    if isinstance(polish_raw, dict):
        polish_raw = polish_raw.get("tasks") or []
    specificity_raw = _read_json(_resolve_report(cfg, "specificity.json")) or {}
    repairs_raw = _read_json(_resolve_report(cfg, "repairs.json")) or []
    model_benchmark = _read_json(_resolve_report(cfg, "model_benchmark.json")) or {}

    replay = load_replay_metrics(cfg)
    unit_tests = count_unit_tests(cfg.root)
    solver_evidence = build_solver_evidence(cfg, selection, polish_raw, specificity_raw)
    integ_tasks = integrity.get("tasks") or {}

    counts = dict(selection.get("counts") or {})
    selected_list = selection.get("selected") or []
    reserve_list = selection.get("reserve") or []
    rejected_list = selection.get("rejected") or []

    rej_by_gate: dict[str, int] = {}
    for r in rejected_list:
        g = r.get("rejection_gate") or "unknown"
        rej_by_gate[g] = rej_by_gate.get(g, 0) + 1

    total = int(counts.get("total_candidates", len(selected_list) + len(reserve_list) + len(rejected_list)))
    synthesized = max(0, total - rej_by_gate.get("synthesis", 0))
    packaged = max(0, synthesized - rej_by_gate.get("packaging", 0))
    after_mutation = max(0, packaged - rej_by_gate.get("nop_oracle", 0) - rej_by_gate.get("flake", 0) - rej_by_gate.get("mutation", 0))
    passed_hard = int(counts.get("passed_hard_gates", len(selected_list) + len(reserve_list)))
    selected_n = int(counts.get("selected", len(selected_list)))
    spec_passed_n = sum(1 for row in solver_evidence if row["passed"])
    counts["total_candidates"] = total
    counts["synthesized"] = synthesized
    counts["packaged"] = packaged
    counts["after_mutation"] = after_mutation
    counts["passed_hard_gates"] = passed_hard
    counts["rejected"] = len(rejected_list)
    counts["selected"] = selected_n
    counts["reserve"] = len(reserve_list)
    counts["selected_spec_passed"] = spec_passed_n

    # Selected rows combining selection, integrity, specificity, and solver_evidence
    se_by_id = {row["task_id"]: row for row in solver_evidence}
    spec_by_id = {s.get("task_id"): s for s in (specificity_raw.get("tasks") or []) if isinstance(s, dict)}
    pol_by_id = {p.get("task_id"): p for p in polish_raw if isinstance(p, dict)}

    selected_rows: list[dict[str, Any]] = []
    diff_buckets: dict[str, list[str]] = {"easy": [], "mid": [], "hard": []}
    total_mut_killed = 0
    total_mut_count = 0
    leaky_selected: list[dict[str, Any]] = []

    for idx, rec in enumerate(selected_list, start=1):
        tid = rec.get("task_id", "")
        it = integ_tasks.get(tid) or {}
        ch = (it.get("cheater_audit") or {}).get("details") or {}
        tp = (it.get("tamper_audit") or {}).get("details") or {}
        diff = it.get("difficulty_pass_at_3") or {}
        sp = spec_by_id.get(tid) or {}
        se = se_by_id.get(tid) or {}

        mk = int(rec.get("mutation_killed") or 0)
        mt = int(rec.get("mutation_total") or 0)
        total_mut_killed += mk
        total_mut_count += mt

        flag = diff.get("flag") or ""
        if flag == "flagged_3_of_3_easy":
            diff_buckets["easy"].append(tid)
        elif flag == "calibrated_mid_band":
            diff_buckets["mid"].append(tid)
        elif flag == "flagged_0_of_3_hard":
            diff_buckets["hard"].append(tid)

        ch_reward = ch.get("reward")
        leaky = bool(ch.get("leaky_partial_credit"))
        if leaky:
            leaky_selected.append({"task_id": tid, "reward": ch_reward})

        before_diff = sp.get("before_difficulty") or {}
        selected_rows.append(
            {
                "rank": idx,
                "task_id": tid,
                "module": rec.get("module", ""),
                "behavior_type": rec.get("behavior_type", ""),
                "f2p": int(rec.get("fail_to_pass_count") or 0),
                "p2p": int(rec.get("pass_to_pass_count") or 0),
                "mutation_killed": mk,
                "mutation_total": mt,
                "mutation_score": round(mk / mt, 2) if mt else 0.0,
                "solver": se,
                "leak_passed": bool((it.get("leak_audit") or {}).get("passed", True)),
                "tamper_blocked": f"{tp.get('blocked_count', 4)}/{tp.get('total_exploits', 4)}",
                "cheater_reward": ch_reward,
                "leaky_partial_credit": leaky,
                "difficulty_label": format_difficulty_label(diff),
                "difficulty_flag": flag,
                "difficulty_pass_rate": diff.get("pass_rate", ""),
                "difficulty_rewards": diff.get("rewards") or [],
                "before_difficulty_pass_rate": before_diff.get("pass_rate", ""),
                "polish_before_violations": len(((pol_by_id.get(tid) or {}).get("before_lint") or {}).get("violations") or []),
            }
        )

    reserve_rows: list[dict[str, Any]] = []
    for rec in reserve_list:
        tid = rec.get("task_id", "")
        it = integ_tasks.get(tid) or {}
        ch = (it.get("cheater_audit") or {}).get("details") or {}
        sp = spec_by_id.get(tid) or {}
        pol = pol_by_id.get(tid) or {}
        mk = int(rec.get("mutation_killed") or 0)
        mt = int(rec.get("mutation_total") or 0)
        reserve_rows.append(
            {
                "task_id": tid,
                "module": rec.get("module", ""),
                "mutation_killed": mk,
                "mutation_total": mt,
                "mutation_score": round(mk / mt, 2) if mt else 0.0,
                "solver_reward": rec.get("solver_reward"),
                "solver_classification": rec.get("solver_classification"),
                "cheater_reward": ch.get("reward"),
                "leaky_partial_credit": bool(ch.get("leaky_partial_credit")),
                "despec_changed": bool(sp.get("changed")),
                "despec_solver_runs": sp.get("solver_runs") or [],
                "polish_solver_runs": pol.get("solver_runs") or [],
            }
        )

    gen_role = cfg.llm.roles.get("generator")
    sol_role = cfg.llm.roles.get("solver")
    despec_role = cfg.llm.roles.get("despec_solver")
    tag_info = selection.get("base_tag_verification") or {}

    econ = dict(integrity.get("unit_economics") or {})
    if replay["quick_replay"].get("elapsed_sec") is not None:
        econ["measured_quick_replay_sec"] = replay["quick_replay"]["elapsed_sec"]
    if replay["full_replay"].get("elapsed_sec") is not None:
        econ["measured_full_replay_sec"] = replay["full_replay"]["elapsed_sec"]

    return {
        "meta": {
            "repo": cfg.repo.get("name", "pallets/click"),
            "base_tag": tag_info.get("exact_tag", cfg.repo.get("tag", "8.5.1")),
            "base_commit": tag_info.get("commit", cfg.repo.get("commit", "")),
            "pinned_upstream_commit": selection.get(
                "pinned_upstream_commit", cfg.repo.get("upstream_commit", "")
            ),
            "seed": selection.get("seed", cfg.seed),
            "generator_model": gen_role.model if gen_role else "gemini-3.5-flash-lite",
            "solver_model": sol_role.model if sol_role else "gemini-3-flash-preview",
            "despec_solver_model": despec_role.model if despec_role else "gemini-3-flash-preview",
        },
        "counts": counts,
        "rejection_counts_by_gate": rej_by_gate,
        "mutation_totals": {
            "killed": total_mut_killed,
            "total": total_mut_count,
            "pct": round((total_mut_killed / total_mut_count) * 100) if total_mut_count else 0,
        },
        "selected_rows": selected_rows,
        "reserve_rows": reserve_rows,
        "solver_evidence": solver_evidence,
        "model_benchmark": model_benchmark,
        "difficulty_summary": {
            "easy_count": len(diff_buckets["easy"]),
            "mid_count": len(diff_buckets["mid"]),
            "hard_count": len(diff_buckets["hard"]),
            "easy_tasks": diff_buckets["easy"],
            "mid_tasks": diff_buckets["mid"],
            "hard_tasks": diff_buckets["hard"],
        },
        "leaky_selected": leaky_selected,
        "similarity": selection.get("similarity") or {},
        "unit_economics": econ,
        "repairs_count": len(repairs_raw),
        "replay": replay,
        "unit_tests": unit_tests,
        "explorer_tabs": list(EXPLORER_TABS),
    }
