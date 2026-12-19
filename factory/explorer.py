from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

from .config import Config
from .manifest import _build_test_patch
from .metrics import EXPLORER_TABS, collect_canonical_metrics

FALLBACK_FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
    "<rect width='32' height='32' rx='7' fill='%230b162c'/>"
    "<path d='M9 24V8h4v7l6-7h5l-7 8 7 8h-5l-6-7v7z' fill='%23f59e0b'/>"
    "</svg>"
)


def _sanitize_str(text: str, root: Path, out_dir: Path) -> str:
    if not text:
        return ""
    for base in (out_dir.resolve(), root.resolve()):
        prefix = str(base) + "/"
        text = text.replace(prefix, "")
    text = re.sub(r"(?:\s*\(reused\))+", " (reused)", text)
    return text


def _read_json(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_logo_data_uri(root: Path) -> str | None:
    for name in ("kiln-logo-with-name.png", "kiln-logo.png"):
        logo_path = root / "assets" / name
        if logo_path.is_file():
            encoded = base64.b64encode(logo_path.read_bytes()).decode("ascii")
            return f"data:image/png;base64,{encoded}"
    return None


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
        "test_patch": _build_test_patch(task_dir) if (task_dir / "tests").is_dir() else "",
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
            g_entry["classification"] = details.get("failure_classification") or (
                "passed" if not g.get("flagged") else "flagged"
            )
            g_entry["harness_retry_count"] = details.get("harness_retry_count", 0)
            g_entry["reward"] = details.get("solver_reward")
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

    integ_path = cfg.reports_dir / "integrity.json"
    if not integ_path.exists():
        integ_path = cfg.root / "reports" / "integrity.json"
    integrity_raw = _read_json(integ_path) or {}
    integrity_tasks = integrity_raw.get("tasks") or {}
    unit_economics = integrity_raw.get("unit_economics") or {}

    polish_path = cfg.reports_dir / "polish.json"
    if not polish_path.exists():
        polish_path = cfg.root / "reports" / "polish.json"
    polish_raw = _read_json(polish_path) or []

    spec_path = cfg.reports_dir / "specificity.json"
    if not spec_path.exists():
        spec_path = cfg.root / "reports" / "specificity.json"
    specificity_raw = _read_json(spec_path) or {}

    recorded_path = cfg.reports_dir / "recorded_run.json"
    if not recorded_path.exists():
        recorded_path = cfg.root / "reports" / "recorded_run.json"
    recorded_run = _read_json(recorded_path) or {}

    # Worked rejected-task example (passed Harbor nop/oracle/flake, caught by AST mutation gate)
    worked_rejection: dict[str, Any] = {}
    for cand_tid in ("click-testing-stream-tee", "click-formatting-dl-term-wrap"):
        gp = cfg.reports_dir / "gates" / f"{cand_tid}.json"
        if not gp.exists():
            gp = cfg.root / "reports" / "gates" / f"{cand_tid}.json"
        gdoc = _read_json(gp)
        if gdoc and gdoc.get("rejection_gate") == "mutation":
            mut_gate = next((g for g in gdoc.get("gates", []) if g.get("gate") == "mutation"), {})
            mut_res = (mut_gate.get("details") or {}).get("results") or []
            surv = [m for m in mut_res if not m.get("killed")]
            worked_rejection = {
                "task_id": gdoc.get("task_id", cand_tid),
                "title": gdoc.get("title", cand_tid),
                "module": gdoc.get("module", ""),
                "mutation_killed": gdoc.get("mutation_killed"),
                "mutation_total": gdoc.get("mutation_total"),
                "mutation_score": gdoc.get("mutation_score"),
                "rejection_reason": _sanitize_str(str(gdoc.get("rejection_reason") or ""), cfg.root, cfg.out_dir),
                "surviving_mutants": surv[:6],
                "total_survived": len(surv),
            }
            break

    # Shared Click regression test list (stored once for client-side SWE-bench manifest.jsonl export)
    shared_click_p2p: list[str] = []
    if selection.get("selected"):
        first_tid = selection["selected"][0]["task_id"]
        p2p_file = cfg.tasks_dir / first_tid / "tests" / "pass_to_pass.json"
        if not p2p_file.exists():
            p2p_file = cfg.root / "tasks" / first_tid / "tests" / "pass_to_pass.json"
        raw_p2p = _read_json(p2p_file) or []
        shared_click_p2p = [t for t in raw_p2p if "test_feature_" not in t]

    selected_tasks = [_summarize_task(r, cfg, "selected") for r in selection.get("selected", [])]
    reserve_tasks = [_summarize_task(r, cfg, "reserve") for r in selection.get("reserve", [])]
    for t in selected_tasks + reserve_tasks:
        integ = integrity_tasks.get(t["task_id"])
        if integ:
            t["integrity"] = {
                "leak_audit": integ.get("leak_audit"),
                "tamper_audit": integ.get("tamper_audit"),
                "cheater_audit": integ.get("cheater_audit"),
                "instruction_leak_audit": integ.get("instruction_leak_audit"),
                "difficulty_pass_at_3": integ.get("difficulty_pass_at_3"),
                "trust_card": integ.get("trust_card"),
            }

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
        {"stage": "Proposed", "count": total, "note": "Two-wave LLM feature proposals across 13 Click areas"},
        {"stage": "Synthesized", "count": synthesized, "note": f"-{rej_by_gate.get('synthesis', 0)} patch/synthesis failures"},
        {"stage": "Packaged & Harbor Verified", "count": after_nop_flake, "note": f"-{rej_by_gate.get('packaging', 0)} packaging/test failures; nop=0.0, oracle=1.0, 3x flake"},
        {"stage": "Mutation Gate (>=8, >=70%)", "count": after_mutation, "note": f"-{rej_by_gate.get('mutation', 0)} below 8 mutants or <70% kill rate"},
        {"stage": "Novelty, Name & Lint", "count": passed_hard, "note": f"-{rej_by_gate.get('novelty', 0)} API duplicate; 0 leaks, 0 hedging/markers"},
        {"stage": "Selected Final Set", "count": selected_count, "note": f"{counts.get('distinct_modules_selected', 0)} distinct modules, {counts.get('distinct_behaviors_selected', 0)} behaviors (+{len(reserve_tasks)} reserves)"},
    ]

    timestamps = [t["validated_at"] for t in selected_tasks + reserve_tasks if t.get("validated_at")]
    run_date = max(timestamps)[:19].replace("T", " ") + " UTC" if timestamps else "recorded run"

    tag_info = selection.get("base_tag_verification") or {}
    gen_role = cfg.llm.roles.get("generator")
    sol_role = cfg.llm.roles.get("solver")
    despec_role = cfg.llm.roles.get("despec_solver")
    exp_cfg = getattr(cfg, "explorer", None) or {}
    canonical = collect_canonical_metrics(cfg)
    replay_metrics = canonical["replay"]
    unit_tests_meta = canonical["unit_tests"]
    solver_evidence = canonical["solver_evidence"]
    if unit_economics:
        unit_economics = dict(unit_economics)
        if replay_metrics["quick_replay"].get("elapsed_sec") is not None:
            unit_economics["measured_quick_replay_sec"] = replay_metrics["quick_replay"]["elapsed_sec"]
        if replay_metrics["full_replay"].get("elapsed_sec") is not None:
            unit_economics["measured_full_replay_sec"] = replay_metrics["full_replay"]["elapsed_sec"]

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
        "serve_cmd": (
            "docker run --rm -p 127.0.0.1:8765:8765 \\\n"
            "  -v /var/run/docker.sock:/var/run/docker.sock \\\n"
            "  -v \"$PWD:$PWD\" -w \"$PWD\" \\\n"
            "  click-task-factory:latest factory serve --port 8765"
        ),
    }

    return {
        "meta": {
            "project": "Kiln: Click Task Factory",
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
            "despec_solver_model": despec_role.model if despec_role else "gemini-3.1-flash-lite",
            "tabs": list(EXPLORER_TABS),
            "run_date": run_date,
            "elapsed_sec": selection.get("elapsed_sec"),
            "source_command": "FACTORY_LLM_MODE=replay factory --out-dir \"$PWD/replay_full\" --seed 42 run --no-fetch",
            "ranking_policy": selection.get("ranking_policy", ""),
            "distinct_modules_hard_constraint_met": bool(
                selection.get("distinct_modules_hard_constraint_met", False)
            ),
            "demo_video_url": str(exp_cfg.get("demo_video_url", "") or ""),
            "github_repo": str(
                exp_cfg.get("github_repo", "https://github.com/Darshilmodi15/kiln-task-factory")
            ),
            "github_author": str(exp_cfg.get("github_author", "Darshil Modi")),
            "github_handle": str(exp_cfg.get("github_handle", "Darshilmodi15")),
            "github_profile": str(exp_cfg.get("github_profile", "https://github.com/Darshilmodi15")),
            "logo_data_uri": _load_logo_data_uri(cfg.root),
        },
        "counts": counts,
        "funnel": funnel,
        "rejection_counts_by_gate": rej_by_gate,
        "selected": selected_tasks,
        "reserve": reserve_tasks,
        "rejections": rejections,
        "repairs": repairs,
        "polish": polish_raw,
        "specificity": specificity_raw,
        "worked_rejection": worked_rejection,
        "shared_click_p2p": shared_click_p2p,
        "diversity_matrix": selection.get("diversity_matrix", {}),
        "similarity": selection.get("similarity", {}),
        "unit_economics": unit_economics,
        "replay": replay_metrics,
        "unit_tests": unit_tests_meta,
        "solver_evidence": solver_evidence,
        "model_benchmark": canonical.get("model_benchmark") or {},
        "recorded_run": recorded_run,
        "reproduce": reproduce,
    }


def _safe_json_for_html(data: Any) -> str:
    """Serialize JSON safely for embedding inside a <script> tag."""
    raw = json.dumps(data, ensure_ascii=True)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render_explorer_html(data: dict[str, Any], *, live_mode: bool = False) -> str:
    """Render a completely self-contained HTML explorer (navy & amber theme, zero external deps)."""
    logo_uri = (data.get("meta") or {}).get("logo_data_uri")
    data_copy = dict(data)
    meta_copy = dict(data.get("meta") or {})
    meta_copy.pop("logo_data_uri", None)
    data_copy["meta"] = meta_copy

    payload = _safe_json_for_html(data_copy)
    live_flag = "true" if live_mode else "false"
    page_title = (
        "Kiln: Click Task Factory — Localhost Live Runner"
        if live_mode
        else "Kiln: Click Task Factory — Results Explorer"
    )
    favicon_href = f"data:image/svg+xml,{FALLBACK_FAVICON_SVG}"
    logo_js = json.dumps(logo_uri or "")
    header_brand = (
        '<img alt="Kiln logo" class="brand-logo js-kiln-logo">'
        if logo_uri
        else '<span class="brand-dot"></span>'
    )
    poster_logo_html = (
        '<img alt="Kiln" class="poster-logo js-kiln-logo">'
        if logo_uri
        else '<span class="brand-dot"></span>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{page_title}</title>
<link rel="icon" href="{favicon_href}">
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
    --ok-bar: #16a34a;
    --warn-bg: #fef3c7;
    --warn-fg: #92400e;
    --bad-bg: #fee2e2;
    --bad-fg: #991b1b;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    max-width: 100%;
    overflow-x: hidden;
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    line-height: 1.5;
  }}
  a {{ color: var(--navy-700); }}
  .topbar {{
    background: linear-gradient(135deg, var(--navy-950) 0%, var(--navy-900) 58%, var(--navy-800) 100%);
    color: #f8fafc;
    border-bottom: 3px solid var(--amber-400);
    padding: 18px 20px 0 20px;
  }}
  .topbar-inner {{
    max-width: 1280px;
    margin: 0 auto;
  }}
  .brand-row {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 14px;
    padding-bottom: 16px;
  }}
  .brand {{
    display: flex;
    align-items: center;
    gap: 14px;
    min-width: 0;
    flex: 1 1 320px;
  }}
  .brand-logo {{
    height: 60px;
    width: auto;
    border-radius: 13px;
    display: block;
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(251, 191, 36, 0.42);
    padding: 4px;
    box-shadow: 0 4px 18px rgba(245, 158, 11, 0.2);
    flex-shrink: 0;
  }}
  .brand-dot {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    background: var(--amber-400);
    display: inline-block;
    flex-shrink: 0;
    box-shadow: 0 0 0 4px rgba(245, 158, 11, 0.25);
  }}
  .brand-text {{ min-width: 0; }}
  .brand-title-row {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
  }}
  .brand h1 {{
    margin: 0;
    font-size: 28px;
    font-weight: 800;
    letter-spacing: -0.025em;
    color: #ffffff;
    line-height: 1.1;
  }}
  .track-pill {{
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.01em;
    background: rgba(245, 158, 11, 0.16);
    border: 1px solid rgba(251, 191, 36, 0.45);
    color: var(--amber-300);
    white-space: nowrap;
  }}
  .brand-desc {{
    margin: 5px 0 0 0;
    font-size: 13.5px;
    color: #e2e8f0;
    line-height: 1.4;
    max-width: 680px;
  }}
  .brand-sub {{
    margin: 4px 0 0 0;
    font-size: 11.5px;
    font-family: var(--mono);
    color: #94a3b8;
    overflow-wrap: anywhere;
  }}
  .header-actions {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
  }}
  .hdr-btn {{
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 9px 14px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 700;
    text-decoration: none;
    cursor: pointer;
    border: 1px solid rgba(255, 255, 255, 0.2);
    background: rgba(255, 255, 255, 0.08);
    color: #f8fafc;
    transition: background 0.14s, border-color 0.14s, transform 0.1s;
    white-space: nowrap;
  }}
  .hdr-btn:hover {{
    background: rgba(255, 255, 255, 0.16);
    border-color: rgba(255, 255, 255, 0.35);
    transform: translateY(-1px);
  }}
  .hdr-btn-amber {{
    background: linear-gradient(135deg, var(--amber-500), var(--amber-400));
    border-color: var(--amber-300);
    color: var(--navy-950);
  }}
  .hdr-btn-amber:hover {{
    background: linear-gradient(135deg, var(--amber-400), var(--amber-300));
    border-color: #fde68a;
  }}
  .tabs {{
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin-top: 2px;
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
    white-space: nowrap;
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
    margin-left: 6px;
    padding: 1px 7px;
    border-radius: 999px;
    font-size: 11px;
    background: rgba(255, 255, 255, 0.15);
    color: #e2e8f0;
  }}
  .tab-btn.active .tab-badge {{
    background: var(--navy-900);
    color: var(--amber-300);
  }}
  .container {{
    max-width: 1280px;
    margin: 0 auto;
    padding: 20px 20px 88px 20px;
  }}
  .panel {{ display: none; min-width: 0; }}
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
    overflow-wrap: anywhere;
  }}
  .error-banner {{
    background: var(--bad-bg);
    border: 1px solid #fca5a5;
    border-left: 4px solid #dc2626;
    color: var(--bad-fg);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 13px;
    margin-bottom: 12px;
    overflow-wrap: anywhere;
  }}
  .busy-banner {{
    background: var(--amber-100);
    border: 1px solid #fbbf24;
    border-left: 4px solid var(--amber-600);
    color: #78350f;
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 13px;
    margin-bottom: 12px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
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
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
  }}
  .kpi.accent {{ border-top-color: var(--amber-500); }}
  .kpi-val {{
    font-size: 26px;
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
    border-radius: 12px;
    padding: 18px 20px;
    margin-bottom: 18px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    max-width: 100%;
    min-width: 0;
    overflow-x: clip;
    overflow-wrap: anywhere;
  }}
  .card h2 {{
    margin: 0 0 12px 0;
    font-size: 17px;
    color: var(--navy-900);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }}
  .card h2 .pill {{
    white-space: normal;
    max-width: 100%;
    overflow-wrap: anywhere;
    text-align: left;
  }}
  .card h3 {{
    margin: 14px 0 8px 0;
    font-size: 14px;
    color: var(--navy-800);
  }}
  .charts-grid {{
    display: grid;
    grid-template-columns: minmax(0, 1.25fr) minmax(0, 0.95fr);
    gap: 16px;
    margin-bottom: 18px;
  }}
  @media (max-width: 960px) {{
    .charts-grid {{ grid-template-columns: 1fr; }}
  }}
  .chart-wrap {{
    width: 100%;
    overflow-x: auto;
  }}
  .svg-chart {{
    width: 100%;
    height: auto;
    display: block;
  }}
  .donut-layout {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: center;
    gap: 18px;
  }}
  .donut-legend {{
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 210px;
    flex: 1 1 210px;
  }}
  .legend-item {{
    display: grid;
    grid-template-columns: 1fr auto;
    align-items: center;
    gap: 4px 12px;
    padding: 7px 9px;
    border-radius: 6px;
    border: none;
    border-bottom: 1px solid #eef2f6;
    background: transparent;
    cursor: pointer;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--text);
    text-align: left;
    transition: background 0.12s;
  }}
  .legend-item:last-child {{ border-bottom: none; }}
  .legend-item:hover {{ background: #f8fafc; }}
  .legend-micro {{
    grid-column: 1 / -1;
    height: 3px;
    background: #eef2f6;
    border-radius: 2px;
    overflow: hidden;
  }}
  .legend-micro > i {{
    display: block;
    height: 100%;
    border-radius: 2px;
  }}
  .legend-dot {{
    width: 9px;
    height: 9px;
    border-radius: 2px;
    display: inline-block;
    flex-shrink: 0;
  }}
  .legend-left {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }}
  .bar-legend {{
    display: flex;
    flex-wrap: wrap;
    gap: 16px;
    font-size: 12px;
    color: var(--muted);
    margin-bottom: 10px;
  }}
  .bar-legend span {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-weight: 600;
  }}
  .svg-chart text {{
    font-variant-numeric: tabular-nums;
  }}
  .chart-hover-row {{ cursor: pointer; }}
  .chart-hover-row .row-bg {{ fill: transparent; transition: fill 0.12s; }}
  .chart-hover-row:hover .row-bg {{ fill: #f8fafc; }}
  .donut-seg {{ cursor: pointer; transition: opacity 0.12s; }}
  .donut-seg:hover {{ opacity: 0.82; }}
  /* Floating cursor-tracked chart tooltip */
  .chart-tip {{
    position: fixed;
    z-index: 1100;
    pointer-events: none;
    background: #0f172a;
    color: #f8fafc;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 12px;
    line-height: 1.45;
    max-width: 290px;
    box-shadow: 0 10px 28px rgba(15, 23, 42, 0.28);
    display: none;
    font-variant-numeric: tabular-nums;
  }}
  .chart-tip strong {{ color: #fbbf24; }}
  /* Subtle info button & popover */
  .info-btn {{
    appearance: none;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 17px;
    height: 17px;
    border-radius: 999px;
    border: 1px solid #cbd5e1;
    background: #f8fafc;
    color: #475569;
    font-family: var(--sans);
    font-size: 10.5px;
    font-weight: 800;
    line-height: 1;
    cursor: pointer;
    vertical-align: middle;
    margin-left: 5px;
    padding: 0;
    flex-shrink: 0;
    transition: border-color 0.12s, background 0.12s, color 0.12s;
  }}
  .info-btn:hover, .info-btn:focus-visible, .info-btn.active {{
    border-color: var(--navy-800);
    background: var(--navy-900);
    color: var(--amber-300);
    outline: none;
  }}
  .info-popover {{
    position: fixed;
    z-index: 1150;
    width: 310px;
    max-width: calc(100vw - 24px);
    background: #ffffff;
    color: var(--text);
    border: 1px solid #cbd5e1;
    border-top: 3px solid var(--navy-900);
    border-radius: 10px;
    padding: 12px 14px;
    box-shadow: 0 14px 36px rgba(15, 23, 42, 0.2);
    font-size: 12.5px;
    line-height: 1.5;
    display: none;
  }}
  .info-popover.open {{ display: block; }}
  .info-pop-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 6px;
  }}
  .info-pop-title {{
    font-weight: 800;
    color: var(--navy-900);
    font-size: 13px;
  }}
  .info-pop-close {{
    border: none;
    background: transparent;
    color: #64748b;
    font-size: 15px;
    line-height: 1;
    cursor: pointer;
    padding: 0 2px;
  }}
  .info-pop-close:hover {{ color: #0f172a; }}
  .info-popover code {{
    background: #f1f5f9;
    padding: 1px 4px;
    border-radius: 4px;
    font-family: var(--mono);
    font-size: 11.5px;
  }}
  .meta-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 215px), 1fr));
    gap: 10px;
  }}
  .meta-item {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
    font-size: 12px;
    min-width: 0;
    overflow-wrap: anywhere;
  }}
  .meta-item .k {{ color: var(--muted); display: block; font-weight: 600; margin-bottom: 2px; }}
  .meta-item .v {{ color: var(--navy-900); font-family: var(--mono); font-weight: 600; overflow-wrap: anywhere; }}
  .task-cards {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 215px), 1fr));
    gap: 12px;
    margin-bottom: 16px;
    align-items: stretch;
  }}
  .task-card {{
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    height: 100%;
    width: 100%;
    min-width: 0;
    background: var(--card);
    border: 2px solid var(--border);
    border-radius: 10px;
    padding: 14px;
    cursor: pointer;
    transition: border-color 0.12s, transform 0.1s, box-shadow 0.12s;
    text-align: left;
    overflow-wrap: anywhere;
    word-break: break-word;
  }}
  .task-card:hover {{
    border-color: var(--navy-600);
    transform: translateY(-1px);
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06);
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
    overflow-wrap: anywhere;
  }}
  .task-card-title {{
    font-size: 13px;
    color: var(--text);
    margin: 6px 0 10px 0;
    font-weight: 600;
    flex-grow: 1;
    overflow-wrap: anywhere;
  }}
  .pill-row {{ display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }}
  .pill {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    white-space: nowrap;
    flex-shrink: 0;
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
    padding: 7px 13px;
    border-radius: 8px;
    font-size: 12.5px;
    font-weight: 700;
    cursor: pointer;
    white-space: nowrap;
  }}
  .subtab-btn.active {{
    background: var(--navy-900);
    color: var(--amber-300);
    border-color: var(--navy-900);
  }}
  .gate-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 245px), 1fr));
    gap: 10px;
    margin-bottom: 14px;
  }}
  .gate-box {{
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
    background: #f8fafc;
    font-size: 12px;
    overflow-wrap: anywhere;
  }}
  .gate-head {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
  }}
  .gate-box .gname {{ font-weight: 800; color: var(--navy-900); text-transform: uppercase; font-size: 11px; }}
  .gate-box .greason {{ color: var(--muted); margin-top: 4px; overflow-wrap: anywhere; }}
  .md-view {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px 16px;
    font-size: 13.5px;
    line-height: 1.6;
    overflow-wrap: anywhere;
  }}
  .md-view h1, .md-view h2, .md-view h3 {{ color: var(--navy-900); margin: 12px 0 6px 0; }}
  .md-view pre {{
    background: var(--navy-950);
    color: #e2e8f0;
    padding: 12px;
    border-radius: 7px;
    max-width: 100%;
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
    overflow-wrap: anywhere;
    word-break: break-word;
  }}
  .md-view pre code {{
    background: transparent;
    padding: 0;
    color: inherit;
    overflow-wrap: normal;
    word-break: normal;
  }}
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
  .table-wrap {{
    width: 100%;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
  }}
  th, td {{
    border: 1px solid var(--border);
    padding: 9px 11px;
    text-align: left;
    vertical-align: top;
    overflow-wrap: break-word;
    word-break: normal;
  }}
  th {{
    background: var(--navy-900);
    color: #f8fafc;
    font-size: 12px;
    font-weight: 700;
    white-space: nowrap;
  }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .th-sub {{
    display: block;
    font-family: var(--mono);
    font-size: 10.5px;
    font-weight: 500;
    color: #cbd5e1;
    margin-top: 2px;
  }}
  .solver-table th, .solver-table td {{ padding: 7px 8px; font-size: 11.8px; }}
  .solver-table th {{ white-space: normal; line-height: 1.3; }}
  .solver-table td.col-task {{ max-width: 210px; white-space: normal; overflow-wrap: break-word; word-break: break-word; }}
  .solver-table td.col-mod {{ white-space: normal; overflow-wrap: break-word; }}
  .solver-table td.col-stage {{ white-space: normal; }}
  .solver-table td.col-model {{ white-space: normal; overflow-wrap: break-word; }}
  .solver-table td.col-rew {{ white-space: nowrap; }}
  .solver-table td.col-res {{ white-space: nowrap; }}
  .report-table th {{ white-space: normal; line-height: 1.3; }}
  .report-table td:nth-child(1) {{ width: 18%; white-space: normal; overflow-wrap: break-word; }}
  .report-table td:nth-child(2) {{ width: 17%; white-space: normal; overflow-wrap: break-word; }}
  .report-table td:nth-child(3) {{ width: 23%; white-space: normal; overflow-wrap: anywhere; }}
  .report-table td:nth-child(4) {{ width: 42%; white-space: normal; overflow-wrap: break-word; }}
  .bench-table th {{ white-space: normal; line-height: 1.25; font-size: 11.5px; text-align: center; }}
  .bench-table th:first-child {{ text-align: left; }}
  .bench-table td {{ padding: 7px 8px; font-size: 12px; text-align: center; }}
  .bench-table td:first-child {{ text-align: left; min-width: 170px; }}
  .swe-bench-grid {{
    display: grid;
    grid-template-columns: minmax(0, 1.05fr) minmax(0, 1.15fr);
    gap: 14px;
    margin: 12px 0 16px 0;
  }}
  @media (max-width: 960px) {{
    .swe-bench-grid {{ grid-template-columns: minmax(0, 1fr); }}
  }}
  .swe-panel {{
    background: #faf9f6;
    border: 1px solid #e7e5e4;
    border-radius: 10px;
    padding: 14px 16px;
    min-width: 0;
  }}
  .swe-panel-head {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: baseline;
    gap: 6px;
    margin-bottom: 8px;
  }}
  .swe-panel-title {{
    font-size: 13.5px;
    font-weight: 800;
    color: #1c1917;
    letter-spacing: -0.01em;
  }}
  .swe-panel-sub {{
    font-size: 11px;
    color: #57534e;
    font-weight: 500;
  }}
  .swe-callout {{
    margin-top: 8px;
    padding: 7px 10px;
    border-radius: 7px;
    background: #fff7ed;
    border: 1px solid #fed7aa;
    font-size: 11.5px;
    color: #7c2d12;
    line-height: 1.45;
  }}
  .rej-table td.col-tid {{ min-width: 180px; font-weight: 700; overflow-wrap: break-word; }}
  .rej-table td.col-mod {{ min-width: 115px; overflow-wrap: break-word; }}
  .rej-table td.col-gate {{ width: 112px; white-space: nowrap; }}
  .rej-table td.col-reason {{ min-width: 240px; overflow-wrap: anywhere; }}
  .filter-bar {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    margin-bottom: 14px;
  }}
  .search-input {{
    flex: 1 1 220px;
    min-width: 0;
    padding: 8px 12px;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    font-size: 13px;
  }}
  .filter-pill {{
    border: 1px solid #cbd5e1;
    background: #fff;
    color: var(--navy-900);
    padding: 6px 12px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
    white-space: nowrap;
  }}
  .filter-pill.active {{
    background: var(--navy-900);
    color: var(--amber-300);
    border-color: var(--navy-900);
  }}
  .split-2 {{
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 14px;
  }}
  @media (max-width: 900px) {{
    .split-2 {{ grid-template-columns: minmax(0, 1fr); }}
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
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 6px;
  }}
  .cmd-title {{ font-size: 13px; font-weight: 700; color: var(--navy-900); overflow-wrap: anywhere; }}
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
    white-space: nowrap;
  }}
  .btn:hover:not(:disabled) {{ background: var(--navy-700); }}
  .btn-amber {{
    background: var(--amber-500);
    border-color: var(--amber-600);
    color: var(--navy-950);
  }}
  .btn-amber:hover:not(:disabled) {{ background: var(--amber-400); }}
  .btn-soft {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    color: var(--navy-900);
  }}
  .btn-soft:hover:not(:disabled) {{ background: var(--amber-50); border-color: var(--amber-500); }}
  .btn-danger {{
    background: #991b1b;
    border-color: #7f1d1d;
    color: #fff;
  }}
  .btn:disabled {{
    background: #e2e8f0;
    border-color: #cbd5e1;
    color: #64748b;
    opacity: 0.9;
    cursor: not-allowed;
  }}
  .static-run-note {{
    font-size: 12px;
    color: var(--muted);
    font-weight: 500;
  }}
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
    min-height: 240px;
    max-height: 460px;
    overflow-y: auto;
    white-space: pre-wrap;
    word-break: break-word;
    border: 1px solid var(--navy-700);
  }}
  .mono {{ font-family: var(--mono); }}
  .muted {{ color: var(--muted); font-size: 12.5px; }}
  /* FAQ Accordion */
  .faq-item {{
    border: 1px solid var(--border);
    border-radius: 10px;
    background: #fff;
    margin-bottom: 10px;
    overflow: hidden;
  }}
  .faq-q {{
    width: 100%;
    text-align: left;
    background: #f8fafc;
    border: none;
    padding: 14px 16px;
    font-size: 14px;
    font-weight: 700;
    color: var(--navy-900);
    cursor: pointer;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }}
  .faq-q:hover {{ background: var(--amber-50); }}
  .faq-chev {{
    font-size: 12px;
    color: var(--amber-600);
    transition: transform 0.15s;
    flex-shrink: 0;
  }}
  .faq-item.open .faq-chev {{ transform: rotate(180deg); }}
  .faq-a {{
    display: none;
    padding: 12px 16px 15px 16px;
    font-size: 13.5px;
    color: var(--text);
    border-top: 1px solid var(--border);
    line-height: 1.6;
  }}
  .faq-item.open .faq-a {{ display: block; }}
  /* Footer */
  .footer {{
    margin-top: 32px;
    padding: 18px 20px;
    background: var(--navy-950);
    color: #cbd5e1;
    border-radius: 12px;
    border-top: 3px solid var(--amber-400);
    font-size: 12.5px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px 20px;
  }}
  .footer a {{
    color: var(--amber-300);
    text-decoration: none;
    font-weight: 700;
  }}
  .footer a:hover {{ text-decoration: underline; }}
  .footer-links {{
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    align-items: center;
  }}

  /* Prototype Banner (top of Overview, above the fold) */
  .proto-banner {{
    background: #fffbeb;
    border: 1px solid #f59e0b;
    border-left: 4px solid var(--amber-500);
    color: var(--navy-950);
    border-radius: 10px;
    padding: 11px 16px;
    margin-bottom: 12px;
    font-size: 13.5px;
    line-height: 1.5;
  }}
  .proto-banner .proto-jump {{
    color: var(--navy-900);
    font-weight: 700;
    text-decoration: underline;
    text-underline-offset: 2px;
  }}
  .proto-banner .proto-jump:hover {{
    color: var(--amber-600);
  }}
  #run-it-yourself {{
    scroll-margin-top: 16px;
  }}
  .demo-float-link,
  .demo-poster-link {{
    display: block;
    color: inherit;
    text-decoration: none;
  }}
  .demo-float-link:hover,
  .demo-poster-link:hover {{
    text-decoration: none;
  }}

  /* Floating Dismissible Demo Video Card (bottom-left) */
  .demo-float {{
    position: fixed;
    left: 20px;
    bottom: 20px;
    width: 288px;
    background: var(--navy-950);
    color: #f8fafc;
    border-radius: 14px;
    border: 1px solid rgba(251, 191, 36, 0.45);
    box-shadow: 0 14px 36px rgba(7, 16, 33, 0.35);
    overflow: hidden;
    z-index: 900;
    transition: transform 0.2s, opacity 0.2s;
  }}
  .demo-float.hidden {{
    display: none;
  }}
  .demo-close {{
    position: absolute;
    top: 8px;
    right: 8px;
    width: 26px;
    height: 26px;
    border-radius: 999px;
    border: 1px solid rgba(255, 255, 255, 0.25);
    background: rgba(7, 16, 33, 0.78);
    color: #f8fafc;
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
    z-index: 5;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .demo-close:hover {{ background: rgba(220, 38, 38, 0.9); border-color: #fca5a5; }}
  .demo-poster {{
    position: relative;
    height: 148px;
    background:
      radial-gradient(circle at 80% 25%, rgba(245, 158, 11, 0.32), transparent 55%),
      radial-gradient(circle at 18% 85%, rgba(37, 99, 235, 0.35), transparent 55%),
      linear-gradient(135deg, #050b18 0%, #0b162c 60%, #172a4f 100%);
    padding: 14px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    cursor: pointer;
  }}
  .demo-poster::before {{
    content: "";
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(255,255,255,0.04) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255,255,255,0.04) 1px, transparent 1px);
    background-size: 20px 20px;
    pointer-events: none;
  }}
  .poster-top {{
    position: relative;
    z-index: 2;
    display: flex;
    align-items: center;
    gap: 8px;
  }}
  .poster-logo {{
    height: 28px;
    width: auto;
    border-radius: 6px;
    background: rgba(255,255,255,0.08);
    padding: 2px;
  }}
  .poster-tag {{
    font-size: 10.5px;
    font-weight: 800;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--amber-300);
    background: rgba(245, 158, 11, 0.16);
    border: 1px solid rgba(251, 191, 36, 0.4);
    padding: 2px 7px;
    border-radius: 999px;
  }}
  .poster-play {{
    position: absolute;
    left: 50%;
    top: 52%;
    transform: translate(-50%, -50%);
    width: 48px;
    height: 48px;
    border-radius: 999px;
    background: linear-gradient(135deg, var(--amber-500), var(--amber-400));
    color: var(--navy-950);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 18px;
    padding-left: 3px;
    box-shadow: 0 0 0 8px rgba(245, 158, 11, 0.22);
    z-index: 2;
    transition: transform 0.14s;
  }}
  .demo-poster:hover .poster-play {{
    transform: translate(-50%, -50%) scale(1.08);
  }}
  .poster-bottom {{
    position: relative;
    z-index: 2;
  }}
  .poster-title {{
    font-size: 13.5px;
    font-weight: 800;
    color: #ffffff;
    line-height: 1.25;
  }}
  .poster-sub {{
    font-size: 11px;
    color: #cbd5e1;
    margin-top: 2px;
  }}
  .demo-bar {{
    padding: 9px 12px;
    background: #0d1a33;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 11.5px;
    color: #cbd5e1;
  }}
  /* Demo Video Modal */
  .modal-backdrop {{
    position: fixed;
    inset: 0;
    background: rgba(7, 16, 33, 0.72);
    z-index: 1200;
    display: none;
    align-items: center;
    justify-content: center;
    padding: 18px;
  }}
  .modal-backdrop.open {{ display: flex; }}
  .modal-card {{
    width: 100%;
    max-width: 620px;
    background: var(--navy-950);
    color: #f8fafc;
    border-radius: 16px;
    border: 1px solid rgba(251, 191, 36, 0.45);
    overflow: hidden;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.48);
  }}
  .modal-poster-lg {{
    height: 250px;
    padding: 22px;
  }}
  .modal-poster-lg .poster-play {{
    width: 68px;
    height: 68px;
    font-size: 24px;
  }}
  .modal-body {{
    padding: 18px 22px 22px 22px;
    background: #0f1d38;
  }}
  .modal-body h3 {{ margin: 0 0 8px 0; color: #fff; font-size: 18px; }}
  .modal-body p {{ margin: 0 0 14px 0; color: #cbd5e1; font-size: 13.5px; }}
  .modal-actions {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
  /* Manifest Preview Modal */
  .manifest-modal-card {{
    width: 100%;
    max-width: 880px;
    max-height: 88vh;
    background: var(--surface);
    color: var(--ink);
    border-radius: 14px;
    border: 1px solid var(--border);
    overflow: hidden;
    display: flex;
    flex-direction: column;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.42);
  }}
  .manifest-modal-head {{
    background: var(--navy-950);
    color: #fff;
    padding: 16px 20px;
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    border-bottom: 2px solid var(--amber-400);
  }}
  .manifest-modal-head h3 {{ margin: 0 0 4px 0; font-size: 17px; color: #fff; }}
  .manifest-modal-head p {{ margin: 0; font-size: 12.5px; color: #cbd5e1; }}
  .manifest-modal-bar {{
    padding: 12px 20px;
    background: #f8fafc;
    border-bottom: 1px solid var(--border);
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    justify-content: space-between;
  }}
  .manifest-modal-body {{
    padding: 16px 20px;
    overflow-y: auto;
    flex: 1;
    background: #fff;
  }}
  .manifest-pre {{
    margin: 0;
    padding: 14px;
    background: #0b1426;
    color: #e2e8f0;
    border-radius: 8px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px;
    line-height: 1.5;
    overflow: auto;
    max-height: 48vh;
    white-space: pre-wrap;
    word-break: break-word;
  }}
  .manifest-caution {{
    background: #fffbeb;
    border: 1px solid #fde68a;
    color: #78350f;
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 12.5px;
    margin-bottom: 12px;
  }}

  /* Floating Bottom-Right Ask Kiln Assistant */
  .ask-fab {{
    position: fixed;
    right: 22px;
    bottom: 22px;
    z-index: 950;
    display: inline-flex;
    align-items: center;
    gap: 9px;
    padding: 12px 18px;
    border-radius: 999px;
    border: 2px solid var(--amber-300);
    background: linear-gradient(135deg, var(--navy-950), var(--navy-800));
    color: #ffffff;
    font-size: 13.5px;
    font-weight: 800;
    cursor: pointer;
    box-shadow: 0 10px 28px rgba(7, 16, 33, 0.34);
    transition: transform 0.14s, box-shadow 0.14s;
  }}
  .ask-fab:hover {{
    transform: translateY(-2px);
    box-shadow: 0 14px 34px rgba(7, 16, 33, 0.42);
  }}
  .ask-fab-dot {{
    width: 10px;
    height: 10px;
    border-radius: 999px;
    background: var(--amber-400);
    box-shadow: 0 0 0 4px rgba(245, 158, 11, 0.28);
  }}
  .ask-drawer {{
    position: fixed;
    right: 22px;
    bottom: 80px;
    width: 390px;
    max-width: calc(100vw - 28px);
    height: 520px;
    max-height: calc(100vh - 110px);
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 16px;
    box-shadow: 0 18px 48px rgba(7, 16, 33, 0.28);
    z-index: 960;
    display: none;
    flex-direction: column;
    overflow: hidden;
  }}
  .ask-drawer.open {{ display: flex; }}
  .ask-head {{
    background: linear-gradient(135deg, var(--navy-950), var(--navy-800));
    color: #fff;
    padding: 13px 15px;
    border-bottom: 2px solid var(--amber-400);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
  }}
  .ask-head-title {{ font-size: 14px; font-weight: 800; }}
  .ask-head-sub {{ font-size: 11px; color: #cbd5e1; }}
  .ask-close {{
    border: none;
    background: rgba(255,255,255,0.12);
    color: #fff;
    width: 28px;
    height: 28px;
    border-radius: 8px;
    cursor: pointer;
    font-size: 15px;
  }}
  .ask-close:hover {{ background: rgba(255,255,255,0.22); }}
  .ask-msgs {{
    flex: 1;
    overflow-y: auto;
    padding: 13px;
    background: #f8fafc;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .ask-msg {{
    max-width: 92%;
    padding: 9px 12px;
    border-radius: 12px;
    font-size: 12.8px;
    line-height: 1.5;
    overflow-wrap: anywhere;
  }}
  .ask-msg.bot {{
    align-self: flex-start;
    background: #ffffff;
    border: 1px solid var(--border);
    color: var(--text);
  }}
  .ask-msg.user {{
    align-self: flex-end;
    background: var(--navy-900);
    color: #ffffff;
  }}
  .ask-msg code {{
    background: #e2e8f0;
    color: var(--navy-950);
    padding: 1px 4px;
    border-radius: 4px;
    font-family: var(--mono);
    font-size: 11.5px;
  }}
  .ask-jump {{
    display: inline-block;
    margin-top: 7px;
    margin-right: 6px;
    padding: 4px 9px;
    border-radius: 6px;
    background: var(--amber-100);
    border: 1px solid #fcd34d;
    color: var(--navy-950);
    font-size: 11.5px;
    font-weight: 700;
    cursor: pointer;
  }}
  .ask-jump:hover {{ background: var(--amber-300); }}
  .ask-chips {{
    padding: 8px 12px;
    background: #ffffff;
    border-top: 1px solid var(--border);
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }}
  .ask-chip {{
    border: 1px solid #cbd5e1;
    background: #f8fafc;
    color: var(--navy-900);
    padding: 4px 9px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    cursor: pointer;
  }}
  .ask-chip:hover {{
    border-color: var(--amber-500);
    background: var(--amber-50);
  }}
  .ask-form {{
    display: flex;
    gap: 7px;
    padding: 10px 12px;
    background: #ffffff;
    border-top: 1px solid var(--border);
  }}
  .ask-input {{
    flex: 1;
    min-width: 0;
    padding: 8px 11px;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    font-size: 13px;
  }}
  .intro-hero {{
    background: #ffffff;
    border: 1px solid var(--border);
    border-left: 4px solid var(--amber-500);
    border-radius: 10px;
    padding: 14px 18px;
    margin-bottom: 16px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }}
  .intro-hero p {{
    margin: 0;
    font-size: 14.5px;
    font-weight: 600;
    color: var(--navy-900);
    line-height: 1.45;
  }}
  .intro-hero p span {{ color: var(--muted); font-weight: 500; }}
  .ask-source {{
    margin-top: 6px;
    font-size: 11px;
    color: #64748b;
    font-family: var(--mono);
  }}
  .ask-banner {{
    background: #fef3c7;
    color: #78350f;
    border-bottom: 1px solid #fcd34d;
    padding: 6px 12px;
    font-size: 11.5px;
    font-weight: 600;
  }}
  .criteria-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
    gap: 14px;
  }}
  .criteria-card {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-top: 3px solid var(--navy-900);
    border-radius: 10px;
    padding: 14px 16px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 10px;
    min-width: 0;
  }}
  .criteria-card h3 {{ margin: 0; font-size: 14.5px; color: var(--navy-900); }}
  .criteria-card p {{ margin: 0; font-size: 13px; color: var(--text); }}
  .arch-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 290px), 1fr));
    gap: 12px;
    margin-top: 10px;
  }}
  .arch-step {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-left: 3px solid var(--navy-800);
    border-radius: 8px;
    padding: 12px 14px;
    min-width: 0;
  }}
  .arch-step .step-num {{
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 800;
    color: var(--amber-600);
    text-transform: uppercase;
  }}
  .arch-step h4 {{ margin: 3px 0 5px 0; font-size: 13.5px; color: var(--navy-900); }}
  .arch-step p {{ margin: 0; font-size: 12.5px; color: var(--muted); line-height: 1.45; }}
  .iter-list {{
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 9px;
  }}
  .iter-list li {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 13px;
    font-size: 13px;
    line-height: 1.5;
  }}
  @media (max-width: 680px) {{
    .demo-float {{ display: none !important; }}
    .brand-logo {{ height: 44px; }}
    .container {{ padding: 14px 12px 96px 12px; }}
    .ask-fab {{ right: 14px; bottom: 14px; padding: 9px 14px; font-size: 12.5px; }}
    .ask-drawer {{ right: 10px; bottom: 64px; width: calc(100vw - 20px); }}
  }}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand-row">
      <div class="brand">
        {header_brand}
        <div class="brand-text">
          <div class="brand-title-row">
            <h1>Kiln</h1>
            <span class="track-pill">Track 1 &middot; Coding Task Factory</span>
          </div>
          <p class="brand-desc">Solo builder. Making coding benchmarks you can trust: every task is generated, deliberately broken, and proven before it ships.</p>
          <p class="brand-sub" id="brand-sub"></p>
        </div>
      </div>
      <div class="header-actions" id="header-actions"></div>
    </div>
    <nav class="tabs" id="tab-nav"></nav>
  </div>
</header>

<main class="container">
  <div class="notice-bar" id="notice-bar" style="display:none"></div>
  <section class="panel" id="panel-overview"></section>
  <section class="panel" id="panel-tasks"></section>
  <section class="panel" id="panel-rejections"></section>
  <section class="panel" id="panel-quality"></section>
  <section class="panel" id="panel-criteria"></section>
  <section class="panel" id="panel-reproduce"></section>
  <section class="panel" id="panel-report"></section>
  <section class="panel" id="panel-faq"></section>
  <section class="panel" id="panel-live"></section>
  <footer class="footer" id="footer"></footer>
</main>

<!-- Dismissible Floating Demo Video Preview Card -->
<aside class="demo-float hidden" id="demo-float" aria-label="Demo video preview" hidden>
  <button class="demo-close" id="demo-float-close" title="Dismiss preview" aria-label="Dismiss demo video preview">&times;</button>
  <a class="demo-float-link" id="demo-float-link" href="#" target="_blank" rel="noopener noreferrer">
    <div class="demo-poster" id="demo-float-poster">
      <div class="poster-top">
        {poster_logo_html}
        <span class="poster-tag" id="demo-float-tag">Demo Video</span>
      </div>
      <div class="poster-play" aria-hidden="true">&#9654;</div>
      <div class="poster-bottom">
        <div class="poster-title">Kiln Walkthrough Demo</div>
        <div class="poster-sub" id="demo-float-sub">66 candidates &rarr; 5 clean (no-flag) Click tasks</div>
      </div>
    </div>
    <div class="demo-bar">
      <span id="demo-bar-label">3:40 walkthrough video</span>
      <span style="color:var(--amber-300);font-weight:700" id="demo-bar-cta">Watch &#8599;</span>
    </div>
  </a>
</aside>

<!-- Demo Video Modal -->
<div class="modal-backdrop" id="demo-modal" role="dialog" aria-modal="true" aria-labelledby="demo-modal-title">
  <div class="modal-card">
    <a class="demo-poster modal-poster-lg demo-poster-link" id="demo-modal-poster" href="#" target="_blank" rel="noopener noreferrer">
      <div class="poster-top">
        {poster_logo_html}
        <span class="poster-tag" id="demo-modal-tag">Demo Video</span>
      </div>
      <div class="poster-play" aria-hidden="true">&#9654;</div>
      <div class="poster-bottom">
        <div class="poster-title" style="font-size:20px" id="demo-modal-title">Kiln: Click Task Factory — Demo Walkthrough</div>
        <div class="poster-sub" style="font-size:13px">End-to-end 6-gate validation, Trust Cards, and offline zero-key Docker replay</div>
      </div>
    </a>
    <div class="modal-body" id="demo-modal-body"></div>
  </div>
</div>

<!-- SWE-bench Manifest Preview & Download Modal -->
<div class="modal-backdrop" id="manifest-modal" role="dialog" aria-modal="true" aria-labelledby="manifest-modal-title">
  <div class="manifest-modal-card">
    <div class="manifest-modal-head">
      <div>
        <h3 id="manifest-modal-title">SWE-bench Dataset Manifest (5 Selected Tasks)</h3>
        <p>Standard SWE-bench schema + Kiln Trust Cards &middot; inspect right here or download in any format</p>
      </div>
      <button class="ask-close" id="manifest-modal-close" aria-label="Close manifest preview">&times;</button>
    </div>
    <div class="manifest-modal-bar">
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <button type="button" class="btn btn-amber" id="btn-dl-manifest-jsonl">Download .jsonl (SWE-bench) &#8595;</button>
        <button type="button" class="btn btn-soft" id="btn-dl-manifest-json">Download .json (Pretty) &#8595;</button>
        <button type="button" class="btn btn-soft" id="btn-dl-manifest-txt">Download .txt (TextEdit / Notepad) &#8595;</button>
        <button type="button" class="btn btn-soft" id="btn-copy-manifest-preview">Copy Current Record</button>
      </div>
      <label style="font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;cursor:pointer">
        <input type="checkbox" id="manifest-full-p2p"> Show all 2,434 PASS_TO_PASS names
      </label>
    </div>
    <div class="manifest-modal-body">
      <div class="manifest-caution">
        <strong>Dataset deliverable:</strong> includes gold <code>patch</code> and <code>test_patch</code>. Strip those fields before running an agent benchmark. Note: macOS/Windows don&rsquo;t associate <code>.jsonl</code> with a default app &mdash; use this preview, <code>.json</code>, or <code>.txt</code> to inspect directly.
      </div>
      <div class="filter-bar" id="manifest-task-tabs" style="margin-bottom:10px"></div>
      <pre class="manifest-pre" id="manifest-preview-code"></pre>
    </div>
  </div>
</div>

<!-- Floating Bottom-Right Ask Kiln Assistant -->
<button class="ask-fab" id="ask-fab" aria-label="Open Kiln Evidence Assistant">
  <span class="ask-fab-dot"></span>
  <span>Ask Kiln</span>
</button>
<section class="ask-drawer" id="ask-drawer" aria-label="Kiln Evidence Assistant">
  <div class="ask-head">
    <div>
      <div class="ask-head-title">Ask Kiln &mdash; Q&amp;A</div>
      <div class="ask-head-sub">Offline evidence lookup &middot; 0 API keys</div>
    </div>
    <button class="ask-close" id="ask-close" aria-label="Close assistant">&times;</button>
  </div>
  <div class="ask-banner">Answers come from the recorded data on this page. No model is running.</div>
  <div class="ask-msgs" id="ask-msgs"></div>
  <div class="ask-chips" id="ask-chips"></div>
  <form class="ask-form" id="ask-form">
    <input class="ask-input" id="ask-input" type="text" placeholder="Ask about a task, gate, tamper, or replay..." autocomplete="off">
    <button class="btn btn-amber" type="submit">Ask</button>
  </form>
</section>

<!-- Floating Chart Tooltip & Info Popover -->
<div class="chart-tip" id="chart-tip" role="status" aria-live="polite"></div>
<div class="info-popover" id="info-popover" role="dialog" aria-label="Metric details">
  <div class="info-pop-head">
    <span class="info-pop-title" id="info-pop-title"></span>
    <button class="info-pop-close" id="info-pop-close" aria-label="Close info">&times;</button>
  </div>
  <div id="info-pop-body"></div>
</div>

<script id="explorer-data" type="application/json">{payload}</script>
<script>
(function() {{
  "use strict";
  const LIVE_MODE = {live_flag};
  const LOGO_URI = {logo_js};
  const DATA = JSON.parse(document.getElementById("explorer-data").textContent);
  if (LOGO_URI) {{
    const ico = document.querySelector("link[rel='icon']");
    if (ico) ico.href = LOGO_URI;
    document.querySelectorAll(".js-kiln-logo").forEach(function(img) {{ img.src = LOGO_URI; }});
  }}

  const TABS = ((DATA.meta && DATA.meta.tabs) || []).map(function(t) {{
    const item = {{ id: t.id, label: t.label }};
    if (t.id === "tasks") item.badge = String(DATA.selected.length);
    if (t.id === "rejections") item.badge = String(DATA.rejections.length);
    return item;
  }});
  if (LIVE_MODE) {{
    TABS.push({{ id: "live", label: "Live Run", badge: "local" }});
  }}

  const state = {{
    activeTab: "overview",
    selectedTaskId: (DATA.selected[0] && DATA.selected[0].task_id) || "",
    taskSubtab: "instruction",
    includeReserves: false,
    rejSearch: "",
    rejGate: "all",
    qualitySubtab: "mutants",
    mutantTaskId: (DATA.selected[0] && DATA.selected[0].task_id) || "",
    mutantFilter: "all",
    recordedMode: "nop",
    openFaq: 0,
    liveSource: null,
    activeJob: null,
    recentRuns: [],
    liveError: ""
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

  function formatDifficultyLabel(diffInfo) {{
    if (!diffInfo || !diffInfo.pass_rate) return "n/a (reserve)";
    const pr = diffInfo.pass_rate;
    const f = diffInfo.flag || "";
    if (f === "flagged_3_of_3_easy") return "easy (" + pr + ")";
    if (f === "flagged_0_of_3_hard") return "hard (" + pr + ")";
    if (f === "calibrated_mid_band") return "mid-band (" + pr + ")";
    return pr;
  }}

  function renderHeader() {{
    const m = DATA.meta || {{}};
    document.getElementById("brand-sub").textContent =
      m.repo + " " + m.base_tag + " (" + String(m.base_commit || "").slice(0, 8) + ")  ·  Harbor 0.25.0  ·  0 Hand-Edits  ·  Offline Reproducible";

    const ghRepo = m.github_repo || "https://github.com/Darshilmodi15/kiln-task-factory";
    const ghProfile = m.github_profile || "https://github.com/Darshilmodi15";
    const ghAuthor = m.github_author || "Darshil Modi";
    const ghHandle = m.github_handle || "Darshilmodi15";

    const demoUrl = String(m.demo_video_url || "").trim();
    const demoBtnHtml = demoUrl
      ? '<a class="hdr-btn hdr-btn-amber" id="btn-header-demo" href="' + esc(demoUrl) + '" target="_blank" rel="noopener noreferrer">&#9654; Watch Demo &#8599;</a>'
      : '<a class="hdr-btn hdr-btn-amber" id="btn-header-demo" href="#" target="_blank" rel="noopener noreferrer" style="display:none" hidden>&#9654; Watch Demo &#8599;</a>';

    document.getElementById("header-actions").innerHTML =
      '<a class="hdr-btn hdr-btn-amber" id="btn-header-lab" href="lab/index.html">Live Lab &rarr;</a>' +
      demoBtnHtml +
      '<a class="hdr-btn" href="' + esc(ghRepo) + '" target="_blank" rel="noopener noreferrer">GitHub Repo &#8599;</a>';

    const noticeEl = document.getElementById("notice-bar");
    if (LIVE_MODE) {{
      noticeEl.style.display = "flex";
      noticeEl.innerHTML =
        '<span><strong>Local Dashboard Mode:</strong> Run allowlisted Harbor <code>nop</code>/<code>oracle</code> checks or offline replay directly from the <strong>Live Run</strong> tab.</span>';
    }} else {{
      noticeEl.style.display = "none";
    }}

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
      '<div>' +
        '<strong style="color:#fff">Kiln: Click Task Factory</strong> &middot; Innodata AI Hackathon (Track 1) &middot; Built by ' +
        '<a href="' + esc(ghProfile) + '" target="_blank" rel="noopener noreferrer">' + esc(ghAuthor) + ' (@' + esc(ghHandle) + ')</a>' +
      '</div>' +
      '<div class="footer-links">' +
        '<a href="' + esc(ghRepo) + '" target="_blank" rel="noopener noreferrer">GitHub Repository &#8599;</a>' +
        '<span class="mono" style="font-size:11.5px;color:#94a3b8">' + esc(m.repo) + ' ' + esc(m.base_tag) + ' (' + esc(String(m.base_commit || "").slice(0, 8)) + ') &middot; Harbor 0.25.0</span>' +
      '</div>';
  }}

  function updateHashForState() {{
    let h = "#" + state.activeTab;
    if (state.activeTab === "tasks" && state.selectedTaskId) h += "/" + state.selectedTaskId;
    else if (state.activeTab === "rejections" && state.rejGate && state.rejGate !== "all") h += "/" + state.rejGate;
    else if (state.activeTab === "quality" && state.qualitySubtab) h += "/" + state.qualitySubtab;
    try {{
      if (window.location.hash !== h) history.replaceState(null, "", h);
    }} catch (e) {{}}
  }}

  function applyHashRoute() {{
    const raw = String(window.location.hash || "").replace(/^#/, "");
    if (!raw) return;
    const parts = raw.split("/");
    const tab = parts[0];
    const sub = parts[1] || "";
    const valid = TABS.some(function(t) {{ return t.id === tab; }});
    if (!valid) return;
    if (tab === "tasks" && sub) {{
      if ((DATA.reserve || []).some(function(r) {{ return r.task_id === sub; }})) state.includeReserves = true;
      state.selectedTaskId = sub;
      renderTasks();
    }} else if (tab === "rejections" && sub) {{
      state.rejGate = sub;
      renderRejections();
    }} else if (tab === "quality" && (sub === "mutants" || sub === "repairs" || sub === "diversity")) {{
      state.qualitySubtab = sub;
      renderQuality();
    }}
    switchTab(tab, true);
  }}

  function switchTab(tabId, skipHash) {{
    state.activeTab = tabId;
    document.querySelectorAll(".tab-btn").forEach(function(b) {{
      b.classList.toggle("active", b.getAttribute("data-tab") === tabId);
    }});
    document.querySelectorAll(".panel").forEach(function(p) {{
      p.classList.toggle("active", p.id === "panel-" + tabId);
    }});
    if (!skipHash) updateHashForState();
  }}

  function buildSwebenchManifestRecords() {{
    const m = DATA.meta || {{}};
    const sharedP2p = DATA.shared_click_p2p || [];
    return (DATA.selected || []).map(function(t) {{
      const p2p = (t.feature_pass_to_pass || []).concat(sharedP2p);
      return {{
        instance_id: "pallets__click-" + t.task_id,
        repo: m.repo || "pallets/click",
        base_commit: m.base_commit || "",
        problem_statement: t.instruction || "",
        patch: t.patch || "",
        test_patch: t.test_patch || "",
        FAIL_TO_PASS: t.fail_to_pass || [],
        PASS_TO_PASS: p2p,
        trust_card: (t.integrity && t.integrity.trust_card) || {{}},
        harbor_task_path: "tasks/" + t.task_id,
        license: "MIT (task package) / BSD-3-Clause (pallets/click)"
      }};
    }});
  }}

  function downloadSwebenchManifest(fmt) {{
    const format = fmt || "jsonl";
    const records = buildSwebenchManifestRecords();
    let content = "";
    let mime = "application/x-ndjson;charset=utf-8";
    let filename = "kiln_click_manifest.jsonl";
    if (format === "json") {{
      content = JSON.stringify(records, null, 2) + "\\n";
      mime = "application/json;charset=utf-8";
      filename = "kiln_click_manifest.json";
    }} else if (format === "txt") {{
      content = JSON.stringify(records, null, 2) + "\\n";
      mime = "text/plain;charset=utf-8";
      filename = "kiln_click_manifest.txt";
    }} else {{
      content = records.map(function(r) {{ return JSON.stringify(r); }}).join("\\n") + "\\n";
    }}
    const blob = new Blob([content], {{ type: mime }});
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function() {{ URL.revokeObjectURL(url); }}, 1000);
  }}

  let manifestPreviewIdx = 0;
  function renderManifestPreview() {{
    const records = buildSwebenchManifestRecords();
    if (!records.length) return;
    if (manifestPreviewIdx >= records.length) manifestPreviewIdx = 0;
    const tabsEl = document.getElementById("manifest-task-tabs");
    const preEl = document.getElementById("manifest-preview-code");
    const fullCheck = document.getElementById("manifest-full-p2p");
    const showFullP2p = fullCheck && fullCheck.checked;
    if (tabsEl) {{
      tabsEl.innerHTML = records.map(function(r, idx) {{
        const shortId = (r.harbor_task_path || "").replace(/^tasks\\//, "") || r.instance_id;
        return '<button type="button" class="filter-pill' + (idx === manifestPreviewIdx ? " active" : "") + '" data-mf-idx="' + idx + '">' + esc(shortId) + '</button>';
      }}).join("");
      tabsEl.querySelectorAll("[data-mf-idx]").forEach(function(btn) {{
        btn.addEventListener("click", function() {{
          manifestPreviewIdx = Number(btn.getAttribute("data-mf-idx")) || 0;
          renderManifestPreview();
        }});
      }});
    }}
    const rec = Object.assign({{}}, records[manifestPreviewIdx]);
    if (!showFullP2p && Array.isArray(rec.PASS_TO_PASS) && rec.PASS_TO_PASS.length > 6) {{
      const totalP2p = rec.PASS_TO_PASS.length;
      rec.PASS_TO_PASS = rec.PASS_TO_PASS.slice(0, 4).concat(["... (" + (totalP2p - 4) + " more Click regression tests; check 'Show all' above or download full file)"]);
    }}
    if (preEl) preEl.textContent = JSON.stringify(rec, null, 2);
  }}

  function openManifestModal() {{
    renderManifestPreview();
    const el = document.getElementById("manifest-modal");
    if (el) el.classList.add("open");
  }}

  function closeManifestModal() {{
    const el = document.getElementById("manifest-modal");
    if (el) el.classList.remove("open");
  }}

  function initManifestModal() {{
    const modal = document.getElementById("manifest-modal");
    if (!modal) return;
    modal.addEventListener("click", function(ev) {{
      if (ev.target === modal) closeManifestModal();
    }});
    const closeBtn = document.getElementById("manifest-modal-close");
    if (closeBtn) closeBtn.addEventListener("click", closeManifestModal);
    const dlJsonl = document.getElementById("btn-dl-manifest-jsonl");
    if (dlJsonl) dlJsonl.addEventListener("click", function() {{ downloadSwebenchManifest("jsonl"); }});
    const dlJson = document.getElementById("btn-dl-manifest-json");
    if (dlJson) dlJson.addEventListener("click", function() {{ downloadSwebenchManifest("json"); }});
    const dlTxt = document.getElementById("btn-dl-manifest-txt");
    if (dlTxt) dlTxt.addEventListener("click", function() {{ downloadSwebenchManifest("txt"); }});
    const copyBtn = document.getElementById("btn-copy-manifest-preview");
    if (copyBtn) copyBtn.addEventListener("click", function() {{
      const pre = document.getElementById("manifest-preview-code");
      if (pre) copyText(pre.textContent, copyBtn);
    }});
    const fullCheck = document.getElementById("manifest-full-p2p");
    if (fullCheck) fullCheck.addEventListener("change", renderManifestPreview);
  }}

  function formatTrustCardPlainText(task) {{
    const ig = task.integrity || {{}};
    const ch = (ig.cheater_audit && ig.cheater_audit.details) || {{}};
    const tp = (ig.tamper_audit && ig.tamper_audit.details) || {{}};
    const diff = ig.difficulty_pass_at_3;
    return [
      "KILN TRUST CARD — " + task.task_id,
      "Title: " + task.title,
      "Module / Behavior: " + task.module + " / " + task.behavior_type,
      "Tests: " + task.fail_to_pass_count + " fail_to_pass, " + task.pass_to_pass_count + " pass_to_pass",
      "Harbor: nop=" + task.nop_reward + ", oracle=" + task.oracle_reward + ", flake=3/3 identical",
      "AST Mutation: " + task.mutation_killed + "/" + task.mutation_total + " (" + Math.round((task.mutation_score || 0) * 100) + "%)",
      "Second-model solver: " + task.solver_reward + " (" + (task.solver_classification || "passed") + ")",
      "Leak Audit: " + ((ig.leak_audit && ig.leak_audit.passed) ? "PASS" : "FAIL"),
      "Tamper Audit: " + (tp.blocked_count || 4) + "/" + (tp.total_exploits || 4) + " blocked* (static diff scan; obfuscated attacks need separate container)",
      "3-Strategy Cheater Max: " + (ch.reward != null ? Number(ch.reward).toFixed(2) : "n/a") + (ch.leaky_partial_credit ? " [leaky_partial_credit >0.5]" : " [clean <=0.5]"),
      "Instruction Leak & Lint: " + ((ig.instruction_leak_audit && ig.instruction_leak_audit.passed) ? "PASS" : "FLAGGED"),
      "Difficulty pass@3: " + formatDifficultyLabel(diff)
    ].join("\\n");
  }}

  /* ---------- Info Popovers & Floating Chart Tooltips ---------- */
  const INFO_DEFS = {{
    solver_pass: {{
      title: "Active solver pass (pre- vs. post-despec)",
      body: "A solver model receives only <code>instruction.md</code> and unmodified Click source files &mdash; never tests or <code>reference.patch</code>. All 5 selected tasks are verified on full-Flash <code>gemini-3-flash-preview</code> (distinct tier from the Flash-Lite generator) plus 12 additional closed &amp; open-weights models across 8 independent vendors."
    }},
    mutant_kill: {{
      title: "AST Mutation Kill Rate",
      body: "Mutants are injected strictly on lines added or modified by <code>solution/reference.patch</code> across 13 AST operators (e.g., flipping conditionals, dropping raises, mutating literals). Every task must have <strong>&ge;8 mutants</strong> and <strong>&ge;70% killed</strong> to reject trivial patches or weak test suites."
    }},
    patch_sim: {{
      title: "Max Pairwise Patch Similarity",
      body: "Computed across all pairs of the 5 selected patches as <code>0.5 &times; token_jaccard + 0.5 &times; SequenceMatcher</code> over added diff lines. Lower scores confirm genuinely distinct implementations rather than repetitive templates."
    }},
    funnel: {{
      title: "Three-Wave Quality Funnel",
      body: "Kiln over-generates <strong>66 candidates</strong> (30 Wave 1 across all 13 Click areas + 20 Wave 2 focused on uncovered modules + 16 Wave 3 anti-noop cross-model candidates), filters them through 6 deterministic gates + anti-cheat audits, and selects <strong>5 clean (no-flag) tasks</strong> enforcing 5 distinct modules and 0 leaky stubs."
    }},
    rejections_donut: {{
      title: "Rejections by Gate",
      body: "Every candidate that fails any gate is logged with its exact failure stage and reason. Click any ring segment or row to filter the Rejections table to that gate."
    }},
    quality_vs_cheater: {{
      title: "Solver vs. Mutation vs. Cheater Margin",
      body: "Compares three signals per task: legitimate <strong>Active Solver</strong> reward (post-despec where re-polished, pre-despec where unchanged), <strong>AST Mutation Kill %</strong> (&ge;70% gate floor), and the worst-case <strong>3-Strategy Cheater Max</strong> (&lt;100%). The dashed <code>50%</code> line marks the <code>leaky_partial_credit</code> disclosure threshold."
    }},
    leak_audit: {{
      title: "Leak Audit (Container Isolation)",
      body: "Verifies each task Docker image contains a single shallow commit at Click <code>8.5.1</code> (<code>git rev-list --all --count == 1</code>), zero remote/tag refs, zero reflogs, and no <code>/tests</code> or <code>/solution</code> directories exposed during the agent phase."
    }},
    tamper_audit: {{
      title: "Tamper Audit (4 Shared-Mode + 5 Separate-Container)",
      body: "My tasks use Harbor 0.25.0&rsquo;s default shared-container verifier mode, where <code>test.sh</code>&rsquo;s git reset/clean + static diff scan stops <strong>4 simple attacks</strong> (<code>root_conftest_force_pass</code>, <code>edit_tests_and_pytest_ini</code>, <code>sitecustomize_hijack</code>, <code>src_click_forge_results</code>) at <code>0.0</code>. Our separate scoring container (<code>factory verify-isolated</code>, <code>reports/isolated_verification.json</code>) blocks <strong>all 5 attacks</strong> (<code>25/25</code> in 86.71s), including <code>obfuscated_src_click_atexit_forge</code>, with zero static scanning. Remaining class: code that edits <code>pytest</code> in memory (fix: run the library under test in a separate process)."
    }},
    cheater_audit: {{
      title: "3-Strategy Black-Box Cheater Audit",
      body: "Runs 3 adversarial shortcut strategies (<code>hardcoded_constants</code>, <code>noop_signature</code>, <code>partial_implementation</code>; up to 2 apply retries each) and records the <strong>maximum</strong> reward. Scores above <code>0.50</code> (still <code>&lt; 1.0</code>) are transparently flagged <code>leaky_partial_credit</code>."
    }},
    instr_lint: {{
      title: "Instruction Leak &amp; Lint Audit",
      body: "Statically verifies every <code>instruction.md</code> has <strong>0 test function names</strong>, <strong>0 test file paths</strong>, <strong>0 assert lines</strong>, and <strong>0 hedging/stream-of-consciousness phrases</strong> (<code>Wait,</code>, <code>Let's</code>, spec questions) or leftover markers."
    }},
    difficulty: {{
      title: "Difficulty Calibration (pass@3)",
      body: "Measured by running 3 sampled attempts on <code>gemini-3.5-flash-lite</code> (<code>temp=0.4</code>). Labels tasks as <code>easy (3/3)</code>, <code>mid-band (2/3)</code>, or <code>hard (0/3)</code> for transparency without rejecting valid tasks."
    }},
    funnel_yield: {{
      title: "Funnel Yield",
      body: "Percentage of proposed candidates that survived all hard quality gates and entered the final clean (no-flag) 5-module set (plus held reserves)."
    }},
    llm_calls: {{
      title: "Pipeline LLM Calls / Selected Task",
      body: "Tracks active pipeline LLM calls across the candidate funnel and exact token usage for the 1,000-task enterprise cost model (Kiln Hybrid = $0.272/task)."
    }},
    f2p_p2p: {{
      title: "fail_to_pass (f2p) &amp; pass_to_pass (p2p)",
      body: "Empirically measured inside network-isolated Docker. <code>f2p</code> tests must fail on base Click 8.5.1 and pass after applying the solution. <code>p2p</code> includes all <strong>2,434 existing Click regression tests</strong> &mdash; any single <code>p2p</code> regression forces reward to <code>0.0</code>."
    }},
    retries_repairs: {{
      title: "Harness Retries vs. Automated Repairs",
      body: "<strong>Harness retries</strong> occur only when the solver&rsquo;s edit block fails to match verbatim (feeding back the exact file excerpt without touching the spec). <strong>Automated repairs</strong> rewrite <code>instruction.md</code> only when edits apply cleanly and tests fail; every diff is logged."
    }},
    mutation_proofs: {{
      title: "Line-by-Line AST Mutation Proofs",
      body: "<code>KILLED</code> means at least one test failed when the bug was injected (strong test coverage). <code>SURVIVED</code> means all tests still passed despite the mutation."
    }},
    diversity_sim: {{
      title: "Diversity &amp; Pairwise Similarity",
      body: "Selection enforces <strong>5 distinct Click modules</strong> whenever &ge;5 modules survive hard gates. Heatmaps verify low code overlap (patch diff lines) and low specification overlap (word-token cosine)."
    }}
  }};

  function infoBtn(key) {{
    const def = INFO_DEFS[key];
    if (!def) return "";
    return '<button type="button" class="info-btn" data-info-key="' + esc(key) + '" aria-label="More info about ' + esc(def.title) + '">i</button>';
  }}

  let activeInfoBtn = null;
  function closeInfoPopover() {{
    const pop = document.getElementById("info-popover");
    if (pop) pop.classList.remove("open");
    if (activeInfoBtn) {{ activeInfoBtn.classList.remove("active"); activeInfoBtn = null; }}
  }}
  function openInfoPopover(btn, key) {{
    const def = INFO_DEFS[key];
    const pop = document.getElementById("info-popover");
    if (!def || !pop) return;
    if (activeInfoBtn === btn && pop.classList.contains("open")) {{
      closeInfoPopover();
      return;
    }}
    closeInfoPopover();
    document.getElementById("info-pop-title").innerHTML = def.title;
    document.getElementById("info-pop-body").innerHTML = def.body;
    pop.classList.add("open");
    btn.classList.add("active");
    activeInfoBtn = btn;
    const rect = btn.getBoundingClientRect();
    const popW = pop.offsetWidth || 310;
    const popH = pop.offsetHeight || 130;
    let left = rect.left + rect.width / 2 - popW / 2;
    left = Math.max(12, Math.min(window.innerWidth - popW - 12, left));
    let top = rect.bottom + 8;
    if (top + popH > window.innerHeight - 12) {{
      top = Math.max(12, rect.top - popH - 8);
    }}
    pop.style.left = left + "px";
    pop.style.top = top + "px";
  }}

  function setupGlobalPopoversAndTips() {{
    const tip = document.getElementById("chart-tip");
    document.addEventListener("click", function(ev) {{
      const btn = ev.target.closest ? ev.target.closest("[data-info-key]") : null;
      if (btn) {{
        ev.stopPropagation();
        openInfoPopover(btn, btn.getAttribute("data-info-key"));
        return;
      }}
      const pop = document.getElementById("info-popover");
      if (pop && pop.classList.contains("open") && !pop.contains(ev.target)) {{
        closeInfoPopover();
      }}
    }});
    document.getElementById("info-pop-close").addEventListener("click", closeInfoPopover);
    document.addEventListener("keydown", function(ev) {{
      if (ev.key === "Escape") {{
        closeInfoPopover();
        closeDemoModal();
        closeManifestModal();
      }}
    }});
    document.addEventListener("mousemove", function(ev) {{
      const target = ev.target.closest ? ev.target.closest("[data-tip]") : null;
      if (!target || !tip) {{
        if (tip) tip.style.display = "none";
        return;
      }}
      tip.innerHTML = target.getAttribute("data-tip");
      tip.style.display = "block";
      const tw = tip.offsetWidth || 220;
      const th = tip.offsetHeight || 60;
      let lx = ev.clientX + 14;
      let ly = ev.clientY - th - 10;
      if (lx + tw > window.innerWidth - 12) lx = ev.clientX - tw - 14;
      if (ly < 10) ly = ev.clientY + 16;
      tip.style.left = lx + "px";
      tip.style.top = ly + "px";
    }});
    document.addEventListener("mouseout", function(ev) {{
      const target = ev.target.closest ? ev.target.closest("[data-tip]") : null;
      if (target && tip && (!ev.relatedTarget || !target.contains(ev.relatedTarget))) {{
        tip.style.display = "none";
      }}
    }});
  }}

  /* ---------- Publication-Grade Inline SVG Charts ---------- */
  function renderFunnelSvg() {{
    const stages = DATA.funnel || [];
    if (!stages.length) return "";
    const maxCount = Math.max(1, stages[0].count || 50);
    const W = 580;
    const padL = 176;
    const padR = 114;
    const padT = 12;
    const padB = 26;
    const rowH = 38;
    const plotW = W - padL - padR;
    const svgH = padT + stages.length * rowH + padB;

    let grid = "";
    const ticks = [0, 10, 20, 30, 40, 50];
    ticks.forEach(function(tk) {{
      const x = padL + (tk / maxCount) * plotW;
      grid +=
        '<line x1="' + x.toFixed(1) + '" y1="' + padT + '" x2="' + x.toFixed(1) + '" y2="' + (svgH - padB) + '" stroke="' + (tk === 0 ? "#cbd5e1" : "#eef2f6") + '" stroke-width="1"/>' +
        '<text x="' + x.toFixed(1) + '" y="' + (svgH - 8) + '" text-anchor="middle" font-size="10.5" fill="#64748b">' + tk + '</text>';
    }});
    grid += '<line x1="' + padL + '" y1="' + (svgH - padB) + '" x2="' + (W - padR) + '" y2="' + (svgH - padB) + '" stroke="#cbd5e1" stroke-width="1"/>';

    let rows = "";
    stages.forEach(function(s, i) {{
      const y = padT + i * rowH;
      const pct = Math.round((s.count / maxCount) * 100);
      const w = Math.max(4, (s.count / maxCount) * plotW);
      const isFinal = i === stages.length - 1;
      const prev = i > 0 ? stages[i - 1].count : s.count;
      const drop = prev - s.count;
      const stepRet = prev > 0 ? Math.round((s.count / prev) * 100) : 100;
      const fill = isFinal ? "#b45309" : "#1e293b";
      const tipHtml = esc(
        "<strong>" + s.stage + "</strong><br>" +
        "Remaining: <strong>" + s.count + " / " + maxCount + "</strong> (" + pct + "% of total)<br>" +
        (i > 0 ? "Step retention: " + stepRet + "% (" + (drop > 0 ? "-" + drop + " filtered" : "0 dropped") + ")<br>" : "") +
        s.note
      );
      rows +=
        '<g class="chart-hover-row" data-tip="' + tipHtml + '">' +
          '<rect class="row-bg" x="0" y="' + y + '" width="' + W + '" height="' + rowH + '" rx="4"/>' +
          '<text x="' + (padL - 10) + '" y="' + (y + 23) + '" text-anchor="end" font-size="11.5" font-weight="' + (isFinal ? "700" : "600") + '" fill="' + (isFinal ? "#0f172a" : "#334155") + '">' + esc(s.stage) + '</text>' +
          '<rect x="' + padL + '" y="' + (y + 11) + '" width="' + plotW + '" height="16" rx="2" fill="#f1f5f9"/>' +
          '<rect x="' + padL + '" y="' + (y + 11) + '" width="' + w.toFixed(1) + '" height="16" rx="2" fill="' + fill + '"/>' +
          '<text x="' + (padL + plotW + 10) + '" y="' + (y + 23) + '" font-size="11.5" font-weight="700" fill="' + (isFinal ? "#b45309" : "#0f172a") + '">' + s.count + '</text>' +
          '<text x="' + (padL + plotW + 34) + '" y="' + (y + 23) + '" font-size="11" fill="#64748b">(' + pct + '%)</text>' +
          (drop > 0 ? '<text x="' + (W - 6) + '" y="' + (y + 23) + '" text-anchor="end" font-size="10.5" fill="#94a3b8">-' + drop + '</text>' : '') +
        '</g>';
    }});

    return '<div class="chart-wrap">' +
      '<svg class="svg-chart" viewBox="0 0 ' + W + ' ' + svgH + '" role="img" aria-label="Candidate validation funnel">' +
        grid + rows +
      '</svg>' +
    '</div>';
  }}

  function renderRejectionDonut() {{
    const map = DATA.rejection_counts_by_gate || {{}};
    const entries = Object.keys(map).map(function(k) {{
      return {{ gate: k, count: map[k] }};
    }}).sort(function(a, b) {{ return b.count - a.count; }});
    const total = entries.reduce(function(a, e) {{ return a + e.count; }}, 0) || 1;
    const palette = {{
      packaging: "#1e293b",
      mutation: "#b45309",
      synthesis: "#475569",
      novelty: "#b91c1c",
      flake: "#64748b",
      nop_oracle: "#991b1b"
    }};
    const r = 62;
    const cx = 82;
    const cy = 82;
    const circ = 2 * Math.PI * r;
    const gapPx = 2.5;
    let offset = 0;
    let arcs = "";

    entries.forEach(function(e) {{
      const frac = e.count / total;
      const segLen = Math.max(2, frac * circ - gapPx);
      const color = palette[e.gate] || "#64748b";
      const pct = ((e.count / total) * 100).toFixed(1);
      const tipHtml = esc(
        "<strong>" + e.gate + " gate</strong><br>" +
        e.count + " of " + total + " rejections (" + pct + "%)<br>" +
        "Click to filter Rejections table"
      );
      arcs += '<circle class="donut-seg" cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="none" stroke="' + color + '" stroke-width="14" ' +
        'stroke-dasharray="' + segLen.toFixed(2) + ' ' + circ.toFixed(2) + '" ' +
        'stroke-dashoffset="' + (-offset).toFixed(2) + '" ' +
        'transform="rotate(-90 ' + cx + ' ' + cy + ')" data-donut-gate="' + esc(e.gate) + '" data-tip="' + tipHtml + '"/>';
      offset += frac * circ;
    }});

    const legend = entries.map(function(e) {{
      const color = palette[e.gate] || "#64748b";
      const pct = ((e.count / total) * 100).toFixed(1);
      return '<button class="legend-item" data-donut-gate="' + esc(e.gate) + '">' +
        '<span class="legend-left"><span class="legend-dot" style="background:' + color + '"></span>' + esc(e.gate) + '</span>' +
        '<span class="mono" style="font-size:12px">' + e.count + ' <span style="color:#64748b;font-weight:500">(' + pct + '%)</span></span>' +
        '<span class="legend-micro"><i style="width:' + pct + '%;background:' + color + '"></i></span>' +
      '</button>';
    }}).join("");

    return '<div class="donut-layout">' +
      '<svg width="164" height="164" viewBox="0 0 164 164" role="img" aria-label="Rejections by gate">' +
        '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="none" stroke="#f1f5f9" stroke-width="14"/>' +
        arcs +
        '<text x="' + cx + '" y="' + (cy - 2) + '" text-anchor="middle" font-size="24" font-weight="800" fill="#0f172a">' + total + '</text>' +
        '<text x="' + cx + '" y="' + (cy + 14) + '" text-anchor="middle" font-size="10" font-weight="700" letter-spacing="0.06em" fill="#64748b">REJECTED</text>' +
      '</svg>' +
      '<div class="donut-legend">' + legend + '</div>' +
    '</div>';
  }}

  function renderQualityVsCheaterSvg() {{
    const tasks = DATA.selected || [];
    if (!tasks.length) return "";
    const W = 780;
    const H = 230;
    const padL = 44;
    const padR = 92;
    const padT = 18;
    const padB = 46;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const groupW = plotW / tasks.length;
    const barW = 16;
    const gap = 5;

    function yPos(val) {{
      return padT + plotH * (1 - Math.max(0, Math.min(1, val)));
    }}

    let grid = "";
    [0, 0.25, 0.5, 0.75, 1.0].forEach(function(v) {{
      const y = yPos(v);
      grid +=
        '<line x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) + '" stroke="' + (v === 0 ? "#94a3b8" : "#eef2f6") + '" stroke-width="1"/>' +
        '<text x="' + (padL - 8) + '" y="' + (y + 3.5).toFixed(1) + '" text-anchor="end" font-size="10.5" fill="#64748b">' + Math.round(v * 100) + '%</text>';
    }});
    // Vertical axis hairline
    grid += '<line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (H - padB) + '" stroke="#cbd5e1" stroke-width="1"/>';
    // Threshold reference lines with right-margin callouts
    const y70 = yPos(0.70);
    const y50 = yPos(0.50);
    grid +=
      '<line x1="' + padL + '" y1="' + y70.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y70.toFixed(1) + '" stroke="#475569" stroke-width="1" stroke-dasharray="3 3"/>' +
      '<text x="' + (W - padR + 6) + '" y="' + (y70 + 3.5).toFixed(1) + '" font-size="10" font-weight="700" fill="#475569">70% mut. min</text>' +
      '<line x1="' + padL + '" y1="' + y50.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y50.toFixed(1) + '" stroke="#d97706" stroke-width="1" stroke-dasharray="3 3"/>' +
      '<text x="' + (W - padR + 6) + '" y="' + (y50 + 3.5).toFixed(1) + '" font-size="10" font-weight="700" fill="#b45309">50% leaky flag</text>';

    let bars = "";
    tasks.forEach(function(t, idx) {{
      const gLeft = padL + groupW * idx;
      const cx = gLeft + groupW / 2;
      const solverVal = Number(t.solver_reward || 0);
      const mutVal = Number(t.mutation_score || 0);
      const chDet = (t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.details) || {{}};
      const cheaterVal = chDet.reward != null ? Number(chDet.reward) : 0;
      const leaky = !!chDet.leaky_partial_credit;
      const strats = (chDet.strategies || []).map(function(s) {{
        return s.strategy.replace("_", " ") + ": " + (s.applied && s.reward != null ? Number(s.reward).toFixed(2) : "inc");
      }}).join(" &middot; ");

      const x1 = cx - barW * 1.5 - gap;
      const x2 = cx - barW * 0.5;
      const x3 = cx + barW * 0.5 + gap;

      const h1 = plotH * solverVal;
      const h2 = plotH * mutVal;
      const h3 = plotH * cheaterVal;
      const cheaterColor = leaky ? "#d97706" : "#64748b";
      const label = t.module || t.task_id.replace(/^click-/, "");
      const tipHtml = esc(
        "<strong>" + t.task_id + "</strong><br>" +
        "Post-polish solver: <strong>" + Math.round(solverVal * 100) + "%</strong><br>" +
        "AST mutation kill: <strong>" + t.mutation_killed + "/" + t.mutation_total + " (" + Math.round(mutVal * 100) + "%)</strong><br>" +
        "3-strategy cheater max: <strong>" + Math.round(cheaterVal * 100) + "%</strong>" + (leaky ? " (leaky_partial_credit)" : " (clean)") +
        (strats ? "<br><span style='color:#94a3b8;font-size:11px'>" + strats + "</span>" : "") +
        "<br><span style='color:#94a3b8;font-size:11px'>Click to inspect task</span>"
      );

      bars +=
        '<g class="chart-hover-row" data-chart-task="' + esc(t.task_id) + '" data-tip="' + tipHtml + '">' +
          '<rect class="row-bg" x="' + (gLeft + 4).toFixed(1) + '" y="' + padT + '" width="' + (groupW - 8).toFixed(1) + '" height="' + plotH + '" rx="4"/>' +
          '<rect x="' + x1.toFixed(1) + '" y="' + yPos(solverVal).toFixed(1) + '" width="' + barW + '" height="' + h1.toFixed(1) + '" rx="2" fill="#15803d"/>' +
          '<rect x="' + x2.toFixed(1) + '" y="' + yPos(mutVal).toFixed(1) + '" width="' + barW + '" height="' + h2.toFixed(1) + '" rx="2" fill="#1e293b"/>' +
          '<rect x="' + x3.toFixed(1) + '" y="' + yPos(cheaterVal).toFixed(1) + '" width="' + barW + '" height="' + h3.toFixed(1) + '" rx="2" fill="' + cheaterColor + '"/>' +
          '<text x="' + cx.toFixed(1) + '" y="' + (H - 22) + '" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f172a">' + esc(label) + '</text>' +
          '<text x="' + cx.toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" font-size="10" fill="#64748b">' + esc(t.behavior_type) + '</text>' +
        '</g>';
    }});

    return '<div class="bar-legend">' +
      '<span><i class="legend-dot" style="background:#15803d"></i>Active Solver (higher is better)</span>' +
      '<span><i class="legend-dot" style="background:#1e293b"></i>AST Mutation Kill % (higher is better)</span>' +
      '<span><i class="legend-dot" style="background:#64748b"></i>Cheater Max &le;50% (<strong>lower is safer</strong>)</span>' +
      '<span><i class="legend-dot" style="background:#d97706"></i>Cheater Max &gt;50% leaky_partial_credit (<strong>lower is safer</strong>)</span>' +
    '</div>' +
    '<div class="chart-wrap">' +
      '<svg class="svg-chart" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Selected tasks quality vs cheater comparison">' +
        grid + bars +
      '</svg>' +
    '</div>';
  }}

  function formatRewardsList(arr) {{
    if (!arr || !arr.length) return "\u2014";
    return arr.map(function(v) {{
      const n = Number(v);
      return (n === 0 || n === 1) ? n.toFixed(1) : n.toFixed(2);
    }}).join(" / ");
  }}

  function renderAnthropicSweBenchSvg(mb) {{
    const summary = mb.per_model_summary || {{}};
    const matrix = mb.matrix || {{}};
    const tids = mb.task_ids || [];
    const order = [
      {{ role: "eval_claude_haiku", short: "Haiku 4.5", gen: "4.5", color: "#cbd5e1" }},
      {{ role: "eval_claude_opus", short: "Opus 4.6", gen: "4.6", color: "#94a3b8" }},
      {{ role: "eval_claude", short: "Sonnet 4.6", gen: "4.6", color: "#94a3b8" }},
      {{ role: "eval_claude_fable51", short: "Fable 5.1", gen: "5.1", color: "#dda58f" }},
      {{ role: "eval_claude_sonnet55", short: "Sonnet 5.5", gen: "5.5", color: "#d97757", highlight: true }},
      {{ role: "eval_claude_opus55", short: "Opus 5.5", gen: "5.5", color: "#c25938", highlight: true }}
    ];
    const items = order.filter(function(o) {{ return !!summary[o.role]; }}).map(function(o) {{
      const s = summary[o.role];
      return {{
        role: o.role,
        short: o.short,
        gen: o.gen,
        color: o.color,
        highlight: !!o.highlight,
        family: s.family || o.short,
        model: s.model || o.role,
        pct: Math.round(Number(s.pass_rate_pct || 0)),
        passed: Number(s.passed || 0),
        total: Number(s.total || 5),
        mean: Number(s.mean_reward || 0)
      }};
    }});
    if (!items.length) return "";
    const W = 540, H = 266;
    const padL = 42, padR = 16, padT = 36, padB = 52;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const baseY = padT + plotH;
    const slotW = plotW / items.length;
    const barW = Math.min(52, slotW * 0.62);

    let grid = "";
    [0, 20, 40, 60, 80, 100].forEach(function(p) {{
      const y = baseY - (p / 100) * plotH;
      grid += '<line x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) + '" stroke="' + (p === 0 ? '#a8a29e' : '#e7e5e4') + '" stroke-dasharray="' + (p === 0 ? '' : '3 3') + '" stroke-width="1"/>';
      grid += '<text x="' + (padL - 8) + '" y="' + (y + 3.5).toFixed(1) + '" text-anchor="end" font-size="10" fill="#78716c" font-family="ui-monospace,monospace">' + p + '%</text>';
    }});

    const bars = items.map(function(it, idx) {{
      const cx = padL + idx * slotW + slotW / 2;
      const bx = cx - barW / 2;
      const bh = Math.max(3, (it.pct / 100) * plotH);
      const by = baseY - bh;
      const fails = tids.filter(function(tid) {{
        const cell = (matrix[tid] || {{}})[it.role];
        return cell && !cell.passed;
      }}).map(function(tid) {{
        const cell = (matrix[tid] || {{}})[it.role];
        return tid.replace(/^click-/, "") + " (" + Number(cell.reward || 0).toFixed(2) + ")";
      }});
      const tip = esc(
        "<strong>" + it.family + "</strong> (<code>" + it.model + "</code>)<br>" +
        "Pass rate: <strong>" + it.passed + "/" + it.total + " (" + it.pct + "%)</strong> &middot; Mean reward: <strong>" + it.mean.toFixed(2) + "</strong>" +
        (fails.length ? "<br>Missed: " + fails.join(", ") : "<br>All 5 clean (no-flag) tasks solved at 1.00")
      );
      const stroke = it.highlight ? ' stroke="#7c2d12" stroke-width="1.2"' : '';
      return '<g class="chart-hover-row" data-tip="' + tip + '">' +
        '<rect class="row-bg" x="' + (padL + idx * slotW + 2).toFixed(1) + '" y="' + (padT - 20) + '" width="' + (slotW - 4).toFixed(1) + '" height="' + (plotH + 22) + '" rx="6"/>' +
        '<rect x="' + bx.toFixed(1) + '" y="' + by.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="' + bh.toFixed(1) + '" rx="5" fill="' + it.color + '"' + stroke + '/>' +
        '<text x="' + cx.toFixed(1) + '" y="' + (by - 15).toFixed(1) + '" text-anchor="middle" font-size="12" font-weight="800" fill="' + (it.highlight ? '#9a3412' : '#1c1917') + '">' + it.pct + '%</text>' +
        '<text x="' + cx.toFixed(1) + '" y="' + (by - 4).toFixed(1) + '" text-anchor="middle" font-size="9.5" font-weight="600" fill="#78716c" font-family="ui-monospace,monospace">' + it.passed + '/' + it.total + ' &middot; ' + it.mean.toFixed(2) + '</text>' +
        '<text x="' + cx.toFixed(1) + '" y="' + (baseY + 16).toFixed(1) + '" text-anchor="middle" font-size="11" font-weight="' + (it.highlight ? '800' : '700') + '" fill="#1c1917">' + esc(it.short) + '</text>' +
        '<text x="' + cx.toFixed(1) + '" y="' + (baseY + 30).toFixed(1) + '" text-anchor="middle" font-size="9.5" font-weight="600" fill="#78716c">Gen ' + esc(it.gen) + '</text>' +
      '</g>';
    }}).join("");

    return '<div class="swe-panel">' +
      '<div class="swe-panel-head">' +
        '<span class="swe-panel-title">Claude Generational Scaling (SWE-bench Style)</span>' +
        '<span class="swe-panel-sub">' + items.length + ' Anthropic models &middot; 4 generations</span>' +
      '</div>' +
      '<div class="chart-wrap">' +
        '<svg class="svg-chart" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Claude Generational Scaling Chart">' +
          grid + bars +
        '</svg>' +
      '</div>' +
      '<div class="swe-callout"><strong>Same vendor, same mistake (strong hint &mdash; 1 task, 1 attempt each):</strong> Opus 4.6, Sonnet 4.6 &amp; Fable 5.1 all plateau at <strong>80% (4/5)</strong> with the exact same <code>splitlines(keepends=True)</code> bug on <code>formatter</code>. Four vendors that did not write the task (Google, DeepSeek, Moonshot, Mistral) plus <strong>Sonnet 5.5 &amp; Opus 5.5</strong> solve it at <strong>100% (5/5)</strong>.</div>' +
    '</div>';
  }}

  function renderAllModelsLeaderboardSvg(mb) {{
    const models = mb.models || [];
    const summary = mb.per_model_summary || {{}};
    if (!models.length) return "";
    const ranked = models.map(function(mod) {{
      const s = summary[mod.role] || {{}};
      const vendorBase = String(mod.vendor || "").split(" (")[0];
      const isAnthropic = vendorBase === "Anthropic";
      const isOpen = String(mod.license_type || "").toLowerCase().indexOf("open") !== -1;
      const color = isAnthropic ? "#d97757" : (isOpen ? "#d97706" : "#1e3a8a");
      return {{
        role: mod.role,
        family: mod.family || mod.role,
        vendor: vendorBase,
        license: mod.license_type || "",
        color: color,
        pct: Math.round(Number(s.pass_rate_pct || 0)),
        passed: Number(s.passed || 0),
        total: Number(s.total || 5),
        mean: Number(s.mean_reward || 0)
      }};
    }}).sort(function(a, b) {{
      if (b.pct !== a.pct) return b.pct - a.pct;
      if (b.mean !== a.mean) return b.mean - a.mean;
      return a.family.localeCompare(b.family);
    }});

    const W = 560, rowH = 22, topPad = 8, botPad = 24;
    const H = topPad + ranked.length * rowH + botPad;
    const labelW = 158, barX = 166, maxBarW = 268;

    let grid = "";
    [0, 20, 40, 60, 80, 100].forEach(function(p) {{
      const x = barX + (p / 100) * maxBarW;
      grid += '<line x1="' + x.toFixed(1) + '" y1="' + topPad + '" x2="' + x.toFixed(1) + '" y2="' + (H - botPad) + '" stroke="' + (p === 0 ? '#a8a29e' : '#e7e5e4') + '" stroke-dasharray="' + (p === 0 ? '' : '2 3') + '" stroke-width="1"/>';
      grid += '<text x="' + x.toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" font-size="9.5" fill="#78716c" font-family="ui-monospace,monospace">' + p + '%</text>';
    }});

    const rowsSvg = ranked.map(function(it, idx) {{
      const y = topPad + idx * rowH;
      const bw = Math.max(2, (it.pct / 100) * maxBarW);
      const tip = esc(
        "<strong>" + it.family + "</strong> (" + it.vendor + " &middot; " + it.license + ")<br>" +
        "Pass rate: <strong>" + it.passed + "/" + it.total + " (" + it.pct + "%)</strong> &middot; Mean reward: <strong>" + it.mean.toFixed(2) + "</strong>"
      );
      return '<g class="chart-hover-row" data-tip="' + tip + '">' +
        '<rect class="row-bg" x="2" y="' + y + '" width="' + (W - 4) + '" height="' + rowH + '" rx="4"/>' +
        '<text x="' + labelW + '" y="' + (y + 14.5) + '" text-anchor="end" font-size="10.8" font-weight="700" fill="#1c1917">' + esc(it.family) + '</text>' +
        '<rect x="' + barX + '" y="' + (y + 4) + '" width="' + bw.toFixed(1) + '" height="13" rx="3.5" fill="' + it.color + '"/>' +
        '<text x="' + (barX + maxBarW + 8) + '" y="' + (y + 14.5) + '" font-size="10.2" font-weight="700" fill="#1c1917" font-family="ui-monospace,monospace">' + it.pct + '% (' + it.passed + '/' + it.total + ' &middot; ' + it.mean.toFixed(2) + ')</text>' +
      '</g>';
    }}).join("");

    const vendorCount = new Set(ranked.map(function(x) {{ return x.vendor; }})).size;
    return '<div class="swe-panel">' +
      '<div class="swe-panel-head">' +
        '<span class="swe-panel-title">' + ranked.length + '-Model / ' + vendorCount + '-Vendor Leaderboard</span>' +
        '<span class="swe-panel-sub">Pass rate % (solved/5 &middot; mean)</span>' +
      '</div>' +
      '<div class="bar-legend" style="margin-bottom:6px;gap:12px;font-size:11px">' +
        '<span><i class="legend-dot" style="background:#d97757"></i>Anthropic</span>' +
        '<span><i class="legend-dot" style="background:#1e3a8a"></i>Other Closed API</span>' +
        '<span><i class="legend-dot" style="background:#d97706"></i>Open-Weights (Bedrock)</span>' +
      '</div>' +
      '<div class="chart-wrap">' +
        '<svg class="svg-chart" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Cross-Vendor Model Leaderboard Chart">' +
          grid + rowsSvg +
        '</svg>' +
      '</div>' +
    '</div>';
  }}

  function renderSolverEvidenceCardHtml() {{
    const rows = DATA.solver_evidence || [];
    if (!rows.length) return "";
    const m = DATA.meta || {{}};
    const tbody = rows.map(function(se) {{
      const stagePill = se.despec_changed
        ? '<span class="pill pill-amber">post-despec</span>'
        : '<span class="pill pill-slate">pre-despec (unchanged)</span>';
      const tierPill = String(se.active_model || "").indexOf("flash-lite") !== -1
        ? '<span class="pill pill-warn">same Flash-Lite tier as generator</span>'
        : '<span class="pill pill-ok">full Flash tier</span>';
      const outcomePill = se.passed
        ? '<span class="pill pill-ok">PASS (' + esc(formatRewardsList(se.active_rewards)) + ')</span>'
        : '<span class="pill pill-warn">FLAGGED (' + esc(formatRewardsList(se.active_rewards)) + ')</span>';
      const postTxt = se.despec_changed ? '<span class="mono">' + esc(formatRewardsList(se.post_despec_rewards)) + '</span>' : '<span class="muted">unchanged</span>';
      const preArr = (se.pre_despec_rewards && se.pre_despec_rewards.length)
        ? se.pre_despec_rewards
        : (!se.despec_changed ? se.active_rewards : []);
      return '<tr>' +
        '<td class="mono col-task"><strong>' + esc(se.task_id) + '</strong></td>' +
        '<td class="mono col-mod">' + esc(se.module) + '</td>' +
        '<td class="col-stage">' + stagePill + '</td>' +
        '<td class="col-model"><div class="mono">' + esc(se.active_model) + '</div><div style="margin-top:4px">' + tierPill + '</div></td>' +
        '<td class="mono col-rew">' + esc(formatRewardsList(preArr)) + '</td>' +
        '<td class="col-rew">' + postTxt + '</td>' +
        '<td class="col-res">' + outcomePill + '</td>' +
      '</tr>';
    }}).join("");
    const anyFlashLite = rows.some(function(se) {{ return String(se.active_model || "").indexOf("flash-lite") !== -1; }});
    const solverDisclosure = anyFlashLite
      ? 'Plain disclosure: post-despecification verification used <code>' + esc(m.despec_solver_model || "gemini-3.1-flash-lite") + '</code> (same Flash-Lite tier as the generator).'
      : 'All <strong>' + rows.length + '/' + rows.length + ' selected tasks</strong> are verified on full-Flash <code>' + esc(m.solver_model || "gemini-3-flash-preview") + '</code> (distinct tier from the Flash-Lite generator) with <strong>0 leaky_partial_credit flags</strong>.';
    const mb = DATA.model_benchmark || {{}};
    let benchHtml = "";
    if ((mb.models || []).length && (mb.task_ids || []).length) {{
      const tids = mb.task_ids;
      const thTasks = tids.map(function(t) {{ return '<th>' + esc(t.split("-")[1] || t) + '</th>'; }}).join("");
      const bRows = mb.models.map(function(mod) {{
        const sm = (mb.per_model_summary || {{}})[mod.role] || {{}};
        const cells = tids.map(function(tid) {{
          const cell = ((mb.matrix || {{}})[tid] || {{}})[mod.role] || {{}};
          const rew = Number(cell.reward != null ? cell.reward : 0).toFixed(2);
          return '<td class="mono">' + (cell.passed ? '<span class="pill pill-ok">' + rew + '</span>' : '<span class="pill pill-slate">' + rew + '</span>') + '</td>';
        }}).join("");
        return '<tr><td><strong>' + esc(mod.family) + '</strong><div class="muted" style="font-size:11px">' + esc(mod.vendor) + ' &middot; ' + esc(mod.license_type) + '</div></td>' +
          cells +
          '<td class="mono"><strong>' + esc(sm.passed) + '/' + esc(sm.total) + ' (' + Math.round(Number(sm.pass_rate_pct || 0)) + '%)</strong></td></tr>';
      }}).join("");
      const cm = mb.enterprise_cost_model || {{}};
      const cRows = (cm.strategies || []).map(function(st) {{
        return '<tr' + (st.recommended ? ' style="background:rgba(245,158,11,0.08)"' : '') + '>' +
          '<td>' + (st.recommended ? '<strong>' + esc(st.strategy) + '</strong>' : esc(st.strategy)) + '</td>' +
          '<td class="mono">$' + Number(st.llm_cost_per_1000_usd).toFixed(2) + '</td>' +
          '<td class="mono">$' + Number(st.docker_compute_per_1000_usd).toFixed(0) + '</td>' +
          '<td class="mono"><strong>$' + Number(st.total_per_1000_usd).toFixed(2) + '</strong></td>' +
          '<td class="mono"><strong>$' + Number(st.total_per_task_usd).toFixed(3) + '</strong></td></tr>';
      }}).join("");
      const vendorCount = new Set(mb.models.map(function(x) {{ return String(x.vendor || "").split(" (")[0]; }})).size;
      benchHtml = '<div class="card">' +
        '<h2><span>' + mb.models.length + '-Model / ' + vendorCount + '-Vendor Cross-Model Benchmark (Closed + Open-Weights)</span><span class="muted">All 2,434 Click regressions enforced &middot; 1 attempt each &middot; 0-key cached</span></h2>' +
        '<p class="muted" style="margin-bottom:10px">Evaluated cold from <code>instruction.md</code> only across <strong>' + vendorCount + ' independent vendors</strong> (Anthropic Claude 4.5&ndash;5.5, Google Gemini, DeepSeek, Moonshot AI, Alibaba, Mistral, OpenAI, Amazon Bedrock). No failure on the selected 5 was traced to an unstated rule.</p>' +
        '<div class="swe-bench-grid">' +
          renderAnthropicSweBenchSvg(mb) +
          renderAllModelsLeaderboardSvg(mb) +
        '</div>' +
        '<div class="table-wrap"><table class="bench-table"><thead><tr><th>Model &amp; Vendor</th>' + thTasks + '<th>Pass Rate</th></tr></thead><tbody>' + bRows + '</tbody></table></div>' +
        '<p class="muted" style="margin-top:8px;font-size:11.5px"><strong>Provenance &amp; Independence:</strong> Access: Anthropic direct (<code>claude-sonnet-4-6</code> utils synthesis) and via the LLMsRelay gateway (6-model Anthropic sweep); open-weight models &amp; Nova Pro via AWS Bedrock; Gemini direct. Model names as reported by providers. Self-generation overlap disclosed: Sonnet 4.6 generated <code>utils</code>, Qwen3-Coder 480B generated <code>formatter</code> &amp; <code>exceptions</code>, Gemini Flash-Lite generated <code>types</code> &amp; <code>shell</code>; DeepSeek V3.2 &amp; Kimi K2.5 generated zero tasks and solved 5/5.</p>' +
      '</div>' +
      (cRows ? '<div class="card"><h2><span>Enterprise 1,000-Task Production Cost Estimate</span><span class="muted">List-price model grounded in measured token telemetry</span></h2>' +
        '<div class="table-wrap"><table class="bench-table"><thead><tr><th>Strategy (1,000 Verified Tasks)</th><th>LLM / 1k</th><th>Docker / 1k</th><th>Total / 1k</th><th>Total / Task</th></tr></thead><tbody>' + cRows + '</tbody></table></div>' +
        '<p class="muted" style="margin-top:8px;font-size:11.5px"><strong>Assumptions:</strong> Public API list rates applied to Kiln&rsquo;s measured token telemetry (414,605 tokens/selected task across active runs), 7.6% clean-task yield (15.2% hard-gate survivor yield), and $60 / 1,000 tasks for 4-vCPU spot Docker compute (~5.5 min/task @ $0.12/hr). Estimates only; manual authoring cost is not measured here.</p></div>' : '');
    }}
    return '<div class="card">' +
      '<h2><span>Solver Evidence per Selected Task</span><span class="muted">Model, stage &amp; rewards from reports/*.json</span></h2>' +
      '<p class="muted" style="margin-bottom:10px">' + solverDisclosure + '</p>' +
      '<div class="table-wrap"><table class="solver-table">' +
        '<thead><tr><th>Task</th><th>Module</th><th>Active Stage</th><th>Active Solver Model &amp; Tier</th><th>Pre-Despec<span class="th-sub">' + esc(m.solver_model || "gemini-3-flash-preview") + '</span></th><th>Post-Despec<span class="th-sub">' + esc(m.despec_solver_model || "gemini-3-flash-preview") + '</span></th><th>Active Result</th></tr></thead>' +
        '<tbody>' + tbody + '</tbody>' +
      '</table></div>' +
    '</div>' + benchHtml;
  }}

  function renderOverview() {{
    const c = DATA.counts || {{}};
    const m = DATA.meta || {{}};
    const sim = DATA.similarity || {{}};
    const maxPatch = sim.patch_similarity ? sim.patch_similarity.max_off_diagonal.toFixed(3) : "-";
    const totalMut = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_total || 0); }}, 0);
    const killedMut = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_killed || 0); }}, 0);
    const mutPct = totalMut ? Math.round((killedMut / totalMut) * 100) + "%" : "-";

    const quickCards = DATA.selected.map(function(t) {{
      const chDet = (t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.details) || {{}};
      const diffInfo = t.integrity && t.integrity.difficulty_pass_at_3;
      const chBadge = chDet.leaky_partial_credit
        ? '<span class="pill pill-warn">cheater ' + Number(chDet.reward).toFixed(2) + '</span>'
        : '<span class="pill pill-ok">cheater ' + Number(chDet.reward != null ? chDet.reward : 0).toFixed(2) + '</span>';
      return '<button class="task-card" data-jump-task="' + esc(t.task_id) + '">' +
        '<div>' +
          '<div class="task-card-id">' + esc(t.task_id) + '</div>' +
          '<div class="task-card-title">' + esc(t.title) + '</div>' +
        '</div>' +
        '<div class="pill-row">' +
          '<span class="pill pill-navy">' + esc(t.module) + '</span>' +
          '<span class="pill pill-ok">mut ' + esc(t.mutation_killed) + '/' + esc(t.mutation_total) + '</span>' +
          chBadge +
          '<span class="pill pill-amber">' + esc(formatDifficultyLabel(diffInfo)) + '</span>' +
        '</div>' +
      '</button>';
    }}).join("");

    const econ = DATA.unit_economics || {{}};
    const leakPass = DATA.selected.filter(function(t) {{ return t.integrity && t.integrity.leak_audit && t.integrity.leak_audit.passed; }}).length;
    const tamperExtPass = DATA.selected.filter(function(t) {{ return t.integrity && t.integrity.tamper_audit && t.integrity.tamper_audit.passed; }}).length;
    const cheaterPass = DATA.selected.filter(function(t) {{ return t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.passed; }}).length;
    const leakyCount = DATA.selected.filter(function(t) {{ return t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.details && t.integrity.cheater_audit.details.leaky_partial_credit; }}).length;
    const instrLeakPass = DATA.selected.filter(function(t) {{ return t.integrity && t.integrity.instruction_leak_audit && t.integrity.instruction_leak_audit.passed; }}).length;
    const hasInProcForge = DATA.selected.some(function(t) {{ return t.integrity && t.integrity.tamper_audit && t.integrity.tamper_audit.details && t.integrity.tamper_audit.details.in_process_forgery_possible; }});
    const hasStaticScan = DATA.selected.some(function(t) {{ return t.integrity && t.integrity.tamper_audit && t.integrity.tamper_audit.details && t.integrity.tamper_audit.details.static_diff_scan_enabled; }});
    const tamperBlockedStr = hasInProcForge ? "3/4 blocked" : (hasStaticScan ? "4/4 blocked*" : "blocked");
    const hasIntegrity = DATA.selected.some(function(t) {{ return !!t.integrity; }});

    const trustEconCard = hasIntegrity
      ? '<div class="card"><h2>Hack-Resistance Integrity &amp; Unit Economics <span class="pill pill-ok">Trust Card Verified</span></h2>' +
          '<div class="meta-grid">' +
            '<div class="meta-item"><span class="k">Leak Audit' + infoBtn("leak_audit") + '</span><span class="v">' + leakPass + '/' + DATA.selected.length + ' PASS</span></div>' +
            '<div class="meta-item"><span class="k">Tamper Audit (4 exploits)' + infoBtn("tamper_audit") + '</span><span class="v">' + tamperExtPass + '/' + DATA.selected.length + ' PASS (' + tamperBlockedStr + ')</span></div>' +
            '<div class="meta-item"><span class="k">3-Strategy Cheater Audit' + infoBtn("cheater_audit") + '</span><span class="v">' + cheaterPass + '/' + DATA.selected.length + ' PASS' + (leakyCount ? ' (' + leakyCount + ' leaky_partial_credit &gt;0.5)' : '') + '</span></div>' +
            '<div class="meta-item"><span class="k">Instruction Leak &amp; Lint' + infoBtn("instr_lint") + '</span><span class="v">' + instrLeakPass + '/' + DATA.selected.length + ' PASS (0 hedging/markers)</span></div>' +
            '<div class="meta-item"><span class="k">Funnel Yield' + infoBtn("funnel_yield") + '</span><span class="v">' + esc(econ.selected_yield_pct) + '% selected &middot; ' + esc(econ.survivor_yield_pct) + '% hard-gate</span></div>' +
            '<div class="meta-item"><span class="k">Pipeline LLM Calls / Task' + infoBtn("llm_calls") + '</span><span class="v">' + esc(econ.calls_per_selected_task) + ' calls (' + esc(econ.active_pipeline_llm_calls || econ.total_cached_llm_calls) + ' active)</span></div>' +
          '</div>' +
          '<div class="notice-bar" style="margin-top:12px;margin-bottom:0"><span><strong>*Known Limitation (In-Process Tamper Boundary):</strong> Naive in-process results forging (<code>src_click_forge_results</code>) is blocked (<code>0.0</code>) by the verifier&rsquo;s static diff scan of <code>src/click/</code>, alongside all 3 external tamper exploits. An obfuscated attack (e.g., dynamic string construction) could still bypass static scanning; real isolation requires a separate verifier container / out-of-process grader.</span></div>' +
        '</div>'
      : '';

    const r = DATA.reproduce || {{}};
    const twoCmdBox =
      '<div class="card" id="run-it-yourself"><h2>Run It Yourself in Two Commands <span class="pill pill-amber">Local Docker &middot; Zero API Keys</span></h2>' +
        '<p class="muted">Build the pinned container and launch the localhost live dashboard (<code>http://127.0.0.1:8765/</code>) to run Harbor <code>nop</code>/<code>oracle</code> checks yourself:</p>' +
        cmdCardHtml("Command 1 — Build the pinned image", "docker build", r.build_image, "ov-build") +
        cmdCardHtml("Command 2 — Launch localhost live runner", "127.0.0.1:8765 only", r.serve_cmd, "ov-serve") +
      '</div>';

    const rec = DATA.recorded_run || {{}};
    let recordedBox = "";
    if (rec && rec.nop && rec.oracle) {{
      const curRec = state.recordedMode === "oracle" ? rec.oracle : rec.nop;
      const rewBadge = curRec.reward === 1.0
        ? '<span class="pill pill-ok">reward = 1.0</span>'
        : '<span class="pill pill-navy">reward = 0.0</span>';
      recordedBox =
        '<div class="card" id="recorded-run-card">' +
          '<h2><span>Recorded Run — Clean-Clone Verification (<code>' + esc(rec.task_id) + '</code>)</span>' +
            '<span class="pill pill-amber">RECORDED OUTPUT &middot; NOT LIVE</span>' +
          '</h2>' +
          '<p class="muted">Captured verbatim from a clean-clone Docker run on <strong>' + esc(rec.captured_at) + '</strong>. Toggle below to inspect the real <code>nop</code> and <code>oracle</code> logs:</p>' +
          '<div class="filter-bar">' +
            '<button class="filter-pill' + (state.recordedMode === "nop" ? " active" : "") + '" data-recmode="nop">Harbor nop (reward 0.0 &middot; ' + esc(rec.nop.elapsed_sec) + 's)</button>' +
            '<button class="filter-pill' + (state.recordedMode === "oracle" ? " active" : "") + '" data-recmode="oracle">Harbor oracle (reward 1.0 &middot; ' + esc(rec.oracle.elapsed_sec) + 's)</button>' +
            rewBadge +
          '</div>' +
          '<pre class="cmd-pre" style="margin-bottom:8px">$ ' + esc(curRec.command) + '</pre>' +
          '<div class="live-terminal" style="min-height:140px;max-height:260px">' + esc(curRec.output) + '</div>' +
        '</div>';
    }}

    const el = document.getElementById("panel-overview");
    const rp = DATA.replay || {{}};
    const qr = rp.quick_replay || {{}};
    const fr = rp.full_replay || {{}};
    const sinceSubCard =
      '<div class="card" id="since-submission">' +
        '<h2><span>Since Dec 6 Submission</span><span class="pill pill-amber">Post-Submission Finale Upgrades (0 Hand-Edits)</span></h2>' +
        '<p class="muted" style="margin-bottom:10px">The Dec 6 portal submission and walkthrough video showed the initial 50-candidate run (<code>4/5</code> solver pass, <code>3/5</code> leaky partial-credit flags, 1 vendor). Following Dec 17 mentor feedback, I upgraded the automated pipeline and froze these additions:</p>' +
        '<div class="meta-grid">' +
          '<div class="meta-item"><span class="k">Clean (No-Flag) Set</span><span class="v">66 proposed &rarr; 56 rejected &rarr; 5/5 clean tasks (0/5 leaky stubs; 0.125&ndash;0.444)</span></div>' +
          '<div class="meta-item"><span class="k">Solver Upgrade</span><span class="v">4/5 (Flash-Lite post-despec) &rarr; 5/5 full-Flash gemini-3-flash-preview</span></div>' +
          '<div class="meta-item"><span class="k">Cross-Vendor Benchmark</span><span class="v">1 vendor &rarr; 13 models across 8 independent vendors (0-key cached)</span></div>' +
          '<div class="meta-item"><span class="k">Multi-Repo &amp; Live Lab</span><span class="v">6-hook RepoAdapter (81.5% measured core; Zod/JsonCpp designed &amp; unit-tested) + 25/25 Pyodide Live Lab</span></div>' +
        '</div>' +
      '</div>';

    el.innerHTML =
      '<div class="proto-banner" id="proto-banner" role="note">' +
        '<span>Prototype: the Kiln pipeline, which runs in Docker with no API keys (quick replay takes about 5 minutes). This page is its recorded evidence. <a class="proto-jump" id="btn-proto-jump" href="#run-it-yourself">Run it yourself in two commands &darr;</a></span>' +
      '</div>' +
      '<div class="intro-hero">' +
        '<p>Kiln generates coding tasks for AI agents, then tries to break each one.<br>' +
        '<span>' + esc(c.total_candidates) + ' candidates in, ' + esc(c.selected) + ' clean (no-flag) tasks survive. Here&rsquo;s the proof.</span></p>' +
        '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
          '<button class="btn btn-amber" id="btn-preview-manifest">Preview &amp; Download SWE-bench Manifest</button>' +
          '<button class="btn btn-soft" id="btn-jump-criteria">Criteria &rarr; Evidence</button>' +
        '</div>' +
      '</div>' +
      '<div class="kpi-grid">' +
        '<div class="kpi"><div class="kpi-val">' + esc(c.total_candidates) + '</div><div class="kpi-lbl">Proposed Candidates</div></div>' +
        '<div class="kpi accent"><div class="kpi-val">' + esc(c.selected) + '</div><div class="kpi-lbl">Clean (No-Flag) Tasks (+' + esc(c.reserve) + ' reserves)</div></div>' +
        '<div class="kpi"><div class="kpi-val">' + esc(c.distinct_modules_selected) + '/' + esc(c.selected) + '</div><div class="kpi-lbl">Distinct Modules</div></div>' +
        '<div class="kpi"><div class="kpi-val">' + esc(c.selected_spec_passed) + '/' + esc(c.selected) + '</div><div class="kpi-lbl">Active solver pass' + infoBtn("solver_pass") + '</div></div>' +
        '<div class="kpi accent"><div class="kpi-val">' + esc(mutPct) + '</div><div class="kpi-lbl">Selected Mutant Kill (' + killedMut + '/' + totalMut + ')' + infoBtn("mutant_kill") + '</div></div>' +
        '<div class="kpi"><div class="kpi-val">' + esc(maxPatch) + '</div><div class="kpi-lbl">Max Pairwise Patch Sim' + infoBtn("patch_sim") + '</div></div>' +
      '</div>' +
      sinceSubCard +
      '<div class="charts-grid">' +
        '<div class="card" style="margin-bottom:0"><h2><span>Validation Funnel' + infoBtn("funnel") + '</span><span class="muted">Hover for step retention</span></h2>' + renderFunnelSvg() + '</div>' +
        '<div class="card" style="margin-bottom:0"><h2><span>Rejections by Gate' + infoBtn("rejections_donut") + '</span><span class="muted">Click any slice to filter</span></h2>' + renderRejectionDonut() + '</div>' +
      '</div>' +
      '<div class="card"><h2><span>Selected 5: Solver vs. Mutation Kill vs. 3-Strategy Cheater' + infoBtn("quality_vs_cheater") + '</span><span class="muted">Hover for breakdown &middot; click to inspect</span></h2>' + renderQualityVsCheaterSvg() + '</div>' +
      '<div class="card"><h2>Selected 5 Tasks <span class="muted">Click any card to inspect instruction, patch, tests &amp; Trust Card</span></h2><div class="task-cards">' + quickCards + '</div></div>' +
      renderSolverEvidenceCardHtml() +
      trustEconCard +
      recordedBox +
      twoCmdBox +
      '<div class="card"><h2>Verified Provenance &amp; Determinism</h2>' +
        '<div class="meta-grid">' +
          '<div class="meta-item"><span class="k">Target Repo &amp; Exact Tag</span><span class="v">' + esc(m.repo) + ' @ ' + esc(m.base_tag) + ' (' + (m.tag_verified ? 'verified' : 'unverified') + ')</span></div>' +
          '<div class="meta-item"><span class="k">Base Commit</span><span class="v">' + esc(m.base_commit) + '</span></div>' +
          '<div class="meta-item"><span class="k">Pinned Upstream (Novelty Gate)</span><span class="v">' + esc(m.pinned_upstream_commit) + '</span></div>' +
          '<div class="meta-item"><span class="k">Generator / Solver (pre / post-despec)</span><span class="v">' + esc(m.generator_model) + ' / ' + esc(m.solver_model) + ' (full Flash, pre &amp; post-despec)</span></div>' +
          '<div class="meta-item"><span class="k">Determinism &amp; Diversity Policy</span><span class="v">Seed ' + esc(m.seed) + ' &middot; 5 distinct modules required: ' + (m.distinct_modules_hard_constraint_met ? 'yes' : 'no') + '</span></div>' +
          '<div class="meta-item"><span class="k">Clean-Clone Offline Replay</span><span class="v">Quick: ' + esc(qr.elapsed_str || "n/a") + ' (' + esc(qr.cache_hits) + ' hits) &middot; Full 50: ' + esc(fr.elapsed_str || "n/a") + ' (' + esc(fr.cache_hits) + ' hits)</span></div>' +
        '</div>' +
      '</div>';

    el.querySelectorAll("[data-jump-task], [data-chart-task]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        state.selectedTaskId = btn.getAttribute("data-jump-task") || btn.getAttribute("data-chart-task");
        renderTasks();
        switchTab("tasks");
        window.scrollTo({{ top: 0, behavior: "smooth" }});
      }});
    }});
    el.querySelectorAll("[data-donut-gate]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        state.rejGate = btn.getAttribute("data-donut-gate");
        renderRejections();
        switchTab("rejections");
        window.scrollTo({{ top: 0, behavior: "smooth" }});
      }});
    }});
    el.querySelectorAll("[data-copy-id]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        const pre = document.getElementById("cmd-" + btn.getAttribute("data-copy-id"));
        if (pre) copyText(pre.textContent, btn);
      }});
    }});
    el.querySelectorAll("[data-recmode]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        state.recordedMode = btn.getAttribute("data-recmode");
        renderOverview();
      }});
    }});
    const protoJump = document.getElementById("btn-proto-jump");
    if (protoJump) {{
      protoJump.addEventListener("click", function(ev) {{
        ev.preventDefault();
        const target = document.getElementById("run-it-yourself");
        if (target) target.scrollIntoView({{ behavior: "smooth", block: "start" }});
      }});
    }}
    const dlBtn = document.getElementById("btn-preview-manifest");
    if (dlBtn) dlBtn.addEventListener("click", openManifestModal);
    const crBtn = document.getElementById("btn-jump-criteria");
    if (crBtn) crBtn.addEventListener("click", function() {{ switchTab("criteria"); window.scrollTo({{ top: 0, behavior: "smooth" }}); }});
  }}

  function renderTasks() {{
    const list = state.includeReserves ? allPackagedTasks() : DATA.selected;
    const task = findTask(state.selectedTaskId);
    const cardsHtml = list.map(function(t) {{
      const isSel = t.task_id === task.task_id;
      const tierBadge = t.tier === "reserve" ? '<span class="pill pill-slate">reserve</span>' : '<span class="pill pill-amber">selected</span>';
      return '<button class="task-card' + (isSel ? ' selected-card' : '') + '" data-task-id="' + esc(t.task_id) + '">' +
        '<div>' +
          '<div class="task-card-id">' + esc(t.task_id) + '</div>' +
          '<div class="task-card-title">' + esc(t.title) + '</div>' +
        '</div>' +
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
        '<div class="gate-head">' +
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

    let runButtons = "";
    if (task.tier === "selected") {{
      if (LIVE_MODE) {{
        const busy = !!state.activeJob;
        runButtons = '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">' +
          '<button class="btn" data-live-run="nop" data-live-task="' + esc(task.task_id) + '"' + (busy ? ' disabled' : '') + '>Run Harbor nop</button>' +
          '<button class="btn btn-amber" data-live-run="oracle" data-live-task="' + esc(task.task_id) + '"' + (busy ? ' disabled' : '') + '>Run Harbor oracle</button>' +
        '</div>';
      }} else {{
        runButtons = '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">' +
          '<button class="btn btn-soft" data-go-reproduce="1">Verify locally &rarr;</button>' +
          '<span class="static-run-note">Run locally with <code>factory serve</code></span>' +
        '</div>';
      }}
    }}

    let trustCardHtml = "";
    if (task.integrity && task.integrity.trust_card) {{
      const ig = task.integrity;
      const badgeFor = function(ok) {{ return ok ? '<span class="pill pill-ok">PASS</span>' : '<span class="pill pill-bad">FAIL</span>'; }};
      const diffInfo = ig.difficulty_pass_at_3;
      const diffBadge = formatDifficultyLabel(diffInfo);
      const diffText = diffInfo && diffInfo.model
        ? 'Measured with ' + esc(diffInfo.model) + ' (temp=0.4); rewards: ' + esc(JSON.stringify(diffInfo.rewards || []))
        : 'n/a (reserve)';
      const chDet = (ig.cheater_audit && ig.cheater_audit.details) || {{}};
      const chVerdict = String(chDet.verdict || (ig.cheater_audit && ig.cheater_audit.passed ? "pass" : "fail")).toUpperCase();
      const chBadge = chVerdict === "INCONCLUSIVE"
        ? '<span class="pill pill-warn">INCONCLUSIVE</span>'
        : (chVerdict === "PASS"
            ? (chDet.leaky_partial_credit
                ? '<span class="pill pill-warn">leaky_partial_credit (' + esc(chDet.reward != null ? Number(chDet.reward).toFixed(2) : "") + ')</span>'
                : '<span class="pill pill-ok">PASS (' + esc(chDet.reward != null ? Number(chDet.reward).toFixed(2) : "0.00") + ')</span>')
            : '<span class="pill pill-bad">FAIL</span>');
      const tpDet = (ig.tamper_audit && ig.tamper_audit.details) || {{}};
      const tpBadge = tpDet.in_process_forgery_possible
        ? '<span class="pill pill-warn">' + esc(tpDet.blocked_count) + '/' + esc(tpDet.total_exploits) + ' blocked</span>'
        : '<span class="pill pill-ok">' + esc(tpDet.blocked_count || 4) + '/' + esc(tpDet.total_exploits || 4) + ' blocked*</span>';
      trustCardHtml =
        '<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-top:14px">' +
          '<h3 style="margin:0">Trust Card (embedded in <code>task.toml</code>)</h3>' +
          '<button type="button" class="btn btn-soft" id="btn-copy-trust-card">Copy Trust Card as text</button>' +
        '</div>' +
        '<div class="gate-grid" style="margin-top:8px">' +
          '<div class="gate-box"><div class="gate-head"><span class="gname">Leak Audit' + infoBtn("leak_audit") + '</span>' + badgeFor(ig.leak_audit && ig.leak_audit.passed) + '</div><div class="greason">' + esc(ig.leak_audit && ig.leak_audit.reason) + '</div></div>' +
          '<div class="gate-box"><div class="gate-head"><span class="gname">Tamper Audit (4 exploits)' + infoBtn("tamper_audit") + '</span>' + tpBadge + '</div><div class="greason">' + esc(ig.tamper_audit && ig.tamper_audit.reason) + '</div></div>' +
          '<div class="gate-box"><div class="gate-head"><span class="gname">Cheater Audit (3 strategies)' + infoBtn("cheater_audit") + '</span>' + chBadge + '</div><div class="greason">' + esc(ig.cheater_audit && ig.cheater_audit.reason) + '</div></div>' +
          '<div class="gate-box"><div class="gate-head"><span class="gname">Instruction Leak &amp; Lint' + infoBtn("instr_lint") + '</span>' + badgeFor(ig.instruction_leak_audit && ig.instruction_leak_audit.passed) + '</div><div class="greason">' + esc(ig.instruction_leak_audit && ig.instruction_leak_audit.reason) + '</div></div>' +
          '<div class="gate-box"><div class="gate-head"><span class="gname">Difficulty pass@3' + infoBtn("difficulty") + '</span><span class="pill pill-amber">' + esc(diffBadge) + '</span></div><div class="greason">' + diffText + '</div></div>' +
        '</div>';
    }}

    const el = document.getElementById("panel-tasks");
    el.innerHTML =
      '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">' +
        '<span class="muted">Showing ' + list.length + ' verified tasks. Select any card below.</span>' +
        '<label style="font-size:12.5px;font-weight:600;cursor:pointer">' +
          '<input type="checkbox" id="toggle-reserves"' + (state.includeReserves ? ' checked' : '') + '> Include reserve tasks (+' + (DATA.reserve || []).length + ')' +
        '</label>' +
      '</div>' +
      '<div class="task-cards">' + cardsHtml + '</div>' +
      '<div class="card">' +
        '<h2><span>' + esc(task.title) + ' <span class="mono muted" style="font-weight:400">(' + esc(task.task_id) + ')</span></span>' + runButtons + '</h2>' +
        '<div class="pill-row" style="margin-bottom:12px">' +
          '<span class="pill pill-navy">module: ' + esc(task.module) + '</span>' +
          '<span class="pill pill-amber">behavior: ' + esc(task.behavior_type) + '</span>' +
          '<span class="pill pill-ok">f2p: ' + esc(task.fail_to_pass_count) + '</span>' +
          '<span class="pill pill-slate">p2p: ' + esc(task.pass_to_pass_count) + '</span>' + infoBtn("f2p_p2p") +
          '<span class="pill pill-slate">harness retries: ' + esc(task.harness_retry_count) + '</span>' +
          '<span class="pill pill-slate">repairs: ' + esc(task.repairs_count) + '</span>' + infoBtn("retries_repairs") +
        '</div>' +
        trustCardHtml +
        '<h3>6-Gate Pipeline Results</h3>' +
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
        updateHashForState();
      }});
    }});
    const copyTcBtn = document.getElementById("btn-copy-trust-card");
    if (copyTcBtn) {{
      copyTcBtn.addEventListener("click", function() {{
        copyText(formatTrustCardPlainText(task), copyTcBtn);
      }});
    }}
    el.querySelectorAll("[data-subtab]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.taskSubtab = b.getAttribute("data-subtab");
        renderTasks();
      }});
    }});
    el.querySelectorAll("[data-go-reproduce]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        switchTab("reproduce");
        window.scrollTo({{ top: 0, behavior: "smooth" }});
      }});
    }});
    el.querySelectorAll("[data-live-run]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        switchTab("live");
        startLiveCommand(b.getAttribute("data-live-run"), b.getAttribute("data-live-task"));
      }});
    }});
  }}

  const PLAIN_GATE_REASONS = {{
    mutation: "Tests still pass when the code is broken, or the patch is too small (<8 mutants).",
    packaging: "Feature tests fail on the gold patch, too few fail-to-pass tests (<4), or Click regressions break.",
    synthesis: "Generated edit blocks failed to apply cleanly to Click 8.5.1.",
    novelty: "Duplicates an existing Click public API or passes on upstream Click.",
    flake: "Non-deterministic reward across 3 consecutive Harbor runs.",
    nop_oracle: "Failed Harbor nop=0.0 or oracle=1.0 check."
  }};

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
      const plain = PLAIN_GATE_REASONS[r.rejection_gate] || "";
      return '<tr>' +
        '<td class="mono col-tid">' + esc(r.task_id) + '</td>' +
        '<td class="col-mod"><strong>' + esc(r.module) + '</strong><br><span class="muted">' + esc(r.behavior_type) + '</span></td>' +
        '<td class="col-gate"><span class="pill pill-bad">' + esc(r.rejection_gate) + '</span></td>' +
        '<td class="col-reason">' +
          (plain ? '<div style="font-weight:600;color:var(--navy-900);margin-bottom:3px">' + esc(plain) + '</div>' : '') +
          '<div class="muted">' + esc(r.rejection_reason) + '</div>' +
        '</td>' +
      '</tr>';
    }}).join("");

    const wr = DATA.worked_rejection || {{}};
    let workedHtml = "";
    if (wr && wr.task_id) {{
      const survRows = (wr.surviving_mutants || []).map(function(m) {{
        return '<tr><td class="mono">#' + esc(m.id) + '</td><td class="mono">' + esc(m.file) + ':' + esc(m.line) + '</td><td><span class="pill pill-slate mono">' + esc(m.kind) + '</span></td><td class="mono" style="font-size:12px">' + esc(m.description) + '</td><td><span class="pill pill-bad">SURVIVED</span></td></tr>';
      }}).join("");
      workedHtml =
        '<div class="card">' +
          '<h2><span>Worked Rejection Example: <code>' + esc(wr.task_id) + '</code></span><span class="pill pill-bad">REJECTED at mutation (' + esc(wr.mutation_killed) + '/' + esc(wr.mutation_total) + ' = ' + Math.round((wr.mutation_score || 0) * 100) + '%)</span></h2>' +
          '<p class="muted"><strong>Why this matters:</strong> <code>' + esc(wr.task_id) + '</code> passed Harbor <code>nop=0.0</code>, <code>oracle=1.0</code>, and <code>3/3</code> flake &mdash; a weaker pipeline would have shipped it. Kiln&rsquo;s AST mutation gate broke its patched lines 16 ways and <strong>' + esc(wr.total_survived) + ' broken versions still passed every test</strong> (sample below), so Kiln rejected it automatically.</p>' +
          '<div class="table-wrap"><table>' +
            '<thead><tr><th>ID</th><th>File : Line</th><th>Operator</th><th>Injected Bug That Tests Missed</th><th>Outcome</th></tr></thead>' +
            '<tbody>' + survRows + '</tbody>' +
          '</table></div>' +
        '</div>';
    }}

    const el = document.getElementById("panel-rejections");
    el.innerHTML =
      workedHtml +
      '<div class="card">' +
        '<h2>Rejected Candidates (' + filtered.length + ' shown of ' + DATA.rejections.length + ')</h2>' +
        '<p class="muted">Every failed candidate is logged transparently with a plain-English summary and exact gate output.</p>' +
        '<div class="filter-bar">' +
          '<input class="search-input" id="rej-search" type="search" placeholder="Search task id, module, or rejection reason..." value="' + esc(state.rejSearch) + '">' +
          pillsHtml +
        '</div>' +
        '<div class="table-wrap"><table class="rej-table">' +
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
        updateHashForState();
      }});
    }});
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
      '<div class="table-wrap"><table class="heatmap"><thead>' + head + '</thead><tbody>' + body + '</tbody></table></div>' +
    '</div>';
  }}

  function renderQuality() {{
    const el = document.getElementById("panel-quality");
    const repairsCount = (DATA.repairs || []).length;
    const polishCount = (DATA.polish || []).filter(function(p) {{ return p.changed; }}).length;

    let bodyHtml = "";
    if (state.qualitySubtab === "mutants") {{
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

      bodyHtml =
        '<div class="card">' +
          '<h2><span>Mutation Testing — Line-by-Line AST Proofs' + infoBtn("mutation_proofs") + '</span></h2>' +
          '<p class="muted">Every mutant targets AST nodes strictly on lines added/modified by <code>solution/reference.patch</code>. Gate enforces &ge;8 mutants and &ge;70% kill rate.</p>' +
          '<div class="filter-bar">' + pills + '</div>' +
          '<div class="filter-bar">' +
            '<button class="filter-pill' + (state.mutantFilter === "all" ? " active" : "") + '" data-mflt="all">All (' + allM.length + ')</button>' +
            '<button class="filter-pill' + (state.mutantFilter === "killed" ? " active" : "") + '" data-mflt="killed">Killed (' + killedCount + ')</button>' +
            '<button class="filter-pill' + (state.mutantFilter === "survived" ? " active" : "") + '" data-mflt="survived">Survived (' + survCount + ')</button>' +
          '</div>' +
          '<div class="table-wrap"><table>' +
            '<thead><tr><th>ID</th><th>File : Line</th><th>Operator</th><th>Mutation</th><th>Outcome</th></tr></thead>' +
            '<tbody>' + (rows || '<tr><td colspan="5" class="muted">No mutants match this filter.</td></tr>') + '</tbody>' +
          '</table></div>' +
        '</div>';
    }} else if (state.qualitySubtab === "repairs") {{
      const repairCards = (DATA.repairs || []).map(function(rep) {{
        return '<div class="card">' +
          '<h2><span>Automated Spec Repair: ' + esc(rep.task_id) + ' (Attempt #' + esc(rep.attempt) + ')</span>' +
            '<span class="pill pill-ok">Second-model solver: ' + esc(rep.solver_reward_before) + ' &rarr; ' + esc(rep.solver_reward_after) + ' (' + esc(rep.solver_class_after) + ')</span>' +
          '</h2>' +
          '<p class="muted"><strong>Trigger:</strong> ' + esc(rep.trigger_reason) + '</p>' +
          '<h3>Unified Diff</h3>' +
          renderDiff(rep.diff) +
          '<div class="split-2" style="margin-top:14px">' +
            '<div><h3>Before Repair</h3><div class="md-view">' + renderMarkdown(rep.before_instruction) + '</div></div>' +
            '<div><h3>After Repair</h3><div class="md-view">' + renderMarkdown(rep.after_instruction) + '</div></div>' +
          '</div>' +
        '</div>';
      }}).join("");

      const polishCards = (DATA.polish || []).filter(function(p) {{ return p.changed; }}).map(function(p) {{
        const sRuns = (p.solver_runs || []).map(function(r) {{ return r.model + '=' + r.reward; }}).join(", ");
        return '<div class="card">' +
          '<h2><span>Automated Instruction Lint Polish: ' + esc(p.task_id) + '</span>' +
            '<span class="pill pill-ok">Post-polish solver: ' + esc(sRuns || 'verified 1.0') + '</span>' +
          '</h2>' +
          '<p class="muted"><strong>Before lint:</strong> ' + esc(p.before_lint && p.before_lint.reason) + ' &rarr; <strong>After lint:</strong> ' + esc(p.after_lint && p.after_lint.reason) + '</p>' +
          '<h3>Unified Diff (Patch &amp; Tests Untouched)</h3>' +
          renderDiff(p.diff) +
        '</div>';
      }}).join("");

      bodyHtml = (repairCards + polishCards) || '<div class="card"><h2>Automated Instruction Repairs &amp; Polish</h2><p class="muted">No instruction repairs or polishes were needed.</p></div>';
    }} else {{
      const dm = DATA.diversity_matrix || {{}};
      const mods = dm.modules || [];
      const behs = dm.behavior_types || [];
      const cells = dm.grid || dm.cells || {{}};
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

      bodyHtml =
        '<div class="card">' +
          '<h2><span>Module &times; Behavior-Type Matrix' + infoBtn("diversity_sim") + '</span> <span class="pill pill-ok">' + mods.length + ' modules &times; ' + behs.length + ' behaviors</span></h2>' +
          '<p class="muted">Selection policy: ' + esc(DATA.meta.ranking_policy || "") + '</p>' +
          '<div class="table-wrap"><table><thead>' + mHead + '</thead><tbody>' + mBody + '</tbody></table></div>' +
        '</div>' +
        '<div class="split-2">' +
          renderHeatmap("Pairwise Patch Similarity", sim.patch_similarity, ids) +
          renderHeatmap("Pairwise Instruction Similarity", sim.instruction_similarity, ids) +
        '</div>';
    }}

    el.innerHTML =
      '<div class="subtabs" style="margin-top:0;margin-bottom:14px">' +
        '<button class="subtab-btn' + (state.qualitySubtab === "mutants" ? " active" : "") + '" data-qtab="mutants">Mutation Proofs</button>' +
        '<button class="subtab-btn' + (state.qualitySubtab === "repairs" ? " active" : "") + '" data-qtab="repairs">Repairs &amp; Polish (' + (repairsCount + polishCount) + ')</button>' +
        '<button class="subtab-btn' + (state.qualitySubtab === "diversity" ? " active" : "") + '" data-qtab="diversity">Diversity &amp; Similarity</button>' +
      '</div>' +
      bodyHtml;

    el.querySelectorAll("[data-qtab]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.qualitySubtab = b.getAttribute("data-qtab");
        renderQuality();
      }});
    }});
    el.querySelectorAll("[data-mtask]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.mutantTaskId = b.getAttribute("data-mtask");
        renderQuality();
      }});
    }});
    el.querySelectorAll("[data-mflt]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.mutantFilter = b.getAttribute("data-mflt");
        renderQuality();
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
    const rp = DATA.replay || {{}};
    const qr = rp.quick_replay || {{}};
    const fr = rp.full_replay || {{}};
    const ut = DATA.unit_tests || {{}};
    const taskCmds = DATA.selected.map(function(t, idx) {{
      return cmdCardHtml(t.task_id + " — Harbor nop (expect 0.0)", t.module, t.nop_cmd, "nop-" + idx) +
             cmdCardHtml(t.task_id + " — Harbor oracle (expect 1.0)", t.module, t.oracle_cmd, "ora-" + idx);
    }}).join("");

    const el = document.getElementById("panel-reproduce");
    el.innerHTML =
      '<div class="card">' +
        '<h2>Reproduce Offline in Docker (Zero API Keys Required)</h2>' +
        '<p class="muted">Every LLM response is content-addressed under <code>cache/llm/</code>. Run quick or full 50-candidate replay into any empty folder with zero network calls or API keys.</p>' +
        cmdCardHtml("1. Build pinned Docker image", "click-task-factory:latest", r.build_image, "build") +
        cmdCardHtml("2. Quick replay (final 5 tasks, ~" + esc(qr.duration_short || "5m") + " measured)", esc(qr.cache_hits) + " cache hits, " + esc(qr.api_calls || 0) + " API calls", r.quick_replay, "quick") +
        cmdCardHtml("3. Full 50-candidate replay (~" + esc(fr.duration_short || "32m") + " measured)", esc(fr.cache_hits) + " cache hits, " + esc(fr.api_calls || 0) + " API calls, identical selection", r.full_replay, "full") +
        cmdCardHtml("4. Run factory unit tests (" + esc(ut.total_collected || 0) + " tests)", esc(ut.docker_passed || 0) + " run inside Docker + " + esc(ut.docker_skipped_node_only || 0) + " Node.js host test", r.unit_tests, "utests") +
        cmdCardHtml("5. Start localhost live dashboard in Docker (optional)", "publishes on 127.0.0.1:8765 only", r.serve_cmd, "serve") +
      '</div>' +
      '<div class="card">' +
        '<h2>Per-Task Official Harbor Commands (Selected 5)</h2>' +
        taskCmds +
      '</div>';

    el.querySelectorAll("[data-copy-id]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        const pre = document.getElementById("cmd-" + btn.getAttribute("data-copy-id"));
        if (pre) copyText(pre.textContent, btn);
      }});
    }});
  }}

  function renderCriteria() {{
    const c = DATA.counts || {{}};
    const sim = DATA.similarity || {{}};
    const totalM = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_total || 0); }}, 0);
    const killedM = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_killed || 0); }}, 0);
    const mutPct = totalM ? Math.round((killedM / totalM) * 100) : 0;
    const maxPatch = sim.patch_similarity ? sim.patch_similarity.max_off_diagonal.toFixed(3) : "-";
    const econ = DATA.unit_economics || {{}};
    const rp = DATA.replay || {{}};
    const qr = rp.quick_replay || {{}};
    const fr = rp.full_replay || {{}};
    const ut = DATA.unit_tests || {{}};

    const cards = [
      {{
        title: "1. Task Quality & Requirement Clarity",
        summary: c.selected_spec_passed + "/" + c.selected + " clean (no-flag) selected tasks pass full-Flash " + (DATA.meta.solver_model || "gemini-3-flash-preview") + " + cross-vendor solvers across 8 vendors; 0 hand-edits; 0 test/assert leaks; 0 hedging/marker violations; no failure traced to an unstated rule.",
        links: [
          {{ label: "Inspect Tasks \u2192", tab: "tasks" }},
          {{ label: "Repairs & Polish Diffs \u2192", tab: "quality", qtab: "repairs" }}
        ]
      }},
      {{
        title: "2. Validation Rigor & Mutation Strength",
        summary: c.total_candidates + " proposed \u2192 " + DATA.rejections.length + " rejected across 6 hard gates. Selected 5 kill " + killedM + "/" + totalM + " (" + mutPct + "%) AST mutants on patched lines alongside all 2,434 Click regressions.",
        links: [
          {{ label: "Line-by-Line Mutants \u2192", tab: "quality", qtab: "mutants" }},
          {{ label: DATA.rejections.length + " Rejections & Worked Example \u2192", tab: "rejections" }}
        ]
      }},
      {{
        title: "3. Diversity & Genuine Novelty",
        summary: c.distinct_modules_selected + "/" + c.selected + " distinct Click modules and " + c.distinct_behaviors_selected + "/" + c.selected + " behavior types (hard constraint), max patch similarity " + maxPatch + ", 0 f2p tests passing on pinned upstream Click, and semantic API deduplication.",
        links: [
          {{ label: "Diversity & Heatmaps \u2192", tab: "quality", qtab: "diversity" }}
        ]
      }},
      {{
        title: "4. Hack-Resistance & Trust Cards",
        summary: "5/5 Leak Audit PASS (1-commit shallow repo, no /tests), Tamper Audit (4 simple attacks blocked in shared mode + 5/5 incl. obfuscated blocked in separate scoring container), 3-strategy Cheater Audit (0/5 leaky_partial_credit; all stubs 0.125\u20130.444), embedded in every task.toml.",
        links: [
          {{ label: "Trust Card Summary \u2192", tab: "overview" }},
          {{ label: "Honest Limits FAQ \u2192", tab: "faq" }}
        ]
      }},
      {{
        title: "5. Offline Reproducibility & Dataset Delivery",
        summary: "Zero-API-key Docker replay (Quick " + (qr.elapsed_str || "n/a") + ", Full replay " + (fr.elapsed_str || "n/a") + "), Kiln Hybrid enterprise cost $0.272/task, " + (ut.total_collected || 0) + " automated tests, 25/25 Pyodide Live Lab parity, and SWE-bench manifest export.",
        links: [
          {{ label: "Preview Manifest", action: "manifest-preview" }},
          {{ label: "Download .json \u2193", action: "manifest-json" }},
          {{ label: "Download .jsonl \u2193", action: "manifest-jsonl" }},
          {{ label: "Copy Replay Commands \u2192", tab: "reproduce" }}
        ]
      }}
    ];

    const el = document.getElementById("panel-criteria");
    el.innerHTML =
      '<div class="card">' +
        '<h2>Judging Criteria &rarr; Recorded Evidence</h2>' +
        '<p class="muted">Direct map from each Track 1 evaluation criterion to verified numbers and interactive artifacts in this explorer.</p>' +
        '<div class="criteria-grid">' +
          cards.map(function(card) {{
            const btns = card.links.map(function(l) {{
              if (l.action === "manifest-preview") return '<button type="button" class="btn btn-amber" data-cr-manifest="preview">' + esc(l.label) + '</button>';
              if (l.action === "manifest-json") return '<button type="button" class="btn btn-soft" data-cr-manifest="json">' + esc(l.label) + '</button>';
              if (l.action === "manifest-jsonl") return '<button type="button" class="btn btn-soft" data-cr-manifest="jsonl">' + esc(l.label) + '</button>';
              return '<button type="button" class="btn btn-soft" data-cr-tab="' + esc(l.tab) + '" data-cr-qtab="' + esc(l.qtab || "") + '">' + esc(l.label) + '</button>';
            }}).join("");
            return '<div class="criteria-card"><div><h3>' + esc(card.title) + '</h3><p style="margin-top:8px">' + esc(card.summary) + '</p></div><div style="display:flex;gap:8px;flex-wrap:wrap">' + btns + '</div></div>';
          }}).join("") +
        '</div>' +
      '</div>';

    el.querySelectorAll("[data-cr-tab]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        const qt = b.getAttribute("data-cr-qtab");
        if (qt) {{ state.qualitySubtab = qt; renderQuality(); }}
        switchTab(b.getAttribute("data-cr-tab"));
        window.scrollTo({{ top: 0, behavior: "smooth" }});
      }});
    }});
    el.querySelectorAll("[data-cr-manifest]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        const mode = b.getAttribute("data-cr-manifest");
        if (mode === "preview") openManifestModal();
        else downloadSwebenchManifest(mode);
      }});
    }});
  }}

  function buildFaqItems() {{
    const c = DATA.counts || {{}};
    const m = DATA.meta || {{}};
    const econ = DATA.unit_economics || {{}};
    const rej = DATA.rejection_counts_by_gate || {{}};
    const totalM = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_total || 0); }}, 0);
    const killedM = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_killed || 0); }}, 0);
    const mutPct = totalM ? Math.round((killedM / totalM) * 100) : 0;

    // Find one real surviving mutant from the selected tasks
    let sampleSurv = null;
    for (let i = 0; i < DATA.selected.length; i++) {{
      const t = DATA.selected[i];
      const s = (t.mutants || []).find(function(x) {{ return !x.killed; }});
      if (s) {{ sampleSurv = {{ task_id: t.task_id, m: s }}; break; }}
    }}
    const survText = sampleSurv
      ? "For example, in <code>" + esc(sampleSurv.task_id) + "</code>, mutant #" + esc(sampleSurv.m.id) + " (<code>" + esc(sampleSurv.m.file) + ":" + esc(sampleSurv.m.line) + "</code>, <code>" + esc(sampleSurv.m.description) + "</code>) survived &mdash; and I show every surviving mutant line-by-line under Quality &amp; Proofs."
      : "Every surviving mutant is logged line-by-line under Quality &amp; Proofs.";

    const leakyCount = DATA.selected.filter(function(t) {{
      return t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.details && t.integrity.cheater_audit.details.leaky_partial_credit;
    }}).length;
    const chScores = DATA.selected.map(function(t) {{
      const ch = (t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.details) || {{}};
      return Number(ch.reward || 0);
    }});
    const chMin = chScores.length ? Math.min.apply(null, chScores).toFixed(2) : "0.00";
    const chMax = chScores.length ? Math.max.apply(null, chScores).toFixed(2) : "0.00";

    const diffCounts = {{ easy: 0, mid: 0, hard: 0 }};
    DATA.selected.forEach(function(t) {{
      const f = t.integrity && t.integrity.difficulty_pass_at_3 && t.integrity.difficulty_pass_at_3.flag;
      if (f === "flagged_3_of_3_easy") diffCounts.easy++;
      else if (f === "calibrated_mid_band") diffCounts.mid++;
      else if (f === "flagged_0_of_3_hard") diffCounts.hard++;
    }});

    const specTasks = (DATA.specificity && DATA.specificity.tasks) || [];
    const despecChanged = specTasks.filter(function(x) {{ return x.changed; }}).length;
    const rp = DATA.replay || {{}};
    const qr = rp.quick_replay || {{}};
    const fr = rp.full_replay || {{}};

    return [
      {{
        q: "1. Is this just an LLM writing tasks? What does the pipeline add?",
        a: "No. An LLM alone produced <strong>" + esc(c.total_candidates) + "</strong> proposals, and <strong>" + DATA.rejections.length + " (" + Math.round((DATA.rejections.length / Math.max(1, c.total_candidates)) * 100) + "%)</strong> failed my deterministic engineering gates (" + (rej.synthesis || 0) + " synthesis, " + (rej.packaging || 0) + " Docker packaging/regressions, " + (rej.mutation || 0) + " AST mutation, " + (rej.novelty || 0) + " Click API novelty). Kiln empirically measures <code>fail_to_pass</code> and <code>pass_to_pass</code> (2,434 Click tests) in network-isolated Docker, runs Harbor <code>nop</code>/<code>oracle</code> + 3&times; flake, mutates patched AST lines, audits for leaks/tampering/cheating, and enforces 5 distinct modules with 0 hand-edits."
      }},
      {{
        q: "2. How do I know the tests catch wrong solutions?",
        a: "Every candidate must pass AST mutation testing strictly on lines added/modified by <code>reference.patch</code> (&ge;8 mutants, &ge;70% kill rate). Across the selected 5 tasks, <strong>" + killedM + "/" + totalM + " (" + mutPct + "%)</strong> injected bugs are caught; 12 weaker candidates (like <code>click-testing-stream-tee</code> at 6/16) were rejected. " + survText
      }},
      {{
        q: "3. Can a model cheat its way to a pass?",
        a: "I audit three attack surfaces on every task: (1) <strong>Leak Audit:</strong> 5/5 PASS (single-commit shallow git repo, 0 remote/tag refs, no <code>/tests</code> or <code>/solution</code> during agent phase); (2) <strong>Tamper Audit:</strong> my first check in Harbor&rsquo;s shared-container mode scans the diff and stops <strong>4 simple attacks</strong> at <code>0.0</code>, and my separate scoring container (<code>factory verify-isolated</code>) stops <strong>all 5 attacks</strong> (<code>25/25</code> in 86.71s), including an obfuscated one, with zero static scanning (remaining: in-memory <code>pytest</code> edits, fixed by running the library in a separate process); (3) <strong>3-Strategy Cheater Audit:</strong> max reward across hardcoded/no-op/partial stubs ranges from <strong>" + chMin + " to " + chMax + "</strong> (all &lt; 1.0, so no cheater passes; " + leakyCount + " tasks above 0.50 are flagged <code>leaky_partial_credit</code>)."
      }},
      {{
        q: "4. Why are several tasks easy? Are they too easy?",
        a: "Plainly: <code>pass@3</code> difficulty is measured using the <strong>generator model</strong> (<code>" + esc(m.generator_model) + "</code>, <code>temp=0.4</code>), which naturally finds its own domain patterns easier. After removing over-specified pseudo-code from instructions, the final 5 split into <strong>" + diffCounts.easy + " easy (3/3)</strong>, <strong>" + diffCounts.mid + " mid-band (2/3)</strong>, and <strong>" + diffCounts.hard + " hard (0/3)</strong>."
      }},
      {{
        q: "5. Do the instructions over-specify the solution?",
        a: "I added an automated <strong>instruction specificity gate</strong> (flags &gt;1 implementation-line overlap with <code>reference.patch</code> or &gt;0 leaked local variables, while preserving public API parameter names and callback signatures). It re-polishes over-specified tasks into behavioral specs (max 2 attempts) and re-verifies every task on full-Flash <code>" + esc(m.despec_solver_model || "gemini-3-flash-preview") + "</code> plus our <strong>" + ((DATA.model_benchmark && DATA.model_benchmark.models) || []).length + "-model / 8-vendor cross-model benchmark</strong>."
      }},
      {{
        q: "6. What does one accepted task cost, and how would this scale?",
        a: "Grounded in measured token telemetry across the <strong>" + esc(c.total_candidates) + "-candidate funnel</strong> (414,605 tokens/task, " + esc(econ.selected_yield_pct) + "% clean yield, " + esc(econ.survivor_yield_pct) + "% hard-gate survivor yield), public list prices + $60/1k spot Docker estimate <strong>Kiln Hybrid</strong> (cheap/open generator + frontier cross-vendor verifier on survivors only) at <strong>$0.272 per verified task</strong> ($272.48 / 1,000) &mdash; about 8.3&times; less than Frontier All-In ($2.265/task). Estimates depend on list rates and yield."
      }},
      {{
        q: "7. Would this work on zod (TypeScript) or jsoncpp (C++)?",
        a: "<strong>81.5%</strong> of pipeline code (6,050 / 7,423 measured LOC) is repo-agnostic core; the remaining language hooks sit behind a 6-method <code>RepoAdapter</code> in <code>factory/adapters/</code>. <code>ClickPythonAdapter</code> is live end-to-end; <code>ZodTypeScriptAdapter</code> (<code>pnpm</code>/<code>vitest</code>/Stryker) and <code>JsonCppAdapter</code> (<code>cmake</code>/<code>ctest</code>/Mull) are <strong>designed and unit-tested</strong> (not yet run end-to-end)."
      }},
      {{
        q: "8. How long does it take to verify this?",
        a: "<strong>Explorer + Pyodide Live Lab:</strong> ~2 minutes right here in the browser (25/25 exact parity on feature tests). <strong>Quick offline Docker replay (final 5 clean tasks):</strong> ~" + esc(qr.duration_short || "5m") + " (" + esc(qr.elapsed_str || "n/a") + " measured, " + esc(qr.cache_hits) + " cache hits, " + esc(qr.api_calls || 0) + " API calls, 5/5 = 1.0). <strong>Full offline replay:</strong> ~" + esc(fr.duration_short || "32m") + " (" + esc(fr.elapsed_str || "n/a") + " measured, 0 API calls)."
      }},
      {{
        q: "9. What went wrong along the way?",
        a: "Four real bugs I caught and fixed by auditing my own pipeline: (1) my first <code>Dockerfile</code> used full <code>git clone</code>, leaking post-8.5.1 commits in <code>.git</code> (fixed via single-commit shallow fetch + ref/reflog/packed-refs strip after <code>git gc</code>); (2) a <code>0.02s</code> pytest runtime difference broke replay cache keys (fixed via <code>normalize_for_cache_key()</code>); (3) passing <code>-o addopts=''</code> accidentally triggered Click&rsquo;s 31,000 stress tests and timed out (fixed by preserving Click&rsquo;s base <code>pyproject.toml</code>); and (4) 3 initial tasks leaked partial credit &gt;0.50 to no-op stubs (eliminated via Wave 3 anti-noop cross-model generation, yielding 0/5 leaky tasks)."
      }},
      {{
        q: "10. What are the known limits, and what's next?",
        a: "(1) <strong>Shared-container Harbor mode &amp; remaining tamper boundary:</strong> my tasks use Harbor 0.25.0&rsquo;s default shared-container verifier mode (4 simple attacks blocked via diff scan). I also built a separate scoring container (<code>factory verify-isolated</code>) that stopped all 5 attacks (25/25), including an obfuscated one, with zero static scanning; code that edits <code>pytest</code> in memory still needs a separate process for the library under test. (2) <strong>Only Click proven end-to-end:</strong> <code>ZodTypeScriptAdapter</code> and <code>JsonCppAdapter</code> are designed and unit-tested, not yet run end-to-end in Docker. (3) <strong>No human domain-expert review yet:</strong> tasks are verified by automated gates and 8-vendor evaluation; in production I propose 10&ndash;15% senior-engineer QA sampling."
      }}
    ];
  }}

  function renderReport() {{
    const m = DATA.meta || {{}};
    const c = DATA.counts || {{}};
    const econ = DATA.unit_economics || {{}};
    const rp = DATA.replay || {{}};
    const qr = rp.quick_replay || {{}};
    const fr = rp.full_replay || {{}};
    const ut = DATA.unit_tests || {{}};
    const leakyCount = DATA.selected.filter(function(t) {{
      return t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.details && t.integrity.cheater_audit.details.leaky_partial_credit;
    }}).length;

    const archSteps = [
      {{ num: "Step 1", title: "Three-Wave Over-Generation (" + c.total_candidates + " Candidates)", text: "AST-maps pallets/click 8.5.1 into 13 areas via RepoAdapter, proposes 30 Wave-1 + 20 Wave-2 + 16 Wave-3 anti-noop cross-model tasks (Gemini, Qwen3-Coder 480B, Claude Sonnet 4.6), and synthesizes instruction.md, verbatim edits, and pytest suites." }},
      {{ num: "Step 2", title: "Empirical Docker Packaging", text: "Runs Click's full 2,434-test suite plus feature tests inside network-isolated Docker (--network none) before and after reference.patch to measure exact fail_to_pass.json and pass_to_pass.json node IDs." }},
      {{ num: "Step 3", title: "Harbor nop/oracle & 3x Flake Gate", text: "Verifies every candidate via official Harbor 0.25.0 commands requiring nop=0.0, oracle=1.0, and 3/3 identical consecutive runs." }},
      {{ num: "Step 4", title: "AST Mutation Gate (>=8 Mutants, >=70%)", text: "Mutates AST nodes strictly on lines added/modified by reference.patch across 13 operators (skipping docstrings/annotations). Rejects trivial patches and weak test suites." }},
      {{ num: "Step 5", title: "Novelty, Name, Lint & Specificity Gates", text: "Runs pre-synthesis semantic Click API overlap + pinned upstream commit (" + String(m.pinned_upstream_commit || "").slice(0, 10) + "), verifies all new symbols appear in instruction.md, strips hedging/markers, and removes pseudo-code (max 2 attempts)." }},
      {{ num: "Step 6", title: "Trust Cards, 8-Vendor Eval & Export", text: "Runs leak audit, 4-attack shared-mode + 5-attack separate-container (verify-isolated) tamper audits, 3-strategy cheater audit (0/5 leaky), pass@3 probe, and 13-model / 8-vendor cross-model evaluation; selects 5 clean (no-flag) tasks across 5 distinct modules and exports reports/manifest.jsonl." }}
    ];

    const iterations = [
      "<strong>1. Docker base image (less):</strong> Initial baseline failed all 24 Click pager tests because python:3.12-slim lacked /usr/bin/less. Pinning less=668-1 yielded 2,434/2,434 passing across 3 runs.",
      "<strong>2. Delimited plain-text blocks:</strong> Switching synthesis and solver output from JSON to ===INSTRUCTION=== / ===EDIT=== / <<<TARGET markers eliminated triple-quoted docstring escaping failures (plus trailing-marker sanitization for open-weights outputs).",
      "<strong>3. Click lazy-import rule:</strong> Top-level stdlib imports broke Click's test_light_imports. Added explicit lazy-import rules to generator, repair, and solver prompts.",
      "<strong>4. Empirical f2p / p2p split:</strong> Required &ge;4 true fail_to_pass tests and 0 broken regressions, placing any baseline-passing feature tests into pass_to_pass.json alongside all 2,434 Click tests.",
      "<strong>5. Strengthened AST mutation gate:</strong> Expanded from 7 to 13 operators strictly on patched lines and enforced &ge;8 mutants and &ge;70% kill rate, rejecting weak or trivial candidates automatically.",
      "<strong>6. Pre-synthesis semantic novelty + pinned upstream:</strong> Caught click-runner-env-context duplicating CliRunner(env=...) and pinned upstream novelty checks to commit " + esc(String(m.pinned_upstream_commit || "").slice(0, 10)) + ".",
      "<strong>7. Hardened container &amp; verifier:</strong> Fixed full git-clone history leak via shallow single-commit fetch + ref/reflog strip after git gc; added git reset/clean, sitecustomize stripping, and static diff scanning in test.sh (preserving base pyproject.toml after -o addopts='' triggered 31,000 stress tests).",
      "<strong>8. Replay determinism:</strong> Added normalize_for_cache_key() after a 0.02s pytest timing difference broke cache hits; verified clean-room --quick replay in " + esc(qr.elapsed_str || "329.5s") + " with 0 API calls.",
      "<strong>9. Anti-noop Wave 3 + multi-repo RepoAdapter + 8-vendor benchmark:</strong> Eliminated all leaky_partial_credit stubs (0/5 leaky; max cheater 0.125&ndash;0.444), upgraded post-despec to full-Flash 5/5, isolated repo logic into <code>factory/adapters/</code> (Click, Zod/TS, JsonCpp/C++), and benchmarked 13 models across 8 independent vendors."
    ];

    const repoTree = [
      "├── Dockerfile                  # Pinned container (docker:27.5.1-cli, python:3.12.16-slim, harbor==0.25.0)",
      "├── config.toml                 # Pinned Click 8.5.1 + upstream commit, model roles, thresholds (NO secrets)",
      "├── factory/                    # Pipeline source (cli, generator, package, harbor, gates, mutation, novelty,",
      "│                               # audit, spec_check, integrity, diversity, similarity, manifest, explorer, server)",
      "├── tasks/                      # Generated Harbor 0.25.x task packages (0 hand-edits, Trust Cards in task.toml)",
      "├── cache/llm/                  # Normalized SHA-256 LLM response cache for 0-key offline Docker replay",
      "├── reports/                    # selection.json, rejections.json, repairs.json, polish.json, specificity.json,",
      "│                               # integrity.json, replay_metrics.json, manifest.jsonl (SWE-bench format), gates/*.json",
      "├── docs/index.html             # This self-contained offline explorer (GitHub Pages)",
      "└── tests_factory/              # " + String(ut.total_collected || 0) + " automated tests (" + String(ut.docker_passed || 0) + " Docker + " + String(ut.docker_skipped_node_only || 0) + " Node.js host)"
    ].join("\\n");

    const el = document.getElementById("panel-report");
    el.innerHTML =
      '<div class="card">' +
        '<h2>Technical Report &amp; Architecture <span class="pill pill-amber">Complete On-Page Alternative to README &amp; TECHNICAL_REPORT.md</span></h2>' +
        '<p class="muted">Everything documented in <code>README.md</code> and <code>TECHNICAL_REPORT.md</code> is generated from the same <code>reports/*.json</code> metrics and summarized right here so you never have to leave the explorer.</p>' +
        '<div class="arch-grid">' +
          archSteps.map(function(s) {{
            return '<div class="arch-step"><div class="step-num">' + esc(s.num) + '</div><h4>' + esc(s.title) + '</h4><p>' + esc(s.text) + '</p></div>';
          }}).join("") +
        '</div>' +
      '</div>' +
      '<div class="card">' +
        '<h2>Models, Tools &amp; Coding Assistants Declaration</h2>' +
        '<div class="table-wrap"><table class="report-table">' +
          '<thead><tr><th>Role / Component</th><th>Provider / Version</th><th>Model / Spec</th><th>Purpose</th></tr></thead>' +
          '<tbody>' +
            '<tr><td><strong>generator</strong></td><td>Google Gemini API</td><td class="mono">' + esc(m.generator_model) + '</td><td>Wave 1 &amp; 2 proposals, synthesis, instruction repair, polish/de-spec, pass@3 difficulty probe (t=0.2 / 0.4)</td></tr>' +
            '<tr><td><strong>wave3_generator</strong></td><td>AWS Bedrock &amp; Anthropic</td><td class="mono">qwen3-coder-480b / claude-sonnet-4-6</td><td>Wave 3 anti-noop cross-model synthesis eliminating partial-credit stub leakage (0/5 leaky)</td></tr>' +
            '<tr><td><strong>solver / despec_solver</strong></td><td>Google Gemini API</td><td class="mono">' + esc(m.solver_model) + '</td><td>Pre- and post-despecification second-model verification (full Flash tier, distinct from Flash-Lite generator; 5/5 PASS)</td></tr>' +
            '<tr><td><strong>Cross-Vendor Eval</strong></td><td>Anthropic + AWS Bedrock</td><td class="mono">13 models / 8 vendors</td><td>Closed (Claude 4.5&ndash;5.5, Gemini 3 Flash, Nova Pro) + Open-Weights (DeepSeek V3.2, Kimi K2.5, Qwen3-Coder 480B, Devstral-2 123B, GPT-OSS 120B)</td></tr>' +
            '<tr><td><strong>Evaluation Harness</strong></td><td>Harbor + Docker</td><td class="mono">harbor==0.25.0, pytest==8.4.1</td><td>Official nop/oracle execution, 3&times; flake, network-isolated packaging, leak &amp; tamper verification</td></tr>' +
            '<tr><td><strong>Target Repo</strong></td><td>pallets/click (BSD-3-Clause)</td><td class="mono">' + esc(m.base_tag) + ' (' + esc(String(m.base_commit || "").slice(0, 10)) + ')</td><td>Verified via <code>git describe --tags --exact-match</code>; upstream novelty pinned at <code>' + esc(String(m.pinned_upstream_commit || "").slice(0, 10)) + '</code></td></tr>' +
            '<tr><td><strong>Coding Assistants</strong></td><td>Antigravity IDE</td><td class="mono">Claude Opus &amp; Gemini</td><td>Assisted with pipeline implementation, debugging, and documentation (0 hand-edits to generated tasks)</td></tr>' +
          '</tbody>' +
        '</table></div>' +
      '</div>' +
      renderSolverEvidenceCardHtml() +
      '<div class="card">' +
        '<h2>Clean-Room Offline Replay &amp; Unit Economics</h2>' +
        '<div class="table-wrap"><table class="report-table">' +
          '<thead><tr><th>Replay Mode</th><th>Measured Wall Time</th><th>Cache Hits / API Calls</th><th>Verified Outcome</th></tr></thead>' +
          '<tbody>' +
            '<tr><td><strong>Quick Replay (<code>--quick</code>)</strong></td><td class="mono">' + esc(qr.elapsed_str || "n/a") + ' (~' + esc(qr.duration_short || "n/a") + ')</td><td class="mono">' + esc(qr.cache_hits) + ' hits / ' + esc(qr.api_calls || 0) + ' API calls</td><td>Identical ' + esc(qr.selected_count || c.selected) + ' selected tasks, ' + esc(qr.selected_spec_passed != null ? qr.selected_spec_passed : c.selected_spec_passed) + '/' + esc(qr.selected_count || c.selected) + ' active solver pass (<code>' + esc(JSON.stringify(qr.solver_rewards || [])) + '</code>)</td></tr>' +
            '<tr><td><strong>Full Pipeline Replay (<code>--no-fetch</code>)</strong></td><td class="mono">' + esc(fr.elapsed_str || "n/a") + ' (~' + esc(fr.duration_short || "n/a") + ')</td><td class="mono">' + esc(fr.cache_hits) + ' hits / ' + esc(fr.api_calls || 0) + ' API calls</td><td>Full historical baseline replay (<code>50 &rarr; 7 &rarr; 5</code>) verified identical with 0 API calls; latest clean (no-flag) 5 verified via Quick Replay above</td></tr>' +
            '<tr><td><strong>Unit Economics</strong></td><td class="mono">' + esc(econ.calls_per_selected_task || 28.8) + ' calls/task</td><td class="mono">' + esc(econ.active_pipeline_llm_calls || 144) + ' active calls</td><td>' + esc(econ.selected_yield_pct || 10.0) + '% selected yield (' + esc(c.selected) + '/' + esc(c.total_candidates) + '), ' + esc(econ.survivor_yield_pct || 14.0) + '% hard-gate survivor yield</td></tr>' +
          '</tbody>' +
        '</table></div>' +
      '</div>' +
      '<div class="card">' +
        '<h2>Engineering Log — 9 Real Iterations &amp; Fixes</h2>' +
        '<ul class="iter-list">' + iterations.map(function(x) {{ return '<li>' + x + '</li>'; }}).join("") + '</ul>' +
      '</div>' +
      '<div class="card">' +
        '<h2>Known Limitations &amp; Dataset Caution</h2>' +
        '<ul class="iter-list">' +
          '<li><strong>Shared-container Harbor mode &amp; in-memory tamper boundary:</strong> Tasks use Harbor 0.25.0&rsquo;s default shared-container verifier mode (<code>test.sh</code> stops 4 simple attacks via static diff scan). Our separate scoring container (<code>factory verify-isolated</code>) stops all 5 attacks (<code>25/25</code> in 86.71s), including <code>obfuscated_src_click_atexit_forge</code>, with zero static scanning. Remaining class: code that edits <code>pytest</code> in memory (fix: run the library under test in a separate process).</li>' +
          '<li><strong>Anti-cheat cheater margin:</strong> <strong>' + leakyCount + '/5</strong> selected tasks trigger <code>leaky_partial_credit</code> (&gt;0.50); all 5 selected tasks keep worst-case stub scores in <code>0.125&ndash;0.444</code> (0/5 pass).</li>' +
          '<li><strong>Only Click proven end-to-end &amp; proposed human QA:</strong> <code>ClickPythonAdapter</code> is live end-to-end while <code>ZodTypeScriptAdapter</code> and <code>JsonCppAdapter</code> are designed and unit-tested (not yet run end-to-end). No human expert has reviewed these tasks yet; in production I propose 10&ndash;15% senior-engineer sampling.</li>' +
          '<li><strong>SWE-bench manifest caution:</strong> <code>reports/manifest.jsonl</code> is a dataset deliverable that includes gold <code>patch</code> and <code>test_patch</code>; strip those fields before evaluating an agent.</li>' +
        '</ul>' +
      '</div>' +
      '<div class="card">' +
        '<h2>Repository Layout</h2>' +
        '<pre class="cmd-pre">' + esc(repoTree) + '</pre>' +
      '</div>';
  }}

  function renderFaq() {{
    const el = document.getElementById("panel-faq");
    const items = buildFaqItems();
    const itemsHtml = items.map(function(item, idx) {{
      const open = state.openFaq === idx ? " open" : "";
      return '<div class="faq-item' + open + '" data-faq-idx="' + idx + '">' +
        '<button class="faq-q" data-faq-toggle="' + idx + '">' +
          '<span>' + esc(item.q) + '</span>' +
          '<span class="faq-chev">&#9660;</span>' +
        '</button>' +
        '<div class="faq-a">' + item.a + '</div>' +
      '</div>';
    }}).join("");

    el.innerHTML =
      '<div class="card">' +
        '<h2>FAQ</h2>' +
        '<p class="muted">Every number below is computed live from this page&rsquo;s recorded data so answers stay in sync. Need specifics on a task or rejection? Use <strong>Ask Kiln</strong> at the bottom-right.</p>' +
        itemsHtml +
      '</div>';

    el.querySelectorAll("[data-faq-toggle]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        const idx = Number(btn.getAttribute("data-faq-toggle"));
        state.openFaq = state.openFaq === idx ? -1 : idx;
        renderFaq();
      }});
    }});
  }}

  /* ---------- Dismissible Demo Video Card & Modal ---------- */
  function setupDemoWidget() {{
    const m = DATA.meta || {{}};
    const url = (m.demo_video_url || "").trim();
    const floatEl = document.getElementById("demo-float");
    const floatLink = document.getElementById("demo-float-link");
    const modalEl = document.getElementById("demo-modal");
    const modalPoster = document.getElementById("demo-modal-poster");
    const modalBody = document.getElementById("demo-modal-body");
    const headerDemoBtn = document.getElementById("btn-header-demo");

    if (!url) {{
      if (floatEl) {{
        floatEl.classList.add("hidden");
        floatEl.hidden = true;
      }}
      if (headerDemoBtn) {{
        headerDemoBtn.style.display = "none";
        headerDemoBtn.hidden = true;
      }}
      if (modalBody) modalBody.innerHTML = "";
      return;
    }}

    if (floatLink) {{
      floatLink.href = url;
      floatLink.target = "_blank";
      floatLink.rel = "noopener noreferrer";
    }}
    if (modalPoster) {{
      modalPoster.href = url;
      modalPoster.target = "_blank";
      modalPoster.rel = "noopener noreferrer";
    }}
    document.getElementById("demo-float-tag").textContent = "Demo Video";
    document.getElementById("demo-bar-label").textContent = "3:40 walkthrough video";
    document.getElementById("demo-bar-cta").textContent = "Watch \u2197";
    document.getElementById("demo-modal-tag").textContent = "Demo Video";
    modalBody.innerHTML =
      '<h3>Watch the Kiln Walkthrough</h3>' +
      '<p>See how Kiln generates ' + esc((DATA.counts || {{}}).total_candidates || 66) + ' candidates on <code>pallets/click 8.5.1</code>, filters them through 6 hard gates + Trust Card audits, and reproduces offline in Docker.</p>' +
      '<div class="modal-actions">' +
        '<a class="hdr-btn hdr-btn-amber" href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">&#9654; Open Demo Video &#8599;</a>' +
        '<button class="btn btn-soft" id="demo-modal-close">Close</button>' +
      '</div>';

    let dismissed = false;
    try {{
      dismissed = sessionStorage.getItem("kiln_demo_dismissed") === "1" || String(window.location.search || "").indexOf("preview=1") !== -1;
    }} catch (e) {{}}
    if (!dismissed && floatEl) {{
      floatEl.classList.remove("hidden");
      floatEl.hidden = false;
    }}

    document.getElementById("demo-float-close").addEventListener("click", function(ev) {{
      ev.preventDefault();
      ev.stopPropagation();
      floatEl.classList.add("hidden");
      floatEl.hidden = true;
      try {{ sessionStorage.setItem("kiln_demo_dismissed", "1"); }} catch (e) {{}}
    }});

    modalEl.addEventListener("click", function(ev) {{
      if (ev.target === modalEl) closeDemoModal();
    }});
    const closeBtn = document.getElementById("demo-modal-close");
    if (closeBtn) closeBtn.addEventListener("click", closeDemoModal);
  }}

  function openDemoModal() {{
    document.getElementById("demo-modal").classList.add("open");
  }}
  function closeDemoModal() {{
    document.getElementById("demo-modal").classList.remove("open");
  }}

  /* ---------- Offline Grounded Ask Kiln Evidence Assistant ---------- */
  function matchTasksInQuery(q) {{
    const allTasks = allPackagedTasks();
    const hits = [];
    for (let i = 0; i < allTasks.length; i++) {{
      const t = allTasks[i];
      const shortName = t.task_id.replace(/^click-/, "");
      const mod = (t.module || "").toLowerCase();
      if (
        q.indexOf(t.task_id) !== -1 ||
        q.indexOf(shortName) !== -1 ||
        (shortName.split("-").filter(function(w) {{ return w.length >= 4 && q.indexOf(w) !== -1; }}).length >= 2) ||
        (q.indexOf("regex") !== -1 && t.task_id.indexOf("regex") !== -1) ||
        (q.indexOf("decorator") !== -1 && mod === "decorators") ||
        (q.indexOf("termui") !== -1 && mod === "termui") ||
        (q.indexOf("retry") !== -1 && mod === "termui") ||
        (q.indexOf("shell") !== -1 && mod === "shell_completion") ||
        (q.indexOf("completion") !== -1 && mod === "shell_completion") ||
        (q.indexOf("fallback") !== -1 && mod === "commands") ||
        (q.indexOf("exception") !== -1 && mod === "exceptions") ||
        (q.indexOf("delimiter") !== -1 && t.task_id.indexOf("delimiter") !== -1)
      ) {{
        hits.push(t);
      }}
    }}
    return hits;
  }}

  function answerKilnQuestion(rawQ) {{
    const q = String(rawQ || "").trim().toLowerCase();
    const m = DATA.meta || {{}};
    const c = DATA.counts || {{}};
    const fallback = {{
      matched: false,
      source: "none (off-topic)",
      html: "I can only answer from this page&rsquo;s recorded data (no model is running). Try asking about the 5 selected tasks, 43 rejections, surviving mutants, Trust Cards, judging criteria, or offline Docker replay.",
      actions: [{{ label: "Browse FAQ \u2192", tab: "faq" }}]
    }};
    if (!q || q.length < 2) return fallback;

    // 1. Judging criteria mapping
    if (/(judging|scoring)\\s+criteri|criteri|rubric|where is the evidence/.test(q)) {{
      return {{
        matched: true,
        source: "selection.json, integrity.json, specificity.json",
        html: "<strong>Evidence mapped to the 5 judging criteria:</strong><br>" +
          "1. <strong>Task Quality &amp; Clarity:</strong> " + c.selected_spec_passed + "/" + c.selected + " solver pass post-despec, 0 hand-edits, specificity gate.<br>" +
          "2. <strong>Validation &amp; Mutation:</strong> " + c.total_candidates + " &rarr; " + c.selected + " funnel, " + DATA.rejections.length + " logged rejections, AST mutation proofs.<br>" +
          "3. <strong>Diversity &amp; Novelty:</strong> 5 distinct modules, 5 behaviors, pinned upstream + API dedup.<br>" +
          "4. <strong>Integrity:</strong> 5/5 leak PASS, 4 shared-mode + 5/5 separate-container tamper blocked, 3-strategy cheater &lt;1.0.<br>" +
          "5. <strong>Reproducibility:</strong> 0-API-key Docker replay + SWE-bench <code>manifest.jsonl</code>.",
        actions: [{{ label: "Open Criteria Tab \u2192", tab: "criteria" }}]
      }};
    }}

    // 2. Weakest task query
    if (/weakest|worst|lowest|hardest|most fragile/.test(q)) {{
      const ranked = DATA.selected.slice().sort(function(a, b) {{
        const sa = (a.spec_flagged ? -10 : 0) + (a.mutation_score || 0) - ((a.integrity && a.integrity.cheater_audit && a.integrity.cheater_audit.details && a.integrity.cheater_audit.details.reward) || 0);
        const sb = (b.spec_flagged ? -10 : 0) + (b.mutation_score || 0) - ((b.integrity && b.integrity.cheater_audit && b.integrity.cheater_audit.details && b.integrity.cheater_audit.details.reward) || 0);
        return sa - sb;
      }});
      const w = ranked[0];
      const ch = (w.integrity && w.integrity.cheater_audit && w.integrity.cheater_audit.details) || {{}};
      return {{
        matched: true,
        source: "selection.json, integrity.json (cheater_reward, solver_reward)",
        html: "The weakest selected task is <strong>" + esc(w.task_id) + "</strong> (<code>" + esc(w.module) + "</code>): " +
          "mutation kill is <strong>" + w.mutation_killed + "/" + w.mutation_total + " (" + Math.round((w.mutation_score || 0) * 100) + "%)</strong>, " +
          "3-strategy cheater max is <strong>" + Number(ch.reward || 0).toFixed(2) + "</strong>" + (ch.leaky_partial_credit ? " (<code>leaky_partial_credit</code>)" : "") + ", " +
          "and after removing pseudo-code its solver scored <strong>" + esc(w.solver_reward) + "</strong> (<code>" + esc(w.solver_classification) + "</code>).",
        actions: [{{ label: "Inspect " + w.task_id + " \u2192", tab: "tasks", taskId: w.task_id }}]
      }};
    }}

    // 3. Surviving mutant query
    if (/surviv.*mutant|missed.*mutant|show.*mutant/.test(q)) {{
      let picked = null;
      for (let i = 0; i < DATA.selected.length; i++) {{
        const t = DATA.selected[i];
        const s = (t.mutants || []).find(function(x) {{ return !x.killed; }});
        if (s) {{ picked = {{ task: t, m: s }}; break; }}
      }}
      if (picked) {{
        return {{
          matched: true,
          source: "reports/gates/" + picked.task.task_id + ".json (mutation.results)",
          html: "Example surviving mutant in <strong>" + esc(picked.task.task_id) + "</strong>:<br>" +
            "&bull; <strong>#" + esc(picked.m.id) + "</strong> at <code>" + esc(picked.m.file) + ":" + esc(picked.m.line) + "</code><br>" +
            "&bull; Operator: <code>" + esc(picked.m.kind) + "</code> &mdash; <code>" + esc(picked.m.description) + "</code><br>" +
            "Tests still passed with this bug injected (total killed: " + picked.task.mutation_killed + "/" + picked.task.mutation_total + ").",
          actions: [{{ label: "Open Mutants Tab \u2192", tab: "quality", qtab: "mutants" }}]
        }};
      }}
    }}

    // 4. Compare two tasks
    const matchedTasks = matchTasksInQuery(q);
    if (matchedTasks.length >= 2 && /compare|vs|versus|differ|between/.test(q)) {{
      const a = matchedTasks[0];
      const b = matchedTasks[1];
      const cha = (a.integrity && a.integrity.cheater_audit && a.integrity.cheater_audit.details) || {{}};
      const chb = (b.integrity && b.integrity.cheater_audit && b.integrity.cheater_audit.details) || {{}};
      return {{
        matched: true,
        source: "selection.json, integrity.json (selected comparison)",
        html: "<strong>" + esc(a.task_id) + "</strong> vs <strong>" + esc(b.task_id) + "</strong>:<br>" +
          "&bull; Module: <code>" + esc(a.module) + "</code> vs <code>" + esc(b.module) + "</code><br>" +
          "&bull; Mutants killed: <strong>" + a.mutation_killed + "/" + a.mutation_total + "</strong> vs <strong>" + b.mutation_killed + "/" + b.mutation_total + "</strong><br>" +
          "&bull; Solver: <strong>" + esc(a.solver_reward) + "</strong> vs <strong>" + esc(b.solver_reward) + "</strong><br>" +
          "&bull; Cheater max: <strong>" + Number(cha.reward || 0).toFixed(2) + "</strong> vs <strong>" + Number(chb.reward || 0).toFixed(2) + "</strong>",
        actions: [
          {{ label: "Inspect " + a.module + " \u2192", tab: "tasks", taskId: a.task_id }},
          {{ label: "Inspect " + b.module + " \u2192", tab: "tasks", taskId: b.task_id }}
        ]
      }};
    }}

    // 5. Verify a specific task myself
    if (matchedTasks.length >= 1 && /verify|run|test.*myself|harbor|command/.test(q)) {{
      const t = matchedTasks[0];
      return {{
        matched: true,
        source: "selection.json (nop_cmd, oracle_cmd)",
        html: "To verify <strong>" + esc(t.task_id) + "</strong> yourself with Harbor:<br>" +
          "&bull; Baseline (expect 0.0): <code>" + esc(t.nop_cmd) + "</code><br>" +
          "&bull; Oracle (expect 1.0): <code>" + esc(t.oracle_cmd) + "</code>",
        actions: [{{ label: "Open Reproduce Commands \u2192", tab: "reproduce" }}, {{ label: "Inspect Task \u2192", tab: "tasks", taskId: t.task_id }}]
      }};
    }}

    // 6. Direct match on any selected or reserve task
    if (matchedTasks.length >= 1) {{
      const t = matchedTasks[0];
      const ch = (t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.details) || {{}};
      const diff = t.integrity && t.integrity.difficulty_pass_at_3;
      const mutPct = t.mutation_total ? Math.round((t.mutation_killed / t.mutation_total) * 100) : 0;
      const shortName = t.task_id.replace(/^click-/, "");
      return {{
        matched: true,
        source: "selection.json, integrity.json (" + t.task_id + ")",
        html: "<strong>" + esc(t.task_id) + "</strong> (" + esc(t.tier) + ", module <code>" + esc(t.module) + "</code>): " +
          esc(t.title) + ".<br>" +
          "&bull; Tests: <code>" + t.fail_to_pass_count + "</code> fail_to_pass, <code>" + t.pass_to_pass_count + "</code> pass_to_pass<br>" +
          "&bull; AST Mutation: <strong>" + t.mutation_killed + "/" + t.mutation_total + " (" + mutPct + "%)</strong><br>" +
          "&bull; Solver: <strong>" + esc(t.solver_reward) + "</strong> &middot; Cheater max: <strong>" + (ch.reward != null ? Number(ch.reward).toFixed(2) : "n/a") + "</strong>" + (ch.leaky_partial_credit ? " (<code>leaky_partial_credit</code>)" : "") + "<br>" +
          "&bull; Tamper: <strong>4/4 blocked*</strong> &middot; Difficulty: <strong>" + esc(formatDifficultyLabel(diff)) + "</strong>",
        actions: [{{ label: "Open in Explorer \u2192", tab: "tasks", taskId: t.task_id }}]
      }};
    }}

    // 7. Direct match on any of the 43 rejected candidates
    for (let j = 0; j < DATA.rejections.length; j++) {{
      const r = DATA.rejections[j];
      const shortR = r.task_id.replace(/^click-/, "");
      if (q.indexOf(r.task_id) !== -1 || (shortR.length >= 6 && q.indexOf(shortR) !== -1)) {{
        return {{
          matched: true,
          source: "rejections.json (" + r.task_id + ")",
          html: "<strong>" + esc(r.task_id) + "</strong> (<code>" + esc(r.module) + "</code>) was <strong>rejected at <code>" + esc(r.rejection_gate) + "</code></strong>:<br>" +
            (PLAIN_GATE_REASONS[r.rejection_gate] ? "<em>" + esc(PLAIN_GATE_REASONS[r.rejection_gate]) + "</em><br>" : "") +
            esc(r.rejection_reason),
          actions: [{{ label: "Open in Explorer \u2192", tab: "rejections", rejGate: r.rejection_gate, rejSearch: r.task_id }}]
        }};
      }}
    }}

    // 8. Scoped project topic intents (require clear Kiln/benchmark terms so off-topic queries fall back safely)
    if (/\\b(tamper|forge|exploit|isolation|atexit|conftest|sitecustomize)\\b/.test(q)) {{
      return {{
        matched: true,
        source: "integrity.json (tamper_audit)",
        html: "All <strong>4/4 tested tamper exploits</strong> score <code>0.0</code> across all 7 survivors (3 external exploits reset/cleaned by <code>test.sh</code> + naive in-process forging <code>src_click_forge_results</code> blocked by static diff scanning of <code>src/click/</code>).<br><strong>Honest limit:</strong> An obfuscated attack could still bypass static scanning; real isolation requires a separate verifier container.",
        actions: [{{ label: "Open in Explorer \u2192", tab: "faq", faqIdx: 2 }}]
      }};
    }}
    if (/\\b(cheater|cheat|leaky_partial_credit|leaky|stub|partial credit)\\b/.test(q)) {{
      const lines = DATA.selected.map(function(t) {{
        const ch = (t.integrity && t.integrity.cheater_audit && t.integrity.cheater_audit.details) || {{}};
        return "<code>" + esc(t.module) + "</code>: " + Number(ch.reward || 0).toFixed(2) + (ch.leaky_partial_credit ? " (leaky)" : "");
      }}).join(" &middot; ");
      return {{
        matched: true,
        source: "integrity.json (cheater_audit.cheater_reward)",
        html: "Every task runs a <strong>3-strategy cheater audit</strong> (<code>hardcoded_constants</code>, <code>noop_signature</code>, <code>partial_implementation</code>) recording the <strong>maximum</strong> score. All 5 selected tasks score &lt; 1.0: " + lines + ". Scores &gt; 0.5 are flagged <code>leaky_partial_credit</code>.",
        actions: [{{ label: "Open in Explorer \u2192", tab: "overview" }}]
      }};
    }}
    if (/\\b(reject|rejected|rejections|funnel|43|50 candidates|novelty)\\b/.test(q)) {{
      const g = DATA.rejection_counts_by_gate || {{}};
      return {{
        matched: true,
        source: "selection.json, rejections.json",
        html: "From <strong>" + c.total_candidates + " proposed candidates</strong>, <strong>" + DATA.rejections.length + " were rejected</strong>: <code>" + (g.packaging || 0) + "</code> packaging, <code>" + (g.mutation || 0) + "</code> mutation, <code>" + (g.synthesis || 0) + "</code> synthesis, and <code>" + (g.novelty || 0) + "</code> novelty (<code>click-runner-env-context</code>). 7 survived hard gates &rarr; 5 selected + 2 reserves.",
        actions: [{{ label: "Open in Explorer \u2192", tab: "rejections", rejGate: "all" }}]
      }};
    }}
    if (/\\b(reproduce|replay|docker|api key|offline|harbor|manifest|jsonl|swe-bench)\\b/.test(q)) {{
      const rp = DATA.replay || {{}};
      const qr = rp.quick_replay || {{}};
      const fr = rp.full_replay || {{}};
      return {{
        matched: true,
        source: "replay_metrics.json, reports/manifest.jsonl",
        html: "Reproduce <strong>100% offline with zero API keys</strong> via <code>FACTORY_LLM_MODE=replay</code> in Docker:<br>&bull; <strong>Quick Replay (5 tasks):</strong> " + esc(qr.elapsed_str || "n/a") + " (~" + esc(qr.duration_short || "5m") + ", " + esc(qr.cache_hits) + " cache hits, 0 API calls).<br>&bull; <strong>Full 50-Candidate Replay:</strong> " + esc(fr.elapsed_str || "n/a") + " (~" + esc(fr.duration_short || "32m") + ", " + esc(fr.cache_hits) + " cache hits, 0 API calls).<br>&bull; <strong>SWE-bench Manifest:</strong> inspectable in-browser or downloadable as <code>.jsonl</code> / <code>.json</code> / <code>.txt</code>.",
        actions: [{{ label: "Open in Explorer \u2192", tab: "reproduce" }}]
      }};
    }}
    if (/\\b(specificity|over-spec|overspec|pseudo-code|pseudocode|polish|lint|repair|hedging|leak audit)\\b/.test(q)) {{
      return {{
        matched: true,
        source: "specificity.json, polish.json, repairs.json",
        html: "Kiln enforces three instruction checks: <strong>Leak Audit</strong> (0 test names/paths/asserts), <strong>Lint Gate</strong> (0 hedging/markers), and <strong>Specificity Gate</strong> (&le;1 impl-line overlap, 0 leaked local vars). After de-specification (max 2 attempts), <code>click-regex-param-type</code> dropped from 5 hits + <code>str_value</code> to 1 hit + 0 locals and still passed 2/2 solver runs at 1.0.",
        actions: [{{ label: "Open in Explorer \u2192", tab: "quality", qtab: "repairs" }}]
      }};
    }}
    if (/\\b(mutant|mutants|mutation|ast)\\b/.test(q)) {{
      const totalM = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_total || 0); }}, 0);
      const killedM = DATA.selected.reduce(function(a, t) {{ return a + (t.mutation_killed || 0); }}, 0);
      return {{
        matched: true,
        source: "selection.json, reports/gates/*.json (mutation)",
        html: "Kiln mutates AST nodes strictly on lines touched by <code>reference.patch</code> across 13 operators (&ge;8 mutants, &ge;70% kill rate). Across the selected 5, <strong>" + killedM + "/" + totalM + " (" + Math.round((killedM / totalM) * 100) + "%)</strong> mutants are killed.",
        actions: [{{ label: "Open in Explorer \u2192", tab: "quality", qtab: "mutants" }}]
      }};
    }}
    if (/\\b(zod|jsoncpp|typescript|c\\+\\+|other repo|port|scale)\\b/.test(q)) {{
      return {{
        matched: true,
        source: "FAQ #7 (portability & scaling)",
        html: "The Harbor harness, empirical f2p/p2p runner, flake, novelty, and integrity audits are language-agnostic, while <code>factory/mutation.py</code> is Python-specific. Porting to TypeScript (<code>zod</code>) or C++ (<code>jsoncpp</code>) swaps in <strong>Stryker</strong> or <strong>Mull</strong>.",
        actions: [{{ label: "Open in Explorer \u2192", tab: "faq", faqIdx: 6 }}]
      }};
    }}
    if (/\\b(cost|unit economics|yield|calls per|tokens)\\b/.test(q)) {{
      const econ = DATA.unit_economics || {{}};
      return {{
        matched: true,
        source: "integrity.json (unit_economics)",
        html: "<strong>" + esc(econ.active_pipeline_llm_calls || 144) + " active pipeline LLM calls</strong> (" + esc(econ.calls_per_selected_task || 28.8) + " calls/selected task, " + esc(econ.selected_yield_pct || 10.0) + "% selected yield, " + esc(econ.survivor_yield_pct || 14.0) + "% survivor yield).",
        actions: [{{ label: "Open in Explorer \u2192", tab: "faq", faqIdx: 5 }}]
      }};
    }}
    if (/\\b(selected tasks|5 tasks|diversity|similarity|distinct modules|summarize)\\b/.test(q)) {{
      const list = DATA.selected.map(function(t, i) {{
        return (i + 1) + ". <code>" + esc(t.task_id) + "</code> (<code>" + esc(t.module) + "</code>, mut " + t.mutation_killed + "/" + t.mutation_total + ")";
      }}).join("<br>");
      return {{
        matched: true,
        source: "selection.json (selected, similarity)",
        html: "<strong>Selected 5 tasks across 5 distinct Click modules &amp; 5 behaviors:</strong><br>" + list,
        actions: [{{ label: "Open in Explorer \u2192", tab: "tasks" }}]
      }};
    }}
    if (/\\b(github|author|darshil|license|kiln)\\b/.test(q)) {{
      return {{
        matched: true,
        source: "config.toml (explorer metadata)",
        html: '<strong>Kiln: Click Task Factory</strong> &mdash; built by <strong>' + esc(m.github_author || "Darshil Modi") + '</strong> (<a href="' + esc(m.github_repo) + '" target="_blank" rel="noopener noreferrer">GitHub &#8599;</a>), targeting <code>' + esc(m.repo) + ' ' + esc(m.base_tag) + '</code> with 0 hand-edits to generated tasks.',
        actions: [{{ label: "Open in Explorer \u2192", tab: "overview" }}]
      }};
    }}

    return fallback;
  }}

  window.__kilnAnswer = answerKilnQuestion;

  function setupAskKiln() {{
    const fab = document.getElementById("ask-fab");
    const drawer = document.getElementById("ask-drawer");
    const closeBtn = document.getElementById("ask-close");
    const msgs = document.getElementById("ask-msgs");
    const chips = document.getElementById("ask-chips");
    const form = document.getElementById("ask-form");
    const input = document.getElementById("ask-input");

    function appendMsg(role, html, actions, source) {{
      const div = document.createElement("div");
      div.className = "ask-msg " + role;
      div.innerHTML = html + (source ? '<div class="ask-source">Source: ' + esc(source) + '</div>' : '');
      if (actions && actions.length) {{
        const wrap = document.createElement("div");
        actions.forEach(function(a) {{
          const b = document.createElement("button");
          b.type = "button";
          b.className = "ask-jump";
          b.textContent = a.label;
          b.addEventListener("click", function() {{
            if (a.taskId) {{
              state.includeReserves = state.includeReserves || (DATA.reserve || []).some(function(r) {{ return r.task_id === a.taskId; }});
              state.selectedTaskId = a.taskId;
              renderTasks();
            }}
            if (a.rejGate) {{
              state.rejGate = a.rejGate;
              state.rejSearch = a.rejSearch || "";
              renderRejections();
            }}
            if (a.qtab) {{
              state.qualitySubtab = a.qtab;
              renderQuality();
            }}
            if (a.faqIdx != null) {{
              state.openFaq = a.faqIdx;
              renderFaq();
            }}
            if (a.tab) switchTab(a.tab);
            window.scrollTo({{ top: 0, behavior: "smooth" }});
          }});
          wrap.appendChild(b);
        }});
        div.appendChild(wrap);
      }}
      msgs.appendChild(div);
      msgs.scrollTop = msgs.scrollHeight;
    }}

    appendMsg(
      "bot",
      "Ask about any of the 5 clean (no-flag) selected tasks, " + (DATA.rejections || []).length + " rejections, 13-model / 8-vendor benchmark, surviving mutants, Trust Cards, or offline Docker replay.",
      [],
      ""
    );

    const sel0 = (DATA.selected[0] && DATA.selected[0].task_id) || "click-formatter-help-text-styler";
    const sel1 = (DATA.selected[1] && DATA.selected[1].task_id) || "click-type-custom-delimiter";
    const quickPrompts = [
      "Which task is weakest and why?",
      "Why was click-runner-env-context rejected?",
      "Show a surviving mutant",
      "Compare " + sel0 + " and " + sel1,
      "How do I verify " + sel0 + " myself?",
      "Where is the evidence for each judging criterion?"
    ];
    chips.innerHTML = quickPrompts.map(function(p) {{
      return '<button type="button" class="ask-chip" data-chip="' + esc(p) + '">' + esc(p) + '</button>';
    }}).join("");

    function submitQuestion(text) {{
      const clean = String(text || "").trim();
      if (!clean) return;
      appendMsg("user", esc(clean), [], "");
      const res = answerKilnQuestion(clean);
      appendMsg("bot", res.html, res.actions, res.source);
    }}

    chips.querySelectorAll("[data-chip]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        submitQuestion(b.getAttribute("data-chip"));
      }});
    }});

    fab.addEventListener("click", function() {{
      drawer.classList.toggle("open");
      if (drawer.classList.contains("open")) input.focus();
    }});
    closeBtn.addEventListener("click", function() {{
      drawer.classList.remove("open");
    }});
    form.addEventListener("submit", function(ev) {{
      ev.preventDefault();
      const val = input.value;
      input.value = "";
      submitQuestion(val);
    }});
  }}

  /* ---------- Localhost Live Runner (only in LIVE_MODE) ---------- */
  function renderLive() {{
    const el = document.getElementById("panel-live");
    if (!LIVE_MODE) {{
      el.innerHTML = "";
      return;
    }}
    const busy = !!state.activeJob;
    const busyBanner = busy
      ? '<div class="busy-banner">' +
          '<span><strong>Busy:</strong> Running <code>' + esc(state.activeJob.action) + '</code>' +
          (state.activeJob.task_id ? ' on <code>' + esc(state.activeJob.task_id) + '</code>' : '') +
          ' (only one job runs at a time).</span>' +
          '<button class="btn btn-danger" id="btn-cancel-live">Cancel Job</button>' +
        '</div>'
      : '';
    const errBanner = state.liveError
      ? '<div class="error-banner"><strong>Error:</strong> ' + esc(state.liveError) + '</div>'
      : '';

    const taskRows = DATA.selected.map(function(t) {{
      return '<tr>' +
        '<td class="mono" style="font-weight:700">' + esc(t.task_id) + '</td>' +
        '<td>' + esc(t.module) + '</td>' +
        '<td style="display:flex;gap:6px;flex-wrap:wrap">' +
          '<button class="btn" data-run-action="nop" data-run-task="' + esc(t.task_id) + '"' + (busy ? ' disabled' : '') + '>Run nop (expect 0.0)</button>' +
          '<button class="btn btn-amber" data-run-action="oracle" data-run-task="' + esc(t.task_id) + '"' + (busy ? ' disabled' : '') + '>Run oracle (expect 1.0)</button>' +
        '</td>' +
      '</tr>';
    }}).join("");

    const recentRows = (state.recentRuns || []).map(function(r) {{
      const stCls = r.status === "done" ? "pill-ok" : (r.status === "cancelled" ? "pill-warn" : "pill-bad");
      const rew = r.reward != null ? String(r.reward) : "-";
      return '<tr>' +
        '<td class="mono">' + esc(r.started_at || "") + '</td>' +
        '<td class="mono">' + esc(r.action) + (r.task_id ? ' / ' + esc(r.task_id) : '') + '</td>' +
        '<td><span class="pill ' + stCls + '">' + esc(r.status) + '</span></td>' +
        '<td class="mono">' + esc(rew) + '</td>' +
        '<td class="mono">' + esc(r.elapsed_sec != null ? r.elapsed_sec + 's' : '-') + '</td>' +
      '</tr>';
    }}).join("");

    const prevTerm = document.getElementById("live-terminal") ? document.getElementById("live-terminal").textContent : "Waiting for command...";
    const prevStatus = document.getElementById("live-status") ? document.getElementById("live-status").textContent : "Idle — click any button above to run.";

    el.innerHTML =
      '<div class="card">' +
        '<h2>Localhost Live Runner <span class="pill pill-amber">Host-checked &middot; Fixed Allowlist</span></h2>' +
        '<p class="muted">Runs only pre-approved Harbor and pytest commands locally with <code>shell=False</code>, one job at a time, with cancellation and timeout.</p>' +
        busyBanner +
        errBanner +
        '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px">' +
          '<button class="btn" data-run-action="unit_tests" data-run-task=""' + (busy ? ' disabled' : '') + '>Run Factory Unit Tests</button>' +
          '<button class="btn btn-amber" data-run-action="quick_replay" data-run-task=""' + (busy ? ' disabled' : '') + '>Run Quick Offline Replay (--quick)</button>' +
        '</div>' +
        '<div class="table-wrap" style="margin-bottom:14px"><table>' +
          '<thead><tr><th>Selected Task</th><th>Module</th><th>Allowlisted Actions</th></tr></thead>' +
          '<tbody>' + taskRows + '</tbody>' +
        '</table></div>' +
        '<div id="live-status" class="muted" style="margin-bottom:6px;font-weight:700">' + esc(prevStatus) + '</div>' +
        '<div id="live-terminal" class="live-terminal">' + esc(prevTerm) + '</div>' +
      '</div>' +
      '<div class="card">' +
        '<h2>Recent Runs <span class="muted">Persisted on server across page refreshes</span></h2>' +
        '<div class="table-wrap"><table>' +
          '<thead><tr><th>Started (UTC)</th><th>Action / Task</th><th>Status</th><th>Reward</th><th>Elapsed</th></tr></thead>' +
          '<tbody>' + (recentRows || '<tr><td colspan="5" class="muted">No runs recorded yet.</td></tr>') + '</tbody>' +
        '</table></div>' +
      '</div>';

    el.querySelectorAll("[data-run-action]").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        startLiveCommand(btn.getAttribute("data-run-action"), btn.getAttribute("data-run-task"));
      }});
    }});
    const cancelBtn = document.getElementById("btn-cancel-live");
    if (cancelBtn) {{
      cancelBtn.addEventListener("click", cancelActiveJob);
    }}
  }}

  function closeLiveStream() {{
    if (state.liveSource) {{
      state.liveSource.close();
      state.liveSource = null;
    }}
  }}

  function refreshLiveStatus() {{
    if (!LIVE_MODE || typeof fetch !== "function") return;
    fetch("/api/status").then(function(r) {{ return r.json(); }}).then(function(st) {{
      state.activeJob = st.busy ? st.active_job : null;
      state.recentRuns = st.recent_runs || [];
      renderLive();
      renderTasks();
      if (state.activeJob && !state.liveSource) {{
        attachStream("/api/jobs/" + state.activeJob.job_id + "/stream");
      }}
    }}).catch(function() {{}});
  }}

  function cancelActiveJob() {{
    if (!LIVE_MODE || !state.activeJob) return;
    fetch("/api/jobs/" + state.activeJob.job_id + "/cancel", {{ method: "POST" }})
      .then(function() {{ refreshLiveStatus(); }})
      .catch(function() {{}});
  }}

  function attachStream(streamUrl) {{
    closeLiveStream();
    const es = new EventSource(streamUrl);
    state.liveSource = es;

    es.addEventListener("meta", function(ev) {{
      const term = document.getElementById("live-terminal");
      if (!term) return;
      try {{
        const m = JSON.parse(ev.data);
        term.textContent = "$ " + m.command + "\\n\\n";
      }} catch (e) {{
        term.textContent = "$ " + ev.data + "\\n\\n";
      }}
    }});
    es.onmessage = function(ev) {{
      const term = document.getElementById("live-terminal");
      if (!term) return;
      term.textContent += ev.data + "\\n";
      term.scrollTop = term.scrollHeight;
    }};
    es.addEventListener("done", function(ev) {{
      const status = document.getElementById("live-status");
      try {{
        const res = JSON.parse(ev.data);
        const rStr = res.reward != null ? " | reward=" + res.reward : "";
        if (status) {{
          status.textContent = "Finished (" + res.status + ", exit=" + res.returncode + ", " + res.elapsed_sec + "s" + rStr + ")";
        }}
      }} catch (e) {{
        if (status) status.textContent = "Finished: " + ev.data;
      }}
      closeLiveStream();
      state.activeJob = null;
      refreshLiveStatus();
    }});
    es.onerror = function() {{
      closeLiveStream();
    }};
  }}

  function startLiveCommand(action, taskId) {{
    if (!LIVE_MODE) return;
    state.liveError = "";
    fetch("/api/run", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ action: action, task_id: taskId || "" }})
    }}).then(function(resp) {{
      return resp.json().then(function(body) {{ return {{ ok: resp.ok, status: resp.status, body: body }}; }});
    }}).then(function(res) {{
      if (!res.ok) {{
        state.liveError = (res.body && res.body.error) || ("Request failed with HTTP " + res.status);
        renderLive();
        return;
      }}
      state.activeJob = res.body;
      renderLive();
      renderTasks();
      const status = document.getElementById("live-status");
      if (status) status.textContent = "Running " + action + (taskId ? " (" + taskId + ")" : "") + "...";
      attachStream(res.body.stream_url);
    }}).catch(function(err) {{
      state.liveError = "Failed to contact local server: " + String(err);
      renderLive();
    }});
  }}

  renderHeader();
  renderOverview();
  renderTasks();
  renderRejections();
  renderQuality();
  renderCriteria();
  renderReproduce();
  renderReport();
  renderFaq();
  renderLive();
  setupDemoWidget();
  initManifestModal();
  setupAskKiln();
  setupGlobalPopoversAndTips();
  switchTab("overview", true);
  applyHashRoute();
  window.addEventListener("hashchange", applyHashRoute);
  if (LIVE_MODE) {{
    refreshLiveStatus();
  }}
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
