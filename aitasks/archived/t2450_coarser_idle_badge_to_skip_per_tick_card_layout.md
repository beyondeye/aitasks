---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: performance
status: Done
labels: [minimonitor, monitor, performance]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 18:00
updated_at: 2026-12-11 08:23
completed_at: 2026-12-11 08:23
---

## Context

Follow-up 2 of the t2437 investigation. Evidence: `aidocs/benchmarks/monitor_cpu/results_t2437.md` (commit bff3a03ef), sections "Ablations" and "Ranked follow-ups", item 2. Harness: `aidocs/benchmarks/monitor_cpu/README.md`.

The status badge on a minimonitor card shows elapsed seconds up to 999 s. Each idle, done or prompting card therefore changes text on every 3 s tick for its first 16 minutes, and the list is diffed, updated and laid out again although nothing else changed.

## Measured gain (upper bound, synthetic workload)

Percent of one core, 12 fake agents, shared mode, one Linux host:

- showing whole minutes from 60 s (switch `a10`): 3.1 at 8 clients on recently idle panes (26% of the total), 1.8 at 4 clients, nothing on changing panes;
- the ceiling for any change of this kind is 4.2 at 8 clients (switch `a5a`: reuse display results on a tick where nothing displayed changed).

## Work to skip

Make the badge text change less often once a pane has been idle for a minute, so an idle card is not rebuilt and laid out on every tick. Whole minutes from 60 s is what was measured; another granularity is a design choice.

## Behaviour

This changes what the user sees: the counter moves once a minute after the first minute. The idle threshold, the PROMPT and DONE badges and their ordering stay as they are. Confirm the wording with the user during planning.

## Verification

- Saving: `--abl a10` against a baseline arm of the same round, quiet panes (the comparison to reproduce); after the change, a plain arm against the pre-change commit. With counters on, the list diff and update sites cost 4.8 ms per tick today.
- Behaviour: the badge formatter's unit tests, with the new boundaries.

## Related tasks

- t2437 — the investigation this comes from.
- t2224 — render on push: skipping a whole refresh when nothing displayed changed saves much more (10.8 at 8 clients on idle panes, one replicate), but only once the idle badge stops forcing a change on every tick. This task removes that blocker.
- t2445 — tick beside frozen agents; also reduces redraws, independent of this.
- t719_3 — adaptive polling; the same badge defeats an "anything changed" test on the display side.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-09T20:35:59Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-11T06:22:11Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-11T06:23:15Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a74f0e51b6b32277

> **✅ gate:risk_evaluated** run=2026-12-11T06:23:15Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2450/risk_evaluated_2026-12-11T06:23:15Z-risk_evaluated-a1.log`
