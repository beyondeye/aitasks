---
title: "Feature Reference"
linkTitle: "Reference"
weight: 20
description: "Keybindings, columns, the Directions and Frozen tabs, request results, timing and launch details of the sitrep TUI"
maturity: [experimental]
depth: [advanced]
---

## Keybindings

Every key below can be rebound. Press **?** for the in-place editor, or open
[Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}). See
[Shortcut scope](#shortcut-scope) for the scope each screen uses.

A key whose condition does not hold is hidden from the footer and does nothing.
**r** and the request keys are greyed out instead (shown, but disabled) while
their own run or request is in progress. While a dialog is open, none of the
keys below apply.

The exception is a selected frozen agent, on the **Frozen** tab or in its
details. There `v`, `t`, `r` and `k` are always shown, whether or not the sitrep
agent runs and also outside tmux. When one cannot run, a word in brackets after
its label says so, such as **Review frozen (offline)**, and pressing the key
shows the full reason. [Keys on a frozen agent](#keys-on-a-frozen-agent) lists
the words.

### Main list

| Key | Footer label | Action | Shown when |
|-----|--------------|--------|------------|
| `Enter` | Details | Open the highlighted item's details; on the **Directions** tab, the direction's details, or the items in no direction; on the **Frozen** tab, the agent's details | An item row, a direction row, the "in no direction" line or a frozen agent is highlighted |
| `d` | Show done / Hide done | Show or hide the **Recently done** and **Dismissed** groups; showing moves the highlight to the first of them | Not on the **Directions** or **Frozen** tab |
| `l` | Q&A log | Open the Q&A log | Always |
| `s` | Situation | Show or hide the situation text | Not on the **Directions** or **Frozen** tab |
| `f` | Labels; **Find agent** on the **Frozen** tab | Open the label filter; on the **Frozen** tab, the search for an agent | Some task in the list has a label, or a filter is on; not on the **Directions** tab. Always on the **Frozen** tab |
| `F` | Clear filter; **Clear find** on the **Frozen** tab | Clear the label filter and the "in no direction" view; on the **Frozen** tab, the search | One of them is on; not on the **Directions** tab. On the **Frozen** tab, while a search is on |
| `→` | Next tab | Show the next tab; after **Frozen** comes **All** again | Always |
| `←` | (hidden) | Show the previous tab; before **All** comes **Frozen** | Always |
| `r` | Refresh | Collect new wrap-ups, run the crash check, then re-check the list | Always; greyed out while a run is in progress. With a frozen agent selected it reads **Refresh (running)** instead |
| `x` | Dismiss | Dismiss the item, with a reason | The item is open or unknown |
| `p` | Pick | Launch `/aitask-pick` for the item's task, or switch to its running agent window | An open task item that names a task of this repository; for a crash-recovery item, only the `crashed` and `orphan` categories |
| `b` | Board | Show the item's task in the board | The item names a task of this repository |
| `z` | Trails | Show the item's task in `ait trails`; on a direction, the direction's tasks marked in one of its trails ([The Directions tab](#the-directions-tab)) | The task is known to be in at least one trail, or a direction row is highlighted |
| `P` | Push cmd | Show the push command, with a Copy button | The item is a push reminder |
| `R` | Restore | Restore `todo.md` / `qa.md` from the last good copy | One of them cannot be read |
| `A` | Respawn agent | Start the sitrep agent again beside the TUI | The agent is not running |
| `t` | Triage | Request: `>t c<N>`; on a frozen agent, for the item its next step names | The agent runs, and the item is an open triage or unparsed-output review item. Always with a frozen agent selected |
| `v` | Review frozen | Request: `>a <record id>` for the selected frozen agent | A frozen agent is selected |
| `k` | Drop agent | Drop the selected frozen agent, after a confirmation | A frozen agent is selected |
| `a` | Ask agent | Request: `>q c<N> <question>` (asks for the question first) | The agent runs, and an item is highlighted |
| `w` | Situation text | Request: `>w <direction>` | The agent runs, and the item's context names a direction (a line of work that several items belong to), or the item is a crash-recovery item: then it types `>w crashed-agents` |
| `T` | Trail refresh | Request: `>tr c<N>` | The agent runs, and the item is an open watch that refresh checks through its trail |
| `n` | What now | Request: `>n` | The agent runs |
| `N` | Pick advice | Request: `>p` | The agent runs |
| `i` | Priorities | Request: `>i` | The agent runs |
| `D` | Summarise | Request: `>d <direction>` for the highlighted direction; `>d` on the "in no direction" line or when there is no direction yet | The agent runs and the **Directions** tab is shown |
| `j` | (hidden) | TUI switcher | Always |
| `?` | Keys | Shortcut editor | Always |
| `q` | Quit | Quit | Always |

`x`, `p`, `b`, `z`, `P` and the item requests `t`, `a`, `w`, `T` are also
hidden while `todo.md` cannot be read. All request keys are hidden when the TUI
does not run in a pane of the aitasks tmux server. Neither applies to `v` and
`t` on a frozen agent, which stay shown and say why they cannot run.

### Item details

| Key | Footer label | Action | Shown when |
|-----|--------------|--------|------------|
| `Enter` | Open | Open the highlighted link | The links list has focus and a link that can be opened is highlighted |
| `Tab` | Text/links | Move the focus between the text and the links list | Always |
| `Escape` | Back | Close the details | Always |
| `r` | Refresh | As on the main list | As on the main list |
| `x` `p` `b` `z` `P` | | As on the main list, for this item | As on the main list |
| `t` `a` `w` `T` `n` `N` `i` | | As on the main list, for this item | As on the main list |
| `v` | Review frozen | Request: `>a <record id>` for a frozen agent the **Frozen** line names; with several, a picker opens first | The agent runs and the details show a **Frozen** line |

On a details screen, `z` uses the highlighted trail row; with none highlighted
it opens the task's only trail, or a picker when there are several.

### Direction details

| Key | Footer label | Action | Shown when |
|-----|--------------|--------|------------|
| `Enter` | Open | Open the highlighted item's details, or show the direction's tasks in the highlighted trail | The links list has focus and an item or trail row is highlighted |
| `Tab` | Text/links | Move the focus between the text and the links list | Always |
| `Escape` | Back | Close the details | Always |
| `z` | Trails | As `Enter` on a trail row; with no trail row highlighted, the direction's only trail, or a picker when there are several | Always |
| `D` | Summarise | Request: `>d <direction>` | The agent runs |
| `n` | What now | Request: `>n` | The agent runs |
| `N` | Pick advice | Request: `>p` | The agent runs |
| `i` | Priorities | Request: `>i` | The agent runs |

### Frozen agent details

| Key | Footer label | Action | Shown when |
|-----|--------------|--------|------------|
| `Enter` | Open | On the **Next** row, start the step it names; on an item, open its details | The links list has focus |
| `Tab` | Text/links | Move the focus between the text and the links list | Always |
| `Escape` | Back | Close the details | Always |
| `v` | Review frozen | Request: `>a <record id>` | Always |
| `t` | Triage | Request: `>t c<N>` for the highlighted item, or on the **Next** row for the item it names | Always |
| `r` | Refresh | As on the main list | Always |
| `k` | Drop agent | Drop the agent, after a confirmation | Always |

The keys that act on one item, such as `a` and `x`, are on that item's own
details. `Escape` there, or a finished `x`, returns to the agent.

### Keys on a frozen agent

| Key | Word after the label | Means |
|-----|----------------------|-------|
| `v` `t` | `offline` | The sitrep agent is not running, or the TUI is not in tmux |
| `v` `t` | `busy` | Another request is being delivered |
| `v` `t` `k` | `checking` | The agent is being checked again. Wait, then read the label: the key may work, or another word of this table may take its place |
| `v` | `n/a` | The saved output cannot be reviewed, or the state of its review is unknown |
| `t` | `n/a` | The next step, or the highlighted item, is not a linked wrap-up question or review case that is open |
| `r` | `running` | A collect-and-re-check run is in progress |
| `k` | `dropping` | A frozen agent is being dropped |
| `k` | `harvest first` | The harvest does not cover the saved output |
| `k` | `not finished` | The agent still needs something; the message names it |
| `k` | `n/a` | Whether it may be dropped, or whether it is finished, is not known |

### Source viewer

| Key | Footer label | Action | Shown when |
|-----|--------------|--------|------------|
| `m` | Rendered/raw | Switch between rendered Markdown and the raw text with line numbers | A Markdown source that opened without an error |
| `Escape` | Back | Close the viewer | Always |

### Q&A log and Q&A entry

| Key | Footer label | Action |
|-----|--------------|--------|
| `Enter` | Open | Open the highlighted entry (in the log) or item (in an entry) |
| `Tab` | Text/links | Move the focus between the text and the links (in an entry) |
| `Escape` | Back | Close the screen |

### Dialogs

Dialogs have no footer; `Escape` cancels each of them.

| Dialog | Keys and buttons |
|--------|------------------|
| Dismiss | A reason field (required; `Enter` confirms), **Dismiss** / **Cancel** |
| Confirm (restore, restart the agent) | The confirm button / **Cancel**; the focus starts on **Cancel** |
| Push command | **Copy** / **Close** |
| Label filter | `Space` checks a label, `Enter` applies; **Apply** / **Clear** / **Cancel** |
| Ask | A one-line question field (`Enter` asks), **Ask** / **Cancel** |
| Trail picker | `Enter` on a trail opens it; **Cancel** |
| Frozen agent picker | `Enter` on an agent asks the sitrep agent to review it; **Cancel** |
| Find a frozen agent | One field: the whole window name, the task (`t42` or `42`) or the record id; empty shows all agents (`Enter` finds). **Find** / **Cancel** |
| Drop a frozen agent | **Drop** / **Cancel**; the focus starts on **Cancel** |
| Direction trail | **Open trail** / **Cancel**; the focus starts on **Cancel** |
| Request to type yourself | **Copy** / **Close** |
| Result panel | **Close** |

A click in any list only selects the row; `Enter` opens it.

## Shortcut scope

| Screen | Scope |
|--------|-------|
| Main list (and the app-level keys shown on item and frozen agent details) | `sitrep_tui` |
| Item details | `sitrep_tui.detail` |
| Direction details | `sitrep_tui.direction` |
| Frozen agent details | `sitrep_tui.frozen` |
| Source viewer | `sitrep_tui.viewer` |
| Q&A log | `sitrep_tui.qa` |
| Q&A entry | `sitrep_tui.qa_entry` |

The dialogs have no scope of their own. The pick dialog is the shared agent
command dialog of the other TUIs. A rebind of `p`, `b`, `P`, `x`, `r`, `t`, `a`,
`T` or `i` changes the key the items' **How** lines name. A rebind of `D` changes
the key the **Directions** tab's empty line and its messages name. A rebind of
`v`, `t`, `r` or `k` changes the key a frozen agent's next step names.

**What now** is on `n`, **Pick advice** on `N` and **Priorities** on `i` by default. A
shortcut you saved on one of those three keys keeps it. For example, with Pick advice saved
on `n`, `n` still sends `>p`, and What now moves to the default key of the
action you rebound, here `N`. When that key is in use too, the request has no
key: the TUI says so when it starts, and you type its code (`>n`, `>p`, `>i`) in the
agent or bind it with `?`. When both shortcuts belong to this TUI, the
shortcut editor marks them as a collision until you rebind one.

**Review frozen** on `v` moves the same way when a shortcut you
saved in `sitrep_tui` or `shared` takes `v`. It also moves when you saved an
**Item details** shortcut (`sitrep_tui.detail`) on `v`: it then goes to the
default key of that details action, for example `Escape` after you put Back on
`v`. When that key is in use too, in the TUI or on the item details (`Enter`
there is **Open**), it has no key: the TUI says so when it starts, and you type
`>a` in the agent. An Item details shortcut never moves `n`, `N` or `i`,
which also work on the main list.

A **Frozen agent details** shortcut (`sitrep_tui.frozen`) on `v` counts too:
**Review frozen** leaves `v`, and has no key when the freed key is in use
elsewhere, as `Escape` is. After an Item details shortcut moved it to `Escape`,
that key still means **Back** on a frozen agent's details. Press `Enter` on the
**Next** row there, or type `>a` in the agent.

**Drop agent** on `k` is never moved to another key. When a shortcut you saved
takes `k`, it has no key: the TUI says so when it starts, and you bind it with
`?`. `Enter` on a **Next** row that reads **Ready to drop** still drops the
agent. No other key is moved or unbound this way.

## The main list

### Header

The header is two one-line rows. On a narrow pane a row's end is cut with `…`.

The **title row** is `Sitrep · <repository root>`.

The **status row** is `<state> · read HH:MM:SS · <agent>`, followed by
`· refreshed HH:MM ok` once a collect-and-re-check run has finished:

- `<state>`: `no items yet`, or `N items · M open in Now` (`1 item` for one). While the done and
  dismissed groups are hidden it adds `· N done, M dismissed hidden`. While a
  label filter is on it adds `· filtered by: <labels> · N hidden (F clears)`,
  and while the "in no direction" view is on, `· in no direction (F clears)`.
  The counts cover only the items of the active tab.
- `read`: the time of the last read of the list.
- `<agent>`: `agent: running`, `press A: agent not running`, or
  `agent: unknown` (the tmux query failed, or the TUI does not run in a pane of
  the aitasks tmux server).

When the agent is not running or its state is unknown, or the last run had
errors (`refreshed HH:MM with errors`), those parts move to the start of the
status row, in that order, and the row turns to the warning colour. That keeps
them on screen when the row is cut. On a very narrow pane the row can still cut
the second of the two; the agent's state stays, because it comes first. Hovering
the status row shows its full text in a tooltip, wrapped to the pane's width.
When the wrapped text is taller than the pane, for example with a label filter
on many labels, the tooltip shows only part of it.

When `todo.md` cannot be read and no good copy was read earlier, `<state>` is
`store unusable`.

### Situation

Between the header and the tabs, the **Situation** panel shows each direction's
situation text under the direction's name in bold. Its top edge is titled
`Situation · N directions` (`1 direction` for one), where N counts the
directions that have text. The panel takes at most six rows, its titled edge
included, and scrolls past that.
`s` hides or shows it, and it is hidden on the **Directions** and **Frozen**
tabs.

### Tabs

The row above the column header holds one tab per item type, each with the
number of its open items, then the **Directions** tab with the number of
directions, and last the **Frozen** tab with the number of this repository's
frozen agents. An item tab's count includes items the label filter hides. It
leaves out done, dismissed and unknown items, but the tab still lists the
unknown ones. The **Directions** count is followed by `!` while a direction is
`STALE` or `unknown`. The **Frozen** count is followed by `!` when the agents
could not be listed, or when the last full check found one that is not known to
be finished. That check runs only while the tab or an agent's details are shown;
the count itself is always kept up to date.

| Tab | Shows |
|-----|-------|
| All | Every item |
| Triage | Triage questions, unparsed-output reviews and other questions |
| Tasks | Tasks to pick (of this repository, of another project, or without a task reference), push reminders and other actions |
| Recovery | Crash-recovery items, every category |
| Watches | Watches, whether or not a re-check follows their trail |
| Directions | The work directions, not items ([The Directions tab](#the-directions-tab)) |
| Frozen | The frozen agents of this repository, not items ([The Frozen tab](#the-frozen-tab)) |

Done, dismissed and unknown items are in the tab of their kind: a question in
**Triage**, an action or a task in **Tasks** (a crash-recovery item in
**Recovery**), a watch in **Watches**. Inside a tab the groups, `d` and the label
filter work as on **All**. A tab with no item to show lists the single line
`Nothing in <tab>.`. Clicking a tab shows it.

On a narrow pane the labels get shorter, so that every tab stays on the row:
`Tri 3`, then `Tri3`, then one character and the count (`A` All, `?` Triage,
`T` Tasks, `R` Recovery, `W` Watches, `D` Directions, `F` Frozen), such as `?3`. When even
that row is wider than the pane, each tab gets an equal share of the row, and a
count too wide for its share is cut to nines and a `+` (`T9+` in a 30-column
strip). The `!` of the **Directions** and **Frozen** tabs is never cut; beside it
the count can shrink to `+` alone (`F+!`). Every tab stays visible
and clickable down to 30 columns.

The active tab lasts until you quit the TUI. It is never saved in the list.

### Groups

In this order: **Now** (stored as *Pick now*), **Next**, **Waiting**, then
**Recently done** and **Dismissed** while `d` shows them. Each group heading
shows its count, `(0)` included.

### Columns

| Column | Shows |
|--------|-------|
| Item | The item id (`c<N>`) |
| Checked | `—` (never checked), `just now`, `Nm ago`, `Nh ago`, `Nd ago`, `Ny ago`, `long ago`; `invalid` for an unreadable time, `future` for one more than a minute ahead. For a crash-recovery item it is the age of its evidence: the crash check and the re-check write it only when the evidence changes |
| Pri/Eff | The task's priority as `hi`, `mhi` (medium-high), `med`, `mlo` (medium-low) or `lo`, then its effort as `hi`, `med` or `lo` (any other value cut to three letters, an empty one `?`), e.g. `mhi/med`; `—` when the task file is not found; blank for an item that names no task of this repository |
| Created | The task's `created_at`: `HH:MM` when it is today (`today` for a date without a time), `MM-DD` in the current year, `YYYY-MM-DD` otherwise; `—` when the file is missing or has no `created_at`, `?` when it cannot be read; blank for an item that names no task of this repository |
| What to do | The item's "What to do" line (below), cut to the pane's width |

### What to do

Each item gets one "What to do" line (the list column and the first line of its
details) and one "How" line (in its details). They depend on the item's kind
and state. The keys named are the default ones; a rebind changes them.

| Item | What to do | How |
|------|-----------|-----|
| Open triage question | `Triage <task>'s wrap-up: decide which closing notes become actions or watches` | `t` sends `>t c<N>`; typing `>t` in the agent triages every open wrap-up |
| Open unparsed-output review | `Review unparsed agent output …` | `t` sends `>t c<N>` |
| Open priority question | `Decide how much t<N> matters`, followed by ` — out of date: <what changed>` when its assessment no longer holds | `i` goes through the priority questions with the agent (`>i`) |
| Other open question | `Decide: <title>` | `a` asks the agent (`>q c<N> …`) |
| Open task of this repository | `Pick t<N> (status: …): …` | `p` launches `/aitask-pick`, `b` shows it in the board |
| Open task of another project | `Pick <project>#<N> …` | Run `/aitask-pick` in that project |
| Open task without a task reference | `Pick: <title>` | Pick it with `/aitask-pick <id>` |
| Open push reminder | `Do: <title>` | Push it yourself; `P` shows the command; a re-check closes it once the commit is on the remote |
| Other open action | `Do: <title>` | Do it yourself; `x` dismisses it with a reason |
| Open crash-recovery item, `crashed` | `Recover: <title> — crashed · <evidence>` | `p` launches `/aitask-pick <N>` (reclaim, then the crash-recovery survey). Do not `git restore` / `git stash` the tree: the crashed agent's work may survive in it |
| Open crash-recovery item, `orphan` | `Recover: <title> — orphan · <evidence>` | `p` launches `/aitask-pick <N>`, or `b` shows it in the board |
| Open crash-recovery item, `stale_lock` | `Recover: <title> — stale_lock · <evidence>` | Check the holder, then release the lock yourself: `ait lock --unlock <N>` (shown, never run). `r` re-checks it once the lock is gone: done when the task is no longer `Implementing`, otherwise it becomes an orphan |
| Open crash-recovery item, other outcome | `Recover: <title> — <outcome>` | `b` shows the task in the board, `a` asks the agent |
| Open watch checked through a trail | `Waiting on: <title> — nothing to do now` | `r` re-checks its trail; `T` has the agent refresh the trail (`>tr c<N>`) |
| Other open watch | `Waiting on: <title> — nothing to do now` | Refresh does not check it; `a` asks the agent, `x` dismisses it |
| Done / dismissed | `Done: <title>` / `Dismissed: <title>`, with the outcome | Nothing to do |
| Unknown, re-checkable | `Unknown — needs a re-check: <title>` | `r` re-checks it |
| Unknown, not re-checkable | `Unknown — needs a re-check: <title>` | `a` asks the agent to look at its sources, or `x` dismisses it |

A crash-recovery item that becomes unknown uses the **Unknown, re-checkable**
row. That happens when its task's lock is now held on another host (outcome
`other_host · …`) or by a holder whose liveness cannot be checked (`unknown ·
…`). Its title and survey still describe the earlier crash.

A parent task's next-sibling item uses the **Open task of this repository** row:
`p` launches `/aitask-pick <P>`, which offers the parent's children. Its title
ends with ` ⟶ next: ` and the recommendation, followed in brackets by where it
came from (`agent`, `agent, re-checked` or `mechanical`) and when it was
evaluated. The recommendation is a child, `none available` (the brackets then
name the pending children with their status or blockers, or the agent's reason
for naming none), or `unverified`: no child could be
confirmed pickable and a check did not finish, such as an unreadable child file
or a cross-repo status that did not answer in time. A `check incomplete:` note
names lower-numbered children whose checks did not finish. A task item that
existed before the record keeps its own title in front of ` ⟶ next: `. An
action, question or watch about the parent is left as it is, with no
recommendation. Type `>ns t<P>`
to the agent to evaluate it again.

The **How** lines name the request keys even while the agent is not running;
in an item's details and on its row, the keys themselves appear only once it runs.

## The Directions tab

A work direction groups the items that serve one line of work; the sitrep agent
proposes the directions and their order when you type `>d`
([Work directions and implementation trails]({{< relref "/docs/workflows/sitrep" >}}#work-directions-and-implementation-trails)).
The tab lists them in their confirmed rank order, the unranked ones after them
by name, with two lines per direction:

| Column | Shows |
|--------|-------|
| # | The rank, or `-` when the direction has none |
| Fresh | `current` (the summary still matches what it was written from), `STALE` (something changed since), or `unknown` (not checked yet, or an input could not be read) |
| Checked | When the freshness last changed, as in the item list (`—`: never checked) |
| Items | The direction's items that are not done or dismissed |
| Next | The direction's next step (an item or a task), `—` when none |
| Direction | The direction's title, or its name when it has no title |

The second line is the direction's summary. For a `STALE` direction it is the
first reason the re-check found instead, in words, such as
`task archived: t2298`. A direction that only its items name, with nothing saved
for it yet, reads `STALE` with `never summarised`. A reason this version does
not know is shown as its code.

The last line counts the items that are not done or dismissed and belong to no direction. `Enter` on it
shows the **All** tab with only those items; `F` or a tab switch shows all of
them again. With no direction yet, the tab shows `No directions yet — press D
to ask the agent to propose them (>d).`

The situation text is hidden on this tab; each direction's details show it.

### Direction details

The title is `Direction: <title> (<name>)`. The body shows **Rank**,
**Freshness** (with when it was checked), **Next**, **Items** (those not done
or dismissed, and in all), **Trails** (how many are linked), **Record** when nothing is saved for
the direction yet, then the **Summary**, the **Drift** reasons and the
**Situation** text. The links list holds the direction's items that are not done or dismissed, grouped
**Now**, **Next** and **Waiting**, then one `Trail: <handle>` row per linked
trail, or `No linked trail — D asks the agent to re-summarise (>d <name>)`.

### A direction in its trail

`z` (or `Enter` on a trail row) opens one of the direction's linked trails in
`ait trails` with the direction's tasks marked and what must land before them.
The marked tasks are those of the direction's items that are not done or dismissed. A task of a project
whose name the trails viewer cannot take (such as one with capital letters or a
dot) is left out. When that happens, or when none of the open items has a task
to mark, a dialog says so before anything opens:

| Dialog line | Means |
|-------------|-------|
| `<N> refs not sendable.` | N of the tasks are not marked; the list below names them |
| `No task to highlight.` / `Old highlight stays;` / `h in trails clears it.` | The trail opens without new marks. A tab of `ait trails` that already marks another direction keeps those marks until you press `h` there |

**Open trail** checks the list again first. When the direction changed while
the dialog was open, the dialog comes back with `The direction changed while
this was open.`, or, when nothing limits the marks any more, a message asks you
to press `z` again. When the list cannot be read, nothing opens. A direction
with no linked trail opens nothing and names the `>d <name>` request.

## The Frozen tab

The tab lists this repository's [frozen agents]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}),
the one frozen longest first. The sitrep agent's own session is left out. For the
steps from a frozen agent to its drop, see
[How to Process a Frozen Agent End to End]({{< relref "/docs/tuis/sitrep/how-to" >}}#how-to-process-a-frozen-agent-end-to-end).

The line above the list reads `Frozen agents (N)`, followed by
`find “<text>”: N matches` during a search and by `checking…` until a check
started since you opened the tab has finished. Each agent has up to three lines:

| Line | Shows |
|------|-------|
| First | The window name, the task id and the freeze time, then `Drop:` (`eligible`, `harvest first` or `?`) and `Finished:` (`yes`, `no` or `?`) |
| `Task:` | The task's id and title, with its status and `archived` in brackets. Left out when the agent has no task |
| `Needs:` | What the agent still needs, or `nothing`; then `Next:`, the next step with its key and the word that says why the key cannot run |

### What an agent's details show

| Field | Values |
|-------|--------|
| Task, Frozen, Record | The task, the freeze time and the record id |
| Output | `kept`; `empty — no text was saved`; `gone` |
| Harvest | `harvested, with its items linked`; `harvested, without item links`; `not harvested`; `not needed — there is no saved text` |
| Review | `not started`; `part-way`, with the lines read and the notes saved; `done`, with the time and the items it wrote; `out of date`, when the agent was frozen again or its output changed since the review |
| Triage | `nothing to triage`; `open`; `answered` |
| Decisions | `none open`; `open` |
| Drop | `eligible — the harvest covers this capture`; `eligible — there is no saved text to lose`; `harvest first`; `unknown` |
| Processing | `finished`; `not finished — needs …`; `unknown` |

A field that could not be checked shows `?` and the reason.

**Drop** and **Processing** are separate facts; "capture" in their texts is the
saved output. The first `eligible` text says that the harvest ran over exactly
this output. It does not say that the output was reviewed, or that all of its
text was kept. The second is shown when the output is empty and when it is gone.

### When an agent is finished

**Processing** reads `finished` only when all of this holds:

- the harvest covers the saved output, or the output is empty and needs none;
- the output is reviewed, and neither it nor the freeze has changed since;
- every item the harvest linked is done or dismissed;
- no question or action from the session is open, or has an unknown state;
- nothing else is unknown: every field above could be checked, the agent has a
  task or a usable window name to tell its items by, and no undecided item is
  listed under **May belong to this agent**.

When one of the first four fails, it reads `not finished` and names what is
needed. Losing the harvest's record after a finished review, for example, makes
the agent `not finished` again, and its next step is **Harvest**. When the last
one fails, it reads `unknown`, also when something is known to be missing.

When the saved output is gone, **Drop** is `eligible`, the review cannot be
confirmed and **Processing** stays `unknown`. An agent whose output is empty
needs no harvest, and can still be reviewed.

### Next steps

The agent has one next step at a time. The first row of this table that applies
is the one shown:

| Step | When | `Enter` on it |
|------|------|---------------|
| Wait | A restore, a drop or a harvest is using the agent | Shows the reason |
| Refresh | The harvest's record of this output cannot be read, or names no list or another list | As `r` |
| Nothing to do here | Something else is unknown that no step here can clear; the row gives the reason. Also shown last, when all that is left is an item that may belong to this agent, or a saved output that is gone | Shows the reason |
| Start the review | The output was not reviewed, and no progress is saved | As `v` |
| Resume the review | A review of this output was started and has saved progress | As `v` |
| Review again | The review is out of date | As `v` |
| Harvest | The review is done, but the harvest does not cover this output | As `r` |
| Triage `c<N>` | A linked item is open, and is still the wrap-up question or review case the harvest wrote | As `t` |
| Inspect `c<N>` | Another linked item is not decided: its state is unknown, or it was renamed or changed to another kind, so `t` cannot triage it | Opens the item |
| Decide `c<N>` | A question or action from the session is open | Opens the item |
| Inspect `c<N>` | The state of a question or action from the session is unknown | Opens the item |
| Ready to drop | Everything is reviewed, decided or handed off | As `k` |

A review that you accept can close the linked triage items as well, so a step can
be skipped.

### The items of an agent

Below the **Next** row, the details list the items that concern the agent:

| Group | Holds | Keeps the agent unfinished |
|-------|-------|----------------------------|
| Linked by the harvest | The wrap-up questions and review cases the harvest tied to this freeze | While one is open or unknown |
| Needs a decision | Questions and actions from the session that are open or whose state is unknown | Yes |
| May belong to this agent | Items that name the same task or window, with nothing that ties them to this freeze | Its processing reads `unknown` until you decide them |
| Tracked elsewhere | Tasks to pick, watches and priority questions. They stay in the list after the drop | Never |

### What an unknown means

These reasons can appear on the tab, in an agent's details and in the drop
dialogs. Two that only the dialogs show are under
[Drop confirmation]({{< relref "/docs/tuis/frozenagent/reference" >}}#drop-confirmation).

| Reason shown | What to do |
|--------------|------------|
| A restore, drop or harvest holds this agent | Wait for it to end |
| Something changed while this was read | Nothing; the next check reads it again |
| The harvest receipt cannot be read, its item links cannot be read, it does not name its sitrep store, or it names another one | Press `r` |
| The harvest receipt's item links are damaged | Press `r`. When the damage stays, run `./.aitask-scripts/aitask_sitrep_harvest.sh record <record id> --force` |
| The sitrep list is missing from a store that was in use | Run `./.aitask-scripts/aitask_sitrep_todo.sh restore todo`, which brings back the last good copy |
| The sitrep list cannot be read | Press `R` on the main list |
| An item may belong to this agent | Open it under **May belong to this agent**, then decide or dismiss it |
| An item of this agent is no longer in the list | Nothing here can confirm it; check the saved output yourself before a drop |
| The saved output is gone | It cannot be reviewed any more. Drop the agent from a monitor or `ait frozenagent` |
| The saved output, the review's findings or the record of the finished review cannot be read | Check the file and its permissions. A review stops while its findings cannot be read |
| The list of agent sessions cannot be read | Check the file and its permissions ([Framework sessions]({{< relref "/docs/development/framework-session" >}})). No frozen agent can be checked until it reads |
| The agent changed, because it was restored and frozen again | Nothing on the tab: the next check reads the new freeze. In a dialog, close it and open it again |
| The check failed | Wait for the next check, or open the dialog again. If it stays, read the saved output yourself before a drop |
| This is the sitrep agent's own session | Nothing to process; the sitrep agent is never harvested or reviewed |
| The agent has no task and no usable window name | Its items cannot be told apart from others; look for them in the list yourself |
| The agent is no longer frozen, belongs to another repository, or its repository cannot be found | Nothing to process here |

### Dropping from the TUI

`k` drops only an agent whose **Drop** is `eligible` and whose **Processing** is
`finished`. An unfinished agent can be dropped from `ait monitor`, a minimonitor
or `ait frozenagent`.

The dialog names the agent, its record id and its task, repeats the **Drop** and
**Processing** lines, and says that the saved output is deleted and the items
stay in the list. After you confirm, the agent is checked once more. Nothing is
dropped when one of these differs from what the dialog was opened on: the freeze
(the agent was restored or frozen again), the saved output, the **Drop** result,
the **Processing** result with what it needs, or the next step. The message is
`<window> changed since the dialog opened — not dropped; look again`. The task
line is for information only: a new title or status of the task does not stop
the drop.

The drop checks the freeze and the saved output again itself before it deletes
anything. A drop that is refused opens a panel with the reason.

## Item details

The title is `c<N> · <title>`. The body, in order:

- **Item**: **What to do**, **How**, and **About** when the item has a reference
  (`push of branch <b> (commit <sha>)`, `task <N> in project <p>`, or the
  reference itself).
- **Frozen**, on a wrap-up triage question or a review case whose source agent
  is still frozen and was harvested into this store: one line per such agent,
  naming its window, task and freeze time. `v` asks the sitrep agent to review
  it (`>a <record id>`): with one **Frozen** line the request is sent at once,
  with several a picker asks which one. The rest of its processing, and the drop,
  are on [the Frozen tab](#the-frozen-tab).
  - It is checked when the details open, again about every 5 seconds while they
    stay open, and again each time you return to them.
  - It shows nothing when the agent's record cannot be read or is changing.
  - It also shows nothing for an agent harvested before frozen agents recorded
    their triage links, until the next harvest + refresh (`r`, or the one at
    startup) records them.
- For a task item: **Priority** (`<priority> · effort <effort>`), **Task status**
  (`(archived)` when the task is archived) and **Created** (the stored
  `created_at`), or `task file not found`; and **Trails**: the trails with
  their waves, `none`, `looking…` until the first scan, or `unknown (<reason>)`.
  A failed or partial scan never reads as `none`.
- **Checked** (`never`, or the time and its age) and **Outcome**.
- **Context**: **Background**, **Origin** (Agent, Task, Commit, Date, Skill,
  Pane, Episode), **Direction**, and for an unparsed-output review its case and the
  `ait sitrep case show <case>` command. `No context entry.` when the item has
  none.

### Links

| Link | Enter opens |
|------|-------------|
| `Task description: t<N> (<path>)` | The task file, rendered |
| `In trail: <name> (<handle>) — wave <n>` | `ait trails` on that trail, with the task's card focused |
| `Closing message`, `Workflow result`, `Retained text` | The retained text the harvest kept, at its lines |
| `Excerpt of the unparsed output`, `Raw input (review case)` | The excerpt, or the whole kept input of a review case (verified against its checksum first) |
| `Review case: origin record` / `parser analysis` / `review record` | The case record |
| `Task t<N>`, `Plan of t<N>` (`(archived)` when archived) | The task or plan file, rendered |
| `File <path>` | The file; a Markdown file rendered |
| `Commit <sha>` | `git show --stat` of the commit |
| `Trail <handle>` | The trail's stored content and its drift check |
| `Web link <url> (shown, never opened)` | The address only; it is never opened |
| `Related: item c<N> — <title>`, `Mentioned by item c<N> — <title>` | That item's details |
| `Q&A entry <time>` | That Q&A entry |

A source that points at lines (`, line N`, `, lines A–B`) or that fails to open
starts as raw text with line numbers, scrolled to the line. Links inside a
rendered file are never followed. A file larger than 256 KiB shows its first
256 KiB. A source the TUI will not open shows `Not followed: <reason>`. The
harvest's identity receipts (KEY sources) stay in the store but are not listed.

## Requests

| Key | Typed into the agent | Applies to |
|-----|----------------------|------------|
| `t` | `>t c<N>` | An open triage item, or an unparsed-output review item; on a frozen agent, the linked item its next step names or the highlighted one |
| `a` | `>q c<N> <question>` | Any item |
| `w` | `>w <direction>` | An item whose context names a direction |
| `T` | `>tr c<N>` | An open watch that refresh checks through its trail |
| `n` | `>n` | The whole list |
| `N` | `>p` | The whole list |
| `i` | `>i` | The whole list |
| `D` | `>d <direction>`, or `>d` | The highlighted direction; `>d` on the "in no direction" line or when there is no direction yet |
| `v` | `>a <record id>` | The selected frozen agent, on the **Frozen** tab or its details; on an item's details, an agent its **Frozen** line names |

These are the request lines the [`/aitask-sitrep`]({{< relref "/docs/skills/aitask-sitrep" >}})
skill documents. The question in the ask dialog is one line of at most 300
characters, with no tabs or control characters, and it may not end with an
`@mention` (that would open the agent's file picker, which would take the
Enter). Runs of spaces are collapsed to one.

A request key works only while the agent is running, and one request at a time:
a second press while one is being delivered is refused, never queued. A key that
acts on an item re-checks that item first: when it changed since the details were
opened, nothing is sent. `D` also re-checks the direction against a fresh read of the list just
before it types, after waiting for the agent to be ready: when the direction
changed since its row was drawn or its details opened, nothing is typed
(`refused:stale_target`) and the tab or the details show the new state. A
direction whose name makes `>d <name>` longer than 400 characters is never
typed: a dialog says why and shows the line to type yourself, with a **Copy**
button.

`v`, and `t` on a frozen agent, check their target against fresh reads just
before they type and again before every Enter. What stops the request depends on
where you press the key:

| Key | What stops the request |
|-----|------------------------|
| `v` on an item's details | The item changed, the agent was dropped, restored or frozen again, or the two are no longer linked |
| `v` on a frozen agent | The agent was dropped, restored or frozen again, or its output can no longer be reviewed. A change to one of its items does not stop the request, also when that item is highlighted |
| `t` on a frozen agent | The agent was dropped, restored or frozen again, or the item to triage changed or can no longer be triaged |

A request that is stopped before it was typed is `refused:stale_target`. When it
was typed already, no further Enter is pressed. The result is then
`typed_not_submitted:stale_target` when the input box still holds exactly the
request. When it does not, and an earlier Enter had been sent, the result is
`unknown`: that Enter may have submitted the request, so read the agent's
conversation before you press the key again ([Request results](#request-results)).

After a stop, the view shows the new state and the agent is checked again. On an
item's details `v` appears only when the item is linked to a frozen agent. An
agent with no such item, for example one frozen in the middle of its work, is on
the **Frozen** tab like every other.

Supported agents are Claude Code, Codex CLI and OpenCode, whose input boxes the
TUI knows how to read. Any other agent is refused before anything is typed.

## Request results

Every result shows a short message. Every result except `submitted` also opens a
panel with the request line, the result and its detail. The panel border is red
only for `unknown`.

| Result | Message | Typed / submitted | What to do |
|--------|---------|-------------------|------------|
| `submitted` | "Sent to the sitrep agent" | Typed and submitted | Nothing |
| `typed_not_submitted` | "Typed into the sitrep agent but NOT submitted — check its composer" | Typed, not submitted. Detail `composer_changed`: the input box no longer equals the request. `submit_unconfirmed`: the Enter's effect could not be confirmed while the request was still there | Read the whole input box; submit only when it holds exactly the request |
| `typed_not_submitted:in_mode` | "Typed into the sitrep agent but NOT submitted: its pane is in a tmux mode (e.g. scrolled back). The request is waiting in its composer — leave the mode and press Enter there" | Typed, not submitted | Leave copy mode, read the input box, then press Enter |
| `typed_not_submitted:mode_unreadable` | "Typed into the sitrep agent but NOT submitted: its pane mode could not be read. The request is waiting in its composer" | Typed, not submitted | Read the input box, then press Enter if it holds exactly the request |
| `typed_not_submitted:stale_target` | "Typed into the sitrep agent but NOT submitted: the request's target changed after it was typed. The request is waiting in its composer — clear it there, or check the target and press Enter yourself" | Typed, not submitted (`v`, and `t` on a frozen agent), and the input box still holds exactly the request. The detail says what changed, as for `stale_target`. When the input box no longer holds exactly the request, the result is `typed_not_submitted` (no Enter was pressed yet, detail `composer_changed:stale_target:<what changed>`) or `unknown` (an earlier Enter may have sent it, detail `stale_target_after_enter:<what changed>`) | Clear the input box, look at the item or the frozen agent, then press the key again |
| `skipped` | "Not sent: the sitrep agent pane changed just before typing (nothing typed)" | Nothing | Press the key again |
| `refused:<reason>` | "Not sent: …" with the reason below | Nothing submitted; nothing typed except for `identity_changed` | Remove the reason, then press the key again |
| `unknown` | "Could not verify what happened — look at the sitrep agent pane" | **May have been submitted**, including after the Enter was sent | Read the agent's conversation before you retry |

Refusal reasons:

| Reason | Message |
|--------|---------|
| `not_ready:dialog` | the agent is waiting for an answer to a dialog |
| `not_ready:draft` | the agent's composer holds unsent text (left untouched) |
| `not_ready:working` | the agent is working |
| `not_ready:unknown` | the agent's state could not be read (also: an agent the TUI cannot read) |
| `not_ready:in_mode` | the agent pane is in a tmux mode (e.g. scrolled back) |
| `not_ready:mode_unreadable` | the agent pane's mode could not be read |
| `identity_changed` | the agent was replaced before the Enter. The line had already been typed into the replaced agent: check the new agent's input box before you retry |
| `no_agent` | no running sitrep agent pane for this repository |
| `frozen` | the sitrep agent is frozen |
| `dispatch_failed` | the request could not be handed to tmux (nothing typed) |
| `invalid_request` | the request is not a single plain line |
| `stale_target` | the request's target changed since the key was pressed — nothing typed. Look at the new state of the direction (`D`) or of the item and the frozen agent (`v`, and `t` on a frozen agent), then press the key again |

### Recovering from a result

The [how-to]({{< relref "/docs/tuis/sitrep/how-to" >}}#how-to-hand-work-to-the-sitrep-agent)
gives the same rules in steps: never press Enter in the agent's pane without
reading its whole input box first; treat `unknown` as possibly sent; and after
`identity_changed`, look for a leftover line before you retry.

## Action results

| Situation | Message |
|-----------|---------|
| The list cannot be read | "The store is unusable — press R to restore it" |
| The item is gone | `c<N> is no longer in the store` (the details close) |
| The item changed since its details opened | `c<N> changed since these details were opened — details refreshed; press <key> again` |
| A direction changed before `D` typed | `<name> changed since the row was drawn — press D again`, or on its details `… details refreshed; press D again` |
| A direction has no linked trail (`z`) | `<title> has no linked trail — press D to ask the agent: >d <name>` |
| The list could not be read when **Open trail** was pressed | `The store could not be read — nothing opened; press R to restore` (from a direction's details: `go back to the list (escape) and press R to restore`) |
| The list could not be re-read for a moment (no damage found) | `The store could not be re-read just now — nothing opened; press z to try again`, or after `D`: `<name>: the store could not be re-read just now — nothing sent; press D to try again` |
| A collect-and-re-check run is already going | "A harvest + refresh is already running" |
| A dismissal raced another change | The dialog opens again: `c<N> changed since you looked (rev A→B); check it and confirm again.`; when the item is no longer open: `c<N> changed meanwhile and is now <state> — nothing dismissed` |
| The list's writer is busy | "The store is busy (another writer holds it) — confirm to retry." |
| Restore, nothing damaged | "The store reads fine — nothing to restore" |
| `b` / `z` outside an aitasks tmux session | `Not in an aitasks tmux session — run: ./ait board --focus <id>` / `… run: ./ait trails --trail <handle> --task <id>`; for a direction, the `./ait trails` command with its `--highlight` options, holding at most 256 tasks (`--highlight-total` gives the full number) and leaving out a direction name over 512 characters |
| No tmux session runs the project | "No tmux session runs this project — start one with: ait ide" |

The collect-and-re-check panel has one line for each of its three steps, in
order:

1. The collection: `Harvested: N added, M existing`, `Nothing new to harvest`
   or `Harvest failed: <why>`.
2. The crash check: `Recovery: nothing in flight`, `Recovery: nothing crashed`,
   `Recovery: N crashed, N orphans, N stale locks (N new, N reopened)` (with
   `, N warned` when some tasks could not be read and were left as they were),
   or `Recovery check failed: <why>`. Below the verdicts, one
   `recovery: t<N> <category> (added)` or `(reopened)` line per new or reopened
   item, and one `recovery warning: t<N> <reason>` line per task it could not
   read.
3. The re-check: `Refreshed: N checked, M changed`, with `, N not verified` and
   `, N not reached` when some items could not be decided or the time budget ran
   out, `Nothing to refresh (<reason>)` or `Refresh failed: <reason>`. When the
   list has directions, the line continues with
   `; directions: N checked, M changed`, plus `, N unknown` when the inputs of
   some direction could not be read and `, N not reached` when the time budget
   ran out before them. Below the verdicts, one `direction <name>: …` line per
   direction says whether its summary still matches what it was written from
   (`current`, `stale` or `unknown`), before and after this run, and one line
   gives the number of items in no direction.

Each step runs even when the one before it failed. At startup the same three
verdicts appear as one message, shown as a warning when a step failed or the
re-check was partial.

## Timing

- The list is re-read every 2 seconds; it is parsed again only when `todo.md` or
  `qa.md` changed. The age labels update on every read.
- The agent's state is checked every 3 seconds.
- Frozen agents are counted every 3 seconds. While the **Frozen** tab or an
  agent's details are shown, every agent is checked again about every 5 seconds,
  and each time you return to them.
- Trail membership is scanned in the background after the list changes, when a
  task item's details open, and every 60 seconds.
- Collect-and-re-check runs once at startup (reported in a short message, no
  panel) and on `r`.
- While `ait monitor` or a minimonitor runs, its
  [background maintenance]({{< relref "/docs/tuis/monitor/reference" >}}#background-maintenance)
  harvests every frozen agent's capture that is not in a list yet, each into
  its own repository's list, then runs the crash check and re-checks the list
  of every repository shown that has one. This happens every 10 minutes, once
  per tmux server however many monitors are open, the first time no sooner
  than a minute after the first of them starts. A failed step is retried on
  the next run.

## Where the list is stored

The list lives in `<main worktree>/.aitask-sitrep/`. `ait sitrep`, the TUI and
the harvest map a linked task worktree to its main worktree, and the sitrep
agent runs only from the main worktree, so a repository has one list.

| Path | Holds |
|------|-------|
| `todo.md` | The items, grouped Pick now / Next / Waiting / Recently done / Dismissed, one block per direction with its situation text, and one context entry per item |
| `qa.md` | The dated Q&A log |
| `todo.md.bak`, `qa.md.bak` | The previous good copy of each file, which `R` restores |
| `sources/` | Passages the harvest retained, so an item's source survives a dropped frozen capture |
| `raw/` | The whole output of each [unparsed-output case](#unparsed-output-cases), byte for byte |
| `cases/` | The case records: where each output came from, what the parser found, and each review |
| `baselines/` | For each direction summary, the list of items, tasks and trails it was written from |
| `recovered/` | The file `R` replaced, kept when you restore, and the copy of `todo.md` kept when a newer aitasks changes its format |

- **Git** — the folder is git-ignored and never committed. `ait setup` adds
  `.aitask-sitrep/` to the project's `.gitignore`; when the folder is still not
  ignored, the harvest adds it to the repository's local `info/exclude` file,
  and it fails rather than write into a folder git would track.
- **One writer** — every write goes through the list's writer, which holds a
  lock, replaces a file in one step, and keeps the previous good copy as the
  `.bak` file. The TUI, the harvest and the sitrep agent all write through it.
- **Not rebuildable** — dismissals, the agent's derived items and the Q&A log
  exist only here.
- **Never pruned** — nothing deletes `sources/`, `raw/`, `cases/` or
  `baselines/`.
- **Format** — after you update aitasks, the first change to the list can
  rewrite `todo.md` in a newer format. A checkout with an older aitasks then
  reads the list as unusable and changes nothing until you update it too. A
  sitrep TUI or monitor that was already running needs a restart.

## Unparsed-output cases

A case is the kept output of one wrap-up the harvest could not read reliably,
with a note of each problem and the lines it is on, and one "Analyze unparsed
agent output …" review item (see
[Output the harvest could not read]({{< relref "/docs/workflows/sitrep" >}}#output-the-harvest-could-not-read)).
The harvest keeps a case when it finds any of these in the output:

| Reason | What the harvest found |
|--------|------------------------|
| `banner_incomplete` | A closing banner whose fields are cut off or missing |
| `banner_unparsed` | A line that starts like a banner (`✔ aitask workflow complete` or `■ aitask workflow stopped`) but is not in a form the harvest recognizes |
| `bad_followup` | A malformed follow-up task id in a banner |
| `bad_next_sibling` | A malformed `next sibling:` value in a banner |
| `passage_truncated` | A closing message too long to keep whole |
| `created_unparsed` | A created-task reference (`Created: aitasks/…`) that cannot be read |
| `marker_without_banner` | The line showing that a run's workflow sent its wrap-up to the harvest, with no banner after it |
| `pipe_without_banner` | A wrap-up a workflow sent to the harvest that holds no banner |

An agent frozen mid-work, with no banner at all, is not a case. The harvest
still writes every item it found before it keeps the case. The kept cases form
a local record that parser changes can be checked against: `replay` shows what
the current parser finds in one, and `export` turns one into a test fixture.

`ait sitrep case` works on them; every verb takes `--root <path>` (default the
current directory, mapped to the main worktree).

| Command | Does |
|---------|------|
| `ait sitrep case list [--pending \| --reviewed]` | Every kept case with its status and its review item |
| `ait sitrep case show <case>` | Where the output came from, what went wrong, and what was found |
| `ait sitrep case read <case> [--lines A-B]` | The kept output, checked against its checksum first |
| `ait sitrep case replay <case> [--apply]` | What the current parser finds in the kept output now. Writes nothing; with `--apply` it writes the items it finds and a new analysis, and leaves the review item alone |
| `ait sitrep case export <case> --out <dir> [--allow-unresolved]` | Writes `input.txt` and `case.json` as a test fixture. Refused while the current parser still cannot read the output, unless `--allow-unresolved` |
| `ait sitrep case review <case> --outcome <outcome>` | Records a review and closes the review item; the sitrep agent runs it during triage |

A case's status comes from its review item: `pending` while the item is open,
`dismissed` when you dismissed it, `reviewed` or `resolved` (a parser change
handles it) once a review closed it, and `incomplete` for records without an
item, which the next harvest of that output completes. `--pending` lists
`pending` and `incomplete` cases; `--reviewed` lists the rest.

An exported `input.txt` is a verbatim capture: remove other projects' content
and conversation text from it before you commit it.

## Launch and environment

| Launch | Notes |
|--------|-------|
| `ait sitrep` | Opens the sitrep window with the TUI below the agent, or switches to it; adds the TUI when it is missing |
| `ait sitrep tui [--root <path>]` | Runs the TUI alone. `--root` defaults to the current directory; a linked task worktree maps to its main worktree. An empty value or a path with a `..` segment is refused |

- **Store** — `<main worktree>/.aitask-sitrep/`, the same store the sitrep
  agent and the harvest use; see [Where the list is stored](#where-the-list-is-stored).
  The TUI writes it only through the list's writer.
- **Damaged files** — the TUI keeps the last good view, and a red banner says
  `Store unusable: <error>` (or `Q&A log unusable: <error>`) and
  `Press R to restore the last good generation.`
- **Missing packages** — when `textual` or `pyyaml` is missing, the launcher
  stops and tells you to run `ait setup`.
- **Outside tmux** — the status row starts with `agent: unknown`, and the request keys
  and `A` are hidden (the agent's state cannot be read there), except that `v` and `t`
  on a frozen agent read `(offline)`. `r` and `k` work there as usual. Run `ait sitrep`
  from inside tmux to start or reach the sitrep agent. `b` and `z` still work
  and name the command to run (`./ait board --focus <id>`,
  `./ait trails --trail <handle> --task <id>`).
