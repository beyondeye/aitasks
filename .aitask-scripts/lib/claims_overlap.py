#!/usr/bin/env python3
"""claims_overlap.py - file overlaps between running tasks, for a display.

``file_claims.cached_scan`` compares the files that running tasks declared. This
module turns one scan into what a card shows (:class:`Overlap`) and what a detail
view lists, and keeps scans fresh in the background (:class:`OverlapService`).
It is the only implementation of the overlap rules. The shared status server runs
the service for every client; a monitor client runs its own only while no such
server covers it.

THE RULES (their version is :data:`RULES`; change it with them)

- A task's state is its ``TASK:`` verdict: ``overlap`` gives a level, ``clear``
  gives clear. Everything else is UNKNOWN, spelled ``None``: another verdict, a
  task that the scan does not list, a scan that is not ``SCAN:ok``, and a result
  that is not current (:func:`is_current`).
- Only ``approved`` pairs count. ``proposed`` ones appear in the detail alone.
- The level is the number of DISTINCT shared paths over all peers: 1 ``low``, 2-3
  ``medium``, 4 or more ``high``. A shared directory is one path and gives at
  least ``medium``.
- The named peer shares the most paths with the task. A tie goes to the lowest
  task id, compared as numbers.
- An ``overlap`` verdict without an approved pair contradicts itself: unknown.

Everything here is advisory. ``clear`` never means "safe to edit"
(aidocs/framework/file_claims.md).

COST. ``file_claims`` is imported inside the worker functions, so importing this
module (every monitor client does) loads neither it nor what it needs. No
Textual or monitor import.
"""

from __future__ import annotations

import asyncio
import math
import os
import re
import sys
import threading
import time
from collections import namedtuple

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from parallel_admission_vocab import decode_path  # noqa: E402

#: The shared job's name, and its identity: the version of the rules above.
JOB = "overlap"
RULES = "claims-1"

CLEAR, LOW, MEDIUM, HIGH = "clear", "low", "medium", "high"
LEVELS = (CLEAR, LOW, MEDIUM, HIGH)
MEDIUM_FROM, HIGH_FROM = 2, 4

#: Seconds a result may be shown after its scan, by the reader's own clock.
CURRENT_FOR = 30.0

#: Detail limits. ``total`` always counts every path.
DETAIL_PATHS = 200
DETAIL_PATH_CHARS = 4096
DETAIL_REASON_CHARS = 4096

#: What file_claims accepts as a task id.
_TASK_ID_RE = re.compile(r"\d+(?:_\d+)?")
#: The longest id the status protocol carries. A task whose own id or named peer
#: is longer is unknown to a card, and such a peer is left out of a detail.
TASK_ID_CHARS = 64

#: What a card shows. ``peer`` is empty and ``more`` 0 for ``clear``.
Overlap = namedtuple("Overlap", "level peer more", defaults=("", 0))

_Task = namedtuple("_Task", "verdict phase reason")


def is_current(generated, now) -> bool:
    """The single expiry check. A result from the future (the clock was set back)
    is not current either."""
    return generated is not None and 0 <= now - generated < CURRENT_FOR


def _id_key(task_id: str) -> tuple:
    return tuple(int(part) for part in task_id.split("_"))


# --- one scan -----------------------------------------------------------------


class Scan:
    """One parsed scan. ``state`` is ``ok``, ``degraded``, ``malformed`` or
    ``expired``; ``generated`` is None when the scan has no usable time."""

    def __init__(self, state, generated=None, reason="", tasks=None, pairs=None):
        self.state = state
        self.generated = generated
        self.reason = reason
        self.tasks = tasks or {}   # task id -> _Task
        self._peers = {}           # task id -> {(state, peer): set of paths}
        for a, b, pair_state, path in pairs or ():
            for tid, peer in ((a, b), (b, a)):
                self._peers.setdefault(tid, {}).setdefault((pair_state, peer), set()).add(path)

    def approved(self, task_id) -> dict:
        """``{peer: set of paths}`` over the approved pairs of ``task_id``."""
        return {peer: paths for (state, peer), paths in self._peers.get(task_id, {}).items()
                if state == "approved"}

    def shared(self, task_id) -> dict:
        """``{(state, peer): set of paths}``, both pair states."""
        return self._peers.get(task_id, {})


def parse(lines) -> Scan:
    """One scan's protocol lines (file_claims) as a :class:`Scan`.

    A line that does not parse makes the WHOLE scan ``malformed``: a dropped
    ``PAIR:`` would otherwise lower a level without a trace.
    """
    try:
        kind, stamp, reason = lines[-1].split("|", 2)
        state = {"SCAN:ok": "ok", "SCAN:degraded": "degraded",
                 "SCAN:expired": "expired"}[kind]
        generated = None if stamp == "-" else float(stamp)
        if generated is not None and not math.isfinite(generated):
            raise ValueError(stamp)
    except (IndexError, KeyError, ValueError, TypeError, AttributeError):
        return Scan("malformed", reason="no_scan_line")
    if state != "ok":
        return Scan(state, generated, reason)
    try:
        tasks, pairs = _parse_body(lines[:-1])
    except ValueError as exc:
        return Scan("malformed", generated, str(exc))
    return Scan(state, generated, reason, tasks, pairs)


def _parse_body(lines) -> tuple:
    tasks, pairs = {}, []
    for line in lines:
        head, _, rest = line.partition(":")
        fields = rest.split("|")
        if head == "TASK":
            if len(fields) != 7 or not _TASK_ID_RE.fullmatch(fields[0]) or fields[0] in tasks:
                raise ValueError("bad_task_line")
            tasks[fields[0]] = _Task(fields[1], fields[2], decode_path(fields[6]))
        elif head == "PAIR":
            if len(fields) != 4 or fields[0] == fields[1] or not fields[3] \
                    or fields[2] not in ("approved", "proposed") \
                    or not all(_TASK_ID_RE.fullmatch(f) for f in fields[:2]):
                raise ValueError("bad_pair_line")
            pairs.append((fields[0], fields[1], fields[2], decode_path(fields[3])))
        elif head not in ("UNCLAIMED", "UNCLAIMED_UNKNOWN"):
            raise ValueError("bad_line")
    return tasks, pairs


def summarize(scan: Scan) -> dict:
    """``{task id: Overlap}`` for every task whose state is known."""
    out = {}
    if scan.state != "ok":
        return out
    for tid, task in scan.tasks.items():
        if task.verdict == "clear":
            out[tid] = Overlap(CLEAR)
        elif task.verdict == "overlap":
            peers = scan.approved(tid)
            if peers:
                peer = min(peers, key=lambda p: (-len(peers[p]), _id_key(p)))
                out[tid] = Overlap(_level(set().union(*peers.values())), peer, len(peers) - 1)
    return out


def _level(paths) -> str:
    if len(paths) >= HIGH_FROM:
        return HIGH
    if len(paths) >= MEDIUM_FROM or any(p.endswith("/") for p in paths):
        return MEDIUM
    return LOW


def detail(scan: Scan, task_id: str) -> dict:
    """Everything the scan says about one task, in wire form: ``generated``,
    ``verdict``, ``reason``, ``phase``, and ``peers`` with one entry per peer and
    pair state. Approved entries come first, the largest first."""
    out = {"generated": scan.generated, "verdict": "unknown", "reason": "not_listed",
           "phase": "", "peers": []}
    if scan.state != "ok":
        out["reason"] = _clip(f"scan_{scan.state}:{scan.reason}")
        return out
    task = scan.tasks.get(task_id)
    if task is None:
        return out
    out.update(verdict=task.verdict, reason=_clip(task.reason), phase=task.phase)
    shared = scan.shared(task_id)
    if task.verdict == "overlap" and not scan.approved(task_id):
        out.update(verdict="unknown", reason="contradictory_overlap")
    for state, peer in sorted(shared, key=lambda k: (k[0] != "approved", -len(shared[k]),
                                                     _id_key(k[1]))):
        if len(peer) > TASK_ID_CHARS:
            continue
        paths = shared[(state, peer)]
        sendable = [p for p in sorted(paths) if len(p) <= DETAIL_PATH_CHARS]
        known = scan.tasks.get(peer)
        out["peers"].append({"task": peer, "state": state, "phase": known.phase if known else "",
                             "paths": sendable[:DETAIL_PATHS], "total": len(paths)})
    return out


def _clip(text: str) -> str:
    return text[:DETAIL_REASON_CHARS]


# --- wire form ----------------------------------------------------------------


def wire_entry(generated, summary: dict) -> dict:
    """One project's ``overlaps`` entry. A task not in it is unknown."""
    tasks = {}
    for tid, ov in summary.items():
        if max(len(tid), len(ov.peer)) > TASK_ID_CHARS:
            continue
        rec = {"level": ov.level}
        if ov.level != CLEAR:
            rec.update(peer=ov.peer, more=ov.more)
        tasks[tid] = rec
    return {"generated": round(float(generated), 3), "tasks": tasks}


def from_wire(entry, task_id: str, now) -> "Overlap | None":
    """The task's :class:`Overlap` in one project's ``overlaps`` entry, or None
    for unknown: no entry, not current, not listed, or a level this version does
    not know."""
    if entry is None or not is_current(entry["generated"], now):
        return None
    rec = entry["tasks"].get(task_id)
    if rec is None or rec["level"] not in LEVELS:
        return None
    return Overlap(rec["level"], rec.get("peer", ""), rec.get("more", 0))


# --- the work, on a worker thread ----------------------------------------------
#
# Module-level so that a test or a benchmark can wrap them. ``cancelled`` stops a
# running process too; ``may_start`` is asked once, right before one starts.

LOOKUP_TIMEOUT = 3.0
SCAN_TIMEOUT = 8.0
KILL_GRACE = 1.0
#: A snapshot this fresh is reused, whichever process scanned it.
SCAN_MAX_AGE = 15.0

#: The outcome of a job that ``may_start`` stopped: still due, not a failure.
_SKIPPED = object()
_GONE = object()


def lookup_checkout(root: str, cancelled, may_start):
    """The main checkout that holds project ``root``, None, or ``_SKIPPED``."""
    import file_claims
    try:
        return file_claims.resolve_root(root, timeout=LOOKUP_TIMEOUT, cancelled=cancelled,
                                        grace=KILL_GRACE, may_start=may_start)
    except file_claims.ClaimStoreError as exc:
        return _SKIPPED if str(exc) == "not_started" else None


def scan_checkout(checkout: str, cancelled, may_start) -> list:
    """The protocol lines of ``checkout``'s current scan, refreshed if needed."""
    import file_claims
    return file_claims.cached_scan(checkout, SCAN_MAX_AGE, wait=0, refresh_timeout=SCAN_TIMEOUT,
                                   cancelled=cancelled, grace=KILL_GRACE, may_start=may_start)


# --- scheduling -----------------------------------------------------------------

WORKERS = 2
LOOKUP_RETRY = 60.0
LOCK_RETRY = 3.0
SCAN_RETRY = 10.0
#: Upper bound for :meth:`OverlapService.close`. The parts of a cancelled job
#: fit in it: the poll that sees the cancel, KILL_GRACE, and file_claims' wait
#: for the killed group.
CLOSE_TIMEOUT = 2.0

_LOOKUP, _SCAN = "lookup", "scan"


class _Root:
    def __init__(self, due_at):
        self.checkout = None
        self.due_at = due_at
        self.failed = False      # a failed lookup was logged


class _Checkout:
    def __init__(self, due_at):
        self.scan = None
        self.summary = {}
        self.entry = None        # wire_entry of the result
        self.due_at = due_at     # monotonic
        self.retry_at = -math.inf
        self.failure = ""        # the last reason that was logged


class _Job:
    """One lookup or scan. ``owner`` is the :class:`_Root` or :class:`_Checkout` it
    was started for. The worker thread sets ``outcome`` first, then ``done``."""

    def __init__(self, kind, key, owner, epoch):
        self.kind, self.key, self.owner, self.epoch = kind, key, owner, epoch
        self.outcome = None
        self.done = False


class OverlapService:
    """Keeps the scans of a set of projects fresh. Call it from ONE thread.

    :meth:`tick` collects finished work and starts what is due, each piece on a
    thread of its own and at most two at a time. It never waits, and work that
    does not fit is not queued: it stays due until a later tick. So nothing starts
    once the caller stops ticking.

    Two ways to stop, and they differ on purpose. :meth:`pause` is for lost
    demand: nothing new starts, and a scan that is already running may finish
    and is kept (its own date expires it). :meth:`reset` is for a change of
    owner: a status server now supplies the results, so everything held is
    dropped, and so is whatever a running job still delivers. The next
    :meth:`tick` ends either one.

    A failed scan leaves the held result alone; it expires by itself. A
    completed scan always replaces it, a degraded one included. Completion order
    decides, not the timestamps: the clock may have been set back.
    """

    def __init__(self, *, refresh_age=lambda: SCAN_MAX_AGE, log=None,
                 clock=time.time, monotonic=time.monotonic):
        #: Seconds after which a result is due again; asked once per result.
        self._refresh_age = refresh_age
        #: Called with a message, possibly on a worker thread.
        self._log_cb = log
        self._clock = clock
        self._monotonic = monotonic
        self._roots: dict = {}
        self._checkouts: dict = {}
        self._jobs: list = []       # [_Job], not collected yet
        self._running: set = set()  # {(kind, key)}; outlives a reset
        self._epoch = 0
        self._paused = False
        self._closing = threading.Event()

    # -- what to scan ----------------------------------------------------------

    def set_roots(self, roots) -> None:
        """The active project roots. A root that is no longer active loses its
        result, its checkout lookup, and any retry wait."""
        now = self._monotonic()
        wanted = dict.fromkeys(str(r) for r in roots)
        for root in [r for r in self._roots if r not in wanted]:
            del self._roots[root]
        for root in wanted:
            if root not in self._roots:
                self._roots[root] = _Root(now)
        self._drop_unused_checkouts()

    def _drop_unused_checkouts(self) -> None:
        used = {r.checkout for r in self._roots.values()}
        for checkout in [c for c in self._checkouts if c not in used]:
            del self._checkouts[checkout]

    # -- the loop --------------------------------------------------------------

    def tick(self) -> None:
        """Collect what finished, then start what is due. Never waits."""
        if self._closing.is_set():
            return
        self._paused = False
        self._collect()
        for kind, key, owner in self._due():
            if len(self._jobs) >= WORKERS:
                break
            self._start(_Job(kind, key, owner, self._epoch))

    def _due(self) -> list:
        """What is due and not running, the longest overdue first."""
        now, wall = self._monotonic(), self._clock()
        due = []
        for root, state in self._roots.items():
            if state.checkout is None and now >= state.due_at:
                due.append((state.due_at, _LOOKUP, root, state))
        for checkout, state in self._checkouts.items():
            if now < state.retry_at:
                continue
            # A result from the future: the clock was set back since the scan.
            ahead = state.scan is not None and state.scan.generated > wall
            if ahead or now >= state.due_at:
                due.append((state.due_at, _SCAN, checkout, state))
        due.sort(key=lambda item: item[0])
        return [item[1:] for item in due if item[1:3] not in self._running]

    def _start(self, job) -> None:
        # Not a thread pool: its submit() queues the work before it starts a
        # thread, so a thread that cannot start would leave work behind that
        # runs later, beside the retry. Here nothing exists unless it runs.
        # Not a daemon: a process that is still being stopped is waited for.
        thread = threading.Thread(target=self._run, args=(job,), name="claims-overlap",
                                  daemon=False)
        try:
            thread.start()
        except (RuntimeError, MemoryError):  # out of threads, or the interpreter is exiting
            return
        self._jobs.append(job)
        self._running.add((job.kind, job.key))

    def _run(self, job) -> None:
        """A worker thread's whole life."""
        try:
            job.outcome = self._work(job)
        except BaseException as exc:  # noqa: BLE001 - one bad job never ends the service
            if job.kind == _SCAN:
                job.outcome = Scan("expired", reason=f"internal:{exc!r}"), {}
        job.done = True

    def _work(self, job):
        def may_start() -> bool:
            return not (self._closing.is_set() or self._paused or job.epoch != self._epoch)

        if not may_start():
            return _SKIPPED
        key = job.key
        if job.kind == _LOOKUP:
            return lookup_checkout(key, self._closing.is_set, may_start)
        if not os.path.isdir(key):
            return _GONE
        scan = parse(scan_checkout(key, self._closing.is_set, may_start))
        if scan.state == "expired" and scan.reason == "not_started":
            return _SKIPPED
        if scan.state == "expired" and scan.reason == "lock_cleanup_failed":
            # Said here, not in _collect: a pause or a reset must not hide it.
            self._log(f"overlap scan: the scan lock of {key} could not be released after a "
                      f"killed scan; it stays held until process {os.getpid()} ends")
        return scan, summarize(scan)

    def _collect(self) -> None:
        pending = []
        for job in self._jobs:
            if not job.done:
                pending.append(job)
                continue
            self._running.discard((job.kind, job.key))
            held = self._roots if job.kind == _LOOKUP else self._checkouts
            if job.epoch != self._epoch or held.get(job.key) is not job.owner:
                continue  # an earlier owner's result, or an earlier registration's
            if job.outcome is _SKIPPED:
                continue  # still due
            if job.kind == _LOOKUP:
                self._looked_up(job.key, job.owner, job.outcome)
            else:
                self._scanned(job.key, job.owner, job.outcome)
        self._jobs = pending

    def _looked_up(self, root, state, checkout) -> None:
        now = self._monotonic()
        if checkout is None:
            state.due_at = now + LOOKUP_RETRY
            if not state.failed:
                state.failed = True
                self._log(f"overlap scan: no main checkout found for {root}")
            return
        state.checkout = checkout
        self._checkouts.setdefault(checkout, _Checkout(now))

    def _scanned(self, checkout, state, outcome) -> None:
        now = self._monotonic()
        if outcome is _GONE:
            del self._checkouts[checkout]
            for root in self._roots.values():
                if root.checkout == checkout:
                    root.checkout, root.due_at = None, now + LOOKUP_RETRY
            return
        scan, summary = outcome
        if scan.state == "expired" or scan.generated is None:
            held = scan.reason == "snapshot_expired"  # another process holds the lock
            state.retry_at = now + (LOCK_RETRY if held else SCAN_RETRY)
            if not held and scan.reason != "lock_cleanup_failed":
                self._log_failure(state, checkout, scan.reason)
            return
        if scan.state == "ok":
            state.failure = ""
        else:
            self._log_failure(state, checkout, f"{scan.state}:{scan.reason}")
        state.scan, state.summary = scan, summary
        state.entry = wire_entry(scan.generated, summary)
        state.retry_at = -math.inf
        age = max(0.0, self._clock() - scan.generated)
        state.due_at = now + max(0.0, self._refresh_age() - age)

    def _log_failure(self, state, checkout, reason) -> None:
        if reason != state.failure:
            state.failure = reason
            self._log(f"overlap scan of {checkout} gave no result: {reason}")

    def _log(self, message: str) -> None:
        if self._log_cb is not None:
            try:
                self._log_cb(message)
            except Exception:  # noqa: BLE001 - a diagnostic never breaks the work
                pass

    # -- results ---------------------------------------------------------------

    def _state(self, root) -> "_Checkout | None":
        entry = self._roots.get(root)
        state = None if entry is None else self._checkouts.get(entry.checkout)
        return None if state is None or state.scan is None else state

    def results(self) -> dict:
        """``{root: wire entry}`` for every active root that has a result. The
        entries are shared and never mutated."""
        out = {}
        for root in self._roots:
            state = self._state(root)
            if state is not None:
                out[root] = state.entry
        return out

    def detail(self, root: str, task_id: str) -> "dict | None":
        """:func:`detail` from memory, or None when the root has no result."""
        state = self._state(root)
        return None if state is None else detail(state.scan, task_id)

    # -- stopping --------------------------------------------------------------

    def pause(self) -> None:
        """Lost demand: start nothing more until the next :meth:`tick`."""
        self._paused = True

    def reset(self) -> None:
        """A change of owner: pause, and drop everything held or still coming."""
        self._paused = True
        self._epoch += 1
        self._roots = {}
        self._checkouts = {}

    def cancel(self) -> None:
        """Stop for good without waiting: running processes are being killed."""
        self._closing.set()

    async def close(self) -> None:
        """:meth:`cancel`, then wait up to :data:`CLOSE_TIMEOUT` for the jobs."""
        self.cancel()
        deadline = time.monotonic() + CLOSE_TIMEOUT
        while any(not job.done for job in self._jobs) and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
