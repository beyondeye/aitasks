---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: [t2510_5]
issue_type: feature
status: Done
labels: [task-workflow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
implemented_with: claudecode/opus5_6
created_at: 2026-12-13 17:53
updated_at: 2026-12-29 18:14
completed_at: 2026-12-29 18:14
archival_id: arc_a239d5c47e45a587
---

## Context

Several steps create tasks while a child is being finished. For a child
of an integration parent, where such a task's code can land depends on what it
is about: code that exists only on the integration branch cannot be fixed or
verified on `main` before the final merge. This child adds one routing rule and
wires every spawn site to it.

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

- `.aitask-scripts/aitask_integration.sh` — verb `followup-route <task_id> <kind>` -> `NONE` or `DEFAULT:<child|standalone|after_merge>|parent=<id>`.
- **New** `.claude/skills/task-workflow/followup-routing.md` — the one shared procedure.
- Spawn sites: `upstream-followup.md` (create call about line 67), `manual-verification-followup.md` (101; today skips when `is_child`, line 55), `risk-mitigation-followup.md` Part 2 (389) and Part 3 (527), `.claude/skills/aitask-qa/follow-up-task-creation.md` (30, 53), `.claude/skills/aitask-review/SKILL.md.j2` (189, 206, 221), `.aitask-scripts/aitask_verification_followup.sh` (229), `.aitask-scripts/aitask_archive.sh create_carryover_task` (939, create call 1017).

## Reference files for patterns

- `.claude/skills/task-workflow/task-creation-batch.md` — child vs parent templates; `followup_kind` is legal with `--parent`, `anchor` / `followup_of` are not.
- `.aitask-scripts/lib/followup_kinds.py` — the kind vocabulary.
- `aitask_create_manual_verification.sh --parent` — how a manual-verification child is created.

## Implementation plan

1. `followup-route`: `NONE` when the task is not a child of an integration parent (or the gate is closed). Defaults by kind: `manual_verification`, `risk_mitigation`, `verification_failure` -> `child`; `upstream_defect` -> `standalone`; other kinds -> `standalone`.
2. `followup-routing.md`: on `NONE` the caller proceeds exactly as today. Otherwise ask (default first): **child of t<parent>** (next free number, depends on the spawning child, the final merge waits for it), **standalone on main** (as today), **standalone after the merge** (`depends: [<parent>]`, picked once the parent has landed). One place states what each route means; no site carries its own copy.
3. Wire each spawn site: resolve the route, then create with the matching template. "Child" uses `mode: child` with `--deps` on the spawning child rather than the previous sibling; a manual-verification child goes through `aitask_create_manual_verification.sh --parent`, so it reaches t2510_3's integration-worktree checklist path. The planning-time aggregate manual-verification sibling of an integration parent takes the same path.
4. The two shell spawn sites (`aitask_verification_followup.sh`, `create_carryover_task`) cannot ask: they take the default route and print which one they took.
5. A risk-mitigation "before" task routed to "child" still has to block the original: keep the existing blocking edge (`depends` + `risk_mitigation_tasks`) and check that Part 2's reconciliation finds a child-shaped mitigation on re-entry.
6. Regenerate goldens; `aitask_skill_verify.sh`.

## Verification

- New `tests/test_integration_followup_routing.sh`: each default by kind; each of the three routes creates the right shape (child number is the next free one, never in-between; `depends` as specified); an undeclared task and a closed gate give `NONE` and today's behaviour at every site.
- `bash tests/test_followup_kind_roundtrip.sh`, `bash tests/test_skill_render_task_workflow.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510_5** id=2026-12-28T15:43:07Z.1bd9818b318689b30c5f5547 from=t2510_5 from_verified=yes at=2026-12-28T15:43:07Z base=8c17d1b7412ddd3eb899d9cf0805abb545f5815c base_branch=main dirty=yes host=omg16
>
> | Child ID reuse: please cover this as part of your child-numbering requirement ("the next free one, never in-between"). The user asked for this deferral at the final review of t2510_5; t2510_5 does not change child numbering.
> | 
> | What happens
> | - `get_next_child_number` in `.aitask-scripts/aitask_create.sh` reads active children, loose archived children and the single legacy bundle in `$ARCHIVE_FILE` (`old.tar.zst` / `old.tar.gz`). It does not read the numbered bundles that `ait zip-old` writes. After bundling, a new child can get the number of an archived one.
> | - `archived_children` in `.aitask-scripts/aitask_integration.sh` (t2510_5) does read the numbered bundles, but removes duplicates by child id (`sort -u`). The second child with the same id therefore changes nothing in the `CHILDREN:` line of `final-status`.
> | - Reproduced in review: approve, `ait zip-old`, create a new child, which gets the used id, and archive it. The earlier approval and the `VERIFY_KEY` stayed valid, although the set of children had changed. (The key also contains the integration commit, so a new child that lands a commit still changes it.)
> | 
> | What was asked for
> | 1. Allocate child numbers with the bundles in view, reusing the archive utilities. `archived_children` shows the reads: `archive_path_for_id` for the numbered bundle and `_archive_list_checked` for its listing. An unreadable bundle should be an error, never a lower number.
> | 2. Refuse ambiguous archived identities: two different archived children with one id must not count as one child. The same child can be seen both loose and bundled while `ait zip-old` runs, which is why that function reads loose, bundled, loose. That case is not ambiguous.
> | 3. A regression for the complete sequence: archive a child, approve, `ait zip-old`, create and archive another child. Its id must be new, and the old approval must no longer land (`CHILDREN_CHANGED`).
> | 
> | `tests/test_integration_final_merge.sh` has the fixtures (`ready_family`, `approve`, `mk_child`, group `children`). Line numbers are left out because t2510_5 is about to be committed.

> **👁 note:read** id=2026-12-28T19:59:18Z.809ed7e313e200319ceb1c69 by=t2510_6 at=2026-12-28T19:59:18Z mode=explicit ids=2026-12-28T15:43:07Z.1bd9818b318689b30c5f5547

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-29T10:01:48Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-29T10:57:09Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-29T15:13:46Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-29T16:14:09Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:4fc6f9bfcd143123

> **✅ gate:risk_evaluated** run=2026-12-29T16:14:09Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_6/risk_evaluated_2026-12-29T16:14:09Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-29T16:14:44Z status=pass attempt=1 type=human
>
> Note: archival:arc_a239d5c47e45a587
