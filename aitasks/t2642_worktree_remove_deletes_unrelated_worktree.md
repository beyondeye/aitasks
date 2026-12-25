---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [task-workflow, worktree, git]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-24 19:09
updated_at: 2026-12-25 11:02
---

## Origin

Spawned from t2510_4 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_task_worktree.sh:505 — remove without --branch also removes whatever sits at aiwork/<task_name>, including a clean worktree registered for another branch, with its ignored files`

## Diagnostic context

Without `--branch`, `remove` adds the conventional directory `aiwork/<task_name>` to its candidates even when that directory is registered for a different branch. A clean worktree there is removed, and its git-ignored files go with it. With `--branch`, the conventional directory is not added; t2510_4 made the merge broker's `cleanup` pass the recorded source as `--branch` for merges in a linked worktree, which avoids the problem on that route only.

## Suggested fix

Add the conventional directory only when it is not registered for another branch, and otherwise report it as preserved. Keep the case the fallback exists for (a leftover directory of this task) and cover both in `tests/test_task_worktree_helper.sh`.
