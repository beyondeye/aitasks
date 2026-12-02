---
priority: medium
effort: medium
depends: []
issue_type: performance
status: Ready
labels: [minimonitor, tmux]
file_references: [.aitask-scripts/monitor/minimonitor_app.py]
premise_baseline: 56ae4d585d344130b5f85700342ddbce37dd92ef @ 2026-12-02 23:39
anchor: 2418
followup_kind: review_finding
created_at: 2026-12-02 23:39
updated_at: 2026-12-02 23:39
---

## Context
t2418 shares the minimonitor filter through the tmux server option `@aitask_minimonitor_filter`. When an instance adopts a peer's change (`_adopt_shared_filter` in `.aitask-scripts/monitor/minimonitor_app.py`), and when `_maybe_retick_for_filter` re-ticks, it calls `_dispatch_filter_refresh()`, an off-pump `_refresh_data(scan=False)`. That avoids asking a subscribed status server to scan, but in in-process (fallback) mode `capture_all_async` still captures every pane again, along with the tick's identity and maintenance work. A filter change is display-only, so this is a whole extra scan per receiving pane. The t2418 review flagged it (performance, medium; confirmed with two capture calls on one polling tick in a fallback-style fixture).

## Goal
Re-render the list from the snapshots already held (`_build_list_entries` + `_rebuild_pane_list` + filter navigation) without capturing again, on both the adoption and re-tick routes. Keep the t2418 guarantees: off the input path, no `call_later(self._refresh_data)`, no server scan request, first result selected and on screen.

## Verification
A test in `tests/test_minimonitor_shared_filter.py` that counts `capture_all_async` calls: adopting a peer's value costs zero extra captures in fallback mode, and the list is rebuilt under the adopted filter with the first card focused. The existing `OffInputPathTests` must still pass.
