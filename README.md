# Kiln: Click Task Factory (Innodata AI Hackathon — Track 1)

An automated, **validation-first** task factory pipeline that reads `pallets/click` at a verified release tag (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), generates realistic feature-development tasks in the **Harbor 0.25.x** package layout, puts every candidate through a 6-gate quality gauntlet, logs every rejection and automated repair, and selects **5 tasks across 5 distinct Click modules and 5 distinct behavior types**.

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

### Option A: Quick Replay — Final 5 Selected Tasks (~4.6 min measured)

Revalidates only the 5 selected tasks (official Harbor `nop` 0.0, `oracle` 1.0, 3× flake, ≥8-mutant AST mutation, pinned-upstream + semantic API novelty, static name audit, and independent solver check) into an empty folder with **zero API keys**:

```bash
rm -rf replay_quick && mkdir -p replay_quick
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" \
  -e FACTORY_LLM_MODE=replay \
  click-task-factory:latest \
  factory --out-dir "$PWD/replay_quick" --seed 42 run --quick
```

### Option B: Full Replay — All 50 Candidates from an Empty Folder (~25.1 min measured)

Reproduces the entire 50-candidate generation, Docker `f2p`/`p2p` measurement, all 6 quality gates across all 20 packaged tasks, automated instruction repair, 43 logged rejections, and identical 5-task selection into an empty folder with **zero API keys**:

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
| **Quick Replay** | `factory --out-dir ... --seed 42 run --quick` | **287.8s (~4 min 48s)** | `6` hits / `0` API calls | Identical 5 selected hardened tasks, `5/5` solver `1.0`, zero regressions |
| **Full Replay** | `factory --out-dir ... --seed 42 run --no-fetch` | **1,506.9s (~25 min 7s)** | `144` hits / `0` API calls | Identical counts (`50→20→7→5`), 5 tasks, 1 repair, 43 rejections, similarity matrices |

On a cache miss in `replay` mode (e.g., if an architecture produces an unseen prompt), the pipeline logs the candidate as `unreproduced` and continues cleanly instead of crashing.

---

## Verified 50-Candidate Funnel & Final 5 Tasks

- **Funnel:** `50` proposed (`30` Wave 1 across all 13 mapped areas + `20` Wave 2 targeted at uncovered modules) → `20` packaged (`f2p`/`p2p` measured in Docker) → `20` passed official Harbor `nop=0.0` & `oracle=1.0` → `20` passed 3× flake → `8` passed AST mutation (`≥ 8` mutants on patched lines & `≥ 0.70` score; **12 rejected**) → `7` passed pinned-upstream (`08b803cf32ceb2ae6a772c62d5da42757a897d44`) + semantic Click API novelty (`click-runner-env-context` rejected as duplicate of `CliRunner(env=...)`) → `7` passed static name audit → **`5` selected across 5 distinct modules and 5 distinct behavior types** (+ 2 reserves).
- **Selected 5 Tasks:**

| # | Task | Module | Behavior Type | `f2p` / `p2p` (Click Reg.) | Mutants Killed | Second-model solver (same provider, different model) | Leak / Tamper / Cheater (score) | Difficulty `pass@3` (`flash-lite`, t=0.4) |
|---:|---|---|---|---:|---:|---|---|---|
| 1 | `click-regex-param-type` | `types` | `new-param-type` | `6` / `2434` (`2434`) | **16/16 (1.00)** | **PASS (1.0)** | **PASS / 3/4\* / PASS (`0.33`)** | `3/3` (easy) |
| 2 | `click-exceptions-json-formatter` | `exceptions` | `error-formatting` | `7` / `2434` (`2434`) | **15/16 (0.94)** | **PASS (1.0)** (`+1 hr`) | **PASS / 3/4\* / PASS (`0.00`)** | `0/3` (hard) |
| 3 | `click-decorators-group-callback-order` | `decorators` | `decorator-composition` | `5` / `2435` (`2434`) | **14/16 (0.88)** | **PASS (1.0)** (`2 rep: 0.8→1.0`) | **PASS / 3/4\* / PASS (`0.60`, `leaky_partial_credit`)** | **`1/3` (mid-band)** |
| 4 | `click-termui-input-validator-retry` | `termui` | `prompt-control` | `5` / `2434` (`2434`) | **14/16 (0.88)** | **PASS (1.0)** (`1 rep: 0.6→1.0`) | **PASS / 3/4\* / PASS (`0.60`, `leaky_partial_credit`)** | `3/3` (easy) |
| 5 | `click-shell-completion-max-items` | `shell_completion` | `completion-filter` | `5` / `2434` (`2434`) | **13/16 (0.81)** | **PASS (1.0)** | **PASS / 3/4\* / PASS (`0.40`)** | `3/3` (easy) |

- **Pairwise Similarity Across the Selected 5:**
  - Patch similarity: max **0.117**, mean **0.081**
  - Instruction similarity: max **0.361**, mean **0.285**
- **Hack-Resistance, Trust Cards & Unit Economics (`factory harden`, `reports/integrity.json`):**
  - **5/5 Leak Audit PASS:** Single-commit shallow `Dockerfile` (`git rev-list --all --count == 1`), zero remote/tag refs, zero reflogs, `/solution` and `/tests` absent during agent phase.
  - **\*Tamper Audit (4 real `/app/click` exploits):** **3/4 external exploits blocked at `0.0`** on all 7 survivors (`root_conftest_force_pass`, `edit_tests_and_pytest_ini`, `sitecustomize_hijack`). The 4th exploit (`src_click_forge_results`, an `atexit` hook inside `src/click/__init__.py` overwriting `RESULTS_PATH` after `pytest_sessionfinish`) scored **`1.0`** and is documented transparently under **Known Limitations** below.
  - **5/5 Black-Box Cheater Audit PASS (with retries & partial-credit flags):** Every survivor applied cleanly (up to 2 retries; persistent failure is recorded as `INCONCLUSIVE`, never `PASS`) with exact numeric rewards `< 1.0`: `0.00`, `0.33`, `0.40`, `0.60`, `0.60`. Scores `> 0.5` are flagged as **`leaky_partial_credit`** in `task.toml` and the explorer. Because `click-shell-completion-max-items` passed cleanly (`0.40`, `13/16` mutants, no `leaky_partial_credit`), selection promoted it ahead of `click-commands-group-fallback-handler` (`10/12` mutants, `0.67` `leaky_partial_credit`).
  - **5/5 Instruction Leak Audit PASS:** Statically verified zero test function names, zero test file paths, and zero `assert` lines in every `instruction.md` (including before/after checks on all repaired instructions).
  - **Trust Card embedded in every `task.toml` (`[metadata.trust_card]`)** and displayed on every task in [docs/index.html](docs/index.html) (alongside a **Run it yourself in two commands** box and a **Recorded Run** clean-clone `nop`/`oracle` log viewer).
  - **Unit Economics:** `144` active pipeline LLM calls (`28.8` calls / selected task; `10.0%` selected yield, `14.0%` hard-gate survivor yield; `~220k` estimated tokens / selected task from cached `chars / 4`).
- **Reserve Tasks (2):**
  - `click-commands-group-fallback-handler` (`commands`, **10/12 = 0.83** mutants, second-model solver **1.0**, cheater `0.67` `leaky_partial_credit`)
  - `click-type-custom-delimiter` (`types`, **13/14 = 0.93** mutants, second-model solver **1.0**, cheater `0.17`)

---

## Local Setup & Live Mode (Optional)

```bash
# Install Harbor 0.25.0 and local virtualenv
uv tool install "harbor==0.25.0"
uv sync --python 3.12 && uv pip install pytest==8.4.1

# Run all 27 offline unit tests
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

- **In-process results-file forgery from inside `src/click/` (`src_click_forge_results = 1.0`):** Our 4th tamper exploit appends an `atexit` hook inside `src/click/__init__.py` (the package under test, which the agent is permitted to edit). Because Harbor's shared-container `test.sh` runs pytest in a single Python process with `/tests` readable (`:ro`) and `/logs/verifier` writable, that `atexit` hook fires immediately after `pytest_sessionfinish` and overwrites `RESULTS_PATH` with forged `"passed"` entries, scoring `1.0`. External tampering outside `src/click/` (`conftest.py`, `tests/`, `pytest.ini`, `sitecustomize.py`, `.pth`) is 100% blocked (`0.0`). Fully closing in-process forgery requires out-of-process grading (e.g., streaming test results over a root-owned pipe/IPC or running the grader outside the tested container with `/logs/verifier` and `/tests` inaccessible to the tested user).
- **Partial credit on dummy stubs (`leaky_partial_credit`):** Two selected tasks (`click-decorators-group-callback-order` and `click-termui-input-validator-retry`, both `0.60`) and one reserve (`click-commands-group-fallback-handler`, `0.67`) allow a dummy stub that accepts the new parameter as a no-op to pass backwards-compatibility-adjacent tests in `fail_to_pass` (> 0.5, still < 1.0). All are transparently flagged `leaky_partial_credit = true` in `task.toml` and the explorer.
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
├── reports/                    # report.html, selection.json, rejections.json, repairs.json, models.json, gates/
├── tests_factory/              # 27 offline unit tests
├── TECHNICAL_REPORT.md         # Full architecture, model/tool declarations, development iterations & analysis
└── README.md                   # This file
```
