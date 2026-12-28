"""File overlaps of the followed task in detail, for minimonitor's `O`.

The scan and its rules belong to ``lib/claims_overlap.py``: this module puts one
answer of ``MonitorClient.overlap_detail`` into words. It reads nothing itself.
Paths, task ids and reasons come from other tasks' plans, so everything renders
as plain ``Content``, never markup.

Advisory: no wording here may say that a file is safe to edit
(``aidocs/framework/file_claims.md``).
"""

from __future__ import annotations

import os
import time

from guarded_dismiss import GuardedModalScreen
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, VerticalScroll
from textual.content import Content
from textual.widgets import Static

import workflow_phase
from monitor.minimonitor_keys import key_display

_HEAD, _NOTE = "bold", "dim"

#: Why a task's state is unknown, by the part of the reason before its first
#: ``:``. Source: ``file_claims.compute_verdicts`` / ``read_claim`` and
#: ``claims_overlap.detail``. A reason that is not listed is shown as it is.
#: Most reasons have more than one cause. A text says only what holds for all of
#: them: `approval_unverified` is a plan that was never approved, or one changed
#: in more than its checkboxes and the closing sections at its end,
#: `section_changed` also a changed blank line, `peer_unapproved` also a peer
#: with one unapproved extra file, and `proposed_overlap` also two approved lists
#: when one task may have stopped.
_UNREADABLE_LIST = (
    "The file list in this task's plan is not written in the expected form.")
_REASONS = {
    "own_no_declaration": "This task has not declared the files it will change.",
    "own_absent": "No file list from this task's plan is recorded.",
    "own_approval_unverified":
        "No recorded approval covers this task's plan as it is now, so its file "
        "list does not count as approved.",
    "own_section_changed":
        "The \"Files to change\" section of this task's plan changed after its "
        "files were declared.",
    "own_plan_missing": "This task's plan file is missing.",
    "own_runtime_proposed":
        "This task declared a file during its work that its approved list does "
        "not cover.",
    "own_unresolved":
        "The file list in this task's plan names a file that is not in the "
        "repository and is not marked (new).",
    "own_two_sections": _UNREADABLE_LIST,
    "own_empty_section": _UNREADABLE_LIST,
    "own_none_with_entries": _UNREADABLE_LIST,
    "own_none_twice": _UNREADABLE_LIST,
    "own_bullet_without_path": _UNREADABLE_LIST,
    "own_bad_path": _UNREADABLE_LIST,
    "peer_unapproved":
        "At least one other running task has no fully approved file list.",
    "proposed_overlap":
        "Files are shared with another task, but the overlap is not confirmed: "
        "they are not approved in both lists, or one of the tasks may have "
        "stopped.",
    "not_listed": "The scan does not list this task as running.",
    "scan_degraded": "The scan could not read which tasks are running.",
    "scan_expired": "The scan could not be refreshed.",
    "scan_malformed": "The scan's output could not be read.",
    "contradictory_overlap":
        "The scan reports an overlap but names no shared file.",
}

_CLEAR_NOTE = (
    "No approved list of another running task names a file of this task's list. "
    "That is what the plans say, not what has been edited, and it does not mean "
    "that a file is safe to edit.")


def reason_text(reason: str) -> str:
    """A verdict's reason in plain words, or the raw reason when it is new.

    A reason can join two with ``;``. The first is the one to act on.
    """
    first = reason.partition(";")[0].partition(":")[0]
    return _REASONS.get(first, f"Reason: {reason}")


def _task_list(ids: str) -> str:
    return ", ".join(f"t{tid}" for tid in ids.split(",") if tid)


def _files(count: int) -> str:
    return "1 shared file" if count == 1 else f"{count} shared files"


def _peer_lines(peer: dict, open_here) -> list:
    """One peer: who it is, how many files, and the files."""
    phase = peer["phase"]
    who = [f"t{peer['task']}", "phase unknown" if phase in ("", workflow_phase.UNKNOWN_PHASE)
           else phase]
    if peer["task"] in open_here:
        who.append("agent open here")
    paths, total = peer["paths"], peer["total"]
    omitted = total - len(paths)
    heading = (f"Partial list: {len(paths)} of {_files(total)}" if omitted > 0
               else _files(total))
    lines = [("", ""), (" · ".join(who), _HEAD), (heading, _NOTE)]
    lines += [(f"  {path}", "") for path in paths]
    if omitted > 0:
        lines.append((f"  {omitted} more not shown", _NOTE))
    return lines


def _content(lines) -> Content:
    return Content("\n").join(
        Content.styled(text, style) if style else Content(text)
        for text, style in lines)


def claims_body(status: str, detail: "dict | None", open_here, now: float) -> Content:
    """What one ``overlap_detail`` answer says.

    ``open_here``: the tasks with a running agent among the panes this
    minimonitor sees. Said when true; its absence says nothing, because another
    session or machine may run the task.
    """
    if status == "recording":
        return _content([("This is a recording. It holds the overlap marks, but "
                          "not their details.", "")])
    if status != "ok" or detail is None:
        return _content([
            ("Unknown", _HEAD),
            ("There is no current scan result, or the status server did not "
             "answer. Try again in a moment.", "")])
    verdict, reason = detail["verdict"], detail["reason"]
    approved = [p for p in detail["peers"] if p["state"] == "approved"]
    possible = [p for p in detail["peers"] if p["state"] != "approved"]
    if verdict == "overlap":
        others = "1 other running task" if len(approved) == 1 else (
            f"{len(approved)} other running tasks")
        lines = [(f"Overlap with {others}", _HEAD),
                 ("The approved file lists of these tasks name the same files.", "")]
    elif verdict == "clear":
        lines = [("No declared overlap", _HEAD), (_CLEAR_NOTE, "")]
    else:
        lines = [("Unknown", _HEAD), (reason_text(reason), "")]
    for peer in approved:
        lines += _peer_lines(peer, open_here)
    if possible:
        lines += [("", ""), ("Possible overlaps", _HEAD),
                  ("The files are not approved in both lists, or one of the "
                   "tasks may have stopped.", "")]
        for peer in possible:
            lines += _peer_lines(peer, open_here)
    kind, _, ids = reason.partition(":")
    if kind == "peer_unapproved" and ids:
        lines += [("", ""), ("Running tasks with no fully approved list", _HEAD),
                  (_task_list(ids), "")]
    generated = detail["generated"]
    stamp = time.strftime("%H:%M:%S", time.localtime(generated))
    lines += [("", ""), (f"Scan of {stamp}, {max(0, int(now - generated))} s ago", _NOTE)]
    return _content(lines)


def moved_body(shown_task: "str | None", shown_root: "str | None",
               task: "str | None", root: str) -> Content:
    """The followed agent is no longer the one that the pinned card describes."""
    def name(tid, project) -> str:
        return f"t{tid} of {project}" if tid else f"no task, in {project}"

    old = os.path.basename(shown_root or "") or "an unknown project"
    new = os.path.basename(os.path.realpath(root)) or root
    if old == new and shown_root != os.path.realpath(root):
        old, new = shown_root or old, root
    return _content([
        ("Unknown", _HEAD),
        (f"The pinned card shows {name(shown_task, old)}. The agent in this "
         f"window now has {name(task, new)}.", ""),
        ("The card keeps the name and title it was built with, so no overlap is "
         "listed for either. Restart this minimonitor to follow the agent's "
         "current task.", "")])


def changed_body() -> Content:
    """The followed agent changed while the request was waiting."""
    return _content([
        ("Unknown", _HEAD),
        ("The followed agent changed while its overlaps were being read. Its "
         "details are unknown. Try again in a moment.", "")])


class ClaimsDialog(GuardedModalScreen):
    """One scrollable text, laid out like ``PlainWordsDialog`` for the companion
    pane. ``close_keys`` carries the App's ACTIVE key for this dialog: a modal
    stops the binding chain, so the App's own binding never fires while it is
    open."""

    DEFAULT_CSS = """
    ClaimsDialog {
        align: center middle;
    }
    ClaimsDialog #claims-dialog {
        width: 100%;
        max-width: 80;
        height: 100%;
        border: round $accent;
        background: $surface;
        padding: 0 1;
    }
    ClaimsDialog #claims-title {
        width: 100%;
        height: auto;
        text-style: bold;
        margin-bottom: 1;
    }
    ClaimsDialog #claims-scroll {
        height: 1fr;
    }
    ClaimsDialog #claims-text {
        width: 100%;
    }
    ClaimsDialog #claims-footer {
        width: 100%;
        height: auto;
        color: $text-muted;
    }
    """

    BINDINGS = [
        Binding("escape", "close", "Close", show=False),
        Binding("q", "close", "Close", show=False),
    ]

    def __init__(self, title: str, body: Content, close_keys: tuple[str, ...] = ()):
        super().__init__()
        self._title_text = title
        self._body = body
        self._close_keys = tuple(k for k in close_keys if k)

    def compose(self) -> ComposeResult:
        close = "/".join(["Esc", *(key_display(k) for k in self._close_keys)])
        with Container(id="claims-dialog"):
            yield Static(Content(self._title_text), id="claims-title")
            with VerticalScroll(id="claims-scroll"):
                yield Static(self._body, id="claims-text")
            yield Static(Content(f"↑/↓ scroll  {close} close"), id="claims-footer")

    def on_mount(self) -> None:
        self.query_one("#claims-scroll", VerticalScroll).focus()

    def on_key(self, event) -> None:
        if event.key in self._close_keys:
            event.stop()
            event.prevent_default()
            self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)
