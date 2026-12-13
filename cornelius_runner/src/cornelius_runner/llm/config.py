"""Load role -> model routing from config/models.yaml, with env overrides."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from cornelius_runner.paths import project_root

ROLES = ("orchestrator", "worker", "fast", "research", "vision_ocr", "judge")

_MODEL_TO_ROLE = {
    "opus": "orchestrator",
    "sonnet": "worker",
    "haiku": "fast",
    "inherit": "worker",
}


class ConfigError(Exception):
    """models.yaml is missing a role, a model, or a fallback."""


@dataclass(frozen=True)
class RoleModel:
    name: str
    model: str
    fallback: str
    input_per_million_usd: float
    output_per_million_usd: float


@dataclass(frozen=True)
class ModelConfig:
    roles: dict[str, RoleModel]
    max_usd_per_run: float
    max_turns: int
    max_subagent_depth: int
    timeout_seconds: float


def load_model_config(
    path: Path | None = None, environ: dict | None = None
) -> ModelConfig:
    env = os.environ if environ is None else environ
    config_path = path or (project_root() / "config" / "models.yaml")
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    role_raw = raw.get("roles") or {}
    roles: dict[str, RoleModel] = {}
    missing = [name for name in ROLES if name not in role_raw]
    if missing:
        raise ConfigError(f"config/models.yaml is missing roles: {', '.join(missing)}")
    for name in ROLES:
        spec = role_raw[name] or {}
        model = _env_override(env, f"CORNELIUS_MODEL_{name.upper()}", spec.get("model"))
        fallback = _env_override(
            env,
            f"CORNELIUS_MODEL_{name.upper()}_FALLBACK",
            spec.get("fallback"),
        )
        if not model or not fallback:
            raise ConfigError(f"role {name} needs a model and a fallback")
        roles[name] = RoleModel(
            name=name,
            model=str(model),
            fallback=str(fallback),
            input_per_million_usd=float(spec.get("input_per_million_usd") or 0),
            output_per_million_usd=float(spec.get("output_per_million_usd") or 0),
        )
    budget = raw.get("budget") or {}
    runtime = raw.get("runtime") or {}
    ceiling = _env_override(
        env, "CORNELIUS_BUDGET_USD", budget.get("max_usd_per_run", 2.0)
    )
    max_turns = _env_override(env, "CORNELIUS_MAX_TURNS", runtime.get("max_turns", 12))
    depth = _env_override(
        env,
        "CORNELIUS_MAX_SUBAGENT_DEPTH",
        runtime.get("max_subagent_depth", 2),
    )
    timeout = _env_override(
        env,
        "CORNELIUS_TIMEOUT_SECONDS",
        runtime.get("timeout_seconds", 2700),
    )
    return ModelConfig(
        roles=roles,
        max_usd_per_run=float(ceiling),
        max_turns=int(max_turns),
        max_subagent_depth=int(depth),
        timeout_seconds=float(timeout),
    )


def role_for_agent_model(model_name: str | None) -> str:
    """Map a Claude agent frontmatter model (sonnet, haiku, inherit) onto a role."""
    key = (model_name or "sonnet").strip().lower()
    return _MODEL_TO_ROLE.get(key, "worker")


def _env_override(env: dict, name: str, default):
    value = env.get(name)
    if value is None or str(value).strip() == "":
        return default
    return value
