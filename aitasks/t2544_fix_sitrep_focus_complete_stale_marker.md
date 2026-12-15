---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
followup_kind: upstream_defect
created_at: 2026-12-15 12:09
updated_at: 2026-12-15 12:09
---

## Origin

Spawned from t2520_1 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/sitrep_focus.py:1055 — write_marker / cmd_complete write the .reviewed marker from a snapshot taken before the write and without the focus lock, so a stale complete can replace a newer review's marker (it then reads REVIEWED:stale and complete must be run again)`
- `.aitask-scripts/lib/sitrep_focus.py:1406 — retain --lines and complete --items (line 1443) call int() on an unbounded digit string, so a number over 4300 digits ends in a ValueError traceback instead of a refusal`

## Diagnostic context

Both were found in code that predates t2520_1, while that task added the stored findings list and its lock. They were left alone there because `complete` and `retain` were out of scope by decision.

- The marker write has the same shape as the ledger and findings writes that t2520_1 guarded: an old session passes its binding check, the agent is restored and frozen again, a new session completes its review, and the old session's write then lands last. No evidence is lost (the marker of the old instance reads as stale), but the new review's completion is gone and must be repeated.
- The digit crash was confirmed by calling `int()` on what `_lines_arg` and `_items_arg` accept for a 5000-digit number. `locate --pointer` had the same fault and was fixed in t2520_1.

Line numbers are those of commit b0a2cf3c8.

## Suggested fix

Run `complete`'s checks and its marker write inside `_locked_binding`, which takes the record's focus lock and checks the binding again under it; a lock timeout should be a refusal like `note`'s `busy_review`. Bound the digit runs in `LINES_RE`, `SEGMENT_RE` and `ITEM_RE`, so oversized numbers are usage errors. `FocusLockTests` in `tests/test_sitrep_focus.py` has the stale-writer tests and controls to copy.
