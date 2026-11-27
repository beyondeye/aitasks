"""The ``aitask_trail_gather.sh membership`` verb (t2335_4): which of this
project's trails a set of tasks is in, in the line protocol the sitrep skill
reads before it says that a direction's tasks are in no trail.

* ``membership_lines`` (pure): one case per answer, and the fail-closed rules --
  ``NO_TRAIL`` only from a complete scan, a partial scan keeps its positive
  evidence and answers ``UNKNOWN`` for what it did not find, a failed scan and a
  ref of another project are ``UNKNOWN`` for every such ref;
* parity with the sitrep TUI: the verb prints ``Membership.lookup`` -- the
  derivation both surfaces share in ``lib/trail_membership.py`` -- so the TUI
  module re-exports the very same objects;
* the CLI: a bad id is ``ERROR:bad_task`` alone; and once end to end, through
  the real wrapper, over a real fixture repository whose two trails are stored
  with the real artifact CLI (the ``tests/test_trail_links.py`` end-to-end
  helpers).

Run: ~/.aitask/venv/bin/python -m pytest tests/test_trail_membership.py -q
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (REPO_ROOT / "tests", REPO_ROOT / ".aitask-scripts",
           REPO_ROOT / ".aitask-scripts" / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import trail_gather as tg  # noqa: E402
import trail_membership as tm  # noqa: E402

WRAPPER = REPO_ROOT / ".aitask-scripts" / "aitask_trail_gather.sh"
A, B = "art:trail-a", "art:trail-b"
LOCAL = "proj"


def _membership(by_task=None, *, partial="", ok=True, reason=""):
    return tm.Membership(ok, reason=reason, partial=partial, by_task=by_task or {})


def _lines(membership, *ids):
    return tg.membership_lines(membership, [(LOCAL, i) for i in ids], LOCAL)


class MembershipLinesTests(unittest.TestCase):

    def test_one_two_and_no_trails(self):
        m = _membership({
            "1": (tm.TrailRef(A, "Alpha", (1,)),),
            "2": (tm.TrailRef(A, "Alpha", (2, 3)), tm.TrailRef(B, "Beta")),
        })
        self.assertEqual(_lines(m, "1", "2", "3"), [
            "IN_TRAIL:proj#1|art:trail-a|1|Alpha",
            "IN_TRAIL:proj#2|art:trail-a|2,3|Alpha",
            "IN_TRAIL:proj#2|art:trail-b|-|Beta",
            "NO_TRAIL:proj#3",
            "MEMBERSHIP:in=2|none=1|unknown=0|scan=complete|-",
        ])

    def test_a_partial_scan_keeps_what_it_found_and_never_says_no_trail(self):
        m = _membership({"1": (tm.TrailRef(A, "Alpha", (1,)),)},
                        partial="art:trail-b did not load")
        lines = _lines(m, "1", "2")
        self.assertEqual(lines[0], "IN_TRAIL:proj#1|art:trail-a|1|Alpha")
        self.assertEqual(lines[1], "UNKNOWN:proj#2|art:trail-b did not load")
        self.assertEqual(lines[2], "MEMBERSHIP:in=1|none=0|unknown=1|scan=partial|"
                                   "art:trail-b did not load")
        self.assertFalse(any(ln.startswith("NO_TRAIL:") for ln in lines))

    def test_a_failed_scan_is_unknown_for_every_task(self):
        m = _membership(ok=False, reason="export exceeded 30s")
        self.assertEqual(_lines(m, "1", "2"), [
            "UNKNOWN:proj#1|export exceeded 30s",
            "UNKNOWN:proj#2|export exceeded 30s",
            "MEMBERSHIP:in=0|none=0|unknown=2|scan=failed|export exceeded 30s",
        ])

    def test_a_task_of_another_project_is_never_searched(self):
        # Even a complete scan that holds "5" locally says nothing about
        # other#5: this project's trails were scanned, by this project's name.
        m = _membership({"5": (tm.TrailRef(A, "Alpha"),)})
        lines = tg.membership_lines(m, [("other", "5"), (LOCAL, "5")], LOCAL)
        self.assertEqual(lines, [
            "UNKNOWN:other#5|cross_repo_not_searched",
            "IN_TRAIL:proj#5|art:trail-a|-|Alpha",
            "MEMBERSHIP:in=1|none=0|unknown=1|scan=complete|-",
        ])

    def test_uncovered_needs_every_ref_to_be_no_trail(self):
        """The consumer's rule, pinned on the protocol: with one foreign ref
        the answer for the set is not 'all NO_TRAIL'."""
        m = _membership()
        lines = tg.membership_lines(m, [(LOCAL, "1"), ("other", "2")], LOCAL)
        refs = [ln for ln in lines if not ln.startswith("MEMBERSHIP:")]
        self.assertFalse(all(ln.startswith("NO_TRAIL:") for ln in refs))
        self.assertTrue(all(ln.startswith("NO_TRAIL:") for ln in _lines(m, "1", "2")[:-1]))

    def test_trail_text_cannot_break_a_record(self):
        m = _membership({"1": (tm.TrailRef("art:trail|x", "Name\nwith|pipe"),)})
        line = _lines(m, "1")[0]
        self.assertNotIn("\n", line)
        # ref | handle | waves | name: the handle's '|' must not add a field
        # before the free-text name.
        self.assertEqual(line.split("|")[2], "-")

    def test_the_tui_shares_this_derivation(self):
        from sitrep_tui import sitrep_tui_trails as tt
        self.assertIs(tt.membership_from_export, tm.membership_from_export)
        self.assertIs(tt.scan_membership, tm.scan_membership)
        self.assertIs(tt.Membership, tm.Membership)
        self.assertIs(tt.TrailRef, tm.TrailRef)
        self.assertEqual((tt.IN, tt.NONE, tt.UNKNOWN), (tm.IN, tm.NONE, tm.UNKNOWN))


def _run(cwd, *args):
    return subprocess.run([str(WRAPPER), *args], cwd=str(cwd), capture_output=True,
                          text=True, env=os.environ.copy(), timeout=180)


class CliTests(unittest.TestCase):

    def test_a_bad_id_is_an_error_line_alone(self):
        proc = _run(REPO_ROOT, "membership", "--tasks", "12,nope")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "ERROR:bad_task:nope")

    def test_tasks_is_required(self):
        self.assertEqual(_run(REPO_ROOT, "membership").returncode, 2)


import test_trail_links as _tle  # noqa: E402


class EndToEndTests(unittest.TestCase):
    """The real wrapper over a real fixture repo with two trails stored by the
    real artifact CLI (the trail_links end-to-end helpers)."""

    NAME = "t2335mem"
    # Borrowed through __dict__ so staticmethods stay static.
    _E = _tle.EndToEndTests.__dict__
    setUp = _E["setUp"]
    _restore_env = _E["_restore_env"]
    _git = _E["_git"]
    _repo = _E["_repo"]
    _task = _E["_task"]
    _store_trail = _E["_store_trail"]
    X_PROJECT = _tle.EndToEndTests.X_PROJECT

    def test_two_trails_one_uncovered_task_and_a_foreign_ref(self):
        y = self._repo("y", self.NAME)
        for tid in ("5", "7"):
            self._task(y, tid)
        self._store_trail(y, "5", f"{self.NAME}#5",
                          [f"{self.NAME}#5", f"{self.NAME}#7"], "art:fixa-trail")
        # `_store_trail` commits the task tree first; give it a change to commit.
        self._task(y, "9")
        self._store_trail(y, "7", f"{self.NAME}#7",
                          [f"{self.NAME}#7", "other#3"], "art:fixb-trail")
        proc = _run(y, "membership", "--tasks", "5,t7,9,other#3,7")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = proc.stdout.strip().splitlines()
        n = self.NAME
        self.assertEqual(lines[0], f"IN_TRAIL:{n}#5|art:fixa-trail|1|Linked fixture trail")
        self.assertEqual(sorted(lines[1:3]), [
            f"IN_TRAIL:{n}#7|art:fixa-trail|1|Linked fixture trail",
            f"IN_TRAIL:{n}#7|art:fixb-trail|1|Linked fixture trail",
        ])
        self.assertEqual(lines[3], f"NO_TRAIL:{n}#9")
        # other#3 IS a member of fixb-trail, and is still not searched: a
        # foreign ref is never matched by name.
        self.assertEqual(lines[4], "UNKNOWN:other#3|cross_repo_not_searched")
        self.assertEqual(lines[5], "MEMBERSHIP:in=2|none=1|unknown=1|scan=complete|-")
        self.assertEqual(len(lines), 6)        # the repeated `7` printed once

        # The same tree through the TUI's entry point: one derivation.
        m = tm.scan_membership(str(y))
        self.assertEqual(m.lookup("9").state, tm.NONE)
        self.assertEqual(sorted(m.lookup("7").handles()),
                         ["art:fixa-trail", "art:fixb-trail"])


if __name__ == "__main__":
    unittest.main()
