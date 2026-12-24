---
Task: t2510_4_child_merge_in_integration_worktree.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-24 09:51
---

# t2510_4 — child merge in integration worktree

## Context

A child in **own** mode has its own branch, cut from its parent's integration
branch. Its work must merge back into the integration branch without checking
that branch out in the shared root. Today `integration-child.md`
`## Step 9 (own)` stops with "not available yet". This task adds the broker
support and replaces that stop with a working merge → verify → clean up →
archive route.

Design source of truth: `aiplans/p2510_parent_integration_branch_for_child_tasks.md`.
Everything stays behind `AIT_INTEGRATION_PREVIEW=1`. A task without the
declaration, and every broker call without the new flags, behaves as today.

## What verification changed (2026-12-23)

The first version of this plan was checked against the current code.

- **Cleanup cannot work as planned.** `aitask_task_worktree.sh remove` runs
  `git branch -d` from the main root. The root's HEAD is `main`, and an own child
  is merged into the integration branch, so git refuses
  (`BRANCH_KEPT unmerged_into:main` → `CLEANED_PARTIAL`) and the task can never
  archive. → `--merged-into` (step 2).
- **Recovery would act on the root.** `abort`, `handoff-repair` and
  `force-release` use the caller's directory. `force-release --reset-hard` for a
  merge parked in the integration worktree would reset the **root**, discarding
  other sessions' edits. → the reservation records the merge directory (step 1).
  Later verbs read it, so they need no `--in-worktree` flag and a forgotten flag
  cannot hit the root.
- **The merge source is a short name.** `begin` runs `git merge "$task_branch"`, and
  git prefers a same-named tag over the branch. → the new route merges
  `refs/heads/<branch>` (step 1). The ordinary root route has the same defect: it
  is recorded as an upstream defect with its own follow-up, not changed here.
- **t2510_3 landed**: `SKILL.md` Step 9 already dispatches to
  `## Step 9 (own)`. `SKILL.md` is not edited here (another session has it dirty).
- **t2542_2** plans a similar `--in-worktree`. It has not started, and depends on
  a decision gate in t2542_1, which is in flight. This task does not wait. The
  shape (recorded merge directory, `remove --merged-into <ref>`) matches t2542_2's
  plan, and a note tells it what landed.

## Files to change

- `.aitask-scripts/lib/merge_lock.sh`
- `.aitask-scripts/aitask_merge_task.sh`
- `.aitask-scripts/aitask_task_worktree.sh`
- `.claude/skills/task-workflow/integration-child.md`
- `.claude/skills/task-workflow/merge-broker.md`
- `.claude/skills/task-workflow-remote-/integration-child.md`
- `.claude/skills/task-workflow-remote-/merge-broker.md`
- `.agents/skills/task-workflow-remote-codex-/integration-child.md`
- `.agents/skills/task-workflow-remote-codex-/merge-broker.md`
- `.opencode/skills/task-workflow-remote-/integration-child.md`
- `.opencode/skills/task-workflow-remote-/merge-broker.md`
- `tests/golden/procs/task-workflow/integration-child-default.md`
- `tests/golden/procs/task-workflow/integration-child-fast.md`
- `tests/golden/procs/task-workflow/integration-child-remote.md`
- `tests/golden/procs/task-workflow/merge-broker-default.md`
- `tests/test_merge_lock_broker.sh`
- `tests/test_task_worktree_helper.sh`
- `tests/test_task_workflow_integration.sh`
- `website/content/docs/development/merge-mutex.md`

## Implementation steps

### Pre-phase (risk mitigations)

`[broker_in_worktree_spike]` In a scratch repo under the session's TMPDIR: the
root on `main` with a dirty tracked file, a linked worktree on an integration
branch, and a task branch with its own worktree. **Before editing anything**:

1. Run the root's **unmodified** broker `begin` with the integration worktree as
   cwd. Expect `MERGE_OK`, root HEAD and dirty file unchanged, and `BUSY` from a
   second `begin` in the root.
2. After removing the task worktree, run `git branch -d` on the task branch from
   the root (expect a refusal) and from the integration worktree (expect a
   delete). Repeat the second with an upstream that lacks the commits, and with
   the branch held by a paused rebase (expect both to refuse).

If 1 fails, or 2 deletes something it must not, **stop and re-plan**. Otherwise
the scripts become the test cases below.

### 1. Merge directory in the broker

`lib/merge_lock.sh`:
- Add the field `merge_dir` to `_MERGE_LOCK_FIELDS` and the publish `case`.
- `merge_lock_acquire` takes it as an optional 5th argument, default empty.
  Empty means the caller's directory, as today.

`aitask_merge_task.sh`:
- `begin … --in-worktree <path>`:
  - Shape check as in `validate_worktree_path`: charset, not absolute, no `..`.
  - Then `aitask_task_worktree.sh resolve "<task_id>" --branch "$out_branch"` must
    answer `USABLE <p>`, with `<p>` canonically equal to `<path>`.
  - Any failure → `usage_err` (exit 2, reason on stderr) before the mutex. No new
    verdict.
  - The Codex merge guard still runs first, from the root.
  - **After acquiring, prove the worktree again** with `_enter_merge_dir` (below):
    `begin` can wait for minutes, and the directory can be moved or replaced
    meanwhile. On a mismatch no git command runs in either tree:
    - newly acquired reservation → release it and answer
      `PREFLIGHT_CHECKOUT_FAILED:merge worktree changed while waiting: <path>`
      (an existing verdict that means "released, nothing merged");
    - re-entered reservation (`_begin_attempt` sets a flag) → exit 2, still held,
      because it may cover an earlier merge.
  - The existing `MERGE_HEAD`, `DIRTY_TREE`, missing-branch and foreign-worktree
    checks then apply to the worktree.
  - **Skip `git checkout`** in this mode: a HEAD on another branch answers
    `PREFLIGHT_HEAD_MISMATCH`, never a switch.
  - **Merge source:** `git merge -m "Merge branch '<b>' into <out>"
    "refs/heads/<b>"`, so a same-named tag cannot win. The Codex approved-revision
    path keeps merging its approved commit. Without the flag the merge command is
    unchanged.
- `_begin_attempt` passes the directory on. A same-owner re-entry whose recorded
  `merge_dir` differs from the requested one is refused with exit 2, and the
  reservation stays held.
- New `_enter_merge_dir <lock_dir>`:
  - empty field → return 0 without moving;
  - directory missing → return 1;
  - otherwise `cd` into it **first**, which pins the directory this process works
    in, then prove that directory from the **original repository**:
    `aitask_task_worktree.sh resolve … --branch <recorded output_branch>`, run in
    a subshell at the original root, answers `USABLE <p>`; `<p>` is the current
    directory (`-ef`); and both have the same git common directory. A checkout
    switched to another branch, detached, moved, or replaced by another
    repository → go back to the original directory and return 2.
- Callers, each before its first git call on the tree:
  - `abort`: failure → `ABORT_FAILED:merge worktree unusable: <dir>` (kept).
  - `handoff-repair`: failure → `REPAIR_INTERNAL_ERROR:merge worktree unusable:none`.
  - `force-release`: the identity check runs in the dry run **and again inside the
    guarded section**, directly before `merge --abort` / `reset --hard`. Missing
    directory → there is no tree to repair, so release without touching any;
    identity mismatch → `RECOVERY_FAILED:…`, with nothing reset and the
    reservation kept. The dry run prints the merge directory, and prints no armed
    command on a mismatch.
    `_fr_snapshot` gains `merge_dir`, so the holder token covers it.
- The verdict vocabulary is unchanged.

### 2. Cleanup

`aitask_task_worktree.sh remove … --merged-into <branch>`:
- Same name validation as `--branch`; only valid for `remove`.
- Find the worktree that holds `<branch>` with the existing `classify_record`
  (`USABLE`, or `MAIN` → main root). None →
  `BRANCH_KEPT target_not_checked_out:<branch>`.
- Require the task branch to be an ancestor of `refs/heads/<branch>`, else
  `BRANCH_KEPT unmerged_into:<branch>` / `PRESERVED`.
- Delete with `git -C <that worktree> branch -d`. Git's own merged and in-use
  checks still apply, and `-D` is never used.
- Without the option nothing changes.

Broker `cleanup`:
- When the reservation has a `merge_dir`, pass
  `--merged-into <recorded output_branch>`. The caller passes nothing.
- `cleanup --branch <ref>` (for t2510_5's final merge): validate the name, require
  the recorded source to **equal** `<ref>` (`TARGET_MISMATCH` otherwise, also when
  nothing is recorded), and delegate `remove --branch <ref> --strict`.

### 3. `integration-child.md` `## Step 9 (own)`

Replace the stop. Fixes are always made and committed in the child's **own**
worktree and merged again, so nobody edits the integration worktree and the
repair marker stays unused.

**Which stop to take depends on whether a reservation may be held.** Define
`reservation` as `possible` or `none`. It is never assumed: item 0 reads it on
entry, the first `begin` call of item 4 sets it to `possible`, and only a `finish` or
`abort` that reports the release sets it back to `none`.

- `possible` → every stop goes through `### Release, then stop`, never directly to
  `### Stop in flight` or `## Evidence-preserving stop`: those release nothing, and
  a live session's reservation blocks every other merge.
- `none` → stop directly, with **no broker call**. This covers the whole of
  `### Verify work already merged`, which may only be entered with `none`.

The shared `### Authorize round` and `### Pre-existing gate failure` both end in
`### Stop in flight`. Each gains one line: "own mode with `reservation=possible`:
through `### Release, then stop`". Their retries return to the section that called
them.

0. **Read the reservation** with the broker's `status`, before anything can stop. An
   earlier run of this same session may have been interrupted while holding it:
   `cleanup` never releases.
   - `FREE` / `FREE_GUARD_PRESENT`, or `HELD:` by **another** task → `none`. Leave
     another holder alone.
   - `HELD:<task_id>|…` (this task, whatever session) → `possible`.
   - `HOLDER_INCOMPLETE`, a non-zero exit or an unreadable line → unknown →
     `### Stop in flight` with the recovery ladder. Never read it as `none`.
1. **Prove the workspace**, as shared Step 1 does but with `mode=own`: `AGREE`,
   same `parent=` / `branch=`, `cut=yes`, `wt=USABLE`, `landing=none`, marker
   `none` / `closed`. Else → Evidence-preserving stop. Never call `ensure`.
2. **Is the branch still there?**
   - `refs/heads/aitask/<task_name>` exists → item 3.
   - Missing, and `child-edits` reports `commits` above 0 → an earlier run merged
     it and cleaned up. With `reservation=none` → `### Verify work already merged`.
     With `possible` → **settle it first**: that run was interrupted between
     `cleanup` and `finish`. Run `finish "<task_id>"`, which checks the ownership:
     - `RELEASED` / `NOT_HELD` → `none` → `### Verify work already merged`;
     - `RETAINED:release_failed` → still held → the recovery ladder, then
       `### Stop in flight` saying so;
     - `NOT_OWNER_SESSION` → another session of this task holds it. Never force it:
       show the recovery ladder → `### Stop in flight`;
     - `NOT_HOLDER` → the mutex has passed to another task → `none` → continue;
     - `HOLDER_INCOMPLETE` or a non-zero exit → unknown → `### Stop in flight`.
   - Missing otherwise → Evidence-preserving stop.
3. **Uncommitted work in the own worktree** → commit it through
   `## Step 8 commit` first. Then Step 9's queue probe, its NON-SKIPPABLE merge
   approval naming the integration branch, and its merge-approved record. The
   approval also covers re-merging this child's own fixes in this session, and
   the question says so.
4. **Merge** through `merge-broker.md` `## Entry`, from the main root, adding
   `--in-worktree "<worktree= of child-plan>"`.
   - `DIRTY_TREE`: the edits are in the integration worktree and belong to
     siblings in shared mode. Never commit, stash or undo them. Ask "Retry" /
     "Stop in flight"; headless stops.
   - A conflict is resolved and committed in the integration worktree, or aborted.
   - A non-zero exit is not a verdict, and on a retry the reservation may still be
     held → `### Release, then stop`, showing stderr.
5. **Verify** with shared Step 3 (one `--fresh-attempt`) in the integration
   worktree, holding the reservation. Handle **every** outcome:

   | Outcome | Then |
   |---|---|
   | `verdict=error`, `ga_rc` not 0, no single `ATTEMPT:` line, `NO_REVISION`, or build §2 | `### Release, then stop`: diagnose the verifier |
   | `verdict=pending` | `### Dispatch an unmet procedure gate`; when none can be dispatched → `### Release, then stop`, naming `not_run=` |
   | `verdict=pass`, or `set=empty` with build `pass` / `skip` / `none` | item 6 |
   | `fail` caused by this task | `### Fix and merge again` |
   | gate `fail`, none of it caused by this task | `finish`, then `### Pre-existing gate failure`, where "Retry" returns to item 4 |
   | legacy build `fail`, not caused by this task | log it in the plan → item 6 |

6. **Human and procedure gates.** The fresh attempt never runs them, and answers
   `pass` when they are the only gates. Run plain `./ait gates run <task_id>` once
   in the integration worktree, still holding the reservation:
   - *needs agent* (a procedure gate) → `### Dispatch an unmet procedure gate`.
   - pending human gate → surface it; never self-signal → `### Release, then stop`.
   - `fail` / `error` / `blocked:` → as in item 5's table.
7. **Complete**, in this order:
   1. plan-completeness check and plan commit;
   2. `archive-ready` must say `ALL_PASS` or `NO_GATES`, else
      `### Release, then stop`, with the branch kept;
   3. the integration tip must still equal `v_attempt`, else
      `### Authorize round` → item 4;
   4. `cleanup --task-complete` → `finish`, by the broker's tables. Go on **only**
      when `finish` said `RELEASED` or `NOT_HELD`; a failed release never archives;
   5. the shared section's guarded archive command, by reference: a test pins that
      the file holds it only once. `BRANCH_MOVED` here means a sibling committed
      after the cleanup → `### Authorize round` →
      `### Verify work already merged`.

`### Dispatch an unmet procedure gate` — used by items 5 and 6. A procedure gate
that comes **before** a machine gate makes the attempt `pending`
(`upstream_pending`), and no attempt ever runs it, so it is dispatched here.
1. A gate can be dispatched when it is listed by **both**
   `aitask_gate.sh procedure-gates <task_id>` (unmet) and
   `aitask_run_gates.sh unlocked <task_id>` (its own predecessors are met, budget
   left). Both only read. A non-zero exit → unknown → stop. None → return "none":
   what is missing is human input or a blocked gate.
2. Take the first one, at most once per gate and verification round:
   `begin-procedure`, then its skill, run **in the own worktree**. Before its first
   real write: `### Authorize round`.
3. By its recorded result:
   - `pass` / `skip`, files written → commit them there through
     `## Step 8 commit` → item 4, which merges and verifies them;
   - `pass` / `skip`, nothing written → item 5 again, with a **new fresh attempt**,
     so machine gates behind it run;
   - `fail` or nothing recorded → stop, naming the gate. Never dispatch it again in
     this round.

`### Fix and merge again`: `### Authorize round` → fix in the own worktree →
`## Step 8 commit` → item 4 (`begin` re-enters its own reservation).

`### Verify work already merged` — `reservation=none`. **It never calls `begin`,
`cleanup`, `finish`, `abort` or `### Release, then stop`**, and neither do the
subsections it uses. Run item 1, then shared Step 3 in the integration worktree.
- `pass` (or `set=empty` with build `pass` / `skip` / `none`, or a legacy build
  failure that is logged as unrelated) → plain `gates run` once →
  plan-completeness check → `archive-ready` → the guarded archive command.
- A procedure gate that can be dispatched → dispatch it as above, with two
  differences: its directory is the integration worktree, and it stops **before
  its first write**, because no own branch is left to commit on. When it passes
  without writing → this section again.
- `BRANCH_MOVED` → `### Authorize round` → this section again. A stop at the round
  limit is a plain `### Stop in flight`.
- **Everything else is a plain `### Stop in flight` and archives nothing:**
  `error`, `pending` with nothing to dispatch, no `ATTEMPT:` line, `NO_REVISION`, a
  pending human gate, an unsatisfied gate, and any `fail`. An unrelated gate
  `fail` takes `### Pre-existing gate failure`, whose "Retry" returns to this
  section. For a `fail` caused by this task the branch is gone, so name the
  remedy: re-create `aitask/<task_name>` and its worktree from the integration
  branch, commit the fix there, and re-pick, which enters at item 3.

`### Release, then stop`:
1. Run the broker's `status`. `FREE`, or held by another task → nothing of ours to
   release → `### Stop in flight`. Unreadable → say that the state is
   **unknown** and show the recovery ladder.
2. Held by this task:
   - the merge landed (this session saw `MERGE_OK`, or committed the conflict
     resolution) and no later `begin` parked one → `finish`;
   - anything else, a refused retry included → `abort`, which acts only on the
     directory recorded in the reservation.
3. Released (`RELEASED`, `ABORTED`, `RELEASED_NO_MERGE`) → `### Stop in flight`.
4. `ABORT_FAILED` / `ABORT_UNSAFE` → the mutex is still held. Show the verdict
   and the worktree's `git status`. `force-release` refuses a live holder, so ask: "Release it and leave the
   worktree as it is" (`finish`; the next merge there refuses with `DIRTY_TREE` or
   `STALE_MERGE_RESIDUE` until it is cleaned) / "Keep it held and recover by hand".
   Headless keeps it held.
5. End with `### Stop in flight`, its reason stating the observed reservation
   state: released, or **still held**.

Update the guide text that says shared-only things about these subsections.

### 4. `merge-broker.md`

- Preconditions / Entry: the integration-child call with `--in-worktree`, and that
  the reservation remembers the directory for `abort`, `cleanup`,
  `handoff-repair` and `force-release`.
- `DIRTY_TREE` and `PREFLIGHT_FOREIGN_WORKTREE` rows: with `--in-worktree` they
  describe the integration worktree. The root's state does not matter.
- `STALE_MERGE_RESIDUE`: for an integration worktree, inspect it, then
  `git -C <worktree> merge --abort`.
- Recovery ladder: the dry run names the directory. In an integration worktree
  `--reset-hard` also discards siblings' uncommitted edits, so confirm every
  listed entry first.

### 5. Docs, renders, coordination

- `merge-mutex.md`: one paragraph. A merge can run in another worktree under the
  same mutex, and recovery acts on the recorded directory.
- Re-render the three `remote` trees and regenerate the goldens above, only
  for these two procedures.
- `/aitask-note` to t2542_2 (and t2542_1, which edits the same script): what
  landed, the `merge_dir` field, and `--merged-into`.
- Commit by path. `tests/test_task_workflow_integration.sh` carries another
  session's uncommitted hunk: commit only this task's hunks, through a temporary
  index, and check the result in an isolated worktree.

## Verification

`tests/test_merge_lock_broker.sh`, new cases:
- merge with `--in-worktree`: root HEAD, index and dirty file byte-identical; the
  integration branch has the merge;
- mutex shared both ways between a root-side and an in-worktree `begin`;
- a dirty integration worktree → `DIRTY_TREE`; a conflict → `abort` run **from the
  root** cleans the worktree and leaves the root's dirty file;
- `force-release --reset-hard` after a dead holder resets the integration
  worktree only. **Control:** with the recorded field blanked, the root's edit is
  lost, so the case can fail;
- merge directory deleted → released, root untouched; replaced by a foreign repo →
  `RECOVERY_FAILED`;
- **same repository, other branch:** the integration worktree is switched to
  another branch with uncommitted edits (a) between acquisition and recovery, and
  (b) between the dry run and `--yes`, through the existing `INGUARD` hook. Both →
  `RECOVERY_FAILED`, the edits byte-identical, the reservation kept. `abort` in
  state (a) → `ABORT_FAILED`. **Control:** with only the common-directory check,
  the edits are lost;
- **a tag named like the task branch**, pointing at other content: the child's
  commit is in the result and the tag's content is not. **Control:** the short
  name merges the tag;
- refusals before the mutex (absolute, `..`, wrong branch, unregistered path)
  leave no lock; a worktree HEAD on another branch is never switched;
- **replaced during the wait:** another task holds the mutex, `begin` waits, and the
  integration worktree is swapped for another repository that has the same output
  and source branch names. The test first sees a `WAITING:` line, then swaps, then
  releases. → `PREFLIGHT_CHECKOUT_FAILED`, mutex free, both trees and all refs
  unchanged. **Control:** without the second check, the other repository gets the
  merge;
- same-owner re-entry merges a second commit; re-entry with another directory is
  refused with exit 2, and `status` still shows the reservation;
- `cleanup` after an in-worktree merge → `CLEANED` with the root on `main`; an
  extra unmerged commit → `CLEANED_PARTIAL`, branch kept;
- `cleanup --branch` with a non-default ref, and its `TARGET_MISMATCH`;
- the missing `begin` `PREFLIGHT_FOREIGN_WORKTREE` case.

`tests/test_task_worktree_helper.sh`: `--merged-into` merged, unmerged, target not
checked out, lagging upstream, invalid name, and refused for `resolve`.

`tests/test_task_workflow_integration.sh`:
- end to end with the preview variable: two own children, the documented merge
  command, cleanup and archival, root untouched throughout;
- **stop after a refused retry:** hold a reservation, make `begin` refuse (another
  directory, then a worktree that is no longer usable), and run the documented
  release commands. `status` is `FREE` after a release, and the "keep held"
  branch reports held;
- **`BRANCH_MOVED` after cleanup**, then a fresh attempt that ends in `error`, one in
  `pending`, and one in an unrelated `fail`: each leaves the task `Implementing`
  and unarchived, and no broker verb is called. A `pass` archives;
- **a procedure gate before a machine gate:** the first attempt is `pending` and runs
  nothing; the documented probe names the procedure; after its `pass` the next
  fresh attempt runs the machine gate. With a **human** gate in that place the
  probe names nothing, and the route stops;
- **a procedure gate alone:** the fresh attempt says `pass`, `archive-ready` says
  `BLOCKED`, and the plain run reports *needs agent*. A procedure that writes in the
  own worktree is merged and re-verified before archival;
- **interrupted cleanup:** `begin` → `cleanup` = `CLEANED`, no `finish`. The same session
  re-enters: `status` names this task, `finish` releases, and only then is the child
  verified and archived, with `status` = `FREE` at the end. With a leaked `.gc`
  guard, `finish` says `RETAINED`: nothing is verified or archived, and the stop
  reports the mutex as held. The same start from another session →
  `NOT_OWNER_SESSION`, no archival, lock untouched. With another task as holder →
  the child archives and that lock is byte-identical. **Control:** without item 0
  the child archives while its own reservation is still held;
- **branch present, reservation left over:** declining the merge approval on the
  re-pick releases it;
- **round-limit stop after cleanup:** `BRANCH_MOVED`, then the limit. The task stays in
  flight, and a logging stand-in for the broker records no call;
- order and outcome pins for `## Step 9 (own)` with mutation controls: every
  outcome row has a route; stops with `reservation=possible` go through
  `### Release, then stop`; `### Verify work already merged` calls no broker verb,
  and its nested stops are the plain ones;
- without the variable, a declared parent's child answers `NONE`.

Then `bash tests/test_merge_lock_concurrency.sh`,
`bash tests/test_merge_broker_rendered_verdicts.sh`,
`bash tests/test_skill_render_task_workflow.sh`,
`bash tests/test_integration_resolver.sh`,
`bash tests/test_guard_contract_doc_drift.sh`,
`./.aitask-scripts/aitask_skill_verify.sh`,
`shellcheck` on the three scripts, and `python3 check_links.py --build` in
`website/`.

## Risk

### Code-health risk: medium
- The broker and its lock record are shared by every worktree-mode merge; a regression blocks all Step 9 merges · severity: medium · → mitigation: none (existing broker suites run unchanged; new behaviour only with the new flags)
- Another session (t2542_1) is about to edit the same broker script · severity: low · → mitigation: none (note sent in step 5)

### Goal-achievement risk: low
- The merge and branch-delete behaviour from a linked worktree is reasoned from code, not yet run · severity: low (residual — measured first, with a stop rule) · → mitigation: inline pre-phase broker_in_worktree_spike
- Shared-mode siblings do not take the mutex, so they can commit while an own child verifies; the tip comparison catches commits but not uncommitted edits · severity: low · → mitigation: none (accepted, as in shared mode)

### Planned mitigations
- timing: pre-phase | name: broker_in_worktree_spike | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: merge and branch-delete behaviour from a linked worktree is unproven | desc: scratch-repo proof that a begin run from a linked worktree leaves the root untouched and shares the mutex, and that git branch -d from there deletes only a merged, unused branch

## Step 9 (Post-Implementation)

Review, commit by path with `feature: <description> (t2510_4)`, verify, archive
with `./.aitask-scripts/aitask_archive.sh 2510_4`, push. Write Final
Implementation Notes including "Upstream defects identified"
(`aitask_merge_task.sh` `cmd_begin`: the ordinary route merges a short branch name,
so a same-named tag wins) and "Notes for sibling tasks" (t2510_5:
`cleanup --branch`; t2510_8: own-mode end-to-end route).

## Post-Review Changes

### Change Request 1 (2026-12-24 12:10)
- **Requested by user:** four blocking findings from a review of the change. Each was confirmed; the three script findings were reproduced by a failing test before the fix.
- **Changes made:**
  1. *Cleanup scope:* cleanup after an `--in-worktree` merge always names the recorded source branch (`remove --branch`), so only the worktree git has registered for it is removed, never an unrelated one at `aiwork/<task_name>`. With no recorded source it answers `TARGET_MISMATCH:none` and removes nothing.
  2. *Merge source on retry:* a repeated `begin --in-worktree` with another source branch is refused (exit 2), nothing is merged, and the reservation stays held. A second commit on the same branch still merges.
  3. *Restored worktree data:* new `### Restore the own worktree` in `integration-child.md` adds the worktree back, links the task data and confirms the result. Step 9 (own) item 3 runs it for a reused worktree too, and the remedy for a deleted branch uses it.
  4. *Relative TMPDIR:* the broker makes a relative `TMPDIR` absolute at startup, as it already did for `AITASKS_LOCK_DIR`, so every verb keeps one lock path after entering the worktree.
- **Files affected:** `.aitask-scripts/aitask_merge_task.sh`, `.claude/skills/task-workflow/integration-child.md` with its renders and goldens, `tests/test_merge_lock_broker.sh` (W12-W14), `tests/test_task_workflow_integration.sh`.

### Change Request 2 (2026-12-24 16:10)
- **Requested by user:** four further blocking findings. All were confirmed; the two script findings were reproduced by failing tests before the fix.
- **Changes made:**
  1. *Recovery integrity:* a reservation records `merge_mode` (`root` / `linked`) beside `merge_dir`, read only through `merge_lock_tree`. A damaged, missing or contradicting pair is refused by `abort`, `handoff-repair`, `cleanup`, a repeated `begin` and `force-release` (dry run and armed). A record with neither field (written by an older version) is trusted as the main checkout only when that checkout is on the recorded output branch.
  2. *Cross-worktree mutex:* `ait_lock_dir` resolves a relative `AITASKS_LOCK_DIR` or `TMPDIR` against the main checkout's root, so every worktree shares one mutex. This replaces the caller-relative pin of Change Request 1, item 4, and also covers the other `ait_lock_dir` locks.
  3. *Codex merge approvals:* new `### Merge a later commit`: before every repeated `begin`, `merge-guard` says whether the approval covers the new commit; if not, the merge approval is asked again. A refusal goes to `### Release, then stop`. The Codex mapping and `codex_questions.md` no longer say that a refusal means no reservation is held.
  4. *Failed finish:* new `### A failed release`: after `RETAINED:…` neither `finish` nor `abort` is run again; nothing is archived.
- **Files affected:** also `.aitask-scripts/lib/stale_lock.sh`, `.aitask-scripts/lib/merge_lock.sh`, `tests/test_gate_codex_approvals.sh`, `.agents/skills/codex_tool_mapping.md`, `aidocs/codeagents/codex_questions.md`, `merge-broker.md` with its renders and golden, `merge-mutex.md`.
- **Concern resolutions:** `merge-mutex.md` gained the relative-base rule and the damaged-record refusal, both checked against the code.

### Change Request 3 (2026-12-24 17:30)
- **Requested by user:** two further blocking findings, both reproduced by failing tests before the fix. Common cause: `root` and old-style records meant "wherever the caller stands".
- **Changes made:**
  1. *Root recovery identity:* every reservation now records the absolute path of its checkout, with `merge_mode` `root` for the main checkout and `linked` for a linked worktree. `abort`, `handoff-repair` and `force-release` enter that checkout and prove it from inside (`_enter_main_checkout` / `_enter_merge_dir`), from whichever checkout they are run. `cleanup` and a repeated `begin` run the same proof. This replaces the empty `merge_dir` for root merges of Change Request 2, item 1.
  2. *Legacy fallback identity:* a record with neither field is accepted only when the caller is the main checkout and is on the recorded output branch. A repeated `begin` on it must name the same output branch and the same source.
- **Files affected:** `.aitask-scripts/aitask_merge_task.sh`, `.aitask-scripts/lib/merge_lock.sh`, `tests/test_merge_lock_broker.sh` (W6, W6b, W12), `tests/test_workflow_end_banner_contract.sh` (relay entry for `### Release, then stop`), `merge-broker.md` with its renders and golden, `merge-mutex.md`.

### Change Request 4 (2026-12-24 18:20)
- **Requested by user:** one blocking finding, reproduced by a failing test before the fix: a repeated `begin` without `--in-worktree`, run inside the integration checkout, merged a same-named tag instead of the child's branch.
- **Changes made:** a repeated `begin` on a `linked` reservation takes the recorded worktree as its merge directory, whatever flags it was given. Every merge in a linked worktree, a first one without the flag included, merges `refs/heads/<branch>`. The route in the main checkout is unchanged.
- **Files affected:** `.aitask-scripts/aitask_merge_task.sh`, `tests/test_merge_lock_broker.sh` (W9).

## Final Implementation Notes
- **Actual work done:** A child with its own branch merges into its parent's integration branch inside the integration worktree, under the repository's one merge mutex, is verified there, cleaned up and archived. The main checkout is not touched. The broker gained `begin --in-worktree` and `cleanup --branch`, the worktree helper `remove --merged-into`, and `integration-child.md` a working `## Step 9 (own)`. Everything stays behind `AIT_INTEGRATION_PREVIEW=1`.
- **Deviations from plan:**
  - Reservations record `merge_mode` and `merge_dir` for every merge, not `merge_dir` for worktree merges only. An empty or missing field never means "the caller's directory" (Change Requests 2 and 3).
  - A relative lock base is resolved against the main checkout in `ait_lock_dir`, so it applies to every lock that uses it.
  - An unfinished conflict merge left by an earlier run is never aborted automatically; the user is asked.
  - New sections beyond the plan: `### Restore the own worktree`, `### Merge a later commit`, `### A failed release`.
  - Any merge in a linked worktree uses the full branch ref, also without the flag (Change Request 4).
- **Files added during implementation:** `.aitask-scripts/lib/stale_lock.sh`, `tests/test_gate_codex_approvals.sh`, `.agents/skills/codex_tool_mapping.md`, `aidocs/codeagents/codex_questions.md`, `tests/test_workflow_end_banner_contract.sh`
- **Issues encountered:** The review rounds found eleven defects in the first version; each script defect has a regression case that failed before its fix. `tests/test_install_engine_binary.sh` (6 failures, engine built from source) fails the same way on a clean checkout of HEAD on this machine, while `goengines/build.sh` run directly succeeds; the cause was not diagnosed. Three live suites were not run: `test_live_endpoint_tmux_live.sh`, `test_session_hook_live.sh`, `test_frozen_reopen_live.sh`.
- **Key decisions:** Recovery enters the recorded checkout first and proves it from inside, so a path swapped in between is caught. A record with neither field (older version) is accepted only from the main checkout on the recorded output branch, evidence the lock directory cannot lose. The merge-approval check for later commits uses `merge-guard`, which answers `unguarded` outside attended Codex, so the text has no per-agent branch.
- **Documentation review:** `website/content/docs/development/merge-mutex.md`: level ok, prose ok, reader not run (advanced page), claims ok. `aidocs/codeagents/codex_questions.md`: prose ok, claims ok, one level finding (no `depth` field) left as it is, because `aidocs/` pages do not use it.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_merge_task.sh:455 — in the main checkout, begin merges the short branch name, so a same-named tag wins over the task branch`
  - `.aitask-scripts/aitask_merge_task.sh:385 — in the main checkout, a repeated begin by the same owner accepts a different source branch, while the reservation keeps recording the first one`
  - `.aitask-scripts/aitask_task_worktree.sh:505 — remove without --branch also removes whatever sits at aiwork/<task_name>, including a clean worktree registered for another branch, with its ignored files`
  - `tests/test_task_workflow_reentry_drift.sh:282 — this test and tests/test_prior_session_context_procedure.sh:293 search for the old wording of the POSTIMPL route, which t2510_3 changed, so 2 and 3 assertions fail on HEAD`
- **Notes for sibling tasks:** t2510_5's final merge can delete the integration branch with `cleanup <N> <name> --task-complete --branch <ref>`: the reference must equal the recorded source. Without `--merged-into`, a branch is checked against the main checkout's HEAD. t2510_8 can reuse the end-to-end helpers in `tests/test_task_workflow_integration.sh` (`own_family`, `own_child`, `begin_doc`, `verify_merged`), which run the procedure's own command blocks. New text that says a run stops must satisfy `tests/test_workflow_end_banner_contract.sh`. In a test, a relative lock base resolves against the repository the scripts live in, so the framework must be installed in the fixture.
