# Click Task Factory — Technical Report

**Track:** Innodata AI Hackathon — Track 1 (Coding Task Factory)  
**Target Repository:** `pallets/click`  
**Pinned Base Release:** `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, verified via `git describe --tags --exact-match`)  
**Upstream Reference Tested for Novelty:** `origin/main` at `08b803cf32ceb2ae6a772c62d5da42757a897d44`  
**Harbor Version:** `0.25.0` (`harbor==0.25.*`)  
**Manual Fixes Applied to Generated Tasks:** **None (0)** — every task and instruction repair was produced automatically by the pipeline and logged transparently.

---

## 1. Design Philosophy & Core Assumptions

Rather than trusting an LLM to write five tasks directly, the pipeline is built as a **validation-first task factory**:

1. **Over-generate, then filter ruthlessly.** The factory generates 30 candidate feature tasks across `pallets/click`'s public modules and subjects every candidate to six automated quality gates. Rejections are treated as primary validation evidence and preserved in `reports/rejections.json` and `reports/report.html`.
2. **Never trust the model to label tests.** `tests/fail_to_pass.json` and `tests/pass_to_pass.json` are never authored by an LLM or by hand; they are measured empirically inside a network-isolated Docker container (`--network none`) by running the entire Click test suite (`2,434` existing tests + new feature tests) before and after applying `solution/reference.patch`.
3. **Zero-secret offline reproducibility.** Because judges run submissions in a clean Docker environment without participant API keys, every LLM call is cached by a normalized SHA-256 hash of `(provider, model, sampling settings, system, prompt)` under `cache/llm/`. Setting `FACTORY_LLM_MODE=replay` skips `.env` loading, forbids network calls, and reproduces the identical 30-candidate funnel and 5-task selection from a brand-new empty output directory.
4. **Honest auditability over hand-polishing.** Three of the five selected tasks remain flagged by the independent second-model solver even after automated instruction repair; rather than hiding those flags or hand-editing tasks, we document the exact solver outcomes, repair diffs, and root causes below.

---

## 2. Declaration of Models, Tools, and Reused Components

Per hackathon rules, all models, APIs, frameworks, and tools used to design, build, and run the pipeline are declared below:

### Pipeline Runtime Models (Configured in `config.toml`)
| Role | Provider | Model | Parameters | Purpose |
|---|---|---|---|---|
| `generator` | Google Gemini API | `gemini-3.5-flash-lite` | `temperature=0.2`, `max_output_tokens=12000` | Feature proposal, task synthesis (`instruction.md`, edits, tests), and automated instruction repair |
| `solver` | Groq (`openai_compat`) | `openai/gpt-oss-120b` | `temperature=0.0`, `max_output_tokens=3200`, `reasoning_effort="low"` | Independent second-model spec-sufficiency check (different provider & model family from `generator`) |

*(During earlier model discovery logged in `reports/models.json`, `qwen/qwen3.8-27b`, `openai/gpt-oss-20b`, `gemini-4-hydrogen`, and `gemini-3.6-flash` were probed; `gemini-3.5-flash-lite` + `openai/gpt-oss-120b` were selected for reliability, context capacity, and provider independence.)*

### Engineering Tools & Frameworks
- **Harbor Framework `0.25.0`** (`harbor==0.25.*`) — sandboxed task evaluation (`nop` and `oracle` agents).
- **Docker Engine `29.9.3` / Docker CLI `27.5.1` + Compose v2 `2.33.0`** — container builds, network-isolated test execution (`--network none`), and Docker-out-of-Docker replay.
- **Python `3.12`**, **`pytest 8.4.1`**, **`uv 0.13.10`**, **`git`**, **`hatchling`** — pipeline implementation (stdlib-only HTTP/AST/TOML/JSON, zero third-party runtime SDK dependencies).
- **Coding Assistants Used During Development:** Claude Opus 5.5 and Gemini 4 Neon (via Antigravity IDE) assisted with pipeline code authoring, debugging, and documentation.

### Reused Components & Target Repo Setup
- **Target Repo:** `pallets/click` (BSD-3-Clause), pinned at exact release tag `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`). Verified programmatically via `git describe --tags --exact-match` before generation and selection.
- **Container Base:** `python:3.12-slim` with `git` and `less` (required by Click's 24 `test_echo_via_pager` tests). Baseline verification confirmed `2,434 passed, 0 failed` across 3 consecutive runs before building any task.
- **Harbor Verifier Mode:** `environment_mode = "shared"` under `[verifier]` in `task.toml`, per Harbor documentation for tasks whose verifier tests in-place repository modifications. `tests/test.sh` resets Click's own `tests/` directory (`git checkout <base_commit> -- tests`) before executing so a solver cannot modify regression tests.

---

## 3. Pipeline Architecture & Engineering Decisions

### 3.1 Repository Mapping & Static Scope Controls (`factory/repo_map.py`, `factory/generator.py`)
- Python's `ast` module scans `src/click/*.py`, splitting the ~3,800-line `core.py` into logical areas (`context`, `commands`, `options`) while excluding private/platform modules (`_winconsole.py`, `_compat.py`, `_utils.py`, `_textwrap.py`, `_termui_impl.py`) and explicitly excluding `click.edit` / `Editor`.
- Static filters reject any proposal or synthesized output mentioning bug/crash fixes, network modules (`urllib`, `requests`, `socket`, `http`), `click.edit()`, or edits outside `src/click/`.
- **Why plain-text delimited blocks instead of JSON (`factory/blocks.py`):** Early runs using JSON output for code synthesis failed frequently on triple-quoted Python docstrings and backslash escaping. Switching synthesis and solver outputs to plain-text markers (`===INSTRUCTION===`, `===EDIT: <file>===`, `<<<TARGET`, `===REPLACEMENT`, `>>>END_EDIT`, `===TESTS===`) with tolerance for git-conflict markers (`=======`, `>>>>>>> REPLACE`) eliminated JSON escaping failures.
- **Guaranteed-valid diffs:** Rather than asking LLMs to write unified diff line numbers, models output verbatim search-and-replace blocks. Python applies them to a clean git working copy at `base_commit` (with a deterministic trailing-whitespace line-sequence fallback) and runs `git diff` to produce `solution/reference.patch`.
- **Click lazy-import enforcement:** Click's `tests/test_imports.py::test_light_imports` forbids adding new top-level stdlib imports to `src/click/*.py`. Both generator and solver prompts explicitly enforce lazy imports inside functions/methods.

### 3.2 Automated Grading Formula (`factory/templates/tests/grade.py`)
Implements the exact Innodata Track 1 specification:
- Any test in `tests/pass_to_pass.json` fails → reward = **`0.0`**.
- All tests in `tests/fail_to_pass.json` pass (and all `pass_to_pass` pass) → reward = **`1.0`**.
- Partial feature pass (all `pass_to_pass` pass) → reward = `len(f2p_passed) / len(f2p)`.
- Test crash (missing `/logs/verifier/results.json`) → no `reward.txt` written (Harbor reports `null`).

### 3.3 The Six-Gate Quality Gauntlet (`factory/gates.py`)
Every packaged candidate passes through six sequential gates:

1. **`nop_oracle` (`factory/harbor.py`):** Runs verbatim:
   - `harbor run -p <task_dir> -a nop -k 1 -o <out_dir> --no-delete -y` (must score `0.0`)
   - `harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y` (must score `1.0`)
   Exact commands and `grade.json` outputs are recorded in `reports/gates/<task>.json`.
2. **`flake`:** Executes 3 repetitions each of `nop` and `oracle`; requires `[0.0, 0.0, 0.0]` and `[1.0, 1.0, 1.0]`.
3. **`mutation` (`factory/mutation.py`):** Parses unified diff hunks of `solution/reference.patch` to find the exact added/modified line numbers in `src/click/*.py`. Generates deterministic AST mutants **strictly on patched lines** (never mutating docstrings or type annotations) across 13 operators (`invert_if`, `flip_ifexp`, `flip_compare`, `flip_boolop`, `flip_unary`, `flip_bool`, `return_none`, `flip_arith`, `nudge_int`, `mutate_str`, `drop_raise`, `drop_stmt`, `flip_loop`). Enforces **both** `total_mutants >= 8` and `mutation_score >= 0.70` inside a network-disabled Docker container.
4. **`novelty` (`factory/novelty.py`):** Two-part check:
   - **Semantic API-overlap check:** Greps and AST-inspects Click's existing public API at `base_commit` (including `Context.call_on_close`, `Context.with_resource`, `CliRunner(env=...)` / `CliRunner.invoke(..., env=...)`, `click.open_file(..., atomic=True)`, `_AtomicFile`, and top-level symbol collisions) and rejects semantic duplicates with exact `file:line` evidence.
   - **Upstream test check:** Runs the task's `fail_to_pass` tests in a Docker image built at `origin/main` (`08b803cf32`, ahead of `8.5.1`). If any `fail_to_pass` test passes on upstream HEAD, the task is rejected.
5. **`name_audit` (`factory/audit.py`):** Diffs the base AST vs. patched AST to find every new public class, function, method, parameter, and `self.<attr>` introduced by `reference.patch` that is referenced in `fail_to_pass` tests, and verifies every identifier appears verbatim in `instruction.md`.
6. **`spec_check` + Automated Instruction-Repair Loop (`factory/spec_check.py`, `factory/audit.py`):**
   - Gives the independent `solver` (`openai/gpt-oss-120b`) **only** `instruction.md` and unmodified Click source files (never `reference.patch` or tests), applies its edits in Docker, and runs `tests/test.sh`.
   - If `name_audit` fails or `solver_reward < 1.0`, triggers up to `2` automated instruction repairs (`repair_instruction`), rewriting **only** `instruction.md`, saving the unified diff and before/after solver scores in `reports/repairs/<task>.json`, and re-running both `name_audit` and `spec_check`.
   - Tasks whose independent solver still scores `< 1.0` after repair are **flagged for review**, not auto-rejected, preserving full diagnostic transparency.

### 3.4 Selection Policy & Similarity Metrics (`factory/diversity.py`, `factory/similarity.py`)
Among tasks passing all hard gates (`nop_oracle`, `flake`, `mutation >= 8 mutants & >= 0.70`, `novelty`, `name_audit`), the exact combinatorial selector ranks `k = 5` subsets lexicographically by:
1. **Spec check success** (`spec_passed` count, then total `solver_reward`),
2. **Mutation strength** (total killed mutants, then sum of `mutation_score`),
3. **Diversity** (distinct `(module, behavior_type)` pairs, distinct modules, distinct behavior types),
4. Deterministic sorted `task_id` tie-breaker.

Pairwise **patch similarity** (`0.5 * token_jaccard + 0.5 * SequenceMatcher` on added patch lines) and **instruction similarity** (word-token cosine similarity on `instruction.md`) are computed across the selected set and embedded in `reports/selection.json` and `reports/report.html`.

---

## 4. Validation Evidence & Quantitative Results

### 4.1 Funnel Summary (30 Proposed → 5 Selected)
| Stage | Passed | Rejected at Stage | Highlights |
|---|---:|---:|---|
| Feature Proposal | 30 | 0 | 6 batched calls across 13 AST-mapped Click areas |
| Synthesis (`edits` → `git diff`) | 24 | 6 | Rejected verbatim edit mismatches / short spec |
| Packaging (`f2p`/`p2p` in Docker) | 13 | 11 | Rejected failing feature tests, `< 4` `f2p` tests, or broken regressions |
| Harbor `nop=0.0` & `oracle=1.0` | 13 | 0 | All 13 verified via official `--no-delete` Harbor commands |
| 3× Flake Check | 13 | 0 | 100% deterministic across 3× nop & 3× oracle runs |
| Mutation Gate (≥ 8 mutants, ≥ 0.70) | 6 | 7 | 4 rejected for `< 8` mutants (`2, 3, 4, 6`); 3 rejected for weak scores (`0.38, 0.44, 0.62`) |
| Novelty Gate (Semantic + Upstream) | 5 | 1 | `click-runner-env-context` dropped as semantic duplicate of `CliRunner(env=...)` (`src/click/testing.py:L317,L354,L362`); 0/30 `f2p` tests pass on upstream `08b803cf32` |
| Static Name Audit | 5 | 0 | 100% of new `fail_to_pass` identifiers present verbatim in `instruction.md` |
| Independent 2nd-Model Spec Check | 2 solved (3 flagged) | 0 | `click-termui-input-validator-retry` lifted **`0.0 → 1.0`** by Repair #1 |

*(Note: Two other semantic duplicates — `click-context-lifespan-hook` overlapping `Context.call_on_close`/`with_resource` and `click-utils-atomic-atom-file` overlapping `click.open_file(atomic=True)` — were already caught earlier by the stricter mutation gate at `4/8` mutants and `10/16 = 0.62`, respectively; unit tests in `tests_factory/test_pipeline.py` independently verify that the semantic novelty gate also rejects all three.)*

### 4.2 Selected 5 Tasks & Similarity Metrics
| Task | Module | Behavior Type | `f2p` | Mutants Killed | Name Audit | Solver (`gpt-oss-120b`) | Repairs |
|---|---|---|---:|---:|---|---|---:|
| `click-termui-input-validator-retry` | `termui` | `prompt-control` | 5 | 14/16 (**0.88**) | PASS (1 id) | **PASS (1.0)** | 1 (`0.0 → 1.0`) |
| `click-type-custom-delimiter` | `types` | `new-param-type` | 6 | 13/14 (**0.93**) | PASS (1 id) | **PASS (1.0)** | 0 |
| `click-regex-param-type` | `types` | `new-param-type` | 6 | 16/16 (**1.00**) | PASS (2 ids) | Flagged (0.0) | 2 |
| `click-exceptions-json-formatter` | `exceptions` | `error-formatting` | 7 | 15/16 (**0.94**) | PASS (1 id) | Flagged (0.0) | 2 |
| `click-commands-group-fallback-handler` | `commands` | `command-dispatch-hook` | 6 | 10/12 (**0.83**) | PASS (2 ids) | Flagged (0.0) | 2 |

- **Patch similarity (off-diagonal):** max = **0.1738**, mean = **0.0981** (confirms completely distinct implementations across all 5 tasks).
- **Instruction similarity (off-diagonal):** max = **0.4709**, mean = **0.3700** (reflects shared Click specification boilerplate while describing distinct APIs).
- **Module spread:** 4 distinct modules (`termui`, `types`, `exceptions`, `commands`) and 4 distinct behavior types; within `types`, `click-type-custom-delimiter` extends `Tuple` with a delimiter splitter while `click-regex-param-type` adds a new `Regexp` regex validator (pairwise patch similarity between them is low, `< 0.18`).

### 4.3 Honest Analysis of the 3 Flagged Tasks & Automated Repairs
All 7 automated instruction repairs are recorded in `reports/repairs.json`:
- **`click-termui-input-validator-retry` (Repair #1: `0.0 → 1.0`):** The original spec left minor `BadParameter` edge cases ambiguous; Repair #1 clarified the exact `max_attempts <= 0` and counter semantics, and the independent solver immediately achieved `1.0` on all 5 feature tests and 2,434 regression tests.
- **`click-regex-param-type`, `click-exceptions-json-formatter`, `click-commands-group-fallback-handler` (Flagged at `0.0`):** Inspection of solver logs shows the independent `openai/gpt-oss-120b` solver failed primarily due to **patch-editing/formatting friction** (`edit #1/#4 target not found verbatim` when editing large multi-hunk files or emitting malformed edit markers under Groq's 8,000 TPM budget), rather than missing public identifiers (all three passed the static name audit with 0 missing identifiers and achieved `0.83–1.00` mutation scores). Earlier, `qwen/qwen3.8-27b` had already solved `click-regex-param-type` at `1.0`. These three remain honestly flagged for human/judge inspection rather than hand-edited.

---

## 5. Deterministic Replay & Root Docker Verification

### Cache-Key Normalization
During the first empty-folder replay test inside Docker, attempt-2 self-repair prompts missed the cache solely because pytest's duration line varied by 0.02s (`in 1.38s` vs `in 1.40s`). Adding `normalize_for_cache_key()` in `factory/llm.py` (normalizing `in <TIME>s`, `/tmp/pytest-of-*`, and `0xADDR` before SHA-256 hashing) made cache keys 100% invariant across hosts and containers.

### Verified End-to-End Docker Socket Replay
Executed with the root `Dockerfile` (`click-task-factory:latest`), `/var/run/docker.sock` mounted, `FACTORY_LLM_MODE=replay` (no API keys, `.env` skipped), fixed `--seed 42`, into a brand-new empty directory `replay_out/`:

```text
llm stats: {'cache_hits': 100, 'api_calls': 0, 'retries': 0}
COUNTS MATCH: True {'total_candidates': 30, 'passed_hard_gates': 5, 'rejected': 25, 'selected': 5, ...}
SELECTED MATCH: True
  ('click-termui-input-validator-retry', 14, 16, 1.0, False, 1)
  ('click-type-custom-delimiter', 13, 14, 1.0, False, 0)
  ('click-regex-param-type', 16, 16, 0.0, True, 2)
  ('click-exceptions-json-formatter', 15, 16, 0.0, True, 2)
  ('click-commands-group-fallback-handler', 10, 12, 0.0, True, 2)
REJECTIONS MATCH: True 25
SIMILARITY MATCH: True
=== 100% IDENTICAL NO-KEY DOCKER REPLAY VERIFIED ===
```

All 20 offline unit tests (`tests_factory/`) also pass inside the container (`20 passed in 0.10s`).
