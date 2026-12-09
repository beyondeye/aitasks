---
priority: medium
effort: medium
depends: [2443]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2443]
premise_baseline: 8f433bc3e0149961e1b482b79706cb4cd5889113 @ 2026-12-09 18:16
anchor: 2034
followup_kind: manual_verification
created_at: 2026-12-09 18:16
updated_at: 2026-12-09 18:16
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

**Related to:** t2443

## Verification Checklist

- [ ] After the other projects on this host have the t2443 change and `ait monitor --restart-server` was run: `python3 .aitask-scripts/lib/maintenance_pass.py status` shows `runner=server` for the marks and sessions claims
- [ ] With one minimonitor started under `AITASKS_MONITOR_SERVER=0` and no other monitor open: the status verb shows `runner=client`, and the claim age restarts about every 10 minutes
- [ ] A frozen agent whose monitor row says `unharvested` changes to `drop ok` within about 10 minutes while a monitor or minimonitor is open
- [ ] On the fully upgraded host, `python3 aidocs/benchmarks/monitor_cpu/maint_children.py 660` reports a maintenance total under 0.2 cores; add the figure to `aidocs/benchmarks/monitor_cpu/results_t2443.md`
