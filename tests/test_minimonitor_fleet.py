"""`ait minimonitor --despawn-all / --respawn-all` (lib/minimonitor_fleet.py).

Pins the classification (what is a companion, and what must never be touched),
the restart sequence (marker cleared BEFORE the respawn; RESTARTED only on a new
live marker) and the fill-in (agent pane choice, delegated to
`maybe_spawn_minimonitor` detached). The tmux gateway is faked wholesale.

Run: python3 tests/test_minimonitor_fleet.py
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import minimonitor_fleet as fleet  # noqa: E402

LIVE = f"minimonitor:{os.getpid()}"
LIVE_MONITOR = f"monitor:{os.getpid()}"


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", ""])
    proc.wait()
    return proc.pid


STALE = f"minimonitor:{_dead_pid()}"
CMD = "ait minimonitor"


def row(pane, window, name, *, session="proj", marker="", frozen="", dead="0",
        sitrep="", shadow="", scratch="", start="claude"):
    """One list-panes line, rendered from the module's own field order."""
    values = {
        "#{pane_id}": pane, "#{session_name}": session,
        "#{window_id}": window, "#{window_index}": window.lstrip("@"),
        "#{window_name}": name, "#{@aitask_monitor_kind}": marker,
        "#{@aitask_frozen}": frozen, "#{pane_dead}": dead,
        "#{@aitask_sitrep_root}": sitrep, "#{@aitask_shadow_target}": shadow,
        "#{@aitask_scratchpad_target}": scratch, "#{pane_start_command}": start,
    }
    assert set(values) == set(fleet._FIELDS), "fixture out of step with _FIELDS"
    return "\t".join(values[f] for f in fleet._FIELDS)


FLEET = "\n".join([
    # w1: live agent + companion + shadow
    row("%1", "@1", "agent-a"),
    row("%2", "@1", "agent-a", marker=LIVE, start=CMD),
    row("%3", "@1", "agent-a", shadow="%1", start="codex"),
    # w2: frozen stand-in (not the first pane) and no companion
    row("%4", "@2", "agent-b", start="bash"),
    row("%5", "@2", "agent-b", frozen="abc", start="python viewer"),
    # w3: a full monitor
    row("%6", "@3", "monitor", marker=LIVE_MONITOR, start="ait monitor"),
    # w4: minimonitor started by hand in a shell pane
    row("%7", "@4", "agent-c"),
    row("%8", "@4", "agent-c", marker=LIVE, start="bash"),
    # w5: only a shadow and a stale-marked leftover: no agent
    row("%9", "@5", "agent-d", shadow="%1"),
    row("%10", "@5", "agent-d", marker=STALE, start="bash"),
    # w6: frozen pane that ALSO carries a stale helper target and old marker
    row("%11", "@6", "agent-e", frozen="def", shadow="%1", marker=STALE),
    # w7: session with no project
    row("%12", "@7", "agent-f", session="other"),
    # w8: a TUI window with a companion; w9: a plain window without one
    row("%13", "@8", "git", start="lazygit"),
    row("%14", "@8", "git", marker=LIVE, start=CMD),
    row("%15", "@9", "shell", start="bash"),
])


class Classify(unittest.TestCase):
    def setUp(self):
        self.kinds = {p.pane_id: p.kind for p in fleet.parse_panes(FLEET)}

    def test_roles(self):
        self.assertEqual(self.kinds, {
            "%1": fleet.AGENT, "%2": fleet.COMPANION, "%3": fleet.HELPER,
            "%4": fleet.AGENT, "%5": fleet.AGENT, "%6": fleet.MONITOR,
            "%7": fleet.AGENT, "%8": fleet.BY_HAND, "%9": fleet.HELPER,
            "%10": fleet.IGNORED, "%11": fleet.AGENT, "%12": fleet.AGENT,
            "%13": fleet.AGENT, "%14": fleet.COMPANION, "%15": fleet.AGENT,
        })

    def test_booting_and_dead_companion_are_companions(self):
        for marker, dead in (("", "0"), (STALE, "0"), ("", "1")):
            self.assertEqual(
                fleet.classify(marker, "", dead, ["", ""], CMD), fleet.COMPANION)

    def test_unreadable_marker_is_never_a_companion(self):
        self.assertEqual(
            fleet.classify("garbage:1", "", "0", ["", ""], "bash"), fleet.MONITOR)

    def test_malformed_lines_dropped(self):
        self.assertEqual(fleet.parse_panes("nonsense\n%1\tonly\n"), [])

    def test_missing_windows_pick_frozen_agent(self):
        missing = fleet.windows_missing_companion(fleet.parse_panes(FLEET))
        self.assertEqual([(a.pane_id, fh) for a, fh in missing],
                         [("%5", False), ("%11", False), ("%12", False)])

    def test_sitrep_window_asks_for_full_height(self):
        panes = fleet.parse_panes(row("%1", "@1", "agent-sitrep", sitrep="/r"))
        self.assertEqual([fh for _a, fh in fleet.windows_missing_companion(panes)],
                         [True])


class _FakeTmux:
    def __init__(self, *, new_marker=f"minimonitor:{os.getppid()}",
                 respawn_rc=0, kill_rc=0):
        self.ran: list[list[str]] = []
        self.markers: dict[str, str] = {}
        self._new_marker = new_marker
        self._respawn_rc = respawn_rc
        self._kill_rc = kill_rc

    def run(self, args, timeout=5.0):
        self.ran.append(list(args))
        verb = args[0]
        if verb == "list-panes":
            return 0, FLEET
        if verb == "respawn-pane":
            if self._respawn_rc == 0:
                self.markers[args[-1]] = self._new_marker
            return self._respawn_rc, ""
        if verb == "kill-pane":
            return self._kill_rc, ""
        if verb == "display-message":
            return 0, self.markers.get(args[args.index("-t") + 1], "")
        return 0, ""

    def verbs(self):
        return [a[0] for a in self.ran]


class Verbs(unittest.TestCase):
    def setUp(self):
        self.tmux = _FakeTmux()
        self.spawn = unittest.mock.Mock(return_value="%99")
        sessions = [SimpleNamespace(session="proj", project_root=Path("/p"))]
        for target, value in (
            ("_TMUX", self.tmux), ("maybe_spawn_minimonitor", self.spawn),
            ("discover_aitasks_sessions", lambda: sessions),
        ):
            patcher = unittest.mock.patch.object(fleet.alu, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.panes = fleet.parse_panes(FLEET)

    def patch_kill(self):
        """Mock os.kill — AFTER setUp parsed the fleet: liveness uses it too."""
        patcher = unittest.mock.patch.object(fleet.os, "kill")
        self.kill = patcher.start()
        self.addCleanup(patcher.stop)

    def respawn(self, **kw):
        opts = {"dry_run": False, "existing_only": False, "stagger": 0, "wait": 0}
        opts.update(kw)
        return fleet.respawn_all(self.panes, **opts)

    def test_despawn_stops_every_minimonitor(self):
        self.patch_kill()
        lines, status = fleet.despawn_all(self.panes, dry_run=False)
        kills = [a for a in self.tmux.ran if a[0] == "kill-pane"]
        self.assertEqual(kills, [["kill-pane", "-t", "%2"], ["kill-pane", "-t", "%14"]])
        self.kill.assert_called_once_with(os.getpid(), signal.SIGTERM)
        self.assertIn("DESPAWNED:%8|proj:agent-c|process_only", lines)
        self.assertIn("DESPAWNED:%14|proj:git", lines)
        self.assertEqual(lines[-1], "SUMMARY:despawned=3 skipped=0")
        self.assertEqual(status, 0)

    def test_despawn_reports_a_failed_kill(self):
        self.patch_kill()
        self.tmux._kill_rc = 1
        lines, _ = fleet.despawn_all(self.panes, dry_run=False)
        self.kill.side_effect = ProcessLookupError
        self.assertIn("SKIPPED:%2|proj:agent-a|kill_failed", lines[:1])
        lines, _ = fleet.despawn_all(self.panes, dry_run=False)
        self.assertEqual(lines[-1], "SUMMARY:despawned=0 skipped=3")

    def test_dry_runs_change_nothing(self):
        with unittest.mock.patch.object(fleet.os, "kill") as kill:
            fleet.despawn_all(self.panes, dry_run=True)
        kill.assert_not_called()
        lines, status = self.respawn(dry_run=True)
        self.assertEqual(self.tmux.ran, [])
        self.spawn.assert_not_called()
        self.assertFalse([ln for ln in lines if "git" in ln or "shell" in ln])
        self.assertIn("WOULD_RESTART:%2|proj:agent-a", lines)
        self.assertIn("WOULD_SPAWN:%5|proj:agent-b", lines)
        self.assertEqual(status, 0)

    def test_restart_clears_marker_before_respawn(self):
        lines, status = self.respawn(existing_only=True)
        self.assertEqual(self.tmux.ran[:2], [
            ["set-option", "-pu", "-t", "%2", "@aitask_monitor_kind"],
            ["respawn-pane", "-k", "-t", "%2"],
        ])
        self.assertEqual([a[-1] for a in self.tmux.ran if a[0] == "respawn-pane"],
                         ["%2"])          # not %8 (by hand), not %14 (git TUI)
        self.assertIn("RESTARTED:%2|proj:agent-a", lines)
        self.assertEqual(status, 0)
        self.spawn.assert_not_called()

    def test_restart_without_a_new_marker_is_unverified(self):
        for marker in ("", LIVE, STALE):       # none / the old one / a dead one
            with self.subTest(marker=marker):
                self.tmux._new_marker = marker
                lines, status = self.respawn(existing_only=True)
                self.assertIn("UNVERIFIED:%2|proj:agent-a", lines)
                self.assertEqual(status, 1)

    def test_failed_respawn_is_skipped_not_awaited(self):
        self.tmux._respawn_rc = 1
        lines, status = self.respawn(existing_only=True)
        self.assertIn("SKIPPED:%2|proj:agent-a|respawn_failed", lines)
        self.assertEqual(status, 0)

    def test_fill_in_delegates_detached_per_agent_pane(self):
        lines, _ = self.respawn()
        calls = [(c.args, c.kwargs) for c in self.spawn.call_args_list]
        self.assertEqual(calls, [
            (("proj", name), dict(window_index=idx, project_root=Path("/p"),
                                  agent_pane=pane, full_height=False,
                                  detached=True))
            for name, idx, pane in (("agent-b", "2", "%5"), ("agent-e", "6", "%11"))
        ])
        self.assertIn("SPAWNED:%99|proj:agent-b", lines)
        self.assertIn("SKIPPED:%12|other:agent-f|no_project", lines)
        self.assertTrue(lines[-1].startswith("SUMMARY:restarted=1 unverified=0 spawned=2"))

    def test_refused_spawn_prints_nothing(self):
        self.spawn.return_value = None
        lines, _ = self.respawn()
        self.assertFalse([ln for ln in lines if ln.startswith("SPAWNED:")])

    def test_cli_usage_errors(self):
        for argv in ([], ["--bogus"], ["--despawn-all", "--existing-only"],
                     ["--respawn-all", "--stagger", "x"],
                     ["--respawn-all", "--wait"]):
            with self.subTest(argv=argv):
                with unittest.mock.patch("sys.stderr"), unittest.mock.patch("sys.stdout"):
                    self.assertEqual(fleet.main(argv), 2)
        self.assertEqual(self.tmux.ran, [])


if __name__ == "__main__":
    unittest.main()
