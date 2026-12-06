"""Characterization pin for the monitor's sibling scan (t2414 pre-phase).

t2414 moves the child-directory scan behind ``TaskInfoCache.find_next_sibling``
and ``find_ready_siblings`` into the shared ``lib/task_siblings.py`` so sitrep
can reuse it. Those two methods feed the monitor / minimonitor sibling picker
and the applink ``pick_next_sibling`` payload, so the extraction must not move a
single value. This file pins their **exact** return values on a fixture built
to hit every edge the old inline code handled:

* numeric (not lexical) ordering — ``t5_9`` before ``t5_10``;
* the ``# Heading`` title vs. the stem fallback;
* exclusion of the calling child, and no exclusion for a parent id;
* non-Ready siblings filtered out;
* a file with no frontmatter skipped;
* an unreadable (mode 000) Ready file skipped — as root it is readable, so
  the root run expects it in the rows (see ``_ready``);
* a sibling blocker hint that ignores the archived (Done) sibling and keeps the
  unfinished one;
* ``followup_kind`` carried through;
* undecodable / unparseable child files skipped, a malformed dependency kept
  as a blocker hint, and a corrupt current task reported as Unreadable rather
  than missing (t2426 — the old code raised).

The literals were captured against the unmodified code and must stay green
through the extraction.

Run: python3 tests/test_monitor_sibling_characterization.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from monitor.monitor_core import (  # noqa: E402
    UNREADABLE_TASK_STATUS,
    TaskInfoCache,
    closes_current_pane,
    is_task_completed,
)

IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


def _write(path: Path, front: list[str] | None, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = ""
    if front is not None:
        text = "---\n" + "\n".join(front) + "\n---\n"
    path.write_text(text + body, encoding="utf-8")


def _front(status: str, *extra: str) -> list[str]:
    return ["priority: medium", "effort: low", "issue_type: feature",
            f"status: {status}", *extra]


def build_fixture(root: Path) -> None:
    kids = root / "aitasks" / "t5"
    _write(kids / "t5_1_first_child.md", _front("Ready"),
           "\n# First child heading\n\nbody\n")
    _write(kids / "t5_2_stem_title_here.md", _front("Ready"), "\nno heading\n")
    _write(kids / "t5_3_in_progress.md", _front("Implementing"),
           "\n# Three\n")
    _write(kids / "t5_4_no_frontmatter.md", None, "# Four\n\nstatus: Ready\n")
    _write(kids / "t5_6_unreadable.md", _front("Ready"), "\n# Six\n")
    _write(kids / "t5_7_depends_mixed.md",
           _front("Ready", "depends: [t5_3, 5_8, 9]",
                  "followup_kind: risk_mitigation"),
           "\n# Seven\n")
    _write(kids / "t5_9_nine.md", _front("Ready"), "\n# Nine\n")
    _write(kids / "t5_10_ten.md", _front("Ready"), "\n# Ten\n")
    _write(root / "aitasks" / "archived" / "t5" / "t5_8_archived_done.md",
           _front("Done"), "\n# Eight\n")
    _write(root / "aitasks" / "t9_other_parent.md", _front("Ready"),
           "\n# Nine parent\n")
    os.chmod(kids / "t5_6_unreadable.md", 0)


class MonitorSiblingCharacterization(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "aitasks").mkdir()
        (self.root / "aiplans").mkdir()
        build_fixture(self.root)
        self.cache = TaskInfoCache(self.root)

    def tearDown(self) -> None:
        os.chmod(self.root / "aitasks" / "t5" / "t5_6_unreadable.md", 0o644)
        self._tmp.cleanup()

    # The unreadable t5_6 is skipped for a normal user. As root it is readable
    # and Ready, so it shows up between t5_2 and t5_7.
    def _ready(self, rows: list) -> list:
        if IS_ROOT:
            return rows
        return [r for r in rows if r[0] != "5_6"]

    def test_find_next_sibling_from_child(self) -> None:
        self.assertEqual(self.cache.find_next_sibling("5_1"),
                         ("5_2", "stem title here", ""))

    def test_find_next_sibling_from_parent(self) -> None:
        self.assertEqual(self.cache.find_next_sibling("5"),
                         ("5_1", "First child heading", ""))

    def test_find_next_sibling_absent_parent_dir(self) -> None:
        self.assertIsNone(self.cache.find_next_sibling("77_1"))
        self.assertEqual(self.cache.find_ready_siblings("77_1"), [])

    def test_the_calling_child_is_never_opened(self) -> None:
        # Both lookups exclude the calling child before reading it, so a file
        # it could not decode never reaches read_text (t2426: find_ready_siblings
        # used to read first and raise here).
        kids = self.root / "aitasks" / "t7"
        kids.mkdir()
        (kids / "t7_1_caller.md").write_bytes(b"---\nstatus: Ready\n---\n# \xff\xfe\n")
        _write(kids / "t7_2_next.md", _front("Ready"), "\n# Next\n")
        self.assertEqual(self.cache.find_next_sibling("7_1"), ("7_2", "Next", ""))
        self.assertEqual(self.cache.find_ready_siblings("7_1"),
                         [("7_2", "Next", [], "")])

    def test_bad_sibling_files_are_skipped(self) -> None:
        # One undecodable and one malformed-YAML Ready sibling: both are left
        # out, and a good sibling that depends on them keeps them as blockers
        # (a malformed dependency is unresolved, never a ParserError).
        kids = self.root / "aitasks" / "t7"
        _write(kids / "t7_1_caller.md", _front("Implementing"), "\n# One\n")
        (kids / "t7_2_bin.md").write_bytes(b"---\nstatus: Ready\n---\n# \xff\xfe\n")
        (kids / "t7_3_yaml.md").write_text("---\nstatus: [unclosed\n---\n# Three\n",
                                          encoding="utf-8")
        _write(kids / "t7_4_four.md", _front("Ready"), "\n# Four\n")
        _write(kids / "t7_5_five.md", _front("Ready", "depends: [t7_3, t7_2]"),
               "\n# Five\n")
        self.assertEqual(self.cache.find_next_sibling("7_1"), ("7_4", "Four", ""))
        self.assertEqual(self.cache.find_ready_siblings("7_1"), [
            ("7_4", "Four", [], ""),
            ("7_5", "Five", ["7_3", "7_2"], ""),
        ])
        self.assertEqual([r[0] for r in self.cache.find_ready_siblings("7")],
                         ["7_4", "7_5"])

    def test_corrupt_current_task_is_unreadable_not_missing(self) -> None:
        kids = self.root / "aitasks" / "t7"
        kids.mkdir()
        good = "---\nstatus: Ready\n---\n# Caller\n"
        shapes = {
            "undecodable": b"---\nstatus: Ready\n---\n# \xff\xfe\n",
            "malformed": b"---\nstatus: [unclosed\n---\n# Caller\n",
            "truncated": b"---\nstatus: Ready\n",
            "no_frontmatter": b"# Caller\n\nstatus: Ready\n",
            "list_block": b"---\n- a\n- b\n---\n# Caller\n",
        }
        path = kids / "t7_1_caller.md"
        for name, data in shapes.items():
            with self.subTest(shape=name):
                path.write_bytes(data)
                info = self.cache.get_task_info("7_1")
                self.assertIsNotNone(info)
                self.assertEqual(info.status, UNREADABLE_TASK_STATUS)
                self.assertTrue(info.unreadable)
                self.assertTrue(info.depends_malformed)
                self.assertFalse(is_task_completed(info))
                self.assertFalse(closes_current_pane("7_1", info.status))
                path.write_text(good, encoding="utf-8")
                self.assertEqual(self.cache.get_task_info("7_1").status, "Ready")
        self.assertIsNone(self.cache.get_task_info("7_9"))      # absent: still None

    @unittest.skipIf(IS_ROOT, "root reads mode-000 files")
    def test_unreadable_recovers_without_a_rewrite(self) -> None:
        kids = self.root / "aitasks" / "t7"
        _write(kids / "t7_1_caller.md", _front("Ready"), "\n# Caller\n")
        path = kids / "t7_1_caller.md"
        os.chmod(path, 0)
        try:
            before = os.stat(path)
            self.assertEqual(self.cache.get_task_info("7_1").status,
                             UNREADABLE_TASK_STATUS)
        finally:
            os.chmod(path, 0o644)
        after = os.stat(path)
        self.assertEqual((before.st_mtime_ns, before.st_size),
                         (after.st_mtime_ns, after.st_size))
        self.assertEqual(self.cache.get_task_info("7_1").status, "Ready")

    def test_closes_current_pane_table(self) -> None:
        for task_id, expected in (("7_1", (False, True, True, False)),
                                  ("7", (True, True, True, False))):
            got = tuple(closes_current_pane(task_id, s)
                        for s in ("Ready", "Done", None, UNREADABLE_TASK_STATUS))
            self.assertEqual(got, expected, task_id)

    def test_find_ready_siblings_from_child(self) -> None:
        self.assertEqual(self.cache.find_ready_siblings("5_1"), self._ready([
            ("5_2", "stem title here", [], ""),
            ("5_6", "Six", [], ""),
            ("5_7", "Seven", ["5_3"], "risk_mitigation"),
            ("5_9", "Nine", [], ""),
            ("5_10", "Ten", [], ""),
        ]))

    def test_find_ready_siblings_from_parent(self) -> None:
        self.assertEqual(self.cache.find_ready_siblings("5"), self._ready([
            ("5_1", "First child heading", [], ""),
            ("5_2", "stem title here", [], ""),
            ("5_6", "Six", [], ""),
            ("5_7", "Seven", ["5_3"], "risk_mitigation"),
            ("5_9", "Nine", [], ""),
            ("5_10", "Ten", [], ""),
        ]))


if __name__ == "__main__":
    unittest.main()
