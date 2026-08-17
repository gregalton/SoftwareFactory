from __future__ import annotations

from pathlib import Path

import pytest

from software_factory.pipeline import Pipeline, PipelineError


def test_reset_wipes_previous_run(tmp_path: Path) -> None:
    pipeline = Pipeline(tmp_path / ".pipelines")
    pipeline.reset(issue_ref="issue-1")
    pipeline.write("plan", "old plan")
    assert "old plan" in pipeline.read("plan")

    pipeline.reset(issue_ref="issue-2")
    assert pipeline.read("plan") == ""
    assert pipeline.read_state()["issue_ref"] == "issue-2"


def test_missing_required_artifact_is_an_error(tmp_path: Path) -> None:
    pipeline = Pipeline(tmp_path / ".pipelines")
    pipeline.reset(issue_ref="issue-1")
    with pytest.raises(PipelineError):
        pipeline.read("review", required=True)


def test_context_for_wraps_each_artifact(tmp_path: Path) -> None:
    pipeline = Pipeline(tmp_path / ".pipelines")
    pipeline.reset(issue_ref="issue-1")
    pipeline.write("plan", "step one")
    pipeline.write("tests", "test one")
    context = pipeline.context_for("plan", "tests", "review")
    assert '02-plan.md' in context
    assert '03-tests.md' in context
    assert "05-review.md" not in context  # empty artifacts are skipped


def test_approvals_and_history_are_recorded(tmp_path: Path) -> None:
    pipeline = Pipeline(tmp_path / ".pipelines")
    pipeline.reset(issue_ref="issue-1")
    pipeline.record_approval("final_review_and_merge", approved=False, note="not yet")
    pipeline.log_event("review", "reviewed the diff")

    state = pipeline.read_state()
    assert state["approvals"]["final_review_and_merge"]["approved"] is False
    assert state["phase"] == "review"
    assert state["history"][-1]["message"] == "reviewed the diff"
