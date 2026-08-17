"""Anthropic provider — the factory default."""

from __future__ import annotations

import os
from typing import Any

from .base import Completion, ToolCall, ToolResult, ToolSpec


class AnthropicProvider:
    """Thin wrapper over the Anthropic Messages API with tool-use support."""

    name = "anthropic"

    def __init__(self, api_key: str | None = None, client: Any = None) -> None:
        self._api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self._client = client
        if self._client is None and not self._api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Copy .env.example to .env and fill it in."
            )

    @property
    def client(self) -> Any:
        if self._client is None:
            import anthropic  # imported lazily so tests can inject a fake

            self._client = anthropic.Anthropic(api_key=self._api_key)
        return self._client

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
        kwargs: dict[str, Any] = {
            "model": model,
            "system": system,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if tools:
            kwargs["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.input_schema,
                }
                for t in tools
            ]

        response = self.client.messages.create(**kwargs)

        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for block in response.content:
            block_type = getattr(block, "type", None)
            if block_type == "text":
                text_parts.append(block.text)
            elif block_type == "tool_use":
                calls.append(
                    ToolCall(id=block.id, name=block.name, arguments=dict(block.input or {}))
                )

        usage = getattr(response, "usage", None)
        return Completion(
            text="\n".join(text_parts).strip(),
            tool_calls=calls,
            stop_reason=getattr(response, "stop_reason", None),
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            raw_assistant_message=response.content,
        )

    def append_assistant(
        self, messages: list[dict[str, Any]], completion: Completion
    ) -> None:
        content = completion.raw_assistant_message
        if content is None:
            content = [{"type": "text", "text": completion.text or "(no output)"}]
        messages.append({"role": "assistant", "content": content})

    def append_tool_results(
        self, messages: list[dict[str, Any]], results: list[ToolResult]
    ) -> None:
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": r.call_id,
                        "content": r.content or "(empty)",
                        "is_error": r.is_error,
                    }
                    for r in results
                ],
            }
        )
