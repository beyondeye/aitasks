"""User-run side of the shadow `>ap` save (t2419): aitask_shadow_rule_apply.sh.

Every apply run here goes through the real wrapper on a real pseudo-terminal,
with a stub `codex` on the PATH the apply process inherits (the way a user's
shell provides it), a scratch CODEX_HOME and project, and -- for live-source
runs -- a private tmux server whose pane prints a dialog fixture, read by the
real capture helper. Nothing touches the real ~/.codex.

Run: python3 -m unittest tests/test_shadow_rule_apply.py
"""
from __future__ import annotations

import json
import multiprocessing
import os
import pty
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, ".aitask-scripts")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(SCRIPTS, "lib"))

import shadow_approval as S  # noqa: E402
import shadow_approval_fixtures as F  # noqa: E402
from shadow_approval_stub import PrivateTmux, path_with_codex_stub, write_stub_codex  # noqa: E402

MODULE = os.path.join(SCRIPTS, "lib", "shadow_approval.py")
HAVE_TMUX = shutil.which("tmux") is not None


class PtyRun:
    """Run a command on a fresh pseudo-terminal and converse with it."""

    def __init__(self, argv, env, cwd, stdout_tty=True):
        master, slave = pty.openpty()
        self.master = master
        self.buf = ""
        out = slave if stdout_tty else subprocess.PIPE
        self.p = subprocess.Popen(argv, stdin=slave, stdout=out, stderr=subprocess.STDOUT,
                                  env=env, cwd=cwd, start_new_session=True)
        os.close(slave)
        self.stdout_tty = stdout_tty

    def _pump(self, timeout):
        r, _, _ = select.select([self.master], [], [], timeout)
        if not r:
            return False
        try:
            data = os.read(self.master, 65536)
        except OSError:
            return None
        if not data:
            return None
        self.buf += data.decode("utf-8", "replace").replace("\r\n", "\n")
        return True

    def expect(self, text, timeout=30.0):
        deadline = time.monotonic() + timeout
        while text not in self.buf:
            left = deadline - time.monotonic()
            if left <= 0 or self._pump(left) is None:
                raise AssertionError(f"never saw {text!r}; output so far:\n{self.buf}")
        return self.buf

    def send(self, line):
        os.write(self.master, (line + "\n").encode())

    def eof(self):
        os.write(self.master, b"\x04")

    def finish(self, timeout=60.0):
        deadline = time.monotonic() + timeout
        if self.stdout_tty:
            while time.monotonic() < deadline and self._pump(0.2) is not None:
                if self.p.poll() is not None:
                    while self._pump(0.05):
                        pass
                    break
            rc = self.p.wait(timeout=max(1, deadline - time.monotonic()))
        else:
            out, _ = self.p.communicate(timeout=timeout)
            self.buf += out.decode()
            rc = self.p.returncode
        os.close(self.master)
        return rc, self.buf


def outcome(buf):
    keys = ("APPLIED:", "APPLY_NOOP:", "APPLY_DECLINED", "APPLY_REFUSED:", "APPLY_ERROR:")
    lines = [ln for ln in buf.splitlines() if ln.startswith(keys)]
    return lines[-1] if lines else None


class ApplyBase(unittest.TestCase):

    SCRIPT = "git status --short"
    PATTERN = ["git", "status"]
    NM = ["git", "push"]
    ADM = ["git", "status", "--porcelain"]

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        self.stub = write_stub_codex(self.bin)
        self.proj = os.path.realpath(os.path.join(self.tmp, "proj"))
        os.makedirs(self.proj)
        subprocess.run(["git", "init", "-q", self.proj], check=True)
        self.other = os.path.join(self.tmp, "other_cwd")
        os.makedirs(self.other)
        self.codex_home = os.path.join(self.tmp, "codex_home")
        self.log = os.path.join(self.tmp, "codex.log")
        env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        self.env = dict(env, PATH=path_with_codex_stub(self.bin), CODEX_HOME=self.codex_home,
                        STUB_CODEX_LOG=self.log)
        self.dest = os.path.join(self.proj, ".codex", "rules", "aitask_shadow.rules")
        self.tm = None

    # -- live pane -----------------------------------------------------------
    def fixture(self, text):
        path = tempfile.mktemp(dir=self.tmp, suffix=".fx")
        with open(path, "w") as f:
            f.write(text)
        return path

    def live(self, script=None, environment="local", cwd=None):
        if not HAVE_TMUX:
            self.skipTest("tmux not installed")
        self.tm = PrivateTmux(self.tmp)
        self.addCleanup(self.tm.close)
        self.env.update(TMUX_TMPDIR=self.tm.env["TMUX_TMPDIR"],
                        AITASKS_TMUX_SOCKET=self.tm.env["AITASKS_TMUX_SOCKET"])
        script = script or self.SCRIPT
        return self.tm.start(self.fixture(F.live_dialog(script, environment, prefix=script)),
                             cwd or self.proj)

    def swap(self, text, cwd=None):
        self.tm.swap(self.fixture(text), cwd or self.proj)

    # -- handoff / apply -------------------------------------------------------
    def handoff(self, scope="project", source="live", pattern=None, command=None, env=None,
                match=None, admitted=None):
        pattern = pattern or self.PATTERN
        args = [sys.executable, MODULE, "handoff", "--scope", scope, "--source", source,
                "--pattern", json.dumps(pattern), "--match", json.dumps(match or (command or ["git", "status", "--short"])),
                "--not-match", json.dumps(self.NM), "--admitted", json.dumps(admitted or self.ADM),
                "--project-dir", self.proj]
        if source == "live":
            args += ["--bound-pane", self.tm.pane]
        if command:
            args += ["--command", json.dumps(command)]
        r = subprocess.run(args, env=env or self.env, cwd=self.proj, capture_output=True,
                           text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        cmd = [ln.split(":", 1)[1] for ln in r.stdout.splitlines() if ln.startswith("APPLY_COMMAND:")]
        self.assertTrue(cmd, r.stdout)
        return shlex.split(cmd[0])

    def apply(self, argv, env=None, **kw):
        return PtyRun(argv, env or self.env, self.proj, **kw)

    def read(self, path=None):
        try:
            with open(path or self.dest, "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def log_lines(self):
        try:
            with open(self.log) as f:
                return [json.loads(ln) for ln in f if ln.strip()]
        except FileNotFoundError:
            return []

    def rule_text(self, pattern=None, match=None):
        return S.render_rule(pattern or self.PATTERN, "Saved from an aitask-shadow >ap review",
                             [match or ["git", "status", "--short"]], [self.NM])


@unittest.skipUnless(HAVE_TMUX, "tmux not installed")
class TrustedAuthorizationTests(ApplyBase):

    def test_piped_stdin_refused_and_nothing_written(self):
        self.live()
        argv = self.handoff()
        os.unlink(self.log)
        r = subprocess.run(argv, input="y\n", env=self.env, cwd=self.proj,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 3)
        self.assertIn("APPLY_REFUSED:not_interactive", r.stdout)
        self.assertIsNone(self.read())
        # An existing file stays byte-identical.
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest, "w") as f:
            f.write("# existing\n")
        r = subprocess.run(argv, input="y\n", env=self.env, cwd=self.proj,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(self.read(), b"# existing\n")
        self.assertEqual(self.log_lines(), [], "the refused run never reached the validator")

    def test_stdout_not_a_tty_refused(self):
        self.live()
        run = self.apply(self.handoff(), stdout_tty=False)
        run.send("y")
        rc, buf = run.finish()
        self.assertEqual(rc, 3)
        self.assertIn("APPLY_REFUSED:not_interactive", buf)
        self.assertIsNone(self.read())


@unittest.skipUnless(HAVE_TMUX, "tmux not installed")
class AnswerTests(ApplyBase):

    def test_y_writes_exactly_the_displayed_rule_keeping_existing_content(self):
        self.live()
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest, "w") as f:
            f.write("# existing rule file\n")
        argv = self.handoff()
        os.unlink(self.log)
        run = self.apply(argv)
        shown = run.expect("Type y to save")
        self.assertEqual(self.log_lines(), [], "the validator is not run before the answer")
        self.assertIn(self.rule_text(), shown)
        self.assertIn(self.dest, shown)
        self.assertIn(os.path.join(self.bin, "codex"), shown)
        self.assertIn("still on screen, unchanged", shown)
        self.assertIn("git status --porcelain", shown, "admitted examples are disclosed")
        run.send("y")
        rc, buf = run.finish()
        self.assertEqual((rc, outcome(buf)), (0, f"APPLIED:{self.dest}"), buf)
        self.assertIn("Restart Codex", buf)
        body = self.read().decode()
        self.assertTrue(body.startswith("# existing rule file\n"))
        self.assertIn(self.rule_text() + "\n", body)
        self.assertTrue(any("execpolicy" in e for e in self.log_lines()))

    def test_n_and_eof_decline(self):
        self.live()
        argv = self.handoff()
        for answer in ("n", None):
            run = self.apply(argv)
            run.expect("Type y to save")
            run.eof() if answer is None else run.send(answer)
            rc, buf = run.finish()
            self.assertEqual((rc, outcome(buf)), (4, "APPLY_DECLINED"), buf)
            self.assertIsNone(self.read())

    def test_validation_failure_leaves_file_unchanged(self):
        self.live()
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest, "w") as f:
            f.write("# STUB_BROKEN\n")
        run = self.apply(self.handoff())
        run.expect("Type y to save")
        run.send("y")
        rc, buf = run.finish()
        self.assertEqual((rc, outcome(buf)), (5, "APPLY_ERROR:validation_failed"), buf)
        self.assertEqual(self.read(), b"# STUB_BROKEN\n")
        self.assertEqual([f for f in os.listdir(os.path.dirname(self.dest)) if "tmp" in f], [])

    def test_identical_rule_is_noop(self):
        self.live()
        argv = self.handoff()
        for want in (f"APPLIED:{self.dest}", f"APPLY_NOOP:{self.dest}"):
            run = self.apply(argv)
            run.expect("Type y to save")
            run.send("y")
            rc, buf = run.finish()
            self.assertEqual((rc, outcome(buf)), (0, want), buf)
        self.assertEqual(self.read().decode().count("prefix_rule("), 1)

    def test_validator_is_the_apply_process_codex(self):
        self.live()
        argv = self.handoff()
        other_bin = os.path.join(self.tmp, "parent_bin")
        write_stub_codex(other_bin)
        old = os.environ["PATH"]
        os.environ["PATH"] = other_bin + os.pathsep + old   # the PARENT's lookup path
        try:
            if os.path.exists(self.log):
                os.unlink(self.log)
            run = self.apply(argv)
            shown = run.expect("Type y to save")
            self.assertIn(os.path.join(self.bin, "codex"), shown)
            self.assertNotIn(other_bin, shown)
            run.send("y")
            rc, buf = run.finish()
        finally:
            os.environ["PATH"] = old
        self.assertEqual(rc, 0, buf)
        used = {e[0] for e in self.log_lines()}
        self.assertEqual(used, {os.path.join(self.bin, "codex")})


@unittest.skipUnless(HAVE_TMUX, "tmux not installed")
class FreshnessTests(ApplyBase):

    def changed_variants(self):
        return {
            "cwd": (F.live_dialog(self.SCRIPT, prefix=self.SCRIPT), self.other),
            "environment": (F.live_dialog(self.SCRIPT, "sandbox", prefix=self.SCRIPT), None),
            "script": (F.live_dialog("git status --porcelain", prefix="git status --porcelain"), None),
            "resolved": (F.resolved_dialog(self.SCRIPT), None),
        }

    def test_changed_before_prompt_needs_confirm(self):
        self.live()
        argv = self.handoff()
        live = F.live_dialog(self.SCRIPT, prefix=self.SCRIPT)
        for name, (text, cwd) in self.changed_variants().items():
            with self.subTest(name):
                if os.path.exists(self.dest):
                    os.unlink(self.dest)
                self.swap(text, cwd)
                run = self.apply(argv)
                shown = run.expect("Type confirm")
                self.assertIn("Original approval command:  $ git status --short", shown)
                run.send("y")
                rc, buf = run.finish()
                self.assertEqual((rc, outcome(buf)), (4, "APPLY_DECLINED"), buf)
                self.assertIsNone(self.read())
                run = self.apply(argv)
                run.expect("Type confirm")
                run.send("confirm")
                rc, buf = run.finish()
                self.assertEqual((rc, outcome(buf)), (0, f"APPLIED:{self.dest}"), buf)
                self.swap(live)

    def test_change_while_waiting_for_the_answer(self):
        self.live()
        argv = self.handoff()
        for second, want in (("n", "APPLY_DECLINED"), ("confirm", f"APPLIED:{self.dest}")):
            with self.subTest(second):
                if os.path.exists(self.dest):
                    os.unlink(self.dest)
                self.swap(F.live_dialog(self.SCRIPT, prefix=self.SCRIPT))
                run = self.apply(argv)
                run.expect("Type y to save")
                self.swap(F.resolved_dialog(self.SCRIPT))
                run.send("y")
                shown = run.expect("Type confirm")
                self.assertIn("changed while you were answering", shown)
                self.assertIsNone(self.read(), "nothing is written before the re-prompt")
                run.send(second)
                rc, buf = run.finish()
                self.assertEqual(outcome(buf), want, buf)

    def test_unreadable_context_from_handoff_reaches_confirm(self):
        # The real handoff -> apply path: an Environment the dialog does not
        # show is carried as an explicit empty value, and apply must treat it
        # as unverifiable (typed confirm), not refuse it as missing evidence.
        self.live(environment=None)
        argv = self.handoff()
        self.assertEqual(argv[argv.index("--environment") + 1], "")
        run = self.apply(argv)
        shown = run.expect("Type confirm")
        self.assertIn("environment unknown", shown)
        run.send("y")
        rc, buf = run.finish()
        self.assertEqual((rc, outcome(buf)), (4, "APPLY_DECLINED"), buf)
        self.assertIsNone(self.read())
        run = self.apply(argv)
        run.expect("Type confirm")
        run.send("confirm")
        rc, buf = run.finish()
        self.assertEqual((rc, outcome(buf)), (0, f"APPLIED:{self.dest}"), buf)
        # Omitting the argument altogether is still missing evidence.
        i = argv.index("--environment")
        self.assertEqual(self.apply(argv[:i] + argv[i + 2:]).finish()[0], 3)

    def test_unknown_cwd_is_unverifiable(self):
        class A:
            pane_socket, pane_cwd, environment, script_sha = "/s", "/p", "local", "x"
        cur = {"APPROVAL": "LIVE", "DETAIL": "footer_live", "PANE_SOCKET": "/s",
               "PANE_CWD": None, "ENVIRONMENT": "local", "SCRIPT_SHA": "x"}
        self.assertEqual(S.freshness(A, cur)[0], "unverifiable")
        A.pane_cwd = ""
        self.assertEqual(S.freshness(A, dict(cur, PANE_CWD="/p"))[0], "unverifiable")
        A.pane_cwd = "/p"
        self.assertEqual(S.freshness(A, dict(cur, PANE_CWD="/p"))[0], "match")

    def test_original_compound_command_shown_after_dialog_closed(self):
        script = "git add . && git status --short"
        self.live(script)
        argv = self.handoff(command=["git", "status", "--short"])
        self.swap(F.resolved_dialog(script))
        run = self.apply(argv)
        shown = run.expect("Type confirm")
        self.assertIn(f"Original approval command:  $ {script}", shown)
        self.assertIn("This rule covers only: git status --short", shown)
        self.assertIn("NOT covered", shown)
        self.assertIn("Now: no approval on screen", shown)
        run.send("n")
        self.assertEqual(outcome(run.finish()[1]), "APPLY_DECLINED")


@unittest.skipUnless(HAVE_TMUX, "tmux not installed")
class DestinationTests(ApplyBase):

    SCRIPT = "/usr/bin/git status --short"
    PATTERN = ["/usr/bin/git", "status"]
    NM = ["/usr/bin/git", "push"]
    ADM = ["/usr/bin/git", "status", "--porcelain"]

    def setUp(self):
        super().setUp()
        self.home_a = os.path.join(self.tmp, "home_a")
        self.home_b = os.path.join(self.tmp, "home_b")
        self.dest_a = os.path.join(self.home_a, "rules", "aitask_shadow.rules")
        self.dest_b = os.path.join(self.home_b, "rules", "aitask_shadow.rules")

    def user_handoff(self):
        self.live()
        return self.handoff(scope="user", env=dict(self.env, CODEX_HOME=self.home_a),
                            command=["/usr/bin/git", "status", "--short"],
                            match=["/usr/bin/git", "status", "--short"])

    def run_b(self, argv, answers, expect_after=()):
        run = self.apply(argv, env=dict(self.env, CODEX_HOME=self.home_b))
        run.expect("Type use-current")
        for i, a in enumerate(answers):
            run.send(a)
            if i < len(expect_after):
                run.expect(expect_after[i])
        return run.finish()

    def test_mismatch_requires_choice_and_full_confirmation(self):
        argv = self.user_handoff()
        self.assertIn(self.dest_a, argv)
        rc, buf = self.run_b(argv, ["y"])
        self.assertEqual((rc, outcome(buf)), (4, "APPLY_DECLINED:dest_mismatch"), buf)
        self.assertNotIn("Save this rule", buf)
        rc, buf = self.run_b(argv, ["use-current", "n"], ["Type y to save"])
        self.assertEqual(outcome(buf), "APPLY_DECLINED", "use-current alone writes nothing")
        self.assertEqual((self.read(self.dest_a), self.read(self.dest_b)), (None, None))
        rc, buf = self.run_b(argv, ["use-current", "y"], ["Type y to save"])
        self.assertEqual((rc, outcome(buf)), (0, f"APPLIED:{self.dest_b}"), buf)
        self.assertIsNone(self.read(self.dest_a))

    def test_matching_environment_writes_previewed_path(self):
        argv = self.user_handoff()
        run = self.apply(argv, env=dict(self.env, CODEX_HOME=self.home_a))
        run.expect("Type y to save")
        run.send("y")
        rc, buf = run.finish()
        self.assertEqual(outcome(buf), f"APPLIED:{self.dest_a}", buf)

    def test_combined_destination_and_dialog_change(self):
        argv = self.user_handoff()
        self.swap(F.resolved_dialog(self.SCRIPT))
        rc, buf = self.run_b(argv, ["use-current", "y"], ["Type confirm"])
        self.assertEqual(outcome(buf), "APPLY_DECLINED", buf)
        self.assertEqual((self.read(self.dest_a), self.read(self.dest_b)), (None, None))
        rc, buf = self.run_b(argv, ["nope"])
        self.assertEqual(outcome(buf), "APPLY_DECLINED:dest_mismatch")
        self.assertNotIn("Type confirm", buf)
        rc, buf = self.run_b(argv, ["use-current", "confirm"], ["Type confirm"])
        self.assertEqual((rc, outcome(buf)), (0, f"APPLIED:{self.dest_b}"), buf)
        self.assertIsNone(self.read(self.dest_a))


class PhysicalDestinationTests(ApplyBase):
    """A project save must not land in the user-wide rules directory (or
    anywhere else) through a symlink: that would skip the user-scope checks."""

    def user_rules(self):
        return os.path.join(self.codex_home, "rules", "aitask_shadow.rules")

    def link_project_rules_to_user(self):
        os.makedirs(os.path.join(self.codex_home, "rules"), exist_ok=True)
        os.makedirs(os.path.join(self.proj, ".codex"), exist_ok=True)
        os.symlink(os.path.join(self.codex_home, "rules"), os.path.join(self.proj, ".codex", "rules"))

    def raw_handoff(self, env=None):
        r = subprocess.run([sys.executable, MODULE, "handoff", "--scope", "project", "--source", "live",
                            "--pattern", json.dumps(self.PATTERN),
                            "--match", json.dumps(["git", "status", "--short"]),
                            "--not-match", json.dumps(self.NM), "--admitted", json.dumps(self.ADM),
                            "--project-dir", self.proj, "--bound-pane", self.tm.pane],
                           env=env or self.env, cwd=self.proj, capture_output=True, text=True,
                           timeout=120)
        return r.stdout

    def test_handoff_refuses_symlinked_project_rules_dir(self):
        self.live()
        self.link_project_rules_to_user()
        out = self.raw_handoff()
        self.assertIn("HANDOFF_REFUSED:dest_not_project_rules_dir", out)
        self.assertNotIn("APPLY_COMMAND:", out)

    def test_handoff_refuses_project_dir_that_is_codex_home(self):
        self.live()
        out = self.raw_handoff(env=dict(self.env, CODEX_HOME=os.path.join(self.proj, ".codex")))
        self.assertIn("HANDOFF_REFUSED:project_rules_dir_is_user_rules_dir", out)

    def test_apply_refuses_symlink_created_after_handoff(self):
        self.live()
        argv = self.handoff()
        self.link_project_rules_to_user()
        rc, buf = self.apply(argv).finish()
        self.assertEqual((rc, outcome(buf)), (3, "APPLY_REFUSED:dest_not_project_rules_dir"), buf)
        self.assertFalse(os.path.exists(self.user_rules()), "no user-wide rule was created")

    def test_apply_refuses_symlink_swapped_in_while_answering(self):
        self.live()
        argv = self.handoff()
        run = self.apply(argv)
        run.expect("Type y to save")
        self.link_project_rules_to_user()
        run.send("y")
        rc, buf = run.finish()
        self.assertEqual((rc, outcome(buf)), (3, "APPLY_REFUSED:dest_not_project_rules_dir"), buf)
        self.assertFalse(os.path.exists(self.user_rules()), "no user-wide rule was created")

    def test_apply_refuses_symlinked_rules_file(self):
        self.live()
        argv = self.handoff()
        os.makedirs(os.path.dirname(self.dest))
        target = os.path.join(self.tmp, "elsewhere.rules")
        with open(target, "w") as f:
            f.write("# elsewhere\n")
        os.symlink(target, self.dest)
        rc, buf = self.apply(argv).finish()
        self.assertEqual((rc, outcome(buf)), (3, "APPLY_REFUSED:dest_is_symlink"), buf)
        with open(target) as f:
            self.assertEqual(f.read(), "# elsewhere\n")
        self.assertTrue(os.path.islink(self.dest))


    def test_symlinked_lock_file_is_a_structured_refusal(self):
        self.live()
        argv = self.handoff()
        rules_dir = os.path.dirname(self.dest)
        os.makedirs(rules_dir)
        target = os.path.join(self.tmp, "lock_target")
        os.symlink(target, os.path.join(rules_dir, ".aitask_shadow.rules.lock"))
        run = self.apply(argv)
        run.expect("Type y to save")
        run.send("y")
        rc, buf = run.finish()
        self.assertEqual((rc, outcome(buf)), (3, "APPLY_REFUSED:lock_is_symlink"), buf)
        self.assertNotIn("Traceback", buf)
        self.assertFalse(os.path.exists(self.dest))
        self.assertFalse(os.path.exists(target), "the symlink was not followed")


class EvidenceTests(ApplyBase):

    def user_argv(self):
        env = {k: v for k, v in self.env.items() if k not in ("AITASKS_TMUX_SOCKET", "TMUX_TMPDIR")}
        return self.handoff(source="user", command=["/usr/bin/git", "status"],
                            pattern=["/usr/bin/git", "status"], env=env,
                            match=["/usr/bin/git", "status"],
                            admitted=["/usr/bin/git", "status", "--short"]), env

    def refused(self, argv, env=None):
        run = self.apply(argv, env=env)
        rc, buf = run.finish()
        self.assertEqual(rc, 3, buf)
        return outcome(buf)

    def test_user_confirmed_command_without_pane(self):
        argv, env = self.user_argv()
        self.assertNotIn("--pane", argv)
        run = self.apply(argv, env=env)
        shown = run.expect("Type confirm")
        self.assertIn("Command you supplied: /usr/bin/git status", shown)
        run.send("confirm")
        rc, buf = run.finish()
        self.assertEqual((rc, outcome(buf)), (0, f"APPLIED:{self.dest}"), buf)

    def test_user_source_with_pane_evidence_refused(self):
        argv, env = self.user_argv()
        for extra in (["--pane", "%1"], ["--script", "git status"]):
            self.assertTrue(self.refused(argv + extra, env).startswith(
                "APPLY_REFUSED:inconsistent_evidence:pane_evidence_with_source_user"))
        self.assertIsNone(self.read())

    @unittest.skipUnless(HAVE_TMUX, "tmux not installed")
    def test_live_evidence_must_be_consistent(self):
        self.live()
        argv = self.handoff()

        def with_value(flag, value, base=None):
            out = list(base or argv)
            out[out.index(flag) + 1] = value
            return out

        i = argv.index("--script")
        cases = {
            "missing_live_evidence:script": argv[:i] + argv[i + 2:],
            "script_sha_mismatch": with_value("--script", "git status --porcelain"),
            "command_not_in_script": with_value("--command", '["git","status","-s"]'),
            "pattern_not_prefix_of_command": with_value(
                "--pattern", '["git","log"]', with_value(
                    "--match", '["git","log"]', with_value("--admitted", '["git","log","-p"]'))),
        }
        for why, bad in cases.items():
            self.assertEqual(self.refused(bad), f"APPLY_REFUSED:inconsistent_evidence:{why}", why)
        self.assertIsNone(self.read())

    def test_refusals_leave_file_untouched(self):
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest, "w") as f:
            f.write("# keep\n")
        argv, env = self.user_argv()

        def with_value(flag, value, base):
            out = list(base)
            out[out.index(flag) + 1] = value
            return out

        bare = with_value("--pattern", '["git","status"]', with_value("--command", '["git","status"]',
                          with_value("--match", '["git","status"]', with_value(
                              "--admitted", '["git","status","--short"]', with_value("--scope", "user", argv)))))
        self.assertEqual(self.refused(bare, env), "APPLY_REFUSED:user_scope_withheld:program_depends_on_path")
        launcher = with_value("--pattern", '["/usr/bin/env","git"]', with_value(
            "--command", '["/usr/bin/env","git","status"]', with_value(
                "--match", '["/usr/bin/env","git","status"]', with_value(
                    "--admitted", '["/usr/bin/env","git","log"]', argv))))
        self.assertEqual(self.refused(launcher, env), "APPLY_REFUSED:generic_launcher:env")
        self.assertEqual(self.read(), b"# keep\n")


def _write_worker(dest, rule, codex, match, nolock):
    if nolock:
        S._lock = lambda fd: None
    print(S.write_rule_locked(dest, rule, ["test"], codex, [match]), flush=True)


class ConcurrencyTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.codex = write_stub_codex(os.path.join(self.tmp, "bin"))
        self.dest = os.path.join(self.tmp, "rules", "aitask_shadow.rules")
        os.environ["STUB_CODEX_SLEEP"] = "1"
        self.addCleanup(os.environ.pop, "STUB_CODEX_SLEEP", None)

    def race(self, nolock):
        rules = [S.render_rule([f"/usr/bin/tool{i}", "run"], "t", [[f"/usr/bin/tool{i}", "run"]],
                               [[f"/usr/bin/tool{i}", "stop"]]) for i in (1, 2)]
        ctx = multiprocessing.get_context("fork")
        procs = [ctx.Process(target=_write_worker,
                             args=(self.dest, r, self.codex, [f"/usr/bin/tool{i}", "run"], nolock))
                 for i, r in zip((1, 2), rules)]
        for p in procs:
            p.start()
        for p in procs:
            p.join(60)
        with open(self.dest) as f:
            body = f.read()
        return [r in body for r in rules]

    def test_both_rules_survive_under_the_lock(self):
        self.assertEqual(self.race(nolock=False), [True, True])

    def test_pre_fix_control_without_lock_loses_one(self):
        self.assertEqual(sorted(self.race(nolock=True)), [False, True],
                         "without the lock both writers read the same base and one rule is lost")


if __name__ == "__main__":
    unittest.main()
