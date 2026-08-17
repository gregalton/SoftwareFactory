# Software Factory

A small, opinionated implementation of the **software factory** pattern: a
Factory Manager who sets policy and delegates, a test-driven production line of
specialist agents, and an Engineer in the lunch room who watches the line and
thinks about how to make it better.

The premise is that the interesting problem in AI engineering is no longer "can a
model write this function" — it's **how you organize a set of agents so the thing
they produce provably complies with the specification**. This repository is one
answer, structured so it is cheap to change as the pattern keeps evolving.

---

## The floor plan

```
                            ┌──────────────────────┐
   work order  ───────────► │   FACTORY MANAGER    │  sets policy, delegates,
   (spec / issue / text)    │      (Opus 5)        │  accepts or rejects work
                            └──────────┬───────────┘
                                       │  01-policies.md
                    ┌──────────────────┼──────────────────┐
                    ▼                                     │
            ┌───────────────┐                             │  ┌───────────────┐
            │    PLANNER    │  02-plan.md                 │  │   ENGINEER    │
            │   (Opus 5)    │                             │  │   (Opus 5)    │
            └───────┬───────┘                             │  │               │
                    ▼                                     │  │  in the lunch │
            ┌───────────────┐                             │  │  room, coffee │
            │  TEST-WRITER  │  03-tests.md   ← must be RED │  │  in hand,     │
            │   (Opus 5)    │                             │  │  watching     │
            └───────┬───────┘                             │  └───────┬───────┘
                    ▼                                     │          │
            ┌───────────────┐                             │          │
            │     CODER     │  04-implementation.md       │          │
            │  (Haiku 4.5)  │  ← drives the suite GREEN   │          │
            └───────┬───────┘     (bounded loop)          │          │
                    ▼                                     │          │
            ┌───────────────┐                             │          │
            │   REVIEWER    │  05-review.md → posts a PR  │          │
            │   (Opus 5)    │    review, returns a verdict│          │
            └───────┬───────┘                             │          │
                    ▼                                     │          ▼
        ╔═══════════════════════╗                         │  06-engineer-notes.md
        ║  HUMAN APPROVAL       ║  review + merge         │          │
        ╚═══════════╤═══════════╝                         │          │
                    ▼                                     │  ╔═══════════════════╗
                  merge                                   └──║  HUMAN APPROVAL   ║
                                                             ║  improve the line ║
                                                             ╚═══════════════════╝
```

Every arrow is a **file in `.pipelines/`**. No agent calls another agent.

---

## The roles

### Factory Manager
Runs the floor. Turns a work order into a policy briefing — acceptance criteria,
scope boundaries, definition of done, risks — then delegates and makes the
judgment calls: *is this plan implementable and in scope? do these tests really
encode the spec? should the Engineer's proposal proceed?* It writes no code.

The Manager is accountable for one thing: **what leaves the factory complies with
the specification it was built against.** Not "looks reasonable" — complies. TDD
is how that guarantee is manufactured rather than asserted.

### Planner
Reads the repository, then turns the work order into ordered, independently
testable steps, each with a concrete acceptance criterion, plus a file manifest,
the edge cases that matter, and an explicit out-of-scope list. Writes no code —
a plan with code in it anchors the Coder before the tests exist.

### Test-Writer
Owns the test suite and writes nothing else. Converts the plan's acceptance
criteria into tests, then **proves the suite is red for the right reason**: a
missing feature, not a typo or a bad import. A suite that passes before any
implementation exists means the tests assert nothing, and the run is blocked.

### Coder
Makes the failing tests pass, and changes nothing else. Deliberately the cheapest
model on the line (Haiku 4.5 by default) because the job is tightly constrained:
the tests are the specification, the plan is the scope, and the write policy
physically blocks it from editing either. When a test looks wrong, the Coder
**reports it upstream instead of "fixing" it** — that one constraint is what lets
a fast, cheap model be trusted here.

### Reviewer
The quality gate, and the only station that touches the remote. Checks that the
tests actually cover the plan, runs the suite itself rather than trusting the
Coder, reads the diff for scope creep and for green-by-cheating, and returns
`approve` / `request_changes` / `reject`. `request_changes` sends work back to the
Coder, bounded by policy. Its report is posted to the pull request as a review.

### Engineer — the one in the lunch room
Modeled on the GE engineers Greg met on his first job out of high school: sitting
in the lunch room with a cup of coffee, watching the factory run, thinking about
how to make it better.

The Engineer builds no product and has **read-only access, deliberately**. Every
station on the line is heads-down on one issue; the Engineer is the only one
looking at *the line itself* — recurring review findings, wasted TDD cycles,
prompt gaps, weak tests, whether each station is on the right model. It brings
ranked recommendations (observation → specific change → expected effect → risk)
to the Factory Manager, who decides whether the work proceeds.

**Both the Engineer's proposals and the final merge require a human to say yes.**
The factory may build software autonomously. It may not ship it, and it may not
rewrite its own rules, without a person in the loop.

---

## Why `.pipelines/`

Agents share context through files in a gitignored `.pipelines/` directory, wiped
at the start of every session or issue. It is a work order on a clipboard, not a
database. Two properties follow, and they are the whole reason for the design:

- **Every handoff is inspectable.** When a run goes wrong you read the artifacts
  in order and see exactly where the reasoning went sideways. Debugging a
  multi-agent system with no paper trail is misery.
- **Every station is re-runnable.** Given the same upstream files, a station can
  be re-run with a different model, prompt, or temperature without re-running the
  line. That is what makes experimenting on the factory cheap — and a factory you
  can't cheaply experiment on will not improve.

See [`docs/PIPELINE_CONTRACTS.md`](docs/PIPELINE_CONTRACTS.md) for the artifact
table, the `state.json` shape, and the metadata contract.

---

## Getting started

```bash
git clone https://github.com/gregalton/SoftwareFactory.git
cd SoftwareFactory
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env      # then fill in ANTHROPIC_API_KEY and PULL_REQUEST_TOKEN
factory config            # confirms what resolved, and which keys are missing
```

Run the bundled demo spec without touching GitHub:

```bash
factory run --spec examples/task-tracker/SPEC.md --no-pr
```

Then read what the agents left for each other:

```bash
factory status
ls .pipelines/
cat .pipelines/02-plan.md
```

### Commands

| Command | What it does |
| --- | --- |
| `factory run --spec FILE` | Run a spec file through the line |
| `factory run --issue 42` | Pull GitHub issue #42 and run it |
| `factory run --text "..."` | Run an inline work order |
| `factory run ... --no-pr` | Review locally, never touch the remote |
| `factory run ... --skip-engineer` | Skip the retrospective |
| `factory engineer` | Send the Engineer to look at the factory, no build |
| `factory status` | Where the current run stands, from `.pipelines/state.json` |
| `factory config` | The resolved configuration and which keys are missing |

---

## Configuration

Three layers, highest priority first: **environment variables** →
**`factory.yaml`** → **built-in defaults**. Roles are stable; model choices are
not. Moving the Coder from Haiku to Opus must never require a code change.

### Default roster

| Station | Provider | Model | Why |
| --- | --- | --- | --- |
| Factory Manager | anthropic | `claude-opus-5` | Judgment calls, policy |
| Planner | anthropic | `claude-opus-5` | Decomposition is where quality is won |
| Test-Writer | anthropic | `claude-opus-5` | Weak tests defeat the whole design |
| Coder | anthropic | `claude-haiku-4-5` | Tightly constrained work, run in a loop |
| Reviewer | anthropic | `claude-opus-5` | Last line of defense |
| Engineer | anthropic | `claude-opus-5` | Open-ended reasoning about the system |

Anthropic is the default provider for every agent. Override per station in
`factory.yaml` or with env vars — `CODER_MODEL`, `PLANNER_PROVIDER`,
`REVIEWER_TEMPERATURE`, and so on:

```bash
CODER_MODEL=claude-sonnet-4-5 factory run --spec examples/task-tracker/SPEC.md
```

Adding a provider is one class satisfying the `Provider` protocol in
`src/software_factory/providers/base.py`, plus a `register_provider()` call.

### Policies

`factory.yaml` holds the Factory Manager's standing policies, enforced in code
rather than by asking a model nicely:

- **`tdd`** — tests before code; `coder_may_not_edit` globs; require a red suite
  before implementation; require green before review
- **`scope`** — plan adherence, ceilings on files and lines changed
- **`review`** — the verdict vocabulary and how many rework rounds are allowed
- **`approval_gates`** — which gates are `human` and which the Manager decides
- **`guardrails`** — the command allowlist and paths no agent may touch (`.env`,
  `.git/**`, CI workflows)

Policy is enforced in `workspace.py`, so a violation returns an error *to the
model* — which then has to adapt or report upstream. It is not a crash, and it is
not a suggestion.

### Environment variables

`.env` is gitignored; `.env.example` documents every variable. The one that needs
explaining:

**`PULL_REQUEST_TOKEN`** — a fine-grained personal access token, scoped to the
target repository, needed for the Reviewer to push branches, open PRs, and post
reviews:

| Permission | Access |
| --- | --- |
| Contents | Read and write |
| Pull requests | Read and write |
| Issues | Read and write (read issues, post comments) |

Without it the line still runs end to end with `--no-pr`; the review just stays
local.

---

## How the guarantee is actually enforced

The interesting parts of this design are the places where the line **fails
closed**:

- A missing or unparseable `verdict` from the Reviewer is treated as
  `request_changes`, never as approval.
- A green suite before implementation blocks the run instead of sailing through.
- The Coder cannot write to test paths — not "is instructed not to". The tool
  call is refused and it must report the problem upstream.
- The Reviewer has no write access at all, so it cannot quietly fix what it found.
- `.env`, `.git/**`, and CI workflows are unreachable from every station.
- TDD cycles and rework rounds are both bounded, so a confused line escalates to
  a human instead of burning tokens forever.
- Deferred approval (no TTY, nobody watching) is not approval — the merge simply
  does not happen.

---

## Layout

```
factory.yaml                  policies + agent roster
.env.example                  every environment variable, documented
prompts/                      one versioned prompt per station — the Engineer
                              proposes edits here
src/software_factory/
  cli.py                      run / engineer / status / config
  config.py                   the three-layer configuration resolver
  orchestrator.py             the shop floor run loop and the gates
  pipeline.py                 .pipelines/ artifacts and run state
  workspace.py                guarded file + command access (policy lives here)
  approvals.py                human-in-the-loop gates
  git_ops.py                  git, PRs, posted reviews, merges
  providers/                  Provider protocol + Anthropic implementation
  agents/                     the six stations
examples/task-tracker/SPEC.md a demo work order sized for one pass
docs/PIPELINE_CONTRACTS.md    the handoff contracts in detail
tests/                        the factory's own tests, no network or spend
```

Run the factory's own suite:

```bash
pytest -q
```

The tests use a scripted provider, so the whole line — including the gates, the
bounded loops, and the policy refusals — is exercised without an API call.

---

## On continual improvement

This is version one of a pattern that has already changed shape several times and
will change again. A few things are built in to make that pleasant rather than
painful:

- **Prompts are files, not strings in code.** The Engineer can propose a one-line
  prompt change and a human can read the diff.
- **Every station is re-runnable from `.pipelines/`.** Try a different model on
  just the Planner without paying for the whole line.
- **The roster is data.** Adding or removing a station is a prompt file, a small
  class, and an entry in `factory.yaml`.
- **The Engineer's approved recommendations accumulate** in
  `docs/engineer-notebook.md` — the factory's institutional memory, so the same
  lesson is not relearned every session.

The factory that never changes is the factory that stops being interesting.
