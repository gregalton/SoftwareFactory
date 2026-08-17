# Example work orders

Specs you can feed the factory to watch it run end to end. Each one is sized to
finish in a single pass: small enough to be cheap, real enough that the TDD loop
actually has to do something.

| Spec | Size | Exercises |
| --- | --- | --- |
| [`task-tracker/SPEC.md`](task-tracker/SPEC.md) | ~4 steps | The full line: plan, red tests, implementation, review |

Run one without touching GitHub:

```bash
factory run --spec examples/task-tracker/SPEC.md --no-pr
```

Then read the handoffs the agents left for each other:

```bash
factory status
ls .pipelines/
```
