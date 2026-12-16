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


class HumanTableTests(unittest.TestCase):
    """`membership --format human` (t2540): the same answers as the line
    protocol, as a table for people, with each trail's CURRENT title."""

    @staticmethod
    def _table(membership, *ids, refs=None):
        return tg.membership_table(
            membership, refs or [(LOCAL, i) for i in ids], LOCAL)

    def test_in_none_unknown_and_foreign(self):
        m = _membership({"1": (tm.TrailRef(A, "Alpha", (1, 2), "Alpha now"),)})
        rows = self._table(m, refs=[(LOCAL, "1"), (LOCAL, "2"), ("other", "3")])
        self.assertEqual(rows[0].split(), ["TASK", "TRAIL", "WAVE", "TITLE"])
        self.assertEqual(rows[1].split(), ["t1", A, "1,2", "Alpha", "now"])
        self.assertEqual(rows[2].split(), ["t2", "(no", "trail)"])
        self.assertTrue(rows[3].startswith("other#3"), rows[3])
        self.assertIn("unknown: another project's trails are not searched",
                      rows[3])
        self.assertEqual(len(rows), 4)          # complete scan: no note

    def test_title_differs_from_name(self):
        """The table shows the document title; IN_TRAIL: keeps the label."""
        ref = tm.TrailRef(A, "Old label (topic t1)", (3,), "Current title")
        m = _membership({"1": (ref,)})
        self.assertIn("Current title", self._table(m, "1")[1])
        self.assertNotIn("Old label", self._table(m, "1")[1])
        self.assertEqual(_lines(m, "1")[0],
                         "IN_TRAIL:proj#1|art:trail-a|3|Old label (topic t1)")

    def test_an_empty_title_falls_back_to_the_name(self):
        m = _membership({"1": (tm.TrailRef(A, "Alpha", (1,)),)})
        self.assertTrue(self._table(m, "1")[1].endswith("Alpha"))
        self.assertEqual(tm.TrailRef(A, "Alpha").current_title(), "Alpha")

    def test_partial_scan_adds_a_note_and_never_says_no_trail(self):
        m = _membership({"1": (tm.TrailRef(A, "Alpha", (1,)),)},
                        partial="art:trail-b did not load")
        rows = self._table(m, "1", "2")
        self.assertIn("unknown: art:trail-b did not load", rows[2])
        self.assertNotIn("(no trail)", "\n".join(rows))
        self.assertTrue(rows[-1].startswith("(partial scan: art:trail-b did not load"))

    def test_failed_scan_says_unknown_not_empty(self):
        rows = self._table(_membership(ok=False, reason="export exceeded 30s"), "1")
        self.assertIn("unknown: export exceeded 30s", rows[1])
        self.assertIn("membership is unknown, not empty", rows[-1])

    def test_trail_text_stays_on_one_line(self):
        m = _membership({"1": (tm.TrailRef(A, "n", (1,), "Bad\ntitle\x1b[31m"),)})
        rows = self._table(m, "1")
        self.assertEqual(len(rows), 2)
        self.assertNotIn("\x1b", rows[1])

    def test_the_export_title_reaches_the_ref(self):
        data = {"local_project": "proj", "trails": [{
            "handle": A, "name": "Label", "title": "Doc title",
            "members": ["proj#1"], "waves": {"proj#1": [2]}}]}
        ref = tm.membership_from_export(data, []).lookup("1").trails[0]
        self.assertEqual((ref.name, ref.title, ref.waves),
                         ("Label", "Doc title", (2,)))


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

    def test_no_project_name_is_an_infrastructure_failure(self):
        """The help's contract: no project.name is exit 3 with nothing on
        stdout and the reason on stderr -- never a scan of UNKNOWN lines."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            meta = Path(tmp) / "aitasks" / "metadata"
            meta.mkdir(parents=True)
            (meta / "project_config.yaml").write_text("project: {}\n", encoding="utf-8")
            env = dict(os.environ, TASK_DIR=str(Path(tmp) / "aitasks"))
            proc = subprocess.run([str(WRAPPER), "membership", "--tasks", "1"],
                                  cwd=tmp, capture_output=True, text=True,
                                  env=env, timeout=60)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertIn("project.name", proc.stderr)
        self.assertIn("`member-of`\nchecks it before anything else", tg.READER_PROTOCOL)

    def test_next_and_drift_resolve_the_handle_before_the_config(self):
        """...whereas `next` / `drift` fetch the trail first: an unresolvable
        handle still answers ERROR:artifact_unresolved with exit 0."""
        import tempfile
        cmd = REPO_ROOT / ".aitask-scripts" / "aitask_trail.sh"
        with tempfile.TemporaryDirectory() as tmp:
            meta = Path(tmp) / "aitasks" / "metadata"
            meta.mkdir(parents=True)
            (meta / "project_config.yaml").write_text("project: {}\n", encoding="utf-8")
            env = dict(os.environ, TASK_DIR=str(Path(tmp) / "aitasks"),
                       XDG_CACHE_HOME=str(Path(tmp) / "cache"))
            for verb in ("next", "drift"):
                proc = subprocess.run([str(cmd), verb, "trail-invalid-123456789"],
                                      cwd=REPO_ROOT, capture_output=True, text=True,
                                      env=env, timeout=60)
                self.assertEqual(proc.returncode, 0, (verb, proc.stderr))
                self.assertTrue(proc.stdout.startswith("ERROR:artifact_unresolved:"),
                                (verb, proc.stdout))

    def test_format_is_lines_or_human(self):
        self.assertEqual(
            _run(REPO_ROOT, "membership", "--tasks", "1", "--format", "xml").returncode, 2)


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
