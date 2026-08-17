"""Reviewer: the quality gate, and the only station that talks to GitHub.

Reads the plan, the tests, and the diff; confirms the suite is green; then
returns a verdict of approve, request_changes, or reject. Its report is posted
to the pull request as a review. The merge itself waits for a human.
"""

from __future__ import annotations

from .base import Agent

VALID_VERDICTS = ("approve", "request_changes", "reject")


class Reviewer(Agent):
    role = "reviewer"
    output_key = "review"
    input_keys = ("issue", "plan", "tests", "implementation")
    read_only = True
    can_run_commands = True

    def normalize_verdict(self, raw: object) -> str:
        """Coerce whatever the model returned into a verdict the line understands."""
        value = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
        if value in VALID_VERDICTS:
            return value
        if value in {"approved", "lgtm", "ship"}:
            return "approve"
        if value in {"changes_requested", "needs_work", "rework"}:
            return "request_changes"
        # Unknown or absent verdict is not an approval.
        return "request_changes"
