---
title: "How-To Guides"
linkTitle: "How-To Guides"
weight: 10
description: "Task-oriented guides for the sitrep TUI: reading the list, acting on items, handing work to the sitrep agent, and processing a frozen agent until you can drop it"
maturity: [experimental]
depth: [intermediate]
---

### How to Read the List

The list is grouped by what you can do now. **Now** (the agent and the monitor call it *Pick now*) holds items to act on, **Next** holds what comes after them, and **Waiting** holds items that depend on something else, such as CI or a trail's next wave. Press **d** to also show **Recently done** and **Dismissed**: the highlight moves to the first of them, and the footer label changes from **Show done** to **Hide done**. While they are hidden, the status row says how many done and dismissed items it leaves out.

Each row has five columns:

- **Item**: the item's id, such as `c12`.
- **Checked**: how long ago the item's live state was last checked, or `—` when it never was. For a crashed-agent item ("Recover t42 …") it is how long ago its evidence last changed, so an old time there does not mean the item needs a re-check.
- **Pri/Eff**: the priority and effort of the task an item names, such as `hi/med`. It is blank for items that name no task.
- **Created**: when that task was created. Today's tasks show the time, older ones the date.
- **What to do**: one line saying what the item needs from you, such as "Triage t2175_2's wrap-up: …", "Pick t2182 (status: Ready): …" or "Waiting on: … — nothing to do now".

The top row names the repository. The status row under it shows how many items there are and how many are open in Now, whether the sitrep agent is running, and when the list was last re-checked. When something needs you, such as an agent that is not running or a re-check that had errors, that part comes first on the status row and the row turns to the warning colour. Above the list, the **Situation** panel, titled with its number of directions, gives a short summary per direction, each under the direction's name in bold. A direction is a line of work that several items belong to. Press **s** to hide or show it. The [reference](../reference/#header) gives the exact rows and how they are cut on a narrow pane.

A click selects a row and **Enter** opens it. This is the same on every list in the TUI.

### How to Open an Item and Its Sources

Press **Enter** on a row to open its details. The top part says what the item needs: **What to do**, **How** (which key does it), and **About** (the task, push or reference the item points at). For a task item it also shows the task's priority and effort, its status, when it was created and which trails it is in. Then come **Checked**, the **Outcome** of the last check or action, and the item's **Context**: its background, where it came from (agent, task, commit, date), and its direction.

Below that is a list of links: the task's description, its trails, and every source the item points at, such as the agent's closing message, the workflow result, a plan, a commit or a file. Press **Tab** to move between the text and the links, then **Enter** on a link to open it:

- Task and plan files and other Markdown files open rendered. Press **m** to see the raw text with line numbers, and **m** again to go back. Links inside them are never opened.
- A source that points at particular lines opens as raw text at those lines.
- A commit opens as its summary and list of changed files.
- **Related** and **Mentioned by** links open the other item. An **In trail** link opens the trail in `ait trails`, with the task's card focused.

Press **Escape** to go back. Press **l** on the main list for the **Q&A log**: every question you asked the sitrep agent and its answer, newest first, with links to the items each one names.

### How to Collect New Wrap-ups and Re-check the List

When the TUI starts, it collects every finished agent's wrap-up that is not in the list yet, looks for tasks whose agent crashed (see [How to Resume Crashed Work](#how-to-resume-crashed-work)), and then re-checks the items it can verify: whether a task is still open, whether a push reached the remote, how far a trail has progressed, whether a crashed task is still abandoned. It reports the result in a short message, shown as a warning when some items could not be verified.

Press **r** to do it again, on the main list or in an item's details. A panel then shows what the collection added, what the crash check found, and what the re-check changed. Each of the three steps runs even when the one before it failed. Only one run happens at a time, so **r** is greyed out while one is in progress (with a frozen agent selected, its label reads **Refresh (running)** instead). The status row shows when the last run ended and whether it had errors. A run with errors is shown at the start of the row.

The list on screen also follows every other change to the list, for example one the sitrep agent just wrote, within a few seconds, and keeps your selection.

### How to Act on an Item

These keys work on the highlighted row of the main list and in an item's details. Each key is shown only for the items it fits.

- **p** — open [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) for the task in a new agent window, through the usual launch dialog. It is shown only on open task items of this repository, including crashed and orphan items (not stale-lock items). If an agent window for that task is already running, the TUI switches to it instead.
- **b** — show the task's card in the [board]({{< relref "/docs/tuis/board" >}}). A running board in the project's session focuses the card. Otherwise a board is started.
- **z** — show the task in [`ait trails`]({{< relref "/docs/tuis/trails" >}}), with its card focused. It is shown only for a task that is in at least one trail. When the task is in several trails, a picker asks which one.
- **P** — show the push command for a push reminder, with a **Copy** button. The TUI never runs it. The reminder closes by itself once a re-check finds the commit on the remote.
- **x** — dismiss the item. You must give a reason, which is kept as the item's outcome. A dismissed item stays dismissed: later collections and re-checks never bring it back. The one exception is a crashed-agent item, which comes back when the task is claimed again and that new claim crashes too.

If the item changed while you were looking at it, for example because a re-check updated it, the key does nothing on the old view: the TUI refreshes the details and asks you to press the key again. For a dismissal, the dialog opens again and names the change.

### How to Resume Crashed Work

After a tmux or machine crash, the list holds one "Recover t42 …" item per task whose agent is gone. The [Crashed agents]({{< relref "/docs/workflows/sitrep" >}}#crashed-agents) section of the workflow explains the three kinds (crashed, orphan, stale lock).

1. Press **Enter** on the item. An item shown as unknown is one whose task is now held on another machine or by an agent whose state cannot be checked: its title and details describe the earlier crash, not the current state. **What to do** names the kind, and the title and outcome summarize the evidence: the phase the agent died in, the plan's state, the attributed files and any overlap with another task. The links open the task, its plan and the full record of what was found.
2. Read the **How** line before you touch the working tree. When it or that record warns about surviving work or uncommitted files with no known owner, leave them alone: no `git restore`, `git stash` or checkout.
3. To resume a crashed or orphan item, press **p**. The pick asks whether to reclaim the task and resumes from its last recorded checkpoint. With several crashed items, press **N** (or type `>p` to the agent) for the order to resume them in.
4. For a stale lock, check who holds the lock, then run the `ait lock --unlock <N>` command its **How** line shows. The TUI never runs it. After the next **r**, the item closes when the task is no longer `Implementing`, or becomes an orphan to resume.
5. To dismiss an item you will not resume, press **x**. It stays dismissed until the task is claimed again and that claim crashes too.

For a summary of all the crashed-agent items, press **w** on any of them. It types `>w crashed-agents` to the agent.

### How to Hand Work to the Sitrep Agent

For work that needs the agent, press a request key. The TUI types a one-line request into the agent's pane and submits it, as if you had typed it there yourself:

- **t** — triage this wrap-up, or handle this unparsed-output review. Typing `>t` in the agent instead triages every open wrap-up at once.
- **a** — ask the agent about this item. A one-line dialog takes your question.
- **w** — rewrite the situation text of this item's direction.
- **T** — have the agent report on the trail this watch follows, and offer to refresh it.
- **n** — ask the agent what to do now: which sitrep code to run next for the whole list, with the reason for each. When nothing is left to tidy, it goes on to say what to pick next.
- **N** — ask the agent what to pick next.
- **i** — decide how much the follow-up tasks of finished runs matter. The agent assesses the ones nobody has looked at, then asks you about one task at a time ([Deciding priorities]({{< relref "/docs/skills/aitask-sitrep" >}}#deciding-priorities)).
- **v** — review a frozen agent's saved output before you drop it. Press it with an agent selected on the **Frozen** tab, in the agent's details, or in the details of an item that names a frozen agent. On a frozen agent, **t** triages the item that is waiting next. [How to Process a Frozen Agent End to End](#how-to-process-a-frozen-agent-end-to-end) shows where both fit in.
- **D** — on the **Directions** tab or a direction's details, have the agent summarise that direction again (`>d <direction>`), or propose the directions (`>d`) when none is highlighted.

The request keys are shown only while the agent is running. The exception is a selected frozen agent: **v** and **t** stay visible there and read `(offline)` until the agent runs. Only one request is delivered at a time.

The agent handles a request exactly like typed input: it re-reads the list first, and it asks you before it writes the items it proposes or closes any. A few smaller writes come without a question. **w** saves the text it asks for, a question and its answer go into the Q&A log, **v** harvests the frozen agent before the review, which can add items to the list, and priority recommendations go into the list but change no task.

The TUI types only into an agent that is idle with an empty input box (the *composer* its messages mention), and never while the agent is working, waiting for an answer to a dialog, holding text you started typing, or scrolled back in tmux copy mode. It shows "Sent to the sitrep agent" when the request was submitted. Anything else opens a panel that says what happened. Recover according to what it says:

- **Typed but not submitted.** The request is in the agent's input box, but the TUI withheld the Enter, usually because the input box no longer held exactly the request. Go to the agent's pane and read the whole input box before you press anything. If the pane is scrolled back, leave copy mode first. Press Enter only when the input box holds exactly the request line. When it holds anything else, such as text typed before or after the request or a changed line, edit or clear it first.
- **Could not verify what happened.** The request may already have been sent. Read the agent's conversation before you press the key again, or the agent gets the request twice.
- **Not sent.** Nothing was submitted. Deal with the reason the panel gives: wait until the agent is idle, answer its dialog, send or clear your own draft, or leave copy mode. Then press the key again. When the panel says the agent was replaced before the Enter, the line had already been typed: look at the new agent's input box and clear any leftover line before you press the key again.

The detailed list of results is in the [reference](../reference/#request-results).

### How to Show One Kind of Item

The row above the list has one tab per kind of item: **All**, **Triage** (the questions to triage or decide, priority questions included), **Tasks** (tasks to pick, push reminders and other actions), **Recovery** (crashed agents' tasks) and **Watches**. Each tab shows how many open items it has. Two more tabs list something other than items. **Directions** holds the work directions ([How to Follow Work Directions](#how-to-follow-work-directions)). **Frozen**, the last tab, holds this repository's frozen agents ([How to Process a Frozen Agent End to End](#how-to-process-a-frozen-agent-end-to-end)). Press **→** and **←** to move between the tabs, or click one. A tab with nothing in it stays selectable and says so.

Inside a tab the list keeps its **Now** / **Next** / **Waiting** groups, **d** still shows the done and dismissed items of that kind, and the label filter applies on top of the tab. The status row then counts what the filter hides in this tab. On a narrow pane the tab labels get shorter, down to one character and the count. The full table is in the [reference](../reference/#tabs).

### How to Follow Work Directions

A work direction is a line of work that several items belong to, such as "stabilize CI". The sitrep agent proposes the directions, their summaries and one ranked order when you type `>d`, and saves them once you confirm.

1. Press **→** until the **Directions** tab is shown. Its number is how many directions there are; a `!` after it means at least one of them is `STALE` or `unknown`.
2. Read the rows. Each direction takes two lines: its rank, whether its summary is still `current`, when that was last checked, how many of its items are not done yet, its next step and its title, then its summary. A `STALE` direction shows instead why it went stale, such as `task archived: t2298`. When there is no direction yet, press **D** to ask the agent to propose them.
3. Press **Enter** on a direction to open its details: the whole summary and situation text, every reason it went stale, its items that are not done, grouped **Now**, **Next** and **Waiting**, and its linked trails. **Enter** on an item opens that item's details.
4. Press **z** to see the direction in its trail. `ait trails` opens with the direction's tasks marked and the tasks that must land before them. When some of the tasks cannot be marked, or none can, a dialog says so first; **Open trail** goes on. A direction with no linked trail says so and names the `>d` request.
5. Press **r** to re-check the list. A direction whose tasks, items or trails changed turns `STALE`. Press **D** on it to have the agent summarise it again; the ranks of the other directions stay as they are. A direction the agent has just saved reads `unknown` until the next re-check.

The last line of the tab counts the items that are not done and belong to no direction. **Enter** on it shows the **All** tab with only those items, and **F** or another tab shows all of them again.

### How to Process a Frozen Agent End to End

A [frozen agent]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}) keeps its saved output until you drop it, or until a restore or re-pick of it is confirmed. Each of these deletes the output, so copy out any text you want to keep first ([Drop a frozen record]({{< relref "/docs/tuis/frozenagent/how-to" >}}#drop-a-frozen-record)). The **Frozen** tab takes one agent from the freeze to the drop. It shows what is already done for the agent and names one next step at a time.

1. Press **→** until the **Frozen** tab is shown. It lists every frozen agent of this repository with its task, whether it can be dropped, whether it is finished, what it still needs and its next step. The number on the tab counts the agents, and a `!` after it means that at least one is not known to be finished. To find one agent, press **f** and type its whole window name, its task (`t42`) or its record id. **F** shows all agents again.
2. Press **Enter** on the agent to open its details. **Harvest**, **Review**, **Triage** and **Decisions** each say how far that part is. Two more lines answer two different questions:
   - **Drop** says whether the agent may be dropped. It reads `eligible` when the harvest covers the saved output, and also when there is no saved text to lose. It does not mean that anyone has read the output, or that its text is kept somewhere else.
   - **Processing** says whether the work on the agent is finished: the harvest covers its output (or there is no text to harvest), the output is reviewed, the items linked to it are triaged, and no decision from its session is open. When something is missing, the line names it. When something could not be checked, the line reads `unknown`, never `finished`.
3. Press **Enter** on the **Next** row, which starts the step it names, and look at the row again when the step is done. The TUI checks the agent again each time, so a step can turn out to be unnecessary. These are the steps it can name:
   - **Start the review**, **Resume the review** or **Review again** (**v**): the sitrep agent reads the whole output and shows you one proposal in its own pane. Answer it there. The review harvests the agent first, which can add a wrap-up question or a review case to the list without asking. Nothing in the proposal itself is written or closed until you accept it. **Not now** drops the proposal and leaves what the harvest added. Accepting it can also close the linked wrap-up questions, so there may be nothing left to triage. When a review was declined or interrupted, the next one goes on from what it had saved for this output. When nothing had been saved, it starts from the beginning.
   - **Triage** (**t**): a wrap-up question or review case that the harvest linked to this agent is still open.
   - **Decide** or **Inspect**: opens the item. Press **a** to ask the sitrep agent about it, and **x** to dismiss it with your decision as the reason. You then return to the frozen agent.
   - **Harvest** or **Refresh** (**r**): the harvest does not cover this output yet, or its record could not be read.
4. When the row reads **Ready to drop**, press **Enter** or **k** and confirm with **Drop**. The saved output is deleted for good, and the items the agent left in the list stay. The TUI drops only a finished agent. To drop one earlier, press **h** or **k** on it in `ait monitor` or a minimonitor, or **k** in `ait frozenagent`. Their dialogs show the same two lines about the drop and the processing, so read those first ([Drop confirmation]({{< relref "/docs/tuis/frozenagent/reference" >}}#drop-confirmation)).

After a finished review, the sitrep agent also recommends priorities for the follow-up tasks the run created. You can drop the frozen agent while those questions are open.

A `?` means that something could not be checked, and the text beside it says why. It never means that all is well. When **Next** reads **Wait**, a restore, a drop or a harvest is using the agent: try again when that ends. When it reads **Refresh**, press **r**. An item that "may belong to this agent" names the same task or window, but nothing ties it to this freeze. Open it under **May belong to this agent** and decide it yourself. The [reference]({{< relref "/docs/tuis/sitrep/reference" >}}#what-an-unknown-means) lists the reasons and what to do about each.

An agent whose output is empty needs no harvest and can still be reviewed. When the saved output is gone, there is nothing left to lose, so the drop is `eligible`, but a review is no longer possible and the processing stays unknown. The TUI's **k** refuses such an agent; drop it from a monitor or `ait frozenagent`.

### How to Filter by Label

On every tab except **Directions** and **Frozen**, press **f** to filter the list by task labels. The picker lists the labels of the tasks in the list, each with a count. **Space** checks a label, and **Enter** or **Apply** applies the filter. The list then shows only task items whose task has at least one of the checked labels. Items that are not tasks of this repository (triage, decisions, watches, push reminders, tasks of other projects) are hidden while the filter is on, and so are task items whose task file is missing. The status row names the filter and how many items it hides.

Press **F** to clear the filter. The filter lasts until you quit the TUI. It is never saved in the list.

### How to Recover a Missing Agent or a Damaged List

- **The agent is not running.** The status row starts with `press A: agent not running`. Press **A** to start a new sitrep agent above the TUI, or run `ait sitrep`.
- **The agent's state is unknown.** The status row starts with `agent: unknown` when the TUI cannot see the agent, for example when it runs outside tmux. **A** and the request keys are then hidden, and **v** and **t** on a frozen agent read `(offline)`: run `ait sitrep` from inside tmux to start or reach the sitrep agent.
- **The list is damaged.** A red banner says which file could not be read. The TUI keeps showing the last good view of it. Press **R** to restore the last good copy from the list's backup. The damaged file is kept beside it, and if it was repaired in the meantime, nothing is restored.

---

**Next:** [Reference](../reference/) — every key, column, result and setting.
