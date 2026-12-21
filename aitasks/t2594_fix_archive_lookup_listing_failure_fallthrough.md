---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [task-archive, bash_scripts]
gates: [risk_evaluated]
anchor: 2503
followup_kind: upstream_defect
created_at: 2026-12-21 17:04
updated_at: 2026-12-21 17:04
---

## Origin

Spawned from t2517_1 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/archive_utils.sh:_lookup_numbered_then_legacy / _search_archive` — an archive whose listing fails is treated as a non-match, and the lookup falls through to lower-precedence archives. An unreadable numbered bundle can therefore make `resolve_task_file` or `aitask_revert_analyze.sh --find-task` return a stale legacy copy.

## Diagnostic context

t2517_1's writers (`zip-old unpack` in particular) already die on a listing failure instead of falling through, for exactly this reason. The shared read-only lookup was left as it was, because `resolve_task_file` and other callers depend on it.

## Suggested fix

Use `_archive_list_checked` (added in t2517_1) to tell a failed listing from a proven non-match, and make the lookup report an error instead of falling through. Each caller of `_lookup_numbered_then_legacy` then needs to handle that error.
