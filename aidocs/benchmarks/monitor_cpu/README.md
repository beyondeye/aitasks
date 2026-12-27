# Monitor CPU benchmark

Measures what several minimonitors watching one tmux server cost, per process
and per piece of repeated work. Built for t2437; results of that run are in
[`results_t2437.md`](results_t2437.md). Later live-host measurements of
monitor maintenance: [`results_t2443.md`](results_t2443.md) (before and after
running it once per tmux server) and [`results_t2444.md`](results_t2444.md)
(the cost of one complete maintenance pass), and
[`results_t2484.md`](results_t2484.md) (what a live minimonitor's own CPU is
spent on). [`results_t2445.md`](results_t2445.md) compares a frozen-window
tick reduction with general designs, as upper bounds per neighbour group
(`rounds_t2445.json`, `summarize.py --groups` / `--profile`).
[`results_overlaps.md`](results_overlaps.md) measures the status server's
file-overlap job at 1, 30 and 90 subscribers (`overlap_load.py`).

Nothing here edits a file under `.aitask-scripts/`. Counters and "what if this
work were skipped" switches are applied from outside by a launcher wrapper.

## Safety rules

- Every tmux call goes through `bench.py`'s `Tmux.run`, which refuses any
  socket name that is not `ait_t2437_*` and drops `TMUX` / `TMUX_PANE`. The live
  server (`-L ait`) cannot be addressed. `run_arm.sh --selfcheck` proves it.
- The tmux server, every pane and every helper run with a scratch `HOME`,
  `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `XDG_RUNTIME_DIR`, `TMPDIR` and
  `AITASKS_TMUX_SOCKET=<scratch socket>`, set in the server's environment and
  again on every pane command line (a pane inherits the *server's* environment).
- Panes run in a generated scratch project: `git archive HEAD` of `ait` and
  `.aitask-scripts/` plus fixture tasks. Each minimonitor runs its periodic
  maintenance (marks purge, sessions purge, sitrep harvest) against that project
  and that scratch home, never this repository. Using `HEAD` also keeps other
  sessions' uncommitted edits out of the measurement.
- Before sampling, each client's `/proc/<pid>/environ`, working directory and
  command line are checked, and so is the status server's environment. A failed
  check ends the arm.
- Teardown signals only pids the arm started and sends `kill-server` to the
  guarded socket. `bench.py reap` removes servers left by a run that was killed.
- `bench.py live` is read-only: it reads `/proc` of the live minimonitors and
  makes no tmux call.
- `live_series.py` and `live_stacks.py` are read-only and unprivileged. The
  only tmux call is one `list-panes` per live socket; a benchmark socket is
  refused.
- `live_capture.py` is the only file that runs as root. It reads `/proc` and
  the targets' memory (`process_vm_readv`), never signals or stops a process,
  starts no subprocess and opens no file for writing: its output goes to
  stdout, which the caller's shell redirects. It runs only from a root-owned
  copy, with `/usr/bin/python3 -I -S`, and admits only minimonitors of the
  calling user that are not on a benchmark socket (at most 8). Without root it
  accepts only benchmark clients (`--bench`) or the self-test fixture.

## Files

| File | Role |
|---|---|
| `procstat.py` (`cpurate.sh`) | `/proc` collector: own CPU, child CPU with window-boundary accounting, 0.1 s child poll. `--selftest`. |
| `bench.py` (`run_arm.sh`) | `snapshot` builds the scratch project; `arm` runs one arm; `selfcheck`; `reap`; `live`. |
| `fakeagent.sh` | Stand-in agent pane: 300 coloured lines, then `quiet` or `changing` (one line per 2 s, each with its emission time). |
| `mm_probe.py` | Starts minimonitor with counters and ablation switches. Fails at start if any patch site is missing (`MM_PROBE_CHECK=1` only checks). |
| `srv_probe.py` | The same for the status server the clients auto-start. |
| `run_matrix.py` | The measurement matrix, in rounds of arms that run side by side. Re-runnable; finished arms are skipped. `--max-rounds N` stops after N rounds; `--extra FILE` appends rounds from a JSON file; `--only-extra` runs only those. |
| `extra_rounds_t2437.json` | The rounds t2437 added after its first results: two re-runs, the `a10` switch, and the 4-client growth checks. |
| `summarize.py` | Tables and verdicts from the arm files. `--selftest`. `--groups [--pair A:B]` splits arms by `beside_frozen` and compares matched windows; `--profile ARM` is a per-site profile by neighbour group (t2445). |
| `maint_children.py` | Live-host measurement of maintenance CPU for a window: passes and their helpers by project and by who started them, plus helpers that are direct children of monitors on older framework copies. Read-only. |
| `pass_trace.py` | Live-host trace of each maintenance pass of this checkout (or `--checkout`), optionally one tmux key (`--tmux-key`): its lifetime CPU and the part inside the window, whether that figure is final or a lower bound, wall time, each step in order, and drift calls by refresh root and worker. Also counts passes in which no maintenance step was seen. Read-only. |
| `live_series.py` | Live host, unprivileged: `record` (own CPU and run-queue wait of every minimonitor per thread role every 5 s, subscription state every 15 s, grouping every 60 s), `groups`, `sizes` (which groups are large enough to sample), `assign` (sampled and control monitors for one capture), `stop`. Data in `~/.cache/aitasks/t2484/`. |
| `live_capture.py` | Live host, root: measures every observed burst of on-CPU time of up to 8 minimonitors and reads their stacks inside the bursts. See "Live attribution" below. |
| `overlap_load.py` | Load of the status server's file-overlap job: a real `StatusServer` with 1, 30 and 90 subscribers, overlaps off and on, and 90 clients without a server. Uses the isolation of `bench.py` and the working tree instead of `HEAD`. |
| `live_stacks.py` | `report` (tables from a capture, the assignment and the recorder data), `compare` (a benchmark capture against the wrapper's counters), `--selftest`. |

## Run

```bash
B=/some/scratch/dir                      # ~30 MB per concurrent arm
PY=~/.aitask/venv/bin/python
bash aidocs/benchmarks/monitor_cpu/cpurate.sh --selftest
bash aidocs/benchmarks/monitor_cpu/run_arm.sh --selfcheck
$PY aidocs/benchmarks/monitor_cpu/summarize.py --selftest
$PY aidocs/benchmarks/monitor_cpu/bench.py snapshot --base "$B"
$PY aidocs/benchmarks/monitor_cpu/run_matrix.py --base "$B" \
    --extra aidocs/benchmarks/monitor_cpu/extra_rounds_t2437.json   # about 100 min
$PY aidocs/benchmarks/monitor_cpu/summarize.py --out "$B/out"
```

The overlap job (about 16 min; exit status 1 unless every arm is valid and every
limit is met):

```bash
$PY aidocs/benchmarks/monitor_cpu/overlap_load.py run --base /some/empty/dir
```

One arm by hand:

```bash
$PY aidocs/benchmarks/monitor_cpu/bench.py arm --base "$B" --name try1 \
    --agents 12 --clients 8 --mode shared --panes quiet --launch probe1 --abl a3
```

`--launch` is `plain` (the real `minimonitor_app.py`), `probe0` (wrapper,
counters off) or `probe1` (wrapper, counters on). `--abl` needs a probe launch.
`--ptracer` (probe launches only) lets `live_capture.py --bench` read the
clients' stacks without root.

## Live attribution

What the live minimonitors spend their own CPU on, without restarting or
signalling them. Method, levels of evidence and limits are in
[`results_t2484.md`](results_t2484.md).

```bash
D=aidocs/benchmarks/monitor_cpu
python3 $D/live_series.py record --hours 12 --detach     # unprivileged recorder
/usr/bin/python3 $D/live_stacks.py --selftest --out ~/.cache/aitasks/t2484/selftest.json
python3 $D/live_series.py sizes                          # which groups can be sampled
python3 $D/live_series.py assign --project aitasks --group frozen --label w1 --seed 1
```

Live captures are on hold: `live_capture.py` refuses live mode, because its
stack reads are not bound to the selected process (below, and
`results_t2484.md`, "Open before any live capture"). The commands that follow
describe the intended procedure and do not run until that is resolved.

`live_capture.py` is reviewed, then installed as a root-owned copy, and every
capture runs that copy. The capture records the sha256 of its own bytes and
`report` refuses a capture whose hash is not the checkout's:

```bash
sudo install -D -o root -g root -m 0644 $PWD/$D/live_capture.py \
    /usr/local/lib/aitasks-t2484/live_capture.py
sha256sum $D/live_capture.py /usr/local/lib/aitasks-t2484/live_capture.py
sudo /usr/bin/python3 -I -S /usr/local/lib/aitasks-t2484/live_capture.py \
    --on 60 --off 60 --cycles 5 --label w1 --pids <pid:start list printed by assign> \
    > ~/.cache/aitasks/t2484/w1.capture.json
python3 $D/live_stacks.py report --capture ~/.cache/aitasks/t2484/w1.capture.json \
    --assign ~/.cache/aitasks/t2484/assign_w1.json \
    --validated ~/.cache/aitasks/t2484/selftest.json
python3 $D/live_series.py stop
sudo rm -r /usr/local/lib/aitasks-t2484                  # when done
```

`assign` prints each target as `pid:start` (the process start time). The
capture refuses a pid number that no longer belongs to that process and stops
reading a target that exits. Run `assign` again if a capture is refused for
that reason.

The stack reads are not bound to the process. The capture holds a handle
on each target's `/proc` directory, and its thread state and CPU counters are
read through that handle. The stacks are not: the standard library's unwinder
reads memory by pid number. Each such read is made only while the handle says
the process exists and the kernel's pid cursor is far from the target, and
its result is discarded when the handle says afterwards that the process is
gone. A recorded read therefore came from the admitted process, but a read
made in the instant after a target exits could touch another process that
received its number.

`assign` and `sizes` leave out a monitor that started before the last write
to any file it can import: which code it runs cannot be told. `assign` fixes
one code revision for the capture; the report uses a monitor, sampled or
control, only in blocks where it provably ran that revision. When `sizes`
leaves a monitor out for this reason, it prints each checkout's code revision
and the time of that last write.

A capture is 11 minutes: five 60 s blocks with sampling, each between two
60 s blocks without. The sampler's effect on the monitors is checked against
unsampled monitors of the same group, and needs 66 minutes of recorder data
without a capture, taken within 6 hours of it.

On a benchmark arm started with `--ptracer`, the same script runs without
root: `live_capture.py --bench --on 120 --off 2 --cycles 1 --pids <clients>`,
then `live_stacks.py report --capture FILE` and
`live_stacks.py compare --capture FILE --probe-dir "$B/out/<arm>.probe"`.

## What an arm does

1. Starts an isolated tmux server with N agent windows named
   `agent-pick-<id>`. The ids map to fixture tasks in a fixed cycle: Ready,
   Implementing with a gate ledger, Done, archived, no task file.
2. Checks that the framework's own discovery sees exactly that session, rooted
   in the scratch project, on the scratch socket.
3. Splits a minimonitor into the first K agent windows.
4. Waits for readiness, judged from outside through `/proc`, so it is the same
   for every launch kind and mode: 60 s (the maintenance startup grace) plus two
   ticks since the last client started, and no maintenance helper alive under
   any client for 15 s. Not ready within 180 s: the arm is discarded.
5. Measures two 60 s windows. A window is rejected when a maintenance helper was
   alive in it, when a client's effective mode was not the arm's mode at every
   sample (see below), when a boundary read could not be made coherent, or when
   boundary corrections contaminate it.
6. Tears down and writes `out/<name>.json`.

### Maintenance helpers (readiness and window rejection)

A child whose command line contains one of these is "maintenance"
(`procstat.MAINTENANCE_PATTERNS`): `maintenance_pass.py` (the pass a monitor
or the status server starts, `lib/maintenance_pass.py`), and the helpers it
runs: `aitask_agent_marks.sh`, `agent_marks.py`,
`aitask_frozen.sh`, `agent_freeze.py`, `aitask_agent_sessions.sh`,
`agent_sessions.py`, `aitask_sitrep_harvest.sh`, `sitrep_harvest.py`,
`aitask_sitrep_refresh.sh`, `sitrep_refresh.py`, `desync_state.py`.

In the scratch project the startup pass runs the marks purge, the sessions
purge with its frozen reconcile, and the sitrep harvest. The crash check and the
sitrep refresh were not seen to start a helper there.

### Effective client mode

A client that loses its subscription falls back to scanning tmux itself, and
both processes stay alive. Two outside signals are sampled for the whole window:

- a `tmux -C` control-client child (0.1 s poll): a subscribed client has none,
  a locally scanning client has exactly one;
- the client's pid among the peers of the status server's socket (`ss -xp`,
  once a second), and the status server's pid, which must not change.

`--kill-server-at S` stops the status server S seconds into the first window, to
show the rejection fire.

### Child CPU accounting

The kernel credits a child's whole lifetime CPU to its parent's
`cutime + cstime` when the child is reaped. `procstat.py` therefore takes the
change over the window and corrects both ends: it subtracts what children alive
at the start had already used, and adds what children alive at the end used
inside the window. A boundary read is accepted only if the parent's
`cutime + cstime` and the set of child identities are the same before and after
the child stats were read; otherwise it is retried. The status server (a child
of the client that started it) and a control client are persistent children and
go to their own bucket.

## Ablation switches (`--abl`)

Each switch removes one piece of work so its cost can be read as a difference.
A switch is a measuring device, not a proposed implementation: the saving it
shows is an upper bound, and several switches break behaviour.

| Switch | Removes | Breaks |
|---|---|---|
| `a1` | local completed-set derivation; reads the server's published set | a parked pane this client pins live can differ |
| `a2` | per-tick `GateSummaryCache.clear()` | nothing: the cache already keys on file identity |
| `a3f` | per-tick shared-filter read (`tmux show-options`) | filter changes from other instances |
| `a3k` | per-tick shared key-hint read (`tmux show-options`) | key-hint mode changes from other instances |
| `a3w` | own-window `list-panes` after its first success | identity confirmation for actions |
| `a3c` | auto-close `list-panes` check | auto-close |
| `a3s` | per-tick shadow lookup in the maintenance worker | concern offers, review loop |
| `a3` | all five above | all of the above |
| `a4` | pane-cache reseed after a delta that changed only idle time | nothing observed |
| `a5a` | on a tick where nothing displayed changed: completed set, own-card state and list entries are reused; upkeep and snapshot projection still run | nothing observed (see results) |
| `a5b` | the whole refresh on such a tick | delays upkeep and identity checks |
| `a8` | server: worst-case snapshot build and encode per commit | the guarantee that a resync reply fits the line limit |
| `a9` | client tick 6 s instead of 3 s | update latency |
| `a10` | the per-second count in the status badge: whole minutes from 60 s | the badge's resolution |
| `a11` | every timer tick while the followed agent is frozen, after the first full refresh (t2445; counted as `ticks_eligible_frozen` / `ticks_skipped_frozen`, checked before `a5b`) | all upkeep, identity checks and display updates beside a frozen agent; no visibility check |
| `a12` | beside a frozen agent, on 9 of every 10 eligible ticks: everything except the two shared-option read kicks and the own-window listing (t2445; counted as `ticks_reduced`, checked before `a11`) | display updates and upkeep for up to 9 ticks |
| `r1` | server: the per-tick shared-option reads and the stream's `options` member (t2522; `srv_probe.py`, counted as `r1_reads_skipped`). The client, seeing no sample, reads on its timer: the matched pre-t2522 producer and client | nothing a pre-t2522 build did not do |
| `r1c` | client: the stream's `options` sample, which reads as unknown (t2522; counted as `r1c_sample_ignored`), so the client reads on its timer while the server still reads and sends it. For attribution beside `r1` | nothing |

The shipped badge shows whole minutes from 60 s (t2450), so on a scratch
project that includes it `a10` is a no-op: below 60 s and from 60 to 999 s it
returns what the shipped formatter returns, and above 999 s it calls that
formatter. In the t2437 runs it called the old formatter above 999 s, so
those runs measured the shipped format everywhere except between 999 and
1000 s, where they showed the old `999s` instead of `16m`.

t2450 checked the shipped change with one matched quiet-pane pair (plain
launches, 12 agents, 8 clients, shared mode, both arms run at the same time,
windows 100% overlapping): total 7.86 before against 5.42 after (percent of
one core), a saving of 2.44, 31% of the total.
