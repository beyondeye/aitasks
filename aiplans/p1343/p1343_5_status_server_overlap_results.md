---
Task: t1343_5_status_server_overlap_results.md
Parent Task: aitasks/t1343_parallel_agent_file_conflict_advisory.md
Sibling Tasks: aitasks/t1343/t1343_3_minimonitor_overlap_mark.md, aitasks/t1343/t1343_4_manual_verification_parallel_agent_file_conflict_advisory.md
Archived Sibling Plans: aiplans/archived/p1343/p1343_1_claim_store_and_scan.md, aiplans/archived/p1343/p1343_2_plan_file_list_workflow.md
Base branch: main
Output branch: main
plan_verified: []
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
- `tests/test_monitor_status_protocol.py`
- `tests/test_monitor_client_surface.py`
- `tests/lib/monitor_status_scenarios.py`
- `tests/fixtures/monitor_status/basic.jsonl`
- `aidocs/benchmarks/monitor_cpu/overlap_load.py` (new)
- `aidocs/benchmarks/monitor_cpu/results_overlaps.md` (new)
- `aidocs/framework/monitor_status_protocol.md`
- `aidocs/framework/file_claims.md`

## Implementation

1. **Computation, `claims_overlap.py`.** No Textual or monitor import.
   - `parse(lines)` turns one scan into tasks and pairs. `summarize()` gives each task its level, the peer with the most shared files and the number of other peers. `detail(task)` gives the full lists. All rules are in "Overlap rules" above. Counts always use the full lists, never a shortened one.
   - `is_current(generated, now)` is the single expiry check.

2. **Scheduling, `OverlapService`, same module.**
   - `set_roots(roots)` names the active project roots and `tick()` starts what is due. Neither waits.
   - **Checkout lookup:** once per project root, kept until the root is no longer active or its checkout is gone. A failed lookup waits 60 s. Several roots with one checkout share one scan.
   - **Scan:** when a checkout's result is 15 s old, call `cached_scan(checkout, max_age=15, wait=0)` in a thread. If another server already refreshed the file, this only reads it. The returned lines are parsed once, so there is no separate file watching.
   - **Retry:** after 3 s if another process holds the lock, after 10 s if the scan failed. With no newer scan, the previous result stays until it expires. A newer scan always replaces it, a degraded one included.
   - **Limits:** one scan per checkout and two per process, on a separate thread pool so scans never use the threads that status work needs.
   - **Stopping:** `ait monitor --restart-server` allows 5 s for exit. Today a cancelled scan may use all 5 s for its cleanup, and `resolve_root` runs up to 10 s with no way to cancel it. The overlap service therefore uses its own limits:

     | Step | Overlap service | Other callers |
     |---|---|---|
     | Checkout lookup | 3 s, can be cancelled | 10 s, unchanged |
     | Scan | 8 s, can be cancelled | 8 s, unchanged |
     | Cleanup after a cancel or timeout: TERM, then KILL for the whole process group | 1 s | 5 s, unchanged |
     | `close()` in total | At most 2 s | - |

     - With the new arguments, `resolve_root` runs through `run_bounded`, so its Bash and Git processes are one group that can be stopped. Without them it runs exactly as today.
     - The server cancels the service as the first step of its exit, so the cleanup runs alongside the rest of the shutdown and leaves about 3 s of margin.
     - The lock is released only after the scan's process group is gone, because `run_bounded` returns only then.
     - A cancelled service starts nothing more, including work already queued on its threads.
     - Limit: a process stuck inside the kernel, for example on a dead network drive, cannot be killed by anyone. A restart then reports `still_running`, as it does today.

3. **Protocol, additive only; `proto` stays 1.**

   | Addition | Content |
   |---|---|
   | `subscribe.overlaps` (bool) | This client wants overlap results. Only minimonitors send it |
   | `overlaps` in `snapshot` and `delta` | Project root → `{generated, tasks}`, task ID → `{level, peer, more}`. Tasks with an unknown state are left out of `tasks` |
   | `overlap_detail {root, task}` | On-demand request. The answer holds the reason, peers, phases and paths, at most 200 paths per peer, each peer with its full `total`. It repeats the root and task it answers |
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
   - Active roots are the projects of live agent windows that name a task, taken from the last tick.
   - The tick copies the latest finished results into its frame. It never waits for a scan, and scans never hold the producer lock.
   - `overlap_detail` is answered from memory. A root the server does not already hold gets `not_found`; a path from a client is never opened.

5. **Client, `MonitorClient`.**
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
   - **Local (`local`, which includes `AITASKS_MONITOR_SERVER=0` and `--interval`):** it runs its own `OverlapService`. Only here is the refresh age random, 15 to 25 s, so that many clients do not start together.
   - **Lost server:** wait a random 5 to 10 s before starting the local service. A normal restart is over by then, so 90 clients do not all begin lookups. The last results from the server stay visible meanwhile and still expire at 30 s. A local result for a project, including an empty one, replaces the held one.
   - **Reconnect:** the local service stops scheduling at once, and held and local results are dropped. While a capable server covers the client, its stream is the only source. After a server restart cards may show `?` for a few seconds until its first result.

6. **Docs.** Update the protocol tables, the shared jobs section and the server contract. A Go server that does not list `overlap` leaves the work to its clients.

### Post-phase (risk mitigations)

1. [measure_scan_load] **Load measurement**, with `aidocs/benchmarks/monitor_cpu/overlap_load.py`, results in `results_overlaps.md`: a real server on an isolated tmux server and scratch projects, with 1, 30 and 90 subscribers, overlaps off and on, 3 minutes each.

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
- **Transitions:** local to shared, shared to local, restart within 5 s, restart during a scan. No wrong peer appears, no process is left behind, and the server exits within its 5 s limit.
- **Exit in time:** restart a real server with `ait monitor --restart-server` in three cases: a checkout lookup that hangs, a scan whose child ignores TERM, and both at once. Each time the old server is gone within 5 s, `close()` takes at most 2 s, no process of either group is left, and the scan lock stays held until its group is gone. A minimonitor in fallback mode quits within the same 2 s.
- **Unchanged defaults:** `run_bounded` and `resolve_root` keep their time limits for every caller that does not pass the new arguments.
- **Idle:** no scan without an interested subscriber, including when only `ait monitor` is connected.
- **Replay:** an old recording without `overlaps` and without a job list, and one with them. Neither starts a lookup, a scan, a local service or a live detail request, also after the replay ends or disconnects. The same holds while the first connection is pending.
- **Shared mode:** a minimonitor client makes zero calls to `resolve_root`, `cached_scan` and the parser.
- `bash tests/run_all_python_tests.sh`.
- Finish with task-workflow **Step 9 (Post-Implementation)**.

## Risk

### Code-health risk: medium
- The status server, codec and client serve every monitor and applink. Changes are additive, the overlap job is off unless `serve` enables it, and existing protocol tests must pass unchanged except for schema tables · severity: medium · → mitigation: none
- `bounded_run.py` and `resolve_root` have other callers. New arguments are optional and the defaults are tested · severity: low · → mitigation: none
- A scan could delay status updates or the server's exit. It has its own threads, never holds the producer lock, and stops within 2 s of the 5 s allowed for exit. The load measurement is a required step · severity: medium · → mitigation: inline post-phase measure_scan_load

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: measure_scan_load | type: performance | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: overlap work growing with subscribers or slowing status updates | desc: load measurement at 1, 30 and 90 subscribers with overlaps off and on
