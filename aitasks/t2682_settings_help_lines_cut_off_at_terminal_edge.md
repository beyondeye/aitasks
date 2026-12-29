---
priority: medium-low
effort: low
depends: []
issue_type: bug
status: Ready
labels: [tui]
gates: [risk_evaluated]
anchor: 2672
followup_kind: upstream_defect
created_at: 2026-12-29 12:56
updated_at: 2026-12-29 12:56
---

## Origin

Spawned from t2672 during Step 8b review.

## Upstream defect

- `.aitask-scripts/settings/settings_app.py:2081 — help lines in the settings TUI do not wrap: text wider than the terminal is cut off, for example the Tmux tab's hint at 80 columns`

Help and hint lines are `Label` widgets with the CSS class `section-hint`. The class sets no width, so each label is as wide as its text, on one row, and the part beyond the edge is not shown.

Measured on the Tmux tab at 80 columns: the tab is 76 columns wide and the section hint is 119, so the reader does not see where the settings are stored. Only the Tmux tab was measured. `section-hint` is used on the other tabs too.

## Second problem on the same tab

`TMUX_CONFIG_SCHEMA` has a `summary` and a `detail` for every key, but `_populate_tmux_tab` renders only `summary`, and the editor does not show `detail` either. The only place that reads `detail` is the Project Config side (about line 3078). So the longer explanations of the tmux keys are never on screen.

## Diagnostic context

t2672 put its explanation of `default_session` into `detail` first, and review found that it was invisible. It is now a `summary` of 66 characters, short enough for 80 columns. `TmuxSessionHelpTests` in `tests/test_settings_project_config_value_types.py` checks that text and that it is not cut off at 80 columns.

## Suggested fix

Give `.section-hint` a width that lets it wrap, and check each tab at 80 and 140 columns. Then decide whether the Tmux tab should show `detail` or whether those texts should go.
