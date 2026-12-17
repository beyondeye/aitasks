---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: [t2510_1]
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
implemented_with: claudecode/opus5_5
created_at: 2026-12-13 17:53
updated_at: 2026-12-18 00:16
completed_at: 2026-12-18 00:16
archival_id: arc_08955e2be798f073
---

## Context

Everything else in the feature asks one helper whether a task is in
integration mode. This child adds that helper, the idempotent cut of the
integration branch and worktree, the branch-explicit worktree classifier it
needs, and one lock namespace for the whole repository — without which a session
working inside a linked worktree takes different locks than the root.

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

- **New** `.aitask-scripts/aitask_integration.sh` — verbs `resolve`, `ensure`, `active-children`, `final-status` (the `followup-route`, `final-land`, `reconcile` verbs come in t2510_6 / t2510_5). Whitelist it per `aidocs/framework/aitasks_extension_points.md` ("adding a new helper script").
- `.aitask-scripts/aitask_task_worktree.sh` — `resolve` and `remove` accept `--branch <ref>`; today line 104 hard-codes `BRANCH="aitask/$TASK_NAME"` and `classify_record` (about line 171) matches that ref. Keep the six states (`NONE` / `USABLE` / `STALE` / `LOCKED` / `MAIN` / `UNSAFE`), the three-line `remove` output and exit codes 0/1/2/3.
- `.aitask-scripts/lib/stale_lock.sh` — `_AIT_STALE_LOCK_ROOT` (line 87) resolves to the primary checkout when the script lives in a linked worktree (`git rev-parse --git-common-dir`); byte-identical in the primary checkout; `AITASKS_LOCK_DIR` still wins.

## Reference files for patterns

- `aidocs/framework/shell_conventions.md`, `aidocs/framework/aitasks_extension_points.md`.
- `.aitask-scripts/aitask_init_data.sh --link-worktree <dir>` (lines 99-158) — gives a worktree its `aitasks/` / `aiplans/` layout; `ensure` must call it.
- `tests/test_task_worktree_helper.sh` — fixture style for worktree states.
- `lib/merge_lock.sh:133` (`merge_lock_dir` -> `ait_lock_dir merge`) and `aitask_create.sh` `acquire_child_lock` (about line 2510) — the two locks that must share a namespace.

## Implementation plan

1. **Lock namespace first, characterization before change.** Write a test pinning today's `ait_lock_dir <name>` value in a primary checkout, then change `_AIT_STALE_LOCK_ROOT`, then add: the same lock name resolves to one directory from the root and from two linked worktrees each running its **own** copy of the scripts; `AITASKS_LOCK_DIR` still wins. Handle "not a git repository" by keeping today's value.
2. `aitask_task_worktree.sh --branch <ref>` for `resolve` and `remove`; without the flag both behave exactly as today (existing test file must pass unchanged).
3. `aitask_integration.sh resolve <task_id>`: read the parent's frontmatter (the task's own when it is a parent), apply the preview gate and the legacy-mode rule, classify the worktree with the helper from step 2, print `NONE` or the `INTEGRATION:` line. `cut=yes` iff `refs/heads/<branch>` exists. A declaration with a malformed branch name is an error on stderr and a non-zero exit, never `NONE`.
4. `ensure <parent_id>`: `CREATED <path>` / `EXISTS <path>`. Cut `git worktree add -b "$branch" "aiwork/<parent_task_name>" "$base"` from `integration_base`, then `aitask_init_data.sh --link-worktree`. Any classifier state other than `NONE` / `USABLE` is reported and nothing is repaired. Bind branch names to shell variables; never paste them into a command.
5. `active-children <parent_id> --exclude <child_id>`: `NONE`, or `ACTIVE:<child>|<shared|own>|<plan path>` per `Implementing` sibling (mode read from the sibling plan header's `Worktree:`), plus `DIRTY:<n>` (staged, unstaged and untracked paths in the integration worktree). Evidence only — no verdict.
6. `final-status <parent_id>`: evidence lines for pending children, integration tip, target tip, whether the target is contained in the integration tip.
7. Structured output documented in the script header; verbs listed by a `--help`.

## Verification

- New `tests/test_integration_resolver.sh`: inheritance from the parent for a child id; `NONE` without the preview variable and for undeclared tasks; a **legacy-mode fixture** where a hand-edited declaration resolves `NONE`; `ensure` cuts from `integration_base` in a fixture where base differs from target, is idempotent across re-runs, and refuses STALE / LOCKED; a non-default `integration_branch` resolves and is removed by `remove --branch`.
- `bash tests/test_task_worktree_helper.sh`, `bash tests/test_merge_lock_broker.sh`, `bash tests/test_merge_lock_concurrency.sh` pass unchanged.
- `shellcheck` on the three scripts. Trace any fixture helper before reusing it for the linked-worktree layout.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510** id=2026-12-13T16:08:57Z.14f2eb854c9e03f480e42fa4 from=t2510 at=2026-12-13T16:08:57Z base=27f2f9e526020bd24d1b0211c34f746bd0e8f268 base_branch=main dirty=yes host=omg16
>
> | Design change requested by the user on 2026-12-13, after the t2510 plan and this
> | task's description/plan were written (advisory context for planning this task —
> | re-verify against the parent plan before acting on it).
> | 
> | The two workflow-written records `integration_intent` and `integration_landed`
> | are to be CONSOLIDATED INTO ONE frontmatter field. The parent plan
> | (aiplans/p2510_parent_integration_branch_for_child_tasks.md) and this task's
> | "Shared design" block still describe two fields and say "five fields"; treat
> | that as superseded: four fields in total (integration_branch, integration_base,
> | integration_target, plus the one record).
> | 
> | The user did not specify the field's name or encoding. One shape that keeps the
> | semantics of the plan's Final merge steps 3-4 and the Reconcile rule is a single
> | record carrying a state, e.g. `integration_landing: <intent|landed> <full sha> @
> | YYYY-MM-DD HH:MM` — "intent" written before the fast-forward, rewritten in place
> | to "landed" after it; reconcile promotes intent to landed when the target
> | contains the commit, or clears the field when it does not. That shape is a
> | suggestion from the planning session, not a decision: t2510_1 owns the field
> | and should settle name and encoding with the user.
> | 
> | For this task specifically: any place resolve / final-status would report landed-ness reads the single record and its state, not a separate integration_landed key.

> **✉ note:t2510_1** id=2026-12-14T16:09:08Z.3ce32d5cc814a87ee370a1ac from=t2510_1 from_verified=yes at=2026-12-14T16:09:08Z base=b505c740cccb060bc5300c59c6956b4867c3d41a base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_1 (integration frontmatter fields). As of this note the code is committed as 88e96b9a0 on branch aitask/t2510_1_integration_frontmatter_fields; it reaches main when t2510_1's Step 9 merge runs.
> | 
> | - Read the mode ONLY through `integration_state <task_file>` (.aitask-scripts/lib/integration_fields.sh, source lazily after task_utils.sh). It parses with lib/task_yaml (never a line reader) and prints exactly one line: NONE | DECLARED:<branch>|<base>|<target> | LANDING:<intent|landed>|<sha>|<ts>|<branch>|<base>|<target> | INCONSISTENT:<reason> | UNREADABLE:<reason>.
> | - INCONSISTENT and UNREADABLE are never NONE, never "free", never "landed": the resolver should refuse with the reason (fix = human edit through the setters). UNREADABLE:parser_unavailable means no python3/PyYAML.
> | - DECLARED/LANDING already passed `git check-ref-format --branch` on all three names (HEAD etc. come back INCONSISTENT:malformed_branch:<field>).
> | - Reusable helpers: `ait_task_data_is_legacy` (legacy = <main root>/aitasks is a real dir) and `integration_setter_gate` (legacy refusal first, then AIT_INTEGRATION_PREVIEW=1).
> | - Fields are parent-only; a declaration on a child file classifies as INCONSISTENT:declared_on_child; a declaration plus xdeprepo is INCONSISTENT:cross_repo.
> | Details: "Notes for sibling tasks" in aiplans/archived/p2510/p2510_1_*.md once archived.

> **👁 note:read** id=2026-12-15T11:15:52Z.f3e16e551e60a29fa0685047 by=t2510_2 at=2026-12-15T11:15:52Z mode=explicit ids=2026-12-13T16:08:57Z.14f2eb854c9e03f480e42fa4,2026-12-14T16:09:08Z.3ce32d5cc814a87ee370a1ac

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T08:11:46Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T19:45:02Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T22:16:29Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d4946c088f0c8989

> **✅ gate:risk_evaluated** run=2026-12-17T22:16:29Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_2/risk_evaluated_2026-12-17T22:16:29Z-risk_evaluated-a1.log`
