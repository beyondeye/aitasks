#!/usr/bin/env python3
"""sitrep_focus.py - focused review of ONE frozen agent (t2416_1).

`ait sitrep focus <verb>` (via aitask_sitrep.sh): the mechanical interface the
sitrep skill's `>a <agent>` uses to harvest one frozen agent, read its WHOLE
capture in bounded chunks, keep evidence passages through the store's one
writer, and record that the focused review is done. Advisory evidence only:
nothing here decides anything for the user, and the completion marker is never
a certification -- the drop gate (agent_sessions.capture_harvested) and the
monitor badge (lib/frozen_sitrep.py) never read it.

RESOLUTION. `show <agent>` takes a record id, a window name or a task id
(`t2416_1` / `2416_1`). Candidates are the records whose root canonicalizes to
THIS repository (sitrep_harvest.canonical_root, so an `aiwork/<task>` worktree
is local); the match is a UNION of exact keys with no precedence (an 8-digit
task id is also a valid 8-hex record id). More than one candidate is
ambiguous and lists them all; `show --id <id>` is the exact form to rerun
with (no alias matching). Every other verb takes the record id and
resolves exactly that record (no alias matching), so the record whose
repository is checked is the record whose capture is opened.

INSTANCE AND DIGEST. A record id survives restore + re-freeze, and the freeze
rewrites capture.txt in place. `show` reports INSTANCE (sha256 of
"<id>\\n<frozen_at>\\n<capture_txt>", 16 hex) and the capture's full sha256;
every later verb takes both back (`--instance T --digest D`) and refuses with
FOCUS_STALE (exit 3) when either moved: start again from `show`.

ONE SNAPSHOT, ONE PUBLISH GATE (the FrozenSitrepTracker discipline): the
registry read (record settled: frozen, no lease), ONE versioned read of the
capture, classified first; the receipt is read only for a non-empty capture;
then the registry, the capture, the receipt and the consumed todo.md are
re-checked at their versions. A mismatch retries once, then FOCUS_STALE
changed_during_read. Capture kinds:
  present     the file exists with >= 1 byte (completion needs a receipt that
              certifies these bytes in THIS store)
  empty       0 bytes: the harvester writes no receipt for it (no_capture) and
              the drop gate treats it as "no text to lose", so none is needed;
              one eof read is
  missing     no capture_txt or no file: `show` reports it, every other verb
              refuses capture_missing
  unreadable  any other read error: refused everywhere, never "empty"

WIRE (stdout; every verb takes --root <path>, default `.`)
  show <agent> | show --id <record id>
    FOCUS_RECORD:<id>|<window>|<t<task>|->|<frozen_at>
    INSTANCE:<16 hex>
    CAPTURE:<sha256>|bytes=<n>|lines=<n>|present|empty
    CAPTURE:-|bytes=0|lines=0|missing
    HARVEST:certified|linked | certified|unlinked | uncertified | receipt_unreadable
    HARVEST:not_needed                       (empty / missing)
    BADGE:<frozen_sitrep state>[|<reason>]
    LINK:triage|c<N>|<state>                 0+
    LINK:review|c<N>|<state>                 0+
    COVERAGE:<covered>/<total>[|eof]         (`|eof`: an empty capture's eof
                                             read is recorded)
    NOTED:<count>|through=<L<n>:<off>|eof|none>   (the findings list, below)
            | unreadable                     (it exists but cannot be read)
    REVIEWED:done|<at>|items=<csv|none> | no | stale|<digest|instance|store>
            | unreadable
  read <id> --instance T --digest D [--from <n>[:<off>]] [--max-lines L] [--max-bytes B]
    CHUNK:<id>|from=L<n>:<off>|of=<total>
    L<n>\\t<text>                    a whole line
    L<n>@<s>-<e>/<len>\\t<text>      raw bytes [s, e) of line n (<len> bytes,
                                    excluding "\\n"): a line that does not fit
                                    is served in segments, never cut off
    CHUNK_END:<id>|next=L<n>:<off>  | CHUNK_END:<id>|eof
    FOCUS_WARN:<id>|ledger_unwritable:<err|busy>   (chunk still served, not
                                    credited, exit 0)
    After a delivered chunk the binding is checked again (ONE LOCK, below): a
    FOCUS_STALE (exit 3) or FOCUS_REFUSED (exit 1) AFTER the chunk means the
    capture moved while it was served. Nothing was credited: discard that
    chunk and start again from `show`.
    Display is exact and reversible (:func:`unescape`): `\\` -> `\\\\`, C0
    controls but TAB and DEL -> `\\xNN`, C1 -> `\\u00NN`, an invalid byte ->
    `\\xNN` (always >= 0x80); segments split only between units. Defaults 300
    lines / 32768 bytes (caps 2000 / 65536; min bytes 256); the byte budget
    counts each emitted line's UTF-8 bytes plus its newline. A bad cursor
    (past the end, an offset out of range or inside a character) is exit 2
    `FOCUS_RANGE:<id>|from=<n>:<off>|of=<total>`.
    Served ranges go to the coverage ledger `<capture.txt>.reviewing`, bound
    to the digest and instance: a line counts once a whole-line entry covers
    it or its segments cover [0, len). Lines (here and in `retain`) split on
    b"\\n" only, the store writer's rule.
  note <id> --instance T --digest D --after <L<n>:<off>|none>
       --through <L<n>:<off>|eof> [--findings-file <path|->]
    Input: one finding per line, "<range> <text>"; <range> is L<a>-L<b> or
    L<n>@<s>-<e>. No file: no findings, the cursor still advances.
    FOCUS_WARN:<id>|findings_discarded:<digest|instance|unreadable>
    FOCUS_NOTED:<id>|through=<T>|added=<k>|count=<total>
    Refusals, in order, nothing written:
      busy_review:<id>                    the focus lock is held
      stale_cursor|noted=<P>              --after is not the recorded cursor
      not_after|through=<T>|noted=<P>
      not_served|through=<T>|served=<S>   `read` has not served all before T
      bad_finding|<input line>|<range|out_of_range|beyond_through|text_empty|
                                 text_control|text_too_long|not_utf8>
      findings_full|<count|bytes>|<have>|<limit>
    An invalid --through is FOCUS_RANGE (exit 2).
    FOCUS_FAILED:<id>|findings_unwritable:<err> | findings_unreadable:<err>
    (`unreadable` as a DISCARD: the contents were read and are malformed, so
    the next note may replace them. FAILED findings_unreadable, here and in
    `notes`: the file could not be read at all, and it is left alone.)
  notes <id> --instance T --digest D                       metadata only
    FINDINGS_DISCARDED:<id>|<digest|instance|unreadable>   (only when so)
    FINDINGS:<id>|through=<L<n>:<off>|eof|none>|count=<k>|bytes=<list bytes>
            |remaining=<unanalysed capture bytes>|state=<open|closed>
  notes <id> --instance T --digest D --from <k> [--max-findings N]   one page
    FINDINGS_PAGE:<id>|from=<k>|of=<count>
    FINDING:<k>|<range>|<text>              numbered contiguously from <k>
    FINDINGS_END:<id>|rows=<n>|next=<k+n>  | FINDINGS_END:<id>|rows=<n>|eof
    1 <= from <= count+1 (count+1: an empty eof page), else FOCUS_RANGE
    (exit 2). A discarded list pages as an empty one.
  locate <id> --instance T --digest D --pointer sources/<16 hex>.txt#L<a>[-L<b>]
    FOCUS_LOCATED:<id>|<pointer>|found=<n>|first=<L<a>-L<b> | L<n>@<s>-<e>>
    FOCUS_LOCATED:<id>|<pointer>|found=0    (n above 9 is shown `9+`)
    Is this retained passage in THIS capture? Whole lines match whole lines;
    a one-line passage retained without its newline (a segment) also matches
    inside a line, on unit boundaries. Refusals: pointer_unreadable|<pointer>
    (no regular file of that name in this store, its bytes do not hash to its
    name, or a reversed or out-of-bounds range), empty_passage.
  retain <id> --instance T --digest D --lines <a>[-<b>] | <n>@<s>-<e>
    FOCUS_RETAINED:<id>|sources/<hex>.txt#L1-L<k>|capture=L<a>-L<b>
    FOCUS_RETAINED:<id>|sources/<hex>.txt#L1-L1|capture=L<n>@<s>-<e>
    retained line k = capture line a+k-1; any #L<x>-L<y> inside is valid.
    Refusals: too_large|<bytes>|<limit>, not_utf8|L<n>, nul|L<n>,
    empty_passage, store_not_ignored (run `ait setup`).
  harvest <id> --instance T --digest D
    FOCUS_HARVEST:<id>|nothing_to_harvest     empty capture, nothing run
    FOCUS_HARVEST:<id>|already                certified + linked, nothing run
    FOCUS_HARVEST:<id>|ran | backfilled       (the harvest's own lines first)
    FOCUS_REFUSED:busy:<id>                   the record lease is held
    FOCUS_FAILED:<id>|harvest_timeout:<s>s | harvest:<reason> | ...
    FOCUS_WARN:<id>|harvest_group_unconfirmed | lease_release_failed
    Runs `aitask_sitrep_harvest.sh record <id> [--backfill-links]
    --expect-sha256 D --expect-lease N` under the record lease (restore,
    leased drop/close and reconcile are refused meanwhile), in its own process
    group (bounded_run.run_bounded) with SIGINT/SIGTERM/SIGHUP turned into
    cancellation. This process owns the lease and releases it itself, right
    after the ordinary bounded group shutdown and a short advisory probe;
    then it ends by a recorded signal. The harvest re-checks the lease and
    digest before each writer launch (best effort against SUBSEQUENT writes:
    a writer already launched may finish its one atomic write).
    AITASK_SITREP_HARVEST_TIMEOUT overrides the 180 s budget.
  complete <id> --instance T --digest D --items <c1,c2|none>
    FOCUS_COMPLETE:<id>|written|<at> | exists|<at>
    Refusals in order: capture_missing:<id>, busy_review:<id> (the focus
    lock is held), not_harvested (present only),
    not_fully_read|missing=<L<a>-L<b>|L<n>@<s>-<e>,...|eof>, unknown_item:c<N>.
    FOCUS_FAILED:<id>|marker_unwritable:<err>.
    The checks and the write run under the focus lock (ONE LOCK, below), so a
    stale `complete` never replaces a newer review's marker: that reviewer's
    reads, notes and `complete` all need the same lock. A restore + re-freeze
    takes no focus lock; one that lands between the re-check and the write
    lets the old marker be written into the new capture directory, where it
    reads stale, and `complete` then ends FOCUS_STALE (exit 3).
    The marker `<capture.txt>.reviewed`:
      sitrep focused review v1 / record= / instance= / sha256= / store= /
      lines= / items= / at=
    A marker whose digest, instance or store differs is stale (ignored, never
    deleted).

Refusals (exit 1) `FOCUS_REFUSED:<reason>`: registry_unreadable, not_found,
ambiguous:<id>:<state>:<window>,..., foreign:<id>, root_unresolved:<id>,
root:<why>, live:<id>, in_flight:<id>:<state|leased>, sitrep_agent:<id>,
foreign_store:<id>, capture_unreadable:<id>, capture_missing:<id>, and the
verb refusals above. FOCUS_STALE:<id>|<reason> exit 3 (instance_changed,
digest_changed, changed_during_read, record_gone, lease_lost,
capture_changed). FOCUS_FAILED:<id>|<reason> exit 1, or 4 when the store is
unusable. Usage errors exit 2.

`read` writes the ledger (a side effect, deliberately): it turns "the whole
capture was accounted for" into a checked fact. A chunk is credited only
after it was written and flushed to stdout; a failed delivery credits nothing
and exits 1. It proves the bytes were served, not that they were analysed --
the skill's approval step owns that.

THE FINDINGS LIST `<capture.txt>.findings` (format, limits and paging:
lib/sitrep_focus_notes.py) keeps what the reviewer found and how far the
capture was ANALYSED, so a review survives a lost context. Its cursor is not
the ledger's: the ledger credits a chunk once delivered, and a session may end
between delivery and noting. Resume at the findings' `through`, which is never
past what the ledger served. `complete` does not read this file.

ONE LOCK. Every write to the ledger, the findings file or the completion
marker happens inside :func:`_locked_binding`: the record's focus lock, then a
FRESH snapshot checked against the caller's instance and digest, then
read-modify-write. The lock is
`<frozen root>/.focus-locks/<record id>.lock`, outside the capture directory:
a restore deletes that directory and a re-freeze recreates it, and a lock file
inside it would then be a different lock for the old and the new reviewer. It
is never removed, for the same reason. AITASK_SITREP_FOCUS_LOCK_TIMEOUT
overrides the 10 s wait. Readers take no lock (all three files are replaced
atomically). Test seam: AITASK_SITREP_FOCUS_PAUSE_FIFO with
AITASK_SITREP_FOCUS_PAUSE_AT=<note|ledger|complete|note_prelock|
ledger_prelock|complete_prelock>.

SECOND CONSUMER. lib/frozen_processing.py derives an agent's processing status
from :func:`snapshot` and :func:`show_status`, and uses :func:`record_matches`,
:func:`task_matches` and :func:`locate_pointer`. It never parses the lines above.

Stdlib only; no monitor or Textual import.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import hashlib
import math
import os
import re
import signal
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import agent_sessions  # noqa: E402
import bounded_run  # noqa: E402
import frozen_sitrep as fs  # noqa: E402
import sitrep_cli  # noqa: E402
import sitrep_focus_notes as fn  # noqa: E402
import sitrep_harvest as sh  # noqa: E402
import sitrep_todo as st  # noqa: E402

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2
EXIT_STALE = 3
EXIT_STORE = 4

EXIT_LEASE_HELD = 8  # aitask_agent_sessions.sh (agent_frozen_ops.EXIT_LEASE_HELD)

LEDGER_SUFFIX = ".reviewing"
MARKER_SUFFIX = ".reviewed"
FINDINGS_SUFFIX = ".findings"
LOCK_DIR = ".focus-locks"
LEDGER_HEADER = "sitrep focused review ledger v1"
MARKER_HEADER = "sitrep focused review v1"

DEFAULT_MAX_LINES = 300
DEFAULT_MAX_BYTES = 32768
CAP_MAX_LINES = 2000
CAP_MAX_BYTES = 65536
MIN_MAX_BYTES = 256
MAX_NAMED_MISSING = 8

HARVEST_TIMEOUT_DEFAULT = 180.0
#: The advisory no-signal probe after the harvest's group shutdown (seconds).
GROUP_PROBE_SETTLE = 3.0
_PROBE_POLL = 0.1

LOCK_TIMEOUT_DEFAULT = 10.0
_LOCK_POLL = 0.05
#: `locate` counts matches up to this many, then says `9+`.
MAX_LOCATED = 9

HARVEST_SH = os.path.join(sh.SCRIPTS_DIR, "aitask_sitrep_harvest.sh")
SESSIONS_SH = sh.SESSIONS_SH

_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

RECORD_RE = re.compile(r"\A[0-9a-f]{8}\Z")
INSTANCE_RE = re.compile(r"\A[0-9a-f]{16}\Z")
DIGEST_RE = re.compile(r"\A[0-9a-f]{64}\Z")
# Digit runs are bounded (as in sitrep_focus_notes): int() refuses a very long
# digit string with its own error, so a longer number must not match at all.
_NUM = r"[0-9]{1,12}"
_POS = r"[1-9][0-9]{0,11}"
FROM_RE = re.compile(rf"\AL?({_NUM})(?::({_NUM}))?\Z")
LINES_RE = re.compile(rf"\A({_POS})(?:-({_POS}))?\Z")
SEGMENT_RE = re.compile(rf"\A({_POS})@({_NUM})-({_NUM})\Z")
ITEM_RE = re.compile(rf"\Ac({_POS})\Z")
TASK_ARG_RE = re.compile(r"\At([0-9].*)\Z")
LEDGER_WHOLE_RE = re.compile(rf"\AL({_NUM})-L({_NUM})\Z")
LEDGER_SEG_RE = re.compile(rf"\AS({_POS}):({_NUM})-({_NUM})\Z")
LEASED_RE = re.compile(r"LEASED:([0-9a-f]{8})\|([0-9a-f]{8})")


# --- outcomes -----------------------------------------------------------------

class Refused(Exception):
    """FOCUS_REFUSED:<reason>, exit 1."""


class Stale(Exception):
    """FOCUS_STALE:<id>|<reason>, exit 3."""

    def __init__(self, rid: str, reason: str):
        super().__init__(reason)
        self.rid, self.reason = rid, reason


class Failed(Exception):
    """FOCUS_FAILED:<id>|<reason>, exit 1 (4 when the store is unusable)."""

    def __init__(self, rid: str, reason: str, rc: int = EXIT_REFUSED):
        super().__init__(reason)
        self.rid, self.reason, self.rc = rid, reason, rc


class RangeRefused(Exception):
    """FOCUS_RANGE:..., exit 2."""


class _Busy(Exception):
    """The focus lock stayed held past the timeout."""


def _one_line(s: str) -> str:
    return " ".join(str(s).split())[:200]


# --- bytes and lines ------------------------------------------------------------

def split_lines(data: bytes) -> list:
    """The capture's lines, split on b"\\n" only (the store writer's rule):
    ``count(b"\\n")`` plus an unterminated tail."""
    if not data:
        return []
    parts = data.split(b"\n")
    if data.endswith(b"\n"):
        parts.pop()
    return parts


def line_count(data: bytes) -> int:
    return len(split_lines(data))


def line_spans(data: bytes) -> list:
    """``[(start, end_including_newline), ...]`` per line."""
    spans = []
    pos = 0
    for line in split_lines(data):
        end = pos + len(line)
        nxt = end + 1 if end < len(data) else end
        spans.append((pos, nxt))
        pos = nxt
    return spans


def slice_lines(data: bytes, a: int, b: int) -> bytes:
    """Lines a..b (1-based, inclusive) with their own terminators."""
    spans = line_spans(data)
    return data[spans[a - 1][0]:spans[b - 1][1]]


def instance_token(rec) -> str:
    raw = f"{rec.id}\n{rec.frozen_at}\n{rec.capture_txt}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


# --- display units --------------------------------------------------------------

def _show_char(ch: str) -> str:
    o = ord(ch)
    if ch == "\\":
        return "\\\\"
    if ch == "\t":
        return ch
    if o < 0x20 or o == 0x7F:
        return f"\\x{o:02x}"
    if 0x80 <= o <= 0x9F:
        return f"\\u{o:04x}"
    return ch


def unit_at(b: bytes, i: int) -> tuple:
    """``(next offset, display text)`` of the unit at ``i``: one valid UTF-8
    character, or one invalid byte."""
    c = b[i]
    if c < 0x80:
        n = 1
    elif 0xC2 <= c <= 0xDF:
        n = 2
    elif 0xE0 <= c <= 0xEF:
        n = 3
    elif 0xF0 <= c <= 0xF4:
        n = 4
    else:
        return i + 1, f"\\x{c:02x}"
    chunk = b[i:i + n]
    if len(chunk) < n:
        return i + 1, f"\\x{c:02x}"
    try:
        ch = chunk.decode("utf-8")
    except UnicodeDecodeError:
        return i + 1, f"\\x{c:02x}"
    return i + n, _show_char(ch)


def is_boundary(b: bytes, off: int) -> bool:
    """May a segment start or end at ``off``? Bounded lookback: a lead byte
    is never inside another unit (continuation bytes are 0x80-0xBF), so
    ``off`` is inside a unit only when a lead in the 3 bytes before it starts
    a valid character that extends past it."""
    if off <= 0 or off >= len(b):
        return off in (0, len(b))
    for s in range(max(0, off - 3), off):
        if b[s] >= 0xC2:
            end, _ = unit_at(b, s)
            if end > off:
                return False
    return True


def pack(b: bytes, start: int, limit: int) -> tuple:
    """``(display text, end offset, display bytes)``: units from ``start``
    while their display fits in ``limit`` bytes. Stops at the limit, so the
    cost is bounded by the budget, not by the line."""
    parts = []
    used = 0
    i = start
    while i < len(b):
        nxt, text = unit_at(b, i)
        tb = len(text.encode("utf-8"))
        if used + tb > limit:
            break
        parts.append(text)
        used += tb
        i = nxt
    return "".join(parts), i, used


def unescape(text: str) -> bytes:
    """The exact raw bytes of served text (the inverse of the display)."""
    out = bytearray()
    i = 0
    while i < len(text):
        ch = text[i]
        if ch != "\\":
            out += ch.encode("utf-8")
            i += 1
            continue
        nx = text[i + 1:i + 2]
        if nx == "\\":
            out += b"\\"
            i += 2
        elif nx == "x":
            out.append(int(text[i + 2:i + 4], 16))
            i += 4
        elif nx == "u":
            out += chr(int(text[i + 2:i + 6], 16)).encode("utf-8")
            i += 6
        else:
            raise ValueError(f"bad escape at {i}")
    return bytes(out)


# --- chunking -------------------------------------------------------------------

@dataclass
class Chunk:
    lines: list = field(default_factory=list)       # emitted wire lines
    whole: list = field(default_factory=list)       # line numbers served whole
    segments: list = field(default_factory=list)    # (n, s, e)
    next: "tuple | None" = None                     # (n, off), None at eof


def serve_chunk(lines: list, from_n: int, from_off: int, max_lines: int,
                max_bytes: int) -> Chunk:
    """Pack lines from (from_n, from_off) into one chunk. See the module doc."""
    ch = Chunk()
    n, off = from_n, from_off
    budget = max_bytes
    total = len(lines)
    while n <= total and len(ch.lines) < max_lines:
        raw = lines[n - 1]
        length = len(raw)
        if off == 0:
            head = f"L{n}\t"
            # Render at most what one whole chunk could hold.
            text, end, used = pack(raw, 0, max_bytes - len(head) - 1)
            if end == length:
                cost = len(head) + used + 1
                if cost <= budget:
                    ch.lines.append(head + text)
                    ch.whole.append(n)
                    budget -= cost
                    n += 1
                    continue
                if ch.lines:
                    break  # it fits whole in the next chunk: do not segment it
        # A segment from `off`, filling what is left of the budget.
        prefix_max = len(f"L{n}@{off}-{length}/{length}\t".encode("utf-8")) + 1
        text, i, _used = pack(raw, off, budget - prefix_max)
        if i == off:
            break  # not even one unit fits: the next chunk starts here
        entry = f"L{n}@{off}-{i}/{length}\t{text}"
        ch.lines.append(entry)
        ch.segments.append((n, off, i))
        budget -= len(entry.encode("utf-8")) + 1
        if i == length:
            n, off = n + 1, 0
            continue
        off = i
        break
    ch.next = None if n > total else (n, off)
    return ch


# --- the snapshot ---------------------------------------------------------------

@dataclass
class Snapshot:
    rec: object
    kind: str                      # present | empty | missing
    data: bytes
    digest: str                    # "-" when missing
    total: int
    instance: str
    store_dir: str
    receipt_unreadable: bool = False
    #: the receipt's first three lines are this capture's base in THIS store
    valid: bool = False
    linked: bool = False
    verdict: object = None


def _stat_token(path: str):
    try:
        return fs.stat_version(path)
    except OSError as e:
        return ("err", e.errno)


def _registry():
    try:
        return agent_sessions.load()
    except Exception:  # noqa: BLE001 - malformed or unreadable: never not_found
        raise Refused("registry_unreadable") from None


def _receipt_base(data: bytes, store_dir: str) -> list:
    return sh.receipt_base(data, store_dir)


def _check_root(rec, root: str) -> None:
    """The record consumed must belong to the repository that was checked:
    the record version does not include the root, so it is checked here."""
    rroot = _rec_root(rec)
    if rroot is None:
        raise Refused(f"root_unresolved:{rec.id}")
    if rroot != root:
        raise Refused(f"foreign:{rec.id}")


def _attempt(rid: str, root: str, store_dir: str,
             nonce: "str | None") -> "Snapshot | None":
    rec = _registry().by_id(rid)
    if rec is None:
        raise Stale(rid, "record_gone")
    _check_root(rec, root)
    if nonce is None:
        if not fs.settled(rec):
            raise Refused(_unsettled_reason(rec))
    elif rec.state != agent_sessions.STATE_FROZEN or rec.op_nonce != nonce:
        raise Stale(rid, "lease_lost")
    rver = fs.record_version(rec)
    txt = rec.capture_txt
    data, cver = None, None
    if txt:
        try:
            data, cver = fs.read_versioned(txt)
        except fs.Changed:
            return None
        except OSError:
            raise Refused(f"capture_unreadable:{rid}") from None
    receipt_path = txt + agent_sessions.HARVEST_RECEIPT_SUFFIX if txt else ""
    rlines = None
    unreadable = False
    rver_tok = None
    if data is None:
        kind, data = "missing", b""
        ev = fs.Evidence(no_text=True, capture_ver=cver)
    elif not data:
        kind = "empty"
        ev = fs.Evidence(no_text=True, capture_ver=cver)
    else:
        kind = "present"
        try:
            rdata, receipt_ver = fs.read_versioned(receipt_path)
        except fs.Changed:
            return None
        except OSError:
            rdata, receipt_ver = None, None
            unreadable = True
        rver_tok = receipt_ver if not unreadable else _stat_token(receipt_path)
        if rdata is not None:
            try:
                rlines = rdata.decode("utf-8").split("\n")
            except UnicodeDecodeError:
                unreadable = True
        ev = fs.Evidence(no_text=False, data=data,
                         receipt=None if rlines is None else [x for x in rlines if x],
                         receipt_unreadable=unreadable, capture_ver=cver,
                         receipt_ver=rver_tok)
    valid = linked = False
    if kind == "present" and rlines is not None and not unreadable:
        # Store ownership is checked on its own, whatever the digest says: a
        # receipt naming another store is refused even once it no longer
        # certifies the current bytes.
        stores = [x[len("store="):] for x in rlines if x.startswith("store=")]
        if stores and stores[0] != store_dir:
            raise Refused(f"foreign_store:{rid}")
        valid = rlines[:3] == _receipt_base(data, store_dir)
        linked = valid and f"links={sh.RECEIPT_LINKS}" in rlines[3:]
    try:
        verdict, consumed = fs.derive(rec, ev, fs.read_todo_states)
    except fs.Changed:
        return None
    # --- the publish gate ---
    rec2 = _registry().by_id(rid)
    if rec2 is None or fs.record_version(rec2) != rver or _rec_root(rec2) != root:
        return None
    if nonce is None and not fs.settled(rec2):
        return None
    if txt and _stat_token(txt) != (cver if cver is not None else None):
        return None
    if kind == "present" and _stat_token(receipt_path) != rver_tok:
        return None
    if consumed is not None and \
            _stat_token(os.path.join(consumed[0], "todo.md")) != consumed[1]:
        return None
    digest = hashlib.sha256(data).hexdigest() if kind != "missing" else "-"
    return Snapshot(rec=rec, kind=kind, data=data, digest=digest,
                    total=line_count(data), instance=instance_token(rec),
                    store_dir=store_dir, receipt_unreadable=unreadable,
                    valid=valid, linked=linked, verdict=verdict)


def snapshot(rid: str, root: str, store_dir: str, *,
             nonce: "str | None" = None) -> Snapshot:
    """One gated snapshot (2 attempts) of record ``rid`` of repository
    ``root`` (checked on the record read and again at the gate). ``nonce``:
    read under OUR lease (frozen with that op_nonce) instead of requiring a
    settled record."""
    for _ in range(2):
        got = _attempt(rid, root, store_dir, nonce)
        if got is not None:
            return got
    raise Stale(rid, "changed_during_read")


def check_bound(snap: Snapshot, instance: str, digest: str) -> None:
    rid = snap.rec.id
    if snap.instance != instance:
        raise Stale(rid, "instance_changed")
    if snap.digest != digest:
        raise Stale(rid, "digest_changed")


def _require_capture(snap: Snapshot) -> None:
    if snap.kind == "missing":
        raise Refused(f"capture_missing:{snap.rec.id}")


# --- resolution -----------------------------------------------------------------

def local_root(root_arg: str) -> tuple:
    try:
        root = sitrep_cli._canonical(root_arg)
    except sh.HarvestFailure as e:
        raise Refused(f"root:{e}") from None
    return root, os.path.join(root, sh.STORE_NAME)


def _rec_root(rec) -> "str | None":
    if not rec.root:
        return None
    try:
        return sh.canonical_root(rec.root)[0]
    except sh.HarvestFailure:
        return None


def task_matches(arg: str, task_id: str) -> bool:
    """Is ``arg`` this task id, with or without the leading `t`?"""
    if not task_id:
        return False
    m = TASK_ARG_RE.match(arg)
    want = m.group(1) if m else arg
    have = task_id[1:] if TASK_ARG_RE.match(task_id) else task_id
    return want == have


def record_matches(rec, arg: str) -> bool:
    """Does ``arg`` name ``rec``: its id, its window or its task id? A union of
    exact keys with no precedence (RESOLUTION, module doc)."""
    return bool(rec.id == arg or (rec.window and rec.window == arg)
                or task_matches(arg, rec.task_id))


def _unsettled_reason(rec) -> str:
    if rec.state == agent_sessions.STATE_LIVE:
        return f"live:{rec.id}"
    if rec.state == agent_sessions.STATE_FROZEN:
        return f"in_flight:{rec.id}:leased"
    return f"in_flight:{rec.id}:{rec.state}"


def _check_record(rec) -> None:
    if sh.is_sitrep_window(rec.window):
        raise Refused(f"sitrep_agent:{rec.id}")
    if not fs.settled(rec):
        raise Refused(_unsettled_reason(rec))


def resolve_exact(rid: str, root: str):
    """The versioned verbs' resolution: the record with EXACTLY this id, of
    this repository, settled. No alias matching, so the record validated is
    the record whose capture is opened."""
    rec = _registry().by_id(rid)
    if rec is None:
        raise Refused("not_found")
    rroot = _rec_root(rec)
    if rroot is None:
        raise Refused(f"root_unresolved:{rec.id}")
    if rroot != root:
        raise Refused(f"foreign:{rec.id}")
    _check_record(rec)
    return rec


def resolve(arg: str, root: str):
    """The one settled frozen record of this repository ``arg`` names."""
    sf = _registry()
    matches = {}
    for rec in sf.sessions:
        if record_matches(rec, arg):
            matches.setdefault(rec.id, rec)
    local = []
    exact_other = None
    for rec in matches.values():
        rroot = _rec_root(rec)
        if rroot == root:
            local.append(rec)
        elif rec.id == arg:
            exact_other = (rec, rroot)
    if not local:
        if exact_other is not None:
            rec, rroot = exact_other
            raise Refused(f"root_unresolved:{rec.id}" if rroot is None
                          else f"foreign:{rec.id}")
        raise Refused("not_found")
    if len(local) > 1:
        listed = ",".join(f"{r.id}:{r.state}:{r.window or '-'}"
                          for r in sorted(local, key=lambda r: (r.frozen_at, r.id)))
        raise Refused(f"ambiguous:{listed}")
    rec = local[0]
    _check_record(rec)
    return rec


def _open_regular(path: str, dir_fd: "int | None" = None):
    """Open a regular file for reading bytes; OSError for anything else.
    O_NONBLOCK and the check on the open descriptor: a FIFO under this name
    must not block a caller that may hold the focus lock."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError(errno.EINVAL, "not a regular file")
    return os.fdopen(fd, "rb")


# --- the coverage ledger --------------------------------------------------------

def ledger_path(snap: Snapshot) -> str:
    return snap.rec.capture_txt + LEDGER_SUFFIX


def read_ledger(snap: Snapshot) -> tuple:
    """``(whole intervals [(a, b)], segments {n: [(s, e)]})`` bound to this
    digest and instance; empty when absent, unreadable or for other bytes."""
    try:
        with _open_regular(ledger_path(snap)) as fh:
            lines = fh.read().decode("utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        return [], {}
    if lines[:3] != [LEDGER_HEADER, f"sha256={snap.digest}",
                     f"instance={snap.instance}"]:
        return [], {}
    whole, segs = [], {}
    for line in lines[3:]:
        m = LEDGER_WHOLE_RE.match(line)
        if m:
            whole.append((int(m.group(1)), int(m.group(2))))
            continue
        m = LEDGER_SEG_RE.match(line)
        if m:
            segs.setdefault(int(m.group(1)), []).append((int(m.group(2)), int(m.group(3))))
    return whole, segs


def _merge(intervals, adjacent: int) -> list:
    out = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1] + adjacent:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def add_served(snap: Snapshot, whole_lines: list, segments: list,
               eof_empty: bool = False) -> None:
    """Merge one chunk's served ranges into the ledger (atomic replace).
    Call it only inside :func:`_locked_binding`, with the snapshot that
    yields: this read-modify-write neither locks nor checks the binding."""
    whole, segs = read_ledger(snap)
    _pause("ledger")
    whole = whole + [(n, n) for n in whole_lines]
    if eof_empty:
        whole.append((0, 0))
    for n, s, e in segments:
        segs.setdefault(n, []).append((s, e))
    whole = _merge(whole, 1)
    body = [LEDGER_HEADER, f"sha256={snap.digest}", f"instance={snap.instance}"]
    body += [f"L{a}-L{b}" for a, b in whole]
    for n in sorted(segs):
        if any(a <= n <= b for a, b in whole):
            continue
        body += [f"S{n}:{s}-{e}" for s, e in _merge(segs[n], 0)]
    _atomic_write(ledger_path(snap), "\n".join(body) + "\n")


def coverage(snap: Snapshot) -> tuple:
    """``(covered lines, missing ranges, eof recorded)``."""
    whole, segs = read_ledger(snap)
    eof = any(a == 0 for a, _b in whole)
    lines = split_lines(snap.data)
    covered = 0
    missing = []
    run = None                      # an open run of wholly unserved lines

    def close_run():
        nonlocal run
        if run is not None:
            missing.append(f"L{run[0]}-L{run[1]}")
            run = None

    for n, raw in enumerate(lines, 1):
        if any(a <= n <= b for a, b in whole):
            close_run()
            covered += 1
            continue
        length = len(raw)
        gaps = []
        pos = 0
        for s, e in _merge(segs.get(n, []), 0):
            if s > pos:
                gaps.append((pos, s))
            pos = max(pos, e)
        if pos < length:
            gaps.append((pos, length))
        if not gaps and length > 0:
            close_run()
            covered += 1
        elif not segs.get(n):
            run = (run[0], n) if run is not None else (n, n)
        else:
            close_run()
            missing += [f"L{n}@{s}-{e}" for s, e in gaps]
    close_run()
    return covered, missing, eof


def served_prefix(snap: Snapshot):
    """The first position the ledger does not cover, as ``(n, off)``, or
    fn.EOF. Same rules as :func:`coverage`."""
    whole, segs = read_ledger(snap)
    lines = split_lines(snap.data)
    if not lines:
        return fn.EOF if any(a == 0 for a, _b in whole) else (1, 0)
    for n, raw in enumerate(lines, 1):
        if any(a <= n <= b for a, b in whole):
            continue
        pos = 0
        for s, e in _merge(segs.get(n, []), 0):
            if s > pos:
                break
            pos = max(pos, e)
        if pos < len(raw) or not raw:
            return n, pos
    return fn.EOF


def _missing_text(missing: list) -> str:
    if len(missing) <= MAX_NAMED_MISSING:
        return ",".join(missing)
    return ",".join(missing[:MAX_NAMED_MISSING]) + \
        f",+{len(missing) - MAX_NAMED_MISSING} more"


# --- the completion marker ------------------------------------------------------

def marker_path(snap: Snapshot) -> str:
    return snap.rec.capture_txt + MARKER_SUFFIX


def marker_state(snap: Snapshot) -> tuple:
    """``(state, fields)``: done | no | stale (fields['why']) | unreadable."""
    if not snap.rec.capture_txt:
        return "no", {}
    try:
        # Read under the focus lock by `complete`: a FIFO must not block it.
        with _open_regular(marker_path(snap)) as fh:
            lines = fh.read().decode("utf-8").split("\n")
    except FileNotFoundError:
        return "no", {}
    except (OSError, UnicodeDecodeError):
        return "unreadable", {}
    if not lines or lines[0] != MARKER_HEADER:
        return "unreadable", {}
    fields = {}
    for line in lines[1:]:
        k, sep, v = line.partition("=")
        if sep:
            fields[k] = v
    for key in ("record", "instance", "sha256", "store", "lines", "items", "at"):
        if key not in fields:
            return "unreadable", {}
    if fields["sha256"] != snap.digest:
        return "stale", dict(fields, why="digest")
    if fields["instance"] != snap.instance or fields["record"] != snap.rec.id:
        return "stale", dict(fields, why="instance")
    if fields["store"] != snap.store_dir:
        return "stale", dict(fields, why="store")
    return "done", fields


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write(target: str, text: str) -> None:
    tmp = f"{target}.{os.getpid()}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --- the focus lock -------------------------------------------------------------

def _pause(point: str) -> None:
    """Test seam (see the module doc): announce ``point`` in
    ``<fifo>.reached``, then block until one line is written to the fifo."""
    fifo = os.environ.get("AITASK_SITREP_FOCUS_PAUSE_FIFO", "")
    if not fifo or os.environ.get("AITASK_SITREP_FOCUS_PAUSE_AT", "") != point:
        return
    with open(fifo + ".reached", "w", encoding="utf-8") as fh:
        fh.write(point + "\n")
    with open(fifo, encoding="utf-8") as fh:
        fh.readline()


def _lock_timeout() -> float:
    raw = os.environ.get("AITASK_SITREP_FOCUS_LOCK_TIMEOUT", "")
    try:
        value = float(raw) if raw else LOCK_TIMEOUT_DEFAULT
    except ValueError:
        return LOCK_TIMEOUT_DEFAULT
    return value if math.isfinite(value) and value > 0 else LOCK_TIMEOUT_DEFAULT


def _lock_path(rid: str) -> str:
    """Keyed by record id and outside the capture directory, so it is the same
    lock before and after a restore + re-freeze (see the module doc)."""
    return os.path.join(os.path.realpath(agent_sessions.frozen_root()), LOCK_DIR,
                        f"{rid}.lock")


@contextmanager
def _focus_lock(rid: str):
    """Hold the record's focus lock; _Busy after the timeout. OSError when the
    lock directory is redirected (a symlink): nothing behind it is touched."""
    parent, name = os.path.split(_lock_path(rid))
    os.makedirs(parent, mode=0o700, exist_ok=True)
    dfd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            os.fchmod(dfd, 0o700)                # makedirs' mode is umasked
        except OSError:
            pass
        fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
    finally:
        os.close(dfd)
    try:
        deadline = time.monotonic() + _lock_timeout()
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise _Busy() from None
            time.sleep(_LOCK_POLL)
        yield
    finally:
        os.close(fd)                             # releases the lock


def _rebind(snap: Snapshot, root: str) -> Snapshot:
    """A fresh snapshot of ``snap``'s record, still bound to the same instance
    and digest; Stale / Refused otherwise."""
    cur = snapshot(snap.rec.id, root, snap.store_dir)
    _require_capture(cur)
    check_bound(cur, snap.instance, snap.digest)
    return cur


@contextmanager
def _locked_binding(snap: Snapshot, root: str, point: str):
    """The only way to write the ledger, the findings file or the completion
    marker: the focus lock, then the binding checked again under it. A stale
    writer reads a newer
    reviewer's file as empty ("other bytes") and would replace it; here it is
    refused first, and newer progress can only land under the same lock."""
    _pause(f"{point}_prelock")
    with _focus_lock(snap.rec.id):
        yield _rebind(snap, root)


# --- the findings file ----------------------------------------------------------

def findings_path(snap: Snapshot) -> str:
    return snap.rec.capture_txt + FINDINGS_SUFFIX


def read_findings(snap: Snapshot) -> tuple:
    """``(fn.Findings, why)``: an empty list when there is no file (``why``
    "") or when its contents were read and discarded (digest | instance |
    unreadable). A file that could not be READ is Failed, never an empty list:
    the error says nothing about the contents, and `note` would replace them."""
    if snap.kind == "missing":
        return fn.Findings(), ""
    try:
        with _open_regular(findings_path(snap)) as fh:
            data = fh.read()
    except FileNotFoundError:
        return fn.Findings(), ""
    except OSError as e:
        raise Failed(snap.rec.id,
                     f"findings_unreadable:{_one_line(e.strerror or e)}") from None
    found, why = fn.parse_file(data, snap.digest, snap.instance)
    if found is not None and found.through != fn.EOF \
            and not valid_cursor(split_lines(snap.data), *found.through):
        found, why = None, "unreadable"
    return (fn.Findings(), why) if found is None else (found, "")


def _remaining_bytes(snap: Snapshot, through) -> int:
    """Capture bytes from ``through`` to the end."""
    if through == fn.NONE:
        return len(snap.data)
    if through == fn.EOF or not snap.data:
        return 0
    n, off = through
    return len(snap.data) - (line_spans(snap.data)[n - 1][0] + off)


def write_marker(snap: Snapshot, items: str) -> str:
    at = _now_iso()
    text = "\n".join([
        MARKER_HEADER, f"record={snap.rec.id}", f"instance={snap.instance}",
        f"sha256={snap.digest}", f"store={snap.store_dir}", f"lines={snap.total}",
        f"items={items}", f"at={at}"]) + "\n"
    _atomic_write(marker_path(snap), text)
    return at


# --- verbs ----------------------------------------------------------------------

def _out(line: str) -> None:
    print(line, flush=True)


@dataclass(frozen=True)
class ShowStatus:
    """What `show` reports about one :class:`Snapshot`, as data. `show` prints
    it; lib/frozen_processing.py derives the processing statuses from it."""
    record: object
    task: str                      # t<N> | -
    instance: str
    digest: str                    # "-" when missing
    bytes: int
    lines: int
    kind: str                      # present | empty | missing
    #: not_needed | receipt_unreadable | certified_linked | certified_unlinked
    #: | uncertified (the ordered base in THIS store, not the drop's rule)
    harvest: str
    badge_state: str
    badge_reason: str
    links: tuple                   # ((triage|review, c<N>, item state), ...)
    covered: int
    eof: bool                      # the ledger records an empty capture's eof read
    noted: "int | None"            # None: the findings list cannot be read
    through: str                   # "" when noted is None
    reviewed: str                  # done | no | stale | unreadable
    reviewed_fields: dict = field(default_factory=dict)


def show_status(snap: Snapshot) -> ShowStatus:
    rec = snap.rec
    if snap.kind != "present":
        harvest = "not_needed"
    elif snap.receipt_unreadable:
        harvest = "receipt_unreadable"
    elif snap.valid:
        harvest = "certified_linked" if snap.linked else "certified_unlinked"
    else:
        harvest = "uncertified"
    v = snap.verdict
    links = tuple(("triage", cid, state) for cid, state in v.triage) + \
        tuple(("review", cid, state) for cid, state in v.review)
    covered, eof = 0, False
    if snap.kind != "missing":
        covered, _missing, eof = coverage(snap)
    try:
        found, _why = read_findings(snap)
        noted, through = found.count, fn.pos_text(found.through)
    except Failed:
        noted, through = None, ""
    reviewed, fields = marker_state(snap)
    return ShowStatus(
        record=rec,
        task=(f"t{rec.task_id}" if rec.task_id and not rec.task_id.startswith("t")
              else (rec.task_id or "-")),
        instance=snap.instance, digest=snap.digest, bytes=len(snap.data),
        lines=snap.total, kind=snap.kind, harvest=harvest, badge_state=v.state,
        badge_reason=v.reason, links=links, covered=covered, eof=eof, noted=noted,
        through=through, reviewed=reviewed, reviewed_fields=fields)


def cmd_show(args, root: str, store_dir: str) -> int:
    rec = resolve_exact(args.id, root) if args.id else resolve(args.agent, root)
    s = show_status(snapshot(rec.id, root, store_dir))
    rec = s.record
    _out(f"FOCUS_RECORD:{rec.id}|{rec.window or '-'}|{s.task}|{rec.frozen_at or '-'}")
    _out(f"INSTANCE:{s.instance}")
    _out(f"CAPTURE:{s.digest}|bytes={s.bytes}|lines={s.lines}|{s.kind}")
    _out("HARVEST:" + s.harvest.replace("certified_", "certified|"))
    _out(f"BADGE:{s.badge_state}" + (f"|{s.badge_reason}" if s.badge_reason else ""))
    for link, cid, state in s.links:
        _out(f"LINK:{link}|{cid}|{state}")
    _out(f"COVERAGE:{s.covered}/{s.lines}"
         + ("|eof" if s.lines == 0 and s.eof else ""))
    _out("NOTED:unreadable" if s.noted is None
         else f"NOTED:{s.noted}|through={s.through}")
    if s.reviewed == "done":
        _out(f"REVIEWED:done|{s.reviewed_fields['at']}|items={s.reviewed_fields['items']}")
    elif s.reviewed == "stale":
        _out(f"REVIEWED:stale|{s.reviewed_fields['why']}")
    else:
        _out(f"REVIEWED:{s.reviewed}")
    return EXIT_OK


def _parse_from(rid: str, value: str) -> tuple:
    m = FROM_RE.match(value)
    if not m:
        raise argparse.ArgumentTypeError(f"--from must be [L]<n>[:<off>]: {value!r}")
    return int(m.group(1)), int(m.group(2) or 0)


def valid_cursor(lines: list, n: int, off: int) -> bool:
    """Is ``(n, off)`` a place `read` can start from (and `note` can end at)?"""
    if not lines:
        return n <= 1 and off == 0
    if not 1 <= n <= len(lines):
        return False
    raw = lines[n - 1]
    return off == 0 or (off < len(raw) and is_boundary(raw, off))


def cmd_read(args, root: str, store_dir: str) -> int:
    rid = args.id
    resolve_exact(rid, root)
    snap = snapshot(rid, root, store_dir)
    _require_capture(snap)
    check_bound(snap, args.instance, args.digest)
    n, off = args.from_
    lines = split_lines(snap.data)
    total = len(lines)
    if not valid_cursor(lines, n, off):
        raise RangeRefused(f"FOCUS_RANGE:{rid}|from={n}:{off}|of={total}")
    if total == 0:
        body = [f"CHUNK:{rid}|from=L0:0|of=0", f"CHUNK_END:{rid}|eof"]
        if not _deliver(body):
            return EXIT_REFUSED
        warn = _record_served(snap, root, [], [], eof_empty=True)
    else:
        ch = serve_chunk(lines, n, off, args.max_lines, args.max_bytes)
        end = (f"CHUNK_END:{rid}|eof" if ch.next is None
               else f"CHUNK_END:{rid}|next=L{ch.next[0]}:{ch.next[1]}")
        body = [f"CHUNK:{rid}|from=L{n}:{off}|of={total}", *ch.lines, end]
        # Coverage is credited only for a chunk that was delivered: written
        # and flushed. A failed delivery records nothing (read again).
        if not _deliver(body):
            return EXIT_REFUSED
        warn = _record_served(snap, root, ch.whole, ch.segments)
    if warn:
        _out(warn)
    return EXIT_OK


def _deliver(lines: list) -> bool:
    """Write and flush the chunk; False when stdout failed (nothing is
    credited). stdout is then pointed at /dev/null so the interpreter's own
    exit flush cannot fail again."""
    try:
        sys.stdout.write("".join(f"{x}\n" for x in lines))
        sys.stdout.flush()
        return True
    except OSError:
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)
        except OSError:
            pass
        print("sitrep focus: chunk not delivered; no coverage recorded",
              file=sys.stderr)
        return False


def _record_served(snap, root: str, whole, segments, eof_empty: bool = False) -> str:
    """Credit one delivered chunk. Returns the warning line when the ledger
    could not be written; Stale / Refused (the binding moved) propagate."""
    try:
        with _locked_binding(snap, root, "ledger") as cur:
            add_served(cur, whole, segments, eof_empty=eof_empty)
    except _Busy:
        return f"FOCUS_WARN:{snap.rec.id}|ledger_unwritable:busy"
    except OSError as e:
        return f"FOCUS_WARN:{snap.rec.id}|ledger_unwritable:{_one_line(e.strerror or e)}"
    return ""


def _read_findings_input(path: "str | None") -> list:
    """The input lines of `note` (bytes), without the final newline's empty
    tail. OSError when the file cannot be read."""
    if path is None:
        return []
    if path == "-":
        data = sys.stdin.buffer.read()
    else:
        with open(path, "rb") as fh:
            data = fh.read()
    return split_lines(data)


def _note_locked(snap: Snapshot, root: str, after, through, raw_lines: list) -> int:
    """`note`'s read-validate-write; returns the new total. Nothing is written
    unless every check passed."""
    rid = snap.rec.id
    with _locked_binding(snap, root, "note") as cur:
        found, why = read_findings(cur)
        _pause("note")
        if why:
            _out(f"FOCUS_WARN:{rid}|findings_discarded:{why}")
        noted = fn.pos_text(found.through)
        if after != found.through:
            raise Refused(f"stale_cursor|noted={noted}")
        want = fn.pos_text(through)
        lines = split_lines(cur.data)
        if through != fn.EOF and not valid_cursor(lines, *through):
            raise RangeRefused(f"FOCUS_RANGE:{rid}|through={want}|of={len(lines)}")
        if fn.pos_key(through) <= fn.pos_key(after):
            raise Refused(f"not_after|through={want}|noted={noted}")
        served = served_prefix(cur)
        if fn.pos_key(served) < fn.pos_key(through):
            raise Refused(f"not_served|through={want}|served={fn.pos_text(served)}")
        rows = list(found.rows)
        for k, raw in enumerate(raw_lines, 1):
            try:
                rows.append(fn.validate_finding(raw, lines, through, is_boundary))
            except fn.BadFinding as e:
                raise Refused(f"bad_finding|{k}|{e}") from None
        new = fn.Findings(through, rows)
        if new.count > fn.MAX_FINDINGS:
            raise Refused(f"findings_full|count|{new.count}|{fn.MAX_FINDINGS}")
        if new.size > fn.MAX_LIST_BYTES:
            raise Refused(f"findings_full|bytes|{new.size}|{fn.MAX_LIST_BYTES}")
        _atomic_write(findings_path(cur), fn.render_file(cur.digest, cur.instance, new))
        return new.count


def cmd_note(args, root: str, store_dir: str) -> int:
    rid = args.id
    try:
        raw_lines = _read_findings_input(args.findings_file)
    except OSError as e:
        print(f"sitrep focus: cannot read --findings-file: {_one_line(e.strerror or e)}",
              file=sys.stderr)
        return EXIT_USAGE
    resolve_exact(rid, root)
    snap = snapshot(rid, root, store_dir)
    _require_capture(snap)
    check_bound(snap, args.instance, args.digest)
    try:
        total = _note_locked(snap, root, args.after, args.through, raw_lines)
    except _Busy:
        raise Refused(f"busy_review:{rid}") from None
    except OSError as e:
        raise Failed(rid, f"findings_unwritable:{_one_line(e.strerror or e)}") from None
    post = snapshot(rid, root, store_dir)
    check_bound(post, args.instance, args.digest)
    _out(f"FOCUS_NOTED:{rid}|through={fn.pos_text(args.through)}"
         f"|added={len(raw_lines)}|count={total}")
    return EXIT_OK


def cmd_notes(args, root: str, store_dir: str) -> int:
    rid = args.id
    resolve_exact(rid, root)
    snap = snapshot(rid, root, store_dir)
    _require_capture(snap)
    check_bound(snap, args.instance, args.digest)
    found, why = read_findings(snap)
    if args.from_k is not None:
        if not 1 <= args.from_k <= found.count + 1:
            raise RangeRefused(f"FOCUS_RANGE:{rid}|from={args.from_k}|of={found.count}")
        for line in fn.render_page(rid, found.rows, args.from_k,
                                   args.max_findings or fn.DEFAULT_PAGE_ROWS):
            _out(line)
        return EXIT_OK
    if why:
        _out(f"FINDINGS_DISCARDED:{rid}|{why}")
    _out(f"FINDINGS:{rid}|through={fn.pos_text(found.through)}|count={found.count}"
         f"|bytes={found.size}|remaining={_remaining_bytes(snap, found.through)}"
         f"|state={'closed' if found.through == fn.EOF else 'open'}")
    return EXIT_OK


def _retained_bytes(store_dir: str, hexname: str) -> "bytes | None":
    """The retained file's bytes, or None unless it is what the store's writer
    puts there: a regular file (no symlink) directly in this store's own
    sources/ (no symlink either), within the size cap, whose bytes hash to its
    name."""
    try:
        dfd = os.open(os.path.join(store_dir, "sources"),
                      os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fh = _open_regular(f"{hexname}.txt", dir_fd=dfd)
        finally:
            os.close(dfd)
        with fh:
            data = fh.read(st.MAX_RETAIN_BYTES + 1)
    except OSError:
        return None
    if len(data) > st.MAX_RETAIN_BYTES or sh.hex16(data) != hexname:
        return None
    return data


def locate_passage(lines: list, passage: bytes):
    """Yield every eligible match of ``passage`` in capture order (the rule is
    in the module doc). A passage inside a longer line counts only when it was
    retained as a segment, so a line `ready` is never found in `not ready`."""
    want = split_lines(passage)
    k = len(want)
    segment = k == 1 and not passage.endswith(b"\n")
    for i, raw in enumerate(lines):
        if raw == want[0] and lines[i:i + k] == want:
            yield f"L{i + 1}-L{i + k}"
        elif segment:
            s = raw.find(passage)
            while s >= 0:
                e = s + len(passage)
                if is_boundary(raw, s) and is_boundary(raw, e):
                    yield f"L{i + 1}@{s}-{e}"
                s = raw.find(passage, s + 1)


def locate_pointer(lines: list, store_dir: str, pointer: str) -> tuple:
    """``(matches, first match)`` of a retained ``capture:`` pointer in the
    capture's ``lines``; counting stops one past MAX_LOCATED. Refused when the
    pointer cannot be read or its passage is empty (`locate`, module doc)."""
    m = st.CAPTURE_RE.match(pointer)
    if not m:
        raise Refused(f"pointer_unreadable|{pointer}")
    hexname, first_no, last_no = m.groups()
    last_no = last_no or first_no
    data = _retained_bytes(store_dir, hexname)
    # A retained file has at most MAX_RETAIN_BYTES lines. Longer numbers are
    # out of bounds, and int() raises on very long ones.
    if data is None or max(len(first_no), len(last_no)) > len(str(st.MAX_RETAIN_BYTES)) \
            or not int(first_no) <= int(last_no) <= line_count(data):
        raise Refused(f"pointer_unreadable|{pointer}")
    passage = slice_lines(data, int(first_no), int(last_no))
    if not any(split_lines(passage)):
        raise Refused("empty_passage")
    first = None
    n = 0
    for where in locate_passage(lines, passage):
        first = first or where
        n += 1
        if n > MAX_LOCATED:
            break
    return n, first


def cmd_locate(args, root: str, store_dir: str) -> int:
    rid = args.id
    resolve_exact(rid, root)
    snap = snapshot(rid, root, store_dir)
    _require_capture(snap)
    check_bound(snap, args.instance, args.digest)
    n, first = locate_pointer(split_lines(snap.data), store_dir, args.pointer)
    shown = f"{MAX_LOCATED}+" if n > MAX_LOCATED else str(n)
    _out(f"FOCUS_LOCATED:{rid}|{args.pointer}|found={shown}"
         + (f"|first={first}" if first else ""))
    return EXIT_OK


def _store_ignored(root: str) -> bool:
    if not sh._inside_work_tree(root):
        return True  # a non-git root needs no rule
    rc, _ = sh._git(root, "check-ignore", "-q", f"{sh.STORE_NAME}/todo.md")
    return rc == 0


def _passage_checks(rid: str, data: bytes, first_line: int) -> None:
    if not data:
        raise Refused("empty_passage")
    if len(data) > st.MAX_RETAIN_BYTES:
        raise Refused(f"too_large|{len(data)}|{st.MAX_RETAIN_BYTES}")
    for k, raw in enumerate(data.split(b"\n")):
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            raise Refused(f"not_utf8|L{first_line + k}") from None
        if b"\0" in raw:
            raise Refused(f"nul|L{first_line + k}")


def cmd_retain(args, root: str, store_dir: str) -> int:
    rid = args.id
    resolve_exact(rid, root)
    snap = snapshot(rid, root, store_dir)
    _require_capture(snap)
    check_bound(snap, args.instance, args.digest)
    lines = split_lines(snap.data)
    total = len(lines)
    seg = SEGMENT_RE.match(args.lines)
    if seg:
        n, s, e = (int(x) for x in seg.groups())
        if not 1 <= n <= total or e > len(lines[n - 1]) or s > e:
            raise RangeRefused(f"FOCUS_RANGE:{rid}|lines={args.lines}|of={total}")
        raw = lines[n - 1]
        if s == e:
            raise Refused("empty_passage")
        passage = raw[s:e]
        if not is_boundary(raw, s) or not is_boundary(raw, e):
            raise Refused(f"not_utf8|L{n}")
        _passage_checks(rid, passage, n)
        where = f"L{n}@{s}-{e}"
    else:
        m = LINES_RE.match(args.lines)
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if not 1 <= a <= b <= total:
            raise RangeRefused(f"FOCUS_RANGE:{rid}|lines={args.lines}|of={total}")
        passage = slice_lines(snap.data, a, b)
        _passage_checks(rid, passage, a)
        where = f"L{a}-L{b}"
    if not _store_ignored(root):
        raise Refused("store_not_ignored")
    try:
        ptr = sh.Store(root, store_dir).retain(passage)
    except sh.HarvestFailure as e:
        reason = str(e)
        rc = EXIT_STORE if reason.startswith("writer:store_unusable") else EXIT_REFUSED
        raise Failed(rid, reason, rc) from None
    post = snapshot(rid, root, store_dir)
    check_bound(post, args.instance, args.digest)
    _out(f"FOCUS_RETAINED:{rid}|{ptr}|capture={where}")
    return EXIT_OK


def _complete_locked(snap: Snapshot, root: str, items: str, nums: list) -> tuple:
    """`complete`'s checks and its marker write, under the focus lock with the
    binding checked again; ``("written" | "exists", at)``. A newer reviewer's
    reads, notes and `complete` all need this lock, so a stale `complete`
    cannot replace that reviewer's marker."""
    rid = snap.rec.id
    with _locked_binding(snap, root, "complete") as cur:
        if cur.kind == "present" and not cur.valid:
            raise Refused("not_harvested")
        _covered, missing, eof = coverage(cur)
        if cur.kind == "empty":
            if not eof:
                raise Refused("not_fully_read|missing=eof")
        elif missing:
            raise Refused(f"not_fully_read|missing={_missing_text(missing)}")
        if nums:
            try:
                have, _ver, _sha = fs.read_todo_states(cur.store_dir)
            except FileNotFoundError:
                have = {}
            except (OSError, UnicodeDecodeError, st.FormatError, fs.Changed) as e:
                raise Failed(rid, f"store_unusable:{_one_line(e)}", EXIT_STORE) from None
            for num in nums:
                if num not in have:
                    raise Refused(f"unknown_item:c{num}")
        state, fields = marker_state(cur)
        _pause("complete")
        if state == "done":
            return "exists", fields["at"]
        return "written", write_marker(cur, items)


def cmd_complete(args, root: str, store_dir: str) -> int:
    rid = args.id
    resolve_exact(rid, root)
    snap = snapshot(rid, root, store_dir)
    _require_capture(snap)
    check_bound(snap, args.instance, args.digest)
    items = args.items
    nums = [] if items == "none" else \
        [int(ITEM_RE.match(x).group(1)) for x in items.split(",")]
    try:
        kind, at = _complete_locked(snap, root, items, nums)
    except _Busy:
        raise Refused(f"busy_review:{rid}") from None
    except OSError as e:
        raise Failed(rid, f"marker_unwritable:{_one_line(e.strerror or e)}") from None
    post = snapshot(rid, root, store_dir)
    check_bound(post, args.instance, args.digest)
    _out(f"FOCUS_COMPLETE:{rid}|{kind}|{at}")
    return EXIT_OK


# --- harvest --------------------------------------------------------------------

def _harvest_timeout() -> float:
    raw = os.environ.get("AITASK_SITREP_HARVEST_TIMEOUT", "")
    try:
        value = float(raw) if raw else HARVEST_TIMEOUT_DEFAULT
    except ValueError:
        return HARVEST_TIMEOUT_DEFAULT
    return value if value > 0 else HARVEST_TIMEOUT_DEFAULT


def _sessions(*argv: str) -> tuple:
    try:
        p = subprocess.run([SESSIONS_SH, *argv], capture_output=True, text=True,
                           timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, f"ERROR:{e}"
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def _probe_group_gone(pgid: int, settle: "float | None" = None) -> bool:
    """No signals: True once ``killpg(pgid, 0)`` answers ESRCH within
    ``settle`` seconds. ADVISORY -- an exited member not yet reaped still
    counts, so False decides nothing."""
    settle = GROUP_PROBE_SETTLE if settle is None else settle
    deadline = time.monotonic() + settle
    while True:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(_PROBE_POLL)


def _die_by(signum: int) -> int:
    sys.stdout.flush()
    sys.stderr.flush()
    signal.signal(signum, signal.SIG_DFL)
    os.kill(os.getpid(), signum)
    return 128 + signum


def _run_harvest(rid: str, backfill: bool, digest: str, nonce: str, root: str,
                 received: list, out: list) -> str:
    """Run the guarded `record` harvest in its own process group. Appends its
    stdout lines to ``out``; returns its final line ("" when none)."""
    cmd = [HARVEST_SH, "record", rid]
    if backfill:
        cmd.append("--backfill-links")
    cmd += ["--expect-sha256", digest, "--expect-lease", nonce]
    timeout = _harvest_timeout()
    pgid = []
    try:
        res = bounded_run.run_bounded(cmd, timeout, cwd=root,
                                      on_start=lambda p: pgid.append(p.pid),
                                      cancelled=lambda: bool(received))
    except subprocess.TimeoutExpired as e:
        out.extend((e.output or "").splitlines())
        raise Failed(rid, f"harvest_timeout:{timeout:g}s") from None
    except bounded_run.Cancelled:
        raise Failed(rid, "harvest_cancelled") from None
    except OSError as e:
        raise Failed(rid, f"harvest_spawn:{_one_line(e.strerror or e)}") from None
    finally:
        if pgid and not _probe_group_gone(pgid[0]):
            out.append(f"FOCUS_WARN:{rid}|harvest_group_unconfirmed")
    if res.stderr:
        sys.stderr.write(res.stderr)
    lines = [x for x in res.stdout.splitlines() if x]
    out.extend(lines)
    return lines[-1] if lines else ""


def cmd_harvest(args, root: str, store_dir: str) -> int:
    rid = args.id
    resolve_exact(rid, root)
    snap = snapshot(rid, root, store_dir)
    _require_capture(snap)
    check_bound(snap, args.instance, args.digest)
    if snap.kind == "empty":
        _out(f"FOCUS_HARVEST:{rid}|nothing_to_harvest")
        return EXIT_OK
    if snap.valid and snap.linked:
        _out(f"FOCUS_HARVEST:{rid}|already")
        return EXIT_OK
    backfill = snap.valid and not snap.linked

    received: list = []

    def _record(signum, _frame):
        if not received:
            received.append(signum)

    previous = {sig: signal.signal(sig, _record) for sig in _SIGNALS}
    out: list = []
    nonce = ""
    final = ""
    error = None
    try:
        rc, text = _sessions("lease-take", rid, "--owner-pid", str(os.getpid()))
        m = LEASED_RE.search(text)
        if rc == EXIT_LEASE_HELD:
            raise Refused(f"busy:{rid}")
        if rc != 0 or not m or m.group(1) != rid:
            raise Failed(rid, f"lease_take_failed:{_one_line(text)}")
        nonce = m.group(2)
        if not received:
            lsnap = snapshot(rid, root, store_dir, nonce=nonce)
            check_bound(lsnap, args.instance, args.digest)
            final = _run_harvest(rid, backfill, args.digest, nonce, root, received, out)
    except (Refused, Stale, Failed) as e:
        error = e
    finally:
        # This live process releases the lease itself, after the bounded
        # shutdown inside run_bounded and the advisory probe -- no longer wait.
        if nonce:
            rc, text = _sessions("lease-release", rid, "--nonce", nonce)
            if rc != 0:
                out.append(f"FOCUS_WARN:{rid}|lease_release_failed:{_one_line(text)}")
        if not received:
            for sig, handler in previous.items():
                signal.signal(sig, signal.SIG_DFL if handler is None else handler)
    for line in out:
        _out(line)
    if received:
        return _die_by(received[0])
    if error is not None:
        raise error
    if final.startswith("HARVEST_FAILED:"):
        reason = final.split("|", 1)[1] if "|" in final else final
        if reason in ("capture_changed", "lease_lost"):
            raise Stale(rid, reason)
        rc = EXIT_STORE if reason.startswith("writer:store_unusable") else EXIT_REFUSED
        raise Failed(rid, f"harvest:{reason}", rc)
    if not (final.startswith("HARVESTED:") or final.startswith("HARVEST_NONE:")):
        raise Failed(rid, f"harvest:no_result:{_one_line(final) or '-'}")
    post = snapshot(rid, root, store_dir)
    check_bound(post, args.instance, args.digest)
    if not post.valid:
        raise Failed(rid, "harvest:no_receipt")
    _out(f"FOCUS_HARVEST:{rid}|{'backfilled' if backfill else 'ran'}")
    return EXIT_OK


# --- CLI ------------------------------------------------------------------------

def _record_id(value: str) -> str:
    if not RECORD_RE.match(value):
        raise argparse.ArgumentTypeError("record id must be 8 lowercase hex")
    return value


def _instance(value: str) -> str:
    if not INSTANCE_RE.match(value):
        raise argparse.ArgumentTypeError("--instance must be 16 lowercase hex")
    return value


def _digest(value: str) -> str:
    if not DIGEST_RE.match(value):
        raise argparse.ArgumentTypeError("--digest must be 64 lowercase hex")
    return value


def _agent(value: str) -> str:
    if not value or any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        raise argparse.ArgumentTypeError("agent must be a non-empty name or id")
    return value


def _bounded_int(lo: int, hi: int, name: str):
    def conv(value: str) -> int:
        try:
            n = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{name} must be an integer") from None
        if not lo <= n <= hi:
            raise argparse.ArgumentTypeError(f"{name} must be {lo}..{hi}")
        return n
    return conv


def _lines_arg(value: str) -> str:
    if not (LINES_RE.match(value) or SEGMENT_RE.match(value)):
        raise argparse.ArgumentTypeError("--lines must be <a>, <a>-<b> or <n>@<s>-<e>")
    return value


def _items_arg(value: str) -> str:
    if value == "none":
        return value
    parts = value.split(",")
    if not all(ITEM_RE.match(p) for p in parts) or len(set(parts)) != len(parts):
        raise argparse.ArgumentTypeError("--items must be c<N>[,c<M>...] or none")
    return value


def _from_arg(value: str) -> tuple:
    return _parse_from("", value)


def _cursor_arg(name: str, word: str):
    def conv(value: str):
        if value == word:
            return value
        pos = fn.parse_cursor(value)
        if pos is None:
            raise argparse.ArgumentTypeError(f"{name} must be L<n>:<off> or {word}")
        return pos
    return conv


def _pointer_arg(value: str) -> str:
    if not st.CAPTURE_RE.match(value):
        raise argparse.ArgumentTypeError(
            "--pointer must be sources/<16 hex>.txt#L<a>[-L<b>]")
    return value


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ait sitrep focus", allow_abbrev=False)
    sub = ap.add_subparsers(dest="verb", required=True)

    def verb(name):
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("--root", type=sitrep_cli.root_arg, default=".")
        return p

    p = verb("show")
    p.add_argument("agent", type=_agent, nargs="?")
    p.add_argument("--id", type=_record_id, default=None)
    for name in ("read", "note", "notes", "locate", "retain", "harvest", "complete"):
        p = verb(name)
        p.add_argument("id", type=_record_id)
        p.add_argument("--instance", type=_instance, required=True)
        p.add_argument("--digest", type=_digest, required=True)
        if name == "read":
            p.add_argument("--from", dest="from_", type=_from_arg, default=(1, 0))
            p.add_argument("--max-lines", type=_bounded_int(1, CAP_MAX_LINES, "--max-lines"),
                           default=DEFAULT_MAX_LINES)
            p.add_argument("--max-bytes",
                           type=_bounded_int(MIN_MAX_BYTES, CAP_MAX_BYTES, "--max-bytes"),
                           default=DEFAULT_MAX_BYTES)
        elif name == "note":
            p.add_argument("--after", type=_cursor_arg("--after", fn.NONE), required=True)
            p.add_argument("--through", type=_cursor_arg("--through", fn.EOF), required=True)
            p.add_argument("--findings-file", default=None)
        elif name == "notes":
            p.add_argument("--from", dest="from_k", default=None,
                           type=_bounded_int(0, 10 ** 9, "--from"))
            p.add_argument("--max-findings", default=None,
                           type=_bounded_int(1, fn.CAP_PAGE_ROWS, "--max-findings"))
        elif name == "locate":
            p.add_argument("--pointer", type=_pointer_arg, required=True)
        elif name == "retain":
            p.add_argument("--lines", type=_lines_arg, required=True)
        elif name == "complete":
            p.add_argument("--items", type=_items_arg, required=True)
    return ap


_VERBS = {"show": cmd_show, "read": cmd_read, "note": cmd_note, "notes": cmd_notes,
          "locate": cmd_locate, "retain": cmd_retain,
          "harvest": cmd_harvest, "complete": cmd_complete}


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.verb == "show" and (args.agent is None) == (args.id is None):
        ap.error("show takes exactly one of <agent> or --id <record id>")
    if args.verb == "notes" and args.max_findings is not None and args.from_k is None:
        ap.error("--max-findings needs --from")
    rid = getattr(args, "id", "") or ""
    try:
        root, store_dir = local_root(args.root)
        return _VERBS[args.verb](args, root, store_dir)
    except Refused as e:
        _out(f"FOCUS_REFUSED:{e}")
        return EXIT_REFUSED
    except Stale as e:
        _out(f"FOCUS_STALE:{e.rid}|{e.reason}")
        return EXIT_STALE
    except Failed as e:
        _out(f"FOCUS_FAILED:{e.rid}|{e.reason}")
        return e.rc
    except RangeRefused as e:
        _out(str(e))
        return EXIT_USAGE
    except sh.HarvestFailure as e:
        _out(f"FOCUS_FAILED:{rid or '-'}|{e}")
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())
