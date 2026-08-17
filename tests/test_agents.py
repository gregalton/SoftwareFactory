from __future__ import annotations

from pathlib import Path

from fakes import ScriptedProvider, submit, tool

from software_factory.agents import Coder, Planner, Reviewer
from software_factory.config import load_config
from software_factory.pipeline import Pipeline


def _wire(factory_root: Path, cls, script):
    config = load_config(factory_root, load_env=False)
    pipeline = Pipeline(factory_root / ".pipelines")
    pipeline.reset(issue_ref="issue-1")
    agent = cls(config, pipeline, provider=ScriptedProvider(script))
    return agent, pipeline


def test_agent_writes_its_pipeline_artifact(factory_root: Path) -> None:
    planner, pipeline = _wire(
        factory_root, Planner, [submit("## Plan\n\n1. Do the thing", "one step")]
    )
    result = planner.run("plan this")
    assert result.ok
    assert result.summary == "one step"
    assert "Do the thing" in pipeline.read("plan")


def test_agent_uses_tools_then_submits(factory_root: Path) -> None:
    coder, pipeline = _wire(
        factory_root,
        Coder,
        [
            tool("write_file", path="src/thing.py", content="value = 7\n"),
            tool("read_file", path="src/thing.py"),
            submit("wrote src/thing.py", "done", tests_pass=True),
        ],
    )
    result = coder.run("implement")
    assert result.metadata["tests_pass"] is True
    assert (factory_root / "src" / "thing.py").read_text() == "value = 7\n"
    assert result.turns == 3


def test_policy_violations_are_returned_to_the_model_not_raised(factory_root: Path) -> None:
    (factory_root / "tests" / "test_spec.py").write_text("def test_a(): assert False\n")
    coder, _ = _wire(
        factory_root,
        Coder,
        [
            tool("write_file", path="tests/test_spec.py", content="def test_a(): pass\n"),
            submit("could not weaken the test, reporting instead", tests_pass=False),
        ],
    )
    result = coder.run("implement")
    # The test file is untouched and the agent got a chance to adapt.
    assert "assert False" in (factory_root / "tests" / "test_spec.py").read_text()
    assert result.metadata["tests_pass"] is False


def test_prose_without_submit_is_kept_but_flagged(factory_root: Path) -> None:
    from software_factory.providers.base import Completion

    planner, pipeline = _wire(factory_root, Planner, [Completion(text="# Plan\n\nsomething")])
    result = planner.run("plan this")
    assert result.metadata["submitted_via"] == "prose_fallback"
    assert "something" in pipeline.read("plan")


def test_unknown_verdict_never_counts_as_approval(factory_root: Path) -> None:
    reviewer, _ = _wire(factory_root, Reviewer, [submit("looks fine")])
    assert reviewer.normalize_verdict("looks good to me??") == "request_changes"
    assert reviewer.normalize_verdict(None) == "request_changes"
    assert reviewer.normalize_verdict("LGTM") == "approve"
    assert reviewer.normalize_verdict("Request-Changes") == "request_changes"


def test_read_only_agents_get_no_write_tool(factory_root: Path) -> None:
    reviewer, _ = _wire(factory_root, Reviewer, [submit("x")])
    names = {spec.name for spec in reviewer.tool_specs()}
    assert "write_file" not in names
    assert "run_command" in names  # it must be able to run the suite itself
