"""The concern cell's verdicts, derived once in the producer (``TmuxMonitor``).

``PinnedVerdictTests`` holds ``(char, style)`` literals that were recorded from
the minimonitor's own per-row derivation before it moved into the producer. They
are the contract for that move: change one only when the displayed verdict is
meant to change.
"""

from __future__ import annotations

import dataclasses
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
sys.path.insert(0, str(REPO_ROOT / "tests"))
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import test_monitor_shadow_status as tss  # noqa: E402
import test_monitor_status_server as tserver  # noqa: E402
from monitor import monitor_core as mc  # noqa: E402
from monitor import status_protocol as sp  # noqa: E402
from monitor import status_server as ss  # noqa: E402
from monitor.concern_parser import (  # noqa: E402
    TALLY_COUNTED, TALLY_UNREADABLE, ConcernTally,
)
from monitor.monitor_core import TmuxMonitor  # noqa: E402
from monitor.shadow_status import ShadowConcerns, own_loop_owner  # noqa: E402

FRESH, STALE, UNKNOWN = tss._FRESH_CHANGE, tss._STALE_CHANGE, None
AT = tss._AT
LATER = "2026-12-14T10:10:00Z"
TWO = tss._TWO_BLOCKING
CLEAN = tss._concern_block(1, AT)
ONE_LATER = tss._concern_block(3, LATER, "- [high | a] x. Disposition: blocking.")
HEADERLESS = tss._concern_block(
    None, AT, "- [high | a] one. Disposition: blocking.",
    "- [medium | b] two. Disposition: follow-up.")
STREAMING_2 = "\n".join([tss._OPEN, "Round: 2 @ 2026-12-14T10:05:00Z",
                         "- [high | x] a concern still being written"])
MANY = tss._concern_block(
    1, AT, *[f"- [high | r{i}] c{i}. Disposition: blocking." for i in range(12)])

#: name -> [(content, width, last change, shadow pane, expected cell), ...]
SEQUENCES = {
    "fresh_stale_unknown": [
        (TWO, 80, FRESH, "%9", ("2", "")), (TWO, 80, STALE, "%9", ("2", "red")),
        (TWO, 80, UNKNOWN, "%9", ("2", "red")), (TWO, 80, FRESH, "%9", ("2", ""))],
    "first_unknown": [(TWO, 80, UNKNOWN, "%9", ("2", "yellow"))],
    "ten_or_more": [(MANY, 80, FRESH, "%9", ("+", ""))],
    "stale_then_narrow": [
        (TWO, 80, STALE, "%9", ("2", "red")),
        ("lost fences", 20, UNKNOWN, "%9", ("2", "red"))],
    "fresh_then_narrow": [
        (CLEAN, 80, FRESH, "%9", ("0", "")),
        ("lost fences", 20, UNKNOWN, "%9", ("0", "yellow")),
        (CLEAN, 80, FRESH, "%9", ("0", "")),
        (CLEAN, 80, UNKNOWN, "%9", ("0", "yellow"))],
    "replacement": [
        (TWO, 80, STALE, "%9", ("2", "red")), (ONE_LATER, 80, STALE, "%9", ("1", ""))],
    "headerless_keeps": [
        (TWO, 80, STALE, "%9", ("2", "red")),
        (HEADERLESS, 80, UNKNOWN, "%9", ("2", "red")),
        (ONE_LATER, 80, STALE, "%9", ("1", ""))],
    "rebind": [
        (TWO, 80, STALE, "%8", ("2", "red")),
        (TWO, 80, UNKNOWN, "%9", ("2", "yellow"))],
    "evidential_absence": [
        (TWO, 80, STALE, "%9", ("2", "red")),
        ("block scrolled away", 80, STALE, "%9", None),
        ("still nothing", 20, STALE, "%9", None)],
    "newer_streaming_round_narrow": [
        (tss._soft_wrap(CLEAN, 20), 20, FRESH, "%9", ("0", "")),
        (tss._soft_wrap(CLEAN + "\n" + STREAMING_2, 20), 20, FRESH, "%9", None)],
    "untrustworthy_width": [
        (tss._golden("mixed_80_written"), 80, STALE, "%9", ("2", "red")),
        (tss._golden("mixed_30_reflowed"), 29, UNKNOWN, "%9", ("?", "red"))],
    "reflow_keeps_stale": [
        (tss._golden("mixed_80_written"), 80, STALE, "%9", ("2", "red")),
        (tss._golden("mixed_30_reflowed"), 30, UNKNOWN, "%9", ("2", "red"))],
}

#: Golden capture family -> its cell for a (fresh, stale, unknown) last change,
#: the same at every width, written or reflowed. ``clean``, ``followup`` and
#: ``wide`` were reviewed later than STALE's change, so they read as fresh there.
GOLDEN_CELLS = {
    "mixed": (("2", ""), ("2", "red"), ("2", "yellow")),
    "stray": (("?", ""), ("?", "red"), ("?", "yellow")),
    "clean": (("0", ""), ("0", ""), ("0", "yellow")),
    "followup": (("2", ""), ("2", ""), ("2", "yellow")),
    "wide": (("1", ""), ("1", ""), ("1", "yellow")),
}


class _RowTicker:
    """Drives one agent + shadow through the producer, then draws the row."""

    def __init__(self):
        case = tss._ConcernRowHarness()
        case.setUp()
        self._tick = case.tick

    def tick(self, content, width, last_change, pane_id):
        return self._tick(content, width, last_change, pane_id)


class PinnedVerdictTests(unittest.TestCase):
    def test_sequences(self):
        for name, steps in SEQUENCES.items():
            ticker = _RowTicker()
            for i, (content, width, change, pane, want) in enumerate(steps):
                with self.subTest(sequence=name, step=i):
                    self.assertEqual(
                        ticker.tick(content, width, change, pane), want)

    def test_every_golden_capture(self):
        stems = sorted(p.stem for p in tss._WRAP.glob("*.raw"))
        self.assertEqual(len(stems), 50)
        for stem in stems:
            family, width, _kind = stem.split("_")
            for change, want in zip((FRESH, STALE, UNKNOWN), GOLDEN_CELLS[family]):
                with self.subTest(golden=stem, change=change):
                    self.assertEqual(
                        _RowTicker().tick(tss._golden(stem), int(width), change, "%9"),
                        want)


# ---------------------------------------------------------------------------
# The producer over a scripted tmux: real discovery, real commit paths
# ---------------------------------------------------------------------------

def _row(pane_id, session, *, target="", loop="", window="agent-pick-1"):
    parts = ["1", window, "0", pane_id, "999991", "node", "80", "24", target,
             "10", "", "", "", "", "0", "", "", loop]
    assert len(parts) == len(TmuxMonitor._LIST_PANES_FORMAT.split("\t"))
    return "\t".join(parts)


class _Tmux:
    """``rows``: session -> listing rows. ``contents``: pane id -> capture; a
    pane that is absent fails to capture."""

    def __init__(self):
        self.rows: dict = {}
        self.contents: dict = {}
        self.captured: list = []

    async def __call__(self, args, timeout=5.0):
        if args and args[0] == "list-panes":
            target = args[args.index("-t") + 1] if "-t" in args else ""
            for session, rows in self.rows.items():
                if session in target:
                    return 0, "\n".join(rows) + "\n"
        if args and args[0] == "capture-pane":
            pane_id = args[args.index("-t") + 1]
            self.captured.append(pane_id)
            if pane_id in self.contents:
                return 0, self.contents[pane_id]
        return 1, ""


def _monitor(tmux, sessions, **kw):
    mon = TmuxMonitor(session=sessions[0], **kw)
    mon._tmux_async = tmux

    async def _sessions():
        return list(sessions)

    mon._target_sessions_async = _sessions
    return mon


def _row_text(monitor, followed="%1"):
    """The agent's row, drawn by the real minimonitor from ``monitor``'s
    published shadow record."""
    app = tss.MiniMonitorApp(session="s1", project_root=REPO_ROOT)
    app._monitor = monitor
    return app._agent_card_text(tss._snapshot(
        tss._pane(followed, window_name="agent-t42")))


class _Records:
    """A client's view: shadow records that went through the wire."""

    def __init__(self, base, shadows):
        self._base = base
        self._shadows = {k: sp.pane_snapshot(json.loads(json.dumps(r)))
                         for k, r in shadows.items()}

    def __getattr__(self, name):
        return getattr(self._base, name)

    def get_shadow_snapshot(self, followed):
        return self._shadows.get(followed)


class CommitPathTests(unittest.IsolatedAsyncioTestCase):
    """Every commit path that can move one side of the verdict re-judges it."""

    def setUp(self):
        self.tmux = _Tmux()
        self.tmux.rows = {"s1": [_row("%1", "s1"), _row("%9", "s1", target="%1")]}
        self.tmux.contents = {"%1": "agent one\n", "%9": TWO}
        self.mon = _monitor(self.tmux, ["s1"])
        real = mc.read_raw_concerns
        patcher = mock.patch.object(mc, "read_raw_concerns", side_effect=real)
        self.parse = patcher.start()
        self.addCleanup(patcher.stop)
        # The wall clock the producer stamps a change with: the first capture is
        # before the block's review time.
        self.now = FRESH
        clock = mock.patch.object(mc.time, "time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def concerns(self):
        return self.mon.get_shadow_snapshot("%1").shadow_concerns

    async def _agent_only(self, content):
        self.tmux.contents["%1"] = content
        gen, pane, text, result = await self.mon.capture_pane_classified_async("%1")
        self.mon.commit_snapshot(gen, pane, text, result)

    async def test_an_agent_only_refresh_turns_the_block_stale(self):
        await self.mon.capture_all_async()
        self.assertEqual(self.concerns().tally.actionable, 2)
        self.assertIs(self.concerns().stale, False)
        self.now = STALE
        self.parse.reset_mock()
        self.tmux.captured.clear()
        await self._agent_only("agent two\n")
        self.assertIs(self.concerns().stale, True)
        self.assertEqual(self.tmux.captured, ["%1"], "the shadow was captured")
        self.parse.assert_not_called()

    async def test_the_same_holds_when_a_newer_fast_read_was_kept(self):
        await self.mon.capture_all_async()
        gen, classified = await self.mon.capture_all_classified_async()
        await self.mon.refresh_shadow_snapshot("%1")     # newer than the batch
        self.assertIs(self.concerns().stale, False)
        self.now = STALE
        classified = [(p, "agent changed\n" if p.pane_id == "%1" else c, r)
                      for p, c, r in classified]
        next(r for p, _, r in classified
             if p.pane_id == "%1").compare_value = "agent changed\n"
        self.parse.reset_mock()
        self.mon.commit_snapshots(gen, classified)
        self.assertIs(self.concerns().stale, True)
        self.parse.assert_not_called()

    async def test_a_kept_fast_read_still_takes_the_loop_state_of_the_listing(self):
        await self.mon.capture_all_async()
        self.assertEqual(self.mon.get_shadow_snapshot("%1").pane.shadow_loop, "")
        self.tmux.rows["s1"][1] = _row(
            "%9", "s1", target="%1", loop=f"1|fired|%1|{own_loop_owner()}")
        gen, classified = await self.mon.capture_all_classified_async()
        await self.mon.refresh_shadow_snapshot("%1")
        self.mon.commit_snapshots(gen, classified)
        self.assertEqual(self.mon.get_shadow_snapshot("%1").pane.shadow_loop, "fired")

    async def test_a_fast_read_keeps_a_loop_state_that_landed_meanwhile(self):
        await self.mon.capture_all_async()
        inner = self.mon.capture_pane_content_async

        async def capture(pane_id, capture_lines=None, pane=None):
            snap = self.mon._shadow_snapshots["%1"]
            self.mon._shadow_snapshots["%1"] = dataclasses.replace(
                snap, pane=dataclasses.replace(snap.pane, shadow_loop="holding"))
            return await inner(pane_id, capture_lines, pane=pane)

        self.mon.capture_pane_content_async = capture
        await self.mon.refresh_shadow_snapshot("%1")
        self.assertEqual(
            self.mon.get_shadow_snapshot("%1").pane.shadow_loop, "holding")

    async def test_an_older_duplicate_never_speaks_for_the_newest(self):
        """The newest shadow's capture fails: the row says "not known", and its
        next capture brings back the retained stale verdict."""
        self.mon.get_last_change_wall = lambda pane_id: self.change
        owner = own_loop_owner()
        self.tmux.rows["s1"].append(
            _row("%12", "s1", target="%1", loop=f"1|waiting|%1|{owner}"))
        self.tmux.rows["s1"][1] = _row(
            "%9", "s1", target="%1", loop=f"1|fired|%1|{owner}")
        self.tmux.contents.update({"%9": CLEAN, "%12": TWO})
        self.change = STALE
        await self.mon.capture_all_async()
        snap = self.mon.get_shadow_snapshot("%1")
        self.assertEqual((snap.pane.pane_id, snap.pane.shadow_loop,
                          snap.shadow_concerns.stale), ("%12", "waiting", True))

        del self.tmux.contents["%12"]
        await self.mon.capture_all_async()
        snap = self.mon.get_shadow_snapshot("%1")
        self.assertEqual(snap.pane.pane_id, "%9", "precondition: the older one")
        self.assertIsNone(snap.shadow_concerns)
        self.assertIsNone(snap.pane.shadow_loop)
        self.assertIn("◆[/][yellow]?[/][yellow]-[/]", _row_text(self.mon))
        await self.mon.refresh_shadow_snapshot("%1")     # the fast path too
        snap = self.mon.get_shadow_snapshot("%1")
        self.assertIsNone(snap.shadow_concerns)
        self.assertIsNone(snap.pane.shadow_loop)

        self.tmux.contents["%12"] = TWO
        self.change = UNKNOWN
        await self.mon.capture_all_async()
        snap = self.mon.get_shadow_snapshot("%1")
        self.assertEqual((snap.pane.pane_id, snap.shadow_concerns.tally.actionable,
                          snap.shadow_concerns.stale), ("%12", 2, True))

    async def test_a_failed_parse_is_no_verdict(self):
        self.parse.side_effect = RuntimeError("boom")
        await self.mon.capture_all_async()
        self.assertIsNone(self.concerns())
        self.assertIn("◆[/][yellow]?[/]", _row_text(self.mon))


class ServedVerdictTests(tserver.ServerCase):
    """The status server's records, over the same scripted tmux."""

    def make_monitor(self, root: Path):
        self.tmux = _Tmux()
        self.tmux.rows = {
            "s1": [_row("%1", "s1"), _row("%9", "s1", target="%1")],
            "s2": [_row("%2", "s2"), _row("%8", "s2", target="%2")]}
        self.tmux.contents = {"%1": "a\n", "%2": "b\n", "%9": TWO, "%8": TWO}
        self.roots = {}
        for session, seconds in (("s1", 10), ("s2", 1)):
            meta = root / session / "aitasks" / "metadata"
            meta.mkdir(parents=True)
            (meta / "project_config.yaml").write_text(
                f"tmux:\n  monitor:\n    refresh_seconds: {seconds}\n")
            self.roots[session] = root / session
        mon = _monitor(self.tmux, ["s1", "s2"])
        mon.tmux_run_subprocess_async = self.tmux
        self.change = STALE
        mon.get_last_change_wall = lambda pane_id: self.change

        async def mapping():
            return dict(self.roots)

        mon.get_session_to_project_mapping_async = mapping
        return mon

    async def _refresh(self, client, state):
        await client.send({"type": "refresh", "id": "r"})
        while (message := await client.recv())["type"] == "delta":
            state.apply(message)

    async def test_one_parse_per_shadow_and_one_verdict_for_every_client(self):
        with mock.patch.object(mc, "read_raw_concerns",
                               side_effect=mc.read_raw_concerns) as parse:
            first, state, _ = await self.subscribed()
            self.assertEqual(parse.call_count, 2)      # two shadows
            self.change = UNKNOWN                      # the stale verdict stands
            second, _, _ = await self.subscribed()
            third, _, late = await self.subscribed()
            parse.reset_mock()
            await self._refresh(first, state)
            self.assertEqual(parse.call_count, 2, "a parse per subscriber")
        self.assertEqual(
            late["shadows"]["%1"]["shadow_concerns"],
            {"state": "counted", "actionable": 2, "blocking": 1, "stale": True})
        self.assertNotIn("shadow_concerns", late["panes"]["%1"])
        self.assertNotIn("shadow_loop", late["panes"]["%1"]["pane"])

    async def test_each_project_uses_its_own_tolerance(self):
        """The agents changed 5 s after the block: within a 10 s project's
        detection lag, beyond a 1 s project's."""
        self.change = tss._AT_EPOCH + 5.0
        _, _, snapshot = await self.subscribed()
        stale = {k: r["shadow_concerns"]["stale"]
                 for k, r in snapshot["shadows"].items()}
        self.assertEqual(stale, {"%1": False, "%2": True})
        configs = [self.server._configs.get(r) for r in self.roots.values()]
        self.assertEqual(ss.tick_interval(configs), 1.0, "scheduling is unchanged")

    async def test_the_in_process_producer_draws_the_same_row(self):
        owner = own_loop_owner()
        self.tmux.rows["s1"][1] = _row(
            "%9", "s1", target="%1", loop=f"1|holding|%1|{owner}")
        for change in (tss._AT_EPOCH + 5.0, STALE, FRESH):
            with self.subTest(change=change):
                self.change = change
                local = _monitor(self.tmux, ["s1"], refresh_seconds=10)
                local.get_last_change_wall = lambda pane_id: self.change
                await local.capture_all_async()
                client, state, _ = await self.subscribed()
                await self._refresh(client, state)
                served = _Records(local, state.shadow_records())
                row = _row_text(local)
                self.assertIn("∞[yellow]![/]", row)
                self.assertEqual(_row_text(served), row)


class WireTests(unittest.TestCase):
    def _record(self, concerns, loop):
        pane = dataclasses.replace(
            tss._pane("%9", shadow_target="%1"), shadow_loop=loop)
        return sp.pane_record(dataclasses.replace(
            tss._snapshot(pane), shadow_concerns=concerns))

    def test_round_trip(self):
        for concerns in (
                None, ShadowConcerns(None, None),
                ShadowConcerns(ConcernTally(TALLY_UNREADABLE), None),
                ShadowConcerns(ConcernTally(TALLY_COUNTED, 0, 0), False),
                ShadowConcerns(ConcernTally(TALLY_COUNTED, 3, 1), True)):
            for loop in (None, "", "waiting"):
                with self.subTest(concerns=concerns, loop=loop):
                    snap = sp.pane_snapshot(json.loads(json.dumps(
                        self._record(concerns, loop))))
                    self.assertEqual(snap.shadow_concerns, concerns)
                    self.assertEqual(snap.pane.shadow_loop, loop)

    def test_missing_members_read_as_not_known(self):
        rec = self._record(ShadowConcerns(None, None), "")
        del rec["shadow_concerns"], rec["pane"]["shadow_loop"]
        snap = sp.pane_snapshot(rec)
        self.assertIsNone(snap.shadow_concerns)
        self.assertIsNone(snap.pane.shadow_loop)

    def test_an_unknown_state_reads_as_unreadable(self):
        rec = self._record(ShadowConcerns(None, None), "")
        rec["shadow_concerns"]["state"] = "something_new"
        self.assertEqual(sp.pane_snapshot(rec).shadow_concerns.tally.state,
                         TALLY_UNREADABLE)


if __name__ == "__main__":
    unittest.main(verbosity=1)
