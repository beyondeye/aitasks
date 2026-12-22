---
title: "Framework Architecture"
linkTitle: "Architecture"
weight: 5
description: "How the ait dispatcher, the directory layout, the shared shell libraries and the task ID, lock and data branches fit together"
depth: [advanced]
---

## Dispatcher

The `ait` script in the project root is the single entry point. Most subcommands run one script under `.aitask-scripts/`; for example, `ait zip-old` runs `.aitask-scripts/aitask_zip_old.sh` with the remaining arguments. A few are handled inside `ait` itself: `ait git` goes through a gateway in `lib/task_utils.sh` (see [Task data branch](#task-data-branch)), `ait crew <verb>` runs one `aitask_crew_<verb>.sh` script per verb, and `ait stats tui` runs the same script as `ait stats-tui`. The `case` statement in `ait` is the complete list.

## Directory layout

| Directory | Purpose |
|-----------|---------|
| `.aitask-scripts/` | All framework scripts (`aitask_*.sh`) |
| `.aitask-scripts/lib/` | Shared library scripts sourced by the main scripts |
| `.claude/skills/aitask-*` | Primary skill definitions (`SKILL.md` files) |
| `aitasks/` | Active task files (`t<N>_name.md`) and child task directories (`t<N>/`) |
| `aitasks/new/` | Draft task files (gitignored, local only) |
| `aiplans/` | Active plan files (`p<N>_name.md`) and child plan directories (`p<N>/`) |
| `aitasks/archived/` | Completed task files and child directories |
| `aitasks/archived/_b<N>/` | Numbered archive bundles (`old<M>.tar.zst`), see [Archive Storage]({{< relref "/docs/development/task-format#archive-storage" >}}) for the numbering |
| `aiplans/archived/` | Completed plan files and child directories, bundled the same way |
| `aitasks/metadata/` | Configuration: `labels.txt`, `task_types.txt`, `emails.txt`, `profiles/` |
| `aireviewguides/` | Review guide files, vocabulary metadata and environment subdirectories |

## Library scripts

The shared shell libraries in `.aitask-scripts/lib/` are sourced by the main scripts. Each one is safe to source more than once.

### lib/task_utils.sh

Task and plan file resolution. It sources `terminal_compat.sh` itself.

Directory variables, which you can override before sourcing:

- `TASK_DIR`: active task directory (default `aitasks`)
- `ARCHIVED_DIR`: archived task directory (default `aitasks/archived`)
- `PLAN_DIR`: active plan directory (default `aiplans`)
- `ARCHIVED_PLAN_DIR`: archived plan directory (default `aiplans/archived`)

Functions:

- `resolve_task_file(task_id)`: finds a task file by number (`"53"` or `"53_6"`). It searches the active directory first, then archived loose files, then the archive bundles by the [archive read rule](#libarchive_scansh): the numbered bundle, the `.tar.gz` bundle at the same path, then `old.tar.zst` and `old.tar.gz`. It exits with an error when no file is found or when several files match.
- `task_file_is_active(task_id, task_file)`: succeeds only when `task_file` (as returned by `resolve_task_file`) lies in the active tree: `$TASK_DIR` for a parent, `$TASK_DIR/t<parent>` for a child. A loose archived file or a file extracted from a numbered archive fails. Directories are compared by identity, so a trailing slash in `TASK_DIR` does not change the answer. Writers that must not touch archived tasks (`ait attach add`, `ait artifact create`) use it to refuse them.
- `resolve_plan_file(task_id)`: finds the plan file that matches a task, by turning the `t` prefix into `p` (`t53_name.md` → `p53_name.md`). It searches the same places as `resolve_task_file` and prints an empty string when there is none.
- `extract_issue_url(file_path)`: prints the `issue:` field from a task file's YAML frontmatter, or an empty string.
- `extract_final_implementation_notes(plan_path)`: prints the `## Final Implementation Notes` section of a plan file, up to the next `##` heading, with leading and trailing blank lines trimmed.
- `task_git(args...)`: runs a git command against the task data: `git -C .aitask-data <args>` when task data lives on its own branch, plain `git <args>` otherwise. When task data has its own branch and its worktree is stopped in the middle of a rebase, merge, cherry-pick, revert or bisect, it runs only read-only commands and the recovery commands (such as `rebase --abort` or `merge --abort`) and refuses the rest; [`ait git-health`]({{< relref "/docs/commands/sync#ait-git-health" >}}) diagnoses that state. `ait git` uses the same routing with more rules on top (see [Task data branch](#task-data-branch)).

### lib/archive_utils.sh

Archive path computation for the numbered archive scheme.

- `archive_bundle(task_id)`: the bundle number, `task_id / 100`.
- `archive_dir(bundle)`: the directory number, `bundle / 10`.
- `archive_path_for_id(task_id, archived_dir)`: the full archive path for a task ID; task 150 in `aitasks/archived` gives `aitasks/archived/_b0/old1.tar.zst`.

### lib/archive_scan.sh

Archive scanning across every location a task can be in.

The functions below and `resolve_task_file` / `resolve_plan_file` in `lib/task_utils.sh` read archives by one rule. They read every archive that exists: the numbered bundles in both formats, `old.tar.zst` and `old.tar.gz`. A lookup tries, in this order:

1. the numbered bundle `_b<D>/old<N>.tar.zst`, then the `.tar.gz` bundle at the same path;
2. the legacy `old.tar.zst`, then `old.tar.gz`.

It returns the first match, so the `.tar.zst` copy of a file wins when both bundles hold it. An iteration reads both bundles of a pair but skips a file in the `.tar.gz` bundle that the `.tar.zst` bundle also holds, so it reports each file once.

The Python reader, `lib/archive_iter.py`, follows the same rule. A file in a `.tar.zst` bundle hides its `.tar.gz` copy only when the `.tar.zst` copy was read in full, so a file that cannot be read from a damaged `.tar.zst` bundle is still read from its `.tar.gz` copy.

- `scan_max_task_id(task_dir, archived_dir)`: the highest task number across active files, archived loose files and every archive, or `0` when there are none.
- `search_archived_task(task_num, archived_dir)`: looks a task up by the rule above, starting with the numbered bundle computed from its number. It prints `ARCHIVED_TASK_ARCHIVE:<archive_path>:<match>` or `NOT_FOUND`.
- `iter_all_archived_files(archived_dir, callback_cmd)`: calls `callback_cmd <archive_path> <filename_in_tar>` once for every file in every archive, by the rule above.

### lib/terminal_compat.sh

Terminal capability detection and colored output.

Color variables: `RED`, `GREEN`, `YELLOW`, `BLUE` and `NC` (no color), as ANSI escape codes.

Logging functions:

- `die(message)`: prints a red error to stderr and exits 1.
- `info(message)`: prints a blue informational message.
- `success(message)`: prints a green success message.
- `warn(message)`: prints a yellow warning to stderr.

Detection functions:

- `ait_check_terminal_capable()`: returns 0 when the terminal supports modern features (TUI, true color). It checks `COLORTERM`, `WT_SESSION`, `TERM_PROGRAM`, `TERM` and whether it runs under tmux or screen, and caches the answer in `AIT_TERMINAL_CAPABLE`.
- `ait_is_wsl()`: returns 0 under Windows Subsystem for Linux.
- `ait_warn_if_incapable_terminal()`: when the capability check fails, prints suggestions for a more capable terminal, with WSL-specific advice under WSL. `AIT_SKIP_TERMINAL_CHECK=1` turns it off.

## Task IDs

New parent tasks get their numbers from a counter, so checkouts that share the counter never hand out the same ID. The counter is a single file, `next_id.txt`, on its own branch, `aitask-ids`. `aitask_create.sh` claims a number when it finalizes a draft, through `.aitask-scripts/aitask_claim_id.sh`, which `ait` does not expose as a subcommand.

- With a git remote named `origin`, the counter is the `aitask-ids` branch on `origin`, shared by every checkout of that remote, and a claim is a compare-and-swap: the new counter value is pushed as a commit, and a push that is not a fast-forward is rejected because another machine claimed first. The claim then tries again after a random wait, and fails after 5 attempts in total.
- Without `origin`, the counter is a local branch, created on the first claim, and it covers only that checkout. When `origin` is added later and has no `aitask-ids` branch yet, the next claim publishes the local branch there. When `origin` already has one, claims use that remote counter from then on, and the local branch's value is not carried over.
- `ait setup` creates the branch with the counter set one above the highest existing task number, so a new project starts at t1.
- Child tasks do not use the counter. A new child gets the next number after the highest child of that parent found among its active children, its archived children and the parent's compressed archive. The parent number keeps child numbers unique across the project, and a per-parent lock stops two child creations on the same machine from racing.

## Task locks

A task lock records which agent session is working on a task, so that no other session takes the same task. Locks need a git remote named `origin`. Without it, taking or releasing a lock (by `ait lock` or by a pick) does nothing and succeeds, `ait lock --check` reports every task as free, and `ait lock --init` fails. With `origin`, locks live on their own orphan branch, `aitask-locks`, as one `t<id>_lock.yaml` file per task holding the owner's email, the time, the hostname and, where it is available, the process ID of the session that holds it. Taking or releasing a lock is one commit pushed to that branch, with the same compare-and-swap as the ID counter.

With `origin`, a pick takes the lock when it sets the task to Implementing, and archiving or aborting the task releases it. [`ait lock`]({{< relref "/docs/commands/lock" >}}) is the command for locks; its page lists the options, what happens when a pick meets a lock that is already held, and the stale-lock cleanup and its exit codes. `ait setup` creates the branch.

## Task data branch

When `ait setup` enables it, task and plan files live on an orphan branch, `aitask-data`, instead of the code branch, so task updates never touch the code history.

- The branch holds everything under `aitasks/` and `aiplans/`.
- A permanent git worktree at `.aitask-data/` checks the branch out.
- The symlinks `aitasks → .aitask-data/aitasks` and `aiplans → .aitask-data/aiplans` keep every path the same as without the branch.
- `ait git` and `task_git()` in `lib/task_utils.sh` share the routing: `git -C .aitask-data` with the data branch, plain `git` without it.
- `ait git` adds rules on top. It refuses a global option that points git at another repository (for example `./ait git -C . status`); use plain `git` for that. `ait git pull` and `ait git push` run dedicated handlers instead of plain `git pull` and `git push`, described in [`ait git push`]({{< relref "/docs/commands/sync#ait-git-push" >}}) and [`ait git pull`]({{< relref "/docs/commands/sync#ait-git-pull" >}}).

[Git branching model]({{< relref "/docs/concepts/git-branching-model" >}}) explains why the branches are kept apart and how `./ait git` decides where a command goes.
