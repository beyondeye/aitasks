---
priority: medium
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

Let `ait stats` (text, CSV and TUI) leave out tasks whose priority was never
verified, because they skew the real task statistics. Requested by the user on
2026-12-24.

## What to build

- A filter on the backlog level, net-flow and completion tables, in the CLI and
  the stats TUI, using the shared state reader of t2525_1. The active filter is
  always visible beside the numbers.
- **Past weeks use the date, not today's state.** `priority_verified_at` says when
  a task became verified, so a task verified last week still counts as unverified
  in the weeks before. Only the latest date is kept: a task verified again counts
  from that date, and one whose priority an agent changed later counts as not
  verified. Say so beside the numbers or in the docs.
- **Completions split by verified / unverified / assumed.** Finished unverified
  tasks are real work, so by default they are shown split rather than hidden. The
  split measures how much effort went to work nobody had ranked.

## Points the plan must settle

- Tasks archived before the field existed: a follow-up among them reads
  `unverified` by the rule, which is true but says nothing about the user's
  choices. Consider a visible start date for the split.
- How this combines with the follow-up / new-work partition already in
  `lib/backlog_view.py`. `stats_data.py` does not read `priority` today.
- One derivation shared by the CLI and the TUI
  (`tests/test_backlog_view_is_single_sourced.py`).

## Acceptance

- With the filter on, unverified tasks are absent from the filtered tables in the
  text, CSV and TUI output, and the three agree.
- Verified, unverified and assumed counts add up to the unfiltered total for every
  week.
- A fixture task verified mid-series moves between groups in the right week.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T13:10:03Z status=pass attempt=1 type=human
