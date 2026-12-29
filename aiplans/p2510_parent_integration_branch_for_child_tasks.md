---
Task: t2510_parent_integration_branch_for_child_tasks.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510 — Parent integration branch for child tasks

## Context

Some work must reach `main` all at once (first case: t600, the Hugo/Docsy
upgrade, which `depends: [2510]`). Today a parent that splits into children
never forks, each child picks its own base/output branch, every Step 9 merge
checks out the output branch in the shared root, and archiving the last child
archives the parent as a metadata-only step. This task lets a parent own one
integration branch: children land on it, and one gated merge lands it on the
parent's target.

t2510 is too large for one task (user confirmed the split). **This plan is the
decomposition: it creates 11 child tasks with plans and stops at the child
checkpoint.** No code is written under t2510 itself. The children land on
`main` one at a time as today — the feature cannot build itself, which is why
it stays switched off until its last functional child (see "Rollout").

## Decisions (confirmed with the user, 2026-12-13)

| # | Decision |
|---|---|
| D1 declaration | Parent **frontmatter** only: `integration_branch:`, `integration_base:`, `integration_target:`. Never copied into children. |
| D1 lookup | One resolver, called in Step 5 (before the profile's `create_worktree` / `base_branch` / `output_branch`) and in Re-entry Routing. Parent's declaration beats profile and interactive answers, and the workflow says so. |
| D1 base/target | **The parent fixes base and merge target in both modes.** The only per-child choice is whether to create a separate worktree. |
| D1 child code | **Default: shared mode** — the child works in the parent's integration worktree, on the integration branch; no per-child branch, no per-child merge. **Optional: own-worktree mode** via the existing `create_worktree` choice (profile key or question): the child's branch is cut from the integration branch and merged back into it inside the integration worktree. |
| Shared-worktree concurrency | **Advisory warning only, never a guard.** It names the active children of the same parent, flags likely overlap between their planned edits and this child's, and — when they would share the parent worktree — says that they also share Git's staging area. The user chooses: **continue**, **wait** (stop, keeping the plan), or **use a separate child worktree**. The integration branch stays the only base and merge target. |
| Cut timing | At the **first child's Step 7** (after plan approval + drift check), through an idempotent `ensure`, **from the parent's recorded base**. Re-picks and resumes never cut again. |
| Header vs parent disagree | Stop and ask; never choose silently. |
| Cross-repo | Refused at declaration/split time with a clear message. |
| Legacy mode | **Refused.** In a project that keeps task data on the code branch, task-file commits (the intent and landing records, every child's status commit) land on the merge target itself and move it past the verified commit. Declaring an integration branch there is refused with that explanation, and the resolver answers `NONE`, so a hand-edited declaration is inert. Legacy mode stays supported for everything else. |
| D2 follow-ups | Three routes through one shared routing helper: new child of the integration parent / standalone on `main` / standalone that `depends` on the parent. The route follows what the follow-up *is* (user decision, 2026-12-28; replaces the per-kind defaults first written here): a missing or broken part of the feature → child; an ordinary follow-up → standalone that `depends` on the parent and is held until the parent has landed; a problem in code that is on `main` already → standalone. Work that delays the final merge has a cost, because the branch keeps diverging. The kind gives only the starting point: `verification_failure`, `manual_verification` and anything that blocks the spawning child → child; `upstream_defect` → standalone; every other kind, "after" mitigations included → after the merge. The user has the last word at each site that can ask. A follow-up child takes the next free number and depends on the spawning child while that one is active. Details: `aiplans/archived/p2510/p2510_6_followup_routing.md`. |
| D3 parent archival | Archiving the last child leaves the integration parent in flight. |
| Final merge | Triggered by **picking the parent** — a deliberate choice of *when*. The last child's completion runs a check and its closing banner gives explicit instructions (`/aitask-pick <parent>` runs the final merge). |

## Review concerns addressed (2026-12-13)

1. **Incremental rollout (blocking).** Verified: the children land on `main`
   separately, so with the earlier ordering a declared parent could be used
   after child 3 but before the integration-worktree merge (child 4), the
   archive change (child 5) and follow-up routing (child 6) existed. Fixed by
   the **Rollout** section: one activation gate, no way to declare, and a
   dedicated activation child after every consumer has landed.
2. **First fork and drift (blocking).** Verified: `planning.md`'s Checkpoint
   would run `aitask_remote_drift_check.sh` against an integration branch that
   does not exist before the first child's Step 7 (`LOCAL_BRANCH_MISSING`), and
   `ensure` cut from the merge target instead of the parent's base. Fixed by
   the new `integration_base` field and the **cut-state rule** below.
3. **Resume worktree choice (blocking).** Verified: Step 7 runs after
   externalization and approval, so a switch there rewrote an approved header,
   and a resumed shared-mode child may hold uncommitted work a fresh fork would
   not carry. Fixed by the **worktree-switch rule** below.
4. **Late worktree switch (blocking).** Verified: transferring edits before the
   header rewrite and renewed approval could leave work somewhere other than
   the recorded worktree on a declined approval or an interruption. The switch
   is now offered only before edits start; the transfer is dropped.
5. **Custom branch cleanup (blocking).** Verified: `cmd_cleanup`
   (`aitask_merge_task.sh:544-554`) answers `TARGET_MISMATCH` unless the
   recorded source is `aitask/<task_name>` and removes the worktree by task
   name, so a custom `integration_branch` could not be cleaned up. Fixed in
   **Final merge** and children 2, 4 and 5.
6. **Final merge validation (blocking).** Verified: nothing tied the synced and
   verified result to what `begin` merged; the target could advance, or a child
   join, while the approval prompt was open. Fixed by the bound tuple and the
   recheck under both locks (**Final merge** steps 2–3).
7. **Archive and resume (blocking).** Verified: teardown ran before any durable
   record of the landing, and only the automatic archival after the last child
   was changed — `aitask_archive.sh <parent>` and a direct `--status Done` were
   unguarded. Fixed by `integration_landed`, resume from it, and the archive
   entry guard (**Final merge** step 4 onward).
8. **Manual verification checkout (blocking).** Verified: Step 3 Check 3 skips
   Step 7 and runs on the current branch, so a `manual_verification` child —
   the default D2 route — would check `main`, where the behaviour does not
   exist yet. Fixed by the **Manual-verification children** rule.
9. **Final fast-forward (blocking).** Verified: `begin` runs an ordinary
   `git merge` (`aitask_merge_task.sh:296/299`), so with `merge.ff=false` the
   target would receive a new merge commit, `MERGE_OK` would not equal the
   verified commit, and the landing evidence would never be written. Fixed by
   `--ff-only` on the verified commit, on the final path only (step 3).
10. **Resume cleanup ownership (blocking).** Verified: `cmd_cleanup` requires a
    held reservation that `merge_lock_authorize` ties to the owning session
    (:533-538), so a fresh session resuming from `integration_landed` could not
    tear down. Fixed by the `recover-cleanup` verb.
11. **Child creation lock scope (blocking).** Verified: the lock base hashes
    the script's own checkout (`lib/stale_lock.sh:87`), so two linked worktrees
    resolve different `child_<parent>` locks. Fixed by the single lock
    namespace, by naming every child-creating route, and by holding the child
    lock through the `integration_landed` write (steps 3–4).
12. **Landing field validation (blocking).** Verified: the Shape section put
    the branch-name rule on `integration_landed`, which its own format fails,
    and child 1 covered three fields. Fixed: separate record validator; the
    round-trip test covers every field.
13. **Merge-to-record interruption (blocking).** Verified: the fast-forward and
    the `integration_landed` commit are separate Git operations, and recovery
    required the record. Fixed by the write-ahead `integration_intent` and the
    **Reconcile** rule, both in child 5.
14. **Legacy-mode intent commit (blocking).** Verified: in legacy mode
    `./ait git` is plain `git`, so the intent commit advances the approved
    target and the fast-forward can never succeed. Settled with the user:
    integration branches are **refused in legacy mode** (Decisions table;
    children 1, 2 and 9).

## Design

### Facts the design rests on (verified in the tree)

- `aitask_update.sh` serializes frontmatter from a fixed positional list
  (`write_task_file`, :706) and **drops unmodeled keys**; `aitask_create.sh` has
  three serializers. A new field must follow the whole checklist in
  `aidocs/framework/aitasks_extension_points.md` (worked examples:
  `plan_approved_at`, `premise_baseline`).
- `aitask_merge_task.sh` has no directory variable: every git call in `begin`
  runs in the caller's cwd, `DIRTY_TREE` is checked against that cwd, and
  `PREFLIGHT_FOREIGN_WORKTREE` allows an output branch checked out in the cwd.
  The mutex base is derived from the **script's own checkout**
  (`lib/stale_lock.sh:87`), so the root's script run with a linked worktree as
  cwd shares the one repo mutex. Unproven at runtime → spike (Risk).
- `aitask_remote_drift_check.sh` answers `LOCAL_BRANCH_MISSING` for a branch
  with no local ref (:174, :357).
- `aitask_task_worktree.sh` hard-codes `BRANCH="aitask/$TASK_NAME"` (:104).
- `aitask_archive.sh archive_child` archives the parent when
  `children_to_implement` becomes empty (:782-862, `PARENT_ARCHIVED:` :844).
- `task-workflow/SKILL.md` is itself the Jinja source (no `.j2`); the other
  agent trees' `task-workflow-*` dirs are **generated** from it, so the
  Codex/OpenCode "port" is mostly a re-render + parity check.

### Shape

- **Fields** (parent tasks only). The three branch fields are validated with
  the existing branch-name rule (`^[A-Za-z0-9._/-]+$` +
  `git check-ref-format --branch`); `integration_intent` and `integration_landed` are **not** branches and
  share their own record validator:
  - `integration_branch` — default `aitask/<parent_task_name>`;
  - `integration_base` — the branch it is cut from: the **parent's resolved
    base** (the parent's Step 5 resolution — profile `base_branch`, else the
    user's answer), recorded at declaration time;
  - `integration_target` — the branch it finally merges into: the parent's
    resolved output branch;
  - `integration_landed` — `<full sha> @ <timestamp>`, the approved commit the
    target received. Workflow-written only (no setter flag); it is the durable
    evidence archival and resume read. Validated as a record — a full commit
    id, ` @ `, `YYYY-MM-DD HH:MM` — the same shape and canonicalizer pattern as
    `premise_baseline` (`premise_baseline_canonical`, `lib/task_utils.sh:4245`);
    a malformed value is refused on write and reads as "not landed".
  - `integration_intent` — same record shape and validator: the verified
    commit the final merge is **about to** deliver, written before the
    fast-forward. Workflow-written only. It exists so that a delivery whose
    `integration_landed` write never happened can still be recognised (see
    **Reconcile** under Final merge).
- **One lock namespace for the whole repository.** `lib/stale_lock.sh:87`
  derives the lock base from the script's own checkout, so a session working
  inside a linked worktree (a shared-mode child runs `./.aitask-scripts/…`
  from the integration worktree) resolves a different `child_<parent>` lock —
  and a different merge mutex — than the root. `_AIT_STALE_LOCK_ROOT` is
  changed to resolve to the **primary checkout** when the script lives in a
  linked worktree (via `git rev-parse --git-common-dir`); in the primary
  checkout the value is byte-identical to today's, and `AITASKS_LOCK_DIR`
  still wins. Every lock taken from any worktree of the repo then shares one
  namespace, without relying on callers to invoke the root's copy.
- **Integration worktree**: `aiwork/<parent_task_name>`, owning the integration
  branch, data-linked with `aitask_init_data.sh --link-worktree`.
- **New helper `.aitask-scripts/aitask_integration.sh`** — the one definition
  of the mode; skills and scripts never re-derive it:
  - `resolve <task_id>` → `NONE` (also for every task in a legacy-mode project, detected the way `aitask_init_data.sh` reports `LEGACY_MODE`), or `INTEGRATION:<branch>|<base>|<target>|parent=<id>|worktree=<path>|cut=<yes|no>` (child id or parent id).
  - `ensure <parent_id>` → `CREATED <path>` / `EXISTS <path>`; cuts the branch from `integration_base` and adds the worktree; refuses on any non-usable classifier state instead of repairing.
  - `active-children <parent_id> --exclude <child_id>` → `NONE`, or evidence lines `ACTIVE:<child>|<shared|own>|<plan path>` plus `DIRTY:<n>` for the integration worktree. Evidence only: the agent judges overlap from the sibling plans (reusing the overlap classification of `parallel-admission-checker.md`, scoped to these siblings) and the user decides.
  - `final-status <parent_id>` → children pending, ahead/behind target, synced or not (evidence lines).
  - `followup-route <task_id> <kind>` → `NONE` or `DEFAULT:<child|standalone|after_merge>|parent=<id>`.
- **Child plan header**: `Base branch:` = `Output branch:` = integration branch,
  plus `Integration parent: t<N>`. Shared mode: `Worktree: aiwork/<parent_task_name>`,
  `Branch: <integration branch>`. Own-worktree mode: `Worktree: aiwork/<child>`,
  `Branch: aitask/<child>`. Mode on resume is read from the header, as today.
- **Cut-state rule (first fork and drift).** The header always records the
  integration branch, but *which refs are checked* depends on `cut=`:
  - `cut=no` (no child has reached Step 7 yet): the Remote Drift Check runs
    against the parent's `integration_base`, and against `integration_target`
    with `--unsynced` when it differs — the same two-pass shape as today. The
    integration branch is never passed to the helper, so no
    `LOCAL_BRANCH_MISSING`. `ensure` then cuts from the post-pull base.
  - `cut=yes`: checks run against the integration branch itself; the parent's
    base and target are not re-checked per child (the final merge syncs them).
  - Both the Checkpoint and Re-entry Routing's `IMPLEMENT` route take the refs
    from the resolver, so a first pick and a resume agree. Step 7's
    `BASE_MISMATCH` agreement check compares against the resolver, not the
    profile.
- **Worktree-switch rule (shared ↔ separate).** The header's `Worktree:` is part
  of what the user approves, so it changes only before an approval:
  - *Fresh pick:* the sibling-concurrency warning runs right after the plan is
    saved, **before** the Checkpoint's approval prompt. "Use a separate child
    worktree" re-externalizes the header first, so the approval covers the
    final header. Step 7 changes nothing.
  - *Resume (`IMPLEMENT` route, or re-pick of a deferred approved plan):* the
    warning runs again (the siblings may have changed), always offering
    "continue" and "wait". **The switch is offered only before edits start.**
    Edits have started when the parent worktree holds any uncommitted path
    (staged, unstaged or untracked) or the integration branch holds a
    `(t<child>)` commit. Uncommitted paths cannot be attributed to one child,
    so any of them counts — the fail-safe direction.
    - *no edits started* → the switch is offered; choosing it rewrites the
      header and returns to the Checkpoint for a renewed approval before
      anything is cut. A declined approval leaves nothing to undo: no code
      exists yet and no worktree was created.
    - *edits started* → no switch option; the warning says why. The recorded
      worktree stays where the work is.
  - **Moving unfinished edits between worktrees is out of scope for t2510** —
    no patch transfer, no carry-over.
- **Child Step 9**: shared mode has nothing to merge (the Step 8 path-scoped
  commit is already on the integration branch); verification runs in the
  integration worktree. Own-worktree mode merges via the broker with the
  integration worktree as the merge directory — root HEAD and root dirtiness
  are irrelevant.
- **Manual-verification children.** Step 3 Check 3 skips Step 7 and runs the
  checklist on the current branch, so the Step 7 changes do not reach it. For a
  `manual_verification` child of an integration parent, `manual-verification.md`
  and `auto-verification.md` call the resolver and use the parent's
  **existing** integration worktree as the working directory: automated checks
  run there, and every human check displays that directory as where to look.
  `cut=no` (nothing on the branch yet) stops with a message instead of
  verifying `main`. Nothing is cut and nothing is merged on this path.
- **Final merge** (new procedure `integration-final-merge.md`, reached from a
  new Step 3 check when an integration parent with no pending children is
  picked). Every failure leaves the parent in flight and re-pickable.
  1. *Sync and verify.* All children Done → under the mutex, merge
     `integration_target` into the integration branch inside the integration
     worktree → run the parent's gates / `verify_build` there.
  2. *Bind.* The verified result is a tuple **V = (integration commit, target
     tip, child membership)** — membership being the set of archived child ids
     plus an empty `children_to_implement`. The NON-SKIPPABLE merge approval
     names V's two commits and the child list, so the approval is for exactly
     that input. The target tip is contained in the integration commit, so the
     target can be moved to the verified commit itself — but only a
     fast-forward does that, and ancestry alone does not force one: the broker
     runs an ordinary `git merge`, and `merge.ff=false` would create a separate
     merge commit. Step 3 therefore **requires** a fast-forward.
  3. *Recheck under the locks, then merge.* A new verb
     `aitask_integration.sh final-land` — **one process covering steps 3 and
     4** — takes the parent's **child-creation lock** and then calls the
     broker's `begin` in the root with the flags below. The child lock is the
     one `aitask_create.sh` takes in `acquire_child_lock`; every route that can
     add a child to an integration parent must take it and make its
     landed-parent check **inside** the locked section: batch
     `--commit --parent`, `finalize_draft` (which numbers the child and updates
     the parent), and `aitask_create_manual_verification.sh --parent` (through
     `aitask_create.sh`). With the single lock namespace above, a creator
     running from a linked worktree contends on the same lock. Under the child
     lock and **before** `begin`, `final-land` writes and commits
     `integration_intent: <V's integration commit> @ <timestamp>` — the
     write-ahead record of the delivery it is about to attempt. `begin` runs with
     `--expect-source <sha> --expect-target <sha>`: under the merge mutex the
     broker re-reads both tips and the helper re-reads membership. With those
     flags — and only with them — the broker merges the verified **commit**
     (not the branch name) with `git merge --ff-only`, so the configured
     `merge.ff` cannot change the result, and a merge that cannot fast-forward
     merges nothing. Any difference or a refused fast-forward → nothing is
     merged, both locks are released, verdict
     `INPUT_CHANGED:<source|target|children|not_fast_forward>`, and the
     procedure restarts at step 1 (verification **and** approval). Callers that
     pass neither flag get today's `begin` unchanged. The existing `DIRTY_TREE`
     rule applies: never stash or commit others' files.
  4. *Record the landing before any teardown — still under the child lock.*
     On `MERGE_OK:<sha>` with `<sha>` equal to V's integration commit,
     `final-land` writes and commits
     `integration_landed: <full sha> @ <timestamp>` on the parent and **only
     then** releases the child lock, so no child can join between the
     fast-forward and the refusal that the record switches on. From here on new
     children are refused for this parent ("already landed — create a
     standalone task"). On every other verdict `final-land` clears the intent
     and releases the child lock; the merge reservation stays held for step 5,
     as after any `MERGE_OK`.
  - **Reconcile — the state between the fast-forward and the record.** The
    target moving and the task-data commit are two separate Git operations, so
    a process death or a failed write can leave the target delivered with an
    `integration_intent` and no `integration_landed`; the dead holder's child
    lock is then reclaimed by the normal stale handling. One function,
    `aitask_integration.sh reconcile <parent_id>`, run **under the child lock**,
    resolves it from evidence and is the first thing both consumers do:
    - no intent → nothing to do;
    - intent present and the target **contains** the intent commit → the
      delivery happened: write and commit `integration_landed` from the intent
      (promotion). No merge is repeated;
    - intent present and the target does **not** contain it → the merge never
      happened: clear the intent.

    *Re-pick of the parent* reconciles first: a promotion continues at the
    cleanup-only recovery below; a cleared intent restarts at step 1.
    *Child creation* for an integration parent reconciles first inside its
    locked section: a promotion means the parent has landed and the child is
    refused; a cleared intent admits it. A leftover intent is therefore never
    read as either "landed" or "free" without checking the target.
  5. *Cleanup, then archive.* Remove the integration worktree and branch,
     release, archive the parent.
  - **Resume from the evidence — a cleanup-only recovery path.** Re-picking a
    parent that carries `integration_landed` skips steps 1–4. The resuming
    session does not hold the merge reservation (it died with, or was released
    by, the session that merged), and `cleanup` refuses without one
    (`NOT_HELD` / `NOT_OWNER_SESSION`). So recovery uses a new broker verb,
    `recover-cleanup <parent_id> --branch <ref> --landed <sha> --target <branch>`:
    1. acquire a **fresh** reservation for this session through the normal
       acquire path — a live holder is respected (`BUSY`, wait or stop), a
       proven-dead one is reclaimed by the existing stale handling, an
       `unknown` one goes through the existing recovery ladder;
    2. validate under the lock: the target contains `<sha>`, and the
       integration branch, if it still exists, has no commit outside `<sha>`
       (otherwise `CLEANUP_UNLANDED_COMMITS`, nothing removed);
    3. run the same `--branch` teardown as `cleanup` — a no-op for whatever is
       already gone — and release.

    Then archive. An interruption anywhere after step 4 is recoverable from any
    session.
  - **Archive entry guard.** `aitask_archive.sh <parent>` — and
    `aitask_update.sh`'s `validate_parent_completion` for a direct
    `--status Done` — refuse a declared integration parent unless it carries
    `integration_landed` and the target contains that commit:
    `INTEGRATION_NOT_LANDED:<branch>|<target>`, exit 2, the same shape as
    `GATE_PENDING`. This guards direct parent completion, not only the
    automatic archival after the last child.
  - **Cleanup takes the resolved ref, never a name derived from the task.**
    `cleanup` and `aitask_task_worktree.sh remove` gain an explicit
    `--branch <ref>`; the final merge passes the resolver's `integration_branch`
    as both the `begin` source and the cleanup ref, `TARGET_MISMATCH` compares
    the recorded source against that ref, and the worktree is found from the
    branch's own `git worktree list` record. Without the flag both verbs behave
    exactly as today.

### Rollout — nothing activates until every consumer has landed

Each child lands on `main` on its own, so the mode must be unreachable in every
interval between them:

- **One gate, in the resolver.** Until the activation child, `resolve`
  (and with it every verb and every workflow branch, which all key off it)
  answers `NONE` unless `AIT_INTEGRATION_PREVIEW=1` is set. Archive, the
  broker option, the final-merge check, follow-up routing and visibility all
  read the mode through the resolver, so one gate covers them.
- **No way to declare.** Children 1–8 model, validate and round-trip the five
  fields, but expose **no usable setter**: the `aitask_update.sh` / `aitask_create.sh`
  flags refuse with "integration branches are not enabled yet" without the
  preview variable, and the planning split question does not exist yet. A
  hand-edited declaration is inert because of the gate.
- **Tests and the end-to-end run** set the preview variable in their own
  scratch projects.
- **Activation child (t2510_9)** lands only after the broker, final merge,
  archive handling, follow-up routing, visibility and the end-to-end acceptance
  run: it deletes the gate, opens the setters, and adds the planning split
  question. A test asserts no `AIT_INTEGRATION_PREVIEW` reference remains.

## Child tasks to create (after approval)

Created with the **Batch Task Creation Procedure** (`mode: child`, parent 2510,
default sibling dependency chain), each description carrying the full context
sections required by `planning.md` and the Rollout rule, then one plan per
child in `aiplans/p2510/`.

1. **`t2510_1_integration_frontmatter_fields`** (feature)
   - Pre-phase `[frontmatter_roundtrip_all_writers]`: write the round-trip test first — drive `aitask_update.sh` (incl. the `handle_child_task_completion` rewrite), all three `aitask_create.sh` serializers, board save and `aitask_merge.py`, asserting **all five** fields survive every applicable writer (including a parent that already carries `integration_intent` / `integration_landed` being rewritten by a child's archival or creation).
   - Model `integration_branch` / `integration_base` / `integration_target` / `integration_intent` / `integration_landed` (the last two workflow-written only, no setter) per the extension-points checklist: `aitask_update.sh` (every `write_task_file` call; branch-name validation for the three branch fields only, the separate record validator for `integration_intent` and `integration_landed`, with a test that a well-formed record is accepted and a branch-rule check would have rejected it), `aitask_create.sh` (parent-only; rejected with `--parent`, with `xdeprepo`, and in legacy mode — the setters refuse there with the explanation from the Decisions table, independent of the preview gate), `aitask_fold_mark.sh` comment, `board/aitask_merge.py` (`_BASE_AWARE_FIELDS`), board detail rows, seed instructions + regenerated mirrors, CLAUDE.md frontmatter block, the checklist's worked example. Setter flags exist but are gated (Rollout). `task-format.md` waits for the docs child.
2. **`t2510_2_integration_resolver_and_worktree`** (feature)
   - `aitask_integration.sh` with `resolve` / `ensure` / `active-children` / `final-status`, behind the preview gate; generalize `aitask_task_worktree.sh` — **both `resolve` and `remove`** — to act on an explicit branch (`--branch <ref>`), keeping the six states, the three-line `remove` output and the exit contract; whitelist the helper per the extension-points doc.
   - Single lock namespace: `_AIT_STALE_LOCK_ROOT` resolves to the primary checkout from a linked worktree. Tests: the primary-checkout value is byte-identical to today's (characterization, written first); the same lock name resolves to one directory from the root and from two linked worktrees running their **own** script copies; `AITASKS_LOCK_DIR` still wins.
   - Tests: inheritance from parent, `NONE` without the gate and for undeclared tasks, a **legacy-mode fixture** (task data on the code branch) where a hand-edited declaration resolves `NONE`, the setters refuse, and a child of that parent is picked, merged and archived exactly as today, `ensure` cuts from `integration_base` (base ≠ target fixture), idempotence, refusal on STALE/LOCKED.
3. **`t2510_3_child_inheritance_in_workflow`** (feature)
   - `SKILL.md` Step 5 (resolver first; "Parent t<N> declares integration branch X; using it as base and output"; only the worktree question remains), Re-entry Routing (resolver + header/parent disagreement stop), Step 7 (`ensure`; shared mode works in the integration worktree; own-worktree fork cut from the integration branch), Step 8 (path-scoped commit in the directory the header names).
   - Step 3 Check 3 + `manual-verification.md` + `auto-verification.md`: the manual-verification-children rule (resolver, existing integration worktree as working directory for automated and human checks, stop on `cut=no`).
   - `remote-drift-check.md` / `merge-target-sync.md`: the cut-state rule. `planning.md` Checkpoint + Re-entry: the advisory sibling-concurrency warning and the worktree-switch rule.
   - `aitask_plan_externalize.sh`: `--integration-parent <id>` writes the header shape above and overrides profile branches; `plan-externalization.md` `<branch-flags>`.
   - Tests: first pick and resume with **different** parent base and target; a paused shared-mode child with uncommitted edits is warned but offered no switch, while one with no edits is offered it and gets a renewed approval; header/parent disagreement; a manual-verification child's automated check runs in the integration worktree and its human checks name that directory. Regenerate goldens; run `aitask_skill_verify.sh`.
4. **`t2510_4_child_merge_in_integration_worktree`** (feature)
   - Pre-phase `[broker_in_worktree_spike]`: on a scratch repo, run the root's `aitask_merge_task.sh begin` with a linked worktree as cwd; confirm root HEAD and root dirty files untouched and that a concurrent root-side `begin` reports `BUSY`. If it fails, stop and re-plan this child before editing anything.
   - `aitask_merge_task.sh`: `--in-worktree <path>` for `begin` / `abort` / `cleanup` / `handoff-repair` (validated like `validate_worktree_path`; must be a usable worktree on the output branch); `cleanup --branch <ref>` (compares the recorded source against the ref and delegates `remove --branch`); verdict vocabulary and mutex unchanged. `merge-broker.md` + Step 9 for both child modes. Tests: merge leaves the root untouched, dirty root does not block, and the missing `begin` `PREFLIGHT_FOREIGN_WORKTREE` case.
5. **`t2510_5_gated_final_merge_and_parent_archival`** (feature)
   - Pre-phase `[characterize_parent_autoarchive]`: pin today's `PARENT_ARCHIVED:` behaviour in a test before touching `archive_child`.
   - `aitask_archive.sh`: for an integration parent (via the resolver), skip the automatic parent archival and print `PARENT_INTEGRATION_PENDING:<parent>|<branch>|<target>`; the archive entry guard (`INTEGRATION_NOT_LANDED`) in `archive_parent` and in `aitask_update.sh validate_parent_completion`; `SKILL.md` Step 9 parse + `workflow-end.md` banner with explicit instructions.
   - New Step 3 check + `integration-final-merge.md` implementing Final merge steps 1–5: `aitask_integration.sh final-land` (child-creation lock held from the membership recheck through the `integration_landed` commit; write-ahead `integration_intent`; `reconcile` run first by the parent re-pick and by child creation; landed-parent refusal inside the locked section of batch creation, `finalize_draft` and the manual-verification seeder), broker `begin --expect-source/--expect-target` (`--ff-only` on the verified commit, `INPUT_CHANGED`), `integration_landed` written before teardown, the `recover-cleanup` verb and resume through it, and `aitask_create.sh --parent` refusing a landed parent. New verdicts get rows in `merge-broker.md` (`test_merge_broker_rendered_verdicts.sh` enforces it).
   - Tests: gated merge (pending child, unsynced, failing check each block); target advanced while approval was open, and a child created while approval was open, each restart verification and approval with nothing merged; a child creation **from a linked worktree** during finalization (batch, draft finalize and manual-verification seeder) blocks on the lock and is then refused as landed, never joining between the fast-forward and the record; **failure injection immediately after the fast-forward and before the landing record** (a marker-gated test seam, like the broker's existing ones): a re-pick promotes the intent, cleans up and archives without a second merge, and an attempted child creation is refused as landed; an intent whose merge never happened is cleared and a child is admitted; the final merge with `merge.ff=false` set still lands exactly the verified commit, and an ordinary `begin` under the same setting is unchanged; recovery **from a different session** after the landing was recorded and before cleanup, and again after branch removal, both reach archival; `recover-cleanup` reports `BUSY` against a live holder and refuses an integration branch with unlanded commits; direct `aitask_archive.sh <parent>` and `--status Done` before landing are refused; dirty-root refusal leaves the parent in flight, parent archived only after the merge, and the whole final merge → cleanup → archival path with a **non-default** `integration_branch` (branch and worktree gone, no `TARGET_MISMATCH`).
6. **`t2510_6_followup_routing`** (feature)
   - `followup-route` verb + one shared procedure `followup-routing.md`; wire every spawn site to it: `upstream-followup.md`, `manual-verification-followup.md`, `risk-mitigation-followup.md` Parts 2/3, `aitask-qa/follow-up-task-creation.md`, `aitask-review/SKILL.md.j2`, `aitask_verification_followup.sh`, `aitask_archive.sh create_carryover_task`. A manual-verification follow-up routed to "child" is created through `aitask_create_manual_verification.sh --parent`, so it reaches child 3's integration-worktree checklist path; the planning-time aggregate manual-verification sibling of an integration parent takes the same path. Tests per route and per default; undeclared tasks unchanged.
7. **`t2510_7_integration_visibility`** (feature)
   - `aitask_ls.sh -v` segment (`Integration: <branch>, not landed`), board card badge + detail rows (`board_widgets.py`, `board_detail_screen.py`), an "on integration branch, not on <target>" marker for archived children of an unmerged parent, monitor `TaskInfo` / `TaskDetailDialog`. Follow `tui_conventions.md`.
8. **`t2510_8_e2e_acceptance_under_preview`** (test)
   - One scripted end-to-end run on a scratch project (preview variable set) covering every acceptance criterion of t2510: two children in shared mode, one in own-worktree mode, base ≠ target, a follow-up child, a manual-verification child whose verified behaviour exists **only on the integration branch** (automated check passes there and would fail on `main`), a resume under a different profile, a dirty-root final-merge refusal, then the final merge through cleanup and archival. Any failure is fixed here or sent to the owning child before activation.
9. **`t2510_9_activate_integration_mode`** (feature)
   - Remove the preview gate and its references; open the `aitask_update.sh` / `aitask_create.sh` setters; add the `planning.md` split question ("should the children share an integration branch?") that records the parent's resolved base and target post-approval, refuses the cross-repo combination, and is not asked at all in legacy mode (one line says why). Re-run child 8's test without the variable; regenerate goldens.
10. **`t2510_10_integration_branch_docs`** (documentation)
    - Website: `workflows/parallel-development.md` (or a new workflow page), `skills/aitask-pick/execution-profiles.md`, `task-format.md`, board reference; `task-workflow/profiles.md`. Run `check_links.py --build`. Verify the Codex/OpenCode renders and stubs with `aitask_skill_verify.sh`; create port tasks only for hand-authored surfaces that differ.
11. **`t2510_11_retrospective`** (chore) — depends on all
    - The retrospective evaluation `planning_conventions.md` requires. On completion, send t600 a note that the mode is available.

After creation: revert t2510 to `Ready`, release its lock, commit the child
plans, offer the aggregate manual-verification sibling, then the child
checkpoint ("Start first child" / "Stop here") — all per `planning.md`.

## Verification

- Each child carries its own tests (listed above) and runs `shellcheck` on
  touched scripts, `bash tests/test_skill_render_task_workflow.sh`,
  `./.aitask-scripts/aitask_skill_verify.sh`, and the Python suite where board
  or monitor code changes.
- Children 1–8 each add a test that, **without** the preview variable, a
  declared parent behaves exactly like an undeclared one.
- For this parent session: `./ait ls -v --children 2510 99` lists 11 children;
  every `aiplans/p2510/p2510_<n>_*.md` exists and is committed; t2510 shows
  "Has children" with status `Ready` and no lock.
- Step 9 (Post-Implementation) applies per child; t2510 itself is archived when
  its last child is.

## Risk

### Code-health risk: high
- New frontmatter fields pass through positional serializers that silently drop mis-wired keys · severity: medium (residual — addressed by inline pre-phase frontmatter_roundtrip_all_writers) · → mitigation: inline pre-phase frontmatter_roundtrip_all_writers
- Changing `archive_child` can regress parent auto-archival for every ordinary parent · severity: medium (residual — addressed by inline pre-phase characterize_parent_autoarchive) · → mitigation: inline pre-phase characterize_parent_autoarchive
- Steps 5 / 7 / 9 and Re-entry Routing all change in the shared workflow, across three profiles and three agent trees · severity: high · → mitigation: none (covered by goldens, `aitask_skill_verify.sh`, the preview gate and child 8's end-to-end run before activation)
- A temporary preview gate can be left behind or leak into a real project · severity: low · → mitigation: none (child 9 deletes it; a test asserts no reference remains)

- The final merge holds the child-creation lock and the merge mutex together; a wrong lock order or a missed release can block child creation or other merges · severity: medium · → mitigation: none (one fixed order — child lock, then mutex — inside `final-land`; child lock released on every verdict; tested in child 5)
- Changing the lock namespace for linked worktrees touches every lock in the framework, not only the two this feature needs · severity: medium · → mitigation: none (primary-checkout value pinned byte-identical by a characterization test written first; `AITASKS_LOCK_DIR` unchanged; a lock held under the old worktree-local namespace at upgrade time is simply not seen, the same as today)

### Goal-achievement risk: medium
- The "broker merges inside the integration worktree under the same mutex" premise is read from code, not yet run · severity: low (residual — addressed by inline pre-phase broker_in_worktree_spike) · → mitigation: inline pre-phase broker_in_worktree_spike
- Children can share one worktree and one staging area by the user's choice; the warning is advisory, so overlapping edits or a cross-staged commit remain possible · severity: medium · → mitigation: none (accepted by design: the warning names active children, likely overlap and the shared staging area; commits are path-scoped; exercised in child 8)

### Planned mitigations
- timing: pre-phase | name: broker_in_worktree_spike | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: unproven in-worktree merge premise | desc: scratch-repo proof that a root-script begin with a linked worktree as cwd leaves the root untouched and shares the mutex (first step of t2510_4)
- timing: pre-phase | name: characterize_parent_autoarchive | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: parent auto-archive regression | desc: pin current PARENT_ARCHIVED behaviour in a test before editing archive_child (first step of t2510_5)
- timing: pre-phase | name: frontmatter_roundtrip_all_writers | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: silently dropped frontmatter fields | desc: round-trip test over every task-file writer for all five new fields (first step of t2510_1)
