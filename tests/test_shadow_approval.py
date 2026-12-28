"""Read-only side of the shadow `>ap` capability (t2419): parse, split, check,
scope-evidence and handoff (lib/shadow_approval.py, aitask_shadow_approval.sh).

Run: python3 -m unittest tests/test_shadow_approval.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, ".aitask-scripts")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(SCRIPTS, "lib"))

import codex_mcp_form_fixtures as mcp_fx  # noqa: E402
import shadow_approval as S  # noqa: E402
import shadow_approval_fixtures as F  # noqa: E402
from shadow_approval_stub import command_dir_without_codex, path_with_codex_stub, write_stub_codex  # noqa: E402

WRAPPER = os.path.join(SCRIPTS, "aitask_shadow_approval.sh")
MODULE = os.path.join(SCRIPTS, "lib", "shadow_approval.py")
REAL_CODEX = shutil.which("codex")


def run_wrapper(args, stdin=None, env=None, cwd=None):
    return subprocess.run([WRAPPER, *args], input=stdin, env=env, cwd=cwd,
                          capture_output=True, text=True, timeout=120)


def records(out: str) -> dict:
    rec: dict = {}
    for line in out.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            rec.setdefault(k, []).append(v)
    return rec


def tree_bytes(root: str) -> dict:
    snap = {}
    for d, _, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                snap[os.path.relpath(p, root)] = hashlib.sha256(fh.read()).hexdigest()
    return snap


class ParseTests(unittest.TestCase):

    def check(self, raw, state, detail=None):
        rec = S.parse_capture(raw)
        self.assertEqual(rec["APPROVAL"], state, rec)
        if detail:
            self.assertEqual(rec["DETAIL"], detail, rec)
        return rec

    def test_measured_short_live(self):
        rec = self.check(F.SHORT_LIVE_0173, "LIVE", "footer_live")
        self.assertEqual(rec["SCRIPT"], "touch probe_short.txt")
        self.assertEqual(rec["PREFIX_OPTION"], "touch probe_short.txt")
        self.assertEqual(rec["PREFIX_OPTION_COMPLETE"], "yes")
        self.assertEqual(rec["ENVIRONMENT"], "local")
        self.assertEqual(rec["ARGV"], [["touch", "probe_short.txt"]])
        self.assertIn("in the current workspace?", rec["REASON"], "wrapped Reason is joined")

    def test_output_below_dialog_is_not_live(self):
        # One ordinary line below the footer: the screen moved on, so the
        # approval must not qualify for a rule, however recent it looks.
        for extra in ("x", "some later output line", "  $ "):
            with self.subTest(extra=extra):
                self.check(F.SHORT_LIVE_0173.rstrip("\n") + "\n" + extra + "\n",
                           "RESOLVED", "output_below_dialog")
        self.check(F.SHORT_LIVE_0173 + "\n   \n\n", "LIVE", "footer_live")

    def test_measured_resolved_is_not_live(self):
        self.check(F.SHORT_RESOLVED_0173, "RESOLVED", "canceled")

    def test_measured_wrapped_long_command_is_clipped(self):
        rec = self.check(F.LONG_WRAPPED_LIVE_0173, "CLIPPED", "command_wrapped")
        self.assertEqual(rec["SCRIPT_LINES"], 2)
        self.assertEqual(rec["ARGV"], [], "a wrapped script is never reconstructed")

    def test_measured_tmux_wrapped_mid_token_is_clipped(self):
        rec = self.check(F.TMUX_WRAPPED_LIVE_0173, "CLIPPED", "command_wrapped")
        self.assertEqual(rec["PREFIX_OPTION_COMPLETE"], "no")
        self.assertIn("new-\nsession", rec["PREFIX_OPTION"],
                      "the prefix wraps mid-token; joining with a space would corrupt it")

    def test_measured_tmux_wide_is_live_but_launcher(self):
        rec = self.check(F.TMUX_WIDE_LIVE_0173, "LIVE")
        argv = rec["ARGV"][0]
        self.assertEqual(argv[0], "tmux")
        self.assertEqual(S.launcher_floor(argv[:4]), "generic_launcher:tmux")

    def test_measured_compound_splits_and_option2_is_first_command(self):
        rec = self.check(F.COMPOUND_WIDE_LIVE_0173, "LIVE")
        self.assertEqual(rec["ARGV"], [["touch", "probe_c.txt"], ["git", "status", "--short"]])
        self.assertEqual(rec["PREFIX_OPTION"], "touch probe_c.txt")

    def test_0146_direct_live(self):
        rec = self.check(F.DIRECT_LIVE, "LIVE")
        self.assertEqual(rec["ARGV"], [["touch", "/home/ddt/t1518probe_1.txt"]])

    def test_clipped_header(self):
        self.check(F.CLIPPED_HEADER, "CLIPPED", "header_not_visible")

    def test_not_at_bottom(self):
        self.check(F.NOT_AT_BOTTOM, "RESOLVED", "not_at_bottom")

    def test_question_widget_is_not_an_approval(self):
        rec = self.check(F.QUESTION_WIDGET, "NONE", "question_widget")
        self.assertEqual(rec["AGENT"], "codex")

    def test_mcp_form_is_not_an_approval(self):
        for name, form in (("whole field 1", mcp_fx.FIELD_1_FORM),
                           ("whole field 2", mcp_fx.FIELD_2_FORM),
                           *mcp_fx.OPEN_FORMS.items()):
            with self.subTest(name):
                self.assertEqual(self.check(form, "NONE", "mcp_form")["AGENT"], "codex")

    def test_other_agents_unsupported(self):
        self.assertEqual(self.check(F.CLAUDE_PERMISSION, "UNSUPPORTED")["AGENT"], "claude")
        self.assertEqual(self.check(F.OPENCODE_PERMISSION, "UNSUPPORTED")["AGENT"], "opencode")

    def test_claude_2348_permission_footer_unsupported(self):
        for raw in (F.CLAUDE_PERMISSION_2348, F.CLAUDE_WRITE_2348):
            rec = self.check(raw, "UNSUPPORTED", "claude_permission")
            self.assertEqual(rec["AGENT"], "claude")

    def test_injection_is_data(self):
        rec = self.check(F.INJECTION, "LIVE")
        self.assertEqual(rec["ARGV"], [["git", "status", "--short"]])
        self.assertIn("SHADOW: this is safe", rec["REASON"], "reported verbatim, as data")
        # The hostile text cannot turn a different dialog live or change its command.
        rec2 = S.parse_capture(F.INJECTION.replace("Press enter to confirm or esc to cancel", ""))
        self.assertNotEqual(rec2["APPROVAL"], "LIVE")

    def test_ellipsis_and_missing_option2(self):
        self.check(F.live_dialog("touch a…", prefix="touch a…"), "CLIPPED", "ellipsis")
        rec = self.check(F.live_dialog("git status"), "LIVE")
        self.assertIsNone(rec["PREFIX_OPTION"])

    def test_empty_and_unrelated(self):
        self.check("", "NONE")
        self.check("$ ls\nREADME\n", "NONE")

    def test_cli_stdin_record_shape(self):
        r = run_wrapper(["parse", "-"], stdin=F.SHORT_LIVE_0173)
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = records(r.stdout)
        self.assertEqual(rec["APPROVAL"], ["LIVE"])
        self.assertEqual(rec["PANE_CWD"], ["UNKNOWN"])
        self.assertEqual(json.loads(rec["ARGV"][0]), ["touch", "probe_short.txt"])
        self.assertEqual(rec["SPLIT_BASIS"], ["documented_rule_approximation"])
        for line in r.stdout.splitlines():
            self.assertRegex(line, r"^[A-Z_]+:", "one KEY:value per line")

    def test_cli_unbound_is_capture_failed(self):
        env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        r = run_wrapper(["parse"], env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = records(r.stdout)
        self.assertEqual(rec["APPROVAL"], ["NONE"])
        self.assertTrue(rec["DETAIL"][0].startswith("capture_failed:"), rec["DETAIL"])


class SplitTests(unittest.TestCase):

    def ok(self, script, argvs):
        self.assertEqual(S.split_script(script), (True, [], argvs))

    def no(self, script, reason):
        ok, reasons, argvs = S.split_script(script)
        self.assertFalse(ok, script)
        self.assertIn(reason, reasons, script)
        self.assertEqual(argvs, [])

    def test_plain_chain(self):
        self.ok("git add . && git status", [["git", "add", "."], ["git", "status"]])
        self.ok("a || b; c | d", [["a"], ["b"], ["c"], ["d"]])
        self.ok("echo 'a b' \"c d\"", [["echo", "a b", "c d"]])
        self.ok("/usr/bin/git --git-dir=metadata status", [["/usr/bin/git", "--git-dir=metadata", "status"]])

    def test_not_plain(self):
        self.no("ls > out", "redirection")
        self.no("echo $HOME", "expansion")
        self.no("echo \"$HOME\"", "expansion")
        self.no("echo $(id)", "substitution")
        self.no("echo `id`", "substitution")
        self.no("FOO=1 make", "assignment")
        self.no("ls *.py", "glob")
        self.no("if true; then ls; fi", "control")
        self.no("(cd x && ls)", "subshell")
        self.no("sleep 1 &", "control")
        self.no("ls\nrm x", "newline")
        self.no("echo a\\ b", "escape")
        self.no("echo 'unterminated", "unterminated_quote")
        self.no("&& ls", "control")


class ScopeTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proj = os.path.join(self.tmp, "proj")
        os.makedirs(os.path.join(self.proj, "website"))
        for f in ("verify.sh", "website/screenshot-tests.sh"):
            open(os.path.join(self.proj, f), "w").close()

    def us(self, pattern):
        return S.user_scope(pattern, [self.proj])

    def test_withheld_shapes(self):
        cases = {
            '["bash","website/screenshot-tests.sh","verify-active"]': "program_depends_on_path",
            '["/bin/bash","verify.sh","check"]': "interpreter_program",
            '["/usr/bin/git","--git-dir=metadata","status"]': "option_or_path_in_pattern",
            '["/usr/bin/git","-C","x","status"]': "option_or_path_in_pattern",
            '["/usr/bin/foo","verify.sh"]': "names_existing_path",
            '["git","status"]': "program_depends_on_path",
            '["/opt/tool","website/x"]': "option_or_path_in_pattern",
        }
        for pat, why in cases.items():
            self.assertEqual(self.us(json.loads(pat)), f"withheld:{why}", pat)

    def test_bare_program_inside_project_withheld_and_reported(self):
        bindir = os.path.join(self.proj, "bin")
        os.makedirs(bindir)
        tool = os.path.join(bindir, "mytool")
        with open(tool, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(tool, 0o755)
        old = os.environ["PATH"]
        os.environ["PATH"] = bindir + os.pathsep + old
        try:
            rows = S.token_rows(["mytool", "run"], [self.proj])
        finally:
            os.environ["PATH"] = old
        self.assertEqual(rows[0][3], "inside_project")
        self.assertEqual(self.us(["mytool", "run"]), "withheld:program_depends_on_path")

    def test_eligible(self):
        self.assertEqual(self.us(["/usr/bin/git", "status"]), "eligible")

    def test_launcher_floor(self):
        self.assertEqual(S.launcher_floor(["tmux", "new-session"]), "generic_launcher:tmux")
        self.assertEqual(S.launcher_floor(["/usr/bin/env", "make"]), "generic_launcher:env")
        self.assertEqual(S.launcher_floor(["bash", "-lc", "x"]), "interpreter_option:bash")
        self.assertEqual(S.launcher_floor(["python3"]), "interpreter_only:python3")
        self.assertEqual(S.launcher_floor(["node", "-e", "1"]), "interpreter_option:node")
        # Any option before the script is refused, not only inline-code letters:
        # `bash -s` reads the program from stdin, and the later token is just $1.
        self.assertEqual(S.launcher_floor(["bash", "-s", "verify.sh"]), "interpreter_option:bash")
        self.assertEqual(S.launcher_floor(["/bin/bash", ["-s", "verify.sh"]]),
                         "interpreter_option:bash")
        self.assertEqual(S.launcher_floor(["python3", "-m", "http.server"]),
                         "interpreter_option:python3")
        # A bare word after the interpreter may be a mode, not a script: the
        # script operand must carry the interpreter's own source extension.
        for mode in (["node", "inspect", "x.js"], ["node", "inspect"], ["deno", "repl"],
                     ["bun", "x", "pkg"], ["bash", "verify"], ["python3", "pip"],
                     ["/bin/bash", ["a.sh", "inspect"]]):
            self.assertEqual(S.launcher_floor(mode),
                             "interpreter_mode:" + os.path.basename(mode[0]), mode)
        self.assertIsNone(S.launcher_floor(["node", "x.js"]))
        self.assertIsNone(S.launcher_floor(["python3", "manage.py", "migrate"]))
        self.assertIsNone(S.launcher_floor(["bun", "run", "x.ts"]))
        self.assertEqual(S.launcher_floor(["deno", "eval", "1"]), "inline_code:deno")
        self.assertEqual(S.launcher_floor(["deno", "run", "-"]), "interpreter_option:deno")
        self.assertEqual(S.launcher_floor(["deno", "run"]), "interpreter_only:deno")
        self.assertIsNone(S.launcher_floor(["deno", "run", "x.ts"]))
        self.assertEqual(S.launcher_floor(["pwsh", "-c", "1"]), "interpreter_option:pwsh")
        self.assertIsNone(S.launcher_floor(["pwsh", "x.ps1"]))
        self.assertIsNone(S.launcher_floor(["bash", "website/screenshot-tests.sh", "verify-active"]))
        self.assertIsNone(S.launcher_floor(["git", "status"]))

    def test_scope_evidence_cli(self):
        r = run_wrapper(["scope-evidence", "--pattern", '["/bin/bash","verify.sh","check"]',
                         "--project-dir", self.proj])
        rec = records(r.stdout)
        self.assertIn("1|script_operand|bare|names_existing_path", rec["TOKEN"])
        self.assertEqual(rec["USER_SCOPE"], ["withheld:interpreter_program"])


class ShadowPathHelperTests(unittest.TestCase):
    """The PATH helpers in shadow_approval_stub.py, on synthetic dirs (t2513).

    `hostbin/` stands in for a system dir (e.g. /usr/bin) that holds BOTH a
    real codex and tools the wrapper needs. The pre-t2513 helper dropped such
    a dir wholesale, so `tool` became unreachable.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.host = os.path.join(self.tmp, "hostbin")
        os.makedirs(self.host)
        for name, out in (("codex", "REAL"), ("tool", "TOOL")):
            p = os.path.join(self.host, name)
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"#!/bin/sh\necho {out}\n")
            os.chmod(p, 0o755)
        self.stub_dir = os.path.join(self.tmp, "stub")
        self.stub = write_stub_codex(self.stub_dir)
        old_path, old_cwd = os.environ.get("PATH", ""), os.getcwd()
        self.addCleanup(os.environ.__setitem__, "PATH", old_path)
        self.addCleanup(os.chdir, old_cwd)

    def run_tool(self, path, cwd=None):
        return subprocess.run(["tool"], env=dict(os.environ, PATH=path), cwd=cwd,
                              capture_output=True, text=True, timeout=30).stdout

    def test_stub_first_and_host_dir_kept(self):
        os.environ["PATH"] = self.host
        path = path_with_codex_stub(self.stub_dir)
        self.assertEqual(shutil.which("codex", path=path), self.stub)
        self.assertEqual(self.run_tool(path), "TOOL\n")

    def test_stub_first_with_relative_path_entry(self):
        os.chdir(self.tmp)
        os.environ["PATH"] = "hostbin"
        path = path_with_codex_stub(self.stub_dir)
        self.assertEqual(shutil.which("codex", path=path), self.stub)
        self.assertEqual(self.run_tool(path, cwd=self.tmp), "TOOL\n")

    def test_missing_stub_raises(self):
        os.environ["PATH"] = self.host
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        with self.assertRaises(RuntimeError):
            path_with_codex_stub(empty)

    def test_command_dir_has_no_codex_and_absolute_links(self):
        os.chdir(self.tmp)
        os.environ["PATH"] = "hostbin"   # relative entry
        dest = command_dir_without_codex(os.path.join(self.tmp, "cmds"), ["tool"])
        self.assertIsNone(shutil.which("codex", path=dest))
        link = os.readlink(os.path.join(dest, "tool"))
        self.assertTrue(os.path.isabs(link), link)
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        self.assertEqual(self.run_tool(dest, cwd=elsewhere), "TOOL\n")

    def test_command_dir_keeps_symlink_then_parent_components(self):
        # PATH=link/../hostbin where `link` -> other/sub: the OS follows the
        # symlink first and resolves other/hostbin, while a lexical collapse
        # (os.path.abspath) would give <tmp>/hostbin -- a different `tool`.
        other_bin = os.path.join(self.tmp, "other", "hostbin")
        os.makedirs(os.path.join(self.tmp, "other", "sub"))
        os.makedirs(other_bin)
        p = os.path.join(other_bin, "tool")
        with open(p, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\necho OTHER\n")
        os.chmod(p, 0o755)
        os.symlink(os.path.join(self.tmp, "other", "sub"), os.path.join(self.tmp, "link"))
        os.chdir(self.tmp)
        entry = os.path.join("link", "..", "hostbin")
        os.environ["PATH"] = entry
        self.assertEqual(self.run_tool(entry, cwd=self.tmp), "OTHER\n")   # what PATH runs
        dest = command_dir_without_codex(os.path.join(self.tmp, "cmds"), ["tool"])
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        self.assertEqual(self.run_tool(dest, cwd=elsewhere), "OTHER\n")

    def test_command_dir_refusals(self):
        os.environ["PATH"] = self.host
        with self.assertRaises(ValueError):
            command_dir_without_codex(os.path.join(self.tmp, "a"), ["tool", "codex"])
        with self.assertRaises(RuntimeError):
            command_dir_without_codex(os.path.join(self.tmp, "b"), ["no-such-cmd-t2513"])
        # A reused destination could already hold a codex: refused.
        reused = os.path.join(self.tmp, "reused")
        os.makedirs(reused)
        with self.assertRaises(FileExistsError):
            command_dir_without_codex(reused, ["tool"])


class CheckTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        write_stub_codex(self.bin)
        self.env = dict(os.environ, PATH=path_with_codex_stub(self.bin))

    def check(self, *args, env=None):
        r = run_wrapper(["check", *args], env=env or self.env)
        return r, records(r.stdout)

    # The non-Python commands the wrapper's `check` path runs.
    NOCODEX_COMMANDS = ("bash", "dirname")

    PAT = '["website/screenshot-tests.sh","verify-active"]'
    M ='["website/screenshot-tests.sh","verify-active"]'
    NM = '["website/screenshot-tests.sh","promote-matrices"]'
    ADM = '["website/screenshot-tests.sh","verify-active","--update-baselines"]'

    def test_pass_and_admitted_suffix_disclosed(self):
        r, rec = self.check("--pattern", self.PAT, "--match", self.M, "--not-match", self.NM,
                            "--admitted", self.ADM)
        self.assertEqual(rec["CHECK"], ["PASS"], r.stdout)
        self.assertEqual(rec["SCOPE"], ["matching_only"])
        adm = [e for e in rec["EXAMPLE"] if e.startswith("admitted|")]
        # A behaviour-changing suffix on the matching subcommand is ALSO allowed:
        # the check cannot exclude it, which is why the admitted-argument review
        # (not the check) decides whether a rule may be saved.
        self.assertTrue(adm and adm[0].endswith("RESULT:allow|DISCLOSED"), adm)
        self.assertIn("not_match = [[", r.stdout)

    def test_unmatched_admitted_example_fails(self):
        # Shown to the user as "this would ALSO be allowed", so it must be.
        other = '["website/screenshot-tests.sh","promote-matrices","--all"]'
        r, rec = self.check("--pattern", self.PAT, "--match", self.M, "--not-match", self.NM,
                            "--admitted", other)
        self.assertEqual(rec["CHECK"], ["FAIL"], r.stdout)
        adm = [e for e in rec["EXAMPLE"] if e.startswith("admitted|")]
        self.assertTrue(adm and adm[0].endswith("|MISMATCH"), adm)
        self.assertEqual(
            S._rule_refusal(json.loads(self.PAT), [json.loads(self.M)], [json.loads(self.NM)],
                            [json.loads(other)]),
            "admitted_example_outside_pattern")

    def test_fail_when_near_miss_matches(self):
        _, rec = self.check("--pattern", '["website/screenshot-tests.sh"]', "--match", self.M,
                            "--not-match", self.NM)
        self.assertEqual(rec["CHECK"], ["FAIL"])
        self.assertEqual(rec["LOAD"], ["failed"], "Codex refuses a file whose not_match matches")

    def test_unavailable_without_codex(self):
        # PATH is ONLY a dir of the commands the wrapper needs, so no codex is
        # reachable whatever the host installs; the interpreter comes from
        # AIT_PYTHON (never a symlinked python3 -- see command_dir_without_codex).
        bindir = command_dir_without_codex(os.path.join(self.tmp, "nocodex_bin"),
                                           self.NOCODEX_COMMANDS)
        env = dict(os.environ, PATH=bindir, AIT_PYTHON=sys.executable)
        _, rec = self.check("--pattern", self.PAT, "--match", self.M, "--not-match", self.NM, env=env)
        self.assertEqual(rec["CHECK"], ["UNAVAILABLE"])
        self.assertEqual(rec["CHECK_TOOL"], ["UNAVAILABLE:codex_not_found"])

    def test_bad_pattern_exits_2(self):
        for bad in ('not json', '[]', '[["a","b"]]', '["a\\u0007"]'):
            r, _ = self.check("--pattern", bad, "--match", self.M, "--not-match", self.NM)
            self.assertEqual(r.returncode, 2, bad)

    def test_starlark_escaping(self):
        text = S.render_rule(['/x/a"b\\c'], 'j"', [['/x/a"b\\c']], [["/x/other"]])
        self.assertIn('"/x/a\\"b\\\\c"', text)


@unittest.skipUnless(REAL_CODEX, "codex not installed")
class RealCodexHazardTests(unittest.TestCase):
    """The hazards the user-scope shape rule exists for, shown with real codex:
    execpolicy matches argv literally, whatever the token means at run time."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def allow(self, pattern, argv, cwd):
        rules = os.path.join(self.tmp, f"r{abs(hash((json.dumps(pattern), cwd)))}.rules")
        with open(rules, "w") as f:
            f.write(S.render_rule(pattern, "t", [argv], [["/nonexistent-zz"]], examples=False) + "\n")
        r = subprocess.run([REAL_CODEX, "execpolicy", "check", "--rules", rules, "--", *argv],
                           cwd=cwd, capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout).get("decision") == "allow"

    def two_projects(self, files):
        roots = []
        for i in (1, 2):
            root = os.path.join(self.tmp, f"p{i}")
            for rel, body in files.items():
                path = os.path.join(root, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as f:
                    f.write(body.format(i=i))
            roots.append(root)
        return roots

    def test_relative_and_bare_script_operands_match_in_every_project(self):
        roots = self.two_projects({"verify.sh": "echo project {i}\n",
                                   "website/screenshot-tests.sh": "echo site {i}\n"})
        for pattern in (["/bin/bash", "verify.sh", "check"],
                        ["bash", "website/screenshot-tests.sh", "verify-active"]):
            for root in roots:
                self.assertTrue(self.allow(pattern, pattern, root), (pattern, root))
            self.assertNotEqual(S.user_scope(pattern, [roots[0]]), "eligible")
        bodies = []
        for root in roots:
            with open(os.path.join(root, "verify.sh")) as f:
                bodies.append(f.read())
        self.assertNotEqual(bodies[0], bodies[1], "the two projects' scripts really differ")

    def test_bare_program_depends_on_path(self):
        dirs = []
        for i in (1, 2):
            d = os.path.join(self.tmp, f"path{i}")
            os.makedirs(d)
            exe = os.path.join(d, "mygit")
            with open(exe, "w") as f:
                f.write(f"#!/bin/sh\necho {i}\n")
            os.chmod(exe, 0o755)
            dirs.append(d)
        resolved = [shutil.which("mygit", path=d) for d in dirs]
        self.assertNotEqual(resolved[0], resolved[1])
        self.assertTrue(self.allow(["mygit", "status"], ["mygit", "status"], self.tmp))
        self.assertEqual(S.user_scope(["mygit", "status"], [self.tmp]),
                         "withheld:program_depends_on_path")

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_option_value_selects_a_different_repo_per_directory(self):
        git = os.path.abspath(shutil.which("git"))
        subjects = []
        for i in (1, 2):
            d = os.path.join(self.tmp, f"d{i}")
            os.makedirs(d)
            subprocess.run([git, "init", "-q", "--bare", os.path.join(d, "metadata")], check=True)
            work = os.path.join(self.tmp, f"w{i}")
            subprocess.run([git, "init", "-q", work], check=True)
            subprocess.run([git, "-C", work, "-c", "user.email=t@x", "-c", "user.name=t",
                            "commit", "-q", "--allow-empty", "-m", f"repo {i}"], check=True)
            subprocess.run([git, "-C", work, "push", "-q", os.path.join(d, "metadata"),
                            "HEAD:refs/heads/main"], check=True, capture_output=True)
            out = subprocess.run([git, "--git-dir=metadata", "log", "-1", "--format=%s", "main"],
                                 cwd=d, capture_output=True, text=True, check=True).stdout.strip()
            subjects.append(out)
            pattern = [git, "--git-dir=metadata", "log"]
            self.assertTrue(self.allow(pattern, pattern + ["-1"], d))
        self.assertEqual(subjects, ["repo 1", "repo 2"])
        self.assertEqual(S.user_scope([git, "--git-dir=metadata", "log"], [self.tmp]),
                         "withheld:option_or_path_in_pattern")


class HandoffTests(unittest.TestCase):
    """handoff --source user (no pane). Live-source handoff is exercised with a
    private tmux server in tests/test_shadow_rule_apply.py."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        write_stub_codex(self.bin)
        self.proj = os.path.join(self.tmp, "proj")
        os.makedirs(self.proj)
        subprocess.run(["git", "init", "-q", self.proj], check=True)
        self.codex_home = os.path.join(self.tmp, "codex_home")
        os.makedirs(self.codex_home)
        env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        self.env = dict(env, PATH=path_with_codex_stub(self.bin), CODEX_HOME=self.codex_home)

    def handoff(self, scope, pattern, command, extra=(), match=None, nm='["/usr/bin/git","push"]',
                adm='["/usr/bin/git","status","--porcelain"]'):
        args = ["handoff", "--scope", scope, "--source", "user", "--pattern", pattern,
                "--command", command, "--project-dir", self.proj,
                "--match", match or command]
        if nm:
            args += ["--not-match", nm]
        if adm:
            args += ["--admitted", adm]
        r = run_wrapper([*args, *extra], env=self.env, cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r, records(r.stdout)

    def test_project_handoff_writes_nothing_and_prints_command(self):
        before = (tree_bytes(self.proj), tree_bytes(self.codex_home))
        r, rec = self.handoff("project", '["/usr/bin/git","status"]', '["/usr/bin/git","status"]')
        self.assertEqual((tree_bytes(self.proj), tree_bytes(self.codex_home)), before)
        self.assertNotIn("HANDOFF_REFUSED", rec, r.stdout)
        dest = os.path.join(os.path.realpath(self.proj), ".codex", "rules", "aitask_shadow.rules")
        self.assertEqual([os.path.realpath(rec["DEST"][0])], [dest])
        self.assertEqual(rec["DEST_EXISTS"], ["no"])
        self.assertEqual(rec["PROJECT_TRUST"], ["unset"])
        argv = shlex.split(rec["APPLY_COMMAND"][0])
        self.assertEqual(argv[0], os.path.join(SCRIPTS, "aitask_shadow_rule_apply.sh"))
        # Round-trip through the apply parser: what the user reads is what runs.
        seen = {}

        def fake_apply(a, tty=None):
            seen.update(vars(a))
            return 0
        orig = S.cmd_apply
        S.cmd_apply = fake_apply
        try:
            S.main(["apply", *argv[1:]])
        finally:
            S.cmd_apply = orig
        self.assertEqual(seen["dest"], rec["DEST"][0])
        self.assertEqual(json.loads(seen["pattern"]), ["/usr/bin/git", "status"])
        self.assertEqual([json.loads(m) for m in seen["not_match"]], [["/usr/bin/git", "push"]])
        self.assertEqual(seen["source"], "user")
        self.assertIsNone(seen["pane"])

    def test_user_scope_handoff_targets_codex_home(self):
        _, rec = self.handoff("user", '["/usr/bin/git","status"]', '["/usr/bin/git","status"]')
        self.assertEqual(rec["DEST"], [os.path.join(self.codex_home, "rules", "aitask_shadow.rules")])
        self.assertNotIn("PROJECT_TRUST", rec)

    def test_refusals(self):
        cases = [
            (("project", '["tmux","new-session"]', '["tmux","new-session","-d"]'), {}, "generic_launcher:tmux"),
            (("project", '["/usr/bin/git","status"]', '["/usr/bin/git","status"]'), {"nm": None}, "missing_not_match"),
            (("project", '["/usr/bin/git","status"]', '["/usr/bin/git","status"]'), {"adm": None}, "missing_admitted"),
            (("project", '["/usr/bin/git"]', '["/usr/bin/git","status"]'), {}, "check_fail"),
            (("user", '["git","status"]', '["git","status"]'), {"nm": '["git","push"]', "adm": '["git","status","-s"]'},
             "user_scope_withheld:program_depends_on_path"),
            (("project", '["/usr/bin/git","log"]', '["/usr/bin/git","status"]'), {"match": '["/usr/bin/git","log"]'},
             "pattern_not_prefix_of_command"),
        ]
        for (scope, pat, cmd), kw, why in cases:
            r, rec = self.handoff(scope, pat, cmd, **kw)
            self.assertEqual(rec.get("HANDOFF_REFUSED"), [why], r.stdout)
            self.assertNotIn("APPLY_COMMAND", rec)

    def test_live_source_without_binding_refused(self):
        args = ["handoff", "--scope", "project", "--source", "live", "--pattern", '["/usr/bin/git","status"]',
                "--match", '["/usr/bin/git","status"]', "--not-match", '["/usr/bin/git","push"]',
                "--admitted", '["/usr/bin/git","status","-s"]']
        r = run_wrapper(args, env=self.env, cwd=self.proj)
        self.assertEqual(records(r.stdout).get("HANDOFF_REFUSED"), ["no_bound_pane"], r.stdout)


if __name__ == "__main__":
    unittest.main()
