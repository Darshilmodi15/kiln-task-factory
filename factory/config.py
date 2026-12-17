from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VALID_MODES = ("live", "replay", "refresh")


@dataclass(frozen=True)
class RoleConfig:
    name: str
    provider: str
    model: str
    api_key_env: str
    temperature: float = 0.0
    max_output_tokens: int = 8192
    base_url: str | None = None
    reasoning_effort: str | None = None


@dataclass(frozen=True)
class LLMConfig:
    mode: str
    cache_dir: Path
    max_retries: int
    initial_backoff_sec: float
    max_backoff_sec: float
    timeout_sec: float
    roles: dict[str, RoleConfig] = field(default_factory=dict)


@dataclass(frozen=True)
class GatesConfig:
    generate_count: int = 30
    extra_count: int = 0
    extra_focus_modules: tuple[str, ...] = ()
    wave3_count: int = 0
    wave3_focus_modules: tuple[str, ...] = ()
    select_k: int = 5
    mutation_min_mutants: int = 8
    mutation_max_mutants: int = 16
    mutation_min_score: float = 0.70
    cheater_max_score: float = 0.50
    max_instruction_repairs: int = 2
    solver_max_harness_retries: int = 2


@dataclass(frozen=True)
class Config:
    root: Path
    out_dir: Path
    seed: int
    repo: dict
    llm: LLMConfig
    jobs_dir: Path
    flake_runs: int
    gates: GatesConfig = field(default_factory=GatesConfig)
    explorer: dict = field(default_factory=dict)

    @property
    def tasks_dir(self) -> Path:
        return self.out_dir / "tasks"

    @property
    def candidates_dir(self) -> Path:
        return self.out_dir / "candidates"

    @property
    def reports_dir(self) -> Path:
        return self.out_dir / "reports"

    @property
    def build_dir(self) -> Path:
        return self.out_dir / "build"


def _load_dotenv(env_path: Path) -> None:
    """Load KEY=VALUE pairs from .env if present, without overwriting existing env vars."""
    if not env_path.exists():
        return
    for raw in env_path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val:
            os.environ.setdefault(key, val)


def default_config_path() -> Path:
    cwd_cfg = Path.cwd() / "config.toml"
    if cwd_cfg.is_file():
        return cwd_cfg.resolve()
    return (ROOT / "config.toml").resolve()


def load_config(path: Path | None = None, out_dir: Path | None = None) -> Config:
    path = (path or default_config_path()).resolve()
    data = tomllib.loads(path.read_text())
    root = path.parent

    llm = data["llm"]
    mode = os.environ.get("FACTORY_LLM_MODE", llm.get("mode", "live"))
    if mode not in VALID_MODES:
        raise ValueError(f"FACTORY_LLM_MODE must be one of {VALID_MODES}, got {mode!r}")
    if mode != "replay":
        _load_dotenv(root / ".env")

    pipe = data.get("pipeline", {})
    seed = int(os.environ.get("FACTORY_SEED", pipe.get("seed", 42)))

    raw_out = out_dir or os.environ.get("FACTORY_OUT_DIR") or pipe.get("out_dir", ".")
    resolved_out = Path(raw_out)
    if not resolved_out.is_absolute():
        resolved_out = (root / resolved_out).resolve()
    else:
        resolved_out = resolved_out.resolve()

    roles = {
        name: RoleConfig(name=name, **cfg) for name, cfg in llm.get("roles", {}).items()
    }
    g = data.get("gates", {})
    jobs_rel = data.get("harbor", {}).get("jobs_dir", "jobs")
    return Config(
        root=root,
        out_dir=resolved_out,
        seed=seed,
        repo=data["repo"],
        llm=LLMConfig(
            mode=mode,
            cache_dir=(root / llm.get("cache_dir", "cache/llm")).resolve(),
            max_retries=int(llm.get("max_retries", 6)),
            initial_backoff_sec=float(llm.get("initial_backoff_sec", 2.0)),
            max_backoff_sec=float(llm.get("max_backoff_sec", 90.0)),
            timeout_sec=float(llm.get("timeout_sec", 180)),
            roles=roles,
        ),
        jobs_dir=(resolved_out / jobs_rel).resolve(),
        flake_runs=int(data.get("harbor", {}).get("flake_runs", 3)),
        gates=GatesConfig(
            generate_count=int(g.get("generate_count", 30)),
            extra_count=int(g.get("extra_count", 0)),
            extra_focus_modules=tuple(g.get("extra_focus_modules", [])),
            wave3_count=int(g.get("wave3_count", 0)),
            wave3_focus_modules=tuple(g.get("wave3_focus_modules", [])),
            select_k=int(g.get("select_k", 5)),
            mutation_min_mutants=int(g.get("mutation_min_mutants", 8)),
            mutation_max_mutants=int(g.get("mutation_max_mutants", 16)),
            mutation_min_score=float(g.get("mutation_min_score", 0.70)),
            cheater_max_score=float(g.get("cheater_max_score", 0.50)),
            max_instruction_repairs=int(g.get("max_instruction_repairs", 2)),
            solver_max_harness_retries=int(g.get("solver_max_harness_retries", 2)),
        ),
        explorer=dict(data.get("explorer", {})),
    )
