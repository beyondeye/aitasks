---
Task: t1697_fix_failed_verification_t1694_item4.md
Base branch: main
Output branch: main
plan_verified: []
---

# t1697: Keep keyboard focus on a live card when the monitor rebuilds its pane list

## Context

In `ait monitor`, hiding a parked agent with `P` while its card has focus leaves
the app deaf to the keyboard until the user clicks a card. Found by manual
verification t1694 item 4.

**Root cause** (reproduced on every run by pressing the task's keys in the real
`MonitorApp` under `run_test`). The task suspected the focus zone. That is not it:
the zone stays `PANE_LIST`, and focus sits on a card that is no longer mounted.

1. `_rebuild_pane_list` (`monitor_app.py`, slow path) removes the old cards **one
   at a time**. When the focused card's turn comes, Textual's
   `Screen._reset_focus` moves focus to the previous focusable widget. That is a
   card removed one step earlier: Textual was only told to avoid the card being
   removed in this call.
2. `_restore_focus` should repair this, but it keeps the current focus when
   `focused.pane_id in self._snapshots`. A hidden agent is still in the snapshots,
   so the dead card passes as "the user navigated here" and `_focused_pane_id` is
   set back to it. Keys then go to a detached widget and never reach the app.

`_hand_off_focus_before_hiding` works correctly; the rebuild undoes it.

**The bug is wider than the report.** Any structural rebuild with focus on a card
that is not the first one triggers it. In the probe, a new agent appearing while
the third card had focus killed the keyboard with no parking involved. Both causes
predate t1685 (`336b14c85` t475_3, and the t545 guard in `df85ef9f7`).

| Scenario | today | batch removal only | card check only | both |
|---|---|---|---|---|
| hide focused first / middle / last card | dead | ok | ok | ok |
| park the focused card with the filter on | dead | ok | ok | ok |
| new agent appears, third card focused | dead | ok | ok | ok |
| hide the only agent | ok | ok | ok | ok |

Each change is enough alone. Both are made because they fix two separate faults:
the first stops focus landing on a dying card, the second stops a dead card from
ever being accepted. Minimonitor already removes its cards in one call and needs
no change.

## Files to change

- `.aitask-scripts/monitor/monitor_app.py`
- `tests/lib/monitor_focus_harness.py` (new)
- `tests/test_monitor_list_rebuild_focus.py` (new)
- `tests/test_monitor_parked_filter.py`

## Scope

Minimonitor's Shift+Left/Right filter cycle will be ported to monitor in a separate
task, and `P` will eventually go away. So:

- Both fixes stay independent of any filter: neither reads `_hide_inactive`,
  `parked` or `frozen`, and their comments speak of a row that is not in the list
  while its agent still is in the snapshots, not of `P`.
- The generic tests must stay valid, unedited, once `P` is removed.
- The existing `P` tests stay. The filter cycle itself is not built here.

## Steps

1. **`_rebuild_pane_list`, slow path**: replace the loop
   `for widget in list(container.children): widget.remove()` with one
   `container.remove_children()`. Textual then avoids every removed card when it
   picks the next focus, so focus rests on `#pane-list` until `_restore_focus`
   runs. Add a short comment saying why it must be a single call. It stays
   un-awaited, as today (the method is synchronous).

2. **`_restore_focus`, the "user already navigated" check**: accept the focused
   card only when it is the mounted one:

   ```python
   if (
       isinstance(focused, PaneCard)
       and self._pane_cards.get(focused.pane_id) is focused
   ):
   ```

   `_pane_cards` is rebuilt with the list, so a replaced or hidden card fails the
   check and the existing code below focuses the saved card, or the first visible
   one. The arrow-key protection from t545 is kept: a card the user moved to in
   the current list is the mounted one. Extend the comment accordingly.

3. **Shared harness** `tests/lib/monitor_focus_harness.py`: mounts the real
   `MonitorApp` under `run_test` over a fake monitor whose agent list the test can
   change, drives the real `_refresh_data`, and stubs the focus request and the
   background maintenance. It knows nothing about parking. It provides one
   assertion, "focus is on the mounted card for `_focused_pane_id`", and lets
   workers finish before each `run_test` block exits
   (`aidocs/framework/testing_conventions.md`).

4. **Generic tests** `tests/test_monitor_list_rebuild_focus.py`: no `P`, no marks,
   no filter state. Keyboard response is always proven with keys that do not belong
   to a filter.
   - A new agent appears while the first, middle or last card has focus: focus stays
     on the same agent, then an arrow key moves to the neighbouring card, and `?`
     opens the Keys dialog.
   - Another agent disappears while a later card has focus: same checks.
   - The focused agent itself disappears: focus lands on a mounted card and the
     arrow keys work.
   - Pin for step 1: directly after `_rebuild_pane_list()`, before any restore,
     focus is not on a removed card.
   - Pin for step 2: `_restore_focus` with a replaced (detached) card focused, whose
     agent is still in the snapshots, moves focus to the mounted card. Neither pin
     relies on the other fix.

5. **`P`-specific tests**, added to `tests/test_monitor_parked_filter.py` beside the
   existing ones, all of which are kept, using the same harness plus a temporary
   marks store:
   - Hide the focused parked card in first, middle and last position; a second `P`
     shows the row again.
   - Park the focused card while the filter is already on.
   - Hide the only agent; `P` still brings it back (passes today; guards the
     empty-list path).

No documentation change: the monitor pages already describe the intended behaviour.

## Verification

- Both monitor test files pass, run directly and through the Python runner.
- **Negative control:** against a scratch copy of the pre-fix `monitor_app.py`
  (never by reverting the shared worktree), record the result of every new test.
  Expected to pass before the fix: "hide the only agent", and possibly cases whose
  focused card is first in the list. All others must fail. With only one fix
  present, the pin for the missing one must fail.
- `grep` finds no `P` key press, `_hide_inactive`, `parked` or `frozen` in the
  generic test file or the harness.
- `bash tests/run_all_python_tests.sh` ends with `PYTHON SUITE: PASSED`. Any
  failure is checked against the uncommitted changes other sessions have in this
  worktree before it is attributed.
- **Live check** of the task's exact keys in a real `ait monitor` on a private tmux
  socket with a sample project: `Down`, `Space`, `Space`, `P`, `P`, `?`. The row
  hides, comes back, and the Keys dialog opens.

Then Step 9 (Post-Implementation): commit, gates, archival. Work is on the current
branch, so there is no merge.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-29 10:53)
- **Requested by user:** two review concerns about the new tests, to verify and address if valid.
- **Changes made:**
  1. `test_the_restore_does_not_accept_a_replaced_card` started on the card it expected at the end, so it passed even with the `_restore_focus` call removed. It now starts on a third card and proves that the restore moves focus.
  2. The harness no longer has a `set_parked_agents` stub (the app probes for that method) or a `make_snapshot` hook. The `P` tests rely on the real `_project_snapshots` to turn a marked agent into a parked row.
- **Files affected:** `tests/lib/monitor_focus_harness.py`, `tests/test_monitor_list_rebuild_focus.py`, `tests/test_monitor_parked_filter.py`

## Final Implementation Notes
- **Actual work done:** both planned fixes in `monitor_app.py`: `_rebuild_pane_list` removes the old cards in one `remove_children()` call, and `_restore_focus` accepts a focused card only when it is the mounted one. Added a shared mounted-app harness, 8 generic rebuild/focus tests and 5 `P`-specific tests.
- **Deviations from plan:** none in the fix. Pre-fix, 10 of the 13 new tests fail. The three that pass are "hide the only agent", "a new agent appears while the first card has focus", and the positive control for a move to another mounted card.
- **Files added during implementation:** None
- **Issues encountered:** the first full run of the Python suite was ended by a SIGTERM at 67% with no failed test. The source was not found. `test_bounded_run.py` was among the modules in flight and passed 3 of 3 runs alone. The 387 modules that had not finished were then run in three separate groups: 5501 passed, 2 skipped. After the review changes, which touched only test code, the two affected test files were run again.
- **Key decisions:** both fixes are kept although either one alone removes the symptom, because each closes a separate fault; one pin test guards each. Nothing in the fixes, the harness or the generic tests refers to a filter, so they stay valid when `P` is replaced (t2674).
- **Documentation review:** No documentation changed
- **Live check:** in a real `ait monitor` on a private tmux socket with a sample project, `Down`, `Space`, `Space`, `P`, `P` hid and restored the parked row, and the arrow keys and `?` worked after a new agent appeared.
- **Upstream defects identified:** None
