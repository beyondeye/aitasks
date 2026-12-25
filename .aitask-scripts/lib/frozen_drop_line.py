"""frozen_drop_line.py - the processing line of a frozen agent's drop dialogs.

:class:`ProcessingLine` is one self-contained widget: a dialog places it and
does nothing else. It opens as ``Processing: checking…``, derives the agent's
status off the UI thread and fills itself in with the words of
lib/frozen_processing.py: the drop fact, the processing fact, the next step.

ADVISORY. The dialog's buttons, the harvest and the guarded drop never wait for
this line and never read it.

WHAT MAY BE SHOWN. The status is derived for the record as it was when the
dialog opened. When the result is delivered, the registry is read once more on
the event loop, and :func:`frozen_processing.publish_reason` decides: another
freeze, a held lease or a vanished record is shown as unknown, never as the old
verdict. No `await` separates that check from the update.

STRICT READS. The registry is read with ``read_drop_record_strict``: the TUI
reader turns an unreadable, missing or blank store into an empty one, which
would read as "this agent is no longer frozen".

DISMISSAL. The worker belongs to the widget, so closing the dialog cancels it
and a late result has nowhere to go.

``frozen_processing`` is imported inside the worker, never here: the
`ait frozenagent` stand-in imports this module and must start fast.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import sys

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import agent_sessions  # noqa: E402
from textual.content import Content  # noqa: E402
from textual.widgets import Static  # noqa: E402

#: Bounds one derivation. The abandoned thread only reads.
PROCESSING_LINE_TIMEOUT = 5.0

CHECKING_TEXT = "Processing: checking…"
#: Only for a failure to import the module that owns the wording.
_FAILED_TEXT = "Processing: unknown — the check failed"


def _load_fp():
    return importlib.import_module("frozen_processing")


class ProcessingLine(Static):
    """See the module doc.

    ``expect_frozen_at``: the freeze stamp the dialog already shows; a record
    with another one is reported as changed. ``badge``: the caller's snapshot
    badge as plain text. It is an older verdict than this line's, so it is shown
    only beside a fresh "eligible" with nothing unknown.
    """

    DEFAULT_CSS = """
    ProcessingLine { height: auto; }
    """

    def __init__(self, record_id: str, *, expect_frozen_at: str = "",
                 badge: str = "", id: "str | None" = None,
                 classes: "str | None" = None) -> None:
        super().__init__(Content(CHECKING_TEXT), id=id, classes=classes)
        self._record_id = record_id
        self._expect_frozen_at = expect_frozen_at
        self._badge = badge

    def on_mount(self) -> None:
        status, rec = "ok", None
        if self._record_id:
            status, rec = agent_sessions.read_drop_record_strict(self._record_id)
        self.run_worker(self._fill(status, rec), name="processing_line",
                        exit_on_error=False)

    def _open_reason(self, status: str, rec) -> str:
        """Why there is nothing to derive, or ``""``."""
        if not self._record_id:
            return "no_record_id"
        if status != "ok":
            return "registry_unreadable"
        if rec is None:
            return "record_gone"
        if self._expect_frozen_at and rec.frozen_at != self._expect_frozen_at:
            return "instance_changed"
        return ""

    async def _fill(self, status: str, rec) -> None:
        try:
            fp = await asyncio.to_thread(_load_fp)
        except Exception:  # noqa: BLE001 - advisory display, never fatal
            self._show(_FAILED_TEXT)
            return
        got, reason = None, self._open_reason(status, rec)
        if not reason:
            try:
                got = await asyncio.wait_for(
                    asyncio.to_thread(fp.status_for, rec),
                    timeout=PROCESSING_LINE_TIMEOUT)
            except asyncio.TimeoutError:
                reason = "timeout"
            except Exception:  # noqa: BLE001 - advisory display, never fatal
                reason = "error"
        # Everything from here to the update runs without an `await`.
        try:
            self._show(self._lines(fp, rec, got, reason))
        except Exception:  # noqa: BLE001 - advisory display, never fatal
            self._show(_FAILED_TEXT)

    def _lines(self, fp, rec, got, reason: str) -> str:
        if got is not None:
            status, now = agent_sessions.read_drop_record_strict(self._record_id)
            reason = ("registry_unreadable" if status != "ok"
                      else fp.publish_reason(rec, got, now))
        if reason:
            return ("Processing: unknown — "
                    + fp.reason_text(reason, self._record_id))
        lines = fp.drop_confirm_lines(got)
        if (self._badge and got.drop.value == fp.ELIGIBLE
                and not got.has_unknown):
            lines.append(f"Badge: {self._badge}")
        return "\n".join(lines)

    def _show(self, text: str) -> None:
        if self.is_attached:
            # Plain text: a reason or an item can hold markup characters.
            self.update(Content(text))
