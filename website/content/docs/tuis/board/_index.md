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

> **Customizable keys:** every shortcut here can be rebound. Press `?` in this
> TUI for the in-place editor, or open
> [Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}).

## Layout

The board has four areas, from top to bottom:

1. **Header**: the title bar.
2. **Filter area**: on the left, the view selector chooses which tasks the board shows and how it groups them ([view filters]({{< relref "/docs/tuis/board/reference" >}}#view-filters)); on the right, the search box narrows them by text.
3. **Board area**: the columns side by side, scrolling sideways when they do not fit. Each column has a coloured header with its title and number of tasks, and its cards stacked below.
4. **Footer**: the keys you can press now, which change with what you have selected ([How many footer rows]({{< relref "/docs/tuis" >}}#how-many-footer-rows)).

{{< static-img src="imgs/aitasks_board_layout_annotated.svg" alt="Board with numbered callouts on the header, filter area, board area and footer" caption="The parts of the board layout, numbered as in the list above." >}}

A new project starts with three columns: Now, Next Week and Backlog. A task that is in no column yet appears in an extra column on the far left, **Unsorted / Inbox**.

When the board opens, the keys act on the cards; **Tab** moves between the cards and the search box. The selected card has a double cyan border, and the board scrolls to keep it in view. The arrow keys move between cards and columns, **Enter** opens the selected task, and **q** quits. The reference lists all the [keys for moving around the board]({{< relref "/docs/tuis/board/reference" >}}#board-navigation).

## Reading a card

{{< static-img src="imgs/aitasks_board_card_annotated.svg" alt="A single task card with callouts on each of its fields" caption="The parts of a task card." >}}

A card starts with the task's number and title. Its border colour shows the task's priority, from red for the highest to gray for the lowest; the reference lists [every colour]({{< relref "/docs/tuis/board/reference" >}}#priority-color-coding). In the In-Flight view, which shows work already under way, the colour means something else (see [In-Flight cards]({{< relref "/docs/tuis/board/reference" >}}#in-flight-lanes-and-workflow-phases)). The lines below appear only when they apply, for example:

- the task's **status**, such as Ready or Implementing, which says how far the work has got.
- a lock line with the email the lock was taken under. A [lock]({{< relref "/docs/concepts/locks" >}}#what-it-is) marks a task as taken by one person or one coding agent (an AI program that runs in your terminal and writes code), so others leave it alone. Locks are advisory: anyone can remove someone else's lock, and the board asks them to confirm first.
- `blocked` when the task waits for other tasks that are not finished, and a line with their numbers.
- the number of **child tasks**, the smaller tasks a large task was split into, each a task file of its own ([parent and child tasks]({{< relref "/docs/concepts/parent-child" >}}#what-it-is)).

[Task Card Anatomy]({{< relref "/docs/tuis/board/reference" >}}#task-card-anatomy) explains every line a card can show.

## Working with tasks

**Enter** on a card opens the task's details dialog: its **fields** (the facts written at the top of the task file, such as its priority and status), its lock and the text of the task. You choose the column a card sits in; the board saves it in the task file, separately from the task's status. From the board and from the details dialog you can:

<!-- Keep the "How to Mark Tasks" link below relative (how-to/#how-to-mark-tasks): website/check_links.py uses it as its extractor control (CTL_EXTRACT_HREF_REL / CTL_EXTRACT_HREF_ROOT_SUFFIX). Hugo >= 0.156 renders it root-relative (/docs/tuis/board/how-to/#how-to-mark-tasks); the checker accepts either rendering. -->
- arrange cards in columns and move them between columns ([How to Organize Tasks into Columns]({{< relref "/docs/tuis/board/how-to" >}}#how-to-organize-tasks-into-columns)), or mark several cards and move them together ([How to Mark Tasks](how-to/#how-to-mark-tasks), [Marking and Moving Tasks]({{< relref "/docs/tuis/board/reference" >}}#marking-and-moving-tasks)); add, rename or reorder the columns themselves ([How to Customize Columns]({{< relref "/docs/tuis/board/how-to" >}}#how-to-customize-columns));
- change a task's priority, status and other fields ([How to Edit Task Metadata]({{< relref "/docs/tuis/board/how-to" >}}#how-to-edit-task-metadata));
- commit your changes to git: the board saves field edits and card moves to the task files without committing them, **c** commits the selected task and **C** commits every modified task ([How to Commit Changes from the Board]({{< relref "/docs/tuis/board/how-to" >}}#how-to-commit-changes-from-the-board));
- create a task ([How to Create a New Task]({{< relref "/docs/tuis/board/how-to" >}}#how-to-create-a-new-task)), or **pick** one, which starts a coding agent working on it ([How to Pick a Task for Implementation]({{< relref "/docs/tuis/board/how-to" >}}#how-to-pick-a-task-for-implementation));
- lock or unlock a task ([How to Lock and Unlock Tasks]({{< relref "/docs/tuis/board/how-to" >}}#how-to-lock-and-unlock-tasks));
- **sync**: send your task changes to the remote repository and bring in changes made elsewhere, when you work on several machines or with other people. A sync also commits your task changes on its own before sending them, and leaves uncommitted the files it cannot safely commit, such as those of a task locked by a program that is still running, for example a coding agent at work on it; How to Sync with Remote says which files, and which key syncs in each view ([How to Sync with Remote]({{< relref "/docs/tuis/board/how-to" >}}#how-to-sync-with-remote), [Sync Results]({{< relref "/docs/tuis/board/reference" >}}#sync-results)).

---

**Next:** [How-To Guides]({{< relref "/docs/tuis/board/how-to" >}}) for step-by-step jobs, or the [Reference]({{< relref "/docs/tuis/board/reference" >}}) for every key, setting and rule.
