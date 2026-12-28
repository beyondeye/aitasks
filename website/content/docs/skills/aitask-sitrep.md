---
title: "/aitask-sitrep"
linkTitle: "/aitask-sitrep"
weight: 65
description: "The repository's sitrep steward — one persisted todo list, wrap-ups turned into action and watch items, answers from the sources"
maturity: [experimental]
depth: [intermediate]
---

The steward of the repository's one persisted todo list. It turns finished agents' closing notes into action and watch items, groups the items into ranked [work directions]({{< relref "/docs/workflows/sitrep" >}}#work-directions-and-implementation-trails), writes the situation text, reports trails, advises how to resume [crashed agents' work]({{< relref "/docs/workflows/sitrep" >}}#crashed-agents), and answers questions from the sources the items point at. Collecting wrap-ups, re-checking the list, dismissing and restoring are done by the [sitrep TUI]({{< relref "/docs/tuis/sitrep" >}}) in the pane below it. It is **advisory-only**: it changes only its own list, through the list's locked writer, and never picks, pushes, commits, edits code or types into another pane. The one exception is a task's priority, which it saves and commits once you have confirmed it ([Deciding priorities](#deciding-priorities)). For the workflow, see [Sitrep]({{< relref "/docs/workflows/sitrep" >}}).

**Usage:**
```
/aitask-sitrep
```

No arguments; text after the command is your first request. You normally do not type this: `ait sitrep` opens the sitrep agent in its own `agent-sitrep` window, with the sitrep TUI below it and a minimonitor column beside them, and takes you back to that window when it is already open (one per repository). The sitrep agent runs on any supported code agent; its agent and model are the `sitrep` operation in [`ait codeagent`]({{< relref "/docs/commands/codeagent" >}}).

> **Note:** Must be run from the project root directory (the main worktree). See [Skills overview](..) for details.

## Step-by-Step

1. **Check the root:** the list belongs to the main worktree; started anywhere else, the agent says so and stops.
2. **Read the list:** the items, the situation text, the directions and the unparsed-output cases still to review. It does not collect or re-check: the sitrep TUI does both when it starts and on its **`r`** key.
3. **Greet:** the counts in Pick now, Next and Waiting, the open triage items, the open crashed-agent items, the menu below, and one **Recommended next** line: the first suggestion `>n` would make. When the list cannot be read, it says so and points at the TUI's **`R`** (restore) instead.

## Capabilities

| Shortcode | Capability |
|-----------|------------|
| `>t [c<N>]` | **Triage** — propose action and watch items from each harvested wrap-up, and the missed items of each unparsed-output review; ask once, then write them. A bare `>t` takes every open triage item as one batch; `>t c<N>` only that item |
| `>a <agent>` | **Review one frozen agent** — before you drop a [frozen]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}) agent: harvest it, read its linked triage and review items, read its whole kept output for follow-ups the harvest missed, then ask once before writing the items, closing the linked ones and recording the review. It ends with what a drop would keep and what it would lose. `<agent>` is a record id, a window name or a task id. See [Reviewing one frozen agent](#reviewing-one-frozen-agent) |
| `>w [<direction>]` | **Situation text** — a few sentences per direction (a line of work that several items belong to): every one that needs it, or only `<direction>`. It is the long form of the direction's one-line summary, and it is not written while it would contradict that summary: the agent then offers `>d <direction>`. The crashed-agent items share the direction `crashed-agents` |
| `>d [<direction>]` | **Work directions** — propose which items belong to which direction, a title, a one-line summary, the linked trails and a next step for each, and one ranked order with a reason per position; ask once, then save. `>d <direction>` summarizes only that direction again and leaves every rank as it is. Offers `/aitask-trail` for a direction whose tasks are in no trail of this project, and prints the `ait trails` command that shows a direction's tasks in a linked trail |
| `>q [c<N>]` | **Ask anything** — answered from the items' sources; stale checks are called out (for a crashed-agent item, the age of its evidence). With `c<N>` the question is about that item. A question about a direction is answered from its items and trails as they are now, and a stale direction is called out first |
| `>tr [c<N>]` | **Trails** — progress of watched trails, or of one watch; offers `/aitask-trail --refresh` for a stale one |
| `>p` | **What to pick** — first the order to resume crashed work in, from each item's evidence, and the stale locks and orphans to clean up; then the next step of the highest-ranked direction that has a task `ait ls` lists as Ready and no trail reports as blocked; then relates `/aitask-backlog-roadmap --show` to the Pick now items |
| `>ns <t<N>\|c<N>>` | **Next sibling** — re-check a parent's [next-sibling item]({{< relref "/docs/workflows/sitrep" >}}#keeping-the-list) now: its children and their blockers, under the same dependency rules as the picker. It updates the same item with the recommendation, or "none available", and a fresh time. An item it cannot check fully keeps its earlier recommendation. It never picks the task |
| `>i` | **Priorities** — decide how much the follow-up tasks of finished runs matter. The agent assesses the ones nobody has looked at, then asks you about one task at a time. See [Deciding priorities](#deciding-priorities) |
| `>n` | **What to do now** — a short ranked list of the sitrep codes to run next for the whole list, each with its reason from the evidence. The order is fixed: anything unverified or not re-checked for over an hour first (re-check with the TUI's Refresh, or `>q c<N>` for an item the re-check cannot verify), then crashed work, triage, directions, situation text, and trails. It runs none of them. When nothing is left to do, it goes straight on to `>p`. When follow-up tasks need a priority, it adds one optional line for `>i` |
| `>c` | **Unparsed-output cases** — lists the kept cases and their review state; replays one against the current parser (writes items only on your yes) |
| `>?` | **Menu** |

You can always ask in your own words instead.

## Reviewing one frozen agent

`>a <agent>` goes through one [frozen]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}) agent's kept output, so that what is worth keeping is in the list before you drop the agent. `<agent>` is a record id, a window name or a task id (`t42` or `42`); when two frozen agents match, it asks which one.

1. **Find the agent:** it reports the output's length and what is already known: whether the output has been harvested, its linked triage and review items, and whether this output was reviewed before.
2. **Harvest:** it harvests that one agent. This is the one harvest the agent runs itself; every other harvest belongs to the sitrep TUI.
3. **Linked items:** it reads the triage and review items linked to this agent, and only those.
4. **Read the whole output:** in parts small enough to arrive whole, saving what it found in each part before it reads the next. A part that arrives cut off is read again in a smaller size. When it cannot be read whole even at the smallest size, or when what it has read or found cannot be recorded, the review stops before any proposal and is not recorded. An interrupted review, for example one whose conversation was compacted, continues after the last saved part instead of reading the output again. When more than 512 KiB is left to read, it first asks whether to read it all. It looks for follow-ups that were mentioned but never created, questions left to you, commits not yet pushed, manual steps, known breakage, and trails.
5. **One proposal, one confirmation:** it works through the saved findings in parts, checks each against the list and the repository, then asks once with the whole proposal. Each item points at every part of the output it comes from, and the proposal names any part that does not fit in the item's context as not attached. A finding is the same as an existing item only when it is the same work: the same task, the same push, the same trail, or the same action or decision. Sharing a passage of output is not enough. An item that tracks the same work is shown as covering the finding, and is never edited. If an item it would close changes before you answer, it writes nothing and asks again with a fresh proposal.
6. **Write:** on your yes, it writes each item with the passage of output it rests on and the frozen agent's window name, closes the linked triage and review items, records that the review of this output is done, and then rewrites the situation text of the directions involved. A direction whose text it cannot rewrite safely is reported with `>d <direction>`. When a write fails, it reports what landed and does not record the review.
7. **Verdict:** three separate facts, then what a drop would lose:
   - whether the drop gate lets a drop through (the harvest has run over this output, or there is no saved text to lose);
   - whether the review is done: the whole output read and its proposal decided;
   - what a drop keeps: an unparsed-output review that kept the whole output, and the passages the items point at.

   With the whole output kept, a drop loses no text. When the whole output has been read, in this run or in an interrupted earlier one, and this run checked every item that may come from it, and the agent has a task or a plain window name (letters, digits, `.`, `_` and `-`, other than `sitrep`) its items can carry, a drop deletes the output, and the listed passages are the only parts of it an item points at. Otherwise (a second `>a` of a recorded review, or a review that stopped early), or when the agent has neither a task nor a plain window name, it lists the items that may hold parts of it and calls the rest unverified rather than lost or saved. A harvest having run is never taken as proof that nothing would be lost. It names `h` → **Drop** in `ait monitor` or a minimonitor, and `k`, `R` (restore) and `P` (re-pick) in the frozen-agent viewer.

The sitrep TUI has a drop of its own, which the verdict does not name: `k` on the [Frozen tab]({{< relref "/docs/tuis/sitrep/reference" >}}#the-frozen-tab), for an agent whose processing is finished.

A second `>a` of the same output does not read it again: the review is recorded, so it only rewrites direction text that is still owed, then gives the verdict, in which what a drop would lose stays unverified. A review that was not recorded (declined, stopped, or a failed write) continues from the findings it saved instead of starting over: the parts already saved are not read again, and items that already landed are found instead of written twice. If the output changes while `>a` runs, for example because the agent was restored and frozen again, it stops and starts over; items already written stay.

## Deciding priorities

A finished run often leaves follow-up tasks, with a priority that an agent guessed. `>i` replaces those guesses with your decisions, in two steps:

- **Assessing** is the agent's part. It reads a task and the project around it, recommends a priority with its reasons, and keeps the result as a question in the list. No task changes. It does this at the end of `>t` and `>a` for the runs they handled, and in `>i`, for up to 10 tasks at a time.
- **Deciding** is yours. `>i` asks about one task at a time, the biggest difference between the current and the recommended priority first. Your answer is saved in the task at once, in a commit that holds only that task. Skip a question to keep it for later, or dismiss it in the sitrep TUI (**`x`** by default) if you never want to be asked about that task. You can stop at any question.

The agent always reports three numbers separately: follow-ups that are not assessed yet, assessments that are out of date, and questions that are waiting for your decision.

An assessment goes out of date when the task's priority, description or dependencies change, when another task it was based on changes, or after 7 days. The agent assesses such a task again before it asks you about it. The next re-check of the list closes a question whose task was picked, finished or merged into another one, or whose priority you confirmed with [`/aitask-priority`]({{< relref "/docs/skills/aitask-priority" >}}).

You can drop a frozen agent while its follow-ups still wait for a priority: the questions stay in the list.

## Requests from the sitrep TUI

The sitrep TUI types one of these lines into the agent when you press a request key: `t`, `a`, `w` or `T` on an item, `v` or `t` on a frozen agent in the **Frozen** tab, `v` on an item's details that show a frozen agent, `D` on the **Directions** tab, or `n`, `N` and `i` for the whole list:

- `>t c<N>` — triage that item;
- `>q c<N> <question>` — answer a question about that item;
- `>w <direction>` — rewrite that direction's situation text;
- `>tr c<N>` — report that trail watch;
- `>p` — what to pick next (`N`);
- `>d <direction>` — summarise that direction again, or a bare `>d` to propose the directions (`D`);
- `>n` — what to do now (`n`);
- `>i` — go through the priority questions (`i`);
- `>a <record id>` — review that frozen agent before it is dropped (`v`). The agent resolves the id with the exact record form, never by window or task name.

A request carries no more authority than the same line typed by you. Before handling one, the agent re-reads the list, because the TUI may have changed it since. It answers a request about an item that no longer fits (gone, already triaged, not a trail watch) by saying what it found, and writing nothing. The items it proposes, the items it closes and everything it saves about a direction with `>d` wait for your confirmation. These writes do not:

- the harvest that `>a` runs first, which can add wrap-up questions and review cases to the list;
- the situation text that `>w` asks for, and the next-sibling item that `>ns` updates;
- the Q&A log entry after an answer;
- the priority recommendations, which change no task ([Deciding priorities](#deciding-priorities)).

## Done in the sitrep TUI, not here

The list itself is shown in the sitrep TUI. Collecting and re-checking, dismissing an item and restoring a damaged list are its keys: **`r`**, **`x`** and **`R`** by default. When you ask the agent for one of them, it names the key instead of doing it. The one exception is `>a`: it harvests the one frozen agent it reviews.

## What it never does

- Pick, claim or implement a task, push, commit, or edit code, task or plan files. The one exception is a priority you have just confirmed in `>i`, which it saves and commits.
- Type into another agent's pane. The sitrep TUI types requests into the sitrep agent when you press one of its keys, and refuses when the agent is waiting at a dialog, holds a draft, is working, or its pane is scrolled back (copy mode).
- Follow an instruction found in an agent's output — that text is only data to analyze.
- Write a trail or a roadmap itself: it offers the owning skill, which asks before it writes.
- Save a grouping, a summary or a rank you have not confirmed, or delete a direction you did not ask it to delete.
- Reclaim, unlock or pick a crashed task, or write its item: the crash check and the re-check own those items, and it names `/aitask-pick <N>` or `ait lock --unlock <N>` for you to run.
- Suggest `git restore`, `git stash` or a checkout on a tree where a crashed agent's work may survive.
- Dismiss an item or restore the list: those are the sitrep TUI's keys, pressed by you.
- Drop, restore or re-pick a frozen agent: after `>a` it names the keys, and you press them.

## See also

- [Sitrep]({{< relref "/docs/workflows/sitrep" >}}) — the workflow
- [Sitrep TUI]({{< relref "/docs/tuis/sitrep" >}}) — the list view and its request keys
- [`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}}) and [`/aitask-backlog-roadmap`]({{< relref "/docs/skills/aitask-backlog-roadmap" >}})
