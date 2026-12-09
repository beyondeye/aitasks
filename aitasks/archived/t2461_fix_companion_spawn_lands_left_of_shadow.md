---
priority: high
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [minimonitor, tmux, shadow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2479]
assigned_to: dario-e@beyond-eye.com
anchor: 2460
implemented_with: claudecode/opus5_5
created_at: 2026-12-09 08:48
updated_at: 2026-12-09 13:02
completed_at: 2026-12-09 13:02
---

## Symptom

`ait minimonitor --respawn-all` (t2460) can add a companion minimonitor to an
agent window that already holds a shadow agent pane. When it does, the new
minimonitor lands to the LEFT of the shadow, between the agent and the shadow:

    [agent | minimonitor | shadow]

It should be the right-most column, against the screen's right border, which is
where it sits in a window whose companion was spawned before its shadow:

    [agent | shadow | minimonitor]

## Root cause

- The in-place restart path of `respawn_all` (`respawn-pane -k`) keeps a
  companion's pane id, size and position, so restarted companions are fine.
  The misplacement comes from the FILL-IN path: an agent window with no
  companion (for example after `--despawn-all`) gets one through
  `alu.maybe_spawn_minimonitor(..., agent_pane=<agent>, full_height=<sitrep only>,
  detached=True)` (`.aitask-scripts/lib/minimonitor_fleet.py`, `respawn_all`).
- `_companion_check_and_split` (`.aitask-scripts/lib/agent_launch_utils.py`)
  builds `split-window -h [-f] [-d] -P -F #{pane_id} -l <width> -t <agent_pane>`.
  Without `-f`, tmux splits only the AGENT's own cell, so the new pane is
  inserted directly right of the agent, which puts it left of an existing
  shadow.
- In the usual order the companion is spawned first, into a one-pane window, so
  it becomes a full-height right column. The shadow (`monitor_core.spawn_shadow`)
  is split off the agent's cell afterwards, which leaves the companion at the
  right edge. Spawning the companion AFTER the shadow reverses that order.
- `-f` (`full_height`) is passed today only for sitrep windows
  (`windows_missing_companion` returns `any(p.sitrep)`; `monitor_core` sitrep
  spawns).

Blast radius: this is not specific to respawn-all. Every caller that adds a
companion to a window that already holds a bound helper (a shadow or a
scratchpad) misplaces it the same way. That includes the TUI switcher's
companion key (`tui_switcher.py`, `explicit=True`) and any
`maybe_spawn_minimonitor` call made after a shadow was opened.

## Fix direction

Fix it at the one split site, `_companion_check_and_split`, rather than in each
caller:

- `_scan_companion_window` already classifies bound helper panes with
  `is_bound_helper(*helper_targets)`. Expose it on `_CompanionScan` (e.g.
  `has_helper: bool`, or the helper pane ids).
- When the window holds a bound helper, add `-f` to the split so the companion
  becomes a full-height column at the right edge, as if it had been spawned
  first. This also matches the vertical `default_split` layout (shadow below
  the agent, companion full-height at the right).
- Keep the split unchanged when there is no helper (single agent, two real
  panes, etc.), so no other layout moves.
- Caller-requested `full_height=True` (sitrep) must keep working unchanged.
- Check that `-l <width>` still yields the configured width with `-f` (it is
  measured against the window, not the agent cell).
- The `pane-died` cleanup hook and the `detached` (`-d`, no refocus) behaviour
  are untouched: only the split geometry changes.

## Tests

- Unit test on the built `split-window` argv with a stubbed `_TMUX`. A window
  listing with a shadow-bound pane yields `-f`; a listing without a helper
  does not; a listing with a scratchpad-bound pane yields `-f`. Put it beside
  the existing companion split / scan tests (grep for
  `_companion_check_and_split` / `_scan_companion_window` in `tests/`).
- `tests/test_minimonitor_fleet.py` covers respawn-all. If it asserts the
  fill-in call's kwargs, make sure it still passes, and consider a case with a
  shadow pane in the window.
- Optional live check on an isolated tmux socket. Build [agent | shadow-bound
  pane], spawn the companion, and assert from `list-panes -F
  '#{pane_id} #{pane_left} #{pane_right}'` that its `pane_right` equals the
  window's right edge.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-09T08:40:26Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-09T10:03:29Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-09T11:02:23Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:44e641895266e7fe

> **✅ gate:risk_evaluated** run=2026-12-09T11:02:23Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2461/risk_evaluated_2026-12-09T11:02:23Z-risk_evaluated-a1.log`
