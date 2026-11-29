---
title: "Claude Code Web"
linkTitle: "Claude Code Web"
weight: 50
description: "Implement a task in a Claude Code Web session, then merge and archive it from your own machine"
depth: [intermediate]
---

Claude Code Web runs Claude Code in a browser sandbox that can push only to its own branch, the **web branch**. It cannot write to `main` or to the [branches that hold task data and locks]({{< relref "/docs/concepts/git-branching-model" >}}), so a web session cannot lock, update or archive a task. To run a task there, you lock it on your own machine, let the web session implement it on the web branch, and then merge the web branch and archive the task back on your machine.

## Run a task on Claude Code Web

The work happens in three stages, on two machines:

```
Local machine          Claude Code Web                          Local machine
─────────────          ───────────────                          ─────────────
1. ait lock 42         2. /aitask-pickweb 42 --profile remote   3. /aitask-web-merge
   (lock task)            (implement + commit)                     (merge + archive)
```

1. Lock the task on your machine, so that no other developer or agent picks it while the web session works on it. In `ait board`, open the task and press the **🔒 Lock** button (or `l`), then confirm the email it asks for ([locking from the board]({{< relref "/docs/tuis/board/how-to" >}}#how-to-lock-and-unlock-tasks)). From the terminal, run `ait lock 42`. The lock is optional: `/aitask-pickweb` reports any lock it finds, your own included, and carries on.

2. Implement the task in a Claude Code Web session. Open a session on the repository and run:

   ```
   /aitask-pickweb 42 --profile remote
   ```

   For a child task, give its full ID, such as `42_2`. The `remote` profile is the one that works on Claude Code Web ([The execution profile](#the-execution-profile)). When the task has no plan yet, the skill plans it and waits for you to approve the plan, the only step that waits for you. When a plan already exists, the shipped `remote` profile uses it as it is and goes straight to implementation, without a prompt. The skill then implements the plan, commits the work, and commits the plan and a **completion marker** (a small file that tells `/aitask-web-merge` the web branch is ready) on the web branch. `/aitask-pickweb` commits but does not push. Before you leave the session, make sure the web branch is on the remote; if it is not, ask the session to push it.

3. Merge and archive the task on your machine. In your local checkout, run:

   ```
   /aitask-web-merge
   ```

   It fetches and lists every pushed web branch that carries a completion marker. With several, you pick one or have them processed one after another. For each web branch it merges the code into `main` without the web session's task files, copies the plan to the project's plans, and archives the task and its plan, together with the parent when this was its last child. If the task has a linked issue, it offers to update or close it. It then pushes `main` and the task data, and deletes the web branch from the remote once it has checked that the remote branches hold both; otherwise it keeps the web branch and says how to finish.

## The execution profile

`/aitask-pickweb` asks no questions while it works, so an [execution profile]({{< relref "/docs/concepts/execution-profiles" >}}) answers them. On Claude Code Web, pass `--profile remote`: it is the only profile that runs there as shipped, and the [`/aitask-pickweb` profile reference]({{< relref "/docs/skills/aitask-pickweb" >}}#execution-profiles) explains how the skill chooses a profile when you leave the flag out. The key that changes what it does in web mode is `plan_preference`: `use_current` (the shipped value) uses an existing plan as it is, `verify` checks it again, and `create_new` plans from scratch. A change to `remote.yaml` reaches Claude Code Web only after the `remote` skill variant (the copy of the skill rendered for that profile) is re-rendered and committed, as the same reference describes.

## If something goes wrong

- `/aitask-web-merge` finds no branch: make sure the web branch was pushed, then run `git fetch --all` and check that it appears in `git branch -r` and contains the completion marker. The completion marker is the last thing `/aitask-pickweb` commits, so a session that stopped earlier leaves a web branch that is not ready.
- The merge has conflicts: the skill asks whether you resolve them yourself and tell it to continue, or abort the merge and skip that branch, which stays on the remote so you can merge it yourself or in a later run.
- Someone else holds the task's lock: `ait lock` refuses a lock that another person holds, and `/aitask-pickweb` only reports it, so agree with the holder on who works on the task before you start a web session. Step 1 keeps others away once you hold the lock; it cannot clear a lock someone else already has.
- The web session stops at once with a profile error: run with `--profile remote`, or set `default_profiles.pickweb: remote` in the project config. Every other profile has to be rendered from its template before it can run, and a Claude Code Web session cannot render one.
- The merge stops before archiving because the profile check failed: the completion marker names the profile file the session ran under, usually `remote.yaml`, and that file must exist in `aitasks/metadata/profiles/` on your machine with the same `name`. The aitasks install puts `remote.yaml` there; restore it if it was renamed or deleted, then choose **Retry**. **Abort this branch** leaves the web branch on the remote and the task unarchived.
- The merge stops before archiving when the task's [gates]({{< relref "/docs/concepts/gates" >}}) are still pending: a reviewer passes each human gate, and you run the machine gates again. The skill never passes a human gate for you.
- The merge stops at once because a merge is already in progress in your checkout: conclude that merge or run `git merge --abort`, then run `/aitask-web-merge` again.
- The merge stops at once because of the checkout it runs in: check out the primary branch (`main` in most projects), tracking the same branch on the remote, then run `/aitask-web-merge` again.
- The web branch is kept after the task was archived: the skill deletes it only once the remote branches hold the merged code and the archival, so publish `main` and the task data, then remove the branch with the command the skill shows.

After a stop before archiving, the merged code stays committed on your local `main`, the task stays unarchived, and the web branch stays on the remote with its completion marker. Fix the cause, then run `/aitask-web-merge` again: it skips the merge that is already done (or merges only a marker you corrected and pushed) and goes on to archive the task. Two stops are finished differently, as the [web-merge reference]({{< relref "/docs/skills/aitask-web-merge" >}}#when-archival-stops) describes: a manual-verification task with open checklist items is finished with `/aitask-pick`, and an archive script that failed with any other error is finished by hand, not by a re-run.

## See also

- [`/aitask-pickweb`]({{< relref "/docs/skills/aitask-pickweb" >}}): the web-side skill, its task files and its completion marker
- [`/aitask-web-merge`]({{< relref "/docs/skills/aitask-web-merge" >}}): the local merge skill, including [when archival stops]({{< relref "/docs/skills/aitask-web-merge" >}}#when-archival-stops)
- [`ait lock`]({{< relref "/docs/commands/lock" >}}#pre-locking-for-claude-code-web): locking a task before a web session
- [`/aitask-pickrem`]({{< relref "/docs/skills/aitask-pickrem" >}}): the autonomous skill for environments with access to every branch
- [Parallel Development]({{< relref "/docs/workflows/parallel-development" >}}): concurrency safety and locking
