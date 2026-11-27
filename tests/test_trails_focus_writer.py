"""The `ait trails` focus mailbox, tmux side (t1957_2): `agent_launch_utils`.

* **Server identity** — `pane_on_gateway_server(pane, tmux_env)` trusts a pane
  id only when the gateway server answering for it is the server `tmux_env`
  names (`#{socket_path}` vs the `$TMUX` socket, through symlinks): pane ids are
  per-server, so `%0` from the user's personal tmux names an unrelated pane on
  the ait server. Same rule as `current_tmux_session`, which now shares it.
* **Reads** — `read_trails_focus_request` tells "no request" (`""`) from "the
  read failed" (None) by the pane id the answer echoes; a missing pane is
  answered with rc 0 and nothing, so the rc alone cannot.
* **Parsing** — untrusted values: a malformed request still yields its id (so it
  is recorded and never retried) but no handle.
* **Writer** — `launch_or_focus_trails` targets ONE live receiver (first in
  window/pane order; dead-pid and non-pid stamps skipped), overwrites its
  request option and selects it; with none, a `trails` window running
  `./ait trails --trail <handle>` in argv form. Asserted on the argv the stubbed
  gateway receives — nothing reaches a real tmux server.

Run: bash tests/run_all_python_tests.sh
  or: ~/.aitask/venv/bin/python -m pytest tests/test_trails_focus_writer.py -q
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import agent_launch_utils as alu  # noqa: E402

HANDLE = "art:trail-alpha"
REQ = "0123456789abcdef0123456789abcdef"


class _Gateway:
    """A stubbed `_TMUX.run`: records argv, answers from a per-verb table."""

    def __init__(self, testcase):
        self.calls: list[list[str]] = []
        self.answers: dict[str, tuple[int, str]] = {}
        self.by_option: dict[str, tuple[int, str]] = {}
        p = patch.object(alu._TMUX, "run", self.run)
        p.start()
        testcase.addCleanup(p.stop)

    def run(self, args, timeout=5.0):
        self.calls.append(list(args))
        # A capability read names its option in the format string; an answer
        # keyed by that option wins over the per-verb one (t2335_3: a pane can
        # advertise one capability and not the other).
        for option, answer in self.by_option.items():
            if args[0] == "display-message" and option in args[-1]:
                return answer
        return self.answers.get(args[0], (0, ""))

    def verbs(self):
        return [c[0] for c in self.calls]


class ServerIdentityTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ait_t1957_2_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sock = self.tmp / "ait"
        self.sock.write_text("")
        self.gw = _Gateway(self)
        self.gw.answers["display-message"] = (0, f"{self.sock}\tprojA\n")

    def test_the_gateway_server_is_accepted(self):
        self.assertTrue(alu.pane_on_gateway_server("%3", f"{self.sock},1,0"))
        self.assertEqual(self.gw.calls, [[
            "display-message", "-p", "-t", "%3",
            "#{socket_path}\t#{session_name}"]])

    def test_the_same_socket_through_a_symlink_is_accepted(self):
        link = self.tmp / "link"
        link.symlink_to(self.tmp, target_is_directory=True)
        self.assertTrue(
            alu.pane_on_gateway_server("%3", f"{link / 'ait'},1,0"))

    def test_the_same_pane_id_on_another_server_is_refused(self):
        # The gateway HAS a `%3`; this process's $TMUX names another server.
        self.assertFalse(alu.pane_on_gateway_server(
            "%3", f"{self.tmp / 'default'},1,0"))

    def test_no_tmux_env_or_pane_refuses_without_probing(self):
        self.assertFalse(alu.pane_on_gateway_server("%3", ""))
        self.assertFalse(alu.pane_on_gateway_server("", f"{self.sock},1,0"))
        self.assertEqual(self.gw.calls, [])

    def test_failed_or_empty_answers_are_refused(self):
        for answer in ((1, ""), (-1, ""), (0, ""), (0, f"{self.sock}\t\n")):
            with self.subTest(answer=answer):
                self.gw.answers["display-message"] = answer
                self.assertFalse(
                    alu.pane_on_gateway_server("%3", f"{self.sock},1,0"))

    def test_current_tmux_session_keeps_its_answer(self):
        with patch.dict(os.environ, {"TMUX": f"{self.sock},1,0",
                                     "TMUX_PANE": "%3"}):
            self.assertEqual(alu.current_tmux_session(), "projA")
        with patch.dict(os.environ, {"TMUX": f"{self.tmp / 'x'},1,0",
                                     "TMUX_PANE": "%3"}):
            self.assertIsNone(alu.current_tmux_session())


class ReadAndParseTests(unittest.TestCase):

    def setUp(self):
        self.gw = _Gateway(self)

    def test_a_request_is_read_from_the_named_pane(self):
        self.gw.answers["display-message"] = (0, f"%4\t{REQ} {HANDLE}\n")
        self.assertEqual(alu.read_trails_focus_request("%4"),
                         f"{REQ} {HANDLE}")
        self.assertEqual(self.gw.calls, [[
            "display-message", "-p", "-t", "%4",
            "#{pane_id}\t#{@aitask_trails_focus}"]])

    def test_no_request_is_empty_not_a_failure(self):
        self.gw.answers["display-message"] = (0, "%4\t\n")
        self.assertEqual(alu.read_trails_focus_request("%4"), "")

    def test_a_missing_pane_or_failed_read_is_none(self):
        # tmux answers a missing pane with rc 0 and an empty line.
        for answer in ((0, "\n"), (0, ""), (1, ""), (-1, ""),
                       (0, f"%5\t{REQ} {HANDLE}\n")):
            with self.subTest(answer=answer):
                self.gw.answers["display-message"] = answer
                self.assertIsNone(alu.read_trails_focus_request("%4"))

    def test_parse(self):
        cases = {
            "": None,
            "   ": None,
            None: None,
            f"{REQ} {HANDLE}": (REQ, HANDLE),
            f"{REQ}  {HANDLE} ": (REQ, HANDLE),
            f"{REQ}": (REQ, None),
            f"{REQ} not-a-handle": (REQ, None),
            f"{REQ} art:Bad": (REQ, None),
            f"{REQ} {HANDLE} extra": (REQ, None),
            f"XYZ {HANDLE}": ("XYZ", None),
            f"{REQ.upper()} {HANDLE}": (REQ.upper(), None),
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(alu.parse_trails_focus_request(value),
                                 expected)

    def test_stamp_and_unstamp_argv(self):
        self.assertTrue(alu.mark_trails_receiver("%4"))
        self.assertTrue(alu.unmark_trails_receiver("%4"))
        self.assertEqual(self.gw.calls, [
            ["set-option", "-p", "-t", "%4", "@aitask_trails_app",
             str(os.getpid())],
            ["set-option", "-p", "-u", "-t", "%4", "@aitask_trails_app"]])
        self.gw.answers["set-option"] = (1, "")
        self.assertFalse(alu.mark_trails_receiver("%4"))


class LaunchOrFocusTrailsTests(unittest.TestCase):

    LIVE = str(os.getpid())

    def setUp(self):
        self.gw = _Gateway(self)
        self.root = Path("/srv/projB")
        dead = patch.object(alu, "_process_exists",
                            lambda pid: pid != 999_999)
        dead.start()
        self.addCleanup(dead.stop)

    def _panes(self, *rows):
        self.gw.answers["list-panes"] = (0, "".join(f"{r}\n" for r in rows))

    def _request_value(self):
        sets = [c for c in self.gw.calls if c[0] == "set-option"]
        self.assertEqual(len(sets), 1, self.gw.calls)
        self.assertEqual(sets[0][:5],
                         ["set-option", "-p", "-t", sets[0][3],
                          "@aitask_trails_focus"])
        return sets[0][3], sets[0][5]

    def test_one_receiver_gets_the_request_and_is_selected(self):
        self._panes("%1 @1 ", f"%2 @2 {self.LIVE}")
        self.assertEqual(
            alu.launch_or_focus_trails("projB", self.root, HANDLE),
            (True, None))
        self.assertEqual(self.gw.calls[0], [
            "list-panes", "-s", "-t", "=projB:",
            "-F", "#{pane_id} #{window_id} #{@aitask_trails_app}"])
        pane, value = self._request_value()
        self.assertEqual(pane, "%2")
        request_id, _, handle = value.partition(" ")
        self.assertRegex(request_id, r"^[0-9a-f]{32}$")
        self.assertEqual(handle, HANDLE)
        self.assertEqual(alu.parse_trails_focus_request(value),
                         (request_id, HANDLE))
        self.assertEqual(self.gw.calls[-2:], [["select-window", "-t", "@2"],
                                              ["select-pane", "-t", "%2"]])
        self.assertNotIn("new-window", self.gw.verbs())
        self.assertNotIn("switch-client", self.gw.verbs())

    def test_two_receivers_target_only_the_first(self):
        self._panes(f"%5 @3 {self.LIVE}", f"%6 @4 {self.LIVE}")
        alu.launch_or_focus_trails("projB", self.root, HANDLE)
        pane, _value = self._request_value()
        self.assertEqual(pane, "%5")
        self.assertNotIn("%6", [a for c in self.gw.calls for a in c])

    def test_each_request_carries_a_fresh_id(self):
        self._panes(f"%5 @3 {self.LIVE}")
        alu.launch_or_focus_trails("projB", self.root, HANDLE)
        _p, first = self._request_value()
        self.gw.calls.clear()
        alu.launch_or_focus_trails("projB", self.root, HANDLE)
        _p, second = self._request_value()
        self.assertNotEqual(first.split()[0], second.split()[0])

    def test_dead_and_unparseable_stamps_are_not_receivers(self):
        self._panes("%1 @1 999999", "%2 @1 garbage", "%3 @2 12:34",
                    f"%4 @2 {self.LIVE}")
        alu.launch_or_focus_trails("projB", self.root, HANDLE)
        pane, _value = self._request_value()
        self.assertEqual(pane, "%4")

    def test_malformed_and_out_of_range_stamps_are_skipped_safely(self):
        # `²` passes str.isdigit() but not int(); the huge one overflows the
        # C int os.kill() takes. Neither may raise — the lookup continues.
        stamps = ["²", "٣", "99999999999999999999", str(2**31), "0", "-5",
                  "+12"]
        for stamp in stamps:
            with self.subTest(stamp=stamp, then="next receiver"):
                self.gw.calls.clear()
                self._panes(f"%1 @1 {stamp}", f"%2 @2 {self.LIVE}")
                self.assertEqual(
                    alu.launch_or_focus_trails("projB", self.root, HANDLE),
                    (True, None))
                pane, _value = self._request_value()
                self.assertEqual(pane, "%2")
            with self.subTest(stamp=stamp, then="cold launch"):
                self.gw.calls.clear()
                self._panes(f"%1 @1 {stamp}")
                self.assertEqual(
                    alu.launch_or_focus_trails("projB", self.root, HANDLE),
                    (True, None))
                self.assertEqual(self.gw.verbs()[-1], "new-window")
                self.assertNotIn("set-option", self.gw.verbs())

    def test_no_receiver_opens_a_trails_window_in_argv_form(self):
        self._panes("%1 @1 ", "%2 @2 999999")
        self.assertEqual(
            alu.launch_or_focus_trails("projB", self.root, HANDLE),
            (True, None))
        self.assertEqual(self.gw.calls[-1], [
            "new-window", "-t", "=projB:", "-c", "/srv/projB", "-n", "trails",
            "./ait", "trails", "--trail", HANDLE])
        self.assertNotIn("set-option", self.gw.verbs())

    def test_a_malformed_handle_is_refused_before_tmux(self):
        for bad in ("", "trail", "art:", "art:a b", "art:x; rm -rf ~"):
            with self.subTest(bad=bad):
                ok, err = alu.launch_or_focus_trails("projB", self.root, bad)
                self.assertFalse(ok)
                self.assertIn("invalid trail handle", err)
        self.assertEqual(self.gw.calls, [])

    def test_tmux_failures_are_reported(self):
        cases = [("list-panes", "tmux list-panes failed"),
                 ("set-option", "tmux set-option failed"),
                 ("select-window", "tmux select-window failed"),
                 ("select-pane", "tmux select-pane failed")]
        for verb, message in cases:
            with self.subTest(verb=verb):
                self.gw.answers = {}
                self._panes(f"%5 @3 {self.LIVE}")
                self.gw.answers[verb] = (1, "")
                self.assertEqual(
                    alu.launch_or_focus_trails("projB", self.root, HANDLE),
                    (False, message))
        self.gw.answers = {}
        self._panes()
        self.gw.answers["new-window"] = (1, "")
        self.assertEqual(
            alu.launch_or_focus_trails("projB", self.root, HANDLE),
            (False, "tmux new-window failed"))


# --- The task-carrying request (t2211_10) --------------------------------------


class TrailsTargetParseTests(unittest.TestCase):
    """`parse_trails_focus_target`: the bare-handle form AND the task form;
    anything else is malformed whole (the value is untrusted)."""

    def test_parse(self):
        cases = {
            "": None,
            None: None,
            f"{REQ} {HANDLE}": (REQ, (HANDLE, None)),
            f"{REQ}  {HANDLE} ": (REQ, (HANDLE, None)),
            f"{REQ} {HANDLE} 12": (REQ, (HANDLE, "12")),
            f"{REQ} {HANDLE} 2211_10": (REQ, (HANDLE, "2211_10")),
            f"{REQ}": (REQ, None),
            f"{REQ} {HANDLE} t12": (REQ, None),
            f"{REQ} {HANDLE} 12 extra": (REQ, None),
            f"{REQ} {HANDLE} 12_": (REQ, None),
            f"{REQ} {HANDLE} 12;rm": (REQ, None),
            f"{REQ} {HANDLE}  12": (REQ, None),
            f"{REQ} art:Bad 12": (REQ, None),
            f"{REQ} 12": (REQ, None),
            f"XYZ {HANDLE} 12": ("XYZ", None),
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(alu.parse_trails_focus_target(value), expected)

    def test_the_old_parser_still_refuses_the_task_form(self):
        # What an OLDER TrailsApp runs: why the task form is sent only to a
        # receiver that advertises it.
        self.assertEqual(alu.parse_trails_focus_request(f"{REQ} {HANDLE} 12"),
                         (REQ, None))

    def test_the_target_grammar_is_the_handle_and_task_id_grammars(self):
        from artifact_manifest import HANDLE_RE
        handles = ["art:a", "art:trail-x.y_z", "art:" + "a" * 128, "art:" + "a" * 129,
                   "art:", "art:A", "art:-a", "art:a b", "trail", "art:a\n"]
        tasks = ["1", "12", "12_3", "0", "t12", "12_", "_3", "12_3_4", "", "1\n", "١٢"]
        # Both grammars end in `\Z`, so both refuse a trailing newline (t2269).
        self.assertIsNone(HANDLE_RE.match("art:a\n"))
        self.assertIsNone(alu._TRAILS_TARGET_RE.match("art:a\n"))
        for h in handles:
            with self.subTest(handle=h):
                self.assertEqual(bool(alu._TRAILS_TARGET_RE.match(h)),
                                 bool(HANDLE_RE.match(h)))
            for t in tasks:
                if not HANDLE_RE.match(h) or not t:
                    continue
                with self.subTest(handle=h, task=t):
                    self.assertEqual(bool(alu._TRAILS_TARGET_RE.match(f"{h} {t}")),
                                     bool(alu.BOARD_TASK_ID_RE.match(t)))


class ReceiverCapabilityTests(unittest.TestCase):
    LIVE = str(os.getpid())

    def setUp(self):
        self.gw = _Gateway(self)

    def test_the_read_argv(self):
        self.gw.answers["display-message"] = (0, f"%4\t{self.LIVE}\t{self.LIVE}\n")
        self.assertTrue(alu._trails_receiver_takes_task("%4"))
        self.assertEqual(self.gw.calls, [[
            "display-message", "-p", "-t", "%4",
            "#{pane_id}\t#{@aitask_trails_app}\t#{@aitask_trails_card_focus}"]])

    def test_only_a_capability_naming_the_receivers_pid_counts(self):
        cases = {
            (0, "%4\t123\t123\n"): True,
            (0, "%4\t123\t124\n"): False,       # stale: another process's
            (0, "%4\t123\t\n"): False,          # an older app: no capability
            (0, "%4\t\t123\n"): False,          # no receiver stamp
            (0, "%4\tx\tx\n"): False,
            (0, "%5\t123\t123\n"): False,       # another pane answered
            (0, "\n"): False,                   # missing pane
            (0, "%4\t123\n"): False,
            (1, "%4\t123\t123\n"): False,
        }
        for answer, expected in cases.items():
            with self.subTest(answer=answer):
                self.gw.answers["display-message"] = answer
                self.assertIs(alu._trails_receiver_takes_task("%4"), expected)

    def test_stamp_argv(self):
        self.assertTrue(alu.mark_trails_card_focus("%4"))
        self.assertTrue(alu.unmark_trails_card_focus("%4"))
        self.assertEqual(self.gw.calls, [
            ["set-option", "-p", "-t", "%4", "@aitask_trails_card_focus",
             str(os.getpid())],
            ["set-option", "-p", "-u", "-t", "%4", "@aitask_trails_card_focus"]])


class LaunchWithTaskTests(unittest.TestCase):
    LIVE = str(os.getpid())

    def setUp(self):
        self.gw = _Gateway(self)
        self.root = Path("/srv/projB")
        self.gw.answers["list-panes"] = (0, f"%2 @2 {self.LIVE}\n")

    def _request(self):
        sets = [c for c in self.gw.calls
                if c[0] == "set-option" and c[4] == "@aitask_trails_focus"]
        self.assertEqual(len(sets), 1, self.gw.calls)
        self.assertEqual(sets[0][3], "%2")
        return sets[0][5].split(" ", 1)[1]

    def test_a_capable_receiver_gets_the_task_form(self):
        self.gw.answers["display-message"] = (0, f"%2\t{self.LIVE}\t{self.LIVE}\n")
        self.assertEqual(
            alu.launch_or_focus_trails("projB", self.root, HANDLE, "2211_10"),
            (True, None))
        self.assertEqual(self._request(), f"{HANDLE} 2211_10")
        self.assertEqual(self.gw.calls[-2:], [["select-window", "-t", "@2"],
                                              ["select-pane", "-t", "%2"]])

    def test_an_older_receiver_gets_the_bare_handle_and_a_warning(self):
        for answer in ((0, f"%2\t{self.LIVE}\t\n"), (0, f"%2\t{self.LIVE}\t1\n"),
                       (1, "")):
            with self.subTest(answer=answer):
                self.gw.calls.clear()
                self.gw.answers["display-message"] = answer
                ok, msg = alu.launch_or_focus_trails("projB", self.root, HANDLE, "12")
                self.assertTrue(ok)
                self.assertIn("cannot focus a card", msg)
                self.assertIn("t12", msg)
                self.assertEqual(self._request(), HANDLE)
                # What the older app runs: it accepts this request.
                self.assertEqual(alu.parse_trails_focus_request(f"{REQ} {HANDLE}"),
                                 (REQ, HANDLE))

    def test_a_failed_delivery_to_an_older_receiver_is_an_error(self):
        self.gw.answers["set-option"] = (1, "")
        self.assertEqual(
            alu.launch_or_focus_trails("projB", self.root, HANDLE, "12"),
            (False, "tmux set-option failed"))

    def test_without_a_task_the_calls_are_unchanged(self):
        alu.launch_or_focus_trails("projB", self.root, HANDLE)
        self.assertEqual(self.gw.verbs(), ["list-panes", "set-option",
                                           "select-window", "select-pane"])
        self.assertEqual(self._request(), HANDLE)

    def test_the_cold_path_passes_task_when_supported(self):
        self.gw.answers["list-panes"] = (0, "")
        with patch.object(alu, "trails_supports_task_focus", return_value=True):
            self.assertEqual(
                alu.launch_or_focus_trails("projB", self.root, HANDLE, "12_3"),
                (True, None))
        self.assertEqual(self.gw.calls[-1], [
            "new-window", "-t", "=projB:", "-c", "/srv/projB", "-n", "trails",
            "./ait", "trails", "--trail", HANDLE, "--task", "12_3"])

    def test_the_cold_path_without_support_opens_the_trail_and_warns(self):
        self.gw.answers["list-panes"] = (0, "")
        with patch.object(alu, "trails_supports_task_focus", return_value=False):
            ok, msg = alu.launch_or_focus_trails("projB", self.root, HANDLE, "12")
        self.assertTrue(ok)
        self.assertIn("cannot focus a card", msg)
        self.assertEqual(self.gw.calls[-1], [
            "new-window", "-t", "=projB:", "-c", "/srv/projB", "-n", "trails",
            "./ait", "trails", "--trail", HANDLE])

    def test_a_malformed_task_id_is_refused_before_tmux(self):
        for bad in ("", "t12", "12_", "12 13", "12;rm -rf ~", "-1", "١٢"):
            with self.subTest(bad=bad):
                ok, err = alu.launch_or_focus_trails("projB", self.root, HANDLE, bad)
                self.assertFalse(ok)
                self.assertIn("invalid task id", err)
        self.assertEqual(self.gw.calls, [])


class TaskFocusProbeTests(unittest.TestCase):
    def test_the_probe_reads_the_projects_trails_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(alu.trails_supports_task_focus(root))   # missing
            app = root / ".aitask-scripts" / "board" / "trails_app.py"
            app.parent.mkdir(parents=True)
            app.write_text('parser.add_argument("--tasks-dir")\n'
                           'parser.add_argument("--trail")\n', encoding="utf-8")
            self.assertFalse(alu.trails_supports_task_focus(root),
                             "--tasks-dir must not read as --task")
            app.write_text('parser.add_argument("--task", metavar="ID")\n',
                           encoding="utf-8")
            self.assertTrue(alu.trails_supports_task_focus(root))

    def test_this_checkout_supports_it(self):
        self.assertTrue(alu.trails_supports_task_focus(REPO_ROOT))


# --- The highlight form (t2335_3) ----------------------------------------------


def _b64(title: str) -> str:
    return alu.encode_highlight_title(title)


class HighlightRequestParseTests(unittest.TestCase):
    """`<handle>[ <task>][ hl=<ids>[ of=<n>]][ direction=<slug>][ title=<b64>]`
    — untrusted, whole-or-nothing."""

    def req(self, payload):
        return alu.parse_trails_request(f"{REQ} {payload}")

    def test_every_form_parses(self):
        R = alu.TrailsRequest
        token = _b64("Stabilize CI")
        cases = {
            HANDLE: R(HANDLE),
            f"{HANDLE} 12_3": R(HANDLE, "12_3"),
            f"{HANDLE} hl=12": R(HANDLE, None, ("12",), 1),
            f"{HANDLE} 7 hl=12,13_2,proj-x#14":
                R(HANDLE, "7", ("12", "13_2", "proj-x#14"), 3),
            f"{HANDLE} hl=12,13 of=300": R(HANDLE, None, ("12", "13"), 300),
            f"{HANDLE} hl=12 direction=ci-stab_2":
                R(HANDLE, None, ("12",), 1, "ci-stab_2"),
            f"{HANDLE} hl=12 title={token}":
                R(HANDLE, None, ("12",), 1, "", "Stabilize CI"),
            f"{HANDLE} 7 hl=12 of=9 direction=ci title={token}":
                R(HANDLE, "7", ("12",), 9, "ci", "Stabilize CI"),
        }
        for payload, expected in cases.items():
            with self.subTest(payload=payload):
                self.assertEqual(self.req(payload), (REQ, expected))
        self.assertIsNone(alu.parse_trails_request(""))
        self.assertIsNone(alu.parse_trails_request(None))

    def test_malformed_requests_are_refused_whole(self):
        token = _b64("Stabilize CI")
        many = ",".join(str(n) for n in range(1, 258))
        bad = (
            f"{HANDLE} hl=",                       # empty set
            f"{HANDLE} hl=12,",
            f"{HANDLE} hl=t12",                    # the wire form has no `t`
            f"{HANDLE} hl=12,12",                  # duplicate
            f"{HANDLE} hl={many}",                 # over the cap
            f"{HANDLE} hl=12 of=0",
            f"{HANDLE} hl=12,13 of=1",             # below the id count
            f"{HANDLE} hl=12 of=x",
            f"{HANDLE} of=3",                      # of= without hl=
            f"{HANDLE} direction=ci",              # a direction names a set
            f"{HANDLE} title={token}",
            f"{HANDLE} hl=12 direction=Bad",
            f"{HANDLE} hl=12 direction=-ci",
            f"{HANDLE} hl=12 direction=" + "a" * 513,
            f"{HANDLE} hl=12 title=!!",
            f"{HANDLE} hl=12 title=" + "A" * 641,
            f"{HANDLE} hl=12 title={_b64('x' * 121)}",
            f"{HANDLE} hl=12 title={token}=",      # padded: not canonical
            f"{HANDLE} hl=12 title={token} extra",
            f"{HANDLE} hl=12  direction=ci",       # two spaces
            f"{HANDLE} direction=ci hl=12",        # wrong order
            f"{HANDLE} hl=12 hl=13",
            f"bad hl=12",
        )
        for payload in bad:
            with self.subTest(payload=payload[:60]):
                self.assertEqual(self.req(payload), (REQ, None))

    def test_the_bounds_themselves_are_accepted(self):
        ids = ",".join(str(n) for n in range(1, 257))
        parsed = self.req(f"{HANDLE} hl={ids} direction=" + "a" * 512)
        self.assertEqual(len(parsed[1].highlight), 256)
        self.assertEqual(len(parsed[1].direction), 512)
        parsed = self.req(f"{HANDLE} hl=1 title={_b64('x' * 120)}")
        self.assertEqual(parsed[1].title, "x" * 120)

    def test_the_older_parser_refuses_the_highlight_form(self):
        """Why the capability stamp exists: an older app would call the whole
        request malformed and open nothing."""
        for payload in (f"{HANDLE} hl=12", f"{HANDLE} 7 hl=12 direction=ci"):
            self.assertEqual(alu.parse_trails_focus_target(f"{REQ} {payload}"),
                             (REQ, None))
        # ...and the new parser still reads what an older writer sends.
        self.assertEqual(self.req(f"{HANDLE} 12")[1],
                         alu.TrailsRequest(HANDLE, "12"))

    def test_titles_round_trip_exactly(self):
        for title in ("Stabilize CI", "Ünïcode | pipes ★", "--follow-up",
                      "-x", "a=b hl=1 direction=x", "x" * 120):
            with self.subTest(title=title):
                token = alu.encode_highlight_title(title)
                self.assertRegex(token, r"^[A-Za-z0-9_-]+$")
                self.assertEqual(alu.decode_highlight_title(token), title)
                self.assertEqual(self.req(f"{HANDLE} hl=1 title={token}")[1]
                                 .title, title)

    def test_title_rule(self):
        self.assertTrue(alu.valid_highlight_title("x"))
        self.assertTrue(alu.valid_highlight_title(" padded "))
        for bad in ("", "   ", "a\nb", "a\rb", "x" * 121, None, 7):
            with self.subTest(bad=bad):
                self.assertFalse(alu.valid_highlight_title(bad))
        # a control character other than a line break is kept (shown as
        # U+FFFD by the receiver), a line break is refused
        token = alu.encode_highlight_title("a\x07b")
        self.assertEqual(alu.decode_highlight_title(token), "a\x07b")
        for junk in ("", "!!", "A", None, _b64("a\nb"), "////"):
            with self.subTest(junk=junk):
                self.assertIsNone(alu.decode_highlight_title(junk))
        # invalid UTF-8 behind a well-formed token
        import base64
        raw = base64.urlsafe_b64encode(b"\xff\xfe").decode().rstrip("=")
        self.assertIsNone(alu.decode_highlight_title(raw))

    def test_id_normalization(self):
        cases = {"12": "12", "t12": "12", "12_3": "12_3", "t12_3": "12_3",
                 "proj#12": "proj#12", "proj#t12_3": "proj#12_3",
                 "tools#12": "tools#12", " 12 ": "12",
                 "": None, "t": None, "x": None, "12_": None, "a b#1": None,
                 "Proj#1": None, "1 2": None, "١٢": None}
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(alu.normalize_highlight_id(raw), expected)

    def test_the_slug_grammar_is_the_sitrep_stores(self):
        import sitrep_todo
        self.assertEqual(alu.HIGHLIGHT_DIRECTION_RE.pattern,
                         sitrep_todo.DIRECTION_RE.pattern)
        self.assertEqual(alu.HIGHLIGHT_TITLE_MAX,
                         sitrep_todo.MAX_DIRECTION_TITLE)


class HighlightCapabilityTests(unittest.TestCase):
    LIVE = str(os.getpid())

    def setUp(self):
        self.gw = _Gateway(self)

    def test_the_read_names_the_highlight_option(self):
        self.gw.answers["display-message"] = (0, f"%4\t{self.LIVE}\t{self.LIVE}\n")
        self.assertTrue(alu._trails_receiver_has("%4",
                                                 alu.TRAILS_HIGHLIGHT_OPTION))
        self.assertEqual(self.gw.calls, [[
            "display-message", "-p", "-t", "%4",
            "#{pane_id}\t#{@aitask_trails_app}\t#{@aitask_trails_highlight}"]])

    def test_only_a_capability_naming_the_receivers_pid_counts(self):
        cases = {(0, "%4\t123\t123\n"): True,
                 (0, "%4\t123\t124\n"): False,
                 (0, "%4\t123\t\n"): False,
                 (0, "%5\t123\t123\n"): False,
                 (1, "%4\t123\t123\n"): False}
        for answer, expected in cases.items():
            with self.subTest(answer=answer):
                self.gw.answers["display-message"] = answer
                self.assertIs(alu._trails_receiver_has(
                    "%4", alu.TRAILS_HIGHLIGHT_OPTION), expected)

    def test_stamp_argv(self):
        self.assertTrue(alu.mark_trails_highlight("%4"))
        self.assertTrue(alu.unmark_trails_highlight("%4"))
        self.assertEqual(self.gw.calls, [
            ["set-option", "-p", "-t", "%4", "@aitask_trails_highlight",
             str(os.getpid())],
            ["set-option", "-p", "-u", "-t", "%4", "@aitask_trails_highlight"]])

    def test_the_cold_probe_reads_the_projects_trails_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(alu.trails_supports_highlight(root))
            app = root / ".aitask-scripts" / "board" / "trails_app.py"
            app.parent.mkdir(parents=True)
            app.write_text('parser.add_argument("--task", metavar="ID")\n',
                           encoding="utf-8")
            self.assertFalse(alu.trails_supports_highlight(root))
            app.write_text('parser.add_argument("--highlight", metavar="IDS")\n',
                           encoding="utf-8")
            self.assertTrue(alu.trails_supports_highlight(root))
        self.assertTrue(alu.trails_supports_highlight(REPO_ROOT))


class LaunchWithHighlightTests(unittest.TestCase):
    LIVE = str(os.getpid())
    CAPABLE = (0, f"%2\t{LIVE}\t{LIVE}\n")
    OLDER = (0, f"%2\t{LIVE}\t\n")

    def setUp(self):
        self.gw = _Gateway(self)
        self.root = Path("/srv/projB")
        self.gw.answers["list-panes"] = (0, f"%2 @2 {self.LIVE}\n")
        self.gw.answers["display-message"] = self.CAPABLE

    def _request(self):
        sets = [c for c in self.gw.calls
                if c[0] == "set-option" and c[4] == "@aitask_trails_focus"]
        self.assertEqual(len(sets), 1, self.gw.calls)
        self.assertEqual(sets[0][3], "%2")
        return sets[0][5]

    def _payload(self):
        return self._request().split(" ", 1)[1]

    def launch(self, *args, **kwargs):
        return alu.launch_or_focus_trails("projB", self.root, HANDLE, *args,
                                          **kwargs)

    # --- a running receiver ---------------------------------------------------

    def test_a_capable_receiver_gets_the_full_form(self):
        self.assertEqual(
            self.launch("7", highlight=["t12", "13_2", "proj#t14"],
                        direction="ci-stab", title="Stabilize CI"),
            (True, None))
        value = self._request()
        self.assertEqual(
            value.split(" ", 1)[1],
            f"{HANDLE} 7 hl=12,13_2,proj#14 direction=ci-stab "
            f"title={_b64('Stabilize CI')}")
        request_id, parsed = alu.parse_trails_request(value)
        self.assertEqual(parsed, alu.TrailsRequest(
            HANDLE, "7", ("12", "13_2", "proj#14"), 3, "ci-stab",
            "Stabilize CI"))
        self.assertEqual(self.gw.calls[-2:], [["select-window", "-t", "@2"],
                                              ["select-pane", "-t", "%2"]])

    def test_without_a_task_and_without_extras(self):
        self.assertEqual(self.launch(highlight=["12"]), (True, None))
        self.assertEqual(self._payload(), f"{HANDLE} hl=12")

    def test_sixty_five_ids_are_delivered_whole(self):
        ids = [str(n) for n in range(1, 66)]
        self.assertEqual(self.launch(highlight=ids), (True, None))
        parsed = alu.parse_trails_request(self._request())[1]
        self.assertEqual(parsed.highlight, tuple(ids))
        self.assertEqual(parsed.total, 65)
        self.assertNotIn(" of=", self._payload())

    def test_a_larger_set_is_cut_visibly_never_refused(self):
        ids = [str(n) for n in range(1000, 1257)]          # 257
        ok, msg = self.launch(highlight=ids, direction="ci")
        self.assertTrue(ok)
        self.assertEqual(msg, "highlighting the first 256 of 257 tasks")
        parsed = alu.parse_trails_request(self._request())[1]
        self.assertEqual(parsed.highlight, tuple(ids[:256]), "caller order")
        self.assertEqual(parsed.total, 257)
        self.assertEqual(parsed.direction, "ci")
        self.assertIn(" of=257 ", self._payload())

    def test_duplicates_collapse_before_counting(self):
        ids = [str(n) for n in range(1, 257)] + ["t5", "5", "200"]
        self.assertEqual(self.launch(highlight=ids), (True, None))
        parsed = alu.parse_trails_request(self._request())[1]
        self.assertEqual(len(parsed.highlight), 256)
        self.assertEqual(parsed.total, 256)

    def test_special_titles_survive_the_mailbox(self):
        for title in ("Stabilize CI", "Ünïcode | pipes ★", "--follow-up",
                      "-x", " padded "):
            with self.subTest(title=title):
                self.gw.calls.clear()
                self.assertEqual(self.launch(highlight=["1"], title=title),
                                 (True, None))
                parsed = alu.parse_trails_request(self._request())[1]
                self.assertEqual(parsed.title, title.strip())

    def test_slug_bounds(self):
        slug65 = "a" * 65
        self.assertEqual(self.launch(highlight=["1"], direction=slug65),
                         (True, None))
        self.assertEqual(alu.parse_trails_request(self._request())[1].direction,
                         slug65)
        self.gw.calls.clear()
        ok, msg = self.launch(highlight=["1"], direction="a" * 600,
                              title="Stabilize CI")
        self.assertTrue(ok)
        self.assertEqual(msg, "direction id too long to send — the trail "
                              "opens with the title only")
        parsed = alu.parse_trails_request(self._request())[1]
        self.assertEqual((parsed.direction, parsed.title, parsed.highlight),
                         ("", "Stabilize CI", ("1",)))

    def test_a_cut_and_a_dropped_slug_are_both_reported(self):
        ids = [str(n) for n in range(1, 301)]
        ok, msg = self.launch(highlight=ids, direction="a" * 600)
        self.assertTrue(ok)
        self.assertEqual(
            msg, "highlighting the first 256 of 300 tasks; direction id too "
                 "long to send — the trail opens with the title only")

    def test_an_older_receiver_still_opens_the_trail_and_says_so(self):
        self.gw.by_option["@aitask_trails_highlight"] = self.OLDER
        for task, expected in ((None, HANDLE), ("7", f"{HANDLE} 7")):
            with self.subTest(task=task):
                self.gw.calls.clear()
                ok, msg = self.launch(task, highlight=["12"], direction="ci",
                                      title="Stabilize CI")
                self.assertTrue(ok)
                self.assertEqual(msg, "the running ait trails cannot "
                                      "highlight a direction — restart it to "
                                      "see the overlay")
                self.assertEqual(self._payload(), expected)
                # what the older app runs accepts this request
                self.assertNotEqual(
                    alu.parse_trails_focus_target(self._request())[1], None)

    def test_a_receiver_with_neither_capability_gets_the_bare_handle(self):
        self.gw.answers["display-message"] = self.OLDER
        ok, msg = self.launch("7", highlight=["12"])
        self.assertTrue(ok)
        self.assertEqual(self._payload(), HANDLE)
        self.assertIn("cannot focus a card", msg)
        self.assertIn("cannot highlight a direction", msg)
        self.assertEqual(msg.count("; "), 1)

    def test_invalid_input_is_refused_before_tmux(self):
        cases = (
            (dict(highlight=[]), "empty highlight set"),
            (dict(highlight=["12", "x"]), "invalid highlight id"),
            (dict(highlight=["12;rm -rf ~"]), "invalid highlight id"),
            (dict(highlight=["12"], direction="Bad Slug"),
             "invalid direction id"),
            (dict(highlight=["12"], direction="-ci"), "invalid direction id"),
            (dict(highlight=["12"], title="two\nlines"),
             "invalid direction title"),
            (dict(highlight=["12"], title="x" * 121),
             "invalid direction title"),
            (dict(highlight=["12"], title="   "), "invalid direction title"),
        )
        for kwargs, fragment in cases:
            with self.subTest(kwargs=str(kwargs)[:50]):
                ok, err = self.launch(**kwargs)
                self.assertFalse(ok)
                self.assertIn(fragment, err)
        self.assertEqual(self.gw.calls, [])

    def test_a_failed_delivery_is_an_error(self):
        self.gw.answers["set-option"] = (1, "")
        self.assertEqual(self.launch(highlight=["12"]),
                         (False, "tmux set-option failed"))

    def test_without_a_highlight_every_call_is_unchanged(self):
        """direction / title without a highlight are ignored, and no
        capability read is made for the highlight form."""
        self.assertEqual(self.launch(direction="ci", title="T"), (True, None))
        self.assertEqual(self.gw.verbs(), ["list-panes", "set-option",
                                           "select-window", "select-pane"])
        self.assertEqual(self._payload(), HANDLE)
        self.gw.calls.clear()
        self.assertEqual(self.launch("7"), (True, None))
        self.assertEqual(self._payload(), f"{HANDLE} 7")
        reads = [c for c in self.gw.calls if c[0] == "display-message"]
        self.assertEqual(len(reads), 1)
        self.assertNotIn("@aitask_trails_highlight", reads[0][-1])

    # --- the cold path --------------------------------------------------------

    def cold(self, *args, supported=True, task_supported=True, **kwargs):
        self.gw.answers["list-panes"] = (0, "")
        with patch.object(alu, "trails_supports_highlight",
                          return_value=supported), \
                patch.object(alu, "trails_supports_task_focus",
                             return_value=task_supported):
            result = self.launch(*args, **kwargs)
        return result, self.gw.calls[-1]

    BASE = ["new-window", "-t", "=projB:", "-c", "/srv/projB", "-n", "trails",
            "./ait", "trails", "--trail", HANDLE]

    def test_the_cold_path_passes_one_token_per_value(self):
        result, argv = self.cold("7", highlight=["t12", "13_2"],
                                 direction="ci", title="--follow-up")
        self.assertEqual(result, (True, None))
        self.assertEqual(argv, self.BASE + [
            "--task", "7", "--highlight=12,13_2", "--highlight-direction=ci",
            "--highlight-title=--follow-up"])

    def test_the_cold_path_sends_the_total_only_when_cut(self):
        ids = [str(n) for n in range(1, 258)]
        (ok, msg), argv = self.cold(highlight=ids)
        self.assertTrue(ok)
        self.assertEqual(msg, "highlighting the first 256 of 257 tasks")
        self.assertEqual(argv[len(self.BASE):],
                         ["--highlight=" + ",".join(ids[:256]),
                          "--highlight-total=257"])
        _result, argv = self.cold(highlight=["1", "2"])
        self.assertEqual(argv[len(self.BASE):], ["--highlight=1,2"])

    def test_the_cold_path_drops_an_over_long_slug_with_a_warning(self):
        (ok, msg), argv = self.cold(highlight=["1"], direction="a" * 600,
                                    title="Stabilize CI")
        self.assertTrue(ok)
        self.assertIn("direction id too long to send", msg)
        self.assertEqual(argv[len(self.BASE):],
                         ["--highlight=1", "--highlight-title=Stabilize CI"])

    def test_the_cold_path_without_support_opens_the_trail_and_warns(self):
        (ok, msg), argv = self.cold(highlight=["1"], title="T",
                                    supported=False)
        self.assertTrue(ok)
        self.assertEqual(msg, "this project's ait trails cannot highlight a "
                              "direction — opened the trail only")
        self.assertEqual(argv, self.BASE)
        (ok, msg), argv = self.cold("7", highlight=["1"], supported=False,
                                    task_supported=False)
        self.assertEqual(argv, self.BASE)
        self.assertIn("cannot focus a card", msg)
        self.assertIn("cannot highlight a direction", msg)

    def test_the_cold_path_without_a_highlight_is_unchanged(self):
        result, argv = self.cold("12_3")
        self.assertEqual(result, (True, None))
        self.assertEqual(argv, self.BASE + ["--task", "12_3"])
        result, argv = self.cold()
        self.assertEqual((result, argv), ((True, None), self.BASE))


if __name__ == "__main__":
    unittest.main()
