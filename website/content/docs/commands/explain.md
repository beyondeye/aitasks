---
title: "Explain Utilities"
linkTitle: "Explain"
weight: 35
description: "ait explain-runs and ait explain-cleanup commands"
depth: [intermediate]
---

## ait explain-runs

Manage aitask-explain run directories. The `/aitask-explain` skill generates reference data (git history analysis, task/plan mappings) in directories under `.aitask-explain/`. Over time these accumulate. Use `ait explain-runs` to list, inspect, and clean up old run data.

**Interactive mode** (default — requires fzf):

```bash
ait explain-runs
```

Presents a list of all existing runs (both top-level and codebrowser) with file counts and previews. Select a run to delete it, or choose "Delete ALL runs" to remove everything. Confirmation is required before deletion.

**Batch mode** (CLI flags):

```bash
ait explain-runs --list                                              # List all runs with their files
ait explain-runs --delete .aitask-explain/src__billing__20260226_155403    # Delete a specific run
ait explain-runs --delete-all                                         # Delete all runs
ait explain-runs --cleanup-stale                                      # Remove stale runs (keep newest per source)
```

| Option | Description |
|--------|-------------|
| `--list` | List all runs with their associated files (top-level and codebrowser sections) |
| `--delete RUN_DIR` | Delete a specific run directory (must be under `.aitask-explain/`) |
| `--delete-all` | Delete all run directories |
| `--cleanup-stale` | Remove stale runs, keeping only the newest per source directory (delegates to `ait explain-cleanup --all`) |
| (no flags) | Interactive mode using fzf |

**Run directory naming:**

Run directories use the format `<dir_key>__<timestamp>`, where `dir_key` is the analyzed files' common parent directory with `/` replaced by `__` (e.g., `src__billing` for files under `src/billing/`, `_root_` when they share no directory) and `timestamp` is `YYYYMMDD_HHMMSS`. This naming allows the cleanup tools to identify which runs correspond to the same source directory and remove older duplicates.

**Run directory structure:**

Each run is stored as `.aitask-explain/<dir_key>__<timestamp>/` and contains:
- `files.txt` — list of files that were analyzed
- `reference.yaml` — structured line-to-commit-to-task mapping
- `tasks/` and `plans/` — extracted task and plan files for context

Codebrowser runs are stored under `.aitask-explain/codebrowser/<dir_key>__<timestamp>/` with the same structure. See the [Code Browser documentation]({{< relref "/docs/tuis/codebrowser" >}}) for details on how annotations are displayed.

**Safety:**
- The `--delete` option validates that the target path is under `.aitask-explain/` before removing
- The `.aitask-explain/` parent directory is automatically removed if empty after deletion
- Interactive mode requires explicit confirmation before any deletion

## ait explain-cleanup

Remove stale aitask-explain run directories, keeping only the newest run per source directory key. This prevents disk usage from growing unboundedly as new analysis runs are generated.

Stale cleanup also happens automatically: the `/aitask-explain` skill cleans `.aitask-explain/` each time it generates new data, and the code browser cleans `.aitask-explain/codebrowser/` when it starts. This command is for manual cleanup or automation.

```bash
ait explain-cleanup --all                                   # Clean both top-level and codebrowser runs
ait explain-cleanup --target .aitask-explain/codebrowser          # Clean only codebrowser runs
ait explain-cleanup --dry-run --all                          # Preview what would be removed
ait explain-cleanup --all --quiet                            # Silent mode for automation
```

| Option | Description |
|--------|-------------|
| `--target DIR` | Clean a specific directory (default: `.aitask-explain/`) |
| `--all` | Clean both `.aitask-explain/` (top-level) and `.aitask-explain/codebrowser/` |
| `--dry-run` | Show what would be removed without deleting |
| `--quiet` | Suppress informational output |

**How it works:**

The script groups run directories by their `dir_key` (the part before `__<timestamp>`). For each group, it keeps the newest run (highest timestamp) and removes all older ones. Directories without the expected naming pattern or without `files.txt`/`raw_data.txt` are skipped.

---

**Next:** [Sync]({{< relref "/docs/commands/sync" >}})
