# Kiln

*Solo builder. Making coding benchmarks you can trust: every task is generated, deliberately broken, and proven before it ships.*

> ### Reviewing lots of repos today? Your eyes probably hurt from scrolling markdown.
>
> I put the entire submission — all **5 clean (no-flag) verified Click tasks**, **56 logged rejections**, line-by-line **AST mutants**, **13-model / 8-vendor cross-model benchmark**, **Trust Cards**, **SWE-bench manifest export**, offline replay commands, and the **full technical report** — into one interactive page so you don't have to dig through folders first:
>
> **[→ Open the Live Interactive Explorer](https://darshilmodi15.github.io/kiln-task-factory/)** &nbsp;·&nbsp; **[Live Lab →](https://darshilmodi15.github.io/kiln-task-factory/lab/)** &nbsp;·&nbsp; **[▶ Watch the 3:40 Demo Video](https://youtu.be/N1PNW9S9vJg)**
>
> *(This explorer makes no network requests; the Live Lab downloads the Python runtime on demand.)*

[![Kiln Interactive Results Explorer](assets/explorer-preview.png)](https://darshilmodi15.github.io/kiln-task-factory/)

*Still want to read the README? No problem — go ahead.*

---

## Overview (Innodata AI Hackathon — Track 1: Coding Task Factory)

An automated, **validation-first** task factory pipeline that reads `pallets/click` at a verified release tag (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), generates realistic feature-development tasks in the **Harbor 0.25.x** package layout, puts every candidate through a 6-gate quality gauntlet plus 3-layer adversarial integrity audits, logs every rejection, repair, and de-specification diff, and selects **5 clean (no-flag) tasks across 5 distinct Click modules and 5 distinct behavior types** — with **`5/5` full-Flash solver PASS**, **`0/5` `leaky_partial_credit`**, and **`62/74` (84%) patched-line AST mutants killed**.

> **Since Dec 6 Submission:** The Dec 6 portal submission and walkthrough video showed the earlier 50-candidate snapshot (`4/5` solver pass, `3/5` leaky partial-credit flags, 1 vendor). Following Dec 17 mentor feedback, the automated pipeline ran Wave 3 (`66` total candidates → `56` rejected → `5/5` clean no-flag tasks, `0/5` leaky stubs), upgraded post-despec to full-Flash `gemini-3-flash-preview`, added the `13`-model / `8`-vendor benchmark, isolated `81.5%` repo-agnostic core behind `RepoAdapter`, added the 1,000-task cost estimate, and shipped the `25/25` Pyodide Live Lab (all with `0` hand-edits to generated tasks).

No generated task was hand-edited. Every LLM response is cached under `cache/llm/` using a normalized SHA-256 prompt hash, so judges can reproduce the 5 selected tasks (`--quick`) or the full funnel **offline with zero API keys** inside Docker.

---

## Quickstart: Offline No-Key Replay in Docker (Recommended for Judges)

**Host prerequisite:** This Docker setup mounts `/var/run/docker.sock` so Harbor and the test/mutation/novelty gates can run task containers side-by-side. **A running Docker daemon is required on the host machine.**

Clone `pallets/click` at the pinned release tag if `./click` is not already present:

```bash
git clone https://github.com/pallets/click.git click
git -C click checkout 8.5.1
git -C click describe --tags --exact-match cf19179e8e2fd54c601378cec9e0d21bb12b6fb1  # -> 8.5.1
```

Build the pinned factory image (`docker:27.5.1-cli`, `python:3.12.16-slim`, `harbor==0.25.0`, `pytest==8.4.1`, pinned apt packages):

```bash
docker build -t click-task-factory:latest .
```

### Option A: Quick Replay — Final 5 Selected Tasks (~5m 30s measured)

Revalidates the 5 clean (no-flag) selected tasks (official Harbor `nop` 0.0, `oracle` 1.0, 3× flake, ≥8-mutant AST mutation, pinned-upstream + semantic API novelty, static name audit, instruction lint, specificity check, and full-Flash solver check) into an empty folder with **zero API keys**:

```bash
rm -rf replay_quick && mkdir -p replay_quick
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" \
  -e FACTORY_LLM_MODE=replay \
  click-task-factory:latest \
  factory --out-dir "$PWD/replay_quick" --seed 42 run --quick
```

### Option B: Full Replay — Complete Pipeline from an Empty Folder (~32m 44s measured)

Reproduces candidate generation, Docker `f2p`/`p2p` measurement, all 6 quality gates, automated instruction repair/polish/de-specification, logged rejections, and deterministic selection into an empty folder with **zero API keys**:

```bash
rm -rf replay_full && mkdir -p replay_full
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" \
  -e FACTORY_LLM_MODE=replay \
  click-task-factory:latest \
  factory --out-dir "$PWD/replay_full" --seed 42 run --no-fetch
```

### Measured Clean-Room Replay Runtimes (macOS Apple Silicon, Docker Engine 29.9.3)

| Mode | Command | Measured Wall Time | LLM Cache Hits / API Calls | Verification Result |
|---|---|---:|---:|---|
| **Quick Replay** | `factory --out-dir ... --seed 42 run --quick` | **329.5s (~5 min 30s)** | `6` hits / `0` API calls | Identical 5 clean (no-flag) selected tasks, `5/5` full-Flash solver pass (`[1.0, 1.0, 1.0, 1.0, 1.0]`), zero regressions |
| **Full Replay** | `factory --out-dir ... --seed 42 run --no-fetch` | **1,964.2s (~32 min 44s)** | `173` hits / `0` API calls | Identical deterministic counts, zero API calls, identical similarity matrices |

### Verbatim Terminal Proof (Docker 29.9.3 · Harbor 0.25.0 · Zero API Keys)

| Official Harbor `nop` (`0.0`) & `oracle` (`1.0`) Live Check | Automated Test Suite (`43/43`) & Clean-Clone Zero-Key Replay |
|---|---|
| ![Verbatim Harbor nop 0.0 and oracle 1.0 terminal output](assets/proof-terminal-harbor.png) | ![Verbatim pytest and clean-clone replay terminal output](assets/proof-terminal-tests-replay.png) |

---

## Verified 66-Candidate Funnel & Final 5 Clean (No-Flag) Tasks

- **Funnel:** `66` proposed across 3 waves (Wave 1: 30 broad; Wave 2: 20 module-focused; Wave 3: 16 anti-noop cross-model via Qwen3-Coder 480B & Claude Sonnet 4.6) → `54` synthesized (`-12`) → `24` packaged (`f2p`/`p2p` measured in Docker, `-30`) → `24` passed official Harbor `nop=0.0`, `oracle=1.0`, and 3× flake → `11` passed AST mutation (`≥ 8` mutants on patched lines & `≥ 0.70` score; **`13` rejected**) → `10` passed pinned-upstream (`08b803cf32ceb2ae6a772c62d5da42757a897d44`) + semantic Click API novelty (`-1`) → **`5` clean (no-flag) tasks selected across 5 distinct modules and 5 distinct behavior types** (+ 5 reserves), with **`5/5` full-Flash solver PASS** and **`0/5` `leaky_partial_credit`**.
- **Selected 5 Clean (No-Flag) Tasks:**

| # | Task | Module | Behavior Type | `f2p` / `p2p` (Click Reg.) | Mutants Killed | Active Solver (Stage & Model) | Leak / Tamper\* / Cheater max (3 strategies) | Difficulty `pass@3` (`flash-lite`, t=0.4) |
|---:|---|---|---|---:|---:|---|---|---|
| 1 | `click-formatter-help-text-styler` | `formatting` | `help-layout-control` | `8` / `2434` (`2434`) | **14/16 (0.88)** | **PASS (1.0, 1/1)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.12`)** | `hard (0/3)` |
| 2 | `click-type-custom-delimiter` | `types` | `new-param-type` | `6` / `2434` (`2434`) | **13/14 (0.93)** | **PASS (1.0, 2/2)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.17`)** | `easy (3/3)` |
| 3 | `click-exceptions-structured-error-output` | `exceptions` | `error-formatting` | `7` / `2435` (`2434` + 1) | **13/16 (0.81)** | **PASS (1.0, 1/1)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.29`)** | `mid-band (2/3)` |
| 4 | `click-shell-completion-max-items` | `shell_completion` | `completion-filter` | `5` / `2434` (`2434`) | **13/16 (0.81)** | **PASS (1.0, 2/2)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.40`)** | `easy (3/3)` |
| 5 | `click-utils-truncated-echo` | `utils` | `output-truncation-helper` | `9` / `2434` (`2434`) | **9/12 (0.75)** | **PASS (1.0, 1/1)** `gemini-3-flash-preview` (clean spec) | **PASS / 4/4\* / PASS (`0.44`)** | `mid-band (2/3)` |

### Cross-Vendor & Open-Weights Model Benchmark (13 Models · 8 Independent Vendors, 1 Attempt Each, 0-Key Cached Replay)

Every one of the 5 clean tasks was evaluated cold (seeing ONLY `instruction.md` + unmodified Click source, verified against all 2,434 Click regressions in Docker) across **13 closed-weight and open-weights models spanning 8 independent vendors** (Anthropic direct for `utils` synthesis + LLMsRelay gateway for the 6-model Anthropic sweep, Google Gemini direct, and open-weight models + Nova Pro via AWS Bedrock; model names as reported by providers):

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

> **What this matrix shows (1 task, 1 attempt per model — strong hint, not a universal law):** Every task is solved at `1.0` by at least four vendors that did not write it (**DeepSeek V3.2** and **Kimi K2.5** generated zero tasks in this repo and both scored `5/5`, alongside **Claude Opus 5.5**, **Claude Sonnet 5.5**, and **Gemini 3 Flash**). On `formatter`, three Anthropic models (`Opus 4.6`, `Sonnet 4.6`, `Fable 5.1`) hit the exact same `splitlines(keepends=True)` bug while four vendors that did not write the task (`Google`, `DeepSeek`, `Moonshot`, `Mistral`) and Anthropic's `5.5` generation solved it at `1.0` — a strong hint that verifying with one vendor alone risks discarding good tasks. *(Self-generation overlap disclosed: Sonnet 4.6 generated `utils`, Qwen3-Coder 480B generated `formatter` & `exceptions`, Gemini Flash-Lite generated `types` & `shell`.)*

### Solver Evidence per Selected Task (Full-Flash Verification)

| Task | Module | Active Stage | Active Solver Model | Tier vs. Generator | Active Reward (`gemini-3-flash-preview`) | Active Outcome |
|---|---|---|---|---|---|---|
| `click-formatter-help-text-styler` | `formatting` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0` | **PASS** (`1.0`) |
| `click-type-custom-delimiter` | `types` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0 / 1.0` | **PASS** (`1.0 / 1.0`) |
| `click-exceptions-structured-error-output` | `exceptions` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0` | **PASS** (`1.0`) |
| `click-shell-completion-max-items` | `shell_completion` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0 / 1.0` | **PASS** (`1.0 / 1.0`) |
| `click-utils-truncated-echo` | `utils` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0` | **PASS** (`1.0`) |

- **Pairwise Similarity Across the Selected 5:**
  - Patch similarity: max **0.145**, mean **0.099**
  - Instruction similarity: max **0.487**, mean **0.323**
- **Difficulty Calibration (`pass@3` on `gemini-3.5-flash-lite`, `temp=0.4`):**
  - **2 `easy (3/3)`** (`click-type-custom-delimiter`, `click-shell-completion-max-items`), **2 `mid-band (2/3)`** (`click-exceptions-structured-error-output`, `click-utils-truncated-echo`), and **1 `hard (0/3)`** (`click-formatter-help-text-styler`).
  - Notably, `click-formatter-help-text-styler` scores **`0/3` (`hard`)** on budget Flash-Lite and trips all three Anthropic 4.6 / 5.1 models (`splitlines(keepends=True)`), yet hits **`1.0`** on Claude Opus 5.5, Claude Sonnet 5.5, Gemini 3 Flash, DeepSeek V3.2, Qwen3-Coder 480B, Devstral-2 123B, and Kimi K2.5 — no failure was traced to an unstated rule.
- **Anti-Cheat Integrity & Embedded Trust Cards (`reports/integrity.json`):**
  - **5/5 Leak Audit PASS:** Single-commit shallow `Dockerfile` (`git rev-list --all --count == 1`), zero remote/tag refs, zero reflogs, `/solution` and `/tests` absent during agent phase.
  - **\*Tamper Audit (4 shared-mode + 5 separate-container exploits):** Under Harbor's default shared-container verifier mode, `test.sh`'s git reset/clean + static diff scan stops **4 simple attacks** (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`, `src_click_forge_results`) at `0.0`. Our separate scoring container (`factory verify-isolated`, `reports/isolated_verification.json`) blocks **all 5 attacks** (`25/25` across all 5 tasks in `86.71s`), including `obfuscated_src_click_atexit_forge`, with zero static scanning. Remaining class: code that edits `pytest` in memory (fix: run the library under test in a separate process).
  - **5/5 Black-Box 3-Strategy Cheater Audit PASS:** **0/5 `leaky_partial_credit` flags** — every selected task caps all 3 red-team stub strategies at **`≤ 0.44`** (`0.12`, `0.17`, `0.29`, `0.40`, `0.44`, strictly below the `0.50` threshold and `< 1.0`).
  - **5/5 Instruction Leak & Specificity Audit PASS:** `0` test function names, `0` test file paths, `0` `assert` lines, `0` lint violations, `0` leaked local variables.
- **SWE-bench-Style Manifest Export (`reports/manifest.jsonl`, `factory manifest`):**
  - Exports all 5 selected tasks in standard SWE-bench JSONL schema plus Kiln `trust_card`, `harbor_task_path`, and `license`, inspectable in-browser or downloadable as `.jsonl`, `.json`, or `.txt` from [docs/index.html](docs/index.html). Strip `patch`, `test_patch`, `FAIL_TO_PASS`, and `PASS_TO_PASS` before evaluating an agent.
- **Reserve Tasks (5):**
  - `click-commands-group-fallback-handler` (`commands`, **10/12 = 0.83** mutants, solver `0.67`, cheater max `0.67` `leaky_partial_credit`)
  - `click-decorators-group-callback-order` (`decorators`, **14/16 = 0.88** mutants, solver `1.00`, cheater max `0.60` `leaky_partial_credit`)
  - `click-exceptions-json-formatter` (`exceptions`, **15/16 = 0.94** mutants, solver `0.14`, cheater max `0.71` `leaky_partial_credit`)
  - `click-regex-param-type` (`types`, **16/16 = 1.00** mutants, solver `0.83`, cheater max `0.33`)
  - `click-termui-input-validator-retry` (`termui`, **14/16 = 0.88** mutants, solver `1.00`, cheater max `0.60` `leaky_partial_credit`)

---

## Enterprise Production Economics & Multi-Repo Portability

### 1,000-Task Enterprise Production Cost Estimate (List-Price Model on Measured Token Telemetry)

Using exact API token usage recorded across Kiln's active runs (`414,605` measured tokens/selected task across active runs, `7.6%` clean yield / `15.2%` hard-gate survivor yield) plus public API list rates and 4-vCPU spot Docker validation (`~$60 / 1k tasks` at `$0.12/hr`):

| Production Strategy (1,000 Verified Tasks @ Measured Token Telemetry) | LLM / Task | LLM / 1,000 | Cloud Docker / 1,000 | Total / 1,000 | Total / Task |
|---|---:|---:|---:|---:|---:|
| Budget Generator Only (Gemini Flash-Lite) | `$0.066` | `$65.48` | `$60` | **`$125.48`** | **`$0.125`** |
| Open-Weights Self-Hosted / Bedrock (DeepSeek V3.2 / Qwen3-Coder) | `$0.259` | `$258.63` | `$60` | **`$318.63`** | **`$0.319`** |
| Frontier All-In (Claude Sonnet / GPT Frontier for all 50 proposals) | `$2.205` | `$2204.63` | `$60` | **`$2264.63`** | **`$2.265`** |
| **Kiln Hybrid (Recommended: Cheap Generator + Frontier Verifier on Survivors Only)** | `$0.212` | `$212.48` | `$60` | **`$272.48`** | **`$0.272`** |

*Assumptions: Public API list prices applied to Kiln's measured token telemetry (`414,605` tokens/selected task across active runs), `7.6%` clean-task yield (`15.2%` hard-gate survivor yield), and `$60 / 1,000` tasks for 4-vCPU spot Docker compute (~5.5 min/task @ `$0.12/hr`). Estimates only; manual authoring cost is not measured here.*

### Pluggable Multi-Repo `RepoAdapter` Layer (`factory/adapters/`)

Measured by non-blank, non-comment code lines, **`81.5%` of Kiln's pipeline code (`6,050 / 7,423` LOC)** is strictly repo-agnostic core (Harbor orchestration, flake verification, shallow-clone leak audits, tamper/cheater audits, deterministic diversity selection, SHA-256 offline replay, and SWE-bench export). Onboarding a new open-source or private codebase implements the 6-hook `RepoAdapter` contract in [`factory/adapters/base.py`](factory/adapters/base.py):

| Repository | Adapter Module | Test Runner | Patched-Line Mutation Engine | Status |
|---|---|---|---|---|
| `pallets/click` (Python) | `factory/adapters/click_python.py` | `pytest` | Native 13-operator Python AST | **Live end-to-end (5 clean Harbor tasks)** |
| `colinhacks/zod` (TypeScript) | `factory/adapters/zod_typescript.py` | `vitest` (`pnpm`) | `stryker-js` (line-scoped) | **Designed & unit-tested (not run end-to-end)** |
| `open-source-parsers/jsoncpp` (C++) | `factory/adapters/jsoncpp_cpp.py` | `ctest` (`cmake`) | `mull-llvm` (IR bitcode) | **Designed & unit-tested (not run end-to-end)** |

*(Per Track 1 rules requiring a single starter repository for generated tasks, all 5 submitted Harbor task packages target `pallets/click 8.5.1`.)*

---

## Local Setup & Interactive Explorer / Live Lab

```bash
# Run all 43 offline unit tests (42 inside Docker + 1 Node.js Ask Kiln test on host)
uv run --no-project --with pytest python -m pytest -q tests_factory

# Inspect any task directly with official Harbor commands (~11s each)
harbor run -p tasks/click-formatter-help-text-styler -a nop    -k 1 -o jobs/check-nop    --no-delete -y
harbor run -p tasks/click-formatter-help-text-styler -a oracle -k 1 -o jobs/check-oracle --no-delete -y
```

- **Static Explorer (`docs/index.html`):** Self-contained offline HTML dashboard covering **8 tabs** (**Overview**, **Tasks**, **Rejections**, **Quality & Proofs**, **Criteria**, **Reproduce**, **Report**, **FAQ**) + offline Ask Kiln assistant. Makes zero network requests.
- **In-Browser Live Lab (`docs/lab/index.html`, built by `factory lab`):** Runs real `pytest` in WebAssembly via pinned Pyodide `0.27.7` (downloaded on demand) with **`25/25` exact parity** across all 5 clean (no-flag) tasks (`nop`, `oracle`, `mutant_1`, `mutant_2`, `cheater`).
- **Localhost Live Runner (`factory serve`):** Strictly bound to `127.0.0.1` with `Host`-header validation, `shell=False`, and fixed command allowlist.

---

## Known Limitations

- **Shared-container Harbor mode & remaining in-memory tamper boundary:** My tasks use Harbor 0.25.0's default shared-container verifier mode (`environment_mode` defaults to `shared`; Harbor also supports `environment_mode = "separate"`), where `test.sh`'s static diff scan blocks 4 simple attacks (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`, `src_click_forge_results`). I also built a separate scoring container (`factory verify-isolated`, `reports/isolated_verification.json`) that exports only `git diff -- src/click/` and scores on the host, stopping all 5 attacks (`25/25` in `86.71s`), including `obfuscated_src_click_atexit_forge`, with zero static scanning. One class remains: code inside `src/click/` that edits `pytest` in memory — the fix is running the library under test in a separate process.
- **Single-repo end-to-end execution:** All 5 generated Harbor packages target `pallets/click 8.5.1` per Track 1 rules; `ZodTypeScriptAdapter` and `JsonCppAdapter` are designed and unit-tested, not yet run end-to-end.
- **No human expert review yet:** Tasks are verified by automated Harbor, mutation, anti-cheat, and 8-vendor cross-model checks; in production I propose 10–15% human domain-expert sampling.

---

## Repository Layout

```text
.
├── Dockerfile                  # Pinned container (docker:27.5.1-cli, python:3.12.16-slim, harbor==0.25.0)
├── LICENSE                     # MIT license for factory code (pallets/click is BSD-3-Clause)
├── config.toml                 # Repo & pinned upstream commit, model roles, seed, gate thresholds (NO secrets)
├── pyproject.toml              # Package metadata & `factory` CLI entrypoint
├── factory/                    # Pipeline source + adapters/ (click_python, zod_typescript, jsoncpp_cpp)
│                               # + benchmark.py (8-vendor eval & 1k-task cost model) + lab.py (Pyodide Live Lab)
├── docs/                       # GitHub Pages Explorer (docs/index.html) & Pyodide Live Lab (docs/lab/index.html)
├── tasks/                      # Generated Harbor 0.25.x task packages
├── candidates/                 # Raw generator proposals, instructions, patches & tests
├── cache/llm/                  # Content-addressed normalized LLM response cache for 0-key offline replay
├── reports/                    # selection.json, rejections.json, model_benchmark.json, integrity.json,
│                               # repairs.json, polish.json, specificity.json, replay_metrics.json, manifest.jsonl, gates/
├── tests_factory/              # 43 automated unit tests (42 Docker + 1 Node.js host)
├── TECHNICAL_REPORT.md         # Full architecture, model/tool declarations, development iterations & analysis
└── README.md                   # This file (generated from reports/*.json via `factory sync-docs`)
```
