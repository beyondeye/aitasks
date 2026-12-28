# Integration Final Merge Procedure

How a parent task with an **integration branch** ends: when no child is left, the
branch is brought up to date with its target, verified, merged into the target
once, and only then is the parent archived.

Referenced from `SKILL.md` Step 3 (**Check 0**) and Step 4, for parent ids only.
A parent that declares nothing never gets past Check 0.

It covers what is special about a parent. The merge broker's calls and answers
are in `merge-broker.md`; reading a gate attempt is in `integration-child.md`.

## Rules for every section

- **Run every command from the main repository root** unless a section names
  another directory. `<parent_name>` is the task file's name without `.md`, and the
  integration worktree is `aiwork/<parent_name>`.
- **Keep the exit status** of each helper call, with the `if out="$(…)"; then rc=0;
  else rc=$?; fi` form. A non-zero exit, empty output or an unknown line is a
  **stop**, never "nothing to do".
- **Bind branch names to shell variables** and pass them quoted, never pasted:
  `integration_branch` and `target`, from the `DECLARED:` line (its first and third
  field). Shell state does not survive between calls: set them again in each one.
- **An approval covers** the approved commit of the integration branch, the
  target branch and the list of children, plus clean merges of the target into that
  branch. Nothing else. `final-land` checks this itself; never argue around its
  answer.
- **Nobody is asked anything while this run may hold the merge mutex.** That is what
  `### Let go first` is for. Other tasks cannot merge while it is held.
- Never stash, commit or undo another session's files.

## Context variables

| Variable | Description |
|----------|-------------|
| `final_merge` | `true` when Step 4 is followed by `## Final merge`. Set by `## Before the claim`. |
| `approved` | What the user approved: `commit`, `declaration` and `children`. |
| `candidate` | The verified candidate: `source`, `target_tip`, `verify_key` and `since`, all from **one** `final-status` answer. |
| `passed_key` / `failed_key` | `VERIFY_KEY` of this run's last passing attempt, and of the last one that failed because of the work. |
| `verify_round` | Repetitions so far. 0 at the start of a run. |

## Before the claim

Step 3, before any other check. Nothing is changed here.

1. ```bash
   ./.aitask-scripts/aitask_integration.sh resolve <parent_id>
   ```
   `NONE` → return: the parent is an ordinary task. An error → the last bullet of 2.
2. ```bash
   ./.aitask-scripts/aitask_integration.sh final-status <parent_id>
   ```
   Read its `NEXT:` line:
   - `NOT_SPLIT` or `CHILDREN_PENDING` → return: it is planned, or its children are
     picked, as usual.
   - `READY`, `LANDED` or `UNRECONCILED` → go on with 3.
   - anything else, or an error → show the **Stopped** banner (see
     `workflow-end.md`) with `outcome=unchanged`, the state as the reason, and as
     `next` what repairs it, then `/aitask-pick <parent_id>`. End the workflow.

     | `NEXT:` | What repairs it |
     |---|---|
     | `CHILDREN_DISAGREE:<ids>` | The parent's `children_to_implement` and the child files name different children. Archive a child that is Done; correct the parent's list for one that is gone. |
     | `NOT_CUT` | The integration branch does not exist, although children are finished. Look for it under another name or on a remote. |
     | `TARGET_MISSING` | The target is not a local branch. Create or fetch it. |
     | `WORKTREE:<state>` | `aitask_integration.sh ensure <parent_id>` prints the recovery for this state. |
     | `WORKTREE_DIRTY:<n>` | List them with `git -C aiwork/<parent_name> status`. Commit, move or finish what is there. |
3. The approval needs somebody who can answer.
   Profile 'remote' cannot ask → show the **Stopped** banner (see
   `workflow-end.md`) with `outcome=unchanged`, reason "the final merge needs an
   approval", next "`/aitask-pick <parent_id>` in an attended session", and end the
   workflow.

