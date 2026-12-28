---
priority: low
priority_changed_at: 1798487652384-311d3646
priority_reasons: [edge_case]
priority_explanation: "Only a quoted false typed by hand triggers it. The settings screen writes the value correctly, and none of 9 registered projects has a quoted one (2026-12-28). The effect is a shadow beside the agent instead of in its own window, or a launch dialog that starts on another tab."
priority_verified_at: 2026-12-28 21:54
effort: low
depends: []
issue_type: bug
status: Ready
labels: [ait_settings, tmux, shadow]
gates: [risk_evaluated]
anchor: 1159
followup_kind: upstream_defect
created_at: 2026-12-28 19:00
updated_at: 2026-12-28 21:54
---

## Origin

Spawned from t2651 during Step 8b review.

## Upstream defect

- `.aitask-scripts/monitor/monitor_core.py:5527 — spawn_shadow reads tmux.shadow_same_window with bool(), so a quoted "false" opens the shadow in the same window while the settings screen shows false`
- `.aitask-scripts/lib/agent_launch_utils.py:4480 — load_tmux_defaults reads tmux.prefer_tmux with bool(), so a quoted "false" turns it on while the settings screen shows false`

Both are in one task because they are the same mistake with the same fix.

## Diagnostic context

`bool("false")` is `True` in Python, so a value written with quotes in `project_config.yaml` counts as on. Reproduced on 2026-12-28 with `prefer_tmux: "false"` and `shadow_same_window: "false"`: both read as `True`.

A review of t2651 found the same mismatch for its own new setting. That task added a shared reader, `tmux_bool_setting(value, default)` in `.aitask-scripts/lib/agent_launch_utils.py`, and uses it for `shadow_loop_auto_triage` and for the boolean rows of the settings screen. The two older readers were left alone because they were outside that task.

## Suggested fix

Read both settings through `tmux_bool_setting`, keeping their current defaults (`shadow_same_window` on, `prefer_tmux` off). Check what an unusable value such as a number or `null` does today before changing it, and look for other `tmux` booleans that are read directly. `tests/test_settings_project_config_value_types.py` already covers the settings-screen side.
