"""sitrep_tui_actions.py - the sitrep TUI's actions (t2211_3).

The deterministic work the sitrep agent used to do for the TUI's user, as keys:

* **harvest + refresh** (`r`, and once at startup): `aitask_sitrep_harvest.sh
  all` then `aitask_sitrep_refresh.sh`, one run at a time;
* **dismiss** (`x`): `aitask_sitrep_todo.sh dismiss --expect-rev <the rev the
  user saw>`; `STALE:` re-reads and asks again, never a blind retry;
* **restore** (`R`): `restore <kind> --if-damaged` -- the writer re-checks the
  live file under its lock, so a repair that landed while the confirm dialog
  was open is never rolled back;
* **respawn agent** (`A`): `aitask_sitrep.sh open`, the one spawn path;
* **launches** from an item: `/aitask-pick` (`p`, pick items only), the task in
  the board (`b`), the task in `ait trails` (`z`, only for a task known to be in
  a trail; t2211_10 -- a picker for two or more), and the push command a push
  reminder SHOWS (`P`, never run);
* **agent requests** (t2211_4): triage (`t`), ask (`a`, a one-line question),
  situation text (`w`, items in a direction; a crash-recovery item is in the
  reserved `crashed-agents` direction), trail refresh (`T`, trail watches)
  and pick advice (`n`) TYPE a request into the sitrep agent and submit it,
  through ``monitor/agent_request_delivery.py`` (readiness, guarded paste, the
  composer proof before every Enter). Shown only while the agent runs; one at a
  time; every outcome is reported, and ``unknown`` never reads as sent;
* **directions** (t2335_5), on the Directions tab and a direction's details:
  `D` types ``>d <direction>`` (``>d`` store-wide). The rev the user saw is
  re-checked against a FRESH read of the store inside the delivery, as its
  last step before the paste (``precheck``), so a change during the readiness
  drain is caught too; `z` opens the direction's trail in ``ait trails`` with
  its tasks highlighted, and a highlight limited by something known before the
  jump is confirmed in a dialog first (``DirectionTrailDialog``).

Rules: every store write goes through the store's one writer, with
``cwd=<root>`` and without ``AITASK_SITREP_DIR`` (the store this TUI reads).
Store text is plain ``Content``, never markup (t2017). A binding gate is not a
guard: every action re-resolves its item against the CURRENT store and
re-checks its precondition. A details screen is a snapshot, so an item whose
rev moved since it opened is refreshed and launches nothing until the user
presses the key again.
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as _dt
import os
import shlex
from pathlib import Path

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, VerticalScroll
from textual.content import Content
from rich.text import Text
from textual.widgets import Button, Input, SelectionList, Static
from textual.widgets.selection_list import Selection

import agent_launch_utils as alu
import sitrep_cli
import sitrep_todo as st
from agent_command_screen import build_pick_screen
from guarded_dismiss import GuardedModalScreen, is_active_screen
from monitor.sitrep_close import (
    HARVEST_ALL_TIMEOUT,
    HARVEST_CRASHED_TIMEOUT,
    SITREP_OPEN_TIMEOUT,
    run_owned_group,
)
from monitor import agent_request_delivery as delivery
from sitrep_tui import sitrep_tui_directions as dirs
from sitrep_tui import sitrep_tui_model as model
from sitrep_tui import sitrep_tui_requests as reqs
from sitrep_tui import sitrep_tui_trails as trails_model
from tui_clipboard import copy_to_system_clipboard

#: The delivery result of a request whose precheck found its target changed.
STALE_TARGET_CODE = f"{delivery.REFUSED}:{delivery.R_STALE_TARGET}"

WRITER_SH = model.SCRIPTS_DIR / "aitask_sitrep_todo.sh"
HARVEST_SH = model.SCRIPTS_DIR / "aitask_sitrep_harvest.sh"
REFRESH_SH = model.SCRIPTS_DIR / "aitask_sitrep_refresh.sh"
SITREP_SH = model.SCRIPTS_DIR / "aitask_sitrep.sh"

#: Hard ceiling on one writer call (it waits for the store mutex itself).
WRITER_TIMEOUT = 60.0

#: Seconds between agent-role probes (one `list-panes -a`, off the event loop).
AGENT_POLL_INTERVAL = 3.0

#: Seconds between frozen-source rescans (t2350) -- only while a question
#: item's details are the active screen. A warm scan is cheap (an mtime-gated
#: registry read, version-cached verdicts); this bounds how long a "still
#: frozen" line can outlive a drop.
FROZEN_RESCAN_INTERVAL = 5.0

#: Item actions: shown on the main list and on an item's details.
ITEM_ACTIONS = frozenset({"pick_task", "open_in_board", "open_in_trails", "show_push",
                          "dismiss_item"}) | reqs.ITEM_REQUESTS
#: Agent requests (t2211_4): shown on the main list and an item's details, only
#: while the sitrep agent runs; the item-scoped ones are also ITEM_ACTIONS.
REQUEST_ACTIONS = frozenset(r.action for r in reqs.AGENT_REQUESTS)
#: Requests that act on the direction in view (t2335_5): the Directions tab
#: and a direction's details.
DIRECTION_ACTIONS = reqs.DIRECTION_REQUESTS
#: Main-screen actions added by this module.
MAIN_ACTIONS = frozenset({"restore_store", "respawn_agent"})
#: Store-wide actions shown on the main list AND on an item's details (the
#: details' "How" text names the refresh key).
LIST_OR_DETAIL_ACTIONS = frozenset({"harvest_refresh"})

#: (action, default key, footer label); the app's BINDINGS are built from it
#: and the "How" texts name the EFFECTIVE key (`keybinding_registry`).
ACTION_BINDINGS = (
    ("harvest_refresh", "r", "Refresh"),
    ("dismiss_item", "x", "Dismiss"),
    ("pick_task", "p", "Pick"),
    ("open_in_board", "b", "Board"),
    ("open_in_trails", "z", "Trails"),
    ("show_push", "P", "Push cmd"),
    ("restore_store", "R", "Restore"),
    ("respawn_agent", "A", "Respawn agent"),
    *((r.action, r.key, r.label) for r in reqs.AGENT_REQUESTS),
)
#: The actions whose default key t2391 moved (What now took `n`, Pick advice
#: went to `N`). Only these are settled against a saved shortcut on their new
#: key (`_settle_displaced_defaults`); a later default move adds its actions.
MOVED_DEFAULT_ACTIONS = frozenset({"request_what_now", "request_pick_advice"})
#: NEXT_STEPS placeholder -> action.
_KEY_PLACEHOLDERS = {"k_pick": "pick_task", "k_board": "open_in_board",
                     "k_push": "show_push", "k_dismiss": "dismiss_item",
                     "k_refresh": "harvest_refresh", "k_triage": "request_triage",
                     "k_ask": "request_ask", "k_trail": "request_trail_refresh",
                     "k_directions": "request_directions"}

_ACTION_LABEL = {"pick_task": "Pick", "open_in_board": "Open in board",
                 "open_in_trails": "Show in trails",
                 "show_push": "Push command", "dismiss_item": "Dismiss",
                 "request_triage": "Triage", "request_ask": "Ask the agent",
                 "request_situation": "Situation text",
                 "request_trail_refresh": "Trail refresh",
                 "request_directions": "Summarise"}


def writer_env() -> dict:
    env = dict(os.environ)
    env.pop("AITASK_SITREP_DIR", None)
    return env


# -- reading the harvest `all` output ---------------------------------------------

def summarize_harvest_all(rc: int, out: str) -> tuple:
    """``(ok, verdict, detail lines)`` for `aitask_sitrep_harvest.sh all`.

    `all` prints one final line PER RECORD (`HARVESTED:` / `HARVEST_NONE:` /
    `HARVEST_FAILED:`), so the counts are summed over every final line -- the
    single-run parser (`parse_harvest_output`) keeps only the last one. Not ok
    on a non-zero exit, a runner ``ERROR:`` line or any failed record."""
    added = existing = harvested = 0
    failed, lines = [], []
    runner_error = ""
    for raw in (out or "").splitlines():
        line = raw.strip()
        if line.startswith("ERROR:"):
            runner_error = line[len("ERROR:"):]
            continue
        head, sep, rest = line.partition(":")
        if not sep:
            continue
        parts = rest.split("|")
        if head == "HARVESTED":
            harvested += 1
            fields = dict(p.partition("=")[::2] for p in parts[1:])
            added += _int(fields.get("added"))
            existing += _int(fields.get("existing"))
        elif head == "HARVEST_FAILED":
            failed.append(rest)
            lines.append(f"harvest failed: {rest}")
        elif head == "HARVEST_WARN":
            lines.append(f"harvest warning: {rest}")
        elif head == "HARVEST_REVIEW":
            cid = parts[1] if len(parts) > 1 else "?"
            lines.append(f"kept for review: {cid} (the full output is in the store)")
        elif head == "HARVEST_ITEM" and len(parts) >= 3 and parts[2] == "added":
            lines.append(f"harvested: {parts[1]} {parts[3] if len(parts) > 3 else ''}".rstrip())
    if runner_error:
        lines.append(f"harvest: {runner_error}")
    ok = rc == 0 and not failed and not runner_error
    if not ok:
        why = runner_error or (f"{len(failed)} record(s) failed" if failed else f"exit {rc}")
        return False, f"Harvest failed: {why}", lines
    if harvested:
        return True, f"Harvested: {added} added, {existing} existing", lines
    return True, "Nothing new to harvest", lines


def summarize_crashed(rc: int, out: str) -> tuple:
    """``(ok, verdict, detail lines)`` for `aitask_sitrep_harvest.sh crashed`
    (its header is the contract). Not ok on a non-zero exit, a runner
    ``ERROR:`` line, ``CRASH_FAILED:`` or a missing final line."""
    lines = []
    runner_error = final = failed = ""
    counts = {}
    for raw in (out or "").splitlines():
        line = raw.strip()
        if line.startswith("ERROR:"):
            runner_error = line[len("ERROR:"):]
            continue
        head, sep, rest = line.partition(":")
        if not sep:
            continue
        parts = rest.split("|")
        if head == "CRASHED":
            final = head
            counts = dict(p.partition("=")[::2] for p in parts)
        elif head == "CRASH_NONE":
            final = head
        elif head == "CRASH_FAILED":
            final, failed = head, rest
        elif head == "CRASH_WARN":
            lines.append(f"recovery warning: {parts[0]} {rest.partition('|')[2]}".rstrip())
        elif head == "CRASH_ITEM" and len(parts) >= 4 and parts[2] in ("added", "reopened"):
            lines.append(f"recovery: {parts[0]} {parts[3]} ({parts[2]})")
    if runner_error:
        lines.append(f"recovery: {runner_error}")
    if failed or runner_error or rc != 0 or not final:
        why = failed or runner_error or (f"exit {rc}" if rc != 0 else "no result")
        return False, f"Recovery check failed: {why}", lines
    if final == "CRASH_NONE":
        return True, "Recovery: nothing in flight", lines
    c = {k: _int(counts.get(k)) for k in ("crashed", "orphans", "stale_locks", "added",
                                          "reopened", "warned")}
    if not (c["crashed"] or c["orphans"] or c["stale_locks"]):
        verdict = "Recovery: nothing crashed"
    else:
        verdict = (f"Recovery: {c['crashed']} crashed, {c['orphans']} orphans, "
                   f"{c['stale_locks']} stale locks ({c['added']} new, "
                   f"{c['reopened']} reopened)")
    if c["warned"]:
        verdict += f", {c['warned']} warned"
    return True, verdict, lines


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def refresh_lines(report: "model.RefreshReport") -> list:
    lines = [f"refresh warning: {w}" for w in report.warns]
    for row in report.items:
        cid, _, rest = row.partition("|")
        lines.append(f"refreshed {cid}: {rest}")
    for row in report.directions:
        slug, _, rest = row.partition("|")
        lines.append(f"direction {slug}: {rest}")
    if report.unassigned is not None:
        lines.append(f"items in no direction: {report.unassigned}")
    return lines


def _last_line(out: str, *heads: str) -> str:
    for line in reversed((out or "").splitlines()):
        line = line.strip()
        if line.split(":", 1)[0] in heads:
            return line
    return ""


def _tail(out: str, n: int = 4) -> str:
    rows = [ln for ln in (out or "").splitlines() if ln.strip()]
    return "\n".join(rows[-n:])


# -- dialogs -------------------------------------------------------------------------

_DIALOG_CSS = """
{cls} {{ align: center middle; }}
{cls} > Container, {cls} > .dlg-box {{
    width: 90%; max-width: 90; min-width: 24; height: auto; max-height: 90%;
    background: $surface; border: thick $accent; padding: 1 2;
}}
{cls} .dlg-title {{ text-style: bold; color: $accent; margin: 0 0 1 0; }}
{cls} .dlg-notice {{ color: $warning; margin: 0 0 1 0; height: auto; }}
{cls} .dlg-notice.hidden {{ display: none; }}
{cls} .dlg-body {{ height: auto; margin: 0 0 1 0; }}
{cls} .dlg-buttons {{
    dock: bottom; width: 100%; height: 3; layout: horizontal; align: center middle;
}}
{cls} .dlg-buttons Button {{ width: auto; min-width: 10; margin: 0 1; }}
"""


class _DialogScrollBox(VerticalScroll):
    """Scroll long dialog content above the docked button row."""

    def allow_focus(self) -> bool:
        return self.max_scroll_y > 0


class DismissDialog(GuardedModalScreen):
    """Dismiss one item, with a reason. Returns the reason, or None (cancel).

    Cancel writes nothing; the caller runs the writer with the rev passed in --
    the one the user saw -- so a change in between comes back `STALE:`."""

    DEFAULT_CSS = _DIALOG_CSS.format(cls="DismissDialog")
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, item: "st.Item", notice: str = "", reason: str = "") -> None:
        super().__init__()
        self.item = item
        self._notice = notice
        self._reason = reason

    def compose(self) -> ComposeResult:
        with _DialogScrollBox(classes="dlg-box"):
            yield Static(Content(f"Dismiss {self.item.cid} · {self.item.title}"),
                         classes="dlg-title")
            yield Static(Content(self._notice), id="dd-notice",
                         classes="dlg-notice" + ("" if self._notice else " hidden"))
            yield Static(Content("Reason (recorded as the item's outcome):"))
            yield Input(value=self._reason, placeholder="e.g. done by hand, no longer needed",
                        id="dd-reason")
            with Container(classes="dlg-buttons"):
                yield Button("Dismiss", variant="error", id="dd-confirm")
                yield Button("Cancel", variant="default", id="dd-cancel")

    def on_mount(self) -> None:
        self.query_one("#dd-reason", Input).focus()

    def _confirm(self) -> None:
        reason = self.query_one("#dd-reason", Input).value.strip()
        if not reason:
            notice = self.query_one("#dd-notice", Static)
            notice.update(Content("A reason is required."))
            notice.remove_class("hidden")
            return
        self.dismiss(reason)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._confirm()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "dd-confirm":
            self._confirm()
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmDialog(GuardedModalScreen):
    """A yes/no question. Returns True only for the confirm button."""

    DEFAULT_CSS = _DIALOG_CSS.format(cls="ConfirmDialog")
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, title: str, question: str, confirm: str = "Confirm") -> None:
        super().__init__()
        self._title = title
        self._question = question
        self._confirm = confirm

    def compose(self) -> ComposeResult:
        with _DialogScrollBox(classes="dlg-box"):
            yield Static(Content(self._title), classes="dlg-title")
            yield Static(Content(self._question), classes="dlg-body")
            with Container(classes="dlg-buttons"):
                yield Button(self._confirm, variant="warning", id="cd-confirm")
                yield Button("Cancel", variant="default", id="cd-cancel")

    def on_mount(self) -> None:
        self.query_one("#cd-cancel", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "cd-confirm")

    def action_cancel(self) -> None:
        self.dismiss(False)


class ResultDialog(GuardedModalScreen):
    """What an action did: a verdict per step plus the detail lines."""

    DEFAULT_CSS = _DIALOG_CSS.format(cls="ResultDialog") + """
    ResultDialog.-failed > .dlg-box { border: thick $error; }
    """
    BINDINGS = [Binding("escape", "close", "Close", show=False)]

    def __init__(self, title: str, verdicts: list, lines: list, failed: bool = False) -> None:
        super().__init__()
        self._title = title
        self.verdicts = list(verdicts)
        self.lines = list(lines)
        if failed:
            self.add_class("-failed")

    def body_text(self) -> str:
        return "\n".join([*self.verdicts, *([""] if self.lines else []), *self.lines])

    def compose(self) -> ComposeResult:
        with _DialogScrollBox(classes="dlg-box"):
            yield Static(Content(self._title), classes="dlg-title")
            yield Static(Content(self.body_text()), classes="dlg-body", id="rd-body")
            with Container(classes="dlg-buttons"):
                yield Button("Close", variant="default", id="rd-close")

    def on_mount(self) -> None:
        self.query_one("#rd-close", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class PushCommandDialog(GuardedModalScreen):
    """The command that pushes a branch -- SHOWN and copyable, never run.

    There is no run path here at all: the only buttons copy and close."""

    DEFAULT_CSS = _DIALOG_CSS.format(cls="PushCommandDialog") + """
    PushCommandDialog #pc-command { background: $boost; padding: 0 1; margin: 0 0 1 0; }
    """
    BINDINGS = [Binding("escape", "close", "Close", show=False)]

    def __init__(self, item: "st.Item", command: str, note: str) -> None:
        super().__init__()
        self.item = item
        self.command = command
        self.note = note

    def compose(self) -> ComposeResult:
        with _DialogScrollBox(classes="dlg-box"):
            yield Static(Content(f"Push for {self.item.cid} · {self.item.title}"),
                         classes="dlg-title")
            yield Static(Content("Run this yourself (the TUI never pushes):"))
            yield Static(Content(self.command), id="pc-command")
            yield Static(Content(self.note), classes="dlg-notice" + ("" if self.note else " hidden"))
            with Container(classes="dlg-buttons"):
                yield Button("Copy", variant="primary", id="pc-copy")
                yield Button("Close", variant="default", id="pc-close")

    def on_mount(self) -> None:
        self.query_one("#pc-copy", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "pc-copy":
            copy_to_system_clipboard(self.app, self.command)
            self.app.notify("Push command copied", markup=False)
            return
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class ManualRequestDialog(GuardedModalScreen):
    """A request the TUI cannot type (t2335_5: a direction name longer than the
    delivery takes): why, and the line to type yourself, copyable. Nothing is
    typed from here.

    Short-pane layout (``DirectionTrailDialog``'s rules): a one-line elided
    title, fixed warning lines (``MANUAL_WARNING``, never the name), a
    scrolling area that may shrink to nothing (the explanation, then the line
    itself), and the buttons DOCKED at the bottom -- the line is longer than
    any pane, so nothing it holds may push Copy / Close off the screen."""

    DEFAULT_CSS = _DIALOG_CSS.format(cls="ManualRequestDialog") + """
    ManualRequestDialog > Container { max-height: 100%; padding: 0 1; }
    ManualRequestDialog .dlg-title { margin: 0; height: 1;
                                     text-wrap: nowrap; text-overflow: ellipsis; }
    ManualRequestDialog #mr-warning { color: $warning; height: auto; }
    ManualRequestDialog #mr-more { height: 1fr; min-height: 0; }
    ManualRequestDialog #mr-why { height: auto; margin: 0 0 1 0; }
    ManualRequestDialog #mr-text { background: $boost; padding: 0 1; height: auto; }
    """
    BINDINGS = [Binding("escape", "close", "Close", show=False)]

    #: The fixed warning: each line at most 24 cells (a 30-column pane).
    MANUAL_WARNING = ("Too long to type here.", "Copy it, then type it", "into the agent.")

    def __init__(self, title: str, explanation: str, line: str) -> None:
        super().__init__()
        self.title_text = title
        self.explanation = explanation
        self.line = line

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(Content(self.title_text), classes="dlg-title", id="mr-title")
            yield Static(Content("\n".join(self.MANUAL_WARNING)), id="mr-warning")
            with VerticalScroll(id="mr-more"):
                yield Static(Content(self.explanation), id="mr-why")
                yield Static(Content(self.line), id="mr-text")
            with Container(classes="dlg-buttons"):
                yield Button("Copy", variant="primary", id="mr-copy")
                yield Button("Close", variant="default", id="mr-close")

    def on_mount(self) -> None:
        self.query_one("#mr-copy", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "mr-copy":
            copy_to_system_clipboard(self.app, self.line)
            self.app.notify("Request copied", markup=False)
            return
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class LabelFilterDialog(GuardedModalScreen):
    """Pick the labels the main list is filtered by (t2211_9).

    Returns the checked labels in display order, ``[]`` for Clear, or None for
    Cancel. Space toggles (the SelectionList owns it), Enter applies. Labels
    come from task files -- untrusted text -- so each prompt is a ``Text``,
    never parsed as markup. An active label no longer on any item is still
    listed (count 0) so it can be unchecked. The filter is per-session UI
    state: this dialog writes nothing."""

    # The controls must stay reachable in a short pane and with many labels:
    # the buttons are DOCKED at the bottom, the chrome is one row each, and the
    # list is capped (`_fit_list`) to what the screen leaves after the dialog's
    # border and its other rows, so it scrolls inside itself instead of running
    # under the buttons or off the screen. Pinned by real clicks and region
    # checks at several pane sizes and label counts (t2211_9 review).
    DEFAULT_CSS = _DIALOG_CSS.format(cls="LabelFilterDialog") + """
    LabelFilterDialog > Container { max-height: 100%; padding: 0 1; }
    LabelFilterDialog .dlg-title { margin: 0; }
    LabelFilterDialog #lf-help { height: 1; text-wrap: nowrap; text-overflow: ellipsis; }
    LabelFilterDialog #lf-list { height: auto; margin: 0; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, counts: list, active: frozenset) -> None:
        super().__init__()
        known = dict(counts)
        for label in active:
            known.setdefault(label, 0)
        #: ``[(label, n)]`` in display order (sorted by label).
        self.rows = sorted(known.items())
        self.active = frozenset(active)

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(Content("Filter by task labels"), classes="dlg-title")
            # One line: a short pane must still fit the list and the buttons.
            yield Static(Content("Space toggles · Enter applies · task items with ANY "
                                 "checked label"), id="lf-help")
            yield SelectionList[str](
                *(Selection(Text(f"{model.label_display(label)} ({n})"), label,
                            label in self.active)
                  for label, n in self.rows),
                id="lf-list")
            with Container(classes="dlg-buttons"):
                yield Button("Apply", variant="primary", id="lf-apply")
                yield Button("Clear", variant="default", id="lf-clear")
                yield Button("Cancel", variant="default", id="lf-cancel")

    def on_mount(self) -> None:
        self._fit_list()
        self.query_one("#lf-list", SelectionList).focus()

    def on_resize(self, event) -> None:
        self._fit_list()

    def _fit_list(self) -> None:
        """Cap the list at the rows the screen leaves for it: the screen height
        minus the dialog's own border/padding and its title, help and button
        rows (their CSS heights, so this does not wait for a layout pass).
        Never below 3 rows (one label row inside the list's border)."""
        box = self.query_one(Container)
        chrome = box.styles.gutter.height
        for selector in (".dlg-title", "#lf-help", ".dlg-buttons"):
            height = self.query_one(selector).styles.height
            chrome += int(height.value) if height is not None and height.is_cells else 1
        lst = self.query_one("#lf-list", SelectionList)
        lst.styles.max_height = max(3, self.size.height - chrome)
        # A shrink leaves the scroll offset where it was, so the highlighted
        # label can end up outside the smaller viewport (and Space would toggle
        # a row the user cannot see). Once the new layout is in, bring the
        # existing highlight back into view; the selection is unchanged.
        self.call_after_refresh(lst.scroll_to_highlight)

    def selected(self) -> list:
        checked = set(self.query_one("#lf-list", SelectionList).selected)
        return [label for label, _n in self.rows if label in checked]

    def on_key(self, event) -> None:
        # SelectionList consumes space; Enter is free there, so it applies.
        if event.key == "enter" and isinstance(self.focused, SelectionList):
            event.stop()
            self.dismiss(self.selected())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "lf-apply":
            self.dismiss(self.selected())
        elif event.button.id == "lf-clear":
            self.dismiss([])
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class AskAgentDialog(GuardedModalScreen):
    """One question about an item for the sitrep agent (t2211_4).

    Returns the question (normalized: trimmed, single spaces), or None. A text
    the delivery could not type safely -- control characters, a line break, a
    trailing @mention (it opens the agent's file picker), too long -- is
    refused here with the reason, and the dialog stays open. The short-pane
    layout of ``LabelFilterDialog``: docked buttons, one row per line."""

    DEFAULT_CSS = _DIALOG_CSS.format(cls="AskAgentDialog") + """
    AskAgentDialog > Container { max-height: 100%; padding: 0 1; }
    AskAgentDialog .dlg-title { margin: 0; height: 1; text-wrap: nowrap;
                                text-overflow: ellipsis; }
    AskAgentDialog #aq-help { height: 1; text-wrap: nowrap; text-overflow: ellipsis; }
    AskAgentDialog .dlg-notice { margin: 0; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, item: "st.Item", text: str = "") -> None:
        super().__init__()
        self.item = item
        self._text = text

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(Content(f"Ask the sitrep agent about {self.item.cid} · "
                                 f"{self.item.title}"), classes="dlg-title")
            yield Static(Content("Typed into its pane as  >q "
                                 f"{self.item.cid} <question>  and submitted."), id="aq-help")
            yield Input(value=self._text, max_length=reqs.ASK_MAX_CHARS,
                        placeholder="one line, e.g. why is this still open?", id="aq-text")
            yield Static(Content(""), id="aq-notice", classes="dlg-notice hidden")
            with Container(classes="dlg-buttons"):
                yield Button("Ask", variant="primary", id="aq-ask")
                yield Button("Cancel", variant="default", id="aq-cancel")

    def on_mount(self) -> None:
        self.query_one("#aq-text", Input).focus()

    def _confirm(self) -> None:
        raw = self.query_one("#aq-text", Input).value
        why = reqs.ask_text_error(raw)
        if why:
            notice = self.query_one("#aq-notice", Static)
            notice.update(Content(why))
            notice.remove_class("hidden")
            return
        self.dismiss(reqs.normalize_ask_text(raw))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._confirm()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "aq-ask":
            self._confirm()
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


# -- the actions ---------------------------------------------------------------------

class SitrepActionsMixin:
    """The action flows of ``SitrepTuiApp``. Host contract: ``root``,
    ``store``, ``store_dir``, ``todo_error``, ``qa_error``, ``_checks``, ``_poll_store()``,
    ``_selected_cid()``, ``_is_main_screen(screen)``, ``open_item(num)``,
    ``_render_header()``, ``_render_banner()``; for directions (t2335_5)
    ``_direction_in_view()`` (``(slug, seen rev)``, ``("", None)`` for the
    store-wide target, or None), ``open_direction(slug)`` and
    ``_reload_now()`` (the ordered reload; True when that attempt read a
    usable store) and ``_dir_views`` (the directions of the applied store
    generation)."""

    def _init_actions(self, runner=None, roles_probe=None, own_session=None,
                      startup_harvest: bool = False, trails_scan=None,
                      deliver=None, frozen_scan=None) -> None:
        #: sync (root) -> trails_model.Membership; None: no trail lookup (the
        #: test default -- a real scan spawns an export subprocess).
        self._trails_scan = trails_scan
        #: sync (store_dir) -> {item num: (FrozenSource, ...)} (t2350); None:
        #: no frozen-source hint (the test default).
        self._frozen_scan = frozen_scan
        #: The last scan's result and the sequence of the scan that made it.
        self._frozen_map: "dict | None" = None
        self._frozen_map_seq = 0
        #: Sequence of the last scan STARTED (a screen's freshness threshold).
        self._frozen_seq = 0
        self._frozen_busy = False
        self._frozen_dirty = False
        #: The last scan's result; None until the first one lands.
        self._trails: "trails_model.Membership | None" = None
        self._trails_busy = False
        self._trails_dirty = False
        #: async (argv, timeout) -> (rc, out); the default runs the script in
        #: its own process group (killed with the app).
        self._runner = runner or self._default_runner
        #: sync () -> (ok, agent_pane, tui_pane); None: not in tmux.
        self._roles_probe = roles_probe
        #: sync () -> session name or None.
        self._own_session = own_session
        self._startup_harvest = startup_harvest
        self._agent_poll_busy = False
        #: unknown | running | absent
        self.agent_state = "unknown"
        #: (HH:MM, ok) of the last harvest + refresh run, or None.
        self._last_refresh = None
        #: async (request line) -> delivery.DeliveryResult; None: not in tmux
        #: (no request keys). Resolves the agent and its run identity itself,
        #: on every call -- nothing here caches a pane.
        self._deliver = deliver
        self._request_inflight = False
        self._settle_displaced_defaults()

    async def _default_runner(self, argv, timeout: float):
        return await run_owned_group([str(a) for a in argv], timeout=timeout,
                                     cwd=self.root, env=writer_env())

    def _start_actions(self) -> None:
        """Called from the host's on_mount."""
        for msg in getattr(self, "_displaced_notices", ()):
            self.notify(msg, severity="warning", markup=False, timeout=12)
        if self._roles_probe is not None:
            self.call_after_refresh(self._kick_agent_poll)
            self.set_interval(AGENT_POLL_INTERVAL, self._kick_agent_poll)
        if self._startup_harvest:
            self.run_worker(self._harvest_refresh(show_panel=False),
                            group="sitrep-harvest", exit_on_error=False)
        if self._trails_scan is not None:
            # The first scan is kicked by the host's first `_apply`; this keeps
            # the membership current while the store itself is quiet.
            self.set_interval(trails_model.TRAILS_RESCAN_INTERVAL, self._kick_trails_scan)
        if self._frozen_scan is not None:
            # A no-op unless a question item's details are the active screen.
            self.set_interval(FROZEN_RESCAN_INTERVAL, self._frozen_tick)

    # -- keys ------------------------------------------------------------------

    def _settle_displaced_defaults(self) -> None:
        """A saved shortcut always wins its key (t2391).

        ``ShortcutsMixin`` applies a saved override with no collision check and
        appends it to the key's live bucket, where a DEFAULT binding already on
        that key fires first. The shortcut editor refuses such a collision, so
        it arises only when a default key changes -- t2391 moved Pick advice to
        `N` and gave `n` to What now, so a saved ``request_pick_advice: n``
        (or a shared ``tui_switcher: N``) would otherwise lose its key.

        A binding is *remapped* when its effective key (``self.BINDINGS``, every
        scope the registry resolved, ``shared`` included) differs from its class
        default. Only a binding whose default MOVED (``MOVED_DEFAULT_ACTIONS``)
        can be displaced: when it is NOT remapped and its default key is a
        remapped binding's effective key, it leaves that key, and takes the
        remapping binding's own default key when nothing is bound there any
        more (Textual's own bindings count), else it is unbound. Every other
        collision is left exactly as the mixin built it: it predates the move,
        and settling it would take a key from a binding whose default never
        changed.
        ``self._displaced`` records ``{action: new key or ""}`` for the key
        texts; an unbound request gets a startup notice naming its typed code.
        """
        self._displaced = {}
        self._displaced_notices = []
        live = getattr(self, "_bindings", None)
        defaults = list(getattr(type(self), "BINDINGS", ()))
        effective = list(getattr(self, "BINDINGS", ()))
        if live is None or len(defaults) != len(effective):
            return
        mapping = live.key_to_bindings
        pairs = [(d, e) for d, e in zip(defaults, effective)
                 if getattr(d, "key", None) and getattr(e, "key", None)]
        winners = {}
        for d, e in pairs:
            if d.key != e.key:
                winners.setdefault(e.key, (d, e))
        for d, e in pairs:
            if d.action not in MOVED_DEFAULT_ACTIONS:
                continue
            if d.key != e.key or d.key not in winners:
                continue
            win_default, win_effective = winners[d.key]
            if win_effective.action == d.action:
                continue
            bucket = [b for b in mapping.get(d.key, []) if b.action != d.action]
            if bucket:
                mapping[d.key] = bucket
            else:
                mapping.pop(d.key, None)
            target = win_default.key
            if target not in mapping:
                mapping[target] = [dataclasses.replace(e, key=target)]
                self._displaced[d.action] = target
                continue
            self._displaced[d.action] = ""
            req = reqs.REQUESTS_BY_ACTION.get(d.action)
            if req is not None:
                code = req.bare or req.template.split()[0]
                self._displaced_notices.append(
                    f"{d.description}: its key {d.key} is taken by your saved "
                    f"shortcut for {win_effective.description or win_effective.action}"
                    f", and {target} is in use too. Type {code} in the sitrep agent, "
                    "or bind it with ?.")

    def action_keys(self) -> dict:
        """The effective keys for the NEXT_STEPS placeholders (user overrides
        included), so the "How" text names the key that really works."""
        import keybinding_registry
        defaults = {a: k for a, k, _ in ACTION_BINDINGS}
        displaced = getattr(self, "_displaced", {})
        keys = {}
        for ph, action in _KEY_PLACEHOLDERS.items():
            if action in displaced:
                keys[ph] = displaced[action] or "(unbound: ? to bind)"
                continue
            try:
                keys[ph] = keybinding_registry.resolve_key(
                    self._shortcuts_scope, action, defaults[action]) or defaults[action]
            except Exception:  # noqa: BLE001 - a hint, never fatal
                keys[ph] = defaults[action]
        return keys

    def key_for(self, action: str) -> str:
        placeholder = {v: k for k, v in _KEY_PLACEHOLDERS.items()}.get(action)
        if placeholder:
            return self.action_keys()[placeholder]
        displaced = getattr(self, "_displaced", {})
        if action in displaced:
            return displaced[action]
        default = {a: k for a, k, _ in ACTION_BINDINGS}[action]
        try:
            import keybinding_registry
            return keybinding_registry.resolve_key(self._shortcuts_scope, action,
                                                   default) or default
        except Exception:  # noqa: BLE001
            return default

    # -- item resolution (freshness) -----------------------------------------------

    def _item_action_ok(self, action: str, item: "st.Item | None") -> bool:
        if item is None or self.store is None or self.todo_error:
            return False
        if action == "pick_task":
            key = model.classify(item, self._checks.get(item.num))
            pickable = key == "pick" or (
                key == "recover" and model.recover_category(item) in model.RECOVER_PICKABLE)
            return pickable and model.task_ref_id(item) is not None
        if action == "open_in_board":
            return model.task_ref_id(item) is not None
        if action == "open_in_trails":
            task_id = model.task_ref_id(item)
            return (task_id is not None
                    and self.trails_for(task_id).state == trails_model.IN)
        if action == "show_push":
            return st.parse_push_ref(item.ref) is not None
        if action == "dismiss_item":
            return item.state in ("open", "unknown")
        if action == "request_triage":
            return model.classify(item, self._checks.get(item.num)) in ("triage", "review")
        if action == "request_ask":
            return True
        if action == "request_situation":
            return bool(reqs.item_direction(self.store, item))
        if action == "request_trail_refresh":
            return model.classify(item, self._checks.get(item.num)) == "watch"
        return False

    def _current_action_item(self) -> "st.Item | None":
        """The item an item action would act on, resolved against the CURRENT
        store (bindings only -- the action itself uses _resolve_action_item)."""
        screen = self._top_screen()
        if self.store is None or screen is None:
            return None
        num = getattr(screen, "item_num", None)
        if num is not None:
            return self.store.items.get(num)
        if self._is_main_screen(screen):
            cid = self._selected_cid()
            return self.store.items.get(int(cid[1:])) if cid else None
        return None

    def _resolve_action_item(self, action: str) -> "st.Item | None":
        """The item ``action`` may act on NOW, or None (refused, with a toast).

        From a details screen the snapshot's item is re-resolved by id (ids
        are never reused) and compared by rev (revs are store-wide and never
        reused): a moved rev means the item may mean something else, so the
        details are refreshed and nothing runs until the key is pressed
        again."""
        if self.store is None or self.todo_error:
            self.notify(f"The store is unusable — press {self.key_for('restore_store')} "
                        "to restore it", severity="warning", markup=False)
            return None
        screen = self.screen
        num = getattr(screen, "item_num", None)
        if num is not None:
            cur = self.store.items.get(num)
            if cur is None:
                self.call_later(self._close_details, screen)
                self.notify(f"c{num} is no longer in the store", severity="warning",
                            markup=False)
                return None
            if cur.rev != screen.item_rev:
                self.call_later(self._replace_details, screen, num)
                self.notify(f"c{num} changed since these details were opened — details "
                            f"refreshed; press {self.key_for(action)} again",
                            severity="warning", markup=False)
                return None
            item = cur
        elif self._is_main_screen(screen):
            cid = self._selected_cid()
            item = self.store.items.get(int(cid[1:])) if cid else None
        else:
            return None
        if not self._item_action_ok(action, item):
            what = item.cid if item is not None else "this row"
            self.notify(f"{_ACTION_LABEL[action]} does not apply to {what}",
                        severity="warning", markup=False)
            return None
        return item

    async def _close_details(self, screen) -> None:
        if self.screen is screen:
            await screen.dismiss()

    async def _replace_details(self, screen, num: int) -> None:
        if self.screen is screen:
            await screen.dismiss()
        self.open_item(num)

    # -- harvest + refresh ---------------------------------------------------------

    def action_harvest_refresh(self) -> None:
        screen = self._top_screen()
        if not (self._is_main_screen(screen) or getattr(screen, "item_num", None) is not None):
            return
        if self.harvest_progress:
            self.notify("A harvest + refresh is already running", severity="warning")
            return
        self.run_worker(self._harvest_refresh(show_panel=True), group="sitrep-harvest",
                        exit_on_error=False)

    async def _harvest_refresh(self, show_panel: bool) -> None:
        if self.harvest_progress:
            return
        self.harvest_progress = "1/3 Harvesting"
        try:
            self.refresh_bindings()
            rc, out = await self._runner([HARVEST_SH, "all", "--root", self.root],
                                         HARVEST_ALL_TIMEOUT)
            h_ok, h_verdict, h_lines = summarize_harvest_all(rc, out)
            # The crash detector (t2299_3) runs between the two, so the
            # recovery items it writes are re-checked by this same refresh.
            # Each step stands alone: a failed harvest or detector run never
            # stops the next one.
            self.harvest_progress = "2/3 Checking for crashes"
            rc_c, out_c = await self._runner([HARVEST_SH, "crashed", "--root", self.root],
                                             HARVEST_CRASHED_TIMEOUT)
            c_ok, c_verdict, c_lines = summarize_crashed(rc_c, out_c)
            # Refresh runs even after a failed harvest: it re-checks the items
            # already in the store and needs nothing from this harvest.
            self.harvest_progress = "3/3 Refreshing items"
            rc2, out2 = await self._runner(
                [REFRESH_SH, "--root", self.root, "--budget", f"{model.REFRESH_BUDGET:g}"],
                model.REFRESH_TIMEOUT)
            report = model.parse_refresh_output(rc2, out2)
            ok = h_ok and c_ok and report.ok
            self._last_refresh = (_dt.datetime.now().strftime("%H:%M"), ok)
            await self._poll_store()
        finally:
            self.harvest_progress = ""
            self.refresh_bindings()
        self._render_header()
        verdicts = [h_verdict, c_verdict, report.verdict()]
        lines = h_lines + c_lines + refresh_lines(report)
        if show_panel:
            self.push_screen(ResultDialog("Harvest + refresh", verdicts, lines, failed=not ok))
        else:
            # A partial refresh (items not verified or not reached) is a
            # warning even though the run itself succeeded.
            quiet = ok and not report.partial
            self.notify(" · ".join(verdicts), severity="information" if quiet else "warning",
                        markup=False)

    # -- dismiss -------------------------------------------------------------------

    def action_dismiss_item(self) -> None:
        item = self._resolve_action_item("dismiss_item")
        if item is not None:
            self.run_worker(self._dismiss_flow(item), group="sitrep-dismiss",
                            exclusive=True, exit_on_error=False)

    async def _dismiss_flow(self, item: "st.Item", notice: str = "", reason: str = "") -> None:
        while True:
            reason = await self.push_screen_wait(DismissDialog(item, notice, reason))
            if not reason:
                return                          # cancel: nothing written
            rc, out = await self._runner(
                [WRITER_SH, "dismiss", item.cid, "--outcome", f"user: {reason}",
                 "--expect-rev", str(item.rev)], WRITER_TIMEOUT)
            line = _last_line(out, "STATE", "STALE")
            if rc == 0 and line.startswith("STATE:"):
                await self._poll_store()
                self._close_details_of(item.num)
                self.notify(f"{item.cid} dismissed", markup=False)
                return
            if rc == 0 and line.startswith("STALE:"):
                await self._poll_store()
                cur = self.store.items.get(item.num) if self.store is not None else None
                if cur is None or cur.state not in ("open", "unknown"):
                    state = cur.state if cur is not None else "gone"
                    self.notify(f"{item.cid} changed meanwhile and is now {state} — "
                                "nothing dismissed", severity="warning", markup=False)
                    return
                notice = (f"{item.cid} changed since you looked (rev {item.rev}→{cur.rev}); "
                          "check it and confirm again.")
                item = cur
                continue
            if rc == 3:
                notice = "The store is busy (another writer holds it) — confirm to retry."
                continue
            hint = (f" Press {self.key_for('restore_store')} to restore it."
                    if rc == 4 else "")
            self.push_screen(ResultDialog(
                f"Dismiss {item.cid} failed", [f"Nothing was dismissed (exit {rc}).{hint}"],
                [_tail(out)], failed=True))
            return

    def _close_details_of(self, num: int) -> None:
        screen = self.screen
        if getattr(screen, "item_num", None) == num:
            self.call_later(self._close_details, screen)

    # -- restore -------------------------------------------------------------------

    def action_restore_store(self) -> None:
        if not self._is_main_screen(self.screen):
            return
        if not (self.todo_error or self.qa_error):
            self.notify("The store reads fine — nothing to restore", markup=False)
            return
        self.run_worker(self._restore_flow(), group="sitrep-restore", exclusive=True,
                        exit_on_error=False)

    async def _restore_flow(self) -> None:
        kinds = [k for k, err in (("todo", self.todo_error), ("qa", self.qa_error)) if err]
        if not kinds:
            return
        names = " and ".join(f"{k}.md" for k in kinds)
        yes = await self.push_screen_wait(ConfirmDialog(
            "Restore the sitrep store",
            f"Restore {names} from the last good generation? A damaged file is kept "
            "under recovered/. If it was repaired meanwhile, nothing is restored.",
            confirm="Restore"))
        if not yes:
            return
        lines, failed = [], False
        for kind in kinds:
            # --if-damaged: the writer decides under its lock (a repair plus a
            # newer write since this dialog opened must never be rolled back).
            rc, out = await self._runner([WRITER_SH, "restore", kind, "--if-damaged"],
                                         WRITER_TIMEOUT)
            line = _last_line(out, "RESTORED", "RESTORE_NOT_NEEDED")
            if rc == 0 and line.startswith("RESTORED:"):
                fname, _, kept = line[len("RESTORED:"):].partition("|")
                lines.append(f"{fname}: restored the last good generation"
                             + ("" if kept == "no-damaged-copy" else f" (damaged copy: {kept})"))
            elif rc == 0 and line.startswith("RESTORE_NOT_NEEDED:"):
                lines.append(f"{kind}.md is healthy again — nothing restored")
            elif rc == 3:
                failed = True
                lines.append(f"{kind}.md: the store is busy — try again")
            else:
                failed = True
                lines.append(f"{kind}.md: restore failed (exit {rc}) {_tail(out, 2)}".rstrip())
        await self._poll_store()
        self.push_screen(ResultDialog("Restore", lines, [], failed=failed))

    # -- agent status + respawn -----------------------------------------------------

    def _kick_agent_poll(self) -> None:
        if self._roles_probe is None or self._agent_poll_busy:
            return
        self._agent_poll_busy = True
        self.run_worker(self._poll_agent(), group="sitrep-agent", exit_on_error=False)

    async def _poll_agent(self) -> None:
        import asyncio
        try:
            ok, agent, _tui = await asyncio.to_thread(self._roles_probe)
        except Exception:  # noqa: BLE001 - an unknown state, never a crash
            ok, agent = False, None
        finally:
            self._agent_poll_busy = False
        state = "unknown" if not ok else ("running" if agent else "absent")
        if state != self.agent_state:
            self.agent_state = state
            self._render_header()
            self.refresh_bindings()

    def agent_header(self) -> str:
        if self.agent_state == "running":
            return "agent: running"
        if self.agent_state == "absent":
            return f"agent: not running — press {self.key_for('respawn_agent')}"
        return "agent: unknown"

    def action_respawn_agent(self) -> None:
        if not self._is_main_screen(self.screen):
            return
        if self._roles_probe is None:
            self.notify("Not in tmux — run: ait sitrep", severity="warning", markup=False)
            return
        self.run_worker(self._respawn_flow(), group="sitrep-respawn", exclusive=True,
                        exit_on_error=False)

    async def _respawn_flow(self) -> None:
        import asyncio
        try:
            ok, agent, _tui = await asyncio.to_thread(self._roles_probe)
        except Exception:  # noqa: BLE001
            ok, agent = False, None
        if not ok:
            self.notify("Could not check the sitrep agent (tmux query failed)",
                        severity="error", markup=False)
            return
        if agent:
            self.agent_state = "running"
            self._render_header()
            self.refresh_bindings()
            self.notify("The sitrep agent is running", markup=False)
            return
        session = None
        if self._own_session is not None:
            try:
                session = await asyncio.to_thread(self._own_session)
            except Exception:  # noqa: BLE001
                session = None
        if not session:
            self.notify("Could not tell which tmux session this TUI is in",
                        severity="error", markup=False)
            return
        yes = await self.push_screen_wait(ConfirmDialog(
            "Restart the sitrep agent",
            "Start the sitrep agent again beside this TUI?", confirm="Restart"))
        if not yes:
            return
        rc, out = await self._runner(
            [SITREP_SH, "open", "--root", self.root, "--session", session],
            SITREP_OPEN_TIMEOUT)
        msg, severity = sitrep_cli.sitrep_open_message(rc, out)
        self.notify(msg, severity=severity, markup=False)
        self._kick_agent_poll()

    # -- agent requests (t2211_4) ---------------------------------------------------

    def request_available(self) -> bool:
        """The request keys apply at all: in tmux, and the agent runs."""
        return self._deliver is not None and self.agent_state == "running"

    def action_request_triage(self) -> None:
        self._start_request("request_triage")

    def action_request_ask(self) -> None:
        self._start_request("request_ask")

    def action_request_situation(self) -> None:
        self._start_request("request_situation")

    def action_request_trail_refresh(self) -> None:
        self._start_request("request_trail_refresh")

    def action_request_pick_advice(self) -> None:
        self._start_request("request_pick_advice")

    def action_request_what_now(self) -> None:
        self._start_request("request_what_now")

    def action_request_directions(self) -> None:
        self._start_request("request_directions")

    def _start_request(self, action: str) -> None:
        """Re-check everything the binding gate checked, then build and send."""
        req = reqs.REQUESTS_BY_ACTION[action]
        screen = self._top_screen()
        if not (self._is_main_screen(screen) or getattr(screen, "item_num", None) is not None
                or getattr(screen, "direction_slug", None) is not None):
            return
        if not self._request_ok_now():
            return
        if action in reqs.DIRECTION_REQUESTS:
            self._start_direction_request(req, screen)
            return
        item = None
        if action in reqs.ITEM_REQUESTS:
            item = self._resolve_action_item(action)
            if item is None:
                return
        if action != "request_ask":
            self._send_request(req, item, "")
            return
        num = item.num

        def on_result(text) -> None:
            if text is None:
                return
            # Re-resolve: the store may have moved while the dialog was open.
            cur = self.store.items.get(num) if self.store is not None else None
            if cur is None or self.todo_error or not self._item_action_ok(action, cur):
                self.notify(f"c{num} changed while the dialog was open — not sent",
                            severity="warning", markup=False)
                return
            self._send_request(req, cur, text)

        self.push_screen(AskAgentDialog(item), on_result)

    def _request_ok_now(self) -> bool:
        if not self.request_available():
            hint = (f" — press {self.key_for('respawn_agent')} to start it"
                    if self.agent_state == "absent" else "")
            self.notify(f"The sitrep agent is not running{hint}", severity="warning",
                        markup=False)
            return False
        if self._request_inflight:
            self.notify("A request is already being delivered to the sitrep agent",
                        severity="warning", markup=False)
            return False
        return True

    def _send_request(self, req: "reqs.AgentRequest", item, text: str,
                      direction: "str | None" = None, precheck=None,
                      on_stale=None) -> None:
        """Build ``req``'s line and deliver it. ``precheck`` (an async callable,
        t2335_5) goes to the delivery, which awaits it as its last step before
        the paste; ``on_stale`` (async) runs when it refused."""
        if not self._request_ok_now():
            return
        line = reqs.build_request(req, item, self.store, text, direction=direction)
        if not line:
            what = (item.cid if item is not None
                    else (direction or "this store"))
            self.notify(f"{req.label}: no request can be built for {what}",
                        severity="warning", markup=False)
            return
        self._request_inflight = True
        self.refresh_bindings()
        self.run_worker(self._deliver_flow(req, line, precheck, on_stale),
                        group="sitrep-request", exit_on_error=False)

    async def _deliver_flow(self, req: "reqs.AgentRequest", line: str,
                            precheck=None, on_stale=None) -> None:
        try:
            if precheck is None:
                result = await self._deliver(line)
            else:
                result = await self._deliver(line, precheck=precheck)
        except Exception as e:  # noqa: BLE001 - reported, never a crash or a "sent"
            result = delivery.DeliveryResult(delivery.UNKNOWN, f"error: {e}", line)
        finally:
            self._request_inflight = False
            self.refresh_bindings()
        if on_stale is not None and result.code == STALE_TARGET_CODE:
            # Before the result panel: the refresh replaces the details only
            # while they are the active screen.
            try:
                await on_stale()
            except Exception as e:  # noqa: BLE001 - the refusal is still reported
                self.log.error(f"sitrep tui: refresh after a stale request failed: {e}")
        self.report_request(req, result)

    # -- the direction request (t2335_5) -----------------------------------------

    def _start_direction_request(self, req: "reqs.AgentRequest", screen) -> None:
        """``D``: ``>d <slug>`` for the direction in view, ``>d`` store-wide.

        The rev the user SAW (the row as drawn, the details as opened) is
        compared with the polled store here -- a fast fail only -- and again,
        authoritatively, by the delivery's precheck against a fresh read of
        the store right before the paste."""
        target = self._direction_in_view()
        if target is None:
            return
        if self.store is None or self.todo_error:
            self.notify(f"The store is unusable — press {self.key_for('restore_store')} "
                        "to restore it", severity="warning", markup=False)
            return
        slug, seen = target
        if not slug:
            self._send_request(req, None, "", direction="")
            return
        if dirs.current_rev(self.store, slug) != seen:
            self.run_worker(self._after_direction_refusal(screen, slug),
                            group="sitrep-direction-refresh", exit_on_error=False)
            return
        manual = f">d {slug}"
        if len(manual) > delivery.REQUEST_MAX_CHARS:
            # The store's slug grammar is unbounded; the delivery's one-line
            # rule is not. Say so, and hand over the line to type.
            self.push_screen(ManualRequestDialog(
                f"Summarise {slug}",
                f"This direction's name is too long for the TUI to type: the request "
                f"is {len(manual)} characters, and the TUI types at most "
                f"{delivery.REQUEST_MAX_CHARS}. Type it into the sitrep agent "
                "yourself:", manual))
            return

        async def precheck() -> str:
            return await self._direction_precheck(slug, seen)

        async def on_stale() -> None:
            await self._after_direction_refusal(screen, slug)

        self._send_request(req, None, "", direction=slug, precheck=precheck,
                           on_stale=on_stale)

    async def _direction_precheck(self, slug: str, seen_rev: int) -> str:
        """The delivery's last check before the paste: a FRESH read of the
        store (never the polled copy). ``""`` when ``slug`` still has the rev
        the user saw, else the reason. Its snapshot is never applied: the one
        reload path (``_reload_now``) keeps the applied store in read order."""
        snap = await asyncio.to_thread(model.load_snapshot, self.store_dir)
        if snap is None or snap.store is None or snap.todo_error:
            err = (snap.todo_error if snap is not None else "") or "no store"
            return f"store_unreadable:{err}"
        now = dirs.current_rev(snap.store, slug)
        if now is None:
            return "gone"
        if now != seen_rev:
            return f"rev_moved:{seen_rev}->{now}"
        return ""

    async def _after_direction_refusal(self, screen, slug: str) -> None:
        """A ``D`` for ``slug`` was refused as stale: reload through the one
        ordered path, then refresh what the user looks at FROM THE APPLIED
        STORE and say to press the key again. An unusable reload refreshes
        nothing (the cached store proves nothing)."""
        usable = await self._reload_now()
        key = self.key_for("request_directions")
        if not usable:
            if self.todo_error or self.store is None:
                msg = (f"{slug}: the store could not be read "
                       f"({self.todo_error or 'unusable'}) — nothing sent")
            else:
                msg = (f"{slug}: the store could not be re-read just now — nothing "
                       f"sent; press {key} to try again")
            self.notify(msg, severity="warning", markup=False)
            return
        on_details = (getattr(screen, "direction_slug", None) == slug
                      and self.screen is screen)
        if dirs.current_rev(self.store, slug) is None:
            if on_details:
                await screen.dismiss()
            self.notify(f"{slug} is no longer a direction — nothing sent",
                        severity="warning", markup=False)
            return
        if on_details:
            await screen.dismiss()
            self.open_direction(slug)
            self.notify(f"{slug} changed since these details were opened — details "
                        f"refreshed; press {key} again", severity="warning", markup=False)
        else:
            self.notify(f"{slug} changed since the row was drawn — press {key} again",
                        severity="warning", markup=False)

    def report_request(self, req: "reqs.AgentRequest", result: "delivery.DeliveryResult") -> None:
        """Toast every outcome; anything but ``submitted`` also opens the result
        panel, so a request left waiting or refused is never missed."""
        if result.submitted:
            severity = "information"
        elif result.code == delivery.UNKNOWN:
            severity = "error"
        else:
            severity = "warning"
        self.notify(f"{result.message()}: {result.request}", severity=severity,
                    markup=False)
        if result.submitted:
            return
        lines = [f"request: {result.request}", f"result: {result.code}"]
        if result.detail:
            lines.append(f"detail: {result.detail}")
        self.push_screen(ResultDialog(f"{req.label}", [result.message()], lines,
                                      failed=result.code == delivery.UNKNOWN))

    # -- launches --------------------------------------------------------------------

    def action_pick_task(self) -> None:
        item = self._resolve_action_item("pick_task")
        if item is None:
            return
        task_id = model.task_ref_id(item)
        root = Path(self.root)
        if alu.focus_existing_agent_window(task_id, root):
            self.notify(f"Switched to the running agent window for t{task_id}", markup=False)
            return
        screen = build_pick_screen(root, task_id, narrow=True)
        if screen is None:
            self.notify(f"Could not resolve the pick command for t{task_id}",
                        severity="error", markup=False)
            return
        num = item.num

        def on_result(result) -> None:
            if result is None:
                return
            # Re-resolve: the store may have moved while the dialog was open.
            cur = self.store.items.get(num) if self.store is not None else None
            if (cur is None or self.todo_error
                    or not self._item_action_ok("pick_task", cur)
                    or model.task_ref_id(cur) != task_id):
                self.notify(f"c{num} changed while the dialog was open — not launched",
                            severity="warning", markup=False)
                return
            if isinstance(result, alu.TmuxLaunchConfig):
                _pid, err = alu.launch_in_tmux(screen.full_command, result)
                if err:
                    self.notify(f"Launch failed: {err}", severity="error", markup=False)
                    return
                if result.new_window:
                    alu.maybe_spawn_minimonitor(result.session, result.window)
                self.notify(f"Launched /aitask-pick {task_id}", markup=False)
            elif result == "run":
                self.notify("This pane cannot run the agent — choose a tmux window",
                            severity="warning", markup=False)

        self.push_screen(screen, on_result)

    def action_open_in_board(self) -> None:
        item = self._resolve_action_item("open_in_board")
        if item is not None:
            self._board_worker(model.task_ref_id(item))

    @work(thread=True, group="sitrep-board", exclusive=True, exit_on_error=False)
    def _board_worker(self, task_id: str) -> None:
        for msg, severity in open_in_board(self.root, task_id):
            self.call_from_thread(self.notify, msg, severity=severity, markup=False)

    # -- trails (t2211_10) ---------------------------------------------------------

    def trails_for(self, task_id: "str | None") -> "trails_model.TaskTrails":
        """The trail membership of local task ``task_id`` as last scanned."""
        if self._trails_scan is None:
            return trails_model.TASK_TRAILS_OFF
        if self._trails is None:
            return trails_model.TASK_TRAILS_LOOKING
        return self._trails.lookup(task_id)

    def _kick_trails_scan(self) -> None:
        """Start a membership scan, or mark one due when one is in flight
        (one scan at a time; a trigger during a scan reruns it once)."""
        if self._trails_scan is None:
            return
        if self._trails_busy:
            self._trails_dirty = True
            return
        self._trails_busy = True
        self._trails_dirty = False
        self._trails_worker()

    @work(thread=True, group="sitrep-trails", exit_on_error=False)
    def _trails_worker(self) -> None:
        try:
            result = self._trails_scan(self.root)
        except Exception as e:  # noqa: BLE001 - the scanner never raises; belt and braces
            result = trails_model.Membership(False, f"trail scan failed: {e}")
        self.call_from_thread(self._on_trails_scanned, result)

    def _on_trails_scanned(self, result: "trails_model.Membership") -> None:
        self._trails_busy = False
        self._trails = result
        top = self._top_screen()
        if top is not None:
            self.refresh_bindings()
            # Details are snapshots of the item, but their trail rows follow the
            # scan. Only the ACTIVE details screen is touched: one that was
            # closed or covered meanwhile is not the screen for this result
            # (a covered one re-pulls on resume).
            set_trails = getattr(top, "set_trails", None)
            if callable(set_trails) and is_active_screen(top):
                set_trails(self.trails_for(top.task_id))
        if self._trails_dirty:
            self._kick_trails_scan()

    # -- frozen sources (t2350) ----------------------------------------------------
    #
    # A question item's details say when its source agent is still frozen
    # (`frozen_sitrep.FrozenSourceIndex`). Display only. The scan runs only
    # while it can be shown: the details request one on EVERY activation
    # (`ItemDetailScreen.on_screen_resume` -- Textual posts ScreenResume on the
    # initial push too, so that is the sole request path), and the interval
    # tick rescans only while such a screen is active. A screen shows a result
    # only from a scan that STARTED at or after its latest activation, so
    # neither a pre-open map nor one from before it was covered can reappear.

    def frozen_sources_for(self, num: int, min_seq: "int | None") -> tuple:
        """The frozen sources of item ``num`` from a scan started at or after
        ``min_seq``; ``()`` when off, not requested, not scanned yet, too old,
        or not linked."""
        if (self._frozen_scan is None or min_seq is None or self._frozen_map is None
                or self._frozen_map_seq < min_seq):
            return ()
        return tuple(self._frozen_map.get(num, ()))

    def request_frozen_sources(self) -> "int | None":
        """Kick a scan for a screen that just became active and return the
        threshold its results must reach: the sequence of the NEXT scan to
        start (this kick's, or a busy scan's dirty rerun). None when off."""
        if self._frozen_scan is None:
            return None
        min_seq = self._frozen_seq + 1
        self._kick_frozen_scan()
        return min_seq

    def _kick_frozen_scan(self) -> None:
        """Start a scan, or mark one due when one is in flight (one scan at a
        time; a trigger during a scan reruns it once)."""
        if self._frozen_scan is None:
            return
        if self._frozen_busy:
            self._frozen_dirty = True
            return
        self._frozen_busy = True
        self._frozen_dirty = False
        self._frozen_seq += 1
        self._frozen_worker(self._frozen_seq)

    def _frozen_tick(self) -> None:
        """The rescan interval: a scan only while it can be shown."""
        top = self._top_screen()
        if (top is not None and is_active_screen(top)
                and getattr(top, "wants_frozen_sources", False)):
            self._kick_frozen_scan()

    @work(thread=True, group="sitrep-frozen", exit_on_error=False)
    def _frozen_worker(self, seq: int) -> None:
        try:
            result = self._frozen_scan(self.store_dir)
        except Exception:  # noqa: BLE001 - the index never raises; belt and braces
            result = {}
        self.call_from_thread(self._on_frozen_scanned, seq, result)

    def _on_frozen_scanned(self, seq: int, result) -> None:
        self._frozen_busy = False
        self._frozen_map = result if isinstance(result, dict) else {}
        self._frozen_map_seq = seq
        try:
            top = self._top_screen()
            # Only the ACTIVE screen, and only one that asked: a later details
            # screen of the same class (a task item) carries no threshold.
            if (top is not None and is_active_screen(top)
                    and getattr(top, "wants_frozen_sources", False)):
                top.set_frozen_sources(
                    self.frozen_sources_for(top.item_num, top.frozen_min_seq))
        except Exception as e:  # noqa: BLE001 - the line is decoration
            self.log.error(f"sitrep tui: frozen-source update failed: {e}")
        finally:
            if self._frozen_dirty:
                self._kick_frozen_scan()

    def action_open_in_trails(self) -> None:
        target = self._direction_in_view()
        if target is not None:
            if target[0]:
                screen = self.screen
                chosen = None
                if getattr(screen, "direction_slug", None) is not None:
                    chosen = screen.highlighted_trail()
                self._direction_trail_flow(target[0], chosen)
            return
        item = self._resolve_action_item("open_in_trails")
        if item is None:
            return
        task_id = model.task_ref_id(item)
        trails = self.trails_for(task_id)
        screen = self.screen
        chosen = None
        highlighted = getattr(screen, "highlighted_trail", None)
        if callable(highlighted):
            chosen = highlighted()
        if chosen is None and len(trails.trails) == 1:
            chosen = trails.trails[0].handle
        if chosen is not None:
            self._launch_trail(task_id, chosen)
            return
        num = item.num

        def on_result(handle) -> None:
            if handle is None:
                return
            # Re-resolve: the store or the membership may have moved while the
            # picker was open.
            cur = self.store.items.get(num) if self.store is not None else None
            if (cur is None or self.todo_error
                    or not self._item_action_ok("open_in_trails", cur)
                    or model.task_ref_id(cur) != task_id):
                self.notify(f"c{num} changed while the dialog was open — not shown",
                            severity="warning", markup=False)
                return
            self._launch_trail(task_id, handle)

        self.push_screen(trails_model.TrailPickerDialog(task_id, trails.trails), on_result)

    def open_trail_from_details(self, screen, handle: str) -> None:
        """Enter on a details trail row: the same re-resolve as the key, then
        the row's OWN handle (never a position in the current membership)."""
        if self.screen is not screen:
            return
        item = self._resolve_action_item("open_in_trails")
        if item is not None:
            self._launch_trail(model.task_ref_id(item), handle)

    def _launch_trail(self, task_id: str, handle: str) -> None:
        trail = self.trails_for(task_id).find(handle)
        if trail is None:
            self.notify(f"t{task_id} is no longer listed in {handle} — not shown",
                        severity="warning", markup=False)
            return
        self._trails_jump_worker(handle, task_id, trail.name)

    @work(thread=True, group="sitrep-trails-jump", exclusive=True, exit_on_error=False)
    def _trails_jump_worker(self, handle: str, task_id: str, name: str) -> None:
        for msg, severity in open_in_trails(self.root, handle, task_id, name):
            self.call_from_thread(self.notify, msg, severity=severity, markup=False)

    # -- a direction in its trail (t2335_5) ------------------------------------------

    def trail_name(self, handle: str) -> str:
        """The display name of trail ``handle`` from the last membership scan,
        else the handle itself (untrusted text: shown as plain text)."""
        scan = self._trails
        for refs in (scan.by_task.values() if scan is not None and scan.ok else ()):
            for ref in refs:
                if ref.handle == handle:
                    return ref.name or handle
        return handle

    def _direction_view_now(self, slug: str) -> "dirs.DirectionView | None":
        """``slug`` in the CURRENT store, or None (with a toast)."""
        if self.store is None or self.todo_error:
            self.notify(f"The store is unusable — press {self.key_for('restore_store')} "
                        "to restore it", severity="warning", markup=False)
            return None
        # The views of the APPLIED store generation (set with it in `_apply`):
        # no rebuild, no membership rescan.
        view = dirs.find_view(self._dir_views, slug)
        if view is None:
            self.notify(f"{slug} is no longer a direction", severity="warning",
                        markup=False)
        return view

    def _jump_state(self, view: "dirs.DirectionView") -> tuple:
        """``(ids, skipped, mode)`` of a jump for ``view`` (of the applied
        store generation): ``full`` (every task highlighted), ``partial``
        (some refs cannot be sent) or ``bare`` (nothing to highlight: the trail
        opens without a new highlight)."""
        ids, skipped = dirs.direction_task_ids(self.store, view.slug, pending=view.pending)
        mode = "partial" if ids and skipped else ("full" if ids else "bare")
        return list(ids), tuple(skipped), mode

    def _direction_trail_flow(self, slug: str, chosen: "str | None" = None) -> None:
        """``z`` on a direction (and Enter on a details trail row, with
        ``chosen``): resolve the trail against the CURRENT store, then jump."""
        view = self._direction_view_now(slug)
        if view is None:
            return
        if not view.trails:
            self.notify(f"{view.title} has no linked trail — press "
                        f"{self.key_for('request_directions')} to ask the agent: >d {slug}",
                        severity="warning", markup=False)
            return
        if chosen is not None:
            if chosen not in view.trails:
                self.notify(f"{chosen} is no longer linked to {view.title} — not shown",
                            severity="warning", markup=False)
                return
            self._confirm_direction_jump(view, chosen)
            return
        if len(view.trails) == 1:
            self._confirm_direction_jump(view, view.trails[0])
            return

        def on_result(handle) -> None:
            if handle is not None:
                self._direction_trail_flow(slug, handle)   # re-resolves

        rows = [trails_model.TrailRef(h, self.trail_name(h)) for h in view.trails]
        self.push_screen(trails_model.TrailPickerDialog(
            slug, rows, title=f"Show {view.title} in which trail?"), on_result)

    def open_direction_trail(self, screen, handle: str) -> None:
        """Enter on a direction details' trail row: that row's OWN handle."""
        if self.screen is not screen:
            return
        slug = getattr(screen, "direction_slug", None)
        if slug:
            self._direction_trail_flow(slug, handle)

    def _confirm_direction_jump(self, view: "dirs.DirectionView", handle: str,
                                notice: str = "") -> None:
        """Jump, or first say in a dialog what limits the highlight -- nothing
        that is known before the jump may only be said after it: a jump to
        another tmux session shows no notice here. ``view`` is of the applied
        store generation."""
        slug = view.slug
        ids, skipped, mode = self._jump_state(view)
        if mode == "full":
            self._launch_direction_trail(view, handle, ids)
            return
        name = self.trail_name(handle)

        def on_result(ok) -> None:
            if ok:
                self.run_worker(self._recheck_direction_jump(slug, handle, mode, skipped),
                                group="sitrep-direction-jump", exit_on_error=False)

        self.push_screen(trails_model.DirectionTrailDialog(
            f"Show {view.title} in trail {name}", mode, skipped, notice), on_result)

    async def _recheck_direction_jump(self, slug: str, handle: str, shown_mode: str,
                                      shown_skipped: tuple) -> None:
        """After "Open trail": reload through the ordered path, recompute the
        jump and launch only what the dialog described. A change re-presents
        the dialog; an unusable store launches nothing (its cached copy may
        still match and proves nothing)."""
        usable = await self._reload_now()
        if not usable:
            restore = self.key_for("restore_store")
            if not (self.todo_error or self.store is None):
                # A transient failure (``_reload_error``), not a store problem:
                # Restore would not be offered, and a retry is the answer.
                self.notify("The store could not be re-read just now — nothing "
                            f"opened; press {self.key_for('open_in_trails')} to try "
                            "again", severity="warning", markup=False)
                return
            if self._is_main_screen(self.screen):
                msg = (f"The store could not be read — nothing opened; press {restore} "
                       "to restore")
            else:
                msg = ("The store could not be read — nothing opened; go back to the "
                       f"list ({self._back_key()}) and press {restore} to restore")
            self.notify(msg, severity="warning", markup=False)
            return
        view = self._direction_view_now(slug)
        if view is None:
            return
        if handle not in view.trails:
            self.notify(f"{handle} is no longer linked to {view.title} — not shown",
                        severity="warning", markup=False)
            return
        ids, skipped, mode = self._jump_state(view)
        if (mode, skipped) == (shown_mode, shown_skipped):
            self._launch_direction_trail(view, handle, ids)
            return
        if mode == "full":
            self.notify(f"{view.title} changed while the dialog was open — press "
                        f"{self.key_for('open_in_trails')} again",
                        severity="warning", markup=False)
            return
        self._confirm_direction_jump(view, handle,
                                     notice="The direction changed while this was open.")

    def _back_key(self) -> str:
        """The effective key of a direction details screen's Back."""
        try:
            import keybinding_registry
            return keybinding_registry.resolve_key("sitrep_tui.direction", "close",
                                                   "escape") or "escape"
        except Exception:  # noqa: BLE001 - a hint, never fatal
            return "escape"

    def _launch_direction_trail(self, view: "dirs.DirectionView", handle: str,
                                ids: list) -> None:
        self._direction_jump_worker(handle, list(ids), view.slug,
                                    dirs.highlight_title(view), view.title,
                                    self.trail_name(handle))

    @work(thread=True, group="sitrep-trails-jump", exclusive=True, exit_on_error=False)
    def _direction_jump_worker(self, handle: str, ids: list, slug: str,
                               title: "str | None", label: str, name: str) -> None:
        for msg, severity in open_direction_in_trails(self.root, handle, ids, slug,
                                                      title, label, name):
            self.call_from_thread(self.notify, msg, severity=severity, markup=False)

    def action_show_push(self) -> None:
        item = self._resolve_action_item("show_push")
        if item is not None:
            self._push_worker(item)

    @work(thread=True, group="sitrep-push", exclusive=True, exit_on_error=False)
    def _push_worker(self, item: "st.Item") -> None:
        branch, _sha = st.parse_push_ref(item.ref)
        command, note = model.push_command(self.root, branch)
        self.call_from_thread(self.push_screen, PushCommandDialog(item, command, note))


def _jump_in_project_session(root: str, launch, *, cold_hint: str, failed,
                             opened_elsewhere, shown: str) -> list:
    """Run ``launch(dest_session, project)`` in this project's tmux session and
    move the client there. Shared by the board and trails jumps; each caller
    keeps its own wording.

    Blocking (tmux): thread workers only. Returns ``(message, severity)``
    notices -- none after a successful switch to another session (nobody is
    looking at this pane then).

    The destination is this TUI's own session when it belongs to ``root``,
    else the project's live session; it is re-checked right before the launch
    (a session name can be reused -- `finish_linked_trail_jump`'s rule). A
    different session needs `switch-client`, which only reaches this client
    when this process is a pane of the gateway server. ``launch`` returns
    ``(ok, message)``: an error when not ok, else an optional warning.
    ``failed(msg)`` / ``opened_elsewhere(dest)`` build the caller's wording
    (callables, not format templates: a trail name is untrusted text and may
    contain braces)."""
    project = Path(root)
    own = alu.current_tmux_session()
    if own is None:
        return [(f"Not in an aitasks tmux session — run: {cold_hint}", "warning")]
    dest = own if alu.session_owned_by(own, project) else alu.live_project_session(project)
    if not dest:
        return [("No tmux session runs this project — start one with: ait ide", "error")]
    if not alu.session_owned_by(dest, project):
        return [(f"The tmux session '{dest}' changed before the jump — try again", "error")]
    ok, msg = launch(dest, project)
    if not ok:
        return [(failed(msg), "error")]
    if dest != own:
        if not alu.switch_client_to(dest):
            return [(opened_elsewhere(dest)
                     + f" but switching there failed — switch with: tmux "
                       f"switch-client -t ={dest}", "error")]
        return []
    if msg:
        return [(msg, "warning")]
    return [(shown, "information")]


def open_in_board(root: str, task_id: str) -> list:
    """Show ``t<task_id>`` in this project's board, moving the client there
    (see :func:`_jump_in_project_session`)."""
    return _jump_in_project_session(
        root, lambda dest, project: alu.launch_or_focus_board(dest, project, task_id),
        cold_hint=f"./ait board --focus {task_id}",
        failed=lambda msg: f"Could not open t{task_id} in the board: {msg}",
        opened_elsewhere=lambda dest: f"The board opened in session '{dest}'",
        shown=f"Showing t{task_id} in the board")


def open_direction_in_trails(root: str, handle: str, ids: list, slug: str,
                             title: "str | None" = None, label: str = "",
                             name: str = "") -> list:
    """Show direction ``slug``'s tasks ``ids`` highlighted in trail ``handle``
    (t2335_5), in this project's ``ait trails``, moving the client there.
    ``title``: the record's own title, sent only when the launcher's rule
    accepts it (``dirs.highlight_title``). With no ``ids`` the trail opens
    alone -- the caller has already said so (``DirectionTrailDialog``)."""
    what = label or slug
    shown_name = name or handle
    ids = list(ids)
    if ids:
        def launch(dest, project):
            return alu.launch_or_focus_trails(dest, project, handle, highlight=ids,
                                              direction=slug, title=title)
        cold = direction_trails_command(handle, ids, slug, title)
    else:
        def launch(dest, project):
            return alu.launch_or_focus_trails(dest, project, handle)
        cold = f"./ait trails --trail {handle}"
    return _jump_in_project_session(
        root, launch, cold_hint=cold,
        failed=lambda msg: f"Could not show {what} in trail {shown_name}: {msg}",
        opened_elsewhere=lambda dest: f"ait trails opened in session '{dest}'",
        shown=f"Showing {what} in trail {shown_name}")


def direction_trails_command(handle: str, ids: list, slug: str,
                             title: "str | None" = None) -> str:
    """The ``./ait trails`` command a user runs by hand for a direction's
    highlight, under the launcher's OWN bounds (``_prepare_trails_highlight``):
    at most ``HIGHLIGHT_MAX`` ids with the real total as ``--highlight-total``,
    a slug over the transport bound left out, the title only when valid. So
    the command is one the trails parser accepts."""
    err, sent, total, sent_slug, sent_title, _warnings = alu._prepare_trails_highlight(
        list(ids), slug, title)
    if err:
        return f"./ait trails --trail {handle}"
    parts = ["./ait", "trails", "--trail", handle, "--highlight=" + ",".join(sent)]
    if total > len(sent):
        parts.append(f"--highlight-total={total}")
    if sent_slug:
        parts.append(f"--highlight-direction={sent_slug}")
    if sent_title:
        parts.append("--highlight-title=" + sent_title)
    return " ".join(shlex.quote(p) for p in parts)


def open_in_trails(root: str, handle: str, task_id: str, name: str = "") -> list:
    """Show ``t<task_id>`` in trail ``handle`` in this project's ``ait trails``
    (the trail opened, the card focused), moving the client there (t2211_10).
    A running trails that cannot focus a card still opens the trail; its
    warning is reported."""
    label = name or handle
    return _jump_in_project_session(
        root,
        lambda dest, project: alu.launch_or_focus_trails(dest, project, handle, task_id),
        cold_hint=f"./ait trails --trail {handle} --task {task_id}",
        failed=lambda msg: f"Could not show t{task_id} in trail {label}: {msg}",
        opened_elsewhere=lambda dest: f"ait trails opened in session '{dest}'",
        shown=f"Showing t{task_id} in trail {label}")
