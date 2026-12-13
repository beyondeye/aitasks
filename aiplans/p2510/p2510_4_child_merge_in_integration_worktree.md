---
Task: t2510_4_child_merge_in_integration_worktree.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_4 — child merge in integration worktree

## Context

An own-worktree child must merge into the integration branch without
checking that branch out in the shared root. `aitask_merge_task.sh` runs every
git call of `begin` in the caller's directory and checks `DIRTY_TREE` there, so
running it with the integration worktree as the working directory does exactly
that. This child adds the option, and the branch-explicit cleanup a non-default
integration branch needs.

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

- `.aitask-scripts/aitask_merge_task.sh` — `begin` (188-310), `abort` (484-518), `cleanup` (521-569; today compares the recorded source to `aitask/$task_name` at :545 and removes by task name at :554), `handoff-repair` (809-992), `--list-verdicts` (748-757).
- `.claude/skills/task-workflow/merge-broker.md` — Preconditions (37), Probe (112), Entry (160), Exit (522); `SKILL.md` Step 9 for both child modes.

## Reference

- `aidocs/framework/shell_conventions.md`.
- `tests/test_merge_lock_broker.sh` (`new_repo` :93, `broker` helper, `spawn_anchor`, seams via the marker file), `tests/test_merge_broker_rendered_verdicts.sh` (every verdict needs a row in `merge-broker.md`).
- `validate_worktree_path` in `aitask_plan_externalize.sh` (247) — the path rule to reuse.

## Steps

1. **Pre-phase `[broker_in_worktree_spike]` (risk mitigation, do first).** In a scratch repo: main checkout with a dirty tracked file and HEAD on `main`, a linked worktree on an integration branch, a task branch. Run the root's `aitask_merge_task.sh begin` with the worktree as cwd. Confirm `MERGE_OK`, root HEAD and the dirty file untouched, and that a second `begin` from the root reports `BUSY`. Keep the script as a test. **If it fails, stop and re-plan this child before editing anything.**
2. `--in-worktree <path>` on `begin`, `abort`, `cleanup`, `handoff-repair`: validate (repo-relative, no `..`, charset), require a `USABLE` worktree whose branch is the output branch, then run the verb's git calls there. Without the flag every verb is unchanged.
3. `cleanup --branch <ref>`: compare the recorded source against `<ref>` instead of `aitask/<task_name>` and delegate `aitask_task_worktree.sh remove --branch <ref> --strict` (t2510_2). `TARGET_MISMATCH` and the `CLEANED*` verdicts keep their meaning.
4. `merge-broker.md` + Step 9: an own-worktree child of an integration parent passes `--in-worktree <integration worktree>`; the dirty-root and foreign-worktree rows say why they do not apply to the root here. Regenerate goldens.
5. Add the missing `begin` `PREFLIGHT_FOREIGN_WORKTREE` test (today only `sync-target` has one).

## Verification

- `bash tests/test_merge_lock_broker.sh` (extended): merge with `--in-worktree` leaves root HEAD and a dirty root untouched; the mutex is shared with a root-side `begin`; `cleanup --branch` with a non-default ref; `begin` foreign-worktree case.
- `bash tests/test_merge_lock_concurrency.sh`, `bash tests/test_merge_broker_rendered_verdicts.sh`, `bash tests/test_skill_render_task_workflow.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.
- `shellcheck .aitask-scripts/aitask_merge_task.sh`.

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_4)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_4`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
