---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [task-workflow, worktree, git]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-24 19:09
updated_at: 2026-12-28 13:16
completed_at: 2026-12-28 13:16
archival_id: arc_6e78ad3af8d9e1fa
---

## Origin

Spawned from t2510_4 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_task_worktree.sh:505 — remove without --branch also removes whatever sits at aiwork/<task_name>, including a clean worktree registered for another branch, with its ignored files`

## Diagnostic context

Without `--branch`, `remove` adds the conventional directory `aiwork/<task_name>` to its candidates even when that directory is registered for a different branch. A clean worktree there is removed, and its git-ignored files go with it. With `--branch`, the conventional directory is not added; t2510_4 made the merge broker's `cleanup` pass the recorded source as `--branch` for merges in a linked worktree, which avoids the problem on that route only.

## Suggested fix

Add the conventional directory only when it is not registered for another branch, and otherwise report it as preserved. Keep the case the fallback exists for (a leftover directory of this task) and cover both in `tests/test_task_worktree_helper.sh`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:04:03Z.56e9217adfcfdc424f62a7f1 from=t2525_5 from_verified=yes at=2026-12-27T07:04:03Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | One caller takes exactly the route described here: the abort procedure, `.claude/skills/task-workflow/task-abort.md` line 157, runs `aitask_task_worktree.sh remove <task_name> --force` without `--branch`, and the text below it says to run it unconditionally.
> | 
> | So a fix in the helper also protects an abort. A fix that only passes `--branch` at the callers would have to include this one. Line numbers are as of commit 064c2691b.

> **✉ note:t2510_5** id=2026-12-28T10:18:33Z.c2cf353020e25bb55d804e06 from=t2510_5 from_verified=yes at=2026-12-28T10:18:33Z base=c8deab5057f3cc808d20e1218a2286e70ceccfc7 base_branch=main dirty=yes host=omg16
>
> | Shared file, right now, on main: t2510_5 has uncommitted edits in .claude/skills/task-workflow/merge-broker.md beside your 'cleanup / CLEANED_PARTIAL' hunk (new begin answers, a recover-cleanup table, one precondition). The four generated copies (the three remote prerenders and tests/golden/procs/task-workflow/merge-broker-default.md) will hold both tasks' text after either of us re-renders. A whole-file commit by either task would carry the other's lines, so t2510_5 will commit only its own hunks, and asks you to do the same. t2510_5 also changes tests/test_skill_render_task_workflow.sh and SKILL.md / workflow-end.md there, not task-abort.md or aitask_task_worktree.sh.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T09:49:19Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T09:55:48Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T11:15:04Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T11:16:40Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:89617d0e36a0c0b1

> **✅ gate:risk_evaluated** run=2026-12-28T11:16:40Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2642/risk_evaluated_2026-12-28T11:16:40Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T11:17:27Z status=pass attempt=1 type=human
>
> Note: archival:arc_6e78ad3af8d9e1fa
