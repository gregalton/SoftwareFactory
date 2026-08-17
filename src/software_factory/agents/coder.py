"""Coder: makes the failing tests pass, and changes nothing else.

Deliberately the cheapest model on the line. The tests are the specification,
the plan is the scope, and the Coder is forbidden from editing either. When a
test looks wrong, the Coder reports it upstream instead of "fixing" it — that
constraint is what keeps a fast, cheap model honest.
"""

from __future__ import annotations

from .base import Agent


class Coder(Agent):
    role = "coder"
    output_key = "implementation"
    input_keys = ("plan", "tests")
    read_only = False
    can_run_commands = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # Sourced from policy so the Factory Manager, not the class, decides.
        policy_globs = self.config.policy("tdd", "coder_may_not_edit", default=[])
        self.workspace.deny_write_globs = list(policy_globs)
        self.deny_write_globs = tuple(policy_globs)
