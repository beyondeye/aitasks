---
title: "Kanban Board"
linkTitle: "Board"
weight: 10
description: "TUI Kanban board for visualizing and managing tasks"
maturity: [stable]
depth: [main-concept]
---

The board shows your project's tasks as cards in columns, so you can see what is planned, what is under way, and which tasks are blocked by unfinished work. A [task]({{< relref "/docs/concepts/tasks" >}}#what-it-is) is one piece of work, written down as a markdown file in your git repository. On the board each task is a **card**, a small box with the task's number, title and a few facts about it, and you arrange the cards in **columns**, for example by when you mean to do the work. The board is part of [aitasks]({{< relref "/docs/overview" >}}) and is one of its [TUIs]({{< relref "/docs/tuis" >}}), full-screen apps that run in your terminal. Start it with `ait board` in a repository set up for aitasks (see [Getting Started]({{< relref "/docs/getting-started" >}})); the reference lists its [command-line options]({{< relref "/docs/tuis/board/reference" >}}#command-line-options).

{{< static-img src="imgs/aitasks_board_main_view.svg" alt="Board overview showing kanban columns with task cards" caption="The ait board kanban view with task cards organized into columns" >}}

> **Keyboard help:** press `?` to see the available shortcuts and change
> their keys. You can also change keys in
> [Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}).

## Layout

The board has four areas, from top to bottom:

1. **Header**: the title bar.
2. **Filter area**: on the left, the view selector chooses which tasks the board shows and how it groups them ([view filters]({{< relref "/docs/tuis/board/reference" >}}#view-filters)); on the right, the search box narrows them by text.
3. **Board area**: the columns side by side, scrolling sideways when they do not fit. Each column has a coloured header with its title and number of tasks, and its cards stacked below.
4. **Footer**: the keys you can press now, which change with what you have selected ([How many footer rows]({{< relref "/docs/tuis" >}}#how-many-footer-rows)).

{{< static-img src="imgs/aitasks_board_layout_annotated.svg" alt="Board with numbered callouts on the header, filter area, board area and footer" caption="The parts of the board layout, numbered as in the list above." >}}

A new project starts with three columns: Now, Next Week and Backlog. A task without a column appears in **Unsorted / Inbox** on the far left. A column reflects your planning decisions. For example, a task in Now can still have status Ready until someone starts working on it.

The view selector offers six ways to look at the tasks.

- **All** (`a`) shows all tasks in their planning columns.
- **Locked** (`l`) shows busy tasks, including work already being implemented and tasks somebody has locked.
- **Free** (`f`) shows tasks with neither a lock nor work in progress. Some may still be waiting for other tasks to finish. From In-Flight, press **a** first. On a focused In-Flight card, **f** records a failed [gate]({{< relref "/docs/concepts/gates" >}}), a check the task must pass before it can finish.
- **In-Flight** (`i`) groups tasks by what needs to happen next, including work under way and tasks with a plan already approved for implementation.
- **By-Topic** (`y`) groups related tasks by their [topic]({{< relref "/docs/concepts/topic-anchoring" >}}).
- **By-Trail** (`z`) shows tasks in an [implementation trail]({{< relref "/docs/concepts/implementation-trails" >}}), a plan for the order in which a group of tasks should be done.

Locked and Free may show related cards for context. When a task is split into smaller child tasks, Locked can show a busy child alongside its parent and the parent's other children. Free can show a busy parent above its free children. Check each task's own status and lock information, including in its details dialog, to tell whether it is busy.

Locked and Free use the same planning columns as All. The other three views arrange tasks into their own groups. See [View Filters]({{< relref "/docs/tuis/board/reference" >}}#view-filters) for details.

When the board opens, the keys act on the cards. **Tab** moves between the cards and the search box. The board highlights the selected card and scrolls to keep it in view. The arrow keys move between cards and columns, **Enter** opens the selected card, and **q** quits. The reference lists all the [keys for moving around the board]({{< relref "/docs/tuis/board/reference" >}}#board-navigation).

## Reading a card

{{< static-img src="imgs/aitasks_board_card_annotated.svg" alt="A single task card with callouts on each of its fields" caption="The parts of a task card." >}}

A card starts with the task's number and title. In the planning columns, an unselected card's border colour shows its priority, from red for the highest to gray for the lowest. [In-Flight cards]({{< relref "/docs/tuis/board/reference" >}}#in-flight-lanes-and-workflow-phases) use colour to show workflow progress. A card can also show the following information.

- the task's **status**, such as Ready (waiting to start) or Implementing (work under way).
- a lock line with the email used by the person who claimed the task, either directly or through a coding agent (an AI program that runs in your terminal and writes code). A [lock]({{< relref "/docs/concepts/locks" >}}#what-it-is) tells others that someone has claimed the work.
- `blocked` when the task waits for other tasks that are not finished, and a line with their numbers.
- the number of **child tasks**, the smaller tasks a large task was split into, each a task file of its own ([parent and child tasks]({{< relref "/docs/concepts/parent-child" >}}#what-it-is)).

[Task Card Anatomy]({{< relref "/docs/tuis/board/reference" >}}#task-card-anatomy) explains every line a card can show.

## Working with tasks

**Enter** on a regular task card opens its details dialog. You can read the task and its lock information, [edit its priority, status and other fields]({{< relref "/docs/tuis/board/how-to" >}}#how-to-edit-task-metadata), or [lock or unlock it]({{< relref "/docs/tuis/board/how-to" >}}#how-to-lock-and-unlock-tasks). In By-Trail, Enter opens the explanation of that task's place in the trail. Press **Esc** to return to the board.

<!-- Keep the "How to Mark Tasks" link below relative (how-to/#how-to-mark-tasks): website/check_links.py uses it as its extractor control (CTL_EXTRACT_HREF_REL / CTL_EXTRACT_HREF_ROOT_SUFFIX). Hugo >= 0.156 renders it root-relative (/docs/tuis/board/how-to/#how-to-mark-tasks); the checker accepts either rendering. -->
Use **All**, **Locked** or **Free** on the main board to [arrange cards in planning columns]({{< relref "/docs/tuis/board/how-to" >}}#how-to-organize-tasks-into-columns). Press **m** to move the selected top-level task to a different column. In By-Trail, **m** also moves a selected local, unarchived top-level task to a planning column.

To move several tasks together, mark their top-level cards with **Space** first (child tasks move with their parent). See [How to Mark Tasks](how-to/#how-to-mark-tasks). Press **e** to [customize the columns themselves]({{< relref "/docs/tuis/board/how-to" >}}#how-to-customize-columns). To mark cards or open the column manager from In-Flight, By-Topic or By-Trail, press **a** to return to All first.

From the board press **n** to [create a task]({{< relref "/docs/tuis/board/how-to" >}}#how-to-create-a-new-task). Press **p** to **pick** the selected task. Picking starts a coding agent that takes the task through planning and implementation, or switches you to its running agent. See [How to Pick a Task for Implementation]({{< relref "/docs/tuis/board/how-to" >}}#how-to-pick-a-task-for-implementation).

The board saves field edits and card moves to the task files. Use **c** to commit the selected task to Git or **C** to commit modified tasks when those actions are available. See [How to Commit Changes from the Board]({{< relref "/docs/tuis/board/how-to" >}}#how-to-commit-changes-from-the-board).

To share changes with another machine or collaborator, **sync** from the board. This commits eligible task changes, pushes them to the remote repository and brings in changes made elsewhere. Press **s** in All, Locked, Free and By-Topic, or **S** in By-Trail. On a focused In-Flight card, **s** signs off a gate. Use **Ctrl+P** and choose **Sync with Remote** there. The [sync how-to]({{< relref "/docs/tuis/board/how-to" >}}#how-to-sync-with-remote) explains which files are committed and how to handle conflicts.

---

**Next:** [How-To Guides]({{< relref "/docs/tuis/board/how-to" >}}) for step-by-step jobs, or the [Reference]({{< relref "/docs/tuis/board/reference" >}}) for every key, setting and rule.
