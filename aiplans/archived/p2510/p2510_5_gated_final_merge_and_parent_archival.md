---
Task: t2510_5_gated_final_merge_and_parent_archival.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_10_integration_branch_docs.md, aitasks/t2510/t2510_11_retrospective.md, aitasks/t2510/t2510_6_followup_routing.md, aitasks/t2510/t2510_7_integration_visibility.md, aitasks/t2510/t2510_8_e2e_acceptance_under_preview.md, aitasks/t2510/t2510_9_activate_integration_mode.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_12_fresh_attempt_gate_verification.md, aiplans/archived/p2510/p2510_1_integration_frontmatter_fields.md, aiplans/archived/p2510/p2510_2_integration_resolver_and_worktree.md, aiplans/archived/p2510/p2510_3_child_inheritance_in_workflow.md, aiplans/archived/p2510/p2510_4_child_merge_in_integration_worktree.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-28 11:38
---

# t2510_5 — gated final merge and parent archival

## Context

A parent task can declare an integration branch. Its children land there, and the
branch must reach the parent's target (normally `main`) exactly once. Children
can already work and merge on that branch (t2510_1 to t2510_4), but nothing
performs the last merge yet, and archiving the last child still archives the
parent, although its work never reached the target.

After this task:

- archiving the last child of such a parent leaves the parent in flight;
- `/aitask-pick <parent>` asks for approval, verifies the branch together with the
  target, lands it once and archives;
- a busy target cannot cause endless verification or endless questions;
- the landing is recorded before anything is removed, so an interruption at any
  point can be picked up from any session.

Everything stays behind `AIT_INTEGRATION_PREVIEW=1`. Parents without a
declaration, and legacy mode, behave exactly as today.

Sources: `aiplans/p2510_parent_integration_branch_for_child_tasks.md` (bullet **Final
merge**, section **Rollout**) and `aiplans/p2542_merge_workspace_publish_without_clean_root.md`
(**Broker flow**, **t2542_3**).

## What an approval covers

One rule, checked by the helper and not left to the agent: **an approval covers the
approved commit of the integration branch, the target branch and the list of
children. It also covers clean merges of the target into that branch, and nothing
else.**

| What changed before landing | Verify again | Ask again | Why |
|---|---|---|---|
| Only the target moved | yes | no | The approved work is the same. A clean merge can still break behaviour, so it is always verified. |
| This run committed a fix, or resolved a conflict with the target | yes | yes, once it passes, showing only the new commits | New content that nobody approved |
| Someone else committed to the integration branch | yes | yes, the same question | The same reason |
| The list of children changed | yes, once no child is pending | yes, the full question | The approval was for a complete set of children |
| The declaration changed (branch, base or target), even if the commits are the same | the run stops | on the next pick | It is a different merge |

**Limit:** after the first verification, at most 3 further rounds for any reason,
then the user decides ("3 more rounds" / "Stop in flight"). It is the number that
`integration-child.md` and t2542 use. **Nobody is asked anything while the run holds the
merge mutex**: it is released first and taken again afterwards.

A verification that passed in this run is reused only while **everything it was about**
is unchanged: the integration commit, the declaration and the list of children. A child
that was added and finished without a code commit therefore still causes a new
verification. What an attempt is about is read before **every** attempt, repairs
included, and must be unchanged after it.

## Decisions you make by approving this plan

1. **One known gap stays open during the preview.** Suppose the agent session dies in the
   middle of a landing. Another task may then take over its merge reservation while a git
   process of the dead landing is still writing. In that case a new child could be
   admitted although the landing still completes, or two merges could work in the main
   checkout at once. Ordinary merges already have the second problem today. It takes a
   crash within a few git commands, and only projects that set
   `AIT_INTEGRATION_PREVIEW=1` can reach the landing. This task does not fix it:
   - **t2510_8** must test it with a deterministic session-death test;
   - **t2510_9** may not switch the feature on until the gap is closed, or you have
     explicitly accepted the risk with that test's result in front of you.
2. **The answer names** follow t2542 instead of the parent design (last row below).

## Departures from the approved t2510 design

| Approved design | This plan | Status |
|---|---|---|
| Approval after verification, naming both exact commits; any change asks again | Approval before the last sync and verification, as in Step 9 and t2542; target-only moves keep it | you decided this |
| Fixes and conflict resolutions need a new approval | unchanged | you decided this |
| Separate broker verb `recover-cleanup` | unchanged | you decided this |
| No limit on restarts | 3 further rounds, then the user decides | you asked for it |
| `INPUT_CHANGED:<source\|target\|not_fast_forward\|children>` | t2542's names `SOURCE_CHANGED`, `TARGET_ADVANCED`, `NOT_FAST_FORWARD`, plus `CHILDREN_CHANGED` and `DECLARATION_CHANGED` | naming only; **decision 2 above** |

## Fit with t2542

This task does not depend on t2542, because its first child has a decision gate that
may stop it. Moving to t2542 later is a **real change to the sync, verify and land
steps**, not the replacement of one call:

| | This task | t2542 as planned |
|---|---|---|
| Merge and verification | in the integration worktree, on the integration branch | in the broker's own detached workspace, starting at the target tip |
| Proof of verification | remembered in this run only | a stored round (`verify-begin` / `verify-end`); `publish` accepts only matching evidence |
| Source and target | rechecked by `final-land` | lineage rule: the verified commit must contain the approved source and the target tip |
| Merge mutex | released after verification, taken again to land | held from the merge through `publish` |
| Child-creation lock | taken before the mutex | would have to be taken while the mutex is held |
| Refusal at landing | the parent stays in flight | the merge is parked and resumed |
| Fixes after approval | asked about again | kept under the same approval |

What carries over: the answer names, the 3-round limit, the approval rule, the landing
record, and `final-land` as the only place that lands. The migration itself is not part
of this task.

**Notes to send** (advisory, with `./ait note`):
- **t2648** (merge policy design, in progress): right after this plan is approved. Its
  text still says that the approval covers the target commit. The note carries the
  approval rule above, your decisions, and this table. It also reports that two existing
  procedures ask the user while holding the mutex: Step 9's fix rounds and
  `integration-child.md`'s own mode. This task does not change those.
- **t2542_2 and t2542_3**: when this task lands, with the same table and the final verb
  names.

**Not in this task:** a configurable merge policy, test selection, merge queues or
scheduling. Those belong to t2648.

## Implementation steps

Lock order: child-creation lock `child_<N>`, then merge mutex. Nothing waits for the
mutex while holding the child lock. Every write of `integration_landing` happens while
holding `child_<N>`.

### Pre-phase (risk mitigations)

Both tests are written and passing before any existing file is edited, and must stay
green after every step below.

1. [characterize_parent_autoarchive] Write `tests/test_archive_parent_autoarchive.sh`:
   in a scratch project with an ordinary two-child parent, archiving the first child
   leaves the parent active and prints no `PARENT_ARCHIVED:`; archiving the last one
   prints it, moves the parent and its plan to the archive, and removes the empty child
   directories.
2. [pin_undeclared_paths] Write `tests/test_integration_undeclared_paths.sh`: for a
   parent without a declaration, pin stdout, exit status and resulting files of batch
   child creation, draft finalize, a direct parent archive, `--status Done` with and
   without pending children, and a plain `begin` under `merge.ff=false` (which must
   still create a merge commit). Volatile values (ids, hashes, timestamps) are masked.

### 1. Is the parent landed? One read-only answer

`aitask_integration.sh landing-check <parent>`, built on `mode_for`, `tip_of`,
`ancestry` and `integration_commit_exists`:

- `NONE` — no declaration, preview off, or legacy mode;
- `LANDED:<branch>|<target>` — the record says `landed` and the target contains
  that commit;
- `NOT_LANDED:<branch>|<target>|<reason>` — anything else, an open `intent`
  included;
- exit 1 when the declaration cannot be read.

Callers first use `integration_frontmatter_unmentioned`
(`lib/integration_fields.sh`), so an ordinary task never starts the helper.

### 2. Archiving the last child keeps the parent

`aitask_archive.sh`, `archive_child_preflight` / `archive_child`:

- When `landing-check <parent>` is not `NONE`, set `CHILD_RUN_ARCHIVES_PARENT=false`.
  A failed check refuses before the first write.
- When no child remains, print `PARENT_INTEGRATION_PENDING:<parent>|<branch>|<target>`.
  Decide this from the list as it is after the removal, so two children finishing
  together still report it.
- Leave the empty child directories in place. `archive_parent` removes them after
  landing.

### 3. Refuse to complete an unlanded parent

- `aitask_archive.sh <parent>`, before `gate_guard`: print
  `INTEGRATION_NOT_LANDED:<branch>|<target>` and exit 2. This also covers
  `--dry-run`, `--validate-only`, `--obsolete` and `--superseded`. `--ignore-gates`
  does not override it.
- `aitask_update.sh`, `validate_parent_completion`: same line, exit 2, for a direct
  `--status Done`.
- The message names `/aitask-pick <parent>`, and for abandoned work the exact
  command that clears the declaration. A test runs that command.

### 4. Land exactly one commit on exactly one tip

`aitask_merge_task.sh begin … --expect-source <sha> --expect-target <sha>
--child-lock <token>`: all three or none, full ids, not with `--in-worktree`. These are
preconditions of one merge, not a policy.

- **Whose landing is it?** Right after taking the mutex, before anything touches the
  checkout, compare the token with the `owner` file of the parent's child lock
  (`ait_lock_dir child_<N>`, read with the existing `merge_lock_read`). Missing,
  unreadable or different → `CHILD_LOCK_LOST`, nothing merged, mutex released. So a
  broker that starts late, after its `final-land` died and the lock was reclaimed, cannot
  land.
- It never joins a reservation this parent already holds: exit 2, nothing merged,
  nothing released. Otherwise a late broker could release a newer run's reservation.
- Under the mutex: compare both tips before the checkout, re-check `HEAD` after it,
  check ancestry, then `git merge --ff-only --no-overwrite-ignore <sha>`, so
  `merge.ff` has no influence. The checkout before it also gets
  `--no-overwrite-ignore`.
- A difference merges nothing, releases through `_release_and_verdict`, and answers
  `SOURCE_CHANGED`, `TARGET_ADVANCED` or `NOT_FAST_FORWARD`.
- A Codex-approved revision other than the expected source is refused.

**Local files that git does not track.** By default git silently overwrites an ignored
file when the merge starts tracking its path. `--no-overwrite-ignore` prevents that only
for a fast-forward; for a real merge git ignores the option (`preserve_ignored = 0` in
its `merge-ort.c`). So the broker checks for itself, just before merging, for the
landing **and** for every `--in-worktree` merge, which includes the sync:

- Take the paths the merge would newly create. For the landing they come from the
  commit; for a real merge from the result of `git merge-tree --write-tree`, conflicts
  included. If that cannot be computed, refuse.
- If an untracked or ignored file is at such a path, inside a directory the path
  replaces, or where a parent directory is needed → `WOULD_OVERWRITE:<paths>`, nothing
  merged, reservation released.

A plain `begin` without these options is unchanged.

### 5. What a run needs to know: more lines in `final-status`

The existing read-only verb gains:

- `DECLARED:<branch>|<base>|<target>|parent=<id>|worktree=<path>` — the resolved names,
  in the form `resolve` uses. Today the verb prints only the two tips.
- `DECLARATION:<token>` — the hash of exactly that `DECLARED:` line, from the same
  read. So the names a user is shown and the token checked later cannot differ.
- `CHILDREN:<csv>` — the archived child ids. They are read from loose files **and**
  bundles (`archive_path_for_id`, `_archive_list`), because `ait zip-old` can bundle
  finished children in another clone. An unreadable source is an error, never a shorter
  list.
- `VERIFY_KEY:<token>` — a hash of the integration commit, `DECLARATION` and `CHILDREN`:
  what a verification is about.
- `ROOT_DIRTY:<n>` — uncommitted tracked files in the main checkout.
- `NEXT:<state>` — `NOT_SPLIT`, `CHILDREN_PENDING`, `CHILDREN_DISAGREE:<ids>`,
  `UNRECONCILED`, `LANDED`, `NOT_CUT`, `WORKTREE:<state>`, `WORKTREE_DIRTY:<n>` or
  `READY`. `READY` needs **both** an empty `children_to_implement` on the parent and no
  active child file. When only one of them names a child, the answer is
  `CHILDREN_DISAGREE`; that includes a child that is Done but not archived. Folded child
  files are ignored, as this verb already does.
- with `--approved <sha>`: `SINCE_APPROVAL:<none|csv|rewritten>`. These are the commits
  added after the approved one, without the target's own commits and without clean
  merges of the target. A merge counts as clean only when its content equals what
  `git merge-tree --write-tree` produces from its two parents, the proof
  `lib/agentcrew_utils.sh` already uses. When that cannot be computed, the merge is
  listed.

### 6. `final-land`: recheck, land and record in one process

`aitask_integration.sh final-land <parent> --declaration <token> --approved <sha>
--source <sha> --target-tip <sha> --children <csv>`

1. Take `child_<N>` as `cmd_ensure` does. New children now wait.
2. Re-read everything: declaration, worktree `USABLE` and clean, children (both
   sources, as for `READY`), both tips, and `SINCE_APPROVAL` for the source commit. A
   difference answers `DECLARATION_CHANGED`, `CHILDREN_CHANGED`, `TARGET_ADVANCED` or
   `SOURCE_CHANGED`, with nothing merged. Any existing landing record, or a reservation
   this parent already holds, is `REFUSED`: `reconcile` comes first.
3. Refuse if the parent task file already has uncommitted edits, so the record's
   commit cannot carry someone else's changes.
4. Write and commit `intent`, naming the branch and target that were compared. If that
   fails, nothing is merged. Then compare `DECLARATION` once more: an edit of the
   declaration does not take the child lock, so one can arrive after step 2.
   `aitask_update.sh` already refuses a record whose branch or target no longer match,
   but the record does not name the base. A difference clears the record and answers
   `DECLARATION_CHANGED`. From here on `aitask_update.sh` refuses to change the
   declaration while the record exists.
5. Make the one landing call, from the main checkout: `begin` with the two commits, its
   own child-lock token (`_INT_LOCK_TOKEN`) and `--wait-secs 0`.
6. On `MERGE_OK:<sha>` write and commit `landed`. On any other **verdict** decide by
   evidence: the target contains the commit → `landed`; otherwise clear the record.
   Without a verdict the broker's merge may still be running, so `intent` stays for
   `reconcile`. After `CHILD_LOCK_LOST` the record is no longer this run's to write.
   If the record cannot be cleared and committed, a retry would only be refused after
   another full verification. So an answer that allows a retry becomes `REFUSED
   RECORD_NOT_CLEARED`. An answer that leaves the mutex held (`MERGE_FAILED`,
   `RETAINED:…`) is never replaced; the open `intent` is settled on the next pick.
7. Release the child lock. After a landing the mutex stays held for the cleanup.

**One name for one fact.** The tips are compared twice: in step 2, and by the broker under
the mutex. When the broker answers `TARGET_ADVANCED` or `SOURCE_CHANGED`, `final-land`
gives that same bare answer, so a late change takes the same retry as an early one and
the run keeps its approval. Every other broker verdict is passed on word for word as
`NOT_LANDED:<verdict>`. That includes `RETAINED:TARGET_ADVANCED`, where the mutex is still
held.

**Who holds the mutex afterwards.** `final-land` never releases it:

| Answer | Mutex |
|---|---|
| `LANDED:<sha>` | held, for the cleanup |
| `LANDED_UNRECORDED:<sha>` (landed, the record could not be committed) | held |
| `DECLARATION_CHANGED`, `CHILDREN_CHANGED`, `TARGET_ADVANCED`, `SOURCE_CHANGED`, `REFUSED <code>` | not held |
| `NOT_LANDED:<broker verdict>` | as `merge-broker.md` says for that verdict: held after `MERGE_FAILED` and `RETAINED:…`, free after the others |
| `NOT_LANDED:NO_VERDICT:<exit>`, `intent` kept | unknown; ask `status` |

A test-only pause between landing and record uses the broker's
existing marker file (`.ait_merge_test_seams`).

### 7. `reconcile`: settle a leftover intent

`aitask_integration.sh reconcile <parent> [--child-lock <token>]`. With the token,
which is compared with the lock's `owner` file, `aitask_create.sh` can call it while
holding the lock.

| Found | Result |
|---|---|
| no record | `RECONCILED:none` |
| `landed` | `RECONCILED:landed`, committing the record if it was only written |
| `intent`, landed | `RECONCILED:promoted`, no second merge |
| `intent`, proven not landed | `RECONCILED:cleared` |
| `intent`, not decidable here | `REFUSED <code>`, record unchanged |

For an `intent`, always holding the child lock and in this order:

1. The target contains the commit → **promoted**, whoever holds the mutex. That is the
   state after `LANDED_UNRECORDED`.
2. The broker's `status` must be exactly `FREE`. A reservation of anybody, alive or dead,
   a leaked guard or an unreadable answer → not decidable.
3. Read the target **again**: it contains the commit → promoted.
4. The commit is unknown in this clone, or a remote-tracking ref of the target contains
   it → not decidable. Otherwise → **cleared**.

**Why this order is safe.** A broker takes the mutex *before* it checks the child-lock
token, and keeps it once it has started the merge. `reconcile` owns the child lock
*before* it looks at the mutex. So either `reconcile` sees the reservation and refuses,
or the broker sees the new owner and refuses. No process list or new stored state is
needed. It holds only while nobody frees such a reservation early, so **no procedure
releases a leftover landing reservation by itself** (step 11, item 2).

A refusal names the way out: try again when the other merge is done, or settle this
parent's own reservation with `/aitask-pick <parent>`, which shows the broker's existing
recovery commands.

### 8. No new children once landed

In `aitask_create.sh`, right after `acquire_child_lock` in both locked sections
(`finalize_draft` and batch `--commit --parent`): fast path, then `reconcile`.
`landed` and `promoted` go to `_child_create_refused` ("already landed — create a
standalone task"). A refusal or an error goes there too ("a landing may still be in
progress"), with the way out from step 7. `aitask_create_manual_verification.sh` is
covered because it calls the same script.

### 9. `recover-cleanup`: finish from another session

`aitask_merge_task.sh recover-cleanup <parent_id> <parent_name> --branch <ref>
--landed <sha> --target <branch> [--wait-secs <n>]`

- Take a fresh reservation through `_acquire_with_wait`. A live holder gives `BUSY`.
- Require that the target contains the commit and that the branch has nothing
  outside it. Otherwise `CLEANUP_UNLANDED_COMMITS:<n>`, with nothing removed.
- Remove through `aitask_task_worktree.sh remove --strict --branch --merged-into`,
  the same teardown as `cleanup`. Whatever is already gone is fine.
- Always release.

### 10. `release-sync`: let go of the mutex, and know that it is free

`aitask_integration.sh release-sync <parent> [--stop]` is the only way the final-merge
procedure gives up the sync reservation. It looks at who holds the mutex **now**, so the
agent never has to remember it:

| Observed | Answer | With `--stop` |
|---|---|---|
| free, or held by another task | `NOT_HELD`; neither `finish` nor `abort` is called | the same |
| held for the sync, worktree clean | `finish` → `RELEASED` | the same |
| held for the sync, a merge is unfinished | `UNRESOLVED:merge`, still held | `abort` → `RELEASED`; if that cannot clean up, `finish` → `RELEASED:merge_left` |
| held for the sync, uncommitted edits in tracked files | `UNRESOLVED:edits`, still held | files untouched, `finish` → `RELEASED:edits_left` |
| held for the landing (main checkout) | `LANDING_HELD`, nothing released | the same |
| the release failed (`RETAINED:…`) | `STILL_HELD:<verdict>` | the same |
| another session of this parent, an incomplete record, an unreadable answer or an error | `UNKNOWN:<verdict>` | the same |

- Only `NOT_HELD` and `RELEASED…` exit 0. The broker itself exits 0 for
  `RETAINED:release_failed`, so this verb reads its answer, not its exit status.
- If the holder changes between the look and the `finish`, the broker answers
  `NOT_HELD` or `NOT_HOLDER:<task>`. Both mean `NOT_HELD` here.
- Sync or landing comes from the reservation's own record (`merge_lock_tree`). The verb
  calls the broker's existing `status`, `finish` and `abort`. It stores nothing.

### 11. The final-merge procedure

**`SKILL.md` Step 3:** a new check before Check 1, for parent ids only.

- `resolve` says `NONE`, or `NEXT:` is `NOT_SPLIT` / `CHILDREN_PENDING` → continue as
  today.
- `READY`, `LANDED` or `UNRECONCILED` → claim the task in Step 4, then follow the new
  procedure instead of Steps 5 to 8.
- Anything else, an error included → stop with nothing changed, showing the recovery
  text.

**New `.claude/skills/task-workflow/integration-final-merge.md`.** It holds only what is
specific to a parent and refers to existing sections for the rest: `merge-broker.md`
(entry, verdicts, exit) and `integration-child.md` (reading a leftover reservation
and the gate outcome tables). Its `### Authorize round` and `### Release,
then stop` are **not** used here, because both can ask while the mutex is held. The new
file has its own `### Next round` and `### Safe stop`, described after item 9.

**`### Let go first`** is one rule for the whole file. From item 6 on, run `release-sync`
before **every** question, before **every** procedure gate and before `final-land`:

- `NOT_HELD` or `RELEASED` → go on.
- `UNRESOLVED:…` → `### Safe stop`.
- anything else → no question, no gate, no landing. Stop in flight, saying that the mutex
  is still held or that its state is unknown, with the broker's `status` and the recovery
  ladder.

1. Headless profile or attended Codex → stop in flight; the approval needs an
   attended session.
2. Read the broker's `status` and the landing record.
   - An open `intent` → `reconcile` first. Landed → item 9. Refused while this parent's
     own reservation is held → stop: an old landing process could still be running. Show
     `status` and say that the mutex is still held. The user checks that no merge command
     for this parent is running, then releases it with the command shown (`abort`, or the
     recovery ladder when its session is gone), and picks the parent again.
   - Otherwise settle a reservation left by an earlier run as `integration-child.md`
     does, then `reconcile`. Landed → item 9.
3. Read `final-status`. A `NEXT:` other than `READY` → stop, showing the recovery text.
   `ROOT_DIRTY` above 0 → "Retry" / "Stop in flight" **now**, before a verification is
   spent.
4. **Risk levels.** A split parent never had them written, so its own
   `risk_evaluated` gate would block the archive (`archive-ready 2510` answers
   `BLOCKED:risk_evaluated` today). When they are missing, copy them from the parent
   plan's `## Risk` headings. Without such a section, run `risk-evaluation.md` Steps 1–3
   on the plan first.
5. **Approve** (NON-SKIPPABLE, recorded as Step 9 does). Everything the question shows
   comes from **one** `final-status` answer: the target, the integration branch and the
   base from its `DECLARED:` line, the commit from `INTEGRATION_TIP`, the children from
   `CHILDREN`. `resolve` is not used for it. The size of the diff is computed from that
   answer's two tips. The question keeps the pinned text "Proceed with merge of code
   changes into the …", and says that target updates are merged in and verified without
   asking again, and that any other new commit is asked about. "Yes" fixes the
   **approved values** for the run: commit, `DECLARATION` and `CHILDREN`.
6. **Sync.** `begin <parent> <integration_branch> <target> --in-worktree
   aiwork/<parent_name> --wait-secs 120`. A conflict is resolved in the integration
   worktree. When that needs a decision from the user → `### Safe stop`, which aborts it.
7. **Verify** in the integration worktree, holding the mutex, one attempt at a time:

   1. **Read the candidate**: `final-status <parent> --approved <approved commit>`.
      Never reuse an earlier reading, least of all after a repair. It must pass these
      checks:

      | Check | Otherwise |
      |---|---|
      | `DECLARATION` as approved | `### Safe stop` |
      | `CHILDREN` as approved, and `NEXT:READY` | children differ → `### Let go first`, then as `CHILDREN_CHANGED` in item 8; anything else → `### Safe stop` |
      | `TARGET_IN_INTEGRATION:yes` | `### Next round` → item 6 |

      Its `VERIFY_KEY` is that of this run's last **passing** attempt → step 4, nothing
      to run again. It is that of the last attempt that failed **because of the work** →
      step 3.
   2. **Run the gates**: `./ait gates run <parent> --fresh-attempt`, or
      `build-verification.md` when no gate is active. The procedure passes nothing about
      which tests to run.
      - A procedure gate is due (`docs_updated`, for example, asks the user) →
        `### Let go first`, run it, commit what it wrote, → item 6. When it wrote
        something, through `### Next round`. Never the same gate twice without a new
        commit.
      - A failure not caused by the work → `### Let go first`, then ask as
        `### Pre-existing gate failure` does. "Retry" → `### Next round` → item 6.
      - A pending human gate, or a verifier error → `### Safe stop`.
   3. **A failure caused by the work** → `### Next round`, fix and commit there →
      **back to step 1**.
   4. **All passed.** `archive-ready` may list only `merge_approved`; anything else → the
      matching row of step 2. Then read `final-status` again, with the same checks. The
      same `VERIFY_KEY` as in step 1 → this second reading is the **verified candidate**:
      its commit, target tip, `VERIFY_KEY` and `SINCE_APPROVAL`. A different key means
      that the pass was for another commit → `### Next round` → step 1.
8. **Land** the verified candidate. `### Let go first`, then by the candidate's
   `SINCE_APPROVAL`:

   - `none` → land.
   - a list → ask again (NON-SKIPPABLE), naming the candidate's commit and showing only
     the listed commits. "Yes" makes that commit the approved one. "No" → stop in flight.
   - `rewritten` (the approved commit is no longer in the branch) →
     `### Next round` → item 5.

   `final-land` takes `--approved`, `--declaration` and `--children` from the approved
   values, and `--source` and `--target-tip` from the verified candidate:

   | Answer | Next |
   |---|---|
   | `LANDED` | item 9 |
   | `TARGET_ADVANCED`, `SOURCE_CHANGED`, `NOT_LANDED:BUSY:…` | `### Next round` → item 6 |
   | `CHILDREN_CHANGED` | `NEXT:` is not `READY` → stop; otherwise `### Next round` → item 5, then a new verification |
   | `NOT_LANDED:DIRTY_TREE:…`, `NOT_LANDED:WOULD_OVERWRITE:…` | list the files: "Retry" (→ `final-land` again) / "Stop in flight" |
   | `NOT_LANDED:MERGE_FAILED:…` | `abort` at once, then the row of `merge-broker.md` for its answer: stop, or the recovery ladder with the mutex still held |
   | `NOT_LANDED:RETAINED:…` | exactly one `finish`, then the row for its answer, likewise |
   | `LANDED_UNRECORDED` | `reconcile` → item 9. If that fails: one `finish`, its answer handled by its row in `merge-broker.md`, then stop, saying that the work **has landed** and the next pick finishes it |
   | `DECLARATION_CHANGED`, `REFUSED …`, every other `NOT_LANDED:…` (the file names each one from the broker's `begin` list), or a non-zero exit | `### Safe stop`, showing it. The next pick starts with `reconcile` |

9. **Clean up and archive.** When this session still holds the landing reservation (from
   this run or an earlier one; `status` tells): `cleanup --branch`, then `finish`, each
   answer handled by its row in `merge-broker.md`. Otherwise `recover-cleanup`. Then Step
   9's normal archive and output handling.

**`### Next round`** counts every repetition (`verify_round`):

- Below 3 → add 1 and go on. The mutex stays as it is, held or not.
- At 3 → `### Let go first`, then the user decides. Several routes arrive here with the
  mutex already released, and another task may hold it by then. That is `NOT_HELD`: the
  question is asked, and the other task's reservation is not touched.
  - "3 more rounds" → count from 0 again, then item 6 (item 5 when that was the
    destination). The resumed round is the first of the three: a repair is counted when
    step 3 is reached, anything else at once. The sync takes the mutex again, waiting for
    another task if needed, and merges whatever landed meanwhile. Item 7 reads a new
    candidate. Earlier readings are not used.
  - "Stop in flight" → stop; the mutex is already free.

**`### Safe stop`** is `release-sync --stop`, then stop in flight. It asks nothing:

- `NOT_HELD`, `RELEASED` → an ordinary stop. After an aborted merge the worktree is clean
  at its last commit, and a later sync may start again.
- `RELEASED:merge_left`, `RELEASED:edits_left` → name the files. Nothing merges into the
  integration worktree until they are settled: `begin` refuses it (`DIRTY_TREE`,
  `STALE_MERGE_RESIDUE`), and the next pick stops at `WORKTREE_DIRTY`. Other tasks merge
  elsewhere, so releasing is safe for them.
- `LANDING_HELD` → with a known broker verdict, its row in item 8. Without one, item 2's
  first case: `reconcile`, and if that refuses, stop with the mutex still held and the way
  to release it.
- `STILL_HELD:…`, `UNKNOWN:…` → say exactly that, with the recovery ladder.

Other sessions' files are never stashed or committed.

**Why test-map support needs nothing here:** item 7 makes the same gate call as every
other route. When the `tests_pass` verifier starts selecting tests (t1859), the final
merge gets cheaper with no change to this procedure.

**Other skill text**

- `SKILL.md` Step 9: handle `PARENT_INTEGRATION_PENDING:` and
  `INTEGRATION_NOT_LANDED:`, and list the new procedure.
- `workflow-end.md`: `next sibling: none — all children done; /aitask-pick <P> runs
  the final merge into <target>`. No new banner line.
- `aitask-pickrem` and `aitask-web-merge`: one bullet per new output line. A headless
  run stops at `INTEGRATION_NOT_LANDED:`. `aitask-pickweb` needs no change.
- `merge-broker.md`: the five new `begin` answers, and a table for `recover-cleanup`.

### 12. Record the open gap in t2510_8 and t2510_9

Done first after approval, together with the t2648 note, so that it is on record even if
this task stops early. The text goes into each task file and into its existing plan,
because the agent that picks the task follows both. Only additions, committed by path.

**t2510_8**, new implementation step and acceptance criterion:

- *Session death during a landing*, forced with files and signals, never with sleeps: stop
  the landing's git process while it writes (for example with a slow smudge filter), kill
  the session process and `final-land`, let another task take over the dead reservation,
  merge and release it. Then try to create a child, and let the old git process finish.
- Assert whether a child was admitted beside a completed landing, and whether both merges
  are intact. If the gap shows, the test pins it as a **known gap** and does not hide it.
- Read first: the inherited writer lock of `t2542_1`, if its experiments have run (a child
  process that outlives a killed publisher keeps the lock), and `t2629`, which has the same
  pattern in the gate ledger. Neither is a dependency.
- Record the result in the plan's Final Implementation Notes and send it to t2510_9 with
  `./ait note`.

**t2510_9**, new **first** step and acceptance criterion:

- Before the preview gate is removed, one of these is written in its plan: the change that
  closed the gap, with t2510_8's test passing as closed; or the user's explicit decision
  to accept the risk, with the date and the test result it was based on. The question is
  NON-SKIPPABLE. Without either, the gate stays.

t2510_9 already depends on t2510_8, so the order needs no new dependency.

### 13. Generated files and docs

Re-render the goldens and the tracked remote prerenders, never by hand. Update the
helper's header text, the archive `--help`, and the two gate documents. No new helper
script is added, so no allowlist changes.

## What this version gives up

- A dirty main checkout blocks the landing until it is clean or t2542's `publish`
  exists.
- The final merge needs an attended session, and not attended Codex.
- The mutex is free for a moment between verification and landing, and longer whenever
  the user is asked something. Another merge can land there and cost one of the 3 rounds.
- Verification results are not kept across sessions. A run that stops verifies again on
  the next pick, and asks for approval again.
- If the target is checked out nowhere, the integration branch is kept and reported.
- An ignored file created in the instant between the overwrite check and a real merge is
  not protected. Ordinary merges in the main checkout keep git's default, as today;
  t2542 addresses them.
- After a crash with an open `intent`, creating a child of that parent is refused while
  **any** merge holds the mutex, and until a reservation left by the crash is settled.
- After a crash during the landing itself, the mutex can stay held until the user has
  released it. Nothing guesses that the old process is gone.
- The session-death gap (decision 1) stays open during the preview. The same can happen
  when the user releases a leftover landing reservation while its old process still runs,
  which is why step 11 tells them to check first.
- A landing made in another clone is reported, not adopted automatically.

## Files to change

- `.aitask-scripts/aitask_integration.sh`
- `.aitask-scripts/aitask_merge_task.sh`
- `.aitask-scripts/aitask_archive.sh`
- `.aitask-scripts/aitask_update.sh`
- `.aitask-scripts/aitask_create.sh`
- `.claude/skills/task-workflow/integration-final-merge.md` (new)
- `.claude/skills/task-workflow/SKILL.md`
- `.claude/skills/task-workflow/merge-broker.md`
- `.claude/skills/task-workflow/workflow-end.md`
- `.claude/skills/aitask-pickrem/SKILL.md.j2`
- `.claude/skills/aitask-web-merge/SKILL.md`
- `.claude/skills/task-workflow-remote-/SKILL.md`
- `.claude/skills/task-workflow-remote-/merge-broker.md`
- `.claude/skills/task-workflow-remote-/workflow-end.md`
- `.claude/skills/task-workflow-remote-/integration-final-merge.md` (new)
- `.claude/skills/aitask-pickrem-remote-/SKILL.md`
- `.agents/skills/task-workflow-remote-codex-/SKILL.md`
- `.agents/skills/task-workflow-remote-codex-/merge-broker.md`
- `.agents/skills/task-workflow-remote-codex-/workflow-end.md`
- `.agents/skills/task-workflow-remote-codex-/integration-final-merge.md` (new)
- `.agents/skills/aitask-pickrem-remote-codex-/SKILL.md`
- `.opencode/skills/task-workflow-remote-/SKILL.md`
- `.opencode/skills/task-workflow-remote-/merge-broker.md`
- `.opencode/skills/task-workflow-remote-/workflow-end.md`
- `.opencode/skills/task-workflow-remote-/integration-final-merge.md` (new)
- `.opencode/skills/aitask-pickrem-remote-/SKILL.md`
- `tests/test_archive_parent_autoarchive.sh` (new)
- `tests/test_integration_undeclared_paths.sh` (new)
- `tests/test_integration_final_merge.sh` (new)
- `tests/lib/integration_fixture.sh`
- `tests/test_integration_resolver.sh`
- `tests/test_merge_broker_rendered_verdicts.sh`
- `tests/test_skill_render_task_workflow.sh`
- `tests/test_workflow_end_banner_contract.sh`
- `tests/golden/procs/task-workflow/SKILL-default.md`
- `tests/golden/procs/task-workflow/SKILL-fast.md`
- `tests/golden/procs/task-workflow/SKILL-remote.md`
- `tests/golden/procs/task-workflow/merge-broker-default.md`
- `tests/golden/procs/task-workflow/integration-final-merge-default.md` (new)
- `tests/golden/procs/task-workflow/integration-final-merge-fast.md` (new)
- `tests/golden/procs/task-workflow/integration-final-merge-remote.md` (new)
- `tests/golden/skills/aitask-pickrem/SKILL-remote-claude.md`
- `aidocs/gates/gate-guarded-archival.md`
- `aidocs/gates/ledger-driven-reentry.md`
- `aitasks/t2510/t2510_8_e2e_acceptance_under_preview.md`
- `aitasks/t2510/t2510_9_activate_integration_mode.md`
- `aiplans/p2510/p2510_8_e2e_acceptance_under_preview.md`
- `aiplans/p2510/p2510_9_activate_integration_mode.md`

## Verification

New `tests/test_integration_final_merge.sh`, in scratch repositories with the preview
variable set. Each assertion names the behaviour it checks, and each race test proves
that the blocked side really waited.

**What an approval covers**
- The target advances, is merged in cleanly and lands with the original `--approved`
  commit.
- Each of these is listed by `SINCE_APPROVAL` and refused by `final-land` until the new
  commit is approved: a fix, a hand-resolved conflict, a clean-looking merge with extra
  edits, a merge of some other branch, a commit by another session.
- `integration_target` switched from `main` to another branch **at the same commit** →
  `DECLARATION_CHANGED`, no record written, neither branch moved. The same for the branch
  and the base. The same three edits injected between the comparison and the record →
  nothing merged and no record left.
- The target moves between the sync and the landing → `TARGET_ADVANCED`, nothing merged.
- **The target moves after `intent` is written and before the broker takes the mutex** (the
  scratch project's broker is wrapped so that it waits for a file) → the bare
  `TARGET_ADVANCED`, nothing merged, record cleared and committed, both locks free. After
  a new sync and verification, `final-land` lands with the **same** `--approved` commit.
- The same with a commit on the integration branch → the bare `SOURCE_CHANGED`, and
  `SINCE_APPROVAL` then lists exactly that commit.
- The same with a blocked release → `NOT_LANDED:RETAINED:TARGET_ADVANCED`, mutex held. A
  record that cannot be cleared → `REFUSED RECORD_NOT_CLEARED`; together with a failed
  merge the answer stays `NOT_LANDED:MERGE_FAILED:…`.
- Every answer `final-land` can give is named in the rendered procedure's table. The test
  builds the list from the broker's own `begin` vocabulary, so a verdict added later
  cannot fall into the last row unnoticed.
- `merge.ff=false` still lands exactly the verified commit; a plain `begin` under the
  same setting is unchanged.

**Bounded rounds**
- At the limit, after the release and before any answer: an unrelated task's `begin`
  answers `MERGE_OK` and lands. "3 more rounds" then syncs that change in, the new
  candidate has a new `VERIFY_KEY`, and landing without a new attempt is not possible.
- **`release-sync --stop`, unfinished conflict, abort works** → `RELEASED`; the worktree is
  clean at its last commit. The next `begin` there is **allowed**: it starts the merge
  again (`MERGE_CONFLICT` for the same conflict, `MERGE_OK` once the conflict is gone).
- **The abort fails** (a planted `index.lock` in that worktree's git directory) →
  `RELEASED:merge_left`; the conflicted files and the unfinished merge are unchanged, and
  the next `begin` there answers `STALE_MERGE_RESIDUE`.
- **Uncommitted edits in tracked files, no merge** → `RELEASED:edits_left`; the edits are
  byte-identical, and the next `begin` there answers `DIRTY_TREE`. After they are
  committed it is allowed.
- In all three cases the mutex is free and an unrelated task's merge works.
- **The limit is reached when the mutex is already free, or another task has it**
  (`TARGET_ADVANCED`, `BUSY`, after a procedure gate): `release-sync` answers `NOT_HELD`
  and exits 0, and the other task's reservation is unchanged and can still be finished by
  its owner. The same when the other task takes it between the look and the `finish`.
- **Every answer of `release-sync`**, with and without `--stop`, against a real
  reservation, including another session of the same parent, an incomplete record and a
  landing reservation, which is never released.
- **A blocked release** (leaked guard) in the state before a procedure gate, before the
  question about an existing failure, before the round question and before the renewed
  approval: `STILL_HELD:RETAINED:release_failed`, non-zero exit. After the guard is
  cleared, `release-sync` releases and an unrelated `begin` answers `MERGE_OK`.
- A check on the rendered procedure: every way back to items 5, 6 and 7 goes through
  `### Next round`, except the user's own "Retry" of a landing and a procedure gate that
  wrote nothing. Every question, procedure gate and `final-land` from item 6 on is
  directly preceded by `### Let go first`, and the file calls `finish` nowhere except
  after a landing answer.

**What an attempt verified**
- A failing attempt at the approved commit, a repair commit, then a passing attempt:
  the reading before the second attempt names the repair commit and has a new
  `VERIFY_KEY`; the one after it is identical; `SINCE_APPROVAL` lists exactly the repair
  commit.
- With that candidate, `final-land` refuses the first approved commit
  (`SOURCE_CHANGED`), and refuses the old commit as `--source`. After the repair commit
  is approved, exactly that commit lands.
- A commit made while a passing attempt runs (the test verifier commits) → the two
  readings have different keys.
- A check on the rendered procedure: the repair route returns to the reading in item 7
  step 1, and `--source`, `--target-tip` and `SINCE_APPROVAL` come from the verified
  candidate.

**Output of `final-status`**
- In `tests/test_integration_resolver.sh`, whose exact-output assertion is extended: the
  names and the token are printed together, the token is the hash of the printed
  `DECLARED:` line, and the names equal those of `resolve`.
- Changing the branch, the base or the target changes both lines. An error still prints
  nothing at all.

**Reusing a verification**
- `VERIFY_KEY` changes with the commit, the declaration and the children, and with
  nothing else.
- A child created and finished without a commit after the approval → `CHILDREN_CHANGED`,
  a different `VERIFY_KEY`, and a second full gate run (counted by a test verifier) before
  the landing succeeds.

**Files git does not track**
- An ignored file in the main checkout at a path the landing starts tracking →
  `WOULD_OVERWRITE`, and its bytes are unchanged. The same in the integration worktree
  for a real, non-fast-forward sync, for an ignored file inside a replaced directory, and
  for one where a parent directory is needed.
- Control: the same real merge with only `--no-overwrite-ignore` loses the file, which
  shows why the broker's own check is needed. Moving the file away lets it proceed.

**Mutex ownership after failures**
- A landing that fails after the checkout (a planted `main.lock` leaves the merge staged)
  → `NOT_LANDED:MERGE_FAILED`, `abort` answers `ABORT_UNSAFE`, the mutex is reported as
  held, and the recovery command clears it.
- A landing that fails before touching anything → `abort` releases.
- A release blocked by a leaked guard, at the sync's `finish` and inside `begin` →
  `RETAINED`, no renewed approval, no landing, recovery named.
- A landing record that cannot be committed → `LANDED_UNRECORDED`, then `reconcile`
  promotes it while the mutex is still held.
- After every released case, and after each recovery, an unrelated task's `begin` answers
  `MERGE_OK`.

**Children**
- A pending child or a dirty integration worktree → `NEXT:` is not `READY`.
- `children_to_implement` and the child files disagree, in both directions and for a Done
  child that is not archived → `CHILDREN_DISAGREE`, and `final-land` refuses.
- Child creation from a linked worktree during `final-land` (batch, draft finalize,
  manual-verification seeder): waits, then is refused as landed.
- Loose and bundled children give the same list; an unreadable bundle is an error.

**A landing that outlives its `final-land`** (`final-land` is killed with SIGKILL, its
broker survives; both orders are forced with files, never with sleeps)
- *Reclaimed first:* the scratch project's broker is wrapped so that it waits before it
  starts. A child creation reclaims the child lock, finds the mutex free and the target
  without the commit, clears `intent` and creates the child. The broker then runs with
  the old token → `CHILD_LOCK_LOST`, target and checkout unchanged, mutex free.
- *Broker first:* it stops in its existing test hook, after the token check. A child
  creation reclaims the child lock, sees the reservation and is refused, with `intent`
  unchanged. The broker goes on and lands. The next child creation promotes the record and
  is refused as landed.
- The same order, but the merge fails: still refused until `abort` has released the mutex;
  then `intent` is cleared and the child is created.
- A pick with an open `intent` and this parent's reservation held releases nothing by
  itself; a check on the rendered procedure covers the same rule.
- A missing, unreadable and different `owner` file each refuse and release.
- A late broker meets a newer reservation of the same parent → exit 2, and that
  reservation is still held.

**Recovery**
- Stopped between landing and record: a re-pick promotes and archives without a second
  merge; a child creation is refused.
- An intent whose merge never happened is cleared, and the child is admitted.
- From a different session, before cleanup and after the branch is gone: both reach
  archival. `recover-cleanup` answers `BUSY` for a live holder and refuses unlanded
  commits.

**Archival**
- Direct `aitask_archive.sh <parent>` and `--status Done` before landing: refused with
  nothing written. The printed way out works.
- A split parent with only a plan `## Risk` section reaches archival.
- A dirty main checkout leaves the parent in flight.
- The whole path with a non-default `integration_branch`, and the same parent without
  the preview variable behaving like an undeclared one.

The two pre-phase tests pass before the first edit and after the last one.

Existing checks: `test_archive_*.sh`, `test_parallel_child_create.sh`,
`test_draft_finalize.sh`, `test_create_manual_verification.sh`,
`test_gate_guarded_archival.sh`, `test_merge_lock_broker.sh`,
`test_merge_lock_concurrency.sh`, `test_merge_broker_rendered_verdicts.sh`,
`test_task_workflow_integration.sh`, `test_integration_resolver.sh`,
`test_skill_render_task_workflow.sh`,
`test_workflow_end_banner_contract.sh`, `./.aitask-scripts/aitask_skill_verify.sh`, and
`shellcheck` on the touched scripts. Failures are compared with an unmodified worktree,
because other sessions have uncommitted changes in this checkout.

**Walk-through of the text.** t2510_8 runs only the helper commands, so the text is
followed here once: in a scratch project with the preview on, the implementing agent
follows the rendered procedure literally, running each command as written, with the user's
answers scripted. The route covers a target that moved, one repair with its renewed
approval, the landing and the archive. Unclear or wrong steps are fixed in the text.

After step 12, both task files and both plans contain the
session-death requirement, and nothing else in them has changed (`./ait git diff`).

Then **Step 9 (Post-Implementation)**: commit by path as `feature: … (t2510_5)`,
verify, archive, write notes for the sibling tasks, and send the two t2542 notes.

## Risk

### Code-health risk: medium
- The archive script decides parent archival for every task family; a mistake keeps ordinary parents open or archives them wrongly · severity: medium (residual — addressed by inline pre-phase characterize_parent_autoarchive) · → mitigation: inline pre-phase characterize_parent_autoarchive
- Child creation, `--status Done` and the broker's `begin` gain new branches on paths that every task uses · severity: low (residual — addressed by inline pre-phase pin_undeclared_paths) · → mitigation: inline pre-phase pin_undeclared_paths
- Two locks are held together during the landing; a missed release blocks child creation or every other merge, and a wrong recovery order could admit a child beside a landing · severity: medium · → mitigation: none (one fixed order, owner token checked by the broker; both orders tested above)
- t2542 will change the same broker code, and moving the final merge to it means reworking the sync, verify and land steps · severity: medium · → mitigation: none (differences listed above and sent as notes to t2648, t2542_2 and t2542_3; landing stays in one verb)
- A session that dies during a landing can leave a git process writing while another task merges or a child is admitted · severity: medium · → mitigation: none here (deferred for the preview by decision 1; t2510_8 tests it, t2510_9 cannot activate without a fix or an explicit acceptance)

### Goal-achievement risk: medium
- The final-merge procedure is instructions for an agent; its commands are tested, but the text is followed only once, by the agent that wrote it, and with scripted answers · severity: medium · → mitigation: none (walk-through above; the feature stays behind the preview until t2510_9)
- On a very busy target, 3 rounds may not be enough and the user has to decide · severity: medium · → mitigation: none (accepted: no merge scheduling here; the target-only case never needs a new approval)

### Planned mitigations
- timing: pre-phase | name: characterize_parent_autoarchive | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: parent auto-archive regression | desc: pin today's PARENT_ARCHIVED behaviour for ordinary parents before editing the archive script
- timing: pre-phase | name: pin_undeclared_paths | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: new branches in child creation, direct completion and begin | desc: pin output and result of the shared paths for a parent without a declaration

## Post-Review Changes

### Change Request 1 (2026-12-28 13:45)
- **Requested by user:** six review concerns, to be verified and fixed when valid. All six were reproduced or confirmed in the code, and all six are fixed.
- **Changes made:**
  - *Late source movement* — the broker compares both branch tips again as the last step before the fast-forward, after the checkout, the hook and the local-file check. A late commit answers `SOURCE_CHANGED`, merges nothing and releases. `cleanup --branch` now answers `CLEANUP_UNLANDED_COMMITS:<n>` and removes nothing when the integration branch has commits the target lacks, as `recover-cleanup` already did; before, it removed the worktree and kept only the branch.
  - *Uncommitted landing record* — a pick that finds any landing record, `landed` included, runs `reconcile` before the cleanup. `REFUSED RECORD_NOT_COMMITTED` removes nothing and stops, saying that the work has landed. `reconcile` no longer asks for a clean task file when the `landed` record is committed already.
  - *Ignored file named `-`* — the overwrite check uses a flag of its own instead of the path `-` for "nothing is there".
  - *Completion guard* — `--status Done` is judged by the declaration the call would leave. A call that changes integration fields and leaves the parent Done with a declaration is refused (`INTEGRATION_NOT_LANDED:`, exit 2, nothing written); removing the declaration and completing in one call works. The interactive editor cannot change these fields, so its check on the freshly read file stands.
  - *Recovery control flow* — new section `### Landing left open`: one `reconcile`, then the cleanup or a terminal stop. `NOT_LANDED:NO_VERDICT`, the row for unknown answers (which had the same cycle) and `### Safe stop`'s `LANDING_HELD` go there. It never leads back to the landing or to `### Safe stop`.
  - *Feedback while held* — `### Stop in flight` asks the broker's `status` who holds the mutex now. Free, or held by another task: normal Step 9b. Otherwise recovery is shown first and only the usage step (Step 0) of `satisfaction-feedback.md` runs. That file listed "the only valid skips" of its question, so this caller was added there.
- **Files affected:** `.aitask-scripts/aitask_merge_task.sh`, `aitask_integration.sh`, `aitask_update.sh`, `lib/integration_fields.sh`; `.claude/skills/task-workflow/integration-final-merge.md`, `merge-broker.md`, `satisfaction-feedback.md` (added with `ait claims add`) with their goldens and remote prerenders; `tests/test_integration_final_merge.sh`; `aidocs/gates/gate-guarded-archival.md`, `aidocs/gates/ledger-driven-reentry.md`.
- **Tests added:** a commit from the broker's hook after the checkout; a commit between landing and cleanup; a record that reached the file but not its commit; a lost broker answer settled by the same session; files and directories named `-` and `@`; the combined flags in both directions; checks on the rendered text for the open-landing routes, the settled record, and the held stop including the indirect question of the default profile. Five new single-defect copies, all caught (21 of 21).
- **Concern resolutions:** no feedback item was about a documentation page. The behaviour two pages describe changed: `ledger-driven-reentry.md` (row for a `landed` record) and `gate-guarded-archival.md` (update that also changes the fields) were corrected and reviewed again.
- **Also checked:** the note from t2642 (landed as 2e4a78db5). Its paragraph in `merge-broker.md` is kept, and the cleanup question now points to its remedies.

### Change Request 2 (2026-12-28 15:35)
- **Requested by user:** two further concerns, both reproduced and valid.
- **Changes made:**
  - *Wrong destination branch* — right before the merge the broker now also checks which branch is checked out, not only which commits the refs name. Another branch, or a detached checkout, answers `PREFLIGHT_HEAD_MISMATCH:<target>:<actual>`, merges nothing and releases. The branch and both tips are compared before the local-file check and again after it. The sync in the integration worktree had the same window and gets the same check. After a landing the broker looks at the target branch itself, no longer at HEAD.
  - *Stale target recovery* — `CLEANUP_UNLANDED_COMMITS` has two causes. The procedure reads `LANDING_IN_TARGET:` from `final-status` first: `yes` → later commits on the branch, with the repair for those; otherwise the local target lacks the recorded landing → bring the target up to date and pick again, with no change to the integration branch. `merge-broker.md` explains both causes for `cleanup` and `recover-cleanup`.
- **Files affected:** `.aitask-scripts/aitask_merge_task.sh`; `integration-final-merge.md`, `merge-broker.md` with goldens and remote prerenders; `tests/test_integration_final_merge.sh`; `aidocs/gates/ledger-driven-reentry.md`.
- **Tests added:** a switch to another branch at the same commit, and a detached checkout, both from the broker's hook, for the landing; the branch switch for the sync; the same approval lands afterwards; a stale target and a later commit giving the same answer with different evidence; checks on the rendered recovery guidance with planted defects. 23 of 23 single-defect copies caught.
- **Concern resolutions:** no feedback item was about a documentation page. The row for a `landed` record in `ledger-driven-reentry.md` now names the stale target too, and was reviewed again.

### Change Request 3 (2026-12-28 16:35)
- **Requested by user:** one concern, reproduced and valid: a merge with `--in-worktree` checked local files against one incoming commit and could merge a newer one, silently replacing an ignored file.
- **Changes made:**
  - The incoming commit (the approved revision when there is one, else the branch tip) is resolved once and used for the check and for the merge. What the target got later comes with the next round, which sees the file.
  - The other input had the same gap, found while testing: a commit on the integration branch after the file comparison let git replace a file that this commit had just stopped tracking. The checkout's commit is now read before the check and compared after it. A difference answers `WOULD_OVERWRITE:(not checked - <branch> got a new commit during the check)`, merges nothing and releases.
  - The computed merge names both sides exactly as the real one does. On a file/directory conflict git writes `<path>~<side>`, so another name would hide an ignored file there. A test found this in the first version of this fix.
  - `merge-broker.md` and the final-merge procedure explain that answer: there is no file to move, the same call can run again.
  - This also covers a child's merge into the integration branch, which uses the same call. The landing was not affected: it already merges the exact commit it checked.
- **Files affected:** `.aitask-scripts/aitask_merge_task.sh`; `merge-broker.md`, `integration-final-merge.md` with goldens and remote prerenders; `tests/test_integration_final_merge.sh`, `tests/test_merge_lock_broker.sh` (added with `ait claims add`: one control followed the changed line, one control is new).
- **Tests added:** a `git` wrapper that commits once, right after a chosen git subcommand: on the target after the merge result was computed, and on the integration branch after the files were compared. Both check the bytes, the merged commit, the mutex and the next sync. Ignored files at the two names git makes up in a file/directory conflict. Three new single-defect copies; all 26 are caught.
- **Concern resolutions:** no feedback item was about a documentation page, and no described behaviour changed there; both pages' claims were checked again.

### Review conclusion (2026-12-28 17:40)
- The last review confirmed the synchronisation fix and asked for no further change here. It deferred two concerns, both tracked before the commit; see **Deferred by the user** below.

## Final Implementation Notes

- **Actual work done:** all plan steps. Archiving the last child of a parent with an integration branch leaves the parent in flight (`PARENT_INTEGRATION_PENDING:`). `/aitask-pick <parent>` then follows `integration-final-merge.md`: settle leftovers, approve, sync, verify, land once, clean up, archive. Behind it are `landing-check`, the new `final-status` lines, `final-land`, `reconcile` and `release-sync` in `aitask_integration.sh`, and the landing form of `begin` and `recover-cleanup` in `aitask_merge_task.sh`. The archive script, `--status Done` and child creation ask the same helper. Everything is behind `AIT_INTEGRATION_PREVIEW=1`; undeclared parents and legacy mode are pinned by a test.
- **Deviations from plan:**
  - A headless run and an attended Codex session stop **before** the claim (`outcome=unchanged`), not in flight after it.
  - `NEXT:` has one more state, `TARGET_MISSING`. A `landed` record with a child still named gives `CHILDREN_DISAGREE`.
  - `release-sync` is not gated by the preview variable: it only lets go of what this parent holds.
  - Uncommitted gate records in the parent's task file are committed with the landing record. Refusing them would have refused every landing, because each gate run leaves some.
  - A declared parent that never had children is refused at archive too. The message prints the command that removes the declaration.
  - From the review rounds: `cleanup --branch` answers `CLEANUP_UNLANDED_COMMITS`, a section `### Landing left open`, and a stop that asks nothing while the mutex may be held (see Change Requests 1 to 3).
- **Files added during implementation:** `.aitask-scripts/lib/integration_fields.sh`, `tests/test_integration_fields_roundtrip.sh`, `.claude/skills/task-workflow/satisfaction-feedback.md` with its rendered copies, `tests/test_merge_lock_broker.sh`. The claims list also names `tests/fixtures/skills/task-workflow/satisfaction-feedback.md.pre-rewrite` and a website blog post: a file search matched them by name, and they were not changed.
- **Issues encountered:**
  - Four review findings had one cause: something was checked, and something else was used afterwards (a branch name read twice, the commit compared but not the checked-out branch, only one of the two inputs of a merge, a stored declaration instead of the resulting one). The rule that came out of it: read each input once, use exactly that, and compare what can still move right before the write.
  - `git merge-tree` must be given the same names as the real merge. In a file/directory conflict git writes `<path>~<name of the side>`.
  - `--no-overwrite-ignore` protects ignored files only in a fast-forward. For a real merge git ignores the option, so the broker checks the files itself.
- **Key decisions:**
  - An approval covers the approved commit, the target branch and the list of children, plus clean merges of the target. `final-land` enforces it; the procedure does not argue with its answer.
  - The target decides whether a landing happened, never the broker's answer. After a lost answer: `reconcile`, no retry.
  - Lock order: `child_<N>`, then the merge mutex. `integration_landing` is written only while `child_<N>` is held.
  - The answer names follow t2542, as agreed at planning.
- **Documentation review:** `aidocs/gates/gate-guarded-archival.md` and `aidocs/gates/ledger-driven-reentry.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. The one finding on each page, no `depth` field, is left as it is: aidocs pages carry no site frontmatter.
- **Deferred by the user:**
  - *Child ID reuse* → note `2026-12-28T15:43:07Z.1bd9818b318689b30c5f5547` to t2510_6. `get_next_child_number` does not read numbered bundles, and `archived_children` counts two children with one id as one, so an approval can outlive a changed set of children. t2510_6 covers it with its child-numbering requirement.
  - *Landing-record commits can take along a later edit of the parent* → bug task t2663. `write_landing` commits the whole task file, and an edit that arrives after the first cleanliness check goes with it. t2510_9 depends on t2663, so the mode is not switched on before it is fixed.
- **Known gap, open during the preview:** a session that dies in the middle of a landing can leave a git process writing while another task takes over the reservation. t2510_8 must test it, and t2510_9 may not activate the mode without a fix or an explicit acceptance.
- **Upstream defects identified:**
  - `tests/test_task_workflow_reentry_drift.sh:466-485 — its negative controls break and restore the real workflow files in .claude/skills/task-workflow, so a session that renders or tests them at that moment reads the broken text (it caused one false golden failure here)`
- **Notes for sibling tasks:**
  - Test fixtures: `tests/lib/integration_fixture.sh` (`int_wrap` runs commands before the broker or the task writer) and `tests/test_integration_final_merge.sh` (`ready_family`, `approve`, `sync_ok`, `land`, `finish`). Run single groups by name, for example `bash tests/test_integration_final_merge.sh late untracked`.
  - The group `procedure` checks the rendered text with planted defects. A new `begin` verdict needs a row in the procedure's landing table, otherwise that group fails.
  - `cleanup` and `recover-cleanup` answer `CLEANUP_UNLANDED_COMMITS` for two different causes; read `LANDING_IN_TARGET:` before advising anything.
  - t2510_7: `final-status` gives everything a display needs (`NEXT:`, `CHILDREN:`, `LANDING:`) and changes nothing.
  - t2510_8: the walk-through of the text covered a moved target, a repair with a renewed approval, the landing and the archive. A stale target, a lost broker answer and an uncommitted record were tested through the helpers only.
  - Existing procedures that ask the user while holding the merge mutex (Step 9's fix rounds, the own mode in `integration-child.md`, "Retry cleanup" in `merge-broker.md`) are unchanged; t2648 was told about the first two.
