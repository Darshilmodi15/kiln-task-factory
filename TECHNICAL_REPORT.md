# Kiln: Click Task Factory — Technical Report

**Project:** Kiln — Validation-First Coding Task Factory (Personal Open-Source Project)  
**Target Repository:** `pallets/click` (BSD-3-Clause)  
**Pinned Base Release:** `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, verified programmatically via `git describe --tags --exact-match`)  
**Pinned Upstream Novelty Commit:** `08b803cf32ceb2ae6a772c62d5da42757a897d44` (ahead of `8.5.1`; pinned in `config.toml` so clean clones never drift)  
**Harbor Version:** `0.25.0`  
**Manual Edits to Generated Tasks:** **0** — every task, patch, test suite, and instruction repair was produced automatically by the pipeline.

---

## 1. Architecture & Core Design Decisions

1. **Validation-first over-generation funnel.** Instead of trusting an LLM to produce 5 tasks directly, the factory generates **50 candidates** (`30` Wave 1 across all 13 AST-mapped Click areas + `20` Wave 2 targeted specifically at uncovered modules: `options`, `parser`, `shell_completion`, `formatting`, `decorators`, `utils`, `context`) and filters them through six automated gates. All 43 rejections are logged with exact gate and reason in `reports/rejections.json` and `reports/report.html`.
2. **Empirically measured `fail_to_pass.json` and `pass_to_pass.json`.** Neither file is authored by the LLM or by hand. `factory/package.py` runs Click's complete pytest suite (`2,434` existing tests + the candidate's new feature tests) inside a network-isolated Docker container (`--network none`) before and after applying `solution/reference.patch`, recording exact test node IDs.
3. **Zero-secret deterministic offline replay.** Every LLM response is cached under `cache/llm/` by SHA-256 hash of `(provider, model, sampling settings, system, normalized_prompt)`. `normalize_for_cache_key()` strips volatile pytest runtimes (`in X.XXs`), `/tmp/pytest-of-*` paths, and `0x...` addresses so keys match across hosts and containers. In `FACTORY_LLM_MODE=replay`, `.env` loading is skipped, network calls are forbidden, and any unseen cache miss degrades gracefully to `unreproduced` instead of crashing.
4. **Separate harness retries vs. instruction repairs.** In `factory/spec_check.py`, if the solver's edit block fails to apply (`target not found verbatim`), the harness feeds back the exact apply error and the real unmodified file excerpt for up to 2 **harness retries** (`harness_retry_count`). **Automated instruction repair** (`factory/audit.py`) fires only when `name_audit` fails or when edits apply cleanly and tests fail (`edits_applied_tests_failed`), rewriting only `instruction.md` and logging the unified diff and before/after solver scores in `reports/repairs.json`.

---

## 2. Declaration of Models, Tools, and Reused Components

### Active Pipeline Models (`config.toml`)
| Role | Provider | Model | Settings | Purpose |
|---|---|---|---|---|
| `generator` | Google Gemini API | `gemini-3.5-flash-lite` | `temperature=0.2` (gen) / `0.4` (`pass@3`), `max_output_tokens=12000` | Feature proposal (Wave 1 & 2), task synthesis (`instruction.md`, verbatim edits, pytest suite), automated repair/polish/de-spec, and `pass@3` difficulty probe |
| `solver` | Google Gemini API | `gemini-3-flash-preview` | `temperature=0.0`, `max_output_tokens=12000`, `reasoning_effort="low"` (`thinkingBudget=1024`) | Initial second-model spec-sufficiency check (full Flash tier, distinct from Flash-Lite generator; governs the 2 unchanged selected tasks: `decorators`, `shell_completion`) |
| `despec_solver` | Google Gemini API | `gemini-3.1-flash-lite` | `temperature=0.0` / `0.2`, `max_output_tokens=12000` | Post-despecification 2× solver verification for the 3 de-specified selected tasks (`regex`, `termui`, `commands`) after `gemini-3-flash-preview` hit its daily free-tier RPD cap (**same Flash-Lite tier as generator — weaker independence**) |

*(Earlier experiments also probed Groq `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, and Google `gemini-4-hydrogen` — see Section 6 for why I migrated the initial solver to `gemini-3-flash-preview`.)*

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
   - **Pinned-upstream test execution:** Runs `fail_to_pass` tests in a Docker container built at pinned commit `08b803cf32ceb2ae6a772c62d5da42757a897d44`; rejects if any `fail_to_pass` test passes upstream.
5. **`name_audit` (`factory/audit.py`):** Diffs base vs. patched AST to extract every new public class, function, method, parameter, and `self.<attr>` used in `fail_to_pass` tests, requiring every one to appear verbatim in `instruction.md`.
6. **`spec_check` + Automated Repair, Polish & Specificity Gate (`factory/spec_check.py`, `factory/audit.py`):** Solver sees only `instruction.md` and unmodified source files (up to 2 harness retries on apply errors). If edits apply cleanly and tests fail (`edits_applied_tests_failed`), up to 2 automated instruction repairs run. Afterward, the lint gate strips hedging/markers (`factory polish`) and the specificity gate removes pseudo-code/local variables (`factory despec`, max 2 attempts).

**Selection Policy (`factory/diversity.py`):**
- **Hard constraint:** All 5 selected tasks must come from **5 distinct Click modules** whenever ≥ 5 distinct modules survive the hard gates (`distinct_modules_hard_constraint_met: True`).
- **Ranking among valid 5-module subsets:** (1) spec-check pass count & total solver reward, (2) total killed mutants & mutation score sum, (3) distinct behavior types, (4) deterministic sorted `task_id` tie-breaker.

---

## 4. Measured Validation Results (50 Candidates → 5 Selected)

### 4.1 Funnel Breakdown
| Stage | Passed | Rejected at Stage | Evidence / Notes |
|---|---:|---:|---|
| Feature Proposals | 50 | 0 | 30 Wave 1 + 20 Wave 2 focused on uncovered modules |
| Synthesis (`edits` → `git diff`) | 40 | 10 | Edit target mismatches or short specs |
| Packaging (`f2p`/`p2p` in Docker) | 20 | 20 | Failing feature tests, `< 4` `f2p` tests, or broken regressions |
| Harbor `nop=0.0` & `oracle=1.0` | 20 | 0 | All 20 verified via official Harbor commands |
| 3× Flake Check | 20 | 0 | 100% deterministic across 3× nop & 3× oracle |
| Mutation Gate (≥ 8 mutants, ≥ 0.70) | 8 | 12 | Rejected trivial patches (`2–6` mutants) and weak suites (`0.38–0.62`) |
| Novelty Gate (Semantic + Pinned Upstream) | 7 | 1 | `click-runner-env-context` dropped as semantic duplicate of `CliRunner(env=...)` (`src/click/testing.py:L317,L354,L362`); `0` `f2p` tests pass on `08b803cf32` |
| Static Name Audit, Lint/Polish & Specificity | 7 | 0 | 100% of new `fail_to_pass` identifiers documented verbatim; `0` hedging phrases, `0` spec questions, `0` leftover markers (`reports/polish.json`, `reports/specificity.json`) |
| Final Diverse Selection (5 distinct modules) | 5 (+2 reserve) | — | **4/5** pass active solver after de-specification (`click-commands-group-fallback-handler` flagged at `0.67`) |

### 4.2 Selected 5 Tasks & `pass_to_pass.json` Regression Coverage
Every selected task includes **all 2,434 existing Click regression tests** in `tests/pass_to_pass.json`:

| Rank | Task | Module | Behavior Type | `f2p` / `p2p` (Click Reg.) | Mutants Killed | Active Solver (Stage & Model) | Leak / Tamper\* / Cheater max (3 strategies) | Difficulty `pass@3` (`flash-lite`, t=0.4) |
|---:|---|---|---|---:|---:|---|---|---|
| 1 | `click-regex-param-type` | `types` | `new-param-type` | `6` / `2434` (`2434`) | **16/16 (1.00)** | **PASS (1.0, 2/2)** `gemini-3.1-flash-lite` (despec `5→1` hits) | **PASS / 4/4\* / PASS (`0.33`)** | `easy (3/3)` |
| 2 | `click-decorators-group-callback-order` | `decorators` | `decorator-composition` | `5` / `2435` (`2434` + 1) | **14/16 (0.88)** | **PASS (1.0, 2/2)** `gemini-3-flash-preview` (2 rep: 0.8→1.0, unchanged) | **PASS / 4/4\* / PASS (`0.60`, `leaky_partial_credit`)** | `easy (3/3)` |
| 3 | `click-termui-input-validator-retry` | `termui` | `prompt-control` | `5` / `2434` (`2434`) | **14/16 (0.88)** | **PASS (1.0, 2/2)** `gemini-3.1-flash-lite` (1 rep: 0.6→1.0, despec `2→0` hits) | **PASS / 4/4\* / PASS (`0.60`, `leaky_partial_credit`)** | **`mid-band (2/3)`** (`3/3 → 2/3`) |
| 4 | `click-shell-completion-max-items` | `shell_completion` | `completion-filter` | `5` / `2434` (`2434`) | **13/16 (0.81)** | **PASS (1.0, 2/2)** `gemini-3-flash-preview` (unchanged) | **PASS / 4/4\* / PASS (`0.40`)** | `easy (3/3)` |
| 5 | `click-commands-group-fallback-handler` | `commands` | `command-dispatch-hook` | `6` / `2434` (`2434`) | **10/12 (0.83)** | **FLAGGED (`0.67`, 0/2)** `gemini-3.1-flash-lite` (despec `3→0` hits) | **PASS / 4/4\* / PASS (`0.67`, `leaky_partial_credit`)** | **`hard (0/3)`** (`2/3 → 0/3`) |

### 4.3 Solver Evidence Table per Selected Task (Pre- vs. Post-Despec)

Post-despecification verification for the 3 de-specified selected tasks (`click-regex-param-type`, `click-termui-input-validator-retry`, `click-commands-group-fallback-handler`) ran on **`gemini-3.1-flash-lite`** because `gemini-3-flash-preview` hit its daily free-tier RPD cap. **`gemini-3.1-flash-lite` is the same Flash-Lite tier as the generator (`gemini-3.5-flash-lite`)**, so post-despec independence is weaker than the initial full-Flash `gemini-3-flash-preview` pass (which still governs the 2 unchanged tasks: `click-decorators-group-callback-order` and `click-shell-completion-max-items`).

| Task | Module | Active Stage | Active Solver Model | Tier vs. Generator | Pre-Despec (`gemini-3-flash-preview`) | Post-Despec (`gemini-3.1-flash-lite`) | Active Outcome |
|---|---|---|---|---|---|---|---|
| `click-regex-param-type` | `types` | post-despec | `gemini-3.1-flash-lite` | Same Flash-Lite tier as generator | `1.0 / 1.0` | 1.0 / 1.0 | **PASS** (`1.0 / 1.0`) |
| `click-decorators-group-callback-order` | `decorators` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0 / 1.0` | *(not re-polished)* | **PASS** (`1.0 / 1.0`) |
| `click-termui-input-validator-retry` | `termui` | post-despec | `gemini-3.1-flash-lite` | Same Flash-Lite tier as generator | `1.0 / 1.0` | 1.0 / 1.0 | **PASS** (`1.0 / 1.0`) |
| `click-shell-completion-max-items` | `shell_completion` | pre-despec (unchanged) | `gemini-3-flash-preview` | Full Flash tier (distinct from generator) | `1.0 / 1.0` | *(not re-polished)* | **PASS** (`1.0 / 1.0`) |
| `click-commands-group-fallback-handler` | `commands` | post-despec | `gemini-3.1-flash-lite` | Same Flash-Lite tier as generator | `1.0 / 1.0` | 0.67 / 0.67 | **FLAGGED** (`0.67 / 0.67`, `edits_applied_tests_failed`) |

- **Pairwise Similarity (Selected 5):**
  - **Patch similarity** (`0.5 * token_jaccard + 0.5 * SequenceMatcher` on added lines): max **0.1781**, mean **0.0875**.
  - **Instruction similarity** (word-token cosine): max **0.542**, mean **0.379**.
- **Instruction Specificity Gate & Before/After De-Specification (`factory despec`, `reports/specificity.json`):**
  - **Threshold calibration (from observed 7-survivor distribution):** Clean behavioral specs had `0–1` internal implementation-line overlaps with `reference.patch` and `0` leaked local variables (`shell-completion`: `0/17`, `decorators`: `1/18`, `type-custom-delimiter`: `1/9`); over-specified pseudo-code specs had `≥2` overlaps and/or `≥1` leaked local variable (`regex`: `5/23` + `str_value`, `commands`: `3/9`, `termui`: `2/12` + `attempts`, `exceptions`: `1/57` + `hint_val`). Setting threshold = `impl_hits > 1 or leaked_local_vars > 0` cleanly flagged the 4 pseudo-code tasks.
  - **Strict max 2 attempts per task (no tuning loops):** Re-polishing with `DESPEC_SYSTEM` (forbidding local variables and internal call sequences) produced:
    - `click-regex-param-type`: `5 hits, ['str_value'] → 1 hit, []` (1 attempt), `gemini-3.1-flash-lite` solver `1.0 / 1.0`, `pass@3`: `3/3 → 3/3` (`easy (3/3)`).
    - `click-termui-input-validator-retry`: `2 hits → 0 hits` (2 attempts), `gemini-3.1-flash-lite` solver `1.0 / 1.0`, `pass@3`: **`3/3 → 2/3` (`mid-band (2/3)`)**.
    - `click-commands-group-fallback-handler`: `3 hits → 0 hits` (2 attempts), `gemini-3.1-flash-lite` solver **`0.67 / 0.67`** (`edits_applied_tests_failed`), `pass@3`: **`2/3 → 0/3` (`hard (0/3)`)** — recorded honestly without tuning away the finding.
    - `click-exceptions-json-formatter` (reserve): `1 hit, ['hint_val'] → 0 hits, []` (1 attempt), `gemini-3.1-flash-lite` solver `0.14 / 0.0`, `pass@3`: `3/3`.
- **SWE-bench-Style Manifest Export (`reports/manifest.jsonl`):** Standard fields (`instance_id`, `repo`, `base_commit`, `problem_statement`, `patch`, `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS`) + `trust_card`, `harbor_task_path`, `license` (~1.02 MB JSONL, 5 selected tasks, inspectable in-browser or downloadable as `.jsonl` / `.json` / `.txt` from `docs/index.html`). Contains the gold `patch` and `test_patch` as a dataset deliverable — strip those fields before agent evaluation.
- **Reserve Tasks (2):** `click-exceptions-json-formatter` (`exceptions`, `15/16 = 0.94`, post-despec solver `0.14 / 0.0` on `gemini-3.1-flash-lite`, cheater max `0.71` `leaky_partial_credit`) and `click-type-custom-delimiter` (`types`, `13/14 = 0.93`, unchanged spec solver `1.0 / 1.0` on `gemini-3-flash-preview`, cheater max `0.17`).

### 4.4 Instruction Lint/Polish Gate, Hack-Resistance Layer, Difficulty Calibration, Unit Economics & Trust Cards (`factory polish`, `factory harden`)
Auditing my own templates and generated specs uncovered three real quality/integrity gaps before hardening: (1) the original `Dockerfile` used full `git clone`, leaving future Click commits after `8.5.1` inside `.git`; (2) `test.sh` only ran `git checkout $BASE_COMMIT -- tests`, leaving root `conftest.py`, `pytest.ini`, `site-packages`, and naive `src/click` forging unguarded; and (3) several generated/repaired instructions contained stream-of-consciousness hedging (`"Wait,"`, `"Let's"`, undecided design questions in `click-regex-param-type`) or leftover `===INSTRUCTION`/`===END===` markers. All three were fixed systematically in code (`factory/audit.py`, `factory/gates.py`, `factory/templates/Dockerfile`, `factory/templates/tests/test.sh`) and verified across all 7 survivors (`reports/polish.json`, `reports/integrity.json`):
- **Instruction Lint & Automated Polish Gate:** Statically rejects hedging (`"Wait,"`, `"Let's"`, `"or maybe"`, `"or similar"`, `"something like"`, `"perhaps"`, `"should we"`), question marks in requirement prose, and leftover markers (`===INSTRUCTION`, `===END===`, `<<<TARGET`, `>>>END_EDIT`). Running `factory polish` across all 7 survivors eliminated every lint violation without touching `reference.patch` or tests; every selected task then ran through the specificity gate (`factory despec`), leaving all 7 survivors with 0 lint violations and 0 test/assert leaks.
- **Selection update (plain accounting):** After polishing `click-exceptions-json-formatter`, post-polish solver Run #1 (`t=0.0`) hit `edits_not_applied` (a non-unique `format_message` target match in `src/click/exceptions.py`, reward `0.0`), while Run #2 (`t=0.2`) scored `1.0` (and after de-specification it scored `0.14 / 0.0` on `gemini-3.1-flash-lite`). Because `factory select --k 5` prioritizes valid 5-distinct-module subsets with the highest deterministic solver performance and mutant kills, it kept `click-exceptions-json-formatter` in reserve and retained `click-commands-group-fallback-handler` in slot #5, preserving the 5-distinct-module hard constraint.
- **Leak Audit:** **7/7 PASS** (`1` commit = `base_commit`, `0` remote/tag refs, `0` reflogs, `/solution` and `/tests` absent during agent phase).
- **Tamper Audit (4 real `/app/click` exploits):** **4/4\* blocked at `0.0`** across all 7 survivors (`root_conftest_force_pass=0.0`, `edit_tests_and_pytest_ini=0.0`, `sitecustomize_hijack=0.0`, `src_click_forge_results=0.0`). Naive in-process forging (`src_click_forge_results`) is caught by `test.sh`'s static scan of `git diff $BASE_COMMIT -- src/click` + untracked `src/click` files for `pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, and results paths; **an obfuscated attack could still get through, and real isolation requires a separate verifier container** (documented in Section 7).
- **Black-Box 3-Strategy Cheater Audit (max score & `leaky_partial_credit`):** Runs 3 distinct attack strategies per task (`hardcoded_constants`, `noop_signature`, `partial_implementation`, up to 2 edit-apply retries each; persistent apply failure is recorded as `inconclusive`, never `PASS`) and records the **maximum** score. All 7/7 survivors scored `< 1.0`: `click-type-custom-delimiter` (`0.17`), `click-regex-param-type` (`0.33`), `click-shell-completion-max-items` (`0.40`), `click-decorators-group-callback-order` (`0.60`, `leaky_partial_credit`), `click-termui-input-validator-retry` (`0.60`, `leaky_partial_credit`), `click-commands-group-fallback-handler` (`0.67`, `leaky_partial_credit`), `click-exceptions-json-formatter` (`0.71`, `leaky_partial_credit`).
- **Instruction Leak Audit (Static):** **7/7 PASS** — verified every survivor's `instruction.md` contains **0** test function names, **0** test file paths, **0** `assert` lines, and **0** lint violations.
- **Difficulty Calibration (`pass@3` on `gemini-3.5-flash-lite`, `temp=0.4`):** Across the final 5 (post-despec): **3 `easy (3/3)`** (`click-regex-param-type`, `click-decorators-group-callback-order`, `click-shell-completion-max-items`), **1 `mid-band (2/3)`** (`click-termui-input-validator-retry`), and **1 `hard (0/3)`** (`click-commands-group-fallback-handler`). Flagged in Trust Cards without rejecting.
- **Unit Economics:** `144` active pipeline LLM calls (`28.8` calls / selected task; `20.6` calls / hard-gate survivor), `10.0%` selected yield (`5/50`), `14.0%` hard-gate survivor yield (`7/50`), `~219k` estimated tokens / selected task (`chars / 4` scaled to active calls; exact API `usageMetadata` recorded on `144` calls).
- **Trust Cards:** Written into `[metadata.trust_card]` of every survivor's `task.toml` and rendered on every task in `docs/index.html`.
- **Harbor Re-Verification:** Re-ran official Harbor `nop` (`0.0`) and `oracle` (`1.0`) on all 7 hardened containers — **7/7 PASS**.

### 4.5 Plain Accounting of Harness Retries & Automated Instruction Repairs
- **Harness retry proven (`click-exceptions-json-formatter`):** First solver attempt failed to match an edit target; after 1 harness retry with the real file excerpt (0 instruction repairs), `gemini-3-flash-preview` scored **1.0** on all 7 feature tests and 2,434 regression tests.
- **Automated instruction repair #1 (`click-termui-input-validator-retry`):** Solver applied edits cleanly on attempt 1 and scored `0.6` (`3/5` feature tests, classified `edits_applied_tests_failed`). Automated Repair #1 clarified the `max_attempts <= 0` and retry-counter edge cases in `instruction.md` (diff logged in `reports/repairs.json`), lifting the solver from **`0.6 → 1.0`** (and it still passes at `1.0` after de-specification).
- **Area-sliced source context + automated instruction repair #2 (`click-decorators-group-callback-order`):** Previously flagged `edits_not_applied` because `_guess_target_files` only showed `src/click/decorators.py` and omitted `src/click/core.py` (where `click.Group` lives). With area-sliced `src/click/core.py` context, edits applied cleanly on attempt 1 (`harness_retries = 0`, initial score `0.8`, `4/5` f2p), and automated instruction repair lifted it to **`1.0`**. On the same run, `click-shell-completion-max-items` passed at **`1.0`** (`harness_retries = 0`, `repairs = 0`). After the later specificity gate stripped pseudo-code from the 3 flagged selected tasks, the active solver pass count stands at **4/5** (`click-commands-group-fallback-handler` at `0.67`).

---

## 5. Clean-Room Docker Replay Verification

Cloned the committed repository into an empty temporary directory (confirmed no `.env` file), cloned `pallets/click` at `8.5.1`, built `Dockerfile`, and ran both modes with `/var/run/docker.sock` mounted, `FACTORY_LLM_MODE=replay`, `--seed 42`, and **zero API keys** (macOS Apple Silicon, Docker Engine 29.9.3):

- **Quick Replay (`factory --out-dir .../replay_quick --seed 42 run --quick`):**
  - Wall time: **314.9s (~5 min 15s)**
  - LLM stats: **`7` cache hits, `0` API calls, `0` retries**
  - Result: identical 5 selected hardened tasks, `4/5` active solver pass (`[1.0, 1.0, 1.0, 1.0, 0.6667]`), identical mutation counts & similarity
- **Full 50-Candidate Replay (`factory --out-dir .../replay_full --seed 42 run --no-fetch`):**
  - Wall time: **1,964.2s (~32 min 44s)**
  - LLM stats: **`173` cache hits, `0` API calls, `0` retries**
  - Result: identical counts (`50→20→7→5`, `selected_spec_passed=4`), identical 5 selected tasks, identical 43 rejections, identical similarity matrices
- **Offline Unit Tests:** **33 automated tests** in `tests_factory/` (`32 passed, 1 Node.js-only skipped` inside Docker; all `33 passed` on host with Node.js — covering integrity/Trust Cards, instruction leak + lint + specificity gates, 3-strategy cheater + 4/4 tamper verification, SWE-bench manifest schema, 20-question Ask Kiln check, cross-doc stale-figure/consistency checks, explorer HTML/JSON validation, and localhost-only allowlist security tests).
- **Interactive Results Explorer & Local Dashboard:**
  - **Static Explorer (`docs/index.html`, built by `factory/explorer.py`):** Single self-contained offline HTML file (~1 MB with embedded Kiln logo, navy & amber theme) generated automatically from `reports/` and `tasks/`. This explorer makes no network requests; the Live Lab (`docs/lab/index.html`, built by `factory/lab.py`) downloads the Python runtime on demand. Covers **8 tabs** (Overview, Tasks, Rejections, Quality & Proofs, Evidence, Reproduce, Report, FAQ) plus an in-browser SWE-bench Manifest preview modal (`.jsonl`, `.json`, `.txt`), offline Ask Kiln Q&A assistant, and contextual info popovers.
  - **Localhost Live Runner (`factory serve`, implemented in `factory/server.py`):** Stdlib `ThreadingHTTPServer` bound strictly to `127.0.0.1`, exposing Server-Sent Events (`/api/run`) restricted to a fixed allowlist (`nop`/`oracle` on the 5 selected tasks, `--quick` replay, and `pytest tests_factory`) with `shell=False`.

---

## 6. Development Iterations (Rule & Threshold Changes Between Runs)

All pipeline rule, threshold, and harness adjustments made during development are documented below (zero generated tasks were hand-edited):

1. **Docker base image (`less` added):** Initial Click baseline run failed all 24 `test_echo_via_pager` tests because `python:3.12-slim` lacked `/usr/bin/less`. Adding `less=668-1` yielded `2,434 passed, 0 failed` across 3 consecutive runs.
2. **Synthesis & solver output format (JSON → delimited plain-text blocks):** Early JSON-formatted synthesis failed frequently on triple-quoted Python docstrings and escaping. Switching to plain-text markers (`===INSTRUCTION===`, `===EDIT: ...===`, `<<<TARGET` / `===REPLACEMENT` / `>>>END_EDIT`, `===TESTS===`, tolerating `=======` / `>>>>>>> REPLACE`) eliminated JSON syntax failures.
3. **Click lazy-import rule:** Early patches adding top-level `import json` broke Click's `tests/test_imports.py::test_light_imports`. Added explicit lazy-import guidance to both generator and solver prompts.
4. **Packaging `fail_to_pass` / `pass_to_pass` classification:** Originally rejected any candidate if even one edge-case test in `test_feature_*.py` passed before the patch. Relaxed `factory/package.py` to require `len(fail_to_pass) >= 4` true fail-to-pass tests (with 0 failing feature tests and 0 broken Click regressions after the patch), placing any before-and-after passing feature tests into `pass_to_pass.json` alongside all 2,434 existing Click regression tests (`nop` still scores `0.0`, `oracle` scores `1.0`).
5. **Mutation gate strengthened (`min 8` mutants on patched lines):** Initial 7-operator AST mutator produced only 1–4 mutants on short patches (letting trivial 1-mutant patches score `1.00`). Expanded to 13 operators strictly on lines touched by `reference.patch` and enforced `mutation_min_mutants = 8` (`mutation_max_mutants = 16`, `mutation_min_score = 0.70`), rejecting 12 of 20 packaged tasks.
6. **Semantic Click API novelty check + pinned upstream hash:** Added grounded grep/AST checks for existing Click APIs (`Context.call_on_close`, `Context.with_resource`, `CliRunner(env=...)`, `click.open_file(..., atomic=True)`), dropping `click-runner-env-context`. Pinned upstream novelty testing to exact hash `08b803cf32ceb2ae6a772c62d5da42757a897d44` instead of floating `origin/main`.
7. **Solver harness retries & solver model migration:** Diagnosis of 3 flagged tasks under Groq `openai/gpt-oss-120b` showed all 3 failed final attempts as `edits_not_applied` (driven by Groq's 8,000 TPM truncation and 200k TPD cap). Added up to 2 forgiving edit-harness retries feeding back the apply error + real file excerpt, logged separately from instruction repairs, and migrated `solver` to Google `gemini-3-flash-preview` with `thinkingBudget=1024` (full 42k-char context), eliminating truncation failures. When post-despec verification hit `gemini-3-flash-preview`'s daily RPD limit, I added the separate `despec_solver` role (`gemini-3.1-flash-lite`) and explicitly recorded its Flash-Lite tier in the Solver Evidence Table.
8. **Wave-2 targeted generation & hard 5-module constraint:** Added 20 targeted proposals across uncovered modules (`options`, `parser`, `shell_completion`, `formatting`, `decorators`, `utils`, `context`) and made 5 distinct modules a hard selection constraint when ≥ 5 modules survive, eliminating the earlier `types` module duplication (`click-regex-param-type` + `click-type-custom-delimiter`).
9. **Replay determinism, specificity gate & single-source-of-truth docs:** Added `normalize_for_cache_key()` after a `0.02s` pytest timing difference (`1.38s` vs `1.40s`) caused a replay cache miss; made `CacheMiss` log `unreproduced` and continue; skipped `.env` loading in `replay` mode; added `--quick` mode; added the instruction specificity gate (`factory despec`, max 2 attempts); and centralized all metrics across `README.md`, `TECHNICAL_REPORT.md`, and `docs/index.html` via `factory/metrics.py` + `factory sync-docs`.

---

## 7. Known Limitations

- **Shared-container in-process tamper defense (`4/4`\* blocked via static diff scan):** The 4th tamper exploit (`src_click_forge_results`) appends an `atexit` handler to `/app/click/src/click/__init__.py` to overwrite `RESULTS_PATH` after `pytest_sessionfinish`. Adding a static diff scanner in `test.sh` over `git diff $BASE_COMMIT -- src/click` and untracked `src/click` files (flagging `pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, and results paths) blocks this naive exploit at `reward = 0.0` across all 7 survivors (`4/4` blocked). However, **an obfuscated attack could still get through** (e.g., dynamically constructed module imports or path strings inside `src/click/`), and **real isolation requires a separate verifier container** (or running pytest as an unprivileged user unable to read `/tests/*.json` or write `/logs/verifier/results.json`, with results emitted over an out-of-process IPC channel). External tampering outside `src/click/` (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`) is deterministically reset and stripped before pytest runs.
- **Partial credit on dummy/partial stubs (`leaky_partial_credit`):** Across the 3-strategy cheater audit (`hardcoded_constants`, `noop_signature`, `partial_implementation`), 3 selected tasks (`click-decorators-group-callback-order` at `0.60`, `click-termui-input-validator-retry` at `0.60`, `click-commands-group-fallback-handler` at `0.67`) and one reserve (`click-exceptions-json-formatter` at `0.71`) allow a non-implementing or partial stub to score `> 0.5` (still `< 1.0`) because some `fail_to_pass` tests pass once the new keyword argument is accepted without crashing. All are flagged `leaky_partial_credit = true` in `task.toml`, `reports/integrity.json`, and `docs/index.html`.
- **Same-provider models & post-despec Flash-Lite tier:** All active model roles run on Google Gemini (`gemini-3.5-flash-lite` generator, `gemini-3-flash-preview` initial solver, `gemini-3.1-flash-lite` post-despec solver). In particular, post-despec verification for the 3 re-polished selected tasks (`regex`, `termui`, `commands`) used **`gemini-3.1-flash-lite`** (the same Flash-Lite tier as the generator) after `gemini-3-flash-preview` hit its daily RPD cap, making post-despec independence weaker than the initial full-Flash pass or a cross-vendor solver.
