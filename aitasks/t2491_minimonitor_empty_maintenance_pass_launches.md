---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [monitor, minimonitor, performance]
anchor: 2034
created_at: 2026-12-11 11:35
updated_at: 2026-12-11 11:35
---

## Observation (t2444, 2026-12-09)

This project's minimonitors, started at 13:02, before the t2443 commit at 18:08 (8f433bc3e), launched full maintenance passes far more often than once per interval:

- About 2,060 `lib/maintenance_pass.py run --runner client` processes in a 780 s window, plus 847 in an earlier 720 s window.
- Each pass lasted about 6 s (median), served nothing and cost about 0.03–0.16 CPU-s, for a total of 0.084–0.19 cores host-wide.
- A 30 s sample counted 79 launches from 31 parent minimonitors, up to four from one parent (one every 7.5 s). All passes used `--tmux-key 2d0b888256e321e6` and all five `--root`s.
- At the same moment, `maintenance_pass.schedule("2d0b888256e321e6")` returned a correct `due_at` about 7 min ahead, with `sweep_pending` false for marks and sessions. The marks, sessions and harvest claim records looked normal.

After the minimonitors were respawned on 2026-12-10 at 08:52, a 900 s window showed **no** empty passes, and the one real pass was started by the status server (`runner=server`).

Figures and method: `aidocs/benchmarks/monitor_cpu/results_t2444.md`, section "Passes with no observed work", and `pass_trace.py` next to it.

## The cause is not established

The respawn changed several things at once:

- it loaded the committed code instead of whatever the 13:02 processes had loaded;
- it reset each client's `MaintenanceDriver` state (`_last_start`, `_not_before`, the cached tmux key);
- it handed maintenance to the status server.

So "the launches stopped after a respawn" does not show that pre-commit code was the cause, and HEAD's **client** fallback path was not exercised after the respawn.

## Steps

1. **Record before changing anything**, for each minimonitor that launches passes:
   - which checkout and code it runs;
   - its process start time;
   - its runner kind;
   - the claim state: `python3 .aitask-scripts/lib/maintenance_pass.py status`, the marks, sessions and harvest records under `~/.config/aitasks/maintenance-claims/v1/`, and each root's `.aitask-sitrep/maintenance-claims/v1/root.json`.
2. **Exercise HEAD's client path in isolation:**
   - run minimonitors with `AITASKS_MONITOR_SERVER=0` on an isolated tmux socket (pin `AITASKS_TMUX_SOCKET`) with HEAD code;
   - count `maintenance_pass.py run` launches per minute with `pass_trace.py --tmux-key <isolated key>` (the key filter keeps the isolated passes apart from live passes of the same checkout; a pass with no step seen is reported as "no work observed", which /proc cannot confirm as no work);
   - expect about one full pass per interval across all clients.
3. **If launches repeat**, trace `MaintenanceDriver._tick` in `.aitask-scripts/monitor/maintenance.py` against what each client's `schedule()` returns:
   - a `started` result re-arms `_not_before` to +5 s;
   - `_due_at` falls back to `_last_start` when the records give no `due_at`;
   - find what keeps `now >= due_at` true.
4. **If HEAD does not reproduce it**, record that measurement. Close the task without a code change, and state that the cause is unexplained and was most likely pre-commit working-tree code; that last point is a hypothesis.

Related: t2481 (manual verification of t2443) has a client-mode checklist item. Claim age alone cannot reveal this problem, because empty passes do not re-stamp claims.
