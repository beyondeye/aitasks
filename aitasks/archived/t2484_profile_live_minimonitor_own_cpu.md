---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: performance
status: Done
labels: [minimonitor, monitor, performance]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2515]
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/fable5_2
created_at: 2026-12-09 20:29
updated_at: 2026-12-13 15:49
completed_at: 2026-12-13 15:49
---

## Context

On the live host a minimonitor's own process uses about 1.5% of a core: 1.47-1.75% per instance in t2437's two 120 s samples, and 1.22 cores over 79 minimonitors (1.5% each) in t2443's 660 s reading on 2026-12-09, taken after t2449 landed. t2437's synthetic workload reproduces only 0.34-0.68% per instance, between a fifth and a half of that (`aidocs/benchmarks/monitor_cpu/results_t2437.md`, section "Live calibration"). So 50-80% of a live minimonitor's own CPU has never been attributed to a cause, and no task in the monitor status server trail covers it.

t2437 named what the synthetic workload does not reproduce: the number of sessions and project roots, real task and ledger sizes, real agent output. Its own-process samples were also not grouped by "beside a frozen agent" (t2445's subject) or "followed agent has a shadow pane".

## Goal

Attribute the live per-instance own-process CPU of a subscribed minimonitor to its causes, read-only, on the real host:

- sample a set of live minimonitors with a Python sampling profiler (for example `py-spy record --pid`, if available) or the existing counters of `aidocs/benchmarks/monitor_cpu/mm_probe.py`, and group instances by what they sit beside (live agent, frozen placeholder, shadow pane) and by project;
- rank the causes by CPU, and for each say whether it is per-tick derived work the status server could publish once per tmux server (the direction t2437 recommended), client-side rendering that cannot move, or work that should not run at all;
- hand each finding to the task that owns it (t2421, t2445, t2450, t2224, t2352, or the shadow-capture task created alongside this one), and create tasks only for causes no task owns.

## Constraints

- Read-only on the live host: never restart or signal the user's monitors or status servers without asking.
- State every figure with its window, instance count and load; say which causes were not separated.
- Done means a committed results file under `aidocs/benchmarks/monitor_cpu/` and the hand-offs; code changes belong to the owning tasks.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T07:27:38Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T13:43:40Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T13:49:18Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:179c0cd6ca98c9cd

> **✅ gate:risk_evaluated** run=2026-12-13T13:49:18Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2484/risk_evaluated_2026-12-13T13:49:18Z-risk_evaluated-a1.log`
