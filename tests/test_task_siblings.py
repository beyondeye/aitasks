"""lib/task_siblings.py: the shared child scan and the picker-rule check (t2414).

The monitor's view of the same scan is pinned separately, byte for byte, by
tests/test_monitor_sibling_characterization.py. This file covers what sitrep
needs on top: which files the scan could not use, and eligibility under the
picker's dependency rules (every ``depends:`` entry plus cross-repo ``xdeps``),
with a probe budget that turns an unfinished check into ``unchecked``.

Run: python3 tests/test_task_siblings.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".aitask-scripts" / "lib"))

import task_siblings as ts  # noqa: E402

IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


def _task(path: Path, status: str, extra: str = "", title: str = "T") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nstatus: {status}\n{extra}---\n\n# {title}\n", encoding="utf-8")


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tasks = Path(self._tmp.name) / "aitasks"
        self.kids = self.tasks / "t5"
        self.kids.mkdir(parents=True)

    def tearDown(self) -> None:
        for p in self.kids.glob("*"):
            os.chmod(p, 0o644)
        os.chmod(self.kids, 0o755)
        self._tmp.cleanup()


class ScanTests(Base):
    def test_numeric_order_titles_and_complete(self) -> None:
        _task(self.kids / "t5_10_ten.md", "Ready", title="Ten")
        _task(self.kids / "t5_9_nine.md", "Ready", title="Nine")
        (self.kids / "t5_2_stem_only.md").write_text("---\nstatus: Ready\n---\nno heading\n")
        (self.kids / "notes.txt").write_text("ignored")
        s = ts.scan_children(self.tasks, "5")
        self.assertTrue(s.complete)
        self.assertEqual(s.skipped, ())
        self.assertEqual([(r.task_id, r.title) for r in s.rows],
                         [("5_2", "stem only"), ("5_9", "Nine"), ("5_10", "Ten")])

    def test_absent_directory_is_complete_and_empty(self) -> None:
        s = ts.scan_children(self.tasks, "77")
        self.assertEqual((s.rows, s.skipped, s.complete), ((), (), True))

    def test_unparseable_file_is_skipped(self) -> None:
        _task(self.kids / "t5_1_a.md", "Ready")
        (self.kids / "t5_2_b.md").write_text("# no frontmatter\n")
        (self.kids / "t5_3_c.md").write_text("---\nstatus: [unclosed\n---\n# C\n")
        s = ts.scan_children(self.tasks, "5")
        self.assertFalse(s.complete)
        self.assertEqual([r.task_id for r in s.rows], ["5_1"])
        self.assertEqual([(os.path.basename(p), why) for p, why in s.skipped],
                         [("t5_2_b.md", "unparseable"), ("t5_3_c.md", "unparseable")])
        self.assertEqual([r.task_id for r in ts.ready_siblings(self.tasks, "5")], ["5_1"])

    def test_undecodable_file_is_skipped(self) -> None:
        _task(self.kids / "t5_1_a.md", "Ready")
        (self.kids / "t5_2_b.md").write_bytes(b"---\nstatus: Ready\n---\n# \xff\xfe\n")
        s = ts.scan_children(self.tasks, "5")
        self.assertFalse(s.complete)
        self.assertEqual([(os.path.basename(p), why) for p, why in s.skipped],
                         [("t5_2_b.md", "undecodable")])
        # The monitor reads the same tolerant scan (t2426): left out, no raise.
        self.assertEqual([r.task_id for r in ts.ready_siblings(self.tasks, "5")], ["5_1"])
        self.assertEqual([r.task_id for r in ts.ready_siblings(self.tasks, "5_2")], ["5_1"])

    @unittest.skipIf(IS_ROOT, "root reads mode-000 files")
    def test_unreadable_file_is_skipped(self) -> None:
        _task(self.kids / "t5_1_a.md", "Ready")
        _task(self.kids / "t5_2_b.md", "Ready")
        os.chmod(self.kids / "t5_2_b.md", 0)
        s = ts.scan_children(self.tasks, "5")
        self.assertFalse(s.complete)
        self.assertEqual([(os.path.basename(p), why) for p, why in s.skipped],
                         [("t5_2_b.md", "unreadable")])

    @unittest.skipIf(IS_ROOT, "root lists mode-000 directories")
    def test_unlistable_directory_is_incomplete(self) -> None:
        _task(self.kids / "t5_1_a.md", "Ready")
        os.chmod(self.kids, 0)
        s = ts.scan_children(self.tasks, "5")
        self.assertFalse(s.complete)
        self.assertEqual(s.rows, ())
        self.assertTrue(s.skipped[0][1].startswith("unlistable:"))

    def test_ready_siblings_excludes_the_caller(self) -> None:
        _task(self.kids / "t5_1_a.md", "Ready")
        _task(self.kids / "t5_2_b.md", "Ready")
        _task(self.kids / "t5_3_c.md", "Implementing")
        self.assertEqual([r.task_id for r in ts.ready_siblings(self.tasks, "5_1")], ["5_2"])
        self.assertEqual([r.task_id for r in ts.ready_siblings(self.tasks, "5")], ["5_1", "5_2"])


class EligibilityTests(Base):
    def setUp(self) -> None:
        super().setUp()
        _task(self.tasks / "t9_other.md", "Ready")
        _task(self.tasks / "archived" / "t8_done.md", "Done")
        _task(self.kids / "t5_1_sib.md", "Implementing")

    def _check(self, extra: str, probe=None, budget=None):
        _task(self.kids / "t5_4_x.md", "Ready", extra)
        row = [r for r in ts.scan_children(self.tasks, "5").rows if r.task_id == "5_4"][0]
        resolver = ts.make_resolver(self.tasks)
        return (ts.eligibility(resolver, row, probe=probe, budget=budget),
                ts.blocking_siblings(resolver, "5", row))

    def test_non_sibling_dependency_blocks_where_the_hint_does_not(self) -> None:
        (verdict, details), hint = self._check("depends: [t9]\n")
        self.assertEqual((verdict, details), (ts.BLOCKED, ["t9"]))
        self.assertEqual(hint, [], "the monitor's hint stays sibling-only")

    def test_sibling_dependency_blocks_both(self) -> None:
        (verdict, _), hint = self._check("depends: [t5_1]\n")
        self.assertEqual(verdict, ts.BLOCKED)
        self.assertEqual(hint, ["5_1"])

    def test_finished_dependency_passes(self) -> None:
        self.assertEqual(self._check("depends: [t8]\n")[0], (ts.ELIGIBLE, []))

    def test_unresolvable_and_malformed_are_unverified(self) -> None:
        self.assertEqual(self._check("depends: [t404]\n")[0][0], ts.UNVERIFIED)
        self.assertEqual(self._check("depends: foo bar\n")[0][0], ts.UNVERIFIED)

    def test_blocked_wins_over_unverified(self) -> None:
        verdict, details = self._check("depends: [t404, t9]\n")[0]
        self.assertEqual(verdict, ts.BLOCKED)
        self.assertEqual(details[0], "t9")

    def test_xdeps(self) -> None:
        answers = {"1": "Done", "2": "Implementing", "3": "", "4": "NOT_FOUND"}
        probe = lambda repo, i, timeout: answers[i]  # noqa: E731
        for ids, want in ((["1"], ts.ELIGIBLE), (["1", "2"], ts.BLOCKED),
                          (["3"], ts.UNVERIFIED), (["4"], ts.UNVERIFIED)):
            with self.subTest(ids=ids):
                got = self._check(f"xdeprepo: other\nxdeps: [{', '.join(ids)}]\n", probe)[0][0]
                self.assertEqual(got, want)

    def test_unfinished_probe_is_unchecked_never_unverified(self) -> None:
        verdict, details = self._check("xdeprepo: other\nxdeps: [1]\n",
                                       lambda r, i, t: None)[0]
        self.assertEqual((verdict, details), (ts.UNCHECKED, ["other#1 (unchecked)"]))

    def test_exhausted_budget_skips_the_probe(self) -> None:
        calls = []
        budget = ts.ProbeBudget(0)
        verdict, _ = self._check("xdeprepo: other\nxdeps: [1]\n",
                                 lambda r, i, t: calls.append(i) or "Done", budget)[0]
        self.assertEqual((verdict, calls), (ts.UNCHECKED, []))


class ProbeBudgetTests(unittest.TestCase):
    def test_deadline_timeout_cap_and_cache(self) -> None:
        clock = FakeClock()
        budget = ts.ProbeBudget(5.0, clock)
        seen = []

        def probe(repo, task_id, timeout):
            seen.append((task_id, timeout))
            clock.now += 2.0
            return "Done"

        self.assertEqual(budget.probe("r", "1", probe), "Done")
        self.assertEqual(budget.probe("r", "1", probe), "Done")     # cached
        self.assertEqual(budget.probe("r", "2", probe), "Done")
        self.assertEqual(budget.probe("r", "3", probe), "Done")     # 1 s left
        self.assertIsNone(budget.probe("r", "4", probe))            # spent
        self.assertEqual(seen, [("1", ts.PROBE_CAP_SECONDS), ("2", ts.PROBE_CAP_SECONDS),
                                ("3", 1.0)])

    def test_unfinished_answer_is_not_cached(self) -> None:
        budget = ts.ProbeBudget(5.0, FakeClock())
        answers = iter([None, "Done"])
        self.assertIsNone(budget.probe("r", "1", lambda *a: next(answers)))
        self.assertEqual(budget.probe("r", "1", lambda *a: next(answers)), "Done")


if __name__ == "__main__":
    unittest.main()
