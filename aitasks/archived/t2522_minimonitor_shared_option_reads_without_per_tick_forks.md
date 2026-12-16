---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: performance
status: Done
labels: [minimonitor, performance]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
premise_baseline: 4952425ef3934e04d6ab39643c51fb35ce8b0f6d @ 2026-12-15 17:56
file_references: [.aitask-scripts/monitor/shared_server_option.py, aidocs/benchmarks/monitor_cpu/results_t2445.md]
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/opus5_5
created_at: 2026-12-13 23:45
updated_at: 2026-12-16 09:33
completed_at: 2026-12-16 09:33
---

## Context

Every minimonitor forks two `tmux show-options` clients on every 3 s tick: one
for the shared status filter (`_kick_shared_filter_read`) and one for the
shared key-hint mode. Both go through `SharedServerOption`
(`.aitask-scripts/monitor/shared_server_option.py`). The values change only
when a user presses a key in some instance, so nearly every read returns what
the monitor already holds.

t2445 measured this (`aidocs/benchmarks/monitor_cpu/results_t2445.md`, design
D4, ablation `a3f,a3k`):

- 40 `show-options` forks per client-minute, in every monitor, whatever its
  neighbour and whatever the agents are doing.
- Removing both reads saved 0.11 % of one core per client (0.09 child CPU,
  0.02 own), and 0.94 % for the 8-client arm including tmux. The noise floor
  was 0.02.
- On the measuring host (82 subscribed minimonitors) that is about 0.09 cores.
  It is an **upper bound**: the ablation removes the reads and puts nothing in
  their place.

Unlike skipping unchanged ticks (D2/D3 in the same results), this saving does
not disappear when an agent in view is busy.

## Goal

A subscribed minimonitor learns the shared filter and key-hint values without
forking per tick, and still adopts another instance's change promptly.

One candidate, to be checked in planning and not prescribed: the status server
already holds a persistent tmux connection, so it could read both options once
per server tick and carry them in the stream each client already receives.

## Constraints

- **Keep the t2418 guarantees:** a read issued before a publish or a failed
  publish is discarded, quit reads the publisher's real outcome, and the
  first read still gates the filter (`FILTER_SYNC_DEADLINE`).
- **In-process (fallback) mode** has no server and keeps its own reads.
- **t2422** (shared-filter state simplification) edits the same state. Land
  after it, or plan the two together, so this adds no client state that t2422
  then has to remove.
- **Out of scope:** the third per-tick fork, `list-panes` for the own-window
  identity check. Actions depend on it (t2227).
- State the latency a peer's change may now take to appear, if it differs
  from one tick.

## Verification

- `tests/test_minimonitor_shared_filter.py` passes, including the stale-read
  race test and its negative control, and the quit tests.
- A test that counts forks: a subscribed monitor issues no `show-options`
  call on a steady tick, and still adopts a peer's filter and key-hint change.
- Re-measure with the t2445 method: one round of base against the
  implementation, both workloads, matched windows
  (`run_matrix.py --only-extra --extra <rounds>`, `summarize.py --groups
  --pair`). Report the saving against the `a3f,a3k` bound.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T15:56:24Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T07:25:40Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-16T07:33:32Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:42ba50be61134785

> **✅ gate:risk_evaluated** run=2026-12-16T07:33:32Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2522/risk_evaluated_2026-12-16T07:33:32Z-risk_evaluated-a1.log`
