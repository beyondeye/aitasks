---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [minimonitor, tmux, keybindings]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 17:17
updated_at: 2026-12-03 00:13
completed_at: 2026-12-03 00:13
---

## Goal

Simplify the minimonitor's agent-list filtering by merging its two filters into
one, and share the active filter across **all** minimonitor instances.

Today the minimonitor has two independent filters:

1. **`P`**: `action_toggle_parked_visibility` in
   `.aitask-scripts/monitor/monitor_shared.py`, backed by `_hide_inactive`.
   It hides or shows parked and frozen agents.
2. **`shift+left` / `shift+right`**: `action_filter_prev` / `action_filter_next`
   → `_cycle_status_filter` in `.aitask-scripts/monitor/minimonitor_app.py`.
   It cycles `_STATUS_FILTERS = ("all", "PLAN", "IMPLEMENT", "POSTIMPL",
   "parked", "frozen")` and is applied in `_build_list_entries` (t2217).

## Required changes

### 1. One filter cycle (minimonitor only)

- **Remove `P`** (`toggle_parked_visibility`) from the **minimonitor**:
  - the `Binding("P", "toggle_parked_visibility", ...)` in `MiniMonitorApp.BINDINGS`;
  - the hint segment and help entry in `.aitask-scripts/monitor/minimonitor_keys.py`
    (around lines 145 and 417);
  - the `_hide_inactive` branch in `_build_list_entries`.
- **`ait monitor` keeps `P` unchanged.** The action and `_hide_inactive` stay in
  `monitor_shared.py` for the full monitor. That TUI has no shift+arrow cycle.
- **New cycle**, in `shift+right` order and wrapping both ways:
  `all → active → PLAN → IMPLEMENT → POSTIMPL → inactive`.
  - `active` = agents that are neither parked nor frozen. It is the new first
    stop after `all`, before the planning phase. Like today's `P`-hidden view,
    it **keeps OTHER (non-agent) panes**; the other non-`all` stops hide them.
  - **`inactive` = parked OR frozen, shown together in one stop.** It replaces
    the two separate `parked` / `frozen` stops. Each row still renders its own
    `parked` / `frozen` state, and frozen wins when a pane is both.
- The park toast in `monitor_shared._cycle_mark_for` ("Press P to show
  parked/frozen agents, then Space to unpark") must not mention `P` in the
  minimonitor. Give the minimonitor its own wording (for example, the filter
  keys / the `inactive` stop), or make the toast host-specific. Also check
  whether the minimonitor's own `_hide_inactive` condition still makes the
  toast fire.
- **Key-override compatibility:** `toggle_parked_visibility` is a persisted
  identifier in the `shortcuts:` section of `userconfig.yaml`, scoped per app
  (`tests/test_shortcut_overrides_survive.py` covers both the `monitor` and
  `minimonitor` scopes). Removing it from the minimonitor scope orphans any user
  override there. Decide how to handle that: a silent drop is acceptable, but
  update that test, and the settings TUI's shortcut listing if it enumerates
  minimonitor actions.

### 2. Filter state shared by all minimonitor instances

**Decision: store the active filter in a tmux server-global user option**
(for example `@aitask_minimonitor_filter`), set and read only through the tmux
gateway (`lib/tmux_exec.py`; see `aidocs/framework/tmux_gateway.md`, and
`tests/test_no_raw_tmux.sh` enforces it).

Why not the shared status server (considered and rejected for now): the server
does already own one piece of cross-client state, the per-pane compare mode
(`set_compare_mode`). But a minimonitor falls back to in-process scanning when
the server is unavailable or an explicit `--interval` is given
(`minimonitor_app.py` around line 2079). Server-only state would silently stop
being shared there, and it would also need a protocol/spec change
(`aidocs/framework/monitor_status_protocol.md` plus its pinned schema tests).
A tmux option works on every path, and all minimonitors already talk to the
same tmux server.

Semantics to pin down in the plan:
- **Write:** a filter keypress sets the global option, then updates locally at
  once. The existing navigation (`_filter_nav_target`,
  `_consume_filter_navigation`) runs only on the instance where the key was
  pressed.
- **Read:** every instance reads the option each refresh tick, ideally batched
  into an existing tmux call rather than adding a separate round trip per tick.
  When it differs from the local filter, that instance adopts it. Decide whether
  adoption on a non-initiating instance counts as navigation (select the first
  result) or as a passive refresh. Under the passive path the selection must
  not land off-screen; see the `_cycle_status_filter` docstring.
- **Banner:** `_set_filter_banner` must follow adopted changes too, not only
  keypresses.
- **Validation:** an unknown or garbage value reads as `all` (fail-safe: never
  hide agents because of a value the code does not know).
- **Lifetime:** the option dies with the tmux server. This deliberately
  replaces the old "in-memory per instance, so a forgotten filter cannot hide
  agents across restarts" rationale. A newly started minimonitor adopts
  whatever filter is currently set. Update the class-level comments that state
  the old rationale (the `_status_filter` block in `minimonitor_app.py`).
- Scope is the tmux server: all minimonitor instances in every session on that
  server share the one filter. Confirm this is right for multi-session use, and
  how it interacts with `AITASKS_TMUX_SOCKET` / `-L ait`.

## Touchpoints

- `.aitask-scripts/monitor/minimonitor_app.py`: `_STATUS_FILTERS`,
  `_PHASE_FILTERS`, the `_build_list_entries` filter branch, `_cycle_status_filter`,
  `_filter_banner_text`, `BINDINGS`, the class-level filter state, and the
  `_refresh_data` tick (the adopt step).
- `.aitask-scripts/monitor/minimonitor_keys.py`: hint and help entries.
- `.aitask-scripts/monitor/monitor_shared.py`: the park toast wording (P hint)
  and the host split.
- `.aitask-scripts/lib/tmux_exec.py`: the option get/set helpers, if no
  suitable ones exist yet. A new helper imported by name may need adding to
  existing tests' patch lists.
- Tests: `tests/test_minimonitor_filter_and_jump.py`,
  `tests/test_monitor_parked_filter.py`, `tests/test_monitor_frozen_filter.py`,
  `tests/test_shortcut_overrides_survive.py`,
  `tests/test_minimonitor_incremental_list.py`,
  `tests/test_minimonitor_row_budget.py`, and
  `tests/test_minimonitor_top_chrome_render.py`. Add a cross-instance sharing
  test (two apps on one isolated tmux server, or a stubbed option store).
- Docs: `website/content/docs/tuis/minimonitor/_index.md` and `how-to.md`
  (remove `P`, describe the new cycle and the shared filter). Run
  `python3 check_links.py --build` in `website/`. Check whether any minimonitor
  screenshot shows the `P` hint (`aidocs/framework/docs_screenshots.md`).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-02T16:20:26Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-02T21:55:36Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-02T22:13:06Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:3ca11e31ed70c6b7

> **✅ gate:risk_evaluated** run=2026-12-02T22:13:06Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2418/risk_evaluated_2026-12-02T22:13:06Z-risk_evaluated-a1.log`
