---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [minimonitor, tmux, shadow]
anchor: 2460
followup_kind: risk_mitigation
created_at: 2026-12-09 12:53
updated_at: 2026-12-09 12:53
---

## Origin
Risk-mitigation ("after") follow-up for t2461, created at Step 8d after implementation landed.

## Risk addressed
goal-achievement (layouts outside the restore precondition can still drift)

- Layouts outside the precondition (e.g. two agents plus one shadow, or a hand-
  arranged window) still get only `-f`, so they can still drift across fleet
  cycles. That is intentional, to avoid fighting a user's arrangement, but it
  does not fix every layout · severity: low · → mitigation: companion_layout_drift_other_layouts

## Goal
Measure fleet despawn/fill-in drift on an isolated tmux server for layouts outside the t2461 precondition, then decide whether to widen `_normalize_companion_row` (`.aitask-scripts/lib/agent_launch_utils.py`).

t2461 made a companion added beside a bound helper a full-height `-f` split. It then restores the agent column with one `resize-pane -x`, but only on the ordinary row `[agent column | its shadow | companion]`. That guard (`_companion_row_layout`) requires:
- exactly one non-frozen shadow, bound to the agent (bindings are compared whitespace-stripped);
- an agent column holding only the agent and scratchpads bound to it;
- identical per-pane scrollbar settings.

Every other window keeps only the `-f` split. Layouts to measure over repeated `kill-pane <companion>` + fill-in cycles, with cells read from `#{window_layout}`:
- two agents stacked in one column beside one shadow (measured once in t2461: 73/45/40, then 54/64/40);
- a shadow bound to an agent in another window (moved with `join-pane`);
- a vertical shadow plus a horizontal scratchpad;
- hand-arranged rows (extra columns, a widened shadow the user chose);
- mixed per-pane scrollbar settings.

For each layout, record whether it drifts and how far, and whether a restore could take the user's arrangement as the reference instead of overriding it. The reusable harness is the Python driver in `tests/test_companion_geometry_live.sh`. If nothing drifts in a way users would notice, close with the measurements as the record.
