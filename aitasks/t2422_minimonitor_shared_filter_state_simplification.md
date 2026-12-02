---
priority: low
effort: low
depends: []
issue_type: refactor
status: Ready
labels: [minimonitor]
file_references: [.aitask-scripts/monitor/minimonitor_app.py]
premise_baseline: 56ae4d585d344130b5f85700342ddbce37dd92ef @ 2026-12-02 23:39
anchor: 2418
followup_kind: review_finding
created_at: 2026-12-02 23:39
updated_at: 2026-12-02 23:39
---

## Context
t2418 added shared-filter state to `MiniMonitorApp` (`.aitask-scripts/monitor/minimonitor_app.py`). Two pieces became redundant once quit started reading the publisher's real outcome (`_filter_shared_seq` / `_filter_change_seq`):
- `_shared_filter_seen` (change detection). Once a read passes the generation and publishing guards, comparing its validated value with `_status_filter` already decides whether to adopt, including after a failed publish (`_on_filter_publish_failed` currently resets `seen` to `None` only to force that comparison).
- `_filter_publish_want_seq`. It is set from `_filter_change_seq` in the same synchronous step and has no independent writer.

## Goal
Remove both and simplify the read/adoption and failure paths and their test fixtures, with no change in behaviour.

## Verification
`tests/test_minimonitor_shared_filter.py` passes unchanged in intent, with references to the removed fields updated. In particular: failed-write recovery with the shared value unchanged, discarding a read issued before the failure, the stale-read race test and its negative control, the first-read queueing tests and all quit tests. Re-run the t2418 mutants (queued step ignored, no request bump, no cancel check, any-write-ok, global confirm, seen==status, hard-coded q) and confirm each is still caught.
