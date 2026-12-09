#!/usr/bin/env python3
"""CPU spent by monitor maintenance on a live host (t2443).

    python3 aidocs/benchmarks/monitor_cpu/maint_children.py <seconds>

Polls /proc every 0.1 s for the given window and attributes CPU to the
maintenance helpers, whoever starts them:

* a **pass** (`lib/maintenance_pass.py run`), started by a status server or a
  monitor, and under it each helper behind its `deadline` wrapper;
* on framework copies older than the pass: helpers that are **direct children
  of a monitor or minimonitor**.

A process is charged `utime+stime+cutime+cstime` at its last sighting MINUS
the value at its first sighting, so a process that already existed when the
window opened is charged only what it used inside the window (the earlier
script charged its whole lifetime). `cutime`/`cstime` count reaped
descendants, so a helper's own children are included once it has waited for
them.

Rows are split by project (the checkout whose scripts ran) and by parent kind.
The cross-check compares the sum attributed to each parent kind with those
parents' own `cutime+cstime` growth over the window: the two agree when every
child was seen at least twice and finished inside the window.

Read-only. Needs Linux /proc.
"""

from __future__ import annotations

import collections
import os
import re
import sys
import time

HZ = os.sysconf("SC_CLK_TCK")
SCRIPT_RE = re.compile(rb"/([^/\s]+)/\.aitask-scripts/(?:[\w/]+/)?([\w.]+)")
PARENT_RE = re.compile(
    rb"/([^/\s]+)/\.aitask-scripts/monitor/"
    rb"(minimonitor_app|monitor_app|status_server)\.py")
PASS_RE = re.compile(rb"/([^/\s]+)/\.aitask-scripts/lib/maintenance_pass\.py\0run\0")
WRAP_RE = re.compile(rb"/lib/maintenance_pass\.py\0deadline\0")
#: Helper commands that are maintenance (a monitor has other children too:
#: tmux, the shadow capture, the status server it started).
MAINT = ("aitask_agent_marks", "agent_marks", "aitask_agent_sessions",
         "agent_sessions", "aitask_frozen", "agent_freeze",
         "aitask_sitrep_harvest", "sitrep_harvest", "aitask_sitrep_refresh",
         "sitrep_refresh")


def is_maint(key: str) -> bool:
    return key.startswith(MAINT)


def stat(pid):
    """(ppid, total incl. reaped children, own, children, starttime) or None."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            raw = fh.read().decode("latin1")
        r = raw[raw.rindex(")") + 2:].split()
        own = int(r[11]) + int(r[12])
        kids = int(r[13]) + int(r[14])
        return int(r[1]), own + kids, own, kids, r[19]
    except (OSError, ValueError, IndexError):
        return None


def cmdline(pid) -> bytes:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            return fh.read()
    except OSError:
        return b""


def helper_key(raw: bytes) -> tuple:
    """(command, root basename) of a helper's argv."""
    argv = [a.decode("utf8", "replace") for a in raw.split(b"\0") if a]
    if "--" in argv and any("maintenance_pass.py" in a for a in argv):
        argv = argv[argv.index("--") + 1:]
    idx = next((i for i, a in enumerate(argv) if ".aitask-scripts/" in a), None)
    if idx is None:
        return (os.path.basename(argv[0]) if argv else "?"), ""
    rest = argv[idx + 1:]
    verb = rest[0] if rest and not rest[0].startswith("-") else ""
    root = ""
    if "--root" in rest and rest.index("--root") + 1 < len(rest):
        root = os.path.basename(rest[rest.index("--root") + 1])
    return (os.path.basename(argv[idx]) + " " + verb).strip(), root


def project_of(raw: bytes) -> str:
    m = SCRIPT_RE.search(raw)
    return m.group(1).decode("utf8", "replace") if m else "?"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    duration = float(sys.argv[1])

    parents: dict = {}      # pid -> [kind, project, own0, kids0]
    passes: dict = {}       # pid -> [project, runner kind, first, last, t0, t1]
    helpers: dict = {}      # (pid, start) -> [key, root, project, parent kind, first, last, t0, t1]

    def scan(now: float) -> None:
        live = {}
        for name in os.listdir("/proc"):
            if name.isdigit():
                s = stat(name)
                if s:
                    live[int(name)] = s
        for pid, s in live.items():
            if pid in parents:
                continue
            raw = cmdline(pid)
            m = PARENT_RE.search(raw)
            if m and (m.group(2) != b"status_server" or b"\0serve\0" in raw + b"\0"):
                parents[pid] = [m.group(2).decode(), m.group(1).decode(), s[2], s[3]]
        for pid, s in live.items():
            ppid, total, _own, _kids, start = s
            ident = (pid, start)
            if ident in helpers:
                entry = helpers[ident]
                entry[5], entry[7] = total, now
                if entry[0] in ("python", "python3", "bash", "env", "?"):
                    entry[0], entry[1] = helper_key(cmdline(pid))
                continue
            if pid in passes and passes[pid][6] == start:
                passes[pid][3], passes[pid][5] = total, now
                continue
            raw = cmdline(pid)
            m = PASS_RE.search(raw + b"\0")
            if m:
                kind = parents[ppid][0] if ppid in parents else "orphan"
                passes[pid] = [m.group(1).decode(), kind, total, total, now, now, start]
                continue
            if WRAP_RE.search(raw + b"\0"):
                # A helper behind its deadline wrapper; the wrapper waits for
                # it, so the wrapper's total is the helper's.
                owner = passes.get(ppid)
                kind = ("pass/" + owner[1]) if owner else "pass/?"
                key, root = helper_key(raw)
                helpers[ident] = [key, root, project_of(raw), kind, total, total, now, now]
                continue
            if ppid in parents and pid not in parents \
                    and parents[ppid][0] != "status_server":
                key, root = helper_key(raw)
                helpers[ident] = [key, root, project_of(raw) if b".aitask-scripts/" in raw
                                  else parents[ppid][1], parents[ppid][0],
                                  total, total, now, now]

    t0 = time.time()
    while time.time() - t0 < duration:
        scan(time.time())
        time.sleep(0.1)
    elapsed = time.time() - t0

    counts = collections.Counter(p[0] for p in parents.values())
    print(f"window {elapsed:.0f}s; parents: {dict(counts)}")
    own = collections.Counter()
    reaped = collections.Counter()
    for pid, (kind, _proj, own0, kids0) in parents.items():
        s = stat(pid)
        if s:
            own[kind] += (s[2] - own0) / HZ
            reaped[kind] += (s[3] - kids0) / HZ
    for kind in sorted(own):
        print(f"own CPU {kind}: {own[kind] / elapsed:.2f} cores total, "
              f"{own[kind] / elapsed / max(1, counts[kind]) * 100:.1f}% each")

    print(f"\npasses: {len(passes)}")
    agg = collections.defaultdict(lambda: [0, 0.0])
    for proj, kind, first, last, *_ in passes.values():
        a = agg[(proj, kind)]
        a[0] += 1
        a[1] += (last - first) / HZ
    print(f'{"cores":>6} {"runs":>5} {"cpu-s/run":>9}  project  started by')
    for (proj, kind), (n, cpu) in sorted(agg.items(), key=lambda x: -x[1][1]):
        print(f"{cpu / elapsed:6.2f} {n:5d} {cpu / n:9.2f}  {proj}  {kind}")
    pass_total = sum(a[1] for a in agg.values())

    rows = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for key, root, proj, kind, first, last, s0, s1 in helpers.values():
        a = rows[(key, root, proj, kind)]
        a[0] += 1
        a[1] += (last - first) / HZ
        a[2] += s1 - s0
        a[3] = max(a[3], s1 - s0)
    direct = sum(a[1] for k, a in rows.items()
                 if not k[3].startswith("pass/") and is_maint(k[0]))
    print(f"\nhelpers: {len(helpers)} launches; maintenance helpers that are "
          f"direct children of monitors "
          f"{direct / elapsed:.2f} cores; inside passes "
          f"{sum(a[1] for k, a in rows.items() if k[3].startswith('pass/')) / elapsed:.2f} cores")
    print(f'{"cores":>6} {"runs":>5} {"cpu-s/run":>9} {"wall/run":>8} {"maxwall":>7}  '
          f"command  root  project  parent")
    for k, a in sorted(rows.items(), key=lambda x: -x[1][1])[:50]:
        print(f"{a[1] / elapsed:6.2f} {a[0]:5d} {a[1] / a[0]:9.2f} {a[2] / a[0]:8.1f} "
              f"{a[3]:7.1f}  {k[0]}  {k[1]}  {k[2]}  {k[3]}")

    by_kind = collections.Counter()
    for k, a in rows.items():
        if not k[3].startswith("pass/"):
            by_kind[k[3]] += a[1]      # every child, maintenance or not
    for (_proj, kind), (_n, cpu) in agg.items():
        by_kind[kind] += cpu
    print("\ncross-check (cpu-s in window): attributed to children vs the parents' "
          "own cutime+cstime growth")
    for kind in sorted(set(by_kind) | set(reaped)):
        print(f"  {kind:16s} attributed {by_kind[kind]:9.1f}   parents reaped {reaped[kind]:9.1f}")
    total = direct + pass_total
    print(f"\nmaintenance total: {total / elapsed:.2f} cores "
          f"({direct / elapsed:.2f} direct + {pass_total / elapsed:.2f} in passes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
