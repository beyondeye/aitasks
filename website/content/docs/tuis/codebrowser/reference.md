---
title: "Feature Reference"
linkTitle: "Reference"
weight: 20
description: "Keyboard shortcuts, layout, history screen, annotation pipeline and launch settings of the code browser"
maturity: [stable]
depth: [advanced]
---

### Keyboard Shortcuts

Press `?` for the in-place editor: it lists every key you can rebind from
here, among them the keys of the main screen, the copy-path dialog and the
launch dialogs, and the TUI switcher's open and jump keys. See also
[Customizing keyboard shortcuts]({{< relref "/docs/tuis" >}}#customizing-keyboard-shortcuts).
The keys of the code viewer, the detail pane, the search box, the plan viewer,
the go-to-line dialog, the history screen and its label filter and sibling
picker are fixed.

#### Application

These keys work on the main screen whichever pane has focus. A text box with
focus takes the letter keys; `Tab` and `Escape` still work there.

| Key | Action |
|-----|--------|
| `q` | Quit |
| `Tab` | Move focus: Recent Files → file tree → search box → code viewer → detail pane (when shown) → Recent Files |
| `g` | Open the go-to-line dialog |
| `r` | Regenerate the annotations of the open file's directory |
| `t` | Show or hide the annotation gutter |
| `w` | Switch long lines between cut off and wrapped; shows `Wrap mode: <mode>` |
| `d` | Show or hide the detail pane |
| `D` | Switch the detail pane between its default width and half the screen; does nothing while the pane is hidden |
| `V` | Open the plan of the task in the detail pane full screen |
| `e` | Open the explain launch dialog for the open file (see [Launching agents](#launching-agents)) |
| `n` | Open the create-task dialog (see [Creating a task from the viewer](#creating-a-task-from-the-viewer)) |
| `E` | Open the file in `$EDITOR`; the code browser suspends until the editor exits, then regenerates the directory's annotations |
| `c` | Open the copy-path dialog for the open file |
| `R` | Re-read the list of git-tracked files and reload the tree; shows `File tree refreshed` |
| `h` | Open the [history screen](#history-screen) |
| `H` | Open the history screen at the task of the detail pane while the pane is shown, or else at the task annotating the cursor line; with neither, shows `No task at cursor line` |
| `j` | Open the TUI switcher (inside tmux; see [Navigating between TUIs]({{< relref "/docs/tuis" >}}#navigating-between-tuis)) |
| `?` | Open the shortcut editor |
| `Escape` | In the search box, clear the search; in the code viewer, clear the selection; on a dialog or the history screen, close it |

`e`, `E` and `c` need an open file; without one they show
`No file selected`. `V` opens the plan of the task in the detail pane, also
while the pane is hidden. It warns
`No task selected — move the cursor to an annotated line first.` when the pane
holds no single task, and `Task t<N> has no plan file.` when the task has no plan.

#### Code Viewer

| Key or action | Effect |
|---------------|--------|
| `Up` / `Down` | Move the cursor one line |
| `PageUp` / `PageDown` | Move the cursor one screen |
| `Shift+Up` / `Shift+Down` | Start or extend the selection |
| `Escape` | Clear the selection |
| Click a line | Put the cursor on it and clear the selection |
| Drag | Select a line range; dragging past the top or bottom edge scrolls |
| Scroll wheel | Scroll |

#### File Tree and Recent Files

| Key or action | Effect |
|---------------|--------|
| `Up` / `Down` | Move between entries |
| `Enter` or click | Open a file, or expand or collapse a directory |

#### Search Box

Type part of a path to list up to 30 matching git-tracked files, best match first.

| Key | Effect |
|-----|--------|
| `Up` / `Down` | Move through the results |
| `Enter` | Open the highlighted file and clear the search |
| `Escape` | Clear the search |

#### Detail Pane

| Key | Effect |
|-----|--------|
| `Tab` | From the plan text, move into the plan's section list, when the plan has sections |
| `Home` / `m` | Scroll to the top and focus the section list |

#### Dialogs

| Dialog | Keys |
|--------|------|
| Go to line | Type a number, then `Enter` to jump; `Escape` cancels. The title shows the valid range, such as `Go to line (1–342):` |
| Copy file path | `r` copies the path relative to the project root, `a` the absolute path, `Escape` cancels; shows `Copied: <path>` |
| Launch dialogs (`e`, `n`, history `a`) | See the board's [Launch Dialogs]({{< relref "/docs/tuis/board/reference" >}}#launch-dialogs) |

#### History Screen Keys

| Key | Action |
|-----|--------|
| `h` / `Escape` | Return to the code browser |
| `q` | Quit |
| `r` | Reload the completed-task list |
| `Tab` | Move focus: task list → Recently Opened → detail pane → task list. While Recently Opened is empty, `Tab` stays on the task list |
| `Left` | Move focus to the list pane; pressed again, switch between the task list and Recently Opened |
| `Right` | Move focus to the detail pane |
| `Up` / `Down` | Move between rows of a list, or between the fields of the detail pane |
| `Enter` | On a list row, show that task; on a detail field, see [History Screen](#history-screen) |
| `v` | Switch the detail pane between the task description and its plan |
| `V` | Open the plan full screen; switch to the plan with `v` first |
| `l` | Open the label filter |
| `a` | Open the QA launch dialog for the task in the detail pane (see [Launching agents](#launching-agents)) |

#### Label Filter Dialog

The search box has focus when the dialog opens, so `o` and `r` type into it.
Press `Down` to reach the label list first.

| Key | Action |
|-----|--------|
| Type | Filter the label list |
| `Enter` / `Space` | Select or clear the focused label |
| `o` | Apply the selection (**OK**) |
| `r` | Clear the filter and show all tasks (**Reset**) |
| `Escape` | Close and keep the previous filter (**Cancel**) |

A task matches when it has at least one of the selected labels. The dialog
shows how many tasks match.

#### Sibling Picker Dialog

| Key | Action |
|-----|--------|
| Type | Filter the siblings by name |
| `Down` | Move from the search box to the list |
| `Enter` | Show the selected sibling |
| `Escape` | Close |

### Layout

- **Left sidebar.** **Recent Files** lists up to 15 files you opened, newest
  first, and is kept in `.aitask-history/recently_opened_files.json`. Below
  it, **Project Files** is a tree of the files git tracks, dotfiles included.
  Directories named `__pycache__`, `node_modules` and `.git` are left out.
  The sidebar is 35 columns wide on terminals of 120 columns or more, 28 on
  terminals of 80 to 119 columns, and 22 on narrower ones.
- **Code pane.** A **Search files...** box sits at the top, then the info bar,
  then the code viewer. The viewer highlights syntax with the Monokai theme
  and shows line numbers and the annotation gutter.
- **Detail pane.** It is hidden at start. Its default width is 30 columns, and
  `D` widens it to half the screen. The code viewer keeps at least 80
  columns, so on a narrow terminal the pane shrinks, and below 15 columns it
  is hidden until there is room.
- **Footer.** It shows the keys available in the focused pane.

The info bar reads
`<file> — <N> lines | Line <n>/<total> | Sel <a>–<b> | <annotation status>`,
with `| mode: wrap` at the end while long lines wrap. The annotation status is
one of:

| Status | Meaning |
|--------|---------|
| `Annotations: Refreshing... (0.0s)` | Shown at the start of a rebuild after `r` or `E`, until the counter below takes over |
| `Annotations: Generating... (<s>s)` | The data is being built; the seconds count up |
| `Annotations: Generated in <s>s` / `Annotations: Refreshed in <s>s` | Shown for 2 seconds after the data is built |
| `Annotations: <date and time>` | When the shown data was generated |
| `Annotations: <date and time> (outdated - r to refresh)` | A commit touched the directory after that time |
| `Annotations: error (<message>)` | Generation failed |

Each task ID in the gutter gets one of 8 colours (cyan, green, yellow,
magenta, blue, red, bright cyan, bright green), assigned in the text order of
the IDs (so `t100` comes before `t99`) and repeating after the eighth.

The detail pane shows the plan of the task on the cursor line, headed
`Plan for t<N>`, or its description, headed `Task t<N>`, when there is no
plan. A selection that covers lines of several tasks lists their IDs instead.
While hidden, the pane does not follow the cursor, and opening another file
empties it. With no file open, or on a line without an annotation, it shows
`Move cursor to an annotated line to see task/plan details`.

### Launching agents

`e` opens a launch dialog titled `Explain <path>`, or
`Explain <path> (lines <a>-<b>)` when lines are selected, that runs
`/aitask-explain` in the agent configured for the
[`explain` operation]({{< relref "/docs/commands/codeagent" >}}#operations).
On the history screen, `a` opens `QA for t<N>`, which runs `/aitask-qa <N>`
with the `qa` operation's agent. Both dialogs work like the board's
[launch dialogs]({{< relref "/docs/tuis/board/reference" >}}#launch-dialogs):
an editable command, an `Agent:` row (the QA dialog also has a `Profile:`
row, because `/aitask-qa` takes an execution profile), a **Direct** tab with
**Run in terminal**, and a **Tmux** tab, when `tmux` is installed, with
**Run in tmux**. The new tmux window is named `agent-explain-<file name>` or
`agent-qa-<N>`. The `n` dialog is described in
[Creating a task from the viewer](#creating-a-task-from-the-viewer).

Before the dialog opens, the code browser checks that the agent's command is
on your `PATH`. When it is not, it shows
`<agent> CLI (<command>) not found in PATH` and opens nothing.

**Run in terminal** opens a terminal emulator (see
[Environment Variables](#environment-variables) for the search order). When
none is found, the code browser suspends and runs the command in its own
terminal. When the agent command cannot be resolved, there is no dialog: the
code browser runs `ait codeagent invoke explain <path>` (or `qa <N>`) in a
terminal emulator, or suspended in its own terminal.

### History Screen

The history screen lists the completed tasks of the project, newest commit
first.

- **Task list (left).** Each row shows the task number and name, the number of
  child tasks, the type, the commit date, the labels, and `[no-code]` when the
  task has no source-code commits. The list loads 20 tasks at a time; select
  `▼ Load more (<N> remaining) ▼` at the bottom for the next 20.
- **Recently Opened (left, above the list).** Up to 10 tasks you viewed,
  kept across sessions in `.aitask-history/recently_opened.json`.
- **Task details (right).** Priority, effort, type, labels, commit date, the
  issue and pull request links, the commits, the affected files, and the
  description, with the plan one `v` away. A child task also gets a
  **Siblings** field, and a parent task a **Children** list.

`Enter` on a detail field:

| Field | Effect |
|-------|--------|
| Issue, Pull Request | Opens the link in your web browser |
| Commit | Opens the commit in your web browser, when the git remote is a recognised host |
| Affected file | Closes the history screen and opens the file in the code browser |
| Child task | Shows the child's details; a `◀ Back to t<N>` field returns |
| Siblings | Opens the sibling picker; `s` does the same while this field has focus |

`h` returns to the history screen where you left it: the selected task, the
scroll position, the loaded chunks, the task or plan view and the label
filter. `H` opens it at a given task instead. Each time the screen opens with
history data older than 5 seconds, it reloads the list in the background, and
shows `History updated` when the set of completed tasks changed.

### Creating a task from the viewer

`n` opens a command dialog titled `Create task — <path> …` with a pre-filled
command, `<project>/.aitask-scripts/aitask_create.sh --file-ref <ref>`, where
`<path>` is the open file relative to the project root. The reference depends
on the selection:

| Viewer state | `--file-ref` value | Dialog title ends with |
|--------------|--------------------|------------------------|
| A selection of two or more lines | `<path>:<start>-<end>` | `(lines <start>-<end>)` |
| A one-line selection, or no selection | `<path>:1-<last line>` (the whole file) | `(full file)` |
| An empty file | `<path>` | the path |
| No file open | none: the command is `aitask_create.sh` alone | the dialog is titled `Create task` |

The command field is editable, so you can add flags such as `--auto-merge`
before running it. The **Direct** tab runs it with **Run in terminal**; the
**Tmux** tab runs it with **Run in tmux**, in a window you choose, and offers
`create-<file name>` (`create-task` when no file is open) as the name for a new window. When the interactive
create flow reaches the description step, it prints
`Pre-populated file references: <ref>`. The
[Creating Tasks from Code]({{< relref "/docs/workflows/create-tasks-from-code" >}})
workflow walks through the rest, and [`ait create`]({{< relref "/docs/commands/task-management" >}}#folding-tasks-that-reference-the-same-files)
describes how overlapping pending tasks are found and folded.

### Opening a file at a line range

`ait codebrowser --focus <path>[:<range>]` starts the codebrowser on `<path>`,
relative to the project root, where `<range>` is `N`, `N-M` or several ranges
joined with `^` (the [`file_references`]({{< relref "/docs/development/task-format" >}}#frontmatter-fields)
syntax). The board's **File Refs** row opens a reference the same way, in a
codebrowser that is already running when there is one (see the
[board reference]({{< relref "/docs/tuis/board/reference" >}}#opening-file-references)).

The viewer holds one contiguous selection, so several ranges are shown as one
span from the lowest start to the highest end, whatever their order and even
when they overlap: `10-20^30-40` and `30-40^10-20` both select lines 10 to 40,
and `10-100^20-30` selects lines 10 to 100. A range is selected with the cursor on its last line; a single line `N`
puts the cursor on line `N` with nothing selected. Line numbers past the end of
the file are clamped to its last line. A path outside the project, a path that
is not a file, or a malformed range leaves the view unchanged and shows a
warning.

### Annotation Data Pipeline

The codebrowser uses the same explain data as [`/aitask-explain`]({{< relref "/docs/skills/aitask-explain" >}}):

1. When you open a file, the codebrowser looks for saved explain data for the file's directory.
2. When there is none, it runs the explain extractor on the files directly in that directory, not its subdirectories, reading at most the last 30 commits of each file.
3. The result is saved under `.aitask-explain/codebrowser/<dir_key>__<timestamp>/`:
   - `reference.yaml` lists, for each file, its commits (hash, date, author, message and task) and its line ranges, each with its start and end line and, when the commit that last changed those lines (from `git blame`) is one of the listed commits, that commit's number and task ID;
   - `files.txt` lists the analysed files;
   - `tasks/` and `plans/` hold copies of the task and plan files.
4. The line ranges in `reference.yaml` become the task IDs in the gutter.

`r` deletes the directory's saved data and builds it again.

The `dir_key` identifies the source directory: its path with `/` replaced by `__` (e.g., `src__billing` for `src/billing/`). Root-level files use the key `_root_`.

### Explain Run Management

Explain data generated by the codebrowser is stored under `.aitask-explain/codebrowser/`, separate from top-level `/aitask-explain` runs. On startup, the codebrowser deletes older runs and keeps only the newest run for each directory key.

You can also manage runs manually:

```bash
# List all runs (top-level and codebrowser)
ait explain-runs --list

# Interactive deletion with fzf
ait explain-runs

# Remove stale runs (keep newest per source directory)
ait explain-runs --cleanup-stale
```

See [`ait explain-runs` and `ait explain-cleanup`]({{< relref "/docs/commands/explain" >}}) for the full command reference.

### Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `TERMINAL` | searched for, see below | Terminal emulator that **Run in terminal** opens |
| `EDITOR` | `nano` | Editor that `E` opens |
| `AIT_PYTHON` | not set | Python interpreter to run the code browser with |
| `AIT_SKIP_TERMINAL_CHECK` | not set | `1` turns off the warning about a terminal with limited capabilities |

**Terminal search order:** `$TERMINAL`, then `alacritty`, `kitty`, `ghostty`, `foot`, `x-terminal-emulator`, `xdg-terminal-exec`, `gnome-terminal`, `konsole`, `xfce4-terminal`, `lxterminal`, `mate-terminal`, `xterm`.

**Python search order:** `$AIT_PYTHON`, then `~/.aitask/venv/bin/python`,
then `~/.aitask/bin/python3`, then `python3` on your `PATH`. The code browser
skips the automatic PyPy fast path that `ait board` uses and ignores
`AIT_USE_PYPY`; an `AIT_PYTHON` that names a PyPy interpreter is still used.

### Requirements

- Python 3.11 or newer, with the `textual` and `pyyaml` packages. When either
  is missing, `ait codebrowser` stops with
  `Missing Python packages: <names>. Run 'ait setup' to install all dependencies.`
  [`ait setup`]({{< relref "/docs/commands/setup-install" >}}) installs them.
- A git repository. Started outside one, the sidebar shows
  `Error: not inside a git repository` and there is no file tree or search
  box.
- A capable terminal. On a legacy terminal, the code browser warns before it
  starts.

---

**Next:** [Settings]({{< relref "/docs/tuis/settings" >}}): the configuration editor for agents, models and profiles.
