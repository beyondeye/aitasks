---
Task: t2437_investigate_shared_minimonitor_cpu.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2437 — Investigate per-subscriber CPU of minimonitors on a shared status server

## Context

Several minimonitors watching one tmux server already share discovery, capture and
classification through the Python status server (t2037). The t2037_3 baseline (12 fake
agents, 4 minimonitors) measured about 2.0% of a core shared against 3.9% in-process, and
about 1.0% of that shared total was the four clients themselves. So the remaining cost
grows with the number of clients. This task measures what each client still repeats,
decides what can be computed once or skipped, and ends in a ranked, measured list of
follow-ups. It changes no production code.

What the code reading established (to be confirmed by measurement, not assumed):

- Minimonitor redraws from one interval timer (`minimonitor_app.py:2211`, default 3 s). It
  has no push path; server deltas only update client state between ticks.
- In shared mode the client's own control connection is shut down, so every tmux query it
  still makes is a `tmux` fork: shared-filter read (`:4118`), own-window `list-panes`
  (`:2536`), auto-close `list-panes`, and a `list-panes -a` shadow lookup in the
  maintenance worker. That is about 4 forks per tick per instance.
- `_compute_completed_panes` (`:3099`) re-derives completion per pane although the server
  publishes `completed` (`status_server.py:1013`); `MonitorClient` exposes no accessor.
  The two sets can differ for a globally parked pane this client pins live.
- `_gate_cache.clear()` runs every tick (`:2301`), forcing a ledger re-read and parse per
  agent per tick per instance.
- Every delta makes the client rebuild a `PaneSnapshot` for every pane
  (`status_client.py:899`), and a delta is sent every tick even when nothing changed
  (`idle_seconds` churn). Minimonitor subscribes with full pane content.
- Every instance repeats the 600 s maintenance (marks purge, sessions purge, sitrep
  harvest and refresh).
- No Go status server exists in this tree and there is no backend selector; the report
  will say "Python backend only".
- No counters or stats exist in server, client or protocol. The t2034_1 harness scripts
  survive only as text in `aiplans/archived/p2034/p2034_1_measure_monitor_scan_cost.md`
  (lines 458–1242); t2037_3's edits to them were not recorded.
- None of t2223, t2224, t2352, t2421, t2436 has landed or has a plan. t2352 and t2436 are
  `Implementing`.

An advisory note from t2443 (2026-12-07, a claim checked against that task's evidence
table, not an instruction) reports a live-host measurement: with 86 monitors on 5 project
roots, the per-instance 600 s maintenance pass cost about 5 cores in total against 1.4
cores for all 81 minimonitors' own ticks (1.7% each). Follow-ups already exist: t2443
(maintenance once per host), t2444 (trail drift and helper cost in the refresh), t2445
(tick beside frozen agents; defers to this task's ranking), t2446 (idle Codex panes).
Consequences for this plan:

- Maintenance is not a candidate of this task. It is measured separately and pointed at
  t2443, never proposed again.
- Every client's CPU is reported as three separate figures: its own process, its
  per-tick forked children, and its maintenance children.
- The live per-minimonitor figure (1.7%) is about seven times the synthetic t2037_3
  figure (0.25%), so the synthetic workload must be calibrated against a live reading.
- t2443 asks who should own shared derived work; the report gives a recommendation.

## Deliverables

1. `aidocs/benchmarks/monitor_cpu/` — a committed, re-runnable harness (next to the
   existing `aidocs/benchmarks/bench_monitor_refresh.py`).
2. `aidocs/benchmarks/monitor_cpu/results_t2437.md` — workload definition, raw per-run
   tables, CPU breakdown, what scales per subscriber, ranked follow-ups.
3. Follow-up tasks, created only after the user confirms the ranked list, plus notes to
   the existing tasks a finding belongs to.

No file under `.aitask-scripts/` is edited. Instrumentation is applied from outside by
launcher wrappers.

### Pre-phase (risk mitigations)

1. [isolation_preflight] Before any measurement run, the harness must prove it cannot
   touch the live tmux server or the real project, and refuse to run otherwise:
   - every tmux call goes through one `T()` helper that requires the socket name to match
     `ait_t2437_*` and to differ from `ait`, run with `env -u TMUX -u TMUX_PANE`;
   - `AITASKS_TMUX_SOCKET`, a scratch `XDG_RUNTIME_DIR`, a scratch `HOME` and a scratch
     `TMPDIR` are exported before the isolated tmux server starts and repeated on every
     pane command line;
   - sessions run inside a generated scratch project, never this repository (the
     per-instance maintenance purges marks and frozen sessions for panes it cannot see);
   - after launch and before sampling, check `/proc/<pid>/environ` of every minimonitor
     and of the status server for the scratch socket and scratch dirs, check each
     process's cwd is the scratch project, and check the discovered session and agent
     count match the arm. A failed check discards the arm.
   - teardown kills only pids the harness started and `kill-server` on the guarded name.
2. [noise_and_overhead_controls] Controls are taken at the arm where decisions are
   made — K=8, N=12, shared — and separately for the quiet and the changing workload,
   because noise depends on the workload (1-minute load was about 19 on 24 cores when
   this plan was written):
   - a matched A/A control: the unablated K=8 arm three times per workload. Its
     run-to-run spread is that workload's noise floor. Any other arm whose result
     feeds a decision (K=4, the agent-scaling arms) gets its own two repeats and is
     judged against its own spread, never against the K=8 one.
   - a three-way probe-overhead control per workload, interleaved: plain launch (no
     wrapper), wrapper with counters disabled, wrapper with counters enabled. This
     measures the cost of the wrapper and the cost of the enabled counters separately.
     If enabled counters shift any process's CPU by more than the A/A spread, CPU
     figures are taken only from counters-disabled runs and counts only from
     counters-enabled runs, and the report says so.
   - ablation runs are bracketed: baseline, ablation, baseline, in that order, with the
     same wrapper state in all three. A saving is the ablation against the mean of its
     two neighbouring baselines; if those two baselines differ by more than the A/A
     spread, the triple is repeated once and otherwise marked inconclusive.
   All control results are recorded in the report and set the thresholds in step 5.

## Steps

### 1. Build the harness (`aidocs/benchmarks/monitor_cpu/`)

- `README.md` — how to run, what each script does, safety rules.
- Recover from the p2034_1 appendix and adapt: `cpurate.sh` (`/proc/<pid>/stat`
  utime+stime over a fixed window; classify `status_server.py` before `*tmux*`).
  Child CPU is accounted in two layers, because a `tmux` fork lives a few
  milliseconds and a 0.1 s poll misses most of them:
  - **total**, with explicit boundary accounting. The kernel adds a child's whole
    lifetime CPU (and its waited descendants') to the parent's `cutime+cstime` at the
    moment the child is reaped, so the raw change over a window includes CPU a child
    burned before the window and misses CPU of children still alive at its end. There
    is no draining after the window. At window start (t0) and end (t1) the collector
    reads the client's stat and, in the same pass, every live child's
    `utime+stime+cutime+cstime`. Then, for non-persistent children:

        window child CPU = Δparent(cutime+cstime)
                         − Σ CPU-at-t0 of children alive at t0 and reaped by t1
                         + Σ (CPU-at-t1 − CPU-at-t0, or − 0 if born in the window)
                             of children alive at t1

    The formula is only right if the parent reading and the child readings describe
    one instant: if a child is reaped between them, its CPU is either in neither
    term or in both. Each boundary read is therefore a checked sequence — parent
    stat, child list with identities (pid plus start time) and stats, parent stat
    again, child identities again — and is accepted only if the parent's
    `cutime+cstime` is identical in both parent reads and the two identity sets are
    equal (no reap, birth or exit during the read; an exited but unreaped child is
    still listed with its final CPU and not yet in `cutime`, which is consistent).
    A raced read is retried immediately, up to 50 times; the accepted read's own
    timestamp is the boundary. If none is accepted the window is discarded with the
    reason "boundary read raced". The number of retries per boundary is reported.

    Each correction term is reported. A window is marked **boundary-contaminated**
    and not used when a boundary-spanning non-persistent child has live descendants
    of its own at that boundary (their CPU is not yet visible in the child's stat),
    or when the two correction terms together exceed 10% of the window's child total.
  - **persistent processes** — the status server, the tmux server, and an in-process
    client's `tmux -C` control client — each have their own bucket, measured by their
    own stat change from t0 to t1. They are never reaped inside a window, so they
    never enter the parent's `cutime`, and they are excluded from the terms above;
    nothing is counted twice.
  - **attribution**: forks counted exactly by the in-process probe (per verb and per
    helper script, with start and reap times), plus the 0.1 s poll for long-running
    helpers (the method in t2443's evidence appendix). Per-class CPU is the polled
    figure for long helpers and count × measured mean cost for short forks, where the
    mean cost comes from a dedicated run of that verb.
  - **reconciliation**: total minus attributed is reported per client as
    "unclassified child CPU", never folded into a class. An arm where it exceeds 20%
    of the child total is flagged, and no per-fork conclusion is drawn from it.
  - **collector self-check** (`cpurate.sh --selftest`): a fixture parent launches a
    known number of short commands (some ending well inside one poll interval) and
    one long one, each burning a known amount of CPU. The check requires the total to
    match within 10%, shows the poll-only figure falling short for the short
    commands (the negative control), and requires the reconciled figure to match.
    Boundary cases in the same fixture: a child that starts before t0 and is reaped
    inside the window, a child that starts inside and is still alive at t1, a child
    alive across the whole window (persistent bucket), and a boundary-spanning child
    with a live grandchild (must be flagged contaminated). For each, the uncorrected
    Δ`cutime` is shown to be wrong (negative control) and the corrected figure must
    match the CPU the fixture burned inside the window. Raced reads: the consistency
    predicate is unit-checked on recorded readings where a child is reaped between
    the parent read and the child list, in both orders (must be rejected; accepting
    them is shown to lose or double the child's CPU), and a fixture parent that forks
    short commands continuously must produce at least one retry and still reconcile.
  Own process, per-tick forks and maintenance children are three separate figures. `fakeagent.sh`, `watch.sh` (liveness; an arm where an app
  died is discarded), `scale.sh` → `run_arm.sh`.
- `bench_project.py` — writes the scratch project with
  `website/screenshots/sample_project.py` (`write_project_shell`, `write_tasks`), adding
  a fixed task set so each agent window's id has a known state: Ready, Implementing with
  a `## Gate Runs` ledger, Done, archived, and one id with no task file. Window names are
  `agent-pick-<id>` for those ids. First check in implementation: confirm from a probe
  log that minimonitor resolves these windows to the scratch project; if the mapping
  needs more project shell than `write_project_shell` gives, extend the fixture, not the
  app.
- `mm_probe.py` — launches `minimonitor_app.main()` after wrapping named functions. It
  fails at start if any named site is missing, so a rename can never produce silent
  zeros. It appends one JSON line per 10 s to a per-pid file. Counters (calls and thread
  CPU time): tick count and duration; tmux forks by verb (`lib/tmux_exec.py` subprocess
  site); `_compute_completed_panes`; `TaskInfoCache._resolve` and `get_task_info`; gate
  cache re-derivations; deltas applied, bytes decoded and `_seed_cache` rebuilds; card
  texts built against widgets actually updated; maintenance worker runs and spawned
  helper scripts; pane-content-change timestamps at delta apply and at the next tick.
  Ablation switches, one per environment variable, each replacing one piece of work (see
  step 4). It also points `status_server.SERVER_SCRIPT` at `srv_probe.py` so the server
  the clients auto-start is the instrumented one.
- `srv_probe.py` — runs the real server `main()` with counters on `_tick_locked` (full
  scans), `_commit`, per-subscriber encode path, bytes written per connection, and the
  per-commit worst-case snapshot encode.
- `fakeagent.sh` modes: `quiet` (300 lines, then silent) and `changing` (one line every
  2 s, each carrying its emission epoch so latency can be read back).
- `run_matrix.sh` — runs arms in interleaved order, records `/proc/loadavg` before and
  after each arm, the tested commit, kernel, Python and tmux versions.
- `summarize.py` — per-arm tables from the cpurate and probe files; has a `--selftest`
  on a small recorded fixture.

Arm timing. Each instance's periodic maintenance (marks purge, sessions purge, sitrep
harvest, crash check, sitrep refresh) first becomes due 60 s after that instance
starts (`_MARKS_PURGE_STARTUP_GRACE`, `monitor_shared.py:635`) and then every 600 s. A
steady-state window must not contain it:

- readiness is one criterion, observed from outside the processes through `/proc`, so
  it works identically for plain, counters-disabled and counters-enabled launches and
  for shared and in-process mode. It does not use probe logs and does not require
  "no children": an in-process client keeps a persistent `tmux -C` control child for
  its whole life. The criterion:
  1. at least 60 s (the startup grace) plus two tick intervals have passed since the
     **last** instance started, so every instance has reached its first due check;
  2. the external child poller, which classifies every client child by command line
     into *maintenance* (the helper commands `_maintenance()` spawns: marks purge,
     sessions purge and frozen reconcile, sitrep harvest, crash check, sitrep
     refresh — the exact patterns are taken from the code and listed in the README),
     *persistent* (the control client), *per-tick* (short `tmux` verbs, shadow
     capture) and *other*, has seen no maintenance-class child alive under any client
     for 15 consecutive seconds.
  An arm that is not ready within 180 s of the last start is discarded.
- smoke runs validate the criterion before the matrix, one in shared and one in
  in-process mode, K=2, counters enabled: the probe's own log of maintenance step
  ends must all precede the externally determined ready time, and each expected
  maintenance step must have been seen (or the README records that the scratch
  project legitimately does not trigger it). The same two smoke runs are repeated
  with plain launches to show the criterion is reached without the probe. If the
  external criterion and the probe log disagree, the patterns are fixed before any
  measurement.
- **effective client mode is recorded for the whole timed window**, in every launch
  kind. A client that loses its subscription falls back to scanning locally and both
  processes stay alive, so liveness proves nothing. Two external signals, sampled by
  the 0.1 s poller for each client: (a) whether it has a `tmux -C` control-client
  child — a subscribed client shuts its local control client down
  (`status_client.py:630`) and a fallback client starts one (`:786-789`); (b) whether
  its pid appears as a peer of the status server's socket in `ss -xp` (sampled once a
  second), together with the status server's pid, which must not change. In
  counters-enabled runs the probe also logs `client.mode` at every tick and every mode
  change. A window is valid for a shared arm only if every client shows no control
  child and a socket peer at every sample, and for an in-process arm only if every
  client shows exactly one control child and no status server exists. Any other
  window is rejected and listed with the reason "mode switch"; it is never averaged
  in. The smoke runs check the signals against the probe's logged mode, and one smoke
  run stops the status server mid-window to show the signals flip and the window is
  rejected (the check must be seen to fire).
- then two 60 s windows. The harness checks that the last window ends at least 60 s
  before the earliest next-due time; with a 600 s interval that leaves ample room.
- a maintenance-class child seen by the external poller inside a steady-state window
  discards that window, in every launch kind.
- the burst is measured on its own: for one quiet and one changing K=8 arm, a
  "startup maintenance" window runs from launch until the completion condition above,
  recording child CPU by step and the tick durations and update latency during the
  burst. It is reported separately, as context for t2443, and never mixed into tick
  figures.

### 2. Inventory by owner and cadence

Turn the reading above into a table in the report: for server tick, subscription
handling, client delta apply, client tick, client maintenance worker, 600 s maintenance,
and the in-process fallback — the work, its cadence, tmux calls and file reads per
occurrence, and whether it is shareable data, per-view work (render, selection, filter,
capture pins), or a freshness check that must stay local (close and navigation actions,
auto-close). Each row is confirmed against the probe counts from step 3; a row whose
count disagrees with the reading is corrected, and the disagreement noted.

### 3. Measurement matrix

Fixed workload per series; all on the isolated server and scratch project.

| Series | Agents N | Clients K | Mode | Panes |
|---|---|---|---|---|
| client scaling | 12 | 0, 1, 4, 8 | shared, in-process (`AITASKS_MONITOR_SERVER=0`) | quiet, changing |
| agent scaling | 4, 12, 24 | 4 | shared | changing |
| shadow | 12 | 4 (one with a shadow pane) | shared | changing |
| frozen | 12, half of them frozen placeholders | 4, 8 (half beside a frozen agent) | shared | quiet |

Calibration against the live host: one read-only `/proc` sample (no tmux calls, nothing
written) of the live minimonitors' own-process CPU over 120 s, grouped by whether the
instance sits beside a frozen agent, with the load and instance count recorded. It is a
moment-relative reading. The report compares it with the synthetic per-client figure
and names what the synthetic workload does not reproduce (number of sessions and
roots, real task and ledger sizes, frozen placeholders, real agent output). The live
gap does not turn any synthetic saving into a lower bound: the extra live CPU can come
from unrelated work, and a candidate's path can be rarer live than in the fixture.
Every gain is therefore stated for the synthetic workload only. The gap is used to
qualify how far the ranking transfers ("measured on a workload that reproduces about
1/N of live per-client CPU"). A direction (larger or smaller live) is stated for a
candidate only when there is evidence specific to it, such as its driver scaling
with a quantity that is known to be larger live (pane count, ledger size) and a
scaling arm that shows the dependence; otherwise transferability is "unknown".

Each arm twice, interleaved. Recorded per arm: CPU of the tmux server, the status
server, each client and its children; full-scan count; the step-1 counters; bytes on the
wire per client; update latency (emission → delta applied → tick that shows it); load
average. Marginal cost per client comes from the K=0/1/4/8 comparison within one mode,
never from total CPU divided by a rate.

### 4. Ablations (upper bounds on each candidate saving)

On the K=8, N=12, shared arm, quiet and changing, one switch at a time against the same
run's unablated control:

- A1 completion from the server's published set instead of `_compute_completed_panes`;
- A2 no per-tick `_gate_cache.clear()`;
- A3 no per-tick tmux forks (shared-filter read, own-window query, auto-close check,
  shadow lookup each individually, then together);
- A4 skip `_seed_cache` rebuild when a delta changed no pane member other than idle time;
- A5 comes in two variants, reported in separate rows and never merged:
  - **A5a, redraw only.** Upkeep stays active every tick: the maintenance dispatch,
    the own-window and pane identity query, the auto-close check, the shared-filter
    read, the marks stat and the capture-pin publish all run as today. The skip is
    narrowed to results that only the display consumes. Snapshot capture and
    projection stay current every tick, because upkeep reads them: the maintenance
    worker chooses the pane to inspect through `_find_own_agent_snapshot`
    (`minimonitor_app.py:7100`), as do close and navigation actions. Before the
    switch is written, every candidate result (completed-pane set, own-agent live
    state, list entries and card texts, list update) has its readers listed by grep;
    a result with any reader outside the display path is kept current and not
    skipped, and the list is recorded in the results. Whatever remains is skipped
    when eligible (the wrapper returns the previous tick's value for those calls).
    Claims about redraw savings use A5a only. Because the dispatch count cannot show
    a stale lookup, A5a also runs on the shadow arm with a pane change during an
    eligible stretch: the followed agent's window is replaced by a different agent
    pane at a logged time, and the probe records which pane id each background
    lookup inspected. Every lookup after the change must name the new pane, at the
    same tick offset as in the baseline run; otherwise the A5a result is void.
  - **A5b, whole refresh.** The entire tick body is skipped when eligible. It is
    labelled a broad upper bound that also delays upkeep and identity checks; the
    row carries the counts of maintenance dispatches, identity queries and
    auto-close checks that ran against the baseline's counts, so the delay is
    visible. It is not used for any redraw-only claim or recommendation.
  The probe verifies in the A5a run that those upkeep counts equal the baseline's
  (within one tick); if they do not, the A5a result is void.
  Eligibility, for both variants: nothing the view displays has changed. A delta arrives
  every server tick even on quiet panes (heartbeat, growing `idle_seconds`), so "no
  delta" would almost never be true. First step, before the ablation: the probe
  classifies every applied delta as *idle-only* (no member changed other than idle
  time and `last_change`) or *display-relevant* (content, idle/awaiting flags, pane
  set, parked or frozen state, completed set), and records which local inputs changed
  per tick (marks stat, shared filter, own window, task and gate state). The switch
  then skips a tick when all deltas since the last rendered tick were idle-only, no
  local input changed, and no displayed idle label would change (the label's own
  granularity, read from the card formatter, decides that). Reported for quiet and
  changing workloads: ticks total, ticks eligible to skip, ticks actually skipped, and
  the share of deltas in each class. An arm where under 20% of ticks were skipped is
  reported as "switch barely active", not as "small saving". Correctness check in the
  same run: a quiet pane is made to print one line at a logged time, and the time
  until the tick that renders it is compared with the unablated baseline;
- A6 skip card text rebuild for panes whose snapshot and task state are unchanged;
- A7 600 s maintenance: measured only (the dedicated startup-maintenance window, child
  CPU by step), reported as context and pointed at t2443 — not ranked here;
- A8 server: no worst-case snapshot encode per commit;
- A9 tick interval 3 s → 6 s (bounds what t2224's render-on-push could save if the timer
  were lengthened).

An ablation is a measurement device, not a proposed implementation: each result is
labelled "upper bound", and the report says which behaviour the switch breaks (for
example A3 removes a freshness check). Publishing task identity, titles, status or gate summaries from the server is evaluated
in two stages, without changing the protocol:

1. **Gross client-side ceiling.** From A1, A2 and the `TaskInfoCache` and gate-cache
   counters: the client CPU that would disappear if those lookups were not done locally.
   This is a ceiling only; the planned runs observe the existing protocol or remove
   existing work, so they say nothing about what the new fields would cost.
2. **Added cost, only if the ceiling clears the step-5 threshold.** A small offline
   check (`metadata_cost.py`, no server, no tmux) using the real
   `status_protocol` encode, validate, diff and decode functions on frames recorded
   from the K=8 arms with `status_recording.py`, with the candidate fields added to
   each pane record from the scratch project's real task files and ledgers. It
   measures, per commit and per client: producer preparation (the task and gate
   lookups, done once instead of K times), encode and schema-validation time, added
   bytes for a full snapshot and for a delta, and client decode and apply time. It is
   run at the update rates seen in the recordings: fields unchanged (the common case,
   where a delta should carry nothing new), one task changing status, and a ledger
   growing every tick (worst case). Net saving = ceiling − added producer cost −
   K × added client cost. The check is labelled an offline estimate: it omits socket
   writes and event-loop effects, and the report says so.

   The protocol validator drops members it does not declare
   (`status_protocol.py:13`, `:305`), so unregistered fields would vanish before
   serialization and the check would time and size ordinary messages. The candidate
   fields are therefore registered in the pane-record schema **inside the offline
   process only** (an in-memory extension of the module's schema tables at start-up;
   no file under `.aitask-scripts/` is edited, and the script asserts
   `git status --porcelain -- .aitask-scripts/monitor` is unchanged before and after).
   A round-trip sanity check gates every measurement and aborts the script if it
   fails: for a frame pair in which one candidate field changes, the field must
   appear in the diffed delta, survive encode → decode → apply, and be readable with
   the new value from the applied state; and the encoded snapshot and that delta
   must each be larger than the matched baseline encoded without the fields. A
   control with the registration removed must show the field dropped, so the check
   is known to detect the failure it guards against.

If the ceiling does not clear the threshold, stage 2 is not run: the report gives the
gross ceiling, states that the added cost is unmeasured, and leaves the proposal
unranked rather than recommending or rejecting it. Consuming the already published
`completed` set (A1) needs no new field and is ranked on its own.

### 5. Analysis and ranking (criteria fixed now, before any data)

- A candidate is **recommended** when its bracketed ablation saving at K=8 exceeds
  twice the A/A spread of the same workload and is at least 10% of that workload's
  aggregate shared-mode CPU. The quiet and changing workloads are judged separately
  and both verdicts are shown.
- Growth with client count is a per-candidate measurement, not an inference from the
  baseline client-scaling series (that series shows the combined cost of all work).
  A candidate below the 10% bar may still be recommended on growth only if it is
  rerun at K=4 with its own bracketing baselines and the K=4 A/A spread, the saving
  at both K=4 and K=8 exceeds the respective spread, and the increase itself is
  resolved: (saving at K=8 − saving at K=4) must exceed the sum of the K=4 and K=8
  spreads. If both savings are detectable but the increase is not, growth is
  recorded as "inconclusive" and the growth clause does not apply. A candidate not
  rerun has its growth recorded as "unmeasured" and the clause does not apply to it
  either. Growth with agent count N is likewise stated
  only for candidates rerun on a second N.
- A switch that was barely active (A5 rule above) or whose bracketing baselines
  disagreed is **insufficient evidence**, whatever number it produced.
- Otherwise it is recorded as **not worth it** (saving measured, below threshold) or
  **insufficient evidence** (saving inside the noise). Nothing is reported as "no cost".
- Ranking: measured aggregate saving, then growth with K and N where measured, then effect on update
  latency, then implementation cost and behaviour risk.
- For each recommended item the report checks, by reading and where cheap by a probe arm:
  project scoping, a globally parked pane pinned live by one subscriber, frozen panes,
  window rename and task archive transitions, reconnect, and fallback mode; and states
  that action-time freshness checks stay.
- All conclusions are scoped to what was measured: one Linux host, Python backend, fake
  agents with generic classification, this commit.

### 6. Write-up

`results_t2437.md` with: tested commit and tool versions; exact commands; the inventory;
raw per-run tables including discarded arms and why; the CPU breakdown per process; what
scales per subscriber; the ranked list with expected gain and a verification recipe
(which arm and counter shows the saving, which existing test or new test shows the
behaviour is intact). The archived plan's Final Implementation Notes point at this file
and its commit.

### 7. Follow-ups and coordination

- Present the ranked list to the user and create only the confirmed follow-up tasks
  (`aitask_create.sh --batch`), each naming the work to share or skip, the measured
  gain, and its verification recipe.
- Findings that belong to an existing task go there as notes, not as new tasks:
  full-scan counts and the server counter site → t2223; timer-versus-push numbers (A5,
  A9, latency) → t2224; frozen sitrep badge cost if visible → t2352; filter-refresh
  observations → t2421; anything about the `TaskInfoCache` memo → t2436; maintenance
  figures from the isolated run and the owner recommendation → t2443; the frozen-arm
  result → t2445; helper-call counts inside the refresh → t2444. Notes are sent after
  the results commit and cite it. No follow-up is proposed for work t2443–t2446 already
  cover.
- Owner recommendation for shared derived work (asked by t2443): the report states
  whether the measured data favours the status server or a cross-process claim, given
  that the server does not run in fallback mode and shuts down 30 s after its last
  subscriber, and says plainly if the data does not decide it.
- No changes to the Codex or OpenCode skill trees are involved.

### 8. Finish

Step 9 (Post-Implementation) of the task workflow: review, commit
(`performance: … (t2437)`), archive.

## Verification

- `bash aidocs/benchmarks/monitor_cpu/run_arm.sh --selfcheck` passes the isolation
  preflight and refuses a socket name of `ait`.
- `python aidocs/benchmarks/monitor_cpu/summarize.py --selftest` passes.
- `mm_probe.py` exits non-zero when given a nonexistent patch site.
- `bash aidocs/benchmarks/monitor_cpu/cpurate.sh --selftest` passes, including its
  negative control (poll-only attribution falls short for short-lived commands).
- K=8 A/A controls and the three-way probe-overhead control are present in the results
  for both workloads, with their spreads; every ablation row shows its two bracketing
  baselines.
- No steady-state window in the results contains a logged maintenance step; the
  startup-maintenance burst appears only in its own table.
- Each client's unclassified child CPU is shown, with the two boundary correction
  terms per window; contaminated windows are listed and excluded.
- The readiness smoke runs (shared and in-process, probe and plain) are in the results,
  showing the external ready time after every probe-logged maintenance end.
- A5a and A5b are separate rows; the A5a row shows upkeep counts equal to baseline.
- Any recommendation resting on growth shows its K=4 rerun and the increase against
  the summed spreads.
- Every timed window shows each client's effective mode; the smoke run that stops the
  status server shows its window rejected as "mode switch".
- Boundary-read retry counts are shown; the self-check covers raced reads in both
  orders.
- The A5a row lists which results were skipped after the reader audit, and the
  pane-change check on the shadow arm.
- The K=4, N=12 shared and in-process arms are compared with the t2037_3 figures as a
  consistency check only (different day, different load, different code).
- `shellcheck` on the new shell scripts; `bash tests/test_no_raw_tmux.sh` still passes
  (the harness lives outside `.aitask-scripts/`).
- After the last arm: no process with the scratch socket in its command line, no
  `ait_t2437_*` tmux server, scratch directories removed, and `git status` shows only
  the new files under `aidocs/benchmarks/monitor_cpu/`.

## Risk

### Code-health risk: low
- A benchmark that reaches the live `-L ait` tmux server or runs periodic maintenance against the real project could kill sessions or purge marks · severity: low (residual — addressed by inline pre-phase isolation_preflight) · → mitigation: inline pre-phase isolation_preflight

### Goal-achievement risk: medium
- Ambient load (about 19 on 24 cores) can hide differences of a few tenths of a percent of a core, and probe wrappers can distort the totals they attribute · severity: medium (residual — bounded, not removed, by inline pre-phase noise_and_overhead_controls; candidates inside the noise are reported as insufficient evidence) · → mitigation: inline pre-phase noise_and_overhead_controls
- Ablations applied by wrapper give upper bounds, so a follow-up's real gain may be smaller than reported · severity: low · → mitigation: none (each result is labelled an upper bound and carries a verification recipe)
- Fake agents and a synthetic project may under-represent real task-file and ledger sizes · severity: low · → mitigation: none (stated as a scope limit in the results)

### Planned mitigations
- timing: pre-phase | name: isolation_preflight | type: performance | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: benchmark reaching the live tmux server or real project | desc: guarded socket helper, scratch project and dirs, per-process environ and cwd check before sampling
- timing: pre-phase | name: noise_and_overhead_controls | type: performance | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: ambient load and probe overhead hiding or distorting small differences | desc: matched K=8 A/A repeats per workload, three-way plain / counters-off / counters-on control, and baseline-bracketed ablations, setting the decision thresholds

## Final Implementation Notes
- **Actual work done:** Built a re-runnable benchmark harness in `aidocs/benchmarks/monitor_cpu/` (`procstat.py` collector with boundary accounting and self-test, `bench.py` isolated-arm runner with preflight / readiness / effective-mode checks, `mm_probe.py` and `srv_probe.py` wrapper probes with counters and ablation switches, `run_matrix.py`, `summarize.py`, `fakeagent.sh`, shell wrappers, `README.md`). Ran 175 arms on isolated `ait_t2437_*` tmux servers against a scratch project (framework code from `git archive` of `f4387a6f9`). Wrote `results_t2437.md` (workload, checks, inventory, breakdown, scaling, ablations, ranked follow-ups, owner recommendation, limits) and `results_t2437_tables.md` (generated tables), plus two read-only live samples. No file under `.aitask-scripts/` was edited. Headline: at 8 clients and 12 agents the set costs 7.6–11.3% of a core; the status server and tmux are flat in the number of clients; removing the five per-tick tmux forks saves 45–61%, a coarser idle badge 26% on idle panes, halving the tick 36–39%; the completed-set, gate-cache, reseed and worst-case-encode candidates are within noise.
- **Deviations from plan:** Listed in full under "Deviations from the plan" in `aidocs/benchmarks/monitor_cpu/results_t2437.md`. The ones that change how results are read: arms ran side by side in rounds with each ablation between two same-round baselines (not baseline–ablation–baseline in time), and thresholds use the same-round spread (0.11 quiet, 0.17 changing) because drift between rounds reached 1.0; each switch has two replicates instead of one triple with a conditional repeat; collector and orchestrator are Python with thin shell wrappers; per-fork attribution uses single-fork switches rather than count × mean cost; A6 was bounded from counters, not run as a switch; switches a3k, a3s and a10 were added; `metadata_cost.py` was not written because the stage-1 ceiling (1–4%) did not clear the 10% threshold; the live sample is not grouped by frozen neighbour; the frozen arms allow no conclusion; raw arm files are not committed.
- **Issues encountered:** (1) The status server stays a child of the client that started it, and has a control-client child of its own, so the first smoke window was flagged "boundary-spanning child had live descendants"; fixed by classifying it as a persistent child and measuring it from its own stat. (2) Two arms failed at start from harness bugs (`StreamState.completed` is a property, and the server-side switch `a8` was not registered in the client probe); both fixed and re-run. (3) The planned pane-change check on the shadow arm never exercised a5a, because a shadow pane makes every delta carry the `shadows` member; it was repeated without a shadow pane. (4) a5b delays the maintenance pass, so three of its windows contained a maintenance helper and were discarded; a5b has one replicate on quiet panes. (5) Background commands are capped at 10 minutes, so the matrix ran in resumable chunks of two rounds.
- **Key decisions:** Total child CPU comes from the parent's `cutime+cstime` with corrections at both window ends and a coherence check on each boundary read; a 0.1 s poll is used only for classification, readiness and effective mode. Readiness and mode are judged from outside the processes so they hold for plain launches. Noise is controlled by comparing only arms of one round. CPU figures come from counters-off or plain arms and counts from counters-on arms, because enabled counters cost 0.14–0.32.
- **Documentation review:** `aidocs/benchmarks/monitor_cpu/README.md` — level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. `aidocs/benchmarks/monitor_cpu/results_t2437.md` — level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. The one finding on each page (no `depth` frontmatter) is left as it is: pages under `aidocs/` are engineering docs and carry no frontmatter. Thirteen documentation pages dirty from other sessions were excluded from this task's scope by the user.
- **Upstream defects identified:** None
- **Follow-ups and notes:** Created t2449 (stop per-tick tmux forks in a subscribed minimonitor) and t2450 (coarser idle badge), both anchored to the t2034 topic. Advisory notes citing commit bff3a03ef and naming both new tasks went to t2223, t2224, t2352, t2421, t2436, t2443, t2444, t2445, t2446, t2038, t719_3, t719_4 and t2034. No manual-verification follow-up (user choice). Relations analysis is disabled in this project, so the note targets are judgement-based.
