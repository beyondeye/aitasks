---
title: "Who Edits"
linkTitle: "Who Edits"
weight: 37
description: "ait who-edits shows which agent sessions have been changing a file"
depth: [advanced]
---

## ait who-edits

When several agents share one checkout, `git status` tells you that a file changed but not who changed it. `ait who-edits` lists what is known about one file, so you know whom to ask before you edit or commit it.

```bash
ait who-edits -- src/extra.py            # offline, writes nothing
ait who-edits --fetch -- src/extra.py    # also reads the task locks on the remote
```

The path is relative to your current directory. The file may be deleted or not exist yet.

```text
src/extra.py   (checkout /home/me/proj)
Git now:  modified, not staged

Observed edits
  t42_3  probably   Claude Code, session 1a2b3c4d, 4 min ago, still running
         reason: remote locks not checked (use --fetch)
  no task           Codex, session …9f8e7d6c, 2 h ago, ended
         reason: it held no task lock at the time
Declared in plans
  t51    approved target, declared 1 h ago
  t52    proposed: was approved, but the plan has changed since, declared 3 h ago
  (declarations do not record which checkout they mean)
Possible merge overlap
  t60    changed in aiwork/t60_parser (from Git, not an observed edit)

Not covered: shell edits, other agents, sessions without the hook.
No entry here does not mean the file is free. A commit of this file
includes every session's changes in it.
```

Each part comes from its own source, and none of them changes another:

| Part | Source |
|---|---|
| Git now | The file's Git state in this checkout |
| Observed edits | Edits recorded by the Claude Code and Codex hooks, latest first. Nothing appears here until you [turn it on](#turn-edit-capture-on-or-off) |
| Declared in plans | Files that tasks said they will edit. Only `approved target` stands for an approved plan as it is now; `proposed` gives the reason it is weaker |
| Possible merge overlap | Other task worktrees where this file differs, committed or not. `?` in place of a task means that the worktree's task could not be confirmed |
| Could not be read | Damaged or unreadable records. Shown only when there are some |

The answer is advice. It blocks nothing, and it never gives permission to stage, overwrite or revert another session's work.

## Supported agents

| | Claude Code | Codex | OpenCode |
|---|---|---|---|
| Recorded | `Edit`, `Write` | `apply_patch`: add, change, delete and move, several files at once | Not supported |
| Checked live with | 2.1.354 | 0.179.0 | |
| Turned on by | `ait setup --with-edit-capture`, or the question in `ait setup` | `ait setup --with-codex-edit-capture`, then accept the hook in Codex | |
| Time added to an edit, measured live | About 0.2 seconds | Not measured | |
| Run time of the hook alone, measured offline | | Up to about 0.2 seconds for one file, 0.4 seconds for 50 files | |

OpenCode sessions normally share one background process, so an edit cannot be matched to the pane it came from.

## Turn edit capture on or off

Capture is off until you turn it on, for each agent separately. To turn it off for one session only, start the agent with `AIT_EDIT_CAPTURE=0` in its environment.

### Claude Code

When you run `ait setup` in a terminal and the hook is missing, it asks "Enable edit capture for ait who-edits?", right after the session hook question. The default is No, and a run without a terminal never adds the hook. The answer is not remembered, so the next `ait setup` asks again. These commands change only the hook and skip every other setup step:

```bash
ait setup --with-edit-capture      # add the hook
ait setup --edit-capture-status    # installed, missing, disabled, ambiguous or invalid
ait setup --no-edit-capture        # remove it; recorded edits are kept
```

The hook goes into `.claude/settings.json`, which a project normally commits, so the choice applies to everyone who uses the project. The three commands above never commit it; a full `ait setup` includes it when it asks about committing framework files. Claude Code sessions started afterwards use the hook.

The status is `disabled` when the hook is installed but `disableAllHooks` is set. Nothing is recorded until that setting is removed.

Setup recognizes only the exact entry it installs. If an entry runs the same script but was changed, for example with another timeout, setup names its position and leaves the file as it is. An entry that runs another project's copy of the script is ignored. If another program keeps changing the settings file at the same moment, setup writes nothing and asks you to try again.

### Codex

```bash
ait setup --with-codex-edit-capture      # add the hook
ait setup --codex-edit-capture-status    # the same status words as above
ait setup --no-codex-edit-capture        # remove it; recorded edits are kept
```

The hook goes into `.codex/config.toml`, which is normally committed too. The file must exist already; a full `ait setup` with Codex installed creates it.

Codex runs the hook only after you accept it. The next time Codex starts in the project, it shows "Hooks need review" and waits for your answer. An agent that the framework started waits there too, and everyone who uses the project gets the question. Choose *Review hooks* to look at the hook first. Nothing is recorded until you accept it. If you continue without accepting, you can manage the hook later with `/hooks` in Codex. The status `installed` means only that the entry is in the file. Setup cannot see whether you accepted it.

The status is `disabled` when the project's file sets `hooks = false` under `[features]`. Setup never reads or changes your own Codex folder.

These commands add and remove only the lines of the hook, so your comments and other settings stay. They leave the file alone if the entry was changed, if `.codex/hooks.json` runs the same script, or if a link leads from `.codex` or one of these files to a place outside the project.

### What is stored

After each successful edit, the hook stores the path of every changed file, the tool, the time, the session id, the machine name, the agent's process id and start time, and the task it appears to work on. It never stores file content, patches or prompts. Records stay on your machine in `.aitask-gates/`, which Git ignores. If the hook cannot record one, the edit still succeeds.

## Before you commit

1. Run `ait who-edits --fetch -- <file>` for a changed file you do not recognize.
2. Another session that is still running may be in the middle of its work. Ask its agent, or wait.
3. If two sessions changed the same file, a commit of that file contains both changes. The command cannot separate lines.
4. If nothing is listed, the change may come from a shell command, an editor or an agent without the hook. Look at the diff before you decide.

## How a task is named

| Shown | Meaning |
|---|---|
| `confirmed` | Three sources name this task: the remote's history of [task locks]({{< relref "/docs/commands/lock" >}}) at the time of the edit, the lock seen during the edit, and the record that the [session hook]({{< relref "/docs/commands/setup-install#session-hooks" >}}) made when the session started. Needs `--fetch` |
| `probably` | A task lock points to this task, but one of those is missing, unclear or different. The reason is on the next line |
| `no task` | A session made the edit, but no single task can be named |

After you switch a session to another task, its earlier edits keep the earlier task. Its later edits stay `probably`, because the session's record still names the first task.

`--fetch` reads the task locks from the remote. It may download Git objects, but it moves no branch or tracking ref. Each network step stops after five seconds. If the remote cannot be read, the answer falls back to what is known locally and says so.

## Limits

- Only the tools under [Supported agents](#supported-agents) are recorded. Shell commands, editors and OpenCode are not.
- A Codex patch that fails is not recorded.
- Start Codex through `ait` to get task names. A plain `codex` started by hand can run through a background service that several panes share. Its edits are then listed without a task.
- Edits in a task's own worktree are not recorded. Ask from that worktree, or look under *Possible merge overlap*.
- Task and plan files are not covered.
- Naming a task needs Linux. On macOS an edit is listed without a task.
- Naming was checked live in interactive sessions with the versions in the table. The command relies on the agent reporting each edit once and before it continues. It would not recognize a repeated report: that would look like a new edit.
- Writing a file without changing it counts as an edit.

## Exit status

| Status | Meaning |
|---|---|
| 0 | An answer was printed, whatever it says |
| 1 | The main checkout could not be found |
| 2 | Wrong usage: no path, several paths, a directory, or a path outside the repository or inside Git's own or the task data |
