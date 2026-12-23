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
  no task           Claude Code, session 9f8e7d6c, 2 h ago, ended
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
| Observed edits | Edits recorded by the Claude Code hook, latest first. Nothing appears here until you [turn it on](#turn-edit-capture-on-or-off) |
| Declared in plans | Files that tasks said they will edit. Only `approved target` stands for an approved plan as it is now; `proposed` gives the reason it is weaker |
| Possible merge overlap | Other task worktrees where this file differs, committed or not. `?` in place of a task means that the worktree's task could not be confirmed |
| Could not be read | Damaged or unreadable records. Shown only when there are some |

The answer is advice. It blocks nothing, and it never gives permission to stage, overwrite or revert another session's work.

## Turn edit capture on or off

Capture is off until you turn it on. When you run `ait setup` in a terminal and the hook is missing, it asks "Enable edit capture for ait who-edits?", right after the session hook question. The default is No, and a run without a terminal never adds the hook. The answer is not remembered, so the next `ait setup` asks again. These commands change only the hook and skip every other setup step:

```bash
ait setup --with-edit-capture      # add the hook
ait setup --edit-capture-status    # installed, missing, disabled, ambiguous or invalid
ait setup --no-edit-capture        # remove it; recorded edits are kept
```

The hook goes into `.claude/settings.json`, which a project normally commits, so the choice applies to everyone who uses the project. The three commands above never commit it; a full `ait setup` includes it when it asks about committing framework files. Claude Code sessions started afterwards use the hook.

The status is `disabled` when the hook is installed but `disableAllHooks` is set. Nothing is recorded until that setting is removed.

Setup recognizes only the exact entry it installs. If an entry runs the same script but was changed, for example with another timeout, setup names its position and leaves the file as it is. An entry that runs another project's copy of the script is ignored. If another program keeps changing the settings file at the same moment, setup writes nothing and asks you to try again.

To turn capture off for one session, start the agent with `AIT_EDIT_CAPTURE=0` in its environment.

After each successful `Edit` or `Write`, the hook stores the file's path, the tool, the time, the session id, the machine name, the agent's process id and start time, and the task it appears to work on. It never stores file content, patches or prompts. Records stay on your machine in `.aitask-gates/`, which Git ignores. The hook adds roughly 0.2 seconds to each edit. If it cannot record one, the edit still succeeds.

## Before you commit

1. Run `ait who-edits --fetch -- <file>` for a changed file you do not recognize.
2. Another session that is still running may be in the middle of its work. Ask its agent, or wait.
3. If two sessions changed the same file, a commit of that file contains both changes. The command cannot separate lines.
4. If nothing is listed, the change may come from a shell command, an editor or another agent. Look at the diff before you decide.

## How a task is named

| Shown | Meaning |
|---|---|
| `confirmed` | Three sources name this task: the remote's history of [task locks]({{< relref "/docs/commands/lock" >}}) at the time of the edit, the lock seen during the edit, and the record that the [session hook]({{< relref "/docs/commands/setup-install#session-hooks" >}}) made when the session started. Needs `--fetch` |
| `probably` | A task lock points to this task, but one of those is missing, unclear or different. The reason is on the next line |
| `no task` | A session made the edit, but no single task can be named |

After you switch a session to another task, its earlier edits keep the earlier task. Its later edits stay `probably`, because the session's record still names the first task.

`--fetch` reads the task locks from the remote. It may download Git objects, but it moves no branch or tracking ref. Each network step stops after five seconds. If the remote cannot be read, the answer falls back to what is known locally and says so.

## Limits

- Only the `Edit` and `Write` tools of Claude Code are recorded. Shell commands, editors, Codex and OpenCode are not.
- Edits in a task's own worktree are not recorded. Ask from that worktree, or look under *Possible merge overlap*.
- Task and plan files are not covered.
- Naming a task needs Linux. On macOS an edit is listed without a task.
- Naming was checked live with Claude Code 2.1.354 in interactive sessions. The command relies on Claude Code reporting each edit once and before the agent continues. It would not recognize a repeated report: that would look like a new edit.
- Writing a file without changing it counts as an edit.

## Exit status

| Status | Meaning |
|---|---|
| 0 | An answer was printed, whatever it says |
| 1 | The main checkout could not be found |
| 2 | Wrong usage: no path, several paths, a directory, or a path outside the repository or inside Git's own or the task data |
