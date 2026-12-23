# Merge-Target Sync Pre-flight Procedure

Refreshes the **merge target** before a resumed task hands off to Step 9.
Invoked from **Re-entry Routing**'s `POSTIMPL` route only (see `SKILL.md`).

## Why this exists

**Step 9 never fetches.** Its pre-flight checks only that
`refs/heads/<output_branch>` exists locally and is not held by another worktree,
and `git merge` is a purely local operation. So when `origin/<output_branch>`
has advanced past the local branch, the merge **succeeds cleanly**, the local
branch quietly diverges, and the problem surfaces only when the user later
pushes and git rejects it as non-fast-forward. A resumed task is exactly where
that staleness is most likely — its local refs are as old as the interruption.

## Why not the Remote Drift Check Procedure

At `POSTIMPL` the code is already committed and `review_approved` recorded; the
plan is no longer being followed, so the **base** branch is irrelevant. More
importantly, the drift check's only actionable branch ("Stop and re-verify
plan") releases the lock and reverts the task to `Ready` — the right move before
implementation, and the wrong move for work that is already reviewed and
committed. This procedure keeps the same detection (it calls the same helper)
and swaps in recovery actions that fit the post-implementation state.

## Input context

| Variable | Description |
|----------|-------------|
| `output_branch` | The merge target, already resolved from the plan header **and validated** by the caller (Re-entry Routing's branch-resolution step). Never resolve it from `profile.output_branch` — a resumed session may run under a different profile. |
| | For an integration child `output_branch` is the parent's integration branch. Only a child with its own worktree gets here, so that branch has already been cut; a child in the shared integration worktree has nothing to merge and skips this procedure. |
| `plan_file` | Path to the externalized plan (used for the file-overlap emphasis). |
| `task_id` | Task identifier, for display. |

## Procedure

1. **Run the helper for the merge target:**

   ```bash
   if ./.aitask-scripts/aitask_remote_drift_check.sh --unsynced "$output_branch" "<plan_file>"; then
     drift_rc=0
   else
     drift_rc=$?
   fi
   echo "DRIFT_RC:$drift_rc"
   ```

   Classify the run per **`## Classifying a helper run`** in
   `remote-drift-check.md` (the same helper, the same rules): only a complete
   outcome reaches the silent bullets in step 2.

   `--unsynced` is **mandatory** here. The output branch is never checked out
   during implementation, so `task_sync()`'s "already pulled" premise does not
   hold for it; without the flag this pass returns `LEGACY_MODE_SKIP` and the
   whole procedure is inert on every legacy-mode project.

2. **Parse the result** (line-oriented `KEY:value` protocol):

   - `EXTRACT_FAILED` (exit 3), or an **incomplete run** → display "Merge-target
     check for `<output_branch>` did not complete (`<EXTRACT_FAILED | exit rc>`)
     — no verdict on whether it is behind its remote.", plus the helper's
     stderr. Then ask (step 3). Never treat it as one of the silent outcomes
     below. "Sync now" stays on offer: `sync-target` fetches for itself and
     syncs only to the commit its own fetch produced, whereas the local
     `origin/<output_branch>` may be arbitrarily old (the drift helper never
     updates it).
   - `UP_TO_DATE` / `NO_REMOTE` / `LEGACY_MODE_SKIP` → return; no display.
   - `FETCH_FAILED` → return; **no display**. It means only "could not reach the
     remote" and is not evidence about the local branch — same cry-wolf rule the
     Remote Drift Check applies.
   - `LOCAL_BRANCH_MISSING` → display: "Output branch `<output_branch>` is not
     present locally — the Step 9 merge will fail." Then return. Step 9's own
     pre-flight stops on this too; surfacing it here saves the user a pointless
     merge-approval prompt.
   - `AHEAD:<n>` (with or without following `OVERLAP:<file>` /
     `WEAK_OVERLAP:<file>` lines) → display "Remote `<output_branch>` is ahead
     by `<n>` commit(s)" plus, when present, "and changes the following file(s)
     your plan also targets:" and each `OVERLAP` file on its own line, then, when
     present, "Possibly referenced:" and each `WEAK_OVERLAP` file on its own line
     (a bare root-level name or a module-relative sub-path the plan mentions —
     evidence, not a verdict). Then ask.

3. **AskUserQuestion:**

   - Question: "The merge target `<output_branch>` is behind its remote (or
     could not be checked — say which). How would you like to proceed?"
   - Header: "Merge target"
   - Options:
     - "Sync `<output_branch>` now (Recommended)" (description: "Fetch it and
       fast-forward the local branch under the merge mutex, then continue to
       the merge")
     - "Continue anyway" (description: "Merge into the stale local branch; the
       eventual push may be rejected as non-fast-forward")
     - "Stop here" (description: "End the session without merging; the task stays
       in flight and can be re-picked")

4. **Branches:**

   - **"Sync `<output_branch>` now":** fast-forward only — never rewrite —
     and only through the merge broker. The local branch lives in the shared
     repo root, where a concurrent Step 9 merge may be running, so the update
     runs under the same merge mutex (`merge-broker.md`). The broker's
     `sync-target` verb fetches the remote tip into a private ref, takes the
     mutex, checks the branch, and moves it without checking anything out:

     ```bash
     ./.aitask-scripts/aitask_merge_task.sh sync-target "<task_id>" "$output_branch" --wait-secs 120
     ```

     Use the quoted **variable**, never the literal: binding is what keeps a ref
     name containing shell metacharacters inert (the same rule Step 9 states).
     Give the call a timeout of at least 240 s, as `merge-broker.md` explains for
     `begin`. Exactly one verdict line comes back on stdout:

     - `SYNCED:<old>:<new>` → display "`<output_branch>` fast-forwarded from
       `<old>` to `<new>`." and return, so the caller proceeds to Step 9.
     - `SYNC_UP_TO_DATE:<sha>` → the local branch already contains the remote
       tip; return, so the caller proceeds to Step 9.
     - `SYNC_DIVERGED:<old>:<remote>` → the local branch holds commits `origin`
       does not — a real divergence, not staleness. **Stop and ask the user** how
       to reconcile it. Do **not** rebase, reset, force, or retry without
       fast-forward: this procedure is allowed to move the branch forward, never
       to move it sideways.
     - `BUSY:<holder>:<waited>` → another task holds the merge mutex. Ask:
       "Retry the sync" / "Continue anyway" / "Stop here" (the last two as in
       step 4 below).
     - `SYNC_FETCH_FAILED:<rc>` / `SYNC_NO_REMOTE_REF:<branch>` /
       `DIRTY_TREE:<n>` / `STALE_MERGE_RESIDUE` / `PREFLIGHT_MISSING:<branch>` /
       `PREFLIGHT_FOREIGN_WORKTREE:<path>` / `SYNC_FAILED:<msg>` /
       `UNSAFE_OUTPUT_BRANCH:<branch>` / `NO_SESSION_ANCHOR` → nothing was
       moved, and this call holds no reservation. `SYNC_FETCH_FAILED`,
       `SYNC_NO_REMOTE_REF`, `UNSAFE_OUTPUT_BRANCH` and `NO_SESSION_ANCHOR` are
       refused before the mutex is touched; the others released the
       reservation this call took.
       None of them says whether another task holds the mutex now, so never
       report it as free (`aitask_merge_task.sh status` shows the current
       holder, if that is ever needed). Display the verdict and what it means
       (the fetch failed, which includes a remote with no such branch; the
       checked-out branch has uncommitted tracked changes; a merge is half
       done in the root; the branch is missing or checked out in another
       worktree; git refused the update — `SYNC_FAILED` names the worktree
       when the branch is in use there, for example mid-rebase), then ask:
       "Continue anyway" / "Stop here".
     - `SYNC_HELD_BY_SELF` → this task and session already hold the merge
       mutex, which only an unfinished `begin` can explain. That is a defect,
       not a sync result: display it, and take "Stop here" below. Do not call
       `finish` from here.
     - `RETAINED:<verdict>` → the release failed and the mutex is **still
       held**. Display it, follow the **`## Recovery ladder`** in
       `merge-broker.md`, and take "Stop here".

   - **"Continue anyway":** return so the caller proceeds to Step 9, having
     warned: "Merging into a stale `<output_branch>`; the merge will succeed
     locally but the push may be rejected as non-fast-forward."

   - **"Stop here":** **end the session without merging.** Do **not** revert the
     task status and do **not** release the lock — the code is committed and
     `review_approved` is recorded, so the task legitimately stays
     `Implementing` at `POSTIMPL` and re-picking it resumes here. Display: "Not
     merged. Pull `<output_branch>`, then re-pick t\<task_id\> to finish the
     merge." Then show the **Stopped** banner (see `workflow-end.md`) with
     `outcome=in-flight`, reason "merge target `<output_branch>` behind its
     remote — not merged", next "pull `<output_branch>`, then
     `/aitask-pick <task_id>`", and end the workflow.

## Notes

- Best-effort detection, deliberate recovery: every network failure mode returns
  silently, and the only mutation is a fast-forward the user explicitly asked
  for.
- Idempotent: running it twice on an already-synced branch returns
  `UP_TO_DATE` and does nothing.
- Run from the repo root, not from `aiwork/<task_name>/` — the helper compares
  the root's local `<branch>` against the remote tip it fetches into a
  run-private ref, and `sync-target` acts on the root's refs.
- **The same staleness affects the non-resumed Step 9 path.** Wiring this
  procedure in there unconditionally would add a network fetch and a possible
  prompt to every task's merge — a behaviour change for every user that deserves
  its own decision, so it is tracked separately rather than folded in here.
