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
