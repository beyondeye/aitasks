---
priority: low
effort: low
depends: []
issue_type: test
status: Ready
labels: [test_infrastructure, tests]
gates: [risk_evaluated]
anchor: 2503
followup_kind: upstream_defect
created_at: 2026-12-21 17:04
updated_at: 2026-12-21 17:04
---

## Origin

Spawned from t2517_1 during Step 8b review.

## Upstream defect

- `tests/test_atomic_task_file_writes.sh:579` — the `aitask_projects.sh: registry rewrite` case blocks forever when the test's stdin is an open pipe, because `aitask_projects.sh add` reads it.

## Diagnostic context

Seen in t2517_1's parallel `xargs` runner: the test hit a 1200 s timeout there. Alone, or with `< /dev/null`, it passes in about 2 s. Reproduced with `timeout 40 bash tests/test_atomic_task_file_writes.sh < <(sleep 45)` (rc 124, stopped at that case).

## Suggested fix

Give the test's `aitask_projects.sh` calls `< /dev/null`. Check whether `aitask_projects.sh add` should read stdin at all in a non-interactive call.
