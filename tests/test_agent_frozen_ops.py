"""Contract tests for the shared frozen-agent plumbing (t1738).

`lib/agent_frozen_ops.py` exists so the freeze engine (`lib/agent_freeze.py`)
and the restore coordinator (`lib/agent_restore.py`, t1705_5) share one
definition of the store's wire protocol instead of forking it. That makes its
surface a **cross-module contract**, and the freeze suite only pins it
*incidentally* — through the members `agent_freeze` happens to call. Three
promised exports have no caller there at all (`test_mode`, `SESSIONS_SH`,
`PANE_FACT_FORMAT` / `PANE_FACT_KEYS`), so a rename or omission would ship green
and surface only when the second engine is written against a name that is not
there.

This file also enforces the two rules the module docstring states and nothing
else checks:

* the **seam rule** — `store` and `_TMUX` are swapped in place by tests, so every
  consumer must reach them by late binding; an import-time alias in an engine
  module binds the original object and misses the swap;
* the **one-way dependency arrow** — this module must never import either
  engine, because reconcile has to keep settling abandoned restores with no
  coordinator present.

No tmux, no store file, no `agent_sessions`.

Run: python3 tests/test_agent_frozen_ops.py
"""

from __future__ import annotations

import json
import os
import sys
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import agent_freeze  # noqa: E402
import agent_frozen_ops as ops  # noqa: E402

#: Every name the module promises its consumers. Written from the contract, not
#: read back from the module — a list derived from `dir(ops)` would pin nothing.
PROMISED_CALLABLES = (
    "store", "store_show", "nonce_from", "run",
    # t2041: the batch read the reopen listing pass uses instead of a `show` each.
    # t2067: the identifier rule offer and actions share, now that reads are
    # verbatim (it replaced `parse_show`, whose lossy reading was the rule).
    "store_records", "usable_identifier",
    "pane_facts", "pane_location", "set_option", "unset_option", "respawn",
    "int_or_zero", "test_mode", "make_fail_at", "pause_at",
    # t1773: the tri-state resolver promoted out of `agent_freeze` (the restore
    # coordinator may not import that module), plus the atomic respawn it feeds.
    "probe_pane", "tmux_quote", "respawn_if_stamped",
    # t2462_1: close, the strict absence reader, the keepalive, the window's
    # minimonitor and the exited-viewer respawn core.
    "other_real_agents", "probe_pane_strict", "window_snapshot",
    "close_minimonitor", "keepalive_needed", "keepalive_start",
    "keepalive_stop", "respawn_standin_in_place",
    # t1783: the kill-side twin of the atomic respawn, for `drop`.
    "kill_if_stamped",
    # t2528: the instance-bound drop's identity read and acknowledged kill.
    "standin_identity", "kill_standin_acked",
    # t1883: the window-name primitives restore and reopen share.
    "window_facts", "find_pane_by_window_name", "window_name_condition",
    "kill_window_read", "kill_window_if", "rename_window_if_stamped",
)
PROMISED_VALUES = (
    "StageFailure", "SESSIONS_SH", "PANE_FACT_FORMAT", "PANE_FACT_KEYS",
    "EXIT_LOCK_BUSY", "EXIT_TRANSITION_REFUSED", "EXIT_NONCE_MISMATCH",
    "EXIT_LEASE_HELD",
    "TMUX_UNREACHABLE", "PROBE_PANE_FORMAT", "PROBE_PANE_KEYS",
    "RESPAWN_PROBE_FORMAT",
    # t1783: the shared pre-read of both stamp-conditional dispatches.
    "PRE_READ_FORMAT", "TMUX_UNREACHABLE_MARK",
    # t1883: the one window-facts read both coordinators parse.
    "WINDOW_FACT_FORMAT", "WINDOW_FACT_KEYS",
    # t2528
    "KILL_ACK_OPTION_PREFIX",
)

#: Engine modules that import the shared surface. `agent_restore` joins this
#: list in t1705_5 — it is looked up dynamically so this file needs no edit then.
#: `agent_reopen` (t1847) is the reopen coordinator `ait ide` drives.
ENGINE_MODULES = ("agent_freeze", "agent_restore", "agent_reopen")


class _RecordingStore:
    """Stands in for the `aitask_agent_sessions.sh` wrapper invocation."""

    def __init__(self, rc: int = 0, out: str = "") -> None:
        self.calls: list[tuple[str, ...]] = []
        self.rc = rc
        self.out = out

    def __call__(self, *argv: str, timeout: float = 20.0):
        self.calls.append(tuple(argv))
        return self.rc, self.out


class _FakeTmux:
    """Records gateway argv and replays one scripted answer."""

    def __init__(self, rc: int = 0, out: str = "") -> None:
        self.calls: list[list[str]] = []
        self.timeouts: list[float | None] = []
        self.rc = rc
        self.out = out

    def run(self, args, timeout=None):
        self.calls.append(list(args))
        self.timeouts.append(timeout)
        return self.rc, self.out


class _SwapMixin:
    def swap_store(self, fake):
        prev = ops.store
        ops.store = fake
        self.addCleanup(setattr, ops, "store", prev)
        return fake

    def swap_tmux(self, fake):
        prev = ops._TMUX
        ops._TMUX = fake
        self.addCleanup(setattr, ops, "_TMUX", prev)
        return fake


class SurfaceContractTests(unittest.TestCase):
    """Case 1 — the promised names exist, including the ones nothing calls."""

    def test_every_promised_callable_is_present_and_callable(self):
        missing = [n for n in PROMISED_CALLABLES if not hasattr(ops, n)]
        self.assertEqual(missing, [], (
            "agent_frozen_ops no longer exports these. The surface is a "
            "cross-module contract shared with the restore coordinator "
            "(t1705_5) — a member that moves or is renamed must be RE-PINNED "
            f"here, not dropped: {missing}"))
        not_callable = [n for n in PROMISED_CALLABLES if not callable(getattr(ops, n))]
        self.assertEqual(not_callable, [], f"promised functions are not callable: {not_callable}")

    def test_every_promised_value_is_present(self):
        missing = [n for n in PROMISED_VALUES if not hasattr(ops, n)]
        self.assertEqual(missing, [], (
            "agent_frozen_ops no longer exports these constants/classes. "
            f"Re-pin them rather than dropping them: {missing}"))

    def test_the_exit_codes_match_the_wrapper_table(self):
        # The values, not merely the names: an engine branches on them, and a
        # silently changed code turns a refusal into an unhandled failure.
        self.assertEqual(
            (ops.EXIT_LOCK_BUSY, ops.EXIT_TRANSITION_REFUSED,
             ops.EXIT_NONCE_MISMATCH, ops.EXIT_LEASE_HELD),
            (3, 5, 6, 8),
            "wrapper exit codes drifted from `aitask_agent_sessions.sh`'s header")

    def test_the_pane_fact_format_and_keys_stay_in_step(self):
        self.assertEqual(len(ops.PANE_FACT_FORMAT.split("\t")),
                         len(ops.PANE_FACT_KEYS),
                         "PANE_FACT_FORMAT and PANE_FACT_KEYS must have equal arity — "
                         "pane_facts() rejects any read whose field count differs")


class StoreLateBindingTests(_SwapMixin, unittest.TestCase):
    """Case 2 — swapping `ops.store` redirects everything built on it."""

    def test_store_show_reaches_the_swapped_store(self):
        fake = self.swap_store(_RecordingStore(
            0, 'RECORD:{"state": "frozen", "pane_id": "%3", "pane_pid": 7}\n'))
        fields = ops.store_show("abc123")
        self.assertEqual(fake.calls, [("show", "abc123", "--json")],
                         "store_show must call `store` by module-global lookup; a "
                         "`from … import store` alias would bypass the swap")
        self.assertEqual(fields, {"state": "frozen", "pane_id": "%3", "pane_pid": "7"})

    def test_store_show_keeps_every_value_as_stored(self):
        """The JSON read is lossless (t2067): surrounding whitespace and line
        breaks survive, and text inside one field never overrides another."""
        stored = {"id": "abc12345", "root": "/proj ", "window": " agent \r1",
                  "codeagent_session_id": "\u2028sess", "state": "frozen",
                  "last_error": "x\nstate:live\ntask_id: "}
        self.swap_store(_RecordingStore(
            0, "a stray stderr line\nRECORD:" + json.dumps(stored)))
        self.assertEqual(ops.store_show("abc12345"), stored)

    def test_store_show_is_empty_unless_exactly_one_record_decodes(self):
        two = 'RECORD:{"id": "a"}\nRECORD:{"id": "b"}'
        for out in ("", "state:frozen\npane_id:%3", "RECORD:{not json",
                    'RECORD:["not", "a", "record"]', two):
            with self.subTest(out=out):
                self.swap_store(_RecordingStore(0, out))
                self.assertEqual(ops.store_show("abc123"), {})

    def test_store_show_returns_empty_on_a_refusal(self):
        self.swap_store(_RecordingStore(ops.EXIT_TRANSITION_REFUSED, "REFUSED:x"))
        self.assertEqual(ops.store_show("abc123"), {})

    def test_store_records_reaches_the_swapped_store(self):
        fake = self.swap_store(_RecordingStore(0, (
            'RECORD:{"id": "abc12345", "pane_pid": 0, "root": "/a\\nb"}\n'
            "a stray stderr line\n"
            'RECORD:{"id": "def67890", "state": "frozen"}\n')))
        records = ops.store_records("--state", "frozen")
        self.assertEqual(fake.calls, [("list", "--state", "frozen", "--full")],
                         "store_records must call `store` by module-global lookup")
        self.assertEqual(records, [
            {"id": "abc12345", "pane_pid": "0", "root": "/a\nb"},
            {"id": "def67890", "state": "frozen"}],
            "store_show's shape (every value a str), values kept whole, noise skipped")

    def test_store_records_is_none_on_a_refusal(self):
        self.swap_store(_RecordingStore(4, "ERROR:corrupt"))
        self.assertIsNone(ops.store_records())

    def test_store_records_is_none_on_an_unparseable_batch(self):
        """A batch that cannot be read whole is never a partial listing."""
        for bad in ('RECORD:{"id": "abc12345"}\nRECORD:{not json',
                    'RECORD:["not", "a", "record"]'):
            with self.subTest(bad=bad):
                self.swap_store(_RecordingStore(0, bad))
                self.assertIsNone(ops.store_records())

    def test_store_records_of_an_empty_store_is_empty_not_none(self):
        self.swap_store(_RecordingStore(0, ""))
        self.assertEqual(ops.store_records(), [])

    def test_nonce_from_reads_the_pipe_tail(self):
        self.assertEqual(ops.nonce_from("FREEZING:abc123|deadbeef"), "deadbeef")
        self.assertEqual(ops.nonce_from("LEASED:abc123|  n1  "), "n1")
        self.assertEqual(ops.nonce_from("NO_PIPE"), "")


class TmuxLateBindingTests(_SwapMixin, unittest.TestCase):
    """Case 3 — swapping `ops._TMUX` redirects every gateway caller."""

    def test_run_delegates_to_the_swapped_client(self):
        fake = self.swap_tmux(_FakeTmux(0, "ok\n"))
        self.assertEqual(ops.run(["list-panes"]), (0, "ok\n"))
        self.assertEqual(fake.calls, [["list-panes"]])
        self.assertEqual(fake.timeouts, [None],
                         "omitting the timeout must leave the gateway's own default in force")

    def test_run_forwards_an_explicit_timeout(self):
        fake = self.swap_tmux(_FakeTmux())
        ops.run(["capture-pane"], timeout=30.0)
        self.assertEqual(fake.timeouts, [30.0])

    def test_pane_facts_issues_one_display_message_and_maps_positionally(self):
        values = [
            "aitasks", "agent-pick-1705", "%1", "4242", "0", "/tmp/proj",
            "rec1", "", "", "sess-abc",
        ]
        fake = self.swap_tmux(_FakeTmux(0, "\t".join(values) + "\n"))
        facts = ops.pane_facts("%1")
        self.assertEqual(fake.calls,
                         [["display-message", "-p", "-t", "%1", ops.PANE_FACT_FORMAT]])
        self.assertEqual(facts, dict(zip(ops.PANE_FACT_KEYS, values)))

    def test_fact_reads_keep_the_window_name_verbatim(self):
        """A window name may begin or end with spaces, and it is compared with
        the stored name, which is read verbatim (t2067); every other field is
        still stripped."""
        pane = ["aitasks", " agent-pick-1705 ", " %1", "4242", "0", "/tmp/proj",
                "rec1 ", "", "", "sess-abc"]
        self.swap_tmux(_FakeTmux(0, "\t".join(pane) + "\n"))
        facts = ops.pane_facts("%1")
        self.assertEqual((" agent-pick-1705 ", "%1", "rec1"),
                         (facts["window"], facts["pane_id"], facts["record"]))
        window = [" %1", "4242", "aitasks", " agent-pick-1705 ", "@3", "rec1 ", ""]
        self.swap_tmux(_FakeTmux(0, "\t".join(window) + "\n"))
        facts = ops.window_facts("%1")
        self.assertEqual((" agent-pick-1705 ", "%1", "rec1"),
                         (facts["window"], facts["pane_id"], facts["frozen"]))

    def test_a_rename_to_a_spaced_name_verifies(self):
        window = ["%1", "4242", "aitasks", " agent-pick-1705 ", "@3", "rec1", ""]
        self.swap_tmux(_FakeTmux(0, "\t".join(window) + "\n"))
        self.assertTrue(ops.rename_window_if_stamped(
            "%1", "rec1", " agent-pick-1705 ", dispatch=False))

    def test_pane_facts_returns_empty_on_a_short_read(self):
        self.swap_tmux(_FakeTmux(0, "only\ttwo\n"))
        self.assertEqual(ops.pane_facts("%1"), {},
                         "a field-count mismatch is a gone/unreadable pane, not a partial dict")

    def test_pane_facts_returns_empty_on_a_failed_read(self):
        self.swap_tmux(_FakeTmux(1, ""))
        self.assertEqual(ops.pane_facts("%1"), {})

    def test_pane_location_parses_the_pair(self):
        fake = self.swap_tmux(_FakeTmux(0, "%1\t8888\n"))
        self.assertEqual(ops.pane_location("%1"), ("%1", 8888))
        self.assertEqual(fake.calls[0][:4], ["display-message", "-p", "-t", "%1"])

    def test_pane_location_reports_the_gone_pane_pair(self):
        for rc, out in ((0, "\t8888\n"), (0, "%1\n"), (0, "%1\tnope\n"), (1, "")):
            with self.subTest(rc=rc, out=out):
                self.swap_tmux(_FakeTmux(rc, out))
                self.assertEqual(ops.pane_location("%1"), ("", 0))

    def test_set_and_unset_option_use_the_p_and_pu_forms(self):
        fake = self.swap_tmux(_FakeTmux(0, ""))
        self.assertTrue(ops.set_option("%1", "@aitask_frozen", "rec1"))
        self.assertTrue(ops.unset_option("%1", "@aitask_standin_ready"))
        self.assertEqual(fake.calls, [
            ["set-option", "-p", "-t", "%1", "@aitask_frozen", "rec1"],
            ["set-option", "-pu", "-t", "%1", "@aitask_standin_ready"],
        ])

    def test_option_writes_report_a_refusal(self):
        self.swap_tmux(_FakeTmux(1, ""))
        self.assertFalse(ops.set_option("%1", "@aitask_frozen", "rec1"))
        self.assertFalse(ops.unset_option("%1", "@aitask_frozen"))

    def test_respawn_passes_dash_k(self):
        fake = self.swap_tmux(_FakeTmux(0, ""))
        self.assertTrue(ops.respawn("%1", "ait frozenagent --record rec1"))
        self.assertEqual(fake.calls, [
            ["respawn-pane", "-k", "-t", "%1", "ait frozenagent --record rec1"],
        ])
        self.swap_tmux(_FakeTmux(1, ""))
        self.assertFalse(ops.respawn("%1", "cmd"))


class ProbePaneTests(_SwapMixin, unittest.TestCase):
    """The tri-state resolver (t1773). Its three verdicts must stay apart.

    `gone` and `unknown` mean opposite things to a caller: the first says the
    pane is not there, the second says we could not find out. `drop_record`
    fails closed on `unknown` rather than skipping its kill; the restore router
    fails closed rather than launching a second agent beside a live stand-in.
    Collapsing them re-introduces V9 in one direction and a duplicate agent in
    the other.
    """

    def test_a_present_pane_maps_its_three_facts_positionally(self):
        tmux = self.swap_tmux(_FakeTmux(out="%104\tabc123\t0"))
        verdict, facts = ops.probe_pane("%104")
        self.assertEqual("present", verdict)
        self.assertEqual({"pane_id": "%104", "frozen": "abc123", "dead": "0"}, facts)
        self.assertEqual(
            [["display-message", "-p", "-t", "%104", ops.PROBE_PANE_FORMAT]],
            tmux.calls, "one round trip, asking about the pane DIRECTLY")

    def test_a_nonzero_rc_is_gone(self):
        self.swap_tmux(_FakeTmux(rc=1, out=""))
        self.assertEqual(("gone", None), ops.probe_pane("%104"))

    def test_an_unreachable_tmux_is_UNKNOWN_never_gone(self):
        self.swap_tmux(_FakeTmux(rc=ops.TMUX_UNREACHABLE, out=""))
        self.assertEqual(
            ("unknown", None), ops.probe_pane("%104"),
            "rc -1 means tmux could not be reached — NOT that the pane is gone")

    def test_a_short_read_is_gone(self):
        self.swap_tmux(_FakeTmux(out="%104\tabc123"))
        self.assertEqual(("gone", None), ops.probe_pane("%104"))

    def test_an_empty_pane_id_is_gone(self):
        # `display-message -p -t <gone pane>` exits ZERO with empty output on
        # tmux 3.x, so the field is the only usable signal.
        self.swap_tmux(_FakeTmux(out="\t\t"))
        self.assertEqual(("gone", None), ops.probe_pane("%104"))

    def test_the_format_and_keys_stay_in_step(self):
        self.assertEqual(len(ops.PROBE_PANE_FORMAT.split("\t")),
                         len(ops.PROBE_PANE_KEYS))


class UsableIdentifierTests(unittest.TestCase):
    """The launchability rule for a stored session / task id (t2067)."""

    def test_the_rule(self):
        for value in ("sess-1", "1847", "16_2", "019a5f3e-7c1d-7b2e-9f00-1a2b3c4d5e6f"):
            with self.subTest(value=value):
                self.assertTrue(ops.usable_identifier(value))
        for value in ("", " ", " \t", "\nsess", "sess\n", "\rsess", "\x0bsess",
                      "\x85sess", "\u2028sess", " sess", "se ss", "sess\x00"):
            with self.subTest(value=value):
                self.assertFalse(ops.usable_identifier(value))


class TmuxQuoteTests(unittest.TestCase):
    """One nesting level for tmux's own lexer, for commands inside `if-shell`."""

    def test_it_escapes_the_three_characters_tmux_acts_on(self):
        self.assertEqual(r'"a\\b \"c\" \$d"', ops.tmux_quote(r'a\b "c" $d'))

    def test_a_command_with_single_quotes_survives(self):
        # tmux single-quotes are fully literal with no escape, so the
        # double-quote form is the only one that can carry these at all — and
        # agent command strings routinely contain them.
        out = ops.tmux_quote("""sh -c 'printf %s "hi"; ls > /tmp/x'""")
        self.assertTrue(out.startswith('"') and out.endswith('"'))
        self.assertIn("'printf %s", out, "single quotes pass through untouched")
        self.assertIn(r'\"hi\"', out, "double quotes are escaped")
        self.assertIn(";", out, "a command separator must survive verbatim")

    def test_an_ordinary_command_is_merely_wrapped(self):
        self.assertEqual('"claude --resume sess-abc"',
                         ops.tmux_quote("claude --resume sess-abc"))


class RespawnIfStampedTests(_SwapMixin, unittest.TestCase):
    """The atomic stamp-checked respawn, and above all its EVIDENCE rule.

    `if-shell` exits 0 whether or not its branch ran, so the helper needs proof.
    A pid delta is not proof: across a tmux server restart the before-read and
    the after-read can describe two different panes, so a correctly REJECTED
    dispatch still shows a changed pid. Reading that as success hands the caller
    a stranger's pane and pid — which `restore-confirm` would then
    liveness-confirm as the restored agent.
    """

    class _Seq:
        """Replays one scripted answer per call, in order."""

        def __init__(self, answers):
            self.answers = list(answers)
            self.calls: list[list[str]] = []

        def run(self, args, timeout=None):
            self.calls.append(list(args))
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            return answer

    def _run(self, answers, **kw):
        tmux = self.swap_tmux(self._Seq(answers))
        kw.setdefault("option", "@aitask_frozen")
        kw.setdefault("expect", "abc123")
        result = ops.respawn_if_stamped("%104", "claude --resume s", **kw)
        return result, tmux

    def _token_of(self, tmux) -> str:
        branch = next(c for c in tmux.calls if c and c[0] == "if-shell")[-1]
        return branch.split("@aitask_respawn_token ", 1)[1].split()[0]

    def test_the_dispatch_is_one_if_shell_carrying_the_whole_branch(self):
        _, tmux = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "tok\t%104\t51000\t9999\tabc123")],
            env={"A": "1", "B": "2"}, unset="@aitask_standin_ready")
        after_read = tmux.calls[-1]
        self.assertEqual("display-message", after_read[0])
        self.assertTrue(after_read[-1].endswith("\t#{@aitask_frozen}"),
                        "the after-read must carry the caller's stamp, so a "
                        "miss can say whether the pane is still ours (t1783)")
        dispatch = next(c for c in tmux.calls if c and c[0] == "if-shell")
        self.assertEqual(["if-shell", "-F", "-t", "%104"], dispatch[:4])
        self.assertEqual("#{==:#{@aitask_frozen},abc123}", dispatch[4],
                         "the stamp check must be the if-shell CONDITION, so the "
                         "server evaluates it in the same command-queue run")
        branch = dispatch[-1]
        self.assertIn("set-option -pu -t %104 @aitask_standin_ready ;", branch)
        self.assertIn("respawn-pane -k -e A=1 -e B=2 -t %104 ", branch)
        self.assertTrue(
            branch.rstrip().split(" ; ")[-1].startswith("set-option -p -t %104 "
                                                        "@aitask_respawn_token "),
            "the token must be written LAST, so its presence also proves the "
            "respawn ahead of it succeeded (an if-shell sequence aborts on error)")

    def test_the_token_is_fresh_on_every_call(self):
        seen = set()
        for _ in range(2):
            _, tmux = self._run([(0, "%104\t9999"), (0, ""), (0, "no\t%104\t51000\t9999\tabc123")])
            seen.add(self._token_of(tmux))
        self.assertEqual(2, len(seen),
                         "a reused token would let a STALE option read as this "
                         "call's evidence")

    def test_our_token_coming_back_is_the_only_success(self):
        class _Echo(self._Seq):
            def run(self, args, timeout=None):
                if args and args[0] == "display-message" and len(self.calls) >= 2:
                    tok = self.token
                    self.calls.append(list(args))
                    return 0, f"{tok}\t%104\t51000\t9999\tabc123"
                if args and args[0] == "if-shell":
                    self.token = args[-1].split("@aitask_respawn_token ", 1)[1].split()[0]
                return super().run(args, timeout)

        tmux = self.swap_tmux(_Echo([(0, "%104\t9999"), (0, "")]))
        fired, pane, pid, reason = ops.respawn_if_stamped(
            "%104", "cmd", option="@aitask_frozen", expect="abc123")
        self.assertEqual((True, "%104", 51000, ""), (fired, pane, pid, reason))
        self.assertIn(["set-option", "-pu", "-t", "%104", "@aitask_respawn_token"],
                      tmux.calls, "a per-attempt token must not outlive the attempt")

    def test_a_CHANGED_PID_WITHOUT_the_token_is_NOT_success(self):
        """The whole reason the token exists.

        This is what a server restart between the pre-read and the dispatch
        looks like from here: the branch was correctly rejected (no token), but
        the recorded `%N` now belongs to a stranger whose pid differs.
        """
        (fired, pane, pid, reason), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "\t%104\t77777\t12345\tf00dfeed")])
        self.assertFalse(fired, "a pid delta is not evidence that the branch ran")
        self.assertEqual(("", 0), (pane, pid),
                         "handing back a location would let the caller adopt a "
                         "stranger's pane as its restored agent")
        self.assertEqual("server-restarted", reason)

    def test_no_token_within_the_same_server_generation_is_a_stamp_mismatch(self):
        (fired, pane, pid, reason), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "\t%104\t77777\t9999\tf00dfeed")])
        self.assertEqual((False, "", 0, "stamp-mismatch"), (fired, pane, pid, reason))

    def test_no_token_with_our_stamp_intact_is_respawn_failed(self):
        """The one miss on which the pane is STILL the caller's (t1783).

        Same server, our stamp still on the pane, no token: the branch matched
        and the respawn did not take. A caller may unstamp or retry on this
        reason and on no other — every other miss means a stranger's pane.
        """
        (fired, pane, pid, reason), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "\t%104\t51000\t9999\tabc123")])
        self.assertEqual((False, "", 0, "respawn-failed"), (fired, pane, pid, reason))

    def test_a_foreign_token_is_not_ours(self):
        (fired, _, _, reason), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "somebodyelse\t%104\t51000\t9999\tf00dfeed")])
        self.assertFalse(fired)
        self.assertEqual("stamp-mismatch", reason)

    def test_a_failed_pre_read_dispatches_nothing_at_all(self):
        (fired, pane, pid, reason), tmux = self._run([(1, "")])
        self.assertEqual((False, "", 0, "pane-gone"), (fired, pane, pid, reason))
        self.assertEqual([], [c for c in tmux.calls if c and c[0] == "if-shell"],
                         "nothing may be dispatched at a pane we could not read")

    def test_an_EMPTY_pane_id_pre_read_is_a_gone_pane_and_dispatches_nothing(self):
        """`display-message -p -t <gone pane>` exits 0 and `#{pid}` STILL
        expands — only pane-scoped fields are empty (tmux 3.6a, live K4). So the
        pane id in the pre-read is the signal, never the rc or the server pid."""
        (fired, pane, pid, reason), tmux = self._run([(0, "\t9999")])
        self.assertEqual((False, "", 0, "pane-gone"), (fired, pane, pid, reason))
        self.assertEqual([], [c for c in tmux.calls if c and c[0] == "if-shell"])

    def test_a_short_after_read_is_not_success(self):
        (fired, _, _, reason), _ = self._run([(0, "%104\t9999"), (0, ""), (0, "tok\t%104")])
        self.assertEqual((False, "pane-gone"), (fired, reason))

    def test_a_four_field_after_read_is_a_missing_stamp_not_success(self):
        """The pre-t1783 shape: a fake still answering four fields must not
        read as a fired dispatch, whatever token it carries."""
        (fired, _, _, reason), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "tok\t%104\t51000\t9999")])
        self.assertEqual((False, "pane-gone"), (fired, reason))


class KillIfStampedTests(_SwapMixin, unittest.TestCase):
    """The atomic stamp-checked kill (t1783) and its tri-state verdict.

    A kill cannot carry a branch token (it would sit on the pane just killed),
    and it does not need one: the single `if-shell -F` dispatch is what keeps a
    recycled `%N` safe, and "the pane is gone" is all the caller acts on. The
    stamp and the server pid in the after-read NAME a non-firing dispatch; they
    never decide one.
    """

    _Seq = RespawnIfStampedTests._Seq

    def _run(self, answers, **kw):
        tmux = self.swap_tmux(self._Seq(answers))
        kw.setdefault("option", "@aitask_frozen")
        kw.setdefault("expect", "abc123")
        return ops.kill_if_stamped("%104", **kw), tmux

    def _dispatch(self, tmux):
        return next(c for c in tmux.calls if c and c[0] == "if-shell")

    def test_the_dispatch_is_one_if_shell_gating_a_kill_pane(self):
        _, tmux = self._run([(0, "%104\t9999"), (0, ""), (1, "")])
        self.assertEqual(
            ["if-shell", "-F", "-t", "%104", "#{==:#{@aitask_frozen},abc123}",
             "kill-pane -t %104"],
            self._dispatch(tmux),
            "the stamp check must be the if-shell CONDITION and the kill its "
            "only branch — nothing may sit between them")
        self.assertEqual([], [c for c in tmux.calls if c and c[0] == "kill-pane"],
                         "a bare kill-pane is the unguarded form this replaces")

    def test_window_true_gates_a_kill_window_by_pane_target(self):
        _, tmux = self._run([(0, "%104\t9999"), (0, ""), (1, "")], window=True)
        self.assertEqual("kill-window -t %104", self._dispatch(tmux)[-1])

    def test_a_pane_gone_after_the_dispatch_is_the_success(self):
        (verdict, reason), _ = self._run([(0, "%104\t9999"), (0, ""), (1, "")])
        self.assertEqual(("gone", ""), (verdict, reason))

    def test_an_empty_after_read_is_gone_too(self):
        # `display-message -p -t <gone pane>` can exit 0 with empty output.
        (verdict, reason), _ = self._run([(0, "%104\t9999"), (0, ""), (0, "\t\t")])
        self.assertEqual(("gone", ""), (verdict, reason))

    def test_our_stamp_still_present_means_the_kill_failed(self):
        (verdict, reason), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "%104\tabc123\t9999")])
        self.assertEqual(("present", "kill-failed"), (verdict, reason))

    def test_a_foreign_stamp_on_a_new_server_names_the_restart(self):
        """The race this exists for: nothing was killed, and the reason says
        why the stranger's pane is still there."""
        (verdict, reason), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "%104\tf00dfeed\t12345")])
        self.assertEqual(("present", "server-restarted"), (verdict, reason))

    def test_a_foreign_stamp_on_the_same_server_is_a_stamp_mismatch(self):
        (verdict, reason), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "%104\tf00dfeed\t9999")])
        self.assertEqual(("present", "stamp-mismatch"), (verdict, reason))

    def test_the_pre_read_asks_for_the_pane_id_and_the_server_pid(self):
        _, tmux = self._run([(0, "%104\t9999"), (0, ""), (1, "")])
        self.assertEqual(["display-message", "-p", "-t", "%104", "#{pane_id}\t#{pid}"],
                         tmux.calls[0])

    def test_an_unreachable_tmux_is_unknown_and_dispatches_nothing(self):
        """"cannot ask" is NOT "already gone" — the V9 hole, kill-side."""
        (verdict, reason), tmux = self._run([(ops.TMUX_UNREACHABLE, "")])
        self.assertEqual("unknown", verdict)
        self.assertEqual("tmux unreachable", reason)
        self.assertEqual([], [c for c in tmux.calls if c and c[0] == "if-shell"],
                         "nothing may be dispatched at a pane we could not read")

    def test_an_unreachable_after_read_is_unknown(self):
        (verdict, _), _ = self._run(
            [(0, "%104\t9999"), (0, ""), (ops.TMUX_UNREACHABLE, "")])
        self.assertEqual("unknown", verdict,
                         "losing tmux after the dispatch proves nothing about "
                         "the pane — the caller must not delete on it")

    def test_a_pane_gone_before_the_dispatch_is_gone_with_nothing_sent(self):
        (verdict, reason), tmux = self._run([(1, "")])
        self.assertEqual(("gone", "pane-gone"), (verdict, reason))
        self.assertEqual([], [c for c in tmux.calls if c and c[0] == "if-shell"])

    def test_an_EMPTY_pane_id_pre_read_is_gone_too(self):
        """Real tmux answers a gone pane with exit 0 and the server pid still
        expanded (K4): the empty pane id is what says gone."""
        (verdict, reason), tmux = self._run([(0, "\t9999")])
        self.assertEqual(("gone", "pane-gone"), (verdict, reason))
        self.assertEqual([], [c for c in tmux.calls if c and c[0] == "if-shell"])

class SeamRuleTests(unittest.TestCase):
    """Case 4 — no engine module import-aliases a swapped name."""

    def test_no_engine_binds_a_global_to_the_original_store_or_client(self):
        banned = {id(ops.store): "store", id(ops._TMUX): "_TMUX"}
        offenders: list[str] = []
        checked: list[str] = []
        for mod_name in ENGINE_MODULES:
            module = sys.modules.get(mod_name)
            if module is None:
                try:
                    module = __import__(mod_name)
                except ImportError:
                    continue          # not shipped yet (agent_restore, t1705_5)
            checked.append(mod_name)
            for name, value in vars(module).items():
                if id(value) in banned:
                    offenders.append(f"{mod_name}.{name} -> agent_frozen_ops.{banned[id(value)]}")
        self.assertIn("agent_freeze", checked,
                      "anti-vacuity: the engine list must reach at least agent_freeze")
        self.assertEqual(offenders, [], (
            "These engine globals are import-time ALIASES of a swapped name. The "
            "tests replace `agent_frozen_ops.store` / `._TMUX` in place, and an "
            "alias binds the original object, so the swap is silently bypassed. "
            f"Call them through the module instead — `frozen_ops.store(...)`: {offenders}"))

    def test_agent_freeze_reaches_the_shared_module_itself(self):
        self.assertIs(agent_freeze.frozen_ops, ops,
                      "agent_freeze must hold the module object, not a copy of its members")


class DependencyArrowTests(unittest.TestCase):
    """Case 5 — the shared module never depends on an engine."""

    def test_the_source_imports_neither_engine(self):
        src = Path(ops.__file__).read_text()
        code = "\n".join(
            line for line in src.splitlines()
            if line.startswith(("import ", "from ")) or line.lstrip().startswith(("import ", "from "))
        )
        for engine in ENGINE_MODULES:
            self.assertNotIn(engine, code, (
                f"agent_frozen_ops must never import {engine}. Reconcile has to settle "
                "abandoned restores with no coordinator present, so nothing it depends "
                "on may reach back toward one."))

    def test_no_engine_module_object_is_bound_in_the_namespace(self):
        bound = [n for n, v in vars(ops).items()
                 if getattr(v, "__name__", None) in ENGINE_MODULES]
        self.assertEqual(bound, [], f"engine modules bound in agent_frozen_ops: {bound}")


class SeamGateTests(unittest.TestCase):
    """Case 6 — the failure/pause seams are test-mode-gated and per-engine."""

    def setUp(self):
        for var in ("AITASKS_TEST_MODE", "AITASKS_FREEZE_FAIL_AT",
                    "AITASKS_RESTORE_FAIL_AT", "AITASKS_FROZEN_PAUSE_AT"):
            os.environ.pop(var, None)
            self.addCleanup(os.environ.pop, var, None)

    def test_test_mode_is_true_only_for_the_exact_value(self):
        self.assertFalse(ops.test_mode())
        os.environ["AITASKS_TEST_MODE"] = "0"
        self.assertFalse(ops.test_mode())
        os.environ["AITASKS_TEST_MODE"] = "yes"
        self.assertFalse(ops.test_mode())
        os.environ["AITASKS_TEST_MODE"] = "1"
        self.assertTrue(ops.test_mode())

    def test_fail_at_raises_only_under_test_mode(self):
        fail_at = ops.make_fail_at("AITASKS_FREEZE_FAIL_AT")
        os.environ["AITASKS_FREEZE_FAIL_AT"] = "begin"
        fail_at("begin")            # inert: no AITASKS_TEST_MODE
        os.environ["AITASKS_TEST_MODE"] = "1"
        with self.assertRaises(ops.StageFailure) as caught:
            fail_at("begin")
        self.assertEqual(caught.exception.stage, "begin")
        fail_at("commit")           # a different stage is not the armed one

    def test_the_two_engines_seams_are_isolated(self):
        """The reason `make_fail_at` is a factory rather than one function."""
        os.environ["AITASKS_TEST_MODE"] = "1"
        os.environ["AITASKS_RESTORE_FAIL_AT"] = "begin"
        freeze_fail = ops.make_fail_at("AITASKS_FREEZE_FAIL_AT")
        restore_fail = ops.make_fail_at("AITASKS_RESTORE_FAIL_AT")
        freeze_fail("begin")        # the restore seam must not fire here
        with self.assertRaises(ops.StageFailure):
            restore_fail("begin")

    def test_the_shipped_freeze_engine_uses_its_own_variable(self):
        self.assertEqual(getattr(agent_freeze._fail_at, "env_var", None),
                         "AITASKS_FREEZE_FAIL_AT")

    def test_pause_at_is_inert_without_test_mode(self):
        # A live SIGSTOP would hang the runner, so only the inert path is driven
        # here; `tests/test_freeze_engine_live.sh` exercises the armed one.
        os.environ["AITASKS_FROZEN_PAUSE_AT"] = "respawn"
        ops.pause_at("respawn")
        os.environ["AITASKS_TEST_MODE"] = "1"
        ops.pause_at("some-other-stage")


class IntOrZeroTests(unittest.TestCase):
    def test_missing_and_malformed_fields_degrade_to_zero(self):
        for value in (None, "", "nope", [], {}):
            with self.subTest(value=value):
                self.assertEqual(ops.int_or_zero(value), 0)

    def test_numeric_fields_parse(self):
        self.assertEqual(ops.int_or_zero("4242"), 4242)
        self.assertEqual(ops.int_or_zero(7), 7)


class RestoreSurvivorRuleTests(unittest.TestCase):
    """`is_restore_survivor` — the ONE rule restore, reopen and drop share (t1875).

    A live pane claiming the record through a restore attempt is an agent the
    record does not track, unless the pane proves a stand-in of that record is
    mounted in it. Nothing about the record's `pane_id` enters the rule.
    """

    R, OTHER = "7f3a2c1d", "0badf00d"
    MARK = "7f3a2c1d:deadbeef"
    NAME = "aitask-restore-7f3a2c1d-deadbeef"

    def test_truth_table(self):
        cases = [
            # window, mark, ready, dead -> survivor?
            ("agent-x", self.MARK, "", False, True),        # marked, renamed
            (self.NAME, "", "", False, True),               # name only
            (self.NAME, self.MARK, "", False, True),
            ("agent-x", self.MARK, self.R, False, False),   # a mounted stand-in
            ("agent-x", self.MARK, self.OTHER, False, True),  # someone else's ready
            ("agent-x", self.MARK, "", True, False),        # dead: not LIVE
            ("agent-x", "0badf00d:deadbeef", "", False, False),   # another record
            ("aitask-restore-0badf00d-deadbeef", "", "", False, False),
            ("aitask-reopen-7f3a2c1d-deadbeef", "", "", False, False),  # a VIEWER attempt
            ("agent-x", "", "", False, False),              # no claim at all
            ("agent-x", "garbage", "", False, False),
        ]
        for window, mark, ready, dead, expect in cases:
            with self.subTest(window=window, mark=mark, ready=ready, dead=dead):
                self.assertEqual(expect, ops.is_restore_survivor(
                    self.R, window, mark, ready, dead))

    def test_the_mark_wins_over_the_name(self):
        self.assertEqual(self.OTHER, ops.restore_attempt_record(
            self.NAME, "0badf00d:deadbeef"))

    def test_name_and_value_shapes(self):
        self.assertEqual(self.NAME, ops.restore_attempt_name(self.R, "deadbeefcafe"))
        self.assertEqual(self.MARK, ops.restore_attempt_value(self.R, "deadbeefcafe"))


class _Checked:
    def __init__(self, outcome, stdout=""):
        self.outcome, self.rc, self.stdout, self.stderr = outcome, 0, stdout, ""


class FindRestoreSurvivorsTests(unittest.TestCase):
    R = "7f3a2c1d"

    def _with(self, answer):
        class _T:
            calls = []

            def run_checked(self, args):
                self.calls.append(list(args))
                return answer

            def run(self, args, timeout=None):
                raise AssertionError("the scan must say WHY it failed: run_checked")
        prev = ops._TMUX
        ops._TMUX = _T()
        self.addCleanup(setattr, ops, "_TMUX", prev)
        return ops._TMUX

    def row(self, pane, window="agent-x", mark="", ready="", dead="0"):
        return "\t".join([pane, "5000", dead, "aitasks", window, mark, ready])

    def test_no_server_is_a_definite_empty_answer(self):
        """A restore after a machine restart must still be able to bootstrap."""
        self._with(_Checked("no_server"))
        self.assertEqual([], ops.find_restore_survivors(self.R))

    def test_a_failed_scan_is_None_so_callers_fail_closed(self):
        self._with(_Checked("failed"))
        self.assertIsNone(ops.find_restore_survivors(self.R))

    def test_it_scans_the_whole_server(self):
        tmux = self._with(_Checked("ok", ""))
        ops.find_restore_survivors(self.R)
        self.assertIn("-a", tmux.calls[0])

    def test_live_and_dead_survivors_are_reported_viewers_are_not(self):
        out = "\n".join([
            self.row("%1", mark=f"{self.R}:deadbeef"),                    # live survivor
            self.row("%2", mark=f"{self.R}:deadbeef", dead="1"),          # dead survivor
            self.row("%3", mark=f"{self.R}:deadbeef", ready=self.R),      # settled viewer
            self.row("%4", mark=f"{self.R}:deadbeef", ready=self.R, dead="1"),
            self.row("%5", mark="0badf00d:deadbeef"),                     # another record
            self.row("%6"),
        ])
        self._with(_Checked("ok", out))
        hits = ops.find_restore_survivors(self.R)
        self.assertEqual([("%1", "0"), ("%2", "1")],
                         [(h["pane_id"], h["dead"]) for h in hits])

    def test_the_last_rows_empty_trailing_options_survive(self):
        """A whole-buffer strip would eat the last row's empty option fields."""
        self._with(_Checked("ok", self.row("%9", window=f"aitask-restore-{self.R}-deadbeef")
                            + "\n"))
        self.assertEqual(["%9"], [h["pane_id"] for h in ops.find_restore_survivors(self.R)])


class GuardedClearTests(unittest.TestCase):
    """The mark / stamp clears are ONE value-guarded dispatch each (t1875)."""

    def setUp(self):
        self.calls = []
        prev = ops._TMUX
        test = self

        class _T:
            def run(self, args, timeout=None):
                test.calls.append(list(args))
                return 0, ""
        ops._TMUX = _T()
        self.addCleanup(setattr, ops, "_TMUX", prev)

    def test_clear_restore_attempt_is_guarded_on_the_exact_value(self):
        ops.clear_restore_attempt("%5", "7f3a2c1d:deadbeef")
        self.assertEqual([["if-shell", "-F", "-t", "%5",
                           "#{==:#{@aitask_restore_attempt},7f3a2c1d:deadbeef}",
                           "set-option -pu -t %5 @aitask_restore_attempt"]], self.calls)

    def test_clear_stamp_if_is_guarded_on_the_record(self):
        ops.clear_stamp_if("%5", "7f3a2c1d")
        self.assertEqual("#{==:#{@aitask_frozen},7f3a2c1d}", self.calls[0][4])

    def test_retire_restore_marks_issues_both_guarded_clears(self):
        """The stamp on the record, the mark on the attempt nonce (t2045)."""
        ops.retire_restore_marks("%5", "7f3a2c1d", "deadbeef" + "0" * 24)
        self.assertEqual(["#{==:#{@aitask_frozen},7f3a2c1d}",
                          "#{==:#{@aitask_restore_attempt},7f3a2c1d:deadbeef}"],
                         [c[4] for c in self.calls])

    def test_retire_restore_marks_without_a_pane_dispatches_nothing(self):
        ops.retire_restore_marks("", "7f3a2c1d", "deadbeef" + "0" * 24)
        self.assertEqual([], self.calls)

    def test_retire_restore_marks_without_a_nonce_still_clears_the_stamp(self):
        """No nonce derives no mark value; the stamp is still retired."""
        ops.retire_restore_marks("%5", "7f3a2c1d", "")
        self.assertEqual(["#{==:#{@aitask_frozen},7f3a2c1d}"],
                         [c[4] for c in self.calls])

    def test_malformed_values_dispatch_nothing(self):
        ops.clear_restore_attempt("%5", "x,}")
        ops.clear_stamp_if("%5", "")
        ops.clear_restore_attempt("", "7f3a2c1d:deadbeef")
        self.assertEqual([], self.calls)

    def test_clear_stamp_if_with_a_pid_guards_on_both_in_one_dispatch(self):
        """A record id is reused across freeze cycles: only the pid tells the
        restored agent's stale stamp from a re-frozen stand-in's (t2062)."""
        ops.clear_stamp_if("%5", "7f3a2c1d", 4242)
        self.assertEqual([["if-shell", "-F", "-t", "%5",
                           "#{&&:#{==:#{@aitask_frozen},7f3a2c1d},"
                           "#{==:#{pane_pid},4242}}",
                           "set-option -pu -t %5 @aitask_frozen"]], self.calls)

    def test_retire_restore_marks_passes_the_pid_to_the_stamp_clear(self):
        ops.retire_restore_marks("%5", "7f3a2c1d", "deadbeef" + "0" * 24, 4242)
        self.assertEqual(
            ["#{&&:#{==:#{@aitask_frozen},7f3a2c1d},#{==:#{pane_pid},4242}}",
             "#{==:#{@aitask_restore_attempt},7f3a2c1d:deadbeef}"],
            [c[4] for c in self.calls])


class MarksLeftTests(unittest.TestCase):
    """`restore_marks_left`: the read-back that proves a retirement (t2062).

    `if-shell` answers 0 even when its branch fails, so this read — not any
    dispatch's rc — is what a caller reports from.
    """

    RID = "7f3a2c1d"

    def _answer(self, rc, *, pid="4242", frozen="", mark=""):
        test = self
        test.calls = []
        out = "\t".join(["%5", pid, "aitasks", "agent-x", "@3", frozen, mark])

        class _T:
            def run(self, args, timeout=None):
                test.calls.append(list(args))
                return rc, out + "\n"
        prev = ops._TMUX
        ops._TMUX = _T()
        self.addCleanup(setattr, ops, "_TMUX", prev)

    def test_nothing_left_is_empty(self):
        self._answer(0)
        self.assertEqual("", ops.restore_marks_left("%5", self.RID, 4242))
        self.assertEqual(["display-message"], [c[0] for c in self.calls],
                         "a read, never a write")

    def test_a_kept_stamp_and_mark_are_both_reported(self):
        self._answer(0, frozen=self.RID, mark=f"{self.RID}:deadbeef")
        self.assertEqual("marks_retained:stamp,mark",
                         ops.restore_marks_left("%5", self.RID, 4242))

    def test_a_mark_under_another_nonce_of_this_record_still_counts(self):
        """What the t2066 recovery failed to clear is as left as any other."""
        self._answer(0, mark=f"{self.RID}:0000beef")
        self.assertEqual("marks_retained:mark",
                         ops.restore_marks_left("%5", self.RID, 4242))

    def test_another_records_marks_are_not_ours(self):
        self._answer(0, frozen="0badf00d", mark="0badf00d:12345678")
        self.assertEqual("", ops.restore_marks_left("%5", self.RID, 4242))

    def test_a_pane_no_longer_running_the_agent_is_not_reported(self):
        """Re-frozen since: the stand-in's stamp is legitimate, not left over."""
        self._answer(0, pid="8888", frozen=self.RID)
        self.assertEqual("", ops.restore_marks_left("%5", self.RID, 4242))

    def test_a_gone_pane_leaves_nothing(self):
        self._answer(1)
        self.assertEqual("", ops.restore_marks_left("%5", self.RID, 4242))

    def test_an_unreachable_tmux_is_unverified_never_clean(self):
        self._answer(ops.TMUX_UNREACHABLE)
        self.assertEqual("marks_unverified",
                         ops.restore_marks_left("%5", self.RID, 4242))


class _PaneWorld:
    """A pane-state fake for the window-name primitives (t1883).

    Renders any ``#{key}`` from the pane dict (a missing key renders empty, as a
    user option does on real tmux) and interprets the `if-shell -F` equality
    guard, so a guard that does not match really declines. ``before_dispatch``
    runs just before an `if-shell` is evaluated — the slot a concurrent rename
    races into.
    """

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.panes: dict[str, dict] = {}
        self.unreachable = False
        self.kill_takes = True
        self.before_dispatch = None

    def add(self, pane_id: str, session: str, window: str, **opts: str) -> None:
        pane = {"pane_id": pane_id, "pane_pid": str(10000 + int(pane_id[1:])),
                "session_name": session, "window_name": window,
                "window_id": f"@{pane_id[1:]}"}
        pane.update(opts)
        self.panes[pane_id] = pane

    def _render(self, fmt: str, pane: dict) -> str:
        import re
        return re.sub(r"#\{([@a-z_]+)\}", lambda m: pane.get(m.group(1), ""), fmt)

    def run(self, args, timeout=None):
        import re
        self.calls.append(list(args))
        if self.unreachable:
            return ops.TMUX_UNREACHABLE, ""
        verb = args[0]
        if verb == "display-message":
            pane = self.panes.get(args[3])
            return (1, "") if pane is None else (0, self._render(args[4], pane))
        if verb == "list-panes":
            session = args[args.index("-t") + 1][1:-1]
            return 0, "\n".join(self._render(args[-1], p) for p in self.panes.values()
                                if p["session_name"] == session)
        if verb == "if-shell":
            if self.before_dispatch is not None:
                self.before_dispatch(self)
            pane = self.panes.get(args[3])
            m = re.fullmatch(r"#\{==:#\{([@a-z_]+)\},(.*)\}", args[4])
            assert m, f"unsupported condition {args[4]!r}"
            if pane is None or pane.get(m.group(1), "") != m.group(2):
                return 0, ""
            cmd = args[5]
            if cmd.startswith("kill-window") and self.kill_takes:
                del self.panes[args[3]]
            elif cmd.startswith("rename-window"):
                pane["window_name"] = cmd.split(" ", 3)[3].strip('"')
            return 0, ""
        raise AssertionError(f"unsupported tmux call {args!r}")


class WindowNamePrimitiveTests(_SwapMixin, unittest.TestCase):
    """The window-name primitives restore and reopen share (t1883)."""

    def setUp(self):
        self.world = self.swap_tmux(_PaneWorld())

    # -- window_facts ----------------------------------------------------------
    def test_window_facts_reads_every_key_of_a_present_pane(self):
        self.world.add("%5", "aitasks", "agent-x", **{"@aitask_frozen": "7f3a2c1d",
                                                     "@aitask_restore_attempt": "7f3a2c1d:deadbeef"})
        self.assertEqual(
            {"pane_id": "%5", "pane_pid": "10005", "session": "aitasks",
             "window": "agent-x", "window_id": "@5", "frozen": "7f3a2c1d",
             "mark": "7f3a2c1d:deadbeef"},
            ops.window_facts("%5"))

    def test_window_facts_of_a_gone_pane_is_empty(self):
        self.assertEqual({}, ops.window_facts("%5"))

    def test_window_facts_of_an_empty_row_is_empty(self):
        """`display-message -p -t <gone pane>` can exit 0 with nothing to say."""
        self.swap_tmux(_FakeTmux(0, ""))
        self.assertEqual({}, ops.window_facts("%5"))

    def test_window_facts_when_tmux_is_unreachable_is_none(self):
        self.world.unreachable = True
        self.assertIsNone(ops.window_facts("%5"))

    # -- find_pane_by_window_name ------------------------------------------------
    def test_lookup_finds_the_one_pane_under_the_name(self):
        self.world.add("%5", "aitasks", "aitask-restore-7f3a2c1d-deadbeef")
        self.world.add("%6", "other", "aitask-restore-7f3a2c1d-deadbeef")
        self.assertEqual(("found", "%5", 10005),
                         ops.find_pane_by_window_name("aitasks",
                                                      "aitask-restore-7f3a2c1d-deadbeef"))
        target = self.world.calls[-1][self.world.calls[-1].index("-t") + 1]
        self.assertEqual("=aitasks:", target, "a bare =<s> can resolve as a window (t1874)")

    def test_lookup_with_no_such_window_is_none(self):
        self.world.add("%5", "aitasks", "agent-x")
        self.assertEqual(("none", "", 0), ops.find_pane_by_window_name("aitasks", "w"))

    def test_lookup_with_two_hits_is_unknown(self):
        self.world.add("%5", "aitasks", "w")
        self.world.add("%6", "aitasks", "w")
        self.assertEqual(("unknown", "", 0), ops.find_pane_by_window_name("aitasks", "w"))

    def test_lookup_with_an_unparseable_pid_is_unknown(self):
        self.world.add("%5", "aitasks", "w", pane_pid="x")
        self.assertEqual(("unknown", "", 0), ops.find_pane_by_window_name("aitasks", "w"))

    def test_lookup_when_tmux_is_unreachable_is_unknown(self):
        self.world.unreachable = True
        self.assertEqual(("unknown", "", 0), ops.find_pane_by_window_name("aitasks", "w"))

    # -- kill_window_read / kill_window_if ----------------------------------------
    def test_a_pane_gone_before_the_kill_dispatches_nothing(self):
        self.assertEqual(("gone", "pane-gone"),
                         ops.kill_window_if("%5", ops.window_name_condition("w")))
        self.assertEqual([], [c for c in self.world.calls if c[0] == "if-shell"])

    def test_a_matching_condition_kills_in_one_dispatch(self):
        self.world.add("%5", "aitasks", "w")
        self.assertEqual(("gone", ""),
                         ops.kill_window_if("%5", ops.window_name_condition("w")))
        (dispatch,) = [c for c in self.world.calls if c[0] == "if-shell"]
        self.assertEqual(["if-shell", "-F", "-t", "%5", "#{==:#{window_name},w}",
                          "kill-window -t %5"], dispatch)

    def test_a_kill_that_does_not_take_is_kill_failed_with_the_after_read(self):
        self.world.add("%5", "aitasks", "w")
        self.world.kill_takes = False
        verdict, reason, after = ops.kill_window_read("%5", ops.window_name_condition("w"))
        self.assertEqual(("present", "kill-failed", "w"), (verdict, reason, after["window"]))

    def test_a_rename_race_is_still_kill_failed_here(self):
        """The shared kill does not label WHY — each coordinator does (t1883)."""
        self.world.add("%5", "aitasks", "w")

        def rename(world):
            world.panes["%5"]["window_name"] = "renamed-meanwhile"
        self.world.before_dispatch = rename
        verdict, reason, after = ops.kill_window_read("%5", ops.window_name_condition("w"))
        self.assertEqual(("present", "kill-failed"), (verdict, reason))
        self.assertEqual("renamed-meanwhile", after["window"],
                         "the after-read lets a caller label the race without another read")
        self.assertEqual(("present", "kill-failed"),
                         ops.kill_window_if("%5", ops.window_name_condition("w")))

    def test_an_unreachable_server_is_unknown(self):
        self.world.unreachable = True
        self.assertEqual(("unknown", "tmux unreachable", None),
                         ops.kill_window_read("%5", ops.window_name_condition("w")))

    # -- rename_window_if_stamped ---------------------------------------------------
    def test_a_stamped_window_is_renamed_and_verified(self):
        self.world.add("%5", "aitasks", "attempt", **{"@aitask_frozen": "7f3a2c1d"})
        self.assertTrue(ops.rename_window_if_stamped("%5", "7f3a2c1d", "agent-x"))
        self.assertEqual("agent-x", self.world.panes["%5"]["window_name"])
        (dispatch,) = [c for c in self.world.calls if c[0] == "if-shell"]
        self.assertEqual("#{==:#{@aitask_frozen},7f3a2c1d}", dispatch[4])

    def test_an_unstamped_window_is_not_renamed(self):
        self.world.add("%5", "aitasks", "attempt", **{"@aitask_frozen": "0badf00d"})
        self.assertFalse(ops.rename_window_if_stamped("%5", "7f3a2c1d", "agent-x"))
        self.assertEqual("attempt", self.world.panes["%5"]["window_name"])

    def test_no_dispatch_only_verifies(self):
        self.world.add("%5", "aitasks", "attempt", **{"@aitask_frozen": "7f3a2c1d"})
        self.assertFalse(ops.rename_window_if_stamped("%5", "7f3a2c1d", "agent-x",
                                                      dispatch=False))
        self.assertEqual([], [c for c in self.world.calls if c[0] == "if-shell"])


# --- t2462_1: close, keepalive, strict absence, exited-viewer respawn ----------

sys.path.insert(0, str(REPO_ROOT / "tests" / "lib"))
from frozen_window_fake import WindowTmux  # noqa: E402
import helper_panes  # noqa: E402
from monitor import monitor_core as _mc  # noqa: E402

RID = "7f3a2c1d"
_RespawnSeq = RespawnIfStampedTests._Seq


class KillIfStampedWindowBindingTests(_SwapMixin, unittest.TestCase):
    """`window_id` binds the guarded kill to one window (t2462_1, R7)."""

    def test_without_window_id_the_condition_is_byte_identical(self):
        tmux = self.swap_tmux(_RespawnSeq([(0, "%104\t9999"), (0, ""), (1, "")]))
        ops.kill_if_stamped("%104", option="@aitask_frozen", expect="abc123")
        (dispatch,) = [c for c in tmux.calls if c[0] == "if-shell"]
        self.assertEqual("#{==:#{@aitask_frozen},abc123}", dispatch[4])

    def test_with_window_id_the_window_is_part_of_the_condition(self):
        tmux = self.swap_tmux(_RespawnSeq([(0, "%104\t9999"), (0, ""), (1, "")]))
        ops.kill_if_stamped("%104", option="@aitask_frozen", expect="abc123",
                            window_id="@7")
        (dispatch,) = [c for c in tmux.calls if c[0] == "if-shell"]
        self.assertEqual(
            "#{&&:#{==:#{@aitask_frozen},abc123},#{==:#{window_id},@7}}",
            dispatch[4])

    def test_a_pane_moved_to_another_window_is_not_killed(self):
        world = self.swap_tmux(WindowTmux())
        s = world.add_session("aitasks")
        w1, w2 = world.add_window(s), world.add_window(s)
        viewer = world.add_pane(w1, **{"@aitask_frozen": RID})
        world.add_pane(w2)
        world.move_pane(viewer, w2)
        verdict, reason = ops.kill_if_stamped(
            viewer, option="@aitask_frozen", expect=RID, window_id=w1)
        self.assertEqual(("present", "kill-failed"), (verdict, reason))
        self.assertIn(viewer, world.panes, "the moved viewer must survive")
        verdict, _ = ops.kill_if_stamped(
            viewer, option="@aitask_frozen", expect=RID, window_id=w2)
        self.assertEqual("gone", verdict, "bound to its NEW window it is killed")

    def test_a_malformed_window_id_is_refused(self):
        self.swap_tmux(_RespawnSeq([(0, "%104\t9999")]))
        with self.assertRaises(ValueError):
            ops.kill_if_stamped("%104", option="@aitask_frozen", expect="x",
                                window_id="@7}")


class StandinIdentityTests(_SwapMixin, unittest.TestCase):
    """t2528: is the pane still the approved stand-in? One strict read."""

    _Seq = RespawnIfStampedTests._Seq

    def _id(self, answer):
        self.swap_tmux(self._Seq([answer]))
        return ops.standin_identity("%104", "abc123", 5151)

    def test_verdicts(self):
        good = "%104\tabc123\t5151\t0\t@7\t9999\n"
        cases = [
            ((0, good), ("match", "@7")),
            ((0, good.replace("abc123", "other1")), ("mismatch", "")),
            ((0, good.replace("5151", "5152")), ("mismatch", "")),
            ((0, good.replace("\t0\t@7", "\t1\t@7")), ("mismatch", "")),
            ((0, "\t\t\t\t\t9999\n"), ("mismatch", "")),  # verified gone
            ((1, ""), ("unknown", "")),
            ((ops.TMUX_UNREACHABLE, ""), ("unknown", "")),
            ((0, "%104\tabc123\t5151\n"), ("unknown", "")),  # short reply
            ((0, good.replace("@7", "x7")), ("unknown", "")),
            ((0, good.replace("9999", "")), ("unknown", "")),
        ]
        for answer, want in cases:
            with self.subTest(answer=answer):
                self.assertEqual(want, self._id(answer))


class KillStandinAckedTests(_SwapMixin, unittest.TestCase):
    """t2528: the pane-only kill whose success is a server-scoped ack."""

    _Seq = RespawnIfStampedTests._Seq

    def _kill(self, answers, **kw):
        tmux = self.swap_tmux(self._Seq(answers))
        kw.setdefault("record_id", "abc123")
        kw.setdefault("pid", 5151)
        kw.setdefault("window_id", "@7")
        return ops.kill_standin_acked("%104", **kw), tmux

    GONE = (0, "\t9999\n")

    def test_dispatch_binds_stamp_pid_and_window_and_acks_last(self):
        (verdict, _), tmux = self._kill([(0, ""), (0, "1\n"), (0, ""),
                                         self.GONE])
        self.assertEqual("killed", verdict)
        dispatch = tmux.calls[0]
        self.assertEqual(["if-shell", "-F", "-t", "%104"], dispatch[:4])
        self.assertEqual(
            "#{&&:#{==:#{@aitask_frozen},abc123},"
            "#{&&:#{==:#{pane_pid},5151},#{==:#{window_id},@7}}}", dispatch[4])
        kill, ack = dispatch[5].split(" ; ")
        self.assertEqual("kill-pane -t %104", kill)
        self.assertRegex(ack, r"^set-option -s @aitask_kill_ack_[0-9a-f]{16} 1$")
        name = ack.split()[2]
        self.assertEqual(["show-options", "-sqv", name], tmux.calls[1])
        self.assertEqual(["set-option", "-su", name], tmux.calls[2])
        self.assertNotIn("kill-window", " ".join(" ".join(c) for c in tmux.calls))

    def test_verdict_table(self):
        cases = [
            ([(0, ""), (0, "\n")], ("not-fired", "no ack")),
            ([(1, ""), (0, "\n")], ("not-fired", "no ack")),
            ([(0, ""), (0, "1\n"), (0, ""), (0, "%104\t9999\n")],
             ("unverified", "pane still present")),
            ([(0, ""), (0, "1\n"), (0, ""), (1, "")],
             ("unverified", "after-read unknown")),
            ([(0, ""), (1, "")], ("unverified", "ack unreadable")),
            ([(ops.TMUX_UNREACHABLE, "")], ("unknown", "tmux unreachable")),
            ([(0, ""), (ops.TMUX_UNREACHABLE, "")],
             ("unknown", "tmux unreachable")),
        ]
        for answers, want in cases:
            with self.subTest(answers=answers):
                self.assertEqual(want, self._kill(answers)[0])

    def test_each_call_uses_a_fresh_ack(self):
        names = set()
        for _ in range(3):
            _, tmux = self._kill([(0, ""), (0, "\n")])
            names.add(tmux.calls[0][5].split(" ; ")[1].split()[2])
        self.assertEqual(3, len(names))

    def test_bad_arguments_are_refused_before_any_dispatch(self):
        for kw in ({"window_id": "7"}, {"pid": 0}, {"pid": True},
                   {"record_id": "a b"}):
            with self.subTest(kw=kw):
                tmux = self.swap_tmux(self._Seq([(0, "")]))
                with self.assertRaises(ValueError):
                    ops.kill_standin_acked(
                        "%104", **{"record_id": "abc123", "pid": 5151,
                                   "window_id": "@7", **kw})
                self.assertEqual([], tmux.calls)
        with self.assertRaises(ValueError):
            ops.kill_standin_acked("104", record_id="abc123", pid=1,
                                   window_id="@7")


class StrictPaneReadTests(_SwapMixin, unittest.TestCase):
    """Positive absence evidence (R3, R4): only a well-formed rc-0 empty-pane
    reply with a server pid is `gone`; legacy readers keep their answers."""

    def _strict(self, rc, out):
        self.swap_tmux(_FakeTmux(rc, out))
        return ops.probe_pane_strict("%104")[0]

    def test_the_verdict_table(self):
        table = [
            ((ops.TMUX_UNREACHABLE, ""), "unknown"),
            ((1, ""), "unknown"),
            ((0, "%104\tabc\t0\t@3"), "unknown"),          # short
            ((0, "%104\tabc\t0\t@3\t9999\textra"), "unknown"),  # long
            ((0, "\t\t\t\t"), "unknown"),                   # empty server pid
            ((0, "\t\t\t\tnope"), "unknown"),               # non-numeric pid
            ((0, "%999\tabc\t0\t@3\t9999"), "unknown"),     # another pane
            ((0, "\t\t\t\t9999\n"), "gone"),
            ((0, "%104\tabc\t0\t@3\t9999\n"), "present"),
        ]
        for (rc, out), want in table:
            with self.subTest(rc=rc, out=out):
                self.assertEqual(want, self._strict(rc, out))

    def test_present_facts_are_named(self):
        self.swap_tmux(_FakeTmux(0, "%104\tabc\t1\t@3\t9999\n"))
        self.assertEqual(
            ("present", {"pane_id": "%104", "frozen": "abc", "dead": "1",
                         "window_id": "@3", "server_pid": "9999"}),
            ops.probe_pane_strict("%104"))

    def test_the_legacy_readers_keep_their_answers(self):
        for rc, out in ((1, ""), (0, "%104"), (0, "a\tb\tc\td")):
            with self.subTest(rc=rc, out=out):
                self.swap_tmux(_FakeTmux(rc, out))
                self.assertEqual("gone", ops.probe_pane("%104")[0])
                self.assertEqual("", ops._pre_read("%104")[0])

    def test_pre_read_verdict_table(self):
        table = [
            ((ops.TMUX_UNREACHABLE, ""), ("unknown", "", "")),
            ((1, ""), ("unknown", "", "")),
            ((0, "%104"), ("unknown", "", "")),
            ((0, "%104\t9999\tx"), ("unknown", "", "")),
            ((0, "\t"), ("unknown", "", "")),
            ((0, "\t9999"), ("absent", "", "")),
            ((0, "%104\t9999"), ("present", "%104", "9999")),
        ]
        for (rc, out), want in table:
            with self.subTest(rc=rc, out=out):
                self.swap_tmux(_FakeTmux(rc, out))
                self.assertEqual(want, ops._pre_read_verdict("%104"))


class RespawnRequireDeadTests(_SwapMixin, unittest.TestCase):
    """`respawn_if_stamped(require_dead=True)` (t2462_1, R3)."""

    def _run(self, answers):
        tmux = self.swap_tmux(_RespawnSeq(answers))
        sent: dict = {}
        result = ops.respawn_if_stamped(
            "%104", "cmd", option="@aitask_frozen", expect="abc123",
            unset="@aitask_standin_ready", dispatched=sent, require_dead=True)
        return result, tmux, sent

    def _dispatches(self, tmux):
        return [c for c in tmux.calls if c and c[0] == "if-shell"]

    def test_the_condition_requires_a_dead_pane(self):
        _, tmux, _ = self._run([(0, "%104\t9999"), (0, ""),
                                (0, "\t%104\t51000\t9999\tabc123\t1")])
        (dispatch,) = self._dispatches(tmux)
        self.assertEqual(
            "#{&&:#{==:#{@aitask_frozen},abc123},#{pane_dead}}", dispatch[4])
        self.assertTrue(tmux.calls[-1][-1].endswith("\t#{pane_dead}"),
                        "the after-read carries #{pane_dead} as a sixth field")

    def test_a_live_stamped_pane_is_pane_live(self):
        (fired, _, _, why), _, _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "\t%104\t51000\t9999\tabc123\t0")])
        self.assertEqual((False, "pane-live"), (fired, why))

    def test_a_dead_stamped_pane_that_did_not_respawn_is_respawn_failed(self):
        (fired, _, _, why), _, _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "\t%104\t51000\t9999\tabc123\t1")])
        self.assertEqual((False, "respawn-failed"), (fired, why))

    def test_an_inconclusive_pre_read_dispatches_nothing(self):
        for answer in ((ops.TMUX_UNREACHABLE, ""), (1, ""), (0, "%104"),
                       (0, "%104\t9999\tx"), (0, "\t")):
            with self.subTest(answer=answer):
                (fired, pane, pid, why), tmux, sent = self._run([answer])
                self.assertEqual((False, "", 0, "unknown"), (fired, pane, pid, why))
                self.assertEqual([], self._dispatches(tmux))
                self.assertEqual({}, sent)

    def test_a_verified_absent_pre_read_is_pane_gone(self):
        (fired, _, _, why), tmux, _ = self._run([(0, "\t9999")])
        self.assertEqual((False, "pane-gone"), (fired, why))
        self.assertEqual([], self._dispatches(tmux))

    def test_an_inconclusive_after_read_is_unknown_and_says_it_was_sent(self):
        for after in ((1, ""), (0, "tok\t%104\t51000\t9999\tabc123")):
            with self.subTest(after=after):
                (fired, _, _, why), _, sent = self._run(
                    [(0, "%104\t9999"), (0, ""), after])
                self.assertEqual((False, "unknown"), (fired, why))
                self.assertEqual({"sent": True}, sent)

    def test_a_gone_after_read_on_the_same_server_is_pane_gone(self):
        (fired, _, _, why), _, _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "\t\t\t9999\t\t")])
        self.assertEqual((False, "pane-gone"), (fired, why))

    def test_the_verified_reasons_are_unchanged(self):
        (_, _, _, why), _, _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "\t%104\t1\t12345\tf00d\t0")])
        self.assertEqual("server-restarted", why)
        (_, _, _, why), _, _ = self._run(
            [(0, "%104\t9999"), (0, ""), (0, "\t%104\t1\t9999\tf00d\t1")])
        self.assertEqual("stamp-mismatch", why)


class _Store:
    """A scripted store: ``show`` answers from ``record``; verbs from ``rc``."""

    def __init__(self, record=None, rc=None):
        self.record = record
        self.rc = rc or {}
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *argv, timeout=20.0):
        self.calls.append(tuple(argv))
        verb = argv[0]
        if verb == "show":
            if self.record is None:
                return 4, "ERROR:no such record"
            return 0, "RECORD:" + json.dumps(self.record)
        return self.rc.get(verb, 0), f"{verb.upper()}:ok"

    def verbs(self):
        return [c[0] for c in self.calls]


class RespawnInPlaceTests(_SwapMixin, unittest.TestCase):
    """`respawn_standin_in_place` (t2462_1): every outcome and its store effect."""

    def setUp(self):
        self.world = self.swap_tmux(WindowTmux())
        s = self.world.add_session("aitasks")
        w = self.world.add_window(s)
        self.pane = self.world.add_pane(w, pane_dead="1", **{
            "@aitask_frozen": RID, "@aitask_standin_ready": RID})
        self.store = self.swap_store(_Store(
            {"id": RID, "state": "frozen", "pane_id": self.pane}))

    def _go(self, require_dead=True, command_for=lambda rid: "viewer"):
        return ops.respawn_standin_in_place(
            self.pane, RID, "n0nce", require_dead=require_dead,
            command_for=command_for)

    def _released(self):
        return [c for c in self.store.calls if c[0] == "lease-release"]

    def test_respawned_writes_the_location_and_keeps_no_release(self):
        out = self._go()
        self.assertEqual(("respawned", self.pane), (out.kind, out.pane))
        write = next(c for c in self.store.calls if c[0] == "standin-respawned")
        self.assertEqual(self.pane, write[write.index("--pane") + 1])
        self.assertEqual([], self._released(), "the write itself releases")
        self.assertEqual("", self.world.panes[self.pane]["@aitask_standin_ready"])

    def test_moved_when_the_record_tracks_another_pane(self):
        self.store.record["pane_id"] = "%555"
        out = self._go()
        self.assertEqual("moved", out.kind)
        self.assertEqual([], self.world.calls, "R1: zero tmux calls")
        self.assertEqual(["show", "lease-release"], self.store.verbs())

    def test_moved_when_the_record_left_frozen(self):
        self.store.record["state"] = "restoring"
        self.assertEqual("moved", self._go().kind)
        self.assertEqual([], self.world.calls)

    def test_an_unreadable_reread_is_unknown(self):
        self.store.record = None
        out = self._go()
        self.assertEqual(("unknown", "reread"), (out.kind, out.detail))
        self.assertEqual([], self.world.calls)
        self.assertEqual(1, len(self._released()))

    def test_a_live_pane_is_pane_live_with_no_write(self):
        self.world.panes[self.pane]["pane_dead"] = "0"
        out = self._go()
        self.assertEqual("pane_live", out.kind)
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual(1, len(self._released()))
        self.assertEqual(RID, self.world.panes[self.pane]["@aitask_standin_ready"],
                         "the ready mark stays: the branch never ran")

    def test_a_verified_gone_pane_commits_the_gone_pane_pair(self):
        del self.world.panes[self.pane]
        out = self._go()
        self.assertEqual("pane_gone", out.kind)
        write = next(c for c in self.store.calls if c[0] == "standin-respawned")
        self.assertEqual("", write[write.index("--pane") + 1])

    def test_an_inconclusive_pre_read_keeps_the_location(self):
        self.world.display_override[self.pane] = (1, "")
        out = self._go()
        self.assertEqual(("unknown", "before_dispatch"), (out.kind, out.detail))
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual(1, len(self._released()))

    def test_an_inconclusive_after_read_keeps_the_location(self):
        def _break(world):
            world.display_override[self.pane] = (1, "")
        self.world.on_verb["if-shell"] = _break
        out = self._go()
        self.assertEqual(("unknown", "after_dispatch"), (out.kind, out.detail))
        self.assertNotIn("standin-respawned", self.store.verbs())

    def test_respawn_failed_writes_nothing(self):
        def _refuse(world):
            world._v_respawn_pane = lambda args: (1, "")
        self.world.on_verb["if-shell"] = _refuse
        out = self._go()
        self.assertEqual("respawn_failed", out.kind)
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual(1, len(self._released()))

    def test_a_replacement_that_already_exited_is_not_respawned(self):
        """The branch ran (the token came back) but the new process is already
        dead: nothing is recorded, the lease is released, the location kept
        for the next try (t2462_1 review)."""
        real = self.world._v_respawn_pane

        def _exits_at_once(args):
            rc, out = real(args)
            self.world.panes[self.pane]["pane_dead"] = "1"
            return rc, out
        self.world._v_respawn_pane = _exits_at_once
        out = self._go()
        self.assertEqual("respawn_failed", out.kind)
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual(1, len(self._released()))
        self.assertEqual("", self.world.panes[self.pane]["@aitask_respawn_token"],
                         "the per-attempt token never outlives the attempt")

    def test_a_failed_write_is_store_failed(self):
        self.store.rc["standin-respawned"] = 5
        out = self._go()
        self.assertEqual("store_failed", out.kind)
        self.assertEqual(1, len(self._released()))

    def test_a_bad_command_touches_nothing(self):
        def _bad(rid):
            raise ValueError("not canonical")
        out = self._go(command_for=_bad)
        self.assertEqual(("bad_command", "not canonical"), (out.kind, out.detail))
        self.assertEqual([], self.world.calls)
        self.assertEqual(1, len(self._released()))

    def test_without_require_dead_no_reread_and_no_release(self):
        def _refuse(world):
            world._v_respawn_pane = lambda args: (1, "")
        self.world.on_verb["if-shell"] = _refuse
        out = self._go(require_dead=False)
        self.assertEqual("respawn_failed", out.kind)
        self.assertNotIn("show", self.store.verbs())
        self.assertEqual([], self._released())
        (dispatch,) = [c for c in self.world.calls if c[0] == "if-shell"]
        self.assertEqual(f"#{{==:#{{@aitask_frozen}},{RID}}}", dispatch[4],
                         "the legacy stamp-only condition")


class _WindowCase(_SwapMixin, unittest.TestCase):
    """A viewer in one window, optionally with its managed minimonitor."""

    def setUp(self):
        self.world = self.swap_tmux(WindowTmux())
        patcher = unittest.mock.patch.object(
            _mc, "_is_companion_process", lambda pid: False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sid = self.world.add_session("aitasks")
        self.win = self.world.add_window(self.sid)
        self.viewer = self.world.add_pane(self.win, **{"@aitask_frozen": RID})

    def add_minimonitor(self, window=None, *, marker="minimonitor:{pid}",
                        start="ait minimonitor", pid=None):
        pid = pid or str(os.getpid())
        return self.world.add_pane(
            window or self.win, pane_pid=pid, pane_start_command=start,
            **{"@aitask_monitor_kind": marker.format(pid=pid)})

    def snap(self):
        verdict, snap = ops.window_snapshot(self.viewer, expect_stamp=RID)
        self.assertEqual("ok", verdict, snap)
        return snap


class WindowSnapshotTests(_WindowCase):
    def test_a_stamped_anchor_is_ok(self):
        snap = self.snap()
        self.assertEqual((self.win, "9999", self.viewer),
                         (snap.window_id, snap.server_pid, snap.anchor))

    def test_an_unstamped_or_recycled_anchor_is_unknown(self):
        self.world.panes[self.viewer]["@aitask_frozen"] = "0badf00d"
        self.assertEqual(("unknown", "anchor_unstamped"),
                         ops.window_snapshot(self.viewer, expect_stamp=RID))

    def test_a_failed_listing_is_unknown(self):
        self.world.list_window_ok = False
        self.assertEqual(("unknown", "listing"),
                         ops.window_snapshot(self.viewer, expect_stamp=RID))

    def test_a_malformed_row_is_unknown(self):
        self.world.panes[self.viewer]["pane_pid"] = "x"
        self.assertEqual("unknown",
                         ops.window_snapshot(self.viewer, expect_stamp=RID)[0])


class CloseMinimonitorTests(_WindowCase):
    def _close(self, snap=None):
        return ops.close_minimonitor(snap or self.snap(), exclude={self.viewer})

    def test_the_managed_minimonitor_is_closed(self):
        mm = self.add_minimonitor()
        self.assertEqual(("closed", mm), self._close())
        self.assertNotIn(mm, self.world.panes)

    def test_the_kill_is_one_guarded_dispatch(self):
        mm = self.add_minimonitor()
        self._close()
        (dispatch,) = [c for c in self.world.calls if c[0] == "if-shell"]
        self.assertEqual(f"kill-pane -t {mm}", dispatch[-1])
        for half in ("#{==:#{pid},9999}", f"#{{==:#{{window_id}},{self.win}}}",
                     "#{==:#{window_panes},2}",
                     "#{==:#{pane_start_command},ait minimonitor}"):
            self.assertIn(half, dispatch[4])
        top_level = [c for c in self.world.calls if c[0] == "kill-pane"]
        self.assertEqual([["kill-pane", "-t", mm]], top_level,
                         "the only kill is the one the guarded branch ran")

    def test_two_companions_are_both_closed(self):
        """Each guard expects the window as the PREVIOUS verified removal left
        it, not as first listed (t2462_1 review)."""
        mm1 = self.add_minimonitor()
        mm2 = self.add_minimonitor(pid="1", marker=f"minimonitor:{os.getpid()}")
        verdict, _ = self._close()
        self.assertEqual("closed", verdict)
        self.assertNotIn(mm1, self.world.panes)
        self.assertNotIn(mm2, self.world.panes)
        guards = [c[4] for c in self.world.calls if c[0] == "if-shell"]
        self.assertIn("#{==:#{window_panes},3}", guards[0])
        self.assertIn("#{==:#{window_panes},2}", guards[1])

    def test_a_booting_minimonitor_has_the_empty_marker_guard(self):
        mm = self.add_minimonitor(marker="")
        self.assertEqual("closed", self._close()[0])
        (dispatch,) = [c for c in self.world.calls if c[0] == "if-shell"]
        self.assertIn("#{==:#{@aitask_monitor_kind},}", dispatch[4])
        self.assertNotIn(mm, self.world.panes)

    def test_a_live_agent_keeps_the_window(self):
        mm = self.add_minimonitor()
        self.world.add_pane(self.win, pane_pid="31337")
        self.assertEqual("kept:other_agents", self._close()[0])
        self.assertIn(mm, self.world.panes)

    def test_another_frozen_viewer_keeps_the_window(self):
        self.add_minimonitor()
        self.world.add_pane(self.win, **{"@aitask_frozen": "0badf00d"})
        self.assertEqual("kept:other_agents", self._close()[0])

    def test_never_a_candidate(self):
        cases = {
            "monitor kind": dict(marker="monitor:{pid}"),
            "hand-started in a shell": dict(start="bash"),
            "keyword-only cmdline": dict(start="ait minimonitor --x"),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                self.setUp()
                mm = self.add_minimonitor(**kw)
                # Not a candidate, and (marked live) a helper: nothing to do.
                verdict, _ = self._close()
                self.assertIn(verdict, ("none", "kept:other_agents"))
                self.assertIn(mm, self.world.panes)

    def test_an_exited_viewer_window_is_listed(self):
        """Real tmux renders a DEAD pane's `#{pane_pid}` empty (3.8): the
        exited viewer's own row must not make the listing inconclusive."""
        mm = self.add_minimonitor()
        self.world.panes[self.viewer]["pane_dead"] = "1"
        self.assertEqual(("closed", mm), self._close())

    def test_another_dead_pane_keeps_the_window(self):
        """`classify_window_panes` skips an unparseable pid, so a dead pane
        would vanish from the occupant count: it is kept for explicitly."""
        mm = self.add_minimonitor()
        self.world.add_pane(self.win, pane_dead="1",
                            **{"@aitask_frozen": "0badf00d"})
        self.assertEqual("kept:other_agents", self._close()[0])
        self.assertIn(mm, self.world.panes)

    def test_a_minimonitor_moved_to_another_window_is_none(self):
        other = self.world.add_window(self.sid)
        mm = self.add_minimonitor(window=other)
        self.assertEqual(("none", ""), self._close())
        self.assertIn(mm, self.world.panes)

    def test_another_server_is_unknown_and_dispatches_nothing(self):
        self.add_minimonitor()
        snap = self.snap()
        self.world.server_pid = "1234"
        self.assertEqual("unknown:server_changed", self._close(snap)[0])
        self.assertNotIn("if-shell", self.world.verbs())

    def test_a_failed_fresh_listing_is_unknown(self):
        self.add_minimonitor()
        snap = self.snap()
        self.world.list_window_ok = False
        self.assertEqual("unknown:listing", self._close(snap)[0])
        self.assertNotIn("if-shell", self.world.verbs())

    def test_a_viewer_moved_after_the_snapshot_is_unknown(self):
        self.add_minimonitor()
        snap = self.snap()
        other = self.world.add_window(self.sid)
        self.world.move_pane(self.viewer, other)
        self.assertEqual("unknown:viewer_moved", self._close(snap)[0])
        self.assertNotIn("if-shell", self.world.verbs())

    def test_membership_changed_at_dispatch_is_window_changed(self):
        mm = self.add_minimonitor()
        self.world.before_dispatch = lambda w: w.add_pane(self.win, pane_pid="1")
        self.assertEqual(("present:window_changed", mm), self._close())
        self.assertIn(mm, self.world.panes)

    def test_a_changed_marker_is_identity_changed(self):
        mm = self.add_minimonitor()
        self.world.before_dispatch = (
            lambda w: w.panes[mm].__setitem__("@aitask_monitor_kind",
                                              "minimonitor:1"))
        self.assertEqual(("present:identity_changed", mm), self._close())

    def test_an_inconclusive_after_read_is_unknown(self):
        mm = self.add_minimonitor()
        self.world.display_override[mm] = (1, "")
        self.assertEqual(("unknown:after_read", mm), self._close())


class KeepaliveNeededTests(_WindowCase):
    """K1/K4: the native sweep format, a fully validated listing, the target
    row stripped before the unmodified `helpers_bound_to`."""

    def helper(self, window=None, **kw):
        return self.world.add_pane(window or self.win, pane_pid="2222", **{
            "@aitask_shadow_target": self.viewer, **kw})

    def listing(self):
        fmt = helper_panes.bound_helper_sweep_format("@aitask_frozen")
        return self.world.run(["list-panes", "-a", "-F", fmt])[1]

    def test_the_viewer_alone_needs_it(self):
        self.assertIs(True, ops.keepalive_needed(self.viewer, include_target=True))

    def test_a_bound_helper_elsewhere_still_needs_it(self):
        other_session = self.world.add_session("other")
        self.helper(self.world.add_window(other_session))
        self.assertIs(True, ops.keepalive_needed(self.viewer, include_target=True))

    def test_the_unstripped_listing_predicts_nothing(self):
        """Why the viewer row is stripped: the real parser's target guard."""
        self.helper()
        self.assertEqual([], helper_panes.helpers_bound_to(self.listing(),
                                                           self.viewer))
        self.assertIs(True, ops.keepalive_needed(self.viewer, include_target=True))

    def test_an_unrelated_pane_means_no(self):
        self.helper()
        self.world.add_pane(self.world.add_window(self.sid))
        self.assertIs(False, ops.keepalive_needed(self.viewer, include_target=True))

    def test_a_frozen_pane_naming_the_viewer_is_not_a_helper(self):
        self.helper(**{"@aitask_frozen": "0badf00d"})
        self.assertIs(False, ops.keepalive_needed(self.viewer, include_target=True))

    def test_a_dead_pane_elsewhere_is_well_formed_and_stays(self):
        """A dead pane's pid is EMPTY on real tmux; it is no helper, so it
        stays — and keeps the server up."""
        self.world.add_pane(self.world.add_window(self.sid), pane_dead="1")
        self.assertIs(False, ops.keepalive_needed(self.viewer, include_target=True))

    def test_an_exited_viewer_alone_still_needs_it(self):
        self.world.panes[self.viewer]["pane_dead"] = "1"
        self.assertIs(True, ops.keepalive_needed(self.viewer, include_target=True))

    def test_a_linked_window_lists_its_panes_twice_and_counts_once(self):
        """A window linked into two sessions appears once per link in
        `list-panes -a`: identical rows for one physical pane (t2462_1 review)."""
        self.world.linked.add(self.win)
        self.assertIs(True, ops.keepalive_needed(self.viewer, include_target=True))
        self.world.add_pane(self.world.add_window(self.sid))
        self.assertIs(False, ops.keepalive_needed(self.viewer, include_target=True))

    def test_two_different_rows_for_one_pane_are_unverified(self):
        real = self.world._v_list_panes

        def _inconsistent(args):
            rc, out = real(args)
            first = out.splitlines()[0].split("\t")
            first[1] = "1"
            return rc, out + "\t".join(first) + "\n"
        self.world._v_list_panes = _inconsistent
        self.assertIsNone(ops.keepalive_needed(self.viewer, include_target=True))

    def test_a_malformed_row_is_unverified(self):
        self.world.add_pane(self.win, pane_pid="x")
        self.assertIsNone(ops.keepalive_needed(self.viewer, include_target=True))

    def test_a_failed_listing_is_unverified(self):
        self.world.list_all_ok = False
        self.assertIsNone(ops.keepalive_needed(self.viewer, include_target=True))

    def test_the_target_row_must_match_the_side_of_the_kill(self):
        self.assertIsNone(ops.keepalive_needed("%424", include_target=True))
        self.assertIsNone(ops.keepalive_needed(self.viewer, include_target=False))

    def test_after_the_kill_the_sweep_finds_the_same_helper(self):
        h = self.helper()
        self.assertIs(True, ops.keepalive_needed(self.viewer, include_target=True))
        del self.world.panes[self.viewer]
        self.assertIs(True, ops.keepalive_needed(self.viewer, include_target=False))
        self.assertEqual([h], [c.pane_id for c in helper_panes.helpers_bound_to(
            self.listing(), self.viewer)])


class KeepaliveStartStopTests(_WindowCase):
    def setUp(self):
        super().setUp()
        os.environ["AITASKS_TEST_MODE"] = "1"
        self.addCleanup(os.environ.pop, "AITASKS_TEST_MODE", None)
        os.environ.pop("AITASKS_CLOSE_KEEPALIVE_SECS", None)
        self.addCleanup(os.environ.pop, "AITASKS_CLOSE_KEEPALIVE_SECS", None)

    def test_the_verb_names_the_session(self):
        """drop holds its own keepalive (t2495); the default stays close's."""
        drop = ops.keepalive_start(RID, "abcdef0123", verb="drop")
        self.assertEqual(f"_ait_drop_{RID}_abcdef01", drop.name)
        close = ops.keepalive_start(RID, "12345678ab")
        self.assertEqual(f"_ait_close_{RID}_12345678", close.name)

    def test_an_unknown_verb_creates_nothing(self):
        with self.assertRaises(ops.KeepaliveError) as cm:
            ops.keepalive_start(RID, "abcdef0123", verb="restore")
        self.assertEqual("setup:verb", cm.exception.why)
        self.assertEqual([], [c for c in self.world.calls if ";" in c])

    def test_creation_is_one_command_queue_with_the_local_overrides(self):
        keep = ops.keepalive_start(RID, "abcdef0123")
        name = f"_ait_close_{RID}_abcdef01"
        (queue,) = [c for c in self.world.calls if ";" in c]
        self.assertEqual([
            "new-session", "-d", "-P", "-F", "#{session_id}\t#{pane_id}",
            "-s", name, "-c", "/", "sleep 120",
            ";", "set-option", "-t", f"={name}:", "destroy-unattached", "off",
            ";", "set-option", "-p", "-t", f"={name}:", "remain-on-exit", "off",
            ";", "set-option", "-t", f"={name}:", ops.KEEPALIVE_OPTION,
            keep.token,
            ";", "set-hook", "-t", f"={name}:", "client-session-changed",
            ops.session_bounce_hook(name)], queue)
        separate = [c for c in self.world.calls if ";" not in c
                    and c[0] == "set-option"]
        self.assertEqual([], separate, "no override may be a separate call")
        reads = [c for c in self.world.calls if c[0] in ("show-options",
                                                         "display-message")]
        self.assertTrue(reads and all(
            c[c.index("-t") + 1] in (f"{keep.session_id}:", keep.pane_id)
            for c in reads), "read-backs are addressed by id, never by name")
        self.assertEqual("off", self.world.sessions[keep.session_id]
                         ["destroy-unattached"])

    def test_the_lifetime_knob_is_test_mode_only(self):
        os.environ["AITASKS_CLOSE_KEEPALIVE_SECS"] = "2"
        self.assertEqual(2, ops.keepalive_secs())
        os.environ["AITASKS_TEST_MODE"] = "0"
        self.assertEqual(120, ops.keepalive_secs())

    def test_a_failed_create_raises_and_leaves_nothing(self):
        self.world.new_session_rc = 1
        with self.assertRaises(ops.KeepaliveError) as caught:
            ops.keepalive_start(RID, "abcdef0123")
        self.assertTrue(caught.exception.why.startswith("setup:create"))
        self.assertEqual(1, len(self.world.sessions))

    def test_a_read_back_mismatch_tears_down(self):
        def _lose_override(world):
            for f in world.sessions.values():
                f.pop("destroy-unattached", None)
        self.world.on_verb["show-options"] = _lose_override
        with self.assertRaises(ops.KeepaliveError):
            ops.keepalive_start(RID, "abcdef0123")
        self.assertEqual(["aitasks"],
                         [f["name"] for f in self.world.sessions.values()])

    def test_a_malformed_P_line_is_setup(self):
        self.world._v_new_session = lambda args: (0, "garbage\n")
        with self.assertRaises(ops.KeepaliveError):
            ops.keepalive_start(RID, "abcdef0123")

    def test_an_unsafe_name_never_reaches_argv(self):
        with self.assertRaises(ops.KeepaliveError):
            ops.keepalive_start("7f3a;kill", "abcdef0123")
        self.assertEqual([], self.world.calls)

    def test_stop_is_guarded_on_the_token(self):
        keep = ops.keepalive_start(RID, "abcdef0123")
        self.world.sessions[keep.session_id][ops.KEEPALIVE_OPTION] = "other"
        ops.keepalive_stop(keep)
        self.assertIn(keep.session_id, self.world.sessions,
                      "a session without this close's token is never removed")
        self.world.sessions[keep.session_id][ops.KEEPALIVE_OPTION] = keep.token
        ops.keepalive_stop(keep)
        self.assertNotIn(keep.session_id, self.world.sessions)
        ops.keepalive_stop(None)


class SessionBounceHookTests(unittest.TestCase):
    def test_the_control_hook_is_built_by_the_shared_builder(self):
        import tmux_exec
        self.assertEqual(
            "if-shell -F '#{&&:#{==:#{client_control_mode},0},"
            "#{==:#{client_session},_ait_control}}' "
            "{ if-shell -F '#{==:#{server_sessions},1}' "
            "{ detach-client } { switch-client -n } }",
            tmux_exec.AIT_CONTROL_BOUNCE_HOOK)
        self.assertEqual(
            tmux_exec.AIT_CONTROL_BOUNCE_HOOK.replace("_ait_control", "_ait_x1"),
            tmux_exec.session_bounce_hook("_ait_x1"))

    def test_an_unsafe_name_is_refused(self):
        import tmux_exec
        for name in ("", "a}b", "a,b", "a b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                tmux_exec.session_bounce_hook(name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
