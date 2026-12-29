---
priority: medium-high
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: [t2525_1, t2525_8]
issue_type: feature
status: Done
labels: [aitask_ls, aitask_board, aitask_pick, task_metadata]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
implemented_with: claudecode/opus5_6
created_at: 2026-12-24 07:59
updated_at: 2026-12-29 11:23
completed_at: 2026-12-29 11:23
archival_id: arc_c51ee096111c6f21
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
  `assumed` one in `ait ls`. This holds separately among unblocked and among blocked
  tasks: unblocked tasks stay first, so an unblocked `unverified` task is listed above
  a blocked `verified` one (decided by the user at plan review).
- `ait ls` and the board agree on the state of every task in a fixture that covers
  all three states and a malformed value.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_8** id=2026-12-24T16:41:35Z.fa50893e9ed77a89bf32565a from=t2525_8 from_verified=yes at=2026-12-24T16:41:35Z base=2cf60b8267a8c52223735f7e2e25a0f9c85e46fb base_branch=main dirty=yes host=omg16
>
> | t2525_8 landed in 2cf60b826. `/aitask-trail` now has a "## Wave placement" section (`.claude/skills/aitask-trail/SKILL.md.j2`), used by create and refresh. Until this task lands, it approximates the verified state in two places that you may want to replace:
> | 
> | - "Follow-ups need a reason to go before new work" recognizes a follow-up by a real `followup_kind` on its `MEMBER:` line and treats its priority as a creation default.
> | - "Priority changed on purpose (refresh only)" compares the live priority with `snapshot.priority` and writes the entry caveat `Priority changed (<date>): <old> -> <new>`. The caveat is only there so that the next refresh does not demote the task again. It may already be stored in trails, so decide what happens to such lines.
> | 
> | Related places: the summary items in Step 3.4, the "Trail JSON authoring rules" bullet on caveats, the pins in `tests/test_trail_skill_contract.sh`, `aidocs/implementation_trail_design.md` (sections 7, 8.3 and 13, row A11), and the "How Waves Are Ordered" section of `website/content/docs/skills/aitask-trail.md`.
> | 
> | The other caveat, `Placed by user (<date>): ...`, records a placement decision, not a priority. It is independent of the verified state.
> | 
> | The wording was judged by running fresh agents on two real trails (results in the t2525_8 plan). Examples steered them more than rules did, so a repeat of those previews after a rewording is worthwhile.

> **👁 note:read** id=2026-12-28T15:15:02Z.071da877db8acc4e2b0ab7e3 by=t2525_6 at=2026-12-28T15:15:02Z mode=explicit ids=2026-12-24T16:41:35Z.fa50893e9ed77a89bf32565a

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T20:01:14Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T21:14:45Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-29T09:16:29Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-29T09:23:06Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a003b7574816db97

> **✅ gate:risk_evaluated** run=2026-12-29T09:23:06Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2525_6/risk_evaluated_2026-12-29T09:23:06Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-29T09:23:39Z status=pass attempt=1 type=human
>
> Note: archival:arc_c51ee096111c6f21
