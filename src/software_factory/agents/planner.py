"""Planner: turns an issue or spec into an implementable, testable plan."""

from __future__ import annotations

from .base import Agent


class Planner(Agent):
    role = "planner"
    output_key = "plan"
    input_keys = ("issue", "policies")
    read_only = True
