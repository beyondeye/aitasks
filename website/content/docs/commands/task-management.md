---
title: "Task Management"
linkTitle: "Task Management"
weight: 20
description: "ait create, ait ls, and ait update commands"
depth: [intermediate]
---

## ait create

Create new task files with YAML frontmatter metadata. Supports standalone and parent/child task hierarchies. It is typically started from inside a TUI such as the [board]({{< relref "/docs/tuis/board" >}}) or the brainstorm TUI.

**Interactive mode** (default — requires fzf):

0. **Draft management** — If drafts exist in `aitasks/new/`, a menu appears: select a draft to continue editing, finalize (assign real ID and commit), or delete — or create a new task
1. **Parent selection** — Choose "None - create standalone task" or select an existing task as parent from a fzf list of all tasks (shown with status/priority/effort metadata)
2. **Priority** — Select via fzf: high, medium-high, medium, medium-low, low
3. **Effort** — Select via fzf: low, medium, high
4. **Issue type** — Select via fzf from `aitasks/metadata/task_types.txt` (bug, chore, documentation, enhancement, feature, manual_verification, performance, refactor, style, test)
5. **Status** — Select via fzf: Ready, Editing, Implementing, Postponed
6. **Labels** — Iterative loop: pick from existing labels in `aitasks/metadata/labels.txt`, add a new label (auto-sanitized to lowercase alphanumeric + hyphens/underscores; words YAML would read as something other than text, such as `yes`, `on`, `null`, `010` or a date like `2026-11-05`, are rejected), or finish. New labels are persisted to the labels file for future use
7. **Dependencies** — fzf multi-select from all open tasks. For child tasks, sibling tasks appear at the top of the list. Select "None" or press Enter with nothing selected to skip
8. **Sibling dependency** (child tasks only, when child number > 1) — Prompted whether to depend on the previous sibling (e.g., t10_1). Defaults to suggesting "Yes"
9. **Task name** — Free text entry, auto-sanitized: lowercase, spaces to underscores, special chars removed, max 60 characters. Preview shows `draft_*_<name>.md` (real ID is assigned during finalization)
10. **Description** — Iterative loop: enter text blocks, optionally add file references (fzf file walker with preview of first 50 lines, can also remove previously added references), then choose "Add more description" or "Done - create task"
11. **Post-creation** — Choose: "Finalize now" (claim real ID and commit), "Show draft", "Open in editor" ($EDITOR), or "Save as draft" (finalize later via `ait create` or `--batch --finalize`)

**Batch mode** (for automation and scripting):

```bash
# Creates draft in aitasks/new/ (no network needed)
ait create --batch --name "fix_login_bug" --desc "Fix the login issue"

# Auto-finalize: claim real ID and commit immediately (requires network)
ait create --batch --name "add_feature" --desc "New feature" --commit

# Finalize a specific draft
ait create --batch --finalize draft_20260213_1423_fix_login.md

# Finalize all pending drafts
ait create --batch --finalize-all

# Child task (auto-finalized with --commit)
ait create --batch --parent 10 --name "subtask" --desc "First subtask" --commit

# Read description from stdin
echo "Long description" | ait create --batch --name "my_task" --desc-file -
```

| Option | Description |
|--------|-------------|
| `--batch` | Enable batch mode (non-interactive) |
| `--name, -n NAME` | Task name (required, auto-sanitized) |
| `--desc, -d DESC` | Task description text |
| `--desc-file FILE` | Read description from file (use `-` for stdin) |
| `--priority, -p LEVEL` | high, medium-high, medium, medium-low, low (default: medium) |
| `--effort, -e LEVEL` | low, medium, high (default: medium) |
| `--type, -t TYPE` | Issue type from task_types.txt (default: feature) |
| `--status, -s STATUS` | Ready, Editing, Implementing, Postponed (default: Ready) |
| `--labels, -l LABELS` | Comma-separated labels |
| `--deps DEPS` | Comma-separated dependency task numbers |
| `--verifies IDS` | Comma-separated task IDs this task verifies (usually a `manual_verification` task, but any issue type may carry it) |
| `--also-blocks-dependents GATES` | Comma-separated gates that must also pass before this task's dependents unblock, beyond the registry defaults. Writes [`also_blocks_dependents`]({{< relref "/docs/development/task-format" >}}) |
| `--file-ref REF` | Add a file reference (`path`, `path:N`, `path:N-M`, or `path:N-M^N-M` for several ranges on one path; repeatable). Syntax: [`file_references`]({{< relref "/docs/development/task-format" >}}#frontmatter-fields) |
| `--auto-merge` | Fold pending tasks that already reference the same files into the new task (see [Folding tasks that reference the same files](#folding-tasks-that-reference-the-same-files)) |
| `--no-auto-merge` | List pending tasks that already reference the same files as a warning, and fold nothing (the default) |
| `--parent, -P NUM` | Create as child of parent task number |
| `--no-sibling-dep` | Don't auto-add dependency on previous sibling |
| `--anchor ID` | Put the task in the [topic]({{< relref "/docs/concepts/topic-anchoring" >}}) rooted at task `ID` (writes `anchor`). Accepts `130`, `t130` or a child id such as `130_2`, stored without the `t` prefix; the task must exist, and an archived task is a valid root. Mutually exclusive with `--followup-of`; rejected with `--parent`, because a child derives its topic from its parent (re-anchor it after creation with `ait update --anchor`) |
| `--followup-of ID` | Put the task in the topic of source task `ID`, flattened to the root: the new task follows the source's `anchor` (or, for an anchorless child such as `130_2`, its parent `130`) through to the topic root, so an anchor left stale by a later re-anchor is never copied; a source that is not a child and has no anchor is its own root. A follow-up of an anchored follow-up therefore points at the same root. The source must exist. Mutually exclusive with `--anchor`; rejected with `--parent` |
| `--assigned-to, -a EMAIL` | Assignee email |
| `--issue URL` | Linked issue tracker URL |
| `--pull-request URL` | Linked pull request URL |
| `--contributor NAME` | External contributor name for `Co-Authored-By` |
| `--contributor-email EMAIL` | External contributor email |
| `--commit` | Claim real ID and commit to git immediately (auto-finalize) |
| `--finalize FILE` | Finalize a specific draft from `aitasks/new/` (claim ID, move to `aitasks/`, commit) |
| `--finalize-all` | Finalize all pending drafts in `aitasks/new/` |
| `--silent` | Output only filename (for scripting) |

**Key features:**
- Tasks are created as **drafts** in `aitasks/new/` by default (no network required). Finalization claims a globally unique ID from an atomic counter on the `aitask-ids` git branch
- Drafts use timestamp-based filenames (`draft_YYYYMMDD_HHMM_<name>.md`) and are local-only (gitignored)
- Child task IDs are assigned via local scan (safe because the parent's unique ID acts as a namespace)
- Atomic counter fallback: in interactive mode, warns and asks for consent to use local scan; in batch mode, fails hard if counter is unavailable
- Child tasks stored in `aitasks/t<parent>/` with naming `t<parent>_<child>_<name>.md`
- Updates parent's `children_to_implement` list when creating child tasks
- Name sanitization: lowercase, underscores, no special characters, max 60 chars
- Duplicate ID detection: `ait ls` warns if duplicate task IDs are found; `ait update` fails with a suggestion to run `ait setup`

### Folding tasks that reference the same files

When a task with file references is committed, `ait create` looks for pending
tasks (status `Ready` or `Editing`) whose `file_references` name any of the
same files. This runs for `--batch --commit`, for a finalized draft and for the
interactive flow's "Finalize now"; a draft saved without finalizing is not
checked. Only the path counts, so
`lib/auth.py:42-68` matches a task that references `lib/auth.py:300` or the
whole file. If the commit itself fails, no search runs.

By default the matching tasks are listed as a warning and nothing is folded. In
the interactive flow, run in a terminal without `--auto-merge`, you are first
asked whether to fold them into the new task, in a picker headed
`Fold N matching task(s) into t<id>`; answering No gives the same warning. With `--auto-merge`, or after a Yes, they are folded into the new
task: their descriptions are merged into its body, each one becomes `Folded`
with `folded_into` set to the new task, and the result is committed. A matching
task that has child tasks is skipped with a warning, because a parent with
children cannot be folded.

At fold time the new task's `file_references` gains every entry the folded
tasks held (including entries those tasks had absorbed from tasks folded into them), copied as exact strings with duplicates removed and no range
arithmetic: its own entries stay first, in their order.

### Cross-repo options

These options link a task to another project, named by its logical name. The workflow they serve is [Cross-Project Dependencies]({{< relref "/docs/workflows/cross_project_dependencies" >}}).

| Option | Description |
|--------|-------------|
| `--xdeprepo NAME` | The one linked project this task coordinates with (writes `xdeprepo`). It must resolve, through a running tmux session, the registry or an `AITASKS_PROJECT_<name>` variable ([Name resolution]({{< relref "/docs/commands/projects" >}}#name-resolution)): a name that does not resolve, or resolves to a stale path, is refused and no task is created. On its own it records the intent to coordinate, which opts the task into [paired cross-repo planning]({{< relref "/docs/workflows/cross_project_dependencies" >}}#planning-paired-work-across-two-repos) |
| `--xdeps IDS` | Comma-separated task IDs in that project, in its own numbering (`42`, `16_2`). Requires `--xdeprepo`, because the IDs mean nothing without the project they belong to. Each ID must exist in that project, in any status, or no task is created |
| `--project NAME` | Create the task in the linked project `NAME` instead of this one: that project's own `ait create` runs there, with every other option. Requires `--batch`. `--parent` then names a parent in that project. With `--silent`, the printed path is absolute, so it can be used from this project |

Batch mode checks `--xdeprepo` and `--xdeps` before anything is written, for a draft as well as with `--commit`. The interactive flow adds a cross-repo project step after **Dependencies**. It offers only registered projects that resolve, other than this one, and is skipped when there are none. Choosing a project writes `xdeprepo` and adds two entries to the description's reference menu, for an archived task or a file of that project; the interactive flow never sets `xdeps`.

---

## ait ls

List and filter tasks sorted by priority, effort, and blocked status.

```bash
ait ls -v 15                    # Top 15 tasks, verbose
ait ls -v -l ui,backend 10     # Filter by labels
ait ls -v -s all --tree 99     # Tree view, all statuses
ait ls -v --children 10 99     # List children of task t10
ait ls -v --no-followup-kind 15 # Genuine new work only (no auto-spawned follow-ups)
ait ls --plan-approved 15       # Tasks with an approved plan awaiting implementation
ait ls --boardcol now 15        # Tasks in the board's "now" column
```

| Option | Description |
|--------|-------------|
| `[NUMBER]` | Limit output to top N tasks |
| `-v` | Verbose: show status, priority, effort, issue type, follow-up kind, deferred-plan marker, assigned, issue |
| `-s, --status STATUS` | Filter by status: Ready (default), Editing, Implementing, Postponed, Done, all |
| `-l, --labels LABELS` | Filter by labels (comma-separated, matches any) |
| `--type TYPE` | Filter by issue type. A task with no `issue_type:` field counts as `feature` |
| `--boardcol COL` | Filter by [board]({{< relref "/docs/tuis/board/reference" >}}) column id, exactly as the board groups tasks. Validated against the project's configured columns (plus `unordered`); an unknown id is rejected |
| `--followup-kind KIND` | Filter to auto-spawned follow-ups of one kind (e.g. `risk_mitigation`) |
| `--no-followup-kind` | Only tasks that are *not* auto-spawned follow-ups. Mutually exclusive with `--followup-kind` |
| `--plan-approved` | Only tasks carrying [`plan_approved_at`]({{< relref "/docs/development/task-format" >}}) — an approved plan whose implementation was deliberately deferred, ready to be picked up without re-planning |
| `--no-plan-approved` | Only tasks *without* that marker. Mutually exclusive with `--plan-approved` |
| `-c, --children PARENT` | List only children of specified parent task number |
| `--all-levels` | Show all tasks including children (flat list) |
| `--tree` | Hierarchical tree view with children indented under parents |

**Sort order** (unblocked tasks first, then): priority (high > medium-high > medium > medium-low > low) → effort (low > medium > high). Issue type, follow-up kind and the deferred-plan marker are shown in `-v` output but are not sort dimensions.

**Deferred approved plans.** A task stopped at the planning checkpoint with "Approve and stop here" keeps its plan and returns to `Ready`, so it otherwise looks untouched. `-v` renders it as `Plan: approved <YYYY-MM-DD HH:MM>`; the plain listing stays filename-only, so `--plan-approved` is how you find these without `-v`. The marker is cleared as soon as it stops being true — implementation starts, the plan is replanned or aborted, the task is decomposed into children, or a remote-drift stop requires re-verification. The board surfaces the same state as a `· Planned` card qualifier and a dedicated In-Flight lane — see [In-Flight Lanes and Workflow Phases]({{< relref "/docs/tuis/board/reference" >}}#in-flight-lanes-and-workflow-phases).

**Board column.** `--boardcol` answers "what is in this column?" from the CLI, resolving each task's column through the same rule the board renders with — so its result matches a board lane exactly, including a project whose columns have been renamed.

`--boardcol unordered` selects the *Unsorted / Inbox* lane, which is **two** on-disk states: tasks with no `boardcol` field at all, **and** tasks explicitly moved there, which `ait board` and `ait update --boardcol unordered` both record as `boardcol: unordered`. Both are one lane on the board, so both match here.

An unknown column id is **rejected**, naming the configured ids. That matters because the alternative — returning zero rows — is indistinguishable from "that column is empty", which is exactly what a typo or a renamed column would produce.

**Follow-up kind** marks a task as auto-spawned by the workflow rather than as new work. `-v` shows it as a `Follow-up: <kind>` field, present only when the task carries one — its absence means genuine new work. `--followup-kind` and `--type` both reject an unrecognised value rather than silently matching nothing.

**View modes:**
- **Normal** (default) — Parent tasks only. Parents with pending children show "Has children" status
- **Children** (`--children N`) — Only child tasks of parent N
- **All levels** (`--all-levels`) — Flat list of all parents and children
- **Tree** (`--tree`) — Parents with children indented using `└─` prefix

**Unnumbered task files.** A listing candidate whose name carries no task id — `t_something.md`, where a number should follow the `t` — is **skipped**, and a warning naming the path is written to stderr. A listing row has to be addressable: everything downstream of `ait ls` maps a row back to a task id, and a row with no id yields an empty one, which then asks about a task that cannot exist. Skipping it silently would be no better, because the file is usually a real task nobody can reach, so the warning is what makes the defect visible. Rename the file to the [naming convention]({{< relref "/docs/development/task-format" >}}) to bring it back into the listing.

This covers the files `ait ls` actually looks at — those matching `t<...>_<...>.md`. A name further from the convention, such as `tbroken.md`, is not a listing candidate in the first place: it is absent from the listing with no warning, because nothing ever visits it. Neither shape is reachable through `ait create`, which always assigns an id.

**Metadata format:** Supports both YAML frontmatter (primary) and legacy single-line format (`--- priority:high effort:low depends:1,4`).

### Listing another project's tasks

`--project NAME` lists the tasks of the linked project `NAME`: the name is resolved as described under [Name resolution]({{< relref "/docs/commands/projects" >}}#name-resolution), and that project's own `ait ls` runs there with the other options. A name that does not resolve, or resolves to a stale path, stops it with an error that names the fix (`ait projects add`).

```bash
ait ls --project backend -v 15
```

### Cross-repo dependencies in the listing

A task with cross-repo dependencies (`xdeprepo` and `xdeps`) stays blocked until every listed task in that project is `Done`. A project that does not resolve, or a task that does not exist there, blocks it too. Such a task stays in the listing and sorts with the other blocked tasks, after the unblocked ones. With `-v`, its status names what blocks it, and marks a linked task as unreachable when its status could not be read. The exact status text is under [Details](#details).

---

## ait update

Update task metadata fields interactively or in batch mode. Supports parent and child tasks.

**Interactive mode** (default — requires fzf):

1. **Task selection** — If no task number argument given, select from fzf list of all tasks (shown with metadata). Can also pass task number directly: `ait update 25`
2. **Field selection loop** — fzf menu showing all editable fields with current values:
   - `priority [current: medium]`
   - `effort [current: low]`
   - `status [current: Ready]`
   - `issue_type [current: feature]`
   - `dependencies [current: None]`
   - `labels [current: ui,backend]`
   - `description [edit in editor]`
   - `rename [change filename]`
   - `Done - save changes`
   - `Exit - discard changes`
3. **Per-field editing:**
   - **priority/effort/status/issue_type** — fzf selection from valid values
   - **dependencies** — fzf multi-select from all tasks (excluding current), with "Clear all dependencies" option
   - **labels** — Iterative fzf loop: select existing label, add new label (sanitized), clear all, or done
   - **description** — Shows current text, then offers "Open in editor" ($EDITOR with GUI editor support for VS Code, Sublime, etc.) or "Skip". The task's notes, gate runs and folded history are not shown or edited here; they are kept as they are on disk
   - **rename** — Text entry for new name (sanitized), displays preview of new filename
4. **Save** — Select "Done" to write changes. "Exit" discards all changes. The save re-reads the task first, so notes, gate runs and other changes made while the menu was open are kept. If a field you edited was also changed on disk to a different value meanwhile, the save is refused and nothing is written. Whenever a save is refused after you edited the description, your edited text is kept in a temporary file whose path the refusal prints
5. **Git commit** — Prompted Y/n to commit

**Batch mode** (for automation):

```bash
ait update --batch 25 --priority high --status Implementing
ait update --batch 25 --add-label "urgent" --remove-label "low-priority"
ait update --batch 25 --name "new_task_name" --commit
ait update --batch 10_1 --status Done           # Update child task
ait update --batch 10 --remove-child t10_1      # Remove child from parent
```

| Option | Description |
|--------|-------------|
| `--batch` | Enable batch mode |
| `--priority, -p LEVEL` | high, medium-high, medium, medium-low, low |
| `--priority-reasons KINDS` | Why the task has its priority, comma-separated, replacing all (`""` clears): `edge_case`, `blocks_in_flight`, `correctness_risk`, `cleanup`, `user_facing`, `enables_planned`, `current_focus`, `out_of_focus` |
| `--priority-explanation TEXT` | The reasons in one line of text, at most 500 characters, an emoji counting as two (`""` clears) |
| `--priority-verified-at TS` | When you confirmed this priority: `now` or `YYYY-MM-DD HH:MM` (`""` clears). A call that changes the priority, its reasons or its explanation without this option removes the date. A changed priority also removes the old reasons and explanation, unless the same call sets new ones |
| `--effort, -e LEVEL` | low, medium, high |
| `--status, -s STATUS` | Ready, Editing, Implementing, Postponed, Done |
| `--type TYPE` | Issue type from task_types.txt |
| `--deps DEPS` | Dependencies (comma-separated, replaces all) |
| `--labels, -l LABELS` | Labels (comma-separated, replaces all) |
| `--add-label LABEL` | Add a single label (repeatable) |
| `--remove-label LABEL` | Remove a single label (repeatable) |
| `--description, -d DESC` | Replace description text. The task's `## Inbox` notes and `## Gate Runs` records are kept as they are on disk. A section runs to the next `##` heading, so if the text has lines after one of those sections that the task file does not hold, the update is refused and nothing is written: put those lines above the sections, or use `--replace-ledgers` |
| `--desc-file FILE` | Read description from file (use `-` for stdin). Notes and gate runs are kept the same way |
| `--replace-ledgers` | With `--description` or `--desc-file`: write the text as given, notes and gate runs included, instead of keeping the ones on disk. Trailing blank lines of a `--desc-file` input are dropped. An empty text is refused |
| `--name, -n NAME` | Rename task (changes filename) |
| `--assigned-to, -a EMAIL` | Assignee email (use `""` to clear) |
| `--issue URL` | Issue tracker URL (use `""` to clear) |
| `--add-child CHILD_ID` | Add child to `children_to_implement` |
| `--remove-child CHILD_ID` | Remove child from `children_to_implement` |
| `--children CHILDREN` | Set all children (replaces list) |
| `--verifies IDS` | Set `verifies` list (comma-separated task IDs, replaces all) |
| `--add-verifies ID` | Add one verified task ID (repeatable) |
| `--remove-verifies ID` | Remove one verified task ID (repeatable) |
| `--also-blocks-dependents GATES` | Set the extra dependent-unblocking gates (comma-separated, replaces all; use `""` to clear) |
| `--file-ref REF` | Add a file reference (`path`, `path:N`, `path:N-M`, or `path:N-M^N-M`; repeatable) |
| `--remove-file-ref REF` | Remove a file reference (exact-string match; repeatable) |
| `--boardcol COL` | Board column ID. Validated against the project's configured columns (plus `unordered`); an unknown id is rejected. Use `""` to clear |
| `--boardidx IDX` | Board sort index |
| `--anchor ID` | Move the task to the [topic]({{< relref "/docs/concepts/topic-anchoring" >}}) rooted at task `ID` (normalized and validated as for `ait create --anchor`). `""` clears the field: a standalone task becomes its own topic root again, while a child stays in its parent's topic (see [Topic Anchoring]({{< relref "/docs/development/task-format" >}}#topic-anchoring)) |
| `--pull-request URL` | Linked pull request URL (use `""` to clear) |
| `--contributor NAME` | External contributor name for `Co-Authored-By` (use `""` to clear) |
| `--contributor-email EMAIL` | External contributor email (use `""` to clear) |
| `--folded-tasks IDS` | Comma-separated task IDs merged into this task |
| `--folded-into NUM` | Primary task number this was merged into |
| `--implemented-with STRING` | Agent/model attribution (e.g., `claudecode/opus4_7_1m`) |
| `--commit` | Auto-commit to git |
| `--silent` | Output only filename |
| `--validate-only` | Run every check the update would run, including the checks on a parent it would rewrite, then exit without writing anything. A zero exit status means the same command without this option would be accepted |

**Key features:**
- Auto-updates `updated_at` timestamp on every write
- Child task format: use `10_1` or `t10_1` to target child tasks
- When a child task is set to Done, automatically removes it from parent's `children_to_implement` and warns when all children are complete
- An update waits while another write to the same task is in progress, such as a note, a gate record or another update. When it also rewrites the parent, it waits for the parent the same way. If a task stays busy for about 6 seconds, the update stops with an error and changes nothing
- Parent tasks cannot be set to Done while `children_to_implement` is non-empty
- A refused update changes nothing: not the task file, not its filename, and not `labels.txt` (a new label is only registered when the update is written)
- The update is refused when the frontmatter holds a key it could not keep when it saves the file, such as a quoted or escaped key name (`"priority": low`), a space before the colon, or a key-like line inside another field's multi-line quoted value. The error names the keys involved; rewrite them as plain `key: value` lines

### Updating a task in another project

`--project NAME` updates a task in the linked project `NAME`: the name is resolved as described under [Name resolution]({{< relref "/docs/commands/projects" >}}#name-resolution), and that project's own `ait update` makes the change, with every other option. It requires `--batch`. A name that does not resolve, or resolves to a stale path, stops it before anything is written.

```bash
# From frontend: point backend's task 42 at frontend's task 7
ait update --batch --project backend 42 --priority high --xdeps 7 --xdeprepo frontend
```

The `--xdeps` IDs are checked in the project `--xdeprepo` names, so in this example `frontend` must resolve too. Without `--xdeprepo`, `--xdeps` is accepted when the task already has an `xdeprepo`, and the IDs are checked in that project (the same holds for an update in this project).

Only administrative fields can be updated this way: `--priority`, `--effort`, `--labels`, `--add-label`, `--remove-label`, `--deps`, `--xdeps`, `--xdeprepo`, `--assigned-to`, `--boardcol`, `--boardidx`, and `--status` with `Ready`, `Editing` or `Postponed`, together with `--commit` and `--silent`. Any other option is refused before anything runs in the other project, with an error that names it and lists the accepted ones. Three refusals carry their own reason:

- `--name`: a rename changes a filename, and a parent's child list, in the other project;
- `--status Implementing` and `--status Done`: these go through that project's own `/aitask-pick`, where the lock and the plan are handled;
- `--status Folded`: folding needs both task bodies.

In the other project the update is also refused when the task is locked from a different host, or by a different user. Pick the task there to release the lock, or wait.

---

## Details

With `-v`, `ait ls` prints a blocked task's status as `Blocked (by <list>)`. The list holds the unmet local `depends` entries first, then the first unmet cross-repo dependency only, even when several are unmet, written `<project>#<id>`; entries are separated by a comma with no space, for example `Blocked (by 12,backend#42)`. A cross-repo entry is written `<project>#<id> (UNREACHABLE)`, for example `Blocked (by backend#42 (UNREACHABLE))`, when its status could not be read: the project does not resolve, the lookup failed, or the task does not exist there. A local entry that matches no task, or whose task file cannot be read, is written `<id> (UNRESOLVED)`. When the dependency scan cannot run, the list holds every local `depends` entry rather than only the unmet ones (or `depends:` when the field is a block list), and the status ends in ` [unverified]`. A task whose own file the scan cannot read (an I/O error, or bytes that are not valid UTF-8) is shown the same way, even when it declares no dependencies, and a warning on stderr names the file; the other tasks keep their real status. The list is `depends:` when `ait ls` cannot read the entries either. When the scanner ran but failed or returned incomplete output, a warning on stderr also names the failed scan; when the scanner script is missing or not executable, no warning is printed.

---

**Next:** [Board, Code Browser & Stats]({{< relref "/docs/commands/board-stats" >}})
