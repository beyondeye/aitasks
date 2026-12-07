---
title: "How-To Guides"
linkTitle: "How-To Guides"
weight: 10
description: "Step-by-step guides for code browser operations"
maturity: [stable]
depth: [intermediate]
---

### How to Navigate Files in the Tree

Open a file from the left sidebar.

1. Press **Tab** until the file tree has focus, or click it.
2. Move with **Up** / **Down**. Press **Enter** or click a directory to expand or collapse it.
3. Press **Enter** or click a file to open it in the code viewer.

**Recent Files**, above the tree, lists the files you opened lately and opens them the same way. To find a file by name, type part of its path in the **Search files...** box and press **Enter** on the match. The reference says [which files the tree shows]({{< relref "/docs/tuis/codebrowser/reference" >}}#layout) and gives the [tree keys]({{< relref "/docs/tuis/codebrowser/reference" >}}#file-tree-and-recent-files) and the [search box keys]({{< relref "/docs/tuis/codebrowser/reference" >}}#search-box).

### How to Navigate Code

Move through the open file.

1. Move the cursor with **Up** / **Down** and **PageUp** / **PageDown**, or click a line.
2. To jump to a line, press **g**, type its number and press **Enter**.

The [code viewer keys]({{< relref "/docs/tuis/codebrowser/reference" >}}#code-viewer) and the [go-to-line dialog]({{< relref "/docs/tuis/codebrowser/reference" >}}#dialogs) are on the reference, with the [Tab order]({{< relref "/docs/tuis/codebrowser/reference" >}}#application) between panes.

### How to Select Lines

Select a range of lines to explain it with **e** or to create a task for it with **n**.

1. Put the cursor on the first line of the range.
2. Hold **Shift** and press **Up** or **Down**, or drag with the mouse from the first line to the last.
3. Check the range in the info bar.

To clear the selection, click a line. **Escape** does not clear it (see the [code viewer keys]({{< relref "/docs/tuis/codebrowser/reference" >}}#code-viewer)).

### How to View Task Annotations

See which task last changed each block of lines in a file.

1. Open the file. The code browser loads the saved annotation data for the file's directory, or builds it when there is none; the info bar shows the generation running, then when the data was generated.
2. Read the task IDs in the gutter beside the code. Each ID is shown in one of 8 colours, which repeat when the file has more than 8 tasks.
3. Press **t** to hide or show the gutter.
4. When the info bar marks the annotations as outdated, press **r** to build them again.

The data comes from the [explain pipeline]({{< relref "/docs/skills/aitask-explain" >}}), which reads `git blame` and `git log` to map lines to commits and commits to tasks. The reference gives the [info bar texts]({{< relref "/docs/tuis/codebrowser/reference" >}}#layout) and [where the data is saved]({{< relref "/docs/tuis/codebrowser/reference" >}}#annotation-data-pipeline).

### How to Use the Detail Pane

Read the plan behind the code you are looking at.

{{< static-img src="imgs/aitasks_codebrowser_w_annotations_w_details.svg" alt="Code browser with detail pane showing task content" caption="Full layout with the detail pane showing plan content for the annotated task at cursor" >}}

1. Press **d** to show the detail pane.
2. Move the cursor to an annotated line. The pane shows the task's plan, or its description when the task has no plan.
3. To see every task in a range, select it: the pane lists the IDs of the tasks it covers.
4. Press **D** to widen the pane, and **D** again to return to its default width.

The pane's [headings, widths and placeholder text]({{< relref "/docs/tuis/codebrowser/reference" >}}#layout) are on the reference.

### How to Launch Explain from the Browser

Ask your code agent to explain a file or a range with [`/aitask-explain`]({{< relref "/docs/skills/aitask-explain" >}}).

1. Open the file. To narrow the explanation, [select the lines]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-select-lines).
2. Press **e**. A launch dialog titled `Explain <path>` opens, with the line range in the title when lines are selected.
3. Edit the command if you want to, then choose **Run in terminal** on the **Direct** tab, or **Run in tmux** on the **Tmux** tab.

The agent configured for the `explain` operation starts the explanation in a terminal emulator or a tmux window. What the dialog offers, and what happens when no terminal emulator is found, are in [Launching agents]({{< relref "/docs/tuis/codebrowser/reference" >}}#launching-agents) and the board's [Launch Dialogs]({{< relref "/docs/tuis/board/reference" >}}#launch-dialogs).

### How to Create a Task from a Selection

Create a task whose `file_references` frontmatter points at exactly the lines you are looking at.

1. Open a file in the code viewer.
2. Select the range, two or more lines. Without such a selection, the task references the whole file.
3. Press **n**. A dialog opens with the command `aitask_create.sh --file-ref <relpath>:N-M` filled in.
4. To fold pending tasks that already reference this file into the new one, append `--auto-merge` to the command.
5. Choose **Run in terminal** on the **Direct** tab, or **Run in tmux** on the **Tmux** tab.
6. Answer the create flow's questions as usual. Your file reference is already filled in.

The new task file contains `file_references: [<relpath>:N-M]`. The reference lists the [dialog titles and the reference each selection gives]({{< relref "/docs/tuis/codebrowser/reference" >}}#creating-a-task-from-the-viewer). [Creating Tasks from Code]({{< relref "/docs/workflows/create-tasks-from-code" >}}) covers the whole flow, including how auto-merge finds and folds overlapping pending tasks.

### How to Navigate from Code to Task History

Open the full history of the task behind a line.

1. Put the cursor on a line annotated with a task ID.
2. Press **H** (capital H). The history screen opens at that task, with its commits, affected files and child tasks.
3. Press **h** or **Escape** to return to the code browser.

When the detail pane is open, **H** uses the pane's task instead of the cursor line's.

### How to Browse Completed Tasks

Look through the archived tasks of the project and open what they changed.

1. Press **h**. The first time, a loading indicator shows while the history is read from git; later, the screen opens where you left it.
2. Scroll the task list on the left, newest first. **Recently Opened**, above it, holds the tasks you viewed before. At the end of the list, select **Load more** for older tasks.
3. Click a task or press **Enter** on it to show its details on the right. Press **v** to switch between its description and its plan.
4. Press **Right** to move into the details, move to a field with **Up** / **Down**, and press **Enter**:
   - on a commit, issue or pull request, to open it in your web browser;
   - on an affected file, to open it in the code browser (**h** takes you back to the same place in the history);
   - on the **Siblings** field of a child task, to pick a sibling (**s** does the same while that field has focus).
5. To show only the tasks with some labels, press **l**. The search box has focus when the dialog opens, so press **Down** to reach the labels, press **Enter** or **Space** on each one you want, then press **o** to apply. **r** shows all tasks again.
6. Press **h** or **Escape** to return to the code browser.

The reference describes the [history screen]({{< relref "/docs/tuis/codebrowser/reference" >}}#history-screen), what **Enter** does on each field, and the [history screen keys]({{< relref "/docs/tuis/codebrowser/reference" >}}#history-screen-keys), including the [label filter]({{< relref "/docs/tuis/codebrowser/reference" >}}#label-filter-dialog) and [sibling picker]({{< relref "/docs/tuis/codebrowser/reference" >}}#sibling-picker-dialog) dialogs.

### How to Launch QA from the History Screen

Run the [`/aitask-qa`]({{< relref "/docs/skills/aitask-qa" >}}) analysis on a completed task.

1. In the history screen, show the task's details.
2. Press **a**. A launch dialog titled `QA for t<N>` opens.
3. Edit the command if you want to, then choose **Run in terminal** on the **Direct** tab, or **Run in tmux** on the **Tmux** tab.

The QA agent starts in a terminal emulator or a tmux window, the same way as an explain session (see [Launching agents]({{< relref "/docs/tuis/codebrowser/reference" >}}#launching-agents)).

The QA agent uses the model configured for the `qa` operation in `ait settings` (Agent Defaults tab). By default, this is `claudecode/sonnet5_5`.

### tmux integration

Move from the code browser to another TUI or a code agent window without leaving tmux.

1. Press **`j`** to open the TUI switcher.
2. Select a TUI or a running code agent window. The switcher focuses its window, or opens a new window when that TUI is not running.

The [TUI switcher]({{< relref "/docs/tuis" >}}#navigating-between-tuis) section lists what it offers. The switcher needs a tmux session; [Terminal Setup]({{< relref "/docs/installation/terminal-setup" >}}) shows how to start one with `ait ide`.

---

**Next:** [Reference]({{< relref "/docs/tuis/codebrowser/reference" >}}): keybindings, layout, history screen and the annotation pipeline.
