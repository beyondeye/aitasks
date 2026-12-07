---
title: "Code Browser"
linkTitle: "Code Browser"
weight: 20
description: "TUI code viewer with syntax highlighting, task annotations, and explain integration"
maturity: [stable]
depth: [intermediate]
---

The code browser shows a file of your project beside the tasks that shaped it. A gutter next to the code names the task behind each block of lines, and a side pane shows that task's plan or description. From the lines you are reading, you can start an explain session or create a task that points at them. The annotations come from the [explain data pipeline]({{< relref "/docs/skills/aitask-explain" >}}), the same one `/aitask-explain` uses.

{{< static-img src="imgs/aitasks_codebrowser.svg" alt="Code browser showing file tree and syntax-highlighted code viewer" caption="The ait codebrowser with file tree (left) and syntax-highlighted code viewer (right)" >}}

> **Customizable keys:** the main screen's shortcuts can be rebound. Press `?`
> in this TUI for the in-place editor, or open
> [Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}).

## Launching

```bash
ait codebrowser
```

Run it inside your project's git repository. [`ait setup`]({{< relref "/docs/commands/setup-install" >}}) installs the Python packages it needs; the reference lists the [requirements]({{< relref "/docs/tuis/codebrowser/reference" >}}#requirements) and the [Python search order]({{< relref "/docs/tuis/codebrowser/reference" >}}#environment-variables). To start on a given file and line range, see [Opening a file at a line range]({{< relref "/docs/tuis/codebrowser/reference" >}}#opening-a-file-at-a-line-range).

## Layout

- **Sidebar** on the left: **Recent Files**, then the tree of the files git tracks.
- **Code pane**: the **Search files...** box, an info bar with the file, the cursor line and the annotation status, then the code with its annotation gutter.
- **Detail pane** on the right: hidden at start; `d` shows it.
- **Footer**: the keys you can press in the focused pane.

The reference describes the [layout]({{< relref "/docs/tuis/codebrowser/reference" >}}#layout) in full, with the annotation status texts and the gutter colours, and lists every key in [Keyboard Shortcuts]({{< relref "/docs/tuis/codebrowser/reference" >}}#keyboard-shortcuts).

{{< static-img src="imgs/aitasks_codebrowser_w_annotations.svg" alt="Code browser with annotation gutter showing color-coded task IDs" caption="The annotation gutter shows color-coded task IDs for each code section" >}}

## What you can do

- [Read the task annotations]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-view-task-annotations) of a file, built from its [git history]({{< relref "/docs/tuis/codebrowser/reference" >}}#annotation-data-pipeline).
- [Show the plan or description]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-use-the-detail-pane) of the task on the cursor line.
- [Select a range of lines]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-select-lines) to explain or to turn into a task.
- [Ask a code agent to explain]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-launch-explain-from-the-browser) the file or the selected lines, through a [launch dialog]({{< relref "/docs/tuis/codebrowser/reference" >}}#launching-agents).
- [Create a task]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-create-a-task-from-a-selection) whose `file_references` point at the lines you selected (see [the `n` dialog]({{< relref "/docs/tuis/codebrowser/reference" >}}#creating-a-task-from-the-viewer)).
- [Browse completed tasks]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-browse-completed-tasks) in the [history screen]({{< relref "/docs/tuis/codebrowser/reference" >}}#history-screen), or [jump there from a line]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-navigate-from-code-to-task-history).
- [Run QA]({{< relref "/docs/tuis/codebrowser/how-to" >}}#how-to-launch-qa-from-the-history-screen) on a completed task.

{{< static-img src="imgs/codebrowser_task_history.svg" alt="History screen showing completed tasks list and task detail pane" caption="The completed tasks history screen with task list (left) and task details (right)" >}}

---

**See also:**
- [`/aitask-explain`]({{< relref "/docs/skills/aitask-explain" >}}): the skill that generates annotation data and explains code in a conversation
- [Understanding Code with Explain]({{< relref "/docs/workflows/explain" >}}): workflow guide covering use cases and the cognitive debt framing
- [Creating Tasks from Code]({{< relref "/docs/workflows/create-tasks-from-code" >}}): workflow guide from a file range in the code browser to a task, with auto-merge
- [Explain run management]({{< relref "/docs/tuis/codebrowser/reference" >}}#explain-run-management): where the code browser keeps its annotation data, and the cleanup at startup
- [`ait explain-runs` and `ait explain-cleanup`]({{< relref "/docs/commands/explain" >}}): commands for managing explain run data
- [`ait codeagent`]({{< relref "/docs/commands/codeagent" >}}): configures which agent and model the code browser uses for explain sessions

---

**Next:** [How-To Guides]({{< relref "/docs/tuis/codebrowser/how-to" >}}): common code browser jobs, step by step.
