"""Tests for the minimonitor shadow concern-picker wiring (t1037_4).

Mock-based (no live tmux). Covers:
- the pure reverse-lookup matcher ``match_shadow_pane`` (bind, miss, empty
  target, newest-wins on multiple matches);
- the ``action_pick_concerns`` hotkey flow: capture -> parse -> modal ->
  clipboard, with no side effect before an explicit confirm;
- failure degradation (capture returns ``None``) and the "no shadow" / "empty
  parse" guards;
- the duplicate-shadow launch guard in ``action_launch_shadow`` (sync reader,
  no async query, spawns nothing);
- the auto-offer: strict ``has_concern_block`` trigger (an unclosed block does
  not fire) and per-parsed-block de-dup (surrounding pane churn does not
  re-hint; a changed concern does);
- the reject half of the dismiss contract (t1427_2): store pre-fetch, rejection
  and un-rejection persistence, the visible no-task-id refusal, and exit-code
  discrimination. The ``aitask_shadow_rejected.sh`` seam is spied via
  ``_run_rejected_cmd`` — no bash is ever executed here.

Run: bash tests/run_all_python_tests.sh
  or: python3 -m unittest tests.test_minimonitor_concern_action
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))

from monitor import minimonitor_app as mm  # noqa: E402
from monitor.prompt_patterns import agent_key_from_command  # noqa: E402
from monitor import monitor_core as mc  # noqa: E402
from monitor import concern_parser as _cp  # noqa: E402
from monitor.concern_parser import (  # noqa: E402
    Concern,
    build_clipboard_payload, concern_marker_line, contains_block_evidence,
)
from monitor.monitor_shared import (  # noqa: E402
    ConcernPickResult, format_stale_duration, _no_task_id_msg,
    build_spinoff_name, SHADOW_STALE_NARROW,
)

# This module's own directory, for its sibling helper modules — needed HERE,
# above the later insertion that `review_loop_fixtures` relies on, so that
# `python3 -m unittest tests.test_minimonitor_concern_action` from the repo
# root (which puts only the root on sys.path) still imports.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_loop_log_isolation as _rll_isolation  # noqa: E402

# Every loop test in this module may record a durable disarm/hold event; the
# whole module therefore writes to a private store, never the user's real
# `~/.config/aitasks/review_loop_events/` (t2001 — retention keeps only
# MAX_SESSION_FILES, so each leaked test session evicted real history).
_MODULE_EVENTS_DIR: Path | None = None
_restore_event_store = None


def setUpModule():
    global _MODULE_EVENTS_DIR, _restore_event_store
    _MODULE_EVENTS_DIR, _restore_event_store = (
        _rll_isolation.isolate_event_store(mm.review_loop_log))


def tearDownModule():
    if _restore_event_store is not None:
        _restore_event_store()

# The minimonitor's two banner call sites pass `narrow=True` (t1566), so
# `_shadow_stale_banner_text` carries the ONE-ROW wording — both stale flavours
# collapse to the same string there. The cases below therefore assert the
# constant exactly rather than a "moved on" / "predates" fragment; each already
# pins WHICH branch fired through `_shadow_feedback_stale` /
# `_shadow_stale_combined`, which is the discrimination that matters, and the
# per-branch wording is covered where it is produced, in
# `test_shadow_seam.FormatShadowStaleBannerTests`.


_CLOSED_BLOCK = (
    "some earlier pane output\n"
    "===AITASK-CONCERNS===\n"
    "- [high | Step 7 guard] The guard double-commits the lock.\n"
    "- [medium | parser] Multi-block accumulation is undefined.\n"
    "===END-CONCERNS===\n"
)
# A vector-bearing block (t1636_4): the impact trailer the four producers now
# emit. The minimonitor is the narrow companion-pane caller, so this is what
# actually reaches the picker in the surface the trade profile was built for.
_VECTOR_BLOCK = (
    "===AITASK-CONCERNS===\n"
    "- [high | monitor_shared.py:2797] The row folds the body away at narrow "
    "widths. Improves: correctness(high), verification(medium). "
    "Worsens: simplicity(low). Effort: medium. Disposition: blocking.\n"
    "- [low | concern_dimensions.py] The label bound is stated but not derived. "
    "Improves: maintainability(low). Worsens: nothing. Effort: low. "
    "Disposition: follow-up.\n"
    "===END-CONCERNS===\n"
)


def _codex_bullet_block() -> str:
    """A complete Codex-rendered block built on the REAL captured head (t1892).

    Codex CLI's renderer rewrites the `- ` item marker to `• `; the fixture
    holds the verbatim captured bytes, and the second item reuses its glyph.
    """
    head = (REPO_ROOT / "tests" / "fixtures"
            / "codex_shadow_bullet_capture.txt").read_text(encoding="utf-8")
    glyph = next(l for l in head.splitlines() if "[" in l).lstrip()[0]
    assert glyph == "•", glyph
    return (head + f"  {glyph} [medium | parser] Accumulation is undefined.\n"
            + "===END-CONCERNS===\n")


# Opening fence but no closing fence — a still-streaming block.
_UNCLOSED_BLOCK = (
    "===AITASK-CONCERNS===\n"
    "- [high | Step 7 guard] The guard double-commits the lock.\n"
)
# The capture window started INSIDE a block: items and the closing fence made it
# in, the opening fence did not. Reads as "no concerns" to both parser entry
# points, which is the silent false negative t1187 fixes.
_HEAD_TRUNCATED = (
    "- [high | Step 7 guard] The guard double-commits the lock.\n"
    "- [medium | parser] Multi-block accumulation is undefined.\n"
    "===END-CONCERNS===\n"
)
# A COMPLETE block whose every marker is malformed: no priority in the first,
# an unclosed bracket in the second. Nothing parses, so both the strict trigger
# and the forgiving path see an empty list — the block is real but entirely
# lost, and saying "no concerns" about it would be a false all-clear (t1274).
_MALFORMED_ONLY_BLOCK = (
    "===AITASK-CONCERNS===\n"
    "- [ | Step 7 guard] The guard double-commits the lock.\n"
    "- [medium | parser never closes\n"
    "===END-CONCERNS===\n"
)
# The SAME concerns as _CLOSED_BLOCK, round-headed (t1159_1). Round 2 differs
# from round 1 only in the header — that is the dedup-lift case.
_ROUND1_BLOCK = (
    "some earlier pane output\n"
    "===AITASK-CONCERNS===\n"
    "Round: 1 @ 2026-08-11T14:03:27Z\n"
    "- [high | Step 7 guard] The guard double-commits the lock.\n"
    "- [medium | parser] Multi-block accumulation is undefined.\n"
    "===END-CONCERNS===\n"
)
_ROUND2_BLOCK = _ROUND1_BLOCK.replace(
    "Round: 1 @ 2026-08-11T14:03:27Z", "Round: 2 @ 2026-08-11T14:09:41Z"
)
# A clean-round record: fences with only the round header between them. The
# strict trigger stays False (no items), so the auto-offer must stay silent;
# the `c` path names the round instead of claiming "no concerns detected".
_METADATA_ONLY_BLOCK = (
    "===AITASK-CONCERNS===\n"
    "Round: 3 @ 2026-08-11T14:12:05Z\n"
    "===END-CONCERNS===\n"
)
# Header plus silently-dropped prose, and a still-streaming header-only block:
# both read as meta by the forgiving parser, and NEITHER may be reported as a
# certified clean round (strict-predicate contract, t1159_1 review fix).
_HEADER_PLUS_PROSE_BLOCK = (
    "===AITASK-CONCERNS===\n"
    "Round: 3 @ 2026-08-11T14:12:05Z\n"
    "some stray prose the scanner drops\n"
    "===END-CONCERNS===\n"
)
_STREAMING_HEADER_ONLY = (
    "===AITASK-CONCERNS===\n"
    "Round: 3 @ 2026-08-11T14:12:05Z\n"
)
# A Round:-shaped header that fails the grammar (rounds are 1-based): meta
# reads None, but the producer TRIED to emit metadata — investigable, never
# the generic "no concerns" (t1159_1 review round 4).
_INVALID_ROUND_BLOCK = (
    "===AITASK-CONCERNS===\n"
    "Round: 0 @ 2026-08-11T14:12:05Z\n"
    "===END-CONCERNS===\n"
)


def _async_return(value):
    async def _coro(*args, **kwargs):
        return value
    return _coro


def _stub_capture(test, coro):
    """Bind minimonitor's module-level capture seam for one test (t1289).

    The delegating ``MiniMonitorApp`` method these tests used to stub is gone:
    the call sites resolve the shared capture helper from ``minimonitor_app``'s
    globals, so an instance attribute would intercept nothing. Replaces the
    module attribute instead, restoring the original at teardown (registered at
    first bind, so an early failure cannot leak it). Call again to re-stub
    mid-test.
    """
    if not hasattr(test, "_orig_capture"):
        test._orig_capture = mm.capture_shadow_text
        test.addCleanup(setattr, mm, "capture_shadow_text", test._orig_capture)
    mm.capture_shadow_text = coro


class _FakeMon:
    """Stub TmuxMonitor exposing only the gateway entries the lookups use."""

    def __init__(self, sync_list: str = "", async_list: str = "") -> None:
        self._sync_list = sync_list
        self._async_list = async_list
        self.sync_calls: list = []
        self.async_calls: list = []

    def tmux_run(self, args, timeout=5.0):
        self.sync_calls.append(args)
        return (0, self._sync_list)

    async def tmux_run_async(self, args, timeout=5.0):
        self.async_calls.append(args)
        return (0, self._async_list)


def _mk_app(monitor=None, task_id="1427_2", rejected_rc=0, rejected_out=""):
    # Custom spy attribute names (spy_*) avoid colliding with read-only Textual
    # App properties such as ``clipboard``.
    app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
    app._monitor = monitor
    app._last_concern_block_payload = {}
    app._truncation_warned = set()
    app._unparsed_warned = set()
    # Review-loop state normally set by __init__ (t1159_2): the loop service
    # runs on every _maybe_offer_concerns tick, so every app needs it.
    app._review_loop = mm.review_loop.ReviewLoopController()
    app._loop_banner_text = ""
    app._loop_baseline = None
    app._loop_shadow_hash = None
    app._loop_shadow_hash_streak = 0
    # Post-interaction settle latch + injectable clock (t1509).
    app._loop_shadow_settle_until = None
    app._loop_clock = [1000.0]
    app._loop_now = lambda: app._loop_clock[0]
    app._loop_last_service_at = None
    app._loop_stale_false_pending = False
    # Visible-hold edge-trigger state + durable-event identities (t1606).
    app._loop_hold_reason = None
    app._loop_identity = {}
    # Diagnostic fields of the last delivery attempt (t2001).
    app._loop_delivery_detail = {}
    app._session = "s"
    app._own_window_name = "agent-x"
    app.spy_notify: list = []
    app.spy_pushed: list = []
    app.spy_clipboard: list = []
    app.notify = lambda msg, **kw: app.spy_notify.append(
        (msg, kw.get("severity", "information"))
    )
    app.push_screen = lambda screen, callback=None: app.spy_pushed.append(
        (screen, callback)
    )
    app.copy_to_clipboard = lambda text: app.spy_clipboard.append(text)
    _install_rejection_spy(app, task_id, rejected_rc, rejected_out)
    return app


def _install_rejection_spy(app, task_id, rc=0, out=""):
    """Bind the rejection-store seam so no bash ever runs (t1427_2).

    ``_run_rejected_cmd`` is the single overridable seam on
    ``ShadowRejectionsMixin``; replacing it here records ``(args, stdin)`` and
    returns a canned ``(rc, out)``. ``run_worker`` is driven to completion so a
    persistence call is observable in the same test that triggers it.
    """
    app.spy_rejected: list = []
    app._task_cache = SimpleNamespace(get_task_id_for_pane=lambda pane: task_id)

    async def _fake_cmd(args, stdin_text=""):
        app.spy_rejected.append((list(args), stdin_text))
        return (rc, out)

    app._run_rejected_cmd = _fake_cmd

    def _run_worker(coro, **kwargs):
        app.spy_workers.append((coro, kwargs))
        asyncio.run(coro)

    app.spy_workers: list = []
    app.run_worker = _run_worker


def _draft_path_for(args) -> str:
    """The path the real script would print for this argv's ``--name``."""
    name = args[args.index("--name") + 1]
    return f"aitasks/new/draft_20260813_1042_{name}.md"


def install_create_spy(app, rc=0, out=None, raises=False):
    """Bind the task-creation seam so no bash ever runs (t1159_3).

    Mirrors :func:`_install_rejection_spy`. ``out=None`` synthesizes the
    single stdout line the real ``--silent`` draft path emits, derived from the
    ``--name`` in argv — so path-reporting assertions see realistic, distinct
    paths rather than one canned constant.
    """
    app.spy_created: list = []

    async def _fake_create(args, stdin_text=""):
        app.spy_created.append((list(args), stdin_text))
        if raises:
            raise RuntimeError("create blew up")
        return (rc, _draft_path_for(args) if out is None else out)

    app._run_create_cmd = _fake_create


def _writes(app):
    """Only the MUTATING helper calls — the picker also pre-fetches with `list`.

    Asserting on the raw spy would conflate "wrote nothing" with "never even
    read the store", which is the distinction several of these tests turn on.
    """
    return [c for c in app.spy_rejected if c[0][0] in ("add", "remove")]


def _snap(pane_id="%1", *, content="", awaiting_input=False,
          awaiting_input_kind="", current_command="claude",
          history_size=None, agent_key=None, window_name="agent-pick-1573"):
    # The window name is what the phase lookup resolves the task from.
    # `agent_key` mirrors what the real classify path stamps on the snapshot
    # (t1467): consumers read it instead of re-deriving from current_command, so
    # a fixture lacking it would exercise a shape that cannot occur in
    # production. Derived from the command by default, overridable for the
    # unresolvable-pane cases.
    resolved = (agent_key if agent_key is not None
                else agent_key_from_command(current_command))
    return SimpleNamespace(
        pane=SimpleNamespace(pane_id=pane_id,
                             current_command=current_command,
                             session_name="s",
                             window_name=window_name,
                             history_size=history_size,
                             width=100, height=30),
        content=content,
        awaiting_input=awaiting_input,
        awaiting_input_kind=awaiting_input_kind,
        agent_key=resolved,
        scoped=bool(resolved),
    )


def _pick_result(forwarded=(), rejected=(), unrejected=(), spun_off=(),
                 payload_override=None):
    return ConcernPickResult(
        forwarded=list(forwarded),
        rejected=list(rejected),
        unrejected=tuple(unrejected),
        spun_off=list(spun_off),
        payload_override=payload_override,
    )


class MatchShadowPaneTests(unittest.TestCase):
    def test_returns_bound_shadow(self):
        out = "%1\t\n%5\t%1\n%6\t%2\n"
        self.assertEqual(mc.match_shadow_pane(out, "%1"), "%5")

    def test_none_when_no_match(self):
        out = "%1\t\n%6\t%2\n"
        self.assertIsNone(mc.match_shadow_pane(out, "%1"))

    def test_empty_target_ignored(self):
        out = "%1\t\n%2\t   \n"
        self.assertIsNone(mc.match_shadow_pane(out, "%1"))

    def test_multiple_matches_returns_newest(self):
        out = "%5\t%1\n%8\t%1\n%3\t%1\n"
        self.assertEqual(mc.match_shadow_pane(out, "%1"), "%8")


class ActionPickConcernsTests(unittest.TestCase):
    def test_happy_path_modal_then_clipboard(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))

        asyncio.run(app.action_pick_concerns())

        # Modal pushed with the two parsed concerns; nothing on clipboard yet.
        self.assertEqual(len(app.spy_pushed), 1)
        modal, callback = app.spy_pushed[0]
        self.assertEqual(len(modal._concerns), 2)
        self.assertEqual(app.spy_clipboard, [])  # no side effect before confirm

        # Simulate confirm with a forwarded subset -> real callback runs.
        selected = [modal._concerns[0]]
        callback(_pick_result(forwarded=selected))
        self.assertEqual(app.spy_clipboard, [build_clipboard_payload(selected)])
        self.assertTrue(any("copied" in m.lower() for m, _ in app.spy_notify))
        # Forwarding alone must not touch the rejection store.
        self.assertEqual(_writes(app), [])

    def test_cancel_writes_nothing(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())
        _, callback = app.spy_pushed[0]
        callback(None)
        self.assertEqual(app.spy_clipboard, [])
        self.assertEqual(_writes(app), [])

    def test_no_shadow_pane_notifies_nothing_pushed(self):
        app = _mk_app(_FakeMon(async_list="%1\t\n%6\t%2"))  # no shadow for %1
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())
        self.assertEqual(app.spy_pushed, [])
        self.assertEqual(app.spy_clipboard, [])
        self.assertTrue(any("shadow" in m.lower() for m, _ in app.spy_notify))

    def test_capture_failure_degrades(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(None))  # timeout / nonzero exit
        asyncio.run(app.action_pick_concerns())
        self.assertEqual(app.spy_pushed, [])
        self.assertEqual(app.spy_clipboard, [])
        self.assertTrue(any(sev == "warning" for _, sev in app.spy_notify))

    def test_codex_bullet_block_opens_the_picker(self):
        """A Codex shadow's `• ` markers reach the picker, not the raw view (t1892)."""
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_codex_bullet_block()))
        asyncio.run(app.action_pick_concerns())
        self.assertEqual(len(app.spy_pushed), 1)
        modal, _ = app.spy_pushed[0]
        self.assertIsInstance(modal, mm.ConcernPickerModal)
        self.assertEqual(
            [(c.priority, c.region) for c in modal._concerns],
            [("high", "lifecycle and retry"), ("medium", "parser")],
        )
        self.assertFalse(any(sev == "warning" for _, sev in app.spy_notify))

    def test_empty_parse_no_modal(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return("no concern block here"))
        asyncio.run(app.action_pick_concerns())
        # Negative control for test_malformed_only_block_opens_the_raw_view: a
        # pane with genuinely no block must open nothing at all (t1293).
        self.assertEqual(app.spy_pushed, [])
        self.assertEqual(app.spy_clipboard, [])
        # A pane with genuinely no block says exactly that — no scare warning.
        self.assertEqual(
            app.spy_notify, [("No concerns detected on the shadow pane", "information")]
        )

    def test_pushed_modal_carries_the_block_meta(self):
        """Caller wiring (t1159_1): the pushed modal INSTANCE has the meta.

        Isolated parser/helper/modal tests all stay green if this caller drops
        the ``block_meta=`` argument — only inspecting the pushed instance
        catches that.
        """
        from monitor.concern_parser import parse_block_meta

        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_ROUND2_BLOCK))
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertEqual(modal._block_meta, parse_block_meta(_ROUND2_BLOCK))
        self.assertIsNotNone(modal._block_meta)

    def test_pushed_modal_carries_the_impact_vectors(self):
        """Caller wiring (t1636_4): the vectors survive capture -> parse -> modal.

        The trade profile is only worth rendering if the fields reach the modal
        on the *minimonitor* path, which is the narrow companion pane the whole
        layout ladder exists for. Parser and modal tests both stay green if this
        caller drops them, so this inspects the pushed instance.
        """
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_VECTOR_BLOCK))
        asyncio.run(app.action_pick_concerns())

        modal, _ = app.spy_pushed[0]
        self.assertTrue(modal._narrow)  # the companion-pane surface
        first, second = modal._concerns
        self.assertEqual(first.improves,
                         (("correctness", "high"), ("verification", "medium")))
        self.assertEqual(first.worsens, (("simplicity", "low"),))
        self.assertEqual(first.effort, "medium")
        # `Worsens: nothing.` is priced-empty, NOT absent — the distinction the
        # picker renders as `▼–` rather than as no token at all.
        self.assertEqual(second.worsens, ())
        self.assertIsNotNone(second.worsens)

    def test_pushed_modal_meta_is_none_for_a_headerless_block(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertIsNone(modal._block_meta)

    def test_metadata_only_block_names_the_clean_round(self):
        """A clean-round record is not "no concerns detected" — it is a
        machine-readable statement that round N ran clean (t1159_1)."""
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_METADATA_ONLY_BLOCK))
        asyncio.run(app.action_pick_concerns())
        self.assertEqual(app.spy_pushed, [])
        self.assertEqual(
            app.spy_notify,
            [("Clean review (round 3) — no concerns", "information")],
        )

    def test_header_with_dropped_prose_warns_and_shows_the_raw_block(self):
        """Strict certification (t1159_1 review fix, round 3): header plus
        silently-dropped prose is malformed output — warn and expose the raw
        block instead of a false "no concerns" all-clear."""
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_HEADER_PLUS_PROSE_BLOCK))
        asyncio.run(app.action_pick_concerns())
        msg, severity = app.spy_notify[0]
        self.assertNotIn("Clean review", msg)
        self.assertNotIn("No concerns detected", msg)
        self.assertIn("not a clean-round record", msg)
        self.assertEqual(severity, "warning")
        modal, _ = app.spy_pushed[0]
        self.assertIsInstance(modal, mm.ConcernBlockInspectModal)
        self.assertIn("stray prose", modal._raw_block)

    def test_invalid_round_header_warns_and_shows_the_raw_block(self):
        """A grammar-invalid header (`Round: 0`) reads meta=None, but the
        block must NOT be handled as headerless — the producer tried to emit
        metadata and got it wrong, which is investigable (round 4 fix)."""
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_INVALID_ROUND_BLOCK))
        asyncio.run(app.action_pick_concerns())
        msg, severity = app.spy_notify[0]
        self.assertNotIn("Clean review", msg)
        self.assertNotIn("No concerns detected", msg)
        self.assertIn("invalid round header", msg)
        self.assertEqual(severity, "warning")
        modal, _ = app.spy_pushed[0]
        self.assertIsInstance(modal, mm.ConcernBlockInspectModal)
        self.assertIn("Round: 0", modal._raw_block)

    def test_streaming_header_only_block_is_not_reported_clean(self):
        """An unclosed header-only stream may be about to emit items — warn
        and show the raw block, never the clean-round message."""
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_STREAMING_HEADER_ONLY))
        asyncio.run(app.action_pick_concerns())
        msg, severity = app.spy_notify[0]
        self.assertNotIn("Clean review", msg)
        self.assertIn("not a clean-round record", msg)
        self.assertEqual(severity, "warning")
        modal, _ = app.spy_pushed[0]
        self.assertIsInstance(modal, mm.ConcernBlockInspectModal)

    def test_malformed_only_block_warns_instead_of_no_concerns(self):
        """A block that parsed to nothing must not be reported as "no concerns".

        `parse_concerns` returns [] for a malformed-only block, so the hotkey
        used to exit on the bland message before the unrecovered-marker count was
        ever consulted — the shadow's whole review vanished silently (t1274).
        """
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_MALFORMED_ONLY_BLOCK))

        asyncio.run(app.action_pick_concerns())

        self.assertEqual(app.spy_clipboard, [])
        self.assertEqual(len(app.spy_notify), 1)
        message, severity = app.spy_notify[0]
        self.assertEqual(severity, "warning")
        self.assertIn("2 line(s) could not be parsed", message)
        self.assertNotIn("No concerns detected", message)

    def test_malformed_only_block_opens_the_raw_view(self):
        """With no picker there is no banner to hang `u` off (t1293).

        The user pressed `c` deliberately and every marker was lost, so the raw
        block IS the answer — showing it is the only way they can tell an
        over-bound split from a producer typo.
        """
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_MALFORMED_ONLY_BLOCK))

        asyncio.run(app.action_pick_concerns())

        self.assertEqual(len(app.spy_pushed), 1)
        modal, _callback = app.spy_pushed[0]
        self.assertIsInstance(modal, mm.ConcernBlockInspectModal)
        self.assertEqual(len(modal._unrecovered), 2)
        # The raw region travels with it, not just the offending lines.
        for line in modal._unrecovered:
            self.assertIn(line, modal._raw_block)

    def test_retries_deeper_on_truncated_head(self):
        """A clipped opening fence buys ONE much deeper re-capture (t1187)."""
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        captures: list = []

        async def _capture(pane, *, lines=None):
            captures.append(lines)
            return _CLOSED_BLOCK if lines else _HEAD_TRUNCATED

        _stub_capture(self, _capture)
        asyncio.run(app.action_pick_concerns())

        # Second call asked for the deeper window; the block was recovered.
        self.assertEqual(captures, [None, mm._SHADOW_DEEP_RETRY_LINES])
        self.assertEqual(len(app.spy_pushed), 1)
        self.assertEqual(len(app.spy_pushed[0][0]._concerns), 2)

    def test_warns_when_deeper_retry_still_truncated(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        captures: list = []

        async def _capture(pane, *, lines=None):
            captures.append(lines)
            return _HEAD_TRUNCATED

        _stub_capture(self, _capture)
        asyncio.run(app.action_pick_concerns())

        self.assertEqual(captures, [None, mm._SHADOW_DEEP_RETRY_LINES])
        self.assertEqual(app.spy_pushed, [])  # no modal on an unusable block
        self.assertEqual(
            app.spy_notify, [(mm._SHADOW_TRUNCATED_MSG, "warning")]
        )

    def test_genuinely_no_block_keeps_the_plain_message(self):
        """Negative control: absence must not be reported as truncation."""
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        captures: list = []

        async def _capture(pane, *, lines=None):
            captures.append(lines)
            return "just some agent output\n"

        _stub_capture(self, _capture)
        asyncio.run(app.action_pick_concerns())

        self.assertEqual(captures, [None])  # no pointless deeper re-capture
        self.assertEqual(app.spy_notify, [("No concerns detected on the shadow pane", "information")])


class RejectionPersistenceTests(unittest.TestCase):
    """The reject half of the dismiss contract (t1427_2)."""

    def _picked(self, app, result):
        """Drive one full pick and hand ``result`` to the real callback."""
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())
        _, callback = app.spy_pushed[0]
        callback(result)

    def test_rejections_only_result_still_persists(self):
        """[rejections_only_result_negative_control]

        Both callbacks used to early-return on ``if not selected:`` — "nothing
        picked, nothing to do". Carrying that shortcut across to the new result
        (``if not result.forwarded: return``) silently discards every
        rejections-only confirm, and the user gets no feedback at all.

        **Verified reachable.** A plain ``if not result`` is NOT the hazard: a
        ``NamedTuple`` with fields is always truthy, so only ``None`` is falsy
        and that mutation is a no-op. The reachable mutation is the one keyed on
        ``forwarded``, and this test was confirmed to fail under it.
        """
        app = _mk_app(_FakeMon(async_list="%5\t%1"), rejected_out="ADDED:1")
        concern = None

        def _run():
            nonlocal concern
            app._find_own_agent_snapshot = lambda: _snap("%1")
            _stub_capture(self, _async_return(_CLOSED_BLOCK))
            asyncio.run(app.action_pick_concerns())
            modal, callback = app.spy_pushed[0]
            concern = modal._concerns[0]
            callback(_pick_result(forwarded=[], rejected=[concern]))

        _run()
        writes = _writes(app)
        self.assertEqual(len(writes), 1, "the rejection was swallowed")
        args, stdin = writes[0]
        self.assertEqual(args[:2], ["add", "1427_2"])
        self.assertIn("--producer", args)
        self.assertEqual(stdin, concern_marker_line(concern) + "\n")
        # Nothing was forwarded, so the clipboard must be untouched.
        self.assertEqual(app.spy_clipboard, [])
        self.assertTrue(any("reject" in m.lower() for m, _ in app.spy_notify))

    def test_forward_and_reject_in_one_confirm_do_both(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"), rejected_out="ADDED:1")
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())
        modal, callback = app.spy_pushed[0]
        fwd, rej = modal._concerns[0], modal._concerns[1]
        callback(_pick_result(forwarded=[fwd], rejected=[rej]))

        self.assertEqual(app.spy_clipboard, [build_clipboard_payload([fwd])])
        writes = _writes(app)
        self.assertEqual(len(writes), 1)
        # The REJECTED concern is stored — not the forwarded one.
        self.assertEqual(writes[0][1], concern_marker_line(rej) + "\n")

    def test_unrejected_ids_are_removed(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"), rejected_out="REMOVED:r1,r3")
        self._picked(app, _pick_result(unrejected=("r1", "r3")))
        writes = _writes(app)
        self.assertEqual(len(writes), 1)
        args, stdin = writes[0]
        self.assertEqual(args, ["remove", "1427_2", "r1", "r3"])
        self.assertEqual(stdin, "")

    def test_no_task_id_is_a_visible_refusal(self):
        """[task_id_refusal_is_visible]

        Asserting only "nothing was written" would pass for a silent no-op, so
        the notify is asserted too — the task requires this be visible.
        """
        app = _mk_app(_FakeMon(async_list="%5\t%1"), task_id=None)
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())
        modal, callback = app.spy_pushed[0]
        # The picker was told the store is unreachable, before any confirm.
        self.assertTrue(modal._store_unavailable)
        callback(_pick_result(rejected=[modal._concerns[0]]))

        self.assertEqual(_writes(app), [], "wrote without a task id")
        message, severity = app.spy_notify[-1]
        self.assertIn("no task id", message.lower())
        self.assertIn("not persisted", message.lower())
        self.assertEqual(severity, "warning")

    def test_exit_codes_are_discriminated(self):
        """[exit_code_discrimination]

        rc 3 (transient contention), rc 4 (store unusable — never retry) and
        rc 2 (bad request) must reach the user as three DIFFERENT outcomes.
        t1427_1 recorded that conflating 3 and 4 turns a permanent
        misconfiguration into an endless retry.
        """
        seen = {}
        for rc, out in ((3, "LOCK_BUSY"), (4, "store unusable"), (2, "bad id")):
            app = _mk_app(
                _FakeMon(async_list="%5\t%1"), rejected_rc=rc, rejected_out=out
            )
            app._find_own_agent_snapshot = lambda: _snap("%1")
            _stub_capture(self, _async_return(_CLOSED_BLOCK))
            asyncio.run(app.action_pick_concerns())
            modal, callback = app.spy_pushed[0]
            callback(_pick_result(rejected=[modal._concerns[0]]))
            seen[rc] = app.spy_notify[-1]

        self.assertEqual(len(set(m for m, _ in seen.values())), 3, seen)
        self.assertIn("busy", seen[3][0].lower())
        self.assertEqual(seen[3][1], "warning")
        self.assertIn("not retrying", seen[4][0].lower())
        self.assertEqual(seen[4][1], "error")
        self.assertEqual(seen[2][1], "error")
        self.assertNotIn("busy", seen[4][0].lower())

    def test_store_is_prefetched_and_passed_to_the_picker(self):
        app = _mk_app(
            _FakeMon(async_list="%5\t%1"),
            rejected_out=(
                "REJECTED:r1|2026-08-05T14:02:11Z|plan-challenge|"
                "- [high | a] body with | a pipe"
            ),
        )
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())

        self.assertEqual(app.spy_rejected[0][0], ["list", "1427_2", "--machine"])
        modal, _ = app.spy_pushed[0]
        self.assertFalse(modal._store_unavailable)
        self.assertEqual(len(modal._rejected_entries), 1)
        entry = modal._rejected_entries[0]
        self.assertEqual(entry.id, "r1")
        # The marker line is last on the wire BECAUSE it contains `|`.
        self.assertEqual(entry.marker_line, "- [high | a] body with | a pipe")

    def test_empty_store_sentinel_yields_no_entries(self):
        app = _mk_app(_FakeMon(async_list="%5\t%1"), rejected_out="NO_REJECTIONS")
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertEqual(modal._rejected_entries, [])
        self.assertFalse(modal._store_unavailable)


class CaptureArgvTests(unittest.TestCase):
    """What ``capture_shadow_text`` actually runs (t1187).

    Every other test in this file stubs the helper out, so nothing sees the real
    CLI invocation — and the whole t1187 capture fix lives in that argv. Driven
    through ``mm.`` rather than ``mc.`` on purpose: that is the exact binding
    minimonitor's own call sites resolve.
    """

    def _run_capture(self, **kwargs):
        recorded: dict = {}

        class _FakeProc:
            returncode = 0

            async def communicate(self):
                return (b"captured text", b"")

        async def _fake_exec(*argv, **kw):
            recorded["argv"] = list(argv)
            recorded["env"] = kw.get("env")
            return _FakeProc()

        orig = asyncio.create_subprocess_exec
        asyncio.create_subprocess_exec = _fake_exec
        try:
            out = asyncio.run(mm.capture_shadow_text("%5", **kwargs))
        finally:
            asyncio.create_subprocess_exec = orig
        return out, recorded

    def test_uses_plan_review_depth(self):
        out, rec = self._run_capture()
        self.assertEqual(out, "captured text")
        # `--any-pane` opts this reader out of the helper's wrong-pane refusal
        # (t1319) — see the rationale docstring on the matching test in
        # tests/test_shadow_seam.py. Do not copy it to a model-supplied caller.
        self.assertEqual(rec["argv"][1:], ["--deep", "--any-pane", "%5"])
        self.assertTrue(rec["argv"][0].endswith("aitask_shadow_capture.sh"))
        # No override => inherit the ambient environment.
        self.assertIsNone(rec["env"])

    def test_lines_override_sets_plan_capture_lines(self):
        _, rec = self._run_capture(lines=mm._SHADOW_DEEP_RETRY_LINES)
        # The deeper retry changes the depth, never the target or the flags.
        self.assertEqual(rec["argv"][1:], ["--deep", "--any-pane", "%5"])
        self.assertEqual(
            rec["env"]["SHADOW_PLAN_CAPTURE_LINES"],
            str(mm._SHADOW_DEEP_RETRY_LINES),
        )
        self.assertIn("PATH", rec["env"])  # inherited, not replaced


class LaunchShadowGuardTests(unittest.TestCase):
    def test_refuses_duplicate_shadow_via_sync_reader(self):
        mon = _FakeMon(sync_list="%5\t%1")  # an existing shadow bound to %1
        app = _mk_app(mon)
        app._find_own_agent_snapshot = lambda: _snap("%1")

        calls: list = []
        # Rebind on monitor_core: the spawn body was lifted there (t1216_4), so a
        # rebind on `mm` would intercept nothing and reach real tmux.
        launchers = ("launch_split_pane", "launch_window_pane")
        orig = {name: getattr(mc, name) for name in launchers}
        for name in launchers:
            setattr(mc, name, lambda *a, **k: (calls.append((a, k)),
                                               (None, None, None))[1])
        try:
            app.action_launch_shadow()
        finally:
            for name, fn in orig.items():
                setattr(mc, name, fn)

        self.assertEqual(calls, [])  # never spawned a shadow
        self.assertTrue(
            any("already running" in m.lower() for m, _ in app.spy_notify)
        )
        # Guard used the SYNC reader — no async query issued (no await trap).
        self.assertTrue(mon.sync_calls)
        self.assertEqual(mon.async_calls, [])


class AutoOfferTests(unittest.TestCase):
    def _app(self, capture_value, async_list="%5\t%1"):
        app = _mk_app(_FakeMon(async_list=async_list))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(capture_value))
        return app

    def test_unclosed_block_does_not_fire(self):
        app = self._app(_UNCLOSED_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app.spy_notify, [])
        self.assertEqual(app._last_concern_block_payload, {})

    def test_closed_block_fires_once(self):
        app = self._app(_CLOSED_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        asyncio.run(app._maybe_offer_concerns())  # same block, second tick
        self.assertEqual(len(app.spy_notify), 1)

    def test_codex_bullet_block_fires_once(self):
        """The auto-offer badges a Codex shadow's `• ` block (t1892)."""
        app = self._app(_codex_bullet_block())
        asyncio.run(app._maybe_offer_concerns())
        asyncio.run(app._maybe_offer_concerns())  # same block, second tick
        self.assertEqual(len(app.spy_notify), 1)
        self.assertNotEqual(app.spy_notify[0][1], "warning")

    def test_surrounding_churn_does_not_refire(self):
        app = self._app(_CLOSED_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 1)
        # Same concern block, different surrounding pane text -> still one hint.
        _stub_capture(self, _async_return(
            "NEW PROMPT LINE\n" + _CLOSED_BLOCK + "\n$ "
        ))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 1)

    def test_changed_concern_refires(self):
        app = self._app(_CLOSED_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        changed = _CLOSED_BLOCK.replace(
            "double-commits the lock", "leaks a file handle"
        )
        _stub_capture(self, _async_return(changed))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 2)

    def test_repeat_round_with_identical_concerns_refires(self):
        """The dedup lift (t1159_1): a round-2 review re-raising the SAME
        concerns is news — the shadow re-reviewed and stands by them. The
        payload-keyed dedup alone would silently swallow it."""
        app = self._app(_ROUND1_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 1)
        _stub_capture(self, _async_return(_ROUND2_BLOCK))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 2)
        # The toast names the round of the re-offer.
        self.assertIn("(round 2)", app.spy_notify[1][0])

    def test_identical_round_still_fires_once(self):
        """Same round, same concerns, re-captured → one notify, as today."""
        app = self._app(_ROUND1_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 1)

    def test_metadata_only_block_stays_silent(self):
        """A clean-round record has no items ⇒ the strict trigger stays False
        and the auto-offer neither toasts nor warns (t1159_1)."""
        app = self._app(_METADATA_ONLY_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app.spy_notify, [])

    def test_no_shadow_skips_silently(self):
        app = self._app(_CLOSED_BLOCK, async_list="%1\t\n%6\t%2")  # no shadow
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app.spy_notify, [])

    def test_truncated_head_warns_once_per_pane(self):
        """A clipped block is reported, not swallowed — but only once (t1187).

        The auto-offer never retries deeper (it runs every tick); it names the
        capture window so the user can deepen it or press 'c', which does retry.
        """
        app = self._app(_HEAD_TRUNCATED)
        asyncio.run(app._maybe_offer_concerns())
        asyncio.run(app._maybe_offer_concerns())  # still truncated, second tick
        self.assertEqual(
            app.spy_notify, [(mm._SHADOW_TRUNCATED_MSG, "warning")]
        )
        self.assertEqual(app._truncation_warned, {"%5"})

    def test_malformed_only_block_warns_once_per_pane(self):
        """A complete-but-unparseable block is the same silent false negative.

        `has_concern_block` is false because nothing parsed, so without this the
        auto-offer stays completely quiet about a review the shadow did emit
        (t1274).
        """
        app = self._app(_MALFORMED_ONLY_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        asyncio.run(app._maybe_offer_concerns())  # same block, second tick
        self.assertEqual(len(app.spy_notify), 1)
        message, severity = app.spy_notify[0]
        self.assertEqual(severity, "warning")
        self.assertIn("could not be parsed", message)
        self.assertEqual(app._unparsed_warned, {"%5"})
        self.assertEqual(app._truncation_warned, set())

    def test_block_free_pane_never_warns_about_unparsed_lines(self):
        """Negative control: the warning is about a BLOCK, not any pane text."""
        app = self._app("just some agent output\n- [not a marker] prose\n")
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app.spy_notify, [])
        self.assertEqual(app._unparsed_warned, set())

    def test_complete_block_rearms_the_unparsed_warning(self):
        app = self._app(_MALFORMED_ONLY_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app._unparsed_warned, {"%5"})
        # A parseable block arrives: normal hint, and the pane is re-armed.
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app._unparsed_warned, set())
        # Malformed again later -> warns again rather than staying silent.
        _stub_capture(self, _async_return(_MALFORMED_ONLY_BLOCK))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app._unparsed_warned, {"%5"})
        self.assertEqual(
            sum(1 for _, sev in app.spy_notify if sev == "warning"), 2
        )

    def test_complete_block_rearms_the_truncation_warning(self):
        app = self._app(_HEAD_TRUNCATED)
        asyncio.run(app._maybe_offer_concerns())
        # A complete block arrives: normal hint, and the pane is re-armed.
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app._truncation_warned, set())
        # Truncated again later -> warns again rather than staying silent.
        _stub_capture(self, _async_return(_HEAD_TRUNCATED))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(
            [m for m, _ in app.spy_notify].count(mm._SHADOW_TRUNCATED_MSG), 2
        )

    def test_no_block_at_all_stays_silent(self):
        """Negative control: silence is still correct when there is no block."""
        app = self._app("just some agent output\n")
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app.spy_notify, [])
        self.assertEqual(app._truncation_warned, set())

    def test_no_shadow_clears_stale_banner(self):
        app = self._app(_CLOSED_BLOCK, async_list="%1\t\n%6\t%2")  # no shadow
        app._shadow_read_recency = mm.ReadRecency(True, 1000.0, "%1", "%5")  # prior warning
        asyncio.run(app._maybe_offer_concerns())
        self.assertIsNone(app._shadow_feedback_stale)
        self.assertEqual(app._shadow_stale_banner_text, "")


def _assert_warning_still_standing(test, app):
    """The preserved-warning invariant, probed by MEANING not by a sentinel.

    Since t1493 the banner is re-rendered from the recorded verdict on every
    tick (it must also reflect block age, which the throttled read-recency
    compare never sees), so a "the literal string was not touched" assertion no
    longer describes the architecture. What must remain true is that an
    indeterminate read never *clears* a standing warning — so this asserts the
    verdict survived AND the banner still warns. Both fail if the code clears:
    the verdict would be False and the banner "".
    """
    test.assertIs(app._shadow_feedback_stale, True)
    test.assertTrue(
        app._shadow_stale_banner_text,
        "an indeterminate read CLEARED the standing staleness banner",
    )
    test.assertIn("stale", app._shadow_stale_banner_text.lower())


class ShadowFreshnessTests(unittest.TestCase):
    """Shadow-feedback staleness compare + display (t1104, timestamp model)."""

    # eps = max(2, refresh_seconds=3) = 3 for these apps.
    def _fresh_app(self, analyzed_at, last_change, capture="",
                   async_list="%5\t%1", option_ok=True, prior_recency=None):
        """Build an app whose shadow timeline can be advanced mid-test.

        `_shadow_feedback_stale` is a read-only property since t1493 (verdict
        and its `analyzed_at` are written as one `ReadRecency` tuple, so they
        cannot desync). Tests that need a prior standing warning pass
        `prior_recency=` rather than poking the attribute, which is what stops
        the direct assignment coming back.

        The stamp / last-change values live in one-element holders so a test can
        walk T0 -> T1 -> T2 on a SINGLE app, which is the only way to exercise
        the transition the live defect showed.
        """
        app = _mk_app(_FakeMon(async_list=async_list))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(capture))
        app._refresh_seconds = 3
        if prior_recency is not None:
            app._shadow_read_recency = prior_recency
        # `(ok, value)` per the real contract (t1451): `option_ok=False` is
        # "tmux could not answer", NOT a verified-unset option.
        app._stamp = ["" if analyzed_at is None else str(analyzed_at)]
        app._ok = [option_ok]
        app._opt_calls: list = []

        async def _opt(pane, option):
            app._opt_calls.append((pane, option))
            return (app._ok[0], app._stamp[0])

        app._monitor.get_pane_option = _opt
        # Spy the (sync) followed-pane last-change lookup so the cost gate and
        # the preserve-on-unobserved path are assertable.
        calls: list = []
        app._lcw = [last_change]

        def _lcw(pane):
            calls.append(pane)
            return app._lcw[0]

        app._monitor.get_last_change_wall = _lcw
        app._lcw_calls = calls
        return app

    def test_change_after_analysis_marks_stale(self):
        # Followed changed 10s after the shadow read it (> eps) ⇒ stale.
        app = self._fresh_app(1000.0, 1010.0)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_feedback_stale, True)
        # The default capture carries NO concern block, so since t1573 the
        # BANNER stays empty here — there is no feedback for it to call stale.
        # This test owns the read-recency VERDICT and its cost gate; the banner
        # for a real block is pinned in `StaleBannerTruthfulnessTests`.
        self.assertEqual(app._shadow_stale_banner_text, "")
        self.assertEqual(app._lcw_calls, ["%1"])

    def test_no_change_since_analysis_is_current(self):
        # Followed last changed before the shadow read it ⇒ current.
        app = self._fresh_app(1000.0, 995.0)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_feedback_stale, False)
        self.assertEqual(app._shadow_stale_banner_text, "")

    def test_within_epsilon_not_stale(self):
        # A change 2s after the read is inside eps (3s) — detection-lag jitter,
        # NOT a genuine move-on (this is the idle-render-settle false positive).
        app = self._fresh_app(1000.0, 1002.0)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_feedback_stale, False)

    def test_no_stamp_skips_last_change_lookup(self):
        # Shadow never analyzed — no warning, and the followed lookup is skipped.
        app = self._fresh_app(None, 1010.0)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_feedback_stale, False)
        self.assertEqual(app._shadow_stale_banner_text, "")
        self.assertEqual(app._lcw_calls, [])  # cost gate: never looked up

    def test_unobserved_followed_preserves_prior_stale(self):
        # Followed pane not observed yet (last-change None) must NOT clear a
        # standing 'stale' warning.
        app = self._fresh_app(1000.0, None, capture=_CLOSED_BLOCK)
        app._shadow_read_recency = mm.ReadRecency(True, 1000.0, "%1", "%5")
        app._shadow_stale_combined = True
        app._shadow_stale_banner_text = "PRIOR-WARNING"
        asyncio.run(app._maybe_offer_concerns())
        _assert_warning_still_standing(self, app)

    def test_malformed_stamp_preserves_prior_stale(self):
        app = self._fresh_app("not-a-number", 1010.0, capture=_CLOSED_BLOCK)
        app._shadow_read_recency = mm.ReadRecency(True, 1000.0, "%1", "%5")
        app._shadow_stale_combined = True
        app._shadow_stale_banner_text = "PRIOR-WARNING"
        asyncio.run(app._maybe_offer_concerns())
        _assert_warning_still_standing(self, app)

    def test_option_read_failure_preserves_prior_stale(self):
        """t1451, on the user-visible surface. `get_pane_option` used to return
        `""` on `rc != 0`, which `compute_shadow_staleness` read as "the shadow
        has never analyzed anything: nothing to warn about" — so a tmux timeout
        WIPED a standing staleness banner. An unverifiable read must preserve
        whatever the user is already being shown.

        Note the stamp is deliberately empty, exactly as the old failure path
        produced it: this fails against the pre-fix code (the banner clears)
        rather than merely re-asserting the fixed shape.
        """
        app = self._fresh_app(None, 1010.0, option_ok=False,
                              capture=_CLOSED_BLOCK)
        app._shadow_read_recency = mm.ReadRecency(True, 1000.0, "%1", "%5")
        app._shadow_stale_combined = True
        app._shadow_stale_banner_text = "PRIOR-WARNING"
        asyncio.run(app._maybe_offer_concerns())
        _assert_warning_still_standing(self, app)
        # EXACTLY two lookups, both by block age, which needs them: the
        # banner's and the announcing toast's. The read-recency cost gate still
        # holds in both: were a failed read to look too, there would be more.
        # (Pre-t1573 these fixtures carried no block, so
        # both paths skipped and the count was 0; a standing warning about a
        # pane with no feedback is no longer a reachable state, which is why
        # the block is now part of the fixture.)
        self.assertEqual(app._lcw_calls, ["%1", "%1"])

    def test_auto_offer_notify_carries_stale_marker(self):
        app = self._fresh_app(1000.0, 1010.0, capture=_CLOSED_BLOCK)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 1)
        self.assertIn("STALE", app.spy_notify[0][0])

    def test_format_stale_duration(self):
        f = format_stale_duration
        self.assertEqual(f(5), "5s")
        self.assertEqual(f(65), "1m05s")
        self.assertEqual(f(3720), "1h02m")

    def test_freshness_throttled_to_every_other_tick(self):
        # Two ticks ⇒ the compare (and its pane lookups) runs only once.
        app = self._fresh_app(1000.0, 1010.0)
        asyncio.run(app._maybe_offer_concerns())  # tick 1 — runs
        asyncio.run(app._maybe_offer_concerns())  # tick 2 — skipped
        self.assertEqual(len(app._lcw_calls), 1)
        asyncio.run(app._maybe_offer_concerns())  # tick 3 — runs
        self.assertEqual(len(app._lcw_calls), 2)


# Epoch of `_ROUND1_BLOCK`'s header (2026-08-11T14:03:27Z) and of
# `_ROUND2_BLOCK`'s (14:09:41Z). Pinned so a timeline can be built around them.
_R1_EPOCH = 1786457007.0
_R2_EPOCH = 1786457381.0


class _StalenessAppFixture(unittest.TestCase):
    """One app builder for every banner/freshness test in this module.

    Holds no tests of its own: `BlockAgeStalenessTests` (t1493) and
    `StaleBannerTruthfulnessTests` (t1573) both drive the SAME production path
    (`_maybe_offer_concerns` -> `_refresh_shadow_stale_banner` ->
    `_record_banner_staleness`), so one fixture keeps them from drifting into
    two subtly different timelines.
    """

    def _app(self, capture, analyzed_at, last_change, option_ok=True,
             phase=None):
        app = _mk_app(_FakeMon(async_list="%5\t%1"))
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(capture))
        app._refresh_seconds = 3
        app._stamp = ["" if analyzed_at is None else str(analyzed_at)]
        app._ok = [option_ok]
        app._opt_calls: list = []

        async def _opt(pane, option):
            app._opt_calls.append((pane, option))
            return (app._ok[0], app._stamp[0])

        app._monitor.get_pane_option = _opt
        app._lcw = [last_change]
        app._monitor.get_last_change_wall = lambda pane: app._lcw[0]
        if phase is not None:
            self._install_phase(app, phase)
        return app

    @staticmethod
    def _install_phase(app, phase):
        """Drive the advisory phase through the REAL resolution path.

        Only the two caches are faked (the idiom from
        `tests/test_minimonitor_gate_phase_row.py`), so the value still travels
        `_phase_signal_for_pane` -> `_phase_for_snap` -> `_gate_cache.phase_for`
        — the same three hops production uses. `app._phase` is a one-cell list
        the tests mutate between ticks to move the followed agent through the
        workflow; stubbing `_phase_signal_for_pane` itself would skip the hops
        and could not catch a wiring break.

        Two further cells carry the t2283 evidence: `app._source` is the phase
        signal's `source`, and `app._ledger` is what `ledger_identity_for`
        returns. The source defaults to a LIVE one, so a test that only moves
        `app._phase` drives a screen-observed transition, which is the t1573
        rule and retires on its own. A test that sets `"ledger"` has to change
        `app._ledger` as well before anything retires.
        """
        app._phase = [phase]
        app._source = ["workflow-prompt"]
        app._ledger = ["L0"]
        app._task_cache = SimpleNamespace(
            get_task_id_for_pane=lambda pane: "1573",
            get_task_info=lambda task_id, session=None: SimpleNamespace(),
        )
        app._gate_cache = SimpleNamespace(
            summary_for=lambda info: "",
            phase_for=lambda info, **kw: _wp.PhaseSignal(
                phase=app._phase[0], source=app._source[0]),
            ledger_identity_for=lambda info: app._ledger[0],
            clear=lambda: None,
        )
        return app


class BlockAgeStalenessTests(_StalenessAppFixture):
    """The third freshness signal, end to end through the app (t1493).

    The live defect: after round 1, three `refetch and recheck` rounds each
    re-read the pane and answered in PROSE — no block. Every refetch restamped
    `@aitask_shadow_analyzed_at`, so read recency said "current" and the picker
    re-offered round 1's concerns with no stale warning.
    """

    # -- the reported chronology, on ONE app ---------------------------------

    def test_prose_only_refetch_keeps_the_block_stale(self):
        """T0 offer -> T1 agent moves on -> T2 shadow re-reads, emits nothing.

        At T2 read recency flips to *current* (the shadow really did look), so
        pre-t1493 the banner cleared and `c` showed round 1 as fresh. Block age
        must hold the verdict at stale, because the BLOCK still predates T1.
        """
        # T0: round 1 emitted; agent last changed before it; shadow read it.
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 1)          # announced once
        self.assertIs(app._shadow_stale_combined, False)  # genuinely current
        self.assertEqual(app._shadow_stale_banner_text, "")

        # T1: the followed agent moves on. Shadow has not looked since.
        app._lcw[0] = _R1_EPOCH + 300
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True)
        self.assertIn("stale", app._shadow_stale_banner_text.lower())

        # T2: the shadow refetches (restamping) and answers in prose — the pane
        # still carries the SAME round-1 block. Read recency now says current.
        app._stamp[0] = str(_R1_EPOCH + 400)
        app._shadow_freshness_tick = 0  # ensure the throttled compare runs
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(
            app._shadow_feedback_stale, False,
            "read recency should read 'current' here — that is the trap",
        )
        self.assertIs(
            app._shadow_stale_combined, True,
            "block age must hold the verdict at stale after a prose-only "
            "refetch (t1493)",
        )
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW)
        # The toast must NOT re-fire: the block is unchanged, so the dedup
        # return is correct and the BANNER owns this transition.
        self.assertEqual(len(app.spy_notify), 1)

        # ...and pressing `c` now must label the concerns stale.
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertIs(modal._stale, True)

    # -- applicability: a pane with no block must behave as it always did ----

    def test_no_block_pane_is_not_dragged_into_unknown(self):
        """An explain-only shadow has no feedback whose age could be unknown."""
        app = self._app("just agent prose\n$ ", _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, False)
        self.assertEqual(app._shadow_stale_banner_text, "")

    def test_no_block_pane_reports_no_staleness_at_all(self):
        """FLIPPED by t1573 — this test used to pin the defect itself.

        It asserted that a no-block pane with stale READ RECENCY still renders
        "shadow feedback is stale". That is the `agent-pick-1566` banner: an
        explain-only shadow, zero concern markers in its whole scrollback, and a
        warning about feedback that was never produced. Read recency is a
        well-defined question here (the shadow really has not looked since the
        agent changed) — it is the *banner* that has nothing to be stale about,
        which is why the gate lives at the banner and read recency itself is
        untouched (see the companion assertion in
        `StaleBannerTruthfulnessTests`).
        """
        app = self._app("just agent prose\n$ ", _R1_EPOCH, _R1_EPOCH + 300)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, False)
        self.assertEqual(app._shadow_stale_banner_text, "")

    def test_a_pre_header_block_arriving_on_a_clean_pane_escalates(self):
        """The same-app transition, and the sharpest form of the applicability
        rule: no block (verdict False) -> a pre-round-header block appears.

        `False` is not a standing warning, so the move to `None` is an
        ESCALATION and must be recorded. A preserve rule that kept any prior
        non-None verdict would swallow it and keep presenting an unverifiable
        block as current — this task's own defect, one tick later.
        """
        app = self._app("just agent prose\n$ ", _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, False)
        self.assertEqual(app._shadow_stale_banner_text, "")

        _stub_capture(self, _async_return(_CLOSED_BLOCK))  # pre-header block
        app._shadow_freshness_tick = 0
        asyncio.run(app._maybe_offer_concerns())
        self.assertIsNone(app._shadow_stale_combined)
        self.assertIn("unknown", app._shadow_stale_banner_text.lower())

    def test_a_standing_warning_survives_a_drop_to_unknown(self):
        """The other side of the same rule: True must NOT be cleared.

        Paired with the test above so neither direction can be satisfied by a
        blanket policy — "always preserve" fails the escalation, "never
        preserve" fails this one.
        """
        # The warning must be BLOCK-AGE driven for this to be reachable: while
        # read recency is True the join returns True regardless, so combined
        # could never drop to None. Here the shadow has read recently
        # (analyzed_at is after the change) and only the block is old.
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH + 400, _R1_EPOCH + 300)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_feedback_stale, False)   # read recency: current
        self.assertIs(app._shadow_stale_combined, True)    # ...block age: stale
        standing = app._shadow_stale_banner_text
        self.assertEqual(standing, SHADOW_STALE_NARROW)

        # The round header is lost (capture degrades / an older block scrolls
        # into the window), so block age becomes unknowable: combined -> None.
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        app._shadow_freshness_tick = 0
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True)
        self.assertEqual(app._shadow_stale_banner_text, standing)

    def test_pre_header_block_reads_unknown_not_current(self):
        """Requirement 3's negative control, one fixture away from the case
        above: a block IS present, so its unknown age is real uncertainty."""
        app = self._app(_CLOSED_BLOCK, _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIsNone(app._shadow_stale_combined)
        self.assertIsNot(app._shadow_stale_combined, False)
        self.assertIn("unknown", app._shadow_stale_banner_text.lower())

    def test_pre_header_block_reaches_the_picker_as_unknown(self):
        app = self._app(_CLOSED_BLOCK, _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertIsNone(modal._stale)
        self.assertIsNot(modal._stale, False)

    # -- picker snapshot coherence -------------------------------------------

    def test_picker_uses_its_own_capture_not_the_tick_cache(self):
        """A newer round arriving between the tick and the keypress.

        Reusing `_shadow_stale_combined` would label round 2's concerns with
        round 1's freshness — confidently and wrongly.
        """
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH + 300)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True)  # cached: stale

        # Round 2 lands, produced AFTER the agent's last change — and the
        # shadow necessarily re-read the pane to produce it, so its stamp
        # advances too. Both signals are now genuinely current.
        app._stamp[0] = str(_R2_EPOCH)
        _stub_capture(self, _async_return(_ROUND2_BLOCK))
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertEqual(modal._block_meta.round, 2)
        self.assertIs(
            modal._stale, False,
            "the picker labelled round 2 with the cached round-1 verdict",
        )

    def test_picker_sees_a_staleness_that_arrived_after_the_tick(self):
        """The inverse: cached fresh, stale by the time `c` is pressed."""
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, False)

        app._lcw[0] = _R1_EPOCH + 300  # agent moves on, no new tick
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertIs(modal._stale, True)

    def test_picker_recomputes_read_recency_on_every_press(self):
        """Not only when the cache is indeterminate — proven by call count."""
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())
        before = len(app._opt_calls)
        asyncio.run(app.action_pick_concerns())
        self.assertEqual(len(app._opt_calls), before + 1)

    def test_picker_carries_a_detail_naming_the_round_and_the_gap(self):
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH + 300)
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertIn("round 1", modal._stale_detail)
        self.assertIn("5m00s", modal._stale_detail)  # 300s, not now-reviewed

    # -- write-back: one rule per value --------------------------------------

    def test_block_age_alone_establishes_stale_despite_unreadable_stamp(self):
        """The case a blanket `read_stale is not None` gate would discard."""
        app = self._app(_ROUND1_BLOCK, None, _R1_EPOCH + 300, option_ok=False)
        asyncio.run(app.action_pick_concerns())
        modal, _ = app.spy_pushed[0]
        self.assertIs(modal._stale, True)
        self.assertIs(app._shadow_stale_combined, True)
        # Read recency itself was NOT written — it stayed indeterminate.
        # Probed with the same default the property uses: `_mk_app` builds via
        # __new__, so "never written" shows up as the attribute being absent.
        self.assertIsNone(
            getattr(app, "_shadow_read_recency", mm._UNKNOWN_RECENCY).stale
        )

    def test_indeterminate_everything_preserves_a_standing_warning(self):
        """Exercises the combined-None preserve branch specifically."""
        app = self._app(_CLOSED_BLOCK, None, _R1_EPOCH + 300, option_ok=False)
        app._shadow_stale_combined = True
        app._shadow_stale_banner_text = "PRIOR-WARNING"
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True)
        self.assertEqual(app._shadow_stale_banner_text, "PRIOR-WARNING")

    # -- the banner step runs unthrottled ------------------------------------

    def test_banner_updates_on_a_tick_the_throttled_compare_skips(self):
        """The read-recency compare costs a tmux read and runs every OTHER
        tick; block age is free and must be re-evaluated every tick, or the
        became-stale transition waits up to two ticks to appear."""
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())   # tick 1 (odd): compare runs
        opt_after_first = len(app._opt_calls)
        self.assertEqual(app._shadow_stale_banner_text, "")

        app._lcw[0] = _R1_EPOCH + 300              # agent moves on
        asyncio.run(app._maybe_offer_concerns())   # tick 2 (even): SKIPPED
        self.assertEqual(
            len(app._opt_calls), opt_after_first,
            "the throttled read-recency compare should not have run",
        )
        self.assertIs(app._shadow_stale_combined, True)
        self.assertIn("stale", app._shadow_stale_banner_text.lower())

    # -- toast tri-state ------------------------------------------------------

    def test_toast_marks_a_new_block_that_is_already_stale(self):
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH + 300)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIn("STALE", app.spy_notify[0][0])

    def test_toast_marks_unknown_freshness(self):
        app = self._app(_CLOSED_BLOCK, _R1_EPOCH, _R1_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIn("freshness unknown", app.spy_notify[0][0])

    def test_toast_is_clean_when_the_block_is_genuinely_current(self):
        app = self._app(_ROUND2_BLOCK, _R2_EPOCH, _R2_EPOCH - 10)
        asyncio.run(app._maybe_offer_concerns())
        self.assertNotIn("STALE", app.spy_notify[0][0])
        self.assertNotIn("unknown", app.spy_notify[0][0])


    # -- the toast reads for itself, once per announced block -----------------

    def _announce_on_a_skipped_tick(self, app, change):
        """Tick 1 stores a verdict about prose; the block arrives on tick 2,
        which skips the throttled compare."""
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app.spy_notify, [])
        self.assertEqual(len(app._opt_calls), 1)
        change()
        _stub_capture(self, _async_return(_ROUND2_BLOCK))
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(len(app.spy_notify), 1)
        return app.spy_notify[0][0]

    def test_toast_does_not_call_a_newly_current_block_stale(self):
        app = self._app("just prose", _R1_EPOCH, _R1_EPOCH + 100)
        toast = self._announce_on_a_skipped_tick(
            app, lambda: app._stamp.__setitem__(0, str(_R2_EPOCH - 5)))
        self.assertNotIn("STALE", toast)
        self.assertNotIn("unknown", toast)
        # The stored verdict and the banner keep their own cycle.
        self.assertIs(app._shadow_feedback_stale, True)
        self.assertIs(app._shadow_stale_combined, True)

    def test_toast_sees_a_block_go_stale_or_unknown(self):
        def agent_moved_on(app):
            app._lcw[0] = _R2_EPOCH + 300

        def read_fails(app):
            app._ok[0] = False

        def stamp_is_malformed(app):
            app._stamp[0] = "garbage"
        for change, word in ((agent_moved_on, "STALE"),
                             (read_fails, "freshness unknown"),
                             (stamp_is_malformed, "freshness unknown")):
            with self.subTest(change.__name__):
                app = self._app("just prose", _R1_EPOCH, _R1_EPOCH - 10)
                toast = self._announce_on_a_skipped_tick(
                    app, lambda: change(app))
                self.assertIn(word, toast)
                self.assertIs(app._shadow_feedback_stale, False)

    def test_an_unreadable_verdict_does_not_clear_a_standing_warning(self):
        app = self._app("just prose", _R1_EPOCH, _R1_EPOCH + 100)
        toast = self._announce_on_a_skipped_tick(
            app, lambda: app._ok.__setitem__(0, False))
        self.assertIs(app._shadow_stale_combined, True)
        self.assertIn("STALE", toast)

    def test_the_extra_read_happens_only_when_a_block_is_announced(self):
        app = self._app(_ROUND2_BLOCK, _R2_EPOCH, _R2_EPOCH - 10)
        reads = []
        for _ in range(4):
            asyncio.run(app._maybe_offer_concerns())
            reads.append(len(app._opt_calls))
        self.assertEqual(len(app.spy_notify), 1)
        # Compare + announcement, skipped, compare, skipped.
        self.assertEqual(reads, [2, 2, 3, 3])


class StaleBannerTruthfulnessTests(_StalenessAppFixture):
    """The banner must only warn about feedback that exists and still applies.

    Two untrue assertions, from live use (t1573):

    1. An explain-only shadow — one asked to explain the screen, never to review
       — has no feedback at all, yet read recency drove the banner to "shadow
       feedback is stale". Observed on window `agent-pick-1566`: shadow pane
       `%287`, zero concern markers in its whole scrollback, two of ~38 usable
       columns spent saying something untrue.
    2. Once standing, the warning never went away: for a one-shot shadow read
       recency is permanently True after the agent types, and the preserve rule
       (correctly) never clears a standing True. Concerns about a *plan* stop
       mattering once the agent implements, and nothing said so.
    """

    _PROSE = "just agent prose\n$ "

    # -- 1. no feedback ⇒ no banner, in EVERY read-recency state --------------

    def test_an_explain_only_shadow_never_warns(self):
        """AC1, the `agent-pick-1566` reproduction.

        All three read-recency states are driven, because the defect was in the
        JOIN: gating only the True case would leave the same class of claim
        reachable through `None` ("freshness unknown" about nothing).
        """
        cases = (
            # (label, analyzed_at, last_change, option_ok, expected recency)
            ("stale read recency", _R1_EPOCH, _R1_EPOCH + 300, True, True),
            ("current read recency", _R1_EPOCH, _R1_EPOCH - 10, True, False),
            ("indeterminate read recency", None, _R1_EPOCH, False, None),
        )
        for label, analyzed, lcw, ok, expected in cases:
            with self.subTest(label):
                app = self._app(self._PROSE, analyzed, lcw, option_ok=ok)
                asyncio.run(app._maybe_offer_concerns())
                self.assertIs(
                    app._shadow_feedback_stale, expected,
                    "fixture did not produce the read-recency state it names",
                )
                self.assertEqual(
                    app._shadow_stale_banner_text, "",
                    f"banner asserted staleness about no feedback ({label})",
                )
                self.assertIs(app._shadow_stale_combined, False)

    def test_the_review_loop_still_sees_the_read_recency_verdict(self):
        """AC5 — and the negative control for the whole approach.

        The auto-recheck loop fires on `awaiting_input AND stale`, reading
        `_shadow_feedback_stale` (see `_service_review_loop`'s
        `stale_input = self._shadow_feedback_stale`). A "fix" that gated read
        recency itself — rather than the banner that consumes its join — would
        silence the loop as a side effect and still pass every banner assertion
        above. So the verdict is asserted True on exactly the tick whose banner
        is empty.
        """
        app = self._app(self._PROSE, _R1_EPOCH, _R1_EPOCH + 300)
        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app._shadow_stale_banner_text, "")
        self.assertIs(app._shadow_feedback_stale, True)
        self.assertEqual(
            app._shadow_read_recency.analyzed_at, _R1_EPOCH,
            "the recency tuple must still carry its stamp",
        )

    # -- 2. a real block still goes stale, unchanged (AC2) -------------------

    def test_a_real_block_still_goes_stale_by_read_recency(self):
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH + 300)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True)
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW)

    def test_a_real_block_still_goes_stale_by_block_age_alone(self):
        """The shadow DID re-read (recency current); only the block is old."""
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH + 400, _R1_EPOCH + 300)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_feedback_stale, False)
        self.assertIs(app._shadow_stale_combined, True)
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW)

    def test_a_head_truncated_block_is_never_retired(self):
        """No identifiable region ⇒ no identity ⇒ the warning always shows.

        "There is a block I cannot delimit" is not "there is no block": the
        first is uncertainty and must fail safe toward warning, the second is
        `age.applicable`'s question. A key of `None` must therefore never
        compare equal to a binding.
        """
        app = self._app(_HEAD_TRUNCATED, _R1_EPOCH, _R1_EPOCH + 300,
                        phase="PLAN")
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True)
        app._phase[0] = "IMPLEMENT"                      # would retire a keyed block
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True)
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW)

    # -- 3. phase retirement (AC3) -------------------------------------------

    def _standing(self, phase, capture=_ROUND1_BLOCK):
        """An app with a STANDING warning and its feedback bound to `phase`."""
        app = self._app(capture, _R1_EPOCH, _R1_EPOCH + 300, phase=phase)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True,
                      "precondition: a warning must be standing")
        return app

    def _tick(self, app):
        app._shadow_freshness_tick = 0   # let the throttled compare run again
        asyncio.run(app._maybe_offer_concerns())

    def test_leaving_the_planning_phase_retires_the_warning(self):
        app = self._standing("PLAN")
        app._phase[0] = "IMPLEMENT"
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, False)
        self.assertEqual(app._shadow_stale_banner_text, "")

    def test_leaving_implementation_review_retires_the_warning(self):
        app = self._standing("IMPLEMENT")
        app._phase[0] = "POSTIMPL"
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, False)
        self.assertEqual(app._shadow_stale_banner_text, "")

    def test_implementation_to_review_is_one_stage_and_retires_nothing(self):
        """REVIEW is IMPLEMENT's display refinement. Implementation
        feedback must stay up when the agent reaches its review prompt (that is
        when the user reads it), in both directions; leaving the stage still
        retires it."""
        for origin, later in (("IMPLEMENT", "REVIEW"), ("REVIEW", "IMPLEMENT")):
            with self.subTest(f"{origin} -> {later}"):
                app = self._standing(origin)
                app._phase[0] = later
                self._tick(app)
                self.assertIs(app._shadow_stale_combined, True)
                self.assertEqual(
                    app._shadow_stale_banner_text, SHADOW_STALE_NARROW)
        app = self._standing("REVIEW")
        app._phase[0] = "POSTIMPL"
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, False)

    def test_no_transition_involving_unknown_retires_the_warning(self):
        """The advisory anti-gating rule: an UNKNOWN phase must cost nothing.

        Both directions are covered — degrading INTO unknown must not suppress,
        and a block whose origin could never be bound (first seen while the
        phase was unknown) must not be suppressed by a later known phase either.
        """
        for origin, later in (("PLAN", "UNKNOWN"), ("UNKNOWN", "IMPLEMENT")):
            with self.subTest(f"{origin} -> {later}"):
                app = self._standing(origin)
                app._phase[0] = later
                self._tick(app)
                self.assertIs(app._shadow_stale_combined, True)
                self.assertEqual(
                    app._shadow_stale_banner_text, SHADOW_STALE_NARROW)

    def test_staying_in_the_same_phase_retires_nothing(self):
        app = self._standing("PLAN")
        self._tick(app)
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, True)
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW)

    def test_a_misclassified_known_phase_flap_restores_the_warning(self):
        """The discriminating case for derived-vs-latched retirement (t1573).

        A latch keyed on "a known->known transition happened" fails this
        PERMANENTLY: `PLAN -> IMPLEMENT` retires the block, and the way back,
        `IMPLEMENT -> PLAN`, is *also* a known->known transition, so it
        re-retires the same unchanged block. One misclassification would then
        hide a still-relevant plan-feedback warning forever — exactly what the
        advisory anti-gating rule forbids. Suppression is therefore a property
        of the CURRENT phase versus the feedback's origin, re-evaluated every
        tick, so the way back is free.
        """
        app = self._standing("PLAN")
        app._phase[0] = "IMPLEMENT"
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, False)   # retired
        self.assertEqual(app._shadow_stale_banner_text, "")

        app._phase[0] = "PLAN"                             # it was a misread
        self._tick(app)
        self.assertIs(
            app._shadow_stale_combined, True,
            "back in the origin phase, the plan feedback applies again — a "
            "transition latch could never recover here",
        )
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW)

    def test_a_replacement_shadow_pane_starts_unretired(self):
        """A new shadow's feedback is never born retired.

        The binding is keyed on `(shadow_pane, block_key)`, so this holds even
        in the worst case: the replacement pane serves the BYTE-IDENTICAL block
        while the phase never moves back. A fixture with a fresh round would
        pass with an unscoped binding too and prove nothing. There is
        deliberately NO intervening no-shadow tick — correctness must not depend
        on a reset having run.
        """
        app = self._standing("PLAN")
        app._phase[0] = "IMPLEMENT"
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, False)   # retired on %5

        app._monitor._async_list = "%6\t%1"                # the shadow is replaced
        self._tick(app)
        self.assertIs(
            app._shadow_stale_combined, True,
            "the new pane's block inherited the old pane's retirement",
        )
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW)

    def test_a_new_round_re_arms_the_banner(self):
        """Retirement is about ONE piece of feedback, not about the phase.

        A fresh round is the shadow saying something new — under the phase the
        agent is in now — so it must be able to go stale on its own terms with
        no further phase change.
        """
        app = self._standing("PLAN")
        app._phase[0] = "IMPLEMENT"
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, False)

        _stub_capture(self, _async_return(_ROUND2_BLOCK))  # new round, same items
        app._lcw[0] = _R2_EPOCH + 300                      # and the agent moved on
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, True)
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW)

    def test_the_picker_path_applies_the_same_gate(self):
        """`c` writes the banner too, so it cannot skip the gate.

        The value handed to the MODAL is deliberately ungated (the user is
        looking at that block and asked to act on it) — only the banner write
        is suppressed. Both are asserted here so the split cannot silently
        collapse either way.
        """
        app = self._standing("PLAN")
        app._phase[0] = "IMPLEMENT"
        asyncio.run(app.action_pick_concerns())
        self.assertEqual(app._shadow_stale_banner_text, "")
        self.assertIs(app._shadow_stale_combined, False)
        modal, _ = app.spy_pushed[0]
        self.assertIs(modal._stale, True, "the picker's own warning must stand")

    # -- risk-mitigation post-phase (t1573 plan, inline mitigations) ---------

    def test_a_block_leaving_the_capture_window_clears_the_banner(self):
        """INTENDED RESIDUAL of the feedback-existence gate, pinned on purpose.

        The gate is `age.applicable`, so it suppresses whenever the capture
        shows no block — including when a block that WAS warned about scrolls
        entirely out of the `--deep` window. That is deliberate rather than
        incidental: the banner describes the feedback the pane is showing, and a
        warning about a block no longer in the capture cannot be acted on (the
        `c` path takes its own deeper re-capture and is the recovery route).
        Pinning it here makes the behaviour a decision instead of an accident,
        and makes a future change to it visible.
        """
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH + 400, _R1_EPOCH + 300)
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_feedback_stale, False)   # block age drove it
        self.assertIs(app._shadow_stale_combined, True)

        _stub_capture(self, _async_return(self._PROSE))    # block scrolled away
        self._tick(app)
        self.assertIs(app._shadow_stale_combined, False)
        self.assertEqual(app._shadow_stale_banner_text, "")

    # -- 4. retirement needs NEW evidence (t2283) ------------------------------
    #
    # Live repro (thinking_app, window `agent-pick-587_5`): the shadow's block
    # appears while the agent sits in Claude's plan-approval dialog, so it binds
    # PLAN from the native tier. The user sends the feedback, the agent starts
    # working, and `compose` falls back to the LEDGER half — which still holds the
    # earlier round's `plan_approved` pass and reads IMPLEMENT the whole time.

    def _bound(self, phase, source, ledger):
        """A standing warning whose feedback is bound to (phase, source, ledger)."""
        app = self._app(_ROUND1_BLOCK, _R1_EPOCH, _R1_EPOCH + 300, phase=phase)
        app._source[0] = source
        app._ledger[0] = ledger
        asyncio.run(app._maybe_offer_concerns())
        self.assertIs(app._shadow_stale_combined, True,
                      "precondition: a warning must be standing")
        self.assertEqual(app._shadow_feedback_phase[2:], (phase, ledger),
                         "precondition: the origin binds phase AND ledger")
        return app

    def _assert_shown(self, app, msg=None):
        self.assertIs(app._shadow_stale_combined, True, msg)
        self.assertEqual(app._shadow_stale_banner_text, SHADOW_STALE_NARROW, msg)

    def _assert_retired(self, app, msg=None):
        self.assertIs(app._shadow_stale_combined, False, msg)
        self.assertEqual(app._shadow_stale_banner_text, "", msg)

    def _replan_timeline(self, app):
        """The agent works the feedback: IMPLEMENT from an UNCHANGED ledger."""
        app._phase[0], app._source[0] = "IMPLEMENT", "ledger"
        for _ in range(3):
            self._tick(app)

    def test_a_replan_after_an_approved_plan_keeps_the_warning(self):
        """AC1 — the defect. Shown from the first working tick, not at the dialog."""
        app = self._bound("PLAN", "native-prompt", "L0")
        self._replan_timeline(app)
        self._assert_shown(
            app, "a ledger state that predates the feedback retired it")

    def test_negative_control_the_pre_fix_predicate_hides_it(self):
        """AC7 — the same timeline under the verbatim pre-fix predicate.

        Proves the scenario above discriminates: with t1573's rule (any KNOWN
        differing phase retires, whatever its source) the banner is cleared for
        the whole re-plan — the observed bug.
        """
        app = self._bound("PLAN", "native-prompt", "L0")
        app._feedback_phase_retired = types.MethodType(
            _pre_fix_feedback_phase_retired, app)
        app._shadow_feedback_phase = None      # rebind under the old 3-tuple shape
        app._phase[0], app._source[0] = "PLAN", "native-prompt"
        self._tick(app)
        self._replan_timeline(app)
        self._assert_retired(app, "pre-fix rule should hide the banner here")

    def test_a_real_reapproval_retires_the_warning(self):
        """AC2 — the revised plan is approved: another `plan_approved` block is
        appended, so the ledger CONTENT changes while its PHASE stays IMPLEMENT.
        Retirement is still derived: flapping back to the origin restores it.
        """
        app = self._bound("PLAN", "native-prompt", "L0")
        self._replan_timeline(app)
        self._assert_shown(app)
        app._ledger[0] = "L1"                      # Step 7 recorded the approval
        self._tick(app)
        self._assert_retired(app)
        app._phase[0], app._source[0] = "PLAN", "native-prompt"
        self._tick(app)
        self._assert_shown(app, "retirement latched instead of re-deriving")

    def test_first_round_approval_retires(self):
        """AC3 — feedback raised before any approval: empty ledger -> a row."""
        app = self._bound("PLAN", "native-prompt", "E")
        app._phase[0], app._source[0], app._ledger[0] = "IMPLEMENT", "ledger", "L1"
        self._tick(app)
        self._assert_retired(app)

    def test_review_approval_retires(self):
        """AC4 — a `review_approved` append moves the ledger to POSTIMPL."""
        app = self._bound("IMPLEMENT", "workflow-prompt", "L1")
        app._phase[0], app._source[0], app._ledger[0] = "POSTIMPL", "ledger", "L2"
        self._tick(app)
        self._assert_retired(app)

    def test_feedback_bound_from_a_ledger_phase(self):
        """AC5 — bound while the agent was running (ledger-sourced origin)."""
        app = self._bound("IMPLEMENT", "ledger", "L0")
        app._phase[0] = "POSTIMPL"                 # differing, same ledger
        self._tick(app)
        self._assert_shown(app, "an unchanged ledger is not new evidence")
        app._source[0] = "workflow-prompt"         # observed on screen
        self._tick(app)
        self._assert_retired(app)
        app._source[0] = "ledger"                  # back to the unchanged ledger
        self._tick(app)
        self._assert_shown(app)
        app._ledger[0] = "L1"                      # new evidence
        self._tick(app)
        self._assert_retired(app)

    def test_an_underivable_ledger_identity_never_retires(self):
        """AC6 — `None` on either side is "unknown", never "changed"."""
        with self.subTest("bound None -> current L1"):
            app = self._bound("PLAN", "native-prompt", None)
            app._phase[0], app._source[0], app._ledger[0] = (
                "IMPLEMENT", "ledger", "L1")
            self._tick(app)
            self._assert_shown(app)
        with self.subTest("bound L0 -> current None"):
            app = self._bound("PLAN", "native-prompt", "L0")
            app._phase[0], app._source[0], app._ledger[0] = (
                "IMPLEMENT", "ledger", None)
            self._tick(app)
            self._assert_shown(app)
        with self.subTest("gate cache without ledger_identity_for"):
            app = self._bound("PLAN", "native-prompt", "L0")
            app._gate_cache = SimpleNamespace(
                summary_for=lambda info: "",
                phase_for=lambda info, **kw: _wp.PhaseSignal(
                    phase=app._phase[0], source=app._source[0]),
                clear=lambda: None,
            )
            app._phase[0], app._source[0] = "IMPLEMENT", "ledger"
            self._tick(app)
            self._assert_shown(app)

    def test_an_unresolved_task_never_retires_even_on_a_live_phase(self):
        """AC6, unresolved-task branch: no task ⇒ no phase evidence at all.

        `GateSummaryCache.phase_for(None, ...)` still composes the live tiers
        over an empty ledger half, so a native plan-approval dialog would come
        back as a KNOWN `PLAN` / `native-prompt` for a pane whose task is not
        even resolved. The fake `phase_for` below keeps returning that live
        signal WHATEVER `info` it gets, so without the early return in
        `_phase_evidence_for_pane` this would retire IMPLEMENT-bound feedback.
        """
        failures = (
            ("task id unresolved", "window_name"),
            ("task info unresolved", "get_task_info"),
        )
        for label, which in failures:
            with self.subTest(label):
                app = self._bound("IMPLEMENT", "workflow-prompt", "L0")
                app._phase[0], app._source[0] = "PLAN", "native-prompt"
                if which == "window_name":
                    app._find_own_agent_snapshot = (
                        lambda: _snap("%1", window_name="agent-raw-1"))
                else:
                    app._task_cache.get_task_info = (
                        lambda task_id, session=None: None)
                self._tick(app)
                self._assert_shown(app)

        with self.subTest("real GateSummaryCache, real compose"):
            dialog = _snap("%1", awaiting_input=True,
                           awaiting_input_kind="claude_plan_approval")
            real = mc.GateSummaryCache()
            # Pin the hazard against production: no task, yet a KNOWN live phase.
            sig = real.phase_for(
                None, screen_text="", awaiting_input=True,
                awaiting_input_kind="claude_plan_approval", agent="claude",
                current_command="claude")
            self.assertEqual((sig.phase, sig.source), ("PLAN", "native-prompt"))

            app = self._bound("IMPLEMENT", "workflow-prompt", "L0")
            app._find_own_agent_snapshot = lambda: dialog
            app._gate_cache = real
            app._task_cache.get_task_info = lambda task_id, session=None: None
            self._tick(app)
            self._assert_shown(app)

    def test_an_unattributed_known_phase_needs_ledger_evidence(self):
        """An unrecognised source fails toward showing (allow-list of live ones)."""
        app = self._bound("PLAN", "native-prompt", "L0")
        app._phase[0], app._source[0] = "IMPLEMENT", "none"
        self._tick(app)
        self._assert_shown(app)
        app._ledger[0] = "L1"
        self._tick(app)
        self._assert_retired(app)


def _pre_fix_feedback_phase_retired(self, snap, shadow_pane, capture_text):
    """VERBATIM pre-t2283 `MiniMonitorApp._feedback_phase_retired` (body only).

    The negative control for `test_negative_control_the_pre_fix_predicate_hides_it`
    — kept identical to the shipped t1573 predicate so the control proves the
    timeline discriminates against the real old rule, not a paraphrase of it.
    """
    key = self._shadow_feedback_key(capture_text)
    if key is None:
        return False  # cannot identify the feedback ⇒ never suppress it
    signal = self._phase_signal_for_pane(snap)
    phase = getattr(signal, "phase", _wp.UNKNOWN_PHASE)
    known = bool(phase) and phase != _wp.UNKNOWN_PHASE
    bound = getattr(self, "_shadow_feedback_phase", None)
    if bound is None or bound[0] != shadow_pane or bound[1] != key:
        self._shadow_feedback_phase = (
            (shadow_pane, key, phase) if known else None
        )
        return False
    return known and phase != bound[2]


class BlockEvidenceCouplingTests(unittest.TestCase):
    """`age.applicable` IS the feedback-existence predicate — a tripwire.

    `_record_banner_staleness` uses `BlockAge.applicable` as its "does feedback
    exist?" gate rather than calling `contains_block_evidence` a second time,
    on the strength of `compute_block_age_staleness`'s docstring ("this
    function, and only this function, decides applicability"). That equivalence
    is load-bearing and enforced nowhere, so an edit to the producer could
    unhook the banner gate silently. This fails first if it ever diverges.
    """

    def test_applicability_is_exactly_the_block_evidence_predicate(self):
        for label, text in (
            ("prose only", "just agent prose\n$ "),
            ("empty", ""),
            ("closed block", _CLOSED_BLOCK),
            ("unclosed block", _UNCLOSED_BLOCK),
            ("head truncated", _HEAD_TRUNCATED),
            ("malformed markers only", _MALFORMED_ONLY_BLOCK),
            ("round headed", _ROUND1_BLOCK),
            ("metadata only", _METADATA_ONLY_BLOCK),
        ):
            with self.subTest(label):
                self.assertIs(
                    mc.compute_block_age_staleness(text, None, 3.0).applicable,
                    contains_block_evidence(text),
                    "the banner gate reads `applicable` as the "
                    "feedback-existence predicate (see "
                    "MiniMonitorApp._record_banner_staleness)",
                )


# ===========================================================================
# Auto-recheck loop wiring (t1159_2)
# ===========================================================================

import os as _os
import re as _re

sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))

import review_loop_fixtures as _rlfx  # noqa: E402
import composer_render as _composer_render  # noqa: E402  (t2275)

#: The canonical "composer holds typed text" captures: while one is the fake's
#: `typed_tail`, it stands for "the composer holds exactly what was typed" and
#: the readback renders that text into the agent's composer (t2275).
_TYPED_RENDER = {
    _rlfx.CLAUDE_TYPED_RAW: "claude",
    _rlfx.CODEX_TYPED_RAW: "codex",
    _rlfx.OPENCODE_TYPED_RAW: "opencode",
}
from monitor import review_loop as _rl  # noqa: E402
from monitor.monitor_shared import workflow_phase as _wp  # noqa: E402


class _LoopFakeMon(_FakeMon):
    """Gateway stub for the loop tests: dispatches on the tmux verb.

    ``list-panes`` serves the shadow lookup; ``capture-pane`` serves the raw
    readiness tail (a per-call queue whose last value sticks, so a test can
    change what the FIRE-time fresh capture sees). ``send_keys`` records every
    delivery and pops programmable results (default success). Discovery
    liveness facts are settable sets.
    """

    def __init__(self, async_list="", raw_tail="", list_rc=0, capture_rc=0):
        super().__init__(async_list=async_list)
        self.raw_tails = [raw_tail]
        self.list_rc = list_rc
        self.capture_rc = capture_rc
        self.sent: list = []
        self.send_results: list = []
        self.on_capture = None
        self.discovered: set = set()
        self.enumerated: set = set()
        # --- composer model (t1525) ---
        # Delivery now READS BACK the pane between its keystrokes, so the fake
        # has to behave like a composer: a literal write puts text in it, an
        # Enter submits and clears it. Without this the pre-Enter gate would
        # see the at-rest tail and veto every fire, and each fire test would
        # have to hand-script the readback.
        #
        # The gate proves the composer's PAYLOAD (t2274/t2275), so the readback
        # must show the text that was actually typed: while `typed_tail` is one
        # of the canonical typed captures (`_TYPED_RENDER`), the capture is the
        # typed text rendered into that agent's measured composer at
        # `shadow_width` (`composer_render`, checked against every genuine
        # capture in `shadow_recheck_fixtures`). Any other `typed_tail` (a
        # dialog, an at-rest screen) is served verbatim.
        self.composer_text = ""
        self.submitted = False
        self.typed_tail = _rlfx.CLAUDE_TYPED_RAW
        self.shadow_width = 60           # `#{pane_width}`: shadow_pane_width's default
        self.pane_width_reply = None     # override the width ANSWER only (a resize)
        # Emulate the t1525 bug itself: the Enter is accepted by tmux (rc 0)
        # but eaten by the TUI, so the text stays put.
        self.swallow_enter = False
        # Optional tail served AFTER a successful submit, for tests that need
        # the post-Enter verifier to see a specific verdict.
        self.post_submit_tail = None
        # --- pane-mode model (t2001) ---
        # `#{pane_in_mode}` is the tmux MODE-STACK DEPTH (measured: "2" with
        # clock-mode under copy-mode), so it is a count string, not a flag.
        # While it is non-zero, `send_keys` behaves as real tmux does: the
        # keys go to the mode, rc is still success, and nothing reaches the
        # composer — which is what makes pre-fix code reproduce the reported
        # `text_not_in_composer` disarm rather than an artificial one.
        self.pane_in_mode = "0"
        self.mode_name = ""
        self.mode_rc = 0
        self.mode_queries = 0
        self.swallowed_by_mode = 0
        # Called with the fake BEFORE each mode reply is built, so a test can
        # flip the mode, or disarm/re-arm, inside that await.
        self.on_mode_query = None
        # Called with the fake AFTER each mode reply is built (t2309).
        self.after_mode_reply = None
        # --- run-identity + guarded-Enter model (t2309) ---
        # The delivery reads the shadow RUN before the write and presses Enter
        # through `monitor_core.guarded_send_key`: one `if-shell -F` whose
        # condition this fake EVALUATES against its own state (frozen record,
        # the run's pane_pid, the server pid, the mode depth), exactly the
        # terms tmux evaluates, then an acked read-back. `run_pid` is the
        # process now in the pane: change it after the identity read to model
        # a respawned/replaced shadow.
        self.shadow_pid = "4242"
        self.run_pid = "4242"
        self.server_pid = "777"
        self.frozen = ""
        self.identity_rc = 0
        self.identity_queries = 0
        self.on_identity_query = None
        # Per guarded Enter: True = the ack read-back finds nothing (the key's
        # fate is unknown, though it was evaluated normally).
        self.ack_lost: list = []
        self.enter_dispatches = 0
        self.enter_skips = 0
        self._ack = ""

    async def tmux_run_async(self, args, timeout=5.0):
        self.async_calls.append(args)
        await asyncio.sleep(0)  # a real await, so gather() interleaves here
        if args[0] == "list-panes":
            return (self.list_rc, self._async_list)
        if args[0] == "capture-pane":
            if self.on_capture is not None:
                self.on_capture()
            return (self.capture_rc, self._capture_tail())
        if args[0] == "display-message" and args[-1] == mc.RUN_IDENTITY_FORMAT:
            # The shadow run identity, read before the write (t2309): not a
            # mode query, so `mode_queries` stays an exact count.
            self.identity_queries += 1
            if self.on_identity_query is not None:
                self.on_identity_query(self)
            pane = args[args.index("-t") + 1]
            return (self.identity_rc,
                    f"{pane}\t{self.run_pid}\t{self.server_pid}\t{self.frozen}\t\n")
        if args[0] == "display-message" and "pane_width" in args[-1]:
            # The composer proof's width read: not a mode query (t2275).
            pane = args[args.index("-t") + 1]
            width = (self.shadow_width if self.pane_width_reply is None
                     else self.pane_width_reply)
            return (0, f"{pane}\t{width}\n")
        if args[0] == "display-message":
            self.mode_queries += 1
            if self.on_mode_query is not None:
                self.on_mode_query(self)
            pane = args[args.index("-t") + 1]
            reply = (self.mode_rc,
                     f"{pane}\t{self.pane_in_mode}\t{self.mode_name}\n")
            if self.after_mode_reply is not None:
                # AFTER the answer is fixed: a mode entered here is one the
                # read did not see -- the one-round-trip race (t2309).
                self.after_mode_reply(self)
            return reply
        return (0, "")

    def in_mode(self):
        return self.pane_in_mode not in ("", "0")

    def _guard_holds(self, cond):
        """Evaluate a `monitor_core.dispatch_condition` the way tmux would."""
        m_pid = _re.search(r"#\{==:#\{pane_pid\},([0-9]+)\}", cond)
        m_srv = _re.search(r"#\{==:#\{pid\},([0-9]+)\}", cond)
        assert m_pid and m_srv and "#{==:#{@aitask_frozen},}" in cond \
            and mc.PANE_NOT_IN_MODE in cond, cond
        return (not self.frozen and m_pid.group(1) == self.run_pid
                and m_srv.group(1) == self.server_pid and not self.in_mode())

    def tmux_run(self, args, timeout=5.0):
        # The guarded Enter (t2309): if-shell, ack read-back, unset, reason.
        if args[0] == "if-shell":
            pane = args[args.index("-t") + 1]
            cond, on_true = args[-3], args[-2]
            assert on_true.startswith(f"send-keys -t {pane} Enter ;"), args
            nonce = _re.search(r"@aitask_dispatch_ack ([0-9a-f]+):sent", on_true).group(1)
            self.enter_dispatches += 1
            lost = self.ack_lost.pop(0) if self.ack_lost else False
            if self._guard_holds(cond):
                self.sent.append((pane, "Enter", False))
                if not self.swallow_enter:
                    self.composer_text = ""
                    self.submitted = True
                self._ack = "" if lost else f"{nonce}:sent"
            else:
                self.enter_skips += 1
                self._ack = "" if lost else f"{nonce}:skipped"
            return 0, ""
        if args[0] == "display-message" and args[-1] == mc.DISPATCH_ACK_FORMAT:
            pane = args[args.index("-t") + 1]
            return 0, f"{pane}\t{self.server_pid}\t{self._ack}\n"
        if args[0] == "set-option" and mc.DISPATCH_ACK_OPTION in args:
            self._ack = ""
            return 0, ""
        if args[0] == "display-message":            # the skip reason
            pane = args[args.index("-t") + 1]
            return 0, (f"{pane}\t{self.run_pid}\t{self.server_pid}\t{self.frozen}"
                       f"\t{self.pane_in_mode}\n")
        return super().tmux_run(args, timeout)

    def _capture_tail(self):
        if self.composer_text:              # composer holds unsubmitted text
            agent = _TYPED_RENDER.get(self.typed_tail)
            if agent is None:
                return self.typed_tail
            return _composer_render.render(agent, self.shadow_width,
                                           self.composer_text)
        if self.submitted and self.post_submit_tail is not None:
            return self.post_submit_tail
        return (self.raw_tails.pop(0) if len(self.raw_tails) > 1
                else self.raw_tails[0])

    def send_keys(self, pane_id, keys, literal=False):
        self.sent.append((pane_id, keys, literal))
        ok = self.send_results.pop(0) if self.send_results else True
        if ok and self.in_mode():
            # Swallowed by the mode, exactly as tmux does: rc 0, app untouched.
            self.swallowed_by_mode += 1
        elif ok:
            if literal:
                self.composer_text = keys
            elif keys == "Enter" and not self.swallow_enter:
                self.composer_text = ""
                self.submitted = True
        return ok

    def last_discovered_agents(self):
        return self.discovered

    def last_enumerated_sessions(self):
        return self.enumerated


_SHADOW_LIST_CLAUDE = "%5\t%1\tclaude\t4242\n%6\t\tzsh\t7\n"
_SHADOW_LIST_CODEX = "%5\t%1\tcodex\t4243\n"
_SHADOW_LIST_OPENCODE = "%5\t%1\topencode\t4244\n"
# After t1520 NO member of agent_keys.AGENT_KEYS lacks a readiness detector, so
# the "resolved agent, no detector" branch has no real-agent subject left. It is
# exercised with a SYNTHETIC key instead — which is not a contrivance: it is
# exactly the state a FUTURE agent wired into AGENT_KEYS ahead of its detector
# will be in, and the branch exists for it. Losing the subject would delete the
# guard rather than the need for it.
#
# The resolver MUST be overridden in these tests (see `_resolve_undetected`):
# the real two-rung lookup would answer "" for an unknown command, landing on
# the neighbouring "could not resolve" branch and silently proving the wrong
# thing — and would shell out to pgrep/ps against a live pid to do it.
_UNDETECTED_KEY = "futureagent"
_SHADOW_LIST_UNDETECTED = "%5\t%1\tfutureagent\t4246\n"


def _resolve_undetected(_command, _pid, _pane_id):
    async def _run():
        return _UNDETECTED_KEY
    return _run()
# The measured wrapper shape: Codex reports `node`, so only the pid-driven
# second rung can resolve it (t1509).
_SHADOW_LIST_NODE = "%5\t%1\tnode\t4245\n"
_SHADOW_LIST_NONE = "%6\t\tzsh\n"


def _stub_drain(test, mon=None):
    """Bind minimonitor's inter-keystroke drain seam for one test (t1525).

    Returns the list of recorded durations. Every fire pays two real
    `COMPOSER_DRAIN_SECONDS` sleeps in production; rebinding the module-level
    seam keeps the suite fast AND turns the delay into an asserted contract
    instead of an invisible sleep. When ``mon`` is given, a ``DRAIN`` sentinel
    is appended to ``mon.sent`` too, so a test can assert the drain's POSITION
    relative to the keystrokes rather than merely its duration.
    """
    if not hasattr(test, "_orig_drain"):
        test._orig_drain = mm._composer_drain
        test.addCleanup(setattr, mm, "_composer_drain", test._orig_drain)
    recorded: list = []

    async def _fake(seconds):
        recorded.append(seconds)
        if mon is not None:
            mon.sent.append(("DRAIN", seconds, None))

    mm._composer_drain = _fake
    return recorded


def _loop_app(test, *, async_list=_SHADOW_LIST_CLAUDE,
              raw_tail=None, tick_text=_ROUND1_BLOCK, stale=True,
              awaiting=True, capture_rc=0, list_rc=0, record_drain=False,
              typed_tail=None):
    """An app whose followed agent satisfies the trigger by default."""
    mon = _LoopFakeMon(
        async_list=async_list,
        raw_tail=raw_tail if raw_tail is not None else _rlfx.CLAUDE_AT_REST_RAW,
        list_rc=list_rc, capture_rc=capture_rc)
    # The typed-composer tail the fake serves between the prompt write and the
    # Enter must belong to the SHADOW's agent (t1525): the pre-Enter gate reads
    # it through that agent's detector, so a Claude tail under an OpenCode
    # shadow classifies as "not a composer" and vetoes every delivery.
    if typed_tail is not None:
        mon.typed_tail = typed_tail
    app = _mk_app(monitor=mon)
    snap = _snap("%1", content="agent output", awaiting_input=awaiting)
    app._find_own_agent_snapshot = lambda: snap
    app._shadow_read_recency = mm.ReadRecency(stale, 100.0, "%1", "%5")
    _stub_capture(test, _async_return(tick_text))
    # Never let a fire test pay two real 0.5s sleeps (t1525). `record_drain`
    # only controls the `mon.sent` sentinel; the seam is always stubbed.
    mon.drains = _stub_drain(test, mon if record_drain else None)
    return app, mon, snap


def _tick(app, n=1):
    for _ in range(n):
        app._loop_last_service_at = None  # each call = its own refresh tick
        asyncio.run(app._maybe_offer_concerns())


def _advance_past_settle(app):
    """Move the injected loop clock past the post-interaction settle deadline
    (t1509). Explicit rather than folded into `_tick` so that every test which
    depends on the hold expiring says so."""
    app._loop_clock[0] += _rl.SHADOW_SETTLE_SECONDS + 0.1


class ShadowInfoLookupTests(unittest.TestCase):
    def test_three_field_format_resolves_pane_and_command(self):
        self.assertEqual(
            mc.match_shadow_pane_info(_SHADOW_LIST_CLAUDE, "%1"),
            ("%5", "claude", 4242))
        self.assertEqual(mc.match_shadow_pane(_SHADOW_LIST_CLAUDE, "%1"), "%5")

    def test_two_field_backcompat_resolves_with_empty_command(self):
        self.assertEqual(mc.match_shadow_pane_info("%5\t%1\n", "%1"),
                         ("%5", "", 0))
        self.assertEqual(mc.match_shadow_pane("%5\t%1\n", "%1"), "%5")

    def test_newest_wins_carries_its_own_command(self):
        out = "%5\t%1\tcodex\n%9\t%1\tclaude\n"
        self.assertEqual(mc.match_shadow_pane_info(out, "%1"),
                         ("%9", "claude", 0))

    def test_status_paths(self):
        async def run(mon):
            return await mc.find_shadow_pane_info_async(mon, "%1")
        self.assertEqual(asyncio.run(run(None)), (False, None, "", 0))
        self.assertEqual(
            asyncio.run(run(_LoopFakeMon(async_list="x", list_rc=1))),
            (False, None, "", 0))
        self.assertEqual(
            asyncio.run(run(_LoopFakeMon(async_list=_SHADOW_LIST_NONE))),
            (True, None, "", 0))
        self.assertEqual(
            asyncio.run(run(_LoopFakeMon(async_list=_SHADOW_LIST_CLAUDE))),
            (True, "%5", "claude", 4242))


class ShadowSeamArityTests(unittest.TestCase):
    """Every consumer that DESTRUCTURES a shadow-seam result, in one place.

    `match_shadow_pane_info` and `find_shadow_pane_info_async` return tuples
    that several callers unpack positionally, so widening either one is a
    silent-at-import, loud-at-runtime change: a missed site raises inside a
    live minimonitor tick rather than failing a test. This class exercises
    each unpack path — the pure indexers, both async wrappers, the sync
    fail-open pair, and the two `minimonitor_app` call sites — so that a
    widening either updates every consumer or fails here.

    Written and confirmed green against the PRE-widening helpers (t1509
    pre-phase), so it is a genuine characterization baseline rather than a
    shape the widening authored.
    """

    def test_pure_indexers_unpack(self):
        # match_shadow_pane_info -> direct consumer
        info = mc.match_shadow_pane_info(_SHADOW_LIST_CLAUDE, "%1")
        self.assertEqual(info[0], "%5")
        self.assertEqual(info[1], "claude")
        # match_shadow_pane -> indexes [0] of the same result
        self.assertEqual(mc.match_shadow_pane(_SHADOW_LIST_CLAUDE, "%1"), "%5")

    def test_sync_lookup_pair_unpacks(self):
        mon = _FakeMon(sync_list=_SHADOW_LIST_CLAUDE)
        ok, pane = mc.find_shadow_pane_status(mon, "%1")
        self.assertTrue(ok)
        self.assertEqual(pane, "%5")
        # find_shadow_pane collapses the same pair fail-open.
        self.assertEqual(mc.find_shadow_pane(mon, "%1"), "%5")

    def test_async_wrapper_unpacks_the_info_tuple(self):
        mon = _LoopFakeMon(async_list=_SHADOW_LIST_CLAUDE)
        # find_shadow_pane_async destructures find_shadow_pane_info_async.
        self.assertEqual(
            asyncio.run(mc.find_shadow_pane_async(mon, "%1")), "%5")

    def test_app_arm_site_unpacks(self):
        """minimonitor_app's arm gate destructures the async info tuple."""
        app, _mon, _snap_ = _loop_app(self)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.armed)

    def test_app_mid_loop_site_unpacks(self):
        """The armed service tick destructures it again, every tick."""
        app, _mon, _snap_ = _loop_app(self)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.armed)
        _tick(app)          # must not raise
        self.assertTrue(app._review_loop.armed)


class ReviewLoopArmTests(unittest.TestCase):
    def test_refuses_without_followed_agent(self):
        app, mon, _ = _loop_app(self)
        app._find_own_agent_snapshot = lambda: None
        asyncio.run(app.action_toggle_review_loop())
        self.assertIn("no followed agent", app.spy_notify[-1][0])
        self.assertFalse(app._review_loop.armed)

    def test_refuses_followed_agent_the_loop_does_not_support(self):
        """Retargeted twice — t1467, then t1518 — onto a SYNTHETIC key.

        t1518 measured Codex and OpenCode boundaries live and added both to
        `REVIEW_LOOP_AGENTS`, so no real agent reaches this branch any more.
        Retargeted rather than deleted, for the same reason as the shadow-side
        refusal below: it is exactly what an agent wired into `AGENT_KEYS`
        AHEAD of its own live boundary evidence will hit, and such an agent
        must be refused at ARM time rather than arming into an unclassifiable
        dialog.

        The invariant is unchanged — an unsupported followed pane cannot arm,
        and the message names it.
        """
        self.assertNotIn(_UNDETECTED_KEY, _rl.REVIEW_LOOP_AGENTS)  # premise
        app, mon, _ = _loop_app(self)
        snap = _snap("%1", current_command=_UNDETECTED_KEY,
                     agent_key=_UNDETECTED_KEY)
        app._find_own_agent_snapshot = lambda: snap
        asyncio.run(app.action_toggle_review_loop())
        self.assertIn(_UNDETECTED_KEY, app.spy_notify[-1][0])
        # A RESOLVED key is a capability gap, not a resolution miss (t2096).
        self.assertNotIn("could not identify", app.spy_notify[-1][0])
        self.assertFalse(app._review_loop.armed)

    def test_refusal_names_the_supported_set_from_the_constant(self):
        """The message is INTERPOLATED from `REVIEW_LOOP_AGENTS`, not spelled.

        It used to read "the recheck loop is Claude-only for now", which became
        false the instant the tuple widened — a hardcoded capability claim in a
        user-facing string with nothing tying it to the capability. Asserting
        every member appears is what keeps the two in step.
        """
        app, mon, _ = _loop_app(self)
        snap = _snap("%1", current_command=_UNDETECTED_KEY,
                     agent_key=_UNDETECTED_KEY)
        app._find_own_agent_snapshot = lambda: snap
        asyncio.run(app.action_toggle_review_loop())
        message = app.spy_notify[-1][0]
        for agent in _rl.REVIEW_LOOP_AGENTS:
            self.assertIn(agent, message, agent)
        self.assertNotIn("Claude-only", message)

    def test_arms_for_every_supported_followed_agent(self):
        """Positive control for the refusal above (t1518).

        A refusal test alone cannot show that a supported agent gets through —
        an arming path broken for Codex would leave it green. Every member of
        `REVIEW_LOOP_AGENTS` is driven, so widening the tuple without wiring
        the agent up fails here.
        """
        for agent in _rl.REVIEW_LOOP_AGENTS:
            app, mon, _ = _loop_app(self)
            snap = _snap("%1", content="agent output", awaiting_input=True,
                         current_command=agent, agent_key=agent)
            app._find_own_agent_snapshot = lambda snap=snap: snap
            asyncio.run(app.action_toggle_review_loop())
            self.assertTrue(app._review_loop.armed,
                            f"{agent} should arm: {app.spy_notify[-1][0]}")

    def test_refuses_unresolvable_followed_pane(self):
        """The measured `node` case: a Codex pane whose command resolves to no
        agent at all must be refused too, and named by what tmux reports."""
        app, mon, _ = _loop_app(self)
        snap = _snap("%1", current_command="node")
        app._find_own_agent_snapshot = lambda: snap
        asyncio.run(app.action_toggle_review_loop())
        self.assertIn("node", app.spy_notify[-1][0])
        # `""` means "could not resolve" (agent_keys contract), so the refusal
        # must say that — not claim the agent is unsupported (t2096: a Claude
        # pane reading `2.1.306` was told the loop "supports claude").
        self.assertIn("could not identify", app.spy_notify[-1][0])
        self.assertNotIn("supports", app.spy_notify[-1][0])
        self.assertFalse(app._review_loop.armed)

    def test_refuses_shadow_agent_without_detector_naming_it(self):
        # Retargeted in t1520 to a SYNTHETIC key: `opencode` has a detector now,
        # so no real agent reaches this branch any more (see
        # `_SHADOW_LIST_UNDETECTED` for why that is future-proofing rather than
        # dead code). The refusal must stay REACHABLE and must still name the
        # agent.
        self.assertNotIn(_UNDETECTED_KEY, _rl.SHADOW_READY_DETECTORS)  # premise
        app, mon, _ = _loop_app(self, async_list=_SHADOW_LIST_UNDETECTED)
        app._resolve_shadow_agent_key = _resolve_undetected
        asyncio.run(app.action_toggle_review_loop())
        self.assertIn(_UNDETECTED_KEY, app.spy_notify[-1][0])
        self.assertIn("no readiness detection", app.spy_notify[-1][0])
        # ...and NOT the neighbouring "" branch, which is a different message
        # on purpose and would prove nothing about detector coverage.
        self.assertNotIn("could not resolve", app.spy_notify[-1][0])
        self.assertFalse(app._review_loop.armed)

    def test_the_refusal_names_the_pane_command_not_the_resolved_key(self):
        """The message interpolates `shadow_command`, not the resolved key.

        In the test above the two are equal, so "names it" cannot tell which is
        being named. Drive a case where they DIFFER so the wording contract is
        pinned rather than accidentally true.
        """
        app, mon, _ = _loop_app(self, async_list=_SHADOW_LIST_NODE)  # cmd `node`
        app._resolve_shadow_agent_key = _resolve_undetected
        asyncio.run(app.action_toggle_review_loop())
        self.assertIn("node", app.spy_notify[-1][0])
        self.assertIn("no readiness detection", app.spy_notify[-1][0])
        self.assertFalse(app._review_loop.armed)

    def test_codex_shadow_of_a_claude_pane_now_arms(self):
        """The pairing t1509 exists to unblock (t1493/t1498 live evidence)."""
        app, mon, _ = _loop_app(self, async_list=_SHADOW_LIST_CODEX)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.armed)

    def test_opencode_shadow_of_a_claude_pane_now_arms(self):
        """The pairing t1520 exists to unblock. No resolver override needed:
        OpenCode ships a native binary, so rung 1 resolves it from the pane
        command alone (unlike Codex's node wrapper)."""
        app, mon, _ = _loop_app(self, async_list=_SHADOW_LIST_OPENCODE,
                                raw_tail=_rlfx.OPENCODE_AT_REST_AFTER_TURN_RAW)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.armed)

    def test_codex_shadow_reporting_node_resolves_via_the_pid_rung(self):
        """The ACTUAL blocker: Codex installs as a node wrapper, so rung 1
        answers "" and only the pid-driven second rung reaches `codex`. Without
        the pid in the seam this arm is refused no matter what detectors exist.
        """
        app, mon, _ = _loop_app(self, async_list=_SHADOW_LIST_NODE)
        seen = {}

        async def _resolve(command, pid, pane_id):
            seen.update(command=command, pid=pid, pane_id=pane_id)
            return "codex" if command == "node" and pid == 4245 else ""

        app._resolve_shadow_agent_key = _resolve
        asyncio.run(app.action_toggle_review_loop())
        self.assertEqual(seen, {"command": "node", "pid": 4245,
                                "pane_id": "%5"})
        self.assertTrue(app._review_loop.armed)

    def test_unresolvable_shadow_refuses_without_claiming_no_detector(self):
        """"" is "could not resolve", never "unsupported" (agent_keys
        contract), and it is frequently a TIMING answer. The message must not
        accuse the agent of lacking a detector."""
        app, mon, _ = _loop_app(self, async_list=_SHADOW_LIST_NODE)

        async def _resolve(command, pid, pane_id):
            return ""

        app._resolve_shadow_agent_key = _resolve
        asyncio.run(app.action_toggle_review_loop())
        self.assertIn("could not resolve", app.spy_notify[-1][0])
        self.assertNotIn("no readiness detection", app.spy_notify[-1][0])
        self.assertFalse(app._review_loop.armed)

    def test_refuses_on_lookup_failure_without_arming(self):
        app, mon, _ = _loop_app(self, list_rc=1)
        asyncio.run(app.action_toggle_review_loop())
        self.assertIn("could not query", app.spy_notify[-1][0])
        self.assertFalse(app._review_loop.armed)

    def test_refuses_without_shadow_suggesting_e(self):
        app, mon, _ = _loop_app(self, async_list=_SHADOW_LIST_NONE)
        asyncio.run(app.action_toggle_review_loop())
        self.assertIn("press 'e'", app.spy_notify[-1][0])
        self.assertFalse(app._review_loop.armed)

    def test_arm_seeds_baseline_and_banner_and_latch(self):
        app, mon, snap = _loop_app(self, stale=False)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.armed)
        self.assertEqual(app._loop_baseline,
                         (snap.content, snap.awaiting_input_kind,
                          "%1", None, (100, 30)))
        self.assertIn("ARMED", app._loop_banner_text)
        # Fresh arm (stale False at arm): latch closed (hardening 6/9).
        self.assertFalse(app._review_loop.work_seen)
        # Toggle again disarms and clears the banner.
        asyncio.run(app.action_toggle_review_loop())
        self.assertFalse(app._review_loop.armed)
        self.assertEqual(app._loop_banner_text, "")

    def test_arm_into_pending_staleness_opens_the_latch(self):
        app, mon, _ = _loop_app(self, stale=True)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.work_seen)


class ShadowAgentResolutionGenerationTests(unittest.TestCase):
    """The agent-key lookup is now an await (t1509), so it is a suspension
    point and needs the same generation guard the capture already had.

    Both tests resolve the key by calling back into the controller mid-await,
    simulating a disarm/re-arm that lands while the lookup is in flight.
    """

    def test_mid_loop_abandons_a_superseded_lifecycle(self):
        app, mon, snap = _loop_app(self)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        # Retargeted in t1520: `opencode` is supported now, so it would no
        # longer disarm and this test would pass vacuously. The synthetic
        # undetected key restores the "would disarm" precondition the guard is
        # being tested against.
        mon._async_list = _SHADOW_LIST_UNDETECTED  # unsupported => would disarm

        async def _resolve(command, pid, pane_id):
            # A re-arm lands while we are off-loop: NEW lifecycle.
            app._review_loop.arm(pending_work=False)
            return _UNDETECTED_KEY

        app._resolve_shadow_agent_key = _resolve
        _tick(app, 1)
        # The disarm decided on the OLD lifecycle's evidence must not fire.
        self.assertTrue(app._review_loop.armed)
        self.assertFalse(any("disarmed" in m for m, _s in app.spy_notify))

    def test_arm_abandons_when_the_lifecycle_moved_during_the_lookup(self):
        app, mon, _ = _loop_app(self, async_list=_SHADOW_LIST_CODEX)

        async def _resolve(command, pid, pane_id):
            app._review_loop.arm(pending_work=False)   # someone else armed
            return "codex"

        app._resolve_shadow_agent_key = _resolve
        before = len(app.spy_notify)
        asyncio.run(app.action_toggle_review_loop())
        # It must NOT re-arm on top of the other lifecycle, nor announce one.
        self.assertEqual(len(app.spy_notify), before)


class ShadowSettleLatchTests(unittest.TestCase):
    """Post-interaction settle latch (t1509).

    Driven through the injected `_loop_now` clock — no sleeps, so the cadence
    assertions are deterministic rather than timing-dependent.
    """

    def _app(self):
        app, mon, _ = _loop_app(self)
        self.clock = [1000.0]
        app._loop_now = lambda: self.clock[0]
        return app

    def _advance(self, seconds):
        self.clock[0] += seconds

    def _latch(self, app, state, ready=True):
        return app._apply_shadow_settle_latch(state, ready)

    def test_ready_passes_through_when_no_interaction_was_seen(self):
        app = self._app()
        self.assertIs(self._latch(app, mm.review_loop.SHADOW_READY), True)

    def test_working_clears_the_latch_early(self):
        app = self._app()
        self._latch(app, mm.review_loop.SHADOW_DIALOG)
        self.assertIs(self._latch(app, mm.review_loop.SHADOW_WORKING), True)
        # Cleared: the very next ready tick is allowed, deadline or not.
        self.assertIs(self._latch(app, mm.review_loop.SHADOW_READY), True)

    def test_a_dialog_holds_ready_until_the_deadline_passes(self):
        app = self._app()
        self._latch(app, mm.review_loop.SHADOW_DIALOG)
        self._advance(mm.review_loop.SHADOW_SETTLE_SECONDS - 0.1)
        self.assertIs(self._latch(app, mm.review_loop.SHADOW_READY), False)
        self._advance(0.2)
        self.assertIs(self._latch(app, mm.review_loop.SHADOW_READY), True)

    def test_the_update_prompt_arms_the_latch_too(self):
        """End-to-end for the startup update prompt. Its DIALOG verdict is
        structural — it holds with or without the `codex_update_prompt`
        pattern (t1522; pinned in test_review_loop) — so a latch armed only
        from a pattern match would be the wrong design here; this drives the
        real fixture through the real classifier, not a hand-passed state
        string."""
        app = self._app()
        state = mm.review_loop.shadow_state(
            _rlfx.CODEX_UPDATE_PROMPT_RAW, "codex")
        self.assertEqual(state, mm.review_loop.SHADOW_DIALOG)
        self._latch(app, state)
        self._advance(mm.review_loop.SHADOW_SETTLE_SECONDS - 0.1)
        self.assertIs(self._latch(app, mm.review_loop.SHADOW_READY), False)
        self._advance(0.2)
        self.assertIs(self._latch(app, mm.review_loop.SHADOW_READY), True)

    def test_it_never_wedges_when_no_work_ever_follows(self):
        """The measured pathological case: after the update prompt no WORKING
        observation EVER arrives (15s / 56 identical captures, live). A latch
        clearable only by WORKING would hold the loop forever; the deadline is
        the escape hatch and must always expire."""
        app = self._app()
        self._latch(app, mm.review_loop.SHADOW_DIALOG)
        released = None
        for i in range(40):                      # 40 ready ticks, no WORKING
            if self._latch(app, mm.review_loop.SHADOW_READY) is True:
                released = i
                break
            self._advance(0.25)
        self.assertIsNotNone(released, "latch never released without WORKING")

    def _ticks_until_release(self, app, captures):
        """Feed real captures through the real classifier, 0.25s apart."""
        for i, raw in enumerate(captures):
            state = mm.review_loop.shadow_state(raw, "codex")
            ready = mm.review_loop.shadow_prompt_ready(raw, "codex", True)
            if self._latch(app, state, ready) is True:
                return i
            self._advance(0.25)
        return None

    def test_a_dismissed_dialog_in_inline_scrollback_does_not_wedge_the_loop(self):
        """t1900. An inline Codex shadow keeps a dismissed dialog in the raw
        tail, and an idle shadow never pushes it out. Live dialog first (the
        latch arms), then the same pane at rest with the dialog in history
        for 40 identical ticks: the latch must release after the deadline."""
        dismissed = (_rlfx.CODEX_UPDATE_PROMPT_RAW + "\n\n"
                     + _rlfx.CODEX_AT_REST_RAW)
        captures = [_rlfx.CODEX_UPDATE_PROMPT_RAW] + [dismissed] * 40
        app = self._app()
        released = self._ticks_until_release(app, captures)
        self.assertIsNotNone(released, "armed loop never rechecked")
        self.assertGreaterEqual(
            (released - 1) * 0.25, mm.review_loop.SHADOW_SETTLE_SECONDS - 0.25)

        # Negative control: without the historical-dialog rule every tick
        # re-arms the latch, so it never releases -- the defect.
        saved = mm.review_loop._codex_dialog_is_historical
        mm.review_loop._codex_dialog_is_historical = lambda *_: False
        try:
            self.assertIsNone(self._ticks_until_release(self._app(), captures))
        finally:
            mm.review_loop._codex_dialog_is_historical = saved

    def test_the_measured_0160_dismissed_dialog_does_not_wedge_the_loop(self):
        """t1904. `codex_update_prompt` matches the 0.160 wording, so the
        dismissed rows in the live 0.160 capture are now a pattern match in
        history, the same shape as the pre-0.160 case above. Real captures:
        the dialog on screen, then the same pane after "Skip" for 40 ticks."""
        captures = ([_rlfx.CODEX_0160_INLINE_UPDATE_PROMPT_RAW]
                    + [_rlfx.CODEX_0160_INLINE_DISMISSED_UPDATE_RAW] * 40)
        released = self._ticks_until_release(self._app(), captures)
        self.assertIsNotNone(released, "armed loop never rechecked")
        self.assertGreaterEqual(
            (released - 1) * 0.25, mm.review_loop.SHADOW_SETTLE_SECONDS - 0.25)

        # Negative control: without the historical-dialog rule the matched
        # 0.160 rows re-arm the latch on every tick.
        saved = mm.review_loop._codex_dialog_is_historical
        mm.review_loop._codex_dialog_is_historical = lambda *_: False
        try:
            self.assertIsNone(self._ticks_until_release(self._app(), captures))
        finally:
            mm.review_loop._codex_dialog_is_historical = saved

    def test_busy_and_unknown_arm_the_latch_as_well(self):
        """The predicate is "not READY and not WORKING", not "is a dialog":
        typed text in the shadow's composer would be concatenated by an
        injection, and an unreadable capture is not evidence of idleness."""
        for state in (mm.review_loop.SHADOW_BUSY,
                      mm.review_loop.SHADOW_UNKNOWN):
            app = self._app()
            self._latch(app, state)
            self.assertIs(
                self._latch(app, mm.review_loop.SHADOW_READY), False, state)

    def test_release_depends_on_ELAPSED_TIME_not_on_tick_count(self):
        """Concern B, executable — and stated as the property that actually
        discriminates. The committed-evidence cadence is
        `max(1.0, 0.5 * refresh_seconds)` with `refresh_seconds` configurable
        from `--interval` and project_config.yaml, so it floors at 1.0s rather
        than the 1.5s default. Merely comparing two cadences does NOT
        discriminate: a tick-counted R=2 sized for 1.5s happens to satisfy the
        deadline at 1.0s too. What separates the implementations is whether the
        release is a function of elapsed time or of how many ready
        OBSERVATIONS arrived.
        """
        # (a) ONE ready observation, long after the deadline, releases.
        #     A tick-counted R>1 returns False here.
        app = self._app()
        self._latch(app, mm.review_loop.SHADOW_DIALOG)
        self._advance(mm.review_loop.SHADOW_SETTLE_SECONDS + 5.0)
        self.assertIs(self._latch(app, mm.review_loop.SHADOW_READY), True)

        # (b) MANY ready observations inside the window release nothing.
        #     A tick-counted R=2 releases on the second one.
        app = self._app()
        self._latch(app, mm.review_loop.SHADOW_DIALOG)
        for _ in range(10):
            self._advance(0.05)          # 0.5s total, well inside the window
            self.assertIs(
                self._latch(app, mm.review_loop.SHADOW_READY), False)

    def test_the_deadline_is_never_early_at_any_configured_cadence(self):
        """The safety half, at both the default cadence and the 1.0s floor."""
        for refresh in (3, 1):
            cadence = max(1.0, 0.5 * refresh)
            app = self._app()
            app._refresh_seconds = refresh
            t0 = self.clock[0]
            self._latch(app, mm.review_loop.SHADOW_DIALOG)
            ticks = 0
            while True:
                self._advance(cadence)
                ticks += 1
                if self._latch(app, mm.review_loop.SHADOW_READY) is True:
                    break
                self.assertLess(ticks, 50, "latch never released")
            held = self.clock[0] - t0
            self.assertGreaterEqual(
                held, mm.review_loop.SHADOW_SETTLE_SECONDS,
                f"released early at refresh={refresh}")
            # ...and not absurdly late: within one evidence tick of the
            # deadline, which is the best any sampled release can do.
            self.assertLess(
                held, mm.review_loop.SHADOW_SETTLE_SECONDS + cadence)

    def test_arming_and_auto_disarm_clear_a_standing_deadline(self):
        app = self._app()
        self._latch(app, mm.review_loop.SHADOW_DIALOG)
        self.assertIsNotNone(app._loop_shadow_settle_until)
        app._loop_auto_disarm("test")
        self.assertIsNone(app._loop_shadow_settle_until)


class ReviewLoopFireTests(unittest.TestCase):
    def _armed(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon, snap

    def test_fire_sends_exactly_two_keys_to_the_shadow_only(self):
        app, mon, _ = self._armed()
        _tick(app, 3)
        self.assertEqual(len(mon.sent), 2, mon.sent)
        (pane1, prompt, literal1), (pane2, key2, literal2) = mon.sent
        self.assertEqual(pane1, "%5")
        self.assertEqual(pane2, "%5")
        self.assertTrue(literal1)
        self.assertEqual((key2, literal2), ("Enter", False))
        # The followed pane appears in NO send call (safety contract 1).
        self.assertNotIn("%1", [p for p, _k, _l in mon.sent])
        # The prompt leads with the t1493 routing trigger and carries the
        # machine-derived round (previous block was round 1).
        self.assertTrue(prompt.startswith("refetch and recheck round 2"))
        self.assertNotIn("\n", prompt)
        self.assertIn("recheck #1 sent", app._loop_banner_text)
        self.assertEqual(app._review_loop.state, _rl.FIRED)
        # The delivery's tmux READS are pinned too (t1525). Without this the
        # test's name is a half-truth: it bounds the keystrokes but would let
        # any number of new capture round-trips in unnoticed.
        self.assertEqual(
            sum(1 for a in mon.async_calls if a[0] == "capture-pane"), 6,
            [a[0] for a in mon.async_calls])

    def test_round_is_omitted_when_the_block_has_no_meta(self):
        app, mon, _ = self._armed(tick_text=_CLOSED_BLOCK)
        _tick(app, 3)
        self.assertTrue(mon.sent)
        self.assertNotIn("round", mon.sent[0][1].split(":")[0])

    def test_advisory_negative_control_any_phase_fires(self):
        # Force every phase value — including a WRONG one and UNKNOWN —
        # through the fire path: it must fire in every case, nothing refused.
        # A loop that gates on phase must fail this (t1311/t1420 contract).
        for phase in (*_wp.PHASES, "garbage"):
            app, mon, snap = self._armed()
            app._task_cache = SimpleNamespace(
                get_task_id_for_pane=lambda pane: "42",
                get_task_info=lambda tid, sess: SimpleNamespace())
            app._phase_for_snap = (
                lambda s, i, _p=phase: SimpleNamespace(phase=_p))
            _tick(app, 3)
            self.assertEqual(len(mon.sent), 2, phase)

    def test_prompt_write_failure_sends_no_enter_and_disarms(self):
        app, mon, _ = self._armed()
        mon.send_results = [False]
        _tick(app, 3)
        self.assertEqual(len(mon.sent), 1, mon.sent)  # Enter NEVER sent
        self.assertFalse(app._review_loop.armed)
        self.assertEqual(app._loop_banner_text, "")
        self.assertTrue(any("disarmed" in m for m, _s in app.spy_notify))

    def test_an_unacknowledged_enter_disarms_and_says_so(self):
        """The guarded Enter's ack could not be read back (t2309): the key may
        or may not have gone. Disarm visibly — a hold could re-fire a
        duplicate round — and say the outcome is unknown, never "left in the
        composer" (that is only true when nothing was dispatched)."""
        app, mon, _ = self._armed()
        mon.ack_lost = [True]
        _tick(app, 3)
        self.assertEqual(mon.enter_dispatches, 1)
        self.assertFalse(app._review_loop.armed)
        self.assertTrue(any("could not confirm the Enter reached the shadow" in m
                            for m, _s in app.spy_notify), app.spy_notify)
        self.assertFalse(any("left in the shadow composer" in m
                             for m, _s in app.spy_notify), app.spy_notify)

    # --- verified submission (t1525) ---------------------------------------
    #
    # The bug these pin: codex-cli coalesced the literal write and the Enter
    # into one input burst and consumed the Enter as text. Both send_keys calls
    # returned True, so the loop reported "sent" and then held forever on a
    # shadow whose composer was still holding the prompt.

    def test_enter_is_sent_after_the_composer_drain(self):
        app, mon, _ = self._armed(record_drain=True)
        _tick(app, 3)
        kinds = [k for k, *_ in mon.sent]
        self.assertEqual(kinds, ["%5", "DRAIN", "%5", "DRAIN"], mon.sent)
        # The ORDER is the contract: a drain must separate the write from the
        # Enter, not merely happen somewhere in the delivery.
        self.assertLess(kinds.index("DRAIN"), 2)

    def test_composer_drain_uses_the_named_constant(self):
        app, mon, _ = self._armed()
        _tick(app, 3)
        self.assertEqual(
            mon.drains,
            [_rl.COMPOSER_DRAIN_SECONDS, _rl.COMPOSER_DRAIN_SECONDS])

    def test_a_swallowed_enter_is_retried_once_and_reports_sent(self):
        app, mon, _ = self._armed()
        # The Enter is eaten (tmux still reports success) — exactly the t1525
        # failure — and lands on the retry.
        mon.swallow_enter = True

        def _land_the_retry():
            if sum(1 for _p, k, _l in mon.sent if k == "Enter") >= 1:
                mon.swallow_enter = False
        mon.on_capture = _land_the_retry

        _tick(app, 3)
        self.assertEqual([k for _p, k, _l in mon.sent],
                         [mon.sent[0][1], "Enter", "Enter"], mon.sent)
        self.assertEqual(app._review_loop.state, _rl.FIRED)
        self.assertIn("recheck #1 sent", app._loop_banner_text)
        self.assertTrue(app._review_loop.armed)

    def test_a_persistently_swallowed_enter_disarms_with_the_leftover_message(self):
        app, mon, _ = self._armed()
        mon.swallow_enter = True          # never lands, however often we retry
        _tick(app, 3)
        # At/over the bound, pinned as LITERALS. Deriving the expected count
        # from SHADOW_SUBMIT_RETRIES would make the assertion self-fulfilling:
        # raising the budget would raise the expectation with it and the test
        # could never catch an unbounded retry.
        self.assertEqual(_rl.SHADOW_SUBMIT_RETRIES, 1)   # the pinned premise
        self.assertEqual(len(mon.sent), 3, mon.sent)     # prompt + 2 Enters
        self.assertEqual(
            sum(1 for _p, k, _l in mon.sent if k == "Enter"), 2)
        self.assertFalse(app._review_loop.armed)
        self.assertTrue(any("left in the shadow composer" in m
                            for m, _s in app.spy_notify), app.spy_notify)

    def test_only_a_busy_composer_authorises_the_enter(self):
        """One case per verdict, so no verdict silently loses its gate.

        After the prompt write the composer holds our text — SHADOW_BUSY. Any
        other verdict means the pane is not where we left it, and the delivery
        must send no key: a dialog would EAT the Enter, an indeterminate read
        is no evidence at all, and ready/working mean the text is gone.

        **The Enter counts are CONTRACT and did not move in t1606** — the veto
        is exactly as strict as it was. What t1606 changed is the CONSEQUENCE,
        and only for the AMBIGUOUS verdicts, so `armed` is now part of the
        table:

        * DIALOG — the shadow's transcript can mask a still-busy composer, and
          running commands (which is the shadow's job on a recheck) pops an
          approval dialog as a normal consequence. Ambiguous → HOLD, armed.
        * AT_REST / STREAMING (ready/working) — the text is demonstrably not
          where we put it. Unambiguous → DISARM, and the message was already
          true. Keeping these fatal is also what prevents a re-fire spin:
          READY collapses to ready-True, so an abort would re-permit on the
          next tick and re-write the prompt forever.
        """
        cases = [
            # tail, enters, armed_after, message
            (_rlfx.CLAUDE_DIALOG_RAW, 0, True,
             "shadow showed a dialog before the Enter"),
            (_rlfx.CLAUDE_AT_REST_RAW, 0, False,
             "not in the shadow composer"),
            (_rlfx.CLAUDE_STREAMING_RAW, 0, False,
             "not in the shadow composer"),
            (_rlfx.CLAUDE_TYPED_RAW, 1, True, None),  # authorising verdict
        ]
        for tail, enters, armed_after, message in cases:
            with self.subTest(state=_rl.shadow_state(tail, "claude")):
                app, mon, _ = self._armed()
                mon.typed_tail = tail   # what the post-write readback sees
                _tick(app, 3)
                self.assertEqual(
                    sum(1 for _p, k, _l in mon.sent if k == "Enter"), enters,
                    mon.sent)
                self.assertEqual(app._review_loop.armed, armed_after,
                                 app.spy_notify)
                if message is not None:
                    self.assertTrue(
                        any(message in m for m, _s in app.spy_notify),
                        app.spy_notify)
                # The false message t1606 Deliverable 3 removes: only a
                # delivery that provably left text behind may say so.
                if tail is not _rlfx.CLAUDE_TYPED_RAW:
                    self.assertFalse(
                        any("left in the shadow composer" in m
                            for m, _s in app.spy_notify), app.spy_notify)

    def test_an_unreadable_pane_before_the_enter_vetoes_the_send(self):
        """The fail-CLOSED half, against the fail-open-but-loud half below.

        A capture failure before the Enter is not evidence the pane is safe, so
        nothing is sent — the same rule `shadow_state` states for readiness.

        **The veto is unchanged; t1606 changed what follows it.** An
        indeterminate read used to auto-disarm, which directly contradicted
        the rule this subsystem states for itself in
        `find_shadow_pane_info_async` — "a transient tmux failure pauses the
        loop, only a verified absence disarms it". It now HOLDS, visibly, and
        the message is true: the composer was unreadable, not full.
        """
        app, mon, _ = self._armed()
        real_prompt_written = []

        def _break_capture_after_write():
            if mon.composer_text and not real_prompt_written:
                real_prompt_written.append(True)
                mon.capture_rc = 1
        mon.on_capture = _break_capture_after_write

        _tick(app, 3)
        self.assertEqual(sum(1 for _p, k, _l in mon.sent if k == "Enter"), 0,
                         mon.sent)
        self.assertTrue(app._review_loop.armed, app.spy_notify)
        self.assertTrue(any("could not read the shadow pane before the Enter"
                            in m for m, _s in app.spy_notify), app.spy_notify)
        # Deliverable 3: the composer is EMPTY here, so the leftover-text
        # message would be a lie.
        self.assertFalse(any("left in the shadow composer" in m
                             for m, _s in app.spy_notify), app.spy_notify)

    def test_a_dialog_after_the_enter_is_unverified_not_submitted(self):
        """`SHADOW_DIALOG` must not be read as "submitted".

        `_ordered_state` sweeps the prompt patterns over the whole tail before
        the composer scan, so a dialog string in the shadow's own transcript
        masks a still-busy composer. Claiming "sent" there would silently
        reproduce the t1525 failure — so it is reported, loudly, as unverified.
        """
        app, mon, _ = self._armed()
        mon.post_submit_tail = _rlfx.CLAUDE_DIALOG_RAW
        _tick(app, 3)
        self.assertEqual(len(mon.sent), 2, mon.sent)   # no second Enter
        self.assertEqual(app._review_loop.state, _rl.FIRED)
        self.assertTrue(app._review_loop.armed)        # NOT a disarm
        self.assertTrue(
            any("could not be verified" in m and _rl.SHADOW_DIALOG in m
                for m, _s in app.spy_notify), app.spy_notify)

    def test_an_unverifiable_capture_after_the_enter_warns_but_reports_sent(self):
        app, mon, _ = self._armed()

        def _break_capture_after_enter():
            if any(k == "Enter" for _p, k, _l in mon.sent):
                mon.capture_rc = 1
        mon.on_capture = _break_capture_after_enter

        _tick(app, 3)
        self.assertEqual(len(mon.sent), 2, mon.sent)   # no retry into the dark
        self.assertEqual(app._review_loop.state, _rl.FIRED)
        self.assertTrue(
            any("could not be verified" in m and _rl.SHADOW_UNKNOWN in m
                for m, _s in app.spy_notify), app.spy_notify)

    def test_disarm_before_the_first_enter_sends_nothing_more(self):
        """Delivery suspends four times after the write; a disarm in that
        window must not still get a key injected."""
        app, mon, _ = self._armed()
        ctrl = app._review_loop

        def _disarm_once_written():
            if mon.composer_text:
                ctrl.disarm()
        mon.on_capture = _disarm_once_written

        _tick(app, 3)
        self.assertEqual(sum(1 for _p, k, _l in mon.sent if k == "Enter"), 0,
                         mon.sent)

    def test_disarm_before_the_retry_enter_sends_no_retry(self):
        app, mon, _ = self._armed()
        ctrl = app._review_loop
        mon.swallow_enter = True

        def _disarm_after_first_enter():
            if any(k == "Enter" for _p, k, _l in mon.sent):
                ctrl.disarm()
        mon.on_capture = _disarm_after_first_enter

        _tick(app, 3)
        self.assertEqual(sum(1 for _p, k, _l in mon.sent if k == "Enter"), 1,
                         mon.sent)

    def test_post_enter_capture_does_not_arm_the_settle_latch(self):
        """The fire's own consequence is not an interaction to hold the NEXT
        fire on: the controller is already FIRED behind the cooldown."""
        app, mon, _ = self._armed()
        mon.post_submit_tail = _rlfx.CLAUDE_DIALOG_RAW
        _tick(app, 3)
        self.assertIsNone(app._loop_shadow_settle_until)

    def test_presend_revalidation_refuses_a_changed_shadow(self):
        app, mon, _ = self._armed()
        # Service captures see the at-rest tail; the FIRE-time fresh capture
        # sees typed composer text (the queue's last value sticks afterwards).
        rest = _rlfx.CLAUDE_AT_REST_RAW
        mon.raw_tails = [rest, rest, rest, _rlfx.CLAUDE_TYPED_RAW, rest]
        _tick(app, 3)
        self.assertEqual(mon.sent, [])  # zero sends — no partial delivery
        self.assertTrue(app._review_loop.armed)
        self.assertEqual(app._review_loop.state, _rl.WAITING)
        # t1509: the delivery-time observation (typed composer text) now ARMS
        # the settle latch, so the aborted episode no longer completes on the
        # very next tick — it waits out the settle window first. Injecting
        # straight after seeing text in the shadow's composer would concatenate
        # onto what the user typed.
        _tick(app, 1)
        self.assertEqual(mon.sent, [])
        _advance_past_settle(app)
        _tick(app, 1)
        self.assertEqual(len(mon.sent), 2)

    def _opencode_armed(self):
        app, mon, snap = _loop_app(
            self, async_list=_SHADOW_LIST_OPENCODE,
            raw_tail=_rlfx.OPENCODE_AT_REST_AFTER_TURN_RAW,
            typed_tail=_rlfx.OPENCODE_TYPED_RAW)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon, snap

    def test_a_working_opencode_shadow_with_no_footer_room_is_never_injected_into(self):
        """The fail-dangerous case, driven through the REAL delivery path.

        A correct classifier verdict is not by itself proof that nothing was
        sent: `_fire_shadow_recheck` takes its OWN fresh capture and
        re-validates, so a dispatch, stale-capture or delivery-path regression
        could still inject while every detector unit test stays green. This
        drives the armed controller end to end and asserts on `send_keys`.

        The tail is a real live capture (pane height 6) of a genuinely working
        OpenCode agent whose working footer had no room to render — verified at
        measurement time against the process tree's CPU time. Both the footer
        and the hash-stability brake fail on it, so only the window guard
        stands between it and an injected Enter.
        """
        rest = _rlfx.OPENCODE_AT_REST_AFTER_TURN_RAW
        hazard = _rlfx.OPENCODE_WORKING_NO_FOOTER_ROOM_RAW

        # (a) hazard at the PRE-SEND capture: the tick grants a fire, the fresh
        #     capture must retract it.
        app, mon, _ = self._opencode_armed()
        mon.raw_tails = [rest, rest, rest, hazard, rest]
        _tick(app, 3)
        self.assertEqual(mon.sent, [], "injected into a working shadow")
        self.assertNotEqual(app._review_loop.state, _rl.FIRED)
        self.assertTrue(app._review_loop.armed)   # refused, not disarmed

        # (b) hazard at TICK time: the debounce must never accrue at all.
        app2, mon2, _ = self._opencode_armed()
        mon2.raw_tails = [hazard]
        _tick(app2, 5)
        self.assertEqual(mon2.sent, [], "injected into a working shadow")
        self.assertNotEqual(app2._review_loop.state, _rl.FIRED)

    def test_an_idle_opencode_shadow_does_deliver(self):
        """Positive control for the two assertions above: with an ordinary
        idle OpenCode tail the same path DOES fire, so `send_keys == []` there
        is evidence about the hazard rather than about OpenCode never
        delivering."""
        app, mon, _ = self._opencode_armed()
        _tick(app, 3)
        self.assertEqual(len(mon.sent), 2, mon.sent)
        self.assertEqual([p for p, _k, _l in mon.sent], ["%5", "%5"])

    def test_a_dialog_seen_only_at_delivery_arms_the_settle_latch(self):
        """The between-tick interaction race (t1509 review).

        The service tick sees an at-rest shadow and the controller grants a
        fire; by the time the pre-send capture runs, an interaction is on
        screen. Refusing the send is not enough on its own: before this fix the
        refusing observation was discarded, so the episode completed on the
        NEXT clean tick — ~one evidence tick after a dialog was seen, with no
        settle hold at all. The delivery capture must feed the latch.
        """
        app, mon, _ = self._armed()
        rest = _rlfx.CLAUDE_AT_REST_RAW
        mon.raw_tails = [rest, rest, rest, _rlfx.CLAUDE_DIALOG_RAW, rest]
        _tick(app, 3)
        self.assertEqual(mon.sent, [])                       # refused
        self.assertTrue(app._review_loop.armed)              # not disarmed
        # The refusing observation ARMED the latch...
        self.assertIsNotNone(app._loop_shadow_settle_until)
        # ...so the next clean tick must NOT complete the episode.
        _tick(app, 1)
        self.assertEqual(mon.sent, [], "fired inside the settle window")
        _tick(app, 1)
        self.assertEqual(mon.sent, [], "fired inside the settle window")
        # Only after the wall-clock deadline does it deliver.
        _advance_past_settle(app)
        _tick(app, 1)
        self.assertEqual(len(mon.sent), 2)

    def test_shadow_busy_holds_with_banner(self):
        app, mon, _ = self._armed(raw_tail=_rlfx.CLAUDE_TYPED_RAW)
        _tick(app, 4)
        self.assertEqual(mon.sent, [])
        self.assertTrue(app._review_loop.armed)
        self.assertIn("waiting for shadow to settle", app._loop_banner_text)

    def test_overlapping_ticks_deliver_exactly_once(self):
        app, mon, _ = self._armed()
        _tick(app, 2)  # streak at 2; the next tick fires

        async def overlap():
            await asyncio.gather(app._maybe_offer_concerns(),
                                 app._maybe_offer_concerns())
        app._loop_last_service_at = None
        asyncio.run(overlap())
        self.assertEqual(len(mon.sent), 2, mon.sent)  # ONE delivery

    def test_overlapping_services_count_as_one_evidence_tick(self):
        # Review round 2 reproduction: one ordinary refresh followed by TWO
        # overlapping services must NOT complete the 3-tick debounce — the
        # concurrent invocations collapse to one committed evidence tick.
        app, mon, _ = self._armed()
        _tick(app, 1)

        async def overlap():
            await asyncio.gather(app._maybe_offer_concerns(),
                                 app._maybe_offer_concerns())
        app._loop_last_service_at = None
        asyncio.run(overlap())
        self.assertEqual(mon.sent, [])
        self.assertEqual(app._review_loop.state, mm.review_loop.WAITING)
        # Positive control: one more genuine tick completes the debounce.
        _tick(app, 1)
        self.assertEqual(len(mon.sent), 2)

    def test_disarm_during_fire_capture_sends_nothing(self):
        app, mon, snap = self._armed()
        ctrl = app._review_loop
        _tick(app, 2)
        # Reserve the delivery at controller level, then have the fire-time
        # capture race a disarm: the token re-check must yield zero sends.
        action = ctrl.tick(
            agent_present=True, shadow_present=True, awaiting_input=True,
            stale=True, work_signal=_rl.NO_CHANGE, shadow_ready=True,
            modal_open=False, now=10_000.0)
        self.assertEqual(action, _rl.ACTION_FIRE)
        token = ctrl.delivery_token
        mon.on_capture = ctrl.disarm
        outcome, _detail = asyncio.run(app._fire_shadow_recheck(
            "%5", snap, "claude", _rlfx.CLAUDE_AT_REST_RAW,
            _ROUND1_BLOCK, token))
        self.assertEqual(outcome, "not_ready")
        self.assertEqual(mon.sent, [])


class ReviewLoopPresenceTests(unittest.TestCase):
    def _armed(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        return app, mon, snap

    def test_lookup_failure_keeps_the_loop_armed(self):
        app, mon, _ = self._armed()
        mon.list_rc = 1  # transient tmux failure on the shadow lookup
        _tick(app, 3)
        self.assertTrue(app._review_loop.armed)
        self.assertFalse(any("disarmed" in m for m, _s in app.spy_notify))

    def test_verified_shadow_absence_disarms_visibly(self):
        app, mon, _ = self._armed()
        mon._async_list = _SHADOW_LIST_NONE  # verified: no shadow bound
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed)
        self.assertTrue(any("disarmed" in m for m, _s in app.spy_notify))

    def test_mid_loop_swap_to_undetectable_shadow_disarms_naming_it(self):
        # Retargeted to a SYNTHETIC key in t1520 (see the arm-side test): a
        # RESOLVED agent with no detector is a definitive capability gap and
        # still auto-disarms.
        app, mon, _ = self._armed()
        mon._async_list = _SHADOW_LIST_UNDETECTED
        app._resolve_shadow_agent_key = _resolve_undetected
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed)
        self.assertTrue(any(_UNDETECTED_KEY in m for m, _s in app.spy_notify))

    def test_mid_loop_swap_to_a_codex_shadow_keeps_the_loop_armed(self):
        app, mon, _ = self._armed()
        mon._async_list = _SHADOW_LIST_CODEX
        _tick(app, 1)
        self.assertTrue(app._review_loop.armed)

    def test_mid_loop_swap_to_an_opencode_shadow_keeps_the_loop_armed(self):
        app, mon, _ = self._armed()
        mon._async_list = _SHADOW_LIST_OPENCODE
        mon.raw_tail = _rlfx.OPENCODE_AT_REST_AFTER_TURN_RAW
        _tick(app, 1)
        self.assertTrue(app._review_loop.armed)

    def test_mid_loop_unresolvable_shadow_holds_instead_of_disarming(self):
        """"" is a TIMING answer as often as a permanent one (the wrapper
        spawns its child asynchronously and misses are retried on a backoff).
        Disarming on it would destroy the user's armed state over a
        process-table race, so the loop HOLDS, exactly as for a transient tmux
        failure."""
        app, mon, _ = self._armed()
        mon._async_list = _SHADOW_LIST_NODE

        async def _resolve(command, pid, pane_id):
            return ""

        app._resolve_shadow_agent_key = _resolve
        _tick(app, 3)
        self.assertTrue(app._review_loop.armed)
        self.assertFalse(any("disarmed" in m for m, _s in app.spy_notify))

    def test_agent_capture_failure_pauses_and_preserves_baseline(self):
        app, mon, snap = self._armed(stale=True)
        app._review_loop.work_seen = False  # make the latch observable
        base_content = "prompt A content"
        app._loop_baseline = (base_content, "", "%1", None, (100, 30))
        # Capture-failure tick: no snapshot, but discovery still lists the
        # agent — the loop pauses and the baseline survives (hardening 8).
        mon.discovered = {("s", "agent-x")}
        app._find_own_agent_snapshot = lambda: None
        _tick(app, 1)
        self.assertTrue(app._review_loop.armed)
        self.assertEqual(app._loop_baseline[0], base_content)
        # The response produced during the gap classifies as WORK against
        # the pre-gap baseline (content changed while not at a prompt).
        snap2 = _snap("%1", content="revised output", awaiting_input=False)
        app._find_own_agent_snapshot = lambda: snap2
        _tick(app, 1)
        self.assertTrue(app._review_loop.work_seen)

    def test_throttled_invocation_never_consumes_a_work_observation(self):
        # Review round 3 reproduction: the OVERLAPPING (throttled) invocation
        # is the first to contain the new output. It must not advance the
        # baseline — the next committed tick must still classify the work.
        app, mon, snap = self._armed(stale=True)
        app._review_loop.work_seen = False  # make the latch observable
        _tick(app, 1)  # committed tick: baseline = snap.content
        # New output lands; this invocation is throttled (stamp just set).
        snap2 = _snap("%1", content="revised output", awaiting_input=False)
        app._find_own_agent_snapshot = lambda: snap2
        asyncio.run(app._maybe_offer_concerns())  # NO stamp reset: throttled
        self.assertFalse(app._review_loop.work_seen)
        self.assertNotEqual(app._loop_baseline[0], "revised output")
        # The next committed tick sees the same output and classifies WORK.
        _tick(app, 1)
        self.assertTrue(app._review_loop.work_seen)

    def test_verified_agent_departure_disarms(self):
        app, mon, _ = self._armed()
        mon.discovered = set()
        mon.enumerated = {"s"}  # session seen; agent verifiably gone
        app._find_own_agent_snapshot = lambda: None
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed)

    def test_recency_writer_latches_a_false_verdict(self):
        # Prove the WRITER (review round 4): a False verdict recorded by
        # _update_shadow_freshness must set the sticky pending flag.
        app, mon, _ = self._armed()

        async def get_pane_option(pane_id, option, timeout=2.0):
            return (True, "1000")  # shadow stamp: epoch 1000

        mon.get_pane_option = get_pane_option
        mon.get_last_change_wall = lambda pane_id: 900.0  # older change
        app._refresh_seconds = 3
        asyncio.run(app._update_shadow_freshness("%5", "%1"))
        self.assertIs(app._shadow_feedback_stale, False)
        self.assertTrue(app._loop_stale_false_pending)

    def test_missed_false_edge_still_rearms_a_fired_controller(self):
        # Review round 4 reproduction: the ONLY stale=False lands in a
        # throttled window and the cache is True again by the next committed
        # tick — the pending flag must deliver the edge so FIRED re-arms.
        app, mon, _ = self._armed()
        _tick(app, 3)  # fire
        self.assertEqual(app._review_loop.state, mm.review_loop.FIRED)
        # The throttled window recorded False (writer latched it), then the
        # agent moved again: cache back to True before the committed tick.
        app._loop_stale_false_pending = True
        app._loop_stale_false_pair = ("%1", "%5")
        app._shadow_read_recency = mm.ReadRecency(True, 100.0, "%1", "%5")
        _tick(app, 1)
        self.assertEqual(app._review_loop.state, mm.review_loop.WAITING)
        self.assertFalse(app._loop_stale_false_pending)

    def test_replayed_false_does_not_consume_newer_work(self):
        # Review round 5 reproduction: while FIRED, the shadow reads the
        # PRIOR episode (False latched in a throttled window), the agent then
        # emits NEW output and the verdict is True again by the committed
        # tick. The replayed old False must re-arm WITHOUT consuming the
        # newer episode's work — and the loop must go on to deliver it.
        import time as _time
        app, mon, snap = self._armed()
        _tick(app, 3)  # first delivery
        self.assertEqual(app._review_loop.state, mm.review_loop.FIRED)
        self.assertEqual(len(mon.sent), 2)
        app._loop_stale_false_pending = True
        app._loop_stale_false_pair = ("%1", "%5")
        app._shadow_read_recency = mm.ReadRecency(True, 100.0, "%1", "%5")
        app._review_loop.fired_at = _time.monotonic() - 60  # cooldown spent
        # The new output lands while the agent is producing (not at a prompt).
        snap2 = _snap("%1", content="brand new output", awaiting_input=False)
        app._find_own_agent_snapshot = lambda: snap2
        _tick(app, 1)
        self.assertEqual(app._review_loop.state, mm.review_loop.WAITING)
        self.assertTrue(app._review_loop.work_seen,
                        "replayed False consumed the newer episode's work")
        # The agent settles at a prompt; the episode completes end to end.
        snap3 = _snap("%1", content="brand new output", awaiting_input=True)
        app._find_own_agent_snapshot = lambda: snap3
        _tick(app, 3)
        self.assertEqual(len(mon.sent), 4, mon.sent)  # second delivery

    def test_indeterminate_presence_preserves_the_pending_edge(self):
        # Review round 6 reproduction: the pending False must survive a
        # capture-failure tick (agent discovered, snapshot missing) — the
        # controller's presence guard returns before observations, so
        # consuming the flag there would lose the only edge and wedge FIRED.
        app, mon, snap = self._armed()
        _tick(app, 3)  # fire
        self.assertEqual(app._review_loop.state, mm.review_loop.FIRED)
        app._loop_stale_false_pending = True
        app._loop_stale_false_pair = ("%1", "%5")
        app._shadow_read_recency = mm.ReadRecency(True, 100.0, "%1", "%5")
        mon.discovered = {("s", "agent-x")}
        app._find_own_agent_snapshot = lambda: None  # capture failed
        _tick(app, 1)
        self.assertTrue(app._loop_stale_false_pending)  # NOT discarded
        self.assertEqual(app._review_loop.state, mm.review_loop.FIRED)
        # Recovery: the snapshot returns, verdict currently True — the
        # preserved edge is delivered and FIRED re-arms.
        app._find_own_agent_snapshot = lambda: snap
        _tick(app, 1)
        self.assertFalse(app._loop_stale_false_pending)
        self.assertEqual(app._review_loop.state, mm.review_loop.WAITING)

    def test_rearm_during_readiness_await_abandons_old_evidence(self):
        # Review round 7 reproduction: lifecycle A classifies pre-arm output,
        # the user disarms and re-arms (lifecycle B, fresh) while A's
        # readiness capture is in flight — A must abandon, never injecting
        # its WORK into B's latch.
        app, mon, snap = self._armed(stale=True)
        _tick(app, 1)  # baseline committed for lifecycle A
        snap2 = _snap("%1", content="pre-arm output", awaiting_input=False)
        app._find_own_agent_snapshot = lambda: snap2

        def rearm():
            mon.on_capture = None  # only the first capture races
            app._review_loop.disarm()
            app._review_loop.arm(pending_work=False)
            app._loop_baseline = (snap2.content, "", "%1", None, (100, 30))

        mon.on_capture = rearm
        _tick(app, 1)  # lifecycle A's invocation races the re-arm
        self.assertFalse(app._review_loop.work_seen,
                         "pre-arm evidence leaked into the new lifecycle")
        # And the fresh lifecycle cannot fire from selection churn alone.
        _tick(app, 3)
        self.assertEqual(len(mon.sent), 0)

    def test_key_hints_surface_every_binding(self):
        # Executable audit for the recorded show=False exception (review
        # rounds 5+7): minimonitor has no Footer, so EVERY binding — mixin
        # included — must appear in the #mini-key-hints text.
        # Matched per SEGMENT, as rendered: a segment's keys are joined, and
        # the shift-arrow pairs fold into one word (`⇧↑↓:project`, t2217), so a
        # raw key name is no longer a substring of the band.
        from monitor import minimonitor_keys as mk
        hints = mm.KEY_HINTS_TEXT
        keymap = mk.binding_keymap(mm.MiniMonitorApp.BINDINGS)
        segs = {a: mk._render_seg(seg, keymap)
                for _sep, line in mk.FULL_HINT_LINES for seg in line
                for a in seg.actions}
        actions = {b.action for b in mm.MiniMonitorApp.BINDINGS}
        self.assertIn("open_shortcuts_editor", actions)  # the mixin binding
        for b in mm.MiniMonitorApp.BINDINGS:
            self.assertIn(b.action, segs,
                          f"binding '{b.key}' not surfaced in key hints")
            self.assertIn(segs[b.action], hints)
            self.assertIn(mk.key_display(b.key)[-1], segs[b.action])

    def test_pane_replacement_resets_the_baseline(self):
        app, mon, _ = self._armed()
        app._loop_baseline = ("old", "", "%99", None, (100, 30))
        _tick(app, 1)
        self.assertEqual(app._loop_baseline[2], "%1")


# ---------------------------------------------------------------------------
# Spin-off triage arm (t1159_3)
# ---------------------------------------------------------------------------

def _spin_concerns(*regions):
    """One actionable concern per region, in input order."""
    return [
        Concern("high", region, f"Body for {region}.")
        for region in regions
    ]


def _spin_app(rejected_rc=0, rejected_out="", create_rc=0, create_out=None,
              create_raises=False, task_id="1427_2"):
    app = _mk_app(_FakeMon(async_list="%5\t%1"), task_id=task_id,
                  rejected_rc=rejected_rc, rejected_out=rejected_out)
    install_create_spy(app, rc=create_rc, out=create_out, raises=create_raises)
    return app


def _adds(app):
    """Only the store WRITES, dropping the pre-creation `list` read."""
    return [c for c in app.spy_rejected if c[0][0] == "add"]


class SpinoffCreateTests(unittest.TestCase):
    """The picker's spin-off arm creates drafts and suppresses them (t1159_3)."""

    def test_one_create_per_concern_with_the_pinned_argv(self):
        app = _spin_app()
        concerns = _spin_concerns("monitor_shared.py:2048", "parser")
        app.apply_concern_pick_result(_pick_result(spun_off=concerns), "1427_2")

        self.assertEqual(len(app.spy_created), 2)
        for (args, stdin), concern in zip(app.spy_created, concerns):
            self.assertIn("--batch", args)
            self.assertIn("--silent", args)
            self.assertEqual(args[args.index("--desc-file") + 1], "-")
            self.assertEqual(args[args.index("--followup-of") + 1], "1427_2")
            self.assertEqual(
                args[args.index("--followup-kind") + 1], "review_finding"
            )
            self.assertEqual(args[args.index("--priority") + 1], "high")
            # Drafts only — a --commit would claim an id and need the network.
            self.assertNotIn("--commit", args)
            # The canonical FORWARD rendering, byte for byte: the store match
            # next round and the receiving agent both depend on this exact text.
            self.assertIn(concern_marker_line(concern), stdin)

    def test_a_spinoff_only_result_still_dispatches(self):
        """The pre-t1159_3 early return keyed on rejections alone would have
        swallowed this entirely."""
        app = _spin_app()
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("x")), "1427_2"
        )
        self.assertEqual(len(app.spy_created), 1)

    def test_draft_paths_are_reported_and_never_ids(self):
        app = _spin_app()
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("alpha", "beta")), "1427_2"
        )
        message = "\n".join(m for m, _ in app.spy_notify)
        # Both drafts named individually — a count plus a directory could not
        # identify them in a shared, minute-stamped drop directory.
        self.assertIn("shadow_alpha_", message)
        self.assertIn("shadow_beta_", message)
        self.assertIn("aitasks/new/", message)
        # The batch selector, so the set stays recoverable when the list caps.
        self.assertIn("ls aitasks/new/*", message)
        # Drafts have NO ids until `ait create` finalizes them.
        self.assertNotIn("t1427_2:", message)
        self.assertIn("ait create", message)

    def test_store_add_is_one_batched_call_carrying_every_marker(self):
        app = _spin_app()
        concerns = _spin_concerns("alpha", "beta", "gamma")
        app.apply_concern_pick_result(_pick_result(spun_off=concerns), "1427_2")

        adds = _adds(app)
        self.assertEqual(len(adds), 1, "one mutex acquisition, not N")
        args, stdin = adds[0]
        self.assertEqual(args[:2], ["add", "1427_2"])
        self.assertEqual(args[args.index("--producer") + 1], "spinoff")
        self.assertEqual(
            stdin, "".join(concern_marker_line(c) + "\n" for c in concerns)
        )

    def test_a_failed_create_writes_nothing_to_the_store(self):
        """Suppressing a concern whose draft does not exist would lose it."""
        app = _spin_app(create_rc=1, create_out="ERROR:boom")
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("alpha")), "1427_2"
        )
        self.assertEqual(_adds(app), [])
        self.assertTrue(
            any(sev == "error" for _, sev in app.spy_notify),
            "a failed creation must be visible",
        )

    def test_no_task_id_warns_and_runs_no_subprocess(self):
        app = _spin_app()
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("alpha")), None
        )
        self.assertEqual(app.spy_created, [])
        self.assertEqual(app.spy_rejected, [])
        message, severity = app.spy_notify[0]
        self.assertEqual(severity, "warning")
        self.assertIn("spin-off skipped", message.lower())
        self.assertIn("no task id", message.lower())


class NoTaskIdMessageTests(unittest.TestCase):
    """`_no_task_id_msg` names exactly what was dropped (t1159_3)."""

    def test_rejections_only_keeps_the_pre_t1159_3_wording(self):
        msg = _no_task_id_msg(
            _pick_result(rejected=_spin_concerns("a"))
        )
        self.assertEqual(
            msg, "Rejections not persisted — no task id for this pane"
        )

    def test_spinoff_only(self):
        msg = _no_task_id_msg(
            _pick_result(spun_off=_spin_concerns("a"))
        )
        self.assertEqual(msg, "Spin-off skipped — no task id for this pane")

    def test_both_name_both(self):
        msg = _no_task_id_msg(
            _pick_result(rejected=_spin_concerns("a"),
                         spun_off=_spin_concerns("b"))
        )
        self.assertIn("Rejections not persisted", msg)
        self.assertIn("spin-off skipped", msg)


class SpinoffSerializationTests(unittest.TestCase):
    """Every store-touching effect of one confirmation runs in ONE worker.

    The store's mutex is per-task and NOT producer-scoped, and a LOCK_BUSY
    means nothing was written — which for a spin-off would leave the draft on
    disk unsuppressed. `_persist_concern_dispositions` is already sequential
    for this reason; a second worker would reintroduce the contention.
    """

    def test_a_mixed_confirmation_takes_exactly_one_worker(self):
        app = _spin_app(rejected_out="ADDED:1")
        app.apply_concern_pick_result(
            _pick_result(
                forwarded=_spin_concerns("fwd"),
                rejected=_spin_concerns("rej"),
                spun_off=_spin_concerns("spin"),
            ),
            "1427_2",
        )
        # The harness runs each worker coroutine to completion synchronously,
        # so wall-clock overlap can never be observed here. The COUNT is the
        # guard: two workers would be two chances to contend.
        self.assertEqual(len(app.spy_workers), 1)

    def test_store_writes_are_strictly_ordered_within_that_worker(self):
        app = _spin_app(rejected_out="ADDED:1")
        app.apply_concern_pick_result(
            _pick_result(
                rejected=_spin_concerns("rej"),
                spun_off=_spin_concerns("spin"),
            ),
            "1427_2",
        )
        producers = [
            args[args.index("--producer") + 1]
            for args, _ in _adds(app) if "--producer" in args
        ]
        self.assertEqual(producers, ["picker", "spinoff"])


class SpinoffPartialFailureTests(unittest.TestCase):
    """Created-but-unsuppressed is its own reported state (t1159_3)."""

    def _drive(self, rejected_rc, rejected_out):
        app = _spin_app(rejected_rc=rejected_rc, rejected_out=rejected_out)
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("alpha")), "1427_2"
        )
        return app

    def test_lock_busy_after_creation_says_not_suppressed_and_lists_paths(self):
        app = self._drive(3, "LOCK_BUSY")
        message, severity = app.spy_notify[-1]
        self.assertEqual(severity, "warning")
        self.assertIn("NOT suppressed", message)
        self.assertIn("duplicate", message.lower())
        # The user still needs to know WHICH drafts exist.
        self.assertIn("shadow_alpha_", message)

    def test_the_reason_comes_from_the_shared_outcome_vocabulary(self):
        """Not hardcoded to LOCK_BUSY: a structurally unusable store (4) must
        report its own distinct reason."""
        app = self._drive(4, "store unusable")
        message, _ = app.spy_notify[-1]
        self.assertIn("NOT suppressed", message)
        self.assertIn("unusable", message.lower())

    def test_a_clean_store_write_claims_success_instead(self):
        app = self._drive(0, "ADDED:1")
        message, severity = app.spy_notify[-1]
        self.assertEqual(severity, "information")
        self.assertIn("parked as drafts", message)
        self.assertNotIn("NOT suppressed", message)


class SpinoffAlreadyParkedTests(unittest.TestCase):
    """The store closes the window the in-flight guard cannot reach.

    The picker lists concerns unfiltered and t1427's suppression only lands
    producer-side at the NEXT shadow round, so re-confirming an unchanged block
    would otherwise spin the same concern off a second time.
    """

    def _app_with_store(self, entries):
        app = _spin_app()

        async def _fake_rejected(args, stdin_text=""):
            app.spy_rejected.append((list(args), stdin_text))
            if args[0] == "list":
                return (0, "\n".join(entries))
            return (0, "ADDED:1")

        app._run_rejected_cmd = _fake_rejected
        return app

    def test_a_concern_already_spun_off_is_skipped(self):
        concern = _spin_concerns("alpha")[0]
        app = self._app_with_store([
            f"REJECTED:r1|2026-08-13 10:00|spinoff|{concern_marker_line(concern)}"
        ])
        app.apply_concern_pick_result(
            _pick_result(spun_off=[concern]), "1427_2"
        )
        self.assertEqual(app.spy_created, [], "duplicate draft created")
        self.assertEqual(_adds(app), [])
        self.assertTrue(
            any("already spun off" in m for m, _ in app.spy_notify)
        )

    def test_a_renumbered_concern_is_still_recognised(self):
        """Every review numbers from 1 again, and older entries have no id."""
        body = "Body."
        for stored in ("- [high | 4 alpha] Body.", "- [high | alpha] Body."):
            with self.subTest(stored=stored):
                app = self._app_with_store(
                    [f"REJECTED:r1|2026-08-13 10:00|spinoff|{stored}"])
                app.apply_concern_pick_result(
                    _pick_result(spun_off=[
                        Concern("high", "1 alpha", body, concern_id="1"),
                        Concern("high", "2 beta", body, concern_id="2"),
                    ]), "1427_2")
                self.assertEqual(len(app.spy_created), 1)
                args, stdin = app.spy_created[0]
                # The draft is named by the label; its text is what was emitted.
                self.assertTrue(
                    args[args.index("--name") + 1].startswith("shadow_beta_"))
                self.assertIn("- [high | 2 beta] Body.", stdin)

    def test_a_merely_rejected_concern_is_still_creatable(self):
        """Positive control for the producer filter: `picker` means the user
        rejected it, which is not the same as having parked it as a task."""
        concern = _spin_concerns("alpha")[0]
        app = self._app_with_store([
            f"REJECTED:r1|2026-08-13 10:00|picker|{concern_marker_line(concern)}"
        ])
        app.apply_concern_pick_result(
            _pick_result(spun_off=[concern]), "1427_2"
        )
        self.assertEqual(len(app.spy_created), 1)

    def test_an_unreadable_store_creates_anyway(self):
        """Fail-open: `_fetch_rejected_entries` returns [] for every non-success
        outcome, so a store that cannot be read must not silently drop the
        user's request."""
        app = _spin_app()

        async def _unreadable(args, stdin_text=""):
            app.spy_rejected.append((list(args), stdin_text))
            return (4, "store unusable") if args[0] == "list" else (0, "ADDED:1")

        app._run_rejected_cmd = _unreadable
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("alpha")), "1427_2"
        )
        self.assertEqual(len(app.spy_created), 1)


class SpinoffNamingTests(unittest.TestCase):
    """Names are collision-safe and survive `sanitize_name` (t1159_3)."""

    def test_two_same_region_concerns_get_distinct_names(self):
        app = _spin_app()
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("same", "same")), "1427_2"
        )
        names = [
            args[args.index("--name") + 1] for args, _ in app.spy_created
        ]
        self.assertEqual(len(set(names)), 2, f"collision: {names}")

    def test_two_confirmations_in_the_same_minute_get_distinct_names(self):
        """`get_draft_filename` is minute-precision and `ait_atomic_render`
        overwrites silently, so the per-batch nonce is the whole guard."""
        first, second = _spin_app(), _spin_app()
        for app in (first, second):
            app.apply_concern_pick_result(
                _pick_result(spun_off=_spin_concerns("same")), "1427_2"
            )
        name_of = lambda app: app.spy_created[0][0][
            app.spy_created[0][0].index("--name") + 1
        ]
        self.assertNotEqual(name_of(first), name_of(second))

    def test_an_over_long_region_keeps_the_nonce_and_index_suffix(self):
        name = build_spinoff_name("x" * 200, "a1b2c3d4", 7)
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.endswith("_a1b2c3d4_7"), name)

    def test_punctuation_only_region_degrades_to_a_readable_stem(self):
        # `sanitize_name` DELETES these characters rather than replacing them,
        # so the region contributes nothing and must not leave `shadow__nonce`.
        name = build_spinoff_name(".../:", "a1b2c3d4", 1)
        self.assertEqual(name, "shadow_concern_a1b2c3d4_1")

    def test_region_is_reduced_exactly_as_sanitize_name_would(self):
        name = build_spinoff_name(
            "authoring-conv.md:103", "a1b2c3d4", 1
        )
        self.assertEqual(name, "shadow_authoringconvmd103_a1b2c3d4_1")


class SpinoffReentrancyTests(unittest.TestCase):
    """The in-flight EFFECT guard, which no app owned before t1159_3.

    `MonitorApp._concern_pick_busy` guards *modal stacking* and is released on
    dismissal — one line before the effects are even dispatched — and
    minimonitor had no equivalent at all. So a second confirmation could land
    while the first was still creating drafts, and the per-batch nonce would
    give it a fresh set of paths rather than deduping it.
    """

    def _deferred_app(self, **kwargs):
        """An app whose worker is captured instead of run, so the guard can be
        observed while it is genuinely held.

        Captured-but-unrun coroutines are closed at teardown: leaving one
        un-awaited emits a RuntimeWarning that would pollute the suite and
        could mask a real one. Closing an already-completed coroutine is a
        no-op, so this is safe for the ones the test does run.
        """
        app = _spin_app(**kwargs)
        app.spy_workers = []
        app.run_worker = lambda coro, **kw: app.spy_workers.append(coro)
        self.addCleanup(
            lambda: [coro.close() for coro in app.spy_workers]
        )
        return app

    def _confirm(self, app, task_id="1427_2"):
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("alpha")), task_id
        )

    def test_a_second_confirmation_while_in_flight_is_refused(self):
        app = self._deferred_app()
        self._confirm(app)
        self.assertEqual(len(app.spy_workers), 1)

        self._confirm(app)
        self.assertEqual(len(app.spy_workers), 1, "a second worker was started")
        message, severity = app.spy_notify[-1]
        self.assertEqual(severity, "warning")
        self.assertIn("still running", message)

        asyncio.run(app.spy_workers[0])
        self.assertEqual(len(app.spy_created), 1, "only one batch ran")

    def test_the_guard_is_released_on_completion(self):
        """A guard, not a wedge."""
        app = self._deferred_app()
        self._confirm(app)
        asyncio.run(app.spy_workers[0])

        self._confirm(app)
        self.assertEqual(len(app.spy_workers), 2)

    def test_the_guard_is_released_when_the_worker_raises(self):
        """The `finally` negative control. The worker runs with
        exit_on_error=False, so a raise is swallowed — releasing only on the
        success path would wedge every later confirmation for this task."""
        app = self._deferred_app(create_raises=True)

        self._confirm(app)
        with self.assertRaises(RuntimeError):
            asyncio.run(app.spy_workers[0])

        self._confirm(app)
        self.assertEqual(
            len(app.spy_workers), 2, "the guard leaked after a raise"
        )

    def test_a_different_task_id_proceeds_concurrently(self):
        """The key is per-task: two panes on different tasks touch different
        store mutexes and must not block each other."""
        app = self._deferred_app()
        self._confirm(app, task_id="1427_2")
        self._confirm(app, task_id="9999_1")
        self.assertEqual(len(app.spy_workers), 2)


class SpinoffEndToEndTests(unittest.TestCase):
    """`c` -> `t` -> confirm reaches a real create call (t1159_3).

    The other spin-off tests call `apply_concern_pick_result` directly, which
    leaves the wiring between the picker's dismiss value and the mixin
    unproven: a `_result()` that forgot `spun_off=` would keep every one of
    them green. This drives the outermost surface the user actually touches.
    """

    def test_the_picker_result_carries_spun_off_into_a_create_call(self):
        app = _spin_app()
        app._find_own_agent_snapshot = lambda: _snap("%1")
        _stub_capture(self, _async_return(_CLOSED_BLOCK))
        asyncio.run(app.action_pick_concerns())
        modal, callback = app.spy_pushed[0]

        # Mark the first row spun-off through the modal's own state machine,
        # then dismiss exactly as Textual would, with the modal's OWN result.
        rows_state = modal._concerns
        modal._concerns_in_state = lambda state: (
            [rows_state[0]] if state == "spinoff" else []
        )
        callback(modal._result())

        self.assertEqual(len(app.spy_created), 1)
        args, stdin = app.spy_created[0]
        self.assertEqual(args[args.index("--followup-of") + 1], "1427_2")
        self.assertIn(concern_marker_line(rows_state[0]), stdin)


class SpinoffFailureReasonTests(unittest.TestCase):
    """A failed creation surfaces its ROOT CAUSE, readably (t1159_3)."""

    #: Verbatim shape of the real script's failure, captured from
    #: `aitask_create.sh --followup-of <missing>`: coloured, and preceded by a
    #: warning when a label needed normalizing.
    REAL_DIE = "\x1b[0;31mError: anchor target '999999' not found.\x1b[0m"

    def _reason_shown(self, out, rc=1):
        app = _spin_app(create_rc=rc, create_out=out)
        app.apply_concern_pick_result(
            _pick_result(spun_off=_spin_concerns("alpha")), "1427_2"
        )
        return next(m for m, sev in app.spy_notify if sev == "error")

    def test_ansi_escapes_never_reach_the_notification(self):
        message = self._reason_shown(self.REAL_DIE)
        self.assertNotIn("\x1b", message)
        self.assertIn("anchor target '999999' not found.", message)

    def test_a_preceding_warning_does_not_mask_the_real_cause(self):
        """stderr is merged into stdout, so a `warn` lands BEFORE the terminal
        `die`. Reporting the first line would hide the actual failure."""
        message = self._reason_shown(
            "\x1b[1;33mWarning: dropped invalid label(s)\x1b[0m\n" + self.REAL_DIE
        )
        self.assertIn("anchor target", message)
        self.assertNotIn("dropped invalid label", message)

    def test_an_empty_capture_still_names_the_exit_status(self):
        message = self._reason_shown("", rc=7)
        self.assertIn("exit 7", message)


# MUST stay at the very END of the file (t1518). `unittest.main()` calls
# sys.exit(), so an entry point placed mid-file stops the interpreter there and
# every class defined below it is never even defined, let alone run — `python3
# tests/test_minimonitor_concern_action.py` reported a green "Ran 55 tests"
# while silently skipping 122 others, including every review-loop arming test.
# Discovery-based runs (`python3 -m unittest`, the suite runner) import the
# module rather than executing it as __main__ and were unaffected, which is why
# it went unnoticed.


class PayloadOverrideForwardTests(unittest.TestCase):
    """An edited payload reaches the clipboard verbatim (t1582).

    Deliberately duplicated in the minimonitor and monitor suites rather than
    parameterized across apps: the mixin is shared, but the claim under test is
    that BOTH apps get the behaviour, and a single parameterized copy would
    still pass if one app stopped mixing the shared body in.
    """

    def test_an_override_is_copied_verbatim(self):
        app = _mk_app()
        concerns = _spin_concerns("alpha", "beta")
        edited = "I trimmed this myself.\n\n- [high | alpha] only the part that matters"
        app.apply_concern_pick_result(
            _pick_result(forwarded=concerns, payload_override=edited), "1427_2"
        )
        # Verbatim: not stripped, not re-rendered, not re-wrapped.
        self.assertEqual(app.spy_clipboard, [edited])
        self.assertTrue(
            any("edited" in m.lower() for m, _ in app.spy_notify),
            app.spy_notify,
        )

    def test_without_an_override_the_generated_payload_is_copied(self):
        """NEGATIVE CONTROL for the test above.

        The un-edited path is the overwhelmingly common one, and the failure
        mode being guarded is an override branch that swallows it. Asserted
        byte-for-byte against ``build_clipboard_payload``, and on the unchanged
        wording — if the toast started saying "Edited" here, the user would
        have no way to tell which text they got.
        """
        app = _mk_app()
        concerns = _spin_concerns("alpha", "beta")
        app.apply_concern_pick_result(_pick_result(forwarded=concerns), "1427_2")

        self.assertEqual(app.spy_clipboard, [build_clipboard_payload(concerns)])
        messages = [m for m, _ in app.spy_notify]
        self.assertIn("Concerns copied to clipboard.", messages)
        self.assertFalse(
            any("edited" in m.lower() for m in messages), messages
        )

    def test_an_edited_run_still_stores_canonical_marker_lines(self):
        """The edit owns the clipboard and NOTHING else.

        The rejection store matches its entries against freshly parsed concerns
        on the shadow's next round, so an edited line reaching it would silently
        stop matching and the concern would come back.
        """
        app = _mk_app()
        fwd = _spin_concerns("forwarded-one")
        rej = _spin_concerns("rejected-one")
        app.apply_concern_pick_result(
            _pick_result(
                forwarded=fwd, rejected=rej,
                payload_override="totally rewritten by hand",
            ),
            "1427_2",
        )

        self.assertEqual(app.spy_clipboard, ["totally rewritten by hand"])
        writes = _writes(app)
        self.assertEqual(len(writes), 1, writes)
        self.assertEqual(writes[0][1], concern_marker_line(rej[0]) + "\n")

    def test_an_override_with_no_forwarded_rows_is_still_honoured(self):
        """The mixin honours what it is handed, not the picker's invariant.

        The picker refuses `e` with nothing forwarded, so this pairing cannot
        arise through the UI today. Pinning it anyway is what makes the mixin
        independent of that upstream rule rather than quietly coupled to it.
        """
        app = _mk_app()
        app.apply_concern_pick_result(
            _pick_result(forwarded=[], payload_override="hand written"), "1427_2"
        )
        self.assertEqual(app.spy_clipboard, ["hand written"])

    def test_nothing_forwarded_and_no_override_copies_nothing(self):
        """The other half of the gate — unchanged from before t1582."""
        app = _mk_app()
        app.apply_concern_pick_result(_pick_result(forwarded=[]), "1427_2")
        self.assertEqual(app.spy_clipboard, [])


class TeardownPathCharacterizationTests(unittest.TestCase):
    """Risk-mitigation pre-phase `characterize_teardown_paths` (t1606).

    Before t1606 consolidates them, pin what each auto-disarm teardown does
    **today**, so the consolidation shows up as a flipped assertion rather
    than as a silent behaviour change nobody reviewed.

    There are two reachable teardowns, not the three the task description
    assumed (the third — the latched-False replay's `ACTION_AUTO_DISARM`
    block — is provably unreachable; that is pinned in
    `test_review_loop.ReplayDisarmUnreachabilityTests`, and t1606 deletes the
    dead block):

    1. :meth:`MiniMonitorApp._loop_auto_disarm` — the helper. Clears the
       settle deadline.
    2. The inline `action == ACTION_AUTO_DISARM` branch in
       `_service_review_loop`. Open-codes the same five mutations but
       **omits** `_loop_shadow_settle_until = None`.

    That omission is the live divergence. The two assertions marked
    CHARACTERIZATION below record it as-is; Phase 1c flips them to
    `assertIsNone` when the branch starts routing through the helper. They are
    **characterization, not contract** — do not "restore" them if a later
    change makes them fail, that failure is the fix landing.
    """

    _SENTINEL_DEADLINE = 12345.0

    def _armed_with_standing_deadline(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        # Arming clears the deadline (t1509), so seed it afterwards. Set
        # directly rather than via the latch: what is under test is what the
        # teardown does to a standing deadline, not how one comes to stand.
        app._loop_shadow_settle_until = self._SENTINEL_DEADLINE
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        app._loop_shadow_hash = 999
        app._loop_shadow_hash_streak = 4
        app._set_loop_banner("⟳ auto-recheck ARMED")
        return app, mon, snap

    # ---- teardown 1: the helper -------------------------------------------

    def test_helper_clears_every_piece_of_loop_state(self):
        """CONTRACT — the helper is the reference behaviour."""
        app, _mon, _snap = self._armed_with_standing_deadline()
        app._loop_auto_disarm(mm.review_loop.DISARM_SHADOW_GONE)
        self.assertFalse(app._review_loop.armed)
        self.assertIsNone(app._loop_baseline)
        self.assertIsNone(app._loop_shadow_hash)
        self.assertEqual(app._loop_shadow_hash_streak, 0)
        self.assertEqual(app._loop_banner_text, "")
        self.assertIsNone(app._loop_shadow_settle_until)
        self.assertTrue(any("disarmed" in m for m, _s in app.spy_notify))

    # ---- teardown 2: the inline ctrl.tick branch --------------------------

    def test_inline_tick_branch_disarms_on_verified_shadow_absence(self):
        """CONTRACT — the parts the inline branch does get right."""
        app, mon, _ = self._armed_with_standing_deadline()
        mon._async_list = _SHADOW_LIST_NONE   # verified: no shadow bound
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed)
        self.assertIsNone(app._loop_baseline)
        self.assertIsNone(app._loop_shadow_hash)
        self.assertEqual(app._loop_shadow_hash_streak, 0)
        self.assertEqual(app._loop_banner_text, "")
        self.assertTrue(any("disarmed" in m for m, _s in app.spy_notify))

    def test_inline_tick_branch_clears_the_settle_deadline(self):
        """FLIPPED by t1606 Phase 1c — was the divergence, is now the fix.

        Until Phase 1c this asserted the deadline was still STANDING: the
        inline branch open-coded the teardown and omitted
        `_loop_shadow_settle_until = None`. Routing it through
        `_loop_auto_disarm` removed the divergence, so the assertion inverted.

        Kept as characterization rather than deleted: it is the evidence that
        the consolidation actually changed behaviour, and the negative control
        for the change (drop the clear from the helper and this fails).
        """
        app, mon, _ = self._armed_with_standing_deadline()
        mon._async_list = _SHADOW_LIST_NONE
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed, "precondition: it disarmed")
        self.assertIsNone(app._loop_shadow_settle_until)

    def test_the_two_teardowns_now_agree_about_the_settle_deadline(self):
        """FLIPPED by t1606 Phase 1c. The whole point of the consolidation:
        there is one teardown, so there is nothing left to disagree."""
        helper_app, _m, _s = self._armed_with_standing_deadline()
        helper_app._loop_auto_disarm(mm.review_loop.DISARM_SHADOW_GONE)

        inline_app, inline_mon, _ = self._armed_with_standing_deadline()
        inline_mon._async_list = _SHADOW_LIST_NONE
        _tick(inline_app, 1)

        self.assertIsNone(helper_app._loop_shadow_settle_until)
        self.assertIsNone(inline_app._loop_shadow_settle_until)


def _restore_env(name, previous):
    if previous is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = previous


class _LoopEventStoreMixin:
    """Point the durable event store at a temp dir for the duration."""

    def setUp(self):
        super().setUp()
        self._events_tmp = tempfile.TemporaryDirectory()
        self.events_dir = Path(self._events_tmp.name) / "events"
        env = mm.review_loop_log.LOG_DIR_ENV
        previous = os.environ.get(env)
        os.environ[env] = str(self.events_dir)
        mm.review_loop_log.reset_session_for_tests()
        self.addCleanup(self._events_tmp.cleanup)
        self.addCleanup(mm.review_loop_log.reset_session_for_tests)
        # RESTORE, never pop (t2001): the module-level redirect is the value
        # underneath this one, and popping it would send every later test in
        # the module back to the user's real store.
        self.addCleanup(_restore_env, env, previous)

    def recorded(self):
        events, _notes = mm.review_loop_log.read_events(
            self.events_dir, limit=100)
        return events

    def reasons(self, kind=None):
        return [e["reason"] for e in self.recorded()
                if kind is None or e["kind"] == kind]


class DisarmIsRecordedTests(_LoopEventStoreMixin, unittest.TestCase):
    """Every auto-disarm leaves a DURABLE trace naming its condition (t1606).

    The bug this task exists to fix was reported live and was never
    reproducible synthetically. A toast fades in ~5s, so before t1606 the next
    occurrence was as undiagnosable as the last one.
    """

    def _armed(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon, snap

    def test_verified_shadow_absence_records_shadow_gone(self):
        app, mon, _ = self._armed()
        mon._async_list = _SHADOW_LIST_NONE
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM),
                         [_rl.DISARM_SHADOW_GONE])
        # And the message the user saw matches the code that was recorded.
        self.assertTrue(
            any(_rl.loop_reason_message(_rl.DISARM_SHADOW_GONE) in m
                for m, _s in app.spy_notify), app.spy_notify)

    def test_verified_agent_departure_records_agent_gone(self):
        """The OTHER half of the pair that shared one message before t1606.

        `tick` produces ACTION_AUTO_DISARM for either absence; only
        `last_disarm_reason` tells them apart.
        """
        app, mon, snap = self._armed()
        app._find_own_agent_snapshot = lambda: None
        mon.discovered = set()
        mon.enumerated = {"s"}
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM),
                         [_rl.DISARM_AGENT_GONE])

    def test_the_two_absence_reasons_are_distinguishable(self):
        """Stated as one assertion so it cannot be read as two unrelated
        facts: this IS the ambiguity Deliverable 1 removes."""
        self.assertNotEqual(_rl.DISARM_AGENT_GONE, _rl.DISARM_SHADOW_GONE)
        self.assertNotEqual(
            _rl.loop_reason_message(_rl.DISARM_AGENT_GONE),
            _rl.loop_reason_message(_rl.DISARM_SHADOW_GONE))

    def test_a_delivery_failure_records_its_own_condition(self):
        app, mon, _ = self._armed()
        mon.send_results = [False]        # the prompt write itself fails
        _tick(app, 3)
        self.assertFalse(app._review_loop.armed)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM),
                         [_rl.DISARM_PROMPT_WRITE_FAILED])

    def test_a_swallowed_enter_records_submit_unconfirmed(self):
        app, mon, _ = self._armed()
        mon.swallow_enter = True
        _tick(app, 3)
        self.assertFalse(app._review_loop.armed)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM),
                         [_rl.DISARM_SUBMIT_UNCONFIRMED])

    def test_a_record_names_the_followed_shadow_pair(self):
        """A reason says WHAT went wrong; the identities say to WHICH agent.

        A user runs several followed/shadow pairs at once, so without these an
        event cannot be correlated back to a pane — most of the diagnostic
        value. Pinned on an EMITTED record, not on `_loop_event_context` in
        isolation, so the fields have to survive the whole teardown path.
        """
        app, mon, _ = self._armed()
        _tick(app, 1)                       # a healthy tick learns the pair
        mon._async_list = _SHADOW_LIST_NONE  # then the shadow verifiably goes
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed)
        events = self.recorded()
        self.assertEqual(len(events), 1, events)
        record = events[0]
        self.assertEqual(record["reason"], _rl.DISARM_SHADOW_GONE)
        self.assertEqual(record["agent"], "claude")
        self.assertEqual(record["shadow_agent"], "claude")
        self.assertEqual(record["shadow_pane"], "%5")
        self.assertEqual(record["session"], "s")
        self.assertEqual(record["window"], "agent-x")

    def test_identities_survive_a_tick_that_cannot_re_resolve_them(self):
        """Last-observed, not re-queried.

        The teardown path is exactly where a fresh tmux lookup may fail — or
        be the very thing that failed — so a tick that cannot resolve the
        shadow must not ERASE what the previous tick knew and leave the record
        anonymous.
        """
        app, mon, _ = self._armed()
        _tick(app, 1)
        self.assertEqual(app._loop_identity.get("shadow_agent"), "claude")
        mon.list_rc = 1                     # the shadow lookup now fails
        _tick(app, 1)
        self.assertEqual(app._loop_identity.get("shadow_agent"), "claude")
        self.assertEqual(app._loop_identity.get("shadow_pane"), "%5")

    def test_a_rearm_onto_a_different_pair_never_records_a_mixed_one(self):
        """Identities must not survive an `L`-`L` cycle (t1606 review).

        `_note_loop_identity` only overwrites non-empty values — deliberately,
        so a tick that cannot re-resolve the shadow keeps what the last one
        knew. But that stickiness would carry a stale pair ACROSS lifecycles:
        re-arm onto a different followed/shadow pair, hit an immediate absence
        or a failed re-resolution, and the record would name the NEW agent
        beside the OLD shadow — a pair that never existed.

        Arming therefore clears and re-seeds from the identities
        `action_toggle_review_loop` has already validated, so even a
        first-tick teardown names the right pair rather than nothing.
        """
        app, mon, _ = self._armed()
        _tick(app, 1)                                  # learn pair A
        self.assertEqual(app._loop_identity.get("shadow_pane"), "%5")

        app._review_loop.disarm()
        # A different shadow pane, bound to the same followed agent.
        mon._async_list = "%77\t%1\tcodex\t4242\n%6\t\tzsh\t7\n"
        asyncio.run(app.action_toggle_review_loop())    # re-arm onto pair B
        self.assertTrue(app._review_loop.armed, app.spy_notify)
        self.assertEqual(app._loop_identity.get("shadow_pane"), "%77")
        self.assertEqual(app._loop_identity.get("shadow_agent"), "codex")

        # An immediate verified absence, before any successful re-resolution.
        mon._async_list = _SHADOW_LIST_NONE
        _tick(app, 1)
        self.assertFalse(app._review_loop.armed)
        record = self.recorded()[0]
        self.assertEqual(record["shadow_pane"], "%77",
                         "recorded the PREVIOUS lifecycle's shadow pane")
        self.assertEqual(record["shadow_agent"], "codex",
                         "recorded the PREVIOUS lifecycle's shadow agent")

    def test_exactly_one_record_per_disarm(self):
        app, mon, _ = self._armed()
        mon._async_list = _SHADOW_LIST_NONE
        _tick(app, 4)          # extra ticks after the loop is already dead
        self.assertEqual(len(self.recorded()), 1, self.recorded())

    def test_an_unrecordable_store_still_tells_the_user(self):
        """A captured diagnostic nobody can see is not a diagnostic."""
        blocker = Path(self._events_tmp.name) / "blocked"
        blocker.write_text("not a directory", encoding="utf-8")
        os.environ[mm.review_loop_log.LOG_DIR_ENV] = str(blocker / "events")
        mm.review_loop_log.reset_session_for_tests()
        app, mon, _ = self._armed()
        mon._async_list = _SHADOW_LIST_NONE
        _tick(app, 1)
        self.assertTrue(any("(not recorded)" in m for m, _s in app.spy_notify),
                        app.spy_notify)


class HoldLifecycleTests(_LoopEventStoreMixin, unittest.TestCase):
    """The visible hold, across its whole lifecycle (t1606).

    t1525 chose a VISIBLE auto-disarm over a SILENT hold, so the replacement
    must be a visible hold — never a quiet one. But a hold spans many ticks by
    design, so it is edge-triggered, and edge-triggering has its own failure
    modes: swallowing a genuine change, and leaking state past recovery.
    """

    def _armed(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon, snap

    def _hold(self, app, reason):
        app._loop_hold(reason)

    def test_a_dialog_before_the_enter_holds_visibly_and_stays_armed(self):
        app, mon, _ = self._armed()
        mon.typed_tail = _rlfx.CLAUDE_DIALOG_RAW
        _tick(app, 3)
        self.assertEqual(sum(1 for _p, k, _l in mon.sent if k == "Enter"), 0)
        self.assertTrue(app._review_loop.armed)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_HOLD),
                         [_rl.HOLD_PRE_ENTER_DIALOG])
        # VISIBLE: not the generic ARMED line, and not empty.
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(_rl.HOLD_PRE_ENTER_DIALOG))

    def test_a_repeated_reason_records_and_toasts_once(self):
        app, _mon, _ = self._armed()
        for _ in range(6):
            self._hold(app, _rl.HOLD_PRE_ENTER_DIALOG)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_HOLD),
                         [_rl.HOLD_PRE_ENTER_DIALOG])
        self.assertEqual(
            sum(1 for m, _s in app.spy_notify if "holding" in m), 1)

    def test_a_changed_reason_records_again_and_replaces_the_banner(self):
        """Edge-triggering must suppress repeats, NOT genuine change."""
        app, _mon, _ = self._armed()
        self._hold(app, _rl.HOLD_PRE_ENTER_DIALOG)
        self._hold(app, _rl.HOLD_PRE_ENTER_UNREADABLE)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_HOLD),
                         [_rl.HOLD_PRE_ENTER_UNREADABLE,
                          _rl.HOLD_PRE_ENTER_DIALOG])   # newest first
        # The banner is REPLACED, not merely non-empty.
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(_rl.HOLD_PRE_ENTER_UNREADABLE))
        self.assertNotEqual(app._loop_banner_text,
                            _rl.loop_hold_banner(_rl.HOLD_PRE_ENTER_DIALOG))

    def test_a_successful_delivery_clears_the_hold(self):
        app, mon, _ = self._armed()
        self._hold(app, _rl.HOLD_PRE_ENTER_DIALOG)
        _tick(app, 3)                     # a clean delivery
        self.assertTrue(mon.submitted, mon.sent)
        self.assertIsNone(app._loop_hold_reason)
        self.assertIn("recheck #1 sent", app._loop_banner_text)

    def test_the_same_reason_after_a_recovery_records_again(self):
        """Edge-triggering must not PERMANENTLY swallow a reason it has seen.

        Without the clear on recovery, a loop that held, recovered, and held
        again for the same cause would go silent for the rest of the session.
        """
        app, _mon, _ = self._armed()
        self._hold(app, _rl.HOLD_PRE_ENTER_DIALOG)
        app._clear_loop_hold()
        self._hold(app, _rl.HOLD_PRE_ENTER_DIALOG)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_HOLD),
                         [_rl.HOLD_PRE_ENTER_DIALOG,
                          _rl.HOLD_PRE_ENTER_DIALOG])

    def test_a_disarm_clears_the_hold_state(self):
        app, _mon, _ = self._armed()
        self._hold(app, _rl.HOLD_PRE_ENTER_DIALOG)
        app._loop_auto_disarm(_rl.DISARM_SHADOW_GONE)
        self.assertIsNone(app._loop_hold_reason)
        self.assertEqual(app._loop_banner_text, "")

    def test_arming_clears_a_stale_hold(self):
        """A fresh lifecycle must not inherit the previous one's hold — the
        banner would be wrong AND the edge-trigger would suppress the real
        hold when it recurred."""
        app, _mon, snap = self._armed()
        self._hold(app, _rl.HOLD_PRE_ENTER_DIALOG)
        app._review_loop.disarm()
        asyncio.run(app.action_toggle_review_loop())   # re-arm
        self.assertIsNone(app._loop_hold_reason)
        self.assertEqual(app._loop_banner_text, "⟳ auto-recheck ARMED")

    def test_a_manual_disarm_clears_the_hold_state(self):
        app, _mon, _ = self._armed()
        self._hold(app, _rl.HOLD_PRE_ENTER_DIALOG)
        asyncio.run(app.action_toggle_review_loop())   # the `L` disarm
        self.assertIsNone(app._loop_hold_reason)

    def test_supersession_is_recorded_but_not_surfaced(self):
        """A user pressing `L` mid-delivery is a lifecycle event, not a fault.

        Before t1606 this returned "failed" and routed to the auto-disarm,
        telling the user they had left text in the composer — for a state
        they had caused.
        """
        app, _mon, _ = self._armed()
        self._hold(app, _rl.HOLD_DELIVERY_SUPERSEDED)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_HOLD),
                         [_rl.HOLD_DELIVERY_SUPERSEDED])
        self.assertFalse([m for m, _s in app.spy_notify if "holding" in m])
        self.assertFalse([m for m, _s in app.spy_notify
                          if "left in the shadow composer" in m])

    def test_an_unrecordable_store_tells_the_user_the_hold_was_not_recorded(self):
        """A hold's durable record is the one t1606 most depends on.

        The ambiguous pre-Enter reads this task rerouted are HOLDS, so an
        unwritable store leaves the next occurrence with no trace at all —
        exactly the gap Deliverable 1 exists to close — while the banner and
        toast fade. `_loop_hold` must surface that the same way
        `_loop_auto_disarm` does; an earlier revision discarded the return
        value and said nothing.
        """
        blocker = Path(self._events_tmp.name) / "blocked"
        blocker.write_text("not a directory", encoding="utf-8")
        os.environ[mm.review_loop_log.LOG_DIR_ENV] = str(blocker / "events")
        mm.review_loop_log.reset_session_for_tests()
        app, mon, _ = self._armed()
        mon.typed_tail = _rlfx.CLAUDE_DIALOG_RAW      # an ambiguous read
        _tick(app, 3)
        self.assertTrue(app._review_loop.armed)
        self.assertTrue(any("(not recorded)" in m for m, _s in app.spy_notify),
                        app.spy_notify)
        # Still visible as a hold, not silently downgraded.
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(_rl.HOLD_PRE_ENTER_DIALOG))

    def test_an_unrecordable_quiet_hold_still_reports_the_failure(self):
        """A hold that normally stays quiet must still say the LOG broke.

        Supersession is a normal lifecycle event and is deliberately silent —
        but a failed record is a fault in its own right, and staying silent
        about both would leave the diagnostic subsystem broken invisibly.
        """
        blocker = Path(self._events_tmp.name) / "blocked2"
        blocker.write_text("not a directory", encoding="utf-8")
        os.environ[mm.review_loop_log.LOG_DIR_ENV] = str(blocker / "events")
        mm.review_loop_log.reset_session_for_tests()
        app, _mon, _ = self._armed()
        self._hold(app, _rl.HOLD_DELIVERY_SUPERSEDED)
        self.assertTrue(any("(not recorded)" in m for m, _s in app.spy_notify),
                        app.spy_notify)

    def test_hold_banners_fit_the_chrome_budget(self):
        """`_LOOP_STATUS_ROWS` is 2; wording that outgrows it costs the pane
        list a row via `_MAX_CHROME_ROWS`. Asserted against the real width."""
        usable = 38
        for code, banner in _rl.LOOP_HOLD_BANNERS.items():
            rows = -(-len(banner) // usable)      # ceil
            self.assertLessEqual(rows, mm._LOOP_STATUS_ROWS,
                                 f"{code}: {banner!r} needs {rows} rows")


class SupersededDeliveryTests(_LoopEventStoreMixin, unittest.TestCase):
    """A stale delivery must never kill the lifecycle that replaced it.

    `_submit_shadow_prompt`'s token check used to return "failed", which the
    caller routed to `_loop_auto_disarm`. So pressing `L` twice during a drain
    — disarm, then re-arm — had the OLD delivery disarm the NEW arm. Its
    sibling check in `_fire_shadow_recheck` already returned "not_ready"; the
    same condition had two opposite outcomes.
    """

    def _armed(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon, snap

    def test_a_rearm_during_the_drain_survives_the_stale_delivery(self):
        app, mon, _ = self._armed()
        ctrl = app._review_loop

        def _disarm_and_rearm_once_written():
            if mon.composer_text and ctrl.state == _rl.DELIVERING:
                ctrl.disarm()
                ctrl.arm(pending_work=True)   # the FRESH lifecycle
        mon.on_capture = _disarm_and_rearm_once_written

        _tick(app, 3)
        self.assertEqual(sum(1 for _p, k, _l in mon.sent if k == "Enter"), 0,
                         mon.sent)
        self.assertTrue(ctrl.armed,
                        "the stale delivery killed the fresh arm")
        self.assertFalse(any("left in the shadow composer" in m
                             for m, _s in app.spy_notify), app.spy_notify)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM), [])


class ReadyPreEnterStaysFatalTests(_LoopEventStoreMixin, unittest.TestCase):
    """Positive control for the case the abort scope deliberately EXCLUDES.

    `abort_fire` stamps no cooldown and preserves the streak, and `READY`
    collapses to ready-True — so aborting there would re-permit on the very
    next tick and RE-WRITE the prompt, an unbounded key-injection spin. It
    stays fatal, with the message that was already true.
    """

    def _armed(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon, snap

    def test_a_ready_composer_before_the_enter_disarms_and_never_refires(self):
        app, mon, _ = self._armed()
        mon.typed_tail = _rlfx.CLAUDE_AT_REST_RAW      # SHADOW_READY
        _tick(app, 6)                                  # well past a re-fire
        self.assertEqual(sum(1 for _p, k, _l in mon.sent if k == "Enter"), 0)
        self.assertFalse(app._review_loop.armed)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM),
                         [_rl.DISARM_TEXT_NOT_IN_COMPOSER])
        # The prompt was written ONCE. A spin would show many literal writes.
        self.assertEqual(sum(1 for _p, _k, literal in mon.sent if literal), 1,
                         mon.sent)


def _literal_writes(mon):
    return sum(1 for _p, _k, literal in mon.sent if literal is True)


def _enters(mon):
    return sum(1 for _p, k, literal in mon.sent
               if k == "Enter" and literal is False)


class ShadowPaneModeGuardTests(_LoopEventStoreMixin, unittest.TestCase):
    """Never send a key into a shadow pane that is in a tmux mode (t2001).

    With `mouse on`, a wheel-up over an inline shadow enters copy-mode.
    `capture-pane` still reads the UNDERLYING screen, so readiness reads READY
    and the loop fires — but `send-keys` goes to the mode's key table: the
    prompt runs as copy-mode commands, nothing reaches the agent, tmux returns
    rc 0, and the pre-Enter readback then finds an empty composer. Before this
    task that was a fatal `text_not_in_composer` disarm. Now it is a visible
    hold that releases on its own once the user leaves the mode.

    The fake models real tmux here (see `_LoopFakeMon`): a key sent while
    `pane_in_mode` is non-zero is swallowed, rc success. So the pre-fix code
    reproduces the reported disarm, which is what makes these tests red there.
    """

    def _armed(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon, snap

    def _holds(self):
        return [e for e in self.recorded()
                if e["kind"] == mm.review_loop_log.KIND_HOLD]

    def test_a_moded_shadow_gets_no_keys_and_the_loop_holds(self):
        app, mon, _ = self._armed()
        mon.pane_in_mode, mon.mode_name = "1", "copy-mode"
        _tick(app, 6)
        self.assertEqual(mon.sent, [], "a key reached a moded pane")
        self.assertGreater(mon.mode_queries, 0, "the guard never ran")
        ctrl = app._review_loop
        self.assertTrue(ctrl.armed)
        self.assertEqual(ctrl.state, _rl.WAITING)
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(_rl.HOLD_SHADOW_IN_MODE))
        holds = self._holds()
        self.assertEqual([e["reason"] for e in holds],
                         [_rl.HOLD_SHADOW_IN_MODE])
        self.assertEqual(holds[0]["pane_in_mode"], "1")
        self.assertEqual(holds[0]["pane_mode"], "copy-mode")
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM), [])
        holding = [m for m, _s in app.spy_notify if "holding" in m]
        self.assertEqual(len(holding), 1, app.spy_notify)
        # Actionable, not just descriptive (post-review): the user must learn
        # what releases the hold, since nothing else will.
        self.assertIn("scroll it to the bottom or press q", holding[0])
        self.assertIn("scroll it down or press q", app._loop_banner_text)

    def test_a_stacked_mode_counts_as_in_mode(self):
        """`#{pane_in_mode}` is the mode-stack DEPTH, not a flag (measured:
        "2" with copy-mode pushed over clock-mode). Reading only "1" as in-mode
        would call a stacked mode unreadable — still no key, wrong reason."""
        app, mon, _ = self._armed()
        mon.pane_in_mode, mon.mode_name = "2", "copy-mode"
        _tick(app, 6)
        self.assertEqual(mon.sent, [])
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_HOLD),
                         [_rl.HOLD_SHADOW_IN_MODE])

    def test_the_same_fixture_out_of_mode_delivers(self):
        """Negative control: without it, a fixture that can never deliver
        would pass the tests above vacuously."""
        app, mon, _ = self._armed()
        _tick(app, 6)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        self.assertEqual(_enters(mon), 1, mon.sent)
        self.assertEqual(app._review_loop.rounds_fired, 1)
        self.assertEqual(mon.swallowed_by_mode, 0)
        # Last, so the delivery half above stays a pre-fix-green control: the
        # guard actually ran on this path (2 = pre-write + one pre-Enter).
        self.assertEqual(mon.mode_queries, 2)

    def test_a_failed_mode_query_holds_and_writes_nothing(self):
        """The query AUTHORISES a write, so it fails closed."""
        app, mon, _ = self._armed()
        mon.mode_rc = 1
        _tick(app, 6)
        self.assertEqual(mon.sent, [], "a failed query authorised a write")
        self.assertGreater(mon.mode_queries, 0)
        self.assertTrue(app._review_loop.armed)
        holds = self._holds()
        self.assertEqual([e["reason"] for e in holds],
                         [_rl.HOLD_SHADOW_MODE_UNREADABLE])
        self.assertEqual(holds[0]["pane_in_mode"], "unreadable")
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(_rl.HOLD_SHADOW_MODE_UNREADABLE))

    def test_leaving_the_mode_delivers_on_the_next_tick(self):
        """Recovery end to end — the hold must provably RELEASE.

        Nothing in the stuck state may re-arm anything: the underlying screen
        is static and reads READY, so the settle latch stays clear and no
        cooldown is stamped. The only gate is the mode itself, re-read at
        every fire, so the first tick after the user leaves it delivers.
        """
        app, mon, _ = self._armed()
        mon.pane_in_mode, mon.mode_name = "1", "copy-mode"
        _tick(app, 4)
        self.assertEqual(mon.sent, [])
        self.assertEqual(app._loop_hold_reason, _rl.HOLD_SHADOW_IN_MODE)
        self.assertIsNone(app._loop_shadow_settle_until,
                          "the stuck state re-armed the settle latch")
        self.assertIsNone(app._review_loop.fired_at)

        mon.pane_in_mode, mon.mode_name = "0", ""
        _tick(app, 1)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        self.assertEqual(_enters(mon), 1, mon.sent)
        self.assertEqual(app._review_loop.rounds_fired, 1)
        self.assertIsNone(app._loop_hold_reason)
        self.assertTrue(app._loop_banner_text.startswith("⟳ recheck #1 sent"),
                        app._loop_banner_text)

    def test_a_mode_entered_after_the_write_withholds_the_enter(self):
        """The user can scroll back during the drain between write and Enter.

        The text IS in the composer then. The Enter must not go into the mode
        (in vi copy-mode it is copy-pipe-and-cancel: it would clobber the
        user's clipboard and exit their mode, and not submit).
        """
        app, mon, _ = self._armed()

        def _scroll_back_after_the_write(m):
            if m.mode_queries == 2:          # 1 = pre-write, 2 = pre-Enter
                m.pane_in_mode, m.mode_name = "1", "copy-mode"
        mon.on_mode_query = _scroll_back_after_the_write
        _tick(app, 6)
        self.assertGreaterEqual(mon.mode_queries, 2, "pre-Enter query missing")
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        self.assertEqual(_enters(mon), 0, mon.sent)
        self.assertTrue(mon.composer_text.startswith("refetch and recheck"),
                        mon.composer_text)
        self.assertTrue(app._review_loop.armed)
        holds = self._holds()
        self.assertEqual([e["reason"] for e in holds],
                         [_rl.HOLD_PRE_ENTER_IN_MODE])
        self.assertEqual(holds[0]["pre_enter_verdict"], _rl.SHADOW_BUSY)
        self.assertEqual(holds[0]["pane_in_mode"], "1")
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(_rl.HOLD_PRE_ENTER_IN_MODE))

        # BUSY holds the loop: more ticks must not re-write the prompt.
        _tick(app, 4)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)

        # Release: the user clears the composer and leaves the mode. The BUSY
        # ticks armed the settle latch, so its deadline must pass first.
        mon.on_mode_query = None
        mon.pane_in_mode, mon.mode_name = "0", ""
        mon.composer_text = ""
        _advance_past_settle(app)
        _tick(app, 3)
        self.assertEqual(_literal_writes(mon), 2, mon.sent)
        self.assertEqual(_enters(mon), 1, mon.sent)
        self.assertEqual(app._review_loop.rounds_fired, 1)
        self.assertIsNone(app._loop_hold_reason)

    def test_a_failed_pre_enter_mode_query_withholds_the_enter(self):
        app, mon, _ = self._armed()

        def _query_fails_after_the_write(m):
            if m.mode_queries == 2:
                m.mode_rc = 1
        mon.on_mode_query = _query_fails_after_the_write
        _tick(app, 6)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        self.assertEqual(_enters(mon), 0, mon.sent)
        self.assertTrue(app._review_loop.armed)
        holds = self._holds()
        self.assertEqual([e["reason"] for e in holds],
                         [_rl.HOLD_PRE_ENTER_MODE_UNREADABLE])
        self.assertEqual(holds[0]["pane_in_mode"], "unreadable")
        self.assertEqual(holds[0]["pre_enter_verdict"], _rl.SHADOW_BUSY)

    # --- the guarded Enter (t2309) -------------------------------------------
    #
    # The pre-Enter read cannot close a mode entered in the one round trip
    # between it and the keystroke (the t2001 residual). The Enter is now ONE
    # guarded `if-shell` whose condition carries "not in a mode" and the run
    # identity read before the write, so tmux re-checks both atomically.

    def test_a_mode_entered_between_the_read_and_the_enter_withholds_it(self):
        """The closed residual. The pre-Enter read answers "not in a mode",
        and the user enters copy-mode right after it. Pre-t2309 the plain
        `send_keys` Enter went into the mode (copy-pipe-and-cancel)."""
        app, mon, _ = self._armed()

        def _scroll_back_after_the_read(m):
            if m.mode_queries == 2:          # 1 = pre-write, 2 = pre-Enter
                m.pane_in_mode, m.mode_name = "1", "copy-mode"
                m.after_mode_reply = None
        mon.after_mode_reply = _scroll_back_after_the_read
        _tick(app, 6)
        self.assertEqual(mon.swallowed_by_mode, 0, "an Enter reached the mode")
        self.assertEqual(_enters(mon), 0, mon.sent)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        self.assertTrue(mon.composer_text.startswith("refetch and recheck"),
                        mon.composer_text)
        self.assertTrue(mon.in_mode(), "the user's mode was cancelled")
        self.assertTrue(app._review_loop.armed)
        holds = self._holds()
        self.assertEqual([e["reason"] for e in holds],
                         [_rl.HOLD_PRE_ENTER_IN_MODE])
        # The read DID say "not in a mode": the dispatch is what caught it.
        self.assertEqual(holds[0]["pane_in_mode"], "0")
        self.assertEqual(holds[0]["enter_dispatch"], "skipped:in_mode")
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(_rl.HOLD_PRE_ENTER_IN_MODE))

        # Same release as the pre-read hold: BUSY holds without re-writing;
        # the user clears the composer and leaves the mode; it re-fires.
        _tick(app, 4)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        mon.pane_in_mode, mon.mode_name = "0", ""
        mon.composer_text = ""
        _advance_past_settle(app)
        _tick(app, 3)
        self.assertEqual(_literal_writes(mon), 2, mon.sent)
        self.assertEqual(_enters(mon), 1, mon.sent)
        self.assertEqual(app._review_loop.rounds_fired, 1)

    def test_a_shadow_run_replaced_before_the_enter_disarms(self):
        """The shadow is respawned between the write and the Enter: the run
        the prompt was typed into is gone, so the Enter must not go to the
        new process — a verified absence, so disarm."""
        app, mon, _ = self._armed()

        def _respawn_after_the_read(m):
            if m.mode_queries == 2:
                m.run_pid = "5151"
                m.after_mode_reply = None
        mon.after_mode_reply = _respawn_after_the_read
        _tick(app, 6)
        self.assertEqual(_enters(mon), 0, mon.sent)
        self.assertEqual(mon.enter_skips, 1)
        self.assertFalse(app._review_loop.armed)
        events = self.reasons(mm.review_loop_log.KIND_DISARM)
        self.assertEqual(events, [_rl.DISARM_SHADOW_RUN_CHANGED])
        recorded = [e for e in self.recorded()
                    if e["kind"] == mm.review_loop_log.KIND_DISARM]
        self.assertEqual(recorded[0]["enter_dispatch"], "skipped:identity_changed")

    def test_a_frozen_shadow_gets_no_keys_and_holds(self):
        """A frozen shadow keeps its binding across the stand-in respawn, so
        the loop still sees it — but it is a viewer: nothing is written."""
        app, mon, _ = self._armed()
        mon.frozen = "rec-1"
        _tick(app, 6)
        self.assertEqual(mon.sent, [])
        self.assertGreater(mon.identity_queries, 0, "the identity read never ran")
        self.assertTrue(app._review_loop.armed)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_HOLD),
                         [_rl.HOLD_SHADOW_FROZEN])
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(_rl.HOLD_SHADOW_FROZEN))
        # Restored (a fresh, unfrozen run): the next fire delivers.
        mon.frozen, mon.run_pid = "", "6161"
        _tick(app, 2)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        self.assertEqual(_enters(mon), 1, mon.sent)

    def test_an_unreadable_shadow_identity_holds_and_writes_nothing(self):
        """The identity authorises the Enter's binding, so it fails closed."""
        app, mon, _ = self._armed()
        mon.identity_rc = 1
        _tick(app, 6)
        self.assertEqual(mon.sent, [])
        self.assertTrue(app._review_loop.armed)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_HOLD),
                         [_rl.HOLD_SHADOW_IDENTITY_UNREADABLE])
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM), [])

    def _fatal_verdict_row(self, tail, verdict):
        """Fix 5: the record alone must tell READY from WORKING.

        Both stay fatal for a VALID token — WORKING is the new control here;
        READY is also `ReadyPreEnterStaysFatalTests`.
        """
        app, mon, _ = self._armed()
        mon.typed_tail = tail
        _tick(app, 6)
        self.assertEqual(_enters(mon), 0)
        self.assertFalse(app._review_loop.armed)
        events = self.recorded()
        self.assertEqual([e["reason"] for e in events],
                         [_rl.DISARM_TEXT_NOT_IN_COMPOSER], events)
        self.assertEqual(events[0]["pre_enter_verdict"], verdict)
        self.assertEqual(events[0]["pane_in_mode"], "0")

    def test_a_ready_pre_enter_read_records_its_verdict_and_mode(self):
        self._fatal_verdict_row(_rlfx.CLAUDE_AT_REST_RAW, _rl.SHADOW_READY)

    def test_a_working_pre_enter_read_records_its_verdict_and_mode(self):
        self._fatal_verdict_row(_rlfx.CLAUDE_STREAMING_RAW, _rl.SHADOW_WORKING)


class SupersessionDuringDeliveryAwaitsTests(_LoopEventStoreMixin,
                                            unittest.TestCase):
    """A disarm + RE-ARM during any delivery await never decides an outcome.

    `_service_review_loop` routes every "failed" outcome to
    `_loop_auto_disarm` with no generation check. So a stale delivery that
    returns a FATAL code after an await kills the lifecycle that replaced it.
    The token check therefore sits after the last await and before every
    verdict branch — fatal ones included — and before the budget-exhausted
    return. (t2001; before it, READY/WORKING were dispatched BEFORE the check,
    and the exhaustion return had none.)

    Each row asserts its hook actually fired, so no row can pass vacuously.
    """

    def _armed(self, **kwargs):
        app, mon, snap = _loop_app(self, **kwargs)
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon, snap

    def _run_until_rearmed(self, app, mon, install):
        """Tick until the hook has re-armed, then stop: the FRESH lifecycle's
        own later deliveries are not what is under test."""
        ctrl = app._review_loop
        state = {"gen": None}

        def rearm():
            ctrl.disarm()
            ctrl.arm(pending_work=True)
            state["gen"] = ctrl.generation
        install(mon, ctrl, rearm)
        for _ in range(8):
            _tick(app, 1)
            if state["gen"] is not None:
                break
        self.assertIsNotNone(state["gen"], "the hook never fired")
        return state["gen"]

    def _assert_fresh_arm_survived(self, app, gen):
        ctrl = app._review_loop
        self.assertTrue(ctrl.armed, "the stale delivery killed the fresh arm")
        self.assertEqual(ctrl.generation, gen)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM), [])
        self.assertFalse(any("disarmed" in m for m, _s in app.spy_notify),
                         app.spy_notify)
        self.assertIn(_rl.HOLD_DELIVERY_SUPERSEDED,
                      self.reasons(mm.review_loop_log.KIND_HOLD))

    def test_rearm_at_the_pre_write_mode_query_writes_nothing(self):
        app, mon, _ = self._armed()

        def install(m, _ctrl, rearm):
            def hook(fake):
                if fake.mode_queries == 1:
                    rearm()
            m.on_mode_query = hook
        gen = self._run_until_rearmed(app, mon, install)
        self.assertEqual(mon.sent, [])
        self._assert_fresh_arm_survived(app, gen)

    def test_rearm_at_the_identity_read_writes_nothing(self):
        """The shadow-run read before the write is a new await (t2309)."""
        app, mon, _ = self._armed()

        def install(m, _ctrl, rearm):
            def hook(fake):
                if fake.identity_queries == 1:
                    rearm()
            m.on_identity_query = hook
        gen = self._run_until_rearmed(app, mon, install)
        self.assertEqual(mon.sent, [])
        self._assert_fresh_arm_survived(app, gen)

    def _pre_enter_query_row(self, tail):
        app, mon, _ = self._armed()
        mon.typed_tail = tail

        def install(m, _ctrl, rearm):
            def hook(fake):
                if fake.mode_queries == 2:       # 1 = pre-write, 2 = pre-Enter
                    rearm()
            m.on_mode_query = hook
        gen = self._run_until_rearmed(app, mon, install)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        self.assertEqual(_enters(mon), 0, mon.sent)
        self._assert_fresh_arm_survived(app, gen)

    def test_rearm_at_the_pre_enter_mode_query_busy(self):
        self._pre_enter_query_row(_rlfx.CLAUDE_TYPED_RAW)

    def test_rearm_at_the_pre_enter_mode_query_ready(self):
        self._pre_enter_query_row(_rlfx.CLAUDE_AT_REST_RAW)

    def test_rearm_at_the_pre_enter_mode_query_working(self):
        self._pre_enter_query_row(_rlfx.CLAUDE_STREAMING_RAW)

    def _pre_enter_capture_row(self, tail):
        """The pre-existing gap: the drain and capture awaits preceded the
        READY/WORKING dispatch, which preceded the token check."""
        app, mon, _ = self._armed()
        mon.typed_tail = tail

        def install(m, ctrl, rearm):
            def hook():
                # The first capture after the prompt write.
                if (_literal_writes(m) == 1 and _enters(m) == 0
                        and ctrl.state == _rl.DELIVERING):
                    rearm()
            m.on_capture = hook
        gen = self._run_until_rearmed(app, mon, install)
        self.assertEqual(_enters(mon), 0, mon.sent)
        self._assert_fresh_arm_survived(app, gen)

    def test_rearm_at_the_pre_enter_capture_busy(self):
        self._pre_enter_capture_row(_rlfx.CLAUDE_TYPED_RAW)

    def test_rearm_at_the_pre_enter_capture_ready(self):
        self._pre_enter_capture_row(_rlfx.CLAUDE_AT_REST_RAW)

    def test_rearm_at_the_pre_enter_capture_working(self):
        self._pre_enter_capture_row(_rlfx.CLAUDE_STREAMING_RAW)

    def test_rearm_at_the_final_post_enter_capture_never_disarms(self):
        """The budget-exhausted return used to follow the last drain + capture
        with no token check, so it disarmed whatever lifecycle was live."""
        app, mon, _ = self._armed()
        mon.swallow_enter = True
        last_enter = _rl.SHADOW_SUBMIT_RETRIES + 1

        def install(m, ctrl, rearm):
            def hook():
                if _enters(m) == last_enter and ctrl.state == _rl.DELIVERING:
                    rearm()
            m.on_capture = hook
        gen = self._run_until_rearmed(app, mon, install)
        self.assertEqual(_enters(mon), last_enter, mon.sent)
        self._assert_fresh_arm_survived(app, gen)

    # -- the fresh lifecycle's HOLD state (t2009) -------------------------
    #
    # Surviving the stale delivery is not enough: its outcome must not touch
    # the hold state either, which belongs to the lifecycle that replaced it.
    # Each hook re-arms and then holds the FRESH lifecycle for a reason that
    # paints a banner, so a lost or overwritten reason shows on the banner too.

    _FRESH_HOLD = _rl.HOLD_SHADOW_IN_MODE

    def _assert_fresh_hold_intact(self, app):
        self.assertEqual(app._loop_hold_reason, self._FRESH_HOLD)
        self.assertEqual(app._loop_banner_text,
                         _rl.loop_hold_banner(self._FRESH_HOLD))
        # The edge trigger was not reset: the fresh lifecycle holding again
        # for the same cause neither re-records nor re-toasts.
        app._loop_hold(self._FRESH_HOLD)
        self.assertEqual(
            self.reasons(mm.review_loop_log.KIND_HOLD).count(self._FRESH_HOLD),
            1, self.recorded())
        toast = _rl.loop_reason_message(self._FRESH_HOLD)
        self.assertEqual(sum(1 for m, _s in app.spy_notify if toast in m), 1,
                         app.spy_notify)

    def test_a_stale_sent_keeps_the_fresh_lifecycles_hold(self):
        """A non-BUSY post-Enter read returns "sent" with no token re-check,
        and the caller cleared the hold whatever `confirm_fire` answered."""
        app, mon, _ = self._armed()

        def install(m, ctrl, rearm):
            def hook():
                # The post-Enter capture; the composer submits, so the read
                # is non-BUSY and the delivery returns "sent".
                if _enters(m) == 1 and ctrl.state == _rl.DELIVERING:
                    rearm()
                    app._loop_hold(self._FRESH_HOLD)
            m.on_capture = hook
        gen = self._run_until_rearmed(app, mon, install)
        self.assertEqual(_enters(mon), 1, mon.sent)
        self.assertTrue(mon.submitted, "the \"sent\" route was not taken")
        ctrl = app._review_loop
        self.assertTrue(ctrl.armed, "the stale delivery killed the fresh arm")
        self.assertEqual(ctrl.generation, gen)
        self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM), [])
        self.assertEqual(ctrl.rounds_fired, 0,
                         "the stale delivery was confirmed into the fresh "
                         "lifecycle")
        self._assert_fresh_hold_intact(app)

    def test_a_stale_not_ready_keeps_the_fresh_lifecycles_hold(self):
        """The superseded hold is RECORDED (t1606), but it used to overwrite
        the fresh lifecycle's reason with a banner-less one."""
        app, mon, _ = self._armed()
        mon.typed_tail = _rlfx.CLAUDE_TYPED_RAW

        def install(m, ctrl, rearm):
            def hook():
                # The first capture after the prompt write.
                if (_literal_writes(m) == 1 and _enters(m) == 0
                        and ctrl.state == _rl.DELIVERING):
                    rearm()
                    app._loop_hold(self._FRESH_HOLD)
            m.on_capture = hook
        gen = self._run_until_rearmed(app, mon, install)
        self.assertEqual(_enters(mon), 0, mon.sent)
        self._assert_fresh_arm_survived(app, gen)
        self._assert_fresh_hold_intact(app)
        self.assertFalse(
            any(_rl.loop_reason_message(_rl.HOLD_DELIVERY_SUPERSEDED) in m
                for m, _s in app.spy_notify), app.spy_notify)


class ComposerPayloadProofTests(_LoopEventStoreMixin, unittest.TestCase):
    """Before every Enter the shadow composer must hold EXACTLY the prompt (t2274).

    `SHADOW_BUSY` only says the composer holds SOME typed text: text the user
    added after the prompt, or a draft typed right after a real submit, would
    be submitted by an Enter authorised on BUSY alone. The gate is the shared
    `agent_submit` loop (t2275), so these run end to end through a tick.
    The pre-fix control (the BUSY-only gate accepting both hazards) was run
    once against the pre-refactor code and is recorded in the t2275 plan.
    """

    APPENDED = " plus my own words"
    DRAFT = "an unrelated draft of mine"
    AGENTS = (
        ("claude", _SHADOW_LIST_CLAUDE, _rlfx.CLAUDE_TYPED_RAW),
        ("codex", _SHADOW_LIST_CODEX, _rlfx.CODEX_TYPED_RAW),
        ("opencode", _SHADOW_LIST_OPENCODE, _rlfx.OPENCODE_TYPED_RAW),
    )
    AT_REST = {
        _rlfx.CLAUDE_TYPED_RAW: _rlfx.CLAUDE_AT_REST_RAW,
        _rlfx.CODEX_TYPED_RAW: _rlfx.CODEX_AT_REST_RAW,
        _rlfx.OPENCODE_TYPED_RAW: _rlfx.OPENCODE_AT_REST_AFTER_TURN_RAW,
    }

    def _armed(self, agent_list=_SHADOW_LIST_CLAUDE, typed=_rlfx.CLAUDE_TYPED_RAW,
               width=60):
        app, mon, snap = _loop_app(self, async_list=agent_list, typed_tail=typed,
                                   raw_tail=self.AT_REST[typed])
        mon.shadow_width = width
        app._review_loop.arm(pending_work=True)
        app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                              "%1", None, (100, 30))
        return app, mon

    def test_the_genuine_prompt_is_submitted_at_both_shadow_widths(self):
        """The positive control: every measured agent, both measured widths."""
        for agent, listing, typed in self.AGENTS:
            for width in (60, 44):
                with self.subTest(agent=agent, width=width):
                    app, mon = self._armed(listing, typed, width)
                    _tick(app, 3)
                    self.assertEqual(_literal_writes(mon), 1, mon.sent)
                    self.assertEqual(_enters(mon), 1, mon.sent)
                    self.assertNotIn(_rl.HOLD_PRE_ENTER_COMPOSER_UNPROVABLE,
                                     self.reasons())

    def test_appended_user_text_gets_no_enter(self):
        for agent, listing, typed in self.AGENTS:
            with self.subTest(agent=agent):
                app, mon = self._armed(listing, typed)

                def typed_more(m=mon):
                    if (_literal_writes(m) == 1 and _enters(m) == 0
                            and m.composer_text
                            and not m.composer_text.endswith(self.APPENDED)):
                        m.composer_text += self.APPENDED
                mon.on_capture = typed_more
                _tick(app, 3)
                self.assertEqual(_enters(mon), 0, mon.sent)
                self.assertTrue(app._review_loop.armed, "a hold, not a disarm")
                self.assertIn(_rl.HOLD_PRE_ENTER_COMPOSER_CHANGED,
                              self.reasons(mm.review_loop_log.KIND_HOLD))
                self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM), [])

    def test_a_foreign_draft_after_the_enter_gets_no_retry_enter(self):
        for agent, listing, typed in self.AGENTS:
            with self.subTest(agent=agent):
                app, mon = self._armed(listing, typed)

                def drafted(m=mon):
                    if _enters(m) == 1 and m.submitted and not m.composer_text:
                        m.composer_text = self.DRAFT
                mon.on_capture = drafted
                _tick(app, 3)
                self.assertEqual(_enters(mon), 1, mon.sent)
                self.assertTrue(
                    any("then held other text" in m for m, _s in app.spy_notify),
                    app.spy_notify)
                self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM), [])

    def test_a_changed_composer_at_the_retry_is_sent_with_a_warning(self):
        """The first Enter looked swallowed; by the retry's pre-Enter read the
        composer holds something else (a foreign draft) or cannot be read. An
        Enter is already out, so the prompt may have gone: never a "nothing
        submitted" hold (its abort_fire keeps the streak and stamps no
        cooldown, so a later tick could fire a duplicate round)."""
        def at_retry_pre_read(change):
            def hook(m, seen=[0]):
                if _enters(m) == 1:
                    seen[0] += 1
                    if seen[0] == 2:          # 1 = post-Enter read, 2 = retry pre-read
                        change(m)
            return hook

        def draft(m):
            m.composer_text = self.DRAFT

        def resized(m):
            m.pane_width_reply = 61
        for label, change in (("changed", draft), ("unprovable", resized)):
            with self.subTest(label):
                app, mon = self._armed()
                mon.swallow_enter = True
                hook = at_retry_pre_read(change)
                mon.on_capture = lambda m=mon, h=hook: h(m)
                _tick(app, 3)
                self.assertEqual(_enters(mon), 1, mon.sent)
                self.assertTrue(
                    any("submission could not be verified" in msg
                        for msg, _s in app.spy_notify), app.spy_notify)
                holds = self.reasons(mm.review_loop_log.KIND_HOLD)
                self.assertNotIn(_rl.HOLD_PRE_ENTER_COMPOSER_CHANGED, holds)
                self.assertNotIn(_rl.HOLD_PRE_ENTER_COMPOSER_UNPROVABLE, holds)
                self.assertEqual(self.reasons(mm.review_loop_log.KIND_DISARM), [])

    def test_an_unprovable_composer_gets_no_enter(self):
        """A composer region that does not read as measured (here: the pane
        width disagrees with the composer's rule rows) authorises nothing."""
        app, mon = self._armed()
        mon.pane_width_reply = 61
        _tick(app, 3)
        self.assertEqual(_enters(mon), 0, mon.sent)
        self.assertIn(_rl.HOLD_PRE_ENTER_COMPOSER_UNPROVABLE,
                      self.reasons(mm.review_loop_log.KIND_HOLD))

    def test_the_new_holds_have_banners_and_honest_messages(self):
        for code in (_rl.HOLD_PRE_ENTER_COMPOSER_CHANGED,
                     _rl.HOLD_PRE_ENTER_COMPOSER_UNPROVABLE):
            with self.subTest(code):
                self.assertTrue(_rl.loop_hold_banner(code))
                self.assertLessEqual(len(_rl.loop_hold_banner(code)), 76)
                self.assertIn("nothing submitted", _rl.loop_reason_message(code))


class QueryPaneModeTests(unittest.TestCase):
    """`monitor_core.query_pane_mode` — the reply shapes, measured (t2001).

    Measured on tmux 3.7c: a normal pane answers `%N\\t0\\t`, copy-mode
    `%N\\t1\\tcopy-mode`, copy-mode over clock-mode `%N\\t2\\tcopy-mode` (the
    field is the mode-stack DEPTH), and a dead or never-existing pane answers
    rc 0 with EMPTY fields — so the pane-id echo, not the rc, is what makes a
    missing pane fail closed.
    """

    class _Stub:
        def __init__(self, rc, out):
            self.rc, self.out, self.calls = rc, out, []

        async def tmux_run_async(self, args, timeout=5.0):
            self.calls.append(args)
            return (self.rc, self.out)

    def _q(self, rc, out, pane="%5"):
        stub = self._Stub(rc, out)
        return asyncio.run(mc.query_pane_mode(stub, pane)), stub

    def test_reply_shapes(self):
        rows = [
            ((1, "%5\t0\t\n"), (None, "")),          # tmux error
            ((-1, ""), (None, "")),                   # timeout / transport
            ((0, ""), (None, "")),                    # empty stdout
            ((0, "\t\t\n"), (None, "")),              # dead pane (measured)
            ((0, "%6\t1\tcopy-mode\n"), (None, "")),  # someone else's pane
            ((0, "%5\tx\t\n"), (None, "")),
            ((0, "%5\t-1\t\n"), (None, "")),
            ((0, "%5\t²\t\n"), (None, "")),      # a non-ASCII "digit"
            ((0, "%5\n"), (None, "")),                # no flag at all
            ((0, "%5\t0\t\n"), (False, "")),
            ((0, "%5\t1\tcopy-mode\n"), (True, "copy-mode")),
            ((0, "%5\t2\tcopy-mode\n"), (True, "copy-mode")),
            ((0, "%5\t1"), (True, "")),               # two fields, no newline
        ]
        for (rc, out), want in rows:
            with self.subTest(rc=rc, out=out):
                got, _stub = self._q(rc, out)
                self.assertEqual(got, want)

    def test_no_monitor_is_unreadable(self):
        self.assertEqual(asyncio.run(mc.query_pane_mode(None, "%5")),
                         (None, ""))

    def test_argv(self):
        _got, stub = self._q(0, "%5\t0\t\n")
        self.assertEqual(stub.calls, [[
            "display-message", "-p", "-t", "%5",
            "#{pane_id}\t#{pane_in_mode}\t#{pane_mode}"]])


# ===========================================================================
# Automatic triage (`>ct`) of a costly review
# ===========================================================================

_R1_AT = "2026-08-11T14:03:27Z"
_R2_AT = "2026-08-11T14:09:41Z"
_TRIAGE_LABEL = "Review: concern triage"


def _review_text(round_no=1, at=_R1_AT, *, effort="medium",
                 label="Review: plan challenge"):
    """A labelled, complete, round-headed review as the shadow pane shows it."""
    return (
        f"some earlier pane output\n{label}\n===AITASK-CONCERNS===\n"
        f"Round: {round_no} @ {at}\n"
        "- [high | Step 7 guard] The guard double-commits the lock. "
        "Improves: correctness(high). Worsens: nothing. "
        f"Effort: {effort}. Disposition: blocking.\n"
        "===END-CONCERNS===\n"
    )


def _iso(epoch):
    import time as _time
    return _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime(epoch))


class _TriageAppMixin(_LoopEventStoreMixin):
    """An app whose shadow shows a costly review that is provably current.

    ``mon.stamp`` is when the shadow last read the agent, ``mon.last_change``
    when the agent last changed: both real inputs of the freshness verdict, read
    through the production functions. ``mon.events`` lists, in order, what a
    DELIVERY did (nothing is recorded while no delivery is reserved).
    """

    REVIEWED = mc.parse_reviewed_at_epoch(_R1_AT)

    def _app(self, text=None, *, armed=True, auto=True, pending_work=False,
             **kwargs):
        app, mon, snap = _loop_app(self, stale=False, **kwargs)
        self.shown = [_review_text() if text is None else text]
        self.captures = 0

        async def capture(*_args, **_kwargs):
            self.captures += 1
            return self.shown[0]
        _stub_capture(self, capture)

        mon.events = []
        mon.stamp_ok = True
        mon.stamp = str(self.REVIEWED - 5)
        mon.last_change = self.REVIEWED - 60
        mon.on_reading = None

        def note(kind):
            if app._review_loop.state == _rl.DELIVERING:
                mon.events.append(kind)

        async def get_pane_option(_pane_id, _option, timeout=2.0):
            note("reading")
            await asyncio.sleep(0)
            if (mon.on_reading is not None
                    and app._review_loop.state == _rl.DELIVERING):
                mon.on_reading()
            return (mon.stamp_ok, mon.stamp if mon.stamp_ok else "")

        real_async, real_send = mon.tmux_run_async, mon.send_keys

        async def tmux_run_async(args, timeout=5.0):
            if args[0] == "capture-pane":
                note("capture")
            elif args[0] == "display-message":
                note("identity" if args[-1] == mc.RUN_IDENTITY_FORMAT else
                     "width" if "pane_width" in args[-1] else "mode")
            return await real_async(args, timeout)

        def send_keys(pane_id, keys, literal=False):
            note("write" if literal else "key")
            return real_send(pane_id, keys, literal)

        mon.get_pane_option = get_pane_option
        mon.get_last_change_wall = lambda _pane_id: mon.last_change
        mon.tmux_run_async = tmux_run_async
        mon.send_keys = send_keys
        if armed:
            app._review_loop.arm(pending_work=pending_work)
            app._loop_auto_triage = auto
            app._loop_baseline = (snap.content, snap.awaiting_input_kind,
                                  "%1", None, (100, 30))
        return app, mon, snap

    def _agent_moves_on(self, mon):
        """The agent changed after the shadow last read it."""
        mon.last_change = self.REVIEWED + 600

    def _agent_works(self, app, mon, snap):
        """One tick of the agent working, then it waits for input again."""
        self._agent_moves_on(mon)
        snap.content += "\nmore agent output"
        snap.awaiting_input = False
        _tick(app, 1)
        snap.awaiting_input = True

    def _pick(self, app):
        """Open the real picker flow; returns ``(modal, dismiss)``."""
        asyncio.run(app.action_pick_concerns())
        return app.spy_pushed[-1]

    def _confirm_pick(self, app):
        modal, dismiss = self._pick(app)
        dismiss(_pick_result(forwarded=modal._concerns[:1]))

    def _status(self, app):
        return _rl.published_status(app._review_loop, app._loop_hold_reason)

    def assert_nothing_sent(self, mon):
        self.assertEqual(mon.sent, [])
        self.assertEqual(mon.enter_dispatches, 0)

    def assert_triaged_once(self, mon):
        self.assertEqual(mon.sent, [("%5", ">ct", True), ("%5", "Enter", False)])


class AutoTriageDeliveryTests(_TriageAppMixin, unittest.TestCase):
    AGENTS = (
        (_SHADOW_LIST_CLAUDE, _rlfx.CLAUDE_TYPED_RAW, _rlfx.CLAUDE_AT_REST_RAW),
        (_SHADOW_LIST_CODEX, _rlfx.CODEX_TYPED_RAW, _rlfx.CODEX_AT_REST_RAW),
        (_SHADOW_LIST_OPENCODE, _rlfx.OPENCODE_TYPED_RAW,
         _rlfx.OPENCODE_AT_REST_AFTER_TURN_RAW),
    )

    def test_a_costly_review_gets_one_request_in_the_shadow_only(self):
        for listing, typed, rest in self.AGENTS:
            for width in (60, 44):
                with self.subTest(listing=listing, width=width):
                    app, mon, _ = self._app(async_list=listing,
                                            typed_tail=typed, raw_tail=rest)
                    mon.shadow_width = width
                    _tick(app, 8)
                    self.assert_triaged_once(mon)
                    self.assertTrue(app._review_loop.armed)
                    self.assertEqual(app._review_loop.rounds_fired, 0)
                    self.assertEqual(self.recorded(), [])

    def test_the_whole_cycle(self):
        """Review, triage, agent works, recheck, next review, next triage."""
        app, mon, snap = self._app()
        _tick(app, 4)
        self.assert_triaged_once(mon)
        self.assertEqual(app._loop_banner_text,
                         "\u27f3 triage sent \u2014 waiting for shadow")
        self.assertEqual(self._status(app), _rl.LOOP_WAITING)
        # The triaged block arrives: the banner moves on, nothing is sent.
        self.shown[0] = _review_text(label=_TRIAGE_LABEL)
        _tick(app, 3)
        self.assertEqual(app._loop_banner_text, "\u27f3 auto-recheck ARMED")
        self.assert_triaged_once(mon)
        # The agent answers the picked concerns.
        self._agent_works(app, mon, snap)
        _tick(app, 4)
        self.assertEqual(_literal_writes(mon), 2, mon.sent)
        self.assertTrue(mon.sent[2][1].startswith("refetch and recheck round 2"))
        self.assertEqual(app._review_loop.rounds_fired, 1)
        # The shadow re-reads the agent, then shows round 2.
        mon.stamp = str(self.REVIEWED + 700)
        _tick(app, 4)
        self.assertEqual(_literal_writes(mon), 2, "the old review is stale")
        mon.last_change = self.REVIEWED + 300      # before round 2 was made
        self.shown[0] = _review_text(2, _R2_AT)
        _tick(app, 4)
        self.assertEqual(mon.sent[4:],
                         [("%5", ">ct", True), ("%5", "Enter", False)])

    def test_when_nothing_is_sent(self):
        def off(app, _mon):
            app._loop_auto_triage = False

        def read_stale(_app, mon):
            mon.stamp = str(self.REVIEWED - 100)

        def review_older_than_the_agents_output(_app, mon):
            # The recheck window: the shadow has re-read, the old review stays.
            mon.last_change = self.REVIEWED + 600
            mon.stamp = str(self.REVIEWED + 700)

        def agent_not_observed(_app, mon):
            mon.last_change = None

        def stamped(value):
            def change(_app, mon):
                mon.stamp = value
            return change

        def shown(text):
            def change(_app, _mon):
                self.shown[0] = text
            return change

        for name, change in (
            ("setting off", off),
            ("the shadow has not read the newest output", read_stale),
            ("the review predates the output", review_older_than_the_agents_output),
            ("the agent's last change is unknown", agent_not_observed),
            ("the shadow never recorded a read", stamped("")),
            ("the recorded read is not a number", stamped("nan")),
            ("the recorded read is infinite", stamped("inf")),
            ("a cheap review", shown(_review_text(effort="low"))),
            ("a triage", shown(_review_text(label=_TRIAGE_LABEL))),
            ("a review without its label", shown(_review_text(label="prose"))),
            ("a review still being printed",
             shown(_review_text().replace("===END-CONCERNS===\n", ""))),
            ("an unreadable screen", shown(None)),
        ):
            with self.subTest(name):
                app, mon, _ = self._app()
                change(app, mon)
                _tick(app, 6)
                self.assert_nothing_sent(mon)
                self.assertTrue(app._review_loop.armed)

    def test_control_the_same_app_does_send(self):
        app, mon, _ = self._app()
        _tick(app, 6)
        self.assert_triaged_once(mon)

    def test_every_shared_guard_also_guards_a_triage(self):
        """Nothing is entered, the loop lives, and the record says what kind of
        request was held."""
        appended = " plus my own words"

        def in_mode(mon):
            mon.pane_in_mode, mon.mode_name = "1", "copy-mode"

        def mode_unreadable(mon):
            mon.mode_rc = 1

        def frozen(mon):
            mon.frozen = "some-record"

        def identity_unreadable(mon):
            mon.identity_rc = 1

        def user_adds_text(mon):
            def typed():
                if mon.composer_text and not mon.composer_text.endswith(appended):
                    mon.composer_text += appended
            mon.on_capture = typed

        def dialog(mon):
            mon.typed_tail = _rlfx.CLAUDE_DIALOG_RAW

        for change, reason, writes in (
            (in_mode, _rl.HOLD_SHADOW_IN_MODE, 0),
            (mode_unreadable, _rl.HOLD_SHADOW_MODE_UNREADABLE, 0),
            (frozen, _rl.HOLD_SHADOW_FROZEN, 0),
            (identity_unreadable, _rl.HOLD_SHADOW_IDENTITY_UNREADABLE, 0),
            (user_adds_text, _rl.HOLD_PRE_ENTER_COMPOSER_CHANGED, 1),
            (dialog, _rl.HOLD_PRE_ENTER_DIALOG, 1),
        ):
            with self.subTest(reason):
                app, mon, _ = self._app()
                change(mon)
                _tick(app, 3)
                self.assertEqual(_literal_writes(mon), writes, mon.sent)
                self.assertEqual(_enters(mon), 0)
                self.assertEqual(app._loop_hold_reason, reason)
                newest = self.recorded()[0]
                self.assertEqual((newest["kind"], newest["reason"],
                                  newest["delivery"]),
                                 (mm.review_loop_log.KIND_HOLD, reason, "triage"))
                self.assertTrue(app._review_loop.armed)

    def test_a_draft_in_the_composer_is_never_written_over(self):
        app, mon, _ = self._app(raw_tail=_rlfx.CLAUDE_TYPED_RAW)
        _tick(app, 6)
        self.assert_nothing_sent(mon)
        self.assertTrue(app._review_loop.holding_for_shadow)

    def test_a_replaced_shadow_run_gets_no_enter(self):
        app, mon, _ = self._app()
        mon.on_capture = lambda: (
            setattr(mon, "run_pid", "9999") if mon.composer_text else None)
        _tick(app, 3)
        self.assertEqual(_literal_writes(mon), 1)
        self.assertEqual(_enters(mon), 0)
        self.assertFalse(app._review_loop.armed)
        newest = self.recorded()[0]
        self.assertEqual((newest["reason"], newest["delivery"]),
                         (_rl.DISARM_SHADOW_RUN_CHANGED, "triage"))

    def test_a_recheck_is_recorded_as_one(self):
        app, mon, _ = self._app(pending_work=True)
        self._agent_moves_on(mon)
        mon.pane_in_mode = "1"
        _tick(app, 6)
        self.assertEqual(self.recorded()[0]["delivery"], "recheck")


class AutoTriageScanCostTests(_TriageAppMixin, unittest.TestCase):
    """A review stays on screen for many ticks; it is scanned for a triage only
    while one may still be due."""

    def _scans(self, *, auto, change):
        app, mon, _ = self._app(auto=auto)
        change(app, mon)
        _tick(app, 4)
        real, count = _cp._scan_items, [0]

        def scan(*args, **kwargs):
            count[0] += 1
            return real(*args, **kwargs)
        _cp._scan_items = scan
        try:
            _tick(app, 1)
        finally:
            _cp._scan_items = real
        return count[0]

    def test_a_review_that_needs_nothing_costs_nothing_extra(self):
        def handled(app, _mon):
            app._review_loop.mark_round_handled((1, _R1_AT))

        def triaged(_app, _mon):
            self.shown[0] = _review_text(label=_TRIAGE_LABEL)

        def outdated(_app, mon):
            self._agent_moves_on(mon)
        for change in (handled, triaged, outdated):
            with self.subTest(change.__name__):
                self.assertEqual(self._scans(auto=True, change=change),
                                 self._scans(auto=False, change=change))

    def test_a_cheap_current_review_costs_one_scan(self):
        def cheap(_app, _mon):
            self.shown[0] = _review_text(effort="low")
        self.assertEqual(self._scans(auto=True, change=cheap),
                         self._scans(auto=False, change=cheap) + 1)


class AutoTriageFreshnessTests(_TriageAppMixin, unittest.TestCase):
    """The review must read as current once more, right before the delivery."""

    def test_an_old_good_reading_is_not_enough(self):
        """The stored verdict survives failed reads, so it can be out of date."""
        app, mon, _ = self._app()
        mon.stamp_ok = False                       # every read fails from here on
        self.assertIs(app._shadow_read_recency.stale, False, "the old verdict")
        _tick(app, 6)
        self.assert_nothing_sent(mon)
        self.assertEqual(app._loop_hold_reason, _rl.HOLD_TRIAGE_NOT_CURRENT)
        self.assertEqual(self._status(app), _rl.LOOP_WAITING, "nothing to act on")
        mon.stamp_ok = True
        _tick(app, 2)
        self.assert_triaged_once(mon)

    def test_a_reading_without_a_real_time_is_not_enough(self):
        for stamp in ("", "nan", "inf"):
            with self.subTest(stamp):
                app, mon, _ = self._app()

                def lose_the_stamp(mon=mon, stamp=stamp):
                    mon.stamp = stamp
                mon.on_reading = lose_the_stamp
                _tick(app, 3)
                self.assert_nothing_sent(mon)
                self.assertEqual(app._loop_hold_reason,
                                 _rl.HOLD_TRIAGE_NOT_CURRENT)

    def test_output_noticed_by_the_reading_itself_stops_it(self):
        app, mon, _ = self._app()
        mon.on_reading = lambda: self._agent_moves_on(mon)
        _tick(app, 3)
        self.assert_nothing_sent(mon)
        self.assertEqual(self.reasons(), [_rl.HOLD_TRIAGE_NOT_CURRENT])

    def test_the_reading_leaves_the_stored_verdict_alone(self):
        app, mon, _ = self._app()
        app._update_shadow_freshness = _async_return(None)
        before = app._shadow_read_recency
        mon.on_reading = lambda: self._agent_moves_on(mon)
        _tick(app, 3)
        self.assertEqual(self.reasons(), [_rl.HOLD_TRIAGE_NOT_CURRENT])
        self.assertIs(app._shadow_read_recency, before)

    def test_a_disarm_during_the_reading_supersedes_the_delivery(self):
        """Also when the review went stale meanwhile: the disarm wins."""
        for stale_too in (False, True):
            with self.subTest(stale_too=stale_too):
                app, mon, _ = self._app()

                def disarm(app=app, mon=mon, stale_too=stale_too):
                    app._review_loop.disarm()
                    if stale_too:
                        self._agent_moves_on(mon)
                mon.on_reading = disarm
                _tick(app, 3)
                self.assert_nothing_sent(mon)
                self.assertEqual(self.reasons()[0],
                                 _rl.HOLD_DELIVERY_SUPERSEDED)
                self.assertIsNone(app._loop_hold_reason)

    def test_typing_during_the_reading_is_seen(self):
        """The reading can take seconds. It runs before the capture that must
        match the tick's, so a draft started meanwhile is never written into."""
        app, mon, _ = self._app()
        mon.on_reading = lambda: setattr(
            mon, "raw_tails", [_rlfx.CLAUDE_TYPED_RAW])
        _tick(app, 3)
        self.assert_nothing_sent(mon)
        self.assertEqual(self.reasons(), [_rl.HOLD_SHADOW_NOT_SETTLED])

    def test_nothing_slow_comes_between_the_last_capture_and_the_write(self):
        app, mon, _ = self._app()
        _tick(app, 3)
        self.assertEqual(mon.events[:mon.events.index("write") + 1],
                         ["reading", "capture", "identity", "mode", "write"])

    def test_a_recheck_makes_no_such_reading(self):
        app, mon, _ = self._app(pending_work=True)
        self._agent_moves_on(mon)
        _tick(app, 5)
        self.assertTrue(mon.sent[0][1].startswith("refetch and recheck"))
        self.assertEqual(mon.events[:mon.events.index("write") + 1],
                         ["capture", "identity", "mode", "write"])


class AutoTriageArmingTests(_TriageAppMixin, unittest.TestCase):
    """`L` reads the setting, and what is on screen then counts as seen."""

    def _unarmed(self, text=None, *, config=None, **kwargs):
        app, mon, snap = self._app(text, armed=False, **kwargs)
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        if config is not None:
            path = Path(root.name) / "aitasks" / "metadata"
            path.mkdir(parents=True)
            (path / "project_config.yaml").write_text(config, encoding="utf-8")
        app._project_root = Path(root.name)
        return app, mon, snap

    def _arm(self, app):
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.armed, app.spy_notify)

    def test_the_setting(self):
        for config, on in (
            (None, True), ("", True), ("tmux:\n", True), ("tmux: {}\n", True),
            ("tmux:\n  shadow_loop_auto_triage: true\n", True),
            ("tmux:\n  shadow_loop_auto_triage: false\n", False),
            ("tmux:\n  shadow_loop_auto_triage: maybe\n", True),
            ("tmux:\n  shadow_loop_auto_triage: 'false'\n", False),
            ('tmux:\n  shadow_loop_auto_triage: "False"\n', False),
            ("tmux:\n  shadow_loop_auto_triage: 'true'\n", True),
            ("tmux:\n  shadow_loop_auto_triage: 0\n", True),
            ("tmux: [not, a, map]\n", True),
        ):
            with self.subTest(config):
                app, _mon, _ = self._unarmed("no block", config=config)
                self._arm(app)
                self.assertIs(app._loop_auto_triage, on)

    def test_a_change_applies_at_the_next_arming(self):
        app, _mon, _ = self._unarmed(
            "no block", config="tmux:\n  shadow_loop_auto_triage: false\n")
        self._arm(app)
        self.assertFalse(app._loop_auto_triage)
        (app._project_root / "aitasks/metadata/project_config.yaml").write_text(
            "tmux: {}\n", encoding="utf-8")
        _tick(app, 1)
        self.assertFalse(app._loop_auto_triage)
        asyncio.run(app.action_toggle_review_loop())       # disarm
        self._arm(app)
        self.assertTrue(app._loop_auto_triage)

    def test_a_quoted_false_sends_nothing(self):
        for value, sent in (("'false'", 0), ("'true'", 1)):
            with self.subTest(value):
                app, mon, _ = self._unarmed(
                    "no block",
                    config=f"tmux:\n  shadow_loop_auto_triage: {value}\n")
                self._arm(app)
                self.shown[0] = _review_text()
                _tick(app, 4)
                self.assertEqual(_literal_writes(mon), sent, mon.sent)

    def test_switched_off_the_loop_is_the_plain_recheck_loop(self):
        def run(config):
            app, mon, snap = self._unarmed("no block", config=config)
            self._arm(app)
            at_arm = self.captures
            self.shown[0] = _review_text()
            _tick(app, 4)
            triaged = list(mon.sent)
            self._agent_works(app, mon, snap)
            _tick(app, 4)
            return app, mon, at_arm, triaged
        app, mon, at_arm, triaged = run(
            "tmux:\n  shadow_loop_auto_triage: false\n")
        self.assertEqual(at_arm, 0, "arming must not read the shadow's text")
        self.assertEqual(triaged, [])
        self.assertIsNone(app._loop_triage_since)
        self.assertEqual(app._review_loop._handled_rounds, set())
        self.assertNotIn("reading", mon.events)
        self.assertEqual(_literal_writes(mon), 1, mon.sent)
        self.assertTrue(mon.sent[0][1].startswith("refetch and recheck round 2"))
        # The control: the same loop with the setting on.
        app, mon, at_arm, triaged = run("tmux: {}\n")
        self.assertEqual(at_arm, 1)
        self.assertEqual(triaged, [("%5", ">ct", True), ("%5", "Enter", False)])
        self.assertTrue(mon.sent[2][1].startswith("refetch and recheck round 2"))

    def test_the_review_on_screen_when_arming_is_left_alone(self):
        app, mon, _ = self._unarmed()
        self._arm(app)
        self.assertIsNone(app._loop_triage_since)
        _tick(app, 5)
        self.assert_nothing_sent(mon)
        self.assertFalse(any(">ct" in m for m, _s in app.spy_notify),
                         "the toast promises nothing either")
        self.shown[0] = _review_text(2, _R2_AT)
        _tick(app, 4)
        self.assert_triaged_once(mon)

    def test_a_review_that_completes_during_a_slow_arming_is_new(self):
        for name, before in (("still printing", _review_text().replace(
                                  "===END-CONCERNS===\n", "")),
                             ("nothing there", "prose")):
            with self.subTest(name):
                app, mon, _ = self._unarmed(before)

                async def resolve(_command, _pid, _pane_id):
                    self.shown[0] = _review_text()
                    return "claude"
                app._resolve_shadow_agent_key = resolve
                self._arm(app)
                self.assertIsNone(app._loop_triage_since)
                _tick(app, 4)
                self.assert_triaged_once(mon)

    def test_after_an_unreadable_screen_only_a_later_review_is_new(self):
        import time as _time
        now = _time.time()
        clipped = _review_text().split("===AITASK-CONCERNS===\n")[1]
        no_header = _review_text().replace(f"Round: 1 @ {_R1_AT}\n", "")
        for name, screen in (("capture failed", None), ("clipped", clipped),
                             ("no identity", no_header)):
            with self.subTest(name):
                app, mon, _ = self._unarmed()
                self.shown[0] = screen
                self._arm(app)
                self.assertIsNotNone(app._loop_triage_since)
                self.shown[0] = _review_text(1, _iso(now - 3600))
                _tick(app, 4)
                self.assert_nothing_sent(mon)
                self.shown[0] = _review_text(2, _iso(now + 3600))
                _tick(app, 4)
                self.assert_triaged_once(mon)

    def test_arming_stops_when_the_loop_changed_during_the_capture(self):
        app, _mon, _ = self._unarmed()

        async def capture(*_args, **_kwargs):
            app._review_loop.arm(pending_work=False)       # someone else armed
            return _review_text()
        _stub_capture(self, capture)
        before = len(app.spy_notify)
        asyncio.run(app.action_toggle_review_loop())
        self.assertEqual(len(app.spy_notify), before)
        self.assertFalse(app._review_loop.round_handled((1, _R1_AT)))


class AutoTriagePickerTests(_TriageAppMixin, unittest.TestCase):
    """The user can take a review into their own hands at any moment."""

    def _modal(self, app, is_open):
        app._modal_open = lambda: is_open

    def test_a_confirmed_pick_settles_the_round(self):
        app, mon, _ = self._app()
        self._confirm_pick(app)
        _tick(app, 5)
        self.assert_nothing_sent(mon)
        self.shown[0] = _review_text(2, _R2_AT)
        _tick(app, 4)
        self.assert_triaged_once(mon)

    def test_a_cancelled_pick_settles_nothing(self):
        app, mon, _ = self._app()
        _modal, dismiss = self._pick(app)
        dismiss(None)
        _tick(app, 4)
        self.assert_triaged_once(mon)

    def test_the_picked_round_is_the_one_shown_not_the_newest(self):
        """A newer review can arrive while the picker is open."""
        app, mon, _ = self._app()
        modal, dismiss = self._pick(app)
        self.shown[0] = _review_text(2, _R2_AT)
        dismiss(_pick_result(forwarded=modal._concerns[:1]))
        _tick(app, 4)
        self.assert_triaged_once(mon)

    def test_an_open_dialog_pauses_the_loop(self):
        app, mon, _ = self._app()
        self._modal(app, True)
        _tick(app, 5)
        self.assert_nothing_sent(mon)
        self._modal(app, False)
        _tick(app, 1)
        self.assert_triaged_once(mon)

    def test_the_dialog_check_reads_the_real_screen(self):
        class WithScreen(mm.MiniMonitorApp):
            shown_screen = None
            screen = property(lambda self: self.shown_screen)
        app = WithScreen.__new__(WithScreen)
        self.assertFalse(app._modal_open())
        app.shown_screen = mm.ConcernPickerModal.__new__(mm.ConcernPickerModal)
        self.assertTrue(app._modal_open())
        self.assertFalse(mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)._modal_open())

    def test_a_pick_before_the_write_withdraws_it(self):
        for name, act in (("opened", lambda app: self._modal(app, True)),
                          ("confirmed", self._confirm_pick_mid_loop)):
            with self.subTest(name):
                app, mon, _ = self._app()
                mon.on_identity_query = lambda _m, a=act, p=app: a(p)
                _tick(app, 3)
                self.assert_nothing_sent(mon)
                self.assertEqual(self.reasons()[0], _rl.HOLD_TRIAGE_WITHDRAWN)
                self.assertTrue(app._review_loop.armed)

    def _confirm_pick_mid_loop(self, app):
        """What the dialog's callback does, from inside a running event loop."""
        app._concern_pick_round = (1, _R1_AT)
        app._concern_pick_task_id = None
        app._on_concerns_picked(_pick_result())

    def _during_the_drain(self, *acts):
        """Run ``acts`` in the pause between the typed text and its Enter."""
        fake, pending = mm._composer_drain, list(acts)

        async def drain(seconds):
            await fake(seconds)
            while pending:
                pending.pop(0)()
        mm._composer_drain = drain

    def test_a_pick_before_the_enter_withholds_it(self):
        for name in ("opened", "confirmed"):
            with self.subTest(name):
                app, mon, _ = self._app()
                self._during_the_drain(
                    (lambda: self._modal(app, True)) if name == "opened"
                    else (lambda: self._confirm_pick_mid_loop(app)))
                _tick(app, 4)
                self.assertEqual(mon.sent, [("%5", ">ct", True)])
                self.assertEqual(mon.composer_text, ">ct", "never erased")
                self.assertEqual(app._loop_hold_reason,
                                 _rl.HOLD_PRE_ENTER_TRIAGE_WITHDRAWN)
                self.assertEqual(self._status(app), _rl.LOOP_HOLDING)
                self.assertEqual(
                    app._loop_banner_text,
                    _rl.loop_hold_banner(_rl.HOLD_PRE_ENTER_TRIAGE_WITHDRAWN))
                self.assertTrue(any("left in the shadow composer" in m
                                    for m, _s in app.spy_notify))

    def test_a_pick_opened_and_cancelled_in_the_pause_changes_nothing(self):
        app, mon, _ = self._app()
        self._during_the_drain(lambda: self._modal(app, True),
                               lambda: self._modal(app, False))
        _tick(app, 3)
        self.assert_triaged_once(mon)

    def test_a_withdrawn_pick_never_hides_the_users_own_text(self):
        """Another verdict about the composer keeps its own reason."""
        app, mon, _ = self._app()

        def both():
            self._modal(app, True)
            mon.composer_text += " my words"
        self._during_the_drain(both)
        _tick(app, 3)
        self.assertEqual(_enters(mon), 0)
        self.assertEqual(app._loop_hold_reason, _rl.HOLD_PRE_ENTER_COMPOSER_CHANGED)

    def test_a_recheck_is_not_withdrawn_by_the_picker(self):
        app, mon, _ = self._app(pending_work=True)
        self._agent_moves_on(mon)
        self._during_the_drain(lambda: self._modal(app, True))
        _tick(app, 5)
        self.assertEqual(_enters(mon), 1, mon.sent)


class AutoTriageHoldTests(_TriageAppMixin, unittest.TestCase):
    """A triage may never be tried again, so its hold needs its own ending."""

    def _held(self):
        app, mon, snap = self._app()
        mon.pane_in_mode = "1"
        _tick(app, 3)
        self.assertEqual(app._loop_hold_reason, _rl.HOLD_SHADOW_IN_MODE)
        self.assertEqual(self._status(app), _rl.LOOP_HOLDING)
        return app, mon, snap

    def assert_waiting(self, app):
        self.assertIsNone(app._loop_hold_reason)
        self.assertEqual(app._loop_banner_text, "\u27f3 auto-recheck ARMED")
        self.assertEqual(self._status(app), _rl.LOOP_WAITING)

    def test_it_ends_when_the_round_is_settled(self):
        app, mon, _ = self._held()
        self._confirm_pick(app)
        _tick(app, 1)
        self.assert_waiting(app)
        self.assert_nothing_sent(mon)

    def test_it_ends_when_the_user_triaged_by_hand(self):
        app, _mon, _ = self._held()
        self.shown[0] = _review_text(label=_TRIAGE_LABEL)
        _tick(app, 1)
        self.assert_waiting(app)

    def test_it_ends_when_the_agent_moved_on(self):
        app, mon, _ = self._held()
        self._agent_moves_on(mon)
        _tick(app, 2)
        self.assert_waiting(app)

    def test_it_ends_when_another_review_is_shown(self):
        app, _mon, _ = self._held()
        self.shown[0] = _review_text(2, _R2_AT, effort="low")
        _tick(app, 1)
        self.assert_waiting(app)

    def test_it_ends_when_the_request_lands(self):
        app, mon, _ = self._held()
        mon.pane_in_mode = "0"
        _tick(app, 1)
        self.assert_triaged_once(mon)
        self.assertIsNone(app._loop_hold_reason)

    def test_an_unknown_reading_keeps_it(self):
        def no_text(_mon):
            self.shown[0] = None

        def not_observed(mon):
            mon.last_change = None
        for change in (no_text, not_observed):
            with self.subTest(change.__name__):
                app, mon, _ = self._held()
                change(mon)
                _tick(app, 3)
                self.assertEqual(app._loop_hold_reason, _rl.HOLD_SHADOW_IN_MODE)
                self.assertEqual(self._status(app), _rl.LOOP_HOLDING)

    def test_a_rechecks_hold_is_not_touched(self):
        app, mon, _ = self._app(pending_work=True)
        self._agent_moves_on(mon)
        mon.pane_in_mode = "1"
        _tick(app, 5)
        self.assertEqual(app._loop_hold_reason, _rl.HOLD_SHADOW_IN_MODE)
        self.assertIsNone(app._loop_hold_round)
        self._confirm_pick(app)
        _tick(app, 2)
        self.assertEqual(app._loop_hold_reason, _rl.HOLD_SHADOW_IN_MODE)

    def test_the_hold_follows_the_request_even_when_the_reason_repeats(self):
        app, _mon, _ = self._app()
        app._loop_hold(_rl.HOLD_SHADOW_IN_MODE)
        self.assertIsNone(app._loop_hold_round)
        app._loop_hold(_rl.HOLD_SHADOW_IN_MODE, triage_round=(1, _R1_AT))
        self.assertEqual(app._loop_hold_round, (1, _R1_AT))
        app._loop_hold(_rl.HOLD_SHADOW_IN_MODE)
        self.assertIsNone(app._loop_hold_round)

    def test_each_kind_of_request_is_recorded_once_per_reason(self):
        """A recheck held in copy mode, then the user has the shadow review
        again by hand, and the triage of that review is held the same way."""
        app, mon, _ = self._app(pending_work=True)
        self._agent_moves_on(mon)
        mon.pane_in_mode = "1"
        _tick(app, 5)

        def held():
            # The store lists the newest event first.
            return [(e["reason"], e["delivery"])
                    for e in reversed(self.recorded())]
        recheck = (_rl.HOLD_SHADOW_IN_MODE, _rl.DELIVERY_RECHECK)
        triage = (_rl.HOLD_SHADOW_IN_MODE, _rl.DELIVERY_TRIAGE)
        self.assertEqual(held(), [recheck])
        self.shown[0] = _review_text(2, "2026-08-11T14:19:41Z")
        mon.stamp = str(self.REVIEWED + 900)
        _tick(app, 6)
        self.assertEqual(app._loop_hold_round, (2, "2026-08-11T14:19:41Z"))
        self.assertEqual(held(), [recheck, triage])
        self.assertEqual(self._status(app), _rl.LOOP_HOLDING)
        self.assert_nothing_sent(mon)
        toasts = [m for m, _s in app.spy_notify if "loop holding" in m]
        self.assertEqual(len(toasts), 1, "the text on screen did not change")

    def test_text_left_in_the_composer_stays_reported(self):
        app, mon, _ = self._app()
        fake = mm._composer_drain

        async def drain(seconds):
            await fake(seconds)
            app._review_loop.mark_round_handled((1, _R1_AT))
        mm._composer_drain = drain
        _tick(app, 5)
        self.assertEqual(mon.composer_text, ">ct")
        self.assertTrue(app._review_loop.round_handled((1, _R1_AT)))
        self.assertEqual(app._loop_hold_reason,
                         _rl.HOLD_PRE_ENTER_TRIAGE_WITHDRAWN)
        mon.composer_text = ""                             # the user cleared it
        _tick(app, 1)
        self.assert_waiting(app)

    def test_arming_and_disarming_forget_it(self):
        app, _mon, _ = self._held()
        app._loop_auto_disarm(_rl.DISARM_SHADOW_GONE)
        self.assertIsNone(app._loop_hold_round)


class AutoTriageToastTests(_TriageAppMixin, unittest.TestCase):
    """The new-concerns hint says when waiting pays off."""

    def _hint(self, app, ticks=1):
        _tick(app, ticks)
        hints = [m for m, _s in app.spy_notify if "press 'c' to pick" in m]
        self.assertEqual(len(hints), 1, app.spy_notify)
        return hints[0]

    def test_a_due_triage_is_announced(self):
        app, _mon, _ = self._app()
        hint = self._hint(app)
        self.assertIn("Shadow raised 1 concern(s)", hint)
        self.assertIn(">ct", hint)

    def test_also_when_it_went_out_before_the_hint(self):
        app, mon, _ = self._app("prose")
        _tick(app, 3)                                      # the shadow is settled
        self.shown[0] = _review_text()
        hint = self._hint(app)
        self.assert_triaged_once(mon)
        self.assertIn(">ct", hint)

    def test_otherwise_it_is_not(self):
        def disarmed(app):
            app._review_loop.disarm()

        def settled(app):
            app._review_loop.mark_round_handled((1, _R1_AT))

        def off(app):
            app._loop_auto_triage = False
        for change in (disarmed, settled, off):
            with self.subTest(change.__name__):
                app, _mon, _ = self._app()
                change(app)
                self.assertNotIn(">ct", self._hint(app))

    def test_nor_when_the_shadow_recorded_no_real_read(self):
        for stamp in ("", "nan", "inf"):
            with self.subTest(stamp):
                app, mon, _ = self._app()
                mon.stamp = stamp
                self.assertNotIn(">ct", self._hint(app))

    def _new_review_on(self, app, *, skipped, change, text=None):
        """The shadow has settled on prose; ``change`` happens and a new review
        appears, on a tick that skips or makes the throttled comparison."""
        _tick(app, 3)
        self.assertEqual(app.spy_notify, [])
        change()
        self.shown[0] = _review_text() if text is None else text
        app._shadow_freshness_tick = 1 if skipped else 0
        return self._hint(app)

    def test_nor_after_the_reading_stopped_the_delivery(self):
        def read_fails(mon):
            mon.stamp_ok = False

        def malformed(mon):
            mon.stamp = "garbage"

        def newly_stale(mon):
            # After the read, not after the review: only the reading can tell.
            mon.last_change = self.REVIEWED + 1
        for change, word in ((read_fails, "freshness unknown"),
                             (malformed, "freshness unknown"),
                             (newly_stale, "STALE")):
            for skipped in (True, False):
                with self.subTest(change.__name__, skipped=skipped):
                    app, mon, _ = self._app("prose")
                    hint = self._new_review_on(
                        app, skipped=skipped, change=lambda: change(mon))
                    self.assertNotIn(">ct", hint)
                    self.assertIn(word, hint)
                    self.assert_nothing_sent(mon)
                    if skipped or change is not newly_stale:
                        self.assertIs(app._shadow_read_recency.stale, False,
                                      "the stored verdict is the old one")
                        self.assertEqual(app._loop_hold_reason,
                                         _rl.HOLD_TRIAGE_NOT_CURRENT)

    def test_a_review_that_answers_a_stale_verdict_is_announced_as_due(self):
        """The agent worked, the shadow read it again and reviews: the stored
        verdict still says stale on the tick that announces the review."""
        app, mon, _ = self._app("prose")
        self._agent_moves_on(mon)
        hint = self._new_review_on(
            app, skipped=True,
            change=lambda: setattr(mon, "stamp", str(self.REVIEWED + 900)),
            text=_review_text(2, "2026-08-11T14:19:41Z"))
        self.assertIs(app._shadow_read_recency.stale, True)
        self.assert_nothing_sent(mon)
        self.assertIn(">ct", hint)
        self.assertNotIn("STALE", hint)
        _tick(app, 1)
        self.assert_triaged_once(mon)

    def test_not_when_the_loop_is_disarmed_during_the_reading(self):
        app, mon, _ = self._app("prose")
        mon.pane_in_mode = "1"                      # held, so nothing is sent
        real = mon.get_pane_option

        async def get_pane_option(*args, **kwargs):
            answer = await real(*args, **kwargs)
            if app._review_loop.state != _rl.DELIVERING:
                app._review_loop.disarm()
            return answer

        def change():
            mon.get_pane_option = get_pane_option
        self.assertNotIn(
            ">ct", self._new_review_on(app, skipped=True, change=change))

    def test_a_triage_is_called_one(self):
        app, _mon, _ = self._app(_review_text(label=_TRIAGE_LABEL))
        hint = self._hint(app)
        self.assertIn("Shadow triaged 1 concern(s)", hint)
        self.assertNotIn(">ct", hint)


class LoopEventStoreIsolationTests(unittest.TestCase):
    """This module must never write to the user's real event store (t2001).

    Asserting that the real `~/.config/aitasks/review_loop_events/` is
    unchanged would race the user's live minimonitors, which write there. So
    these pin the mechanism instead: every write here lands in the module's
    private directory, and the per-test mixin hands the module redirect back
    rather than clearing it.
    """

    def test_the_module_store_is_redirected(self):
        rll = mm.review_loop_log
        self.assertIsNotNone(_MODULE_EVENTS_DIR)
        self.assertEqual(rll.log_dir(), _MODULE_EVENTS_DIR)
        self.assertEqual(rll.session_path().parent, _MODULE_EVENTS_DIR)
        self.assertNotEqual(
            rll.log_dir(), Path(os.path.expanduser(rll.DEFAULT_LOG_DIR)))

    def test_a_disarm_outside_the_mixin_lands_in_the_module_store(self):
        def count():
            events, _notes = mm.review_loop_log.read_events(
                _MODULE_EVENTS_DIR, limit=100000)
            return len(events)
        app, _mon, _snap_ = _loop_app(self)
        app._review_loop.arm(pending_work=True)
        before = count()
        app._loop_auto_disarm(_rl.DISARM_AGENT_GONE)
        self.assertEqual(count(), before + 1)

    def test_the_mixin_restores_the_module_redirect(self):
        env = mm.review_loop_log.LOG_DIR_ENV

        class _Probe(_LoopEventStoreMixin, unittest.TestCase):
            def runTest(self):
                pass

        probe = _Probe()
        probe.setUp()
        self.assertEqual(os.environ.get(env), str(probe.events_dir))
        probe.doCleanups()
        self.assertEqual(os.environ.get(env), str(_MODULE_EVENTS_DIR))


if __name__ == "__main__":
    unittest.main()
