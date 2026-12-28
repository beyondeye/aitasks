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
* **frozen agents**, on the Frozen tab and an agent's details: `v` types
  ``>a <record id>``, `t` ``>t c<N>`` for the item the row names, `r` runs the
  harvest + refresh, and Enter on the details' Next row starts the recommended
  one. `k` drops the agent (``aitask_frozen.sh drop``) after a confirmation.
  A key that cannot run now stays live and says why; the same answer
  (``frozen_availability``) is shown beforehand on the footer label and the row.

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
from textual.widgets import Button, Input, OptionList, SelectionList, Static
from textual.widgets.option_list import Option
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
from sitrep_tui import sitrep_tui_frozen as frozen
from sitrep_tui import sitrep_tui_model as model
from sitrep_tui import sitrep_tui_requests as reqs
from sitrep_tui import sitrep_tui_trails as trails_model
from sitrep_tui.sitrep_tui_widgets import SelectOnClickList, fit_picker_list
from tui_clipboard import copy_to_system_clipboard

#: The delivery result of a request whose precheck found its target changed.
STALE_TARGET_CODE = f"{delivery.REFUSED}:{delivery.R_STALE_TARGET}"
#: The results after which the request's view is refreshed (``on_stale``):
#: refused before the paste, or typed and stopped before the Enter (t2416_3).
STALE_CODES = frozenset({STALE_TARGET_CODE, delivery.TYPED_STALE})
#: The details of the other stops on a stale target: the composer no longer
#: showed exactly the request (before any Enter, or after one).
STALE_DETAIL_PREFIXES = ("composer_changed:stale_target:", "stale_target_after_enter:")


def is_stale_result(result: "delivery.DeliveryResult") -> bool:
    """True when the delivery stopped because the request's target changed."""
    return (result.code in STALE_CODES
            or (result.detail or "").startswith(STALE_DETAIL_PREFIXES))

WRITER_SH = model.SCRIPTS_DIR / "aitask_sitrep_todo.sh"
HARVEST_SH = model.SCRIPTS_DIR / "aitask_sitrep_harvest.sh"
REFRESH_SH = model.SCRIPTS_DIR / "aitask_sitrep_refresh.sh"
SITREP_SH = model.SCRIPTS_DIR / "aitask_sitrep.sh"
FROZEN_SH = model.SCRIPTS_DIR / "aitask_frozen.sh"

#: Hard ceiling on one writer call (it waits for the store mutex itself).
WRITER_TIMEOUT = 60.0

#: Seconds between agent-role probes (one `list-panes -a`, off the event loop).
AGENT_POLL_INTERVAL = 3.0

#: Seconds between frozen-source rescans (t2350) -- only while a question
#: item's details are the active screen. A warm scan is cheap (an mtime-gated
#: registry read, version-cached verdicts); this bounds how long a "still
#: frozen" line can outlive a drop.
FROZEN_RESCAN_INTERVAL = 5.0

#: Seconds between scans of the frozen agents' statuses, only while the Frozen
#: tab or an agent's details are the active screen (a warm scan re-reads only
#: what changed), and between the cheap counts behind the tab's number.
FROZEN_STATUS_INTERVAL = 5.0
FROZEN_COUNT_INTERVAL = 3.0

#: Item actions: shown on the main list and on an item's details.
ITEM_ACTIONS = frozenset({"pick_task", "open_in_board", "open_in_trails", "show_push",
                          "dismiss_item"}) | reqs.ITEM_REQUESTS
#: Agent requests (t2211_4): shown on the main list and an item's details, only
#: while the sitrep agent runs; the item-scoped ones are also ITEM_ACTIONS.
REQUEST_ACTIONS = frozenset(r.action for r in reqs.AGENT_REQUESTS)
#: Requests that act on the direction in view (t2335_5): the Directions tab
#: and a direction's details.
DIRECTION_ACTIONS = reqs.DIRECTION_REQUESTS
#: Requests that act on a frozen source an item's details show (t2416_3).
FROZEN_ACTIONS = reqs.FROZEN_REQUESTS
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
    # The key the monitor and `ait frozenagent` drop with.
    (frozen.DROP, "k", "Drop agent"),
    *((r.action, r.key, r.label) for r in reqs.AGENT_REQUESTS),
)
#: The actions whose default key was MOVED or INTRODUCED after users could save
#: shortcuts: t2391 moved What now to `n` and Pick advice to `N`; t2416_3 added
#: Review frozen on `v`; Priorities came on `i`. Only these are settled against a saved shortcut on
#: their default key (`_settle_displaced_defaults`); a later default move or a
#: new default key adds its action.
CHANGED_DEFAULT_ACTIONS = frozenset({"request_what_now", "request_pick_advice",
                                     "request_frozen_review", "request_priorities",
                                     frozen.DROP})
#: Of those, the one a saved shortcut never MOVES to the key it freed: it cannot
#: be undone, and that key is one the user knows as something else.
UNMOVABLE_ACTIONS = frozenset({frozen.DROP})
#: The name t2391 gave the set (still read by tests and aidocs).
MOVED_DEFAULT_ACTIONS = CHANGED_DEFAULT_ACTIONS
#: Changed defaults that act ONLY on an item's details: a saved Item details
#: (`sitrep_tui.detail`) shortcut on their key would shadow them there, so they
#: are also settled against that scope. What now / Pick advice act on the main
#: list too, so a details-only shortcut never moves them.
DETAIL_ONLY_ACTIONS = frozenset({"request_frozen_review"})
#: The keys that act on the frozen agent in view. There they are always live:
#: one that cannot run now explains itself (``frozen_availability``).
FROZEN_VIEW_ACTIONS = frozenset({frozen.REVIEW, frozen.TRIAGE, frozen.REFRESH,
                                 frozen.DROP})
#: NEXT_STEPS placeholder -> action.
_KEY_PLACEHOLDERS = {"k_pick": "pick_task", "k_board": "open_in_board",
                     "k_push": "show_push", "k_dismiss": "dismiss_item",
                     "k_refresh": "harvest_refresh", "k_triage": "request_triage",
                     "k_ask": "request_ask", "k_trail": "request_trail_refresh",
                     "k_directions": "request_directions",
                     "k_priority": "request_priorities"}

_ACTION_LABEL = {"pick_task": "Pick", "open_in_board": "Open in board",
                 "open_in_trails": "Show in trails",
                 "show_push": "Push command", "dismiss_item": "Dismiss",
                 "request_triage": "Triage", "request_ask": "Ask the agent",
                 "request_situation": "Situation text",
                 "request_trail_refresh": "Trail refresh",
                 "request_directions": "Summarise",
                 "request_frozen_review": "Review frozen agent"}


#: The drop harvests first, for up to 120 s (``agent_freeze.HARVEST_TIMEOUT_DROP``).
DROP_TIMEOUT = 180.0
HARVEST_RUNNING = "A harvest + refresh is already running"
REQUEST_RUNNING = "A request is already being delivered to the sitrep agent"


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


def frozen_source_label(src) -> str:
    """One picker row: who, task and freeze time, and the record id typed."""
    who = src.window or src.record_id
    bits = [f"t{src.task_id}"] if src.task_id else []
    if src.frozen_at:
        bits.append(f"frozen {src.frozen_at}")
    head = f"{who} ({', '.join(bits)})" if bits else who
    return f"{head} — record {src.record_id}"


class FrozenSourceDialog(GuardedModalScreen):
    """Choose which of an item's frozen source agents to review (t2416_3).
    Returns the chosen ``FrozenSource`` from THIS dialog's snapshot, or None
    (Cancel / Esc). A click only selects a row; Enter chooses it. Choosing
    proves nothing: the delivery's precheck re-proves the source.

    Geometry as ``TrailPickerDialog``: docked buttons, the list fitted to the
    rows the screen leaves (``fit_picker_list``, shared with it)."""

    DEFAULT_CSS = """
    FrozenSourceDialog { align: center middle; }
    FrozenSourceDialog > Container {
        width: 90%; max-width: 110; min-width: 24; height: auto; max-height: 100%;
        background: $surface; border: thick $accent; padding: 0 1;
    }
    FrozenSourceDialog .dlg-title { text-style: bold; color: $accent; height: 1;
                                    text-wrap: nowrap; text-overflow: ellipsis; }
    FrozenSourceDialog #fs-list { height: auto; margin: 0; }
    FrozenSourceDialog .dlg-buttons { dock: bottom; height: 3; width: 100%;
                                      layout: horizontal; align: center middle; }
    FrozenSourceDialog .dlg-buttons Button { width: auto; min-width: 10; margin: 0 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, cid: str, sources) -> None:
        super().__init__()
        self.cid = cid
        self.sources = tuple(sources)

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(Content(f"Review which frozen agent of {self.cid}?"),
                         classes="dlg-title")
            yield SelectOnClickList(
                *(Option(Text(frozen_source_label(s)), id=f"fs:{i}")
                  for i, s in enumerate(self.sources)),
                id="fs-list")
            with Container(classes="dlg-buttons"):
                yield Button("Cancel", variant="default", id="fs-cancel")

    def on_mount(self) -> None:
        self._fit_list()
        lst = self.query_one("#fs-list", OptionList)
        lst.highlighted = 0 if self.sources else None
        lst.focus()

    def on_resize(self, event) -> None:
        self._fit_list()

    def _fit_list(self) -> None:
        fit_picker_list(self, "#fs-list")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        _kind, _, idx = (event.option.id or "").partition(":")
        try:
            self.dismiss(self.sources[int(idx)])
        except (ValueError, IndexError):
            self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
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


class FindAgentDialog(GuardedModalScreen):
    """Which frozen agent to show on the Frozen tab: a window name, a record id
    or a task id, matched exactly. Returns the text ("" clears the search), or
    None on Cancel. The short-pane layout of ``AskAgentDialog``."""

    DEFAULT_CSS = _DIALOG_CSS.format(cls="FindAgentDialog") + """
    FindAgentDialog > Container { max-height: 100%; padding: 0 1; }
    FindAgentDialog .dlg-title { margin: 0; height: 1; text-wrap: nowrap;
                                 text-overflow: ellipsis; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self._text = text

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(Content("Find a frozen agent"), classes="dlg-title")
            yield Input(value=self._text, max_length=200,
                        placeholder="window name, task (t42) or record id", id="fa-query")
            with Container(classes="dlg-buttons"):
                yield Button("Find", variant="primary", id="fa-find")
                yield Button("Cancel", variant="default", id="fa-cancel")

    def on_mount(self) -> None:
        self.query_one("#fa-query", Input).focus()

    def _confirm(self) -> None:
        self.dismiss(self.query_one("#fa-query", Input).value.strip())

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._confirm()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "fa-find":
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
    generation); for the frozen agents ``_frozen_context()`` (``(status as
    drawn, row id)`` of the agent in view, or None), ``_frozen_view_active()``
    and ``_draw_frozen_view()``."""

    def _init_actions(self, runner=None, roles_probe=None, own_session=None,
                      startup_harvest: bool = False, trails_scan=None,
                      deliver=None, frozen_scan=None, frozen_verify=None,
                      frozen_status=None) -> None:
        #: ``sitrep_tui_frozen.StatusSource``, or None: the Frozen tab checks
        #: nothing (the test default).
        self._frozen_status = frozen_status
        #: The agents' statuses as last applied (None: no scan landed yet), why
        #: they could not be listed, and the sequence of the scan they are from.
        self._agents: "dict | None" = None
        self._agents_problem = ""
        #: Record id -> what its task is, from the same scan.
        self._agent_tasks: dict = {}
        self._agents_seq = 0
        #: Sequence of the last status scan STARTED, and the one a result must
        #: reach to count as fresh: raised on every activation of a frozen view.
        self._agent_scan_seq = 0
        self._agents_min_seq = 1
        self._agent_scan_busy = False
        self._agent_scan_dirty = False
        #: The record id of the agent being dropped, or "": one at a time.
        self._dropping = ""
        #: The tab's number; None: the registry could not be read last time.
        self._agent_count = 0
        self._agent_count_ok = True
        self._agent_count_busy = False
        #: sync (root) -> trails_model.Membership; None: no trail lookup (the
        #: test default -- a real scan spawns an export subprocess).
        self._trails_scan = trails_scan
        #: sync (store_dir, num, record id, instance) -> "" or a refusal
        #: reason (t2416_3, ``frozen_sitrep.verify_source``): the review key's
        #: last check before the paste. None: no review key.
        self._frozen_verify = frozen_verify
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
        if self._frozen_status is not None:
            self._kick_agent_count()
            self.set_interval(FROZEN_COUNT_INTERVAL, self._kick_agent_count)
            self.set_interval(FROZEN_STATUS_INTERVAL, self._agent_scan_tick)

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
        default. Only a binding whose default MOVED or was INTRODUCED
        (``CHANGED_DEFAULT_ACTIONS``) can be displaced: when it is NOT remapped
        and its default key is a
        remapped binding's effective key, it leaves that key, and takes the
        remapping binding's own default key when nothing is bound there any
        more (Textual's own bindings count), else it is unbound. Every other
        collision is left exactly as the mixin built it: it predates the move,
        and settling it would take a key from a binding whose default never
        changed.
        ``self._displaced`` records ``{action: new key or ""}`` for the key
        texts; an unbound request gets a startup notice naming its typed code.

        Then, for ``DETAIL_ONLY_ACTIONS`` alone (t2416_3), the same rule
        against the Item details scope: see ``_settle_detail_scope``, and then
        against the frozen agent details': ``_settle_frozen_scope``.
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
            if d.action not in CHANGED_DEFAULT_ACTIONS:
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
            # A details-only action also needs the key free on both details
            # screens it works on, where the screen's own bindings fire first --
            # ALL of them, the unchanged defaults included (`enter` is Open).
            if target not in mapping and d.action not in UNMOVABLE_ACTIONS and not (
                    d.action in DETAIL_ONLY_ACTIONS
                    and target in self._detail_keys() | self._frozen_screen_keys()):
                mapping[target] = [dataclasses.replace(e, key=target)]
                self._displaced[d.action] = target
                continue
            self._displaced[d.action] = ""
            self._unbound_notice(d, win_effective, target)
        self._settle_detail_scope(mapping, pairs)
        self._settle_frozen_scope(mapping, pairs)

    def _detail_bindings(self, host_attr: str = "DETAIL_SCOPE") -> list:
        """``[(default binding, effective key), ...]`` of the Item details
        screen (the host's ``DETAIL_SCOPE``) or of the scope ``host_attr``
        names, every binding included: saved overrides resolved through the
        registry, unchanged defaults as they are. Empty when the host names no
        such scope."""
        scope, dbindings = getattr(type(self), host_attr, ("", ()))
        if not scope:
            return []
        import keybinding_registry
        out = []
        for b in dbindings:
            action, key = getattr(b, "action", None), getattr(b, "key", None)
            if not action or not key:
                continue
            try:
                eff = keybinding_registry.resolve_key(scope, action, key) or key
            except Exception:  # noqa: BLE001 - an unreadable override moves nothing
                eff = key
            out.append((b, eff))
        return out

    def _detail_keys(self) -> set:
        return {eff for _b, eff in self._detail_bindings()}

    def _frozen_screen_keys(self) -> set:
        """The keys a frozen agent's details screen uses itself."""
        return {eff for _b, eff in self._detail_bindings("FROZEN_SCOPE")}

    def _settle_frozen_scope(self, mapping: dict, pairs: list) -> None:
        """The same rule against the frozen agent details (``FROZEN_SCOPE``): a
        saved shortcut there on Review frozen's key wins it, and the review
        takes the freed key only when it is free everywhere, else it is unbound
        with the notice.

        One case stays where the item details put it: a saved ``close: v`` there
        moved the review to `escape`, which is Back on an agent's details. The
        key then works on the item details only, so say how to review here."""
        bindings = self._detail_bindings("FROZEN_SCOPE")
        frozen_keys = {eff for _b, eff in bindings}
        for d, e in pairs:
            if d.action not in DETAIL_ONLY_ACTIONS | {frozen.DROP}:
                continue
            current = self._displaced.get(d.action, e.key)
            if not current or current not in frozen_keys:
                continue
            own_remap = d.action not in self._displaced and d.key != e.key
            winner = next((b for b, eff in bindings if eff == current and eff != b.key),
                          None)
            if winner is None or own_remap:
                self._displaced_notices.append(
                    f"{d.description}: {current} has another use on a frozen agent's "
                    "details. " + ("Use it on the Frozen tab, or bind another key with ?."
                                   if d.action == frozen.DROP else
                                   "Press Enter on its Next row there, or type >a in the "
                                   "sitrep agent."))
                continue
            live = [b for b in mapping.get(current, []) if b.action == d.action]
            rest = [b for b in mapping.get(current, []) if b.action != d.action]
            if rest:
                mapping[current] = rest
            else:
                mapping.pop(current, None)
            target = winner.key
            if (target not in mapping and d.action not in UNMOVABLE_ACTIONS
                    and target not in frozen_keys | self._detail_keys()):
                mapping[target] = [dataclasses.replace(live[0] if live else e, key=target)]
                self._displaced[d.action] = target
                continue
            self._displaced[d.action] = ""
            self._unbound_notice(dataclasses.replace(d, key=current), winner, target)

    def _unbound_notice(self, d, winner, target: str) -> None:
        req = reqs.REQUESTS_BY_ACTION.get(d.action)
        if req is not None:
            code = req.bare or req.template.split()[0]
            self._displaced_notices.append(
                f"{d.description}: its key {d.key} is taken by your saved "
                f"shortcut for {winner.description or winner.action}"
                f", and {target} is in use too. Type {code} in the sitrep agent, "
                "or bind it with ?.")
        else:
            self._displaced_notices.append(
                f"{d.description}: its key {d.key} is taken by your saved shortcut for "
                f"{winner.description or winner.action}. Bind it with ?.")

    def _settle_detail_scope(self, mapping: dict, pairs: list) -> None:
        """A saved Item details shortcut wins its key over a ``DETAIL_ONLY_ACTIONS``
        binding (t2416_3). Those act only on an item's details, where the
        details screen's own bindings fire first, and the shortcut editor
        blocks a collision only within one scope -- so a saved
        ``sitrep_tui.detail`` shortcut on `v` would silently shadow Review
        frozen. The rule is the app/shared one: the action leaves the key and
        takes the winning binding's default key when that key is free in the
        app's live map AND among the details' effective keys, else it is
        unbound with a startup notice. What now / Pick advice never come here:
        they act on the main list too, so a details-only shortcut must not
        move them. The host names the details scope as ``DETAIL_SCOPE``
        (``(scope, bindings)``); without it this is a no-op. (The app/shared
        step already keeps a details-only action off every details key,
        unchanged defaults included, so only a REMAPPED details binding can
        hold its key here.)"""
        detail = self._detail_bindings()
        if not detail:
            return
        detail_keys = {eff for _b, eff in detail}
        for d, e in pairs:
            if d.action not in DETAIL_ONLY_ACTIONS:
                continue
            if d.action not in self._displaced and d.key != e.key:
                continue                  # the user's own remap: never displaced
            current = self._displaced.get(d.action, e.key)
            if not current:
                continue                  # already unbound by the app/shared step
            winner = next((b for b, eff in detail if eff == current and eff != b.key),
                          None)
            if winner is None:
                continue
            live = [b for b in mapping.get(current, []) if b.action == d.action]
            rest = [b for b in mapping.get(current, []) if b.action != d.action]
            if rest:
                mapping[current] = rest
            else:
                mapping.pop(current, None)
            target = winner.key
            if target not in mapping and target not in detail_keys:
                base = live[0] if live else e
                mapping[target] = [dataclasses.replace(base, key=target)]
                self._displaced[d.action] = target
                continue
            self._displaced[d.action] = ""
            self._unbound_notice(dataclasses.replace(d, key=current), winner, target)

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
        if action == "request_frozen_review":
            # The items whose details scan for frozen sources at all (t2350).
            return item.kind == "question" and not st.parse_priority_ref(item.ref)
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
        if not (self._is_main_screen(screen) or getattr(screen, "item_num", None) is not None
                or getattr(screen, "frozen_record_id", None) is not None):
            return
        if self.harvest_progress:
            self.notify(HARVEST_RUNNING, severity="warning")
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
            self._frozen_facts_moved()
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
            # Key first: the status row is one line, and its ellipsis must
            # never cut the recovery key.
            return f"press {self.key_for('respawn_agent')}: agent not running"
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

    def action_request_priorities(self) -> None:
        self._start_request("request_priorities")

    def action_request_directions(self) -> None:
        self._start_request("request_directions")

    def action_request_frozen_review(self) -> None:
        self._start_request("request_frozen_review")

    def _start_request(self, action: str) -> None:
        """Re-check everything the binding gate checked, then build and send."""
        req = reqs.REQUESTS_BY_ACTION[action]
        screen = self._top_screen()
        if action in (frozen.REVIEW, frozen.TRIAGE):
            in_view = self._frozen_context()
            if in_view is not None:
                self._start_frozen_request(action, *in_view)
                return
        if not (self._is_main_screen(screen) or getattr(screen, "item_num", None) is not None
                or getattr(screen, "direction_slug", None) is not None):
            return
        if not self._request_ok_now():
            return
        if action in reqs.DIRECTION_REQUESTS:
            self._start_direction_request(req, screen)
            return
        if action in reqs.FROZEN_REQUESTS:
            self._start_frozen_review(req, screen)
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
            self.notify(REQUEST_RUNNING, severity="warning", markup=False)
            return False
        return True

    def _send_request(self, req: "reqs.AgentRequest", item, text: str,
                      direction: "str | None" = None, precheck=None,
                      on_stale=None, record: str = "", enter_check=None) -> None:
        """Build ``req``'s line and deliver it. ``precheck`` (an async callable,
        t2335_5) goes to the delivery, which awaits it as its last step before
        the paste; ``enter_check`` (t2416_3) likewise before every Enter;
        ``on_stale`` (async) runs when either refused."""
        if not self._request_ok_now():
            return
        line = reqs.build_request(req, item, self.store, text, direction=direction,
                                  record=record)
        if not line:
            what = (item.cid if item is not None
                    else (f"record {record}" if record else (direction or "this store")))
            self.notify(f"{req.label}: no request can be built for {what}",
                        severity="warning", markup=False)
            return
        self._request_inflight = True
        self.refresh_bindings()
        self.run_worker(self._deliver_flow(req, line, precheck, on_stale, enter_check),
                        group="sitrep-request", exit_on_error=False)

    async def _deliver_flow(self, req: "reqs.AgentRequest", line: str,
                            precheck=None, on_stale=None, enter_check=None) -> None:
        try:
            if precheck is None and enter_check is None:
                result = await self._deliver(line)
            elif enter_check is None:
                result = await self._deliver(line, precheck=precheck)
            else:
                result = await self._deliver(line, precheck=precheck,
                                             enter_check=enter_check)
        except Exception as e:  # noqa: BLE001 - reported, never a crash or a "sent"
            result = delivery.DeliveryResult(delivery.UNKNOWN, f"error: {e}", line)
        finally:
            self._request_inflight = False
            self.refresh_bindings()
        if on_stale is not None and is_stale_result(result):
            # Before the result panel: the refresh replaces the details only
            # while they are the active screen.
            try:
                await on_stale()
            except Exception as e:  # noqa: BLE001 - the refusal is still reported
                self.log.error(f"sitrep tui: refresh after a stale request failed: {e}")
        # Asked, not done: only a fresh check may change what a frozen view says.
        rechecking = self._frozen_facts_moved()
        self.report_request(req, result, note=(
            " — re-checking" if rechecking and result.submitted
            and req.action in FROZEN_VIEW_ACTIONS else ""))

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

    # -- the frozen-source review (t2416_3) -----------------------------------------
    #
    # `v` on an item's details types `>a <record id>` for one frozen source the
    # details show; with several, the user picks one first. The screen's Frozen
    # lines are what the user CHOSE FROM, never proof: while a modal covers the
    # details, scans update only the active screen, and a resume clears the
    # lines until a fresh scan lands. The one authority is the delivery's
    # precheck -- a fresh store read (the item's rev as the details show it)
    # and a fresh one-record frozen scan (the record at the chosen instance),
    # right before the paste.

    def _start_frozen_review(self, req: "reqs.AgentRequest", screen) -> None:
        if self._frozen_verify is None or getattr(screen, "item_num", None) is None:
            return
        item = self._resolve_action_item(req.action)
        if item is None:
            return
        sources = tuple(getattr(screen, "frozen_sources", ()))
        if not sources:
            self.notify(f"{item.cid}: no frozen source agent is shown — nothing sent",
                        severity="warning", markup=False)
            return
        num, seen_rev = item.num, screen.item_rev
        if len(sources) == 1:
            self._send_frozen_review(req, screen, num, seen_rev, sources[0])
            return

        def on_result(src) -> None:
            if src is not None:
                self._send_frozen_review(req, screen, num, seen_rev, src)

        self.push_screen(FrozenSourceDialog(item.cid, sources), on_result)

    def _send_frozen_review(self, req: "reqs.AgentRequest", screen, num: int,
                            seen_rev: int, src) -> None:
        """Fast checks against the polled store, then the guarded send. The
        source itself is proved only by the precheck."""
        who = src.window or src.record_id
        if self.screen is not screen:
            self.notify(f"{who}: the details it was chosen on are closed — not sent",
                        severity="warning", markup=False)
            return
        cur = (self.store.items.get(num)
               if self.store is not None and not self.todo_error else None)
        if cur is None or cur.rev != seen_rev or not self._item_action_ok(req.action, cur):
            self.notify(f"c{num} changed while the agent was being chosen — not sent",
                        severity="warning", markup=False)
            return
        rid, instance = src.record_id, src.state.instance

        async def precheck() -> str:
            return await self._frozen_review_precheck(num, seen_rev, rid, instance)

        async def on_stale() -> None:
            await self._after_frozen_refusal(screen, num, seen_rev)

        # The same fresh proof before the paste AND before every Enter: a
        # source dropped or re-frozen after the paste is never submitted.
        self._send_request(req, None, "", record=rid, precheck=precheck,
                           on_stale=on_stale, enter_check=precheck)

    async def _frozen_review_precheck(self, num: int, seen_rev: int, record_id: str,
                                      instance) -> str:
        """The delivery's check before the paste and before every Enter
        (``precheck`` and ``enter_check``): ``""`` when item ``num``
        still has the rev the details showed AND ``record_id`` is still its
        frozen source at ``instance``, else the reason. Both are FRESH reads
        (never the polled store, never the scanner's map); the snapshot is
        never applied, as in ``_direction_precheck``."""
        snap = await asyncio.to_thread(model.load_snapshot, self.store_dir)
        if snap is None or snap.store is None or snap.todo_error:
            err = (snap.todo_error if snap is not None else "") or "no store"
            return f"store_unreadable:{err}"
        cur = snap.store.items.get(num)
        if cur is None:
            return "item_gone"
        if cur.rev != seen_rev:
            return f"item_rev_moved:{seen_rev}->{cur.rev}"
        if cur.kind != "question":
            return "item_kind_changed"
        verify = self._frozen_verify
        if verify is None:
            return "no_verifier"
        reason = await asyncio.to_thread(verify, self.store_dir, num, record_id, instance)
        return str(reason or "")

    async def _after_frozen_refusal(self, screen, num: int, seen_rev: int) -> None:
        """A `v` was refused as stale: reload through the one ordered path, then
        refresh the details the request came from (only while they are the
        active screen) -- closed when the item is gone, reopened when its rev
        moved, else the Frozen lines withheld until a fresh scan lands."""
        await self._reload_now()
        if self.screen is not screen:
            return
        cur = (self.store.items.get(num)
               if self.store is not None and not self.todo_error else None)
        if cur is None:
            await self._close_details(screen)
        elif cur.rev != seen_rev:
            await self._replace_details(screen, num)
        else:
            screen.set_frozen_sources(())
            screen.frozen_min_seq = self.request_frozen_sources()

    # -- the frozen agent in view -----------------------------------------------------
    #
    # The Frozen tab's selected row and an agent's details. What they show comes
    # from one scan of every agent's status; what a key does is decided from the
    # status AS DRAWN and proved again, by a fresh status of that one agent,
    # right before the paste and before every Enter.

    def frozen_fresh(self) -> bool:
        """Did the statuses shown come from a scan started since the frozen view
        in front of the user was last activated?"""
        return self._agents is not None and self._agents_seq >= self._agents_min_seq

    def frozen_availability(self, action: str, status, row_id: str) -> tuple:
        """``(suffix, message)`` for the first reason ``action`` cannot run on
        the agent ``status`` from ``row_id`` now, or ``("", "")``. The one
        answer behind the footer label, the row and the key press; each caller
        passes its own agent and row, so one never speaks for another."""
        if action == frozen.REFRESH:
            # Local scripts: neither the sitrep agent nor a check matters.
            return ("running", HARVEST_RUNNING) if self.harvest_progress else ("", "")
        if action == frozen.DROP:
            # Local too, but it deletes: only on facts checked just now.
            if self._dropping:
                return "dropping", "A frozen agent is already being dropped"
            if not self.frozen_fresh():
                return "checking", "This agent is being checked again — try once that is done"
            suffix, why = frozen.drop_refusal(status)
            if suffix == "harvest first":
                why += f" with {self.key_for(frozen.REFRESH)}"
            return suffix, why
        if not self.request_available():
            if self._deliver is None:
                why = "This TUI is not in tmux, so it cannot type into the sitrep agent"
            else:
                why = "The sitrep agent is not running"
                if self.agent_state == "absent":
                    back = "" if self._is_main_screen(self._top_screen()) else "go back and "
                    why += f" — {back}press {self.key_for('respawn_agent')} to start it"
            return "offline", why
        if self._request_inflight:
            return "busy", REQUEST_RUNNING
        if not self.frozen_fresh():
            return "checking", "This agent is being checked again — try once that is done"
        why = (frozen.review_refusal(status) if action == frozen.REVIEW
               else frozen.triage_refusal(status, row_id))
        return ("n/a", why) if why else ("", "")

    def frozen_next_availability(self, status) -> tuple:
        """``frozen_availability`` of the recommended action. While a check is
        due, what it recommends is itself in doubt."""
        if status is None or not self.frozen_fresh():
            return "checking", "This agent is being checked again — try once that is done"
        action = frozen.NEXT_ACTIONS.get(status.next.code)
        return self.frozen_availability(action, status, frozen.NEXT_ROW) if action else ("", "")

    def start_frozen_next(self, status) -> None:
        """Enter on an agent's Next row."""
        suffix, why = self.frozen_next_availability(status)
        if suffix:
            self.notify(why, severity="warning", markup=False)
            return
        code = status.next.code
        action = frozen.NEXT_ACTIONS.get(code)
        if action == frozen.REFRESH:
            self.action_harvest_refresh()
        elif action == frozen.DROP:
            self._start_drop(status)
        elif action:
            self._start_frozen_request(action, status, frozen.NEXT_ROW)
        elif code in frozen.OPENS_ITEM:
            self.open_item(int(status.next.target[1:]))
        else:
            self.notify(f"{status.next.label}: {status.next.reason}", markup=False)

    def _start_frozen_request(self, action: str, status, row_id: str) -> None:
        """`v` / `t` for the agent ``status`` (as drawn) from ``row_id``."""
        suffix, why = self.frozen_availability(action, status, row_id)
        if suffix:
            self.notify(why, severity="warning", markup=False)
            return
        rid, instance = status.record.id, status.record.instance
        item = pair = None
        if action == frozen.TRIAGE:
            pair = frozen.triage_target(status, row_id)
            cid, rev = pair
            if self.store is not None and not self.todo_error:
                item = self.store.items.get(int(cid[1:]))
            if item is None or item.rev != rev:
                self.notify(f"{cid} changed since this agent was checked — nothing sent; "
                            "checking again", severity="warning", markup=False)
                self.run_worker(self._after_stale_frozen_request(),
                                group="sitrep-frozen-refresh", exit_on_error=False)
                return
        source = self._frozen_status

        async def check() -> str:
            fresh = await asyncio.to_thread(source.fresh, rid, self.root, self.store_dir)
            return frozen.changed_since(fresh, instance, pair)

        self._send_request(reqs.REQUESTS_BY_ACTION[action], item, "", record=rid,
                           precheck=check, on_stale=self._after_stale_frozen_request,
                           enter_check=check)

    def action_drop_frozen(self) -> None:
        in_view = self._frozen_context()
        if in_view is not None:
            self._start_drop(in_view[0])

    def drop_key(self) -> str:
        """The key that drops the agent in view, "" when a saved shortcut has it."""
        key = self.key_for(frozen.DROP)
        return "" if key in self._frozen_screen_keys() else key

    def _start_drop(self, status) -> None:
        """Ask, then drop the agent ``status`` (as drawn)."""
        suffix, why = self.frozen_availability(frozen.DROP, status, frozen.NEXT_ROW)
        if suffix:
            self.notify(why, severity="warning", markup=False)
            return
        self.run_worker(self._drop_flow(status), group="sitrep-drop", exit_on_error=False)

    async def _drop_flow(self, status) -> None:
        """The dialog, a fresh look, then ``ait frozen drop``, bound to the
        freeze and the bytes the dialog was about: the drop proves both again
        under the record's lease, where nothing can change them, before it
        harvests, and deletes last. The look here is only the cheap early no."""
        rid = status.record.id
        name = status.record.window or rid
        if not await self.push_screen_wait(ConfirmDialog(
                "Drop this frozen agent?",
                frozen.drop_question(status, self.frozen_task_text(rid)), confirm="Drop")):
            return
        if self._dropping:
            self.notify("A frozen agent is already being dropped", severity="warning")
            return
        self._dropping = rid
        self.refresh_bindings()
        rc, out = 1, ""
        try:
            fresh = await asyncio.to_thread(self._frozen_status.fresh, rid, self.root,
                                            self.store_dir)
            if frozen.drop_facts(fresh) != frozen.drop_facts(status):
                self.notify(f"{name} changed since the dialog opened — not dropped; "
                            "look again", severity="warning", markup=False)
                return
            self.notify(f"Dropping {name}…", markup=False)
            rc, out = await self._runner(
                [FROZEN_SH, "drop", rid, "--expect-instance", status.record.instance,
                 "--expect-digest", status.record.digest], DROP_TIMEOUT)
        finally:
            self._dropping = ""
            self._kick_agent_count()
            self._frozen_facts_moved()
            self.refresh_bindings()
        line = _last_line(out, "DROPPED", "DROP_REFUSED", "DROP_FAILED", "DROP_ABORTED")
        if line == f"DROPPED:{rid}":
            top = self._top_screen()
            if getattr(top, "frozen_record_id", None) == rid:
                top.dismiss()
            self.notify(f"{name} dropped", markup=False)
            return
        # Every other line keeps the record; no line (a timeout) proves nothing.
        self.push_screen(ResultDialog(
            "Drop frozen agent",
            [f"{name} was not dropped: {frozen.drop_failure(line)}." if line else
             f"The drop of {name} did not report a result; the list shows what is left."],
            [line] if line else [x for x in out.splitlines()[-5:] if x] or [f"exit {rc}"],
            failed=True))

    async def _after_stale_frozen_request(self) -> None:
        await self._reload_now()
        self._frozen_facts_moved()

    def _frozen_facts_moved(self) -> bool:
        """Something may have changed an agent: what a frozen view shows counts
        as old until a scan started from now on lands. False when none is in
        front of the user (its next activation asks anyway)."""
        if self._frozen_status is None or not self._frozen_view_active():
            return False
        self._agents_min_seq = self._agent_scan_seq + 1
        self._kick_agent_scan()
        self._draw_frozen_view()
        self.refresh_bindings()
        return True

    def _kick_agent_scan(self) -> None:
        """Start a status scan, or mark one due when one is in flight."""
        if self._frozen_status is None:
            return
        if self._agent_scan_busy:
            self._agent_scan_dirty = True
            return
        self._agent_scan_busy = True
        self._agent_scan_dirty = False
        self._agent_scan_seq += 1
        self._agent_scan_worker(self._agent_scan_seq)

    def _agent_scan_tick(self) -> None:
        if self._frozen_view_active():
            self._kick_agent_scan()

    @work(thread=True, group="sitrep-frozen-status", exit_on_error=False)
    def _agent_scan_worker(self, seq: int) -> None:
        try:
            result = self._frozen_status.scan(self.root)
        except Exception as e:  # noqa: BLE001 - shown as a problem, never as "none"
            result = frozen.ScanResult({}, f"error:{type(e).__name__}")
        self.call_from_thread(self._on_agents_scanned, seq, result)

    def _on_agents_scanned(self, seq: int, result: "frozen.ScanResult") -> None:
        self._agent_scan_busy = False
        # A result from before the last activation is dropped, and so is one
        # that lands with no frozen view in front: neither may be drawn later.
        if seq >= self._agents_min_seq and self._frozen_view_active():
            self._agents = dict(result.statuses)
            self._agents_problem = result.problem
            self._agent_tasks = dict(result.tasks)
            self._agents_seq = seq
            self._agent_count_ok = not result.problem
            if not result.problem:
                self._agent_count = len(self._agents)
            self._draw_frozen_view()
            self._render_tabs()
            self.refresh_bindings()
        if self._agent_scan_dirty and self._frozen_view_active():
            self._kick_agent_scan()

    def _kick_agent_count(self) -> None:
        if self._frozen_status is None or self._agent_count_busy:
            return
        self._agent_count_busy = True
        self._agent_count_worker()

    @work(thread=True, group="sitrep-frozen-count", exit_on_error=False)
    def _agent_count_worker(self) -> None:
        try:
            n = self._frozen_status.count(self.root)
        except Exception:  # noqa: BLE001 - "could not be read", never "none"
            n = None
        self.call_from_thread(self._on_agents_counted, n)

    def _on_agents_counted(self, n: "int | None") -> None:
        self._agent_count_busy = False
        new = (self._agent_count if n is None else n, n is not None)
        if new != (self._agent_count, self._agent_count_ok):
            self._agent_count, self._agent_count_ok = new
            if self._top_screen() is not None:
                self._render_tabs()

    def report_request(self, req: "reqs.AgentRequest", result: "delivery.DeliveryResult",
                       note: str = "") -> None:
        """Toast every outcome; anything but ``submitted`` also opens the result
        panel, so a request left waiting or refused is never missed."""
        if result.submitted:
            severity = "information"
        elif result.code == delivery.UNKNOWN:
            severity = "error"
        else:
            severity = "warning"
        self.notify(f"{result.message()}: {result.request}{note}", severity=severity,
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
