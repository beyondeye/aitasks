---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [stats_ui]
gates: [risk_evaluated]
anchor: 2525
followup_kind: upstream_defect
created_at: 2026-12-30 18:07
updated_at: 2026-12-30 18:07
---

## Origin

Spawned from t2525_7 during Step 8b review. t2525_7 did not change how charts are drawn.

## Upstream defect

- `.aitask-scripts/stats/panes/base.py:41` — charts are always drawn 100 columns wide, so in a terminal of about 120 columns, where the sidebar takes 30, chart lines wrap and the picture breaks up

## Diagnostic context

- Seen while running the real `ait stats-tui` in a private tmux session to check the two backlog panes: the right border of the chart continued on the next line.
- `render_chart()` calls `plt.plotsize(width, height)` with the defaults `width=100, height=22`. The sidebar is `width: 30` (`stats_app.py:125`), so a 120-column terminal leaves less than 100 columns for the chart.
- `.aitask-scripts/stats/panes/backlog.py` has a comment that relies on `width=100` to limit the number of series.

## Suggested fix

Take the chart width from the space the content area really has, with 100 as the maximum, and draw again when the terminal is resized. Check that panes with many bars or labels still read well at the smaller width.
