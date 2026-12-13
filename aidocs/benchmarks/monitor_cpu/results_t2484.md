# What a live minimonitor's own CPU is spent on (t2484)

Status: partial. The method, its self-test and the isolated benchmark are
complete. No live window was captured, so the live CPU of a minimonitor is
not attributed. The privileged sampler is on hold: `live_capture.py` refuses
live mode (see "Open before any live capture").

## Summary

- A subscribed minimonitor used about 1.5% of a core on 2026-12-07/09
  (77–90 instances, 1-minute load 14–36). On 2026-12-13 the 41 monitors of
  this checkout used 0.40% each (recorder, 09:31–09:42, load 1.5–5.0, 11
  live agents): the busy state is not present, so the 1.5% is not yet
  explained.
- The tools here measure, read-only, the CPU of every observed burst of a
  monitor's threads and read what ran inside it. On the isolated benchmark
  (4 monitors, 12 quiet agents) the refresh tick has the largest estimate,
  38% of main-thread CPU, but is not ordered above painting; 21% of
  main-thread CPU is spent in wake-ups shorter than 1 ms that no read
  reaches.
- Nothing in this file is a live result. The task was closed as partial on
  2026-12-13 after four review rounds on the sampler left one design question
  open: how the privileged memory reads are bound to the selected process.

## Open before any live capture

Two things are known to be wrong or unfinished. Neither affects the
benchmark figures below, which were taken without root on processes the
benchmark itself started.

1. **The memory reads are not bound to the selected process** (Method). The
   acceptance criterion for a later task: the first memory read and every
   later one are bound to the selected process. A probe on a throwaway child
   showed one partial route: with a seccomp filter in the sampler that makes
   `process_vm_readv` answer "not implemented", the system unwinder
   (CPython 3.14.10) opens `/proc/<pid>/mem` once, keeps the descriptor and
   reads through it (2000 of 2000 reads, 0.005 ms each; after the child
   exited the read returned 0 bytes). That binds the later reads only: the
   unwinder still opens the descriptor and reads debug data by pid number
   when it is constructed, before any check can follow. It does not meet the
   criterion. A reader that opens the descriptor through the process handle
   would; none was written.
2. **`sizes` and `assign` disagree across code revisions.** `sizes` counts a
   project's monitors over all revisions and can list a window that `assign`
   refuses. `assign` picks the revision with the largest group before it
   counts the monitors still unsampled there, so it can refuse when a
   smaller revision would do. Both need one feasibility rule per revision.

## Levels of evidence

Every table names its level. They are never mixed.

| Level | What | How |
|---|---|---|
| **measured** | CPU per monitor and thread role; body, gap and wait of every observed burst | `schedstat`, exact |
| **estimated** | CPU of a class (refresh tick, stream update, painting, …) | burst body × share of the burst's reads in that class, with sensitivity bounds |
| **sample mix** | how the reads of a class divide among cause rows | counts of reads; never CPU |
| **exploratory** | any table whose block set failed a gate | printed, not a result |

The estimate rests on two assumptions, printed with every table:

1. the read instants do not depend on what the target is doing (they are
   placed at random and the target is never stopped);
2. a read reports the class that was active at that instant.

The fixtures show the method works under their conditions. They do not give
an error figure for a live window.

## Method

`live_capture.py` (root, read-only) follows up to 8 monitors. In blocks of
60 s with sampling (ON), each between two blocks of 60 s without (OFF):

- while a thread sleeps, its state is read once per millisecond;
- an **observed burst** is a run of consecutive reads that find the thread
  runnable. It is not one wake-up: two wake-ups separated by a sleep shorter
  than a read interval count as one burst. `schedstat` is read when the burst
  starts and when it ends: **body** is the on-CPU time between the two,
  **gap** the on-CPU time since the previous burst ended (wake-ups too short
  to be seen, and the head of this burst), **wait** the run-queue wait;
- inside a burst, every 0.5 ms at a random instant, the stack of the thread
  is read and, for the main thread, the asyncio task that is running. Each
  read records how late it started after the instant planned for it.

A target is named `pid:start` (its start time). The capture opens the
target's `/proc/<pid>` directory once, before admission, and reads the
process's `/proc` files only through that handle, which stays bound to the
process when the pid number is given to another one. A target whose start
time differs is refused before the capture starts; a target that exits is
never read again.

**The memory reads are not bound to the process.** The unwinder calls
`process_vm_readv` with the pid number, when it is constructed and in every
read, and the standard library has no reader that takes a process handle.
Each of these calls (the construction, every read, every repeat) is made only
when

1. the handle says the process still exists, and
2. the kernel's pid cursor is clear of the target: pid numbers are handed
   out in a cycle, and more than 32,768 numbers must still be handed out
   before the cycle reaches the target's number. Otherwise the read is
   withheld, recorded as unread and counted;

and is followed by a second check through the handle; if that fails the
result is discarded and the target is never read again. A call whose two
handle checks pass read the admitted process.

This is not an identity guarantee by the kernel: the call still names a
number. For it to reach another process, the target must exit and be reaped
after the first check, and more than 32,768 processes must then be created
before the call's last memory read, microseconds to about 3 ms later. Two
things would break that: a process with CAP_SYS_ADMIN or
CAP_CHECKPOINT_RESTORE in the initial pid namespace that picks pid numbers
itself (a checkpoint-restore tool), and a small `pid_max`. In live mode the
capture refuses to run when `pid_max` is under 4,194,304, when the cursor
cannot be read, or when at its start the cursor is within 262,144 numbers
before a target. A reader bound to the process would need an unwinder
written against `/proc/<pid>/mem`; that was not built.

`live_series.py` (unprivileged) records every monitor's CPU and run-queue
wait per thread role every 5 s (the threads other than the main one are
followed by thread id, so that one exiting does not lower the figure; an
interval in which a thread was lost is unresolved for those threads),
whether it is subscribed to the status server every 15 s, and what its neighbour pane is every 60 s. It also picks the
sampled monitors and their controls: unsampled monitors of the same group.

`live_stacks.py report` builds the tables. A block set (one group, one host
state) gets measured CPU only, with its other tables marked exploratory, when
a `schedstat` boundary reading is missing, the wait share is above the range
the self-test validated, it has fewer than 3 cycles, the capture's hash is
not the validated one, a sampler effect exceeded ±10% or could not be
resolved to 5%, or fewer than 5 sampled or 5 control monitors remain.

**One cohort per block set.** The sampler-effect check, its resolution and
the class tables use the same monitors and the same cycles: the monitors that
are valid in the ON block and both OFF blocks of every cycle of the set, have
every recorder rate, and (sampled side) pass the realized-sampling check. A
monitor short of that is left out of all three and counted in the report.
Reference replays follow the same rules: a monitor counts only where it was
subscribed, kept its group and provably ran the assignment's code revision,
and a replay counts only when every sampled and every control monitor of the
table is complete in all of its cycles.

**Evidence per block.** For a sampled monitor the socket inode at both block
boundaries comes from the capture; when a boundary reading is missing the
block is unverified for that monitor, and the recorder never stands in.

**Code revision.** The recorder computes, for every grouping snapshot and
checkout, the set of files a minimonitor can import (the static import
closure of `minimonitor_app.py` inside `.aitask-scripts`, 79 files) and from
it a revision (a digest of their contents) and the time any of them was last
written. A monitor provably runs that revision when it started after the
last write. One started before it may run other code, and nothing read-only
says which: its revision is **ambiguous**. `assign` leaves ambiguous
monitors out, as sampled and as controls, takes the monitors of one revision
only (a project can span checkouts) and writes that revision into the
assignment. The report gives a monitor, sampled or control, a block only
when every grouping snapshot around the block shows it proven on that
revision, in the capture and in every reference replay; an assignment that
names no revision validates no block. An ambiguous snapshot, a snapshot
taken before revisions were tracked (before 13:00 on 2026-12-13), or a change of revision
inside the block leaves the block out. Because the revision is content and
the ambiguity rule uses file write times, a checkout rolled back to an older
commit is seen as what it is. Not seen: imports made through `importlib`.

**Run-queue wait.** Besides own CPU, the differential and shared effect on
run-queue wait are reported per role with their resolution. They do not gate
a table. Where the controls' OFF wait is zero in a cycle there is no relative
effect, and the absolute one (pp of a core) is given alone.

**Upper bounds.** A class's upper bound holds, besides its own reads, all CPU
that no read assigns: the gap, ambiguous bursts, and the unread, unknown-class
and read-hole share of every burst, whether or not a read of that burst
shows the class.

### Three things the reads cannot do

- **The stack is cut.** The unwinder returns only the innermost run of
  Python frames; the chain stops wherever C code called back into Python (a
  class call reaching `__init__`, `map`, `sorted(key=)`, a generator resumed
  from C, an asyncio callback). The frame that started the work is often
  missing. The class therefore comes first from the running asyncio task and
  its coroutine chain, which is not cut, and only then from the stack. A read
  that neither decides is **class unknown** and goes to every class's upper
  bound.
- **Reads are torn.** The target keeps running, so about 30% of the reads of
  a real minimonitor fail or come back empty (none on the fixture). A failed
  read is repeated at once, three times at most. If reads failed more in one
  kind of code than in another, the mix would be biased; the counter
  comparison below is the check on that, and it holds only for the
  benchmark's workload.
- **Short wake-ups are not seen.** A wake-up shorter than the 1 ms state poll
  is found only by chance. Its CPU is measured (it is the gap) but belongs to
  no class.

## Validation

All with the `live_capture.py` bytes of sha256
`ab9bb5354a7e1f0b9842276222ea2e852a538a3b56f77d2461f41829c5ef5884`. The
committed file differs from those bytes by one statement, the refusal of live
mode (sha256 `bb3d2df08f06da38b943ea34422a4ab55722777352166d4e3cfa12bc568d841c`);
the full self-test and the benchmark were not repeated on it.

### Self-test (`live_stacks.py --selftest`)

Run 2026-12-13 13:00–13:16, kernel 7.3.6, Python 3.14.10, load 2–17 (the
run's own busy loops included): **passed**, no failed case.

Earlier full runs of the same day, each on the capture file as it then was:
10:15, 11:19 passed with no failed case; 10:59 failed only a lateness check
that was itself wrong and was replaced; 12:17 passed overall but one of its
96 process-levels (profile `mid`, 1 busy loop) missed the accounting
tolerance (measured CPU 1.1% off the fixture's own clock, limit 1% or 3 ms),
which by the rule cut that run's validated wait share for `mid` to 7%. That
file was replaced after the third review, so the run was not repeated; it
shows the 1% tolerance is close to the fixture clock's own noise.

**Asyncio fixture**, 8 processes sampled by one capture, 60 s per level, each
process pinned to its own CPU beside 0, 1, 3 and 7 busy loops. Required for
each of the 8: burst body + gap equals the thread's `schedstat` CPU (1% or
3 ms); every class's true CPU inside its bounds (three standard errors of
the read count allowed); misread rate under 2%; 95% of read intervals within
two slots; with no contention, the tick class's lower bound at least 70% of
its true CPU; of two targets read in one sweep, the one read later carries
the larger lateness.

| Profile | State poll / read slot | 0 | 1 | 3 | 7 busy loops | Validated wait share |
|---|---|---|---|---|---|---|
| `fast` | 1 ms / 0.25 ms | pass | pass | pass | pass | up to 37% |
| `mid` (used) | 1 ms / 0.5 ms | pass | pass | pass | pass | up to 37% |
| `slow` | 2 ms / 0.5 ms | pass | pass | pass | pass | up to 35% |

A live block set whose main-thread wait share is above 37% gets CPU totals
only.

**Variants** (profile `mid`, 30 s each):

- *Hidden work* (bursts of 10 ms: 1 ms of tick in ten pieces, 9 ms of stream
  between them): stream estimated at 90.0% and 90.8% (true 90.3%);
  tick never placed above stream.
- *In step* (pieces locked to the 0.5 ms read slot, true stream share 70%):
  with the jitter switched off the estimate is 87–88% and the true CPU falls
  outside the bounds in 4 of 4 processes, which is the failure the random
  instants prevent. With jitter the estimate is 70–72% and the true CPU is
  inside the bounds in 4 of 4.
- *Short callback* (0.3 ms at the tick's `await`): true CPU inside its bounds
  in 8 of 8 processes. The estimates rest on 10 to 23 reads and differ from
  the truth by up to 28%, which is why a class needs 200 reads to be ordered.

**Negative controls**, each failing as designed:

- classifying single samples by the on-CPU advance across one stack read:
  13 of 400 brackets (3.2%) on a child that never stops running;
- upper bound without the gap and ambiguous CPU: the tick class's true CPU
  exceeds it in 8 of 8 processes;
- lower bound without the waiting term: 1.6 ms for a class that may have used
  none (synthetic burst).

**Synthetic cases** (all pass): ordering (ambiguous CPU given to the
runner-up, one monitor or one block supplying the lead, under 200 reads);
exposure; host state per cycle and window names; OFF rate; threshold
crossing (−19.6%, refused); same blocks (busy set alone +13.6%, refused);
matched noise; realized sampling (60% read rate, crowding, rising lateness);
subscription states; sizes and assignment; sample-mix bounds; read holes;
admission on real disposable processes in all three modes; unread CPU
reaching a class that no read of the burst shows (end to end, from bursts to
the ordering); a burst without a read counting in the read rate; an effect
never computed on fewer cycles than given; worker threads followed by thread
id in the recorder, and the busy trigger taken from monitors present in both
samples; a zero baseline in the effect computation; the code revision on a
scratch git repository (closure contents, an edit outside the closure, a
commit, and a rollback to the first commit, after which a monitor launched
under the second one is ambiguous); assignment leaving out monitors with an
ambiguous revision and refusing a group made only of them; assignment taking
the 12 monitors of one revision out of 20 on two, and refusing 20 monitors on
three revisions or monitors without a tracked one.

**Capture loop, deterministic** (the capture file's own loop on a fake clock
with fake processes and a fake unwinder; nothing is read): a process that
ends during the first stack call, during the running-task call, or during a
repeated call gets no further call, nothing of that read is recorded and the
target is dropped; a process already gone gets no call; a live one gets two
handle checks per call. The unwinder is not constructed for a process
already gone or with the pid cursor near it, and is dropped when the process
ends during construction. With the pid cursor 999 numbers before the target
no unwinder call is made and the reads are recorded as unread; once the
cursor has passed, reads resume. Two targets read in one sweep, identified by the slot
number the loop writes, differ in lateness by exactly the 0.6 ms the first
read took. The gates of the
live report are run on synthetic windows: a clean window passes and orders
its classes; a foreign hash, a missing boundary reading, a wait share above
the range, one matched replay in place of six, a +15% differential effect,
four of eight targets read at half rate, four sampled monitors left after
the subscription filter, four sampled monitors without a recorder rate in
one OFF block, reference periods in which no monitor was subscribed, and a
worker thread exiting inside a block on every control each give an
exploratory table with the reason. So do: capture boundary socket readings
missing for all eight targets; reference periods holding only five of the
table's eight sampled monitors; a change of recorder line format inside a
cycle; eight of twelve controls with an ambiguous code revision; a change of
the code revision inside one ON block; snapshots without a tracked revision
(no table at all); eight sampled monitors proven on one revision and twelve
controls proven on another (no control is valid, or no sampled monitor when
the assignment names the controls' revision); an assignment naming no
revision; reference periods in which every monitor ran another revision
than the capture's (no replay). With two monitors short of a rate, or two sampled
monitors with an ambiguous revision, the other six carry the check,
its resolution and the ordering over all five cycles. A +50% wait effect on
the main thread is reported as such, with absolute figures only for the
other threads, whose baseline is zero.

**Identity** (a private user and pid namespace, no privilege): a sampled
process is killed 1.5 s into a 9 s block and another process, busy on two
threads, is started on the same pid number. The capture records nothing
after the first process is reaped (0 reads, 0 bursts) and issues no memory
read after it (every unwinder call is timed), marks the target gone, every
read through the old handle fails, and the pid number is refused when given
with the old start time. Control: the capture file as it was before this
rule (sha256 `9636a2cd…`) records 495 bursts and 3657 reads of the second
process in the same test.

Every check added in the four reviews of 2026-12-13 was run against the code
with its fix taken out (27 variants) and fails there. For the lateness check
this holds for the deterministic case; the check on the real fixture levels
uses the recorded slot number and was not run against the old calculation.

### Real stacks: isolated benchmark

Existing harness, scratch tmux server, 2026-12-13 13:17–13:21, load 4.8–6.2:
one arm `--launch probe1 --ptracer`, 12 quiet agents, 4 monitors, sampled
with `live_capture.py --bench --on 240 --off 2 --cycles 1` (profile `mid`).
One block of 240 s and 4 monitors: no sampler-effect check is possible, so
this table is a check of the tool, not a result about live monitors.

Measured main-thread CPU: **0.207% of a core per monitor**. It divides into
classes 0.151, gap 0.043 (21%), read holes 0.010 and ambiguous bursts 0.003.
The other threads use 0.043%, nearly all of it in the gap. Sampler CPU: 9.6 s
in 240 s (4.0% of a core) for 4 targets. No read was withheld by the
pid-cursor guard.

| Class (main thread) | Estimate | Lower | Upper | Reads |
|---|---|---|---|---|
| refresh tick (timer) | 0.078 | 0.074 | 0.136 | 1469 |
| layout and painting (screen update task) | 0.031 | 0.030 | 0.092 | 602 |
| event loop, callbacks, Textual internals | 0.012 | 0.012 | 0.075 | 349 |
| shared filter read (worker task) | 0.009 | 0.009 | 0.072 | 260 |
| worker or other task, no framework frame | 0.006 | 0.006 | 0.069 | 150 |
| Textual message handling, no framework frame | 0.004 | 0.004 | 0.067 | 83 |
| every other class | 0.003 or less each | | | 386 |

Percent of a core per monitor. **Not ordered:** the tick's lower bound
(0.074) is below the upper bound of painting (0.092), because every upper
bound carries the 0.06 that no read assigns (gap, holes, ambiguous bursts,
unread and unknown-class reads). The estimates say the tick is 2.5 times
painting; the bounds do not exclude that the unassigned CPU is all painting.

Reads: 3299 on the main thread, 46% repeated at once after a torn read, 4.2%
of unknown class (task unread and stack cut 2.5%, unread 1.1%, stack cut with
no task 0.7%). Realized sampling per target: 0.82–0.87 of the nominal read
rate, 97.1–98.3% of intervals within two slots, no lateness trend. Three
of the four pass; one fails on the crowding ratio, 0.79 against the limit
of 0.80 (the other three had too few overlapping reads for a ratio). In a
live table that target would be left out. With profile `fast`, an earlier
capture of four such monitors reached 0.59–0.67 of the read rate and failed.

Sample mix inside the refresh tick (1469 reads; shares of reads, not CPU):
list entries and card text 32.1% [29.1–38.9]; task and gate lookups 19.1%
[16.1–25.5]; marks 11.4% [8.4–17.6]; list diff and widget update 9.9%
[6.8–15.9]; tmux queries made by the client 9.9% [6.8–15.9]; refresh, own
body 4.2%; workflow phase 3.0%; 27 unmapped functions under 1% each, 5.6%
together.

Three captures of the same kind with earlier versions of the capture file
(11:36, 11:45, 12:34; load 1.3–8.2) gave 0.185–0.227% measured, tick
0.067–0.091, painting 0.023–0.033, crowding ratios 0.87–1.26 with all
targets passing, and the same order of the sample mix. The measured CPU of
these arms varies by a fifth between runs; the shares do not.

**Counters against reads, synchronous sites.** Both sides include callees,
in the same four processes and 240 s (main-thread CPU 1989 ms). Counter =
the wrapper's thread-CPU counter; reads = burst body × share of the burst's
reads showing the site's frame.

| Site | Counter ms | Reads ms | Difference, pp of main-thread CPU |
|---|---|---|---|
| `_build_list_entries` | 413.4 | 365.6 | −2.4 |
| `_agent_card_text` | 228.8 | 195.5 | −1.7 |
| `gate._entry_for` | 174.4 | 172.4 | −0.1 |
| `_plan_in_place_list_update` | 153.2 | 145.6 | −0.4 |
| `_kick_shared_filter_read` | 108.3 | 4.9 | −5.2 |
| `_apply_list_updates` | 71.6 | 64.5 | −0.4 |
| `_refresh_own_live_state` | 47.7 | 47.8 | 0.0 |
| `_dispatch_refresh_maintenance` | 45.5 | 14.1 | −1.6 |
| `task.get_task_info` | 21.9 | 17.7 | −0.2 |
| `_compute_completed_panes` | 17.6 | 28.8 | +0.6 |
| `client._on_applied` | 17.2 | 2.7 | −0.7 |
| `client._seed_cache` | 15.3 | 2.2 | −0.7 |
| `state.apply` | 13.0 | 0.5 | −0.6 |
| `_rebuild_session_bar` | 11.9 | 12.5 | 0.0 |
| six sites under 6 ms each | 18.5 | 11.8 | within ±0.1 each |

Largest difference 5.2 pp, inside the ±10 pp set beforehand. The reads
understate in three places, each with a known reason: sites reached through
a C call, where the stack is cut below them (`_kick_shared_filter_read`,
`_dispatch_refresh_maintenance`); stream callbacks of about 60 µs, which
fall into the gap (`client._on_applied`, `client._seed_cache`,
`state.apply`); and the 21% of CPU in the gap generally (the three largest
sites read 5–15% low). This is supporting evidence for this workload only,
not a bound for a live window.

**Not comparable** (the counter spans an `await` and includes other tasks'
CPU): `_refresh_data` (counter 1220.7 ms, reads 719.3), `_update_own_window_info`
(236.0, 49.1), `_check_auto_close`, `_maybe_build_own_agent_panel`,
`_rebuild_pane_list`.

## Host states measured

| Date, time | Monitors | This checkout | Load (1 min) | Live agents | Own CPU per monitor | State |
|---|---|---|---|---|---|---|
| 2026-12-07/09 (t2437, t2443) | 77–90 | not recorded | 14–36 | many | about 1.5% | the state to explain |
| 2026-12-13 09:31–09:42 | 75 | 41 | 1.5–5.0 | 11 | 0.40% (main 0.27, other threads 0.12) | quiet; recorder only |

The 2026-12-13 row is the recorder's reading of 30 monitors beside frozen
placeholders (8 + 22) over five 60 s blocks, with no sampler running. The
recorder was restarted at 10:55 for a new line format (thread-id tracking)
at 12:13 and at 13:00 for the code-revision rule. Only snapshots from 13:00
on carry a tracked revision, so reference stretches before 13:00 validate no
block. An interval that spans the 10:55
change of format, or a restart after it, gives the main thread's CPU only:
no figure for the other threads and no total. Before 10:55 the other
threads' figure is a sum over the threads present, used only while the
thread count is unchanged (it was 4 in all but 5 of 68,964 readings).

## Population and feasible comparisons (2026-12-13 10:13)

**Under the code-revision rule (13:00) the table below overstates what can be
sampled in this checkout.** Two files of the import closure
(`lib/frozen_sitrep.py`, `lib/sitrep_harvest.py`) were written at 09:04 and
09:11 on 2026-12-13 by other work in the checkout. The 36 aitasks monitors
started on 2026-12-12 are therefore ambiguous; the 5 started later are
proven current, too few for a window. thinking_backend (15 beside a frozen
placeholder, one window of 7) and thinking_app (13, one window of 6) are
unaffected: their closures were last written on 2026-12-11, before their
monitors started.

75 minimonitors, all subscribed to one status server (one server per tmux
server, not per project).

| Framework copy | Monitors | Beside a frozen placeholder | Beside a live agent | With a shadow pane | Windows |
|---|---|---|---|---|---|
| aitasks | 41 | 30 | 11 | 9 | frozen: two of 8; live: one of 5 |
| thinking_backend | 16 | 15 | 1 | 1 | frozen: one of 7 |
| thinking_app | 15 | 13 | 2 | 2 | frozen: one of 6 |
| aitasks_go | 3 | 3 | 0 | 0 | none |

A group is sampled only with at least 10 monitors (5 sampled, 5 controls).
**Infeasible in this population:** a split by cause for monitors with a shadow
pane (9), for aitasks_go (3), and for live-agent neighbours outside this
checkout. Their CPU totals still come from the recorder.

## Live windows

None. No capture was taken, and `live_capture.py` has never run as root on
this host.

## What was not separated

No live figure exists, so no live cause was separated. Known from the
benchmark:

- CPU in wake-ups shorter than 1 ms (the gap) has no class.
- A counted site reached through a C call is under-read: the stack is cut
  below it (`_kick_shared_filter_read`, `_dispatch_refresh_maintenance`).
- Stream decode and apply run in callbacks of about 60 µs and fall almost
  entirely into the gap.

## Hand-offs

None made. The tasks that own a possible cause (t2421 shared filter refresh,
t2445 tick beside frozen agents, t2224 render on push, t2352 frozen-sitrep
badge in the status server, t2485 shadow capture off the tick, t2223 server
tick) got no note, because there is no live finding to give them. The
benchmark figures above describe 4 monitors beside 12 quiet agents and are
not evidence about the 1.5% state.

## Scope and limits

- Read-only: no monitor or status server was restarted or signalled.
- A class figure is an estimate, never a measurement. Nothing read-only can
  bound what ran between two stack reads.
- Cause rows are a sample mix. A sampler can record one row too rarely and
  another too often by the same amount, and a capture cannot show that.
- At most 8 monitors per window, so small classes may stay "not ordered".
- No follow-up benchmark was run: there is no leading live class to confirm.

## Deviations from the plan

1. The class of a read comes from the running asyncio task first, then from
   the stack, because the unwinder cuts the stack at every call from C into
   Python. Reads that neither decides are "class unknown".
2. A torn read is repeated at once, three times at most.
3. An interval between two reads longer than three slots makes only its own
   share of the burst unknown (a **read hole**), not the whole burst, unless
   the burst is half hole or more. A failed task read can take 3 ms, and
   under the first rule that removed most large bursts.
4. A third cadence profile, `mid` (1 ms state poll, 0.5 ms read slot), is the
   default: `fast` (0.25 ms read slot) reaches only 0.59–0.67 of its nominal
   read rate on real minimonitors and fails the realized-sampling check.
5. `live_series.py assign` takes `--project --group --label --seed`: one
   capture samples one group of one framework copy.
6. Self-test criteria: "true CPU inside the bounds" allows three standard
   errors of the read count; the accounting identity allows 1% or 3 ms; the
   in-step variant uses the 0.5 ms slot and its negative control must put the
   true CPU outside the bounds; the gap-term negative control is checked on
   the tick class.
7. Cause rows fall back from a function table to a per-file table.
8. Reference stretches for the sampler-effect resolution leave out the
   minutes in which the self-test or a benchmark arm loaded the host.
9. Changes after a review on 2026-12-13, all before any live capture. The
   capture file changed (new hash; self-test and benchmark repeated on it):
   targets are `pid:start` and their `/proc` files are read through a handle
   bound to the process (the memory reads are not: see Method); lateness is
   recorded per read.
10. Unassigned CPU of a burst goes to the upper bound of every class, also of
    classes no read of that burst shows. The benchmark's upper bounds rose by
    about 0.01 pp of a core.
11. The effect check, its resolution and the tables share one cohort and one
    cycle set; nothing is dropped inside the effect computation. The plan let
    each monitor contribute over its own valid time.
12. Reference replays apply the subscription and group rules of a live table.
    The stretch at the very start of a recording has no subscription
    snapshot before it and no longer counts.
13. A burst without a read counts in the realized read rate.
14. The recorder follows worker threads by thread id, and its busy trigger
    uses the monitors present in both samples of the minute.
15. Second review on 2026-12-13, before any live capture; the capture file
    changed again. Every unwinder call sits between two handle checks (it was
    one check after the whole read with its repeats); each read carries its
    sweep's slot number; `pid_max` is recorded and must be 4,194,304 in live
    mode. The memory reads remain by pid number: see Method.
16. A sampled block needs the capture's own socket readings at both
    boundaries.
17. A reference replay needs every monitor of the table, not five per side.
18. No figure for the other threads, and no total, across a change of the
    recorder's line format.
19. The code version is enforced in `assign` and in the report and read again
    for every grouping snapshot. After a third review it is a content
    revision of the minimonitor's import closure, with ambiguity decided by
    file write times (the plan compared the process start with the time of
    the last commit touching `monitor/`, which a rollback moves backward).
20. Run-queue wait effects are reported per role (the plan asked for them;
    they were missing).
21. Third review on 2026-12-13; the capture file changed again: the
    unwinder's construction is guarded like every read, and a pid-cursor
    guard withholds any memory read while the kernel's pid cycle is within
    32,768 numbers of a target.
22. Fourth review on 2026-12-13: sampled monitors and controls must share
    the assignment's code revision (before, each only needed a proven
    revision of its own). Live captures are on hold until the memory reads
    are bound to the process or the residual is accepted.
23. The task was closed as partial on 2026-12-13: no live window, no
    hand-off. `live_capture.py` refuses live mode. The plan's live windows,
    hand-off notes and follow-up benchmark were not done.
