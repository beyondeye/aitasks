---
title: "Monitor"
linkTitle: "Monitor"
weight: 15
description: "tmux pane monitor TUI: the dashboard of the aitasks tmux environment"
maturity: [stable]
depth: [intermediate]
---

`ait monitor` is the dashboard of the aitasks tmux environment. It lists the code agents and other panes of your aitasks tmux sessions and shows a live preview of the selected pane. From that one window you can see which agents need you, type into any pane, and jump to another TUI.

{{< static-img src="imgs/home/monitor.svg" alt="Monitor TUI showing the pane list and live preview" caption="The ait monitor dashboard with categorized panes and live preview." >}}

> **Customizable keys:** every shortcut here can be rebound. Press `?` in this
> TUI for the in-place editor, or open
> [Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}).

## Where it runs

[`ait ide`]({{< relref "/docs/installation/terminal-setup" >}}) opens monitor in the `monitor` window of the tmux session named by `tmux.default_session`. Inside a tmux session you already have, run `ait monitor`. [How to Start the Monitor]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-start-the-monitor) has both, and [How to Handle a Session-Name Mismatch]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-handle-a-session-name-mismatch) covers a session with another name.

## Layout

The monitor window has five areas, from top to bottom:

1. **Header**: the title bar.
2. **Session bar**: the session being watched, how many agents are waiting for input, done or idle, whether auto-switch is on, and a desync note such as `· desync: aitask-data 3↓` when `aitask-data` or `main` is behind its remote. The [Syncer]({{< relref "/docs/tuis/syncer" >}}) pulls and pushes those branches.
3. **Pane list**: one card per pane, agents first. TUI windows are not listed; [Pane Classification]({{< relref "/docs/tuis/monitor/reference" >}}#pane-classification) says which windows count as agents. An agent's card says whether it is working, waiting for you, idle or done ([How to Read the Pane List]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-read-the-pane-list)).
4. **Preview**: the selected pane's live output. When the selected agent has a [shadow agent]({{< relref "/docs/concepts/shadow-agent" >}}) and the terminal is wide enough, this area splits into the agent's preview on the left and the shadow's on the right.
5. **Footer**: the keys you can press now.

{{< static-img src="imgs/aitasks_monitor_layout_annotated.svg" alt="Monitor with numbered callouts on the header, session bar, pane list, preview and shadow columns, and footer" caption="The parts of the monitor layout, numbered as in the list above." >}}

Monitor normally reads pane status from a background status server shared by the monitors and minimonitors on the same tmux server and framework version, and scans the panes by itself when it cannot use one ([The shared status server]({{< relref "/docs/tuis/monitor/reference" >}}#the-shared-status-server)).

## Zones

Your keys reach one of three zones: the pane list, the preview, or the shadow column when there is one. **Tab** and **Shift+Tab** move between them. In the pane list, **Up** and **Down** select a card, and monitor's own [keyboard shortcuts]({{< relref "/docs/tuis/monitor/reference" >}}#keyboard-shortcuts) act on it. In the preview and the shadow column, the keys you type go to that pane, except **Tab**, **Shift+Tab** and a few combinations monitor cannot pass on, so you can answer an agent or run a command without switching windows; the column that receives your keys shows a green `LIVE` badge, or a yellow `PAUSED` one while it is scrolled back. [Zone Model]({{< relref "/docs/tuis/monitor/reference" >}}#zone-model) has the rules.

## Other TUIs

In the pane list, **j** opens the TUI switcher, which focuses or opens any other aitasks TUI ([How to Jump to Another TUI]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-jump-to-another-tui)). [Minimonitor]({{< relref "/docs/tuis/minimonitor" >}}) is the narrow companion that sits beside each agent; the switcher's **Shift+M**, which adds one beside a TUI, is not offered from monitor.

{{< static-img src="imgs/aitasks_tui_switcher_from_monitor.svg" alt="TUI switcher dialog opened from monitor" caption="The TUI switcher opened from monitor, where Shift+M is not offered." >}}

---

**Next:** [How-To Guides]({{< relref "/docs/tuis/monitor/how-to" >}}) for step-by-step jobs, or the [Reference]({{< relref "/docs/tuis/monitor/reference" >}}) for every key, setting and rule.
