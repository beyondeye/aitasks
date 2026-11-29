---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [monitor, tmux]
gates: [risk_evaluated]
anchor: 2175
created_at: 2026-11-29 13:15
updated_at: 2026-11-29 13:15
---

## Origin

Deferred from t2372 (plan §6, decided with the user at planning). t2372 fixed
`switch_to_pane_anywhere`'s half move: it now does one id read and ONE
full-target `switch-client -t $S:@W.%P`. That fix covers
`TmuxMonitor.switch_to_pane` (`.aitask-scripts/monitor/monitor_core.py`, the
monitor, minimonitor and applink `focus` jump) because it calls the fixed
primitive. Its cross-session jump still has no client source: without
`client=`, tmux picks the client.

The monitor runs over a control client in its helper session (t2051), so "the
current client" is the control client.

## Scope

- **monitor and minimonitor:** infer the initiator from each TUI's own pane,
  using t2372's `_sitrep_initiator` inference (the lone writable viewer of a
  pane, one `list-clients` read) over the subprocess gateway. Then move it with
  the guarded `switch_client_to_pane(pane, client=, client_pid=)`.
- **applink `focus`:** there is no local terminal, so decide which client (if
  any) the phone's focus request moves.
- **an explicit trusted identity for `ait sitrep open`:** take
  `--client`/`--client-pid` from a tmux binding's
  `#{client_name}`/`#{client_pid}`. This closes the inference residuals
  documented in `aidocs/framework/sitrep.md` ("The initiator is inferred").
- **the producer contract:** the producer never reads `TMUX_PANE`.

## References

- t2372's archived plan (`p2372_*`): the focus contract, the inference and its
  residuals, the `from_pane`/`from_session` guard.
- `tests/test_sitrep_window_select_live.sh`: the live harness, with
  `AIT_LIVE_TMUX_BIN` for a tmux 3.3a.
- Related: t2394, which pins the switch target's session in session groups.
