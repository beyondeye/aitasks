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
