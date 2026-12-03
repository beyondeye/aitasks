---
Task: t2415_fix_harvest_key_server_mode_and_followed_target.md
Base branch: main
Output branch: main
---

## Implementation plan

- [x] Capture the caught exception's message in `_harvest_close` and pass it to `HarvestResultDialog`. Keep the existing short verdict for the toast.
- [x] Render the error message as literal text in the scrolling dialog body. Use “Harvest stopped before closing the agent” in the failure verdict. The second identity read can return a different run or no pane, so this wording describes the action Harvest took. Use the existing short reason when the exception supplies no message or the failure comes from a Harvest report. Keep the failure button dismiss-only and preserve the close guard.

## Verification

- [x] In `tests/test_monitor_sitrep_harvest_close.py`, raise an exception with a multiline message containing markup-like square brackets in the shared harvest flow. Use the existing Textual dialog harness at 40×24. Check literal text in the rendered widget, including text reached by scrolling, and click the visible dismissal button. Check that the toast still shows only the short failure reason and that dismissal triggers no close or drop.
- [x] Extend the identity-change case to cover a missing pane on the second read. Check that the failure dialog preserves the reason and reports that Harvest stopped before closing. Run the focused Harvest suite.

## Risk

### Code-health risk: low

None identified. The dialog reuses its existing plain-text body and failure guard.

### Goal-achievement risk: low

None identified. The regressions cover the rendered diagnostic, dismissal in a narrow terminal, and the verdict when a pane changes or disappears.

## Post-Review Changes

### Change Request 1 (2026-12-03 00:08)

- **Request** — Keep dismissal reachable in the 40×20 frozen-agent failure dialog with a multiline error.
- **Resolution** — Reproduced the clipped button at 40×20. Docked the dismissal row and sized the scrolling body from the space remaining after layout. Extended the rendered regression to exercise scrolling and click-to-dismiss in the frozen-agent case.
- **Files** — `.aitask-scripts/monitor/sitrep_close.py` and `tests/test_monitor_sitrep_harvest_close.py`.

## Final Implementation Notes

- **Actual work done:** The failure dialog shows the exception message as plain text, falls back to the reported reason, and says “Harvest stopped before closing the agent.” The toast retains its short failure reason.
- **Deviations from plan:** Review added a 40×20 frozen-agent regression alongside the 40×24 live-agent case.
- **Issues encountered:** The independent body height cap clipped the dismissal button in the frozen-agent case. Docking the dismissal row and allocating the remaining space to the error body fixed the layout.
- **Key decisions:** Both apps use the shared dialog and close guard. Tests cover literal multiline errors, scrolling, dismissal, and a pane changing or disappearing during the identity recheck. All 183 tests across the Harvest and sitrep window suites passed.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:** None
