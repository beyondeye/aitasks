# t2444 — CPU of one maintenance pass, after t2443

t2444 asked for the sitrep refresh to be made cheaper: the trail drift
subprocesses and the many short helper launches. It also said to measure first,
and to close without a code change if a whole maintenance pass turned out cheap
enough.

The threshold was 0.1 cores averaged over the pass's 600 s interval, that is
60 CPU-s per pass. Three passes were measured:

- window B's pass was under it, at 47.6–53.3 CPU-s;
- window A's pass measured 54.8 CPU-s, but that figure is sampled and has no
  upper bound, so it does not establish that the pass stayed under 60;
- window C's pass, during a crash-recovery batch on a heavily loaded host,
  used at least 99.2 CPU-s, well over it.

In window C the crash check, `harvest all` and the frozen reconcile measured
far more than in the other windows. t2444 closed without a code change, and
that cost went to a follow-up task (see "Scope decision").

All figures are from one Linux host (24 CPUs), measured read-only, with this
directory's [`pass_trace.py`](pass_trace.py) (per pass, step by step) and
[`maint_children.py`](maint_children.py) (host-wide, per helper). CPU figures
are CPU-seconds. A figure in cores is CPU-seconds per second of the 600 s
interval.

## Conditions

| | Window A | Window B | Window C |
|---|---|---|---|
| Time | 2026-12-09, 22:35–22:48 (780 s) | 2026-12-10, 10:14–10:29 (900 s) | 2026-12-11, 11:52–12:04 (720 s) |
| Monitors open | 79 minimonitors, 2 monitors, 2 status servers | 78 minimonitors, 2 monitors, 2 status servers | 67 minimonitors, 1 monitor, 2 status servers |
| This project's minimonitors started | 13:02, before the t2443 commit (18:08) | 08:52, after it | 08:52, after it |
| Pass started by | a minimonitor (`runner=client`) | the status server (`runner=server`) | the status server (`runner=server`) |
| Roots served | 5 | 5 | 4 (no `animeless`) |
| 1-minute load | about 9–13 | 31 at the start, 3.6 at the end | about 41–43 |

The roots were `aitasks`, `aitasks_go`, `animeless`, `thinking_app` and
`thinking_backend`. The window C pass was given no `animeless` root. The other
projects ran framework copies without t2443 in all three windows. In window C a
test suite was also running this checkout's maintenance script under other tmux
keys. `pass_trace.py` keeps passes apart by key, and those test passes are not
counted here.

## One complete pass

Each window held one scheduled pass that started and ended inside it.

| | Window A | Window B | Window C |
|---|---|---|---|
| Wall time | 57.3 s | 49.0 s | 109.1 s |
| Whole pass (own + reaped children) | 54.8 | 47.6–53.3 | at least 99.2 |
| Averaged over 600 s | 0.091 cores | 0.079–0.089 cores | at least 0.165 cores |
| How the figure was obtained | sampled from first to last sighting, last seen after its final step ended; no upper bound | sampled from first to last sighting; the upper bound is the status server's reaped-children growth | read from the exited pass (`exit=final`), but counted from its first sighting, so it misses the CPU the pass used before that: its interpreter start-up, before its first step at +0.1 s |

The steps, in pass order. Each figure is the larger of the step's two rows: the
deadline wrapper and the helper under it (see "Method"). A step's figure is a
lower bound, because it misses any children the step had not yet collected
when it was last seen. The steps therefore add up to less than the whole pass.

| Step | Window A | Window B | Window C |
|---|---|---|---|
| marks and sessions purges | 0.1 | 0.1 | 0.3 |
| frozen reconcile | 4.2 | 3.4 | 7.6 |
| `harvest all` | 6.9 | 5.9 | 13.7 |
| crash check, `aitasks` | 2.0 | 0.4 | 29.1 |
| crash check, other roots | 2.3 | 1.8 | 1.7 |
| refresh `aitasks` | 24.5 | 22.8 | at least 20.3 |
| refresh `aitasks_go` | 4.7 | 3.2 | 4.9 |
| refresh `animeless` | 0.7 | 0.6 | not run |
| refresh `thinking_app` | 4.7 | 4.1 | 5.4 |
| refresh `thinking_backend` | 3.5 | 3.2 | 3.7 |

In window C the `aitasks` refresh's own row read 17.0. It was last seen before
it collected its workers, so the table gives its Python drift calls instead,
20.3. In window C the crash check for `aitasks` ran 76
`sitrep_todo.sh retain` calls and 52 `sitrep_todo.sh recovery-apply` calls. No
crash check in the other windows ran calls in such numbers. These counts point
to a crash-recovery batch.

### Drift calls inside one pass

`trail_gather.py drift` is the Python process that carries the cost; its bash
wrapper adds about 0.1 per call.

| Refresh root | Worker | B calls | B CPU | C calls | C CPU |
|---|---|---|---|---|---|
| `aitasks` | item worker (`art:` handles) | 5 | 6.1 | 5 | 8.4 |
| `aitasks` | direction worker (trail files) | 7 | 9.8 | 7 | 11.9 |
| `aitasks_go` | item worker | 3 | 1.3 | 3 | 2.0 |
| `thinking_app` | item worker | 3 | 1.8 | 3 | 2.3 |
| `thinking_backend` | item worker | 2 | 1.2 | 2 | 1.4 |
| all | | 20 | 20.2 | 20 | 26.0 |

Window A shows the same 5 + 7 split for `aitasks` (12 calls, 15.7). The drift
calls are 42% of window B's pass and 26% of window C's.

### Short helper launches inside one pass

Window B:

- 151 `agent_sessions.sh show` and 60 `agent_sessions.py`;
- 55 `artifact get` (1.5 in all);
- 44 `sitrep_harvest.py plan` (1.5);
- 15 `sitrep_todo.sh set-state` (1.2).

Window C:

- 225 `agent_sessions.sh show` and 114 `agent_sessions.py` (1.5);
- 74 `artifact get` (3.3);
- 57 `sitrep_harvest.py plan` (5.0);
- the crash check's calls above: `retain` (10.0) and `recovery-apply` (9.8).

### Per-handle samples

These are standalone samples, taken outside any pass on 2026-12-09: one
`aitask_trail_gather.sh drift --trail <handle>` call for each distinct trail
handle in this project's `.aitask-sitrep/todo.md`. They are not per-run
figures.

| Handle | CPU | Verdict |
|---|---|---|
| `art:trail-applink` | 2.14 | STALE |
| `art:trail-goengines-export` | 1.81 | CURRENT |
| `art:trail-backlog-roadmap` | 1.78 | STALE |
| `art:trail-docs-improvement` | 1.34 | STALE |
| `art:trail-artifacts-and-attachments` | 1.24 | STALE |
| seven handles that do not resolve | 0.08 each | `ERROR:artifact_unresolved` |

## Scope decision

Window B is under the 0.1-core threshold. Window A measured under it, but
without an upper bound. Window C is over it, at least 0.165 cores, even though
it served four roots against five in A and B. The user decided to close t2444
without a code change, and to hand the window C cost to a follow-up task, for
these reasons:

- On the measured figures, a drift change would not bring window C under the
  cutoff. The cheaper of the two changes below avoids a direction-worker call
  only when the item worker already checked the same trail; the trace did not
  measure that overlap. Assuming every measured direction-worker call (11.9
  CPU-s) could be avoided leaves about 87 CPU-s (0.145 cores). Removing every measured drift call (26.0) would leave about 73
  (0.122 cores). Both are scenarios, not bounds: the pass and drift figures are
  both sampled lower bounds, so their difference bounds nothing.
- Three other steps measured far more in window C: the crash check for
  `aitasks` (29.1 CPU-s, against 0.4–2.0), `harvest all` (13.7, against 6–7)
  and the frozen reconcile (7.6, against 3–4). Together they measured 50.4 in
  window C against 9.7 in window B. This happened during a crash-recovery
  batch, on a host at load 41–43.
- Whether the refresh grew is inconclusive. It measured 38.1 in window A, 33.9
  in window B and at least 34.3 in window C, and window C's figure is a lower
  bound.

The follow-up is t2492: investigate what the crash check, `harvest all` and
the reconcile cost during recovery batches.

### What would reopen this

Drift is the largest cost inside the refresh. More roots, more trails or more
directions make it grow. If the refresh itself needs cutting, cut drift first.
Two options, by size:

- The direction worker and the item worker can check the same trail in one
  run. A per-run verdict keyed on the trail bytes would avoid the second call.
- A verdict cache across runs needs a key that covers every input drift reads:
  the trail content and the task-data state it compares against.

## Not this task

Two other costs seen in the same windows belong to other work.

### Older framework copies

Helpers started directly by monitors of the other projects cost 2.77 cores in a
720 s window on 2026-12-09, 2.63 cores in window B and 3.10 cores in window C.
That includes refreshes of root `aitasks` at 13–18 CPU-s each. These monitors
take no claim, so they keep running whatever passes run. Upgrading those
copies removes the load. t2482 covers which project's code maintains a shared
root.

### Passes with no observed work (window A only)

While this project's minimonitors from 13:02 were running, they started about
2,060 full `maintenance_pass.py run --runner client` processes in 780 s. In
none of them did the trace see a child process. Each lasted about 6 s (median)
and cost about 0.03 CPU-s: 65.5 in all, or 0.084 cores. A 30 s sample counted
79 launches from 31 parent minimonitors, up to four from one parent (one every
7.5 s). At the same time, `maintenance_pass.schedule()` returned a correct
`due_at` about seven minutes ahead, with no sweep pending. An earlier 720 s
window the same evening counted 847 such passes (0.19 cores, from
`maint_children.py`).

A pass that finds nothing due writes no record. So /proc cannot confirm that
these passes did no work; it shows only that none was seen.

In windows B and C, after the 08:52 respawn, this project's tmux key had no
such passes. The respawn changed several things at once: it loaded the
committed code, reset every client's schedule state, and handed the pass to the
status server. So the cause is not established, and HEAD's client path was not
exercised. The follow-up is t2491.

## Method

```bash
python3 aidocs/benchmarks/monitor_cpu/pass_trace.py 900
python3 aidocs/benchmarks/monitor_cpu/maint_children.py 900
```

Run both together, over a window that holds the next scheduled pass.
`maintenance_pass.schedule(<tmux key>)` gives the pass's `due_at`. To trace
one tmux key only, add `--tmux-key` and the key to the `pass_trace.py`
command; to trace another checkout, add `--checkout` and its directory.

- `pass_trace.py` reports a pass's lifetime CPU from the kernel's counters,
  and also the part used inside the window (`in_window`). The lifetime figure
  is final only when the trace read it from the exited pass before its parent
  collected it (`exit=final`). Otherwise it is a lower bound, and the tool
  adds an estimate of what it misses. For a pass started by the status server,
  `maint_children.py`'s cross-check gives an upper bound: the server's
  reaped-children growth, which also includes the server's other children.
- Polls are 50–100 ms apart, so processes shorter than that can be missed, and
  a process first seen late is charged only from that sighting. Call counts and
  per-step figures are therefore lower bounds.
- Sum either the wrapper row or the helper row, never both: the wrapper's
  figure contains the helper's once the helper is reaped. When the wrapper was
  last seen before that, its row is near zero and the helper row carries the
  cost.
- All three windows used earlier versions of `pass_trace.py`, with the same
  attribution rules. Every version counted a pass's CPU from its first
  sighting, so every pass figure here misses what the pass used before that.
  - The versions for windows A and B did not read final totals, matched this
    checkout by a fixed path, counted a pass as working when any child
    appeared, and did not read a command line again after an exec. So their
    pass figures are sampled estimates. Window A's no-work count is the passes
    in which no child was seen at all.
  - The version for window C read final totals, but judged "still running" by
    the time since the last sighting rather than by the final scan.

  The raw output of the windows is not kept in the repository.
