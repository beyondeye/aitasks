---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2525_1]
issue_type: feature
status: Implementing
labels: [statistics, stats_ui, task_metadata]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
implemented_with: claudecode/opus5_6
created_at: 2026-12-24 07:59
updated_at: 2026-12-30 15:10
---

## Goal

Let `ait stats` (text, CSV and TUI) leave out follow-ups whose priority was never
verified from the backlog statistics, because they hide how the ranked work is
going. Requested by the user on 2026-12-24, narrowed by the user while planning
(2026-12-29).

## Decisions of the user

- Priority verification matters for the backlog. Once a task is implemented, its
  priority counts as verified from its completion date. No metadata is written.
- Completion statistics always include every completed task, with the filter on or
  off. There is no completion breakdown by priority state.
- The filter applies to the backlog level and the net flow, stays true for past
  weeks, and keeps the accounting consistent.

## What to build

- A filter on the backlog level and net-flow tables and the backlog export, in the
  CLI (`--no-unverified-priority`) and the stats TUI (`u`), using the shared state
  reader of t2525_1. The active filter is always visible beside the numbers.
- A split of the open tasks into verified / unverified / assumed below the level
  table.
- Past weeks use the date, not today's state: a task verified last week still
  counts as unverified in the weeks before. Only the latest date is kept; the docs
  say what that means.
- In the filtered net flow, a follow-up arrives in the week it was verified or
  finished.
- One derivation shared by the CLI and the TUI
  (`tests/test_backlog_view_is_single_sourced.py`).

## Acceptance

- With the filter on, open unverified follow-ups are absent from both backlog
  tables in the text, CSV and TUI output, and the three agree.
- Verified, unverified and assumed counts add up to the unfiltered total for every
  week, and the change of a level equals the net flow of the week.
- A fixture task verified mid-series moves between groups in the right week.
- Completion tables and the `--csv` export are the same with the filter on and off.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T13:10:03Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T13:38:06Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-30T16:05:49Z status=pass attempt=1 type=human
