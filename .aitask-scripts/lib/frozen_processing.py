#!/usr/bin/env python3
"""frozen_processing.py - where one frozen agent stands in its processing.

The ONE derivation of a frozen agent's processing statuses, for every surface
that shows them (the sitrep TUI, the drop dialogs). Advisory: nothing here
drops, harvests, writes or decides. It reads what `ait sitrep focus show`
reads (lib/sitrep_focus.py ``snapshot`` / ``show_status``), the drop gate's own
certification rule and the sitrep store's todo.md.

INDEPENDENT STATUSES. An :class:`AgentStatus` holds facts side by side, never
one stage:
  capture    present | empty | missing | unknown
  harvest    certified_linked | certified_unlinked | unharvested |
             not_needed (empty / missing: no receipt is written) | unknown
  review     not_started | partial | done | stale | unavailable | unknown
             (`done`: a completion marker for THIS freeze and THESE bytes)
  triage     none | open | answered | unknown, over ``links`` (the receipt's
             triage and review items)
  decisions  none | open | unknown, over ``outstanding`` (confirmed questions
             and actions that are not decided)
  drop       eligible | harvest_first | unknown
  finished   yes | no | unknown
``drop`` and ``finished`` answer different questions. An agent whose review was
never started is usually `eligible`.

DROP is the gate's predicate (agent_sessions.receipt_certifies) on the
snapshot's bytes and one versioned read of the receipt; no text to lose (an
empty or missing capture) is eligible. The stricter ownership check behind
``harvest`` (the ordered base naming this store) never feeds it.

EMPTY IS NOT MISSING. An empty capture can be reviewed (an eof read, then
`complete`). A missing one cannot: its review is `unavailable` and ``finished``
is unknown(capture_missing), never yes.

ATTRIBUTION. Which todo items belong to this freeze?
  confirmed  the receipt's links; the items of a `done` marker; and an item
             whose `related:` names one of those AND that has `capture:`
             pointers that are all found in this capture (`focus locate`'s
             rule). An item the harvest wrote (`derived=script`, whatever its
             kind is now) is owned, and vouches for others, ONLY through a receipt link: the harvest relates every
             new wrap-up question to earlier runs with the same banner, with
             identical prose even the passage is found in both captures, and
             `focus complete --items` accepts any existing item id.
  candidate  any other item the marker names, that is `related:` to a linked
             or marker item (confirmed or not), or whose
             origin names this record's task or its usable window. It may belong
             to an earlier session: it is listed, it is never the target of a
             next action, and while undecided it makes ``finished`` unknown.
Task and watch items are ``tracked``: handed off, shown, never blocking. So is a
pending priority question (a ``priority:`` ref), however it is connected to this
agent: it is about a follow-up task and can be answered long after the agent is
gone. An item is decided when it is `done` or `dismissed`; state `unknown` is not
decided. A record with no task and no usable window cannot be attributed:
unknown(attribution_missing).

FINISHED = yes needs all of: harvest certified or not needed, review done, every
link decided, nothing outstanding, no undecided candidate, attribution possible
and no unknown input, the drop's own receipt read included. An unknown wins over a known "no" (``pending`` still
lists the known part).

NEXT ACTION, the first that applies (:data:`NEXT_LABELS`):
  wait           an operation holds the record
  refresh|none   an input is unknown: its recovery (:data:`RECOVERY`), if any
  review_start | review_resume | review_again
  harvest        reviewed, but the receipt is gone
  triage c<N>    an OPEN linked item that `>t` accepts (:func:`_triageable`)
  inspect c<N>   any other undecided linked item: state `unknown`, or open but
                 not a harvest-written wrap-up question or review case
  decide c<N>    an OPEN confirmed outstanding item
  inspect c<N>   a confirmed outstanding item in state `unknown`
  drop_ready     finished
  none           nothing to offer; the reason says why
An action whose prerequisite is unknown is never offered.

ONE GUARDED DERIVATION. The snapshot has its own publish gate, but the side
files, the drop's receipt read and the attribution read of todo.md come after
it. So the whole derivation sits between two readings of the same tokens
(:func:`_tokens`); a difference gives an uncached unknown(changed_during_read)
and the caller's next scan retries. A missing todo.md means "no items" only in
a store that was never initialized; in an established store it is
unknown(store_damaged). While it is missing, the tokens carry the store's state
too, so a store that becomes established is noticed.

The tracker's cache is keyed on the same tokens plus the versions of the
retained files used as evidence. A scan lists the records once, so just before
a cached status is returned the registry is checked again (one stat, a re-read
only when it changed). A status with any unknown is never cached. One
tracker serves one thread at a time.

Stdlib + lib only; never imports a TUI.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import agent_sessions  # noqa: E402
import frozen_sitrep as fs  # noqa: E402
import sitrep_cli  # noqa: E402
import sitrep_focus as sfo  # noqa: E402
import sitrep_harvest as sh  # noqa: E402
from sitrep_corpus import REVIEW_TITLE_PREFIX  # noqa: E402
import sitrep_todo as st  # noqa: E402

UNKNOWN = "unknown"
YES, NO = "yes", "no"
ELIGIBLE, HARVEST_FIRST = "eligible", "harvest_first"

DECIDED = frozenset({"done", "dismissed"})
_DECISION_KINDS = frozenset({"question", "action"})
#: How the harvest titles a wrap-up question. The sitrep TUI's Triage key knows
#: a question by the same words; a test compares the two.
TRIAGE_TITLE_PREFIX = "Triage wrap-up of "
_WINDOW_RE = re.compile(r"\A[A-Za-z0-9._-]+\Z")
#: Window names that name no agent (the `>a` rule: `-` is "no window", and
#: `agent=sitrep` is what the sitrep agent writes for itself).
_UNUSABLE_WINDOWS = frozenset({"-", "sitrep"})

# --- wording --------------------------------------------------------------------

#: Reason code -> one plain sentence. `{arg}` is what follows the code's `:`
#: (an item id), `{id}` the record id.
UNKNOWN_TEXT = {
    "in_flight": "a restore, drop or harvest holds this agent; check again "
                 "when that ends",
    "changed_during_read": "something changed while this was read; check "
                           "again",
    "registry_unreadable": "the list of agent sessions cannot be read",
    "record_gone": "this agent is no longer frozen",
    "foreign": "this agent belongs to another repository",
    "root_unresolved": "the agent's repository cannot be found",
    "sitrep_agent": "this is the sitrep agent's own session, which is never "
                    "processed",
    "capture_unreadable": "the saved output exists but cannot be read",
    "capture_missing": "the saved output is gone, so this agent's review cannot "
                       "be confirmed",
    "receipt_unreadable": "the harvest receipt cannot be read",
    "receipt_malformed": "the harvest receipt's item links cannot be read",
    "receipt_links_damaged": (
        "the harvest receipt's item links are damaged; Refresh may skip this "
        "receipt, because it still certifies the saved output. If the damage "
        "stays,  ./.aitask-scripts/aitask_sitrep_harvest.sh record {id} --force  "
        "rewrites it"),
    "receipt_store": "the harvest receipt does not name its sitrep store",
    "foreign_store": "the harvest receipt names another sitrep store",
    "store_unreadable": "the sitrep list (todo.md) cannot be read",
    "store_damaged": (
        "the sitrep list (todo.md) is missing from a store that was in use;  "
        "./.aitask-scripts/aitask_sitrep_todo.sh restore todo  brings back the "
        "last good copy"),
    "item_missing": "{arg}, an item of this agent, is no longer in the sitrep "
                    "list",
    "findings_unreadable": "the saved review findings cannot be read; they are "
                           "left as they are, and a review would stop",
    "marker_unreadable": "the record of the finished review cannot be read",
    "attribution_missing": "the agent has no task and no usable window name, so "
                           "its items cannot be told apart from others",
    "unconfirmed_item": "{arg} may belong to this agent, but nothing ties it to "
                        "this freeze; check it before calling this agent "
                        "finished",
    "instance_changed": "this agent changed since this dialog opened: it was "
                        "restored and frozen again",
    "no_record_id": "the pane carries no record id",
    "timeout": "the check took too long",
    "error": "the check failed",
}

#: Reason code -> the next-action code that can clear it. No entry: nothing the
#: workflow can offer, the sentence above is all there is.
RECOVERY = {
    "in_flight": "wait",
    "receipt_unreadable": "refresh",
    "receipt_malformed": "refresh",
    "receipt_store": "refresh",
    "foreign_store": "refresh",
}

#: The one wording of the drop fact. Eligible never reads as "processed".
ELIGIBILITY_TEXT = {
    ELIGIBLE: "Drop: eligible — the harvest covers this capture (this does not "
              "mean the agent is processed)",
    "eligible_no_text": "Drop: eligible — there is no saved text to lose (this "
                        "does not mean the agent is processed)",
    HARVEST_FIRST: "Drop: harvest first — the drop harvests this capture before "
                   "it removes it",
    UNKNOWN: "Drop: unknown — {reason}",
}

NEXT_LABELS = {
    "wait": "Wait",
    "refresh": "Refresh",
    "review_start": "Start the review",
    "review_resume": "Resume the review",
    "review_again": "Review again",
    "harvest": "Harvest",
    "triage": "Triage {target}",
    "decide": "Decide {target}",
    "inspect": "Inspect {target}",
    "drop_ready": "Ready to drop",
    "none": "Nothing to do here",
}

_NEXT_REASONS = {
    "review_start": "its output has not been reviewed",
    "review_resume": "the review was started and not finished",
    "review_again": "the agent was frozen again, or its output changed, since "
                    "the review",
    "harvest": "the review is done, but no harvest receipt covers this capture",
    "triage": "this linked item is still open",
    "decide": "this item from the session still needs a decision",
    "inspect": "its state is unknown, so it cannot be triaged or decided yet; "
               "open it to check its sources, ask the sitrep agent, or dismiss "
               "it with a reason",
    "inspect_open": "it is open, but it is not a wrap-up question or review "
                    "case from the harvest, so it cannot be triaged; open it to "
                    "check its sources, ask the sitrep agent, or dismiss it with "
                    "a reason",
    "drop_ready": "everything is reviewed, decided or handed off",
}

_REVIEW_NEXT = {"not_started": "review_start", "partial": "review_resume",
                "stale": "review_again"}


def reason_text(reason: str, record_id: str = "") -> str:
    """The plain sentence for a reason code (``code`` or ``code:<arg>``)."""
    code, _, arg = reason.partition(":")
    text = UNKNOWN_TEXT.get(code, UNKNOWN_TEXT["error"])
    return text.replace("{arg}", arg).replace("{id}", record_id or "<id>")


# --- the model ------------------------------------------------------------------

@dataclass(frozen=True)
class Field:
    value: str
    reason: str = ""


@dataclass(frozen=True)
class Review(Field):
    covered: int = 0
    total: int = 0
    noted: int = 0
    through: str = ""
    at: str = ""
    items: tuple = ()              # the marker's c<N> ids (done only)


@dataclass(frozen=True)
class Finished:
    value: str                     # yes | no | unknown
    #: Why it is unknown (reason codes), or why it is "no" (= ``pending``).
    reasons: tuple = ()
    #: What is known to be left, whatever ``value`` says: plain phrases.
    pending: tuple = ()


@dataclass(frozen=True)
class NextAction:
    code: str
    target: str = ""               # c<N>, for triage / decide / inspect
    reason: str = ""               # a plain sentence

    @property
    def label(self) -> str:
        return NEXT_LABELS[self.code].replace("{target}", self.target)


@dataclass(frozen=True)
class RecordInfo:
    id: str
    window: str = ""
    task_id: str = ""
    frozen_at: str = ""
    instance: str = ""             # sitrep_focus.instance_token
    digest: str = ""

    @property
    def task(self) -> str:
        if not self.task_id:
            return "-"
        return self.task_id if self.task_id.startswith("t") else f"t{self.task_id}"


@dataclass(frozen=True)
class ItemRef:
    cid: str
    kind: str
    state: str
    title: str


@dataclass(frozen=True)
class AgentStatus:
    record: RecordInfo
    capture: Field
    harvest: Field
    review: Review
    triage: Field
    decisions: Field
    drop: Field
    finished: Finished
    next: NextAction
    links: tuple = ()              # ((triage|review, c<N>, item state), ...)
    outstanding: tuple = ()        # confirmed, undecided questions / actions
    candidates: tuple = ()         # unconfirmed, undecided questions / actions
    tracked: tuple = ()            # attributed task and watch items
    #: ``((c<N>, rev), ...)``: the open linked items `>t` accepts, each once, at
    #: the rev this status was derived from.
    triage_ready: tuple = ()

    @property
    def has_unknown(self) -> bool:
        return UNKNOWN in (self.capture.value, self.harvest.value,
                           self.review.value, self.triage.value,
                           self.decisions.value, self.drop.value,
                           self.finished.value)


class RegistryUnreadable(Exception):
    """The session registry cannot be read: never "no frozen agents"."""


class _Changed(Exception):
    """A consumed input moved during the derivation."""


class _Unknown(Exception):
    """The whole status is unknown for one reason."""


def _info(rec) -> RecordInfo:
    return RecordInfo(rec.id, rec.window or "", rec.task_id or "",
                      rec.frozen_at or "", sfo.instance_token(rec))


def _recovery(reason: str, record_id: str) -> NextAction:
    code = RECOVERY.get(reason.partition(":")[0], "none")
    return NextAction(code, reason=reason_text(reason, record_id))


def unknown_status(record: RecordInfo, reason: str) -> AgentStatus:
    """Every field unknown for one ``reason``."""
    f = Field(UNKNOWN, reason)
    return AgentStatus(record, f, f, Review(UNKNOWN, reason), f, f, f,
                       Finished(UNKNOWN, (reason,)), _recovery(reason, record.id))


# --- tokens ---------------------------------------------------------------------

def _stat(path: str):
    """A file's version; None when absent; an error is a value of its own."""
    try:
        return fs.stat_version(path)
    except OSError as e:
        return ("err", e.errno)


def _load():
    try:
        return agent_sessions.load()
    except Exception:  # noqa: BLE001 - malformed or unreadable, never "empty"
        raise RegistryUnreadable() from None


@dataclass(frozen=True)
class _Tokens:
    record: tuple
    receipt: object
    todo: object
    rest: tuple


def _record_token(rec) -> tuple:
    """`record_version` leaves out the root, window and task that attribution
    uses, so they are added."""
    return (rec.id, rec.root, rec.window, rec.task_id, fs.record_version(rec))


def _tokens(rec, root: str, store_dir: str) -> _Tokens:
    """The version of everything a derivation consumes, except the retained
    files (known only once todo.md was read)."""
    txt = rec.capture_txt
    receipt = _stat(txt + agent_sessions.HARVEST_RECEIPT_SUFFIX) if txt else None
    side = tuple(_stat(txt + suffix) for suffix in (
        "", sfo.LEDGER_SUFFIX, sfo.FINDINGS_SUFFIX, sfo.MARKER_SUFFIX)) if txt else ()
    todo = _stat(os.path.join(store_dir, "todo.md"))
    state = ""
    if todo is None:
        try:
            state = st.store_state(store_dir)
        except (OSError, st.FormatError) as e:
            state = f"err:{type(e).__name__}"
    return _Tokens(_record_token(rec), receipt, todo, (root, store_dir, side, state))


# --- derivation -----------------------------------------------------------------

def _refusal_reason(exc: Exception) -> str:
    """A snapshot refusal as a reason code."""
    code = str(exc).partition(":")[0]
    if code == "live":
        return "record_gone"
    return code if code in UNKNOWN_TEXT else "error"


def _drop(snap, tokens: _Tokens) -> Field:
    if snap.kind != "present":
        return Field(ELIGIBLE, "eligible_no_text")
    try:
        data, ver = fs.read_versioned(
            snap.rec.capture_txt + agent_sessions.HARVEST_RECEIPT_SUFFIX)
    except fs.Changed:
        raise _Changed() from None
    except OSError:
        return Field(UNKNOWN, "receipt_unreadable")
    if ver != tokens.receipt:
        raise _Changed()
    if data is None:
        return Field(HARVEST_FIRST)
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return Field(UNKNOWN, "receipt_unreadable")
    return Field(ELIGIBLE if agent_sessions.receipt_certifies(lines, snap.data)
                 else HARVEST_FIRST)


def _harvest(ss) -> Field:
    if ss.harvest == "receipt_unreadable":
        return Field(UNKNOWN, "receipt_unreadable")
    return Field("unharvested" if ss.harvest == "uncertified" else ss.harvest)


def _review(ss) -> Review:
    seen = dict(covered=ss.covered, total=ss.lines, noted=ss.noted or 0,
                through=ss.through)
    if ss.kind == "missing":
        return Review("unavailable", "capture_missing")
    if ss.reviewed == "done":
        items = ss.reviewed_fields["items"]
        ids = () if items == "none" else tuple(items.split(","))
        if not all(sfo.ITEM_RE.match(x) for x in ids):
            return Review(UNKNOWN, "marker_unreadable", **seen)
        return Review("done", at=ss.reviewed_fields["at"], items=ids, **seen)
    if ss.reviewed == "unreadable":
        return Review(UNKNOWN, "marker_unreadable", **seen)
    if ss.noted is None:
        return Review(UNKNOWN, "findings_unreadable", **seen)
    if ss.reviewed == "stale":
        return Review("stale", ss.reviewed_fields["why"], **seen)
    # An empty capture has no part-way state: one eof read, then the marker.
    if ss.kind == "present" and (ss.covered or ss.noted or ss.through != "none"):
        return Review("partial", **seen)
    return Review("not_started", **seen)


def _read_store(store_dir: str, tokens: _Tokens, memo: "dict | None"):
    """``(TodoStore, "")`` or ``(None, reason)``, by load_todo_for_read's rule
    (absent is empty only in a store that was never initialized), versioned."""
    path = os.path.join(store_dir, "todo.md")
    if tokens.todo is None:
        if "ESTABLISHED=0" in tokens.rest[-1]:
            return st.TodoStore(), ""
        return None, ("store_damaged" if "ESTABLISHED=1" in tokens.rest[-1]
                      else "store_unreadable")
    if memo is not None and memo.get("key") == (path, tokens.todo):
        return memo["store"], ""
    try:
        data, ver = fs.read_versioned(path)
        if ver != tokens.todo:
            raise _Changed()
        store = st.parse_todo(data.decode("utf-8"), path)
    except fs.Changed:
        raise _Changed() from None
    except (OSError, UnicodeDecodeError, st.FormatError):
        return None, "store_unreadable"
    if memo is not None:
        memo.update(key=(path, ver), store=store)
    return store, ""


def _triage(snap, ss, store_reason: str) -> Field:
    if ss.badge_state == fs.UNKNOWN:
        reason = ss.badge_reason
        if reason == "receipt_malformed" and snap.linked:
            reason = "receipt_links_damaged"
        elif reason == "store_unreadable" and store_reason:
            reason = store_reason
        elif reason.partition(":")[0] not in UNKNOWN_TEXT:
            reason = "error"
        return Field(UNKNOWN, reason)
    if not ss.links:
        return Field("none")
    return Field("answered" if all(s in DECIDED for _l, _c, s in ss.links) else "open")


def usable_window(window: str) -> bool:
    """Can `agent=<window>` in an item's origin name this agent?"""
    return bool(_WINDOW_RE.match(window or "")) and window not in _UNUSABLE_WINDOWS


def _num(cid: str) -> int:
    return int(cid[1:])


def _ref(item) -> ItemRef:
    return ItemRef(item.cid, item.kind, item.state, item.title)


@dataclass
class _Attribution:
    outstanding: list = field(default_factory=list)
    candidates: list = field(default_factory=list)
    tracked: list = field(default_factory=list)
    missing: str = ""              # a marker item that is gone
    #: retained file -> the version it was located at
    evidence: dict = field(default_factory=dict)


def _located_here(ctx, capture_lines: list, store_dir: str, evidence: dict) -> bool:
    """Does every `capture:` pointer of the item (at least one) name a passage
    that is in this capture?"""
    pointers = [p for kind, p in ctx.sources if kind == "capture"]
    if not pointers:
        return False
    for p in pointers:
        path = os.path.join(store_dir, p.partition("#")[0])
        evidence.setdefault(path, _stat(path))
        try:
            found, _first = sfo.locate_pointer(capture_lines, store_dir, p)
        except sfo.Refused:
            return False
        if not found:
            return False
    return True


def _harvest_written(item) -> bool:
    """Did the harvest write it? By its provenance alone, whatever its kind is
    now: `todo update --kind` does not change who wrote it."""
    return item.derived == "script"


def _triageable(item) -> bool:
    """Would `>t c<N>` and the TUI's Triage key take this open item?"""
    return sitrep_cli.is_triage(item) and item.title.startswith(
        (REVIEW_TITLE_PREFIX, TRIAGE_TITLE_PREFIX))


def _attribute(rec, store, links: tuple, marker_items: tuple, data: bytes,
               store_dir: str) -> _Attribution:
    """The store's items that belong, or may belong, to this freeze (see
    ATTRIBUTION, module doc)."""
    out = _Attribution()
    linked = {_num(cid) for _link, cid, _state in links}
    marked = {_num(cid) for cid in marker_items}
    for num in sorted(marked):
        if num not in store.items:
            out.missing = out.missing or f"item_missing:c{num}"
    # `known`: what a `related:` may name for an item to be found at all.
    # `owned`: the narrower set that can confirm it. A harvest-written item
    # vouches for others only when the receipt links it.
    known = linked | marked
    owned = linked | {n for n in marked if n in store.items
                      and not _harvest_written(store.items[n])}
    window = rec.window if usable_window(rec.window) else ""
    lines = None
    for num in sorted(store.items):
        if num in linked:
            continue               # shown as links, judged under `triage`
        item = store.items[num]
        ctx = store.contexts.get(num) or st.ContextEntry()
        related = bool(known.intersection(ctx.related))
        named = any(
            (key == "task" and sfo.task_matches(value, rec.task_id))
            or (key == "agent" and window and value == window)
            for key, value in ctx.origin)
        if not (num in marked or related or named):
            continue
        if item.kind not in _DECISION_KINDS or st.parse_priority_ref(item.ref):
            out.tracked.append(_ref(item))
            continue
        if item.state in DECIDED:
            continue
        own = not _harvest_written(item)
        confirmed = own and num in marked
        if own and not confirmed and owned.intersection(ctx.related):
            if lines is None:
                lines = sfo.split_lines(data)
            confirmed = _located_here(ctx, lines, store_dir, out.evidence)
        (out.outstanding if confirmed else out.candidates).append(_ref(item))
    return out


def _finish(record: RecordInfo, kind: str, drop: Field, harvest: Field,
            review: Review, triage: Field, decisions: Field, links: tuple,
            triageable: frozenset, outstanding: list, candidates: list) -> Finished:
    unknown = []
    if kind == "missing":
        unknown.append("capture_missing")
    unknown += [f.reason for f in (drop, harvest, review, triage, decisions)
                if f.value == UNKNOWN]
    if not record.task_id and not usable_window(record.window):
        unknown.append("attribution_missing")
    unknown += [f"unconfirmed_item:{c.cid}" for c in candidates]
    pending = []
    if review.value in _REVIEW_NEXT:
        pending.append({"not_started": "review", "partial": "rest of the review",
                        "stale": "new review"}[review.value])
    if harvest.value == "unharvested":
        pending.append("harvest")
    # The same split as in `_next`, so "Needs" and "Next" never disagree.
    pending += [f"triage {cid}" if s == "open" and cid in triageable
                else f"inspection of {cid}" for _l, cid, s in links if s not in DECIDED]
    pending += [f"decision {i.cid}" if i.state == "open" else f"inspection of {i.cid}"
                for i in outstanding]
    pending = tuple(pending)
    if unknown:
        return Finished(UNKNOWN, tuple(dict.fromkeys(unknown)), pending)
    return Finished(NO, pending, pending) if pending else Finished(YES)


def _next(record: RecordInfo, drop: Field, harvest: Field, review: Review,
          triage: Field, decisions: Field, links: tuple, triageable: frozenset,
          outstanding: list, finished: Finished) -> NextAction:
    """``triageable``: the ids of the links `>t` accepts."""
    def act(code: str, target: str = "", why: str = "") -> NextAction:
        return NextAction(code, target, _NEXT_REASONS[why or code])

    # A recoverable unknown first: a dead end must not hide a way forward.
    unknown = [f.reason for f in (drop, harvest, review, triage, decisions)
               if f.value == UNKNOWN]
    if unknown:
        unknown.sort(key=lambda r: r.partition(":")[0] not in RECOVERY)
        return _recovery(unknown[0], record.id)
    if review.value in _REVIEW_NEXT:
        return act(_REVIEW_NEXT[review.value])
    if harvest.value == "unharvested":
        return act("harvest")
    for _link, cid, state in links:
        if state == "open" and cid in triageable:
            return act("triage", cid)
    for _link, cid, state in links:
        if state not in DECIDED:
            return act("inspect", cid, "inspect_open" if state == "open" else "")
    for want, code in (("open", "decide"), ("unknown", "inspect")):
        for item in outstanding:
            if item.state == want:
                return act(code, item.cid)
    if finished.value == YES:
        return act("drop_ready")
    if review.value == "unavailable":
        return NextAction("none", reason="there is no saved text to lose, so the drop is "
                          "eligible; " + reason_text("capture_missing"))
    return NextAction("none", reason=reason_text(finished.reasons[0], record.id))


def _derive(rec, root: str, store_dir: str, tokens: _Tokens, memo, seam) -> tuple:
    """``(AgentStatus, evidence versions)`` from one snapshot. Unguarded: the
    caller compares the tokens afterwards."""
    try:
        snap = sfo.snapshot(rec.id, root, store_dir)
        ss = sfo.show_status(snap)
    except sfo.Stale as e:
        raise _Unknown(e.reason if e.reason in UNKNOWN_TEXT else "error") from None
    except sfo.Refused as e:
        raise _Unknown(_refusal_reason(e)) from None
    if seam is not None:
        seam("snapshot", rec.id)
    record = RecordInfo(rec.id, rec.window or "", rec.task_id or "",
                        rec.frozen_at or "", ss.instance, ss.digest)
    drop = _drop(snap, tokens)
    harvest, review = _harvest(ss), _review(ss)
    store, store_reason = _read_store(store_dir, tokens, memo)
    triage = _triage(snap, ss, store_reason)
    if store is None:
        found, decisions = _Attribution(), Field(UNKNOWN, store_reason)
    else:
        found = _attribute(rec, store, ss.links, review.items, snap.data, store_dir)
        if found.missing:
            decisions = Field(UNKNOWN, found.missing)
        else:
            decisions = Field("open" if found.outstanding else "none")
    triageable = frozenset() if store is None else frozenset(
        cid for _link, cid, _state in ss.links
        if _num(cid) in store.items and _triageable(store.items[_num(cid)]))
    finished = _finish(record, ss.kind, drop, harvest, review, triage, decisions,
                       ss.links, triageable, found.outstanding, found.candidates)
    nxt = _next(record, drop, harvest, review, triage, decisions, ss.links,
                triageable, found.outstanding, finished)
    ready = () if store is None else tuple(
        (cid, store.items[_num(cid)].rev)
        for cid in dict.fromkeys(cid for _link, cid, _state in ss.links)
        if cid in triageable and store.items[_num(cid)].state == "open")
    return AgentStatus(
        record, Field(ss.kind), harvest, review, triage, decisions, drop, finished,
        nxt, links=ss.links, outstanding=tuple(found.outstanding),
        candidates=tuple(found.candidates), tracked=tuple(found.tracked),
        triage_ready=ready), found.evidence


def _guarded(rec, root: str, store_dir: str, *, memo=None, seam=None) -> tuple:
    """``(status, tokens, evidence)``; tokens is None when the status must not
    be cached."""
    info = _info(rec)
    if sh.is_sitrep_window(rec.window):
        return unknown_status(info, "sitrep_agent"), None, {}
    if rec.state == agent_sessions.STATE_LIVE:
        return unknown_status(info, "record_gone"), None, {}
    if not fs.settled(rec):
        return unknown_status(info, "in_flight"), None, {}
    before = _tokens(rec, root, store_dir)
    evidence: dict = {}
    try:
        got, evidence = _derive(rec, root, store_dir, before, memo, seam)
    except _Unknown as e:
        got = unknown_status(info, str(e))
    except _Changed:
        return unknown_status(info, "changed_during_read"), None, {}
    if seam is not None:
        seam("derived", rec.id)
    now = _load().by_id(rec.id)
    if now is None:
        return unknown_status(info, "record_gone"), None, {}
    if _tokens(now, root, store_dir) != before \
            or any(_stat(p) != v for p, v in evidence.items()):
        return unknown_status(info, "changed_during_read"), None, {}
    return got, (None if got.has_unknown else before), evidence


def _safely(info: RecordInfo, fn) -> tuple:
    """One record's failure is that record's unknown, never an exception."""
    try:
        return fn()
    except RegistryUnreadable:
        return unknown_status(info, "registry_unreadable"), None, {}
    except Exception as e:  # noqa: BLE001 - advisory display, never fatal
        return unknown_status(info, f"error:{type(e).__name__}"), None, {}


# --- public API -----------------------------------------------------------------

def list_records(root: str) -> list:
    """Every frozen record of the repository ``root`` (canonical), unsettled
    ones included, oldest freeze first; the sitrep agent's own is left out.
    Raises :class:`RegistryUnreadable`."""
    roots: dict = {}

    def local(rec) -> bool:
        if rec.root not in roots:
            try:
                roots[rec.root] = sh.canonical_root(rec.root)[0]
            except sh.HarvestFailure:
                roots[rec.root] = None
        return roots[rec.root] == root

    recs = [r for r in _load().sessions
            if r.state != agent_sessions.STATE_LIVE
            and not sh.is_sitrep_window(r.window) and local(r)]
    return sorted(recs, key=lambda r: (r.frozen_at, r.id))


def status(record_id: str, root: str, store_dir: str, *, seam=None) -> AgentStatus:
    """One fresh status. ``root`` is the canonical repository root. Never
    raises. ``seam`` (test-only) is called as ``seam(point, record_id)`` at
    ``"snapshot"`` and ``"derived"`` (before the versions are re-checked)."""
    def run():
        rec = _load().by_id(record_id)
        if rec is None:
            return unknown_status(RecordInfo(record_id), "record_gone"), None, {}
        return _guarded(rec, root, store_dir, seam=seam)
    return _safely(RecordInfo(record_id), run)[0]


def status_for(rec) -> AgentStatus:
    """:func:`status` of a registry record in its OWN repository and store."""
    try:
        root = sh.canonical_root(rec.root)[0]
    except sh.HarvestFailure:
        return unknown_status(_info(rec), "root_unresolved")
    except Exception as e:  # noqa: BLE001 - advisory display, never fatal
        return unknown_status(_info(rec), f"error:{type(e).__name__}")
    return status(rec.id, root, os.path.join(root, sh.STORE_NAME))


def publish_reason(open_rec, status_: AgentStatus, now) -> str:
    """May a dialog still show ``status_``? ``""`` for yes, else the reason code
    to show instead.

    ``open_rec`` is the record read when the dialog opened, ``now`` the same id
    read at delivery with ``agent_sessions.read_drop_record_strict`` (None: gone;
    the caller handles an unreadable registry). Settledness is checked on its
    own, because the instance token survives ``restore_begin`` and a lease.
    """
    if now is None or now.state == agent_sessions.STATE_LIVE:
        return "record_gone"
    token = sfo.instance_token(open_rec)
    if sfo.instance_token(now) != token or status_.record.instance not in ("", token):
        return "instance_changed"
    if not fs.settled(now):
        return "in_flight"
    # The derivation reads a missing or blank registry as an empty one, so one
    # that was briefly away looks like a vanished agent. ``now`` disproves that.
    if status_.finished.reasons == ("record_gone",):
        return "changed_during_read"
    return ""


class FrozenProcessingTracker:
    """Statuses of all of a repository's frozen agents, with a cache."""

    def __init__(self, *, seam=None) -> None:
        self.seam = seam
        #: Why the last scan could not list the agents ("" when it could). An
        #: empty result means "no frozen agents" only when this is "".
        self.problem = ""
        self.derives = 0
        self._cache: dict = {}     # record id -> (tokens, evidence, status)
        self._todo: dict = {}      # the last parsed todo.md, by version

    def scan(self, root: str) -> dict:
        """``{record id: AgentStatus}``, oldest freeze first. Never raises."""
        try:
            root = sh.canonical_root(root)[0]
            recs = list_records(root)
        except RegistryUnreadable:
            self.problem = "registry_unreadable"
            return {}
        except sh.HarvestFailure:
            self.problem = "root_unresolved"
            return {}
        except Exception as e:  # noqa: BLE001 - advisory display, never fatal
            self.problem = f"error:{type(e).__name__}"
            return {}
        self.problem = ""
        store_dir = os.path.join(root, sh.STORE_NAME)
        # Scan-local: re-reads the registry only when it changed since.
        view = agent_sessions.SessionsView()
        out = {}
        for rec in recs:
            out[rec.id] = _safely(
                _info(rec), lambda r=rec: self._one(r, root, store_dir, view))[0]
        self._cache = {k: v for k, v in self._cache.items() if k in out}
        return out

    def _one(self, rec, root: str, store_dir: str, view) -> tuple:
        cached = self._cache.pop(rec.id, None)
        if cached is not None and fs.settled(rec):
            tokens, evidence, got = cached
            if _tokens(rec, root, store_dir) == tokens \
                    and all(_stat(p) == v for p, v in evidence.items()):
                # `rec` is as old as the listing: another record's derivation
                # may have run since. None (gone, or unreadable now) is left to
                # the derivation below, which names the reason.
                now = view.by_id(rec.id)
                if now is not None and fs.settled(now) \
                        and _record_token(now) == tokens.record:
                    self._cache[rec.id] = cached
                    return got, tokens, evidence
                rec = now or rec
        self.derives += 1
        got, tokens, evidence = _guarded(rec, root, store_dir, memo=self._todo,
                                         seam=self.seam)
        if tokens is not None:
            self._cache[rec.id] = (tokens, evidence, got)
        return got, tokens, evidence


def matches(status_: AgentStatus, query: str) -> bool:
    """Does ``query`` name this agent, by `focus show`'s rule?"""
    return sfo.record_matches(status_.record, query)


# --- rendering ------------------------------------------------------------------

def eligibility_text(status_: AgentStatus) -> str:
    d = status_.drop
    if d.value == UNKNOWN:
        return ELIGIBILITY_TEXT[UNKNOWN].replace(
            "{reason}", reason_text(d.reason, status_.record.id))
    return ELIGIBILITY_TEXT[d.reason or d.value]


def describe_source(src: "fs.FrozenSource") -> str:
    """The sitrep TUI's details line for one frozen agent an item came from.
    Display only: it names the two ways to drop the agent and does neither.

    A source is always certified (``frozen_sitrep.LINKED_STATES``), so its drop
    is eligible; whether it is processed is not known here.

    The fallback is `ait frozenagent` LIST mode (open with Enter, drop with
    `k`), which works with no monitor card and does not stamp the pane it runs
    in -- never `ait frozenagent --record <id>`, which stamps its own pane as
    the record's stand-in. The keys named are those TUIs' defaults.
    """
    who = src.window or src.record_id
    bits = [f"t{src.task_id}"] if src.task_id else []
    if src.frozen_at:
        bits.append(f"frozen {src.frozen_at}")
    head = f"{who} ({', '.join(bits)})" if bits else who
    kept = " (raw output kept)" if src.state.state == fs.REVIEW_PENDING else ""
    return (f"{head} is still frozen{kept}. {ELIGIBILITY_TEXT[ELIGIBLE]}. To drop "
            "it, press  h  (Harvest) on its card in ait monitor / minimonitor; if "
            "the card is missing (e.g. after a tmux restart), run  ait "
            "frozenagent , open it (Enter) and press  k  (Drop).")


def _next_text(status_: AgentStatus, keys: "dict | None") -> str:
    key = (keys or {}).get(status_.next.code, "")
    return f"Next: {status_.next.label}" + (f" ({key})" if key else "")


def _unknown_text(status_: AgentStatus) -> str:
    more = len(status_.finished.reasons) - 1
    return reason_text(status_.finished.reasons[0], status_.record.id) + \
        (f" (+{more} more)" if more else "")


def row_text(status_: AgentStatus, keys: "dict | None" = None) -> tuple:
    """Two plain lines for a list row. ``keys`` maps a next-action code to the
    key that starts it on the asking surface; a code without one shows none.
    The text is data: a window name may hold markup or braces."""
    r = status_.record
    who = [r.window or r.id]
    if r.task_id:
        who.append(r.task)
    if r.frozen_at:
        who.append(f"frozen {r.frozen_at}")
    drop = {ELIGIBLE: "eligible", HARVEST_FIRST: "harvest first"}.get(
        status_.drop.value, "?")
    fin = {YES: "yes", NO: "no"}.get(status_.finished.value, "?")
    needs = ", ".join(status_.finished.pending)
    if status_.finished.value == UNKNOWN:
        needs = "; ".join(x for x in (needs, "? " + _unknown_text(status_)) if x)
    return ("  ".join(who) + f"  ·  Drop: {drop}  ·  Finished: {fin}",
            f"Needs: {needs or 'nothing'}  ·  {_next_text(status_, keys)}")


def drop_confirm_lines(status_: AgentStatus) -> list:
    """At most three plain lines for a drop dialog: the drop fact, the
    processing fact, and what to do next."""
    fin = status_.finished
    if fin.value == YES:
        second = "Processing: finished"
    elif fin.value == NO:
        second = "Processing: not finished — needs " + ", ".join(fin.pending)
    else:
        second = "Processing: unknown — " + _unknown_text(status_)
        if fin.pending:
            second += "; also needs " + ", ".join(fin.pending)
    lines = [eligibility_text(status_), second]
    if status_.next.code not in ("none", "drop_ready"):
        lines.append(_next_text(status_, None))
    return lines
