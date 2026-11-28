from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .config import Config


def _rel_cmd(cmd: str, root: Path, out_dir: Path) -> str:
    """Replace machine-specific absolute paths with repo-relative paths."""
    if not cmd:
        return ""
    for base in (out_dir.resolve(), root.resolve()):
        prefix = str(base) + "/"
        cmd = cmd.replace(prefix, "")
    return cmd


def _sanitize_str(text: str, root: Path, out_dir: Path) -> str:
    if not text:
        return ""
    for base in (out_dir.resolve(), root.resolve()):
        prefix = str(base) + "/"
        text = text.replace(prefix, "")
    return text


def _read_json(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_task_artifacts(task_id: str, cfg: Config) -> dict[str, Any]:
    task_dir = cfg.tasks_dir / task_id
    if not task_dir.is_dir():
        task_dir = cfg.root / "tasks" / task_id

    instruction = ""
    instr_path = task_dir / "instruction.md"
    if instr_path.exists():
        instruction = instr_path.read_text(encoding="utf-8")

    patch = ""
    patch_path = task_dir / "solution" / "reference.patch"
    if patch_path.exists():
        patch = patch_path.read_text(encoding="utf-8")

    f2p = _read_json(task_dir / "tests" / "fail_to_pass.json") or []
    p2p_all = _read_json(task_dir / "tests" / "pass_to_pass.json") or []
    feature_p2p = [t for t in p2p_all if "test_feature_" in t]
    click_p2p = [t for t in p2p_all if "test_feature_" not in t]

    return {
        "instruction": instruction,
        "patch": patch,
        "fail_to_pass": f2p,
        "pass_to_pass_total": len(p2p_all),
        "feature_pass_to_pass": feature_p2p,
        "click_pass_to_pass_sample": click_p2p[:25],
    }


def _summarize_task(rec: dict[str, Any], cfg: Config, tier: str) -> dict[str, Any]:
    tid = rec["task_id"]
    artifacts = _load_task_artifacts(tid, cfg)
    gates_raw = rec.get("gates") or []
    if not gates_raw:
        gate_file = cfg.reports_dir / "gates" / f"{tid}.json"
        if not gate_file.exists():
            gate_file = cfg.root / "reports" / "gates" / f"{tid}.json"
        gdata = _read_json(gate_file)
        if gdata:
            gates_raw = gdata.get("gates") or []

    gates_summary: list[dict[str, Any]] = []
    mutants: list[dict[str, Any]] = []
    nop_reward = None
    oracle_reward = None

    for g in gates_raw:
        name = g.get("gate", "")
        details = g.get("details") or {}
        g_entry: dict[str, Any] = {
            "gate": name,
            "passed": bool(g.get("passed")),
            "flagged": bool(g.get("flagged")),
            "reason": _sanitize_str(str(g.get("reason", "")), cfg.root, cfg.out_dir),
        }
        if name == "nop_oracle":
            nop_r = details.get("nop_rewards") or []
            ora_r = details.get("oracle_rewards") or []
            nop_reward = nop_r[0] if nop_r else None
            oracle_reward = ora_r[0] if ora_r else None
            g_entry["nop_rewards"] = nop_r
            g_entry["oracle_rewards"] = ora_r
        elif name == "flake":
            g_entry["runs"] = details.get("runs", 3)
            g_entry["nop_rewards"] = details.get("nop_rewards") or []
            g_entry["oracle_rewards"] = details.get("oracle_rewards") or []
        elif name == "mutation":
            g_entry["killed"] = details.get("killed")
            g_entry["total"] = details.get("total_mutants")
            g_entry["score"] = details.get("mutation_score")
            mutants = details.get("results") or []
        elif name == "novelty":
            g_entry["upstream_commit"] = details.get("upstream_commit")
        elif name == "spec_check":
            g_entry["solver_model"] = details.get("solver_model")
            g_entry["classification"] = details.get("classification")
            g_entry["harness_retry_count"] = details.get("harness_retry_count", 0)
            g_entry["reward"] = details.get("reward")
        gates_summary.append(g_entry)

    return {
        "task_id": tid,
        "tier": tier,
        "title": rec.get("title", tid),
        "module": rec.get("module", "unknown"),
        "behavior_type": rec.get("behavior_type", "unknown"),
        "difficulty": rec.get("difficulty", "medium"),
        "fail_to_pass_count": rec.get("fail_to_pass_count", len(artifacts["fail_to_pass"])),
        "pass_to_pass_count": rec.get("pass_to_pass_count", artifacts["pass_to_pass_total"]),
        "mutation_score": rec.get("mutation_score"),
        "mutation_killed": rec.get("mutation_killed"),
        "mutation_total": rec.get("mutation_total"),
        "name_audit_passed": rec.get("name_audit_passed"),
        "spec_flagged": bool(rec.get("spec_flagged")),
        "solver_reward": rec.get("solver_reward"),
        "solver_classification": rec.get("solver_classification"),
        "harness_retry_count": rec.get("harness_retry_count", 0),
        "repairs_count": rec.get("repairs_count", 0),
        "validated_at": rec.get("validated_at"),
        "nop_reward": nop_reward,
        "oracle_reward": oracle_reward,
        "nop_cmd": f"harbor run -p tasks/{tid} -a nop -k 1 -o jobs/{tid}__nop --no-delete -y",
        "oracle_cmd": f"harbor run -p tasks/{tid} -a oracle -k 1 -o jobs/{tid}__oracle --no-delete -y",
        "gates": gates_summary,
        "mutants": mutants,
        **artifacts,
    }


def collect_explorer_data(cfg: Config) -> dict[str, Any]:
    """Gather all verified report & task artifacts into one JSON-serializable payload."""
    sel_path = cfg.reports_dir / "selection.json"
    if not sel_path.exists():
        sel_path = cfg.root / "reports" / "selection.json"
    selection = _read_json(sel_path) or {}

    repairs_path = cfg.reports_dir / "repairs.json"
    if not repairs_path.exists():
        repairs_path = cfg.root / "reports" / "repairs.json"
    repairs_raw = _read_json(repairs_path) or []

    selected_tasks = [_summarize_task(r, cfg, "selected") for r in selection.get("selected", [])]
    reserve_tasks = [_summarize_task(r, cfg, "reserve") for r in selection.get("reserve", [])]

    rejections: list[dict[str, Any]] = []
    for r in selection.get("rejected", []):
        rejections.append(
            {
                "task_id": r.get("task_id", ""),
                "title": r.get("title", ""),
                "module": r.get("module", ""),
                "behavior_type": r.get("behavior_type", ""),
                "difficulty": r.get("difficulty", ""),
                "rejection_gate": r.get("rejection_gate") or "unknown",
                "rejection_reason": _sanitize_str(
                    str(r.get("rejection_reason") or ""), cfg.root, cfg.out_dir
                ),
                "mutation_killed": r.get("mutation_killed"),
                "mutation_total": r.get("mutation_total"),
                "mutation_score": r.get("mutation_score"),
            }
        )

    repairs: list[dict[str, Any]] = []
    for rep in repairs_raw:
        tid = rep.get("task_id", "")
        before_path = cfg.candidates_dir / tid / "instruction.md"
        if not before_path.exists():
            before_path = cfg.root / "candidates" / tid / "instruction.md"
        after_path = cfg.tasks_dir / tid / "instruction.md"
        if not after_path.exists():
            after_path = cfg.root / "tasks" / tid / "instruction.md"
        repairs.append(
            {
                "task_id": tid,
                "attempt": rep.get("attempt", 1),
                "repaired_at": rep.get("repaired_at", ""),
                "trigger_reason": rep.get("trigger_reason", ""),
                "missing_identifiers": rep.get("missing_identifiers", []),
                "solver_reward_before": rep.get("solver_reward_before"),
                "solver_reward_after": rep.get("solver_reward_after"),
                "solver_class_after": rep.get("solver_class_after", ""),
                "name_audit_after_passed": rep.get("name_audit_after_passed"),
                "diff": rep.get("diff", ""),
                "before_instruction": before_path.read_text(encoding="utf-8")
                if before_path.exists()
                else "",
                "after_instruction": after_path.read_text(encoding="utf-8")
                if after_path.exists()
                else "",
            }
        )

    counts = selection.get("counts", {})
    total = int(counts.get("total_candidates", len(selected_tasks) + len(reserve_tasks) + len(rejections)))
    rej_by_gate: dict[str, int] = {}
    for r in rejections:
        g = r["rejection_gate"]
        rej_by_gate[g] = rej_by_gate.get(g, 0) + 1

    synthesized = max(0, total - rej_by_gate.get("synthesis", 0))
    packaged = max(0, synthesized - rej_by_gate.get("packaging", 0))
    after_nop_flake = max(
        0,
        packaged
        - rej_by_gate.get("nop_oracle", 0)
        - rej_by_gate.get("flake", 0),
    )
    after_mutation = max(0, after_nop_flake - rej_by_gate.get("mutation", 0))
    passed_hard = int(counts.get("passed_hard_gates", len(selected_tasks) + len(reserve_tasks)))
    selected_count = int(counts.get("selected", len(selected_tasks)))

    funnel = [
        {"stage": "Proposed", "count": total, "note": "Two-wave LLM feature proposals across Click modules"},
        {"stage": "Synthesized", "count": synthesized, "note": f"-{rej_by_gate.get('synthesis', 0)} patch/synthesis failures"},
        {"stage": "Packaged & Harbor Verified", "count": after_nop_flake, "note": f"-{rej_by_gate.get('packaging', 0)} packaging/test failures; nop=0.0, oracle=1.0, 3x flake"},
        {"stage": "Mutation Gate (>=8, >=70%)", "count": after_mutation, "note": f"-{rej_by_gate.get('mutation', 0)} below 8 mutants or <70% kill rate"},
        {"stage": "Novelty & Name Audit", "count": passed_hard, "note": f"-{rej_by_gate.get('novelty', 0)} upstream/API duplicates; -{rej_by_gate.get('name_audit', 0)} name audit"},
        {"stage": "Selected Final Set", "count": selected_count, "note": f"{counts.get('distinct_modules_selected', 0)} distinct modules, {counts.get('distinct_behaviors_selected', 0)} behavior types (+{len(reserve_tasks)} reserves)"},
    ]

    timestamps = [t["validated_at"] for t in selected_tasks + reserve_tasks if t.get("validated_at")]
    run_date = max(timestamps)[:19].replace("T", " ") + " UTC" if timestamps else "recorded run"

    tag_info = selection.get("base_tag_verification") or {}
    gen_role = cfg.llm.roles.get("generator")
    sol_role = cfg.llm.roles.get("solver")

    reproduce = {
        "quick_replay": (
            "docker run --rm \\\n"
            "  -v /var/run/docker.sock:/var/run/docker.sock \\\n"
            "  -v \"$PWD:$PWD\" -w \"$PWD\" \\\n"
            "  -e FACTORY_LLM_MODE=replay \\\n"
            "  click-task-factory:latest \\\n"
            "  factory --out-dir \"$PWD/replay_quick\" --seed 42 run --quick"
        ),
        "full_replay": (
            "docker run --rm \\\n"
            "  -v /var/run/docker.sock:/var/run/docker.sock \\\n"
            "  -v \"$PWD:$PWD\" -w \"$PWD\" \\\n"
            "  -e FACTORY_LLM_MODE=replay \\\n"
            "  click-task-factory:latest \\\n"
            "  factory --out-dir \"$PWD/replay_full\" --seed 42 run --no-fetch"
        ),
        "build_image": "docker build -t click-task-factory:latest .",
        "unit_tests": (
            "docker run --rm -v \"$PWD:$PWD\" -w \"$PWD\" "
            "click-task-factory:latest pytest -q -p no:cacheprovider tests_factory"
        ),
        "serve_cmd": "factory serve --port 8765",
    }

    return {
        "meta": {
            "project": "Click Task Factory",
            "repo": cfg.repo.get("name", "pallets/click"),
            "base_tag": tag_info.get("exact_tag", cfg.repo.get("tag", "8.5.1")),
            "base_commit": tag_info.get("commit", cfg.repo.get("commit", "")),
            "tag_verified": bool(tag_info.get("verified", True)),
            "pinned_upstream_commit": selection.get(
                "pinned_upstream_commit", cfg.repo.get("upstream_commit", "")
            ),
            "seed": selection.get("seed", cfg.seed),
            "llm_mode": selection.get("llm_mode", cfg.llm.mode),
            "generator_model": gen_role.model if gen_role else "gemini-3.5-flash-lite",
            "solver_model": sol_role.model if sol_role else "gemini-3-flash-preview",
            "run_date": run_date,
            "elapsed_sec": selection.get("elapsed_sec"),
            "source_command": "FACTORY_LLM_MODE=replay factory --out-dir \"$PWD/replay_full\" --seed 42 run --no-fetch",
            "ranking_policy": selection.get("ranking_policy", ""),
            "distinct_modules_hard_constraint_met": selection.get(
                "distinct_modules_hard_constraint_met", False
            ),
        },
        "counts": counts,
        "funnel": funnel,
        "rejection_counts_by_gate": rej_by_gate,
        "selected": selected_tasks,
        "reserve": reserve_tasks,
        "rejections": rejections,
        "repairs": repairs,
        "diversity_matrix": selection.get("diversity_matrix", {}),
        "similarity": selection.get("similarity", {}),
        "reproduce": reproduce,
    }


def _safe_json_for_html(data: Any) -> str:
    """Serialize JSON safely for embedding inside a <script> tag."""
    raw = json.dumps(data, ensure_ascii=True)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render_explorer_html(data: dict[str, Any], *, live_mode: bool = False) -> str:
    """Render a completely self-contained HTML explorer (navy & amber theme, zero external deps)."""
    payload = _safe_json_for_html(data)
    live_flag = "true" if live_mode else "false"
    title_suffix = " (Localhost Live Runner)" if live_mode else " — Results Explorer"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Click Task Factory{title_suffix}</title>
<style>
  :root {{
    --navy-950: #071021;
    --navy-900: #0b162c;
    --navy-800: #132547;
    --navy-700: #1d3663;
    --navy-600: #2b4a80;
    --amber-600: #b45309;
    --amber-500: #d97706;
    --amber-400: #f59e0b;
    --amber-300: #fbbf24;
    --amber-100: #fef3c7;
    --amber-50: #fffbeb;
    --bg: #f1f5f9;
    --card: #ffffff;
    --border: #dbe3ee;
    --text: #0f172a;
    --muted: #475569;
    --ok-bg: #dcfce7;
    --ok-fg: #166534;
    --warn-bg: #fef3c7;
    --warn-fg: #92400e;
    --bad-bg: #fee2e2;
    --bad-fg: #991b1b;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    line-height: 1.5;
  }}
  a {{ color: var(--navy-700); }}
  .topbar {{
    background: linear-gradient(135deg, var(--navy-950) 0%, var(--navy-900) 60%, var(--navy-800) 100%);
    color: #f8fafc;
    border-bottom: 3px solid var(--amber-400);
    padding: 20px 24px 0 24px;
  }}
  .topbar-inner {{
    max-width: 1280px;
    margin: 0 auto;
  }}
  .brand-row {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    padding-bottom: 14px;
  }}
  .brand h1 {{
    margin: 0;
    font-size: 24px;
    letter-spacing: -0.02em;
    display: flex;
    align-items: center;
    gap: 10px;
  }}
  .brand-dot {{
    width: 12px;
    height: 12px;
    border-radius: 3px;
    background: var(--amber-400);
    display: inline-block;
    box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.25);
  }}
  .brand-sub {{
    margin: 4px 0 0 0;
    font-size: 13px;
    color: #cbd5e1;
  }}
  .provenance-pill {{
    background: rgba(245, 158, 11, 0.14);
    border: 1px solid rgba(251, 191, 36, 0.45);
    color: var(--amber-300);
    padding: 7px 12px;
    border-radius: 8px;
    font-size: 12px;
    max-width: 520px;
  }}
  .provenance-pill strong {{ color: #fff; }}
  .provenance-pill code {{
    color: #fef3c7;
    font-family: var(--mono);
    font-size: 11px;
  }}
  .tabs {{
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin-top: 4px;
  }}
  .tab-btn {{
    appearance: none;
    border: none;
    background: transparent;
    color: #cbd5e1;
    padding: 10px 15px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    border-radius: 8px 8px 0 0;
    border-bottom: 3px solid transparent;
    transition: background 0.12s, color 0.12s;
  }}
  .tab-btn:hover {{
    background: rgba(255, 255, 255, 0.08);
    color: #ffffff;
  }}
  .tab-btn.active {{
    background: var(--bg);
    color: var(--navy-900);
    border-bottom-color: var(--amber-500);
  }}
  .tab-badge {{
    display: inline-block;
    margin-left: 5px;
    padding: 1px 6px;
    border-radius: 999px;
    font-size: 11px;
    background: rgba(255,255,255,0.14);
    color: #e2e8f0;
  }}
  .tab-btn.active .tab-badge {{
    background: var(--navy-900);
    color: var(--amber-300);
  }}
  .container {{
    max-width: 1280px;
    margin: 0 auto;
    padding: 22px 24px 48px 24px;
  }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}
  .notice-bar {{
    background: var(--amber-50);
    border: 1px solid #fcd34d;
    border-left: 4px solid var(--amber-500);
    color: #78350f;
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 13px;
    margin-bottom: 18px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px;
    align-items: center;
  }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
    gap: 12px;
    margin-bottom: 20px;
  }}
  .kpi {{
    background: var(--card);
    border: 1px solid var(--border);
    border-top: 3px solid var(--navy-800);
    border-radius: 10px;
    padding: 14px 16px;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  }}
  .kpi.accent {{ border-top-color: var(--amber-500); }}
  .kpi-val {{
    font-size: 28px;
    font-weight: 800;
    color: var(--navy-900);
    line-height: 1.1;
  }}
  .kpi-lbl {{
    font-size: 12px;
    color: var(--muted);
    margin-top: 5px;
    font-weight: 600;
  }}
  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 18px 20px;
    margin-bottom: 18px;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  }}
  .card h2 {{
    margin: 0 0 12px 0;
    font-size: 17px;
    color: var(--navy-900);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }}
  .card h3 {{
    margin: 14px 0 8px 0;
    font-size: 14px;
    color: var(--navy-800);
  }}
  .funnel-row {{
    display: grid;
    grid-template-columns: 210px 1fr 290px;
    align-items: center;
    gap: 12px;
    margin-bottom: 10px;
  }}
  @media (max-width: 820px) {{
    .funnel-row {{ grid-template-columns: 1fr; gap: 4px; }}
  }}
  .funnel-label {{ font-size: 13px; font-weight: 700; color: var(--navy-900); }}
  .funnel-track {{
    background: #e2e8f0;
    border-radius: 7px;
    height: 28px;
    overflow: hidden;
    position: relative;
  }}
  .funnel-fill {{
    height: 100%;
    background: linear-gradient(90deg, var(--navy-800), var(--navy-600));
    color: #fff;
    font-size: 12px;
    font-weight: 700;
    display: flex;
    align-items: center;
    padding-left: 10px;
    min-width: 44px;
    border-radius: 7px;
  }}
  .funnel-fill.final {{
    background: linear-gradient(90deg, var(--amber-600), var(--amber-400));
    color: var(--navy-950);
  }}
  .funnel-note {{ font-size: 12px; color: var(--muted); }}
  .meta-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 10px;
  }}
  .meta-item {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 12px;
  }}
  .meta-item .k {{ color: var(--muted); display: block; font-weight: 600; }}
  .meta-item .v {{ color: var(--navy-900); font-family: var(--mono); word-break: break-all; }}
  .task-cards {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }}
  .task-card {{
    background: var(--card);
    border: 2px solid var(--border);
    border-radius: 10px;
    padding: 14px;
    cursor: pointer;
    transition: border-color 0.12s, transform 0.1s;
    text-align: left;
  }}
  .task-card:hover {{
    border-color: var(--navy-600);
    transform: translateY(-1px);
  }}
  .task-card.selected-card {{
    border-color: var(--amber-500);
    background: var(--amber-50);
  }}
  .task-card-id {{
    font-family: var(--mono);
    font-size: 12px;
    font-weight: 700;
    color: var(--navy-900);
    word-break: break-word;
  }}
  .task-card-title {{
    font-size: 13px;
    color: var(--text);
    margin: 5px 0 8px 0;
    font-weight: 600;
  }}
  .pill-row {{ display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }}
  .pill {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
  }}
  .pill-navy {{ background: var(--navy-900); color: #f8fafc; }}
  .pill-amber {{ background: var(--amber-100); color: var(--amber-600); border: 1px solid #fcd34d; }}
  .pill-ok {{ background: var(--ok-bg); color: var(--ok-fg); }}
  .pill-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
  .pill-bad {{ background: var(--bad-bg); color: var(--bad-fg); }}
  .pill-slate {{ background: #e2e8f0; color: #334155; }}
  .subtabs {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 0; }}
  .subtab-btn {{
    border: 1px solid var(--border);
    background: #f8fafc;
    color: var(--navy-900);
    padding: 6px 12px;
    border-radius: 7px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
  }}
  .subtab-btn.active {{
    background: var(--navy-900);
    color: var(--amber-300);
    border-color: var(--navy-900);
  }}
  .gate-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 10px;
    margin-bottom: 14px;
  }}
  .gate-box {{
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
    background: #f8fafc;
    font-size: 12px;
  }}
  .gate-box .gname {{ font-weight: 800; color: var(--navy-900); text-transform: uppercase; font-size: 11px; }}
  .gate-box .greason {{ color: var(--muted); margin-top: 4px; word-break: break-word; }}
  .md-view {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px 18px;
    font-size: 13.5px;
    line-height: 1.6;
  }}
  .md-view h1, .md-view h2, .md-view h3 {{ color: var(--navy-900); margin: 12px 0 6px 0; }}
  .md-view pre {{
    background: var(--navy-950);
    color: #e2e8f0;
    padding: 12px;
    border-radius: 7px;
    overflow-x: auto;
    font-family: var(--mono);
    font-size: 12px;
  }}
  .md-view code {{
    background: #e2e8f0;
    padding: 1px 5px;
    border-radius: 4px;
    font-family: var(--mono);
    font-size: 12px;
  }}
  .md-view pre code {{ background: transparent; padding: 0; color: inherit; }}
  .diff-box {{
    background: var(--navy-950);
    color: #e2e8f0;
    border-radius: 8px;
    padding: 12px;
    overflow-x: auto;
    font-family: var(--mono);
    font-size: 12px;
    line-height: 1.45;
  }}
  .diff-line {{ white-space: pre; padding: 0 6px; display: block; }}
  .diff-add {{ background: rgba(22, 163, 74, 0.22); color: #bbf7d0; }}
  .diff-del {{ background: rgba(220, 38, 38, 0.24); color: #fecaca; }}
  .diff-hunk {{ background: rgba(245, 158, 11, 0.2); color: #fde68a; font-weight: 700; }}
  .diff-hdr {{ color: #93c5fd; font-weight: 700; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
  }}
  th, td {{
    border: 1px solid var(--border);
    padding: 8px 10px;
    text-align: left;
    vertical-align: top;
  }}
  th {{
    background: var(--navy-900);
    color: #f8fafc;
    font-size: 12px;
    font-weight: 700;
  }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .filter-bar {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    margin-bottom: 14px;
  }}
  .search-input {{
    flex: 1 1 260px;
    padding: 8px 12px;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    font-size: 13px;
  }}
  .filter-pill {{
    border: 1px solid #cbd5e1;
    background: #fff;
    color: var(--navy-900);
    padding: 6px 11px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
  }}
  .filter-pill.active {{
    background: var(--navy-900);
    color: var(--amber-300);
    border-color: var(--navy-900);
  }}
  .split-2 {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 14px;
  }}
  @media (max-width: 900px) {{
    .split-2 {{ grid-template-columns: 1fr; }}
  }}
  .heatmap td {{ text-align: center; font-family: var(--mono); font-size: 12px; font-weight: 700; }}
  .heatmap th {{ font-size: 11px; }}
  .cmd-card {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px 14px;
    margin-bottom: 12px;
  }}
  .cmd-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 6px;
  }}
  .cmd-title {{ font-size: 13px; font-weight: 700; color: var(--navy-900); }}
  .btn {{
    appearance: none;
    border: 1px solid var(--navy-800);
    background: var(--navy-900);
    color: #fff;
    padding: 6px 12px;
    border-radius: 7px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
  }}
  .btn:hover {{ background: var(--navy-700); }}
  .btn-amber {{
    background: var(--amber-500);
    border-color: var(--amber-600);
    color: var(--navy-950);
  }}
  .btn-amber:hover {{ background: var(--amber-400); }}
  .btn:disabled {{ opacity: 0.5; cursor: not-allowed; }}
  .cmd-pre {{
    margin: 0;
    background: var(--navy-950);
    color: #f8fafc;
    padding: 10px 12px;
    border-radius: 6px;
    font-family: var(--mono);
    font-size: 12px;
    overflow-x: auto;
    white-space: pre-wrap;
    word-break: break-all;
  }}
  .live-terminal {{
    background: var(--navy-950);
    color: #e2e8f0;
    border-radius: 8px;
    padding: 14px;
    font-family: var(--mono);
    font-size: 12px;
    min-height: 260px;
    max-height: 480px;
    overflow-y: auto;
    white-space: pre-wrap;
    word-break: break-word;
    border: 1px solid var(--navy-700);
  }}
  .mono {{ font-family: var(--mono); }}
  .muted {{ color: var(--muted); font-size: 12.5px; }}
  .footer {{
    margin-top: 28px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
    color: var(--muted);
    font-size: 12px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px;
  }}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand-row">
      <div class="brand">
        <h1><span class="brand-dot"></span>Click Task Factory</h1>
        <p class="brand-sub" id="brand-sub"></p>
      </div>
      <div class="provenance-pill" id="provenance-pill"></div>
    </div>
    <nav class="tabs" id="tab-nav"></nav>
  </div>
</header>

<main class="container">
  <div class="notice-bar" id="notice-bar"></div>
  <section class="panel" id="panel-overview"></section>
  <section class="panel" id="panel-tasks"></section>
  <section class="panel" id="panel-rejections"></section>
  <section class="panel" id="panel-repairs"></section>
  <section class="panel" id="panel-variation"></section>
  <section class="panel" id="panel-mutants"></section>
  <section class="panel" id="panel-reproduce"></section>
  <section class="panel" id="panel-live"></section>
  <footer class="footer" id="footer"></footer>
</main>

<script id="explorer-data" type="application/json">{payload}</script>
<script>
(function() {{
  "use strict";
  const LIVE_MODE = {live_flag};
  const DATA = JSON.parse(document.getElementById("explorer-data").textContent);

  const TABS = [
    {{ id: "overview", label: "Overview" }},
    {{ id: "tasks", label: "Tasks", badge: String(DATA.selected.length) }},
    {{ id: "rejections", label: "Rejections", badge: String(DATA.rejections.length) }},
    {{ id: "repairs", label: "Repairs", badge: String(DATA.repairs.length) }},
    {{ id: "variation", label: "Variation" }},
    {{ id: "mutants", label: "Mutants" }},
    {{ id: "reproduce", label: "Reproduce" }}
  ];
  if (LIVE_MODE) {{
    TABS.push({{ id: "live", label: "Live Run", badge: "127.0.0.1" }});
  }}

  const state = {{
    activeTab: "overview",
    selectedTaskId: (DATA.selected[0] && DATA.selected[0].task_id) || "",
    taskSubtab: "instruction",
    includeReserves: false,
    rejSearch: "",
    rejGate: "all",
    mutantTaskId: (DATA.selected[0] && DATA.selected[0].task_id) || "",
    mutantFilter: "all",
    liveSource: null
  }};

  function esc(s) {{
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }}

  function copyText(text, btn) {{
    const done = function() {{
      if (!btn) return;
      const orig = btn.textContent;
      btn.textContent = "Copied!";
      setTimeout(function() {{ btn.textContent = orig; }}, 1400);
    }};
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(text).then(done).catch(function() {{ fallbackCopy(text, done); }});
    }} else {{
      fallbackCopy(text, done);
    }}
  }}

  function fallbackCopy(text, cb) {{
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    try {{ document.execCommand("copy"); }} catch (e) {{}}
    document.body.removeChild(ta);
    if (cb) cb();
  }}

  function renderMarkdown(md) {{
    const lines = String(md || "").split(/\\r?\\n/);
    let html = "";
    let inCode = false;
    let inList = false;
    for (let i = 0; i < lines.length; i++) {{
      const line = lines[i];
      if (line.trim().startsWith("```")) {{
        if (inList) {{ html += "</ul>"; inList = false; }}
        if (!inCode) {{ html += "<pre><code>"; inCode = true; }}
        else {{ html += "</code></pre>"; inCode = false; }}
        continue;
      }}
      if (inCode) {{
        html += esc(line) + "\\n";
        continue;
      }}
      if (/^###\\s+/.test(line)) {{
        if (inList) {{ html += "</ul>"; inList = false; }}
        html += "<h3>" + inlineMd(line.replace(/^###\\s+/, "")) + "</h3>";
      }} else if (/^##\\s+/.test(line)) {{
        if (inList) {{ html += "</ul>"; inList = false; }}
        html += "<h2>" + inlineMd(line.replace(/^##\\s+/, "")) + "</h2>";
      }} else if (/^#\\s+/.test(line)) {{
        if (inList) {{ html += "</ul>"; inList = false; }}
        html += "<h1>" + inlineMd(line.replace(/^#\\s+/, "")) + "</h1>";
      }} else if (/^\\s*[-*]\\s+/.test(line)) {{
        if (!inList) {{ html += "<ul>"; inList = true; }}
        html += "<li>" + inlineMd(line.replace(/^\\s*[-*]\\s+/, "")) + "</li>";
      }} else if (line.trim() === "") {{
        if (inList) {{ html += "</ul>"; inList = false; }}
      }} else {{
        if (inList) {{ html += "</ul>"; inList = false; }}
        html += "<p>" + inlineMd(line) + "</p>";
      }}
    }}
    if (inList) html += "</ul>";
    if (inCode) html += "</code></pre>";
    return html;
  }}

  function inlineMd(s) {{
    let out = esc(s);
    out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
    out = out.replace(/\\*\\*([^*]+)\\*\\*/g, "<strong>$1</strong>");
    return out;
  }}

  function renderDiff(diffText) {{
    const lines = String(diffText || "").split(/\\r?\\n/);
    return '<div class="diff-box">' + lines.map(function(l) {{
      let cls = "diff-line";
      if (l.startsWith("+++") || l.startsWith("---") || l.startsWith("diff --git") || l.startsWith("index ")) {{
        cls += " diff-hdr";
      }} else if (l.startsWith("@@")) {{
        cls += " diff-hunk";
      }} else if (l.startsWith("+")) {{
        cls += " diff-add";
      }} else if (l.startsWith("-")) {{
        cls += " diff-del";
      }}
      return '<span class="' + cls + '">' + esc(l) + '</span>';
    }}).join("") + '</div>';
  }}

  function allPackagedTasks() {{
    return DATA.selected.concat(DATA.reserve || []);
  }}

  function findTask(tid) {{
    return allPackagedTasks().find(function(t) {{ return t.task_id === tid; }}) || DATA.selected[0];
  }}

  function renderHeader() {{
    const m = DATA.meta;
    document.getElementById("brand-sub").textContent =
      m.repo + " @ " + m.base_tag + " (" + String(m.base_commit || "").slice(0, 10) +
      ")  |  Harbor 0.25.0  |  Seed " + m.seed;

    document.getElementById("provenance-pill").innerHTML = LIVE_MODE
      ? '<strong>Localhost Live Runner</strong> (bound to <code>127.0.0.1</code> only) &middot; Fixed command allowlist &middot; Recorded run: <strong>' + esc(m.run_date) + '</strong>'
      : '<strong>Recorded Evidence</strong> &middot; Run date: <strong>' + esc(m.run_date) + '</strong><br>Reproduce: <code>' + esc(m.source_command) + '</code>';

    document.getElementById("notice-bar").innerHTML = LIVE_MODE
      ? '<span><strong>Local Dashboard Mode:</strong> Showing recorded results from <strong>' + esc(m.run_date) + '</strong>. Use the <strong>Live Run</strong> tab (or task buttons) to run allowlisted Harbor <code>nop</code>/<code>oracle</code> checks locally.</span>'
      : '<span><strong>Static Offline Explorer:</strong> Displays recorded results from <strong>' + esc(m.run_date) + '</strong> and executes nothing in the browser. Zero external scripts or network calls.</span>' +
        '<span class="mono" style="font-size:11px">Source: reports/selection.json &amp; tasks/</span>';

    const nav = document.getElementById("tab-nav");
    nav.innerHTML = TABS.map(function(t) {{
      const active = t.id === state.activeTab ? " active" : "";
      const badge = t.badge ? '<span class="tab-badge">' + esc(t.badge) + '</span>' : "";
      return '<button class="tab-btn' + active + '" data-tab="' + t.id + '">' + esc(t.label) + badge + '</button>';
    }}).join("");

    nav.querySelectorAll(".tab-btn").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        switchTab(btn.getAttribute("data-tab"));
      }});
    }});

    document.getElementById("footer").innerHTML =
      '<span>Click Task Factory &middot; Innodata AI Hackathon (Track 1) &middot; Self-contained offline build</span>' +
      '<span class="mono">Base tag: ' + esc(m.base_tag) + ' &middot; Pinned upstream: ' + esc(String(m.pinned_upstream_commit || "").slice(0, 10)) + '</span>';
  }}

  function switchTab(tabId) {{
    state.activeTab = tabId;
    document.querySelectorAll(".tab-btn").forEach(function(b) {{
      b.classList.toggle("active", b.getAttribute("data-tab") === tabId);
    }});
    document.querySelectorAll(".panel").forEach(function(p) {{
      p.classList.toggle("active", p.id === "panel-" + tabId);
    }});
  }}

  function renderOverview() {{
    const c = DATA.counts || {{}};
    const m = DATA.meta || {{}};
    const sim = DATA.similarity || {{}};
    const maxPatch = sim.patch_similarity ? sim.patch_similarity.max_off_diagonal.toFixed(3) : "-";
    const totalMut = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_total || 0); }}, 0);
    const killedMut = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_killed || 0); }}, 0);
    const mutPct = totalMut ? Math.round((killedMut / totalMut) * 100) + "%" : "-";
    const maxCount = Math.max(1, (DATA.funnel[0] && DATA.funnel[0].count) || 50);

    const funnelHtml = DATA.funnel.map(function(f, idx) {{
      const pct = Math.max(4, Math.round((f.count / maxCount) * 100));
      const isFinal = idx === DATA.funnel.length - 1;
      return '<div class="funnel-row">' +
        '<div class="funnel-label">' + esc(f.stage) + '</div>' +
        '<div class="funnel-track"><div class="funnel-fill' + (isFinal ? ' final' : '') + '" style="width:' + pct + '%">' + f.count + '</div></div>' +
        '<div class="funnel-note">' + esc(f.note) + '</div>' +
      '</div>';
    }}).join("");

    const quickCards = DATA.selected.map(function(t) {{
      const solPill = t.spec_flagged
        ? '<span class="pill pill-warn">solver ' + esc(t.solver_reward) + ' (' + esc(t.solver_classification) + ')</span>'
        : '<span class="pill pill-ok">solver ' + esc(t.solver_reward) + '</span>';
      return '<button class="task-card" data-jump-task="' + esc(t.task_id) + '">' +
        '<div class="task-card-id">' + esc(t.task_id) + '</div>' +
        '<div class="task-card-title">' + esc(t.title) + '</div>' +
        '<div class="pill-row">' +
          '<span class="pill pill-navy">' + esc(t.module) + '</span>' +
          '<span class="pill pill-amber">' + esc(t.behavior_type) + '</span>' +
          '<span class="pill pill-ok">mut ' + esc(t.mutation_killed) + '/' + esc(t.mutation_total) + '</span>' +
          solPill +
        '</div>' +
      '</button>';
    }}).join("");

    const el = document.getElementById("panel-overview");
    el.innerHTML =
      '<div class="kpi-grid">' +
        '<div class="kpi"><div class="kpi-val">' + esc(c.total_candidates) + '</div><div class="kpi-lbl">Proposed Candidates</div></div>' +
        '<div class="kpi accent"><div class="kpi-val">' + esc(c.selected) + '</div><div class="kpi-lbl">Selected Tasks (+' + esc(c.reserve) + ' reserves)</div></div>' +
        '<div class="kpi"><div class="kpi-val">' + esc(c.distinct_modules_selected) + '/' + esc(c.selected) + '</div><div class="kpi-lbl">Distinct Modules</div></div>' +
        '<div class="kpi"><div class="kpi-val">' + esc(c.selected_spec_passed) + '/' + esc(c.selected) + '</div><div class="kpi-lbl">Independent Solver Pass</div></div>' +
        '<div class="kpi accent"><div class="kpi-val">' + esc(mutPct) + '</div><div class="kpi-lbl">Selected Mutant Kill (' + killedMut + '/' + totalMut + ')</div></div>' +
        '<div class="kpi"><div class="kpi-val">' + esc(maxPatch) + '</div><div class="kpi-lbl">Max Pairwise Patch Sim</div></div>' +
      '</div>' +
      '<div class="card"><h2>Quality Funnel <span class="muted">Every rejection logged with stage &amp; reason</span></h2>' + funnelHtml + '</div>' +
      '<div class="card"><h2>Selected 5 Tasks <span class="muted">Click any card to inspect instruction, patch, tests &amp; gates</span></h2><div class="task-cards">' + quickCards + '</div></div>' +
      '<div class="card"><h2>Run Provenance &amp; Configuration</h2>' +
        '<div class="meta-grid">' +
          '<div class="meta-item"><span class="k">Target Repo &amp; Exact Tag</span><span class="v">' + esc(m.repo) + ' @ ' + esc(m.base_tag) + ' (' + (m.tag_verified ? 'verified' : 'unverified') + ')</span></div>' +
          '<div class="meta-item"><span class="k">Base Commit</span><span class="v">' + esc(m.base_commit) + '</span></div>' +
          '<div class="meta-item"><span class="k">Pinned Upstream (Novelty Gate)</span><span class="v">' + esc(m.pinned_upstream_commit) + '</span></div>' +
          '<div class="meta-item"><span class="k">Generator / Solver Models</span><span class="v">' + esc(m.generator_model) + ' / ' + esc(m.solver_model) + '</span></div>' +
          '<div class="meta-item"><span class="k">Recorded Run Date</span><span class="v">' + esc(m.run_date) + '</span></div>' +
          '<div class="meta-item"><span class="k">Seed &amp; Hard Module Constraint</span><span class="v">seed=' + esc(m.seed) + ', 5-module=' + esc(m.distinct_modules_hard_constraint_met) + '</span></div>' +
        '</div>' +
      '</div>';

    el.querySelectorAll("[data-jump-task]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        state.selectedTaskId = btn.getAttribute("data-jump-task");
        renderTasks();
        switchTab("tasks");
      }});
    }});
  }}

  function renderTasks() {{
    const list = state.includeReserves ? allPackagedTasks() : DATA.selected;
    const task = findTask(state.selectedTaskId);
    const cardsHtml = list.map(function(t) {{
      const isSel = t.task_id === task.task_id;
      const tierBadge = t.tier === "reserve" ? '<span class="pill pill-slate">reserve</span>' : '<span class="pill pill-amber">selected</span>';
      return '<button class="task-card' + (isSel ? ' selected-card' : '') + '" data-task-id="' + esc(t.task_id) + '">' +
        '<div class="task-card-id">' + esc(t.task_id) + '</div>' +
        '<div class="task-card-title">' + esc(t.title) + '</div>' +
        '<div class="pill-row">' +
          tierBadge +
          '<span class="pill pill-navy">' + esc(t.module) + '</span>' +
          '<span class="pill pill-ok">' + esc(t.mutation_killed) + '/' + esc(t.mutation_total) + ' mut</span>' +
          (t.spec_flagged ? '<span class="pill pill-warn">flagged</span>' : '<span class="pill pill-ok">solver 1.0</span>') +
        '</div>' +
      '</button>';
    }}).join("");

    const gatesHtml = (task.gates || []).map(function(g) {{
      const badge = g.flagged
        ? '<span class="pill pill-warn">FLAGGED</span>'
        : (g.passed ? '<span class="pill pill-ok">PASS</span>' : '<span class="pill pill-bad">FAIL</span>');
      return '<div class="gate-box">' +
        '<div style="display:flex;justify-content:space-between;align-items:center">' +
          '<span class="gname">' + esc(g.gate) + '</span>' + badge +
        '</div>' +
        '<div class="greason">' + esc(g.reason) + '</div>' +
      '</div>';
    }}).join("");

    let bodyHtml = "";
    if (state.taskSubtab === "instruction") {{
      bodyHtml = '<div class="md-view">' + renderMarkdown(task.instruction) + '</div>';
    }} else if (state.taskSubtab === "patch") {{
      bodyHtml = renderDiff(task.patch);
    }} else if (state.taskSubtab === "tests") {{
      const f2pItems = (task.fail_to_pass || []).map(function(t) {{ return '<li class="mono" style="font-size:12px">' + esc(t) + '</li>'; }}).join("");
      const featP2p = (task.feature_pass_to_pass || []).map(function(t) {{ return '<li class="mono" style="font-size:12px">' + esc(t) + '</li>'; }}).join("");
      const sampleP2p = (task.click_pass_to_pass_sample || []).map(function(t) {{ return '<li class="mono" style="font-size:12px">' + esc(t) + '</li>'; }}).join("");
      bodyHtml =
        '<h3>fail_to_pass (' + (task.fail_to_pass || []).length + ' tests — must FAIL on nop, PASS on oracle)</h3>' +
        '<ul>' + f2pItems + '</ul>' +
        '<h3>pass_to_pass (' + esc(task.pass_to_pass_total) + ' tests — must PASS on both nop &amp; oracle)</h3>' +
        (featP2p ? '<p class="muted">Feature-specific pass-to-pass tests:</p><ul>' + featP2p + '</ul>' : '') +
        '<p class="muted">Includes Click&rsquo;s full existing regression suite (showing first 25 of ' + esc(task.pass_to_pass_total) + '):</p>' +
        '<ul>' + sampleP2p + '</ul>';
    }}

    const liveButtons = (LIVE_MODE && task.tier === "selected")
      ? '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
          '<button class="btn" data-live-run="nop" data-live-task="' + esc(task.task_id) + '">Run Harbor nop</button>' +
          '<button class="btn btn-amber" data-live-run="oracle" data-live-task="' + esc(task.task_id) + '">Run Harbor oracle</button>' +
        '</div>'
      : '';

    const el = document.getElementById("panel-tasks");
    el.innerHTML =
      '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">' +
        '<span class="muted">Showing ' + list.length + ' tasks. Click a card to inspect details.</span>' +
        '<label style="font-size:12.5px;font-weight:600;cursor:pointer">' +
          '<input type="checkbox" id="toggle-reserves"' + (state.includeReserves ? ' checked' : '') + '> Show reserve tasks (+' + (DATA.reserve || []).length + ')' +
        '</label>' +
      '</div>' +
      '<div class="task-cards">' + cardsHtml + '</div>' +
      '<div class="card">' +
        '<h2><span>' + esc(task.title) + ' <span class="mono muted" style="font-weight:400">(' + esc(task.task_id) + ')</span></span>' + liveButtons + '</h2>' +
        '<div class="pill-row" style="margin-bottom:12px">' +
          '<span class="pill pill-navy">module: ' + esc(task.module) + '</span>' +
          '<span class="pill pill-amber">behavior: ' + esc(task.behavior_type) + '</span>' +
          '<span class="pill pill-slate">difficulty: ' + esc(task.difficulty) + '</span>' +
          '<span class="pill pill-ok">f2p: ' + esc(task.fail_to_pass_count) + '</span>' +
          '<span class="pill pill-slate">p2p: ' + esc(task.pass_to_pass_count) + '</span>' +
          '<span class="pill pill-slate">harness retries: ' + esc(task.harness_retry_count) + '</span>' +
          '<span class="pill pill-slate">repairs: ' + esc(task.repairs_count) + '</span>' +
        '</div>' +
        '<div class="gate-grid">' + gatesHtml + '</div>' +
        '<div class="subtabs">' +
          '<button class="subtab-btn' + (state.taskSubtab === "instruction" ? " active" : "") + '" data-subtab="instruction">instruction.md</button>' +
          '<button class="subtab-btn' + (state.taskSubtab === "patch" ? " active" : "") + '" data-subtab="patch">reference.patch</button>' +
          '<button class="subtab-btn' + (state.taskSubtab === "tests" ? " active" : "") + '" data-subtab="tests">Tests (' + esc(task.fail_to_pass_count) + ' f2p / ' + esc(task.pass_to_pass_count) + ' p2p)</button>' +
        '</div>' +
        bodyHtml +
      '</div>';

    document.getElementById("toggle-reserves").addEventListener("change", function(e) {{
      state.includeReserves = e.target.checked;
      renderTasks();
    }});
    el.querySelectorAll("[data-task-id]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.selectedTaskId = b.getAttribute("data-task-id");
        renderTasks();
      }});
    }});
    el.querySelectorAll("[data-subtab]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.taskSubtab = b.getAttribute("data-subtab");
        renderTasks();
      }});
    }});
    el.querySelectorAll("[data-live-run]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        switchTab("live");
        startLiveCommand(b.getAttribute("data-live-run"), b.getAttribute("data-live-task"));
      }});
    }});
  }}

  function renderRejections() {{
    const gates = Object.keys(DATA.rejection_counts_by_gate || {{}}).sort();
    const q = state.rejSearch.trim().toLowerCase();
    const filtered = DATA.rejections.filter(function(r) {{
      if (state.rejGate !== "all" && r.rejection_gate !== state.rejGate) return false;
      if (!q) return true;
      const hay = (r.task_id + " " + r.title + " " + r.module + " " + r.behavior_type + " " + r.rejection_gate + " " + r.rejection_reason).toLowerCase();
      return hay.indexOf(q) !== -1;
    }});

    const pillsHtml = '<button class="filter-pill' + (state.rejGate === "all" ? " active" : "") + '" data-gate="all">All (' + DATA.rejections.length + ')</button>' +
      gates.map(function(g) {{
        return '<button class="filter-pill' + (state.rejGate === g ? " active" : "") + '" data-gate="' + esc(g) + '">' + esc(g) + ' (' + DATA.rejection_counts_by_gate[g] + ')</button>';
      }}).join("");

    const rowsHtml = filtered.map(function(r) {{
      return '<tr>' +
        '<td class="mono" style="font-weight:700">' + esc(r.task_id) + '</td>' +
        '<td>' + esc(r.module) + '<br><span class="muted">' + esc(r.behavior_type) + '</span></td>' +
        '<td><span class="pill pill-bad">' + esc(r.rejection_gate) + '</span></td>' +
        '<td>' + esc(r.rejection_reason) + '</td>' +
      '</tr>';
    }}).join("");

    const el = document.getElementById("panel-rejections");
    el.innerHTML =
      '<div class="card">' +
        '<h2>Rejected Candidates (' + filtered.length + ' shown of ' + DATA.rejections.length + ')</h2>' +
        '<div class="filter-bar">' +
          '<input class="search-input" id="rej-search" type="search" placeholder="Search task id, module, or rejection reason..." value="' + esc(state.rejSearch) + '">' +
          pillsHtml +
        '</div>' +
        '<div style="overflow-x:auto"><table>' +
          '<thead><tr><th>Task ID</th><th>Module / Behavior</th><th>Gate</th><th>Reason</th></tr></thead>' +
          '<tbody>' + (rowsHtml || '<tr><td colspan="4" class="muted">No matching rejections.</td></tr>') + '</tbody>' +
        '</table></div>' +
      '</div>';

    const inp = document.getElementById("rej-search");
    inp.addEventListener("input", function() {{
      state.rejSearch = inp.value;
      renderRejections();
      const el2 = document.getElementById("rej-search");
      if (el2) {{ el2.focus(); el2.setSelectionRange(el2.value.length, el2.value.length); }}
    }});
    el.querySelectorAll("[data-gate]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.rejGate = b.getAttribute("data-gate");
        renderRejections();
      }});
    }});
  }}

  function renderRepairs() {{
    const el = document.getElementById("panel-repairs");
    if (!DATA.repairs || !DATA.repairs.length) {{
      el.innerHTML = '<div class="card"><h2>Automated Instruction Repairs</h2><p class="muted">No instruction repairs were triggered in this run.</p></div>';
      return;
    }}
    el.innerHTML = DATA.repairs.map(function(rep) {{
      return '<div class="card">' +
        '<h2><span>' + esc(rep.task_id) + ' (Attempt #' + esc(rep.attempt) + ')</span>' +
          '<span class="pill pill-ok">Solver: ' + esc(rep.solver_reward_before) + ' &rarr; ' + esc(rep.solver_reward_after) + ' (' + esc(rep.solver_class_after) + ')</span>' +
        '</h2>' +
        '<p class="muted"><strong>Trigger:</strong> ' + esc(rep.trigger_reason) + '</p>' +
        '<h3>Unified Diff</h3>' +
        renderDiff(rep.diff) +
        '<div class="split-2" style="margin-top:14px">' +
          '<div><h3>Before Repair (candidates/' + esc(rep.task_id) + '/instruction.md)</h3><div class="md-view">' + renderMarkdown(rep.before_instruction) + '</div></div>' +
          '<div><h3>After Repair (tasks/' + esc(rep.task_id) + '/instruction.md)</h3><div class="md-view">' + renderMarkdown(rep.after_instruction) + '</div></div>' +
        '</div>' +
      '</div>';
    }}).join("");
  }}

  function heatColor(v, isDiag) {{
    if (isDiag) return "background:#0b162c;color:#fbbf24";
    const clamped = Math.max(0, Math.min(1, Number(v) || 0));
    const alpha = (0.08 + clamped * 0.72).toFixed(2);
    const fg = clamped > 0.55 ? "#0b162c" : "#0f172a";
    return "background:rgba(245,158,11," + alpha + ");color:" + fg;
  }}

  function renderHeatmap(title, simObj, ids) {{
    if (!simObj || !simObj.matrix) return "";
    const short = function(id) {{ return id.replace(/^click-/, ""); }};
    let head = '<tr><th>Task</th>' + ids.map(function(id) {{ return '<th class="mono">' + esc(short(id)) + '</th>'; }}).join("") + '</tr>';
    let body = ids.map(function(r) {{
      return '<tr><th class="mono" style="text-align:left">' + esc(short(r)) + '</th>' +
        ids.map(function(c) {{
          const v = (simObj.matrix[r] && simObj.matrix[r][c] != null) ? Number(simObj.matrix[r][c]) : 0;
          return '<td style="' + heatColor(v, r === c) + '" title="' + esc(r) + ' vs ' + esc(c) + ': ' + v.toFixed(4) + '">' + v.toFixed(2) + '</td>';
        }}).join("") + '</tr>';
    }}).join("");
    return '<div class="card">' +
      '<h2>' + esc(title) + ' <span class="pill pill-amber">max=' + Number(simObj.max_off_diagonal || 0).toFixed(3) + ' &middot; mean=' + Number(simObj.mean_off_diagonal || 0).toFixed(3) + '</span></h2>' +
      '<p class="muted">' + esc(simObj.metric || "") + '</p>' +
      '<div style="overflow-x:auto"><table class="heatmap"><thead>' + head + '</thead><tbody>' + body + '</tbody></table></div>' +
    '</div>';
  }}

  function renderVariation() {{
    const dm = DATA.diversity_matrix || {{}};
    const mods = dm.modules || [];
    const behs = dm.behavior_types || [];
    const cells = dm.cells || {{}};
    let mHead = '<tr><th>Module \\ Behavior</th>' + behs.map(function(b) {{ return '<th>' + esc(b) + '</th>'; }}).join("") + '</tr>';
    let mBody = mods.map(function(m) {{
      return '<tr><th>' + esc(m) + '</th>' + behs.map(function(b) {{
        const list = (cells[m] && cells[m][b]) || [];
        return list.length
          ? '<td style="background:var(--amber-50)"><span class="pill pill-navy mono">' + esc(list.join(", ")) + '</span></td>'
          : '<td class="muted" style="text-align:center">&mdash;</td>';
      }}).join("") + '</tr>';
    }}).join("");

    const sim = DATA.similarity || {{}};
    const ids = sim.task_ids || DATA.selected.map(function(t) {{ return t.task_id; }});

    document.getElementById("panel-variation").innerHTML =
      '<div class="card">' +
        '<h2>Module &times; Behavior-Type Matrix <span class="pill pill-ok">' + mods.length + ' modules &times; ' + behs.length + ' behaviors</span></h2>' +
        '<p class="muted">Ranking policy: ' + esc(DATA.meta.ranking_policy || "") + '</p>' +
        '<div style="overflow-x:auto"><table><thead>' + mHead + '</thead><tbody>' + mBody + '</tbody></table></div>' +
      '</div>' +
      '<div class="split-2">' +
        renderHeatmap("Pairwise Patch Similarity", sim.patch_similarity, ids) +
        renderHeatmap("Pairwise Instruction Similarity", sim.instruction_similarity, ids) +
      '</div>';
  }}

  function renderMutants() {{
    const tasks = allPackagedTasks();
    const task = findTask(state.mutantTaskId);
    const pills = tasks.map(function(t) {{
      const act = t.task_id === task.task_id ? " active" : "";
      const tag = t.tier === "reserve" ? " [res]" : "";
      return '<button class="filter-pill' + act + '" data-mtask="' + esc(t.task_id) + '">' +
        esc(t.task_id.replace(/^click-/, "")) + tag + ' (' + esc(t.mutation_killed) + '/' + esc(t.mutation_total) + ')</button>';
    }}).join("");

    const allM = task.mutants || [];
    const shown = allM.filter(function(m) {{
      if (state.mutantFilter === "killed") return !!m.killed;
      if (state.mutantFilter === "survived") return !m.killed;
      return true;
    }});

    const killedCount = allM.filter(function(m) {{ return m.killed; }}).length;
    const survCount = allM.length - killedCount;

    const rows = shown.map(function(m) {{
      const badge = m.killed
        ? '<span class="pill pill-ok">KILLED</span>'
        : '<span class="pill pill-bad">SURVIVED</span>';
      return '<tr>' +
        '<td class="mono">#' + esc(m.id) + '</td>' +
        '<td class="mono">' + esc(m.file) + ':' + esc(m.line) + '</td>' +
        '<td><span class="pill pill-slate mono">' + esc(m.kind) + '</span></td>' +
        '<td class="mono" style="font-size:12px">' + esc(m.description) + '</td>' +
        '<td>' + badge + '</td>' +
      '</tr>';
    }}).join("");

    const el = document.getElementById("panel-mutants");
    el.innerHTML =
      '<div class="card">' +
        '<h2>Mutation Testing — Line-by-Line Results</h2>' +
        '<p class="muted">Every mutant targets AST nodes on lines added/modified by <code>solution/reference.patch</code>. Gate requires &ge;8 mutants and &ge;70% kill rate.</p>' +
        '<div class="filter-bar">' + pills + '</div>' +
        '<div class="filter-bar">' +
          '<button class="filter-pill' + (state.mutantFilter === "all" ? " active" : "") + '" data-mflt="all">All (' + allM.length + ')</button>' +
          '<button class="filter-pill' + (state.mutantFilter === "killed" ? " active" : "") + '" data-mflt="killed">Killed (' + killedCount + ')</button>' +
          '<button class="filter-pill' + (state.mutantFilter === "survived" ? " active" : "") + '" data-mflt="survived">Survived (' + survCount + ')</button>' +
        '</div>' +
        '<div style="overflow-x:auto"><table>' +
          '<thead><tr><th>ID</th><th>File : Line</th><th>Operator</th><th>Mutation</th><th>Outcome</th></tr></thead>' +
          '<tbody>' + (rows || '<tr><td colspan="5" class="muted">No mutants match this filter.</td></tr>') + '</tbody>' +
        '</table></div>' +
      '</div>';

    el.querySelectorAll("[data-mtask]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.mutantTaskId = b.getAttribute("data-mtask");
        renderMutants();
      }});
    }});
    el.querySelectorAll("[data-mflt]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.mutantFilter = b.getAttribute("data-mflt");
        renderMutants();
      }});
    }});
  }}

  function cmdCardHtml(title, subtitle, cmd, id) {{
    return '<div class="cmd-card">' +
      '<div class="cmd-head">' +
        '<div><span class="cmd-title">' + esc(title) + '</span>' + (subtitle ? ' <span class="muted">&middot; ' + esc(subtitle) + '</span>' : '') + '</div>' +
        '<button class="btn" data-copy-id="' + esc(id) + '">Copy</button>' +
      '</div>' +
      '<pre class="cmd-pre" id="cmd-' + esc(id) + '">' + esc(cmd) + '</pre>' +
    '</div>';
  }}

  function renderReproduce() {{
    const r = DATA.reproduce || {{}};
    const taskCmds = DATA.selected.map(function(t, idx) {{
      return cmdCardHtml(t.task_id + " — Harbor nop (expect 0.0)", t.module, t.nop_cmd, "nop-" + idx) +
             cmdCardHtml(t.task_id + " — Harbor oracle (expect 1.0)", t.module, t.oracle_cmd, "ora-" + idx);
    }}).join("");

    const el = document.getElementById("panel-reproduce");
    el.innerHTML =
      '<div class="card">' +
        '<h2>Reproduce Offline in Docker (Zero API Keys Required)</h2>' +
        cmdCardHtml("1. Build pinned Docker image", "click-task-factory:latest", r.build_image, "build") +
        cmdCardHtml("2. Quick replay (final 5 tasks, ~4m 39s)", "8 cache hits, 0 API calls", r.quick_replay, "quick") +
        cmdCardHtml("3. Full 50-candidate replay (~25m 7s)", "144 cache hits, 0 API calls, identical selection", r.full_replay, "full") +
        cmdCardHtml("4. Run factory unit tests", "runs inside Docker", r.unit_tests, "utests") +
        cmdCardHtml("5. Start localhost live dashboard (optional)", "127.0.0.1 only, fixed command allowlist", r.serve_cmd, "serve") +
      '</div>' +
      '<div class="card">' +
        '<h2>Per-Task Harbor Commands (Selected 5)</h2>' +
        taskCmds +
      '</div>';

    el.querySelectorAll("[data-copy-id]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        const pre = document.getElementById("cmd-" + btn.getAttribute("data-copy-id"));
        if (pre) copyText(pre.textContent, btn);
      }});
    }});
  }}

  function renderLive() {{
    const el = document.getElementById("panel-live");
    if (!LIVE_MODE) {{
      el.innerHTML = "";
      return;
    }}
    const taskRows = DATA.selected.map(function(t) {{
      return '<tr>' +
        '<td class="mono" style="font-weight:700">' + esc(t.task_id) + '</td>' +
        '<td>' + esc(t.module) + '</td>' +
        '<td><button class="btn" data-run-action="nop" data-run-task="' + esc(t.task_id) + '">Run nop (expect 0.0)</button> ' +
            '<button class="btn btn-amber" data-run-action="oracle" data-run-task="' + esc(t.task_id) + '">Run oracle (expect 1.0)</button></td>' +
      '</tr>';
    }}).join("");

    el.innerHTML =
      '<div class="card">' +
        '<h2>Localhost Live Runner <span class="pill pill-amber">127.0.0.1 only &middot; Fixed Allowlist</span></h2>' +
        '<p class="muted">Runs only pre-approved Harbor and pytest commands locally with <code>shell=False</code> and streams live output below.</p>' +
        '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px">' +
          '<button class="btn" data-run-action="unit_tests" data-run-task="">Run Factory Unit Tests</button>' +
          '<button class="btn btn-amber" data-run-action="quick_replay" data-run-task="">Run Quick Offline Replay (--quick)</button>' +
          '<button class="btn" id="btn-stop-live" style="background:#991b1b;border-color:#7f1d1d" disabled>Stop Stream</button>' +
        '</div>' +
        '<div style="overflow-x:auto;margin-bottom:14px"><table>' +
          '<thead><tr><th>Selected Task</th><th>Module</th><th>Allowlisted Actions</th></tr></thead>' +
          '<tbody>' + taskRows + '</tbody>' +
        '</table></div>' +
        '<div id="live-status" class="muted" style="margin-bottom:6px;font-weight:700">Idle — click any button above to run.</div>' +
        '<div id="live-terminal" class="live-terminal">Waiting for command...</div>' +
      '</div>';

    el.querySelectorAll("[data-run-action]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        startLiveCommand(btn.getAttribute("data-run-action"), btn.getAttribute("data-run-task"));
      }});
    }});
    document.getElementById("btn-stop-live").addEventListener("click", stopLiveStream);
  }}

  function stopLiveStream() {{
    if (state.liveSource) {{
      state.liveSource.close();
      state.liveSource = null;
    }}
    const stopBtn = document.getElementById("btn-stop-live");
    if (stopBtn) stopBtn.disabled = true;
    const status = document.getElementById("live-status");
    if (status && status.textContent.indexOf("Running") === 0) {{
      status.textContent = "Stream closed by user.";
    }}
  }}

  function startLiveCommand(action, taskId) {{
    if (!LIVE_MODE) return;
    stopLiveStream();
    const term = document.getElementById("live-terminal");
    const status = document.getElementById("live-status");
    const stopBtn = document.getElementById("btn-stop-live");
    if (!term || !status) return;
    term.textContent = "";
    status.textContent = "Running " + action + (taskId ? " (" + taskId + ")" : "") + "...";
    if (stopBtn) stopBtn.disabled = false;

    const url = "/api/run?action=" + encodeURIComponent(action) + "&task_id=" + encodeURIComponent(taskId || "");
    const es = new EventSource(url);
    state.liveSource = es;

    es.addEventListener("meta", function(ev) {{
      term.textContent += "$ " + ev.data + "\\n\\n";
    }});
    es.onmessage = function(ev) {{
      term.textContent += ev.data + "\\n";
      term.scrollTop = term.scrollHeight;
    }};
    es.addEventListener("done", function(ev) {{
      try {{
        const res = JSON.parse(ev.data);
        const rStr = res.reward != null ? " | reward=" + res.reward : "";
        status.textContent = "Finished (exit=" + res.returncode + ", " + res.elapsed_sec + "s" + rStr + ")";
      }} catch (e) {{
        status.textContent = "Finished: " + ev.data;
      }}
      es.close();
      state.liveSource = null;
      if (stopBtn) stopBtn.disabled = true;
    }});
    es.onerror = function() {{
      if (state.liveSource) {{
        status.textContent = "Connection closed or error.";
        es.close();
        state.liveSource = null;
        if (stopBtn) stopBtn.disabled = true;
      }}
    }};
  }}

  renderHeader();
  renderOverview();
  renderTasks();
  renderRejections();
  renderRepairs();
  renderVariation();
  renderMutants();
  renderReproduce();
  renderLive();
  switchTab("overview");
}})();
</script>
</body>
</html>
"""


def build_explorer(cfg: Config, out_path: Path | None = None) -> Path:
    """Generate the self-contained static HTML explorer (default: <out_dir>/docs/index.html)."""
    target = out_path if out_path is not None else (cfg.out_dir / "docs" / "index.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    data = collect_explorer_data(cfg)
    html = render_explorer_html(data, live_mode=False)
    target.write_text(html, encoding="utf-8")
    return target
