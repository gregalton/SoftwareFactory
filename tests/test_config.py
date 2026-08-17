from __future__ import annotations

from pathlib import Path

import pytest

from software_factory.config import DEFAULT_AGENT_MODELS, load_config


def test_defaults_match_the_documented_roster(factory_root: Path) -> None:
    config = load_config(factory_root, load_env=False)
    assert config.agent("planner").model == "claude-opus-5"
    assert config.agent("reviewer").model == "claude-opus-5"
    # The Coder is deliberately the cheap seat.
    assert config.agent("coder").model == "claude-haiku-4-5"
    assert all(a.provider == "anthropic" for a in config.agents.values())


def test_env_overrides_yaml(factory_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODER_MODEL", "claude-sonnet-4-5")
    monkeypatch.setenv("CODER_PROVIDER", "OpenAI")
    monkeypatch.setenv("CODER_TEMPERATURE", "0.7")
    config = load_config(factory_root, load_env=False)
    coder = config.agent("coder")
    assert coder.model == "claude-sonnet-4-5"
    assert coder.provider == "openai"  # normalized
    assert coder.temperature == pytest.approx(0.7)


def test_yaml_missing_falls_back_to_builtin_defaults(tmp_path: Path) -> None:
    config = load_config(tmp_path, load_env=False)
    for role, (provider, model) in DEFAULT_AGENT_MODELS.items():
        assert config.agent(role).provider == provider
        assert config.agent(role).model == model


def test_policies_are_readable(factory_root: Path) -> None:
    config = load_config(factory_root, load_env=False)
    assert config.policy("tdd", "tests_before_code") is True
    assert "tests/**" in config.policy("tdd", "coder_may_not_edit")
    assert config.policy("nope", "missing", default="fallback") == "fallback"
    assert ".env" in config.protected_paths


def test_human_approval_can_be_disabled_by_env(
    factory_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = load_config(factory_root, load_env=False)
    assert config.require_human_approval is True
    monkeypatch.setenv("FACTORY_REQUIRE_HUMAN_APPROVAL", "0")
    assert load_config(factory_root, load_env=False).require_human_approval is False
