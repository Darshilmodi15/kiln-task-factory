# Click Task Factory (Innodata AI Hackathon — Track 1)

An automated, **validation-first** task factory pipeline that reads `pallets/click` at a verified release tag (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), generates realistic feature-development tasks in the **Harbor 0.25.x** package layout, puts every candidate through a 6-stage quality gauntlet, logs every rejection and automated repair, and selects the top 5 tasks.

No generated task was hand-edited. Every LLM call is content-addressed and cached under `cache/llm/`, so judges can reproduce the entire 30-candidate funnel and identical 5-task selection **completely offline with zero API keys** inside Docker.

---

## Quickstart: Offline No-Key Replay in Docker (Recommended for Judges)

Prerequisites: Docker running locally and a local clone of `pallets/click` at `./click` checked out at tag `8.5.1` (if not already present: `git clone https://github.com/pallets/click.git click && git -C click checkout 8.5.1`).

```bash
# 1. Build the factory container (includes Python 3.12, Docker CLI + Compose v2, Harbor 0.25.x)
docker build -t click-task-factory:latest .

# 2. Run the full 30-candidate pipeline offline (NO API keys) into a brand-new empty output folder
rm -rf replay_out && mkdir -p replay_out
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD" -w "$PWD" \
  -e FACTORY_LLM_MODE=replay \
  click-task-factory:latest \
  factory --out-dir "$PWD/replay_out" --seed 42 run --count 30 --select 5 --no-fetch
```

What this verifies automatically:
- `git describe --tags --exact-match cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` → `8.5.1`
- **100 cache hits, 0 API calls, 0 retries** (`FACTORY_LLM_MODE=replay` skips `.env` loading and forbids all network LLM requests)
- Exact official Harbor validation passes on every packaged task:
  - `harbor run -p <task_dir> -a nop -k 1 -o <out_dir> --no-delete -y` → `0.0`
  - `harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y` → `1.0`
- Identical counts, identical 5 selected tasks, identical mutant scores, identical 7 repair logs, identical 25 rejections, and identical similarity matrices written to `replay_out/reports/selection.json` and `replay_out/reports/report.html`.

---

## Local Setup (Without Docker Wrapper)

Requirements: Python 3.11+, `uv`, `git`, Docker Desktop/Engine, and Harbor `0.25.*`.

```bash
uv tool install "harbor==0.25.*"
uv sync --python 3.12
uv pip install pytest

# Run the 20 offline unit tests
.venv/bin/python -m pytest -q tests_factory

# Verify the exact base release tag
git -C click describe --tags --exact-match cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
```

### Live Mode (Using Your Own API Keys)

Copy `.env.example` to `.env` (never commit `.env`) or export keys in your shell:

```bash
export GEMINI_API_KEY=...
export GROQ_API_KEY=...

# Probe configured providers & save available model lists to reports/models.json
.venv/bin/factory models

# Run the full pipeline live (responses are cached under cache/llm/ automatically)
.venv/bin/factory run --count 30 --select 5
```

---

## Pipeline Overview & Quality Gauntlet

```text
pallets/click @ 8.5.1 (verified exact tag)
   │
   ▼  1. AST Module Map (factory/repo_map.py — excludes private modules & click.edit)
   ▼  2. Batched Feature Proposal + Synthesis + Packaging (factory/generator.py, package.py)
         - Enforces: no bug fixes, no network imports, no click.edit(), lazy stdlib imports
         - Measures tests/fail_to_pass.json & tests/pass_to_pass.json inside Docker
   │
   ▼  3. Quality Gauntlet (factory/gates.py — strict fail-fast order)
         Gate 1: nop_oracle   — official Harbor nop (0.0) & oracle (1.0) commands
         Gate 2: flake        — 3x identical nop & oracle runs
         Gate 3: mutation     — AST mutants strictly on patched lines (min 8 mutants, >= 0.70 killed)
         Gate 4: novelty      — semantic Click API overlap check + upstream HEAD fail_to_pass run
         Gate 5: name_audit   — every new public identifier used by fail_to_pass must appear in instruction.md
         Gate 6: spec_check   — independent 2nd model solves from instruction.md alone + automated
                                instruction-repair loop (up to 2 repairs, logged; failures flagged, not dropped)
   │
   ▼  4. Selection & Reporting (factory/diversity.py, similarity.py, report.py)
         - Ranks by: 1) spec_check pass & solver reward -> 2) killed mutants & score -> 3) diversity
         - Computes pairwise patch & instruction similarity matrices
         - Writes reports/selection.json, reports/rejections.json, reports/repairs.json, reports/report.html
```

---

## Verified Run Results (30 Candidates → 5 Selected)

- **Funnel:** `30` proposed → `13` packaged (`f2p`/`p2p` measured) → `13` passed `nop/oracle` → `13` passed 3× flake → `6` passed mutation (≥ 8 mutants, ≥ 0.70 score) → `5` passed semantic + upstream novelty → `5` passed static name audit → `5` selected (`2/5` solved at `1.0` by the independent solver, including `1` lifted from `0.0 → 1.0` by automated instruction repair).
- **Selected 5 Tasks:**

| Task | Module | Behavior Type | `f2p` | Mutants Killed | Independent Solver (`openai/gpt-oss-120b`) | Repairs |
|---|---|---|---:|---:|---|---:|
| `click-termui-input-validator-retry` | `termui` | `prompt-control` | 5 | **14/16 (0.88)** | **PASS (1.0)** | 1 (`0.0 → 1.0`) |
| `click-type-custom-delimiter` | `types` | `new-param-type` | 6 | **13/14 (0.93)** | **PASS (1.0)** | 0 |
| `click-regex-param-type` | `types` | `new-param-type` | 6 | **16/16 (1.00)** | Flagged for review (0.0) | 2 |
| `click-exceptions-json-formatter` | `exceptions` | `error-formatting` | 7 | **15/16 (0.94)** | Flagged for review (0.0) | 2 |
| `click-commands-group-fallback-handler` | `commands` | `command-dispatch-hook` | 6 | **10/12 (0.83)** | Flagged for review (0.0) | 2 |

- **Pairwise similarity across the 5 selected tasks:**
  - Patch similarity: max **0.174**, mean **0.098**
  - Instruction similarity: max **0.471**, mean **0.370**
- **Notable automated rejections (25 total, logged in `reports/rejections.json`):**
  - `click-runner-env-context` — rejected at `novelty` (semantic duplicate of existing `CliRunner(env=...)` at `src/click/testing.py:L317,L354,L362`).
  - `click-context-lifespan-hook` (`4 < 8`), `click-prompt-default-display-formatter` (`6 < 8`), `click-type-custom-sanitizer` (`2 < 8`), `click-parser-custom-flag-prefix` (`3 < 8`) — rejected at `mutation` for having too few mutants on patched lines.
  - `click-testing-stream-tee` (`6/16 = 0.38`), `click-types-unit-multiplier-type` (`7/16 = 0.44`), `click-utils-atomic-atom-file` (`10/16 = 0.62`) — rejected at `mutation` for scores below `0.70`.

---

## Repository Layout

```text
.
├── Dockerfile                  # Root container image (Python 3.12 + Docker CLI/Compose + Harbor 0.25.x)
├── config.toml                 # Repo pin, model roles, seed, gate thresholds (NO secrets)
├── pyproject.toml              # Package metadata & `factory` CLI entrypoint
├── factory/                    # Pipeline source code
│   ├── cli.py                  # CLI: run, generate, validate, revalidate, select, package, models
│   ├── config.py               # Config loader, --out-dir & seed support, replay-safe .env handling
│   ├── repo_map.py             # AST module mapper + git describe --tags --exact-match verifier
│   ├── generator.py            # Feature proposer, synthesizer, safety rules, auto-repair
│   ├── blocks.py               # Plain-text delimited block parser for LLM outputs
│   ├── package.py              # Harbor 5-part task writer + Docker f2p/p2p measurement
│   ├── harbor.py               # Official Harbor CLI wrapper + Docker-out-of-Docker path helper
│   ├── gates.py                # 6-gate validation gauntlet & repair loop orchestrator
│   ├── mutation.py             # AST mutation engine targeting patched lines (min 8 mutants)
│   ├── novelty.py              # Semantic Click API overlap check + upstream HEAD test runner
│   ├── audit.py                # Static fail_to_pass identifier audit + instruction repairer
│   ├── spec_check.py           # Independent second-model solver runner
│   ├── diversity.py            # Spec-first -> mutants -> diversity task selector
│   ├── similarity.py           # Pairwise patch & instruction similarity metrics
│   ├── report.py               # Self-contained static HTML report builder
│   └── templates/              # Dockerfile, solve.sh, test.sh, results_plugin.py, grade.py
├── tasks/                      # Generated Harbor task packages (5 selected + archived candidates)
├── cache/llm/                  # Content-addressed LLM response cache for offline replay
├── reports/                    # report.html, selection.json, rejections.json, repairs.json, models.json, gates/
├── tests_factory/              # 20 offline unit tests covering cache, grader, mutation, audit, novelty, ranking
├── TECHNICAL_REPORT.md         # Full architecture, model/tool declarations & evaluation analysis
└── README.md                   # This file
```

---

## Inspecting Individual Tasks with Harbor

Each selected task folder under `tasks/<task_id>/` is a standalone Harbor 0.25.x task package (`instruction.md`, `solution/reference.patch`, `solution/solve.sh`, `tests/`, `environment/Dockerfile`, `task.toml`):

```bash
harbor run -p tasks/click-termui-input-validator-retry -a nop    -k 1 -o jobs/check-nop    --no-delete -y
harbor run -p tasks/click-termui-input-validator-retry -a oracle -k 1 -o jobs/check-oracle --no-delete -y
```

Open [reports/report.html](reports/report.html) in any browser to inspect the full funnel, diversity matrix, similarity matrices, repair diffs, and rejection log.
