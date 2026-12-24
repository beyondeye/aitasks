"""Tests for the shadow-agent status glyph in monitor/minimonitor (t1133).

Covers the discovery parse split (shadow panes returned separately, agent list
unchanged), the cache-boundary invariant (shadow panes never enter
``_pane_cache`` — applink's ``get_pane``/``capture_pane`` stay shadow-blind),
the offloaded shadow classification (golden equivalence vs a direct
synchronous ``classify_content``), lifecycle/staleness semantics, the
duplicate-shadow newest-wins rule, generation-guarded supersession (with a
negative control), and row-level rendering in BOTH TUIs (plain-text order +
markup color proof — ``.plain`` alone cannot prove color).

All ordering is deterministic through the injectable ``_run_offloaded`` seam —
no sleep-based timing (per ``aidocs/framework/testing_conventions.md``).
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))

# Belt-and-braces for t1240: MonitorApp only renames its tmux window when
# constructed with rename_window=True (production launcher), but scrub the
# ambient tmux env too so on_mount takes the deterministic not-inside-tmux
# path regardless of where the suite runs.
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from rich.text import Text  # noqa: E402

from monitor.minimonitor_app import MiniMonitorApp  # noqa: E402
from monitor.monitor_app import MonitorApp  # noqa: E402
from monitor.monitor_core import (  # noqa: E402
    COMPARE_MODE_STRIPPED,
    PaneCategory,
    PaneSnapshot,
    TmuxMonitor,
    TmuxPaneInfo,
    classify_content,
)
from monitor.monitor_shared import (  # noqa: E402
    SHADOW_GLYPH,
    format_shadow_glyph,
    format_state_dot,
)
from monitor.prompt_patterns import all_patterns  # noqa: E402

# Real claude prompt wording (matches the `claude_proceed` pattern) so the
# golden-equivalence test exercises a genuine `all_patterns()` entry.
_PROMPT_CONTENT = "some output\nDo you want to proceed?\n> "
_ACTIVE_CONTENT = "agent output line\nworking..."


def _pane(
    pane_id: str,
    window_name: str = "agent-1",
    category: PaneCategory = PaneCategory.AGENT,
    shadow_target: str = "",
) -> TmuxPaneInfo:
    idx = int(pane_id.lstrip("%"))
    return TmuxPaneInfo(
        window_index=str(idx), window_name=window_name, pane_index="0",
        pane_id=pane_id, pane_pid=1000 + idx, current_command="bash",
        width=80, height=24, category=category, session_name="demo",
        shadow_target=shadow_target,
        # As discovery reports a shadow with no auto-recheck loop armed.
        shadow_loop="" if shadow_target else None,
    )


async def _sync_offloaded(fn):
    """Run the offloaded fn synchronously (deterministic seam override)."""
    return fn()


def _make_monitor(panes, shadows, content, *, patterns=None, idle_threshold=5.0):
    """A TmuxMonitor wired to scripted panes/shadows/content, no real tmux.

    Mirrors ``test_monitor_finalize_offload._make_monitor``, extended with a
    scripted shadow list. Agent panes go into ``_pane_cache`` (as the real
    ``_parse_list_panes`` does); shadow panes deliberately do NOT
    (cache-boundary invariant).
    """
    mon = TmuxMonitor(
        session="demo", all_sessions=False, agent_prefixes=["agent-"],
        prompt_patterns=all_patterns() if patterns is None else patterns,
        idle_threshold=idle_threshold,
    )
    mon._run_offloaded = _sync_offloaded
    for p in panes:
        mon._pane_cache[p.pane_id] = p

    async def discover_with_shadows(*, enum_sink=None):
        # Accepts the real seam's enumeration sink (t1326).
        if enum_sink is not None:
            enum_sink.append(frozenset(
                p.session_name for p in list(panes) + list(shadows)
                if p.session_name))
        return list(panes), list(shadows)

    async def cap_content(pane_id, capture_lines=None, pane=None):
        if pane_id not in content:
            return None
        if pane is None:
            pane = mon._pane_cache.get(pane_id)
        if pane is None:
            return None
        return pane, content[pane_id]

    mon.discover_panes_with_shadows_async = discover_with_shadows
    mon.capture_pane_content_async = cap_content
    return mon


def _list_panes_line(
    pane_id: str, window_name: str, *, shadow_target: str = "", pid: int = 99999999,
    monitor_kind: str = "",
) -> str:
    """`_LIST_PANES_FORMAT` order, 15 fields (t1705_4 appended the frozen block).

    Built at the CURRENT arity rather than a legacy one. 9/10/11 all still parse
    (`_LIST_PANES_ARITIES`), so a builder left behind would keep passing while
    exercising a shape production no longer emits — the vacuous-pass hazard
    `tests/test_list_panes_arity_characterization.py` exists to name.
    """
    idx = pane_id.lstrip("%")
    return "\t".join([
        idx, window_name, "0", pane_id, str(pid), "bash", "80", "24",
        shadow_target, "0", monitor_kind,
        "", "", "", "0",   # @aitask_frozen, @aitask_record, ready, pane_dead
    ])


class ParseSplitTests(unittest.TestCase):
    """`_parse_list_panes` returns (agents, shadows); agent list unchanged."""

    def _mon(self):
        return TmuxMonitor(
            session="demo", all_sessions=False, agent_prefixes=["agent-"],
            prompt_patterns=[],
        )

    def test_shadow_split_and_negative_control(self):
        mon = self._mon()
        stdout = "\n".join([
            _list_panes_line("%1", "agent-t42"),
            _list_panes_line("%9", "agent-t42", shadow_target="%1"),
            _list_panes_line("%3", "editor"),
        ])
        panes, shadows = mon._parse_list_panes(stdout, "demo")

        # Negative control: the agent-facing list is exactly what the
        # pre-t1133 parse returned — the shadow pane is still excluded.
        self.assertEqual([p.pane_id for p in panes], ["%1", "%3"])
        self.assertTrue(all(p.shadow_target == "" for p in panes))

        # The shadow comes back separately, AGENT-classified, target recorded.
        self.assertEqual(len(shadows), 1)
        shadow = shadows[0]
        self.assertEqual(shadow.pane_id, "%9")
        self.assertEqual(shadow.shadow_target, "%1")
        self.assertEqual(shadow.category, PaneCategory.AGENT)

    def test_cache_boundary_only_agents_enter_pane_cache(self):
        mon = self._mon()
        stdout = "\n".join([
            _list_panes_line("%1", "agent-t42"),
            _list_panes_line("%9", "agent-t42", shadow_target="%1"),
        ])
        mon._parse_list_panes(stdout, "demo")
        self.assertIn("%1", mon._pane_cache)
        self.assertNotIn("%9", mon._pane_cache)


class CacheBoundaryTests(unittest.IsolatedAsyncioTestCase):
    """Cache-backed consumers (applink router/pusher surfaces) stay shadow-blind."""

    async def test_get_pane_and_capture_pane_shadow_blind(self):
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        mon = _make_monitor(
            [agent], [shadow],
            {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT},
        )
        snaps = await mon.capture_all_async()
        self.assertIsNotNone(snaps)
        # Shadow state IS available through the dedicated accessor…
        self.assertIsNotNone(mon.get_shadow_snapshot("%1"))
        # …but every cache-backed surface stays shadow-blind
        # (applink/router.py capture_pane, applink/pusher.py get_pane).
        self.assertNotIn("%9", mon._pane_cache)
        self.assertIsNone(mon.get_pane("%9"))
        self.assertIsNone(mon.capture_pane("%9"))

    async def test_pre_marker_race_evicts_stale_cache_entry(self):
        """A pane discovered BEFORE its shadow marker was stamped (the spawner
        sets `@aitask_shadow_target` after the pane exists) gets cached as a
        normal agent on that tick. The next commit that classifies it as a
        shadow must EVICT that entry — `_clean_stale` alone keeps it because
        the shadow id is in the classified keep-set."""
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        mon = _make_monitor(
            [agent], [shadow],
            {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT},
        )
        # Simulate the pre-marker tick: %9 was cached as a normal agent, with
        # idle bookkeeping and a compare-mode override in place.
        pre_marker = _pane("%9")  # no shadow_target yet
        mon._pane_cache["%9"] = pre_marker
        mon._last_content["%9"] = "old"
        mon._compare_mode_overrides["%9"] = "raw"

        snaps = await mon.capture_all_async()
        self.assertIsNotNone(snaps)
        # Cache-backed maps evicted; shadow-blind again.
        self.assertNotIn("%9", mon._pane_cache)
        self.assertIsNone(mon.get_pane("%9"))
        self.assertIsNone(mon.capture_pane("%9"))
        self.assertNotIn("%9", mon._compare_mode_overrides)
        # Idle bookkeeping deliberately kept (shadow idle detection).
        self.assertIn("%9", mon._last_content)
        self.assertIsNotNone(mon.get_shadow_snapshot("%1"))


class ShadowBatchTests(unittest.IsolatedAsyncioTestCase):
    """Offloaded shadow classification == direct synchronous classify_content."""

    async def test_golden_equivalence_prompt_state(self):
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        mon = _make_monitor(
            [agent], [shadow],
            {"%1": _ACTIVE_CONTENT, "%9": _PROMPT_CONTENT},
        )
        snaps = await mon.capture_all_async()
        self.assertIsNotNone(snaps)

        snap = mon.get_shadow_snapshot("%1")
        self.assertIsNotNone(snap)
        # Independent ground truth: classify the same content directly.
        expected = classify_content(
            _PROMPT_CONTENT, COMPARE_MODE_STRIPPED, all_patterns(),
            PaneCategory.AGENT,
        )
        self.assertTrue(expected.awaiting_input)  # sanity: pattern really fires
        self.assertEqual(snap.awaiting_input, expected.awaiting_input)
        self.assertEqual(snap.awaiting_input_kind, expected.awaiting_input_kind)
        self.assertEqual(snap.pane.pane_id, "%9")

    async def test_active_and_idle_states(self):
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        content = {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT}

        # Active: default threshold, first capture ⇒ idle_seconds ≈ 0.
        mon = _make_monitor([agent], [shadow], content)
        await mon.capture_all_async()
        snap = mon.get_shadow_snapshot("%1")
        self.assertFalse(snap.is_idle)
        self.assertFalse(snap.awaiting_input)

        # Idle: negative threshold makes idle_seconds (0) exceed it — the
        # deterministic seam used across the offload tests (no sleeps).
        mon = _make_monitor([agent], [shadow], content, idle_threshold=-1.0)
        await mon.capture_all_async()
        snap = mon.get_shadow_snapshot("%1")
        self.assertTrue(snap.is_idle)

    async def test_agent_snapshots_never_contain_shadow(self):
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        mon = _make_monitor(
            [agent], [shadow],
            {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT},
        )
        snaps = await mon.capture_all_async()
        self.assertEqual(set(snaps), {"%1"})


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_dead_shadow_disappears_and_bookkeeping_cleaned(self):
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        shadows = [shadow]
        content = {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT}
        mon = _make_monitor([agent], shadows, content)

        # Scripted discover reads the mutable `shadows` list each cycle.
        async def discover_with_shadows(*, enum_sink=None):
            if enum_sink is not None:
                enum_sink.append(frozenset(
                    p.session_name for p in [agent] + list(shadows)
                    if p.session_name))
            return [agent], list(shadows)

        mon.discover_panes_with_shadows_async = discover_with_shadows

        await mon.capture_all_async()
        self.assertIsNotNone(mon.get_shadow_snapshot("%1"))
        self.assertIn("%9", mon._last_content)

        shadows.clear()  # shadow pane died
        await mon.capture_all_async()
        self.assertIsNone(mon.get_shadow_snapshot("%1"))
        self.assertNotIn("%9", mon._last_content)  # idle bookkeeping cleaned

    async def test_transient_capture_failure_hides_icon_for_the_tick(self):
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        content = {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT}
        mon = _make_monitor([agent], [shadow], content)

        await mon.capture_all_async()
        self.assertIsNotNone(mon.get_shadow_snapshot("%1"))

        del content["%9"]  # raw fetch fails this tick
        await mon.capture_all_async()
        # Mirrors failed-agent-pane semantics: no entry this tick (hidden),
        # rather than a preserved snapshot with a frozen idle clock.
        self.assertIsNone(mon.get_shadow_snapshot("%1"))

    async def test_sync_capture_all_clears_shadow_state(self):
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        mon = _make_monitor(
            [agent], [shadow],
            {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT},
        )
        await mon.capture_all_async()
        self.assertIsNotNone(mon.get_shadow_snapshot("%1"))

        # A sync cycle produces no shadow info — the map must be cleared
        # (absent, never stale), not left holding the async-path value.
        mon.discover_panes = lambda: []
        mon.capture_all()
        self.assertIsNone(mon.get_shadow_snapshot("%1"))


class DuplicateShadowTests(unittest.IsolatedAsyncioTestCase):
    async def test_newest_shadow_wins(self):
        agent = _pane("%1")
        old_shadow = _pane("%8", shadow_target="%1")
        new_shadow = _pane("%9", shadow_target="%1")
        mon = _make_monitor(
            [agent], [old_shadow, new_shadow],
            {"%1": _ACTIVE_CONTENT, "%8": _ACTIVE_CONTENT,
             "%9": _ACTIVE_CONTENT},
        )
        await mon.capture_all_async()
        snap = mon.get_shadow_snapshot("%1")
        self.assertEqual(snap.pane.pane_id, "%9")


class SupersessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_stale_commit_leaves_shadow_map_untouched(self):
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        mon = _make_monitor(
            [agent], [shadow],
            {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT},
        )
        gen, classified = await mon.capture_all_classified_async()
        mon._next_generation()  # a newer capture reserved after our produce
        self.assertIsNone(mon.commit_snapshots(gen, classified))
        self.assertIsNone(mon.get_shadow_snapshot("%1"))  # nothing written

    async def test_negative_control_current_commit_lands(self):
        # Identical sequence WITHOUT the superseding reservation: the write
        # lands — proving the guard (not the fixture) is what blocked above.
        agent = _pane("%1")
        shadow = _pane("%9", shadow_target="%1")
        mon = _make_monitor(
            [agent], [shadow],
            {"%1": _ACTIVE_CONTENT, "%9": _ACTIVE_CONTENT},
        )
        gen, classified = await mon.capture_all_classified_async()
        self.assertIsNotNone(mon.commit_snapshots(gen, classified))
        self.assertIsNotNone(mon.get_shadow_snapshot("%1"))


def _snapshot(pane: TmuxPaneInfo, *, awaiting=False, idle=False) -> PaneSnapshot:
    return PaneSnapshot(
        pane=pane, content="x", timestamp=0.0,
        idle_seconds=10.0 if idle else 0.0, is_idle=idle,
        awaiting_input=awaiting,
        awaiting_input_kind="claude_proceed" if awaiting else "",
    )


class _FakeShadowLookupMonitor:
    """Duck-typed monitor for row-render tests: compare-mode + shadow lookup."""

    multi_session = False

    def __init__(self, shadow_by_followed: dict[str, PaneSnapshot]) -> None:
        self._shadow_by_followed = shadow_by_followed

    def get_compare_mode(self, pane_id: str) -> str:
        return "stripped"

    def is_compare_mode_overridden(self, pane_id: str) -> bool:
        return False

    def get_shadow_snapshot(self, followed_pane_id: str):
        return self._shadow_by_followed.get(followed_pane_id)

    def get_session_to_project_mapping(self) -> dict:
        # Empty: these tests assert on the shadow/state glyphs, so every row
        # resolves no project root and renders the unmarked ☆ (t1326).
        return {}


class FormatterTests(unittest.TestCase):
    def test_shadow_glyph_states_and_absence(self):
        pane = _pane("%9", shadow_target="%1")
        self.assertEqual(format_shadow_glyph(None), "")
        self.assertEqual(
            format_shadow_glyph(_snapshot(pane, awaiting=True)),
            f"[bold magenta]{SHADOW_GLYPH}[/]",
        )
        self.assertEqual(
            format_shadow_glyph(_snapshot(pane, idle=True)),
            f"[yellow]{SHADOW_GLYPH}[/]",
        )
        self.assertEqual(
            format_shadow_glyph(_snapshot(pane)),
            f"[green]{SHADOW_GLYPH}[/]",
        )

    def test_state_dot_matches_pre_refactor_colors(self):
        pane = _pane("%1")
        self.assertEqual(format_state_dot(_snapshot(pane, awaiting=True)),
                         "[bold magenta]●[/]")
        self.assertEqual(format_state_dot(_snapshot(pane, idle=True)),
                         "[yellow]●[/]")
        self.assertEqual(format_state_dot(_snapshot(pane)), "[green]●[/]")


class RowRenderTests(unittest.TestCase):
    """Row-level assertions for both TUIs: plain-text order + markup color.

    ``.plain`` strips Rich styles, so it proves glyph presence/ordering only;
    the color mapping is proven on the raw markup string.
    """

    def _monitor_app(self, shadow_by_followed) -> MonitorApp:
        app = MonitorApp(session="demo", project_root=REPO_ROOT)
        app._monitor = _FakeShadowLookupMonitor(shadow_by_followed)
        return app

    def _mini_app(self, shadow_by_followed) -> MiniMonitorApp:
        app = MiniMonitorApp(session="demo", project_root=REPO_ROOT)
        app._monitor = _FakeShadowLookupMonitor(shadow_by_followed)
        return app

    def test_monitor_row_shadowed_vs_not(self):
        agent_pane = _pane("%1", window_name="agent-t42")
        shadow_snap = _snapshot(_pane("%9", shadow_target="%1"), awaiting=True)
        app = self._monitor_app({"%1": shadow_snap})

        row = app._format_agent_card_text(_snapshot(agent_pane))
        # Color proof (markup): shadow prompt state renders bold magenta.
        self.assertIn(f"[bold magenta]{SHADOW_GLYPH}[/]", row)
        # Order proof (plain): agent dot, then shadow glyph, before the name.
        plain = Text.from_markup(row).plain
        self.assertLess(plain.index("●"), plain.index(SHADOW_GLYPH))
        self.assertLess(plain.index(SHADOW_GLYPH), plain.index("agent-t42"))

        # Non-shadowed row: byte-identical to a no-shadow-map render.
        bare = self._monitor_app({})._format_agent_card_text(
            _snapshot(agent_pane)
        )
        self.assertNotIn(SHADOW_GLYPH, bare)
        other_pane = _pane("%2", window_name="agent-other")
        self.assertEqual(
            app._format_agent_card_text(_snapshot(other_pane)),
            self._monitor_app({})._format_agent_card_text(
                _snapshot(other_pane)
            ),
        )

    def test_minimonitor_row_shadowed_vs_not(self):
        agent_pane = _pane("%1", window_name="agent-t42")
        shadow_snap = _snapshot(_pane("%9", shadow_target="%1"), idle=True)
        app = self._mini_app({"%1": shadow_snap})

        row = app._agent_card_text(_snapshot(agent_pane))
        self.assertIn(f"[yellow]{SHADOW_GLYPH}[/]", row)
        plain = Text.from_markup(row).plain
        self.assertLess(plain.index("●"), plain.index(SHADOW_GLYPH))
        self.assertLess(plain.index(SHADOW_GLYPH), plain.index("agent-t42"))

        bare = self._mini_app({})._agent_card_text(_snapshot(agent_pane))
        self.assertNotIn(SHADOW_GLYPH, bare)

    def test_minimonitor_docked_panel_has_no_shadow_glyph(self):
        # The docked followed-agent panel is static by design — the shadow
        # glyph must never appear there, even when a shadow is bound.
        agent_pane = _pane("%1", window_name="agent-t42")
        shadow_snap = _snapshot(_pane("%9", shadow_target="%1"), awaiting=True)
        app = self._mini_app({"%1": shadow_snap})
        # A `Content` since t2017; assert on what it shows.
        panel = app._own_agent_identity_text(_snapshot(agent_pane)).plain
        self.assertNotIn(SHADOW_GLYPH, panel)
        self.assertNotIn("●", panel)  # no live status at all


class MountedCardRenderTests(unittest.TestCase):
    """Mount the real full-monitor card list and assert the rendered row."""

    def test_mounted_pane_card_shows_two_glyphs(self):
        async def runner():
            agent_pane = _pane("%1", window_name="agent-t42")
            shadow_snap = _snapshot(
                _pane("%9", shadow_target="%1"), awaiting=True
            )
            snapshots = {"%1": _snapshot(agent_pane)}

            app = MonitorApp(session="demo", project_root=REPO_ROOT)
            async with app.run_test(size=(100, 30)) as pilot:
                app._monitor = _FakeShadowLookupMonitor({"%1": shadow_snap})
                app._snapshots = snapshots
                app._focused_pane_id = "%1"
                app._rebuild_pane_list()
                await pilot.pause()
                cards = list(app.query("#pane-list PaneCard"))
                self.assertEqual(len(cards), 1)
                rendered = cards[0].render()
                plain = getattr(
                    rendered, "plain", Text.from_markup(str(rendered)).plain
                )
                self.assertIn(SHADOW_GLYPH, plain)
                self.assertLess(plain.index("●"), plain.index(SHADOW_GLYPH))

        asyncio.run(runner())


# -- Minimonitor concern cell (t2526) -----------------------------------------

import dataclasses  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
from unittest import mock  # noqa: E402

from monitor.concern_parser import (  # noqa: E402
    ConcernTally, concern_block_signature, parse_block_meta, read_raw_concerns,
    parse_reviewed_at_epoch, strip_ansi,
)
from monitor.shadow_status import (  # noqa: E402
    ConcernRowRecord, next_concern_row_record,
)
from monitor.monitor_shared import (  # noqa: E402
    ShadowConcernMark, shadow_concern_mark,
)

_WRAP = REPO_ROOT / "tests" / "data" / "concern_wrap"
_OPEN, _CLOSE = "===AITASK-CONCERNS===", "===END-CONCERNS==="
_AT = "2026-12-14T10:00:00Z"
_AT_EPOCH = parse_reviewed_at_epoch(_AT)
_STALE_CHANGE = _AT_EPOCH + 100.0   # the agent changed after the block
_FRESH_CHANGE = _AT_EPOCH - 100.0   # the block came after the agent's change
# A fresh cell is unstyled (the bare character right after `◆[/]`); a stale or
# unknown one has its own style run. A space there means "no cell".
_CELL = re.compile(re.escape(SHADOW_GLYPH)
                   + r"\[/\](?:\[([^\]]+)\]([^\[ ])\[/\]|([^\[ ]))")
_PLAIN = ""  # the fresh cell's style: none, so it takes the row's text colour


def _concern_block(round_no=1, at=_AT, *items):
    header = [] if round_no is None else [f"Round: {round_no} @ {at}"]
    return "\n".join([_OPEN, *header, *items, _CLOSE])


_TWO_BLOCKING = _concern_block(
    1, _AT,
    "- [high | a] one. Disposition: blocking.",
    "- [medium | b] two. Disposition: follow-up.",
)


def _golden(stem: str) -> str:
    return (_WRAP / f"{stem}.raw").read_text(encoding="utf-8")


def _soft_wrap(text: str, width: int) -> str:
    """tmux's raw capture shape for ASCII text (measured in
    tests/data/concern_wrap/): rows of ``width`` cells, trailing spaces
    trimmed."""
    rows = []
    for line in text.split("\n"):
        while len(line) > width:
            rows.append(line[:width].rstrip(" "))
            line = line[width:]
        rows.append(line)
    return "\n".join(rows)


class _ConcernRowHarness:
    """The agent's row, rendered from a real producer over scripted captures:
    the producer derives the verdict, the app only draws it."""

    def setUp(self):
        self.pane = _pane("%1", window_name="agent-t42")
        self.agent = _snapshot(self.pane)
        self.app = MiniMonitorApp(session="demo", project_root=REPO_ROOT)
        self.reset()

    def reset(self):
        self.panes, self.shadow_panes = [self.pane], []
        self.content = {"%1": _ACTIVE_CONTENT}
        self.last_change = None
        self.mon = _make_monitor(self.panes, self.shadow_panes, self.content)
        # The scripted discovery copies the lists, so later edits are seen.
        self.mon.get_last_change_wall = lambda pane_id: self.last_change
        self.app._monitor = self.mon

    def capture(self):
        asyncio.run(self.mon.capture_all_async())

    def show(self, content, width=80, last_change=None, pane_id="%9"):
        """One producer tick with the shadow showing ``content`` (``None``: its
        capture fails), then the agent's row."""
        self.shadow_panes[:] = [dataclasses.replace(
            _pane(pane_id, shadow_target="%1"), width=width)]
        self.content.pop(pane_id, None)
        if content is not None:
            self.content[pane_id] = content
        self.last_change = last_change
        self.capture()
        return self.app._agent_card_text(self.agent)

    @staticmethod
    def cell(row):
        """``(char, style)`` of the row's concern cell, or ``None``."""
        m = _CELL.search(row)
        if m is None:
            return None
        if m.group(3) is not None:
            return (m.group(3), _PLAIN)
        return (m.group(2), m.group(1))

    def tick(self, content, width=80, last_change=None, pane_id="%9"):
        return self.cell(self.show(content, width, last_change, pane_id))

    def record(self):
        review = self.mon._shadow_reviews.get("%1")
        return review.record if review is not None else None


class ConcernCellFormatterTests(unittest.TestCase):
    def setUp(self):
        self.shadow = _snapshot(_pane("%9", shadow_target="%1"), idle=True)

    def test_character_encodes_the_count(self):
        cases = [
            (ConcernTally("counted"), "0"),
            (ConcernTally("counted", 1, 0), "1"),
            (ConcernTally("counted", 9, 1), "9"),
            (ConcernTally("counted", 10, 0), "+"),
            (ConcernTally("counted", 12, 3), "+"),
            (ConcernTally("unreadable"), "?"),
        ]
        for tally, char in cases:
            with self.subTest(tally=tally):
                self.assertEqual(shadow_concern_mark(tally, False).char, char)
        self.assertIsNone(shadow_concern_mark(None, True))

    def test_colour_encodes_freshness_only(self):
        """One meaning per channel: severity never changes the colour."""
        for tally in (ConcernTally("counted"), ConcernTally("counted", 3, 0),
                      ConcernTally("counted", 3, 3), ConcernTally("unreadable")):
            with self.subTest(tally=tally):
                self.assertEqual(
                    [shadow_concern_mark(tally, s).style for s in (False, True, None)],
                    [_PLAIN, "red", "yellow"])

    def test_concern_cell_has_its_own_style_run(self):
        mark = ShadowConcernMark("2", "red")
        self.assertEqual(format_shadow_glyph(self.shadow, concern=mark),
                         f"[yellow]{SHADOW_GLYPH}[/][red]2[/]")

    def test_fresh_cell_is_unstyled(self):
        """A fresh count is plain text, like the agent name: no style run of
        its own, and never the shadow glyph's colour."""
        from textual.content import Content
        mark = shadow_concern_mark(ConcernTally("counted", 2, 0), False)
        cell = format_shadow_glyph(self.shadow, concern=mark)
        self.assertEqual(cell, f"[yellow]{SHADOW_GLYPH}[/]2")
        content = Content.from_markup(cell)
        self.assertEqual(content.plain, f"{SHADOW_GLYPH}2")
        self.assertFalse([s for s in content.spans if s.end > 1], content.spans)
        text = Text.from_markup(cell)
        self.assertFalse([s for s in text.spans if s.end > 1], text.spans)

    def test_fresh_is_distinct_from_shadow_active(self):
        from monitor import monitor_shared as ms
        self.assertEqual(ms.CONCERN_STYLE_FRESH, "")
        self.assertNotEqual(ms.CONCERN_STYLE_FRESH, ms.STATE_STYLE_ACTIVE)

    def test_default_is_byte_identical_and_none_shadow_is_empty(self):
        self.assertEqual(format_shadow_glyph(self.shadow, concern=None),
                         f"[yellow]{SHADOW_GLYPH}[/]")
        self.assertEqual(
            format_shadow_glyph(None, concern=ShadowConcernMark("2", "red")),
            "")

    def test_both_flags_raise(self):
        with self.assertRaises(ValueError):
            format_shadow_glyph(self.shadow, has_concerns=True,
                                concern=ShadowConcernMark("1", "red"))


class AgentLineLegendTests(unittest.TestCase):
    """The ``H`` help's agent-line legend (t2526) is built from the rows' own
    constants, so its colours are the colours the rows render."""

    def test_every_line_parses_in_textual_and_rich(self):
        from textual.content import Content
        from monitor.monitor_shared import agent_line_legend
        for block in agent_line_legend():
            for line in block.lines:
                with self.subTest(line=line):
                    Content.from_markup(line)
                    Text.from_markup(line)

    def test_concern_colours_are_the_cell_constants(self):
        from textual.content import Content
        from monitor import monitor_shared as ms
        block = next(b for b in ms.agent_line_legend()
                     if b.title.startswith("Concerns"))
        styles = {str(span.style) for line in block.lines
                  for span in Content.from_markup(line).spans}
        self.assertTrue({ms.CONCERN_STYLE_STALE,
                         ms.CONCERN_STYLE_UNKNOWN} <= styles, styles)
        # Fresh is unstyled: its sample `2` carries no span at all.
        fresh = next(line for line in block.lines if "plain:" in line)
        self.assertTrue(Content.from_markup(fresh).plain.startswith("2"))
        self.assertFalse([s for s in Content.from_markup(fresh).spans
                          if s.start == 0], fresh)
        self.assertFalse(Text.from_markup(fresh).spans, fresh)
        plain = "\n".join(Text.from_markup(line).plain for line in block.lines)
        for char in ("0", ms.CONCERN_CHAR_MANY, ms.CONCERN_CHAR_UNREADABLE):
            self.assertIn(char, plain)

    def test_state_colours_are_the_dot_constants(self):
        from textual.content import Content
        from monitor import monitor_shared as ms
        block = next(b for b in ms.agent_line_legend()
                     if b.title.startswith("State dot"))
        styles = {str(span.style) for line in block.lines
                  for span in Content.from_markup(line).spans}
        self.assertTrue({ms.STATE_STYLE_ACTIVE, ms.STATE_STYLE_PROMPT,
                         ms.STATE_STYLE_MAYBE, ms.STATE_STYLE_IDLE,
                         ms.STATE_STYLE_DONE} <= styles, styles)
        # `<t>` is idle_seconds — time since the output last changed, NOT time
        # in the status (a quiet, just-archived agent reads `DONE 83m`).
        plain = " ".join(Text.from_markup(line).plain for line in block.lines)
        self.assertIn("since the pane's output last changed", plain)
        self.assertIn("not how long it has had that status", plain)


class ConcernCellRowRenderTests(_ConcernRowHarness, unittest.TestCase):
    def test_row_shows_count_after_the_shadow_glyph(self):
        row = self.show(_TWO_BLOCKING, last_change=_FRESH_CHANGE)
        self.assertIn(f"[green]{SHADOW_GLYPH}[/]2 ", row)
        plain = Text.from_markup(row).plain
        self.assertIn(f"{SHADOW_GLYPH}2 ", plain)
        self.assertLess(plain.index(SHADOW_GLYPH), plain.index("t42"))

    def test_shadow_without_a_block_is_unchanged(self):
        row = self.show("just prose, no block")
        self.assertIn(f"[green]{SHADOW_GLYPH}[/] ", row)
        self.assertIsNone(_CELL.search(row))

    def test_row_without_a_shadow_is_unchanged(self):
        self.capture()
        row = self.app._agent_card_text(self.agent)
        self.assertNotIn(SHADOW_GLYPH, row)
        self.assertEqual(self.mon._shadow_reviews, {})

    def test_freshness_from_block_age(self):
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=_FRESH_CHANGE),
                         ("2", _PLAIN))
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=_STALE_CHANGE),
                         ("2", "red"))
        self.reset()
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=None),
                         ("2", "yellow"))

    def test_parked_and_frozen_rows_have_no_cell(self):
        self.show(_TWO_BLOCKING)
        for flag in ("parked", "frozen"):
            with self.subTest(flag=flag):
                snap = dataclasses.replace(self.agent, **{flag: True})
                row = self.app._agent_card_text(snap)
                self.assertIsNone(_CELL.search(row))
                self.assertNotIn(SHADOW_GLYPH, row)


class ConcernRowRecordTests(_ConcernRowHarness, unittest.TestCase):
    """The carried verdict, driven across ticks through the real row render."""

    def _standing_stale(self):
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=_STALE_CHANGE),
                         ("2", "red"))

    def test_stale_then_narrow_pane_stays_stale(self):
        self._standing_stale()
        self.assertEqual(self.tick("lost fences", width=20), ("2", "red"))

    def test_stale_then_unreadable_last_change_stays_stale(self):
        self._standing_stale()
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=None),
                         ("2", "red"))

    def test_current_then_unknown_escalates_to_unknown(self):
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=_FRESH_CHANGE),
                         ("2", _PLAIN))
        self.assertEqual(self.tick("lost fences", width=20), ("2", "yellow"))
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=_FRESH_CHANGE),
                         ("2", _PLAIN))
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=None),
                         ("2", "yellow"))

    def test_actual_reflow_stays_stale_with_its_identity(self):
        """Real-tmux reflowed goldens: the same review re-captured narrower,
        with this tick's age unknowable. Both traps are asserted first."""
        wide = _golden("mixed_80_written")
        for w in (30, 40):
            with self.subTest(width=w):
                self.reset()
                narrow = _golden(f"mixed_{w}_reflowed")
                self.assertNotEqual(concern_block_signature(narrow),
                                    concern_block_signature(wide))
                if w == 30:
                    self.assertEqual(
                        parse_block_meta(strip_ansi(narrow)).reviewed_at,
                        "2026-12-14T10:00:00")
                self.assertEqual(self.tick(wide, 80, _STALE_CHANGE),
                                 ("2", "red"))
                key = self.record().feedback_key
                self.assertEqual(key, (1, _AT))
                self.assertEqual(self.tick(narrow, w, None), ("2", "red"))
                self.assertEqual(self.record().feedback_key, key)

    def test_untrustworthy_width_shows_question_mark_and_stays_stale(self):
        self.assertEqual(self.tick(_golden("mixed_80_written"), 80,
                                   _STALE_CHANGE), ("2", "red"))
        # Rows 30 wide reported at 29: the rejoin refuses; the clipped header
        # is identity-unknown, so it never resets the standing verdict.
        self.assertEqual(self.tick(_golden("mixed_30_reflowed"), 29, None),
                         ("?", "red"))
        self.assertEqual(self.record().feedback_key, (1, _AT))

    def test_replacement_resets(self):
        self._standing_stale()
        later = "2026-12-14T10:10:00Z"
        newer = _concern_block(3, later, "- [high | a] x. Disposition: blocking.")
        self.assertEqual(self.tick(newer, last_change=_STALE_CHANGE),
                         ("1", _PLAIN))

    def test_unknown_identity_never_resets(self):
        self._standing_stale()
        headerless = _concern_block(
            None, _AT, "- [high | a] one. Disposition: blocking.",
            "- [medium | b] two. Disposition: follow-up.")
        self.assertEqual(self.tick(headerless, last_change=None),
                         ("2", "red"))
        self.assertEqual(self.record().feedback_key, (1, _AT))
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=None),
                         ("2", "red"))
        newer = _concern_block(2, "2026-12-14T10:10:00Z",
                               "- [low | a] x. Disposition: follow-up.")
        self.assertEqual(self.tick(newer, last_change=_STALE_CHANGE),
                         ("1", _PLAIN))

    def test_rebind_resets(self):
        self._standing_stale()
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=None, pane_id="%8"),
                         ("2", "yellow"))

    def test_resize_race_recovers_next_tick_without_tmux(self):
        """The documented one-tick residual: a pane that shrank to 40 after
        discovery still reports 80. The reading may be wrong for that tick,
        but a standing stale verdict survives, and the next correctly sized tick agrees
        with the reference — with no process spawned in between."""
        spawned = []
        def deny(*a, **k):
            spawned.append(a)
            raise AssertionError("row render must not spawn processes")
        with mock.patch.object(subprocess, "run", deny), \
                mock.patch.object(subprocess, "Popen", deny):
            self._standing_stale()
            raced = self.tick(_golden("mixed_40_written"), 80, None)
            self.assertIsNotNone(raced)
            self.assertEqual(raced[1], "red")
            self.assertEqual(self.tick(_golden("mixed_40_written"), 40, None),
                             ("2", "red"))
            self.assertEqual(self.record().feedback_key, (1, _AT))
        self.assertEqual(spawned, [])

    def test_newer_streaming_round_on_narrow_pane_drops_the_old_count(self):
        """A completed clean round 1, then round 2 still being written, on a
        pane narrower than the fence-safe width. The row must not keep round
        1's `0`: the capture positively names a different round."""
        round1 = _concern_block(1, _AT)
        round2_streaming = "\n".join([
            _OPEN, "Round: 2 @ 2026-12-14T10:05:00Z",
            "- [high | x] a concern still being written"])
        for w in (20, 23):
            with self.subTest(width=w):
                self.reset()
                self.assertEqual(
                    self.tick(_soft_wrap(round1, w), w, _FRESH_CHANGE),
                    ("0", _PLAIN))
                both = _soft_wrap(round1 + "\n" + round2_streaming, w)
                view = read_raw_concerns(both, w)  # preconditions: the traps
                self.assertIsNone(view.tally)
                self.assertEqual(view.identity, (2, "2026-12-14T10:05:00Z"))
                self.assertIsNone(self.tick(both, w, _FRESH_CHANGE))
                self.assertIsNone(self.record())
        # Control: at 24 the absence is already evidence.
        self.reset()
        self.tick(_soft_wrap(round1, 24), 24, _FRESH_CHANGE)
        self.assertIsNone(self.tick(
            _soft_wrap(round1 + "\n" + round2_streaming, 24), 24, _FRESH_CHANGE))

    def test_narrow_pane_without_a_round_still_carries(self):
        """The carry rule stays for genuinely uninformative absence."""
        self.assertEqual(self.tick(_concern_block(1, _AT), 80, _FRESH_CHANGE),
                         ("0", _PLAIN))
        self.assertEqual(self.tick("fences wrapped away", 20), ("0", "yellow"))

    def test_evidential_absence_drops_the_record(self):
        self._standing_stale()
        self.assertIsNone(self.tick("block scrolled away", width=80))
        self.assertIsNone(self.record())
        self.assertIsNone(self.tick("still nothing", width=20))

    def test_a_failed_shadow_capture_keeps_the_standing_verdict(self):
        self._standing_stale()
        self.assertNotIn(SHADOW_GLYPH, self.show(None))
        self.assertEqual(self.tick(_TWO_BLOCKING, last_change=None),
                         ("2", "red"))

    def test_record_is_dropped_with_its_agent(self):
        self._standing_stale()
        self.panes.clear()
        self.capture()
        self.assertEqual(self.mon._shadow_reviews, {})

    def test_record_is_dropped_when_the_agent_is_parked(self):
        self._standing_stale()
        self.mon.set_parked_agents(frozenset({("demo", "agent-t42")}))
        self.capture()
        self.assertEqual(self.mon._shadow_reviews, {})
        self.assertIsNone(self.mon.get_shadow_snapshot("%1").shadow_concerns)


class NextConcernRowRecordTests(unittest.TestCase):
    """The pure transition table behind the row (same rows as above)."""

    T = ConcernTally("counted", 2, 1)
    K = (1, _AT)

    def step(self, record, tally=T, key=K, stale_now=None, evidence=True,
             shadow="%9"):
        return next_concern_row_record(record, shadow, key, tally,
                                       stale_now, evidence)

    def rec(self, stale, key=K, shadow="%9"):
        return ConcernRowRecord(shadow, key, self.T, stale)

    def test_first_sighting_takes_stale_now(self):
        for s in (True, False, None):
            self.assertEqual(self.step(None, stale_now=s)[2], s)

    def test_preserve_rule(self):
        self.assertIs(self.step(self.rec(True), stale_now=None)[2], True)
        self.assertIsNone(self.step(self.rec(False), stale_now=None)[2])
        self.assertIs(self.step(self.rec(True), stale_now=False)[2], False)

    def test_replacement_needs_two_known_differing_keys(self):
        self.assertIsNone(self.step(self.rec(True), key=(2, _AT))[2])
        self.assertIs(self.step(self.rec(True), key=None)[2], True)
        self.assertIs(self.step(self.rec(True, key=None), key=(2, _AT))[2], True)

    def test_last_known_key_is_kept(self):
        record, _, _ = self.step(self.rec(True), key=None)
        self.assertEqual(record.feedback_key, self.K)

    def test_rebind_drops_the_record(self):
        record, _, stale = self.step(self.rec(True, shadow="%8"))
        self.assertIsNone(stale)
        self.assertEqual(record.shadow_pane, "%9")

    def test_uninformative_absence_carries(self):
        record, tally, stale = self.step(self.rec(True), tally=None,
                                         evidence=False)
        self.assertEqual((tally, stale), (self.T, True))
        _, _, stale = self.step(self.rec(False), tally=None, evidence=False)
        self.assertIsNone(stale)
        self.assertEqual(self.step(None, tally=None, evidence=False),
                         (None, None, None))

    def test_evidential_absence_drops(self):
        self.assertEqual(self.step(self.rec(True), tally=None, evidence=True),
                         (None, None, None))

    def test_narrow_absence_naming_a_newer_round_drops(self):
        self.assertEqual(
            self.step(self.rec(True), tally=None, key=(2, _AT), evidence=False),
            (None, None, None))
        # Same round, or a round that cannot be read: still carried.
        self.assertEqual(
            self.step(self.rec(True), tally=None, key=self.K, evidence=False)[1:],
            (self.T, True))
        self.assertEqual(
            self.step(self.rec(True), tally=None, key=None, evidence=False)[1:],
            (self.T, True))



if __name__ == "__main__":
    unittest.main(verbosity=1)
