"""Generate a self-contained static HTML report from pipeline selection, repairs & similarity."""

from __future__ import annotations

import html
from datetime import datetime, timezone
from pathlib import Path

from .config import Config


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val))


def _gate_badge(gate_map: dict, name: str) -> str:
    g = gate_map.get(name)
    if not g:
        return '<span class="badge muted">-</span>'
    if g.get("flagged"):
        rew = g.get("details", {}).get("solver_reward")
        cls = g.get("details", {}).get("failure_classification") or "flagged"
        hr = g.get("details", {}).get("harness_retry_count", 0)
        return f'<span class="badge warn">{_esc(cls)} ({rew}, hr={hr})</span>'
    if g.get("passed"):
        if name == "mutation":
            sc = g.get("details", {}).get("mutation_score") or 0.0
            k = g.get("details", {}).get("killed") or 0
            t = g.get("details", {}).get("total_mutants") or 0
            return f'<span class="badge pass">{sc:.2f} ({k}/{t})</span>'
        if name == "spec_check":
            rew = g.get("details", {}).get("solver_reward")
            hr = g.get("details", {}).get("harness_retry_count", 0)
            note = f" +{hr}r" if hr else ""
            return f'<span class="badge pass">PASS ({rew}{note})</span>'
        if name == "name_audit":
            n = len(g.get("details", {}).get("checked_identifiers", []))
            return f'<span class="badge pass">PASS ({n} ids)</span>'
        return '<span class="badge pass">PASS</span>'
    if name == "mutation":
        k = g.get("details", {}).get("killed") or 0
        t = g.get("details", {}).get("total_mutants") or 0
        return f'<span class="badge fail">FAIL ({k}/{t})</span>'
    return '<span class="badge fail">FAIL</span>'


def _sim_table(title: str, sim_block: dict, task_ids: list[str]) -> str:
    if not task_ids:
        return f"<p class='muted'>No tasks for {title}.</p>"
    mat = sim_block.get("matrix", {})
    head = "<th>Task</th>" + "".join(f"<th><code>{_esc(t)}</code></th>" for t in task_ids)
    rows = []
    for ti in task_ids:
        cells = []
        for tj in task_ids:
            v = mat.get(ti, {}).get(tj, 0.0)
            cls = "muted" if ti == tj else ("warn" if v >= 0.45 else "pass")
            cells.append(f'<td class="{cls}" style="text-align:center">{v:.2f}</td>')
        rows.append(f"<tr><th><code>{_esc(ti)}</code></th>{''.join(cells)}</tr>")
    return (
        f"<h3>{_esc(title)}</h3>"
        f"<p><small>{_esc(sim_block.get('metric', ''))} — "
        f"<strong>max off-diagonal:</strong> {sim_block.get('max_off_diagonal', 0.0):.3f}, "
        f"<strong>mean off-diagonal:</strong> {sim_block.get('mean_off_diagonal', 0.0):.3f}</small></p>"
        f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )


def build_html_report(
    cfg: Config,
    selection: dict,
    out_path: Path | None = None,
    tag_verification: dict | None = None,
    all_repairs: list[dict] | None = None,
) -> Path:
    out_path = out_path or (cfg.reports_dir / "report.html")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    counts = selection.get("counts", {})
    selected = selection.get("selected", [])
    reserve = selection.get("reserve", [])
    rejected = selection.get("rejected", [])
    all_records = selected + reserve + rejected

    total = len(all_records)
    packaged = sum(1 for r in all_records if r.get("rejection_gate") not in ("proposal_filter", "synthesis", "packaging"))
    passed_nop = sum(1 for r in all_records if any(g["gate"] == "nop_oracle" and g["passed"] for g in r.get("gates", [])))
    passed_flake = sum(1 for r in all_records if any(g["gate"] == "flake" and g["passed"] for g in r.get("gates", [])))
    passed_mut = sum(1 for r in all_records if any(g["gate"] == "mutation" and g["passed"] for g in r.get("gates", [])))
    passed_nov = sum(1 for r in all_records if any(g["gate"] == "novelty" and g["passed"] for g in r.get("gates", [])))
    passed_na = sum(1 for r in all_records if any(g["gate"] == "name_audit" and g["passed"] for g in r.get("gates", [])))
    passed_spec = sum(
        1 for r in all_records
        if any(g["gate"] == "spec_check" and not g.get("flagged") and (g.get("details", {}).get("solver_reward") or 0) >= 1.0 for g in r.get("gates", []))
    )

    def render_task_rows(items: list[dict], show_reason: bool = False) -> str:
        rows = []
        for r in items:
            gmap = {g["gate"]: g for g in r.get("gates", [])}
            extra = (
                f"<td><code>{_esc(r.get('rejection_gate'))}</code>: {_esc(r.get('rejection_reason'))}</td>"
                if show_reason
                else (
                    f"<td>{_gate_badge(gmap, 'nop_oracle')}</td>"
                    f"<td>{_gate_badge(gmap, 'flake')}</td>"
                    f"<td>{_gate_badge(gmap, 'mutation')}</td>"
                    f"<td>{_gate_badge(gmap, 'novelty')}</td>"
                    f"<td>{_gate_badge(gmap, 'name_audit')}</td>"
                    f"<td>{_gate_badge(gmap, 'spec_check')}</td>"
                    f"<td>{_esc(r.get('repairs_count', 0))}</td>"
                )
            )
            rows.append(
                "<tr>"
                f"<td><code>{_esc(r.get('task_id'))}</code><br><small>{_esc(r.get('title'))}</small></td>"
                f"<td><span class='pill'>{_esc(r.get('module'))}</span></td>"
                f"<td><code>{_esc(r.get('behavior_type'))}</code></td>"
                f"<td>{_esc(r.get('fail_to_pass_count', 0))} / {_esc(r.get('pass_to_pass_count', 0))}</td>"
                f"{extra}"
                "</tr>"
            )
        return "\n".join(rows) or '<tr><td colspan="11" class="muted">None</td></tr>'

    dm = selection.get("diversity_matrix", {})
    dm_mods = dm.get("modules", [])
    dm_behs = dm.get("behavior_types", [])
    dm_grid = dm.get("grid", {})
    dm_head = "<th>Module \\ Behavior</th>" + "".join(f"<th><code>{_esc(b)}</code></th>" for b in dm_behs)
    dm_rows = []
    for m in dm_mods:
        cells = []
        for b in dm_behs:
            ids = dm_grid.get(m, {}).get(b, [])
            if ids:
                cells.append(f"<td class='hit'>{', '.join(_esc(i) for i in ids)}</td>")
            else:
                cells.append("<td class='empty'>·</td>")
        dm_rows.append(f"<tr><th><span class='pill'>{_esc(m)}</span></th>{''.join(cells)}</tr>")

    sim = selection.get("similarity", {})
    sim_ids = sim.get("task_ids", [])
    patch_sim_html = _sim_table("Pairwise Patch Similarity", sim.get("patch_similarity", {}), sim_ids)
    inst_sim_html = _sim_table("Pairwise Instruction Similarity", sim.get("instruction_similarity", {}), sim_ids)

    repairs = all_repairs if all_repairs is not None else [
        rep for r in all_records for rep in r.get("repairs", [])
    ]
    repair_rows = []
    for rep in repairs:
        repair_rows.append(
            "<tr>"
            f"<td><code>{_esc(rep.get('task_id'))}</code> (#{_esc(rep.get('attempt'))})</td>"
            f"<td>{_esc(rep.get('trigger_reason'))}</td>"
            f"<td><code>{_esc(rep.get('missing_identifiers'))}</code></td>"
            f"<td>{_esc(rep.get('solver_reward_before'))} → <strong>{_esc(rep.get('solver_reward_after'))}</strong></td>"
            f"<td><details><summary>diff ({len((rep.get('diff') or '').splitlines())} lines)</summary>"
            f"<pre>{_esc((rep.get('diff') or '')[:3000])}</pre></details></td>"
            "</tr>"
        )
    repair_html = "\n".join(repair_rows) or '<tr><td colspan="5" class="muted">No automated instruction repairs were needed.</td></tr>'

    gen_role = cfg.llm.roles.get("generator")
    sol_role = cfg.llm.roles.get("solver")
    tag_note = (
        f"verified exact tag <code>{_esc(tag_verification['exact_tag'])}</code>"
        if tag_verification and tag_verification.get("verified")
        else f"<code>{_esc(cfg.repo['tag'])}</code>"
    )

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Click Task Factory — Validation, Similarity &amp; Diversity Report</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 28px auto; max-width: 1240px; color: #1f2937; background: #f9fafb; padding: 0 18px; }}
  h1, h2, h3 {{ color: #111827; }}
  h2 {{ margin-top: 32px; border-bottom: 1px solid #e5e7eb; padding-bottom: 6px; }}
  .meta {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 14px 18px; display: flex; flex-wrap: wrap; gap: 18px; font-size: 13px; }}
  .funnel {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 10px; margin: 16px 0; }}
  .card {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px; text-align: center; }}
  .card .num {{ font-size: 24px; font-weight: 700; color: #111827; }}
  .card .lbl {{ font-size: 11px; color: #6b7280; margin-top: 4px; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden; font-size: 13px; margin-bottom: 16px; }}
  th, td {{ border-bottom: 1px solid #e5e7eb; padding: 8px 9px; text-align: left; vertical-align: top; }}
  th {{ background: #f3f4f6; font-weight: 600; }}
  code {{ background: #f3f4f6; padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
  pre {{ background: #111827; color: #f3f4f6; padding: 10px; border-radius: 6px; overflow-x: auto; font-size: 11px; max-height: 260px; }}
  .pill {{ background: #e0e7ff; color: #3730a3; padding: 2px 8px; border-radius: 12px; font-weight: 600; font-size: 12px; }}
  .badge {{ display: inline-block; padding: 2px 7px; border-radius: 4px; font-weight: 600; font-size: 11px; white-space: nowrap; }}
  .pass {{ background: #dcfce7; color: #166534; }}
  .fail {{ background: #fee2e2; color: #991b1b; }}
  .warn {{ background: #fef3c7; color: #92400e; }}
  .muted {{ color: #9ca3af; }}
  .hit {{ background: #dcfce7; color: #166534; font-weight: 600; }}
  .empty {{ text-align: center; color: #d1d5db; }}
</style>
</head>
<body>
<h1>Click Task Factory — Validation, Similarity &amp; Diversity Report</h1>
<div class="meta">
  <div><strong>Repo:</strong> {_esc(cfg.repo['name'])} ({tag_note})</div>
  <div><strong>Base Commit:</strong> <code>{_esc(cfg.repo['commit'])}</code></div>
  <div><strong>Pinned Upstream:</strong> <code>{_esc(cfg.repo.get('upstream_commit', ''))[:12]}</code></div>
  <div><strong>Generator:</strong> <code>{_esc(gen_role.model if gen_role else '')}</code></div>
  <div><strong>Independent Solver:</strong> <code>{_esc(sol_role.model if sol_role else '')}</code></div>
  <div><strong>Seed / Mode:</strong> <code>{cfg.seed}</code> / <code>{_esc(cfg.llm.mode)}</code></div>
  <div><strong>Generated:</strong> {_esc(datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))}</div>
</div>

<h2>1. Quality Gauntlet Funnel</h2>
<div class="funnel">
  <div class="card"><div class="num">{total}</div><div class="lbl">Proposed</div></div>
  <div class="card"><div class="num">{packaged}</div><div class="lbl">Packaged (f2p/p2p)</div></div>
  <div class="card"><div class="num">{passed_nop}</div><div class="lbl">nop=0 &amp; oracle=1</div></div>
  <div class="card"><div class="num">{passed_flake}</div><div class="lbl">3x Flake Check</div></div>
  <div class="card"><div class="num">{passed_mut}</div><div class="lbl">Mutation (&ge;{cfg.gates.mutation_min_mutants} mut)</div></div>
  <div class="card"><div class="num">{passed_nov}</div><div class="lbl">Upstream + API Novelty</div></div>
  <div class="card"><div class="num">{passed_na}</div><div class="lbl">Static Name Audit</div></div>
  <div class="card"><div class="num">{passed_spec}</div><div class="lbl">2nd-Model Solved (1.0)</div></div>
  <div class="card"><div class="num">{counts.get('selected', 0)}</div><div class="lbl">Selected Final</div></div>
</div>

<h2>2. Selected Final Tasks ({len(selected)})</h2>
<p><small><strong>Ranking policy:</strong> {_esc(selection.get('ranking_policy', ''))}</small></p>
<table>
  <thead>
    <tr>
      <th>Task</th><th>Module</th><th>Behavior Type</th><th>f2p</th>
      <th>nop/oracle</th><th>3x Flake</th><th>Mutation (&ge;{cfg.gates.mutation_min_mutants})</th>
      <th>Novelty</th><th>Name Audit</th><th>2nd-Model Spec</th><th>Repairs</th>
    </tr>
  </thead>
  <tbody>{render_task_rows(selected)}</tbody>
</table>

<h2>3. Diversity Matrix (Selected Tasks)</h2>
<p>Covers <strong>{counts.get('distinct_modules_selected', 0)}</strong> distinct modules and <strong>{counts.get('distinct_behaviors_selected', 0)}</strong> distinct behavior types ({counts.get('selected_spec_passed', 0)}/{len(selected)} solved at 1.0 by the independent second model).</p>
<table>
  <thead><tr>{dm_head}</tr></thead>
  <tbody>{''.join(dm_rows) or '<tr><td class="muted">No selected tasks</td></tr>'}</tbody>
</table>

<h2>4. Patch &amp; Instruction Similarity (Selected Tasks)</h2>
{patch_sim_html}
{inst_sim_html}

<h2>5. Automated Instruction-Repair Log ({len(repairs)})</h2>
<p>Every automated repair rewrites only <code>instruction.md</code> (never <code>reference.patch</code> or tests) and re-runs the name audit and independent solver.</p>
<table>
  <thead><tr><th>Task / Attempt</th><th>Trigger</th><th>Missing Names</th><th>Solver Reward</th><th>Diff</th></tr></thead>
  <tbody>{repair_html}</tbody>
</table>

<h2>6. Reserve Tasks (Passed All Hard Gates, Not Selected: {len(reserve)})</h2>
<table>
  <thead>
    <tr>
      <th>Task</th><th>Module</th><th>Behavior Type</th><th>f2p</th>
      <th>nop/oracle</th><th>3x Flake</th><th>Mutation (&ge;{cfg.gates.mutation_min_mutants})</th>
      <th>Novelty</th><th>Name Audit</th><th>2nd-Model Spec</th><th>Repairs</th>
    </tr>
  </thead>
  <tbody>{render_task_rows(reserve)}</tbody>
</table>

<h2>7. Rejection Log ({len(rejected)})</h2>
<p>Every rejected candidate (including synthesis, packaging, weak mutation suites, and semantic duplicates of existing Click APIs) is preserved below with its exact gate and reason.</p>
<table>
  <thead>
    <tr><th>Task</th><th>Module</th><th>Behavior Type</th><th>f2p</th><th>Rejection Gate &amp; Reason</th></tr>
  </thead>
  <tbody>{render_task_rows(rejected, show_reason=True)}</tbody>
</table>
</body>
</html>
"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path
