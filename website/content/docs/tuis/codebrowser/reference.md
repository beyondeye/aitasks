---
title: "Feature Reference"
linkTitle: "Reference"
weight: 20
description: "Keyboard shortcuts, annotation pipeline, and technical details"
maturity: [stable]
depth: [advanced]
---

### Keyboard Shortcuts

#### Application

| Key | Action | Context |
|-----|--------|---------|
| `q` | Quit the application | Global |
| `r` | Refresh explain annotations for current file's directory | Global |
| `t` | Toggle annotation gutter visibility | Global |
| `g` | Open go-to-line dialog | Global |
| `e` | Launch the configured code agent for explain on the current file | Global |
| `E` | Open the current file in `$EDITOR` (suspends the TUI; resumes on exit) | Global |
| `d` | Toggle detail pane visibility | Global |
| `D` | Toggle detail pane between default and expanded width | Global |
| `h` | Toggle completed tasks history view | Global |
| `H` | Open history screen navigated to the task at cursor | Global (requires annotated line) |
| `Tab` | Cycle focus between file tree, code viewer, and detail pane | Global |

#### History Screen

| Key | Action | Context |
|-----|--------|---------|
| `h` / `Escape` | Return to code browser | History screen |
| `v` | Toggle task/plan content view | History screen |
| `l` | Open label filter dialog | History screen |
| `Tab` | Cycle focus between list and detail panes | History screen |
| `Left` | Move focus to list pane (cycles task list / recently opened) | History screen |
| `Right` | Move focus to detail pane | History screen |
| `Up` / `Down` | Navigate between focusable fields | History detail |
| `Enter` | Open link, select task, or navigate to file (context-dependent) | History detail |
| `s` | Open sibling task picker (on child tasks) | History detail |
| `a` | Launch QA agent for the selected task | History detail |

#### Label Filter Dialog

| Key | Action | Context |
|-----|--------|---------|
| `Escape` | Cancel and close dialog | Dialog |
| `o` | Confirm selection (OK) | Dialog |
| `r` | Reset filter (show all) | Dialog |

#### Sibling Picker Dialog

| Key | Action | Context |
|-----|--------|---------|
| `Escape` | Cancel and close dialog | Dialog |
| `Enter` | Select sibling task | Dialog |

#### Code Viewer

| Key | Action | Context |
|-----|--------|---------|
| `Up` | Move cursor up one line | Code viewer |
| `Down` | Move cursor down one line | Code viewer |
| `Shift+Up` | Extend selection upward | Code viewer |
| `Shift+Down` | Extend selection downward | Code viewer |
| `Escape` | Clear selection | Code viewer |
| `n` | Create a task with `file_references` seeded from the selection or the whole file (see [Creating a task from the viewer](#creating-a-task-from-the-viewer)) | Code viewer |
| `PageUp` | Move cursor up by one screen | Code viewer |
| `PageDown` | Move cursor down by one screen | Code viewer |

#### Go-to-Line Dialog

| Key | Action | Context |
|-----|--------|---------|
| `Enter` | Jump to entered line number | Dialog |
| `Escape` | Cancel and close dialog | Dialog |

#### Mouse Interactions

| Action | Effect |
|--------|--------|
| Click on file tree entry | Select and open file |
| Click in code viewer | Position cursor at clicked line |
| Drag in code viewer | Select line range |
| Scroll wheel in code viewer | Scroll content |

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
`create-<file name>` (`create-task` when no file is open) as the name for a new window. The interactive create flow
then starts with a `Pre-populated file references: <ref>` line. The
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

The codebrowser uses the same explain data pipeline as [`/aitask-explain`]({{< relref "/docs/skills/aitask-explain" >}}):

1. When a file is selected, the `ExplainManager` checks for cached explain data for the file's directory
2. If no cache exists, it runs `aitask_explain_extract_raw_data.sh --gather --source-key <dir_key>` targeting direct child files of the directory
3. Output is stored under `.aitask-explain/codebrowser/<dir_key>__<timestamp>/` containing:
   - `reference.yaml` — Structured line-to-commit-to-task mapping
   - `files.txt` — List of analyzed files
   - `tasks/` and `plans/` — Extracted task and plan files for context
4. `reference.yaml` is parsed to build annotation ranges (start line, end line, task IDs, commit hashes)
5. Annotations are rendered as color-coded task IDs in the gutter column of the code viewer

The `dir_key` identifies the source directory: its path with `/` replaced by `__` (e.g., `src__billing` for `src/billing/`). Root-level files use the key `_root_`.

### Explain Run Management

Explain data generated by the codebrowser is stored under `.aitask-explain/codebrowser/`, separate from top-level `/aitask-explain` runs. On startup, the codebrowser cleans up stale runs — for each directory key, only the newest run is kept.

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
| `TERMINAL` | Auto-detected | Terminal emulator for launching code agents (when pressing `e` or `a`) |
| `PYTHON` | `python3` | Python interpreter (used by launcher if shared venv is unavailable) |

**Terminal auto-detection order:** `$TERMINAL`, then `alacritty`, `kitty`, `ghostty`, `foot`, `x-terminal-emulator`, `xdg-terminal-exec`, `gnome-terminal`, `konsole`, `xfce4-terminal`, `lxterminal`, `mate-terminal`, `xterm`.

### Requirements

- Python venv at `~/.aitask/venv/` with packages: `textual`, `pyyaml`
- Falls back to system `python3` if venv not found (warns about missing packages)
- Git repository (uses `git rev-parse --show-toplevel` and `git ls-files`)
- Checks terminal capabilities and warns on legacy terminals

---

**Next:** [Settings](../../settings/) — the configuration editor for agents, models, and profiles.
