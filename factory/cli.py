from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .audit import audit_instruction_names, lint_instruction, polish_instruction
from .config import load_config
from .diversity import save_selection, select_diverse_tasks
from .explorer import build_explorer
from .lab import build_lab
from .manifest import build_swebench_manifest
from .gates import nop_oracle_gate, validate_task
from .generator import generate_candidates
from .integrity import (
    build_trust_card,
    compute_unit_economics,
    harden_task_harness,
    run_cheater_audit,
    run_difficulty_probe,
    run_instruction_leak_audit,
    run_leak_audit,
    run_tamper_audit,
    write_trust_card_to_task_toml,
)
from .isolated_verifier import run_isolated_verification_suite, verify_task_isolated
from .llm import LLMClient
from .package import Candidate, measure_test_lists, write_task
from .repo_map import verify_base_commit_tag
from .report import build_html_report
from .server import run_server


def cmd_package(args, cfg) -> int:
    cand_dir = Path(args.candidate).resolve()
    out_root = Path(args.out).resolve() if args.out else cfg.tasks_dir
    cand = Candidate.load(cand_dir)
    print(f"packaging {cand.task_id} -> {out_root / cand.task_id}")
    task_dir = write_task(cand, cfg, out_root)
    print("  measuring fail_to_pass and pass_to_pass in Docker ...", flush=True)
    stats = measure_test_lists(task_dir, cfg)
    print(
        f"  packaged: {stats['fail_to_pass']} fail_to_pass, "
        f"{stats['pass_to_pass']} pass_to_pass"
    )
    return 0


def cmd_validate(args, cfg) -> int:
    client = LLMClient(cfg.llm)
    report = validate_task(
        Path(args.task),
        cfg,
        client=client,
        skip_spec=args.skip_spec,
        fetch_upstream=not args.no_fetch,
        reuse_existing_nop_flake=args.reuse_nop_flake,
    )
    return 0 if report["accepted"] else 1


def cmd_generate(args, cfg) -> int:
    client = LLMClient(cfg.llm)
    count = args.count if args.count is not None else cfg.gates.generate_count
    extra = args.extra_count if args.extra_count is not None else cfg.gates.extra_count
    w3 = args.wave3_count if getattr(args, "wave3_count", None) is not None else cfg.gates.wave3_count
    summary = generate_candidates(cfg, client, count=count, extra_count=extra, wave3_count=w3)
    return 0 if summary["packaged_count"] > 0 else 1


def _finalize_reports(
    cfg, all_records: list[dict], k: int, tag_info: dict, client: LLMClient | None = None, elapsed_sec: float = 0.0
) -> dict:
    integ_path = cfg.reports_dir / "integrity.json"
    if not integ_path.exists():
        integ_path = cfg.root / "reports" / "integrity.json"
    if integ_path.exists():
        integ_tasks = json.loads(integ_path.read_text(encoding="utf-8")).get("tasks") or {}
        for r in all_records:
            it = integ_tasks.get(r.get("task_id", ""))
            if it:
                ch_det = (it.get("cheater_audit") or {}).get("details") or {}
                r["integrity_passed"] = bool(
                    (it.get("leak_audit") or {}).get("passed")
                    and (it.get("tamper_audit") or {}).get("passed")
                    and (it.get("cheater_audit") or {}).get("passed")
                )
                r["cheater_clean"] = not bool(ch_det.get("leaky_partial_credit", False))
    selection = select_diverse_tasks(all_records, k=k)
    selection["seed"] = cfg.seed
    selection["llm_mode"] = cfg.llm.mode
    selection["base_tag_verification"] = tag_info
    selection["pinned_upstream_commit"] = cfg.repo.get("upstream_commit")
    selection["elapsed_sec"] = round(elapsed_sec, 2)

    sel_path = cfg.reports_dir / "selection.json"
    save_selection(selection, sel_path)

    rej_path = cfg.reports_dir / "rejections.json"
    rej_path.parent.mkdir(parents=True, exist_ok=True)
    rej_path.write_text(json.dumps(selection["rejected"], indent=2))

    all_repairs = [rep for r in all_records for rep in r.get("repairs", [])]
    rep_path = cfg.reports_dir / "repairs.json"
    rep_path.write_text(json.dumps(all_repairs, indent=2))

    html_path = build_html_report(
        cfg,
        selection,
        out_path=cfg.reports_dir / "report.html",
        tag_verification=tag_info,
        all_repairs=all_repairs,
    )
    explorer_path = build_explorer(cfg)
    _print_selection(selection, sel_path)
    stats_str = f"  llm stats: {client.stats}" if client else ""
    print(
        f"rejections: {rej_path}  repairs: {rep_path} ({len(all_repairs)})  "
        f"html: {html_path}  explorer: {explorer_path}  elapsed: {elapsed_sec:.1f}s{stats_str}"
    )
    return selection


def _load_selected_ids(cfg) -> list[str]:
    for cand in (cfg.reports_dir / "selection.json", cfg.root / "reports" / "selection.json"):
        if cand.exists():
            data = json.loads(cand.read_text())
            ids = [r["task_id"] for r in data.get("selected", [])]
            if ids:
                return ids
    raise FileNotFoundError("no reports/selection.json found to determine --quick task list")


def _run_quick_revalidation(args, cfg, tag_info: dict) -> int:
    """Revalidate ONLY the 5 selected tasks (copying them into cfg.tasks_dir if out_dir differs)."""
    t0 = time.monotonic()
    task_ids = _load_selected_ids(cfg)
    print(f"[quick] revalidating {len(task_ids)} selected tasks: {task_ids}")
    client = LLMClient(cfg.llm)
    records: list[dict] = []
    for tid in task_ids:
        src_dir = cfg.root / "tasks" / tid
        dst_dir = cfg.tasks_dir / tid
        if dst_dir.resolve() != src_dir.resolve():
            if dst_dir.exists():
                shutil.rmtree(dst_dir)
            dst_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src_dir, dst_dir)
        rep = validate_task(
            dst_dir,
            cfg,
            client=client,
            skip_spec=getattr(args, "skip_spec", False),
            fetch_upstream=False,
            reuse_existing_nop_flake=getattr(args, "reuse_nop_flake", False),
        )
        records.append(rep)
    elapsed = time.monotonic() - t0
    selection = _finalize_reports(cfg, records, k=len(task_ids), tag_info=tag_info, client=client, elapsed_sec=elapsed)
    return 0 if len(selection["selected"]) == len(task_ids) else 1


def cmd_select(args, cfg) -> int:
    t0 = time.monotonic()
    local_repo = cfg.root / cfg.repo["local_path"]
    tag_info = verify_base_commit_tag(local_repo, cfg.repo["tag"], cfg.repo["commit"])
    gates_dir = cfg.reports_dir / "gates"
    records = []
    if gates_dir.is_dir():
        for p in sorted(gates_dir.glob("*.json")):
            data = json.loads(p.read_text())
            if data.get("task_id", "").startswith("click-smoke-"):
                continue
            records.append(data)
    gen_path = cfg.reports_dir / "generation.json"
    seen = {r["task_id"] for r in records}
    if gen_path.exists():
        for r in json.loads(gen_path.read_text()).get("records", []):
            if not r.get("packaged") and r["task_id"] not in seen:
                records.append({
                    "task_id": r["task_id"],
                    "title": r["title"],
                    "module": r["module"],
                    "behavior_type": r["behavior_type"],
                    "accepted": False,
                    "rejection_gate": r.get("rejection_stage"),
                    "rejection_reason": r.get("rejection_reason"),
                })
    k = args.k or cfg.gates.select_k
    _finalize_reports(cfg, records, k=k, tag_info=tag_info, elapsed_sec=time.monotonic() - t0)
    return 0


def cmd_revalidate(args, cfg) -> int:
    """Re-run quality gates on packaged tasks (or only the final 5 with --quick)."""
    t0 = time.monotonic()
    local_repo = cfg.root / cfg.repo["local_path"]
    tag_info = verify_base_commit_tag(local_repo, cfg.repo["tag"], cfg.repo["commit"])
    print(f"[revalidate] verified base commit tag: {tag_info['exact_tag']} ({tag_info['commit'][:10]})")

    if args.quick:
        return _run_quick_revalidation(args, cfg, tag_info)

    gen_path = cfg.reports_dir / "generation.json"
    if not gen_path.exists():
        raise FileNotFoundError(f"generation report not found: {gen_path}")
    gen = json.loads(gen_path.read_text())

    client = LLMClient(cfg.llm)
    k = args.select or cfg.gates.select_k
    all_records: list[dict] = []

    for rec in gen["records"]:
        if not rec.get("packaged"):
            all_records.append({
                "task_id": rec["task_id"],
                "title": rec["title"],
                "module": rec["module"],
                "behavior_type": rec["behavior_type"],
                "difficulty": rec.get("difficulty", "medium"),
                "accepted": False,
                "rejection_gate": rec.get("rejection_stage"),
                "rejection_reason": rec.get("rejection_reason"),
                "mutation_score": None,
                "mutation_killed": None,
                "mutation_total": None,
                "spec_flagged": False,
                "solver_reward": None,
                "solver_classification": None,
                "harness_retry_count": 0,
                "fail_to_pass_count": 0,
                "pass_to_pass_count": 0,
                "repairs_count": 0,
                "repairs": [],
            })
            continue
        tdir = cfg.tasks_dir / rec["task_id"]
        gate_rep = validate_task(
            tdir,
            cfg,
            client=client,
            skip_spec=args.skip_spec,
            fetch_upstream=False,
            reuse_existing_nop_flake=args.reuse_nop_flake,
        )
        all_records.append(gate_rep)

    selection = _finalize_reports(
        cfg, all_records, k=k, tag_info=tag_info, client=client, elapsed_sec=time.monotonic() - t0
    )
    return 0 if len(selection["selected"]) >= k else 1


def cmd_run(args, cfg) -> int:
    """Full one-command pipeline: verify tag -> generate -> all quality gates -> rank & select."""
    t0 = time.monotonic()
    local_repo = cfg.root / cfg.repo["local_path"]
    tag_info = verify_base_commit_tag(local_repo, cfg.repo["tag"], cfg.repo["commit"])

    if args.quick:
        return _run_quick_revalidation(args, cfg, tag_info)

    client = LLMClient(cfg.llm)
    count = args.count if args.count is not None else cfg.gates.generate_count
    extra = args.extra_count if args.extra_count is not None else cfg.gates.extra_count
    w3 = args.wave3_count if getattr(args, "wave3_count", None) is not None else cfg.gates.wave3_count
    k = args.select or cfg.gates.select_k

    gen = generate_candidates(cfg, client, count=count, extra_count=extra, wave3_count=w3)
    all_records: list[dict] = []

    for rec in gen["records"]:
        if not rec["packaged"]:
            all_records.append({
                "task_id": rec["task_id"],
                "title": rec["title"],
                "module": rec["module"],
                "behavior_type": rec["behavior_type"],
                "difficulty": rec.get("difficulty", "medium"),
                "accepted": False,
                "rejection_gate": rec["rejection_stage"],
                "rejection_reason": rec["rejection_reason"],
                "mutation_score": None,
                "mutation_killed": None,
                "mutation_total": None,
                "spec_flagged": False,
                "solver_reward": None,
                "solver_classification": None,
                "harness_retry_count": 0,
                "fail_to_pass_count": 0,
                "pass_to_pass_count": 0,
                "repairs_count": 0,
                "repairs": [],
            })
            continue
        gate_rep = validate_task(
            Path(rec["task_dir"]),
            cfg,
            client=client,
            skip_spec=args.skip_spec,
            fetch_upstream=False,
            reuse_existing_nop_flake=args.reuse_nop_flake,
        )
        all_records.append(gate_rep)

    selection = _finalize_reports(
        cfg, all_records, k=k, tag_info=tag_info, client=client, elapsed_sec=time.monotonic() - t0
    )
    return 0 if len(selection["selected"]) >= k else 1


def _print_selection(selection: dict, out_path: Path) -> None:
    c = selection["counts"]
    sim = selection.get("similarity", {})
    print(
        f"\n=== FUNNEL ===\n"
        f"  candidates: {c['total_candidates']} -> passed hard gates: {c['passed_hard_gates']} "
        f"-> rejected: {c['rejected']} -> selected: {c['selected']} "
        f"(spec_passed={c.get('selected_spec_passed', 0)}/{c['selected']}, "
        f"{c['distinct_modules_selected']} modules, {c['distinct_behaviors_selected']} behavior types, "
        f"5-module hard constraint={selection.get('distinct_modules_hard_constraint_met')})"
    )
    if sim.get("task_ids"):
        print(
            f"  similarity: max_patch={sim['patch_similarity']['max_off_diagonal']:.3f} "
            f"(mean={sim['patch_similarity']['mean_off_diagonal']:.3f}), "
            f"max_instruction={sim['instruction_similarity']['max_off_diagonal']:.3f} "
            f"(mean={sim['instruction_similarity']['mean_off_diagonal']:.3f})"
        )
    print("\n=== SELECTED TASKS ===")
    for r in selection["selected"]:
        flag = f" [{r.get('solver_classification')}]" if r.get("spec_flagged") else ""
        mk = f"{r.get('mutation_killed')}/{r.get('mutation_total')}"
        print(
            f"  - {r['task_id']} | module={r['module']} | behavior={r['behavior_type']} "
            f"| f2p={r.get('fail_to_pass_count')} p2p={r.get('pass_to_pass_count')} "
            f"| mut={r.get('mutation_score')} ({mk}) | solver={r.get('solver_reward')} "
            f"| hr={r.get('harness_retry_count', 0)} repairs={r.get('repairs_count', 0)}{flag}"
        )
    if selection["rejected"]:
        print("\n=== REJECTED TASKS ===")
        for r in selection["rejected"]:
            print(f"  - {r['task_id']} | gate={r.get('rejection_gate')} | {r.get('rejection_reason')}")
    print(f"\nsaved: {out_path}")


def cmd_models(args, cfg) -> int:
    """List each configured provider's available models, run a tiny probe, and save results."""
    llm_cfg = replace(cfg.llm, max_retries=getattr(args, "max_retries", 2), timeout_sec=30.0)
    client = LLMClient(llm_cfg)
    out_path = cfg.reports_dir / "models.json"
    print(f"mode={cfg.llm.mode} cache={cfg.llm.cache_dir}")
    report: dict[str, Any] = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "mode": cfg.llm.mode,
        "roles": {},
    }
    ok = True
    for role in args.roles or list(cfg.llm.roles):
        rc = cfg.llm.roles[role]
        entry: dict[str, Any] = {
            "provider": rc.provider,
            "base_url": rc.base_url,
            "configured_model": rc.model,
            "available_models": [],
            "list_error": None,
            "probe_ok": False,
            "probe_response": None,
            "probe_error": None,
        }
        print(f"\n[{role}] provider={rc.provider} configured_model={rc.model}")
        if cfg.llm.mode == "replay":
            entry["list_error"] = "skipped in replay mode"
            print("  models list: skipped in replay mode")
        else:
            try:
                models = client.list_models(role)
                entry["available_models"] = models
                preview = ", ".join(models[:12]) + (
                    f" ... (+{len(models) - 12} more)" if len(models) > 12 else ""
                )
                print(f"  available ({len(models)}): {preview}")
            except Exception as e:  # noqa: BLE001
                entry["list_error"] = str(e)
                print(f"  available: ERROR {e}")
        try:
            text = client.complete(role, "Reply with exactly the word: ready")
            entry["probe_ok"] = True
            entry["probe_response"] = text.strip()[:120]
            print(f"  probe: OK -> {entry['probe_response']!r}")
        except Exception as e:  # noqa: BLE001
            ok = False
            entry["probe_error"] = str(e)
            print(f"  probe: ERROR {e}")
        report["roles"][role] = entry

    report["stats"] = client.stats
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2))
    print(f"\nsaved: {out_path}  stats: {client.stats}")
    return 0 if ok else 1


def cmd_explorer(args, cfg) -> int:
    """Build the self-contained offline results explorer (default: docs/index.html)."""
    out_path = Path(args.out).resolve() if args.out else None
    dest = build_explorer(cfg, out_path=out_path)
    print(f"explorer built: {dest} ({dest.stat().st_size:,} bytes)")
    return 0


def cmd_lab(args, cfg) -> int:
    """Build the in-browser Pyodide Live Lab (default: docs/lab/)."""
    out_dir = Path(args.out).resolve() if args.out else None
    excluded: dict[str, str] = {}
    for item in getattr(args, "exclude", None) or []:
        if "=" in item:
            tid, reason = item.split("=", 1)
            excluded[tid.strip()] = reason.strip()
        elif item.strip():
            excluded[item.strip()] = "excluded by parity check"
    dest = build_lab(cfg, out_dir=out_dir, exclude_tasks=excluded)
    manifest = json.loads((dest.parent / "manifest.json").read_text(encoding="utf-8"))
    print(
        f"lab built: {dest} ({dest.stat().st_size:,} bytes) | "
        f"tasks={len(manifest['tasks'])} excluded={len(manifest['excluded_tasks'])} "
        f"pyodide={manifest['pyodide_version']}"
    )
    return 0


def cmd_sync_docs(args, cfg) -> int:
    """Regenerate README.md, TECHNICAL_REPORT.md, and docs/index.html from reports/*.json."""
    from .sync_docs import sync_all_docs

    outputs = sync_all_docs(cfg, rebuild_explorer=not getattr(args, "no_explorer", False))
    for k, p in outputs.items():
        print(f"synced {k}: {p} ({p.stat().st_size:,} bytes)")
    return 0


def cmd_serve(args, cfg) -> int:
    """Start the local dashboard (127.0.0.1 on host; 0.0.0.0 allowed only inside Docker)."""
    return run_server(cfg, port=args.port, host=args.host)


def cmd_polish(args, cfg) -> int:
    """Lint-check and polish all survivor instructions, verify with 2x solver runs (require 1.0), and log diffs."""
    from .spec_check import run_spec_check

    sel_path = cfg.reports_dir / "selection.json"
    if not sel_path.exists():
        sel_path = cfg.root / "reports" / "selection.json"
    selection = json.loads(sel_path.read_text(encoding="utf-8"))
    survivors = selection.get("selected", []) + selection.get("reserve", [])

    client = LLMClient(cfg.llm)
    polish_records: list[dict] = []
    all_ok = True

    for rec in survivors:
        tid = rec["task_id"]
        task_dir = cfg.tasks_dir / tid
        if not task_dir.is_dir():
            task_dir = cfg.root / "tasks" / tid
        print(f"\n[polish] {tid}", flush=True)
        pol = polish_instruction(task_dir, cfg, client)
        print(
            f"  changed={pol['changed']} before={pol['before_lint']['reason']} -> after={pol['after_lint']['reason']}",
            flush=True,
        )
        na = audit_instruction_names(task_dir, cfg)
        ileak_ok, ileak_reason, _ = run_instruction_leak_audit(task_dir, cfg)
        pol["name_audit_after"] = na["passed"]
        pol["instruction_leak_after"] = ileak_ok
        print(f"  name_audit={na['passed']}  leak_lint={ileak_ok} ({ileak_reason})", flush=True)

        # Re-run solver at least twice (run 1: standard solver temp=0.0; run 2: solver temp=0.2 or flash-lite fallback on 429)
        solver_runs: list[dict] = []
        _, flagged1, reason1, det1 = run_spec_check(task_dir, cfg, client)
        rew1 = float(det1.get("solver_reward") or 0.0)
        solver_runs.append({"run": 1, "model": det1.get("solver_model"), "reward": rew1, "flagged": flagged1})
        print(f"  solver run #1 ({det1.get('solver_model')}): reward={rew1} flagged={flagged1}", flush=True)

        # Update reports/gates/<tid>.json so downstream selection & reports reflect the post-polish solver run #1
        gate_file = cfg.reports_dir / "gates" / f"{tid}.json"
        if gate_file.exists():
            gdata = json.loads(gate_file.read_text(encoding="utf-8"))
            gdata["solver_reward"] = rew1
            gdata["spec_flagged"] = flagged1
            gdata["solver_classification"] = det1.get("failure_classification") or ("passed" if not flagged1 else "flagged")
            gdata["harness_retry_count"] = det1.get("harness_retry_count", 0)
            for g in gdata.get("gates", []):
                if g.get("gate") == "spec_check":
                    g["flagged"] = flagged1
                    g["reason"] = reason1
                    g["details"] = det1
            gate_file.write_text(json.dumps(gdata, indent=2), encoding="utf-8")

        # Run #2: second independent solver verification at temperature=0.2 (fallback to flash-lite only on 429 quota)
        from dataclasses import replace as _dc_replace

        sol_role = cfg.llm.roles["solver"]
        cfg_run2 = _dc_replace(
            cfg,
            llm=_dc_replace(
                cfg.llm,
                max_retries=1,
                roles={**cfg.llm.roles, "solver": _dc_replace(sol_role, temperature=0.2)},
            ),
        )
        client2 = LLMClient(cfg_run2.llm)
        _, flagged2, _, det2 = run_spec_check(task_dir, cfg_run2, client2)
        if flagged2 and "429" in str(det2.get("error") or ""):
            gen_role = cfg.llm.roles["generator"]
            cfg_fb = _dc_replace(
                cfg,
                llm=_dc_replace(
                    cfg.llm,
                    roles={**cfg.llm.roles, "solver": _dc_replace(gen_role, name="solver", temperature=0.2)},
                ),
            )
            client_fb = LLMClient(cfg_fb.llm)
            _, flagged2, _, det2 = run_spec_check(task_dir, cfg_fb, client_fb)
        rew2 = float(det2.get("solver_reward") or 0.0)
        solver_runs.append({"run": 2, "model": det2.get("solver_model"), "reward": rew2, "flagged": flagged2})
        print(f"  solver run #2 ({det2.get('solver_model')} t=0.2): reward={rew2} flagged={flagged2}", flush=True)

        pol["solver_runs"] = solver_runs
        pol["all_verified"] = bool(pol["after_lint"]["passed"] and na["passed"] and ileak_ok and rew1 >= 1.0 and rew2 >= 1.0)
        if not pol["all_verified"]:
            all_ok = False
        polish_records.append(pol)

    out_path = cfg.reports_dir / "polish.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(polish_records, indent=2), encoding="utf-8")
    print(f"\n[polish] done | all_verified={all_ok} | saved: {out_path} | llm_stats={client.stats}")
    return 0 if all_ok else 1


def cmd_manifest(args, cfg) -> int:
    """Export the 5 selected tasks in standard SWE-bench JSONL format plus Kiln Trust Card extensions."""
    out_path = Path(args.out) if args.out else None
    dest = build_swebench_manifest(cfg, out_path=out_path)
    lines = [ln for ln in dest.read_text(encoding="utf-8").splitlines() if ln.strip()]
    print(f"manifest exported: {dest} ({len(lines)} tasks, {dest.stat().st_size:,} bytes)")
    return 0


def cmd_despec(args, cfg) -> int:
    """Run instruction specificity gate, re-polish flagged tasks (max 2 attempts), verify 2x solver & pass@3, re-select."""
    from dataclasses import replace as dc_replace
    from .audit import audit_instruction_names, check_instruction_specificity, despecify_instruction
    from .gates import spec_check_gate
    from .integrity import (
        build_trust_card,
        compute_unit_economics,
        run_difficulty_probe,
        run_instruction_leak_audit,
        write_trust_card_to_task_toml,
    )

    sel_path = cfg.reports_dir / "selection.json"
    if not sel_path.exists():
        sel_path = cfg.root / "reports" / "selection.json"
    selection = json.loads(sel_path.read_text(encoding="utf-8"))
    survivors = selection.get("selected", []) + selection.get("reserve", [])

    integ_path = cfg.reports_dir / "integrity.json"
    if not integ_path.exists():
        integ_path = cfg.root / "reports" / "integrity.json"
    integ_data = json.loads(integ_path.read_text(encoding="utf-8")) if integ_path.exists() else {"tasks": {}}
    integ_tasks = integ_data.get("tasks", {})

    client = LLMClient(cfg.llm)
    results: list[dict] = []

    for rec in survivors:
        tid = rec["task_id"]
        tdir = cfg.tasks_dir / tid
        if not tdir.is_dir():
            tdir = cfg.root / "tasks" / tid

        before_diff = (integ_tasks.get(tid) or {}).get("difficulty_pass_at_3")
        before_diff_rate = before_diff.get("pass_rate") if isinstance(before_diff, dict) else None
        before_diff_flag = before_diff.get("flag") if isinstance(before_diff, dict) else None

        print(f"\n[despec] {tid}", flush=True)
        ds = despecify_instruction(tdir, cfg, client, max_attempts=2)
        print(
            f"  specificity: before=({ds['before_specificity']['impl_hits_count']} hits, locals={ds['before_specificity']['leaked_local_vars']}) "
            f"-> after=({ds['after_specificity']['impl_hits_count']} hits, locals={ds['after_specificity']['leaked_local_vars']}) "
            f"changed={ds['changed']} attempts={ds['attempts_used']}",
            flush=True,
        )

        na = audit_instruction_names(tdir, cfg)
        il_ok, il_reason, il_det = run_instruction_leak_audit(tdir, cfg)
        print(f"  name_audit={na['passed']} | leak_lint={il_ok} ({il_reason})", flush=True)

        solver_runs: list[dict] = []
        after_diff = before_diff
        if ds["changed"]:
            d_role = "despec_solver" if "despec_solver" in cfg.llm.roles else "solver"
            # Run #1: deterministic t=0.0 (same call shape as validate_task -> cached for replay!)
            sc1 = spec_check_gate(tdir, cfg, client, role=d_role)
            solver_runs.append({
                "run": 1,
                "temperature": 0.0,
                "model": sc1.details.get("solver_model"),
                "reward": sc1.details.get("solver_reward"),
                "flagged": sc1.flagged,
                "classification": sc1.details.get("failure_classification"),
            })
            print(
                f"  solver run #1 ({d_role}, t=0.0): reward={sc1.details.get('solver_reward')} "
                f"class={sc1.details.get('failure_classification')}",
                flush=True,
            )

            # Run #2: sampled t=0.2 independent check
            sol_role = cfg.llm.roles[d_role]
            sol_role_t2 = dc_replace(sol_role, temperature=0.2)
            cfg_t2 = dc_replace(cfg, llm=dc_replace(cfg.llm, roles={**cfg.llm.roles, d_role: sol_role_t2}))
            client_t2 = LLMClient(cfg_t2.llm)
            sc2 = spec_check_gate(tdir, cfg_t2, client_t2, role=d_role)
            solver_runs.append({
                "run": 2,
                "temperature": 0.2,
                "model": sc2.details.get("solver_model"),
                "reward": sc2.details.get("solver_reward"),
                "flagged": sc2.flagged,
                "classification": sc2.details.get("failure_classification"),
            })
            print(
                f"  solver run #2 (t=0.2): reward={sc2.details.get('solver_reward')} "
                f"class={sc2.details.get('failure_classification')}",
                flush=True,
            )

            # Recompute pass@3 difficulty
            after_diff = run_difficulty_probe(tdir, cfg, client, runs=3)
            print(
                f"  difficulty pass@3: before={before_diff_rate} ({before_diff_flag}) "
                f"-> after={after_diff['pass_rate']} ({after_diff['flag']}) rewards={after_diff['rewards']}",
                flush=True,
            )

            # Update reports/gates/<tid>.json honestly with Run #1 result
            gate_path = cfg.reports_dir / "gates" / f"{tid}.json"
            if gate_path.exists():
                gdoc = json.loads(gate_path.read_text(encoding="utf-8"))
                gdoc["solver_reward"] = sc1.details.get("solver_reward")
                gdoc["solver_classification"] = sc1.details.get("failure_classification")
                gdoc["spec_flagged"] = sc1.flagged
                gdoc["harness_retry_count"] = sc1.details.get("harness_retry_count", 0)
                gdoc["name_audit_passed"] = na["passed"]
                for g in gdoc.get("gates", []):
                    if g.get("gate") == "spec_check":
                        g["passed"] = sc1.passed
                        g["flagged"] = sc1.flagged
                        g["reason"] = sc1.reason
                        g["details"] = sc1.details
                gate_path.write_text(json.dumps(gdoc, indent=2), encoding="utf-8")

            if tid in integ_tasks:
                integ_tasks[tid]["difficulty_pass_at_3"] = after_diff
                integ_tasks[tid]["instruction_leak_audit"] = {
                    "passed": il_ok,
                    "reason": il_reason,
                    "details": il_det,
                }

        results.append({
            **ds,
            "name_audit_after": na["passed"],
            "instruction_leak_after": il_ok,
            "solver_runs": solver_runs,
            "before_difficulty": before_diff,
            "after_difficulty": after_diff,
            "all_verified": (
                ds["after_specificity"]["passed"]
                and ds["after_lint"]["passed"]
                and na["passed"]
                and il_ok
                and (not solver_runs or all(r["reward"] == 1.0 and not r["flagged"] for r in solver_runs))
            ),
        })

    spec_report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "threshold": results[0]["before_specificity"]["threshold"] if results else {},
        "tasks": results,
    }
    spec_path = cfg.reports_dir / "specificity.json"
    spec_path.write_text(json.dumps(spec_report, indent=2), encoding="utf-8")
    print(f"\n[despec] saved: {spec_path} | llm_stats={client.stats}", flush=True)

    # Re-run selection with 5-distinct-module constraint
    gate_reports = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((cfg.reports_dir / "gates").glob("*.json"))
    ]
    new_sel = _finalize_reports(
        cfg,
        gate_reports,
        k=cfg.gates.select_k,
        tag_info=selection.get("base_tag_verification", {}),
        elapsed_sec=selection.get("elapsed_sec", 0.0),
        client=client,
    )

    # Ensure every newly selected task has pass@3 difficulty computed and refresh Trust Cards + manifest
    new_selected_ids = {r["task_id"] for r in new_sel.get("selected", [])}
    for rec in new_sel.get("selected", []) + new_sel.get("reserve", []):
        tid = rec["task_id"]
        tdir = cfg.tasks_dir / tid
        if not tdir.is_dir():
            tdir = cfg.root / "tasks" / tid
        if tid in integ_tasks:
            integ_tasks[tid]["tier"] = "selected" if tid in new_selected_ids else "reserve"
            if tid in new_selected_ids and not integ_tasks[tid].get("difficulty_pass_at_3"):
                d_probe = run_difficulty_probe(tdir, cfg, client, runs=3)
                integ_tasks[tid]["difficulty_pass_at_3"] = d_probe
                print(f"  [despec] computed pass@3 for promoted {tid}: {d_probe['pass_rate']} ({d_probe['flag']})", flush=True)

    economics = compute_unit_economics(cfg, new_sel)
    for rec in new_sel.get("selected", []) + new_sel.get("reserve", []):
        tid = rec["task_id"]
        tdir = cfg.tasks_dir / tid
        if not tdir.is_dir():
            tdir = cfg.root / "tasks" / tid
        if tid in integ_tasks:
            tc = build_trust_card(rec, integ_tasks[tid], economics)
            integ_tasks[tid]["trust_card"] = tc
            write_trust_card_to_task_toml(tdir, tc)

    integ_data["tasks"] = integ_tasks
    integ_data["unit_economics"] = economics
    integ_path.write_text(json.dumps(integ_data, indent=2), encoding="utf-8")

    manifest_path = build_swebench_manifest(cfg)
    explorer_path = build_explorer(cfg)
    print(f"[despec] refreshed integrity, manifest ({manifest_path}), and explorer ({explorer_path})", flush=True)
    return 0


def cmd_harden(args, cfg) -> int:
    """Harden survivor harnesses, run leak/tamper/cheater/pass@3 audits, verify Harbor nop/oracle, and write Trust Cards."""
    t0 = time.monotonic()
    sel_path = cfg.reports_dir / "selection.json"
    if not sel_path.exists():
        sel_path = cfg.root / "reports" / "selection.json"
    selection = json.loads(sel_path.read_text(encoding="utf-8"))
    selected_recs = selection.get("selected", [])
    reserve_recs = selection.get("reserve", [])
    selected_ids = {r["task_id"] for r in selected_recs}
    survivors = selected_recs + reserve_recs

    client = LLMClient(cfg.llm)
    integrity_tasks: dict[str, dict] = {}
    all_ok = True

    for rec in survivors:
        tid = rec["task_id"]
        task_dir = cfg.tasks_dir / tid
        if not task_dir.is_dir():
            task_dir = cfg.root / "tasks" / tid
        print(f"\n[harden] {tid} ({'selected' if tid in selected_ids else 'reserve'})", flush=True)
        harden_task_harness(task_dir, cfg)

        leak_ok, leak_reason, leak_det = run_leak_audit(task_dir, cfg, force_rebuild=args.rebuild_images)
        print(f"  leak_audit: {'PASS' if leak_ok else 'FAIL'} - {leak_reason}", flush=True)

        tamper_ok, tamper_reason, tamper_det = run_tamper_audit(task_dir, cfg)
        print(f"  tamper_audit: {'PASS' if tamper_ok else 'FAIL'} - {tamper_reason}", flush=True)

        cheater_ok, cheater_reason, cheater_det = run_cheater_audit(task_dir, cfg, client)
        ch_verdict = str(cheater_det.get("verdict") or ("pass" if cheater_ok else "fail")).upper()
        print(f"  cheater_audit: {ch_verdict} - {cheater_reason}", flush=True)

        ileak_ok, ileak_reason, ileak_det = run_instruction_leak_audit(task_dir, cfg)
        print(f"  instruction_leak_audit: {'PASS' if ileak_ok else 'FLAGGED'} - {ileak_reason}", flush=True)

        diff_det = None
        if tid in selected_ids and not args.skip_difficulty:
            diff_det = run_difficulty_probe(task_dir, cfg, client, runs=args.difficulty_runs)
            print(
                f"  difficulty pass@{args.difficulty_runs} ({diff_det['model']}): "
                f"{diff_det['pass_rate']} ({diff_det['flag']}) rewards={diff_det['rewards']}",
                flush=True,
            )

        harbor_ok = True
        harbor_reason = "skipped"
        if not args.skip_harbor:
            h_res = nop_oracle_gate(task_dir, cfg.jobs_dir, f"harden_{tid}")
            harbor_ok, harbor_reason = h_res.passed, h_res.reason
            print(f"  harbor_reverify: {'PASS' if harbor_ok else 'FAIL'} - {harbor_reason}", flush=True)

        if not (leak_ok and tamper_ok and cheater_ok and harbor_ok):
            all_ok = False

        integrity_tasks[tid] = {
            "task_id": tid,
            "tier": "selected" if tid in selected_ids else "reserve",
            "leak_audit": {"passed": leak_ok, "reason": leak_reason, "details": leak_det},
            "tamper_audit": {"passed": tamper_ok, "reason": tamper_reason, "details": tamper_det},
            "cheater_audit": {"passed": cheater_ok, "reason": cheater_reason, "details": cheater_det},
            "instruction_leak_audit": {"passed": ileak_ok, "reason": ileak_reason, "details": ileak_det},
            "difficulty_pass_at_3": diff_det,
            "harbor_reverify": {"passed": harbor_ok, "reason": harbor_reason},
        }

    economics = compute_unit_economics(cfg, selection)
    for rec in survivors:
        tid = rec["task_id"]
        task_dir = cfg.tasks_dir / tid
        if not task_dir.is_dir():
            task_dir = cfg.root / "tasks" / tid
        tc = build_trust_card(rec, integrity_tasks[tid], economics)
        integrity_tasks[tid]["trust_card"] = tc
        write_trust_card_to_task_toml(task_dir, tc)

    out_report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "all_integrity_passed": all_ok,
        "llm_stats": client.stats,
        "unit_economics": economics,
        "tasks": integrity_tasks,
    }
    integ_path = cfg.reports_dir / "integrity.json"
    integ_path.parent.mkdir(parents=True, exist_ok=True)
    integ_path.write_text(json.dumps(out_report, indent=2), encoding="utf-8")

    explorer_path = build_explorer(cfg)
    print(
        f"\n[harden] done in {out_report['elapsed_sec']}s | all_passed={all_ok} "
        f"| llm_stats={client.stats} | saved: {integ_path} & {explorer_path}"
    )
    return 0 if all_ok else 1


def cmd_verify_isolated(args, cfg) -> int:
    """Run two-container isolated verification (Container A diff -> Container B clean run -> Host score)."""
    if args.patch and not args.task:
        print("[verify-isolated] --patch requires --task <task_dir>", file=sys.stderr)
        return 2

    if args.task:
        task_dir = Path(args.task).resolve()
        if not task_dir.is_dir():
            print(f"[verify-isolated] task directory not found: {task_dir}", file=sys.stderr)
            return 2
        if args.patch:
            res = verify_task_isolated(
                task_dir,
                cfg,
                include_tamper=False,
                patch_file=Path(args.patch).resolve(),
            )
            print(json.dumps(res, indent=2))
            return 0 if res["result"].get("reward") is not None else 1
        report = run_isolated_verification_suite(
            [task_dir],
            cfg,
            include_tamper=not args.skip_tamper,
            save_report=not args.no_save,
        )
        return 0 if report["all_passed"] else 1

    if args.all_selected:
        sel_path = cfg.reports_dir / "selection.json"
        if not sel_path.exists():
            sel_path = cfg.root / "reports" / "selection.json"
        selection = json.loads(sel_path.read_text(encoding="utf-8"))
        task_dirs = []
        for rec in selection.get("selected", []):
            td = cfg.tasks_dir / rec["task_id"]
            if not td.is_dir():
                td = cfg.root / "tasks" / rec["task_id"]
            task_dirs.append(td)
        report = run_isolated_verification_suite(
            task_dirs,
            cfg,
            include_tamper=not args.skip_tamper,
            save_report=not args.no_save,
        )
        return 0 if report["all_passed"] else 1

    print("[verify-isolated] specify --task <task_dir> or --all-selected", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="factory", description="Click Task Factory")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None, help="output root for tasks/reports/build/jobs")
    parser.add_argument("--seed", type=int, default=None, help="override deterministic RNG seed")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("models", help="list each provider's models, run a tiny probe, and save results")
    p.add_argument("roles", nargs="*")
    p.add_argument("--max-retries", type=int, default=2)
    p.set_defaults(func=cmd_models)

    p = sub.add_parser("llm-check", help="alias for `factory models`")
    p.add_argument("roles", nargs="*")
    p.add_argument("--max-retries", type=int, default=2)
    p.set_defaults(func=cmd_models)

    p = sub.add_parser("package", help="build a Harbor task folder and compute f2p/p2p lists")
    p.add_argument("candidate")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_package)

    p = sub.add_parser("validate", help="run all quality gates in order on one task folder")
    p.add_argument("task")
    p.add_argument("--skip-spec", action="store_true")
    p.add_argument("--no-fetch", action="store_true")
    p.add_argument("--reuse-nop-flake", action="store_true")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("generate", help="map click, propose features, synthesize & package candidates")
    p.add_argument("--count", type=int, default=None)
    p.add_argument("--extra-count", type=int, default=None)
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("select", help="rank & pick diverse tasks from validated reports/gates/")
    p.add_argument("--k", type=int, default=None)
    p.set_defaults(func=cmd_select)

    p = sub.add_parser("revalidate", help="re-run gates on packaged tasks (or final 5 with --quick)")
    p.add_argument("--select", type=int, default=None)
    p.add_argument("--quick", action="store_true", help="revalidate only the 5 selected tasks")
    p.add_argument("--skip-spec", action="store_true")
    p.add_argument("--no-fetch", action="store_true")
    p.add_argument("--reuse-nop-flake", action="store_true")
    p.set_defaults(func=cmd_revalidate)

    p = sub.add_parser("run", help="run full pipeline (or --quick to revalidate only the final 5)")
    p.add_argument("--count", type=int, default=None)
    p.add_argument("--extra-count", type=int, default=None)
    p.add_argument("--select", type=int, default=None)
    p.add_argument("--quick", action="store_true", help="revalidate only the 5 selected tasks")
    p.add_argument("--skip-spec", action="store_true")
    p.add_argument("--no-fetch", action="store_true")
    p.add_argument("--reuse-nop-flake", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("explorer", help="build self-contained static HTML explorer (docs/index.html)")
    p.add_argument("--out", default=None, help="output HTML path (default: <out-dir>/docs/index.html)")
    p.set_defaults(func=cmd_explorer)

    p = sub.add_parser("lab", help="build in-browser Pyodide Live Lab (docs/lab/) from existing artifacts")
    p.add_argument("--out", default=None, help="output directory (default: docs/lab)")
    p.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="exclude a task_id=reason pair (repeatable) if parity check fails",
    )
    p.set_defaults(func=cmd_lab)

    p = sub.add_parser("sync-docs", help="sync README.md, TECHNICAL_REPORT.md, and docs/index.html from reports/*.json")
    p.add_argument("--no-explorer", action="store_true", help="skip rebuilding docs/index.html")
    p.set_defaults(func=cmd_sync_docs)

    p = sub.add_parser("serve", help="start localhost dashboard with allowlisted run buttons")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--host", default=None, help="bind address (127.0.0.1 on host; 0.0.0.0 only inside Docker)")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("polish", help="lint & polish all survivor instructions, verify 2x with solver, and log diffs")
    p.set_defaults(func=cmd_polish)

    p = sub.add_parser("despec", help="run instruction specificity gate, re-polish flagged tasks (max 2 attempts), verify 2x solver & pass@3")
    p.set_defaults(func=cmd_despec)

    p = sub.add_parser("manifest", help="export the 5 selected tasks as SWE-bench JSONL (reports/manifest.jsonl)")
    p.add_argument("--out", default=None, help="output JSONL path (default: <out-dir>/reports/manifest.jsonl)")
    p.set_defaults(func=cmd_manifest)

    p = sub.add_parser("harden", help="harden task harnesses, run leak/tamper/cheater/pass@3 audits & write Trust Cards")
    p.add_argument("--skip-harbor", action="store_true", help="skip Harbor nop/oracle re-verification")
    p.add_argument("--skip-difficulty", action="store_true", help="skip pass@3 difficulty probe")
    p.add_argument("--rebuild-images", action="store_true", help="force docker build even if task image exists")
    p.add_argument("--difficulty-runs", type=int, default=3)
    p.set_defaults(func=cmd_harden)

    p = sub.add_parser(
        "verify-isolated",
        help="run two-container isolated verification (Container A diff -> Container B clean run -> Host scorer)",
    )
    p.add_argument("--task", default=None, help="path to a single task directory")
    p.add_argument("--all-selected", action="store_true", help="verify all 5 selected tasks")
    p.add_argument("--patch", default=None, help="verify a specific unified diff patch file against --task")
    p.add_argument("--skip-tamper", action="store_true", help="skip the 5 tamper exploit checks")
    p.add_argument("--no-save", action="store_true", help="do not overwrite reports/isolated_verification.json")
    p.set_defaults(func=cmd_verify_isolated)

    args = parser.parse_args(argv)
    cfg = load_config(args.config, out_dir=args.out_dir)
    if args.seed is not None:
        cfg = replace(cfg, seed=args.seed)
    random.seed(cfg.seed)
    return args.func(args, cfg)


if __name__ == "__main__":
    sys.exit(main())
