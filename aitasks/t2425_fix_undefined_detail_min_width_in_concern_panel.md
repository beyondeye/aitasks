---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [minimonitor]
file_references: [.aitask-scripts/monitor/monitor_shared.py:6215]
premise_baseline: f67327948ecd73e2a69af2246d4edd45db4c3ffe @ 2026-12-03 00:09
anchor: 2418
followup_kind: upstream_defect
created_at: 2026-12-03 00:09
updated_at: 2026-12-03 00:09
---

## Origin

Spawned from t2418 during Step 8b review.

## Upstream defect

- `.aitask-scripts/monitor/monitor_shared.py:6215` — `_DETAIL_MIN_WIDTH` is undefined (introduced in t1651, b77a49f08). The concern-detail panel refresh raises `NameError` whenever the panel and the app both report width 0.

## Diagnostic context

pyflakes flagged it while linting the files t2418 touched (`undefined name '_DETAIL_MIN_WIDTH'`). The line is
`width = max(1, panel.size.width or self.size.width or _DETAIL_MIN_WIDTH)`. Because of short-circuiting, the name is evaluated only when both widths are 0 (an unmounted or not-yet-laid-out panel, or a zero-size app such as under a headless test). Its sibling `_DETAIL_MIN_ROWS` is defined at `monitor_shared.py:5070`; `_DETAIL_MIN_WIDTH` is defined nowhere under `.aitask-scripts/`.

## Suggested fix

Define `_DETAIL_MIN_WIDTH` next to `_DETAIL_MIN_ROWS`, at the narrowest width the detail panel renders sensibly (check `_detail_text`'s wrapping assumptions). Add a test that refreshes the panel with both widths 0 and asserts no exception.
