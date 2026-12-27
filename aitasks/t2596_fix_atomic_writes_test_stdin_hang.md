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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:03:56Z.4d6e2b6d8a929d11ac14c3ed from=t2525_5 from_verified=yes at=2026-12-27T07:03:56Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | The call that waits seems to be `remove alpha` (line 603), not `add` (line 599). `aitask_projects.sh remove` asks for confirmation unless it gets `--force`, and the test hides that question with `>/dev/null 2>&1`.
> | 
> | Why it matters for the fix: with `< /dev/null` the removal is cancelled, so the registry is never rewritten, and the check that follows ("an existing registry's mode survives a rewrite") passes without testing anything. `remove alpha --force` ends the hang and makes that check real. On 2026-12-25, in a scratch registry, the file mode 640 was kept that way.
