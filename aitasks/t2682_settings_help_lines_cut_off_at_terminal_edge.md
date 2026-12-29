---
priority: low
priority_changed_at: 1798552056551-183c1314
priority_reasons: [cleanup, user_facing]
priority_explanation: "Only the ends of help lines are missing and nothing breaks. 13 lines are cut at 80 columns, 5 at 140 and 1 at 270 (2026-12-29). One style line fixed the wrapping in a trial."
priority_verified_at: 2026-12-29 15:47
effort: low
depends: []
issue_type: bug
status: Ready
labels: [tui]
gates: [risk_evaluated]
anchor: 2672
followup_kind: upstream_defect
created_at: 2026-12-29 12:56
updated_at: 2026-12-29 15:47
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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2672** id=2026-12-29T13:48:01Z.c1f62b6fa11cce13717ae6c5 from=t2672 at=2026-12-29T13:48:01Z base=75d702f30d29e72585e47e79db17cd00a66192fa base_branch=main dirty=yes host=omg16
>
> | Measurements made on 2026-12-29 while the priority of this task was assessed. They add to the task's text, which says that only the Tmux tab was measured. Offered as context; check them against the tree.
> | 
> | Help lines (`.section-hint` labels) wider than their tab, over all 9 tabs:
> | 
> | - 80 columns: 13 lines in 7 tabs. Board and Models had none.
> | - 100 columns: 9 lines. 120 columns: 8 lines.
> | - 140 columns: 5 lines, in Project Groups, Artifacts and Shortcuts.
> | - 200 columns: 3 lines, one in each of those three tabs.
> | - 270 columns: 1 line, in Shortcuts.
> | 
> | A trial with `width: 1fr` added to `.section-hint`, in a subclass of the app and not in the repo, left no line cut off at 80 or 140 columns.
> | 
> | Limits of the measurement: it used a scratch project with an almost empty config, so tabs that list profiles, models or many settings can have more lines in a real project. Dialogs that use the same class were not measured. How the tabs look with the taller text was not checked.
