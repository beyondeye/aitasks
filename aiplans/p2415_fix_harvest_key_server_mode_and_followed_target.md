---
Task: t2415_fix_harvest_key_server_mode_and_followed_target.md
Base branch: main
Output branch: main
---

## Implementation plan

- [ ] Capture the caught exception's message in `_harvest_close` and pass it to `HarvestResultDialog`. Keep the existing short verdict for the toast.
- [ ] Render the error message as literal text in the scrolling dialog body. Use “Harvest stopped before closing the agent” in the failure verdict. The second identity read can return a different run or no pane, so this wording describes the action Harvest took. Use the existing short reason when the exception supplies no message or the failure comes from a Harvest report. Keep the failure button dismiss-only and preserve the close guard.

## Verification

- [ ] In `tests/test_monitor_sitrep_harvest_close.py`, raise an exception with a multiline message containing markup-like square brackets in the shared harvest flow. Use the existing Textual dialog harness at 40×24. Check literal text in the rendered widget, including text reached by scrolling, and click the visible dismissal button. Check that the toast still shows only the short failure reason and that dismissal triggers no close or drop.
- [ ] Extend the identity-change case to cover a missing pane on the second read. Check that the failure dialog preserves the reason and reports that Harvest stopped before closing. Run the focused Harvest suite.

## Risk

### Code-health risk: low

None identified. The dialog reuses its existing plain-text body and failure guard.

### Goal-achievement risk: low

None identified. The regressions cover the rendered diagnostic, dismissal in a narrow terminal, and the verdict when a pane changes or disappears.
