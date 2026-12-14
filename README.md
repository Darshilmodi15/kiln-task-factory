# Kiln

*Solo builder. Making coding benchmarks you can trust: every task is generated, deliberately broken, and proven before it ships.*

> ### Tired of scrolling giant READMEs to verify a benchmark?
>
> I put the entire project — all **5 verified Click tasks**, **43 logged rejections**, line-by-line **AST mutants**, **Trust Cards**, **SWE-bench manifest export**, an in-browser **Pyodide Live Lab**, offline replay commands, and the **full technical report** — into one interactive page so you don't have to dig through folders first:
>
> **[→ Open the Live Interactive Explorer](https://darshilmodi15.github.io/kiln-task-factory/)** &nbsp;·&nbsp; **[Live Lab →](https://darshilmodi15.github.io/kiln-task-factory/lab/)** &nbsp;·&nbsp; **[▶ Watch the 3:40 Demo Video](https://youtu.be/N1PNW9S9vJg)**
>
> *(This explorer makes no network requests; the Live Lab downloads the Python runtime on demand.)*

[![Kiln Interactive Results Explorer](assets/explorer-preview.png)](https://darshilmodi15.github.io/kiln-task-factory/)

*Still want to read the README? No problem — go ahead.*

---

## Overview — Validation-First Coding Task Factory

An automated, **validation-first** task factory pipeline that reads `pallets/click` at a verified release tag (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), generates realistic feature-development tasks in the **Harbor 0.25.x** package layout, puts every candidate through a 6-gate quality gauntlet, logs every rejection, repair, and de-specification diff, and selects **5 tasks across 5 distinct Click modules and 5 distinct behavior types**.

No generated task was hand-edited. Every LLM response is cached under `cache/llm/` using a normalized SHA-256 prompt hash, so anyone can reproduce either the 5 selected tasks (`--quick`) or the entire 50-candidate funnel **offline with zero API keys** inside Docker.

---

## Quickstart: Offline No-Key Replay in Docker (Zero-Key Verification)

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

### Option A: Quick Replay — Final 5 Selected Tasks (~5m 15s measured)

Revalidates only the 5 selected tasks (official Harbor `nop` 0.0, `oracle` 1.0, 3× flake, ≥8-mutant AST mutation, pinned-upstream + semantic API novelty, static name audit, instruction lint, specificity check, and solver check) into an empty folder with **zero API keys**:

```bash
rm -rf replay_quick && mkdir -p replay_quick
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" \
  -e FACTORY_LLM_MODE=replay \
  click-task-factory:latest \
  factory --out-dir "$PWD/replay_quick" --seed 42 run --quick
```

### Option B: Full Replay — All 50 Candidates from an Empty Folder (~32m 44s measured)

Reproduces the entire 50-candidate generation, Docker `f2p`/`p2p` measurement, all 6 quality gates across all 20 packaged tasks, automated instruction repair, polish, and de-specification, 43 logged rejections, and identical 5-task selection into an empty folder with **zero API keys**:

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
| **Quick Replay** | `factory --out-dir ... --seed 42 run --quick` | **314.9s (~5 min 15s)** | `7` hits / `0` API calls | Identical 5 selected tasks, `4/5` solver pass (`[1.0, 1.0, 1.0, 1.0, 0.6667]`), zero regressions |
| **Full Replay** | `factory --out-dir ... --seed 42 run --no-fetch` | **1,964.2s (~32 min 44s)** | `173` hits / `0` API calls | Identical counts (`50→20→7→5`), `4/5` active solver pass, 3 repairs + polish + de-spec, 43 rejections, identical similarity matrices |

On a cache miss in `replay` mode (e.g., if an architecture produces an unseen prompt), the pipeline logs the candidate as `unreproduced` and continues cleanly instead of crashing.

### Verbatim Terminal Proof (Docker 29.9.3 · Harbor 0.25.0 · Zero API Keys)

| Official Harbor `nop` (`0.0`) & `oracle` (`1.0`) Live Check | Automated Test Suite (`33/33`) & Clean-Clone Zero-Key Replay |
|---|---|
| ![Verbatim Harbor nop 0.0 and oracle 1.0 terminal output](assets/proof-terminal-harbor.png) | ![Verbatim pytest and clean-clone replay terminal output](assets/proof-terminal-tests-replay.png) |

---

## Verified 50-Candidate Funnel & Final 5 Tasks

- **Funnel:** `50` proposed (`30` Wave 1 across all 13 mapped areas + `20` Wave 2 targeted at uncovered modules) → `40` synthesized (`-10`) → `20` packaged (`f2p`/`p2p` measured in Docker, `-20`) → `20` passed official Harbor `nop=0.0`, `oracle=1.0`, and 3× flake → `8` passed AST mutation (`≥ 8` mutants on patched lines & `≥ 0.70` score; **`12` rejected**) → `7` passed pinned-upstream (`08b803cf32ceb2ae6a772c62d5da42757a897d44`) + semantic Click API novelty (`click-runner-env-context` rejected as duplicate of `CliRunner(env=...)`) → `7` passed static name audit + instruction lint/polish gate (`0` hedging phrases, `0` spec questions, `0` leftover markers) → **`5` selected across 5 distinct modules and 5 distinct behavior types** (+ 2 reserves), with **`4/5` passing the active solver after de-specification** (`click-commands-group-fallback-handler` transparently flagged at `0.67`).
- **Selected 5 Tasks:**

| # | Task | Module | Behavior Type | `f2p` / `p2p` (Click Reg.) | Mutants Killed | Active Solver (Stage & Model) | Leak / Tamper\* / Cheater max (3 strategies) | Difficulty `pass@3` (`flash-lite`, t=0.4) |
|---:|---|---|---|---:|---:|---|---|---|
| 1 | `click-regex-param-type` | `types` | `new-param-type` | `6` / `2434` (`2434`) | **16/16 (1.00)** | **PASS (1.0, 2/2)** `gemini-3.1-flash-lite` (despec `5→1` hits) | **PASS / 4/4\* / PASS (`0.33`)** | `easy (3/3)` |
| 2 | `click-decorators-group-callback-order` | `decorators` | `decorator-composition` | `5` / `2435` (`2434` + 1) | **14/16 (0.88)** | **PASS (1.0, 2/2)** `gemini-3-flash-preview` (2 rep: 0.8→1.0, unchanged) | **PASS / 4/4\* / PASS (`0.60`, `leaky_partial_credit`)** | `easy (3/3)` |
| 3 | `click-termui-input-validator-retry` | `termui` | `prompt-control` | `5` / `2434` (`2434`) | **14/16 (0.88)** | **PASS (1.0, 2/2)** `gemini-3.1-flash-lite` (1 rep: 0.6→1.0, despec `2→0` hits) | **PASS / 4/4\* / PASS (`0.60`, `leaky_partial_credit`)** | **`mid-band (2/3)`** (`3/3 → 2/3`) |
| 4 | `click-shell-completion-max-items` | `shell_completion` | `completion-filter` | `5` / `2434` (`2434`) | **13/16 (0.81)** | **PASS (1.0, 2/2)** `gemini-3-flash-preview` (unchanged) | **PASS / 4/4\* / PASS (`0.40`)** | `easy (3/3)` |
| 5 | `click-commands-group-fallback-handler` | `commands` | `command-dispatch-hook` | `6` / `2434` (`2434`) | **10/12 (0.83)** | **FLAGGED (`0.67`, 0/2)** `gemini-3.1-flash-lite` (despec `3→0` hits) | **PASS / 4/4\* / PASS (`0.67`, `leaky_partial_credit`)** | **`hard (0/3)`** (`2/3 → 0/3`) |

### Solver Evidence per Selected Task (Pre- vs. Post-Despec)

> **Plain solver-tier disclosure:** The 2 tasks whose instructions were already clean (`click-decorators-group-callback-order`, `click-shell-completion-max-items`) remain verified by **`gemini-3-flash-preview`** (full Flash tier, distinct from the Flash-Lite generator). The 3 tasks re-polished by the specificity gate (`click-regex-param-type`, `click-termui-input-validator-retry`, `click-commands-group-fallback-handler`) were verified post-despec using **`gemini-3.1-flash-lite`** after `gemini-3-flash-preview` hit its daily free-tier RPD cap. Because **`gemini-3.1-flash-lite` is the same Flash-Lite tier as the generator (`gemini-3.5-flash-lite`)**, post-despec independence is weaker than the initial full-Flash pass.

| Task | Module | Active Stage | Active Solver Model | Tier vs. Generator | Pre-Despec (`gemini-3-flash-preview`) | Post-Despec (`gemini-3.1-flash-lite`) | Active Outcome |
|---|---|---|---|---|---|---|---|
| `click-regex-param-type` | `types` | post-despec | `gemini-3.1-flash-lite` | Same Flash-Lite tier as generator | `1.0 / 1.0` | 1.0 / 1.0 | **PASS** (`1.0 / 1.0`) |
| `click-decorators-group-callback-order` | `decorators` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0 / 1.0` | *(not re-polished)* | **PASS** (`1.0 / 1.0`) |
| `click-termui-input-validator-retry` | `termui` | post-despec | `gemini-3.1-flash-lite` | Same Flash-Lite tier as generator | `1.0 / 1.0` | 1.0 / 1.0 | **PASS** (`1.0 / 1.0`) |
| `click-shell-completion-max-items` | `shell_completion` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0 / 1.0` | *(not re-polished)* | **PASS** (`1.0 / 1.0`) |
| `click-commands-group-fallback-handler` | `commands` | post-despec | `gemini-3.1-flash-lite` | Same Flash-Lite tier as generator | `1.0 / 1.0` | 0.67 / 0.67 | **FLAGGED** (`0.67 / 0.67`, `edits_applied_tests_failed`) |

- **Pairwise Similarity Across the Selected 5:**
  - Patch similarity: max **0.178**, mean **0.087**
  - Instruction similarity: max **0.542**, mean **0.379**
- **Difficulty Calibration (`pass@3` on `gemini-3.5-flash-lite`, `temp=0.4`):**
  - **3 `easy (3/3)`** (`click-regex-param-type`, `click-decorators-group-callback-order`, `click-shell-completion-max-items`), **1 `mid-band (2/3)`** (`click-termui-input-validator-retry`), and **1 `hard (0/3)`** (`click-commands-group-fallback-handler`).
- **Instruction Specificity Gate & Honest De-Specification (`factory despec`, `reports/specificity.json`):**
  - Calibrated from the observed 7-survivor distribution (clean behavioral specs: `0–1` internal implementation-line overlaps & `0` leaked local variables; over-specified pseudo-code specs: `≥2` overlaps or `≥1` leaked local variable). Flagged 4 tasks (`regex`, `termui`, `commands`, `exceptions`) and re-polished them into behavioral specs with **strictly at most 2 attempts per task** (forbidding internal steps and local variable names).
  - **Before → After Difficulty & Solver Impact:** `click-regex-param-type` dropped from `5` hits + `str_value` → `1` hit + `0` locals and still scored **`1.0`** (`2/2`, `easy (3/3)`); `click-termui-input-validator-retry` dropped `2 → 0` hits, scored **`1.0`** (`2/2`), and moved from **`3/3` → `2/3` (`mid-band (2/3)`)**; `click-commands-group-fallback-handler` dropped `3 → 0` hits and dropped to **`0.67`** solver (`edits_applied_tests_failed`) and **`0/3` (`hard (0/3)`)** (recorded plainly without tuning loops).
- **SWE-bench-Style Manifest Export (`reports/manifest.jsonl`, `factory manifest`):**
  - Exports all 5 selected tasks in standard SWE-bench JSONL schema (`instance_id`, `repo`, `base_commit`, `problem_statement`, `patch`, `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS`) plus Kiln extension fields (`trust_card`, `harbor_task_path`, `license`), inspectable in-browser or downloadable as `.jsonl`, `.json`, or `.txt` from [docs/index.html](docs/index.html).
  - **Evaluation Caution:** `reports/manifest.jsonl` is a **dataset deliverable** that includes the gold `patch` and `test_patch` fields. Anyone using it to evaluate an AI coding agent **must strip/hide `patch`, `test_patch`, `FAIL_TO_PASS`, and `PASS_TO_PASS`** from the agent's context.
- **Instruction Lint Gate, Automated Polish & Hack-Resistance (`factory polish`, `factory harden`, `reports/polish.json`, `reports/integrity.json`):**
  - **7/7 Instruction Lint & Automated Polish PASS:** A static lint gate rejects hedging/stream-of-consciousness phrases (`"Wait,"`, `"Let's"`, `"or maybe"`, `"or similar"`, questions inside requirements) and leftover `===INSTRUCTION`/`===END===` markers. Automated polishing rewrote affected specs without touching `reference.patch` or tests; all 7/7 survivors now have **0 lint violations** and **0 test/assert leaks**. Before de-specification, all 5 selected tasks passed 2/2 post-polish `gemini-3-flash-preview` runs at `1.0`; after de-specification, `4/5` pass at `1.0` and `click-commands-group-fallback-handler` scores `0.67`.
  - **5/5 Leak Audit PASS:** Single-commit shallow `Dockerfile` (`git rev-list --all --count == 1`), zero remote/tag refs, zero reflogs, `/solution` and `/tests` absent during agent phase.
  - **\*Tamper Audit (4 real `/app/click` exploits):** **4/4 exploits blocked at `0.0`** on all 7 survivors (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`, and `src_click_forge_results`). Naive in-process forging from `src/click` is blocked by `test.sh`'s static diff scan (`pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, results paths); **an obfuscated attack could still get through, and real isolation requires a separate verifier container** (see Known Limitations below).
  - **5/5 Black-Box 3-Strategy Cheater Audit PASS:** Runs 3 strategies per task (`hardcoded_constants`, `noop_signature`, `partial_implementation`, up to 2 apply retries each; persistent apply failure logged as `inconclusive`, never `PASS`) and records the **maximum** score: `0.33`, `0.40`, `0.60`, `0.60`, `0.67` (all `< 1.0`). Scores `> 0.5` are flagged **`leaky_partial_credit`** in `task.toml` and the explorer.
  - **5/5 Instruction Leak Audit PASS:** Statically verified zero test function names, zero test file paths, and zero `assert` lines in every `instruction.md` (with before/after diffs logged in `reports/repairs.json`, `reports/polish.json`, and `reports/specificity.json`).
  - **Trust Card embedded in every `task.toml` (`[metadata.trust_card]`)** and displayed on every task in [docs/index.html](docs/index.html) (alongside a **Run it yourself in two commands** box and a **Recorded Run** clean-clone `nop`/`oracle` log viewer).
  - **Unit Economics:** `144` active pipeline LLM calls (`28.8` calls / selected task; `10.0%` selected yield, `14.0%` hard-gate survivor yield; `~219k` estimated tokens / selected task from cached `chars / 4`).
- **Reserve Tasks (2):**
  - `click-exceptions-json-formatter` (`exceptions`, **15/16 = 0.94** mutants, post-despec solver `0.14 / 0.0` (`gemini-3.1-flash-lite`), cheater max `0.71` `leaky_partial_credit`)
  - `click-type-custom-delimiter` (`types`, **13/14 = 0.93** mutants, solver `1.0 / 1.0` (`gemini-3-flash-preview`), cheater max `0.17`)

---

## Local Setup & Live Mode (Optional)

```bash
# Install Harbor 0.25.0 and local virtualenv
uv tool install "harbor==0.25.0"
uv sync --python 3.12 && uv pip install pytest==8.4.1

# Run all 33 offline unit tests (32 run inside Docker + 1 Node.js Ask Kiln test on host)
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

It is generated automatically from `reports/` and `tasks/` via `factory explorer` / `factory sync-docs`, so every number stays locked to `reports/*.json`. It displays recorded evidence across **8 tabs** (**Overview**, **Tasks**, **Rejections**, **Quality & Proofs**, **Evidence**, **Reproduce**, **Report**, **FAQ**) and executes nothing in the browser.

### Layer 2: Localhost Live Runner (`factory serve`, Optional)

To run allowlisted Harbor `nop`/`oracle` checks or unit tests from a local web UI with live streamed output inside Docker (recommended for local verification):

```bash
docker run --rm \
  -p 127.0.0.1:8765:8765 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" \
  click-task-factory:latest \
  factory serve --port 8765
# Open http://127.0.0.1:8765/ or http://localhost:8765/
```

Security & UX guarantees:
- Binds strictly to `127.0.0.1` on the host; allows `0.0.0.0` **only** inside a Docker container (paired with `-p 127.0.0.1:8765:8765` on the host) and enforces a strict `Host`-header allowlist (`127.0.0.1:<port>`, `localhost:<port>`, `[::1]:<port>`).
- Executes with `shell=False` and allows **only** a fixed command allowlist (`nop`/`oracle` for the 5 selected tasks, `--quick` offline replay, and `pytest tests_factory`).
- Runs one job at a time with a clear busy message, Cancel button, per-job timeout, readable error if Docker is not running, and a recent-runs list persisted across page refreshes.

---

## Known Limitations

- **Shared-container in-process tamper defense (`4/4`\* blocked via static diff scan):** Naive in-process forging from inside `src/click/` (`src_click_forge_results`, which registers an `atexit` hook to overwrite `RESULTS_PATH`) is blocked (`reward = 0.0`) by `test.sh`'s static diff scan checking `src/click` changes for `pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, and results paths. However, **an obfuscated attack could still get through** (for example, dynamic imports or constructed path strings inside `src/click/`), and **real isolation requires a separate verifier container** (or out-of-process grading where `/tests` and `/logs/verifier` are inaccessible to the tested code). External tampering outside `src/click/` (`conftest.py`, `tests/`, `pytest.ini`, `sitecustomize.py`, `.pth`) is reset and stripped deterministically before pytest runs.
- **Partial credit on dummy/partial stubs (`leaky_partial_credit`):** Across the 3-strategy cheater audit (`hardcoded_constants`, `noop_signature`, `partial_implementation`), 3 selected tasks (`click-decorators-group-callback-order` at `0.60`, `click-termui-input-validator-retry` at `0.60`, `click-commands-group-fallback-handler` at `0.67`) and one reserve (`click-exceptions-json-formatter` at `0.71`) allow a non-implementing or partial stub to score `> 0.5` (still `< 1.0`) because backwards-compatibility-adjacent tests in `fail_to_pass` pass once the new parameter is accepted. All are transparently flagged `leaky_partial_credit = true` in `task.toml`, `reports/integrity.json`, and the explorer.
- **Same-provider models & post-despec Flash-Lite solver tier:** All LLM roles run on Google Gemini models (`gemini-3.5-flash-lite` generator, `gemini-3-flash-preview` initial solver, and `gemini-3.1-flash-lite` post-despec solver). Notably, post-despec verification for the 3 re-polished tasks (`regex`, `termui`, `commands`) used **`gemini-3.1-flash-lite`** — the same Flash-Lite tier as the generator — after `gemini-3-flash-preview` hit its daily free-tier RPD cap, making post-despec independence weaker than a full-tier or cross-vendor solver.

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
├── tests_factory/              # 33 automated unit tests (32 Docker + 1 Node.js host)
├── TECHNICAL_REPORT.md         # Full architecture, model/tool declarations, development iterations & analysis
└── README.md                   # This file (generated from reports/*.json via `factory sync-docs`)
```
