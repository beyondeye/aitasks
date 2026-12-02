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
