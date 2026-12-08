"""A subscribed minimonitor's per-tick shadow lookup, served from the stream (t2449).

Before t2449 every minimonitor tick ran `list-panes -a` to find the followed
agent's shadow, even with no shadow anywhere. A subscribed minimonitor now reads
the status stream's verdict instead (`MonitorClient.published_shadow`), and only
a PROVEN answer is used. Four layers, each with the failure it guards:

1. **Producer** (`TmuxMonitor`) — shadow-binding evidence is taken from the
   listing BEFORE classification: a shadow whose capture fails, and a frozen
   stand-in with a retained marker, are still bound; malformed markers never
   reach the wire; a rejected row (a tab in a window name) makes the pass
   incomplete; evidence follows the capture generation.
2. **Protocol / server** — the optional `discovery.shadow_evidence` member
   round-trips, older frames still validate, a malformed binding would fail
   the frame (so producer normalization is load-bearing) and a normalized
   malformed marker does not.
3. **Client verdict** (`published_shadow`) on a real `StreamState`: unserved,
   incomplete (no evidence, rejected row, unlisted session, cold-start capture
   failure, moved shadow, duplicate with the newest failing, frozen stand-in),
   absent (proven), present (newest); computed once per applied generation.
4. **Minimonitor** — the tick lookup's routing and fork counts, and every way
   stream evidence could leak into a review loop armed mid-tick: the service
   skip, the freshness discard, pair-keyed read recency, the arm-time
   measurement and its lifecycle check, and the missing-snapshot path.

Mock-based (fake tmux seams, no live server). Run:
  python3 tests/test_minimonitor_tick_shadow_lookup.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from monitor import minimonitor_app as mm  # noqa: E402
from monitor import monitor_core as mc  # noqa: E402
from monitor import status_protocol as sp  # noqa: E402
from monitor import status_server as ss  # noqa: E402
from monitor.status_client import ClientMode, MonitorClient  # noqa: E402
from monitor.monitor_core import (  # noqa: E402
    PaneCategory, PaneSnapshot, ShadowEvidence, TmuxMonitor, TmuxPaneInfo,
)
import review_loop_log_isolation as _rll_isolation  # noqa: E402
import test_minimonitor_concern_action as ca  # noqa: E402
import test_monitor_status_server as fx  # noqa: E402

_restore_events = None


def setUpModule():
    global _restore_events
    _restore_events = _rll_isolation.isolate_event_store(mm.review_loop_log)[1]


def tearDownModule():
    if _restore_events is not None:
        _restore_events()


# ---------------------------------------------------------------------------
# Layer 1 — producer
# ---------------------------------------------------------------------------

def lp_row(pane_id: str, *, window: str = "agent-pick-1", marker: str = "",
           frozen: str = "", pid: str = "4242", scratch: str = "") -> str:
    """One 17-field `_LIST_PANES_FORMAT` record."""
    return "\t".join([
        "1", window, "0", pane_id, pid, "node", "80", "24",
        marker, "0", "", frozen, "", "", "0", scratch, "",
    ])


def _monitor() -> TmuxMonitor:
    mon = TmuxMonitor(session="s", all_sessions=False)
    return mon


class ProducerEvidenceTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(mc, "_is_companion_process", lambda pid: False)
        p.start()
        self.addCleanup(p.stop)

    def parse(self, rows: list[str]):
        ev = ShadowEvidence()
        panes, shadows = _monitor()._parse_list_panes(
            "".join(r + "\n" for r in rows), "s", ev)
        return panes, shadows, ev

    def test_markers_are_collected_before_classification(self):
        panes, shadows, ev = self.parse([
            lp_row("%1"),
            lp_row("%5", marker="%1"),                       # shadow
            lp_row("%7", marker="%1", frozen="rec-7"),       # frozen stand-in
            lp_row("%8", marker="  %2 "),                    # padded
        ])
        self.assertEqual(ev.bindings, {"%5": "%1", "%7": "%1", "%8": "%2"})
        self.assertTrue(ev.complete)
        self.assertEqual([p.pane_id for p in shadows], ["%5", "%8"])
        self.assertEqual(shadows[1].shadow_target, "%2", "normalized target")
        self.assertIn("%7", [p.pane_id for p in panes],
                      "frozen-first: the stand-in stays an agent card")

    def test_malformed_markers_are_dropped_everywhere(self):
        for bad in ("foo", "%", "%x", "%1 %2", "1"):
            with self.subTest(marker=bad):
                panes, shadows, ev = self.parse([lp_row("%9", marker=bad)])
                self.assertEqual(ev.bindings, {})
                self.assertEqual(shadows, [], "would key a record by a bad id")
                self.assertEqual(panes, [], "was a hidden helper; stays hidden")
                self.assertTrue(ev.complete)

    def test_marker_padding_is_str_strip_everywhere(self):
        """The parse and the direct matcher strip a marker with str.strip(),
        Unicode spaces included — the action-time lookups (`e`/`E` duplicate
        guard, `c`, `L`) depend on it. A zero-width space is not whitespace."""
        for raw, want in (("  %1 ", "%1"), ("\u00a0%1", "%1"), ("%1\u202f", "%1"),
                          ("\u2003%1\u3000", "%1"), ("\x85%1", "%1"),
                          ("\u200b%1", None), ("%1\u00ad", None)):
            with self.subTest(raw=raw):
                self.assertEqual(mc.normalize_shadow_target(raw), want)
                if raw.splitlines() != [raw]:
                    # NEL (\x85) ends a line for str.splitlines(): a listing
                    # cannot carry it, and both parsers split that row alike.
                    continue
                listing = f"%5\t{raw}\tclaude\t42\n"
                self.assertEqual(mc.match_shadow_pane(listing, "%1"),
                                 "%5" if want else None, "matcher parity")
                _, _, ev = self.parse([lp_row("%5", marker=raw)])
                self.assertEqual(ev.bindings, {"%5": want} if want else {})

    def test_the_guard_pads_with_exactly_what_str_strip_removes(self):
        """The stamp guard's extra alternatives plus POSIX [[:space:]]'s
        portable six are str.isspace() — pinned, so a Python whitespace change
        cannot silently leave a binding the guard skips."""
        portable = set(" \t\n\v\f\r")
        python_ws = {chr(c) for c in range(0x110000) if chr(c).isspace()}
        self.assertEqual(set(mc._EXTRA_MARKER_WHITESPACE) | portable, python_ws)
        self.assertEqual(len(set(mc._EXTRA_MARKER_WHITESPACE)),
                         len(mc._EXTRA_MARKER_WHITESPACE), "no duplicates")
        self.assertFalse(set(mc._EXTRA_MARKER_WHITESPACE) & portable)
        cond = mc.shadow_binding_condition("%1")
        # The pattern holds non-Latin-1 text, so the wire encoding is UTF-8
        # on every locale (encode_tmux_wire falls back for the whole argument).
        with self.assertRaises(UnicodeEncodeError):
            cond.encode("latin-1")

    def test_a_rejected_row_makes_the_pass_incomplete(self):
        tab_name = lp_row("%5", window="agent\twith-tab", marker="%1")
        _, shadows, ev = self.parse([lp_row("%1"), tab_name])
        self.assertFalse(ev.complete)
        self.assertNotIn("%5", ev.bindings, "the row's marker is unknown")
        self.assertEqual(shadows, [])
        # ...while the direct lookup's listing (no window name) still finds it.
        self.assertEqual(mc.match_shadow_pane("%5\t%1\tclaude\t42\n", "%1"), "%5")

    def test_an_unparsable_number_makes_the_pass_incomplete(self):
        _, _, ev = self.parse([lp_row("%1", pid="x")])
        self.assertFalse(ev.complete)

    def test_blank_lines_keep_the_pass_complete(self):
        ev = ShadowEvidence()
        _monitor()._parse_list_panes("\n" + lp_row("%1") + "\n\n", "s", ev)
        self.assertTrue(ev.complete)

    def test_discovery_reports_evidence_through_the_sink(self):
        mon = _monitor()
        out = lp_row("%1") + "\n" + lp_row("%5", marker="%1") + "\n"

        async def tmux(args, timeout=5.0):
            return 0, out
        mon._tmux_async = tmux
        sink: list = []
        asyncio.run(mon.discover_panes_with_shadows_async(enum_sink=sink))
        self.assertEqual(sink[0], frozenset({"s"}))
        self.assertIsInstance(sink[1], ShadowEvidence)
        self.assertEqual(sink[1].scanned, {"s"})
        self.assertEqual(sink[1].bindings, {"%5": "%1"})

    def test_a_failed_session_is_scanned_but_not_enumerated(self):
        mon = _monitor()

        async def tmux(args, timeout=5.0):
            return 1, ""
        mon._tmux_async = tmux
        sink: list = []
        asyncio.run(mon.discover_panes_with_shadows_async(enum_sink=sink))
        self.assertEqual(sink[0], frozenset())
        self.assertEqual(sink[1].scanned, {"s"})

    def test_evidence_follows_the_winning_generation(self):
        mon = _monitor()
        old, new = ShadowEvidence(), ShadowEvidence()
        old.scanned.add("s"); old.bindings["%5"] = "%1"
        new.scanned.add("s")
        mon._record_discovery_facts(5, [], [], frozenset({"s"}), old)
        mon._record_discovery_facts(6, [], [], frozenset({"s"}), new)
        mon._publish_discovery_facts(5)          # superseded: pruned
        self.assertIsNone(mon.last_shadow_evidence())
        mon._publish_discovery_facts(6)
        self.assertEqual(mon.last_shadow_evidence(),
                         {"scanned": ["s"], "complete": True, "bindings": {}})

    def test_a_stub_discovery_publishes_no_evidence(self):
        mon = _monitor()
        mon._record_discovery_facts(1, [], [], frozenset({"s"}), None)
        mon._publish_discovery_facts(1)
        self.assertIsNone(mon.last_shadow_evidence())

    def test_a_shadow_whose_capture_fails_is_still_bound(self):
        """Bindings come from discovery, never from captures (cold start)."""
        mon = _monitor()
        out = lp_row("%1") + "\n" + lp_row("%5", marker="%1") + "\n"

        async def tmux(args, timeout=5.0):
            if args[0] == "list-panes":
                return 0, out
            return -1, ""                         # every capture fails
        mon._tmux_async = tmux
        gen, _ = asyncio.run(mon.capture_all_classified_async())
        mon.commit_snapshots(gen, [])
        self.assertEqual(mon.shadow_snapshots(), {})
        self.assertEqual(mon.last_shadow_evidence()["bindings"], {"%5": "%1"})


# ---------------------------------------------------------------------------
# Layer 2 — protocol and server
# ---------------------------------------------------------------------------

EVIDENCE = {"scanned": ["s"], "complete": True, "bindings": {"%5": "%1"}}


def _round_trip(frame: sp.StreamFrame) -> sp.StreamState:
    enc = sp.StreamEncoder()
    enc.update(frame, ts=1.0)
    line = sp.encode(enc.snapshot(), direction=sp.SERVER)
    state = sp.StreamState()
    state.apply(sp.decode(line, direction=sp.SERVER))
    return state


class ProtocolTests(unittest.TestCase):
    def test_evidence_round_trips(self):
        frame = sp.StreamFrame(discovery=sp.discovery_member(["s"], [], {}, EVIDENCE))
        state = _round_trip(frame)
        self.assertEqual(state.discovery["shadow_evidence"], EVIDENCE)

    def test_an_older_discovery_still_validates(self):
        frame = sp.StreamFrame(discovery=sp.discovery_member(["s"], [], {}))
        state = _round_trip(frame)
        self.assertNotIn("shadow_evidence", state.discovery)

    def test_a_malformed_binding_would_fail_the_frame(self):
        """Why the producer normalizes: the schema rejects it outright."""
        bad = dict(EVIDENCE, bindings={"%5": "foo"})
        frame = sp.StreamFrame(discovery=sp.discovery_member(["s"], [], {}, bad))
        with self.assertRaises(sp.ProtocolError):
            sp.StreamEncoder().update(frame, ts=1.0)


class ServerFrameTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.fake = fx.FakeProducer(self.root)
        self.server = ss.StatusServer(
            self.fake, socket_path=self.root / "sock", version=fx.VERSION,
            project_root=self.root, grace=60.0, marks_view=fx.FakeMarks(),
            task_cache=fx.FakeTaskCache(), watchdog_interval=0.02,
            interval_override=1000.0)

    def test_a_malformed_marker_with_a_failed_capture_keeps_frames_flowing(self):
        with patch.object(mc, "_is_companion_process", lambda pid: False):
            ev = ShadowEvidence()
            ev.scanned.add("s")
            _monitor()._parse_list_panes(
                lp_row("%1") + "\n" + lp_row("%9", marker="%x") + "\n", "s", ev)
        self.fake.shadow_evidence = ev.as_member()
        before = self.server._encoder.gen
        self.server._commit()
        self.assertEqual(self.server._encoder.gen, before + 1)
        disc = self.server._encoder.frame().discovery
        self.assertEqual(disc["shadow_evidence"]["bindings"], {})

    def test_a_raw_malformed_binding_would_stall_the_stream(self):
        """Negative control: without producer normalization the commit fails
        and every subscriber stays on the previous generation."""
        self.fake.shadow_evidence = dict(EVIDENCE, bindings={"%9": "%x"})
        before = self.server._encoder.gen
        with self.assertRaises(sp.ProtocolError):
            self.server._commit()
        self.assertEqual(self.server._encoder.gen, before)

    def test_the_frame_carries_the_producer_evidence(self):
        self.fake.shadow_evidence = EVIDENCE
        frame = self.server._build_frame()
        self.assertEqual(frame.discovery["shadow_evidence"], EVIDENCE)


# ---------------------------------------------------------------------------
# Layer 3 — client verdict
# ---------------------------------------------------------------------------

def _shadow_snap(pane_id: str, target: str) -> PaneSnapshot:
    return PaneSnapshot(
        pane=TmuxPaneInfo(
            window_index="1", window_name="agent-pick-1", pane_index="1",
            pane_id=pane_id, pane_pid=4242, current_command="claude",
            width=80, height=24, category=PaneCategory.AGENT,
            session_name="s", shadow_target=target),
        content="x", timestamp=0.0, idle_seconds=1.0, is_idle=False)


def _frame(*, shadows=(), evidence=EVIDENCE, enumerated=("s",)) -> sp.StreamFrame:
    """``shadows``: ``(pane_id, followed)`` pairs that have a capture record."""
    return sp.StreamFrame(
        shadows={t: sp.pane_record(_shadow_snap(p, t)) for p, t in shadows},
        discovery=sp.discovery_member(list(enumerated), [], {}, evidence))


class _Local:
    """The local TmuxMonitor slot; never reached while serving."""
    def __getattr__(self, name):
        raise AssertionError(f"local {name} reached while serving")


def served_client(frame: sp.StreamFrame | None) -> MonitorClient:
    client = MonitorClient(_Local(), kind="minimonitor")
    if frame is None:
        return client                                   # CONNECTING: unserved
    enc = sp.StreamEncoder()
    enc.update(frame, ts=1.0)
    client._state = sp.StreamState()
    client._state.apply(enc.snapshot())
    client._mode = ClientMode.SERVER
    client._encoder_for_tests = enc
    return client


def apply_delta(client: MonitorClient, frame: sp.StreamFrame) -> None:
    client._state.apply(client._encoder_for_tests.update(frame, ts=2.0))
    client._invalidate()


def bound(*pairs: tuple[str, str]) -> dict:
    return {"scanned": ["s", "t"], "complete": True, "bindings": dict(pairs)}


class PublishedShadowVerdictTests(unittest.TestCase):
    def verdict(self, frame, followed="%1"):
        return served_client(frame).published_shadow(followed)

    def test_unserved(self):
        self.assertEqual(served_client(None).published_shadow("%1"), ("unserved", None))

    def test_present(self):
        verdict, snap = self.verdict(_frame(shadows=[("%5", "%1")]))
        self.assertEqual(verdict, "present")
        self.assertEqual(snap.pane.pane_id, "%5")

    def test_absent_is_proven(self):
        frame = _frame(evidence=bound(), enumerated=("s", "t"))
        self.assertEqual(self.verdict(frame), ("absent", None))

    def test_an_older_server_is_incomplete(self):
        self.assertEqual(self.verdict(_frame(evidence=None))[0], "incomplete")

    def test_a_rejected_row_is_incomplete(self):
        ev = dict(bound(), complete=False)
        frame = _frame(evidence=ev, enumerated=("s", "t"))
        self.assertEqual(self.verdict(frame)[0], "incomplete")

    def test_a_scanned_session_that_did_not_list_is_incomplete(self):
        frame = _frame(evidence=bound(), enumerated=("s",))   # "t" missing
        self.assertEqual(self.verdict(frame)[0], "incomplete")

    def test_cold_start_capture_failure_is_incomplete(self):
        """Bound, never captured, no prior memory: never read as absent."""
        frame = _frame(evidence=bound(("%5", "%1")), enumerated=("s", "t"))
        self.assertEqual(self.verdict(frame)[0], "incomplete")

    def test_a_moved_shadow_failing_capture_is_incomplete(self):
        """The shadow sits in another scanned session ("t") and fails there."""
        frame = _frame(evidence=bound(("%5", "%1")), enumerated=("s", "t"))
        self.assertEqual(self.verdict(frame)[0], "incomplete")

    def test_duplicate_with_the_newest_failing_is_incomplete(self):
        frame = _frame(shadows=[("%5", "%1")],
                       evidence=bound(("%5", "%1"), ("%12", "%1")),
                       enumerated=("s", "t"))
        self.assertEqual(self.verdict(frame)[0], "incomplete",
                         "the older duplicate's record must not answer")

    def test_duplicate_both_captured_is_the_newest(self):
        frame = _frame(shadows=[("%12", "%1")],
                       evidence=bound(("%5", "%1"), ("%12", "%1")),
                       enumerated=("s", "t"))
        verdict, snap = self.verdict(frame)
        self.assertEqual((verdict, snap.pane.pane_id), ("present", "%12"))

    def test_a_frozen_standin_with_a_retained_marker_is_incomplete(self):
        """Bound in the listing, but a pane record, not a shadow record."""
        frame = _frame(evidence=bound(("%7", "%1")), enumerated=("s", "t"))
        self.assertEqual(self.verdict(frame)[0], "incomplete")

    def test_another_agents_shadow_does_not_bind_this_one(self):
        frame = _frame(shadows=[("%5", "%2")], evidence=bound(("%5", "%2")),
                       enumerated=("s", "t"))
        self.assertEqual(self.verdict(frame)[0], "absent")

    def test_evidence_is_built_once_per_applied_generation(self):
        client = served_client(_frame(evidence=bound(), enumerated=("s", "t")))
        client.published_shadow("%1")
        first = client._shadow_evidence
        for _ in range(5):
            client.published_shadow("%1")
            client.published_shadow("%2")
        self.assertIs(client._shadow_evidence, first, "rebuilt per call")
        apply_delta(client, _frame(evidence=bound(("%5", "%1")),
                                   enumerated=("s", "t")))
        self.assertEqual(client.published_shadow("%1")[0], "incomplete")
        self.assertIsNot(client._shadow_evidence, first)


# ---------------------------------------------------------------------------
# Layer 4 — the minimonitor tick
# ---------------------------------------------------------------------------

SHADOW_A = "%4"
SHADOW_B = "%5"   # what `_SHADOW_LIST_CLAUDE` binds to %1


class _StreamMon(ca._LoopFakeMon):
    """`_LoopFakeMon` plus the stream verdict. Registered as `MonitorClient`
    in minimonitor_app for the test, so the tick takes the stream route."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.published = ("absent", None)

    def published_shadow(self, followed):
        return self.published


def present(pane_id: str):
    return ("present", SimpleNamespace(pane=SimpleNamespace(
        pane_id=pane_id, current_command="claude", pane_pid=4242)))


async def _until(predicate, what: str, spins: int = 1000) -> None:
    """Yield to the loop until ``predicate()`` holds; fail (never hang) when it
    does not within ``spins`` yields — a code path that never reaches the
    awaited point must fail the test, not stall the run."""
    for _ in range(spins):
        if predicate():
            return
        await asyncio.sleep(0)
    raise AssertionError(f"never reached: {what}")


class _TickCase(unittest.TestCase):
    def setUp(self):
        p = patch.object(mm, "MonitorClient", _StreamMon)
        p.start()
        self.addCleanup(p.stop)
        self.direct: list = []
        orig = mm.find_shadow_pane_info_async

        async def counted(monitor, followed):
            self.direct.append(followed)
            return await orig(monitor, followed)
        p2 = patch.object(mm, "find_shadow_pane_info_async", counted)
        p2.start()
        self.addCleanup(p2.stop)
        self.reads: list = []
        self.read_results: dict = {}
        p3 = patch.object(mm, "compute_shadow_staleness", self._compute)
        p3.start()
        self.addCleanup(p3.stop)

    async def _compute(self, monitor, shadow, followed, eps):
        self.reads.append((shadow, followed))
        result = self.read_results.get(shadow, (None, None))
        if callable(result):
            result = await result()
        return result

    def app(self, **kw):
        app, mon, snap = ca._loop_app(self, **kw)
        stream = _StreamMon(async_list=mon._async_list,
                            raw_tail=ca._rlfx.CLAUDE_AT_REST_RAW)
        app._monitor = stream
        app._shadow_read_recency = mm._UNKNOWN_RECENCY
        app._loop_stale_false_pair = None
        app._shadow_freshness_tick = 0
        return app, stream, snap


class TickLookupRoutingTests(_TickCase):
    def lookup(self, app, snap):
        return asyncio.run(app._tick_shadow_lookup(snap))

    def test_present_is_served_from_the_stream(self):
        app, mon, snap = self.app()
        mon.published = present(SHADOW_B)
        self.assertEqual(self.lookup(app, snap),
                         (True, SHADOW_B, "claude", 4242, "stream"))
        self.assertEqual(self.direct, [])

    def test_absent_is_served_from_the_stream(self):
        app, mon, snap = self.app()
        self.assertEqual(self.lookup(app, snap), (True, None, "", 0, "stream"))
        self.assertEqual(self.direct, [])

    def test_unproven_answers_ask_tmux(self):
        for verdict in ("incomplete", "unserved"):
            with self.subTest(verdict=verdict):
                self.direct.clear()
                app, mon, snap = self.app()
                mon.published = (verdict, None)
                result = self.lookup(app, snap)
                self.assertEqual(result[1], SHADOW_B)
                self.assertEqual(result[4], "direct")
                self.assertEqual(self.direct, ["%1"])

    def test_an_armed_loop_always_asks_tmux(self):
        app, mon, snap = self.app()
        app._review_loop.arm(pending_work=False)
        mon.published = present(SHADOW_A)
        self.assertEqual(self.lookup(app, snap)[1:], (SHADOW_B, "claude", 4242, "direct"))

    def test_a_local_monitor_always_asks_tmux(self):
        app, mon, snap = ca._loop_app(self)               # not a MonitorClient
        self.assertEqual(self.lookup(app, snap)[4], "direct")
        self.assertEqual(self.direct, ["%1"])

    def test_quiet_ticks_cost_no_lookup_fork(self):
        """A genuinely empty quiet tick: absent, N ticks, zero direct lookups —
        whatever unrelated captures failed (the verdict never reads them)."""
        app, mon, snap = self.app()
        for _ in range(6):
            app._loop_last_service_at = None
            asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(self.direct, [])

    def test_a_failing_bound_shadow_costs_one_lookup_per_tick(self):
        app, mon, snap = self.app()
        mon.published = ("incomplete", None)
        for _ in range(4):
            asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(self.direct), 4)


class ArmingAcrossTheTickTests(_TickCase):
    """Stream evidence never reaches a loop armed while the tick was in flight."""

    def test_arming_during_the_capture_skips_the_service(self):
        """...and the next (direct) tick still classifies the work."""
        app, mon, snap0 = self.app(awaiting=False)
        mon.published = present(SHADOW_B)
        # The followed agent produced new output; this tick captured it.
        snap1 = ca._snap("%1", content="new agent output", awaiting_input=False)
        app._find_own_agent_snapshot = lambda: snap1
        serviced: list = []
        real_service = app._service_review_loop

        async def spy(*a, **kw):
            serviced.append(a)
            return await real_service(*a, **kw)
        app._service_review_loop = spy

        async def arm_during_capture(*a, **kw):
            # `L`, with the baseline seeded from the arm-time snapshot (older).
            app._review_loop.arm(pending_work=False)
            app._loop_baseline = (snap0.content, snap0.awaiting_input_kind,
                                  "%1", None, (100, 30))
            app._loop_last_service_at = None
            return ca._ROUND1_BLOCK
        ca._stub_capture(self, arm_during_capture)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(serviced, [], "stream evidence reached an armed loop")
        self.assertEqual(app._loop_baseline[0], snap0.content)
        self.assertIsNone(app._loop_last_service_at)

        ca._stub_capture(self, ca._async_return(ca._ROUND1_BLOCK))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(serviced), 1)
        self.assertEqual(self.direct, ["%1"], "the armed tick asks tmux")
        self.assertTrue(app._review_loop.work_seen,
                        "the first work after arming was lost")

    def test_a_freshness_read_finishing_after_arming_is_discarded(self):
        app, mon, snap = self.app()
        mon.published = present(SHADOW_A)
        gate: dict = {}

        async def held():
            await gate["event"].wait()
            return (False, 50.0)
        self.read_results[SHADOW_A] = held
        self.read_results[SHADOW_B] = (True, 60.0)

        async def main():
            gate["event"] = asyncio.Event()
            task = asyncio.create_task(app._maybe_offer_concerns())
            await _until(lambda: self.reads, "the stream tick's freshness read")
            # `L` arms against B while A's read is in flight.
            app._review_loop.arm(pending_work=False)
            app._loop_stale_false_pending = False
            app._loop_stale_false_pair = None
            gate["event"].set()
            await task
        asyncio.run(main())
        self.assertFalse(app._loop_stale_false_pending, "A's False latched")
        self.assertEqual(app._shadow_read_recency, mm._UNKNOWN_RECENCY)
        self.assertEqual(app._shadow_freshness_tick, 0)
        # Next tick: armed, so direct (B), and it reads B's freshness even
        # though plain parity (tick 2) would have skipped it.
        app._loop_last_service_at = None
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(self.reads[-1], (SHADOW_B, "%1"))

    def test_a_verdict_stored_for_another_shadow_does_not_seed_the_arm(self):
        for a_stale in (True, False):
            with self.subTest(stored_for_A=a_stale):
                self.reads.clear()
                app, mon, snap = self.app()
                mon.published = present(SHADOW_A)
                self.read_results[SHADOW_A] = (a_stale, 10.0)
                asyncio.run(app._maybe_offer_concerns())
                self.assertEqual(app._shadow_read_recency.shadow, SHADOW_A)
                self.read_results[SHADOW_B] = (False, 20.0)
                asyncio.run(app.action_toggle_review_loop())   # resolves B
                self.assertTrue(app._review_loop.armed)
                self.assertFalse(app._review_loop.work_seen,
                                 "A's verdict seeded B's pending work")
                self.assertEqual(self.reads[-1], (SHADOW_B, "%1"),
                                 "arm must measure the pair it resolved")

    def test_control_a_verdict_for_the_same_pair_seeds_the_arm(self):
        app, mon, snap = self.app()
        mon.published = present(SHADOW_B)
        self.read_results[SHADOW_B] = (True, 10.0)
        asyncio.run(app._maybe_offer_concerns())
        reads = len(self.reads)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.work_seen)
        self.assertEqual(len(self.reads), reads, "a known pair is not re-read")

    def test_pending_work_measured_at_arm_is_delivered_without_new_output(self):
        app, mon, snap = self.app()
        app._shadow_read_recency = mm.ReadRecency(False, 5.0, "%1", SHADOW_A)
        self.read_results[SHADOW_B] = (True, 100.0)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.work_seen)
        ca._tick(app, 3)                      # the followed content never changes
        self.assertEqual(len(mon.sent), 2, "the waiting output was never reviewed")

    def test_an_overlapping_arm_keeps_the_newer_requests_recency(self):
        app, mon, snap = self.app()
        calls = [0]
        gate: dict = {}

        async def measured():
            calls[0] += 1
            if calls[0] == 1:
                await gate["event"].wait()
                return (False, 1.0)
            return (True, 2.0)
        self.read_results[SHADOW_B] = measured

        async def main():
            gate["event"] = asyncio.Event()
            first = asyncio.create_task(app.action_toggle_review_loop())
            await _until(lambda: calls[0] >= 1, "request 1's arm-time measurement")
            await app.action_toggle_review_loop()          # arms first
            stored = app._shadow_read_recency
            gate["event"].set()
            await first
            return stored
        stored = asyncio.run(main())
        self.assertEqual(stored, mm.ReadRecency(True, 2.0, "%1", SHADOW_B))
        self.assertEqual(app._shadow_read_recency, stored,
                         "the abandoned request overwrote the newer recency")
        self.assertTrue(app._review_loop.armed)
        armed_toasts = [m for m, _ in app.spy_notify if "armed" in m]
        self.assertEqual(len(armed_toasts), 1, app.spy_notify)


class LatchAndMissingSnapshotTests(_TickCase):
    def _armed_against_b(self):
        app, mon, snap = self.app()
        app._review_loop.arm(pending_work=False)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        app._shadow_read_recency = mm.ReadRecency(True, 9.0, "%1", SHADOW_B)
        ticks: list = []
        real_tick = app._review_loop.tick

        def spy(**kw):
            ticks.append(kw)
            return real_tick(**kw)
        app._review_loop.tick = spy
        return app, mon, ticks

    def test_a_latch_for_another_pair_is_dropped_not_replayed(self):
        app, mon, ticks = self._armed_against_b()
        app._loop_stale_false_pending = True
        app._loop_stale_false_pair = ("%1", SHADOW_A)
        ca._tick(app, 1)
        self.assertFalse(app._loop_stale_false_pending)
        self.assertEqual([t["stale"] for t in ticks], [True])

    def test_control_a_latch_for_this_pair_is_replayed(self):
        app, mon, ticks = self._armed_against_b()
        app._loop_stale_false_pending = True
        app._loop_stale_false_pair = ("%1", SHADOW_B)
        ca._tick(app, 1)
        self.assertEqual([t["stale"] for t in ticks], [False, True])

    def test_an_armed_tick_without_a_followed_snapshot_pauses(self):
        app, mon, ticks = self._armed_against_b()
        mon.discovered = {("s", "agent-x")}          # capture failed, agent seen
        app._find_own_agent_snapshot = lambda: None
        ca._tick(app, 1)                              # must not raise
        self.assertTrue(app._review_loop.armed)
        self.assertEqual(ticks[0]["stale"], None)


if __name__ == "__main__":
    unittest.main()
