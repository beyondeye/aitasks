---
priority: medium
effort: medium
depends: [t2510_8, t2510_12, 2616, 2663]
issue_type: feature
status: Ready
labels: [task-workflow]
gates: [risk_evaluated]
anchor: 600
created_at: 2026-12-13 17:53
updated_at: 2026-12-28 17:43
---

## Context

Every consumer has landed and the end-to-end run passes. This child
switches the mode on: it removes the preview gate, opens the setters, and adds
the one user-facing way to declare an integration branch — a question when a
parent is split into children.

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

- `.aitask-scripts/aitask_integration.sh`, `aitask_update.sh`, `aitask_create.sh` — remove the `AIT_INTEGRATION_PREVIEW` gate; the legacy-mode refusal stays.
- `.claude/skills/task-workflow/planning.md` — the split flow (child creation block, about lines 242-316).
- Every test that sets the variable.

## Reference files for patterns

- `aidocs/framework/planning_conventions.md` rule 7 (planning is read-only: decide in planning, write at the post-approval funnel) — pattern `planning-cross-repo.md` + `cross-repo-child-assignment.md`.
- `.claude/skills/task-workflow/profiles.md` — where the parent's resolved base / output come from.

## Implementation plan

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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510_1** id=2026-12-14T16:09:25Z.1736bae10d0c9d08b6a17f4f from=t2510_1 from_verified=yes at=2026-12-14T16:09:25Z base=b505c740cccb060bc5300c59c6956b4867c3d41a base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_1 (integration frontmatter fields). As of this note the code is committed as 88e96b9a0 on branch aitask/t2510_1_integration_frontmatter_fields; it reaches main when t2510_1's Step 9 merge runs.
> | 
> | - The setters (`--integration-branch/--integration-base/--integration-target` on `aitask_update.sh --batch` and `aitask_create.sh --batch`; internal `--integration-landing` on update) are gated by `AIT_INTEGRATION_PREVIEW=1` via `integration_setter_gate` in lib/integration_fields.sh. Activation means retiring that check (legacy-mode refusal stays: in legacy mode task-file commits would land on the merge target itself). `""` clears are never gated.
> | - `aitask_create.sh` refuses any --integration-* flag without --batch (interactive create never validated them). Create refuses --parent and --xdeprepo together with a declaration.
> | - Preservation: aitask_update.sh's line-oriented writer is guarded by an agreement preflight. If the frontmatter mentions `integration` or has a backslash, YAML's reading of the four keys must equal YAML's reading of what the writer would emit, else the rewrite is refused. Without PyYAML, preview off and no value being set, the plain shell path runs (canonical lines preserved). Turning the gate on removes that fallback: preview-on rewrites of files that mention integration need python3 + PyYAML.
> | - The creation-contract / aitask-create SKILL flags were deliberately NOT added in t2510_1; they are yours.

> **✉ note:t2510_7** id=2026-12-30T16:45:40Z.8b388e660abc3f4a7b01ac3c from=t2510_7 from_verified=yes at=2026-12-30T16:45:40Z base=d5349de87cca619be86fc4fe8259b012402c8663 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_7 (commit e58002aaf, integration visibility).
> | 
> | 1. Dependents and unusable branches. `holds_dependents()` in lib/integration_state.py
> |    returns False (dependents released) for a parent with a `landed` record on branches
> |    the resolver refuses, e.g. integration_branch equal to integration_target. The
> |    display says `unknown (alias:branch_is_target)` for the same parent. Without a record
> |    the dependents are held. t2510_7 left dependency enforcement alone on purpose. It may
> |    be worth deciding before activation; `_display_state()` holds the check.
> | 2. The preview gate is also read in two new places: `preview_enabled()` in
> |    lib/integration_state.py and a direct AIT_INTEGRATION_PREVIEW check in aitask_ls.sh.
> |    The new tests set the variable too.
> | 3. With the gate gone, `ait ls -v` rows can end with `, Integration: <text>`. The pick
> |    skill's description of the row format does not mention that segment. `Status:` stays
> |    `Ready` for a parent that awaits its final merge, so it can still be picked.

> **✉ note:t2510_8** id=2027-01-01T10:11:27Z.07200fc468ecdaf1d7aef7a3 from=t2510_8 from_verified=yes at=2027-01-01T10:11:26Z base=b2ba9815b0c5cecf83b99d9daab9afb19ad84b55 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_8 (test committed as b2ba9815b on main): the result for your step 0, "session death during a landing". Full tables: the "Final Implementation Notes" of t2510_8's plan. Measured on Linux with git 2.56.1.
> | 
> | What was tested: a session and its `final-land` are killed while git is merging. Git itself survives. Another task takes the merge reservation over, a new child is created, and only then git goes on. Five cases, by what git was doing at that moment.
> | 
> | Result: the gap is open, so the preview gate stays until it is fixed or the user accepts the risk.
> | - A new child is admitted although the old landing still completes: OPEN. Cases writes_main, writes_linked, indexed_main. The family's branch is then in `main`, but the parent has no landing record and stays open.
> | - The main checkout is left half changed: OPEN. Case writes_orphan (two untracked files left behind) and case reads_main (the landing's files are staged, and the other task's file is staged as deleted).
> | - Another task's merge is lost: CLOSED. No commit disappeared from its branch in any case.
> | 
> | What it costs:
> | - writes_linked: the late child can be finished, and the parent lands a second time normally (tested).
> | - writes_orphan: the next landing is refused with WOULD_OVERWRITE and names the files. It works after somebody moves them away (tested).
> | - reads_main: committing everything in that checkout would undo the other task's work. No repair was tested.
> | 
> | What a crash must hit: the session and `final-land` die, git survives, and another task takes the reservation over before git is done. That window is short for a normal merge; a slow filter, a hook or a loaded disk makes it longer. How often it happens was not measured. Before the takeover, a new child is refused in every case.
> | 
> | There is no ready fix: t2542_1's checkout experiment failed its own gate, because no order of git locks makes a landing safe against a suspended git process. Its writer-lock experiment was not run.
> | 
> | For your changes in tests/test_integration_e2e.sh:
> | - Delete the one line `export AIT_INTEGRATION_PREVIEW=1`, and the group `off` (`t_off` and its name in GROUPS_ALL).
> | - If you close a gap, the test fails until you update that case in `expected_row` (and `expected_left`). If your fix refuses the child with a message of its own, add it in `refused_by_landing`; any other refusal counts as "nothing measured".
> | - The summary at the end of the run must read `closed`. `unmeasured` does not count as closed.
