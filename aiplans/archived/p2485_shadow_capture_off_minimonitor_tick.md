---
Task: t2485_shadow_capture_off_minimonitor_tick.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2485: stop the per-tick shadow capture and phase write in minimonitor

## Context

A minimonitor that follows an agent with a shadow pane runs
`aitask_shadow_capture.sh --deep` (about 16.7 ms CPU, 12+ processes) and one
tmux `if-shell … set-option` on every 3 s tick. Neither checks whether anything
changed. On the live host the captures were about 12.8% of a core over 23
shadows, while 0 of 154 consecutive captures of those panes differed.

Outcome: an idle shadow costs one capture per 30 s instead of one per 3 s, and
its phase option is written only when the phase changes.

## Expected saving

| Part | Now, 23 shadows | After, idle | Code |
|---|---|---|---|
| Deep capture | ~12.8% of a core | ~1.3% | one stored tuple, one signal helper |
| Phase stamp | ~1.0% | ~0.9%: a read replaces the write | one read and one comparison |

The capture is the whole CPU case. The phase change saves almost no CPU: one
tmux read costs 1.17 ms per launch (measured on the live host), about what the
write costs. It is included because the task asks to stop the per-tick write, it
is a few lines, and it needs no stored state. If you would rather not touch the
stamp at all, dropping that step costs nothing measurable.

## What runs per tick, and what changes

All in `_maybe_offer_concerns` (`.aitask-scripts/monitor/minimonitor_app.py:8157`).

| Work | Why it is there | After |
|---|---|---|
| Deep capture (`:8212`) | offer toast, stale banner, block parsing, review loop | only when the pane changed |
| Phase stamp (`:8211`) | the shadow reads its agent's phase from its own pane | read each tick, write on change |
| Freshness read, every other tick (`:8203`) | the shadow stamps when it last read the agent | unchanged |
| Banner refresh, review-loop service | a block goes stale while its text stays the same | unchanged: every tick, on the reused text |

## Design

**Change signal.** The status server already captures every shadow pane, and its
stream record carries `last_change`, width, height and history size.
`MonitorClient.published_shadow()` and `get_last_change_wall(<shadow id>)` return
them in-process. No server or protocol change.

The signal is **approximate**. The server compares the last 200 history lines
plus the visible pane; the deep capture reads 400. A change above the server's
window that keeps the number of rows moves nothing: a changed concern block
followed by 300 identical lines left geometry, history size and `last_change`
equal while the deep parse went from 0 concerns to 1. Such a change is found
when the stored text expires. That is acceptable for the tick because its text
only feeds the toast and the banner; nothing is sent or forwarded from it.

**Reuse rule.** The tick reuses the previous text only if:

1. the review loop is not armed, and the stream proves the shadow
   (`published_shadow` answers `present` with the same pane id). An armed loop,
   fallback mode, a stream gap or an unproven listing always captures;
2. the signal equals the one taken **before** the stored capture: same followed
   pane, same shadow pane, same width/height/history size, and `last_change`
   within 10 ms (it is recomputed per record and rounded to 1 ms);
3. the stored capture is younger than 30 s.

**Clearing.** The stored text is dropped before every capture and written again
only if that capture succeeded under a known signal. So an armed or fallback
tick, an unknown signal and a failed capture all leave nothing behind. The
"no shadow" branch, which also handles a failed lookup, drops it too. Without
this, an unarmed tick could store block A, an armed tick read block B directly,
and the next unarmed tick reuse A before the server caught up. The toast
remembers only the latest block, so it would announce A again after B.

The `c` picker drops it as well, right after each successful read of its own
(the normal one and the deeper retry). It writes the same banner and feedback
phase binding as the tick (`_record_banner_staleness`, `:8069`), so a tick that
reused A afterwards would overwrite what the picker just recorded for B.

Ticks do not overlap each other (`_maintenance_inflight`), but `c` can run while
a tick's capture is in flight. Each drop therefore raises a counter, and a tick
stores its text only if the counter has not moved since its capture began. That
tick may still paint its older text once, as today; the next one captures again.

`L` needs no drop: it writes nothing from its text to the banner, the toast or
the binding, and the first armed tick drops the stored text anyway.

**Phase stamp.** Each tick reads the option and writes through the existing
guarded helper only if the pane holds a different line. A failed read writes, as
today. A write that `if-shell` skipped, or a value someone else wrote, is
corrected on the next tick, as today.

**Unchanged.** The capture itself (`--deep`, same script), the phase stamp at
shadow launch (`spawn_shadow`), and the action-time reads: `c` and `L` call
`capture_shadow_text` directly and never read the stored text.

### What we give up

- When subscribed, a new concern block is noticed up to one server scan later
  (about 3 s), because the server must see the change first.
- A change the server cannot see, or a capture that hit a half-drawn frame, is
  corrected on the first tick after 30 s instead of after 3 s. Until then a new
  block is not announced, and the banner judges the old one. `c`, `L` and an
  armed loop see the new text at once.
- Fallback mode and armed loops keep the full per-tick capture cost, and each
  `c` costs one more capture on the next tick.

## Files to change

- `.aitask-scripts/monitor/minimonitor_app.py`
- `tests/test_shadow_text_signal_live.py` (new)
- `tests/test_minimonitor_tick_shadow_lookup.py`
- `tests/test_shadow_phase_stamp_guard_live.py`
- `aidocs/framework/shadow_agent.md`
- `aidocs/benchmarks/monitor_cpu/results_t2485.md` (new)
- `aidocs/benchmarks/monitor_cpu/README.md`

## Implementation

### Pre-phase (risk mitigations)

1. [live_signal_coverage_check] Write `tests/test_shadow_text_signal_live.py` on
   a private tmux socket (harness as in `test_shadow_phase_stamp_guard_live.py`,
   real `TmuxMonitor` scan, real `aitask_shadow_capture.sh --deep`). For each
   operation, take the signal and the deep text before and after. Two separate
   groups:
   - **Must be detected:** new output; narrower and wider pane; taller and
     shorter pane; `clear-history`; a reprint above the 200-line window that
     changes the number of rows. Assert that the text changed where the
     operation is meant to change it, and that the signal changed. If one of
     these is missed, stop and revise the design before step 1.
   - **Known miss:** clear screen and history, then reprint a changed concern
     block followed by 300 identical lines. Assert that the deep parse goes from
     0 concerns to 1, that the signal stays equal, and that a direct
     `capture_shadow_text` returns the new block. If the signal does change one
     day, the failure message says to move the case to the first group.

### Main steps

1. **Capture reuse**, in `minimonitor_app.py`:
   - Constants `SHADOW_TEXT_MAX_AGE = 30.0` and
     `SHADOW_CHANGE_TOLERANCE = 0.010`; class defaults `_shadow_text = None`,
     holding `(signal, text, taken_at)`, and `_shadow_text_gen = 0`. Immutable
     class defaults also serve the tests that build the app without `__init__`.
   - `_drop_shadow_text()`: sets the slot to `None` and raises the counter.
   - `_shadow_change_signal(followed, shadow_pane)`: synchronous; `None` unless
     rule 1 holds and `last_change` is known.
   - `_tick_shadow_text(followed, shadow_pane)`: takes the signal and returns
     the stored text if rules 2 and 3 hold. Otherwise it drops, notes the counter,
     awaits `capture_shadow_text`, and stores the result only if signal and text
     are both known and the counter is still the same. Time comes from the
     injectable `_loop_now`.
   - `_maybe_offer_concerns` calls it in place of the capture, and its no-shadow
     branch drops.
   - `action_pick_concerns` drops after its first capture and after the deeper
     one, each time only if the read succeeded. This sits before every early
     return, so a clean round or a malformed block drops too. Everything else is
     unchanged.
2. **Phase stamp**: `_restamp_shadow_phase` reads `SHADOW_PHASE_OPTION` with
   `monitor.get_pane_option`, returns if it equals
   `workflow_phase.format_signal(signal)`, else calls
   `refresh_shadow_phase_stamp_async` as now. The read has its own `suppress`,
   so a failing read falls through to the write.
3. Correct the comments that say the capture and the write run every tick.
4. **Tests**, in `test_minimonitor_tick_shadow_lookup.py`, counting captures:
   - an unchanged signal gives 1 capture over 8 ticks; control with unknown
     `last_change` gives 8; 1 ms jitter reuses;
   - a moved `last_change`, each geometry field and the 30 s limit capture;
   - armed, armed mid-tick, `incomplete` and `unserved` capture every tick;
   - a replaced shadow never gets old text; a failed capture is retried;
   - **expiry recovery:** the known miss at tick level (text gains a concern,
     signal unchanged) gives no toast before 30 s and exactly one after it;
     `c`, and a tick with the loop armed, see the new block before 30 s;
   - **A, direct B, back:** store A unarmed, read B on an armed tick, disarm with
     the published signal still at A's value, all before expiry. The next tick
     must capture and must not announce A again. The same through a fallback
     tick, an unknown `last_change`, a failed capture and a lost shadow.
     Control: with the clearing disabled, the armed case announces A twice;
   - **A, picker B, tick:** store A (stale round 1), let `c` read B (current
     round 2) with the published signal unchanged, then run another unarmed tick
     before expiry. It must capture, and the banner and `_shadow_feedback_phase`
     must still belong to B. The same when `c` returns early on a clean round,
     and when a tick stores A between the first and the deeper read.
     Control: without the picker's drop, the banner goes back to A;
   - **picker during a tick's capture:** hold a tick's capture that will return
     A, let `c` finish with B, then release it. A must not be stored, and the
     next tick captures and shows B.
     Control: without the counter check, the next tick reuses A;
   - on reused ticks the banner still turns stale and the loop service runs;
   - `c` and `L` capture while the tick reuses;
   - one case uses the real `MonitorClient` on a `StreamState`;
   - phase: same value writes nothing; a changed or foreign value writes on that
     tick; a failed read writes.
   - `test_shadow_phase_stamp_guard_live.py`: `get_pane_option` returns exactly
     the written line on both tmux routes, non-ASCII detail included. Without
     that equality every tick would read and write.
5. **Docs**, `shadow_agent.md`: the `@aitask_shadow_phase` entry ("re-stamped
   every tick by both monitor TUIs") and "Transport and consumption": when a
   tick reuses text, what always captures, that the signal is approximate, the
   known miss and the 30 s limit.
6. **Benchmark**: `results_t2485.md` plus a README link: method, table, limits.

## Verification

- The tests above, then `tests/test_minimonitor_*.py`, `tests/test_shadow_*`,
  `tests/test_monitor_concern_action.py`,
  `tests/test_control_routed_explicit_targets.py`, `tests/test_no_raw_tmux.sh`,
  then `bash tests/run_all_python_tests.sh` (read the verdict line).
- Benchmark, `shadow_k4` against `noshadow_k4`, before and after, two
  replicates. `bench.py` builds from git HEAD, so "after" runs from a scratch
  clone that carries this diff as a commit; this repository gets no commit for
  it. The before and after arms of a replicate run side by side to share the
  load. The benchmark's shadow pane is quiet, so it measures the idle case.
  Expected: most of the following client's extra child CPU goes; the phase read
  stays. Report the numbers as measured, tmux server included.
- Running minimonitors keep the old code until they are restarted.

## Out of scope

- The full monitor (`monitor_app.py:1272`) also writes one phase stamp per
  shadowed card per tick. The same read-first change would save little there
  too, so no follow-up is proposed.
- Replacing the capture script with one tmux call and Python cleaning. It would
  help the captures that remain (writing shadows, armed loops, fallback).

## Risk

### Code-health risk: low
- A change that the server's scan does not see leaves the offer toast and the stale banner on old text until the first tick after 30 s. One such case is known and accepted · severity: low (residual — addressed by inline pre-phase live_signal_coverage_check, which separates required detections from the known miss, and by the 30 s limit) · → mitigation: inline pre-phase live_signal_coverage_check

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: pre-phase | name: live_signal_coverage_check | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: a change the server's scan does not see leaves old shadow text in use | desc: Live test on a private tmux server that ordinary changes to the deep shadow text move the change signal, with the known miss recorded as a separate case

## Post-implementation

Review and commit follow the shared workflow's Step 8; cleanup, gates and
archival follow Step 9 (Post-Implementation).

## Post-Review Changes

### Change Request 1 (2026-12-29 17:45)
- **Requested by user:** in `tests/test_shadow_text_signal_live.py`, `emit` opened the FIFO for writing before it set its deadline, so with no reader the open blocked for ever and the timeout never fired. The item was marked as a follow-up; it was small and in this task's own new file, so it was fixed here.
- **Changes made:** confirmed first: with a 3 s limit, both a killed shadow pane and a replaced reader hung until a 12 s watchdog. The test now holds the FIFO open for reading and writing without blocking, and one deadline covers the write and the wait. The pane runs one `cat` that never sees an end of file, which also removes a broken-pipe race between two writes. The file's direct `tmux` calls got a timeout. After the change a killed pane fails at once, and a replaced reader and a full pipe fail at the deadline. Eight runs in a row pass, and leaving out `history_size` or `last_change` still fails the tests.
- **Files affected:** `tests/test_shadow_text_signal_live.py`

## Final Implementation Notes
- **Actual work done:** as planned. A subscribed, unarmed minimonitor reuses its last deep shadow capture while the stream's change signal stands still, for at most 30 s (`_tick_shadow_text`, `_shadow_change_signal`, `_drop_shadow_text`). The picker drops the stored text after each successful read, and a counter keeps an overtaken tick capture from being stored. The phase option is read each tick and written only when it differs. Tests, `shadow_agent.md` and the benchmark page were done as listed.
- **Measured result:** for one idle shadow, the following minimonitor's extra helper CPU went from 1.13% to 0.26% of a core (two replicates on a loaded host). Over 40 ticks: 40 captures became 3, 40 phase writes became 0, and 40 option reads were added. The status server's share for a shadow is unchanged, and the tmux server's difference was not consistent. Details: `aidocs/benchmarks/monitor_cpu/results_t2485.md`.
- **Deviations from plan:** the server's history window is documented as `capture_lines` (200 by default), because it is a setting. Width and height in the signal are redundant with the other fields in the live test and were kept as planned. `tests/test_minimonitor_concern_action.py` needed no change, because the new state has class defaults.
- **Files added during implementation:** None
- **Issues encountered:** the first benchmark run failed in every arm, also on unchanged code, because the probe launcher stops on a removed method (see the defect below). The runs used scratch copies of the launcher without that counter. The benchmark's "after" code differs from the committed file only in docstrings.
- **Key decisions:** the signal is treated as approximate, so the stored text expires; no phase cache and no two-identical-captures rule, because their saving did not justify the state.
- **Verification:** whole Python suite passed before the review (16607 passed, 6 skipped, plus 67 in the serial part); after the review change only the three affected test files were rerun (96 passed). In-memory mutants: removing any rule fails at least one test, except the verdict check, which is equivalent because other verdicts carry no pane. Running minimonitors keep the old code until they are restarted.
- **Documentation review:** `aidocs/framework/shadow_agent.md`: level findings:1, prose findings:1, reader not run, claims ok. `aidocs/benchmarks/monitor_cpu/README.md` and `results_t2485.md`: level findings:1, prose ok, reader not run, claims ok. Dispositions: no `depth` field on all three, left as is because aidocs/ pages carry none; only the changed passages of `shadow_agent.md` were checked for prose, left as is because the rest is outside this task.
- **Upstream defects identified:**
  - `aidocs/benchmarks/monitor_cpu/mm_probe.py:67,289,379 — the probe launcher still patches MiniMonitorApp._compute_completed_panes, removed in b6ba28d67 (2026-12-18), so every benchmark arm with a probe launch exits at start ("patch site missing"); live_stacks.py:178,234 names the same method`
