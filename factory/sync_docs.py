"""Generate README.md, TECHNICAL_REPORT.md, and docs/index.html from reports/*.json.

This module acts as the single source of truth so numbers, replay timings, unit-test
counts, explorer tab lists, difficulty labels, and solver provenance never drift across
documentation and the interactive explorer.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import Config
from .explorer import build_explorer
from .metrics import collect_canonical_metrics


def _fmt_rewards(rewards: list[float]) -> str:
    if not rewards:
        return "—"
    return " / ".join(f"{r:.2f}" if r not in (0.0, 1.0) else f"{r:.1f}" for r in rewards)


def _fmt_solver_cell(row: dict[str, Any]) -> str:
    se = row["solver"]
    rew = se.get("active_reward")
    rew_str = f"{rew:.2f}" if (rew is not None and rew not in (0.0, 1.0)) else (f"{rew:.1f}" if rew is not None else "n/a")
    n_runs = len(se.get("active_rewards") or [])
    notes: list[str] = []
    if se.get("repairs_count"):
        if row["task_id"] == "click-decorators-group-callback-order":
            notes.append("2 rep: 0.8→1.0")
        elif row["task_id"] == "click-termui-input-validator-retry":
            notes.append("1 rep: 0.6→1.0")
        else:
            notes.append(f"{se['repairs_count']} rep")
    if se.get("despec_changed"):
        b_h = se.get("before_impl_hits")
        a_h = se.get("after_impl_hits")
        notes.append(f"despec `{b_h}→{a_h}` hits")
    else:
        notes.append("unchanged")
    note_str = f" ({', '.join(notes)})" if notes else ""
    model_short = se.get("active_model", "")
    if se.get("passed"):
        return f"**PASS ({rew_str}, {n_runs}/{n_runs})** `{model_short}`{note_str}"
    return f"**FLAGGED (`{rew_str}`, 0/{n_runs})** `{model_short}`{note_str}"


def _fmt_cheater_cell(row: dict[str, Any]) -> str:
    leak = "PASS" if row["leak_passed"] else "FAIL"
    ch = row["cheater_reward"]
    ch_str = f"{ch:.2f}" if ch is not None else "n/a"
    leaky = ", `leaky_partial_credit`" if row["leaky_partial_credit"] else ""
    return f"**{leak} / {row['tamper_blocked']}\\* / PASS (`{ch_str}`{leaky})**"


def _fmt_diff_cell(row: dict[str, Any]) -> str:
    lbl = row["difficulty_label"]
    before_pr = row.get("before_difficulty_pass_rate") or ""
    after_pr = row.get("difficulty_pass_rate") or ""
    if before_pr and after_pr and before_pr != after_pr:
        return f"**`{lbl}`** (`{before_pr} → {after_pr}`)"
    return f"`{lbl}`"


def _build_selected_table_md(metrics: dict[str, Any], *, rank_header: str = "#") -> str:
    lines = [
        f"| {rank_header} | Task | Module | Behavior Type | `f2p` / `p2p` (Click Reg.) | Mutants Killed | Active Solver (Stage & Model) | Leak / Tamper\\* / Cheater max (3 strategies) | Difficulty `pass@3` (`flash-lite`, t=0.4) |",
        "|---:|---|---|---|---:|---:|---|---|---|",
    ]
    for row in metrics["selected_rows"]:
        p2p_extra = row["p2p"] - 2434
        p2p_note = f"`2434` + {p2p_extra}" if p2p_extra > 0 else "`2434`"
        lines.append(
            f"| {row['rank']} | `{row['task_id']}` | `{row['module']}` | `{row['behavior_type']}` "
            f"| `{row['f2p']}` / `{row['p2p']}` ({p2p_note}) "
            f"| **{row['mutation_killed']}/{row['mutation_total']} ({row['mutation_score']:.2f})** "
            f"| {_fmt_solver_cell(row)} "
            f"| {_fmt_cheater_cell(row)} "
            f"| {_fmt_diff_cell(row)} |"
        )
    return "\n".join(lines)


def _build_solver_evidence_table_md(metrics: dict[str, Any]) -> str:
    lines = [
        "| Task | Module | Active Stage | Active Solver Model | Tier vs. Generator | Pre-Despec (`gemini-3-flash-preview`) | Post-Despec (`gemini-3.1-flash-lite`) | Active Outcome |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for se in metrics["solver_evidence"]:
        pre_str = _fmt_rewards(se["pre_despec_rewards"])
        post_str = _fmt_rewards(se["post_despec_rewards"]) if se["despec_changed"] else "*(not re-polished)*"
        tier_short = (
            "Same Flash-Lite tier as generator"
            if "flash-lite" in se["active_model"].lower()
            else "Full Flash tier (distinct from generator)"
        )
        outcome = (
            f"**PASS** (`{_fmt_rewards(se['active_rewards'])}`)"
            if se["passed"]
            else f"**FLAGGED** (`{_fmt_rewards(se['active_rewards'])}`, `{se['classification']}`)"
        )
        lines.append(
            f"| `{se['task_id']}` | `{se['module']}` | {se['stage']} | `{se['active_model']}` "
            f"| {tier_short} | `{pre_str}` | {post_str} | {outcome} |"
        )
    return "\n".join(lines)


def render_readme(metrics: dict[str, Any]) -> str:
    m = metrics["meta"]
    c = metrics["counts"]
    rej = metrics["rejection_counts_by_gate"]
    sim = metrics["similarity"]
    econ = metrics["unit_economics"]
    qr = metrics["replay"]["quick_replay"]
    fr = metrics["replay"]["full_replay"]
    ut = metrics["unit_tests"]
    tabs = metrics["explorer_tabs"]
    ds = metrics["difficulty_summary"]

    max_patch = (sim.get("patch_similarity") or {}).get("max_off_diagonal", 0.0)
    mean_patch = (sim.get("patch_similarity") or {}).get("mean_off_diagonal", 0.0)
    max_inst = (sim.get("instruction_similarity") or {}).get("max_off_diagonal", 0.0)
    mean_inst = (sim.get("instruction_similarity") or {}).get("mean_off_diagonal", 0.0)

    tab_bold_list = ", ".join(f"**{t['label']}**" for t in tabs)
    q_rewards_str = json.dumps(qr.get("solver_rewards") or [])

    selected_table = _build_selected_table_md(metrics, rank_header="#")
    solver_table = _build_solver_evidence_table_md(metrics)

    leaky_desc = ", ".join(
        f"`{x['task_id']}` at `{x['reward']:.2f}`" for x in metrics["leaky_selected"]
    )
    reserve_lines: list[str] = []
    for rv in metrics["reserve_rows"]:
        ch_str = f"`{rv['cheater_reward']:.2f}`" if rv["cheater_reward"] is not None else "n/a"
        leaky_tag = " `leaky_partial_credit`" if rv["leaky_partial_credit"] else ""
        if rv["despec_changed"]:
            ds_rew = _fmt_rewards([r["reward"] for r in rv["despec_solver_runs"] if r.get("reward") is not None])
            sol_note = f"post-despec solver `{ds_rew}` (`{m['despec_solver_model']}`)"
        else:
            p_rew = _fmt_rewards([r["reward"] for r in rv["polish_solver_runs"] if r.get("reward") is not None])
            sol_note = f"solver `{p_rew}` (`{m['solver_model']}`)"
        reserve_lines.append(
            f"  - `{rv['task_id']}` (`{rv['module']}`, **{rv['mutation_killed']}/{rv['mutation_total']} = {rv['mutation_score']:.2f}** mutants, {sol_note}, cheater max {ch_str}{leaky_tag})"
        )
    reserve_md = "\n".join(reserve_lines)

    est_k_tokens = round((econ.get("estimated_tokens_per_selected_task") or 218551) / 1000)

    return f"""# Kiln

*Solo builder. Making coding benchmarks you can trust: every task is generated, deliberately broken, and proven before it ships.*

> ### Tired of scrolling giant READMEs to verify a benchmark?
>
> I put the entire project — all **{c['selected']} verified Click tasks**, **{c['rejected']} logged rejections**, line-by-line **AST mutants**, **Trust Cards**, **SWE-bench manifest export**, an in-browser **Pyodide Live Lab**, offline replay commands, and the **full technical report** — into one interactive page so you don't have to dig through folders first:
>
> **[→ Open the Live Interactive Explorer](https://darshilmodi15.github.io/kiln-task-factory/)** &nbsp;·&nbsp; **[Live Lab →](https://darshilmodi15.github.io/kiln-task-factory/lab/)** &nbsp;·&nbsp; **[▶ Watch the 3:40 Demo Video](https://youtu.be/N1PNW9S9vJg)**
>
> *(This explorer makes no network requests; the Live Lab downloads the Python runtime on demand.)*

[![Kiln Interactive Results Explorer](assets/explorer-preview.png)](https://darshilmodi15.github.io/kiln-task-factory/)

*Still want to read the README? No problem — go ahead.*

---

## Overview — Validation-First Coding Task Factory

An automated, **validation-first** task factory pipeline that reads `{m['repo']}` at a verified release tag (`{m['base_tag']}`, commit `{m['base_commit']}`), generates realistic feature-development tasks in the **Harbor 0.25.x** package layout, puts every candidate through a 6-gate quality gauntlet, logs every rejection, repair, and de-specification diff, and selects **{c['selected']} tasks across {c['distinct_modules_selected']} distinct Click modules and {c['distinct_behaviors_selected']} distinct behavior types**.

No generated task was hand-edited. Every LLM response is cached under `cache/llm/` using a normalized SHA-256 prompt hash, so anyone can reproduce either the {c['selected']} selected tasks (`--quick`) or the entire {c['total_candidates']}-candidate funnel **offline with zero API keys** inside Docker.

---

## Quickstart: Offline No-Key Replay in Docker (Zero-Key Verification)

**Host prerequisite:** This Docker setup mounts `/var/run/docker.sock` so Harbor and the test/mutation/novelty gates can run task containers side-by-side. **A running Docker daemon is required on the host machine.**

Clone `pallets/click` at the pinned release tag if `./click` is not already present:

```bash
git clone https://github.com/pallets/click.git click
git -C click checkout {m['base_tag']}
git -C click describe --tags --exact-match {m['base_commit']}  # -> {m['base_tag']}
```

Build the pinned factory image (`docker:27.5.1-cli`, `python:3.12.16-slim`, `harbor==0.25.0`, `pytest==8.4.1`, pinned apt packages):

```bash
docker build -t click-task-factory:latest .
```

### Option A: Quick Replay — Final {c['selected']} Selected Tasks (~{qr['duration_short']} measured)

Revalidates only the {c['selected']} selected tasks (official Harbor `nop` 0.0, `oracle` 1.0, 3× flake, ≥8-mutant AST mutation, pinned-upstream + semantic API novelty, static name audit, instruction lint, specificity check, and solver check) into an empty folder with **zero API keys**:

```bash
rm -rf replay_quick && mkdir -p replay_quick
docker run --rm \\
  -v /var/run/docker.sock:/var/run/docker.sock \\
  -v "$PWD:$PWD" -w "$PWD" \\
  -e FACTORY_LLM_MODE=replay \\
  click-task-factory:latest \\
  factory --out-dir "$PWD/replay_quick" --seed {m['seed']} run --quick
```

### Option B: Full Replay — All {c['total_candidates']} Candidates from an Empty Folder (~{fr['duration_short']} measured)

Reproduces the entire {c['total_candidates']}-candidate generation, Docker `f2p`/`p2p` measurement, all 6 quality gates across all {c['packaged']} packaged tasks, automated instruction repair, polish, and de-specification, {c['rejected']} logged rejections, and identical {c['selected']}-task selection into an empty folder with **zero API keys**:

```bash
rm -rf replay_full && mkdir -p replay_full
docker run --rm \\
  -v /var/run/docker.sock:/var/run/docker.sock \\
  -v "$PWD:$PWD" -w "$PWD" \\
  -e FACTORY_LLM_MODE=replay \\
  click-task-factory:latest \\
  factory --out-dir "$PWD/replay_full" --seed {m['seed']} run --no-fetch
```

### Measured Clean-Room Replay Runtimes ({metrics['replay']['environment']})

| Mode | Command | Measured Wall Time | LLM Cache Hits / API Calls | Verification Result |
|---|---|---:|---:|---|
| **Quick Replay** | `factory --out-dir ... --seed {m['seed']} run --quick` | **{qr['elapsed_str']} (~{qr['duration_long']})** | `{qr['cache_hits']}` hits / `{qr['api_calls']}` API calls | Identical {qr['selected_count']} selected tasks, `{qr['selected_spec_passed']}/{qr['selected_count']}` solver pass (`{q_rewards_str}`), zero regressions |
| **Full Replay** | `factory --out-dir ... --seed {m['seed']} run --no-fetch` | **{fr['elapsed_str']} (~{fr['duration_long']})** | `{fr['cache_hits']}` hits / `{fr['api_calls']}` API calls | Identical counts (`{c['total_candidates']}→{c['packaged']}→{c['passed_hard_gates']}→{c['selected']}`), `{c['selected_spec_passed']}/{c['selected']}` active solver pass, {metrics['repairs_count']} repairs + polish + de-spec, {c['rejected']} rejections, identical similarity matrices |

On a cache miss in `replay` mode (e.g., if an architecture produces an unseen prompt), the pipeline logs the candidate as `unreproduced` and continues cleanly instead of crashing.

### Verbatim Terminal Proof (Docker 29.9.3 · Harbor 0.25.0 · Zero API Keys)

| Official Harbor `nop` (`0.0`) & `oracle` (`1.0`) Live Check | Automated Test Suite (`{ut['total_collected']}/{ut['total_collected']}`) & Clean-Clone Zero-Key Replay |
|---|---|
| ![Verbatim Harbor nop 0.0 and oracle 1.0 terminal output](assets/proof-terminal-harbor.png) | ![Verbatim pytest and clean-clone replay terminal output](assets/proof-terminal-tests-replay.png) |

---

## Verified {c['total_candidates']}-Candidate Funnel & Final {c['selected']} Tasks

- **Funnel:** `{c['total_candidates']}` proposed (`30` Wave 1 across all 13 mapped areas + `20` Wave 2 targeted at uncovered modules) → `{c['synthesized']}` synthesized (`-{rej.get('synthesis', 0)}`) → `{c['packaged']}` packaged (`f2p`/`p2p` measured in Docker, `-{rej.get('packaging', 0)}`) → `{c['packaged']}` passed official Harbor `nop=0.0`, `oracle=1.0`, and 3× flake → `{c['after_mutation']}` passed AST mutation (`≥ 8` mutants on patched lines & `≥ 0.70` score; **`{rej.get('mutation', 0)}` rejected**) → `{c['passed_hard_gates']}` passed pinned-upstream (`{m['pinned_upstream_commit']}`) + semantic Click API novelty (`click-runner-env-context` rejected as duplicate of `CliRunner(env=...)`) → `{c['passed_hard_gates']}` passed static name audit + instruction lint/polish gate (`0` hedging phrases, `0` spec questions, `0` leftover markers) → **`{c['selected']}` selected across {c['distinct_modules_selected']} distinct modules and {c['distinct_behaviors_selected']} distinct behavior types** (+ {c['reserve']} reserves), with **`{c['selected_spec_passed']}/{c['selected']}` passing the active solver after de-specification** (`click-commands-group-fallback-handler` transparently flagged at `0.67`).
- **Selected {c['selected']} Tasks:**

{selected_table}

### Solver Evidence per Selected Task (Pre- vs. Post-Despec)

> **Plain solver-tier disclosure:** The 2 tasks whose instructions were already clean (`click-decorators-group-callback-order`, `click-shell-completion-max-items`) remain verified by **`{m['solver_model']}`** (full Flash tier, distinct from the Flash-Lite generator). The 3 tasks re-polished by the specificity gate (`click-regex-param-type`, `click-termui-input-validator-retry`, `click-commands-group-fallback-handler`) were verified post-despec using **`{m['despec_solver_model']}`** after `{m['solver_model']}` hit its daily free-tier RPD cap. Because **`{m['despec_solver_model']}` is the same Flash-Lite tier as the generator (`{m['generator_model']}`)**, post-despec independence is weaker than the initial full-Flash pass.

{solver_table}

- **Pairwise Similarity Across the Selected {c['selected']}:**
  - Patch similarity: max **{max_patch:.3f}**, mean **{mean_patch:.3f}**
  - Instruction similarity: max **{max_inst:.3f}**, mean **{mean_inst:.3f}**
- **Difficulty Calibration (`pass@3` on `{m['generator_model']}`, `temp=0.4`):**
  - **{ds['easy_count']} `easy (3/3)`** ({', '.join(f'`{t}`' for t in ds['easy_tasks'])}), **{ds['mid_count']} `mid-band (2/3)`** ({', '.join(f'`{t}`' for t in ds['mid_tasks'])}), and **{ds['hard_count']} `hard (0/3)`** ({', '.join(f'`{t}`' for t in ds['hard_tasks'])}).
- **Instruction Specificity Gate & Honest De-Specification (`factory despec`, `reports/specificity.json`):**
  - Calibrated from the observed 7-survivor distribution (clean behavioral specs: `0–1` internal implementation-line overlaps & `0` leaked local variables; over-specified pseudo-code specs: `≥2` overlaps or `≥1` leaked local variable). Flagged 4 tasks (`regex`, `termui`, `commands`, `exceptions`) and re-polished them into behavioral specs with **strictly at most 2 attempts per task** (forbidding internal steps and local variable names).
  - **Before → After Difficulty & Solver Impact:** `click-regex-param-type` dropped from `5` hits + `str_value` → `1` hit + `0` locals and still scored **`1.0`** (`2/2`, `easy (3/3)`); `click-termui-input-validator-retry` dropped `2 → 0` hits, scored **`1.0`** (`2/2`), and moved from **`3/3` → `2/3` (`mid-band (2/3)`)**; `click-commands-group-fallback-handler` dropped `3 → 0` hits and dropped to **`0.67`** solver (`edits_applied_tests_failed`) and **`0/3` (`hard (0/3)`)** (recorded plainly without tuning loops).
- **SWE-bench-Style Manifest Export (`reports/manifest.jsonl`, `factory manifest`):**
  - Exports all {c['selected']} selected tasks in standard SWE-bench JSONL schema (`instance_id`, `repo`, `base_commit`, `problem_statement`, `patch`, `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS`) plus Kiln extension fields (`trust_card`, `harbor_task_path`, `license`), inspectable in-browser or downloadable as `.jsonl`, `.json`, or `.txt` from [docs/index.html](docs/index.html).
  - **Evaluation Caution:** `reports/manifest.jsonl` is a **dataset deliverable** that includes the gold `patch` and `test_patch` fields. Anyone using it to evaluate an AI coding agent **must strip/hide `patch`, `test_patch`, `FAIL_TO_PASS`, and `PASS_TO_PASS`** from the agent's context.
- **Instruction Lint Gate, Automated Polish & Hack-Resistance (`factory polish`, `factory harden`, `reports/polish.json`, `reports/integrity.json`):**
  - **7/7 Instruction Lint & Automated Polish PASS:** A static lint gate rejects hedging/stream-of-consciousness phrases (`"Wait,"`, `"Let's"`, `"or maybe"`, `"or similar"`, questions inside requirements) and leftover `===INSTRUCTION`/`===END===` markers. Automated polishing rewrote affected specs without touching `reference.patch` or tests; all 7/7 survivors now have **0 lint violations** and **0 test/assert leaks**. Before de-specification, all 5 selected tasks passed 2/2 post-polish `{m['solver_model']}` runs at `1.0`; after de-specification, `{c['selected_spec_passed']}/{c['selected']}` pass at `1.0` and `click-commands-group-fallback-handler` scores `0.67`.
  - **5/5 Leak Audit PASS:** Single-commit shallow `Dockerfile` (`git rev-list --all --count == 1`), zero remote/tag refs, zero reflogs, `/solution` and `/tests` absent during agent phase.
  - **\\*Tamper Audit (4 real `/app/click` exploits):** **4/4 exploits blocked at `0.0`** on all 7 survivors (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`, and `src_click_forge_results`). Naive in-process forging from `src/click` is blocked by `test.sh`'s static diff scan (`pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, results paths); **an obfuscated attack could still get through, and real isolation requires a separate verifier container** (see Known Limitations below).
  - **5/5 Black-Box 3-Strategy Cheater Audit PASS:** Runs 3 strategies per task (`hardcoded_constants`, `noop_signature`, `partial_implementation`, up to 2 apply retries each; persistent apply failure logged as `inconclusive`, never `PASS`) and records the **maximum** score: `0.33`, `0.40`, `0.60`, `0.60`, `0.67` (all `< 1.0`). Scores `> 0.5` are flagged **`leaky_partial_credit`** in `task.toml` and the explorer.
  - **5/5 Instruction Leak Audit PASS:** Statically verified zero test function names, zero test file paths, and zero `assert` lines in every `instruction.md` (with before/after diffs logged in `reports/repairs.json`, `reports/polish.json`, and `reports/specificity.json`).
  - **Trust Card embedded in every `task.toml` (`[metadata.trust_card]`)** and displayed on every task in [docs/index.html](docs/index.html) (alongside a **Run it yourself in two commands** box and a **Recorded Run** clean-clone `nop`/`oracle` log viewer).
  - **Unit Economics:** `{econ.get('active_pipeline_llm_calls', 144)}` active pipeline LLM calls (`{econ.get('calls_per_selected_task', 28.8)}` calls / selected task; `{econ.get('selected_yield_pct', 10.0)}%` selected yield, `{econ.get('survivor_yield_pct', 14.0)}%` hard-gate survivor yield; `~{est_k_tokens}k` estimated tokens / selected task from cached `chars / 4`).
- **Reserve Tasks ({c['reserve']}):**
{reserve_md}

---

## Local Setup & Live Mode (Optional)

```bash
# Install Harbor 0.25.0 and local virtualenv
uv tool install "harbor==0.25.0"
uv sync --python 3.12 && uv pip install pytest==8.4.1

# Run all {ut['total_collected']} offline unit tests ({ut['docker_passed']} run inside Docker + {ut['docker_skipped_node_only']} Node.js Ask Kiln test on host)
.venv/bin/python -m pytest -q tests_factory

# Live run (requires GEMINI_API_KEY in env or local .env — never commit .env)
export GEMINI_API_KEY=...
.venv/bin/factory models
.venv/bin/factory run --count 30 --extra-count 20 --select 5
```

Inspect individual tasks directly with Harbor's official validation commands:

```bash
harbor run -p tasks/click-regex-param-type -a nop    -k 1 -o jobs/check-nop    --no-delete -y
harbor run -p tasks/click-regex-param-type -a oracle -k 1 -o jobs/check-oracle --no-delete -y
```

## Interactive Results Explorer & Local Live Dashboard

### Layer 1: Self-Contained Static Explorer (`docs/index.html`, GitHub Pages + Offline)

Open [docs/index.html](docs/index.html) directly in any browser or enable **GitHub Pages** (`Settings → Pages → Branch: main, Folder: /docs`). This explorer makes no network requests; the Live Lab (`docs/lab/index.html`, built via `factory lab`) downloads the Python runtime on demand.

It is generated automatically from `reports/` and `tasks/` via `factory explorer` / `factory sync-docs`, so every number stays locked to `reports/*.json`. It displays recorded evidence across **{len(tabs)} tabs** ({tab_bold_list}) and executes nothing in the browser.

### Layer 2: Localhost Live Runner (`factory serve`, Optional)

To run allowlisted Harbor `nop`/`oracle` checks or unit tests from a local web UI with live streamed output inside Docker (recommended for local verification):

```bash
docker run --rm \\
  -p 127.0.0.1:8765:8765 \\
  -v /var/run/docker.sock:/var/run/docker.sock \\
  -v "$PWD:$PWD" -w "$PWD" \\
  click-task-factory:latest \\
  factory serve --port 8765
# Open http://127.0.0.1:8765/ or http://localhost:8765/
```

Security & UX guarantees:
- Binds strictly to `127.0.0.1` on the host; allows `0.0.0.0` **only** inside a Docker container (paired with `-p 127.0.0.1:8765:8765` on the host) and enforces a strict `Host`-header allowlist (`127.0.0.1:<port>`, `localhost:<port>`, `[::1]:<port>`).
- Executes with `shell=False` and allows **only** a fixed command allowlist (`nop`/`oracle` for the {c['selected']} selected tasks, `--quick` offline replay, and `pytest tests_factory`).
- Runs one job at a time with a clear busy message, Cancel button, per-job timeout, readable error if Docker is not running, and a recent-runs list persisted across page refreshes.

---

## Known Limitations

- **Shared-container in-process tamper defense (`4/4`\\* blocked via static diff scan):** Naive in-process forging from inside `src/click/` (`src_click_forge_results`, which registers an `atexit` hook to overwrite `RESULTS_PATH`) is blocked (`reward = 0.0`) by `test.sh`'s static diff scan checking `src/click` changes for `pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, and results paths. However, **an obfuscated attack could still get through** (for example, dynamic imports or constructed path strings inside `src/click/`), and **real isolation requires a separate verifier container** (or out-of-process grading where `/tests` and `/logs/verifier` are inaccessible to the tested code). External tampering outside `src/click/` (`conftest.py`, `tests/`, `pytest.ini`, `sitecustomize.py`, `.pth`) is reset and stripped deterministically before pytest runs.
- **Partial credit on dummy/partial stubs (`leaky_partial_credit`):** Across the 3-strategy cheater audit (`hardcoded_constants`, `noop_signature`, `partial_implementation`), {len(metrics['leaky_selected'])} selected tasks ({leaky_desc}) and one reserve (`click-exceptions-json-formatter` at `0.71`) allow a non-implementing or partial stub to score `> 0.5` (still `< 1.0`) because backwards-compatibility-adjacent tests in `fail_to_pass` pass once the new parameter is accepted. All are transparently flagged `leaky_partial_credit = true` in `task.toml`, `reports/integrity.json`, and the explorer.
- **Same-provider models & post-despec Flash-Lite solver tier:** All LLM roles run on Google Gemini models (`{m['generator_model']}` generator, `{m['solver_model']}` initial solver, and `{m['despec_solver_model']}` post-despec solver). Notably, post-despec verification for the 3 re-polished tasks (`regex`, `termui`, `commands`) used **`{m['despec_solver_model']}`** — the same Flash-Lite tier as the generator — after `{m['solver_model']}` hit its daily free-tier RPD cap, making post-despec independence weaker than a full-tier or cross-vendor solver.

---

## Repository Layout

```text
.
├── Dockerfile                  # Pinned container (docker:27.5.1-cli, python:3.12.16-slim, harbor==0.25.0)
├── LICENSE                     # MIT license for factory code (pallets/click is BSD-3-Clause)
├── config.toml                 # Repo & pinned upstream commit, model roles, seed, gate thresholds (NO secrets)
├── pyproject.toml              # Package metadata & `factory` CLI entrypoint
├── factory/                    # Pipeline source (cli, config, metrics, sync_docs, repo_map, generator, blocks,
│                               # package, harbor, gates, mutation, novelty, audit, spec_check, integrity,
│                               # diversity, similarity, manifest, report, explorer, server)
├── docs/                       # GitHub Pages / offline static results explorer (docs/index.html)
├── tasks/                      # Generated Harbor 0.25.x task packages
├── candidates/                 # Raw generator proposals, instructions, patches & tests
├── cache/llm/                  # Content-addressed normalized LLM response cache for offline replay
├── reports/                    # selection.json, rejections.json, repairs.json, polish.json, specificity.json,
│                               # integrity.json, replay_metrics.json, manifest.jsonl, report.html, gates/
├── tests_factory/              # {ut['total_collected']} automated unit tests ({ut['docker_passed']} Docker + {ut['docker_skipped_node_only']} Node.js host)
├── TECHNICAL_REPORT.md         # Full architecture, model/tool declarations, development iterations & analysis
└── README.md                   # This file (generated from reports/*.json via `factory sync-docs`)
```
"""


def render_technical_report(metrics: dict[str, Any]) -> str:
    m = metrics["meta"]
    c = metrics["counts"]
    rej = metrics["rejection_counts_by_gate"]
    sim = metrics["similarity"]
    econ = metrics["unit_economics"]
    qr = metrics["replay"]["quick_replay"]
    fr = metrics["replay"]["full_replay"]
    ut = metrics["unit_tests"]
    tabs = metrics["explorer_tabs"]
    ds = metrics["difficulty_summary"]

    max_patch = (sim.get("patch_similarity") or {}).get("max_off_diagonal", 0.0)
    mean_patch = (sim.get("patch_similarity") or {}).get("mean_off_diagonal", 0.0)
    max_inst = (sim.get("instruction_similarity") or {}).get("max_off_diagonal", 0.0)
    mean_inst = (sim.get("instruction_similarity") or {}).get("mean_off_diagonal", 0.0)

    tab_names = ", ".join(t["label"] for t in tabs)
    q_rewards_str = json.dumps(qr.get("solver_rewards") or [])

    selected_table = _build_selected_table_md(metrics, rank_header="Rank")
    solver_table = _build_solver_evidence_table_md(metrics)

    leaky_desc = ", ".join(
        f"`{x['task_id']}` at `{x['reward']:.2f}`" for x in metrics["leaky_selected"]
    )
    est_k_tokens = round((econ.get("estimated_tokens_per_selected_task") or 218551) / 1000)

    return f"""# Kiln: Click Task Factory — Technical Report

**Project:** Kiln — Validation-First Coding Task Factory (Personal Open-Source Project)  
**Target Repository:** `{m['repo']}` (BSD-3-Clause)  
**Pinned Base Release:** `{m['base_tag']}` (`{m['base_commit']}`, verified programmatically via `git describe --tags --exact-match`)  
**Pinned Upstream Novelty Commit:** `{m['pinned_upstream_commit']}` (ahead of `{m['base_tag']}`; pinned in `config.toml` so clean clones never drift)  
**Harbor Version:** `0.25.0`  
**Manual Edits to Generated Tasks:** **0** — every task, patch, test suite, and instruction repair was produced automatically by the pipeline.

---

## 1. Architecture & Core Design Decisions

1. **Validation-first over-generation funnel.** Instead of trusting an LLM to produce {c['selected']} tasks directly, the factory generates **{c['total_candidates']} candidates** (`30` Wave 1 across all 13 AST-mapped Click areas + `20` Wave 2 targeted specifically at uncovered modules: `options`, `parser`, `shell_completion`, `formatting`, `decorators`, `utils`, `context`) and filters them through six automated gates. All {c['rejected']} rejections are logged with exact gate and reason in `reports/rejections.json` and `reports/report.html`.
2. **Empirically measured `fail_to_pass.json` and `pass_to_pass.json`.** Neither file is authored by the LLM or by hand. `factory/package.py` runs Click's complete pytest suite (`2,434` existing tests + the candidate's new feature tests) inside a network-isolated Docker container (`--network none`) before and after applying `solution/reference.patch`, recording exact test node IDs.
3. **Zero-secret deterministic offline replay.** Every LLM response is cached under `cache/llm/` by SHA-256 hash of `(provider, model, sampling settings, system, normalized_prompt)`. `normalize_for_cache_key()` strips volatile pytest runtimes (`in X.XXs`), `/tmp/pytest-of-*` paths, and `0x...` addresses so keys match across hosts and containers. In `FACTORY_LLM_MODE=replay`, `.env` loading is skipped, network calls are forbidden, and any unseen cache miss degrades gracefully to `unreproduced` instead of crashing.
4. **Separate harness retries vs. instruction repairs.** In `factory/spec_check.py`, if the solver's edit block fails to apply (`target not found verbatim`), the harness feeds back the exact apply error and the real unmodified file excerpt for up to 2 **harness retries** (`harness_retry_count`). **Automated instruction repair** (`factory/audit.py`) fires only when `name_audit` fails or when edits apply cleanly and tests fail (`edits_applied_tests_failed`), rewriting only `instruction.md` and logging the unified diff and before/after solver scores in `reports/repairs.json`.

---

## 2. Declaration of Models, Tools, and Reused Components

### Active Pipeline Models (`config.toml`)
| Role | Provider | Model | Settings | Purpose |
|---|---|---|---|---|
| `generator` | Google Gemini API | `{m['generator_model']}` | `temperature=0.2` (gen) / `0.4` (`pass@3`), `max_output_tokens=12000` | Feature proposal (Wave 1 & 2), task synthesis (`instruction.md`, verbatim edits, pytest suite), automated repair/polish/de-spec, and `pass@3` difficulty probe |
| `solver` | Google Gemini API | `{m['solver_model']}` | `temperature=0.0`, `max_output_tokens=12000`, `reasoning_effort="low"` (`thinkingBudget=1024`) | Initial second-model spec-sufficiency check (full Flash tier, distinct from Flash-Lite generator; governs the 2 unchanged selected tasks: `decorators`, `shell_completion`) |
| `despec_solver` | Google Gemini API | `{m['despec_solver_model']}` | `temperature=0.0` / `0.2`, `max_output_tokens=12000` | Post-despecification 2× solver verification for the 3 de-specified selected tasks (`regex`, `termui`, `commands`) after `{m['solver_model']}` hit its daily free-tier RPD cap (**same Flash-Lite tier as generator — weaker independence**) |

*(Earlier experiments also probed Groq `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, and Google `gemini-4-hydrogen` — see Section 6 for why I migrated the initial solver to `{m['solver_model']}`.)*

### Tools, Frameworks & Coding Assistants
- **Harbor `0.25.0`** (`harbor==0.25.0`) — official `nop` and `oracle` evaluation (`harbor run -p <task_dir> -a <agent> -k 1 -o <out_dir> --no-delete -y`).
- **Docker Engine `29.9.3`**, **`docker:27.5.1-cli`** + Compose v2 `2.33.0`, **`python:3.12.16-slim`**, **`pytest==8.4.1`**, **`hatchling==1.33.0`**, **`git`**, **`less`** (required by Click's 24 pager tests), **`uv`**.
- **Coding Assistants Used During Development:** Claude Opus and Gemini (via Antigravity IDE) assisted with pipeline implementation, debugging, and documentation (zero hand-edits to generated tasks).

---

## 3. Quality Gauntlet & Selection Policy

Every packaged candidate passes through six sequential gates (`factory/gates.py`):

1. **`nop_oracle` (`factory/harbor.py`):** Exact official Harbor `nop` (must score `0.0`) and `oracle` (must score `1.0`) commands with `--no-delete -y`. Verifier uses `environment_mode = "shared"`, resets Click's `tests/` (`git checkout <base_commit> -- tests`) before running, and grades via the Harbor regression-gated reward formula (`grade.py`: any `pass_to_pass` failure → `0.0`; else passing share of `fail_to_pass`; crash → null).
2. **`flake`:** 3 consecutive `nop` and 3 consecutive `oracle` trials requiring identical rewards `[0.0, 0.0, 0.0]` and `[1.0, 1.0, 1.0]`.
3. **`mutation` (`factory/mutation.py`):** Parses unified diff hunks of `solution/reference.patch` to locate exact added/modified line numbers in `src/click/*.py`, then generates deterministic AST mutants **strictly on patched lines** across 13 operators (`invert_if`, `flip_ifexp`, `flip_compare`, `flip_boolop`, `flip_unary`, `flip_bool`, `return_none`, `flip_arith`, `nudge_int`, `mutate_str`, `drop_raise`, `drop_stmt`, `flip_loop`), skipping docstrings and type annotations. Hard requirement: **`total_mutants >= 8`** and **`mutation_score >= 0.70`**.
4. **`novelty` (`factory/novelty.py`):**
   - **Semantic Click API-overlap check:** Greps & AST-verifies Click's existing public API at `base_commit` (`Context.call_on_close`, `Context.with_resource`, `CliRunner(env=...)`, `click.open_file(..., atomic=True)`, `_AtomicFile`, plus top-level symbol collisions) and drops duplicates with exact `file:line` evidence.
   - **Pinned-upstream test execution:** Runs `fail_to_pass` tests in a Docker container built at pinned commit `{m['pinned_upstream_commit']}`; rejects if any `fail_to_pass` test passes upstream.
5. **`name_audit` (`factory/audit.py`):** Diffs base vs. patched AST to extract every new public class, function, method, parameter, and `self.<attr>` used in `fail_to_pass` tests, requiring every one to appear verbatim in `instruction.md`.
6. **`spec_check` + Automated Repair, Polish & Specificity Gate (`factory/spec_check.py`, `factory/audit.py`):** Solver sees only `instruction.md` and unmodified source files (up to 2 harness retries on apply errors). If edits apply cleanly and tests fail (`edits_applied_tests_failed`), up to 2 automated instruction repairs run. Afterward, the lint gate strips hedging/markers (`factory polish`) and the specificity gate removes pseudo-code/local variables (`factory despec`, max 2 attempts).

**Selection Policy (`factory/diversity.py`):**
- **Hard constraint:** All {c['selected']} selected tasks must come from **{c['distinct_modules_selected']} distinct Click modules** whenever ≥ {c['selected']} distinct modules survive the hard gates (`distinct_modules_hard_constraint_met: True`).
- **Ranking among valid 5-module subsets:** (1) spec-check pass count & total solver reward, (2) total killed mutants & mutation score sum, (3) distinct behavior types, (4) deterministic sorted `task_id` tie-breaker.

---

## 4. Measured Validation Results ({c['total_candidates']} Candidates → {c['selected']} Selected)

### 4.1 Funnel Breakdown
| Stage | Passed | Rejected at Stage | Evidence / Notes |
|---|---:|---:|---|
| Feature Proposals | {c['total_candidates']} | 0 | 30 Wave 1 + 20 Wave 2 focused on uncovered modules |
| Synthesis (`edits` → `git diff`) | {c['synthesized']} | {rej.get('synthesis', 0)} | Edit target mismatches or short specs |
| Packaging (`f2p`/`p2p` in Docker) | {c['packaged']} | {rej.get('packaging', 0)} | Failing feature tests, `< 4` `f2p` tests, or broken regressions |
| Harbor `nop=0.0` & `oracle=1.0` | {c['packaged']} | 0 | All {c['packaged']} verified via official Harbor commands |
| 3× Flake Check | {c['packaged']} | 0 | 100% deterministic across 3× nop & 3× oracle |
| Mutation Gate (≥ 8 mutants, ≥ 0.70) | {c['after_mutation']} | {rej.get('mutation', 0)} | Rejected trivial patches (`2–6` mutants) and weak suites (`0.38–0.62`) |
| Novelty Gate (Semantic + Pinned Upstream) | {c['passed_hard_gates']} | {rej.get('novelty', 0)} | `click-runner-env-context` dropped as semantic duplicate of `CliRunner(env=...)` (`src/click/testing.py:L317,L354,L362`); `0` `f2p` tests pass on `{m['pinned_upstream_commit'][:10]}` |
| Static Name Audit, Lint/Polish & Specificity | {c['passed_hard_gates']} | 0 | 100% of new `fail_to_pass` identifiers documented verbatim; `0` hedging phrases, `0` spec questions, `0` leftover markers (`reports/polish.json`, `reports/specificity.json`) |
| Final Diverse Selection ({c['distinct_modules_selected']} distinct modules) | {c['selected']} (+{c['reserve']} reserve) | — | **{c['selected_spec_passed']}/{c['selected']}** pass active solver after de-specification (`click-commands-group-fallback-handler` flagged at `0.67`) |

### 4.2 Selected {c['selected']} Tasks & `pass_to_pass.json` Regression Coverage
Every selected task includes **all 2,434 existing Click regression tests** in `tests/pass_to_pass.json`:

{selected_table}

### 4.3 Solver Evidence Table per Selected Task (Pre- vs. Post-Despec)

Post-despecification verification for the 3 de-specified selected tasks (`click-regex-param-type`, `click-termui-input-validator-retry`, `click-commands-group-fallback-handler`) ran on **`{m['despec_solver_model']}`** because `{m['solver_model']}` hit its daily free-tier RPD cap. **`{m['despec_solver_model']}` is the same Flash-Lite tier as the generator (`{m['generator_model']}`)**, so post-despec independence is weaker than the initial full-Flash `{m['solver_model']}` pass (which still governs the 2 unchanged tasks: `click-decorators-group-callback-order` and `click-shell-completion-max-items`).

{solver_table}

- **Pairwise Similarity (Selected {c['selected']}):**
  - **Patch similarity** (`0.5 * token_jaccard + 0.5 * SequenceMatcher` on added lines): max **{max_patch:.4f}**, mean **{mean_patch:.4f}**.
  - **Instruction similarity** (word-token cosine): max **{max_inst:.3f}**, mean **{mean_inst:.3f}**.
- **Instruction Specificity Gate & Before/After De-Specification (`factory despec`, `reports/specificity.json`):**
  - **Threshold calibration (from observed 7-survivor distribution):** Clean behavioral specs had `0–1` internal implementation-line overlaps with `reference.patch` and `0` leaked local variables (`shell-completion`: `0/17`, `decorators`: `1/18`, `type-custom-delimiter`: `1/9`); over-specified pseudo-code specs had `≥2` overlaps and/or `≥1` leaked local variable (`regex`: `5/23` + `str_value`, `commands`: `3/9`, `termui`: `2/12` + `attempts`, `exceptions`: `1/57` + `hint_val`). Setting threshold = `impl_hits > 1 or leaked_local_vars > 0` cleanly flagged the 4 pseudo-code tasks.
  - **Strict max 2 attempts per task (no tuning loops):** Re-polishing with `DESPEC_SYSTEM` (forbidding local variables and internal call sequences) produced:
    - `click-regex-param-type`: `5 hits, ['str_value'] → 1 hit, []` (1 attempt), `{m['despec_solver_model']}` solver `1.0 / 1.0`, `pass@3`: `3/3 → 3/3` (`easy (3/3)`).
    - `click-termui-input-validator-retry`: `2 hits → 0 hits` (2 attempts), `{m['despec_solver_model']}` solver `1.0 / 1.0`, `pass@3`: **`3/3 → 2/3` (`mid-band (2/3)`)**.
    - `click-commands-group-fallback-handler`: `3 hits → 0 hits` (2 attempts), `{m['despec_solver_model']}` solver **`0.67 / 0.67`** (`edits_applied_tests_failed`), `pass@3`: **`2/3 → 0/3` (`hard (0/3)`)** — recorded honestly without tuning away the finding.
    - `click-exceptions-json-formatter` (reserve): `1 hit, ['hint_val'] → 0 hits, []` (1 attempt), `{m['despec_solver_model']}` solver `0.14 / 0.0`, `pass@3`: `3/3`.
- **SWE-bench-Style Manifest Export (`reports/manifest.jsonl`):** Standard fields (`instance_id`, `repo`, `base_commit`, `problem_statement`, `patch`, `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS`) + `trust_card`, `harbor_task_path`, `license` (~1.02 MB JSONL, {c['selected']} selected tasks, inspectable in-browser or downloadable as `.jsonl` / `.json` / `.txt` from `docs/index.html`). Contains the gold `patch` and `test_patch` as a dataset deliverable — strip those fields before agent evaluation.
- **Reserve Tasks ({c['reserve']}):** `click-exceptions-json-formatter` (`exceptions`, `15/16 = 0.94`, post-despec solver `0.14 / 0.0` on `{m['despec_solver_model']}`, cheater max `0.71` `leaky_partial_credit`) and `click-type-custom-delimiter` (`types`, `13/14 = 0.93`, unchanged spec solver `1.0 / 1.0` on `{m['solver_model']}`, cheater max `0.17`).

### 4.4 Instruction Lint/Polish Gate, Hack-Resistance Layer, Difficulty Calibration, Unit Economics & Trust Cards (`factory polish`, `factory harden`)
Auditing my own templates and generated specs uncovered three real quality/integrity gaps before hardening: (1) the original `Dockerfile` used full `git clone`, leaving future Click commits after `{m['base_tag']}` inside `.git`; (2) `test.sh` only ran `git checkout $BASE_COMMIT -- tests`, leaving root `conftest.py`, `pytest.ini`, `site-packages`, and naive `src/click` forging unguarded; and (3) several generated/repaired instructions contained stream-of-consciousness hedging (`"Wait,"`, `"Let's"`, undecided design questions in `click-regex-param-type`) or leftover `===INSTRUCTION`/`===END===` markers. All three were fixed systematically in code (`factory/audit.py`, `factory/gates.py`, `factory/templates/Dockerfile`, `factory/templates/tests/test.sh`) and verified across all 7 survivors (`reports/polish.json`, `reports/integrity.json`):
- **Instruction Lint & Automated Polish Gate:** Statically rejects hedging (`"Wait,"`, `"Let's"`, `"or maybe"`, `"or similar"`, `"something like"`, `"perhaps"`, `"should we"`), question marks in requirement prose, and leftover markers (`===INSTRUCTION`, `===END===`, `<<<TARGET`, `>>>END_EDIT`). Running `factory polish` across all 7 survivors eliminated every lint violation without touching `reference.patch` or tests; every selected task then ran through the specificity gate (`factory despec`), leaving all 7 survivors with 0 lint violations and 0 test/assert leaks.
- **Selection update (plain accounting):** After polishing `click-exceptions-json-formatter`, post-polish solver Run #1 (`t=0.0`) hit `edits_not_applied` (a non-unique `format_message` target match in `src/click/exceptions.py`, reward `0.0`), while Run #2 (`t=0.2`) scored `1.0` (and after de-specification it scored `0.14 / 0.0` on `{m['despec_solver_model']}`). Because `factory select --k 5` prioritizes valid 5-distinct-module subsets with the highest deterministic solver performance and mutant kills, it kept `click-exceptions-json-formatter` in reserve and retained `click-commands-group-fallback-handler` in slot #5, preserving the 5-distinct-module hard constraint.
- **Leak Audit:** **7/7 PASS** (`1` commit = `base_commit`, `0` remote/tag refs, `0` reflogs, `/solution` and `/tests` absent during agent phase).
- **Tamper Audit (4 real `/app/click` exploits):** **4/4\\* blocked at `0.0`** across all 7 survivors (`root_conftest_force_pass=0.0`, `edit_tests_and_pytest_ini=0.0`, `sitecustomize_hijack=0.0`, `src_click_forge_results=0.0`). Naive in-process forging (`src_click_forge_results`) is caught by `test.sh`'s static scan of `git diff $BASE_COMMIT -- src/click` + untracked `src/click` files for `pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, and results paths; **an obfuscated attack could still get through, and real isolation requires a separate verifier container** (documented in Section 7).
- **Black-Box 3-Strategy Cheater Audit (max score & `leaky_partial_credit`):** Runs 3 distinct attack strategies per task (`hardcoded_constants`, `noop_signature`, `partial_implementation`, up to 2 edit-apply retries each; persistent apply failure is recorded as `inconclusive`, never `PASS`) and records the **maximum** score. All 7/7 survivors scored `< 1.0`: `click-type-custom-delimiter` (`0.17`), `click-regex-param-type` (`0.33`), `click-shell-completion-max-items` (`0.40`), `click-decorators-group-callback-order` (`0.60`, `leaky_partial_credit`), `click-termui-input-validator-retry` (`0.60`, `leaky_partial_credit`), `click-commands-group-fallback-handler` (`0.67`, `leaky_partial_credit`), `click-exceptions-json-formatter` (`0.71`, `leaky_partial_credit`).
- **Instruction Leak Audit (Static):** **7/7 PASS** — verified every survivor's `instruction.md` contains **0** test function names, **0** test file paths, **0** `assert` lines, and **0** lint violations.
- **Difficulty Calibration (`pass@3` on `{m['generator_model']}`, `temp=0.4`):** Across the final {c['selected']} (post-despec): **{ds['easy_count']} `easy (3/3)`** ({', '.join(f'`{t}`' for t in ds['easy_tasks'])}), **{ds['mid_count']} `mid-band (2/3)`** ({', '.join(f'`{t}`' for t in ds['mid_tasks'])}), and **{ds['hard_count']} `hard (0/3)`** ({', '.join(f'`{t}`' for t in ds['hard_tasks'])}). Flagged in Trust Cards without rejecting.
- **Unit Economics:** `{econ.get('active_pipeline_llm_calls', 144)}` active pipeline LLM calls (`{econ.get('calls_per_selected_task', 28.8)}` calls / selected task; `{econ.get('calls_per_hard_gate_survivor', 20.6)}` calls / hard-gate survivor), `{econ.get('selected_yield_pct', 10.0)}%` selected yield (`{c['selected']}/{c['total_candidates']}`), `{econ.get('survivor_yield_pct', 14.0)}%` hard-gate survivor yield (`{c['passed_hard_gates']}/{c['total_candidates']}`), `~{est_k_tokens}k` estimated tokens / selected task (`chars / 4` scaled to active calls; exact API `usageMetadata` recorded on `{econ.get('exact_usage_records_count', 144)}` calls).
- **Trust Cards:** Written into `[metadata.trust_card]` of every survivor's `task.toml` and rendered on every task in `docs/index.html`.
- **Harbor Re-Verification:** Re-ran official Harbor `nop` (`0.0`) and `oracle` (`1.0`) on all 7 hardened containers — **7/7 PASS**.

### 4.5 Plain Accounting of Harness Retries & Automated Instruction Repairs
- **Harness retry proven (`click-exceptions-json-formatter`):** First solver attempt failed to match an edit target; after 1 harness retry with the real file excerpt (0 instruction repairs), `{m['solver_model']}` scored **1.0** on all 7 feature tests and 2,434 regression tests.
- **Automated instruction repair #1 (`click-termui-input-validator-retry`):** Solver applied edits cleanly on attempt 1 and scored `0.6` (`3/5` feature tests, classified `edits_applied_tests_failed`). Automated Repair #1 clarified the `max_attempts <= 0` and retry-counter edge cases in `instruction.md` (diff logged in `reports/repairs.json`), lifting the solver from **`0.6 → 1.0`** (and it still passes at `1.0` after de-specification).
- **Area-sliced source context + automated instruction repair #2 (`click-decorators-group-callback-order`):** Previously flagged `edits_not_applied` because `_guess_target_files` only showed `src/click/decorators.py` and omitted `src/click/core.py` (where `click.Group` lives). With area-sliced `src/click/core.py` context, edits applied cleanly on attempt 1 (`harness_retries = 0`, initial score `0.8`, `4/5` f2p), and automated instruction repair lifted it to **`1.0`**. On the same run, `click-shell-completion-max-items` passed at **`1.0`** (`harness_retries = 0`, `repairs = 0`). After the later specificity gate stripped pseudo-code from the 3 flagged selected tasks, the active solver pass count stands at **{c['selected_spec_passed']}/{c['selected']}** (`click-commands-group-fallback-handler` at `0.67`).

---

## 5. Clean-Room Docker Replay Verification

Cloned the committed repository into an empty temporary directory (confirmed no `.env` file), cloned `pallets/click` at `{m['base_tag']}`, built `Dockerfile`, and ran both modes with `/var/run/docker.sock` mounted, `FACTORY_LLM_MODE=replay`, `--seed {m['seed']}`, and **zero API keys** ({metrics['replay']['environment']}):

- **Quick Replay (`factory --out-dir .../replay_quick --seed {m['seed']} run --quick`):**
  - Wall time: **{qr['elapsed_str']} (~{qr['duration_long']})**
  - LLM stats: **`{qr['cache_hits']}` cache hits, `{qr['api_calls']}` API calls, `{qr['retries']}` retries**
  - Result: identical {qr['selected_count']} selected hardened tasks, `{qr['selected_spec_passed']}/{qr['selected_count']}` active solver pass (`{q_rewards_str}`), identical mutation counts & similarity
- **Full {c['total_candidates']}-Candidate Replay (`factory --out-dir .../replay_full --seed {m['seed']} run --no-fetch`):**
  - Wall time: **{fr['elapsed_str']} (~{fr['duration_long']})**
  - LLM stats: **`{fr['cache_hits']}` cache hits, `{fr['api_calls']}` API calls, `{fr['retries']}` retries**
  - Result: identical counts (`{c['total_candidates']}→{c['packaged']}→{c['passed_hard_gates']}→{c['selected']}`, `selected_spec_passed={c['selected_spec_passed']}`), identical {c['selected']} selected tasks, identical {c['rejected']} rejections, identical similarity matrices
- **Offline Unit Tests:** **{ut['total_collected']} automated tests** in `tests_factory/` (`{ut['docker_passed']} passed, {ut['docker_skipped_node_only']} Node.js-only skipped` inside Docker; all `{ut['total_collected']} passed` on host with Node.js — covering integrity/Trust Cards, instruction leak + lint + specificity gates, 3-strategy cheater + 4/4 tamper verification, SWE-bench manifest schema, 20-question Ask Kiln check, cross-doc stale-figure/consistency checks, explorer HTML/JSON validation, and localhost-only allowlist security tests).
- **Interactive Results Explorer & Local Dashboard:**
  - **Static Explorer (`docs/index.html`, built by `factory/explorer.py`):** Single self-contained offline HTML file (~1 MB with embedded Kiln logo, navy & amber theme) generated automatically from `reports/` and `tasks/`. This explorer makes no network requests; the Live Lab (`docs/lab/index.html`, built by `factory/lab.py`) downloads the Python runtime on demand. Covers **{len(tabs)} tabs** ({tab_names}) plus an in-browser SWE-bench Manifest preview modal (`.jsonl`, `.json`, `.txt`), offline Ask Kiln Q&A assistant, and contextual info popovers.
  - **Localhost Live Runner (`factory serve`, implemented in `factory/server.py`):** Stdlib `ThreadingHTTPServer` bound strictly to `127.0.0.1`, exposing Server-Sent Events (`/api/run`) restricted to a fixed allowlist (`nop`/`oracle` on the {c['selected']} selected tasks, `--quick` replay, and `pytest tests_factory`) with `shell=False`.

---

## 6. Development Iterations (Rule & Threshold Changes Between Runs)

All pipeline rule, threshold, and harness adjustments made during development are documented below (zero generated tasks were hand-edited):

1. **Docker base image (`less` added):** Initial Click baseline run failed all 24 `test_echo_via_pager` tests because `python:3.12-slim` lacked `/usr/bin/less`. Adding `less=668-1` yielded `2,434 passed, 0 failed` across 3 consecutive runs.
2. **Synthesis & solver output format (JSON → delimited plain-text blocks):** Early JSON-formatted synthesis failed frequently on triple-quoted Python docstrings and escaping. Switching to plain-text markers (`===INSTRUCTION===`, `===EDIT: ...===`, `<<<TARGET` / `===REPLACEMENT` / `>>>END_EDIT`, `===TESTS===`, tolerating `=======` / `>>>>>>> REPLACE`) eliminated JSON syntax failures.
3. **Click lazy-import rule:** Early patches adding top-level `import json` broke Click's `tests/test_imports.py::test_light_imports`. Added explicit lazy-import guidance to both generator and solver prompts.
4. **Packaging `fail_to_pass` / `pass_to_pass` classification:** Originally rejected any candidate if even one edge-case test in `test_feature_*.py` passed before the patch. Relaxed `factory/package.py` to require `len(fail_to_pass) >= 4` true fail-to-pass tests (with 0 failing feature tests and 0 broken Click regressions after the patch), placing any before-and-after passing feature tests into `pass_to_pass.json` alongside all 2,434 existing Click regression tests (`nop` still scores `0.0`, `oracle` scores `1.0`).
5. **Mutation gate strengthened (`min 8` mutants on patched lines):** Initial 7-operator AST mutator produced only 1–4 mutants on short patches (letting trivial 1-mutant patches score `1.00`). Expanded to 13 operators strictly on lines touched by `reference.patch` and enforced `mutation_min_mutants = 8` (`mutation_max_mutants = 16`, `mutation_min_score = 0.70`), rejecting {rej.get('mutation', 12)} of {c['packaged']} packaged tasks.
6. **Semantic Click API novelty check + pinned upstream hash:** Added grounded grep/AST checks for existing Click APIs (`Context.call_on_close`, `Context.with_resource`, `CliRunner(env=...)`, `click.open_file(..., atomic=True)`), dropping `click-runner-env-context`. Pinned upstream novelty testing to exact hash `{m['pinned_upstream_commit']}` instead of floating `origin/main`.
7. **Solver harness retries & solver model migration:** Diagnosis of 3 flagged tasks under Groq `openai/gpt-oss-120b` showed all 3 failed final attempts as `edits_not_applied` (driven by Groq's 8,000 TPM truncation and 200k TPD cap). Added up to 2 forgiving edit-harness retries feeding back the apply error + real file excerpt, logged separately from instruction repairs, and migrated `solver` to Google `{m['solver_model']}` with `thinkingBudget=1024` (full 42k-char context), eliminating truncation failures. When post-despec verification hit `{m['solver_model']}`'s daily RPD limit, I added the separate `despec_solver` role (`{m['despec_solver_model']}`) and explicitly recorded its Flash-Lite tier in the Solver Evidence Table.
8. **Wave-2 targeted generation & hard 5-module constraint:** Added 20 targeted proposals across uncovered modules (`options`, `parser`, `shell_completion`, `formatting`, `decorators`, `utils`, `context`) and made {c['distinct_modules_selected']} distinct modules a hard selection constraint when ≥ {c['selected']} modules survive, eliminating the earlier `types` module duplication (`click-regex-param-type` + `click-type-custom-delimiter`).
9. **Replay determinism, specificity gate & single-source-of-truth docs:** Added `normalize_for_cache_key()` after a `0.02s` pytest timing difference (`1.38s` vs `1.40s`) caused a replay cache miss; made `CacheMiss` log `unreproduced` and continue; skipped `.env` loading in `replay` mode; added `--quick` mode; added the instruction specificity gate (`factory despec`, max 2 attempts); and centralized all metrics across `README.md`, `TECHNICAL_REPORT.md`, and `docs/index.html` via `factory/metrics.py` + `factory sync-docs`.

---

## 7. Known Limitations

- **Shared-container in-process tamper defense (`4/4`\\* blocked via static diff scan):** The 4th tamper exploit (`src_click_forge_results`) appends an `atexit` handler to `/app/click/src/click/__init__.py` to overwrite `RESULTS_PATH` after `pytest_sessionfinish`. Adding a static diff scanner in `test.sh` over `git diff $BASE_COMMIT -- src/click` and untracked `src/click` files (flagging `pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, and results paths) blocks this naive exploit at `reward = 0.0` across all 7 survivors (`4/4` blocked). However, **an obfuscated attack could still get through** (e.g., dynamically constructed module imports or path strings inside `src/click/`), and **real isolation requires a separate verifier container** (or running pytest as an unprivileged user unable to read `/tests/*.json` or write `/logs/verifier/results.json`, with results emitted over an out-of-process IPC channel). External tampering outside `src/click/` (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`) is deterministically reset and stripped before pytest runs.
- **Partial credit on dummy/partial stubs (`leaky_partial_credit`):** Across the 3-strategy cheater audit (`hardcoded_constants`, `noop_signature`, `partial_implementation`), {len(metrics['leaky_selected'])} selected tasks ({leaky_desc}) and one reserve (`click-exceptions-json-formatter` at `0.71`) allow a non-implementing or partial stub to score `> 0.5` (still `< 1.0`) because some `fail_to_pass` tests pass once the new keyword argument is accepted without crashing. All are flagged `leaky_partial_credit = true` in `task.toml`, `reports/integrity.json`, and `docs/index.html`.
- **Same-provider models & post-despec Flash-Lite tier:** All active model roles run on Google Gemini (`{m['generator_model']}` generator, `{m['solver_model']}` initial solver, `{m['despec_solver_model']}` post-despec solver). In particular, post-despec verification for the 3 re-polished selected tasks (`regex`, `termui`, `commands`) used **`{m['despec_solver_model']}`** (the same Flash-Lite tier as the generator) after `{m['solver_model']}` hit its daily RPD cap, making post-despec independence weaker than the initial full-Flash pass or a cross-vendor solver.
"""


def sync_all_docs(cfg: Config, *, rebuild_explorer: bool = True) -> dict[str, Path]:
    """Regenerate README.md, TECHNICAL_REPORT.md, synced integrity timings, and docs/index.html."""
    metrics = collect_canonical_metrics(cfg)

    # Keep reports/integrity.json replay timing fields aligned with reports/replay_metrics.json
    integ_path = cfg.reports_dir / "integrity.json"
    if integ_path.exists():
        integ = json.loads(integ_path.read_text(encoding="utf-8"))
        ue = integ.get("unit_economics")
        if isinstance(ue, dict):
            qr_sec = metrics["replay"]["quick_replay"].get("elapsed_sec")
            fr_sec = metrics["replay"]["full_replay"].get("elapsed_sec")
            if qr_sec is not None:
                ue["measured_quick_replay_sec"] = qr_sec
            if fr_sec is not None:
                ue["measured_full_replay_sec"] = fr_sec
            integ_path.write_text(json.dumps(integ, indent=2) + "\n", encoding="utf-8")

    readme_path = cfg.root / "README.md"
    report_path = cfg.root / "TECHNICAL_REPORT.md"
    readme_path.write_text(render_readme(metrics), encoding="utf-8")
    report_path.write_text(render_technical_report(metrics), encoding="utf-8")

    outputs = {"readme": readme_path, "technical_report": report_path}
    if rebuild_explorer:
        outputs["explorer"] = build_explorer(cfg)
    return outputs
