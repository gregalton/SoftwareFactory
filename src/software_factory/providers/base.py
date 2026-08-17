"""Provider-agnostic LLM interface.

The factory talks to models through this narrow surface so that an agent's
provider is a configuration value, not an architectural commitment. A provider
must support a multi-turn tool-use loop, because most agents on the line do
real work against the filesystem rather than just emitting text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolSpec:
    """A tool exposed to a model."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolCall:
    """A model's request to run a tool."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    """The outcome of running a tool, fed back to the model."""

    call_id: str
    content: str
    is_error: bool = False


@dataclass
class Completion:
    """One provider response."""

    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    raw_assistant_message: Any = None

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


class Provider(Protocol):
    """What every provider must implement."""

    name: str

    def complete(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[ToolSpec] | None = None,
        max_tokens: int = 16000,
        temperature: float = 0.0,
    ) -> Completion:
        """Produce one assistant turn."""
        ...

    def append_assistant(
        self, messages: list[dict[str, Any]], completion: Completion
    ) -> None:
        """Append the assistant turn to the transcript in provider-native form."""
        ...

    def append_tool_results(
        self, messages: list[dict[str, Any]], results: list[ToolResult]
    ) -> None:
        """Append tool results to the transcript in provider-native form."""
        ...
