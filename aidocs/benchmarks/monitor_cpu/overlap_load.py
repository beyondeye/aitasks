#!/usr/bin/env python3
"""Load of the shared status server's file-overlap job, on ISOLATED tmux servers.

    overlap_load.py run --base B [--seconds 900] [--subs 1,30,90] [--repeat 4]
                        [--panes quiet]

Runs these arms side by side, each with a tmux server, a scratch project and a
home of its own, and prints the table of ``results_overlaps.md``:

  s<N>_off / s<N>_on   a real ``StatusServer`` with a real ``TmuxMonitor`` in a
                       process of its own, N subscribers in another, overlaps
                       off or on;
  fallback             90 ``OverlapService`` instances in one process and no
                       server: what 90 clients do when none covers them.

Each server arm runs ``--repeat`` times, and its refreshes are pooled. The limit for
the 95th percentile of the refresh time is judged on a 95 % interval, not on the
measured difference: met when the whole interval is within the limit, MISSED when
all of it is above, UNRESOLVED otherwise (run longer, or on a quieter host), and
UNRESOLVED with fewer than 200 refreshes on a side.

The internal verbs ``arm``, ``serve``, ``subscribe`` and ``services`` are the
parts of an arm. ``serve`` wraps the tick, scan, parse and lookup calls to count
and time them; nothing under ``.aitask-scripts/`` is changed.

THE FIXTURE is the same for every arm. ``bench.build_template`` has neither a
lock branch nor declarations, so every scan of it reads ``SCAN:degraded`` and
proves nothing. ``prepare`` adds an empty ``aitask-locks`` branch and 20
``Implementing`` tasks in ten pairs, each pair sharing one approved path.

AN ARM COUNTS ONLY IF the measurement started with ``SCAN:ok`` and the 20
expected results at every subscriber, and nothing in it was anything else: every
scan, every map at the moment it arrived, and what each subscriber held once a
second. The fallback's services may find the scan lock held, and nothing more.

Isolation is ``bench.py``'s: every tmux call goes through its ``Tmux`` guard,
which refuses a socket name that is not ``ait_t2437_*``, and every process gets
the scratch ``HOME``, ``XDG_*`` and ``TMPDIR`` of ``bench.pins``. The code under
test is this checkout's working tree.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SCRIPTS = REPO / ".aitask-scripts"
for _p in (HERE, SCRIPTS / "lib", SCRIPTS):
    sys.path.insert(0, str(_p))

import bench  # noqa: E402
import claims_overlap as co  # noqa: E402

VERSION = "overlap-load"
PAIRS = [(str(500 + 2 * i), str(501 + 2 * i)) for i in range(10)]
TASKS = [t for pair in PAIRS for t in pair]
EXPECTED = {a: co.Overlap("low", b, 0) for p in PAIRS for a, b in (p, p[::-1])}
FALLBACK_SERVICES = 90
READY_CAP = 60.0
#: Seconds from the start of an arm's clients to its measurement. A server's first
#: refreshes (up to 26 s in) are several times slower than later ones, with and
#: without overlaps.
WARMUP = 30.0
#: How much higher the 95th percentile of the refresh time may be with overlaps on.
P95_LIMIT = 10.0
#: With fewer refreshes on either side the interval means nothing: the 95th
#: percentile would rest on a handful of values.
MIN_REFRESHES = 200
BLOCK = 15.0


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


# --- the fixture ---------------------------------------------------------------


def prepare(template: Path) -> None:
    bench.build_template(template, max_agents=5)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "b", "GIT_AUTHOR_EMAIL": "b@example.invalid",
           "GIT_COMMITTER_NAME": "b", "GIT_COMMITTER_EMAIL": "b@example.invalid"}

    def git(*args, **kw) -> str:
        return subprocess.run(["git", "-C", str(template), *args], env=env, check=True,
                              capture_output=True, text=True, **kw).stdout.strip()

    empty = git("mktree", input="")
    git("branch", "aitask-locks", git("commit-tree", empty, "-m", "locks"))
    now = time.strftime("%Y-%m-%d %H:%M")
    for i, pair in enumerate(PAIRS):
        for tid in pair:
            (template / "aitasks" / f"t{tid}_load.md").write_text(
                f"---\npriority: medium\neffort: medium\nissue_type: feature\n"
                f"status: Implementing\nlabels: [bench]\nupdated_at: {now}\n---\n\n# t{tid}\n")
            (template / "aiplans" / f"p{tid}_load.md").write_text(
                f"---\nTask: t{tid}_load.md\n---\n\n# Plan\n\n## Files to change\n\n"
                f"- `shared/pair_{i}.py` (new)\n\n## Steps\n\n1. Edit it.\n")
    git("add", "-A")
    git("commit", "-q", "-m", "overlap fixture")


def declare(project: Path) -> None:
    """Per copy: a claim record names the checkout it was written in."""
    import file_claims
    for tid in TASKS:
        file_claims.declare(str(project), tid, approved=True)
    last = file_claims.scan(str(project))[-1]
    if not last.startswith("SCAN:ok|"):
        raise RuntimeError(f"the fixture's scan is not ok: {last}")


# --- counting --------------------------------------------------------------------


class Record:
    """Timed calls and a 0.5 s sample of this process's CPU and memory. Children
    count once they are reaped, so a scan is charged when it ends."""

    def __init__(self):
        self.calls: dict = {}
        self.samples: list = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()

    def add(self, name, seconds, note="") -> None:
        with self._lock:
            self.calls.setdefault(name, []).append((time.time(), seconds, note))

    def wrap(self, owner, name, label, note=lambda result: "") -> None:
        real = getattr(owner, name)

        def call(*args, **kw):
            t0 = time.perf_counter()
            result = real(*args, **kw)
            self.add(label, time.perf_counter() - t0, note(result))
            return result

        setattr(owner, name, call)

    def wrap_scans(self) -> None:
        def parse_note(scan) -> str:
            if scan.state == "ok" and co.summarize(scan) != EXPECTED:
                return "wrong results"
            return "ok" if scan.state == "ok" else f"{scan.state}:{scan.reason}"

        import file_claims
        self.wrap(co, "lookup_checkout", "lookup")
        self.wrap(co, "scan_checkout", "snapshot")
        self.wrap(co, "parse", "parse", parse_note)
        self.wrap(file_claims, "_refresh", "scan", lambda got: got[1] or "ok")

    def _sample(self) -> None:
        while True:
            t = os.times()
            with open("/proc/self/statm") as fh:
                rss = int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
            self.samples.append((time.time(), t.user + t.system,
                                 t.children_user + t.children_system, rss))
            if self._stop.wait(0.5):
                return

    def write(self, path) -> None:
        self._stop.set()
        self._thread.join()
        Path(path).write_text(json.dumps({"calls": self.calls, "samples": self.samples}))


# --- the parts of an arm -----------------------------------------------------------


def _refuse_unpinned() -> None:
    if not bench.SOCKET_RE.fullmatch(os.environ.get("AITASKS_TMUX_SOCKET", "")):
        raise bench.Refuse("AITASKS_TMUX_SOCKET does not name a scratch tmux server")


def serve(a) -> int:
    _refuse_unpinned()
    from monitor import status_server as ss
    from monitor.monitor_core import TmuxMonitor
    record = Record()
    record.wrap_scans()
    server = ss.StatusServer(
        TmuxMonitor(session="", frozen_sitrep=True), socket_path=a.socket, version=VERSION,
        project_root=os.getcwd(), grace=600.0, expected_tmux_socket=ss.tmux_socket_path(),
        overlap_job=a.overlaps == "on")
    tick = server._tick_locked

    async def timed_tick():
        t0 = time.perf_counter()
        gen = await tick()
        record.add("tick", time.perf_counter() - t0, "ok" if gen is not None else "failed")
        return gen

    server._tick_locked = timed_tick
    asyncio.run(ss._serve_main(server))
    record.write(a.out)
    return 0


def wrong_map(overlaps: dict, root: str) -> str:
    """Empty when ``overlaps`` holds the fixture's project with exactly its 20
    results, all current, and no other project."""
    if others := sorted(set(overlaps) - {root}):
        return f"{len(others)} project(s) that are not the fixture's"
    now, entry = time.time(), overlaps.get(root)
    if entry is None:
        return "no results"
    got = {t: co.from_wire(entry, t, now) for t in entry["tasks"]}
    return "" if got == EXPECTED else f"{len(got)} results, age {now - entry['generated']:.0f} s"


class Subscriber:
    """One full-view subscriber. It counts every byte, and decodes only lines that
    carry overlaps, so that 90 of them stay cheap. Every map is judged when it
    arrives: one that the next map corrects at once is an error all the same."""

    def __init__(self, root: str, on: bool):
        self.root, self.on = root, on
        self.received = 0
        self.snapshot = False
        self.member = 0       # bytes of the overlaps member in deltas
        self.maps = 0
        self.overlaps = None
        self.wrong = []       # what was wrong with the maps since the last look

    async def run(self, a) -> None:
        from monitor import status_protocol as sp
        reader, writer = await asyncio.open_unix_connection(
            a.socket, limit=sp.MAX_SERVER_LINE_BYTES)
        hello = {"type": "hello", "proto": sp.PROTO, "version": VERSION,
                 "client": {"kind": "bench"}}
        subscribe = {"type": "subscribe", "overlaps": a.overlaps == "on"}
        for msg in (hello, subscribe):
            writer.write(sp.encode(msg, direction=sp.CLIENT))
        while line := await reader.readline():
            self.received += len(line)
            is_snapshot = b'"type":"snapshot"' in line
            self.snapshot = self.snapshot or is_snapshot
            if is_snapshot or b'"overlaps":' in line:
                msg = json.loads(line)
                if is_snapshot or "overlaps" in msg:
                    self.overlaps = msg.get("overlaps")   # absent in a snapshot: none
                    if bad := self.problem():
                        self.wrong.append(f"received {bad}")
                if "overlaps" in msg:
                    self.maps += 1
                    self.member += len(',"overlaps":') + len(
                        json.dumps(msg["overlaps"], separators=(",", ":")))
        raise RuntimeError("the server closed the connection")

    def problems(self) -> list:
        """What is wrong now, and with every map since the last call."""
        found, self.wrong = self.wrong, []
        return found + [p for p in [self.problem()] if p]

    def problem(self) -> str:
        """Empty when this subscriber holds what it must."""
        if not self.on:
            return "" if self.snapshot and not self.overlaps else "no snapshot, or overlaps"
        return wrong_map(self.overlaps or {}, self.root)


async def _measure(a, problems, counters) -> dict:
    """Wait until nothing is wrong, then watch for ``a.seconds``."""
    deadline = time.monotonic() + READY_CAP
    await asyncio.sleep(WARMUP)
    while bad := problems():
        if time.monotonic() > deadline:
            return {"invalid": [f"never ready: {bad[0]}"]}
        await asyncio.sleep(0.2)
    before, start = counters(), time.time()
    invalid = []
    while time.time() - start < a.seconds:
        await asyncio.sleep(1.0)
        invalid += problems()
    invalid += problems()
    after, end = counters(), time.time()
    return {"start": start, "end": end, "invalid": invalid,
            "counters": {k: after[k] - before[k] for k in after}}


def subscribe(a) -> int:
    async def main():
        subs = [Subscriber(a.root, a.overlaps == "on") for _ in range(a.subs)]
        tasks = [asyncio.create_task(s.run(a)) for s in subs]

        def problems():
            for t in tasks:
                if t.done():
                    t.result()
            return [p for s in subs for p in s.problems()]

        def counters():
            return {"bytes": sum(s.received for s in subs), "member": sum(s.member for s in subs),
                    "maps": sum(s.maps for s in subs)}

        result = await _measure(a, problems, counters)
        for t in tasks:
            t.cancel()
        return result

    Path(a.out).write_text(json.dumps(asyncio.run(main())))
    return 0


def services(a) -> int:
    record = Record()
    record.wrap_scans()

    async def main():
        group = [co.OverlapService(refresh_age=lambda: random.uniform(15.0, 25.0), log=log)
                 for _ in range(FALLBACK_SERVICES)]

        async def drive(service):
            while True:
                service.set_roots([a.root])
                service.tick()
                await asyncio.sleep(1.0)

        def problems():
            return [p for s in group if (p := wrong_map(s.results(), a.root))]

        # All at the same moment: the worst case, without the 5-10 s spread.
        tasks = [asyncio.create_task(drive(s)) for s in group]
        started = time.time()
        result = await _measure(a, problems, dict)
        result["started"] = started
        for t in tasks:
            t.cancel()
        await asyncio.gather(*(s.close() for s in group))
        return result

    result = asyncio.run(main())
    record.write(a.record)
    Path(a.out).write_text(json.dumps(result))
    return 0


# --- one arm -------------------------------------------------------------------------


def arm(a) -> int:
    base = Path(a.base).resolve()
    socket = f"ait_t2437_{os.getpid()}_{a.name}"
    home, tmp = base / a.name / "home", base / a.name / "tmp"
    run = Path(f"/run/user/{os.getuid()}/ait_ovl_{os.getpid()}")   # short: socket paths
    project = base / a.name / "proj"
    for d in (home / ".config", home / ".cache", tmp):
        d.mkdir(parents=True)
    run.mkdir(mode=0o700)
    shutil.copytree(base / "template", project, symlinks=True)
    declare(project)
    pinned = bench.pins(socket, home, run, tmp, project)
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")} | pinned
    out = {k: base / f"{a.name}.{k}.json" for k in ("server", "clients")}
    tm = bench.Tmux(socket, env)
    me = [sys.executable, str(Path(__file__).resolve())]
    server, tmux_path = None, ""
    try:
        if a.name == "fallback":
            subprocess.run([*me, "services", "--root", str(project), "--seconds", str(a.seconds),
                            "--record", str(out["server"]), "--out", str(out["clients"])],
                           env=env, cwd=project, check=True)
            return 0
        agent = (f"{bench.env_prefix(pinned, {})} "
                 f"{shlex.quote(str(HERE / 'fakeagent.sh'))} {a.panes}")
        for i, tid in enumerate(TASKS):
            where = (["new-session", "-d", "-s", bench.SESSION, "-x", "200", "-y", "50"]
                     if i == 0 else ["new-window", "-d", "-t", f"{bench.SESSION}:"])
            tm.run(*where, "-c", str(project), "-n", f"agent-pick-{tid}", agent)
        tm.run("set-option", "-g", "automatic-rename", "off")
        tmux_path = tm.run("display-message", "-p", "#{socket_path}").strip()
        time.sleep(1.5)
        sock = str(run / "s.sock")
        server = subprocess.Popen([*me, "serve", "--socket", sock, "--overlaps", a.overlaps,
                                   "--out", str(out["server"])], env=env, cwd=project,
                                  stderr=(base / f"{a.name}.log").open("w"))
        deadline = time.monotonic() + 20
        while not os.path.exists(sock):
            if server.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"the server did not start: see {base}/{a.name}.log")
            time.sleep(0.05)
        subprocess.run([*me, "subscribe", "--socket", sock, "--subs", str(a.subs), "--overlaps",
                        a.overlaps, "--root", os.path.realpath(project), "--seconds",
                        str(a.seconds), "--out", str(out["clients"])], env=env, check=True)
        server.send_signal(signal.SIGTERM)
        server.wait(timeout=15)
        return 0
    finally:
        if server is not None and server.poll() is None:
            server.kill()
            server.wait()
        if tm.has_server():
            tm.kill_server()
        if os.path.basename(tmux_path) == socket:     # tmux leaves the file behind
            Path(tmux_path).unlink(missing_ok=True)
        shutil.rmtree(run, ignore_errors=True)
        shutil.rmtree(base / a.name, ignore_errors=True)


# --- the whole run ---------------------------------------------------------------------


def percentile(values, q) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def p95_difference(off: list, on: list) -> tuple:
    """``(difference, low, high)`` in ms: how much higher the 95th percentile of
    ``on`` is, with a 95 % interval. Both are ``[time, ms]`` lists of arms that ran
    side by side. The interval comes from redrawing whole 15 s blocks of the run,
    each with the refreshes of both sides, because a busy moment of the host slows
    every arm at once."""
    start = min(t for t, _ in off + on)
    blocks: dict = {}
    for side, ticks in enumerate((off, on)):
        for t, ms in ticks:
            blocks.setdefault(int((t - start) // BLOCK), ([], []))[side].append(ms)
    blocks, rng, drawn = list(blocks.values()), random.Random(1), []
    for _ in range(2000):
        pick = rng.choices(blocks, k=len(blocks))
        a, b = ([ms for block in pick for ms in block[side]] for side in (0, 1))
        if a and b:
            drawn.append(percentile(b, 0.95) - percentile(a, 0.95))
    return (percentile([ms for _, ms in on], 0.95) - percentile([ms for _, ms in off], 0.95),
            percentile(drawn, 0.025), percentile(drawn, 0.975))


def judge(low: float, high: float, refreshes: int) -> str:
    """The refresh limit against that interval. An interval that contains the
    limit settles nothing, whatever the difference itself is."""
    if refreshes < MIN_REFRESHES:
        return "UNRESOLVED"
    return "met" if high <= P95_LIMIT else "MISSED" if low > P95_LIMIT else "UNRESOLVED"


def summarize(base: Path, name: str, subs: int) -> dict:
    """One arm."""
    clients = json.loads((base / f"{name}.clients.json").read_text())
    rec = json.loads((base / f"{name}.server.json").read_text())
    row = {"name": name, "invalid": list(clients["invalid"])}
    if "start" not in clients:
        return row
    start, end = clients["start"], clients["end"]
    span = end - start

    def calls(label):
        return [c for c in rec["calls"].get(label, ()) if start <= c[0] <= end]

    # Many services share one scan lock, so finding it held is ordinary there.
    allowed = {"ok", "expired:snapshot_expired"} if name == "fallback" else {"ok"}
    row["invalid"] += sorted({f"parse {n}" for _, _, n in calls("parse")} - {
        f"parse {n}" for n in allowed})
    for label in ("scan", "tick"):
        row["invalid"] += sorted({f"{label} {n}" for _, _, n in calls(label) if n != "ok"})
    scans = calls("scan")
    window = [x for x in rec["samples"] if start <= x[0] <= end]
    t = window[-1][0] - window[0][0]
    row.update(
        ticks=[[t, s * 1000] for t, s, _ in calls("tick")], scans=len(scans),
        gaps=[y[0] - x[0] for x, y in zip(scans, scans[1:])], parses=len(calls("parse")),
        lookups=len(rec["calls"].get("lookup", ())),
        cpu_own=100 * (window[-1][1] - window[0][1]) / t,
        cpu_children=100 * (window[-1][2] - window[0][2]) / t, rss_mb=window[-1][3] / 1e6)
    counters = clients.get("counters") or {}
    if subs and counters:
        row.update(bytes_s=counters["bytes"] / subs / span, member_s=counters["member"] / subs / span)
    return row


def run(a) -> int:
    base = Path(a.base).resolve()
    if base.exists() and any(base.iterdir()):
        raise bench.Refuse(f"{base} is not empty")
    base.mkdir(parents=True, exist_ok=True)
    prepare(base / "template")
    counts = [int(n) for n in a.subs.split(",")]
    arms = [(f"s{n}_{state}", r, n, state) for r in range(1, a.repeat + 1)
            for n in counts for state in ("off", "on")] + [("fallback", 0, 0, "on")]
    head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True).stdout.strip()

    def load() -> str:
        return "/".join(Path("/proc/loadavg").read_text().split()[:3])

    before, procs = load(), []
    for kind, r, n, state in arms:
        name = f"{kind}_r{r}" if r else kind
        procs.append((kind, name, n, subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "arm", "--base", str(base),
             "--name", name, "--subs", str(n), "--overlaps", state,
             "--seconds", str(a.seconds), "--panes", a.panes])))
    groups: dict = {}
    for kind, name, n, proc in procs:
        row = ({"name": name, "invalid": ["the arm failed"]} if proc.wait() != 0
               else summarize(base, name, n))
        groups.setdefault(kind, []).append(row)
    shutil.rmtree(base / "template", ignore_errors=True)
    (base / "summary.json").write_text(json.dumps(groups, indent=1))
    print(f"HEAD {head} + working tree, {a.repeat} x {a.seconds:.0f} s per server arm, {a.panes} "
          f"panes, {len(arms)} arms side by side, load before {before}, after {load()}\n")
    return report(groups, counts)


def report(groups: dict, counts: list) -> int:
    problems = [f"{r['name']}: {r['invalid'][0]} ({len(r['invalid'])})"
                for rows in groups.values() for r in rows if r["invalid"]]
    if problems:
        print("INVALID:\n- " + "\n- ".join(problems))
        return 1

    def pooled(kind, key) -> list:
        return [x for r in groups[kind] for x in r[key]]

    def ms(ticks) -> list:
        return [value for _, value in ticks]

    def spread(values, form="{:.0f}") -> str:
        lo, hi = form.format(min(values)), form.format(max(values))
        return lo if lo == hi else f"{lo} to {hi}"

    def each(kind, key, form="{:.0f}") -> str:
        values = [r[key] for r in groups[kind] if key in r]
        return spread(values, form) if values else "-"

    print("| Arm | Refreshes | p50 / p95 / max ms, pooled | p95 of the single runs | Scans per run "
          "| Seconds between scans | Parses per run | Lookups per run "
          "| CPU own + children, % of a core | RSS MB | Bytes/s per subscriber "
          "| of it overlaps |\n" + "|---" * 12 + "|")
    for kind, rows in groups.items():
        ticks, gaps = ms(pooled(kind, "ticks")), pooled(kind, "gaps")
        times = "-" if not ticks else (f"{statistics.median(ticks):.1f} / "
                                       f"{percentile(ticks, 0.95):.1f} / {max(ticks):.1f}")
        singles = "-" if not ticks else spread([percentile(ms(r["ticks"]), 0.95) for r in rows],
                                               "{:.1f}")
        print(f"| {kind} | {len(ticks) or '-'} | {times} | {singles} | {each(kind, 'scans')} | "
              f"{spread(gaps, '{:.1f}') if gaps else '-'} | {each(kind, 'parses')} | "
              f"{each(kind, 'lookups')} | {each(kind, 'cpu_own', '{:.1f}')} + "
              f"{each(kind, 'cpu_children', '{:.1f}')} | {each(kind, 'rss_mb')} | "
              f"{each(kind, 'bytes_s')} | {each(kind, 'member_s')} |")
    print("\n| Subscribers | Median, on minus off | p95, on minus off | 95 % interval "
          f"| Limit, {P95_LIMIT:.0f} ms |\n|---|---|---|---|---|")
    unresolved = []

    def compare(label, off, on) -> str:
        median = statistics.median(ms(on)) - statistics.median(ms(off))
        higher, low, high = p95_difference(off, on)
        verdict = judge(low, high, min(len(off), len(on)))
        print(f"| {label} | {median:+.1f} ms | {higher:+.1f} ms | {low:+.1f} to {high:+.1f} ms "
              f"| {verdict} |")
        return verdict

    for n in counts:
        off, on = f"s{n}_off", f"s{n}_on"
        verdict = compare(n, pooled(off, "ticks"), pooled(on, "ticks"))
        if verdict == "MISSED":
            problems.append(f"{on}: p95 more than {P95_LIMIT:.0f} ms higher")
        elif verdict == "UNRESOLVED":
            unresolved.append(f"{on}: this run cannot tell whether p95 is more than "
                              f"{P95_LIMIT:.0f} ms higher")
        if any(r["scans"] or r["lookups"] for r in groups[off]):
            problems.append(f"{off}: overlap work with overlaps off")
        if any(r["lookups"] != 1 for r in groups[on]):
            problems.append(f"{on}: more than one lookup")
        if not all(14.5 <= g <= 20.5 for g in pooled(on, "gaps")):
            problems.append(f"{on}: {spread(pooled(on, 'gaps'), '{:.1f}')} s between scans")
    for key in ("scans", "parses"):
        values = [r[key] for n in counts for r in groups[f"s{n}_on"]]
        if max(values) - min(values) > 1:
            problems.append(f"{key} depend on the number of subscribers")
    # For information; each count is judged on its own.
    compare("All counts together", *([t for n in counts for t in pooled(f"s{n}_{state}", "ticks")]
                                     for state in ("off", "on")))
    print("\nLIMITS:" + ("MISSED" if problems else "UNRESOLVED" if unresolved else "met"))
    for p in problems + unresolved:
        print(f"- {p}")
    return 1 if problems or unresolved else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    seconds = {"type": float, "default": 900.0}
    for verb, fn, options in (
            ("run", run, {"--base": {"required": True}, "--seconds": seconds,
                          "--subs": {"default": "1,30,90"}, "--panes": {"default": "quiet"},
                          "--repeat": {"type": int, "default": 4}}),
            ("arm", arm, {"--base": {}, "--name": {}, "--subs": {"type": int}, "--overlaps": {},
                          "--seconds": seconds, "--panes": {}}),
            ("serve", serve, {"--socket": {}, "--overlaps": {}, "--out": {}}),
            ("subscribe", subscribe, {"--socket": {}, "--subs": {"type": int}, "--overlaps": {},
                                      "--root": {}, "--seconds": seconds, "--out": {}}),
            ("services", services, {"--root": {}, "--seconds": seconds, "--out": {},
                                    "--record": {}})):
        p = sub.add_parser(verb)
        p.set_defaults(fn=fn)
        for name, kw in options.items():
            p.add_argument(name, **kw)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
