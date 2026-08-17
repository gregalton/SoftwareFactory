"""The shop floor run loop.

One issue moves through the line like this::

    Factory Manager  policy briefing, work order
          |
       Planner       .pipelines/02-plan.md
          |          (Manager accepts the plan)
     Test-Writer     .pipelines/03-tests.md   <- must be RED
          |          (Manager accepts the tests)
        Coder        .pipelines/04-implementation.md  <- drives to GREEN
          |          (loop, bounded by max_tdd_cycles)
      Reviewer       .pipelines/05-review.md, PR + posted review
          |          (request_changes sends work back to the Coder)
   HUMAN APPROVAL    final review and merge
          |
      Engineer       .pipelines/06-engineer-notes.md
                     (recommendations -> Manager -> HUMAN APPROVAL)

Every arrow is a file in ``.pipelines/``. Nothing is passed in memory between
stations, which means any station can be re-run against the same inputs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from .agents import Coder, Engineer, FactoryManager, Planner, Reviewer, TestWriter
from .agents.base import AgentResult
from .approvals import ApprovalGate, ApprovalRequest, Decision, default_gate
from .config import FactoryConfig
from .git_ops import GitError, GitHubClient, GitRepo
from .pipeline import Pipeline

log = logging.getLogger("factory.floor")


@dataclass
class RunReport:
    """Everything that happened during one pass through the line."""

    run_id: str
    issue_ref: str
    phase: str = "initialized"
    results: dict[str, AgentResult] = field(default_factory=dict)
    verdict: str | None = None
    tdd_cycles: int = 0
    rework_rounds: int = 0
    pull_request_url: str | None = None
    merged: bool = False
    blocked_on: str | None = None
    notes: list[str] = field(default_factory=list)

    def note(self, message: str) -> None:
        log.info(message)
        self.notes.append(message)

    def tokens(self) -> dict[str, int]:
        return {
            "input": sum(r.input_tokens for r in self.results.values()),
            "output": sum(r.output_tokens for r in self.results.values()),
        }


class Factory:
    """Assembles the line and runs it."""

    def __init__(
        self,
        config: FactoryConfig,
        *,
        gate: ApprovalGate | None = None,
        pipeline: Pipeline | None = None,
    ) -> None:
        self.config = config
        self.pipeline = pipeline or Pipeline(config.pipeline_dir)
        self.gate = gate or default_gate(config.require_human_approval)
        self.git = GitRepo(config.target_repo)

    # -- station construction ----------------------------------------------

    def _station(self, cls: type) -> Any:
        return cls(self.config, self.pipeline)

    def _github(self) -> GitHubClient | None:
        token = self.config.pull_request_token()
        repository = self.config.github_repository() or self.git.slug()
        if not token or not repository:
            return None
        return GitHubClient(token=token, repository=repository)

    def _commit(self, report: RunReport, message: str) -> None:
        """Commit whatever is staged, tolerating a target that is not a git repo.

        The line is useful against a plain directory (a demo, a scratch spike);
        losing version control should degrade the run, not end it.
        """
        try:
            sha = self.git.commit_all(message)
        except GitError as exc:
            report.note(f"could not commit ({exc}); continuing without version control")
            return
        if sha:
            report.note(f"committed {sha[:8]}: {message}")

    # -- the run ------------------------------------------------------------

    def run(
        self,
        *,
        issue_ref: str,
        issue_body: str,
        branch: str | None = None,
        skip_engineer: bool = False,
        open_pr: bool = True,
    ) -> RunReport:
        run_id = self.pipeline.reset(issue_ref=issue_ref)
        report = RunReport(run_id=run_id, issue_ref=issue_ref)

        self.pipeline.write("issue", issue_body, header=f"Work order: {issue_ref}")
        self.pipeline.log_event("intake", f"work order accepted: {issue_ref}")

        # 1. Factory Manager: standing policies for this issue -------------
        manager: FactoryManager = self._station(FactoryManager)
        report.results["factory_manager"] = manager.run(
            "Read the work order. Restate it as a policy briefing for the line: the "
            "acceptance criteria you will hold the work to, the scope boundaries, the "
            "definition of done, and any risk the Planner must account for.\n\n"
            f"Standing factory configuration:\n{manager.issue_briefing()}"
        )
        report.phase = "planning"
        self.pipeline.log_event("planning", "policy briefing issued")

        # 2. Planner --------------------------------------------------------
        planner: Planner = self._station(Planner)
        report.results["planner"] = planner.run(
            "Produce an implementation plan for this work order. Break it into "
            "ordered, independently testable steps. For each step state the "
            "observable behaviour that proves it works — the Test-Writer will turn "
            "those into tests, so they must be concrete. List the files you expect "
            "to be created or changed. Do not write code."
        )

        accepted, why = manager.decide(
            "Does this plan satisfy the work order and stay inside the scope policy?",
            ("issue", "policies", "plan"),
        )
        if not accepted:
            report.phase = "blocked"
            report.blocked_on = "plan_rejected"
            report.note(f"Factory Manager rejected the plan: {why}")
            self.pipeline.log_event("blocked", "plan rejected", detail=why)
            return report
        self.pipeline.record_approval("plan_accepted", approved=True, note=why)

        # 3. Test-Writer: red first -----------------------------------------
        report.phase = "test_writing"
        self.pipeline.log_event("test_writing", "plan accepted, writing tests")

        if branch is None:
            branch = f"factory/{_slugify(issue_ref)}-{run_id}"
        try:
            self.git.create_branch(branch)
            report.note(f"working on branch {branch}")
        except GitError as exc:
            report.note(f"could not create branch ({exc}); working in place")

        test_writer: TestWriter = self._station(TestWriter)
        report.results["test_writer"] = test_writer.run(
            "Write the tests that encode this plan's acceptance criteria. Write tests "
            "only — no implementation. Then run the test suite and confirm it FAILS "
            "for the right reason: a missing feature, not a syntax error or a bad "
            "import path. Report the exact failures you observed."
        )

        require_red = self.config.policy(
            "tdd", "require_red_before_implementation", default=True
        )
        tests_are_red = _as_bool(
            report.results["test_writer"].metadata.get("tests_fail_as_expected"), default=None
        )
        if require_red and tests_are_red is False:
            report.phase = "blocked"
            report.blocked_on = "tests_not_red"
            report.note(
                "Test-Writer reported a passing suite before any implementation. "
                "Either the feature already exists or the tests assert nothing."
            )
            self.pipeline.log_event("blocked", "tests were not red before implementation")
            return report

        accepted, why = manager.decide(
            "Do these tests faithfully encode the acceptance criteria, and do they "
            "fail for the right reason?",
            ("policies", "plan", "tests"),
        )
        if not accepted:
            report.phase = "blocked"
            report.blocked_on = "tests_rejected"
            report.note(f"Factory Manager rejected the tests: {why}")
            self.pipeline.log_event("blocked", "tests rejected", detail=why)
            return report
        self.pipeline.record_approval("tests_accepted", approved=True, note=why)
        self._commit(report, f"test: acceptance tests for {issue_ref}")

        # 4. Coder -> green, bounded ----------------------------------------
        report.phase = "implementation"
        coder: Coder = self._station(Coder)
        brief = (
            "Make the failing tests pass. Implement exactly what the plan calls for "
            "and nothing more. You may not modify the tests — they are the "
            "specification. Run the test suite until it is green, then report what "
            "you changed and why."
        )

        for cycle in range(1, self.config.max_tdd_cycles + 1):
            report.tdd_cycles = cycle
            self.pipeline.update_state(tdd_cycles=cycle)
            result = coder.run(brief)
            report.results["coder"] = result
            if _as_bool(result.metadata.get("tests_pass"), default=None) is not False:
                break
            report.note(f"TDD cycle {cycle} ended red; sending the Coder back in")
            brief = (
                "The suite is still failing. Read the failures again, fix the "
                "implementation, and re-run. Do not touch the tests."
            )
        else:
            report.note(
                f"hit the {self.config.max_tdd_cycles}-cycle ceiling with a red suite"
            )

        self._commit(report, f"feat: {issue_ref}")

        # 5. Reviewer + pull request ----------------------------------------
        report.phase = "review"
        self.pipeline.log_event("review", "implementation complete, reviewing")

        github = self._github()
        try:
            base = self.git.default_branch()
        except GitError:
            base = "main"

        if open_pr and github:
            try:
                self.git.push(branch, self.config.pull_request_token())
                existing = github.find_pull_request(branch)
                pr = existing or github.open_pull_request(
                    title=f"{issue_ref}: {report.results['planner'].summary[:80]}",
                    head=branch,
                    base=base,
                    body=_pr_body(report, self.pipeline),
                )
                report.pull_request_url = pr.get("html_url")
                report.note(f"pull request: {report.pull_request_url}")
            except GitError as exc:
                report.note(f"could not open the pull request: {exc}")
        elif open_pr:
            report.note(
                "PULL_REQUEST_TOKEN or GITHUB_REPOSITORY is unset — skipping the PR. "
                "The review still runs locally."
            )

        reviewer: Reviewer = self._station(Reviewer)
        rework_limit = int(self.config.policy("review", "max_rework_rounds", default=2))

        while True:
            review_result = reviewer.run(
                "Review this change. Confirm the tests genuinely cover the plan's "
                "acceptance criteria, run the suite yourself, and check the diff for "
                "scope creep, missing edge cases, and anything that will hurt later. "
                "Then submit your report with metadata "
                '{"verdict": "approve" | "request_changes" | "reject"}.'
            )
            report.results["reviewer"] = review_result
            verdict = reviewer.normalize_verdict(review_result.metadata.get("verdict"))
            report.verdict = verdict
            self.pipeline.update_state(verdict=verdict)

            if verdict != "request_changes" or report.rework_rounds >= rework_limit:
                break

            report.rework_rounds += 1
            self.pipeline.update_state(rework_rounds=report.rework_rounds)
            report.note(f"reviewer requested changes (round {report.rework_rounds})")
            report.results["coder"] = coder.run(
                "The Reviewer requested changes. Read 05-review.md, address every "
                "finding, keep the suite green, and do not modify the tests."
            )
            self._commit(
                report,
                f"fix: address review findings for {issue_ref} "
                f"(round {report.rework_rounds})",
            )

        if github and report.pull_request_url:
            try:
                number = int(str(report.pull_request_url).rsplit("/", 1)[-1])
                github.post_review(
                    number, body=self.pipeline.read("review"), verdict=report.verdict or "comment"
                )
                report.note(f"posted the review to PR #{number}")
            except (GitError, ValueError) as exc:
                report.note(f"could not post the review: {exc}")

        # 6. Human approval gate: merge -------------------------------------
        report.phase = "awaiting_approval"
        response = self.gate.request(
            ApprovalRequest(
                gate="final_review_and_merge",
                summary=(
                    f"Issue: {issue_ref}\n"
                    f"Branch: {branch}\n"
                    f"Reviewer verdict: {report.verdict}\n"
                    f"TDD cycles: {report.tdd_cycles}, rework rounds: {report.rework_rounds}\n"
                    f"Pull request: {report.pull_request_url or '(none)'}"
                ),
                detail=report.results["reviewer"].summary,
            )
        )
        self.pipeline.record_approval(
            "final_review_and_merge",
            approved=response.approved,
            note=response.note,
        )

        if response.approved and report.verdict == "approve" and github and report.pull_request_url:
            try:
                number = int(str(report.pull_request_url).rsplit("/", 1)[-1])
                github.merge_pull_request(number, title=f"{issue_ref} (factory)")
                report.merged = True
                report.note(f"merged PR #{number}")
            except (GitError, ValueError) as exc:
                report.note(f"merge failed: {exc}")
        elif response.decision is Decision.DEFERRED:
            report.blocked_on = "awaiting_human_approval"
            report.note("merge deferred — a human still needs to decide")
        elif not response.approved:
            report.blocked_on = "merge_rejected"
            report.note(f"human declined the merge: {response.note}")

        # 7. Engineer in the lunch room -------------------------------------
        if not skip_engineer:
            report.phase = "retrospective"
            report.results["engineer"] = self.run_engineer(report)

        report.phase = "complete" if report.merged else report.phase
        self.pipeline.log_event(report.phase, "run finished", verdict=report.verdict)
        return report

    # -- the lunch room -----------------------------------------------------

    def run_engineer(self, report: RunReport | None = None) -> AgentResult:
        """Let the Engineer look at the line and propose improvements.

        Runs after a build, or standalone via ``factory engineer``. Proposals are
        routed to the Factory Manager, then to a human. The Engineer never
        changes the factory directly.
        """
        engineer: Engineer = self._station(Engineer)
        focus = ", ".join(self.config.engineer.get("focus", []))
        result = engineer.run(
            "You are in the lunch room with a cup of coffee, watching the line. "
            "Read this run's artifacts, the agent prompts under prompts/, and "
            "factory.yaml. Then write up what you would change to make this factory "
            "better — faster, cheaper, or more reliable.\n\n"
            f"Areas to look at: {focus or 'anything that slows the line down'}.\n\n"
            "For each recommendation give: the observation that prompted it, the "
            "specific change (file and what to change), the expected effect, and the "
            "risk. Rank them by payoff. Propose only; you do not have write access.\n\n"
            "Submit with metadata {\"recommendations\": <count>, \"top_priority\": "
            "\"<one line>\"}."
        )

        manager: FactoryManager = self._station(FactoryManager)
        endorsed, why = manager.decide(
            "The Engineer proposed these improvements to the factory itself. Should "
            "this work proceed? Consider payoff against risk and disruption to the "
            "line.",
            ("review", "engineer"),
        )

        response = self.gate.request(
            ApprovalRequest(
                gate="engineer_improvement_proposal",
                summary=(
                    "The Engineer proposed changes to the factory itself.\n"
                    f"Factory Manager: {'endorses' if endorsed else 'does not endorse'} — {why}\n"
                    f"Top priority: {result.metadata.get('top_priority', '(unstated)')}"
                ),
                detail=f"Full write-up: {self.pipeline.path('engineer')}",
            )
        )
        self.pipeline.record_approval(
            "engineer_improvement_proposal",
            approved=response.approved,
            note=response.note,
        )
        result.metadata["manager_endorsed"] = endorsed
        result.metadata["human_approved"] = response.approved
        if response.approved:
            self._append_notebook(result.artifact)
        return result

    def _append_notebook(self, content: str) -> None:
        """Approved recommendations go into the factory's institutional memory."""
        rel = self.config.engineer.get("notebook", "docs/engineer-notebook.md")
        path = self.config.target_repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        state = self.pipeline.read_state()
        header = (
            f"\n\n## Run {state.get('run_id', 'unknown')} — "
            f"{state.get('issue_ref', 'unknown issue')}\n\n"
        )
        with path.open("a", encoding="utf-8") as fh:
            if path.stat().st_size == 0:
                fh.write("# Engineer's notebook\n\nApproved improvements to the line.\n")
            fh.write(header + content.strip() + "\n")


def _pr_body(report: RunReport, pipeline: Pipeline) -> str:
    plan = pipeline.read("plan")[:4000]
    return (
        f"Built by the software factory (run `{report.run_id}`) for **{report.issue_ref}**.\n\n"
        f"- TDD cycles: {report.tdd_cycles}\n"
        f"- Tests were written before implementation and reviewed before coding began.\n\n"
        "<details><summary>Plan</summary>\n\n" + plan + "\n\n</details>\n\n"
        "_Merging requires human approval._"
    )


def _as_bool(value: Any, *, default: bool | None = None) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "yes", "1", "pass", "passing", "green"}:
            return True
        if low in {"false", "no", "0", "fail", "failing", "red"}:
            return False
    return default


def _slugify(text: str) -> str:
    out = "".join(ch.lower() if ch.isalnum() else "-" for ch in text)
    return "-".join(part for part in out.split("-") if part)[:40] or "issue"
