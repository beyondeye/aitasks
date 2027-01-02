---
priority: medium
priority_changed_at: 1798565462252-0f687a05
priority_reasons: [enables_planned, current_focus]
priority_explanation: "More measuring of the monitors' CPU use is planned soon. The re-measurement in t2552 needs the benchmark's detailed mode, which has stopped at start since 2026-12-18. The repair is small."
priority_verified_at: 2026-12-29 19:31
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [minimonitor, performance]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-29 18:38
updated_at: 2027-01-02 21:17
---

## Origin

Spawned from t2485 during Step 8b review.

## Upstream defect

- `aidocs/benchmarks/monitor_cpu/mm_probe.py:67,289,379 — the probe launcher still patches MiniMonitorApp._compute_completed_panes, removed in b6ba28d67 (2026-12-18), so every benchmark arm with a probe launch exits at start ("patch site missing"); live_stacks.py:178,234 names the same method`

## Diagnostic context

t2485's first benchmark run failed in all eight arms, also on unchanged code, with `client preflight failed`: the minimonitors had already exited. The launcher's own check names the cause:

    MM_PROBE_CHECK=1 MM_PROBE_PROJ=<bench base>/template python aidocs/benchmarks/monitor_cpu/mm_probe.py
    mm_probe: patch site missing: MiniMonitorApp._compute_completed_panes

The launcher resolves every patch site at start in every mode and stops on a missing one, so `probe0` and `probe1` launches are both affected. A `plain` launch is not. t2485 measured with scratch copies of `mm_probe.py` that had only the counter in `APP_SITES` (line 67) removed; with that, 38 patch sites resolved and the arms ran. The ablations were not tried.

t2552 (re-measurement of t2522) uses probe launches and cannot run until this is fixed.

## Suggested fix

The method's replacement is `MiniMonitorApp._compute_completion`, which returns a pane-to-state mapping, not a set of pane ids. So:

- `mm_probe.py:67` (counter) and the `a5a` ablation at line 379 (it reuses the previous result) probably only need the new name.
- The `a1` ablation at lines 289-302 replaces the method with one that returns the server's completed set. It needs a value of the new type, or removal if the comparison no longer makes sense.
- `live_stacks.py:178,234` maps stack frames and counters by the old name, so that time is no longer attributed to "completed set".

No test runs `MM_PROBE_CHECK=1`, so a renamed method is noticed only at the next benchmark. A small test that resolves the patch sites against the current code would catch the next one.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2027-01-02T19:17:52Z status=pass attempt=1 type=human
