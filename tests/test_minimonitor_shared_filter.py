"""The minimonitor filter is shared by every instance on a tmux server (t2418).

The filter lives in the SERVER-scoped tmux user option
``@aitask_minimonitor_filter``. A keypress writes it from a publisher worker;
every instance reads it from a reader worker that its refresh only *kicks* and
never awaits; a changed value is adopted as navigation and re-rendered by an
off-pump, read-only refresh. The tmux semantics themselves (``set-option -s`` /
``show-options -sqv``, an unset option reading rc 0 and empty) are pinned
against a real server in ``tests/test_minimonitor_shared_filter_live.py``.

Here the option is a stubbed store behind the app's real gateway call
(``self._monitor.tmux_run_async``), on the real ``MiniMonitorApp`` of
``tests/test_minimonitor_filter_and_jump.py`` — so ``_refresh_data``,
``_build_list_entries``, the filter navigation and the banner all run for real.
Each verb of the store can be made to fail, raise or block on an
``asyncio.Event``, which is how the orderings are produced (never by
hand-assigning state):

* cross-instance adoption, a pre-set value on start, an unset option;
* garbage / unknown / legacy values read as ``all``;
* a failed write — or one that could not even be scheduled — reconciles to the
  server's value even when that value never changed; with tmux unreachable the
  local filter stays;
* newest-wins publishing;
* the refresh never awaits the read, a keypress is handled while a read is
  blocked, and a stale read never reverts it (the plan's post-phase risk
  mitigation, with its negative control);
* a peer's change requests no server scan and never goes through
  ``call_later``;
* a keypress before the first shared read has answered steps from the SHARED
  value, not the local default (bounded by ``FILTER_SYNC_DEADLINE``);
* ``q`` lets a filter write in flight land, and stays open to report one that
  did not.

Run: python3 tests/test_minimonitor_shared_filter.py
"""

from __future__ import annotations

import asyncio
import gc
import os
import sys
import unittest
import warnings
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

# Nothing here may touch the pane the suite runs in (t1240).
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import test_minimonitor_filter_and_jump as F  # noqa: E402

mm = F.mm
OPTION = mm.MINIMONITOR_FILTER_OPTION


class OptionStore:
    """The tmux server's option table, behind the gateway's `(rc, out)` API.

    ``value`` is ``None`` while the option is unset. A read returns the value
    as it was when the read was ISSUED — what a tmux answer means — so a read
    blocked on ``show_gate`` and released later returns the old value.
    """

    def __init__(self, value: str | None = None) -> None:
        self.value = value
        self.writes: list[str] = []
        self.set_rc = 0
        #: Per-write return codes, consumed in order before `set_rc` applies.
        self.set_rcs: list[int] = []
        self.show_rc = 0
        self.set_gate: asyncio.Event | None = None
        self.show_gate: asyncio.Event | None = None
        self.show_calls = 0

    async def run(self, args, timeout=5.0):
        if args[:2] == ["set-option", "-s"]:
            assert args[2] == OPTION, args
            if self.set_gate is not None:
                await self.set_gate.wait()
            rc = self.set_rcs.pop(0) if self.set_rcs else self.set_rc
            if rc == 0:
                self.value = args[3]
                self.writes.append(args[3])
            return (rc, "")
        if args[:2] == ["show-options", "-sqv"]:
            assert args[2] == OPTION, args
            self.show_calls += 1
            issued = self.value
            if self.show_gate is not None:
                await self.show_gate.wait()
            if self.show_rc != 0:
                return (self.show_rc, "")
            return (0, f"{issued}\n" if issued is not None else "")
        raise AssertionError(f"unexpected tmux call {args}")


def _filter_workers(app):
    return [w for w in app.workers
            if (w.group or "").startswith("mini-filter") and not w.is_finished]


async def _drain(app, pilot, frames=80):
    """Let every filter worker and the refresh it dispatched finish."""
    for _ in range(frames):
        await pilot.pause()
        if not (app._filter_share.read_inflight or app._filter_share.publishing
                or app._refresh_inflight or _filter_workers(app)):
            break
    await F._settle(pilot)


async def _tick(app, pilot):
    """One interval tick (read-only), then everything it kicked."""
    await app._refresh_data(scan=False)
    await _drain(app, pilot)


def _boot(store, scenario, *, host=None, size=(40, 20), initial_tick=True):
    async def go():
        app = (host or F._Host)(F.MIXED, F.MIXED_PHASES)
        app._monitor.tmux_run_async = store.run
        app._multi_session = True
        notes: list[tuple[str, str]] = []
        app.notify = lambda msg, *a, **kw: notes.append(
            (str(msg), kw.get("severity", "information")))
        async with app.run_test(size=size) as pilot:
            if initial_tick:
                await _tick(app, pilot)
            return await scenario(app, pilot, notes)
    return asyncio.run(go())


def _banner(app) -> str:
    return str(app._filter_banner_text())


def _first_card_focused(app) -> bool:
    cards = list(F._container(app).query(mm.MiniPaneCard))
    return bool(cards) and getattr(app.focused, "pane_id", None) == cards[0].pane_id


class AdoptionTests(unittest.TestCase):
    def test_a_keypress_is_shared(self):
        store = OptionStore()

        async def scenario(app, pilot, notes):
            await pilot.press("shift+right")
            await _drain(app, pilot)
            return app._filter_share.seen

        seen = _boot(store, scenario)
        self.assertEqual(store.value, "active")
        self.assertEqual(store.writes, ["active"])
        self.assertEqual(seen, "active")

    def test_a_peers_change_is_adopted_as_navigation(self):
        store = OptionStore()

        async def scenario(app, pilot, notes):
            before = app._status_filter
            store.value = "PLAN"                  # another minimonitor's write
            await _tick(app, pilot)
            return (before, app._status_filter, _banner(app),
                    app._entries_filter, app._filter_nav_target,
                    _first_card_focused(app), list(notes))

        before, now, banner, built, nav, focused, notes = _boot(store, scenario)
        self.assertEqual(before, "all")
        self.assertEqual(now, "PLAN")
        self.assertTrue(banner.startswith("filter: PLAN"), banner)
        self.assertEqual(built, "PLAN", "the list was not rebuilt under it")
        self.assertIsNone(nav, "the adoption's navigation was never consumed")
        self.assertTrue(focused, "adoption must select the first result")
        self.assertEqual(notes, [], "adoption must not toast")

    def test_a_new_instance_starts_on_the_shared_filter(self):
        async def scenario(app, pilot, notes):
            return app._status_filter, _banner(app)

        now, banner = _boot(OptionStore("IMPLEMENT"), scenario)
        self.assertEqual(now, "IMPLEMENT")
        self.assertTrue(banner.startswith("filter: IMPLEMENT"), banner)

    def test_an_unset_option_means_all(self):
        async def scenario(app, pilot, notes):
            return app._status_filter, app._filter_share.seen

        self.assertEqual(_boot(OptionStore(None), scenario), ("all", "all"))

    def test_unknown_values_read_as_all(self):
        """Fail-safe: a value this code does not know never hides agents —
        including the pre-t2418 `parked` / `frozen` stop names."""
        bad = ("a\tb", "parked", "frozen", "bogus", "", "  ")
        store = OptionStore()

        async def scenario(app, pilot, notes):
            out = []
            for raw in bad:
                store.value = "PLAN"
                await _tick(app, pilot)
                assert app._status_filter == "PLAN", app._status_filter
                store.value = raw
                await _tick(app, pilot)
                out.append((raw, app._status_filter))
            return out

        for raw, now in _boot(store, scenario):
            with self.subTest(raw=raw):
                self.assertEqual(now, "all")

    def test_validate_shared_filter(self):
        for stop in mm._STATUS_FILTERS:
            self.assertEqual(mm._validate_shared_filter(f" {stop}\n"), stop)
        self.assertEqual(mm._validate_shared_filter("plan"), "all")
        self.assertEqual(mm._validate_shared_filter(None), "all")
        # The starred stop (t2427) is a known stop; the name it was planned
        # under is not, and still fails safe.
        self.assertEqual(mm._validate_shared_filter("starred"), "starred")
        self.assertEqual(mm._validate_shared_filter("marked"), "all")

    def test_a_peers_starred_stop_is_adopted(self):
        """A peer's `starred` (t2427) is adopted like any stop: filter,
        banner and the built list all follow, with no toast."""
        store = OptionStore()

        async def scenario(app, pilot, notes):
            store.value = "starred"
            await _tick(app, pilot)
            return (app._status_filter, _banner(app), app._entries_filter,
                    app._filter_share.seen, list(notes))

        now, banner, built, seen, notes = _boot(store, scenario)
        self.assertEqual(now, "starred")
        self.assertTrue(banner.startswith("filter: starred"), banner)
        self.assertEqual(built, "starred")
        self.assertEqual(seen, "starred")
        self.assertEqual(notes, [])

    def test_shift_left_from_all_shares_starred(self):
        """`starred` is the last stop, so one shift+left from `all` reaches
        it, and the step is published like any other."""
        store = OptionStore()

        async def scenario(app, pilot, notes):
            await pilot.press("shift+left")
            await _drain(app, pilot)
            return app._status_filter, app._filter_share.seen

        self.assertEqual(_boot(store, scenario), ("starred", "starred"))
        self.assertEqual(store.writes, ["starred"])


class PublishTests(unittest.TestCase):
    def test_newest_press_wins_and_writes_stay_in_order(self):
        store = OptionStore()

        async def scenario(app, pilot, notes):
            store.set_gate = asyncio.Event()      # the first write hangs
            await pilot.press("shift+right", "shift+right", "shift+right")
            await F._settle(pilot)
            pressed = app._status_filter
            store.set_gate.set()
            await _drain(app, pilot)
            return pressed, app._filter_share.seen

        pressed, seen = _boot(store, scenario)
        self.assertEqual(pressed, "IMPLEMENT")
        # One writer, coalescing: the in-flight `active` lands, then only the
        # newest wanted value — never `PLAN` after `IMPLEMENT`.
        self.assertEqual(store.writes, ["active", "IMPLEMENT"])
        self.assertEqual(store.value, "IMPLEMENT")
        self.assertEqual(seen, "IMPLEMENT")

    def test_a_failed_write_reconciles_to_an_unchanged_shared_value(self):
        """The review finding: with change detection alone, a failed write
        plus a shared value that never changes leaves this pane diverged
        forever. `seen` is forgotten instead, so the next fresh read decides."""
        store = OptionStore()                     # unset ⇒ `all`

        async def scenario(app, pilot, notes):
            store.set_rc = 1
            await pilot.press("shift+right")
            await _drain(app, pilot)
            after_press = (app._status_filter, app._filter_share.seen,
                           [n for n in notes if n[1] == "warning"])
            await _tick(app, pilot)
            return after_press, app._status_filter, _banner(app)

        (local, seen, warns), now, banner = _boot(store, scenario)
        self.assertEqual(local, "active")
        self.assertIsNone(seen)
        self.assertEqual(len(warns), 1)
        self.assertIn("could not be shared", warns[0][0])
        self.assertEqual(now, "all", "the diverged pane never re-synced")
        self.assertEqual(banner, "")

    def test_a_read_issued_before_the_failure_is_discarded(self):
        """Control for the reconciliation: only a read issued AFTER the
        failure is authoritative; one already out returns a value from before
        the press and must not be applied."""
        store = OptionStore()

        async def scenario(app, pilot, notes):
            store.show_gate = asyncio.Event()
            app._kick_shared_filter_read()        # out, blocked
            await F._settle(pilot)
            store.set_rc = 1
            await pilot.press("shift+right")
            await F._settle(pilot)
            store.show_gate.set()
            await _drain(app, pilot)
            return app._status_filter, app._filter_share.seen

        now, seen = _boot(store, scenario)
        self.assertEqual(now, "active", "a pre-failure read was applied")
        self.assertIsNone(seen)

    def test_with_tmux_unreachable_the_local_filter_stays(self):
        store = OptionStore()

        async def scenario(app, pilot, notes):
            store.set_rc = 1
            store.show_rc = -1
            await pilot.press("shift+right")
            await _drain(app, pilot)
            for _ in range(3):
                await _tick(app, pilot)
            return app._status_filter

        self.assertEqual(_boot(store, scenario), "active")


class SchedulingFailureTests(unittest.TestCase):
    """A launcher whose `run_worker` raises must not strand its busy flag,
    and a publish that never started is reconciled like a failed one."""

    def _fail_group_once(self, app, group):
        real = app.run_worker
        raised = []

        def run_worker(work, *a, **kw):
            if kw.get("group") == group and not raised:
                raised.append(group)
                raise RuntimeError("no worker for you")
            return real(work, *a, **kw)

        app.run_worker = run_worker
        return raised

    def _no_unawaited_coroutines(self, fn):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            out = fn()
            gc.collect()
        leaked = [w for w in caught if "never awaited" in str(w.message)]
        self.assertEqual(leaked, [], [str(w.message) for w in leaked])
        return out

    def test_the_read_launcher_recovers(self):
        store = OptionStore()

        async def scenario(app, pilot, notes):
            raised = self._fail_group_once(app, "mini-filter-read")
            calls = store.show_calls
            app._kick_shared_filter_read()
            stranded = app._filter_share.read_inflight
            store.value = "POSTIMPL"
            app._kick_shared_filter_read()
            await _drain(app, pilot)
            return raised, stranded, store.show_calls - calls, app._status_filter

        raised, stranded, reads, now = self._no_unawaited_coroutines(
            lambda: _boot(store, scenario))
        self.assertEqual(raised, ["mini-filter-read"])
        self.assertFalse(stranded, "the read flag was stranded")
        # The second kick's read ran (and the adoption's own refresh may kick
        # one more): the launcher was not left believing a read was out.
        self.assertGreaterEqual(reads, 1)
        self.assertEqual(now, "POSTIMPL")

    def test_a_publish_that_cannot_start_is_reconciled(self):
        store = OptionStore()

        async def scenario(app, pilot, notes):
            self._fail_group_once(app, "mini-filter-share")
            at_failure = []
            real = app._on_filter_publish_failed

            def failed(reason):
                real(reason)
                at_failure.append((app._status_filter, app._filter_share.publishing,
                                   app._filter_share.seen))

            app._on_filter_publish_failed = failed
            await pilot.press("shift+right")
            # Nothing is publishing, so the keypress's own refresh already
            # issues the fresh read that reconciles; one more tick is a no-op.
            await _tick(app, pilot)
            return (at_failure, [n for n in notes if n[1] == "warning"],
                    app._status_filter, app._filter_share.publishing)

        at_failure, warns, now, publishing = self._no_unawaited_coroutines(
            lambda: _boot(store, scenario))
        self.assertEqual(at_failure, [("active", False, None)],
                         "the publish flag was stranded, or seen was kept")
        self.assertFalse(publishing)
        self.assertEqual(len(warns), 1)
        self.assertEqual(store.writes, [])
        self.assertEqual(now, "all", "the unshared filter was never reconciled")


class OffInputPathTests(unittest.TestCase):
    def test_the_refresh_never_awaits_the_read(self):
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            store.value = "IMPLEMENT"
            store.show_gate = asyncio.Event()
            await asyncio.wait_for(app._refresh_data(scan=False), timeout=5)
            pending = app._filter_share.read_inflight
            store.show_gate.set()
            await _drain(app, pilot)
            return pending, app._status_filter

        pending, now = _boot(store, scenario)
        self.assertTrue(pending, "the refresh waited for the read to finish")
        self.assertEqual(now, "IMPLEMENT")

    def test_a_peers_change_requests_no_scan_and_no_call_later(self):
        """Adoption — and the re-tick when a tick was in flight — re-render
        through an off-pump `scan=False` refresh. Under a subscribed client a
        `call_later(self._refresh_data)` would make every receiver ask the
        server to scan, and in FALLBACK it would run on the input queue."""
        store = OptionStore()

        async def scenario(app, pilot, notes):
            scans, requests, later = [], [], []
            app._wants_offpump_scan = lambda: True
            app._dispatch_scan_refresh = lambda: scans.append(1)

            async def request(monitor):
                requests.append(1)
                return True

            app._request_server_scan = request
            real_later = app.call_later

            def call_later(cb, *a, **kw):
                if getattr(cb, "__name__", "") == "_refresh_data":
                    later.append(cb)
                return real_later(cb, *a, **kw)

            app.call_later = call_later
            out = {}

            # Direct adoption.
            store.value = "PLAN"
            app._kick_shared_filter_read()
            await _drain(app, pilot)
            out["direct"] = (app._status_filter, app._entries_filter,
                             _first_card_focused(app))

            # Adoption while a tick is in flight: its refresh is turned away,
            # and the in-flight tick's `finally` re-ticks.
            store.value = "IMPLEMENT"
            app._refresh_inflight = True
            app._kick_shared_filter_read()
            await _drain_reader(app, pilot)
            turned_away = app._entries_filter
            app._refresh_inflight = False
            app._maybe_retick_for_filter()
            await _drain(app, pilot)
            out["retick"] = (turned_away, app._status_filter,
                             app._entries_filter, _first_card_focused(app))
            out["recorders"] = (scans, requests, later)
            return out

        out = _boot(store, scenario)
        self.assertEqual(out["direct"], ("PLAN", "PLAN", True))
        self.assertEqual(out["retick"], ("PLAN", "IMPLEMENT", "IMPLEMENT", True))
        self.assertEqual(out["recorders"], ([], [], []))


async def _drain_reader(app, pilot, frames=80):
    """Wait for the reader alone (a refresh is held off by the test)."""
    for _ in range(frames):
        await pilot.pause()
        if not app._filter_share.read_inflight and not any(
                w.group == "mini-filter-read" for w in _filter_workers(app)):
            return


class _UnguardedShare(mm.SharedServerOption):
    """The share with its generation pinned: it never moves."""

    gen = property(lambda self: 0, lambda self, value: None)


class _UnguardedHost(F._Host):
    """NEGATIVE CONTROL: the stale-read discard patched out — the generation
    never moves, so a read issued before a keypress looks current."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._filter_share.__class__ = _UnguardedShare


class StaleReadRaceTests(unittest.TestCase):
    """The plan's post-phase risk mitigation (stale_read_race_test).

    A read goes out and blocks holding the OLD value; a keypress lands while it
    is blocked and must be handled at once; its write completes; then the read
    is released. The instance must keep the NEW filter."""

    def _race(self, host=None):
        store = OptionStore()

        async def scenario(app, pilot, notes):
            adopted = []
            real = app._adopt_shared_filter

            def adopt(value):
                adopted.append(value)
                real(value)

            app._adopt_shared_filter = adopt
            store.show_gate = asyncio.Event()
            app._kick_shared_filter_read()        # issued under `all`
            await F._settle(pilot)
            await pilot.press("shift+right")
            await F._settle(pilot)
            during = (app._status_filter, _banner(app),
                      app._filter_share.read_inflight)
            await _drain_publish(app, pilot)
            written = store.value
            store.show_gate.set()
            await _drain(app, pilot)
            return during, written, app._status_filter, adopted

        return _boot(store, scenario, host=host)

    def test_a_keypress_is_handled_while_a_read_is_blocked(self):
        (now, banner, read_out), _w, _f, _a = self._race()
        self.assertTrue(read_out, "the read was not still blocked — vacuous")
        self.assertEqual(now, "active")
        self.assertTrue(banner.startswith("filter: active"), banner)

    def test_a_stale_read_never_reverts_the_keypress(self):
        _d, written, final, adopted = self._race()
        self.assertEqual(written, "active")
        self.assertEqual(adopted, [], "a stale read was adopted")
        self.assertEqual(final, "active")

    def test_negative_control_without_the_guard_the_keypress_is_reverted(self):
        """Every adoption is recorded, not just the end state: the store holds
        the pressed value, so the NEXT read heals the revert and the final
        filter alone would hide it."""
        _d, written, _final, adopted = self._race(host=_UnguardedHost)
        self.assertEqual(written, "active")
        self.assertEqual(
            adopted[:1], ["all"],
            "with the discard patched out the stale read no longer reverts — "
            "this fixture stopped reproducing the race the guard prevents")


async def _drain_publish(app, pilot, frames=80):
    for _ in range(frames):
        await pilot.pause()
        if not app._filter_share.publishing:
            return



class _PreSyncedHost(F._Host):
    """CONTROL: the pre-fix behaviour — a keypress steps at once, from the
    local default, before the first shared read has answered."""

    _filter_synced = True


class FirstReadTests(unittest.TestCase):
    """A keypress before the first shared read answered (review finding)."""

    def _early(self, keys, *, host=None, server="PLAN"):
        store = OptionStore(server)

        async def scenario(app, pilot, notes):
            store.show_gate = asyncio.Event()
            app._kick_shared_filter_read()        # the first read, held
            await F._settle(pilot)
            await pilot.press(*keys)
            await F._settle(pilot)
            during = (app._status_filter, list(store.writes))
            store.show_gate.set()
            await _drain(app, pilot)
            return during, app._status_filter, list(store.writes), store.value

        return _boot(store, scenario, host=host, initial_tick=False)

    def test_an_early_press_steps_from_the_shared_value(self):
        during, final, writes, server = self._early(["shift+right"])
        self.assertEqual(during, ("all", []),
                         "the press published before the first read answered")
        self.assertEqual(final, "IMPLEMENT")
        self.assertEqual(writes, ["IMPLEMENT"])
        self.assertEqual(server, "IMPLEMENT")

    def test_control_without_the_wait_the_press_steps_from_all(self):
        """The reviewer's reproduction: `active` is pushed to every pane and
        the generation guard throws the `PLAN` reply away."""
        _during, final, writes, server = self._early(
            ["shift+right"], host=_PreSyncedHost)
        self.assertEqual(writes, ["active"])
        self.assertEqual((final, server), ("active", "active"))

    def test_queued_presses_net_out(self):
        _d, final, writes, _s = self._early(["shift+right", "shift+left"])
        self.assertEqual(final, "PLAN", "the shared filter was not adopted")
        self.assertEqual(writes, [], "a net-zero queue still published")

    def test_a_backward_early_press_too(self):
        _d, final, writes, _s = self._early(["shift+left"])
        self.assertEqual((final, writes), ("active", ["active"]))

    def test_a_failed_first_read_steps_from_the_local_value(self):
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            store.show_rc = 1
            await pilot.press("shift+right")
            await _drain(app, pilot)
            return app._status_filter, list(store.writes)

        self.assertEqual(_boot(store, scenario, initial_tick=False),
                         ("active", ["active"]))

    def test_a_read_that_never_answers_is_bounded_by_the_deadline(self):
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            store.show_gate = asyncio.Event()     # never released in time
            await pilot.press("shift+right")
            before = app._status_filter
            for _ in range(100):
                await asyncio.sleep(0.02)
                if app._filter_synced:
                    break
            await _drain_publish(app, pilot)
            stepped = (app._status_filter, list(store.writes))
            store.show_gate.set()                 # the stale read lands
            await _drain(app, pilot)
            return before, stepped, app._status_filter

        with mock.patch.object(mm, "FILTER_SYNC_DEADLINE", 0.2):
            before, stepped, final = _boot(store, scenario, initial_tick=False)
        self.assertEqual(before, "all")
        self.assertEqual(stepped, ("active", ["active"]))
        self.assertEqual(final, "active", "the late first read reverted it")


class QuitTests(unittest.TestCase):
    """`q` and a filter write still in flight (review finding)."""

    def _quit(self, *, set_rc=0, grace=None, presses_after=("q",),
              direct_old_quit=False):
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            exits = []
            app.exit = lambda *a, **kw: exits.append(1)
            store.set_gate = asyncio.Event()
            store.set_rc = set_rc
            await pilot.press("shift+right")      # PLAN -> IMPLEMENT
            await F._settle(pilot)
            if direct_old_quit:
                await mm.App.action_quit(app)     # Textual's own quit
            else:
                await pilot.press("q")
            await F._settle(pilot)
            asked = list(exits)
            if grace is None:
                store.set_gate.set()
            else:
                for _ in range(100):
                    await asyncio.sleep(0.02)
                    if not app._filter_share.publishing and not _filter_workers(app):
                        break
                    if any("press q again" in n[0] for n in notes):
                        break
            await _drain(app, pilot)
            settled = list(exits)
            for key in presses_after:
                await pilot.press(key)
            await F._settle(pilot)
            store.set_gate.set()
            return (asked, settled, list(exits), list(store.writes),
                    [n for n in notes if n[1] == "warning"])

        if grace is None:
            return _boot(store, scenario)
        with mock.patch.object(mm, "FILTER_QUIT_GRACE", grace):
            return _boot(store, scenario)

    def test_q_waits_for_the_write_then_quits(self):
        asked, settled, _again, writes, warns = self._quit(presses_after=())
        self.assertEqual(asked, [], "quit before the write landed")
        self.assertEqual(writes, ["IMPLEMENT"])
        self.assertEqual(settled, [1])
        self.assertEqual(warns, [])

    def test_control_textuals_quit_exits_with_the_write_pending(self):
        asked, _s, _a, _w, _n = self._quit(presses_after=(),
                                           direct_old_quit=True)
        self.assertEqual(asked, [1])

    def test_a_failed_write_keeps_the_app_open_until_q_again(self):
        asked, settled, again, writes, warns = self._quit(set_rc=1)
        self.assertEqual((asked, settled), ([], []))
        self.assertEqual(writes, [])
        self.assertTrue(any("press q again" in w[0] for w in warns), warns)
        self.assertEqual(again, [1], "q again did not quit")

    def test_a_write_that_never_lands_is_bounded(self):
        asked, settled, again, _w, warns = self._quit(grace=0.2)
        self.assertEqual((asked, settled), ([], []))
        self.assertTrue(any("press q again" in w[0] for w in warns), warns)
        self.assertEqual(again, [1])

    def test_a_step_queued_for_the_first_read_is_waited_for(self):
        """Second review: the queued step has no write yet, so a check on the
        publisher alone quit with it dropped."""
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            exits = []
            app.exit = lambda *a, **kw: exits.append(1)
            store.show_gate = asyncio.Event()
            app._kick_shared_filter_read()
            await F._settle(pilot)
            await pilot.press("shift+right", "q")
            await F._settle(pilot)
            asked = list(exits)
            store.show_gate.set()
            await _drain(app, pilot)
            for _ in range(40):
                if exits:
                    break
                await asyncio.sleep(0.02)
            return asked, list(exits), list(store.writes)

        asked, settled, writes = _boot(store, scenario, initial_tick=False)
        self.assertEqual(asked, [], "quit with the queued step dropped")
        self.assertEqual(writes, ["IMPLEMENT"])
        self.assertEqual(settled, [1])

    def test_a_failed_write_then_a_reconciling_read_does_not_quit(self):
        """Second review: after the failure a read puts the pane back on the
        server's value, so `seen == status` holds — yet nothing was shared.
        Quit must go by the write's own outcome."""
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            exits = []
            app.exit = lambda *a, **kw: exits.append(1)
            real = app._on_filter_publish_failed

            def failed_then_reconciled(reason):
                real(reason)
                # The reconciling read, landing before quit's next poll.
                app._filter_share.seen = "PLAN"
                app._status_filter = "PLAN"

            app._on_filter_publish_failed = failed_then_reconciled
            store.set_gate = asyncio.Event()
            store.set_rc = 1
            await pilot.press("shift+right", "q")
            await F._settle(pilot)
            store.set_gate.set()
            await _drain(app, pilot)
            for _ in range(20):
                await asyncio.sleep(0.02)
            return (list(exits), list(store.writes),
                    app._filter_share.seen == app._status_filter,
                    [n for n in notes if "quit anyway" in n[0]])

        exits, writes, old_check, warns = _boot(store, scenario)
        self.assertTrue(old_check, "control: the old check would have passed")
        self.assertEqual(writes, [])
        self.assertEqual(exits, [], "quit although nothing was shared")
        self.assertEqual(len(warns), 1)

    def test_an_earlier_timeout_never_authorizes_a_later_change(self):
        """Second review: one timed-out wait must not turn every later single
        Quit into a forced quit."""
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            exits = []
            app.exit = lambda *a, **kw: exits.append(1)
            store.set_gate = asyncio.Event()
            # Only the FIRST wait is short (the worker reads the bound when
            # it starts); the second gets the real one.
            with mock.patch.object(mm, "FILTER_QUIT_GRACE", 0.2):
                await pilot.press("shift+right", "q")  # write 1 hangs
                for _ in range(100):
                    await asyncio.sleep(0.02)
                    if any("quit anyway" in n[0] for n in notes):
                        break
            timed_out = list(exits)
            store.set_gate.set()                   # write 1 lands late
            await _drain(app, pilot)
            store.set_gate = asyncio.Event()       # write 2 will hang
            await pilot.press("shift+right", "q")  # a NEW change, one q
            await F._settle(pilot)
            once = list(exits)
            store.set_gate.set()
            await _drain(app, pilot)
            for _ in range(40):
                if exits:
                    break
                await asyncio.sleep(0.02)
            return timed_out, once, list(exits), list(store.writes)

        timed_out, once, final, writes = _boot(store, scenario)
        self.assertEqual(timed_out, [])
        self.assertEqual(once, [], "an old timeout force-quit a new change")
        # Two steps from PLAN: IMPLEMENT, then REVIEW.
        self.assertEqual(writes, ["IMPLEMENT", "REVIEW"])
        self.assertEqual(final, [1])

    def test_the_warning_names_the_bound_quit_key(self):
        """Second review: Quit can be rebound (and `q` freed), so the warning
        renders the active binding, or names the action when it has none."""
        for keymap, expected in (({"quit": "ctrl+x"},
                                  f"press {mm.key_display('ctrl+x')} again"),
                                 ({}, "quit again")):
            with self.subTest(keymap=keymap):
                store = OptionStore("PLAN")

                async def scenario(app, pilot, notes, keymap=keymap):
                    app.exit = lambda *a, **kw: None
                    app._active_keymap = lambda: dict(keymap)
                    store.set_rc = 1
                    await pilot.press("shift+right")
                    store.set_gate = asyncio.Event()
                    app._filter_share.publishing = True      # a write "in flight"
                    app.action_quit()
                    app._filter_share.publishing = False
                    await _drain(app, pilot)
                    for _ in range(20):
                        await asyncio.sleep(0.02)
                    return [n[0] for n in notes if "quit anyway" in n[0]]

                warns = _boot(store, scenario)
                self.assertEqual(len(warns), 1, warns)
                self.assertIn(expected, warns[0])
                self.assertNotIn("press q again", warns[0])

    def _queued_then(self, keys_after_quit, *, quit_again=False):
        """Hold the first read, press Shift+Right then Quit, then
        ``keys_after_quit``; release the read and let everything settle."""
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            exits = []
            app.exit = lambda *a, **kw: exits.append(1)
            store.show_gate = asyncio.Event()
            app._kick_shared_filter_read()
            await F._settle(pilot)
            await pilot.press("shift+right", "q", *keys_after_quit)
            await F._settle(pilot)
            before = list(exits)
            store.show_gate.set()
            await _drain(app, pilot)
            for _ in range(30):
                if exits:
                    break
                await asyncio.sleep(0.02)
            settled = list(exits)
            if quit_again:
                await pilot.press("q")
                await F._settle(pilot)
            return (before, settled, list(exits), list(store.writes),
                    [n[0] for n in notes])

        return _boot(store, scenario, initial_tick=False)

    def test_a_second_queued_step_needs_its_own_quit(self):
        """Third review: Right, Quit, Right, Quit with the first read held
        quit with two steps queued and nothing written."""
        before, settled, _f, writes, notes = self._queued_then(
            ["shift+right", "q"])
        self.assertEqual(before, [], "quit with the queued steps dropped")
        self.assertIn("Quit cancelled — the filter changed", notes)
        self.assertEqual(writes, ["REVIEW"])       # PLAN + 2
        self.assertEqual(settled, [1])

    def test_a_reversed_queued_step_cancels_the_quit_cleanly(self):
        """Third review: Right, Quit, Left nets to no change. The quit was
        cancelled by the Left — it neither quits nor reports a failed share —
        and the next Quit has nothing to wait for."""
        before, settled, final, writes, notes = self._queued_then(
            ["shift+left"], quit_again=True)
        self.assertEqual((before, settled), ([], []))
        self.assertEqual(writes, [])
        self.assertFalse([n for n in notes if "quit anyway" in n], notes)
        self.assertEqual(final, [1])

    def test_a_keypress_during_the_wait_cancels_it(self):
        """Third review: a quit waiting on change 1 must not exit because
        change 1 landed when change 2, requested after it, failed."""
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            exits = []
            app.exit = lambda *a, **kw: exits.append(1)
            store.set_gate = asyncio.Event()
            store.set_rcs = [0, 1]                  # write 1 lands, 2 fails
            await pilot.press("shift+right", "q", "shift+right")
            await F._settle(pilot)
            store.set_gate.set()
            await _drain(app, pilot)
            for _ in range(20):
                await asyncio.sleep(0.02)
            return list(exits), list(store.writes), [n[0] for n in notes]

        exits, writes, notes = _boot(store, scenario)
        self.assertEqual(writes, ["IMPLEMENT"])
        self.assertEqual(exits, [], "quit although the newest change failed")
        self.assertIn("Quit cancelled — the filter changed", notes)

    def test_quit_requires_the_newest_change_to_be_shared(self):
        """Two changes made BEFORE Quit: the first lands, the newest fails —
        the wait must report it, not exit."""
        store = OptionStore("PLAN")

        async def scenario(app, pilot, notes):
            exits = []
            app.exit = lambda *a, **kw: exits.append(1)
            # Change 1 lands in a run of its own, so the publisher HAS
            # recorded a successful write when change 2 fails.
            await pilot.press("shift+right")
            await _drain(app, pilot)
            store.set_gate = asyncio.Event()
            store.set_rcs = [1]
            await pilot.press("shift+right", "q")
            await F._settle(pilot)
            store.set_gate.set()
            await _drain(app, pilot)
            for _ in range(20):
                await asyncio.sleep(0.02)
            return (list(exits), list(store.writes),
                    [n[0] for n in notes if "quit anyway" in n[0]])

        exits, writes, warns = _boot(store, scenario)
        self.assertEqual(writes, ["IMPLEMENT"])
        self.assertEqual(exits, [])
        self.assertEqual(len(warns), 1)

    def test_q_with_nothing_in_flight_quits_at_once(self):
        store = OptionStore()

        async def scenario(app, pilot, notes):
            exits = []
            app.exit = lambda *a, **kw: exits.append(1)
            await pilot.press("q")
            return exits

        self.assertEqual(_boot(store, scenario), [1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
