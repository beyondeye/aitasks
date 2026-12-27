---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [bash_scripts, concurrency]
gates: [risk_evaluated]
anchor: 2170
followup_kind: upstream_defect
created_at: 2026-12-23 12:36
updated_at: 2026-12-23 12:36
---

## Origin

Spawned from t2605 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/frontmatter_patch.py:230` — `append` and `remove` replace the whole task file without the task's note or gate lock, so they can lose a note or gate record appended at the same time

## Diagnostic context

`ait update`, `ait note` and `aitask_gate.sh` each hold the task's note and gate locks for their whole read-modify-write, through `ait_ledger_lock_task` in `lib/ledger_block.sh`. The frontmatter patcher holds neither. Its callers are `aitask_attach.sh`, `aitask_artifact.sh` and `aitask_fold_mark.sh`. The attachment lock some of them take excludes other attachment writers only. Found by reading the code; the loss was not reproduced.

## Suggested fix

Take the pair at each caller, around the patch call. Decide and document the order relative to the attachment lock (`lib/attachment_lock.sh`), and keep the EXIT traps of `registry_lock.sh` and `ledger_block.sh` compatible. The locks are not reentrant, so check that no caller runs `ait update` while holding them.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:03:58Z.b16b91be85d4d7cc4cc1c7af from=t2525_5 from_verified=yes at=2026-12-27T07:03:58Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | The undo path writes the task file too. `aitask_attach.sh` takes a snapshot of the whole task file before it starts (`txn_snap_add "$task_file"`), and `txn_snap_restore` in `lib/txn_snapshot.sh` copies those bytes back when the operation fails. A note or gate record that arrived at any point during the attempt is then lost.
> | 
> | So a lock only around the `frontmatter_patch.py` call would not cover this. The locks would have to span the stretch from the snapshot to the commit or the restore, or the restore would have to check that the file is still what the operation wrote. Other users of `txn_snap_add` may have the same problem; I looked only at attach. Read in the code, not reproduced.
