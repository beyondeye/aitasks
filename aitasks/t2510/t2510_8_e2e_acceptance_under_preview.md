---
priority: medium
effort: medium
depends: [t2510_7]
issue_type: test
status: Ready
labels: [task-workflow, git]
gates: [risk_evaluated]
anchor: 600
created_at: 2026-12-13 17:53
updated_at: 2026-12-13 17:53
---

## Context

Before the mode is switched on, one scripted run must show the pieces
work together on a real repository layout. It runs with the preview variable
set in its own scratch project, so nothing in a real project changes.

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

- **New** `tests/test_integration_e2e.sh` (bash, self-contained; opt into the file-backed counters if test bodies run in subshells).
- Fixes found here go to the owning child's code; if that child is already archived, fix here and record it in the plan.

## Reference files for patterns

- Parent task `aitasks/t2510_parent_integration_branch_for_child_tasks.md` — the acceptance criteria list; every item needs a named assertion.
- `tests/lib/run_tmpdir.sh`, `tests/lib/asserts.sh`, `tests/lib/test_scaffold.sh`; CLAUDE.md "Testing" (subshell counters, `/tmp` leaks).
- Archived sibling plans in `aiplans/archived/p2510/` — the verbs' real argv; copy them, do not re-derive.

## Implementation plan

1. Scratch project with a separate task-data branch, a bare origin, and base different from target (`develop` -> `main`).
2. Drive the helpers the workflow calls, in workflow order (the skill text itself is covered by render tests): declare the parent; child A shared mode (`ensure` cuts from base, commit lands on the integration branch, root HEAD never moves); child B shared mode with A archived; child C own-worktree mode merged with `--in-worktree` while the root is dirty; a follow-up child routed by `followup-route`; a manual-verification child whose automated check passes in the integration worktree and **fails on `main`** (the control); a resume of a child under a different profile keeping the header's mode.
3. Final merge: refused while a child is pending; refused with a dirty root and the parent stays in flight; then the full path — sync, verify, `final-land`, `integration_landed`, cleanup, archive — and `main` holds every child's commit only now.
4. Assert throughout: the main checkout's branch never changes; nothing reaches the target before the final merge; the parent is archived only after it.
5. One acceptance-criterion-to-assertion table in the plan's Final Implementation Notes.

## Verification

- `bash tests/test_integration_e2e.sh` passes; `bash tests/run_shell_test.sh tests/test_integration_e2e.sh` reports no leftovers.
- Negative controls: with the preview variable unset the same script's declared parent behaves as an ordinary parent (auto-archived with its last child).
