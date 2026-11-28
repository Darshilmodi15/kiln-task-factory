"""Quality gates executed in strict order on each candidate task:
1. nop_oracle  - exact official Harbor nop (0.0) and oracle (1.0) commands
2. flake       - 3x identical nop & oracle runs
3. mutation    - AST mutation testing on patched lines only (min 8 mutants, min score 0.70)
4. novelty     - semantic Click API overlap check + pinned upstream commit fail_to_pass execution
5. name_audit  - static audit: every new identifier used by fail_to_pass must appear in instruction.md
6. spec_check  - independent second model solves from instruction.md only (with forgiving edit-harness
                 retries logged separately from instruction repairs), plus automated instruction repair
                 if name_audit fails or edits apply and tests fail.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import harbor
from .audit import (
    audit_instruction_names,
    check_instruction_specificity,
    despecify_instruction,
    lint_instruction,
    polish_instruction,
    repair_instruction,
)
from .config import Config
from .llm import CacheMiss, LLMClient
from .mutation import run_mutation_test
from .novelty import run_novelty_check
from .spec_check import run_spec_check


@dataclass
class GateResult:
    gate: str
    passed: bool
    reason: str
    flagged: bool = False
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def nop_oracle_gate(task_dir: Path, jobs_dir: Path, tag: str) -> GateResult:
    """Run the exact guide commands:
       harbor run -p <task_dir> -a nop -k 1 -o <out_dir> --no-delete -y
       harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y
    """
    nop = harbor.run_agent(task_dir, "nop", jobs_dir, f"{tag}__nop", attempts=1, no_delete=True)
    oracle = harbor.run_agent(
        task_dir, "oracle", jobs_dir, f"{tag}__oracle", attempts=1, no_delete=True
    )
    details = {
        "nop_command": nop.command,
        "oracle_command": oracle.command,
        "nop_rewards": nop.rewards,
        "oracle_rewards": oracle.rewards,
        "nop_out_dir": str(nop.out_dir),
        "oracle_out_dir": str(oracle.out_dir),
        "nop_grade": nop.trials[0].grade if nop.trials else None,
        "oracle_grade": oracle.trials[0].grade if oracle.trials else None,
        "exceptions": [t.exception for t in nop.trials + oracle.trials if t.exception],
    }
    if not nop.trials or not oracle.trials:
        return GateResult("nop_oracle", False, "harbor produced no trial results", False, details)
    if details["exceptions"]:
        return GateResult("nop_oracle", False, "harbor trial raised an exception", False, details)
    if nop.rewards != [0.0]:
        return GateResult("nop_oracle", False, f"nop scored {nop.rewards}, expected [0.0]", False, details)
    if oracle.rewards != [1.0]:
        return GateResult("nop_oracle", False, f"oracle scored {oracle.rewards}, expected [1.0]", False, details)
    return GateResult("nop_oracle", True, "nop=0.0, oracle=1.0", False, details)


def flake_gate(task_dir: Path, jobs_dir: Path, tag: str, runs: int = 3) -> GateResult:
    """Run nop and oracle `runs` times each; every repetition must give the identical reward."""
    nop = harbor.run_agent(
        task_dir, "nop", jobs_dir, f"{tag}__flake_nop", attempts=runs, no_delete=False
    )
    oracle = harbor.run_agent(
        task_dir, "oracle", jobs_dir, f"{tag}__flake_oracle", attempts=runs, no_delete=False
    )
    details = {"runs": runs, "nop_rewards": nop.rewards, "oracle_rewards": oracle.rewards}
    if nop.rewards != [0.0] * runs or oracle.rewards != [1.0] * runs:
        return GateResult(
            "flake", False,
            f"non-deterministic: nop={nop.rewards} oracle={oracle.rewards}", False, details,
        )
    return GateResult("flake", True, f"{runs}/{runs} identical (nop=0.0, oracle=1.0)", False, details)


def mutation_gate(task_dir: Path, cfg: Config) -> GateResult:
    passed, reason, details = run_mutation_test(
        task_dir,
        cfg,
        min_mutants=cfg.gates.mutation_min_mutants,
        max_mutants=cfg.gates.mutation_max_mutants,
        min_score=cfg.gates.mutation_min_score,
    )
    return GateResult("mutation", passed, reason, False, details)


def novelty_gate(task_dir: Path, cfg: Config, fetch: bool = True) -> GateResult:
    passed, reason, details = run_novelty_check(task_dir, cfg, fetch=fetch)
    return GateResult("novelty", passed, reason, False, details)


def name_audit_gate(task_dir: Path, cfg: Config) -> GateResult:
    res = audit_instruction_names(task_dir, cfg)
    return GateResult("name_audit", res["passed"], res["reason"], False, res)


def spec_check_gate(task_dir: Path, cfg: Config, client: LLMClient, *, role: str = "solver") -> GateResult:
    passed, flagged, reason, details = run_spec_check(task_dir, cfg, client, role=role)
    return GateResult("spec_check", passed, reason, flagged, details)


def validate_task(
    task_dir: Path,
    cfg: Config,
    client: LLMClient | None = None,
    skip_spec: bool = False,
    fetch_upstream: bool = True,
    reuse_existing_nop_flake: bool = False,
    log=print,
) -> dict:
    """Run the full quality gauntlet on one packaged Harbor task directory."""
    task_dir = task_dir.resolve()
    tag = task_dir.name
    meta = tomllib.loads((task_dir / "task.toml").read_text()).get("metadata", {})
    f2p_file = task_dir / "tests" / "fail_to_pass.json"
    p2p_file = task_dir / "tests" / "pass_to_pass.json"
    f2p_count = len(json.loads(f2p_file.read_text())) if f2p_file.exists() else 0
    p2p_count = len(json.loads(p2p_file.read_text())) if p2p_file.exists() else 0

    existing_gates: dict[str, dict] = {}
    prev_report_path = cfg.reports_dir / "gates" / f"{tag}.json"
    if reuse_existing_nop_flake and prev_report_path.exists():
        for g in json.loads(prev_report_path.read_text()).get("gates", []):
            existing_gates[g["gate"]] = g

    log(f"validating {tag}")
    results: list[GateResult] = []
    repairs: list[dict] = []
    rejection_gate = None
    rejection_reason = None

    hard_chain: list[tuple[str, object]] = [
        ("nop_oracle", lambda: nop_oracle_gate(task_dir, cfg.jobs_dir, tag)),
        ("flake", lambda: flake_gate(task_dir, cfg.jobs_dir, tag, cfg.flake_runs)),
        ("mutation", lambda: mutation_gate(task_dir, cfg)),
        ("novelty", lambda: novelty_gate(task_dir, cfg, fetch=fetch_upstream)),
    ]

    for name, fn in hard_chain:
        if reuse_existing_nop_flake and name in ("nop_oracle", "flake") and name in existing_gates:
            prev = existing_gates[name]
            if prev.get("passed"):
                reason = prev["reason"] if "(reused)" in prev["reason"] else prev["reason"] + " (reused)"
                r = GateResult(
                    gate=name,
                    passed=True,
                    reason=reason,
                    flagged=False,
                    details=prev.get("details", {}),
                )
                results.append(r)
                log(f"  gate {name}: PASS - {r.reason}")
                continue
        log(f"  gate {name} ...")
        r = fn()
        results.append(r)
        log(f"  gate {name}: {'PASS' if r.passed else 'FAIL'} - {r.reason}")
        if not r.passed:
            rejection_gate = name
            rejection_reason = r.reason
            break

    # Gates 5 & 6: static name_audit + spec_check (with harness retries) + automated instruction repair
    if rejection_gate is None:
        c = client or LLMClient(cfg.llm, log=log)
        max_repairs = cfg.gates.max_instruction_repairs

        log("  gate name_audit ...")
        na = name_audit_gate(task_dir, cfg)
        log(f"  gate name_audit: {'PASS' if na.passed else 'FAIL'} - {na.reason}")

        repair_attempt = 0
        while not na.passed and repair_attempt < max_repairs:
            repair_attempt += 1
            log(f"  [instruction repair #{repair_attempt}] name_audit failed -> repairing instruction.md ...")
            try:
                rep = repair_instruction(
                    task_dir,
                    cfg,
                    c,
                    trigger_reason=f"name_audit: {na.reason}",
                    missing_identifiers=na.details.get("missing_identifiers", []),
                    solver_details=None,
                    attempt=repair_attempt,
                )
                repairs.append(rep)
                na = name_audit_gate(task_dir, cfg)
                log(f"  gate name_audit (post-repair #{repair_attempt}): {'PASS' if na.passed else 'FAIL'} - {na.reason}")
            except CacheMiss as e:
                log(f"  [instruction repair #{repair_attempt}] UNREPRODUCED (replay cache miss): {e}")
                break

        results.append(na)
        if not na.passed:
            rejection_gate = "name_audit"
            rejection_reason = na.reason
        elif not skip_spec:
            log("  gate spec_check ...")
            sc = spec_check_gate(task_dir, cfg, c)
            if (
                sc.details.get("failure_classification") == "unreproduced"
                and "despec_solver" in cfg.llm.roles
            ):
                sc = spec_check_gate(task_dir, cfg, c, role="despec_solver")
            cls_tag = sc.details.get("failure_classification")
            h_retries = sc.details.get("harness_retry_count", 0)
            log(
                f"  gate spec_check: {'FLAGGED' if sc.flagged else 'PASS'} "
                f"[class={cls_tag}, harness_retries={h_retries}] - {sc.reason}"
            )

            # Only trigger instruction repair when edits actually applied and tests failed
            # (never rewrite a spec merely because the solver edit harness failed to match lines or hit replay miss)
            while (
                sc.flagged
                and sc.details.get("failure_classification") == "edits_applied_tests_failed"
                and repair_attempt < max_repairs
            ):
                repair_attempt += 1
                before_reward = sc.details.get("solver_reward")
                log(
                    f"  [instruction repair #{repair_attempt}] edits applied & tests failed "
                    f"(reward={before_reward}) -> repairing instruction.md ..."
                )
                try:
                    rep = repair_instruction(
                        task_dir,
                        cfg,
                        c,
                        trigger_reason=f"spec_check: {sc.reason}",
                        missing_identifiers=na.details.get("missing_identifiers", []),
                        solver_details=sc.details,
                        attempt=repair_attempt,
                    )
                except CacheMiss as e:
                    log(f"  [instruction repair #{repair_attempt}] UNREPRODUCED (replay cache miss): {e}")
                    sc.details["repair_unreproduced"] = str(e)
                    break

                na_after = name_audit_gate(task_dir, cfg)
                sc_after = spec_check_gate(task_dir, cfg, c)
                rep["solver_reward_before"] = before_reward
                rep["solver_reward_after"] = sc_after.details.get("solver_reward")
                rep["solver_class_after"] = sc_after.details.get("failure_classification")
                rep["name_audit_after_passed"] = na_after.passed
                repair_log = cfg.reports_dir / "repairs" / f"{tag}.json"
                if repair_log.exists():
                    arr = json.loads(repair_log.read_text())
                    if arr:
                        arr[-1] = rep
                        repair_log.write_text(json.dumps(arr, indent=2))
                repairs.append(rep)
                results[-1] = na_after
                na = na_after
                sc = sc_after
                log(
                    f"  gate spec_check (post-repair #{repair_attempt}): "
                    f"{'FLAGGED' if sc.flagged else 'PASS'} "
                    f"[class={sc.details.get('failure_classification')}, "
                    f"harness_retries={sc.details.get('harness_retry_count', 0)}] - {sc.reason}"
                )
                if not na.passed:
                    rejection_gate = "name_audit"
                    rejection_reason = na.reason
                    break

            # Automated instruction lint & polish gate: eliminate hedging, spec questions & leftover markers
            if rejection_gate is None:
                cur_inst = (task_dir / "instruction.md").read_text(encoding="utf-8")
                cur_lint = lint_instruction(cur_inst)
                if not cur_lint["passed"]:
                    log(f"  [instruction polish] {cur_lint['reason']} -> polishing instruction.md ...")
                    try:
                        pol = polish_instruction(task_dir, cfg, c)
                        log(f"  [instruction polish] after={pol['after_lint']['reason']}")
                        if pol["changed"]:
                            sc = spec_check_gate(task_dir, cfg, c)
                            log(
                                f"  gate spec_check (post-polish): {'FLAGGED' if sc.flagged else 'PASS'} "
                                f"[class={sc.details.get('failure_classification')}, "
                                f"harness_retries={sc.details.get('harness_retry_count', 0)}] - {sc.reason}"
                            )
                    except CacheMiss as e:
                        log(f"  [instruction polish] UNREPRODUCED (replay cache miss): {e}")

                # Instruction specificity gate: eliminate pseudo-code / local-variable over-specification
                cur_inst2 = (task_dir / "instruction.md").read_text(encoding="utf-8")
                patch_txt = (task_dir / "solution" / "reference.patch").read_text(encoding="utf-8")
                cur_spec = check_instruction_specificity(cur_inst2, patch_txt)
                if cur_spec["flagged"]:
                    log(f"  [instruction despec] {cur_spec['reason']} -> de-specifying instruction.md (max 2 attempts) ...")
                    try:
                        ds = despecify_instruction(task_dir, cfg, c, max_attempts=2)
                        log(f"  [instruction despec] after={ds['after_specificity']['reason']}")
                        if ds["changed"]:
                            d_role = "despec_solver" if "despec_solver" in cfg.llm.roles else "solver"
                            sc = spec_check_gate(task_dir, cfg, c, role=d_role)
                            log(
                                f"  gate spec_check (post-despec): {'FLAGGED' if sc.flagged else 'PASS'} "
                                f"[class={sc.details.get('failure_classification')}, "
                                f"harness_retries={sc.details.get('harness_retry_count', 0)}] - {sc.reason}"
                            )
                    except CacheMiss as e:
                        log(f"  [instruction despec] UNREPRODUCED (replay cache miss): {e}")

            sc.details["repairs_applied"] = len(repairs)
            results.append(sc)

    accepted = rejection_gate is None and all(r.passed for r in results)
    by_name = {r.gate: r for r in results}
    mut = by_name.get("mutation")
    spec = by_name.get("spec_check")
    na_res = by_name.get("name_audit")

    report = {
        "task_id": meta.get("task_id", tag),
        "title": meta.get("title", tag),
        "module": meta.get("module", "unknown"),
        "behavior_type": meta.get("behavior_type", "unknown"),
        "difficulty": meta.get("difficulty", "medium"),
        "task_dir": str(task_dir),
        "fail_to_pass_count": f2p_count,
        "pass_to_pass_count": p2p_count,
        "accepted": accepted,
        "rejection_gate": rejection_gate,
        "rejection_reason": rejection_reason,
        "mutation_score": mut.details.get("mutation_score") if mut else None,
        "mutation_killed": mut.details.get("killed") if mut else None,
        "mutation_total": mut.details.get("total_mutants") if mut else None,
        "name_audit_passed": na_res.passed if na_res else None,
        "repairs_count": len(repairs),
        "repairs": repairs,
        "spec_flagged": spec.flagged if spec else False,
        "solver_reward": spec.details.get("solver_reward") if spec else None,
        "solver_classification": spec.details.get("failure_classification") if spec else None,
        "harness_retry_count": spec.details.get("harness_retry_count", 0) if spec else 0,
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "gates": [r.to_dict() for r in results],
    }

    out = cfg.reports_dir / "gates" / f"{tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    verdict = (
        f"ACCEPTED (flagged: {report['solver_classification']})"
        if (accepted and report["spec_flagged"])
        else ("ACCEPTED" if accepted else f"REJECTED at {rejection_gate}")
    )
    log(f"  -> {verdict}  report: {out}")
    return report
