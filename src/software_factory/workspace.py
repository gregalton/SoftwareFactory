"""The shop floor: guarded filesystem and command access for agents.

Every agent tool call funnels through here so that policy is enforced in one
place. Protected paths cannot be read or written by anyone; per-agent deny
globs (for example, the Coder may not edit tests) are layered on top.
"""

from __future__ import annotations

import fnmatch
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

MAX_READ_BYTES = 200_000
MAX_OUTPUT_CHARS = 20_000


class PolicyViolation(RuntimeError):
    """An agent tried to do something the Factory Manager forbids."""


@dataclass
class CommandResult:
    command: str
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    def render(self) -> str:
        parts = [f"$ {self.command}", f"exit code: {self.exit_code}"]
        if self.stdout.strip():
            parts.append("--- stdout ---\n" + _clip(self.stdout))
        if self.stderr.strip():
            parts.append("--- stderr ---\n" + _clip(self.stderr))
        return "\n".join(parts)


@dataclass
class Workspace:
    """A sandboxed view of the target repository."""

    root: Path
    protected_paths: list[str] = field(default_factory=list)
    allowed_commands: list[str] = field(default_factory=list)
    deny_write_globs: list[str] = field(default_factory=list)
    read_only: bool = False

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()

    # -- path handling ------------------------------------------------------

    def resolve(self, relative: str) -> Path:
        candidate = (self.root / relative).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise PolicyViolation(
                f"path {relative!r} escapes the target repository"
            ) from exc
        return candidate

    def relative(self, path: Path) -> str:
        return str(Path(path).resolve().relative_to(self.root))

    def _matches(self, relative: str, globs: list[str]) -> bool:
        norm = relative.replace("\\", "/")
        for pattern in globs:
            if fnmatch.fnmatch(norm, pattern) or fnmatch.fnmatch(norm, pattern.rstrip("/*") + "/*"):
                return True
            if norm == pattern.rstrip("/*"):
                return True
        return False

    def check_readable(self, relative: str) -> Path:
        if self._matches(relative, self.protected_paths):
            raise PolicyViolation(f"{relative} is a protected path and cannot be read")
        return self.resolve(relative)

    def check_writable(self, relative: str) -> Path:
        if self.read_only:
            raise PolicyViolation("this agent has read-only access to the repository")
        if self._matches(relative, self.protected_paths):
            raise PolicyViolation(f"{relative} is a protected path and cannot be modified")
        if self._matches(relative, self.deny_write_globs):
            raise PolicyViolation(
                f"policy forbids this agent from modifying {relative}. "
                "If the file is wrong, report it upstream instead of editing it."
            )
        return self.resolve(relative)

    # -- file operations ----------------------------------------------------

    def read_file(self, relative: str) -> str:
        path = self.check_readable(relative)
        if not path.is_file():
            raise FileNotFoundError(f"{relative} does not exist")
        data = path.read_bytes()[:MAX_READ_BYTES]
        return data.decode("utf-8", errors="replace")

    def write_file(self, relative: str, content: str) -> str:
        path = self.check_writable(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        existed = path.is_file()
        path.write_text(content, encoding="utf-8")
        verb = "updated" if existed else "created"
        return f"{verb} {relative} ({len(content.splitlines())} lines)"

    def list_dir(self, relative: str = ".", *, depth: int = 2) -> str:
        base = self.check_readable(relative)
        if not base.is_dir():
            raise NotADirectoryError(f"{relative} is not a directory")
        skip = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"}
        lines: list[str] = []
        base_depth = len(base.parts)
        for path in sorted(base.rglob("*")):
            if any(part in skip for part in path.parts):
                continue
            if len(path.parts) - base_depth > depth:
                continue
            suffix = "/" if path.is_dir() else ""
            lines.append(str(path.relative_to(self.root)) + suffix)
        return "\n".join(lines[:600]) or "(empty)"

    # -- commands -----------------------------------------------------------

    def check_command(self, command: str) -> None:
        if not self.allowed_commands:
            return
        stripped = command.strip()
        for allowed in self.allowed_commands:
            if stripped == allowed or stripped.startswith(allowed + " "):
                return
        raise PolicyViolation(
            f"command {command!r} is not on the allowed list: "
            + ", ".join(self.allowed_commands)
        )

    def run(self, command: str, *, timeout: int = 600) -> CommandResult:
        self.check_command(command)
        try:
            proc = subprocess.run(  # noqa: S603 - command is policy-checked above
                shlex.split(command),
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            return CommandResult(command, 127, "", str(exc))
        except subprocess.TimeoutExpired:
            return CommandResult(command, 124, "", f"timed out after {timeout}s")
        return CommandResult(command, proc.returncode, proc.stdout, proc.stderr)


def _clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return text[:half] + f"\n\n... [{len(text) - limit} chars omitted] ...\n\n" + text[-half:]
