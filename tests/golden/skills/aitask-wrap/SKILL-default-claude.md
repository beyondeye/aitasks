---
name: aitask-wrap-default
description: Wrap uncommitted changes into an aitask with retroactive documentation and traceability.
---

Retroactively wraps uncommitted changes into the aitasks framework. Analyzes the diff, creates a task file and plan file documenting the changes and probable intent, commits the code changes with proper format, and archives the task — all in one flow.

## Workflow

### Step 0: Detect Uncommitted Changes

Check for uncommitted changes (both staged and unstaged):

```bash
git status --porcelain
```

**If no output** (no changes at all):
- Display: "No uncommitted changes found. Nothing to wrap."
- Abort the workflow.

**If changes exist:**

Display a summary of changes:

```bash
git diff --stat
git diff --cached --stat
```

Show the user a brief overview: number of files changed, insertions, deletions.

### Step 0b: Select Files to Include

List all changed files (staged + unstaged + untracked):

```bash
git status --porcelain
```

Use `AskUserQuestion`:
- Question: "Which changes should be included in this wrap?"
- Header: "Files"
- Options:
  - "All changes" (description: "Include all modified, staged, and untracked files")
  - "Let me select" (description: "Choose specific files to include")

**If "Let me select":**

Present the file list using `AskUserQuestion` with `multiSelect: true`:
- Question: "Select files to include:"
- Header: "Select"
- Options: Each changed file as an option (group by status: staged, modified, untracked)

Note: If more than 4 files, use pagination (3 files per page + "Show more" option). Accumulate selections across pages.

Store the selected file list for use in subsequent steps.

**If "All changes":**
- Include everything shown by `git status --porcelain`

### Step 1: Analyze Changes

Read the full diff for included files:

```bash
git diff -- <file1> <file2> ...
git diff --cached -- <file1> <file2> ...
```

For untracked files, read their content directly.

**Analyze the changes to determine:**

1. **Factual summary**: What was changed (files, functions, behavior)
2. **Probable user intent**: Why these changes were likely made
3. **Suggested issue_type**: One of `feature`, `bug`, `enhancement`, `refactor`, `chore`, `documentation`, `performance`, `style`, `test` — based on the nature of changes. `manual_verification` is deliberately absent: a wrap always describes code changes that already exist, which is never what a human-checklist task holds
4. **Suggested task name**: A short, descriptive name suitable for a filename (lowercase, underscores, max 50 chars)
5. **Suggested labels**: Based on file paths and content (e.g., `ui`, `backend`, `tests`)
6. **Suggested priority**: `medium` by default, `high` if it looks like a critical fix
7. **Suggested effort**: Assess from diff size (`low` for <50 lines, `medium` for 50-200, `high` for 200+)

### Step 1b: Check for Recent Claude Plans

Check if there are recent Claude Code plan files that may be relevant to the current changes. These plans contain detailed context about intent and approach that can improve the wrap documentation.

1. **Scan for recent plans:**
   ```bash
   ls -t ~/.claude/plans/*.md 2>/dev/null | head -5
   ```

2. **Extract preview info** for each file:
   - Read the first ~20 lines to get the YAML frontmatter and title/heading
   - Extract the `Task:` field from frontmatter if present (shows which task it was for)
   - Extract the first `# ` heading as the plan title
   - Get the file modification time for display

3. **Filter out aitask-wrap plans** — skip any plan that has `Created by: aitask-wrap` in its frontmatter (these are retroactive plans from previous wrap operations, not useful as source context)

4. **If no candidate plans found** — skip silently, proceed to Step 2

5. **If candidates found** — use `AskUserQuestion` with `multiSelect: true`:
   - Question: "Found recent Claude Code plans. Select any that are relevant to the current changes (or skip):"
   - Header: "Plans"
   - Options (up to 3 most recent candidates + 1 skip):
     - Each plan: label = plan title or first heading (truncated), description = `Task: <task_field>` if present, otherwise file modification timestamp
     - "None — skip" (description: "Don't use any existing plan, analyze from scratch")

6. **If user selects one or more plans:**
   - Read the full content of each selected plan
   - Store them as `selected_plans` for use in subsequent steps
   - Display: "Plans loaded: \<title1\>, \<title2\>, ..."

7. **If only "None — skip" selected (or no plans selected):** proceed normally (no plan context)

**Integration with other steps:**
- **Step 1 (Analyze Changes):** When `selected_plans` is available, use the plan content(s) to enhance the analysis — especially the "Probable user intent" field. The plans explain _why_ the changes were made, so use them to produce a more accurate analysis.
- **Step 2 (Present Analysis):** When plans were selected, add a `**Source plans:**` line to the display showing the plan title(s) and filenames.
- **Step 4b (Create Plan File):** When plans were selected, change the frontmatter `Created by` to `aitask-wrap (retroactive documentation, based on Claude plan(s))`, add a `Source plans:` frontmatter field listing the filenames, and replace the "Probable User Intent" section with a "Plan Context" section that incorporates the original plan content(s) (condensed/reformatted as needed).

### Step 2: Present Analysis and Confirm

Display the analysis in a structured format:

```
## Wrap Analysis

**Task name:** <suggested_name>
**Issue type:** <suggested_type>
**Priority:** <suggested_priority> | **Effort:** <suggested_effort>
**Labels:** <suggested_labels>

**Task summary:**
<1-3 sentence summary for the task file>

**Plan summary:**
<detailed description of changes and probable intent for the plan file>

**Files to commit:**
<list of files>

**Commit message:** <type>: <description> (tN)
```

Use `AskUserQuestion`:
- Question: "Does this analysis look correct?"
- Header: "Confirm"
- Options:
  - "Looks good" (description: "Proceed with these values")
  - "Adjust task name or metadata" (description: "Change name, type, priority, effort, or labels")
  - "Adjust descriptions" (description: "Edit the task summary or plan content")

**If "Adjust task name or metadata":**

Use `AskUserQuestion` to ask which field to change:
- Question: "What would you like to adjust?"
- Header: "Adjust"
- Options:
  - "Task name" (description: "Change the suggested task name")
  - "Issue type" (description: "Change the issue type classification")
  - "Priority/Effort" (description: "Change priority or effort level")
  - "Labels" (description: "Change the suggested labels")

For each selection, use `AskUserQuestion` with appropriate options or free text input. After adjustment, return to the beginning of Step 2 to re-display.

**If "Adjust descriptions":**

Use `AskUserQuestion`:
- Question: "What would you like to adjust?"
- Header: "Adjust"
- Options:
  - "Task summary" (description: "Edit the brief task description")
  - "Plan content" (description: "Edit the detailed plan/intent description")
  - "Both" (description: "Edit both task summary and plan content")

For each, ask the user for the replacement text via free text input (use "Other" option). After adjustment, return to the beginning of Step 2 to re-display.

### Step 3: Final Confirmation

Display a complete summary of everything that will happen:

```
## Ready to Execute

1. Create task: t<N>_<name>.md (priority: <p>, effort: <e>, type: <type>)
2. Create plan: aiplans/p<N>_<name>.md
3. Commit code: "<type>: <description> (tN)"
4. Archive task and plan

Files to be committed:
<file list>
```

Use `AskUserQuestion`:
- Question: "Ready to commit and wrap these changes?"
- Header: "Execute"
- Options:
  - "Yes, proceed" (description: "Create task, commit changes, and archive")
  - "Go back" (description: "Return to adjust analysis")
  - "Abort" (description: "Cancel — no changes will be made")

**If "Go back":** Return to Step 2.
**If "Abort":** Display "Wrap cancelled. No changes were made." and end.
**If "Yes, proceed":** Continue to Step 4.

### Step 4: Execute

All steps execute sequentially without further user prompts.

#### 4a: Create Task File

Execute the **Batch Task Creation Procedure** (see `.claude/skills/task-workflow/task-creation-batch.md`) with:
- mode: `parent`
- name: `"<task_name>"`
- priority: `<priority>`
- effort: `<effort>`
- issue_type: `<issue_type>`
- labels: `"<labels>"`
- description: `<task summary content>`

**Parse output** to extract the created task filename and ID:
```bash
./ait git log -1 --name-only --pretty=format:'' | grep '^aitasks/t'
```

Extract `<N>` from the filename `t<N>_<name>.md`.

**Record implementing agent:** Execute the **Agent Attribution Procedure** (see `.claude/skills/task-workflow/agent-attribution.md`) for task t\<N\> to record which code agent and model performed this wrap. Store the resulting `detected_agent_string` for use in Step 6 (Satisfaction Feedback).

#### 4b: Create Plan File

Write the plan file to `aiplans/p<N>_<name>.md`:

```markdown
---
Task: t<N>_<name>.md
Created by: aitask-wrap (retroactive documentation)
---

## Summary

<factual summary of what was changed>

## Files Modified

<per-file descriptions of changes>

## Probable User Intent

<analysis of why these changes were likely made>

## Final Implementation Notes

- **Actual work done:** <summary of the implemented changes>
- **Deviations from plan:** N/A (retroactive wrap — no prior plan existed)
- **Issues encountered:** N/A (changes were already made before wrapping)
- **Key decisions:** <any notable technical decisions visible in the diff>
```

#### 4c: Stage and Commit Code Changes

Commit the code changes and plan file separately (code lives on main, plan lives on the task data branch):

```bash
git add -- <selected_files_git_does_not_track_yet>    # skip if all are tracked
# First execute the Contributor Attribution Procedure and the
# Code-Agent Commit Attribution Procedure from .claude/skills/task-workflow/code-agent-commit-attribution.md,
# then compose one final commit message.
git commit -F - -- <selected_files> <<'EOF'
<issue_type>: <description> (t<N>)

<optional Based on PR block and contributor trailer>
<optional code-agent trailer>
EOF
git show --stat <sha>    # <sha> from the commit's "[<branch> <sha>]" line — not HEAD
./.aitask-scripts/aitask_task_commit.sh -m "ait: Add plan p<N> for wrapped task" aiplans/p<N>_<name>.md
```

Where `<description>` is a concise commit message derived from the task summary.

Both commits name their paths, for the same reason on two different branches.
The plan file goes through `./.aitask-scripts/aitask_task_commit.sh` — a bare
`./ait git commit` would take the whole shared `.aitask-data` index.
`aiplans/p<N>_<name>.md` is **required**; parse the output per the **outcome
contract** in `.claude/skills/ait-git/SKILL.md`. The code commit above it is on
`main`, which every session in this checkout shares the same way: it names
`<selected_files>` after `--` (never run it with that list empty — nothing after
`--` takes the whole index), stages only files git does not track yet, and takes
its message on stdin (`-F -`) so the pathspec stays on the command line (see
"Never instruct a bare `git commit` on `main`" in
`aidocs/framework/skill_authoring_conventions.md`).

**Important:** The code commit message MUST use the `<issue_type>: <description> (t<N>)` format on the subject line. If contributor or code-agent attribution exists, append those blocks in the same commit message. If code-agent attribution fails, continue with the contributor-only or plain commit message.

#### 4d: Archive Task

```bash
./.aitask-scripts/aitask_archive.sh <N>
```

Parse the script output and handle structured lines:
- `ISSUE:<task_num>:<issue_url>` — unlikely for wrap (no linked issue), but handle per task-workflow Issue Update Procedure (see `.claude/skills/task-workflow/issue-update.md`) if present
- `COMMITTED:<hash>` — archival commit was created
- Other lines — display as informational

#### 4e: Push

Publish the **task-data ref only**. Never run a bare `git push`: `main` is shared
by every session in this checkout, so it would publish their local commits too.
Never run `./ait git push` here either: it has no data-only mode, so in a
project that keeps its task data on `main` it is a plain push of `main`.
`publish-data --data-only` re-checks the framework's own worktree and branch at
push time, and refuses rather than fall back to a code branch.

```bash
code_top=$(git rev-parse --show-toplevel) || code_top=""
data_top=$(./ait git rev-parse --show-toplevel) || data_top=""
if [ -z "$code_top" ] || [ -z "$data_top" ]; then
  echo "PUSH_SKIPPED:layout_unknown"
elif [ "$code_top" != "$data_top" ]; then
  ./.aitask-scripts/aitask_web_merge.sh publish-data --data-only
else
  echo "PUSH_SKIPPED:no_separate_task_data_branch"
fi
```

`./ait git` passes straight through to plain git when the task data lives on
the code branch (legacy mode), so two successful lookups that return the same
toplevel mean there is no separate task-data branch. `publish-data` is never
called then: in that layout it would publish `main` itself. A lookup that fails
says nothing about the layout, so it is reported as unknown. `--data-only`
makes the publisher check the layout again at push time and refuse, with nothing
pushed, unless the task data is this repository's own `aitask-data` worktree
with `aitask-data` checked out and an `aitask-data` upstream. So a worktree that
is gone or changed by then is never published as a code branch. Parse the one line:

- `PUBLISHED_DATA:<remote>|<branch>|<sha>` — the task data was pushed.
- `PUBLISH_DATA_REFUSED:<reason>` — refused **before any push attempt**; nothing
  was sent. Report the reason.
- `PUBLISH_DATA_FAILED:<rc>:…` — **the push failed and publication is
  unconfirmed**: with several push URLs, one endpoint may have been updated
  before another failed. Show git's output; never report this as "not pushed".
- `PUSH_SKIPPED:no_separate_task_data_branch` — nothing was pushed. The task
  data lives on the code branch, so the archive commit is there too, and
  publishing it is the user's call, together with the code commit.
- `PUSH_SKIPPED:layout_unknown` — nothing was pushed: a toplevel lookup failed,
  so it is not known where the task data lives. Say that, and make no claim
  about which branch holds the archive commit.

The code commit from 4c is never pushed by this skill — it stays local.

### Step 5: Summary

Display the final summary:

```
## Wrap Complete

- Task: t<N>_<name>.md (archived)
- Plan: aiplans/archived/p<N>_<name>.md
- Code commit: <hash> — <issue_type>: <description> (t<N>)
- Archive commit: <hash>
- Task data: <pushed to <remote>/<branch> | not pushed (refused: <reason>) | push failed, publication unconfirmed (<rc>) | not pushed (no separate task-data branch) | not pushed (task-data layout unknown)>
- Code commit: local — push it when ready
```

### Step 6: Satisfaction Feedback

Execute the **Satisfaction Feedback Procedure** (see `.claude/skills/task-workflow/satisfaction-feedback.md`) with `skill_name` = `"wrap"` and `detected_agent_string` from Step 4a.

## Edge Cases

### No Uncommitted Changes
If `git status --porcelain` returns empty, abort immediately with a clear message.

### Very Large Diffs
If the diff exceeds ~2000 lines, truncate for analysis but still include all files in the commit. Display a warning: "Large diff detected — analysis may not capture all details. Please review the generated descriptions carefully."

### Untracked Files
Untracked files shown by `git status --porcelain` (lines starting with `??`) should be included in the file selection. Read their content directly (not via `git diff`) for analysis.

### Mixed Staged and Unstaged Changes
Both are included. `git diff` shows unstaged, `git diff --cached` shows staged. Both are analyzed and committed together.

### Task Creation Fails
If `aitask_create.sh --batch --commit` fails (e.g., no network for atomic counter), display the error and abort. No code changes will have been committed at this point.

### Archive Fails
If `aitask_archive.sh` fails, display the error. The task and code commit will still exist — the user can archive manually later with `./.aitask-scripts/aitask_archive.sh <N>`.

## Notes

- This skill is self-contained — no handoff to task-workflow since the work is already complete
- The plan file uses "Final Implementation Notes" format because implementation already happened before wrapping
- Only source code commits use the `<issue_type>: <description> (tN)` format. The task creation commit (from aitask_create.sh) and archive commit (from aitask_archive.sh) use the `ait:` prefix automatically
- Labels are read from `aitasks/metadata/labels.txt` for suggestions; new labels can be used freely
