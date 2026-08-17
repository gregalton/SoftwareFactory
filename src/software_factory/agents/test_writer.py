"""Test-Writer: encodes the plan's acceptance criteria as failing tests.

This station owns the test suite. It writes tests and nothing else — no
implementation, not even a stub beyond what the tests need to import. Its output
must be red for the right reason before the Coder is allowed to start.
"""

from __future__ import annotations

from .base import Agent


class TestWriter(Agent):
    role = "test_writer"
    output_key = "tests"
    input_keys = ("issue", "plan")
    read_only = False
    can_run_commands = True
    # The Test-Writer may not write implementation code; it writes the spec.
    deny_write_globs = ("src/**", "lib/**", "app/**")
