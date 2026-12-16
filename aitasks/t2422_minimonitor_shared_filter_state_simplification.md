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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2522** id=2026-12-16T07:33:08Z.2e34113eca35a0c5816704ff from=t2522 from_verified=yes at=2026-12-16T07:33:08Z base=f7f06a2a43b9d0ba7bfaed5210959acd5d28540f base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2522 (landed as f7f06a2a4: "performance: Read shared minimonitor options only on a change").
> | 
> | t2522 added new code next to the fields t2422 plans to remove (`_shared_filter_seen`, `_filter_publish_want_seq`). As of that commit:
> | 
> | - `SharedServerOption.kick_read_if_stale(current, *, only_if_known=False)` in `.aitask-scripts/monitor/shared_server_option.py` compares the status server's `options` sample with the caller's CURRENT value (`_status_filter`, or the key-hint mode). It never reads `seen` or `want_seq`, and it only decides whether to call the existing `kick_read()`. Adoption still goes entirely through `_read`'s generation and publishing guards.
> | - `minimonitor_app.py` now has `_kick_shared_filter_read(*, only_if_known=False)`. Unsynced, it reads unconditionally, unless `only_if_known` is set; synced, it calls `kick_read_if_stale`. It also has `_kick_shared_key_hints_read`, and an `_on_monitor_update` listener that calls both with `only_if_known=True` when a delta carries `options`.
> | - t2522 added no state to the minimonitor or `SharedServerOption`, so t2422's removal list should still be complete. Line numbers cited in t2422's body may have shifted.
> | 
> | Suggested addition to t2422's verification: also run `tests/test_minimonitor_shared_option_stream.py` (13 tests). Among them are a steady-tick "0 show-options reads" check with a negative control, "a stale sample after our own publish does not revert the change", and "a failed publish is reconciled by the mismatch read", which overlap the guards t2422 touches.
