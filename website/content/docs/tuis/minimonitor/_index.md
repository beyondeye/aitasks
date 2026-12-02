---
title: "Minimonitor"
linkTitle: "Minimonitor"
weight: 17
description: "Compact sidebar variant of the ait monitor TUI for watching code agents"
maturity: [stable]
depth: [intermediate]
---

`ait minimonitor` is a narrow (~40 column) sidebar TUI that lists every running code agent across every aitasks tmux session on the current tmux server, with idle indicators and a companion-pane focus model. It is the compact cousin of [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}): no preview panel and no keystroke forwarding — agents first, any other pane in a short section below them, in a column designed to sit next to a code pane while you work.

Minimonitor is **meant to be auto-spawned** alongside every code agent you launch from the ait TUIs. You rarely need to start it yourself — whenever a new agent window is created, the launching TUI also splits a minimonitor pane next to it, and minimonitor closes itself automatically when the agent pane exits. Manual launch via `ait minimonitor` is supported but is an escape hatch rather than the primary workflow.

{{< static-img src="imgs/aitasks_minimonitor_main_view.svg" alt="Minimonitor in a right-side split beside a code agent pane" caption="Minimonitor running beside a code agent in the same tmux window." >}}

> **Customizable keys:** every shortcut here can be rebound. Press `?` in this
> TUI for the in-place editor, or open
> [Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}).

## Purpose

Minimonitor is the persistent sidebar companion of a code agent pane. It gives you an at-a-glance status view of every running code agent across every aitasks tmux session on this server without giving up screen real estate to the full monitor dashboard, so you can keep watching the agent next to you (and all the others on the box) while you stay focused on the agent's output.

## Relationship to monitor

| Aspect | `ait monitor` | `ait minimonitor` |
|--------|---------------|-------------------|
| Width | Full window | ~40 columns (configurable) |
| Shows agents | Yes, across all aitasks tmux sessions (default) | Yes, across all aitasks tmux sessions (default) |
| Shows non-agent panes | Yes, under an `OTHER (N)` header | Yes, under a `── other (n) ──` header |
| Preview zone with keystroke forwarding | Yes | No |
| Gate summary and workflow phase | Both, appended to the agent card's status row (`gates: …  phase: …`) | Both, merged onto one line below the task title (`◕ IMPLEMENT ⏸ · 1/4 1p`), the phase led by its own symbol and colour; the pinned card shows the phase only |
| Multi-session toggle | `M` (in-memory, per-TUI) | `M` (in-memory, per-TUI) |
| Jump between projects | — | `Shift+Up` / `Shift+Down` scroll the previous / next project's agents to the top |
| Filter by phase or state | `P` hides parked and frozen agents | `Shift+Left` / `Shift+Right` cycle `active` (not parked or frozen), one workflow phase, or `inactive` (parked and frozen); the filter is shared by every minimonitor on the tmux server |
| Session grouping | `── session ──` dividers + inline `[project]` tag on each row | `── session ──` dividers only |
| Frozen agents | Listed as `F <name>  frozen`; `f` freezes the focused card, `R` / `p` / `k` revive or drop it | Listed the same way; `f` freezes the **followed** agent, `R` / `p` / `k` act on it |
| Sitrep | `h` harvests the focused card and offers to close it; `S` opens or switches to the sitrep window; the title bar shows `sitrep N now` while the list has open **Pick now** items | `h` and `S` act on the **followed** agent's repository; no title-bar count |
| Intended placement | Its own tmux window | A side split inside an agent window |
| TUI switcher (`j`) | Yes | Yes |

Windows classified as TUIs (board, codebrowser, settings, brainstorm, and the monitors themselves) are listed by neither TUI, and companion panes — a minimonitor sidebar, a shadow agent or a scratchpad — never appear in either list.

The two can coexist in the same tmux session — a typical layout has monitor in its own window as a dashboard, and minimonitor split alongside each agent pane. See [Pairing minimonitor with monitor](how-to/#pairing-minimonitor-with-monitor) in the how-to for details.

For the full cross-TUI multi-session story — auto-discovery, the `M` toggle, rendering differences, and handoff behavior — see [Multi-session view]({{< relref "/docs/tuis/monitor/reference" >}}#multi-session-view) in the monitor reference.

When `aitask-data` or `main` falls behind origin, the minimonitor bar appends a compact desync indicator (e.g., `· ↓3`) so you can spot drift from the sidebar. For an interactive surface that pulls/pushes/syncs the same refs, see the [Syncer]({{< relref "/docs/tuis/syncer" >}}).

## Auto-spawn and auto-despawn

Minimonitor's lifecycle is tied to the agent pane it sits next to — every agent window you launch from an ait TUI gets a minimonitor split alongside it, and that minimonitor closes itself when the agent pane exits. You don't manage minimonitors explicitly; they appear and disappear with the agents they track.

**Where auto-spawn fires:** any TUI that can launch a new code agent window also spawns a minimonitor split next to it:

- [`ait board`]({{< relref "/docs/tuis/board" >}}) — when you pick a task and launch its agent (from the action menu or the agent command screen).
- [`ait codebrowser`]({{< relref "/docs/tuis/codebrowser" >}}) — when you launch an agent from a code file or from the history screen.
- [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}) — when you press `n` on an agent card to pick its next ready sibling task, which creates a new agent window.
- The [TUI switcher](../monitor/how-to/#how-to-jump-to-another-tui) — when it creates an agent window for an explore target.

All of these call the same auto-spawn helper. It only acts when:

- The new window name starts with `agent-` (the default agent prefix).
- No monitor or minimonitor pane is already running in that window.

Beside any other TUI, a minimonitor is added on request instead: press **Shift+M** (`M`) in the TUI switcher. That route has no window-name requirement; it still skips a window that already has a monitor or minimonitor. See [How to Add a Minimonitor Beside Any TUI](how-to/#how-to-add-a-minimonitor-beside-any-tui).

**Auto-despawn:** minimonitor polls the panes in its own tmux window on every refresh cycle. As soon as there is no longer any pane other than minimonitor itself — typically because the code agent has finished and its pane exited — minimonitor calls `exit()` and the split pane closes. A 5-second grace period after startup prevents premature exit on cold launch. The net effect is that the sidebar appears when the agent starts and disappears when the agent finishes, without any manual cleanup.

Auto-spawn is controlled by `tmux.minimonitor.auto_spawn` (default `true`) and `tmux.minimonitor.width` (default `40` columns) in `project_config.yaml`; see the [how-to](how-to/#configuring-auto-spawn) for details.

## When to launch manually

Because auto-spawn is the primary mode, manual `ait minimonitor` invocations are rare. Reach for them only when:

- You want a status sidebar in a window that was not created by an ait TUI (e.g., you started an agent pane by hand).
- You killed a minimonitor split and want to bring it back without restarting the agent.
- You are experimenting with a layout where minimonitor sits alongside a non-agent pane.

For a full dashboard with previews, keystroke forwarding, and kill/switch controls, use [monitor](../monitor/) instead.

## Launching a shadow agent

Minimonitor is also where you launch a [shadow agent]({{< relref "/docs/workflows/shadow-agent" >}}): press **e** on a followed agent to spawn an advisory companion that reads its terminal output and helps you reason about it. The shadow is a *second* kind of companion pane alongside minimonitor — where minimonitor is a passive status sidebar, the shadow is an interactive, read-only coding agent that explains, helps answer prompts, and interrogates plans. By default it opens in the same window as the agent it watches and, like minimonitor, never shows up in the agent list and closes when that agent exits. Only one shadow runs per followed agent — a second **e** on the same agent is refused. See [How to Launch a Shadow Agent](how-to/#how-to-launch-a-shadow-agent), and [Shadow agent]({{< relref "/docs/concepts/shadow-agent" >}}) for what a shadow is and why you would use one.

Once a shadow is running and it has interrogated a plan, press **c** to pick from the concerns it raised: minimonitor reads the shadow's structured concern block, opens a checklist, and copies the ones you tick — with a preamble — to your clipboard so you can paste them into the followed agent. A concern that priced itself shows a compact trade profile on its row, so what it would improve, what that would cost and the effort are visible before you decide ([How to Pick Shadow Concerns](how-to/#how-to-pick-shadow-concerns)). Each concern can instead be *rejected* with **r**, which stops the shadow raising it again for that task ([Reject a concern so it does not come back]({{< relref "/docs/skills/aitask-shadow" >}}#rejection-suppression)), or *spun off* with **t** into its own draft task, which keeps a secondary concern without growing the plan you are reviewing ([How to Spin a Concern Off as Its Own Task](how-to/#how-to-spin-a-concern-off-as-its-own-task)). When a fresh concern block appears, minimonitor also proactively surfaces a `Shadow raised concerns — press 'c' to pick` toast (once per block). See [How to Pick Shadow Concerns](how-to/#how-to-pick-shadow-concerns).

Reviewing is a loop — the shadow raises concerns, the agent revises, and the shadow has to look again. Press **L** to arm the [auto-recheck loop](how-to/#how-to-run-the-auto-recheck-loop) and let minimonitor ask the shadow for the next review round once the followed agent has settled. Minimonitor types only into the shadow pane; what reaches the followed agent stays yours to confirm.

## Opening a scratchpad

Press **o** to open a [scratchpad]({{< relref "/docs/tuis/scratchpad" >}}) beside the followed agent: a small notes editor in a split of the agent's pane. For an agent working on a task, the notes belong to that task — saved as you type, back again when you re-pick the task, and deleted when it is archived. Any other agent gets an unsaved pad. Like the shadow, it never shows up in the agent list and closes with its agent. See [How to Open a Scratchpad](how-to/#how-to-open-a-scratchpad).

---

**Next:** [How-To Guides](how-to/) — layouts and launch recipes for the narrow sidebar.
