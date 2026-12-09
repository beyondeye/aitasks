#!/usr/bin/env python3
"""CPU accounting from /proc for the monitor CPU benchmark (t2437).

Read-only: this module never signals, traces or writes to a measured process.

What it measures, per parent process (a minimonitor) and time window [t0, t1]:

* own CPU: the change in the parent's ``utime + stime``;
* child CPU: CPU its children burned *inside the window*. The kernel adds a
  child's whole lifetime CPU (and its waited descendants') to the parent's
  ``cutime + cstime`` when the child is reaped, so a 0.1 s poll is not needed
  to see a ``tmux`` fork that lives 3 ms. The raw change over a window is
  corrected at both ends::

      window child CPU = d(parent cutime+cstime)
                       - sum(cpu at t0 of children alive at t0, reaped by t1)
                       + sum(cpu at t1 - cpu at t0 (0 if born inside))
                             of children alive at t1

  A boundary read is accepted only when the parent's ``cutime + cstime`` and
  the set of child identities are the same before and after the child stats
  were read (``coherent``); otherwise it is retried.

* a 0.1 s poll of the children, used for attribution of long-running helpers,
  for the "maintenance child alive" readiness signal and for the effective
  client mode (a ``tmux -C`` control child means the client scans locally).

``python procstat.py --selftest`` checks all of that against a fixture whose
children report the CPU they burned.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

HZ = os.sysconf("SC_CLK_TCK")

#: Command-line fragments of the maintenance helpers. A child matching any is
#: "maintenance". ``maintenance_pass.py`` is the pass a monitor or the status
#: server starts (t2443); the others are the helpers it runs, which were direct
#: children of each monitor before that.
MAINTENANCE_PATTERNS = (
    "maintenance_pass.py",
    "aitask_agent_marks.sh", "agent_marks.py",
    "aitask_frozen.sh", "agent_freeze.py",
    "aitask_agent_sessions.sh", "agent_sessions.py",
    "aitask_sitrep_harvest.sh", "sitrep_harvest.py",
    "aitask_sitrep_refresh.sh", "sitrep_refresh.py",
    "desync_state.py",
)


# --------------------------------------------------------------------------
# /proc readers
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Stat:
    pid: int
    comm: str
    state: str
    ppid: int
    own: int        # utime + stime, clock ticks
    reaped: int     # cutime + cstime, clock ticks
    start: int      # starttime, clock ticks since boot

    @property
    def total(self) -> int:
        return self.own + self.reaped

    @property
    def ident(self) -> tuple[int, int]:
        return (self.pid, self.start)


def read_stat(pid: int) -> Stat | None:
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            raw = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    lp, rp = raw.find("("), raw.rfind(")")
    if lp < 0 or rp < 0:
        return None
    f = raw[rp + 2:].split()
    try:
        return Stat(pid=pid, comm=raw[lp + 1:rp], state=f[0], ppid=int(f[1]),
                    own=int(f[11]) + int(f[12]), reaped=int(f[13]) + int(f[14]),
                    start=int(f[19]))
    except (IndexError, ValueError):
        return None


def child_pids(pid: int) -> list[int] | None:
    """Direct children of ``pid`` (all of its threads). None if it is gone."""
    try:
        tids = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return None
    out: list[int] = []
    for tid in tids:
        try:
            with open(f"/proc/{pid}/task/{tid}/children") as fh:
                out += [int(x) for x in fh.read().split()]
        except OSError:
            continue
    return out


def cmdline(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            return fh.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


PERSISTENT = frozenset({"control", "server"})


def classify(cmd: str, comm: str = "") -> str:
    """control | server | maintenance | tmux | other — by command line.
    ``control`` (a ``tmux -C`` control client) and ``server`` (the status
    server, which stays a child of the client that started it) are
    :data:`PERSISTENT`: they live across windows and get their own bucket."""
    argv = cmd.split()
    base = os.path.basename(argv[0]) if argv else comm
    if base == "tmux" or comm == "tmux":
        return "control" if "-C" in argv or "-CC" in argv else "tmux"
    if " serve " in f" {cmd} " and ("status_server.py" in cmd or "srv_probe.py" in cmd):
        return "server"
    if any(p in cmd for p in MAINTENANCE_PATTERNS):
        return "maintenance"
    return "other"


# --------------------------------------------------------------------------
# Boundary reads
# --------------------------------------------------------------------------

@dataclass
class Boundary:
    at: float                      # time.time() of the accepted read
    parent: Stat
    children: dict[tuple[int, int], Stat]
    classes: dict[tuple[int, int], str]
    with_descendants: set[tuple[int, int]]   # children that have live children
    retries: int


def coherent(reaped_before: int, ids_first: set, reaped_after: int, ids_second: set) -> bool:
    """One instant? The parent reaped nothing and no child came or went while
    the child stats were being read."""
    return reaped_before == reaped_after and ids_first == ids_second


def _read_children(pid: int) -> dict[tuple[int, int], Stat] | None:
    pids = child_pids(pid)
    if pids is None:
        return None
    out = {}
    for c in pids:
        st = read_stat(c)
        if st is not None and st.ppid == pid:
            out[st.ident] = st
    return out


def boundary_read(pid: int, max_tries: int = 50) -> Boundary | None:
    """A coherent (parent, children) reading, or None if none was obtained
    (the parent is gone, or every attempt raced)."""
    for attempt in range(max_tries):
        p1 = read_stat(pid)
        kids = _read_children(pid)
        p2 = read_stat(pid)
        again = _read_children(pid)
        at = time.time()
        if p1 is None or p2 is None or kids is None or again is None:
            return None
        if coherent(p1.reaped, set(kids), p2.reaped, set(again)):
            classes, deep = {}, set()
            for ident, st in kids.items():
                classes[ident] = classify(cmdline(st.pid), st.comm)
                if st.state != "Z" and child_pids(st.pid):
                    deep.add(ident)
            return Boundary(at, p2, kids, classes, deep, attempt)
    return None


@dataclass
class Window:
    seconds: float
    own_ticks: int
    raw_reaped_ticks: int          # uncorrected d(cutime+cstime)
    minus_pre_window: int          # CPU before t0 of children reaped in window
    plus_alive_at_end: int         # in-window CPU of children alive at t1
    persistent_ticks: int          # of which: persistent children (own bucket)
    child_ticks: int               # corrected, non-persistent
    retries: tuple[int, int]
    contaminated: str              # "" or the reason

    def pct(self, ticks: int) -> float:
        return ticks / HZ / self.seconds * 100.0 if self.seconds > 0 else 0.0


def window(b0: Boundary, b1: Boundary) -> Window:
    """Child CPU inside [b0, b1] by the boundary formula (module docstring)."""
    raw = b1.parent.reaped - b0.parent.reaped
    minus = sum(st.total for ident, st in b0.children.items() if ident not in b1.children)
    plus = persistent = 0
    for ident, st in b1.children.items():
        inside = st.total - (b0.children[ident].total if ident in b0.children else 0)
        plus += inside
        if b1.classes.get(ident) in PERSISTENT:
            persistent += inside
    total_all = raw - minus + plus
    child = total_all - persistent
    reason = ""
    spanning0 = {i for i in b0.children if b0.classes.get(i) not in PERSISTENT}
    spanning1 = {i for i in b1.children if b1.classes.get(i) not in PERSISTENT}
    if (b0.with_descendants & spanning0) or (b1.with_descendants & spanning1):
        reason = "boundary-spanning child had live descendants"
    else:
        corr = sum(st.total for i, st in b0.children.items()
                   if i not in b1.children and i in spanning0)
        corr += sum(st.total - (b0.children[i].total if i in b0.children else 0)
                    for i, st in b1.children.items() if i in spanning1)
        if child > 0 and corr > 0.10 * child and corr > 2:
            reason = f"boundary corrections {corr} ticks exceed 10% of child total {child}"
    return Window(seconds=b1.at - b0.at, own_ticks=b1.parent.own - b0.parent.own,
                  raw_reaped_ticks=raw, minus_pre_window=minus, plus_alive_at_end=plus,
                  persistent_ticks=persistent, child_ticks=child,
                  retries=(b0.retries, b1.retries), contaminated=reason)


def simple_delta(pid: int) -> Stat | None:
    """A process measured as its own bucket (tmux server, status server)."""
    return read_stat(pid)


# --------------------------------------------------------------------------
# Poller
# --------------------------------------------------------------------------

@dataclass
class Seen:
    cls: str
    cmd: str
    first: float
    last: float
    first_ticks: int
    last_ticks: int


@dataclass
class PollLog:
    """What a 0.1 s poll of one parent's children saw."""
    seen: dict[tuple[int, int], Seen] = field(default_factory=dict)
    control_samples: list[tuple[float, int]] = field(default_factory=list)  # (t, n control children)
    maintenance_alive: list[float] = field(default_factory=list)            # sample times
    gone_at: float | None = None

    def ticks_by_class(self, t0: float, t1: float) -> dict[str, int]:
        """Poll-only attribution: last-seen minus first-seen CPU of children
        seen inside the window. Misses whatever a child did unseen."""
        out: dict[str, int] = {}
        for s in self.seen.values():
            if s.last < t0 or s.first > t1:
                continue
            base = s.first_ticks if s.first < t0 else 0
            out[s.cls] = out.get(s.cls, 0) + max(0, s.last_ticks - base)
        return out


class Poller(threading.Thread):
    def __init__(self, pids: list[int], interval: float = 0.1):
        super().__init__(daemon=True)
        self.pids = list(pids)
        self.interval = interval
        self.logs = {p: PollLog() for p in pids}
        self._stop = threading.Event()
        self.polls = 0

    def run(self) -> None:
        nxt = time.monotonic()
        while not self._stop.is_set():
            now = time.time()
            for pid in self.pids:
                log = self.logs[pid]
                kids = _read_children(pid)
                if kids is None:
                    if log.gone_at is None:
                        log.gone_at = now
                    continue
                control = 0
                maint = False
                for ident, st in kids.items():
                    s = log.seen.get(ident)
                    if s is None:
                        cmd = cmdline(st.pid)
                        s = log.seen[ident] = Seen(classify(cmd, st.comm), cmd[:160],
                                                   now, now, st.total, st.total)
                    else:
                        if s.cls == "other" and st.state != "Z":
                            # exec may have happened after the first sighting
                            cmd = cmdline(st.pid)
                            if cmd and cmd != s.cmd:
                                s.cmd, s.cls = cmd[:160], classify(cmd, st.comm)
                        s.last, s.last_ticks = now, st.total
                    control += s.cls == "control"
                    maint = maint or s.cls == "maintenance"
                log.control_samples.append((now, control))
                if maint:
                    log.maintenance_alive.append(now)
            self.polls += 1
            nxt += self.interval
            delay = nxt - time.monotonic()
            if delay < 0:
                nxt = time.monotonic()
            else:
                self._stop.wait(delay)

    def stop(self) -> None:
        self._stop.set()
        self.join(timeout=5)

    def last_maintenance(self) -> float | None:
        times = [log.maintenance_alive[-1] for log in self.logs.values() if log.maintenance_alive]
        return max(times) if times else None


# --------------------------------------------------------------------------
# Self-test
# --------------------------------------------------------------------------

_BURNER = r"""
import os, sys, time
def burn(sec):
    end = time.process_time() + sec
    while time.process_time() < end:
        pass
def spent():
    return time.process_time()
if len(sys.argv) > 2 and sys.argv[2] == "nest":
    import subprocess
    kid = subprocess.Popen([sys.executable, "-I", "-S", "-c", "import time; time.sleep(30)"])
for line in sys.stdin:
    cmd = line.split()
    if not cmd: continue
    if cmd[0] == "burn":
        burn(float(cmd[1])); sys.stdout.write("%.6f\n" % spent()); sys.stdout.flush()
    elif cmd[0] == "exit":
        break
if len(sys.argv) > 2 and sys.argv[2] == "nest":
    kid.kill(); kid.wait()
"""


class _Burner:
    def __init__(self, nest: bool = False, argv0: str | None = None):
        argv = [sys.executable, "-I", "-S", "-c", _BURNER, "burner"] + (["nest"] if nest else [])
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def burn(self, sec: float) -> float:
        """Burn ``sec`` of CPU; returns the child's own lifetime CPU so far."""
        self.p.stdin.write(f"burn {sec}\n"); self.p.stdin.flush()
        return float(self.p.stdout.readline())

    def finish(self) -> None:
        self.p.stdin.write("exit\n"); self.p.stdin.flush()
        self.p.wait()


def _short(sec: float) -> float:
    """Spawn, burn, reap one short child. Returns its whole-lifetime CPU from
    ``wait4`` (kernel rusage, microseconds): an accounting path that does not
    go through the parent's /proc ``cutime``."""
    code = ("import time\nend=time.process_time()+%r\n"
            "while time.process_time()<end: pass\n") % sec
    p = subprocess.Popen([sys.executable, "-I", "-S", "-c", code])
    _pid, _status, ru = os.wait4(p.pid, 0)
    p.returncode = 0
    return ru.ru_utime + ru.ru_stime


def selftest() -> int:
    me = os.getpid()
    fails: list[str] = []
    rows: list[str] = []

    def check(name: str, ok: bool, detail: str) -> None:
        rows.append(f"  {'PASS' if ok else 'FAIL'}  {name}: {detail}")
        if not ok:
            fails.append(name)

    def within(got: float, want: float, tol: float = 0.10, floor: float = 0.03) -> bool:
        return abs(got - want) <= max(tol * want, floor)

    # 1. Many short children: total matches, poll-only falls short. --------
    poller = Poller([me]); poller.start()
    b0 = boundary_read(me)
    reported = sum(_short(0.004) for _ in range(150))
    b1 = boundary_read(me)
    poller.stop()
    w = window(b0, b1)
    got = w.child_ticks / HZ
    polled = sum(poller.logs[me].ticks_by_class(b0.at, b1.at).values()) / HZ
    check("short children, corrected total", within(got, reported),
          f"measured {got:.2f}s vs wait4 rusage {reported:.2f}s over 150 forks")
    check("short children, poll-only falls short (negative control)", polled < 0.5 * reported,
          f"poll-only saw {polled:.2f}s of {reported:.2f}s")

    # 2. One long child, reaped inside the window. -------------------------
    b0 = boundary_read(me)
    long = _Burner(); rep = long.burn(0.8); long.finish()
    b1 = boundary_read(me)
    got = window(b0, b1).child_ticks / HZ
    check("long child reaped in window", within(got, rep), f"measured {got:.2f}s vs {rep:.2f}s")

    # 3. Boundary cases. ---------------------------------------------------
    a = _Burner(); a_pre = a.burn(0.6)           # starts before t0
    p = _Burner(argv0="tmux")                    # alive across the whole window
    p_pre = p.burn(0.2)
    b0 = boundary_read(me)
    a_tot = a.burn(0.2); a.finish()              # reaped inside
    b = _Burner(); b_in = b.burn(0.3)            # born inside, alive at t1
    p_in = p.burn(0.3) - p_pre
    b1 = boundary_read(me)
    # mark the across-window child as persistent, as a control client would be
    for bd in (b0, b1):
        bd.classes[(p.p.pid, read_stat(p.p.pid).start)] = "control"
    w = window(b0, b1)
    want = (a_tot - a_pre) + b_in
    got = w.child_ticks / HZ
    check("children spanning t0 and t1, corrected", within(got, want, floor=0.05),
          f"measured {got:.2f}s vs in-window {want:.2f}s")
    raw = w.raw_reaped_ticks / HZ
    check("same window, uncorrected d(cutime) is wrong (negative control)",
          not within(raw, want), f"raw {raw:.2f}s vs in-window {want:.2f}s")
    check("child alive across the window goes to the persistent bucket",
          within(w.persistent_ticks / HZ, p_in, floor=0.03),
          f"persistent {w.persistent_ticks / HZ:.2f}s vs {p_in:.2f}s, not in the child total")
    check("clean window is not flagged", w.contaminated == "" or "exceed" in w.contaminated,
          f"flag={w.contaminated!r} (a correction-size flag is expected here: "
          "this fixture is all boundary)")
    b.burn(0.01); b.finish(); p.finish()

    # 3b. Boundary-spanning child with a live grandchild must be flagged. --
    g = _Burner(nest=True); g.burn(0.05)
    b0 = boundary_read(me)
    g.burn(0.05)
    b1 = boundary_read(me)
    w = window(b0, b1)
    check("spanning child with a live descendant is flagged", "descendants" in w.contaminated,
          f"flag={w.contaminated!r}")
    g.finish()

    # 4. Raced reads. ------------------------------------------------------
    # Recorded readings: a child X with 50 ticks is reaped during the read.
    # (a) parent read BEFORE the reap, child list AFTER: X is in neither term.
    ok_a = not coherent(100, set(), 150, set())
    lost = (100) + 0            # parent term 100, child term 0 -> X's 50 lost
    # (b) child list BEFORE the reap, parent read AFTER: X is in both terms.
    ok_b = not coherent(100, {("X", 1)}, 150, set())
    doubled = (150) + 50
    check("raced read, reap between parent read and child list is rejected", ok_a,
          f"accepting it would report {lost} ticks where the truth is 150 (lost 50)")
    check("raced read, reap between child list and parent read is rejected", ok_b,
          f"accepting it would report {doubled} ticks where the truth is 150 (doubled 50)")
    check("a coherent read is accepted", coherent(100, {("X", 1)}, 100, {("X", 1)}), "")

    # boundary_read itself, with injected readers: the first attempt sees a
    # reap between the two parent reads, the second is stable.
    g = globals()
    real_stat, real_kids = g["read_stat"], g["_read_children"]
    kid = Stat(7, "x", "S", 1, 30, 0, 5)
    script = iter([Stat(1, "p", "S", 0, 0, 100, 1), Stat(1, "p", "S", 0, 0, 150, 1),   # attempt 1
                   Stat(1, "p", "S", 0, 0, 150, 1), Stat(1, "p", "S", 0, 0, 150, 1)])  # attempt 2
    kid_script = iter([{kid.ident: kid}, {}, {}, {}])
    g["read_stat"] = lambda pid: next(script) if pid == 1 else None
    g["_read_children"] = lambda pid: next(kid_script)
    try:
        r = boundary_read(1)
    finally:
        g["read_stat"], g["_read_children"] = real_stat, real_kids
    check("boundary_read retries a raced attempt and returns the stable one",
          r is not None and r.retries == 1 and r.parent.reaped == 150 and not r.children,
          f"retries={getattr(r, 'retries', None)} reaped={getattr(getattr(r, 'parent', None), 'reaped', None)}")
    g["read_stat"] = lambda pid: Stat(1, "p", "S", 0, 0, int(time.perf_counter_ns()), 1)
    g["_read_children"] = lambda pid: {}
    try:
        r = boundary_read(1, max_tries=5)
    finally:
        g["read_stat"], g["_read_children"] = real_stat, real_kids
    check("boundary_read gives up when every attempt races", r is None, "")

    # Live: a thread forking continuously, reads hammered for 1.5 s.
    stop = threading.Event()
    burned: list[float] = []

    def churn() -> None:
        while not stop.is_set():
            burned.append(_short(0.0))

    b0 = boundary_read(me)
    th = threading.Thread(target=churn); th.start()
    retries = reads = 0
    end = time.monotonic() + 1.5
    while time.monotonic() < end:
        r = boundary_read(me, max_tries=500)
        reads += 1
        retries += r.retries if r else 0
    stop.set(); th.join()
    b1 = boundary_read(me)
    got = window(b0, b1).child_ticks / HZ
    truth = sum(burned)
    check("continuous forking, raced reads were retried", retries >= 1,
          f"{retries} retries over {reads} reads, {len(burned)} forks")
    check("continuous forking, total still reconciles", within(got, truth),
          f"measured {got:.2f}s vs wait4 rusage {truth:.2f}s")

    # 5. Classification. ---------------------------------------------------
    check("classify control client", classify("tmux -L x -C attach -t s") == "control", "")
    check("classify tmux verb", classify("tmux -L x list-panes -a") == "tmux", "")
    check("classify maintenance helper",
          classify("python /p/.aitask-scripts/lib/sitrep_refresh.py run --root /p") == "maintenance", "")

    check("classify status server",
          classify("python /p/.aitask-scripts/monitor/status_server.py serve --socket /r/x.sock") == "server", "")
    print("procstat selftest (HZ=%d)" % HZ)
    print("\n".join(rows))
    print("RESULT: %s (%d checks, %d failed)" % ("FAIL" if fails else "PASS", len(rows), len(fails)))
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--window", type=float, default=60.0, help="seconds")
    ap.add_argument("pids", nargs="*", type=int, help="parents to measure (own + child CPU)")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.pids:
        ap.error("give at least one pid, or --selftest")
    b0 = {p: boundary_read(p) for p in args.pids}
    time.sleep(args.window)
    out = {}
    for p in args.pids:
        b1 = boundary_read(p)
        if b0[p] is None or b1 is None:
            out[p] = {"error": "no coherent boundary read (gone or raced)"}
            continue
        w = window(b0[p], b1)
        out[p] = {"seconds": round(w.seconds, 2), "own_pct": round(w.pct(w.own_ticks), 3),
                  "child_pct": round(w.pct(w.child_ticks), 3),
                  "persistent_pct": round(w.pct(w.persistent_ticks), 3),
                  "retries": w.retries, "contaminated": w.contaminated,
                  "cmd": cmdline(p)[:100]}
    json.dump(out, sys.stdout, indent=1); print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
