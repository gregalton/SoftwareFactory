# Work order: task tracker core

## Context

We need a small, dependency-free task store that a CLI and a future web layer can
both sit on top of. This work order covers the core library only — no CLI, no
persistence format beyond plain JSON, no server.

Build it as a new module at `src/task_tracker/store.py`, with tests in
`tests/test_task_store.py`.

## Goal

A `TaskStore` class that holds tasks in memory, can round-trip them to and from
JSON, and enforces a few rules about task state.

## Requirements

### 1. Adding tasks

- `add(title: str, *, priority: str = "normal") -> Task` appends a task and
  returns it.
- Each task has: an `id` (sequential integer starting at 1), a `title`, a
  `priority`, a `done` flag defaulting to `False`, and a `created_at` ISO-8601
  timestamp string.
- `priority` must be one of `"low"`, `"normal"`, `"high"`. Anything else raises
  `ValueError`.
- A blank or whitespace-only title raises `ValueError`.
- Titles are stored stripped of surrounding whitespace.
- Duplicate titles are allowed — two tasks can legitimately share a name.

### 2. Completing tasks

- `complete(task_id: int) -> Task` sets `done` to `True` and returns the task.
- Completing an unknown id raises `KeyError`.
- Completing an already-completed task is idempotent: it succeeds and leaves the
  task done, rather than raising.

### 3. Querying

- `list_tasks(*, include_done: bool = True) -> list[Task]` returns tasks sorted
  by priority (high, then normal, then low) and, within a priority, by ascending
  id.
- With `include_done=False`, completed tasks are excluded.
- `count_open() -> int` returns the number of tasks that are not done.

### 4. Serialization

- `to_json() -> str` produces a JSON string containing every task and the next id
  to be assigned.
- `TaskStore.from_json(text: str) -> TaskStore` reconstructs an equivalent store.
- A round trip preserves ids, titles, priorities, done flags, and timestamps, and
  the next id assigned after a round trip does not collide with an existing task.
- `from_json` on malformed JSON raises `ValueError`.

## Acceptance criteria

The work is done when:

1. Every requirement above has at least one test asserting it by observable
   behaviour.
2. Error cases — bad priority, blank title, unknown id, malformed JSON — are each
   tested explicitly.
3. Priority ordering is tested with a case where insertion order and priority
   order disagree, so the sort is genuinely exercised.
4. The round trip is tested by adding a task *after* deserializing, proving the
   id counter survived.
5. The suite passes, and the module has no third-party dependencies.

## Out of scope

CLI, file I/O, persistence to disk, due dates, tags, task deletion, editing a
task after creation, and concurrency. Do not add them, even if they seem obvious
next steps — they are the next work order.

## Notes for the Planner

`Task` can be a dataclass or a plain dict; pick one and be consistent. The
timestamp only needs to be a valid ISO-8601 string, so tests should assert its
shape rather than an exact value.
