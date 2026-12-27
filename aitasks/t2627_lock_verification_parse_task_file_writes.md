---
priority: medium
effort: low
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

- `.aitask-scripts/aitask_verification_parse.py:77` — `_write_task_file` replaces the whole task file without the task's note or gate lock, so `set`, `seed` and `convert` can lose a note or gate record appended at the same time

## Diagnostic context

`ait update`, `ait note` and `aitask_gate.sh` each hold the task's note and gate locks for their whole read-modify-write, through `ait_ledger_lock_task` in `lib/ledger_block.sh`. The verification writer reads the file, edits it and calls `os.replace` with no lock. An append that lands between its read and its replace is dropped. The reverse also holds: an append can drop a checklist change. Found by reading the code; the loss was not reproduced.

## Suggested fix

Take the pair around the mutating verbs in the wrapper `aitask_verification_parse.sh`. It currently `exec`s Python, so it must stay alive to hold and release the locks. First check that no caller already holds them, because the locks are not reentrant. Extend the exclusion cases in `tests/test_update_ledger_lock.sh` group 13.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:04:08Z.d6eda14360e785539d2d817f from=t2525_5 from_verified=yes at=2026-12-27T07:04:08Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | Another writer replaces whole task files without the note and gate locks: `reload_and_save_board_fields` in `.aitask-scripts/board/board_task_model.py` (line 145). Its own docstring says that no lock is taken, and that an edit landing between its reload and its write is overwritten. Moving a card on the board can therefore lose a note in the same way.
> | 
> | This is probably outside this task. It is worth knowing when you decide where the locking belongs, or when you describe which writers remain. I found no open task for it, but I did not search thoroughly.
