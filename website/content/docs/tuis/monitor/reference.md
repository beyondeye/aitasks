---
title: "Feature Reference"
linkTitle: "Reference"
weight: 20
description: "Keyboard shortcuts, configuration, and technical details for ait monitor"
maturity: [stable]
depth: [advanced]
---

### Keyboard Shortcuts

Each key works in the zone named in its Context column ([Zone Model](#zone-model)). These are the default bindings; `?` opens the editor that rebinds them.

#### Zone Navigation

| Key | Action | Context |
|-----|--------|---------|
| `Tab` | Cycle focus to the next zone (pane list → preview → shadow) | Global |
| `Shift+Tab` | Cycle focus to the previous zone | Global |
| `Up` | Focus the previous card in the pane list | Pane list zone |
| `Down` | Focus the next card in the pane list | Pane list zone |
| `q` | Quit monitor | Pane list zone |

#### Pane Interaction

| Key | Action | Context |
|-----|--------|---------|
| `Enter` | Send an `Enter` keystroke to the focused tmux pane | Pane list zone |
| `Enter` | Send an `Enter` keystroke to the pane the zone shows: the focused pane in the preview, its shadow in the shadow zone | Preview and shadow zones |
| Any other key except `Tab` and `Shift+Tab` | Forwarded to the pane the zone shows when monitor can translate it: characters, Ctrl combinations, Escape, Backspace, Space, the arrows, Home, End, Page Up, Page Down, Insert, Delete and F1–F12. Any other key, such as Shift with an arrow, is not sent | Preview and shadow zones |
| `s` | Switch tmux focus to the focused pane (`tmux switch-client`) | Pane list zone |
| `i` | Show the task detail dialog for the focused agent pane (requires a task ID in the window name) | Pane list zone |
| `k` | Kill the focused pane after confirmation. When no other pane is left in its window apart from monitors, minimonitors, shadows and scratchpads, the whole window closes, its monitor and minimonitor companions included; otherwise only the pane closes. The agent's bound shadow and scratchpad panes close too, wherever they are. On a [frozen]({{< relref "/docs/tuis/frozenagent" >}}) agent, `k` instead drops its record and capture. The confirmation says whether the drop is allowed and what the agent still needs ([Drop confirmation]({{< relref "/docs/tuis/frozenagent/reference" >}}#drop-confirmation)), adds the agent's `drop ok` badge when the drop is eligible and nothing is unknown, and starts with the focus on **Cancel** | Pane list zone |
| `n` | Pick the next ready sibling task for the focused agent pane. When the focused agent is frozen, the dialog says it is kept and offers **drop frozen agent**, unticked; the drop runs only if the new agent's pane answers as running, with the same process, every half second for 5 seconds, and the frozen agent is still the one the dialog showed. Once dispatched, the drop harvests the agent into sitrep and deletes its kept capture | Pane list zone |
| `R` | Restart the task running in the focused agent pane. On a [frozen]({{< relref "/docs/tuis/frozenagent" >}}) agent it only says where restore and re-pick are: press `s` to switch to its viewer, then `R` or `P` there | Pane list zone |
| `L` | Open the log for the focused pane in a separate viewer | Pane list zone |
| `d` | Cycle the focused pane's idle-detection mode: from the default to strict (`=`), then ANSI-stripped (`≈`), then back to the default. The card's glyph is yellow while the pane has its own mode | Pane list zone |
| `c` | Pick the shadow's concerns for the focused agent and copy the selected ones to the clipboard (inside the picker: `r` rejects a concern, `t` spins one off as its own draft task, `e` edits the outgoing payload before it is copied, `R` reviews the rejected list, `u` shows any lines that could not be parsed) | Pane list zone |
| `e` | Launch a shadow companion agent for the focused agent pane | Pane list zone |
| `E` | Launch a shadow companion agent, choosing the code agent and model first | Pane list zone |
| `Space` | Cycle the mark on the focused agent: unmarked → prioritized (`★`) → parked (`P`) → unmarked. See [Agent marks](#agent-marks) | Pane list zone |
| `P` | Hide or show parked and frozen agents in the pane list. One filter covers both. It lasts until this monitor quits and affects no other monitor | Pane list zone |
| `f` | Freeze the focused agent: its process ends, its output is captured and kept (confirms first) | Pane list zone |
| `Z` | Freeze every agent on this machine, across all projects and including parked ones (confirms, naming the count) | Pane list zone |
| `F` | Open the [frozen viewers dialog](#frozen-viewers-dialog-f): every frozen agent on this machine, by project, with the state of its viewer; open or close the viewers you mark. Shown in the footer as `Frozen` | Pane list zone |
| `h` | Harvest the focused agent into the repository's [sitrep]({{< relref "/docs/workflows/sitrep" >}}) list, show what was captured, then offer to close it. See [Harvest (h)](#harvest-h) | Pane list zone |
| `S` | Open the [sitrep]({{< relref "/docs/workflows/sitrep" >}}) window of the focused agent's repository, or switch to it if it is already open | Pane list zone |

#### Monitor Controls

| Key | Action | Context |
|-----|--------|---------|
| `j` | Open the TUI switcher overlay | Pane list zone |
| `r` | Refresh the pane list and preview immediately | Pane list zone |
| `F5` | Refresh the pane list and preview immediately (alias for `r`, hidden in footer) | Pane list zone |
| `z` | Cycle the preview size through the six [presets](#preview-size-presets) | Pane list zone |
| `t` | Scroll the last-focused preview column (agent or shadow) to its tail (newest output) | Pane list zone |
| `A` | Toggle auto-switch mode: move the focus to agents that need you, prompts first, then the agent idle longest. Parked and frozen agents and idle agents whose task is `DONE` or `ARCH` are skipped; such an agent waiting at a prompt is not | Pane list zone |
| `M` | Toggle the multi-session view ON/OFF (see [Multi-session view](#multi-session-view)) | Pane list zone |
| `?` | Open the shortcut editor to rebind keys | Pane list zone |

> **Note:** In the preview and shadow zones, the keys you type go to the tmux pane, except `Tab`, `Shift+Tab` and the keys monitor cannot translate, such as Shift with an arrow, so the monitor's own keys work only in the pane list. Regular characters are sent literally; Ctrl combinations and the special keys (Enter, Escape, Backspace, Space, the arrows, Home, End, Page Up, Page Down, Insert, Delete, F1–F12) are translated.

#### Mouse Interactions

| Action | Effect |
|--------|--------|
| Click a card in the pane list | Focus that card |
| Click inside the preview pane | Move focus into the preview zone |
| Scroll wheel | Scroll the focused zone |
| Click dialog buttons | Activate the action (Confirm/Cancel on kill, next-sibling, task-info dialogs) |

### Harvest (h)

`h` works on agent cards only. It saves the focused agent's output into the [sitrep]({{< relref "/docs/workflows/sitrep" >}}) list of the agent's repository, then opens a dialog headed `Harvest agent: <window>`, or `Harvest frozen agent: <window>`.

A notification names the outcome:

- `Harvested: N added, M existing`
- `Nothing to harvest (<reason>)`
- `Harvested: N added, M existing — output kept for sitrep review (<items>)` or `Nothing new to harvest (<reason>) — output kept for sitrep review (<items>)`, when part of the output could not be read and was saved for review
- `HARVEST FAILED: <reason> — the agent is kept`
- `Sitrep agent — not harvested`, for a live `agent-sitrep` or `agent-sitrep-<n>` window, which is never harvested

The dialog lists the items it saved, any warnings and review items, or `No new items.` For a live agent that still looks active it adds `The agent still looks active: output after this capture is not kept.` For a frozen agent whose harvest succeeded it adds the drop and processing lines described in [Drop confirmation]({{< relref "/docs/tuis/frozenagent/reference" >}}#drop-confirmation).

After a successful harvest the dialog offers **Close agent** for a live agent, **Drop** for a frozen one (which also deletes its capture), and **Keep**. For a live `agent-sitrep` or `agent-sitrep-<n>` window it saves nothing and offers the same **Close agent** and **Keep**. **Close agent** closes only the agent's own pane and its bound shadow and scratchpad panes. It never closes the window itself, but tmux closes a window that is left with no panes. A minimonitor left alone in the window then closes itself, as [Closing when it is alone]({{< relref "/docs/tuis/minimonitor/reference" >}}#closing-when-it-is-alone) describes. When the agent was restored or restarted after the harvest, nothing is closed and the warning reads `The agent in <window> changed since the harvest — not closed; press h again`. When it was frozen after the harvest, nothing is closed either, and the warning usually reads `<window> is no longer a live agent — not closed` (a freeze monitor has not seen yet gets the restore warning instead). A **Drop** whose frozen record changed after the harvest is refused with `<window> changed since the harvest — not dropped; press h again`.

When the harvest fails, the dialog shows `Error: <reason>` and `Harvest stopped before closing the agent.`, and its only button, **Close**, closes the dialog and keeps the agent.

### Frozen viewers dialog (F)

`F` works the same in monitor and minimonitor. It lists every [frozen agent]({{< relref "/docs/tuis/frozenagent" >}}) on this machine, across all projects, with the state of the window that shows it (its viewer), and opens or closes the viewers you mark. Closing a viewer never touches the frozen agent itself: its record and its kept capture stay, and opening the viewer brings it back.

When there is nothing to list, `F` shows `No frozen agents` instead. When the list cannot be read, it shows `Could not list frozen agents: <reason>`.

#### Rows

The header reads `Frozen agents <n> in <k> repos`. Each project has a header row with its name. Under the name it shows one count per state, for example `1 open · 1 exited · 0 closed`, with `stranded`, `survivor` and `unreadable` added only when they are not zero. A project that is itself not eligible shows its reason and `not selectable` there instead (see [What can be marked](#what-can-be-marked)). An eligible project whose agents are all survivors or unreadable keeps its counts and shows no mark box. Under it, each frozen agent has three lines:

1. the task (`t<id>`) and a short record id (`#7f3a`); an agent with no task shows the record id and its window name instead;
2. the task title, or `no task` / `no title`;
3. the viewer state, when the agent was frozen, and, for an agent with a task, the window name.

| State | Meaning | Open | Close |
|---|---|---|---|
| `open` | the viewer is running in its window | skipped (`already open`) | closes it |
| `exited` | the viewer's process died, and its window is still there | restarts it in place | closes it |
| `closed` | there is no viewer | brings it back | skipped (`already closed`) |
| `stranded` | a viewer left by an earlier open that did not finish | adopts it | skipped (`stranded — open adopts it`) |
| `survivor` | an agent an earlier restore left running, not a viewer | — | — |

A record whose state could not be read is listed as `unreadable`, with the reason.

#### Keys

| Key | Action |
|---|---|
| `Space` | Mark or unmark the focused row. On a project's header row it marks or unmarks all of that project's agents that can be marked |
| `Enter` | Show every field of the focused row in full, and for an agent with a task the task's description. The `Processing` field shows the same lines as the drop dialogs ([Drop confirmation]({{< relref "/docs/tuis/frozenagent/reference" >}}#drop-confirmation)). `Enter` or `q` goes back |
| `a` | Mark every agent that can be marked; when they all are, unmark them |
| `o` | Open the marked agents' viewers |
| `c` | Close the marked agents' viewers, after a confirmation |
| `r` | Read the list again |
| `q` / `Escape` | Close the dialog |

`o` or `c` with nothing marked says `Nothing marked — Space marks a row`. `F` pressed again while the list is still being read, before the dialog shows, says `The frozen agents dialog is already open`.

#### What can be marked

An agent can be marked when its project is registered (see `ait projects list`) and its directory still holds an aitasks project, or when it belongs to the project this monitor runs in. Other projects' rows are dim, with their reason and `not selectable`. A `survivor` can never be marked: it is not a viewer, so there is nothing to open or close. `Enter` on a row that cannot be marked says why.

#### Where Open puts a viewer

Open needs no confirmation. Where a viewer lands depends on its state:

| State | Where it lands |
|---|---|
| `exited` | restarted in place: the same pane, window and session |
| `stranded` | adopted, and its window renamed to the recorded name by the same rule as a new window below. For the project this monitor runs in, it is moved into this monitor's session; for another project it stays where it is |
| `closed` | a new window under the recorded window name, or that name with `-2`, `-3` and so on added when another window in the session already has it. For the project this monitor runs in, the window is created in this monitor's session; for another project, in that project's own tmux session |

`ait ide` places viewers by the same rule, except that it leaves `exited` viewers alone (see [the `ait ide` frozen-agent check]({{< relref "/docs/tuis/frozenagent/reference" >}}#the-ait-ide-frozen-agent-check)).

A viewer that lands in a new window gets its minimonitor the way any agent window does, so the conditions in [When one opens]({{< relref "/docs/tuis/minimonitor/reference" >}}#when-one-opens) apply: with `tmux.minimonitor.auto_spawn: false` it gets none.

#### What Close removes

Close asks for confirmation first, titled `Close <n> viewer(s)?`:

> Records are kept; Open in F brings them back. A viewer's minimonitor closes too unless another agent shares its window. Hand-started monitors stay.

When a marked viewer is in the same window as this monitor, the confirmation adds `A selected viewer is in this window — this TUI may close.`, and when that cannot be checked, `Could not check this window.`

The confirmation's "unless another agent shares its window" is the short form of this rule. For each viewer, Close removes:

- the viewer's pane;
- the shadow and [scratchpad]({{< relref "/docs/tuis/scratchpad" >}}) panes bound to it. A task's scratchpad keeps what it last saved, and it starts a best-effort final save as its pane closes; a pad opened for an agent with no task is unsaved, so what was typed in it is lost. See the scratchpad [storage]({{< relref "/docs/tuis/scratchpad/reference" >}}#storage) and [autosave timing]({{< relref "/docs/tuis/scratchpad/reference" >}}#autosave-timing);
- the minimonitor the framework started in the viewer's window, including one that is still starting, unless the window still holds another pane that keeps it: a pane whose process has exited, or any pane that is not a helper. Helpers are shadows and scratchpads bound to an agent, and monitors and minimonitors. So a live agent, another frozen agent's viewer or a shell keeps the minimonitor open.

A minimonitor you started by hand, and a full monitor, are never closed this way. A minimonitor still closes itself once it is alone in its window, as [Closing when it is alone]({{< relref "/docs/tuis/minimonitor/reference" >}}#closing-when-it-is-alone) describes; a monitor has no such rule and stays open. The window itself closes with its last pane.

`q` in a frozen agent's own viewer closes that viewer the same way; see [Close a viewer and open it again]({{< relref "/docs/tuis/frozenagent/how-to" >}}#close-a-viewer-and-open-it-again).

#### The report

The marked viewers are opened or closed in one batch, in the background. Monitor then watches for each one to move and reports in one notification: a first line `Opened <k>/<n> viewer(s)` or `Closed <k>/<n> viewer(s)`, then one line per project, naming the project, with any of:

| Part | Meaning |
|---|---|
| `<n> opened` / `<n> closed` | done |
| `<n> not yet moved` | not done yet when monitor stopped watching; check again with `F` |
| `<n> outcome unknown (<reason>)` | the result could not be read |
| `<n> no longer frozen (<state>)` | the agent was restored or is being restored |
| `<n> record no longer exists` | the frozen agent was dropped meanwhile |
| `skipped <n> <reason>` | not dispatched, for the reason given in the state table above, or `viewer pane unknown` |

When the batch takes longer than monitor watches, the report ends `Stopped watching after the time limit.` When nothing marked can be acted on, nothing runs and the notification reads `Nothing to open: <reasons>` or `Nothing to close: <reasons>`. A second batch while one is still running is refused with `A frozen-viewer batch is still running — wait for its report`.

### Zone Model

Monitor uses a three-zone model. Focus lives in one of:

| Zone | Area | Behavior |
|------|------|----------|
| Pane list | The scrollable list of pane cards | Up/Down navigate between cards; Enter sends an `Enter` keystroke to the focused pane |
| Preview | The preview column | Every key except `Tab` and `Shift+Tab` is forwarded to the focused pane, within the keys listed under [Pane Interaction](#pane-interaction); a fast-refresh timer (300 ms) updates the preview while this zone is active |
| Shadow | A second preview column on the right | Every key except `Tab` and `Shift+Tab` is forwarded to the selected agent's shadow pane, within the same keys; the same 300 ms fast-refresh timer follows this column while it is active |

`Tab` and `Shift+Tab` cycle between these zones. The active zone is reflected in the borders and in the header label above each preview column, which shows a green `LIVE` badge for the zone that currently receives keystrokes. A column scrolled back from its newest output shows a yellow `PAUSED` badge instead, whichever zone is active.

`Tab` skips the shadow zone unless the selected agent has a bound shadow companion and the side-by-side split fits. The shadow column is sized to the real shadow pane's width so its content renders unwrapped, and the split is suppressed when it would leave the agent column narrower than 40 columns. If the shadow disappears while the zone is focused, the column holds for a short grace window (2 refreshes) showing a `(shadow unavailable)` placeholder before falling back to the preview zone. While the shadow is absent, keystrokes are dropped and never redirected to the agent.

### Pane Classification

Monitor sorts every window of the sessions it watches into one of three categories:

| Category | Rule |
|----------|------|
| **Agent** | Window name starts with any prefix listed in `tmux.monitor.agent_window_prefixes` (default `agent-`) |
| **TUI** | Window name is one of the framework's own TUI windows, such as `board`, `trails`, `monitor`, `minimonitor`, `codebrowser`, `settings`, `brainstorm`, `stats`, `syncer`, `applink`, `chatlink`, `frozenagent`, `scratchpad` and the git TUI's `git` window, a custom name listed in `tmux.monitor.tui_window_names`, OR starts with `brainstorm-` |
| **Other** | Anything that does not match the rules above (shells, logs, ad-hoc windows) |

An agent pane is linked to a task file when its window name is `agent-pick-<id>`, `agent-qa-<id>` or `agent-resume-<id>`, where `<id>` is a task number or a child task's number, such as `agent-pick-42` or `agent-pick-42_1`. That link is what powers the `i` (Task Info) and `n` (Next Sibling) shortcuts.

### Pane Order

The pane list is ordered by, in this precedence:

1. **tmux session.** Panes are always grouped by session first, so a pane in a later session never rises above an earlier session's panes, however its name sorts. In the [multi-session view](#multi-session-view) this is what the `── <session_name> ──` divider rows follow.
2. **tmux window name**, compared naturally: runs of digits compare as numbers, not as text. So `agent-pick-2` precedes `agent-pick-9`, `agent-pick-10` and `agent-pick-20`, and a child task's window follows its parent's (`agent-pick-100`, `agent-pick-100_1`, `agent-pick-101`). The window index is not used here, because it only records the order the windows were created in, while the name is what the cards display and what carries the task ID.
3. **window index, then pane index.** These break the tie when two windows share a name, so the order is total and stable across refreshes. They also compare numerically.

Both `ait monitor` and [`ait minimonitor`]({{< relref "/docs/tuis/minimonitor" >}}) sort with the same key, so their lists cannot disagree. The order is not configurable.

### Agent cards

Each card in the pane list stands for one tmux pane. The list has two sections, each shown only when it holds a card: `CODE AGENTS (N)` for agent panes and `OTHER (N)` for every other listed pane ([Pane Classification](#pane-classification)). Windows classified as TUIs are not listed, and neither are companion and helper panes: a monitor or minimonitor, a shadow agent, a scratchpad and the sitrep TUI.

#### A live agent's card

The first row reads, from the left:

| Part | Form | Meaning |
|------|------|---------|
| Mark | `★`, `P` or dim `☆` | Prioritized, parked, or neither ([Agent marks](#agent-marks)). The column is always present, so rows never shift when a mark changes |
| State dot | `●`, or a hollow `○` beside `ASKED?` | Coloured like the status badge |
| Shadow marker | `◆` or `◆!` | Shown only when a shadow agent is bound to the pane, coloured by the shadow's own status with the badge colours below. `◆!` means the shadow's newest concern block has not been opened with `c` yet ([The shadow concern picker](#the-shadow-concern-picker)). Opening the picker clears it, whether or not you confirm. A clean round clears it once that agent is selected, and so does a `c` that reports a complete block it cannot parse. Minimonitor shows a concern count in that place instead ([List cards]({{< relref "/docs/tuis/minimonitor/reference" >}}#list-cards)) |
| Idle-detection glyph | `≈` or `=` | How the pane's output is compared to tell whether it changed: `≈` ignores colour and other terminal escape codes, `=` compares it exactly. Dim when the pane follows `tmux.monitor.compare_mode_default`, yellow when `d` gave it its own mode |
| Window | `<window index>:<window name> (<pane index>)` | |
| Status badge | see below | |
| Gate summary and phase | `gates: …  phase: …` | Only when the window name carries a task ID ([Agent Card Status Row](#agent-card-status-row)) |

When the window name carries a task ID and the task file can be read, a second row shows `t<id>: <title>`.

The status badge and the dot show one of six states:

| Badge | Colour | Means |
|-------|--------|-------|
| `Active` | green | The pane's output changed within the idle threshold |
| `PROMPT <t>` | bold magenta | The agent is waiting for your input |
| `ASKED? <t>` | magenta, with the hollow dot `○` | A question from this pane's project is waiting in a Codex pane started by hand, and this pane is one that could hold it; the monitor cannot tell which pane it is in |
| `DONE <t>` | blue | The pane's task is archived and its workflow run recorded that it reached its last step |
| `ARCH <t>` | umber | The pane's task is archived, but its workflow run has not recorded reaching its last step |
| `IDLE <t>` | yellow | The output has not changed for longer than `tmux.monitor.idle_threshold_seconds` (default 5 seconds) |

`<t>` is the time since the monitor last saw the pane's output change, not how long the pane has been in its current state, so a quiet pane whose task was just archived can already read `ARCH 83m`. It takes at most four characters: seconds up to `59s`, then whole minutes up to `240m`, then whole hours, capped at `999h`, always rounded down.

When more than one state applies, `PROMPT` and `ASKED?` win over `DONE` and `ARCH`, `DONE` wins over `ARCH`, and both win over `IDLE`. A pane waiting on you therefore reads `PROMPT` even when its task is archived.

`DONE` and `ARCH` come from the task, not from the pane, and only a pane whose window name carries a task ID can show them. A task is archived when its status reads `Done`, its file has moved into `aitasks/archived/`, or it has been packed into an archive bundle by `ait zip-old`. Archival happens partway through the workflow's last step, so an archived task first reads `ARCH`. The workflow records that the run reached its end as the last thing it does, and the card turns blue `DONE` then. A task archived by an older framework version, by a run that stopped early, by another tool or by hand never gets that record, and stays `ARCH`. Archiving the same task again starts over: a record made for an earlier archival does not count.

An agent still printing output after its task was archived reads `ARCH` or `DONE`, and a stuck agent whose task is still open reads `IDLE`. While the task file cannot be found, for instance during a slow or interrupted archive, monitor keeps looking for it, with checks 5, 15 and 60 seconds apart and then every 5 minutes, so the card changes at the first check after the archived file appears, within about 5 minutes, without a restart. When a packed task's archive bundle cannot be read, the card shows the pane as live rather than archived.

The `CODE AGENTS (N)` header repeats the dot colours as a legend, and shows `⟳ AUTO` while auto-switch is on:

```text
CODE AGENTS (5)  ⟳ AUTO  (● active ● prompt ● idle ● done ● archived)
```

#### Parked, frozen and other cards

- **Parked**: `P <window index>:<window name> (<pane index>)  parked`, with `parked` dimmed, and nothing else: no state dot, no status, no gate summary, no title. Monitor does not capture a parked pane at all, so it has no current status to show.
- **Frozen**: the mark followed by a bold cyan `F`, the window, then a dim `frozen`, and the title row when the task has one. There is no state dot, status, gate summary or phase. Once [sitrep]({{< relref "/docs/workflows/sitrep" >}}) has read what was kept of the agent's output, its state replaces the word `frozen`: `unharvested`, `drop ok`, `drop ok, triage`, `drop ok, triaged`, `drop ok, closed`, `drop ok, review`, `drop ok, ?` or `sitrep ?`. [Freeze and restore agents]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}#freeze-an-agent-and-bring-it-back) says what each one means. An agent that is both frozen and parked shows the frozen card.
- **Other**: a dim `○`, the window, and the pane's current command, such as `○ 3:logs (0)  tail`.

### Agent Card Status Row

For a linked agent pane, the status row ends with two task-derived fields, in this order:

| Field | Form | Notes |
|-------|------|-------|
| Gate summary | `gates: 1/4 pass, 1 pending` | Omitted when the task declares no gates |
| Workflow phase | `phase: IMPLEMENT` | Omitted when no phase resolves |

Phase values are `PLAN`, `IMPLEMENT`, `REVIEW`, `POSTIMPL`, `DONE`, or an `unknown` form that says why the phase could not be determined:

| Phase | Means |
|-------|-------|
| `PLAN` | The task is in planning: its plan is not approved yet |
| `IMPLEMENT` | The plan is approved and the task is being implemented; the implementation has not passed review yet |
| `REVIEW` | A review of the implementation was requested: the agent is at its review prompt, or the task records a review request after its current plan approval and no review approval after it. Read from the task alone, it stays `REVIEW` after an agent crash and while the agent works on changes you asked for |
| `POSTIMPL` | The implementation passed review and the run has not recorded its end: merge and archival may still be to come, or the task is archived (`ARCH`) without that record |
| `DONE` | The task is archived and its workflow run recorded that it reached its last step, the same condition as the `DONE` badge |
| `unknown (gate recording off)` | The task's execution profile records no gate runs, so there is nothing to read the phase from |
| `unknown (ledger only)` | The framework has no prompt markers for the pane's code agent, so only the gate runs recorded in the task can give the phase, and they give none |
| `unknown ⏸` | The agent is waiting for input, and the phase cannot be told |
| `unknown (agent unresolved)` | The phase cannot be told, and the code agent in the pane could not be identified |

A trailing `⏸` means the agent is waiting for input; it follows a known phase, and an unknown phase shows it only as `unknown ⏸`. After a known phase or `unknown (gate recording off)`, ` (agent unresolved)` means the code agent in the pane could not be identified, and ` (no prompt markers)` that the framework has no prompt markers for that code agent, so the phase comes only from the gate runs recorded in the task. ` (agent unresolved)` can also follow `unknown ⏸`.

Both fields are advisory: nothing in the monitor is gated on them. Monitor renders the phase in its labelled form; [minimonitor]({{< relref "/docs/tuis/minimonitor/reference" >}}#agent-list) merges the same two fields onto one label-free line to fit its narrower pane.

### Agent marks

A mark is a note you leave on an agent: `Space` cycles it through unmarked, prioritized (`★`) and parked (`P`). In monitor `Space` marks the focused card; in [minimonitor]({{< relref "/docs/tuis/minimonitor/reference" >}}#agent-marks) it always marks the agent that minimonitor follows. An agent is prioritized or parked, never both.

- **Store.** Marks are kept per user, outside every repository, in `~/.config/aitasks/agent_marks.json`. Set `AITASKS_AGENT_MARKS_FILE` to use another file.
- **Key.** Each mark belongs to one pair of project root and tmux window name. The project root is compared after resolving symlinks, and the tmux session name is not part of the key, so two projects that run agent windows with the same name never share a mark.
- **Visibility.** Every monitor and minimonitor of every project reads the same store and reads it again when it changes, so a mark set in one shows in the others without a restart. Marks survive restarting the TUIs.
- **Age.** A prioritized mark older than 2 days is dropped. `AITASKS_AGENT_MARK_TTL_DAYS` sets another number of days; a missing, non-numeric, zero or negative value means 2. Parked marks never expire on age.
- **Departed agents.** Open monitors and minimonitors also drop the marks, of both kinds, of agent windows that are gone from their project's tmux session (closed, or renamed so they are no longer agent windows). A project's marks are checked only when at least one of its sessions on this tmux server was listed, and no marks are checked while an agent on the server cannot be matched to a project. A project with no listed session keeps every mark, whether its sessions are not running, are on another tmux server or could not be read. This cleanup is part of the [background maintenance](#background-maintenance), which runs every 10 minutes.

A prioritized mark only changes how the card looks: it does not reorder the list or change any counter. A parked mark changes what the monitors do with the agent:

- Monitor stops capturing and classifying its pane, and shows the [parked card](#parked-frozen-and-other-cards). Its preview reads `This agent is parked — press Space to unpark it.`
- It leaves the `awaiting` / `done` / `archived` / `idle` counters and is counted as `N parked` instead (`Np` in minimonitor); see [Multi-session view](#multi-session-view).
- Auto-switch never selects it.
- `P` in monitor hides it, together with frozen agents. Parking an agent while `P` hides them shows `Parked <window> — hidden. Press P to show parked/frozen agents, then Space to unpark.` Minimonitor's `active` filter hides it, and its `inactive` filter shows it.
- Monitor offers no shadow concerns for it.
- A minimonitor that follows a parked agent still captures it, so its pinned card stays live.

### Multi-session view

By default both `ait monitor` and [`ait minimonitor`]({{< relref "/docs/tuis/minimonitor" >}}) aggregate every code agent across every aitasks tmux session on this tmux server into one unified list. Each session is attributed to a project in this order:

1. **Session ownership.** `ait ide` records which project owns the session it starts or attaches to. That record lives on the session itself and disappears with it. When present, it decides the project outright, so a pane that has `cd`'d into another repository does not move the session.
2. **Pane vote.** For a session with no ownership record, the project whose directory (the one holding `aitasks/metadata/project_config.yaml`) contains most of its panes' working directories. A tie goes to the alphabetically first project path, so the order in which tmux lists the panes never matters.
3. **Legacy variable.** If no pane is inside a project, the `AITASKS_PROJECT_<session>` tmux global environment variable.

`ait ide` never takes over a session that belongs to another project. If the configured session name is already in use by a different project, it stops without changing that session and tells you to start this project in its own session with `ait ide --session NAME`.

Press `M` inside either TUI to toggle the multi-session view ON/OFF for that TUI instance. The toggle lasts until the TUI quits and is not saved. It is not shared with the other TUI: toggling `M` in the main monitor does not affect a running minimonitor, and the reverse holds too.

How each TUI renders the unified list:

- **`ait monitor`** groups agents belonging to the same session under a thin `── <session_name> ──` divider row. The rows carry no project tag. Session bar example: `tmux Monitor — 2 sessions · 5 panes · multi (attached: aitasks)  1 awaiting  2 done  1 archived  1 idle`. Single-session bar: `tmux Monitor — session: aitasks (5 panes)  1 idle`.
- **`ait minimonitor`** groups agents belonging to the same session under a `── <session_name> ──` divider row. The rows themselves stay in the default colour with no inline tag, so the narrow sidebar reads as a column of window names. Its session bar is hidden unless `tmux.minimonitor.session_bar` is `true` ([minimonitor reference]({{< relref "/docs/tuis/minimonitor/reference" >}}#agent-list)). Session bar example: `multi: 2s · 5a 1 awaiting 2d 1a 1 idle`. Single-session bar: `aitasks  5 agents 2d 1 idle`.

**Status counters.** Both session bars carry up to four counters: `awaiting`,
`done` and `archived` (compressed to `Nd` and `Na` in minimonitor's narrow
bar), and `idle`. Each is omitted entirely when it is zero. The four never
overlap: they follow the same precedence the card badges use (waiting for
input, then done, then archived, then idle). They can add up to less than the
agent count: an agent that is still working, or a pane with an `ASKED?` badge,
is in none of them. An agent whose task is archived but which is sitting on a
prompt counts as `awaiting`, matching its `PROMPT` badge.

Panes with an `ASKED?` badge are not counted as `awaiting`. They get their own
term, `N asked?`: the number of panes that might hold a waiting question, not
the number of questions.

Agents that are no longer being watched sit outside those three counters, in two
further terms: `N parked` and `N frozen` (`Np` and `Nf` in minimonitor's narrow
bar). They are disjoint from the three above and from each other: an agent that
is both frozen and carries a parked mark is counted once, as frozen. Both
are shown whether or not `P` (or the minimonitor's list filter) is hiding those
rows, which makes them the one place a hidden agent is still accounted for.

The full monitor's bar also shows `sitrep N now` while the [sitrep]({{< relref "/docs/workflows/sitrep" >}})
list of the monitor's own repository has open **Pick now** items. It is omitted
when there are none, when the repository has no sitrep list, and when the list
cannot be read.

**Cross-session focus from the main monitor:** pressing `s` on a pane that belongs to another session moves the attached tmux client to that session, window and pane. `Enter` only sends an Enter keystroke to the pane.

**Handoff between the two TUIs:** pressing `m` (lowercase) inside a minimonitor switches tmux focus to the main monitor window and leaves the main monitor's multi-session flag as it is.

If no second aitasks session exists on the tmux server, both TUIs' multi-session view is visually identical to the single-session view (one project, one session's worth of agents).

### The `_ait_control` session

While a monitor or minimonitor is running, the tmux server has one extra session named `_ait_control`. It holds a single idle pane. The monitors talk to tmux through a connection attached to that session instead of to your project session. All projects on the same tmux server share it, and tmux removes it when the last monitor closes.

It exists because of how tmux reports colours. A program in a pane can ask the terminal for its default text and background colours, and tmux answers with the colours of the first connection attached to that pane's session. A monitor's connection has no colours, so tmux would answer black for both. Some coding agents build parts of their interface from that answer, and would draw unreadable black text. With the monitor's connection in `_ait_control`, the first connection attached to your project session is your real terminal, and agents get its colours.

What you may notice:

- `_ait_control` appears in tmux's own session lists (`tmux ls`, the session chooser). The session pickers inside the aitasks TUIs leave it out.
- If your terminal ends up in `_ait_control`, tmux moves it to the next session in name order. This happens when you pick it in the session chooser, or when the session you were in is destroyed and your tmux is configured with `detach-on-destroy off`. If `_ait_control` is the only session left, tmux detaches the terminal.
- The name is reserved. `ait ide --session _ait_control` is refused, and a `tmux.default_session` set to it is treated like an unusable name: `ait ide` warns and uses `aitasks`.
- If you already have a session of your own called `_ait_control`, the framework does not touch it. Monitors then attach to the project session as a fallback, and agents in that project may get black as their default colours again. Rename your session to avoid this.

An agent reads the terminal's colours once, when it starts. An agent started while no terminal was attached to its session uses its own built-in colours, and keeps them until you restart it.

### The shared status server

Monitor and minimonitor normally do not scan the tmux panes themselves. One background process, the status server, lists the panes, captures their output and decides each agent's status, and every open monitor and minimonitor reads its results. However many of them are open, the panes are scanned once per tick. The [App Linker]({{< relref "/docs/tuis/applink/reference" >}}) reads from the same server while a paired device is streaming.

- **One per tmux server and framework version.** The sessions of all your projects on one tmux server share it. For each session it applies that project's own `tmux.monitor` settings from `project_config.yaml`: the agent prefixes, TUI names, capture lines, idle threshold and idle-detection default. Projects on a different framework version get a server of their own.
- **Tick.** The server scans only while something is connected to it. Its interval is the shortest `tmux.monitor.refresh_seconds` among the projects it serves, kept between 1 and 60 seconds, and 3 seconds when it serves none.
- **Started on demand.** Whichever monitor, minimonitor or App Linker connects first starts it, from that project's framework files.
- **Exit.** It exits by itself 30 seconds after the last client disconnects, or 30 seconds after it starts when no client connects. It also exits when its connection to tmux reports that the tmux server went away, and when its socket file is removed or replaced.
- **Fallback.** When the server cannot be started or reached, each client scans the panes by itself, keeps trying to reconnect, and switches back to the server once it answers. Set `AITASKS_MONITOR_SERVER=0` to make monitor, minimonitor and the App Linker always scan by themselves.
- **Per-instance overrides.** Starting `ait monitor` with `--interval` or `--lines`, or `ait minimonitor` with `--interval`, makes that one instance scan on its own, because the server uses the values in `project_config.yaml` for every client.
- **Files.** The server's socket, lock and log are in the `aitasks` subdirectory of `$XDG_RUNTIME_DIR` when `XDG_RUNTIME_DIR` is set to an existing directory, otherwise in `~/.aitask/run/`. The directory is created with mode 0700 when it is missing. The files are named `monitor-<key>-<version>.sock`, `.lock` and `.log`. `<key>` identifies the tmux server. `<version>` is the framework version, or `v` followed by 12 hexadecimal characters when the version string holds characters other than letters, digits and `._+-`, or is longer than 64 characters. The log holds the server's error output and is emptied at each start.

#### Background maintenance

Every 10 minutes a background process cleans up after agents that are gone. In this order it:

1. drops the [marks](#agent-marks) of departed agent windows;
2. drops the saved records of agent windows and panes that no longer exist, and settles each agent left half-way through a freeze or a restore from what tmux shows;
3. harvests into the [sitrep]({{< relref "/docs/tuis/sitrep/reference" >}}) list every frozen agent's capture that no list holds yet;
4. for each project shown that has a sitrep list, runs the crash check and then re-checks the list.

It runs once per tmux server, however many monitors and minimonitors are open.

- **Who starts it.** The status server starts it for every client connected to it. A monitor or minimonitor that scans the panes by itself starts it instead: with `AITASKS_MONITOR_SERVER=0`, with `--interval` or `--lines`, or while the server cannot be reached. A single minimonitor with no server therefore still does all of it. A client whose marks file, saved-agents file or frozen-agents directory differs from the server's also starts its own.
- **Schedule.** The first run is no sooner than one minute after the server or the TUI starts. Each next run is 10 minutes after the previous one started, whoever starts it. When the server stops, an open monitor takes over at that same moment, and hands back when a server is running again.
- **Never twice at once.** A run that is still going when another is started makes the second one exit. Two tmux servers that share the same files each run steps 1 and 2 for their own windows, and steps 3 and 4 run once for both. A run that finds the other one still at step 3 after waiting for it leaves step 4 to its next run.
- **Slow runs.** A run must end before the next one is due. When there is not enough time left for a project's crash check and re-check, that project is skipped and comes first in the next run.
- **Linked worktrees.** Sessions in a linked Git worktree count as their repository, whose one sitrep list is in the main worktree.
- **Looking at it.** `python3 .aitask-scripts/lib/maintenance_pass.py status` prints one line per step group: whether it is running or ended, how long ago it started, whether the server or a client started it, and which project's framework files ran it. Add `--root <dir>` for each project whose sitrep steps you want listed.

The server keeps running the code it was started with for as long as anything is connected to it. Editing or pulling framework code in a checkout therefore leaves it running the old code, and nothing detects that. [`ait upgrade`]({{< relref "/docs/commands/setup-install" >}}#ait-upgrade) stops the servers that were started from the project it upgrades, on every tmux server and at every version, and prints a `MONITOR_SERVER:` line for each server it stopped or failed to stop. `AIT_MONITOR_RESTART=0` turns that off. Open clients then start a fresh server from the new files when they reconnect. After any other code change, run `ait monitor --restart-server`.

#### Listing the servers: `--server-status`

`ait monitor --server-status` lists every status server of the current tmux server, at any version, and exits with status 0. It prints one line per server socket:

```text
SERVER:<socket>|pid=<pid>|started=<start time>|version=<version>|script=<path>
```

- `pid=` is the server process. More than one pid, separated by commas, means several processes claim the socket.
- `started=` is when the process started. A server started before a framework change runs the old code.
- `script=` is the copy of the framework the server was started from. Projects on the same framework version share one server, so this can be another checkout.
- `-` in a field means that detail could not be read.

`NO_SERVER` means no server socket was found. The next monitor or minimonitor you open starts a fresh server.

#### Restarting a server: `--restart-server`

`ait monitor --restart-server` stops the status server of the current tmux server for this project's framework version, then makes sure a fresh one is running. Servers of other tmux servers are never touched. Open monitors and minimonitors reconnect to the new server by themselves. Add `--wait SECS` to change how long it waits for the old server to stop (default 5 seconds).

It prints one line for each step, in this order:

1. **Stopping the old server**:
   - `RETIRED:<socket>|pid=<old pid>`: the server was asked to stop and is gone.
   - `STALE:<socket>`: a socket was left behind with no server process; there is nothing to stop.
   - `NO_SERVER:<socket>`: there is no socket; there is nothing to stop.
   - `RETIRE_FAILED:<socket>|<reason>`: the server was not stopped. Nothing is started, and the command exits with status 1, because a fresh start would only find the old server again. `pid=<pid>|still_running` means the server was asked to stop and was still running after the wait. Any other reason names what prevented the stop, such as `unverified` (something answers on the socket, but no server process could be identified) or `pid=<pid>|not_permitted`.
2. **Starting the new one**:
   - `STARTED:<socket>|<new pid>`: it started a fresh server.
   - `RUNNING:<socket>|<pid>`: another client started one first.
   - `UNAVAILABLE:<reason>`: no server could be started; the command exits with status 1.
3. **Checking it**:
   - `REPLACEMENT:<socket>|pid=<new pid>|version=<version>`: a new server answers. The command exits with status 0.
   - `REPLACEMENT_FAILED:<socket>|no_new_server`: no new server answers; the command exits with status 1.

The replacement is normally started from this project's files, but a client in another checkout on the same framework version can start it first. If the behaviour still looks stale, run `--server-status` and check `script=`.

`--version <version>` stops the server of another framework version. That server is stopped but not restarted, because a server started from this project would run this project's code for clients of another version. The stop is followed by:

```text
RETIRE_ONLY:<socket>|version=<version>|installed=<this project's version>
```

and the command exits with status 0. Clients of that version start a fresh server from their own framework files when they reconnect. To start it at once, run `ait monitor --restart-server` from a project on that version.

When no tmux server answers, both commands find nothing to work on: `--restart-server` prints `UNAVAILABLE:no_tmux_server` and exits with status 1, and `--server-status` prints `NO_SERVER`.

#### When a server does not stop

After `RETIRE_FAILED:<socket>|pid=<pid>|still_running`, end that process by hand, then restart again:

```bash
kill <pid>
ait monitor --server-status   # still listed with that pid a few seconds later? then:
kill -9 <pid>
ait monitor --restart-server
```

A server that hangs but stays alive is never replaced on its own. Until it is ended, monitors and minimonitors scan the panes by themselves.

### Preview Size Presets

Pressing `z` cycles through six preview size presets:

| Label | Section max height | Preview max height | Notes |
|-------|-------------------|--------------------|-------|
| `S` | 12 | 10 | Largest pane-list, smallest preview |
| `M` (default) | 24 | 22 | Balanced |
| `L` | 40 | 38 | Large preview |
| `XL_9` | auto | auto | Sized so the pane-list fits 9 agents; preview takes the rest |
| `XL_6` | auto | auto | Sized so the pane-list fits 6 agents; preview takes the rest |
| `XL_3` | auto | auto | Sized so the pane-list fits 3 agents; preview takes the rest (largest preview) |

Two kinds of agent have no output to preview, and each says so rather than
rendering blank: a parked agent shows `This agent is parked — press Space to
unpark it.`, and a [frozen]({{< relref "/docs/tuis/frozenagent" >}}) one shows
`This agent is frozen — press s to switch to its viewer, then R to restore or P to re-pick.`

The `XL_N` presets follow the terminal: they compute the section height from the current terminal height so the pane-list always has room for N agent cards (2 lines each). Resizing the terminal while in an `XL_N` preset re-applies the sizing. A notification shows the new size label when you cycle.

### The shadow concern picker

`c` opens a checklist of the concerns in the newest [concern block]({{< relref "/docs/skills/aitask-shadow" >}}#the-concern-block) of the agent's [shadow]({{< relref "/docs/workflows/shadow-agent" >}}). Monitor and [minimonitor]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-pick-shadow-concerns) open the same picker, so everything below applies to both, except where the last part says otherwise. The steps for using it are in [How to Pick Shadow Concerns]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-pick-shadow-concerns).

#### Layout

From top to bottom: the **Concerns** title; a staleness warning, `⚠ These concerns may be stale — the agent has moved on` or `⚠ Freshness unknown — cannot tell whether these concerns are current`, when it applies; `⚠ N line(s) in this block could not be parsed — [u] inspect` when some marker lines yielded no concern; a context line (`N concern(s)`, or `N to address · M informational`, then `forward, reject, or spin off` and the block's round and time); the decision reminder; the list; the detail panel; the key hints; **OK** and **Cancel**.

The list is split into **Needs addressing** (concerns whose disposition is `blocking` or `follow-up`, and concerns with no disposition) and **Informational**, which is dimmed. The two headers appear only when both groups are present.

#### Rows

A row reads `mark id BADGE region  profile  body`:

- **Mark**: `□` unmarked, `✓` to forward, `✗` rejected (the row also dims), `»` to spin off. A row carries one of the four at a time.
- **Id**: the concern's number, highlighted, the same one the shadow uses in its explanation above the block. After a [cost-benefit triage]({{< relref "/docs/skills/aitask-shadow" >}}#cost-benefit-triage), `2a` and `2b` are alternatives to concern 2. A `?` marks a concern the shadow did not number. A `!` after an id marks one the shadow gave to more than one concern, so tell those rows apart by their text. The id is only a label, so every key acts on the focused row whatever its number. A block with no numbers at all has no id column.
- **Badge**: `HIGH` (red), `MED` (yellow) or `LOW` (dim). For a concern that priced itself, the badge shows the priority derived from its improve side, the strongest known magnitude there, rather than the one the shadow typed. When the two disagree a `≠` follows the badge, so both facts stay visible. A concern that priced nothing keeps its stated priority and never shows `≠`.
- **Region**: the part of the plan or code the concern targets, shortened with `…` when it does not fit. A concern with no region shows `(no region)`.
- **Profile**: the trade profile, below.
- **Body**: the concern text, without its `Improves:` / `Worsens:` / `Effort:` / `Disposition:` / `Verified:` trailer. The trailer is still forwarded.

When the one-line form cannot fit the region, the profile and at least 12 cells of body, the row switches to its multi-line form: mark, id, badge and region on the first line, the body on the second, and the profile on a third, with the body shortened with `…` to keep it to its line. A concern with no profile takes two lines in that form.

A blank line follows a concern and its alternatives when another concern comes after them. In a pane too short to show such a group together with the next row, the blank lines are left out.

#### Trade profile

A concern that priced itself shows its [impact vector]({{< relref "/docs/skills/aitask-shadow" >}}#the-impact-vector) on the row, for example `▲robus ▼simpl E:lo`:

- `▲` marks what addressing the concern improves and `▼` what it worsens, each followed by the dimension's short label (`goal`, `corr`, `robus`, `perf`, `verif`, `maint`, `simpl`).
- `E:lo`, `E:md` or `E:hi` is the effort, and `E:?` an effort that was not stated.
- The arrow's colour is the magnitude: red for high, yellow for medium, grey for low, and a muted blue when the magnitude was not stated. The colour shows how much, not whether it is good or bad, so a high improve and a high worsen share a colour. An unstated magnitude also gets a `?` after its label; it is never shown as low.
- `▲–` or `▼–` means that side was priced and the price is nothing. A side that was never priced shows no token.
- `+N` counts the entries of a side that did not fit.

A concern that states none of the three (no improve side, no worsen side, no effort) has no profile. Pricing only a cost, or only an effort, still shows one.

When the row is short of space, the profile drops, in this order: the second entry of each side (counted in `+N`), the `+N` markers, the leading indent of the multi-line form, then the `?` markers. The first improve entry, the first worsen entry and the effort are never dropped, so a row never shows an improvement without its price.

#### Detail panel

For a block with at least one priced concern, a panel below the list spells out the focused concern's vector, one line per entry, with the full dimension name and the magnitude as a word:

```text
▲correctness (high)
▲verification (medium)
▼simplicity (low)
▼performance (unspecified)
```

- It follows the focus as you move with **↑**/**↓**, and is filled as soon as the picker opens.
- It shows only the vector: no body, region or disposition, which are on the row above it.
- A side that was never priced reads `not priced`, and `Worsens: nothing.` reads `nothing`. A focused concern with no vector reads `no impact vector`, so the previous concern's vector never stays on screen.
- It needs no key. It appears when the dialog's normal height (80% of the screen) has room for at least two entry lines beyond the rest of the dialog, and takes only the lines it has entries for, up to 8. To find that room it hides the decision reminder first. Below that it does not appear, and the row's profile remains the data.
- A dimension name is never cut. Where the panel is too narrow for `name (magnitude)`, every line drops the magnitude word and keeps the name; the arrow's colour still carries the magnitude. Where the longest name no longer fits, the panel does not appear.
- Entries that do not fit its lines are counted with `+N`, never dropped silently.

#### Decision reminder

For a block with at least one priced concern, a picker at least 80 columns wide and 24 rows tall shows one line above the list:

```text
fwd: obligation or pure win · spin: net-positive or costly · rej: worsens ≥ improves
```

The line is a reminder for your own judgement, and the picker enforces none of it: forward a concern whose improve side touches something the change is obliged to deliver, or that is a pure win; spin it off when it is real and net-positive but obliges nothing, or when addressing it is costly; reject it when the worsen side is at least as large as the improve side. Below that size the key hints and the list keep the room.

#### Keys

| Key | Action |
|-----|--------|
| `↑` / `↓` | Move between concerns |
| `Space` | Mark the focused concern to forward (`✓`); press again to clear |
| `r` | Mark it rejected (`✗`); press again to clear |
| `t` | Mark it to spin off as its own draft task (`»`); press again to clear |
| `e` | Edit the clipboard payload of the concerns marked to forward. Refused when nothing is marked. In the editor, `ctrl+s` saves (an empty text is refused) and `Esc` returns without keeping the edit |
| `R` | Open the rejected list |
| `u` | Show the lines of the block that could not be parsed, with the raw block; `q` or `Esc` returns to the checklist with its marks as they were. With nothing unparsed it says so |
| `Enter` / **OK** | Confirm |
| `Esc` / **Cancel** | Cancel: nothing is copied or saved |

Setting one mark on a row clears the others. There are no keys that mark every row. At 30 columns and below, **OK** and **Cancel** are hidden and the key hints switch to a short form; 24 columns is the narrowest width the picker is built for. When the dialog's content does not fit 80% of the screen height, it uses the full height so the key hints stay visible.

Inside the picker these keys belong to the picker: monitor's own `r` (refresh), `t` (scroll to tail), `e` (launch a shadow) and `R` (restart task) do not reach monitor while it is open.

#### Rejected list

`R` lists what is recorded for this task in the shadow's [rejection store]({{< relref "/docs/skills/aitask-shadow" >}}#rejection-suppression): each entry shows its id and who recorded it (`picker` for a rejection, `spinoff` for a concern spun off into its own task), then the concern line. `Space` marks an entry to bring back, `Enter` hands the marks to the picker, and `q` or `Esc` closes the list without marks. Marks from several visits add up.

`R` opens no list when there is nothing to show. It reports `No previously rejected concerns for this task` for an empty store, and warns `No task id for this pane — rejection store unavailable` when the agent's window carries no task id. The second message tells you before you confirm that rejections made here cannot be kept.

#### What confirming does

Nothing is copied or saved until you confirm. Cancelling discards every mark, every un-rejection and any edit.

- **Forwarded concerns** go to the system clipboard: the line `I have some concerns: please verify them and if valid please address them`, a blank line, then each marked concern as `- [priority | region] body`, trailer included, in the block's order. The toast says `Concerns copied to clipboard.`, or `Edited payload copied to clipboard.` when your edit was used. When the forward marks changed after you saved an edit, the regenerated payload is copied and a warning says your edit was discarded. The check compares the concerns marked to forward with the ones you edited, so toggling a row off and straight back on keeps the edit. Nothing is typed into any pane.
- **Rejections** are added to the task's rejection store (`N concern(s) rejected — suppressed next round`), and un-rejections removed from it (`N concern(s) un-rejected`). The store always receives the concern's original text, never an edited payload.
- **Spin-offs** become draft tasks in `aitasks/new/`, each with the concern's priority, the `shadow-concern` label, and a follow-up link to the task under review (`followup_kind: review_finding`). Drafts claim no task number and commit nothing; finalize them with `ait create`. The toast lists the draft paths and a selector for the batch. It reads `N concern(s) parked as drafts — finalize with 'ait create':`, then up to four draft paths (`… and N more` beyond that), then `(this batch: ls aitasks/new/*<nonce>*)`, which lists exactly the drafts of this confirmation. Spun-off concerns are also recorded in the rejection store, so the shadow stops raising them. A concern already spun off for this task is skipped with a count. When the drafts are created but the store write fails, the warning says so: the concern will come back next round, and spinning it off again would duplicate the draft.
- **No task id.** When the agent's window has no task id, nothing is saved, and a warning names what was skipped (`Rejections not persisted`, `spin-off skipped`).
- **Store errors** are reported: `Rejection store busy — try again` when another writer holds it, and `Rejection store unusable — not retrying (…)` when it cannot be written at all.
- A second confirmation for the same task is refused while the first one's saving and drafts are still running.

#### Monitor and minimonitor

The rest of [minimonitor]({{< relref "/docs/tuis/minimonitor/reference" >}}#shadow-concern-picker-in-minimonitor)'s behaviour is on its own reference page. The picker differs between the two TUIs in these points:

- **Row layout.** Minimonitor always uses the multi-line row form, because its companion pane is narrow. Monitor uses the one-line form and switches to the multi-line form only where the measured row is too narrow.
- **Staleness.** Both show the staleness warning inside the picker. Minimonitor also keeps a staleness banner in its own pane; monitor has none, so the picker is where monitor shows it.
- **Offers.** Minimonitor shows a toast for each fresh block of the agent it follows. Monitor puts `◆!` on the card of every agent whose shadow's newest concern block you have not opened with `c`, and shows the toast only for the selected agent. Minimonitor's list cards instead show how many concerns in each shadow's newest block need addressing, whether or not you have opened it.
  - The toast reads `Shadow raised N concern(s) — press 'c' to pick`. N counts the concerns that need addressing; informational ones are counted separately, as `(+M informational)` after `concern(s)`.
  - Minimonitor appends `(round N)` when the block carries a round header. Monitor's toast names no round; the picker's context line shows it.
  - Both append `(⚠ STALE — agent moved on)` when the agent has produced output since the shadow last read it, and `(⚠ freshness unknown)` when that cannot be told.
  - Each block is offered once. A new round is a new block, so it is offered again even when its concerns repeat the last round's.
  - A clean round raises no toast; **c** reports it with its round number, as `Clean review (round N) — no concerns`. A block whose concern lines cannot be parsed raises no toast either: minimonitor shows a warning once per shadow pane until a block with readable concerns arrives, and monitor keeps the `◆!` badge until **c** reports what went wrong. Monitor offers nothing for a parked or frozen agent.
- **Auto-recheck.** Minimonitor's [auto-recheck loop]({{< relref "/docs/tuis/minimonitor/reference" >}}#auto-recheck-loop) pauses while the picker is open.

### Configuration

Monitor reads its configuration from `aitasks/metadata/project_config.yaml`. The relevant keys live under `tmux` and `tmux.monitor`:

```yaml
tmux:
  default_session: aitasks
  default_split: horizontal
  prefer_tmux: true
  git_tui: lazygit
  monitor:
    refresh_seconds: 3
    idle_threshold_seconds: 5
    capture_lines: 200
    agent_window_prefixes:
      - agent-
    # Optional: additional window names to classify as TUIs. The framework's
    # own TUI windows (see Pane Classification) are always classified,
    # whatever this setting says.
    tui_window_names:
      - my_custom_tui
  # Optional — auto-launch the syncer TUI alongside monitor when `ait ide`
  # starts the session. Default: false.
  syncer:
    autostart: true
```

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `tmux.default_session` | string | `aitasks` | The aitasks tmux session's name: `ait ide` creates or attaches to the session with this name. Monitor does not compare it with the session it watches ([Session Selection](#session-name-fallback-dialog)). Write it as a single-line plain or quoted value. Plain decimal integers such as `42` and the words `True` and `False` are kept as written. Other YAML forms (block scalars, flow sequences or mappings, or other unquoted values YAML reads as a bool, number or date, such as `yes` or `0123`) make `ait ide` and the TUI switcher warn and use `aitasks`, and a frozen-agent restore that would have to create the session stops with that reason instead. |
| `tmux.default_split` | string | `horizontal` | How new panes are split when TUIs are launched from the switcher. |
| `tmux.prefer_tmux` | bool | `false` | When `true`, agent launch dialogs open with their tmux tab selected; inside tmux they always do. |
| `tmux.git_tui` | string | *(unset)* | Which git TUI the switcher offers as its git entry (`lazygit`, `gitui` or `tig`). Unset or `none` offers no git entry. |
| `tmux.syncer.autostart` | bool | `false` | When `true`, [`ait ide`]({{< relref "/docs/installation/terminal-setup" >}}) opens a singleton [`syncer`]({{< relref "/docs/tuis/syncer" >}}) window inside the project session. |
| `tmux.monitor.refresh_seconds` | int | `3` | Pane list refresh cadence in seconds. |
| `tmux.monitor.idle_threshold_seconds` | int | `5` | Threshold for marking a pane as idle in the card view. |
| `tmux.monitor.capture_lines` | int | `200` | Number of lines of pane output the preview captures per refresh. |
| `tmux.monitor.compare_mode_default` | string | `stripped` | How a pane's output is compared to tell whether it changed: `stripped` ignores colour and other terminal escape codes (`≈` on the card), `raw` compares it exactly (`=`). Any other value means `stripped`. `d` overrides it for one pane. |
| `tmux.monitor.agent_window_prefixes` | list | `["agent-"]` | Window-name prefixes that classify a pane as an agent. |
| `tmux.monitor.tui_window_names` | list | *(empty)* | Additional window names classified as TUIs, added to the framework's own TUI windows listed under [Pane Classification](#pane-classification), which are always classified. `brainstorm-*` prefix matches are also always included. |

The `tmux.scratchpad_position` and `tmux.scratchpad_height` keys, which place the scratchpad that minimonitor's `o` opens, are in the scratchpad reference's [Configuration]({{< relref "/docs/tuis/scratchpad/reference" >}}#configuration).

The [`ait settings`]({{< relref "/docs/tuis/settings" >}}) Tmux tab edits the top-level `tmux` keys of this table (`default_session`, `default_split`, `prefer_tmux` and `git_tui`), together with `tmux.shadow_same_window`, `tmux.shadow_pane_width`, `tmux.shadow_loop_auto_triage`, `tmux.scratchpad_position` and `tmux.scratchpad_height`, and writes them to `project_config.yaml`. Edit the `tmux.monitor` and `tmux.syncer` keys in `project_config.yaml` itself.

### Command-line Options

`ait monitor` accepts:

| Option | Default | Purpose |
|--------|---------|---------|
| `--session NAME` | Current tmux session | Explicit tmux session name to watch (bypasses auto-detection) |
| `--interval SECS` | `tmux.monitor.refresh_seconds` | Override the pane list refresh cadence |
| `--lines N` | `tmux.monitor.capture_lines` | Override the number of lines captured for previews |
| `--server-status` | — | List this tmux server's background status servers and exit ([Listing the servers](#listing-the-servers---server-status)) |
| `--restart-server` | — | Stop this tmux server's background status server and make sure a fresh one is running, then exit. `--version V` stops the server of another framework version without restarting it ([Restarting a server](#restarting-a-server---restart-server)) |

`ait ide` starts monitor without `--session`, in the `monitor` window of the session it created or attached to. That session has the name set in `tmux.default_session`. With `ait ide --session NAME` it is the session `NAME`, when that session already exists or you run the command from inside it. Run from inside a tmux session with another name, `ait ide` refuses and suggests passing `--session` with the current session's name.

Passing `--interval` or `--lines` makes that one instance scan the panes on its own instead of reading the [shared status server](#the-shared-status-server).

### Session Selection {#session-name-fallback-dialog}

When monitor starts, it picks the tmux session to watch: the one passed with `--session NAME`, otherwise the current session, whose name it asks tmux for (this needs `$TMUX`). When that query fails inside tmux, it uses `tmux.default_session`. It does not compare the session's name with `tmux.default_session`, and never offers to rename it. With the [multi-session view](#multi-session-view) on, which is the default, the list also holds the agents of every other aitasks session on the tmux server.

To use `ait ide` from a session with another name, see [How to Handle a Session-Name Mismatch]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-handle-a-session-name-mismatch).

### Environment Variables

| Variable | Purpose |
|----------|---------|
| `TMUX` | Set by tmux when inside a session. Monitor reads it to detect the current session name. Without it, monitor opens with a `Not inside tmux` warning and watches nothing, even with `--session`. |
| `PYTHON` | Optional override for the Python interpreter used by the launcher (defaults to the shared `ait setup` venv). |
| `AITASKS_MONITOR_SERVER` | Set to `0` to make monitor, minimonitor and the App Linker scan the panes themselves instead of sharing the background status server. If that server cannot be reached, they scan themselves anyway. |
| `AIT_MONITOR_RESTART` | Set to `0` to stop `ait upgrade` from restarting the background status servers started from the upgraded project. |
| `AITASKS_MAINTENANCE_CLAIM` | Set to `0` to let every [background maintenance](#background-maintenance) run start without checking whether another one is running or ran recently. Each server and each self-scanning monitor then runs it on its own 10-minute timer. |
| `AITASKS_AGENT_MARKS_FILE` | Path of the [agent marks](#agent-marks) store, instead of `~/.config/aitasks/agent_marks.json`. |
| `AITASKS_AGENT_MARK_TTL_DAYS` | Days after which a prioritized mark is dropped (default 2). |

### Related Commands and TUIs

| Command / TUI | Purpose | Reference |
|---------------|---------|-----------|
| `ait ide` | One-command launcher that starts/attaches to the configured tmux session and opens monitor | [Terminal Setup]({{< relref "/docs/installation/terminal-setup" >}}) |
| `ait board` | Kanban board for task management, a target of the TUI switcher | [Board]({{< relref "/docs/tuis/board" >}}) |
| `ait codebrowser` | Code browser TUI, a target of the TUI switcher | [Code Browser]({{< relref "/docs/tuis/codebrowser" >}}) |
| `ait settings` | Settings TUI, a target of the TUI switcher; its Tmux tab edits the top-level `tmux` keys above, not the `tmux.monitor` or `tmux.syncer` keys | [Settings]({{< relref "/docs/tuis/settings" >}}) |
| `ait syncer` | Remote desync tracker for `main` and `aitask-data`; feeds the desync summary in the monitor session bar | [Syncer]({{< relref "/docs/tuis/syncer" >}}) |

---

**Next:** [Minimonitor]({{< relref "/docs/tuis/minimonitor" >}}), the narrow sidebar variant of monitor.
