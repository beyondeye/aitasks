"""sitrep_tui_trails.py - which implementation trails a sitrep task item's task
is in, and the picker that chooses one (t2211_10).

The membership derivation lives in ``lib/trail_membership.py`` (t2335_4), shared
with the ``aitask_trail_gather.sh membership`` verb the sitrep skill reads, so
the TUI and the agent classify a task the same way: ``in`` some trails,
``none`` after a complete scan, or ``unknown`` (never "in no trail") when the
export failed or was partial. Its names are re-exported here; this module adds
the rescan interval and the picker, and the dialog a direction's trail jump asks
first when its highlight is limited (``DirectionTrailDialog``, t2335_5).

Trail text (names, handles) is untrusted: it reaches the screen as ``Text``.
"""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, VerticalScroll
from textual.content import Content
from textual.widgets import Button, OptionList, Static
from textual.widgets.option_list import Option

from guarded_dismiss import GuardedModalScreen
from sitrep_tui.sitrep_tui_widgets import SelectOnClickList
from trail_membership import (  # noqa: F401 - re-exported for the app and tests
    IN, LOOKING, NONE, OFF, UNKNOWN, TASK_TRAILS_LOOKING, TASK_TRAILS_OFF,
    Membership, TaskTrails, TrailRef, membership_from_export, scan_membership,
)

#: Seconds between background membership rescans (t2211_10). Measured on this
#: repository (18 trails): a warm export takes ~0.7 s, an uncached one ~3.6 s,
#: all of it in a thread worker.
TRAILS_RESCAN_INTERVAL = 60.0


# -- the picker ----------------------------------------------------------------

class TrailPickerDialog(GuardedModalScreen):
    """Choose which of a task's trails to show it in. Returns the handle, or
    None (Cancel / Esc). A click only selects a row; Enter opens it.

    Geometry as ``LabelFilterDialog``: docked buttons, the list fitted to the
    rows the screen leaves, the highlight kept in view after a resize."""

    DEFAULT_CSS = """
    TrailPickerDialog { align: center middle; }
    TrailPickerDialog > Container {
        width: 90%; max-width: 100; min-width: 24; height: auto; max-height: 100%;
        background: $surface; border: thick $accent; padding: 0 1;
    }
    TrailPickerDialog .dlg-title { text-style: bold; color: $accent; height: 1;
                                   text-wrap: nowrap; text-overflow: ellipsis; }
    TrailPickerDialog #tp-list { height: auto; margin: 0; }
    TrailPickerDialog .dlg-buttons { dock: bottom; height: 3; width: 100%;
                                     layout: horizontal; align: center middle; }
    TrailPickerDialog .dlg-buttons Button { width: auto; min-width: 10; margin: 0 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, task_id: str, trails, title: "str | None" = None) -> None:
        super().__init__()
        self.task_id = task_id
        self.trails = tuple(trails)
        #: The question; a direction's picker names the direction (t2335_5).
        self.title = title or f"Show t{task_id} in which trail?"

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(Content(self.title), classes="dlg-title")
            yield SelectOnClickList(
                *(Option(Text(t.label()), id=f"trail:{t.handle}") for t in self.trails),
                id="tp-list")
            with Container(classes="dlg-buttons"):
                yield Button("Cancel", variant="default", id="tp-cancel")

    def on_mount(self) -> None:
        self._fit_list()
        lst = self.query_one("#tp-list", OptionList)
        lst.highlighted = 0 if self.trails else None
        lst.focus()

    def on_resize(self, event) -> None:
        self._fit_list()

    def _fit_list(self) -> None:
        box = self.query_one(Container)
        chrome = box.styles.gutter.height
        for selector in (".dlg-title", ".dlg-buttons"):
            height = self.query_one(selector).styles.height
            chrome += int(height.value) if height is not None and height.is_cells else 1
        lst = self.query_one("#tp-list", OptionList)
        lst.styles.max_height = max(3, self.size.height - chrome)
        self.call_after_refresh(lst.scroll_to_highlight)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        _kind, _, handle = (event.option.id or "").partition(":")
        self.dismiss(handle or None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


# -- a direction's trail: what is known before the jump (t2335_5) -------------------

#: The bare case's fixed warning lines: never a direction name, ref or trail
#: name (those live in the elided title and the scrolling list), each at most
#: 24 cells so it fits unwrapped in a 30-column pane.
DIALOG_WARNING_BARE = ("No task to highlight.", "Old highlight stays;",
                       "h in trails clears it.")
#: Most skipped refs listed by name; the total is always stated.
DIALOG_REFS_SHOWN = 5
#: The bare case's longer explanation (optional reading, in the scroll area).
DIALOG_BARE_DETAIL = ("None of the open items of this direction has a task that "
                      "can be highlighted, so the trail opens without a new "
                      "highlight. If that trail's tab already shows a highlight, "
                      "it is from an earlier request and stays; Clear Highlight "
                      "(h) in ait trails removes it.")


def dialog_warning_partial(n: int) -> str:
    """The partial case's fixed warning line (``<N> refs not sendable.``)."""
    return f"{n} ref{'s' if n != 1 else ''} not sendable."


def dialog_warning(mode: str, skipped) -> tuple:
    """The fixed warning lines for a launch of ``mode`` (``bare`` / ``partial``)."""
    if mode == "bare":
        lines = list(DIALOG_WARNING_BARE)
        if skipped:
            lines.append(dialog_warning_partial(len(skipped)))
        return tuple(lines)
    return (dialog_warning_partial(len(skipped)),)


def dialog_ref_lines(skipped) -> list:
    """The skipped refs as listed: at most ``DIALOG_REFS_SHOWN``, then the rest
    counted, with the total."""
    skipped = list(skipped)
    lines = list(skipped[:DIALOG_REFS_SHOWN])
    rest = len(skipped) - len(lines)
    if rest > 0:
        lines.append(f"… and {rest} more ({len(skipped)} in all)")
    return lines


class DirectionTrailDialog(GuardedModalScreen):
    """Confirm a jump to a direction's trail when the highlight it sends is
    limited by something known BEFORE the jump: nothing to highlight (``bare``)
    or some refs the trails launcher cannot take (``partial``). After a jump to
    another tmux session nothing reaches this TUI's user, so this dialog is
    where that is said. Returns True for "Open trail", else False.

    Short-pane layout (``AskAgentDialog``'s rules): a one-line elided title,
    the fixed warning lines, a scrolling area that may shrink to nothing (the
    longer explanation and the skipped refs, bounded with a total), and the
    buttons docked at the bottom. ``mode`` and ``skipped`` are what it showed:
    the caller compares them with the recomputed launch on confirmation."""

    DEFAULT_CSS = """
    DirectionTrailDialog { align: center middle; }
    DirectionTrailDialog > Container {
        width: 90%; max-width: 90; min-width: 24; height: auto; max-height: 100%;
        background: $surface; border: thick $accent; padding: 0 1;
    }
    DirectionTrailDialog .dlg-title { text-style: bold; color: $accent; height: 1;
                                      text-wrap: nowrap; text-overflow: ellipsis; }
    DirectionTrailDialog #dt-notice { color: $warning; height: auto; }
    DirectionTrailDialog #dt-notice.hidden { display: none; }
    DirectionTrailDialog #dt-warning { color: $warning; height: auto; }
    DirectionTrailDialog #dt-more { height: 1fr; min-height: 0; }
    DirectionTrailDialog #dt-more-text { height: auto; }
    DirectionTrailDialog #dt-refs { height: auto; text-wrap: nowrap;
                                    text-overflow: ellipsis; }
    DirectionTrailDialog .dlg-buttons { dock: bottom; height: 3; width: 100%;
                                        layout: horizontal; align: center middle; }
    DirectionTrailDialog .dlg-buttons Button { width: auto; min-width: 10; margin: 0 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, title: str, mode: str, skipped, notice: str = "") -> None:
        super().__init__()
        self.title_text = title
        self.mode = mode
        self.skipped = tuple(skipped)
        self.notice = notice
        self.warning_lines = dialog_warning(mode, self.skipped)

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(Content(self.title_text), classes="dlg-title", id="dt-title")
            yield Static(Content(self.notice), id="dt-notice",
                         classes="" if self.notice else "hidden")
            yield Static(Content("\n".join(self.warning_lines)), id="dt-warning")
            with VerticalScroll(id="dt-more"):
                if self.mode == "bare":
                    yield Static(Content(DIALOG_BARE_DETAIL), id="dt-more-text")
                if self.skipped:
                    yield Static(Content("\n".join(
                        ["Cannot be highlighted (project name outside the trails "
                         "grammar):"] + dialog_ref_lines(self.skipped))), id="dt-refs")
            with Container(classes="dlg-buttons"):
                yield Button("Open trail", variant="primary", id="dt-open")
                yield Button("Cancel", variant="default", id="dt-cancel")

    def on_mount(self) -> None:
        self.query_one("#dt-cancel", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "dt-open")

    def action_cancel(self) -> None:
        self.dismiss(False)
