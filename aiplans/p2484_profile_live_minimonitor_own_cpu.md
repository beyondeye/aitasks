---
Task: t2484_profile_live_minimonitor_own_cpu.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2484 — Attribute a live minimonitor's own-process CPU to its causes

## Context

A live minimonitor's own process used about 1.5% of a core on 2026-12-07/09
(77–90 instances, 1-minute load 14–36). t2437's synthetic workload reproduces
0.34–0.68%, so 50–80% of that CPU has no known cause and no task owns it.

Facts found while planning (2026-12-12, host up 1h16m, load 0.5):

- 73 live minimonitors in four projects (aitasks 38, thinking_backend 16,
  thinking_app 15, aitasks_go 3), each project on its own framework copy.
- They use **0.40%** each right now (45 s `/proc` sample: main thread 0.28,
  other threads 0.13), not 1.5%. About 7 of ~75 agent windows hold a live agent;
  the rest are frozen placeholders. The 1.5% state had many live agents. Only
  a busy window can explain it.
- No `py-spy` or `perf`. `kernel.yama.ptrace_scope=1`, so reading another
  process's stacks needs root. Python 3.14's `_remote_debugging.RemoteUnwinder`
  works (it reads memory with `process_vm_readv`; it never stops or signals the
  target): 0.027 ms per read, 0 failures in 2925 reads on a throwaway child.
- The targets run `/usr/bin/python3.14` (root-owned). `/usr/bin/python3 -I -S`
  imports `_remote_debugging` with a `sys.path` of three root-owned directories.
- **A stack sample cannot be turned into CPU.** While a thread runs, the kernel
  publishes its on-CPU time in chunks of about 1 ms, so one sample cannot be
  told running from waiting (388 of 400 brackets flat on a child using 99.5%
  of a CPU). And a sampler can under-record one cause and over-record another
  by the same amount, which no coverage figure shows.
- **The CPU of an observed burst can be measured exactly.** An observed
  burst is a run of consecutive polls that find the thread runnable; two
  wake-ups separated by a sleep shorter than a poll count as one. When a
  thread goes back to sleep, `schedstat` holds its exact on-CPU time. Polling the thread state
  every 1 ms and reading `schedstat` when a burst ends gave, on a child pinned
  beside 0, 1 and 3 busy loops, 6.3 ms per burst against a true 6.25 ms, and
  every burst was seen (24 of 24 in the 12 s sampled). The sum of all bursts
  is the thread's measured CPU by construction. What ran **inside** a burst
  is still known only from stack reads.
- **Subscription is visible read-only.** `ss -x -p` (unprivileged) pairs each
  monitor's socket inode with a socket the status server accepted on its
  `monitor-….sock` path. Today 3 of the 73 monitors run with an explicit
  `--interval`, which keeps them scanning in-process.
- Quiet-state population (one read-only tmux listing): aitasks 31 beside a
  frozen placeholder, 6 beside a live agent (4 of them with a shadow pane);
  thinking_backend 16, thinking_app 15, aitasks_go 3, all beside frozen
  placeholders. The grouping comes from `@aitask_frozen` on the neighbour pane,
  `@aitask_shadow_target`, and the neighbour's command.

Decisions the user made in planning:

- **Profiler access:** the user runs the capture with `sudo`, one command per
  window. Nothing else runs as root.
- **Windows:** sample the quiet state now, keep an unprivileged recorder
  running, and sample again when the host is busy. The task stays in flight
  (`Implementing`) between the two; `/aitask-pick 2484` resumes it.
- **Deliverable, approved by the user on 2026-12-13 in place of a measured
  class breakdown:** measured CPU per observed burst and per thread, plus a class
  ordering (refresh tick, stream update, timers, painting, workers) headed
  **"estimated"**, with its two assumptions, its sensitivity bounds and a
  check of the realized read timing in every live window. Nothing read-only
  can bound what ran between two stack reads, so no class figure is called
  measured, and the follow-up benchmark task confirms the leading class by a
  controlled comparison.

Outcome: `aidocs/benchmarks/monitor_cpu/results_t2484.md`, and each finding
handed to its owning task with its level of evidence. No file under
`.aitask-scripts/` changes.

## Files

All under `aidocs/benchmarks/monitor_cpu/`.

| File | Change |
|---|---|
| `live_capture.py` | new: the complete root-run entry point, standard library only, writes to stdout only |
| `live_stacks.py` | new: `report` and `--selftest` (unprivileged) |
| `live_series.py` | new: unprivileged recorder, grouping snapshot, sizes, sampled/control assignment |
| `mm_probe.py` | opt-in `MM_PROBE_PTRACER=1`: `prctl(PR_SET_PTRACER, PR_SET_PTRACER_ANY)` so a benchmark minimonitor can be sampled without root |
| `bench.py` | `arm --ptracer` passes that variable (probe launches only) |
| `README.md` | rows for the new files, the install and sudo commands, the safety rules |
| `results_t2484.md` | new: the results |
| `live_t2484_<label>.json` | new: one compact derived file per window (under 300 KB each) |

Raw captures stay in `~/.cache/aitasks/t2484/` and are not committed, as with
t2437's raw arm files.

## Implementation

### Pre-phase (risk mitigations)

Both run before the first sudo run in step 5.

1. [validate_sampler_under_contention] `live_stacks.py --selftest` runs the
   asyncio fixture of step 4, alone and pinned to one CPU beside 1, 3 and 7
   busy-loop children, **once per cadence profile** (`fast` and `slow`,
   step 1), and requires at every level:
   - the accounting identity: the bursts' body + gap CPU sums to the thread's
     `schedstat` CPU over the window within 1%;
   - every class's true CPU lies inside the bounds the report prints for it;
   - the misread rate (reads whose class differs from the fixture's logged
     schedule at that instant) is under 2%;
   - 95% of the intervals between in-burst reads are at most twice the
     profile's slot;
   - with no contention, the tick class's lower bound is at least 70% of its
     true CPU (the bounds are not empty).
   Every level is run at the **live scale**: 8 fixture processes sampled by
   one capture, as in a live window, and the criteria hold for each of the 8
   (so a target served late in the sampler's loop is tested too).
   A level that fails is outside that profile's **validated range**; a live
   window whose wait share is above the range gets CPU totals per thread role
   only. A profile that fails with no contention is not used for
   attribution at all.
   The rejected per-sample test (on-CPU advance across one stack read) is kept
   as a recorded negative control: it must classify under 10% of a
   continuously running child's samples as running.
2. [root_capture_review] `live_capture.py` is one complete file with no import
   beyond the standard library. Before the first sudo run:
   - show the user the whole file and its `sha256sum`, and the self-test and
     benchmark results obtained with exactly those bytes;
   - the user installs a root-owned copy and checks the hash:
     ```bash
     sudo install -D -o root -g root -m 0644 \
       /home/ddt/Work/aitasks/aidocs/benchmarks/monitor_cpu/live_capture.py \
       /usr/local/lib/aitasks-t2484/live_capture.py
     sha256sum /usr/local/lib/aitasks-t2484/live_capture.py
     ```
   - every capture runs that copy with `/usr/bin/python3 -I -S`. The script
     records the sha256 of its own bytes in its output, and `report` refuses a
     capture whose hash differs from the validated one. A later edit repeats
     validation, review and install.

### 1. `live_capture.py` — the sampler

Run as `sudo /usr/bin/python3 -I -S /usr/local/lib/aitasks-t2484/live_capture.py
--on 60 --off 60 --cycles 5 --label <l> --pids <list> > <file>`. The user's
shell opens the output file, so root writes no file. It never sends a signal,
attaches with ptrace, starts a subprocess, calls tmux, or opens a file for
writing.

**Admission**, one function `admit(pid, euid, bench)` deciding from
`/proc/<pid>/{status,cmdline,environ}`:

- **live mode** (no `--bench`): runs only as root with `SUDO_UID` set, and
  only when its own file and directory are owned by root and not writable by
  group or others. At most 8 pids. Each target must belong to `SUDO_UID`, its
  second command-line word must end with
  `/.aitask-scripts/monitor/minimonitor_app.py`, and its `TMUX` socket name
  must not start with `ait_t2437_`. A command line naming `mm_probe.py` is
  refused. A command line with `--interval` or `--lines`, or an environment
  with `AITASKS_MONITOR_SERVER=0`, is refused unless `--allow-unsubscribed` is
  given (such a monitor never enters the subscribed tables).
- **`--bench` mode**: refused when the effective uid is 0. Each target must
  belong to the caller, its second command-line word must be the
  `mm_probe.py` beside the checkout's `bench.py` (the wrapper changes
  `sys.argv` only; the kernel command line keeps `mm_probe.py`), it must have
  `MM_PROBE_PROJ` in its environment, and its `TMUX` socket name must start
  with `ait_t2437_`. The self-test fixture is admitted by a third explicit
  flag, `--fixture`, under the same uid rule.

**Polling rule** (one rule for every window), for every thread of every
target, in ON blocks. Two cadence profiles, both validated in pre-phase 1:
`fast` (idle slot 1 ms, in-burst slot 0.25 ms, the default) and `slow`
(2 ms and 0.5 ms). Every instant is placed uniformly at random inside its
slot, so no schedule of the target can stay in step with the reads.

1. While the thread sleeps, read its state from
   `/proc/<pid>/task/<tid>/stat` once per idle slot (no lock taken on the
   target; thread set re-listed every 5 s).
2. An **observed burst** (below: burst) is a run of consecutive reads in
   state `R`. It is not one wake-up: a sleep that falls between two reads
   joins two wake-ups into one burst, and the report never calls a burst a
   wake-up. At its first read
   take `schedstat` (on-CPU ns, run-queue wait ns); at the first read after
   it (state not `R`) take it again.
   - **body** = on-CPU time between those two readings. Because of the
     chunking the first may lag, so body can only understate.
   - **gap** = on-CPU time between the previous burst's end reading and this
     burst's first: wake-ups too short to be seen, plus the unpublished head
     of this burst. It belongs to no class.
   - **wait** = run-queue wait across the burst.
3. Inside a burst, once per in-burst slot: read the state and unwind the
   stack (`RemoteUnwinder`, kept open per target). A failed unwind is
   recorded as `unread`.
4. Per burst it stores: thread role (main or worker), the time of every read,
   body, gap, wait, and each read's stack.
5. `--on 60 --off 60 --cycles 5` (default): the capture starts and ends with
   an OFF block, so every ON block has an OFF block on each side (6 OFF
   blocks for 5 cycles, 11 minutes). In OFF blocks the sampler sleeps.
   At every block boundary it records every thread's `schedstat`, `loadavg`,
   its own CPU, and each target's socket inodes (`readlink` on
   `/proc/<pid>/fd/*`).

Raw stacks are stored and classes are assigned offline, so a rule can be
corrected without a second sudo run.

### 2. `live_series.py` — unprivileged recorder, grouping, sizes, assignment

- `record --hours 12`: every 5 s one line with `loadavg` and, per minimonitor
  and thread role, on-CPU ns and run-queue wait ns from `schedstat`; every
  60 s the grouping snapshot. It writes `busy.flag` when this project's
  instances average ≥ 1.0% own CPU over 60 s, stops by itself at `--hours`,
  writes a pid file, and is started detached (`setsid`). It reads every
  instance the same way.
- `groups`: reads `TMUX` and `TMUX_PANE` from `/proc/<pid>/environ`, runs one
  `tmux -S <socket> list-panes -a -F '#{pane_id}|#{window_id}|#{session_name}|#{window_name}|#{pane_current_command}|#{@aitask_frozen}|#{@aitask_shadow_target}'`
  (read-only; a benchmark socket is refused), and classifies each instance:
  neighbour `live:<agent>` / `frozen` / `none`, shadow yes/no, session,
  project. It records each framework copy's `git rev-parse HEAD`, whether
  `monitor/` is dirty, and whether a process started before the last commit
  touching `monitor/` (flagged, never pooled).
- **Subscription state**, taken every 15 s by the recorder and with every
  `groups` call, from one `ss -x -p` call. A monitor is **subscribed at a
  snapshot** when one of its socket inodes is the peer of a socket that its
  project's status server holds on its `monitor-….sock` path, its command
  line has no `--interval` / `--lines`, and its environment has no
  `AITASKS_MONITOR_SERVER=0`. Other states: *in-process* (explicit interval or
  the switch), *not connected* (fallback or reconnecting), *unverified* (`ss`
  failed or the server was not found).
- A monitor is **subscribed over a block** when it is subscribed at every
  snapshot inside the block and at the ones just outside it, and the capture
  recorded the same socket inode at both block boundaries. A block in which
  this fails is dropped for that monitor.
- `sizes`: prints per framework copy the count per group, the windows it
  allows, and the comparisons that are **infeasible**. Rules:
  - only monitors subscribed at the last four snapshots are eligible; the
    others are counted per state and reported from the recorder as CPU totals
    under their own heading, never mixed into a subscribed table and never
    used as controls;
  - eligible instances are split into **cells** that do not overlap
    (neighbour kind × shadow yes/no); a group is one cell or a union of
    cells;
  - a window samples at most 8 monitors;
  - a group is sampled only if it has at least 10 instances: at least 5
    sampled and at least 5 controls of the same group in each window, never
    more than half of the group in one window;
  - a second window of a group uses monitors not sampled in the first;
  - a smaller group gets no sampling window. Its CPU per thread role still
    comes from the recorder; only its split by cause is infeasible.
  For today's quiet population, before the subscription count is applied
  (`sizes` prints the real figures): aitasks, frozen neighbour: two windows
  of 8 (16 of 31 monitors); thinking_backend one window of 8; thinking_app one of
  7. **Infeasible today:** live-agent neighbour (6), shadow pane (4),
  aitasks_go (3). The table is printed again for the busy state, and the
  infeasible list is stated in the results before any window is spent.
- `assign --window K --seed N`: one assignment per capture. A seeded shuffle
  inside each cell picks the sampled monitors; their union is the capture's
  one sampled set. The controls of a group are its instances **outside the
  whole sampled set**. It then re-counts every group and refuses (names the
  group, exits non-zero) if one has fewer than 5 sampled or fewer than 5
  controls. Prints the `--pids` list and the per-group counts.

### 3. `live_stacks.py report`

**Exposure.** A (monitor, ON block) pair is **valid** when the monitor lived
through the block, was subscribed over it (step 2), and kept its grouping. A
monitor's rate is its CPU in its valid blocks ÷ the duration of **those**
blocks, in percent of a core. A monitor with fewer than 3 valid blocks is
dropped. A table's figure is the mean of its monitors' rates; a
recomputation that leaves a monitor out is the mean over the rest. The CPU of
invalid blocks and dropped monitors is printed under "not subscribed or not
verified", apart from every subscribed figure.

After this filtering the report **counts again**: a group with fewer than 5
sampled or fewer than 5 control monitors left is not ordered and not
compared on that block set (CPU totals and exploratory tables only). Main thread and workers are separate
tables.

**Level 1 — classes, estimated CPU.**

- Each stack read has one class. Its **trigger** is the outermost frame under
  `.aitask-scripts/`; a table maps each trigger function to a class (first
  match wins; an unlisted function is `unmapped: <function>`). A read with no
  framework frame has the class *layout, painting, event loop*. Draft
  classes, fixed against real stacks in step 4: refresh tick; stream update
  from the status server; each other framework timer by name; layout,
  painting, event loop; worker threads by their entry function.
- **Measured:** the body, gap and wait of every burst, and their sums. The
  totals line — in bursts with reads, in bursts without a read, gap — adds up
  to the thread's measured CPU.
- **Estimated:** the CPU of class c in burst i is the burst's body × the
  share of its reads that have class c. Two assumptions carry this, and both
  are printed with every table:
  1. *the read instants do not depend on what the target is doing* — they are
     placed at random by the sampler, which never stops the target;
  2. *a read reports the class that was active at that instant* — measured as
     the misread rate on the fixture, and checked against counters on the
     benchmark (step 4).
- Sensitivity bounds for class c, summed over bursts. In burst i with body
  b, wait w, a share f of reads in class c and a share u unread:
  - lower = max(0, f × (b + w) − w): all of the burst's waiting may have
    fallen on c;
  - upper = min(b, (f + u) × (b + w));
  - bursts with no successful read, bursts with a read interval above three
    slots, and all gap CPU are added to **every** class's upper bound and to
    no lower bound.
- **Estimated CPU ordering.** Class A is placed above class B only when all
  of these hold; otherwise the two are listed as "not ordered":
  1. A's lower bound exceeds B's upper bound on the pooled windows;
  2. the same in every recomputation that leaves out one monitor, and in
     every one that leaves out one ON block;
  3. A rests on at least 200 reads, from at least 5 monitors and 3 blocks;
  4. the table's block set passed the **realized-sampling check** below
     and the sampler-effect check of step 5.
  The table is headed "estimated CPU ordering", never "measured".
- **Conditional sensitivity, printed for every ordered pair:** the share of
  A's estimated CPU that would have to be B's work, missed or misread by
  every read, for the order to flip. It says how much error the order
  tolerates **if** the two assumptions fail; it is not a bound on how much
  CPU a live capture can miss, and it decides nothing.
- **Realized-sampling check**, per target, computed on **exactly the blocks
  of the table it gates**, on the reads as they actually happened (the
  sampler serves up to 8 targets, so a read can come late or be left out):
  - reads per millisecond of burst wall time are at least 70% of the
    profile's nominal rate;
  - 95% of in-burst read intervals are at most twice the slot;
  - the read rate inside bursts that overlap another target's burst is at
    least 80% of the rate in bursts that do not (reads are not crowded out
    when several targets are busy at once);
  - the lateness of a read (actual − planned instant) has no trend over the
    position inside the burst: the median lateness of the first and last
    third of reads differ by less than half a slot.
  All four figures are printed. A target that fails is left out of the class
  tables; a block set in which fewer than 5 targets of a group pass gives that
  group measured CPU and exploratory tables only.
- The fixtures show the method works under their conditions. They do not
  give a live error figure, and the results say so beside the ordering.

**Level 2 — inside a burst class, sample mix.**

- The reads of one class are divided among
  **cause rows** by the nearest frame under `.aitask-scripts/` from the leaf
  outward, and by the leaf's library (`json`, `textual`, `rich`, `asyncio`,
  `subprocess / os`, `framework`, `other stdlib`). Draft rows, fixed in
  step 4: stream decode and apply; pane-cache reseed; session and project
  mapping; task and gate lookups; marks; completed set; list entries and card
  text; list diff and widget update; own-agent panel; session bar; tmux
  queries still made by the client; frozen-sitrep kick; shadow lookup, capture
  and concerns; maintenance dispatch; layout and painting.
- Headings read **"sample-mix share"** and **"implied CPU, if sampling is even
  across rows"** (share × the class's lower-bound CPU). Rows are finer than
  classes and are decided at the leaf end of the stack, where a read is most
  easily wrong, so they are held one level below the class estimate. An ordering is a
  **"reproducible sample-mix ordering"**. The words "CPU ordering" are used for
  level 1 only. A sampler can record one row too rarely and another too often
  by the same amount; a capture cannot bound that, so no allowance is
  invented and no row's CPU is called measured.
- Sensitivity bounds on a share, in samples: `n_r` stacks of row r, `U`
  unread or unmapped stacks, `N` = Σn + U, `W` = (q + 3 pp) × N with q the
  wait share of the bursts those reads came from (wait ÷ (body + wait)), `D` = N − W.
  If `D` is below 50 the class gets no shares. Otherwise
  lower = max(0, `n_r` − W) ÷ N and upper = min(1, (`n_r` + U) ÷ D).
- Row A is placed above row B under conditions 1 to 3 of level 1, with 50
  reads in place of 200.
- **Verdict per row**, which classifies the work and claims no CPU figure:
  *per-tick derived work the status server could publish once per tmux
  server*; *client-side rendering that cannot move*; *work that should not run
  at all*; *not decided*, with the reason. A verdict cites its stacks.

**Refusal rule, fixed now.** The unit is a table's block set (one group, one
host state, valid blocks; step 5). It gets measured CPU per thread role
only, with its burst table and mix labelled "exploratory", when any of these
holds on that block set:

- a `schedstat` boundary reading is missing for a thread that lived through
  the block;
- the main thread's wait share is above the validated range of pre-phase 1;
- it has fewer than 3 cycles;
- the capture's hash is not the validated one;
- a sampler effect of step 5 exceeded its limit or stayed unresolved after
  its one retry;
- fewer than 5 sampled or fewer than 5 control monitors
  remain after the exposure filter, or fewer than 5 sampled targets pass the
  realized-sampling check.

**Groups.** A difference between two groups in a class's CPU or a row's share
is stated only when `assign` accepted both, both passed their sampler-effect
check, and the per-monitor bounds do not overlap, pooled and in every
leave-one-monitor-out recomputation. Otherwise "not separated". Differences in
total CPU per role come from the recorder, per monitor, with counts and
spread.

No figure of the form "total CPU ÷ event rate" is reported as a per-event
cost.

### 4. Validation, before the first sudo run

All unprivileged, all with the exact `live_capture.py` bytes that get
installed.

1. `live_stacks.py --selftest`:
   - **asyncio fixture** (a child process, sampled with `--fixture`): a tick
     coroutine every 0.5 s (6 ms of work, an `await`, 3 ms of work); a stream
     callback of 1.5 ms at random times; in one run in four it is scheduled
     to run straight after a tick; a worker thread with 3 ms every 0.4 s. The
     true CPU per class comes from `time.thread_time()` read at the edges of
     each piece of work, never inside a burn loop. It also logs the start and
     end of every piece on the monotonic clock, which is the schedule the
     misread rate is checked against. 60 s per contention level;
     pass criteria in pre-phase 1.
   - **hidden-work variant** (the case that must not fool the report): bursts
     of 10 ms in which tick work takes 1 ms in ten pieces of 0.1 ms and
     stream work fills the 9 ms between them. The report must estimate the
     stream class at 90% ± 5 pp of those bursts and must not place tick above
     stream.
   - **in-step variant:** the same burst with the pieces locked to a 1 ms
     grid. With the jitter switched off (test-only flag) at least 90% of the
     bursts show a single class — the failure the jitter exists to prevent,
     kept as a negative control; with jitter on the estimate is 90% ± 5 pp.
   - **short-callback variant:** adds a 0.3 ms callback at the tick's `await`;
     its true CPU must lie inside its bounds.
   - **negative controls:** leaving the gap CPU out of the upper bounds must
     put the 0.3 ms callback's true CPU outside its bounds; leaving the
     waiting term out of the lower bound at the highest contention level must
     put at least one class's true CPU outside its bounds.
   - **realized-sampling cases:** a capture in which one target's reads thin
     out to 50% while another target is busy, one with rising lateness inside
     bursts, and one with 60% of the nominal read rate: each fails the check
     and leaves that target out; with 4 of 8 targets left the group is not
     ordered.
   - **exposure case:** two monitors with the same steady rate, one valid in
     5 blocks and one in 3: both print the same rate, and the group mean
     equals it; a monitor valid in 2 blocks is dropped; a control group
     reduced to 4 by the filter gives no ordering and no effect verdict.
   - **host-state cases:** 5 cycles with 4 busy → busy window; 10 cycles
     with 4 busy → mixed, with 8 busy → busy window; both OFF flanks quiet
     and the ON block busy → *quiet*, with a threshold-crossing flag; one
     flank busy and one quiet → *between*, whatever the ON block shows; busy
     cycles at 1.1% and load 3 print "crossed the busy threshold" and
     "historical state not reproduced".
   - **OFF-rate case:** flanks of 60 s at 1.0% and 30 valid seconds at 0.4%
     give an OFF rate of 0.8%; a cycle with an invalid flank is left out.
   - **threshold-crossing case:** 38 monitors at 1.02% in both OFF blocks, 8
     sampled ones at 0.82% in the ON block, 30 controls steady: the cycle is
     busy, the differential effect is −19.6% and the set is refused, and the
     crossing is listed as a possible sampler effect.
   - **matched-noise case:** a busy block set of 3 cycles with eight quiet
     and two busy replays is *unresolved*; a replay with only 2 busy cycles
     does not count; with six counting replays the resolution comes from
     those six, each aggregated over its first 3 busy cycles, and the report
     prints 66 minutes of matched data.
   - **same-blocks case:** control rates of 1.1% in three busy cycles and
     0.5% in two quiet ones, sampling adding 0.15 pp in each busy cycle and
     taking 0.15 pp off in each quiet one. The pooled differential effect
     (+3.5%) would pass; the report must compute the busy set alone (+13.6%),
     refuse it, and mark the quiet set (2 cycles) exploratory.
   - **ordering cases**, each must print "not ordered": the ambiguous CPU
     given to the runner-up reverses the order; one monitor supplies all of
     A's lead; one ON block supplies it.
   - **mix cases:** offsetting error (true rows A 5,400 / B 4,600 stacks,
     recorded A 3,900 / B 6,100 in every monitor and block): the output must
     contain "sample-mix" headings only and never "CPU ordering" at level 2;
     `D` just under 50, zero and negative each give no shares, `D` = 100
     gives shares.
   - **per-monitor case:** a group of 15 and a group of 5 with identical
     per-monitor data print "not separated".
   - **assignment cases:** a group of 15 gives one window of 7 with 8
     controls; a group of 31 gives two disjoint windows of 8; groups of 6, 4
     and 3 are infeasible; with two overlapping groups no sampled pid is among
     any group's controls, and a group left with 4 controls makes `assign`
     refuse.
   - **mixed-window case:** two groups, one passed and one unresolved: the
     ordering uses the first only.
   - **subscription cases** (synthetic `ss` listings and captures): a monitor
     whose socket has no peer at the server is *not connected*; one with
     `--interval` is *in-process* although connected; a socket inode that
     changed between two block boundaries drops that block; a failed `ss`
     gives *unverified*; none of these appears in a subscribed table or among
     controls, and their CPU is printed under its own heading.
   - **refusal cases:** a foreign hash, a missing boundary reading, a wait
     share above the validated range.
   - **admission cases**, on real disposable processes: `--bench` admits a
     process started as `python mm_probe.py` on a scratch `ait_t2437_*`
     socket and refuses a plain `minimonitor_app.py` command line; `admit`
     called with `euid=0` and no `--bench` refuses that same wrapper process
     and a process on a benchmark socket; `--bench` with `euid=0` refuses;
     live mode as a non-root user refuses; a pid of another kind of process is
     refused in both modes; a ninth pid is refused; a command line with
     `--interval` is refused without `--allow-unsubscribed`.
2. **Real stacks, isolated benchmark** (existing harness, scratch tmux
   servers, base under `~/.cache/aitasks/t2484/bench`): one arm
   `--launch probe1 --ptracer`, 12 agents, 4 clients, quiet, sampled with
   `live_capture.py --bench --on 120 --cycles 1`. From it:
   - review the top stacks, fix the class and row tables, add real stacks to
     the fixtures, require `unmapped` under 5% of stacks;
   - **comparison with the counters, synchronous sites only.** For each
     synchronous counted site (`APP_SITES` entries marked not async, and the
     synchronous cache and stream sites), both sides are inclusive of callees
     in the same processes and seconds: the counter's CPU, against the share
     of main-thread stacks that contain the site's frame or its wrapper's ×
     the main thread's measured CPU. Printed per site with the difference, as
     supporting evidence on per-row sampling error; expected within ±10 pp of
     main-thread CPU, a miss is investigated before any live run. It is not a
     live bound.
   - Sites wrapped across an `await` (`_refresh_data` and the other async
     entries) are listed as **not comparable**: their counter includes CPU of
     other tasks that ran while the coroutine was suspended. Their rows are
     descriptive.
   - a second arm `--launch probe0 --ptracer` gives the same tables without
     counter overhead, for the fixture stacks only.
3. The tables and `live_capture.py` are then frozen. A later change is listed
   in the results under deviations, with every window re-reported.

### 5. Live windows

Read-only throughout: nothing restarts or signals a monitor or a status
server.

**Sampler effects and their limits, fixed now.** Each sampled group is
checked against unsampled controls of the same framework copy and group, both
read by the recorder in the same seconds, in ON and OFF blocks. A check on
one group never clears another.

- **Differential effect** = (sampled ON − sampled OFF) − (control ON − control
  OFF), in percent of the control's OFF mean: what sampling does to a sampled
  process.
- **Shared effect** = (control ON − control OFF), in percent of the control's
  OFF mean: what the sampler does to every process, which the differential
  effect cancels.
- Both per thread role, for own CPU and for run-queue wait, from recorder
  intervals lying wholly inside a block. Only cycles in which the ON block
  and its OFF block are both valid enter, and sampled and control monitors
  are compared over the **same** cycles; each monitor contributes its rate
  over its own valid time. The check needs at least 3 such cycles and at
  least 5 sampled and 5 control monitors after the filter; otherwise its
  outcome is *unresolved*.
- **OFF rate of a cycle** = a monitor's CPU over the two OFF blocks beside
  the ON block ÷ the valid duration of those two blocks (an
  exposure-weighted mean of both flanks). "OFF" in the two effects above
  means this rate; a cycle with an invalid flank is not used.
- An effect for a block set of k cycles is the mean of its k per-cycle
  effects.
- **Resolution** = twice the standard deviation of the same two quantities
  over **reference replays**. A reference replay is a recorder-only stretch
  (no sampler running) with the capture's complete block schedule laid over
  it — 11 minutes for the default, 21 minutes for the 10-cycle retry — for
  the same two monitor sets. Its would-be cycles are classified by the host
  state rule below; the replay counts when it holds at least k cycles of the
  block set's state, and its effect is the mean over the first k of them,
  the same aggregation as the table's. Replays do not overlap one another
  or a capture, and lie within 6 hours of it, before or after.
- At least six counting replays are required: **at least 66 minutes** of
  state-matched recorder-only data for the default schedule, **126 minutes**
  for the retry. The report prints how many minutes it has. Until there are
  six, the resolution is *unresolved* and so is the block set; `report` can
  be run again when the data exists. Quiet replays never stand in for busy
  ones.
- **Same blocks as the table.** Every ordered or compared table has a block
  set: one group, one host state (below), valid blocks only. The two effects,
  their resolution and the realized-sampling check are computed on that
  block set and gate that table alone; a figure pooled over a whole window
  gates nothing. A block set needs at least 3 cycles (an ON block with the OFF blocks on
  both sides of it, classified as below); a smaller one is exploratory.
- Outcome per group and block set:
  - **passed**: resolution 5% or better and both effects on own CPU within
    ±10% for both roles. Only a passed group is ordered.
  - **exceeded**: that block set is refused; one retry with
    the `slow` profile, which is used for attribution only if it passed
    pre-phase 1 and the window's wait share is inside its validated range.
    Otherwise the retry yields CPU totals only. Its read-interval
    distribution is printed with the window.
  - **unresolved** (resolution worse than 5%): exploratory; one retry with
    10 cycles.
  - A group that has not passed after its one retry stays at "CPU totals and
    exploratory tables" for that host state, and gets no further window.
- A group's second window runs only after its first passed.

Sequence:

1. Start the recorder (detached, 12 h cap); it needs an hour of recorder-only
   data before the first capture (66 minutes for six quiet replays). In a busy
   state the six busy replays (66 minutes, 126 for the retry) may come before
   or after the capture; until they exist the busy block set is unresolved,
   and if the busy state ends first it stays unresolved and is reported so. Steps 1–4 are built meanwhile. Run `sizes`
   and record the infeasible comparisons.
2. Pre-phase 2: review, install, hash check.
3. **Quiet state.** Per window: `groups`, `assign`, then the user runs
   ```bash
   sudo /usr/bin/python3 -I -S /usr/local/lib/aitasks-t2484/live_capture.py \
     --on 60 --off 60 --cycles 5 --label w1 --pids <printed list> \
     > /home/ddt/.cache/aitasks/t2484/w1.capture.json
   ```
   then `groups` again and `report`. A monitor whose grouping changed inside
   the window loses the affected blocks (step 3, exposure). Passed blocks of
   one host state and one code version are pooled; pooled and single-window tables are both
   printed.
4. **Busy state, later.** `busy.flag` or the user's word only **triggers** a
   capture; the label comes from the recorder data of the capture itself.
   - A cycle's host state is decided **without its ON block**, so that
     sampling cannot move a cycle in or out of a state. It uses the mean own
     CPU of the project's subscribed monitors over the OFF block before the
     ON block and over the OFF block after it: *busy* when both are ≥ 1.0%
     of a core, *quiet* when both are ≤ 0.6%, *between* otherwise. The
     live-agent count of the ON block (from the grouping snapshots, which the
     sampler cannot change) is recorded beside it, with the load average.
   - **ON threshold crossing.** When the ON-block rate of the sampled
     monitors, or of the controls, lies on the other side of a threshold
     from the cycle's state, the cycle keeps its state, stays in the effect
     check, and is listed in the results as "ON rate crossed the threshold:
     possible sampler effect (sampled only) or workload change (controls
     too)".
   - Tables are built per host state: busy cycles are pooled only with busy
     cycles, quiet with quiet. *Between* cycles enter no ordered table.
   - A capture is called a **busy window** when at least 80% of its eligible
     cycles are busy (4 of 5, 8 of 10), a **quiet window** when at least 80%
     are quiet, and **mixed** otherwise. The name is descriptive; what is
     ordered is decided per block set (above), whatever the window is called.
   - **Two separate statements in the results.** "Crossed the busy
     threshold": busy cycles were measured, with their mean rate. "Comparable
     to the 2026-12-07/09 state": only when the busy cycles' mean rate is at
     least 1.3% of a core, the 1-minute load lies in 14–36 and at least 70
     minimonitors were running. Otherwise the results say the historical
     state was **not reproduced** and print the three figures beside the
     historical ones.
   - Captures are labelled `w1`, `w2` … when taken. `sizes` is run again
     before each. The plan file records which captures exist and which block
     sets passed, so a resumed session continues here. If the recorder's cap
     passes without a busy cycle, restart it once and ask the user whether to
     keep waiting or to close on the quiet data.
5. **Other framework copies** (thinking_backend, thinking_app): one window
   each (8 and 7 today), same limits, reported as a comparison only.
6. Record per window: date and time, length, sampled and control counts, code
   version, per-block host state with its rate, load and live-agent count,
   valid blocks per monitor, wait share, sampler CPU, the realized-sampling
   figures, the effect and resolution figures.

### 6. `results_t2484.md`

Sections: summary; host states measured (window, instance counts, load);
method and its two assumptions; validation results (fixture per contention
level, validated range, the synchronous-site comparison, the not-comparable
sites); per window: sampler effects, resolution, refusals; measured CPU per
role and group; subscription state per window and the CPU of monitors that were not
subscribed or not verified; burst CPU (measured); classes with bounds, the
estimated CPU ordering with its conditional sensitivity and the
realized-sampling figures, "not ordered" sets; host state per block;
sample mix inside each class with verdicts; ambiguous and gap CPU; groups and
infeasible comparisons; what was not separated; hand-offs table (task →
finding → level → section); scope and limits; deviations from this plan.
Every figure carries its window, instance count and load. Add the README rows.

### 7. Hand-offs (after the Step 8 commit)

- One `/aitask-note <task> --from 2484` per owning task with a finding, citing
  `results_t2484.md`, its section and the commit SHA: t2421 (shared filter
  refresh), t2445 (tick beside frozen agents), t2224 (render on push), t2352
  (frozen-sitrep badge in the status server), t2485 (shadow capture off the
  tick), and t2223 if the server tick shows up. t2450 is archived; a finding
  about the idle badge goes in the results file only. Each note names the
  finding's level: measured CPU (totals and bursts), estimated class CPU
  with its bounds and assumptions, reproducible sample-mix ordering, or
  exploratory.
- A cause no task owns: offer the user a new task per cause (Batch Task
  Creation Procedure), with the evidence section named in its description.
  None is created without the user's confirmation.

### 8. Step 9 (Post-Implementation)

Current-branch mode: no merge. Stop the recorder by its pid file if it is
still running, remove `~/.cache/aitasks/t2484/bench`, ask the user to run
`sudo rm -r /usr/local/lib/aitasks-t2484`, then gates, archival and push per
`task-workflow` Step 9.

## Verification

- `python live_stacks.py --selftest` passes every case of step 4.1; both
  negative controls fail their criterion as designed.
- `bash cpurate.sh --selftest`, `bash run_arm.sh --selfcheck`,
  `MM_PROBE_CHECK=1` (probe sites still resolve after the `mm_probe.py` edit),
  and `python summarize.py --selftest` still pass.
- The synchronous-site comparison is in the results file, with the
  not-comparable sites listed.
- Every live capture's recorded hash equals the reviewed and installed one.
- Each live window prints the accounting identity, the wait share, both
  sampler effects with their resolution, the four realized-sampling figures
  per target, the host state of every block, the valid blocks per monitor, the
  subscription state of every sampled and control monitor per block, and the
  unread, unlabelled and gap CPU.
- `git status` shows changes only under `aidocs/benchmarks/monitor_cpu/`.

## Risk

### Code-health risk: low
- `live_capture.py` runs as root · severity: low (residual — addressed by inline pre-phase root_capture_review: system interpreter with `-I -S`, a root-owned copy bound by hash, output through the user's shell) · → mitigation: inline pre-phase root_capture_review
- The recorder is a detached process that outlives the session · severity: low · → mitigation: none (it stops by itself at its cap and is stopped at Step 9)

### Goal-achievement risk: medium
- The busy state may not return soon, may not last a whole window, or may differ from the 2026-12-07/09 state (load 14–36), so the 1.5% figure may be explained only in part or reported as not reproduced · severity: medium · → mitigation: confirm_top_live_cause_on_isolated_bench
- Under load the reads may come late and waiting grows, widening every bound · severity: low (residual — inline pre-phase validate_sampler_under_contention checks the bounds at four contention levels and sets the range beyond which a window gets totals only) · → mitigation: inline pre-phase validate_sampler_under_contention
- The CPU of a burst is measured, but its division among classes is an estimate from randomly timed reads resting on two stated assumptions, and the split inside a class is a sample mix · severity: medium · → mitigation: confirm_top_live_cause_on_isolated_bench
- A busy window may fail a sampler-effect check and stay at CPU totals · severity: medium · → mitigation: confirm_top_live_cause_on_isolated_bench
- Monitors that are not subscribed, or whose subscription cannot be verified over a block, are left out of the attribution and reduce the sample · severity: low · → mitigation: none (their CPU is reported apart)
- At most 8 monitors per window, so small classes may stay "not ordered"; a split for live-agent neighbours (6) and shadow panes (4) is infeasible in today's quiet population · severity: low · → mitigation: none (reported as such; group CPU totals still come from the recorder)

### Planned mitigations
- timing: pre-phase | name: validate_sampler_under_contention | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: late reads and waiting under load widen or break the class bounds | desc: Self-test on an asyncio fixture at four contention levels and two cadence profiles requiring the accounting identity, a misread rate under 2% and every class's true CPU inside its bounds; sets the wait-share range beyond which a window gets CPU totals only
- timing: pre-phase | name: root_capture_review | type: chore | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: capture runs as root | desc: Complete stdlib-only capture file reviewed by the user, installed root-owned, bound by sha256, run with the system interpreter under -I -S
- timing: after | name: confirm_top_live_cause_on_isolated_bench | type: performance | priority: medium | effort: medium | inline_risk: medium | added_complexity: medium | addresses: class CPU is an estimate and the split inside a class is a sample mix, and the busy window may explain the 1.5% only in part | desc: Controlled comparison on the isolated monitor CPU benchmark for the leading class or row of the busy state in results_t2484.md, turning its estimated share into a measured marginal cost | created: t2515

## Progress

State on 2026-12-13 (session 1). A resumed session continues from here.

- [x] `live_series.py` written; recorder started 2026-12-13 09:29 (12 h cap, data
  in `~/.cache/aitasks/t2484/`).
- [x] `live_capture.py` written (step 1).
- [x] `live_stacks.py` written: `report`, `compare`, `--selftest` (step 3).
- [x] `mm_probe.py` `MM_PROBE_PTRACER=1`, `bench.py arm --ptracer`, README rows.
- [x] Real stacks from the isolated benchmark reviewed; class and row tables fixed
  against them; synchronous-site comparison run (step 4.2).
- [x] Review of 2026-12-13 (six concerns, all valid) addressed; see deviations
  10–15. `live_capture.py` changed, so the bytes `9636a2cd…dec765` handed over at
  10:38 are superseded and must not be installed.
- [x] Second and third review of 2026-12-13 (seven and two concerns, all valid)
  addressed; see deviations 16–20. `live_capture.py` changed twice more; the bytes
  `4ca3e5a8…` and `af536b79…` are superseded.
- [x] Full self-test with the final `live_capture.py` bytes (pre-phase 1): passed
  2026-12-13 13:16, no failed case, sha256 `ab9bb535…c5ef5884`, record in
  `~/.cache/aitasks/t2484/selftest.json`; validated wait share for `mid`: 37%.
- [x] Benchmark capture and comparison repeated with the final bytes (13:17,
  largest synchronous-site difference 5.2 pp; one of four targets failed the
  crowding check at 0.79 against 0.80; results file, Validation).
- [x] Recorder restarted 10:55, 12:13 and 13:00 (pid in `recorder.pid`). Only
  snapshots from 13:00 carry a tracked code revision: six reference replays need
  66 minutes of recorder-only data after that.
- [ ] OPEN, user decision: (a) the memory reads stay by pid number behind the
  handle checks and the pid-cursor guard, or a `/proc/<pid>/mem` unwinder is
  written; (b) 36 of 41 aitasks monitors have an ambiguous code revision (two
  closure files written 2026-12-13 09:04/09:11), so no aitasks window is feasible
  until they are restarted; thinking_backend (7) and thinking_app (6) are.
- [ ] Pre-phase 2: user review of `live_capture.py`, root-owned install, hash check.
  Targets are now `pid:start`; draw the assignment with `assign` just before the
  capture (the earlier `assign_w1.json` is stale).
- [ ] Quiet-state windows (step 5.3). Captures taken: none.
- [ ] Busy-state windows (step 5.4). Captures taken: none.
- [ ] Other framework copies (step 5.5).
- [ ] `results_t2484.md` (method and validation written; live sections pending),
  `live_t2484_<label>.json`.
- [ ] Hand-offs (step 7), follow-up benchmark task (risk mitigation, Step 8d).

## Deviations from the approved plan

Found while building steps 1–4. Each is also listed in `results_t2484.md`.

1. **How a read gets its class.** The unwinder returns only the innermost run
   of Python frames: the chain is cut wherever C code called back into Python
   (a class call reaching `__init__`, `map`, `sorted(key=)`, a generator
   resumed from C, an asyncio callback). So "the outermost frame under
   `.aitask-scripts/`" is often missing. For the main thread the capture now
   also reads the asyncio task that is running, with its coroutine chain, which
   is not cut. The class comes from the task's chain first, then from the cut
   stack. A read that neither decides (stack cut with no task running, or the
   task read failed) is counted as **class unknown**: added to every class's
   upper bound and to no lower bound, exactly like an unread stack.
2. **Torn reads.** On a real minimonitor about 30% of stack reads fail or
   come back empty, because the target keeps running (none did on the
   fixture). A failed read is repeated at once, three times at most; the count
   is stored per read and the report prints the share of repeated reads. A read
   that fails more often in one kind of code than another would bias the mix;
   the comparison with the benchmark's counters is the check on that.
3. **Read holes.** A failed task read can take 3 ms. Under the plan's rule one
   such interval made the whole burst ambiguous, which removed most large
   bursts. Now only the hole's share of the burst is unknown (added to every
   upper bound, taken from every lower bound); a burst that is half hole or
   more is still ambiguous as a whole.
4. **Third cadence profile `mid`** (idle slot 1 ms, read slot 0.5 ms), the
   default. On real minimonitors `fast` reaches only 0.59–0.67 of its nominal
   read rate and fails the realized-sampling check (0.70), because a read
   with its repeats takes about 0.1 ms; `mid` reaches 0.81–0.86. All three
   profiles go through pre-phase 1.
5. **`assign` takes `--project --group --label --seed`** in place of
   `--window K`: one capture samples one group of one framework copy.
6. **One status server per tmux server**, not one per project: all 75 live
   monitors share one server process.
7. **Self-test criteria.** The bounds are sensitivity bounds, not confidence
   intervals, so "true CPU inside the bounds" allows three standard errors of
   the read count on each side. The accounting identity allows 1% or 3 ms.
   The in-step variant uses the 0.5 ms read slot of `mid`; its negative
   control (jitter off) must put the true CPU outside the bounds. The
   gap-term negative control is checked on the tick class (the head of a
   burst is never read), the waiting-term one on a synthetic burst.
8. **Cause rows** fall back from the function table to a per-file table;
   unmapped functions under 1% of a class are printed as one line.
9. **Reference replays leave out** the stretches in which the self-test or a
   benchmark arm loaded the host (`selftest_intervals.jsonl`).
10. **Review of 2026-12-13, before any live capture.** `live_capture.py` changed:
    targets are `pid:start`; the target's `/proc/<pid>` directory is opened once
    before admission and every read goes through that handle; a start-time
    mismatch is refused before the capture; a target that exits is never read
    again; every memory read (by pid number, the only form the standard library
    has) is followed by a check through the handle and discarded on failure.
    Lateness is recorded per read. Self-test and benchmark were repeated on the
    new bytes. A pid-reuse test in a private user + pid namespace is part of the
    self-test; on the earlier bytes it records 495 bursts of the other process.
11. **Upper bounds.** The unassigned CPU of every burst (unread and unknown-class
    reads, read holes) goes to the upper bound of every class, also of classes
    no read of that burst shows.
12. **One cohort.** The effect check, its resolution and the tables use the
    monitors complete in every cycle of the block set (ON block and both OFF
    blocks valid, every recorder rate present, realized sampling passed). The
    plan's "each monitor contributes its rate over its own valid time" is
    dropped for the gated tables; `effects` returns nothing when any rate is
    missing.
13. **Reference replays** apply the subscription and group rules of a live
    table and need 5 complete monitors per side.
14. **Realized sampling** counts bursts without a read.
15. **Recorder.** Worker threads are followed by thread id; an interval in
    which a thread was lost is unresolved for workers and totals; the busy
    trigger uses monitors present in both samples.
16. **Second review, capture file.** Every unwinder call sits between two handle
    checks; each read carries its sweep's slot number; `pid_max` recorded.
17. **Second review, report.** A sampled block needs the capture's own socket
    readings; a replay needs every monitor of the table; no worker or total
    figure across a change of recorder line format; run-queue wait effects are
    reported per role (not gating), with absolute figures when the baseline is
    zero.
18. **Code revision (second and third review).** The recorder computes the
    static import closure of `minimonitor_app.py`, a content digest of it and
    the time of its last write, for every grouping snapshot. A monitor started
    before the last write is ambiguous; `assign` leaves it out; the report
    needs one proven revision in every snapshot around a block. This replaces
    the plan's "started before the last commit touching `monitor/`".
19. **Third review, capture file.** The unwinder's construction is guarded like
    a read. A pid-cursor guard withholds any memory read (and the construction)
    while the kernel's pid cycle is within 32,768 numbers of the target; live
    mode refuses to start within 262,144, or with `pid_max` under 4,194,304.
    The reads remain by pid number; this is stated in the file and the results.
20. **Self-test additions.** Deterministic capture-loop cases on a fake clock
    (handle checks, constructor guard, cursor guard, per-read lateness), the
    pid-reuse case with every unwinder call timed, code-revision cases on a
    scratch git repository. 23 reverted-fix variants each fail their test.
21. **Closed as partial (2026-12-13).** A fourth and fifth review round left the
    binding of the privileged memory reads open as a design question, and the
    user stopped the review loop. Done: method, self-test, isolated benchmark,
    results file. Not done: live windows, hand-off notes, the follow-up
    benchmark (step 5, step 7, mitigation `confirm_top_live_cause_on_isolated_bench`).
    `live_capture.py` refuses live mode; the recorder was stopped; nothing was
    ever installed under `/usr/local/lib/aitasks-t2484`. Open items are listed
    in `results_t2484.md`, "Open before any live capture": (1) the first memory
    read and every later one must be bound to the selected process; a seccomp
    route that binds only the later reads was probed and does not meet that;
    (2) `sizes` and `assign` need one feasibility rule per code revision.
    Sampled monitors and controls must share the assignment's code revision
    (done in the fourth round).

## Final Implementation Notes
- **Actual work done:** Built and validated the read-only attribution method under `aidocs/benchmarks/monitor_cpu/`: `live_capture.py` (burst CPU from `schedstat`, stack and asyncio-task reads inside bursts), `live_series.py` (unprivileged recorder, grouping, code revision, sizes, assignment), `live_stacks.py` (report, counter comparison, self-test), and `results_t2484.md`. Ran the self-test and the isolated benchmark (4 monitors beside 12 quiet agents: 0.207% of a core per monitor on the main thread; refresh tick estimated largest, not ordered above painting; largest synchronous-site difference against the counters 5.2 pp). The task is closed as partial: no live window was captured, the 1.5% state is not explained, no hand-off note was sent.
- **Deviations from plan:** See "Deviations from the approved plan" above (1–21). The live windows (step 5), the hand-offs (step 7) and the "after" mitigation `confirm_top_live_cause_on_isolated_bench` were not done. `live_capture.py` refuses live mode.
- **Issues encountered:** The standard library's remote unwinder reads memory by pid number, at construction and in every read; handle checks and a pid-cursor guard narrow but do not close that, and five review rounds on it did not converge. A seccomp route that makes the unwinder read through one `/proc/<pid>/mem` descriptor was probed; it binds only the reads after construction. The self-test's 1% accounting tolerance is close to the fixture clock's noise (one miss in 96 process-levels in one full run; misses in quick mode). The full self-test and benchmark were run on the capture bytes `ab9bb535…`; the committed file adds the live-mode refusal and was checked with the quick test groups only.
- **Key decisions:** Class CPU is reported as an estimate with bounds, never as measured (approved 2026-12-13). Sampled monitors and controls must share one proven code revision (content digest of the minimonitor's import closure). The user stopped the review loop on 2026-12-13 and chose to record the task as partial and to create a follow-up task scoped on one criterion: the first memory read and every later one bound to the selected process, design reviewed before sampler code.
- **Documentation review:** `aidocs/benchmarks/monitor_cpu/README.md` and `aidocs/benchmarks/monitor_cpu/results_t2484.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. Unresolved finding on each: no `depth` level set; left as it is, because pages under `aidocs/benchmarks` carry no frontmatter and the level field is read on the site pages.
- **Upstream defects identified:** None
