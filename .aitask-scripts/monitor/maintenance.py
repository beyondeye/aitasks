"""Who starts the maintenance pass, and from what observation (t2443).

The pass itself is ``lib/maintenance_pass.py``: one separate process that runs
the maintenance steps in order under claims. This module is the small part
that lives inside a runner (the status server, or a monitor in fallback):

* :func:`collect_observation` / :func:`collect_panes` /
  :func:`write_observation_file` turn a producer's discovery facts into the
  observation file the pass takes;
* :class:`MaintenanceDriver` decides, on each tick, whether a pass is due
  according to the claim records, and starts one detached.

The driver never waits for a pass and never kills one: a pass outlives its
runner by design, which is what keeps the schedule and the no-overlap rule
intact across a disconnect, a reconnect or a server restart. Whether THIS
runner should drive at all is the caller's question (``job_runner`` on the
status client; the server drives whenever it advertises the job).
"""

from __future__ import annotations

import asyncio
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent.parent
_LIB_DIR = _SCRIPT_DIR / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import agent_marks  # noqa: E402
import maintenance_pass  # noqa: E402

JOB = "maintenance"
PASS_PY = _LIB_DIR / "maintenance_pass.py"

#: First check this long after a runner starts. Mirrors the monitors' former
#: ``_MARKS_PURGE_STARTUP_GRACE``: past a client's connect deadline, far below
#: the interval.
STARTUP_GRACE = 60.0

#: A fallback client waits a random part of this (at most an eighth of the
#: interval) before starting a pass, then re-reads the schedule, so many
#: monitors do not all start a process at once.
CLIENT_JITTER = 5.0

#: Longest wait between two looks at the schedule while a sweep is pending or
#: a pass could not be started.
RECHECK = 30.0


def startup_grace() -> float:
    if maintenance_pass.test_mode():
        raw = os.environ.get("AITASKS_MAINTENANCE_STARTUP_GRACE", "")
        try:
            value = float(raw)
            if value >= 0:
                return value
        except ValueError:
            pass
    return STARTUP_GRACE


def canonical_root(root) -> str | None:
    """Canonical project root for a mapping value, or ``None``."""
    if root is None:
        return None
    return agent_marks.mark_key(root, "")[0]


def collect_observation(monitor, root_for_session):
    """Snapshot what discovery can prove about liveness.

    Returns ``(observed_windows_by_root, sweepable_roots, complete)``.

    Both inputs come from **discovery**, via
    ``TmuxMonitor.last_enumerated_sessions()`` and
    ``last_discovered_agents()`` -- never from snapshots. ``commit_snapshots``
    drops any pane whose *content capture* failed, so the snapshots are "panes
    we successfully read", not "panes that exist". Deriving the agent set from
    them would make a transient capture failure indistinguishable from a
    departed agent, and the purge would delete a live mark. Discovery output
    has no such hole.
    """
    sessions = getattr(monitor, "last_enumerated_sessions", None)
    agents = getattr(monitor, "last_discovered_agents", None)
    if sessions is None or agents is None:
        # A monitor that cannot report discovery facts gives no basis for
        # concluding anything departed. Fail closed.
        return {}, set(), False

    observed: dict[str, set[str]] = {}
    sweepable: set[str] = set()
    complete = True

    for session in sessions():
        root = root_for_session(session)
        if root is None:
            # An enumerated session we cannot attribute to a project. Not a
            # gap in agent visibility -- it simply is not sweepable.
            continue
        sweepable.add(root)
        observed.setdefault(root, set())

    for session, window in agents():
        root = root_for_session(session)
        if root is None:
            # A discovered agent we cannot attribute. Its window would be
            # missing from observed[root] while that root may still be
            # sweepable, so its live mark could be deleted. Suppress the whole
            # sweep -- a visibility gap must never cause a deletion.
            complete = False
            continue
        observed.setdefault(root, set()).add(window)

    return observed, sweepable, complete


def collect_panes(monitor, root_for_session):
    """Discovered panes re-keyed ``(session, window) -> (root, window)``, or
    ``None`` when they cannot be read.

    ``None`` is a SAFE answer: a file with ``WINDOW`` but no ``PANE`` rows is
    pane-incomplete for that root, so ``dead_window`` still applies and
    ``dead_pane`` does not. An unattributable session is dropped rather than
    guessed: its panes would otherwise be filed under another project's root.
    """
    if monitor is None:
        return None
    try:
        panes: dict = {}
        for (session, window), rows in monitor.last_discovered_panes().items():
            root = root_for_session(session)
            if root is not None:
                panes.setdefault((root, window), []).extend(rows)
        return panes
    except Exception:  # noqa: BLE001 - no panes is the safe answer
        return None


def write_observation_file(observed, sweepable, complete, panes=None) -> str:
    """One observation file serving BOTH liveness purges (t1705_7).

    ``PANE`` rows are a backward-compatible superset: ``agent_marks`` skips
    them, ``agent_sessions`` requires them for its ``dead_pane`` rule.

    ``panes`` is keyed by **(root, window)** -- already project-resolved by the
    caller. Keying on the window name alone would merge two projects that
    happen to share one.

    Omitting ``panes`` yields a file with ``WINDOW`` rows but no ``PANE`` rows,
    which the session store treats as pane-incomplete. Fail-closed by
    construction, not by a flag.
    """
    fd, path = tempfile.mkstemp(prefix="ait-marks-obs-", suffix=".tsv")
    rows_for = panes or {}
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        if not complete:
            fh.write("INCOMPLETE\n")
        for root in sorted(sweepable):
            fh.write(f"ROOT\t{root}\n")
        for root in sorted(observed):
            for window in sorted(observed[root]):
                fh.write(f"WINDOW\t{root}\t{window}\n")
                for pane_id, pane_pid, dead in rows_for.get((root, window), ()):
                    fh.write(
                        f"PANE\t{root}\t{window}\t{pane_id}\t"
                        f"{pane_pid}\t{1 if dead else 0}\n"
                    )
    return path


def _launch_pass(argv: list):
    """Start a pass detached: its own session, no stdio. Blocking; the driver
    calls it in a worker thread. The test seam.

    A plain ``Popen``, not an asyncio subprocess: an asyncio transport KILLS
    its child when it is closed -- which a closing event loop does -- so a
    runner that stops normally (a restarted server, a quit monitor) would take
    the in-flight pass with it. The pass must outlive whoever started it.
    """
    return subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True)


class MaintenanceDriver:
    """Start a maintenance pass when the claim records say one is due.

    ``observe()`` returns ``(observed, sweepable, complete, panes, roots)``
    from the runner's current discovery. ``tmux_key()`` returns the tmux
    server key (may be a coroutine function; ``""`` when unknown, which makes
    the pass run unclaimed). ``runner`` is ``"server"`` or ``"client"``.
    """

    def __init__(self, *, runner: str, observe, tmux_key, clock=time.time,
                 jitter: float | None = None, grace: float | None = None,
                 launch=_launch_pass, schedule=maintenance_pass.schedule,
                 sleep=asyncio.sleep, python: str | None = None):
        self.runner = runner
        self._observe = observe
        self._tmux_key = tmux_key
        self._clock = clock
        # Never more than an eighth of the interval (matters only when a test
        # shortens the interval; 600 s leaves the full jitter).
        self._jitter = (min(CLIENT_JITTER, maintenance_pass.interval() / 8.0)
                        if runner == "client" else 0.0) \
            if jitter is None else jitter
        self._launch = launch
        #: True from the moment a launch is handed to its worker thread until
        #: that thread is done, whatever happened to the tick that started it.
        self._launching = False
        self._schedule = schedule
        self._sleep = sleep
        self._python = python or sys.executable
        self._busy = False
        self._proc = None
        self._key: str | None = None
        #: Wall time of the last pass this driver started; the fallback
        #: schedule when the records cannot provide one.
        self._last_start: float | None = None
        self._not_before = clock() + (startup_grace() if grace is None else grace)
        self.started = 0

    # -- schedule --

    def _recheck(self) -> float:
        return min(RECHECK, maintenance_pass.interval() / 4.0)

    async def _resolve_key(self) -> str:
        if self._key is None:
            value = self._tmux_key()
            if asyncio.iscoroutine(value):
                value = await value
            self._key = value or ""
        return self._key

    def _due_at(self, sched: dict) -> float:
        """When the next pass is due, from the records or, without usable
        records (first run, claims off, claim layer unusable), from this
        driver's own last start."""
        due = sched.get("due_at")
        if due is not None:
            return due
        if self._last_start is not None:
            return self._last_start + maintenance_pass.interval()
        return float("-inf")

    def in_flight(self) -> bool:
        if self._launching:
            return True
        proc = self._proc
        if proc is None:
            return False
        poll = getattr(proc, "poll", None)     # reaps a finished pass
        return (poll() if poll is not None else proc.returncode) is None

    async def tick(self) -> str:
        """One look at the schedule. Returns what happened: ``wait``,
        ``in_flight``, ``started``, ``sweep`` or ``error``. Never raises."""
        if self._busy:
            return "wait"
        now = self._clock()
        if now < self._not_before:
            return "wait"
        if self.in_flight():
            return "in_flight"
        self._busy = True
        try:
            return await self._tick(now)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - maintenance must never break a tick
            self._not_before = self._clock() + self._recheck()
            return "error"
        finally:
            self._busy = False

    async def _tick(self, now: float) -> str:
        key = await self._resolve_key()
        sched = await asyncio.to_thread(self._schedule, key)
        due_at = self._due_at(sched)
        if now >= due_at:
            if self._jitter:
                await self._sleep(random.uniform(0.0, self._jitter))
                sched = await asyncio.to_thread(self._schedule, key)
                due_at = self._due_at(sched)
                if self._clock() < due_at:
                    self._arm(sched, due_at)
                    return "wait"
            await self._start(key, sweep_only=False)
            # The pass stamps `claimed_at` within moments; look again soon and
            # arm from the record then.
            self._not_before = self._clock() + min(self._recheck(), 5.0)
            return "started"
        pending = sched.get("sweep_pending") or {}
        if any(pending.values()):
            obs = self._observe()
            marks_ok = bool(obs[2])
            sessions_ok = marks_ok and obs[3] is not None
            if (pending.get("marks") and marks_ok) or (
                    pending.get("sessions") and sessions_ok):
                await self._start(key, sweep_only=True, obs=obs)
                self._not_before = self._clock() + self._recheck()
                return "sweep"
        self._arm(sched, due_at)
        return "wait"

    def _arm(self, sched: dict, due_at: float) -> None:
        now = self._clock()
        nxt = max(due_at, now)
        if any((sched.get("sweep_pending") or {}).values()):
            nxt = min(nxt, now + self._recheck())
        self._not_before = nxt

    async def _start(self, key: str, *, sweep_only: bool, obs=None) -> None:
        obs = obs or self._observe()
        # The worker thread creates the observation file, starts the pass and
        # does the bookkeeping: one owner from the file's first byte on.
        # Cancelling this coroutine (a tick cancelled at shutdown, a closing
        # loop) cannot stop a thread that is already running, so nothing on
        # this side touches the file. And when the queued work is cancelled
        # before its thread starts, no file exists yet.
        self._launching = True
        future = asyncio.ensure_future(asyncio.to_thread(
            self._launch_owned, key, obs, sweep_only))
        future.add_done_callback(self._launch_done)
        await asyncio.shield(future)

    def _launch_done(self, future) -> None:
        """The launch is over, or never ran (its queued work was cancelled).
        Also consumes the outcome when the awaiting tick was cancelled, so a
        failed launch is not logged as a never-retrieved exception."""
        self._launching = False
        if not future.cancelled():
            future.exception()

    def _launch_owned(self, key: str, obs: tuple, sweep_only: bool) -> None:
        """Worker thread: write the observation file, start the pass and
        settle who owns the file. Started => the pass does (it removes the
        file when it ends). Not started => this removes it. Runs to its end
        even when its caller was cancelled or the loop is gone, and touches
        only plain attributes."""
        observed, sweepable, complete, panes, roots = obs
        path = None
        try:
            path = write_observation_file(observed, sweepable, complete,
                                          panes=panes)
            argv = [self._python, str(PASS_PY), "run", "--tmux-key", key,
                    "--observed", path, "--runner", self.runner]
            if panes is None:
                argv.append("--no-panes")
            if sweep_only:
                argv.append("--sweep-only")
            for root in sorted(roots):
                argv += ["--root", root]
            try:
                proc = self._launch(argv)
            except BaseException:
                try:
                    os.unlink(path)
                except OSError:
                    pass
                raise
            self._proc = proc
            if not sweep_only:
                self._last_start = self._clock()
            self.started += 1
        finally:
            self._launching = False
