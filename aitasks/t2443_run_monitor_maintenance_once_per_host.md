---
priority: high
effort: medium
depends: []
issue_type: performance
status: Ready
labels: [monitor, minimonitor, performance, sitrep]
anchor: 2034
created_at: 2026-12-07 12:35
updated_at: 2026-12-07 12:35
---

## Problem

Every `ait monitor` and `ait minimonitor` instance runs the full background maintenance pass on its own, every `_MARKS_PURGE_INTERVAL` (600 s), for every project root of every session on the tmux server. The work is identical whichever instance runs it, so its cost grows with the number of open monitors instead of the number of project roots.

The pass is `_maintenance()` in `AgentMarksMixin` (`.aitask-scripts/monitor/monitor_shared.py`): `_maybe_offer_concerns`, `_maybe_purge_marks`, `_maybe_purge_sessions`, `_maybe_harvest_sitrep`, `_maybe_detect_sitrep_crashes`, `_maybe_refresh_sitrep`. Each `_maybe_*` guards only against stacking within its own process (`*_inflight`, `*_due_at`). Nothing coordinates across processes; `lib/sitrep_refresh.py` states "There is no refresh mutex" (concurrent runs are safe, only wasteful).

## Measured evidence (2026-12-07, live host, 24 cores)

Host state: one tmux server (`-L ait`), 5 project sessions (aitasks, aitasks_go, animeless, thinking_app, thinking_backend, all with a sitrep store), 81 minimonitors + 5 monitors, 17 of 24 cores busy.

Method: for 300 s, poll `/proc` every 0.1 s, track each direct child of a monitor process and keep its last-seen `utime+stime+cutime+cstime` (so reaped descendants are counted), grouped by script, verb and `--root`. A minimonitor from one project was observed refreshing another project's root (`thinking_app/.aitask-scripts/lib/sitrep_refresh.py run --root /home/ddt/Work/aitasks`).

| Step | CPU-s per run | Runs in 300 s | Cores |
|---|---|---|---|
| `sitrep_refresh.py run`, root aitasks | 9.9 | 35 | 1.16 |
| `sitrep_refresh.py run`, root thinking_app | 4.7 | 35 | 0.55 |
| `sitrep_refresh.py run`, root aitasks_go | 4.4 | 35 | 0.51 |
| `sitrep_refresh.py run`, root thinking_backend | 3.3 | 35 | 0.39 |
| `sitrep_refresh.py run`, root animeless | 0.6 | 35 | 0.07 |
| `aitask_sitrep_harvest.sh all` | 9.2 | 39 | 1.19 |
| `agent_freeze.py reconcile` (sessions purge) | 5.2 | 37 | 0.64 |
| `aitask_sitrep_harvest.sh crashed` (5 roots) | 2.1 total | 43 each | 0.31 |
| marks purge, sessions purge wrapper, `desync_state.py snapshot` | < 0.1 | | ~0.01 |

About 39 CPU-s per monitor per 600 s, times 86 instances: roughly 5 cores in this window (7.7 in an earlier 120 s window; the passes come in bursts). Run once per host the same work is about 0.07 cores. For comparison the monitors' own processes used 1.4 cores (minimonitor, 1.7% each) and 0.2 cores (monitor, 4.1% each).

## Goal

Each maintenance step runs once per interval per host (per project root where it is root-scoped), however many monitors are open, and still runs when any single monitor is the only one open.

## Design questions to settle in the plan

- Where the single run lives. Candidates: (a) a cross-process claim per step (and per root), e.g. a due-stamp file claimed atomically before the run, so the first instance past the due time runs and the others skip; (b) the shared status server owns maintenance, since it is already one process per tmux server; (c) only the full `ait monitor` runs it. Option (c) fails when no full monitor is open; (b) must keep working in in-process fallback mode (`AITASKS_MONITOR_SERVER=0`) and with the Go backend.
- Scope of the claim: the tmux server, the host, or the project root. Sitrep stores are per root; marks and sessions stores are per user.
- A claimant that dies mid-run must not block the step for longer than one interval. A failed run must not count as done (today a failure retries after the same interval; keep that).
- Monitors on different framework versions (each project runs its own `.aitask-scripts/` copy against other projects' roots) must agree on the claim format, or degrade to today's behaviour.
- `_maybe_offer_concerns` is per-instance UI work; check which steps are truly instance-independent before moving them.
- Startup grace (`_MARKS_PURGE_STARTUP_GRACE`) and the "harvest and crash detection before refresh" ordering must survive.

## Coordination

- t2437 (Implementing) investigates what each minimonitor repeats on the status-server refresh path and will propose ranked follow-ups. This task is the follow-up for the maintenance pass, which that task's candidate list does not name. If t2437's plan chooses the status server as the owner of shared derived work, prefer the same owner here.
- t2352 (Implementing) moves the frozen sitrep badge derivation into the status server, the same "one derivation per producer" shape.
- t2224 notes the interval timer also drives maintenance; lengthening that timer must not change maintenance cadence.

## Verification

- A live test with several real monitor/minimonitor apps on an isolated tmux server (isolation as in `tests/test_monitor_status_server_live.py`), with stubbed maintenance scripts that log argv: over N intervals each step runs once per interval per root, independent of the number of apps; a control with one app shows the same count.
- Kill the claimant mid-run: another instance runs the step within one interval.
- Re-run the 300 s `/proc` measurement above on a comparable host load and record the before/after cores in the plan.
