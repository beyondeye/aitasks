---
title: "How-To Guides"
linkTitle: "How-To Guides"
weight: 10
description: "Task-oriented guides for using ait monitor"
maturity: [stable]
depth: [intermediate]
---

### How to Start the Monitor

**Recommended — via `ait ide`:**

```bash
ait ide
```

This is the one-command path to the ait tmux IDE. `ait ide` resolves the tmux session name from `tmux.default_session` in `project_config.yaml` (defaulting to `aitasks`), creates or attaches to that session, and opens a `monitor` window inside it. Because it always passes an explicit session name, the [session-rename dialog]({{< relref "/docs/tuis/monitor/reference" >}}#session-name-fallback-dialog) never fires.

**Standalone — from inside an existing tmux session:**

```bash
ait monitor
```

Run this from within a tmux session you already have open. Monitor attaches to the current session.

> **Note:** If you launched tmux without specifying a session name (or with a name that does not match `tmux.default_session`), monitor offers to rename the session on startup. See [How to handle a session-name mismatch](#how-to-handle-a-session-name-mismatch).

### How to Read the Pane List

The pane list zone renders two sections:

- **`CODE AGENTS (N)`** — windows whose names start with a configured agent prefix (default `agent-`). These are running code agents started via `ait codeagent`. When the window name contains a task ID (e.g., `agent-t42-<...>`), the card shows the task number.
- **`OTHER (N)`** — shells, logs, and any other window that is not an agent.

Each section appears only when it has something in it. Windows classified as TUIs — those in the configured TUI list (board, codebrowser, settings, monitor, minimonitor, brainstorm) or starting with `brainstorm-` — are **not** listed in either section, and neither are companion panes (a minimonitor sidebar, or a shadow agent). See [Pane Classification]({{< relref "/docs/tuis/monitor/reference" >}}#pane-classification) in the reference for the classification rules themselves.

Each card shows:

- Window name and category badge
- A **status badge** and a matching colored dot, showing which of four states the pane is in:

  | Badge | Color | Means |
  |-------|-------|-------|
  | `Active` | green | The pane is producing output |
  | `PROMPT <t>` | magenta | The agent is waiting for your input |
  | `ASKED? <t>` | magenta, with a hollow dot `○` | A workflow question is waiting in this pane or in another Codex you started by hand in the same project — the monitor cannot tell which |
  | `DONE <t>` | blue | The pane's task is finished |
  | `IDLE <t>` | yellow | Quiet for longer than `tmux.monitor.idle_threshold_seconds` (default 5 seconds) |

  `<t>` is the time since the monitor last saw the pane's output change — not
  how long the pane has been in that state, so a quiet pane whose task has just
  been archived can already read `DONE 83m`. It is shown in at most four
  characters: seconds up to `999s`, then whole minutes up to `240m`, then whole
  hours (`4h` … capped at `999h`), always rounded down.

  A pane that is waiting on you always reads `PROMPT`, even when its task is
  already done — that prompt is the thing you can act on now. **DONE** is a
  property of the *task*, not the terminal: the task's status reads `Done`, or
  its file has moved into `aitasks/archived/`. So an agent still printing output
  after its task was archived reads `DONE`, while a stuck agent whose task is
  still open reads `IDLE`. Only agent panes that carry a task ID can ever read
  `DONE` — exploration and raw panes have no task to finish.

  The badge follows the task, so it settles on its own: a task archived while
  monitor is open flips to `DONE` on a later refresh, and a slow or interrupted
  archive still resolves without restarting the TUI.
- For agent panes carrying a task ID in the window name, the associated task number
- A **shadow marker** `◆` when a shadow agent is bound to that pane, colored by the shadow's own state. It gains a `!` (`◆!`) when the shadow has raised concerns you have not picked yet — see [How to Pick Shadow Concerns](#how-to-pick-shadow-concerns). Panes with no shadow show nothing at all here.
- An **agent mark** at the far left: `★` when you have prioritized the agent, `P` when you have parked it, dim `☆` when neither — see [How to Mark an Agent as Prioritized](#how-to-mark-an-agent-as-prioritized). A parked card shows the `P`, the window name and a dim `parked` and nothing else — no state dot, no status, no gate summary — because a parked agent is not being read at all. A [frozen]({{< relref "/docs/tuis/frozenagent" >}}) card is the same shape with a cyan `F` beside the mark and a dim `frozen` — or, once sitrep has read what it kept of the agent's output, that state (`drop ok`, `unharvested`, …) in its place: frozen and the mark coexist, so the column never shifts.
- For agent panes carrying a task ID, the end of the status row carries the task's **gate summary** and then its **workflow phase** — `gates: 1/4 pass  phase: IMPLEMENT`. A trailing `⏸` on the phase means the agent is waiting on your input, and an `unknown (…)` phase is a "cannot tell" state that names its own cause rather than a missing one. Either part is omitted when there is nothing to say. The phase is **advisory** — it never gates anything. The [minimonitor how-to]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-read-the-agent-list) lists the phase values in full.

The **`CODE AGENTS (N)`** header above the agent cards repeats the same four
states as a color legend, so you can read a card's dot without memorizing the
colors:

```
CODE AGENTS (5)  ⟳ AUTO  (● active ● prompt ● idle ● done)
```

Classification rules are config-driven — you can change the agent prefixes and the TUI list by editing `aitasks/metadata/project_config.yaml` directly or via [`ait settings`]({{< relref "/docs/tuis/settings" >}}) → Tmux tab. See the [Reference]({{< relref "/docs/tuis/monitor/reference" >}}#pane-classification) for details.

### Mouse Support

Monitor supports full mouse interaction in addition to the keyboard shortcuts:

- **Click a pane card** — focus that card in the pane list (alternative to **Up** / **Down**).
- **Click inside the preview pane** — move focus into the preview zone (alternative to **Tab**); subsequent keystrokes are forwarded to the underlying tmux pane.
- **Scroll wheel** — scroll the pane list or preview content in the focused zone.
- **Click dialog buttons** — confirmation buttons in the kill (`k`), next-sibling (`n`), and task-info (`i`) dialogs are clickable.

All keyboard actions documented below remain available.

### How to Navigate Between Zones

Monitor uses a zone model with two zones: the pane list and the preview.

1. Press **Tab** to move focus from the pane list to the preview, or vice versa. **Shift+Tab** cycles in the opposite direction.
2. In the **pane list zone**, **Up** and **Down** move focus between cards.
3. Whenever you focus a card, the preview updates to show that pane's live content.

The active zone is reflected in the widget borders and the footer.

### How to Interact with a Pane From the Preview

The preview zone is not a passive viewer — when it has focus, every keystroke is forwarded to the focused tmux pane in real time. This lets you interact with whatever is running in the pane (a code agent, a shell, a TUI) without switching tmux windows.

1. Focus the pane you want to interact with in the pane list (Up/Down)
2. Press **Tab** to move focus into the preview zone
3. Type normally — characters, Ctrl-combinations, arrow keys, and Escape are all forwarded
4. Press **Tab** again to return focus to the pane list

> **Note:** Pressing **Enter** while the pane list zone is focused also sends an `Enter` keystroke to the focused pane. This is a shortcut for unblocking agents that are waiting for input, without having to move into the preview zone first.

### How to Send Enter to a Blocked Agent

A common workflow pattern: an agent has asked a clarifying question and is waiting for you to press Enter to continue (for example, after an `/aitask-pick` prompt).

1. Focus the agent's card in the pane list zone
2. Press **Enter**

This sends a single `Enter` keystroke to that pane via `tmux send-keys` without moving focus into the preview zone. A delayed refresh then updates the preview so you can see the agent's response.

### How to Switch tmux to the Focused Pane

To move your tmux focus to the pane you are currently previewing (so that your next keystrokes go there natively):

1. Focus the pane's card in the pane list
2. Press **s**

Monitor calls `tmux switch-client`/`select-window` to bring that pane to the front. A notification confirms the switch.

### How to Jump to Another TUI

Press **j** from any zone to open the TUI switcher overlay. It lists the TUIs integrated with the tmux workflow — board, trails, monitor, codebrowser, settings, stats, syncer and more — plus your configured git TUI and any running code agent and brainstorm windows. Minimonitor is not listed. [Navigating between TUIs]({{< relref "/docs/tuis" >}}#navigating-between-tuis) has the full list and the multi-session controls.

Select a target and the switcher either focuses the existing tmux window running that TUI or creates a new window and launches it. This is the fastest way to move between the monitor dashboard and any other ait TUI without leaving tmux.

{{< static-img src="imgs/aitasks_tui_switcher_from_monitor.svg" alt="TUI switcher dialog opened from monitor" caption="The TUI switcher opened from monitor, where Shift+M is not offered." >}}

### How to Show Task Info for an Agent Pane

For agent panes whose window name carries a task ID (e.g., `agent-t42-claudecode`), you can open the full task detail dialog directly from the monitor:

1. Focus the agent's card in the pane list
2. Press **i**

Monitor refreshes the task cache and opens the same task detail dialog used by [`ait board`]({{< relref "/docs/tuis/board" >}}), showing the task's metadata, lock status, and content.

### How to Kill a Pane

To terminate a tmux pane from monitor:

1. Focus the pane's card
2. Press **k**
3. A confirmation dialog appears showing the window name and, if it is an agent pane, the associated task information
4. Confirm the kill

Monitor calls `tmux kill-pane` and refreshes the pane list.

### How to Pick the Next Sibling Task

When an agent pane finishes a child task, you can have monitor suggest and launch the next ready sibling without leaving the window:

1. Focus the agent's card (it must carry a task ID in the window name)
2. Press **n**
3. A dialog appears showing the current task and the suggested next sibling (or child) — confirm to launch it

Monitor resolves the next ready sibling via the task cache and starts a new agent window for the chosen target using the standard pick workflow.

### How to Launch a Shadow Agent

Press **e** with an agent selected in the pane list to launch a *shadow agent* beside it — an advisory companion that reads that agent's terminal output and helps you make sense of it. By default the shadow opens as a new pane in the **same tmux window** as the selected agent, so it sits right beside the work it is watching.

The shadow is read-only and advisory: it can explain what the agent is doing, help you answer a prompt the agent is stuck on, critically interrogate a plan before you approve it, or review the code the agent actually wrote — but it never types into the selected agent's pane. You stay the driver.

Launching from monitor **keeps your focus in monitor** — the new pane is created without switching your tmux client to it, so the shadow preview column keeps showing the shadow rather than pulling you away to another window.

Press **E** instead to choose the code agent and model before the shadow starts; cancelling the dialog launches nothing.

The shadow pane is a companion: it never appears in the agent list, and it closes automatically when the agent it shadows exits. Only one shadow runs per selected agent — if one is already running, a second **e** is refused with a notification. **e** and **E** apply to agent panes only; on any other kind of pane monitor says so and does nothing.

For what the shadow can do and how to drive it once it is running, see the [Shadow Agent]({{< relref "/docs/workflows/shadow-agent" >}}) workflow guide; for what a shadow is and why you would use one, see the [Shadow agent]({{< relref "/docs/concepts/shadow-agent" >}}) concept page.

### How to Pick Shadow Concerns

A shadow agent that reviews a plan emits a structured **concern block** alongside its prose. Monitor reads that block so you can forward a subset of the concerns to the agent without retyping them.

1. Make sure a shadow is running for the agent (press **e** if not)
2. Select the agent whose shadow you want to read
3. Press **c**

Monitor reads the bound shadow pane, parses the block, and opens a checklist modal. Each concern is tagged with a priority (`high` / `medium` / `low`) and the plan region it refers to. A concern that priced itself adds a compact **trade profile** between the region and the body — `▲robus ▼simpl E:lo`, what it would improve, what that would cost, and the effort — and its badge shows a priority derived from that vector rather than the one the shadow typed, with a `≠` beside it when the two disagree. A concern that priced nothing shows its stated priority, with no `≠` and no profile. See [Trade profile]({{< relref "/docs/tuis/monitor/reference" >}}#trade-profile) for the glyph key. Below the list, a detail panel spells out whichever concern is focused — one line per impact entry, with full dimension names — and follows the selection as you move with ↑/↓; see [Detail panel]({{< relref "/docs/tuis/monitor/reference" >}}#detail-panel). Tick the ones you want, confirm, and monitor copies them with a short preamble to your clipboard. Nothing is written to the clipboard until you confirm, and monitor never types into the agent itself: you stay the driver.

**The decision reminder.** When the block carries at least one priced concern and the picker has room — roughly 80 columns and 24 rows, which a full-terminal monitor normally has — a one-line rule sits above the list: forward on an obligation or a pure win, spin off what is net-positive or costly, reject where the worsen side is at least as large as the improve side. Below that size the key hints take precedence and the reminder is dropped; the per-row profile is unaffected. A monitor in a narrow terminal also falls back to the multi-line row form, and it does so by measuring its own width rather than from any fixed assumption about which TUI it is.

The list is split into **Needs addressing** and **Informational**. Informational findings are dimmed so what needs attention reads first, and you tick them individually like any other row. Neither header appears when there are no informational findings. If some marker lines in the block could not be parsed, the modal says how many, and if *none* of them parsed you get a message saying so rather than a misleading "no concerns".

**Rejecting a concern.** Each row carries one of four mutually exclusive dispositions: unmarked (`□`), marked to forward with **Space** (`✓`), marked **rejected** with **r** (`✗`, and the row dims), or marked to **spin off** with **t** (`»`). Rejecting says *stop raising this for this task*, so the shadow drops it from later review rounds — see [Rejection suppression]({{< relref "/docs/skills/aitask-shadow" >}}#rejection-suppression) for what the shadow does with it.

**Spinning a concern off.** Press **t** to mark a concern `»` — *keep this, but as its own task*. On confirmation each marked concern becomes a **draft** in `aitasks/new/`, carrying the concern's priority, a `shadow-concern` label, and a link back to the task under review. Drafts claim no task number and commit nothing; monitor reports the paths it wrote plus a selector for the batch, and you finalize the ones you want with `ait create`. A spun-off concern is also recorded as handled, so the shadow stops raising it in later rounds — it is tracked elsewhere now. Unlike a rejection the row is not dimmed: the concern is being kept. This is the answer to a review whose secondary findings would otherwise bloat the plan.

Press **R** to review what is already rejected for this task: **Space** marks an entry to bring back, **Enter** hands those marks to the picker, and **q** or **Esc** closes the view. **R** does not always open a list — if nothing is rejected for this task yet it says so, and if the pane has no task id it warns that the rejection store is unavailable, which tells you *before* you confirm that rejections made here cannot be kept.

**Nothing is written until you confirm the picker.** Rejections and un-rejections are staged while you work; confirming with **Enter** or **OK** is what saves them, and cancelling with **Esc** discards both. When the pane has no resolvable task id, monitor warns that the rejections were not persisted rather than dropping them quietly. A busy or unusable store is reported too, so a rejection never fails silently.

> **These keys belong to the picker, not to monitor.** Inside the concern modal, **r** rejects, **t** spins a concern off, **e** edits the outgoing payload, and **R** opens the rejected list. Monitor's own **r** (refresh), **t** (scroll the preview to its tail), **e** (launch shadow) and **R** (restart task) are not reachable while the modal is open, so there is no conflict — but the same key does different things depending on whether the picker has focus.

**Seeing what was lost.** When that warning appears, press **u** to open a read-only view of the exact lines the parser could not use, together with the raw block they came from. That is what lets you tell a marker the shadow wrapped across too many rows from a genuine mistake in what it wrote — and report the latter. When *no* line parsed there is no checklist to show the warning beside, so **u**'s view opens straight away instead. Press **q** or **Esc** to close it and return to the checklist with your ticks intact.

The picker sizes itself from its own measured width, so a monitor running in a narrow terminal gets the compact treatment too: at 30 columns and below it drops its OK/Cancel buttons and switches to a compact key hint (confirm with **Enter**, cancel with **Esc**). 24 columns is the narrowest width it is designed for — below that the concern block's own markers wrap in the shadow pane and there is nothing left to parse.

If the selected agent has no shadow bound, monitor tells you so — and points you at **e** to launch one. If the shadow has not emitted a block yet, it says that instead.

> **Badge and auto-offer:** every agent whose shadow has an un-picked block is marked with `◆!` on its card, so nothing is missed across many agents at once. A toast — `Shadow raised 2 concern(s) — press 'c' to pick` — fires only for the **currently selected** agent, so there is at most one popup no matter how many agents are running. The count is of concerns needing attention; any informational ones are noted separately in the same toast, and `(⚠ STALE — agent moved on)` is appended when the agent has produced output since the shadow last analyzed it. Monitor's toast does not name the review round; the picker shows it. A block whose markers cannot be parsed still raises the badge but deliberately does not toast — pressing **c** then tells you exactly what went wrong. Every toast rule is listed under **Offers** in [The shadow concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#monitor-and-minimonitor).
>
> **A new round re-offers concerns you have already seen.** Each review round re-derives the shadow's findings from scratch, and the offer is keyed on the round as well as the concerns. A repeat round raising an identical list means the shadow re-reviewed and stands by it — news, not noise.
>
> **A round that cannot be read is never reported as "no concerns".** A review finding nothing still records the round, and **c** reports it as a clean round by number. But a block that carries a round and yields no readable concerns — still mid-stream, or with content the parser had to drop — gets a warning and the **raw block** instead, because an all-clear there would hide output the shadow did produce.

> **Where shadows come from:** launch one right here with **e** (see [How to Launch a Shadow Agent](#how-to-launch-a-shadow-agent)), or from [minimonitor]({{< relref "/docs/tuis/minimonitor/how-to" >}}) with the same key.

### How to Mark an Agent as Prioritized

With the pane list focused, press **Space** to cycle the mark on the focused agent through three states:

| Press | State | Glyph | Meaning |
|-------|-------|-------|---------|
| once | prioritized | bright **★** | this one matters — flag it in every project's monitor |
| twice | parked | bright **P** | I am done watching this one |
| three times | unmarked | dim **☆** | back to the default |

An agent is prioritized *or* parked, never both, and the column is always present so rows never shift when you change one.

This is the place to mark *any* agent. [`ait minimonitor`]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-mark-an-agent-as-prioritized) binds the same key, but — being a companion pane tied to one agent — it always marks the agent it follows, whatever its list highlights.

Marks are stored **per user, outside every repository**, in `~/.config/aitasks/agent_marks.json` (override the path with `AITASKS_AGENT_MARKS_FILE`). A mark you set here is therefore visible from every other project's `monitor` and [`minimonitor`]({{< relref "/docs/tuis/minimonitor" >}}), usually within one refresh cycle, and survives restarting the TUI. Each mark is keyed by the pair *(project root, tmux window name)*, so two projects running identically-named agent windows never share a mark.

A **prioritized** mark is purely visual: it does not reorder the list or change the session-bar counters. A **parked** mark is not — see below.

**Automatic cleanup** keeps the list honest without any manual unmarking:

- **Age** — a *prioritized* mark older than about 2 days is dropped. Override the window with `AITASKS_AGENT_MARK_TTL_DAYS`; a missing or invalid value falls back to the default, so a typo cannot wipe your marks. **Parked marks never expire on age** — parking is a long-lived "ignore this one" intent, and a timer that silently un-parked a background agent would defeat it.
- **Departed agents** — when a project's tmux session is visible and the marked window is gone, its mark is dropped. This applies to parked marks too, so the store stays bounded by something real rather than by a clock. The check is deliberately conservative: a project whose session cannot be seen at all — not running, or on a different tmux server — never loses its marks.

### How to Park an Agent You Are Done Watching

Parking is what shortens the list. Press **Space** twice on the focused agent to park it, then **P** to hide every parked agent from the pane list. Press **P** again to show them.

A parked agent costs nothing: `monitor` stops capturing and classifying its pane entirely, so it no longer contributes to the refresh cycle's work. That is why a parked card shows only `P`, the window name and a dim `parked` — with no state dot and no status. There is no current answer to show, and a stale dot would read as one.

Three consequences worth knowing:

- **Parked agents leave the session-bar partition.** The `awaiting` / `done` / `idle` counters cover the agents still being watched, and parked ones are counted separately as `N parked`. That term is shown whether or not `P` is hiding their rows — it is the one place a hidden agent is still accounted for. Frozen agents get their own `N frozen` term on the same footing.
- **Auto-switch never selects a parked agent** (see [How to Toggle Auto-Switch Mode](#how-to-toggle-auto-switch-mode)), and parking the focused card hands focus to the next visible one.
- **With parked agents hidden, you cannot unpark from the list** — the row is not there. Press **P** to reveal parked agents, then **Space** on the one you want back. The toast shown when you park an agent while the filter is on says exactly this.

Parking is a signal to your *monitors*, not to the agent: the agent keeps running, and a [`minimonitor`]({{< relref "/docs/tuis/minimonitor" >}}) that follows a parked agent keeps watching it — see [its how-to]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-mark-an-agent-as-prioritized).

### How to Freeze an Agent Instead of Parking It

Parking hides an agent that is still running. **Freezing ends it** and keeps its
output — the right move once you want the agent's *results* rather than the agent.

Press **f** on the focused card. The confirmation (`Freeze this agent?`) explains
the trade: the process ends, its terminal output is captured and kept, and it can
be restored or re-picked later. The button reads **Freeze** and is styled as an
ordinary action, because nothing is lost.

The pane is not closed — the
[frozen-agent viewer]({{< relref "/docs/tuis/frozenagent" >}}) takes it over and
replays the capture in place, so the window keeps its name. In the pane list the
card shows its mark plus a cyan `F`, the window name and a dim `frozen`, with no
state dot and no status, for the same reason a parked card has none. Once
[sitrep]({{< relref "/docs/workflows/sitrep" >}}) has read what it kept of the
agent's output, that state replaces the word `frozen` (see
[Freeze and restore agents]({{< relref "/docs/workflows/freeze-and-restore-agents" >}})
for what each state means).

Restore and re-pick are the viewer's own keys, not monitor's. Press **s** on
the frozen card to switch to its window, then **R** restores the agent in the
viewer's pane and **P** re-picks its task with a fresh agent. Monitor's keys keep
the meaning they have on a live card: **R** is still Restart, and on a frozen
card it only reminds you where restore and re-pick are.

**k** drops a frozen agent (on a live card, `k` is still Kill). This confirms
with a red **Drop** button, because it deletes the captured output along with
the record. Restore and re-pick are not a way to keep that output either: a
*verified* one deletes the capture too, so copy it from the viewer first if you
want it.

`P` hides frozen agents together with parked ones — one filter over both — while
the `N frozen` counter keeps reporting them either way.

**Z freezes everything, and "everything" is wider than this list.** Freeze-All
covers every aitasks session on the machine, other projects and parked agents
included — not just the agents shown here. The confirmation names the real count,
which is why that number is often larger than what is on screen. It is the key
for shutting the machine down with your work recoverable.

Outside the pane list zone, `Space` behaves as it always has: it is forwarded to the focused tmux pane along with every other unhandled key.

### How to Cycle the Preview Size

Press **z** to cycle the preview zone through six size presets — **S**, **M**, **L**, **XL_9**, **XL_6**, **XL_3** — for quickly adjusting how much pane output vs. agent-list you see at once. The `S/M/L` presets set a fixed preview height; the `XL_N` presets size the pane-list to fit N agents and give the rest of the screen to the preview. A notification shows the new size label. The default is **M**.

### How to Refresh the Pane List

Press **r** (or **F5**) to force an immediate refresh of the pane list and preview content. Monitor also refreshes automatically every `tmux.monitor.refresh_seconds` seconds (default 3), so manual refresh is only needed when you want an immediate update.

### How the Shared Status Server Works

Monitor and minimonitor do not each scan the tmux panes on their own. One
background **status server** does the scanning — it finds the panes, captures
their output and decides whether each agent is busy, idle or waiting for input
— and every open monitor and minimonitor reads its results. However many of
them you have open, the panes are scanned once per refresh. The
[App Linker]({{< relref "/docs/tuis/applink/reference" >}}) reads from the same
server while a paired device is streaming.

- **One per tmux server and framework version.** The sessions of all your
  projects on the same tmux server share it, and it applies each project's own
  `tmux.monitor` settings from `project_config.yaml`. Projects on a different
  framework version get a server of their own.
- **Started on demand.** Whichever of them connects first starts it. When
  nothing has been connected to it for about 30 seconds, it exits by itself.
- **Fallback.** When the server cannot be started or reached, each of them
  scans the panes by itself, and switches back to the server automatically once
  it is available again. Set `AITASKS_MONITOR_SERVER=0` to make them always scan
  by themselves.
- **Per-instance overrides.** Starting `ait monitor` with `--interval` or
  `--lines`, or `ait minimonitor` with `--interval`, makes that one instance
  scan on its own: the shared server uses the values in `project_config.yaml`
  and cannot honour an override for a single instance.

The server keeps running the code it was started with for as long as anything
is connected to it. When a framework change does not seem to reach your
monitors, see [How to Restart the Shared Status Server](#how-to-restart-the-shared-status-server).

### How to Toggle Auto-Switch Mode

Press **a** to toggle auto-switch mode. When auto-switch is **on**, monitor automatically focuses agent panes that need attention, so you don't have to scan the pane list manually. Press **a** again to turn it off. The session bar shows `[AUTO]` and the agents header shows `⟳ AUTO` while it is on.

Auto-switch prefers a pane that is **waiting for your input** over one that is
merely idle — a prompt is blocked on you right now, while an idle pane may just
be thinking. Agents whose task is already **done** are skipped entirely: a
finished agent stays idle forever and would otherwise capture focus permanently,
hiding a live agent that actually needs you.

### How to Quit

Press **q** to quit monitor. The tmux window running monitor closes; the rest of your tmux session is unaffected.

### How to Handle a Session-Name Mismatch

Monitor expects the current tmux session name to match `tmux.default_session` from `project_config.yaml`. If the names do not match and the configured session does not already exist, monitor opens the Session Rename Dialog on startup, offering to rename the current tmux session to the configured name.

**Recommended fix:** launch monitor via `ait ide`, which always passes an explicit session name and bypasses the dialog entirely.

**Manual workaround:** rename the session yourself before launching monitor:

```bash
tmux rename-session -t "$OLD" "$NEW"
ait monitor
```

See the [Session-name fallback dialog]({{< relref "/docs/tuis/monitor/reference" >}}#session-name-fallback-dialog) in the reference for the full decision logic.

### How to Restart the Shared Status Server

**When to do this:** monitor or minimonitor keeps behaving the way it did before
a framework change that should have changed it — for example, it still lists a
pane it should hide, or shows a status the change was meant to correct.

**Why it happens:** the [shared status server](#how-the-shared-status-server-works)
runs the code it was started with, and it does not exit while anything is
connected to it. Editing or pulling framework code in a checkout leaves it
running the old code. [`ait upgrade`]({{< relref "/docs/commands/setup-install" >}}#ait-upgrade)
restarts it for you.

**1. List the status servers:**

```bash
ait monitor --server-status
```

It prints one line per status-server socket it finds for this tmux server:

```text
SERVER:<socket>|pid=<pid>|started=<start time>|version=<version>|script=<path>
```

- `started=` is when the server process started. If that is earlier than the
  framework change, it is running the old code.
- `script=` is the copy of the framework it was started from. Projects on the
  same framework version share one server, so this can be another checkout.
- A `-` in a field means the process details could not be read.

`NO_SERVER` means no socket was found: the next monitor or minimonitor you open
starts a fresh server.

**2. Restart it:**

```bash
ait monitor --restart-server
```

This stops the server for this tmux server and for the framework version of the
project you run it in, then makes sure a fresh one is running:

```text
RETIRED:<socket>|pid=<old pid>
STARTED:<socket>|<new pid>
REPLACEMENT:<socket>|pid=<new pid>|version=<version>
```

Open monitors and minimonitors reconnect to the new server automatically; you do
not need to restart them. The replacement is normally started from this
project's files, but another checkout on the same framework version can start it
first — if the behaviour still looks stale, run `--server-status` again and check
`script=`. A server listed with another framework version belongs to the
projects on that version: run `ait monitor --restart-server` from one of those
projects.

To stop such a server from here, add `--version <version>`. It is stopped but
not restarted, because a server started from this project would run this
project's code for clients of another version:

```text
RETIRED:<socket>|pid=<old pid>
RETIRE_ONLY:<socket>|version=<version>|installed=<this project's version>
```

Monitors and minimonitors of that version start a fresh server from their own
framework files when they reconnect.

**If the old server does not stop**, the command prints:

```text
RETIRE_FAILED:<socket>|pid=<pid>|still_running
```

The server was asked to stop but was still running after a few seconds, so
nothing new was started — a fresh start would only find the old server again.
End that process by hand, then restart again:

```bash
kill <pid>
ait monitor --server-status   # still listed with that pid a few seconds later? then:
kill -9 <pid>
ait monitor --restart-server
```

Any other `RETIRE_FAILED:` line also means nothing was stopped and nothing was
started; the text after the last `|` says why.

---

**Next:** [Reference](../reference/) — full keybinding list, configuration keys, and internals.
