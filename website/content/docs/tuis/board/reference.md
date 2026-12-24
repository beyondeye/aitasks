---
title: "Feature Reference"
linkTitle: "Reference"
weight: 20
description: "Keyboard shortcuts, configuration, and technical details"
maturity: [stable]
depth: [advanced]
---

### Keyboard Shortcuts

#### Board Navigation

| Key | Action | Context |
|-----|--------|---------|
| `q` | Quit the application | Global |
| `Tab` | Toggle focus between search box and board | Global |
| `Escape` | Return to board from search / dismiss modal | Global |
| `Up` | Move to the previous stop in the column: a card, an expanded child card or a group header | Board |
| `Down` | Move to the next stop in the column | Board |
| `Left` | Move to the previous column, landing on the stop at the same position: the nth stop, or the last one if that column is shorter. When the focused card is scrolled out of view, the position used is that of the on-screen card nearest to the focused one. A column with no visible cards, or a collapsed one, is a stop too: focus lands on its placeholder | Board |
| `Right` | Move to the next column, the same way | Board |
| `Enter` | Open task detail dialog | Board (focused card) |
| `r` | Reload the task files from disk, re-read the locks and redraw | Board |
| `s` | Sync task data with remote (see [Sync Results](#sync-results)) | Board |
| `O` | Open the board settings dialog | Board |
| `a` | Switch base filter to All (show all tasks) | Board |
| `l` | Switch base filter to Locked (busy tasks + context) | Board |
| `f` | Switch base filter to Free (tasks ready to pick) | Board |
| `i` | Switch base filter to In-Flight (action-grouped active work) | Board |
| `y` | Switch base filter to By-Topic (per-anchor swimlanes) | Board |
| `z` | Switch base filter to By-Trail (implementation-trail waves) | Board |
| `o` | Choose the By-Topic lane sort order (opens a picker) | By-Topic view |
| `s` | Choose which trail the view shows. It re-scans, so a trail created since the board started is listed | By-Trail view |
| `r` | Re-read task files from disk and redraw the trail | By-Trail view (trail selected) |
| `d` | Re-check the trail's freshness against live task state | By-Trail view (trail selected) |
| `R` | Launch an agent to re-author the trail | By-Trail view (trail selected) |
| `S` | Sync task data with remote, then redraw the trail | By-Trail view |
| `v` | Open the trail's summary in a scrollable dialog | By-Trail view (trail has a summary) |
| `L` | Search other projects for trails linked to the shown trail, and jump to one | By-Trail view (trail loaded) |
| `g` | Toggle Git add-on (intersect with git-linked tasks) | Board |
| `t` | Toggle Type add-on (intersect with selected issue types; opens a picker dialog) | Board |

#### Task Operations

| Key | Action | Context |
|-----|--------|---------|
| `Shift+Right` | Move task to the bottom of the next column (skips collapsed columns) | Board (parent cards only; hidden in In-Flight, By-Topic and By-Trail views) |
| `Shift+Left` | Move task to the bottom of the previous column (skips collapsed columns) | Board (parent cards only; hidden in In-Flight, By-Topic and By-Trail views) |
| `Shift+Up` | Swap task with one above | Board (parent cards only; hidden in In-Flight, By-Topic and By-Trail views) |
| `Shift+Down` | Swap task with one below | Board (parent cards only; hidden in In-Flight, By-Topic and By-Trail views) |
| `Ctrl+Up` | Move task to top of column | Board (parent cards only; hidden in In-Flight, By-Topic and By-Trail views) |
| `Ctrl+Down` | Move task to bottom of column | Board (parent cards only; hidden in In-Flight, By-Topic and By-Trail views) |
| `m` | Move the marked tasks to a column; with nothing marked, the focused card, or every task of a focused column placeholder (see [Marking and Moving Tasks](#marking-and-moving-tasks)) | Board (tasks marked, a focused parent card or a focused column placeholder; hidden in In-Flight and By-Topic views) |
| `m` | Move the focused entry's task to a column | By-Trail view (focused card; not a child, not a ghost) |
| `M` | Move the focused wave's tasks to a column, in wave order | By-Trail view (focused live card) |
| `n` | Open the Create Task dialog, which runs `ait create` (see [Launch Dialogs](#launch-dialogs)) | Board |
| `#` | Open a cross-repo reference of the focused task in a read-only popup: the `xdeps` entries and any `backend#42` notation in the task's body. With several, a picker lists them first (`Tab` moves between them and **Cancel**). `Esc` or `c` closes the popup. It takes no lock and starts no pick | Board (focused card with cross-repo references; hidden on ghost cards) |
| `x` | Toggle expand/collapse child tasks | Board (a parent card with children, or a child card; hidden in In-Flight, By-Topic and By-Trail views) |
| `x` | Expand / collapse the focused task group | Board (focused group header) |
| `Space` | Mark / unmark the focused task (`✓` / `□`) | Board (focused card; on a child card it says why the child cannot be marked; hidden in In-Flight, By-Topic and By-Trail views) |
| `c` | Commit focused modified task | Board (shown when task is modified) |
| `C` | Commit all modified tasks | Board (shown when any task is modified; hidden in By-Trail view) |
| `p` | Pick the focused task: switch to the agent window already running for it, else open the Pick Task dialog, or launch the pick directly when its command cannot be resolved (see [Launch Dialogs](#launch-dialogs)) | Board (focused card; hidden on ghost cards) |
| `T` | Create an implementation trail from the focused task | Board (hidden in In-Flight and By-Trail views) |
| `w` | Draft a work report from selected columns | Board (a focused card or column placeholder names the column; hidden in In-Flight, By-Topic and By-Trail views) |
| `b` | Launch brainstorm for the focused task | Board (focused card; refused on a locked task) |
| `g` | Resume the focused In-Flight task directly: switch to the agent window already running for it, else open the **Resume Task t\<N\>** dialog (`/aitask-resume <N>`). When the resume command cannot be resolved, it launches the agent without the dialog | In-Flight card ([refused on an approved plan not yet started](#the-four-lanes)) |
| `s` | Sign off a pending human gate | In-Flight card with pending human gate ([refused on an approved plan not yet started](#the-four-lanes)) |
| `f` | Fail a pending human gate | In-Flight card with pending human gate ([refused on an approved plan not yet started](#the-four-lanes)) |

#### Column Operations

| Key | Action | Context |
|-----|--------|---------|
| `e` | Open the column management dialog (add, edit, delete, reorder, merge; see [Column Management](#column-management)) | Board (hidden in In-Flight, By-Topic and By-Trail views) |
| `Shift+Up` | Move the focused column one position up (left on the board) | Column management dialog |
| `Shift+Down` | Move the focused column one position down (right on the board) | Column management dialog |
| `Enter` | Edit the focused column | Column management dialog |
| `Ctrl+Right` | Move the focused column one position right | Board (a focused card, group header or placeholder names the column; not Unsorted / Inbox; hidden in In-Flight, By-Topic and By-Trail views) |
| `Ctrl+Left` | Move the focused column one position left | Board (as `Ctrl+Right`) |
| `X` (Shift+X) | Toggle collapse/expand for the focused column | Board (a focused card, group header or column placeholder; hidden in In-Flight, By-Topic and By-Trail views) |
| `Ctrl+P` | Open command palette | Global |
| Click `▼` / `▶` | Toggle column collapse/expand | Column header |
| Click `✎` | Open column edit dialog | Column header (not on Unsorted / Inbox, and not on a collapsed column) |

#### Modal Navigation

| Key | Action | Context |
|-----|--------|---------|
| `Up` | Focus previous field | Inside modal dialogs |
| `Down` | Focus next field | Inside modal dialogs |
| `Left` | Cycle to previous option | On a cycle field (Priority, Effort, Status and Type in Task Detail; the Settings dialog fields) |
| `Right` | Cycle to next option | On a cycle field |
| `Enter` | Activate focused button / navigate to linked task | Inside modal dialogs |
| `Escape` | Close the dialog | Inside modal dialogs |

### Task Card Anatomy

```
┌─────────────────────────────────┐  ← Border color = priority
│ □ ▲ t47 *  playlists support    │  ← Mark (✓ marked / □ unmarked), follow-up glyph (only on follow-up tasks), task number (bold), * if modified (the number and the * turn orange), title (bold)
│ 💪 medium | 🏷️ ui,api | GH | PR:GH | @alice │  ← Effort, labels, issue/PR indicator, contributor
│ 🔒 alice@example.com            │  ← Lock indicator (if locked)
│ 🚫 blocked | 📋 Planned | 👤 alice │  ← Status line: blocked markers, status badge, assigned to
│ 🔗 t12, t15                     │  ← Blocking dependency links
│ ↗ backend#42 [Implementing]     │  ← Cross-repo dependencies, with live status
│ 📎 folded into t42              │  ← Folded indicator (if applicable)
│ ⚡ t47_2 👤 bob                 │  ← A child task that is Implementing, with its assignee (if parent)
│ 👶 3 more children              │  ← Child task count (if parent)
└─────────────────────────────────┘
```

The status line joins its parts with ` | `, in this order: `🚫 blocked` (unresolved dependencies in this project), `🌐 blocked (cross-repo)`, the status badge `📋 <status>`, and `👤 <assignee>`. The badge adds ` · Planned` when an approved plan awaits implementation, as in `📋 Ready · Planned`. While the task is blocked, or one of its child tasks is `Implementing`, the badge leaves out the status; a task with an approved plan then still shows `📋 Planned`.

While child tasks are `Implementing`, a parent card lists each of them on its own line, `⚡ t<N>_<M>` followed by `👤 <assignee>` when the child has one, and counts the remaining children as `👶 <n> more children`. Otherwise it shows `👶 <n> children`.

Each line appears only when the card has data for it. The mark appears only on parent cards in the All, Locked and Free views (see [Marking and Moving Tasks](#marking-and-moving-tasks)). A child card has a dashed border and shows the same lines as a parent card, except the mark, the `⚡` lines and the child count. The In-Flight view draws its cards differently; see [In-Flight Lanes and Workflow Phases](#in-flight-lanes-and-workflow-phases).

**Cross-repo lines.** A task with `xdeprepo` and `xdeps` gets a `↗` line, separate
from the `🔗` line, with one entry per linked task in another project: `backend#42`
when that task is `Done`, `backend#42 [Implementing]` for any other status, and
`backend#42 (UNREACHABLE)` when the project does not resolve, the task does not
exist there, or the check got no answer within 10 seconds. While any entry is not
`Done` (an unreachable one counts as not done), the status line shows
`🌐 blocked (cross-repo)`. The statuses are read again each time the board
refreshes. `#` opens the linked task itself (see [Task Operations](#task-operations)).

**The `· Planned` qualifier** marks a task whose plan was approved and whose implementation was
deliberately deferred (the "Approve and stop here" checkpoint), so it reads differently from a task
nobody has looked at yet. The card carries no timestamp; the approval time appears in the task
detail dialog as `Plan approved: <YYYY-MM-DD HH:MM>` under
**Tracking & provenance**. Such a task also gets its own [In-Flight lane](#in-flight-lanes-and-workflow-phases).

### Group Header Anatomy

Tasks that share a `boardgroup` slug are drawn under a group header row inside their column:

```
▾ perf work (3) · 2 match · ▲2 ◈1
│ │          │        │       └─ Follow-up roll-up: a per-kind tally of the members' glyphs
│ │          │        └────────- Match count — collapsed group, partial match during a filter
│ │          └─────────────────- Member count
│ └────────────────────────────- Group title, humanized from the slug (perf_work → perf work)
└──────────────────────────────- ▾ expanded / ▸ collapsed
```

A group with a single member draws no header and renders as a plain card, but it keeps its slug. During a filter or search, a collapsed group whose members only partly match shows how many members would appear if it were expanded. See [How to Group Tasks in a Column]({{< relref "/docs/tuis/board/how-to" >}}#how-to-group-tasks-in-a-column).

`x` on a focused group header collapses or expands the group. A collapsed group shows only its header, and the arrow keys pass it as one stop. Which groups you have collapsed is saved in your local board settings, `aitasks/metadata/board_config.local.json`, as `settings.collapsed_groups`, with one `<column id>/<slug>` entry per group. Nobody else sees your collapsed groups, and they survive a restart.

A saved entry follows the column that holds its group:

- Editing a column's title or colour keeps the column's ID, so the entry stays as it is.
- Merging a column into another moves the entry to the destination column once the source column is removed.
- Deleting a column moves the entry to Unsorted / Inbox, together with the column's tasks.

The board drops an entry only when no parent task in that column carries that group slug. A group down to one member keeps its entry. An entry naming a column that no longer exists is kept while tasks still claim that column. The check runs each time the board reads the task files, and is skipped while any task file cannot be read. It changes only what the board shows; the cleaned list reaches the file the next time the board saves your local settings.

### Priority Color Coding

| Priority | Border Color |
|----------|-------------|
| High | Red |
| Medium-high | Orange |
| Medium | Yellow |
| Medium-low | Khaki |
| Low / Normal | Gray |

The focused card always shows a double cyan border, regardless of priority.

### Follow-up Provenance Glyphs

A task carrying a [`followup_kind`]({{< relref "/docs/development/task-format" >}}#frontmatter-fields) (one that a workflow spawned automatically, rather than one created as new work) shows a coloured glyph at the start of its title row (after the mark, when the card has one):

| Glyph | Follow-up kind | Color |
|-------|----------------|-------|
| `◇` | Manual verification | Cyan |
| `▲` | Risk mitigation | Yellow |
| `▼` | Upstream defect | Red |
| `✗` | Verification failure | Red |
| `↻` | Carry-over | Cyan |
| `◐` | QA test gap | Magenta |
| `◈` | Review finding | Magenta |
| `▤` | Docs gap | Gray |
| `·` | Unrecognized kind | None |

Reading the glyphs:

- An ordinary task draws no glyph and leaves no blank space for one.
- A task whose `followup_kind` is not one of the known kinds still renders, as the uncoloured `·`.
- A group header rolls up its members' kinds as a per-kind tally (`▲2 ◈1`), in the order of the table above with unrecognized kinds last. A collapsed group draws no member cards, so the header is the only place that provenance can surface.
- A trail ghost card carries no glyph: a ghost is a referenced task with no local file, so there is nothing to classify.

#### Reading and changing the kind in Task Detail

The Task Detail dialog carries a **Follow-up** row directly below Type, showing the same glyph and colour as the card plus the kind's name, so a card's glyph can be decoded without leaving the board. A task that is not a follow-up shows `(none)`.

Press `Enter` on the row to open a picker listing every kind, plus a **(none) — not a follow-up** row at the top that removes the field.

- Choosing a kind writes it immediately and reloads the dialog, unlike Priority, Effort, Status and Type, which wait for Save. So the row is inert while those fields have unsaved edits: it shows `(save first)`, and pressing `Enter` explains why. Save your changes first, or close and reopen the dialog to discard them, then set the kind.
- Clearing removes `followup_kind` from the task file instead of blanking it, so no empty value is left behind.
- `manual_verification` may only be set on a task whose `issue_type` is also `manual_verification`. Choosing it otherwise is refused, and the reason appears as an error notification.
- A task carrying an unrecognized value shows it verbatim beside the `·` glyph, and the picker names it and starts on **Cancel**, so a stray `Enter` cannot delete the value you opened the dialog to inspect.
- Archived and folded tasks show the row as a plain line, and only when a kind is set.

`ait ls` and the pick flow surface the same provenance in text form; see [Task Management]({{< relref "/docs/commands/task-management" >}}).

### Issue Platform Indicators

The board detects the issue tracking platform from the URL hostname:

| Platform | Indicator | Color |
|----------|-----------|-------|
| GitHub (`github` in hostname) | GH | Blue |
| GitLab (`gitlab` in hostname) | GL | Orange (#e24329) |
| Bitbucket (`bitbucket` in hostname) | BB | Blue |
| Other | Issue | Blue |

### PR Platform Indicators

Tasks created from pull requests (via `ait pr-import`) display a pull request indicator on the task card info line:

| Platform | Indicator | Color |
|----------|-----------|-------|
| GitHub (`github` in hostname) | PR:GH | Green |
| GitLab (`gitlab` in hostname; MR = merge request) | MR:GL | Orange (#e24329) |
| Bitbucket (`bitbucket` in hostname) | PR:BB | Blue |
| Other | PR | Green |


### View Filters

The View Selector widget at the top-left of the filter area renders as:

```
[a All | l Locked | f Free | i In-Flight | y By-Topic | z By-Trail]   g Git   t Type
```

It splits filtering into six base views, of which exactly one is always active, and two independent add-on toggles. The active base and any active toggle are highlighted in bold cyan; inactive segments are dimmed. All filters compose with text search using AND logic.

#### Base filters (radio)

| Base | Key | Selector Label | Shows |
|------|-----|----------------|-------|
| All | `a` | `a All` | All tasks (default) |
| Locked | `l` | `l Locked` | Busy tasks: status `Implementing` or present in the lock list. When a child is busy, also includes its parent and all sibling children (context grouping). |
| Free | `f` | `f Free` | Tasks that are ready to pick: neither `Implementing` nor locked. A parent that is busy, or has a busy child, is not listed for itself, but it still shows above any of its children that are free. |
| In-Flight | `i` | `i In-Flight` | Work already under way, in four lanes by what happens next: Planned, Needs your action, Agent can continue, and Blocked. Covers `Implementing` tasks and `Ready` tasks carrying an approved-but-deferred plan. Each card also shows a workflow-phase chip; see [In-Flight Lanes and Workflow Phases](#in-flight-lanes-and-workflow-phases). |
| By-Topic | `y` | `y By-Topic` | Tasks clustered into per-anchor swimlanes by their [topic key]({{< relref "/docs/concepts/topic-anchoring" >}}) (`anchor`, else a child's parent topic, else own id). A topic with two or more tasks gets its own lane (labelled by the root task); lone tasks collapse into one **Ungrouped** lane. |
| By-Trail | `z` | `z By-Trail` | The members of one implementation trail, laid out as wave columns (`W1 · …`). Each card carries its classification, confidence, and any drift marker; `Enter` opens the full narrative. A short pane below the columns shows the trail's summary. Press `s` to choose which trail is shown. |

Pressing the key for the currently active base does nothing. Switching to a different base clears every mark (see [Marking and Moving Tasks](#marking-and-moving-tasks)). Every task is listed for itself in exactly one of Locked and Free, except a parent that is not busy itself but has a busy child: it is listed for itself in neither, and appears only as the context that the Locked and Free rows above describe.

**By-Topic lanes:** The By-Topic view uses the task's `anchor` field when set;
otherwise a child falls back to its parent topic (the parent's `anchor`, else
the parent's id) and a standalone task falls back to its own id. Lanes are built
from every task the board loads (the task files under `aitasks/` and their
child tasks; archived tasks are not loaded), before any search filter applies.
A topic with two or more loaded tasks gets its own lane,
labelled `t<id>` and the root task's name. If the root task is archived or not
currently loaded, the anchor id still remains the stable lane key, so follow-ups
anchored to an archived root keep clustering together, and the label takes the
name of the lane's first task instead. Topics with only one task are collected
in the trailing **Ungrouped** lane. The flags that set an anchor are under
[`ait create`]({{< relref "/docs/commands/task-management" >}}#ait-create), the
inheritance rules under the task file format's [Topic Anchoring section]({{< relref "/docs/development/task-format" >}}#topic-anchoring),
and when to use an anchor instead of parent-child tasks or dependencies on
[Topic anchoring]({{< relref "/docs/concepts/topic-anchoring" >}}).

**By-Topic lane sort order:** Lanes are ordered most-recently-touched first by
default. In the By-Topic view, press `o` to open a picker and choose the lane
sort mode:

| Mode | Orders lanes by |
|------|-----------------|
| Recency (default) | newest member's `updated_at` / `created_at`, newest first |
| Topic id | root topic id, newest (highest) id first |
| Size | number of tasks in the lane, largest first |
| Alphabetical | lane label, case-insensitive |

The **Ungrouped** lane stays pinned last in every mode. The choice persists
per-user (in your local board settings), so it survives restarts without
affecting teammates.

#### Add-on filters (toggle)

| Add-on | Key | Selector Label | Shows |
|--------|-----|----------------|-------|
| Git | `g` | `g Git` | Restricts the visible set to tasks with `issue` or `pull_request` metadata. In the In-Flight view, `g` on a focused card resumes that task instead (see [Task Operations](#task-operations)). |
| Type | `t` | `t Type` | Restricts the visible set to tasks whose `issue_type` is in the saved selection (`settings.filter_issue_types` in your local board settings). Turning the toggle on always opens the type-picker dialog so the selection can be reconfirmed or edited; confirming an empty selection clears it and turns the add-on off. Turning the toggle off requires no dialog. |

Add-ons compose with the active base. Example: `l + g` shows busy tasks linked to an issue/PR; `f + t` (with `bug` selected) shows free `bug` tasks ready to pick.

**Locked view auto-expansion:** When the base filter switches to Locked, parent tasks that have at least one busy child are automatically expanded (their child cards are displayed). When switching away, these auto-expanded parents are collapsed back unless they were manually expanded before entering the view.

#### By-Trail

An **implementation trail** is a durable, wave-structured record of how a group
of tasks should be sequenced, with the evidence behind that ordering (the idea in
brief: [Implementation trails]({{< relref "/docs/concepts/implementation-trails" >}})). Trails are
created and re-authored by the [`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}})
skill. On the board, focus a task
in a kanban or By-Topic view and press `T` to start one (`T` is hidden in In-Flight
and in By-Trail itself). In By-Topic, `T` starts from the focused lane's topic root
rather than the focused card. The By-Trail view is a read-only projection of a stored
trail: it never writes the trail itself.

The same view also runs on its own as [`ait trails`]({{< relref "/docs/tuis/trails" >}}),
reached from here with `j` then `i`. It uses these same trail keys; `m`, `M`, `S`, `#`,
`b`, `n`, `c` and the search box exist only on the board (see
[Not available here]({{< relref "/docs/tuis/trails/reference" >}}#not-available-here)). In `ait trails`, several trails can be open at once in tabs;
here one trail is shown. In both, `s` re-scans for trails every time. The two TUIs keep separate trail selections:
switching between them carries neither the selected trail nor the focused card across.

Press `z` to enter the view and `s` to choose which trail it shows. The
selector is the same as in `ait trails`; see
[In the trail selector]({{< relref "/docs/tuis/trails/reference" >}}#in-the-trail-selector)
(`Ctrl+R` re-scans only there). Each wave
becomes a column headed `W1 · <title>`, and each card shows the member's
classification glyph, its confidence, its task status, and any drift marker; a
member whose task is done is marked `✔` and struck through. `Enter` opens the full narrative for that member. Members that are not live
tasks in this repository (cross-repo members, archived tasks, and tasks that
have gone missing) appear as read-only ghost cards with a gray border.

**Classification glyphs.** The trail classifies each entry by why it sits where
it does, and the card shows the classification's glyph:

| Glyph | Classification | Meaning |
|---|---|---|
| `◆` | Hard prerequisite | A true blocker: the later work cannot proceed until this lands |
| `▲` | Preferred predecessor | Not strictly blocking, but markedly cheaper or safer to do first |
| `●` | Core | The work the trail exists to sequence |
| `⇄` | Coordination only | No dependency, but it touches a shared surface, so it should not land at the same time |
| `○` | Optional | Related and worth doing, but the trail does not depend on it |

<!--
  Drift note for maintainers — this table states two things with two different
  canonical sources. Update it when either moves:
    * the five classification names -> the `entry.classification` enum in
      .aitask-scripts/lib/implementation_trail.schema.json
    * the glyph mapping (◆ ▲ ● ⇄ ○) -> TRAIL_CLASSIFICATION_GLYPHS in
      .aitask-scripts/board/board_trail_view.py
  The schema does NOT define the glyphs; checking it alone will not catch a
  glyph change.
-->

**Work in other projects.** A member blocked by a task in another project
carries a `↗` line and `🌐 blocked (cross-repo)`, and a cross-repo ghost shows
its live status from its own project; see
[Cross-repo entries]({{< relref "/docs/tuis/trails/reference" >}}#cross-repo-entries)
in the trails reference.
Press `L` to list the trails in other projects that are linked to this one and
jump to one; see
[Linked trails and the jump]({{< relref "/docs/tuis/trails/reference" >}}#linked-trails-and-the-jump).

**The summary pane.** A short pane below the wave columns carries the trail's
free-form summary, the prose answer to "what should land next, and why". It
appears only in By-Trail, and only when the trail has a summary to show; the
columns take the full height otherwise. Press `v` to open the same text in a
scrollable dialog when it is longer than the pane, and `Escape` to close.

**The depth label.** The view's subtitle states the trail's authoring depth when
the trail records one: `· lite` or `· deep`. A trail written before depth was
recorded shows no label, and the label is also dropped when the subtitle is too
narrow to hold it, so a missing label says nothing about the depth.

**Reading one card's context.** The detail screen starts with the focused
member's task, its entry, its wave and its drift reasons. The trail's own
narrative (`Trail: <title>`) follows, then the observations and evidence that
concern this card, the exclusions, and the trail totals. Drift reasons,
observations and evidence that belong to other members are withheld and
summarized as a count. Trail-level material belongs to no member and is always
shown; a trail-level drift reason or observation is marked `[trail-level]`. Press `a` to reveal the whole document,
and `a` again to return. When nothing belongs to another member, the screen says
`Showing the full trail.` and there is nothing for `a` to reveal.

**Keeping the view current.** Five keys refresh different things, at very
different costs:

| Key | Refreshes | Cost |
|-----|-----------|------|
| `r` | Re-reads task files from disk and redraws the stored trail | Instant, no subprocess |
| `s` | Re-scans task files for trails, including any created since the board started | Quick once the project has been scanned: the last scan is kept in `.aitask-cache/` by default, so, while its entries are usable, only changed task files are parsed again and, in most checkouts, only changed trails are fetched again (a checkout the cache cannot place, such as a linked git worktree without its own `.aitask-data`, fetches every trail; see [What each refresh reads]({{< relref "/docs/tuis/trails/reference" >}}#what-each-refresh-reads)). Every task file is still read to find the changes. The first scan reads every task file and every trail |
| `d` | Re-checks the stored trail against live task state (freshness), and the members' cross-repo statuses | A few subprocesses: the stored trail is fetched again, and each cross-repo member is checked in its own project |
| `S` | Runs `ait sync`, then redraws | A full remote sync |
| `R` | Launches an agent to re-author the trail itself | The slowest by far: an agent run |

`r` reuses the last cross-repo status results instead of checking them again.
Re-entering the view with `z` drops the trail list the view holds, so the next
list comes from a new scan. With a trail open, re-entering also re-runs its
freshness and cross-repo checks, as `d` does, but does not reload the displayed
trail. Task changes made elsewhere reach
this checkout only through a sync, so a status set by another machine or a
remote agent needs `S`. In branch mode those changes are on the `aitask-data`
branch. `d` never modifies the stored trail. After `R` launches
the agent, the view watches for the new trail version and reloads on its own
when it lands, giving up after about half an hour.

`R` re-authors at the lite depth, which is the default for the trail skill.
A lite trail keeps the waves, entries, per-member rationale and the summary, and
omits the trail-wide observations, relations and exclusions along with the
per-member evidence citations. It is much cheaper to produce and still
renders here with full wave columns, badges, landed marks and drift markers. Because
the depths differ in what they store, pressing `R` on a trail authored at `deep`
replaces it with a lite version; the agent lists exactly what that discards and
asks before writing, and the previous version stays retrievable from the
trail's history. To re-author at full depth, run the
[trail skill]({{< relref "/docs/skills/aitask-trail" >}}) directly
with its `--deep` flag rather than using `R`.

If the scan cannot read one of your task files (a task being rewritten at that
exact moment, or a malformed one), the view warns that the list may be
incomplete and names up to three of the files, adding `(+<n> more)` for the rest:
`Trail scan skipped <n> unreadable active task file(s): <files> — the list may be incomplete; press s to retry.`
It does not report that there are no trails.

**Drift markers.** A trail records what it knew when it was written. When a
member's live state no longer matches that snapshot, the card shows an amber
marker:

```
⚠ status_changed: status 'Ready' -> 'Implementing'
```

Up to two reasons are shown per card, with `(+N more)` when there are others; the
complete list is in the detail screen. Common reasons are `status_changed`,
`task_completed`, `task_archived`, `task_folded`, `task_deleted`,
`dependency_changed`, `gate_state_changed`, `plan_changed`, and `new_related_task`
(a task outside the trail that is in one of the trail's topics, depends on or
verifies a member, or is a member's risk-mitigation follow-up). Drift is a signal
that the trail's sequencing advice may be out of date; `R` re-authors it.

##### Moving a wave into a column

The By-Trail view never writes the trail, but it can move the underlying
tasks onto the board. `m` moves the focused entry's task; `M` moves every task in
the focused wave.

`M` always shows the review dialog first, listing the tasks in wave order, not
board order, and that order is preserved through the move, so a wave dropped into
an empty column lands in the sequence the trail recommends. `m` on a single focused
card skips the review and goes straight to the destination picker.

`M` names what it leaves behind, and `m` is withheld on a card it cannot move:

- Ghost members (archived, cross-repo, or missing tasks) cannot move; there is
  no local task file behind them. `m` and `M` are both withheld on a focused
  ghost card, and `M` skips the wave's ghosts while moving the rest of the wave,
  reporting their count and naming up to three of them.
- Child tasks move with their parent, so `M` skips them, reporting their count and
  naming up to three of them. `m` is
  withheld entirely on a focused child, while `M` stays available: a focused child
  still identifies a wave whose parents can move.
- A task appearing twice in one wave moves once, and the duplicate is reported.

If nothing in the wave can move, the board says so instead of opening a picker. The
move never writes to the trail: board column and position are not part of a trail's
freshness, so moving cards cannot make one stale. The destination picker and the
move itself follow [Marking and Moving Tasks](#marking-and-moving-tasks).

**Keys that behave differently here.** The footer relabels itself per view, so it
always shows what the keys actually do. In By-Trail it shows these keys, among others:

```
r Refresh   R Agent Refresh   d Freshness   s Select Trail   S Sync   v Summary   L Linked Trails   m Move to Col   M Move Wave
```

`v Summary` is listed only while the shown trail actually has a summary, and
`L Linked Trails` only while a trail is loaded: the footer lists a key
only when there is something behind it.
When `m Move to Col` and `M Move Wave` are offered is in
[Moving a wave into a column](#moving-a-wave-into-a-column).

`C` (commit all modified tasks) is hidden here because it commits every
modified task in the repository, not just the trail's. `T` is hidden because
`R` already re-authors the trail on screen. `w`, the reordering keys and marking
(`Space`) are hidden because a wave column is drawn from the trail and is not one
of your board columns; the reordering keys, for example, have no position in it
to move a card to. `m` and `M` stay, because their target is an ordinary board
column.

### In-Flight Lanes and Workflow Phases

The In-Flight view describes work already under way along two independent axes:

- the **lane** (the column a card sits in) answers what happens next;
- the **phase chip** (a line on the card) answers where the task sits in the workflow.

Every card sits in exactly one lane and carries exactly one chip.

Neither axis determines the other, and a task still appears only once. In the first pair
below, one phase sits in two lanes; in the second, one lane holds two phases.

Same phase, different lanes: the lane cannot be derived from the phase.

| # | Task | Status | Phase (chip) | Lane |
|---|------|--------|--------------|------|
| A | approve-and-stop | `Ready` + marker | `plan_approved` | **Planned** |
| B | in-flight, `resume_point == IMPLEMENT` | `Implementing` | `plan_approved` | **Agent can continue** |

Same lane, different phases: the phase cannot be derived from the lane.

| # | Task | Lane | Phase (chip) |
|---|------|------|--------------|
| C | pending human gate | Needs your action | `awaiting_review` |
| D | `resume_point == POSTIMPL` | Needs your action | `post_impl` |

**`resume_point`** is the checkpoint a task's gate ledger says it would resume from, and it takes
three values: `PLAN` (no plan approval recorded yet), `IMPLEMENT` (the plan was approved, so the
next thing owed is code) and `POSTIMPL` (the review passed, so what remains is merge and
archival). The monitors' `DONE` phase, an archived task whose workflow run recorded its end, never
appears on the board: the board lists only tasks that are not archived. **marker** is the [deferred-plan marker](#task-metadata-fields), the frontmatter field
that records an approved plan whose implementation was deliberately put off.

A and B are two different tasks. They share a phase because an approve-and-stop task returns
to `Ready` but keeps its gate ledger, whose last entry still records the approved plan. The lane
splits them by what can happen next: B can be handed to an agent, and A has not started.

**In-Flight cards.** A card in this view has its own layout, and its border colour shows its lane instead of its priority: red for Blocked, magenta for Planned, yellow for Needs your action and green for Agent can continue. Under the title row comes the
**action line**, which says in plain words what happens next, then the phase chip, a
`blocked by: <tasks>` line when dependencies are unresolved (not shown below), and the card's operations:

```
┌──────────────────────────────────────────────┐
│ ▲ t47  playlists support                     │  ← Follow-up glyph (only on follow-up tasks), task number, title
│ pending human gate                           │  ← Action line
│ awaiting review · 1/3                        │  ← Phase chip, with gate progress when the task has enforced gates
│ [p pick]  [g resume]  [s sign-off]  [f fail] │  ← Card operations
└──────────────────────────────────────────────┘
```

#### The four lanes

In render order, with the card operations a typical card in each lane offers:

| Lane | Holds | Card operations |
|------|-------|-----------------|
| **Planned** | `Ready` tasks carrying an approved-but-deferred plan; implementation never started | `[p pick]` only |
| **Needs your action** | a human gate is pending or needs re-signing, an active gate failed, a procedure gate needs an attended agent, an implementation review was requested and has no approval yet, the review has passed (post-implementation), or every gate now passes | `[p pick] [g resume] [s sign-off] [f fail]` |
| **Agent can continue** | an agent can pick the work up unattended | `[p pick] [g resume]` |
| **Blocked** | unresolved dependencies | `[p pick]` |

- Blocked outranks every other lane. A task with an approved plan and an unresolved
  dependency renders in Blocked, not Planned, because nothing can happen next.
- A card's operations depend on the task: `[p pick]` always, `[g resume]` when the task has
  a gate ledger, and `[s sign-off] [f fail]` when a human gate is pending. A Blocked task with
  a ledger therefore also offers `g`, and a task in **Agent can continue** with no ledger
  offers `p` only.
- The exception is a task whose plan was approved and whose implementation has not started
  (a `Ready` task carrying the deferred-plan marker). It offers `p` only, in Planned and also
  when an unresolved dependency puts it in Blocked, and it refuses `g`, `s` and `f` instead
  of hiding them. Pressing one of them on such a task, through the key, a rebinding or the
  command palette, shows an explanation instead of acting. Resuming would start implementation without
  passing the planning checkpoint and its remote drift check, and signing off would approve a
  review of code that was never written.

`s` and `f` record a sign-off or a failure for the task's pending human gate, including a gate whose sign-off went stale and needs re-signing. Run from the board, the command palette's **Sync with Remote** always syncs, also on a focused In-Flight card. Run over an open dialog, such as Task Detail, it does nothing.
With several pending human gates, a picker asks `Select human gate to sign off for <task>:` (or `to fail`) first. A task with none shows `No pending human gate for this task.`
The board then reports `Recorded <pass|fail> for <gate> on <task>`, or `Gate update failed: <reason>`.

#### The five workflow phases

| Phase | Chip label |
|-------|------------|
| `plan_approved` | `plan approved` |
| `implementing` | `implementing` |
| `awaiting_review` | `awaiting review` |
| `needs_attended_agent` | `needs attended agent` |
| `post_impl` | `post-implementation` |

`needs_attended_agent` exists because a gate can be machine-run and still need a person to launch
it: `docs_updated` is a machine gate whose work is a procedure, so the headless engine defers it
and only an attended agent can run it. A task whose review already passed can therefore still be
held back from archival, and reporting it as `post-implementation` would say "ready to archive"
about a task the archival guard will refuse.

`awaiting_review` also covers a task whose agent is waiting at its implementation review. Profiles
that record gate runs record a review request when the review prompt appears. While the gate
ledger holds a request made after the current plan approval, and no review approval after it, the
card is `awaiting review` in **Needs your action** with the action line
`review requested — check agent`. The ledger cannot tell whether the agent is still at that
prompt: the card reads the same after a crash, and while the agent works on changes you asked for.

A review request also keeps a task out of the archive advice until a review approval made after it
is recorded and still stands, even when the agent was interrupted and the review never happened.
An approval that a task abort or a new review cycle re-opened no longer stands. Where the action
line would otherwise read `all gates pass — archive/re-enter` or a plain resume line, it reads
`no current review approval — resume`. A failed gate, a pending human gate, a sign-off to
re-sign and a procedure gate keep their own action lines.

The label above is the chip's stem. The card shows a compact form, and the task detail dialog
the expanded one:

| How the phase was determined | On the card | In task detail |
|------------------------------|-------------|----------------|
| from the gate ledger, task has enforced gates | `<label> · <satisfied>/<enforced>` | same |
| from the gate ledger, task has no enforced gates | `<label>` | same |
| from the deferred-plan marker alone | `<label>` | `plan approved (from marker)` |
| ledger absent or unreadable | `<label>` | see [When there is no gate ledger](#when-there-is-no-gate-ledger) |

The `(from marker)` qualifier belongs to a `Ready`-plus-marker task and appears only in task
detail. The marker outranks the ledger, so the chip does not claim there is no ledger; such a
task usually has one. The card omits every qualifier: its own action line already says what to
do, in plainer words than the ledger vocabulary.

#### Gate progress

Where a chip carries a fraction, it counts satisfied gates against enforced ones. The
distinction between declared and enforced gates is explained on the
[Gates concept page]({{< relref "/docs/concepts/gates" >}}).

- The denominator is the enforced active set, not the declared `gates:` list. A gate your
  execution profile filters out is not counted at all, in neither the numerator nor the
  denominator. A task declaring three gates under a profile that enforces one shows `x/1`.
- A stale signature counts as not satisfied, even though the ledger says `pass`. A human
  approval is bound to the code it approved; when that code changes the signature no longer binds,
  and the archival guard treats the gate as outstanding. The board follows the guard rather than
  the raw ledger, and such a card says `awaiting re-sign: <gate>`, so the action reads as
  re-signing rather than a first signature.

`skip` is terminal ("not applicable"), so a skipped gate is satisfied and counts toward the
numerator, although it is not a pass.

#### When there is no gate ledger

Under an execution profile that records no gates there is no ledger to read, so the view derives
what it can from the task's status, whether a plan file exists, and the deferred-plan marker, and
says which of those it used:

| State | Card chip | Card action line | Task detail |
|-------|-----------|------------------|-------------|
| no ledger, a plan file exists | `implementing` | `No gate information yet — pick/resume` | `No gate ledger — implementing (derived)` |
| no ledger, no plan file | `implementing` | `No gate information yet — pick/resume` | `No gate ledger — implementing (unknown)` |
| a ledger exists but could not be read | `implementing` | `gate state unavailable` | `Gate state unavailable`, with the reason |

`unknown` means the board cannot tell how far the task got. A task whose status is
`Implementing` has asserted that implementation began; with neither a ledger nor a plan the
board has no evidence of progress. No fraction is shown in that state, because an absent
fraction is a different claim from `0/N`.

An `Implementing` task in any of these three states sits in the **Agent can continue** lane,
unless an unresolved dependency puts it in **Blocked**.

#### Gates in Task Detail

Press `Enter` on a card to open the task detail dialog. When the task has gates or a ledger, it
carries a **Gates** section, the expanded form of the card's chip, titled with the same
fraction, for example `Gates (2/3)`. It leads with the phase chip, then lists one row per enforced gate:

| Row | Meaning |
|-----|---------|
| `✓ <gate> — passed` | satisfied |
| `⊘ <gate> — skipped (not applicable)` | satisfied, but deliberately distinct from passed |
| `· <gate> — pending` | enforced and has not run yet; the ordinary state of a freshly picked task |
| `◈ <gate> — pending; needs attended agent` | a procedure gate the headless engine defers |
| `✗ <gate> — failed` | ran and failed |
| `⚠ <gate> — pass, signature stale; needs re-sign` | both facts at once: the ledger says `pass`, and the signature no longer binds the code |

Gates your profile filtered out are listed afterwards under a dimmed `filtered by profile (audit
only)` heading. They are shown so the difference between what a task declares and what is enforced
is visible, and they are counted in nothing.

The section is read-only; gates are signed from the In-Flight view with `s` / `f`, or from the
command line with [`ait gate`]({{< relref "/docs/commands/gates" >}}).

#### Plain words in Task Detail

When a [shadow agent]({{< relref "/docs/skills/aitask-shadow" >}}#the-task-in-plain-words-t-tr)
has saved a plain-words description of the task, the task detail dialog shows it in a **Plain
words** section at the top of the task body, above the description. The section starts expanded
and scrolls with the body; click its title, or press `Enter` on it, to collapse it. The text is shown as written,
never formatted.

The title says whether the description is still current:

| Title | Meaning |
|-------|---------|
| `Plain words` | up to date |
| `Plain words — up to date` | up to date, but written from a plan that was only partly visible; a line under the title says so |
| `Plain words — out of date` | the task or its plan changed since the description was written, or a plan appeared or was removed |
| `Plain words — cannot be checked` | the plan it was written from no longer exists or is only partly visible, a file the check needs could not be read, or the saved description itself could not be read |

An out-of-date or unchecked description carries a line saying why, and how to refresh it: open a
shadow on the agent working the task (`e` in the minimonitor) and type `>tr`. When the reason is a
file that could not be read, the line says a refresh will not help until that file can be read
again.

There is no section when no description is saved, none for an archived task, and none when the saved description was written for an earlier task file that has since been deleted and recreated under the same name. The section is
hidden while the dialog shows the plan (**View Plan**) and comes back with the task view.

### Column Configuration

The board's configuration is split over two files in `aitasks/metadata/`.
`board_config.json` holds the columns and their order, and is shared with the project:

```json
{
  "columns": [
    {"id": "now", "title": "Now ⚡", "color": "#FF5555"},
    {"id": "next", "title": "Next Week 📅", "color": "#50FA7B"},
    {"id": "backlog", "title": "Backlog 🗄️", "color": "#BD93F9"}
  ],
  "column_order": ["now", "next", "backlog"]
}
```

- `id`: unique identifier, generated from the title when the column is added (see [Column Management](#column-management))
- `title`: display name (can include emojis)
- `color`: hex color for the column header and border
- `column_order`: left-to-right display order

When `board_config.json` is missing, the board creates it with the three columns above and does not commit it. Every column change you make saves the file and commits it (see [Column Management](#column-management)).

`board_config.local.json` holds every `settings` key. It is your own file and is not committed, so a setting you change, or a column or group you collapse, changes only your board:

```json
{
  "settings": {
    "auto_refresh_minutes": 0,
    "sync_on_refresh": false,
    "collapsed_columns": ["backlog"],
    "collapsed_groups": ["now/perf_work"],
    "filter_issue_types": ["bug"],
    "topic_sort_mode": "recency"
  }
}
```

- `settings.auto_refresh_minutes`: interval in minutes for the periodic refresh; the Settings dialog offers 0, 1, 2, 5, 10, 15 and 30, and 0 (the default) turns it off. A refresh that falls due while a dialog is open is skipped. A saved value outside that list shows as 5 in the dialog
- `settings.sync_on_refresh`: sync with the remote on each auto-refresh in branch mode (default false); see [Sync Results](#sync-results)
- `settings.collapsed_columns`: IDs of the collapsed columns (default: empty). A collapsed column narrows to a strip with its title and task count, and its tasks are not rendered, which keeps a board with many tasks fast
- `settings.collapsed_groups`: the collapsed groups, as `<column id>/<slug>` entries; see [Group Header Anatomy](#group-header-anatomy)
- `settings.filter_issue_types`: the Type add-on's selection
- `settings.topic_sort_mode`: the By-Topic lane order: `recency` (default), `topic_id`, `size` or `alphabetical`

The "Unsorted / Inbox" column is a special dynamic column (ID: `unordered`) that appears automatically when any task resolves to it. Two states do: a task with no `boardcol` assignment at all, and a task explicitly moved into this column. Moving a card here writes `boardcol: unordered` verbatim, as does `ait update --boardcol unordered`. Both render in this one column, and `ait ls --boardcol unordered` lists both.

### Column Management

`e` opens the column management dialog (command palette: "Manage Columns"). It lists every configured column as a row with its position, colour swatch, title, ID and task count, such as `1. ██ Now ⚡ (now) — 3 tasks`, with **Add**, **Edit**, **Delete** and **Merge** buttons. In the list, `Shift+Up` / `Shift+Down` move the focused column, `Enter` edits it, and `Esc` closes the dialog. The same operations are also reachable with the mouse and from the command palette (`Ctrl+P`):

| Operation | Keyboard | Mouse | Command palette |
|-----------|----------|-------|-----------------|
| Add column | `e` → **Add** → enter title, pick a [color](#color-palette), **Save** | — | "Add Column" → enter title, pick color, **Save** |
| Edit column | `e` → focus the column → `Enter` (or **Edit**) → change the title or [color](#color-palette) | Click `✎` in column header | "Edit Column" → pick column |
| Delete column | `e` → focus the column → **Delete** → confirm | — | "Delete Column" → pick column → confirm |
| Reorder column | `e` → focus the column → `Shift+Up` / `Shift+Down`, or focus any card in the column → `Ctrl+Right` / `Ctrl+Left` | — | — |
| Merge columns | `e` → **Merge** → pick the source columns → pick the destination → confirm | — | "Merge Columns" |
| Collapse column | Focus any card in the column → `X` (Shift+X) | Click `▼` in column header | "Collapse Column" → pick column |
| Expand collapsed column | Focus the placeholder → `X` (Shift+X) | Click `▶` in collapsed header | "Expand Column" → pick column |
| Move marked tasks to a column | Mark with `Space` → `m` → review → pick column | — | "Move Tasks to Column" (and "Clear Selection" to unmark everything) |

- A new column's ID is generated from its title: non-ASCII characters (such as emojis) are removed, the rest is lowercased, every run of characters other than `a`–`z` and `0`–`9` becomes `_`, leading and trailing `_` are trimmed, and the result is cut to 20 characters. An empty result becomes `column`. When the ID is taken, `_2`, `_3` and so on are appended, which can make it longer than 20 characters. Editing a column keeps its ID.
- The column dialog refuses an empty title with `Title is required`. The board confirms each change with `Added column: <title>`, `Updated column: <title>` or `Deleted column: <title>`. The command palette's "Collapse Column" and "Expand Column" report `Collapsed: <title>` / `Expanded: <title>`, naming Unsorted / Inbox by its ID, `unordered`. With no column to act on they report `No columns to collapse` / `No columns to expand`. `X` and the header arrows collapse and expand silently, except that `X` with no column focused shows `No column selected`.
- Deleting a column asks `Delete column '<title>'?`, adding `<n> task(s) will be moved to Unsorted / Inbox.` when it holds tasks. Its tasks move to Unsorted / Inbox with `boardidx` 0, its own collapsed entry is removed, and its groups' collapsed entries move with the tasks (see [Group Header Anatomy](#group-header-anatomy)).
- Adding, editing, deleting, reordering and merging columns saves `board_config.json` and commits it as `ait: Update board_config.json`. A successful commit is silent. When the commit fails, the board shows `Columns saved but NOT committed (<detail>). Clear it with: <command>`, naming the command that commits the file. Collapsing and expanding write only your local settings and commit nothing.
- The "Unsorted / Inbox" column always appears on the far left when it contains tasks. It is not listed in the column management dialog and cannot be edited, deleted or reordered. It can be collapsed, used as a merge source while it holds tasks, and used as a merge destination.
- A collapsed column shows a focusable `···` placeholder, so the arrow keys still reach it. An expanded column with no visible cards shows `(empty)`, or `(hidden by filter)` when the active filter or search hides all of its cards. Task movement (`Shift+Left` / `Shift+Right`) skips collapsed columns, and `m` never offers one as a destination.
- Column management applies to the columns you configure, so `e`, `Ctrl+Left` / `Ctrl+Right` and `X` are hidden in the In-Flight, By-Topic and By-Trail views, which render lanes derived from task state, topics or a trail instead of the columns you configure. Choosing "Manage Columns" or "Merge Columns" from the command palette there shows `Column management is unavailable in In-Flight / By-Topic / By-Trail — those views render derived lanes, not columns.` The palette's "Add Column", "Edit Column", "Delete Column", "Collapse Column" and "Expand Column" still act on your columns there.

#### Merging columns

A merge moves every task out of one or more source columns into a destination column, then removes the sources:

1. **Merge FROM** lists the configured columns, and Unsorted / Inbox when it holds tasks; check one or more. With fewer than two columns to choose from, the board shows `Merging needs at least two columns to choose from`.
2. The destination picker, `Select column to merge into:`, lists the remaining columns, and Unsorted / Inbox unless it is a source. With none left, the board shows `No destination column left to merge into`.
3. The confirmation names the source columns, the destination and how many tasks will move to the bottom of the destination.

The moved tasks land at the bottom of the destination with fresh indices; they do not keep their old positions. Each source's tasks keep their relative order, and the sources are processed in the configured column order, with Unsorted / Inbox last. The removed columns are dropped from your collapsed columns, and their groups' collapsed entries move to the destination.

A merge writes each task as it moves it and does not undo those writes when a later step fails. The result message says what happened and what to do:

| Message | Meaning |
|---------|---------|
| `Merged <n> tasks into <destination>` | Every task moved and the sources are removed. |
| `Merge refused — nothing changed (<column>: <reason>, …)` | The request was invalid and nothing was written. The reasons are `no_source_columns`, `duplicate_source`, `source_is_destination`, `unknown_column` and `unknown_destination`. |
| `Merged <n> of <m> into <destination> — <k> failed, re-run to finish.` | Some tasks did not move. A source that still holds tasks stays on the board, and re-running the merge finishes the job. |
| `Merged <n> into <destination>; source columns kept because unreadable task file(s), cannot verify a column is empty: <files> — fix those file(s) and re-run the merge to finish.` | While any task file cannot be read, the board cannot prove a source is empty, so it keeps every source. Fix the named files, then re-run the merge. |
| `Merged <n> tasks into <destination>, but the column list was not saved — re-run the merge to finish.` | The tasks moved, but `board_config.json` could not be written, so no column was removed. Re-run the merge. |
| `Merged <n> into <destination>; columns removed, but collapsed state was not saved — it self-heals on next launch.` | The merge is complete; only your local collapsed state could not be saved. Do not re-run the merge: the next time the board starts, it drops the collapsed entries of columns that no longer exist. |

### Color Palette

When adding or editing a column, you can choose from 8 predefined colors:

| Color | Hex |
|-------|-----|
| Red | `#FF5555` |
| Orange | `#FFB86C` |
| Yellow | `#F1FA8C` |
| Green | `#50FA7B` |
| Cyan | `#8BE9FD` |
| Purple | `#BD93F9` |
| Pink | `#FF79C6` |
| Gray | `#6272A4` |

### Marking and Moving Tasks

Marking selects parent tasks for a bulk move. `Space` marks or unmarks the focused card in the All, Locked and Free views; In-Flight, By-Topic and By-Trail render lanes derived from task state, topics or a trail, so `Space` is hidden there.

- Every parent card in those views starts its title row with a mark glyph: `✓` in bold yellow (`#F1FA8C`) when marked, `□` in gray (`#6272A4`) when not. The glyph is always present, so rows never shift when you toggle one.
- `Space` on a child card shows `Child tasks move with their parent — mark the parent instead.` and marks nothing.
- Marks stay through a search and through the Git (`g`) and Type (`t`) add-ons, so a marked card can be hidden from view. Switching to a different base view (`a`, `l`, `f`, `i`, `y`, `z`) clears every mark, and so does a completed move.
- Each refresh drops marked tasks that are no longer on the board, such as a task another session archived, and names them: `Unmarked <n> task(s) no longer on the board: <files>`, with up to three file names.
- The command palette's "Clear Selection" unmarks everything and reports `Cleared <n> mark(s)`, or `Nothing marked`.

`m` decides what to move from what is marked and focused:

| State | `m` moves | Review dialog |
|-------|-----------|---------------|
| Tasks are marked | every marked task, whatever is focused | always |
| Nothing marked, a parent card focused | that card | skipped |
| Nothing marked, a column placeholder focused | every task in that column, including tasks the active filter hides; an empty column shows `No tasks in <column>` | always |
| Nothing marked, a child card focused | nothing: `m` is hidden; the command palette's "Move Tasks to Column" shows `Child tasks move with their parent — move the parent instead.` | — |
| Nothing marked, a group header focused | nothing: `m` is hidden; the command palette's "Move Tasks to Column" shows `Select tasks, or a column, to move — moving a whole group as a block is not implemented yet.` | — |

The review dialog, **Move tasks to column**, lists each task as `[<column>] t<N> <title>` in board order: Unsorted / Inbox first, then the columns from left to right, and each column from top to bottom. Every row starts checked; `Space` unchecks one, `Enter` confirms, `Esc` cancels. Confirming with no row checked shows `No tasks selected`.

The destination picker, `Select column to move to:`, lists the columns the tasks can move to. It omits collapsed columns, and the column the whole selection already sits in; a column that only some of the selected tasks occupy stays on the list. Unsorted / Inbox is offered only while it holds tasks and is not collapsed. With nothing left to offer, the board shows `Nowhere to move to — every other column is collapsed, and the selection already sits where it is.`

The moved tasks are appended to the bottom of the destination in the order you reviewed them, focus follows the last one, and the board reports `Moved <n> task(s) to <column>`.

The whole selection is checked before anything is written. If a selected task has left the board, nothing is written and the board names it: `Selection is stale — no longer on the board: <files>. Press r to refresh, then retry.` before the review, or `Move refused, nothing written — no longer on the board: <files>. Press r to refresh.` when a task leaves the board while the dialogs are open. Once the check passes, the tasks are saved one at a time, and a save that fails partway is not undone: the tasks saved before it stay moved.

### Task Metadata Fields

The board reads and displays the following frontmatter fields from task files:

| Field | Type | Editable from Board | Description |
|-------|------|---------------------|-------------|
| `priority` | string | Yes (cycle) | `low`, `medium-low`, `medium`, `medium-high`, or `high`. Saving a changed priority also records it as confirmed by you, in [`priority_verified_at`]({{< relref "/docs/development/task-format" >}}), and removes the reasons and explanation written for the old one |
| `effort` | string | Yes (cycle) | `low`, `medium`, or `high` |
| `risk_code_health` | string | Read-only | `low`, `medium`, or `high`, set by the [risk-evaluation planning step]({{< relref "/docs/workflows/risk-evaluation" >}}). Shown in the task detail's collapsed **Risk** section, only when set |
| `risk_goal_achievement` | string | Read-only | `low`, `medium`, or `high`, set by the [risk-evaluation planning step]({{< relref "/docs/workflows/risk-evaluation" >}}). Shown in the task detail's collapsed **Risk** section, only when set |
| `status` | string | Yes (cycle) | The cycle offers `Ready`, `Editing`, `Implementing` and `Postponed`. A `Done` or `Folded` task shows every cycle field, its status included, as plain text |
| `issue_type` | string | Yes (cycle) | Loaded from `task_types.txt` (a new project starts with these: bug, chore, documentation, enhancement, feature, manual_verification, performance, refactor, style, test) |
| `labels` | list | Read-only | Tag list, displayed comma-separated |
| `depends` | list | Read-only* | Task IDs this task depends on. *Can remove stale references. |
| `assigned_to` | string | Read-only | Person assigned to the task |
| `issue` | string | Read-only | URL to external issue tracker |
| `pull_request` | string | Read-only | URL to external pull request / merge request (set by `ait pr-import`) |
| `contributor` | string | Read-only | PR author username, displayed as `@username` on the card |
| `contributor_email` | string | Read-only | PR author email (shown in detail dialog) |
| `implemented_with` | string | Read-only | Coding agent and model used to implement the task (e.g., `claudecode/opus4_6`) |
| `plan_approved_at` | string | Read-only | Timestamp of a plan that was approved with implementation deliberately deferred. Only the task workflow writes and clears it; the board shows it and offers no way to edit it. Surfaces as the card's `· Planned` qualifier, as an [In-Flight lane](#in-flight-lanes-and-workflow-phases), and as `Plan approved:` under Tracking & provenance. |
| `created_at` | string | Read-only | Creation timestamp (YYYY-MM-DD HH:MM) |
| `updated_at` | string | Auto-updated | Updated automatically on save |
| `children_to_implement` | list | Read-only | Child task IDs for parent tasks |
| `folded_tasks` | list | Read-only | Task IDs that were merged into this task |
| `folded_into` | string | Read-only | Task ID this task was folded into |
| `anchor` | string | Yes | Topic root used by the By-Topic view. Empty means the task is its own topic root, except a child task, which stays in its parent's topic. Setting it moves the task into the topic rooted at that task id. |
| `file_references` | list | Read-only | Pointers to source files / line ranges (e.g., `foo.py:10-20`). Pressing **Enter** on a focused row opens `ait codebrowser` at the referenced location (see [Opening file references](#opening-file-references); the workflow is in [Creating Tasks from Code]({{< relref "/docs/workflows/create-tasks-from-code" >}})). |
| `boardcol` | string | Auto-managed | Column ID (set by board operations) |
| `boardidx` | integer | Auto-managed | Sort index within column (set by board operations) |
| `boardgroup` | string | Auto-managed | Group slug within the column (see [Group Header Anatomy](#group-header-anatomy)) |

### Board Data Fields

The board writes `boardcol`, `boardidx` and `boardgroup` itself. Their rules:

- `boardcol`: a task without it appears in the "Unsorted / Inbox" column, as does a task carrying an explicit `"unordered"`; the two states are one column. A non-string value (such as `boardcol: 42`, which YAML parses as an integer) matches no column at all and renders nowhere.
- `boardgroup`: the slug is the group's identity. There is no group registry, no group ID and no stored title, so two spellings are two different groups, and `ait update --boardgroup` rejects a slug outside `[a-z0-9_]+` instead of normalizing it into another. An explicit `""` means "deliberately ungrouped", which is not the same as the field being absent.
- `boardidx`: lower values appear higher; ties are broken by filename. Values are widely spaced rather than consecutive, and may be negative: a move writes only the moved task's file, placing it in the gap between its new neighbours instead of renumbering the column. Only the relative order is meaningful. When repeated moves into the same position use up a gap, the board renumbers that one column automatically.

These fields are always written last in the frontmatter. To write them, the board reloads the task file and saves only the fields the operation changed, so a change to any other field that is already on disk when the file is reread is kept. A field the board writes replaces the value on disk, even one another session changed, for example when both move the same card. A change saved by another writer between the reload and the save can still be lost.

### Lock Status Display

Lock information is not stored in task files. The board reads the locks from the shared `aitask-locks` branch on startup, on every manual or automatic refresh, after a sync, on entering the In-Flight view, and after a lock or unlock.

| Display Location | Locked | Unlocked |
|------------------|--------|----------|
| **Task card** | `🔒 user@example.com` (additional line) | No lock line shown |
| **Task detail** | `🔒 Locked: user@co on hostname since timestamp` | `🔓 Lock: Unlocked` (dimmed) |

Locks older than 24 hours show a `(may be stale)` warning in the detail view.

Taking a lock shows `Locked t<N>` and closes the task detail dialog; a failure shows `Lock failed: <error>`. Releasing one shows `Unlocked t<N>`, or `Unlock failed: <error>`.

**Button states in detail dialog:**

| Button | Enabled when | Disabled when |
|--------|-------------|---------------|
| 🔒 Lock | Task is unlocked AND status is not Done/Folded AND not read-only | Task is already locked, or Done/Folded/read-only |
| 🔓 Unlock | Task is locked | Task is not locked |

Unlocking a task whose status is `Implementing` and that is assigned to someone opens **Reset task t\<N\>?**, which shows the status and the assignee. **Reset to Ready** sets the status to `Ready` and clears the assignment; **Keep current** leaves both as they are.

For details on the underlying lock mechanism, see the [`ait lock` command reference]({{< relref "/docs/commands/lock" >}}).

### Modal Dialogs Reference

| Dialog | Trigger | Purpose |
|--------|---------|---------|
| **Task Detail** | `Enter` on card / double-click (on a parent whose child tasks are collapsed, in a view where `x` is offered, a double-click expands them instead) | View/edit task metadata (including [follow-up provenance](#reading-and-changing-the-kind-in-task-detail)), lock status, pull request link, contributor info, and content; buttons **Pick**, **Brainstorm**, **🔒 Lock**, **🔓 Unlock**, **Close**, **View Plan**, **Save Changes**, **Revert**, **Edit**, **Name** and **Delete/Archive** |
| **Follow-up Kind** | `Enter` on the Follow-up row in Task Detail | Pick the task's follow-up kind, or remove it |
| **Create Task** | `n` | Run `ait create`; see [Launch Dialogs](#launch-dialogs) |
| **Pick Task t\<N\>** | `p` on a card / **Pick** in Task Detail | Choose the agent, model and profile, then run the pick; see [Launch Dialogs](#launch-dialogs) |
| **Brainstorm Task t\<N\>** | `b` on a card / **Brainstorm** in Task Detail | Run the brainstorm TUI for the task; see [Launch Dialogs](#launch-dialogs) |
| **Rename Task t\<N\>** | **Name** in Task Detail | Edit the task's file name after the fixed `t<N>_` prefix; see [Git Integration Details](#git-integration-details) |
| **Column Manage** | `e` / command palette "Manage Columns" | List every column with its position, color, ID and task count; Add, Edit, Delete and Merge buttons, `Enter` to edit and `Shift+Up`/`Shift+Down` to reorder |
| **Column Edit** | Command palette "Add/Edit Column" / click `✎` in column header / Add or Edit in Column Manage | Set column title and color |
| **Column Select** | Command palette "Edit/Delete/Collapse/Expand Column" | Pick which column to act on |
| **Column Multi-Select (Merge from)** | "Merge" in Column Manage / command palette "Merge Columns" | Pick one or more source columns to merge (Unsorted / Inbox is offered only when it holds tasks) |
| **Column Select (Merge into)** | Confirming the merge sources | Pick the destination column (the chosen sources are omitted; Unsorted / Inbox is offered unless it is a source) |
| **Merge Confirm** | Confirming the destination | Names the source columns, the destination, and how many tasks will move |
| **Move Tasks to Column** | `m` with tasks marked or a column placeholder focused / `M` in By-Trail / command palette "Move Tasks to Column" or "Move Wave to Column" | Review which tasks will move before a destination is chosen: in board order for marked tasks or a column, in wave order for `M`; see [Marking and Moving Tasks](#marking-and-moving-tasks) |
| **Column Select (Move to)** | Confirming the review, or `m` on a single focused card | Pick the destination column (collapsed columns and the column the whole selection already occupies are omitted) |
| **Delete Column Confirm** | After selecting column to delete | Confirm column deletion; warns about task count |
| **Commit Message** | `c` or `C` key | Lists the task files to commit and an editable message; see [Git Integration Details](#git-integration-details) |
| **Delete or Archive** | **Delete/Archive** button in task detail | Lists explicit dependencies and related (or sibling) tasks to check, the files **Delete** removes, and what **Archive** moves to `archived/` or deletes; **Delete**, **Archive** (disabled, with the reason shown, when something blocks the archive) and **Cancel** |
| **Dependency Picker** | `Enter` on Depends field (multiple deps) | Select which dependency to open; one that cannot be found is listed as `t<N> (not found)` |
| **Remove Dep Confirm** | `Enter` on a dependency that cannot be found | Offer to remove the stale dependency reference |
| **Child Picker** | `Enter` on Children field (multiple children) | Select which child task to open |
| **Folded Task Picker** | `Enter` on Folded Tasks field (multiple) | Select which folded task to view (read-only) |
| **File Reference Picker** | `Enter` on File Refs field (multiple entries) | Select which file reference to open in the codebrowser |
| **Lock Email** | "🔒 Lock" button in task detail | Enter the lock owner's email, pre-filled from `userconfig.yaml` or else `emails.txt`; confirming takes the lock |
| **Unlock Confirm** | "🔓 Unlock" button, when your email is known (from `userconfig.yaml` or `emails.txt`) and the lock is held under another one; with no known email, any lock is released at once | Shows lock details (who, where, when); offers "Force Unlock" or "Cancel" |
| **Sync Conflict** | Sync detects merge conflicts | Shows conflicted files; offers "Launch agent to resolve" (coding agent dialog), "Resolve Interactively" or "Dismiss"; see [Sync Results](#sync-results) |
| **Settings** | `O` key / command palette "Settings" | Configure board settings (auto-refresh interval, sync on refresh); see [Column Configuration](#column-configuration) |

**Task Detail keys.** Each Task Detail button has a key, marked in its label: `p` **Pick**, `b` **Brainstorm**, `l` **Lock**, `u` **Unlock**, `c` **Close**, `v` **View Plan** (**View Task** while the plan is shown), `s` **Save Changes**, `r` **Revert**, `e` **Edit**, `n` **Name** and `d` **Delete/Archive**. A key does nothing while its button is disabled. The upper-case letters do the same, except `V`, which opens the plan full screen, or shows `No plan file found`. `Escape` closes the dialog. The keys can be rebound like the board's own.

### Launch Dialogs

`n`, Pick and Brainstorm open a launch dialog before anything runs, except in the cases listed below the table. The dialog shows the command in an editable field. Its **Direct** tab has **Copy cmd** and **Run in terminal**. When `tmux` is installed, a **Tmux** tab adds **Run in tmux**, which runs the command in a new window, or a split, in the session you choose. The tabs are always in that order; the Tmux tab is selected when the dialog opens if the board runs inside tmux or `tmux.prefer_tmux` is set in `project_config.yaml`.

**Run in terminal** opens the command in a terminal emulator (see [Environment Variables](#environment-variables) for the search order). When none is found, the board suspends and runs the command in its own terminal, then reloads the tasks when the command ends.

| Dialog | Opened by | Runs | Choices | After a tmux launch |
|--------|-----------|------|---------|---------------------|
| **Create Task** | `n` | `ait create` | none: `ait create` is not a coding agent, so there is no agent, model or profile choice | the board tries to add a minimonitor, for a new window and for a split |
| **Pick Task t\<N\>** | `p` on a focused card, or **Pick** in Task Detail | `/aitask-pick <N>` in the agent configured for the [`pick` operation]({{< relref "/docs/commands/codeagent" >}}#operations) | the agent and model (`Agent:` row) and the execution profile (`Profile:` row) | the board tries to add a minimonitor only when the launch opened a new window, never for a split |
| **Brainstorm Task t\<N\>** | `b` on a focused card, or **Brainstorm** in Task Detail | `ait brainstorm <N>`, the [brainstorm TUI]({{< relref "/docs/tuis/brainstorm" >}}) | none | no minimonitor is added |

- `p` first looks for an agent window already running for the task. When it finds one, it switches to it and shows `Switched to existing agent window for t<N>` instead of opening the dialog. The **Pick** button in Task Detail does not look for a running window.
- On both routes, the board opens the Pick Task dialog when the pick command can be resolved. When it cannot, the board skips the dialog and runs `ait codeagent invoke pick <N>` directly, in a terminal emulator or with the board suspended.
- The **Pick** button is disabled for Done, Folded and read-only tasks.
- `b` and **Brainstorm** first look for this project's `brainstorm-<N>` window. When they find one, the board switches to it and shows `Switched to existing brainstorm for t<N>` instead of opening the dialog. `b` on a locked task shows `Task is locked — brainstorm disabled`, and the **Brainstorm** button is disabled for Done, Folded, read-only and locked tasks.
- Whether a minimonitor appears depends on its spawn conditions; see the [minimonitor lifecycle]({{< relref "/docs/tuis/minimonitor/reference" >}}#lifecycle).

### Task Relationships

The task detail dialog shows each relationship as a focusable field. The fields sit in collapsed sections: **Tracking & provenance** holds Issue and Pull Request, **Lock & files** holds File Refs, and **Dependencies & hierarchy** holds the rest. Expand the section, move to the field with `Up` / `Down` and press `Enter`:

| Field | `Enter` |
|-------|---------|
| **Depends** | Opens the dependency's detail dialog; an archived dependency opens read-only. With several dependencies, the Dependency Picker lists them first. A dependency that cannot be found, active or archived, is listed as `t<N> (not found)`, and `Enter` on it offers to remove the stale reference. When you confirm, the board checks again: the reference is kept when the task exists by then, or when a task file or archive it needs cannot be read. In a read-only detail, such as an archived task's, it only reports `t<N> not found.` While the dialog has unsaved changes, removal waits: save them first, or close and reopen the dialog to discard them. |
| **Verifies** | Opens the verified task's detail dialog; an archived one opens read-only. With several entries, a picker lists them first. An entry that cannot be found is listed as `t<N> (not found)`, and `Enter` on it, or on the field when it holds only that entry, offers to remove it from `verifies`. When you confirm, the board checks again: the entry is kept when the task exists by then, or when a task file or archive it needs cannot be read. In a read-only detail, such as an archived task's, it only reports `t<N> not found.` While the dialog has unsaved changes, removal waits: save them first, or close and reopen the dialog to discard them. |
| **Cross-repo deps** | Opens the linked task in another project in a read-only popup, as `#` does; with several, a picker lists them first. |
| **Children** | Opens the child task's detail dialog. With several children, the Child Picker lists them first. |
| **Parent** | Opens the parent task's detail dialog. |
| **Folded Tasks** | Opens the folded task's detail dialog read-only. With several, the Folded Task Picker lists them first. |
| **Folded Into** | Opens the task this task was folded into. |
| **File Refs** | Opens the entry in the codebrowser; with several entries, a picker comes first. See [Opening file references](#opening-file-references). |
| **Issue** | Opens the issue URL in your default web browser. |
| **Pull Request** | Opens the pull request URL in your default web browser. |

An archived task found this way opens read-only.

### Opening file references

The **File Refs** row in Task Detail shows the task's `file_references` entries
as written, comma-separated, or `(none)` dimmed when the list is empty. Expand
the **Lock & files** section, focus the row with **Up** / **Down** or **Tab**, and
press **Enter**:

| Entries | Enter |
|---------|-------|
| 0 | Nothing happens |
| 1 | Opens that entry in the codebrowser |
| 2 or more | Opens the File Reference Picker; the entry you pick opens in the codebrowser, and **Escape** or Cancel closes the picker |

The entry opens in the codebrowser of this project's tmux session. That is the
session the board runs in when the session belongs to this project, and
otherwise the session named by the project's `tmux.default_session` setting,
when that session is running and belongs to this project. If the session
has a window named `codebrowser`, the board makes it that session's current window and that
codebrowser moves to the file at its next check, which runs once a second; otherwise the board opens
a new `codebrowser` window on the file. When the project has no running tmux
session, the board shows the warning "No tmux session of this project to focus
the codebrowser in" and opens nothing. When a tmux command fails, the board
shows the error `Codebrowser launch failed: <err>`, where `<err>` names the
command that failed, such as `tmux new-window failed`. When you press **Enter** on
several entries in quick succession, the last one wins. How the codebrowser
places the cursor and selection for a range is in the
[codebrowser reference]({{< relref "/docs/tuis/codebrowser/reference" >}}#opening-a-file-at-a-line-range).

### Git Integration Details

The board detects whether task data lives on a separate `aitask-data` branch (in the `.aitask-data/` worktree) or on the current branch (legacy mode), and works the same way in both. In branch mode, every commit the board makes goes to the `aitask-data` branch, never to the code branch.

**Modified tasks.** On startup and after each refresh, the board finds the task files (`.md` under `aitasks/`) with uncommitted changes, and shows their task number in orange, followed by an orange asterisk (*). New files count too, including the first child task of a parent, whose directory git does not track yet.

**Commit.** `c` and `C` open the Commit Message dialog, which lists the task files and offers an editable message: `ait: Update t<N>: <title>` for one task, `ait: Update tasks: t<N>, t<M>` for several. The commit contains only the listed task files, never their plan files. The board reports `Committed <n> file(s)`, or `Changes NOT committed` followed by the reason. Afterwards it re-reads which task files have uncommitted changes, so the asterisks update.

**Revert.** **Revert** discards the task file's unstaged changes and restores the version in git's index, which is the last committed version unless a newer one was staged. It reports `Reverted to last committed version` in both cases. It is enabled only while the file has uncommitted changes, and never for Done, Folded or read-only tasks. When git cannot restore the file, it reports `Revert failed: <reason>`. This happens, for example, for a new task file git does not track yet: the board counts it as changed (see **Modified tasks** above), so **Revert** is enabled, but git has no version of it to restore.

**Delete.** **Delete** in the Delete or Archive dialog removes the files that dialog lists (the task file, its plan, and for a parent its child tasks and their plans), removes child task and plan directories left empty, and commits the deletion as `ait: Delete task t<N> and associated files`. The board reports `Deleted task t<N>`, or `Task t<N> deleted but NOT committed` when the commit fails.

- Tasks folded into the deleted task are unfolded first: their status returns to `Ready` and `folded_into` is cleared. When that fails, nothing is deleted.
- Deleting a child task also removes it from its parent's `children_to_implement`. When the parent then has no child left and is not Done, the board offers to archive it.
- **Delete/Archive** is disabled for Done, Folded, Implementing and read-only tasks.

**Rename.** **Name** in Task Detail opens **Rename Task t\<N\>**, which keeps the `t<N>_` prefix fixed and lets you edit the rest of the file name; **Rename** confirms. The board lowercases the new name, turns spaces into `_`, drops every character other than `a`–`z`, `0`–`9` and `_`, collapses repeated `_`, trims leading and trailing `_` and cuts the result to 60 characters. When the result is empty the board shows `Invalid name after sanitization`, and when it equals the current name, `Name unchanged`. The task file and its plan file, when there is one, are renamed and committed as `ait: Rename t<N>: <new name>`, with the name's `_` shown as spaces. The board reports `Renamed to <file>`, `Renamed to <file> but NOT committed (<detail>). Clear it with: <command>`, or `Rename failed: <error>`, then runs a sync that reports as `s` does (see [Sync Results](#sync-results)). **Name** is disabled for Done, Folded, read-only and locked tasks.

Column changes commit `board_config.json` on their own; see [Column Management](#column-management).

### Sync Results

`s` (`S` in the By-Trail view) runs `ait sync` for the task data and shows `Syncing with remote...` while it runs. With **Sync on refresh** set to `yes` in the Settings dialog, each auto-refresh runs the same sync instead of only reloading the task files.

Two time limits apply, and they are separate. Each git network step of the sync, a fetch or a push, gives up after 10 seconds, and the result is `Sync: No network`. The board also gives the whole sync a 30-second deadline. When that deadline passes, the board starts stopping the sync's processes and reports only after that cleanup, so the message comes after the 30 seconds, not at them. The cleanup may not be able to confirm that every process stopped (see the last two rows below).

A manual sync shows every result. Sync on refresh shows only the results marked "always" below:

| Message | Meaning | Shown |
|---------|---------|-------|
| `Sync: Synced` | Local changes pushed and remote changes pulled | manual sync only |
| `Sync: Pushed` | Local changes pushed, nothing to pull | manual sync only |
| `Sync: Pulled` | Remote changes pulled, nothing to push | manual sync only |
| `Already up to date` | Nothing to push or pull | manual sync only |
| `Sync: Auto-merged conflicts` | Conflicts were found and all resolved automatically | manual sync only |
| `Sync: Merged — protected files left uncommitted` | A diverged branch was merged; files another live session holds were left uncommitted | manual sync only |
| `Sync: No network` | A fetch or push timed out or failed | manual sync only |
| `Sync: No remote configured` | The task data has no remote | manual sync only |
| `Sync timed out` | The 30-second deadline passed, and every process of the sync was confirmed stopped | manual sync only |
| `Sync deferred: <reason>` | The sync deliberately did less than a full cycle; `(<detail>)` follows the reason when there is one. The reasons are listed under [`ait sync` batch output]({{< relref "/docs/commands/sync" >}}#batch-output-protocol) | always |
| `Sync error: <message>` | An unexpected error | always |
| `Sync script not found` | The sync script could not be started | always |
| Sync Conflict dialog | Conflicts that need resolving | always |
| `Sync: sync timed out after 30s; its processes could not be confirmed stopped (session <id>)` | The deadline passed, and the cleanup could not confirm that every process of the sync stopped | always |
| `Sync skipped: a timed-out sync (session <id>) may still be changing task data` | A sync was requested while such a session may still be running | always |

After a timed-out sync that could not be confirmed stopped, the board refuses later syncs with the `Sync skipped` error above. It also refuses to open the external editor, to run the interactive sync, and to run a launch with the board suspended, with `A timed-out sync (session <id>) may still be changing task data — <action> refused until it stops`. Each attempt checks the session again, and the refusals end once it has no processes left. While a sync is running, the same actions are refused with `Sync in progress — <action> again when it finishes`.

After a result other than a conflict, a time-out, a skip or a missing script, the board reloads the task files and redraws.

The Sync Conflict dialog, **Sync Conflict Detected**, lists the conflicted files and offers three choices:

- **Launch agent to resolve** opens the agent command dialog for a coding agent that resolves the conflicts. Nothing is launched until you press this button, including when sync on refresh raised the dialog. The agent's prompt names the conflicted files and asks the agent to resolve them in a separate git worktree and push the resolved result to the remote. Working in a separate worktree keeps the shared task-data checkout usable by other sessions.
- **Resolve Interactively** runs `ait sync` interactively, in a terminal emulator or with the board suspended, where you resolve each conflicted file.
- **Dismiss** closes the dialog; the conflicts remain for the next sync.

**Sync on refresh** is always offered in the Settings dialog, but it syncs only when the task data is on the separate `aitask-data` branch (the `.aitask-data/` worktree exists). Otherwise each auto-refresh only reloads the task files. The subtitle reads `Auto-refresh: <n>min + sync` while auto-refresh is on and Sync on refresh is `yes`, `Auto-refresh: <n>min` with Sync on refresh off, and `Auto-refresh: off` when auto-refresh is off, in which case nothing syncs on its own. In By-Trail with a trail open, the subtitle shows the trail instead (see [By-Trail](#by-trail)).

### Configuration Files

| File | Format | Purpose |
|------|--------|---------|
| `aitasks/metadata/board_config.json` | JSON | Column definitions (`columns`) and their order (`column_order`), shared with the project. Created with the default columns when missing; column changes commit it |
| `aitasks/metadata/board_config.local.json` | JSON | Your own board settings (every `settings` key): auto-refresh, sync on refresh, collapsed columns and groups, the Type add-on's selection, the By-Topic sort order. Written at launch when `board_config.json` does not exist yet (the board writes both files then), on every column change, and whenever you change one of these settings. Not committed |
| `aitasks/metadata/task_types.txt` | Text (one per line) | Valid issue types for the Type cycle field. When it is missing or empty, the board offers `bug`, `feature` and `refactor` |

See [Column Configuration](#column-configuration) for the keys of both JSON files.

### Command-Line Options

| Option | Effect |
|--------|--------|
| `--focus <id>` | Selects that task's card once the board has loaded. `<id>` is `12`, `t12` or a child id such as `12_3`; anything else is refused before the board starts. A child's parent card is expanded so the child is visible |

Other tools ask a board that is already running to show a card, instead of starting a second board: the [sitrep TUI]({{< relref "/docs/tuis/sitrep" >}})'s **`b`** does this, and starts a board with `--focus` only when none runs in the project's tmux session. The running board then behaves as with `--focus`, with these messages:

- While a dialog is open, the card waits: `t<id> will be shown when this dialog closes`.
- An archived task: `t<id> is archived — it is not on the board`.
- An unknown id: `t<id> not found`.
- A card the current view hides: `t<id> is not visible in the current view (a filter, a collapsed column or a trail view hides it)`.

### Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `EDITOR` | `nano` (Linux/macOS), `notepad` (Windows) | External editor opened by the "Edit" button |
| `TERMINAL` | Auto-detected | Terminal emulator for **Run in terminal** in the launch dialogs, and for a pick launched without the dialog. Used only when the command is found on `PATH` |
| `AIT_USE_PYPY` | unset | Which interpreter `ait board` uses: `1` requires PyPy (an error when it is not installed), `0` uses CPython, and unset uses PyPy when it is installed, else CPython. See [PyPy Runtime]({{< relref "/docs/development/pypy" >}}) |
| `AIT_PYTHON` | unset | The CPython interpreter to use, ahead of the framework's own venv; applies when the board runs on CPython |

**Terminal auto-detection order:** `$TERMINAL`, then `alacritty`, `kitty`, `ghostty`, `foot`, `x-terminal-emulator`, `xdg-terminal-exec`, `gnome-terminal`, `konsole`, `xfce4-terminal`, `lxterminal`, `mate-terminal`, `xterm`. If none is found, the board suspends to run commands in the current terminal.

---

**Next:** [Monitor]({{< relref "/docs/tuis/monitor" >}}): the dashboard of every pane in your tmux session.
