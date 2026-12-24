---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, worktree, git]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-24 19:09
updated_at: 2026-12-24 19:09
---

## Origin

Spawned from t2510_4 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_merge_task.sh:455 — in the main checkout, begin merges the short branch name, so a same-named tag wins over the task branch`

## Diagnostic context

`git merge <name>` prefers a tag over a branch of the same short name. t2510_4 reproduced this for merges in a linked worktree: the tag's content was merged and the task's commit was missing, while `begin` answered `MERGE_OK`. Those merges now use `refs/heads/<branch>`. The route in the main checkout still runs `git merge "$task_branch"`; it was left unchanged on purpose, as it was outside that task.

## Suggested fix

Merge `refs/heads/<branch>` there too, with `-m "Merge branch '<b>' into <out>"` so the commit message stays the same. The linked-worktree branch of the same `if` already does this. Case W9 in `tests/test_merge_lock_broker.sh` has a fixture with such a tag.
