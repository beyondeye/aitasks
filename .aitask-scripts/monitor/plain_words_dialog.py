"""The followed task's saved plain-words description, for minimonitor's `w`.

The store (``lib/plain_words_store.py``, contract
``aidocs/framework/plain_words_store.md``) decides whether an entry is still
current; this module reads one entry off the UI thread and shows it. The text
is agent-written, so everything here renders as plain ``Content``, never markup.
"""

from __future__ import annotations

from typing import NamedTuple

import plain_words_store
from guarded_dismiss import GuardedModalScreen
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, VerticalScroll
from textual.content import Content
from textual.widgets import Static

from monitor.minimonitor_keys import key_display


class PlainWordsLookup(NamedTuple):
    """``display`` is ``None`` when nothing is saved; ``active`` is False when
    the project has no active task with that id (archived or deleted);
    ``error`` says why the task itself could not be looked up, else ``None``."""

    display: "plain_words_store.Display | None"
    active: bool
    error: str | None = None


def lookup_plain_words(root, task_id: str, shadow_key: str) -> PlainWordsLookup:
    """Read one entry. Blocking file I/O: call it off the UI thread. Never raises.

    Archival prunes the entry while the agent's window often stays open, and a
    failed prune can leave one behind, so the caller must be able to tell "not
    written yet" from "no longer kept". Only a definite ``missing`` counts as
    inactive: a lookup that failed is not evidence the task is gone. Its reason
    is returned, because an absent record reads as absent before the task file
    is ever looked at, and "write one" is wrong advice for a task that cannot be
    read.
    """
    display = plain_words_store.display_entry(
        plain_words_store.read_entry(root, task_id), shadow_key=shadow_key)
    try:
        state, detail = plain_words_store.find_task(str(root), task_id)
    except Exception as exc:  # noqa: BLE001 - a failed lookup is not an absence
        state, detail = "error", str(exc) or type(exc).__name__
    return PlainWordsLookup(
        display, state != "missing",
        (detail or "the task could not be looked up") if state == "error" else None)


class PlainWordsDialog(GuardedModalScreen):
    """One saved description: the state mark, then the text, scrollable.

    Laid out like ``KeyHelpModal`` for the companion pane: full height, a
    scrolling body and a footer that stays visible down to 24 columns. The mark
    scrolls with the text so a long one cannot starve it. ``close_keys`` carries
    the App's ACTIVE key for this dialog: Textual stops the binding chain at a
    modal, so the App's own binding never fires while it is open.
    """

    DEFAULT_CSS = """
    PlainWordsDialog {
        align: center middle;
    }
    PlainWordsDialog #plain-words-dialog {
        width: 100%;
        max-width: 80;
        height: 100%;
        border: round $accent;
        background: $surface;
        padding: 0 1;
    }
    PlainWordsDialog #plain-words-title {
        width: 100%;
        height: auto;
        text-style: bold;
        margin-bottom: 1;
    }
    PlainWordsDialog #plain-words-scroll {
        height: 1fr;
    }
    PlainWordsDialog #plain-words-mark {
        width: 100%;
        color: $warning;
        margin-bottom: 1;
    }
    PlainWordsDialog #plain-words-text {
        width: 100%;
    }
    PlainWordsDialog #plain-words-footer {
        width: 100%;
        height: auto;
        color: $text-muted;
    }
    """

    BINDINGS = [
        Binding("escape", "close", "Close", show=False),
        Binding("q", "close", "Close", show=False),
    ]

    def __init__(self, task_id: str, display: "plain_words_store.Display",
                 close_keys: tuple[str, ...] = ()):
        super().__init__()
        self._task_id = task_id
        self._display_entry = display
        self._close_keys = tuple(k for k in close_keys if k)

    def compose(self) -> ComposeResult:
        shown = self._display_entry
        title = f"t{self._task_id} in plain words"
        if shown.mark:
            title += f" — {shown.label}"
        close = "/".join(["Esc", *(key_display(k) for k in self._close_keys)])
        with Container(id="plain-words-dialog"):
            yield Static(Content(title), id="plain-words-title")
            with VerticalScroll(id="plain-words-scroll"):
                if shown.mark:
                    yield Static(Content(shown.mark), id="plain-words-mark")
                if shown.text:
                    yield Static(Content(shown.text), id="plain-words-text")
            yield Static(Content(f"↑/↓ scroll  {close} close"),
                         id="plain-words-footer")

    def on_mount(self) -> None:
        self.query_one("#plain-words-scroll", VerticalScroll).focus()

    def on_key(self, event) -> None:
        if event.key in self._close_keys:
            event.stop()
            event.prevent_default()
            self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)
