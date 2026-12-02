---
title: "Feature Reference"
linkTitle: "Reference"
weight: 20
description: "Keyboard shortcuts, configuration, and technical details for ait monitor"
maturity: [stable]
depth: [advanced]
---

### Keyboard Shortcuts

#### Zone Navigation

| Key | Action | Context |
|-----|--------|---------|
| `Tab` | Cycle focus to the next zone (pane list → preview → shadow) | Global |
| `Shift+Tab` | Cycle focus to the previous zone | Global |
| `Up` | Focus the previous card in the pane list | Pane list zone |
| `Down` | Focus the next card in the pane list | Pane list zone |
| `q` | Quit monitor | Global |

#### Pane Interaction

| Key | Action | Context |
|-----|--------|---------|
| `Enter` | Send an `Enter` keystroke to the focused tmux pane | Pane list zone |
| `Enter` | Send an `Enter` keystroke to the focused tmux pane | Preview zone |
| Any other key | Forwarded to the focused tmux pane (characters, Ctrl-combos, arrows, Escape) | Preview zone |
| `s` | Switch tmux focus to the focused pane (`tmux switch-client`) | Pane list zone |
| `i` | Show the task detail dialog for the focused agent pane (requires a task ID in the window name) | Pane list zone |
| `k` | Kill the focused pane after confirmation (`tmux kill-pane`) — or, when it is a [frozen]({{< relref "/docs/tuis/frozenagent" >}}) agent, drop its record and capture | Pane list zone |
| `n` | Pick the next ready sibling task for the focused agent pane | Pane list zone |
| `R` | Restart the task running in the focused agent pane. On a [frozen]({{< relref "/docs/tuis/frozenagent" >}}) agent it only says where restore and re-pick are: press `s` to switch to its viewer, then `R` or `P` there | Pane list zone |
| `L` | Open the log for the focused pane in a separate viewer | Pane list zone |
| `c` | Pick the shadow's concerns for the focused agent and copy the selected ones to the clipboard (inside the picker: `r` rejects a concern, `t` spins one off as its own draft task, `e` edits the outgoing payload before it is copied, `R` reviews the rejected list, `u` shows any lines that could not be parsed) | Pane list zone |
| `e` | Launch a shadow companion agent for the focused agent pane | Pane list zone |
| `E` | Launch a shadow companion agent, choosing the code agent and model first | Pane list zone |
| `Space` | Cycle the mark on the focused agent: unmarked → prioritized (`★`) → parked (`P`) → unmarked. Stored per user and shared across all your projects | Pane list zone |
| `P` | Hide or show parked **and frozen** agents in the pane list — one filter over both (in-memory, per monitor instance) | Pane list zone |
| `f` | Freeze the focused agent: its process ends, its output is captured and kept (confirms first) | Pane list zone |
| `Z` | Freeze every agent on this machine, across all projects and including parked ones (confirms, naming the count) | Pane list zone |
| `h` | Harvest the focused agent into the repository's [sitrep]({{< relref "/docs/workflows/sitrep" >}}) list, show what was captured, then offer to close it — **Close agent** for a live agent, **Drop** for a frozen one (which also deletes its capture), or **Keep**. The dialog names the outcome: `Harvested: N added, M existing`, `Nothing to harvest (<reason>)`, `Harvested: N added, M existing — output kept for sitrep review (<items>)` or `Nothing new to harvest (<reason>) — output kept for sitrep review (<items>)` when part of the output could not be read, or `HARVEST FAILED: <reason> — the agent is kept`, which offers no close. **Close agent** closes only the agent's pane and its shadow and scratchpad panes; when the agent was frozen, restored or restarted after the harvest, nothing is closed and `h` must be pressed again. A live `agent-sitrep` window is not harvested (`Sitrep agent — not harvested`); the dialog only offers to close it | Pane list zone |
| `S` | Open the [sitrep]({{< relref "/docs/workflows/sitrep" >}}) window of the focused agent's repository, or switch to it if it is already open | Pane list zone |

#### Monitor Controls

| Key | Action | Context |
|-----|--------|---------|
| `j` | Open the TUI switcher overlay | Global |
| `r` | Refresh the pane list and preview immediately | Global |
| `F5` | Refresh the pane list and preview immediately (alias for `r`, hidden in footer) | Global |
| `z` | Cycle the preview size through S / M / L presets | Global |
| `t` | Scroll the last-focused preview column (agent or shadow) to its tail (newest output) | Global |
| `a` | Toggle auto-switch mode (focus agents needing attention; prompts first, completed agents skipped) | Global |
| `M` | Toggle the multi-session view ON/OFF (see [Multi-session view](#multi-session-view)) | Global |

> **Note:** In the preview zone, every keystroke that is not handled by a global binding is forwarded to the tmux pane via `tmux send-keys`. Special keys (Enter, Escape, Backspace, arrows, Space, Delete, Home, End, PageUp/Down) and Ctrl-combinations are translated; regular characters are sent literally.

#### Mouse Interactions

| Action | Effect |
|--------|--------|
| Click a card in the pane list | Focus that card |
| Click inside the preview pane | Move focus into the preview zone |
| Scroll wheel | Scroll the focused zone |
| Click dialog buttons | Activate the action (Confirm/Cancel on kill, next-sibling, task-info dialogs) |

### Zone Model

Monitor uses a three-zone model. Focus lives in one of:

| Zone | Widget | Behavior |
|------|--------|----------|
| `PANE_LIST` | `VerticalScroll` of `PaneCard` widgets | Up/Down navigate between cards; Enter sends an `Enter` keystroke to the focused pane |
| `PREVIEW` | `PreviewPanel` inside a `ScrollableContainer` | All non-bound keys are forwarded to the focused pane; a fast-refresh timer (300 ms) updates the preview while this zone is active |
| `SHADOW` | A second `PreviewPanel` in the right-hand column | All non-bound keys are forwarded to the selected agent's **shadow** pane; the same 300 ms fast-refresh timer follows this column while it is active |

`Tab` and `Shift+Tab` cycle between these zones. The active zone is reflected in the widget borders and in the header label above each preview column, which shows a green `LIVE` badge for the zone that currently receives keystrokes.

The `SHADOW` zone is **skipped** by `Tab` unless the selected agent has a bound shadow companion *and* the side-by-side split fits: the shadow column is sized to the real shadow pane's width so its content renders unwrapped, and the split is suppressed when it would leave the agent column narrower than 40 columns. If the shadow disappears while the zone is focused, the column holds for a short grace window (2 refreshes) showing a `(shadow unavailable)` placeholder before falling back to `PREVIEW`; keystrokes are dropped — never redirected to the agent — while it is absent.

### Pane Classification

`discover_panes()` in `tmux_monitor.py` categorizes every window in the monitored tmux session:

| Category | Rule |
|----------|------|
| **Agent** | Window name starts with any prefix listed in `tmux.monitor.agent_window_prefixes` (default `agent-`) |
| **TUI** | Window name is one of the framework TUIs (board, codebrowser, settings, brainstorm, monitor, minimonitor, stats, syncer), a custom name listed in `tmux.monitor.tui_window_names`, OR starts with `brainstorm-` |
| **Other** | Anything that does not match the rules above (shells, logs, ad-hoc windows) |

Agent panes whose window name contains a task ID (e.g., `agent-t42-claudecode`) are linked to the corresponding task file — that is what powers the `i` (Task Info) and `n` (Next Sibling) shortcuts.

### Pane Order

The pane list is ordered by, in this precedence:

1. **tmux session** — panes are always grouped by session first, so a pane in a later session never rises above an earlier session's panes, however its name sorts. In the [multi-session view](#multi-session-view) this is what the `── <session_name> ──` divider rows follow.
2. **tmux window name**, compared **naturally** — runs of digits compare as numbers, not as text. So `agent-pick-2` precedes `agent-pick-9`, `agent-pick-10` and `agent-pick-20`, and a child task's window follows its parent's (`agent-pick-100`, `agent-pick-100_1`, `agent-pick-101`). The window *index* is deliberately not used here: it only records the order the windows were created in, whereas the name is what the cards display and what carries the task ID.
3. **window index, then pane index** — the tiebreak when two windows share a name, so the order is total and stable across refreshes. These also compare numerically.

Both `ait monitor` and [`ait minimonitor`]({{< relref "/docs/tuis/minimonitor" >}}) sort with the same key, so their lists cannot disagree. The order is not configurable.

### Agent Card Status Row

For a linked agent pane, the status row ends with two task-derived fields, in this order:

| Field | Form | Notes |
|-------|------|-------|
| Gate summary | `gates: 1/4 pass, 1 pending` | Omitted when the task declares no gates |
| Workflow phase | `phase: IMPLEMENT` | Omitted when no phase resolves |

Phase values are `PLAN`, `IMPLEMENT`, `POSTIMPL`, or an `unknown (…)` variant that names why the phase could not be determined (gate recording off, ledger-only, or waiting). A trailing `⏸` means the agent is waiting for input; it can appear on any phase, including an unknown one.

Both fields are **advisory** — nothing in the monitor is gated on them. Monitor renders the phase in its labelled form; [minimonitor]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-read-the-agent-list) merges the same two fields onto one label-free line to fit its narrower pane.

### Multi-session view

By default both `ait monitor` and [`ait minimonitor`]({{< relref "/docs/tuis/minimonitor" >}}) aggregate every active code agent across every aitasks tmux session on this tmux server into a **single unified list**. Each session is attributed to a project in this order:

1. **Session ownership.** `ait ide` records which project owns the session it starts or attaches to. That record lives on the session itself and disappears with it. When present, it decides the project outright, so a pane that has `cd`'d into another repository does not move the session.
2. **Pane vote.** For a session with no ownership record, the project that most of its panes' working directories sit inside (a directory with an ancestor containing `aitasks/metadata/project_config.yaml`). A tie goes to the alphabetically first project path, so the order in which tmux lists the panes never matters.
3. **Legacy variable.** If no pane is inside a project, the `AITASKS_PROJECT_<session>` tmux global environment variable.

`ait ide` never takes over a session that belongs to another project. If the configured session name is already in use by a different project, it stops without changing that session and tells you to start this project in its own session with `ait ide --session NAME`.

Press `M` inside either TUI to toggle the multi-session view ON/OFF for that TUI instance. The toggle is in-memory only and applies to the current TUI process; it is not persisted to configuration and is not shared with the other TUI (toggling `M` in the main monitor does not affect a running minimonitor, and vice versa).

**How each TUI renders the unified list:**

- **`ait monitor`** — groups agents belonging to the same session under a thin `── <session_name> ──` divider row, and prefixes each agent row with a short magenta `[project]` tag derived from the project-root basename. Title bar example: `tmux Monitor — 2 sessions · 5 panes · multi (attached: aitasks)  1 awaiting  2 done  1 idle`. Single-session title: `tmux Monitor — session: aitasks (5 panes)  1 idle`.
- **`ait minimonitor`** — groups agents belonging to the same session under a `── <session_name> ──` divider row; rows themselves stay in default color with no inline tag prefix (the narrow sidebar layout favors vertical scanning of window names). Title bar example: `multi: 2s · 5a 1 awaiting 2d 1 idle`. Single-session title: `aitasks  5 agents 2d 1 idle`.

**Status counters.** Both title bars carry up to three counters — `awaiting`,
`done` (compressed to `Nd` in minimonitor's narrow bar), and `idle`. Each is
omitted entirely when it is zero. The three partition the agents on the same
precedence the card badges use — waiting for input, then done, then idle — so
every agent is counted exactly once. An agent whose task is finished but which is
sitting on a prompt counts as `awaiting`, matching its `PROMPT` badge.

Panes with an `ASKED?` badge are not counted as `awaiting`. They get their own
term, `N asked?`: the number of panes that might hold a waiting question, not
the number of questions.

Agents that are no longer being watched sit outside that partition, in two
further terms: `N parked` and `N frozen` (`Np` and `Nf` in minimonitor's narrow
bar). They are disjoint from the three above and from each other — an agent that
is both frozen and carries a parked mark is counted once, as frozen — and both
are shown whether or not `P` (or the minimonitor's list filter) is hiding those
rows, which makes them the one place a hidden agent is still accounted for.

The full monitor's bar also shows `sitrep N now` while the [sitrep]({{< relref "/docs/workflows/sitrep" >}})
list of the monitor's own repository has open **Pick now** items. It is omitted
when there are none, when the repository has no sitrep list, and when the list
cannot be read.

**Cross-session focus from the main monitor:** pressing `Enter` on a pane that belongs to another session teleports the attached tmux client to that pane via `switch-client` + `select-window` + `select-pane`.

**Handoff between the two TUIs:** pressing `m` (lowercase) inside a minimonitor switches tmux focus to the main monitor window but does **not** alter the main monitor's multi-session flag. Each TUI's `M` toggle is independent — if you want both TUIs in the same mode, toggle each one.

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

The `XL_N` presets are **terminal-aware**: they compute the section height from the current terminal height so the pane-list always has room for N agent cards (2 lines each). Resizing the terminal while in an `XL_N` preset re-applies the sizing. A notification shows the new size label when you cycle.

### The shadow concern picker

`c` opens a checklist of the concerns in the newest [concern block]({{< relref "/docs/skills/aitask-shadow" >}}#the-concern-block) of the agent's [shadow]({{< relref "/docs/workflows/shadow-agent" >}}). Monitor and [minimonitor]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-pick-shadow-concerns) open the same picker, so everything below applies to both, except where the last part says otherwise. The steps for using it are in [How to Pick Shadow Concerns]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-pick-shadow-concerns).

#### Layout

From top to bottom: the **Concerns** title; a staleness warning, `⚠ These concerns may be stale — the agent has moved on` or `⚠ Freshness unknown — cannot tell whether these concerns are current`, when it applies; `⚠ N line(s) in this block could not be parsed — [u] inspect` when some marker lines yielded no concern; a context line (`N concern(s)`, or `N to address · M informational`, then `forward, reject, or spin off` and the block's round and time); the decision reminder; the list; the detail panel; the key hints; **OK** and **Cancel**.

The list is split into **Needs addressing** (concerns whose disposition is `blocking` or `follow-up`, and concerns with no disposition) and **Informational**, which is dimmed. The two headers appear only when both groups are present.

#### Rows

A row reads `mark  BADGE region  profile  body`:

- **Mark**: `□` unmarked, `✓` to forward, `✗` rejected (the row also dims), `»` to spin off. A row carries one of the four at a time.
- **Badge**: `HIGH` (red), `MED` (yellow) or `LOW` (dim). For a concern that priced itself, the badge shows the priority derived from its improve side, the strongest known magnitude there, rather than the one the shadow typed. When the two disagree a `≠` follows the badge, so both facts stay visible. A concern that priced nothing keeps its stated priority and never shows `≠`.
- **Region**: the part of the plan or code the concern targets, shortened with `…` when it does not fit. A concern with no region shows `(no region)`.
- **Profile**: the trade profile, below.
- **Body**: the concern text, without its `Improves:` / `Worsens:` / `Effort:` / `Disposition:` / `Verified:` trailer. The trailer is still forwarded.

When the one-line form cannot fit the region, the profile and at least 12 cells of body, the row switches to its multi-line form: mark, badge and region on the first line, the body on the second, and the profile on a third, with the body shortened with `…` to keep it to its line. A concern with no profile takes two lines in that form.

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

Forward a concern whose improve side touches something the change is obliged to deliver, or that is a pure win at low effort. Spin it off when it is real and net-positive but obliges nothing, or costs medium effort or more. Reject it when the worsen side is at least as large as the improve side. Below that size the key hints and the list keep the room.

#### Keys

| Key | Action |
|-----|--------|
| `↑` / `↓` | Move between concerns |
| `Space` | Mark the focused concern to forward (`✓`); press again to clear |
| `r` | Mark it rejected (`✗`); press again to clear |
| `t` | Mark it to spin off as its own draft task (`»`); press again to clear |
| `e` | Edit the clipboard payload of the concerns marked to forward. Refused when nothing is marked. In the editor, `ctrl+s` saves (an empty text is refused) and `Esc` returns without keeping the edit |
| `R` | Open the rejected list |
| `u` | Show the lines of the block that could not be parsed, with the raw block; `q` or `Esc` returns. With nothing unparsed it says so |
| `Enter` / **OK** | Confirm |
| `Esc` / **Cancel** | Cancel: nothing is copied or saved |

Setting one mark on a row clears the others. There are no keys that mark every row. At 30 columns and below, **OK** and **Cancel** are hidden and the key hints switch to a short form; 24 columns is the narrowest width the picker is built for. When the dialog's content does not fit 80% of the screen height, it uses the full height so the key hints stay visible.

Inside the picker these keys belong to the picker: monitor's own `r` (refresh), `t` (scroll to tail), `e` (launch a shadow) and `R` (restart task) do not reach monitor while it is open.

#### Rejected list

`R` lists what is recorded for this task in the shadow's [rejection store]({{< relref "/docs/skills/aitask-shadow" >}}#rejection-suppression): each entry shows its id and who recorded it (`picker` for a rejection, `spinoff` for a concern spun off into its own task), then the concern line. `Space` marks an entry to bring back, `Enter` hands the marks to the picker, and `q` or `Esc` closes the list without marks. Marks from several visits add up.

`R` opens no list when there is nothing to show. It reports `No previously rejected concerns for this task` for an empty store, and warns `No task id for this pane — rejection store unavailable` when the agent's window carries no task id. The second message tells you before you confirm that rejections made here cannot be kept.

#### What confirming does

Nothing is copied or saved until you confirm. Cancelling discards every mark, every un-rejection and any edit.

- **Forwarded concerns** go to the system clipboard: the line `I have some concerns: please verify them and if valid please address them`, a blank line, then each marked concern as `- [priority | region] body`, trailer included, in the block's order. The toast says `Concerns copied to clipboard.`, or `Edited payload copied to clipboard.` when your edit was used. When the forward marks changed after you saved an edit, the regenerated payload is copied and a warning says your edit was discarded. Nothing is typed into any pane.
- **Rejections** are added to the task's rejection store (`N concern(s) rejected — suppressed next round`), and un-rejections removed from it (`N concern(s) un-rejected`). The store always receives the concern's original text, never an edited payload.
- **Spin-offs** become draft tasks in `aitasks/new/`, each with the concern's priority, the `shadow-concern` label, and a follow-up link to the task under review (`followup_kind: review_finding`). Drafts claim no task number and commit nothing; finalize them with `ait create`. The toast lists the draft paths and a selector for the batch. Spun-off concerns are also recorded in the rejection store, so the shadow stops raising them. A concern already spun off for this task is skipped with a count. When the drafts are created but the store write fails, the warning says so: the concern will come back next round, and spinning it off again would duplicate the draft.
- **No task id.** When the agent's window has no task id, nothing is saved, and a warning names what was skipped (`Rejections not persisted`, `spin-off skipped`).
- **Store errors** are reported: `Rejection store busy — try again` when another writer holds it, and `Rejection store unusable — not retrying (…)` when it cannot be written at all.
- A second confirmation for the same task is refused while the first one's saving and drafts are still running.

#### Monitor and minimonitor

- **Row layout.** Minimonitor always uses the multi-line row form, because its companion pane is narrow. Monitor uses the one-line form and switches to the multi-line form only where the measured row is too narrow.
- **Staleness.** Both show the staleness warning inside the picker. Minimonitor also keeps a staleness banner in its own pane; monitor has none, so the picker is where monitor shows it.
- **Offers.** Minimonitor shows a toast for each fresh block of the agent it follows. Monitor marks every agent whose shadow has an unpicked block with `◆!` on its card, and shows the toast only for the selected agent.
  - The toast reads `Shadow raised N concern(s) — press 'c' to pick`. N counts the concerns that need addressing; informational ones are counted separately, as `(+M informational)` after `concern(s)`.
  - Minimonitor appends `(round N)` when the block carries a round header. Monitor's toast names no round; the picker's context line shows it.
  - Both append `(⚠ STALE — agent moved on)` when the agent has produced output since the shadow last read it, and `(⚠ freshness unknown)` when that cannot be told.
  - Each block is offered once. A new round is a new block, so it is offered again even when its concerns repeat the last round's.
  - A clean round raises no toast. A block whose concern lines cannot be parsed raises no toast either: minimonitor shows a warning once per shadow pane, and monitor keeps the `◆!` badge until **c** reports what went wrong. Monitor offers nothing for a parked or frozen agent.
- **Auto-recheck.** Minimonitor's auto-recheck loop pauses while the picker is open.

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
    # Optional — additional window names to classify as TUIs. The framework
    # TUIs (board, codebrowser, settings, brainstorm, monitor, minimonitor,
    # stats, syncer) are always classified regardless of this setting.
    tui_window_names:
      - my_custom_tui
  # Optional — auto-launch the syncer TUI alongside monitor when `ait ide`
  # starts the session. Default: false.
  syncer:
    autostart: true
```

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `tmux.default_session` | string | `aitasks` | Expected tmux session name. Monitor matches the current session against this and offers to rename if they differ. Write it as a single-line plain or quoted value. Other YAML forms (block scalars, flow mappings, or unquoted values YAML reads as a bool, number or date, such as `yes` or `0123`) make `ait ide` and the TUI switcher warn and use `aitasks`, and a frozen-agent restore that would have to create the session stops with that reason instead. |
| `tmux.default_split` | string | `horizontal` | How new panes are split when TUIs are launched from the switcher. |
| `tmux.prefer_tmux` | bool | `true` | Whether tmux-based workflows are the default for related commands. |
| `tmux.git_tui` | string | `lazygit` | Which git TUI the switcher targets for git windows. |
| `tmux.syncer.autostart` | bool | `false` | When `true`, [`ait ide`]({{< relref "/docs/installation/terminal-setup" >}}) opens a singleton [`syncer`]({{< relref "/docs/tuis/syncer" >}}) window inside the project session. |
| `tmux.scratchpad_position` | string | `bottom` | Where minimonitor's `o` opens the [scratchpad]({{< relref "/docs/tuis/scratchpad/reference" >}}#configuration): `top` or `bottom` of the followed agent's pane. Any other value means `bottom`. |
| `tmux.scratchpad_height` | int | `12` | Initial height of the scratchpad pane, in rows. A value that is not a whole number of at least 1 means `12`. |
| `tmux.monitor.refresh_seconds` | int | `3` | Pane list refresh cadence in seconds. |
| `tmux.monitor.idle_threshold_seconds` | int | `5` | Threshold for marking a pane as idle in the card view. |
| `tmux.monitor.capture_lines` | int | `200` (in the shipped config; `30` if the key is absent) | Number of lines of pane output the preview captures per refresh. |
| `tmux.monitor.agent_window_prefixes` | list | `["agent-"]` | Window-name prefixes that classify a pane as an agent. |
| `tmux.monitor.tui_window_names` | list | *(empty)* | Additional window names classified as TUIs, beyond the framework defaults (board, codebrowser, settings, brainstorm, monitor, minimonitor, stats, syncer) which are always classified. `brainstorm-*` prefix matches are also always included. |

All of these can be edited interactively via [`ait settings`]({{< relref "/docs/tuis/settings" >}}) → Tmux tab, which writes the same keys in `project_config.yaml`.

### Command-line Options

`ait monitor` is a thin wrapper around `monitor_app.py`. The underlying script accepts:

| Option | Default | Purpose |
|--------|---------|---------|
| `--session NAME` | Current tmux session | Explicit tmux session name to watch (bypasses auto-detection) |
| `--interval SECS` | `tmux.monitor.refresh_seconds` | Override the pane list refresh cadence |
| `--lines N` | `tmux.monitor.capture_lines` | Override the number of lines captured for previews |
| `--server-status` | — | List this tmux server's background status servers (pid, start time, version, the script each was started from) and exit |
| `--restart-server` | — | Stop this tmux server's background status server and make sure a fresh one is running, then exit. Add `--version V` to stop the server of another framework version: it is not restarted from this project, because its clients start a fresh one from their own framework files when they reconnect |

`ait ide` always passes `--session` with the configured default, which is why it never triggers the Session Rename Dialog.

Monitor and minimonitor normally share one background status server per tmux server and framework version, which scans every agent pane once per tick for all of them. Passing `--interval` or `--lines` makes that one instance scan on its own instead, because the shared server uses each project's `project_config.yaml` settings. See [How the Shared Status Server Works]({{< relref "/docs/tuis/monitor/how-to" >}}#how-the-shared-status-server-works).

The status server keeps running the code it started with. After changing the framework's monitor code in a checkout, run `ait monitor --restart-server`: open monitors and minimonitors reconnect to the fresh server automatically. `ait upgrade` does this by itself for the servers started from the project it upgrades. If a server does not stop, `--restart-server` reports its pid and starts nothing; end that process by hand, as described in [How to Restart the Shared Status Server]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-restart-the-shared-status-server).

### Session-Name Fallback Dialog

When monitor starts, it resolves which tmux session to watch using this decision logic:

1. If `--session NAME` was passed on the command line, use that name.
2. Otherwise, detect the current tmux session name from `$TMUX`.
3. Compare the detected name against `tmux.default_session` from `project_config.yaml`.
4. If the names match, proceed normally.
5. If they differ **and** the configured session does not already exist, open the `SessionRenameDialog` offering to rename the current session to the configured name.
6. If they differ **and** the configured session exists, proceed watching the current session without prompting.

**When the dialog fires:** inside a tmux session whose name does not match the configured default (typical when you ran `tmux` without `-s NAME`).

**What the dialog does:** offers a one-click rename of the current session to the configured name; you can also dismiss the dialog to keep the current name.

**How to avoid it:**

- Launch monitor via [`ait ide`]({{< relref "/docs/installation/terminal-setup" >}}), which always passes an explicit session name.
- Manually rename the session before launching monitor: `tmux rename-session -t "$OLD" "$NEW"`.

### Environment Variables

| Variable | Purpose |
|----------|---------|
| `TMUX` | Set by tmux when inside a session. Monitor reads it to detect the current session name. Without it, monitor refuses to launch outside of a tmux context. |
| `PYTHON` | Optional override for the Python interpreter used by the launcher (defaults to the shared `ait setup` venv). |
| `AITASKS_MONITOR_SERVER` | Set to `0` to make monitor, minimonitor and the App Linker scan the panes themselves instead of sharing the background status server. If that server cannot be reached, they scan themselves anyway. |
| `AIT_MONITOR_RESTART` | Set to `0` to stop `ait upgrade` from restarting the background status servers started from the upgraded project. |

### Related Commands and TUIs

| Command / TUI | Purpose | Reference |
|---------------|---------|-----------|
| `ait ide` | One-command launcher that starts/attaches to the configured tmux session and opens monitor | [Terminal Setup]({{< relref "/docs/installation/terminal-setup" >}}) |
| `ait board` | Kanban board for task management — target of the TUI switcher | [Board]({{< relref "/docs/tuis/board" >}}) |
| `ait codebrowser` | Code browser TUI — target of the TUI switcher | [Code Browser]({{< relref "/docs/tuis/codebrowser" >}}) |
| `ait settings` | Settings TUI — target of the TUI switcher; also hosts the Tmux tab for editing the configuration above | [Settings]({{< relref "/docs/tuis/settings" >}}) |
| `ait syncer` | Remote desync tracker for `main` and `aitask-data` — feeds the desync summary surfaced in the monitor session bar | [Syncer]({{< relref "/docs/tuis/syncer" >}}) |

---

**Next:** [Minimonitor](../../minimonitor/) — the narrow sidebar variant of monitor.
