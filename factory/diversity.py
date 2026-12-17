"""Task selector: enforce k distinct modules when possible; rank by spec result, then mutants, then diversity."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

from .similarity import compute_similarity_report


def _integrity_passed(r: dict) -> int:
    return 1 if r.get("integrity_passed", True) else 0


def _cheater_clean(r: dict) -> int:
    return 1 if r.get("cheater_clean", True) else 0


def _spec_passed(r: dict) -> int:
    return 1 if (not r.get("spec_flagged") and float(r.get("solver_reward") or 0.0) >= 1.0) else 0


def _killed_mutants(r: dict) -> int:
    if r.get("mutation_killed") is not None:
        return int(r["mutation_killed"])
    for g in r.get("gates", []):
        if g.get("gate") == "mutation":
            return int(g.get("details", {}).get("killed") or 0)
    return 0


def select_diverse_tasks(records: list[dict], k: int = 5) -> dict:
    """Pick up to `k` accepted tasks:
       - Hard constraint: all `k` tasks from distinct modules whenever >= `k` distinct modules are eligible.
       - Ranking among valid subsets:
         1. Spec-check pass count and total solver reward
         2. Mutation strength (total killed mutants and mutation score sum)
         3. Distinct behavior types and distinct (module, behavior_type) pairs
         4. Deterministic task_id tie-breaker
    """
    ordered = sorted(records, key=lambda r: r.get("task_id", ""))
    eligible = [r for r in ordered if r.get("accepted")]
    rejected = [r for r in ordered if not r.get("accepted")]

    def score_combo(combo: tuple[dict, ...]) -> tuple:
        integ_passes = sum(_integrity_passed(r) for r in combo)
        clean_passes = sum(_cheater_clean(r) for r in combo)
        spec_passes = sum(_spec_passed(r) for r in combo)
        solver_sum = round(sum(float(r.get("solver_reward") or 0.0) for r in combo), 4)
        killed_sum = sum(_killed_mutants(r) for r in combo)
        mut_sum = round(sum(float(r.get("mutation_score") or 0.0) for r in combo), 4)
        modules = {r["module"] for r in combo}
        behaviors = {r["behavior_type"] for r in combo}
        pairs = {(r["module"], r["behavior_type"]) for r in combo}
        return (
            integ_passes,
            clean_passes,
            spec_passes,
            solver_sum,
            killed_sum,
            mut_sum,
            len(behaviors),
            len(pairs),
            len(modules),
            tuple(r["task_id"] for r in combo),
        )

    pick_n = min(k, len(eligible))
    eligible_modules = {r["module"] for r in eligible}
    hard_distinct_possible = pick_n > 0 and len(eligible_modules) >= pick_n

    if pick_n == 0:
        selected: list[dict] = []
    elif hard_distinct_possible:
        # Group eligible tasks by module and pick at most 1 per module (hard constraint)
        by_mod: dict[str, list[dict]] = {}
        for r in eligible:
            by_mod.setdefault(r["module"], []).append(r)
        # Keep top 4 per module by quality so exact search stays fast even with many candidates
        pruned_mods: dict[str, list[dict]] = {}
        for mod, items in sorted(by_mod.items()):
            items_sorted = sorted(
                items,
                key=lambda r: (
                    -_integrity_passed(r),
                    -_cheater_clean(r),
                    -_spec_passed(r),
                    -float(r.get("solver_reward") or 0.0),
                    -_killed_mutants(r),
                    -float(r.get("mutation_score") or 0.0),
                    r["task_id"],
                ),
            )
            pruned_mods[mod] = items_sorted[:4]

        best_combo: tuple[dict, ...] | None = None
        best_score: tuple | None = None
        for mod_subset in itertools.combinations(sorted(pruned_mods), pick_n):
            for combo in itertools.product(*(pruned_mods[m] for m in mod_subset)):
                sc = score_combo(combo)
                if best_score is None or sc > best_score:
                    best_score = sc
                    best_combo = combo
        selected = sorted(
            best_combo or (),
            key=lambda r: (
                -_integrity_passed(r),
                -_cheater_clean(r),
                -_spec_passed(r),
                -float(r.get("solver_reward") or 0.0),
                -_killed_mutants(r),
                -float(r.get("mutation_score") or 0.0),
                r["task_id"],
            ),
        )
    elif len(eligible) <= 22:
        # Fallback when fewer than k distinct modules exist: maximize distinct modules first, then spec -> mutants
        def fallback_score(combo: tuple[dict, ...]) -> tuple:
            return (len({r["module"] for r in combo}),) + score_combo(combo)

        best = max(itertools.combinations(eligible, pick_n), key=fallback_score)
        selected = sorted(
            best,
            key=lambda r: (
                -_spec_passed(r),
                -float(r.get("solver_reward") or 0.0),
                -_killed_mutants(r),
                -float(r.get("mutation_score") or 0.0),
                r["task_id"],
            ),
        )
    else:
        pool = list(eligible)
        selected = []
        while len(selected) < pick_n and pool:
            best_item = max(pool, key=lambda r: (len({x["module"] for x in selected + [r]}),) + score_combo(tuple(selected + [r])))
            selected.append(best_item)
            pool.remove(best_item)

    selected_ids = {r["task_id"] for r in selected}
    reserve = [r for r in eligible if r["task_id"] not in selected_ids]

    all_modules = sorted({r["module"] for r in selected})
    all_behaviors = sorted({r["behavior_type"] for r in selected})
    matrix: dict[str, dict[str, list[str]]] = {
        m: {b: [] for b in all_behaviors} for m in all_modules
    }
    for r in selected:
        matrix[r["module"]][r["behavior_type"]].append(r["task_id"])

    similarity = compute_similarity_report(selected)

    return {
        "target_k": k,
        "distinct_modules_hard_constraint_met": len(all_modules) == k,
        "ranking_policy": (
            f"Hard constraint: {k} distinct modules when possible -> "
            "1) integrity & non-leaky cheater (<=0.50) -> 2) spec_check pass & solver_reward -> "
            "3) killed mutants & mutation_score -> 4) behavior diversity"
        ),
        "counts": {
            "total_candidates": len(ordered),
            "passed_hard_gates": len(eligible),
            "rejected": len(rejected),
            "selected": len(selected),
            "reserve": len(reserve),
            "selected_spec_passed": sum(_spec_passed(r) for r in selected),
            "distinct_modules_selected": len(all_modules),
            "distinct_behaviors_selected": len(all_behaviors),
        },
        "selected": selected,
        "reserve": reserve,
        "rejected": rejected,
        "diversity_matrix": {
            "modules": all_modules,
            "behavior_types": all_behaviors,
            "grid": matrix,
        },
        "similarity": similarity,
    }


def save_selection(selection: dict, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(selection, indent=2))
