---
Task: t1343_5_status_server_overlap_results.md
Parent Task: aitasks/t1343_parallel_agent_file_conflict_advisory.md
Sibling Tasks: aitasks/t1343/t1343_3_minimonitor_overlap_mark.md, aitasks/t1343/t1343_4_manual_verification_parallel_agent_file_conflict_advisory.md
Archived Sibling Plans: aiplans/archived/p1343/p1343_1_claim_store_and_scan.md, aiplans/archived/p1343/p1343_2_plan_file_list_workflow.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-25 08:14
---

# t1343_5: Overlap results from the shared status server

## Context

Many agents edit one shared checkout. t1343_1 added a scan that compares the files each running task declared, and t1343_2 made plans record those lists. This work shows the result on every minimonitor agent card. It is advisory: nothing here blocks, sends keys, changes a task or stops an agent.

About 90 minimonitors run at once. The earlier plan had each of them find its checkout, watch the scan file and compete to refresh it. The user asked for the opposite: **the shared status server does the work once and every minimonitor only draws the result**, as with the frozen-agent badges.

Read first: `aidocs/framework/monitor_status_protocol.md` ("Shared jobs", "Frozen-agent badges"), `aidocs/framework/file_claims.md`, `aiplans/p1343_parallel_agent_file_conflict_advisory.md`.

## Where this fits

Split from t1343_3 on 2026-12-24. Order: **t1343_5 (this task)** → t1343_3 (mark, pinned card, session counter, `O` dialog, user docs) → t1343_4 (manual verification). This task changes nothing the user sees. "The dialog", "cards" and "the mark" below are t1343_3's.

## Architecture

```text
 file_claims.cached_scan        one per checkout, every 15-20 s
        |                       (shared snapshot + lock, unchanged)
 OverlapService                 lib/claims_overlap.py, the only implementation
        |
        +-- status server ------ "overlaps" in snapshot/delta ---> 90 minimonitors
        |                  \---- "overlap_detail" on O ----------> the one that asked
        |
        +-- a minimonitor's own client, only while no capable server covers it
```

### Overlap rules

This is the complete calculation contract. `claims_overlap.py` is the only code that applies it.

- **State** comes from the scan's `TASK:` verdict. `overlap` gives a level and `clear` gives clear. Everything else is unknown: any other verdict, a task the scan does not list, a scan that is not `SCAN:ok`, and a result that is not current.
- **Current** means `0 <= now - generated < 30` seconds.
- **What counts:** only `PAIR:` lines marked `approved` that name the task. `proposed` pairs never raise a level; they appear only in the detail view. A path shared with several peers counts once.
- **Level** is the number of distinct shared paths over all peers:

  | Level | Shared paths |
  |---|---|
  | `low` | 1 file |
  | `medium` | 2 or 3, or any shared directory |
  | `high` | 4 or more |

  A shared directory counts as one path and gives at least `medium`.
- **Named peer:** the one sharing the most distinct paths with this task. A tie goes to the lowest task ID, compared as numbers (parent, then child), so it does not flicker.
- **`more`** is the number of other peers with at least one approved shared path.
- **An `overlap` verdict without a matching approved pair** is contradictory and gives unknown.
- **The thresholds are measured.** Over 90 days of commits, among tasks that landed within 6 h of another task and shared a file with it, 33% shared 1 file, 37% shared 2 or 3, and 30% shared 4 or more.

### Compared with the frozen-agent badges

| Point | Badges | Overlaps |
|---|---|---|
| Runs | After each tick's commit | On its own 1 s timer, because a scan has its own 15 s rhythm |
| Attached to | A pane record | A project root and task ID, in one top-level member. One entry serves every pane and survives a pane change |
| Stale results | Undated, so the server must erase them before a new first subscriber | Each result carries its scan time, so it expires by itself after a pause, restart or hang. No erase step is needed |

**Trade-offs**

- A new dependency: if the server is up but its scans fail, every card shows `?`. Clients do not scan for themselves then, because 90 of them would repeat the same failure.
- A running server keeps its old code. Until `ait monitor --restart-server`, new minimonitors use the local fallback, which works but costs more.
- The mark can appear one server tick later than with a direct read, about 3 s.

### Corrections from the 2026-12-24 code check

The approach is unchanged. These points were missing or unclear:

| Point | Rule |
|---|---|
| Slow ticks | Results travel with a tick, but a project may set `refresh_seconds` up to 60 and results expire at 30 s. When the tick interval is above 5 s, the overlap loop publishes a finished scan as its own generation, built from the last adopted frame and never from live producer state |
| Scan lock | `run_bounded` waits only for the leader it started. Measured: with a child that ignores TERM it returned while the group was still alive in 12 of 12 runs, for up to 21 ms. The overlap service confirms that the group is gone before it releases the lock |
| Lost demand | Work is never queued behind the two workers, so nothing can start after the last interested subscriber left |
| Change of owner | Losing demand keeps results; a server taking over discards them. These are two calls, `pause()` and `reset()`, and `reset()` also discards what a running scan delivers later |
| Which result is newer | Any `SCAN:ok` or `SCAN:degraded` that `cached_scan` returns replaces the held one. Timestamps are not compared, because the clock may have been set back |
| Who receives the map | Every subscriber, like `options`. `subscribe.overlaps` only creates demand. This keeps the one shared encoding for full-view clients and lets a recording hold overlaps |
| Projects a local fallback scans | Those `overlap_for()` was asked about in the last 90 s. No second definition of "live agent" |
| Unknown level | `overlap_for()` returns `None` (unknown) for it, so no caller has to check |
| In-flight work | t2584_3 plans to edit `monitor_shared.py`. This task adds one parameter there. Check `git status` just before that edit and commit only this task's lines |

## Files to change

- `.aitask-scripts/lib/claims_overlap.py` (new)
- `.aitask-scripts/lib/bounded_run.py`
- `.aitask-scripts/lib/file_claims.py`
- `.aitask-scripts/monitor/status_protocol.py`
- `.aitask-scripts/monitor/status_server.py`
- `.aitask-scripts/monitor/status_client.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `tests/test_claims_overlap.py` (new)
- `tests/test_monitor_overlaps.py` (new)
- `tests/test_file_claims.py`
- `tests/test_bounded_run.py`
- `tests/test_monitor_status_protocol.py`
- `tests/test_monitor_client_surface.py`
- `tests/lib/monitor_status_scenarios.py`
- `tests/fixtures/monitor_status/basic.jsonl`
- `aidocs/benchmarks/monitor_cpu/overlap_load.py` (new)
- `aidocs/benchmarks/monitor_cpu/results_overlaps.md` (new)
- `aidocs/benchmarks/monitor_cpu/README.md`
- `aidocs/framework/monitor_status_protocol.md`
- `aidocs/framework/file_claims.md`

## Implementation

1. **Computation, `claims_overlap.py`.** No Textual or monitor import.
   - `parse(lines)` turns one scan into tasks and pairs. `summarize()` gives each task its level, the peer with the most shared files and the number of other peers. `detail(task)` gives the full lists. All rules are in "Overlap rules" above. Counts always use the full lists, never a shortened one.
   - `is_current(generated, now)` is the single expiry check.
   - Types for t1343_3: `Overlap(level, peer, more)`, with level `clear`, `low`, `medium` or `high`. Unknown is `None`.
   - `file_claims` is imported inside the worker functions, never at module level, so a client of a capable server does not load it.
   - A task ID that is not a plain task ID, or a line that does not parse, makes the whole scan unknown. A directory is a path that ends in `/`, as the scan prints it. Paths are decoded with `parallel_admission_vocab.decode_path`.

2. **Scheduling, `OverlapService`, same module.**
   - `set_roots(roots)` names the active project roots and `tick()` starts what is due. Neither waits.
   - **Checkout lookup:** once per project root, kept until the root is no longer active or its checkout is gone. A failed lookup waits 60 s. Several roots with one checkout share one scan.
   - **Scan:** when a checkout's result is 15 s old, call `cached_scan(checkout, max_age=15, wait=0)` in a thread. If another server already refreshed the file, this only reads it. The returned lines are parsed once, so there is no separate file watching.
   - **Retry:** after 3 s if another process holds the lock, after 10 s if the scan failed. `cached_scan` tells them apart by its reason: `snapshot_expired` means the lock was held. An expired answer never replaces the held result, which stays until it expires. Any completed scan replaces it, a degraded one included.
   - **Clocks:** the age of a result uses the wall clock, and retry waits use the monotonic clock. A result dated in the future is due at once.
   - **Limits:** one scan per checkout and two per process, on a separate thread pool so scans never use the threads that status work needs.
   - **New arguments:** `run_bounded(..., grace=None)`, last in the signature. `cached_scan`, `_refresh` and `resolve_root` get `cancelled=None, grace=None`, and `resolve_root` also `timeout=None`. A cancelled scan publishes nothing and answers with the expired form, reason `cancelled`. A cancelled lookup raises the existing `no_main_root` refusal.
   - **Threads and demand:** its own `ThreadPoolExecutor` with two workers.
     - `tick()` submits a job only when a worker is free, the longest overdue checkout first. Work that does not fit is not queued: it stays "due" and is looked at again on the next tick, which runs only while there is demand.
     - `pause()` is synchronous. The server calls it when the last interested subscriber leaves (`_drop`) or resubscribes with `overlaps: false`. Each job checks for a pause and for cancellation right before it starts a process.
     - A job skipped by a pause clears its "running" mark and leaves the checkout due, with no retry delay. When demand returns, the next `tick()` resumes. The "running" mark prevents a second scan of the same checkout.
     - A process already running at the pause may finish, at most two and within the scan limit. Its result is kept and expires by its own date.
     - `reset()` is for a change of owner: a client calls it when `job_runner` stops answering `local`. It pauses, drops all results, lookups and retry times, and raises an epoch, as `FrozenSitrepPass` does.
     - Each job carries the epoch it was submitted under. `tick()` collects finished jobs on the caller's thread before it submits new ones, so a reset cannot fall between the epoch check and the store. A job from an earlier epoch only frees its worker and its "running" mark; its result, lookup or failure is discarded.
     - Such a scan still updates the shared snapshot file. That is correct: the lock makes the file the newest scan for everyone, and a later local period reads it under the normal age limit.
   - **Stopping:** `ait monitor --restart-server` allows 5 s for exit. Today a cancelled scan may use all 5 s for its cleanup, and `resolve_root` runs up to 10 s with no way to cancel it. The overlap service therefore uses its own limits:

     | Step | Overlap service | Other callers |
     |---|---|---|
     | Checkout lookup | 3 s, can be cancelled | 10 s, unchanged |
     | Scan | 8 s, can be cancelled | 8 s, unchanged |
     | Cleanup after a cancel or timeout: TERM, then KILL for the whole process group | 1 s | 5 s, unchanged |
     | Confirming that the scan's group is gone | At most 0.5 s | Not done, unchanged |
     | `close()` in total | At most 2 s | - |

     - With the new arguments, `resolve_root` runs through `run_bounded`, so its Bash and Git processes are one group that can be stopped. Without them it runs exactly as today.
     - The server cancels the service as the first step of its exit, so the cleanup runs alongside the rest of the shutdown and leaves about 3 s of margin.
     - **Lock order.** After a cancelled or timed-out scan, `cached_scan` with the new arguments polls the process group (its ID comes from `on_start`) and releases the lock only once the group is gone.
       - Not confirmed within 0.5 s: `cached_scan` returns in time but keeps the lock descriptor open in a small module list. Until the group is gone, other scanners of that checkout see the lock held, and cards show `?`.
       - **Releasing it needs no further scan.** Keeping a descriptor starts one daemon thread in `file_claims`, if none is running. It checks the groups every 0.25 s, closes each descriptor whose group is gone, and ends when the list is empty. Adding an entry and deciding to end happen under one mutex, so no entry is left without a thread. The lock is therefore released even if the service was paused, reset or closed.
       - **Known limit:** if the thread cannot be started, for example because the system is out of threads, the entry stays and only the next `cached_scan` call tries again. A client that never scans again then keeps that checkout locked until it exits, and its cards show `?` everywhere. This needs two rare failures together, so there is no further recovery.
       - **Making it visible:** `cached_scan` then answers with reason `lock_cleanup_failed` instead of `cancelled` or `refresh_timeout`. The service logs it from the job itself, so a pause or reset cannot hide it, through the existing `_log` of the server or the `log` callback of the client (handed over to its event loop). `file_claims` prints nothing, because it also runs inside the TUIs. The message names the checkout and the process ID to end. A client's message is visible only in the Textual developer console.
       - `close()` does not wait for this thread, and a daemon thread does not delay process exit.
       - The one exception is process exit, where the kernel closes the descriptor. A restart is therefore never delayed by it.
       - After a normal exit the group is not checked, because `git status` may have started a long-lived `fsmonitor` daemon in it.
       - `kill_process_group` is not changed. `bounded_run` gains only `grace` and a small `wait_group_gone(pgid, timeout)` helper.
     - A cancelled service starts nothing more. A job already handed to a worker checks for cancellation before it starts a process.
     - Limit: a process stuck inside the kernel, for example on a dead network drive, cannot be killed by anyone. A restart then reports `still_running`, as it does today.

3. **Protocol, additive only; `proto` stays 1.**

   | Addition | Content |
   |---|---|
   | `subscribe.overlaps` (bool) | This client wants overlap results. Only minimonitors send it |
   | `overlaps` in `snapshot` and `delta` | Project root → `{generated, tasks}`, task ID → `{level, peer, more}`. `peer` and `more` are left out for `clear`. Tasks with an unknown state are left out of `tasks` |
   | `overlap_detail {root, task}` | On-demand request. The answer repeats the root and task and holds `generated`, the verdict, its reason, the phase, and one entry per peer and state (`approved` or `proposed`) with the peer's phase, at most 200 paths and the full `total`. A path too long for the wire is left out and still counted |
   | `overlap` in `welcome.server.jobs` | Says this server computes overlaps. Its identity is the rule version, `claims-1`, and changes when the levels or rules change |

   - Twenty overlapping tasks take about 1.1 KB, sent only when a new scan arrives: about 70 bytes per second per subscriber.
   - `level` is an open string. A client shows a value it does not know as `?`.
   - **Replacement rules.** The codec reads a member missing from a delta as "unchanged", so nothing may be invalidated by leaving the member out:

     | On the wire | Meaning |
     |---|---|
     | Delta without `overlaps` | Unchanged. The held results stay and expire by their own date |
     | `overlaps` present | Replaces the whole map. A project or task not in it is unknown from now on |
     | Project with empty `tasks` | Its newest scan proved nothing, for example a degraded one |
     | `overlaps: {}` | No result for any project |
     | Snapshot without `overlaps` | No results. Older ones are dropped |

     A server that runs the job always puts the map in its frame, empty if need be. A cleared state is therefore a real change that the encoder sends.
   - **Too large a frame:** drop `options` first, as today. If it is still too large, send `overlaps: {}`, never omit it. That turns cards to `?` instead of leaving an old "clear". The next frame that fits sends the full map again. If even `{}` does not fit, the tick fails as today and held results expire.

4. **Server.**
   - A separate 1 s loop drives the service only while a subscriber that asked for overlaps is connected. `ait monitor`, applink and older clients cause no scans.
   - The job is off by default in `StatusServer` (`overlap_job=False`), like the maintenance job. Only `serve` turns it on, so existing tests start no scan.
   - The connection's demand flag is set by `subscribe`, kept by a resubscribe without the member, and cleared in `_drop`.
   - **Publishing between slow ticks:** when the tick interval is above 5 s and a result changed, the loop takes the producer lock and publishes a generation of its own.
     - It starts from `self._encoder.frame()`, the last adopted generation, and replaces only `overlaps`, as `_scrub_verdicts` does for the badges. It must not call `_commit()`: `_tick_locked` stores the new session map before the capture, so after a failed or superseded capture `_commit()` would pair the new projects with the old panes.
     - The delta therefore holds `overlaps` only. If the frame is too large, it sends `overlaps: {}` and leaves `options` alone. If that does not fit either, nothing is published.
     - It does nothing before the first adopted tick and does not postpone the next full tick.
     - The adopt-and-broadcast half of `_commit` becomes a shared helper used by both.
   - Active roots are the projects of live agent windows that name a task, read from the same adopted frame, so panes and projects always belong together. Parked and frozen panes do not count.
   - The tick copies the latest finished results into its frame. It never waits for a scan, and scans never hold the producer lock.
   - `overlap_detail` is answered from memory. A root the server does not already hold gets `not_found`; a path from a client is never opened. A known root whose scan does not list the task answers with verdict `unknown` and reason `not_listed`.

5. **Client, `MonitorClient`.**
   - New option `overlaps=False` on `MonitorClient` and `build_monitor_client`. **No app passes it in this task**; t1343_3 turns it on for the minimonitor. Until then nothing scans in real use. Without it `overlap_for` answers `None`.
   - `overlap_detail` returns `(status, detail)` with status `ok`, `recording` or `unavailable`.
   - Add the three names below to `READ_SURFACE_NAMES`.
   - `overlap_for(root, task_id)`, `overlap_detail(root, task_id)` and `project_root_of(session)` work the same in every mode. The caller names the project whose title it shows, so a result can never come from another one. An unknown session has no project; there is no fallback to the client's own.
   - `overlap_detail` drops an answer whose root or task is not the one it asked for.
   - Every read checks the 30 s limit against the clock. This needs no file access and works when the server has stopped responding.
   - **Who computes** is decided only by the existing `job_runner("overlap", "claims-1")`, never by checking the job list directly:

     | Answer | When | The client |
     |---|---|---|
     | `server` | Connected to a server with this job and rule version | Reads the stream |
     | `local` | No server, server lost, or a server without this job or rule version | Runs its own service |
     | `none` | A replay, or the first connection is still pending | Starts nothing and shows `?` where there is no data |

   - **Capable server (`server`):** the client starts no scan, lookup, file check or parse, and does not import `file_claims`.
   - **Replay (`none`):** only recorded results are shown, judged by the recording's own time. A recording without them shows `?`. The detail view sends no request and says that details are not part of a recording.
   - **Which projects:** `overlap_for()` notes the project it was asked about. The local service scans those asked about in the last 90 s, longer than the slowest refresh of 60 s.
   - **Local (`local`, which includes `AITASKS_MONITOR_SERVER=0` and `--interval`):** it runs its own `OverlapService`. Only here is the refresh age random, 15 to 25 s, so that many clients do not start together.
   - **Lost server:** wait a random 5 to 10 s before starting the local service. A normal restart is over by then, so 90 clients do not all begin lookups. The last results from the server stay visible meanwhile and still expire at 30 s. A local result for a project, including an empty one, replaces the held one.
   - **Reconnect:** when a capable server takes over, the client calls `reset()`, drops the held results and cancels a delayed start that is still waiting. A local scan that finishes afterwards changes nothing. While a capable server covers the client, its stream is the only source. After a server restart cards may show `?` for a few seconds until its first result.

6. **Docs.** `monitor_status_protocol.md`: the member tables (pinned by `test_monitor_status_protocol.py`), the shared jobs section (`overlap` is a second job, with a fixed identity), a new "Overlaps" section with the replacement rules, "Exit", the Python client's reads, and the server contract. `file_claims.md`: the new optional arguments, how long the scan lock can be kept after a killed scan, the known limit when the releasing thread cannot start and its reason `lock_cleanup_failed`, and who reads the snapshot now. A Go server that does not list `overlap` leaves the work to its clients.

### Post-phase (risk mitigations)

1. [measure_scan_load] **Load measurement**, with `aidocs/benchmarks/monitor_cpu/overlap_load.py`, results in `results_overlaps.md`: a real server on an isolated tmux server and scratch projects, with 1, 30 and 90 subscribers, overlaps off and on, 3 minutes each. The script runs the real `StatusServer` with a real `TmuxMonitor` in its own process and wraps the tick, scan, parse and lookup calls to count and time them. It uses the socket guard and scratch environment of `bench.py`. The fallback row runs 90 `OverlapService` instances in one process. Add both files to `README.md`.

   **Fixture, the same for every run.** `bench.build_template` alone has no locks branch and no declarations, so every scan would be `SCAN:degraded` and the numbers would describe empty results. On top of it the script adds:
   - an empty local `aitask-locks` branch in the scratch project;
   - 20 `Implementing` tasks with a current `updated_at` and IDs outside the template's range, in ten pairs. The two plans of a pair list one shared path, recorded with `file_claims.declare(root, tid, approved=True)`, as `ScanTests.approved` in `tests/test_file_claims.py` does.

   **Accepting a run.** With overlaps on, measurement starts only when the scan reads `SCAN:ok` and every subscriber holds the 20 expected results (level `low`, the right peer, `more` 0). A map received during the run that differs, or a scan that is not `SCAN:ok`, makes the run invalid. The fallback row checks its 90 services the same way.

   **Scope.** This matches the plan's 20-task bandwidth estimate. Dense overlap patterns are not measured, and the results file says so. The agent windows are the existing `fakeagent.sh` panes. No workload generator and no new benchmark framework.

| Measured | Must hold |
|---|---|
| Scans, parses and checkout lookups | The same at 1, 30 and 90 subscribers. One scan per checkout every 15 to 20 s, one lookup per project |
| Status refresh time, median and 95th percentile | 95th percentile at most 10 ms higher with overlaps on |
| Server CPU, including scan processes, and memory | Reported. Overlap cost must not grow with subscribers, except for sending |
| Bytes sent per subscriber | Reported against the 70 bytes per second estimate |
| 90 clients without a server | Reported: scans and lookups for the fallback |

If a limit is missed, stop and show the numbers before t1343_3 starts.

## Verification

- **Computation:** every line of "Overlap rules": 1, 2, 3 and 4 files, a directory alone, a path shared with two peers, proposed pairs ignored, ties between IDs such as 99 and 1343_2, `more`, a contradictory verdict, degraded and malformed scans.
- **Replacement:** clear to unknown and overlap to unknown, each through a degraded scan, a removed project, a task that left the scan, and a frame that is too large, checked in the client's state after the delta. An unchanged delta keeps the result. The full map returns once a frame fits.
- **Detail limit:** 200 paths are complete; 201 return 200 with `total` 201, and the level still counts all of them.
- **Isolation:** two projects with the same task ID; a session that moves to another project shows `?` until that project's result arrives.
- **Time:** results expire at 30 s with a stopped server, a paused server, a held lock and a clock set back.
- **Compatibility:** old client with new server, new client with old server, unknown level, different rule version.
- **Lock order:** a scan whose leader exits on TERM while its child ignores it, cancelled and timed out. An observer that keeps trying the lock never gets it while the group exists. With the group probe held at "alive": `cached_scan` still returns within its limit, and the lock stays refused. Once the group is gone, **another process** gets the lock with no further `cached_scan` call in the first one. This is checked for a fallback client after a server took over, and for a server whose last interested subscriber left. The releasing thread ends when nothing is kept, a second descriptor kept later starts a new one, a failed thread start gives `lock_cleanup_failed` and one log line even after a reset, and neither `close()` nor process exit waits for it. Callers without the new arguments behave as before.
- **Demand:** five projects, two workers held by a blocking scan, and an ordinary subscriber that keeps the server alive. The last interested subscriber leaves, then the two scans are released: exactly two scans ever started. When an interested subscriber returns, all five projects get results, each scanned once. Also a pause that lands between submitting a job and starting its process, and a last subscriber that withdraws its request without disconnecting.
- **Publishing between ticks:** the session map changes, the next capture fails (and, in a second case, is superseded), then a scan finishes. The delta holds only `overlaps`, sessions and panes stay as last adopted, and the project that was never adopted is not scanned. The full tick is not postponed.
- **Slow tick:** with a tick interval of 60 s, a finished scan reaches the client within about 2 s, and no extra generation is sent when the interval is 3 s.
- **Off by default:** a client built without `overlaps` creates no demand, starts no local service and gets `None`.
- **Late local result:** a local scan is held, a capable server connects and sends a different result, the scan is released, and the server is lost before the first result would expire. The client shows the server's result, then the next local one, and never the late one. The same with a held checkout lookup and with a scan that fails late. In contrast, a result that finishes during an ordinary `pause()` is kept.
- **Transitions:** local to shared, shared to local, restart within 5 s, restart during a scan. No wrong peer appears, no process is left behind, and the server exits within its 5 s limit.
- **Exit in time:** restart a real server with `ait monitor --restart-server` in three cases: a checkout lookup that hangs, a scan whose child ignores TERM, and both at once. Each time the old server is gone within 5 s, `close()` takes at most 2 s, no process of either group is left, and the scan lock stays held until its group is gone. A minimonitor in fallback mode quits within the same 2 s.
  The hang comes from stub `bash` and `git` programs first in the scratch server's `PATH`, so the product code needs no test hook. The tests use the scratch `TMUX_TMPDIR`, `XDG_RUNTIME_DIR` and `HOME` of `tests/test_monitor_status_server_live.py`.
- **Unchanged defaults:** `run_bounded`, `cached_scan` and `resolve_root` keep their time limits and results for every caller that does not pass the new arguments (`tests/test_bounded_run.py`, `tests/test_file_claims.py`).
- **Idle:** no scan without an interested subscriber, including when only `ait monitor` is connected.
- **Replay:** an old recording without `overlaps` and without a job list, and one with them. Neither starts a lookup, a scan, a local service or a live detail request, also after the replay ends or disconnects. The same holds while the first connection is pending.
- **Shared mode:** a minimonitor client makes zero calls to `resolve_root`, `cached_scan` and the parser.
- Each guard test is also run against code with the guard removed, to show that it can fail.
- `bash tests/run_all_python_tests.sh`.
- Finish with task-workflow **Step 9 (Post-Implementation)**.

## Risk

### Code-health risk: medium
- The status server, codec and client serve every monitor and applink. Changes are additive, the overlap job is off unless `serve` enables it, and existing protocol tests must pass unchanged except for schema tables · severity: medium · → mitigation: none
- `bounded_run.py` and `resolve_root` have other callers. New arguments are optional and the defaults are tested · severity: low · → mitigation: none
- A scan could delay status updates or the server's exit. It has its own threads, never holds the producer lock, and stops within 2 s of the 5 s allowed for exit. The load measurement is a required step · severity: medium · → mitigation: inline post-phase measure_scan_load

### Goal-achievement risk: low
- None identified.

### Left alone, reported as separate defects in Step 8b
- A partial `refresh` calls `_commit()` too, so after a failed tick it can already publish the new session map with the old panes.
- `ait claims scan --max-age` and every other `run_bounded` caller still return before a killed group is gone.

### Planned mitigations
- timing: post-phase | name: measure_scan_load | type: performance | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: overlap work growing with subscribers or slowing status updates | desc: load measurement at 1, 30 and 90 subscribers with overlaps off and on
