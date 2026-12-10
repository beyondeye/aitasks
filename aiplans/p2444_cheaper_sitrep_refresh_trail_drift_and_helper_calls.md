---
Task: t2444_cheaper_sitrep_refresh_trail_drift_and_helper_calls.md
Base branch: main
plan_verified: []
Output branch: main
---

# t2444: Close with measurement, no code change

## Context

t2444 asked for the sitrep refresh to be made cheaper: the trail drift subprocesses and the many short helper launches. Its "Verify first" section says to re-measure after t2443 lands. If the whole pass is under about 0.1 cores averaged over the interval, the task closes with the measurement and no code change.

t2443 landed in 8f433bc3e. The refresh now runs inside `lib/maintenance_pass.py`, once per root per 600 s per tmux server. The user chose **"Close with measurement"** after seeing the figures below. All of them were measured read-only on the live host on 2026-12-09.

### Complete scheduled pass (22:35–22:48 window, pass pid 872659)

The pass served all 5 roots (`aitasks`, `aitasks_go`, `animeless`, `thinking_app`, `thinking_backend`), and `harvest all` ran. Its wall time was 57.3 s.

- **Whole pass: 54.8 CPU-s, i.e. 0.091 cores over the 600 s interval.** This is under the 0.1 threshold, and close to it. The figure is the pass process's own CPU plus its reaped children, from first to last sighting.
- **Pass steps.** Each figure is the deadline wrapper's total:

  | Step | CPU-s |
  |---|---|
  | `agent_freeze.py reconcile` | 4.2 |
  | `harvest all` | 6.9 |
  | crash checks, all roots together | 2.0 + 0.4 + 0.4 + 0.8 + 0.7 |
  | refresh `aitasks` | **24.5** |
  | refresh `aitasks_go` | 4.7 |
  | refresh `animeless` | 0.7 |
  | refresh `thinking_app` | 4.7 |
  | refresh `thinking_backend` | 3.5 |
  | sessions purge | 0.1 |

- **Drift inside the `aitasks` refresh: 12 `trail_gather.py drift` calls, 15.7 CPU-s** (about 1.3 each, 64% of that refresh, 29% of the pass). 5 calls come from the item worker (`art:` handles) and 7 from the direction worker (trail files). Other roots made 2–3 item-worker drift calls each.
- **Nested helper launches in the pass:** 167 `agent_sessions.sh show` (0.16 CPU-s in total), 44 `sitrep_harvest.py plan` (1.9), 26 `artifact get` for `aitasks` (1.0). The interpreter-startup churn the task described is small at one pass per interval.
- **Per-handle samples (standalone, not per run):** one drift call per distinct handle in `.aitask-sitrep/todo.md`. The 5 resolvable trails cost 1.2–2.1 CPU-s each; the 7 unresolved trails cost 0.08 each.

### What is not this task

- **Empty client passes:** about 2,060 `maintenance_pass.py run --runner client` processes in 780 s, each lasting about 6 s (median) and serving nothing. They used 65.5 CPU-s, **0.084 cores**. That is almost as much as the real pass. The 30 s sample showed 31 parent minimonitors, each launching about every 7.5 s. `maintenance_pass.schedule("2d0b888256e321e6")` returned a correct `due_at` about 7 min ahead with no sweep pending. The minimonitors were started at 13:02, before the t2443 commit at 18:08. The cause is unknown. This goes to a follow-up (step 2).
- **Older framework copies:** monitors of the other four projects still run the whole sequence per monitor, about 2.77 cores in the earlier 720 s window. That includes `aitasks`-root refreshes at about 13 CPU-s each. Upgrading those copies removes it, and t2482 covers ownership ordering.

## Steps

1. **Record the measurement durably.** Write `aidocs/benchmarks/monitor_cpu/results_t2444.md`, in the same style as `results_t2443.md`. It contains:
   - conditions: date, window, about 79 minimonitors, 2 monitors and 2 status servers, load about 9–13, the other projects on older copies, minimonitors started at 13:02;
   - the complete-pass table above, with roots served, `harvest all` cost, the drift per-run breakdown by worker, and the nested helper counts;
   - the verdict against the 0.1-core threshold: 0.091, so no code change. Say that the margin is small, and that the drift calls in the `aitasks` refresh (15.7 CPU-s per pass) are the first thing to cut if the pass grows: more roots, more trails, or more directions;
   - the per-handle samples, labelled as standalone samples;
   - the method: the two inline `/proc` pollers, reproduced verbatim because their output is not kept, with their limits. Sampling is every 50–100 ms, so very short processes can be missed. A wrapper's total contains its helper's total once the helper is reaped, so the wrapper rows are the ones to sum, not both;
   - a short section on the empty-pass launches and the earlier `maint_children.py 720` window (0.19 cores of passes then), pointing at the follow-up task.

   Add one line to `aidocs/benchmarks/monitor_cpu/README.md` next to the `results_t2437.md` pointer, listing `results_t2443.md` and `results_t2444.md`.

2. **Hand the empty-pass finding to its owner.**
   - Create a bug task (`aitask_create.sh --batch`, labels `[monitor, minimonitor, performance]`, anchor 2034), titled roughly "Minimonitors start a full maintenance pass every ~7 s". Its body:
     - the evidence above: counts, argv shape, `schedule()` output, process start times versus the commit;
     - **record before changing anything**, for each launching minimonitor: which checkout it runs, its process start time, its runner kind, and the claim state (`maintenance_pass.py status`, the marks/sessions/harvest records, the root records);
     - **the cause stays provisional.** A respawn changes several things at once: it loads current code, resets client state (`_last_start`, `_not_before`, the cached tmux key), and may change which process serves maintenance. So "launches stop after a respawn" does not by itself show that pre-commit code was the cause. Distinguishing the causes needs one of:
       - comparing the running code with HEAD, by checking which `MaintenanceDriver` the process loaded, e.g. with `py-spy dump`;
       - reproducing the storm on an isolated socket with HEAD code;
       - after a respawn, recording the same state again and confirming that the runner and claim owner match what they were before;
     - otherwise, trace `MaintenanceDriver._tick` (`monitor/maintenance.py`), where a `started` result re-arms `_not_before` to +5 s, against what each minimonitor's `schedule()` returns.
   - Send an `./ait note` to t2481 (the manual verification of t2443), `--from 2444`. Its last checklist item, under 0.2 cores, would currently include about 0.08–0.19 cores of empty pass launches. Point it at the new task. This note is advisory.

3. **No change** under `.aitask-scripts/`. The task's constraints (drift verdict texts, the hash/verdict rule, never serving an unreadable cache) are kept trivially.

4. **Step 9 (Post-Implementation):** commit the results doc and README with `documentation: Record sitrep refresh CPU after t2443; no code change (t2444)`. Archive t2444 through the normal Step 9 flow.

## Verification

- `ls` the targets of the new doc's relative links (`results_t2443.md`, `maint_children.py`, `README.md`).
- No code changes, so no tests are needed.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
