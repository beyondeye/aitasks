"""The board's child delete and cascade archive honour a refused parent rewrite.

Both workers rewrite the parent's `children_to_implement` through
`aitask_update.sh --remove-child`, and both ignored its exit status. The
writer now refuses a parent it cannot preserve (here: a quoted key, which its
line parser cannot see and a rewrite would drop). Ignoring that refusal deleted
the child, committed, and reported success while the parent still listed the
deleted child.

Now the delete asks the writer first (`--validate-only`, which writes nothing)
and stops before any mutation; the cascade archive stops at the first refused
removal, before any child file is removed. Each case asserts the precondition
that the parent really is one the writer refuses, so it cannot pass vacuously.

The real `KanbanApp` worker bodies run through `__wrapped__` against a real git
repository (the fixture of tests/test_board_scoped_task_commit.py).

Run: python3 tests/test_board_parent_update_refusal.py -v
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import test_board_scoped_task_commit as base  # noqa: E402

PARENT, CHILD, CHILD_PLAN, FOLDED = (
    base.PARENT, base.CHILD, base.CHILD_PLAN, base.FOLDED)


class ParentRefusalBase(base.BoardCommitTestBase):

    def _quote_a_parent_key(self):
        """Give the parent a quoted key and commit it: YAML reads `contributor`,
        the writer's line parser does not, so the writer refuses to rewrite it."""
        p = self.data / PARENT
        text = p.read_text(encoding="utf-8")
        head, sep, rest = text.partition("\n")
        p.write_text(head + sep + '"contributor": someone\n' + rest, encoding="utf-8")
        self._git("commit", "-qm", "quoted key", "--", PARENT)
        r = subprocess.run(
            ["./.aitask-scripts/aitask_update.sh", "--batch", "9000",
             "--priority", "low", "--validate-only"],
            cwd=self.tree, capture_output=True, text=True)
        self.assertNotEqual(0, r.returncode,
                            "precondition: the writer must refuse this parent")
        self.assertIn("frontmatter keys", r.stderr)
        return p.read_bytes()

    def errors(self, app):
        return [t for t, sev in self.notifications(app) if sev == "error"]


class DeleteRefusalTests(ParentRefusalBase):

    def test_refused_parent_stops_the_delete_before_any_mutation(self):
        before = self._quote_a_parent_key()
        commits = self.commit_count()
        folded_before = (self.data / FOLDED).read_bytes()
        app = self._app()

        self.ab.KanbanApp._do_delete.__wrapped__(
            app, "t9000_1", [CHILD, CHILD_PLAN], ["9000_2"], "t9000",
            [PARENT, FOLDED])

        self.assertTrue((self.data / CHILD).exists(), "the child was deleted")
        self.assertTrue((self.data / CHILD_PLAN).exists(), "the plan was deleted")
        self.assertEqual(before, (self.data / PARENT).read_bytes(),
                         "the parent was rewritten")
        self.assertEqual(folded_before, (self.data / FOLDED).read_bytes(),
                         "the folded task was revived before the refusal")
        app._decref_doomed_attachments.assert_not_called()
        self.assertEqual(commits, self.commit_count(), "a commit was made")
        errs = self.errors(app)
        self.assertTrue(any("NOT deleted" in e for e in errs), errs)

    def test_control_a_canonical_parent_is_still_deleted_from(self):
        app = self._app()
        self.ab.KanbanApp._do_delete.__wrapped__(
            app, "t9000_1", [CHILD, CHILD_PLAN], ["9000_2"], "t9000",
            [PARENT, FOLDED])
        self.assertFalse((self.data / CHILD).exists())
        self.assertNotIn("t9000_1", (self.data / PARENT).read_text(encoding="utf-8"))
        self.assertEqual([], self.errors(app))


class ArchiveCascadeRefusalTests(ParentRefusalBase):

    def test_refused_parent_stops_the_cascade_before_any_child_removal(self):
        before = self._quote_a_parent_key()
        commits = self.commit_count()
        app = self._app()

        self.ab.KanbanApp._do_archive.__wrapped__(
            app, "t9000", ["t9000_1"], [CHILD, CHILD_PLAN])

        self.assertTrue((self.data / CHILD).exists(), "the child was removed")
        self.assertTrue((self.data / CHILD_PLAN).exists(), "the plan was removed")
        self.assertEqual(before, (self.data / PARENT).read_bytes(),
                         "the parent was rewritten")
        self.assertTrue((self.data / PARENT).exists(), "the parent was archived")
        self.assertEqual(commits, self.commit_count(), "a commit was made")
        errs = self.errors(app)
        self.assertTrue(any("Archive aborted" in e for e in errs), errs)

    EXT_PARENT = "aitasks/t9100_extparent.md"
    EXT_CHILD = "aitasks/t9100/t9100_1_extchild.md"

    def _fold_an_external_child(self):
        """t9000 folds t9100_1, a child of ANOTHER parent (t9100) whose
        committed children_to_implement lists it."""
        (self.data / "aitasks" / "t9100").mkdir()
        (self.data / self.EXT_PARENT).write_text(
            '---\npriority: medium\neffort: low\n'
            'depends: []\nissue_type: feature\nstatus: Ready\nlabels: []\n'
            'children_to_implement: [t9100_1]\ncreated_at: 2026-01-01 10:00\n'
            'updated_at: 2026-01-01 10:00\n---\n\nExternal parent.\n',
            encoding="utf-8")
        (self.data / self.EXT_CHILD).write_text(
            '---\npriority: medium\neffort: low\ndepends: []\n'
            'issue_type: feature\nstatus: Folded\nfolded_into: 9000\nlabels: []\n'
            'created_at: 2026-01-01 10:00\nupdated_at: 2026-01-01 10:00\n---\n\n'
            'Folded into t9000.\n', encoding="utf-8")
        p = self.data / PARENT
        head, sep, rest = p.read_text(encoding="utf-8").partition("\n")
        p.write_text(head + sep + "folded_tasks: [9100_1]\n" + rest, encoding="utf-8")
        self._git("add", "--", self.EXT_PARENT, self.EXT_CHILD, PARENT)
        self._git("commit", "-qm", "external folded child", "--",
                  self.EXT_PARENT, self.EXT_CHILD, PARENT)

    def _assert_cascade_refused_with_nothing_changed(self, expect_in_error):
        r = subprocess.run(
            ["./.aitask-scripts/aitask_archive.sh", "--validate-only",
             "--superseded", "t9000"],
            cwd=self.tree, capture_output=True, text=True)
        self.assertNotEqual(0, r.returncode,
                            "precondition: the archival must refuse this primary")
        self.assertIn(expect_in_error, r.stderr + r.stdout)

        primary = (self.data / PARENT).read_bytes()
        ext_path = self.data / self.EXT_PARENT
        ext = ext_path.read_bytes() if ext_path.exists() else None
        status = self._git("status", "--porcelain").stdout
        commits = self.commit_count()
        app = self._app()

        self.ab.KanbanApp._do_archive.__wrapped__(
            app, "t9000", ["t9000_1"], [CHILD, CHILD_PLAN])

        self.assertEqual(primary, (self.data / PARENT).read_bytes(),
                         "the primary was edited")
        self.assertEqual(ext, ext_path.read_bytes() if ext_path.exists() else None)
        self.assertTrue((self.data / CHILD).exists(), "the child was removed")
        self.assertTrue((self.data / CHILD_PLAN).exists(), "the plan was removed")
        self.assertTrue((self.data / self.EXT_CHILD).exists(),
                        "the folded child was removed")
        self.assertEqual(status, self._git("status", "--porcelain").stdout,
                         "the worktree or index changed")
        self.assertEqual(commits, self.commit_count(), "a commit was made")
        errs = self.errors(app)
        self.assertTrue(any("nothing was changed" in e for e in errs), errs)

    def test_archive_refusal_is_checked_before_the_cascade(self):
        """The primary folds a child of ANOTHER parent that still lists it, so
        the archival refuses (it never rewrites another task's file). The
        archive script would refuse after the cascade had already edited the
        primary and removed the child; the board asks the archival first
        (--validate-only), so nothing changes."""
        self._fold_an_external_child()
        self._assert_cascade_refused_with_nothing_changed("another task's file")

    def test_uncommitted_removal_in_the_external_parent_is_refused(self):
        """The external parent's reference was removed but not committed: the
        task-data checkout's HEAD still lists the child, so deleting it would
        leave HEAD listing a deleted child. Refused before the cascade."""
        self._fold_an_external_child()
        ext = self.data / self.EXT_PARENT
        ext.write_text(ext.read_text(encoding="utf-8").replace(
            "children_to_implement: [t9100_1]", "children_to_implement: []"),
            encoding="utf-8")
        self._assert_cascade_refused_with_nothing_changed(
            "its committed version lists it")

    def test_uncommitted_deletion_of_the_external_parent_is_refused(self):
        """The external parent file was deleted without a commit: the parent is
        found by task id in the task-data checkout's HEAD, which still lists
        the child. Refused before the cascade."""
        self._fold_an_external_child()
        (self.data / self.EXT_PARENT).unlink()
        self._assert_cascade_refused_with_nothing_changed(
            "its committed version lists it")

if __name__ == "__main__":
    unittest.main()
