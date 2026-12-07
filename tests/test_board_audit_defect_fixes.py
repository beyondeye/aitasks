"""Regression tests for the board defects the t2258_15 docs audit found (t2439).

Each class pins one defect against the real board code:

1. The command palette's **Sync with Remote** always syncs. It used to run the
   `s` key's action, which on a focused In-Flight card records a human-gate
   sign-off instead (the palette dismisses before running the command, so focus
   is back on the card).
2. The multi-entry **Verifies** picker removes a not-found entry from
   `verifies`, not from `depends`; a read-only (archived) detail never removes;
   and a removal waits while Task Detail has unsaved form edits (it writes
   immediately and reloads the screen, which would drop them).
3. The modified-task scan lists a new task file inside a directory git does not
   track yet, so a parent's first uncommitted child is marked and `c` commits it.
4. The user-facing group-move refusal carries no internal task id, and the
   reference page quotes it verbatim.

Run: python3 -m pytest tests/test_board_audit_defect_fixes.py -v
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tests" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import board_fixture as bf  # noqa: E402

BOARD_SRC = REPO_ROOT / ".aitask-scripts" / "board" / "aitask_board.py"
REFERENCE_DOC = (REPO_ROOT / "website" / "content" / "docs" / "tuis" / "board"
                 / "reference.md")


async def _settle(pilot, times=4):
    for _ in range(times):
        await pilot.pause()
    await pilot.wait_for_scheduled_animations()
    await pilot.pause()


# --------------------------------------------------------------------------
# 1. Palette sync
# --------------------------------------------------------------------------

class PaletteSyncTests(bf.FixtureBoardTestBase, unittest.TestCase):
    """Unit-level: the actions are called on a stub `self`, so what each one
    does is observed directly (sync started, gate recorded, screen pushed)."""

    def _stub(self, *, modal: bool):
        calls = {"gate": [], "push": [], "sync": []}
        card = object.__new__(self.ab.InFlightTaskCard)
        stub = SimpleNamespace(
            base_filter="inflight",
            _modal_is_active=lambda: modal,
            _focused_card=lambda: card,
            _record_focused_human_gate=lambda status: calls["gate"].append(status),
            push_screen=lambda screen, *a, **k: calls["push"].append(screen),
            _run_sync=lambda **kw: calls["sync"].append(kw),
        )
        # The key action delegates to the sync-only action; bind it on the stub
        # so the delegation runs the real code. Absent before the fix.
        if hasattr(self.ab.KanbanApp, "action_sync_with_remote"):
            stub.action_sync_with_remote = (
                lambda: self.ab.KanbanApp.action_sync_with_remote(stub))
        return stub, calls

    def _palette_action(self):
        attrs = [attr for display, attr, _ in
                 self.ab.KanbanCommandProvider._COMMANDS
                 if display == "Sync with Remote"]
        self.assertEqual(len(attrs), 1, "exactly one palette Sync entry")
        return getattr(self.ab.KanbanApp, attrs[0])

    def test_palette_sync_on_inflight_card_syncs_and_signs_nothing(self):
        stub, calls = self._stub(modal=False)
        self._palette_action()(stub)
        self.assertEqual(calls["gate"], [],
                         "the palette's Sync with Remote must never sign off a gate")
        self.assertEqual(len(calls["sync"]), 1, "the palette entry must sync")
        self.assertEqual(len(calls["push"]), 1, "the loading overlay is shown")

    def test_s_key_on_inflight_card_still_signs_off(self):
        """Control: the `s` key keeps its In-Flight sign-off."""
        stub, calls = self._stub(modal=False)
        self.ab.KanbanApp.action_sync_remote(stub)
        self.assertEqual(calls["gate"], ["pass"])
        self.assertEqual(calls["sync"], [])

    def test_modal_active_rejects_both_before_looking_at_the_card(self):
        for name, action in (("s key", self.ab.KanbanApp.action_sync_remote),
                             ("palette", self._palette_action())):
            with self.subTest(name):
                stub, calls = self._stub(modal=True)
                action(stub)
                self.assertEqual(calls, {"gate": [], "push": [], "sync": []})


# --------------------------------------------------------------------------
# 2. Depends / Verifies removal
# --------------------------------------------------------------------------

OWNER = "t9004_delta.md"           # Ready parent in DEFAULT_TOPOLOGY
REAL_ID = 9001                     # an existing task
ARCHIVED_NAME = "t9991_archivedowner.md"


class _DetailBase(bf.FixtureBoardTestBase, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        bd = sys.modules["board_detail_screen"]
        cls.bd = bd
        cls.TaskDetailScreen = cls.ab.TaskDetailScreen

    def _run(self, coro):
        return asyncio.run(coro)

    def _owner_path(self) -> Path:
        return self.tasks_dir / OWNER

    def _set_owner_meta(self, **meta):
        """Rewrite the owner's frontmatter; restore the original bytes after."""
        path = self._owner_path()
        original = path.read_bytes()
        self.addCleanup(path.write_bytes, original)
        task = self.ab.Task(Path("aitasks") / OWNER)
        self.assertTrue(task.load())
        task.metadata.update(meta)
        task.save()

    def _owner_meta(self) -> dict:
        task = self.ab.Task(Path("aitasks") / OWNER)
        self.assertTrue(task.load())
        return task.metadata

    def _owner_task(self, app):
        return next(t for t in app.manager.task_datas.values()
                    if t.filename == OWNER)


class VerifiesRemovalTests(_DetailBase):

    async def _open_missing_verifies_prompt(self, app, pilot):
        """Open the owner's detail, its Verifies picker, and press Enter on the
        not-found entry. Returns (detail, picker title, confirm prompt text)."""
        app.open_task_detail(self._owner_task(app))
        await _settle(pilot)
        detail = app.screen
        self.assertIsInstance(detail, self.TaskDetailScreen)
        detail.query_one(self.bd.VerifiesField)._open_verify()
        await _settle(pilot)
        picker = app.screen
        self.assertIsInstance(picker, self.bd.DependencyPickerScreen)
        title = str(picker.query_one("#dep_picker_title").render())
        missing = next(it for it in picker.query(self.bd.DepPickerItem)
                       if it.dep_task is None)
        missing.focus()
        await pilot.press("enter")
        await _settle(pilot)
        self.assertIsInstance(app.screen, self.bd.RemoveDepConfirmScreen)
        prompt = str(app.screen.query_one("#dep_picker_title").render())
        return detail, title, prompt

    def test_multi_entry_picker_removes_from_verifies_not_depends(self):
        self._set_owner_meta(verifies=[REAL_ID, 99999], depends=[99999])
        seen = {}

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await _settle(pilot)
                detail, seen["title"], seen["prompt"] = (
                    await self._open_missing_verifies_prompt(app, pilot))
                await pilot.click("#btn_remove_dep")
                await _settle(pilot, times=8)
                # The real reload ran: a fresh detail of the owner is on top.
                seen["fresh_detail"] = (
                    isinstance(app.screen, self.TaskDetailScreen)
                    and app.screen is not detail
                    and app.screen.task_data.filename == OWNER)

        self._run(go())
        # The persisted fields first: this is the defect (the wrong field written).
        meta = self._owner_meta()
        self.assertEqual([int(v) for v in meta.get("verifies", [])], [REAL_ID])
        self.assertEqual([int(d) for d in meta.get("depends", [])], [99999],
                         "removing a Verifies entry must not touch depends")
        self.assertTrue(seen["fresh_detail"])
        # Then the wording, which must name the relationship being edited.
        self.assertIn("verified", seen["title"].lower())
        self.assertIn("Verifies", seen["prompt"])
        self.assertNotIn("dependency", seen["prompt"].lower())

    def _confirm_after_writing(self, path: Path, text: str, *, chmod=None):
        """Open the removal prompt for the missing t99999, then write `path`
        (optionally chmod it) and confirm. Returns the persisted verifies, the
        notifications, and whether a reopened Verifies picker resolves t99999."""
        self._set_owner_meta(verifies=[REAL_ID, 99999], depends=[])
        seen = {}

        def _cleanup():
            if path.exists():
                path.chmod(0o644)
                path.unlink()
        self.addCleanup(_cleanup)

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await _settle(pilot)
                await self._open_missing_verifies_prompt(app, pilot)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                if chmod is not None:
                    path.chmod(chmod)
                app.notify = MagicMock()
                await pilot.click("#btn_remove_dep")
                await _settle(pilot, times=8)
                seen["notes"] = [c.args[0] for c in app.notify.call_args_list]
                # The reloaded detail is on top; reopen its Verifies picker.
                self.assertIsInstance(app.screen, self.TaskDetailScreen)
                fields = list(app.screen.query(self.bd.VerifiesField))
                seen["reopened_found"] = None
                if fields and len(fields[0].verifies) > 1:
                    fields[0]._open_verify()
                    await _settle(pilot)
                    item = next(it for it in app.screen.query(self.bd.DepPickerItem)
                                if str(it.dep_num).lstrip("t") == "99999")
                    seen["reopened_found"] = item.dep_task is not None

        self._run(go())
        seen["verifies"] = sorted(int(v) for v in
                                  self._owner_meta().get("verifies", []))
        return seen

    def _task_text(self):
        return bf.FixtureTask(task_id="99999", slug="restored").text()

    def test_task_restored_while_prompt_open_is_kept_and_navigable(self):
        seen = self._confirm_after_writing(
            self.tasks_dir / "t99999_restored.md", self._task_text())
        self.assertEqual(seen["verifies"], [REAL_ID, 99999])
        self.assertTrue(any("kept in Verifies" in n for n in seen["notes"]),
                        seen["notes"])
        self.assertTrue(seen["reopened_found"],
                        "the restored task must resolve when the picker reopens")

    def test_task_archived_while_prompt_open_is_kept_and_navigable(self):
        """The archived lookup caches its miss from building the picker."""
        seen = self._confirm_after_writing(
            self.tasks_dir / "archived" / "t99999_restored.md", self._task_text())
        self.assertEqual(seen["verifies"], [REAL_ID, 99999])
        self.assertTrue(seen["reopened_found"])

    def test_layout_only_stub_does_not_keep_the_link(self):
        """A file holding only board layout keys is not a task (phantom stub)."""
        seen = self._confirm_after_writing(
            self.tasks_dir / "t99999_stub.md",
            "---\nboardcol: c0\nboardidx: 10\n---\n")
        self.assertEqual(seen["verifies"], [REAL_ID])

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0,
                     "root reads a mode-000 file")
    def test_unreadable_archive_keeps_the_link(self):
        seen = self._confirm_after_writing(
            self.tasks_dir / "archived" / "t99999_restored.md", self._task_text(),
            chmod=0o000)
        self.assertEqual(seen["verifies"], [REAL_ID, 99999],
                         "an inconclusive check must not remove the link")
        self.assertTrue(any("Could not check" in n for n in seen["notes"]),
                        seen["notes"])

    def test_pending_form_edit_blocks_removal(self):
        self._set_owner_meta(verifies=[REAL_ID, 99999], depends=[99998])
        before = self._owner_path().read_bytes()

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await _settle(pilot)
                app.open_task_detail(self._owner_task(app))
                await _settle(pilot)
                detail = app.screen
                prio = next(f for f in detail.query(self.bd.CycleField)
                            if f.field_key == "priority")
                prio.cycle_next()
                await _settle(pilot)
                self.assertTrue(detail.has_unsaved_edits())
                app.notify = MagicMock()

                # Multi-entry Verifies picker, not-found item.
                detail.query_one(self.bd.VerifiesField)._open_verify()
                await _settle(pilot)
                missing = next(it for it in app.screen.query(self.bd.DepPickerItem)
                               if it.dep_task is None)
                missing.focus()
                await pilot.press("enter")
                await _settle(pilot)
                self.assertIsInstance(app.screen, self.bd.DependencyPickerScreen,
                                      "no confirm dialog while edits are pending")
                self.assertTrue(app.notify.called)
                msg = app.notify.call_args.args[0]
                self.assertIn("Save your pending changes", msg)
                self.assertNotIn("revert", msg.lower())
                await pilot.press("escape")
                await _settle(pilot)

                # Single-entry Depends, not found.
                app.notify.reset_mock()
                detail.query_one(self.bd.DependsField)._open_dep()
                await _settle(pilot)
                self.assertIs(app.screen, detail)
                self.assertTrue(app.notify.called)
                self.assertTrue(detail.has_unsaved_edits(),
                                "the pending edit must survive")

        self._run(go())
        self.assertEqual(self._owner_path().read_bytes(), before)


class ReadOnlyArchivedRemovalTests(_DetailBase):

    def _write_archived(self) -> Path:
        archived_dir = self.tasks_dir / "archived"
        archived_dir.mkdir(exist_ok=True)
        path = archived_dir / ARCHIVED_NAME
        text = bf.FixtureTask(
            task_id="9991", status="Done", slug="archivedowner",
            extra={"verifies": [REAL_ID, 99998, 99999], "depends": [99998]},
        ).text()
        path.write_text(text, encoding="utf-8")
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        return path

    def test_archived_detail_never_removes(self):
        path = self._write_archived()
        before = path.read_bytes()
        loose = self.tasks_dir / ARCHIVED_NAME

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await _settle(pilot)
                task = app.manager.find_task_including_archived("9991")
                self.assertIsNotNone(task)
                app.open_task_detail(task)
                await _settle(pilot)
                detail = app.screen
                self.assertTrue(detail.read_only)
                app.notify = MagicMock()

                detail.query_one(self.bd.VerifiesField)._open_verify()
                await _settle(pilot)
                picker = app.screen
                self.assertIsInstance(picker, self.bd.DependencyPickerScreen)
                missing = next(it for it in picker.query(self.bd.DepPickerItem)
                               if it.dep_task is None)
                missing.focus()
                await pilot.press("enter")
                await _settle(pilot)
                self.assertIs(app.screen, picker, "no removal prompt when read-only")
                self.assertTrue(app.notify.called)
                self.assertIn("not found", app.notify.call_args.args[0])

                # Valid entries still navigate.
                valid = next(it for it in picker.query(self.bd.DepPickerItem)
                             if it.dep_task is not None)
                valid.focus()
                await pilot.press("enter")
                await _settle(pilot, times=8)
                self.assertIsInstance(app.screen, self.TaskDetailScreen)
                self.assertTrue(app.screen.task_data.filename.startswith(f"t{REAL_ID}_"))

                # Single-entry Depends on the archived detail.
                await pilot.press("escape")
                await _settle(pilot)
                self.assertIs(app.screen, detail)
                app.notify.reset_mock()
                detail.query_one(self.bd.DependsField)._open_dep()
                await _settle(pilot)
                self.assertIs(app.screen, detail)
                self.assertTrue(app.notify.called)

        self._run(go())
        self.assertEqual(path.read_bytes(), before, "archived file untouched")
        self.assertFalse(loose.exists(), "no loose copy created")


# --------------------------------------------------------------------------
# 3. New child task in an untracked directory
# --------------------------------------------------------------------------

PARENT = "t9003_gamma.md"           # DEFAULT_TOPOLOGY parent with no children
CHILD_DIR = "t9003"
CHILD = "t9003_1_newchild.md"


class UntrackedChildTests(bf.FixtureBoardTestBase, unittest.TestCase):

    def setUp(self):
        child_dir = self.tasks_dir / CHILD_DIR
        self.assertFalse(child_dir.exists(), "fixture: t9003 has no children")
        child_dir.mkdir()
        (child_dir / CHILD).write_text(
            bf.FixtureTask(task_id="9003_1", col="c3", idx=20, slug="newchild").text(),
            encoding="utf-8")

        def _cleanup():
            (child_dir / CHILD).unlink(missing_ok=True)
            child_dir.rmdir()
        self.addCleanup(_cleanup)

    def test_scan_lists_a_file_in_an_untracked_directory(self):
        manager = self.ab.make_task_manager()
        manager.refresh_git_status()
        self.assertIn(f"aitasks/{CHILD_DIR}/{CHILD}", manager.modified_files)

    def test_c_opens_the_commit_dialog_for_the_child(self):
        seen = {}

        async def go():
            app = self.ab.KanbanApp()
            app.expanded_tasks.add(PARENT)
            async with app.run_test(size=(160, 48)) as pilot:
                await _settle(pilot)
                child = next(c for c in app.query(self.ab.TaskCard)
                             if c.is_child and c.task_data.filename == CHILD)
                seen["modified"] = app.manager.is_modified(child.task_data)
                child.focus()
                await _settle(pilot)
                await pilot.press("c")
                await _settle(pilot)
                seen["screen"] = app.screen
                await pilot.press("escape")
                await _settle(pilot)

        asyncio.run(go())
        self.assertTrue(seen["modified"], "the new child must be marked modified")
        self.assertIsInstance(seen["screen"], self.ab.CommitMessageScreen)
        self.assertEqual([t.filename for t in seen["screen"].tasks_to_commit],
                         [CHILD])


# --------------------------------------------------------------------------
# 4. User-facing refusal text
# --------------------------------------------------------------------------

class GroupMoveMessageTests(unittest.TestCase):

    def test_reference_quote_matches_source_and_has_no_task_id(self):
        row = next(line for line in REFERENCE_DOC.read_text(encoding="utf-8")
                   .splitlines() if "a group header focused" in line)
        m = re.search(r"Move Tasks to Column\" shows `([^`]+)`", row)
        self.assertIsNotNone(m, row)
        quoted = m.group(1)
        self.assertNotRegex(quoted, r"t\d+_\d+")
        src = BOARD_SRC.read_text(encoding="utf-8")
        # Join adjacent string literals ("a " "b" -> "a b").
        joined = re.sub(r'"\s*\n\s*"', "", src)
        self.assertIn(quoted, joined)

    def test_no_internal_id_in_group_move_notifications(self):
        src = re.sub(r'"\s*\n\s*f?"', "", BOARD_SRC.read_text(encoding="utf-8"))
        for m in re.finditer(r"self\.notify\(\s*f?\"([^\"]*as a block[^\"]*)\"", src):
            self.assertNotRegex(m.group(1), r"\(t\d+_\d+\)", m.group(1))


if __name__ == "__main__":
    unittest.main()
