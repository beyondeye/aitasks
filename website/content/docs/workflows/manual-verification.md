---
title: "Manual Verification Workflow"
linkTitle: "Manual Verification"
weight: 80
description: "Human-checked verification items (TUI flows, live agent launches, artifact inspection) as first-class gated tasks"
depth: [intermediate]
---

Some checks need a person: how a screen looks, a flow across several screens, an agent launched for real, a file read by eye. A manual-verification task holds those checks as a checklist, and picking it walks you through the checklist instead of planning and implementing. Checks a script can run belong in [`/aitask-qa`]({{< relref "/docs/skills/aitask-qa" >}}). The checklist format, the seeding sources and the exact rules of the run are in [Manual Verification Rules]({{< relref "/docs/development/manual-verification" >}}).

## Write a checklist

A manual-verification task is a task with `issue_type: manual_verification` whose body has a `## Verification Checklist` section of `- [ ]` items, one check per item:

```markdown
## Verification Checklist

- [ ] The settings dialog opens from the frontend's toolbar
- [ ] Saving a profile with an empty name shows the validation message
- [ ] The backend log shows one request per save
```

Each item records its result on its own line as you work through it. Write items as checkboxes: a plain bullet (`- text`) is not an item, and when you pick a task whose checklist has only plain bullets, the agent offers to convert them. The line format and its states are in [The checklist section]({{< relref "/docs/development/manual-verification" >}}#the-checklist-section).

## Where checklists come from

Most checklists are created by `/aitask-pick` at one of two moments, seeded from what the work already recorded. The task it creates lists the tasks it checks in its `verifies` field, which is how a failed item finds the task it belongs to. To change that list, use `ait update --verifies` ([`ait update`]({{< relref "/docs/commands/task-management" >}}#ait-update)).

### When you split a task into children

When planning splits a task into two or more children, the agent asks, after the child plans are committed, whether the children need manual verification. Answer **Yes, add aggregate sibling covering all children**, the recommended choice for TUI- and UX-heavy work, or **Yes, but let me choose which children it verifies** and select them (for example when only one of several children needs checks by hand), to add one more child: a manual-verification task whose items come from the `## Verification` section of each selected child's plan, each marked with the child it came from. Write concrete checks in those sections; a child plan without one contributes only a placeholder item. A split into a single child gets no offer.

### After a task is committed

After you approve **Commit changes** at the review step, and after the upstream-defect offer, the agent lists candidate checks it gathered from the task, its plan and the files its commits touched, and asks whether to create a manual-verification follow-up. Choose **Yes, use candidates as-is**, **Yes, let me edit the list first** to edit the list in a file before the task is created, or **No, skip**. The follow-up depends on the committed task, so you pick it once that task is archived.

The offer is not made for a child task (the offer at the parent's split covers children), for a manual-verification task, or when an aggregate verification task was already created for the work in the same session. To turn it off, for example while you commit many small changes that need no checks by hand, set `manual_verification_followup_mode: never` in your [execution profile]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}#standard-profile-fields); the shipped `fast` and `remote` profiles do. [Where checklists are seeded]({{< relref "/docs/development/manual-verification" >}}#where-checklists-are-seeded) lists the sources the candidates come from and how the checklist is seeded.

## Run a manual-verification task

1. Pick the task with `/aitask-pick <id>`. The agent takes the task lock, so a second pick cannot run the same checklist at the same time without first asking to take the lock over. It runs the checklist on your current branch, with no plan and no separate worktree.
2. If the task has no checklist items, choose **Seed from plan** to take the items from the `## Verification` section of its plan, **Convert existing bullets**, or **Abort**.
3. Answer the offer to let the agent run the checklist (see [Autonomous verification](#autonomous-verification)), or choose **No, go straight to interactive**.
4. Work through the items. The agent shows the whole numbered checklist with each item's state, then asks about the first pending item: **Pass**, **Fail**, **Skip (with reason)** or **Defer**. To resolve several items at once, type them in the free-text field, for example `1 pass, 2 pass, 3 fail, 4 skip no staging server, 5 auto`; a bare `pass` resolves the current item. Anything else you type there, such as a question about the item or a request to look at something, is handled first, and then the agent asks about the same item again.
5. To stop before the end, type "pause". The task stays `Implementing` and keeps its lock, and the states you marked stay in the task file without being committed. To continue, re-pick the task in the same checkout: the agent asks you to confirm taking the lock back, offers the autonomous run again, and then asks about the first pending item. A re-pick from another machine can take the lock back too, but the states marked here are not there, because they were never committed. When someone else picks the task, or another agent session of yours does while the session that paused it is still running, the agent first asks whether to take the lock over.
6. When an item fails, the agent creates a bug task that quotes the item and lists the commits and files of the task the failure belongs to, and notes the new task's id on the item. When the checklist covers several tasks, the agent first asks which one the failure belongs to.
7. Finish. When every item passed, failed or was skipped, the agent commits the checklist and archives the task. When items are still deferred at the end, choose **Archive with carry-over** to archive the task and create a new manual-verification task holding only the deferred items, or **Stop without archiving** to keep the task `Implementing` with its lock and re-pick it later, which works as after a pause.

## Autonomous verification

Many checks follow a recipe an agent can run itself: run a command and check its result, read a file, drive a TUI in tmux and read the screen. Before the loop starts, the agent offers to work the checklist on its own:

- **Yes, autonomous**, the recommended choice: the agent picks how to check each item, runs the check, marks the item and records what it did.
- **Yes, design plan first and approve**: the agent writes a plan for each item and waits for your approval, so you can veto a risky step, such as creating test data or running a command that cannot be undone, before anything runs.
- **No, go straight to interactive**.

A check that fails is handled like a **Fail** you choose. An item the agent cannot automate or decide, such as a judgement about how a screen looks, is deferred with the reason, and every item still unresolved goes on to the interactive loop. Each run is recorded in a plan file, which is committed.

To hand one item to the agent during the loop, type `auto` for the current item or `<n> auto` for item n. The agent runs that item at once, with no plan or approval.

The `manual_verification_mode` key in your [execution profile]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}#standard-profile-fields) pre-answers the offer: `manual` goes straight to the loop, `autonomous` and `autonomous_with_plan` start the matching run, and `ask`, the default, shows the offer. The `auto` verb works under every value. The run record and the rules of each run are in [Autonomous verification]({{< relref "/docs/development/manual-verification" >}}#autonomous-verification) on the rules page.

## See also

- [Manual Verification Rules]({{< relref "/docs/development/manual-verification" >}}): the checklist format, seeding, the loop's input rules, failed items and archival
- [Follow-Up Tasks]({{< relref "/docs/workflows/follow-up-tasks" >}}): the other tasks `/aitask-pick` offers after a commit
- [`/aitask-qa`]({{< relref "/docs/skills/aitask-qa" >}}): test-coverage analysis for checks a script can run
