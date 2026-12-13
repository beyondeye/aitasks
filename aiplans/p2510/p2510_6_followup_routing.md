---
Task: t2510_6_followup_routing.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_6 — followup routing

## Context

Several steps create tasks while a child is being finished. For a child
of an integration parent, where such a task's code can land depends on what it
is about: code that exists only on the integration branch cannot be fixed or
verified on `main` before the final merge. This child adds one routing rule and
wires every spawn site to it.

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

- `.aitask-scripts/aitask_integration.sh` — verb `followup-route <task_id> <kind>` -> `NONE` or `DEFAULT:<child|standalone|after_merge>|parent=<id>`.
- **New** `.claude/skills/task-workflow/followup-routing.md` — the one shared procedure.
- Spawn sites: `upstream-followup.md` (create call about line 67), `manual-verification-followup.md` (101; today skips when `is_child`, line 55), `risk-mitigation-followup.md` Part 2 (389) and Part 3 (527), `.claude/skills/aitask-qa/follow-up-task-creation.md` (30, 53), `.claude/skills/aitask-review/SKILL.md.j2` (189, 206, 221), `.aitask-scripts/aitask_verification_followup.sh` (229), `.aitask-scripts/aitask_archive.sh create_carryover_task` (939, create call 1017).

## Reference

- `.claude/skills/task-workflow/task-creation-batch.md` — child vs parent templates; `followup_kind` is legal with `--parent`, `anchor` / `followup_of` are not.
- `.aitask-scripts/lib/followup_kinds.py` — the kind vocabulary.
- `aitask_create_manual_verification.sh --parent` — how a manual-verification child is created.

## Steps

1. `followup-route`: `NONE` when the task is not a child of an integration parent (or the gate is closed). Defaults by kind: `manual_verification`, `risk_mitigation`, `verification_failure` -> `child`; `upstream_defect` -> `standalone`; other kinds -> `standalone`.
2. `followup-routing.md`: on `NONE` the caller proceeds exactly as today. Otherwise ask (default first): **child of t<parent>** (next free number, depends on the spawning child, the final merge waits for it), **standalone on main** (as today), **standalone after the merge** (`depends: [<parent>]`, picked once the parent has landed). One place states what each route means; no site carries its own copy.
3. Wire each spawn site: resolve the route, then create with the matching template. "Child" uses `mode: child` with `--deps` on the spawning child rather than the previous sibling; a manual-verification child goes through `aitask_create_manual_verification.sh --parent`, so it reaches t2510_3's integration-worktree checklist path. The planning-time aggregate manual-verification sibling of an integration parent takes the same path.
4. The two shell spawn sites (`aitask_verification_followup.sh`, `create_carryover_task`) cannot ask: they take the default route and print which one they took.
5. A risk-mitigation "before" task routed to "child" still has to block the original: keep the existing blocking edge (`depends` + `risk_mitigation_tasks`) and check that Part 2's reconciliation finds a child-shaped mitigation on re-entry.
6. Regenerate goldens; `aitask_skill_verify.sh`.

## Verification

- New `tests/test_integration_followup_routing.sh`: each default by kind; each of the three routes creates the right shape (child number is the next free one, never in-between; `depends` as specified); an undeclared task and a closed gate give `NONE` and today's behaviour at every site.
- `bash tests/test_followup_kind_roundtrip.sh`, `bash tests/test_skill_render_task_workflow.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_6)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_6`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
