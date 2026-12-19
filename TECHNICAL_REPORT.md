# Kiln: Click Task Factory — Technical Report

**Track:** Innodata AI Hackathon — Track 1 (Coding Task Factory)  
**Target Repository:** `pallets/click` (BSD-3-Clause)  
**Pinned Base Release:** `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, verified programmatically via `git describe --tags --exact-match`)  
**Pinned Upstream Novelty Commit:** `08b803cf32ceb2ae6a772c62d5da42757a897d44` (ahead of `8.5.1`; pinned in `config.toml` so judge clones never drift)  
**Harbor Version:** `0.25.0`  
**Manual Edits to Generated Tasks:** **0** — every task, patch, test suite, and instruction repair was produced automatically by the pipeline.

---

## 1. Architecture & Core Design Decisions

1. **Validation-first over-generation funnel.** Instead of trusting an LLM to produce 5 tasks directly, Kiln generated **66 candidates across 3 waves** (`30` Wave 1 broad across 13 AST areas + `20` Wave 2 targeted at uncovered modules + `16` Wave 3 anti-noop cross-model candidates via Qwen3-Coder 480B and Claude Sonnet 4.6) and filtered every candidate through 6 automated quality gates plus 3-layer adversarial integrity hardening. All 56 rejections are logged with exact gate and reason in `reports/rejections.json`.
2. **Empirically measured `fail_to_pass.json` and `pass_to_pass.json`.** Neither file is authored by the LLM or by hand. `factory/package.py` runs Click's complete pytest suite (`2,434` existing tests + the candidate's new feature tests) inside a network-isolated Docker container (`--network none`) before and after applying `solution/reference.patch`.
3. **Zero-secret deterministic offline replay.** Every LLM response is cached under `cache/llm/` by SHA-256 hash of `(provider, model, sampling settings, system, normalized_prompt)`. `normalize_for_cache_key()` strips volatile pytest runtimes (`in X.XXs`), `/tmp/pytest-of-*` paths, and `0x...` addresses. In `FACTORY_LLM_MODE=replay`, `.env` loading is skipped and network calls are forbidden.
4. **Pluggable Multi-Repo `RepoAdapter` architecture (`factory/adapters/`).** Separates Kiln's measured **`81.5%` (`6,050 / 7,423` LOC) repo-agnostic pipeline core** (Harbor, flake, leak/tamper/cheater audits, diversity selector, SHA-256 replay, SWE-bench manifest) from a 6-hook `RepoAdapter` (`ClickPythonAdapter` live end-to-end; `ZodTypeScriptAdapter` for `vitest`/Stryker and `JsonCppAdapter` for `ctest`/Mull designed and unit-tested, not yet run end-to-end).
5. **Pre-synthesis semantic novelty & anti-noop enforcement.** Cheap AST/regex duplicate checks run *before* synthesis on Wave 3+ proposals to avoid wasting LLM and Docker compute, while upstream commit test execution runs post-packaging once `fail_to_pass.json` exists.

---

## 2. Declaration of Models, Tools, and Reused Components

### Active Pipeline & Multi-Vendor Evaluation Models (`config.toml`)
| Role | Provider | Model | Purpose |
|---|---|---|---|
| `generator` | Google Gemini API | `gemini-3.5-flash-lite` | Wave 1 & 2 feature proposal, synthesis, automated repair/polish/de-spec, and `pass@3` difficulty probe |
| `wave3_generator` | AWS Bedrock Mantle | `qwen.qwen3-coder-480b-a35b-instruct` | Wave 3 anti-noop synthesis (`click-formatter-help-text-styler`, `click-exceptions-structured-error-output`) |
| `eval_claude_*` | Anthropic Messages API | `claude-haiku-4.5`, `sonnet-4.6`, `opus-4.6`, `fable-5-1`, `sonnet-5-5`, `opus-5-5` | Wave 3 synthesis (`click-utils-truncated-echo`) & 4-generation Anthropic scaling curve (20% → 80% → 100%) |
| `solver` / `despec_solver` | Google Gemini API | `gemini-3-flash-preview` | Full-Flash independent spec-sufficiency verification across **all 5/5 selected tasks** (`temperature=0.0`, `thinkingBudget=1024`) |
| `eval_deepseek` | AWS Bedrock Mantle | `deepseek.v3.2` | Cross-vendor open-weights evaluation benchmark |
| `eval_kimi` | AWS Bedrock Mantle | `moonshotai.kimi-k2.5` | Cross-vendor open-weights evaluation benchmark |
| `eval_qwen_coder` | AWS Bedrock Mantle | `qwen.qwen3-coder-480b-a35b-instruct` | Cross-vendor open-weights coding evaluation benchmark |
| `eval_devstral` | AWS Bedrock Mantle | `mistral.devstral-2-123b` | Cross-vendor open-weights SWE evaluation & cheater red-teaming |
| `eval_gpt_oss` | AWS Bedrock Mantle | `openai.gpt-oss-120b` | Cross-vendor open-weights evaluation benchmark |
| `eval_nova_pro` | AWS Bedrock Converse | `us.amazon.nova-pro-v1:0` | Cross-vendor closed-weight evaluation benchmark |

### Tools, Frameworks & Coding Assistants
- **Harbor `0.25.0`** (`harbor==0.25.0`) — official `nop` and `oracle` container evaluation.
- **Docker Engine `29.9.3`**, **`docker:27.5.1-cli`**, **`python:3.12.16-slim`**, **`pytest==8.4.1`**, **`less=668-1`**, **`Pyodide 0.27.7`** (in-browser Live Lab WASM runtime).
- **Coding Assistants Used During Development:** Claude Opus and Gemini (via Antigravity IDE) assisted with pipeline implementation, debugging, and documentation (zero hand-edits to generated tasks).

---

## 3. Quality Gauntlet & Selection Policy

1. **`nop_oracle` (`factory/harbor.py`):** Official Harbor `nop` (`0.0`) and `oracle` (`1.0`) with `--no-delete -y` and the official Innodata Track 1 grading formula (`grade.py`).
2. **`flake`:** 3× consecutive `nop` (`[0.0, 0.0, 0.0]`) and 3× `oracle` (`[1.0, 1.0, 1.0]`).
3. **`mutation` (`factory/mutation.py`):** Deterministic 13-operator AST mutation strictly on lines touched by `reference.patch` (skipping docstrings and annotations). Hard thresholds: **`total_mutants >= 8`** and **`mutation_score >= 0.70`**.
4. **`novelty` (`factory/novelty.py`):** Grounded semantic Click API overlap check + pinned upstream commit (`08b803cf32ceb2ae6a772c62d5da42757a897d44`) test execution.
5. **`name_audit`, `polish` & `despec` (`factory/audit.py`):** 100% of tested public identifiers documented verbatim; zero hedging/markers; behavioral specificity gate preserving callback parameter signatures while eliminating pseudo-code/local variables.
6. **`spec_check` & Adversarial Integrity (`factory/spec_check.py`, `factory/integrity.py`, `factory/isolated_verifier.py`):** Full-Flash solver (`gemini-3-flash-preview`), shallow 1-commit Leak Audit, 4-attack shared-mode Tamper Audit + 5-attack separate-container `verify-isolated` audit (`25/25` blocked, zero static scan), and 3-strategy Black-Box Cheater Audit (`hardcoded_constants`, `noop_signature`, `partial_implementation`).

**Deterministic Selection Policy (`factory/diversity.py`):**
- Hard constraint: **5 distinct Click modules** (`distinct_modules_hard_constraint_met: True`).
- Priority ranking: (1) integrity & **non-leaky cheater (`<= 0.50`)**, (2) full-Flash solver pass & reward, (3) killed mutants & mutation score, (4) distinct behavior types, (5) sorted `task_id` tie-breaker.

---

## 4. Measured Validation Results (66 Candidates → 5 Clean (No-Flag) Selected)

### 4.1 Funnel Breakdown
| Stage | Passed | Rejected at Stage | Evidence / Notes |
|---|---:|---:|---|
| Feature Proposals | 66 | 0 | 30 Wave 1 + 20 Wave 2 + 16 Wave 3 anti-noop cross-model |
| Synthesis (`edits` → `git diff`) | 54 | 12 | Edit target mismatches or rule violations |
| Packaging (`f2p`/`p2p` in Docker) | 24 | 30 | Failing feature tests, `< 4` `f2p` tests, or broken regressions |
| Harbor `nop=0.0`, `oracle=1.0` & 3× Flake | 24 | 0 | 100% deterministic across official Harbor trials |
| Mutation Gate (≥ 8 mutants, ≥ 0.70) | 11 | 13 | Rejected trivial patches (`< 8` mutants) and weak suites (e.g. `click-testing-stream-tee` `6/16 = 38%`) |
| Novelty, Name Audit, Lint & Specificity | 10 | 1 | Caught `click-runner-env-context` duplicate of `CliRunner(env=...)`; `0` upstream passes |
| Clean (No-Flag) Final Selection (5 distinct modules) | 5 (+5 reserve) | — | **`5/5` full-Flash PASS**, **`0/5` `leaky_partial_credit`**, **`62/74` (84%) mutants killed** |

### 4.2 Selected 5 Clean (No-Flag) Tasks & Regression Coverage
Every selected task includes **all 2,434 existing Click regression tests** in `tests/pass_to_pass.json`:

| Rank | Task | Module | Behavior Type | `f2p` / `p2p` (Click Reg.) | Mutants Killed | Active Solver (Stage & Model) | Leak / Tamper\* / Cheater max (3 strategies) | Difficulty `pass@3` (`flash-lite`, t=0.4) |
|---:|---|---|---|---:|---:|---|---|---|
| 1 | `click-formatter-help-text-styler` | `formatting` | `help-layout-control` | `8` / `2434` (`2434`) | **14/16 (0.88)** | **PASS (1.0, 1/1)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.12`)** | `hard (0/3)` |
| 2 | `click-type-custom-delimiter` | `types` | `new-param-type` | `6` / `2434` (`2434`) | **13/14 (0.93)** | **PASS (1.0, 2/2)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.17`)** | `easy (3/3)` |
| 3 | `click-exceptions-structured-error-output` | `exceptions` | `error-formatting` | `7` / `2435` (`2434` + 1) | **13/16 (0.81)** | **PASS (1.0, 1/1)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.29`)** | `mid-band (2/3)` |
| 4 | `click-shell-completion-max-items` | `shell_completion` | `completion-filter` | `5` / `2434` (`2434`) | **13/16 (0.81)** | **PASS (1.0, 2/2)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.40`)** | `easy (3/3)` |
| 5 | `click-utils-truncated-echo` | `utils` | `output-truncation-helper` | `9` / `2434` (`2434`) | **9/12 (0.75)** | **PASS (1.0, 1/1)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.44`)** | `mid-band (2/3)` |

### 4.3 Cross-Vendor & Open-Weights Benchmark (13 Models · 8 Independent Vendors)

| Model | Vendor | Type | `formatter` | `type` | `exceptions` | `shell` | `utils` | Pass Rate | Mean Reward |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `Claude Opus 5.5` | Anthropic | Closed-weight Flagship 5.5 | **1.00** | **1.00** | **1.00** | **1.00** | **1.00** | **5/5 (100%)** | `1.00` |
| `Claude Sonnet 5.5` | Anthropic | Closed-weight Frontier 5.5 | **1.00** | **1.00** | **1.00** | **1.00** | **1.00** | **5/5 (100%)** | `1.00` |
| `Claude Fable 5.1` | Anthropic | Closed-weight Next-Gen API | `0.75` | **1.00** | **1.00** | **1.00** | **1.00** | **4/5 (80%)** | `0.95` |
| `Claude Opus 4.6` | Anthropic | Closed-weight Flagship API | `0.62` | **1.00** | **1.00** | **1.00** | **1.00** | **4/5 (80%)** | `0.93` |
| `Claude Sonnet 4.6` | Anthropic | Closed-weight Frontier API | `0.75` | **1.00** | **1.00** | **1.00** | **1.00** | **4/5 (80%)** | `0.95` |
| `Claude Haiku 4.5` | Anthropic | Closed-weight Fast API | `0.50` | **1.00** | `0.00` | `0.00` | `0.00` | **1/5 (20%)** | `0.30` |
| `Gemini 3 Flash` | Google | Closed-weight API | **1.00** | **1.00** | **1.00** | **1.00** | **1.00** | **5/5 (100%)** | `1.00` |
| `DeepSeek V3.2` | DeepSeek (AWS Bedrock) | Open-weights (Bedrock) | **1.00** | **1.00** | **1.00** | **1.00** | **1.00** | **5/5 (100%)** | `1.00` |
| `Kimi K2.5` | Moonshot AI (AWS Bedrock) | Open-weights (Bedrock) | **1.00** | **1.00** | **1.00** | **1.00** | **1.00** | **5/5 (100%)** | `1.00` |
| `Qwen3-Coder 480B` | Alibaba (AWS Bedrock) | Open-weights (Bedrock) | **1.00** | **1.00** | **1.00** | **1.00** | `0.00` | **4/5 (80%)** | `0.80` |
| `Devstral-2 123B` | Mistral (AWS Bedrock) | Open-weights (Bedrock) | **1.00** | **1.00** | **1.00** | `0.00` | **1.00** | **4/5 (80%)** | `0.80` |
| `GPT-OSS 120B` | OpenAI (AWS Bedrock) | Open-weights (Bedrock) | `0.38` | **1.00** | **1.00** | **1.00** | `0.00` | **3/5 (60%)** | `0.68` |
| `Amazon Nova Pro` | Amazon (AWS Bedrock) | Closed-weight (Bedrock) | `0.00` | `0.00` | `0.86` | `0.00` | `0.00` | **0/5 (0%)** | `0.17` |

### 4.4 Solver Evidence per Selected Task

| Task | Module | Active Stage | Active Solver Model | Tier vs. Generator | Active Reward (`gemini-3-flash-preview`) | Active Outcome |
|---|---|---|---|---|---|---|
| `click-formatter-help-text-styler` | `formatting` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0` | **PASS** (`1.0`) |
| `click-type-custom-delimiter` | `types` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0 / 1.0` | **PASS** (`1.0 / 1.0`) |
| `click-exceptions-structured-error-output` | `exceptions` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0` | **PASS** (`1.0`) |
| `click-shell-completion-max-items` | `shell_completion` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0 / 1.0` | **PASS** (`1.0 / 1.0`) |
| `click-utils-truncated-echo` | `utils` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0` | **PASS** (`1.0`) |

- **Pairwise Similarity (Selected 5):** Patch similarity max **0.1455** (mean **0.0987**); Instruction similarity max **0.487** (mean **0.323**).
- **Difficulty Calibration (`pass@3`, `gemini-3.5-flash-lite`, `temp=0.4`):** **2 `easy (3/3)`** (`click-type-custom-delimiter`, `click-shell-completion-max-items`), **2 `mid-band (2/3)`** (`click-exceptions-structured-error-output`, `click-utils-truncated-echo`), **1 `hard (0/3)`** (`click-formatter-help-text-styler`).
- **Anti-Cheat Integrity:** **5/5 Leak Audit PASS**, **4/4 shared-mode + 5/5 separate-container (`verify-isolated`, `25/25` incl. obfuscated) Tamper Exploits Blocked at `0.0`**, **5/5 Cheater Audit PASS with `0/5` `leaky_partial_credit` (all `≤ 0.44`)**, **5/5 Instruction Leak & Specificity PASS**, **5/5 Harbor Re-Verification PASS**.
- **Enterprise 1,000-Task Cost Projections (`~219k` tokens/selected task):**

| Production Strategy (1,000 Verified Tasks @ Measured Token Telemetry) | LLM / Task | LLM / 1,000 | Cloud Docker / 1,000 | Total / 1,000 | Total / Task |
|---|---:|---:|---:|---:|---:|
| Budget Generator Only (Gemini Flash-Lite) | `$0.066` | `$65.48` | `$60` | **`$125.48`** | **`$0.125`** |
| Open-Weights Self-Hosted / Bedrock (DeepSeek V3.2 / Qwen3-Coder) | `$0.259` | `$258.63` | `$60` | **`$318.63`** | **`$0.319`** |
| Frontier All-In (Claude Sonnet / GPT Frontier for all 50 proposals) | `$2.205` | `$2204.63` | `$60` | **`$2264.63`** | **`$2.265`** |
| **Kiln Hybrid (Recommended: Cheap Generator + Frontier Verifier on Survivors Only)** | `$0.212` | `$212.48` | `$60` | **`$272.48`** | **`$0.272`** |

*Assumptions: Public API list prices applied to Kiln's measured token telemetry (`414,605` tokens/selected task across active runs), `7.6%` clean-task yield (`15.2%` hard-gate survivor yield), and `$60 / 1,000` tasks for 4-vCPU spot Docker compute (~5.5 min/task @ `$0.12/hr`). Estimates only; manual authoring cost is not measured here.*

---

## 5. Clean-Room Docker Replay & Live Verification

- **Quick Replay (`factory --out-dir .../replay_quick --seed 42 run --quick`):** **329.5s (~5 min 30s)**, `6` cache hits, `0` API calls, `5/5` full-Flash solver pass (`[1.0, 1.0, 1.0, 1.0, 1.0]`).
- **Full Replay (`factory --out-dir .../replay_full --seed 42 run --no-fetch`):** **1,964.2s (~32 min 44s)**, `173` cache hits, `0` API calls.
- **Offline Unit Tests:** **43 automated tests** in `tests_factory/` (`42 Docker + 1 Node.js host`, covering adapters, Bedrock/Anthropic clients, integrity/Trust Cards, grading math, cache normalization, Ask Kiln, cross-doc consistency, and localhost allowlist security).
- **Static Explorer (`docs/index.html`) & In-Browser Live Lab (`docs/lab/index.html`):** 8 Explorer tabs (Overview, Tasks, Rejections, Quality & Proofs, Criteria, Reproduce, Report, FAQ) with zero external requests + Pyodide `0.27.7` Live Lab verified at **25/25 exact parity** against Docker.

---

## 6. Development Iterations (10 Documented Engineering Iterations — Zero Hand-Edits)

1. **Docker base image (`less=668-1`):** Fixed 24 `test_echo_via_pager` failures → `2,434 passed, 0 failed`.
2. **Delimited plain-text block format:** Replaced JSON synthesis with `===INSTRUCTION===` / `<<<TARGET` / `===REPLACEMENT` / `===TESTS===` (plus trailing-marker sanitizer in `factory/blocks.py` after catching `>>>END_EDIT` leakage from DeepSeek V3.2).
3. **Click lazy-import rule:** Preserved `tests/test_imports.py::test_light_imports`.
4. **Empirical `f2p`/`p2p` split:** Required `≥4` true `fail_to_pass` tests and placed backwards-compat feature tests into `pass_to_pass.json`.
5. **13-operator patched-line AST mutation (`≥8` mutants, `≥70%` kill):** Eliminated trivial 1–4 mutant passes; rejected weak suites like `click-testing-stream-tee` (`6/16`).
6. **Dual novelty + pre-synthesis dedup:** Pinned upstream commit `08b803cf32ceb2ae6a772c62d5da42757a897d44` and moved cheap semantic Click API checks pre-synthesis.
7. **Harness retries vs. instruction repairs + full-Flash solver:** Separated edit-apply retries from spec repairs and upgraded all 5 selected tasks to full-Flash `gemini-3-flash-preview` (eliminating Flash-Lite post-despec fallback).
8. **Wave 2 & Wave 3 anti-noop cross-model generation:** Added `SYNTH_SYSTEM_STRICT` (anti-noop feature tests), non-leaky (`<= 0.50`) selection priority, and red-team disobedience guards in `factory/integrity.py` — lifting the final 5 from `4/5` solver + 3 leaky stubs to **clean (no-flag) `5/5` solver + `0/5` leaky stubs**.
9. **Multi-repo `RepoAdapter` layer + `8`-vendor cross-model benchmark:** Factored language-specific logic into `factory/adapters/` (`ClickPythonAdapter` live; `ZodTypeScriptAdapter` and `JsonCppAdapter` designed & unit-tested; `81.5%` measured repo-agnostic core) and evaluated all 5 clean tasks across 8 independent closed + open-weights vendors with 1,000-task list-price cost modeling.
10. **Single-source-of-truth docs & Pyodide Live Lab:** Locked every metric across `README.md`, `TECHNICAL_REPORT.md`, and `docs/index.html` via `factory/metrics.py` + `test_docs_consistency.py`, and shipped `docs/lab/index.html` (`25/25` parity).

---

## 7. Known Limitations

- **Shared-container Harbor mode & remaining in-memory tamper boundary:** My tasks use Harbor 0.25.0's default shared-container verifier mode (`environment_mode` defaults to `shared`; Harbor also supports `environment_mode = "separate"`), where `test.sh` blocks 4 simple attacks via git reset/clean + static diff scan. Our separate scoring container (`factory verify-isolated`, `reports/isolated_verification.json`) stops all 5 attacks (`25/25` in `86.71s`), including `obfuscated_src_click_atexit_forge`, with zero static scanning. Remaining class: code that edits `pytest` in memory — the fix is running the library under test in a separate process.
- **Single-repo live execution:** All 5 generated Harbor packages target `pallets/click 8.5.1` per Track 1 rules; `ZodTypeScriptAdapter` and `JsonCppAdapter` are designed and unit-tested, not yet run end-to-end.
- **Human expert review:** Automated Harbor, mutation, anti-cheat, and 8-vendor cross-model signals verify all 5 tasks; in production I propose 10–15% human domain-expert sampling.
