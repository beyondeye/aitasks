"""The minimonitor key-hint mode is shared by every instance on a tmux server (t2432).

`x` collapses or expands the key-hint band. The mode lives in the
SERVER-scoped tmux user option ``@aitask_minimonitor_key_hints``
(``collapsed`` / ``full``), on the same transport as the shared filter
(``SharedServerOption``): a keypress publishes the ABSOLUTE mode from a
publisher worker; every instance reads the option from a reader worker its
refresh only kicks; a valid changed value re-lays out the band. Precedence: the
server option is the live value when set, ``userconfig.yaml`` is only the
default an instance starts with — ``x`` writes both, adopting a peer's mode
writes neither.

Here the option table is a stub behind the app's real gateway call
(``self._monitor.tmux_run_async``), on the real ``MiniMonitorApp`` host of
``tests/test_minimonitor_filter_and_jump.py``. The real tmux semantics are
pinned in ``tests/test_minimonitor_shared_key_hints_live.py``.

Every test runs in a scratch workspace (cwd + ``TASK_DIR``), because ``x``
really writes ``userconfig.yaml``; each one that presses ``x`` reads the scratch
file back, so a write that leaked elsewhere shows up as a missing write.

Run: python3 tests/test_minimonitor_shared_key_hints.py
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

# Nothing here may touch the pane the suite runs in (t1240).
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import test_minimonitor_filter_and_jump as F  # noqa: E402

mm = F.mm
userconfig_persist = mm.userconfig_persist
HINTS = mm.MINIMONITOR_KEY_HINTS_OPTION
FILTER = mm.MINIMONITOR_FILTER_OPTION
SIZE = (40, 40)
SHARE_WARNING = "Key-hint mode could not be shared"
_USERCONFIG = "# Local user configuration (gitignored, not shared)\nemail: t@example.com\n"


class OptionTable:
    """The tmux server's option table for both shared options, behind the
    gateway's ``(rc, out)`` API. An absent key is an unset option. A read
    returns the value as it was when the read was ISSUED (what a tmux answer
    means), so a read held on its gate and released later returns the old
    value."""

    def __init__(self, values=None) -> None:
        self.values: dict[str, str] = dict(values or {})
        self.writes: list[tuple[str, str]] = []
        self.set_rc = 0
        self.show_gates: dict[str, asyncio.Event] = {}

    async def run(self, args, timeout=5.0):
        if args[:2] == ["set-option", "-s"]:
            option, value = args[2], args[3]
            assert option in (HINTS, FILTER), args
            if self.set_rc == 0:
                self.values[option] = value
                self.writes.append((option, value))
            return (self.set_rc, "")
        if args[:2] == ["show-options", "-sqv"]:
            option = args[2]
            assert option in (HINTS, FILTER), args
            issued = self.values.get(option)
            gate = self.show_gates.get(option)
            if gate is not None:
                await gate.wait()
            return (0, f"{issued}\n" if issued is not None else "")
        raise AssertionError(f"unexpected tmux call {args}")


def _share_workers(app):
    return [w for w in app.workers
            if (w.group or "").startswith(("mini-hints", "mini-filter"))
            and not w.is_finished]


async def _drain(app, pilot, frames=80):
    """Let every share worker and any refresh it dispatched finish."""
    for _ in range(frames):
        await pilot.pause()
        if not (app._key_hints_share.read_inflight
                or app._key_hints_share.publishing
                or app._filter_share.read_inflight
                or app._filter_share.publishing
                or app._refresh_inflight or _share_workers(app)):
            break
    await F._settle(pilot)


async def _tick(app, pilot):
    """One interval tick (read-only), then everything it kicked."""
    await app._refresh_data(scan=False)
    await _drain(app, pilot)


async def _press_x_and_land(app, pilot, table, mode):
    """Press `x`, then wait until the write has LANDED: the publisher is idle,
    the newest change reached tmux, and the table holds the mode."""
    await pilot.press("x")
    for _ in range(100):
        await pilot.pause()
        share = app._key_hints_share
        if (not share.publishing and share.newest_shared()
                and table.values.get(HINTS) == mode):
            break
    await _drain(app, pilot)
    return table.values.get(HINTS)


def _band(app):
    """(text, has the `collapsed` class, rendered height) of the band."""
    hints = app.query_one("#mini-key-hints")
    content = hints.content
    text = getattr(content, "plain", str(content))
    return text, hints.has_class("collapsed"), hints.region.height


def _is_collapsed_band(band) -> bool:
    text, collapsed_class, height = band
    return collapsed_class and "\n" not in text and height == 1


def _is_full_band(band) -> bool:
    text, collapsed_class, height = band
    return not collapsed_class and "\n" in text and height > 1


def _make(table, *, collapsed=False):
    app = F._Host(F.MIXED, F.MIXED_PHASES)
    app._monitor.tmux_run_async = table.run
    app._multi_session = True
    app._key_hints_collapsed = collapsed
    return app


class _Workspace(unittest.TestCase):
    """Scratch cwd + TASK_DIR holding a userconfig.yaml; the setter is wrapped
    (not replaced) to count the writes, which still land in the scratch file.

    Every restore is registered with `addCleanup` as its resource is taken, so
    it also runs when a subclass's `setUp` fails after this one (unittest skips
    `tearDown` then, but always runs the cleanups, newest first)."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        meta = root / "aitasks" / "metadata"
        meta.mkdir(parents=True)
        self.userconfig = meta / "userconfig.yaml"
        self.userconfig.write_text(_USERCONFIG, encoding="utf-8")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(root)
        env = mock.patch.dict(os.environ, {"TASK_DIR": str(root / "aitasks")})
        env.start()
        self.addCleanup(env.stop)
        self.saved: list[bool] = []
        real = userconfig_persist.set_minimonitor_key_hints_collapsed

        def recording(collapsed):
            self.saved.append(collapsed)
            real(collapsed)

        patcher = mock.patch.object(
            userconfig_persist, "set_minimonitor_key_hints_collapsed", recording)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _saved_mode(self) -> str | None:
        for line in self.userconfig.read_text(encoding="utf-8").splitlines():
            if line.startswith("minimonitor_key_hints:"):
                return line.split(":", 1)[1].strip()
        return None

    def _boot(self, table, scenario, *, collapsed=False, initial_tick=True,
              app=None):
        async def go():
            target = app or _make(table, collapsed=collapsed)
            notes: list[tuple[str, str]] = []
            target.notify = lambda msg, *a, **kw: notes.append(
                (str(msg), kw.get("severity", "information")))
            async with target.run_test(size=SIZE) as pilot:
                if initial_tick:
                    await _tick(target, pilot)
                return await scenario(target, pilot, notes)
        return asyncio.run(go())


async def drive_side_by_side(apps, script):
    """Run every app under its own `run_test`, each in its own task, and let
    `script(call)` drive them: `await call(i, fn)` runs `fn(app, pilot)` (sync
    or async) inside app `i` and returns its result or raises its exception.

    A host that stops before answering (its `run_test` failed) makes `call`
    raise that failure instead of waiting forever. A script that completes
    stops every host gracefully (a sentinel each host reads after its current
    callback), and a host failure is then re-raised. A script that raises or is
    cancelled (e.g. by `asyncio.wait_for`) cancels the hosts instead: one
    blocked inside a callback would never read a sentinel."""
    queues = [asyncio.Queue() for _ in apps]

    async def host(app, queue):
        async with app.run_test(size=SIZE) as pilot:
            while True:
                fn, fut = await queue.get()
                if fn is None:
                    return
                try:
                    result = fn(app, pilot)
                    if inspect.isawaitable(result):
                        result = await result
                    fut.set_result(result)
                except Exception as exc:  # noqa: BLE001 - re-raised by `call`
                    fut.set_exception(exc)

    hosts = [asyncio.create_task(host(app, queue))
             for app, queue in zip(apps, queues)]

    async def call(i, fn):
        fut = asyncio.get_running_loop().create_future()
        await queues[i].put((fn, fut))
        await asyncio.wait({fut, hosts[i]}, return_when=asyncio.FIRST_COMPLETED)
        if not fut.done():
            hosts[i].result()               # raises the host's own failure
            raise RuntimeError(f"app {i} stopped before answering")
        return fut.result()

    try:
        result = await script(call)
    except BaseException:
        for task in hosts:
            task.cancel()
        await asyncio.gather(*hosts, return_exceptions=True)
        raise
    for queue in queues:
        queue.put_nowait((None, None))
    outcomes = await asyncio.gather(*hosts, return_exceptions=True)
    for outcome in outcomes:
        if isinstance(outcome, BaseException):
            raise outcome
    return result


class _UnguardedShare(mm.SharedServerOption):
    """NEGATIVE CONTROL: the generation pinned — it never moves, so a read
    issued before a keypress looks current."""

    gen = property(lambda self: 0, lambda self, value: None)


class TwoRunningInstancesTests(_Workspace):
    """The goal: `x` in one RUNNING minimonitor changes another RUNNING one."""

    def test_x_in_one_pane_changes_the_other_after_one_refresh(self):
        table = OptionTable()
        A, B = 0, 1
        a, b = _make(table), _make(table)
        b_notes: list = []
        b.notify = lambda msg, *x, **kw: b_notes.append(str(msg))

        async def script(call):
            await call(A, _tick)
            await call(B, _tick)
            out = {"b_start": await call(B, lambda app, p: _band(app))}
            out["landed1"] = await call(
                A, lambda app, p: _press_x_and_land(app, p, table, "collapsed"))
            await call(B, _tick)                       # exactly one refresh
            out["b_after1"] = await call(B, lambda app, p: _band(app))
            out["landed2"] = await call(
                A, lambda app, p: _press_x_and_land(app, p, table, "full"))
            await call(B, _tick)
            out["b_after2"] = await call(B, lambda app, p: _band(app))
            out["b_notes"] = list(b_notes)
            return out

        out = asyncio.run(drive_side_by_side([a, b], script))
        self.assertTrue(_is_full_band(out["b_start"]), out["b_start"])
        self.assertEqual(out["landed1"], "collapsed")
        self.assertTrue(_is_collapsed_band(out["b_after1"]), out["b_after1"])
        self.assertEqual(out["landed2"], "full")
        self.assertTrue(_is_full_band(out["b_after2"]), out["b_after2"])
        self.assertEqual(out["b_notes"], [], "adoption must not toast")
        # Only A's two presses wrote userconfig; B's adoptions wrote nothing.
        self.assertEqual(self.saved, [True, False])
        self.assertEqual(self._saved_mode(), "full")


class HarnessTests(unittest.TestCase):
    """The test scaffolding itself: it must not leak or hang on failure."""

    def test_a_failing_subclass_setup_still_restores_cwd_and_task_dir(self):
        class _FailsAfterWorkspace(_Workspace):
            def setUp(self):
                super().setUp()
                raise RuntimeError("simulated private tmux startup failure")

            def test_never_runs(self):
                pass

        cwd, task_dir = os.getcwd(), os.environ.get("TASK_DIR")
        result = unittest.TestResult()
        _FailsAfterWorkspace("test_never_runs").run(result)
        self.assertEqual(len(result.errors), 1)    # the setUp failure, reported
        self.assertEqual(os.getcwd(), cwd)
        self.assertEqual(os.environ.get("TASK_DIR"), task_dir)

    def test_a_host_that_cannot_start_fails_the_call_instead_of_hanging(self):
        class _Broken:
            def run_test(self, **_kw):
                raise RuntimeError("boot failed")

        async def script(call):
            return await call(0, lambda app, p: "unreachable")

        async def go():
            return await asyncio.wait_for(
                drive_side_by_side([_Broken()], script), timeout=10)

        with self.assertRaisesRegex(RuntimeError, "boot failed"):
            asyncio.run(go())

    def test_a_timed_out_script_does_not_wait_for_a_blocked_callback(self):
        """`wait_for` must end at its deadline even while a host is stuck
        inside a callback. The callback is released after RELEASE seconds, so
        a harness that joins instead of cancelling ends at ~RELEASE, not
        hanging the suite, and the elapsed time tells the two apart."""
        RELEASE, DEADLINE = 3.0, 0.3

        class _Bare:
            @contextlib.asynccontextmanager
            async def run_test(self, **_kw):
                yield None

        async def go():
            release = asyncio.Event()
            asyncio.get_running_loop().call_later(RELEASE, release.set)

            async def blocked(app, pilot):
                await release.wait()

            async def script(call):
                await call(0, blocked)

            start = time.monotonic()
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(
                    drive_side_by_side([_Bare()], script), timeout=DEADLINE)
            return time.monotonic() - start

        elapsed = asyncio.run(go())
        self.assertLess(elapsed, RELEASE / 2, f"joined the host: {elapsed:.2f}s")


class AdoptionTests(_Workspace):
    def test_a_peers_mode_is_adopted_without_toast_or_userconfig(self):
        table = OptionTable()

        async def scenario(app, pilot, notes):
            events: list[str] = []
            real_sched = app._schedule_short_mode_refresh
            real_adopt = app._adopt_shared_key_hints

            def sched():
                events.append("short-mode")
                real_sched()

            def adopt(collapsed):
                events.append(f"adopt:{collapsed}")
                real_adopt(collapsed)
                events.append("adopt-end")

            app._schedule_short_mode_refresh = sched
            app._adopt_shared_key_hints = adopt
            table.values[HINTS] = "collapsed"      # another minimonitor's write
            await _tick(app, pilot)
            collapsed = _band(app)
            table.values[HINTS] = "full"
            await _tick(app, pilot)
            return collapsed, _band(app), events, list(notes)

        collapsed, full, events, notes = self._boot(table, scenario)
        self.assertTrue(_is_collapsed_band(collapsed), collapsed)
        self.assertTrue(_is_full_band(full), full)
        for mode in ("True", "False"):
            i = events.index(f"adopt:{mode}")
            j = events.index("adopt-end", i)
            self.assertIn("short-mode", events[i:j],
                          "adoption did not schedule a short-mode refresh")
        self.assertEqual(notes, [], "adoption must not toast")
        self.assertEqual(self.saved, [], "adoption wrote userconfig")
        self.assertIsNone(self._saved_mode())

    def test_x_publishes_the_absolute_mode_and_saves_it(self):
        table = OptionTable()

        async def scenario(app, pilot, notes):
            first = await _press_x_and_land(app, pilot, table, "collapsed")
            band = _band(app)
            second = await _press_x_and_land(app, pilot, table, "full")
            return first, band, second

        first, band, second = self._boot(table, scenario)
        self.assertEqual((first, second), ("collapsed", "full"))
        self.assertTrue(_is_collapsed_band(band), band)
        self.assertEqual(table.writes, [(HINTS, "collapsed"), (HINTS, "full")])
        self.assertEqual(self.saved, [True, False])
        self.assertEqual(self._saved_mode(), "full")

    def test_x_without_a_monitor_publishes_nothing_and_does_not_warn(self):
        table = OptionTable()

        async def scenario(app, pilot, notes):
            app._monitor = None
            await pilot.press("x")
            await F._settle(pilot)
            return app._key_hints_collapsed, list(notes)

        collapsed, notes = self._boot(table, scenario, initial_tick=False)
        self.assertTrue(collapsed)
        self.assertEqual(table.writes, [])
        self.assertEqual(notes, [])
        self.assertEqual(self.saved, [True])


class InvalidValueTests(_Workspace):
    def test_garbage_or_unset_leaves_the_local_mode_alone(self):
        bad = (None, "", "  ", "bogus", "a\tb", "Collapsed", "FULL")
        for start in (False, True):
            with self.subTest(start_collapsed=start):
                table = OptionTable()

                async def scenario(app, pilot, notes, start=start):
                    seen = []
                    for value in bad:
                        if value is None:
                            table.values.pop(HINTS, None)
                        else:
                            table.values[HINTS] = value
                        await _tick(app, pilot)
                        seen.append((value, app._key_hints_collapsed,
                                     app._key_hints_share.seen))
                    return seen

                for value, collapsed, share_seen in self._boot(
                        table, scenario, collapsed=start):
                    self.assertIs(collapsed, start, repr(value))
                    self.assertIsNone(share_seen, repr(value))

    def test_validator(self):
        self.assertEqual(mm._validate_shared_key_hints(" collapsed\n"),
                         "collapsed")
        self.assertEqual(mm._validate_shared_key_hints("full\n"), "full")
        for raw in (None, "", "  ", "bogus", "a\tb", "Collapsed", "PLAN"):
            self.assertIsNone(mm._validate_shared_key_hints(raw), repr(raw))


class StaleReadTests(_Workspace):
    """A read goes out holding the OLD mode and is held; `x` lands meanwhile;
    then the read is released. The instance must keep the NEW mode."""

    def _race(self, *, unguarded=False):
        table = OptionTable({HINTS: "full"})

        async def scenario(app, pilot, notes):
            if unguarded:
                app._key_hints_share.__class__ = _UnguardedShare
            adopted = []
            real = app._adopt_shared_key_hints

            def adopt(collapsed):
                adopted.append(collapsed)
                real(collapsed)

            app._adopt_shared_key_hints = adopt
            table.show_gates[HINTS] = asyncio.Event()
            app._key_hints_share.kick_read()       # issued holding `full`
            await F._settle(pilot)
            held = app._key_hints_share.read_inflight
            landed = await _press_x_and_land(app, pilot, table, "collapsed")
            table.show_gates[HINTS].set()
            await _drain(app, pilot)
            return held, landed, app._key_hints_collapsed, adopted

        return self._boot(table, scenario)

    def test_a_stale_read_never_reverts_the_keypress(self):
        held, landed, collapsed, adopted = self._race()
        self.assertTrue(held, "the read was not held — vacuous")
        self.assertEqual(landed, "collapsed")
        self.assertEqual(adopted, [], "a stale read was adopted")
        self.assertTrue(collapsed)

    def test_negative_control_without_the_guard_the_keypress_is_reverted(self):
        held, landed, _collapsed, adopted = self._race(unguarded=True)
        self.assertTrue(held)
        self.assertEqual(landed, "collapsed")
        self.assertEqual(
            adopted[:1], [False],
            "with the generation pinned the stale read no longer reverts — "
            "this fixture stopped reproducing the race the guard prevents")


class PublishFailureTests(_Workspace):
    def _fail(self, server):
        table = OptionTable({} if server is None else {HINTS: server})

        async def scenario(app, pilot, notes):
            table.set_rc = 1
            await pilot.press("x")
            await _drain(app, pilot)
            after_failure = (app._key_hints_collapsed,
                             app._key_hints_share.seen)
            warnings = [n for n in notes if SHARE_WARNING in n[0]]
            table.set_rc = 0
            await _tick(app, pilot)
            return after_failure, warnings, app._key_hints_collapsed

        return self._boot(table, scenario)

    def test_a_failed_publish_warns_once_and_the_next_read_reconciles(self):
        (collapsed, seen), warnings, after_read = self._fail("full")
        self.assertTrue(collapsed, "the local mode was not kept")
        self.assertIsNone(seen, "seen was kept after a failed publish")
        self.assertEqual(len(warnings), 1, warnings)
        self.assertEqual(warnings[0][1], "warning")
        self.assertFalse(after_read, "the next read did not adopt the server")

    def test_with_the_option_unset_the_local_mode_stays(self):
        (collapsed, _seen), warnings, after_read = self._fail(None)
        self.assertTrue(collapsed)
        self.assertEqual(len(warnings), 1)
        self.assertTrue(after_read, "an unset option overrode the local mode")


class StartupTests(_Workspace):
    def test_the_saved_default_shows_until_the_first_read(self):
        """Accepted by design (no first-read gate): the composed band is the
        userconfig default; the first read switches it to the server's."""
        table = OptionTable({HINTS: "collapsed"})

        async def scenario(app, pilot, notes):
            await F._settle(pilot)
            before = _band(app)
            await _tick(app, pilot)
            return before, _band(app)

        before, after = self._boot(table, scenario, initial_tick=False)
        self.assertTrue(_is_full_band(before), before)
        self.assertTrue(_is_collapsed_band(after), after)
        self.assertEqual(self.saved, [], "startup adoption wrote userconfig")

    def test_with_the_option_unset_the_saved_default_stays(self):
        for start in (False, True):
            with self.subTest(start_collapsed=start):
                async def scenario(app, pilot, notes):
                    return _band(app)

                band = self._boot(OptionTable(), scenario, collapsed=start)
                check = _is_collapsed_band if start else _is_full_band
                self.assertTrue(check(band), band)


class IndependenceTests(_Workspace):
    def test_the_filter_and_the_key_hint_mode_share_separately(self):
        table = OptionTable()

        async def scenario(app, pilot, notes):
            await _press_x_and_land(app, pilot, table, "collapsed")
            after_x = dict(table.values)
            await pilot.press("shift+right")
            await _drain(app, pilot)
            return (after_x, dict(table.values), app._status_filter,
                    app._key_hints_collapsed, app._filter_share.seen,
                    app._key_hints_share.seen)

        after_x, after_f, status, collapsed, f_seen, h_seen = self._boot(
            table, scenario)
        self.assertEqual(after_x, {HINTS: "collapsed"})
        self.assertEqual(after_f, {HINTS: "collapsed", FILTER: "active"})
        self.assertEqual((status, collapsed), ("active", True))
        self.assertEqual((f_seen, h_seen), ("active", "collapsed"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
