---
Task: t2510_8_e2e_acceptance_under_preview.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_8 — e2e acceptance under preview

## Context

Before the mode is switched on, one scripted run must show the pieces
work together on a real repository layout. It runs with the preview variable
set in its own scratch project, so nothing in a real project changes.

Design source of truth: `aiplans/p2510_parent_integration_branch_for_child_tasks.md`. Line numbers below were read on
2026-12-13 and will have drifted — locate by name.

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

## Files

- **New** `tests/test_integration_e2e.sh` (bash, self-contained; opt into the file-backed counters if test bodies run in subshells).
- Fixes found here go to the owning child's code; if that child is already archived, fix here and record it in the plan.

## Reference

- Parent task `aitasks/t2510_parent_integration_branch_for_child_tasks.md` — the acceptance criteria list; every item needs a named assertion.
- `tests/lib/run_tmpdir.sh`, `tests/lib/asserts.sh`, `tests/lib/test_scaffold.sh`; CLAUDE.md "Testing" (subshell counters, `/tmp` leaks).
- Archived sibling plans in `aiplans/archived/p2510/` — the verbs' real argv; copy them, do not re-derive.

## Steps

1. Scratch project with a separate task-data branch, a bare origin, and base different from target (`develop` -> `main`).
2. Drive the helpers the workflow calls, in workflow order (the skill text itself is covered by render tests): declare the parent; child A shared mode (`ensure` cuts from base, commit lands on the integration branch, root HEAD never moves); child B shared mode with A archived; child C own-worktree mode merged with `--in-worktree` while the root is dirty; a follow-up child routed by `followup-route`; a manual-verification child whose automated check passes in the integration worktree and **fails on `main`** (the control); a resume of a child under a different profile keeping the header's mode.
3. Final merge: refused while a child is pending; refused with a dirty root and the parent stays in flight; then the full path — sync, verify, `final-land`, `integration_landed`, cleanup, archive — and `main` holds every child's commit only now.
4. Assert throughout: the main checkout's branch never changes; nothing reaches the target before the final merge; the parent is archived only after it.
5. One acceptance-criterion-to-assertion table in the plan's Final Implementation Notes.
6. **Session death during a landing** (deferred from t2510_5 by the user on 2026-12-28; the gap stays open only while the preview gate exists). Force it with files and signals, never with sleeps: stop the landing's git process while it writes (for example with a slow smudge filter), kill the session process and `final-land`, let another task take over the dead merge reservation, merge and release it. Then try to create a child, and let the old git process finish. Assert whether a child was admitted beside a completed landing, and whether both merges are intact. If the gap shows, pin it as a **known gap**; do not hide it. Read first: the inherited writer lock in t2542_1, if its experiments have run, and t2629, which has the same pattern in the gate ledger. Neither is a dependency.

## Verification

- `bash tests/test_integration_e2e.sh` passes; `bash tests/run_shell_test.sh tests/test_integration_e2e.sh` reports no leftovers.
- Negative controls: with the preview variable unset the same script's declared parent behaves as an ordinary parent (auto-archived with its last child).
- **Acceptance criterion — session death during a landing:** the test of implementation step 6 exists, is deterministic, and states its result (gap shown or closed). The result is in the plan's Final Implementation Notes and was sent to t2510_9 with `./ait note`.

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_8)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_8`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
