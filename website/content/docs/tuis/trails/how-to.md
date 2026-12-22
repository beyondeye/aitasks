---
title: "How-To Guides"
linkTitle: "How-To Guides"
weight: 10
description: "Task-oriented guides for reading implementation trails with ait trails"
maturity: [experimental]
depth: [intermediate]
---

### How to Open a Trail

Run `ait trails`, or press **j** then **i** from any other TUI. The TUI scans the project and opens straight into the **trail selector**, which lists every trail it found by title, with the highlighted trail's details beside the list. Type to filter the titles, then choose one with **Enter** or a click: it opens in a tab, with its waves drawn as columns.

If you close the selector without choosing, the subtitle reads `no trail selected — press s`. Press **s** to open the selector again.

To open one trail straight away, pass its handle: `ait trails --trail art:<id>`. The trail opens in a tab without the selector. A handle the scan does not find opens the selector instead, with `Trail <handle> not found in this project`.

If the project has no trails yet, the TUI says so. Create one with the [`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}}) skill in your coding agent, or with **T** on a task card in the board. See [Creating a Trail]({{< relref "/docs/workflows/implementation-trails" >}}#creating-a-trail).

### How to Open Several Trails and Switch Between Them

Press **s** to reopen the selector and choose another trail: it opens in a new tab, and the trails you already opened stay in theirs. Rows for trails that are already open are marked `● open`; choosing one switches to its tab instead of opening a second copy.

Switch tabs with **[** and **]** (previous / next, wrapping around), **1**–**9** to go to a tab by its number, or a click on the tab. Switching is instant: it reads nothing from disk or storage, and each tab comes back with the card you last focused in it. Press **Ctrl+W** to close the active tab.

The mark at the end of each tab is that trail's freshness, and `•` means the trail changed while you were looking at another tab. [Tabs]({{< relref "/docs/tuis/trails/reference" >}}#tabs) lists every mark.

**s** re-scans the project for trails every time it opens the selector, so a trail created since, for example by `/aitask-trail` in another session, is listed. A repeat scan still reads every task file. While its cache is usable, it parses again only the changed files and, in most checkouts, fetches only the trails whose stored version changed.

### How to Read the Waves and the Summary

Each wave is a column headed `W1 · <title>`, with its entries in order; use the arrow keys to move between cards and waves. Each card carries the member's classification glyph, its confidence, its task status and any drift marker. Members that are not live tasks in this repository (archived, cross-repo or deleted tasks) appear as read-only ghost cards.

Work in other projects shows on the cards too: a member blocked by a task in another project carries a `↗` line and `🌐 blocked (cross-repo)`, and a cross-repo ghost shows its live status from its own project. See [Cross-repo entries]({{< relref "/docs/tuis/trails/reference" >}}#cross-repo-entries) for every state these lines can show.

The pane under the columns holds the trail's summary, its prose answer to "what should land next, and why". Press **v** to open it in a scrollable dialog when it is longer than the pane. The subtitle states the trail's authoring depth (`· lite` or `· deep`) when the trail records one and the subtitle has room for it.

### How to Read One Member's Reasoning

Press **Enter** on a card, or double-click it. The detail screen leads with that member's own material: its task, the task's saved plain-words description when there is one, its entry, its wave, its drift reasons, and the observations and evidence that concern it. The trail-wide sections that are about other cards are withheld and summarized as a count. Press **a** to reveal the whole document, and **a** again to return.

### How to Keep a Trail Current

Choose the key by what changed:

- When a task's status changed on this machine, press **r**. It re-reads the task files from disk and redraws the trail it already has loaded.
- When the shown trail may have a newer stored version, or you want its freshness re-checked, press **d**. It fetches the active trail again from storage and re-runs the freshness (drift) check, together with the members' cross-repo statuses.
- When a trail was created since you opened the selector, or on another machine, press **s**. It re-scans for trails, so the new one is listed.
- When the trail's reasoning is out of date, press **R**. This opens the agent workflow that re-authors the shown trail. When the new version lands within about 30 minutes, the view reloads it on its own; after that, press **d**.

What each key reads and writes is in [What each refresh reads]({{< relref "/docs/tuis/trails/reference" >}}#what-each-refresh-reads), and what each one costs is in the board's [By-Trail]({{< relref "/docs/tuis/board/reference" >}}#by-trail) reference.

There is no sync key in this TUI. When the change was made elsewhere, sync task data first (`ait sync` in a shell, or **S** in the board's By-Trail view), then:

1. press **r** for task statuses,
2. press **d** for the shown trail's latest stored version,
3. press **s** if a new trail may have arrived.

### How to See Where a Group of Tasks Stands in a Trail

When several tasks belong together, for example the tasks of one direction in the sitrep list, you can open a trail with those tasks marked and see what each of them waits for:

1. Start the TUI with the trail and the tasks:

   ```bash
   ait trails --trail art:trail-checkout --highlight 12,14_2,31 --highlight-title="Stabilize CI"
   ```

2. Find the `★` cards. These are the tasks you named. The text after `★ direction ·` says where each one stands: `next` means it can be picked now, `blocked by 2` means it waits on two other tasks.
3. Find the `»` cards. These are the tasks that must land before a `★` task. The one that reads `» critical path · next` is where the work can start.
4. Read the row under the tabs for what the cards cannot show: tasks that are waited for and are not in this trail, cross-repo tasks that are not done, and named tasks that have no entry in the trail.
5. Press **h** to remove the marks. Nothing was saved, so the trail is as it was.

A `next` written as `next? (trail stale)` relies on a trail that has drifted from the task files; press **R** to re-author the trail before you rely on it. After a task's status changed, press **r**: the marks other than `★` disappear briefly and return when the task files have been read again.

Every marker, text and banner part is listed in [Task highlight]({{< relref "/docs/tuis/trails/reference" >}}#task-highlight).

### How to Start a Trail for a Member

Focus a live card and press **T**. This opens the [`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}}) trail-creation workflow for that task in a code agent, through the [agent-launch dialog]({{< relref "/docs/tuis/board/reference" >}}#launch-dialogs). The TUI itself writes nothing. The agent gathers the task state, shows you the proposed waves and their reasoning, and writes a new trail only after you confirm its proposal. To re-author the trail you are already reading, use **R** instead.

The view does not switch to the result by itself. Once the agent has written the trail, press **s** and select the new trail. It opens in a new tab.

**T** needs a live local task under focus. On a ghost card it warns `T needs a live local task under focus` and launches nothing; with no card focused, **T** is hidden.

### How to Pick a Member

Focus a live card and press **p**. This opens the same agent-launch dialog as **p** in the board, for [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) on that task. The TUI itself writes nothing. The pick workflow claims the task, which sets it to `Implementing`, and then plans it with you; depending on your execution profile, the claim can happen without a further prompt. If an agent window for that task is already running, **p** switches to it instead of starting a second one.

**p** is hidden on a ghost card and when nothing is focused.

### How to Jump to a Linked Trail in Another Project

When another project has its own trail for the other side of the work (its members depend on this trail's members, or the other way round), you can open it from here:

1. With a loaded trail on screen, press **L**. The TUI searches the other registered projects in the background and announces `Searching for linked trails in other projects…`.
2. Read the **Linked trails** dialog. Each row names the project, the trail's handle and its name, and the lines under it say why the trail is linked. If the search could not reach every project, the dialog says so and lists the problems.
3. Move to a trail with the arrow keys and press **Enter**. The TUI finds or starts that project's tmux session, opens the trail in its `ait trails`, and switches your terminal there.
4. If a dialog appears first, because the other project runs an older aitasks or its session was started under a fallback name, read it, then choose **Switch** or **Stay here**.

Outside the aitasks tmux server nothing switches; the notice gives the `ait projects exec … ./ait trails --trail …` command to run instead. For what makes two trails linked and every line the dialog can show, see [Linked trails and the jump]({{< relref "/docs/tuis/trails/reference" >}}#linked-trails-and-the-jump).

### How to Move a Wave onto the Board

Moving tasks into board columns (`M` for a whole wave, `m` for one card) happens in the board. The board keeps its own active trail, independent of the one you are reading in `ait trails`, and switching TUIs carries neither the selected trail nor the focused card across. To move a wave:

1. Press **j** then **b** to switch to the board, then **z** for its By-Trail view. The board opens its trail selector on **z** only when it has no active trail yet; otherwise it shows the trail it last had.
2. Check the subtitle, which names the trail on screen. If it is not the one you want, press **s** and select it.
3. Focus a live member card (not a ghost card) in the wave you want to move and press **M**. The review dialog lists the wave's tasks in wave order before you choose a destination column.

See [Moving a wave into a column]({{< relref "/docs/tuis/board/reference" >}}#moving-a-wave-into-a-column) for what `M` and `m` skip and report.

---

**Related:** [Implementation Trails]({{< relref "/docs/workflows/implementation-trails" >}}), the end-to-end workflow · [Reference]({{< relref "/docs/tuis/trails/reference" >}}), every key in one table.
