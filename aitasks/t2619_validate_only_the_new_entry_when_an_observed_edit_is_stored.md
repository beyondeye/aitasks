---
priority: low
effort: low
depends: [2554_3]
issue_type: performance
status: Ready
labels: [codeagent]
anchor: 1343
created_at: 2026-12-23 09:32
updated_at: 2026-12-23 09:32
---

## Context

`merge()` in `.aitask-scripts/lib/edit_observations.py` validates the whole stored record before it adds an edit, and the whole record again afterwards, while the writer lock is held. The cost grows with the number of paths one session has edited in one checkout. Medians reported in review: 18.3 ms for 1,000 paths and 99.24 ms for 5,000, against 8.75 ms and 47.35 ms for one validation pass. Ordinary sessions are far below that.

## What to do

- Keep the full validation of the existing record.
- After that, validate only what is new: the incoming entry, and the identity fields when the record is created.
- Rejections must stay the same: a damaged record is refused and left unchanged, and an edit that readers would refuse is not stored.
- Keep `test_a_damaged_record_is_a_gap_and_is_not_overwritten` and `test_an_edit_that_readers_would_refuse_is_not_stored` passing, and measure before and after.
