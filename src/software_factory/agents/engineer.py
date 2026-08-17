"""Engineer: the one in the lunch room with a cup of coffee.

Does not build product. Watches the line — review findings, wasted TDD cycles,
prompt gaps, model routing — and thinks about how to make the factory better.
Writes recommendations for the Factory Manager, who decides whether the work
proceeds. Every Engineer proposal is gated on a human saying yes, because these
are changes to how the factory itself works.
"""

from __future__ import annotations

from .base import Agent


class Engineer(Agent):
    role = "engineer"
    output_key = "engineer"
    input_keys = ("issue", "plan", "tests", "implementation", "review")
    # Read-only on purpose. The Engineer proposes; the factory changes only after
    # the Factory Manager and a human agree.
    read_only = True
    can_run_commands = True
