"""Tests for aidocs/benchmarks/monitor_cpu/overlap_load.py: what makes a load
measurement invalid, and how its time limit is judged. No tmux and no real scan;
the measurement itself is run by hand.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import json
import random
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "aidocs" / "benchmarks" / "monitor_cpu"))

import overlap_load as ol  # noqa: E402

ROOT = "/r"


def expected(age=0.0) -> dict:
    return {ROOT: ol.co.wire_entry(time.time() - age, ol.EXPECTED)}


class SubscriberTests(unittest.TestCase):
    """One real subscriber process body against a scripted server."""

    def measure(self, *script, overlaps="on", first=None) -> dict:
        """The result of a short measurement. ``script`` is sent once it runs:
        maps to send, or seconds to wait."""
        first = expected() if first is None else first

        async def main():
            async def serve(reader, writer):
                await reader.readline()
                await reader.readline()

                def send(kind, value):
                    writer.write(json.dumps({"type": kind, "overlaps": value},
                                            separators=(",", ":")).encode() + b"\n")
                send("snapshot", first)
                await asyncio.sleep(0.3)
                for step in script:
                    if isinstance(step, dict):
                        send("delta", step)
                    else:
                        await asyncio.sleep(step)
                await asyncio.sleep(30)

            server = await asyncio.start_unix_server(serve, path)
            try:
                await asyncio.to_thread(ol.subscribe, argparse.Namespace(
                    socket=path, subs=2, overlaps=overlaps, root=ROOT, seconds=1.2, out=out))
            finally:
                server.close()

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ol, "WARMUP", 0.1):
            path, out = f"{tmp}/s", f"{tmp}/out"
            asyncio.run(main())
            return json.loads(Path(out).read_text())

    def test_right_maps_are_valid(self):
        got = self.measure(expected(), 0.1, expected())
        self.assertEqual((got["invalid"], got["counters"]["maps"]), ([], 4))

    def test_a_wrong_map_that_is_corrected_30_ms_later(self):
        some = expected()
        some[ROOT]["tasks"].pop(ol.TASKS[0])
        for wrong in ({}, some, expected(age=31),
                      {**expected(), "/other": expected()[ROOT]},
                      {**expected(), "/other": {"generated": time.time(), "tasks": {}}}):
            with self.subTest(wrong=len(str(wrong))):
                got = self.measure(wrong, 0.03, expected())
                self.assertEqual(got["counters"]["maps"], 4)
                self.assertEqual(len(got["invalid"]), 2, got["invalid"])   # both subscribers
                self.assertTrue(all(p.startswith("received ") for p in got["invalid"]))

    def test_a_map_nobody_asked_for(self):
        self.assertEqual(self.measure({}, overlaps="off", first={})["invalid"], [])
        got = self.measure(expected(), 0.03, {}, overlaps="off", first={})
        self.assertEqual(len(got["invalid"]), 2)


class SummaryTests(unittest.TestCase):
    """What the recorded calls of an arm say about it."""

    def invalid(self, name, **calls) -> list:
        now = 1000.0
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / f"{name}.clients.json").write_text(json.dumps(
                {"start": now, "end": now + 100, "invalid": [], "counters": {}}))
            (base / f"{name}.server.json").write_text(json.dumps({
                "calls": {k: [[now + 50, 0.1, note] for note in v] for k, v in calls.items()},
                "samples": [[now + i, 1.0 + i, 1.0 + i, 5e7] for i in range(1, 9)]}))
            return ol.summarize(base, name, 0)["invalid"]

    def test_a_held_scan_lock_is_ordinary_only_without_a_server(self):
        held = {"parse": ["ok", "expired:snapshot_expired"], "scan": ["ok"]}
        self.assertEqual(self.invalid("fallback", **held), [])
        self.assertEqual(self.invalid("s1_on_r1", **held), ["parse expired:snapshot_expired"])

    def test_every_other_failure_counts_in_both(self):
        for name in ("fallback", "s1_on_r1"):
            for note in ("expired:refresh_timeout", "expired:refresh_failed", "degraded:x",
                         "malformed:bad_pair_line", "wrong results"):
                with self.subTest(name=name, note=note):
                    self.assertEqual(self.invalid(name, parse=["ok", note]), [f"parse {note}"])
            self.assertEqual(self.invalid(name, scan=["ok", "refresh_timeout"]),
                             ["scan refresh_timeout"])

    def test_a_parse_is_checked_against_the_fixture(self):
        record = ol.Record()
        lines = [f"TASK:{t}|overlap|IMPLEMENT|declared|live|-|-" for t in ol.TASKS]
        pairs = [f"PAIR:{a}|{b}|approved|shared/{a}.py" for a, b in ol.PAIRS]
        end = [f"SCAN:ok|{time.time():.3f}|-"]
        import file_claims
        with mock.patch.multiple(ol.co, parse=ol.co.parse, lookup_checkout=None,
                                 scan_checkout=None), \
                mock.patch.object(file_claims, "_refresh", None):
            record.wrap_scans()
            ol.co.parse(lines + pairs + end)
            ol.co.parse(lines + pairs[1:] + end)
            ol.co.parse(["SCAN:expired|-|snapshot_expired"])
        record._stop.set()
        self.assertEqual([note for _, _, note in record.calls["parse"]],
                         ["ok", "wrong results", "expired:snapshot_expired"])


class LimitTests(unittest.TestCase):
    def test_only_an_interval_on_one_side_of_the_limit_decides(self):
        for low, high, verdict in ((-5, 9.9, "met"), (-5, 10, "met"), (-5, 10.1, "UNRESOLVED"),
                                   (9, 30, "UNRESOLVED"), (10.1, 30, "MISSED")):
            self.assertEqual(ol.judge(low, high, 200), verdict, (low, high))
            self.assertEqual(ol.judge(low, high, 199), "UNRESOLVED")

    def ticks(self, higher, seed):
        rng = random.Random(seed)
        return [[1000.0 + i, 100 + rng.expovariate(1 / 8) + higher] for i in range(1500)]

    def test_the_interval_covers_a_known_difference(self):
        for higher, verdict in ((0, "met"), (30, "MISSED")):
            with self.subTest(higher=higher):
                value, low, high = ol.p95_difference(self.ticks(0, 1), self.ticks(higher, 2))
                self.assertTrue(low <= higher <= high and low <= value <= high, (low, value, high))
                self.assertEqual(ol.judge(low, high, 1500), verdict)

    def report(self, **over):
        """The report on groups whose refresh times differ by ``higher`` ms."""
        def rows(kind, higher, seed):
            on = kind.endswith("on")
            return [{"name": kind, "invalid": [], "ticks": self.ticks(higher, seed),
                     "gaps": [16.0], "scans": 11 if on else 0, "parses": 11 if on else 0,
                     "lookups": 1 if on else 0, "cpu_own": 1.0, "cpu_children": 1.0,
                     "rss_mb": 50.0}]
        groups = {"s1_off": rows("s1_off", 0, 1), "s1_on": rows("s1_on", over["higher"], 2)}
        groups["s1_on"][0]["invalid"] = over.get("invalid", [])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = ol.report(groups, [1])
        return status, out.getvalue()

    def test_the_report(self):
        for higher, status, last in ((0, 0, "LIMITS:met"), (10, 1, "LIMITS:UNRESOLVED"),
                                     (30, 1, "LIMITS:MISSED")):
            with self.subTest(higher=higher):
                got = self.report(higher=higher)
                self.assertEqual(got[0], status)
                self.assertIn(last, got[1])
        status, text = self.report(higher=0, invalid=["received 0 results"])
        self.assertEqual((status, text.splitlines()[0]), (1, "INVALID:"))
        self.assertNotIn("LIMITS:", text)


if __name__ == "__main__":
    unittest.main()
