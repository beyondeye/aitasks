"""What a list row says about an agent's shadow, derived once per producer tick.

Two facts, both stamped by ``TmuxMonitor`` and only rendered by its clients:

- **Concerns** (:class:`ShadowConcerns`): the count of the shadow's newest
  concern block and whether the agent has changed since. The verdict carried
  across ticks follows :func:`next_concern_row_record`.
- **Auto-recheck loop state**: the minimonitor that armed the loop publishes its
  status in a pane option on the shadow (:func:`format_loop_state`); the
  producer validates it (:func:`read_loop_state`). Display only: nothing may arm,
  disarm or drive a loop from it.

Headless and dependency-light (no tmux, no ``monitor_core``), so the rules are
testable on their own.
"""

from __future__ import annotations

import math
import os
import re
import sys
from typing import NamedTuple

from monitor_marker import _process_exists

# -- Freshness tolerance ------------------------------------------------------

DEFAULT_REFRESH_SECONDS = 3.0
#: Integer intervals are capped here before conversion: YAML integers are
#: unbounded and ``float(10**400)`` overflows. It is also the longest interval
#: the status server ticks at.
MAX_REFRESH_SECONDS = 60.0


def normalize_refresh_seconds(value) -> float:
    """A configured refresh interval, else the default.

    Only a finite number ``> 0`` counts (``bool`` is not a number here).
    """
    if type(value) is int:
        return (float(min(value, int(MAX_REFRESH_SECONDS))) if value > 0
                else DEFAULT_REFRESH_SECONDS)
    if type(value) is float and math.isfinite(value) and value > 0:
        return value
    return DEFAULT_REFRESH_SECONDS


def freshness_epsilon(refresh_seconds) -> float:
    """How much later than the review an agent's change may be observed and still
    count as "before it". A change is timestamped when a tick detects it, so it
    can lag the real change by one refresh interval."""
    return max(2.0, float(refresh_seconds))


# -- Concerns -----------------------------------------------------------------


class ShadowConcerns(NamedTuple):
    """The published verdict on a shadow's newest concern block.

    ``tally`` is a ``concern_parser.ConcernTally``, or ``None`` for "no complete
    block". ``stale`` is ``None`` while it cannot be told. A snapshot whose
    ``shadow_concerns`` is itself ``None`` carries no verdict at all: unknown,
    never "no concerns".
    """

    tally: object
    stale: bool | None


class ConcernRowRecord(NamedTuple):
    """What a list row last showed for its agent's shadow feedback.

    Carried across ticks per FOLLOWED pane so the concern cell keeps a standing
    stale verdict when this tick cannot read one. ``feedback_key`` is the
    validated round identity (``concern_parser.round_identity``) — never the
    block signature, which a mid-word reflow re-hashes — and holds the last
    KNOWN key: an unreadable header never overwrites it.
    """

    shadow_pane: str
    feedback_key: "tuple[int, str] | None"
    tally: object          # concern_parser.ConcernTally
    stale: bool | None


def next_concern_row_record(
    record: "ConcernRowRecord | None", shadow_pane: str,
    feedback_key: "tuple[int, str] | None", tally, stale_now: bool | None,
    absence_is_evidence: bool,
) -> "tuple[ConcernRowRecord | None, object, bool | None]":
    """One tick of a row's concern-cell state: ``(record, tally, stale)``.

    Pure, so the transition table is testable without an app. The stale rule
    is ``MiniMonitorApp._record_combined_staleness``'s preserve rule, restated
    for a second retained verdict: never clear a standing ``True`` on "cannot
    tell"; let a ``False`` become ``None`` (less certain is an escalation);
    record an explicit ``True`` / ``False`` as given.

    - A record bound to another shadow pane is dropped first (rebind): a new
      shadow never inherits a tally or a verdict.
    - ``tally`` present (authoritative): new feedback only on POSITIVE evidence
      — both keys known and different. A missing key reads as the same
      feedback, so an unreadable header can never discard a standing warning
      (the cost is a false "stale", the fail-safe direction).
    - ``tally`` absent on a narrow pane (``absence_is_evidence`` false): the
      fences may have wrapped, so carry the record's tally forward, keeping a
      standing ``True`` and degrading ``False`` to unknown — UNLESS the capture
      positively names a different round (both keys known and different): that
      is a new block still being written, and the previous round's count no
      longer describes the shadow's feedback, so the record is dropped exactly
      as a wide pane would drop it.
    - ``tally`` absent on a wide pane: the block is gone — drop the record.

    Applying it again to the same reading changes nothing but ``stale``, so the
    producer may re-judge a retained reading whenever the agent changes.
    """
    if record is not None and record.shadow_pane != shadow_pane:
        record = None
    if tally is None:
        newer_round = (record is not None and feedback_key is not None
                       and record.feedback_key is not None
                       and record.feedback_key != feedback_key)
        if absence_is_evidence or record is None or newer_round:
            return None, None, None
        stale = True if record.stale is True else None
        return record._replace(stale=stale), record.tally, stale
    same = record is not None and (
        record.feedback_key is None or feedback_key is None
        or record.feedback_key == feedback_key)
    if same and stale_now is None and record.stale is True:
        stale = True
    else:
        stale = stale_now
    key = feedback_key if feedback_key is not None else (
        record.feedback_key if same else None)
    return ConcernRowRecord(shadow_pane, key, tally, stale), tally, stale


# -- Auto-recheck loop state --------------------------------------------------
#
# Option value: ``1|<status>|<followed pane>|<pid>.<start>``. The followed pane
# makes a value left behind by a re-bind read as off; the owner makes a value
# left behind by a crash read as off.

LOOP_WAITING = "waiting"
LOOP_DELIVERING = "delivering"
LOOP_FIRED = "fired"
LOOP_HOLDING = "holding"

#: ``shadow_loop`` when no loop is armed. ``None`` is different: not known.
LOOP_OFF = ""

_LOOP_VALUE_RE = re.compile(
    r"1\|([a-z_]{1,32})\|(%[0-9]{1,10})\|([0-9]{1,10})\.([0-9]{1,20}|-)")
_MAX_PID = 2**31 - 1
_LINUX = sys.platform.startswith("linux")
#: ``/proc/<pid>/stat`` states of a process that no longer runs. A zombie still
#: answers ``kill(pid, 0)`` and keeps its start time until its parent reaps it.
_DEAD_STATES = frozenset("ZXx")


class LoopValue(NamedTuple):
    status: str
    followed: str
    owner: str       # "<pid>.<start>"


def _proc_stat(pid: int) -> "tuple[str, str] | None":
    """``(state, start time)`` from one read of ``/proc/<pid>/stat``, or ``None``
    when it cannot be read. The command name may contain spaces and parentheses,
    so the fields are counted after the LAST ``)``."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            fields = f.read().rpartition(b")")[2].split()
        return fields[0].decode("ascii"), fields[19].decode("ascii")
    except (OSError, IndexError, UnicodeDecodeError):
        return None


def own_loop_owner() -> str:
    """This process's owner token."""
    pid = os.getpid()
    stat = _proc_stat(pid) if _LINUX else None
    return f"{pid}.{stat[1] if stat else '-'}"


def format_loop_state(status: str, followed_pane: str, owner: str) -> str:
    return f"1|{status}|{followed_pane}|{owner}"


def parse_loop_state(value) -> "LoopValue | None":
    """The value's parts, or ``None`` when it is empty or malformed."""
    m = _LOOP_VALUE_RE.fullmatch(value or "")
    if m is None:
        return None
    return LoopValue(m.group(1), m.group(2), f"{m.group(3)}.{m.group(4)}")


def loop_owner_alive(owner: str) -> bool:
    """Is the process that wrote this value still running?

    On Linux the start time must match too, so a reused pid is not mistaken for
    the owner. Elsewhere, or when the record cannot be read, only existence is
    checked: a reused or not yet reaped pid can then keep a mark on screen.
    """
    pid_text, _, start = owner.partition(".")
    pid = int(pid_text)
    if not 0 < pid <= _MAX_PID or not _process_exists(pid):
        return False
    stat = _proc_stat(pid) if _LINUX else None
    if stat is None:
        return True
    state, actual_start = stat
    return state not in _DEAD_STATES and start in ("-", actual_start)


def live_loop_value(value, bound_to: str) -> "LoopValue | None":
    """The parsed value when it describes a loop on ``bound_to`` whose owner is
    running, else ``None``."""
    parsed = parse_loop_state(value)
    if (parsed is None or parsed.followed != bound_to
            or not loop_owner_alive(parsed.owner)):
        return None
    return parsed


def read_loop_state(value, bound_to: str) -> str:
    """The loop status a shadow's option publishes, or :data:`LOOP_OFF`.

    A well-formed status this version does not know passes through, so a renderer
    can show it as unknown rather than as off or waiting.
    """
    parsed = live_loop_value(value, bound_to)
    return parsed.status if parsed is not None else LOOP_OFF
