# Pipeline contracts

Agents never call each other. Every handoff is a file in `.pipelines/`, which is
gitignored and wiped at the start of every session or issue. It is a clipboard on
the shop floor, not a database.

Two properties follow from that, and they are the reason for the design:

- **Every handoff is inspectable.** When a run goes wrong you read the artifacts
  in order and see exactly where the reasoning went sideways.
- **Every station is re-runnable.** Given the same upstream files, a station can
  be run again — with a different model, a different prompt, a different
  temperature — without re-running the whole line.

## Artifacts

| File | Written by | Read by | Contents |
| --- | --- | --- | --- |
| `00-issue.md` | orchestrator | everyone | The raw work order: a spec file, a GitHub issue body, or inline text |
| `01-policies.md` | Factory Manager | all stations | Acceptance criteria, scope boundaries, definition of done, risks |
| `02-plan.md` | Planner | Test-Writer, Coder, Reviewer | Ordered testable steps, file manifest, edge cases, out-of-scope list |
| `03-tests.md` | Test-Writer | Coder, Reviewer | Criterion-to-test mapping, observed red failures, notes for the Coder |
| `04-implementation.md` | Coder | Reviewer | Changes file by file, final test output, anything flagged upstream |
| `05-review.md` | Reviewer | Engineer, humans, the PR | Findings by severity, verdict, evidence |
| `06-engineer-notes.md` | Engineer | Factory Manager, humans | Ranked recommendations with observation, change, effect, risk |
| `state.json` | orchestrator | `factory status` | Run id, phase, cycle counts, approvals, event history |
| `transcripts/<role>.md` | every station | humans | Append-only record of what each station submitted |

## `state.json`

```json
{
  "run_id": "20260817-113045",
  "issue_ref": "spec:SPEC.md",
  "phase": "review",
  "started_at": "2026-08-17T11:30:45-0500",
  "updated_at": "2026-08-17T11:41:02-0500",
  "tdd_cycles": 2,
  "rework_rounds": 1,
  "verdict": "request_changes",
  "approvals": {
    "plan_accepted": { "approved": true, "note": "...", "at": "..." },
    "tests_accepted": { "approved": true, "note": "...", "at": "..." },
    "final_review_and_merge": { "approved": false, "note": "...", "at": "..." }
  },
  "history": [
    { "at": "...", "phase": "intake", "message": "work order accepted: ..." }
  ]
}
```

## Metadata contract

`submit_artifact` carries a `metadata` object alongside the markdown report. The
markdown is for humans and downstream agents; the metadata is what the
orchestrator branches on. Fields it acts on:

| Station | Field | Effect |
| --- | --- | --- |
| Factory Manager | `decision` | `accept` lets the line continue; anything else blocks the run |
| Test-Writer | `tests_fail_as_expected` | `false` blocks the run — a green suite before implementation means the tests assert nothing |
| Coder | `tests_pass` | `false` triggers another TDD cycle, up to `max_tdd_cycles` |
| Reviewer | `verdict` | `request_changes` sends work back to the Coder, bounded by `max_rework_rounds`; unrecognised values are treated as `request_changes`, never as approval |
| Engineer | `top_priority`, `recommendations` | Shown at the human approval gate |

An absent or unparseable field is never read as approval. The line fails closed.

## Phases

`initialized → intake → planning → test_writing → implementation → review →
awaiting_approval → retrospective → complete`

A run can stop at `blocked` from any phase, with `blocked_on` naming the reason:
`plan_rejected`, `tests_not_red`, `tests_rejected`, `awaiting_human_approval`,
`merge_rejected`.
