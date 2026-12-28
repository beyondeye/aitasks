---
title: "How-To Guides"
linkTitle: "How-To Guides"
weight: 10
description: "Task-oriented guides for using ait minimonitor"
maturity: [stable]
depth: [intermediate]
---

### How to Start Minimonitor Manually

Most agent windows get a minimonitor from the launch that opened them, and it closes when its agent exits; [Lifecycle]({{< relref "/docs/tuis/minimonitor/reference" >}}#lifecycle) says which launches add one and when it closes. Start one by hand when an agent window has none, for example beside an agent you started yourself or after you quit the sidebar.

1. Split a new pane beside the agent in its tmux window.
2. Run `ait minimonitor` in that pane.

It refuses to start in a window that already has a monitor or minimonitor, and one started in a window with no other pane closes again by itself; see [When one opens]({{< relref "/docs/tuis/minimonitor/reference" >}}#when-one-opens) and [Closing when it is alone]({{< relref "/docs/tuis/minimonitor/reference" >}}#closing-when-it-is-alone). Beside an aitasks TUI, the TUI switcher does this for you (next section).

### How to Add a Minimonitor Beside Any TUI

Add a minimonitor to a TUI window, such as the board, so its agent list gets you back to any code agent without reopening the switcher.

1. In any aitasks TUI other than monitor and minimonitor, press **j** to open the TUI switcher.
2. Press **Shift+M**. The switcher shows it as `(Shift+M) minimonitor` on its second hint line, and only when that window has no monitor or minimonitor yet. Plain **m** still opens the full monitor.

A minimonitor split opens on the right of the TUI you opened the switcher from, even if you browsed another session in the switcher, and focus returns to that TUI. `tmux.minimonitor.auto_spawn: false` does not block it, because that setting covers automatic splits only. A window that already holds three or more panes other than monitors, minimonitors, shadows and scratchpads gets a warning instead of a split. Quitting the TUI closes the minimonitor too, unless another pane you added still uses the window.

### How to Read the Agent List

The pane shows the agent it follows at the top and every other agent below it, so you can watch your own agent and spot the others that need you.

- The pinned card at the top shows the **followed agent**, the pane minimonitor follows in its own window, normally the agent there. Its header names the session, and the card shows the window name, the agent's mark and its workflow phase. It shows no live status, so it does not turn `ARCH` or `DONE` when the agent's task lands; the list below and [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}) show that. The header and name are fixed when the card is first drawn, so renaming the window afterwards does not change them. A minimonitor started in a window whose name does not start with an agent prefix reads `── this window · <session> ──`, and while the name does not start with one, the keys that act on the followed agent warn instead of acting.
- The list below it holds every other agent, from every aitasks session on this tmux server, in the same order as [monitor's pane list]({{< relref "/docs/tuis/monitor/reference" >}}#pane-order). Panes that are not agents, such as a shell or a log, follow in an `other (N)` section. TUI windows and companion panes are not listed.
- Each agent card shows the mark, a status dot, the window name without its agent prefix and a status label. A magenta `PROMPT` card is waiting for your input. When the window name carries a task ID, a dimmed second line shows the task's title and a third line its workflow phase and gate summary. The phase is a hint about where the task is in its workflow; no key depends on it.
- Arrows at the right edge of a card, such as `⇄ t42`, mean that its task and the named one list the same files; see [How to See Which Tasks Change the Same Files](#how-to-see-which-tasks-change-the-same-files).

The [Agent list]({{< relref "/docs/tuis/minimonitor/reference" >}}#agent-list) reference describes each card line, the phase glyphs and how the lines shorten in a narrow pane; [agent cards]({{< relref "/docs/tuis/monitor/reference" >}}#agent-cards) explains the status labels, the dot colours and the time beside each label. The session bar, with the agent counters, is hidden unless you set `tmux.minimonitor.session_bar: true`; its counters are the ones described under [Multi-session view]({{< relref "/docs/tuis/monitor/reference" >}}#multi-session-view).

### How to Use the Mouse

Click a card to select it, scroll the list with the wheel or by dragging the scrollbar, and click the buttons of the task-info dialog and the TUI switcher. A list scrolled to its end stays at the bottom as agents come and go; [Scrolling]({{< relref "/docs/tuis/minimonitor/reference" >}}#scrolling) has the rules.

### How to Move Between Minimonitor and the Agents

- **Up** / **Down** select a card in the list. **Shift+Up** / **Shift+Down** [jump between projects](#how-to-jump-between-projects), and **Shift+Left** / **Shift+Right** [filter the list](#how-to-filter-the-list).
- **Tab** moves tmux focus to the followed agent's pane, so your next keystrokes go to the agent. The followed pane is the first pane in the window, in tmux's pane order, that is not minimonitor, a shadow, a scratchpad, another companion or the [sitrep TUI]({{< relref "/docs/tuis/sitrep" >}}). That is normally the agent, but a shell placed before the agent's pane is followed instead, and Tab goes to the shell. With no such pane, Tab warns.
- **Enter** sends one Enter keystroke to that same pane while focus stays on minimonitor, which unblocks an agent waiting for Enter.
- **s** switches tmux to the selected card's window and confirms with a notification.
- To come back from the agent pane, use tmux's own keys: `Ctrl-b o` cycles through the panes of the window, and `Ctrl-b` followed by an arrow key moves to the neighbouring pane. Use your own prefix if you remapped `Ctrl-b`.

Other aitasks TUIs each run in their own window, which you reach with the [TUI switcher](#how-to-jump-to-another-tui). [Keyboard shortcuts]({{< relref "/docs/tuis/minimonitor/reference" >}}#keyboard-shortcuts) lists every minimonitor key and what it acts on.

### How to Show Task Info for an Agent

1. Select the agent's card and press **i**, or press **I** (Shift+i) for the followed agent, which the list never holds.
2. Read the task detail dialog, the same one the other TUIs open.

A card whose window name carries no task ID gets a warning instead.

### How to Pick a Task by Number

When an agent finishes, it usually names the tasks it created, or the one to pick next, as bare numbers. Act on one without leaving the window:

1. Press **p** and type the task number: `1310`, or `1310_2` for a child task. A leading `t` is accepted.
2. Press Enter. The task's details open with **OK**, **Move to column** and **Cancel**, and a **kill followed agent** checkbox.
3. Choose what to do:
   - **OK** opens the usual launch dialog, where you pick the code agent, the model and where the new window goes. Tick **kill followed agent** first to close the agent this minimonitor follows once the new one has launched; leave it unticked to run both. The new agent always starts first.
   - **Move to column** files the task on the board instead. The list holds the board's columns, "Unsorted / Inbox" included, with the task's current column marked, and `＋ New column…`, which asks only for a title, gives the column a colour by itself and adds it at the right-hand end of the board. The task goes to the bottom of the column, in the followed agent's own project; the move is written to the task file, so `ait board` shows it at its next refresh. The button is offered for parent tasks only, because child tasks have no board card.

Unlike **n**, which suggests the followed task's next ready sibling and lets you choose another (for a parent task, both come from its ready children), **p** reaches any task. When the task is not `Ready`, or still waits on an unfinished dependency, the dialog says so and the button reads **Launch anyway**. The dialog also warns when an agent for that task is already running in this session. A number that matches no task gets a warning and launches nothing.

When the followed agent is [frozen]({{< relref "/docs/tuis/frozenagent" >}}), the dialog has a **drop frozen agent** checkbox instead of **kill followed agent**, and **n**'s dialog offers the same box. Dropping deletes the frozen agent's kept capture for good, so the box is never ticked for you, and the line under it warns once you tick it. Unticked, the frozen agent stays. Ticked, minimonitor first checks for a few seconds that the new agent is running in its own pane. If the new agent exits during that check, or the frozen agent was restored or frozen again, nothing is dropped and a warning says so; drop it later with **k**. Once the check passes the drop goes ahead, even if the new agent exits afterwards. Before deleting, the drop runs a [harvest]({{< relref "/docs/workflows/sitrep" >}}) as **k** does: it keeps only the items it finds in the agent's wrap-up, if there are any, and never the capture itself. The drop closes the frozen agent's pane and its shadow and scratchpad panes, and leaves the new agent's pane alone.

### How to Launch a Shadow Agent

Press **e** to launch a shadow agent beside the code agent you follow, or **E** to choose its code agent and model first. The shadow reads the agent's terminal output and helps you with it: it explains what the agent is doing, helps you answer a prompt, interrogates a plan before you approve it, or reviews the code the agent wrote. It never types into the agent's pane.

By default the shadow opens in the same window as the agent. Like minimonitor it never appears in the agent list, and it closes when the agent it shadows exits. One shadow runs per followed agent, so a second **e** for the same agent is refused. Where it opens and which agent and model it runs as are set in [`ait settings`]({{< relref "/docs/tuis/settings" >}}); see [Shadow configuration]({{< relref "/docs/workflows/shadow-agent" >}}#configuration).

The [Shadow Agent]({{< relref "/docs/workflows/shadow-agent" >}}) workflow shows what to ask the shadow once it runs, and the [Shadow agent]({{< relref "/docs/concepts/shadow-agent" >}}) concept page says what a shadow is for.

### How to Open a Scratchpad

Press **o** to open a [scratchpad]({{< relref "/docs/tuis/scratchpad" >}}), a small notes editor, in a split of the followed agent's pane. When the agent works on a task (its window is `agent-pick-<id>`, `agent-qa-<id>` or `agent-resume-<id>`), the scratchpad holds that task's notes: they are saved as you type, come back when you press **o** after re-picking the task, and are deleted when the task is archived. Any other agent gets an unsaved pad, and minimonitor warns first that the notes will not be saved.

The scratchpad never appears in the agent list. It closes when its agent exits or is killed, and stays open while the agent is frozen and restored. Where it opens, and the rule of one pad per task and per agent, are in the [scratchpad reference]({{< relref "/docs/tuis/scratchpad/reference" >}}#configuration) and its [lifecycle rules]({{< relref "/docs/tuis/scratchpad/reference" >}}#lifecycle-rules); the [scratchpad how-to guides]({{< relref "/docs/tuis/scratchpad/how-to" >}}) cover copying notes into the agent and a pad that opens read-only.

### How to Read the Task in Plain Words

Press **w** to read what the followed agent's task is about, in a few short paragraphs, without scrolling back through a shadow's output.

1. The description has to be written once: open a shadow with **e** and type `>t` in it (see [The task in plain words]({{< relref "/docs/skills/aitask-shadow" >}}#the-task-in-plain-words-t-tr)). It is saved for the task, so it stays available after the shadow closes. [`/aitask-priority`]({{< relref "/docs/skills/aitask-priority" >}}) also writes it, for each task it assesses that has none or an out-of-date one.
2. Press **w** in minimonitor. Scroll with the arrow keys and close with **Esc**.
3. If the title says `out of date`, the task or its plan has changed since. The line under the title says what changed. To have it written again, type `>tr` in the shadow.

The board and `ait trails` show the same description in their task details. What minimonitor says when there is nothing to show is in the [reference]({{< relref "/docs/tuis/minimonitor/reference" >}}#plain-words-description).

### How to See Which Tasks Change the Same Files

When several agents work in one checkout, two of them can edit the same file. Each card shows at its right edge whether its task's plan lists a file that another running task's plan lists too:

- `⇄ t42`: one file is shared with task 42. `⇄⇄` means 2 or 3 files or a shared directory, `⇄⇄⇄` 4 or more, and `+1` that one more task shares some.
- `?`: this is not known.
- nothing: the approved lists have no file in common.

1. To see the files, press **O** in the minimonitor beside that agent. The dialog lists each overlapping task, its phase and the shared files.
2. Decide what to do. Minimonitor never stops an agent, so this is up to you: let one of the two finish and commit first, tell both agents about the shared file, or leave it when the edits are far apart.
3. For a `?`, the dialog gives the reason. Often a running task has no approved file list yet, because its agent is still planning. While one such task is running, no card can show the empty state, so expect `?` on most cards at first. It also returns when an approved plan is changed, but not when the agent adds its closing notes at the end.

The mark compares what the plans list, not what the agents have edited, and an agent can edit a file its plan does not list. No mark therefore does not mean that a file is safe to edit. [`ait claims`]({{< relref "/docs/commands/claims" >}}) explains where the lists come from, and [File overlaps]({{< relref "/docs/tuis/minimonitor/reference" >}}#file-overlaps) has the rules.

### How to Pick Shadow Concerns

When the shadow interrogates a plan, reviews an implementation or diagnoses errors, it lists its concerns in a block you can pick from. Forward the ones that matter to the followed agent without retyping them:

1. Make sure a shadow runs for the agent (press **e** if not). When it raises concerns, minimonitor shows a toast once per block, such as `Shadow raised 2 concern(s) — press 'c' to pick`.
2. Press **c**. A checklist opens with one row per concern: its number, highlighted and the same as in the shadow's explanation, its priority, the part of the plan or code it targets and, for a concern that priced itself, what addressing it would improve, what it would cost and the effort. Findings the shadow reports only for your judgement are listed apart, under **Informational**.
3. Decide for each row:
   - **Space** forwards it, for a concern this change has to address, or a clear win at low effort;
   - **t** spins it off as its own draft task, for a real concern that this change does not need; see [How to Spin a Concern Off as Its Own Task](#how-to-spin-a-concern-off-as-its-own-task);
   - **r** rejects it, when addressing it would cost at least as much as it gains; the shadow then stops raising it for this task ([Rejection suppression]({{< relref "/docs/skills/aitask-shadow" >}}#rejection-suppression));
   - or leave it unmarked.

   **R** lists what is already rejected for this task and lets you bring entries back.

   After a [cost-benefit triage]({{< relref "/docs/skills/aitask-shadow" >}}#cost-benefit-triage) (`>ct` in the shadow's pane), alternatives appear below the concern they belong to, with a letter after its number, and triaged rows carry a tag: `3a` with `rec` is a recommended alternative for concern 3, and `3` with `swap` is the original it would replace. Forward one row per concern. **r** rejects the whole concern even on a `swap` row; to turn down only its expensive remedy, forward the cheaper row instead.
4. To change the text before it is copied, press **e** ([How to Edit the Payload Before It Is Copied](#how-to-edit-the-payload-before-it-is-copied)).
5. Press **Enter** to confirm, then paste the clipboard into the followed agent. The forwarded concerns are copied with a short preamble. Rejections and spin-offs are saved only now, and **Esc** discards all of it.

Minimonitor never types into the agent: the clipboard is the only way the concerns reach it. If no shadow is running, **c** tells you to press **e**. A review round that found nothing reports `Clean review (round 3) — no concerns`. When some lines of the block could not be read, a warning above the list says how many, and **u** shows those lines with the raw block before returning you to the checklist; when no line could be read, minimonitor warns and shows the raw block at once. If the key hints disappear in a very short pane, make the pane taller.

[The shadow concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker) has the rules: the row layout and trade-profile glyphs, the detail panel and decision reminder, the rejected list, the narrow and short layouts, what confirming saves, and what differs in minimonitor.

### How to Spin a Concern Off as Its Own Task

Keep a concern that is real but secondary without growing the plan you are reviewing.

1. In the shadow concern picker, press **t** on the concern. Its row shows `»` and, unlike a rejected row, stays bright.
2. Confirm the picker. Each concern you marked becomes a draft task in `aitasks/new/`, and the toast lists the draft paths with an `ls` selector for exactly this batch, because other drafts may sit in the same directory.
3. Finalize the drafts you want with `ait create`, and delete an unwanted one with `rm`.

A spun-off concern is also recorded for this task, so the shadow stops raising it. When the drafts were created but that record could not be written, the warning says so: the concern will come back next round, and spinning it off again would create a duplicate draft. What a draft carries is listed under [The shadow concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker).

### How to Edit the Payload Before It Is Copied

Change the text that lands on the clipboard, for example to shorten a long concern or add a sentence of your own.

1. Mark the concerns to forward with **Space**.
2. Press **e** in the picker. The editor shows exactly the text that will be copied. It is an ordinary text box: **shift+arrows** select and **ctrl+z** undoes.
3. Press **ctrl+s** to save and return to the picker, or **Esc** to return without keeping the edit.
4. Confirm the picker. The toast reads `Edited payload copied to clipboard.`

If you change the forward marks after saving the edit, the picker copies the regenerated text instead and warns that your edit was discarded. The edit changes only the clipboard: rejections and spin-offs record each concern's original text. When **e** or **ctrl+s** is refused, see the picker's [keys]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker).

### How to Run the Auto-Recheck Loop

Reviewing a plan with a shadow is a loop: the shadow raises concerns, the agent revises, and the shadow has to review again. The auto-recheck loop asks the shadow for that next round for you.

1. Launch a shadow with **e** and let it review.
2. Press **L**. A line above the list shows `⟳ auto-recheck ARMED`. If the loop cannot arm, the warning says why; one that says "try again" usually clears a moment later.
3. Forward concerns as usual. Each time the followed agent has done new work and settled back at a prompt, minimonitor types a one-line recheck, naming the next round, into the shadow pane.
4. When a new review raises costly concerns, minimonitor also types `>ct` into the shadow for you. Wait for the answer before you pick with **c**: it lists the same concerns with cheaper alternatives. To send only rechecks, [turn the automatic `>ct` off](#turn-the-automatic-ct-off-or-on).
5. Press **L** again to disarm.

In the other minimonitors, the agent's card shows `∞` after `◆` while its loop is armed, so you can see from any window which agents have one. `∞!` means that loop is on hold: go to that agent and read the line in its own minimonitor.

Minimonitor types only into the shadow pane. It never types into the followed agent, so forwarding concerns stays a clipboard step you confirm.

#### Turn the automatic `>ct` off or on

If you would rather ask for a [cost-benefit triage]({{< relref "/docs/skills/aitask-shadow" >}}#cost-benefit-triage) yourself, open `ait settings`, go to the Tmux tab and set `shadow_loop_auto_triage` to `false`. The setting is read each time you press **L** to arm, so press it twice to apply a change to a loop that is already armed.

The loop sends no `>ct` for a review that was already on the shadow's screen when you armed, or for one whose concerns you have confirmed in the picker. Leaving the picker with **Esc** settles nothing, so the `>ct` can still go out.

#### When the loop is on hold

When the line reads `holding`, the loop is still armed but has not submitted its request, a recheck or a `>ct`, because doing so now could go wrong. Act on what the line names:

- **shadow scrolled back**: scroll the shadow pane to the bottom or press **q** in it, and the request goes out by itself. Minimonitor never takes the shadow out of scroll-back for you.
- **shadow frozen**: restore the shadow, and the next request goes out by itself.
- **Enter withheld**: the request text is waiting in the shadow's input box. Submit it there, or clear it, and the loop goes on once the shadow has settled.
- **triage withdrawn**: you opened the concern picker while `>ct` was being typed, so it was not submitted. Clear it in the shadow's input box, or submit it if you still want the triage.
- **will retry**: when the line reads **shadow showed a dialog** or **shadow pane unreadable**, the request text may already be in the shadow's input box; if it is, submit or clear it there. Otherwise there is nothing to do; the loop checks again.

When the loop disarms itself, for example because the shadow pane has gone, the line clears and a warning names the reason. To read the reason after the warning has gone, run `ait minimonitor --loop-log` from any shell, or `ait minimonitor --loop-log 100` for more events, and include its lines when you report a problem. Every state and hold line, the disarm reasons and what the log records are in the [Auto-recheck loop]({{< relref "/docs/tuis/minimonitor/reference" >}}#auto-recheck-loop) reference.

The loop notices new work by watching the agent's pane. A revision that leaves the visible output unchanged and adds no scrollback is invisible to it, so the loop does not fire; ask the shadow to refetch and recheck yourself.

### How to Mark an Agent as Prioritized

Flag the agent you are watching so that it stands out in every monitor and minimonitor, in every project.

Press **Space**. It cycles the followed agent's mark from unmarked (dim **☆**) to prioritized (**★**), then parked (**P**), then back to unmarked, whichever card in the list is selected.

The mark shows in every other monitor and minimonitor without a restart, and survives restarting them. A prioritized mark puts a **★** on the agent's card, and the other minimonitors list the agent under their [`starred` filter](#how-to-filter-the-list). In this minimonitor it stays in the pinned card, which no filter hides. The mark changes nothing else about the agent. Parking says you do not need to watch the agent: elsewhere it shows as a plain parked card that is no longer checked, and monitor's **P** or minimonitor's `active` filter hides it. Parking the followed agent does not stop this minimonitor watching it: its pinned card stays live, and **L** and **c** keep working.

The cards in the list show their marks but cannot be changed from here. To mark or unpark another agent, press **Space** on its card in [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}). Prioritized marks expire after two days and parked marks never do; where marks are stored and when they are cleaned up is in [Agent marks]({{< relref "/docs/tuis/monitor/reference" >}}#agent-marks).

### How to Freeze the Agent You Are Done With

Parking keeps the agent running. Freezing ends its process and keeps its output, which costs less once the agent has said everything you needed.

1. Press **f** and confirm with **Freeze**. The agent's pane does not close: the [frozen-agent viewer]({{< relref "/docs/tuis/frozenagent" >}}) takes it over and replays the captured output, so the window keeps its name and layout, and minimonitor stays open beside it.
2. To bring the agent back, press **Tab** to move into the viewer, then **R** to restore it there, or **P** to re-pick its task with a fresh agent, which often costs less.

A frozen agent's card shows a cyan **F**, and `frozen` or, once [sitrep]({{< relref "/docs/workflows/sitrep" >}}) has read the kept output, its sitrep state; [Freeze and restore agents]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}) says what each state means. The pinned card of a frozen agent shows no workflow phase, since there is no process to have one. **Space** still cycles the mark of a frozen followed agent, and **p** still picks a task by number.

- **k** drops the frozen agent after a confirmation with a red **Drop** button, because it deletes the captured output along with the record and closes the viewer pane. A verified restore or re-pick deletes it too, so copy what you need first.
- **Z** freezes every aitasks agent on this machine, in other projects and parked ones included, not only the agents in this list. The confirmation names the real count, which is often larger than what you see.
- **F** lists every frozen agent on this machine, by project, with the state of its viewer, and opens or closes the viewers you mark. The frozen agents stay either way. It works as in monitor: see [How to Close and Reopen Frozen Viewers]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-close-and-reopen-frozen-viewers). Closing the viewer beside this minimonitor usually closes this minimonitor too, and the confirmation warns when it might.

The [pinned card]({{< relref "/docs/tuis/minimonitor/reference" >}}#the-pinned-card) and [list cards]({{< relref "/docs/tuis/minimonitor/reference" >}}#list-cards) references show the frozen card lines in full.

### How to Jump to Another TUI

Press **j** to open the TUI switcher. It lists the TUIs, your configured git TUI, a Sitrep row and the running code agent and brainstorm windows; minimonitor itself is not listed. Select a target, and the switcher focuses the window already running it or opens a new one. [Navigating between TUIs]({{< relref "/docs/tuis" >}}#navigating-between-tuis) has the full list and the multi-session controls.

{{< static-img src="imgs/aitasks_tui_switcher_from_minimonitor.svg" alt="TUI switcher dialog in the narrow minimonitor layout" caption="The TUI switcher opened from minimonitor, in its narrow layout." >}}

### How to Keep the Agent List Current

The list refreshes by itself every `tmux.monitor.refresh_seconds` seconds (3 by default), and launching or killing an agent from minimonitor refreshes it at once; there is no refresh key. Minimonitor reads the panes from the same [shared status server]({{< relref "/docs/tuis/monitor/reference" >}}#the-shared-status-server) as monitor, so after a framework code change run `ait monitor --restart-server` if the list still behaves as it did before.

### How to Toggle the Multi-Session View

By default the list holds the agents of every aitasks session on this tmux server, each session under a `── <session_name> ──` divider that cannot be selected. Press **M** (Shift+m) to show only the session this minimonitor runs in, and **M** again to go back. The toggle lasts only while this minimonitor runs, and it does not change the full monitor's own **M**; see [Multi-session view]({{< relref "/docs/tuis/monitor/reference" >}}#multi-session-view).

### How to Jump Between Projects

In the multi-session view, when the list is longer than the pane, press **Shift+Down** to scroll the next project's divider to the top and select its first agent, and **Shift+Up** for the previous project. The current project is the one whose card is selected, or the one at the top of the list when no card is. The jump wraps around, skips the `other` section, and releases the bottom pin described under [Scrolling]({{< relref "/docs/tuis/minimonitor/reference" >}}#scrolling). When the whole list fits the pane, or in the single-session view, the keys do nothing.

### How to Filter the List

Narrow the list to one kind of agent, for example to the agents still implementing, to the ones waiting for your review, to the ones you parked or froze, or to the ones you marked as prioritized.

1. Press **Shift+Right** to step forward through `all` → `active` → `PLAN` → `IMPLEMENT` → `REVIEW` → `POSTIMPL` → `DONE` → `inactive` → `starred` → `all`, or **Shift+Left** to step back.
2. Read the line above the list, such as `filter: IMPLEMENT  ⇧←→`. It names any filter other than `all`, so a forgotten filter cannot hide agents without your noticing.

`active` hides parked and frozen agents, the phase stops show only live agents in that [workflow phase](#how-to-read-the-agent-list), `inactive` shows only parked and frozen ones, and `starred` shows only the agents [marked as prioritized](#how-to-mark-an-agent-as-prioritized), frozen ones included; the [List filter]({{< relref "/docs/tuis/minimonitor/reference" >}}#list-filter) reference lists what each stop shows. Each change selects the first agent of the new list and scrolls it into view.

The filter is shared by every minimonitor on the tmux server: change it in one pane and the others follow at their next refresh, and a minimonitor you open later starts with it. If a change cannot be shared, a warning says so and the pane goes back to the shared filter. If you press **q** before a change has been shared, minimonitor waits a few seconds; when the change is still not shared it stays open with a warning, and **q** again quits. Monitor's own **P** filter is separate.

### How to Collapse the Key Hints or Open the Full Key Help

The key hints at the bottom of the pane take about ten rows of a short minimonitor pane.

1. Press **x** to collapse them to one line, `x:keys H:help`, and give the rows to the agent list. Press **x** again to bring them back. Every other minimonitor on the tmux server usually follows within one refresh, and every minimonitor you open afterwards starts the same way; the [Key hints]({{< relref "/docs/tuis/minimonitor/reference" >}}#key-hints) reference says where the choice is kept.
2. Press **H** (Shift+h) to open the full key help, every key with a short explanation. It ends with a legend of the glyphs and colours on an agent's card, including the shadow's concern count. Scroll it with the arrow keys or Page Up / Page Down, and close it with **Esc**, **q** or **H**.

If the choice cannot be saved or shared, the hints still collapse in this minimonitor and a warning says so. The hints and the help always show the keys you bound with **?**, the shortcut editor, and a long binding such as `ctrl+y` is shown as `^y`. In a short pane with banners above the list, the full hints shrink to their first two rows, which with the default keys still show `x` and `H`.

### How to Restart Every Minimonitor

A running minimonitor keeps the code it started with. After `ait upgrade`, restart them all from any shell:

```bash
ait minimonitor --respawn-all --dry-run   # list what would change
ait minimonitor --respawn-all
```

This restarts the minimonitor in every code-agent window of every tmux session, each in its own pane, and adds one to each agent window that has none, frozen agents included. A window whose agent has exited, leaving only a shell, is skipped, and the output says it has no agent. Add `--existing-only` to restart without adding any. An armed [auto-recheck loop](#how-to-run-the-auto-recheck-loop) does not survive the restart; arm it again with `L`.

To close them all instead, including any beside another TUI, run `ait minimonitor --despawn-all`. A minimonitor you started by hand in a shell also takes that shell's pane with it when it was the shell's only job, ran in the foreground, and the pane is not the window's last one; otherwise the shell is kept and the output says why. The options and the output lines are in the [command-line options]({{< relref "/docs/tuis/minimonitor/reference" >}}#command-line-options) reference.

### How to Quit

Press **q** to close minimonitor, for example to get the sidebar column back while the agent keeps running. The rest of the window is unaffected. If a [filter](#how-to-filter-the-list) change is still being shared, **q** waits for it first.

### Pairing Minimonitor with Monitor

A typical layout runs monitor as the dashboard and a minimonitor beside each agent:

- **Window 0, `monitor`**: the full dashboard from `ait monitor` (or `ait ide`), with the pane list, preview and every control.
- **Window 1, `agent-t42-...`**: a code agent in the left pane and its minimonitor in the right one.
- **Window 2, `agent-t43-...`**: another agent window with its own minimonitor.
- **Further windows**: the board, the code browser, settings and brainstorm, all reachable with **j**.

From an agent window, **Tab** moves into the agent pane and **j** takes you back to the dashboard. From monitor, **s** on an agent card switches to that agent's pane, beside its minimonitor; see [How to Switch tmux to the Focused Pane]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-switch-tmux-to-the-focused-pane).

### Configuring Auto-Spawn

Two keys in `aitasks/metadata/project_config.yaml` control the automatic minimonitor splits:

```yaml
tmux:
  minimonitor:
    auto_spawn: true   # set to false to stop the automatic side splits
    width: 40          # width of the minimonitor pane, in columns
```

Edit the keys in `project_config.yaml`; `ait settings` does not show them. `auto_spawn: false` turns off the automatic splits only: the TUI switcher's **Shift+M** still adds a minimonitor on request ([How to Add a Minimonitor Beside Any TUI](#how-to-add-a-minimonitor-beside-any-tui)). Which window names get a minimonitor, whether the session bar shows, and the `tmux.monitor` keys minimonitor shares with monitor are in [Configuration]({{< relref "/docs/tuis/minimonitor/reference" >}}#configuration).

---

**Next:** [Code Browser]({{< relref "/docs/tuis/codebrowser" >}}), for reviewing diffs with task-aware annotations.
