---
title: "Claims"
linkTitle: "Claims"
weight: 37
description: "ait claims command for seeing which running tasks intend to edit the same files"
depth: [intermediate]
---

## ait claims

When several agents work in one checkout, `git status` shows that a file changed but not which task changed it. A **file claim** records the files a task intends to edit. `ait claims` compares the claims of the tasks being worked on and reports files that two of them list.

Claims are advisory. They never stop an agent, block an edit or hold a file, and a result with no overlap does not mean a file is safe to edit. To keep two agents off the same task, aitasks uses [task locks]({{< relref "/docs/commands/lock" >}}).

You rarely write a claim yourself. The agent lists the files in the task's [plan]({{< relref "/docs/concepts/plans" >}}), and the workflow records, approves and removes the claim. The commands below are for looking at claims, and for scripts.

```bash
ait claims scan                     # Compare every task being worked on
ait claims show 42                  # What task 42 claims
ait claims path src/login.py        # Which tasks claim this file
ait claims add 42 src/session.py    # Add a file task 42 turned out to need
```

### The list in a plan

A claim comes from one section of the plan file. File names anywhere else in the plan are ignored.

```markdown
## Files to change

- `src/login.py`
- `src/session.py` (new)
- `tests/fixtures/login/`
```

- The heading is exactly `## Files to change`, and a plan has only one.
- Each bullet starts with one path in backticks, relative to the repository root.
- `(new)` marks a file that does not exist yet.
- A trailing `/` claims a directory and everything below it.
- A single `- none` bullet says that the task changes no files.
- Step checklists belong in another section. A bullet without a path makes the list unreadable, and the task then claims nothing.

### When a claim changes

- **You get a plan to review:** its files are recorded as proposed.
- **You approve the plan:** the files become approved.
- **The agent needs a file the plan does not list:** it adds the file as proposed and leaves the plan as it is.
- **You approve a plan and stop there:** the claim is kept, and the scan ignores it until the task is picked again.
- **The task is resumed:** the list is read again. An unchanged plan stays approved.
- **The task is aborted or archived:** the claim is removed.

Approval belongs to the text you approved. When the plan changes later, its files count as proposed until the plan is approved again. Two things do not count as a change: ticked checkboxes, and the notes the agent adds at the end of the plan during review and when it commits (`## Post-Review Changes` and `## Final Implementation Notes`).

### Commands

| Command | Description |
|---------|-------------|
| `ait claims scan` | Compare the claims of every task being worked on, and list changed files that no task claims |
| `ait claims show <id>` | Show one task's claim |
| `ait claims path <path>` | List the claims that cover a path |
| `ait claims add <id> <path>...` | Add files to a task's claim as proposed |
| `ait claims declare <id>` | Read the plan's list again. With `--approved`, also mark its files approved |
| `ait claims restamp <id>` | Read the list again and approve it only when a recorded approval covers the plan as it is now |
| `ait claims clear <id>` | Remove a task's claim |

`scan` gives each task one of three results:

- **overlap**: another task has an approved claim on a file this task also has approved.
- **clear**: the claims of this task and of every other task being worked on are approved, and none of them meet.
- **unknown**: anything else, such as a task without a list or one whose plan is not approved.

### What a scan cannot tell you

- Most results are `unknown` at first. A task without a claim reads `unknown`, and while it is being worked on, no other task can read `clear`.
- An incomplete list can still read `clear`. Say task 42's approved list has only `src/login.py` and task 57's has only `src/session.py`. If the agent on task 42 also edits `src/session.py` and does not add it, both tasks keep reading `clear` while they edit the same file. The scan cannot detect this.
- A claim shows what a task intends to edit, not what it has edited. [`ait who-edits`]({{< relref "/docs/commands/who-edits" >}}) shows which agent sessions have been changing a file, if you turned its recording on.
- Nothing warns you about an overlap before an agent starts implementing. Run `ait claims scan` to look. For agents that are already running, [minimonitor]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-see-which-tasks-change-the-same-files) marks the ones whose tasks overlap.
- It covers the tasks worked on in this checkout and its worktrees. Claims made on another machine are not visible.
- It needs the task lock list. In a project without a git remote every task reads `unknown`.
- [`/aitask-pickrem`]({{< relref "/docs/skills/aitask-pickrem" >}}) and [`/aitask-pickweb`]({{< relref "/docs/skills/aitask-pickweb" >}}) have no plan approval step, so their tasks read `unknown`.

## Details

For scripts: every command prints one line per result and exits 0 whatever the claim says. Exit 2 means the command was misused, and exit 1 means the claim store refused or was busy (`CLAIMS_ERROR:<reason>`). In printed paths `%` and `|` are escaped.

| Command | Output |
|---------|--------|
| `declare <id>` | `DECLARED:<id>\|<state>\|<approved files>\|<proposed files>` |
| `declare <id> --approved --expect-plan-sha256 <hex>` | The same line. When the plan file no longer has that SHA-256, nothing is approved and `APPROVAL_SKIPPED:<id>\|plan_changed` follows |
| `add <id> <path>...` | `ADDED:<id>\|<path>` for each file |
| `restamp <id>` | `RESTAMPED:<id>\|approved\|<verdict>` or `RESTAMPED:<id>\|unverified\|<reason>` |
| `clear <id>` | `CLEARED:<id>\|removed` or `CLEARED:<id>\|absent` |
| `show <id>` | `CLAIM:<id>\|<state>\|<reason>`, then `ENTRY:<path>\|<approved or proposed>\|<plan or runtime>\|<time>` for each file |
| `path <path>` | `ROW:declared\|…` for each claim, `GAP:…` for a claim that cannot be read, or `PATH_EMPTY:` |
| `scan` | `TASK:`, `PAIR:<a>\|<b>\|<approved or proposed>\|<path>` and `UNCLAIMED:<path>` lines, then one `SCAN:` line. `UNCLAIMED_UNKNOWN:<reason>` replaces or follows the unclaimed files when their list cannot be complete |

A claim's state is `declared`, `partial` (a listed file does not exist and is not marked `(new)`), `malformed` (the list breaks a rule above), `absent` (no list), `stale` (the list changed since it was recorded) or `unreadable`. `declare` prints one of the first four.

`add` refuses to widen a file the plan lists into a directory (exit 2, `widens_plan_entry`). Change the plan and approve it again instead.

Claims are stored in the main checkout under `.aitask-gates/<id>/claims/`, which git ignores. A command run in a worktree reads and writes the same claims.
