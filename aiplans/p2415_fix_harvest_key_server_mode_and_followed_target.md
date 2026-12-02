---
Task: t2415_fix_harvest_key_server_mode_and_followed_target.md
Base branch: main
Output branch: main
---

## Implementation plan

- [ ] Capture the caught exception's message in `_harvest_close` and pass it to `HarvestResultDialog`. Keep the existing short verdict for the toast.
- [ ] Render the error message as literal text in the scrolling dialog body. In the failure verdict, explicitly say the agent was left open. Use the existing short reason when the exception supplies no message or the failure comes from a Harvest report. Keep the failure button dismiss-only and preserve the existing close guard.

## Verification

- [ ] Add a regression in `tests/test_monitor_sitrep_harvest_close.py` that raises an exception in the shared harvest flow. Check the unchanged toast, the literal message and left-open confirmation in the dialog, and the dismiss-only button. Run the focused Harvest suite.

## Risk

### Code-health risk: low

None identified. The dialog reuses its existing plain-text body and failure guard.

### Goal-achievement risk: low

None identified. The regression exercises the exception from the worker through the result dialog.
