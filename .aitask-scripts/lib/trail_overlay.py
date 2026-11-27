#!/usr/bin/env python3
"""Text of the `ait trails` highlight overlay (t2335_3) — pure, no widgets.

`ait trails --highlight` marks a set of trail members (a sitrep direction's
tasks) and what must land before them. This module turns a computed
``trail_critical_path.CriticalPath`` into what is put on screen: the marker
line of each card and the one-row banner. The widgets that show them live in
``board/board_trail_view.py`` (the card mixin) and ``board/trails_app.py`` (the
banner row); the session state and its lifecycle in
``board/board_trail_screen.py``.

Base layer: ``rich`` for cell widths only, no TUI import
(``tests/test_no_lib_to_tui_import.sh``).
"""
from __future__ import annotations

import os
import sys

from rich.text import Text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cross_repo_notation import parse_ref  # noqa: E402
from trail_critical_path import (  # noqa: E402
    R_BLOCKED, R_IN_PROGRESS, R_LANDED, R_NEXT, R_ON_HOLD, R_RELEASED,
    R_UNRESOLVED, R_UNVERIFIED, REASON_BUNDLED, HighlightNode,
)


def _canonical(ref) -> str:
    """``<project>#<id>`` for a parseable ref, else its raw text (the rule of
    ``board_trail_view.canonical_trail_ref``)."""
    parsed = parse_ref(str(ref or ""))
    return f"{parsed[0]}#{parsed[1]}" if parsed else str(ref or "")


# The markers are a glyph plus a text attribute, distinct from the
# classification glyphs (◆ ▲ ● ⇄ ○) and the status glyphs (✔ ⚠ 🌐 ↗ 👻):
#
#     ★  highlighted          bold, heavy idle border
#     »  on the critical path bold
#     ›  advisory predecessor italic

OVERLAY_HIGHLIGHT = "highlight"
OVERLAY_PATH = "path"
OVERLAY_ADVISORY = "advisory"
OVERLAY_GLYPHS = {OVERLAY_HIGHLIGHT: "★", OVERLAY_PATH: "»",
                  OVERLAY_ADVISORY: "›"}

#: Freshness of the advice, from the session's drift verdict.
FRESH_CURRENT = "current"
FRESH_STALE = "stale"
FRESH_UNKNOWN = "unknown"
FRESH_CHECKING = "checking"


def overlay_freshness(drift) -> str:
    """The advice's freshness from a session's ``drift`` (``(verdict,
    reasons)`` or None while the check runs)."""
    if drift is None:
        return FRESH_CHECKING
    if drift[0] == "CURRENT":
        return FRESH_CURRENT
    if drift[0] == "STALE":
        return FRESH_STALE
    return FRESH_UNKNOWN


def _overlay_short_ref(ref: str, local_project: str) -> str:
    """``t12`` for a local ref, the full ``proj#12`` otherwise."""
    project, sep, task_id = str(ref).partition("#")
    if sep and local_project and project == local_project:
        return f"t{task_id}"
    return str(ref)


def _overlay_next_qualifiers(freshness: str, rechecking: bool) -> list:
    quals = []
    if freshness == FRESH_STALE:
        quals.append("trail stale")
    elif freshness == FRESH_UNKNOWN:
        quals.append("freshness unknown")
    elif freshness == FRESH_CHECKING:
        quals.append("checking…")
    if rechecking:
        quals.append("rechecking cross-repo")
    return quals


def _overlay_readiness_note(node, result, freshness: str, local_project: str,
                            *, highlighted: bool) -> str:
    """The readiness half of a card's overlay line. Total over the readiness
    values; every value has its own words."""
    ready = node.readiness
    if ready == R_LANDED:
        return "landed"
    if ready == R_RELEASED:
        return ("cleared for dependents, awaiting landing" if highlighted
                else "awaiting landing")
    if ready == R_UNRESOLVED:
        return f"unresolved ({node.reason or 'unknown'})"
    if ready == R_BLOCKED:
        text = (f"blocked by {len(node.blockers)}" if highlighted
                else "blocked")
        bundled = [edge[1] for edge in result.blocked_by
                   if edge[0] == node.ref and edge[4] == REASON_BUNDLED]
        if bundled:
            text += (f" · {_overlay_short_ref(bundled[0], local_project)} "
                     "unresolved (bundled)")
            if len(bundled) > 1:
                text += f" +{len(bundled) - 1}"
        return text
    if ready == R_UNVERIFIED:
        return "readiness unverified (cross-repo)"
    if ready == R_IN_PROGRESS:
        return "in progress"
    if ready == R_ON_HOLD:
        return f"on hold ({node.status or 'no status'})"
    if ready == R_NEXT:
        quals = _overlay_next_qualifiers(freshness, node.rechecking)
        return f"next? ({'; '.join(quals)})" if quals else "next"
    return str(ready)


def overlay_for_entry(ref, result, *, highlight=(), freshness=FRESH_CURRENT,
                      label: str = "direction", local_project: str = ""):
    """``(kind, note)`` for the card of member ``ref``.

    ``result`` is the session's ``CriticalPath``, or None while the task
    states are being resolved — then only the highlight itself is known, so a
    highlighted card carries the bare marker and no card carries a path or
    readiness claim. ``highlight`` is the set of canonical highlighted refs."""
    ref = _canonical(ref)
    glyph = OVERLAY_GLYPHS[OVERLAY_HIGHLIGHT]
    if result is None:
        if ref in highlight:
            return OVERLAY_HIGHLIGHT, f"{glyph} {label}"
        return "", ""
    node = result.node(ref)
    if isinstance(node, HighlightNode):
        note = _overlay_readiness_note(node, result, freshness, local_project,
                                       highlighted=True)
        return OVERLAY_HIGHLIGHT, f"{glyph} {label} · {note}"
    if node is not None:
        note = _overlay_readiness_note(node, result, freshness, local_project,
                                       highlighted=False)
        return OVERLAY_PATH, f"{OVERLAY_GLYPHS[OVERLAY_PATH]} critical path · {note}"
    if any(row[0] == ref for row in result.advisory):
        return (OVERLAY_ADVISORY,
                f"{OVERLAY_GLYPHS[OVERLAY_ADVISORY]} advisory predecessor")
    return "", ""


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def overlay_banner_segments(*, title: str, direction: str, shown: int,
                            total: int, result, freshness: str,
                            local_project: str = "",
                            pending_note: str = "resolving task states…"
                            ) -> tuple:
    """``(head label, head value, fixed, optional)`` for the overlay banner.

    ``fixed`` segments are never shed (the highlighted count, with the
    truncation note); ``optional`` ones are shed from the right."""
    glyph = OVERLAY_GLYPHS[OVERLAY_HIGHLIGHT]
    if title:
        label, value = f"{glyph} direction: ", title
    elif direction:
        label, value = f"{glyph} direction: ", direction
    else:
        label, value = f"{glyph} highlight", ""
    count = f"{shown} highlighted"
    if total > shown:
        count += f" (showing {shown} of {total})"
    fixed = [count]
    optional = []
    if result is None:
        optional.append(pending_note)
    else:
        if result.path:
            optional.append(f"{OVERLAY_GLYPHS[OVERLAY_PATH]} "
                            f"{len(result.path)} on the critical path")
        if result.advisory:
            optional.append(f"{OVERLAY_GLYPHS[OVERLAY_ADVISORY]} "
                            f"{len(result.advisory)} advisory")
        if result.outside:
            optional.append(f"{len(result.outside)} outside the trail "
                            "(not followed)")
        blocked = sum(1 for row in result.cross_repo if row[3])
        if blocked:
            optional.append(_plural(blocked, "cross-repo blocker")
                            + " (not followed)")
        if result.not_in_trail:
            optional.append(f"{len(result.not_in_trail)} not in trail")
        if result.unresolved:
            optional.append(f"{len(result.unresolved)} unresolved")
        if result.checking:
            optional.append("checking "
                            + _plural(len(result.checking),
                                      "cross-repo prerequisite") + "…")
        if result.rechecking:
            optional.append("rechecking "
                            + _plural(len(result.rechecking),
                                      "cross-repo prerequisite") + "…")
        if result.next_actionable:
            refs = [_overlay_short_ref(r, local_project)
                    for r in result.next_actionable]
            names = ", ".join(refs[:2])
            if len(refs) > 2:
                names += f" +{len(refs) - 2}"
            rechecking = any(result.node(r).rechecking
                             for r in result.next_actionable)
            quals = _overlay_next_qualifiers(freshness, rechecking)
            if freshness == FRESH_STALE:
                quals[0] = "trail stale — R refreshes"
            if quals:
                mark = "next" if quals == ["trail stale — R refreshes"] else "next?"
                optional.append(f"{mark} {names} ({'; '.join(quals)})")
            else:
                optional.append(f"next {names}")
    optional.append("h clears")
    return label, value, fixed, optional


#: Cells a direction title keeps before any count is shed.
OVERLAY_TITLE_MIN_CELLS = 8


def overlay_banner_text(width: int, **kwargs) -> str:
    """The overlay banner, fitted to ``width`` cells (0 = unknown, no fit).

    The title is elided first (down to ``OVERLAY_TITLE_MIN_CELLS``); then the
    optional segments are shed from the right. The highlighted count — and
    the "(showing N of M)" note with it — is never shed."""
    label, value, fixed, optional = overlay_banner_segments(**kwargs)

    def compose(shown_value: str, opts) -> str:
        return " · ".join([label + shown_value] + fixed + list(opts))

    def cells(text: str) -> int:
        return Text(text).cell_len

    full = compose(value, optional)
    if not width or cells(full) <= width:
        return full
    opts = list(optional)
    while True:
        if value:
            room = width - cells(compose("", opts))
            if room >= cells(value):
                return compose(value, opts)
            keep = max(room, min(OVERLAY_TITLE_MIN_CELLS, cells(value)))
            if keep < cells(value):
                elided = _elide_cells(value, keep)
                if cells(compose(elided, opts)) <= width:
                    return compose(elided, opts)
        elif cells(compose("", opts)) <= width:
            return compose("", opts)
        if not opts:
            short = (_elide_cells(value, min(OVERLAY_TITLE_MIN_CELLS,
                                             cells(value))) if value else "")
            return compose(short, [])
        opts.pop()


def _elide_cells(text: str, keep: int) -> str:
    """``text`` cut to ``keep`` cells, ending in ``…`` when it was cut."""
    if Text(text).cell_len <= keep:
        return text
    out = Text(text)
    out.truncate(max(keep - 1, 0))
    return out.plain + "…"


def overlay_safe_text(text: str) -> str:
    """Display form of untrusted single-line text: control characters become
    U+FFFD (the value itself is kept as received)."""
    return "".join("\ufffd" if (ord(ch) < 32 or ord(ch) == 127) else ch
                   for ch in str(text))
