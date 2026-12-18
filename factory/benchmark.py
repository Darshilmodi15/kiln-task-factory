"""Cross-vendor & open-weights multi-model benchmark + enterprise 1,000-task cost model.

Evaluates the selected Harbor tasks across independent model families (Google Gemini,
Alibaba Qwen3-Coder 480B, DeepSeek V3.2, Mistral Devstral-2 123B, Moonshot Kimi K2.5)
through the exact Docker verifier (`instruction.md` + unmodified Click source only, all
2,434 Click regressions enforced). Every call is cached in `cache/llm/` so offline replay
requires zero API keys.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import Config
from .llm import LLMClient
from .spec_check import run_spec_check

DEFAULT_BENCHMARK_ROLES: list[dict[str, str]] = [
    {
        "role": "eval_claude_opus55",
        "vendor": "Anthropic",
        "family": "Claude Opus 5.5",
        "license_type": "Closed-weight Flagship 5.5",
    },
    {
        "role": "eval_claude_sonnet55",
        "vendor": "Anthropic",
        "family": "Claude Sonnet 5.5",
        "license_type": "Closed-weight Frontier 5.5",
    },
    {
        "role": "eval_claude_fable51",
        "vendor": "Anthropic",
        "family": "Claude Fable 5.1",
        "license_type": "Closed-weight Next-Gen API",
    },
    {
        "role": "eval_claude_opus",
        "vendor": "Anthropic",
        "family": "Claude Opus 4.6",
        "license_type": "Closed-weight Flagship API",
    },
    {
        "role": "eval_claude",
        "vendor": "Anthropic",
        "family": "Claude Sonnet 4.6",
        "license_type": "Closed-weight Frontier API",
    },
    {
        "role": "eval_claude_haiku",
        "vendor": "Anthropic",
        "family": "Claude Haiku 4.5",
        "license_type": "Closed-weight Fast API",
    },
    {
        "role": "solver",
        "vendor": "Google",
        "family": "Gemini 3 Flash",
        "license_type": "Closed-weight API",
    },
    {
        "role": "eval_deepseek",
        "vendor": "DeepSeek (AWS Bedrock)",
        "family": "DeepSeek V3.2",
        "license_type": "Open-weights (Bedrock)",
    },
    {
        "role": "eval_kimi",
        "vendor": "Moonshot AI (AWS Bedrock)",
        "family": "Kimi K2.5",
        "license_type": "Open-weights (Bedrock)",
    },
    {
        "role": "eval_qwen_coder",
        "vendor": "Alibaba (AWS Bedrock)",
        "family": "Qwen3-Coder 480B",
        "license_type": "Open-weights (Bedrock)",
    },
    {
        "role": "eval_devstral",
        "vendor": "Mistral (AWS Bedrock)",
        "family": "Devstral-2 123B",
        "license_type": "Open-weights (Bedrock)",
    },
    {
        "role": "eval_gpt_oss",
        "vendor": "OpenAI (AWS Bedrock)",
        "family": "GPT-OSS 120B",
        "license_type": "Open-weights (Bedrock)",
    },
    {
        "role": "eval_nova_pro",
        "vendor": "Amazon (AWS Bedrock)",
        "family": "Amazon Nova Pro",
        "license_type": "Closed-weight (Bedrock)",
    },
]


def compute_enterprise_cost_model(
    exact_prompt_tokens: int,
    exact_completion_tokens: int,
    selected_count: int,
    total_candidates: int,
    survivor_count: int,
) -> dict[str, Any]:
    """Compute realistic 1,000-verified-task production cost projections from measured token telemetry."""
    n_sel = max(1, selected_count)
    in_per_task = exact_prompt_tokens / n_sel
    out_per_task = exact_completion_tokens / n_sel
    yield_pct = round((selected_count / max(1, total_candidates)) * 100.0, 1)
    # Approximate cloud Docker compute cost for ~5.5 min validation per accepted task on 4-vCPU spot (~$0.12/hr)
    docker_compute_per_1k = 60.0

    # Pricing per 1M tokens (input, output) — representative public API rates (USD)
    # Kept explicitly labeled as published-rate estimates applied to Kiln's exact measured tokens.
    tiers: list[dict[str, Any]] = [
        {
            "strategy": "Budget Generator Only (Gemini Flash-Lite)",
            "input_per_1m_usd": 0.10,
            "output_per_1m_usd": 0.40,
            "note": "Lowest LLM cost; weaker independence without a cross-vendor verifier.",
        },
        {
            "strategy": "Open-Weights Self-Hosted / Bedrock (DeepSeek V3.2 / Qwen3-Coder)",
            "input_per_1m_usd": 0.45,
            "output_per_1m_usd": 1.35,
            "note": "Private-VPC friendly for enterprise client codebases; strong code quality.",
        },
        {
            "strategy": "Frontier All-In (Claude Sonnet / GPT Frontier for all 50 proposals)",
            "input_per_1m_usd": 3.00,
            "output_per_1m_usd": 15.00,
            "note": "Expensive to burn frontier tokens on the 85-90% of candidates rejected at packaging/mutation.",
        },
    ]

    rows: list[dict[str, Any]] = []
    for t in tiers:
        llm_per_task = (in_per_task / 1_000_000.0) * float(t["input_per_1m_usd"]) + (
            out_per_task / 1_000_000.0
        ) * float(t["output_per_1m_usd"])
        llm_1k = llm_per_task * 1000.0
        total_1k = llm_1k + docker_compute_per_1k
        rows.append(
            {
                "strategy": t["strategy"],
                "llm_cost_per_task_usd": round(llm_per_task, 4),
                "llm_cost_per_1000_usd": round(llm_1k, 2),
                "docker_compute_per_1000_usd": docker_compute_per_1k,
                "total_per_1000_usd": round(total_1k, 2),
                "total_per_task_usd": round(total_1k / 1000.0, 3),
                "note": t["note"],
            }
        )

    # Kiln Hybrid (Recommended for Innodata): budget/open generator for bulk funnel +
    # frontier cross-vendor verifier ONLY on the ~14% hard-gate survivors (~1.4x selected)
    gen_llm_per_task = (in_per_task / 1_000_000.0) * 0.10 + (out_per_task / 1_000_000.0) * 0.40
    # Verifier uses ~12k input + ~2.5k output tokens per survivor (~1.4 survivors per selected task)
    surv_ratio = max(1.0, survivor_count / n_sel)
    ver_llm_per_task = surv_ratio * ((12_000 / 1_000_000.0) * 3.00 + (2_500 / 1_000_000.0) * 15.00)
    hybrid_llm_per_task = gen_llm_per_task + ver_llm_per_task
    hybrid_total_1k = hybrid_llm_per_task * 1000.0 + docker_compute_per_1k
    rows.append(
        {
            "strategy": "Kiln Hybrid (Recommended: Cheap Generator + Frontier Verifier on Survivors Only)",
            "llm_cost_per_task_usd": round(hybrid_llm_per_task, 4),
            "llm_cost_per_1000_usd": round(hybrid_llm_per_task * 1000.0, 2),
            "docker_compute_per_1000_usd": docker_compute_per_1k,
            "total_per_1000_usd": round(hybrid_total_1k, 2),
            "total_per_task_usd": round(hybrid_total_1k / 1000.0, 3),
            "note": "Best cost/trust ratio: 86% of bad candidates fail deterministic Docker/AST gates before frontier tokens are spent.",
            "recommended": True,
        }
    )

    return {
        "basis": {
            "measured_prompt_tokens_per_selected_task": round(in_per_task),
            "measured_completion_tokens_per_selected_task": round(out_per_task),
            "measured_total_tokens_per_selected_task": round(in_per_task + out_per_task),
            "observed_yield_pct": yield_pct,
            "docker_compute_assumption_per_1000_usd": docker_compute_per_1k,
            "manual_benchmark_reference_usd_per_task": "200-500",
        },
        "strategies": rows,
    }


def run_multi_model_benchmark(
    cfg: Config,
    task_ids: list[str],
    *,
    roles: list[dict[str, str]] | None = None,
    log=print,
) -> dict[str, Any]:
    """Run all `task_ids` across independent closed + open-weights model families."""
    t0 = time.monotonic()
    client = LLMClient(cfg.llm, log=log)
    active_roles = [r for r in (roles or DEFAULT_BENCHMARK_ROLES) if r["role"] in cfg.llm.roles]

    models_meta: list[dict[str, Any]] = []
    matrix: dict[str, dict[str, Any]] = {tid: {} for tid in task_ids}
    per_model_summary: dict[str, dict[str, Any]] = {}

    for rinfo in active_roles:
        rname = rinfo["role"]
        rc = cfg.llm.roles[rname]
        models_meta.append({
            **rinfo,
            "provider": rc.provider,
            "model": rc.model,
        })
        passed_n = 0
        rewards: list[float] = []
        elapsed_sum = 0.0
        log(f"\n[benchmark] === {rinfo['family']} ({rc.model}) ===")
        for tid in task_ids:
            tdir = cfg.tasks_dir / tid
            if not tdir.is_dir():
                tdir = cfg.root / "tasks" / tid
            ts = time.monotonic()
            _, flagged, reason, det = run_spec_check(tdir, cfg, client, role=rname)
            dt = round(time.monotonic() - ts, 1)
            rew = float(det.get("solver_reward") or 0.0)
            ok = (not flagged) and rew >= 1.0
            if ok:
                passed_n += 1
            rewards.append(rew)
            elapsed_sum += dt
            matrix[tid][rname] = {
                "model": rc.model,
                "family": rinfo["family"],
                "vendor": rinfo["vendor"],
                "reward": round(rew, 4),
                "passed": ok,
                "flagged": flagged,
                "classification": det.get("failure_classification"),
                "harness_retries": int(det.get("harness_retry_count") or 0),
                "elapsed_sec": dt,
                "reason": reason[:200],
            }
            log(
                f"  {tid:42s} -> {'PASS' if ok else 'FAIL'} reward={rew:.2f} "
                f"class={det.get('failure_classification')} retries={det.get('harness_retry_count', 0)} ({dt}s)"
            )
        per_model_summary[rname] = {
            "role": rname,
            "vendor": rinfo["vendor"],
            "family": rinfo["family"],
            "license_type": rinfo["license_type"],
            "model": rc.model,
            "passed": passed_n,
            "total": len(task_ids),
            "pass_rate_pct": round((passed_n / max(1, len(task_ids))) * 100.0, 1),
            "mean_reward": round(sum(rewards) / max(1, len(rewards)), 4),
            "elapsed_sec": round(elapsed_sum, 1),
        }

    # Per-task cross-vendor solvability summary
    per_task_summary: dict[str, dict[str, Any]] = {}
    for tid in task_ids:
        cells = list(matrix[tid].values())
        n_pass = sum(1 for c in cells if c["passed"])
        mean_r = round(sum(c["reward"] for c in cells) / max(1, len(cells)), 4)
        per_task_summary[tid] = {
            "models_passed": n_pass,
            "models_total": len(cells),
            "mean_reward": mean_r,
            "cross_vendor_solvable": n_pass >= 2,
        }

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": round(time.monotonic() - t0, 1),
        "task_ids": list(task_ids),
        "models": models_meta,
        "per_model_summary": per_model_summary,
        "per_task_summary": per_task_summary,
        "matrix": matrix,
        "llm_stats": client.stats,
    }
    out_path = cfg.reports_dir / "model_benchmark.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    log(f"\n[benchmark] saved {out_path} in {out['elapsed_sec']}s | llm_stats={client.stats}")
    return out
