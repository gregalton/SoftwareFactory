"""Human-in-the-loop approval gates.

Two gates always require a person: the final review-and-merge decision, and any
Engineer proposal to change how the factory itself works. The factory is
allowed to build software on its own; it is not allowed to ship it, or to
rewrite its own rules, without a human saying yes.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from enum import Enum


class Decision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    DEFERRED = "deferred"


@dataclass
class ApprovalRequest:
    gate: str
    summary: str
    detail: str = ""
    default: Decision = Decision.DEFERRED


@dataclass
class ApprovalResponse:
    gate: str
    decision: Decision
    note: str = ""

    @property
    def approved(self) -> bool:
        return self.decision is Decision.APPROVED


class ApprovalGate:
    """Base class. Subclass to route approvals somewhere other than a TTY."""

    def request(self, req: ApprovalRequest) -> ApprovalResponse:  # pragma: no cover
        raise NotImplementedError


class ConsoleApprovalGate(ApprovalGate):
    """Ask on the terminal. Falls back to deferral when there is no TTY."""

    def request(self, req: ApprovalRequest) -> ApprovalResponse:
        if not sys.stdin.isatty():
            return ApprovalResponse(
                req.gate,
                Decision.DEFERRED,
                "no interactive terminal available; approval deferred to a human",
            )

        print("\n" + "=" * 72)
        print(f"APPROVAL REQUIRED — {req.gate}")
        print("=" * 72)
        print(req.summary)
        if req.detail:
            print("\n" + req.detail)
        print("-" * 72)

        while True:
            answer = input("Approve? [y]es / [n]o / [d]efer, add a note after a space: ")
            head, _, note = answer.strip().partition(" ")
            head = head.lower()
            if head in {"y", "yes"}:
                return ApprovalResponse(req.gate, Decision.APPROVED, note.strip())
            if head in {"n", "no"}:
                return ApprovalResponse(req.gate, Decision.REJECTED, note.strip())
            if head in {"d", "defer", ""}:
                return ApprovalResponse(req.gate, Decision.DEFERRED, note.strip())
            print("Please answer y, n, or d.")


class AutoApprovalGate(ApprovalGate):
    """Approve everything. For CI experiments and tests only — never for merges."""

    def __init__(self, note: str = "auto-approved (human approval disabled)") -> None:
        self.note = note

    def request(self, req: ApprovalRequest) -> ApprovalResponse:
        return ApprovalResponse(req.gate, Decision.APPROVED, self.note)


def default_gate(require_human: bool | None = None) -> ApprovalGate:
    if require_human is None:
        require_human = os.getenv("FACTORY_REQUIRE_HUMAN_APPROVAL", "1").lower() not in {
            "0",
            "false",
            "no",
        }
    return ConsoleApprovalGate() if require_human else AutoApprovalGate()
