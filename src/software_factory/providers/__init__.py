"""Provider registry.

Anthropic ships as the default. Additional providers register themselves here;
an agent selects one by name via ``factory.yaml`` or a ``*_PROVIDER`` env var.
"""

from __future__ import annotations

from typing import Any, Callable

from .anthropic_provider import AnthropicProvider
from .base import Completion, Provider, ToolCall, ToolResult, ToolSpec

_FACTORIES: dict[str, Callable[[], Any]] = {
    "anthropic": AnthropicProvider,
}

_CACHE: dict[str, Any] = {}


def register_provider(name: str, factory: Callable[[], Any]) -> None:
    """Add or replace a provider implementation."""
    _FACTORIES[name.strip().lower()] = factory
    _CACHE.pop(name.strip().lower(), None)


def get_provider(name: str) -> Provider:
    """Return a cached provider instance by name."""
    key = name.strip().lower()
    if key in _CACHE:
        return _CACHE[key]
    if key not in _FACTORIES:
        available = ", ".join(sorted(_FACTORIES))
        raise RuntimeError(f"unknown provider {name!r}. Registered providers: {available}")
    instance = _FACTORIES[key]()
    _CACHE[key] = instance
    return instance


def available_providers() -> list[str]:
    return sorted(_FACTORIES)


__all__ = [
    "AnthropicProvider",
    "Completion",
    "Provider",
    "ToolCall",
    "ToolResult",
    "ToolSpec",
    "available_providers",
    "get_provider",
    "register_provider",
]
