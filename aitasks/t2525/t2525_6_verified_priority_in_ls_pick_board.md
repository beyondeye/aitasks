---
priority: medium-high
effort: high
depends: [t2525_1, t2525_8]
issue_type: feature
status: Ready
labels: [aitask_ls, aitask_board, aitask_pick, task_metadata]
gates: [risk_evaluated]
anchor: 2525
created_at: 2026-12-24 07:59
updated_at: 2026-12-24 07:59
---

## Goal

Make verified and unverified priorities distinguishable wherever tasks are listed
or picked. Agreed with the user on 2026-12-24.

## Why

Measured 2026-12-24: 427 of 795 Ready tasks are auto-spawned follow-ups and 344 of
those are `medium`, mostly the creation default. `ait ls` breaks priority ties by
lowest effort, and upstream-defect follow-ups default to low effort, so 55 of the
first 60 `medium` tasks it lists are follow-ups.

## What to build

All of it reads the shared state reader of t2525_1 (`verified` / `unverified` /
`assumed`). No surface derives the state itself. t2525_1 ships that reader in
Python (`priority_state()` in `lib/priority_state.py`). This task, its first bash
user, adds the bash version with a test that both agree, malformed dates included.

- **`ait ls`**: a filter for each direction, the state in `-v` output, and
  `unverified` tasks sorted below the others of the same priority level. The plain
  listing stays a bare filename list, because scripts parse it.
- **`/aitask-pick`**: show the state on candidates and offer the filter.
- **Board**: a marker on the card, a filter, and in the task detail the state with
  its date, the reason kinds and the explanation. The explanation is agent- or
  user-written text: render it escaped, never as markup. The user's manual card order is never changed.
- **Other surfaces that show or export a priority**: codebrowser history, sitrep
  TUI, work report, trail detail. Start with an inventory. Each one shows the
  state, or the plan says why not.
- **Trails**: `trail_gather.py` reports the state for each member, and the trail
  rule of t2525_8 switches from `followup_kind` to it. The `MEMBER:` line is a
  pinned contract: extend it with every consumer updated.
- **A priority change marks a trail stale** (user, 2026-12-24). Priority is outside
  the trail digest and `GATHERER_DRIFT_CODES`, so today a trail stays `CURRENT`
  after a member's priority changes. Add a `priority_changed` drift reason, computed
  like `new_related_task` without touching the digest. It is raised when an unfinished
  member is `verified` and its level differs from the one stored in the trail
  (`snapshot.priority`). An agent's change clears the verification date, so it raises
  nothing; nor does confirming the stored level. It only marks the trail; waves move on
  a confirmed refresh (t2525_8). The reason enum is closed in the trail schema, so
  both copies change.

## Points the plan must settle

- Marker glyph and wording. It must not be confused with the `followup_kind`
  glyph, which says where a task came from.
- Whether hiding unverified tasks is ever a default. Proposed: no, only sorted
  lower, so nothing disappears silently.

## Acceptance

- A user decision that changes an unfinished member's level makes `drift` report
  `priority_changed`. An agent's change, a same-level confirmation and a landed
  member do not, and stored digests stay comparable.
- With filters in both directions, every Ready task appears in exactly one of the
  two results.
- At the same priority, no `unverified` task is listed above a `verified` or
  `assumed` one in `ait ls`.
- `ait ls` and the board agree on the state of every task in a fixture that covers
  all three states and a malformed value.
