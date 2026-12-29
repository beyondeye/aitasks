---
priority: medium
effort: medium
depends: [1697]
issue_type: enhancement
status: Ready
labels: [monitor, minimonitor, tui]
created_at: 2026-12-29 10:08
updated_at: 2026-12-29 10:08
---

## Goal

Give users the same Shift+Left and Shift+Right agent filters in `ait monitor` and `ait minimonitor`. Extract the existing minimonitor filter rules so both views agree as new modes are added. The full monitor currently has only a P toggle for hiding parked and frozen agents. Build on the keyboard focus fix in t1697.

## Scope

- Extract the ordered modes, wraparound stepping and visibility rules from `.aitask-scripts/monitor/minimonitor_app.py` into shared monitor code. Use the same rules in both apps. Keep rendering, selection and the pinned minimonitor card specific to each app. Reuse phase and mark information already available during refresh.
- Replace the full monitor's default P visibility toggle with Shift+Right to advance and Shift+Left to go back. Display the selected filter even with zero results. Update key hints, help, shortcut registration and user docs, including what happens to existing `toggle_parked_visibility` overrides. Preserve Space marking and the parked mark itself.
- Match the current cycle in both directions, wrapping at each end. The forward order is `all → active → PLAN → IMPLEMENT → REVIEW → POSTIMPL → DONE → inactive → starred → all`. Active excludes parked and frozen agents. Inactive includes either. Phase modes match only the exact known phase of a live agent. Starred includes prioritized frozen agents and preserves minimonitor's behavior for stale parked rows. Show the Other section only in all and active. Keep overall counts independent of the filter.
- Proposed default for the full monitor is a local selection starting at all. This lets users keep a separate overview while browsing in minimonitor. Preserve minimonitor's existing tmux-wide filter sharing and pinned card. Keep the decision about sharing state separate from sharing filter rules.
- In `.aitask-scripts/monitor/monitor_app.py`, apply visibility consistently to list rebuilds, focus handoff and restoration, incoming focus requests, and auto-switch. Never target a hidden card. Preserve auto-switch exclusions for parked and frozen agents. Keep the selected card and previews aligned as agents change phase, marks or availability. An empty result must still accept filter keys and allow recovery without a mouse.

## Verification

- Test the shared cycle, exact phase matches, unknown phases, parked, frozen, starred and Other cases. Check both views agree for equivalent inputs, allowing for the pinned card.
- Exercise real key presses in the full monitor. From all, Shift+Right hides inactive rows and Shift+Left brings them back. Shift+Left from all reaches starred. Cover a selected row disappearing, zero matches and recovery, an agent appearing during refresh, and a hidden auto-switch or focus-request target. Verify arrows, help and previews still work.
- Adapt the P-specific checks in `tests/test_monitor_parked_filter.py` and `tests/test_monitor_frozen_filter.py`. Retain t1697's filter-independent keyboard regression coverage. Run the minimonitor filter and shared-state suites, including `tests/test_minimonitor_filter_and_jump.py` and `tests/test_minimonitor_shared_filter.py`.
- Check help and both sets of user docs under `website/content/docs/tuis/`. Smoke-test both apps together to verify shortcut parity and the intended independence of their selections.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1697** id=2026-12-29T09:01:54Z.9672fa606cd8322827095f91 from=t1697 from_verified=yes at=2026-12-29T09:01:54Z base=5b783139a6420771be980322b500bf93172aa409 base_branch=main dirty=yes host=omg16
>
> | t1697 landed (commit 5b783139a). Facts that may help this task:
> | 
> | - The focus bug was not specific to P. Any structural rebuild of the monitor's pane list could leave focus on a detached card. `_rebuild_pane_list` now removes the cards in one call, and `_restore_focus` accepts a focused card only if it is the mounted one. Neither reads any filter state, so a new way of hiding rows gets the same protection.
> | - When the saved card is not in the list, `_restore_focus` focuses the first visible card. Choosing the neighbour of a hidden card is still done by `_hand_off_focus_before_hiding`, which only looks at parked and frozen. Other modes that hide the focused card would land on the first card unless that hook is widened.
> | - `tests/lib/monitor_focus_harness.py` mounts the real MonitorApp over an editable agent list. It has no filter knowledge; pass `prepare(app)` for marks or filter state.
> | - `tests/test_monitor_list_rebuild_focus.py` uses only arrow keys and `?`, so it should need no edits when P is removed. Of the tests t1697 added, only `FilterKeyFocusTests` in `tests/test_monitor_parked_filter.py` presses P.
