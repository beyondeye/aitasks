---
priority: medium
effort: medium
depends: []
issue_type: performance
status: Ready
labels: [minimonitor, shadow, performance]
gates: [risk_evaluated]
anchor: 2034
created_at: 2026-12-09 20:29
updated_at: 2026-12-09 20:29
---

## Context

t2437 measured one followed agent with a shadow pane against the same round without one, 4 minimonitors on 12 synthetic agents: the whole set used 7.06% of a core instead of 4.94% (+2.1). Of that, +1.25 was the following client's children, one `aitask_shadow_capture.sh` run and one tmux `set-option` on every 3 s tick, and +0.57 was the status server (`aidocs/benchmarks/monitor_cpu/results_t2437.md`, section "Shadow pane"; one replicate, the second was discarded). The finding was sent to t2444 as a note, but t2444 is about the sitrep refresh, so the cost has no owning task.

The capture path is `monitor_core.capture_shadow_text` (runs `aitask_shadow_capture.sh --deep`), called from `minimonitor_app.py` (around lines 7060 and 7289). Which of those calls run on every tick, and what the per-tick `set-option` writes, was not checked when this task was written.

## Goal

Stop paying a capture and an option write on every tick for a shadow pane whose content has not changed:

- confirm which work runs per tick and why (concern badge, phase stamp, freshness);
- either let the status server capture each shadow pane once per tmux server and publish the result to its subscribers (in fallback mode the minimonitor keeps capturing), or capture only when the shadow pane's content changed (for example from a cheap change signal tmux already reports);
- keep every behaviour that depends on fresh shadow text: the concern picker, the `e` trigger, plan-review depth (`--deep`, t1187), and the action-time checks.

## Verification

- Re-run t2437's shadow comparison (`bench.py`, `shadow_k4` against `noshadow_k4` in one round, two replicates) before and after.
- The minimonitor shadow and concern tests (`tests/test_minimonitor_concern_*`, `tests/test_shadow_*`).
