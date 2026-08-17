"""A scripted provider, so the line can be tested without network or spend."""

from __future__ import annotations

from typing import Any

from software_factory.providers.base import Completion, ToolCall, ToolResult


class ScriptedProvider:
    """Replays a list of Completions, recording what it was asked."""

    name = "scripted"

    def __init__(self, script: list[Completion]) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    def complete(self, **kwargs: Any) -> Completion:
        self.calls.append(kwargs)
        if not self.script:
            return Completion(text="(script exhausted)")
        return self.script.pop(0)

    def append_assistant(self, messages: list[dict[str, Any]], completion: Completion) -> None:
        messages.append({"role": "assistant", "content": completion.text or "(tools)"})

    def append_tool_results(
        self, messages: list[dict[str, Any]], results: list[ToolResult]
    ) -> None:
        messages.append(
            {"role": "user", "content": "\n".join(r.content for r in results)}
        )


def submit(report: str, summary: str = "", **metadata: Any) -> Completion:
    return Completion(
        text="",
        tool_calls=[
            ToolCall(
                id="call-submit",
                name="submit_artifact",
                arguments={"report": report, "summary": summary, "metadata": metadata},
            )
        ],
        stop_reason="tool_use",
    )


def tool(name: str, **arguments: Any) -> Completion:
    return Completion(
        text="",
        tool_calls=[ToolCall(id=f"call-{name}", name=name, arguments=arguments)],
        stop_reason="tool_use",
    )
