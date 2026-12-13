---
Task: t2510_5_gated_final_merge_and_parent_archival.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_5 — gated final merge and parent archival

## Context

The integration branch reaches the parent's target exactly once, by
picking the parent after its last child is archived. This child changes what
archiving the last child does, adds the final-merge procedure, and makes every
step of it recoverable: the merge is bound to what was verified and approved,
the landing is recorded before anything is torn down, and an interruption at any
point is resolved from durable evidence.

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

- `.aitask-scripts/aitask_archive.sh` — `archive_child` (679; parent auto-archive 782-862, `PARENT_ARCHIVED:` :844), `archive_parent` (457), help text (86-101).
- `.aitask-scripts/aitask_update.sh` — `validate_parent_completion` (about 1345).
- `.aitask-scripts/aitask_integration.sh` — new verbs `final-land`, `reconcile`.
- `.aitask-scripts/aitask_merge_task.sh` — `begin --expect-source <sha> --expect-target <sha>`, new verb `recover-cleanup`.
- `.aitask-scripts/aitask_create.sh` — `acquire_child_lock` (about 2510) section and `finalize_draft` (991-1018): reconcile + landed-parent refusal inside the lock; `aitask_create_manual_verification.sh --parent` goes through the same code.
- **New** `.claude/skills/task-workflow/integration-final-merge.md`; `SKILL.md` Step 3 (new check) and Step 9 (parse `PARENT_INTEGRATION_PENDING:`); `workflow-end.md` (125-129: banner next step); `merge-broker.md` (rows for the new verdicts).

## Reference

- Parent plan, section **Final merge** (steps 1-5, Reconcile, Resume, Archive entry guard) — implement it as written.
- `lib/merge_lock.sh` (`merge_lock_authorize` 283-304, acquire 221-266), the broker's marker-gated test seams (`aitask_merge_task.sh` 19-26, 45-88).
- `aitask_archive.sh` `gate_guard` / `GATE_PENDING` (about 1124) — the shape for `INTEGRATION_NOT_LANDED`.

## Steps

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

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_5)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_5`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
