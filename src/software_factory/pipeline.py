"""The ``.pipelines/`` directory: how agents hand work to each other.

Agents never call each other directly. Each one reads the artifacts left by the
station upstream and writes its own artifact for the station downstream. That
keeps every handoff inspectable by a human and makes any single station
re-runnable without re-running the whole line.

The directory is gitignored and wiped at the start of every session or issue —
it is a work order on a clipboard, not a database.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Canonical artifact names. Numbered so that `ls` reads as the process order.
ARTIFACTS = {
    "issue": "00-issue.md",
    "policies": "01-policies.md",
    "plan": "02-plan.md",
    "tests": "03-tests.md",
    "implementation": "04-implementation.md",
    "review": "05-review.md",
    "engineer": "06-engineer-notes.md",
    "state": "state.json",
    "transcript_dir": "transcripts",
}


class PipelineError(RuntimeError):
    """Raised when a required upstream artifact is missing."""


@dataclass
class Pipeline:
    """Read/write access to the shared context directory for one run."""

    directory: Path

    # -- lifecycle ----------------------------------------------------------

    def reset(self, *, issue_ref: str, run_id: str | None = None) -> str:
        """Wipe and recreate the pipeline directory for a new session/issue."""
        if self.directory.exists():
            shutil.rmtree(self.directory)
        (self.directory / ARTIFACTS["transcript_dir"]).mkdir(parents=True, exist_ok=True)
        run = run_id or time.strftime("%Y%m%d-%H%M%S")
        self.write_state(
            {
                "run_id": run,
                "issue_ref": issue_ref,
                "phase": "initialized",
                "started_at": _now(),
                "updated_at": _now(),
                "tdd_cycles": 0,
                "rework_rounds": 0,
                "approvals": {},
                "history": [],
            }
        )
        return run

    def ensure(self) -> None:
        (self.directory / ARTIFACTS["transcript_dir"]).mkdir(parents=True, exist_ok=True)

    # -- documents ----------------------------------------------------------

    def path(self, key: str) -> Path:
        if key not in ARTIFACTS:
            raise PipelineError(f"unknown pipeline artifact {key!r}")
        return self.directory / ARTIFACTS[key]

    def write(self, key: str, content: str, *, header: str | None = None) -> Path:
        self.ensure()
        target = self.path(key)
        body = content.rstrip() + "\n"
        if header:
            body = f"# {header}\n\n_written {_now()}_\n\n{body}"
        target.write_text(body, encoding="utf-8")
        return target

    def read(self, key: str, *, required: bool = False, default: str = "") -> str:
        target = self.path(key)
        if not target.is_file():
            if required:
                raise PipelineError(
                    f"missing upstream artifact {target.name}. "
                    "Run the earlier stations first, or re-run with `factory run`."
                )
            return default
        return target.read_text(encoding="utf-8")

    def exists(self, key: str) -> bool:
        return self.path(key).is_file()

    def append_transcript(self, role: str, content: str) -> Path:
        self.ensure()
        target = self.directory / ARTIFACTS["transcript_dir"] / f"{role}.md"
        with target.open("a", encoding="utf-8") as fh:
            fh.write(f"\n\n---\n_{_now()}_\n\n{content.rstrip()}\n")
        return target

    # -- state --------------------------------------------------------------

    def read_state(self) -> dict[str, Any]:
        target = self.path("state")
        if not target.is_file():
            return {}
        try:
            return json.loads(target.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    def write_state(self, state: dict[str, Any]) -> None:
        self.ensure()
        state["updated_at"] = _now()
        self.path("state").write_text(
            json.dumps(state, indent=2, sort_keys=False) + "\n", encoding="utf-8"
        )

    def update_state(self, **changes: Any) -> dict[str, Any]:
        state = self.read_state()
        state.update(changes)
        self.write_state(state)
        return state

    def log_event(self, phase: str, message: str, **extra: Any) -> dict[str, Any]:
        state = self.read_state()
        history = state.setdefault("history", [])
        history.append({"at": _now(), "phase": phase, "message": message, **extra})
        state["phase"] = phase
        self.write_state(state)
        return state

    def record_approval(self, gate: str, *, approved: bool, note: str = "") -> None:
        state = self.read_state()
        state.setdefault("approvals", {})[gate] = {
            "approved": approved,
            "note": note,
            "at": _now(),
        }
        self.write_state(state)

    # -- context assembly ---------------------------------------------------

    def context_for(self, *keys: str) -> str:
        """Concatenate the named artifacts into one prompt-ready block."""
        chunks: list[str] = []
        for key in keys:
            body = self.read(key)
            if body.strip():
                chunks.append(
                    f"<pipeline_artifact name=\"{ARTIFACTS[key]}\">\n{body.strip()}\n</pipeline_artifact>"
                )
        return "\n\n".join(chunks)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")
