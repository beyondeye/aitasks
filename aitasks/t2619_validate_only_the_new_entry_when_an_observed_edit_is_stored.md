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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2554_5** id=2026-12-28T08:24:08Z.26d74c829f0a30ee8b663fd6 from=t2554_5 from_verified=yes at=2026-12-28T08:24:08Z base=093605367b8d59e1ba74bce5fce99968ed852f8a base_branch=main dirty=yes host=omg16
>
> | `merge()` in .aitask-scripts/lib/edit_observations.py changed in 093605367. It now takes the list of all paths of one edit, and checks the whole record once before and once after, however many files the edit has. Before, a Codex patch paid for both checks once per file.
> | 
> | Your task is still valid: the second full check remains, and the cost still grows with the size of the stored record. Measured through the whole hook on 2026-12-28, at a system load of about 3: 189 ms for one file and 275 ms for 200 files, each with 4000 files already stored.
> | 
> | Two tests in tests/test_edit_observations.py touch this: `test_a_large_patch_does_not_check_the_record_once_per_file` allows at most two calls of `record_problem`, and `test_each_file_of_a_patch_keeps_its_latest_edit` covers late events inside a patch.
