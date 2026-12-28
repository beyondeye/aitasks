---
title: "/aitask-priority"
linkTitle: "/aitask-priority"
weight: 47
description: "Assess how much tasks matter to you now, and save the priority you confirm"
maturity: [stable]
depth: [intermediate]
---

A workflow that finishes often creates follow-up tasks, and the agent that creates them guesses their priority. `/aitask-priority` helps you replace that guess with a decision of your own. For each task it explains in simple words what the task is about, looks at the project around it, recommends a priority with its reasons, and asks you. The answer is saved in the task file together with the reasons and the date you confirmed it.

**Usage:**
```
/aitask-priority                 # The follow-ups this conversation's workflow created
/aitask-priority 412             # One task
/aitask-priority 412 415 420_3   # Several tasks
```

> **Note:** Must be run from the project root directory. See [Skills overview](..) for details.

## Step-by-Step

1. **Find the tasks.** The skill takes the ids you give it. Without ids it uses the follow-ups created by the workflow that ran in the same conversation. When the conversation was compacted, it reads the wrap-up that [sitrep]({{< relref "/docs/skills/aitask-sitrep" >}}) kept of that run. When none of these gives an answer, it asks you which tasks to look at. It shows the list, and what it left out, before it assesses anything
2. **Describe each task.** The description is written for a reader who does not know the code. It is saved, and the [minimonitor]({{< relref "/docs/tuis/minimonitor" >}}) and the board show the same text. An out-of-date description is written again
3. **Look at the project.** The skill reads the task and its dependencies, the work in progress, what was finished in the last 14 days, sitrep's directions, and the priorities you confirmed on other tasks. One line tells you what it compared with
4. **Ask.** The question names the current priority, the recommended one, the reasons, and what could not be checked. You can accept, choose another level, answer in your own words, or skip the task. The tasks whose current priority is furthest from the recommendation come first, and up to five clear cases are asked in one question
5. **Save.** Each answer is saved right after you give it, in a commit that holds only that task file. If you stop midway, the saved answers stay

A closing summary lists what was saved, what was not and why.

## Which tasks are left out

The skill leaves out a task that someone is working on, and one that is finished, archived or [folded]({{< relref "/docs/concepts/folded-tasks" >}}). When it collects the tasks itself, it also leaves out [manual verification]({{< relref "/docs/workflows/manual-verification" >}}) tasks and tasks whose priority you already confirmed. To have one of those two assessed anyway, name its id.

## How earlier answers count

A priority you confirmed on one task helps the agent to judge others. Recent confirmed priorities of related tasks carry the most weight, and a question names each one that made a difference. Waiting tasks whose priority nobody confirmed are counted but not listed, because an unconfirmed level is only a guess.

The earlier priority of the task being assessed is never used as evidence for its new one.

## Assessments that sitrep already made

The [sitrep agent]({{< relref "/docs/skills/aitask-sitrep" >}}#deciding-priorities) also assesses follow-up tasks and keeps each result until you decide. When you run `/aitask-priority` on such a task, the kept assessment is used instead of a new one, and the question tells you when it was made. Directly before each question the skill checks that it still holds, and assesses the task again when something it was based on has changed. Once you have confirmed the priority, the next re-check in sitrep closes its question.

## When an answer is not saved

- **The task changed after you were asked.** The skill shows the new priority, or assesses the rewritten task, and asks again
- **The task file holds an edit nobody has committed yet.** Saving commits the whole file, so it would publish that edit too. The skill goes on with the other tasks and tries once more at the end
- **There is nobody to ask.** In a run without a user the skill prints its recommendations and saves no priority. The descriptions it wrote are kept

The skill saves priorities and descriptions. It never rewrites, folds or removes a task. When a task looks like a duplicate or no longer needed, the summary names the command that takes it further, such as [`/aitask-fold`]({{< relref "/docs/skills/aitask-fold" >}}), and leaves the decision to you.

Saved answers are local commits. They reach your other machines with the next [`ait sync`]({{< relref "/docs/commands/sync" >}}).

## Related

- [Task file format]({{< relref "/docs/development/task-format" >}}): the fields that hold a priority, its reasons and the confirmation date
- [Follow-up tasks]({{< relref "/docs/workflows/follow-up-tasks" >}}): where the tasks to assess usually come from
- [`/aitask-sitrep`]({{< relref "/docs/skills/aitask-sitrep" >}}): keeps the directions and the wrap-ups this skill reads
