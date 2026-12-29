---
priority: medium
priority_changed_at: 1798563517426-20323fef
priority_reasons: [user_facing]
priority_explanation: "The documented harvest key fails in the normal setup, probably since v0.41.0 (2026-11-10). The user does not rely on it: agents that still hold useful information are frozen, then dropped with k or from sitrep when done. Nothing is lost when it fails, and the fix looks small."
priority_verified_at: 2026-12-29 18:58
effort: medium
depends: [t2584_3]
issue_type: bug
status: Ready
labels: [verification, bug]
anchor: 2584
followup_kind: verification_failure
created_at: 2026-12-29 09:33
updated_at: 2026-12-29 18:58
---

## Failed verification item from t2584_3

> monitor h opens its harvest dialog without waiting and shows the processing line, never safe to drop beside an open triage

### Source

- **Manual-verification task:** `aitasks/t2584/t2584_5_manual_verification_sitrep_guided_frozen_agent_workflow.md` (item #11)
- **Origin feature task:** t2584_3
- **Origin archived plan:** `aiplans/archived/p2584/p2584_3_frozen_drop_surfaces_processing_line.md`

### Commits that introduced the failing behavior

- 333804bb7 feature: Show processing status on frozen-agent drop surfaces (t2584_3)

### Files touched by those commits

- aidocs/framework/sitrep.md
- .aitask-scripts/frozenagent/frozenagent_app.py
- .aitask-scripts/lib/frozen_drop_line.py
- .aitask-scripts/lib/frozen_processing.py
- .aitask-scripts/lib/frozen_sitrep.py
- .aitask-scripts/monitor/frozen_fleet_dialog.py
- .aitask-scripts/monitor/minimonitor_app.py
- .aitask-scripts/monitor/monitor_app.py
- .aitask-scripts/monitor/monitor_shared.py
- .aitask-scripts/monitor/sitrep_close.py
- .aitask-scripts/sitrep_tui/sitrep_tui_app.py
- tests/lib/scratch_registry.py
- tests/test_frozen_fleet_dialog.py
- tests/test_frozen_processing.py
- tests/test_frozen_sitrep.py
- tests/test_monitor_frozen_drop_line.py
- tests/test_monitor_frozen_filter.py
- tests/test_monitor_markup_literal_sinks.py
- tests/test_monitor_sitrep_harvest_close.py

### Next steps

Reproduce the failure locally (see the commits and files above, and the origin archived plan for implementation context), identify the offending change, and fix. This task was auto-generated from a manual-verification failure in t2584_5 item #11.

## Diagnosis (from the verification run)

At commit `436a3b973`, `h` on a frozen agent fails at once in `ait monitor` and
in `ait minimonitor` when they are connected to the monitor status server, which
is the default. It failed on three presses, over two agents and both TUIs:

```
Harvest frozen agent: agent-pick-9
Error: MonitorClient: '_tmux_async' is producer state, not served by the subscription
Harvest stopped before closing the agent.
```

- **Cause:** `.aitask-scripts/monitor/sitrep_close.py` calls the private
  `self._monitor._tmux_async` in `_read_run_identity` and in `_harvest_for_close`
  (the live-agent capture). `MonitorClient.__getattr__` (`status_client.py`)
  serves only `GATEWAY_NAMES` in server mode and refuses that name.
- **Likely fix:** use the public `tmux_run_async`, which is in `GATEWAY_NAMES` and
  returns the same `(rc, stdout)`. Not tried here.
- **Control:** with `AITASKS_MONITOR_SERVER=0` the same key works. The dialog
  opened after 0.4 s, showed `Processing: checking…`, then "not finished — needs
  review, triage c1", and never said "safe to drop".
- **Nothing is lost when it fails:** the agent and its record are kept.
- `h` on a live agent takes the same first call, so it should fail too. That was
  not run.
- The existing tests did not catch it. A regression test needs a client in server
  mode, for both the frozen and the live route.
- **Origin, corrected:** the commit list above names t2584_3 because the failed
  item verifies it. The failing call is older: `52b8b65dc` (t2175_5) added it, and
  `3594c2798` (t2037_2) added the client that refuses it.
