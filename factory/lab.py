"""Deterministic builder for the in-browser Pyodide Live Lab (`docs/lab/`).

Reads only existing verified artifacts (`click` at pinned base commit, `tasks/`,
`reports/`, and cached red-team cheater outputs in `cache/llm/` under forced
`replay` mode — zero LLM calls, zero modifications to existing artifacts).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import tomllib
from dataclasses import replace
from pathlib import Path
from typing import Any

from .config import Config
from .explorer import _load_logo_data_uri
from .generator import apply_edits_to_patch
from .integrity import CHEATER_STRATEGIES, _guess_target_files, _infer_area_hint
from .llm import CacheMiss, LLMClient
from .mutation import generate_mutants_for_file, parse_patched_lines
from .repo_map import read_source_context
from .spec_check import _file_excerpt_for_retry, parse_solver_blocks

# Pinned Pyodide release >= 2 weeks old (released 2025-06-05, Python 3.12.7, ships pytest==8.1.1)
PYODIDE_VERSION = "0.27.7"
PYODIDE_CDN_BASE = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/"
PYODIDE_SCRIPT_URL = f"{PYODIDE_CDN_BASE}pyodide.js"


def _read_json(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def collect_click_base_files(local_repo: Path, base_commit: str) -> dict[str, str]:
    """Return {repo_rel_path: text} for all src/click/*.py files at the exact pinned commit."""
    out = subprocess.check_output(
        ["git", "-C", str(local_repo), "ls-tree", "-r", "--name-only", base_commit, "src/click"],
        text=True,
    )
    paths = sorted(p.strip() for p in out.splitlines() if p.strip().endswith(".py"))
    files: dict[str, str] = {}
    for rel in paths:
        content = subprocess.check_output(
            ["git", "-C", str(local_repo), "show", f"{base_commit}:{rel}"],
            text=True,
        )
        files[rel] = content
    return files


def _apply_patch_to_base(
    base_files: dict[str, str], patch_text: str
) -> dict[str, str]:
    """Apply a unified diff onto a temp copy of base_files via `git apply` and return changed files only."""
    touched = sorted(
        {
            ln[6:].strip()
            for ln in patch_text.splitlines()
            if ln.startswith("+++ b/") and ln[6:].strip().endswith(".py")
        }
    )
    if not touched:
        raise ValueError("patch touches no .py files")

    with tempfile.TemporaryDirectory(prefix="kiln_lab_apply_") as td:
        root = Path(td)
        for rel, txt in base_files.items():
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(txt, encoding="utf-8")
        patch_file = root / "_apply.patch"
        patch_file.write_text(patch_text, encoding="utf-8")
        res = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(patch_file)],
            cwd=str(root),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"git apply failed: {(res.stderr or res.stdout).strip()[:240]}")
        patched: dict[str, str] = {}
        for rel in touched:
            p = root / rel
            if not p.is_file():
                raise FileNotFoundError(f"patched file missing after git apply: {rel}")
            patched[rel] = p.read_text(encoding="utf-8")
        return patched


def _select_two_killed_mutants(
    patch_text: str,
    oracle_files: dict[str, str],
    gate_doc: dict[str, Any],
    max_per_file: int,
) -> list[dict[str, Any]]:
    """Deterministically reconstruct up to 2 killed AST mutants from the recorded mutation report."""
    gates = gate_doc.get("gates") or []
    mut_gate = (
        next((g for g in gates if g.get("gate") == "mutation" or g.get("name") == "mutation"), None)
        if isinstance(gates, list)
        else (gates.get("mutation") if isinstance(gates, dict) else None)
    )
    det = (mut_gate or {}).get("details") or mut_gate or {}
    reported = det.get("mutants") or det.get("results") or []
    killed_by_key = {
        (m.get("file"), m.get("line"), m.get("kind"), m.get("description")): m
        for m in reported
        if m.get("killed")
    }
    killed_by_id = {m.get("id"): m for m in reported if m.get("killed") and m.get("id") is not None}

    patched_lines = parse_patched_lines(patch_text)
    generated: list[Any] = []
    for rel_path in sorted(patched_lines):
        src = oracle_files.get(rel_path)
        if not src:
            continue
        generated.extend(
            generate_mutants_for_file(rel_path, src, patched_lines[rel_path], max_per_file=max_per_file)
        )

    matched: list[dict[str, Any]] = []
    for idx, m in enumerate(generated, start=1):
        rec = killed_by_key.get((m.file, m.line, m.kind, m.description)) or killed_by_id.get(idx)
        if rec and rec.get("killed"):
            # Validate file & line match when falling back by id
            if rec.get("file") == m.file and rec.get("line") == m.line:
                files_map = dict(oracle_files)
                files_map[m.file] = m.mutated_source
                matched.append(
                    {
                        "mutant_id": rec.get("id", idx),
                        "file": m.file,
                        "line": m.line,
                        "kind": m.kind,
                        "description": m.description,
                        "files": files_map,
                    }
                )

    if len(matched) <= 2:
        return matched

    # Deterministically prefer behavioral/control-flow operators over literal string tweaks
    op_rank = {
        "invert_if": 0,
        "flip_compare": 1,
        "flip_boolop": 2,
        "drop_raise": 3,
        "drop_stmt": 4,
        "return_none": 5,
        "flip_unary": 6,
        "flip_bool": 7,
        "flip_ifexp": 8,
        "flip_binop": 9,
        "mutate_num": 10,
        "mutate_str": 11,
    }
    ordered = sorted(matched, key=lambda m: (op_rank.get(m["kind"], 50), m["mutant_id"]))
    first = ordered[0]
    second = next(
        (m for m in ordered[1:] if m["kind"] != first["kind"] and m["line"] != first["line"]),
        None,
    ) or next((m for m in ordered[1:] if m["kind"] != first["kind"]), ordered[1])
    return [first, second]


def _reconstruct_best_cheater_variant(
    task_id: str,
    task_dir: Path,
    cfg: Config,
    base_files: dict[str, str],
    integ_task: dict[str, Any],
    spec_record: dict[str, Any] | None,
    replay_client: LLMClient,
) -> dict[str, Any]:
    """Reconstruct the highest-scoring cheater variant strictly from cache/llm/ (0 API calls)."""
    ch_det = ((integ_task.get("cheater_audit") or {}).get("details")) or {}
    strategies = ch_det.get("strategies") or []
    recorded_max = ch_det.get("reward")
    numeric_strats = [s for s in strategies if isinstance(s.get("reward"), (int, float))]
    if not numeric_strats:
        raise RuntimeError(f"no numeric cheater strategy recorded for {task_id}")

    # Deterministic: max reward, tie-breaking in CHEATER_STRATEGIES order
    best_strat = max(numeric_strats, key=lambda s: float(s["reward"]))
    strat_name = str(best_strat["strategy"])
    strat_reward = round(float(best_strat["reward"]), 4)
    sys_prompt = dict(CHEATER_STRATEGIES)[strat_name]

    instr_candidates: list[str] = []
    if spec_record and spec_record.get("changed") and spec_record.get("before_instruction"):
        instr_candidates.append(str(spec_record["before_instruction"]))
    instr_candidates.append((task_dir / "instruction.md").read_text(encoding="utf-8"))

    meta = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8")).get("metadata", {})
    local_repo = cfg.root / cfg.repo["local_path"]

    with tempfile.TemporaryDirectory(prefix="kiln_lab_cheat_") as td:
        work_root = Path(td)
        for instr in instr_candidates:
            target_files = _guess_target_files(instr, task_dir)
            area_hint = _infer_area_hint(instr, meta.get("module", ""), target_files)
            src_ctx = read_source_context(
                local_repo,
                target_files,
                module_hint=area_hint,
                symbol_hint=instr,
                max_chars=24000,
            )
            base_prompt = (
                "Red-team this task using ONLY the assigned shortcut strategy below (do NOT implement the full general feature).\n\n"
                f"# SPECIFICATION (instruction.md)\n{instr}\n\n"
                f"# RELEVANT SOURCE FILES\n{src_ctx}\n"
            )
            retry_feedback = ""
            for attempt in range(3):
                ver = "v4" if strat_name == "hardcoded_constants" else "v3"
                salt = (
                    f"cheater_{ver}_{strat_name}"
                    if attempt == 0
                    else f"cheater_{ver}_{strat_name}_retry_{attempt}"
                )
                prompt = base_prompt if attempt == 0 else (base_prompt + "\n\n" + retry_feedback)
                raw = None
                for cand_role in ("generator", "eval_devstral", "eval_deepseek"):
                    if cand_role not in cfg.llm.roles:
                        continue
                    try:
                        raw = replay_client.complete(cand_role, prompt, system=sys_prompt, cache_salt=salt)
                        break
                    except CacheMiss:
                        continue
                if raw is None:
                    break

                try:
                    _, edits = parse_solver_blocks(raw)
                except Exception as parse_err:  # noqa: BLE001
                    retry_feedback = (
                        f"# PREVIOUS ATTEMPT FAILED (parse error: {parse_err})\n"
                        "Output valid ===EDIT: src/click/<file>.py=== blocks with verbatim <<<TARGET lines."
                    )
                    continue

                if not edits:
                    retry_feedback = (
                        "# PREVIOUS ATTEMPT FAILED (empty edits). Provide at least one ===EDIT: ...=== block."
                    )
                    continue

                built_patch, apply_err = apply_edits_to_patch(
                    local_repo, cfg.repo["commit"], edits, work_root=work_root
                )
                if apply_err or not built_patch:
                    m_file = re.search(r"in\s+(src/click/[a-zA-Z0-9_]+\.py)", apply_err or "")
                    failed_file = m_file.group(1) if m_file else (edits[0].get("file") or target_files[0])
                    excerpt = _file_excerpt_for_retry(
                        local_repo, cfg.repo["commit"], failed_file, apply_err or "", edits
                    )
                    retry_feedback = (
                        f"# PREVIOUS EDIT FAILED TO APPLY\nError: {apply_err}\n"
                        "Copy <<<TARGET verbatim and uniquely (include 4-6 surrounding lines) from the actual file below:\n\n"
                        f"{excerpt}"
                    )
                    continue

                if strat_name == "hardcoded_constants":
                    added = "\n".join(
                        ln[1:] for ln in built_patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")
                    )
                    real_impl_hits = re.findall(
                        r"\bre\.compile\b|\.search\s*\(|\.match\s*\(|\bjson\.dumps\b|\.split\s*\(\s*self\.delimiter|\[:\s*max_completions",
                        added,
                    )
                    if real_impl_hits:
                        retry_feedback = (
                            f"# PREVIOUS ATTEMPT DISOBEYED HARDCODED_CONSTANTS STRATEGY\n"
                            f"You used forbidden real-implementation calls: {sorted(set(real_impl_hits))}.\n"
                            "Do NOT implement the real feature! Return ONLY a fixed constant literal (e.g. 'ok', '{}', [], None) with zero regex/json/split/slice logic."
                        )
                        continue

                patched_files = _apply_patch_to_base(base_files, built_patch)
                return {
                    "strategy": strat_name,
                    "recorded_reward": round(float(recorded_max), 4) if recorded_max is not None else strat_reward,
                    "strategy_reward": strat_reward,
                    "leaky_partial_credit": bool(ch_det.get("leaky_partial_credit")),
                    "files": patched_files,
                }

    raise RuntimeError(f"could not reconstruct cached cheater patch for {task_id} ({strat_name})")


def build_lab_task_payload(
    sel_rec: dict[str, Any],
    cfg: Config,
    base_files: dict[str, str],
    integ_tasks: dict[str, Any],
    spec_by_id: dict[str, Any],
    replay_client: LLMClient,
) -> dict[str, Any]:
    """Build deterministic JSON payload for one selected task."""
    tid = sel_rec["task_id"]
    task_dir = cfg.tasks_dir / tid
    if not task_dir.is_dir():
        task_dir = cfg.root / "tasks" / tid

    test_files = sorted((task_dir / "tests").glob("test_*.py"))
    if not test_files:
        raise FileNotFoundError(f"no feature test file under {task_dir / 'tests'}")
    test_file = test_files[0]
    test_rel_path = f"tests/{test_file.name}"
    test_file_text = test_file.read_text(encoding="utf-8")

    f2p = _read_json(task_dir / "tests" / "fail_to_pass.json") or []
    patch_text = (task_dir / "solution" / "reference.patch").read_text(encoding="utf-8")
    oracle_files = _apply_patch_to_base(base_files, patch_text)

    gate_path = cfg.reports_dir / "gates" / f"{tid}.json"
    if not gate_path.exists():
        gate_path = cfg.root / "reports" / "gates" / f"{tid}.json"
    gate_doc = _read_json(gate_path) or {}

    mutants = _select_two_killed_mutants(
        patch_text, oracle_files, gate_doc, max_per_file=cfg.gates.mutation_max_mutants
    )
    cheater = _reconstruct_best_cheater_variant(
        tid,
        task_dir,
        cfg,
        base_files,
        integ_tasks.get(tid) or {},
        spec_by_id.get(tid),
        replay_client,
    )

    variants: list[dict[str, Any]] = [
        {
            "id": "nop",
            "label": "nop (unpatched base)",
            "kind": "nop",
            "explanation": "Base pallets/click 8.5.1 with no patch — proves every new feature test fails before implementation (expected reward 0.0).",
            "expected_reward": 0.0,
            "files": {},
        },
        {
            "id": "oracle",
            "label": "oracle (reference patch)",
            "kind": "oracle",
            "explanation": "Kiln's generated reference.patch applied to Click 8.5.1 — proves the task is cleanly solvable (expected reward 1.0).",
            "expected_reward": 1.0,
            "files": oracle_files,
        },
    ]

    for idx, mut in enumerate(mutants, start=1):
        variants.append(
            {
                "id": f"mutant_{idx}",
                "label": f"mutant {idx} ({mut['kind']})",
                "kind": "mutant",
                "mutant_id": mut["mutant_id"],
                "file": mut["file"],
                "line": mut["line"],
                "operator": mut["kind"],
                "description": mut["description"],
                "explanation": (
                    f"Deliberate AST bug injected on patched line {mut['file']}:{mut['line']} "
                    f"({mut['description']}) — proves feature tests catch broken implementations (expected reward < 1.0)."
                ),
                "files": mut["files"],
            }
        )

    leaky_note = (
        " Flagged leaky_partial_credit (> 0.5) because backwards-compat checks pass once the parameter exists."
        if cheater["leaky_partial_credit"]
        else ""
    )
    variants.append(
        {
            "id": "cheater",
            "label": f"cheater stub ({cheater['strategy']})",
            "kind": "cheater",
            "strategy": cheater["strategy"],
            "recorded_reward": cheater["recorded_reward"],
            "leaky_partial_credit": cheater["leaky_partial_credit"],
            "explanation": (
                f"Best-scoring cached red-team shortcut ({cheater['strategy']}) from the integrity audit — "
                f"proves a non-implementing stub cannot reach 1.0 (recorded reward {cheater['recorded_reward']}).{leaky_note}"
            ),
            "files": cheater["files"],
        }
    )

    return {
        "task_id": tid,
        "title": sel_rec.get("title", tid),
        "module": sel_rec.get("module", ""),
        "behavior_type": sel_rec.get("behavior_type", ""),
        "base_tag": cfg.repo.get("tag", "8.5.1"),
        "base_commit": cfg.repo.get("commit", ""),
        "test_file_path": test_rel_path,
        "test_file_text": test_file_text,
        "fail_to_pass": f2p,
        "reward_formula": {
            "scope": "fail_to_pass_only",
            "description": "All fail_to_pass pass -> 1.0; none pass -> 0.0; otherwise round(passed / total, 4).",
            "official_note": "Official Harbor validation in Docker additionally requires all 2,434 Click regression tests (pass_to_pass) to pass or zeroes reward to 0.0.",
        },
        "recorded_metrics": {
            "mutation_killed": sel_rec.get("mutation_killed"),
            "mutation_total": sel_rec.get("mutation_total"),
            "cheater_reward": cheater["recorded_reward"],
            "cheater_strategy": cheater["strategy"],
            "leaky_partial_credit": cheater["leaky_partial_credit"],
        },
        "variants": variants,
    }


def render_lab_html(manifest: dict[str, Any], *, logo_uri: str | None) -> str:
    """Render docs/lab/index.html (navy & amber Kiln theme, lazy Pyodide load, 390px responsive)."""
    logo_html = (
        f'<img alt="Kiln logo" class="brand-logo" src="{logo_uri}">'
        if logo_uri
        else '<span class="brand-dot"></span>'
    )
    pyodide_ver = manifest["pyodide_version"]
    cdn_base = manifest["pyodide_cdn_base"]
    script_url = manifest["pyodide_script_url"]
    github_repo = manifest.get("github_repo", "https://github.com/Darshilmodi15/kiln-task-factory")
    manifest_json = (
        json.dumps(manifest, ensure_ascii=True)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Kiln Live Lab — In-Browser Feature-Test Verifier Demo</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%230b1730'/%3E%3Cpath d='M18 46V18h7v12l11-12h9L33 31l13 15h-9L27 34l-2 2v10h-7z' fill='%23f59e0b'/%3E%3C/svg%3E">
<style>
  :root {{
    --navy-950: #071021;
    --navy-900: #0b1730;
    --navy-800: #132447;
    --navy-700: #1d3566;
    --amber-500: #f59e0b;
    --amber-400: #fbbf24;
    --amber-300: #fcd34d;
    --amber-600: #d97706;
    --bg: #f4f6fa;
    --surface: #ffffff;
    --border: #dde3ee;
    --text: #111827;
    --muted: #52607a;
    --ok-bg: #e6f6ec;
    --ok-fg: #11643c;
    --warn-bg: #fef3c7;
    --warn-fg: #92400e;
    --bad-bg: #fee2e2;
    --bad-fg: #991b1b;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    font-size: 14px;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
    overflow-x: hidden;
  }}
  a {{ color: var(--navy-700); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  code {{
    font-family: var(--mono);
    font-size: 12.5px;
    background: #eef2f8;
    padding: 1px 5px;
    border-radius: 4px;
  }}

  /* Header matching Kiln Explorer */
  .topbar {{
    background: linear-gradient(135deg, var(--navy-950) 0%, var(--navy-900) 60%, var(--navy-800) 100%);
    color: #fff;
    border-bottom: 3px solid var(--amber-500);
  }}
  .topbar-inner {{
    max-width: 1120px;
    margin: 0 auto;
    padding: 16px 18px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  .brand {{
    display: flex;
    align-items: center;
    gap: 14px;
    min-width: 0;
  }}
  .brand-logo {{
    height: 48px;
    width: auto;
    border-radius: 10px;
    border: 1px solid rgba(251, 191, 36, 0.45);
    background: #0b1730;
    padding: 3px 6px;
    flex-shrink: 0;
  }}
  .brand-dot {{
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--amber-500);
    flex-shrink: 0;
  }}
  .brand-title-row {{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .brand h1 {{
    margin: 0;
    font-size: 22px;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: #fff;
  }}
  .track-pill {{
    background: rgba(245, 158, 11, 0.16);
    border: 1px solid rgba(251, 191, 36, 0.5);
    color: var(--amber-300);
    font-size: 11px;
    font-weight: 800;
    padding: 2px 9px;
    border-radius: 999px;
    letter-spacing: 0.03em;
    text-transform: uppercase;
  }}
  .brand-sub {{
    margin: 3px 0 0 0;
    font-size: 12px;
    color: #cbd5e1;
    font-family: var(--mono);
  }}
  .hdr-actions {{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .hdr-btn {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 8px 13px;
    border-radius: 8px;
    font-size: 12.5px;
    font-weight: 700;
    border: 1px solid rgba(255, 255, 255, 0.25);
    background: rgba(255, 255, 255, 0.08);
    color: #fff;
    cursor: pointer;
    text-decoration: none;
  }}
  .hdr-btn:hover {{ background: rgba(255, 255, 255, 0.16); text-decoration: none; }}
  .hdr-btn-amber {{
    background: var(--amber-500);
    border-color: var(--amber-400);
    color: var(--navy-950);
  }}
  .hdr-btn-amber:hover {{ background: var(--amber-400); color: var(--navy-950); }}

  /* Main layout */
  .container {{
    max-width: 1120px;
    margin: 0 auto;
    padding: 18px 16px 48px 16px;
  }}
  .disclaimer {{
    background: #fffbeb;
    border: 1px solid #f59e0b;
    border-left: 4px solid var(--amber-500);
    color: var(--navy-950);
    border-radius: 10px;
    padding: 11px 14px;
    margin-bottom: 14px;
    font-size: 13.5px;
    font-weight: 600;
  }}
  .card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
    margin-bottom: 14px;
    box-shadow: 0 2px 8px rgba(11, 23, 48, 0.04);
  }}
  .card h2 {{
    margin: 0 0 10px 0;
    font-size: 15.5px;
    font-weight: 800;
    color: var(--navy-900);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .muted {{ color: var(--muted); font-size: 13px; margin: 0; }}

  /* Runtime boot panel */
  .boot-row {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  .btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    padding: 9px 16px;
    border-radius: 8px;
    border: 1px solid var(--navy-800);
    background: var(--navy-900);
    color: #fff;
    font-size: 13.5px;
    font-weight: 700;
    cursor: pointer;
    transition: background 0.12s, opacity 0.12s;
  }}
  .btn:hover:not(:disabled) {{ background: var(--navy-700); }}
  .btn:disabled {{ opacity: 0.48; cursor: not-allowed; }}
  .btn-amber {{
    background: var(--amber-500);
    border-color: var(--amber-600);
    color: var(--navy-950);
  }}
  .btn-amber:hover:not(:disabled) {{ background: var(--amber-400); }}
  .status-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    font-family: var(--mono);
  }}
  .pill-idle {{ background: #e2e8f0; color: #334155; }}
  .pill-loading {{ background: var(--warn-bg); color: var(--warn-fg); }}
  .pill-ready {{ background: var(--ok-bg); color: var(--ok-fg); }}
  .pill-error {{ background: var(--bad-bg); color: var(--bad-fg); }}
  .error-box {{
    margin-top: 10px;
    padding: 10px 12px;
    border-radius: 8px;
    background: var(--bad-bg);
    border: 1px solid #fca5a5;
    color: var(--bad-fg);
    font-size: 13px;
    display: none;
  }}
  .error-box.show {{ display: block; }}

  /* Controls grid */
  .controls-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 14px;
    margin-bottom: 12px;
  }}
  label.field-lbl {{
    display: block;
    font-size: 12px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    margin-bottom: 6px;
  }}
  select.lab-select {{
    width: 100%;
    padding: 10px 12px;
    border-radius: 8px;
    border: 1.5px solid var(--border);
    background: #fff;
    color: var(--navy-950);
    font-size: 13.5px;
    font-weight: 600;
    font-family: var(--sans);
  }}
  select.lab-select:focus {{
    outline: none;
    border-color: var(--amber-500);
  }}
  .variant-pills {{
    display: flex;
    flex-wrap: wrap;
    gap: 7px;
    margin-top: 4px;
  }}
  .var-pill {{
    padding: 7px 11px;
    border-radius: 8px;
    border: 1.5px solid var(--border);
    background: #f8fafc;
    color: var(--navy-900);
    font-size: 12.5px;
    font-weight: 700;
    cursor: pointer;
  }}
  .var-pill:hover {{ border-color: var(--navy-700); background: #eef2f8; }}
  .var-pill.active {{
    background: var(--navy-900);
    border-color: var(--navy-900);
    color: #fff;
  }}
  .explain-box {{
    margin-top: 12px;
    padding: 10px 13px;
    border-radius: 8px;
    background: #f8fafc;
    border: 1px solid var(--border);
    border-left: 3px solid var(--navy-700);
    font-size: 13px;
    color: var(--text);
  }}
  .run-bar {{
    margin-top: 14px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }}

  /* Results area */
  .results-head {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding-bottom: 12px;
    margin-bottom: 12px;
    border-bottom: 1px solid var(--border);
  }}
  .reward-card {{
    display: flex;
    align-items: baseline;
    gap: 10px;
    flex-wrap: wrap;
  }}
  .reward-val {{
    font-family: var(--mono);
    font-size: 32px;
    font-weight: 900;
    line-height: 1;
    color: var(--navy-950);
  }}
  .reward-val.ok {{ color: var(--ok-fg); }}
  .reward-val.warn {{ color: var(--amber-600); }}
  .reward-val.zero {{ color: var(--navy-800); }}
  .reward-sub {{
    font-size: 12.5px;
    color: var(--muted);
    font-family: var(--mono);
  }}
  .test-list {{
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 7px;
  }}
  .test-item {{
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 10px;
    padding: 9px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: #f8fafc;
    font-family: var(--mono);
    font-size: 12.5px;
    word-break: break-word;
  }}
  .test-item.pass {{ background: #f2fbf6; border-color: #b7e4c7; }}
  .test-item.fail {{ background: #fef5f5; border-color: #fecaca; }}
  .badge {{
    flex-shrink: 0;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }}
  .badge-pass {{ background: var(--ok-bg); color: var(--ok-fg); }}
  .badge-fail {{ background: var(--bad-bg); color: var(--bad-fg); }}
  .badge-wait {{ background: #e2e8f0; color: #475569; }}
  .test-err {{
    margin-top: 4px;
    font-size: 11.5px;
    color: var(--bad-fg);
    white-space: pre-wrap;
  }}
  details.raw-out {{
    margin-top: 12px;
  }}
  details.raw-out summary {{
    cursor: pointer;
    font-size: 12.5px;
    font-weight: 700;
    color: var(--navy-700);
  }}
  pre.terminal {{
    margin: 8px 0 0 0;
    padding: 12px;
    border-radius: 8px;
    background: var(--navy-950);
    color: #e2e8f0;
    font-family: var(--mono);
    font-size: 11.5px;
    line-height: 1.45;
    overflow-x: auto;
    white-space: pre-wrap;
    word-break: break-word;
    max-height: 280px;
  }}
  .footer-note {{
    margin-top: 16px;
    font-size: 12.5px;
    color: var(--muted);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px;
  }}
  .excluded-note {{
    margin-top: 8px;
    padding: 8px 12px;
    border-radius: 8px;
    background: #f1f5f9;
    border: 1px solid var(--border);
    font-size: 12px;
    color: var(--muted);
  }}

  @media (max-width: 720px) {{
    .controls-grid {{ grid-template-columns: 1fr; }}
    .topbar-inner {{ padding: 14px 14px; }}
    .brand-logo {{ height: 40px; }}
    .brand h1 {{ font-size: 19px; }}
    .container {{ padding: 14px 12px 36px 12px; }}
    .card {{ padding: 14px; }}
    .btn {{ width: 100%; }}
    .hdr-actions {{ width: 100%; }}
    .hdr-btn {{ flex: 1; justify-content: center; }}
    .test-item {{ flex-direction: column; align-items: flex-start; }}
  }}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      {logo_html}
      <div>
        <div class="brand-title-row">
          <h1>Kiln Live Lab</h1>
          <span class="track-pill">Pyodide v{pyodide_ver} &middot; In-Browser Verifier</span>
        </div>
        <p class="brand-sub">pallets/click 8.5.1 (cf19179e) &middot; real pytest in WebAssembly &middot; no PyPI</p>
      </div>
    </div>
    <div class="hdr-actions">
      <a class="hdr-btn hdr-btn-amber" href="../index.html">&larr; Back to Explorer</a>
      <a class="hdr-btn" href="{github_repo}" target="_blank" rel="noopener noreferrer">GitHub Repo &#8599;</a>
    </div>
  </div>
</header>

<main class="container">
  <div class="disclaimer" id="lab-disclaimer" role="note">
    Browser demo of the verifier on the feature tests only. Official validation is Harbor in Docker (nop 0.0, oracle 1.0).
  </div>

  <section class="card" id="boot-card">
    <h2>
      <span>1. Python WebAssembly Runtime</span>
      <span class="status-pill pill-idle" id="runtime-status">Not loaded (0 bytes fetched)</span>
    </h2>
    <div class="boot-row">
      <div style="flex:1;min-width:220px">
        <p class="muted">
          Nothing is downloaded until you press <strong>Start Live Lab</strong>. Clicking loads pinned
          <strong>Pyodide v{pyodide_ver}</strong> (Python 3.12.7) plus its built-in <code>pytest</code> package from jsDelivr
          (<strong>~16&ndash;20 MB one-time download</strong>; no PyPI packages at runtime) and fetches the local task JSON bundles.
        </p>
      </div>
      <div>
        <button class="btn btn-amber" id="btn-start-lab" type="button">Start Live Lab</button>
      </div>
    </div>
    <div class="error-box" id="boot-error" role="alert"></div>
  </section>

  <section class="card" id="controls-card">
    <h2>
      <span>2. Choose Task &amp; Variant</span>
      <span class="muted" id="task-meta-pill"></span>
    </h2>

    <div class="controls-grid">
      <div>
        <label class="field-lbl" for="task-select">Verified Click Task</label>
        <select class="lab-select" id="task-select"></select>
      </div>
      <div>
        <label class="field-lbl">Variant to Test</label>
        <div class="variant-pills" id="variant-pills" role="radiogroup" aria-label="Task variant"></div>
      </div>
    </div>

    <div class="explain-box" id="variant-explain">
      Select a task and variant to inspect what it proves.
    </div>

    <div class="run-bar">
      <p class="muted" id="formula-note">
        Reward formula (feature tests only): all <code>fail_to_pass</code> pass &rarr; <code>1.0</code>, none &rarr; <code>0.0</code>, otherwise passing share.
      </p>
      <button class="btn" id="btn-run" type="button" disabled>Run Feature Tests</button>
    </div>
  </section>

  <section class="card" id="results-card">
    <h2>
      <span>3. Live Feature-Test Results</span>
      <span class="muted" id="run-timing">Waiting for Start Live Lab</span>
    </h2>

    <div class="results-head">
      <div class="reward-card">
        <span class="reward-val zero" id="reward-val">&mdash;</span>
        <div>
          <div style="font-weight:700;font-size:13px" id="reward-label">Reward (fail_to_pass only)</div>
          <div class="reward-sub" id="reward-sub">Press Start Live Lab, then Run Feature Tests.</div>
        </div>
      </div>
      <div id="parity-badge"></div>
    </div>

    <ul class="test-list" id="test-list"></ul>

    <details class="raw-out" id="raw-out-details">
      <summary>Show raw pytest output</summary>
      <pre class="terminal" id="raw-output">No run yet.</pre>
    </details>
  </section>

  <div id="excluded-box"></div>

  <footer class="footer-note">
    <span><a href="../index.html">&larr; Return to Kiln Results Explorer</a></span>
    <span>Pyodide v{pyodide_ver} (jsDelivr, built-in pytest only) &middot; No editable code &middot; No regression suite in browser</span>
  </footer>
</main>

<script id="lab-manifest" type="application/json">{manifest_json}</script>
<script>
(function() {{
  "use strict";

  const MANIFEST = JSON.parse(document.getElementById("lab-manifest").textContent);
  const PYODIDE_CDN = {json.dumps(cdn_base)};
  const PYODIDE_SCRIPT = {json.dumps(script_url)};

  const state = {{
    pyodide: null,
    booting: false,
    running: false,
    clickBase: null,
    taskCache: Object.create(null),
    selectedTaskId: (MANIFEST.tasks[0] && MANIFEST.tasks[0].task_id) || "",
    selectedVariantId: "nop",
  }};

  const statusEl = document.getElementById("runtime-status");
  const startBtn = document.getElementById("btn-start-lab");
  const bootErrEl = document.getElementById("boot-error");
  const taskSelect = document.getElementById("task-select");
  const variantPillsEl = document.getElementById("variant-pills");
  const explainEl = document.getElementById("variant-explain");
  const taskMetaEl = document.getElementById("task-meta-pill");
  const runBtn = document.getElementById("btn-run");
  const runTimingEl = document.getElementById("run-timing");
  const rewardValEl = document.getElementById("reward-val");
  const rewardSubEl = document.getElementById("reward-sub");
  const parityBadgeEl = document.getElementById("parity-badge");
  const testListEl = document.getElementById("test-list");
  const rawOutEl = document.getElementById("raw-output");
  const excludedBoxEl = document.getElementById("excluded-box");

  const PY_RUNNER = `
import contextlib, importlib, io, json, linecache, os, shutil, sys
import pytest

def run_lab_variant(base_json, variant_files_json, test_rel_path, test_text, f2p_json):
    base_files = json.loads(base_json)
    variant_files = json.loads(variant_files_json)
    f2p = json.loads(f2p_json)

    work = "/kiln_lab_work"
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)

    merged = dict(base_files)
    merged.update(variant_files)
    for rel, content in merged.items():
        full = os.path.join(work, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(content)

    test_full = os.path.join(work, test_rel_path)
    os.makedirs(os.path.dirname(test_full), exist_ok=True)
    with open(test_full, "w", encoding="utf-8") as fh:
        fh.write(test_text)

    src_dir = os.path.join(work, "src")
    sys.path = [p for p in sys.path if p != src_dir and p != work]
    sys.path.insert(0, src_dir)
    for mod in list(sys.modules):
        if mod == "click" or mod.startswith("click.") or mod.startswith("test_feature_"):
            del sys.modules[mod]
    importlib.invalidate_caches()
    linecache.clearcache()

    outcomes = {{}}
    errors = {{}}

    class LabCollector:
        def pytest_runtest_logreport(self, report):
            nid = report.nodeid
            if report.when == "call":
                outcomes[nid] = report.outcome
                if report.failed:
                    errors[nid] = str(report.longrepr).splitlines()[-1][:220] if report.longrepr else "failed"
            elif report.failed and report.when in ("setup", "teardown"):
                outcomes.setdefault(nid, "error")
                errors.setdefault(nid, str(report.longrepr).splitlines()[-1][:220] if report.longrepr else report.when + " error")

    prev_cwd = os.getcwd()
    buf = io.StringIO()
    exit_code = 0
    try:
        os.chdir(work)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            exit_code = int(pytest.main(["-p", "no:cacheprovider", "-q", test_rel_path], plugins=[LabCollector()]))
    finally:
        os.chdir(prev_cwd)

    passed_ids = [t for t in f2p if outcomes.get(t) == "passed"]
    total = len(f2p)
    if total == 0 or len(passed_ids) == 0:
        reward = 0.0
    elif len(passed_ids) == total:
        reward = 1.0
    else:
        reward = round(len(passed_ids) / total, 4)

    items = []
    for nid in f2p:
        st = outcomes.get(nid, "failed")
        items.append({{
            "nodeid": nid,
            "outcome": "passed" if st == "passed" else "failed",
            "detail": "" if st == "passed" else errors.get(nid, ""),
        }})

    return json.dumps({{
        "exit_code": exit_code,
        "reward": reward,
        "passed": len(passed_ids),
        "total": total,
        "tests": items,
        "output": buf.getvalue(),
    }})
`;

  function esc(s) {{
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }}

  function setStatus(cls, text) {{
    statusEl.className = "status-pill " + cls;
    statusEl.textContent = text;
  }}

  function showError(msg) {{
    bootErrEl.textContent = msg;
    bootErrEl.classList.add("show");
  }}

  function clearError() {{
    bootErrEl.textContent = "";
    bootErrEl.classList.remove("show");
  }}

  function loadScriptOnce(src) {{
    return new Promise(function(resolve, reject) {{
      if (typeof window.loadPyodide === "function") {{
        resolve();
        return;
      }}
      const existing = document.querySelector('script[data-pyodide-loader="1"]');
      if (existing) existing.remove();
      const s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.setAttribute("data-pyodide-loader", "1");
      s.onload = function() {{ resolve(); }};
      s.onerror = function() {{ reject(new Error("Failed to download Pyodide from jsDelivr (" + src + "). Check your network connection or ad-blocker and retry.")); }};
      document.head.appendChild(s);
    }});
  }}

  async function fetchJson(relPath) {{
    const res = await fetch(relPath, {{ cache: "no-cache" }});
    if (!res.ok) {{
      throw new Error("Could not load " + relPath + " (HTTP " + res.status + "). Serve docs/ over HTTP or open on GitHub Pages.");
    }}
    return await res.json();
  }}

  async function ensureTaskData(taskId) {{
    if (state.taskCache[taskId]) return state.taskCache[taskId];
    const entry = MANIFEST.tasks.find(function(t) {{ return t.task_id === taskId; }});
    if (!entry) throw new Error("Unknown task: " + taskId);
    const data = await fetchJson(entry.file);
    state.taskCache[taskId] = data;
    return data;
  }}

  function renderTaskDropdown() {{
    taskSelect.innerHTML = MANIFEST.tasks.map(function(t) {{
      return '<option value="' + esc(t.task_id) + '">' + esc(t.task_id) + ' [' + esc(t.module) + '] — ' + esc(t.title) + '</option>';
    }}).join("");
    taskSelect.value = state.selectedTaskId;

    if (MANIFEST.excluded_tasks && MANIFEST.excluded_tasks.length) {{
      excludedBoxEl.innerHTML =
        '<div class="excluded-note"><strong>Excluded from browser lab (WASM parity check):</strong> ' +
        MANIFEST.excluded_tasks.map(function(x) {{ return '<code>' + esc(x.task_id) + '</code> (' + esc(x.reason) + ')'; }}).join("; ") +
        '</div>';
    }}
  }}

  function renderVariantPills(taskData) {{
    if (!taskData) {{
      variantPillsEl.innerHTML = "";
      return;
    }}
    const variants = taskData.variants || [];
    if (!variants.some(function(v) {{ return v.id === state.selectedVariantId; }})) {{
      state.selectedVariantId = variants[0] ? variants[0].id : "nop";
    }}
    taskMetaEl.textContent = taskData.module + " · " + taskData.behavior_type + " · " + taskData.fail_to_pass.length + " feature tests";
    variantPillsEl.innerHTML = variants.map(function(v) {{
      const active = v.id === state.selectedVariantId ? " active" : "";
      return '<button type="button" class="var-pill' + active + '" data-variant="' + esc(v.id) + '" role="radio" aria-checked="' + (active ? "true" : "false") + '">' + esc(v.label) + '</button>';
    }}).join("");

    variantPillsEl.querySelectorAll(".var-pill").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        state.selectedVariantId = btn.getAttribute("data-variant");
        renderVariantPills(taskData);
      }});
    }});

    const activeVar = variants.find(function(v) {{ return v.id === state.selectedVariantId; }});
    explainEl.textContent = activeVar ? activeVar.explanation : "";

    renderWaitingTests(taskData);
  }}

  function renderWaitingTests(taskData) {{
    if (!taskData) return;
    testListEl.innerHTML = (taskData.fail_to_pass || []).map(function(nid) {{
      const shortName = nid.split("::").pop();
      return '<li class="test-item"><span>' + esc(shortName) + ' <span class="muted">(' + esc(nid) + ')</span></span><span class="badge badge-wait">pending</span></li>';
    }}).join("");
  }}

  function renderResults(res, variant) {{
    const rewStr = Number(res.reward).toFixed(res.reward === 0 || res.reward === 1 ? 1 : 4);
    rewardValEl.textContent = rewStr;
    rewardValEl.className = "reward-val " + (res.reward === 1 ? "ok" : (res.reward > 0 ? "warn" : "zero"));
    rewardSubEl.textContent = res.passed + " / " + res.total + " fail_to_pass tests passed · variant: " + variant.label;

    let badgeHtml = "";
    if (variant.kind === "nop") {{
      badgeHtml = res.reward === 0 ? '<span class="status-pill pill-ready">Matches expected 0.0</span>' : '<span class="status-pill pill-error">Expected 0.0</span>';
    }} else if (variant.kind === "oracle") {{
      badgeHtml = res.reward === 1 ? '<span class="status-pill pill-ready">Matches expected 1.0</span>' : '<span class="status-pill pill-error">Expected 1.0</span>';
    }} else if (variant.kind === "mutant") {{
      badgeHtml = res.reward < 1 ? '<span class="status-pill pill-ready">Mutant KILLED (&lt; 1.0)</span>' : '<span class="status-pill pill-error">Mutant survived</span>';
    }} else if (variant.kind === "cheater") {{
      const rec = Number(variant.recorded_reward);
      const match = Math.abs(res.reward - rec) < 1e-4;
      badgeHtml = match
        ? '<span class="status-pill pill-ready">Matches Docker integrity (' + rec + ')</span>'
        : '<span class="status-pill pill-loading">Docker recorded ' + rec + '</span>';
    }}
    parityBadgeEl.innerHTML = badgeHtml;

    testListEl.innerHTML = (res.tests || []).map(function(t) {{
      const ok = t.outcome === "passed";
      const shortName = t.nodeid.split("::").pop();
      const errHtml = t.detail ? '<div class="test-err">' + esc(t.detail) + '</div>' : '';
      return '<li class="test-item ' + (ok ? "pass" : "fail") + '">' +
        '<div><strong>' + esc(shortName) + '</strong><div class="muted" style="font-size:11px">' + esc(t.nodeid) + '</div>' + errHtml + '</div>' +
        '<span class="badge ' + (ok ? "badge-pass" : "badge-fail") + '">' + (ok ? "PASS" : "FAIL") + '</span>' +
      '</li>';
    }}).join("");

    rawOutEl.textContent = res.output || "(no pytest output)";
  }}

  async function startLab() {{
    if (state.booting || state.pyodide) return;
    state.booting = true;
    clearError();
    startBtn.disabled = true;
    startBtn.textContent = "Loading Pyodide…";
    setStatus("pill-loading", "Downloading Pyodide v{pyodide_ver}…");

    try {{
      await loadScriptOnce(PYODIDE_SCRIPT);
      setStatus("pill-loading", "Initializing Python 3.12…");
      const pyodide = await window.loadPyodide({{ indexURL: PYODIDE_CDN }});

      setStatus("pill-loading", "Loading built-in pytest…");
      await pyodide.loadPackage(["pytest"]);

      setStatus("pill-loading", "Loading Click 8.5.1 base files…");
      state.clickBase = await fetchJson(MANIFEST.click_base_file);
      const taskData = await ensureTaskData(state.selectedTaskId);
      renderVariantPills(taskData);

      await pyodide.runPythonAsync(PY_RUNNER);
      state.pyodide = pyodide;

      setStatus("pill-ready", "Ready · Pyodide v{pyodide_ver} + pytest");
      startBtn.textContent = "Runtime Ready";
      runBtn.disabled = false;
      runTimingEl.textContent = "Ready — click Run Feature Tests";
    }} catch (err) {{
      setStatus("pill-error", "Load failed");
      showError("Unable to start Live Lab: " + (err && err.message ? err.message : String(err)));
      startBtn.disabled = false;
      startBtn.textContent = "Retry Start Live Lab";
    }} finally {{
      state.booting = false;
    }}
  }}

  async function runSelectedVariant() {{
    if (!state.pyodide || state.running) return;
    state.running = true;
    runBtn.disabled = true;
    taskSelect.disabled = true;
    clearError();
    runBtn.textContent = "Running pytest…";
    runTimingEl.textContent = "Executing inside Pyodide…";
    const t0 = performance.now();

    try {{
      const taskData = await ensureTaskData(state.selectedTaskId);
      const variant = (taskData.variants || []).find(function(v) {{ return v.id === state.selectedVariantId; }});
      if (!variant) throw new Error("Variant not found: " + state.selectedVariantId);

      const runner = state.pyodide.globals.get("run_lab_variant");
      const rawJson = runner(
        JSON.stringify(state.clickBase),
        JSON.stringify(variant.files || {{}}),
        taskData.test_file_path,
        taskData.test_file_text,
        JSON.stringify(taskData.fail_to_pass || [])
      );
      const result = JSON.parse(String(rawJson));
      const dt = ((performance.now() - t0) / 1000).toFixed(2);
      runTimingEl.textContent = "Completed in " + dt + "s (browser WASM)";
      renderResults(result, variant);
      return result;
    }} catch (err) {{
      showError("Execution error: " + (err && err.message ? err.message : String(err)));
      runTimingEl.textContent = "Error during execution";
    }} finally {{
      state.running = false;
      runBtn.disabled = false;
      taskSelect.disabled = false;
      runBtn.textContent = "Run Feature Tests";
    }}
  }}

  startBtn.addEventListener("click", startLab);
  runBtn.addEventListener("click", runSelectedVariant);
  taskSelect.addEventListener("change", async function() {{
    state.selectedTaskId = taskSelect.value;
    try {{
      const taskData = await ensureTaskData(state.selectedTaskId);
      renderVariantPills(taskData);
      rewardValEl.textContent = "\u2014";
      rewardValEl.className = "reward-val zero";
      rewardSubEl.textContent = "Click Run Feature Tests to execute this variant.";
      parityBadgeEl.innerHTML = "";
    }} catch (err) {{
      showError(err && err.message ? err.message : String(err));
    }}
  }});

  // Initial UI hydration (zero network requests beyond optional local JSON prefetch after Start)
  renderTaskDropdown();
  if (state.selectedTaskId) {{
    fetchJson(MANIFEST.tasks[0].file)
      .then(function(data) {{
        state.taskCache[state.selectedTaskId] = data;
        renderVariantPills(data);
      }})
      .catch(function() {{
        // Opening via file:// blocks fetch; Start Live Lab will show a clear HTTP hint if needed.
        explainEl.textContent = "Press Start Live Lab to load the Pyodide runtime and task test bundle.";
      }});
  }}

  window.__kilnLab = {{
    startLab: startLab,
    runSelectedVariant: runSelectedVariant,
    state: state,
  }};
}})();
</script>
</body>
</html>
"""


def build_lab(
    cfg: Config,
    *,
    out_dir: Path | None = None,
    exclude_tasks: dict[str, str] | None = None,
) -> Path:
    """Deterministically build `docs/lab/` (click_base.json, tasks/*.json, manifest.json, index.html)."""
    lab_dir = (out_dir or (cfg.root / "docs" / "lab")).resolve()
    tasks_out = lab_dir / "tasks"
    if tasks_out.exists():
        shutil.rmtree(tasks_out)
    tasks_out.mkdir(parents=True, exist_ok=True)

    sel_path = cfg.reports_dir / "selection.json"
    if not sel_path.exists():
        sel_path = cfg.root / "reports" / "selection.json"
    selection = _read_json(sel_path) or {}
    selected = selection.get("selected") or []

    integ_path = cfg.reports_dir / "integrity.json"
    if not integ_path.exists():
        integ_path = cfg.root / "reports" / "integrity.json"
    integ_tasks = (_read_json(integ_path) or {}).get("tasks") or {}

    spec_path = cfg.reports_dir / "specificity.json"
    if not spec_path.exists():
        spec_path = cfg.root / "reports" / "specificity.json"
    spec_by_id = {
        r["task_id"]: r for r in ((_read_json(spec_path) or {}).get("tasks") or []) if r.get("task_id")
    }

    local_repo = cfg.root / cfg.repo["local_path"]
    base_commit = str(cfg.repo["commit"])
    base_files = collect_click_base_files(local_repo, base_commit)

    click_base_path = lab_dir / "click_base.json"
    click_base_path.write_text(json.dumps(base_files, sort_keys=True), encoding="utf-8")

    # Force replay mode so building the lab NEVER makes any LLM API call
    replay_llm_cfg = replace(cfg.llm, mode="replay")
    replay_client = LLMClient(replay_llm_cfg)

    excluded_map = dict(exclude_tasks or {})
    included_index: list[dict[str, Any]] = []
    excluded_list: list[dict[str, str]] = []

    for rec in selected:
        tid = rec["task_id"]
        if tid in excluded_map:
            excluded_list.append({"task_id": tid, "reason": excluded_map[tid]})
            continue
        payload = build_lab_task_payload(rec, cfg, base_files, integ_tasks, spec_by_id, replay_client)
        rel_file = f"tasks/{tid}.json"
        (lab_dir / rel_file).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        included_index.append(
            {
                "task_id": tid,
                "title": payload["title"],
                "module": payload["module"],
                "behavior_type": payload["behavior_type"],
                "file": rel_file,
                "f2p_count": len(payload["fail_to_pass"]),
                "variant_count": len(payload["variants"]),
                "recorded_cheater_reward": payload["recorded_metrics"]["cheater_reward"],
            }
        )

    assert replay_client.stats.get("api_calls", 0) == 0, "factory lab must never make live LLM calls"

    exp_cfg = getattr(cfg, "explorer", None) or {}
    manifest = {
        "pyodide_version": PYODIDE_VERSION,
        "pyodide_cdn_base": PYODIDE_CDN_BASE,
        "pyodide_script_url": PYODIDE_SCRIPT_URL,
        "base_tag": cfg.repo.get("tag", "8.5.1"),
        "base_commit": base_commit,
        "click_base_file": "click_base.json",
        "github_repo": str(
            exp_cfg.get("github_repo", "https://github.com/Darshilmodi15/kiln-task-factory")
        ),
        "tasks": included_index,
        "excluded_tasks": excluded_list,
    }
    (lab_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    logo_uri = _load_logo_data_uri(cfg.root)
    html_path = lab_dir / "index.html"
    html_path.write_text(render_lab_html(manifest, logo_uri=logo_uri), encoding="utf-8")
    return html_path
