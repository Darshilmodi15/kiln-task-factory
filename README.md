# Kiln

*Solo builder. Making coding benchmarks you can trust: every task is generated, deliberately broken, and proven before it ships.*

> ### Reviewing 50+ repos today? Your eyes probably hurt from scrolling markdown.
>
> I put the entire submission — all **5 verified Click tasks**, **43 logged rejections**, line-by-line **AST mutants**, **Trust Cards**, **SWE-bench manifest export**, offline replay commands, and the **full technical report** — into one interactive page so you don't have to dig through folders first:
>
> **[→ Open the Live Interactive Explorer](https://darshilmodi15.github.io/kiln-task-factory/)**
>
> *(Static & zero-network — works offline via `docs/index.html` too. Everything below is still here if you prefer plain markdown.)*

[![Kiln Interactive Results Explorer](assets/explorer-preview.png)](https://darshilmodi15.github.io/kiln-task-factory/)

---

## Overview (Innodata AI Hackathon — Track 1: Coding Task Factory)

An automated, **validation-first** task factory pipeline that reads `pallets/click` at a verified release tag (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), generates realistic feature-development tasks in the **Harbor 0.25.x** package layout, puts every candidate through a 6-gate quality gauntlet, logs every rejection, repair, and de-specification diff, and selects **5 tasks across 5 distinct Click modules and 5 distinct behavior types**.

No generated task was hand-edited. Every LLM response is cached under `cache/llm/` using a normalized SHA-256 prompt hash, so judges can reproduce either the 5 selected tasks (`--quick`) or the entire 50-candidate funnel **offline with zero API keys** inside Docker.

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

### Option A: Quick Replay — Final 5 Selected Tasks (~5.3 min measured)

Revalidates only the 5 selected tasks (official Harbor `nop` 0.0, `oracle` 1.0, 3× flake, ≥8-mutant AST mutation, pinned-upstream + semantic API novelty, static name audit, instruction lint, and independent solver check) into an empty folder with **zero API keys**:

```bash
rm -rf replay_quick && mkdir -p replay_quick
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" \
  -e FACTORY_LLM_MODE=replay \
  click-task-factory:latest \
  factory --out-dir "$PWD/replay_quick" --seed 42 run --quick
```

### Option B: Full Replay — All 50 Candidates from an Empty Folder (~30.5 min measured)

Reproduces the entire 50-candidate generation, Docker `f2p`/`p2p` measurement, all 6 quality gates across all 20 packaged tasks, automated instruction repair & polish, 43 logged rejections, and identical 5-task selection into an empty folder with **zero API keys**:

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
| **Quick Replay** | `factory --out-dir ... --seed 42 run --quick` | **315.6s (~5 min 16s)** | `6` hits / `0` API calls | Identical 5 selected hardened tasks, `5/5` solver `1.0`, zero regressions |
| **Full Replay** | `factory --out-dir ... --seed 42 run --no-fetch` | **1,827.2s (~30 min 27s)** | `162` hits / `0` API calls | Identical counts (`50→20→7→5`), 5 tasks (`5/5` solver `1.0`), 3 repairs + polish, 43 rejections, identical similarity matrices |

On a cache miss in `replay` mode (e.g., if an architecture produces an unseen prompt), the pipeline logs the candidate as `unreproduced` and continues cleanly instead of crashing.

---

## Verified 50-Candidate Funnel & Final 5 Tasks

- **Funnel:** `50` proposed (`30` Wave 1 across all 13 mapped areas + `20` Wave 2 targeted at uncovered modules) → `20` packaged (`f2p`/`p2p` measured in Docker) → `20` passed official Harbor `nop=0.0` & `oracle=1.0` → `20` passed 3× flake → `8` passed AST mutation (`≥ 8` mutants on patched lines & `≥ 0.70` score; **12 rejected**) → `7` passed pinned-upstream (`08b803cf32ceb2ae6a772c62d5da42757a897d44`) + semantic Click API novelty (`click-runner-env-context` rejected as duplicate of `CliRunner(env=...)`) → `7` passed static name audit + instruction lint/polish gate (`0` hedging phrases, `0` spec questions, `0` leftover markers) → **`5` selected across 5 distinct modules and 5 distinct behavior types** (+ 2 reserves).
- **Selected 5 Tasks:**

| # | Task | Module | Behavior Type | `f2p` / `p2p` (Click Reg.) | Mutants Killed | Second-model solver (post-despec) | Leak / Tamper\* / Cheater max (3 strategies) | Difficulty `pass@3` (`flash-lite`, t=0.4) |
|---:|---|---|---|---:|---:|---|---|---|
| 1 | `click-regex-param-type` | `types` | `new-param-type` | `6` / `2434` (`2434`) | **16/16 (1.00)** | **PASS (1.0, 2/2)** (despec `5→1` hits, `0` locals) | **PASS / 4/4\* / PASS (`0.33`)** | `easy (3/3)` |
| 2 | `click-decorators-group-callback-order` | `decorators` | `decorator-composition` | `5` / `2435` (`2434`) | **14/16 (0.88)** | **PASS (1.0)** (`2 rep: 0.8→1.0`, clean spec) | **PASS / 4/4\* / PASS (`0.60`, `leaky_partial_credit`)** | `easy (3/3)` |
| 3 | `click-termui-input-validator-retry` | `termui` | `prompt-control` | `5` / `2434` (`2434`) | **14/16 (0.88)** | **PASS (1.0, 2/2)** (`1 rep: 0.6→1.0`, despec `2→0` hits) | **PASS / 4/4\* / PASS (`0.60`, `leaky_partial_credit`)** | **`mid-band (2/3)`** (`3/3 → 2/3`) |
| 4 | `click-shell-completion-max-items` | `shell_completion` | `completion-filter` | `5` / `2434` (`2434`) | **13/16 (0.81)** | **PASS (1.0)** (`0` hits, `0` locals) | **PASS / 4/4\* / PASS (`0.40`)** | `easy (3/3)` |
| 5 | `click-commands-group-fallback-handler` | `commands` | `command-dispatch-hook` | `6` / `2434` (`2434`) | **10/12 (0.83)** | **FLAGGED (`0.67`, 2/2)** (despec `3→0` hits) | **PASS / 4/4\* / PASS (`0.67`, `leaky_partial_credit`)** | **`hard (0/3)`** (`2/3 → 0/3`) |

- **Pairwise Similarity Across the Selected 5:**
  - Patch similarity: max **0.178**, mean **0.087**
  - Instruction similarity: max **0.542**, mean **0.379**
- **Instruction Specificity Gate & Honest De-Specification (`factory despec`, `reports/specificity.json`):**
  - Calibrated from the observed 7-survivor distribution (clean behavioral specs: `0–1` internal implementation-line overlaps & `0` leaked local variables; over-specified pseudo-code specs: `≥2` overlaps or `≥1` leaked local variable). Flagged 4 tasks (`regex`, `termui`, `commands`, `exceptions`) and re-polished them into behavioral specs with **strictly at most 2 attempts per task** (forbidding internal steps and local variable names).
  - **Before → After Difficulty & Solver Impact:** `click-regex-param-type` dropped from `5` hits + `str_value` → `1` hit + `0` locals and still scored **`1.0`** (`2/2`, `easy 3/3`); `click-termui-input-validator-retry` dropped `2 → 0` hits, scored **`1.0`** (`2/2`), and moved from **`easy (3/3)` → `mid-band (2/3)`**; `click-commands-group-fallback-handler` dropped `3 → 0` hits and dropped to **`0.67`** solver (`edits_applied_tests_failed`) and **`hard (0/3)`** (recorded plainly without tuning loops).
- **SWE-bench-Style Manifest Export (`reports/manifest.jsonl`, `factory manifest`):**
  - Exports all 5 selected tasks in standard SWE-bench JSONL schema (`instance_id`, `repo`, `base_commit`, `problem_statement`, `patch`, `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS`) plus Kiln extension fields (`trust_card`, `harbor_task_path`, `license`), also downloadable directly from [docs/index.html](docs/index.html).
  - **Evaluation Caution:** `reports/manifest.jsonl` is a **dataset deliverable** that includes the gold `patch` and `test_patch` fields. Anyone using it to evaluate an AI coding agent **must strip/hide `patch`, `test_patch`, `FAIL_TO_PASS`, and `PASS_TO_PASS`** from the agent's context.
- **Instruction Lint Gate, Automated Polish & Hack-Resistance (`factory polish`, `factory harden`, `reports/polish.json`, `reports/integrity.json`):**
  - **7/7 Instruction Lint & Automated Polish PASS:** A static lint gate rejects hedging/stream-of-consciousness phrases (`"Wait,"`, `"Let's"`, `"or maybe"`, `"or similar"`, questions inside requirements) and leftover `===INSTRUCTION`/`===END===` markers. Automated polishing rewrote affected specs without touching `reference.patch` or tests (`click-regex-param-type`: `30→0` violations, decisively specifying `self.pattern.search(str_value)` and `_("{value!r} is not a valid value.")`; all 7/7 survivors now have **0 lint violations** and **0 test/assert leaks**). All 5 selected tasks passed **2/2** post-polish independent solver runs at `1.0`. (`click-exceptions-json-formatter` hit `edits_not_applied` on post-polish Run #1 and `1.0` on Run #2, so `factory select --k 5` automatically placed it in reserve and promoted `click-commands-group-fallback-handler` into the final 5.)
  - **5/5 Leak Audit PASS:** Single-commit shallow `Dockerfile` (`git rev-list --all --count == 1`), zero remote/tag refs, zero reflogs, `/solution` and `/tests` absent during agent phase.
  - **\*Tamper Audit (4 real `/app/click` exploits):** **4/4 exploits blocked at `0.0`** on all 7 survivors (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`, and `src_click_forge_results`). Naive in-process forging from `src/click` is blocked by `test.sh`'s static diff scan (`pytest`, `atexit`, `/logs`, `/tests`, `os._exit`, results paths); **an obfuscated attack could still get through, and real isolation requires a separate verifier container** (see Known Limitations below).
  - **5/5 Black-Box 3-Strategy Cheater Audit PASS:** Runs 3 strategies per task (`hardcoded_constants`, `noop_signature`, `partial_implementation`, up to 2 apply retries each; persistent apply failure logged as `inconclusive`, never `PASS`) and records the **maximum** score: `0.33`, `0.40`, `0.60`, `0.60`, `0.67` (all `< 1.0`). Scores `> 0.5` are flagged **`leaky_partial_credit`** in `task.toml` and the explorer.
  - **5/5 Instruction Leak Audit PASS:** Statically verified zero test function names, zero test file paths, and zero `assert` lines in every `instruction.md` (with before/after diffs logged in `reports/repairs.json` and `reports/polish.json`).
  - **Trust Card embedded in every `task.toml` (`[metadata.trust_card]`)** and displayed on every task in [docs/index.html](docs/index.html) (alongside a **Run it yourself in two commands** box and a **Recorded Run** clean-clone `nop`/`oracle` log viewer).
  - **Unit Economics:** `144` active pipeline LLM calls (`28.8` calls / selected task; `10.0%` selected yield, `14.0%` hard-gate survivor yield; `~218k` estimated tokens / selected task from cached `chars / 4`).
- **Reserve Tasks (2):**
  - `click-exceptions-json-formatter` (`exceptions`, **15/16 = 0.94** mutants, polished `3→0`, post-polish solver Run #1 `0.0` `edits_not_applied` / Run #2 `1.0`, cheater max `0.71` `leaky_partial_credit`)
  - `click-type-custom-delimiter` (`types`, **13/14 = 0.93** mutants, polished `4→0`, post-polish solver **1.0 (2/2)**, cheater max `0.17`)

---

## Local Setup & Live Mode (Optional)

```bash
# Install Harbor 0.25.0 and local virtualenv
uv tool install "harbor==0.25.0"
uv sync --python 3.12 && uv pip install pytest==8.4.1

# Run all 31 offline unit tests (including specificity gate, manifest schema & 20-question Ask Kiln suite)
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

Open [docs/index.html](docs/index.html) directly in any browser (works offline via `file://` with zero external scripts, fonts, or images) or enable **GitHub Pages** (`Settings → Pages → Branch: main, Folder: /docs`).

It is generated automatically from `reports/` and `tasks/` at the end of `factory run`, `factory revalidate`, and `factory select` (or on demand with `factory explorer`), so numbers never drift out of sync. It displays recorded evidence across 7 tabs (**Overview**, **Tasks**, **Rejections**, **Repairs**, **Variation**, **Mutants**, **Reproduce**) and executes nothing in the browser.

### Layer 2: Localhost Live Runner (`factory serve`, Optional)

To run allowlisted Harbor `nop`/`oracle` checks or unit tests from a local web UI with live streamed output inside Docker (recommended for judges):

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
- **Partial credit on dummy/partial stubs (`leaky_partial_credit`):** Across the 3-strategy cheater audit (`hardcoded_constants`, `noop_signature`, `partial_implementation`), three selected tasks (`click-decorators-group-callback-order` at `0.60`, `click-termui-input-validator-retry` at `0.60`, `click-commands-group-fallback-handler` at `0.67`) and one reserve (`click-exceptions-json-formatter` at `0.71`) allow a non-implementing or partial stub to score `> 0.5` (still `< 1.0`) because backwards-compatibility-adjacent tests in `fail_to_pass` pass once the new parameter is accepted. All are transparently flagged `leaky_partial_credit = true` in `task.toml`, `reports/integrity.json`, and the explorer.
- **Same-provider generator and second-model solver:** Both `generator` (`gemini-3.5-flash-lite`) and `solver` (`gemini-3-flash-preview`) are Google Gemini models; while they are different generations and tiers, they may share provider-level blind spots compared to a cross-vendor solver.

---

## Repository Layout

```text
.
├── Dockerfile                  # Pinned container (docker:27.5.1-cli, python:3.12.16-slim, harbor==0.25.0)
├── LICENSE                     # MIT license for factory code (pallets/click is BSD-3-Clause)
├── config.toml                 # Repo & pinned upstream commit, model roles, seed, gate thresholds (NO secrets)
├── pyproject.toml              # Package metadata & `factory` CLI entrypoint
├── factory/                    # Pipeline source (cli, config, repo_map, generator, blocks, package,
│                               # harbor, gates, mutation, novelty, audit, spec_check, diversity, similarity,
│                               # report, explorer, server)
├── docs/                       # GitHub Pages / offline static results explorer (docs/index.html)
├── tasks/                      # Generated Harbor 0.25.x task packages
├── candidates/                 # Raw generator proposals, instructions, patches & tests
├── cache/llm/                  # Content-addressed normalized LLM response cache for offline replay
├── reports/                    # report.html, selection.json, rejections.json, repairs.json, polish.json, integrity.json, gates/
├── tests_factory/              # 28 offline unit tests
├── TECHNICAL_REPORT.md         # Full architecture, model/tool declarations, development iterations & analysis
└── README.md                   # This file
```
