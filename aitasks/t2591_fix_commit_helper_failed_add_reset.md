---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [git, concurrency]
gates: [risk_evaluated]
anchor: 2503
followup_kind: upstream_defect
created_at: 2026-12-21 16:55
updated_at: 2026-12-21 17:03
---

## Origin

Spawned from t2517_1 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/task_utils.sh:1217,1147` — `ait_commit_paths_staging_untracked` records a path in `AIT_STAGED_BY_US` before its `add`. When that `add` fails, `ait_unstage_staged_by_us` runs `reset -- <path>`, which restores the index entry from HEAD and undoes a deletion another session had staged.

## Diagnostic context

Reproduced in `tests/test_zip_old.sh` W16f (t2517_1). A deletion was staged after zip-old's manifest classification, so the helper's `add` of a path missing from both the index and disk failed. The helper's cleanup then put the index entry back from HEAD. The commit itself correctly failed closed; the problem is only the cleanup touching an entry this run never staged.

## Suggested fix

Append to `AIT_STAGED_BY_US` only after the `add` succeeds, so the cleanup resets only entries this run staged. Add a regression to `tests/test_task_commit_scoped.sh`: another process stages a deletion, the `add` fails, and the deletion is still staged afterwards.
