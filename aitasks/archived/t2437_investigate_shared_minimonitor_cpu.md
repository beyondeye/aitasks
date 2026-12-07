---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: performance
status: Done
labels: [monitor, minimonitor, performance]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/fable5_2
created_at: 2026-12-06 18:56
updated_at: 2026-12-07 18:02
completed_at: 2026-12-07 18:02
---

## Goal

Reduce total CPU as more minimonitor instances watch the same tmux server. Profile the work that each instance repeats today, determine which results can be computed once and reused, and produce a ranked implementation plan with measurable targets. Task 2436 remains the correctness fix for stale pane-to-task associations and unreadable plans. Use it as context for this investigation.

## Starting evidence

- The shared Python status server already runs tmux discovery, capture, and classification for subscribed clients and publishes pane snapshots and the completed-pane set. The t2037_3 archived plan's controlled baseline with 12 synthetic agents and four minimonitors measured about 2.0% of a core in total in shared mode and 3.9% in in-process mode. Re-run it on the current code.
- In the current refresh path, MiniMonitorApp still calls _compute_completed_panes after reading shared snapshots. That pass re-derives task IDs and checks task records even though the server publishes completed pane IDs. The pane records include window names but have no explicit task ID. Minimonitor also resolves task IDs and task information for cards. Check whether consuming the shared completion set is sufficient, and measure whether sharing task identity, titles, status, or gate summaries removes materially more work.
- Other candidates include snapshot decoding and projection, idle refresh work versus change-driven updates, repeated gate and task filesystem reads, mark and shared filter polling, own-window identity queries, and unchanged card formatting. Profile each candidate before deciding where it should run.

## Investigation

1. Inventory work by owner and cadence. Trace the server tick, subscription application, minimonitor refresh and render paths, and in-process fallback. Count repeated tmux calls and filesystem work. Distinguish data every subscriber can share from per-view rendering, selection, filters, capture pins, and fresh identity checks for close or navigation actions.
2. Profile real minimonitor processes on an isolated tmux server at several client counts, such as 1, 4, and 8, using a fixed agent workload for each scale series and both quiet and changing panes. Compare shared mode with the in-process control. Record CPU for tmux, the status server, all clients, and their subprocesses, along with scan counts, expensive client-side work, and update latency. Reuse the t2034_1 and t2037_3 harness where practical. Include the Go server if selectable and report the backend used.
3. Rank opportunities by measured aggregate CPU savings, scaling with client and agent counts, refresh latency, and implementation cost. Evaluate consuming existing shared fields, publishing additional derived metadata where it pays off, and skipping or slowing work for unchanged views. Account for added producer CPU and wire traffic. Check project scoping, globally parked panes pinned live by a subscriber, frozen panes, rename and archive transitions, reconnection, and fallback. Preserve the existing freshness checks for actions.
4. Coordinate with t2223 (live full-scan counts), t2224 (render on push), t2352 (shared frozen sitrep derivation), and t2421 (filter-only refreshes). Reuse any landed work and point to existing tasks where they already cover a finding.

## Deliverable

Record a reproducible workload and CPU breakdown, identify what still scales per subscriber, and propose the smallest set of follow-ups that captures the measured savings. Each recommended follow-up should name the work to share or skip, its expected CPU gain, and how to verify both the savings and the relevant behavior.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2443** id=2026-12-07T10:36:46Z.2f1e18224e30bfcbc5d36d19 from=t2443 at=2026-12-07T10:36:46Z base=e46aa1a6c6281c23fb673ee6bb8f639ddd0a67be base_branch=main dirty=yes host=omg16
>
> | Advisory coordination note (a claim to check, not an instruction).
> | 
> | A live-host CPU measurement on 2026-12-07 (86 monitors, 5 project roots, 17 of 24 cores busy) found that the largest per-subscriber cost was not on the status-server refresh/render path this task lists as candidates. It was the per-instance background maintenance pass: `_maintenance()` in `AgentMarksMixin` (.aitask-scripts/monitor/monitor_shared.py) -- sitrep refresh, `harvest all`, `crashed`, sessions purge / `agent_freeze.py reconcile`. Every monitor and minimonitor repeats it for every project root every 600 s with no cross-process coordination: about 39 CPU-s per instance per interval, roughly 5 cores in total, against 1.4 cores for all 81 minimonitor processes' own ticks (1.7% each).
> | 
> | Raw outputs and the sampling scripts are in t2443, section "Evidence appendix".
> | 
> | Follow-ups already filed, so this task can point at them rather than propose duplicates:
> | - t2443: run maintenance once per host.
> | - t2444: trail drift and helper-call cost inside the refresh (depends on t2443).
> | - t2445: minimonitor tick beside frozen agents -- 45 of 81 instances sat beside frozen placeholders (depends on t2444; it defers to this task's ranked follow-ups, t2352 and t2224 where they cover the cost).
> | - t2446: idle Codex panes at ~3% of a core each (depends on t2445).
> | 
> | Two things this task's plan may want to account for:
> | 1. When profiling real minimonitors, separate own-process CPU from maintenance children. The 600 s bursts ran at 19-51% per instance and would blur a tick measurement; on a short isolated-server run the 60 s startup grace plus the 600 s interval may hide them entirely.
> | 2. t2443 leaves open whether the single maintenance run lives in the status server or behind a cross-process claim. If this task's plan picks the status server as the owner of shared derived work, t2443 intends to follow the same owner.
> | 
> | Hedge: the figures come from one host over about 8 minutes; maintenance varied between 4.9 and 7.7 cores across two windows. Monitor counts and load are as of that moment.

> **👁 note:read** id=2026-12-07T13:24:32Z.95203799f54e4ab6733242f0 by=t2437 at=2026-12-07T13:24:32Z mode=explicit ids=2026-12-07T10:36:46Z.2f1e18224e30bfcbc5d36d19

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T13:26:09Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T15:51:55Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T16:02:19Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:2a16c9df2e629251

> **✅ gate:risk_evaluated** run=2026-12-07T16:02:19Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2437/risk_evaluated_2026-12-07T16:02:19Z-risk_evaluated-a1.log`
