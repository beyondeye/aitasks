#!/usr/bin/env python3
"""The monitor maintenance pass: one implementation, one claim per scope (t2443).

Every ``ait monitor`` / ``ait minimonitor`` used to run the whole background
maintenance sequence by itself. This module is that sequence as ONE separate
process, started by whoever owns maintenance at the moment (the status server,
or a monitor in fallback), and coordinated by claims that live beside the
stores the steps write.

Command (the whole interface a runner needs)::

    maintenance_pass.py run --tmux-key K --observed FILE [--no-panes]
                            [--root R]... --runner server|client [--sweep-only]
    maintenance_pass.py identity
    maintenance_pass.py status [--root R]...
    maintenance_pass.py deadline --timeout S [--keep-fds a,b] [--share] -- cmd…

``--observed`` is the observation file both purge verbs already take (``ROOT``
/ ``WINDOW`` / ``PANE`` rows, ``INCOMPLETE``), written by the caller from its
own discovery. ``--no-panes`` says the caller had no pane rows. ``--root`` are
the project roots the caller's sessions map to. The pass does no tmux
discovery. It CONSUMES the observation file (removes it when it ends).

Units (a unit = one claim, one schedule, steps in order):

========  =====================================================  ==========================
unit      steps                                                  scope
========  =====================================================  ==========================
marks     ``aitask_agent_marks.sh purge --observed``              marks store x tmux server
sessions  sessions purge -> frozen reconcile -> sitrep harvest    sessions store x tmux server
          -> per root with a sitrep store: crashed -> refresh
========  =====================================================  ==========================

Claim files live in ``dirname(store_target(store))/maintenance-claims/v1/``:
``<unit>.<store key>.<tmux key>.lock`` (exclusive ``flock`` held while the
unit's work runs; "running" IS "the lock is held") and ``….json`` (the record:
``claimed_at`` is the schedule). ``<store key>`` is the store's file name, for
people, plus a digest of its full canonical path (:func:`target_key`), so two
stores in one directory never share a claim. A unit runs only when ``now - claimed_at >=
interval``. A second pass finds the lock held or the record fresh and does
nothing, so a disconnect, a restart or a change of runner can neither reset the
schedule nor start a second copy.

Two targets can be reached by more than one unit (two tmux servers on one
sessions store; two sessions stores showing one project): the sessions store's
harvest, and a project root's crash check + refresh. Each has a GUARD: a lock
plus a stamp ``{at, unit}``. A stamp younger than one interval written by
ANOTHER unit means that unit covers the target this interval. A pass that finds
a peer's harvest running waits for it, bounded by its own harvest timeout. If
the peer is still harvesting after that, the pass starts no crash check and no
refresh (both read what a harvest wrote) and records each root as
``root_deferred:``.

Roots are resolved to their canonical repository before the sessions claim is
taken. That resolution runs Git and no deadline wrapper covers it, so it must
not happen while the claim is held.

Deadlines. Every helper runs under :func:`cmd_deadline`, which kills its own
process group at the timeout, so a helper ends even if the pass that started it
was killed. A unit's end is fixed when it is claimed (``claimed_at + interval -
MARGIN``) and every timeout is clamped to it, see :class:`Timing`.

Lock descriptors. Only the refresh command receives the lock descriptors
(``AITASK_MAINTENANCE_LOCK_FDS``): it is the only helper that starts children
outside its own process group, and those must keep the claim while they live.

Fail open: an ``OSError`` in the claim layer runs the unit unclaimed, which is
what every monitor did before this module existed.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

LIB_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.dirname(LIB_DIR)

CLAIMS_SUBDIR = os.path.join("maintenance-claims", "v1")
SITREP_STORE = ".aitask-sitrep"
LOCK_FDS_ENV = "AITASK_MAINTENANCE_LOCK_FDS"
CLAIM_ENV = "AITASKS_MAINTENANCE_CLAIM"

#: Seconds between two runs of a unit. Mirrors the monitors' former
#: ``_MARKS_PURGE_INTERVAL``.
INTERVAL = 600.0

#: Nominal step timeouts: the values the monitors used (pinned by a test
#: against ``monitor_shared`` / ``sitrep_close``).
NOMINAL = {
    "marks_purge": 20.0,
    "sessions_purge": 20.0,
    "reconcile": 90.0,
    "harvest": 300.0,
    "crashed": 120.0,
    "refresh_budget": 60.0,
}

#: Production allowances, see :class:`Timing`.
TIMING = {
    "margin": 30.0,            # idle time before the next due moment
    "slack": 10.0,             # deadline wrapper kill and reap
    "floor": 20.0,             # least useful step timeout
    "refresh_overhead": 15.0,  # refresh timeout minus its budget
    "refresh_floor": 15.0,     # least useful refresh budget
    "step_gap": 3.0,           # launching a step and moving on to the next
}

_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def test_mode() -> bool:
    return os.environ.get("AITASKS_TEST_MODE") == "1"


def claims_enabled() -> bool:
    return os.environ.get(CLAIM_ENV, "1") != "0"


def interval() -> float:
    """The unit interval; a test may shorten it under ``AITASKS_TEST_MODE=1``."""
    if test_mode():
        raw = os.environ.get("AITASKS_MAINTENANCE_INTERVAL", "")
        try:
            value = float(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return INTERVAL


def scripts_dir() -> str:
    if test_mode():
        override = os.environ.get("AITASKS_MAINTENANCE_SCRIPTS_DIR", "")
        if override:
            return override
    return SCRIPTS_DIR


class Timing:
    """The allowances every clamp uses. One object so tests can read the same
    arithmetic the pass runs.

    ``end = claimed_at + interval - margin``. A step gets ``min(nominal, end -
    now - slack - reserve)`` and is skipped below ``floor``. A root's crash
    check and refresh are one pair, admitted against sub-deadlines so the
    refresh keeps at least ``refresh_floor`` of budget (see :meth:`pair`).
    """

    def __init__(self, interval_s: float | None = None, **overrides: float):
        self.interval = interval() if interval_s is None else float(interval_s)
        values = dict(TIMING)
        if test_mode() and not overrides:
            values.update(_parse_timing(os.environ.get("AITASKS_MAINTENANCE_TIMING", "")))
        values.update(overrides)
        self.margin = values["margin"]
        self.slack = values["slack"]
        self.floor = values["floor"]
        self.refresh_overhead = values["refresh_overhead"]
        self.refresh_floor = values["refresh_floor"]
        self.step_gap = values["step_gap"]

    @property
    def pair_reserve(self) -> float:
        """Time a root needs left to be admitted: its launch gap, a floor-long
        crash check with its slack, the gap to the refresh, and a floor-budget
        refresh with its overhead and slack."""
        return (self.step_gap + self.floor + self.slack + self.step_gap
                + self.refresh_floor + self.refresh_overhead + self.slack)

    def end(self, claimed_at: float) -> float:
        return claimed_at + self.interval - self.margin

    def step(self, nominal: float, end: float, now: float, reserve: float = 0.0) -> float:
        """Clamped timeout for a pre-root step, or 0.0 when it must be skipped."""
        timeout = min(nominal, end - now - self.slack - reserve)
        return timeout if timeout >= min(self.floor, nominal) else 0.0

    def refresh_start_by(self, end: float) -> float:
        return end - self.slack - self.refresh_overhead - self.refresh_floor

    def crash(self, end: float, now: float) -> float:
        """Crash-check timeout for a root admitted at ``now``, or 0.0 when the
        pair no longer fits. One ``step_gap`` is kept for this launch and one
        between the two steps."""
        done_by = self.refresh_start_by(end) - self.step_gap
        if done_by - self.slack - (now + self.step_gap) < self.floor:
            return 0.0
        return min(NOMINAL["crashed"], done_by - self.slack - now)

    def refresh(self, end: float, now: float) -> float:
        """Refresh budget at its actual start, or 0.0 when it is under the
        floor (the refresh is then skipped, never run short)."""
        timeout = min(NOMINAL["refresh_budget"] + self.refresh_overhead,
                      end - self.slack - now)
        budget = min(NOMINAL["refresh_budget"], timeout - self.refresh_overhead)
        return budget if budget >= self.refresh_floor else 0.0


def _parse_timing(raw: str) -> dict:
    out = {}
    for part in raw.split(","):
        name, _, value = part.partition("=")
        name = name.strip()
        if name in TIMING:
            try:
                out[name] = float(value)
            except ValueError:
                pass
    return out


# --- targets and identity ---------------------------------------------------


def store_target(path) -> str:
    """The canonical file a store's writer really writes: ``realpath``, the
    same resolution ``agent_marks`` / ``agent_sessions`` apply at the write
    site. The ONLY input of both the claim location and the identity, so two
    runners reaching one store through different aliases meet at one claim."""
    return os.path.realpath(str(path))


def _stores() -> tuple:
    """(sessions target, marks target, frozen dir) for this environment."""
    if LIB_DIR not in sys.path:
        sys.path.insert(0, LIB_DIR)
    import agent_marks
    import agent_sessions
    return (store_target(agent_sessions.sessions_path()),
            store_target(agent_marks.marks_path()),
            os.path.realpath(str(agent_sessions.frozen_root())))


def identity() -> str:
    """Which stores this environment's maintenance works on, as a digest. A
    status server advertises it; a client defers only to an equal one."""
    blob = "\0".join(_stores()).encode("utf-8", "surrogateescape")
    return hashlib.sha256(blob).hexdigest()[:16]


def claims_dir(target: str) -> str:
    return os.path.join(os.path.dirname(target), CLAIMS_SUBDIR)


def root_claims_dir(root: str) -> str:
    return os.path.join(root, SITREP_STORE, CLAIMS_SUBDIR)


def target_key(target: str) -> str:
    """The part of a claim file's name that stands for one store.

    A digest of the FULL canonical target (``store_target``) decides it, so
    two stores never share a claim: a sanitised or shortened file name alone
    would map ``blue team.json`` and ``blue_team.json``, or two long names
    with a common prefix, to one claim, and the second store would then read
    as already maintained. The readable prefix is for people only. Aliases of
    one store still meet, because ``target`` is already resolved.
    """
    digest = hashlib.sha256(
        target.encode("utf-8", "surrogateescape")).hexdigest()[:16]
    label = re.sub(r"[^A-Za-z0-9_-]", "_", os.path.basename(target))[:40]
    return f"{label or 'store'}-{digest}"


def unit_base(unit: str, target: str, tmux_key: str) -> str:
    """Path of a unit's claim files, without the extension. ``target`` is a
    ``store_target`` result."""
    return os.path.join(claims_dir(target),
                        f"{unit}.{target_key(target)}.{tmux_key}")


def harvest_base(sessions_target: str) -> str:
    return os.path.join(claims_dir(sessions_target),
                        f"harvest.{target_key(sessions_target)}")


def root_base(root: str) -> str:
    return os.path.join(root_claims_dir(root), "root")


def unit_id(base: str) -> str:
    """A unit's identity inside guard stamps: tells a peer's stamp from this
    unit's own previous round."""
    return hashlib.sha256(base.encode("utf-8", "surrogateescape")).hexdigest()[:16]


# --- lock and record primitives ---------------------------------------------


def open_lock(base: str, *, blocking_until: float | None = None,
              clock=time.time, sleep=time.sleep) -> int | None:
    """Take ``<base>.lock`` exclusively. Returns the fd, or ``None`` when
    another process holds it. Raises ``OSError`` when the lock cannot be used
    at all (the caller then fails open).

    ``blocking_until``: keep retrying until that clock value (the harvest
    guard waits for a peer's harvest to end).
    """
    os.makedirs(os.path.dirname(base), mode=0o700, exist_ok=True)
    fd = os.open(base + ".lock",
                 os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("claim lock is not a regular file")
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fd
            except BlockingIOError:
                if blocking_until is None or clock() >= blocking_until:
                    os.close(fd)
                    return None
                sleep(0.2)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def lock_held(base: str) -> bool | None:
    """True when some process holds ``<base>.lock``; ``None`` when unknown.
    Read-only: never creates the file."""
    try:
        fd = os.open(base + ".lock", os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
    except FileNotFoundError:
        return False
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:
            return None
        return False
    finally:
        os.close(fd)


def read_record(base: str) -> dict | None:
    """The record at ``<base>.json``, or ``None`` when missing or invalid."""
    try:
        with open(base + ".json", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_record(base: str, record: dict) -> None:
    directory = os.path.dirname(base)
    fd, tmp = tempfile.mkstemp(prefix=".rec-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(record, fh, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, base + ".json")
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _stamp(record: dict | None, name: str, now: float) -> float | None:
    """A usable timestamp field, or ``None`` (missing, not a number, or in
    the future beyond clock noise)."""
    if not record:
        return None
    value = record.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value > now + 5.0:
        return None
    return float(value)


def unit_due(record: dict | None, now: float, interval_s: float) -> bool:
    claimed = _stamp(record, "claimed_at", now)
    return claimed is None or now - claimed >= interval_s


def schedule(tmux_key: str, *, now: float | None = None) -> dict:
    """What a runner needs to decide whether to start a pass, read-only.

    ``{"due_at": float | None, "sweep_pending": {"marks": bool, "sessions":
    bool}}``. ``due_at`` is the earliest ``claimed_at + interval`` of the two
    units, ``None`` when a unit has no usable record (due now, or claims are
    off / unusable: the runner then falls back to its own timer).
    """
    now = time.time() if now is None else now
    out = {"due_at": None, "sweep_pending": {"marks": False, "sessions": False}}
    if not claims_enabled() or not _KEY_RE.match(tmux_key or ""):
        return out
    try:
        sessions_target, marks_target, _ = _stores()
    except Exception:  # noqa: BLE001 - a runner must never break on this read
        return out
    due = []
    for unit, target in (("marks", marks_target), ("sessions", sessions_target)):
        record = read_record(unit_base(unit, target, tmux_key))
        claimed = _stamp(record, "claimed_at", now)
        if claimed is None:
            return out
        due.append(claimed + interval())
        out["sweep_pending"][unit] = bool(record.get("sweep_pending"))
    out["due_at"] = min(due)
    return out


# --- lock descriptors across process boundaries -----------------------------


def inherited_lock_fds() -> tuple:
    """The lock descriptors this process was handed, validated. Empty when
    not running under a claim."""
    out = []
    for part in os.environ.get(LOCK_FDS_ENV, "").split(","):
        part = part.strip()
        if not part.isdigit():
            continue
        fd = int(part)
        try:
            os.fstat(fd)
        except OSError:
            continue
        out.append(fd)
    return tuple(out)


def deadline_argv(timeout: float, fds=(), *, share: bool = False) -> list:
    """argv prefix that runs a command under :func:`cmd_deadline`. The caller
    must start it in its own session and pass ``fds`` (``pass_fds``)."""
    argv = [sys.executable, os.path.abspath(__file__), "deadline",
            "--timeout", f"{max(0.1, timeout):g}"]
    if fds:
        argv += ["--keep-fds", ",".join(str(fd) for fd in fds)]
    if share:
        argv.append("--share")
    argv.append("--")
    return argv


def cmd_deadline(args) -> int:
    """Run a command with a deadline that does not depend on any parent.

    This process must be its own process-group leader (the caller starts it
    with ``start_new_session``). It keeps the lock descriptors open for as long
    as the command runs, and at the timeout kills the WHOLE group, itself
    included: every descriptor then closes and the lock is free. ``--share``
    hands the descriptors to the command too (the refresh, whose own-session
    children must keep the claim); otherwise the command gets none.
    """
    fds = tuple(int(p) for p in (args.keep_fds or "").split(",") if p.strip().isdigit())
    if os.getpgrp() != os.getpid():
        try:
            os.setpgid(0, 0)
        except OSError:
            pass
    leader = os.getpgrp() == os.getpid()
    env = dict(os.environ)
    if args.share and fds:
        env[LOCK_FDS_ENV] = ",".join(str(fd) for fd in fds)
    else:
        env.pop(LOCK_FDS_ENV, None)
    try:
        proc = subprocess.Popen(args.cmd, env=env,
                                pass_fds=fds if args.share else ())
    except OSError as exc:
        print(f"deadline: cannot start {args.cmd[0]!r}: {exc}", file=sys.stderr)
        return 127
    try:
        rc = proc.wait(timeout=args.timeout)
    except subprocess.TimeoutExpired:
        if leader:
            os.killpg(0, signal.SIGKILL)   # does not return
        proc.kill()
        proc.wait()
        return 124
    return rc if rc >= 0 else 128 - rc


# --- the pass ---------------------------------------------------------------


def run_step(argv: list, timeout: float, hold_fds=(), *, share: bool = False,
             slack: float = 10.0) -> int:
    """Run one helper under the deadline wrapper, in its own session. Returns
    its exit status; 124 when it was killed at the deadline."""
    full = deadline_argv(timeout, hold_fds, share=share) + list(argv)
    try:
        proc = subprocess.Popen(
            full, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
            pass_fds=tuple(hold_fds))
    except OSError:
        return 127
    try:
        rc = proc.wait(timeout=timeout + slack)
    except subprocess.TimeoutExpired:
        # The wrapper itself is stuck: the backstop.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.wait()
        return 124
    return 124 if rc == -signal.SIGKILL else (rc if rc >= 0 else 128 - rc)


def _default_canon(path: str) -> str:
    if LIB_DIR not in sys.path:
        sys.path.insert(0, LIB_DIR)
    import sitrep_harvest
    return sitrep_harvest.canonical_root(os.path.abspath(path))[0]


def observation_flags(path: str) -> bool:
    """True when the observation file is complete (no ``INCOMPLETE`` line)."""
    try:
        with open(path, encoding="utf-8") as fh:
            return not any(line.rstrip("\n") == "INCOMPLETE" for line in fh)
    except OSError:
        return False


class Pass:
    """One maintenance pass. Everything environmental is injectable so the
    scheduling arithmetic can be tested with a fake clock and a recorded
    executor."""

    def __init__(self, *, tmux_key: str, observed: str, roots=(),
                 runner: str = "client", no_panes: bool = False,
                 sessions_target: str | None = None,
                 marks_target: str | None = None,
                 timing: Timing | None = None, clock=time.time,
                 sleep=time.sleep, executor=run_step, canon=_default_canon,
                 scripts: str | None = None, claims: bool | None = None):
        self.tmux_key = tmux_key if _KEY_RE.match(tmux_key or "") else ""
        self.observed = observed
        self.roots = list(roots)
        self.runner = runner
        self.no_panes = no_panes
        if sessions_target is None or marks_target is None:
            found_sessions, found_marks, _ = _stores()
            sessions_target = sessions_target or found_sessions
            marks_target = marks_target or found_marks
        self.sessions_target = sessions_target
        self.marks_target = marks_target
        self.timing = timing or Timing()
        self.clock = clock
        self.sleep = sleep
        self.executor = executor
        self.canon = canon
        self.scripts = scripts or scripts_dir()
        enabled = claims_enabled() if claims is None else claims
        # Without a tmux key the scope is unknown: run unclaimed.
        self.claims = bool(enabled and self.tmux_key)
        self.complete = observation_flags(observed)

    # -- helpers --

    def _script(self, name: str) -> str:
        return os.path.join(self.scripts, name)

    def _exec(self, argv, timeout, fds, *, share=False) -> int:
        return self.executor(argv, timeout, tuple(fd for fd in fds if fd is not None),
                             share=share, slack=self.timing.slack)

    def _claim(self, base: str) -> tuple:
        """(fd | None, record | None, state). state: ``claimed`` (run, lock
        held), ``unclaimed`` (run, claim layer unusable or off), ``busy`` /
        ``fresh`` (do not run)."""
        if not self.claims:
            return None, None, "unclaimed"
        try:
            fd = open_lock(base)
        except OSError:
            return None, None, "unclaimed"
        if fd is None:
            return None, None, "busy"
        record = read_record(base)
        return fd, record, "locked"

    def _begin(self, base: str, fd: int | None, now: float) -> dict:
        record = {
            "v": 1, "claimed_at": now, "finished_at": None, "ok": None,
            "runner": self.runner, "pid": os.getpid(),
            "host": socket.gethostname(),
            "by": os.path.abspath(__file__), "skipped": [],
            "sweep_pending": False,
        }
        if fd is not None:
            try:
                write_record(base, record)
            except OSError:
                pass
        return record

    def _finish(self, base: str, fd: int | None, record: dict, ok: bool) -> None:
        record["finished_at"] = self.clock()
        record["ok"] = ok
        if fd is not None:
            try:
                write_record(base, record)
            except OSError:
                pass
            os.close(fd)

    # -- units --

    def run(self, *, sweep_only: bool = False) -> dict:
        """Run what is due. Returns ``{"marks": state, "sessions": state}``
        where state is ``ran`` / ``busy`` / ``fresh`` / ``swept`` / ``idle``."""
        try:
            if sweep_only:
                return {"marks": self._sweep("marks"),
                        "sessions": self._sweep("sessions")}
            return {"marks": self._run_marks(), "sessions": self._run_sessions()}
        finally:
            try:
                os.unlink(self.observed)
            except OSError:
                pass

    def _unit_base(self, unit: str) -> str:
        target = self.marks_target if unit == "marks" else self.sessions_target
        return unit_base(unit, target, self.tmux_key or "nokey")

    def _purge_argv(self, unit: str) -> list:
        script = ("aitask_agent_marks.sh" if unit == "marks"
                  else "aitask_agent_sessions.sh")
        return [self._script(script), "purge", "--observed", self.observed]

    def _sweep_incomplete(self, unit: str) -> bool:
        return (not self.complete) or (unit == "sessions" and self.no_panes)

    def _sweep(self, unit: str) -> str:
        """``--sweep-only``: rerun just this unit's purge when a previous pass
        could not sweep and this observation can. The schedule is untouched."""
        if not self.claims or self._sweep_incomplete(unit):
            return "idle"
        base = self._unit_base(unit)
        fd, record, state = self._claim(base)
        if state != "locked":
            return "busy" if state == "busy" else "idle"
        try:
            if not record or not record.get("sweep_pending"):
                return "idle"
            nominal = NOMINAL["marks_purge" if unit == "marks" else "sessions_purge"]
            rc = self._exec(self._purge_argv(unit), nominal, [fd])
            if rc == 0:
                record["sweep_pending"] = False
                try:
                    write_record(base, record)
                except OSError:
                    pass
            return "swept"
        finally:
            os.close(fd)

    def _run_marks(self) -> str:
        base = self._unit_base("marks")
        fd, record, state = self._claim(base)
        if state == "busy":
            return "busy"
        now = self.clock()
        if state == "locked" and not unit_due(record, now, self.timing.interval):
            os.close(fd)
            return "fresh"
        record = self._begin(base, fd, now)
        end = self.timing.end(now)
        ok = True
        timeout = self.timing.step(NOMINAL["marks_purge"], end, self.clock())
        if timeout:
            ok = self._exec(self._purge_argv("marks"), timeout, [fd]) == 0
        else:
            record["skipped"].append("marks_purge")
        record["sweep_pending"] = self._sweep_incomplete("marks")
        self._finish(base, fd, record, ok)
        return "ran"

    def _run_sessions(self) -> str:
        base = self._unit_base("sessions")
        # Root discovery runs with NO claim held. Resolving a root can cost
        # two Git calls of up to 20 s each and no deadline wrapper covers it,
        # so under the claim enough slow roots would hold the unit past its
        # end. Unclaimed it only delays this pass: the schedule starts at
        # `claimed_at`, stamped afterwards.
        #
        # A unit that reads as not due is not resolved up front. That read is
        # only a shortcut: the unit can become due between it and the lock,
        # and a due claim is NEVER consumed without resolved roots (that would
        # stamp a whole interval as served with no root visited). So in that
        # case the lock is released, the roots are resolved, and the claim is
        # taken again from scratch.
        roots, refused, resolved = [], [], not self.roots
        while True:
            if not resolved and self._maybe_due(base):
                roots, refused = self._store_roots()
                resolved = True
            fd, record, state = self._claim(base)
            if state == "busy":
                return "busy"
            now = self.clock()
            if state == "locked" and not unit_due(record, now,
                                                  self.timing.interval):
                os.close(fd)
                return "fresh"
            if resolved:
                break
            if fd is not None:
                os.close(fd)
            roots, refused = self._store_roots()
            resolved = True
        record = self._begin(base, fd, now)
        record["skipped"].extend(refused)
        me = unit_id(base)
        end = self.timing.end(now)
        timing = self.timing
        ok = True

        reserve = timing.pair_reserve if roots else 0.0

        def pre(name: str, argv: list, nominal: float, fds) -> None:
            nonlocal ok
            timeout = timing.step(nominal, end, self.clock(), reserve)
            if not timeout:
                record["skipped"].append(name)
                return
            if self._exec(argv, timeout, fds) != 0:
                ok = False

        pre("sessions_purge", self._purge_argv("sessions"),
            NOMINAL["sessions_purge"], [fd])
        pre("reconcile", [self._script("aitask_frozen.sh"), "reconcile"],
            NOMINAL["reconcile"], [fd])
        if not self._harvest(fd, me, end, reserve, record, pre):
            # A peer is STILL harvesting this store. The crash check and the
            # refresh read what a harvest wrote, so they do not start beside
            # one that is in flight: the roots wait for the next pass, where
            # they come first (their guard stamps are untouched).
            record["skipped"].extend(f"root_deferred:{r}" for r in roots)
        elif not self._roots(fd, me, end, roots, record):
            ok = False
        record["sweep_pending"] = self._sweep_incomplete("sessions")
        self._finish(base, fd, record, ok)
        return "ran"

    # -- guarded targets --

    def _guard(self, base: str, me: str, *, wait_until: float | None = None) -> tuple:
        """(fd | None, verdict). verdict: ``run`` (fd may be None when the
        guard is unusable or claims are off), ``busy``, ``covered``."""
        if not self.claims:
            return None, "run"
        try:
            fd = open_lock(base, blocking_until=wait_until, clock=self.clock,
                           sleep=self.sleep)
        except OSError:
            return None, "run"
        if fd is None:
            return None, "busy"
        stamp = read_record(base)
        at = _stamp(stamp, "at", self.clock())
        if (at is not None and stamp.get("unit") != me
                and self.clock() - at < self.timing.interval):
            os.close(fd)
            return None, "covered"
        return fd, "run"

    def _stamp_guard(self, base: str, fd: int | None, me: str) -> None:
        if fd is None:
            return
        try:
            write_record(base, {"v": 1, "at": self.clock(), "unit": me,
                                "runner": self.runner, "pid": os.getpid(),
                                "host": socket.gethostname(),
                                "by": os.path.abspath(__file__)})
        except OSError:
            pass

    def _harvest(self, unit_fd, me, end, reserve, record, pre) -> bool:
        """Run the harvest unless a peer covers it. False when a peer's
        harvest is still running after the bounded wait: the caller then
        defers everything that reads the harvest's output."""
        timing = self.timing
        base = harvest_base(self.sessions_target)
        gfd, verdict = self._guard(base, me)
        if verdict == "busy":
            # A peer is harvesting this store right now. Wait for it to end
            # (its results are what the roots below then read), bounded by
            # what a harvest of our own could have used.
            wait = timing.step(NOMINAL["harvest"], end, self.clock(), reserve)
            # Once it ends, its stamp reads as "covered"; only a peer that
            # died before stamping leaves the harvest to this pass.
            gfd, verdict = self._guard(
                base, me, wait_until=self.clock() + wait if wait else None)
        if verdict != "run":
            record["skipped"].append(f"harvest:{verdict}")
            return verdict != "busy"
        try:
            before = len(record["skipped"])
            pre("harvest", [self._script("aitask_sitrep_harvest.sh"), "all"],
                NOMINAL["harvest"], [unit_fd, gfd])
            if len(record["skipped"]) == before:
                self._stamp_guard(base, gfd, me)
            return True
        finally:
            if gfd is not None:
                os.close(gfd)

    def _maybe_due(self, base: str) -> bool:
        """Whether the unit could run now, read WITHOUT the lock. Only saves
        the root discovery for a pass that will find the unit fresh; the
        claim remains the decision."""
        if not self.claims:
            return True
        try:
            return unit_due(read_record(base), self.clock(), self.timing.interval)
        except OSError:
            return True

    def _store_roots(self) -> tuple:
        """(roots, refused): the canonical roots that hold a sitrep store,
        oldest-served first, and a ``root_refused:`` note per root that could
        not be resolved. Resolution comes FIRST: a linked worktree maps to its
        repository's main checkout, which is where the store and its guard
        live. Called with no claim held."""
        seen, refused = [], []
        for raw in self.roots:
            try:
                root = self.canon(raw)
            except Exception:  # noqa: BLE001 - a refused root is skipped
                refused.append(f"root_refused:{raw}")
                continue
            if root in seen:
                continue
            if os.path.isfile(os.path.join(root, SITREP_STORE, "store.init")):
                seen.append(root)

        def served(root: str) -> float:
            at = _stamp(read_record(root_base(root)), "at", self.clock())
            return float("-inf") if at is None else at

        return sorted(seen, key=lambda r: (served(r), r)), refused

    def _roots(self, unit_fd, me, end, roots, record) -> bool:
        timing = self.timing
        ok = True
        for index, root in enumerate(roots):
            crash_timeout = timing.crash(end, self.clock())
            if not crash_timeout:
                record["skipped"].extend(f"root_no_time:{r}" for r in roots[index:])
                break
            base = root_base(root)
            gfd, verdict = self._guard(base, me)
            if verdict != "run":
                record["skipped"].append(f"root_{verdict}:{root}")
                continue
            try:
                fds = [unit_fd, gfd]
                if self._exec([self._script("aitask_sitrep_harvest.sh"),
                               "crashed", "--root", root],
                              crash_timeout, fds) != 0:
                    ok = False
                budget = timing.refresh(end, self.clock())
                if not budget:
                    record["skipped"].append(f"refresh_no_time:{root}")
                    continue
                if self._exec([self._script("aitask_sitrep_refresh.sh"),
                               "--root", root, "--budget", f"{budget:g}"],
                              budget + timing.refresh_overhead, fds,
                              share=True) != 0:
                    ok = False
                # Stamped after the refresh: "served" means both ran.
                self._stamp_guard(base, gfd, me)
            finally:
                if gfd is not None:
                    os.close(gfd)
        return ok


# --- CLI --------------------------------------------------------------------


def cmd_run(args) -> int:
    try:
        result = Pass(tmux_key=args.tmux_key, observed=args.observed,
                      roots=args.root, runner=args.runner,
                      no_panes=args.no_panes).run(sweep_only=args.sweep_only)
    except Exception as exc:  # noqa: BLE001 - one line, never a traceback
        print(f"PASS_FAILED:{type(exc).__name__}:{exc}")
        try:
            os.unlink(args.observed)
        except OSError:
            pass
        return 1
    print("PASS:" + "|".join(f"{k}={v}" for k, v in sorted(result.items())))
    return 0


def cmd_identity(_args) -> int:
    print(identity())
    return 0


def _status_lines(directory: str, now: float) -> list:
    lines = []
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return lines
    bases = sorted({os.path.join(directory, n.rsplit(".", 1)[0])
                    for n in names if n.endswith((".lock", ".json"))})
    for base in bases:
        name = os.path.basename(base)
        record = read_record(base)
        if record is None and os.path.exists(base + ".json"):
            lines.append(f"CLAIM_UNREADABLE:{base}.json")
            continue
        record = record or {}
        held = lock_held(base)
        at = _stamp(record, "claimed_at", now)
        if at is None:
            at = _stamp(record, "at", now)
        age = "?" if at is None else f"{max(0.0, now - at):.0f}"
        if held:
            state = "running"
        elif "at" in record:
            state = "ended:ok"
        elif record.get("ok") is True:
            state = "ended:ok"
        elif record.get("ok") is False:
            state = "ended:failed"
        else:
            state = "ended:unknown"
        lines.append(
            f"CLAIM:{name}|{directory}|age={age}|{state}"
            f"|runner={record.get('runner', '?')}|pid={record.get('pid', '?')}"
            f"|by={record.get('by', '?')}")
    return lines


def cmd_status(args) -> int:
    """Read-only: one line per unit or guard. Creates nothing."""
    now = time.time()
    sessions_target, marks_target, _ = _stores()
    dirs = []
    for directory in (claims_dir(marks_target), claims_dir(sessions_target)):
        if directory not in dirs:
            dirs.append(directory)
    for raw in (args.root or [os.getcwd()]):
        try:
            root = _default_canon(raw)
        except Exception:  # noqa: BLE001
            root = os.path.realpath(raw)
        directory = root_claims_dir(root)
        if directory not in dirs:
            dirs.append(directory)
    lines = []
    for directory in dirs:
        lines.extend(_status_lines(directory, now))
    print("\n".join(lines) if lines else "NO_CLAIMS")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="maintenance_pass.py")
    sub = parser.add_subparsers(dest="verb", required=True)

    run = sub.add_parser("run")
    run.add_argument("--tmux-key", default="")
    run.add_argument("--observed", required=True)
    run.add_argument("--no-panes", action="store_true")
    run.add_argument("--root", action="append", default=[])
    run.add_argument("--runner", choices=("server", "client"), default="client")
    run.add_argument("--sweep-only", action="store_true")
    run.set_defaults(func=cmd_run)

    ident = sub.add_parser("identity")
    ident.set_defaults(func=cmd_identity)

    status = sub.add_parser("status")
    status.add_argument("--root", action="append", default=[])
    status.set_defaults(func=cmd_status)

    deadline = sub.add_parser("deadline")
    deadline.add_argument("--timeout", type=float, required=True)
    deadline.add_argument("--keep-fds", default="")
    deadline.add_argument("--share", action="store_true")
    deadline.add_argument("cmd", nargs=argparse.REMAINDER)
    deadline.set_defaults(func=cmd_deadline)

    args = parser.parse_args(argv)
    if args.verb == "deadline":
        if args.cmd and args.cmd[0] == "--":
            args.cmd = args.cmd[1:]
        if not args.cmd:
            parser.error("deadline: no command")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
