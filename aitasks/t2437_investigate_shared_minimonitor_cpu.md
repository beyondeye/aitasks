---
priority: medium
effort: medium
depends: []
issue_type: performance
status: Implementing
labels: [monitor, minimonitor, performance]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
created_at: 2026-12-06 18:56
updated_at: 2026-12-06 18:57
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
