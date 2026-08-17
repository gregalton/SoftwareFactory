"""Factory Manager: sets policy, delegates, and decides.

The Manager is a thin reasoning station rather than a builder. It is consulted
at decision points — is this plan acceptable, do these tests really encode the
spec, should this Engineer recommendation proceed — and it writes the policy
briefing that every other station receives.
"""

from __future__ import annotations

import json

from .base import Agent


class FactoryManager(Agent):
    role = "factory_manager"
    output_key = "policies"
    input_keys = ("issue",)
    read_only = True

    def issue_briefing(self) -> str:
        """The standing policy document handed to the whole line."""
        return json.dumps(
            {
                "test_command": self.config.test_command,
                "max_tdd_cycles": self.config.max_tdd_cycles,
                "policies": self.config.policies,
            },
            indent=2,
        )

    def decide(self, question: str, context_keys: tuple[str, ...]) -> tuple[bool, str]:
        """Ask the Manager a yes/no question about work in the pipeline."""
        original_inputs = self.input_keys
        original_output = self.output_key
        self.input_keys = context_keys
        self.output_key = ""  # a decision is not a pipeline artifact
        try:
            result = self.run(
                f"{question}\n\n"
                "Answer with a short justification, then call submit_artifact with "
                'metadata {"decision": "accept"} or {"decision": "reject"}.'
            )
        finally:
            self.input_keys = original_inputs
            self.output_key = original_output

        decision = str(result.metadata.get("decision", "")).strip().lower()
        accepted = decision in {"accept", "accepted", "yes", "approve", "approved"}
        return accepted, result.summary or result.artifact[:500]
