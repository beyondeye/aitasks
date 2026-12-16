"""A subscribed minimonitor reads its shared options only when the stream says so (t2522).

The status server samples both shared server options (the list filter and the
key-hint mode) once per full tick and carries the sample in the stream; the
monitor client exposes it as ``shared_server_option(name) -> (known, raw)``. A
minimonitor then forks a ``show-options`` read only when the sample is unknown or
differs from the value it shows. The sample is a trigger, never adopted: every
adoption still goes through a real read and ``SharedServerOption``'s guards.

Here the client's sample is a stub on the real ``MiniMonitorApp`` host of
``tests/test_minimonitor_filter_and_jump.py``, and the option table counts every
read behind the app's real gateway call (``self._monitor.tmux_run_async``):

* a steady tick with a fresh, equal sample forks no read (with a negative
  control that reads anyway and must fail the same assertion);
* a peer's change in the sample costs one read and is adopted (filter and
  key-hint mode);
* a sample older than our own publish costs a read that never reverts it;
* a failed publish is still reconciled by the mismatch it leaves;
* no sample (fallback, expired, no method) reads every tick, as before;
* before the filter's first read answered, the read is unconditional;
* the stream listener reads at once on a differing sample, and never when no
  sample vouches.

Run: python3 tests/test_minimonitor_shared_option_stream.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

# Nothing here may touch the pane the suite runs in (t1240).
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import test_minimonitor_filter_and_jump as F  # noqa: E402
import test_minimonitor_shared_key_hints as K  # noqa: E402

mm = F.mm
FILTER = mm.MINIMONITOR_FILTER_OPTION
HINTS = mm.MINIMONITOR_KEY_HINTS_OPTION
SharedServerOption = mm.SharedServerOption
OPTIONS_APPLIED = SimpleNamespace(members_changed=frozenset({"options"}))


class CountingTable(K.OptionTable):
    """``K.OptionTable`` that counts reads per option."""

    def __init__(self, values=None) -> None:
        super().__init__(values)
        self.reads = {FILTER: 0, HINTS: 0}

    async def run(self, args, timeout=5.0):
        if args[:2] == ["show-options", "-sqv"]:
            self.reads[args[2]] += 1
        return await super().run(args, timeout)

    def reset(self) -> None:
        self.reads = {FILTER: 0, HINTS: 0}


class Sample:
    """The monitor client's ``shared_server_option``: ``values`` holds the
    raw ``show-options`` output per option; ``known`` False = no fresh sample."""

    def __init__(self, values=None, *, known=True) -> None:
        self.values = dict(values or {})
        self.known = known

    def __call__(self, name):
        if not self.known or name not in self.values:
            return (False, "")
        return (True, self.values[name])


def _boot(table, sample, scenario, *, initial_tick=True, collapsed=False):
    async def go():
        app = K._make(table, collapsed=collapsed)
        if sample is not None:
            app._monitor.shared_server_option = sample
        app.notify = lambda *a, **kw: None
        async with app.run_test(size=K.SIZE) as pilot:
            if initial_tick:
                await K._tick(app, pilot)
            return await scenario(app, pilot)
    return asyncio.run(go())


def _steady_scenario(table, ticks=3):
    async def scenario(app, pilot):
        assert app._filter_synced, "the initial tick must resolve the first read"
        table.reset()
        for _ in range(ticks):
            await K._tick(app, pilot)
        return dict(table.reads)
    return scenario


class SteadyTickTests(unittest.TestCase):

    def test_a_fresh_equal_sample_forks_no_read(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})
        sample = Sample({FILTER: "all\n", HINTS: "full\n"})
        reads = _boot(table, sample, _steady_scenario(table))
        self.assertEqual(reads, {FILTER: 0, HINTS: 0})

    def test_an_unset_option_in_the_sample_forks_no_read(self):
        # rc 0 and empty: the filter reads `all`, the key-hint mode "not set".
        table = CountingTable({})
        sample = Sample({FILTER: "", HINTS: ""})
        reads = _boot(table, sample, _steady_scenario(table))
        self.assertEqual(reads, {FILTER: 0, HINTS: 0})

    def test_negative_control_reading_anyway_is_caught(self):
        """The steady-tick assertion is sensitive: with the stale check
        replaced by an unconditional read, the same scenario forks reads."""
        table = CountingTable({FILTER: "all", HINTS: "full"})
        sample = Sample({FILTER: "all\n", HINTS: "full\n"})
        with mock.patch.object(SharedServerOption, "kick_read_if_stale",
                               lambda self, current, **k: self.kick_read()):
            reads = _boot(table, sample, _steady_scenario(table))
        self.assertEqual(reads, {FILTER: 3, HINTS: 3})

    def test_no_sample_reads_every_tick(self):
        for label, sample in (("unknown", Sample({FILTER: "all\n"}, known=False)),
                              ("key missing", Sample({})),
                              ("no method", None)):
            with self.subTest(label):
                table = CountingTable({FILTER: "all", HINTS: "full"})
                reads = _boot(table, sample, _steady_scenario(table))
                self.assertEqual(reads, {FILTER: 3, HINTS: 3})

    def test_a_malformed_answer_counts_as_no_sample(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})
        reads = _boot(table, mock.MagicMock(), _steady_scenario(table, ticks=2))
        self.assertEqual(reads, {FILTER: 2, HINTS: 2})


class ChangeTests(unittest.TestCase):

    def test_a_peers_filter_change_costs_one_read_and_is_adopted(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})
        sample = Sample({FILTER: "all\n", HINTS: "full\n"})

        async def scenario(app, pilot):
            table.reset()
            table.values[FILTER] = "PLAN"            # a peer's write
            sample.values[FILTER] = "PLAN\n"         # the server's next tick
            await K._tick(app, pilot)
            first = (dict(table.reads), app._status_filter)
            await K._tick(app, pilot)
            return first, dict(table.reads)

        (reads, now), after = _boot(table, sample, scenario)
        self.assertEqual(reads, {FILTER: 1, HINTS: 0})
        self.assertEqual(now, "PLAN")
        self.assertEqual(after, {FILTER: 1, HINTS: 0}, "a converged value kept reading")

    def test_a_peers_key_hint_change_costs_one_read_and_is_adopted(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})
        sample = Sample({FILTER: "all\n", HINTS: "full\n"})

        async def scenario(app, pilot):
            table.reset()
            table.values[HINTS] = "collapsed"
            sample.values[HINTS] = "collapsed\n"
            await K._tick(app, pilot)
            return dict(table.reads), app._hints_collapsed()

        reads, collapsed = _boot(table, sample, scenario)
        self.assertEqual(reads, {FILTER: 0, HINTS: 1})
        self.assertTrue(collapsed)

    def test_a_sample_older_than_our_publish_never_reverts_it(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})
        sample = Sample({FILTER: "all\n", HINTS: "full\n"})

        async def scenario(app, pilot):
            await pilot.press("shift+right")
            await K._drain(app, pilot)
            table.reset()
            await K._tick(app, pilot)        # the sample still says `all`
            return app._status_filter, table.values[FILTER], dict(table.reads)

        now, server, reads = _boot(table, sample, scenario)
        self.assertEqual((now, server), ("active", "active"))
        self.assertEqual(reads[FILTER], 1, "the mismatch must cost a real read")

    def test_a_failed_publish_is_reconciled_through_the_mismatch(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})
        sample = Sample({FILTER: "all\n", HINTS: "full\n"})

        async def scenario(app, pilot):
            table.set_rc = 1
            await pilot.press("shift+right")
            await K._drain(app, pilot)
            during = app._status_filter
            table.set_rc = 0
            await K._tick(app, pilot)
            return during, app._status_filter

        during, now = _boot(table, sample, scenario)
        self.assertEqual(during, "active")
        self.assertEqual(now, "all", "the failed write was not reconciled")

    def test_before_the_first_read_the_filter_read_is_unconditional(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})
        sample = Sample({FILTER: "all\n", HINTS: "full\n"})

        async def scenario(app, pilot):
            synced = app._filter_synced
            app._kick_shared_filter_read()
            app._kick_shared_key_hints_read()
            await K._drain(app, pilot)
            return synced, dict(table.reads), app._filter_synced

        synced, reads, after = _boot(table, sample, scenario, initial_tick=False)
        self.assertFalse(synced)
        self.assertEqual(reads, {FILTER: 1, HINTS: 0})
        self.assertTrue(after, "the unconditional read resolves the first-read gate")


class ListenerTests(unittest.TestCase):

    def test_a_differing_sample_is_read_at_once_without_a_tick(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})
        sample = Sample({FILTER: "all\n", HINTS: "full\n"})

        async def scenario(app, pilot):
            table.reset()
            table.values[FILTER] = "IMPLEMENT"
            sample.values[FILTER] = "IMPLEMENT\n"
            app._on_monitor_update(OPTIONS_APPLIED)
            await K._drain(app, pilot)
            return dict(table.reads), app._status_filter

        reads, now = _boot(table, sample, scenario)
        self.assertEqual(reads, {FILTER: 1, HINTS: 0})
        self.assertEqual(now, "IMPLEMENT")

    def test_no_read_when_nothing_vouches_or_options_did_not_change(self):
        for label, sample, applied in (
                ("unknown sample", Sample({FILTER: "PLAN\n"}, known=False), OPTIONS_APPLIED),
                ("options unchanged", Sample({FILTER: "PLAN\n"}),
                 SimpleNamespace(members_changed=frozenset({"completed"})))):
            with self.subTest(label):
                table = CountingTable({FILTER: "all", HINTS: "full"})

                async def scenario(app, pilot, applied=applied):
                    table.reset()
                    app._on_monitor_update(applied)
                    await K._drain(app, pilot)
                    return dict(table.reads)

                self.assertEqual(_boot(table, sample, scenario), {FILTER: 0, HINTS: 0})

    def test_a_failing_listener_never_raises_into_the_client(self):
        table = CountingTable({FILTER: "all", HINTS: "full"})

        def broken(name):
            raise RuntimeError("boom")

        async def scenario(app, pilot):
            table.reset()
            app._on_monitor_update(OPTIONS_APPLIED)
            app._on_monitor_update(None)
            await K._drain(app, pilot)
            return dict(table.reads)

        self.assertEqual(_boot(table, broken, scenario), {FILTER: 0, HINTS: 0})


if __name__ == "__main__":
    unittest.main(verbosity=2)
