---
priority: low
effort: low
depends: [t2510_10]
issue_type: chore
status: Ready
labels: [task-workflow]
gates: [risk_evaluated]
anchor: 600
created_at: 2026-12-13 17:53
updated_at: 2026-12-13 17:53
---

## Context

`aidocs/framework/planning_conventions.md` requires a split plan to end
with a retrospective-evaluation child that depends on all the others.

Part of t2510 (parent integration branch for child tasks). Parent task:
`aitasks/t2510_parent_integration_branch_for_child_tasks.md`.

## Shared design (read first)

The approved design for the whole feature is in the parent plan,
`aiplans/p2510_parent_integration_branch_for_child_tasks.md` (sections **Decisions**, **Design / Shape**, **Rollout**,
**Review concerns addressed**). It is the source of truth; this task implements
one slice of it. The rules every slice must respect:

- **Fields** (parent tasks only): `integration_branch`, `integration_base`,
  `integration_target` (branch names), and the workflow-written records
  `integration_intent` and `integration_landed` (`<full sha> @ YYYY-MM-DD HH:MM`).
  Children never carry them; they look the parent up.
- **One resolver**: `./.aitask-scripts/aitask_integration.sh resolve <task_id>`
  prints `NONE` or
  `INTEGRATION:<branch>|<base>|<target>|parent=<id>|worktree=<path>|cut=<yes|no>`.
  Scripts and skills never re-derive the mode.
- **Rollout gate**: until t2510_9 lands, `resolve` answers `NONE` unless
  `AIT_INTEGRATION_PREVIEW=1`, and the setters refuse. Every child lands on
  `main` on its own, so nothing here may change behaviour for a real project
  while the gate is closed. Add a test that, without the variable, a declared
  parent behaves exactly like an undeclared one.
- **Legacy mode** (task data on the code branch): integration branches are
  refused and `resolve` answers `NONE`.
- **Tasks without the declaration behave exactly as today.**

## Key files to modify

- No code is expected. Findings become tasks or notes.

## Reference files for patterns

- Parent plan and every archived sibling plan in `aiplans/archived/p2510/` (Final Implementation Notes, deviations, upstream defects).
- Parent task acceptance criteria.

## Implementation plan

1. For each acceptance criterion of t2510, name the test that proves it (from t2510_8's table) or record the gap.
2. Pre-registered questions, answered from the archived plans and the tree: did the preview gate hold in every interval (any commit where a declared parent could have been used early)? Did the single lock namespace cause any lock to be missed? Is the advisory sibling warning's overlap judgement useful or noise? Were the three follow-up routes all used as designed? Is anything left that only works for the default branch name?
3. Collect deviations and deferred items from every sibling plan; each gets a disposition: new task, note to an existing task, or explicitly dropped with a reason.
4. Send t600 a note (`/aitask-note 600 --from 2510_11`) that integration branches are available and how to declare one.

## Verification

- The retrospective is written into this task's plan (Final Implementation Notes); every open item has a task id, a note id or a stated reason.
