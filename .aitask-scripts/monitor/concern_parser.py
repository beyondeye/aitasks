"""Parse the shadow agent's structured concern block from a captured pane.

The shadow agent (``aitask-shadow`` skill) emits a fenced, machine-parseable
block of plan concerns alongside its human-readable list. Minimonitor captures
the shadow pane and uses this module to extract those concerns for the
concern-picker modal (t1037).

This module is **pure**: no tmux, no Textual, no I/O. It operates only on the
already-cleaned capture text produced by ``aitask_shadow_capture.sh``.

The capture handed in **must be wrap-joined** (``tmux capture-pane -J`` or
equivalent): the parser rejoins continuation lines onto a concern body with the
intra-token heuristic in :func:`_join_sep` (a space, except after a break inside
a token such as ``follow-`` / ``up``). That heuristic is calibrated only for
agent-emitted breaks, which fall at spaces or after token punctuation. Raw
soft-wrap splits a long line mid-word wherever the column runs out, and no join
rule can reconstruct that. The capture path (minimonitor, t1037_4) owns the
join; see ``.claude/skills/aitask-shadow/concern-format.md``.

Format (single source of truth: ``.claude/skills/aitask-shadow/concern-format.md``)::

    ===AITASK-CONCERNS===
    Round: 2 @ 2026-08-11T14:03:27Z
    - [high | Step 7 ownership guard] The guard re-runs aitask_pick_own.sh which
      double-commits when the lock was already held.
    - [medium | parser module] Multi-block accumulation is undefined.
    ===END-CONCERNS===

- ASCII sentinel fences — survive tmux capture, do not collide with markdown
  code fences.
- One concern per ``- [priority | region] body`` marker. The leading ``- ``
  (dash + space) is **mandatory**: tmux soft-wrapping never prefixes a
  continuation line with it, so a wrapped body line — even one containing
  bracket- or ``key=value``-looking text — can never be misread as a new item.
  The parser also accepts ``• `` (U+2022) in the dash's place: Codex CLI's
  markdown renderer rewrites the producer's ``- `` to it (t1892). The accepted
  glyphs are the closed, measured set in ``_MARKER_GLYPHS``, and a block uses
  **one** of them — that of its first row that yields an item — so a row led
  by the other glyph
  (a wrapped quotation) stays body text. Any other marker-looking row is
  reported by :func:`unrecovered_markers`, never parsed.
- A marker whose brackets a renderer **stripped** (OpenCode 1.18.34 renders
  ``- [medium | r] body`` as ``- medium | r body``) cannot be parsed — its
  region/body boundary is gone — and is reported by
  :func:`unrecovered_markers` instead (t1908). OpenCode shadows avoid it at
  the source by code-spanning the marker (`` - `[medium | r]` body ``), which
  that renderer displays as the canonical row.
- A marker whose ``[priority | region]`` bracket was split across rows by an
  agent TUI's own hard-wrap is rejoined, bounded to
  ``_MAX_MARKER_JOIN_ROWS`` following rows (t1167). Within that envelope
  ``priority`` and ``body`` are exact and ``region`` is best-effort; a wider
  split is still dropped. The producer-side short-region rule remains the
  primary defense — see ``concern-format.md``.
- ``priority`` is normalized case-insensitively to {high, medium, low}; an
  unknown value degrades to ``low`` (the item is never dropped).
- A region-less marker (``- [medium] body``) parses with an empty ``region``
  instead of being swallowed as a wrap continuation (t1274).
- ``concern_id`` is **derived** from the start of the region (``2a rec label``)
  and is a display label, never a key: it may repeat, skip or be missing.
  ``region`` keeps it as emitted. Whether a leading number is an id is decided
  per block (:func:`_id_flags`). An id written outside the bracket is recovered
  only where the row cannot be wrapped prose, and reported otherwise.
- ``disposition``, ``verdict``, ``improves``, ``worsens`` and ``effort`` are
  **derived**, not marker fields: they are read from the terminal
  ``Disposition: … Verified: … Improves: … Worsens: … Effort: …`` run the
  producer appends to the body — to the concern's *own* text, which ends before
  a reported marker row that follows a finished trailer (``own_length``), so
  that row's trailer never replaces the concern's. The last three are the
  **impact vector**
  (t1636_2) — a signed delta over the closed dimension vocabulary in
  ``concern_dimensions``, plus a separate one-time-cost scalar — and
  ``improves`` / ``worsens`` distinguish an absent sentence (``None``, not
  priced) from ``Worsens: nothing.`` (``()``, priced as nothing). Deriving them
  from the body means the ``[priority | region]`` bracket is untouched and every
  block emitted before they existed keeps parsing identically. ``body`` itself
  is left canonical so :func:`build_clipboard_payload` forwards the trailer
  intact; display surfaces call :meth:`Concern.display_body`.
- **Round header (t1159_1):** the first line inside the fences is
  ``Round: <N> @ <ISO-8601-UTC-seconds>Z``, read by :func:`parse_block_meta`.
  It sits in the one slot the item scanner already drops (a non-marker line
  before the first item), so every concern-yielding entry point is unaffected;
  it deliberately perturbs :func:`concern_block_signature`. A **metadata-only**
  block (fences + header, no items) records a clean round;
  :func:`has_concern_block` stays False for it and the strict
  :func:`is_metadata_only_block` certifies it (complete fence + exactly the
  header). Absent header = pre-t1159_1 block, byte-identical behavior
  everywhere.
- **Last block wins:** when several blocks are present, only the most recent
  one is parsed (a re-issued review supersedes an earlier one).

Three strictness tiers over two capture shapes. The concern-yielding entry
points share :func:`_last_block_region`, diverging on ``require_close``
(forgiving readers pass ``False``, the strict trigger ``True``); the signature
tier shares it too but consumes a *different capture shape* and never yields
concerns:

=============================== ============================== ==========================================
Entry point                     Input shape                    Purpose
=============================== ============================== ==========================================
:func:`parse_concerns`          wrap-joined, ANSI-free (``-J``) **forgiving** — the *explicit* user action
                                                               (picker hotkey): parses the newest block to
                                                               EOF even if its closing fence was truncated
                                                               from scrollback.
:func:`has_concern_block`       wrap-joined, ANSI-free (``-J``) **strict** trigger for the UI *auto-offer*:
                                                               the newest opening fence must have its own
                                                               closing fence after it and yield >=1 concern,
                                                               so the picker is never offered for an
                                                               incomplete, empty, or malformed block.
:func:`concern_block_signature` **raw tick capture**            **trigger only** — a reflow-stable equality
                                (``-p -e``, NOT wrap-joined,    token over data the refresh tick already
                                ANSI-bearing)                   holds, so N agents can be badged at zero
                                                               extra tmux traffic. Never parsed into
                                                               forwardable concerns.
:func:`unrecovered_markers`     wrap-joined, ANSI-free (``-J``) **report** — the marker-looking lines the
                                                               same (forgiving) region yielded no concern
                                                               for, so the picker can say how many items
                                                               were lost instead of degrading silently.
:func:`block_region`            wrap-joined, ANSI-free (``-J``) **display only** — the same (forgiving)
                                                               region's text, verbatim, so a human can read
                                                               what the parser could not use (t1293). Never
                                                               parsed into forwardable concerns.
:func:`parse_block_meta`        wrap-joined, ANSI-free (``-J``) **metadata** — the same (forgiving) region's
                                                               round header, as a :class:`BlockMeta`, or
                                                               ``None`` when absent (t1159_1). Never yields
                                                               concerns; fail-open on malformed headers.
:func:`read_raw_concerns`       **raw tick capture + the        **display count and round identity only**
                                pane's width** (``-p -e``,     (t2526) — soft wraps are rebuilt by
                                NOT wrap-joined, ANSI-bearing) :func:`rejoin_soft_wraps`, then the newest
                                                               block is COUNTED the way the picker counts.
                                                               Never yields ``Concern`` objects, so nothing
                                                               it reads can be forwarded.
=============================== ============================== ==========================================
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from typing import NamedTuple

try:
    from .ansi_utils import strip_ansi
except ImportError:  # imported flat (tests put MONITOR_DIR on sys.path)
    from ansi_utils import strip_ansi  # noqa: E402

# The closed impact-vector vocabulary (t1636_1). Imported as a plain sibling,
# with the same relative-then-flat fallback as `ansi_utils` above: that module
# has its own purity contract (no I/O, no sys.path insertion, no third-party
# imports), so pulling it in does not cost this module its own.
try:
    from .concern_dimensions import dimensions_pipe, normalize_magnitude
except ImportError:  # imported flat (tests put MONITOR_DIR on sys.path)
    from concern_dimensions import (  # noqa: E402
        dimensions_pipe,
        normalize_magnitude,
    )

_OPEN = "===AITASK-CONCERNS==="
_CLOSE = "===END-CONCERNS==="

#: The one timestamp shape producers are told to emit, shell-sourced with
#: ``date -u +%Y-%m-%dT%H:%M:%SZ``. Used for BOTH parsing and the canonical
#: round-trip check in :func:`parse_reviewed_at_epoch`, so the strictness check
#: can never drift from the grammar it enforces (t1493).
_REVIEWED_AT_FMT = "%Y-%m-%dT%H:%M:%SZ"

# Narrowest pane width at which the sentinels are guaranteed not to soft-wrap.
# They are 21 (`_OPEN`) and 18 (`_CLOSE`) chars; below this a fence can be split
# across rows and `concern_block_signature` — which reads a NON-wrap-joined
# capture — stops seeing the block at all. Exported so the caller can fall back
# to an authoritative `-J` capture for such panes rather than read the `None` as
# "no concerns" (t1216_1; the same class of silent false negative as t1187).
_SENTINEL_SAFE_COLS = 24

# Item-marker glyphs the parser ACCEPTS: a closed set of MEASURED values only.
# The producer always emits "- "; an agent TUI's markdown renderer may rewrite
# it before tmux ever sees the row.
#   "-"  canonical — what every producer emits
#   "•"  U+2022 BULLET — Codex CLI's renderer rewrites "- " to "• " (t1892,
#        measured on codex-cli 0.160.0)
# A leading marker glyph is MANDATORY — collision hardening: a wrapped
# continuation line never carries one, so it can never start a spurious concern.
#
# ONE GLYPH PER BLOCK. A renderer rewrites every list item of a block the same
# way, so the glyph of the block's first row that YIELDS an item is the block's
# marker glyph (`_block_glyph` — a malformed leading row does not count) and
# only rows carrying THAT glyph start items. A row led by
# the other accepted glyph is body text — e.g. a wrapped quotation of
# `• [high | example] …` inside a dash-marked block, or of `- [ … ]` inside a
# Codex block — and stays a continuation (reported by `_MARKER_LIKE`, never
# removed). Without this rule, accepting the bullet would let a quoted bullet in
# an ordinary dash block start a spurious concern that the dash-only parser
# never produced. Add a glyph here only after observing it live.
_MARKER_GLYPHS = "-•"
_GLYPH = f"(?P<glyph>[{re.escape(_MARKER_GLYPHS)}])"

# Any single non-word, non-space, non-bracket glyph: the glyph class of
# `_MARKER_LIKE` (below), and of the `*_ANY` item shapes that decide where a
# split-marker rejoin must stop. Accepting a glyph is a separate, narrower
# question (`_GLYPH`).
_ANY_GLYPH = r"[^\w\s\[\]]"

# The item grammar after the glyph, shared by the accepted-glyph shapes and
# their any-glyph twins so the two can never disagree about what an item is.
_ITEM_TAIL = r"\s+\[\s*(?P<priority>\w+)\s*\|\s*(?P<region>[^\]]*)\]\s*(?P<body>.*)$"
_ITEM_NO_REGION_TAIL = r"\s+\[\s*(?P<priority>high|medium|low)\s*\]\s*(?P<body>.+)$"

_ITEM = re.compile(rf"^\s*{_GLYPH}{_ITEM_TAIL}")

# A marker that omits the `| region` half entirely: `- [medium] body`. Tried only
# after `_ITEM` fails. Without this the row is neither an item nor (because it
# contains `]`) a split-marker candidate, so it falls through to continuation
# handling and is silently APPENDED to the previous concern's body — or dropped
# outright when it is the first item in the block (t1274).
#
# The priority alternation is deliberately the CLOSED vocabulary, not `\w+`.
# `_ITEM` can afford `\w+` because the `|` separator already makes the shape
# unmistakable; without that separator a permissive class would let an ordinary
# wrapped body line (`- [see below] …`) start a spurious concern, breaking the
# collision-hardening guarantee the whole format rests on.
_ITEM_NO_REGION = re.compile(rf"^\s*{_GLYPH}{_ITEM_NO_REGION_TAIL}", re.IGNORECASE)

# The same two shapes in ANY marker-looking glyph. They never accept anything:
# they only answer "is this row an item in its own glyph?" for the split-join
# boundary (`_yield_table`), so a following item in a glyph the parser does not
# accept (`◦ [high | next] …`) ends a rejoin instead of being swallowed into the
# region (t1897). `— [reference] …` matches neither (no `|`, not a priority
# word), so a punctuation-led region fragment still rejoins.
_ITEM_ANY = re.compile(rf"^\s*(?P<glyph>{_ANY_GLYPH}){_ITEM_TAIL}")
_ITEM_NO_REGION_ANY = re.compile(
    rf"^\s*(?P<glyph>{_ANY_GLYPH}){_ITEM_NO_REGION_TAIL}", re.IGNORECASE
)

# A row that *starts* an accepted item marker, any accepted glyph. Read through
# :func:`_starts_item`, which also applies the one-glyph-per-block rule. Used to
# detect a marker whose bracket was split across rows by an agent TUI's own
# hard-wrap, and to stop that rejoin at the next item (t1167).
_MARKER_START = re.compile(rf"^\s*{_GLYPH}\s+\[")

# Any row that LOOKS like a list-marker item: one non-word, non-space,
# non-bracket glyph, whitespace, "[". Deliberately wider than `_GLYPH` and
# REPORT-ONLY: it never yields a concern and never steers parsing — it only
# names a marker-looking row the parser could not use, so a renderer rewriting
# the marker to an unmeasured glyph is REPORTED rather than silently swallowed
# (t1892; the report used to require the dash and went blind exactly there).
# Never use it as the split-join stop: a region fragment may itself start with
# punctuation (`— [reference] …`) and must stay joinable. The stop is the
# narrower `_yield_table` boundary, which needs a whole item in the row's own
# glyph (t1897).
_MARKER_LIKE = re.compile(rf"^\s*{_ANY_GLYPH}\s+\[")

# A marker whose brackets a renderer STRIPPED: OpenCode 1.18.34 removes the
# `[`/`]` of every bracket span, so `- [medium | region] body` arrives as
# `- medium | region body` and `- [low] body` as `- low body` (measured live,
# t1899/t1908). REPORT-ONLY, like `_MARKER_LIKE`: without its brackets the
# region/body boundary is gone, so such a row is never parsed — it is only
# named, so the automatic paths stop being silent about it (t1908). The
# priority is the closed vocabulary for the same reason `_ITEM_NO_REGION` uses
# it. Accepted false positive: a wrapped body row that happens to begin
# `- high …` / `- low …` is reported while staying in its concern's body.
_BRACKETLESS_LIKE = re.compile(
    rf"^\s*{_ANY_GLYPH}\s+(?:high|medium|low)(?:\s*\||\s+\S)", re.IGNORECASE
)

# `_MARKER_LIKE` with the glyph captured: the row starts a marker-looking item
# in some glyph. Read by the split-join boundary, never by acceptance.
_MARKER_START_ANY = re.compile(rf"^\s*(?P<glyph>{_ANY_GLYPH})\s+\[")


# -- Concern ids --------------------------------------------------------------
#
# Producers open every region with the concern's id: `[high | 2a rec label]`.
# The id is a LABEL for the reader, never a key: nothing selects, stores or
# forwards by it, so a wrong, missing or repeated id costs readability only.
#
# 1-99 with one optional letter. The bound and the mandatory whitespace after
# it are what keep `404 handling`, `3-way merge` and `2,5 label` plain text.
_ID_CORE = r"[1-9][0-9]?[A-Za-z]?"
# Near misses are read as the id they obviously mean: `#3`, `3.`, `3a:`, `(4)`.
_ID_TOKEN = rf"[#(]?(?P<cid>{_ID_CORE})[).:]?"
_REGION_ID = re.compile(rf"^\s*{_ID_TOKEN}(?:\s+|$)")

# The verdict tag `>ct` writes right after the id (`2a rec label`).
_TRIAGE_TAG = re.compile(r"^(?:rec|swap|drop|ask)\b", re.IGNORECASE)

# The label line `>ct` prints directly above its block. Matched at the END of
# the text before the fence, so it also holds when a renderer reflowed the
# label onto the fence's own row.
_TRIAGE_LABEL = re.compile(r"(?:^|\W)Review:\s+concern triage\W*$")

#: The label each review producer writes directly above its block, as listed in
#: ``.claude/skills/aitask-shadow/concern-format.md``. The triage label is not
#: one of them: a triage re-emits a block, it does not review.
REVIEW_LABELS = (
    "plan challenge", "plan assumptions", "error diagnosis", "implementation",
)
_REVIEW_LABEL = re.compile(
    r"(?:^|\W)Review:\s+(" + "|".join(REVIEW_LABELS) + r")\W*$")

_CLOSED_PRIORITY = r"(?P<priority>high|medium|low)"

# `- [5 | high | label] body`: the id written as a field of its own, before the
# priority. Read as a canonical marker it would lose both — priority `5` is
# unknown, so it degrades to `low`, and the real one ends up in the region.
_ID_FIRST_FIELD = re.compile(
    rf"^(?P<lead>\s*{_ANY_GLYPH}\s+\[)\s*{_ID_TOKEN}\s*\|\s*{_CLOSED_PRIORITY}\s*\|\s*",
    re.IGNORECASE,
)

# The id written BEFORE the bracket: `- 5 [high | label] body`, or with its own
# punctuation in the dash's place, `5. [high | label] body`. A complete row of
# this shape may start an item, but only under the rule in `_scan_items`: the
# same characters also occur as a wrapped quotation inside a body.
_ID_OUTSIDE = re.compile(
    rf"^\s*(?:(?P<glyph>{_ANY_GLYPH})\s+{_ID_TOKEN}|(?P<bare>{_ID_CORE})[).])"
    rf"\s*\[\s*{_CLOSED_PRIORITY}\s*(?:\|\s*(?P<region>[^\]]*))?\]\s*(?P<body>.*)$",
    re.IGNORECASE,
)
# Any row that LOOKS like one, usable or not. REPORT-ONLY (and a stop for a
# split rejoin), never an item by itself. Behind a list glyph or a punctuated id
# (`2.`, `(2)`) the bracket may hold an unknown priority, or break off right
# after `[` or after the priority. A bare number is ordinary prose far more
# often (`5 [items] remain`), so it needs a known priority. Accepted false
# positive: a wrapped body row that begins `2. [a | b]` is reported while
# staying in its concern's body.
_ID_OUTSIDE_LIKE = re.compile(
    rf"^\s*(?:"
    rf"(?:{_ANY_GLYPH}\s+[#(]?{_ID_CORE}[).:]?|[#(]{_ID_CORE}[).:]?|{_ID_CORE}[).:])"
    rf"\s*\[\s*(?:\w*\s*(?:\||$)|(?:high|medium|low)\s*\])"
    rf"|{_ID_CORE}\s*\[\s*(?:high|medium|low)\s*(?:[|\]]|$)"
    rf")",
    re.IGNORECASE,
)


def _looks_like_marker(row: str) -> bool:
    """True for a row shaped like a marker, usable or not.

    The one definition of a REPORTED row, shared by :func:`_scan_items` and
    :func:`rejoin_soft_wraps` so the picker and the card see the same rows.
    """
    return bool(_MARKER_LIKE.match(row) or _BRACKETLESS_LIKE.match(row)
                or _ID_OUTSIDE_LIKE.match(row))


def split_region_id(region: str) -> "tuple[str, str]":
    """``(id, rest)`` for a region that starts with an id, else ``("", region)``.

    Purely syntactic: whether the number really is an id depends on the block
    around it — see :func:`_id_flags`. The id is normalized for display and
    comparison (``#3`` -> ``3``, ``4A`` -> ``4a``).
    """
    m = _REGION_ID.match(region)
    if m is None:
        return "", region
    return m.group("cid").lower(), region[m.end():].strip()


def _canonical_marker(line: str) -> str:
    """Rewrite ``- [5 | high | label`` to ``- [high | 5 label``.

    Applied to every row, and again to a rejoined marker, whose separators may
    have been on different rows.
    """
    m = _ID_FIRST_FIELD.match(line)
    if m is None:
        return line
    # rstrip: a row that breaks right after the separator gets its space back
    # from the rejoin.
    return (f"{m.group('lead')}{m.group('priority')} | {m.group('cid')} "
            f"{line[m.end():]}").rstrip()


def _id_flags(regions: "list[str]", certain: "list[bool]", triage: bool) -> "list[bool]":
    """For each row of a block: is the number its region starts with an id?

    One decision for the whole block, because a single row cannot tell an id
    from a label that happens to start with a number (``2 phase commit``).
    Strongest evidence first:

    1. a ``>ct`` block (``triage``): that producer numbers every row;
    2. more than half of the rows start with a number, and at least two do;
    3. at least half do, and one of them is certain on its own: a verdict tag
       follows it, the block's first row is a plain ``1``, or the id was
       recovered from a malformed marker (``certain``).

    Otherwise nothing is an id and the block displays as it always has.
    """
    split = [split_region_id(region) for region in regions]
    found = [bool(cid) for cid, _ in split]
    count = sum(found)
    if not count:
        return found
    if triage or (count >= 2 and 2 * count > len(found)):
        return found
    strong = split[0][0] == "1" or any(
        cid and (sure or _TRIAGE_TAG.match(rest))
        for (cid, rest), sure in zip(split, certain)
    )
    if strong and 2 * count >= len(found):
        return found
    return [False] * len(found)


def _yield_table(lines: list[str]) -> list[bool]:
    """For every row: does it, read in its OWN glyph, yield an item?

    A row does when it is a complete one-row item (:data:`_ITEM_ANY` /
    :data:`_ITEM_NO_REGION_ANY`), or when its split rejoin succeeds in
    **probe** mode (see :func:`_join_split_marker`). This is the one definition
    of "a genuine item starts here, whatever the block's glyph turns out to
    be". It is shared by the glyph choice (:func:`_block_glyph`) and by every
    split rejoin's boundary test, probe and scan alike, so a valid next item
    that itself needs split recovery counts as a boundary exactly like a
    one-row one. A non-parseable fragment (``• [reference] body`` — it
    contains ``]``, so it is no split candidate either) never counts.

    It covers **every marker-looking glyph**, not only the accepted ones
    (t1897): an item in a glyph the parser does not accept (``◦ [high | next]
    …``, one-row or split) is still an item, never a region fragment, so a
    rejoin must stop at it rather than fabricate a concern out of two. Whether
    a yielding row is *accepted* is decided separately, by
    :func:`_block_glyph`.

    **Iterative, back to front — never recursive.** A row's probe consults only
    the rows *after* it (at most :data:`_MAX_MARKER_JOIN_ROWS` of them), so
    filling the table from the last row backwards means every answer a probe
    needs is already computed. The cost is O(rows × _MAX_MARKER_JOIN_ROWS) with
    constant stack depth. A recursive "does the next row yield an item?" is
    bounded per join but chains across a whole run of alternating-glyph unclosed
    markers, and overflowed the stack on a capture the monitor's deep retry
    supports (t1892 review).
    """
    yields = [False] * len(lines)
    for i in range(len(lines) - 1, -1, -1):
        line = lines[i]
        m = _MARKER_START_ANY.match(line)
        if m is None:
            continue
        if _ITEM_ANY.match(line) or _ITEM_NO_REGION_ANY.match(line):
            yields[i] = True
        elif "]" not in line:
            yields[i] = _join_split_marker(
                lines, i, m.group("glyph"), boundary=yields
            )[0] is not None
    return yields


def _block_glyph(lines: list[str], yields: list[bool]) -> str | None:
    """The block's marker glyph: the glyph of its first ACCEPTED row that YIELDS
    an item.

    The table answers for every marker-looking glyph; only a row in an accepted
    glyph (:data:`_MARKER_START`) can fix the block's glyph, so an item in an
    unaccepted glyph is a boundary but never a concern.

    Merely *looking* like a marker is not enough to fix the glyph: a malformed
    leading row (``• [ | bad] …``, an unclosed ``• [medium | …``) must not pick
    a glyph that then demotes every later, valid item to body text, or lets a
    split rejoin swallow it. So a candidate row counts only when its
    :func:`_yield_table` entry holds. Its probe stops at every *genuine* next
    item — a row in the candidate's own glyph, or an opposite-glyph row that
    itself yields an item, one-row or split — so it never crosses a later item
    to manufacture one. A non-parseable opposite-glyph fragment such as
    ``• [reference] body`` is not a next item, so it is rejoined into the
    region exactly as before t1892.

    When no row yields an item, the glyph of the first :data:`_ID_OUTSIDE` row
    is used, so a block whose every id sits outside its bracket is readable.

    ``None`` otherwise: every marker-looking row is reported by
    :data:`_MARKER_LIKE`.
    """
    for line, ok in zip(lines, yields):
        m = _MARKER_START.match(line) if ok else None
        if m:
            return m.group("glyph")
    # Every marker has its id outside the bracket (`- 5 [high | …`): the glyph
    # is still the block's own, it just never led a canonical marker.
    for line in lines:
        m = _ID_OUTSIDE.match(line)
        if m and m.group("glyph") and m.group("glyph") in _MARKER_GLYPHS:
            return m.group("glyph")
    return None


def _starts_item(line: str, glyph: str | None) -> bool:
    """True when ``line`` starts an item marker in the block's own ``glyph``."""
    m = _MARKER_START.match(line)
    return m is not None and m.group("glyph") == glyph

# Max continuation rows joined to close a split bracket, so a marker spans at
# most _MAX_MARKER_JOIN_ROWS + 1 = 3 rows. At the ~55-column width where the
# failure was observed that covers ~165 chars of marker — a region of ~150
# chars, roughly 5x the producer's 30-char short-region rule and 3x the 53-char
# region that actually broke. Deliberately generous rather than tight: it exists
# only to absorb producer violations of that rule, while staying narrow enough
# that over-joining (the sole new risk) stays implausible. A wider split is
# still dropped — that is the accepted, documented limit, and the producer-side
# short-region rule remains the primary defense.
_MAX_MARKER_JOIN_ROWS = 2

_VALID = {"high", "medium", "low"}

#: Dispositions the shadow's implementation review assigns to a finding, in
#: partition order. Single source of the vocabulary on the consumer side; the
#: rubric that *defines* them lives in
#: ``.claude/skills/aitask-shadow/impl-review-angles.md``.
DISPOSITIONS = ("blocking", "follow-up", "informational")

_VERDICTS = ("CONFIRMED", "PLAUSIBLE", "REFUTED")

# The disposition / verdict trailer the implementation review appends to a
# concern body as prose (`… Disposition: informational. Verified: CONFIRMED.`).
#
# Anchored to the END of the body on purpose. These are metadata that TERMINATE
# the body, so only a terminal run counts: a body that quotes or discusses
# `Disposition: informational.` mid-prose must neither be classified by it nor
# have that prose stripped from the display (t1274). Sentence order within the
# run is free.
#
# The impact-vector sentences (t1636_2) join the same run. Their dimension names
# are the CLOSED vocabulary from `concern_dimensions` — the same reasoning that
# makes `_ITEM_NO_REGION` use a closed priority class instead of `\w+`. A
# sentence naming an unknown dimension therefore fails to match AS A WHOLE, so
# it is not part of the suffix run: it stays in the body and in
# `display_body()`, where a human sees it. That visible failure is the chosen
# mode; a permissive name class would accept invented dimensions silently.
#
# Magnitudes are bounded-permissive (`\w{1,16}`) rather than a closed
# `high|medium|low` class, because an unrecognised magnitude must degrade to
# *unspecified* while keeping its dimension — see `normalize_magnitude`. Making
# the class closed would instead fail the whole sentence and drop the dimension.
_IMPACT_ENTRY = rf"(?:{dimensions_pipe()})(?:\(\w{{1,16}}\))?"
_IMPACT_LIST = rf"{_IMPACT_ENTRY}(?:\s*,\s*{_IMPACT_ENTRY})*"

_TRAILER_SENTENCE = (
    r"(?:Disposition:\s*(?:blocking|follow[- ]?up|informational)"
    r"|Verified:\s*(?:CONFIRMED|PLAUSIBLE|REFUTED)"
    rf"|Improves:\s*{_IMPACT_LIST}"
    rf"|Worsens:\s*(?:nothing|{_IMPACT_LIST})"
    r"|Effort:\s*\w{1,16})\.?"
)
_TRAILER_SPAN = re.compile(rf"(?:\s*{_TRAILER_SENTENCE})+\s*$", re.IGNORECASE)
_DISPOSITION_IN_TRAILER = re.compile(
    r"Disposition:\s*(blocking|follow[- ]?up|informational)", re.IGNORECASE
)
_VERDICT_IN_TRAILER = re.compile(
    r"Verified:\s*(CONFIRMED|PLAUSIBLE|REFUTED)", re.IGNORECASE
)
_IMPROVES_IN_TRAILER = re.compile(rf"Improves:\s*({_IMPACT_LIST})", re.IGNORECASE)
_WORSENS_IN_TRAILER = re.compile(
    rf"Worsens:\s*(nothing|{_IMPACT_LIST})", re.IGNORECASE
)
_EFFORT_IN_TRAILER = re.compile(r"Effort:\s*(\w{1,16})", re.IGNORECASE)

# Splits a matched entry list into its entries. `Worsens: nothing.` yields no
# match at all, which is exactly the empty tuple that "priced as nothing" means.
_IMPACT_ENTRY_PARTS = re.compile(
    rf"(?P<dimension>{dimensions_pipe()})(?:\((?P<magnitude>\w{{1,16}})\))?",
    re.IGNORECASE,
)

DEFAULT_PREAMBLE = (
    "I have some concerns: please verify them and if valid "
    "please address them"
)

# The round header a producer emits as the first line inside the fences:
# `Round: 2 @ 2026-08-11T14:03:27Z` (t1159_1). The timestamp part after `@`
# is captured verbatim and never validated — the producers shell-source it,
# but the parser stays fail-open on whatever actually arrived.
#
# The round is a POSITIVE integer of at most 9 digits IN THE GRAMMAR
# (1..999999999, documented in concern-format.md). Bounded because `int()` on
# an unbounded digit run raises past sys.get_int_max_str_digits() (4300 on
# 3.11+), which would violate the parser's never-raise contract on
# agent-emitted garbage; positive because rounds are 1-based — `Round: 0` (or
# a zero-padded round) is not a value a compliant producer can emit. Either
# violation simply fails the line match, so the header reads as malformed
# (meta = None) rather than crashing or certifying a bogus round.
_META_LINE = re.compile(
    r"^\s*Round:\s*(?P<round>[1-9]\d{0,8})\s*(?:@\s*(?P<at>.*?))?\s*$"
)


class BlockMeta(NamedTuple):
    """Round metadata parsed from a concern block's header line (t1159_1).

    **Consumer contract (t1448): the freshness key is the
    ``(round, reviewed_at)`` PAIR — never ``round`` alone.** A restarted shadow
    session starts counting at 1 again, so equal round numbers from different
    sessions are routine; the seconds-resolution timestamp is what
    disambiguates them.
    """

    round: int          # 1-based round the producer emitted
    reviewed_at: str    # verbatim text after '@' ("" when absent or empty)


class ImpactEntry(NamedTuple):
    """One dimension of a concern's impact vector (t1636_2).

    ``magnitude`` is already normalized by
    :func:`concern_dimensions.normalize_magnitude`: one of ``high`` / ``medium``
    / ``low``, or ``""`` for **unspecified** (the magnitude was absent or
    unrecognised). ``""`` is never promoted to ``low`` — degrading an unknown
    magnitude would understate a cost on the worsen side, the unsafe direction
    for a mechanism whose purpose is to make a reviewer price its own
    suggestion. Surfaces render unspecified as ``?``; the dimension is kept
    either way.
    """

    dimension: str       # a member of concern_dimensions.VALID_DIMENSIONS
    magnitude: str       # "high" | "medium" | "low" | "" (unspecified)


class Concern(NamedTuple):
    priority: str        # one of {"high", "medium", "low"}
    region: str          # free-text plan-region / axis label
    body: str            # free-text concern body (wrap-joined) — see below
    disposition: str = ""  # one of DISPOSITIONS, or "" when unspecified
    verdict: str = ""      # one of _VERDICTS, or "" when absent
    # The impact vector (t1636_2), derived from the same terminal trailer run.
    #
    # ``improves`` / ``worsens`` distinguish THREE states, and the distinction is
    # the feature, not an implementation detail:
    #
    #   None  — the sentence is absent: this side was NOT priced;
    #   ()    — ``Worsens: nothing.``: priced, and the price is nothing;
    #   (…,)  — priced, with real entries.
    #
    # Collapsing `None` into `()` would erase the difference between a reviewer
    # who weighed the cost of their own suggestion and one who never did, which
    # is precisely the anti-overengineering mechanism t1636 exists to add.
    # ``improves`` can only ever be `None` or non-empty: an empty entry list
    # fails the sentence grammar, and only ``Worsens:`` accepts ``nothing``.
    improves: "tuple[ImpactEntry, ...] | None" = None
    worsens: "tuple[ImpactEntry, ...] | None" = None
    effort: str = ""       # "high" | "medium" | "low" | "" (unspecified/absent)
    # The id the region starts with, normalized (``2``, ``2a``), or ``""``. A
    # display label, never a key: ids can repeat, skip or be missing. ``region``
    # keeps it exactly as emitted — see :meth:`display_region`.
    concern_id: str = ""
    # Length of the concern's own text in ``body`` when a reported marker row
    # follows its finished trailer; 0 when all of ``body`` is its own. The
    # derived fields above are read from that part only.
    own_length: int = 0

    # NOTE: the fields above are appended AFTER the original five on
    # purpose. Positional construction — used at ~40 call sites across the test
    # modules and in `_scan_items` — stays valid; inserting anywhere earlier
    # would silently shift every one of them.

    # ``body`` is CANONICAL: exactly what the producer emitted, trailer included.
    # :func:`build_clipboard_payload` re-renders it verbatim, so stripping the
    # trailer here would delete the disposition from what gets forwarded to the
    # followed agent. Display surfaces call :meth:`display_body` instead; the
    # clipboard path must always use ``body``.

    def display_body(self) -> str:
        """``body`` minus its terminal ``Disposition:`` / ``Verified:`` run.

        Exactly the span :data:`_TRAILER_SPAN` matched is removed — never more —
        so prose that merely mentions a disposition survives intact. Returns
        ``body`` unchanged when there is no terminal trailer.

        With ``own_length`` set, the run removed is the one that ends the
        concern's own text. The reported row after it is kept whole, its
        trailer included. This is about the text returned: a row without room
        for it still clips it, like any long body.
        """
        own = self.body[:self.own_length] if self.own_length else self.body
        match = _TRAILER_SPAN.search(own)
        if match is None:
            return self.body
        shown = own[: match.start()].rstrip()
        if not self.own_length:
            return shown
        return (shown + self.body[len(own):]).lstrip()

    def display_region(self) -> str:
        """``region`` without the id it starts with; unchanged when there is none.

        For surfaces that show the id separately, and for names derived from the
        label. Forward paths use ``region``.
        """
        return split_region_id(self.region)[1] if self.concern_id else self.region


def needs_addressing(concern: Concern) -> bool:
    """False only for an explicitly ``informational`` concern.

    The single home of the actionable/not rule, so display surfaces never
    re-derive it. An *unspecified* disposition — an older block predating the
    trailer, or a producer that omitted it — counts as needing attention, the
    safe direction. Every shipped producer now emits one (the ``plan-*`` three
    gained it in t1636_3), so an unspecified disposition means a block from
    before that, or one whose trailer did not parse.
    """
    return concern.disposition != "informational"


def has_impact_vector(concern: Concern) -> bool:
    """True when the concern priced itself on **any** axis (t1636_4).

    The single home of "this concern carries an impact vector", so display
    surfaces never re-derive it — the same role :func:`needs_addressing` plays
    for the actionable/not rule.

    Deliberately a three-way OR rather than a check on ``improves`` alone: a
    trailer that priced only the cost (``Worsens: simplicity(low).``) or only
    the effort is still a priced concern, and rendering it as a legacy row would
    silently discard exactly the anti-overengineering signal t1636 exists to
    add. Note ``worsens=()`` — ``Worsens: nothing.`` — is truthy *as a state*
    though falsy as a value, which is why the test is ``is not None``.
    """
    return (
        concern.improves is not None
        or concern.worsens is not None
        or bool(concern.effort)
    )


def is_costly(concern: Concern) -> bool:
    """True when a bare ``>ct`` on a fresh review would triage this concern.

    The single code home of the rule in ``concern-triage.md`` step 3: ``Effort``
    medium or higher, or ``Worsens: simplicity`` medium or higher. An effort or
    simplicity magnitude that is missing or unspecified counts as costly, since
    understating a cost is the unsafe direction. A stated price is not missing:
    ``Worsens: nothing`` (``()``) and a ``Worsens:`` that names only other
    dimensions both leave the decision to ``effort``.
    """
    if concern.effort != "low" or concern.worsens is None:
        return True
    return any(entry.dimension == "simplicity" and entry.magnitude != "low"
               for entry in concern.worsens)


def _norm_priority(raw: str) -> str:
    p = raw.strip().lower()
    return p if p in _VALID else "low"


def _parse_entries(raw: str) -> "tuple[ImpactEntry, ...]":
    """Split a matched ``Improves:`` / ``Worsens:`` list into its entries.

    ``raw`` has already been matched against the closed grammar, so every name
    found here is a member of the vocabulary. The name is **lower-cased**:
    :data:`_TRAILER_SPAN` is compiled ``re.IGNORECASE``, so ``Improves:
    Robustness(High).`` matches and is stripped from :meth:`Concern.display_body`
    — storing the name as written would then leave an entry outside
    ``VALID_DIMENSIONS`` describing text the user can no longer see. This
    mirrors what the trailer already does for ``disposition`` (``.lower()``) and
    ``verdict`` (``.upper()``).

    ``Worsens: nothing`` contains no dimension name and so yields ``()`` — the
    priced-empty state, distinct from the ``None`` a missing sentence gives.
    """
    return tuple(
        ImpactEntry(
            m.group("dimension").lower(),
            normalize_magnitude(m.group("magnitude") or ""),
        )
        for m in _IMPACT_ENTRY_PARTS.finditer(raw)
    )


def _parse_trailer(
    body: str,
) -> "tuple[str, str, tuple[ImpactEntry, ...] | None, tuple[ImpactEntry, ...] | None, str]":
    """Read the derived fields from ``body``'s terminal trailer.

    Returns ``(disposition, verdict, improves, worsens, effort)``. Every field
    defaults to its "absent" value — ``""`` for the three scalars and ``None``
    for the two vector sides — when there is no terminal trailer, or when the
    trailer carries only some of the sentences.

    Each sentence is located with its own ``.search()`` over the matched span, so
    a repeated sentence resolves **first-wins**, exactly as ``Disposition:``
    already did before the vector existed.
    """
    match = _TRAILER_SPAN.search(body)
    if match is None:
        return "", "", None, None, ""
    trailer = match.group(0)
    disposition = ""
    verdict = ""
    improves = None
    worsens = None
    effort = ""
    if (d := _DISPOSITION_IN_TRAILER.search(trailer)) is not None:
        disposition = re.sub(r"\s+", "-", d.group(1).strip().lower())
        disposition = disposition.replace("followup", "follow-up")
    if (v := _VERDICT_IN_TRAILER.search(trailer)) is not None:
        verdict = v.group(1).upper()
    if (i := _IMPROVES_IN_TRAILER.search(trailer)) is not None:
        improves = _parse_entries(i.group(1))
    if (w := _WORSENS_IN_TRAILER.search(trailer)) is not None:
        worsens = _parse_entries(w.group(1))
    if (e := _EFFORT_IN_TRAILER.search(trailer)) is not None:
        effort = normalize_magnitude(e.group(1))
    return disposition, verdict, improves, worsens, effort


def _last_block_region(text: str, *, require_close: bool) -> str | None:
    """Return the text between the LAST opening fence and its scope end.

    All fence detection is scoped to the *last* opening fence (``rfind``) so an
    older block's closing fence cannot satisfy the check while a newer block is
    still streaming. Returns ``None`` when no opening fence exists, or — when
    ``require_close`` is set — when the last opening fence has no closing fence
    after it.
    """
    open_idx = text.rfind(_OPEN)
    if open_idx == -1:
        return None
    body_start = open_idx + len(_OPEN)
    close_idx = text.find(_CLOSE, body_start)
    if close_idx == -1:
        # Newest block has no closing fence yet.
        return None if require_close else text[body_start:]
    return text[body_start:close_idx]


# A row ending here was broken *inside* a token: a `-` or `/` attached to the
# token before it, an opening paren, or a lone `.` that starts the next token.
# A `-` / `/` preceded by whitespace is a spaced separator (`fix -` / `which`),
# so it is a word break and keeps its space. See `_join_sep`.
_INTRA_TOKEN_BREAK = re.compile(r"(?:\S[-/]|\(|(?:^|\s)\.)$")


def _join_sep(joined: str) -> str:
    """Separator to use when rejoining a hard-wrapped row onto ``joined``.

    The one rejoin rule, shared by split markers (:func:`_join_split_marker`)
    and body continuations (:func:`_scan_items`). Renderers break at word *and*
    intra-token boundaries: an intra-token break loses nothing, a word break
    consumes the space. A row matching :data:`_INTRA_TOKEN_BREAK` is taken as an
    intra-token break and joins with no space; anything else gets its space
    back.

    Measured (t1914, OpenCode 1.18.34 and codex-cli 0.160.0 at 50-90 columns):
    Codex breaks only at spaces. OpenCode also breaks after an attached ``-``
    (``follow-`` / ``up``), after ``/`` (paths, ``https://``), after ``(``
    (``maintainability(`` / ``low)`` — inside the trailer, where a space-join
    lost the whole disposition / impact vector), after a lone ``.``
    (``in .`` / ``aitask-scripts``), and after ``.`` or ``:`` inside a token.
    When it breaks at a spaced dash it consumes the space (``fix -`` /
    ``which``), which is why a whitespace-preceded ``-`` / ``/`` keeps it.

    This is a **heuristic**, and deliberately so: a capture cannot distinguish
    "the renderer consumed a space here" from "the token continues here". The
    accepted residuals, each pinned by a test, are the breaks the left row
    cannot decide:

    - an intra-token ``.`` or ``:`` (``history.`` / ``csv`` -> ``history.
      csv``; ``py:`` / ``415``), which read the same as a sentence end or a
      ``Label: value``;
    - a break between the dashes of ``--flag`` (``when -`` / ``-force``), which
      reads the same as a spaced dash;
    - a suspended hyphen (``pre-`` / ``and post-`` -> ``pre-and post-``);
    - a lone ``/`` that starts an absolute path (``in /`` / ``home/user`` ->
      ``in / home/user``), which reads the same as a spaced separator
      (``foo /`` / ``bar``). The spaced separator is the reading chosen.

    All of them are cosmetic: none occurs inside the terminal trailer grammar.

    Only the last two characters are searched. Every clause of the rule is at
    most two characters wide, and ``_scan_items`` calls this once per
    continuation row with the whole body accumulated so far, so an unbounded
    ``search`` would make a body quadratic in its row count. A two-character
    slice cannot fake the ``^`` alternative: that alternative needs ``.`` to be
    both the first and the last character, so it fires only on a one-character
    ``joined`` that really is ``.``.
    """
    return "" if _INTRA_TOKEN_BREAK.search(joined[-2:]) else " "


def _join_split_marker(
    lines: list[str],
    start: int,
    glyph: str | None,
    *,
    boundary: "list[bool]",
):
    """Rejoin a marker bracket split across rows by an agent TUI's hard-wrap.

    Agent TUIs that render markdown themselves (observed: Codex CLI at ~55
    columns) hard-wrap long rows with **literal newlines** that ``tmux
    capture-pane -J`` cannot rejoin. A wrap landing inside ``[priority |
    region]`` leaves no row matching :data:`_ITEM`, and the whole item used to
    be silently dropped (t1167).

    Returns ``(match, rows_consumed, id_moved)`` on success and ``(None, 1,
    False)`` otherwise. ``id_moved`` says the rejoined marker had its id as the
    first field (:func:`_canonical_marker`). On failure **nothing is consumed**, so the rows fall through to the normal
    continuation handling and a failed join can never swallow a following item.

    ``priority`` and ``body`` are reconstructed exactly; ``region`` is
    **best-effort** (see :func:`_join_sep`) — it is a display label rendered in
    the picker, never a key, so the load-bearing guarantee here is only that the
    item is no longer dropped. The known imperfect case is a region whose
    absolute path is broken right after its whitespace-preceded leading slash
    (``/`` / ``home/user`` -> ``/ home/user``), the flip side of keeping a
    spaced slash (``foo / bar``) exact: accepted, cosmetic, and pinned by a
    test, as are the other :func:`_join_sep` residuals.

    ``glyph`` is the block's marker glyph (:func:`_block_glyph`): the join stops
    at the next row that starts an item in that glyph.

    **Probe mode** is how :func:`_yield_table` tests a candidate row before
    the block's glyph is known; ``glyph`` is then the candidate's own, which
    may be a glyph the parser does not accept. **Scan mode** is
    :func:`_scan_items`, with the block's glyph.

    In both modes the join also stops at any row whose ``boundary`` entry is
    True — :func:`_yield_table`'s answer that the row yields an item in its own
    glyph, one-row or recoverable by its own split rejoin, in any
    marker-looking glyph. Such a row is an item, never a region fragment: in
    probe mode it could be the block's real first item, and in either mode
    swallowing it fabricates one concern out of two and hides the second
    (t1897). The stop is deliberately NOT :data:`_MARKER_LIKE`: a
    punctuation-led region fragment (``— [reference] body``, or its split form)
    yields nothing and is still rejoined. Accepted residual: a region fragment
    that is itself item-shaped (``— [a | b] …``) cannot be told apart and stops
    the join too; both rows are then reported, never silently lost.
    ``boundary`` is read only at indices after ``start``, which the
    back-to-front table has already filled; nothing here recurses.
    """
    joined = lines[start]
    for k in range(1, _MAX_MARKER_JOIN_ROWS + 1):
        nxt_idx = start + k
        if nxt_idx >= len(lines):
            break
        nxt = lines[nxt_idx]
        # A real continuation never starts an item in the join's own glyph —
        # that is a new item, so stop rather than swallow it (preserves the
        # collision-hardening guarantee). A row in any other glyph that yields
        # an item (one-row or split) is a boundary too; a non-parseable
        # fragment is not. Deliberately NOT `_MARKER_LIKE`: a punctuation-led
        # region fragment must keep rejoining.
        stop = _MARKER_START_ANY.match(nxt)
        if stop and (stop.group("glyph") == glyph or boundary[nxt_idx]):
            break
        # A marker with its id outside the bracket is another concern too.
        if _ID_OUTSIDE_LIKE.match(nxt):
            break
        joined += _join_sep(joined) + nxt.lstrip()
        if "]" in nxt:
            # `_ITEM_ANY`, not `_ITEM`: a probe may start in an unaccepted
            # glyph. For an accepted start row the two are identical.
            marker = _canonical_marker(joined)
            m = _ITEM_ANY.match(marker)
            if m:
                return m, k + 1, marker != joined
            break
    return None, 1, False


_DISPOSITION_KEY = re.compile(r"Disposition:", re.IGNORECASE)


class _TrailerWatch:
    """Answers "does the body so far end in a trailer with a disposition?".

    The trailer is the last thing a producer writes, so a marker-looking row
    after a finished one cannot be the body's own wrapped text.

    Only the rows since the latest ``Disposition:`` are kept: a terminal trailer
    that has a disposition always contains the latest one, so they decide the
    question exactly, however long the trailer is. Asking drops them. That is
    safe because the question is asked only before a marker-looking row, which
    the trailer grammar can never match, so the same ``Disposition:`` cannot end
    the body any more. Each row is therefore read by at most one check.
    """

    def __init__(self) -> None:
        self._rows: list[str] = []

    def reset(self) -> None:
        self._rows = []

    def add(self, row: str) -> None:
        """A further row of the body."""
        if _DISPOSITION_KEY.search(row):
            self._rows = [row]
        elif self._rows:
            self._rows.append(row)

    def extend(self, line: str, glued: str) -> None:
        """``glued`` is being appended to ``line``, the last row added.

        A soft wrap can split the 12-character key itself, so the search starts
        11 characters before the seam.
        """
        text = line[-11:] + glued
        if _DISPOSITION_KEY.search(text):
            self._rows = [text]
        elif self._rows:
            self._rows[-1] += glued

    def finished(self) -> bool:
        """Ask once, and only before a marker-looking row."""
        rows, self._rows = self._rows, []
        return bool(rows) and bool(_parse_trailer(_join_body(rows))[0])


def _join_body(parts: "list[str]") -> str:
    """The rows of one concern body rejoined (:func:`_join_sep`)."""
    body = ""
    for part in (p.strip() for p in parts):
        if part:
            body = part if not body else body + _join_sep(body) + part
    return body


def _scan_items(region: str, *, triage: bool = False) -> tuple[list[Concern], list[str]]:
    """Extract concerns from a block region (the only home of the grammar).

    Returns ``(concerns, unrecovered)``. A line matching the item marker starts a
    new concern; any other non-blank line is a wrap continuation and is appended
    to the current concern's body, joined by :func:`_join_sep` (a space, except
    after an intra-token break such as ``follow-`` / ``up``). Blank lines are
    ignored.

    Three marker shapes are recognised, in order: the canonical
    ``- [priority | region] body`` (:data:`_ITEM`); a bracket the renderer
    hard-wrapped mid-marker, rejoined by :func:`_join_split_marker` within its
    bounded envelope; and the region-less ``- [priority] body``
    (:data:`_ITEM_NO_REGION`), which yields an empty region rather than being
    swallowed as a continuation. All three require the block's own marker glyph
    (:func:`_block_glyph` — one glyph per block, see :data:`_MARKER_GLYPHS`); a
    row led by the *other* accepted glyph is body text.

    ``unrecovered`` collects every remaining line that *looks* like a marker
    (:data:`_MARKER_LIKE`) but produced no concern — an over-bound split, a
    malformed bracket, an unclosed one, a marker glyph outside the accepted set,
    or an accepted glyph that is not the block's own (t1892) — plus every
    bracket-stripped marker (:data:`_BRACKETLESS_LIKE`, t1908), including one a
    successful split rejoin consumed into its region. A genuine
    continuation line can never begin ``- [`` (that is the collision-hardening
    invariant the format rests on), so such a line is by definition a marker the
    parser could not recover. Those lines still fall through to continuation
    handling as before — nothing is removed from a forwardable body — but the
    caller can now *report* them instead of degrading silently (t1274). The
    wider report shape has one accepted false positive: a wrapped body row that
    happens to begin ``<punctuation> [`` is reported too, while staying in (and
    being forwarded with) its concern. A split rejoin stops at any following
    row that is an item in its own glyph, accepted or not (t1897), so such a
    row is reported here instead of being consumed into a region.

    **An id outside the bracket** (:data:`_ID_OUTSIDE`: ``- 5 [high | label]``,
    ``5. [high | label]``) starts an item only where the row cannot be wrapped
    prose: nothing marker-like came before it, or the body before it already
    ends in a trailer with a disposition (:class:`_TrailerWatch`). Anywhere else
    the row may be a quotation, so it stays body text and is reported.

    **A reported row after such a finished body** stays in that body too, but
    ends the concern's *own* text there (``own_length``). The derived fields are
    read from the own text, so the row's trailer does not replace the concern's.
    The first such row decides. Accepted residuals: a concern without a
    disposition is never finished, so it still takes over the row's trailer; and
    a body that quotes a finished trailer directly before a marker-looking row
    is read as finished at the quotation.

    ``triage`` says the block is ``>ct`` output; it only affects which rows
    carry an id (:func:`_id_flags`).
    """
    # Each entry: [priority, region, [body_parts], id is certain, own rows].
    # `own rows` counts the body_parts before the first reported row that
    # follows a finished trailer; 0 when there is none.
    items: list[list] = []
    watch = _TrailerWatch()
    unrecovered: list[str] = []
    raw_lines = region.splitlines()
    lines = [_canonical_marker(line) for line in raw_lines]
    yields = _yield_table(lines)
    glyph = _block_glyph(lines, yields)
    i = 0
    while i < len(lines):
        line = lines[i]
        starts = _starts_item(line, glyph)
        m = _ITEM.match(line) if starts else None
        consumed, id_moved = 1, False
        if m is None and starts and "]" not in line:
            m, consumed, id_moved = _join_split_marker(
                lines, i, glyph, boundary=yields)
        region_label = m.group("region") if m else ""
        if m is None and starts:
            m = _ITEM_NO_REGION.match(line)
        certain = id_moved or line != raw_lines[i]
        # Asked once per row, up front: asking clears the watch.
        marker_like = m is None and _looks_like_marker(raw_lines[i])
        finished = marker_like and bool(items) and watch.finished()
        if m is None:
            outside = _ID_OUTSIDE.match(line)
            if (outside and outside.group("glyph") in (None, glyph)
                    and (finished if items else not unrecovered)):
                m = outside
                cid = m.group("cid") or m.group("bare")
                region_label = (m.group("region") or "").strip()
                if split_region_id(region_label)[0] != cid.lower():
                    region_label = f"{cid} {region_label}"
                certain = True
        if m:
            items.append(
                [m.group("priority"), region_label, [m.group("body")], certain, 0]
            )
            watch.reset()
            watch.add(m.group("body"))
            # A split rejoin consumed the rows after `line` into the region. A
            # bracket-stripped marker among them is still a concern the user
            # cannot forward, so it is reported here too — consumption stays
            # exactly as it was, nothing is accepted that was not before
            # (t1908). A row led by the recovered marker's own separator
            # (`- [2` / `| high | label]`) only resembles one.
            for consumed_line in lines[i + 1:i + consumed]:
                if id_moved and consumed_line.lstrip().startswith("|"):
                    continue
                if _BRACKETLESS_LIKE.match(consumed_line):
                    unrecovered.append(consumed_line.strip())
        else:
            raw = raw_lines[i]
            if marker_like:
                unrecovered.append(raw.strip())
            if raw.strip() and items:
                if finished and not items[-1][4]:
                    items[-1][4] = len(items[-1][2])
                items[-1][2].append(raw)
                watch.add(raw)
        i += consumed
    out: list[Concern] = []
    has_id = _id_flags(
        [item[1] for item in items], [item[3] for item in items], triage
    )
    for (priority, region_label, parts, _, own_rows), numbered in zip(items, has_id):
        body = _join_body(parts)
        # `_join_body` only ever appends, so this is an exact prefix of `body`.
        own_length = len(_join_body(parts[:own_rows]))
        disposition, verdict, improves, worsens, effort = _parse_trailer(
            body[:own_length] if own_length else body)
        out.append(
            Concern(
                _norm_priority(priority),
                region_label.strip(),
                body,
                disposition,
                verdict,
                improves,
                worsens,
                effort,
                split_region_id(region_label)[0] if numbered else "",
                own_length,
            )
        )
    return out, unrecovered


def _parse_items(region: str) -> list[Concern]:
    """Concerns only — see :func:`_scan_items` for the grammar."""
    return _scan_items(region)[0]


def _iter_block_regions(text: str):
    """Yield the region after EACH opening fence up to its next close (or EOF).

    Unlike :func:`_last_block_region`, which scopes to the *last* opening fence
    (the runtime "last block wins" semantics), this walks **every** block in
    order — so an embedded example block that is not the newest one is still
    visible. Used only by the authoring-safety check :func:`contains_any_concern_block`.
    """
    idx = 0
    while True:
        open_idx = text.find(_OPEN, idx)
        if open_idx == -1:
            return
        body_start = open_idx + len(_OPEN)
        close_idx = text.find(_CLOSE, body_start)
        yield text[body_start:close_idx] if close_idx != -1 else text[body_start:]
        idx = body_start


def contains_any_concern_block(text: str) -> bool:
    """True if ANY opening fence (not just the newest) encloses >=1 concern.

    The runtime parser (:func:`parse_concerns` / :func:`has_concern_block`)
    deliberately looks only at the *last* fence. This is the stricter **authoring**
    check for the shadow sub-procedure docs, which must embed NO contiguous
    ``open -> item -> close`` example *anywhere*: a live shadow-pane capture is a
    bounded window, so a partial capture can isolate an earlier embedded block
    even when a later inline sentinel mention would "mask" it under the
    last-block-wins rule. Minimonitor's picker would then forward the doc's
    placeholder items instead of the agent's real concerns (t1123).
    """
    return any(_parse_items(region) for region in _iter_block_regions(text))


def _label_row(capture_text: str) -> str:
    """The last non-blank text above the newest opening fence, on one row.

    ``""`` when there is no fence, or nothing above it in the capture.
    """
    fence = capture_text.rfind(_OPEN)
    if fence == -1:
        return ""
    above = capture_text[:fence].rstrip()
    return above[above.rfind("\n") + 1:]


def is_triage_block(capture_text: str) -> bool:
    """True when the newest block carries the triage label (``>ct`` output)."""
    return _TRIAGE_LABEL.search(_label_row(capture_text)) is not None


def review_label(capture_text: str) -> str:
    """The review producer's label on the newest block, one of
    :data:`REVIEW_LABELS`, or ``""`` when none is recognised.

    ``""`` is not "a triage": a clipped capture or a damaged row loses either
    kind of label.
    """
    match = _REVIEW_LABEL.search(_label_row(capture_text))
    return match.group(1) if match else ""


def parse_concerns(capture_text: str) -> list[Concern]:
    """Parse the newest concern block (forgiving — EOF-tolerant).

    Used for the explicit user action. Returns ``[]`` when no opening fence is
    present.
    """
    region = _last_block_region(capture_text, require_close=False)
    if region is None:
        return []
    return _scan_items(region, triage=is_triage_block(capture_text))[0]


def unrecovered_markers(capture_text: str) -> list[str]:
    """Marker-looking lines in the newest block that yielded no concern.

    The companion of :func:`parse_concerns` for the same (forgiving) block
    region: what the parser saw but could not turn into a forwardable item. A
    non-empty result means the user is looking at fewer concerns than the shadow
    emitted — the picker surfaces the count so the loss is visible rather than
    silent (t1274).

    Bracket-stripped rows (``- medium | region body``, t1908) are reported
    too: a renderer that removes the brackets leaves nothing parseable, and
    without this the automatic paths stayed silent about the whole block.

    Deliberately a *report*, not a recovery. Widening the marker-join envelope
    (:data:`_MAX_MARKER_JOIN_ROWS`) is the documented t1167 trade-off and is not
    revisited here.
    """
    region = _last_block_region(capture_text, require_close=False)
    return _scan_items(region)[1] if region is not None else []


def parse_block_meta(capture_text: str) -> BlockMeta | None:
    """Round metadata from the newest block's header line, or ``None``.

    Same forgiving scope as :func:`parse_concerns` (``require_close=False``), so
    meta and concerns always describe the same (newest) block. Only the **first
    non-blank line** of the region is consulted: a ``Round:`` line appearing
    after an item is body text by the item grammar (it was wrap-joined into that
    item), and believing it here would report a round the block does not carry.

    Fail-open and pure: ``reviewed_at`` is returned verbatim, unvalidated.
    Absent header ⇒ ``None`` and every other entry point behaves exactly as
    before the header existed.

    **Parser safety.** The header occupies the one slot the item scanner already
    ignores: ``_scan_items`` drops a non-blank, non-marker line seen before the
    first item (``items`` empty ⇒ no continuation join), so
    :func:`parse_concerns` / :func:`has_concern_block` /
    :func:`unrecovered_markers` are unaffected by its presence. It
    **deliberately** changes :func:`concern_block_signature` and
    :func:`block_region` — a round bump re-hashes the monitor's freshness
    badge. The header must never itself begin ``- [`` (that shape is recorded
    as an unrecovered marker even before the first item).

    **Consumer contract (t1448):** the freshness key is the
    ``(round, reviewed_at)`` pair — see :class:`BlockMeta`.

    A **metadata-only block** (fences with only the header between them) is the
    producers' machine-readable record of a clean round: this function reads its
    round while :func:`has_concern_block` stays ``False`` for it. Reading the
    round is NOT certifying cleanliness — consumers that auto-clear state must
    use the strict :func:`is_metadata_only_block` instead (this forgiving
    reader also returns meta for a still-streaming or prose-polluted block).
    """
    region = _last_block_region(capture_text, require_close=False)
    if region is None:
        return None
    for line in region.splitlines():
        if not line.strip():
            continue
        match = _META_LINE.match(line)
        if match is None:
            return None
        return BlockMeta(
            int(match.group("round")), (match.group("at") or "").strip()
        )
    return None


def parse_reviewed_at_epoch(reviewed_at: str) -> float | None:
    """Epoch seconds for a block header's ``reviewed_at``, or ``None`` (t1493).

    ``reviewed_at`` is verbatim producer text that :data:`_META_LINE` captures
    as ``.*?`` — the parser validates nothing about its shape. This is the one
    place that turns it into a *time*, so it must be strict and fail to ``None``
    ("cannot tell") rather than guess: a confident freshness verdict derived
    from malformed metadata is worse than no verdict at all.

    **``strptime`` alone is not strict enough.** It accepts non-zero-padded
    components, so ``2026-8-1T1:2:3Z`` parses to a real datetime. The shape is
    therefore pinned by a **canonical round-trip** — re-format the parsed value
    with the same :data:`_REVIEWED_AT_FMT` and require byte equality. One format
    constant drives both directions, so the check cannot drift from the grammar.
    A regex second-guard was rejected for exactly that drift risk.

    **Clock trust.** The producer runs ``date -u +%Y-%m-%dT%H:%M:%SZ`` in the
    shadow pane and the monitor derives its comparison point from
    ``time.time()`` — same host, so the epochs are directly comparable. The
    ``Z``/UTC attachment is explicit rather than naive-local, so the result does
    not depend on the monitor process's timezone.

    Pure. ``""`` (header absent or empty after ``@``) is a normal input, not an
    error.
    """
    text = (reviewed_at or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.strptime(text, _REVIEWED_AT_FMT)
    except ValueError:
        return None
    if parsed.strftime(_REVIEWED_AT_FMT) != text:
        return None  # non-zero-padded components — malformed, not a time
    return parsed.replace(tzinfo=timezone.utc).timestamp()


def contains_block_evidence(text: str) -> bool:
    """True when the capture shows a block whose *age* could be asked about.

    The applicability half of the block-age signal (t1493). "There is no block"
    and "there is a block whose age I cannot establish" are different states:
    collapsing them makes an explain-only shadow — one never asked for a review
    — report "freshness unknown" forever, about feedback that does not exist.

    Deliberately **not** :func:`contains_any_concern_block`: that one requires
    at least one parsed *item*, so a metadata-only clean round (a block whose
    age very much matters) would read ``False``, and it is scoped to the
    authoring-time check for shadow docs rather than to runtime.

    The second arm covers the capture window that started *inside* a block: the
    opening fence is off-screen, so the region lookup finds nothing, but a block
    is plainly present and its age is simply unknown.
    """
    return (_last_block_region(text, require_close=False) is not None
            or block_head_truncated(text))


def has_invalid_round_header(text: str) -> bool:
    """True when the newest block leads with a ``Round:``-shaped line that
    fails the grammar (zero, zero-padded, oversized, or otherwise malformed).

    :func:`parse_block_meta` reads such a header as absent (``None``) — the
    fail-open contract — but consumers must not then treat the block as a
    plain headerless one: a producer *tried* to emit round metadata and got it
    wrong, which is investigable output, not silence. Same forgiving region as
    the other readers, and only the first non-blank line is consulted (a
    ``Round:`` line after an item is body text by the item grammar).
    """
    region = _last_block_region(text, require_close=False)
    if region is None:
        return False
    for line in region.splitlines():
        if not line.strip():
            continue
        return (line.lstrip().startswith("Round:")
                and _META_LINE.match(line) is None)
    return False


def is_metadata_only_block(text: str) -> bool:
    """Strict predicate: the newest block is a certified clean-round record.

    True only when the LAST opening fence has its own closing fence after it
    (``require_close=True`` — a still-streaming header-only block may be about
    to emit items, so it must **not** certify) and the enclosed region's
    non-blank content is **exactly one line, the round header**. This is
    deliberately stronger than ``parse_block_meta(text) and no concerns``:
    a header followed by stray non-marker prose parses to nothing and loses
    nothing *visible*, but the prose was silently dropped — such a block is
    malformed output to investigate, not a clean round to auto-clear.

    Consumers use this to treat a clean round as *handled* (no toast, no
    standing badge, "Clean review (round N)" on the explicit action) —
    misclassifying either direction is user-visible, hence the strictness.
    """
    region = _last_block_region(text, require_close=True)
    if region is None:
        return False
    lines = [line for line in region.splitlines() if line.strip()]
    return len(lines) == 1 and _META_LINE.match(lines[0]) is not None


def block_region(capture_text: str) -> str | None:
    """The newest block's raw region text, or ``None`` when no fence is present.

    Same forgiving scope as :func:`parse_concerns` / :func:`unrecovered_markers`
    (``require_close=False``), so all three always describe the *same* block: the
    lines a user inspects are exactly the lines those two read.

    **Display only.** The text is returned verbatim for a human to read; it is
    never parsed into forwardable items. A shadow doc read into the pane can
    carry literal ``- [priority | region]`` example lines (the t1123 hazard),
    which is why the block a user *inspects* and the block the picker *forwards*
    stay separate code paths (t1293).
    """
    return _last_block_region(capture_text, require_close=False)


def has_concern_block(text: str) -> bool:
    """Strict trigger predicate for the UI auto-offer.

    True only when the LAST opening fence has its own closing fence after it and
    the enclosed block yields at least one concern.
    """
    region = _last_block_region(text, require_close=True)
    return bool(_parse_items(region)) if region is not None else False


def is_complete_block(text: str) -> bool:
    """True when the newest block has both fences, whatever is inside it."""
    return _last_block_region(text, require_close=True) is not None


def block_head_truncated(text: str) -> bool:
    """True when the capture window clipped the opening fence of the block.

    A closing fence with **no opening fence anywhere in the capture** means the
    window starts inside a block: the shadow did emit concerns, but the capture
    is too shallow to see where they began. Both runtime entry points key off
    the last opening fence, so this is otherwise indistinguishable from "no
    concerns at all" — a silent false negative (t1187).

    Scoped to the **newest** block, matching the last-block-wins semantics of
    :func:`_last_block_region`: if any opening fence is present, the newest
    block's head is by definition intact and the runtime can parse it, so an
    *older* clipped block is not the user's problem and must not raise a
    capture-window warning. (An ordering variant — "the first closing fence has
    no opening fence before it" — is wrong: it fires when an older block was
    clipped and a newer review is merely still streaming.)

    Deliberately a *detector*, not a recovery: the text above an orphan closing
    fence is untrusted (a shadow doc read into the pane can carry literal
    ``- [priority | region]`` example lines — the t1123 hazard), so it is never
    parsed into forwardable concerns. Callers re-capture deeper instead.

    Known blind spot: a block clipped at the head that is *also* still
    streaming (no closing fence captured yet) is indistinguishable from a pane
    with no block at all and reads ``False``. Accepted — the caller's deeper
    capture window is the defense there.
    """
    return _CLOSE in text and _OPEN not in text


def concern_block_signature(raw_text: str) -> str | None:
    """Cheap freshness trigger over a raw tick capture (t1216_1).

    Returns a **reflow-stable** digest of the last complete block region, or
    ``None`` when no complete block is present. Its input is the NON-wrap-joined,
    ANSI-bearing text the refresh tick already captured (``capture-pane -p -e``),
    so a caller can tell "this block changed" for N agents without spending a
    single extra tmux round-trip. Compare successive return values for equality;
    that is the only supported use.

    **Trigger only — never parse this input into forwardable concerns.** Without
    ``-J`` a soft-wrapped concern body is split mid-word, which is precisely what
    the module's wrap-join contract forbids. A caller acting on a change must
    re-capture with ``-J`` and go through :func:`parse_concerns`.

    Normalisation is ANSI-strip, then whitespace runs to a single space, then
    strip. `tmux capture-pane` without ``-J`` breaks a wrapped row with a
    newline and pads rows with trailing spaces; it inserts nothing else. So this
    is exact for trailing padding and for wraps at a word boundary, and the
    digest survives a resize, a scrollbar gutter appearing, or an ANSI rendering
    change — all of which would otherwise make an unchanged block look fresh.

    Collapsing whitespace to *nothing* was considered and **rejected**: it is
    fully reflow-proof but erases token boundaries, so ``"needs review"`` and
    ``"needsreview"`` would collide and a genuinely changed concern would be
    silently missed. Missing a real change is the one failure this must not have.

    **Known residual:** a wrap landing *mid-word* injects a space that was not in
    the source, so the same block re-rendered at a different pane width can
    re-hash. Deliberately accepted, because it fails in the safe direction — at
    most **one spurious re-offer** (a badge, and one toast if the user selects
    it; nothing is lost or forwarded), never a missed real change. Pinned by a
    test so it is not "fixed" back into a collision.

    **Blind spot:** on a pane narrower than :data:`_SENTINEL_SAFE_COLS` the fence
    itself wraps and this returns ``None`` — indistinguishable here from a
    concern-free pane. Callers that can see the pane width should fall back to an
    authoritative ``-J`` capture below that width.
    """
    region = _last_block_region(strip_ansi(raw_text), require_close=True)
    if region is None:
        return None
    normalized = re.sub(r"\s+", " ", region).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def fence_absence_is_evidence(pane_width: int) -> bool:
    """May a raw capture of a pane this wide be read as "no block here"?

    The single home of the narrow-pane rule (t2526, extracted from the two
    inline copies in ``monitor_app``). Below :data:`_SENTINEL_SAFE_COLS` a fence
    can soft-wrap, so a raw capture that shows no block is **uninformative**:
    the caller must carry its previous reading forward rather than clear it.
    At or above it, absence is evidence (the block scrolled out or was never
    there).
    """
    return pane_width >= _SENTINEL_SAFE_COLS


# -- Raw-capture reading for the minimonitor row (t2526) ----------------------
#
# The row's concern cell is read from the tick capture the snapshot already
# holds (`capture-pane -p -e`, no `-J`), so N agents cost zero extra tmux calls.
# That capture is NOT wrap-joined: tmux soft-wraps a long line into rows and
# prints each row on its own line. Read as-is, a wrap inside a trailer loses
# the disposition (an informational item turns actionable, a blocking one loses
# its blocking disposition) and a wrap inside the `Round:` header clips `reviewed_at` — all
# reproduced. So the rows are rebuilt first, by `rejoin_soft_wraps`.
#
# The model it relies on was MEASURED on real tmux (3.8a), not assumed — the
# goldens and their generator are `tests/data/concern_wrap/`:
#
#   - a soft-wrapped row fills exactly W cells;
#   - without `-N`/`-J`, trailing spaces are trimmed, so a wrap that fell on a
#     space leaves a row of W-1 cells;
#   - a double-width character that does not fit is pushed to the next row,
#     which also leaves the row at W-1;
#   - a line reflowed by a resize captures exactly like one written at that
#     width (the way a shadow pane really acquires soft wraps).

# A row that begins one of these always starts a new logical line: a marker
# (either accepted glyph + `[`, or an id written outside the bracket), a fence,
# or the round header. A continuation
# row produced by a soft wrap essentially never begins with one of them, and
# getting it wrong the other way — gluing a new item onto the previous one —
# would lose a whole concern.
_STRUCTURAL_START = re.compile(
    rf"^\s*(?:[{re.escape(_MARKER_GLYPHS)}]\s+\[|{re.escape(_OPEN)}|{re.escape(_CLOSE)}|Round:"
    rf"|(?:[{re.escape(_MARKER_GLYPHS)}]\s+[#(]?{_ID_CORE}[).:]?|{_ID_CORE}[).])"
    r"\s*\[\s*(?i:high|medium|low)\s*[|\]])"
)
_WHOLE_FENCE = re.compile(rf"^\s*(?:{re.escape(_OPEN)}|{re.escape(_CLOSE)})\s*$")


def _cell_width(text: str) -> int:
    """Terminal cells ``text`` occupies — dependency-free, deliberately.

    ``monitor_core`` imports this module under a headless contract: both load
    with Rich and Textual unavailable, and a ``rich.cells`` import here would
    break that. stdlib ``unicodedata`` gives the same answer for everything a
    shadow pane prints: combining marks 0, East Asian Wide / Fullwidth 2,
    everything else 1 — so East Asian *Ambiguous* (``◆``) counts as 1, the
    convention minimonitor's row-budget block states for a non-CJK terminal.
    """
    width = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def _is_complete_header(line: str) -> bool:
    """True when ``line`` is, by itself, a whole and VALID round header.

    The header grammar ends at the ``Z`` of ``reviewed_at``, so nothing can
    continue such a line — and :data:`_META_LINE` is permissive enough
    (``at`` is ``.*?``) to accept a header with stray prose glued onto it. A
    rejoin that glued them would turn a malformed review into a certified
    clean round. Hence the epoch validation, not just the match.
    """
    match = _META_LINE.match(line)
    if match is None or not match.group("at"):
        return False
    return parse_reviewed_at_epoch(match.group("at")) is not None


def rejoin_soft_wraps(text: str, pane_width: int) -> str | None:
    """Rebuild the logical lines of an ANSI-stripped, non-``-J`` capture.

    Returns ``None`` when the reconstruction cannot be trusted — ``pane_width``
    below 1, or any row WIDER than ``pane_width`` (the capture and the reported
    width disagree: the pane grew between discovery and capture). The caller
    must then refuse to count rather than guess.

    Walks the rows tracking the width of the previous RAW row (never the joined
    line — a joined line is wider than the pane by construction). For each next
    row, in order:

    1. it starts a structural line (:data:`_STRUCTURAL_START`) → new line;
    2. the logical line so far is already complete — a whole fence, or a
       complete valid header (:func:`_is_complete_header`) → new line. Without
       this, a header exactly W (or W-1) wide is glued to a following hard line
       of stray prose, and :func:`is_metadata_only_block` certifies the result
       as a clean round (reproduced at W = 31 and 32);
    3. it looks like a marker (:func:`_looks_like_marker`) and the body so far
       ends in a finished trailer (:class:`_TrailerWatch`) → new line. Glued, it
       would hand its own trailer to the concern before it. In an unfinished
       body the row may be a quotation the pane wrapped, so rules 4-7 apply;
    4. previous row is exactly ``W`` cells → soft wrap mid-row: join with ``""``;
    5. previous row is ``W-1`` and the next row starts with a double-width
       character → the character was pushed: join with ``""``;
    6. previous row is ``W-1`` and does not end in an intra-token break → a wrap
       on a space that tmux trimmed: join with ``" "``, which is what ``-J``
       produces. Were the row really a hard line, a space is also what
       :func:`_join_sep` would put back for a body continuation;
    7. otherwise → new line, and the parser's own continuation rule applies.

    **Residuals.** A HARD line exactly ``W`` or ``W-1`` cells wide followed by
    plain prose is joined as though it wrapped — a body-text difference only,
    since structural starts always break. A soft wrap that falls exactly between
    a quoted finished trailer and a quoted marker breaks by rule 3. And a pane that SHRANK between
    discovery and capture reports a width larger than its rows were wrapped at:
    no row reaches ``W`` or ``W-1``, nothing is joined, and that one tick reads
    the text unrepaired (dispositions can be lost) until the next correctly
    sized refresh. Detecting it would need the real width — a tmux read per
    shadow, which is exactly what reading the tick capture avoids.
    """
    return _rejoin_rows(text, pane_width)[0]


def _rejoin_rows(
    text: str, pane_width: int, *, split_outside: bool = False
) -> "tuple[str | None, bool]":
    """:func:`rejoin_soft_wraps`, plus whether another reading is possible.

    The second value is True when a row was about to be glued inside the bracket
    of an outside-id marker (``- 2 [high | lab`` / ``el] …``). A hard break there
    produces the same rows, and only the glued form is a concern.
    ``split_outside`` gives that other reading: it keeps the break. The two
    texts differ exactly when the value is True, so a caller needs the second
    pass only then.
    """
    if pane_width < 1:
        return None, False
    rows = text.split("\n")
    widths = [_cell_width(row) for row in rows]
    if any(w > pane_width for w in widths):
        return None, False
    lines: list[str] = [rows[0]]
    ambiguous = False
    watch = _TrailerWatch()
    watch.add(rows[0])
    for prev_width, prev_row, row in zip(widths, rows, rows[1:]):
        current = lines[-1]
        sep: str | None = None  # None = the row starts a new line
        if _STRUCTURAL_START.match(row):
            watch.reset()
        elif _WHOLE_FENCE.match(current) or _is_complete_header(current):
            pass
        elif _looks_like_marker(row) and watch.finished():
            pass
        elif prev_width == pane_width:
            sep = ""
        elif (prev_width == pane_width - 1 and row
              and _cell_width(row[0]) == 2):
            sep = ""
        elif (prev_width == pane_width - 1 and prev_row
              and not _INTRA_TOKEN_BREAK.search(prev_row[-2:])):
            sep = " "
        if (sep is not None and "]" not in current
                and _ID_OUTSIDE_LIKE.match(current)):
            ambiguous = True
            if split_outside:
                sep = None
        if sep is None:
            lines.append(row)
            watch.add(row)
        else:
            watch.extend(current, sep + row)
            lines[-1] = current + sep + row
    return "\n".join(lines), ambiguous


def round_identity(text: str) -> "tuple[int, str] | None":
    """The newest block's VALIDATED ``(round, reviewed_at)``, or ``None``.

    The freshness key :class:`BlockMeta` documents (t1448), with one addition:
    ``reviewed_at`` must pass :func:`parse_reviewed_at_epoch`.
    :func:`parse_block_meta` returns it verbatim and unvalidated, so a header
    clipped by a wrap reads as a DIFFERENT key (``…10:00:00`` against
    ``…10:00:00Z``, measured at width 30) — and a caller comparing keys would
    take one review for two. A damaged header must read as "identity unknown",
    never as a new identity.
    """
    meta = parse_block_meta(text)
    if meta is None or parse_reviewed_at_epoch(meta.reviewed_at) is None:
        return None
    return (meta.round, meta.reviewed_at)


def costly_round(text: str) -> "tuple[int, str] | None":
    """The newest block's identity when an automatic ``>ct`` has work to do.

    Everything must be positively established, because the caller acts on the
    answer by itself: a complete block, no row that failed to parse, a valid
    identity, a recognised review label and at least one :func:`is_costly`
    concern. The label is required rather than "no triage label": a triage whose
    label was clipped or damaged passes every other check, and must not be
    triaged again.
    """
    region = _last_block_region(text, require_close=True)
    if region is None or not review_label(text):
        return None
    concerns, unparsed = _scan_items(region)
    if unparsed or not any(is_costly(c) for c in concerns):
        return None
    return round_identity(text)


class ConcernTally(NamedTuple):
    """What the minimonitor row says about the newest block (t2526).

    ``state`` is ``"counted"`` (the counts are the picker's own) or
    ``"unreadable"`` (a block is present but the row cannot read it). Counts
    are zero for ``"unreadable"``.
    """

    state: str
    actionable: int = 0
    blocking: int = 0


TALLY_COUNTED = "counted"
TALLY_UNREADABLE = "unreadable"
_UNREADABLE = ConcernTally(TALLY_UNREADABLE)


class RawConcernView(NamedTuple):
    """One read of a raw shadow capture: tally, identity, and the text both
    were derived from (rejoined, or merely stripped when the rejoin was not
    trustworthy) so the caller's block-age check reads the SAME text."""

    tally: ConcernTally | None   # None = no complete block to report
    identity: "tuple[int, str] | None"
    text: str


def _count_block(text: str, region: str) -> ConcernTally:
    """The picker's count of ``region``, the newest block of ``text``."""
    items = _scan_items(region)[0]
    if not items:
        return (ConcernTally(TALLY_COUNTED) if is_metadata_only_block(text)
                else _UNREADABLE)
    return ConcernTally(
        TALLY_COUNTED,
        actionable=sum(1 for c in items if needs_addressing(c)),
        blocking=sum(1 for c in items if c.disposition == "blocking"),
    )


def read_raw_concerns(raw_text: str, pane_width: int) -> RawConcernView:
    """Count the newest block of a raw tick capture, for display only (t2526).

    Fourth capture shape in the tier table: the raw ``-p -e`` capture plus the
    pane's width. Soft wraps are rebuilt (:func:`rejoin_soft_wraps`) and the
    block is then read with the same grammar as the picker. It never returns
    ``Concern`` objects, so nothing read here can be forwarded.

    Tally:

    - ``None`` — no complete block: none at all, or the newest one is still
      streaming (the :func:`concern_block_signature` rule);
    - ``unreadable`` — a block is present but cannot be read from here: its
      head is clipped, the rejoin was untrustworthy, nothing parsed (all
      markers malformed, stray prose, an empty block), or an outside-id marker
      whose bracket breaks at the pane's edge allows two readings with
      different counts;
    - ``counted(0, 0)`` — a certified clean round (:func:`is_metadata_only_block`);
    - ``counted(actionable, blocking)`` — the PICKER's count: parsed items for
      which :func:`needs_addressing` holds. :func:`unrecovered_markers`
      diagnostics are deliberately NOT added — the scanner admits false
      positives there (a continuation beginning ``— [optional]`` is joined into
      the item AND reported as lost), and the toast does not count them either.
    """
    stripped = strip_ansi(raw_text)
    joined, ambiguous = _rejoin_rows(stripped, pane_width)
    text = joined if joined is not None else stripped
    identity = round_identity(text)
    region = _last_block_region(text, require_close=True)
    if region is None:
        tally = _UNREADABLE if block_head_truncated(text) else None
        return RawConcernView(tally, identity, text)
    if joined is None:
        return RawConcernView(_UNREADABLE, None, text)
    tally = _count_block(text, region)
    if ambiguous:
        split = _rejoin_rows(stripped, pane_width, split_outside=True)[0]
        split_region = _last_block_region(split, require_close=True)
        if split_region is None or _count_block(split, split_region) != tally:
            tally = _UNREADABLE
    return RawConcernView(tally, identity, text)


def concern_marker_line(c: Concern) -> str:
    """One concern in canonical ``- [priority | region] body`` marker form.

    The single renderer of that grammar (t1427_2). Both consumers are FORWARD
    paths and must agree byte-for-byte: the clipboard payload below, and the
    rejection store, whose entries the shadow later matches fresh concerns
    against — a store holding a differently-rendered line would not match.

    ``.body``, never ``display_body()``: the trailer is metadata the receiving
    agent needs. Frozen with a FORWARD role in
    tests/test_concern_body_display_contract.py (t1294).
    """
    return f"- [{c.priority} | {c.region}] {c.body}"


def concern_already_recorded(c: Concern, stored_lines: "set[str]") -> bool:
    """Is ``c`` the same concern as one of these stored marker lines?

    The id is renumbered on every review, so it cannot be part of the
    comparison — but only a number known to BE an id may be ignored. A concern
    without one is compared as a whole line. A concern with one matches a stored
    line of the same priority and body whose region equals its id-free label,
    either as stored (recorded before ids existed) or without the id it starts
    with.

    Accepted residual: a stored line carries no record of whether its leading
    number was an id, so a stored title ``2 phase commit`` also matches a
    current ``1 phase commit`` with an identical priority and body.
    """
    if not c.concern_id:
        return concern_marker_line(c) in stored_lines
    label = c.display_region()
    for line in stored_lines:
        m = _ITEM.match(line)
        if (m is None or m.group("priority") != c.priority
                or m.group("body") != c.body):
            continue
        stored = m.group("region").strip()
        if label in (stored, split_region_id(stored)[1]):
            return True
    return False


def build_clipboard_payload(
    concerns: list[Concern], preamble: str = DEFAULT_PREAMBLE
) -> str:
    """Render selected concerns into a clipboard payload for the code-agent.

    A preamble line, a blank line, then each concern in canonical
    ``- [priority | region] body`` form, in order.
    """
    lines = [preamble, ""]
    for c in concerns:
        lines.append(concern_marker_line(c))
    return "\n".join(lines)
