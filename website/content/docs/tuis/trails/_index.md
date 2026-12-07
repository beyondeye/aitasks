---
title: "Trails"
linkTitle: "Trails"
weight: 12
description: "Stand-alone reader for implementation trails — the board's By-Trail view as its own TUI"
maturity: [experimental]
depth: [intermediate]
---

`ait trails` is a stand-alone reader for [implementation trails]({{< relref "/docs/workflows/implementation-trails" >}}): it shows a stored trail as wave columns, with each member's classification, confidence, status and drift, and the trail's summary underneath. You can keep several trails open, one tab each, and switch between them instantly. It is the [board's]({{< relref "/docs/tuis/board" >}}) By-Trail view (`z`) running on its own, with the same lanes, cards and trail keys and without the Kanban board around them. A few By-Trail keys stay on the board only; [Not available here]({{< relref "/docs/tuis/trails/reference" >}}#not-available-here) lists them. The By-Trail view stays inside the board as well, and both read the same stored trails.

{{< static-img src="imgs/aitasks_trails_main_view.svg" alt="Trails showing one trail's waves as columns with the summary pane below" caption="One trail with its waves as columns and its summary below." >}}

> **Customizable keys:** every shortcut here can be rebound. Press `?` in this
> TUI for the in-place editor, or open
> [Settings → Shortcuts]({{< relref "/docs/tuis/settings#shortcuts-s" >}}).
> The trail keys are the board's own `board` entries, so a rebind applies in
> both `ait trails` and the board's By-Trail view.

## Purpose

A trail answers "in what order should this group of tasks land, and why". Reading one does not need the board: `ait trails` starts directly in the trail selector. Use it when you want to follow a trail (which wave is next, which members have landed, what has drifted) without the whole board in front of you.

The TUI never changes a task, a stored trail or the board's configuration files; a scan for trails keeps its cache, by default in `.aitask-cache/`. Three keys start a code agent, and the agent's workflow does the writing:

- `T` creates a trail for the focused task and `R` re-authors the one on screen. Both start the [`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}}) workflow, which shows you its proposal and writes a trail only after you confirm.
- `p` starts [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) for the focused task. The pick workflow claims the task and sets it to `Implementing`; depending on your execution profile, that can happen without a further prompt.

`L` searches the other projects for [linked trails]({{< relref "/docs/workflows/cross_project_dependencies" >}}#jumping-to-a-linked-trail-in-another-project) and can open one in that project's own `ait trails`. [Launch and environment]({{< relref "/docs/tuis/trails/reference" >}}#launch-and-environment) lists what each launch may write.

## Relationship to the board

| Aspect | `ait board` (By-Trail view, `z`) | `ait trails` |
|--------|----------------------------------|--------------|
| Opening a trail | `z`, then the selector opens when no trail is active yet | The selector opens on launch |
| Trail keys (`s`, `r`, `d`, `R`, `v`, `L`, `Enter`) | Yes | Yes, the same bindings |
| Several trails open at once | No; choosing another trail replaces the one shown | Yes, one tab each (`[` / `]`, `1`–`9`, `Ctrl+W`) |
| `T` | Hidden in By-Trail; used from the kanban and By-Topic views | Opens the trail-creation workflow for the focused live card |
| `p` (pick the focused task) | Yes | Yes, the same launch dialog, for a live local card |
| Move to a column (`m` / `M`) | Yes | No; there are no board columns here |
| Sync with remote (`S`) | Yes | No; sync from the board or with `ait sync` |
| `#`, `b`, `n`, `c` and the search box | Yes | No; see [Not available here]({{< relref "/docs/tuis/trails/reference" >}}#not-available-here) |
| Writes the board's configuration | Yes: columns and their order to `board_config.json`, its settings to `board_config.local.json` | Never |
| TUI switcher (`j`) | Yes | Yes |

The two TUIs keep separate trail selections. Switching between them with `j` does not carry the open tabs or the focused card across; see [How to move a wave onto the board]({{< relref "/docs/tuis/trails/how-to" >}}#how-to-move-a-wave-onto-the-board).

## Launching

- `ait trails` from a shell in the project.
- `ait trails --trail <handle>` opens that trail directly instead of the selector; `<handle>` is the trail's `art:<id>` handle. Add `--task <id>` to also focus that task's card. A jump from a linked trail in another project starts `ait trails` this way; see [Launch and environment]({{< relref "/docs/tuis/trails/reference" >}}#launch-and-environment).
- **`j`** then **`i`** from any TUI, through the [TUI switcher]({{< relref "/docs/tuis" >}}#navigating-between-tuis). The switcher's bottom hint row does not advertise `i`, but the entry is listed in the switcher and the key works.
- **`j`** then **`b`** from `ait trails` goes back to the board.

`ait trails` reads the task directory from `TASK_DIR` (default `aitasks`), the same as the other `ait` commands.

---

**Next:** [How-To Guides]({{< relref "/docs/tuis/trails/how-to" >}}): opening a trail, keeping it current, and handing a wave to the board.
