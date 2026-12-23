"""sitrep_tui_frozen.py - the Frozen tab's data and wording (no Textual).

The statuses come from ``lib/frozen_processing.py`` ("fp"), which owns what each
one means and how it is worded; this module arranges them for the Frozen tab and
an agent's details. ``StatusSource`` is the one seam the app reads through, so a
test injects a fake with the same three methods. Everything it returns is plain
text: window names and item titles are data and never markup.

A row's id says what it stands for, so a selection survives a rescan:

* ``frz:<record id>`` - an agent, on the tab;
* ``next`` - the agent's one next action, in its details;
* ``link:c<N>`` / ``out:c<N>`` / ``cand:c<N>`` / ``trk:c<N>`` - an item, below
  its heading. An item the receipt names twice is one row.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import agent_sessions
import frozen_processing as fp
import frozen_sitrep as fs
from sitrep_tui import sitrep_tui_model as model
from task_siblings import title_from_stem

NEXT_ROW = "next"
ROW_PREFIX = "frz:"

REVIEW = "request_frozen_review"
TRIAGE = "request_triage"
REFRESH = "harvest_refresh"
DROP = "drop_frozen"

#: Next-action code -> the app action that starts it. The others open an item
#: (`OPENS_ITEM`) or only explain themselves.
NEXT_ACTIONS = {"review_start": REVIEW, "review_resume": REVIEW,
                "review_again": REVIEW, "triage": TRIAGE,
                "harvest": REFRESH, "refresh": REFRESH, "drop_ready": DROP}
OPENS_ITEM = frozenset({"decide", "inspect"})


# --- the source -----------------------------------------------------------------

@dataclass(frozen=True)
class ScanResult:
    statuses: dict = field(default_factory=dict)   # record id -> fp.AgentStatus
    problem: str = ""                              # why they could not be listed
    #: record id -> what its task is (``task_text``); only agents with a task.
    tasks: dict = field(default_factory=dict)


class StatusSource:
    """The production source. Every method blocks: call them off the event
    loop, and ``scan`` from one thread at a time."""

    def __init__(self) -> None:
        self._tracker = fp.FrozenProcessingTracker()
        #: (registry version, number of agents) of the last listing.
        self._listed: "tuple | None" = None

    def scan(self, root: str) -> ScanResult:
        version = self._version()
        statuses = self._tracker.scan(root)
        problem = self._tracker.problem
        if not problem:
            self._listed = (version, len(statuses))
        texts = {t: task_text(root, t)
                 for t in {s.record.task_id for s in statuses.values()} if t}
        return ScanResult(statuses, problem, {
            rid: texts[s.record.task_id]
            for rid, s in statuses.items() if s.record.task_id})

    def fresh(self, record_id: str, root: str, store_dir: str) -> "fp.AgentStatus":
        return fp.status(record_id, root, store_dir)

    def count(self, root: str) -> "int | None":
        """The number of frozen agents, or None when they cannot be listed.
        Listing asks Git about each repository in the registry, so it is redone
        only when the registry file changed."""
        version = self._version()
        listed = self._listed
        if listed is not None and version is not None and listed[0] == version:
            return listed[1]
        try:
            n = len(fp.list_records(root))
        except Exception:  # noqa: BLE001 - unreadable is "unknown", never "none"
            return None
        self._listed = (version, n)
        return n

    @staticmethod
    def _version():
        try:
            return fs.stat_version(str(agent_sessions.sessions_path()))
        except OSError:
            return None


# --- what may be done -------------------------------------------------------------

def review_refusal(status: "fp.AgentStatus") -> str:
    """Why this agent cannot be reviewed, as a sentence, or ``""``."""
    review = status.review
    if review.value in (fp.UNKNOWN, "unavailable"):
        return fp.reason_text(review.reason, status.record.id)
    return ""


def row_cid(row_id: "str | None") -> str:
    """The item a details row stands for, or ``""``."""
    kind, _, cid = (row_id or "").partition(":")
    return cid if kind in ("link", "out", "cand", "trk") else ""


def triage_target(status: "fp.AgentStatus", row_id: str) -> "tuple | None":
    """The ``(c<N>, rev)`` Triage acts on from ``row_id``: that row's own item,
    or from the Next row the recommended one. None when it cannot be triaged;
    never another item."""
    if row_id == NEXT_ROW:
        cid = status.next.target if status.next.code == "triage" else ""
    else:
        cid = row_cid(row_id)
    return next((pair for pair in status.triage_ready if pair[0] == cid), None)


def triage_refusal(status: "fp.AgentStatus", row_id: str) -> str:
    if triage_target(status, row_id) is not None:
        return ""
    cid = row_cid(row_id)
    if cid:
        return (f"{cid} cannot be triaged: only an open wrap-up question or review "
                "case that the harvest linked to this agent can")
    return "The next action of this agent is not a triage; select a linked item"


def drop_refusal(status: "fp.AgentStatus") -> "tuple[str, str]":
    """``(suffix, message)`` when this agent must not be dropped from here, or
    ``("", "")``. This is the guided drop: only an agent that is eligible AND
    finished. Discarding one before that stays with the monitor and
    `ait frozenagent`."""
    if status.drop.value == fp.HARVEST_FIRST:
        return "harvest first", "Its output is not harvested yet — harvest it first"
    if status.drop.value != fp.ELIGIBLE:
        return "n/a", ("Whether it may be dropped is not known: "
                       + fp.reason_text(status.drop.reason, status.record.id))
    if status.finished.value == fp.NO:
        return "not finished", ("Not finished — still needs "
                                + ", ".join(status.finished.pending))
    if status.finished.value != fp.YES or status.next.code != "drop_ready":
        why = status.finished.reasons[0] if status.finished.reasons else "error"
        return "n/a", ("Whether it is finished is not known: "
                       + fp.reason_text(why, status.record.id))
    return "", ""


def drop_facts(status: "fp.AgentStatus") -> tuple:
    """Everything a drop is approved on: the freeze, its bytes, what was shown."""
    return (status.record.instance, status.record.digest, status.drop,
            status.finished, status.next)


def drop_failure(line: str) -> str:
    """What a drop's refusal line means; the line itself is shown beside it."""
    reason = line.partition("|")[2]
    if reason == "in_flight":
        return "a restore, drop or harvest of it is running; try again when that is done"
    if reason.startswith("harvest:"):
        return "its output could not be harvested first, so it was kept"
    if reason in ("not_frozen", "instance_changed", "digest_changed", "record_gone",
                  "lease_lost", "changed_during_read"):
        return "it was restored, frozen again or changed since you looked"
    if reason.startswith("unverified:"):
        return "it could not be confirmed as the agent you looked at"
    if line.startswith("DROP_ABORTED:"):
        return "something else took it over meanwhile"
    return "the drop stopped before deleting anything"


def drop_question(status: "fp.AgentStatus", task: str = "") -> str:
    """The body of the drop confirmation: plain text."""
    rec = status.record
    return "\n".join([
        "Its saved output is deleted. This cannot be undone.",
        f"{rec.window or rec.id}  (record {rec.id})", *([f"Task: {task}"] if task else []),
        *fp.drop_confirm_lines(status),
        "The items it left in the list stay."])


def changed_since(fresh: "fp.AgentStatus", instance: str,
                  pair: "tuple | None" = None) -> str:
    """Why a request chosen for the agent at ``instance`` must not be typed any
    more (a short code), or ``""``. ``pair`` is a triage's ``(c<N>, rev)``;
    without one the request is a review."""
    if fresh.record.instance != instance:
        reasons = fresh.finished.reasons
        if not fresh.record.instance and reasons:
            return f"agent:{reasons[0]}"
        return "agent:instance_changed"
    if pair is not None:
        return "" if pair in fresh.triage_ready else f"item_changed:{pair[0]}"
    if fresh.review.value in (fp.UNKNOWN, "unavailable"):
        return f"review:{fresh.review.reason}"
    return ""


# --- the tab ------------------------------------------------------------------------

def find(statuses: dict, query: str) -> list:
    """The agents ``query`` names (its record id, window or task), or all."""
    return [s for s in statuses.values() if not query or fp.matches(s, query)]


def needs_attention(statuses: dict, problem: str) -> bool:
    return bool(problem) or any(s.finished.value != fp.YES for s in statuses.values())


def key_hint(key: str, suffix: str) -> str:
    """What a row's next action shows in brackets: ``v``, ``v, offline``."""
    return ", ".join(x for x in (key, suffix) if x)


def task_text(root: str, task_id: str) -> str:
    """``t42 fix the login (Done, archived)``, read from the task's file: its
    title is the file name's, as elsewhere. Never raises. A task in a bundled
    archive has no file to read, so that is not said to be a missing task."""
    tid = task_id.removeprefix("t")
    meta = model.task_meta(root, tid)
    if not meta:
        return f"t{tid} (no task file found; it may be in an old archive)"
    title = title_from_stem(os.path.splitext(os.path.basename(meta.path))[0], tid)
    state = ", ".join(x for x in (meta.status, "archived" if meta.archived else "") if x)
    return f"t{tid} {title}" + (f" ({state})" if state else "")


def agent_row(status: "fp.AgentStatus", hint: str, task: str = "") -> str:
    """The agent, its task when it has one, then what it needs and what is next."""
    who, needs = fp.row_text(status, {status.next.code: hint})
    return "\n".join(x for x in (who, task and f"Task: {task}", needs) if x)


def empty_text(scanned: bool, problem: str, query: str, clear_key: str) -> str:
    """The one line the tab shows instead of rows."""
    if not scanned:
        return "Checking for frozen agents…"
    if problem:
        return f"The frozen agents could not be listed: {fp.reason_text(problem)}."
    if query:
        return f"No frozen agent has the window, task or id “{query}” — {clear_key} clears."
    return "No frozen agent in this repository."


def column_text(total: int, shown: int, query: str, checking: bool,
                problem: str = "") -> str:
    parts = ["Frozen agents" if problem else f"Frozen agents ({total})"]
    if query:
        parts.append(f"find “{query}”: {shown} match{'' if shown == 1 else 'es'}")
    if checking:
        parts.append("checking…")
    return " · ".join(parts)


# --- an agent's details ----------------------------------------------------------------

_CAPTURE = {"present": "kept", "empty": "empty — no text was saved",
            "missing": "gone"}
_HARVEST = {"unharvested": "not harvested",
            "certified_linked": "harvested, with its items linked",
            "certified_unlinked": "harvested, without item links",
            "not_needed": "not needed — there is no saved text"}
_TRIAGE = {"none": "nothing to triage", "open": "open", "answered": "answered"}
_DECISIONS = {"none": "none open", "open": "open"}


def _value(f, words: dict, record_id: str) -> str:
    if f.value == fp.UNKNOWN:
        return "? " + fp.reason_text(f.reason, record_id)
    return words.get(f.value, f.value)


def _review_text(status: "fp.AgentStatus") -> str:
    r = status.review
    notes = f"{r.noted} note{'' if r.noted == 1 else 's'}"
    if r.value == "done":
        items = ", ".join(r.items) or "no items"
        return f"done {r.at} · {items}"
    if r.value == "partial":
        return f"part-way — {r.covered} of {r.total} lines read, {notes}"
    if r.value == "stale":
        return ("out of date — the agent was frozen again, or its output changed, "
                "since the review")
    if r.value == "not_started":
        return "not started"
    return "? " + fp.reason_text(r.reason, status.record.id)


def body_fields(status: "fp.AgentStatus", task: str = "") -> list:
    """``[(label, text), ...]``, one fact each. Drop and Processing are two
    separate facts, side by side, in the words the drop dialogs use."""
    rec = status.record
    rows = [("Task", task or rec.task), ("Frozen", rec.frozen_at or "?"), ("Record", rec.id),
            ("Output", _value(status.capture, _CAPTURE, rec.id)),
            ("Harvest", _value(status.harvest, _HARVEST, rec.id)),
            ("Review", _review_text(status)),
            ("Triage", _value(status.triage, _TRIAGE, rec.id)),
            ("Decisions", _value(status.decisions, _DECISIONS, rec.id))]
    for line in fp.drop_confirm_lines(status)[:2]:
        label, _, text = line.partition(": ")
        rows.append((label, text))
    return rows


def title_text(status: "fp.AgentStatus") -> str:
    rec = status.record
    who = rec.window or rec.id
    return f"Frozen agent: {who}" + (f" ({rec.task})" if rec.task_id else "")


def next_text(status: "fp.AgentStatus | None", suffix: str, drop_key: str = "") -> str:
    """The Next row. ``checking`` hides the last recommendation: it may no
    longer hold. ``drop_key``: the key that really drops here, "" when none."""
    if status is None or suffix == "checking":
        return "▶ Next: checking…"
    mark = f" ({suffix})" if suffix else ""
    how = ""
    if status.next.code == "drop_ready" and not suffix:
        how = f"; press {f'{drop_key} or ' if drop_key else ''}Enter to drop it"
    return f"▶ Next: {status.next.label}{mark} — {status.next.reason}{how}"


def link_rows(status: "fp.AgentStatus", titles: dict) -> list:
    """``[(row id, text, is a heading), ...]`` below the Next row. ``titles``:
    ``{c<N>: title}`` of the linked items, which the status does not carry."""
    names = {"triage": "wrap-up question", "review": "review case"}
    linked: dict = {}
    for link, cid, state in status.links:
        kinds, _state = linked.setdefault(cid, ([], state))
        if names.get(link, link) not in kinds:
            kinds.append(names.get(link, link))
    sections = [
        ("link", "Linked by the harvest",
         [(cid, titles.get(cid, "(not in the sitrep list)"),
           " + ".join(kinds), state) for cid, (kinds, state) in linked.items()])]
    for prefix, heading, refs in (
            ("out", "Needs a decision", status.outstanding),
            ("cand", "May belong to this agent", status.candidates),
            ("trk", "Tracked elsewhere", status.tracked)):
        sections.append((prefix, heading,
                         [(i.cid, i.title, i.kind, i.state) for i in refs]))
    rows = []
    for prefix, heading, items in sections:
        if not items:
            continue
        rows.append((f"hdr:{prefix}", f"{heading} ({len(items)})", True))
        rows += [(f"{prefix}:{cid}", f"{cid} — {title}  ({what}, {state})", False)
                 for cid, title, what, state in items]
    return rows
