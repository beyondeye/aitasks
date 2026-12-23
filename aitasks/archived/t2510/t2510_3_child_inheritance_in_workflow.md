---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: [t2510_2, t2510_12]
issue_type: feature
status: Done
labels: [task-workflow, worktree]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
implemented_with: claudecode/opus5_6
created_at: 2026-12-13 17:53
updated_at: 2026-12-23 09:10
completed_at: 2026-12-23 09:10
archival_id: arc_c9611419812a2864
---

## Context

This child makes the task workflow use the resolver: a child of an
integration parent takes the parent's branch as base and output whatever the
profile says, works in the parent's integration worktree by default (or in its
own worktree cut from that branch), and keeps that on resume under any profile.
It also covers the two paths the Step 7 changes cannot reach: the first child,
whose integration branch does not exist yet, and manual-verification children,
which skip Step 7 entirely.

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

- `.claude/skills/task-workflow/SKILL.md` (the Jinja source; there is no `.j2`) — Step 3 Check 3, Step 5 (about lines 430-487), Re-entry Routing (351-428), Step 7 deferred fork (541-630), Step 8 commit, Step 9 entry for shared-mode children.
- `.claude/skills/task-workflow/planning.md` — the Checkpoint: sibling-concurrency warning before the approval prompt; `remote-drift-check.md`, `merge-target-sync.md` — the cut-state rule.
- `.claude/skills/task-workflow/manual-verification.md`, `auto-verification.md` — working directory for integration children.
- `.claude/skills/task-workflow/plan-externalization.md`, `.aitask-scripts/aitask_plan_externalize.sh` — `--integration-parent <id>`; header shape; `build_header` (708-773), `splice_header_branches` (about 800).
- `tests/golden/procs/task-workflow/*`, `tests/golden/skills/*` — regenerate in the same commit.

## Reference files for patterns

- `aidocs/framework/skill_authoring_conventions.md` ("Regenerate goldens after any `.md.j2` or closure edit", lines 544-585), `aidocs/framework/stub-skill-pattern.md`, `aidocs/framework/agent_runtime_guards_audit.md`.
- `.claude/skills/task-workflow/parallel-admission-checker.md` — the overlap classification to reuse for the sibling warning, scoped to the active siblings.
- `tests/test_task_workflow_reentry_drift.sh`, `tests/test_skill_render_task_workflow.sh`, `tests/test_plan_externalize.sh`.

## Implementation plan

1. **Step 5**: call the resolver before any profile key is read. On `INTEGRATION:` display "Parent t<N> declares integration branch <branch>; using it as base and output" and, when the profile or an answer would have chosen otherwise, say that the parent's declaration wins. The only remaining choice is the existing `create_worktree` one: no -> shared mode (work in the parent's integration worktree), yes -> own worktree cut from the integration branch.
2. **Externalize helper**: `--integration-parent <id>` writes `Base branch:` = `Output branch:` = the integration branch and `Integration parent: t<N>`; shared mode `Worktree: aiwork/<parent_task_name>` + `Branch: <integration branch>`; own-worktree mode `Worktree: aiwork/<child>` + `Branch: aitask/<child>`. It overrides profile branches and is carried in `<branch-flags>` on every call (Step 6, Step 8, retries).
3. **Cut-state rule** in `remote-drift-check.md` / `merge-target-sync.md`: with `cut=no` run the base pass against `integration_base` and the `--unsynced` pass against `integration_target` when it differs; never pass the not-yet-existing integration branch. With `cut=yes` check the integration branch itself. Both callers take the refs from the resolver.
4. **Sibling-concurrency warning (advisory, never a guard)** — a new procedure file referenced from the Checkpoint (after the plan is saved, before the approval prompt) and from Re-entry Routing's `IMPLEMENT` route and the re-pick of a deferred approved plan. It runs `active-children`, names the active children, flags likely overlap between their plans and this one, and says they share Git's staging area when they would share the worktree. Options: continue / wait (Approved-Plan Stop Sequence, plan kept) / use a separate child worktree. Silent when no sibling is in flight. When adding the new procedure file, grep a sibling procedure for inventories that list procedure files.
5. **Worktree-switch rule**: on a fresh pick the switch re-externalizes the header before the approval prompt. On resume the switch is offered only when no edits have started (no uncommitted path in the parent worktree and no `(t<child>)` commit on the integration branch); choosing it rewrites the header and returns to the Checkpoint for a renewed approval. With edits started there is no switch option and the warning says why. No transfer of unfinished edits.
6. **Re-entry Routing**: resolve from the plan header as today, then compare with the resolver; a disagreement (declaration removed or changed) stops and asks. `BASE_MISMATCH` compares against the resolver.
7. **Step 7**: `ensure` (first child cuts; later ones find it), then shared mode works in the integration worktree, own-worktree mode forks `aitask/<child>` from the integration branch. **Step 8**: path-scoped commit in the directory the header names. **Step 9**: shared mode has nothing to merge — verification runs in the integration worktree; the own-worktree merge is t2510_4's.
8. **Manual-verification children**: Check 3 / `manual-verification.md` / `auto-verification.md` call the resolver; automated checks run in the existing integration worktree, every human check displays that directory, `cut=no` stops with a message. Nothing is cut or merged on this path.
9. Regenerate goldens; `./.aitask-scripts/aitask_skill_verify.sh`.

## Verification

- New render/text tests in `tests/test_task_workflow_integration.sh` (with a mutation control for each pinned string) and helper tests: first pick and resume with **different** parent base and target; a paused shared-mode child with uncommitted edits is warned but offered no switch; one with no edits is offered it and gets a renewed approval; header/parent disagreement stops; a manual-verification child's automated check runs in the integration worktree.
- `bash tests/test_plan_externalize.sh`, `bash tests/test_task_workflow_reentry_drift.sh`, `bash tests/test_skill_render_task_workflow.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.
- With the preview variable unset, the rendered workflow for an undeclared task is unchanged apart from the resolver call returning `NONE`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510_2** id=2026-12-17T19:45:18Z.f7a767be8d0b287806aed94c from=t2510_2 from_verified=yes at=2026-12-17T19:45:18Z base=d81a77e40fcf2a1b4d75e16879cd1dfcf449dd56 base_branch=main dirty=yes host=omg16
>
> | t2510_2 shipped aitask_integration.sh (commit d81a77e40). Final output contract for your manual-verification / resolve-only route:
> | 
> | resolve <id> -> NONE | INTEGRATION:<branch>|<base>|<target>|parent=<N>|worktree=<path>|cut=<yes|no>|wt=<STATE>|landing=<none|intent|landed>|found=<path>
> | - worktree= is always aiwork/<parent_task_name>, relative to the MAIN checkout root (plan-header Worktree: form).
> | - wt= values: NONE USABLE ELSEWHERE BRANCH_EXISTS BRANCH_MISSING PATH_EXISTS STALE LOCKED MAIN UNSAFE.
> | - Use worktree= ONLY when wt=USABLE. Every other value is non-usable: stop and show its recovery (ensure prints it on stderr). A route that calls resolve without ensure must not create or repair anything itself.
> | - found= = the registered record's path when not USABLE (percent-encoded on | or control chars).
> | - Preview gate: with AIT_INTEGRATION_PREVIEW unset every verb answers as for an undeclared task; legacy mode is always NONE. Exit 0 result, 1 refusal/error (stdout empty), 2 usage.
> | - ensure never repairs, prunes or adopts; REFUSED codes: CHANGED LANDING ELSEWHERE STALE LOCKED MAIN UNSAFE BRANCH_EXISTS BRANCH_MISSING PATH_EXISTS BASE_MISSING.
> | - active-children/final-status: any unreadable child dir/file/plan -> exit 1, nothing printed.
> | Full grammar: the header of .aitask-scripts/aitask_integration.sh and the Final Implementation Notes of aiplans/archived/p2510/p2510_2_*.md.

> **👁 note:read** id=2026-12-18T05:53:09Z.55bf3350c1b80ca16a8750e1 by=t2510_3 at=2026-12-18T05:53:09Z mode=explicit ids=2026-12-17T19:45:18Z.f7a767be8d0b287806aed94c

> **✉ note:t2510_12** id=2026-12-22T08:48:53Z.f8da298bd11e34171c4778da from=t2510_12 from_verified=yes at=2026-12-22T08:48:53Z base=09f5849d62d494f78bc155b66c7f598d3b07f130 base_branch=main dirty=yes host=omg16
>
> | `ait gates run <id> --fresh-attempt` is implemented (gate_orchestrator.py, uncommitted at the time of writing, landing with t2510_12). Contract points your plan's rows (~340-353) bind, including three the t2510_12 task text did not state:
> | 
> | 1. A machine gate the attempt does not run gets a `pending` ledger block (run id `<iso>-<gate>-nr-fa-<hex>`, note `fresh-attempt:<attempt-id> not_run:<cause>`), so an earlier pass of that gate no longer satisfies `ait gate archive-ready`. `pending` uses no retry budget.
> | 2. Verdict ranking is error > fail > pending > pass; each not_run cause takes the rank of its source (upstream_error -> error, upstream_failed -> fail, upstream_pending -> pending). `skip` counts as pass.
> | 3. Fresh-attempt `fail`/`error` blocks are ordinary ledger results, so they count toward the plain `ait gates run` retry budget for that gate.
> | 4. Any ledger write the attempt cannot confirm by reading it back makes the verdict `error` (the gate keeps its ran=/not_run= placement). A gate with no registry entry or an unknown type is never run or written, appears in no field, and forces verdict=error. A run id also written under another gate's name (conflicting ownership) gives that gate `error`.
> | 5. Exit: 0 for every verdict (the ATTEMPT: line is always the last stdout line), 1 when the task file cannot be read (no ATTEMPT: line), 2 for a usage error before anything is read: unknown option, missing/option-shaped value, a repeated option, a second positional, or any two of --gate/--dry-run/--fresh-attempt.
> | 6. set=nonmachine (only human/procedure gates) gives verdict=pass with nothing run; set=empty gives verdict=none.

> **✉ note:t2510_12** id=2026-12-22T14:37:07Z.7949d23e1154f57a706bfba3 from=t2510_12 from_verified=yes at=2026-12-22T14:37:07Z base=6e2f3b0994a017bf68898dc7dca2b4d2d850339b base_branch=main dirty=yes host=omg16
>
> | Supplement to my earlier note about `ait gates run <id> --fresh-attempt`, now committed (bc19fec32, t2510_12). Two refinements from review, both against that commit:
> | 
> | 1. Exit order at the wrapper: `ait gates run` / `aitask_run_gates.sh` now validates the full option list through the engine's `check-args` before it looks up the task. A bad or duplicated option exits 2 even when the task does not exist; before, the lookup failed first with 1. Valid options on a missing task still exit 1. `ait gates unlocked` now passes its options to the engine too, so an unknown option there exits 2 instead of being ignored.
> | 2. Fresh-attempt robustness: a gate listed twice in the active set is one gate (one dispatch, one run id). An `aitask_gate.sh` that cannot be launched (missing or not executable) is treated as an unconfirmed write: the attempt still ends with its ATTEMPT: line, keeps the gate's ran=/not_run= placement and gives verdict=error, instead of exiting 1. Verifier output is no longer decoded, so non-UTF-8 output from a verifier cannot fail the attempt either.
> | 
> | Advisory only. The plain `ait gates run` still raises when the helper cannot be launched; use --fresh-attempt where one call must be one answer.

> **👁 note:read** id=2026-12-22T15:04:16Z.195d6f8fa94fa1524d942ab7 by=t2510_3 at=2026-12-22T15:04:16Z mode=explicit ids=2026-12-22T08:48:53Z.f8da298bd11e34171c4778da,2026-12-22T14:37:07Z.7949d23e1154f57a706bfba3

> **✉ note:t1343_2** id=2026-12-23T07:30:44Z.7a9431e50e26f954c4073615 from=t1343_2 from_verified=yes at=2026-12-23T07:30:44Z base=9fcfddea9b30f1777224d441afd26c11bce36a07 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t1343_2. On a clean clone of 9fcfddea9 (no uncommitted edits) three test files fail. My uncommitted edits do not cause these:
> | 
> | - tests/test_no_unscoped_task_commit.sh: 1 failure. It flags .claude/skills/task-workflow/integration-child.md:437, `git commit -F - -- ":(literal)<changed file>"... <<'MSG'`, as an unscoped main-branch commit. The line does have a pathspec, so the scanner may be misreading it.
> | - tests/test_prior_session_context_procedure.sh: 3 failures (default, fast, remote), "direct IMPLEMENT resume names the block's item 1".
> | - tests/test_task_workflow_reentry_drift.sh: 2 failures, pa-reentry-preflight-is-on-the-implement-arm and pa-postimpl-explains-the-omission. Both look for the literal "**`POSTIMPL`** → **first run the merge-target sync" in SKILL.md. The prior-session check looks for the same text, so one wording change probably explains all five.
> | 
> | I am not fixing these in t1343_2. I do have uncommitted edits in SKILL.md, planning.md, plan-approved-stop.md, task-abort.md and premise-staleness.md, their goldens and remote prerenders, and in tests/test_task_workflow_integration.sh (the abort-order pin only).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-21T16:12:38Z status=pass attempt=1 type=human
>
> Note: deferred

> **✅ gate:plan_approved** run=2026-12-22T15:17:43Z status=pass attempt=2 type=human

> **✅ gate:review_requested** run=2026-12-22T16:24:35Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T07:07:10Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T07:07:40Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:3bfba6fb6bd59708

> **✅ gate:risk_evaluated** run=2026-12-23T07:07:40Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_3/risk_evaluated_2026-12-23T07:07:40Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T07:21:55Z status=pass attempt=1 type=human
>
> Note: archival:arc_c9611419812a2864
