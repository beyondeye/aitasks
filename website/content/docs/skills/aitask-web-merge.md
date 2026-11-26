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

1. **Scan** — Runs `aitask_web_merge.sh --fetch` (`git fetch --all --prune`, then a scan) to detect remote branches containing `.aitask-data-updated/completed_t*.json` completion markers. It skips `main`, `master`, `aitask-data`, `aitask-locks`, `aitask-ids` and `aitask-stats`, prints `COMPLETED:<branch>:<marker>` per marker or `NONE`, and the skill reads each marker with `git show origin/<branch>:.aitask-data-updated/<marker>`
2. **Select** — If multiple branches found, presents them for selection (or offers "Process all sequentially")
3. **Pull and merge** — Pulls latest main (`--ff-only`; if main has diverged it asks **Pull with merge** or **Abort**), merges the web branch (`--no-ff --no-commit`), removes `.aitask-data-updated/` from the merge, commits. On merge conflicts it asks **Resolve manually** (you resolve, then tell it to continue) or **Abort merge** (`git merge --abort`, then the next branch)
4. **Copy plan** — Reads the plan from the web branch via `git show`, writes it to `aiplans/` on aitask-data and commits it there
5. **Set the enforced gates** — Runs `aitask_web_merge.sh materialize <task_id> <marker_json>`, which writes the task's enforced gate set (`active_gates`) from exactly the profile file the marker records. A failed check stops the branch here, before archival ([When archival stops](#when-archival-stops))
6. **Attribute and archive** — Writes the marker's `implemented_with` (when present) to the task with `aitask_update.sh --batch <task_id> --implemented-with`, then runs `aitask_archive.sh` to archive the task (and the parent when all children are complete). A `GATE_PENDING:<csv>` result means the task was not archived ([When archival stops](#when-archival-stops))
7. **Push and cleanup** — Pushes main (`git push`) and aitask-data (`./ait git push`), then deletes the remote implementation branch (`git push origin --delete <branch>`). An **Abort this branch** or **Abort merge** answer ends the branch before this step. After a `GATE_PENDING` result this step may still run ([The archive script reports pending gates](#the-archive-script-reports-pending-gates))

When no branch is left to process, the skill asks for satisfaction feedback.

## When archival stops

Two checks run after a branch's code is merged and its plan copied, and either one can leave the task unarchived: the enforced-gates step (Step 5) and the archive script's gate guard (Step 6).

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
- **Abort this branch** leaves the merge commit on local main and the plan commit on the local task data, with the task unarchived. Step 7 does not run for this branch, so its remote branch stays. To finish, repair it by hand (a re-run may stop at its merge step, see [Re-running after a stop](#re-running-after-a-stop)): fix the marker or profile, re-run `./.aitask-scripts/aitask_web_merge.sh materialize <task_id> <marker_json>` until it prints `WEBMAT_OK:` or `WEBMAT_SKIP:no-profile`, write the marker's `implemented_with` when it has one (`./.aitask-scripts/aitask_update.sh --batch <task_id> --implemented-with "<implemented_with>"`), run `./.aitask-scripts/aitask_archive.sh <task_id>` (handle an `ISSUE:` or `PARENT_ISSUE:` line as in the pending-gates finish below), then push and delete the branch as Step 7 does.

**Retry** runs the gates step again on the marker JSON the skill read from the branch at the start of the run, so it picks up a fix to the local profile file but not a marker fix pushed to the branch. To use a corrected marker, give the corrected file to the manual repair above.

### The archive script reports pending gates

`aitask_archive.sh` refuses to archive a task while any gate in its enforced gate set is pending. That set is `active_gates`, which the gates step writes; when that step wrote nothing (`WEBMAT_SKIP:no-profile`), it is the task's existing `active_gates`, or its `gates:` field when that tuple is missing or out of date. A gate is satisfied when its latest recorded result is `pass` or `skip`, with one exception: a human gate signed with [`ait gate pass`]({{< relref "/docs/commands/gates" >}}#ait-gate-pass) whose signature no longer matches the current code is still pending. A gate the profile filtered out of the enforced set never blocks archival. It prints `GATE_PENDING:<csv>` (the pending gates) and `GATE_BLOCKED:` and exits 2. The skill handles this before reading any success output: the task was not archived, and the skill lists the pending gates. A reviewer passes them, with `ait gate pass <task_id> <gate>` for a human gate or [`ait gates run <task_id>`]({{< relref "/docs/commands/gates" >}}#ait-gates-run) for machine gates, and the skill then tells you to re-run `/aitask-web-merge` to finish the archival ([Re-running after a stop](#re-running-after-a-stop) explains why that may not get there). The skill never passes a human gate itself. The merge and plan commits stay in place, and the task's `implemented_with` is already written.

After this stop the run may still push main and the task data and delete the remote branch. To finish by hand, whether or not the branch still exists: pass the gates, run `./.aitask-scripts/aitask_archive.sh <task_id>`, which archives the task and commits the archival to the task data, push `main` (`git push`) and the task data (`./ait git push`), and delete the remote branch if it is still there (`git push origin --delete <branch>`). When the archive script prints an `ISSUE:` or `PARENT_ISSUE:` line, update the linked issue with `ait issue-update <task_num>` (`--close` to close it), as the skill would have offered.

### Re-running after a stop

A re-run finds the stopped branch only while the remote branch exists and still carries its completion marker. When the branch is found, its code is already on local `main`: the merge in Step 3 reports `Already up to date`, and the commit that concludes it then has nothing to commit and fails. Nothing in the skill skips that commit, so the re-run can stop at Step 3 before it reaches the gates step or the archive. The dependable finish is the manual one: the repair path under **Abort this branch** above for a gates-step stop, and the manual finish under [The archive script reports pending gates](#the-archive-script-reports-pending-gates) for pending gates. Either way, keep the remote branch until the task is archived, then delete it.

When other branches are processed in the same run, their Step 7 push sends local main and the task data as a whole, so it also carries a stopped branch's merge and plan commits.

## Merge Strategy

The merge uses `--no-ff --no-commit` to stage changes without committing, then explicitly removes `.aitask-data-updated/` with `git rm -rf .aitask-data-updated/` before the final commit. This ensures:

- The merge commit on main is clean — no temporary metadata files
- The `.aitask-data-updated/` directory only existed on the web branch
- The commit message follows the standard `<issue_type>: <description> (t<task_id>)` format

## Plan File Handling

The plan file is stored on the web branch at `.aitask-data-updated/plan_t<task_id>.md`. During merge, this file is:

1. Read from the remote branch via `git show origin/<branch>:.aitask-data-updated/plan_t<task_id>.md`
2. Written to the correct aitask-data path:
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
