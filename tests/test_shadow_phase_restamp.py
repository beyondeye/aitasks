"""Both monitor TUIs must re-stamp the advisory phase, not just minimonitor (t1420).

The pane-option channel was chosen over argv for exactly one reason: the value
stays *current* as the followed agent advances. That property is lost the moment
a spawning surface forgets to re-stamp — and the full monitor spawns shadows too
(`monitor_app.action_launch_shadow`). A minimonitor-only refresh would leave
every full-monitor shadow frozen at its launch value, which is precisely the argv
failure mode the design rejected.

Source greps are the cheap backstop; the behavioural assertions are what catch a
site that imports the helper and never reaches it.
"""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))

from monitor import monitor_core  # noqa: E402
import workflow_phase as wp  # noqa: E402


class FakeMonitor:
    """Duck-typed on ``tmux_run`` only — the contract monitor_core.py:2706-2708
    already documents for the shared shadow seam."""

    def __init__(self, rc: int = 0, raises: bool = False):
        self.calls: list[list[str]] = []
        self._rc = rc
        self._raises = raises

    def tmux_run(self, args, timeout=5.0):
        if self._raises:
            raise RuntimeError("tmux exploded")
        self.calls.append(list(args))
        return self._rc, ""


SIGNAL = wp.PhaseSignal(phase="IMPLEMENT", waiting="WAITING", source="ledger",
                        consulted=["ledger"], recording="on", detail="d")


def _branch_value(branch: str) -> str:
    """The value word of the guarded branch, un-quoted the way tmux's lexer
    does for the escapes ``tmux_quote`` emits (the live file proves tmux
    agrees: ``test_shadow_phase_stamp_guard_live.py``)."""
    head, _, quoted = branch.partition(' "')
    assert quoted.endswith('"'), branch
    out, it = [], iter(quoted[:-1])
    for ch in it:
        out.append(next(it) if ch == "\\" else ch)
    return "".join(out)


class RefreshHelperTest(unittest.TestCase):
    def test_writes_the_pane_option_guarded_by_the_binding(self):
        """t2449: the write runs only while the shadow still names the
        followed pane — a re-bound shadow never gets another agent's phase."""
        mon = FakeMonitor()
        self.assertTrue(
            monitor_core.refresh_shadow_phase_stamp(mon, "%9", "%1", SIGNAL))
        self.assertEqual(len(mon.calls), 1)
        args = mon.calls[0]
        self.assertEqual(args[:4], ["if-shell", "-F", "-t", "%9"])
        self.assertEqual(args[4], monitor_core.shadow_binding_condition("%1"))
        cond = args[4]
        self.assertTrue(cond.startswith("#{m/r:^("), cond)
        self.assertTrue(cond.endswith(
            f"$,#{{{monitor_core.SHADOW_TARGET_OPTION}}}}}"), cond)
        self.assertIn(")*%1(", cond)
        self.assertNotIn(",", cond[len("#{m/r:"):cond.rindex(",#{")],
                         "a comma would split the m/r arguments")
        branch = args[5]
        self.assertTrue(branch.startswith(
            f"set-option -p -t %9 {monitor_core.SHADOW_PHASE_OPTION} "), branch)
        # The value must be the wire format, round-trippable by the reader.
        self.assertEqual(wp.parse_signal(_branch_value(branch)), SIGNAL)

    def test_async_sibling_builds_the_same_guarded_argv(self):
        import asyncio

        class AsyncMon:
            calls: list = []

            async def tmux_run_async(self, args, timeout=5.0):
                self.calls.append(list(args))
                return 0, ""

        sync_mon, async_mon = FakeMonitor(), AsyncMon()
        monitor_core.refresh_shadow_phase_stamp(sync_mon, "%9", "%1", SIGNAL)
        self.assertTrue(asyncio.run(monitor_core.refresh_shadow_phase_stamp_async(
            async_mon, "%9", "%1", SIGNAL)))
        self.assertEqual(async_mon.calls, sync_mon.calls)
        self.assertFalse(asyncio.run(monitor_core.refresh_shadow_phase_stamp_async(
            AsyncMon(), "%9", "", SIGNAL)), "no followed pane means no write")

    def test_value_quoting_survives_lexer_specials(self):
        line = """a ' " $HOME \\ ; # #{pane_id} ~/x ü"""
        args = monitor_core._shadow_phase_stamp_args("%9", "%1", line)
        self.assertEqual(_branch_value(args[5]), line)

    def test_best_effort_never_raises(self):
        """Unlike the @aitask_shadow_target stamp, which kills the pane on
        failure, an advisory hint must never disturb anything."""
        self.assertFalse(
            monitor_core.refresh_shadow_phase_stamp(FakeMonitor(rc=1), "%9", "%1", SIGNAL))
        self.assertFalse(
            monitor_core.refresh_shadow_phase_stamp(
                FakeMonitor(raises=True), "%9", "%1", SIGNAL))
        self.assertFalse(monitor_core.refresh_shadow_phase_stamp(
            FakeMonitor(), "", "%1", SIGNAL))
        self.assertFalse(monitor_core.refresh_shadow_phase_stamp(
            FakeMonitor(), "%9", "%1", None))
        mon = FakeMonitor()
        for followed in ("", " %1", "%1 ", "1", "%x", "%1.*", None):
            with self.subTest(followed=followed):
                self.assertFalse(
                    monitor_core.refresh_shadow_phase_stamp(mon, "%9", followed, SIGNAL))
        self.assertEqual(mon.calls, [],
                         "a followed id that is not exactly a pane id means no write")


class SpawnTimeStampTest(unittest.TestCase):
    """The stamp must land INSIDE spawn_shadow, before it returns.

    The per-tick re-stamp is not sufficient on its own: a user can launch a
    shadow and have it read `--phase` before the next UI tick, and it would then
    miss the very checkpoint they spawned it for. So this asserts ordering, not
    just occurrence — the set-option must precede `schedule_refresh`, which is
    the point control returns to the app.
    """

    def _run_spawn(self, phase_signal):
        """Drive the REAL spawn_shadow, stubbing only what leaves the process.

        `launch_split_pane` is the seam that actually creates the pane (it does not
        go through `tmux_run`), so it is patched to report success; everything
        else — placement, the duplicate guard, both stamps, the cleanup hook —
        runs for real and lands in `events` in execution order.
        """
        events: list[str] = []

        class Mon:
            def tmux_run(self, args, timeout=5.0):
                if args[0] == "set-option":
                    events.append(f"set-option:{args[4]}")
                    return 0, ""
                if args[0] == "if-shell":
                    # The guarded phase stamp (t2449): record the option its
                    # branch writes, and that the guard names the followed pane.
                    events.append(f"set-option:{args[5].split()[4]}")
                    events.append(f"guard:{args[4]}")
                    return 0, ""
                if args[0] == "list-panes":
                    return 0, ""
                if args[0] == "display-message":
                    return 0, "%77"
                return 0, ""

        orig = {
            "launch_split_pane": monitor_core.launch_split_pane,
            "attach_companion_cleanup_hook": monitor_core.attach_companion_cleanup_hook,
        }
        monitor_core.launch_split_pane = lambda cmd, cfg: ("%77", 4242, None)
        monitor_core.attach_companion_cleanup_hook = lambda *a, **k: "ok"
        try:
            return self._invoke(Mon(), events, phase_signal)
        finally:
            for name, fn in orig.items():
                setattr(monitor_core, name, fn)

    def _invoke(self, mon, events, phase_signal):
        monitor_core.spawn_shadow(
            mon,
            full_cmd="echo hi",
            followed_pane="%1",
            followed_window="agent-pick-1",
            session="s",
            task_id="1",
            target_root=Path("."),
            companion_pane=None,
            select_window=False,
            notify=lambda *a, **k: None,
            schedule_refresh=lambda: events.append("schedule_refresh"),
            phase_signal=phase_signal,
        )
        return events

    def test_phase_is_stamped_before_control_returns(self):
        events = self._run_spawn(SIGNAL)
        stamp = f"set-option:{monitor_core.SHADOW_PHASE_OPTION}"
        self.assertIn(stamp, events,
                      "spawn_shadow did not stamp the phase at spawn — a shadow "
                      "reading --phase before the first tick would miss it")
        self.assertIn("schedule_refresh", events)
        self.assertLess(events.index(stamp), events.index("schedule_refresh"),
                        "the phase stamp must precede schedule_refresh")

    def test_spawn_stamp_is_guarded_on_the_followed_pane(self):
        events = self._run_spawn(SIGNAL)
        self.assertIn(
            f"guard:{monitor_core.shadow_binding_condition('%1')}", events)

    def test_target_is_stamped_before_the_phase(self):
        """Ordering within the spawn: the binding that makes the pane a shadow
        at all must be written first — the phase is only meaningful once the
        pane is classified."""
        events = self._run_spawn(SIGNAL)
        self.assertLess(
            events.index(f"set-option:{monitor_core.SHADOW_TARGET_OPTION}"),
            events.index(f"set-option:{monitor_core.SHADOW_PHASE_OPTION}"))

    def test_absent_signal_spawns_normally(self):
        """No resolvable phase must not cost the user a shadow."""
        events = self._run_spawn(None)
        self.assertNotIn(f"set-option:{monitor_core.SHADOW_PHASE_OPTION}", events)
        self.assertIn("schedule_refresh", events)

    def test_both_launch_surfaces_pass_a_signal(self):
        """Structural: each app's `_spawn_shadow` forwards `phase_signal=`.
        Without this, only the app I happened to edit would stamp at spawn."""
        for filename in ("monitor_app.py", "minimonitor_app.py"):
            src = (SCRIPTS / "monitor" / filename).read_text(encoding="utf-8")
            self.assertIn("phase_signal=self._phase_signal_for_pane", src,
                          f"{filename} does not pass a spawn-time phase signal")


class BothAppsWireItTest(unittest.TestCase):
    """Structural: the helper is *reached* from each app's per-tick shadow path."""

    # The per-tick function that actually writes the stamp. Since t1598 the
    # monitor's write moved OUT of `_format_agent_card_text`: that renderer is
    # synchronous, so the stamp's tmux round-trip was a blocking call on the
    # render path, once per shadowed card per tick. It now queues
    # `(pane_id, signal)` and `_refresh_data` flushes the queue after the
    # rebuild — same best-effort semantics, no tmux on the renderer.
    APPS = {
        "monitor_app.py": "_refresh_data",
        "minimonitor_app.py": "_restamp_shadow_phase",
    }

    #: Either sibling satisfies the wiring — minimonitor and the monitor's flush
    #: both await the async one; the sync name is still used by non-refresh
    #: callers.
    _HELPERS = {"refresh_shadow_phase_stamp", "refresh_shadow_phase_stamp_async"}

    def _calls_within(self, path: Path, func_name: str) -> bool:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.name == func_name:
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) \
                            and sub.func.id in self._HELPERS:
                        return True
        return False

    def test_each_app_calls_the_helper(self):
        for filename, func in self.APPS.items():
            path = SCRIPTS / "monitor" / filename
            self.assertTrue(self._calls_within(path, func),
                            f"{filename}:{func} does not call "
                            f"refresh_shadow_phase_stamp[_async]")

    def test_the_monitor_renderer_still_feeds_the_flush(self):
        """The flush is only as good as what the renderer queues (t1598).

        `_refresh_data` calling the helper is not enough on its own: if
        `_format_agent_card_text` stopped appending, the flush would iterate an
        empty list every tick and the stamp would silently freeze — exactly the
        failure `test_minimonitor_restamp_is_reached_per_tick` guards against on
        the other app.
        """
        src = (SCRIPTS / "monitor" / "monitor_app.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        queued = False
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.name == "_format_agent_card_text":
                queued = "_pending_shadow_stamps" in ast.dump(node)
        self.assertTrue(
            queued,
            "monitor_app._format_agent_card_text no longer queues a shadow "
            "phase stamp — the per-tick flush has nothing to write",
        )

    def test_minimonitor_restamp_is_reached_per_tick(self):
        """The helper existing is not enough — `_restamp_shadow_phase` must be
        invoked from the shadow path that runs every refresh, or the stamp is
        written once at spawn and never again."""
        src = (SCRIPTS / "monitor" / "minimonitor_app.py").read_text(encoding="utf-8")
        # Called somewhere other than its own definition.
        self.assertGreaterEqual(src.count("_restamp_shadow_phase"), 2, src.count)

    def test_detector_would_notice_removal(self):
        """Positive control: the AST walk must return False for a function that
        genuinely does not call the helper, else both assertions are vacuous."""
        path = SCRIPTS / "monitor" / "monitor_app.py"
        self.assertFalse(self._calls_within(path, "_format_other_card_text"))


if __name__ == "__main__":
    unittest.main()
