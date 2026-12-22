# TUI (Textual) Conventions

Specialist guidance for authoring or modifying Textual-based TUIs under
`.aitask-scripts/` (board, trails, monitor, minimonitor, codebrowser, brainstorm,
settings, syncer, stats-tui, diffviewer, the TUI switcher, etc.).

## Long-running Textual TUI launchers may call `require_ait_python_fast` (current scope: `ait board` only)

`require_ait_python_fast` resolves to PyPy when the user has run
`ait setup --with-pypy`, and falls through to CPython otherwise. At present
the only launcher that uses it is `aitask_board.sh`:

```bash
PYTHON="$(require_ait_python_fast)"
```

All other launchers — including `aitask_settings.sh`, `aitask_brainstorm_tui.sh`,
`aitask_syncer.sh` — stay on `require_ait_python`. These three were previously
routed to the fast path "by analogy with board" but were never empirically
measured; that routing-by-analogy is what t785 cited when retiring the entire
fast path. t831 brought the fast path back scoped to board only.

**Rule for new fast-path adoption.** Do not add `require_ait_python_fast` to
a launcher without a per-TUI benchmark following the t718_6 protocol
(`aidocs/framework/python_tui_performance.md`, "t718_6 Empirical Verification"). Routing
by analogy is no longer acceptable.

**Permanent exceptions** (empirically verified — keep on CPython regardless of
benchmark interest):
- `codebrowser` (PyPy ~17% slower steady-state, ~2× slower cold-start)
- `trails` (PyPy 10.3% faster steady-state, but +138 ms cold start and +131 MiB
  RSS — more than the whole CPython board — which removes the light footprint
  the stand-alone exists for; t1794_11)
- `monitor` / `minimonitor` (PyPy 76–90% slower at typical pane counts)
- `stats-tui` (depends on `plotext`, installed only in the CPython venv)
- `diffviewer` (until its brainstorm integration lands)

Short-lived CLIs (one-shot helpers, `ait create`, status reporters) keep
`require_ait_python` to avoid the ~150-300 ms PyPy warmup penalty. Full
evidence and tables: `aidocs/framework/python_tui_performance.md`.

## `AIT_USE_PYPY` precedence (runtime override)

When PyPy has been installed via `ait setup --with-pypy`, `aitask_board.sh`
auto-routes through `~/.aitask/pypy_venv`. The `AIT_USE_PYPY` env var
overrides per invocation, but **only on launchers that call
`require_ait_python_fast`** (currently just `aitask_board.sh`):

| `AIT_USE_PYPY` | PyPy installed? | Result for `ait board` |
|----------------|-----------------|------------------------|
| `1`            | Yes             | PyPy (forced) |
| `1`            | No              | error: install with `ait setup --with-pypy` |
| `0`            | (any)           | CPython (override) |
| unset          | Yes             | PyPy (default once installed) |
| unset          | No              | CPython (current behavior preserved) |

`ait settings`, `ait brainstorm`, `ait syncer`, and other launchers that
use `require_ait_python` ignore `AIT_USE_PYPY` — the env var precedence
lives inside `require_ait_python_fast`. To A/B-test one of those TUIs
under PyPy, point `AIT_PYTHON` at the PyPy venv binary for that invocation
(`AIT_PYTHON=~/.aitask/pypy_venv/bin/python ait settings`); this is a
manual hook intended for measurement, not a supported runtime mode.

Codebrowser / monitor / minimonitor / stats-tui stay on CPython regardless of
`AIT_USE_PYPY` (see the exceptions list above). Full analysis:
`aidocs/framework/python_tui_performance.md`.

## `n` is the create-task key across every aitasks TUI

`n` binds to create-task in board, codebrowser, minimonitor, monitor,
brainstorm, and the TUI switcher modal. Do not default to `c` or other
alternatives when adding a create-task binding to a new TUI. Related TUIs may
bind `n` to "next" (monitor, logview, diffviewer) — those are read-oriented
TUIs without a create-task action, so the conflict is only notional.

## Priority bindings + `App.query_one` gotcha

When an `App` and a pushed `Screen` define a binding with the same action name
and `priority=True`, the App-level action runs first. If its "am I in the right
screen?" guard uses `self.query_one(...)`, the query walks the entire screen
stack and will match widgets from underlying screens — so the guard succeeds
for the wrong screen, consumes the key, and the active screen's own binding
never fires.

Scope guards to `self.screen.query_one(...)`. On guard-miss, raise
`textual.actions.SkipAction` so the next priority binding (the active screen's
own action) gets a chance. Alternative: use distinct action names per screen.

The same App-priority-first ordering bites **arrow-key navigation** in a pushed
modal: in Textual 8.x an App's `priority=True` binding fires before a modal's own
`priority=True` binding, so a modal that wants ←/→/↑/↓ gets nothing when the App
already binds those keys (e.g. `KanbanApp` binds `left`/`right` for column nav).
Two remedies:

- **Blanket (preferred when the modal just needs default widget navigation):**
  gate the App's nav actions in `check_action` — `if action in ("nav_up",
  "nav_down","nav_left","nav_right") and len(self.screen_stack) > 1: return
  False`. Returning `False` for a priority binding makes Textual treat it as
  inactive, so the key falls through to the focused modal widget. Covers any
  current or future pushed modal without per-class enumeration.
- **Targeted (when the App action must delegate to the modal's widget):** make
  the App action modal-aware and **duck-type across class boundaries** — a modal
  under `lib/` has its own widget classes, so `isinstance(focused, CycleField)`
  against the App's own `CycleField` won't match; test
  `hasattr(focused, "cycle_prev")` / `getattr` for the method instead. See
  `aitask_board.action_nav_left`.

## Startup focus: `AUTO_FOCUS` can hand the keyboard to a text `Input`

`Screen._update_auto_focus` runs inside `Screen._compose` — **before** the
app's `on_mount` — and focuses the first *focusable* widget in DOM order that
matches the resolved selector:

```python
auto_focus = self.app.AUTO_FOCUS if self.AUTO_FOCUS is None else self.AUTO_FOCUS
```

Two consequences that have each cost a bug:

- **`App.AUTO_FOCUS` defaults to `"*"`.** A TUI that sets nothing is opted *in*.
- **`Screen.AUTO_FOCUS = None` means "inherit the app's"** — it disables
  nothing. Only a falsy selector (`""`) actually skips the loop.

When the winner is a text `Input`, every **non-`priority`** binding is swallowed
as text. Only `priority=True` bindings (typically arrows/tab/escape) keep
working, so the TUI still feels alive — which is why t1491 was first filed as a
*relaunch* bug rather than "`q` does not quit".

### The two-layer fix

Both layers are needed; neither alone is sufficient:

1. A `Screen` subclass with `AUTO_FOCUS = ""`, returned from
   `App.get_default_screen()`. Scope it to the **default screen** so pushed
   modals keep the app-level `"*"` and still focus their first control.
2. A `_claim_startup_focus()` deferred from `on_mount` via `call_after_refresh`,
   anchoring focus on a real widget. Layer 1 alone leaves the screen unfocused —
   safe (keys route to the App bindings) but with no navigation anchor; layer 2
   alone leaves a ~100–250ms window in which the `Input` owns the keyboard.

Reference implementations: `board/aitask_board.py` (`BoardScreen`,
`KanbanApp._claim_startup_focus`) and `codebrowser/codebrowser_app.py`
(`CodeBrowserScreen`, `CodeBrowserApp._claim_startup_focus`). Reuse the app's
existing focus-cycle helper for the anchor rather than restating its preference
order — the codebrowser's claim calls `_focus_recent_or_tree`, which
`action_toggle_focus` already owns.

### Verify in a real pty — a headless pin may not fail

`Screen._update_auto_focus` can pick a **different widget under `App.run_test`
than under a real terminal**, because the two drivers differ in what is mounted
and visible at compose time. Measured on the board at Textual 8.2.7, same
fixture and size: a real terminal picked `Input#search_box`, `run_test` picked
`HorizontalScroll#board_container` — where `q` quit fine. So a passing headless
test is **not** evidence.

The divergence is not universal: it depends on how many focusable widgets the
branch has. The codebrowser's non-git branch has so few that `run_test` picks
the `Input` too, and its headless pin does fail pre-fix. Determine it per app;
do not assume either way.

A second way `run_test` misleads: a `@work` worker still in flight when the block
exits fails the *enclosing* test with `WorkerFailed`, so a green assertion block
is not evidence a test is isolated either. See
`aidocs/framework/testing_conventions.md`, "A Textual `@work` worker left in
flight fails the *enclosing* `run_test`".

To diagnose, trace rather than read the screen: wrap
`textual.screen.Screen._update_auto_focus` to log the resolved selector and the
widget it left focused, inject it via a `sitecustomize.py` on `PYTHONPATH` (which
preserves the real entry point), and run the TUI in a tmux pane. Pass the env
with an `env` prefix on the command — `tmux set-environment` only reaches panes
tmux spawns itself, not a command typed into an already-running shell. Always
run the probe against a TUI whose behaviour is already known first: an empty
trace means the probe never fired, and that reads exactly like "nothing was
picked".

### Audit status (t1495)

Verified live in a tmux pane at Textual 8.2.7. "Picked" is the widget
auto-focus left focused at compose.

| App | picked at compose | bare `q` | status |
|---|---|---|---|
| `board/aitask_board.py` | auto-focus disabled → claim anchors `TaskCard` | quits | fixed (t1491) |
| `codebrowser` (git repo) | `RecentFilesList#recent_files` | quits | not affected |
| `codebrowser` (non-git) | **`Input#file_search_input`** | **swallowed** | **fixed (t1495)** — Input no longer mounted (t1500) |
| `monitor/monitor_app.py` | `VerticalScroll#pane-list` | quits | not affected |
| `brainstorm/brainstorm_app.py` | `ContentTabs` | quits | not affected |
| `settings/settings_app.py` | `ContentTabs` | quits | not affected |
| `logview/logview_app.py` | — | — | immune via an `on_mount` focus (t1486) |

The three "not affected" apps land on a scroll container or a tab bar, which
bind arrows and not letters. They still have **no startup focus anchor**, so no
row/card is selected until the user presses Tab or clicks — a UX gap, not this
defect.

The "picked at compose" column records what auto-focus chose **at audit time**.
For the non-git codebrowser that is now historical: t1500 stopped `compose()`
mounting `FileSearchWidget` in that branch at all — the box had no tracked-file
source and no project root to open a hit against, so it was an inert widget the
Tab cycle could not reach. The only focusable target left there is the code
viewer, which is also what `_claim_startup_focus` anchors on.

**Unaudited — treat as unknown, not clear.** These set no `AUTO_FOCUS` either
and have not been driven in a pty: `monitor/minimonitor_app.py`,
`syncer/syncer_app.py`, `chatlink/chatlink_app.py`, `applink/applink_app.py`,
`diffviewer/diffviewer_app.py`, `agentcrew/agentcrew_dashboard.py`. Static
reading suggests none mounts a text `Input` on its default screen, but that is
exactly the claim t1495 existed to stop taking on trust.

The only other place that disables auto-focus today is
`lib/agent_command_screen.py` (`AgentCommandScreen.AUTO_FOCUS = ""`), a modal
shared by several apps.

## Terminal focus-in: never re-drive focus from an `AppFocus` handler

Textual already restores the pre-blur widget when the terminal regains focus —
`App._watch_app_focus` re-focuses `_last_focused_on_app_blur` with
`scroll_visible=False`, guarded on `screen.focused is None`. An app-level
`on_app_focus` that focuses a widget of its own therefore duplicates that with a
strictly worse version, and three Textual mechanics make it actively harmful:

1. **`Widget.focus()` is deferred; click-focus is not.** `focus()` posts an
   `events.Callback` via `app.call_later`, onto the app's own FIFO. A click goes
   straight through `Screen._forward_event`, which calls
   `set_focus(focusable_widget, scroll_visible=False)` **inline**. A focus queued
   from an `AppFocus` handler therefore lands *after* a click that was already
   queued behind the focus-in, and silently undoes it.
2. **`focus()` defaults to `scroll_visible=True`.** So the same deferred call
   also scrolls the container back to the focused widget — and if it flushes
   *before* the click, the click lands at the same screen `y` over a different
   row.
3. **`on_*` handlers dispatch subclass-first.**
   `MessagePump._get_dispatch_methods` walks `self.__class__.__mro__` in order,
   so `YourApp.on_app_focus` runs **before** `App._on_app_focus`. An inline
   `if self.focused is None:` check there always passes: `AppBlur` cleared focus
   and Textual's restore has not run yet.

If an app genuinely needs a "nothing was ever focused" fallback, the shape that
works (`monitor/minimonitor_app.py`, t1683) is:

- `on_app_focus` **only schedules** — `self.call_later(self._decide)`;
- `_decide` evaluates `self.focused is not None` and bails. Test `is not None`,
  not `isinstance(..., YourRowWidget)`: by then anything focused is more
  authoritative, including an open modal's own control;
- `_decide` settles focus with `self.set_focus(w, scroll_visible=False)`, **not**
  `w.focus()` — the latter defers a *second* time and re-creates the overwrite.

A headless `run_test` pilot **can** pin all of this (unlike startup focus above),
but only if the click is posted as a real `events.MouseDown` onto the app queue.
`pilot.click` `await`s a `pause()` before each event and calls
`screen._forward_event` directly, so it drains the pending callback first and the
"mouse already queued" interleaving becomes unreachable. See
`tests/test_minimonitor_focus_in_click.py`.

## Modal dismissal: subclass `GuardedModalScreen`, never bare `ModalScreen`

Textual's `Screen.dismiss()` does not pop *the screen being dismissed* — it calls
`app.pop_screen()`, which pops **whatever is on top**. A key already dispatched
to a modal that has just closed (rapid or held `Esc`) therefore dismisses the
wrong screen: the first `Esc` closes the dialog, the second pops the screen
beneath it (a wizard and all its entered config, silently), and once the stack
is down to one screen the next raises `ScreenStackError` and the TUI exits. This
is how `ait brainstorm`'s operation-help dialog destroyed the Actions wizard.

- Derive modals from `lib/guarded_dismiss.GuardedModalScreen`. For a screen with
  another base, mix `GuardedDismissMixin` in **before** it
  (`class X(GuardedDismissMixin, Screen)`).
- Keep call sites plain `self.dismiss(result)`. The guard is in the base class —
  dismissing a screen that is not `app.screen` is a no-op (no pop, no result
  callback, a log warning) — so there is no per-site check to forget.
- A result callback that dismisses its *own* screen is safe: Textual runs the
  callback via `call_next` after the child has popped, so the parent is the
  active screen again by then.
- Close a screen with `self.dismiss()`, never `self.app.pop_screen()` — a direct
  pop has the same pop-whatever-is-on-top behavior and bypasses the guard.
- Guard every overlay a guarded screen can push, not just the screen itself: a
  parent's guard cannot intercept a pop issued by the child above it. A stale
  close on an unguarded viewer pushed from a guarded modal still pops that modal.
- Do not write your own `if self.app.screen is self` guard with a blanket
  `except`: only `NoActiveAppError` and `ScreenStackError` mean "no active
  screen"; anything else is a real fault and must surface.

Enforcement: `tests/test_brainstorm_guarded_dismiss.py` scans brainstorm, the
overlays it pushes (`lib/section_viewer.py` and the `diffviewer/` screens), and
fails on an unguarded `ModalScreen`/`Screen` base or a direct `pop_screen()`
call. Other TUIs and the remaining shared `lib/` screens are not yet converted;
until they are, the same cascade is reachable wherever one screen is pushed on
top of another.

This section covers *which screen* a dismiss pops. What result a modal returns
when it is closed by `Escape` or an app-level binding is a separate rule (t1450).

## Modals pushed by multiple Apps must carry their own DEFAULT_CSS

A `lib/` `ModalScreen` that can be pushed by more than one App must define its
own `DEFAULT_CSS` for everything its descendant widgets need — it does NOT
inherit the pushing App's CSS. A modal that borrows the launching App's styles
(focus highlight, `.section-header` / `.section-hint`, per-widget heights) looks
correct from its "home" App but loses all of it when pushed from another: e.g.
`lib/profile_editor.ProfileEditScreen` relied on `SettingsApp.CSS`, so pushed
from `ait board` the focus highlight vanished and rows were unstyled, making the
arrow-key UI feel broken. Give the modal a `DEFAULT_CSS` class attribute
covering dialog size, focus-highlight rules for any `.focused`-class widget,
header/hint styling, and widget heights/paddings; mirror the rules from any App
that already styles those widgets so behavior is identical across launch
surfaces. Always include a help/instructions line so keyboard discoverability
never depends on focus styling alone. (See the priority-bindings note above for
the matching arrow-key fix.)

## Terminal-width tiers vs component minimum widths

Two different questions get asked about width, and conflating them is how the
repo accumulated four unrelated "narrow" numbers before t1251:

- **"How wide is this terminal?"** — a *layout tier* decision. Shared. Branch on
  `lib/tui_layout.py`: `terminal_tier(width)` → `NARROW` / `NORMAL` / `WIDE`, or
  `is_narrow_terminal(width)` for the two-way case.
- **"How many cells does this widget need?"** — a *component minimum width*. It
  belongs to that widget and stays in its class.

**Rules.**

1. Never write a bare terminal-width comparison (`if width >= 120:`,
   `if app_width < 80:`). Call `terminal_tier` / `is_narrow_terminal` instead.
   The tier constants live in exactly one place so a UX retune is one edit.
2. Keep the *per-tier dimensions* local. `lib/tui_layout.py` owns the tier
   boundary; the TUI owns what it does at each tier — e.g.
   `CodeBrowserApp.SIDEBAR_WIDTH_BY_TIER = {WIDE: 35, NORMAL: 28, NARROW: 22}`.
3. Never reuse a tier constant as a component floor because the numbers match
   today. `CODE_MIN_WIDTH` is 80 and `NARROW_TERMINAL_WIDTH` is 80, but they are
   independent decisions; coupling them means a tier retune silently resizes the
   code pane.
4. **Prefer deriving the threshold from live geometry** over any constant.
   `KanbanApp._apply_filter_reflow` computes its breakpoint as
   `selector.content_width() + 2 + FILTER_SEARCH_MIN_WIDTH` — it cannot drift
   when the selector grows a filter. Reach for a tier constant only when there
   is nothing to measure.

**Constants that deliberately did NOT move into `lib/tui_layout.py`** (t1251
inventoried these; do not "finish the job" by centralizing them):

| Constant | File | Why it stays |
|---|---|---|
| `CODE_MIN_WIDTH = 80` | `codebrowser/codebrowser_app.py` | Code-pane floor; equals the narrow tier by coincidence. |
| `DETAIL_DEFAULT_WIDTH = 30` | `codebrowser/codebrowser_app.py` | Detail-pane default width, not a threshold. |
| `FILTER_SEARCH_MIN_WIDTH = 30` | `board/aitask_board.py` | Search-box floor. t1247 made it the sole source of truth — deliberately not mirrored into CSS. |
| `_SENTINEL_SAFE_COLS = 24` | `monitor/concern_parser.py` | Derived from the sentinel strings' own lengths (21/18 chars). A *correctness* threshold, not a UX one. |
| `_NARROW_PREFIX_COLS = 8` | `monitor/monitor_shared.py` | Fixed prefix cost of a concern row. |
| `target_width = 40` | `monitor/minimonitor_app.py` | A tmux **pane** width the app pins itself to (from `tmux.minimonitor.width`), not a test against the terminal. |

**The `narrow: bool` dialog kwarg is not a width test.** The `narrow` parameter
threaded through `monitor_shared.py`, `lib/agent_command_screen.py`,
`lib/agent_model_picker.py`, and `lib/tui_switcher.py` is a **host-role flag**:
`TuiSwitcherMixin._switcher_narrow()` returns a static `False` and minimonitor
overrides it to `True` because it always lives in a ~40-column split pane.
Nothing measures the terminal, so there is no tier to consult. Do not "fix" it
to call `is_narrow_terminal`.

## Clipboard copies route through `lib/tui_clipboard.copy_to_system_clipboard`

Never call Textual's `app.copy_to_clipboard` directly from TUI code
(`tests/test_tui_clipboard_seam.sh` enforces this). Textual's method emits a
bare OSC 52 escape, and tmux only forwards a pane's OSC 52 to the outer
terminal when that pane is in the client's **visible** window — from a
background window (or a session no terminal client is attached to, e.g. a
second project session) the text lands in a tmux paste buffer and the system
clipboard is silently left untouched, while the TUI still shows its "copied"
notification. `copy_to_system_clipboard(app, text)` keeps the OSC 52 copy
(the working path outside tmux) and, when `$TMUX` is set, additionally pushes
the text through the tmux gateway (`TmuxClient.set_clipboard`, i.e.
`load-buffer -w`), which forwards to attached clients regardless of pane
visibility.

## Filters over a multi-select list keep selected rows visible

A search/fuzzy filter over a **multi-select** list (e.g. the `FuzzyCheckList`
widget) must keep already-checked rows **on screen** even when they don't match
the current query — "view-only filter" / "selection survives filtering" means
visible-on-screen, not merely state-preserved-in-memory. The visibility rule is
`display = matched OR checked`; only unselected non-matching rows are hidden.
Implementing it as `display = matched` (hide checked-but-unmatched rows, preserve
state) reads as broken — the user loses sight of their current selection. When a
requirement says "view-only filter", confirm it means visible-on-screen rather
than assuming hidden-but-state-preserved.

## Project-level config: an explicit save commits, an incidental one never does

Runtime `save()` paths in config modules must write only the user-level
(`*.local.json`, `userconfig.yaml`, `profiles/local/` — all gitignored) layer.
That half is unchanged: an incidental save must not touch a tracked file at all.

Where a **project-level** (tracked) file *is* written, the write must be an
explicit user-initiated save, and it **commits itself** (t1677):

| Commits | Does not commit |
|---|---|
| Settings TUI save (agent defaults, board, project config, profiles) | a collapse / expand keystroke |
| Board column add / rename / delete / merge / reorder | an auto-refresh or reload |
| `aitask_board_column.sh create` | any periodic or background save |
| chatlink wizard save | the board's startup first-ship of `board_config.json` |
| `ait setup`'s populate-missing / backfill passes | a user-layer (`*.local.json`) write |

**Why a commit, when the old rule forbade one.** `aitasks/metadata/*` has no
derivable task id, so `ait sync`'s pre-sync sweep (t1599_3) refuses to attribute
it — correctly, since sweeping it in is what left `board_config.json` with 8 of
its 9 commits under unrelated tasks' messages. But nothing else committed those
files either, so an ownerless dirty config became a **permanent** rebase
deferral that blocked all task-data sync until a human intervened. A file with
no task owner needs a writer that owns it.

**How.** Always through `./.aitask-scripts/aitask_metadata_commit.sh` (Python:
`lib/metadata_commit.py::commit_metadata`), never a hand-rolled
`subprocess.run(["git", "commit", …])`. The helper is path-scoped and refuses an
empty pathspec; a bare `git commit` takes the **whole shared `.aitask-data`
index** and can carry another session's staged work under your message.

**`--allow-new` is a per-path permission, not a batch mode.** It means "*this
invocation created this file*", so derive it from an existence check taken
before your own write — never hard-code it, and never compute one boolean for a
batch. A writer that creates one config while overwriting a pre-existing
*untracked* one must commit the two subsets in separate calls; a shared flag
publishes local content it merely edited, which is exactly the fail-closed
contract the helper exists to keep. When you report a failure, render the remedy
from `result.allow_new` (`metadata_commit.remedy_command`): the failure path
unstages what it staged, so a created file is left untracked and a remedy
missing the flag answers `REFUSED:untracked` and clears nothing.

**Still never push.** `./ait git push` from an event handler is a network
round-trip on the UI thread; `ait sync` publishes.

**Put the commit in the writer, not at its call sites** — one method that both
writes and commits cannot be half-remembered by the next caller. Keep the
committing class Textual-free with an `on_commit` callback the App wires once
(`ConfigManager.on_commit`, `TaskManager.on_metadata_commit`).

**A failed commit must never be silent.** The edit has already landed on disk,
so the commit helper returns a failure rather than raising — which means every
surface has to report it, naming the remedy command
(`metadata_commit.remedy_command`). A swallowed failure recreates the exact
ownerless-dirty-file state this rule exists to prevent.

**Per-user runtime state does not belong in a tracked file at all.** An MRU
list, a last-selected item, a collapsed-set — put it in the `*.local.json` layer
rather than committing it on every navigation.

### Writing into ANOTHER repo (t1704)

`commit_metadata(root=…)` targets a foreign root — it runs
`<root>/.aitask-scripts/aitask_metadata_commit.sh` with `cwd=<root>`, i.e. the
**destination's own copy** of the helper. The only production caller is
`lib/cross_repo_settings.py::apply_push` (the syncer's Settings-tab push). If
you add another, inherit this whole rule rather than re-deriving it — the
commit is the easy half.

**Scrub the environment.** Pass `env=resolver_env()`. The helper's
`METADATA_PREFIX` reads `${TASK_DIR:-aitasks}`, and `lib/agent_string.sh`
documents `TASK_DIR` / `METADATA_DIR` / `DEFAULT_AGENT_STRING` as caller
overrides that outrank `cwd`, so an inherited value aims the destination's
helper at the wrong tree.

**Ask before you write, and refuse rather than guess.**
`metadata_commit.preflight_metadata(paths, root=…, env=…)` inspects the
destination through the same scope / ignore / tracked ladder the commit uses.
Refuse **before writing** on every one of these — each means someone else's
work is at stake, and a refusal they can see beats a commit they did not
authorize:

| Destination state | Why |
|---|---|
| the target file is tracked and **dirty** | their session is mid-edit |
| the target file is present but **untracked** | unclassified foreign content |
| the data worktree is mid rebase/merge/cherry-pick/revert/bisect | `MIDOP:` |
| the data worktree is on a **detached HEAD** | the commit would be unreachable |
| **legacy layout** (no `.aitask-data`) | the commit lands on its code branch |
| the helper is missing, too old, or unrunnable | fail closed on version skew |

A `PreflightResult.status` of `failed` is **not** evidence of a clean
destination. Requiring the protocol's own `MODE:` line is what makes an older
helper — which answers an unknown flag with usage text and exit 0 — land in
`failed` rather than reading as a successful inspection.

**Guard the commit with the bytes you wrote.** `commit -o -- <path>` takes the
path's **worktree content at commit time**, so a racer who edits between your
write and your commit gets their bytes published under
`ait: Update <file>` — the framework attributing content it never wrote, which
is the exact failure t1599_3's quarantine exists to stop. Pass
`expect={path: file_holding_those_bytes}`; the helper re-compares immediately
before committing and answers `raced`, having staged and committed nothing.
It is fail-closed: once `expect` is given, every committable path needs an
entry.

**What this does not buy.** Detect-and-refuse, not mutual exclusion. Real
exclusion needs every metadata writer in the *destination* repo — its own
Settings TUI, board column CRUD, chatlink wizard — to take a shared
`lib/stale_lock.sh` lock around write-and-commit. Until then a concurrent edit
makes the push *fail* rather than succeed; it never makes it publish or
discard.

**Never push, and say so.** The seam's no-push rule holds across repos too. A
destination whose data branch is behind its remote gets a local commit and
reconciles on its own next `ait sync` — tell the user that, or they will go
looking for a push that never happened.

**Report every outcome, including the refusals.** A silent dirty file in
someone else's repo is the ownerless state this section exists to end, merely
relocated. Return a typed outcome (`ApplyOutcome`), never `None` and never a
bare bool, and render one line per destination.

**Order a dependent write after durability, not after the write.** `apply_push`
clears a local override only when the project commit came back `committed` or
`nochange`. Clearing it while the project file is uncommitted (or holds a
racer's bytes) would leave that repo *using* a value that exists only as a dirty
file — neither the promised outcome nor the safe partial.

## Task and plan files: commit them path-scoped, and stage nothing you need not

The same rule as above, for `aitasks/` and `aiplans/` rather than
`aitasks/metadata/`. Always through
`./.aitask-scripts/aitask_task_commit.sh` (Python:
`lib/task_commit.commit_task_paths`), never a hand-rolled
`subprocess.run([..., "commit", ...])`. A bare `git commit` takes the **whole
shared `.aitask-data` index**, which every session on the machine writes to, so
it publishes another session's staged work under your message (t1702; t1599 for
the shell half).

**Name every file the operation WROTE, not only the ones it removed.** A board
delete also rewrites the parent's `children_to_implement` and revives each folded
task; those go in the pathspec too. A write left out is an ownerless dirty file,
which `ait sync`'s pre-sync sweep refuses to attribute and therefore defers
forever.

**Scoping the commit is only half of it.** `git rm` removes from the working tree
**and from the index**, parking staged deletions in the shared index for the
whole window before your own commit — where anyone's index-wide commit collects
them. Delete from the worktree (`os.remove`) and let the scoped `commit -o`
record the deletion from worktree state; it needs no index entry for a tracked
path. Staging is unavoidable only for an *untracked* path, because a pathspec
cannot name a file git does not know, and that residue is unwound on any failure
(`ait_unstage_staged_by_us`, armed as the helper script's EXIT trap).

**Still never push, and a failed commit must never be silent** — same reasons as
above; render the remedy from `task_commit.remedy_command`.

## Contextual-footer ordering: keep uppercase sibling adjacent to its lowercase primary

When a pane's footer includes both a lowercase primary action (e.g., `d` =
toggle detail) and its uppercase sibling (e.g., `D` = expand detail), keep them
adjacent in the footer — `d D …`, not `d c D …`.

The uppercase-to-tail demotion rule applies only to uppercase keys whose
primary is NOT itself in the pane's suffix. Example: in `detail_pane` the
suffix should be `["d", "D", "c", "H"]` — `D` adjacent to `d`; `H` (whose `h`
primary lives in `PRIMARY_ORDER`) at the tail.

## Pane-internal cycling uses `←` / `→` arrow keys

For pane-level item cycling inside a Textual TUI (e.g., cycling operations in
the stats verified-rankings pane), use ←/→ arrow keys — not `[` / `]` brackets.
Arrows are more discoverable and ergonomic for left/right motion.

When designing a pane that needs prev/next cycling within a shared right-hand
content area:
- Use App-level bindings for `"left"` / `"right"` so the sidebar `ListView`
  (which only consumes ↑/↓) doesn't interfere.
- Ensure inner widgets don't consume left/right — e.g., set
  `DataTable(cursor_type="row")` so the table's default cell-cursor bindings
  are inactive.
- Guard the action handler on the currently-visible pane id so arrows are a
  no-op when viewing other panes.
- Keep `show=False` on the bindings to avoid cluttering the footer; surface the
  hint in the pane's own header text instead.

## TUI switcher shortcuts act on the *selected* session, not the attached one

In the multi-session TUI switcher, shortcut keys (`b` board, `m` monitor, `c`
codebrowser, `s` settings, `t` stats, `r` brainstorm, `g` git, `x` explore,
`n` new task) act on the selected (Left/Right-browsed) session — identical to
pressing Enter on that TUI's row in that session. Cross-session teleport
(`switch-client`) fires automatically when the selected session differs from
the attached one.

Future work on `.aitask-scripts/lib/tui_switcher.py` and related keybinding
docs must preserve shortcut-on-selected semantics. `self._session` in a
shortcut handler is the *selected/operating* session (mutated by Left/Right) —
that read is correct. The separate `self._attached_session` attribute exists
only to decide whether to issue `switch-client`. Do not "fix" the asymmetry by
routing shortcuts through the attached session or by adding a current-running-
names set.

## Two-axis project-group navigation (switcher + stats)

The multi-session switcher and the stats TUI navigate sessions along **two
independent axes**:

- **Left / Right** cycles the **ring** — the *derived* session list for the
  currently selected project-group: that group's members plus any **live**
  session outside the group (so a live repo is always reachable). Stale
  out-of-group sessions are dropped from the ring.
- **`[` / `]`** cycles the **selected project-group**, re-deriving the ring.

Both axes consume `group_sessions(sessions, selected_group) -> GroupedSessions`
in `agent_launch_utils.py` — the TUIs never re-derive grouping. The selected
group defaults to the **selected (operating) session's** resolved
`project_group` (via `default_selected_group`), NOT the attached session's, so a
switcher opened with a cross-group preselected session (monitor / minimonitor)
lands on that session's group. `[` / `]` advance the group via
`advance_selected_group`; a session that falls out of the new ring is re-pointed
to a ring member.

Two TUI-specific rules:

- **Stats `[` / `]` are pane-guarded and dual-meaning.** On the agents ranking
  panes (`agents.verified` / `agents.usage`) they cycle the ranking *time
  window*; on every other pane they cycle the *project-group*. This mirrors how
  Left/Right routes to session cycling only off those panes. The footer label
  reads `win/grp` to reflect both meanings.
- **The stats "All sessions" aggregate is a fixed final ring member.** It is
  layered onto the ring by the TUI's ring builder (`_session_ring`), *not* by the
  pure `group_sessions()`. Left/Right reaches it; `[` / `]` group cycling never
  selects it (it is group-agnostic).

## Registering a switcher-visible TUI is a four-part atomic change

Adding a TUI to `TUI_REGISTRY` in `.aitask-scripts/lib/tui_registry.py` is not
complete on its own. A switcher-visible TUI needs all four of these, changed
together:

1. **Registry position** in `TUI_REGISTRY` — order by user-perceived,
   related-functionality grouping, NOT alphabetically by name (e.g. App Linker
   sits after `stats` and before `chatlink`).
2. **A single-letter shortcut** in `_TUI_SHORTCUTS` in `tui_switcher.py` — pick a
   free, mnemonic letter (the taken set is whatever `_TUI_SHORTCUTS` currently
   holds; read it, don't hardcode the list).
3. **A matching `Binding(...)` row** in the switcher's `BINDINGS`.
4. **An `action_shortcut_<name>(self)` method** that calls
   `self._shortcut_switch("<name>")`.

Without 2–4 the TUI appears in the modal but can't be teleported to with a
keystroke, while every other switcher-visible TUI can. Treat the four as one
atomic change. (`applink` is the worked example: registry row + shortcut `a` +
`Binding("a", "shortcut_applink")` + `action_shortcut_applink`.)

**A switcher row that is not a launchable TUI is never a registry entry.**
`TUI_NAMES` feeds `monitor_core.spawn_tui` and the applink router, which run
`ait <name>` in a window named `<name>`, and `_switch_to` decides "running" by
that exact window name. A target with its own launcher and window naming — the
Sitrep row, which opens `ait sitrep open` (one `agent-sitrep[-n]` window per
repository, found by pane stamps) — is added in `_populate_list_for` instead and
routed by row in `_activate_item`, with its shortcut in `_TUI_SHORTCUTS` so the
row shows its key. An uppercase key renders as `(Shift+K)` in the row
(`_row_key_label`), so it is not read as its lowercase sibling.

## The board package (`board/`): two Apps, one flat-import contract

`.aitask-scripts/board/` holds two Textual Apps that share their trail code:
`ait board` (`aitask_board.py`, `KanbanApp`) and the stand-alone `ait trails`
(`trails_app.py`, `TrailsApp`, launched by `aitask_trails.sh`). The package
docstring (`board/__init__.py`) states the contract; the tests below enforce it.

| Module | Holds |
|---|---|
| `aitask_board.py` | `KanbanApp` and `BoardScreen`, the Kanban columns and render paths, the board key map and `check_action`, the task-select / confirm modals, the `TASKS_DIR`-derived module constants, and the three injected helpers (`_load_task_types`, `_get_user_email`, `_owned_tmux_session`) |
| `trails_app.py` | `TrailsApp` + `TrailsScreen` — the read-only trail reader |
| `board_trail_screen.py` | `TrailScreenMixin` (the trail App half both Apps inherit), the `TrailHost` protocol, and `TRAIL_BINDINGS` |
| `board_trail_view.py` | the pure trail view: wave lanes, trail cards (with the highlight-overlay card mixin), the selector / detail / summary modals, `TRAIL_CSS` |
| `board_widgets.py` | board-generic widgets (`TaskCard`, `ColumnHeader`, `PickerItem`, `LoadingOverlay`, …) and `WIDGET_CSS` |
| `board_task_model.py` | `Task`, `MoveResult`, `MergeResult` |
| `board_task_manager.py` | `TaskManager` (paths passed by keyword) |
| `board_workflow_phase.py` | workflow-phase derivation (pure) |
| `board_detail_screen.py` | `TaskDetailScreen`, its field widgets and detail-only pickers / modals |
| `board_column_dialogs.py` | the column-management dialogs |
| `board_focus_request.py` | `BoardFocusMailboxMixin`: `ait board --focus <id>` and the board's pane mailbox (`@aitask_board_app` / `@aitask_board_focus`, written by `agent_launch_utils.launch_or_focus_board`) |
| `aitask_merge.py` | an unrelated CLI; not a board module |

**Flat imports, no import-back (C1).** Every module imports its siblings by
bare name (`import board_trail_view`), never `board.`-qualified or relative:
the board runs under several loaders (the launcher, the fixture harness's
synthetic-name load, the shortcut sweep's probe load, subprocess loaders) and
each puts `board/` itself on `sys.path`. New modules are `board_`-prefixed,
because the sweep puts every manifest directory on one flat path and a
duplicate basename resolves nondeterministically. **No module except
`aitask_board.py` imports `aitask_board`** — under the fixture that would run
the canonical board against the wrong tree and mint a second `KanbanApp` /
`Task` identity. A sibling that needs a board helper receives it as a
callable (`make_task_detail_screen()` binds each board helper the editor needs in a lambda, so a
test's `patch.object(ab, "_get_user_email", …)` still reaches the editor). A
module owning a name that tests patch is also bare-imported by
`aitask_board.py` (`import board_task_manager` beside the `from … import`), so
`ab.board_task_manager` is a real patch target.

**Only `aitask_board.py` resolves the task directory (C2).** No other module
calls `task_dir()` / `metadata_dir()`, reads `TASK_DIR`, or binds a
`TASKS_DIR`-derived constant — not at import and not lazily in a function.
Paths arrive as parameters: `TaskManager(*, tasks_dir, metadata_file, …)`,
`TrailsApp(tasks_dir=…)`, and `trails_app.main()` takes `--tasks-dir`, which
`aitask_trails.sh` appends after exporting the same value as `TASK_DIR`.

**The trails App shares the board's shortcut scope (C10).** `TrailsApp` sets
`_shortcuts_scope = "board"` and splices the **same** `TRAIL_BINDINGS` objects
the board splices, so a trail-key rebind made in either TUI or in Settings →
Shortcuts applies to both, and the second registration cannot rewrite the
first one's defaults. Trail actions the stand-alone does not support (`M`,
`S`) stay declared but hidden: `check_action` returns `False` and the mixin's
capability guard refuses them even from a remapped key. Both board modules
are listed in `KNOWN_BINDING_SOURCES` under `board`; `TrailsApp`'s
`_shortcuts_exclude_sources` keeps its `?` editor from executing
`aitask_board` or `board_detail_screen`.

**The highlight overlay is per-tab view state, and only `ait trails` can set
it.** `ait trails --highlight` (and the pane mailbox's highlight form) marks a
set of trail members, a sitrep direction's tasks, and what must land before
them. The pieces, and the rules each one keeps:

- *State.* `TrailSession` carries `highlight`, `highlight_total`,
  `highlight_direction` (the direction's slug: identity) and `highlight_title`
  (display text), plus `overlay_states`, `overlay_gen` and `overlay`. Nothing
  here is written to the trail artifact or to a task.
- *One rule, one resolver.* The advice is `lib/trail_critical_path.critical_path`
  (pure) over task states from `lib/trail_task_states` — the same two modules
  the `critical-path` verb of `aitask_trail_gather.sh` uses, so the CLI and
  the cards cannot disagree. The states are resolved in a thread worker, never
  in a render. Remote statuses are the session's `xdep` / `xdep_inflight`, the
  results the cards already render; `xdep_inflight` is passed whole, so a
  result that is being re-read qualifies the claim that relies on it.
- *Invalidation.* `TrailScreenMixin._invalidate_overlay(session)` drops
  `overlay_states` and draws a fresh `overlay_gen` whenever an input is
  refreshed or replaced: the task files (`_load_trail_tasks`), the document
  (`_apply_trail_content`), the highlight (a new request, the `h` clear), and
  a tab close. A worker result applies only when its session object is still
  the open one and its stamp is still current. While the states are missing,
  cards carry the bare `★` marker and no path or `next` claim.
- *In place.* `_refresh_trail_overlay` updates the views and calls
  `card.apply_overlay` on the mounted cards; it never re-mounts, so a card
  focus request in flight keeps its target. `_build_active_trail_lanes`
  attaches the overlay at render time for every other path.
- *One probe path.* `r` stays zero-subprocess, except for a tab with a
  highlight whose reload found a cross-repo key that was never checked: that
  starts the session's existing full xdep worker (newest wins, its completion
  replaces the result map and clears the whole in-flight set). Do not add a
  second, partial probe. The key set is wider for a tab with a highlight
  (`_session_xdep_refs`, `trail_xdep_refs(..., advice=True)`): it adds the
  foreign tasks the members' saved dependencies name, which have no card and
  which only the advice reads. Putting a highlight on a tab therefore starts
  the worker when one of those keys is unchecked; a tab without a highlight
  (and the board, always) keeps the card-only set.
- *Markers.* `★` highlighted (bold, heavy idle border), `»` critical path
  (bold), `›` advisory predecessor (italic): a glyph plus a text attribute,
  distinct from the classification and status glyphs. The words are
  `lib/trail_overlay.py` (pure, unit-tested); the banner is `TrailOverlayBar`,
  a row of its own under the tab strip, so the header's freshness shedding
  ladder is unchanged.
- *Requests.* `launch_or_focus_trails(…, highlight=, direction=, title=)` sends
  the highlight form only to a receiver that advertises
  `@aitask_trails_highlight` (stamped before the receiver stamp, like the
  task-form capability) and passes `--highlight=…` only to a project whose
  `trails_app.py` has the flag; otherwise the trail still opens and the second
  return value says what was left out. A set over `HIGHLIGHT_MAX` (256) is cut
  and its total sent (`of=` / `--highlight-total`), never refused. Values go as
  one `--opt=value` token each, so a title that starts with `-` stays a value.
  Several warnings are joined with `"; "`.
- *The board is out.* `KanbanApp` has no flag, no mailbox form and no key that
  sets a highlight, so its By-Trail cards never carry `overlay`. The shared
  renderer makes this a test obligation: `ByTrailNoOverlayTests` in
  `tests/test_board_bytrail_view.py` pins the cards label for label.

**Adding a board module** is a four-site change in the tests, besides the
module itself: `BOARD_MODULE_NAMES` in `tests/lib/board_fixture.py`, a
`HeadlessImportTests` probe in `tests/test_board_package_contract.py`, and the
fresh-sibling anti-vacuity tuple plus `MIGRATED_MODULES` in
`tests/test_board_fixture_harness.py` (the latter for the new module's own pin
test). Enforcement: `tests/test_board_package_contract.py`
(C1, basename uniqueness), `tests/test_board_fixture_harness.py` (C2),
`tests/test_trails_app.py` and `tests/test_trail_screen_host_protocol.py`
(the shared binding objects and the host surface).

**`board/` precedes `lib/`, so a stale file there shadows a shared module.**
Because C1 puts `board/` ahead of `lib/` on `sys.path`, any `board/<name>.py`
named like a `lib/` module wins the bare import. An upgrade-leftover
`board/task_yaml.py` (moved to `lib/` by t1217) crashed every fresh `ait board`
with an opaque `ImportError` (t1926). Every TUI that puts its own directory
first — `aitask_board.py`, `trails_app.py`, `syncer_app.py`, `settings_app.py`
— therefore calls `module_shadow_guard.assert_lib_not_shadowed(<its lib/>)`
right after its `sys.path` block, which names the shadowing file and exits.
Never give a module outside `lib/` a `lib/` module's basename, and never give
a `lib/` module a stdlib name; `tests/test_lib_shadow_guard.py` enforces both
and pins the four call sites. A new own-dir-first TUI joins that list.

### Board code map: git, locks, settings layers

Below, each board operation that the user reference
(`website/content/docs/tuis/board/reference.md`) describes in plain words is
paired with the call that performs it. Paths are relative to `.aitask-scripts/`.

- **Task-data git prefix.** `_task_git_cmd()`
  (`board/board_task_manager.py:66`) returns `git -C .aitask-data` when the
  data worktree exists (branch mode) and plain `git` otherwise (legacy mode).
  The board's own git calls below (status, revert, the archive's `git rm`)
  go through it, resolved at call time; the commit and lock helpers resolve
  the task-data repository themselves.
- **Modified-file markers.** `TaskManager.refresh_git_status()`
  (`board/board_task_manager.py:774`) runs `git status --porcelain -- aitasks/` and
  keeps every listed `.md` path in `modified_files`. It runs on each board
  refresh, and again after a commit from the board
  (`board/aitask_board.py:7036-7037`).
- **Commit (`c` / `C`).** `_do_git_commit_tasks` (`board/aitask_board.py:7009`)
  calls `commit_task_paths` (`lib/task_commit.py:67`), which runs
  `aitask_task_commit.sh -m <message> -- <paths>`. It is scoped to the
  listed task files, and the helper stages only an untracked path.
- **Revert.** The detail dialog's Revert button runs
  `git checkout -- <task file>` (`board/board_detail_screen.py:1970`), then
  reloads the task.
- **Delete.** The delete worker unlinks the task and plan files with
  `os.remove`, deliberately not `git rm`, removes the child directories when
  they are empty, and commits `ait: Delete task t<N> and associated files`
  through `commit_task_paths` (`_do_delete`,
  `board/aitask_board.py:6783-6881`). The reason (no
  staged deletions in the shared `.aitask-data` index) is in the comment
  there (t1702).
- **Archive as superseded.** The archive worker first takes each disposable
  child off the parent's children list
  (`aitask_update.sh --batch <parent> --remove-child <child> --silent`), then
  removes each one with `git rm -f`, falling back to `os.remove` when that fails, removes empty
  child directories, then runs `aitask_archive.sh --superseded`
  (`_do_archive`, `board/aitask_board.py:6623-6695`).
- **Lock data.** `TaskManager.refresh_lock_map()`
  (`board/board_task_manager.py:796`) runs `aitask_lock.sh --list` and parses each
  `t<id>: locked by <email> on <host> since <time>` line into the in-memory
  `lock_map`. It runs when `refresh_board` is called with
  `refresh_locks=True`: at startup, on a manual or automatic refresh through
  `_refresh_board_data` (`board/aitask_board.py:2900-2910`), after a sync,
  and on entering the In-Flight view (`:3763-3796`). A lock or unlock in the
  detail dialog calls `refresh_lock_map()` directly (`:4681`).
  The detail dialog's Lock and Unlock buttons run
  `aitask_lock.sh --lock <id> --email <email>` and
  `aitask_lock.sh --unlock <id>` (`board/board_detail_screen.py:2135-2208`).
- **Settings layers.** `PROJECT_KEYS = {"columns", "column_order"}` and
  `USER_KEYS = {"settings"}` (`lib/board_columns.py:144-145`) split the board
  config: the project keys go to the committed `board_config.json`, and the
  whole `settings` block to the per-user `board_config.local.json`.
- **Cycle fields.** The detail dialog's Left/Right fields (priority, effort,
  status, type) are `CycleField` widgets (`board/board_detail_screen.py:66`).

## Single tmux session per project

The aitasks framework is designed to use exactly ONE tmux session per project.
All TUIs, agents, monitor, minimonitor, brainstorm, and codebrowser of a given
project live inside that one session (configured by `tmux.default_session` in
`aitasks/metadata/project_config.yaml`).

Users routinely run multiple aitasks projects side-by-side (e.g., `aitasks`
and `aitasks_mob`) in different terminals. Each project must stay fully
isolated in its own tmux session so TUIs and singletons (lazygit, brainstorm,
monitor) do not cross-contaminate between projects.

One session on the server belongs to no project: `_ait_control`, the helper
session the monitors' control clients attach to (why, and its rules:
`aidocs/framework/tmux_gateway.md`, *Exec strategy*). Its name is reserved — the
three session-name validators refuse it — and it is not a place to launch
anything: `get_tmux_sessions()` leaves out a helper the framework owns, and
discovery cannot attribute it to a project. A real terminal that lands in it is
moved to the next session by name.

How to apply:
- Any tmux lookup that scans across sessions (e.g., `find_window_by_name`
  iterating `get_tmux_sessions()`) is architecturally incorrect and must be
  scoped to the current project's session.
- Any `tmux -t <session>` target must use exact match (`-t =<session>`) —
  tmux's default prefix match means a session named `aitasks` silently
  resolves to `aitasks_mob` if that's the only running match, crossing project
  boundaries. This section owns the *why*; the mandatory exact-match helpers
  (`session_target` / `ait_tmux_session_target`) and the gateway they live in
  are documented in `aidocs/framework/tmux_gateway.md`.
- When reviewing multi-project behavior, assume the user may have several
  session names that share prefixes.

## Companion pane auto-despawn — kill the companion only, never the window

When spawning a companion pane (e.g., `minimonitor`) alongside a primary
command in a new tmux window (git TUI / `ait create` / explore agents /
similar), the companion must auto-despawn when the primary exits — but only
the companion pane, and only if no other sibling pane is still using the
window.

Two failure modes to avoid:
1. Blanket-killing the window (`tmux kill-window`) tears down user-created
   panes (shells, notes).
2. A global "kill companion on any pane-exit" approach despawns prematurely
   when one of several primary-like siblings exits.

The companion should persist until *every* primary-like pane is gone.

How to apply:
1. Capture the primary pane id (`tmux new-window -P -F "#{pane_id}"`) and
   companion pane id (same flags on `split-window`) at spawn time.
2. Arm the hook through `agent_launch_utils.attach_companion_cleanup_hook`,
   which sets `remain-on-exit on` and appends the pane-scoped `pane-died` hook
   at the first free index. **Never open-code `tmux set-hook -p -t <primary>
   pane-died …`**: a bare `set-hook` writes index `[0]` and silently destroys
   whatever hook already sits there.
3. The hook calls a cleanup script that lists panes in the window and decides
   whether any *real agent* sibling remains. If none → kill the primary and
   every companion. If ≥1 → kill only the primary and leave companions alive.
4. Do NOT use `tmux kill-window`.
5. Do NOT use a global "kill companion on any pane-exit" approach.

Every companion spawn path arms the hook from that one helper:
`maybe_spawn_minimonitor` (board / codebrowser / crew / syncer / monitor picks),
`spawn_shadow`, `spawn_scratchpad`, `spawn_sitrep` and `tui_switcher`'s git-TUI
branch.

**Cleanup discovers companions by MARKER, not from the hook payload.** One
`pane-died` hook carries exactly one `companion_pane`, and the helper never
overwrites — so the argument can only ever name whichever companion armed the
hook *first*. With a shadow-first ordering that argument is the *shadow's* pane,
and a minimonitor sharing the window then reads as a real agent sibling, sparing
both. So the `companion_pane` argument is a best-effort hint for panes predating
the markers, and the authority is the pane options: `@aitask_monitor_kind`
(monitor/minimonitor companions) and the bound-helper targets
`@aitask_shadow_target` / `@aitask_scratchpad_target` (see "The bound-helper
rule" below). Both orderings are pinned by
`tests/test_companion_cleanup_ordering.sh`.

Canonical helper lives at `.aitask-scripts/aitask_companion_cleanup.sh` (shell
script, called via `tmux run-shell`, not from a code-agent skill — no
whitelisting touchpoints).

### Minimonitor: when one spawns, and the self-close backstop

The user-facing statement of these rules is
`website/content/docs/tuis/minimonitor/reference.md` § "Lifecycle". It names no
hook, script or counter; the code-level facts live here.

**Spawn gates.** Every automatic or requested minimonitor split goes through
`maybe_spawn_minimonitor` (`.aitask-scripts/lib/agent_launch_utils.py:3117`).
In order, it returns without splitting when:
1. `tmux.minimonitor.auto_spawn` is false and the caller did not pass
   `explicit=True` (`lib/agent_launch_utils.py:3207`). Callers passing it: the TUI switcher's
   **Shift+M** (`TuiSwitcherOverlay.action_spawn_minimonitor`,
   `lib/tui_switcher.py:1714-1717`) and `spawn_sitrep`
   (`monitor/monitor_core.py:6162-6164` fresh spawn, `:6188-6191` repair);
2. unless `force_companion=True`, the window name starts with none of
   `tmux.minimonitor.companion_window_prefixes` (default `["agent-",
   "create-"]`, `lib/agent_launch_utils.py:3179`), or it is a TUI window name (registry defaults merged
   with `tmux.monitor.tui_window_names`) or starts with `brainstorm-`
   (`:3210-3217`). Callers passing `force_companion=True`: **Shift+M**
   (`lib/tui_switcher.py:1714-1717`), the git-TUI path
   (`_launch_git_with_companion`, `lib/tui_switcher.py:1812-1815`, which does not pass
   `explicit`, so it still honours `auto_spawn`) and `spawn_sitrep` (both
   calls above);
3. the window index cannot be resolved (`lib/agent_launch_utils.py:3220-3234`);
4. `_companion_spawn_lock` (`lib/agent_launch_utils.py:2851`, one `flock` per tmux server, fail-closed)
   is not acquired (`:3239-3241`);
5. `_companion_check_and_split` (`lib/agent_launch_utils.py:3040`, the only eligibility read, run under
   the lock) refuses: the pane list fails while an agent pane was supplied, a
   live or booting companion is present (`scan.present`), three or more
   non-helper panes already exist (`:3079`), or the agent pane is not in this
   window.

After a split it arms the `pane-died` cleanup hook only when both the agent
pane and the companion pane ids are known
(`lib/agent_launch_utils.py:3255-3256`; `:3247-3254` is the comment); the return
value is ignored. The hook goes on the agent's pane, not on the minimonitor's. Other `attach_companion_cleanup_hook` call sites:
`spawn_shadow` and `spawn_scratchpad` (hook calls at
`monitor/monitor_core.py:5209` and `:5542`; the functions start at `:5071` and
`:5442`), `tui_switcher._launch_git_with_companion` (`lib/tui_switcher.py:1830`),
and `spawn_sitrep` (`monitor/monitor_core.py:6201`). `spawn_sitrep` calls the hook directly only when
it repairs a respawned agent beside a companion that survived (the companion's
hook was armed on the old agent pane); its fresh spawn arms the hook through
`maybe_spawn_minimonitor` (`monitor/monitor_core.py:6162`).

Callers of `maybe_spawn_minimonitor` (grep `maybe_spawn_minimonitor(`):
`board/aitask_board.py` (7), `board/trails_app.py`, `board/board_trail_screen.py`,
`codebrowser/codebrowser_app.py` (3), `codebrowser/history_screen.py`,
`brainstorm/brainstorm_app.py`, `syncer/syncer_app.py`,
`monitor/monitor_app.py` (2), `monitor/minimonitor_app.py`,
`monitor/monitor_core.py` (2), `sitrep_tui/sitrep_tui_actions.py`,
`lib/tui_switcher.py` (6), `lib/agent_restore.py` (frozen-agent restore,
also reached from `lib/agent_reopen.py`) and `agentcrew/agentcrew_runner.py`.

**The two close routes count panes differently.**
- Route 1, the hook (above): `aitask_companion_cleanup.sh` abstains when the
  dying pane carries `@aitask_frozen` (`:67`); kills bound helpers
  session-wide (`:82-90`); then counts siblings, skipping companions
  (`@aitask_monitor_kind`, or the argument as a fallback) and bound helpers
  but counting a frozen stand-in and every other pane (`:116-133`). With zero
  it kills every companion (`:135-139`). Every run that reaches the count kills
  the primary (`:140`, outside the `if`). A run that cannot read the primary's
  window exits 0 before that and kills nothing (`:59-61`). The hook belongs to the agent pane, and the
  script finds companions by their `@aitask_monitor_kind` marker (`:125`),
  which every running monitor stamps on its own pane
  (`mark_monitor_pane`, `lib/agent_launch_utils.py:2678`). So a minimonitor
  started by hand beside an agent whose pane already carries the hook (a
  framework launch, or an `e` / `o` that armed it through `spawn_shadow` /
  `spawn_scratchpad`) closes with that agent too.
- Route 2, the backstop: `_check_auto_close` (`monitor/minimonitor_app.py`)
  runs in every minimonitor, hook or not. It is called from `_refresh_data`
  only when `_own_window_id` is known and more than 5 s have passed since
  mount, and not at all on a tick whose capture was superseded (`snaps is
  None` returns first). Timer ticks (`tmux.monitor.refresh_seconds` or
  `--interval`) and the key-triggered `call_later(self._refresh_data)`
  refreshes both reach it. It reads the tick's own-window listing
  (`_update_own_window_info`: `list-panes -t $TMUX_PANE`, validated whole by
  `parse_own_window_listing`, which filters nothing) through
  `_own_members(confirmed_only=True)`, so it costs no listing of its own. A
  listing that failed or did not validate this tick, a missing `$TMUX_PANE`, a
  listing without its own pane, or any other pane resets
  `_empty_window_streak`. That listing is taken before the tick's awaited
  scan and capture, so the tick that would exit first re-lists the window
  (`_late_solitude_confirmed`: same format, same window id, exactly its own
  pane) and resets the streak on anything else, a failure included. Only the
  exit tick pays that extra `list-panes`. `AUTO_CLOSE_CONFIRMATIONS = 2`
  consecutive solitary sightings call `self.exit()`. A shadow, scratchpad or
  other companion therefore keeps the
  minimonitor open here, while route 1 would close it.

  Route 2 is the only close path when route 1 never ran:
  (a) no hook was armed: a minimonitor beside an agent nothing armed (an agent
  started by hand and given no shadow or scratchpad), or an unknown agent pane
  at spawn time;
  (b) the pane was closed rather than its process exiting, because
  `kill-pane` / `kill-window` fire no `pane-died`: harvest's **Close agent**
  (`kill_agent_run_guarded`, `monitor/monitor_core.py:4755`, called from
  `monitor/sitrep_close.py:687`; pane only, never the window, docstring
  `monitor/monitor_core.py:4767-4776`), `k`'s plain-pane fallback when
  `_collapse_window_for` (`monitor/monitor_core.py:4721`) returns `None`
  (`_kill_agent_pane`, `monitor/monitor_core.py:4822-4828`),
  `kill_agent_pane_smart(cache_miss=True)` (applink's route for its own pane,
  `applink/router.py:618-619`; `monitor/monitor_core.py:4703-4704`), and a
  user's own `kill-pane`. The framework kills sweep the bound helpers themselves
  (`kill_agent_pane_smart`, `monitor/monitor_core.py:4680`, sweep at `:4707-4708`;
  the guarded sweep in `kill_agent_run_guarded`), so the minimonitor is the pane
  left for route 2;
  (c) the hook read was `"unverified"` (`show-hooks` failed,
  `attach_companion_cleanup_hook`, `lib/agent_launch_utils.py:2739`):
  `remain-on-exit on` was already set (`:2783-2789`) but this call installed
  no hook (a failed `show-hooks` cannot rule out an earlier one). When no
  earlier hook is armed either, the exited agent stays as a dead pane. `_parse_window_panes`
  counts it, and the backstop does not fire until that dead pane is closed.

### The shadow agent is a second companion-pane case

minimonitor is no longer the only companion pane. The **shadow** agent
(`aidocs/framework/shadow_agent.md`) is a second kind of companion: an advisory
coding agent spawned, by default, as a split in the **same window** as the agent
it follows (configurable to a separate window). Code that reasons about the panes
in an agent window must account for it on two fronts:

- **It must never be counted as a real agent.** The shadow pane carries the
  pane-scoped tmux user option `@aitask_shadow_target` (set to the followed
  agent's `pane_id`). monitor / minimonitor exclude any pane carrying that option
  from agent snapshots, and `kill_agent_pane_smart`'s window-vs-pane decision
  excludes it from the real-agent sibling count — exactly as the
  minimonitor / monitor panes are excluded. Per-agent state is keyed by
  `pane_id` (see `tmux_gateway.md`), so several real agents can share one window
  without a shadow being mistaken for one.
- **It is bound to one followed agent.** When the followed agent's pane dies, its
  bound shadow is killed automatically (`aitask_companion_cleanup.sh` matches
  `@aitask_shadow_target` against the dying pane) even if other agents remain in
  the window; killing a *different* agent leaves an unrelated shadow alive. A
  shadow pane never keeps the minimonitor companion alive once the last real
  agent in the window is gone.

Both rules are the **bound-helper rule** below; the shadow was its first case.

### The bound-helper rule

A *bound helper* is a pane that serves one agent pane and records that agent's
`pane_id` in a target option. The target options are a closed set defined once
in `lib/helper_panes.py` — `BOUND_HELPER_TARGET_OPTIONS =
(@aitask_shadow_target, @aitask_scratchpad_target)` — with one predicate,
`is_bound_helper(*targets)`. Every bound helper, whatever its kind:

- is excluded from agent lists and snapshots;
- never counts as a real agent when deciding whether a window still holds one;
- is killed when its target pane dies;
- is never killed when a *sibling* dies while its target lives.

The consumers, all reading the same set:

| Consumer | Where |
|---|---|
| discovery (agent lists, snapshots) | `TmuxMonitor._parse_list_panes` — a scratchpad is dropped from both returned lists; a shadow goes to the separate `shadows` list |
| "does this window still hold a real agent?" | `classify_window_panes` — called by `kill_agent_pane_smart`, `agent_freeze._other_real_agents` and rung 2 of minimonitor's `_find_sibling_pane_id` |
| minimonitor auto-spawn occupancy | `agent_launch_utils._companion_check_and_split` — helpers do not count toward the 3-real-pane limit |
| pane-death cleanup | `aitask_companion_cleanup.sh` job 1 (reap helpers bound to the dying pane) and job 2 (sibling count) |

**Frozen precedence is part of the rule, at every consumer.** A
`@aitask_frozen` stand-in is never a helper — not even when it retained a helper
target or a live `@aitask_monitor_kind` from whatever ran in the pane before the
respawn. Each consumer checks the frozen marker first: discovery keeps the
stand-in listed, `classify_window_panes` counts it as real, the occupancy check
counts it as an occupant, and cleanup job 1 never reaps it. A new helper filter
that omits the frozen field silently hides the frozen session, or sends a
minimonitor `tab` / `enter` to a later agent instead.

Adding a helper kind means adding its option to the tuple. The Python formats
are pinned to carry every option by `tests/test_helper_panes.py`, which also
fails while either of the cleanup script's `-F` formats lacks one;
`tests/test_cleanup_rule_parity.sh` drives the verdicts through bash and Python
together.

**Direct kills sweep the helpers themselves.** `kill-pane` / `kill-window` fire
no `pane-died`, so cleanup job 1 never runs for them. Three kill paths
therefore run the guarded sweep `helper_panes.kill_bound_helpers` after a
successful kill: `kill_agent_pane_smart`, on its pane and window branches alike
(`monitor/monitor_core.py:4707-4708`), `kill_agent_run_guarded` (`:4805`) and
`agent_freeze.drop_record` (`lib/agent_freeze.py:1772`). Other direct kills run
none:
- applink's `kill_window` verb (`applink/router.py:661-674` →
  `TmuxMonitor.kill_window`, `monitor/monitor_core.py:4670-4678`), so helpers
  bound to an agent in that window but placed in another window survive it;
- the rollback kills that restore and reopen make of a window they just
  created, and restore's kill of a dead earlier survivor
  (`lib/agent_restore.py`, `lib/agent_reopen.py`, through
  `lib/agent_frozen_ops.py`);
- a user's own `kill-pane`, whose bound helpers survive.

Freeze and restore use `respawn-pane -k` on the same pane id, so a binding
survives them.

### `@aitask_monitor_kind` — the monitor's own pane marker

A running `ait monitor` / `ait minimonitor` stamps **its own** pane with
`@aitask_monitor_kind`, the counterpart to the shadow's `@aitask_shadow_target`.
Three consumers read it: the single-instance guards
(`aitask_minimonitor.sh` and `agent_launch_utils.maybe_spawn_minimonitor`),
`aitask_companion_cleanup.sh`'s companion discovery, and **monitor /
minimonitor pane discovery** — `monitor_core._is_companion_pane`,
`find_companion_pane_id`, and `kill_agent_pane_smart`, which read it off the
same `list-panes` call that already carries `@aitask_shadow_target`.

It exists because **`#{pane_current_command}` cannot identify a monitor** — a
live minimonitor pane reports `python`, so the guards' old substring match
against `minimonitor` / `monitor_app` could never fire. `#{pane_start_command}`
is not a substitute either: it is only set for panes launched *with* a command,
so a minimonitor typed into an existing shell pane would stay invisible.

- **Format: `<kind>:<pid>`** (`minimonitor:41322` / `monitor:41890`), where the
  pid is the marking process's. Without it a guard cannot tell a live monitor
  from a marker left by a hard-killed one.
- **Only the app writes it, on itself**, at mount, gated on a `mark_pane`
  constructor flag that only `main()` sets (the same test-isolation precaution
  as `MonitorApp`'s `rename_window`, t1240). The **spawner deliberately does
  not** stamp the pane it creates: a minimonitor booting inside a pre-stamped
  pane would find its own marker and refuse to start unless it could identify
  its own pane from ambient state. Not stamping removes that self-deadlock by
  construction. The ~1 s boot window in which a companion has no marker yet is
  covered by the spawner instead (t2039): a live pane whose
  `#{pane_start_command}` is the companion's own command (`ait minimonitor`,
  set by tmux atomically with the pane) counts as a companion that is still
  booting, and the eligibility read and the split run under one per-server
  `flock` (`_companion_spawn_lock`, a file beside the server's socket), so a
  second caller always re-reads after the first one's split. Neither half is
  enough alone: without the lock two callers can both read before either splits,
  and without the start-command rule the second reader still sees no marker.
- **The shell guard reads its OWN window.** `aitask_minimonitor.sh` lists
  `-t "$TMUX_PANE"`: an untargeted `list-panes` from a pane resolves to the
  session's *current* window, so a companion split into a background window
  would read the active window's monitor and exit (t2039). It stays
  marker-only — if it also counted a booting sibling, two companions booting at
  once would both exit.
- **Cleared at unmount**; an abnormal exit is covered by the liveness rule.
- **Liveness lives in exactly one place: `lib/monitor_marker.py`.** Python
  imports it; `aitask_minimonitor.sh` execs its CLI (`state <value>`, verdict in
  the exit status). Do not reimplement it in shell — `${marker##*:}` reads
  `garbage:123` as a dead pid, and `kill -0` reports failure for another user's
  live process where `os.kill`'s `PermissionError` means it exists.
- **Unverifiable is not absence.** A non-empty value that does not parse
  (unknown kind, missing/non-numeric pid, extra fields) classifies as *present*
  and is never cleared; only a parseable marker whose pid is provably gone is
  `stale`, and only that licenses a caller to clear it. The CLI's verdict codes
  (`0` present, `10` stale, `11` absent) sit outside the range a failing
  interpreter produces, and every other status must be treated as *present* —
  mapping one to `stale` would make a crash clear a live marker.
- **In discovery the marker is the PRIMARY signal and the cmdline heuristic is
  the fallback rung** (t1686). `monitor_core._is_companion_process` matches
  `/proc/<pid>/cmdline` against `minimonitor` / `monitor_app`, but the pid it is
  handed is `#{pane_pid}` — the pane's **top-level** process. A companion
  launched as the pane's start command *is* that process; one restarted from an
  interactive shell inside the pane is a child of `-bash`, so no keyword ever
  matches and the companion surfaced as a second AGENT card sharing its agent's
  window name. The marker records the *app's own* pid, which is exactly the one
  the heuristic cannot reach. Keep the fallback: `App.run_test()` mounts pass
  `mark_pane=False`, and panes predating t1451 were never stamped. A **stale**
  marker is not a companion — the shell pane an exited minimonitor leaves behind
  is an ordinary pane again — so the marker verdict is re-evaluated every tick
  and never memoized, unlike the cmdline verdict.

### Frozen stand-in panes are a third companion-pane case

A **frozen** agent's pane is not empty and it is not a helper. `respawn-pane -k`
replaces the agent process with `ait frozenagent --record <id>`, so the pane stays
in the window, keeps its name, and holds the only route back to that session.
Three rules follow, and all three are already implemented — treat this as the
map, not a proposal:

- **The stand-in stamps its own pane.** The viewer sets
  `@aitask_standin_ready=<id>` on `$TMUX_PANE` after mount, and nothing else may
  set it on the viewer's behalf. This is the same rule as `mark_monitor_pane`,
  and for the same reason: the stamp must mean "the viewer is *up*", which only
  the viewer can know. The freeze engine and the restore coordinator therefore
  **clear** it (`set-option -pu`) immediately before every `respawn-pane`, so a
  stale mark from a previous cycle can never be read as proof that this cycle
  succeeded. `reconcile` reads it to tell "stamped, viewer running" from
  "stamped, agent still running".
- **A stamped sibling counts as a real agent.** `@aitask_frozen` is the
  authoritative classifier, and `aitask_companion_cleanup.sh` counts a stamped
  pane as a real agent sibling — the window exists to hold that stand-in, so
  killing agent B must not collapse the window and destroy frozen A's viewer. The
  Python half of the same rule lives in `classify_window_panes`
  (`monitor/monitor_core.py`), and `tests/test_cleanup_rule_parity.sh` pins the
  two copies together. The stamp outranks every helper marker — see "Frozen
  precedence" in the bound-helper rule above.
- **When the *dying* pane is the stamped one, cleanup abstains entirely.** That
  pane is being respawned, not departing, so every kill the script would
  otherwise do is wrong. (Belt-and-braces: `respawn-pane -k` fires no `pane-died`
  at all, so on the freeze path the hook does not run — the abstention covers the
  paths where it does.)

The freeze/restore state machine these rules serve — the record states, the
operation lease, and the reconcile table that repairs a half-finished
transaction — is specified in the parent plan
`aiplans/p1705_frozen_codeagents_session_store_and_viewer_tui.md` §A–§D (it moves
under `aiplans/archived/` when t1705 is archived).

### The scratchpad is a fourth companion-pane case

A **scratchpad** pane (`ait scratchpad`) is a notes editor opened beside an agent,
in a split of that agent's pane. It is a bound helper: the spawn stamps
`@aitask_scratchpad_target` with the agent's `pane_id`, so it obeys the
bound-helper rule above exactly as a shadow does — never listed, never a real
agent, reaped with its agent, untouched by a sibling's death. It differs from a
shadow in one place: discovery drops it entirely rather than returning it in
the `shadows` list, because a scratchpad is not a coding agent and must never
compete with the real shadow for the agent's shadow slot.

`@aitask_scratchpad_store` (the pad's canonical store directory) rides on the
same pane but is **not** a helper marker — it keys the one-pad-per-store
duplicate lookup only, and is deliberately absent from
`BOUND_HELPER_TARGET_OPTIONS`.

## Monitor code map

Names the site pages deliberately omit.
`website/content/docs/tuis/monitor/reference.md` describes these in plain
words; the code names are:
- `ait monitor` execs `.aitask-scripts/monitor/monitor_app.py`
  (`aitask_monitor.sh:70`).
- Pane discovery: `TmuxMonitor.discover_panes()` in `monitor/monitor_core.py:3605`
  (`monitor/tmux_monitor.py` is a re-export shim, `:18`).
- Zones: `Zone.PANE_LIST` / `PREVIEW` / `SHADOW` and `ZONE_ORDER`
  (`monitor/monitor_app.py`; symbol names only). The pane list is a
  `VerticalScroll#pane-list` (in `MonitorApp.compose`) of `PaneCard`s; the
  preview is a `PreviewPanel`
  inside a `PreviewScrollContainer` (a `ScrollableContainer`). The shadow
  column is a second `PreviewPanel`, `id="shadow-preview"`.
- Key forwarding from the preview and shadow zones goes through
  `MonitorApp._forward_key_to_tmux`, which sends the key through
  `TmuxMonitor.forward_key`; that method
  translates it with `monitor_core.translate_key` and sends it with
  `tmux send-keys`.
- `s` on a pane of another session: `TmuxMonitor.switch_to_pane`
  (`monitor/monitor_core.py:4575`) hands it to `switch_to_pane_anywhere`
  (`lib/agent_launch_utils.py:2176`).
- `n` resolves the next sibling through the task cache:
  `MonitorApp.action_pick_next_sibling` calls `TaskInfoCache.find_next_sibling`,
  and **Choose sibling** calls `TaskInfoCache.find_ready_siblings` (both in
  `monitor/monitor_core.py`; symbol names only).
- The session-name fallback dialog is `SessionRenameDialog`. Its check runs in
  `MonitorApp.on_mount` only while `self._multi_session` is false, and
  `main()` never passes `multi_session`, so with the constructor default `True`
  the dialog never opens (`on_mount` is its only call site). The dead path
  compares only an auto-detected session (no `--session`; `main()` sets
  `expected_session=None` otherwise) with `tmux.default_session`: when they
  differ and `has-session` finds the configured session it only warns, and
  when `has-session` fails (session absent or query error) it opens the
  dialog, whose **Rename** renames the current session to the configured name
  and **Continue anyway** keeps it.

## Codebrowser code map

Names the site pages deliberately omit.
`website/content/docs/tuis/codebrowser/reference.md` describes these in plain
words; the code names are:
- `ait codebrowser` execs `.aitask-scripts/codebrowser/codebrowser_app.py`
  after `require_ait_python` and an import check of `textual` / `yaml`
  (`aitask_codebrowser.sh:12-24`).
- Project root and tree: `get_project_root()` runs
  `git rev-parse --show-toplevel` (`codebrowser/file_tree.py:23`; a failure
  raises `RuntimeError`, which `CodeBrowserApp.compose` turns into the
  `Error: not inside a git repository` sidebar), and `compute_tracked_sets()`
  runs `git ls-files` (`file_tree.py:35`) for the tree filter and the search
  box's file list.
- Annotation data: `ExplainManager` (`codebrowser/explain_manager.py:27`).
  `generate_explain_data()` runs
  `aitask_explain_extract_raw_data.sh --no-recurse --gather --source-key <dir_key> --max-commits 30 <dir>`
  with `AITASK_EXPLAIN_DIR=.aitask-explain/codebrowser` (`:75-104`);
  `refresh_data()` (`r`) deletes the directory's run first (`:213`);
  `cleanup_stale_runs()` runs once, from the constructor (`:40`, `:116`).
  Staleness (`(outdated - r to refresh)`) compares the run directory's
  timestamp with `git log -1 --format=%ct -- <dir>` (`:272-310`).
- Escape: the app binds `escape` with `priority=True`
  (`codebrowser_app.py:416`), so `action_handle_escape_key` (`:752-778`)
  always runs first. In order, it:
  1. clears a focused, non-empty search box;
  2. clears the selection of a focused `CodeViewer` that has one (the check
     uses `self.focused`, which belongs to the active screen);
  3. otherwise calls the screen's `handle_escape`, dismisses a modal, or
     calls `action_dismiss_screen`;
  4. otherwise does nothing.

  `CodeViewer`'s own `escape` → `clear_selection` binding
  (`code_viewer.py:90`) is a live fallback. It fires only when the user has
  remapped `handle_escape_key` away from Escape, because `ShortcutsMixin`
  re-keys the priority binding.
  `clear_selection()` (`code_viewer.py:448`) posts `CursorMoved`, so the
  info bar and detail pane drop the old range on both routes. The app
  refreshes them only from that message. With nothing selected,
  `clear_selection()` does nothing, so the fallback cannot paint `Line 1/0`
  over an empty file. Loading a file also resets the selection
  (`_reset_state`, `code_viewer.py:130`).
- Detail-pane lookups: `_update_detail_pane` bumps `_detail_gen` on every
  refresh, whichever branch it takes, and both file-opening paths
  (`on_directory_tree_file_selected`, `_open_file_by_path`) bump it through
  `_reset_detail_for_new_file` when they clear the pane. `_load_task_detail` (a
  `detail_load` worker) drops its result unless its generation is still
  current. `exclusive=True` cancels an older load only when a new load
  starts, so without the guard a late single-task result would overwrite a
  pane that a clear, a multi-task list or another file had replaced. Pinned by
  `tests/test_codebrowser_escape_selection.py`.

## TUI footer must surface every operation on the affected tab/screen

When a plan adds keybindings to a Textual TUI tab/screen, the same plan must
also flip pre-existing `show=False` bindings and `on_key`-only handlers (no
`Binding` declared) on that tab/screen to footer-visible `Binding`
declarations. Partial coverage is worse than none because it misleads users
into thinking the visible set is complete.

How to apply:
- Audit every existing binding on the affected widget/screen. Convert
  `on_key`-only handlers to proper `Binding` declarations with `action_*`
  methods.
- Default new bindings to `show=True` with a short, user-friendly label.
- For pre-existing `show=False` bindings, propose flipping them to `show=True`
  (or justify keeping them hidden — e.g., internal navigation that would
  clutter the footer) in the same plan.
- Arrow-key bindings can be footer-visible if they are part of the primary
  interaction model (e.g., 2D graph navigation); don't reflexively hide them
  just because Textual examples often do.
- Surface this as an explicit deliverable in the child task that introduces
  the new operations.

**"There is no room in the footer" is no longer a reason to hide a binding.**
Stock Textual's `Footer` is one row high and pushes the overflow into a
horizontal *mouse-wheel* scroll region, so a hidden-by-necessity key is
invisible to a keyboard user. `.aitask-scripts/lib/multirow_footer.py` provides
`MultiRowFooter`, a drop-in `Footer` subclass that reflows the same `FooterKey`
widgets onto as many rows as the width needs — so `check_action` gating,
click-to-fire and the `bindings_updated` recompose all keep working. Use it when
a screen declares more keys than one row holds:

```python
yield MultiRowFooter(hint_action="open_shortcuts_editor")
```

- Row count is emergent: content that fits stays on one row, so a wide terminal
  looks exactly as it does today and the footer only grows when it must.
- The row cap is the global `footer_max_rows` userconfig key (default 3; `1`
  restores single-row behavior). Past the cap the footer drops the tail and
  renders a `+N more (<key>)` affordance — it never hides keys silently.
- `hint_action` takes an **action**, not a key: the affordance's key display is
  resolved from the composed binding, so it follows a user remap. Do not resolve
  it through `resolve_key(<app scope>, …)` for actions registered under the
  `shared` scope (e.g. `open_shortcuts_editor`) — `register_app_bindings`
  deliberately does not shadow those into the app scope, so the lookup returns
  `None` and any literal fallback goes stale for exactly the users who rebound it.
- Adopted on the board (t1418), the stand-alone trails app and the frozenagent
  viewer. The other TUIs still mount the stock `Footer`;
  `agentcrew_dashboard`, `codebrowser`, `monitor`, `stats` and
  `codebrowser/history_screen` all overflow a 120-column terminal today.

## brainstorm TUI information architecture

The `ait brainstorm` TUI is organized as **three peer tabs** plus an always-on
runtime strip:

- **Browse** (`b`) — the node DAG with a graph⇄list toggle (`v`, persisted per
  session) and one shared `NodeDetailPanel`. `space` marks nodes; `Enter` opens
  the Node Hub; `A` opens the contextual Operations dialog; `c` opens the
  compare-matrix overlay on the marked set. `d`/`g` are view-specific
  muscle-memory shortcuts into Browse.
- **Session** (`s`) — session-lifecycle operations (pause / resume / finalize /
  archive / delete) with inline confirms.
- **Running** (`r`) — the runtime monitor: runner state, running processes,
  operation groups, and agent logs. Per-row agent actions operate on the
  focused row: `p` pause/resume, `k`/`K` kill, `w` reset, `R` retry (reset +
  ensure the runner relaunches), `x` clean up a finished/failed entry (confirm
  modal), `e` edit launch mode, `L` open log.

Above the tabs, an **always-on runtime strip** mirrors the runner state and the
running-op count (`[●] <runner state>   ▶ N running`) so it is visible from
every tab. Its derivation (`derive_runner_state` / `format_status_strip` in
`brainstorm_app.py`) is a pure function, unit-tested independently of the App.

## New TUIs / dialogs must register in the global shortcut manifest

Every Textual App or modal/sub-screen that owns customizable shortcuts sets
`_shortcuts_scope` and registers its bindings via `ShortcutsMixin.__init__`
(or, for module-level widgets, a class-body `register_app_bindings("<scope>",
…)`). That registration is **lazy** — it only happens when the class is
instantiated/imported. The **Settings → Shortcuts** tab, however, must list
*every* TUI's bindings in a process where only `SettingsApp` runs, so it relies
on the global sweep `register_all_known_bindings()` in
`.aitask-scripts/lib/shortcut_scopes.py`.

How to apply when you add a new scope:
- A new dialog/sub-screen **inside an existing TUI module** (one already listed
  in `KNOWN_BINDING_SOURCES`) is picked up automatically — the sweep imports the
  module and introspects its classes for `_shortcuts_scope`. No manifest edit
  needed.
- A **brand-new TUI module file** MUST be added to `KNOWN_BINDING_SOURCES` in
  `lib/shortcut_scopes.py` (entry: `(module_name, path_relative_to_.aitask-scripts,
  scopes_tuple)`, where `scopes_tuple` lists every scope the module contributes).
- `tests/test_shortcut_scopes.py` is a drift guard: it scans the source tree for
  every `_shortcuts_scope`/`register_*bindings` declaration and fails if the
  sweep does not register it — so a forgotten manifest entry surfaces as a test
  failure naming the missing scope, not a silently-empty Settings tab.
- Keep `KNOWN_BINDING_SOURCES` module-only (no per-class entries); the sweep
  reads class attributes without instantiating, so do not add heavy
  instantiation there.

**Import semantics of the sweep — do not "optimize" either half.** Each sweep
*re-executes* the manifest module's body, and does so under a **private probe
name** (`_shortcut_scopes_probe_<module_name>`) rather than the module's
canonical name. Both properties are load-bearing:

- *Re-exec rather than reuse an already-imported module.* Module-level and
  class-body registrations (`shared.tui_switcher`, `brainstorm.dag`) only fire
  during an import, and `keybinding_registry` can be reset between sweeps — a
  reuse implementation silently loses those scopes.
- *Probe name rather than the canonical one.* Executing under the canonical name
  would rebind `sys.modules[<name>]` to a fresh module object, giving its classes
  a **second identity**, so anything still holding the pre-sweep class (a mounted
  TUI screen, a test module's top-level import) fails `isinstance` against the
  post-sweep one. The `?` editor sweeps inside running TUIs, so this bites live
  processes, not just tests.

`ModuleIdentityTests` in `tests/test_shortcut_scopes.py` pins the canonical-entry
invariant (including across repeated sweeps, with a negative control proving the
check is falsifiable); the drift guard above pins the re-exec half.

The in-TUI `?` editor uses the same manifest, *filtered*: it calls
`shortcut_scopes.register_scope_bindings(scope)` (from
`ShortcutsMixin.action_open_shortcuts_editor`) so the active TUI's modal
sub-scopes (e.g. `board.detail`) and the shared cross-TUI dialogs (`shared.*`,
e.g. `shared.agent_cmd`) are listed up front without opening each modal
first — and without importing every other TUI. The `scopes`
column in `KNOWN_BINDING_SOURCES` is what drives that filtering. The `?` editor
binding itself (`open_shortcuts_editor`) is a **`shared`-scope** shortcut,
registered at import by `shortcuts_mixin.register_shared_bindings()` (mirroring
the `j` TUI switcher); the shared-action de-dup in `register_app_bindings` then
lists it once under `shared` and applies a rebind in every TUI.

## Tmux-stress tasks: implement outside the user's main aitasks tmux

For tasks whose tests/verification destructively manipulate tmux (`kill -KILL`
of `tmux -C attach` children, `tmux kill-session`, `tmux kill-server`, `tmux
pause-pane`, etc. — typical surface: `.aitask-scripts/monitor/`,
`tmux_control.py`, `agent_launch_utils.py`, resilience test suites), the
implementation must NOT run from inside the user's active aitasks tmux
session. Even with per-case `TMUX_TMPDIR` sockets, a wrong test or an embedded
helper bug can blast the user's real session and take all running code agents
down. Note that since t953 ait sessions live on the dedicated `-L ait` socket,
so "the user's main aitasks tmux" means the dedicated server, not the personal
default one; the test isolation helper (`tests/lib/tmux_isolation.sh`) pins
`AITASKS_TMUX_SOCKET=""` in addition to redirecting `TMUX_TMPDIR`, so isolated
tests can reach neither the personal default server nor the dedicated `ait`
server.

How to apply:
- Flag the risk before drafting the verification section. Recommend the user
  pick the task from a shell that is **not** inside their main aitasks tmux.
  The plan can still be written from inside; only implement + verify need the
  outside-tmux precaution.
- If the user is mid-pick when the risk surfaces, offer "abort + revert to
  Ready, keep the plan" as the default action — do not push through
  implementation.
- If only a subset of test cases need a sandboxed tmux, split them into a
  separate runner script the user invokes from a clean shell.
- Most tmux tests only need `require_isolated_tmux` (isolate, never refuse). A
  test that runs framework code reaching tmux **outside** the gateway — the
  shadow cleanup hook is the case in point, since
  `aitask_companion_cleanup.sh` is raw-`tmux`-by-design — should additionally
  call `require_clean_ait_server`, which turns this preflight into an exit-2
  refusal instead of a human checklist item. Both live in
  `tests/lib/tmux_isolation.sh`; the refusal guard must be called **first**,
  because `require_isolated_tmux` unsets `$TMUX` and repoints `$TMUX_TMPDIR`.
  `tests/test_monitor_shadow_spawn_live.sh` is the reference caller.

### Ad-hoc probes: `TMUX_TMPDIR` is not isolation

Everything above covers **test scripts**. The gap it does not cover is the
one-off `tmux …` an agent types into a shell to check a hypothesis, and that
gap cost a live server on 2026-09-03 (t1699): a probe of the form
`TMUX_TMPDIR=$D tmux new-session …; TMUX_TMPDIR=$D tmux kill-server` was run
from inside an `ait` pane and killed the real `-L ait` server together with
~30 agent panes, TUIs and shells — including the agent that issued it.

**Inside a pane, `$TMUX` is set, and tmux takes the socket path from `$TMUX`
and ignores `TMUX_TMPDIR`.** Directly observable:

```bash
$ TMUX_TMPDIR=/tmp/tmp.X tmux display-message -p '#{socket_path}'
/tmp/tmux-1000/ait                                   # the LIVE server
$ env -u TMUX TMUX_TMPDIR=/tmp/tmp.X tmux display-message -p '#{socket_path}'
error connecting to /tmp/tmp.X/tmux-1000/default     # correctly isolated
```

So a `TMUX_TMPDIR` prefix is worse than no isolation: it reads as a sandbox
while every command lands on the user's server.

How to apply:
- **Name the server in every ad-hoc tmux call: `-L <socket>`.** A throwaway
  fixture gets `-L <throwaway-name>`; a deliberate touch of the live server
  gets `-L ait` and says so. `-S <path>` works equally.
- Stripping `$TMUX` (`env -u TMUX`, or the `unset TMUX` the test helper does)
  is what makes a `TMUX_TMPDIR` redirect real — never rely on the redirect
  alone.
- `.claude/hooks/guard_live_tmux.py`, wired as a `PreToolUse` Bash hook in
  `.claude/settings.json`, enforces both points for Claude Code sessions: it
  denies a destructive verb (`kill-*`, `respawn-*`, `unlink-window`,
  `source-file`) with no `-L`/`-S`, and denies any `TMUX_TMPDIR=`-prefixed
  tmux call that does not also strip `$TMUX`. `tests/test_guard_live_tmux.sh`
  pins it, including the verbatim t1699 command. The hook is a Claude Code
  surface only — the rule above is what binds every other agent.
