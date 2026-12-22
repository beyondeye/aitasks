"""Minimonitor status/phase filter and project jump (t2217).

Two features share this module because they share one fixture — the REAL
`MiniMonitorApp` with only its tmux-facing data sources stubbed (the
`_RefreshHost` pattern of tests/test_minimonitor_scroll_preservation.py), so
`_refresh_data`, `_build_list_entries`, the scroll lock, `_rebuild_pane_list` and
the restore all run for real.

* **shift+left / shift+right** cycle `_status_filter` through
  `all → active → PLAN → IMPLEMENT → REVIEW → POSTIMPL → DONE → inactive →
  starred → all`
  (t2418 merged the old `P` toggle into `active` / `inactive`; t2427 added
  `starred`, exercised against a real marks store in `StarredFilterTests`). A filter change
  is NAVIGATION, not a passive refresh: `FilterTransitionTests` drives two
  disjoint, overflowing result sets and pins that the first result is selected
  AND on screen. `test_the_passive_restore_alone_loses_the_selection` is the
  negative control — with the navigation path patched out, the very same
  scenario leaves the selected card outside the viewport (the defect the review
  of the plan found: `_restore_list_scroll` falls back to `max_scroll_y` when no
  anchor survives, and `_restore_focus` never scrolls).
* **shift+up / shift+down** scroll the previous / next project's session group
  to the top. `JumpVersusRestoreTests` is the plan's post-phase risk
  mitigation: a jump while a restore is pending must retire it, and its
  negative control forces the jump through `force=True` (the restore's own
  bypass) to prove the case discriminates.

Run: python3 tests/test_minimonitor_filter_and_jump.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))

# Nothing here may touch the pane the suite runs in (t1240): with TMUX unset the
# app's on_mount takes its "Not inside tmux" early return, so no refresh timer.
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from textual.binding import Binding  # noqa: E402

from monitor import minimonitor_app as mm  # noqa: E402
from monitor.monitor_core import PaneCategory  # noqa: E402
import workflow_phase  # noqa: E402

TmuxControlState = mm.TmuxControlState


def _snap(pane_id, *, session="s1", index="2", task=None, parked=False,
          frozen=False, category=PaneCategory.AGENT):
    pane = SimpleNamespace(
        pane_id=pane_id,
        session_name=session,
        window_index=index,
        pane_index="0",
        window_name=f"agent-pick-{task or index}",
        category=category,
        current_command="python",
    )
    return SimpleNamespace(
        pane=pane, is_idle=False, idle_seconds=0.0, parked=parked,
        frozen=frozen, frozen_record_id="", frozen_sitrep="", content="", awaiting_input=False,
        awaiting_input_kind="", agent_key="", _task=task,
    )


async def _async_empty_mapping():
    return {}


async def _settle(pilot, frames=12):
    for _ in range(frames):
        await pilot.pause()


class _Host(mm.MiniMonitorApp):
    """The real app, data sources stubbed (see the module docstring).

    ``phases`` maps a task id to the phase its agent reports; a pane whose
    task is absent from it resolves UNKNOWN. ``phase_calls`` counts every
    `_phase_for_snap` call, for the once-per-tick pin.
    """

    # Wall-clock out of the fixture (t1774): the fail-safe would otherwise
    # race the restore under a loaded pool.
    _SCROLL_LOCK_TIMEOUT = 3600.0
    _IN_PLACE_LIST_UPDATES = False

    def __init__(self, snaps, phases=None) -> None:
        super().__init__(session="s1", project_root=REPO_ROOT)
        self.snaps = list(snaps)
        self.phases = dict(phases or {})
        self.phase_calls = 0
        self._monitor = SimpleNamespace(
            multi_session=True,
            capture_all_async=self._capture_all_async,
            get_session_to_project_mapping_async=_async_empty_mapping,
            get_compare_mode=lambda pid: "stripped",
            is_compare_mode_overridden=lambda pid: False,
            get_shadow_snapshot=lambda pid: None,
            control_state=lambda: TmuxControlState.CONNECTED,
        )
        by_pane = {s.pane.pane_id: s for s in self.snaps}
        self.info_calls = 0

        def get_task_info(t, s=None):
            # Production's cache hit still stats the task file once per call.
            self.info_calls += 1
            return SimpleNamespace(title=f"task {t}", task_file_abs="")

        self._task_cache = SimpleNamespace(
            get_task_id=lambda w: None,
            get_task_id_for_pane=lambda p: by_pane[p.pane_id]._task,
            get_task_info=get_task_info,
            update_session_mapping=lambda m: None,
        )
        self._gate_cache = SimpleNamespace(summary_for=lambda i: None,
                                           clear=lambda: None)

    async def _capture_all_async(self):
        return {s.pane.pane_id: s for s in self.snaps}

    def _phase_for_snap(self, snap, info):
        self.phase_calls += 1
        return workflow_phase.PhaseSignal(
            phase=self.phases.get(snap._task, "UNKNOWN"))

    # Tmux-facing no-ops.
    def _refresh_marks(self): return None
    def _compute_completion(self): return {}
    async def _update_own_window_info(self): return None
    async def _check_auto_close(self): return None
    def _find_own_window_snapshot(self): return None
    async def _maybe_offer_concerns(self): return None
    async def _maybe_build_own_agent_panel(self): return None
    def _refresh_own_live_state(self): return None
    def _is_marked(self, snap): return False
    def _mark_kind(self, snap): return mm.agent_marks.KIND_NONE


def _run(snaps, scenario, *, phases=None, size=(40, 14), multi=True):
    async def go():
        app = _Host(snaps, phases)
        app._multi_session = multi
        async with app.run_test(size=size) as pilot:
            await app._refresh_data()
            await _settle(pilot)
            return await scenario(app, pilot)
    return asyncio.run(go())


async def _focus_first(app, pilot):
    """Focus the list's first card and let the deferred focus land."""
    list(_container(app).query(mm.MiniPaneCard))[0].focus(scroll_visible=False)
    await _settle(pilot, 3)


def _listed(app) -> list[str]:
    return [e.key for e in app._build_list_entries() if e.kind == "card"]


def _container(app):
    return app.query_one("#mini-pane-list", mm.MiniPaneList)


def _visible(container, card) -> bool:
    top = container.scroll_y
    region = card.virtual_region
    return region.y >= top and region.bottom <= top + container.size.height


#: One of each kind the filter distinguishes.
MIXED = [
    _snap("%plan", index="2", task="11"),
    _snap("%impl", index="3", task="12"),
    _snap("%post", index="4", task="13"),
    _snap("%review", index="11", task="18"),
    _snap("%unk", index="5", task="14"),
    _snap("%notask", index="6"),
    _snap("%parked", index="7", task="15", parked=True),
    _snap("%frozen", index="8", task="16", frozen=True),
    _snap("%both", index="9", task="17", parked=True, frozen=True),
    _snap("%shell", index="10", category=PaneCategory.OTHER),
]
MIXED_PHASES = {"11": "PLAN", "12": "IMPLEMENT", "13": "POSTIMPL",
                "18": "REVIEW"}


class FilterCycleTests(unittest.TestCase):
    def test_cycle_wraps_both_ways(self):
        async def scenario(app, pilot):
            seen = []
            for _ in range(len(mm._STATUS_FILTERS)):
                await pilot.press("shift+right")
                seen.append(app._status_filter)
            back = []
            await pilot.press("shift+left")
            back.append(app._status_filter)
            return seen, back

        seen, back = _run(MIXED, scenario, phases=MIXED_PHASES)
        self.assertEqual(
            seen, ["active", "PLAN", "IMPLEMENT", "REVIEW", "POSTIMPL",
                   "DONE", "inactive", "starred", "all"])
        self.assertEqual(back, ["starred"], "shift+left from `all` must wrap")


class SharedFilterReviewStopTests(unittest.TestCase):
    """The REVIEW stop across versions on one tmux server."""

    def test_review_is_a_valid_shared_stop(self):
        self.assertEqual(mm._validate_shared_filter("REVIEW"), "REVIEW")
        self.assertEqual(mm._validate_shared_filter(" REVIEW\t"), "REVIEW")

    def test_an_older_peer_reads_review_as_all(self):
        """A minimonitor that predates the stop validates it to `all` — it
        shows more, never fewer."""
        old = tuple(f for f in mm._STATUS_FILTERS if f != "REVIEW")
        with mock.patch.object(mm, "_STATUS_FILTERS", old):
            self.assertEqual(mm._validate_shared_filter("REVIEW"), "all")

    def test_the_filter_is_published_only_from_the_step(self):
        """So a peer's fallback to `all` is never written back to the server:
        the only publish of the shared filter is the keypress step."""
        import inspect
        src = inspect.getsource(mm)
        self.assertEqual(src.count("_filter_share.publish("), 1)
        self.assertIn("_filter_share.publish(",
                      inspect.getsource(mm.MiniMonitorApp._step_status_filter))


class FilterSelectionTests(unittest.TestCase):
    """What each stop lists, on `_build_list_entries` directly."""

    def _listing(self, status_filter, hide_inactive=False):
        async def scenario(app, pilot):
            app._hide_inactive = hide_inactive
            app._status_filter = status_filter
            return _listed(app), app._build_list_entries()
        return _run(MIXED, scenario, phases=MIXED_PHASES)

    def test_each_phase_stop_lists_only_matching_live_agents(self):
        # Exact match per stop: an agent at its review (REVIEW) is
        # listed under REVIEW only — not under IMPLEMENT, its stage.
        for status_filter, expected in (("PLAN", ["%plan"]),
                                        ("IMPLEMENT", ["%impl"]),
                                        ("REVIEW", ["%review"]),
                                        ("POSTIMPL", ["%post"])):
            with self.subTest(status_filter=status_filter):
                self.assertEqual(self._listing(status_filter)[0], expected)

    def test_unknown_and_taskless_agents_match_no_phase(self):
        for status_filter in ("PLAN", "IMPLEMENT", "REVIEW", "POSTIMPL"):
            listed = self._listing(status_filter)[0]
            self.assertNotIn("%unk", listed)
            self.assertNotIn("%notask", listed)

    def test_inactive_lists_parked_and_frozen_together(self):
        """One stop for both states (t2418); a pane that is both is listed
        once, and its card still renders `frozen`."""
        listed, entries = self._listing("inactive")
        self.assertEqual(listed, ["%parked", "%frozen", "%both"])
        both = next(e for e in entries if e.kind == "card" and e.key == "%both")
        self.assertIn("frozen", both.text.plain if hasattr(both.text, "plain")
                      else str(both.text))

    def test_active_lists_every_live_agent_and_the_other_section(self):
        """`active` = neither parked nor frozen, and it keeps the OTHER
        section, as the old `P`-hidden view did."""
        listed, entries = self._listing("active")
        # Agents sort by window name; the OTHER section always comes last.
        self.assertEqual(sorted(listed[:-1]),
                         sorted(["%plan", "%impl", "%post", "%review", "%unk",
                                 "%notask"]))
        self.assertEqual(listed[-1], "%shell")
        self.assertTrue(any(e.kind == "header" for e in entries),
                        "the `other (N)` header vanished under `active`")

    def test_phase_stops_hide_inactive_rows(self):
        for status_filter in ("PLAN", "IMPLEMENT", "REVIEW", "POSTIMPL",
                              "DONE"):
            with self.subTest(status_filter=status_filter):
                listed = self._listing(status_filter)[0]
                for pane in ("%parked", "%frozen", "%both"):
                    self.assertNotIn(pane, listed)

    def test_the_mixins_P_state_is_ignored(self):
        """The minimonitor has no `P` (t2418): a `_hide_inactive` left set
        (e.g. by a stray action call) must not hide anything here."""
        for status_filter in mm._STATUS_FILTERS:
            with self.subTest(status_filter=status_filter):
                self.assertEqual(
                    self._listing(status_filter, hide_inactive=True)[0],
                    self._listing(status_filter)[0])
        listed = self._listing("all", hide_inactive=True)[0]
        self.assertIn("%parked", listed)
        self.assertIn("%frozen", listed)
        self.assertIn("%shell", listed)   # OTHER section under `all`

    def test_other_section_hidden_outside_all_and_active(self):
        hiding = [f for f in mm._STATUS_FILTERS
                  if f not in mm._OTHER_PANE_FILTERS]
        self.assertEqual(hiding,
                         ["PLAN", "IMPLEMENT", "REVIEW", "POSTIMPL", "DONE",
                          "inactive", "starred"])
        for status_filter in hiding:
            with self.subTest(status_filter=status_filter):
                listed, entries = self._listing(status_filter)
                self.assertNotIn("%shell", listed)
                self.assertFalse(
                    any(e.kind == "header" for e in entries),
                    "the `other (N)` header survived a filter")

    def test_phase_is_computed_once_per_live_agent_per_build(self):
        async def scenario(app, pilot):
            counts = []
            for status_filter in ("all", "IMPLEMENT"):
                app._status_filter = status_filter
                app.phase_calls = 0
                app._build_list_entries()
                counts.append(app.phase_calls)
            return counts
        counts = _run(MIXED, scenario, phases=MIXED_PHASES)
        # Five live agents carry a task (%plan %impl %post %review %unk);
        # %notask has none, parked/frozen rows are never captured. Under `all`
        # the card text reuses the filter's value rather than computing it again.
        self.assertEqual(counts, [5, 5])

    def test_task_info_is_resolved_once_per_live_agent_per_build(self):
        """Review finding: the card reuses the filter's task info, so a
        displayed agent costs ONE task-file stat per tick, not two."""
        async def scenario(app, pilot):
            app._status_filter = "all"
            app.info_calls = 0
            entries = app._build_list_entries()
            texts = {e.key: e.text for e in entries if e.kind == "card"}
            return app.info_calls, texts

        calls, texts = _run(MIXED, scenario, phases=MIXED_PHASES)
        # Live task-bearing agents: %plan %impl %post %review %unk. The two
        # frozen rows (%frozen, %both) resolve their title in the frozen branch,
        # as before.
        self.assertEqual(calls, 5 + 2)
        self.assertIn("task 12", texts["%impl"], "the reused info lost the title")
        self.assertIn("IMPLEMENT", texts["%impl"], "the reused phase was lost")


# ---------------------------------------------------------------------------
# The `starred` stop (t2427), against a REAL marks store
# ---------------------------------------------------------------------------

agent_marks = mm.agent_marks


def _set_mark(store: Path, root: Path, window: str, kind: str) -> None:
    """Write ``kind`` for ``(root, window)`` in ONE `dump` (atomic replace).

    Walks the store's own cycle (unmarked → ★ → P → unmarked) in memory, so
    un-starring never leaves a transient parked mark on disk.
    """
    mf = agent_marks.load(store)
    key = agent_marks.mark_key(root, window)
    for _ in range(3):
        if agent_marks.visible_marks(mf).get(key, agent_marks.KIND_NONE) == kind:
            break
        agent_marks.cycle(mf, root, window)
    assert agent_marks.visible_marks(mf).get(key, agent_marks.KIND_NONE) == kind
    agent_marks.dump(mf, store)


class _MarkHost(_Host):
    """`_Host` with the marks side made real (review of the t2427 plan).

    `_Host` stubs `_mark_kind` / `_is_marked` / `_refresh_marks`; here they are
    the production methods over a real `MarksView` on a temp store, and the
    session→root map comes through the real `_set_session_root_map` call in
    `_refresh_data`. Session `s1` maps to ``root``; any other session has no
    root, so its marks must read as unmarked (fail-closed).
    """

    def __init__(self, snaps, phases=None, *, store: Path, root: Path) -> None:
        super().__init__(snaps, phases)
        self._marks_view = agent_marks.MarksView(store)

        async def mapping():
            return {"s1": str(root)}

        self._monitor.get_session_to_project_mapping_async = mapping

    def _refresh_marks(self):
        return mm.MiniMonitorApp._refresh_marks(self)

    def _mark_kind(self, snap):
        return mm.MiniMonitorApp._mark_kind(self, snap)

    def _is_marked(self, snap):
        return mm.MiniMonitorApp._is_marked(self, snap)


def _win(task):
    return f"agent-pick-{task}"


def _text(entry) -> str:
    return entry.text.plain if hasattr(entry.text, "plain") else str(entry.text)


def _mounted(app) -> list[str]:
    return [c.pane_id for c in _container(app).query(mm.MiniPaneCard)]


class StarredFilterTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = self.tmp / "marks.json"
        self.root = self.tmp / "proj"
        self.root.mkdir()

    def star(self, task, kind=agent_marks.KIND_PRIORITY):
        _set_mark(self.store, self.root, _win(task), kind)

    def run_app(self, snaps, scenario, *, phases=None, in_place=False):
        async def go():
            app = _MarkHost(snaps, phases, store=self.store, root=self.root)
            app._multi_session = True
            if in_place:
                app._IN_PLACE_LIST_UPDATES = True
            async with app.run_test(size=(40, 30)) as pilot:
                await app._refresh_data()
                await _settle(pilot)
                app._status_filter = "starred"
                await app._refresh_data()
                await _settle(pilot)
                return await scenario(app, pilot)
        return asyncio.run(go())

    def listing(self, snaps, *, phases=None):
        async def scenario(app, pilot):
            entries = app._build_list_entries()
            return ([e.key for e in entries if e.kind == "card"], entries)
        return self.run_app(snaps, scenario, phases=phases)

    def test_a_starred_live_agent_is_listed_with_its_phase(self):
        self.star("12")
        listed, entries = self.listing(
            [_snap("%impl", index="3", task="12"),
             _snap("%plain", index="4", task="13")],
            phases={"12": "IMPLEMENT", "13": "IMPLEMENT"})
        self.assertEqual(listed, ["%impl"])
        card = next(e for e in entries if e.key == "%impl")
        self.assertIn("IMPLEMENT", _text(card), "the live row lost its phase")

    def test_frozen_starred_agents_are_listed_and_render_frozen(self):
        """Frozen wins, as everywhere: a frozen snapshot — with or without a
        parked flag — stays listed under `starred`."""
        self.star("16")
        self.star("17")
        listed, entries = self.listing(
            [_snap("%frozen", index="8", task="16", frozen=True),
             _snap("%both", index="9", task="17", parked=True, frozen=True)])
        self.assertEqual(listed, ["%frozen", "%both"])
        for key in listed:
            card = next(e for e in entries if e.key == key)
            self.assertIn("frozen", _text(card))

    def test_parked_and_unmarked_agents_are_hidden(self):
        self.star("15", agent_marks.KIND_PARKED)
        self.star("12")
        snaps = [_snap("%parked", index="7", task="15"),
                 _snap("%plain", index="4", task="13"),
                 _snap("%impl", index="3", task="12")]
        self.assertEqual(self.listing(snaps)[0], ["%impl"])

        # Negative control: with every pane reading ★ the same two panes are
        # listed, so the assertion above is the mark check doing the hiding.
        with mock.patch.object(_MarkHost, "_mark_kind",
                               lambda self, snap: agent_marks.KIND_PRIORITY):
            listed = self.listing(snaps)[0]
        self.assertIn("%plain", listed)

    def test_a_stale_parked_snapshot_waits_for_its_live_capture(self):
        """Review finding (t2427 plan): the mark reads ★ but the projection
        still holds the parked placeholder. It must not be listed as a parked
        card; it joins on the tick its live snapshot arrives."""
        self.star("15")
        stale = _snap("%stale", index="7", task="15", parked=True)

        async def scenario(app, pilot):
            snap = app._snapshots["%stale"]
            kind = app._mark_kind(snap)
            hidden = [e.key for e in app._build_list_entries()
                      if e.kind == "card"]
            # Control: the very same snapshot IS in the list under `all`, and
            # renders as a parked card — so only the starred guard hides it.
            app._status_filter = "all"
            under_all = {e.key: _text(e) for e in app._build_list_entries()
                         if e.kind == "card"}
            app._status_filter = "starred"
            # The live capture arrives.
            app.snaps = [_snap("%stale", index="7", task="15")]
            await app._refresh_data()
            await _settle(pilot)
            fresh = {e.key: _text(e) for e in app._build_list_entries()
                     if e.kind == "card"}
            return kind, hidden, under_all, fresh, _mounted(app)

        kind, hidden, under_all, fresh, mounted = self.run_app(
            [stale], scenario, phases={"15": "PLAN"})
        self.assertEqual(kind, agent_marks.KIND_PRIORITY,
                         "the scenario needs the mark to already read ★")
        self.assertEqual(hidden, [])
        self.assertIn("parked", under_all["%stale"])
        self.assertEqual(list(fresh), ["%stale"])
        self.assertNotIn("parked", fresh["%stale"])
        self.assertIn("PLAN", fresh["%stale"])
        self.assertEqual(mounted, ["%stale"])

    def test_a_parked_placeholder_costs_no_mark_lookup(self):
        """Review finding: the parked guard runs before `_mark_kind` (which
        resolves project paths), so a hidden placeholder is never looked up."""
        self.star("15")
        self.star("12")

        async def scenario(app, pilot):
            seen = []
            real = app._mark_kind

            def counting(snap):
                seen.append(snap.pane.pane_id)
                return real(snap)

            app._mark_kind = counting
            listed = [e.key for e in app._build_list_entries()
                      if e.kind == "card"]
            return listed, seen

        listed, seen = self.run_app(
            [_snap("%stale", index="7", task="15", parked=True),
             _snap("%impl", index="3", task="12")], scenario)
        self.assertEqual(listed, ["%impl"])
        self.assertNotIn("%stale", seen)
        self.assertIn("%impl", seen)

    def test_other_panes_are_hidden_even_when_their_window_is_starred(self):
        self.star("x")
        self.star("12")
        listed, entries = self.listing(
            [_snap("%shell", index="10", task="x", category=PaneCategory.OTHER),
             _snap("%impl", index="3", task="12")])
        self.assertEqual(listed, ["%impl"])
        self.assertFalse(any(e.kind == "header" for e in entries))

    def test_an_unresolvable_root_reads_unmarked(self):
        """Fail-closed: a starred window name in a session with no project
        root is not starred here."""
        self.star("12")
        listed = self.listing(
            [_snap("%elsewhere", session="s9", index="3", task="12"),
             _snap("%impl", index="3", task="12")])[0]
        self.assertEqual(listed, ["%impl"])

    def test_the_phase_is_computed_only_for_live_starred_rows(self):
        self.star("12")
        self.star("16")

        async def scenario(app, pilot):
            app.phase_calls = 0
            app._build_list_entries()
            return app.phase_calls

        calls = self.run_app(
            [_snap("%impl", index="3", task="12"),
             _snap("%frozen", index="8", task="16", frozen=True),
             _snap("%plain", index="4", task="13")],
            scenario, phases={"12": "IMPLEMENT", "13": "PLAN"})
        self.assertEqual(calls, 1)

    def test_the_banner_names_the_stop(self):
        async def scenario(app, pilot):
            return str(app._filter_banner_text())
        banner = self.run_app([_snap("%impl", index="3", task="12")], scenario)
        self.assertTrue(banner.startswith("filter: starred"), banner)

    def _store_change_through_ticks(self, *, in_place=False, stub_refresh=False):
        """Mounted card ids across store writes, each read by a real tick.

        Sets BOTH marks first: subtests share one store, and a previous run
        leaves %b starred and %a not.
        """
        self.star("12")
        self.star("13", agent_marks.KIND_NONE)
        snaps = [_snap("%a", index="3", task="12"),
                 _snap("%b", index="4", task="13")]

        async def scenario(app, pilot):
            if stub_refresh:
                app._refresh_marks = lambda: None
            out = [_mounted(app)]
            stamp = agent_marks.MarksView(self.store)._stat_stamp()
            self.star("13")                       # another monitor stars %b
            self.assertNotEqual(
                agent_marks.MarksView(self.store)._stat_stamp(), stamp,
                "the store write must change the reader's stat stamp")
            await app._refresh_data()
            await _settle(pilot)
            out.append(_mounted(app))
            self.star("12", agent_marks.KIND_NONE)  # and un-stars %a
            await app._refresh_data()
            await _settle(pilot)
            out.append(_mounted(app))
            return out

        return self.run_app(snaps, scenario, in_place=in_place)

    def test_a_store_change_reaches_the_mounted_list_on_the_next_tick(self):
        for in_place in (False, True):
            with self.subTest(in_place=in_place):
                self.assertEqual(
                    self._store_change_through_ticks(in_place=in_place),
                    [["%a"], ["%a", "%b"], ["%b"]])

    def test_control_without_the_tick_reread_the_list_never_changes(self):
        """Negative control: with `_refresh_marks` a no-op the store writes
        never reach the list, so the test above proves the tick re-reads."""
        self.assertEqual(
            self._store_change_through_ticks(stub_refresh=True),
            [["%a"], ["%a"], ["%a"]])


class FilterIndicatorTests(unittest.TestCase):
    def test_hidden_at_all_and_named_otherwise(self):
        async def scenario(app, pilot):
            line = app.query_one("#mini-filter-status")
            out = [(line.display, line.region.height)]
            await pilot.press("shift+right", "shift+right", "shift+right")
            await _settle(pilot)
            out.append((line.display, line.region.height,
                        str(app._filter_banner_text())))
            await pilot.press("shift+left", "shift+left", "shift+left")
            await _settle(pilot)
            out.append((line.display, line.region.height))
            return out

        hidden, shown, again = _run(MIXED, scenario, phases=MIXED_PHASES)
        self.assertEqual(hidden, (False, 0))
        self.assertEqual(shown, (True, 1, "filter: IMPLEMENT  ⇧←→"))
        self.assertEqual(again, (False, 0))

    def test_shows_the_keys_actually_bound(self):
        app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
        app.BINDINGS = [Binding("ctrl+l", "filter_prev", ""),
                        Binding("ctrl+r", "filter_next", "")]
        app._status_filter = "POSTIMPL"
        self.assertEqual(str(app._filter_banner_text()),
                         "filter: POSTIMPL  ^l/^r")
        app._status_filter = "all"
        self.assertEqual(app._filter_banner_text(), "")


# Two DISJOINT result sets, each overflowing a (40, 14) pane on its own: the
# PLAN agents live in s1/s2 and the IMPLEMENT agents in s3/s4, so no PLAN card
# survives into the IMPLEMENT view and no scroll anchor can carry over.
DISJOINT = (
    [_snap(f"%p{i}", session=f"s{1 + i // 4}", index=str(i + 2), task=f"1{i:02d}")
     for i in range(8)]
    + [_snap(f"%i{i}", session=f"s{3 + i // 4}", index=str(i + 20),
             task=f"2{i:02d}") for i in range(8)]
)
DISJOINT_PHASES = {**{f"1{i:02d}": "PLAN" for i in range(8)},
                   **{f"2{i:02d}": "IMPLEMENT" for i in range(8)}}


class FilterTransitionTests(unittest.TestCase):
    """A filter change selects the first result AND shows it (review finding)."""

    async def _to_plan_bottom(self, app, pilot, *, pin):
        await pilot.press("shift+right", "shift+right")  # all -> active -> PLAN
        await app._refresh_data()
        await _settle(pilot)
        container = _container(app)
        if container.max_scroll_y <= 0:
            raise AssertionError("PLAN view does not overflow — vacuous")
        if pin:
            container.anchor()                      # the user's bottom pin
        else:
            container.scroll_to(y=container.max_scroll_y, animate=False,
                                immediate=True, force=True)
        await _settle(pilot)
        return container

    async def _switch(self, app, pilot):
        await pilot.press("shift+right")            # PLAN -> IMPLEMENT
        await app._refresh_data()
        await _settle(pilot, 20)
        container = _container(app)
        if container.max_scroll_y <= 0:
            raise AssertionError("IMPLEMENT view does not overflow — vacuous")
        cards = list(container.query(mm.MiniPaneCard))
        return {
            "focused": getattr(app.focused, "pane_id", None),
            "first": cards[0].pane_id,
            "visible": _visible(container, app.focused)
            if isinstance(app.focused, mm.MiniPaneCard) else False,
            "scroll_y": container.scroll_y,
            "pending": app._pending_scroll_state,
            "locked": app._list_scroll_lock,
            "pinned": container.is_bottom_pinned,
            "nav": app._filter_nav_target,
        }

    #: List height 9 at (40, 20): the first result fits from the top, so the
    #: view lands at 0 with the project's divider in view.
    ROOMY = (40, 20)
    #: List height 3 at (40, 14) with the filter line: divider + a 3-row card
    #: do not fit, so the view lands on the card's own row instead.
    TIGHT = (40, 14)

    def _scenario(self, pin, size=ROOMY):
        async def scenario(app, pilot):
            await self._to_plan_bottom(app, pilot, pin=pin)
            out = await self._switch(app, pilot)
            card = list(_container(app).query(mm.MiniPaneCard))[0]
            out["card_y"] = card.virtual_region.y
            out["list_h"] = _container(app).size.height
            return out
        return _run(DISJOINT, scenario, phases=DISJOINT_PHASES, size=size)

    def _assert_navigated(self, out, expected_scroll=0):
        self.assertEqual(out["focused"], "%i0")
        self.assertEqual(out["first"], "%i0")
        self.assertTrue(out["visible"],
                        f"the selected first result is off-screen: {out}")
        self.assertEqual(out["scroll_y"], expected_scroll)
        self.assertIsNone(out["pending"])
        self.assertFalse(out["locked"])
        self.assertIsNone(out["nav"], "the navigation was never consumed")

    def test_from_a_scrolled_view_the_first_result_is_selected_and_visible(self):
        self._assert_navigated(self._scenario(pin=False))

    def test_a_tight_pane_lands_on_the_card_itself(self):
        out = self._scenario(pin=False, size=self.TIGHT)
        self.assertLess(out["list_h"], out["card_y"] + 3,
                        "fixture fits divider + card — not the tight case")
        self._assert_navigated(out, expected_scroll=out["card_y"])

    def test_from_a_pinned_view_the_pin_is_released(self):
        out = self._scenario(pin=True)
        self._assert_navigated(out)
        self.assertFalse(out["pinned"],
                         "the old view's bottom pin carried into the results")

    def test_the_passive_restore_alone_loses_the_selection(self):
        """NEGATIVE CONTROL: navigation patched out ⇒ the reported defect."""
        with mock.patch.object(_Host, "_consume_filter_navigation",
                               lambda self: False):
            out = self._scenario(pin=False)
        self.assertEqual(out["focused"], "%i0")
        self.assertFalse(
            out["visible"],
            "the passive restore kept the selection visible on its own — this "
            "fixture no longer reproduces the defect the navigation fixes")

    def test_a_tick_built_under_the_old_filter_does_not_consume(self):
        app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
        app._filter_nav_target = "IMPLEMENT"
        app._entries_filter = "PLAN"          # an in-flight tick's entries
        self.assertFalse(app._consume_filter_navigation())
        self.assertEqual(app._filter_nav_target, "IMPLEMENT")
        app._entries_filter = "IMPLEMENT"     # the next tick's entries
        self.assertTrue(app._consume_filter_navigation())
        self.assertIsNone(app._filter_nav_target)
        self.assertFalse(app._consume_filter_navigation(), "consumed twice")

    def test_a_missed_change_re_ticks_once(self):
        app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
        calls = []
        # Off-pump and read-only since t2418 — never `call_later`, whose
        # `scan=True` default would put a peer's change on the input queue.
        app.call_later = lambda fn: self.fail("the re-tick used call_later")
        app._dispatch_filter_refresh = lambda: calls.append(1) or True
        app._filter_nav_target = "IMPLEMENT"
        app._entries_filter = "PLAN"
        app._maybe_retick_for_filter()
        app._maybe_retick_for_filter()
        self.assertEqual(len(calls), 1, "a missed change must re-tick ONCE")
        app._entries_filter = "IMPLEMENT"
        app._filter_retick_for = None
        app._maybe_retick_for_filter()
        self.assertEqual(len(calls), 1, "nothing missed ⇒ no re-tick")


# Three projects (sessions), each overflowing-sized group of four agents.
THREE_PROJECTS = [
    _snap(f"%{s}{i}", session=s, index=str(10 * n + i), task=f"{n}{i}")
    for n, s in enumerate(("a", "b", "c"), start=1) for i in range(4)
]


class ProjectJumpTests(unittest.TestCase):
    @staticmethod
    def _groups(app):
        return [(d, [c.pane_id for c in cards])
                for d, cards in app._agent_groups(_container(app))]

    def test_jump_puts_the_next_divider_on_top_and_selects_its_first_card(self):
        async def scenario(app, pilot):
            groups = self._groups(app)
            await _focus_first(app, pilot)
            await pilot.press("shift+down")
            await _settle(pilot)
            return (groups[1][0].virtual_region.y, _container(app).scroll_y,
                    app.focused.pane_id, groups[1][1][0])

        divider_y, scroll_y, focused, expected = _run(THREE_PROJECTS, scenario)
        self.assertEqual(scroll_y, divider_y)
        self.assertEqual(focused, expected)

    def test_jump_wraps_both_ways(self):
        async def scenario(app, pilot):
            groups = self._groups(app)
            firsts = [cards[0] for _d, cards in groups]
            await _focus_first(app, pilot)
            seen = []
            for key in ("shift+up", "shift+down", "shift+down", "shift+down",
                        "shift+down"):
                await pilot.press(key)
                await _settle(pilot, 4)
                seen.append(app.focused.pane_id)
            return firsts, seen

        firsts, seen = _run(THREE_PROJECTS, scenario)
        a, b, c = firsts
        # From a: up wraps to c; then down walks c -> a -> b -> c.
        self.assertEqual(seen, [c, a, b, c, a])

    def test_current_group_comes_from_the_viewport_when_nothing_is_focused(self):
        async def scenario(app, pilot):
            groups = self._groups(app)
            container = _container(app)
            app.set_focus(None)
            container.scroll_to(y=groups[1][0].virtual_region.y, animate=False,
                                immediate=True, force=True)
            await _settle(pilot, 4)
            await pilot.press("shift+down")
            await _settle(pilot)
            return app.focused.pane_id, groups[2][1][0]

        focused, expected = _run(THREE_PROJECTS, scenario)
        self.assertEqual(focused, expected)

    def test_no_op_when_the_list_fits(self):
        async def scenario(app, pilot):
            container = _container(app)
            if container.max_scroll_y > 0:
                raise AssertionError("fixture overflows — not the fits case")
            await _focus_first(app, pilot)
            before = (container.scroll_y, app.focused.pane_id)
            await pilot.press("shift+down")
            await _settle(pilot)
            return before, (container.scroll_y, app.focused.pane_id)

        small = [_snap("%a0", session="a", index="1", task="1"),
                 _snap("%b0", session="b", index="2", task="2")]
        before, after = _run(small, scenario, size=(40, 40))
        self.assertEqual(before, after)

    def test_no_op_in_single_session_mode(self):
        async def scenario(app, pilot):
            container = _container(app)
            self.assertGreater(container.max_scroll_y, 0)
            self.assertEqual(app._agent_groups(container), [])
            await _focus_first(app, pilot)
            before = (container.scroll_y, app.focused.pane_id)
            await pilot.press("shift+down")
            await _settle(pilot)
            return before, (container.scroll_y, app.focused.pane_id)

        # Single-session mode lists only this minimonitor's own session.
        own = [_snap(f"%s{i}", session="s1", index=str(i + 2), task=f"9{i}")
               for i in range(12)]
        before, after = _run(own, scenario, multi=False)
        self.assertEqual(before, after)


class JumpVersusRestoreTests(unittest.TestCase):
    """Post-phase risk mitigation `jump_restore_regression_test` (t2217)."""

    def _pending_restore_scenario(self, app, pilot):
        async def scenario():
            container = _container(app)
            groups = self._groups(app)
            await _focus_first(app, pilot)
            # A restore armed by a tick, aimed at the bottom of the list, not
            # yet run — exactly the state a keypress can land in.
            last = list(container.query(mm.MiniPaneCard))[-1]
            app._pending_scroll_state = (False, last.pane_id, 0, [last.pane_id])
            gen = app._scroll_restore_gen = app._scroll_restore_gen + 1
            app._list_scroll_lock = True
            await pilot.press("shift+down")
            await _settle(pilot, 4)
            # The late restore now runs, as a queued callback would.
            app._restore_list_scroll(gen, 0)
            await _settle(pilot)
            return (container.scroll_y, groups[1][0].virtual_region.y,
                    app._pending_scroll_state, app._list_scroll_lock)
        return scenario()

    @staticmethod
    def _groups(app):
        return ProjectJumpTests._groups(app)

    def test_a_jump_retires_a_pending_restore(self):
        async def scenario(app, pilot):
            return await self._pending_restore_scenario(app, pilot)

        scroll_y, divider_y, pending, locked = _run(THREE_PROJECTS, scenario)
        self.assertEqual(scroll_y, divider_y,
                         "the late restore overwrote the user's jump")
        self.assertIsNone(pending)
        self.assertFalse(locked)

    def test_a_forced_jump_would_be_overwritten(self):
        """NEGATIVE CONTROL: the restore's own bypass does not retire it."""
        real = mm.MiniPaneList.scroll_to

        def forced(self, *args, **kwargs):
            kwargs["force"] = True
            return real(self, *args, **kwargs)

        async def scenario(app, pilot):
            with mock.patch.object(mm.MiniPaneList, "scroll_to", forced):
                return await self._pending_restore_scenario(app, pilot)

        scroll_y, divider_y, _pending, _locked = _run(THREE_PROJECTS, scenario)
        self.assertNotEqual(
            scroll_y, divider_y,
            "a forced jump survived the late restore — the retirement case "
            "above does not discriminate")

    def test_a_jump_releases_the_bottom_pin(self):
        async def scenario(app, pilot):
            container = _container(app)
            container.anchor()
            await _settle(pilot, 4)
            pinned_before = container.is_bottom_pinned
            await _focus_first(app, pilot)
            await pilot.press("shift+up")
            await _settle(pilot)
            return pinned_before, container.is_bottom_pinned

        before, after = _run(THREE_PROJECTS, scenario)
        self.assertTrue(before, "fixture never pinned")
        self.assertFalse(after, "the jump left the list pinned to the bottom")


if __name__ == "__main__":
    unittest.main()
