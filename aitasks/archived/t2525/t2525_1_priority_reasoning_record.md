---
priority: high
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: feature
status: Done
labels: [task_metadata, sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
implemented_with: claudecode/opus5_6
created_at: 2026-12-14 10:35
updated_at: 2026-12-24 19:05
completed_at: 2026-12-24 19:05
archival_id: arc_dbbe1e0f4da07c30
---

## Goal

Give a task's priority a recorded reason and the date the user confirmed it, so a
level is never a bare word. Everything lives in the task's frontmatter.

## What to build

- **Four optional frontmatter fields beside `priority`**, treated as one group:
  - `priority_reasons`: one or more kinds from a small fixed vocabulary, with one
    source in code. Orthogonal to `issue_type` and `followup_kind`;
  - `priority_explanation`: one line of free text;
  - `priority_verified_at: YYYY-MM-DD HH:MM`: when the user last confirmed this
    priority. A date, not a flag, because priority is relative and ages, and because
    `ait stats` (t2525_7) needs to know when a task became verified;
  - `priority_changed_at`: a change stamp for code, UTC milliseconds plus a random
    suffix, renewed by every write to the group.
- **Flags on `ait update`** to set and clear the reasons, the explanation and the
  verification date. Skills use them after the user has confirmed.
- **Board**: Save with a changed priority sets the verification date. Save, Commit
  and Revert otherwise work as before.
- **One consistency rule.** A write that changes the group clears the verification
  date unless it sets one. A changed level also drops the old reasons and
  explanation, unless the same call sets them.
- **Sync**: the latest priority change wins, whoever made it, and the whole group
  comes from that side.
- **One shared state reader** that every consumer uses (t2525_6, t2525_7, t2525_8):
  - `verified` — a valid `priority_verified_at`;
  - `unverified` — no date and a `followup_kind`;
  - `assumed` — no date and no `followup_kind`. Existing tasks are not stamped
    in bulk, since that would claim a check nobody made.

  A malformed date is never read as `verified`. This task ships it in Python;
  t2525_6, the first bash user, adds the bash version.

## Decisions already taken (with the user, 2026-12-24)

- Simplicity and low maintenance cost are the first design criteria.
- **No priority history**, no recorded recommendations and no separate writer. Older
  values are in git. This replaces the 2026-12-14 decision to keep a dated history in
  a separate store.
- **Every assessment is fresh.** Earlier levels and earlier reasoning carry no weight;
  only standing preferences (t2525_3) influence later assessments.
- `priority_verified_at` is a frontmatter field, not a gate (reasons in the
  parent's 2026-12-24 extension).
- Only the board infers a user decision from a priority edit. Neither the interactive
  nor the batch `ait update` does.
- Pending assessments are not part of this record; they are sitrep items (t2525_2).
- The limits that follow from this are listed in the plan ("What we give up").

## Acceptance

- Reason kinds, explanation and verification date can be set, updated and cleared on
  a task; an unknown kind and a malformed date are refused.
- Changing a priority in the board and saving makes the state read `verified`.
  Changing it with `ait update` without the date flag does not, in either mode.
- Two machines that change the same priority converge on the later change after a
  sync, also within one minute and after later unrelated edits, and never on a mix of
  both.
- The fields survive every other write to the task file.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T13:29:22Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T14:19:22Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-24T16:55:46Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-24T17:05:33Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:57d5858338a5ae4d

> **✅ gate:risk_evaluated** run=2026-12-24T17:05:33Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2525_1/risk_evaluated_2026-12-24T17:05:33Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-24T17:07:23Z status=pass attempt=1 type=human
>
> Note: archival:arc_dbbe1e0f4da07c30
