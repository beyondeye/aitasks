---
Task: t2443_run_monitor_maintenance_once_per_host.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2443 — Run monitor maintenance once per host

## Context

Every `ait monitor` / `ait minimonitor` runs the whole background maintenance
sequence by itself every 600 s (`AgentMarksMixin._dispatch_refresh_maintenance`,
`.aitask-scripts/monitor/monitor_shared.py`). Measured 2026-12-07 on a host
with 86 monitors: about 5 cores, where one run per host is about 0.07.

Long-term shape: the shared status server runs all the maintenance it can.
Monitors take turns only when the server is unavailable or does not cover
their stores. A lone minimonitor still does everything by itself.

## Design

Three parts, each small:

1. **One implementation**: a maintenance *pass*, a separate process that runs
   the steps in order. Whoever owns maintenance starts it.
2. **One claim and one schedule per pass scope**, taken by the pass itself.
3. **One ownership question** (`server` or `local`), answered by the existing
   status-client mode machine.

### 1. The pass

`lib/maintenance_pass.py` (new, stdlib only):

```
python3 .aitask-scripts/lib/maintenance_pass.py run \
    --tmux-key K --observed FILE [--root R]... --runner server|client
```

- `--observed` is the observation file both purge verbs already take
  (`ROOT` / `WINDOW` / `PANE` rows, `INCOMPLETE`), written by the caller from
  its discovery; `--root` are the project roots the caller's sessions map to.
  The pass does no tmux discovery of its own.
- It runs detached (own session). The caller only waits to reap it. If the
  caller dies, disconnects or is cancelled, the pass goes on to its end.
- Steps, in today's order, with today's commands and timeouts:

| Unit | Steps in order | Scope |
|---|---|---|
| `marks` | `aitask_agent_marks.sh purge --observed` | marks store × tmux server |
| `sessions` | `aitask_agent_sessions.sh purge --observed` → `aitask_frozen.sh reconcile` → `aitask_sitrep_harvest.sh all` → for each root with a sitrep store: `… crashed --root R` → `aitask_sitrep_refresh.sh --root R --budget 60` | sessions store × tmux server |

The purges and reconcile see one tmux server's windows and panes, so their
unit is per tmux server (`status_paths.tmux_key`). Harvest, crash check and
refresh share that unit because the root list comes from the same tmux
server's sessions; inside one process their order needs no coordination.

The step results are not read by any monitor today (every `_maybe_*` discards
them), so moving them out of the app processes loses nothing.
`_maybe_offer_concerns` is per-client UI and stays where it is.

### 2. Claim and schedule

**One canonical target per store.** `marks_path()` and `sessions_path()` may
return a symlink; the stores' writers `realpath` at the write site.
`maintenance_pass.store_target(path)` is that same `os.path.realpath` of the
store file, and it is the only input of both the handshake identity and the
claim location, so two runners that reach one store through different aliases
agree on the identity **and** take the same claim.

**One canonical report store per root.** The sitrep helpers keep one store
per repository: `sitrep_harvest.canonical_root` maps a linked Git worktree (or
a removed `aiwork/<task>`) to the main worktree, which `mark_key`'s plain
`realpath` does not. The pass therefore resolves every `--root` with
`canonical_root` **first**, and only then checks the `store.init` marker,
removes duplicates, takes the root guard and calls the helpers with the
resolved root. A main checkout and its linked worktree are one target with
one guard and one refresh. A root that `canonical_root` refuses is skipped and
recorded. (Today a linked worktree's sessions maintain nothing, because the
marker is looked for in the worktree; after this change they maintain the
repository's store.)

Per unit, two files **beside the store the unit writes**
(`dirname(store_target(…))/maintenance-claims/v1/`), named by unit, the
target's file name and the tmux key:

- `.lock` — exclusive non-blocking `flock`, held for as long as the unit's work
  runs. "Running" is "the lock is held".
- `.json` — `claimed_at`, `finished_at`, `ok`, `runner`, `pid`, `host`, `by`
  (script path), `skipped`. Written by temp file + rename under the lock.

The pass takes the lock, then runs the unit only if `now − claimed_at ≥
interval` (or the record is missing or invalid), stamping `claimed_at` first.
Otherwise it leaves the unit alone. Consequences:

- **The schedule is the record.** Any runner arms its timer for
  `claimed_at + interval`. A disconnect, reconnect, restart or change of owner
  cannot reset it.
- **No overlap.** A second pass for the same unit finds the lock held or the
  record fresh and does nothing.
- **Runner death.** The pass does not depend on its caller, so it finishes;
  the next one is started on schedule by whoever owns maintenance then.
- **Pass death.** Every helper runs under a small deadline wrapper
  (`maintenance_pass.py deadline --timeout S -- cmd`): its own process group,
  it holds the lock fds and kills its group at the timeout. A helper therefore
  ends by its own deadline even if the pass that started it was killed, and
  the lock is free again. Which fds the command itself receives is fixed per
  step (table below).
- **Absolute deadline.** A unit must be idle before it is next due. Its end is
  fixed when it is claimed: `end = claimed_at + interval − MARGIN`. Every
  step's timeout is clamped to the time left, `timeout = min(nominal, end −
  now − SLACK − reserve)`, where `SLACK` is the wrapper's kill-and-reap
  allowance and `reserve` is what later steps are owed (next bullet). The
  refresh gets `--budget` clamped the same way (`min(60, timeout −
  REFRESH_OVERHEAD)`), and its writer wrapper derives from that budget, so
  nested cleanup is inside `end` too. A step whose clamped timeout is below
  `FLOOR` is not started and is listed in `skipped`. Nothing started by a
  pass can hold the claim past `end`, whichever processes die.

  One table, `maintenance_pass.TIMING`, holds the allowances:

  | Name | Production | Meaning |
  |---|---|---|
  | `MARGIN` | 30 s | idle time before the next due moment |
  | `SLACK` | 10 s | wrapper kill and reap |
  | `FLOOR` | 20 s | least useful step timeout |
  | `REFRESH_OVERHEAD` | 15 s | refresh timeout minus its budget (today's 75 − 60) |
  | `REFRESH_FLOOR` | 15 s | least useful refresh budget |
  | `STEP_GAP` | 3 s | launching a step and moving on to the next |

  Under `AITASKS_TEST_MODE=1` a test may replace them
  (`AITASKS_MAINTENANCE_TIMING=margin=…,slack=…,…`). The live test uses
  interval 12 s with margin 2, slack 1, floor 1, overhead 1, refresh floor 1,
  step gap 0.5, and its preflight computes the first step's timeout with the same function
  and aborts if it is below the floor. Every live arm also asserts `skipped`
  is empty, so an arm cannot pass by running nothing.
- **A root's refresh is reserved before its crash check starts.** The crash
  check and the refresh of a root are one pair, admitted against explicit
  sub-deadlines rather than a sum of minimums:
  - `refresh_start_by = end − SLACK − REFRESH_OVERHEAD − REFRESH_FLOOR`: the
    latest moment a refresh can start and still get its floor budget.
  - `crash_done_by = refresh_start_by − STEP_GAP`: the crash check's wrapper
    must have killed and reaped by then, so its timeout is
    `min(120, crash_done_by − SLACK − now)`.
  - A root is admitted only if that crash timeout is at least `FLOOR` after
    one more `STEP_GAP` for its own launch:
    `PAIR_RESERVE = STEP_GAP + FLOOR + SLACK + STEP_GAP + REFRESH_FLOOR +
    REFRESH_OVERHEAD + SLACK` (76 s in production).
  - Steps before the roots (purges, reconcile, harvest) are clamped so that
    `PAIR_RESERVE` is left when there is at least one root.
  - The refresh budget is computed from the clock when it actually starts. If
    it starts by `refresh_start_by` it has at least `REFRESH_FLOOR`; if an
    unexpected delay pushes it later, it is skipped and recorded, never run
    under the floor.
  - The root's stamp is written after its refresh, so "served" means both ran.

  Promise: every pass with roots serves at least one complete pair unless a
  transition takes longer than `STEP_GAP`, which is recorded. In production
  the pre-root nominal timeouts sum to 430 s plus four slacks and gaps, below
  `570 − 76`, so they are never clamped (a test pins this arithmetic).
- **Skipped roots go first next time.** Roots are admitted in order of their
  root-guard stamp, oldest first, never-served before all. With the promise
  above, no root waits more than as many intervals as there are roots.

**Lock fds per step.** A pass holds the unit lock; around a root's crash check
and refresh it also holds that root's guard lock; around the harvest, the
harvest guard lock.

| Step | Wrapper holds | Command receives |
|---|---|---|
| purges, reconcile | unit | none |
| harvest | unit, harvest guard | none |
| crash check for R | unit, R guard | none |
| refresh for R | unit, R guard | both, named in `AITASK_MAINTENANCE_LOCK_FDS` |

Only the refresh receives fds, because only it starts children outside its
own process group (next section). `agent_freeze.py`'s own-session sites are
read first; if `reconcile` reaches one, reconcile is treated like the refresh.
- **Fail open.** An `OSError` in the claim layer (unwritable directory, no
  `flock`) runs the unit unclaimed, which is today's behaviour.

Placing the claim beside the store means two runners that write the same
store meet at the same claim whatever else differs in their environment.
There is no claim-directory override; a test isolates itself with scratch
stores.

**Nested sessions inside the refresh** (`lib/sitrep_refresh.py`), the only
helper that starts children outside its own process group:

- The item and direction workers end themselves when their parent dies
  (`_watch_parent` compares `os.getppid()` with the `--parent` pid every
  0.25 s). They keep their argv and their parent; they get both fds through
  `pass_fds` and hand them to nothing.
- The writer (`aitask_sitrep_todo.sh`) has no such check and its timeout lives
  in the parent's `communicate`. Under a claim it is started through the same
  deadline wrapper (`left` + 5 s), which holds **both** fds and gives the
  writer none. A writer orphaned by a killed pass and refresh therefore keeps
  the unit claim and the root guard until it ends, and it ends by the
  wrapper's deadline, which is inside the unit's `end`.
- Without `AITASK_MAINTENANCE_LOCK_FDS` both sites build exactly today's call.

#### Incomplete observations retry the sweep only

Both purges decline their liveness sweep when the observation is incomplete
(`INCOMPLETE`; for the sessions purge also when the caller had no pane rows,
passed as `--no-panes`). Such a pass still runs everything, but records
`sweep_pending` on the unit. While that is set, a driver whose own discovery
is complete starts `run --sweep-only`: under the unit lock it runs just that
unit's purge with the complete file and clears the flag. It does not run
reconcile or the sitrep steps and does not touch `claimed_at`, so the schedule
is unchanged. A sweep-only run that is itself incomplete leaves the flag set.

#### The two cases that need more than the unit claim

Both arise only when two units reach the same target: two tmux servers on one
sessions store, or two sessions stores showing the same project.

| Target | Reached by | Guard |
|---|---|---|
| sessions store (harvest) | the `sessions` unit of every tmux server using it | `harvest` guard beside the sessions store |
| project root R (crash check + refresh) | every unit whose sessions map to R | `root` guard in `R/.aitask-sitrep/maintenance-claims/v1/` |

A guard is a lock plus a stamp `{at, unit}`; no schedule, no counters:

- lock held by another pass → harvest: wait for it (bounded by the harvest
  timeout), then skip; root: skip R;
- stamp younger than one interval and written by **another** unit → skip, that
  unit covers the target this interval;
- otherwise run and stamp.

"Written by another unit" is what tells a peer's run from this unit's own
previous round, which is also about one interval old. If the peer stops, its
stamp ages out and this unit resumes the target within one interval. Skipping
the harvest keeps the order, because the peer's harvest has ended by then.

**Not changed:** `reconcile()` walks every non-live record of the shared store
by bare pane id, so with two tmux servers on one store a run can act on the
other server's record. That is today's behaviour; this task only stops one
server's run from suppressing the other's. The fix needs a store format
change: follow-up `frozen_records_tmux_server_scope`.

### 3. Ownership

The shared-job interface is one decision: **who starts the job**.

- Server side: `welcome.server.jobs`, an optional list of `{name, identity}`.
  For `maintenance`, `identity` is a digest of `store_target` of the sessions
  store and of the marks store, and the real path of the frozen directory
  (`maintenance_pass.py identity` prints it).
- Client side: `MonitorClient.job_runner(job)` returns
  - `server` — mode `server` and the last `welcome` lists the job with the
    client's own identity;
  - `none` — replay (historical data, read-only client), or the first
    connection attempt still pending;
  - `local` — everything else: `AITASKS_MONITOR_SERVER=0`, server unavailable,
    connection lost, job not advertised, identity differs.
- A runner starts a pass only on `local` (client) or when it advertises the
  job (server). Nothing else crosses the interface: schedule and overlap are
  the claim's business, so a momentarily wrong answer on either side costs one
  process that finds the unit fresh or locked and exits.

`monitor/maintenance.py` (new) holds the one driver both runners use:
`MaintenanceDriver.tick()` — if the earliest `claimed_at + interval` of its
units has passed, write the observation file, start the pass, reap it, re-read
the records and re-arm; if a unit has `sweep_pending` and the driver's
discovery is complete, start a sweep-only run instead. Clients add up to 5 s of jitter and re-check before
starting, so many monitors in fallback do not all start a process at once.

- **Monitors:** `_dispatch_refresh_maintenance` runs `_maybe_offer_concerns`,
  then `driver.tick()` when `job_runner("maintenance") == "local"`. The five
  step methods and their timers are removed from `AgentMarksMixin`;
  `_collect_marks_observation` / `_write_observation_file` move to the driver.
- **Python status server:** a task calls the same `driver.tick()` over its
  producer after the startup grace, and advertises the job.
- **A future Go server** uses the same two things and nothing else: it puts
  `{name: "maintenance", identity: <output of the identity verb>}` in its
  `welcome`, and on its timer writes the observation file from its own
  discovery and execs the `run` command with `--runner server`. Claims,
  order, deadlines and handoff are inside the pass, so they are identical. The
  protocol doc's server-contract table gets this row. No Go status server
  exists in this tree (`goengines/cmd/` has `ait-testmap` and `ait-tui`), so
  this change delivers and verifies the Python server only.

Test-only settings under `AITASKS_TEST_MODE=1`: `AITASKS_MAINTENANCE_INTERVAL`,
`AITASKS_MAINTENANCE_TIMING`, `AITASKS_MAINTENANCE_STARTUP_GRACE`, and
`AITASKS_MONITOR_SERVER_HOLD_FILE`
(`ensure_server` answers `UNAVAILABLE:test_hold` while the file exists).
`AITASKS_MAINTENANCE_CLAIM=0` runs passes unclaimed (rollback switch).

## Behaviour changes to accept

1. Many-monitor hosts refresh each root every few seconds today; afterwards
   it is the documented "about every 10 minutes".
2. A project's status server is per framework version. Sibling projects on an
   older copy keep running everything until they upgrade; once upgraded their
   server meets the same claims.
3. A slow pass serves fewer roots; the rest come first in the next one.
4. Sessions in a linked Git worktree now maintain their repository's report
   store (the one the sitrep helpers already use for them).

## Tests

**`tests/test_maintenance_pass.py`** (suite; stub wrappers that log
`START`/`END` and argv):
- order, argv and timeouts of every step (the pins the removed methods'
  tests held); one root failing does not stop the next; `INCOMPLETE` and
  missing `PANE` rows are passed through unchanged;
- claim: due at exactly `+interval`, fresh, held, invalid or future record,
  fail-open paths; 12 processes racing give one run;
- **absolute deadline, production values** (interval 600 s, injected clock):
  the full timetable of a pass — nominal timeouts unclamped when steps are
  fast; with slow stubs every wrapper timeout and refresh budget is at most
  `end − now − SLACK − reserve`; a step under `FLOOR` is skipped and recorded;
  the pre-root sum leaves `PAIR_RESERVE`. The same function is checked for the
  live test's settings (first step at or above the floor, one pair fits), and
  a real-time case with those settings shows a step hanging from just before
  the cutoff is killed and the lock is free before `claimed_at + interval`;
- **repeated slow passes, one root:** the crash-check stub always runs to its
  timeout. In each of four consecutive passes the refresh still starts, with
  a budget of at least `REFRESH_FLOOR`; control without the reserve skips the
  refresh every time;
- **delay at the boundary:** a pair admitted with exactly `PAIR_RESERVE` left,
  the crash check using all its time, and an injected delay between the two
  steps: a delay below `STEP_GAP` still gives the refresh its floor budget; a
  delay above it gets the refresh skipped and recorded, with no helper started
  under the floor;
- **main checkout and linked worktree:** a real repository with a linked
  worktree, the sitrep store only in the main checkout, both paths given as
  `--root` (then the worktree alone): one crash check and one refresh, with
  the main root as argument, one root guard. Two units, one seeing the main
  checkout and one the worktree, meet at that guard and refresh once per
  interval; control using `realpath` only skips the worktree;
- **repeated budget exhaustion, five roots:** stubs slow enough that two pairs
  fit, six consecutive passes: every admitted root gets both steps, every root
  is served, none a second time before all were served once, the order follows
  the stamps; control with a fixed order starves the last roots;
- **symlink alias:** one runner reaches the marks and sessions stores by real
  path, the other through a symlinked directory and a symlinked file: equal
  identity, the same claim files (compared by inode), and the alias runner
  starts nothing for a unit the other just claimed; control with an
  unresolved path shows two claim files;
- **incomplete then complete:** a pass with `INCOMPLETE` sets `sweep_pending`;
  a sweep-only run with a complete file inside the interval runs that unit's
  purge once and nothing else, leaves `claimed_at` alone and clears the flag;
  a second one does nothing; the same for `--no-panes` on the sessions unit;
- deadline wrapper: passes the exit status; kills child and grandchild at the
  timeout; with the pass `SIGKILL`ed the helper still ends at its deadline and
  the lock is held until then and free after; the command's open fds match
  the per-step table (none, except both for the refresh); control without the
  wrapper keeps hanging;
- guards: stamp by another unit and fresh → skip; own stamp → run; stale →
  run; held root lock → skip; held harvest lock → wait then skip;
- **two tmux keys, one store:** purges and reconcile once per key per
  interval, harvest once, a shared root once; **partial mismatch** (marks path
  differs, then sessions path differs): helper starts counted per target;
  control with claims off shows the duplicates.

**`tests/test_monitor_maintenance_driver.py`** (suite): `job_runner` for every
client mode, advertised or not, matching or differing identity; a real
`StatusServer` advertises the job; the driver starts one pass when due and
none when fresh; a client that becomes `local` mid-interval starts nothing
until the recorded schedule; replay starts no pass and creates no claim file,
with a fallback control that does.

**Real guarded refresh** (in the existing `tests/test_sitrep_refresh.sh` /
`.py` fixture, which runs the real `sitrep_refresh.py` with a stub agent):
`aitask_sitrep_refresh.sh --root R` under the deadline wrapper with a held
claim, the stub worker taking at least 1.5 s before its output. The workers
are not killed, their output is parsed, the writer applies the batch, and the
outcome lines and store contents equal the same run without a claim. Also:
killing the refresh process ends the worker within 1 s.

**Surviving writer keeps both claims** (same fixture, real `run_writer`, a
writer stub that hangs): the pass, its wrapper and the refresh process are
`SIGKILL`ed. While the writer lives, (a) a pass for the **same unit** finds
the unit lock held and runs nothing; (b) a pass for a **different unit** whose
roots include R runs its other steps and skips R on the held root guard. The
writer ends at its wrapper's deadline, before the unit's `end`; after that
both passes can serve R. The driver's `sweep_pending` path: an incomplete
discovery followed by a complete one starts exactly one sweep-only run.

**Existing tests.** 18 test files name the removed step methods. Those that
only silence maintenance switch to the one remaining seam
(`_dispatch_refresh_maintenance`); those that assert step behaviour
(`test_monitor_sessions_purge.py`, `test_monitor_sitrep_refresh.py`,
`test_monitor_agent_marks.py`) move their assertions to the pass tests, each
old assertion listed against its new home in the plan's final notes.
`_run_sitrep_harvest` stays: the window-close path uses it.

**`tests/test_monitor_maintenance_live.sh`** (new, run individually). Real
`main()` entry points on isolated tmux servers, scratch `HOME` and stores, two
scratch project roots with a sitrep store, stub wrappers that log
`START`/`END` and can be held, interval 12 s with the test timing table
above, grace 3 s; teardown limited to what the test started. The preflight
checks the timing arithmetic.

Two separate assertion sets:

- **Claimed-path checks** (arms A, B, D, E, F — claims on), per unit and per
  target: spans never overlap; consecutive unit starts are `interval` apart
  (−0.5 s, + two ticks); every record exists, names the expected runner and
  has an empty `skipped`; at least three rounds complete.
- **Always** (every arm, C included): within one pass the order is purge,
  reconcile, harvest, crash check, refresh.
- **Control checks** (arm C only — claims off): none of the claimed-path
  checks is applied. The arm *requires* at least one overlapping pair of
  spans for the same target and more starts per interval than arm B, and
  requires that no claim file was created. If it sees no overlap it fails, as
  the suite would then prove nothing about the claims.

- **A — lone minimonitor, fallback** (`AITASKS_MONITOR_SERVER=0`): every step
  runs; records say `runner=client`.
- **B — several monitors, one server** (three minimonitors and a monitor):
  the same counts as A; `runner=server`; `welcome` says `impl=python` and
  lists the job; each pass's parent is that server.
- **C — control:** B's monitors in fallback with `AITASKS_MAINTENANCE_CLAIM=0`
  and the stubs held long enough to overlap; control checks only.
- **D — takeover and handback, pass in flight.** The server's pass is held in
  its harvest. The hold file is created, then the server gets `SIGTERM`.
  (1) the pass outlives the server and, once released, finishes in order;
  (2) no monitor starts the unit before `claimed_at + interval`;
  (3) a pass with `runner=client` starts then — the arm fails if none does;
  (4) the hold file is removed; once every monitor is back in `server` mode
  the next pass has `runner=server` and starts at the client's
  `claimed_at + interval`, not earlier and not twice.
- **E — pass killed with its runner.** As D, but the pass is `SIGKILL`ed with
  the server while its helper hangs. The helper ends at its wrapper deadline;
  the client pass starts on schedule and after that `END`; handback as D(4).
- **F — two tmux servers, one store:** purges and reconcile once per server
  per interval, harvest once, a root shown on both refreshed once.

## Docs

`lib/maintenance_pass.py` docstring is the contract (command, units, claims,
guards). `aidocs/framework/monitor_status_protocol.md`: `welcome.server.jobs`,
a short "Shared jobs" section (the ownership decision), the server-contract
row. `aidocs/framework/sitrep.md`: the maintenance passages and test table.
Website: `tuis/sitrep/reference.md`, `workflows/sitrep.md`,
`tuis/monitor/reference.md` (who runs maintenance, environment table); then
`python3 check_links.py --build`. New-module inventory: grep a sibling module
name across `install.sh`, `seed/` and the inventory tests.

## Measurement

Commit the task's `maint.py` as
`aidocs/benchmarks/monitor_cpu/maint_children.py` with its defect fixed (first
sample subtracted), rows split by project and by parent kind, cross-checked
against the parents' `cutime+cstime`. Run 300 s on the live host. Running
monitors and servers hold the old code, so I ask before restarting anything;
if declined, the measurement is recorded as not done. Results go to
`aidocs/benchmarks/monitor_cpu/results_t2443.md` and the plan's final notes,
then a note to t2444 naming the script and the results.

### Post-phase (risk mitigations)

1. [claim_status_verb] Add a read-only `status` verb to
   `lib/maintenance_pass.py`
   (`python3 .aitask-scripts/lib/maintenance_pass.py status [--root R]…`). It
   reads the claim directories beside the caller's marks and sessions stores
   and in each given root's sitrep store. One line per unit or guard:
   `CLAIM:<name>|<scope>|age=<s>|<running|ended:ok|ended:failed|ended:unknown>|runner=<server|client>|pid=<n>|by=<path>`;
   `CLAIM_UNREADABLE:<file>`; `NO_CLAIMS` when there are none. Running is read
   from the lock; the verb creates nothing. Tests cover every state; the live
   test prints it at the end of arm B.

## Verification

1. The new suite modules and the touched existing ones, each run directly.
2. `bash tests/test_monitor_maintenance_live.sh` (arms A–F).
3. `bash tests/run_all_python_tests.sh` — the last line is the verdict.
4. `shellcheck` on the new test; `python3 check_links.py --build`.
5. The 300 s live measurement.

## Out of scope

Making the refresh cheaper (t2444); a Go status server; scoping frozen records
by tmux server; skill changes (none, so no Codex / OpenCode ports).

## Risk

### Code-health risk: high
- A defect in the claim layer could suppress maintenance for every runner on the host, and nothing on screen would show it · severity: medium (residual — the inline post-phase gives detection only; prevention rests on fail-open and the tests) · → mitigation: inline post-phase claim_status_verb
- The five step methods leave `AgentMarksMixin` and 18 test files that name them are edited; a dropped assertion would go unnoticed · severity: high · → mitigation: none (each old assertion mapped to its new home in the final notes)
- The status server gains a second duty; it only starts and reaps a detached process, but a fault there must not disturb the stream every monitor depends on · severity: medium · → mitigation: none (exceptions contained in the driver task; existing server suites; live arm B)
- `sitrep_refresh.py` spawn sites change shape under a claim · severity: medium · → mitigation: none (unchanged without the variable; real guarded refresh test)
- The touched files overlap three in-flight tasks (t2352, t2396, t2431) · severity: medium · → mitigation: none
- With two tmux servers on one sessions store, reconcile can act on the other server's records; unchanged by this task but now documented · severity: medium · → mitigation: frozen_records_tmux_server_scope

### Goal-achievement risk: medium
- With one run per interval, a project's store can be maintained for a whole interval by a sibling project's older framework copy · severity: medium · → mitigation: maintenance_own_root_preference
- The live "after" figure needs this project's monitors and server restarted, and siblings stay on old code; the recorded result may cover only part of the host · severity: low · → mitigation: none

### Planned mitigations
- timing: post-phase | name: claim_status_verb | type: enhancement | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: a claim-layer defect silently suppressing a maintenance step host-wide | desc: read-only `status` verb on lib/maintenance_pass.py printing every claim's step, scope, age, state, pid, host and the script copy that ran it
- timing: after | name: maintenance_own_root_preference | type: enhancement | priority: low | effort: medium | inline_risk: low | added_complexity: medium | addresses: a project's store maintained for a whole interval by a sibling project's older framework copy | desc: monitors from another project wait a short deference window before claiming a root-scoped maintenance step for a root that is not theirs, so a store is maintained by its own framework copy whenever one of its monitors is open
- timing: after | name: frozen_records_tmux_server_scope | type: bug | priority: medium | effort: high | inline_risk: high | added_complexity: high | addresses: reconcile and the liveness purges acting on another tmux server's records when two sockets share one sessions store | desc: stamp each session-store record with its tmux server key and make reconcile and the purges act only on records of the answering server, with a safe no-op where a record's server is unknown

## Post-implementation

Step 9 of the task workflow: review, commit (`performance: … (t2443)`), merge
approval, archival of task and plan.

## Final Implementation Notes

- **Actual work done:** The plan as approved. New: `lib/maintenance_pass.py`
  (the pass, claims, guards, deadline wrapper, `identity` / `status` verbs),
  `monitor/maintenance.py` (observation helpers and `MaintenanceDriver`).
  Changed: `monitor_shared.py` (the five step methods, their timers and
  constants removed; `_maybe_run_maintenance` and `install_maintenance_driver`
  added), `monitor_app.py` / `minimonitor_app.py` (`main()` passes
  `run_maintenance=True`, which installs the driver), `status_client.py` (`job_runner`), `status_protocol.py`
  (`welcome.server.jobs`), `status_server.py` (advertises and drives the job,
  test-mode hold file), `sitrep_refresh.py` (lock descriptors to workers,
  writer behind the deadline wrapper). The post-phase `status` verb is in.
  Tests: `tests/test_maintenance_pass.py` (57), `tests/test_monitor_maintenance_driver.py`
  (34), Tests 23 and 24 of `tests/test_sitrep_refresh.sh`,
  `tests/test_monitor_maintenance_live.sh` + `tests/lib/maintenance_live_driver.py`
  (arms A to F), and the ported files below. Measurement script:
  `aidocs/benchmarks/monitor_cpu/maint_children.py`.
- **Deviations from plan:**
  - `_collect_marks_observation` / `_write_observation_file` stay on the mixin
    as thin delegates to `monitor/maintenance.py` (other code and tests call
    them); the implementation moved.
  - `AITASKS_MAINTENANCE_SCRIPTS_DIR` (test mode only) was added so tests can
    point the pass at stub helpers. No `aitask_maintenance.sh` wrapper: the
    pass is called as `python3 lib/maintenance_pass.py`.
  - `agent_freeze.py`: `reconcile` reaches none of its own-session spawn
    sites, so it gets no lock descriptors (the plan's conditional).
  - The pass is started with a plain `subprocess.Popen`, not an asyncio
    subprocess (see Issues).
  - Client jitter is `min(5 s, interval / 8)`: unchanged at 600 s, and it
    keeps the live test's 12 s interval meaningful.
  - Live arms D and E use a 20 s interval (the others 12 s) so the held
    harvest fits its clamped timeout. Arm C's overlap is measured between
    whole passes on the same sessions store (first start to last end).
  - "Killing the refresh ends the worker within 1 s" is asserted as 2 s
    (worker gone and claim free), matching the sibling Test 14's allowance on
    a loaded host.
  - The live test is a `.sh` wrapper around a Python driver in `tests/lib/`
    so that the Python suite does not collect it.
  - `implemented_with` is `claudecode/fable5_2`: the session's model was
    switched after the pick.
- **Issues encountered:**
  - An asyncio subprocess transport kills its child when it is finalized. The
    first live run of arm D showed the in-flight pass dying with a server that
    exited normally on SIGTERM. Fixed by spawning with `Popen`; pinned by
    `RealSpawnTests` (with a control that shows the hazard) and by arm D.
  - Tests 23/24 first failed because the helper that takes the claim ran as a
    background shell function, so `$!` was a subshell and the group kill hit
    nothing. The helper now `exec`s.
  - The first full suite run failed 19 tests in five files that drive the
    apps' `main()` with a recorder in place of the App class: `main()` called
    `app.install_maintenance_driver()` on it. The installation moved behind a
    constructor argument (`run_maintenance`, default off), the same gate
    `mark_pane` uses.
  - Mutants run in an isolated copy: the writer without its wrapper fails
    Test 24 (12 assertions); workers without the descriptors fail Test 23.
- **Key decisions:** the claim is taken by the pass, not by whoever starts it,
  so the ownership answer may be momentarily wrong without harm; the schedule
  is the claim record; only the refresh receives lock descriptors.
- **Where each removed assertion went** (old test → new home):
  - `test_monitor_sessions_purge.py::SessionsPurgeTests` — purge then reconcile,
    observation file passed and removed, freeze budget:
    `test_maintenance_pass.py::OrderAndArgvTests`; startup grace, no stacking,
    survives a raising command: `test_monitor_maintenance_driver.py::DriverTests`
    and `MixinTests`; re-keying panes and the unreadable monitor: kept in the
    file as `ObservationForThePassTests`; "independent of the marks purge":
    `ClaimTests.test_a_held_lock_means_busy` (the marks unit still runs).
  - `test_monitor_sitrep_refresh.py` (refresh and crash-detect jobs) — once per
    distinct root with a store, none without, budget plus margin, failing root
    does not stop the others, no second pass inside the interval, no stacking:
    kept in the file as `SitrepStepsTests` against the pass; roots handed over:
    `RootsHandedToThePassTests`; order harvest → detect → refresh:
    `OrderAndArgvTests`; shared timeout constants:
    `test_nominal_timeouts_are_the_monitors_values`; class floors:
    `MixinTests.test_no_driver_means_no_maintenance`.
  - `test_monitor_agent_marks_action.py::PurgeSchedulingTests` — first tick
    purges then backs off, never stacked, flag cleared after a raise, temp
    file removed: `ClaimTests`, `DriverTests`
    (`test_a_pass_in_flight_is_never_stacked`,
    `test_a_schedule_error_never_raises`,
    `test_a_failed_spawn_removes_the_observation_file`),
    `OrderAndArgvTests.test_the_observation_file_is_consumed`; the class now
    pins what the app hands the pass.
  - `test_monitor_sitrep_harvest_close.py::MaintenanceTests` — harvest before
    refresh in one pass: same test name, against the pass; dispatch order
    (concerns, then the pass), not stacked, flag cleared, class floors: same
    class, against `_dispatch_refresh_maintenance`.
  - `test_minimonitor_startup_input_latency.py::PurgeSchedulingSeedTests` —
    same two tests, against the driver's startup grace.
  - Twelve other test files only set the removed `_marks_purge_*` flags or
    stubbed `_maybe_purge_marks` on a test host; those lines were deleted (a
    test-built host has no driver, so nothing starts).
- **Upstream defects identified:** `tests/test_sitrep_tui_requests.py:906` and
  `:916` — `SavedShortcutTests.test_shared_switcher_on_N_moves_pick_advice_to_j`
  and `…_on_n_moves_what_now_to_j` fail whenever `tests/test_sitrep_tui_app.py`
  ran earlier in the same process (the patched
  `keybinding_registry.load_user_overrides` is then not the one the app reads),
  so the whole Python suite reports FAILED under `--dist loadfile` when both
  files land on one worker. Reproduced with
  `pytest tests/test_sitrep_tui_app.py tests/test_sitrep_tui_requests.py`;
  each file passes alone. Not touched by this task.
- **Measurement** (2026-12-09, `aidocs/benchmarks/monitor_cpu/results_t2443.md`):
  before, 4.45 cores of maintenance helpers under 94 monitors. After
  restarting this project's status server and 64 minimonitors (user-approved),
  the host total is 4.01 cores: 3.52 from the four other projects' older
  framework copies, 0.31 from this project's monitors that were not restarted,
  0.12 in passes for the restarted ones (one pass per 600 s) and 0.06 in rows
  too small to be printed. The passes
  were started by minimonitors, not by the server: all projects at one
  framework version share one server socket, and the replacement server was
  started by another project's client from its older code, so it lists no
  job. Server-run maintenance was verified by live arms B, D and E only, not on
  the live host.
- **Documentation review:** seven pages, all reviewed this round under the
  configured guide. `website/content/docs/tuis/monitor/reference.md`,
  `tuis/sitrep/reference.md` (advanced) and `workflows/sitrep.md`
  (intermediate): level ok, prose ok, claims ok, no fresh-reader test (none is
  at the beginner level). `aidocs/framework/monitor_status_protocol.md`,
  `aidocs/framework/sitrep.md`, `aidocs/benchmarks/monitor_cpu/README.md`,
  `results_t2443.md`: prose ok, claims ok; one finding each, "sets no `depth`",
  left as it is because `aidocs/` pages carry no level field. Two fixes applied
  during the review: a timing clause in the sitrep reference now says "no
  sooner than", and one emphasis bold was removed from the protocol doc.
- **Change request 1 (review, 2026-12-09)** — five concerns, each verified
  against the code before any edit:
  1. Claim names from a sanitised, shortened file name let two stores in one
     directory share a claim. Confirmed. Fixed: `target_key` names the claim
     by a digest of the full canonical target plus a readable prefix; aliases
     still meet because the target is resolved first.
     `AliasTests.test_distinct_stores_in_one_directory_never_share_a_claim`.
  2. A cancelled tick deleted the observation file while the launch thread
     could still start the pass. Confirmed. Fixed: the launch seam is a
     blocking `launch(argv)`; `_launch_owned` runs in the worker thread and is
     the only owner of the file until a pass exists (a failed launch removes
     it there). A launch in progress counts as in flight.
     `CancelledLaunchTests` (cancel then success, cancel then failure, loop
     closed before the launch returns).
  3. A harvest guard still busy after the bounded wait let the crash check and
     refresh start. Confirmed. Fixed: `_harvest` reports it and the roots are
     recorded `root_deferred:` with no stamp, so they come first next time.
     `GuardTests.test_a_harvest_still_busy_after_the_wait_defers_the_roots`.
  4. Root resolution ran under the sessions claim with no deadline. Valid.
     Fixed: resolution runs before the claim, and not at all when the record
     shows the unit is not due.
     `WorktreeTests.test_slow_root_resolution_never_holds_the_claim` (20 roots
     at 40 s each), `test_a_unit_that_is_not_due_resolves_no_root`.
  5. The after table's rows summed to 3.03 of 4.01 cores. Confirmed: my
     per-project sum dropped the rows that have no root (harvest all,
     reconcile). Fixed: `results_t2443.md` now has rows that add up, a labelled
     residual, and the fallback result kept apart from the host comparison.
  Each of fixes 1 to 4 was checked with a mutant in an isolated copy that
  restores the old behaviour; each fails its new test.
  Documentation after this change request: `tuis/monitor/reference.md`,
  `aidocs/framework/sitrep.md` and `results_t2443.md` were edited and reviewed
  again (same results as before); the other pages' claims were re-checked
  against the changed code.
- **Change request 2 (review, 2026-12-09)** — two concerns, both confirmed:
  1. The unlocked "not due" read skipped root resolution, and a unit that
     became due before the lock was taken then stamped the interval with no
     roots. Fixed: a due claim is never consumed without resolved roots; in
     that case the lock is released, the roots are resolved with no claim
     held, and the claim is taken again (a peer that claimed meanwhile wins).
     `WorktreeTests.test_due_between_the_peek_and_the_lock_still_resolves_the_roots`,
     `test_a_peer_that_claims_during_the_late_resolution_wins`; a mutant
     without the second resolution fails both.
  2. (low, offered as a follow-up; fixed here because it is small) The
     observation file was created before the launch thread owned it. Fixed:
     `_launch_owned` creates it in the worker thread, and `_launch_done`
     clears the launching flag when the queued work never ran.
     `CancelledLaunchTests.test_the_file_is_created_by_the_thread_that_owns_it`,
     `test_work_cancelled_before_its_thread_starts_leaves_no_file`.
  Re-run after both: touched Python modules 515 passed,
  `tests/test_sitrep_refresh.sh` 419 passed, live arms A to F 81 passed. The
  whole Python suite was last run before the two change requests (14188
  passed, 2 failed in `tests/test_sitrep_tui_requests.py`, which fails only
  after `tests/test_sitrep_tui_app.py` in one process; neither is touched by
  this task).
