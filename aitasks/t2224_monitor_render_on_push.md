---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [monitor, minimonitor, performance]
gates: [risk_evaluated]
anchor: 2034
followup_kind: risk_mitigation
created_at: 2026-11-07 19:15
updated_at: 2026-11-07 19:15
---

## Origin

Risk-mitigation ("after") follow-up for t2037_3, created at Step 8d after implementation landed.

## Risk addressed

Up to one server tick of extra staleness in server mode.

From t2037_3's plan (`## Risk` / Goal-achievement): "In server mode the timer reads the subscription, so a card can be up to one server tick staler than with an in-process scan. Render on push would close this, but it is out of scope."

## Goal

Make `ait monitor` and `ait minimonitor` re-render when the subscription changes, instead of only on their own interval timer.

- `MonitorClient.add_update_listener(cb)` already calls `cb(Applied)` after every applied snapshot/delta (`Applied.changed` names the changed panes), and `add_mode_listener` reports mode switches (`.aitask-scripts/monitor/status_client.py`).
- Drive a read-only refresh (`_refresh_data(scan=False)`) from the listener, coalesced and dispatched with `run_worker` — never on the App message pump (`call_later` / `call_next` / `set_timer` all run there; see t2037_3's archived plan and `aidocs/framework/monitor_status_protocol.md` "Consumers: monitor and minimonitor").
- Decide whether the interval timer can then be lengthened or skipped while subscribed (it also drives marks, auto-close and maintenance, so it cannot simply stop).
- The minimonitor already diffs rendered card text (t2183), so a push-driven render of unchanged cards is cheap; measure the per-client CPU before/after with t2034_1's scripts (re-run in t2037_3's Final Implementation Notes).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:27Z.5a9ba327ad897145d5029fd4 from=t2437 from_verified=yes at=2026-12-07T16:01:26Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Finding from t2437 for this task (results section "Ranked follow-ups", item 3): halving the client tick (3 s to 6 s) saved 5.0 on quiet panes and 3.1 on changing panes at 8 clients (36-39%). Skipping the whole refresh on a tick where nothing displayed changed saved 10.8 on quiet panes (one replicate), but two things stand in the way: the idle badge counts seconds, so an idle card changes on every tick (t2450 addresses that), and upkeep (identity query, auto-close check, option reads, maintenance dispatch) runs from the same tick and would be delayed (t2449 moves part of it off the tick). On changing panes every delta is display-relevant, so render-on-push saves nothing there by itself. Latency today on changing panes: emission to delta applied about 1.1 s mean, emission to the end of the tick that shows it about 2.6 s mean and up to 5.8 s. Latency under the 6 s tick was not measured.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).
