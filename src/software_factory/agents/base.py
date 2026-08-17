"""The common runtime every station on the line shares.

An agent is: a role, a prompt, a model, a set of guarded tools, and one output
artifact written into ``.pipelines/``. Nothing more. Keeping the runtime this
small is what makes the roster easy to reshape as the pattern evolves.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import AgentConfig, FactoryConfig
from ..pipeline import Pipeline
from ..providers import ToolResult, ToolSpec, get_provider
from ..workspace import PolicyViolation, Workspace

log = logging.getLogger("factory.agent")

FINISH_TOOL = "submit_artifact"


@dataclass
class AgentResult:
    """What a station hands to the Factory Manager."""

    role: str
    artifact: str
    summary: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def ok(self) -> bool:
        return bool(self.artifact.strip())


class Agent:
    """Base class for factory agents."""

    role: str = "agent"
    #: Pipeline key this agent writes.
    output_key: str = ""
    #: Pipeline keys this agent reads as upstream context.
    input_keys: tuple[str, ...] = ()
    #: Whether the agent may modify the repository.
    read_only: bool = True
    #: Extra write-deny globs layered on top of the factory-wide protections.
    deny_write_globs: tuple[str, ...] = ()
    #: Whether the agent may run shell commands (tests, linters).
    can_run_commands: bool = False

    def __init__(
        self,
        config: FactoryConfig,
        pipeline: Pipeline,
        *,
        prompt_dir: Path | None = None,
        provider: Any = None,
    ) -> None:
        self.config = config
        self.pipeline = pipeline
        self.settings: AgentConfig = config.agent(self.role)
        self.prompt_dir = prompt_dir or (config.root / "prompts")
        self._provider = provider
        self.workspace = Workspace(
            root=config.target_repo,
            protected_paths=config.protected_paths,
            allowed_commands=config.allowed_commands if self.can_run_commands else [],
            deny_write_globs=list(self.deny_write_globs),
            read_only=self.read_only,
        )

    # -- wiring -------------------------------------------------------------

    @property
    def provider(self) -> Any:
        if self._provider is None:
            self._provider = get_provider(self.settings.provider)
        return self._provider

    def prompt_path(self) -> Path:
        return self.prompt_dir / f"{self.role}.md"

    def system_prompt(self) -> str:
        path = self.prompt_path()
        if not path.is_file():
            raise FileNotFoundError(
                f"missing prompt for {self.role}: expected {path}. "
                "Prompts are versioned files so the Engineer can improve them."
            )
        base = path.read_text(encoding="utf-8")
        return f"{base.rstrip()}\n\n{self.policy_briefing()}"

    def policy_briefing(self) -> str:
        """The subset of Factory Manager policy this station must obey."""
        lines = [
            "<standing_policies>",
            f"Target repository root: {self.config.target_repo}",
            f"Test command: {self.config.test_command}",
            f"Tests are written before implementation: "
            f"{self.config.policy('tdd', 'tests_before_code', default=True)}",
            f"Max files changed per issue: "
            f"{self.config.policy('scope', 'max_files_changed', default='unset')}",
        ]
        if self.deny_write_globs:
            lines.append(
                "You may NOT modify these paths: " + ", ".join(self.deny_write_globs)
            )
        if self.read_only:
            lines.append("You have READ-ONLY access to the repository.")
        if self.can_run_commands:
            lines.append(
                "Allowed commands: " + ", ".join(self.config.allowed_commands or ["(any)"])
            )
        lines.append(
            f"When you are done, call `{FINISH_TOOL}` exactly once with your "
            "complete report in markdown. That report is the only thing the next "
            "station will see."
        )
        lines.append("</standing_policies>")
        return "\n".join(lines)

    # -- tools --------------------------------------------------------------

    def tool_specs(self) -> list[ToolSpec]:
        tools = [
            ToolSpec(
                name="read_file",
                description="Read a UTF-8 text file, path relative to the repository root.",
                input_schema={
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            ),
            ToolSpec(
                name="list_files",
                description="List files and directories under a repository-relative path.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "default": "."},
                        "depth": {"type": "integer", "default": 2},
                    },
                },
            ),
            ToolSpec(
                name=FINISH_TOOL,
                description=(
                    "Submit your final report for this station. Call this once, last. "
                    "The markdown you pass becomes the pipeline artifact the next "
                    "agent reads."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "report": {
                            "type": "string",
                            "description": "Complete markdown report.",
                        },
                        "summary": {
                            "type": "string",
                            "description": "One or two sentences for the Factory Manager.",
                        },
                        "metadata": {
                            "type": "object",
                            "description": (
                                "Structured fields the orchestrator acts on, e.g. "
                                "{\"verdict\": \"approve\"} or {\"tests_pass\": true}."
                            ),
                            "additionalProperties": True,
                        },
                    },
                    "required": ["report"],
                },
            ),
        ]
        if not self.read_only:
            tools.insert(
                2,
                ToolSpec(
                    name="write_file",
                    description=(
                        "Create or overwrite a text file. Always pass the file's full "
                        "new contents."
                    ),
                    input_schema={
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "content": {"type": "string"},
                        },
                        "required": ["path", "content"],
                    },
                ),
            )
        if self.can_run_commands:
            tools.insert(
                2,
                ToolSpec(
                    name="run_command",
                    description=(
                        "Run an allowed shell command in the repository root, such as "
                        "the test suite. Returns exit code, stdout and stderr."
                    ),
                    input_schema={
                        "type": "object",
                        "properties": {"command": {"type": "string"}},
                        "required": ["command"],
                    },
                ),
            )
        return tools

    def dispatch_tool(self, name: str, args: dict[str, Any]) -> str:
        if name == "read_file":
            return self.workspace.read_file(args["path"])
        if name == "list_files":
            return self.workspace.list_dir(
                args.get("path", "."), depth=int(args.get("depth", 2))
            )
        if name == "write_file":
            return self.workspace.write_file(args["path"], args.get("content", ""))
        if name == "run_command":
            return self.workspace.run(args["command"]).render()
        raise PolicyViolation(f"unknown tool {name!r}")

    # -- the loop -----------------------------------------------------------

    def build_task_message(self, brief: str) -> str:
        context = self.pipeline.context_for(*self.input_keys) if self.input_keys else ""
        parts = [f"<work_order>\n{brief.strip()}\n</work_order>"]
        if context:
            parts.append(
                "<upstream_context>\n"
                + context
                + "\n</upstream_context>\n"
                "Treat the artifacts above as authoritative input from the stations "
                "before you."
            )
        return "\n\n".join(parts)

    def run(self, brief: str) -> AgentResult:
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": self.build_task_message(brief)}
        ]
        specs = self.tool_specs()
        result = AgentResult(role=self.role, artifact="")

        for turn in range(1, self.settings.max_turns + 1):
            completion = self.provider.complete(
                model=self.settings.model,
                system=self.system_prompt(),
                messages=messages,
                tools=specs,
                max_tokens=self.settings.max_tokens,
                temperature=self.settings.temperature,
            )
            result.turns = turn
            result.input_tokens += completion.input_tokens
            result.output_tokens += completion.output_tokens

            if not completion.wants_tools:
                # The model answered in prose without submitting. Accept the prose
                # rather than losing the work, but note it — a station that keeps
                # doing this is a prompt bug for the Engineer to look at.
                if completion.text:
                    result.artifact = completion.text
                    result.summary = _first_line(completion.text)
                    result.metadata.setdefault("submitted_via", "prose_fallback")
                break

            self.provider.append_assistant(messages, completion)
            results: list[ToolResult] = []
            finished = False

            for call in completion.tool_calls:
                if call.name == FINISH_TOOL:
                    report = str(call.arguments.get("report", "")).strip()
                    result.artifact = report
                    result.summary = str(call.arguments.get("summary", "")) or _first_line(
                        report
                    )
                    meta = call.arguments.get("metadata") or {}
                    if isinstance(meta, dict):
                        result.metadata.update(meta)
                    results.append(ToolResult(call.id, "artifact recorded"))
                    finished = True
                    continue
                try:
                    output = self.dispatch_tool(call.name, call.arguments)
                    results.append(ToolResult(call.id, output))
                except Exception as exc:  # surfaced to the model so it can adapt
                    log.debug("%s tool %s failed: %s", self.role, call.name, exc)
                    results.append(
                        ToolResult(call.id, f"{type(exc).__name__}: {exc}", is_error=True)
                    )

            self.provider.append_tool_results(messages, results)
            if finished:
                break
        else:
            result.metadata["halted"] = "max_turns_exceeded"

        if result.artifact and self.output_key:
            self.pipeline.write(
                self.output_key, result.artifact, header=self.role.replace("_", " ").title()
            )
        if result.artifact:
            self.pipeline.append_transcript(self.role, result.artifact)
        return result


def _first_line(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip().lstrip("# ").strip()
        if stripped:
            return stripped[:300]
    return ""
