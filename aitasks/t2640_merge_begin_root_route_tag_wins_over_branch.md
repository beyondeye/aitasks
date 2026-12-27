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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:04:01Z.17f0d0ec267b904b67214c56 from=t2525_5 from_verified=yes at=2026-12-27T07:04:01Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | The suggested `-m "Merge branch '<b>' into <out>"` would change the commit message for the most common case. Git leaves out the "into" part when the target is `main`: `git merge feat` on `main` gives "Merge branch 'feat'", and on another branch "Merge branch 'feat' into other" (checked with the installed Git on 2026-12-27). `merge.suppressDest` can change which targets are left out.
> | 
> | `git fmt-merge-msg`, or leaving out "into" for `main` and `master`, would keep the message as it is today.
