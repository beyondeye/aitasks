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
