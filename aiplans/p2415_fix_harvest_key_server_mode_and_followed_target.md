---
Task: t2415_fix_harvest_key_server_mode_and_followed_target.md
Base branch: main
Output branch: main
---

## Implementation plan

- [ ] Use `tmux_run_async` for the two tmux calls in `sitrep_close.py`. Update the Python and live tmux test doubles. Add `sitrep_close.py` to the existing MonitorClient surface test and verify it catches the old calls. The private-call audit found only those two unsupported accesses. The full monitor's `_run_offloaded` calls are already in `GATEWAY_NAMES`.
- [ ] Preserve the short `internal:<ExceptionType>` toast. Show the exception message as plain text in the result dialog and keep failed harvests ineligible for closing.
- [ ] In minimonitor, title the result `Harvest followed agent: <window>` for live and frozen agents. At keypress, capture the focused card from the same focus lookup used by `s`. When it represents a different agent, include a note that names both windows and explains how to switch to the highlighted agent and harvest it. Proceed with the harvest and retain the existing close confirmation. Keep `h:harvest` as requested. Keep `f` and `k` in their existing confirmation flows, which already identify the target.
- [ ] Update the minimonitor overview and shortcut reference, the sitrep workflow, and the frozen-agent instruction in the sitrep reference to identify the followed target and how to switch windows.

## Verification

- [ ] Exercise the real `MonitorClient` SERVER gateway for both live and frozen harvests. Confirm both flows reach the result dialog and perform the expected tmux calls.
- [ ] Exercise `h` with another agent card focused and check the header, both names, and `s` guidance. Check that exceptions appear only in the dialog detail and offer no close. Run the affected monitor and sitrep tests and the isolated tmux live test if available.

## Risk

### Code-health risk: low

None identified. The public tmux gateway preserves argument and return semantics. The targeting note leaves capture, identity checks, and close confirmation in the shared flow.

### Goal-achievement risk: low

None identified. Server-mode coverage and a focused-card UI test exercise the reported failures directly.
