---
title: "How-To Guides"
linkTitle: "How-To Guides"
weight: 10
description: "Step-by-step guides for common board operations"
maturity: [stable]
depth: [intermediate]
---

### How to Organize Tasks into Columns

Each task card sits in one column, at a position you set from the keyboard.

1. Focus the task card with the arrow keys.
2. Press **Shift+Right** or **Shift+Left** to move the task to the bottom of the next or previous column. Collapsed columns are skipped.
3. Press **Shift+Up** or **Shift+Down** to swap the task with its neighbour in the column, or **Ctrl+Up** / **Ctrl+Down** to send it to the top or bottom.

A move usually rewrites only the moved task's file. When the stored positions of the two cards it moves between leave no room, **Shift+Up** / **Shift+Down** renumbers the whole column. How positions are stored is in [Board Data Fields]({{< relref "/docs/tuis/board/reference" >}}#board-data-fields). Child tasks move with their parent and cannot be moved or reordered on their own.

### How to Group Tasks in a Column

A **group** is a named cluster of tasks inside one column, for related work that does not need a column of its own. A task's group is its `boardgroup` field.

1. Add a task to a group: `ait update --batch 47 --boardgroup perf_work`. The group name, its slug, may use only lowercase letters, digits and `_`; any other slug is rejected.
2. Take it out again: `ait update --batch 47 --boardgroup ""`.
3. To collapse or expand a group, focus its header row with the arrow keys and press **x**. A collapsed group shows only its header, and the arrow keys move past it in one step.

A group with two or more members gets a header row such as `▾ perf work (3)`. A group with one member shows as a plain card and keeps its slug. During a [search or filter](#how-to-search-and-filter-tasks), a collapsed group's header adds a match count when only some of its members match. On a task card, **x** toggles the card's child tasks instead.

Which groups you collapse is saved in your local board settings, so it changes only your view. The header line, the slug rules and how a collapsed group follows column changes are in [Group Header Anatomy]({{< relref "/docs/tuis/board/reference" >}}#group-header-anatomy) and [Board Data Fields]({{< relref "/docs/tuis/board/reference" >}}#board-data-fields).

### How to Mark Tasks

Marking selects parent tasks for a [bulk move](#how-to-move-several-tasks-at-once).

1. In the All, Locked or Free view, focus a parent task card.
2. Press **Space** to mark it, and **Space** again to unmark it. A marked card shows `✓` at the start of its title row, an unmarked one `□`.
3. To unmark everything, open the command palette (**Ctrl+P**) and choose **Clear Selection**.

Marks stay through a search and through the Git (**g**) and Type (**t**) [add-ons](#how-to-filter-by-view-mode), so a marked card can be hidden from view. Switching to another [base view](#how-to-filter-by-view-mode) clears every mark, and so does a completed move. Child tasks move with their parent, so mark the parent. The glyphs, the messages and the other cases that clear marks are in [Marking and Moving Tasks]({{< relref "/docs/tuis/board/reference" >}}#marking-and-moving-tasks).

### How to Move Several Tasks at Once

1. Mark the tasks to move, or focus a card or a column's [placeholder]({{< relref "/docs/tuis/board/reference" >}}#column-management).
2. Press **m**.
3. When tasks are marked or a whole column is moving, a review dialog lists them. Press **Space** to untick a task that should stay, then **Enter**.
4. Pick the destination column.

With nothing marked, **m** moves the focused card alone. A column's placeholder is the `···` of a collapsed column, or the `(empty)` or `(hidden by filter)` line of a column with no visible cards. With a placeholder focused, **m** moves every task in that column, including tasks the active filter hides.

The tasks land at the bottom of the destination in the order you reviewed them. The board checks the whole selection before it writes anything: if a task has left the board since you marked it, nothing moves, and you press **r** and try again. Once the check passes, the tasks are saved one at a time, and a save that fails partway is not undone. Which columns the picker offers, and the messages, are in [Marking and Moving Tasks]({{< relref "/docs/tuis/board/reference" >}}#marking-and-moving-tasks).

### How to Customize Columns

{{< static-img src="imgs/aitasks_board_customize_column.svg" alt="Column edit dialog with title input and color palette" caption="The column edit dialog lets you set a title and choose a color" >}}

Columns are shared with the project: every column change is saved to `board_config.json` and committed.

1. Press **e** to open the column management dialog. It lists each column with its position, colour, ID and task count.
2. Choose what to do:
   - To add a column, press **Add**, enter a title, pick a colour, then press **Save**.
   - To edit one, focus it and press **Enter** (or **Edit**) to change its title or colour. The column keeps its ID.
   - To delete one, focus it, press **Delete** and confirm. Its tasks move to Unsorted / Inbox.
   - To reorder, focus a column and press **Shift+Up** or **Shift+Down**. On the board, **Ctrl+Right** / **Ctrl+Left** move the column of the focused card.
   - To merge columns, press **Merge**, check the source columns, pick the destination, then confirm. The tasks go to the bottom of the destination and the source columns are removed.
3. Press **Esc** to close the dialog.

When a merge does not finish, its message says whether to run it again. To collapse a column, focus any card in it and press **X** (Shift+X); press **X** on the collapsed column's placeholder to expand it. Collapsing changes only your own view. The In-Flight, By-Topic and By-Trail views show [lanes]({{< relref "/docs/tuis/board/reference" >}}#column-management) derived from task state, topics or a trail rather than the columns you configure. In those views **e**, **X** and **Ctrl+Left** / **Ctrl+Right** are unavailable; the command palette's **Add Column**, **Edit Column**, **Delete Column**, **Collapse Column** and **Expand Column** still act on your columns. The mouse and command palette routes, the column ID rules and the Unsorted / Inbox column are in [Column Management]({{< relref "/docs/tuis/board/reference" >}}#column-management); the merge messages are in [Merging columns]({{< relref "/docs/tuis/board/reference" >}}#merging-columns).

### How to Edit Task Metadata

{{< static-img src="imgs/aitasks_board_task_detail.svg" alt="Task detail dialog showing editable metadata fields" caption="The task detail dialog with cycleable priority, effort, status, and type fields" >}}

1. Focus a task card and press **Enter** to open the task detail dialog.
2. Move between fields with **Up** / **Down**.
3. On Priority, Effort, Status or Type, press **Left** / **Right** to cycle through the options, or click an option. The current option is shown in bold reverse text, between the `◀` and `▶` arrows.
   - **Priority:** low ↔ medium-low ↔ medium ↔ medium-high ↔ high. When the window is too narrow for all five, the row shows only the selected priority between `◀` and `▶`, followed by its position, such as `4/5`. As the window narrows further, the row hides the position first and then the `Priority:` label. Click an arrow or use **Left** / **Right** to change the priority.
   - **Effort:** low ↔ medium ↔ high
   - **Status:** Ready → Editing → Implementing → Postponed (cycles)
   - **Type:** Loaded from `aitasks/metadata/task_types.txt` (a new project starts with these: bug, chore, documentation, enhancement, feature, manual_verification, performance, refactor, style, test)
4. Press **Save Changes**. It is enabled once you have changed something.

The board reads the task file again just before it saves and writes only the fields you changed, so a change another session saved to other fields before that moment is kept. A task with status Done or Folded shows Priority, Effort, Status and Type as plain text, and **Pick**, **Brainstorm**, **Lock**, **Revert**, **Edit**, **Name** and **Delete/Archive** are disabled.

### How to Search and Filter Tasks

1. Press **Tab** to focus the search box, or click it.
2. Type your query. Cards that do not match are hidden as you type.
3. Press **Escape** to return to the board; the filter stays active.
4. Clear the search box to show all tasks again.

The search ignores case and matches the task's file name and every frontmatter value, so you can search by task number (`t47`), title words, labels, status or assigned person. A parent card stays visible when one of its child tasks matches, so you can expand it and reach the child; children that do not match stay hidden. The search combines with the view mode below: a task must pass both.

### How to Filter by View Mode

The View Selector at the top-left combines one base view with optional add-on filters, and highlights the active ones.

1. Choose a base view:
   - **a**: All tasks.
   - **l**: Locked: tasks being implemented or locked, with the parent and sibling cards of a busy child task.
   - **f**: Free: tasks neither implementing nor locked.
   - **i**: In-Flight: work already under way, grouped by what happens next.
   - **y**: By-Topic: one swimlane per [topic]({{< relref "/docs/concepts/topic-anchoring" >}}).
   - **z**: By-Trail: the members of one [implementation trail]({{< relref "/docs/concepts/implementation-trails" >}}), laid out as waves.
2. Optionally narrow it: **g** keeps tasks linked to an issue or pull request, **t** keeps the issue types you select.

The rule from [searching](#how-to-search-and-filter-tasks), that a parent stays visible when one of its children matches, applies to everything active at once: base view, add-ons and search. In the Free view, a parent that is itself implementing or locked therefore still appears above its free children. The selector's labels and each view's exact membership are in [View Filters]({{< relref "/docs/tuis/board/reference" >}}#view-filters).

**In-Flight view (`i`)** shows the tasks being implemented and the `Ready` tasks whose approved plan is waiting, in four lanes. **Planned** holds approved plans whose implementation has not started. **Needs your action** holds tasks waiting on you: a human [gate]({{< relref "/docs/concepts/gates" >}}) to sign off, a failed gate to decide on, or follow-up after implementation. **Agent can continue** holds tasks an agent can resume. **Blocked** holds tasks waiting on unresolved dependencies. Each card also carries a [workflow-phase chip]({{< relref "/docs/tuis/board/reference" >}}#the-five-workflow-phases), a line that says where the task is in the workflow.

On a focused card, **p** starts the normal pick flow, **g** resumes the task directly, and **s** / **f** sign off or fail a pending human gate (the board asks which one when several are pending). A task whose approved plan has not been started accepts only **p**, whether it sits in **Planned** or, with an unresolved dependency, in **Blocked**. See [In-Flight Lanes and Workflow Phases]({{< relref "/docs/tuis/board/reference" >}}#in-flight-lanes-and-workflow-phases) for the lane rules, the phases and how gate progress is counted.

**By-Trail view (`z`)** shows one [implementation trail]({{< relref "/docs/tuis/board/reference" >}}#by-trail), a stored, wave-structured plan for the order a group of tasks should be done in. Each wave is a column, and a pane underneath carries the trail's summary. The same view runs on its own as [`ait trails`]({{< relref "/docs/tuis/trails" >}}) (**j** then **i** from here).

1. Press **z**, then **s** to pick the trail. With no trails yet, create one first: focus a task in the All, Locked, Free or By-Topic view and press **T**, or run [`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}}) in your coding agent.
2. Read the summary pane: it says what should land next, and why. Press **v** to open it in a scrollable dialog when it is longer than the pane.
3. Press **Enter** on a card to read the reasoning for that member. Press **a** in that screen to reveal the whole trail document.
4. Keep the view current: **r** redraws from the task files, and **R** hands the trail to an agent to re-author it at the cheaper `lite` depth. To get a full analysis back, run the [trail skill]({{< relref "/docs/skills/aitask-trail" >}}) with `--deep` yourself. The other refresh keys, and what each one costs, are in [By-Trail]({{< relref "/docs/tuis/board/reference" >}}#by-trail).
5. Move the work onto the board: **m** moves the focused entry's task to a column, and **M** moves the whole focused wave in wave order, so a [work report]({{< relref "/docs/workflows/work-report" >}}) drafted from that column reads as a plan. Archived, cross-repo and missing members cannot move; the board names them.
6. Follow the work into other projects. A member blocked by a task in another project shows `🌐 blocked (cross-repo)`. Press **L** to list the trails in other projects linked to this one, and **Enter** on one to switch to that project's session with the trail open; see [Cross-repo dependencies in implementation trails]({{< relref "/docs/workflows/cross_project_dependencies" >}}#cross-repo-dependencies-in-implementation-trails).

An amber `⚠` line on a card means the member has drifted: its live state no longer matches what the trail recorded, so the trail's advice may be out of date. **R** re-authors it.

### How to Commit Changes from the Board

Field edits and card moves are saved to disk but not committed; renaming, deleting and archiving commit on their own. A modified task shows its task number in orange, followed by an orange asterisk (*).

1. Press **c** on a modified card to commit that task, or **C** to commit every modified task. Each key appears in the footer only when there is something for it to commit.
2. Check the files listed in the commit dialog, and edit the pre-filled message if you want.
3. Press **Commit**.

{{< static-img src="imgs/aitasks_board_commit.svg" alt="Commit message dialog showing files to commit and message input" caption="The commit dialog with pre-filled message and list of modified files" >}}

The message format and what a commit contains are in [Git Integration Details]({{< relref "/docs/tuis/board/reference" >}}#git-integration-details).

### How to Revert a Task

To discard the changes you have not staged and restore the version git holds for the task file, which is its last committed version unless you staged a newer one:

1. Open the task detail dialog (**Enter**).
2. Press **Revert**.

**Revert** is enabled only while the task file has uncommitted changes, and never for a Done or Folded task.

### How to Create a New Task

**n** opens the **Create Task** dialog, which runs `ait create`. `ait create` is not a coding agent, so the dialog has no agent, model or profile choice.

1. Press **n**. The dialog shows the command, which you can edit.
2. Choose where it runs:
   - **Direct** tab, **Run in terminal**: the first terminal emulator found in the [search order]({{< relref "/docs/tuis/board/reference" >}}#environment-variables); when none is found, the board's own terminal while the board is suspended.
   - **Tmux** tab (when tmux is installed), **Run in tmux**: a new window or a split in the session you choose. This tab is selected when the dialog opens if the board runs inside tmux or `tmux.prefer_tmux` is set.
3. Answer the `ait create` prompts.

After a tmux launch, in a new window or a split, the board tries to add a minimonitor beside it; whether one appears depends on its [spawn conditions]({{< relref "/docs/tuis/minimonitor/reference" >}}#lifecycle). When `ait create` ran in a separate window, press **r** to see the new task. The dialog's buttons are described in [Launch Dialogs]({{< relref "/docs/tuis/board/reference" >}}#launch-dialogs).

### How to Delete a Task

1. Open the task detail dialog (**Enter**).
2. Press **Delete/Archive**.
3. Read the **Delete or Archive** dialog: the dependencies and related tasks to check, the files **Delete** removes, and what **Archive** keeps or deletes.
4. Press **Delete**, **Archive** or **Cancel**.

**Delete** removes the task file, its plan and, for a parent, its child tasks and their plans, then commits the deletion. Tasks [folded]({{< relref "/docs/concepts/folded-tasks" >}}) into the deleted task return to `Ready` first. A child task can be deleted on its own; when its parent has no child left, the board offers to archive the parent. **Delete/Archive** is disabled for Done, Folded, Implementing and read-only tasks. The messages are in [Git Integration Details]({{< relref "/docs/tuis/board/reference" >}}#git-integration-details).

### How to Work with Child Tasks

A parent task can have child tasks, stored in `aitasks/t<N>/`. The board shows them inline under the parent.

{{< static-img src="imgs/aitasks_board_child_tasks.svg" alt="Board with a parent task expanded to show its child tasks" caption="An expanded parent task with its child tasks joined by connector lines." >}}

1. Focus a parent task that shows `👶 N children`.
2. Press **x** to expand it. The child cards appear below the parent, indented with a `↳` connector.
3. Move between the child cards with **Up** / **Down**, and press **Enter** on one to open its details. Its **Parent** field leads back to the parent task.
4. Press **x** on the parent or on any of its child cards to collapse them again.

Child tasks cannot be moved between columns or reordered; they move with their parent. A child task can be [deleted](#how-to-delete-a-task) on its own.

### How to Navigate Task Relationships

The task detail dialog links a task to its dependencies, its parent and children, the tasks folded into it, its file references and its issue and pull request.

1. Open the task detail dialog (**Enter**).
2. Expand the section that holds the field: **Dependencies & hierarchy** for Depends, Verifies, Cross-repo deps, Parent, Children, Folded Tasks and Folded Into; **Tracking & provenance** for Issue and Pull Request; **Lock & files** for File Refs. Focus the section title and press **Enter**.
3. Move to the field with **Up** / **Down** and press **Enter**.

The task fields listed under **Dependencies & hierarchy** in step 2 open the linked task's detail dialog, with a picker first when a field names several. A task in another project opens in a read-only popup instead. **Issue** and **Pull Request** open the link in your browser. A dependency that can no longer be found is offered for removal. **File Refs** opens the file in the codebrowser and needs the project's tmux session, though the board itself can run outside tmux (see [Opening file references]({{< relref "/docs/tuis/board/reference" >}}#opening-file-references)). What **Enter** does on each field is in [Task Relationships]({{< relref "/docs/tuis/board/reference" >}}#task-relationships).

### How to Pick a Task for Implementation

Picking starts the [aitask-pick]({{< relref "/docs/skills/aitask-pick" >}}) workflow in a coding agent: assignment, planning, implementation and archival.

1. Focus the task card and press **p**, or open the task detail dialog and press **Pick**.
2. If an agent window is already running for the task, **p** switches to it instead and shows `Switched to existing agent window for t<N>`. The **Pick** button does not look for a running window, so use **p** or the [TUI switcher](#tmux-integration) to rejoin a running agent.
3. In the **Pick Task t\<N\>** dialog, choose the agent and model and the execution profile.
4. Choose **Direct** or **Tmux**, as when [creating a task](#how-to-create-a-new-task).

The dialog starts with the agent configured for the `pick` operation of the [`ait codeagent` wrapper]({{< relref "/docs/commands/codeagent" >}}#operations). After a tmux launch the board tries to add a minimonitor only when the launch opened a new window, never for a split. When the pick command cannot be resolved, **p** and **Pick** skip the dialog and run the pick directly, in a terminal emulator or with the board suspended. **Pick** is disabled for Done, Folded and read-only tasks. See [Launch Dialogs]({{< relref "/docs/tuis/board/reference" >}}#launch-dialogs).

### How to Generate a Work Report

A work report summarizes what you are working on for someone who does not read the board. It covers the columns you select, in the order the board holds them.

1. Focus any card in the column to report on, or the column's placeholder if it is collapsed or empty.
2. Press **w**.
3. In the column picker, check every column the report should cover; the focused column is already checked. **Space** toggles, **Enter** confirms, **Esc** cancels.
4. In the task picker, every task starts checked. Uncheck what to leave out, then press **Enter**.
5. In the agent command dialog, change the agent, model or profile if you want, then launch it.

The task picker lists everything in each selected column, even when a search or view filter hides some of it, so a report never leaves out work because it was filtered out of view. When nothing is left to report (no column or task checked, or columns with no tasks), the board says so instead of launching. **w** is hidden in the In-Flight, By-Topic and By-Trail views, which show lanes derived from task state, topics or a trail rather than the columns you configure.

**Choosing the agent:** the `work-report` operation resolves through the [`ait codeagent` wrapper]({{< relref "/docs/commands/codeagent" >}}). Change its default by editing `defaults."work-report"` in `aitasks/metadata/codeagent_config.json` (shared with the project) or `codeagent_config.local.json` (your personal override, which takes precedence), or from the Agent Defaults tab in `ait settings`.

> **Note:** To rebind **w** itself, press **?** on the board to open the shortcut editor, or use the Shortcuts tab in `ait settings`. Overrides are saved to `aitasks/metadata/userconfig.yaml` under `shortcuts.board.work_report`.

For the full workflow, including how to read the completion projection, see [Work Report]({{< relref "/docs/workflows/work-report" >}}).

### How to Lock and Unlock Tasks

A task lock tells other people and agents that you intend to work on a task. It does not change the task file.

You do not need to lock a task before `/aitask-pick` or `/aitask-pickrem`: these skills take the lock, set the status to Implementing and fill `assigned_to` in one step. Lock from the board to reserve a task ahead of time, for example before sending it to `/aitask-pickweb`, which cannot take locks from Claude Code Web. The [`ait lock` command reference]({{< relref "/docs/commands/lock" >}}#when-to-use-ait-lock) has the full decision guide.

{{< static-img src="imgs/aitasks_board_task_detail_lock.svg" alt="Task detail dialog showing the lock status and the Lock and Unlock buttons" caption="The lock status and the Lock and Unlock buttons in the task detail dialog." >}}

To lock a task:

1. Open the task detail dialog (**Enter**) and press **🔒 Lock**.
2. Check the email, which is pre-filled from `userconfig.yaml` or `emails.txt`, and press **Lock**.

To unlock it, press **🔓 Unlock**. The board knows which locks are yours from the email in `userconfig.yaml` or `emails.txt`. Your own lock is released at once, and so is any lock when neither file sets an email. For someone else's, a dialog shows the owner, host and lock time, and asks whether to **Force Unlock**. When the task is Implementing and assigned to someone, the board then asks whether to reset it to Ready and clear its assignment.

A locked task's card shows a `🔒 user@example.com` line, and its detail dialog shows who holds the lock, on which host and since when, marked `(may be stale)` after 24 hours. Locks are advisory: anyone can force-unlock, so talk to the owner before you break a stale lock. The Locked view (**l**) shows the locked tasks, and `ait lock --list` lists every lock. When the board reads the locks is in [Lock Status Display]({{< relref "/docs/tuis/board/reference" >}}#lock-status-display).

### How to Use the External Editor

1. Open the task detail dialog (**Enter**). To edit the plan instead, press **View Plan** first.
2. Press **Edit**. The board suspends and opens the file in your `$EDITOR` (`nano` when it is unset, `notepad` on Windows).
3. Save and exit the editor. The board resumes and reloads the tasks.

**Edit** is disabled for Done and Folded tasks.

### How to Open Linked Issues

When a task has an `issue` field (a URL to a GitHub, GitLab or Bitbucket issue):

1. Open the task detail dialog (**Enter**) and expand **Tracking & provenance**.
2. Move to the **Issue** field, which shows the URL with an `(Enter to open)` hint.
3. Press **Enter** to open it in your default web browser.

### How to Configure Auto-Refresh

The board can reload the task files periodically, so changes made elsewhere, such as by an agent or on another machine, appear without pressing **r**.

1. Press **O**, or choose **Settings** in the command palette (**Ctrl+P**).
2. On **Auto-refresh (min)**, press **Left** / **Right** to choose an interval in minutes; **0** turns auto-refresh off, and is the default.
3. Press **Save**.

The new interval applies as soon as you save. It is saved in your local board settings (`board_config.local.json`), so it survives restarts and does not affect your teammates. A refresh that falls due while a dialog is open is skipped. To refresh at once, close the dialog and press **r** on the board; inside the task detail dialog, **r** is Revert. The intervals are listed under [Column Configuration]({{< relref "/docs/tuis/board/reference" >}}#column-configuration).

### How to Sync with Remote

When you work on several machines, `ait sync` pushes your task changes and pulls everyone else's. It first commits your uncommitted task changes, but leaves some files uncommitted, among them the files of a task you locked from this board; [Auto-commit policy]({{< relref "/docs/commands/sync" >}}#auto-commit-policy) lists them all.

1. Press **s**, or choose **Sync with Remote** in the command palette (**Ctrl+P**). In the By-Trail view the key is **S**, because **s** picks the trail there; on a focused In-Flight card **s** signs off a gate instead, so choose **Sync with Remote** in the command palette, which always syncs when you run it from the board.
2. Read the result notification.

To sync on every auto-refresh, open the settings dialog (**O**), set **Sync on refresh** to `yes` and press **Save**. While auto-refresh is on, the subtitle ends in `+ sync`, except in By-Trail with a trail open, where it shows the trail instead. This works only when the task data is on its own [data branch]({{< relref "/docs/tuis/board/reference" >}}#git-integration-details); otherwise each auto-refresh only reloads the task files. The results, the time limits and what sync on refresh reports are in [Sync Results]({{< relref "/docs/tuis/board/reference" >}}#sync-results).

When a sync finds merge conflicts, for example the same task edited on two machines, a dialog lists the conflicted files. Choose:

- **Launch agent to resolve** opens the agent command dialog for a coding agent that resolves the conflicts. Nothing launches until you press it, even when sync on refresh raised the dialog.
- **Resolve Interactively** runs `ait sync` in a terminal, where you resolve each conflicted file in `$EDITOR`.
- **Dismiss** closes the dialog; the conflicts remain for the next sync.

### tmux integration

When the board runs inside tmux, press **`j`** to open the **TUI switcher** and jump to another TUI, a running coding agent window or a brainstorm session. The switcher focuses the existing tmux window or creates a new one. The full list is in [Navigating between TUIs]({{< relref "/docs/tuis" >}}#navigating-between-tuis).

A typical flow: triage a task on the board, press **j**, and switch to the monitor to watch the agents running in other panes, or to the codebrowser to review the diff of a completed task.

{{< static-img src="imgs/aitasks_tui_switcher_dialog.svg" alt="TUI switcher dialog listing the integrated TUIs and their shortcut keys" caption="The TUI switcher, opened with j from any main TUI." >}}

The switcher needs a tmux session; [Terminal Setup]({{< relref "/docs/installation/terminal-setup" >}}) shows how to start one with `ait ide`.

---

**Next:** [Reference]({{< relref "/docs/tuis/board/reference" >}}): keyboard shortcuts, configuration and the board's rules.
