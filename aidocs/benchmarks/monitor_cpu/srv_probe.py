#!/usr/bin/env python3
"""Run the scratch project's status server with counters / ablations (t2437).

``mm_probe.py`` points ``status_server.SERVER_SCRIPT`` here, so the server a
client auto-starts is this wrapper; it receives the real ``serve …`` argv and
inherits the client's environment (MM_PROBE_PROJ, MM_PROBE_OUT,
MM_PROBE_COUNTERS, MM_ABL). Nothing under ``.aitask-scripts/`` is edited.

Server-side switches:
  a8 = no worst-case snapshot build + encode per commit.
  r1 = no shared-option reads per tick and no ``options`` member (t2522): the
       matched pre-t2522 producer, so its client polls on its timer.
"""
from __future__ import annotations

import atexit
import json
import os
import sys
import time
from pathlib import Path


def die(msg: str) -> None:
    sys.stderr.write(f"srv_probe: {msg}\n")
    sys.exit(3)


def main() -> int:
    proj = os.environ.get("MM_PROBE_PROJ") or die("MM_PROBE_PROJ is not set")
    scripts = Path(proj) / ".aitask-scripts"
    sys.path[:0] = [str(scripts), str(scripts / "lib")]
    from monitor import status_protocol as sp
    from monitor import status_server as ss
    if Path(ss.__file__).resolve().parent != (scripts / "monitor").resolve():
        die(f"imported {ss.__file__}, not the scratch project's server")
    for owner, name in ((ss.StatusServer, "_tick_locked"), (ss.StatusServer, "_commit"),
                        (ss.StatusServer, "_read_server_options"),
                        (ss.StatusServer, "_build_frame"), (ss, "_WORST_CASE_REPLY_ID"),
                        (sp.StreamEncoder, "snapshot"), (sp.StreamEncoder, "update"),
                        (sp, "encode"), (sp, "filter_message"), (ss._Connection, "enqueue"),
                        (ss._Connection, "send")):
        if not hasattr(owner, name):
            die(f"patch site missing: {getattr(owner, '__name__', owner)}.{name}")
    counters = os.environ.get("MM_PROBE_COUNTERS", "0") == "1"
    abl = {a for a in os.environ.get("MM_ABL", "").split(",") if a}
    out_dir = os.environ.get("MM_PROBE_OUT")
    WC = ss._WORST_CASE_REPLY_ID
    T: dict[str, list] = {}
    N: dict[str, float] = {}
    state = {"flush": time.monotonic()}

    def bump(k, by=1):
        N[k] = N.get(k, 0) + by

    def flush(final=False):
        if not (counters and out_dir):
            return
        t = os.times()
        with open(os.path.join(out_dir, f"server_{os.getpid()}.jsonl"), "a") as fh:
            fh.write(json.dumps({"t": time.time(), "pid": os.getpid(), "final": final,
                                 "proc_cpu_s": t.user + t.system,
                                 "timers": {k: [v[0], round(v[1], 5), round(v[2], 5)] for k, v in T.items()},
                                 "counts": N}) + "\n")
        state["flush"] = time.monotonic()

    def timed(owner, name, label, is_async=False):
        orig = getattr(owner, name)
        slot = T.setdefault(label, [0, 0.0, 0.0])
        if is_async:
            async def w(*a, **k):
                w0, c0 = time.perf_counter(), time.thread_time()
                try:
                    return await orig(*a, **k)
                finally:
                    slot[0] += 1; slot[1] += time.perf_counter() - w0; slot[2] += time.thread_time() - c0
        else:
            def w(*a, **k):
                w0, c0 = time.perf_counter(), time.thread_time()
                try:
                    return orig(*a, **k)
                finally:
                    slot[0] += 1; slot[1] += time.perf_counter() - w0; slot[2] += time.thread_time() - c0
        setattr(owner, name, w)

    # worst-case snapshot: built by encoder.snapshot(id=WC), then encoded
    orig_snapshot = sp.StreamEncoder.snapshot
    orig_encode = sp.encode
    wc = T.setdefault("worst_case_snapshot", [0, 0.0, 0.0])

    def snapshot(self, *a, **k):
        if k.get("id") == WC:
            if "a8" in abl:
                bump("a8_skipped")
                return {"type": "snapshot", "id": WC, "_probe_skip": True}
            if counters:
                c0, w0 = time.thread_time(), time.perf_counter()
                try:
                    return orig_snapshot(self, *a, **k)
                finally:
                    wc[1] += time.perf_counter() - w0; wc[2] += time.thread_time() - c0
        return orig_snapshot(self, *a, **k)

    def encode(msg, **k):
        if msg.get("id") == WC and msg.get("type") == "snapshot":
            if msg.get("_probe_skip"):
                return b""
            if counters:
                c0, w0 = time.thread_time(), time.perf_counter()
                try:
                    raw = orig_encode(msg, **k)
                    bump("worst_case_snapshot_bytes", len(raw))
                    return raw
                finally:
                    wc[0] += 1; wc[1] += time.perf_counter() - w0; wc[2] += time.thread_time() - c0
        if not counters:
            return orig_encode(msg, **k)
        c0 = time.thread_time()
        raw = orig_encode(msg, **k)
        kind = msg.get("type", "?")
        bump(f"encode_{kind}_n"); bump(f"encode_{kind}_bytes", len(raw))
        bump(f"encode_{kind}_cpu_s", time.thread_time() - c0)
        return raw

    sp.StreamEncoder.snapshot = snapshot
    sp.encode = encode

    if "r1" in abl:
        async def no_reads(self):
            bump("r1_reads_skipped")
            return (None, None)
        ss.StatusServer._read_server_options = no_reads

    if counters:
        timed(ss.StatusServer, "_tick_locked", "_tick_locked", True)
        timed(ss.StatusServer, "_build_frame", "_build_frame")
        timed(ss.StatusServer, "_read_server_options", "_read_server_options", True)
        timed(sp.StreamEncoder, "update", "encoder.update")
        timed(sp, "filter_message", "filter_message")
        orig_commit = ss.StatusServer._commit
        slot = T.setdefault("_commit", [0, 0.0, 0.0])

        def commit(self, *a, **k):
            w0, c0 = time.perf_counter(), time.thread_time()
            try:
                return orig_commit(self, *a, **k)
            finally:
                slot[0] += 1; slot[1] += time.perf_counter() - w0; slot[2] += time.thread_time() - c0
                N["subscribers"] = sum(1 for c in self._connections if c.subscribed)
                N["full_view_subscribers"] = sum(1 for c in self._connections
                                                 if c.subscribed and c.full_view())
                if time.monotonic() - state["flush"] >= 10.0:
                    flush()
        ss.StatusServer._commit = commit
        orig_enqueue = ss._Connection.enqueue

        def enqueue(self, raw):
            bump("enqueued_msgs"); bump("enqueued_bytes", len(raw))
            return orig_enqueue(self, raw)
        ss._Connection.enqueue = enqueue
        atexit.register(lambda: flush(final=True))
    return ss.main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
