---
title: "/aitask-explain"
linkTitle: "/aitask-explain"
weight: 55
description: "Explain files: functionality, usage examples, and code evolution traced through aitasks"
maturity: [stable]
depth: [intermediate]
---

Explain files in the project by providing detailed analysis of their functionality, real usage examples from the codebase, and code evolution history traced through aitask and aiplan records. The unique value of this skill is answering not just "what does this code do" but "why does it exist and how did it get here" — by connecting code sections back to the tasks that motivated each change and the plan notes that document the reasoning.

**Usage:**
```
/aitask-explain                     # Interactive: select files and analysis mode
/aitask-explain path/to/file.sh     # Direct: explain a specific file
/aitask-explain src/app.py:10-50    # Direct: focus the explanation on lines 10-50
/aitask-explain src/lib/            # Direct: explain all git-tracked files in a directory
```

> **Note:** Must be run from the project root directory. See [Skills overview](..) for details.

## Step-by-Step

1. **File selection** — Choose files via three methods: reuse data from a previous explain run, search the project using the file-select interface, or enter file/directory paths directly. Directories are automatically expanded to all git-tracked text files within them
2. **Mode selection** — Choose one or more analysis modes (multi-select): Functionality (what the code does), Usage examples (how it is used in the project), Code evolution (how it changed over time, traced through commits and aitasks)
3. **Generate reference data** — Gathers the last 50 commits of each file (following renames) and the commit that last touched each line, extracts associated task and plan files, and produces a structured `reference.yaml` that groups lines into ranges and maps each range to the commit that last touched it and that commit's task. Each run creates an isolated directory under `.aitask-explain/<dir_key>__<timestamp>/`, where `dir_key` is the analyzed files' common parent directory with `/` replaced by `__` (e.g., `src__billing` for files under `src/billing/`; `_root_` when they share no directory). Stale runs for the same source directory are automatically cleaned up
4. **Analysis and explanation** — Functionality covers purpose, key components, data flow, error handling, and design patterns. Usage examples searches the project for real imports, references, and call sites. Code evolution presents a newest-first narrative of how the code evolved, citing specific commits and linking to the tasks and plan notes that motivated each change
5. **Interactive follow-up** — Ask about specific code sections (by line range, function name, or description), switch analysis modes, or analyze different files. Reference data is reused across follow-ups within the same session
6. **Cleanup** — Choose to delete the run directory or keep it for reuse in future sessions

## Key Capabilities

- **Three analysis modes** — Functionality, usage examples, and code evolution can be selected individually or combined. Multi-select lets you get a complete picture in one pass
- **Line-to-task tracing** — The `reference.yaml` maps every line of code to the commit that last touched it, and from there to the aitask that motivated the change. This lets code evolution mode explain not just what changed but why, citing the original task description and plan notes
- **Run reuse** — Generated reference data is stored in `.aitask-explain/<dir_key>__<timestamp>/` and can be reused across sessions. When you return to a file, select "Use existing analysis" to skip regeneration. Data can also be refreshed if the file has changed
- **Directory expansion** — Passing a directory path expands to all git-tracked text files within it, making it easy to explain entire modules at once
- **Interactive drill-down** — After the initial explanation, ask targeted questions about specific code sections. The skill uses the line-range-to-commit mapping from `reference.yaml` to provide historically-grounded answers

## File Selection

When no file paths are provided as arguments, the skill offers three file selection methods. If previous analysis runs exist, you can choose **Use existing analysis** to reuse cached reference data. Otherwise (or in addition), you can:

- **Search for files** — An interactive search interface (powered by `user-file-select`) with three modes:
  - **Keyword search** — Search file contents for specific terms or patterns
  - **Name search** — Fuzzy-match against file names across the project
  - **Functionality search** — Describe what the code does and let the agent find matching files
- **Enter paths directly** — Type file or directory paths manually

The same file search interface is also available in [`/aitask-explore`](../aitask-explore/).

## Run Management

Run data is stored under `.aitask-explain/` with one directory per run, using the naming convention `<dir_key>__<timestamp>` (e.g., `src__billing__20260226_155403`). The `dir_key` identifies the source directory that was analyzed, allowing cleanup tools to identify and remove older runs for the same source. Each directory contains `files.txt` (analyzed files), `reference.yaml`, and `tasks/` + `plans/` subdirectories with extracted aitask and aiplan files. For each file, `reference.yaml` holds a commit timeline, newest first, and the file's contiguous line ranges, each mapped to the commit that last touched it and to that commit's task. Codebrowser runs are stored under `.aitask-explain/codebrowser/` with the same structure.

Stale runs (older runs for the same source directory) are automatically cleaned up when new analysis data is generated, and the code browser removes its own stale runs under `.aitask-explain/codebrowser/` when it starts. You can also trigger cleanup manually with [`ait explain-runs`]({{< relref "/docs/commands/explain" >}}):

```bash
# List all runs (top-level and codebrowser)
ait explain-runs --list

# Interactive deletion with fzf
ait explain-runs

# Delete a specific run
ait explain-runs --delete .aitask-explain/src__billing__20260226_155403

# Delete all runs
ait explain-runs --delete-all

# Remove stale runs (keep newest per source directory)
ait explain-runs --cleanup-stale
```

## Visual Browsing

The [code browser TUI]({{< relref "/docs/tuis/codebrowser" >}}) (`ait codebrowser`) provides a visual interface for browsing files with explain annotations rendered as a color-coded gutter. Press `e` in the code browser to launch a full `/aitask-explain` session for the current file and selected lines.

## Workflows

For a full workflow guide covering use cases and the cognitive debt framing, see [Understanding Code with Explain](../../workflows/explain/).
