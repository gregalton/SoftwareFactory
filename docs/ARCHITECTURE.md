# Architecture

## The shape of the thing

```
CLI (cli.py)
  └── FactoryConfig (config.py)          three-layer resolution: env > yaml > defaults
  └── Factory (orchestrator.py)          the run loop and the gates
        ├── Pipeline (pipeline.py)       .pipelines/ artifacts + state.json
        ├── ApprovalGate (approvals.py)  human-in-the-loop
        ├── GitRepo / GitHubClient       branches, PRs, posted reviews, merges
        └── Agent (agents/base.py)       one runtime, six roles
              ├── Workspace              guarded files + commands (policy lives here)
              └── Provider               anthropic by default, pluggable
```

## Design decisions and why

**Agents communicate through files, never directly.** A station reads the
artifacts left upstream and writes one artifact downstream. This makes every
handoff inspectable by a human and every station independently re-runnable, which
is what makes experimenting on the factory affordable.

**One agent runtime, six thin subclasses.** `Agent` owns the tool-use loop,
prompt assembly, artifact writing, and policy briefing. A station is a role name,
an output key, a set of input keys, and a few capability flags. Reshaping the
roster — which the pattern keeps demanding — stays cheap.

**Policy is enforced in code, not requested in prose.** `Workspace` refuses
protected-path access, per-agent write denials, and non-allowlisted commands.
Prompts explain *why* the constraint exists; the code makes it true. The Coder is
told not to edit tests **and** cannot.

**Refusals are returned to the model, not raised.** A blocked tool call comes back
as an error result inside the loop, so the agent can adapt or report the problem
upstream. Raising would end the run and lose the reasoning.

**The line fails closed at every branch.** Unrecognised metadata is never read as
approval. See the metadata contract in
[`PIPELINE_CONTRACTS.md`](PIPELINE_CONTRACTS.md).

**Prompts are versioned files.** `prompts/<role>.md` plus a generated
`<standing_policies>` block derived from live config, so an agent's briefing can
never drift from the policies actually being enforced.

**Cheap where constrained, expensive where open-ended.** The Coder is the cheapest
station because its job is the most tightly bounded — the tests are the spec and
it cannot touch them. Planning, test design, and review are where quality is
actually decided, so they get the strongest model. This is a hypothesis the
Engineer is explicitly asked to keep testing.

## Extending it

**A new provider.** Implement the `Provider` protocol in `providers/base.py`
(`complete`, `append_assistant`, `append_tool_results`), then
`register_provider("name", Factory)`. Point a station at it with
`<ROLE>_PROVIDER`.

**A new station.** Write `prompts/<role>.md`; subclass `Agent` with `role`,
`output_key`, `input_keys`, and capability flags; add an entry to `ARTIFACTS` in
`pipeline.py`, to `AGENT_ROLES` in `__init__.py`, to `DEFAULT_AGENT_MODELS`, and
to `factory.yaml`; then wire it into `Factory.run`.

**A new policy.** Add it under `policies:` in `factory.yaml`, read it with
`config.policy(...)`, and enforce it in `Workspace` or the orchestrator. If a
policy is only stated in a prompt, assume it will eventually be violated.

**A different approval channel.** Subclass `ApprovalGate` and pass it to
`Factory(config, gate=...)` — Slack, a web form, a queue. `ConsoleApprovalGate`
deliberately returns *deferred* rather than approved when there is no TTY.
