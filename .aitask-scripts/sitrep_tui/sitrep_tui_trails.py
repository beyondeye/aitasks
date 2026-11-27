"""sitrep_tui_trails.py - which implementation trails a sitrep task item's task
is in, and the picker that chooses one (t2211_10).

The membership derivation lives in ``lib/trail_membership.py`` (t2335_4), shared
with the ``aitask_trail_gather.sh membership`` verb the sitrep skill reads, so
the TUI and the agent classify a task the same way: ``in`` some trails,
``none`` after a complete scan, or ``unknown`` (never "in no trail") when the
export failed or was partial. Its names are re-exported here; this module adds
the rescan interval and the picker.

Trail text (names, handles) is untrusted: it reaches the screen as ``Text``.
"""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container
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

    def __init__(self, task_id: str, trails) -> None:
        super().__init__()
        self.task_id = task_id
        self.trails = tuple(trails)

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(Content(f"Show t{self.task_id} in which trail?"),
                         classes="dlg-title")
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
