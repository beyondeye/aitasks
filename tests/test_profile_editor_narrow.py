"""ProfileEditScreen narrow mode and the profile scan helpers (t2363).

In the minimonitor companion pane (~31-40 cols) the profile editor used to keep
its 80%-wide dialog with one-line `label: ◀ a | b | c ▶` rows, so long option
lists and values were clipped with no way to scroll to them. `narrow=True`
widens the dialog and renders every field as a two-line compact row whose
current value stays visible; clicks act only on the drawn controls, so a label
that wraps is inert.

Also covers `scan_profiles` / `target_root_profile_env` /
`with_target_root_profile_env`, the helpers the launch dialog's profile
selector uses.

Run: python3 -m pytest tests/test_profile_editor_narrow.py -v
"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import yaml  # noqa: E402
from textual.app import App, ComposeResult  # noqa: E402
from textual.geometry import Region  # noqa: E402
from textual.widgets import Label  # noqa: E402

import agent_launch_utils as alu  # noqa: E402
import profile_editor as pe  # noqa: E402
from profile_editor import ConfigRow, CycleField, ProfileEditScreen  # noqa: E402

_DATA = {
    "name": "fast",
    "description": "Minimal prompts",
    "manual_verification_followup_mode": "ask",
    "qa_tier": "q",
    "issue_action": "close_with_notes",
    "default_gates": ["risk_evaluated", "docs_updated"],
}
_WRAPPING = "profile_manual_verification_followup_mode__modal"
_SHORT = "profile_qa_tier__modal"


class _Host(App):
    def __init__(self, narrow: bool) -> None:
        super().__init__()
        self._narrow = narrow

    def compose(self) -> ComposeResult:
        yield Label("host")

    def on_mount(self) -> None:
        self.push_screen(ProfileEditScreen(
            dict(_DATA),
            on_save_persistent=lambda d: None,
            on_save_one_shot=lambda d: None,
            title="Edit Profile: fast",
            narrow=self._narrow,
        ))


def drawn_rows(widget) -> list[str]:
    w, h = widget.outer_size
    if not w or not h:
        return []
    return [s.text for s in widget.render_lines(Region(0, 0, w, h))]


async def settle(pilot, rounds: int = 4) -> None:
    for _ in range(rounds):
        await pilot.pause()


class NarrowEditorTests(unittest.TestCase):
    def run_async(self, coro):
        return asyncio.run(coro)

    def test_every_field_value_is_visible(self):
        async def body(size):
            app = _Host(narrow=True)
            async with app.run_test(size=size) as pilot:
                await settle(pilot)
                screen = app.screen
                self.assertIn("narrow", screen.classes)
                inner = screen.query_one("#profile_edit_scroll").scrollable_content_region
                fields = list(screen.query("CycleField, ConfigRow"))
                self.assertGreater(len(fields), 20)
                for widget in fields:
                    widget.scroll_visible(animate=False)
                    await settle(pilot, 2)
                    r = widget.region
                    where = f"{size} #{widget.id} {r} vs {inner}"
                    self.assertGreaterEqual(r.x, inner.x, where)
                    self.assertLessEqual(r.right, inner.right, where)
                    value = (widget.current_value if isinstance(widget, CycleField)
                             else widget.value)
                    if not value:
                        continue
                    rows = drawn_rows(widget)
                    if isinstance(widget, CycleField):
                        # A cycle value is one token: it must sit on one row.
                        self.assertTrue(any(value in row for row in rows),
                                        f"{where}: {value!r} not drawn in {rows}")
                    else:
                        # A string value may wrap, but every word is drawn.
                        flat = " ".join(" ".join(rows).split())
                        self.assertIn(" ".join(value.split()), flat,
                                      f"{where}: {value!r} not drawn in {rows}")

        for size in ((31, 44), (40, 44)):
            with self.subTest(size=size):
                self.run_async(body(size))

    def test_help_text_is_fully_drawn(self):
        async def body():
            app = _Host(narrow=True)
            async with app.run_test(size=(31, 44)) as pilot:
                await settle(pilot)
                help_rows = "".join(drawn_rows(app.screen.query_one("#profile_edit_help")))
                for part in ("←→ cycle", "Enter edit", "S save", "O one-shot",
                             "Esc cancel"):
                    self.assertIn(part, help_rows)

        self.run_async(body())

    def test_buttons_fit(self):
        async def body():
            app = _Host(narrow=True)
            async with app.run_test(size=(31, 44)) as pilot:
                await settle(pilot)
                screen = app.screen
                dialog = screen.query_one("#profile_edit_dialog").region
                for bid in ("btn_profile_edit_save", "btn_profile_edit_save_oneshot",
                            "btn_profile_edit_cancel"):
                    r = screen.query_one(f"#{bid}").region
                    self.assertTrue(r.width and r.height, bid)
                    self.assertGreaterEqual(r.x, dialog.x, bid)
                    self.assertLessEqual(r.right, dialog.right, bid)
                    self.assertLessEqual(r.bottom, dialog.bottom, bid)

        self.run_async(body())

    def _click_cases(self, field_id: str, expect_wrap: bool):
        async def body():
            app = _Host(narrow=True)
            async with app.run_test(size=(31, 44)) as pilot:
                await settle(pilot)
                field = app.screen.query_one(f"#{field_id}", CycleField)
                field.scroll_visible(animate=False)
                await settle(pilot)
                rows = drawn_rows(field)
                control = [i for i, row in enumerate(rows) if "◀" in row or "▶" in row]
                label_rows = [i for i in range(len(rows)) if i not in control]
                self.assertEqual(len(control), 1, rows)
                if expect_wrap:
                    self.assertGreaterEqual(len(label_rows), 2, rows)
                else:
                    self.assertEqual(len(label_rows), 1, rows)
                start = field.current_index
                for y in label_rows:
                    for x in (2, 4):
                        await pilot.click(field, offset=(x, y))
                        await settle(pilot, 2)
                        self.assertEqual(field.current_index, start, f"label row {y} x={x}")
                n = len(field.options)
                row = rows[control[0]]
                await pilot.click(field, offset=(row.index("◀"), control[0]))
                await settle(pilot, 2)
                self.assertEqual(field.current_index, (start - 1) % n, "◀")
                row = drawn_rows(field)[control[0]]
                value_x = row.index(field.current_value)
                await pilot.click(field, offset=(value_x, control[0]))
                await settle(pilot, 2)
                self.assertEqual(field.current_index, start, "value")
                row = drawn_rows(field)[control[0]]
                await pilot.click(field, offset=(row.index("▶"), control[0]))
                await settle(pilot, 2)
                self.assertEqual(field.current_index, (start + 1) % n, "▶")

        self.run_async(body())

    def test_clicks_on_a_wrapped_label_do_nothing(self):
        self._click_cases(_WRAPPING, expect_wrap=True)

    def test_clicks_on_a_short_field(self):
        self._click_cases(_SHORT, expect_wrap=False)

    def test_wide_editor_is_unchanged(self):
        async def body():
            app = _Host(narrow=False)
            async with app.run_test(size=(120, 44)) as pilot:
                await settle(pilot)
                screen = app.screen
                self.assertNotIn("narrow", screen.classes)
                field = screen.query_one(f"#{_SHORT}", CycleField)
                self.assertFalse(field.compact)
                self.assertEqual(field.region.height, 1)
                self.assertEqual(
                    field.render(),
                    "  qa_tier:  [dim]◀[/] [bold reverse] q [/] |  s  |  e  |  (unset)  [dim]▶[/]",
                )
                row = screen.query_one("#profile_str_description__modal", ConfigRow)
                self.assertEqual(row.region.height, 1)
                # The wide row draws key and value on one line (the
                # [PROJECT] badge text has never drawn; see ConfigRow.render).
                self.assertIn("description:  Minimal prompts", drawn_rows(row)[0])

        self.run_async(body())


class SaveCallbackContractTests(unittest.TestCase):
    """A save callback returning exactly False keeps the editor open; any
    other value (None, the legacy callbacks) dismisses as before."""

    def _run(self, persistent_ret, one_shot_ret, action):
        results = []

        class Host(App):
            def compose(self):
                yield Label("host")

            def on_mount(self):
                self.push_screen(ProfileEditScreen(
                    dict(_DATA),
                    on_save_persistent=lambda d: persistent_ret,
                    on_save_one_shot=lambda d: one_shot_ret,
                ), results.append)

        async def body():
            app = Host()
            async with app.run_test(size=(120, 44)) as pilot:
                await settle(pilot)
                editor = app.screen
                getattr(editor, action)()
                await settle(pilot)
                return app.screen is editor

        return asyncio.run(body()), results

    def test_false_keeps_open_none_and_true_dismiss(self):
        for action in ("do_save_persistent", "do_save_one_shot"):
            for ret, stays in ((False, True), (None, False), (True, False)):
                with self.subTest(action=action, ret=ret):
                    still_open, results = self._run(ret, ret, action)
                    self.assertEqual(still_open, stays)
                    self.assertEqual(len(results), 0 if stays else 1)


class ScanHelperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="t2363_scan_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        root = self.tmp / "proj"
        (root / ".aitask-scripts").mkdir(parents=True)
        shutil.copy2(REPO_ROOT / ".aitask-scripts/aitask_scan_profiles.sh",
                     root / ".aitask-scripts/aitask_scan_profiles.sh")
        prof = root / "aitasks/metadata/profiles"
        (prof / "local").mkdir(parents=True)
        for fname, name in (("alpha.yaml", "alpha"), ("beta.yaml", "remote"),
                            ("remote.yaml", "remote"), ("spaced.yaml", "my profile")):
            (prof / fname).write_text(yaml.safe_dump({"name": name, "description": fname}))
        (prof / "local/_skillrun_1.yaml").write_text("name: _skillrun_1\n")
        self.root = root

    def test_first_row_per_name_and_skillrun_excluded(self):
        infos = pe.scan_profiles(self.root)
        self.assertEqual([(i.name, i.filename) for i in infos],
                         [("alpha", "alpha.yaml"), ("remote", "beta.yaml"),
                          ("my profile", "spaced.yaml")])
        self.assertEqual([i.usable for i in infos], [True, True, False])

    def test_inherited_scanner_overrides_are_ignored(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        with mock.patch.dict(os.environ, {"PROFILES_DIR": str(empty),
                                          "LOCAL_PROFILES_DIR": str(empty)}):
            self.assertEqual([i.name for i in pe.scan_profiles(self.root)],
                             ["alpha", "remote", "my profile"])

    def test_missing_scanner_gives_nothing(self):
        self.assertEqual(pe.scan_profiles(self.tmp / "nowhere"), [])


class ProfileEnvTests(unittest.TestCase):
    def test_target_root_env_drops_exactly_the_overrides(self):
        extra = {name: "x" for name in alu.PROFILE_ENV_OVERRIDES}
        extra["KEEP_ME"] = "1"
        with mock.patch.dict(os.environ, extra):
            env = alu.target_root_profile_env()
            self.assertEqual(set(os.environ) - set(env), set(alu.PROFILE_ENV_OVERRIDES))
            self.assertEqual(env["KEEP_ME"], "1")

    def test_command_prefix_transform(self):
        cmd = "env AITASK_AGENT_STRING=claudecode/x claude --model m /aitask-pick\\ 5"
        out = alu.with_target_root_profile_env(cmd)
        self.assertEqual(
            out,
            "env -u PROFILES_DIR -u LOCAL_PROFILES_DIR -u USERCONFIG -u PROJECT_CONFIG "
            "AITASK_AGENT_STRING=claudecode/x claude --model m /aitask-pick\\ 5",
        )
        self.assertEqual(alu.with_target_root_profile_env(out), out)
        partial = "env -u USERCONFIG AITASK_AGENT_STRING=a claude"
        self.assertEqual(
            alu.with_target_root_profile_env(partial),
            "env -u PROFILES_DIR -u LOCAL_PROFILES_DIR -u PROJECT_CONFIG "
            "-u USERCONFIG AITASK_AGENT_STRING=a claude",
        )
        for untouched in ("c", "claude --model m x", "environment x", ""):
            self.assertEqual(alu.with_target_root_profile_env(untouched), untouched)

    def test_prefixed_command_still_execs_one_process(self):
        """`env -u …` stays an exec chain: the launched program replaces env
        (same pid), which the pane-pid liveness anchor relies on (t1465)."""
        import subprocess
        cmd = alu.with_target_root_profile_env(
            "env AITASK_AGENT_STRING=a/b sh -c 'echo $$ $PPID; printenv PROFILES_DIR || echo unset'")
        with mock.patch.dict(os.environ, {"PROFILES_DIR": "/somewhere"}):
            proc = subprocess.Popen(["bash", "-c", f"exec {cmd}"],
                                    stdout=subprocess.PIPE, text=True)
            out, _ = proc.communicate(timeout=10)
        pid_line, env_line = out.strip().splitlines()
        self.assertEqual(int(pid_line.split()[0]), proc.pid)
        self.assertEqual(env_line, "unset")


if __name__ == "__main__":
    unittest.main()
