---
Task: t2510_9_activate_integration_mode.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_9 — activate integration mode

## Context

Every consumer has landed and the end-to-end run passes. This child
switches the mode on: it removes the preview gate, opens the setters, and adds
the one user-facing way to declare an integration branch — a question when a
parent is split into children.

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

- `.aitask-scripts/aitask_integration.sh`, `aitask_update.sh`, `aitask_create.sh` — remove the `AIT_INTEGRATION_PREVIEW` gate; the legacy-mode refusal stays.
- `.claude/skills/task-workflow/planning.md` — the split flow (child creation block, about lines 242-316).
- Every test that sets the variable.

## Reference

- `aidocs/framework/planning_conventions.md` rule 7 (planning is read-only: decide in planning, write at the post-approval funnel) — pattern `planning-cross-repo.md` + `cross-repo-child-assignment.md`.
- `.claude/skills/task-workflow/profiles.md` — where the parent's resolved base / output come from.

## Steps

0. **Before anything else — the session-death gap.** Read t2510_8's result for *session death during a landing* (a landing whose session dies can leave a git process writing while another task merges or a child is created). Do not remove the preview gate until this plan contains one of: the change that closed the gap, with t2510_8's test passing as closed; or the user's explicit decision to accept the risk, with its date and the test result it was based on. Ask with a NON-SKIPPABLE question that shows that result. Without either, the gate stays and this task stops here.
1. Remove the gate and every reference; add a test that `grep -r AIT_INTEGRATION_PREVIEW` over `.aitask-scripts/`, `.claude/`, `tests/` finds nothing.
2. `planning.md` split flow: after the user chooses to create child tasks, ask "Should the children share an integration branch that lands on <output> once, after the last child?" (default: no). On yes, record post-approval — with the children's creation — `integration_branch` (default `aitask/<parent_task_name>`), `integration_base` and `integration_target` from the parent's Step 5 resolution (profile `base_branch` / `output_branch`, else the user's answer, else the primary branch).
3. Refuse the cross-repo combination (`xdeprepo` set, or `cross_repo_planned`) with a clear message; in legacy mode do not ask at all and say why in one line.
4. `ait update --integration-branch …` on an existing parent with children: allowed only while no child is `Implementing` or archived; otherwise refuse and say why.
5. Re-run `tests/test_integration_e2e.sh` and every integration test without the variable. Regenerate goldens; `aitask_skill_verify.sh`.

## Verification

- All `tests/test_integration_*.sh` pass with the variable absent from the tree.
- `bash tests/test_skill_render_task_workflow.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.
- Manual: split a throwaway parent in a scratch project, answer yes, pick the first child, confirm the display line and the plan header.
- **Acceptance criterion — session-death gap:** this task's plan contains the documented fix or the user's explicit risk acceptance of implementation step 0, written before the preview gate was removed.

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_9)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_9`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
