"""The agent-pane rule (lib/agent_pane_rule.py) and its process evidence
(`agent_sessions.shell_process` / `shell_jobs`), t2489 + merged t2490.

Process facts come from a fake ``proc_root`` (cmdline, stat, task/*/children)
for the `agent_sessions` helpers, and from patched module-level probes for the
rule itself. The job-group cases are the point: a child is a proven foreground
job only in a process group of its OWN that holds the terminal; a child sharing
the shell's group (job control off: ``set +m``, or a script) is ambiguous.

Run: python3 tests/test_agent_pane_rule.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import agent_pane_rule as rule  # noqa: E402
import agent_sessions  # noqa: E402
from agent_sessions import ShellJobs  # noqa: E402

TTY = 34817
OTHER_TTY = 34818


class FakeProc:
    """A throwaway /proc: ``add(pid, argv, pgrp, tpgid, tty, children)``."""

    def __init__(self, root: Path):
        self.root = root

    def add(self, pid, argv, *, pgrp, tpgid, tty=TTY, children=(),
            stat=True, cmdline=True, children_file=True):
        d = self.root / str(pid)
        (d / "task" / str(pid)).mkdir(parents=True, exist_ok=True)
        if cmdline:
            (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        if stat:
            (d / "stat").write_text(
                f"{pid} (x y) S 1 {pgrp} {pgrp} {tty} {tpgid} 0 0 0\n")
        if children_file:
            (d / "task" / str(pid) / "children").write_text(
                " ".join(str(c) for c in children))


class ShellEvidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = str(tmp.name)
        self.proc = FakeProc(Path(tmp.name))

    def jobs(self, pid):
        return agent_sessions.shell_jobs(pid, proc_root=self.root)

    def test_shell_process_is_argv0_basename_only(self):
        cases = {
            100: (["-bash"], True),
            101: (["bash", "--rcfile", "/dev/null", "-i"], True),
            102: (["/bin/bash", "/repo/ait", "codeagent"], True),   # a script host
            103: (["/usr/bin/node", "/x/codex"], False),
            104: (["claude"], False),
        }
        for pid, (argv, want) in cases.items():
            self.proc.add(pid, argv, pgrp=pid, tpgid=pid)
            with self.subTest(argv=argv):
                self.assertIs(agent_sessions.shell_process(pid, proc_root=self.root),
                              want)
        self.assertIsNone(agent_sessions.shell_process(999, proc_root=self.root))

    def test_idle_shell(self):
        self.proc.add(200, ["-bash"], pgrp=200, tpgid=200)
        jobs = self.jobs(200)
        self.assertEqual(jobs.children, ())
        self.assertTrue(jobs.foreground_is_shell())

    def test_own_group_foreground_child(self):
        self.proc.add(300, ["-bash"], pgrp=300, tpgid=301, children=[301])
        self.proc.add(301, ["codex"], pgrp=301, tpgid=301)
        jobs = self.jobs(300)
        self.assertEqual(jobs.foreground_children(), (301,))
        self.assertEqual(jobs.shared_group_children(), ())
        self.assertFalse(jobs.foreground_is_shell())

    def test_own_group_background_child(self):
        self.proc.add(400, ["-bash"], pgrp=400, tpgid=400, children=[401])
        self.proc.add(401, ["codex"], pgrp=401, tpgid=400)
        jobs = self.jobs(400)
        self.assertEqual(jobs.foreground_children(), ())
        self.assertEqual(jobs.shared_group_children(), ())
        self.assertTrue(jobs.foreground_is_shell())

    def test_shared_group_child_is_never_foreground(self):
        # `set +m; codex &`: the child stays in the shell's group == tpgid.
        self.proc.add(500, ["-bash"], pgrp=500, tpgid=500, children=[501])
        self.proc.add(501, ["codex"], pgrp=500, tpgid=500)
        jobs = self.jobs(500)
        self.assertEqual(jobs.foreground_children(), ())
        self.assertEqual(jobs.shared_group_children(), (501,))

    def test_child_on_another_tty_is_not_foreground(self):
        self.proc.add(600, ["-bash"], pgrp=600, tpgid=601, children=[601])
        self.proc.add(601, ["codex"], pgrp=601, tpgid=601, tty=OTHER_TTY)
        self.assertEqual(self.jobs(600).foreground_children(), ())

    def test_unreadable_is_none(self):
        self.proc.add(700, ["-bash"], pgrp=700, tpgid=700, children=[701])
        self.proc.add(701, ["sleep"], pgrp=701, tpgid=700, stat=False)
        self.assertIsNone(self.jobs(700), "unreadable child stat")
        self.proc.add(710, ["-bash"], pgrp=710, tpgid=-1)
        self.assertIsNone(self.jobs(710), "tpgid <= 0: no controlling terminal")
        self.proc.add(720, ["-bash"], pgrp=720, tpgid=720, children_file=False)
        self.assertIsNone(self.jobs(720), "unreadable children list")
        self.proc.add(730, ["python3", "x"], pgrp=730, tpgid=730)
        self.assertIsNone(self.jobs(730), "not a shell")
        self.assertIsNone(self.jobs(999), "no such process")


def facts(*, pid=1000, cmd="bash", frozen=False, dead=False, floating=False):
    return rule.PaneFacts("%1", pid, cmd, frozen, dead, floating)


class Verdict(unittest.TestCase):
    """`agent_verdict` over patched probes: shell?, jobs, key per pid."""

    def world(self, *, shell=True, jobs=None, keys=None):
        keys = keys or {}
        patches = [
            unittest.mock.patch.object(rule, "_shell_process",
                                       lambda pid: shell),
            unittest.mock.patch.object(rule, "_shell_jobs", lambda pid: jobs),
            unittest.mock.patch.object(
                rule, "_agent_key_from_pane",
                lambda cmd, pid, pane: (rule.agent_keys.agent_key_from_command(cmd)
                                        or keys.get(pid, ""))),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def verdict(self, f):
        return rule.agent_verdict(f)

    def test_dead_frozen_floating(self):
        self.world()
        self.assertEqual(self.verdict(facts(dead=True, frozen=True)), rule.NOT_AGENT)
        self.assertEqual(self.verdict(facts(frozen=True, cmd="python3")), rule.AGENT)
        self.assertEqual(self.verdict(facts(frozen=True, floating=True)), rule.AGENT)
        self.assertEqual(self.verdict(facts(floating=True, cmd="claude")),
                         rule.NOT_AGENT, "a floating pane is never the agent")

    def test_rung1_foreground_command(self):
        self.world(shell=None)
        self.assertEqual(self.verdict(facts(cmd="claude")), rule.AGENT)
        self.assertEqual(self.verdict(facts(cmd="/x/codex")), rule.AGENT)

    def test_non_shell_agent_process_with_momentary_shell_foreground(self):
        # t2490's guard case: the pane process IS the agent (or its wrapper);
        # tmux momentarily reports a shell it spawned in the foreground.
        self.world(shell=False, keys={1000: "claude"})
        self.assertEqual(self.verdict(facts(cmd="bash")), rule.AGENT)

    def test_stamped_wrappers_resolve_through_process_rungs(self):
        # `env … claude` exec'd (own comm), and node with a codex child: agents
        # whatever their stamps — the rule never reads stamps at all.
        for key in ("claude", "codex"):
            with self.subTest(key=key):
                self.world(shell=False, keys={1000: key})
                self.assertEqual(self.verdict(facts(cmd="node")), rule.AGENT)

    def test_unresolved_non_shell_is_unknown(self):
        self.world(shell=False)
        self.assertEqual(self.verdict(facts(cmd="2.1.306")), rule.UNKNOWN)

    def test_retained_stamp_on_option_shell_is_not_an_agent(self):
        # R4.1: `bash --rcfile /dev/null -i` respawned into a stamped pane: a
        # shell with no jobs. Not an agent — the stamp is irrelevant.
        self.world(shell=True, jobs=ShellJobs(1000, TTY, 1000, ()))
        self.assertEqual(self.verdict(facts(cmd="bash")), rule.NOT_AGENT)

    def test_foreground_background_suspended_codex(self):
        fg = ShellJobs(1000, TTY, 1001, ((1001, 1001, TTY),))
        bg = ShellJobs(1000, TTY, 1000, ((1001, 1001, TTY),))
        for name, jobs, want in (("fg", fg, rule.AGENT),
                                 ("bg/suspended", bg, rule.NOT_AGENT)):
            with self.subTest(name):
                self.world(shell=True, jobs=jobs, keys={1001: "codex"})
                self.assertEqual(self.verdict(facts(cmd="bash")), want)

    def test_no_job_control_background_agent_is_not_an_agent(self):
        # R5: `set +m; codex &` — child in the shell's group, shell at prompt.
        jobs = ShellJobs(1000, TTY, 1000, ((1001, 1000, TTY),))
        self.world(shell=True, jobs=jobs, keys={1001: "codex"})
        self.assertEqual(self.verdict(facts(cmd="bash")), rule.UNKNOWN)

    def test_script_host_needs_rung1(self):
        # `bash /path/ait …` running claude in the script's own group.
        jobs = ShellJobs(1000, TTY, 1000, ((1001, 1000, TTY),))
        self.world(shell=True, jobs=jobs, keys={1001: "claude"})
        self.assertEqual(self.verdict(facts(cmd="claude")), rule.AGENT)
        self.assertEqual(self.verdict(facts(cmd="bash")), rule.UNKNOWN)

    def test_two_different_foreground_agents_is_unknown(self):
        jobs = ShellJobs(1000, TTY, 1001, ((1001, 1001, TTY), (1002, 1001, TTY)))
        self.world(shell=True, jobs=jobs, keys={1001: "codex", 1002: "claude"})
        self.assertEqual(self.verdict(facts(cmd="bash")), rule.UNKNOWN)

    def test_unreadable_is_unknown(self):
        self.world(shell=None)
        self.assertEqual(self.verdict(facts(cmd="bash")), rule.UNKNOWN)
        self.world(shell=True, jobs=None)
        self.assertEqual(self.verdict(facts(cmd="bash")), rule.UNKNOWN)
        self.assertEqual(self.verdict(facts(pid=None, cmd="bash")), rule.UNKNOWN)

    def test_is_idle_shell(self):
        self.world(shell=True, jobs=ShellJobs(1000, TTY, 1000, ()))
        self.assertTrue(rule.is_idle_shell(facts(cmd="bash")))
        self.assertTrue(rule.is_idle_shell(facts(cmd="-bash")))
        self.assertFalse(rule.is_idle_shell(facts(cmd="python3")))
        self.assertFalse(rule.is_idle_shell(facts(cmd="bash", frozen=True)))
        self.assertFalse(rule.is_idle_shell(facts(cmd="bash", dead=True)))
        for jobs in (None, ShellJobs(1000, TTY, 1000, ((1001, 1000, TTY),)),
                     ShellJobs(1000, TTY, 1001, ())):
            with self.subTest(jobs=jobs):
                self.world(shell=True, jobs=jobs)
                self.assertFalse(rule.is_idle_shell(facts(cmd="bash")))


class FactsRead(unittest.TestCase):
    def test_parse_and_read(self):
        line = "%5\t4242\t\t0\t1\tbash"
        f = rule.parse_pane_facts(line)
        self.assertEqual(f, rule.PaneFacts("%5", 4242, "bash", False, False, True))
        self.assertIsNone(rule.parse_pane_facts("garbage"))
        run = unittest.mock.Mock(return_value=(0, line))
        self.assertEqual(rule.read_pane_facts(run, "%5"), f)
        self.assertEqual(run.call_args.args[0],
                         ["display-message", "-p", "-t", "%5", rule.PANE_FACTS_FORMAT])
        # A gone pane answers rc 0 with an empty id: never this pane's facts.
        self.assertIsNone(rule.read_pane_facts(
            unittest.mock.Mock(return_value=(0, "\t\t\t\t\t")), "%5"))
        self.assertIsNone(rule.read_pane_facts(
            unittest.mock.Mock(return_value=(1, "")), "%5"))
        self.assertIsNone(rule.read_pane_facts(
            unittest.mock.Mock(return_value=(0, line)), "%6"))


if __name__ == "__main__":
    unittest.main()
