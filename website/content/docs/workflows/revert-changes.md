---
title: "Revert Changes with AI"
linkTitle: "Revert Changes"
weight: 90
description: "Reverting features or changes that are no longer needed"
depth: [intermediate]
---

Undo a finished task, fully or in part, with [`/aitask-revert`]({{< relref "/docs/skills/aitask-revert" >}}). The skill does not revert anything right away: it creates a revert task that lists the original task's commits, the files and areas they touched, and what should happen to the original task afterwards. You then implement that task like any other.

## Revert a task

1. Start the skill with the task's id. For example, the team has decided to remove t195, "Add real-time notification badges":

   ```
   /aitask-revert 195
   ```

   Without an id, the skill lets you browse recently implemented tasks, search by the files a task changed, or type an id.

2. Check the summary and confirm the task. It lists the task's commits with their change stats and the directory areas they touched, and for a parent task the commits and areas of each child. For t195 that is 4 commits in `src/components/`, `src/api/` and `src/styles/`, with 342 lines added and 28 removed across 8 files.

3. Choose **Complete revert** to undo the whole task, or **Partial revert** to keep part of it. When you are not sure, a complete revert is the simpler choice, and you can add specific pieces back later. On a parent task, a partial revert can undo whole child tasks and keep the others. For example, t180, "Add user settings panel", has three children, and only its UI should go because it will be rebuilt with a different framework. Run `/aitask-revert 180`, choose **Partial revert**, then **By child task**, and select t180_1. The confirmation summary shows the split:

   ```
   Will REVERT:
   - t180_1 (settings_ui_components) — 5 commits, areas: src/components/, src/styles/

   Will KEEP:
   - t180_2 (settings_api_endpoints) — 3 commits, areas: src/api/
   - t180_3 (settings_data_migration) — 2 commits, areas: migrations/
   ```

   Choose **By area** instead when the part to undo cuts across child tasks: you select directories, and the summary shows which children each selection affects fully, partly or not at all. A task without children always uses area selection.

4. Choose what happens to the original task once the revert is done. Unless you have a reason to delete it or implement it again, keep it archived, so the archive keeps the task's history with its revert notes. The [skill page]({{< relref "/docs/skills/aitask-revert" >}}#revert-types) has the details.
   - **Keep archived** adds a Revert Notes section to the archived task, saying what was reverted, when, and by which revert task.
   - **Move back to Ready** un-archives the task and sets it to Ready with revert notes, so you can pick it again and implement it differently.
   - **Delete task and plan** removes the task and plan files, and for a parent task its archived child tasks and plans. The git history still has the commits. Choose it when the feature was a dead end and the task's history has no value beyond the commits.

5. The skill creates the revert task, for example `t230_revert_t195.md`. Continue to implementation now, or save it and pick it later with `/aitask-pick 230`. For a large revert, picking it later lets you review its plan with a fresh context.

Before the implementing agent changes anything, it shows you a pre-revert summary for approval: what will change in each file and which code elsewhere in the project depends on the changes being reverted. It then reverts with `git revert`, manual edits or both, runs the tests, and does what you chose for the original task.

## When plain git revert is enough

`git revert` undoes one whole commit at a time, which is all a single-commit change needs. `/aitask-revert` works on a whole task, however many commits it spans, and can undo part of one by area or by child task. It records the revert in the original task's Revert Notes, or reopens or deletes the task, as you choose. It also plans the revert as a task you review before anything changes, and links the revert task to the original, so the history leads from the original task to its revert.
