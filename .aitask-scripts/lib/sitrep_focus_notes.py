#!/usr/bin/env python3
"""sitrep_focus_notes.py - the findings list of a focused review (t2520_1).

The pure half of `ait sitrep focus note` / `notes`: positions, the findings
file's format, the validation of one finding, and the paging frame. No file,
lock, registry or capture access here -- lib/sitrep_focus.py owns those -- so
every rule below is testable on plain values.

POSITIONS. A position is NONE (nothing analysed yet), ``(n, off)`` (the next
unanalysed byte: offset ``off`` of line ``n``) or EOF. They are ordered
NONE < (n, off) < EOF (:func:`pos_key`) and written `none`, `L<n>:<off>`,
`eof`.

THE FILE `<capture.txt>.findings` (UTF-8 text):

    sitrep focused review findings v1
    sha256=<64 hex>           the capture's digest
    instance=<16 hex>         the freeze instance
    through=<L<n>:<off>|eof>  analysed through here (never `none`)
    count=<k>
    check=<64 hex>
    <range>|<text>            exactly k lines; a finding's number is its place

`check` is the sha256 of everything but the header line and `check` itself:
the four lines `sha256=` .. `count=`, then the finding lines, each with its
newline. So a file cut at a row boundary, a changed row and an edited
`through=` are all `unreadable`, never a shorter valid list. This detects
accidents; whoever can write the file can also recompute the check.

Stdlib only; must not import sitrep_focus (which imports this).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

HEADER = "sitrep focused review findings v1"

#: The list must stay small enough for one reconciliation pass to hold whole.
MAX_FINDINGS = 2000
MAX_LIST_BYTES = 131072      # rendered `FINDING:` rows, newlines included
MAX_TEXT_BYTES = 500

DEFAULT_PAGE_ROWS = 100
CAP_PAGE_ROWS = 500
PAGE_MAX_BYTES = 24576       # rendered `FINDING:` rows of one page

NONE = "none"
EOF = "eof"

# Digits are bounded: int() refuses very long digit strings with its own error.
_NUM = r"(0|[1-9][0-9]{0,11})"
_POS = r"([1-9][0-9]{0,11})"
CURSOR_RE = re.compile(rf"\AL{_NUM}:{_NUM}\Z")
LINES_RANGE_RE = re.compile(rf"\AL{_POS}-L{_POS}\Z")
SEGMENT_RANGE_RE = re.compile(rf"\AL{_POS}@{_NUM}-{_NUM}\Z")
_SHA_RE = re.compile(r"\Asha256=([0-9a-f]{64})\Z")
_INSTANCE_RE = re.compile(r"\Ainstance=([0-9a-f]{16})\Z")
_COUNT_RE = re.compile(rf"\Acount={_NUM}\Z")
_CHECK_RE = re.compile(r"\Acheck=([0-9a-f]{64})\Z")


# --- positions ------------------------------------------------------------------

def pos_key(pos) -> tuple:
    """Sort key: NONE < (n, off) < EOF."""
    if pos == NONE:
        return (0, 0, 0)
    if pos == EOF:
        return (2, 0, 0)
    return (1, pos[0], pos[1])


def pos_text(pos) -> str:
    return pos if isinstance(pos, str) else f"L{pos[0]}:{pos[1]}"


def parse_cursor(text: str) -> "tuple | None":
    """``L<n>:<off>`` as ``(n, off)``; None when it is anything else."""
    m = CURSOR_RE.match(text)
    return (int(m.group(1)), int(m.group(2))) if m else None


# --- one finding ----------------------------------------------------------------

class BadFinding(Exception):
    """One input line is refused; ``str(e)`` is the wire reason."""


def text_problem(text: str) -> str:
    """Why ``text`` cannot be a finding's text ("" when it can)."""
    if not text.strip():
        return "text_empty"
    for ch in text:
        o = ord(ch)
        # U+2028 / U+2029 end a line for many readers: a row must be one line.
        if o < 0x20 or 0x7F <= o <= 0x9F or o in (0x2028, 0x2029):
            return "text_control"
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        return "text_too_long"
    return ""


def validate_finding(raw: bytes, lines: list, through, is_boundary) -> tuple:
    """One input line ``<range> <text>`` as ``(range, text)``.

    ``lines`` are the capture's lines (bytes), ``through`` the cursor this
    note advances to; the range must lie in the capture, on unit boundaries
    (``is_boundary(line, off)``) and entirely before ``through``."""
    try:
        line = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise BadFinding("not_utf8") from None
    rng, sep, text = line.partition(" ")
    m = LINES_RANGE_RE.match(rng)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if not a <= b <= len(lines):
            raise BadFinding("out_of_range")
        if through != EOF and b >= through[0]:
            raise BadFinding("beyond_through")
    else:
        m = SEGMENT_RANGE_RE.match(rng)
        if not m:
            raise BadFinding("range")
        n, s, e = (int(x) for x in m.groups())
        if n > len(lines) or not s < e <= len(lines[n - 1]) \
                or not is_boundary(lines[n - 1], s) or not is_boundary(lines[n - 1], e):
            raise BadFinding("out_of_range")
        if through != EOF and (n, e) > tuple(through):
            raise BadFinding("beyond_through")
    why = text_problem(text) if sep else "text_empty"
    if why:
        raise BadFinding(why)
    return rng, text


# --- the list and its file ------------------------------------------------------

@dataclass
class Findings:
    through: object = NONE
    rows: list = field(default_factory=list)     # [(range, text), ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def size(self) -> int:
        """Bytes of the whole list as `notes` prints it."""
        return sum(row_bytes(k, r) for k, r in enumerate(self.rows, 1))


def render_row(k: int, row: tuple) -> str:
    return f"FINDING:{k}|{row[0]}|{row[1]}"


def row_bytes(k: int, row: tuple) -> int:
    return len(render_row(k, row).encode("utf-8")) + 1


def _check(head: list, body: list) -> str:
    return hashlib.sha256("".join(f"{x}\n" for x in head + body).encode("utf-8")).hexdigest()


def render_file(digest: str, instance: str, found: Findings) -> str:
    head = [f"sha256={digest}", f"instance={instance}",
            f"through={pos_text(found.through)}", f"count={found.count}"]
    body = [f"{rng}|{text}" for rng, text in found.rows]
    return "\n".join([HEADER, *head, f"check={_check(head, body)}", *body]) + "\n"


def parse_file(data: bytes, digest: str, instance: str) -> tuple:
    """``(Findings, "")``, or ``(None, why)`` with ``why`` one of `digest`,
    `instance` (a list for other bytes / another freeze) or `unreadable`."""
    bad = (None, "unreadable")
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return bad
    if lines[0] != HEADER:
        return bad
    lines += [""] * (6 - len(lines))             # a cut head fails its own line
    m = _SHA_RE.match(lines[1])
    if not m:
        return bad
    if m.group(1) != digest:
        return None, "digest"
    m = _INSTANCE_RE.match(lines[2])
    if not m:
        return bad
    if m.group(1) != instance:
        return None, "instance"
    key, _, value = lines[3].partition("=")
    through = EOF if value == EOF else parse_cursor(value)
    count, check = _COUNT_RE.match(lines[4]), _CHECK_RE.match(lines[5])
    if key != "through" or through is None or not count or not check:
        return bad
    body = lines[6:]
    if not body or body.pop() != "":             # the final newline
        return bad
    if len(body) != int(count.group(1)) or _check(lines[1:5], body) != check.group(1):
        return bad
    rows = []
    for line in body:
        rng, sep, text = line.partition("|")
        if not sep or not (LINES_RANGE_RE.match(rng) or SEGMENT_RANGE_RE.match(rng)) \
                or text_problem(text):
            return bad
        rows.append((rng, text))
    return Findings(through, rows), ""


# --- paging ---------------------------------------------------------------------

def page(rows: list, from_k: int, max_rows: int) -> tuple:
    """``(rendered rows, next)`` from number ``from_k`` on: at most
    ``max_rows`` rows and PAGE_MAX_BYTES bytes, never a cut row, and at least
    one row when one is left. ``next`` is None once the list is done."""
    out = []
    used = 0
    k = from_k
    while k <= len(rows) and len(out) < max_rows:
        cost = row_bytes(k, rows[k - 1])
        if out and used + cost > PAGE_MAX_BYTES:
            break
        out.append(render_row(k, rows[k - 1]))
        used += cost
        k += 1
    return out, (k if k <= len(rows) else None)


def render_page(rid: str, rows: list, from_k: int, max_rows: int) -> list:
    """One page with its frame. ``from_k`` is 1..count+1 (checked by the
    caller); count+1 is the empty last page."""
    body, nxt = page(rows, from_k, max_rows)
    tail = "eof" if nxt is None else f"next={nxt}"
    return [f"FINDINGS_PAGE:{rid}|from={from_k}|of={len(rows)}", *body,
            f"FINDINGS_END:{rid}|rows={len(body)}|{tail}"]
