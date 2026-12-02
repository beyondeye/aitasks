---
Task: t2410_sitrep_tui_refresh_progress_and_clipped_close_button.md
Base branch: main
Output branch: main
---

# Sitrep refresh progress and dialog layout

1. In `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`, expose the current
   refresh message as a reactive string on the app. Bind a status widget
   beneath the main header and beneath the item detail title. Hide it when
   the message is empty. Give the active message one non-focusable row
   with enough content width for the longest label in a 30×16 pane.
2. In `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`, set the message before
   each awaited runner step in `_harvest_refresh`.
   Use `1/3 Harvesting`, `2/3 Checking for crashes`, and
   `3/3 Refreshing items`. Use the active message to guard against duplicate
   runs and keep the third message active through the awaited store reload.
   Clear the message and refresh bindings in `finally` so errors and
   cancellation release the UI. Keep the existing last-refresh header,
   interactive result dialog, and startup toast.
3. In the shared `_DIALOG_CSS`, dock the button row at the bottom of the
   bounded dialog box. Make the ordinary dialog box a `VerticalScroll`
   containing the title and body in its normal flow. Remove the Result
   dialog's nested scroll and fixed 24-row body cap. Use the selector list
   `{cls} > Container, {cls} > .dlg-box` for the shared box styling. Assign
   `.dlg-box` only to the new scroll boxes in Dismiss, Confirm, Result, and
   Push Command. The compact Label Filter, Manual Request, and Ask Agent
   roots stay unclassed `Container` widgets. Their later `> Container`
   rules match at equal specificity and keep `max-height: 100%` and
   `padding: 0 1`. Apply `ResultDialog.-failed > .dlg-box` to keep the
   error border on the new scroll box. Keep short dialogs content-sized
   and give the scroll box a keyboard focus stop only when it can scroll.
   Keep the result button label as Close.
4. Add regressions in `tests/test_sitrep_tui_actions.py`.
   - Feed a long canned refresh result through `r` at 80×24 and 120×30.
     Verify that Close is inside the dialog and screen, the last line can
     scroll above the button row, and a click dismisses the result. Check
     another shared dialog with long content and verify short content sizes
     naturally.
   - Assert the failed Result dialog's computed border color matches the
     active theme's error color.
   - Block the three runner calls in turn. At 30×16, assert that each full
     label is rendered in one visible terminal row. After releasing the
     third runner call, block the store reload separately. Assert that
     `3/3 Refreshing items` is still rendered, the refresh binding is disabled,
     and a duplicate attempt makes no runner calls. Release the reload and
     check that the indicator clears and the result is shown. Check the
     startup path and item detail entry point as well.

## Verification

- Run the long-result region assertion against the original layout to confirm it catches the clipped button.
- Use the actual rendered line and computed border style in the narrow-pane
  and failed-result assertions. The old label is truncated in a 30×16
  Textual probe, and keeping the old `> Container` selector applies the
  accent border to the replacement scroll box even on a failure.
- Verify the reload case independently of runner latency. With the original
  worker and a blocked reload, a second invocation reaches the runner.
- Run `tests/test_sitrep_tui_actions.py`, `tests/test_sitrep_tui_app.py`, and
  `tests/test_sitrep_tui_requests.py` with `~/.aitask/venv/bin/python -m pytest`.
  Check the existing Label Filter geometry cases and the Manual Request and
  Ask Agent short-pane cases. At 30×16, the Manual Request dialog must show
  the full warning, keep Copy and Close clickable, and give its scroll area
  the same seven rows as the original layout.
- Follow task-workflow Step 9 for gates, archival, and cleanup.

## Risk

### Code-health risk: low

None identified beyond the shared-layout and worker behavior covered by the planned regression tests. The affected code is local to the sitrep TUI.

### Goal-achievement risk: low

None identified. A headless Textual layout probe confirmed that the scroll container can fit short content, scroll to the last line of long content, and keep its docked buttons visible at both reported sizes.

## Post-Review Changes

### Change Request 1 (2026-12-02 12:07)

- **Requested by user:** Verify that the final result line is painted after
  scrolling and that closed detail views are released between refresh stages.
- **Changes made:** The scroll test checks rendered rows above Close. Restoring
  the 24-row cap in memory hides the final line at both reported sizes. One app
  watcher updates the progress widgets on the screen stack. A newly mounted
  widget reads the current stage, and the detail test checks that the previous
  widget is collected before the worker advances.
- **Files affected:** `.aitask-scripts/sitrep_tui/sitrep_tui_app.py` and
  `tests/test_sitrep_tui_actions.py`.

## Final Implementation Notes

- **Actual work done:** Added a three-stage refresh indicator to the main
  list and item details for startup and manual refreshes. Duplicate refreshes
  stay blocked through the store reload. Docked the button row so it remains
  visible while long dialog content scrolls. Preserved the failed result
  border and the short-pane layouts for specialized dialogs.
- **Deviations from plan:** One app watcher updates currently mounted
  progress widgets. Each newly mounted widget reads the active stage.
- **Issues encountered:** The combined run exposed two request shortcut
  failures after a previous test cleared the shared registry. The same
  sequence failed on the original code. The action and app suites passed
  203 tests, and the request suite passed 46 in a separate process. The
  regression controls reproduced the clipped button with the old layout
  and the missing final line with the 24-row body cap restored.
- **Key decisions:** Keep Close clickable while keyboard and mouse scrolling
  expose the full result. Clear refresh progress and restore the binding
  in the worker's final cleanup.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:**
  - `tests/test_sitrep_tui_app.py:2191` — The tab remap test clears shared
    keybinding registrations during cleanup. Two saved-switcher shortcut
    tests fail if they run afterward in the same process.
