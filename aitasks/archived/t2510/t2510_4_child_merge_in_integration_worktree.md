---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: [t2510_3]
issue_type: feature
status: Done
labels: [task-workflow, worktree, git]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
implemented_with: claudecode/opus5_6
created_at: 2026-12-13 17:53
updated_at: 2026-12-24 19:09
completed_at: 2026-12-24 19:09
archival_id: arc_21e07f08adb4018d
---

## Context

An own-worktree child must merge into the integration branch without
checking that branch out in the shared root. `aitask_merge_task.sh` runs every
git call of `begin` in the caller's directory and checks `DIRTY_TREE` there, so
running it with the integration worktree as the working directory does exactly
that. This child adds the option, and the branch-explicit cleanup a non-default
integration branch needs.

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

- `.aitask-scripts/aitask_merge_task.sh` — `begin` (188-310), `abort` (484-518), `cleanup` (521-569; today compares the recorded source to `aitask/$task_name` at :545 and removes by task name at :554), `handoff-repair` (809-992), `--list-verdicts` (748-757).
- `.claude/skills/task-workflow/merge-broker.md` — Preconditions (37), Probe (112), Entry (160), Exit (522); `SKILL.md` Step 9 for both child modes.

## Reference files for patterns

- `aidocs/framework/shell_conventions.md`.
- `tests/test_merge_lock_broker.sh` (`new_repo` :93, `broker` helper, `spawn_anchor`, seams via the marker file), `tests/test_merge_broker_rendered_verdicts.sh` (every verdict needs a row in `merge-broker.md`).
- `validate_worktree_path` in `aitask_plan_externalize.sh` (247) — the path rule to reuse.

## Implementation plan

1. **Pre-phase `[broker_in_worktree_spike]` (risk mitigation, do first).** In a scratch repo: main checkout with a dirty tracked file and HEAD on `main`, a linked worktree on an integration branch, a task branch. Run the root's `aitask_merge_task.sh begin` with the worktree as cwd. Confirm `MERGE_OK`, root HEAD and the dirty file untouched, and that a second `begin` from the root reports `BUSY`. Keep the script as a test. **If it fails, stop and re-plan this child before editing anything.**
2. `--in-worktree <path>` on `begin`, `abort`, `cleanup`, `handoff-repair`: validate (repo-relative, no `..`, charset), require a `USABLE` worktree whose branch is the output branch, then run the verb's git calls there. Without the flag every verb is unchanged.
3. `cleanup --branch <ref>`: compare the recorded source against `<ref>` instead of `aitask/<task_name>` and delegate `aitask_task_worktree.sh remove --branch <ref> --strict` (t2510_2). `TARGET_MISMATCH` and the `CLEANED*` verdicts keep their meaning.
4. `merge-broker.md` + Step 9: an own-worktree child of an integration parent passes `--in-worktree <integration worktree>`; the dirty-root and foreign-worktree rows say why they do not apply to the root here. Regenerate goldens.
5. Add the missing `begin` `PREFLIGHT_FOREIGN_WORKTREE` test (today only `sync-target` has one).

## Verification

- `bash tests/test_merge_lock_broker.sh` (extended): merge with `--in-worktree` leaves root HEAD and a dirty root untouched; the mutex is shared with a root-side `begin`; `cleanup --branch` with a non-default ref; `begin` foreign-worktree case.
- `bash tests/test_merge_lock_concurrency.sh`, `bash tests/test_merge_broker_rendered_verdicts.sh`, `bash tests/test_skill_render_task_workflow.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.
- `shellcheck .aitask-scripts/aitask_merge_task.sh`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2542** id=2026-12-17T22:03:20Z.f1ad67079e74cad8d861b664 from=t2542 at=2026-12-17T22:03:20Z base=8aa0e8148490c61bbdeceac794d6b11deab13588 base_branch=main dirty=yes host=omg16
>
> | Coordination from t2542 (merge in a clean workspace, publish to a dirty root). Plan approved 2026-12-18; nothing implemented yet.
> | 
> | t2542_2 plans a general `--in-worktree <path>` option on aitask_merge_task.sh: each verb runs its git calls in <path>. Its test suite covers your case explicitly: an attached branch checked out in an integration worktree, where no publish step is needed. If it lands first, use that option here instead of adding your own.
> | 
> | Caveat: t2542_1 opens with a decision gate (a checkout-safety spike against an ordinary `git switch` in the root). If the gate fails, t2542_2-4 do not run and this option will not come from t2542. Check t2542_2's status before you rely on it.
> | 
> | Plans: aiplans/p2542_merge_workspace_publish_without_clean_root.md, aiplans/p2542/p2542_2_merge_workspace_in_worktree.md

> **👁 note:read** id=2026-12-23T11:24:12Z.e05954399ff8e018869887f8 by=t2510_4 at=2026-12-23T11:24:12Z mode=explicit ids=2026-12-17T22:03:20Z.f1ad67079e74cad8d861b664

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T08:03:58Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T08:20:36Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-24T16:56:40Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-24T17:09:51Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:08f49117d9aa63de

> **✅ gate:risk_evaluated** run=2026-12-24T17:09:51Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_4/risk_evaluated_2026-12-24T17:09:51Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-24T17:10:24Z status=pass attempt=1 type=human
>
> Note: archival:arc_21e07f08adb4018d
