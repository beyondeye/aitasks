---
priority: medium
effort: medium
depends: [2514]
issue_type: performance
status: Ready
labels: [minimonitor, monitor, performance]
gates: [risk_evaluated]
anchor: 2034
followup_kind: risk_mitigation
created_at: 2026-12-13 15:49
updated_at: 2026-12-13 15:49
---

## Origin

Risk-mitigation ("after") follow-up for t2484, created at Step 8d after implementation landed.

## Risk addressed

class CPU is an estimate and the split inside a class is a sample mix, and the busy window may explain the 1.5% only in part

- The busy state may not return soon, may not last a whole window, or may differ from the 2026-12-07/09 state (load 14–36), so the 1.5% figure may be explained only in part or reported as not reproduced · severity: medium · → mitigation: confirm_top_live_cause_on_isolated_bench
- The CPU of a burst is measured, but its division among classes is an estimate from randomly timed reads resting on two stated assumptions, and the split inside a class is a sample mix · severity: medium · → mitigation: confirm_top_live_cause_on_isolated_bench
- A busy window may fail a sampler-effect check and stay at CPU totals · severity: medium · → mitigation: confirm_top_live_cause_on_isolated_bench

## Goal

Controlled comparison on the isolated monitor CPU benchmark (`aidocs/benchmarks/monitor_cpu/`) for the leading class or row of the busy state, turning its estimated share into a measured marginal cost.

**Precondition, not met when this task was created:** t2484 was closed as partial with no live window, so there is no leading live class yet. This task depends on t2514 (live attribution with process-bound reads). Start it only once t2514 has produced a live class ordering or sample mix; if t2514 ends without one, close this task as not applicable.
