---
Task: t2410_sitrep_tui_refresh_progress_and_clipped_close_button.md
Base branch: main
Output branch: main
---

# Sitrep refresh progress and dialog layout

1. In `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`, expose the current refresh message as a reactive string on the app. Bind a small status widget to it beneath the main header and beneath the item detail title. Hide the widget when the message is empty, and give the active message one visible, non-focusable row.
2. In `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`, set the message before each awaited step in `_harvest_refresh`: `Refreshing… (1/3) Harvesting`, `Refreshing… (2/3) Checking for crashes`, and `Refreshing… (3/3) Updating items`. Use the active message to guard against duplicate runs. Keep the third message visible through the store reload. Clear the message and refresh bindings in `finally` so errors and cancellation release the UI. Keep the existing last-refresh header, interactive result dialog, and startup toast.
3. In the shared `_DIALOG_CSS`, dock the button row at the bottom of the bounded dialog box. Make the ordinary dialog box a `VerticalScroll` and place the title and content in its normal flow, with no nested scroll in the Result dialog or fixed 24-row body cap. This preserves content-sized short dialogs and lets long Result, Confirm, Dismiss, and Push content scroll past their pinned buttons. Keep the Label Filter, Manual Request, and Ask Agent compositions and their specialized compact layouts. Keep the result button label as Close. Avoid adding a keyboard focus stop for a dialog box whose content already fits.
4. Add regressions in `tests/test_sitrep_tui_actions.py`. Feed a long canned refresh result through `r` at 80×24 and 120×30. Verify that Close is inside the dialog and screen, the last line can scroll above the button row, and a click dismisses the result. Check a second shared dialog with long content and verify short content still sizes naturally. Block the three runner calls with events and check that the current step is visible, advances, clears on completion, and preserves duplicate-run gating. Check the startup path and the item detail entry point.

## Verification

- Run the long-result region assertion against the original layout to confirm it catches the clipped button.
- Run the sitrep action and app test suites with `~/.aitask/venv/bin/python -m pytest`.
- Follow task-workflow Step 9 for gates, archival, and cleanup.

## Risk

### Code-health risk: low

None identified beyond the shared-layout and worker behavior covered by the planned regression tests. The affected code is local to the sitrep TUI.

### Goal-achievement risk: low

None identified. A headless Textual layout probe confirmed that the scroll container can fit short content, scroll to the last line of long content, and keep its docked buttons visible at both reported sizes.
