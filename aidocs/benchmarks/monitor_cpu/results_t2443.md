# t2443 — CPU of monitor maintenance on a live host

Measured 2026-12-09 on one Linux host (24 CPUs) with
[`maint_children.py`](maint_children.py), which polls `/proc` for a window and
charges each maintenance helper the CPU it and its reaped children used inside
the window. How the script attributes CPU is in its header.

All figures are cores (CPU-seconds per second of window).

## Before: every monitor runs its own maintenance

300 s window. 94 monitors were open (90 minimonitors, 4 monitors) across five
projects, each project running its own framework copy. 1-minute load at the end
of the window: 14.4. Every monitor ran the whole maintenance sequence by itself
every 600 s.

Maintenance helpers that were direct children of a monitor: 4.45 cores.

| By helper | Cores |
|---|---|
| `sitrep_refresh.py run` (one per project root, per monitor) | 2.71 |
| `aitask_sitrep_harvest.sh all` | 0.98 |
| `agent_freeze.py reconcile` | 0.52 |
| `aitask_sitrep_harvest.sh crashed` | 0.19 |
| marks and sessions purges | under 0.01 each |

| By framework copy that ran the helper | Cores | Monitors open (counted after the window) |
|---|---|---|
| `thinking_backend` | 1.95 | 18 |
| `thinking_app` | 1.52 | 15 |
| `aitasks` | 0.48 | 40 |
| `animeless` | 0.36 | 5 |
| `aitasks_go` | 0.08 | 3 |

The `aitasks` row is low for its 40 monitors because part of them had been
started from a working tree that already held this change, and so ran no
maintenance of their own.

The same window, for comparison: the 90 minimonitors' own CPU was 1.34 cores
(1.5% each).

**Cross-check.** The helpers attributed to minimonitors sum to 1244 CPU-seconds;
the minimonitors' own `cutime+cstime` grew by 1844 in the window. The second
figure also counts what a helper used before the window opened, if it was
reaped inside it, and every child that is not maintenance. The true figure for
the window is therefore between 4.45 and 6.6 cores.

Cost of one run of each helper on this host, from the same window (CPU-seconds
per run, including its children):

| Helper | CPU-s per run |
|---|---|
| `sitrep_refresh.py run`, root `aitasks` | 7 to 14 |
| `sitrep_refresh.py run`, other roots | 0.5 to 5 |
| `aitask_sitrep_harvest.sh all` | 7 to 9 |
| `agent_freeze.py reconcile` | 4 to 5 |
| `aitask_sitrep_harvest.sh crashed`, per root | 0.2 to 2 |

## Expected after, from the per-run costs

One pass runs the purges, one reconcile, one `harvest all`, and for each of the
five project roots one crash check and one refresh. Summing the per-run costs
above gives 35 to 55 CPU-seconds per pass. With one pass per 600 s per tmux
server and sessions store that is 0.06 to 0.09 cores, against 4.45 before.

This is an estimate, not a measurement: it assumes one tmux server, all five
projects on framework copies that have this change, and helpers that cost the
same inside a pass as they did under a monitor.

## After: measured

660 s window on the same day, starting 2 minutes after `ait monitor
--restart-server` and `ait minimonitor --respawn-all --existing-only` (64
minimonitors restarted, 13 started by hand left alone). 81 monitors open.
1-minute load at the end: 15.9.

Host-wide comparison. Every row is a sum of the script's printed rows, so the
rows it does not print (under 0.005 cores each) are the residual line:

| | Before (300 s) | After (660 s) |
|---|---|---|
| Helpers started directly by monitors of the four other projects, whose framework copies do not have this change | 3.91 | 3.52 |
| Helpers started directly by this project's monitors | 0.48 | 0.31 |
| Maintenance passes, with the helpers inside them | 0.01 | 0.12 |
| Residual: rows too small to be printed | 0.06 | 0.06 |
| Whole host | 4.46 | 4.01 |

The host total barely moved, because 3.52 of the 4.01 cores are spent by the
other projects' monitors. Those keep running everything by themselves until
their framework copy has this change. Their figure differs between the two
windows although they had 41 monitors open in both. The cause was not
established; a 300 s window holds only half of each monitor's 600 s cycle, so
it depends on which runs fall inside it.

This project's monitors, separately from the host total:

- The 0.31 cores of directly started helpers are five runs of the old
  sequence in the window (5 `sitrep_refresh.py run` per root, 5 `harvest
  all`, 5 `reconcile`). Restarted monitors start no helper of that kind, so
  these come from monitors that were not restarted. They were not identified
  one by one.
- The restarted monitors' maintenance is the 0.12 cores: three pass processes
  in 660 s at 26 CPU-seconds each, all started by a minimonitor because no
  server ran the job (first point below). The claim records at the end of the
  window show the passes 600 s apart. This is the fallback path only. Passes
  started by a status server were not measured on this host.

Two things the run showed that the estimate above does not cover:

- The passes were started by minimonitors, not by the status server
  (`runner=client` in every claim record). All projects on one tmux server at
  one framework version share one status server socket. After the restart the
  first client to reconnect was another project's, so the replacement server
  runs that project's older code and lists no shared job. This project's
  monitors then took turns, one pass per interval, which is the designed
  behaviour for a server that does not cover the job. Server-run maintenance
  on this host needs the other projects on a framework copy with this change.
- The other projects' monitors also refresh this project's list (root
  `aitasks` in their rows, 18 to 25 CPU-seconds per run). An older copy takes
  no claim, so it is not held back by a pass that just ran.

Raw output of both windows is not kept in the repository. Re-run with
`python3 aidocs/benchmarks/monitor_cpu/maint_children.py <seconds>`.
