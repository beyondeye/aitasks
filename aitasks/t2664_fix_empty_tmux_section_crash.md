---
priority: low
priority_changed_at: 1798528604711-798f6a3d
priority_reasons: [edge_case, user_facing]
priority_explanation: "Only an edit by hand that leaves the tmux: section empty triggers it. Nothing in the framework writes one, and none of 9 registered projects has one (2026-12-28). Then monitor, minimonitor and the shadow launch fail with an unclear error until it is filled or removed. No data is lost."
priority_verified_at: 2026-12-28 21:53
effort: low
depends: []
issue_type: bug
status: Ready
labels: [ait_monitor, aitask_monitormini, tmux]
gates: [risk_evaluated]
anchor: 1159
followup_kind: upstream_defect
created_at: 2026-12-28 19:00
updated_at: 2026-12-29 09:16
---

## Origin

Spawned from t2651 during Step 8b review.

## Upstream defect

- `.aitask-scripts/monitor/monitor_core.py:5347 — load_project_tmux_config returns None for an empty "tmux:" section in project_config.yaml, and callers such as the shadow launch call .get on it`

## Diagnostic context

`load_project_tmux_config` ends with `return data.get("tmux", {})`. The default applies only when the key is missing. With an empty section (`tmux:` and nothing under it, which YAML reads as null) the key exists and the function returns `None`, although it promises a dict.

Reproduced on 2026-12-28 with a scratch project whose config holds only `tmux:`:

- The first config read in `spawn_shadow` (`tmux_cfg.get("shadow_same_window", True)`, `monitor_core.py:5527`) raises `AttributeError: 'NoneType' object has no attribute 'get'`.
- `scratchpad_placement(...)`, called with the same value at `monitor_core.py:6033`, raises the same error.

Read in the code but not run: `minimonitor_app.py:8579` and `monitor_app.py:4332` load the same value at startup, and minimonitor then calls `tmux_config.get("monitor", {})` unless an interval is given on the command line.

`shadow_loop_auto_triage_setting`, added by t2651, already accepts `None`.

## Suggested fix

Return a dict in every case, for example `{}` when the loaded value is not a mapping, inside `load_project_tmux_config` itself, so no caller needs its own guard. Also check a whole file that is not a mapping, and a nested `monitor:` left empty. Test the missing, empty and non-mapping cases through one real caller as well as the loader.
