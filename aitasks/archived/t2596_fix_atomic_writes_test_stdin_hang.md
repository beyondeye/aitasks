---
priority: low
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: test
status: Done
labels: [test_infrastructure, tests]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
folded_tasks: [2668]
assigned_to: dario-e@beyond-eye.com
anchor: 2503
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-21 17:04
updated_at: 2026-12-29 11:33
completed_at: 2026-12-29 11:33
archival_id: arc_690e58c4dd2cd3a6
---

## Origin

Spawned from t2517_1 during Step 8b review.

## Upstream defect

- `tests/test_atomic_task_file_writes.sh:579` — the `aitask_projects.sh: registry rewrite` case blocks forever when the test's stdin is an open pipe, because `aitask_projects.sh add` reads it.

## Diagnostic context

Seen in t2517_1's parallel `xargs` runner: the test hit a 1200 s timeout there. Alone, or with `< /dev/null`, it passes in about 2 s. Reproduced with `timeout 40 bash tests/test_atomic_task_file_writes.sh < <(sleep 45)` (rc 124, stopped at that case).

## Suggested fix

Give the test's `aitask_projects.sh` calls `< /dev/null`. Check whether `aitask_projects.sh add` should read stdin at all in a non-interactive call.

## Merged from t2668: fix hanging remove in atomic writes test


## Origin

Spawned from t2657 during Step 8b review.

## Upstream defect

- `tests/test_atomic_task_file_writes.sh:603 — calls "aitask_projects.sh remove" without --force and without redirecting stdin, so the test waits forever when stdin is an open pipe or socket`

## Diagnostic context

`remove` asks "Remove 'alpha' from registry? [y/N]" and reads the answer from stdin. The test hides the question by sending its output to `/dev/null`. When an agent started the test in the background, stdin was an open socket, and the test hung until it was stopped. With `</dev/null` it finishes in about 5 seconds.

Read in the code, not tested: with an empty stdin the answer counts as "no", so `remove` aborts and the registry is not rewritten. The next assertion, "an existing registry's mode survives a rewrite", then passes without any rewrite.

## Suggested fix

Call `remove alpha --force`, as `tests/test_projects_cmd.sh:159` does, and assert that `alpha` is gone from the registry, so that the mode check follows a real rewrite.

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t2668** (`t2668_fix_hanging_remove_in_atomic_writes_test.md`)

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:03:56Z.4d6e2b6d8a929d11ac14c3ed from=t2525_5 from_verified=yes at=2026-12-27T07:03:56Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | The call that waits seems to be `remove alpha` (line 603), not `add` (line 599). `aitask_projects.sh remove` asks for confirmation unless it gets `--force`, and the test hides that question with `>/dev/null 2>&1`.
> | 
> | Why it matters for the fix: with `< /dev/null` the removal is cancelled, so the registry is never rewritten, and the check that follows ("an existing registry's mode survives a rewrite") passes without testing anything. `remove alpha --force` ends the hang and makes that check real. On 2026-12-25, in a scratch registry, the file mode 640 was kept that way.

> **👁 note:read** id=2026-12-29T07:22:18Z.bbf83011ba18d8c95ede5e7b by=t2596 at=2026-12-29T07:22:18Z mode=explicit ids=2026-12-27T07:03:56Z.4d6e2b6d8a929d11ac14c3ed

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-29T08:55:47Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-29T08:57:02Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-29T09:25:43Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-29T09:33:39Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b8cd1ce74cebc9cc

> **✅ gate:risk_evaluated** run=2026-12-29T09:33:39Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2596/risk_evaluated_2026-12-29T09:33:39Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-29T09:34:11Z status=pass attempt=1 type=human
>
> Note: archival:arc_690e58c4dd2cd3a6
