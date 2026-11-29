"""sitrep_tui_directions.py - the Directions tab's read model (t2335_5). No Textual.

The store's directions (``sitrep_todo``: the records, their members, the
freshness the refresh computed) as the rows and details the TUI shows. Pure,
and never raises at render time: a direction record is agent-written text and a
freshness value or drift code may be one this version does not know -- it is
shown raw, never dropped.

* **Order.** ``direction_views`` follows ``sitrep_todo.known_directions``: the
  ranked directions by rank, then the unranked ones by slug. A direction that
  exists only through its members (no block, so no record) reads ``stale`` with
  ``never_summarized`` -- the refresh's own verdict for it (``no_record``).
* **Reasons.** ``REASON_TEXT`` is the ONE table of plain words for the refresh's
  drift codes (``sitrep_direction.VOCABULARY``; a test pins that every code has
  text).
* **The highlight set.** ``direction_task_ids`` is the set ``z`` sends to
  ``ait trails``, filtered through the trails launcher's OWN id validator
  (``agent_launch_utils.normalize_highlight_id``): the launcher refuses a whole
  set over one id outside its grammar, and the sitrep grammar is wider (a
  project name may hold capitals or dots).
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass

import agent_launch_utils as alu
import sitrep_todo as st
from sitrep_tui import sitrep_tui_model as model

#: Plain words for every drift code the refresh writes, in its own order
#: (``sitrep_direction.VOCABULARY``). An unknown code is shown raw.
REASON_TEXT = {
    "never_summarized": "never summarised",
    "baseline_too_large": "too many inputs to check",
    "baseline_unreadable": "the saved inputs could not be read",
    "check_incomplete": "the last check did not finish",
    "trail_unreadable": "a linked trail could not be read",
    "task_unreadable": "a task could not be read",
    "member_added": "item added",
    "member_closed": "item closed",
    "member_removed": "item removed",
    "task_completed": "task completed",
    "task_archived": "task archived",
    "task_deleted": "task deleted",
    "trail_stale": "trail drifted",
    "trail_new_version": "trail has a new version",
    "next_invalid": "next step no longer valid",
    "inputs_changed": "inputs changed",
}

#: The freshness word a row shows (`STALE` loud on purpose); unknown -> raw.
FRESHNESS_WORD = {"current": "current", "stale": "STALE", "unknown": "unknown"}

#: The pending item states (a baseline lists these members).
_PENDING = ("open", "unknown")


def reason_text(reason) -> str:
    """One drift reason ``(code, count, keys)`` in plain words: the code's text
    (raw for an unknown code), then its keys, and how many more causes share
    the code than the keys show. Never raises."""
    try:
        code, count, keys = reason
        keys = list(keys or [])
        count = int(count or 0)
    except Exception:  # noqa: BLE001 - a malformed reason is shown as text
        return str(reason)
    text = REASON_TEXT.get(code, str(code))
    if keys:
        text += ": " + ", ".join(str(k) for k in keys)
        if count > len(keys):
            text += f" (+{count - len(keys)} more)"
    elif count > 1:
        text += f" ({count})"
    return text


def freshness_word(freshness: str) -> str:
    return FRESHNESS_WORD.get(freshness, str(freshness))


@dataclass(frozen=True)
class DirectionView:
    """One direction as the TUI shows it (a snapshot of one store generation)."""
    slug: str
    rev: int              # 0: no rev (no block, or a not-yet-upgraded one)
    has_record: bool      # the direction has a block in the store
    title: str            # the record's title, else the slug (display only)
    record_title: str     # the record's own title ("" when none)
    rank: int             # 0: unranked
    freshness: str
    checked_at: str
    next: str
    summary: str
    drift: tuple          # ((code, count, (keys...)), ...)
    situation: tuple      # situation text lines
    trails: tuple         # linked trail handles
    pending: tuple        # member item nums in state open / unknown
    members: tuple        # every member item num

    @property
    def needs_attention(self) -> bool:
        return self.freshness != "current"


def direction_views(store: "st.TodoStore | None") -> list:
    """Every direction of ``store`` in display order. ``[]`` for no store."""
    if store is None:
        return []
    try:
        members = st.direction_members(store)
        slugs = st.known_directions(store)
    except Exception:  # noqa: BLE001 - render time
        return []
    out = []
    for slug in slugs:
        record = store.directions.get(slug)
        nums = tuple(members.get(slug, []))
        pending = tuple(n for n in nums if store.items[n].state in _PENDING)
        if record is None:
            out.append(DirectionView(
                slug=slug, rev=0, has_record=False, title=slug, record_title="",
                rank=0, freshness="stale", checked_at="never", next="", summary="",
                drift=(("never_summarized", 0, ()),), situation=(), trails=(),
                pending=pending, members=nums))
            continue
        out.append(DirectionView(
            slug=slug, rev=record.rev, has_record=True,
            title=record.title or slug, record_title=record.title,
            rank=record.rank, freshness=record.freshness,
            checked_at=record.checked_at or "never", next=record.next,
            summary=record.summary,
            drift=tuple((c, n, tuple(k)) for c, n, k in record.drift),
            situation=tuple(record.situation), trails=tuple(record.trails),
            pending=pending, members=nums))
    return out


def find_view(views: list, slug: str) -> "DirectionView | None":
    return next((v for v in views if v.slug == slug), None)


def needs_attention(views: list) -> bool:
    """Any direction that is not ``current`` (the tab's ``!`` mark)."""
    return any(v.needs_attention for v in views)


def current_rev(store: "st.TodoStore | None", slug: str) -> "int | None":
    """The rev ``slug`` has in ``store`` (0: no block), or None when the store
    no longer knows the direction at all."""
    if store is None:
        return None
    try:
        if slug not in st.known_directions(store):
            return None
    except Exception:  # noqa: BLE001
        return None
    record = store.directions.get(slug)
    return record.rev if record is not None else 0


# --- the highlight set (z) ---------------------------------------------------------

def _task_ref(ref: str) -> "str | None":
    """The task id an item ref names, as the sitrep grammar spells it
    (``12_3``, ``proj#12``), or None when the ref names no task."""
    ref = ref or ""
    m = st.LOCAL_REF_RE.match(ref)
    if m:
        return m.group(1)
    if st.XREF_RE.match(ref):
        return ref
    return st.parse_recover_ref(ref)


def direction_task_ids(store: "st.TodoStore | None", slug: str,
                       pending: "tuple | None" = None) -> tuple:
    """``(ids, unsendable)`` for ``slug``'s PENDING members, in member order.
    ``pending``: those members when the caller already has them (a
    ``DirectionView`` of the same store generation), so no membership scan
    runs again.

    ``ids``: the task ids the trails launcher accepts, in its wire form
    (``normalize_highlight_id``), duplicates collapsed. ``unsendable``: task
    refs the sitrep grammar accepts but the launcher refuses (``Mobile#42``,
    ``mobile.app#42``), kept as the ORIGINAL ref -- a project name is identity,
    never rewritten. A ref that names no task is skipped."""
    ids: list = []
    unsendable: list = []
    if store is None:
        return [], []
    if pending is None:
        try:
            nums = st.direction_members(store).get(slug, [])
        except Exception:  # noqa: BLE001
            return [], []
    else:
        nums = [n for n in pending if n in store.items]
    for n in nums:
        item = store.items[n]
        if item.state not in _PENDING:
            continue
        ref = _task_ref(item.ref)
        if ref is None:
            continue
        wire = alu.normalize_highlight_id(ref)
        if wire is None:
            if item.ref not in unsendable:
                unsendable.append(item.ref)
        elif wire not in ids:
            ids.append(wire)
    return ids, unsendable


def highlight_title(view: DirectionView) -> "str | None":
    """The title ``z`` sends with the highlight: the record's own title when
    the launcher's rule accepts it, else None. The display fallback (the slug)
    is never sent as a title -- a valid 121-character slug would break the
    120-character title rule; with no title the banner names the slug."""
    title = view.record_title
    return title if title and alu.valid_highlight_title(title) else None


# --- rows --------------------------------------------------------------------------

#: (heading, width) of the Directions tab's columns; the last takes the rest.
#: The rank column's width is the MINIMUM: ``rank_width`` widens it so every
#: rank keeps all its digits.
DIR_COLUMNS = (("#", 2), ("Fresh", 7), ("Checked", model.AGE_CELL_W),
               ("Items", 9), ("Next", 10), ("Direction", 0))
#: Indent of a row's second line (under the rank cell).
LINE2_INDENT = "   "


def _cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[:max(width - 1, 0)] + "…"


def rank_width(views) -> int:
    """The rank column's width for ``views``: the widest rank, at least the
    column's minimum. A rank is never cut."""
    ranks = [len(str(v.rank)) for v in views if v.rank]
    return max([DIR_COLUMNS[0][1], *ranks])


def _cells(values: tuple, rank_w: int = DIR_COLUMNS[0][1]) -> str:
    widths = [max(rank_w, DIR_COLUMNS[0][1])] + [w for _h, w in DIR_COLUMNS[1:-1]]
    fixed = [f"{_cut(value, width):<{width}}" for value, width in zip(values[:-1], widths)]
    return " ".join(fixed) + " " + values[-1]


def direction_header_text(rank_w: int = DIR_COLUMNS[0][1]) -> str:
    return _cells(tuple(heading for heading, _w in DIR_COLUMNS), rank_w)


def items_text(n: int) -> str:
    return f"{n} item" if n == 1 else f"{n} items"


def line2_text(view: DirectionView) -> str:
    """The second line: the first drift reason when STALE, else the summary."""
    if view.freshness == "stale" and view.drift:
        return reason_text(view.drift[0])
    return view.summary or "(no summary yet)"


def direction_row_text(view: DirectionView, now: _dt.datetime,
                       rank_w: int = DIR_COLUMNS[0][1]) -> str:
    """The two lines of one direction row (joined by a newline). Both are cut
    to one line by the list's CSS ellipsis, so the free text sits last.
    ``rank_w``: ``rank_width`` of the rows drawn together, so they align."""
    line1 = _cells((str(view.rank) if view.rank else "-",
                    freshness_word(view.freshness),
                    model.age_cell(view.checked_at, now),
                    items_text(len(view.pending)),
                    view.next or "—",
                    view.title), rank_w)
    return line1 + "\n" + LINE2_INDENT + line2_text(view)


def unassigned_text(n: int) -> str:
    return f"{items_text(n)} in no direction"
