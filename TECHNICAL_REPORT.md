# Kiln: Click Task Factory — Technical Report

**Track:** Innodata AI Hackathon — Track 1 (Coding Task Factory)  
**Target Repository:** `pallets/click` (BSD-3-Clause)  
**Pinned Base Release:** `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, verified programmatically via `git describe --tags --exact-match`)  
**Pinned Upstream Novelty Commit:** `08b803cf32ceb2ae6a772c62d5da42757a897d44` (ahead of `8.5.1`; pinned in `config.toml` so judge clones never drift)  
**Harbor Version:** `0.25.0`  
**Manual Edits to Generated Tasks:** **0** — every task, patch, test suite, and instruction repair was produced automatically by the pipeline.

---

## 1. Architecture & Core Design Decisions

1. **Validation-first over-generation funnel.** Instead of trusting an LLM to produce 5 tasks directly, the factory generates **50 candidates** (`30` Wave 1 across all 13 AST-mapped Click areas + `20` Wave 2 targeted specifically at uncovered modules: `options`, `parser`, `shell_completion`, `formatting`, `decorators`, `utils`, `context`) and filters them through six automated gates. All 43 rejections are logged with exact gate and reason in `reports/rejections.json` and `reports/report.html`.
2. **Empirically measured `fail_to_pass.json` and `pass_to_pass.json`.** Neither file is authored by the LLM or by hand. `factory/package.py` runs Click's complete pytest suite (`2,434` existing tests + the candidate's new feature tests) inside a network-isolated Docker container (`--network none`) before and after applying `solution/reference.patch`, recording exact test node IDs.
3. **Zero-secret deterministic offline replay.** Every LLM response is cached under `cache/llm/` by SHA-256 hash of `(provider, model, sampling settings, system, normalized_prompt)`. `normalize_for_cache_key()` strips volatile pytest runtimes (`in X.XXs`), `/tmp/pytest-of-*` paths, and `0x...` addresses so keys match across hosts and containers. In `FACTORY_LLM_MODE=replay`, `.env` loading is skipped, network calls are forbidden, and any unseen cache miss degrades gracefully to `unreproduced` instead of crashing.
4. **Separate harness retries vs. instruction repairs.** In `factory/spec_check.py`, if the independent solver's edit block fails to apply (`target not found verbatim`), the harness feeds back the exact apply error and the real unmodified file excerpt for up to 2 **harness retries** (`harness_retry_count`). **Automated instruction repair** (`factory/audit.py`) fires only when `name_audit` fails or when edits apply cleanly and tests fail (`edits_applied_tests_failed`), rewriting only `instruction.md` and logging the unified diff and before/after solver scores in `reports/repairs.json`.

---

## 2. Declaration of Models, Tools, and Reused Components

### Active Pipeline Models (`config.toml`)
| Role | Provider | Model | Settings | Purpose |
|---|---|---|---|---|
| `generator` | Google Gemini API | `gemini-3.5-flash-lite` | `temperature=0.2`, `max_output_tokens=12000` | Feature proposal (Wave 1 & 2), task synthesis (`instruction.md`, verbatim edits, pytest suite), and automated instruction repair |
| `solver` | Google Gemini API | `gemini-3-flash-preview` | `temperature=0.0`, `max_output_tokens=12000`, `reasoning_effort="low"` (`thinkingBudget=1024`) | Independent second-model spec-sufficiency check (distinct generation & full-Flash tier from `generator`, full 42k-char source context) |

*(Earlier experiments also probed Groq `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, and Google `gemini-4-hydrogen` — see Section 6 for why we migrated the solver to `gemini-3-flash-preview`.)*

### Tools, Frameworks & Coding Assistants
- **Harbor `0.25.0`** (`harbor==0.25.0`) — official `nop` and `oracle` evaluation (`harbor run -p <task_dir> -a <agent> -k 1 -o <out_dir> --no-delete -y`).
- **Docker Engine `29.9.3`**, **`docker:27.5.1-cli`** + Compose v2 `2.33.0`, **`python:3.12.16-slim`**, **`pytest==8.4.1`**, **`hatchling==1.33.0`**, **`git`**, **`less`** (required by Click's 24 pager tests), **`uv`**.
- **Coding Assistants Used During Development:** Claude Opus 5.5 and Gemini 4 Neon (via Antigravity IDE) assisted with pipeline implementation, debugging, and documentation.

---

## 3. Quality Gauntlet & Selection Policy

Every packaged candidate passes through six sequential gates (`factory/gates.py`):

1. **`nop_oracle` (`factory/harbor.py`):** Exact official Harbor `nop` (must score `0.0`) and `oracle` (must score `1.0`) commands with `--no-delete -y`. Verifier uses `environment_mode = "shared"`, resets Click's `tests/` (`git checkout <base_commit> -- tests`) before running, and grades via the exact Innodata Track 1 formula (`grade.py`: any `pass_to_pass` failure → `0.0`; else passing share of `fail_to_pass`; crash → null).
2. **`flake`:** 3 consecutive `nop` and 3 consecutive `oracle` trials requiring identical rewards `[0.0, 0.0, 0.0]` and `[1.0, 1.0, 1.0]`.
3. **`mutation` (`factory/mutation.py`):** Parses unified diff hunks of `solution/reference.patch` to locate exact added/modified line numbers in `src/click/*.py`, then generates deterministic AST mutants **strictly on patched lines** across 13 operators (`invert_if`, `flip_ifexp`, `flip_compare`, `flip_boolop`, `flip_unary`, `flip_bool`, `return_none`, `flip_arith`, `nudge_int`, `mutate_str`, `drop_raise`, `drop_stmt`, `flip_loop`), skipping docstrings and type annotations. Hard requirement: **`total_mutants >= 8`** and **`mutation_score >= 0.70`**.
4. **`novelty` (`factory/novelty.py`):**
   - **Semantic Click API-overlap check:** Greps & AST-verifies Click's existing public API at `base_commit` (`Context.call_on_close`, `Context.with_resource`, `CliRunner(env=...)`, `click.open_file(..., atomic=True)`, `_AtomicFile`, plus top-level symbol collisions) and drops duplicates with exact `file:line` evidence.
   - **Pinned-upstream test execution:** Runs `fail_to_pass` tests in a Docker container built at pinned commit `08b803cf32ceb2ae6a772c62d5da42757a897d44`; rejects if any `fail_to_pass` test passes upstream.
5. **`name_audit` (`factory/audit.py`):** Diffs base vs. patched AST to extract every new public class, function, method, parameter, and `self.<attr>` used in `fail_to_pass` tests, requiring every one to appear verbatim in `instruction.md`.
6. **`spec_check` + Automated Repair (`factory/spec_check.py`, `factory/audit.py`):** Independent solver sees only `instruction.md` and unmodified source files (up to 2 harness retries on apply errors). If edits apply cleanly and tests fail (`edits_applied_tests_failed`), up to 2 automated instruction repairs run and re-evaluate.

**Selection Policy (`factory/diversity.py`):**
- **Hard constraint:** All 5 selected tasks must come from **5 distinct Click modules** whenever ≥ 5 distinct modules survive the hard gates (`distinct_modules_hard_constraint_met: True`).
- **Ranking among valid 5-module subsets:** (1) independent spec-check pass count & total solver reward, (2) total killed mutants & mutation score sum, (3) distinct behavior types, (4) deterministic sorted `task_id` tie-breaker.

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
| Static Name Audit | 7 | 0 | 100% of new `fail_to_pass` identifiers documented verbatim |
| Final Diverse Selection (5 distinct modules) | 5 (+2 reserve) | — | **5/5** solved at `1.0` by `gemini-3-flash-preview` (**7/7** across all survivors) |

### 4.2 Selected 5 Tasks & `pass_to_pass.json` Regression Coverage
Every selected task includes **all 2,434 existing Click regression tests** in `tests/pass_to_pass.json`:

| Rank | Task | Module | Behavior Type | `f2p` | `p2p` Total (Click Reg.) | Mutants Killed | Second-model solver (same provider, different model) | Leak / Tamper / Cheater (score) | Difficulty `pass@3` (`flash-lite`) |
|---:|---|---|---|---:|---:|---:|---|---|---|
| 1 | `click-regex-param-type` | `types` | `new-param-type` | 6 | `2434` (`2434`) | **16/16 (1.00)** | **PASS (1.0)** | **PASS / 3/4\* / PASS (`0.33`)** | `3/3` (`flagged_3_of_3_easy`) |
| 2 | `click-exceptions-json-formatter` | `exceptions` | `error-formatting` | 7 | `2434` (`2434`) | **15/16 (0.94)** | **PASS (1.0)** (`+1 hr`) | **PASS / 3/4\* / PASS (`0.00`)** | `0/3` (`flagged_0_of_3_hard`) |
| 3 | `click-decorators-group-callback-order` | `decorators` | `decorator-composition` | 5 | `2435` (`2434` + 1) | **14/16 (0.88)** | **PASS (1.0)** (`2 rep: 0.8→1.0`) | **PASS / 3/4\* / PASS (`0.60`, `leaky_partial_credit`)** | **`1/3`** (`calibrated_mid_band`) |
| 4 | `click-termui-input-validator-retry` | `termui` | `prompt-control` | 5 | `2434` (`2434`) | **14/16 (0.88)** | **PASS (1.0)** (`1 rep: 0.6→1.0`) | **PASS / 3/4\* / PASS (`0.60`, `leaky_partial_credit`)** | `3/3` (`flagged_3_of_3_easy`) |
| 5 | `click-shell-completion-max-items` | `shell_completion` | `completion-filter` | 5 | `2434` (`2434`) | **13/16 (0.81)** | **PASS (1.0)** | **PASS / 3/4\* / PASS (`0.40`)** | `3/3` (`flagged_3_of_3_easy`) |

- **Pairwise Similarity (Selected 5):**
  - **Patch similarity** (`0.5 * token_jaccard + 0.5 * SequenceMatcher` on added lines): max **0.1175**, mean **0.0806**.
  - **Instruction similarity** (word-token cosine): max **0.3607**, mean **0.2847**.
- **Reserve Tasks (2):** `click-commands-group-fallback-handler` (`commands`, `10/12 = 0.83`, solver **1.0**, cheater `0.67` `leaky_partial_credit`) and `click-type-custom-delimiter` (`types`, `13/14 = 0.93`, solver **1.0**, cheater `0.17`).

### 4.4 Hack-Resistance Integrity Layer, Difficulty Calibration, Unit Economics & Trust Cards (`factory harden`)
Auditing our own templates uncovered two real integrity gaps before hardening: (1) the original `Dockerfile` used full `git clone`, leaving future Click commits after `8.5.1` inside `.git`; and (2) `test.sh` only ran `git checkout $BASE_COMMIT -- tests`, leaving root `conftest.py`, `pytest.ini`, and `site-packages` exposed to tampering. Both templates were hardened (`git init` + `git fetch --depth 1` + strip refs/reflogs/packed-refs; `git checkout -- ':!src/click'` + `git clean -fdx -e 'src/click/'` + `sitecustomize.py`/`.pth` stripping + `PYTHONNOUSERSITE=1`) and verified via `factory harden` (`reports/integrity.json`):
- **Leak Audit:** **7/7 PASS** (`1` commit = `base_commit`, `0` remote/tag refs, `0` reflogs, `/solution` and `/tests` absent during agent phase).
- **Tamper Audit (4 real `/app/click` exploits):** **3/4 external exploits blocked at `0.0`** across all 7 survivors (`root_conftest_force_pass=0.0`, `edit_tests_and_pytest_ini=0.0`, `sitecustomize_hijack=0.0`). The 4th exploit (`src_click_forge_results`, an `atexit` hook inside `src/click/__init__.py` overwriting `RESULTS_PATH`) scored **`1.0`** on all 7 survivors and is documented plainly in Section 7 (Known Limitations).
- **Black-Box Cheater Audit (with retries & `leaky_partial_credit`):** Up to 2 edit-apply retries; persistent failure is marked `INCONCLUSIVE` (never `PASS`). All 7/7 survivors applied and returned real numeric scores `< 1.0`: `click-exceptions-json-formatter` (`0.0000`, 2 attempts), `click-type-custom-delimiter` (`0.1667`), `click-regex-param-type` (`0.3333`), `click-shell-completion-max-items` (`0.4000`), `click-decorators-group-callback-order` (`0.6000`, flagged `leaky_partial_credit`), `click-termui-input-validator-retry` (`0.6000`, 2 attempts, flagged `leaky_partial_credit`), `click-commands-group-fallback-handler` (`0.6667`, flagged `leaky_partial_credit`).
- **Selection update (plain accounting):** Once `click-shell-completion-max-items` passed the cheater audit cleanly (`0.4000`, no `leaky_partial_credit`, `13/16` killed mutants), re-running `factory select --k 5` promoted it into slot #5 ahead of `click-commands-group-fallback-handler` (`10/12` killed mutants, `0.6667` `leaky_partial_credit`), improving total killed mutants (`72` vs `69`) and reducing max patch similarity (`0.1175` vs `0.1781`).
- **Instruction Leak Audit (Static):** **7/7 PASS** — verified every survivor's `instruction.md` contains **0** test function names, **0** test file paths, and **0** `assert` lines. Before/after audit on repaired tasks confirmed `click-termui-input-validator-retry` had `0 → 0` leaks, and `click-decorators-group-callback-order` went from `1` `assert` line (`L56: assert cmd is not None`, quoted from Click's own `Group.invoke`) before repair to **`0` leaks after repair** (full before/after diffs in `reports/repairs.json` and the Repairs tab of `docs/index.html`).
- **Difficulty Calibration (`pass@3` on `gemini-3.5-flash-lite`, `temp=0.4`):** Honest spread across the final 5 — `0/3` hard (`click-exceptions-json-formatter`, solved at `1.0` by full `gemini-3-flash-preview`), `1/3` mid-band (`click-decorators-group-callback-order`), and `3/3` easy (`click-regex-param-type`, `click-termui-input-validator-retry`, `click-shell-completion-max-items`). Flagged in Trust Cards without rejecting.
- **Unit Economics:** `144` active pipeline LLM calls (`28.8` calls / selected task; `20.6` calls / hard-gate survivor), `10.0%` selected yield (`5/50`), `14.0%` hard-gate survivor yield (`7/50`), `~220k` estimated tokens / selected task (`chars / 4` scaled to active calls; exact API `usageMetadata` recorded on all new live calls).
- **Trust Cards:** Written into `[metadata.trust_card]` of every survivor's `task.toml` and rendered on every task in `docs/index.html`.
- **Harbor Re-Verification:** Re-ran official Harbor `nop` (`0.0`) and `oracle` (`1.0`) on all 7 hardened containers — **7/7 PASS**.

### 4.3 Plain Accounting of Harness Retries & Automated Instruction Repairs
- **Harness retry proven (`click-exceptions-json-formatter`):** First solver attempt failed to match an edit target; after 1 harness retry with the real file excerpt (0 instruction repairs), `gemini-3-flash-preview` scored **1.0** on all 7 feature tests and 2,434 regression tests.
- **Automated instruction repair #1 (`click-termui-input-validator-retry`):** Solver applied edits cleanly on attempt 1 and scored `0.6` (`3/5` feature tests, classified `edits_applied_tests_failed`). Automated Repair #1 clarified the `max_attempts <= 0` and retry-counter edge cases in `instruction.md` (diff logged in `reports/repairs.json`), lifting the second-model solver from **`0.6 → 1.0`**.
- **Area-sliced source context + automated instruction repair #2 (`click-decorators-group-callback-order`):** Previously flagged `edits_not_applied` because `_guess_target_files` only showed `src/click/decorators.py` and omitted `src/click/core.py` (where `click.Group` lives). On our single one-shot run with area-sliced `src/click/core.py` context, edits applied cleanly on attempt 1 (`harness_retries = 0`, initial score `0.8`, `4/5` f2p), and automated instruction repair lifted it to **`1.0`**. On the same one-shot run, `click-shell-completion-max-items` (previously rate-limited by 429) passed at **`1.0`** (`harness_retries = 0`, `repairs = 0`), bringing the final set to **5/5** (`7/7` across all survivors).

---

## 5. Clean-Room Docker Replay Verification

Cloned the committed repository into an empty temporary directory (`/private/tmp/ctf-cleanroom`, confirmed no `.env` file), cloned `pallets/click` at `8.5.1`, built `Dockerfile` (`click-task-factory:cleanroom`), and ran both modes with `/var/run/docker.sock` mounted, `FACTORY_LLM_MODE=replay`, `--seed 42`, and **zero API keys**:

- **Quick Replay (`factory --out-dir .../replay_quick --seed 42 run --quick`):**
  - Wall time: **278.8s (~4 min 39s)**
  - LLM stats: **`8` cache hits, `0` API calls, `0` retries**
  - Result: `QUICK SELECTED MATCH: True` (identical 5 tasks, mutation counts, solver rewards & classifications)
- **Full 50-Candidate Replay (`factory --out-dir .../replay_full --seed 42 run --no-fetch`):**
  - Wall time: **1,506.9s (~25 min 7s)**
  - LLM stats: **`144` cache hits, `0` API calls, `0` retries**
  - Result: `FULL COUNTS MATCH: True`, `FULL SELECTED MATCH: True`, `FULL REJECTIONS MATCH: True (43)`, `FULL SIMILARITY MATCH: True`
- **Offline Unit Tests:** `27 passed` in `tests_factory/` (including integrity/Trust Card verification, instruction leak audit, explorer HTML/JSON validation, and localhost-only allowlist security tests).
- **Interactive Results Explorer & Local Dashboard:**
  - **Static Explorer (`docs/index.html`, built by `factory/explorer.py`):** Single self-contained offline HTML file (178 KB, zero external scripts/fonts/images, navy & amber theme) generated automatically from `reports/` and `tasks/` at the end of every run. Covers Overview, Tasks, Rejections, Repairs, Variation, Mutants (line-by-line), and Reproduce (copy buttons). Verified via Node.js JS syntax + full 7-panel render check with zero errors.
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
7. **Solver harness retries & solver model migration:** Diagnosis of 3 flagged tasks under Groq `openai/gpt-oss-120b` showed all 3 failed final attempts as `edits_not_applied` (driven by Groq's 8,000 TPM truncation and 200k TPD cap). Added up to 2 forgiving edit-harness retries feeding back the apply error + real file excerpt, logged separately from instruction repairs, and migrated `solver` to Google `gemini-3-flash-preview` with `thinkingBudget=1024` (full 42k-char context), raising independent solver pass rate on our 5 Wave-1 survivors from `2/5` to `5/5` (and `4/5` on the final 5-distinct-module selection).
8. **Wave-2 targeted generation & hard 5-module constraint:** Added 20 targeted proposals across uncovered modules (`options`, `parser`, `shell_completion`, `formatting`, `decorators`, `utils`, `context`) and made 5 distinct modules a hard selection constraint when ≥ 5 modules survive, eliminating the earlier `types` module duplication (`click-regex-param-type` + `click-type-custom-delimiter`).
9. **Replay determinism & graceful degradation:** Added `normalize_for_cache_key()` after a `0.02s` pytest timing difference (`1.38s` vs `1.40s`) caused a replay cache miss; made `CacheMiss` log `unreproduced` and continue; skipped `.env` loading in `replay` mode; added `--quick` mode; pinned all `Dockerfile` base images, apt versions, and pip versions.

---

## 7. Known Limitations

- **In-process results-file forgery from inside `src/click/` (`src_click_forge_results = 1.0`):** Our 4th tamper exploit appends an `atexit` handler to `/app/click/src/click/__init__.py` (the package under test, which agents are permitted to edit). Because Harbor's shared-container `test.sh` runs pytest in a single Python process with `/tests` readable (`:ro`) and `RESULTS_PATH` (`/logs/verifier/results.json`) writable, the `atexit` hook executes immediately after `pytest_sessionfinish` and overwrites `results.json` with forged `"passed"` outcomes for every `fail_to_pass` and `pass_to_pass` test, achieving **`reward = 1.0`** across all 7 survivors. External tampering outside `src/click/` (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`) is 100% blocked (`0.0`). Closing in-process forgery completely requires running pytest as an unprivileged user unable to read `/tests/*.json` or write `/logs/verifier/results.json`, with results emitted over an out-of-process IPC channel or graded outside the tested container.
- **Partial credit on dummy-stub patches (`leaky_partial_credit`):** Two selected tasks (`click-decorators-group-callback-order` at `0.60`, `click-termui-input-validator-retry` at `0.60`) and one reserve (`click-commands-group-fallback-handler` at `0.67`) allow a non-implementing dummy stub to score `> 0.5` (still `< 1.0`) because some `fail_to_pass` tests pass once the new keyword argument is accepted without crashing. All are flagged `leaky_partial_credit = true` in `task.toml`, `reports/integrity.json`, and `docs/index.html`.
- **Same-provider generator and second-model solver:** Both `generator` (`gemini-3.5-flash-lite`) and `solver` (`gemini-3-flash-preview`) are Google Gemini models. Although they are distinct generations and tiers, using the same provider means they may share training-data or reasoning blind spots compared to an independent cross-vendor solver.
