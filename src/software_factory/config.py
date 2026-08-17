"""Configuration loading for the software factory.

Precedence, highest first:

1. Environment variables (from the process env or a local ``.env``)
2. ``factory.yaml`` in the factory root
3. Built-in defaults in this module

The point of the layering is that roles are stable but model choices are not.
Swapping the Coder from Haiku to Opus should never require a code change.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from . import AGENT_ROLES

DEFAULT_AGENT_MODELS: dict[str, tuple[str, str]] = {
    "factory_manager": ("anthropic", "claude-opus-5"),
    "planner": ("anthropic", "claude-opus-5"),
    "test_writer": ("anthropic", "claude-opus-5"),
    "coder": ("anthropic", "claude-haiku-4-5"),
    "reviewer": ("anthropic", "claude-opus-5"),
    "engineer": ("anthropic", "claude-opus-5"),
}

PROVIDER_KEY_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "google": "GOOGLE_API_KEY",
}


class ConfigError(RuntimeError):
    """Raised when the factory is misconfigured in a way that blocks a run."""


@dataclass(frozen=True)
class AgentConfig:
    """Runtime settings for a single agent on the line."""

    role: str
    provider: str
    model: str
    max_tokens: int = 16000
    temperature: float = 0.0
    max_turns: int = 40

    @property
    def api_key_env(self) -> str:
        return PROVIDER_KEY_ENV.get(self.provider, "ANTHROPIC_API_KEY")


@dataclass
class FactoryConfig:
    """The whole factory: paths, policies, agent roster."""

    root: Path
    target_repo: Path
    pipeline_dir: Path
    test_command: str
    max_tdd_cycles: int
    require_human_approval: bool
    log_level: str
    agents: dict[str, AgentConfig]
    policies: dict[str, Any] = field(default_factory=dict)
    engineer: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    # -- convenience --------------------------------------------------------

    def agent(self, role: str) -> AgentConfig:
        try:
            return self.agents[role]
        except KeyError as exc:  # pragma: no cover - guarded by AGENT_ROLES
            raise ConfigError(f"unknown agent role: {role!r}") from exc

    def policy(self, *path: str, default: Any = None) -> Any:
        """Read a nested policy value, e.g. ``policy("tdd", "tests_before_code")``."""
        node: Any = self.policies
        for key in path:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node

    @property
    def allowed_commands(self) -> list[str]:
        return list(self.policy("guardrails", "allowed_commands", default=[]))

    @property
    def protected_paths(self) -> list[str]:
        return list(self.policy("guardrails", "protected_paths", default=[]))

    def github_repository(self) -> str | None:
        return os.getenv("GITHUB_REPOSITORY") or self.raw.get("factory", {}).get(
            "github_repository"
        )

    def pull_request_token(self) -> str | None:
        return os.getenv("PULL_REQUEST_TOKEN")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _agent_env_prefix(role: str) -> str:
    return role.upper()


def _build_agent(role: str, yaml_agents: dict[str, Any]) -> AgentConfig:
    default_provider, default_model = DEFAULT_AGENT_MODELS[role]
    block = yaml_agents.get(role) or {}
    prefix = _agent_env_prefix(role)

    provider = os.getenv(f"{prefix}_PROVIDER") or block.get("provider") or default_provider
    model = os.getenv(f"{prefix}_MODEL") or block.get("model") or default_model

    return AgentConfig(
        role=role,
        provider=str(provider).strip().lower(),
        model=str(model).strip(),
        max_tokens=_env_int(f"{prefix}_MAX_TOKENS", int(block.get("max_tokens", 16000))),
        temperature=float(
            os.getenv(f"{prefix}_TEMPERATURE") or block.get("temperature", 0.0)
        ),
        max_turns=_env_int(f"{prefix}_MAX_TURNS", int(block.get("max_turns", 40))),
    )


def find_factory_root(start: Path | None = None) -> Path:
    """Walk upward looking for ``factory.yaml``; fall back to ``start``."""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "factory.yaml").is_file():
            return candidate
    return current


def load_config(root: Path | None = None, *, load_env: bool = True) -> FactoryConfig:
    """Load the factory configuration.

    Args:
        root: factory root. Discovered by walking up from cwd when omitted.
        load_env: read ``.env`` from the factory root. Disable in tests.
    """
    root = find_factory_root(root) if root is None else Path(root).resolve()

    if load_env:
        load_dotenv(root / ".env", override=False)

    raw: dict[str, Any] = {}
    config_path = root / "factory.yaml"
    if config_path.is_file():
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

    factory_block = raw.get("factory") or {}
    yaml_agents = raw.get("agents") or {}

    target_raw = os.getenv("FACTORY_TARGET_REPO") or factory_block.get("target_repo") or "."
    target_repo = (root / target_raw).resolve() if not Path(target_raw).is_absolute() else Path(
        target_raw
    ).resolve()

    pipeline_raw = factory_block.get("pipeline_dir") or ".pipelines"
    pipeline_dir = (target_repo / pipeline_raw).resolve()

    agents = {role: _build_agent(role, yaml_agents) for role in AGENT_ROLES}

    return FactoryConfig(
        root=root,
        target_repo=target_repo,
        pipeline_dir=pipeline_dir,
        test_command=os.getenv("FACTORY_TEST_COMMAND")
        or factory_block.get("test_command")
        or "pytest -q",
        max_tdd_cycles=_env_int(
            "FACTORY_MAX_TDD_CYCLES", int(factory_block.get("max_tdd_cycles", 5))
        ),
        require_human_approval=_env_bool("FACTORY_REQUIRE_HUMAN_APPROVAL", True),
        log_level=(os.getenv("FACTORY_LOG_LEVEL") or "INFO").upper(),
        agents=agents,
        policies=raw.get("policies") or {},
        engineer=raw.get("engineer") or {},
        raw=raw,
    )
