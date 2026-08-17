"""The line's control flow: gates fail closed, cycles are bounded."""

from __future__ import annotations

from pathlib import Path

from fakes import ScriptedProvider, submit

from software_factory.approvals import ApprovalGate, ApprovalRequest, ApprovalResponse, Decision
from software_factory.config import load_config
from software_factory.orchestrator import Factory, _as_bool, _slugify
from software_factory.pipeline import Pipeline


class RecordingGate(ApprovalGate):
    def __init__(self, decision: Decision) -> None:
        self.decision = decision
        self.seen: list[str] = []

    def request(self, req: ApprovalRequest) -> ApprovalResponse:
        self.seen.append(req.gate)
        return ApprovalResponse(req.gate, self.decision, "recorded")


def _factory(factory_root: Path, script, gate) -> Factory:
    config = load_config(factory_root, load_env=False)
    pipeline = Pipeline(factory_root / ".pipelines")
    factory = Factory(config, gate=gate, pipeline=pipeline)
    provider = ScriptedProvider(script)
    factory._station = lambda cls: cls(config, pipeline, provider=provider)  # type: ignore[method-assign]
    return factory


def test_a_rejected_plan_stops_the_line(factory_root: Path) -> None:
    gate = RecordingGate(Decision.APPROVED)
    factory = _factory(
        factory_root,
        [
            submit("briefing", "criteria set"),          # factory manager
            submit("a plan", "the plan"),                # planner
            submit("no", "out of scope", decision="reject"),  # manager decision
        ],
        gate,
    )
    report = factory.run(issue_ref="issue-1", issue_body="do a thing", open_pr=False)
    assert report.blocked_on == "plan_rejected"
    assert "coder" not in report.results
    assert gate.seen == []  # never reached the merge gate


def test_a_green_suite_before_implementation_blocks_the_run(factory_root: Path) -> None:
    factory = _factory(
        factory_root,
        [
            submit("briefing"),
            submit("a plan"),
            submit("ok", decision="accept"),
            submit("tests written", tests_fail_as_expected=False),
        ],
        RecordingGate(Decision.APPROVED),
    )
    report = factory.run(issue_ref="issue-1", issue_body="do a thing", open_pr=False)
    assert report.blocked_on == "tests_not_red"
    assert "coder" not in report.results


def test_deferred_approval_leaves_the_merge_undone(factory_root: Path) -> None:
    gate = RecordingGate(Decision.DEFERRED)
    factory = _factory(
        factory_root,
        [
            submit("briefing"),
            submit("a plan"),
            submit("ok", decision="accept"),
            submit("tests", tests_fail_as_expected=True),
            submit("ok", decision="accept"),
            submit("implemented", tests_pass=True),
            submit("review", verdict="approve"),
        ],
        gate,
    )
    report = factory.run(
        issue_ref="issue-1", issue_body="do a thing", open_pr=False, skip_engineer=True
    )
    assert report.verdict == "approve"
    assert report.merged is False
    assert report.blocked_on == "awaiting_human_approval"
    assert gate.seen == ["final_review_and_merge"]


def test_rework_rounds_are_bounded(factory_root: Path) -> None:
    # Reviewer always requests changes; policy allows 2 rework rounds.
    script = [
        submit("briefing"),
        submit("a plan"),
        submit("ok", decision="accept"),
        submit("tests", tests_fail_as_expected=True),
        submit("ok", decision="accept"),
        submit("implemented", tests_pass=True),
    ]
    for _ in range(6):
        script.append(submit("please fix", verdict="request_changes"))
        script.append(submit("fixed", tests_pass=True))

    factory = _factory(factory_root, script, RecordingGate(Decision.REJECTED))
    report = factory.run(
        issue_ref="issue-1", issue_body="do a thing", open_pr=False, skip_engineer=True
    )
    assert report.rework_rounds == 2
    assert report.verdict == "request_changes"
    assert report.merged is False


def test_metadata_coercion_fails_closed() -> None:
    assert _as_bool(True) is True
    assert _as_bool("green") is True
    assert _as_bool("red") is False
    assert _as_bool("maybe", default=None) is None
    assert _as_bool(None, default=False) is False


def test_branch_slugs_are_git_safe() -> None:
    assert _slugify("issue-12: Add the Thing!") == "issue-12-add-the-thing"
    assert _slugify("***") == "issue"
