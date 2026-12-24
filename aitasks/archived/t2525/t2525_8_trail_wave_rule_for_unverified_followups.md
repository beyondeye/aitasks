---
priority: medium-high
risk_code_health: low
risk_goal_achievement: medium
effort: low
depends: []
issue_type: enhancement
status: Done
labels: [trails, skills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
implemented_with: claudecode/opus5_6
created_at: 2026-12-24 07:59
updated_at: 2026-12-24 18:41
completed_at: 2026-12-24 18:41
archival_id: arc_3cc560a1d082e87d
---

## Goal

Stop implementation trails from putting follow-up tasks in early waves only
because they are small and independent. Agreed with the user on 2026-12-24.

## Why

`/aitask-trail` receives each member's `priority` and `followup_kind`, but its
analysis step (`.claude/skills/aitask-trail/SKILL.md.j2`, "2c: Analyze") uses only
hard dependencies to constrain wave order. Nothing says how priority or an
unverified follow-up should count.

Measured 2026-12-24 on the first version of 23 multi-wave trails (backlog roadmap
excluded, manual-verification tasks left out of the counts):

| | Follow-ups | New work | Follow-up share |
|---|---|---|---|
| Wave 1 | 41 | 34 | 55% |
| Later waves | 64 | 179 | 26% |

Of the 41 in wave 1, 19 are classified as a predecessor of other work and 21 as
`core` or `optional`. 17 sit before new work that has a higher priority and no
recorded dependency on them. Typical reasons are "small and local" or "same
files"; one says the task is "not sitrep work" and "independent of every other
member".

## What to build

- A placement rule at both depths. A follow-up goes before new work only when its
  rationale names the later member it helps and how: it unblocks it, prevents
  rework, or makes its checks trustworthy. Being cheap, independent or in the same
  files is not enough by itself.
- Follow-ups that do not meet it go in a final side-work wave, or are left out
  with a reason where the depth allows exclusions.
- Priority counts among members that dependencies leave free to move. A
  follow-up's priority is treated as a default, not as evidence.
- The proposal shown for confirmation says how many follow-ups were moved to side
  work, so the user can object.
- A follow-up already in progress may stay early.
- **Refresh applies the rule to the whole trail** (user, 2026-12-24). Step 3 of the
  skill says entries with no drift reason "carry over unchanged", so without an
  explicit exception a refresh would keep the old wave order. Add one: refresh
  re-checks the placement of every member that is not landed or in progress, and
  lists the moves in its existing change summary, which the user confirms before
  anything is written. The new rule alone does not make a trail stale; a trail
  that reads `CURRENT` is re-ordered through "Refresh anyway".
- **The re-check uses live priorities**, for new work and follow-ups alike. A member
  whose priority differs from its stored `snapshot.priority` is reconsidered, and
  the change summary names the old and new level beside the move. Hard dependencies
  still win over priority.

**Before the verified state exists.** This task does not wait for t2525_1. Until
t2525_6 switches the rule to the verified state, every task with a `followup_kind`
counts as unverified, and its level is not evidence, with one exception: on refresh,
a level that differs from the trail's stored `snapshot.priority` counts, because
somebody changed it on purpose. Known limit: a follow-up whose level was already
corrected when the trail is first created is still treated as a default. The user
can object to its placement at the confirmation.

## Points the plan must settle

- How to keep a placement the user chose against the rule, so that the next refresh
  does not propose the same move again.
- Whether code can report placements that lack a named beneficiary, as evidence
  for the agent and the user rather than a refusal.
- `aitask-backlog-roadmap` ranks follow-ups on purpose and is out of scope.

## Acceptance

- Trails regenerated for `install-setup` and `sitrep-followups` no longer open with
  follow-ups whose rationale names no beneficiary.
- A follow-up that really unblocks later work still comes first.
- Raising a later member's priority and refreshing proposes an earlier wave when its
  dependencies allow it, and lowering one proposes a later wave.
- Refreshing a trail created before the rule proposes the moves even when those
  members have no drift reason.
- Goldens regenerated; `aidocs/implementation_trail_design.md` and the website
  trail page describe the rule.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T13:44:26Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T13:59:54Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-24T16:38:33Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-24T16:41:49Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e76f23bc8ed3e41b

> **✅ gate:risk_evaluated** run=2026-12-24T16:41:49Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2525_8/risk_evaluated_2026-12-24T16:41:49Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-24T16:42:32Z status=pass attempt=1 type=human
>
> Note: archival:arc_3cc560a1d082e87d
