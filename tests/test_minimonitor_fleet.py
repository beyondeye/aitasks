"""`ait minimonitor --despawn-all / --respawn-all` (lib/minimonitor_fleet.py).

Pins the classification (what is a companion, and what must never be touched),
the agent rule's use (t2489 + merged t2490: no companion without a verified
agent, never wedged mid-row, every refusal reported), the restart sequence
(window re-checked, marker cleared BEFORE the respawn; RESTARTED only on a new
live marker), and the hand-started minimonitor's guarded shell close.

The tmux server and the process table are both faked: `FakeServer` keeps a
pane table, answers the module's exact formats, and EVALUATES the guarded
``if-shell -F`` condition against its table at dispatch (so a sibling removed
in the seam really makes the guard refuse); `Procs` models shells, their jobs
and process groups.

Run: python3 tests/test_minimonitor_fleet.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import agent_keys  # noqa: E402
import agent_pane_rule as rule  # noqa: E402
import minimonitor_fleet as fleet  # noqa: E402
from agent_sessions import ShellJobs  # noqa: E402
from helper_panes import READBACK_FORMAT  # noqa: E402

#: Real live pids: `classify` checks marker liveness with a real signal 0.
MON1 = os.getpid()
MON2 = os.getppid()
LIVE = f"minimonitor:{MON1}"
LIVE2 = f"minimonitor:{MON2}"
LIVE_MONITOR = f"monitor:{MON1}"


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", ""])
    proc.wait()
    return proc.pid


STALE = f"minimonitor:{_dead_pid()}"
CMD = "ait minimonitor"
TTY = 34817
SERVER = "777"
_LIVE_LIST_FMT = f"#{{pane_id}}\t{fleet.LIVE_LOOP}\t#{{pid}}"


class Procs:
    """Fake process facts: shells (with jobs), non-shell agent processes, and
    the hand-started minimonitors' liveness."""

    def __init__(self):
        self.shells: dict[int, ShellJobs | None] = {}
        self.keys: dict[int, str] = {}
        self.alive: set[int] = set()
        self.stuck: set[int] = set()          # SIGTERM does not stop these
        self.unsignallable: set[int] = set()
        self.parent: dict[int, int] = {}

    def idle_shell(self, pid):
        self.shells[pid] = ShellJobs(pid, TTY, pid, ())

    def shell_with_monitor(self, pid, mon, *, group="own", extra=()):
        """``group``: own (fg, own pgrp) / bg (own pgrp, shell holds tty) /
        shared (job control off: the shell's pgrp)."""
        pgrp = {"own": mon, "bg": mon, "shared": pid}[group]
        tpgid = mon if group == "own" else pid
        kids = ((mon, pgrp, TTY), *((e, e, TTY) for e in extra))
        self.shells[pid] = ShellJobs(pid, TTY, tpgid, kids)
        self.alive.add(mon)
        self.parent[mon] = pid

    def terminate(self, pid):
        if pid in self.unsignallable:
            return False
        if pid not in self.stuck:
            self.alive.discard(pid)
            shell = self.parent.get(pid)
            jobs = self.shells.get(shell)
            if jobs is not None:
                left = tuple(c for c in jobs.children if c[0] != pid)
                self.shells[shell] = ShellJobs(jobs.pgrp, jobs.tty,
                                               jobs.pgrp, left)
        return True

    def shell_process(self, pid):
        if pid in self.shells:
            return True
        return False if pid in self.keys else None

    def key(self, cmd, pid, _pane):
        return agent_keys.agent_key_from_command(cmd) or self.keys.get(pid, "")


class FakeServer:
    def __init__(self):
        self.panes: list[dict] = []
        self.ran: list[list[str]] = []
        self.new_marker = f"minimonitor:{MON2}"
        self.respawn_rc = 0
        self.kill_rc = 0
        self.loop_reverse = False             # P: loop order != listing order
        self.on_if_shell = None

    def add(self, pane, window, name, *, session="proj", marker="", frozen="",
            dead="0", sitrep="", shadow="", scratch="", start="claude",
            pid="", cmd="", floating="0"):
        self.panes.append(dict(
            pane=pane, window=window, name=name, session=session, marker=marker,
            frozen=frozen, dead=dead, sitrep=sitrep, shadow=shadow,
            scratch=scratch, start=start, pid=str(pid), cmd=cmd or start,
            floating=floating))

    def get(self, pane):
        return next((p for p in self.panes if p["pane"] == pane), None)

    def render(self, p):
        values = {
            "#{pane_id}": p["pane"], "#{session_name}": p["session"],
            "#{window_id}": p["window"], "#{window_index}": p["window"].lstrip("@"),
            "#{window_name}": p["name"], "#{@aitask_monitor_kind}": p["marker"],
            "#{@aitask_frozen}": p["frozen"], "#{pane_dead}": p["dead"],
            "#{@aitask_sitrep_root}": p["sitrep"], "#{pane_pid}": p["pid"],
            "#{pane_floating_flag}": p["floating"],
            "#{@aitask_shadow_target}": p["shadow"],
            "#{@aitask_scratchpad_target}": p["scratch"],
            "#{pane_current_command}": p["cmd"],
            "#{pane_start_command}": p["start"],
        }
        assert set(values) == set(fleet._FIELDS), "fixture out of step with _FIELDS"
        return "\t".join(values[f] for f in fleet._FIELDS)

    def window_of(self, pane):
        p = self.get(pane)
        return [q for q in self.panes if p and q["window"] == p["window"]]

    def live_loop(self, pane):
        live = [q["pane"] for q in self.window_of(pane) if q["dead"] != "1"]
        if self.loop_reverse:
            live.reverse()
        return "".join(f"{x}/" for x in live)

    def _token(self, p, token):
        if token == fleet.LIVE_LOOP:
            return self.live_loop(p["pane"])
        return {"#{@aitask_frozen}": p["frozen"], "#{pane_dead}": p["dead"],
                "#{pane_pid}": p["pid"], "#{pane_current_command}": p["cmd"],
                "#{pid}": SERVER, "#{window_id}": p["window"],
                "#{pane_start_command}": p["start"],
                "#{@aitask_shadow_target}": p["shadow"],
                "#{@aitask_scratchpad_target}": p["scratch"]}[token]

    _HALF = re.compile(r"#\{==:(" + re.escape(fleet.LIVE_LOOP)
                       + r"|#\{[^{}]*\}),([^{}]*)\}")

    def evaluate(self, pane, cond):
        p = self.get(pane)
        halves = self._HALF.findall(cond)
        return (p is not None and len(halves) >= 3
                and all(self._token(p, lhs) == rhs for lhs, rhs in halves))

    def run(self, args, timeout=5.0):
        self.ran.append(list(args))
        verb = args[0]
        if verb == "list-panes":
            fmt = args[args.index("-F") + 1]
            assert fmt == fleet._FORMAT, fmt
            rows = self.panes if "-a" in args else self.window_of(
                args[args.index("-t") + 1])
            if not rows:
                return 1, ""
            return 0, "\n".join(self.render(p) for p in rows)
        target = args[args.index("-t") + 1] if "-t" in args else ""
        p = self.get(target)
        if verb == "display-message":
            fmt = args[-1]
            if fmt == "#{@aitask_monitor_kind}":
                return 0, p["marker"] if p else ""
            if fmt == rule.PANE_FACTS_FORMAT:
                if not p:
                    return 0, "\t\t\t\t\t"
                return 0, "\t".join([p["pane"], p["pid"], p["frozen"], p["dead"],
                                     p["floating"], p["cmd"]])
            if fmt == _LIVE_LIST_FMT:
                if not p:
                    return 0, f"\t\t{SERVER}"
                return 0, f"{target}\t{self.live_loop(target)}\t{SERVER}"
            if fmt == READBACK_FORMAT:
                return 0, f"{target if p else ''}\t{SERVER}"
            if fmt == f"#{{pane_id}}\t#{{{fleet.RESTART_TOKEN_OPTION}}}\t#{{pane_pid}}":
                if not p:
                    return 0, "\t\t"
                return 0, f"{target}\t{p.get('token', '')}\t{p['pid']}"
            raise AssertionError(f"unexpected format {fmt!r}")
        if verb == "if-shell":
            if self.on_if_shell:
                self.on_if_shell(target)
            if self.evaluate(target, args[4]):
                restart = re.fullmatch(
                    rf"set-option -p -t {target} @aitask_fleet_restart (\S+) ; "
                    rf"set-option -pu -t {target} @aitask_monitor_kind ; "
                    rf"respawn-pane -k -t {target}", args[5])
                if args[5] == f"kill-pane -t {target}":
                    self.panes.remove(self.get(target))
                elif restart:
                    p = self.get(target)
                    p["token"] = restart.group(1)
                    p["marker"] = ""
                    if self.respawn_rc == 0:
                        p["marker"] = self.new_marker
                        p["pid"] = str(int(p["pid"] or 0) + 1000)
                        p["dead"] = "0"
                else:
                    raise AssertionError(f"unexpected if-shell command {args[5]!r}")
            return 0, ""
        if verb == "kill-pane":
            if self.kill_rc == 0 and p:
                self.panes.remove(p)
            return self.kill_rc, ""
        if verb == "respawn-pane":
            if self.respawn_rc == 0 and p:
                p["marker"] = self.new_marker
            return self.respawn_rc, ""
        if verb == "set-option":
            if p and "-pu" in args:
                p["token" if args[-1] == fleet.RESTART_TOKEN_OPTION else "marker"] = ""
            return 0, ""
        raise AssertionError(f"unexpected tmux call {args!r}")

    def verbs(self):
        return [a[0] for a in self.ran]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmux = FakeServer()
        self.procs = Procs()
        self.spawn = unittest.mock.Mock(return_value="%99")
        self.occupancy = (False, 1)
        sessions = [SimpleNamespace(session="proj", project_root=Path("/p"))]
        patches = [
            (fleet.alu, "_TMUX", self.tmux),
            (fleet.alu, "maybe_spawn_minimonitor", self.spawn),
            (fleet.alu, "discover_aitasks_sessions", lambda: sessions),
            (fleet.alu, "companion_window_occupancy", lambda pane: self.occupancy),
            (rule, "_shell_process", self.procs.shell_process),
            (rule, "_shell_jobs", lambda pid: self.procs.shells.get(pid)),
            (rule, "_agent_key_from_pane", self.procs.key),
            (fleet, "_shell_jobs", lambda pid: self.procs.shells.get(pid)),
            (fleet, "_terminate", self.procs.terminate),
            (fleet, "_pid_exists", lambda pid: pid in self.procs.alive),
            (fleet, "_STOP_WAIT", 0.3),
            (fleet, "_STOP_STEP", 0.0),
        ]
        for obj, name, value in patches:
            patcher = unittest.mock.patch.object(obj, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def panes(self):
        return fleet.parse_panes("\n".join(self.tmux.render(p)
                                           for p in self.tmux.panes))

    def respawn(self, **kw):
        opts = {"dry_run": False, "existing_only": False, "stagger": 0, "wait": 0}
        opts.update(kw)
        return fleet.respawn_all(self.panes(), **opts)

    def despawn(self, dry_run=False):
        return fleet.despawn_all(self.panes(), dry_run=dry_run)

    def agent(self, pane, window, name, pid, key="claude", **kw):
        self.procs.keys[pid] = key
        self.tmux.add(pane, window, name, pid=pid, start=key, cmd=key, **kw)

    def shell(self, pane, window, name, pid, **kw):
        if pid not in self.procs.shells:
            self.procs.idle_shell(pid)
        kw.setdefault("start", "")
        self.tmux.add(pane, window, name, pid=pid, cmd="bash", **kw)


class Fleet(Base):
    """A mixed server: every role, and the 2403 case."""

    def setUp(self):
        super().setUp()
        t, a, s = self.tmux, self.agent, self.shell
        a("%1", "@1", "agent-a", 101)                       # w1: agent + companion + shadow
        t.add("%2", "@1", "agent-a", marker=LIVE, start=CMD, pid=102, cmd="python3")
        t.add("%3", "@1", "agent-a", shadow="%1", start="codex", pid=103)
        s("%4", "@2", "agent-b", 104)                       # w2: idle shell + frozen
        t.add("%5", "@2", "agent-b", frozen="abc", start="python viewer", pid=105,
              cmd="python3")
        t.add("%6", "@3", "monitor", marker=LIVE_MONITOR, start="ait monitor", pid=106)
        a("%7", "@4", "agent-c", 107)                       # w4: agent + by-hand
        self.procs.shell_with_monitor(108, MON1)
        s("%8", "@4", "agent-c", 108, marker=LIVE)
        t.add("%9", "@5", "agent-d", shadow="%1", pid=109)  # w5: shadow + stale shell
        s("%10", "@5", "agent-d", 110, marker=STALE)
        t.add("%11", "@6", "agent-e", frozen="def", shadow="%1", marker=STALE,
              pid=111, cmd="python3")
        a("%12", "@7", "agent-f", 112, session="other")
        t.add("%13", "@8", "git", start="lazygit", pid=113)
        t.add("%14", "@8", "git", marker=LIVE, start=CMD, pid=114)
        s("%15", "@9", "shell", 115)
        s("%16", "@10", "agent-pick-2403", 116)             # the 2403 case

    def test_roles(self):
        kinds = {p.pane_id: p.kind for p in self.panes()}
        self.assertEqual(kinds, {
            "%1": fleet.AGENT, "%2": fleet.COMPANION, "%3": fleet.HELPER,
            "%4": fleet.AGENT, "%5": fleet.AGENT, "%6": fleet.MONITOR,
            "%7": fleet.AGENT, "%8": fleet.BY_HAND, "%9": fleet.HELPER,
            "%10": fleet.IGNORED, "%11": fleet.AGENT, "%12": fleet.AGENT,
            "%13": fleet.AGENT, "%14": fleet.COMPANION, "%15": fleet.AGENT,
            "%16": fleet.AGENT,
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

    def test_missing_windows_need_a_verified_agent(self):
        got = [(f.rep.pane_id, f.agent.pane_id if f.agent else None)
               for f in fleet.windows_missing_companion(self.panes())]
        self.assertEqual(got, [
            ("%5", "%5"),             # frozen first
            ("%10", None),            # shadow + stale-marked idle shell: no agent
            ("%11", "%11"),
            ("%12", "%12"),
            ("%16", None),            # 2403: an idle shell only
        ])

    def test_idle_shells_only_in_agent_windows(self):
        self.assertEqual([p.pane_id for p in fleet.idle_shells(self.panes())],
                         ["%4", "%10", "%16"])

    def test_fill_in_skips_no_agent_and_spawns_beside_the_agent(self):
        lines, status = self.respawn()
        calls = [(c.args, {k: v for k, v in c.kwargs.items()
                           if k not in ("agent_check", "outcome")})
                 for c in self.spawn.call_args_list]
        self.assertEqual(calls, [
            (("proj", name), dict(window_index=idx, project_root=Path("/p"),
                                  agent_pane=pane, full_height=True,
                                  detached=True))
            for name, idx, pane in (("agent-b", "2", "%5"), ("agent-e", "6", "%11"))
        ])
        for c in self.spawn.call_args_list:
            self.assertIs(c.kwargs["agent_check"], fleet._agent_check)
        self.assertIn("SKIPPED:%10|proj:agent-d|no_agent", lines)
        self.assertIn("SKIPPED:%16|proj:agent-pick-2403|no_agent", lines)
        self.assertIn("SKIPPED:%12|other:agent-f|no_project", lines)
        self.assertIn("SKIPPED:%8|proj:agent-c|started_by_hand", lines)
        self.assertIn("SPAWNED:%99|proj:agent-b", lines)
        self.assertIn("IDLE_SHELL:%16|proj:agent-pick-2403", lines)
        self.assertEqual(lines[-1], "SUMMARY:restarted=1 unverified=0 spawned=2 "
                                    "skipped=4 idle_shells=3")
        self.assertEqual(status, 0)

    def test_dry_run_matches_and_changes_nothing(self):
        lines, status = self.respawn(dry_run=True)
        self.assertEqual(self.tmux.ran, [])
        self.spawn.assert_not_called()
        self.assertFalse([ln for ln in lines if ":git" in ln or ":shell" in ln])
        self.assertIn("WOULD_RESTART:%2|proj:agent-a", lines)
        self.assertIn("WOULD_SPAWN:%5|proj:agent-b", lines)
        self.assertIn("SKIPPED:%16|proj:agent-pick-2403|no_agent", lines)
        self.assertEqual(status, 0)
        with unittest.mock.patch.object(fleet, "_terminate") as term:
            self.despawn(dry_run=True)
        term.assert_not_called()
        self.assertEqual(self.tmux.ran, [])

    def test_crowded_and_unreadable_reported_in_both_modes(self):
        for occupancy, reason in (((False, 3), "crowded"), (None, "unreadable"),
                                  ((True, 1), "present")):
            for dry in (True, False):
                with self.subTest(reason=reason, dry=dry):
                    self.occupancy = occupancy
                    self.spawn.reset_mock()
                    lines, _ = self.respawn(dry_run=dry)
                    self.assertIn(f"SKIPPED:%5|proj:agent-b|{reason}", lines)
                    self.spawn.assert_not_called()

    def test_refused_spawn_reports_the_gate(self):
        def refuse(*a, outcome=None, **kw):
            outcome["reason"] = "agent_gone"
            return None
        self.spawn.side_effect = refuse
        lines, _ = self.respawn()
        self.assertIn("SKIPPED:%5|proj:agent-b|agent_gone", lines)
        self.spawn.side_effect = None
        self.spawn.return_value = None
        lines, _ = self.respawn()
        self.assertIn("SKIPPED:%5|proj:agent-b|spawn_refused", lines)

    def test_agent_check_rereads_the_pane(self):
        self.assertTrue(fleet._agent_check("%1"))
        self.procs.keys.pop(101)
        self.tmux.get("%1")["cmd"] = "bash"       # the agent exited to a shell
        self.procs.idle_shell(101)
        self.assertFalse(fleet._agent_check("%1"))
        self.assertFalse(fleet._agent_check("%404"))

    def test_restart_clears_marker_then_respawns_in_one_guarded_dispatch(self):
        lines, status = self.respawn(existing_only=True)
        self.assertEqual(self.tmux.ran[0], ["list-panes", "-t", "%2", "-F", fleet._FORMAT])
        dispatch = self.tmux.ran[1]
        self.assertEqual(dispatch[:4], ["if-shell", "-F", "-t", "%2"])
        self.assertIn("#{==:#{pane_pid},102}", dispatch[4])
        self.assertIn("#{==:#{window_id},@1}", dispatch[4])
        self.assertRegex(dispatch[5], r"^set-option -p -t %2 @aitask_fleet_restart \S+ ; "
                                      r"set-option -pu -t %2 @aitask_monitor_kind ; "
                                      r"respawn-pane -k -t %2$")
        self.assertEqual(self.tmux.get("%2").get("token"), "", "token cleared")
        self.assertEqual([a[3] for a in self.tmux.ran if a[0] == "if-shell"],
                         ["%2"])          # not %8 (by hand), not %14 (git TUI)
        self.assertIn("RESTARTED:%2|proj:agent-a", lines)
        self.assertEqual(status, 0)
        self.spawn.assert_not_called()

    def test_restart_without_a_new_marker_is_unverified(self):
        for marker in ("", LIVE, STALE):       # none / the old one / a dead one
            with self.subTest(marker=marker):
                self.tmux.get("%2")["marker"] = LIVE
                self.tmux.new_marker = marker
                lines, status = self.respawn(existing_only=True)
                self.assertIn("UNVERIFIED:%2|proj:agent-a", lines)
                self.assertEqual(status, 1)

    def test_failed_respawn_is_skipped_not_awaited(self):
        self.tmux.respawn_rc = 1      # the guard fires, the respawn fails
        lines, status = self.respawn(existing_only=True)
        self.assertIn("SKIPPED:%2|proj:agent-a|respawn_failed", lines)
        self.assertEqual(status, 0)

    def test_companion_replaced_before_the_read_is_not_touched(self):
        def replace(window_id):
            if window_id == "@1":
                p = self.tmux.get("%2")
                p.update(pid="902", start="bash", cmd="bash", marker="")
        with unittest.mock.patch.object(fleet, "_before_window_action", replace):
            lines, _ = self.respawn(existing_only=True)
        self.assertIn("SKIPPED:%2|proj:agent-a|target_changed", lines)
        self.assertNotIn("if-shell", self.tmux.verbs())
        self.assertEqual(self.tmux.get("%2")["pid"], "902")

    def test_companion_replaced_at_dispatch_refuses_and_keeps_its_marker(self):
        def replace(pane):
            self.tmux.get(pane).update(pid="903", marker=LIVE2)
        self.tmux.on_if_shell = replace
        lines, _ = self.respawn(existing_only=True)
        self.assertIn("SKIPPED:%2|proj:agent-a|not_restarted", lines)
        self.assertEqual(self.tmux.get("%2")["pid"], "903")
        self.assertEqual(self.tmux.get("%2")["marker"], LIVE2)

    def test_restart_rechecks_the_agent_right_before(self):
        def agent_exits(window_id):
            if window_id == "@1":
                self.procs.keys.pop(101, None)
                self.tmux.get("%1")["cmd"] = "bash"
                self.procs.idle_shell(101)
        with unittest.mock.patch.object(fleet, "_before_window_action", agent_exits):
            lines, _ = self.respawn(existing_only=True)
        self.assertIn("SKIPPED:%2|proj:agent-a|no_agent", lines)
        self.assertNotIn("if-shell", self.tmux.verbs())

    def test_cli_usage_errors(self):
        for argv in ([], ["--bogus"], ["--despawn-all", "--existing-only"],
                     ["--respawn-all", "--stagger", "x"],
                     ["--respawn-all", "--wait"]):
            with self.subTest(argv=argv):
                with unittest.mock.patch("sys.stderr"), unittest.mock.patch("sys.stdout"):
                    self.assertEqual(fleet.main(argv), 2)
        self.assertEqual(self.tmux.ran, [])

    def test_despawn_closes_the_hand_started_shell(self):
        lines, status = self.despawn()
        kills = [a for a in self.tmux.ran if a[0] == "kill-pane"]
        self.assertEqual(kills, [["kill-pane", "-t", "%2"], ["kill-pane", "-t", "%14"]])
        self.assertEqual(self.tmux.verbs().count("if-shell"), 1)
        self.assertIn("DESPAWNED:%8|proj:agent-c|pane_closed", lines)
        self.assertIsNone(self.tmux.get("%8"))
        self.assertIsNotNone(self.tmux.get("%7"), "the agent remains")
        self.assertEqual(lines[-1], "SUMMARY:despawned=3 unverified=0 skipped=0 "
                                    "panes_closed=1 shells_kept=0 idle_shells=3")
        self.assertEqual(status, 0)


class Restart(Base):
    def test_orphan_companion_beside_idle_shell_is_not_restarted(self):
        self.shell("%1", "@1", "agent-x", 201)
        self.tmux.add("%2", "@1", "agent-x", marker=LIVE, start=CMD, pid=202)
        for kw in ({}, {"existing_only": True}, {"dry_run": True}):
            with self.subTest(**kw):
                lines, _ = self.respawn(**kw)
                self.assertIn("SKIPPED:%2|proj:agent-x|no_agent", lines)
                self.assertNotIn("if-shell", self.tmux.verbs())
                self.assertIn("IDLE_SHELL:%1|proj:agent-x", lines)

    def test_floating_shell_only_is_no_agent(self):
        self.shell("%1", "@1", "agent-x", 201, floating="1")
        lines, _ = self.respawn()
        self.assertIn("SKIPPED:%1|proj:agent-x|no_agent", lines)
        self.spawn.assert_not_called()

    def test_floating_pane_never_chosen_beside_a_real_agent(self):
        self.shell("%1", "@1", "agent-x", 201, floating="1")
        self.agent("%2", "@1", "agent-x", 202)
        lines, _ = self.respawn(dry_run=True)
        self.assertIn("WOULD_SPAWN:%2|proj:agent-x", lines)
        self.respawn()
        self.assertEqual(self.spawn.call_args.kwargs["agent_pane"], "%2")

    def test_stale_marked_shell_beside_agent_spawns_on_the_agent(self):
        self.agent("%1", "@1", "agent-x", 201)
        self.shell("%2", "@1", "agent-x", 202, marker=STALE)
        self.respawn()
        self.assertEqual(self.spawn.call_args.kwargs["agent_pane"], "%1")

    def test_every_fleet_addition_is_full_height(self):
        # A single pane, a shared window and a sitrep window alike: the
        # placement is never decided from a scan (a pane can appear later).
        for extra in ({}, {"shell": True}, {"sitrep": "/r"}):
            with self.subTest(extra=extra):
                self.setUp()
                self.agent("%1", "@1", "agent-x", 201, sitrep=extra.get("sitrep", ""))
                if extra.get("shell"):
                    self.shell("%2", "@1", "agent-x", 202)
                self.respawn()
                self.assertIs(self.spawn.call_args.kwargs["full_height"], True)

    def test_live_agent_plus_user_shell_gets_one_companion_on_the_agent(self):
        # t2490's guard case: whichever order the panes are listed in.
        self.shell("%1", "@1", "agent-x", 201)
        self.agent("%2", "@1", "agent-x", 202, key="codex")
        self.respawn()
        self.assertEqual(self.spawn.call_count, 1)
        self.assertEqual(self.spawn.call_args.kwargs["agent_pane"], "%2")

    def test_background_and_shared_group_agents_are_no_agent(self):
        for group in ("bg", "shared"):
            with self.subTest(group=group):
                self.setUp()
                self.procs.shell_with_monitor(201, 9201, group=group)
                self.procs.keys[9201] = "codex"
                self.shell("%1", "@1", "agent-x", 201)
                lines, _ = self.respawn()
                self.assertIn("SKIPPED:%1|proj:agent-x|no_agent", lines)
                self.spawn.assert_not_called()

    def test_shell_hosted_foreground_agent_is_the_agent(self):
        self.procs.shell_with_monitor(201, 9201, group="own")
        self.procs.keys[9201] = "codex"
        self.shell("%1", "@1", "agent-x", 201)
        lines, _ = self.respawn()
        self.assertEqual(self.spawn.call_args.kwargs["agent_pane"], "%1")


class DeadCompanion(Base):
    """A companion kept by remain-on-exit: tmux renders its pid EMPTY."""

    def setUp(self):
        super().setUp()
        self.agent("%1", "@1", "agent-x", 201)
        self.tmux.add("%2", "@1", "agent-x", start=CMD, dead="1", pid="")

    def test_dead_companion_is_restarted_in_both_modes(self):
        lines, _ = self.respawn(existing_only=True, dry_run=True)
        self.assertIn("WOULD_RESTART:%2|proj:agent-x", lines)
        lines, status = self.respawn(existing_only=True)
        self.assertIn("RESTARTED:%2|proj:agent-x", lines)
        self.assertEqual(status, 0)
        dispatch = next(a for a in self.tmux.ran if a[0] == "if-shell")
        self.assertIn("#{==:#{pane_dead},1}", dispatch[4])
        self.assertIn(f"#{{==:#{{pane_start_command}},{CMD}}}", dispatch[4])
        self.assertIn("#{==:#{window_id},@1}", dispatch[4])
        self.assertNotIn("#{pane_pid}", dispatch[4])
        self.assertEqual(self.tmux.get("%2")["dead"], "0")

    def test_dead_companion_replaced_before_the_read_is_not_touched(self):
        def revive(window_id):
            self.tmux.get("%2").update(dead="0", pid="904", start="bash", cmd="bash")
        with unittest.mock.patch.object(fleet, "_before_window_action", revive):
            lines, _ = self.respawn(existing_only=True)
        self.assertIn("SKIPPED:%2|proj:agent-x|target_changed", lines)
        self.assertNotIn("if-shell", self.tmux.verbs())

    def test_dead_companion_revived_as_a_companion_is_not_restarted_again(self):
        # Someone restarted it meanwhile: alive now, so not the dead target.
        def revive(window_id):
            self.tmux.get("%2").update(dead="0", pid="905", marker=LIVE2)
        with unittest.mock.patch.object(fleet, "_before_window_action", revive):
            lines, _ = self.respawn(existing_only=True)
        self.assertIn("SKIPPED:%2|proj:agent-x|target_changed", lines)
        self.assertEqual(self.tmux.get("%2")["pid"], "905")

    def test_dead_companion_replaced_at_dispatch_refuses(self):
        self.tmux.on_if_shell = lambda pane: self.tmux.get(pane).update(
            dead="0", pid="906", start="bash", cmd="bash")
        lines, _ = self.respawn(existing_only=True)
        self.assertIn("SKIPPED:%2|proj:agent-x|not_restarted", lines)
        self.assertEqual(self.tmux.get("%2")["pid"], "906")

    def test_dead_frozen_viewer_is_not_a_companion_restart(self):
        p = self.tmux.get("%2")
        p["frozen"] = "1"
        lines, _ = self.respawn(existing_only=True)
        self.assertFalse([ln for ln in lines if ln.startswith(("RESTARTED:%2", "WOULD_RESTART:%2"))])


class Despawn(Base):
    def by_hand(self, pane, window, name, shell_pid, mon, marker, **kw):
        self.procs.shell_with_monitor(shell_pid, mon, **kw)
        self.shell(pane, window, name, shell_pid, marker=marker)

    def test_kept_reasons_in_both_modes(self):
        cases = (
            ("background", dict(group="bg")),
            ("ambiguous_job", dict(group="shared")),
            ("other_jobs", dict(extra=(9999,))),
        )
        for reason, kw in cases:
            for dry in (True, False):
                with self.subTest(reason=reason, dry=dry):
                    self.setUp()
                    self.agent("%1", "@1", "agent-x", 201)
                    self.by_hand("%2", "@1", "agent-x", 202, MON1, LIVE, **kw)
                    lines, _ = self.despawn(dry_run=dry)
                    verb = "WOULD_DESPAWN" if dry else "DESPAWNED"
                    self.assertIn(f"{verb}:%2|proj:agent-x|shell_kept:{reason}", lines)
                    self.assertIsNotNone(self.tmux.get("%2"))
                    self.assertNotIn("if-shell", self.tmux.verbs())

    def test_unreadable_jobs_keep_the_shell(self):
        self.agent("%1", "@1", "agent-x", 201)
        self.procs.alive.add(MON1)
        self.tmux.add("%2", "@1", "agent-x", pid=202, cmd="bash", marker=LIVE,
                      start="")
        self.procs.shells[202] = None
        lines, _ = self.despawn()
        self.assertIn("DESPAWNED:%2|proj:agent-x|shell_kept:unreadable", lines)

    def test_pid_change_or_never_idle_is_not_idle(self):
        for mutate in ("pid", "busy"):
            with self.subTest(mutate=mutate):
                self.setUp()
                self.agent("%1", "@1", "agent-x", 201)
                self.by_hand("%2", "@1", "agent-x", 202, MON1, LIVE)
                orig = self.procs.terminate

                def term(pid, mutate=mutate, orig=orig):
                    orig(pid)
                    if mutate == "pid":
                        self.tmux.get("%2")["pid"] = "303"
                    else:
                        self.procs.shells[202] = ShellJobs(202, TTY, 202,
                                                           ((404, 404, TTY),))
                    return True
                with unittest.mock.patch.object(fleet, "_terminate", term):
                    lines, _ = self.despawn()
                self.assertIn("DESPAWNED:%2|proj:agent-x|shell_kept:not_idle", lines)
                self.assertIsNotNone(self.tmux.get("%2"))

    def test_job_in_the_final_read_refuses_without_dispatch(self):
        self.agent("%1", "@1", "agent-x", 201)
        self.by_hand("%2", "@1", "agent-x", 202, MON1, LIVE)

        def new_job(pane):
            self.procs.shells[202] = ShellJobs(202, TTY, 202, ((505, 505, TTY),))
        with unittest.mock.patch.object(fleet, "_before_close_dispatch", new_job):
            lines, _ = self.despawn()
        self.assertIn("DESPAWNED:%2|proj:agent-x|shell_kept:not_idle", lines)
        self.assertNotIn("if-shell", self.tmux.verbs())

    def test_sibling_removed_in_the_seam_makes_the_guard_refuse(self):
        self.agent("%1", "@1", "agent-x", 201)
        self.shell("%3", "@1", "agent-x", 203)
        self.by_hand("%2", "@1", "agent-x", 202, MON1, LIVE)
        with unittest.mock.patch.object(
                fleet, "_before_close_dispatch",
                lambda pane: self.tmux.panes.remove(self.tmux.get("%3"))):
            lines, _ = self.despawn()
        self.assertIn("DESPAWNED:%2|proj:agent-x|shell_kept:guard_refused", lines)
        self.assertEqual(self.tmux.verbs().count("if-shell"), 1)
        self.assertIsNotNone(self.tmux.get("%2"))

    def test_expected_list_comes_from_the_guard_expansion(self):
        # R6: the P: loop order differs from list-panes (floating panes, 3.8).
        self.tmux.loop_reverse = True
        self.agent("%1", "@1", "agent-x", 201)
        self.shell("%3", "@1", "agent-x", 203, floating="1")
        self.by_hand("%2", "@1", "agent-x", 202, MON1, LIVE)
        lines, _ = self.despawn()
        self.assertIn("DESPAWNED:%2|proj:agent-x|pane_closed", lines)
        cond = next(a for a in self.tmux.ran if a[0] == "if-shell")[4]
        # list-panes order is %1 %3 %2; the guard's loop reads %2 %3 %1.
        self.assertIn(f"#{{==:{fleet.LIVE_LOOP},%2/%3/%1/}}", cond)

    def test_last_pane_at_close_and_in_dry_run(self):
        # companion + hand-started only: the companion goes first.
        self.tmux.add("%1", "@1", "agent-x", marker=LIVE2, start=CMD, pid=201)
        self.by_hand("%2", "@1", "agent-x", 202, MON1, LIVE)
        lines, _ = self.despawn(dry_run=True)
        self.assertIn("WOULD_DESPAWN:%2|proj:agent-x|shell_kept:last_pane", lines)
        lines, _ = self.despawn()
        self.assertIn("DESPAWNED:%2|proj:agent-x|shell_kept:last_pane", lines)
        self.assertIsNotNone(self.tmux.get("%2"))
        self.assertNotIn("if-shell", self.tmux.verbs())

    def test_two_hand_started_one_closed_one_last_pane(self):
        self.by_hand("%1", "@1", "agent-x", 201, MON1, LIVE)
        self.by_hand("%2", "@1", "agent-x", 202, MON2, LIVE2)
        for dry in (True, False):
            with self.subTest(dry=dry):
                lines, _ = self.despawn(dry_run=dry)
                details = sorted(ln.rsplit("|", 1)[1] for ln in lines
                                 if ln.startswith(("DESPAWNED:", "WOULD_DESPAWN:")))
                closed = "close_pane" if dry else "pane_closed"
                self.assertEqual(details, sorted([closed, "shell_kept:last_pane"]))
        self.assertEqual(len(self.tmux.panes), 1)

    def test_kill_failed_and_stop_unconfirmed(self):
        self.agent("%1", "@1", "agent-x", 201)
        self.by_hand("%2", "@1", "agent-x", 202, MON1, LIVE)
        self.procs.unsignallable.add(MON1)
        lines, status = self.despawn()
        self.assertIn("SKIPPED:%2|proj:agent-x|kill_failed", lines)
        self.assertEqual(status, 0)
        self.procs.unsignallable.clear()
        self.procs.stuck.add(MON1)              # SIGSTOPped: SIGTERM pends
        lines, status = self.despawn()
        self.assertIn("UNVERIFIED:%2|proj:agent-x|stop_unconfirmed", lines)
        self.assertNotIn("if-shell", self.tmux.verbs())
        self.assertEqual(status, 1)
        self.assertIn("unverified=1", lines[-1])

    def test_bound_helper_with_a_live_marker_is_never_closed(self):
        # A shadow pane where somebody ran `ait minimonitor` by hand.
        for opt in ("shadow", "scratch"):
            for dry in (True, False):
                with self.subTest(opt=opt, dry=dry):
                    self.setUp()
                    self.agent("%1", "@1", "agent-x", 201)
                    self.procs.shell_with_monitor(202, MON1)
                    self.shell("%2", "@1", "agent-x", 202, marker=LIVE,
                               **{opt: "%1"})
                    panes = self.panes()
                    hb = next(p for p in panes if p.pane_id == "%2")
                    self.assertEqual(hb.kind, fleet.BY_HAND)
                    self.assertTrue(hb.helper)
                    lines, _ = self.despawn(dry_run=dry)
                    verb = "WOULD_DESPAWN" if dry else "DESPAWNED"
                    self.assertIn(f"{verb}:%2|proj:agent-x|shell_kept:helper", lines)
                    self.assertIsNotNone(self.tmux.get("%2"))
                    self.assertNotIn("if-shell", self.tmux.verbs())

    def test_binding_added_before_the_close_makes_the_guard_refuse(self):
        self.agent("%1", "@1", "agent-x", 201)
        self.by_hand("%2", "@1", "agent-x", 202, MON1, LIVE)
        with unittest.mock.patch.object(
                fleet, "_before_close_dispatch",
                lambda pane: self.tmux.get(pane).update(shadow="%1")):
            lines, _ = self.despawn()
        self.assertIn("DESPAWNED:%2|proj:agent-x|shell_kept:guard_refused", lines)
        self.assertIsNotNone(self.tmux.get("%2"))

    def test_monitor_that_is_its_pane_is_only_stopped(self):
        self.agent("%1", "@1", "agent-x", 201)
        self.procs.alive.add(MON1)
        self.tmux.add("%2", "@1", "agent-x", pid=MON1, cmd="python3", marker=LIVE,
                      start="ait minimonitor --x")
        lines, _ = self.despawn(dry_run=True)
        self.assertIn("WOULD_DESPAWN:%2|proj:agent-x|process_only", lines)
        lines, _ = self.despawn()
        self.assertIn("DESPAWNED:%2|proj:agent-x|process_only", lines)
        self.assertNotIn("if-shell", self.tmux.verbs())


if __name__ == "__main__":
    unittest.main()
