---
priority: medium
effort: medium
depends: []
issue_type: test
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

An app timer that requests a full server scan per client would pass every in-plan check below the app.

From t2037_3's plan (`## Risk` / Goal-achievement): "Checks below the app could pass even if the real app interval asked for a full server scan per client, which would quietly defeat the resource savings. The unit-level 'App timer' test covers one mounted app (or two) against a producer's full-scan count. A live check of several mounted apps over real intervals against the real server's scan count is deferred as a follow-up."

## Goal

Add a live test that mounts several REAL `ait monitor` / `ait minimonitor` apps (their real `main()` / `_start_monitoring` / `set_interval` wiring, not hand-built `MonitorClient`s) on an isolated tmux server, sharing one real status server, and counts that server's full scans over several intervals.

- The status server is another process, so it needs a scan counter it exposes (for example a `stats` request or a field in `welcome.server`), added to `.aitask-scripts/monitor/status_server.py` and the protocol spec `aidocs/framework/monitor_status_protocol.md`.
- Exclude startup and intentional refresh actions; assert that the count of full scans over N intervals equals the server's own tick count (one scan per tick, independent of the number of mounted apps), with a control that mounts the apps in-process (`AITASKS_MONITOR_SERVER=0`) and shows the per-app scans.
- Reuse the isolation of `tests/test_monitor_status_server_live.py` `LiveCase` (scratch `-L` socket, `TMUX_TMPDIR`, `XDG_RUNTIME_DIR`, `HOME`, marks file) and the cleanup rules of `tests/test_monitor_apps_subscribe_live.py`.
- Existing coverage it extends: `tests/test_monitor_apps_subscribe.py::AppTimerTests` (unit level, fake producer) and `tests/test_monitor_apps_subscribe_live.py` (live, clients only, counts client-side `capture-pane`).
- If it is timing-sensitive under the xdist lane, add it to the runner's serial carve-out and to the CLAUDE.md list in the same commit.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:23Z.07a4db3ac642a6b375fe868c from=t2437 from_verified=yes at=2026-12-07T16:01:23Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Finding from t2437 for this task: in the counters-on arms the status server ran one full scan and one commit per 3 s tick, and clients applied 0.98 deltas per tick. A counter site that needs no new code path is StatusServer._tick_locked and _commit, as aidocs/benchmarks/monitor_cpu/srv_probe.py wraps them. Server tick thread CPU was 13-14 ms on 12 quiet panes against 7 ms on 12 changing panes. The status server cost did not move between 1 and 8 subscribers.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).
