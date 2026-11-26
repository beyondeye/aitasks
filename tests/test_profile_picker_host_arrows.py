"""The launch dialog's profile picker keeps ↑/↓ under the board and trails hosts
(t2363).

`ait board` and `ait trails` bind the arrow keys App-level with
`priority=True`, which Textual checks before the focused widget. Their
`check_action` lets a key fall through only for widgets that own row
navigation; without `OptionList` in that set, ↓ in `ProfilePickerScreen` moved
focus (board) or the card cursor (trails) instead of the highlighted profile, and
Enter picked the profile that was already current.

Each test boots the real host App on the shared fixture tree, pushes the picker
with `fast` current, presses ↓ then Enter, and expects `remote`. A pre-fix
control re-enables the host's arrow action for a focused OptionList and shows
the same keys then pick `fast`, so the test really goes through the host's
binding.

Run: python3 -m pytest tests/test_profile_picker_host_arrows.py -v
"""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tests" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import board_fixture as bf  # noqa: E402
from textual.widgets import OptionList  # noqa: E402

from profile_editor import ProfileInfo, ProfilePickerScreen  # noqa: E402

_PROFILES = [
    ProfileInfo("default", "default.yaml", "Standard", True),
    ProfileInfo("fast", "fast.yaml", "Minimal prompts", True),
    ProfileInfo("remote", "remote.yaml", "Autonomous", True),
]


def _pre_fix_gate(original):
    """The host gate as it was: a focused OptionList did not own ↑/↓."""
    def gate(app, action, parameters):
        if action in ("nav_up", "nav_down") and isinstance(app.focused, OptionList):
            return True
        return original(app, action, parameters)
    return gate


class _PickerUnderHost:
    def _run(self, coro):
        return asyncio.run(coro)

    def make_app(self):
        raise NotImplementedError

    def host_class(self):
        raise NotImplementedError

    def boot_patches(self):
        return []

    async def _pick_with_keys(self) -> list:
        app = self.make_app()
        results: list = []
        patches = self.boot_patches()
        for p in patches:
            p.start()
        try:
            async with app.run_test(size=(160, 48)) as pilot:
                for _ in range(6):
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                app.push_screen(
                    ProfilePickerScreen(_PROFILES, current="fast", default="fast"),
                    results.append,
                )
                for _ in range(4):
                    await pilot.pause()
                self.assertIsInstance(app.screen, ProfilePickerScreen)
                self.assertIsInstance(app.focused, OptionList)
                await pilot.press("down")
                await pilot.pause()
                await pilot.press("enter")
                for _ in range(4):
                    await pilot.pause()
                await app.workers.wait_for_complete()
        finally:
            for p in patches:
                p.stop()
        return results

    # Helpers only — the test_* methods live on each concrete host class
    # (tests/test_collection_structure.py forbids inherited test methods).
    def check_down_then_enter_picks_the_next_profile(self):
        self.assertEqual(self._run(self._pick_with_keys()), ["remote"])

    def check_pre_fix_control_host_swallows_the_arrow(self):
        host = self.host_class()
        with patch.object(host, "check_action", _pre_fix_gate(host.check_action)):
            results = self._run(self._pick_with_keys())
        self.assertEqual(results, ["fast"])


class BoardHostTests(_PickerUnderHost, bf.FixtureBoardTestBase, unittest.TestCase):
    def make_app(self):
        return self.ab.KanbanApp()

    def host_class(self):
        return self.ab.KanbanApp

    def test_down_then_enter_picks_the_next_profile(self):
        self.check_down_then_enter_picks_the_next_profile()

    def test_pre_fix_control_host_swallows_the_arrow(self):
        self.check_pre_fix_control_host_swallows_the_arrow()


class TrailsHostTests(_PickerUnderHost, bf.FixtureBoardTestBase, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ta = bf.load_trails_app()
        cls.ts = cls.ab.board_trail_screen

    def make_app(self):
        return bf.make_trails_app()

    def host_class(self):
        return self.ta.TrailsApp

    def test_down_then_enter_picks_the_next_profile(self):
        self.check_down_then_enter_picks_the_next_profile()

    def test_pre_fix_control_host_swallows_the_arrow(self):
        self.check_pre_fix_control_host_swallows_the_arrow()

    def boot_patches(self):
        return [
            patch.object(self.ts, "discover_trails", lambda: ([], [])),
            patch.object(self.ts, "run_trail_drift", lambda handle: ("CURRENT", [])),
        ]


if __name__ == "__main__":
    unittest.main()
