---
title: "/aitask-web-merge"
linkTitle: "/aitask-web-merge"
weight: 13
description: "Merge completed Claude Web branches to main and archive task data"
maturity: [experimental]
depth: [advanced]
---

Runs **locally** after [`/aitask-pickweb`]({{< relref "/docs/skills/aitask-pickweb" >}}) completes on Claude Code Web. It detects remote branches with completed task executions, merges code to main (excluding `.aitask-data-updated/`), copies the plan to aitask-data, sets the task's enforced gates, archives the task when its gates allow it, and cleans up.

**Usage:**
```
/aitask-web-merge
```

No arguments needed — the skill scans all remote branches automatically.

> **Note:** Must be run from the project root directory on your local machine (not on Claude Code Web). See [Skills overview](..) for details.

## Step-by-Step

The skill follows a **scan → select → merge → copy plan → set gates → archive → push → cleanup** flow:

1. **Scan** — Runs `aitask_web_merge.sh --fetch` (`git fetch --all --prune`, then a scan) to detect remote branches containing `.aitask-data-updated/completed_t*.json` completion markers. It skips `main`, `master`, `aitask-data`, `aitask-locks`, `aitask-ids` and `aitask-stats`, prints `COMPLETED:<branch>:<marker>` per marker or `NONE`. The skill records each web branch's tip commit once and reads the marker from that commit (`git show <tip>:.aitask-data-updated/<marker>`). The marker, the merge, the plan copy and the cleanup all use that one commit
2. **Select** — If multiple branches found, presents them for selection (or offers "Process all sequentially")
3. **Pull and merge** — First runs `aitask_web_merge.sh destination`, which prints `DEST_OK:<remote>|<branch>` or `DEST_INVALID:<reason>`: the checkout must be on the primary branch, and that branch must track the same branch on a configured remote, or the run stops before changing anything. It also stops the branch when a merge is already in progress in your checkout (conclude it or run `git merge --abort` first). Then it pulls latest main (`--ff-only`; if main has diverged it asks **Pull with merge** or **Abort**). After the pull it reads the web branch's tip straight from `origin` (`aitask_web_merge.sh remote-tip <branch>`, which prints `REMOTE_TIP:<sha>` or `REMOTE_TIP_UNREADABLE:<reason>`; the pull may have fetched another remote) and stops the branch when it moved since its marker was read (run the skill again to pick up the new commits), and when the marker's task is no longer active, for example because it is already archived. The task check runs after the pull because, in a project that keeps its task data on the code branch, the pull can bring in the archival. When the branch is already merged into main, as on a re-run after a stop, it skips the merge. Otherwise it merges the web branch (`--no-ff --no-commit`), removes `.aitask-data-updated/` from the merge, and commits. A conflict confined to `.aitask-data-updated/` is resolved by that removal, which happens when a fixed marker or plan was pushed to a branch whose earlier merge already removed those files. On conflicts in the code it asks **Resolve manually** (you resolve the conflicts and stage them with `git add`, without committing, then tell it to continue) or **Abort merge** (`git merge --abort`, then the next branch). Before it copies the plan it runs `aitask_web_merge.sh unpublished-metadata` (`METADATA_CLEAN`, `METADATA_IN_UNPUBLISHED:<sha>,…` or `METADATA_UNVERIFIABLE:<reason>`): no commit on `main` that is not pushed yet may carry a `.aitask-data-updated/` file in its own tree, as a resolution committed by hand would. "Not pushed yet" is read from the remote branch the push will write to (fetched from the remote's `pushurl` when it has one), not from a remote-tracking ref. Otherwise the whole run stops before anything is pushed, because pushing would put the marker into `main`'s history for good, and the affected commits, listed oldest first, have to be rewritten before the skill is run again. When the only one listed is the current commit, run `git rm -r -q --ignore-unmatch -- .aitask-data-updated/` and then `git commit --amend --no-edit -- .aitask-data-updated/`, which keeps a merge's parents. When more are listed, `main` has to be rebuilt from the first parent of the first (oldest) listed commit
4. **Copy plan** — Reads the plan from the web branch via `git show`, writes it to `aiplans/` on aitask-data and commits it there
5. **Set the enforced gates** — Runs `aitask_web_merge.sh materialize <task_id> <marker_json>`, which writes the task's enforced gate set (`active_gates`) from exactly the profile file the marker records. A failed check stops the branch here, before archival ([When archival stops](#when-archival-stops))
6. **Attribute and archive** — Writes the marker's `implemented_with` (when present) to the task with `aitask_update.sh --batch <task_id> --implemented-with`, then runs `aitask_archive.sh` to archive the task (and the parent when all children are complete). When the archive script refuses or fails, the task was not archived ([When archival stops](#when-archival-stops))
7. **Push and cleanup** — Runs only for a branch whose task was archived. Pushes main with `aitask_web_merge.sh publish-main`, which runs the same check again on the commit it pushes and then pushes that commit to the remote branch `destination` named, whatever `remote.pushDefault`, `branch.<name>.pushRemote` or `push.default` say. It pushes no tag, even with `push.followTags` set. It prints `PUBLISHED:<remote>|<branch>|<sha>`, `PUBLISH_REFUSED:<check result>` (nothing pushed; the whole run stops) or `PUBLISH_FAILED:<rc>:…`. After a refusal the task is already archived locally, so a re-run would stop on it: fix the cause (rewrite any listed commit as above), then run `publish-main` until it prints `PUBLISHED:`, push the task data and run the [cleanup command](#before-the-web-branch-is-deleted). Otherwise the skill goes on: it pushes aitask-data with `aitask_web_merge.sh publish-data`, which pushes the task-data branch's current commit to its upstream branch and no other ref, whatever push settings such as `remote.<name>.push` are configured. It refuses an upstream that is the primary branch (`target_is_primary`), because only `publish-main` publishes there. It prints `PUBLISHED_DATA:<remote>|<branch>|<sha>`, `PUBLISH_DATA_FAILED:<rc>:…` (the skill then runs `./ait git pull` and tries once more) or `PUBLISH_DATA_REFUSED:<reason>`. In a project that keeps its task data on `main`, it runs `publish-main` instead. Then it runs `aitask_web_merge.sh cleanup`, which deletes the remote implementation branch only when the remote branches are shown to hold the work ([Before the web branch is deleted](#before-the-web-branch-is-deleted)). When they are not, the branch is kept and the skill says how to finish. Every stop before this step keeps the remote branch and its completion marker

When no branch is left to process, the skill asks for satisfaction feedback.

## When archival stops

Two steps run after a branch's code is merged and its plan copied, and either one can leave the task unarchived: the enforced-gates step (Step 5) and the archive script (Step 6). After any such stop the run skips Step 7 for that branch, so the remote branch and its completion marker stay, and the merge and plan commits stay on your local `main` and task data.

### The enforced-gates step fails

`aitask_web_merge.sh materialize` checks the marker's `profile` / `profile_filename` pair and prints exactly one line:

| Line | Meaning | What the skill does |
|------|---------|---------------------|
| `WEBMAT_SKIP:no-profile` | The marker has neither field. No profile is guessed and the task's gate set is left unchanged; archival then uses the task's existing enforced set ([The archive script reports pending gates](#the-archive-script-reports-pending-gates)) | Continues |
| `WEBMAT_OK:<status>` | The gate set was written (or was already current) under the recorded profile file | Continues. When `<status>` is `MATERIALIZED_UNCOMMITTED:*` or `NOOP_UNCOMMITTED:*` it warns that the gate set is written but not committed; a later `./ait git` commit of `aitasks/` picks it up |
| `WEBMAT_INVALID:<reason>` | The marker or the profile failed validation (exit 1) | Stops before archival and asks |
| `WEBMAT_FAIL:<rc>:<output>` | The gate materializer itself failed (exit 1) | Stops before archival and asks |

`<reason>` is one of `bad-marker` (unreadable or not a JSON object), `parser-error`, `non-string-provenance`, `partial-provenance` (only one of the two fields), `bad-profile-filename` (not a plain `<name>.yaml` or `local/<name>.yaml`), `profile-not-found`, `outside-profiles-dir`, `name-mismatch` (the profile file's `name:` differs from the marker's `profile`) and `usage`.

The run stops because a failed gates step can leave an earlier profile's gate set in place, and archiving then would enforce the wrong gates. The skill asks **Retry** or **Abort this branch**, and never records a gate result to get past the failure:

- **Retry** re-runs the gates step after you fix the profile (see below for a marker fix).
- **Abort this branch** leaves the merge commit on local main and the plan commit on the local task data, with the task unarchived and its remote branch kept. To finish, fix the profile, or push the corrected marker to the web branch, and run `/aitask-web-merge` again ([Re-running after a stop](#re-running-after-a-stop)). Or finish by hand: re-run `./.aitask-scripts/aitask_web_merge.sh materialize <task_id> <marker_json>` until it prints `WEBMAT_OK:` or `WEBMAT_SKIP:no-profile`, write the marker's `implemented_with` when it has one (`./.aitask-scripts/aitask_update.sh --batch <task_id> --implemented-with "<implemented_with>"`), run `./.aitask-scripts/aitask_archive.sh <task_id>` and go on only when it exits 0 and prints `COMMITTED:` (otherwise handle it as [When archival stops](#when-archival-stops) describes), update the linked issue for an `ISSUE:` or `PARENT_ISSUE:` line with `ait issue-update <task_num>` (`--close` to close it), then push and delete the branch as Step 7 does ([Before the web branch is deleted](#before-the-web-branch-is-deleted)).

**Retry** runs the gates step again on the marker JSON the skill read from the branch at the start of the run, so it picks up a fix to the local profile file but not a marker fix pushed to the branch. A pushed marker fix is read by the next run.

### The archive script reports pending gates

`aitask_archive.sh` refuses to archive a task while any gate in its enforced gate set is pending. That set is `active_gates`, which the gates step writes; when that step wrote nothing (`WEBMAT_SKIP:no-profile`), it is the task's existing `active_gates`, or its `gates:` field when that tuple is missing or out of date. A gate is satisfied when its latest recorded result is `pass` or `skip`, with one exception: a human gate signed with [`ait gate pass`]({{< relref "/docs/commands/gates" >}}#ait-gate-pass) whose signature no longer matches the current code is still pending. A gate the profile filtered out of the enforced set never blocks archival. It prints `GATE_PENDING:<csv>` (the pending gates) and `GATE_BLOCKED:` and exits 2. The skill handles this before reading any success output: the task was not archived, and the skill lists the pending gates. A reviewer passes them, with `ait gate pass <task_id> <gate>` for a human gate or [`ait gates run <task_id>`]({{< relref "/docs/commands/gates" >}}#ait-gates-run) for machine gates, and then you re-run `/aitask-web-merge` to finish the archival ([Re-running after a stop](#re-running-after-a-stop)). The skill never passes a human gate itself. The merge and plan commits stay in place, and the task's `implemented_with` is already written.

### Manual-verification items are still open

When the task is a [manual-verification]({{< relref "/docs/workflows/manual-verification" >}}) task whose checklist still has pending or deferred items, the archive script prints `VERIFICATION_PENDING:` or `VERIFICATION_DEFERRED:` and exits 2, and the task is not archived. Finish the checklist locally with `/aitask-pick <task_id>`, which also archives the task (offering a carry-over task for deferred items). Then push `main` (`./.aitask-scripts/aitask_web_merge.sh publish-main`) and the task data (`./.aitask-scripts/aitask_web_merge.sh publish-data`), and remove the web branch with the [cleanup command](#before-the-web-branch-is-deleted). A re-run of `/aitask-web-merge` is not the finish here: it would find the task already archived and stop.

### The archive script fails

The archive script's refusals above, for pending gates and for open checklist items, exit 2 before it writes anything, so the task is untouched and a re-run is safe once the cause is fixed. Any other failure, such as exit 1, may follow partial writes even when the task file is still in place: for a child task the script first removes it from the parent's `children_to_implement`; before it moves the task, it deletes the folded tasks and their plans and rewrites the task's metadata; and a commit failure after the move leaves the files moved and their deletions staged. The skill does not repair this and does not suggest a re-run. It shows the archive output and `./ait git status --short -- aitasks aiplans`, keeps the web branch, and moves on.

To finish by hand:

1. Inspect `./ait git status --short -- aitasks aiplans`, including the parent's task file for a child task, and finish any move that did not complete (the task and its plan go to `aitasks/archived/` and `aiplans/archived/`).
2. Stage any archived copy that is still untracked with `./ait git add <path>`.
3. Commit the whole archival in one commit that names every path: each moved-from and archived path, the folded tasks and their plans, and the parent's task file when this was a child task: `./ait git commit -m "ait: Archive completed t<task_id> task and plan files" -- <paths>`. Do not use `aitask_task_commit.sh` for this: it skips a path whose deletion is already staged once the file is gone from disk, which would leave both copies in the task data.
4. Check with `./ait git show --stat HEAD` that the originals are gone and the archived copies are present.
5. Update a linked issue with `ait issue-update <task_num>` (`--close` to close it), push `main` (`./.aitask-scripts/aitask_web_merge.sh publish-main`, which stops on `PUBLISH_REFUSED:` without pushing) and the task data (`./.aitask-scripts/aitask_web_merge.sh publish-data`), and remove the web branch with the [cleanup command](#before-the-web-branch-is-deleted).

When the inspection in step 1 shows nothing changed (no change to the task, its plan, its folded tasks, or a child task's parent), fix the reported cause and run `./.aitask-scripts/aitask_archive.sh <task_id>` yourself. Continue from step 5 only when it exits 0 and prints `COMMITTED:`. Any other result is a stop of its own: an exit 2 is one of the refusals above (fixing the first cause can uncover pending gates, for example), and any other failure starts this list again from step 1.

### Re-running after a stop

Every stop keeps the remote branch and its completion marker, so a re-run finds the branch again. Its code is already on local `main`, so Step 3 skips the merge. When a corrected marker or plan was pushed to the branch, Step 3 merges that change instead, and the conflict it raises on `.aitask-data-updated/` is resolved by removing that directory. Step 4 commits the plan only when it changed, the gates step rewrites the same gate set (or leaves it unchanged), and Step 6 archives the task. A re-run stops at Step 3 when the task file is already archived, and keeps the branch; remove it with the [cleanup command](#before-the-web-branch-is-deleted).

When other branches are processed in the same run, their Step 7 push sends local main and the task data as a whole, so it also carries a stopped branch's merge and plan commits.

### Before the web branch is deleted

The web branch is the only copy of the work outside your checkout until `main` and the task data reach their remote branches, so the skill deletes it only through a check of those remote branches. A push command's own report is not that evidence: a push to a remote with several URLs can reach some of them and not the others, and `./ait git push --batch` prints `NO_REMOTE` for a task-data worktree with no remote. Every manual finish on this page uses the same command:

```bash
./.aitask-scripts/aitask_web_merge.sh cleanup <branch> <branch_tip>
```

`<branch_tip>` is the web branch commit that was merged (in a manual finish, `git fetch origin && git rev-parse --verify "refs/remotes/origin/<branch>^{commit}"`; use that full ref, because the shorthand `origin/<branch>` names a local branch of that literal name first).

It deletes the branch, under `git push --force-with-lease=<branch>:<branch_tip>`, only when all of these hold:

- the checkout passes the `destination` check, and `<branch_tip>` is on that remote primary branch;
- the task-data worktree's current commit is on the remote branch it tracks, so everything this checkout committed to the task data is published, this run's plan copy and archive included, whatever new hashes a rebase before the task-data push gave them;
- the task of every completion marker at `<branch_tip>` is archived on that remote branch as it stands now: no active task or plan file, the archived task present as a regular file, the archived plan a regular file identical to the plan at `<branch_tip>` once every CRLF pair in both is turned into LF (the comparison is the same on every checkout, whatever its line-ending settings, and any other byte still counts), and a child task no longer listed in its parent's `children_to_implement` (wrapped and block lists included).

A marker counts only when its file name (`completed_t<id>.json`) and its JSON `task_id` name the same task; the skill applies the same check to each marker when it reads it (`aitask_web_merge.sh marker-id <branch_tip> <marker>`, which prints `MARKER:<id>` or `MARKER_INVALID:<reason>`).

Each remote branch is read from one fetch of exactly that branch into a private ref, never from a local tracking ref (which can outlive a deleted remote branch), an `ls-remote` listing (which also lists branches whose names only end the same way) or `FETCH_HEAD`. A remote with several push URLs (each `pushurl`, or else each `url`) is read and checked at every one of them, because a push of `main` or the task data writes to all of them; a reason then ends in `@pushurl#<n>` or `@url#<n>`, naming the URL by its position, never by the URL itself. A URL that is a local path is read where the push resolves it, against the checkout's top level, never as the name of a remote. The checks look at the state of each marker's task rather than at one commit, so a later commit that undid the archival, or put a child back on its parent's list, keeps the branch. A branch that carries several tasks is deleted by the cleanup that follows its last archived task. The lease keeps a web branch that moved after it was read.

It prints one line and exits 0 on `DELETED:<branch>`, or 1 on `KEPT:<reason>`. Any other output, or none (the task-data worktree's own safety checks can stop it first), also means the branch was kept:

| Reason | Meaning |
|--------|---------|
| `no_markers_at_tip` / `bad_marker:<name>:<reason>` | No completion marker at `<branch_tip>`, or one that is unreadable or whose file name and `task_id` disagree |
| `code_not_published:<remote>/<branch>` | The merged web branch is not on the remote primary branch |
| `primary_ref_unreadable:<remote>/<branch>` / `data_ref_unreadable:<remote>/<branch>` | The remote branch is missing, or could not be fetched |
| `data_no_upstream:<branch>` / `data_remote_missing:<remote>` / `data_detached_head` / `data_head_unreadable` | The task-data worktree tracks no remote branch, tracks one on a remote that is not configured, or its current commit could not be read |
| `data_not_published:<remote>/<branch>` | The task-data worktree has commits the remote task-data branch lacks |
| `data_tree_unreadable:<remote>/<branch>` | The remote task-data branch's files could not be listed |
| `task_not_archived:t<id>:<fact>` | A marker's task or plan failed verification; `<fact>` is `active_task_present`, `archived_task_missing`, `archived_task_ambiguous`, `archived_task_not_a_file:<type>`, `active_plan_present`, `archived_plan_missing`, `archived_plan_ambiguous`, `archived_plan_not_a_file:<type>`, `web_plan_missing`, `web_plan_not_a_file:<type>`, `archived_plan_differs`, `parent_not_a_file:<type>`, `parent_ambiguous` (more than one active file for the parent's id), `parent_unreadable` or `still_listed_in_parent`. A `<type>` such as `symlink` or `tree` means the entry is not a regular file: git stores a symbolic link as a blob too, so only a regular file counts |
| `delete_refused:<branch>` | The web branch moved after its tip was read, or the delete itself failed |
| `bad_branch_tip:<x>` / `usage` | The tip is not a commit, or the arguments are wrong |
| any `DEST_INVALID` reason | The checkout failed the `destination` check |

In a project that keeps its task data on the code branch, the task data is the primary branch, so both checks read the same remote branch.

`cleanup` recognises archived files only as loose files. When the task was packed into a numbered archive (`old*.tar.zst`) before the cleanup ran, it answers `archived_task_missing`. Run `./.aitask-scripts/aitask_zip_old.sh unpack <parent number>`, giving a parent's number (for a child task, the number before the underscore): it restores that whole family as loose files, prints their paths, and rewrites or deletes the bundles it read from. It never overwrites an existing loose file for the same task (it prints `LOOSE_KEPT:` for it instead), so rerunning it is safe. When it cannot restore a task without guessing, it prints one `UNPACK_CONFLICT:<id>|<kind>|<loose files>|<archived copies>` line per task and exits 1. The kind is `loose` (two or more loose files), `renamed` (one loose file under a different name from the archived copy), `archive` (one archive holds the task under two names), `stray_child` (a child task file archived outside its parent's directory; the line ends with `|canonical=<directory>`) or `nonregular` (something other than a file sits at a loose record's path). The bundles that hold the conflict, and that task's or plan's loose files, stay exactly as they were. When a bundle it would rewrite holds another task under two file names, it stops with an error and changes nothing: rewriting the bundle could change which of the two copies a lookup returns. Task archives and plan archives are handled separately, so the other side may already have been restored when a conflict is reported: check the `UNPACKED_` lines. Commit all of unpack's changes in one commit with `./.aitask-scripts/aitask_task_commit.sh`, naming each restored file and each rewritten or deleted bundle (`./ait git status --short -- aitasks/archived aiplans/archived` lists them); committing only the restored files would publish them twice. Then push the task data (`./.aitask-scripts/aitask_web_merge.sh publish-data`) and run the cleanup again.

## Merge Strategy

The merge uses `--no-ff --no-commit` to stage changes without committing, then explicitly removes `.aitask-data-updated/` with `git rm -rf .aitask-data-updated/` before the final commit. This ensures:

- The merge commit on main is clean — no temporary metadata files
- The `.aitask-data-updated/` directory only existed on the web branch
- The commit message follows the standard `<issue_type>: <description> (t<task_id>)` format

## Plan File Handling

The plan file is stored on the web branch at `.aitask-data-updated/plan_t<task_id>.md`. During merge, this file is:

1. Read from the web branch's recorded tip commit via `git show <branch_tip>:.aitask-data-updated/plan_t<task_id>.md`, the same commit the marker and the merge use
2. Written, byte for byte, to the correct aitask-data path by `aitask_web_merge.sh copy-plan <branch_tip> <task_id> <path>`, which prints `PLAN_COPIED:<path>` or `PLAN_COPY_FAILED:<reason>`. Copy and cleanup both require a regular plan file at the pinned tip. The copy stages the file beside the plan, keeps the plan's permissions, and replaces it only after a successful read. A directory at the destination or a merge or rebase in the task data stops the copy and leaves an existing plan untouched:
   - Parent tasks: `aiplans/p<N>_<name>.md`
   - Child tasks: `aiplans/p<parent>/p<parent>_<child>_<name>.md`
3. Committed to aitask-data via `./ait git`

The plan filename is derived by replacing the leading `t` with `p` in the task filename.

## Issue Handling

If the archived task (or its parent) has a linked `issue` field, the skill prompts to update or close it using `aitask_issue_update.sh`. Options: close with notes, comment only, close silently, or skip.

## Multiple Branches

When multiple completed branches are detected:

- **Single branch:** Auto-selected, no prompt
- **Multiple branches:** Presented via `AskUserQuestion` with a "Process all sequentially" option
- After processing one branch, the skill offers to continue with remaining branches

## Suggested Workflow

```
Local machine          Claude Code Web                          Local machine
─────────────          ───────────────                          ─────────────
1. ait lock 42         2. /aitask-pickweb 42 --profile remote   3. /aitask-web-merge
   (lock task)            (implement + commit)                     (merge + archive)
```

See [Claude Code Web workflow](../../workflows/claude-web/) for the full end-to-end guide.

## See Also

- [`/aitask-pickweb`](../aitask-pickweb/) — Web-side implementation skill
