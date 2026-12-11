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

## Post-Review Changes

### Change Request 1 (2026-12-11 11:40)
- **Requested by user:** four tracer concerns: the whole-pass figure missed CPU reaped after the last sighting; a pass counted as working when any child appeared; the matcher used a fixed `/Work/aitasks/` path and no tmux-key scope; a launcher that execs into a pass stayed mislabeled.
- **Changes made:** `pass_trace.py` reads a pass's totals from its zombie (`exit=final`), otherwise flags a lower bound plus an unreaped-children estimate; a pass counts as working only on recognized maintenance steps ("no work observed (complete)" / "partial observation"); `--checkout` (realpath) and `--tmux-key`, with counts per key; command lines are re-read for young, renamed and tracked processes. Each fix was checked against a simulated case. A third live window (C, 2026-12-11 11:52–12:04) was traced with the fixed tool: the pass was over 0.1 cores. The user chose "Close; spawn crash-check task", and the doc now records all three windows and a Scope decision. Follow-up t2492 was created, t2491's references were updated, and a note was sent to t2481.
- **Files affected:** `aidocs/benchmarks/monitor_cpu/pass_trace.py`, `results_t2444.md`, `README.md`
- **Concern resolutions:** all four fixed in `pass_trace.py`; the doc's "whole-pass figures are not lower bounds" claim was removed (Method).

### Change Request 2 (2026-12-11 12:20)
- **Requested by user:** don't claim A was under 60 CPU-s or that the refresh did not grow; report lifetime CPU, not the first-to-last delta; classify "running" by final-scan presence, not elapsed time; make the Method command runnable; resolve relative script arguments.
- **Changes made:** the intro and Scope decision were qualified (A sampled with no upper bound, B 47.6–53.3, C at least 99.2); `cpu` is now the lifetime counter, with `in_window` and `seen_after`; the exit state uses the final scan; relative script paths are resolved via `/proc/<pid>/cwd`; the Method command is runnable, with filters described in prose. t2492 was qualified, and a correction note was sent to t2481.
- **Files affected:** `pass_trace.py`, `results_t2444.md`, `README.md`
- **Concern resolutions:** all five fixed (the relative-path one inline rather than as a follow-up).

### Change Request 3 (2026-12-11 12:30)
- **Requested by user:** subtracting one lower bound from another bounds nothing; the refresh comparison is inconclusive; reject non-finite durations.
- **Changes made:** the drift savings are framed as scenarios on the measured figures, and the refresh comparison is stated as inconclusive; the CLI rejects nan, inf and values ≤ 0. t2492 was reworded.
- **Files affected:** `results_t2444.md`, `pass_trace.py`
- **Concern resolutions:** both fixed.

### Change Request 4 (2026-12-11 12:35)
- **Requested by user:** the 87 CPU-s scenario assumes every direction-worker call could be avoided; their overlap with the item worker's trails was not measured.
- **Changes made:** the assumption is stated in the doc and in t2492.
- **Files affected:** `results_t2444.md`
- **Concern resolutions:** fixed.

## Final Implementation Notes
- **Actual work done:** No change under `.aitask-scripts/`. Three complete maintenance passes were measured live:
  - A: 54.8 CPU-s, sampled, no upper bound;
  - B: 47.6–53.3 CPU-s, 0.079–0.089 cores;
  - C: at least 99.2 CPU-s, at least 0.165 cores, during a crash-recovery batch at load 41–43, with four roots.

  The results are in `aidocs/benchmarks/monitor_cpu/results_t2444.md`, and `README.md` has pointers. The tracer was saved as `aidocs/benchmarks/monitor_cpu/pass_trace.py`. The bug task t2491 (passes with no observed work, window A only), the performance task t2492 (crash-check, `harvest all` and reconcile cost in recovery batches) and three advisory notes to t2481 were created or sent.
- **Deviations from plan:**
  - The tracer was saved as a script rather than pasted into the doc.
  - Window B was added at the user's request ("redo the benchmark now"), and window C during review.
  - The verdict changed from "under the threshold" to a user scope decision, because window C was over it. The excess was handed to t2492, since a drift change would not bring C under the cutoff on the measured figures.
  - The code commit uses the task's `issue_type` (`performance:`), not the `documentation:` prefix the plan named; the commit convention requires the frontmatter type.
- **Issues encountered:**
  - `/usr/bin/time` was absent; `getrusage` was used instead.
  - Over successive review rounds the tracer's figures were found to be lower bounds in several ways: CPU reaped after the last sighting, CPU before the first sighting, timing-based exit classification, exec relabeling and path matching. Each was fixed and checked with a simulated case. The doc states every published figure's bound.
- **Key decisions:**
  - The user chose to close t2444 without a code change and to spawn t2492, because the refresh was not where window C's excess came from.
  - The `depth` doc-review finding was left as it is: aidocs contributor pages carry no `depth`, 220 of 221.
- **Documentation review:**
  - `aidocs/benchmarks/monitor_cpu/results_t2444.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. Unresolved finding: no `depth` field. Disposition: left as it is (aidocs pages carry none).
  - `aidocs/benchmarks/monitor_cpu/README.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok, with the same finding and disposition.
- **Upstream defects identified:** None
