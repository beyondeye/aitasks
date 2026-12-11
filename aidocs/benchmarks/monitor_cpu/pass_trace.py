#!/usr/bin/env python3
"""CPU of each maintenance pass, step by step (t2444).

    python3 aidocs/benchmarks/monitor_cpu/pass_trace.py <seconds>
        [--checkout <dir>] [--tmux-key <key>]

Polls /proc every 0.05 s for the given window. A pass is a process running
`<checkout>/.aitask-scripts/lib/maintenance_pass.py run`, where `<checkout>`
is the checkout this script lives in unless `--checkout` names another (both
are resolved to real paths, so a pass started through a symlink still
matches). `--tmux-key` keeps only passes started with that `--tmux-key`;
without it every key is traced and the output names each pass's key. Every
process whose ancestry reaches a pass is charged to it.

**What a pass is charged.** `cpu` is the pass's lifetime CPU: its own plus
its reaped children's, as the kernel's counters stand at its last sighting.
They count from the process's creation, so CPU used before the first sighting
is included (and, for a launcher that exec'd into the pass, whatever the
launcher used before the exec). `in_window` is the part used between the first
and the last sighting; `seen_after` is how long after its start the pass was
first seen.

A process that has exited but not yet been collected by its parent stays in
/proc as a zombie with its final totals, children it reaped included. So:

* `exit=final` — last seen as a zombie: `cpu` is the final lifetime total;
* `exit=unseen` — vanished between two scans without being seen as a zombie:
  what it reaped after its last sighting is missing, so `cpu` is a **lower
  bound**. `unreaped_at_last_sighting` then gives the last-seen CPU of every
  process under it that had not been collected at that moment, an estimate of
  what is missing (it still misses their CPU after that sighting);
* `exit=running` — present and not a zombie in the window's final scan:
  `cpu` is the lifetime so far.

**What counts as work.** A pass *worked* when at least one recognized
maintenance step was seen under it: a helper run behind its
`maintenance_pass.py deadline` wrapper, or a maintenance script (the purges,
the frozen reconcile, the sitrep harvest and refresh) started directly. Other
children (git, tmux, interpreter probes) are not steps. A pass with no step
seen is reported by observation:

* `no work observed (complete)` — started and ended inside the window. A step
  shorter than the poll interval can still be missed, and a pass that finds
  nothing due writes no record, so /proc cannot *confirm* that no work ran;
* `partial observation` — started before the window opened, or present and
  running in the window's final scan.

For each pass that worked, prints its CPU, exit state, wall time, runner, key
and roots; its steps in start order (each step appears twice, the deadline
wrapper and the helper under it: sum one of them, never both; when the wrapper
was last seen before it reaped the helper, its row is near zero and the helper
row carries the cost); the drift calls, grouped by the refresh root and by the
refresh worker that made them (`item-worker` checks trail items by `art:`
handle, `direction-worker` checks direction trails by file); and the most
frequent nested launches.

**Exec.** A launcher can exec into a pass, and a classified process can exec
into another program; both keep their pid and start time. The command line is
read again for every process younger than 2 s, whenever a process's name
(`comm`) changes, and on every poll for processes already charged to a pass.

A relative script argument is resolved against the process's current
directory (`/proc/<pid>/cwd`); a pass whose directory cannot be read is not
matched.

Limits: a process shorter than the poll interval can be missed, so call
counts and per-step figures are lower bounds; per-step figures are
`in_window` deltas. Read-only. Needs Linux /proc.
"""

from __future__ import annotations

import argparse
import collections
import math
import os
import re
import statistics
import sys
import time

HZ = os.sysconf("SC_CLK_TCK")
POLL = 0.05
YOUNG = 2.0
#: Step names (first word of the helper key) that are maintenance work.
STEP_PREFIXES = ("aitask_agent_marks", "agent_marks", "aitask_agent_sessions",
                 "agent_sessions", "aitask_frozen", "agent_freeze",
                 "aitask_sitrep_harvest", "sitrep_harvest",
                 "aitask_sitrep_refresh", "sitrep_refresh")


def uptime() -> float:
    """Seconds since boot: the clock a process's start time is counted on."""
    with open("/proc/uptime") as fh:
        return float(fh.read().split()[0])


def stat(pid):
    """(ppid, total incl. reaped children, start ticks, state, comm) or None."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            raw = fh.read().decode("latin1")
        comm = raw[raw.index("(") + 1:raw.rindex(")")]
        r = raw[raw.rindex(")") + 2:].split()
        return int(r[1]), sum(int(x) for x in r[11:15]), r[19], r[0], comm
    except (OSError, ValueError, IndexError):
        return None


def cmd(pid) -> bytes:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            return fh.read()
    except OSError:
        return b""


def key(c: bytes) -> tuple:
    """(helper key, root basename) of an argv; a deadline wrapper is keyed by
    the command it runs."""
    a = [x.decode("utf8", "replace") for x in c.split(b"\0") if x]
    if any(x.endswith("maintenance_pass.py") for x in a) and "deadline" in a and "--" in a:
        a = a[a.index("--") + 1:]
    i = next((j for j, x in enumerate(a) if ".aitask-scripts/" in x), None)
    if i is None:
        return (os.path.basename(a[0]) if a else "?"), ""
    rest = a[i + 1:]
    verb = rest[0] if rest and not rest[0].startswith("-") else ""
    root = ""
    if "--root" in rest and rest.index("--root") + 1 < len(rest):
        root = os.path.basename(rest[rest.index("--root") + 1])
    return (os.path.basename(a[i]) + " " + verb).strip(), root


def is_step(k: str) -> bool:
    return k.startswith(STEP_PREFIXES)


def arg_after(argv: list, flag: bytes) -> str:
    return argv[argv.index(flag) + 1].decode("utf8", "replace") \
        if flag in argv and argv.index(flag) + 1 < len(argv) else ""


def default_checkout() -> str:
    return os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "..", "..", ".."))


def pass_matcher(checkout: str):
    """True when an argv runs `<checkout>/.aitask-scripts/lib/maintenance_pass.py run`."""
    script = os.path.realpath(os.path.join(checkout, ".aitask-scripts", "lib",
                                           "maintenance_pass.py"))

    def match(pid: int, c: bytes) -> bool:
        argv = [x for x in c.split(b"\0") if x]
        for j, x in enumerate(argv[:-1]):
            if x.endswith(b"maintenance_pass.py") and argv[j + 1] == b"run":
                try:
                    path = x.decode("utf8", "replace")
                    if not os.path.isabs(path):
                        path = os.path.join(os.readlink(f"/proc/{pid}/cwd"), path)
                    return os.path.realpath(path) == script
                except (OSError, ValueError):
                    return False
        return False
    return match


def trace(duration: float, checkout: str, want_key: str, out=sys.stdout) -> dict:
    is_pass = pass_matcher(checkout)
    up0 = uptime()
    procs: dict = {}   # (pid, start) -> record
    info: dict = {}    # pid -> [ppid, cmdline, start, comm]
    t0 = time.time()
    scan: set = set()  # idents present in the latest scan
    while True:
        now = time.time()
        up_now = uptime()
        live = {}
        for n in os.listdir("/proc"):
            if n.isdigit():
                s = stat(n)
                if s:
                    live[int(n)] = s
        for pid, (ppid, _tot, start, _state, comm) in live.items():
            old = info.get(pid)
            tracked = (pid, start) in procs
            young = up_now - int(start) / HZ < YOUNG
            if old is None or old[2] != start or old[3] != comm or tracked or young:
                info[pid] = [ppid, cmd(pid), start, comm]
            else:
                old[0] = ppid
        for pid, (ppid, total, start, state, _comm) in live.items():
            ident = (pid, start)
            c = info[pid][1]
            rec = procs.get(ident)
            if rec is not None:
                rec["last"], rec["t1"], rec["state"] = total, now, state
                if rec["kind"] == "child" and c and c != rec["cmd"]:
                    rec["cmd"] = c
                    rec["key"], rec["root"] = key(c)
                continue
            if is_pass(pid, c):
                argv = c.split(b"\0")
                tkey = arg_after(argv, b"--tmux-key")
                if want_key and tkey != want_key:
                    continue
                procs[ident] = dict(
                    kind="pass", cmd=c, first=total, last=total, t0=now, t1=now,
                    state=state, ppid=ppid, tmux_key=tkey,
                    started=int(start) / HZ, seen_up=up_now, up0=up0,
                    sweep=b"--sweep-only" in argv,
                    runner=arg_after(argv, b"--runner") or "?",
                    roots=[argv[i + 1].decode().split("/")[-1]
                           for i, x in enumerate(argv[:-1]) if x == b"--root"])
                continue
            chain, p, hops, owner = [], ppid, 0, None
            while p > 1 and hops < 15:
                if p not in info:
                    break
                pi = info[p]
                if (p, pi[2]) in procs and procs[(p, pi[2])]["kind"] == "pass":
                    owner = (p, pi[2])
                    break
                chain.append(pi[1])
                p = pi[0]
                hops += 1
            if owner is None:
                continue
            k, root = key(c)
            refresh, worker = None, ""
            for cc in chain:
                if b"sitrep_refresh.py\0worker" in cc and not worker:
                    worker = "item-worker"
                if b"sitrep_refresh.py\0dworker" in cc and not worker:
                    worker = "direction-worker"
                if b"sitrep_refresh.py\0run" in cc or b"aitask_sitrep_refresh.sh" in cc:
                    refresh = key(cc)[1] or refresh
            procs[ident] = dict(kind="child", cmd=c, pass_=owner, key=k, root=root,
                                refresh=refresh, worker=worker, depth=len(chain),
                                first=total, last=total, t0=now, t1=now, state=state)
        scan = {(pid, s[2]) for pid, s in live.items()}
        if time.time() - t0 >= duration:
            break
        time.sleep(POLL)
    t_end = time.time()
    for ident, rec in procs.items():
        rec["in_final_scan"] = ident in scan
    return report(procs, t0, t_end, out)


def report(procs: dict, t0: float, t_end: float, out) -> dict:
    el = t_end - t0
    ps = {i: d for i, d in procs.items() if d["kind"] == "pass"}
    kids = collections.defaultdict(list)
    for c in procs.values():
        if c["kind"] == "child":
            kids[c["pass_"]].append(c)

    def exit_state(d) -> str:
        if d["state"] == "Z":
            return "final"
        return "running" if d["in_final_scan"] else "unseen"

    def steps(i) -> list:
        return [c for c in kids[i] if c["depth"] <= 1 and is_step(c["key"])]

    worked = [i for i in ps if steps(i)]
    complete, partial = [], []
    for i in ps:
        if i in worked:
            continue
        d = ps[i]
        if d["started"] < d["up0"] - POLL:
            partial.append((i, "started before the window"))
        elif exit_state(d) == "running":
            partial.append((i, "running at window end"))
        else:
            complete.append(i)
    summary = dict(worked=len(worked), no_work_complete=len(complete),
                   partial=len(partial), passes={})
    print(f"window {el:.0f}s; passes {len(ps)}: worked {len(worked)}, "
          f"no work observed (complete) {len(complete)}, partial observation "
          f"{len(partial)}", file=out)
    by_key = collections.Counter((ps[i]["tmux_key"], ps[i]["runner"]) for i in ps)
    for (tkey, runner), n in sorted(by_key.items()):
        print(f"  key {tkey or '-'} runner {runner}: {n} passes", file=out)
    if complete:
        cs = [ps[i]["last"] / HZ for i in complete]
        ws = [ps[i]["t1"] - ps[i]["t0"] for i in complete]
        print(f"  no work observed (complete): cpu sum {sum(cs):.1f}s = "
              f"{sum(cs) / el:.3f} cores; median wall {statistics.median(ws):.1f}s; "
              f"distinct parents {len(set(ps[i]['ppid'] for i in complete))}", file=out)
    for i, why in partial:
        d = ps[i]
        print(f"  partial observation: pid={i[0]} key={d['tmux_key'] or '-'} "
              f"runner={d['runner']} ({why}); children seen: "
              f"{sorted(set(c['key'] for c in kids[i])) or 'none'}", file=out)
    for i in sorted(worked, key=lambda i: ps[i]["t0"]):
        d = ps[i]
        ex = exit_state(d)
        cpu = d["last"] / HZ
        in_window = (d["last"] - d["first"]) / HZ
        seen_after = d["seen_up"] - d["started"]
        # Descendants not yet collected at the pass's last sighting: their CPU
        # reaches the pass only when they are reaped. A collected process is
        # in its parent's total and no longer listed, so this never counts a
        # process twice.
        tail = 0.0 if ex == "final" else sum(
            (c["last"] - c["first"]) / HZ for c in kids[i] if c["t1"] == d["t1"])
        summary["passes"][i] = dict(cpu=cpu, in_window=in_window, exit=ex, unreaped=tail,
                                    steps=[c["key"] for c in steps(i)])
        bound = {"final": "", "running": " (so far)"}.get(
            ex, f" (lower bound; with unreaped: {cpu + tail:.2f}s)")
        print(f"\nPASS pid={i[0]} key={d['tmux_key'] or '-'} +{d['t0'] - t0:.0f}s "
              f"wall={d['t1'] - d['t0']:.1f}s cpu={cpu:.2f}s{bound} exit={ex} "
              f"in_window={in_window:.2f}s seen_after={seen_after:.2f}s "
              f"unreaped_at_last_sighting={tail:.2f}s runner={d['runner']} "
              f"sweep_only={d['sweep']} roots={d['roots']}", file=out)
        for c in sorted([c for c in kids[i] if c["depth"] <= 1], key=lambda c: c["t0"]):
            mark = "" if is_step(c["key"]) else "   (not a step)"
            print(f"    +{c['t0'] - d['t0']:6.1f}s wall={c['t1'] - c['t0']:5.1f}s "
                  f"cpu={(c['last'] - c['first']) / HZ:6.2f}s  {c['key']}  {c['root']}{mark}",
                  file=out)
        g = collections.defaultdict(lambda: [0, 0.0])
        for c in kids[i]:
            if c["key"].startswith(("trail_gather.py drift", "aitask_trail_gather.sh drift")):
                x = g[(c["key"].split()[0], c["refresh"], c["worker"])]
                x[0] += 1
                x[1] += (c["last"] - c["first"]) / HZ
        print("  drift calls (process, refresh root, worker): count, cpu-s", file=out)
        for k2, (n, cpu2) in sorted(g.items(), key=lambda x: str(x[0])):
            print(f"    {k2}: {n}, {cpu2:.2f}", file=out)
        h = collections.defaultdict(lambda: [0, 0.0])
        for c in kids[i]:
            if c["depth"] > 1:
                x = h[c["key"]]
                x[0] += 1
                x[1] += (c["last"] - c["first"]) / HZ
        print("  nested launches (top 12 by count): count, cpu-s", file=out)
        for k2, (n, cpu2) in sorted(h.items(), key=lambda x: -x[1][0])[:12]:
            print(f"    {k2}: {n}, {cpu2:.2f}", file=out)
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="CPU of each maintenance pass (t2444).")
    ap.add_argument("seconds", type=float)
    ap.add_argument("--checkout", default=default_checkout(),
                    help="checkout whose passes to trace (default: this script's)")
    ap.add_argument("--tmux-key", default="", help="trace only passes with this key")
    args = ap.parse_args(argv)
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        ap.error("seconds must be a positive finite number")
    trace(args.seconds, os.path.realpath(args.checkout), args.tmux_key)
    return 0


if __name__ == "__main__":
    sys.exit(main())
