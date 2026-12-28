---
title: "Feature Reference"
linkTitle: "Reference"
weight: 20
description: "Keyboard shortcuts, card layout, lifecycle, configuration and command-line options of ait minimonitor"
maturity: [stable]
depth: [advanced]
---

Minimonitor shares most of its behaviour with [`ait monitor`]({{< relref "/docs/tuis/monitor/reference" >}}).

### Keyboard shortcuts

The **followed agent** is the pane minimonitor follows in its own tmux window, normally the agent there; its card is pinned at the top of minimonitor's pane, and [The pinned card](#the-pinned-card) gives the rule. The **selected card** is the card focused in the list below it. Keys that act on the followed agent ignore which card is selected. When the pane gains focus with nothing in it focused, the first card of the list is selected; otherwise the focus stays where it was, or on the card you clicked.

| Key | Action | Acts on |
|-----|--------|---------|
| `Up` / `Down` | Move focus between the cards of the list | List |
| `Tab` | Move tmux focus to the followed pane (see [The pinned card](#the-pinned-card)), which can be a shell rather than the agent. A shadow, scratchpad, other companion or the [sitrep TUI]({{< relref "/docs/tuis/sitrep" >}}) is never chosen; with no such pane it warns `No agent pane in this window` | Followed agent (or another pane) |
| `Enter` | Send an `Enter` keystroke to the followed agent's pane, with the same choice of pane as `Tab` | Followed agent (or another pane) |
| `s` | Switch tmux focus to the selected card's window, landing on that window's minimonitor when it has one. A card from another session lands on the agent's own pane | Selected card |
| `i` | Show the task detail dialog for the selected card. Refused on a card that is not an agent | Selected card |
| `I` | Show the task detail dialog for the followed agent | Followed agent |
| `d` | Cycle the selected card's idle-detection mode, as `d` does in [monitor]({{< relref "/docs/tuis/monitor/reference" >}}#pane-interaction). Refused on a card that is not an agent | Selected card |
| `k` | Kill the followed agent after confirmation, with the same rule as monitor's [`k`]({{< relref "/docs/tuis/monitor/reference" >}}#pane-interaction): when no other pane is left in the window apart from monitors, minimonitors, shadows and scratchpads, the whole window closes, this minimonitor included. On a frozen agent, `k` drops its record and capture instead, and the confirmation says whether the drop is allowed and what the agent still needs ([Drop confirmation]({{< relref "/docs/tuis/frozenagent/reference" >}}#drop-confirmation)) | Followed agent |
| `n` | Suggest the lowest-numbered Ready sibling of the followed task (for a parent task, its first Ready child) or choose another from the same set, then launch it. When the followed agent is frozen, the dialog says it is kept and offers **drop frozen agent**, unticked, under the same rule as `p` | Followed agent |
| `p` | Pick any task by typing its number, then launch it or move it to a board column. The confirmation offers to kill the followed agent. When the followed agent is frozen it offers **drop frozen agent** instead, unticked. The drop runs only if the new agent's pane answers as running, with the same process, every half second for 5 seconds, and the frozen agent is still the one the dialog showed; otherwise the frozen agent is kept with a warning. Once dispatched, the drop harvests the agent into sitrep and deletes its kept capture | Followed agent |
| `e` | Launch a [shadow agent]({{< relref "/docs/workflows/shadow-agent" >}}) beside the followed agent | Followed agent |
| `E` | Launch a shadow agent, choosing the code agent and model first | Followed agent |
| `o` | Open a [scratchpad]({{< relref "/docs/tuis/scratchpad/reference" >}}) beside the followed agent. A task agent gets the task's saved pad, any other agent an unsaved one | Followed agent |
| `c` | Open the [shadow concern picker](#shadow-concern-picker-in-minimonitor) for the followed agent | Followed agent |
| `w` | Show the saved [plain-words description](#plain-words-description) of the followed agent's task. Its hint is `w:gist` | Followed agent |
| `O` | Show the [file overlaps](#file-overlaps) of the followed agent's task: which running tasks list the same files, and which files. Its hint is `O:overlap` | Followed agent |
| `L` | Arm or disarm the [auto-recheck loop](#auto-recheck-loop) | Followed agent |
| `Space` | Cycle the followed agent's [mark](#agent-marks): unmarked → prioritized (`★`) → parked (`P`) → unmarked | Followed agent |
| `f` | Freeze the followed agent: its process ends, its output is captured and kept (confirms first) | Followed agent |
| `Z` | Freeze every agent on this machine, across all projects and including parked ones (confirms, naming the count) | All agents |
| `F` | Open the [frozen viewers dialog]({{< relref "/docs/tuis/monitor/reference" >}}#frozen-viewers-dialog-f), as monitor's `F` does: every frozen agent on this machine, by project, with the state of its viewer; open or close the viewers you mark. Its hint is `F:frozen` | All agents |
| `h` | Harvest the followed agent into the repository's [sitrep]({{< relref "/docs/workflows/sitrep" >}}) list, show what was captured, then offer to close it, as monitor's [Harvest (h)]({{< relref "/docs/tuis/monitor/reference" >}}#harvest-h) does | Followed agent |
| `S` | Open the [sitrep]({{< relref "/docs/workflows/sitrep" >}}) window of the followed agent's repository, or switch to it if it is already open | Followed agent |
| `Shift+Left` / `Shift+Right` | Step the [list filter](#list-filter) back or forward | List |
| `Shift+Up` / `Shift+Down` | Jump to the previous or next project's agents in the multi-session view; wraps | List |
| `M` | Toggle the [multi-session view]({{< relref "/docs/tuis/monitor/reference" >}}#multi-session-view) for this minimonitor | List |
| `m` | Switch to the full monitor window, with the followed agent's card focused | Followed agent |
| `j` | Open the TUI switcher | Global |
| `x` | Collapse the [key hints](#key-hints) to one line, or expand them | Global |
| `H` | Open the full key help: every key with a short explanation, then a legend of the glyphs and colours on an agent's card | Global |
| `?` | Open the shortcut editor to rebind keys | Global |
| `q` | Quit minimonitor | Global |

Minimonitor has no `P` key. Parked and frozen agents are shown or hidden with the [list filter](#list-filter).

### Plain-words description

`w` opens the description a [shadow agent]({{< relref "/docs/skills/aitask-shadow" >}}#the-task-in-plain-words-t-tr) saved for the followed agent's task. The dialog title says when the description is out of date or cannot be checked, and a line under it says why and how to refresh it, in the same words as the board's [task detail]({{< relref "/docs/tuis/board/reference" >}}#plain-words-in-task-detail). The text is shown as written, never formatted. The arrow keys scroll it, and `Esc`, `q` or `w` closes it.

When there is nothing to show, minimonitor says why instead:

| Message | Meaning |
|---------|---------|
| `No saved description for t<id> — open a shadow (e) and type >t` | the task is active, and no description is saved for it. Minimonitor does not open the task file to say this; if the file cannot be read, `>t` stops and says why |
| `t<id> is no longer an active task — no saved description is kept` | the task was archived or deleted; archiving a task deletes its description |
| `Cannot check t<id>: <reason>. Fix that, then press w again` | no description is saved, and the task file could not be looked up, for example because two active task files share the number |
| `The followed agent has no task` | the agent's window name carries no task number |
| `No followed agent` | minimonitor has not found an agent in its own window |
| `Cannot tell which project this agent belongs to — try again in a moment` | the project of the agent's tmux session is not known yet |

The messages and the refresh line name the key bound to launching a shadow, `e` unless you rebound it.

### File overlaps

The mark at the right edge of an agent's card says whether its task and another running task list the same files. The files come from the tasks' [claims]({{< relref "/docs/commands/claims" >}}), which record the `## Files to change` list of each plan. The mark is advisory: it stops no agent and sends nothing to one.

#### The overlap mark

| Mark | Meaning |
|------|---------|
| none | The task's approved list and the approved lists of the other running tasks have no file in common |
| `?`, dim | Unknown. No shared file is confirmed, and one of these holds: this task or another running task has no fully approved list, a file is shared but one of the two tasks may have stopped, or there is no current scan |
| `⇄ t42`, yellow | One shared file |
| `⇄⇄ t42`, orange | 2 or 3 shared files, or a shared directory |
| `⇄⇄⇄ t42`, red | 4 or more shared files |

The shared files of all overlapping tasks are counted together, each file once, and a shared directory counts as one. The named task shares the most files, and on a tie it is the one with the lowest number. `+2` after it means that two more tasks share some. The level says how many files are shared, not how risky the edits are.

The mark is at the right edge of the card's last line, whichever that is, and never adds a line. When it does not fit beside the text, the line gives way in this order:

1. The gate summary is abbreviated, for example `3/5 pass` becomes `3/5`. On a title line the title is shortened, down to 12 columns.
2. `+N` is dropped, then the task number, which is never shortened, then all arrows but one.
3. The phase is shortened as described in [The phase and gate line](#the-phase-and-gate-line).

A card with neither a phase line nor a title carries the mark beside its name: a list card shows one coloured `⇄` or `?` there, and leaves out the time after the status when the name needs the room. In a pane too narrow for any name, the status is shortened. After a resize, a marked line is laid out for the new width at the next refresh.

A mark belongs to the task named on the card. A card keeps the task it first showed, so when the agent's window is renamed to another task, it shows `?`. The pinned card also keeps the project it was built for, and shows `?` when its session moves to another one. Parked, frozen and `other` list cards have no mark, and neither has the pinned card of a frozen agent. An agent whose window name never had a task number has none either.

#### When a mark is current

- A result counts for 30 seconds after its scan. When no newer one arrives, the mark turns to `?` at the next refresh after that.
- The [shared status server]({{< relref "/docs/tuis/monitor/reference" >}}#the-shared-status-server) scans once for all minimonitors. A minimonitor without a server that does this scans by itself, with the same result. A server that was running before a framework update is such a case until you run `ait monitor --restart-server`.
- Everything in [What a scan cannot tell you]({{< relref "/docs/commands/claims" >}}#what-a-scan-cannot-tell-you) holds for the mark too, above all that it shows what plans list and not what has been edited. Changing an approved plan turns its task's mark to `?`. Ticked checkboxes and the [closing notes]({{< relref "/docs/commands/claims" >}}#when-a-claim-changes) at its end do not. A file added during the work is not approved either: arrows stay, and an empty mark becomes `?`.

#### The overlap details

`O` opens the details of the followed agent's task. They come from the current scan; `O` never starts one. The dialog shows, as far as they apply:

- the state in words. For an unknown state it gives the reason;
- each overlapping task with its phase and the shared files. `agent open here` means that this minimonitor lists an agent on that task in the same project; without it, the task can still be running elsewhere;
- **Possible overlaps**, shared files that do not count for the mark because they are not approved in both lists or because one of the tasks may have stopped;
- the running tasks with no fully approved list, when they are the reason for `?`;
- the time of the scan.

At most 200 files are listed for each task. When there are more, the heading reads `Partial list: 200 of 201 shared files` and the last line says how many are left out.

When the followed agent now works on another task or in another project than the pinned card shows, the dialog names both and lists no overlaps. When that changes while the details are being read, it says that the agent changed. The arrow keys scroll, and `Esc`, `q` or `O` closes the dialog. With no agent, no task or no known project, minimonitor gives the same messages as for [`w`](#plain-words-description).

### Agent list

From top to bottom the pane shows an optional session bar, the followed agent's pinned card, an optional shadow staleness banner, the auto-recheck loop line while the loop is armed, an optional filter line, the list, and the key hints.

#### Session bar

The session bar is hidden unless `tmux.minimonitor.session_bar` is `true`. When shown, it carries the same counters as monitor's session bar, in their narrow form; see [Multi-session view]({{< relref "/docs/tuis/monitor/reference" >}}#multi-session-view). Monitor has no counter for [file overlaps](#file-overlaps). Here `2⇄` after the agent count means that two agents have an overlap, the followed agent included, in the colour of the highest level. It is left out when there are none, and a long session name is shortened to keep it visible. `Not inside tmux` is shown whatever the setting.

#### The pinned card

The followed agent's card is pinned above the list and is not repeated in it. The followed pane is the first pane in minimonitor's window, in tmux's pane order, that is not minimonitor itself, a shadow, a scratchpad, another companion or the sitrep TUI. Beyond those exclusions it does not check what runs in a pane, so the followed pane is normally the agent, but a shell placed before the agent's pane is followed instead, and `Tab`, `Enter` and the keys that act on the followed agent act on it. The card's header reads `── this agent · <session> ──`, or `── this window · <session> ──` when the window was not classified as an agent window when the card was built. The header and the window name on the card are not redrawn when the window is renamed later. While the window is not classified as an agent window, the card shows no mark, and the keys that act on the followed agent, such as `k`, `n`, `e` and `c`, warn instead of acting. When the session is named `aitasks`, the name of the project directory is shown instead, because many projects use that session name. A narrow pane drops the session first, then the rule glyphs.

The pinned card shows the window name with its agent prefix, the mark, the workflow phase and the [overlap mark](#the-overlap-mark). Under the name it shows the task title, dimmed, when the window name carries a task ID and the task file can be read. The name and the title take up to two lines each, and the second line ends in `…` when the text is longer. It shows no state dot, idle-detection glyph, shadow marker or gate summary. When the phase does not fit the pane's width, its word is shortened with `…` and its glyph stays; in a pane too narrow for that, only the glyph is shown. A frozen followed agent shows `frozen MM-DD HH:MMZ` (the freeze time, in UTC) followed by its sitrep state when it has one. A narrow pane drops the time first, then the word `frozen`, then shortens the sitrep state with `…`. In a pane only a few columns wide, the sitrep state can disappear as well.

#### List cards

The list holds every other agent, then an `other (N)` section for other panes, in the [pane order]({{< relref "/docs/tuis/monitor/reference" >}}#pane-order) monitor uses. Only the `other` section has a header; the agents above it have none. In the multi-session view each session's agents follow a `── <session_name> ──` divider, and inside the `other` section each session's panes follow one too. Status badges, dot colours, the `<t>` time and the shadow marker mean what they mean on monitor's [agent cards]({{< relref "/docs/tuis/monitor/reference" >}}#agent-cards). Minimonitor never shows `◆!`. Instead, once the shadow's newest concern block is complete, one character follows `◆`:

| Character | Meaning |
|-----------|---------|
| `1` to `9` | That many concerns need addressing. Informational concerns are not counted |
| `+` | Ten or more concerns need addressing |
| `0` | The review found nothing to address |
| `?` | A block is there, but the card cannot read it, for example because it is cut off at the top or its markers are malformed. To read it, switch to that agent with `s` and press `c` in the minimonitor there. A yellow `?` that stays on every card with a shadow means the concern count is not available: run `ait monitor --restart-server` |

The character's colour says whether the feedback is still current: the same colour as the agent's name when the block was written after the agent last changed, red when the agent has changed since (the feedback is stale), and yellow when that cannot be told yet. The colour does not say how serious the concerns are; the concern picker in that agent's own minimonitor shows it. While the shadow is still writing a block, or has written none, `◆` stands alone. When the shadow's pane is narrower than 24 columns, a block's fences can wrap out of what the card reads. The card then keeps the character it last read, red if the feedback was stale and yellow otherwise, until it reads a block again or the capture shows a different round being written.

While the [auto-recheck loop](#auto-recheck-loop) is armed for an agent, `∞` and a status character follow:

| Mark | Meaning |
|------|---------|
| `∞·` | Armed: watching the agent, or waiting for the shadow to settle |
| `∞→` | Sending a request, a recheck or a `>ct`, to the shadow |
| `∞…` | A recheck was sent; waiting for the shadow to read the new output |
| `∞!` | Armed, but the request is on hold. The minimonitor where the loop was armed says why |
| `∞?` | Armed, with a status this version does not know |
| yellow `-` | Whether a loop is armed cannot be told |

A card that shows `◆` and no loop mark has no loop armed. The mark only reports the loop: `L` arms and disarms it in that agent's own minimonitor.

A live agent's card has up to three lines:

1. `<mark> <dot> [◆[<c>][<loop>]] <≈ or => <name>  <status>`, where `<c>` is the concern character and `<loop>` the loop mark described above. The name is the window name without the agent prefix that classified it, shortened with `…` when it does not fit.
2. The task title, dimmed, when the window name carries a task ID and the task file can be read.
3. The workflow phase and gate summary, merged onto one line without labels.

The [overlap mark](#the-overlap-mark), when there is one, ends the last of these lines.

Parked, frozen and other cards:

- **Parked**: `P <name>  parked`.
- **Frozen**: the mark, a bold cyan `F`, the name, then `frozen` or the agent's sitrep state, and the title line when the task has one.
- **Other**: `○ <window name>  <current command>`, with no prefix removed from the window name; a name too long for the pane is shortened with `…`.

#### The phase and gate line

The phase is shown as a glyph and a word:

| Phase | Glyph |
|-------|-------|
| `PLAN` | `◔`, dim |
| `IMPLEMENT` | `◕`, green |
| `REVIEW` | `◊`, magenta |
| `POSTIMPL` | `◉`, umber |
| `DONE` | `✓`, blue |
| `unknown (rec off)`, `unknown (ledger)`, `unknown ⏸`, `unknown?` | `◌`, dim |

The unknown forms are the narrow spellings of monitor's `unknown (gate recording off)`, `unknown (ledger only)`, `unknown ⏸` and `unknown (agent unresolved)`; see [Agent Card Status Row]({{< relref "/docs/tuis/monitor/reference" >}}#agent-card-status-row). A trailing `⏸` means the agent is waiting for input. A trailing `?` means the code agent in the pane could not be identified, and `~` that the framework has no prompt markers for that code agent, so the phase comes only from the gate runs recorded in the task; monitor spells these `(agent unresolved)` and `(no prompt markers)`.

The phase comes first, then ` · ` and the gate summary, for example `◕ IMPLEMENT ⏸ · 1/4 1p`. Either half can be empty: a task that declares no gates shows only the phase, and a task whose phase does not resolve shows only the gate summary. The line is left out only when both are empty.

When the line does not fit, it gives way in this order:

1. The gate summary is abbreviated, for example `1/4 pass, 1 pending, 1 failed` becomes `1/4 1p 1f`.
2. The phase word is shortened; the glyph stays.
3. The phase is dropped.
4. The abbreviated gate summary is shortened.

#### Scrolling

The list opens at the top. Once it is scrolled to its end, by the wheel, the scrollbar or a key, it stays at the bottom as cards appear, disappear or grow a line. Scrolling up releases that pin and keeps the position; reaching the end again sets it again. A [filter](#list-filter) step and a project jump with `Shift+Up` / `Shift+Down` release it too.

### Lifecycle

A minimonitor opens when a framework launch adds it beside a new agent, or when you start it yourself. It usually closes with the agent beside it, and otherwise once it is alone in its window.

#### When one opens

Framework routes that open an agent window add a minimonitor beside the agent: launches from the board, `ait trails`, the code browser, brainstorm, the syncer, the sitrep TUI and the TUI switcher, monitor's `n` and `R`, minimonitor's own `n` and `p`, restoring or re-picking a [frozen]({{< relref "/docs/tuis/frozenagent" >}}) agent, opening a frozen agent's viewer with [`F`]({{< relref "/docs/tuis/monitor/reference" >}}#frozen-viewers-dialog-f), agent crews, and `ait ide`, when it recreates a frozen agent's viewer or gives a viewer that lost its minimonitor a new one. The git TUI window opened from the TUI switcher gets one too.

Such a launch adds no minimonitor when:

- `tmux.minimonitor.auto_spawn` is `false`;
- the window name starts with none of `tmux.minimonitor.companion_window_prefixes` (default `agent-` and `create-`);
- the window is a TUI window: a framework TUI, a name in `tmux.monitor.tui_window_names`, or a `brainstorm-` window;
- the window already has a monitor or minimonitor, running or still starting;
- the window already holds 3 or more panes other than monitors, minimonitors, shadows and scratchpads;
- another minimonitor is being added on the same tmux server and does not finish within 2 seconds.

The git TUI window skips the prefix and TUI-window checks but still follows `auto_spawn`. **Shift+M** in the TUI switcher, which adds a minimonitor beside any TUI, skips those checks as well, and ignores `auto_spawn`. The sitrep window gets one whatever `auto_spawn` and its window name say. Opening a shadow or a scratchpad never adds one.

Started by hand, `ait minimonitor` refuses to run in a window that already has a monitor or minimonitor, printing `A monitor is already running in this window. Exiting.` When it cannot tell whether the other monitor is still running, it prints `Could not classify the monitor marker on <pane> … Exiting.` and also exits.

#### Closing when its agent exits

When a framework route adds a minimonitor, shadow or scratchpad beside an agent, it sets up a cleanup on the agent's pane for the moment the agent's process exits. It can do so only when it identified the agent's pane. Because the cleanup belongs to that pane, a minimonitor you start by hand beside such an agent closes with it too. Beside an agent that never got one, such as an agent you started yourself and gave no shadow or scratchpad, the minimonitor closes only as described in [Closing when it is alone](#closing-when-it-is-alone). When the agent exits:

1. Every shadow and scratchpad pane bound to the agent is closed, in any window of the session.
2. If no other pane is left in the window apart from monitors, minimonitors, shadows and scratchpads, the window's monitors and minimonitors are closed. A shell, another agent or a frozen agent's viewer pane keeps them open.
3. The agent's own pane is closed.

The cleanup does nothing when the pane that exits is a frozen agent's viewer. It runs when the agent's process exits, however it ends. It does not run when the pane itself is closed, as `k` and harvest's **Close agent** do. Both close the agent's shadows and scratchpads themselves, and `k` closes the whole window under the rule in its [key row](#keyboard-shortcuts). A minimonitor either of them leaves behind closes as described in [Closing when it is alone](#closing-when-it-is-alone).

Closing a frozen agent's viewer, with `F` or with `q` in the viewer, closes its bound shadows and scratchpads too, and the minimonitor the framework started in its window, unless a pane other than shadows, scratchpads, monitors and minimonitors is left there. The exact rule is in [What Close removes]({{< relref "/docs/tuis/monitor/reference" >}}#what-close-removes).

#### Closing when it is alone

A minimonitor also closes itself when it finds itself alone in its window, for instance after the last other pane was killed. It checks on its refreshes, which come every `tmux.monitor.refresh_seconds` (3 seconds by default, or the `--interval` value), and on the refreshes a key triggers, starting 5 seconds after it opens. It closes when two consecutive checks find no other pane in the window. Any other pane, of any kind, resets the count, and so does a check that could not list the window completely. A pane tmux keeps open after its process exited counts as another pane, so an exited agent's pane that stays open keeps the minimonitor open. A minimonitor whose window cannot be read stays open.

This applies to a minimonitor started by hand too, including one in a window with no other pane, so a long `--interval` or checks that fail keep it open longer.

### Auto-recheck loop

`L` arms the loop for the followed agent. While armed, the loop types a one-line request starting `refetch and recheck round N:` into the shadow's input and submits it each time the followed agent has finished a round of work that the shadow has not read yet, so the shadow reviews the new output. The `round N` part is left out when the round is not known. It also asks for a [triage of a costly review](#automatic-triage), unless you turn that off.

- **Agents.** The followed agent and its shadow must both be Claude Code, Codex CLI or OpenCode.
- **When it rechecks.** The followed agent must be waiting for input with output the shadow has not read, on 3 consecutive refreshes. At least 45 seconds pass between two rechecks. The loop never fires while the [shadow concern picker](#shadow-concern-picker-in-minimonitor) is open.
- **Arming.** `Auto-recheck loop armed — press 'L' again to disarm` confirms it. When the loop cannot be armed, a message starting `Auto-recheck unavailable` says why, for example `Auto-recheck unavailable: no shadow pane — press 'e' to launch one`. For a followed agent the loop does not support, the message names the supported agents: `Auto-recheck unavailable for '<agent>' — the recheck loop supports claude, codex, opencode`. `L` again disarms it with `Auto-recheck loop disarmed`.

While armed, a line above the list shows the loop's state. A minimonitor that lists this agent shows a short form of the state on the agent's [card](#list-cards):

| Line | Meaning |
|------|---------|
| `⟳ auto-recheck ARMED` | Watching the followed agent |
| `⟳ waiting for shadow to settle` | A request is due, but the shadow is still busy |
| `⟳ auto-recheck: delivering…` | Sending the request |
| `⟳ recheck #N sent — waiting for shadow` | Sent; waiting for the shadow to read the new output before the next round |
| `⟳ triage sent — waiting for shadow` | `>ct` was sent, and the review it is for is still the newest block |

When the loop holds a request, the line shows one of these, and a notification `Auto-recheck loop holding: <message>` gives the full reason:

| Line | Meaning |
|------|---------|
| `⟳ holding: shadow scrolled back — scroll it down or press q there` | The shadow pane is in tmux scroll-back. Nothing was typed. Scroll to the bottom or press `q` in it and the request goes out |
| `⟳ holding: shadow pane mode unreadable — will retry` | Whether the shadow pane is scrolled back could not be read. Nothing was typed. The loop tries again on a later refresh |
| `⟳ holding: shadow frozen — restore it to resume` | The shadow is frozen. Nothing was typed |
| `⟳ holding: shadow run unreadable — will retry` | Which agent process runs in the shadow pane could not be confirmed. Nothing was typed. The loop tries again on a later refresh |
| `⟳ holding: shadow showed a dialog — will retry` | The text was typed, but the shadow showed a dialog before the Enter, which the Enter would have answered. No Enter was sent. If the text is still in the shadow's input, submit or clear it there: the loop sends nothing new while the shadow's input holds text |
| `⟳ holding: shadow pane unreadable — will retry` | The text was typed, but the shadow pane could not be read before the Enter. No Enter was sent. If the text is still in the shadow's input, submit or clear it there, as for the dialog hold |
| `⟳ holding: Enter withheld (shadow in tmux mode) — check its composer` | The shadow pane was scrolled back between the text and the Enter. The text waits in the shadow's input: submit or clear it there |
| `⟳ holding: Enter withheld (shadow mode unreadable) — check its composer` | Whether the pane was scrolled back could not be read before the Enter. Submit or clear the text in the shadow |
| `⟳ holding: Enter withheld (shadow composer changed) — check its composer` | The shadow's input held more than the request text, for instance text you typed there. Nothing was submitted |
| `⟳ holding: Enter withheld (composer unprovable) — check its composer` | Minimonitor could not confirm the shadow's input holds exactly the request text. Nothing was submitted |
| `⟳ holding: triage withdrawn, Enter withheld — check its composer` | You opened the concern picker, or confirmed it, after `>ct` was typed. It waits in the shadow's input: clear it, or submit it if you still want the triage |

A hold on a `>ct` ends by itself when the review it is for is settled: you confirmed the picker for it, a triage of it is on the screen, a newer review replaced it, or the followed agent has moved on. When the text may still be in the shadow's input, the line also stays until that input is empty or the shadow is working.

The loop disarms itself, with `Auto-recheck loop disarmed: <message>`, when the followed agent's pane or the shadow pane is gone, when the shadow's agent has no readiness detection, when the request text could not be written or submitted, when the text is not in the shadow's input, when the shadow's agent process changed before the Enter, or when it cannot confirm the Enter reached the shadow. When the Enter could not be sent, or every Enter left the text where it was, the message reads `request text left in the shadow composer — submit or clear it there manually`: the text waits in the shadow's input, so submit or clear it there. When the Enter's arrival could not be confirmed, the message says the request may or may not have been submitted; check the shadow's input. A message ending `(not recorded)` means the event could not be written to the loop log.

#### Automatic triage

When the shadow finishes a review with at least one costly concern, the armed loop types `>ct` into the shadow and submits it, so a [cost-benefit triage]({{< relref "/docs/skills/aitask-shadow" >}}#cost-benefit-triage) is ready when you pick. When that `>ct` is on its way or already sent, the toast that announces the concerns ends `or wait: the loop asks for a cheaper triage (>ct)`.

- **Setting.** `tmux.shadow_loop_auto_triage` in `project_config.yaml`, or the Tmux tab of [`ait settings`]({{< relref "/docs/tuis/settings" >}}). The default is `true`; `false` leaves only the rechecks. It is read each time the loop is armed.
- **Which reviews.** Each review once, identified by its round header. The review must be complete, with its review label and round header readable. The shadow must have read the followed agent's latest output, and the review must have been made after the agent last changed. Which concerns are costly is defined under [Cost-benefit triage]({{< relref "/docs/skills/aitask-shadow" >}}#cost-benefit-triage).
- **Reviews left alone.** A review that was on the shadow's screen when you armed the loop, one whose picker you confirmed, and one that is already triaged. If the shadow's screen could not be read when you armed, only a review made after that counts as new.
- **Your own actions win.** The loop sends nothing while the picker is open. Opening it, or confirming it, also stops a `>ct` that is on its way.
- **Rounds.** A triage is not a review round: `#N` stays as it is, and the 45-second pause between rechecks does not start with it.

#### The loop log

Each disarm the loop makes by itself, and each hold, is recorded in `~/.config/aitasks/review_loop_events/`, or the directory named by `AITASKS_REVIEW_LOOP_LOG_DIR`, one file per minimonitor. While a hold lasts, the same reason for the same kind of request is recorded once. Disarming with `L` is not recorded. The 20 newest files are kept. Each line is a JSON record of the event: its time, kind, reason code, the followed and shadow agents, the shadow pane, session, window, loop state, rounds sent, project root, the kind of request (`recheck` or `triage`) and the delivery's pane-mode and Enter readings. `--loop-log` prints each as the time, `HOLD` or `DISARM`, the message, then those fields.

`ait minimonitor --loop-log [N] [--dir DIR]` prints the newest N events (default 20) and exits, from any shell. It prints `(no review-loop events recorded)` when there are none.

### List filter

`Shift+Right` steps the filter forward through these stops and `Shift+Left` steps back; both wrap:

| Stop | Agents shown | Other section |
|------|--------------|---------------|
| `all` | Every agent | Shown |
| `active` | Agents that are neither parked nor frozen | Shown |
| `PLAN`, `IMPLEMENT`, `REVIEW`, `POSTIMPL`, `DONE` | Live agents whose workflow phase is exactly that phase; agents with no task or no resolved phase are hidden. `DONE` lists agents whose task is archived and whose workflow run recorded that it reached its end, packed tasks included | Hidden |
| `inactive` | Parked and frozen agents | Hidden |
| `starred` | Agents with a prioritized mark (`★`), frozen ones included | Hidden |

A live agent whose mark changes from parked to prioritized is listed under `starred` from the first refresh that captures it again, never as a parked card; a frozen one is listed at once. The pinned card is never filtered. Each step shows `Filter: <stop>`, and while the filter is not `all` a line above the list reads `filter: <stop>` followed by the two filter keys. The session bar's counters are not filtered.

The filter is shared by every minimonitor on the tmux server: a step in one moves them all, usually within one refresh, and a minimonitor that opens later starts with it. A minimonitor connected to the [shared status server]({{< relref "/docs/tuis/monitor/reference" >}}#the-shared-status-server) reads the shared value only when the status server, which looks at it on each of its own refreshes, reports a value other than the one shown. When the status server has not reported the value for about two refreshes, or the minimonitor runs without it, the minimonitor reads it on every refresh. The other minimonitors change their filter line without a notification. The filter is kept on the tmux server and is lost when that server exits. When a step cannot be written to the tmux server, `Filter could not be shared — following the shared filter` warns, and the pane takes the shared value at its next read; while tmux cannot be read either, the pane keeps the filter it shows. A minimonitor that has not read the shared value yet waits up to 5 seconds before applying a step, then steps from its own value. Pressing `q` right after a step waits up to 5 seconds for the step to be shared before quitting, or up to 10 seconds when the step was itself still waiting for the shared value; a filter key pressed during that wait cancels the quit with `Quit cancelled — the filter changed`. When the wait runs out or the step fails to be shared while it waits, minimonitor stays open and warns `Filter not shared with the other minimonitors — press q again to quit anyway`; pressing `q` again, during the wait or after it, quits.

### Key hints

The key hints at the bottom of the pane list the keys and their actions. `x` collapses them to one line, `x:keys H:help`, or only the keys when that does not fit, and expands them again.

The mode is shared by every minimonitor on the tmux server: `x` in one moves them all. The change is written to the tmux server, and each other minimonitor takes it when it next reads the value there, usually within one refresh: like the [list filter](#list-filter), it reads when the shared status server reports a different mode, or on every refresh without the status server. A new read starts only when the previous one has been answered, so a minimonitor whose read is still waiting on tmux takes the change later. The other minimonitors change their band without a notification. The shared mode is kept on the tmux server and is lost when that server exits. When `x` cannot write it there, `Key-hint mode could not be shared with the other minimonitors` warns; the pane keeps its new mode until a read of the server returns a valid shared mode, which it then takes.

`x` also saves the mode per user as `minimonitor_key_hints: collapsed` or `full` in `aitasks/metadata/userconfig.yaml`. That saved value is the mode a minimonitor starts with, and keeps while the tmux server holds no shared mode. A minimonitor that starts while the server does hold one shows its saved mode until a read of the server returns a valid shared mode, then switches to that mode. A read that fails, or finds no valid mode, leaves the shown mode as it is. Following another minimonitor's change never rewrites the saved value. A missing, unreadable or unknown saved value means `full`.

`H` opens the full key help, whatever the hints show.

### Shadow concern picker in minimonitor

`c` opens the same picker as monitor's, for the followed agent: see [The shadow concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker). Minimonitor always lays its rows out in the multi-line form, keeps a staleness banner in its own pane, offers each fresh concern block of the followed agent with a toast, and pauses the auto-recheck loop while the picker is open; the differences are listed in [Monitor and minimonitor]({{< relref "/docs/tuis/monitor/reference" >}}#monitor-and-minimonitor).

### Agent marks

`Space` marks the followed agent. The store, its key, expiry and what a parked mark changes are described in [Agent marks]({{< relref "/docs/tuis/monitor/reference" >}}#agent-marks). In minimonitor a prioritized agent is also listed under the `starred` [filter](#list-filter), a parked agent stays in the list as a parked card under the `all` filter, and a followed agent that is parked is still captured, so its pinned card stays live.

### Configuration

Minimonitor reads `aitasks/metadata/project_config.yaml`:

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `tmux.minimonitor.auto_spawn` | bool | `true` | Whether framework launches add a minimonitor beside a new agent window ([When one opens](#when-one-opens)). |
| `tmux.minimonitor.width` | int | `40` | Width of the minimonitor pane, in columns. |
| `tmux.minimonitor.companion_window_prefixes` | list | `["agent-", "create-"]` | Window-name prefixes that get a minimonitor on launch. |
| `tmux.minimonitor.session_bar` | bool | `false` | Show the session bar at the top of the pane. |
| `tmux.monitor.*` | | | The agent prefixes, TUI names, idle threshold, idle-detection default and refresh interval, as in [monitor's configuration]({{< relref "/docs/tuis/monitor/reference" >}}#configuration). |

The key-hint mode is a per-user setting; see [Key hints](#key-hints).

### Command-line options

| Option | Purpose |
|--------|---------|
| `--session NAME`, `-s NAME` | tmux session to watch. Without it, the current tmux session, or `tmux.default_session` outside tmux |
| `--interval SECS`, `-i SECS` | Refresh interval in whole seconds, instead of `tmux.monitor.refresh_seconds`. That instance then scans the panes by itself instead of reading the [shared status server]({{< relref "/docs/tuis/monitor/reference" >}}#the-shared-status-server) |
| `--loop-log [N] [--dir DIR]` | Print the newest N [auto-recheck loop](#the-loop-log) events and exit |
| `--despawn-all [--dry-run]` | Stop every minimonitor on the tmux server and exit, wherever it runs: beside a code agent, beside another TUI, or started by hand in a shell |
| `--respawn-all [--existing-only] [--dry-run] [--stagger SECS] [--wait SECS]` | In code-agent windows only, restart every minimonitor in its own pane, then add one to each agent window that has none, and exit |

Both act on every session of the tmux server, and neither touches an agent, a frozen agent's viewer, a shadow, a scratchpad or a full monitor. A code-agent window is one whose name starts with `agent-`, or one that holds a frozen agent.

`--despawn-all` closes the pane of a minimonitor that was started as a companion. For one started by hand in a shell, it stops the minimonitor and then closes that shell's pane, but only when every check passes:

- the minimonitor was the shell's only job and ran in the foreground;
- the minimonitor has really exited;
- the same shell is back at its prompt with no job at all;
- another live pane is still in the window, so the window stays open;
- at the moment of the close, tmux still sees the same shell process and the same set of live panes in the window.

A shadow or scratchpad pane is never closed this way (`helper`). When a check fails the shell is kept, and the output line says why: `background` (the minimonitor ran in the background), `ambiguous_job` (the shell has job control off, as after `set +m`, so a foreground job cannot be told from a background one), `other_jobs`, `last_pane`, `not_idle` (the shell did not come back to an empty prompt, or started a new job), `guard_refused` (the pane or its window changed just before the close) or `unreadable`. A minimonitor that is its pane's own process, with no shell around it, is only stopped (`process_only`).

Text you type at that shell's prompt between the minimonitor exiting and the close is lost with the pane. A background job started at that prompt in the interval between the last check and the close is not seen either, and ends with the shell.

Shells already left idle in code-agent windows, for example by an earlier despawn, are listed as `IDLE_SHELL` lines and never closed.

`--respawn-all` restarts a minimonitor inside its own pane, so the pane keeps its place, its size and the window's focus. It leaves a minimonitor beside another TUI running as it is, and skips one started by hand. Adding to a window without one follows the same rules as a launch: `tmux.minimonitor.auto_spawn`, `tmux.minimonitor.companion_window_prefixes` and the three-pane limit of the project the session belongs to. A session that belongs to no project is skipped.

It acts only on a window that holds a code agent: a frozen agent, or a pane running a supported code agent, either as the pane's own process or as the foreground job of the shell in it. An agent running in the background of a shell does not count, nor does a floating pane. A window with only a shell left in it, for example after its agent exited, is reported `no_agent`: its minimonitor is not restarted and none is added. The agent is checked again right before each restart and each addition, so an agent that exits during the run gets `no_agent` or `agent_gone`. A minimonitor the run adds always goes to the window's right edge at full height.

A restart runs only while the pane is unchanged since the run read the window: it still holds the same minimonitor process, or, for a minimonitor that exited while tmux kept its pane open, that pane is still exited. Otherwise it is skipped with `target_changed` (the pane was replaced before that check) or `not_restarted` (the pane changed just before the restart). `respawn_failed` means tmux could not start the minimonitor again.

| Option | Purpose |
|--------|---------|
| `--existing-only` | Restart the minimonitors that are running and add none |
| `--dry-run` | Print what would happen and change nothing. It makes the same agent, crowding and last-pane decisions as a real run. The count of windows to add to is an upper bound, because the project's launch rules are applied only on a real run, and a shell's close is decided again after its minimonitor has stopped |
| `--stagger SECS` | Pause between starts. Default 0.5 |
| `--wait SECS` | How long to wait for the restarted minimonitors to come up. Default 60 |

Each line of output names one pane and its `session:window`: `DESPAWNED` (with `pane_closed` or `shell_kept:<reason>` for a minimonitor started by hand), `RESTARTED`, `SPAWNED`, `SKIPPED` with a reason, `IDLE_SHELL`, or `UNVERIFIED` for a restart that did not come up within the wait or a minimonitor that did not stop (`stop_unconfirmed`). The reasons for not adding a minimonitor are `no_agent`, `agent_gone`, `no_project`, `present` (one is already there), `crowded` (the three-pane limit), `unreadable`, `auto_spawn_off`, `prefix` (the window name has no companion prefix, or names a TUI), `lock` (another spawn held the window), `not_in_window`, `split_failed`, and `spawn_refused` when the launch gave no reason. The last line is a `SUMMARY` of the counts. The exit status is 1 when tmux cannot be read, a restart is unverified or a stop is unconfirmed.

The environment variables `AITASKS_MONITOR_SERVER`, `AITASKS_AGENT_MARKS_FILE` and `AITASKS_AGENT_MARK_TTL_DAYS` apply as in [monitor]({{< relref "/docs/tuis/monitor/reference" >}}#environment-variables), and `AITASKS_REVIEW_LOOP_LOG_DIR` moves the [loop log](#the-loop-log).
