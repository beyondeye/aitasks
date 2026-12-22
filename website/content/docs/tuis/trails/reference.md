---
title: "Feature Reference"
linkTitle: "Reference"
weight: 20
description: "Keybindings, refresh semantics, shortcut scope and launch details for ait trails"
maturity: [experimental]
depth: [advanced]
---

## Keybindings

Every key below can be rebound. Press **?** for the in-place editor, or open
[Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}). See
[Shortcut scope](#shortcut-scope) for how a rebind here relates to the board.

| Key | Action | Context |
|-----|--------|---------|
| `s` | Re-scan the project for trails, then open the trail selector | Any time; the selector also opens (after a scan) on launch |
| `[` / `]` | Previous / next tab; wraps around | Two or more tabs open |
| `1`–`9` | Go to tab 1–9 | That tab exists |
| `Ctrl+W` | Close the active tab | A tab is open |
| `r` | Re-read task files from disk and redraw the loaded trail | Trail selected |
| `d` | Fetch the active trail again from storage and re-check its freshness | Trail selected |
| `R` | Open the agent workflow that re-authors the active trail | Trail selected; not while a launch is already starting |
| `v` | Open the trail's summary in a scrollable dialog | The trail has a summary |
| `h` | Remove the tab's [task highlight](#task-highlight) | The tab has a highlight |
| `L` | Search the other projects for trails linked to the active one, and jump to one. See [Linked trails and the jump](#linked-trails-and-the-jump) | The trail has loaded (hidden while it loads or after it failed to load) |
| `T` | Open the `/aitask-trail` creation workflow for the focused task; the workflow confirms before it writes | Focused live local card. On a ghost card it warns `T needs a live local task under focus`; with nothing focused it is hidden |
| `p` | Open the `/aitask-pick` launch dialog for the focused task, the same dialog as the board's `p`. If an agent window for that task is already running, switch to it instead | Focused live local card (hidden on a ghost card or with nothing focused) |
| `Enter` | Open the focused member's detail screen; a double-click on a card does the same | Focused card |
| `Up` / `Down` / `Left` / `Right` | Move between cards and waves | |
| `j` | TUI switcher | |
| `?` | Shortcut editor | |
| `q` | Quit | |

### In the trail selector

The selector has two panes. On the left, a search box above the list of trail titles; on the right, the details of the highlighted trail: its owner task, scope, recorded freshness, when it was generated, the tasks it shares with other trails and, for a trail that could not be loaded, the error and its recorded versions. The search box keeps the keyboard focus, so you can type at any time.

| Key | Action |
|-----|--------|
| Typing | Filter the list by trail title. The letters only have to appear in order, so `bcw` finds `Beta crew` |
| `Up` / `Down` | Move between trails |
| `Enter`, or a click on a title | Open the trail in a new tab, or, on a row marked `● open`, switch to its tab |
| `PgUp` / `PgDn` | Scroll the details pane |
| `Tab` / `Shift+Tab` | Move between the search box and the Cancel button |
| `Ctrl+R` | Re-scan the project for trails and reopen the selector with the new list |
| `Escape` | Close the selector |

### In the detail screen

| Key | Action |
|-----|--------|
| `a` | Reveal the whole trail document, or return to the focused member's own material. Shown only when part of the document is held back from the member's view, or after it was revealed |
| `o`, or the **Description (o)** button | Open the task's description in a viewer. Shown when the task has a description |
| `Escape`, or the **Close** button | Close the detail screen |

On a live local card, a **Plain words** block follows the task header when a shadow agent has saved a plain-words description of the task. It is marked `out of date` or `cannot be checked` the same way as in the board's [task detail]({{< relref "/docs/tuis/board/reference" >}}#plain-words-in-task-detail), with the same refresh route. A ghost card shows none.

### In the linked-trails dialog

| Key | Action |
|-----|--------|
| `Up` / `Down` | Move between linked trails |
| `Enter`, or a click on a trail | Jump to the trail: open it in its project's `ait trails` and switch to that project's tmux session |
| `Escape`, or the **Cancel** button | Close the dialog |

### In the jump confirmation

Shown before the switch when the jump has something to tell you: the other project runs an older aitasks, or its session was started under a fallback name (see [The jump](#the-jump)).

| Button | Action |
|--------|--------|
| **Switch** | Go ahead and switch to the other project's session |
| **Stay here** (or `Escape`) | Stay in this session; nothing switches |

## What each refresh reads

| Key | Task files | Stored trail | List of trails |
|-----|------------|--------------|----------------|
| `r` | Re-read | Not read: the loaded copy is redrawn | Not read |
| `d` | Read by the freshness check; the cards keep the statuses from the last read. In a tab with a task highlight, the highlighted tasks' states are also re-read (see below) | Fetched again, then freshness re-checked | Not read |
| `s` | Every file read; a file with a usable cache entry is parsed again only when it changed | A trail with a usable cache entry is fetched only when its stored version changed; a checkout the cache cannot place, such as a linked git worktree without its own `.aitask-data`, fetches every trail | Re-scanned |
| `Ctrl+R` in the selector | Every file read; a file with a usable cache entry is parsed again only when it changed | A trail with a usable cache entry is fetched only when its stored version changed; a checkout the cache cannot place, such as a linked git worktree without its own `.aitask-data`, fetches every trail | Re-scanned |
| `[` / `]` / `1`–`9` | Not read | Not read | Not read; the tab is redrawn from memory |
| `R` | Read by the freshness check after the fetch that follows the launch; in a tab with a task highlight, the highlighted tasks' states are also re-read (see below). Re-read for the cards when the agent ran in this TUI's own terminal and exits | Fetched again right after the launch: for **Run in terminal** as soon as the command is handed over, before it is known whether the agent starts, and for **Run in tmux** once tmux has created its window or pane. A tmux launch that fails at once fetches nothing. The agent writes a new version after you confirm its proposal, and the view reloads it if it lands within about 30 minutes, subject to the watch rules in [Tabs](#tabs) | Not read |

The freshness check also reads the task files, to reach its verdict; that read does not change the statuses on the cards. [When the checks run](#when-the-checks-run) lists what starts it. In a tab with a [task highlight](#task-highlight), `r` also starts the cross-repo check when the files it re-read name a cross-repo task that was never checked. In such a tab, every reload of the trail (`d`, the fetch that follows an `R` or `T` launch, a scan that brings a changed version, or the version an `R` refresh was waiting for) also re-reads the states of the tasks the highlight follows from the task files.

None of `r`, `d`, `s` and the tab keys writes anything to the task data or the trails. In the working tree, a scan writes one thing, its cache, by default in `.aitask-cache/trail_discovery/`. `AIT_TRAIL_CACHE_DIR` moves it, and `AIT_TRAIL_CACHE=0` turns it off. A trail kept on the git-branch artifact backend can also be fetched from `origin` into the repository. Every scan reads all task files and archive bundles and checks their content against the cache. A file with a usable cache entry is parsed again only when it changed, and in most checkouts a trail with a usable entry is fetched only when its stored version changed; a checkout the cache cannot place, such as a linked git worktree without its own `.aitask-data`, fetches every trail. A file or trail without a usable entry (none yet, an invalid one, or a cache that is turned off) is parsed or fetched again. A file or trail the scan could not read cleanly is never cached. The cache belongs to this checkout and is safe to delete. Opening a trail that has no tab yet also re-reads the task files. `r` re-reads the task files for every tab, not only the active one: the other tabs show the new statuses when you switch to them. The statuses of [cross-repo entries](#cross-repo-entries) are checked together with the freshness check; [When the checks run](#when-the-checks-run) lists when. For the costs of each key and the drift reasons a card can show, see [By-Trail]({{< relref "/docs/tuis/board/reference" >}}#by-trail) in the board reference: the view is the same.

## Tabs

Every trail you open from the selector gets its own tab, in the row under the title bar. Trails found by a scan are only listed in the selector; they get a tab when you open them. A tab reads `<number> <title> <freshness>`:

| Mark | Meaning |
|------|---------|
| `★` | After the title: the tab has a [task highlight](#task-highlight) |
| `✓` | Current: the freshness check found no drift |
| `⚠` | Stale: the freshness check found drift |
| `⟳` | The freshness check is still running |
| `?` | The freshness check could not run |
| `✗` | The trail could not be loaded |
| `•` | The trail changed while its tab was in the background: a freshness result, a reload or a newer stored version arrived. Cleared when you switch to the tab |

Switching tabs reads nothing: no task files, no stored trail, no freshness check. Each tab keeps its last freshness result and the card you last focused in it. Click a tab to switch to it.

Closing the active tab shows the tab to its right, or to its left when it was the last one. Closing the only tab returns to the `no trail selected — press s` state.

When a scan (`s`, or `Ctrl+R` in the selector) finds a newer stored version of a trail that is open in a tab, that tab is updated and its freshness is re-checked.

`R` keeps watching for the new version after you switch to another tab, and reloads that trail's tab when the version lands within about 30 minutes; after that, press `d`. No watch starts when the trail's stored versions could not be listed at launch. Only one `R` refresh is watched at a time: starting `R` for a second trail stops watching the first (unless the second trail's versions could not be listed, so no new watch starts), so press `d` on the first trail once its refresh has finished. Closing a trail's tab stops the watch for that trail.

## Cross-repo entries

A trail can hold members that wait on tasks in another project and members that live in another project. Their cards show the other project's status, read live from that project. The same cards appear in the board's By-Trail view.

### Blocked members

A live local member whose task has `xdeprepo` and `xdeps` carries a `↗` line with one entry per linked task, and a `🌐 blocked (cross-repo)` line above it while it is blocked:

```text
🌐 blocked (cross-repo)
↗ backend#42 [Implementing], backend#16_2 (not checked)
```

| Entry | Meaning |
|-------|---------|
| `backend#42` | Checked: the linked task is `Done` |
| `backend#42 [Implementing]` | Checked: the linked task has another status, shown in brackets |
| `backend#42 (UNREACHABLE)` | Checked: the project does not resolve, the task does not exist there, or the check got no answer within 10 seconds |
| `backend#42 (checking…)` | The first check for it is running. A later check keeps showing the last result until the new one arrives |
| `backend#42 (not checked)` | No check has covered it yet, such as an `xdeps` entry added on disk and picked up with `r` |

`🌐 blocked (cross-repo)` appears only when a finished check finds a linked task that is not `Done`. An unreachable task counts as not done. An entry that was never checked, or whose first check is still running, never marks the member blocked.

### Members from another project

A trail member written as `backend#42` is a cross-repo member. It shows as a read-only ghost card, `👻 cross-repo member — read-only`, titled with the reference as the trail wrote it, and with a status line from its own project:

| Line | Meaning |
|------|---------|
| `📋 <Status>` | The task's current status in `backend` |
| `🌐 (UNREACHABLE)` | The project does not resolve, the task does not exist there, or the check got no answer within 10 seconds |
| `🌐 (checking…)` | The first check is running. A later check keeps showing the last result until the new one arrives |
| `🌐 (not checked)` | No check has covered it yet |

The ghost is marked landed (`✔` and struck through) only when its own project reports it `Done`.

### When the checks run

Opening a trail in a tab starts them, as do `d`, the fetch that follows an `R` launch, the fetch of the active trail that follows a `T` launch, a scan that brings a changed version of an open trail, and the new version an `R` refresh was waiting for (the tab reloads with `Trail artifact updated — reloading`). In the board, entering the By-Trail view and a sync start them too. They run in the background, together with the trail's freshness check. `r` and switching tabs start no check and reuse the last results, so an entry added since then reads `(not checked)` until the next check. A tab with a [task highlight](#task-highlight) is the exception: there `r` starts the cross-repo check, not the freshness check, when it finds an entry that was never checked. Such a tab also checks the tasks in other projects that the trail recorded as dependencies of its members. Those tasks have no card, and only the highlight's advice reads their status, so putting a highlight on an open tab starts a check for them. Leaving the board's By-Trail view while a check runs discards its result; returning to the view starts a new check.

## Task highlight

A highlight marks a set of tasks in a trail, and the tasks that must land before them. It is meant for a group of tasks that belong together, such as the tasks of one direction (a line of work) in the [sitrep]({{< relref "/docs/tuis/sitrep" >}}) list. You open a trail with a highlight through [`--highlight`](#launch-and-environment); a running `ait trails` receives one with the trail it is sent. Each tab has its own highlight. A highlight only changes what the tab shows: it is never saved in the trail, and `h` removes it.

### Card markers

A marked card has one extra line under its title. Each marker is a glyph and a text style, so it reads without colour.

| Line starts with | Style | Meaning |
|------------------|-------|---------|
| `★ direction` | Bold, and a heavy card border | A highlighted task. It reads `★ highlighted` when the highlight came with no direction name |
| `» critical path` | Bold | A task that must land before a highlighted task |
| `› advisory predecessor` | Italic | A task the trail suggests doing first; the highlighted tasks do not wait for it |

The rest of a `★` or `»` line says where the task stands:

| Text | Meaning |
|------|---------|
| `next` | Nothing the trail knows blocks the task, and its status is `Ready`: it can be picked |
| `in progress` | Nothing blocks it, and its status is `Implementing` |
| `on hold (<status>)` | Nothing blocks it, and its status is neither `Ready` nor `Implementing` (`Postponed`, for example) |
| `blocked by <n>` | A highlighted task that waits on `<n>` other tasks, counting the tasks those wait on. A `»` card reads `blocked` |
| `… · t40 unresolved (bundled)` | After `blocked`: one of the tasks it depends on is `Done`, but its file is packed in an archive bundle. `ait ls` shows the same task as blocked, so it cannot be picked |
| `cleared for dependents, awaiting landing` | The task's required gates have passed, so tasks that depend on it can start. It is not `Done` yet, and later waves still wait for it. A `»` card reads `awaiting landing` |
| `landed` | The highlighted task is `Done` |
| `unresolved (<reason>)` | The task's state could not be read, for example `missing` or `unreadable`. It counts as not done |
| `readiness unverified (cross-repo)` | A member from another project that is not `Done`. Its own dependencies cannot be read from here |

### What a task waits for

A task waits for:

- every task in its `depends:` list, as the task file has it now. A dependency the trail recorded and the file no longer lists does not count. When the task file cannot be read, the dependencies the trail recorded count instead;
- every entry classified `hard_prerequisite` in an earlier wave. Entries with another classification in an earlier wave are shown as `›` at most;
- every cross-repo task it names (see [Blocked members](#blocked-members)). One that was not checked yet counts as not done.

A task that lists itself in `depends:` waits on itself and is shown as blocked, as `ait ls` shows it; correct the task file.

A task stops being waited for when it is read as `Done`. A task whose required gates have passed (`cleared for dependents`) also satisfies a `depends:` entry, but not a `hard_prerequisite` entry of an earlier wave. A task that a highlighted or `»` task waits for, but that has no entry in this trail, is counted in the banner as outside the trail. Such a task and a cross-repo task are not followed: the tasks they wait on in turn are not looked up.

### Qualified `next`

On a card, `next` is written `next? (…)` when what it relies on may be out of date. Several reasons are joined with `;`:

| Text | Meaning |
|------|---------|
| `next? (trail stale)` | The freshness check found drift, so the trail may lack a member or a dependency. `R` re-authors it |
| `next? (freshness unknown)` | The freshness check could not run |
| `next? (checking…)` | The freshness check is still running |
| `next? (rechecking cross-repo)` | A cross-repo task that was `Done` at the last check is being checked again. The card keeps the earlier result until the new one arrives |

### The banner

The row under the tabs names the highlight, for example:

```text
★ direction: Stabilize CI · 3 highlighted · » 4 on the critical path · next t12 · h clears
```

| Part | Meaning |
|------|---------|
| `direction: <title>` | The direction the highlight belongs to: its title, or its id when no title came with it. `★ highlight` when neither did |
| `<n> highlighted` | Highlighted tasks. `(showing <n> of <total>)` follows when the sender listed only part of a larger set (`--highlight-total`); one highlight carries at most 256 tasks |
| `» <n> on the critical path`, `› <n> advisory` | Cards with that marker |
| `<n> outside the trail (not followed)` | Tasks that are waited for and have no entry in this trail |
| `<n> cross-repo blocker(s) (not followed)` | Cross-repo tasks that are waited for and are not `Done` |
| `<n> not in trail` | Highlighted tasks with no entry in this trail. They have no card |
| `<n> unresolved` | Tasks whose state could not be read |
| `checking <n> cross-repo prerequisite(s)…`, `rechecking …` | Cross-repo tasks whose check is running |
| `next t12` | The tasks that can be picked: up to two, then `+<n>` for the rest. When the trail is stale it reads `next t12 (trail stale — R refreshes)`; with another [qualifier](#qualified-next) it reads `next? t12 (<qualifier>)` |
| `resolving task states…` | The task files are being read. Until that finishes, only the `★` markers are shown |

When the row is too narrow, the title is shortened first and then parts are dropped from the right. The highlighted count always stays.

After `r`, the `»` and `›` markers and the `next` texts disappear for a moment and come back when the task files have been read again.

## Linked trails and the jump

`L` finds the trails in other projects that are linked to the active trail, and the jump opens one of them in its own project's `ait trails`. A trail stays owned by its own project: a trail from another project is never shown inside this one. The keys of the two dialogs are in [In the linked-trails dialog](#in-the-linked-trails-dialog) and [In the jump confirmation](#in-the-jump-confirmation).

### What links two trails

Trail B in project `backend` is linked to trail A in project `frontend` when any of these holds. The prefix names the rule in the dialog:

| Prefix | Rule |
|--------|------|
| `fwd-xdeps` | A member of A has `xdeprepo: backend` and an `xdeps` entry that is a member of B |
| `fwd-member` | A has a cross-repo member `backend#<id>` that is a member of B |
| `rev-xdeps` | A member of B has `xdeprepo: frontend` and an `xdeps` entry that is a member of A |
| `rev-member` | B has a cross-repo member `frontend#<id>` that is a member of A |

`fwd-` rules come from the trail you started from (A), `rev-` rules from the other one (B). A member may name its project by any name the project resolver maps to the same checkout (its registry name, its directory name or a tmux session name), and the trails still link. A trail's own members may also use their project's `project.name`. A task in a third project that both trails mention does not link them.

The search covers every project in the [project registry]({{< relref "/docs/workflows/multi_project" >}}#the-project-registry), plus each project the trail's members name directly, through a cross-repo member or an `xdeprepo`. A registered project whose path is missing or not an aitasks project is reported in the dialog, never skipped, and so is a named project that does not resolve.

### The search

`L` needs a loaded trail, so it is hidden while the trail loads or after it failed to load. The search runs in the background and announces itself with `Searching for linked trails in other projects…`. Each project is searched in its own checkout, up to four at a time, with 30 seconds per project.

When every project was searched and none holds a linked trail, the result is the notice `No linked trails in other projects`. Otherwise the **Linked trails** dialog lists each linked trail as `<project> · <handle> · <name>`, sorted by project and handle, with up to three lines saying why it is linked and a `(+N more)` line for the rest:

```text
backend · art:trail-wire-protocol · Wire protocol rollout
  └ fwd-xdeps: frontend#7 xdeps backend#42
  └ rev-member: frontend#12
```

An `xdeps` line reads `<member> xdeps <project>#<id>`; a member line names the cross-repo member.

When a project could not be searched completely, the dialog says so above the problem lines: `Some projects could not be fully searched — the list may be incomplete:` when it found links, or `No linked trails found — the search was incomplete:` when it found none. Each problem is one line, once per project and kind:

| Line | Meaning |
|------|---------|
| `<project>: could not search — stale path (…)` | The registered path is missing, is not an aitasks project, or was never recorded. Repoint it with `ait projects update` |
| `<project>: could not search — not registered (…)` | A member names a project that does not resolve. Add it with `ait projects add` |
| `<project>: could not search — export failed (…)` | Listing that project's trails failed |
| `<project>: could not search — timed out (…)` | No answer within 30 seconds |
| `<project>: searched in part (…)` | Some of that project's tasks, archives or trails could not be read. The links found there are still listed |
| `project registry <path> could not be read (…)` | The registry file itself could not be read |
| `this trail (<project>): member(s) could not be read (…)` | A member of the trail you started from could not be read |

Pressing `L` while a search runs starts no second search: only the newest request is kept, and it runs when the current search finishes. A newer search, switching tabs, closing the tab, opening another trail or leaving the board's By-Trail view drops the result without a message. These notices end a search instead of the dialog:

- `Trail <handle> changed during the linked-trail search — press L to search again`, when the trail you started from reloaded with different content;
- `Linked-trail search finished while a dialog was open — press L again`;
- `Linked-trail search failed: <error>`.

### The jump

Choosing a trail with `Enter`:

1. checks that you are in a pane of the aitasks tmux server. Outside it (not in tmux, or in another tmux server) nothing starts or switches, and the notice gives the command to run instead, `Not in an aitasks tmux session — open the trail with: ait projects exec <project> -- ./ait trails --trail <handle>`;
2. finds that project's tmux session: any running session that belongs to it, preferring the name in its `tmux.default_session` setting, else the first by name. When none runs, it starts one, named by `tmux.default_session`;
3. shows the confirmation dialog, `Before switching to tmux session '<session>':`, when it has a notice for you (see below), with **Switch** and **Stay here**;
4. checks that the session still belongs to that project, then opens the trail in that project's `ait trails`: a running `ait trails` in the session switches to it (the first in window order, when several run), otherwise a new `trails` window starts with `./ait trails --trail <handle>`;
5. switches your terminal to that session.

The confirmation dialog shows its notices before the switch, because a notice left in this session is out of sight once your terminal has moved. It lists:

- ``<project> runs an older aitasks without trail jumps — run `ait upgrade` there; you will land in its session without <handle> opened``, when that project's `ait trails` cannot open a trail by handle. **Switch** then takes you to its session with no trail opened;
- `<project>: tmux.default_session is unusable (…); started session '<session>'`, when the setting could not be used and the session was started under another name.

A jump that stops leaves you in this session with one of these notices:

| Notice | When |
|--------|------|
| `<project>: <path> is no longer an aitasks project — press L to search again` | The project's checkout moved or lost its aitasks setup since the search |
| `Could not start a tmux session for <project>: <error>` | Starting the session failed |
| `Started a tmux session for <project>, but could not find it — press L to try again` | The new session did not appear |
| `The tmux session for <project> changed before the jump — press L to try again` | The session stopped or passed to another project while the dialog was open |
| `Could not open <handle> in <project>: <error>` | Opening the trail in that session failed |
| `Could not switch to tmux session '<session>' — ait projects exec …` | Your terminal could not switch; the notice gives the command to run instead |
| `A jump is already in progress` | You chose a trail while another jump was still running |
| `Jump to <handle> failed: <error>` | An unexpected error while preparing or finishing the jump |
| `Jump to <handle> paused — a dialog was open. Press L to try again` | Another dialog was open when the confirmation was due. The fallback-name notice is shown again on the retry |

## Not available here

These keys and controls belong to the board's By-Trail view and do nothing in `ait trails`:

| Key | Board action | Where to do it instead |
|-----|--------------|------------------------|
| `m` | Move the focused entry's task to a column | On the board; there are no columns here |
| `M` | Move the focused wave's tasks to a column | On the board ([how-to]({{< relref "/docs/tuis/trails/how-to" >}}#how-to-move-a-wave-onto-the-board)) |
| `S` | Sync task data with the remote, then redraw | On the board or with `ait sync`, then press `r` here |
| `#` | Open a cross-repo reference in a read-only popup | On the board; here the card shows the other project's status |
| `b` | Brainstorm the focused task | On the board |
| `n` | Create a task | On the board, or with `ait create` |
| `c` | Commit the focused task's changes | On the board, or with `./ait git` |
| Search box | Filter the cards by text | On the board; `ait trails` has no search box |

## Shortcut scope

The trail keys are the board's own shortcuts: `ait trails` registers under the `board` scope and uses the same bindings, so an override such as

```yaml
shortcuts:
  board:
    trail_select: o
```

in `aitasks/metadata/userconfig.yaml` rebinds the key in both `ait trails` and the board's By-Trail view. `p` works the same way: `shortcuts.board.pick_task` rebinds pick in `ait trails` and everywhere in the board.

The `?` editor inside `ait trails` lists the `board` rows this TUI uses (the trail keys, `p`, navigation and quit) plus the shared actions. To rebind a key that only the Kanban board uses, open the editor from `ait board` or use [Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}).

## Launch and environment

| Launch | Notes |
|--------|-------|
| `ait trails` | From a shell in the project |
| `ait trails --trail <handle>` | Opens that trail in a tab at launch instead of the selector. A value that is not an `art:<id>` handle is refused before the TUI starts; a handle the scan does not find opens the selector with `Trail <handle> not found in this project` |
| `ait trails --trail <handle> --task <id>` | Opens that trail and focuses the member card of task `<id>` (`12`, `t12` or `12_3`). `--task` without `--trail`, or a malformed id, is refused before the TUI starts. A task that is not in the trail leaves the trail open with `t<id> is not in trail <handle> (any more) — trail opened`; a member whose card cannot be shown gives `t<id> is in trail <handle> but its card is not visible`, and a trail that fails to load gives `t<id> not shown: trail <handle> did not load`. The [sitrep TUI]({{< relref "/docs/tuis/sitrep" >}})'s **`z`** opens a trail this way, or sends the same request to a running `ait trails` |
| `ait trails --trail <handle> --highlight <ids>` | Opens that trail with a [task highlight](#task-highlight) on the listed tasks: ids separated by commas, each `12`, `t12`, `12_3` or `<project>#12`, at most 256. It can be combined with `--task`. `--highlight` without `--trail`, or a malformed id, is refused before the TUI starts |
| `--highlight-title=<title>` | With `--highlight`: the name shown in the banner. One line, at most 120 characters. Write it with `=`, so that a title starting with `-` is read as the title |
| `--highlight-direction=<id>` | With `--highlight`: the id of the direction the tasks belong to. It starts with a lowercase letter or a digit, continues with lowercase letters, digits, `_` and `-`, and has at most 512 characters. The banner shows it when no title is given |
| `--highlight-total=<n>` | With `--highlight`: the size of the whole set when the listed ids are only its first part. The banner then reads `(showing <count> of <n>)`, where `<count>` is the number of listed ids. A total below that number is refused before the TUI starts |
| `j` → `i` | From any TUI, through the [TUI switcher]({{< relref "/docs/tuis" >}}#navigating-between-tuis); `i` is not shown on the switcher's hint row, but the entry is listed |

- **Task directory.** Read from `TASK_DIR` (default `aitasks`).
- **Read-only.** The TUI never writes a task, a stored trail, `board_config.json` or `board_config.local.json`; a project without a board configuration file is left without one. In the working tree, a scan writes only its cache (by default in `.aitask-cache/`); a trail on the git-branch artifact backend can also be fetched into the repository. `T` and `R` launch the `/aitask-trail` workflow, which writes a trail only after you confirm its proposal. `p` launches `/aitask-pick`, which claims the task and sets it to `Implementing`; with an execution profile that skips the confirmation, that happens without a further prompt. `L` may start a tmux session for another project and open a trail in its `ait trails`, but writes nothing.
- **Jump target.** Inside the aitasks tmux server, a running `ait trails` accepts a trail sent by an `L` jump from another project and switches to it, opening a tab when the trail is not open yet. A trail can be sent with a task to focus and with a [task highlight](#task-highlight). A request without a highlight leaves the highlight a tab already has; one with a highlight replaces it. When several run in that session, only one of them, the first in window order, receives it. If a dialog is open at that moment, the trail opens when the dialog closes (`Trail <handle> opens when this dialog closes`); an open trail selector is closed instead.
- **Separate selection.** The open tabs are independent of the trail the board's By-Trail view shows; switching TUIs does not carry them across, and they are not kept when you quit.
