---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: [t2510_4]
issue_type: feature
status: Done
labels: [task-workflow, git]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
implemented_with: claudecode/opus5_6
created_at: 2026-12-13 17:53
updated_at: 2026-12-28 17:51
completed_at: 2026-12-28 17:51
archival_id: arc_3f15a4b4db3cc06a
---

## Context

The integration branch reaches the parent's target exactly once, by
picking the parent after its last child is archived. This child changes what
archiving the last child does, adds the final-merge procedure, and makes every
step of it recoverable: the merge is bound to what was verified and approved,
the landing is recorded before anything is torn down, and an interruption at any
point is resolved from durable evidence.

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

- `.aitask-scripts/aitask_archive.sh` — `archive_child` (679; parent auto-archive 782-862, `PARENT_ARCHIVED:` :844), `archive_parent` (457), help text (86-101).
- `.aitask-scripts/aitask_update.sh` — `validate_parent_completion` (about 1345).
- `.aitask-scripts/aitask_integration.sh` — new verbs `final-land`, `reconcile`.
- `.aitask-scripts/aitask_merge_task.sh` — `begin --expect-source <sha> --expect-target <sha>`, new verb `recover-cleanup`.
- `.aitask-scripts/aitask_create.sh` — `acquire_child_lock` (about 2510) section and `finalize_draft` (991-1018): reconcile + landed-parent refusal inside the lock; `aitask_create_manual_verification.sh --parent` goes through the same code.
- **New** `.claude/skills/task-workflow/integration-final-merge.md`; `SKILL.md` Step 3 (new check) and Step 9 (parse `PARENT_INTEGRATION_PENDING:`); `workflow-end.md` (125-129: banner next step); `merge-broker.md` (rows for the new verdicts).

## Reference files for patterns

- Parent plan, section **Final merge** (steps 1-5, Reconcile, Resume, Archive entry guard) — implement it as written.
- `lib/merge_lock.sh` (`merge_lock_authorize` 283-304, acquire 221-266), the broker's marker-gated test seams (`aitask_merge_task.sh` 19-26, 45-88).
- `aitask_archive.sh` `gate_guard` / `GATE_PENDING` (about 1124) — the shape for `INTEGRATION_NOT_LANDED`.

## Implementation plan

1. **Pre-phase `[characterize_parent_autoarchive]` (risk mitigation, do first).** A test pinning today's behaviour: archiving the last child of an ordinary parent archives the parent and prints `PARENT_ARCHIVED:`; archiving a non-last child does not. It must pass before and after every edit below.
2. `archive_child`: for an integration parent (resolver), skip the automatic parent archival and print `PARENT_INTEGRATION_PENDING:<parent>|<branch>|<target>`. Step 9 and `workflow-end.md` turn it into explicit instructions: "all children are done; `/aitask-pick <parent>` runs the final merge".
3. **Archive entry guard**: `archive_parent` and `validate_parent_completion` refuse a declared integration parent without a valid `integration_landed` whose commit the target contains — `INTEGRATION_NOT_LANDED:<branch>|<target>`, exit 2.
4. Broker `begin --expect-source/--expect-target`: under the mutex re-read both tips; merge the verified **commit** with `git merge --ff-only`; any difference or a refused fast-forward merges nothing and answers `INPUT_CHANGED:<source|target|not_fast_forward>`. Without the flags `begin` is unchanged.
5. `final-land <parent_id> --source <sha> --target-tip <sha> --children <csv>` (one process): take the child-creation lock; re-read membership (`INPUT_CHANGED:children` on a difference); write and commit `integration_intent`; call `begin` with the expect flags in the root; on `MERGE_OK:<sha>` equal to the verified commit write and commit `integration_landed`; release the child lock. On every other verdict clear the intent and release the child lock. Fixed lock order: child lock, then mutex.
6. `reconcile <parent_id>` (under the child lock): no intent -> nothing; intent and the target contains it -> promote to `integration_landed`; intent and the target does not contain it -> clear. Called first by the parent re-pick and by child creation.
7. Child creation for an integration parent (batch `--commit --parent`, `finalize_draft`, the manual-verification seeder): reconcile inside the locked section, then refuse a landed parent ("already landed — create a standalone task").
8. Broker `recover-cleanup <parent_id> --branch <ref> --landed <sha> --target <branch>`: acquire a fresh reservation through the normal path (live holder -> `BUSY`), verify the target contains `<sha>` and the integration branch has no commit outside it (`CLEANUP_UNLANDED_COMMITS`), tear down with `--branch`, release.
9. `integration-final-merge.md` + the Step 3 check: reconcile; landed -> recover-cleanup -> archive. Otherwise all children Done -> sync the target into the integration branch inside the integration worktree under the mutex -> run the parent's gates / `verify_build` there -> NON-SKIPPABLE approval naming both commits and the child list -> `final-land` -> cleanup `--branch` -> finish -> archive. `INPUT_CHANGED` restarts verification and approval. A dirty root (`DIRTY_TREE`) leaves the parent in flight; never stash or commit other sessions' files.
10. Rows in `merge-broker.md` for every new verdict; regenerate goldens.

## Verification

- New `tests/test_integration_final_merge.sh` with assertion-level attribution: pending child, unsynced branch and failing check each block; target advanced and a child created while approval was open each restart with nothing merged; a child creation **from a linked worktree** during finalization (batch, draft finalize, manual-verification seeder) blocks and is then refused as landed; **failure injection right after the fast-forward and before the landing record** (marker-gated seam): a re-pick promotes the intent and archives without a second merge, a child creation is refused; an intent whose merge never happened is cleared and a child admitted; `merge.ff=false` still lands exactly the verified commit and an ordinary `begin` under the same setting is unchanged; recovery **from a different session** before cleanup and after branch removal both reach archival; `recover-cleanup` reports `BUSY` against a live holder and refuses unlanded commits; direct `aitask_archive.sh <parent>` and `--status Done` before landing are refused; a dirty root leaves the parent in flight; the whole path with a non-default `integration_branch`.
- Race tests must not pass vacuously: each asserts the blocked side really waited.
- The step-1 characterization test, `bash tests/test_merge_broker_rendered_verdicts.sh`, `bash tests/test_merge_lock_broker.sh`, `./.aitask-scripts/aitask_skill_verify.sh`, `shellcheck` on touched scripts.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510** id=2026-12-13T16:09:00Z.5d2d6598d955e55546da4e1d from=t2510 at=2026-12-13T16:09:00Z base=27f2f9e526020bd24d1b0211c34f746bd0e8f268 base_branch=main dirty=yes host=omg16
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
> | For this task specifically: final-land writes the record as intent before begin and rewrites the same field to landed after MERGE_OK (one field, two commits); reconcile, the landed-parent refusal in child creation, recover-cleanup's --landed input and the archive entry guard (INTEGRATION_NOT_LANDED) all key off the state in that one field — an intent-state record must never satisfy the archive guard. The failure-injection test (after the fast-forward, before the record) becomes: field still says intent while the target contains the commit.

> **✉ note:t2510_1** id=2026-12-14T16:09:17Z.faf09c13708594688a6147eb from=t2510_1 from_verified=yes at=2026-12-14T16:09:17Z base=b505c740cccb060bc5300c59c6956b4867c3d41a base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_1 (integration frontmatter fields). As of this note the code is committed as 88e96b9a0 on branch aitask/t2510_1_integration_frontmatter_fields; it reaches main when t2510_1's Step 9 merge runs.
> | 
> | - The parent plan's two fields (integration_intent / integration_landed) were merged into ONE self-describing record (user decision): `integration_landing: <intent|landed> <full sha> @ YYYY-MM-DD HH:MM on <branch> into <target>`. Write `intent` before the fast-forward, rewrite in place to `landed` after; reconcile promotes intent to landed or clears it (`--integration-landing ""`).
> | - Writer: `aitask_update.sh --batch <parent> --integration-landing "<record>"` (internal flag, not in the usage text; gated by AIT_INTEGRATION_PREVIEW=1 and refused in legacy mode). Stage A checks grammar and that the sha is the full id of a commit object (exact match; tag objects and abbreviations refused). Stage B refuses a landing whose on/into differ from the declaration as YAML reads it, and refuses changing or clearing the declaration while a landing exists unless the same call clears the landing.
> | - The archive guard and final-land should read `integration_state` and fail closed on INCONSISTENT / UNREADABLE. A clean Git merge can pair a landing with a different declaration without any merge helper running; the classifier reports that as INCONSISTENT:landing_branch_mismatch / landing_target_mismatch / landing_without_declaration.
> | - Sync conflicts resolve the four keys as one group (board/aitask_merge.py): one side changed vs base -> that side's whole group; otherwise unresolved (PARTIAL).

> **✉ note:t2510_2** id=2026-12-17T19:45:21Z.07f139dc69bc05bdc82eb109 from=t2510_2 from_verified=yes at=2026-12-17T19:45:21Z base=d81a77e40fcf2a1b4d75e16879cd1dfcf449dd56 base_branch=main dirty=yes host=omg16
>
> | t2510_2 shipped aitask_integration.sh (commit d81a77e40). Contract points for final-land / reconcile:
> | 
> | - Locking: `ensure` takes child_<N> (the lock acquire_child_lock uses; 20 x 0.5s, default gc window), re-reads the declaration AND the landing record under it, and refuses `REFUSED CHANGED <mode|branch|base|target|landing>` on any difference. It relies on final-land / reconcile writing EVERY integration_landing change while holding child_<N>; a landing written outside that lock would race ensure.
> | - All worktrees of a repository now share one ait_lock_dir base (the main checkout's), so child_<N> is the same lock from any linked checkout; an indeterminate layout fails lock resolution (AITASKS_LOCK_DIR overrides).
> | - ensure refuses `REFUSED LANDING <path>` once landing is not none (reconcile is yours).
> | - final-status evidence lines: CHILD:<id>|<status> ..., PENDING:<n>, INTEGRATION_TIP:<sha|missing>, TARGET_TIP:<sha|missing>, TARGET_IN_INTEGRATION:<yes|no|unknown>, AHEAD_BEHIND:<a>|<b> or unknown, LANDING:<none|intent|landed>|<sha>|<ts>, LANDING_IN_TARGET:<yes|no|n/a|unknown>. Unreadable child data -> exit 1, nothing printed.
> | - resolve's wt= vocabulary: NONE USABLE ELSEWHERE BRANCH_EXISTS BRANCH_MISSING PATH_EXISTS STALE LOCKED MAIN UNSAFE; only USABLE licenses using worktree=.
> | - To remove the integration worktree use `aitask_task_worktree.sh remove <parent_task_name> --branch <integration_branch>` (no conventional fallback; refuses aitask-data, protected paths and nested registrations such as crews).
> | Full grammar: header of .aitask-scripts/aitask_integration.sh; Final Implementation Notes of aiplans/archived/p2510/p2510_2_*.md.

> **✉ note:t2542** id=2026-12-17T22:03:25Z.e523628520cea721481a6281 from=t2542 at=2026-12-17T22:03:25Z base=8aa0e8148490c61bbdeceac794d6b11deab13588 base_branch=main dirty=yes host=omg16
>
> | Coordination from t2542 (merge in a clean workspace, publish to a dirty root). Plan approved 2026-12-18; nothing implemented yet.
> | 
> | Two parts of your plan could use t2542's planned `publish` verb, a guarded and journaled fast-forward of the root's checked-out target onto a verified commit, safe with unrelated dirt in the root:
> | - your `begin --ff-only` in the root;
> | - your rule that a dirty root leaves the parent in flight.
> | 
> | The verb comes from t2542_1 (protocol) and t2542_2 (broker verb). It depends on t2542_1's decision gate, so treat it as possible, not certain.
> | 
> | Plans: aiplans/p2542_merge_workspace_publish_without_clean_root.md, aiplans/p2542/p2542_1_merge_publish_protocol_recovery_sync.md

> **👁 note:read** id=2026-12-25T10:52:45Z.0d26870967185a6171e8abaf by=t2510_5 at=2026-12-25T10:52:45Z mode=explicit ids=2026-12-13T16:09:00Z.5d2d6598d955e55546da4e1d,2026-12-14T16:09:17Z.faf09c13708594688a6147eb,2026-12-17T19:45:21Z.07f139dc69bc05bdc82eb109,2026-12-17T22:03:25Z.e523628520cea721481a6281

> **✉ note:t2642** id=2026-12-28T11:16:47Z.2fa0ff74fe9969e23f171b2b from=t2642 from_verified=yes at=2026-12-28T11:16:47Z base=2e4a78db58ee35dae6a65c0bba0b4f9db3d18c76 base_branch=main dirty=yes host=omg16
>
> | t2642 landed as 2e4a78db5 on main. Two things may touch your work. Please check them against your own files.
> | 
> | 1. Shared files. The commit adds one paragraph to the `cleanup / CLEANED_PARTIAL` section of `.claude/skills/task-workflow/merge-broker.md`, to its three `remote` copies and to `tests/golden/procs/task-workflow/merge-broker-default.md`. It was built as HEAD plus that paragraph, so none of your uncommitted text was committed. The working files were not changed by the commit: as of this moment they hold your edits and the paragraph, and `git diff` shows only your part. While testing I also re-rendered the `remote` copies and that golden file from the working source, so they may include a state of your edits from today.
> | 
> | 2. `aitask_task_worktree.sh remove`, also with `--branch`. It now keeps the worktree when an unregistered checkout at `aiwork/<task_name>` lies inside it, and answers `WORKTREE_KEPT unregistered_checkout <path of the inner checkout>` with `RESIDUE`. The path is then not the worktree's own. A path with a control character is reported as `unsafe_path`, percent-encoded. `recover-cleanup` would presumably pass this on as `CLEANED_PARTIAL:WORKTREE_KEPT=unregistered_checkout,...`, without a path. The remedies per reason are in the `RESIDUE` list of `task-abort.md`. The reasons `other_worktree` and `symlink_to_checkout` occur only without `--branch`.

> **👁 note:read** id=2026-12-28T11:44:17Z.cd4f7eb9d81c60192414dd1a by=t2510_5 at=2026-12-28T11:44:17Z mode=auto ids=2026-12-28T11:16:47Z.2fa0ff74fe9969e23f171b2b

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T09:48:53Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T10:53:15Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T15:43:58Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T15:48:45Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:44caee0e14a4d4ba

> **✅ gate:risk_evaluated** run=2026-12-28T15:48:45Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_5/risk_evaluated_2026-12-28T15:48:45Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T15:51:50Z status=pass attempt=1 type=human
>
> Note: archival:arc_3f15a4b4db3cc06a
