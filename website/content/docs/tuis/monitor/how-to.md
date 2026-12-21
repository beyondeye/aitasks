---
title: "How-To Guides"
linkTitle: "How-To Guides"
weight: 10
description: "Task-oriented guides for using ait monitor"
maturity: [stable]
depth: [intermediate]
---

### How to Start the Monitor

Start monitor through `ait ide`, or from a tmux session you already have open.

1. Run `ait ide`. It creates or attaches to the tmux session named by `tmux.default_session` in `project_config.yaml` (`aitasks` by default) and opens its `monitor` window. It runs monitor inside that session, which has the configured name.
2. Or, inside a tmux session you already have, run `ait monitor`. If that session has another name than `tmux.default_session`, see [How to Handle a Session-Name Mismatch](#how-to-handle-a-session-name-mismatch).

Monitor watches the current session and, by default, also lists the agents of every other aitasks session on the same tmux server. **M** turns that off for this monitor ([Multi-session view]({{< relref "/docs/tuis/monitor/reference" >}}#multi-session-view)).

### How to Read the Pane List

Use the pane list to see which agents need you.

The list has a `CODE AGENTS` section for agent windows and an `OTHER` section for shells, logs and other windows. TUI windows and companion panes, such as a minimonitor or a shadow, are not listed. Which windows count as agents and TUIs is set under `tmux.monitor` in `project_config.yaml`; `ait settings` does not edit those keys. See [Pane Classification]({{< relref "/docs/tuis/monitor/reference" >}}#pane-classification).

A card whose status badge reads `PROMPT` is waiting for your input, so act on those first: answer from the preview ([How to Work in a Pane From the Monitor](#how-to-work-in-a-pane-from-the-monitor)) or switch to the pane with **s**. The status follows the agent's task, so while monitor is open a card turns `ARCH` by itself when its task is archived, and blue `DONE` when the workflow run records that it reached its end. [Agent cards]({{< relref "/docs/tuis/monitor/reference" >}}#agent-cards) explains every badge, dot and marker, the [gate summary and phase]({{< relref "/docs/tuis/monitor/reference" >}}#agent-card-status-row) at the end of an agent's status row, and the short cards of [parked and frozen agents]({{< relref "/docs/tuis/monitor/reference" >}}#parked-frozen-and-other-cards).

### How to Work in a Pane From the Monitor

Answer an agent or run a command in any pane without leaving monitor.

1. Select the pane's card with **Up** and **Down**, or click it. The preview shows that pane's live output.
2. To send only an Enter, for example to let a waiting agent go on, press **Enter** now.
3. To type more, press **Tab** to move into the preview. The keys you type go to the pane, monitor's own keys included, except **Tab**, **Shift+Tab** and a few combinations such as Shift with an arrow.
4. Press **Tab** to cycle on: to the shadow column when the selected agent has a shadow and the terminal is wide enough to show it, then back to the pane list, where monitor's keys work again.

The column that receives your keys shows a green `LIVE` badge, or a yellow `PAUSED` one while it is scrolled back. [Zone Model]({{< relref "/docs/tuis/monitor/reference" >}}#zone-model) says when the shadow column appears, and [Mouse Interactions]({{< relref "/docs/tuis/monitor/reference" >}}#mouse-interactions) lists what clicks and the scroll wheel do.

### How to Switch tmux to the Focused Pane

Move your tmux client to a pane so you can work in it directly.

1. Select the pane's card in the pane list.
2. Press **s**.

Your tmux client switches to that pane's window, and a notification names it.

### How to Jump to Another TUI

Move to another aitasks TUI without leaving tmux.

1. In the pane list, press **j** to open the TUI switcher. In the preview, **j** goes to the pane, so press **Tab** until you are back in the list.
2. Select a TUI, or a running agent or brainstorm window.

The switcher focuses the window that already runs your choice, or opens a new window and starts it. [Navigating between TUIs]({{< relref "/docs/tuis" >}}#navigating-between-tuis) lists every target and the keys for picking another session. The switcher's **Shift+M**, which adds a [minimonitor beside a TUI]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-add-a-minimonitor-beside-any-tui), is not offered here, since monitor is the dashboard itself.

{{< static-img src="imgs/aitasks_tui_switcher_from_monitor.svg" alt="TUI switcher dialog opened from monitor" caption="The TUI switcher opened from monitor, where Shift+M is not offered." >}}

### How to Show Task Info for an Agent Pane

For an agent whose window name carries a task ID, such as `agent-pick-42` (or `agent-pick-42_1` for a child task), press **i** on its card. Monitor reads the task file again and opens a read-only dialog with the task's title, priority, effort, type, status and description. Press **p** in the dialog to switch between the task and its plan, and **q** or **Esc** to close it.

### How to Kill a Pane

Close a pane you no longer need. To keep an agent's output, [freeze it](#how-to-freeze-an-agent-instead-of-parking-it) instead.

1. Select the pane's card and press **k**.
2. The confirmation names the window and, for an agent, its task. Confirm.

When the window holds nothing but this pane and companion panes (a minimonitor or monitor, shadows, scratchpads), the whole window closes. When another pane is there, such as a shell or a second agent, only the selected pane closes. The agent's own shadow and scratchpad close with it, wherever they are. On a frozen card, **k** drops the frozen agent instead.

### How to Pick the Next Sibling Task

When an agent has finished a child task, start the next one from its card.

1. Select the agent's card (its window name must carry a task ID) and press **n**.
2. The dialog shows the current task and the suggested next ready sibling or child. Take the suggestion with its **Pick** button, or press **Choose sibling** to pick another ready sibling from a list.
3. Monitor opens the usual launch dialog for `/aitask-pick` on that task. Confirm it to start the new agent.

When the current task is done or archived, or is a parent task, monitor closes the current agent's pane as soon as you choose in step 2, before the launch dialog opens, but only when it can confirm the agent is still live. An agent it cannot confirm stays open, and a kill that fails leaves the pane open and shows an error. The launch dialog opens in every case, and cancelling it does not bring a closed pane back.

A [frozen]({{< relref "/docs/tuis/frozenagent" >}}) current agent is never closed this way, and the dialog says it is kept. The dialog then has a **drop frozen agent** checkbox, never ticked for you, because dropping deletes the frozen agent's kept capture for good; the [harvest]({{< relref "/docs/workflows/sitrep" >}}) that runs first, as with **k**, keeps only the items it finds in the agent's wrap-up. Ticked, monitor first checks for a few seconds that the new agent is running in its own pane, and drops the frozen agent only if that check passes and the frozen agent is still the one the dialog showed; otherwise it is kept, with a warning. Unticked, drop it later with **k**.

The dialog in step 2 warns when the pane will close, and monitor never closes a pane the dialog did not warn about. When monitor cannot read the current task's file, for example because the file is damaged or a folder it is in cannot be listed, the dialog says the pane will be kept, also for a parent task. Your choice applies to the agent you opened the dialog for, even if monitor moves its focus to another agent while the dialog is open.

### How to Launch a Shadow Agent

Start a [shadow agent]({{< relref "/docs/concepts/shadow-agent" >}}#what-it-is) beside an agent you are watching, to explain its output, help you answer its prompts or review its plan.

1. Select the agent in the pane list.
2. Press **e**. Press **E** instead to choose the code agent and model first; cancelling that dialog launches nothing.

The shadow opens beside the agent, by default in the same tmux window. Your focus stays in monitor, and when the terminal is wide enough the preview shows the shadow's output beside the agent's. **e** and **E** work on agent panes only; on any other pane they only show a warning. [Launching a shadow]({{< relref "/docs/workflows/shadow-agent" >}}#launching-a-shadow) has the placement settings and what happens when a shadow is already running, and the [Shadow Agent]({{< relref "/docs/workflows/shadow-agent" >}}) workflow shows how to drive it.

### How to Pick Shadow Concerns

Forward some of a shadow's review concerns to its agent, and reject or spin off the rest.

A card shows `◆!` when its shadow has a concern block you have not opened with **c** yet, and a toast invites you to press **c** for the selected agent.

1. Select the agent and press **c**. Monitor opens a checklist of the concerns in the shadow's newest [concern block]({{< relref "/docs/skills/aitask-shadow" >}}#the-concern-block). When there is nothing to pick, it says why instead: no shadow is bound (press **e** to launch one), the round was a clean review, or the shadow pane shows no concerns. When it cannot read a block the shadow wrote, you get a warning and the raw block rather than an all-clear.
2. Decide on each concern. Its row shows the priority and the part of the plan it targets and, when the shadow priced it, a short trade profile: its improve side (what addressing it would improve), its worsen side (what it would cost), and the effort. A panel below the list spells out the focused concern's profile. The keys below come with a suggested basis for the choice, which the picker does not enforce:
   - **Space** forwards a concern the change is obliged to address, or one that is a pure win.
   - **t** spins off a concern that is net-positive but not required here, or one that would be costly to address. It becomes a draft task, which you finalize with `ait create`.
   - **r** rejects a concern whose worsen side is at least as large as its improve side. The shadow [stops raising it]({{< relref "/docs/skills/aitask-shadow" >}}#rejection-suppression) for this task, and the same holds for a concern you spin off.

   **e** edits the text that will be copied, and **R** brings back a concern you rejected earlier.
3. Press **Enter** to confirm. The forwarded concerns are copied to your clipboard with a short preamble; paste them into the agent yourself. Rejections and spin-offs are saved at this point too. **Esc** cancels, and nothing is copied or saved.

Inside the picker, **r**, **t**, **e** and **R** are the picker's keys, not monitor's. [The shadow concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker) has the row layout, the trade-profile glyphs, every key and message, and what is skipped when the agent's window carries no task id. [How monitor offers concerns]({{< relref "/docs/tuis/monitor/reference" >}}#monitor-and-minimonitor) says when the `◆!` badge and the toast appear.

### How to Mark an Agent as Prioritized

Flag an agent that matters, so it stands out in every monitor.

1. In the pane list, select the agent and press **Space**. Its mark changes from a dim `☆` to `★`.
2. Press **Space** again to park it (`P`, next section), and a third time to clear the mark.

A prioritized mark only changes how the card looks: it does not reorder the list or change any counter. Marks are kept per user, outside every repository, so a mark shows in the monitors and minimonitors of all your projects and survives restarting them. A prioritized mark is dropped after two days. In [minimonitor]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-mark-an-agent-as-prioritized), **Space** always marks the agent it follows. [Agent marks]({{< relref "/docs/tuis/monitor/reference" >}}#agent-marks) has where marks are stored and when they are cleaned up.

### How to Park an Agent You Do Not Need to Watch

Park an agent you do not need to watch right now. It keeps running and monitor stops reading its pane. When you want its results but no longer its process, [freeze](#how-to-freeze-an-agent-instead-of-parking-it) it instead.

1. Press **Space** twice on the agent's card. The card shrinks to `P`, the window name and a dim `parked`.
2. Press **P** to hide every parked agent from the list, and **P** again to show them. While they are hidden, parking the focused agent moves the focus to the next visible card.
3. To unpark an agent, show parked agents with **P**, select it and press **Space**.

A parked agent stays counted in the session bar, as `N parked`, even while it is hidden. [What a parked mark changes]({{< relref "/docs/tuis/monitor/reference" >}}#agent-marks) lists the rest: it leaves the other counters, auto-switch never selects it, and a minimonitor that follows it keeps watching it.

### How to Freeze an Agent Instead of Parking It

Freeze an agent that has delivered. Its process ends and its terminal output is kept, so you can read it, restore the agent or re-pick its task later.

1. Press **f** on the agent's card and confirm with **Freeze** at `Freeze this agent?`. The [frozen-agent viewer]({{< relref "/docs/tuis/frozenagent" >}}) takes over the same pane, and the window keeps its name. The card shows a cyan `F` and a dim `frozen`, which [sitrep]({{< relref "/docs/workflows/sitrep" >}}) replaces with its own state once it has read the kept output.
2. To bring the agent back, press **s** to switch to its window, then press **R** (restore) or **P** (re-pick) in the viewer. Monitor's own **R** still means Restart, and on a frozen card it only reminds you of this. Copy what you want from the viewer first: a restore or re-pick that the resumed agent confirms deletes the kept output.
3. When you are done with it, press **k** on the frozen card to drop it. That deletes the kept output with the record, so it confirms with a red **Drop** button.

**P** hides frozen agents together with parked ones, and the session bar keeps counting them as `N frozen`.

**Z** freezes every agent on the machine, across all projects and parked agents included, not only those in this list. Its confirmation names the real count. Use it before you shut the machine down. [Freeze and restore agents]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}#freeze-an-agent-and-bring-it-back) explains when to restore and when to re-pick, and what each sitrep state on the card means.

A frozen agent's viewer can be closed while the frozen agent stays, and opened again later: see [How to Close and Reopen Frozen Viewers](#how-to-close-and-reopen-frozen-viewers).

### How to Close and Reopen Frozen Viewers

Close the viewers of frozen agents you are not reading, to free their windows, and open them again when you want the output back. The frozen agents and their kept output stay either way.

1. Press **F**. The dialog lists every frozen agent on the machine, grouped by project, each with its viewer's state, such as `open`, `exited` or `closed`.
2. Mark what you want with **Space**: one agent, or a project's header row to mark all of its agents. **a** marks everything that can be marked. **Enter** shows a row in full, with the task's description.
3. Press **o** to open the marked viewers, or **c** to close them. Closing asks for confirmation first, and warns when a marked viewer is in this monitor's own window. The warning reads the same in monitor and minimonitor, but only a minimonitor can close as a result: a monitor stays open.
4. Read the report. Monitor watches the batch and then gives, per project, how many viewers moved, with a reason for the ones it knows did not. A viewer that had not moved when monitor stopped watching is counted as `not yet moved`; press **F** again to check it.

An `exited` viewer, whose process died, comes back in place with **o**. A closed viewer of this project opens in this monitor's session; a closed viewer of another project opens in that project's own session. What a close takes with it, such as the viewer's minimonitor and scratchpad, and the meaning of every state and report line, are in the [frozen viewers dialog reference]({{< relref "/docs/tuis/monitor/reference" >}}#frozen-viewers-dialog-f).

### How to Cycle the Preview Size

Press **z** to cycle the preview through six sizes, from `S` (the smallest preview, the most room for the list) to `XL_3` (the list fits three agents and the preview takes the rest). The default is `M`, and a notification names each new size. [Preview Size Presets]({{< relref "/docs/tuis/monitor/reference" >}}#preview-size-presets) lists them all.

### How to Refresh the Pane List

Press **r** (or **F5**) to refresh the pane list and preview at once. Monitor also refreshes by itself every `tmux.monitor.refresh_seconds` seconds (3 by default), so you need this only when you do not want to wait.

### How the Shared Status Server Works

Monitor and minimonitor read pane status from one shared background status server instead of each scanning the panes, and scan by themselves while it is unavailable. [The shared status server]({{< relref "/docs/tuis/monitor/reference" >}}#the-shared-status-server) says when it starts and exits, which options make one instance scan on its own, and how to turn it off.

### How to Toggle Auto-Switch Mode

Let monitor move the focus to the agents that need you, so you do not have to scan the list.

1. Press **A**. The session bar shows `[AUTO]` while auto-switch is on, and the [agents header]({{< relref "/docs/tuis/monitor/reference" >}}#a-live-agents-card) shows a matching marker.
2. Press **A** again to turn it off.

While it is on and you are in the pane list, monitor moves the focus away from an agent that does not need you: to an agent waiting for your input first, otherwise to the agent that has been idle longest. It never selects a parked or frozen agent, or an idle agent whose task is done. An agent whose task is done but which waits at a prompt can still be selected.

### How to Quit

Press **q** in the pane list to quit monitor. When monitor runs in its own window, as `ait ide` opens it, that window closes; the rest of your tmux session keeps running.

### How to Handle a Session-Name Mismatch

Without `--session`, `ait ide` uses the session named by `tmux.default_session`, and refuses to run from inside a session with another name. Monitor itself watches a session of any name and never asks to rename it.

To use `ait ide` from such a session:

1. Detach from the session (**Ctrl-b d**) and run `ait ide`, which creates or attaches to a separate session with the configured name. The session you left keeps its name and its windows.
2. Or, from inside the session, run `ait ide --session <its name>`.

Either way, `ait ide` refuses when the session it would use already belongs to another project ([Multi-session view]({{< relref "/docs/tuis/monitor/reference" >}}#multi-session-view)).

Inside a session of a tmux server other than the [dedicated aitasks server]({{< relref "/docs/installation/terminal-setup" >}}#the-dedicated-tmux-server), `ait ide` refuses whatever the session's name; use step 1.

[Session Selection]({{< relref "/docs/tuis/monitor/reference" >}}#session-name-fallback-dialog) says which session monitor watches.

### How to Restart the Shared Status Server

Restart the status server when monitor or minimonitor keeps behaving as it did before a framework change that should have changed it, for example when it still lists a pane it should hide.

The [shared status server]({{< relref "/docs/tuis/monitor/reference" >}}#the-shared-status-server) runs the code it was started with for as long as anything is connected to it, so editing or pulling framework code in a checkout leaves it on the old code. [`ait upgrade`]({{< relref "/docs/commands/setup-install" >}}#ait-upgrade) stops the servers started from the project it upgrades, and open monitors start a fresh one from the new files.

1. In the project whose code changed, run:

   ```bash
   ait monitor --restart-server
   ```

   It stops the status server that this tmux server runs for this project's framework version, then starts a fresh one. Open monitors and minimonitors reconnect by themselves; you do not restart them.
2. If the behaviour still looks stale, run `ait monitor --server-status`. It lists each server with its start time and the checkout it was started from. Projects on the same framework version share one server, so another checkout can have started the replacement.
3. A server of another framework version belongs to the projects on that version: run `ait monitor --restart-server` from one of them.
4. If the command reports that the old server did not stop, it started nothing new. End that process by hand and restart again, as [When a server does not stop]({{< relref "/docs/tuis/monitor/reference" >}}#when-a-server-does-not-stop) shows.

The lines both commands print, their exit statuses and the `--version` option are in [Restarting a server]({{< relref "/docs/tuis/monitor/reference" >}}#restarting-a-server---restart-server) and [Listing the servers]({{< relref "/docs/tuis/monitor/reference" >}}#listing-the-servers---server-status).

---

**Next:** [Reference]({{< relref "/docs/tuis/monitor/reference" >}}): every key, card field, configuration key and command-line option.
