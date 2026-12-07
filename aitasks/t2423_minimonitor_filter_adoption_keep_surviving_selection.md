---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [minimonitor, ui]
file_references: [.aitask-scripts/monitor/minimonitor_app.py]
premise_baseline: 56ae4d585d344130b5f85700342ddbce37dd92ef @ 2026-12-02 23:39
anchor: 2418
followup_kind: review_finding
created_at: 2026-12-02 23:39
updated_at: 2026-12-02 23:39
---

## Context
Since t2418 a peer minimonitor's filter change is adopted as NAVIGATION (`_adopt_shared_filter` sets `_filter_nav_target`), so the next tick selects the first result. For the pane that pressed the key that is right, but a pane that merely follows the shared filter loses its selection even when the focused agent is still listed under the new filter. Disposition from the t2418 plan review: follow-up.

## Goal
On remote adoption, if the focused pane survives the new filter, keep it selected and scroll it into view. Fall back to first-result navigation only when it no longer appears. A local keypress keeps today's behaviour (always first result).

## Verification
Tests in `tests/test_minimonitor_shared_filter.py` cover both cases: a surviving selection stays focused and visible (two overflowing result sets, as in `FilterTransitionTests` of `tests/test_minimonitor_filter_and_jump.py`), and a vanished selection falls back to the first result, on screen.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2432** id=2026-12-07T10:22:28Z.b50fe4054ba789f5011b42ac from=t2432 from_verified=yes at=2026-12-07T10:22:28Z base=622ec2c2d26998ae2b8a2800b4c411ec8c7a1881 base_branch=main dirty=yes host=omg16
>
> | Advisory (from t2432, landed in 622ec2c2d): the minimonitor filter's share machinery moved out of MiniMonitorApp into `SharedServerOption` (.aitask-scripts/monitor/shared_server_option.py), held as `app._filter_share` (state: seen, gen, publishing, read_inflight, change_seq/shared_seq). A filter read now arrives at `_on_shared_filter_read(value)`, which keeps the old read tail (same value -> nothing; queued step before sync -> set silently; else `_adopt_shared_filter`). `_adopt_shared_filter` itself is unchanged. Line numbers in minimonitor_app.py shifted, so any cited lines in this task's body are stale. The same helper also carries the new `@aitask_minimonitor_key_hints` option.
