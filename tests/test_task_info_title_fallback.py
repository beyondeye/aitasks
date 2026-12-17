"""The filename-derived title of a task with no ``# `` heading.

``TaskInfoCache._resolve`` used to split the stem once (``split("_", 1)``), so a
heading-less child ``t2554_1_comment_guidance`` was titled
``1 comment guidance``. The child number leaked into every ``TaskInfo.title``
consumer (minimonitor agent list, kill / detail / next-sibling dialogs), while
the sibling scan's own derivation (``split("_", 2)``) got it right. Both now
read the one helper, ``task_siblings.title_from_stem``, which strips the task's
own ``t<task_id>_`` prefix.

Drives the real cache over an on-disk task tree, for a readable file and for
the Unreadable sentinel (a file with no frontmatter), which derives its title
on a separate path.

Run: python3 tests/test_task_info_title_fallback.py
  or: bash tests/run_all_python_tests.sh
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR / "lib"))

import task_siblings  # noqa: E402
from monitor.monitor_core import TaskInfoCache  # noqa: E402

FRONT = "---\npriority: medium\neffort: low\nstatus: Ready\nissue_type: bug\n---\n"


class TitleFromStemTests(unittest.TestCase):
    def test_child_stem_drops_the_child_number(self) -> None:
        self.assertEqual(
            task_siblings.title_from_stem("t2554_1_comment_guidance", "2554_1"),
            "comment guidance")

    def test_parent_stem(self) -> None:
        self.assertEqual(task_siblings.title_from_stem("t42_fix_login", "42"),
                         "fix login")

    def test_parent_name_starting_with_digits_keeps_them(self) -> None:
        self.assertEqual(task_siblings.title_from_stem("t43_2_step_plan", "43"),
                         "2 step plan")

    def test_stem_without_the_prefix_is_unchanged(self) -> None:
        self.assertEqual(task_siblings.title_from_stem("t42", "42"), "t42")
        self.assertEqual(task_siblings.title_from_stem("notes_x", "42"),
                         "notes_x")


class CacheTitleFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "aitasks" / "t700").mkdir(parents=True)
        (self.root / "aiplans").mkdir()
        self.cache = TaskInfoCache(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, rel: str, text: str) -> None:
        (self.root / "aitasks" / rel).write_text(text, encoding="utf-8")

    def _title(self, task_id: str) -> str:
        info = self.cache.get_task_info(task_id)
        self.assertIsNotNone(info, f"t{task_id} not found")
        return info.title

    def test_heading_less_child(self) -> None:
        self._write("t700/t700_1_comment_guidance.md", FRONT + "\nno heading\n")
        self.assertEqual(self._title("700_1"), "comment guidance")

    def test_heading_less_parent(self) -> None:
        self._write("t42_fix_login.md", FRONT + "\nno heading\n")
        self.assertEqual(self._title("42"), "fix login")

    def test_heading_less_parent_with_leading_digits(self) -> None:
        self._write("t43_2_step_plan.md", FRONT + "\nno heading\n")
        self.assertEqual(self._title("43"), "2 step plan")

    def test_heading_wins_over_the_stem(self) -> None:
        self._write("t700/t700_2_stem_words.md", FRONT + "\n# Real Heading\n")
        self.assertEqual(self._title("700_2"), "Real Heading")

    def test_unreadable_child_drops_the_child_number(self) -> None:
        self._write("t700/t700_3_broken_task.md", "no frontmatter at all\n")
        info = self.cache.get_task_info("700_3")
        self.assertIsNotNone(info)
        self.assertTrue(info.unreadable)
        self.assertEqual(info.title, "broken task")


if __name__ == "__main__":
    unittest.main()
