---
name: aitask-web-merge
description: Merge completed Claude Web branches to main and archive task data.
---

## Overview

This skill runs **locally** after `aitask-pickweb` completes on Claude Code Web. It detects remote branches with completed task executions, merges code to main (excluding `.aitask-data-updated/`), copies the plan to aitask-data, archives the task, and cleans up.

**Workflow:** scan → select → pull → merge → copy plan → materialize active gates → archive → push → cleanup

Push and cleanup (Step 6) run for a branch **only after its task was archived**. Every stop before that — a refused merge, a gates-step failure, an archive the script refused or failed — keeps the remote branch and its completion marker, because they are what a later run (or a manual finish) needs.

## Workflow

### Step 1: Scan for Completed Branches

Run the helper script to detect branches with completion markers:

```bash
./.aitask-scripts/aitask_web_merge.sh --fetch
```

**If output is `NONE`:** Inform user "No completed Claude Web branches found." and end the workflow.

**If completions found:** for each `COMPLETED:<branch>:<marker>` line, record
the web branch's tip **once** and read the marker from that commit, not from
the branch name:

```bash
branch_tip=$(git rev-parse --verify "refs/remotes/origin/<branch>^{commit}")
git show "$branch_tip:.aitask-data-updated/<marker>"
```

Always use the **full** remote-tracking ref `refs/remotes/origin/<branch>`, here
and wherever this skill names the web branch's commit. The shorthand
`origin/<branch>` resolves to a local branch of that literal name first, which
can point at an older commit.

That `branch_tip` is the candidate's identity for the rest of the run: the
marker, the task check, the merge (3b), the plan copy (Step 4) and the cleanup
(6c) all use this one commit, so a push to the web branch mid-run can never pair
new code with an old marker. Several `COMPLETED:` lines for one branch mean the
branch carries several tasks; they share one `branch_tip`.

Check the marker's identity with the same check Step 6c applies:

```bash
./.aitask-scripts/aitask_web_merge.sh marker-id "$branch_tip" <marker>
```

`MARKER:<id>` → the filename and the JSON `task_id` agree; use that id as
`task_id`. `MARKER_INVALID:<reason>` (unreadable JSON, or a filename and
`task_id` that disagree) → drop this candidate, tell the user which marker and
why, and leave its branch alone.

Parse the JSON to extract: `task_file`, `plan_file`, `is_child`, `parent_id`, `issue_type`, `implemented_with` (if present), `completed_at`, `branch`.

Build a list of candidates (one per marker) with this metadata and their `branch_tip`.

### Step 2: Select Branch

**If only one branch found:** Auto-select it and display: "Found 1 completed branch: `<branch>` (t`<task_id>`, `<issue_type>`, completed `<completed_at>`). Proceeding."

**If multiple branches found:** Use `AskUserQuestion` with pagination (3 per page + "Show more"):
- Question: "Select a completed Claude Web branch to merge:"
- Header: "Branch"
- Options:
  - Each branch: label = branch name, description = "t\<task_id\> (\<issue_type\>) completed \<completed_at\>"
  - "Process all sequentially" (description: "Merge all completed branches one by one")

If "Process all" is selected, process each branch in sequence using Steps 3-6.

### Step 3: Pull Latest Main and Merge Code

For the selected branch:

**3-pre-0. Check the destination.** The merge lands on the checked-out branch,
and Step 6c proves publication against that branch's remote. Before anything
changes:

```bash
./.aitask-scripts/aitask_web_merge.sh destination
```

`DEST_OK:<remote>|<branch>` → continue. `DEST_INVALID:<reason>` (detached HEAD,
not on the primary branch, the primary branch not tracking
`refs/heads/<primary>`, or its remote not configured) → stop the workflow before any change and
show the reason: "check out the primary branch, tracking its remote branch,
then re-run `/aitask-web-merge`."

**3-pre-1. Refuse an open merge.** A merge left in progress in this checkout (an
earlier branch, or a session stopped at "Resolve manually") must never be
concluded under this task's commit message:

```bash
git rev-parse -q --verify MERGE_HEAD
```

If it prints a commit id, a merge is already in progress. Stop this branch
before pulling: "A merge is already in progress (MERGE_HEAD=\<sha\>) — conclude it
or run `git merge --abort`, then re-run `/aitask-web-merge`." Skip Steps 4-6 for
this branch and go to **6e**.

**3a. Pull latest main:**

```bash
git pull --ff-only
```

If pull fails (diverged history), use `AskUserQuestion`:
- Question: "Failed to fast-forward main. Local main has diverged from remote. How to proceed?"
- Header: "Pull"
- Options:
  - "Pull with merge" (description: "Run git pull to merge remote changes")
  - "Abort" (description: "Stop the workflow, resolve manually")
If "Pull with merge": run `git pull`. If that fails too, abort.
If "Abort": end the workflow.

**3a-post-1. Revalidate the candidate** against origin itself. The pull
fetches main's configured remote, which need not be `origin`, so the local
remote-tracking ref can be stale; read the branch straight from `origin`:

```bash
./.aitask-scripts/aitask_web_merge.sh remote-tip <branch>
```

It must print `REMOTE_TIP:` followed by the `branch_tip` recorded in Step 1.
`REMOTE_TIP_UNREADABLE:<reason>` → stop this branch, report it, and go to
**6e**. If it differs, the web branch
changed after its marker was read: stop this branch with "`<branch>` moved since
it was read (now \<sha\>) — re-run `/aitask-web-merge`", keep it, and go to
**6e**. A re-run reads the new marker together with the new code.

**3a-post-2. Refuse a task that is no longer active.** This runs after the pull
because, in a project that keeps its task data on the code branch, the pull can
bring in the task's archival. Resolve the marker's task file:

```bash
./.aitask-scripts/aitask_query_files.sh task-file <task_id>        # parent task
./.aitask-scripts/aitask_query_files.sh child-file <parent> <child> # child task
```

`TASK_FILE:` / `CHILD_FILE:` → continue. `NOT_FOUND` → check for an archived
copy: `./.aitask-scripts/aitask_query_files.sh archived-task <task_id>` prints
`ARCHIVED_TASK:<path>` when one exists; also look for the plan under
`aiplans/archived/`. If either is archived, the task is archived or
mid-archival: stop this branch here, **before Step 4** would write the live plan
back next to the archived copy. Report it with
`./ait git status --short -- aitasks aiplans`, keep the remote branch, and go to
**6e**. Remove the branch only with the Step 6c `cleanup` command. Found nowhere → stop this branch with "task t\<task_id\> not
found" and go to **6e**.

**3a-bis. Skip a branch that is already merged.** A re-run after a stop, or the
second task on a branch that carries several, finds the code already on `main`:

```bash
git merge-base --is-ancestor "$branch_tip" HEAD
```

- Exit 0 → already merged. Display "`<branch>` is already merged into main —
  skipping the merge." Skip 3b-3d and continue with **3e**.
- Exit 1 → not merged yet. Continue with 3b.
- Any other exit → stop this branch, show the error, and go to **6e**.

**3b. Merge the web branch (excluding `.aitask-data-updated/`):**

Merge the tip recorded in Step 1:

```bash
git merge "$branch_tip" --no-ff --no-commit
```

**If the merge exits non-zero, classify it before asking anything.** After a
first run, `main` has deleted `.aitask-data-updated/`, so a later commit on the
web branch that changes the marker or plan file stops the merge with a
modify/delete conflict on those files, before 3c can strip them:

```bash
merge_head=$(git rev-parse -q --verify MERGE_HEAD || true)
unmerged=$(git diff --name-only --diff-filter=U)
```

- `merge_head` is empty → git refused to start the merge (for example, local
  changes would be overwritten). Show its output, stop this branch, and go to
  **6e**.
- `merge_head` differs from `branch_tip` → this is not the selected branch's
  merge. Stop this branch, commit nothing, and go to **6e**.
- `merge_head` equals `branch_tip`, `unmerged` is **non-empty**, and **every**
  unmerged path is under `.aitask-data-updated/` → a metadata-only conflict.
  Display "Conflict confined to `.aitask-data-updated/` — resolved by the strip
  step" and continue with 3c, which removes those paths and so resolves the
  conflict.
- `merge_head` equals `branch_tip` and `unmerged` is empty → unexpected. Show
  `git status`, stop this branch, and go to **6e**. This is never the
  metadata-only case.
- `merge_head` equals `branch_tip` and any unmerged path is outside
  `.aitask-data-updated/` → code conflicts. Use the prompt below.

If code conflicts occur, use `AskUserQuestion`:
- Question: "Merge conflicts detected. How to proceed?"
- Header: "Conflict"
- Options:
  - "Resolve manually" (description: "I'll resolve conflicts, then tell you to continue")
  - "Abort merge" (description: "Run git merge --abort and skip this branch")
If "Abort merge": run `git merge --abort` and go to **6e** (the branch is kept).
If "Resolve manually": tell the user to resolve the conflicts and **stage** the
resolutions (`git add <file>`) but **not commit** — leave the merge open, so 3c
can still remove `.aitask-data-updated/` from it and 3d concludes it. Wait for
the user, then continue. Conflicts left under `.aitask-data-updated/` need no
resolution — 3c removes them.

**3c. Remove `.aitask-data-updated/` from the merge:**

```bash
rm_rc=0
git rm -r -f -q --ignore-unmatch -- .aitask-data-updated/ || rm_rc=$?
echo "RM_RC:$rm_rc"
git diff --name-only --diff-filter=U
git ls-files -- .aitask-data-updated/
```

All three must pass, or stop this branch (do not commit) and go to **6e**:

- `RM_RC:0`. `--ignore-unmatch` already covers a merge that brought no
  `.aitask-data-updated/` entries, so any other status (for example an index
  lock held by another process) is a real failure: show git's message.
- The second command prints nothing. A listed path is a conflict that is still
  unresolved: show the paths.
- The third command prints nothing: the index holds no `.aitask-data-updated/`
  entry, so the merge commit cannot carry a completion marker or a web plan.

**3d. Commit the clean merge:**

Commit only while the selected branch's merge is in progress:

```bash
git rev-parse -q --verify MERGE_HEAD
```

It must print `branch_tip` from 3b. If it prints a different commit, stop this
branch and go to **6e**. If it prints nothing, there is no merge to conclude —
which is fine only when the tip is already part of `HEAD` (git reported
`Already up to date`):

```bash
git merge-base --is-ancestor "$branch_tip" HEAD
```

Exit 0 → skip the commit and continue with **3e**. Any other exit → the tip is
still unmerged (for example, the merge was aborted by hand after a conflict):
stop this branch, say that `<branch>` was not merged, and go to **6e**, so the
plan copy and the archival never run for code that is not on `main`.

Derive a description from the task filename (strip `t<N>_` prefix and `.md` suffix, replace underscores with spaces).

This is the one commit here that **cannot** name its paths: it concludes the
`git merge` above, and git refuses a partial commit during a merge
(`fatal: cannot do a partial commit during a merge`). It takes the merge's index
by construction, which is what a merge commit is. So look before committing:
`git status` should show the merged files and nothing a concurrent session
staged, because `main` is shared by every session in this checkout.

<!-- unscoped-commit-ok: concludes a git merge; git refuses a partial commit during a merge -->
```bash
git commit -m "<issue_type>: <description> (t<task_id>)"
```

**3e. Nothing unpublished on `main` carries web metadata.** Every route that
reaches Step 4 — a fresh merge commit (3d), a merge that was already done
(3a-bis, or 3d's `Already up to date`) — ends here:

```bash
./.aitask-scripts/aitask_web_merge.sh unpublished-metadata
```

"Not pushed yet" is read from where the push will write: the remote branch
`destination` checked, never a remote-tracking ref, on **every** place a push to
that remote writes to (each `pushurl` when it has any, else each `url`), each
checked on its own, because a commit one mirror holds can still be new to
another. A value that is a local path is read where the push resolves it
(against the checkout's top level), never as the name of a remote, and a
`url.<base>.insteadOf` rewrite that matches such a path, as written or made
absolute, is refused. Reasons name
such a place by position (`@pushurl#2`), never by URL. Step 6a pushes to exactly that remote
and branch and runs the same check again on the commit it pushes.

`METADATA_CLEAN` → continue with Step 4. `METADATA_IN_UNPUBLISHED:<sha>,…` →
a commit on `main` that is not pushed yet carries the web session's marker or
plan in its own tree — for example a conflict resolution committed by hand
before 3c ran. The commits are listed **oldest first**. **Stop the whole run
here**: no further candidate, no Step 6, and nothing pushed, because any later
push of `main` would publish that commit with the marker in `main`'s history,
and a removal commit on top cannot take it out. Tell the user which commits are
affected and that they must be rewritten before `main` is pushed:

- **One commit listed, and it is `HEAD`** (`git rev-parse HEAD`):
  `git rm -r -q --ignore-unmatch -- .aitask-data-updated/ && git commit --amend --no-edit -- .aitask-data-updated/`.
  `--ignore-unmatch` is needed because a re-entered 3c may already have staged
  the removal. The commit is path-scoped, so nothing another session staged
  rides along, and a merge keeps its parents.
- **Otherwise** the repair starts at the **first** listed commit, the oldest:
  `main` has to be rebuilt from that commit's first parent (`<first sha>^1`),
  redoing that merge and everything after it without the metadata. The skill
  does not do this itself.

Then re-run `/aitask-web-merge`. `METADATA_UNVERIFIABLE:<reason>` (the remote
branch could not be read, a revision walk or tree read failed, a
`pushInsteadOf` rewrite is configured, or the destination check failed) → stop
the whole run the same way, reporting the reason.

### Step 4: Copy Plan to aitask-data

**4a. The plan comes from the pinned tip** —
`$branch_tip:.aitask-data-updated/plan_t<task_id>.md`. It is copied byte for
byte in 4c: Step 6c deletes the web branch only when the archived plan is
identical to this file.

**4b. Determine the plan file path:**

Derive the plan filename from the task filename in the completion marker:
- Take the task file basename (e.g., `t227_2_create_aitaskwebmerge_skill.md`)
- Replace the leading `t` with `p` (e.g., `p227_2_create_aitaskwebmerge_skill.md`)

Determine the target directory:
- **Parent task** (task_id has no underscore): `aiplans/`
- **Child task** (task_id like `227_2`): `aiplans/p<parent>/` (e.g., `aiplans/p227/`)

```bash
mkdir -p <target_directory>
```

**4c. Write the plan file** from the tip's bytes, not by retyping it:

```bash
./.aitask-scripts/aitask_web_merge.sh copy-plan "$branch_tip" <task_id> <plan_file_path>
```

It writes through the framework's atomic-write helper: the new file is staged
beside the plan and renamed over it only after the read succeeded, the existing
plan's permissions are kept, and a directory at that path is refused. Before
writing, the command requires a regular file at the tip and checks that the
task data passes the framework's write preflight (for example, a merge or
rebase in progress prevents writes).
`PLAN_COPIED:<path>` → continue. `PLAN_COPY_FAILED:<reason>` → stop this branch
(an existing plan is untouched), report the reason, and go to **6e**.

**4d. Commit the plan to aitask-data:**

```bash
./.aitask-scripts/aitask_task_commit.sh -m "ait: Add web-completed plan for t<task_id>" <plan_file_path>
```

`<plan_file_path>` is **required** (it resolves under `aiplans/`); parse the
output per the **outcome contract** in `.claude/skills/ait-git/SKILL.md`.
`NOCHANGE` (exit 2) on a re-run means an earlier run already committed this
plan: continue.

### Step 5: Materialize Active Gates, Apply Agent Attribution, and Archive Task

**Materialize the active-gates tuple (before attribution/archival):** Execute
the **Active-Gates Materialization Procedure** (see `materialize-gates.md`).
It validates the marker's `profile` / `profile_filename` provenance, runs the
`aitask_web_merge.sh materialize` helper, and defines the status handling —
on `WEBMAT_INVALID` / `WEBMAT_FAIL` it stops before archival (Retry / Abort
this branch). Continue below only when it returns with a continue outcome.

**If `implemented_with` is present in the completion marker JSON:**

```bash
./.aitask-scripts/aitask_update.sh --batch <task_id> --implemented-with "<implemented_with>" --silent
```

**Run the archive script:**

```bash
./.aitask-scripts/aitask_archive.sh <task_id>
```

**Archival-stop backstop (handle BEFORE parsing success output):** if the
archive script exits non-zero, the task was **not** archived — do NOT treat it
as success, and **do NOT run Step 6 for this branch**: no push and no
`git push origin --delete`, because the remote branch and its completion marker
are what a re-run or a manual finish needs. Handle the stop, then go to **6e**.

- **Exit 2** — a guard refused before writing anything (every exit-2 guard in
  `aitask_archive.sh` runs before its first write), so the task is untouched:
  - `GATE_PENDING:<csv>` — surface the pending gates. A reviewer satisfies them
    (`ait gate pass <task_id> <gate>` for human gates, `ait gates run <task_id>`
    for machine gates), then re-runs `/aitask-web-merge` to complete the
    archival. **Never self-signal** a human gate.
  - `VERIFICATION_PENDING` / `VERIFICATION_DEFERRED` — this is a
    manual-verification task whose checklist still has pending or deferred
    items. Finish it locally with `/aitask-pick <task_id>`, which runs the
    checklist, offers a carry-over task for deferred items, and archives. After
    that, publish `main` and the task data as Steps 6a-6b do, and remove the
    web branch only with the Step 6c `cleanup` command; a re-run
    of this skill would find an already-archived task and stop.
  - `INTEGRATION_NOT_LANDED:<branch>|<target>` — the task is a parent whose
    children landed on `<branch>`, which has not been merged into `<target>`.
    Run `/aitask-pick <task_id>` locally: it asks for the approval, merges and
    archives. Publish and clean up as for a manual-verification task above.
  - any other exit-2 line (for example `APPROVAL_PENDING:`) — show the output.
    Once its cause is resolved, a re-run of `/aitask-web-merge` is safe.
- **Exit 1, or any other non-zero exit — never recommend a re-run.** Only the
  exit-2 refusals are known to happen before the first write. Any other
  failure can follow partial writes even when the task file is still in place:
  for a child task the script first removes it from the parent's
  `children_to_implement`; before moving the task it deletes the folded tasks
  and their plans and rewrites the task's metadata; and a commit failure after
  the move leaves files moved and deletions staged. Only the script knows the
  full set of paths (folded plans are tracked but never printed), so do **not**
  reconstruct or commit the archival here. Instead:
  1. Show the archive output and the stop line verbatim, then
     `./ait git status --short -- aitasks aiplans`. For a child task, name the
     parent's task file in what to inspect.
  2. Say that the web branch is kept and that this skill neither repairs a
     partial archival nor recommends a re-run after this failure.
  3. Point to the manual recovery in the `/aitask-web-merge` documentation
     ("When archival stops" → "The archive script fails").

**Parse structured output and handle each line:**

- `ISSUE:<task_num>:<issue_url>` — Execute the **Issue Update Procedure** below for this task
- `PARENT_ISSUE:<task_num>:<issue_url>` — Execute the **Issue Update Procedure** for the parent task
- `PARENT_ARCHIVED:<path>` — Inform user: "All child tasks complete! Parent task also archived."
- `PARENT_INTEGRATION_PENDING:<parent>|<branch>|<target>` — Inform user: "All child tasks of t\<parent\> are complete. Merge '\<branch\>' into '\<target\>' with `/aitask-pick <parent>`."
- `COMMITTED:<hash>` — Note the commit hash
- `ARCHIVED_TASK:<path>` / `ARCHIVED_PLAN:<path>` — Informational, display to user

### Step 6: Push and Cleanup

Run 6a-6d **only when Step 5 archived the task** (`aitask_archive.sh` exited 0).
A branch that stopped anywhere earlier goes straight to **6e** with its remote
branch kept.

**6a. Push main** — never with a bare `git push`, which goes wherever
`remote.pushDefault`, `branch.<b>.pushRemote` or `push.default` send it, not
necessarily to the remote 3e checked, and which pushes whatever `main` points at
by then:

```bash
./.aitask-scripts/aitask_web_merge.sh publish-main
```

It reads the commit `HEAD` points at once, runs the 3e check on it again against
the remote branch `destination` names, and only then pushes exactly that commit
to exactly that remote and branch (`git push <remote> <sha>:refs/heads/<branch>`,
a plain push, so a remote that moved on refuses it, and with
`--no-follow-tags`, so no tag rides along). Parse its one line:

- `PUBLISHED:<remote>|<branch>|<sha>` → continue.
- `PUBLISH_REFUSED:METADATA_IN_UNPUBLISHED:<sha>,…` → a commit carrying web
  metadata reached `main` after 3e. Nothing was pushed. **Stop the whole run**
  and give 3e's repair for the listed commits.
- `PUBLISH_REFUSED:METADATA_UNVERIFIABLE:<reason>` → nothing was pushed. Stop
  the whole run and report the reason.

  After either refusal this branch's task is already archived locally, so a
  re-run would stop at 3a-post-2. Tell the user to finish by hand once the
  cause is fixed: `./.aitask-scripts/aitask_web_merge.sh publish-main` until it
  prints `PUBLISHED:`, then 6b, then the 6c `cleanup` command.
- `PUBLISH_FAILED:<rc>:…` → the push itself failed (for example a remote that
  moved on). Show git's output, keep the web branch (6c will report
  `KEPT:`), and continue.

**6b. Push aitask-data** — never with `./ait git push`. It pushes without the
checks below, and in a project that keeps its task data on `main` it is a plain
push of `main`, past the 6a check:

```bash
./.aitask-scripts/aitask_web_merge.sh publish-data
```

It pushes exactly the task-data branch's current commit to exactly its upstream
branch, and no other ref. In a project that keeps its task data on `main` (no
`.aitask-data` worktree) it runs `publish-main` instead, with that check, and
prints `publish-main`'s lines. Parse its one line:

- `PUBLISHED_DATA:<remote>|<branch>|<sha>` (or `PUBLISHED:` in a project that
  keeps its task data on `main`) → continue.
- `PUBLISH_DATA_FAILED:<rc>:…` → the push was refused, usually because the
  remote task-data branch moved on. Run `./ait git pull` (the framework's
  managed pull of the task data) and `publish-data` once more. If it still
  fails, show git's output and continue: 6c keeps the branch.
- `PUBLISH_DATA_REFUSED:<reason>` → nothing was pushed: for example the
  task-data branch has no upstream, or its upstream is the primary branch
  (`target_is_primary:<remote>/<branch>`), which only `publish-main` publishes.
  Report it and continue: 6c keeps the branch.
- `PUBLISH_REFUSED:…` (task data on `main`) → handle it as 6a does.

A push's own result is not evidence that the remote holds the work. 6c decides
from the remote's own refs.

**6c. Verify publication, then delete the web branch.**

```bash
./.aitask-scripts/aitask_web_merge.sh cleanup <branch> "$branch_tip"
```

It deletes the remote web branch only when **all** of these hold. Each remote
branch is read from one fetch of that exact ref into a private ref, never from a
tracking ref, an `ls-remote` listing or `FETCH_HEAD`, and **every** place a
push writes to is read on its own (each `pushurl` when the remote has any, else
each `url`), so a mirror that lacks the work keeps the branch:

- `branch_tip` is on the remote primary branch that `destination` checked;
- the local task-data HEAD is on the remote branch the task-data worktree
  tracks, so everything this checkout committed to the task data, this run's
  plan copy and archive included, is published (whatever hashes a rebase before
  6b's push gave them);
- the task of **every** completion marker at `branch_tip` (each marker read
  with the `marker-id` check of Step 1) is archived on that remote branch as it
  stands now: no active task or plan file, the archived task present as a
  regular file, the archived plan a regular file identical to the plan at
  `branch_tip` once every CRLF pair in
  both is turned into LF (the same comparison on every checkout, whatever its
  line-ending settings; any other byte still counts), and a child task no
  longer listed in its parent's `children_to_implement`, read with the
  framework's list reader (a later revert or a restored entry fails this);
- and the delete carries `--force-with-lease=<branch_tip>`, so a web branch that
  moved since Step 1 is kept.

Parse its one line: `DELETED:<branch>` → the branch is gone. `KEPT:<reason>`, no
line, or anything else → **the branch is kept**. The archival exists only
locally until the remote refs hold it, and the branch is what recovery needs if
this checkout's commits are lost. Warn: "`<branch>` kept (\<reason\>). Publish
`main` and the task data to their remote branches
(`./.aitask-scripts/aitask_web_merge.sh publish-main`, then `publish-data`),
then run
`./.aitask-scripts/aitask_web_merge.sh cleanup <branch> <branch_tip>` again."
Then continue to 6e.

`cleanup` recognises loose archives only. If the task's files were packed into
a numbered archive (`old*.tar.zst`) before it ran, it answers
`archived_task_missing`. Unpack them with
`./.aitask-scripts/aitask_zip_old.sh unpack <parent number>`: it takes a
parent's number (for a child task, the number before the underscore) and
restores that whole family as loose files, printing `UNPACKED_TASK:<path>` /
`UNPACKED_PLAN:<path>`; it also rewrites or deletes the bundle it read from.
Commit **all** of those changes in one scoped commit, naming each restored path
and each rewritten or deleted bundle, as listed by
`./ait git status --short -- aitasks/archived aiplans/archived`:
`./.aitask-scripts/aitask_task_commit.sh -m "ait: Unpack t<parent number> for web-merge cleanup" <paths>`.
Committing only the restored files would publish them twice, once loose and once
in the old bundle. Then push the task data
(`./.aitask-scripts/aitask_web_merge.sh publish-data`, which in a project that
keeps its task data on `main` publishes `main` with the 6a check) and run
`cleanup` again.

**A branch that carries several tasks** answers
`KEPT:task_not_archived:t<id>:…` for a task of it that is not archived yet.
Process its other candidates (each one skips the merge, 3a-bis); the `cleanup`
of the last one deletes the branch. Never delete such a branch with a plain
`git push origin --delete`: `cleanup` is the route that checks every task and
leases the verified tip.

**6d. Inform user:** "Branch `<branch>` merged, task t`<task_id>` archived, remote branch deleted." (When 6c kept the branch, say so and give its reason instead of "remote branch deleted".)

**6e. Process next branch (if applicable):**

This is also where every stopped branch lands. For a stopped branch, first
display what stopped it and that its remote branch was kept.

Loop back to **Step 3** for the next candidate automatically **only when "Process all sequentially" was selected** in Step 2.

Otherwise (a single candidate was selected), if other unprocessed candidates remain, use `AskUserQuestion`, and continue only on "Yes, process next":
- Question: "Merge complete. There are \<N\> more completed branches. Process the next one?"
- Header: "Continue"
- Options:
  - "Yes, process next" (description: "Continue with the next completed branch")
  - "Done for now" (description: "Stop processing branches")

### Step 7: Satisfaction Feedback

Execute the **Satisfaction Feedback Procedure** (see `.claude/skills/task-workflow/satisfaction-feedback.md`) with `skill_name` = `"web-merge"`.

---

## Issue Update Procedure

When a task or parent task has a linked issue (from archive script output):

Use `AskUserQuestion`:
- Question: "Task t\<N\> has a linked issue: \<issue_url\>. Update/close it?"
- Header: "Issue"
- Options:
  - "Close with notes" (description: "Post implementation notes + commits as comment and close")
  - "Comment only" (description: "Post implementation notes but leave open")
  - "Close silently" (description: "Close without posting a comment")
  - "Skip" (description: "Don't touch the issue")

If "Close with notes":
```bash
./.aitask-scripts/aitask_issue_update.sh --close <task_num>
```

If "Comment only":
```bash
./.aitask-scripts/aitask_issue_update.sh <task_num>
```

If "Close silently":
```bash
./.aitask-scripts/aitask_issue_update.sh --close --no-comment <task_num>
```

If "Skip": do nothing.

If the command exits 3 (`RELEASE_LEDGER_FAILED:<reason>`), the issue WAS updated and only its release-ledger entry was not recorded. Never re-run the command (it would post the comment again): run the `--record-only` command it printed on stderr, or, if stderr says no retry will succeed, report it and continue.

---

## Notes

- This skill is **interactive** (uses `AskUserQuestion`) — designed for local execution, not Claude Web
- The helper script `aitask_web_merge.sh` handles branch detection, the `materialize` provenance-validation mode, the `destination` check and the publication-verified `cleanup`; this SKILL.md handles merge/archive orchestration
- `.aitask-data-updated/` is intentionally NOT gitignored — it's committed on the web branch and explicitly removed during merge
- The `--no-ff --no-commit` merge approach avoids `--amend` while keeping the merge commit clean
- `aitask_archive.sh` handles all archival mechanics (metadata update, file moves, lock release, parent auto-archival, git commit)
- Plan filename derivation: replace leading `t` with `p` in the task filename
- For the web-side workflow that produces the branches this skill processes, see `aitask-pickweb`
