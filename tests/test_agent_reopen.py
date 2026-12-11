"""Unit tests for the reopen coordinator (`lib/agent_reopen.py`, t1847).

No tmux and no real store. Both seams are swapped IN PLACE on the shared module
(``agent_frozen_ops.store`` / ``agent_frozen_ops._TMUX``), as
`tests/test_agent_frozen_ops.py` documents — never import-aliased.

The tmux fake here is a small STATEFUL world (panes, windows, pane options)
that evaluates the ``if-shell -F '#{==:#{X},V}'`` guards the module dispatches.
The protocol under test is a sequence of guarded dispatches whose correctness
depends on what the previous one did — a scripted one-answer-per-call fake
could not tell a guard that fired from one that should not have.

Run: python3 tests/test_agent_reopen.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import agent_frozen_ops as ops  # noqa: E402
import agent_reopen  # noqa: E402
import agent_restore  # noqa: E402

RID = "7f3a2c1d"
OTHER = "0badc0de"
NONCE = "a1b2c3d4"
ROOT = "/proj"
FROZEN = "@aitask_frozen"
READY = "@aitask_standin_ready"


# --- the fake tmux world -----------------------------------------------------


class _BranchAborted(Exception):
    """A command in an `if-shell` branch failed: tmux stops the sequence."""


class World:
    """A tmux server: panes keyed by id, each carrying its window and options."""

    SERVER_PID = "4242"

    def __init__(self) -> None:
        self.panes: dict[str, dict] = {}
        self.calls: list[list[str]] = []
        self.unreachable = False
        self.fail_new_window = False
        self.new_window_output = None   # None -> real "%id\tpid"
        self._next = 500
        self._next_win = 50
        self.refuse_respawn = False
        self.respawn_exits = False      # the replacement dies at once
        self.display_fail: set[str] = set()
        self.before_dispatch = None
        self.after_dispatch = None

    # -- construction --------------------------------------------------------
    def add(self, session: str, window: str, *, frozen: str = "", ready: str = "",
            dead: bool = False, pane_id: str | None = None) -> str:
        if pane_id is None:
            pane_id = f"%{self._next}"
            self._next += 1
        self._next_win += 1
        self.panes[pane_id] = {
            "pane_id": pane_id, "pane_pid": str(10000 + int(pane_id[1:])),
            "session_name": session, "window_name": window,
            "window_id": f"@{self._next_win}", "pane_dead": "1" if dead else "0",
            FROZEN: frozen, READY: ready,
        }
        return pane_id

    def in_session(self, session: str) -> list[dict]:
        return [p for p in self.panes.values() if p["session_name"] == session]

    # -- format rendering ----------------------------------------------------
    def _render(self, fmt: str, pane: dict | None) -> str:
        def sub(m):
            key = m.group(1)
            if key == "pid":
                return self.SERVER_PID
            return (pane or {}).get(key, "")
        return re.sub(r"#\{([@a-z_]+)\}", sub, fmt)

    def _cond(self, cond: str, pane: dict) -> bool:
        # Binary `&&` (t2462_1: the exited-viewer respawn's stamp AND
        # `#{pane_dead}`), `==`, and a bare field read as truthy.
        if cond.startswith("#{&&:") and cond.endswith("}"):
            body, depth = cond[len("#{&&:"):-1], 0
            for i, ch in enumerate(body):
                depth += {"{": 1, "}": -1}.get(ch, 0)
                if ch == "," and depth == 0:
                    return (self._cond(body[:i], pane)
                            and self._cond(body[i + 1:], pane))
            raise AssertionError(f"`&&` needs two operands: {cond!r}")
        m = re.fullmatch(r"#\{==:#\{([@a-z_]+)\},(.*)\}", cond)
        if m:
            return pane.get(m.group(1), "") == m.group(2)
        m = re.fullmatch(r"#\{([@a-z_]+)\}", cond)
        assert m, f"unsupported condition {cond!r}"
        return pane.get(m.group(1), "") not in ("", "0")

    @staticmethod
    def _unquote(s: str) -> str:
        if s.startswith('"') and s.endswith('"'):
            return s[1:-1].replace('\\"', '"').replace("\\$", "$").replace("\\\\", "\\")
        return s

    def _exec(self, cmd: str) -> None:
        if " ; " in cmd:
            for piece in cmd.split(" ; "):
                self._exec(piece)
            return
        verb, _, rest = cmd.partition(" ")
        if verb == "set-option" and rest.startswith("-pu "):
            pane = self.panes.get(rest.split()[2])
            if pane is not None:
                pane[rest.split()[3]] = ""
        elif verb == "respawn-pane":
            parts = rest.split()
            pane = self.panes.get(parts[parts.index("-t") + 1])
            if pane is not None and not self.refuse_respawn:
                pane["pane_dead"] = "1" if self.respawn_exits else "0"
                pane["pane_pid"] = str(int(pane["pane_pid"]) + 1)
            elif pane is not None:
                raise _BranchAborted()
        elif verb == "set-option":
            # set-option -p -t %N OPT VAL
            parts = rest.split()
            pane = self.panes.get(parts[2])
            if pane is not None:
                pane[parts[3]] = parts[4]
        elif verb == "kill-window":
            pane = self.panes.get(rest.split()[1])
            if pane is not None:
                wid = pane["window_id"]
                for pid in [k for k, p in self.panes.items() if p["window_id"] == wid]:
                    del self.panes[pid]
        elif verb == "rename-window":
            _, target, name = rest.split(" ", 2)
            pane = self.panes.get(target)
            if pane is not None:
                for p in self.panes.values():
                    if p["window_id"] == pane["window_id"]:
                        p["window_name"] = self._unquote(name)
        elif verb == "move-window":
            parts = rest.split(" ")
            pane = self.panes.get(parts[1])
            dest = self._unquote(parts[3])
            session = dest[1:].rstrip(":")
            if pane is not None:
                for p in self.panes.values():
                    if p["window_id"] == pane["window_id"]:
                        p["session_name"] = session
        else:
            raise AssertionError(f"unsupported if-shell branch {cmd!r}")

    @staticmethod
    def _session_scope(target: str) -> str:
        """A bare ``=S`` resolves as a WINDOW first on real tmux (measured,
        3.7c): the code must send ``=S:``, so this fake refuses anything else."""
        assert target.startswith("=") and target.endswith(":"), (
            f"ambiguous session target {target!r}: use '=<session>:'")
        return target[1:-1]

    # -- the gateway ---------------------------------------------------------
    def run(self, args, timeout=None):
        args = list(args)
        self.calls.append(args)
        if self.unreachable:
            return -1, ""
        verb = args[0]
        if verb == "display-message" and args[3] in self.display_fail:
            return 1, ""
        if verb == "display-message":
            pane = self.panes.get(args[3])
            return 0, self._render(args[4], pane)
        if verb == "list-panes":
            fmt = args[-1]
            if "-a" in args:
                rows = list(self.panes.values())
            else:
                rows = self.in_session(self._session_scope(args[args.index("-t") + 1]))
            return 0, "\n".join(self._render(fmt, p) for p in rows)
        if verb == "list-windows":
            session = self._session_scope(args[args.index("-t") + 1])
            seen, rows = set(), []
            for p in self.in_session(session):
                if p["window_id"] not in seen:
                    seen.add(p["window_id"])
                    rows.append(self._render(args[-1], p))
            return 0, "\n".join(rows)
        if verb == "new-window":
            if self.fail_new_window:
                return 1, ""
            session = args[args.index("-t") + 1].lstrip("=").rstrip(":")
            name = args[args.index("-n") + 1]
            pane_id = self.add(session, name)
            if self.new_window_output is not None:
                return 0, self.new_window_output
            return 0, f"{pane_id}\t{self.panes[pane_id]['pane_pid']}"
        if verb == "set-option" and args[1] == "-pu":
            pane = self.panes.get(args[3])
            if pane is not None:
                pane[args[4]] = ""
            return 0, ""
        if verb == "if-shell":
            if self.before_dispatch is not None:
                hook, self.before_dispatch = self.before_dispatch, None
                hook()
            pane = self.panes.get(args[3])
            if pane is not None and self._cond(args[4], pane):
                try:
                    self._exec(args[5])
                except _BranchAborted:
                    pass
            if self.after_dispatch is not None:
                hook, self.after_dispatch = self.after_dispatch, None
                hook()
            return 0, ""
        raise AssertionError(f"unsupported tmux call {args}")

    def verbs(self) -> list[str]:
        return [c[0] for c in self.calls]

    def branches(self) -> list[str]:
        return [c[5] for c in self.calls if c[0] == "if-shell"]


# --- the fake store ----------------------------------------------------------


class Store:
    def __init__(self, *records: dict) -> None:
        self.records = {r["id"]: dict(r) for r in records}
        self.calls: list[tuple] = []
        self.lease_rc = 0
        self.commit_rc = 0
        self.list_rc = 0
        self.list_garbage = False  # `list --full` answers a RECORD: line that is not JSON
        self.on_lease = None      # callable run just before a lease is granted

    def __call__(self, *argv, timeout: float = 20.0):
        self.calls.append(tuple(argv))
        verb = argv[0]
        if verb == "list":
            if self.list_rc:
                return self.list_rc, "ERROR:store unreadable"
            root = argv[argv.index("--root") + 1] if "--root" in argv else None
            rows = []
            if "--full" in argv and self.list_garbage:
                return 0, "RECORD:{not json"
            for r in self.records.values():
                if r["state"] != "frozen" or (root is not None and r["root"] != root):
                    continue
                if "--full" in argv:
                    rows.append("RECORD:" + json.dumps(r))
                    continue
                rows.append("SESSION:" + "|".join(
                    [r["id"], r["state"], r["root"], r["window"], r["pane_id"],
                     r["task_id"], "", ""]))
            return 0, "\n".join(rows)
        if verb == "show":
            r = self.records.get(argv[1])
            if r is None:
                return 3, "ERROR:no record"
            if "--json" in argv:
                return 0, "RECORD:" + json.dumps(r)
            return 0, "\n".join(f"{k}:{v}" for k, v in r.items())
        if verb == "lease-take":
            if self.lease_rc:
                return self.lease_rc, "LEASE_HELD"
            if argv[1] in self.records:
                self.records[argv[1]]["op_nonce"] = NONCE
            if self.on_lease is not None:
                self.on_lease()
            return 0, f"LEASED:{argv[1]}|{NONCE}"
        if verb == "lease-release":
            if argv[1] in self.records:
                self.records[argv[1]]["op_nonce"] = ""
            return 0, f"RELEASED:{argv[1]}"
        if verb == "standin-respawned":
            if self.commit_rc:
                return self.commit_rc, "ERROR:refused"
            r = self.records[argv[1]]
            r["pane_id"] = argv[argv.index("--pane") + 1]
            r["pane_pid"] = argv[argv.index("--pane-pid") + 1]
            r["op_nonce"] = ""
            return 0, f"STANDIN:{argv[1]}"
        raise AssertionError(f"unexpected store verb {argv}")

    def verbs(self) -> list[str]:
        return [c[0] for c in self.calls]


def rec(record_id: str = RID, **kw) -> dict:
    base = {
        "id": record_id, "state": "frozen", "root": ROOT,
        "window": "agent-pick-1847", "pane_id": "%1", "pane_pid": "111",
        "task_id": "1847", "agent_string": "claudecode/opus5",
        "agent_kind": "claudecode", "codeagent_session_id": "sess-1",
        "frozen_at": "2026-09-21T22:40:00Z", "op_nonce": "",
    }
    base.update(kw)
    return base


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.world = World()
        self.store = Store(rec())
        for name, value in (("store", self.store), ("_TMUX", self.world)):
            prev = getattr(ops, name)
            setattr(ops, name, value)
            self.addCleanup(setattr, ops, name, prev)
        self.companions: list[tuple] = []
        p1 = unittest.mock.patch.object(
            agent_restore, "_spawn_companion",
            side_effect=lambda *a: self.companions.append(a))
        p1.start()
        self.addCleanup(p1.stop)
        self.targets: dict[str | None, str] = {None: "aitasks", "aitasks": "aitasks",
                                               "B": "B", "-n": "-n"}

        def resolve(root, session=None):
            if session is not None and session not in self.targets:
                return None, f"session_not_for_root:{session}"
            return types.SimpleNamespace(session=self.targets[session]), ""

        p2 = unittest.mock.patch.object(agent_restore, "_resolve_target_session",
                                        side_effect=resolve)
        p2.start()
        self.addCleanup(p2.stop)
        env = unittest.mock.patch.dict(os.environ, {"AITASKS_TEST_MODE": "1"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(agent_reopen.FAIL_ENV, None)

    def seam(self, value: str) -> None:
        os.environ[agent_reopen.FAIL_ENV] = value

    def record(self) -> dict:
        return self.store.records[RID]

    def windows_named(self, name: str) -> list[dict]:
        return [p for p in self.world.panes.values() if p["window_name"] == name]


# --- classification ----------------------------------------------------------


class TestClassification(_Base):
    def kind(self):
        claims = agent_reopen._claimed_panes()
        return agent_reopen.classify_record(self.record(), claims.get(RID, []))[0]

    def test_no_claim_is_gone(self):
        self.assertEqual("gone", self.kind())

    def test_own_pane_with_stamp_is_tracked(self):
        self.world.add("aitasks", "agent-pick-1847", frozen=RID, pane_id="%1")
        self.assertEqual("tracked", self.kind())

    def test_own_pane_dead_is_still_tracked(self):
        """A dead stamped stand-in is reconcile's to respawn, not ours to duplicate."""
        self.world.add("aitasks", "x", frozen=RID, pane_id="%1", dead=True)
        self.assertEqual("tracked", self.kind())

    def test_foreign_stamp_on_recorded_pane_is_gone(self):
        self.world.add("aitasks", "x", frozen=OTHER, pane_id="%1")
        self.assertEqual("gone", self.kind())

    def test_stamp_elsewhere_is_stranded(self):
        self.world.add("aitasks", "agent-pick-1847", frozen=RID)
        self.assertEqual("stranded", self.kind())

    def test_ready_mark_only_is_stranded(self):
        self.world.add("aitasks", "whatever", ready=RID)
        self.assertEqual("stranded", self.kind())

    def test_attempt_name_only_is_stranded(self):
        """The retry-before-self-stamp case: only the window name says whose it is."""
        self.world.add("aitasks", agent_reopen.attempt_name(RID, "deadbeef"))
        self.assertEqual("stranded", self.kind())

    def test_another_records_attempt_name_is_not_a_claim(self):
        self.world.add("aitasks", agent_reopen.attempt_name(OTHER, "deadbeef"))
        self.assertEqual("gone", self.kind())

    def test_dead_stranded_pane_is_ignored(self):
        self.world.add("aitasks", "x", frozen=RID, dead=True)
        self.assertEqual("gone", self.kind())

    def test_unreachable_tmux_fails_closed(self):
        self.world.unreachable = True
        self.assertEqual(([], [f"GONE_ERROR:{RID}|tmux_unreachable"]),
                         agent_reopen.classify(ROOT))

    def test_classify_scopes_the_store_list_to_the_root(self):
        agent_reopen.classify(ROOT)
        self.assertIn(("list", "--state", "frozen", "--root", ROOT, "--full"),
                      self.store.calls)

    def test_gone_line_carries_both_blockers(self):
        r = rec(codeagent_session_id="", task_id="")
        self.assertEqual(
            f"GONE:{RID}|gone|agent-pick-1847||2026-09-21T22:40:00Z|no_session|no_task_id",
            agent_reopen.gone_line(r, "gone"))
        self.assertEqual(
            f"GONE:{RID}|stranded|agent-pick-1847|1847|2026-09-21T22:40:00Z|ok|ok",
            agent_reopen.gone_line(rec(), "stranded"))


class TestRestoreSurvivors(_Base):
    """A gone-pane RESTORE's leftover agent is never taken for a viewer (t1875).

    The stamp alone reads such a pane as `stranded`, and `_adopt` then commits it
    as the record's viewer WITHOUT respawning — the record says `frozen` while
    the agent runs, and the next restore `respawn-pane -k`s it as a stand-in.
    """

    MARK = f"{RID}:deadbeef"

    def survivor(self, *, pane_id=None, ready="", mark=MARK,
                 window="agent-pick-1847", frozen=RID, dead=False) -> str:
        p = self.world.add("aitasks", window, frozen=frozen, ready=ready,
                           pane_id=pane_id, dead=dead)
        if mark:
            self.world.panes[p]["@aitask_restore_attempt"] = mark
        return p

    def kind(self):
        claims = agent_reopen._claimed_panes()
        return agent_reopen.classify_record(self.record(), claims.get(RID, []))[0]

    def test_a_stamped_marked_agent_elsewhere_is_a_survivor_not_stranded(self):
        self.record()["pane_id"] = ""
        self.survivor()
        self.assertEqual("survivor", self.kind())

    def test_a_name_only_restore_attempt_is_a_survivor(self):
        self.record()["pane_id"] = ""
        self.survivor(mark="", frozen="", window=f"aitask-restore-{RID}-deadbeef")
        self.assertEqual("survivor", self.kind())

    def test_an_equal_id_survivor_is_not_tracked(self):
        """After a server restart a survivor can hold exactly the recorded `%N`."""
        self.survivor(pane_id="%1")
        self.assertEqual("survivor", self.kind())

    def test_a_settled_viewer_with_a_stale_mark_is_tracked(self):
        """`@aitask_standin_ready == R` is the pane's own proof it is the viewer."""
        self.survivor(pane_id="%1", ready=RID)
        self.assertEqual("tracked", self.kind())

    def test_a_dead_restore_pane_is_not_a_survivor(self):
        self.record()["pane_id"] = ""
        self.survivor(dead=True)
        self.assertEqual("gone", self.kind())

    def test_another_records_attempt_does_not_claim_this_one(self):
        self.record()["pane_id"] = ""
        self.survivor(mark=f"{OTHER}:deadbeef", frozen=OTHER)
        self.assertEqual("gone", self.kind())

    def test_reopen_refuses_a_survivor_and_touches_nothing(self):
        self.record()["pane_id"] = ""
        s = self.survivor()
        before = dict(self.world.panes[s])
        out = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(
            f"REOPEN_FAILED:{RID}|restore_survivor:aitasks:agent-pick-1847|pane:{s}", out)
        self.assertNotIn("standin-respawned", self.store.verbs(),
                         "the running agent must never be committed as the viewer")
        self.assertNotIn("lease-take", self.store.verbs(), "refused before the lease")
        self.assertNotIn("new-window", self.world.verbs(), "and never duplicated")
        self.assertEqual(before, self.world.panes[s])
        self.assertEqual("", self.record()["pane_id"])

    def test_reopen_refuses_an_equal_id_survivor_instead_of_pane_present(self):
        s = self.survivor(pane_id="%1")
        out = agent_reopen.reopen_one(RID)
        self.assertTrue(out.startswith(f"REOPEN_FAILED:{RID}|restore_survivor:"), out)
        self.assertTrue(out.endswith(f"|pane:{s}"))

    def test_a_survivor_appearing_before_our_lease_is_refused_under_it(self):
        self.record()["pane_id"] = ""
        self.store.on_lease = lambda: self.survivor()
        out = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertIn("|restore_survivor:", out)
        self.assertEqual(["lease-take", "lease-release"],
                         [v for v in self.store.verbs() if v.startswith("lease")])
        self.assertNotIn("new-window", self.world.verbs())

    def test_gone_lists_it_and_reopen_all_reports_it(self):
        self.record()["pane_id"] = ""
        self.survivor()
        items, _ = agent_reopen.classify(ROOT)
        self.assertEqual(["survivor"], [k for _r, k, _c in items])
        lines = agent_reopen.reopen_all(ROOT, session="aitasks")
        self.assertTrue(lines[0].startswith(f"REOPEN_FAILED:{RID}|restore_survivor:"))
        self.assertEqual("REOPEN_ALL:0/1", lines[-1])


# --- the fresh transaction ---------------------------------------------------


class TestFresh(_Base):
    def test_happy_path_order_and_result(self):
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(line.startswith(f"REOPENED:{RID}|fresh|aitasks:agent-pick-1847|%"), line)
        pane = self.record()["pane_id"]
        self.assertEqual(RID, self.world.panes[pane][FROZEN])
        self.assertEqual("agent-pick-1847", self.world.panes[pane]["window_name"])
        self.assertEqual(self.world.panes[pane]["pane_pid"], self.record()["pane_pid"])
        self.assertEqual("", self.record()["op_nonce"])
        # new-window (detached, attempt name) → name-guarded stamp → guarded rename
        nw = next(c for c in self.world.calls if c[0] == "new-window")
        self.assertIn("-d", nw)
        self.assertEqual(agent_reopen.attempt_name(RID, NONCE), nw[nw.index("-n") + 1])
        stamp, rename = [c for c in self.world.calls if c[0] == "if-shell"]
        self.assertIn("#{window_name}", stamp[4])
        self.assertIn(FROZEN, rename[4])
        self.assertEqual(["lease-take", "standin-respawned"],
                         [v for v in self.store.verbs() if v in ("lease-take", "standin-respawned",
                                                                  "lease-release")])
        self.assertEqual(1, len(self.companions))

    def test_the_companion_is_spawned_for_the_new_viewer(self):
        """The open guarantee (t2462_1): every opened viewer gets its
        minimonitor through the normal launch path, keyed on its own pane."""
        agent_reopen.reopen_one(RID, session="aitasks")
        pane = self.record()["pane_id"]
        self.assertEqual([("aitasks", "agent-pick-1847", pane, ROOT)],
                         self.companions)

    def test_second_run_is_a_noop(self):
        agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPEN_SKIPPED:{RID}|pane_present",
                         agent_reopen.reopen_one(RID, session="aitasks"))

    def test_lost_output_is_identified_by_name(self):
        self.seam("identify")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(line.startswith(f"REOPENED:{RID}|fresh"), line)

    def test_nonzero_rc_with_the_window_present_continues(self):
        """An rc of -1 after the server created the window is a partial launch."""
        self.seam("launch_uncertain")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(line.startswith(f"REOPENED:{RID}|fresh"), line)
        self.assertEqual(1, len(self.world.panes))

    def test_nonzero_rc_and_no_window_is_a_plain_failure(self):
        self.world.fail_new_window = True
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPEN_FAILED:{RID}|launch:rc=1", line)
        self.assertEqual("", self.record()["op_nonce"], "the lease must be released")

    def test_uncertain_lookup_reports_uncertain_and_the_rerun_adopts(self):
        self.seam("launch_uncertain,lookup")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPEN_FAILED:{RID}|launch:uncertain", line)
        self.assertEqual("", self.record()["op_nonce"])
        # The window the server did create is unstamped — only its name claims it.
        self.seam("")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(line.startswith(f"REOPENED:{RID}|adopted|"), line)
        self.assertEqual(1, len(self.world.panes), "no second window")
        pane = self.record()["pane_id"]
        self.assertEqual("agent-pick-1847", self.world.panes[pane]["window_name"])

    def test_stamp_failure_kills_by_name_and_commits_nothing(self):
        self.seam("stamp")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPEN_FAILED:{RID}|stamp", line)
        self.assertEqual({}, self.world.panes)
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertIn("kill-window", self.world.branches()[-1])

    def test_a_kill_raced_by_a_rename_is_labelled_name_mismatch(self):
        """Reopen names WHY its name-guarded kill did not take: the window it
        guarded on was renamed between the before-read and the dispatch. Restore
        says `kill-failed` for the same race; each keeps its own label (t1883)."""
        self.seam("stamp")
        world, real_run = self.world, self.world.run
        reads = []

        def run(args, timeout=None):
            out = real_run(args, timeout)
            if args[0] == "new-window":
                reads.clear()
            elif args[0] == "display-message":
                reads.append(args)
                if len(reads) == 2:  # 1: the stamp verification, 2: the kill's before-read
                    for p in world.panes.values():
                        if p["window_name"] == agent_reopen.attempt_name(RID, NONCE):
                            p["window_name"] = "renamed-meanwhile"
            return out
        world.run = run
        line = agent_reopen.reopen_one(RID, session="aitasks")
        (survivor,) = world.panes
        self.assertEqual(
            f"REOPEN_FAILED:{RID}|stamp|cleanup:present:name-mismatch|pane:{survivor}", line)

    def test_rename_failure_kills_by_stamp(self):
        self.seam("rename")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPEN_FAILED:{RID}|rename", line)
        self.assertEqual({}, self.world.panes)
        self.assertNotIn("standin-respawned", self.store.verbs())

    def test_store_failure_kills_by_stamp_and_never_unstamps(self):
        self.store.commit_rc = 5
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(line.startswith(f"REOPEN_FAILED:{RID}|store:"), line)
        self.assertEqual({}, self.world.panes)
        self.assertFalse([c for c in self.world.calls if c[0] == "set-option"
                          and "-pu" in c], "must never unstamp")
        self.assertEqual("", self.record()["op_nonce"])

    def test_store_failure_with_failed_cleanup_leaves_a_named_stamped_survivor(self):
        self.store.commit_rc = 5
        self.seam("cleanup")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertIn("|cleanup:present:seam|pane:", line)
        (survivor,) = self.world.panes.values()
        self.assertEqual(RID, survivor[FROZEN])
        self.assertEqual("agent-pick-1847", survivor["window_name"],
                         "the rename precedes the commit")
        # The next run adopts it — no second window, no suffix, no rename.
        self.store.commit_rc = 0
        self.seam("")
        n_before = len(self.world.calls)
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(line.startswith(f"REOPENED:{RID}|adopted|aitasks:agent-pick-1847|"), line)
        self.assertEqual(1, len(self.world.panes))
        self.assertFalse([c for c in self.world.calls[n_before:]
                          if c[0] == "if-shell" and "rename-window" in c[5]])

    def test_suffix_is_stable_across_an_adoption(self):
        self.world.add("aitasks", "agent-pick-1847")      # an unrelated holder
        self.store.commit_rc = 5
        self.seam("cleanup")
        agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(1, len(self.windows_named("agent-pick-1847-2")))
        self.store.commit_rc = 0
        self.seam("")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertIn("|aitasks:agent-pick-1847-2|", line)
        self.assertEqual([], self.windows_named("agent-pick-1847-3"))

    def test_a_viewer_committed_before_our_lease_is_not_duplicated(self):
        """Both runs saw `gone`; the other one committed, then we got a lease.

        The pre-check reading is stale by then, so the decision must come from
        a re-read under the lease.
        """
        def other_run_committed():
            pane = self.world.add("aitasks", "agent-pick-1847", frozen=RID)
            self.record()["pane_id"] = pane
        self.store.on_lease = other_run_committed
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPEN_SKIPPED:{RID}|pane_present", line)
        self.assertNotIn("new-window", self.world.verbs())
        self.assertEqual(1, len(self.world.panes))
        self.assertIn("lease-release", self.store.verbs())

    def test_a_survivor_appearing_before_our_lease_is_adopted_not_duplicated(self):
        def survivor_appeared():
            self.world.add("aitasks", "agent-pick-1847", frozen=RID)
        self.store.on_lease = survivor_appeared
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(line.startswith(f"REOPENED:{RID}|adopted|"), line)
        self.assertNotIn("new-window", self.world.verbs())

    def test_a_record_that_left_frozen_before_our_lease_is_skipped(self):
        def restored_meanwhile():
            self.record()["state"] = "live"
        self.store.on_lease = restored_meanwhile
        self.assertEqual(f"REOPEN_SKIPPED:{RID}|state:live",
                         agent_reopen.reopen_one(RID, session="aitasks"))
        self.assertNotIn("new-window", self.world.verbs())

    def test_an_unreadable_reread_under_the_lease_is_a_failure(self):
        """`store_show` answers {} for an unreadable store too: never a skip."""
        def store_became_unreadable():
            self.store.records.pop(RID)
        self.store.on_lease = store_became_unreadable
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPEN_FAILED:{RID}|reread:record unreadable", line)
        self.assertIn("lease-release", self.store.verbs())
        self.assertNotIn("new-window", self.world.verbs())

    def test_session_scoped_reads_use_an_unambiguous_target(self):
        """Every session-scoped read is `=S:` (the fake asserts it on each call)."""
        self.seam("identify")                     # forces the name lookup too
        agent_reopen.reopen_one(RID, session="aitasks")
        scoped = [c for c in self.world.calls
                  if c[0] in ("list-windows",) or (c[0] == "list-panes" and "-s" in c)]
        self.assertTrue(scoped, "anti-vacuity: session-scoped reads were issued")
        for call in scoped:
            self.assertEqual("=aitasks:", call[call.index("-t") + 1])

    def test_lease_held_is_skipped_without_launching(self):
        self.store.lease_rc = agent_reopen.EXIT_LEASE_HELD
        self.assertEqual(f"REOPEN_SKIPPED:{RID}|lease_held",
                         agent_reopen.reopen_one(RID, session="aitasks"))
        self.assertNotIn("new-window", self.world.verbs())

    def test_non_frozen_state_is_skipped(self):
        self.record()["state"] = "live"
        self.assertEqual(f"REOPEN_SKIPPED:{RID}|state:live",
                         agent_reopen.reopen_one(RID))

    def test_unattributed_session_fails_closed_before_any_window(self):
        line = agent_reopen.reopen_one(RID, session="C")
        self.assertEqual(f"REOPEN_FAILED:{RID}|session_not_for_root:C", line)
        self.assertNotIn("new-window", self.world.verbs())
        self.assertEqual("", self.record()["op_nonce"])

    def test_option_like_session_is_targeted(self):
        agent_reopen.reopen_one(RID, session="-n")
        nw = next(c for c in self.world.calls if c[0] == "new-window")
        self.assertEqual("=-n:", nw[nw.index("-t") + 1])


class TestSpacedRecordedName(_Base):
    """A recorded window name with surrounding spaces survives a reopen (t2067).

    The record is read verbatim, so the final name keeps its spaces; the tmux
    read that verifies the rename must keep them too, or a rename that took is
    judged failed and the viewer is torn down.
    """

    SPACED = " agent-pick-1847 "

    def setUp(self) -> None:
        super().setUp()
        self.record()["window"] = self.SPACED

    def test_a_fresh_viewer_takes_the_spaced_name(self):
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(
            line.startswith(f"REOPENED:{RID}|fresh|aitasks:{self.SPACED}|%"), line)
        pane = self.record()["pane_id"]
        self.assertEqual(self.SPACED, self.world.panes[pane]["window_name"])
        self.assertEqual("", self.record()["op_nonce"])

    def test_a_stranded_viewer_is_adopted_under_the_spaced_name(self):
        pane = self.world.add("aitasks", "odd-name", frozen=RID)
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPENED:{RID}|adopted|aitasks:{self.SPACED}|{pane}", line)
        self.assertEqual(self.SPACED, self.world.panes[pane]["window_name"])
        self.assertEqual(pane, self.record()["pane_id"])

    def test_a_viewer_already_carrying_the_spaced_name_is_not_renamed(self):
        pane = self.world.add("aitasks", self.SPACED, frozen=RID)
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPENED:{RID}|adopted|aitasks:{self.SPACED}|{pane}", line)
        self.assertFalse([b for b in self.world.branches() if "rename-window" in b])


# --- adoption ----------------------------------------------------------------


class TestAdopt(_Base):
    def test_ready_only_viewer_is_stamped_renamed_and_recorded(self):
        pane = self.world.add("aitasks", "odd-name", ready=RID)
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPENED:{RID}|adopted|aitasks:agent-pick-1847|{pane}", line)
        self.assertEqual(RID, self.world.panes[pane][FROZEN])
        self.assertEqual(pane, self.record()["pane_id"])
        self.assertNotIn("new-window", self.world.verbs())
        self.assertEqual([("aitasks", "agent-pick-1847", pane, ROOT)],
                         self.companions,
                         "the adopted viewer gets its companion (t2462_1)")

    def test_viewer_in_another_session_is_moved_into_the_selected_one(self):
        pane = self.world.add("A", "agent-pick-1847", frozen=RID)
        line = agent_reopen.reopen_one(RID, session="B")
        self.assertTrue(line.startswith(f"REOPENED:{RID}|adopted|B:"), line)
        self.assertEqual("B", self.world.panes[pane]["session_name"])

    def test_without_a_session_the_viewer_stays_where_it_is(self):
        pane = self.world.add("A", "agent-pick-1847", frozen=RID)
        agent_reopen.reopen_one(RID)
        self.assertEqual("A", self.world.panes[pane]["session_name"])

    def test_a_failed_move_touches_nothing_and_releases(self):
        pane = self.world.add("A", "agent-pick-1847", frozen=RID)
        self.seam("move")
        line = agent_reopen.reopen_one(RID, session="B")
        self.assertEqual(f"REOPEN_FAILED:{RID}|adopt:move|pane:{pane}", line)
        self.assertIn(pane, self.world.panes, "adoption never kills")
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual("", self.record()["op_nonce"])

    def test_a_failed_adopt_rename_keeps_the_pane_for_the_next_run(self):
        pane = self.world.add("aitasks", agent_reopen.attempt_name(RID, "deadbeef"),
                              frozen=RID)
        self.seam("rename")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertEqual(f"REOPEN_FAILED:{RID}|adopt:rename|pane:{pane}", line)
        self.assertIn(pane, self.world.panes)
        self.seam("")
        line = agent_reopen.reopen_one(RID, session="aitasks")
        self.assertTrue(line.startswith(f"REOPENED:{RID}|adopted|aitasks:agent-pick-1847|"), line)


# --- an exited viewer is restarted in place (t2462_1) ---------------------------


class TestRespawnExited(_Base):
    """`reopen <id>` on the record's own dead stamped pane respawns it in place
    through the core `reconcile` shares, with ``require_dead``."""

    def setUp(self) -> None:
        super().setUp()
        env = unittest.mock.patch.dict(os.environ,
                                       {"AITASKS_FROZEN_STANDIN_CMD": "true"})
        env.start()
        self.addCleanup(env.stop)
        self.pane = self.world.add("aitasks", "agent-pick-1847", frozen=RID,
                                   ready=RID, pane_id="%1", dead=True)
        self.pid = self.world.panes["%1"]["pane_pid"]

    def reopen(self):
        return agent_reopen.reopen_one(RID, session="aitasks")

    def respawned(self):
        return any("respawn-pane" in b for b in self.world.branches())

    def test_an_exited_viewer_is_respawned_in_place_with_its_companion(self):
        line = self.reopen()
        self.assertEqual(f"REOPENED:{RID}|respawned|aitasks:agent-pick-1847|%1",
                         line)
        self.assertEqual("0", self.world.panes["%1"]["pane_dead"])
        (dispatch,) = [c for c in self.world.calls if c[0] == "if-shell"]
        self.assertEqual(f"#{{&&:#{{==:#{{{FROZEN}}},{RID}}},#{{pane_dead}}}}",
                         dispatch[4], "require_dead: the pane must still be dead")
        self.assertEqual("%1", self.record()["pane_id"])
        self.assertEqual("", self.record()["op_nonce"])
        self.assertNotIn("new-window", self.world.verbs())
        self.assertEqual([("aitasks", "agent-pick-1847", "%1", ROOT)],
                         self.companions)

    def test_a_live_tracked_viewer_is_still_present(self):
        self.world.panes["%1"]["pane_dead"] = "0"
        self.assertEqual(f"REOPEN_SKIPPED:{RID}|pane_present", self.reopen())
        self.assertNotIn("lease-take", self.store.verbs())

    def test_a_viewer_restarted_under_the_lease_is_left_alone(self):
        self.world.before_dispatch = (
            lambda: self.world.panes["%1"].update(pane_dead="0"))
        self.assertEqual(f"REOPEN_SKIPPED:{RID}|pane_present", self.reopen())
        self.assertEqual(self.pid, self.world.panes["%1"]["pane_pid"],
                         "the guarded branch declined: no respawn of a live viewer")
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual(RID, self.world.panes["%1"][READY])
        self.assertEqual([], self.companions)
        self.assertEqual("", self.record()["op_nonce"])

    def test_a_pane_that_vanished_commits_the_gone_pair(self):
        self.world.before_dispatch = lambda: self.world.panes.pop("%1")
        self.assertEqual(f"REOPEN_SKIPPED:{RID}|pane_vanished", self.reopen())
        self.assertEqual("", self.record()["pane_id"])
        self.assertEqual([], self.companions)

    def test_a_refused_respawn_fails_and_keeps_the_location(self):
        self.world.refuse_respawn = True
        self.assertEqual(f"REOPEN_FAILED:{RID}|respawn refused", self.reopen())
        self.assertEqual(("%1", ""), (self.record()["pane_id"],
                                      self.record()["op_nonce"]))
        self.assertEqual([], self.companions)

    def test_a_replacement_that_exited_at_once_is_not_reopened(self):
        self.world.respawn_exits = True
        self.assertEqual(f"REOPEN_FAILED:{RID}|respawn refused", self.reopen())
        self.assertEqual(("%1", ""), (self.record()["pane_id"],
                                      self.record()["op_nonce"]))
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual([], self.companions)

    def test_an_unknown_outcome_keeps_the_location(self):
        self.world.after_dispatch = lambda: self.world.display_fail.add("%1")
        self.assertEqual(f"REOPEN_FAILED:{RID}|outcome unknown", self.reopen())
        self.assertEqual(("%1", ""), (self.record()["pane_id"],
                                      self.record()["op_nonce"]))
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual([], self.companions)

    def test_a_failed_write_fails_without_a_companion(self):
        self.store.commit_rc = 5
        line = self.reopen()
        self.assertTrue(line.startswith(f"REOPEN_FAILED:{RID}|store:"), line)
        self.assertEqual([], self.companions)
        self.assertEqual("", self.record()["op_nonce"])

    def test_a_survivor_appearing_under_the_lease_is_refused(self):
        survivor = self.world.add("aitasks", "x")
        self.world.panes[survivor][ops.RESTORE_ATTEMPT_OPTION] = (
            ops.restore_attempt_value(RID, "0a1b2c3d"))
        self.store.on_lease = None
        line = self.reopen()
        self.assertTrue(line.startswith(f"REOPEN_FAILED:{RID}|restore_survivor"),
                        line)
        self.assertFalse(self.respawned())

    def test_root_reopen_leaves_exited_viewers_alone(self):
        lines = agent_reopen.reopen_all(ROOT, session="aitasks")
        self.assertFalse(self.respawned(), lines)
        self.assertEqual("1", self.world.panes["%1"]["pane_dead"])


# --- the census (t2462_1) ---------------------------------------------------------


class TestCensus(_Base):
    def census(self, root=ROOT):
        return agent_reopen.census(root)

    def test_every_kind_is_counted_from_one_store_read(self):
        self.store.records = {}
        kinds = {"aaaaaaaa": "open", "bbbbbbbb": "exited", "cccccccc": "gone",
                 "dddddddd": "stranded", "eeeeeeee": "survivor"}
        for i, rid in enumerate(kinds):
            self.store.records[rid] = rec(rid, pane_id=f"%{10 + i}",
                                          window=f"agent-{rid[0]}")
        self.world.add("aitasks", "agent-a", frozen="aaaaaaaa", pane_id="%10")
        self.world.add("aitasks", "agent-b", frozen="bbbbbbbb", pane_id="%11",
                       dead=True)
        self.world.add("aitasks", "agent-d", frozen="dddddddd")
        survivor = self.world.add("aitasks", "x")
        self.world.panes[survivor][ops.RESTORE_ATTEMPT_OPTION] = (
            ops.restore_attempt_value("eeeeeeee", "0a1b2c3d"))
        lines = self.census()
        self.assertEqual(1, sum(1 for c in self.store.calls if c[0] == "list"))
        self.assertNotIn("show", self.store.verbs())
        root_line = lines[0]
        self.assertTrue(root_line.startswith("CENSUS_ROOT:"), root_line)
        self.assertEqual(["1", "1", "1", "1", "1", "0"],
                         root_line.split("|")[2:8], root_line)
        self.assertTrue(root_line.endswith(f"|{ROOT}"))
        by_id = {ln.split(":", 1)[1].split("|")[0]: ln.split("|")
                 for ln in lines if ln.startswith("CENSUS:")}
        self.assertEqual(kinds, {rid: f[1] for rid, f in by_id.items()})
        self.assertEqual("%10", by_id["aaaaaaaa"][2])
        self.assertEqual("%11", by_id["bbbbbbbb"][2], "exited carries its pane")
        for rid in ("cccccccc", "dddddddd", "eeeeeeee"):
            self.assertEqual("-", by_id[rid][2], rid)
        self.assertEqual("CENSUS_COUNT:5", lines[-1])

    def test_an_exited_viewer_is_reported_without_any_repair(self):
        self.world.add("aitasks", "agent-pick-1847", frozen=RID, pane_id="%1",
                       dead=True)
        lines = self.census()
        self.assertIn(f"CENSUS:{RID}|exited|%1|agent-pick-1847|1847|"
                      f"2026-09-21T22:40:00Z|{ROOT}", lines)
        self.assertEqual([], [c for c in self.world.calls
                              if c[0] in ("if-shell", "new-window")])
        self.assertNotIn("lease-take", self.store.verbs())

    def test_a_dead_pane_with_a_survivor_is_a_survivor(self):
        self.world.add("aitasks", "agent-pick-1847", frozen=RID, pane_id="%1",
                       dead=True)
        survivor = self.world.add("aitasks", "x")
        self.world.panes[survivor][ops.RESTORE_ATTEMPT_OPTION] = (
            ops.restore_attempt_value(RID, "0a1b2c3d"))
        lines = self.census()
        self.assertTrue(any(ln.startswith(f"CENSUS:{RID}|survivor|-|")
                            for ln in lines), lines)

    def test_a_stale_location_is_gone(self):
        lines = self.census()
        self.assertTrue(any(ln.startswith(f"CENSUS:{RID}|gone|-|")
                            for ln in lines), lines)

    def test_an_unreachable_tmux_is_an_error_not_a_kind(self):
        self.world.unreachable = True
        lines = self.census()
        self.assertFalse([ln for ln in lines if ln.startswith("CENSUS:")], lines)
        self.assertTrue([ln for ln in lines if ln.startswith("CENSUS_ERROR:")],
                        lines)

    def test_an_unreadable_store_is_none_and_exit_1(self):
        self.store.list_rc = 4
        self.assertIsNone(self.census())
        rc, _ = _main_output("census", "--root", ROOT)
        self.assertEqual(1, rc)

    def test_the_cli_takes_exactly_one_scope(self):
        for argv in ((), ("--root",), ("--root", ROOT, "--all-roots")):
            with self.subTest(argv=argv):
                self.assertEqual(2, _main_output("census", *argv)[0])
        rc, lines = _main_output("census", "--all-roots")
        self.assertEqual(0, rc)
        self.assertTrue(lines[-1].startswith("CENSUS_COUNT:"))


# --- batch + CLI -------------------------------------------------------------


class TestBatchAndCli(_Base):
    def test_reopen_all_covers_gone_and_stranded(self):
        self.store.records[OTHER] = rec(OTHER, window="agent-other", pane_id="%2")
        self.world.add("aitasks", "x", ready=OTHER)
        lines = agent_reopen.reopen_all(ROOT, session="aitasks")
        self.assertEqual("REOPEN_ALL:2/2", lines[-1])
        self.assertTrue(any(f"REOPENED:{RID}|fresh" in ln for ln in lines))
        self.assertTrue(any(f"REOPENED:{OTHER}|adopted" in ln for ln in lines))

    def test_seam_parses_a_comma_set_only_in_test_mode(self):
        self.seam("store, cleanup")
        self.assertTrue(agent_reopen._seam("store"))
        self.assertTrue(agent_reopen._seam("cleanup"))
        self.assertFalse(agent_reopen._seam("stamp"))
        with unittest.mock.patch.dict(os.environ, {"AITASKS_TEST_MODE": "0"}):
            self.assertFalse(agent_reopen._seam("store"))

    def _main(self, *argv):
        with unittest.mock.patch("sys.stdout"), unittest.mock.patch("sys.stderr"):
            return agent_reopen.main(list(argv))

    def test_cli_grammar(self):
        self.assertEqual(2, self._main())
        self.assertEqual(2, self._main("gone"))
        self.assertEqual(2, self._main("reopen", "--session"))
        self.assertEqual(2, self._main("reopen", RID, "--session", "a.b"))
        self.assertEqual(2, self._main("reopen", RID, "--session", "a:b"))
        self.assertEqual(2, self._main("reopen", "not-an-id"))
        self.assertEqual(2, self._main("gone", "--root", ROOT, "--session", "x"))
        self.assertEqual(0, self._main("gone", "--root", ROOT))
        self.assertEqual(0, self._main("reopen", RID, "--session", "-n"))


def _main_output(*argv) -> tuple[int, list[str]]:
    """``agent_reopen.main`` with stdout captured as lines."""
    import io
    buf = io.StringIO()
    with unittest.mock.patch("sys.stdout", buf), unittest.mock.patch("sys.stderr"):
        rc = agent_reopen.main(list(argv))
    return rc, buf.getvalue().splitlines()


class TestAllRoots(_Base):
    """`gone --all-roots`: every project's records, grouped, with a root state (t2039)."""

    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.mkdtemp(prefix="t2039_roots_")
        self.addCleanup(shutil.rmtree, tmp, True)
        tmp = os.path.realpath(tmp)

        def project(name: str, marker: bool = True) -> str:
            root = os.path.join(tmp, name)
            if marker:
                os.makedirs(os.path.join(root, "aitasks", "metadata"))
                Path(root, "aitasks", "metadata", "project_config.yaml").write_text("")
            return root

        self.reg = project("reg_dir")             # registered as "alpha"
        self.unreg = project("unreg_dir")         # a project, never registered
        self.gone = project("gone_dir", marker=False)   # registered, directory gone
        self.index = os.path.join(tmp, "projects.yaml")
        Path(self.index).write_text(
            "projects:\n"
            f"  - name: alpha\n    path: {self.reg}\n"
            f"  - name: beta\n    path: {self.gone}\n")
        env = unittest.mock.patch.dict(os.environ, {"AITASKS_PROJECTS_INDEX": self.index})
        env.start()
        self.addCleanup(env.stop)
        self.store.records = {}
        for rid, root, window in (("aaaaaaaa", self.reg, "agent-a"),
                                  ("bbbbbbbb", self.unreg, "agent-b"),
                                  ("cccccccc", self.gone, "agent-c")):
            self.store.records[rid] = rec(rid, root=root, window=window, pane_id="%9")

    def test_groups_carry_state_name_and_the_root_last(self):
        lines = agent_reopen.gone_all_roots()
        self.assertEqual([
            f"GONE_ROOT:ok|alpha|{self.reg}",
            f"GONE:aaaaaaaa|gone|agent-a|1847|2026-09-21T22:40:00Z|ok|ok|{self.reg}",
            f"GONE_ROOT:missing|beta|{self.gone}",
            f"GONE:cccccccc|gone|agent-c|1847|2026-09-21T22:40:00Z|ok|ok|{self.gone}",
            f"GONE_ROOT:unregistered|unreg_dir|{self.unreg}",
            f"GONE:bbbbbbbb|gone|agent-b|1847|2026-09-21T22:40:00Z|ok|ok|{self.unreg}",
            "GONE_COUNT:3",
        ], lines)

    def test_the_store_is_listed_without_a_root(self):
        agent_reopen.gone_all_roots()
        lists = [c for c in self.store.calls if c[0] == "list"]
        self.assertEqual([("list", "--state", "frozen", "--full")], lists)

    def test_a_tracked_record_and_its_root_are_not_listed(self):
        self.world.add("alpha_s", "agent-a", frozen="aaaaaaaa", pane_id="%9")
        lines = agent_reopen.gone_all_roots()
        self.assertFalse(any(self.reg in ln for ln in lines), lines)
        self.assertEqual("GONE_COUNT:2", lines[-1])

    def test_an_unreadable_registry_is_unverified_never_unregistered(self):
        os.unlink(self.index)
        os.mkdir(self.index)                      # exists, but is not a file
        headers = [ln for ln in agent_reopen.gone_all_roots() if ln.startswith("GONE_ROOT:")]
        self.assertIn(f"GONE_ROOT:unverified|reg_dir|{self.reg}", headers)
        self.assertIn(f"GONE_ROOT:unverified|unreg_dir|{self.unreg}", headers)
        self.assertIn(f"GONE_ROOT:missing|gone_dir|{self.gone}", headers,
                      "a missing directory is missing whatever the registry says")
        self.assertFalse(any(":ok|" in h or ":unregistered|" in h for h in headers),
                         "a registry that could not be read decides nothing")

    def test_an_unlookable_marker_spoils_only_its_own_root(self):
        """Before Python 3.14 `Path.is_file()` re-raises a PermissionError (a
        directory without search permission). It must stay that root's state,
        never abort the listing of the healthy ones. Injected, because 3.14
        swallows it and this suite may run there."""
        real_is_file = Path.is_file
        locked = self.unreg

        def is_file(path):
            if str(path).startswith(locked + os.sep):
                raise PermissionError(13, "Permission denied", str(path))
            return real_is_file(path)

        with unittest.mock.patch.object(Path, "is_file", is_file):
            lines = agent_reopen.gone_all_roots()
            rc, _out = _main_output("gone", "--all-roots")
        self.assertEqual(0, rc)
        self.assertIn(f"GONE_ROOT:inaccessible|unreg_dir|{self.unreg}", lines)
        self.assertIn(f"GONE_ROOT:ok|alpha|{self.reg}", lines,
                      "the healthy project is still listed, and still actionable")
        self.assertIn(f"GONE_ROOT:missing|beta|{self.gone}", lines)
        self.assertEqual("GONE_COUNT:3", lines[-1])

    def test_unreachable_tmux_yields_rooted_errors(self):
        self.world.unreachable = True
        lines = agent_reopen.gone_all_roots()
        self.assertIn(f"GONE_ERROR:aaaaaaaa|tmux_unreachable|{self.reg}", lines)
        self.assertIn(f"GONE_ROOT:ok|alpha|{self.reg}", lines)
        self.assertEqual("GONE_COUNT:0", lines[-1])

    def test_a_root_with_a_newline_is_reported_not_printed(self):
        # Injected below the store: its `show` line protocol would truncate the
        # value at the newline before this code ever saw it.
        odd = rec("dddddddd", root="/a\nb", window="agent-d", pane_id="%9")
        with unittest.mock.patch.object(agent_reopen, "_classified",
                                        return_value=([(odd, "gone", None)], [])):
            lines = agent_reopen.gone_all_roots()
        self.assertIn("GONE_ERROR:dddddddd|root_unprintable", lines)
        self.assertFalse(any("\n" in ln for ln in lines))

    def test_cli_all_roots_and_root_outputs(self):
        rc, lines = _main_output("gone", "--all-roots")
        self.assertEqual(0, rc)
        self.assertEqual("GONE_COUNT:3", lines[-1])
        rc, lines = _main_output("gone", "--root", self.reg)
        self.assertEqual(0, rc)
        self.assertEqual([
            "GONE:aaaaaaaa|gone|agent-a|1847|2026-09-21T22:40:00Z|ok|ok",
            "GONE_COUNT:1"], lines, "`gone --root` keeps its 7-field shape")
        self.store.list_rc = 1
        rc, lines = _main_output("gone", "--all-roots")
        self.assertEqual((1, ["GONE_ERROR:*|store unreadable"]), (rc, lines))


class TestCompanions(_Base):
    """`companions`: every TRACKED viewer gets its companion; nothing else (t2039)."""

    def setUp(self) -> None:
        super().setUp()
        self.spawned: list[tuple] = []

        def spawn(*args):
            self.spawned.append(args)
            return "%900"

        p = unittest.mock.patch.object(agent_restore, "_spawn_companion", side_effect=spawn)
        p.start()
        self.addCleanup(p.stop)

    def test_a_tracked_live_viewer_gets_one(self):
        self.world.add("aitasks", "agent-pick-1847", frozen=RID, pane_id="%1")
        lines, status = agent_reopen.companions(ROOT)
        self.assertEqual(0, status)
        self.assertEqual([("aitasks", "agent-pick-1847", "%1", ROOT)], self.spawned)
        self.assertEqual([f"COMPANION_SPAWNED:{RID}|aitasks:agent-pick-1847|%900",
                          "COMPANION_COUNT:1"], lines)

    def test_all_roots_reaches_every_project(self):
        self.store.records[OTHER] = rec(OTHER, root="/elsewhere", window="agent-o",
                                        pane_id="%2")
        self.world.add("aitasks", "agent-pick-1847", frozen=RID, pane_id="%1")
        self.world.add("other", "agent-o", frozen=OTHER, pane_id="%2")
        lines, _status = agent_reopen.companions(None)
        self.assertEqual({"%1", "%2"}, {a[2] for a in self.spawned})
        self.assertEqual("COMPANION_COUNT:2", lines[-1])

    def test_dead_gone_and_stranded_viewers_get_none(self):
        self.world.add("aitasks", "agent-pick-1847", frozen=RID, pane_id="%1", dead=True)
        self.store.records[OTHER] = rec(OTHER, window="agent-o", pane_id="%2")
        self.world.add("aitasks", "x", ready=OTHER)        # stranded, not tracked
        lines, status = agent_reopen.companions(ROOT)
        self.assertEqual(0, status)
        self.assertEqual([], self.spawned)
        self.assertEqual(["COMPANION_COUNT:0"], lines)

    def test_a_refused_spawn_is_not_reported(self):
        self.world.add("aitasks", "agent-pick-1847", frozen=RID, pane_id="%1")
        with unittest.mock.patch.object(agent_restore, "_spawn_companion", return_value=None):
            lines, status = agent_reopen.companions(ROOT)
        self.assertEqual((["COMPANION_COUNT:0"], 0), (lines, status))

    def test_unreachable_tmux_and_store_fail(self):
        self.world.unreachable = True
        lines, status = agent_reopen.companions(ROOT)
        self.assertEqual(1, status)
        self.assertEqual("COMPANION_ERROR:*|tmux unreachable", lines[0])
        self.world.unreachable = False
        self.store.list_rc = 1
        lines, status = agent_reopen.companions(None)
        self.assertEqual((1, "COMPANION_ERROR:*|store unreadable"), (status, lines[0]))
        self.assertEqual([], self.spawned)

    def test_cli_grammar(self):
        main = TestBatchAndCli._main
        self.assertEqual(2, main(self, "companions"))
        self.assertEqual(2, main(self, "companions", "--root", ROOT, "--all-roots"))
        self.assertEqual(2, main(self, "companions", "--all-roots", "--session", "x"))
        self.assertEqual(2, main(self, "companions", "--all-roots", "extra"))
        self.assertEqual(2, main(self, "gone", "--root", ROOT, "--all-roots"))
        self.assertEqual(2, main(self, "gone", "--all-roots", "--session", "x"))
        self.assertEqual(2, main(self, "reopen", "--all-roots"))
        self.assertEqual(0, main(self, "companions", "--all-roots"))
        self.assertEqual(0, main(self, "gone", "--all-roots"))


class TestSingleStoreRead(_Base):
    """One store read per listing pass, not a `show` per record (t2041).

    `ait ide` runs `gone --all-roots` and `companions --all-roots` on every
    start, over every project; a `show` per record was a subprocess and a
    whole-store reload each.
    """

    N = 5

    def setUp(self) -> None:
        super().setUp()
        self.ids = [f"0000000{i}" for i in range(1, self.N + 1)]
        self.store.records = {
            rid: rec(rid, window=f"agent-{rid}", pane_id=f"%{i}")
            for i, rid in enumerate(self.ids, start=1)}

    def calls(self, verb: str) -> list[tuple]:
        return [c for c in self.store.calls if c[0] == verb]

    def test_gone_all_roots_reads_the_store_once(self):
        lines = agent_reopen.gone_all_roots()
        self.assertEqual(f"GONE_COUNT:{self.N}", lines[-1], "anti-vacuity: all listed")
        self.assertEqual([("list", "--state", "frozen", "--full")], self.calls("list"))
        self.assertEqual([], self.calls("show"))

    def test_companions_all_roots_reads_the_store_once(self):
        for i, rid in enumerate(self.ids, start=1):
            self.world.add("aitasks", f"agent-{rid}", frozen=rid, pane_id=f"%{i}")
        lines, status = agent_reopen.companions(None)
        self.assertEqual((0, self.N), (status, len(self.companions)),
                         "anti-vacuity: every tracked viewer was offered a companion")
        self.assertEqual("COMPANION_COUNT:0", lines[-1])   # the stub spawns nothing
        self.assertEqual(1, len(self.calls("list")))
        self.assertEqual([], self.calls("show"))

    def test_gone_root_reads_the_store_once(self):
        rc, lines = _main_output("gone", "--root", ROOT)
        self.assertEqual((0, f"GONE_COUNT:{self.N}"), (rc, lines[-1]))
        self.assertEqual(1, len(self.calls("list")))
        self.assertEqual([], self.calls("show"))

    def test_reopen_all_batches_only_the_listing(self):
        """The listing is one read; each `reopen_one` still reads its own record,
        before the lease and again under it."""
        lines = agent_reopen.reopen_all(ROOT, session="aitasks")
        self.assertEqual(f"REOPEN_ALL:{self.N}/{self.N}", lines[-1])
        self.assertEqual(1, len(self.calls("list")))
        verbs = self.store.verbs()
        self.assertEqual(["list", "show", "lease-take", "show"], verbs[:4],
                         "the listing pass issues no `show`; reopen_one's reads remain")
        self.assertEqual([("show", rid, "--json") for rid in self.ids for _ in (0, 1)],
                         self.calls("show"))

    def assert_unreadable_everywhere(self):
        rc, lines = _main_output("gone", "--all-roots")
        self.assertEqual((1, ["GONE_ERROR:*|store unreadable"]), (rc, lines))
        rc, lines = _main_output("gone", "--root", ROOT)
        self.assertEqual((1, ["GONE_ERROR:*|store unreadable"]), (rc, lines))
        lines, status = agent_reopen.companions(None)
        self.assertEqual((1, "COMPANION_ERROR:*|store unreadable"), (status, lines[0]))
        self.assertEqual(["REOPEN_FAILED:*|store unreadable", "REOPEN_ALL:0/0"],
                         agent_reopen.reopen_all(ROOT))
        self.assertEqual([], self.calls("show"))
        self.assertNotIn("new-window", self.world.verbs())

    def test_an_unreadable_store_is_never_an_empty_listing(self):
        self.store.list_rc = 4
        self.assert_unreadable_everywhere()

    def test_an_unparseable_batch_is_never_an_empty_listing(self):
        self.store.list_garbage = True
        self.assert_unreadable_everywhere()

    #: Stored identifiers no restore can launch with. Reads are verbatim
    #: (t2067), so each arrives as stored and `usable_identifier` refuses it:
    #: whitespace, and every `str.splitlines` break — `\r`, `\x0b`, `\u2028`, …
    #: — not just `\n`.
    UNUSABLE = {
        "spaces": dict(codeagent_session_id=" ", task_id=" \t"),
        "leading_newline": dict(codeagent_session_id="\nsession-1", task_id="\n2041"),
        "carriage_return": dict(codeagent_session_id="\rsession-1", task_id="\x0b2041"),
        "unicode_break": dict(codeagent_session_id="\u2028session-1", task_id="\x852041"),
        "surrounding_space": dict(codeagent_session_id=" session-1", task_id="2041 "),
    }

    def offer_and_restore(self, rid: str) -> tuple[list[str], list[str]]:
        """``(listed resume|repick, restore's lines for both modes)``."""
        rc, lines = _main_output("gone", "--root", ROOT)
        gone = [ln for ln in lines if ln.startswith("GONE:")]
        self.assertEqual((0, 1), (rc, len(gone)), lines)
        return gone[0].split("|")[-2:], [
            agent_restore.restore(rid, session="aitasks").line,
            agent_restore.restore(rid, repick=True, session="aitasks").line]

    def test_the_offer_lists_the_eligibility_restore_applies(self):
        """The offer must advertise what restore accepts: both read the record
        verbatim and judge it with the same `usable_identifier` rule."""
        rid = "0000beef"
        for name, fields in self.UNUSABLE.items():
            with self.subTest(name):
                self.store.records = {rid: rec(rid, window="agent-ws", **fields)}
                listed, restored = self.offer_and_restore(rid)
                self.assertEqual(["no_session", "no_task_id"], listed,
                                 "anti-vacuity: every case is ineligible for both")
                self.assertEqual([f"RESTORE_FAILED:{rid}|no_session",
                                  f"RESTORE_FAILED:{rid}|no_task_id"], restored)

    def test_text_in_another_field_overrides_nothing(self):
        """Under `show`'s old line protocol a later `key:value` line inside
        another field overrode the real one. A JSON read keeps fields apart: the
        stored `sess-1` / `1847` stand, and offer and action agree they do."""
        rid = "0000beef"
        self.store.records = {rid: rec(
            rid, window="agent-ws", transcript_path="/t.jsonl\ncodeagent_session_id:",
            last_error="x\ntask_id: \nstate:live")}
        rc, lines = _main_output("gone", "--root", ROOT)
        gone = [ln for ln in lines if ln.startswith("GONE:")]
        self.assertEqual((0, ["ok", "ok"]), (rc, gone[0].split("|")[-2:]), lines)
        shown = ops.store_show(rid)
        self.assertEqual(("sess-1", "1847", "frozen"),
                         (shown["codeagent_session_id"], shown["task_id"], shown["state"]))
        self.assertEqual(("", ""), (agent_restore.resume_blocker(shown),
                                    agent_restore.repick_blocker(shown)))

    def test_listing_reads_exactly_what_show_reads(self):
        """The listing and every action read the same verbatim record: no field,
        path or otherwise, is stripped or cut on either side."""
        rid = "0000beef"
        self.store.records = {rid: rec(
            rid, root="/proj ", window=" agent-ws \nrest", pane_id=" %4",
            transcript_path="/t/x.jsonl ", capture_ansi="/c/a ", capture_txt="/c/t ")}
        [listed] = agent_reopen._frozen_records(None)
        self.assertEqual(ops.store_show(rid), listed)
        self.assertEqual(
            ("/proj ", " agent-ws \nrest", " %4", "/t/x.jsonl ", "/c/a ", "/c/t "),
            (listed["root"], listed["window"], listed["pane_id"],
             listed["transcript_path"], listed["capture_ansi"], listed["capture_txt"]))

    def test_a_line_break_in_a_listed_value_never_splits_the_wire_line(self):
        rid = "0000beef"
        for window in ("a\nb", "a\rb", "a\x0bb", "a\u2028b", "a\x85b", "a|b"):
            with self.subTest(window=window):
                line = agent_reopen.gone_line(rec(rid, window=window, frozen_at="t\r1"), "gone")
                self.assertEqual([line], line.splitlines())
                self.assertEqual(7, len(line.split("|")), line)

    def test_a_root_with_a_newline_reaches_the_unprintable_branch(self):
        """The batch carries the stored value whole; `show`'s line protocol cut
        it at the newline, so this case used to need injecting below the store."""
        self.store.records = {"dddddddd": rec("dddddddd", root="/a\nb", window="agent-d")}
        lines = agent_reopen.gone_all_roots()
        self.assertIn("GONE_ERROR:dddddddd|root_unprintable", lines)
        self.assertFalse(any("\n" in ln for ln in lines))


class TestRestoreHelpers(unittest.TestCase):
    """The shared eligibility and session-argument helpers in `agent_restore`."""

    def test_blockers(self):
        self.assertEqual("", agent_restore.resume_blocker(rec()))
        self.assertEqual("no_session",
                         agent_restore.resume_blocker(rec(codeagent_session_id="")))
        self.assertEqual("resume_unsupported:opencode",
                         agent_restore.resume_blocker(rec(agent_kind="opencode")))
        self.assertEqual("", agent_restore.repick_blocker(rec()))
        self.assertEqual("no_task_id", agent_restore.repick_blocker(rec(task_id="")))

    def test_take_session_arg(self):
        self.assertEqual((["x"], "-n", ""),
                         agent_restore.take_session_arg(["--session", "-n", "x"]))
        self.assertEqual((["x"], None, ""), agent_restore.take_session_arg(["x"]))
        self.assertTrue(agent_restore.take_session_arg(["--session"])[2])
        self.assertTrue(agent_restore.take_session_arg(["--session", ""])[2])
        self.assertTrue(agent_restore.take_session_arg(["--session", "a.b"])[2])
        self.assertTrue(agent_restore.take_session_arg(
            ["--session", "a", "--session", "b"])[2])


if __name__ == "__main__":
    unittest.main()
