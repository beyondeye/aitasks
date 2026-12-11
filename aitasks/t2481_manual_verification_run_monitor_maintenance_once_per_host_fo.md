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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2444** id=2026-12-11T09:36:00Z.b3347a476d0158152474d0a9 from=t2444 from_verified=yes at=2026-12-11T09:36:00Z base=674723d9bc1bb2019f8e9099430ed59c22fe6f37 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2444. Two things relevant to this checklist:
> | 
> | 1. Empty client passes. On 2026-12-09, this project's minimonitors (started at 13:02, before the t2443 commit) launched about 2,060 full `maintenance_pass.py run --runner client` processes in 780 s. Each served nothing; together they cost about 0.084 cores, and 0.19 in an earlier window. Claim records stayed normal throughout: empty passes do not re-stamp claims. So the client-mode item ("claim age restarts about every 10 minutes") would pass while this happens. Consider also counting launches per minute, e.g. with `aidocs/benchmarks/monitor_cpu/pass_trace.py`. After the 08:52 respawn on 2026-12-10 there were none, and the status server ran the pass. The cause is not established; t2491 tracks it.
> | 
> | 2. Measured pass cost, for the last item. One complete pass (5 roots, server-run, 2026-12-10) cost 47.6 CPU-s, i.e. 0.079 cores per 600 s. Helpers started directly by the other projects' older copies were still 2.63 cores in the same window, so the host-wide total stays far above 0.2 until those copies are upgraded. Details: `aidocs/benchmarks/monitor_cpu/results_t2444.md`.
