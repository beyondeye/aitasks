---
title: "Minimonitor"
linkTitle: "Minimonitor"
weight: 17
description: "Compact sidebar variant of the ait monitor TUI for watching code agents"
maturity: [stable]
depth: [intermediate]
---

`ait minimonitor` is a narrow sidebar TUI that sits beside a code agent in the agent's own tmux window. It lists the running code agents of every aitasks session on this tmux server with their status, so you can keep watching the agent next to you, and see which others need you, without giving the screen to the full [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}) dashboard.

You rarely start it yourself ([How to Start Minimonitor Manually]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-start-minimonitor-manually) covers when you do). When an aitasks TUI launches a code agent in a new window, for example when you pick a task from the board, it adds a minimonitor split beside the agent. When the agent it sits beside exits, minimonitor usually closes with it. A pane you opened yourself in that window, such as a shell, keeps it open. Beside an agent you started yourself, minimonitor closes once it is the last pane in its window, unless you opened a shadow or a scratchpad for that agent, which makes it close with the agent. Your next agent gets a new one when its launch adds one; see [Lifecycle]({{< relref "/docs/tuis/minimonitor/reference" >}}#lifecycle) for which launches do, and for the exact rules.

{{< static-img src="imgs/aitasks_minimonitor_main_view.svg" alt="Minimonitor in a right-side split beside a code agent pane" caption="Minimonitor running beside a code agent in the same tmux window." >}}

> **Customizable keys:** every shortcut here can be rebound. Press `?` in this
> TUI for the in-place editor, or open
> [Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}).

## Layout

The top of the pane is the **followed agent**, the agent in minimonitor's own window, pinned on its own card. Below it the list holds every other agent, grouped by tmux session, then an `other` section for panes that are not agents, such as a shell. TUI windows and companion panes, such as a shadow agent or a scratchpad, are never listed. The key hints run along the bottom. A session bar with the agent counters is shown above the pinned card only when you set `tmux.minimonitor.session_bar: true`; it then also flags when `aitask-data` or `main` falls behind origin, for example `· ↓3`, which the [Syncer]({{< relref "/docs/tuis/syncer" >}}) can pull. [Agent list]({{< relref "/docs/tuis/minimonitor/reference" >}}#agent-list) describes every line of the pane.

## Minimonitor and monitor

Both TUIs list the agents of every aitasks session on the tmux server by default, sort them the same way and read the same status. They differ in where they run and in what their keys act on:

| | `ait monitor` | `ait minimonitor` |
|---|---|---|
| Where it runs | Its own tmux window | A side split in an agent window, 40 columns wide by default |
| Preview of the agent's output, and typing into it | Yes | No: **Tab** moves to the agent beside it and **Enter** sends it an Enter |
| What agent keys act on | The focused card | The followed agent, whichever card is selected |
| Hiding parked and frozen agents | **P** | The [list filter]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-filter-the-list), **Shift+Left** / **Shift+Right**, shared by every minimonitor on the server |

A typical layout runs monitor in its own window as a dashboard and a minimonitor beside each agent; see [Pairing Minimonitor with Monitor]({{< relref "/docs/tuis/minimonitor/how-to" >}}#pairing-minimonitor-with-monitor). Every key, with what it acts on, is in [Keyboard shortcuts]({{< relref "/docs/tuis/minimonitor/reference" >}}#keyboard-shortcuts). The cards each TUI draws are described in monitor's [agent cards]({{< relref "/docs/tuis/monitor/reference" >}}#agent-cards) and minimonitor's [Agent list]({{< relref "/docs/tuis/minimonitor/reference" >}}#agent-list), and how the two show several sessions in [Multi-session view]({{< relref "/docs/tuis/monitor/reference" >}}#multi-session-view).

## Launching companions from minimonitor

Minimonitor is also where you open the companions of the agent you follow, and look up what its task is about and which other tasks change the same files:

- **e** launches a [shadow agent]({{< relref "/docs/concepts/shadow-agent" >}}), an advisory agent that reads the followed agent's output and helps you understand it, answer its prompts and question its plans; see [How to Launch a Shadow Agent]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-launch-a-shadow-agent).
- **c** picks from the concerns the shadow raised and copies the ones you choose to the clipboard, to paste into the agent. You can also reject a concern so the shadow stops raising it, or spin it off as its own draft task; see [How to Pick Shadow Concerns]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-pick-shadow-concerns) and [How to Spin a Concern Off as Its Own Task]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-spin-a-concern-off-as-its-own-task).
- **L** arms the [auto-recheck loop]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-run-the-auto-recheck-loop), which asks the shadow for its next review round once the agent has revised, and for cheaper alternatives when a review is costly. Minimonitor types only into the shadow pane; what reaches the followed agent stays yours to confirm.
- **w** shows the plain-words description a shadow saved for the agent's task; see [How to Read the Task in Plain Words]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-read-the-task-in-plain-words).
- **O** lists the running tasks whose plans name the same files as the agent's task; see [How to See Which Tasks Change the Same Files]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-see-which-tasks-change-the-same-files).
- **o** opens a [scratchpad]({{< relref "/docs/tuis/scratchpad" >}}), a small notes editor beside the agent that keeps a task's notes; see [How to Open a Scratchpad]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-open-a-scratchpad).

The shadow and the scratchpad close when their agent exits. Automatic splits are configured with `tmux.minimonitor.auto_spawn` and `tmux.minimonitor.width`; see [Configuring Auto-Spawn]({{< relref "/docs/tuis/minimonitor/how-to" >}}#configuring-auto-spawn). Beside a TUI such as the board, the TUI switcher adds a minimonitor on request: [How to Add a Minimonitor Beside Any TUI]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-add-a-minimonitor-beside-any-tui).

---

**Next:** [How-To Guides]({{< relref "/docs/tuis/minimonitor/how-to" >}}) for the jobs you do in minimonitor, and the [Feature Reference]({{< relref "/docs/tuis/minimonitor/reference" >}}) for every key and rule.
