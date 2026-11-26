"""Profile selection and profile I/O in AgentCommandScreen (t2363).

The launch dialog's Profile row: its one-shot / persistent edit flows, where the
profile files it reads and writes live, and the command it hands to the host.

The fixture is a scratch project root holding copies of the real profile
helpers (`aitask_scan_profiles.sh`, `aitask_skill_resolve_profile.sh`) and a
stub `aitask_skill_rerender.sh` that records how it was called. The dry-run
command resolver is replaced by an echo, except in the launch-chain test, which
runs the real resolver and renderer.

Run: python3 -m pytest tests/test_agent_command_profile_select.py -v
"""
from __future__ import annotations

import asyncio
import os
import shlex
import shutil
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import yaml  # noqa: E402
from textual.app import App, ComposeResult  # noqa: E402
from textual.widgets import Label  # noqa: E402

import agent_command_screen as acs  # noqa: E402
import keybinding_registry  # noqa: E402
import shortcuts_mixin  # noqa: E402
from agent_command_screen import AgentCommandScreen  # noqa: E402

_PROFILES = {
    "default.yaml": {"name": "default", "description": "Standard"},
    "fast.yaml": {"name": "fast", "description": "Minimal prompts",
                  "skip_task_confirmation": True},
    "remote.yaml": {"name": "remote", "description": "Autonomous",
                    "skip_task_confirmation": False},
}

# Records argv, cwd and the two scanner overrides as the helper saw them.
_RERENDER_STUB = """#!/usr/bin/env bash
{
  printf 'ARGV:%s\\n' "$*"
  printf 'CWD:%s\\n' "$(pwd)"
  printf 'PROFILES_DIR:%s\\n' "${PROFILES_DIR-unset}"
  printf 'LOCAL_PROFILES_DIR:%s\\n' "${LOCAL_PROFILES_DIR-unset}"
} >> "$(cd "$(dirname "$0")/.." && pwd)/rerender.log"
if [[ -n "${RERENDER_FAIL:-}" ]]; then
  echo "render exploded for $1" >&2
  exit "$RERENDER_FAIL"
fi
echo "RERENDERED:1 (skill,agent) pairs for profile '$1'"
"""


def make_project(base: Path, *, extra_profiles: dict | None = None,
                 profile_aware: tuple[str, ...] = ("pick",),
                 project_config: str | None = None) -> Path:
    """A scratch project root with real profile helpers and a rerender stub."""
    root = base / "proj"
    scripts = root / ".aitask-scripts"
    scripts.mkdir(parents=True)
    for name in ("aitask_scan_profiles.sh", "aitask_skill_resolve_profile.sh"):
        shutil.copy2(REPO_ROOT / ".aitask-scripts" / name, scripts / name)
    stub = scripts / "aitask_skill_rerender.sh"
    stub.write_text(_RERENDER_STUB)
    stub.chmod(0o755)
    profiles = root / "aitasks" / "metadata" / "profiles"
    (profiles / "local").mkdir(parents=True)
    for fname, data in {**_PROFILES, **(extra_profiles or {})}.items():
        (profiles / fname).write_text(yaml.safe_dump(data, sort_keys=False))
    for skill in profile_aware:
        skill_dir = root / ".claude" / "skills" / f"aitask-{skill}"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md.j2").write_text("stub\n")
    if project_config is not None:
        (root / "aitasks" / "metadata" / "project_config.yaml").write_text(
            project_config)
    return root


def rerender_log(root: Path) -> list[str]:
    log = root / "rerender.log"
    return log.read_text().splitlines() if log.is_file() else []


class FakeResolver:
    """Stands in for resolve_dry_run_command: echoes its args in the
    resolver's `env AITASK_AGENT_STRING=…` shape, or fails on demand."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.fail_when = None  # callable(args) -> bool

    def __call__(self, project_root, operation, *args, agent_string=None,
                 extra_global_flags=None):
        self.calls.append(tuple(args))
        if self.fail_when is not None and self.fail_when(args):
            return None
        agent = agent_string or "claudecode/opus"
        prompt = f"/aitask-{operation} " + " ".join(args)
        return f"env AITASK_AGENT_STRING={agent} claude {shlex.quote(prompt.rstrip())}"


def profile_flag(command: str) -> str | None:
    """The --profile value inside the quoted slash command, if any."""
    tokens = shlex.split(command)
    for tok in tokens:
        parts = tok.split()
        if "--profile" in parts:
            i = parts.index("--profile")
            return parts[i + 1] if i + 1 < len(parts) else ""
    return None


class _Host(App):
    def __init__(self, screen_kwargs: dict) -> None:
        super().__init__()
        self._screen_kwargs = screen_kwargs
        self.results: list = []
        self.notices: list[tuple[str, str]] = []
        self.screen_obj: AgentCommandScreen | None = None

    def compose(self) -> ComposeResult:
        yield Label("host")

    def notify(self, message, *, title="", severity="information",
               timeout=None, markup=True):
        self.notices.append((str(message), severity))

    def on_mount(self) -> None:
        self.screen_obj = AgentCommandScreen(**self._screen_kwargs)
        self.push_screen(self.screen_obj, self.results.append)


def pick_kwargs(root: Path, **over) -> dict:
    kw = dict(
        title="Pick Task t5",
        full_command="env AITASK_AGENT_STRING=claudecode/opus claude '/aitask-pick 5'",
        prompt_str="/aitask-pick 5",
        default_window_name="agent-pick-5",
        project_root=root,
        operation="pick",
        operation_args=["5"],
        default_agent_string="claudecode/opus",
        skill_name="pick",
        default_profile="fast",
    )
    kw.update(over)
    return kw


async def settle(pilot, rounds: int = 4) -> None:
    for _ in range(rounds):
        await pilot.pause()


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="t2363_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.resolver = FakeResolver()
        for name, value in (
            ("is_tmux_available", lambda: False),
            ("load_tmux_defaults", lambda root: {
                "default_session": "aitasks", "default_split": "horizontal",
                "prefer_tmux": False, "git_tui": "", "syncer_autostart": False,
            }),
            ("resolve_dry_run_command", self.resolver),
        ):
            stack.enter_context(mock.patch.object(acs, name, value))
        for memory in (
            AgentCommandScreen._previous_agent_override,
            AgentCommandScreen._last_session_by_project,
            AgentCommandScreen._last_window_by_project,
        ):
            stack.enter_context(mock.patch.dict(memory, clear=True))
        stack.enter_context(
            mock.patch.object(keybinding_registry, "_OVERRIDES_CACHE", {}))
        stack.enter_context(
            mock.patch.object(shortcuts_mixin, "_LABEL_CASE_CACHE", True))
        self.stack = stack

    def run_async(self, coro):
        return asyncio.run(coro)


class EditFlowCharacterizationTests(_Base):
    """The one-shot / persistent / clear / load flows (pre-phase of t2363:
    written against the pre-selector code, kept through the refactor)."""

    def test_one_shot_save_overrides_the_profile(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_saved_one_shot({"name": "fast", "x": 1})
                await settle(pilot)
                override = screen._profile_override_name
                self.assertTrue(override.startswith("_skillrun_"))
                self.assertEqual(profile_flag(screen.full_command), override)
                self.assertTrue(
                    screen.prompt_str.startswith(f"/aitask-pick --profile {override}"))
                written = root / "aitasks/metadata/profiles/local" / f"{override}.yaml"
                self.assertTrue(written.is_file(), written)
                self.assertEqual(yaml.safe_load(written.read_text())["x"], 1)
                label = str(screen.query_one("#profile_row_label", Label).render())
                self.assertIn("Profile: fast", label)
                badge = screen.query_one("#profile_oneshot_badge", Label)
                self.assertTrue(badge.display and "hidden" not in badge.classes)

        self.run_async(body())

    def test_persistent_save_without_override_writes_the_selected_profile(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_saved_persistent({"name": "fast", "y": 2})
                await settle(pilot)
                written = root / "aitasks/metadata/profiles/local/fast.yaml"
                self.assertEqual(yaml.safe_load(written.read_text())["y"], 2)
                log = rerender_log(root)
                self.assertIn("ARGV:fast", log)
                self.assertIn(f"CWD:{root}", log)

        self.run_async(body())

    def test_persistent_save_after_one_shot_clears_the_override(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_saved_one_shot({"name": "fast"})
                await settle(pilot)
                screen._on_profile_saved_persistent({"name": "fast"})
                await settle(pilot)
                self.assertIsNone(screen._profile_override_name)
                self.assertIsNone(profile_flag(screen.full_command))
                self.assertEqual(screen.prompt_str, "/aitask-pick 5")

        self.run_async(body())

    def test_load_reads_override_then_selected_profile(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                self.assertIs(
                    screen._load_active_profile_data()["skip_task_confirmation"], True)
                screen._on_profile_saved_one_shot({"name": "fast", "z": 3})
                await settle(pilot)
                self.assertEqual(screen._load_active_profile_data()["z"], 3)

        self.run_async(body())


_ENV_PREFIX = ("env -u PROFILES_DIR -u LOCAL_PROFILES_DIR -u USERCONFIG "
               "-u PROJECT_CONFIG ")

_EXTRA = {
    # Declares an existing name from a later file: the renderer keeps the
    # first scanner row (remote.yaml), so must the dialog.
    "zz_other.yaml": {"name": "remote", "description": "Shadowed duplicate",
                      "skip_task_confirmation": True},
    "spaced.yaml": {"name": "my profile", "description": "Has a space"},
}

_TRAIL_CONFIG = "default_profiles:\n  trail: remote\n"


def trail_kwargs(root: Path, **over) -> dict:
    """Exactly the board Trail call shape (board_trail_screen.py): skill_name
    but no default_profile."""
    kw = dict(
        title="Implementation Trail",
        full_command="env AITASK_AGENT_STRING=claudecode/opus claude '/aitask-trail 42'",
        prompt_str="/aitask-trail 42",
        default_window_name="agent-trail-42",
        project_root=root,
        operation="trail",
        operation_args=["42"],
        default_agent_string="claudecode/opus",
        skill_name="trail",
    )
    kw.update(over)
    return kw


class ProfileSelectorTests(_Base):
    def _picker_labels(self, picker) -> list[tuple[str, bool]]:
        from textual.widgets import OptionList
        ol = picker.query_one("#profile_pick_list", OptionList)
        from rich.text import Text
        out = []
        for i in range(ol.option_count):
            opt = ol.get_option_at_index(i)
            out.append((Text.from_markup(str(opt.prompt)).plain, opt.disabled))
        return out

    def _picker_screen_text(self, picker) -> str:
        """What the option list actually draws (markup must not leak)."""
        from textual.geometry import Region
        ol = picker.query_one("#profile_pick_list")
        w, h = ol.outer_size
        return "\n".join(s.text for s in ol.render_lines(Region(0, 0, w, h)))

    def test_picker_lists_profiles_and_selection_drives_the_command(self):
        root = make_project(self.tmp, extra_profiles=_EXTRA)
        (root / "aitasks/metadata/profiles/local/_skillrun_9_9.yaml").write_text(
            "name: _skillrun_9_9\n")

        async def body():
            from profile_editor import ProfilePickerScreen
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                self.assertTrue(screen.full_command.startswith(_ENV_PREFIX),
                                screen.full_command)
                await pilot.press("o")
                await settle(pilot)
                picker = app.screen
                self.assertIsInstance(picker, ProfilePickerScreen)
                labels = self._picker_labels(picker)
                names = [p.split("\n")[0].split(" (default)")[0] for p, _ in labels]
                self.assertEqual(names, ["default", "fast", "remote", "my profile"])
                self.assertTrue(any("fast (default)" in p for p, _ in labels))
                self.assertEqual(dict(zip(names, (d for _, d in labels)))["my profile"], True)
                self.assertNotIn("_skillrun_9_9", " ".join(names))
                drawn = self._picker_screen_text(picker)
                self.assertIn("fast (default)", drawn)
                self.assertIn("cannot be passed as --profile", drawn)
                self.assertNotIn("[dim]", drawn)
                picker.dismiss("remote")
                await settle(pilot)
                self.assertEqual(profile_flag(screen.full_command), "remote")
                self.assertEqual(screen.prompt_str, "/aitask-pick --profile remote 5")
                self.assertEqual(screen.full_command.count("-u PROFILES_DIR"), 1)
                self.assertTrue(screen.full_command.startswith(_ENV_PREFIX))
                label = str(screen.query_one("#profile_row_label", Label).render())
                self.assertIn("Profile: remote", label)
                # Back to the default: no --profile at all.
                screen._on_profile_picked("fast")
                await settle(pilot)
                self.assertIsNone(profile_flag(screen.full_command))
                self.assertEqual(screen.prompt_str, "/aitask-pick 5")
                self.assertTrue(screen.full_command.startswith(_ENV_PREFIX))
                # The picker never hands out a name that is not one token.
                before = screen.full_command
                screen._on_profile_picked("my profile")
                await settle(pilot)
                self.assertEqual(screen.full_command, before)
                self.assertEqual(screen._selected_profile, "fast")

        self.run_async(body())

    def test_failed_resolution_with_active_one_shot_changes_nothing(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_saved_one_shot({"name": "fast", "q": 7})
                await settle(pilot)
                snap = (
                    screen._profile_override_name, screen._selected_profile,
                    screen.full_command, screen.prompt_str,
                    screen.query_one("#agent_cmd_input").value,
                    str(screen.query_one("#profile_row_label", Label).render()),
                    screen.query_one("#profile_oneshot_badge").has_class("hidden"),
                    screen._load_active_profile_data(),
                )
                self.resolver.fail_when = lambda args: "remote" in args
                screen._on_profile_picked("remote")
                await settle(pilot)
                after = (
                    screen._profile_override_name, screen._selected_profile,
                    screen.full_command, screen.prompt_str,
                    screen.query_one("#agent_cmd_input").value,
                    str(screen.query_one("#profile_row_label", Label).render()),
                    screen.query_one("#profile_oneshot_badge").has_class("hidden"),
                    screen._load_active_profile_data(),
                )
                self.assertEqual(after, snap)
                self.assertEqual(snap[7]["q"], 7)
                self.assertTrue(any(sev == "error" for _, sev in app.notices))

        self.run_async(body())

    def test_failed_one_shot_resolution_sets_no_override(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                before = screen.full_command
                self.resolver.fail_when = lambda args: any(
                    a.startswith("_skillrun_") for a in args)
                screen._on_profile_saved_one_shot({"name": "fast"})
                await settle(pilot)
                self.assertIsNone(screen._profile_override_name)
                self.assertEqual(screen.full_command, before)
                self.assertEqual(screen.current_profile_name, "fast")
                self.assertTrue(
                    screen.query_one("#profile_oneshot_badge").has_class("hidden"))
                # Resolved before publishing: no override file was written.
                self.assertEqual(
                    list((root / "aitasks/metadata/profiles/local").glob("_skillrun_*")), [])

        self.run_async(body())

    def test_failed_second_one_shot_keeps_the_active_override_file(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_saved_one_shot({"name": "fast", "q": 1})
                await settle(pilot)
                override = screen._profile_override_name
                path = root / "aitasks/metadata/profiles/local" / f"{override}.yaml"
                first = path.read_bytes()
                snap = (screen.full_command, screen.prompt_str, override)
                self.resolver.fail_when = lambda args: True
                screen._on_profile_saved_one_shot({"name": "fast", "q": 2})
                await settle(pilot)
                # The file the current command names still holds the first edit.
                self.assertEqual(path.read_bytes(), first)
                self.assertEqual(yaml.safe_load(path.read_text())["q"], 1)
                self.assertEqual(
                    (screen.full_command, screen.prompt_str,
                     screen._profile_override_name), snap)
                self.assertEqual(screen._load_active_profile_data()["q"], 1)
                self.assertTrue(any(sev == "error" for _, sev in app.notices))
                # No temp file left behind next to it.
                self.assertEqual(
                    [f.name for f in path.parent.iterdir() if f.name.endswith(".tmp")], [])

        self.run_async(body())

    def test_edit_reads_a_local_override_that_appeared_later(self):
        root = make_project(self.tmp)

        async def body():
            from profile_editor import ProfileEditScreen
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_picked("remote")  # scans: remote -> remote.yaml
                await settle(pilot)
                local = root / "aitasks/metadata/profiles/local/remote.yaml"
                local.write_text(yaml.safe_dump(
                    {"name": "remote", "skip_task_confirmation": True, "mark": "local"}))
                await pilot.press("e")
                await settle(pilot)
                editor = app.screen
                self.assertIsInstance(editor, ProfileEditScreen)
                self.assertEqual(editor.profile_data.get("mark"), "local")
                editor.dismiss(None)
                await settle(pilot)

        self.run_async(body())

    def test_persistent_save_refuses_a_changed_source(self):
        """Edit opened on one version; the source changed (edited elsewhere,
        or a local/ override appeared) before Save: nothing is overwritten."""
        root = make_project(self.tmp)
        local = root / "aitasks/metadata/profiles/local/remote.yaml"

        async def body(change):
            if local.exists():
                local.unlink()
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_picked("remote")
                await settle(pilot)
                await pilot.press("e")
                await settle(pilot)
                app.screen.dismiss(None)
                await settle(pilot)
                change()
                before = local.read_bytes() if local.exists() else None
                screen._on_profile_saved_persistent({"name": "remote", "stale": True})
                await settle(pilot)
                after = local.read_bytes() if local.exists() else None
                self.assertEqual(after, before)
                self.assertTrue(any("changed on disk" in m and sev == "error"
                                    for m, sev in app.notices), app.notices)
                self.assertEqual(rerender_log(root), [])

        def local_override_appears():
            local.write_text(yaml.safe_dump({"name": "remote", "mark": "new"}))

        def project_file_edited():
            proj = root / "aitasks/metadata/profiles/remote.yaml"
            proj.write_text(proj.read_text() + "extra: 1\n")

        for change in (local_override_appears, project_file_edited):
            with self.subTest(change=change.__name__):
                self.run_async(body(change))

    def test_promotion_refuses_a_base_updated_after_edit_opened(self):
        """With a one-shot active the editor LOADS the override but a
        persistent save WRITES the base profile: a base that changed after
        Edit opened stops the save, though the loaded file did not change."""
        root = make_project(self.tmp)
        local = root / "aitasks/metadata/profiles/local/fast.yaml"
        project = root / "aitasks/metadata/profiles/fast.yaml"

        async def body(change):
            for f in root.glob("aitasks/metadata/profiles/local/*.yaml"):
                f.unlink()
            project.write_text(yaml.safe_dump(_PROFILES["fast.yaml"], sort_keys=False))
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_saved_one_shot({"name": "fast", "draft": 1})
                await settle(pilot)
                await pilot.press("e")
                await settle(pilot)
                app.screen.dismiss(None)
                await settle(pilot)
                change()
                snap = {f: f.read_bytes() for f in (local, project) if f.exists()}
                ok = screen._on_profile_saved_persistent({"name": "fast", "draft": 1})
                await settle(pilot)
                self.assertIs(ok, False)
                self.assertEqual({f: f.read_bytes() for f in (local, project)
                                  if f.exists()}, snap)
                self.assertIsNotNone(screen._profile_override_name)

        def newer_local_base():
            local.write_text(yaml.safe_dump({"name": "fast", "newer": True}))

        def newer_project_base():
            project.write_text(project.read_text() + "newer: true\n")

        for change in (newer_local_base, newer_project_base):
            with self.subTest(change=change.__name__):
                self.run_async(body(change))

    def test_save_keeps_symlinks_and_file_modes(self):
        root = make_project(self.tmp)
        local_dir = root / "aitasks/metadata/profiles/local"
        backing = self.tmp / "shared_remote.yaml"
        backing.write_text(yaml.safe_dump({"name": "remote", "v": 0}))
        link = local_dir / "remote.yaml"
        link.symlink_to(backing)
        private = local_dir / "fast.yaml"
        private.write_text(yaml.safe_dump({"name": "fast", "v": 0}))
        private.chmod(0o600)
        old_umask = os.umask(0o022)
        self.addCleanup(os.umask, old_umask)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                self.assertIs(screen._on_profile_saved_persistent({"name": "fast", "v": 1}), True)
                await settle(pilot)
                screen._on_profile_picked("remote")
                await settle(pilot)
                self.assertIs(screen._on_profile_saved_persistent({"name": "remote", "v": 2}), True)
                await settle(pilot)

        self.run_async(body())
        self.assertEqual(yaml.safe_load(private.read_text())["v"], 1)
        self.assertEqual(private.stat().st_mode & 0o777, 0o600)
        self.assertTrue(link.is_symlink(), "the profile symlink was replaced")
        self.assertEqual(yaml.safe_load(backing.read_text())["v"], 2)

    def test_rejected_save_keeps_the_editor_and_its_draft_open(self):
        root = make_project(self.tmp)

        async def body():
            from profile_editor import ProfileEditScreen
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 60)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                await pilot.press("e")
                await settle(pilot)
                editor = app.screen
                self.assertIsInstance(editor, ProfileEditScreen)
                # The user's draft: cycle one field.
                field = editor.query_one("#profile_skip_task_confirmation__modal")
                field.cycle_next()
                draft = field.current_value
                # Someone else changes the profile meanwhile.
                local = root / "aitasks/metadata/profiles/local/fast.yaml"
                local.write_text(yaml.safe_dump({"name": "fast", "newer": True}))
                newer = local.read_bytes()
                editor.do_save_persistent()
                await settle(pilot)
                self.assertIs(app.screen, editor, "editor closed on a rejected save")
                self.assertEqual(field.current_value, draft)
                self.assertEqual(local.read_bytes(), newer)
                # A successful save still closes it (callback returns True).
                editor.dismiss(None)
                await settle(pilot)
                await pilot.press("e")
                await settle(pilot)
                editor = app.screen
                editor.do_save_persistent()
                await settle(pilot)
                self.assertIs(app.screen, screen)

        self.run_async(body())

    def test_persistent_save_with_unchanged_source_succeeds(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_picked("remote")
                await settle(pilot)
                await pilot.press("e")
                await settle(pilot)
                app.screen.dismiss(None)
                await settle(pilot)
                screen._on_profile_saved_persistent({"name": "remote", "ok": 1})
                await settle(pilot)
                local = root / "aitasks/metadata/profiles/local/remote.yaml"
                self.assertEqual(yaml.safe_load(local.read_text())["ok"], 1)

        self.run_async(body())

    def test_edit_and_save_follow_the_selected_profile(self):
        root = make_project(self.tmp, extra_profiles=_EXTRA)

        async def body():
            from profile_editor import ProfileEditScreen
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_picked("remote")
                await settle(pilot)
                # remote.yaml (first scanner row), not zz_other.yaml.
                self.assertIs(
                    screen._load_active_profile_data()["skip_task_confirmation"], False)
                await pilot.press("e")
                await settle(pilot)
                self.assertIsInstance(app.screen, ProfileEditScreen)
                app.screen.dismiss(None)
                await settle(pilot)
                screen._on_profile_saved_persistent({"name": "remote", "k": 1})
                await settle(pilot)
                local = root / "aitasks/metadata/profiles/local"
                self.assertEqual(yaml.safe_load((local / "remote.yaml").read_text())["k"], 1)
                self.assertFalse((local / "fast.yaml").exists())
                log = rerender_log(root)
                self.assertIn("ARGV:remote", log)
                self.assertIn(f"CWD:{root}", log)
                # Nothing was written relative to the process cwd.
                self.assertNotEqual(Path.cwd(), root)

        self.run_async(body())

    def test_one_shot_then_persistent_returns_to_selected_profile(self):
        root = make_project(self.tmp)

        async def body():
            app = _Host(pick_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                screen._on_profile_picked("remote")
                await settle(pilot)
                screen._on_profile_saved_one_shot({"name": "remote"})
                await settle(pilot)
                override = screen._profile_override_name
                self.assertEqual(profile_flag(screen.full_command), override)
                self.assertTrue(
                    (root / "aitasks/metadata/profiles/local" / f"{override}.yaml").is_file())
                screen._on_profile_saved_persistent({"name": "remote"})
                await settle(pilot)
                self.assertIsNone(screen._profile_override_name)
                self.assertEqual(profile_flag(screen.full_command), "remote")
                # A selection while a one-shot is active drops the override.
                screen._on_profile_saved_one_shot({"name": "remote"})
                await settle(pilot)
                self.assertIsNotNone(screen._profile_override_name)
                screen._on_profile_picked("default")
                await settle(pilot)
                self.assertIsNone(screen._profile_override_name)
                self.assertEqual(profile_flag(screen.full_command), "default")
                self.assertTrue(any("One-shot edits discarded" in m
                                    for m, _ in app.notices))

        self.run_async(body())

    def test_stale_override_is_pruned_under_the_project_root(self):
        root = make_project(self.tmp)
        stale = root / "aitasks/metadata/profiles/local/_skillrun_old.yaml"
        stale.write_text("name: _skillrun_old\n")
        old = stale.stat().st_mtime - 2 * 3600
        os.utime(stale, (old, old))
        AgentCommandScreen(**pick_kwargs(root))
        self.assertFalse(stale.exists())

    def test_skill_without_profile_dispatch_has_no_profile_row(self):
        root = make_project(self.tmp)  # only aitask-pick is profile-aware
        original = ("env AITASK_AGENT_STRING=claudecode/opus claude "
                    "'/aitask-work-report --columns now --tasks 1,2'")

        async def body():
            app = _Host(dict(
                title="Work Report", full_command=original,
                prompt_str="/aitask-work-report --columns now --tasks 1,2",
                default_window_name="agent-work-report", project_root=root,
                operation="work-report",
                operation_args=["--columns", "now", "--tasks", "1,2"],
                default_agent_string="claudecode/opus", skill_name="work-report",
            ))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                self.assertEqual(len(screen.query("#profile_row")), 0)
                await pilot.press("o")
                await pilot.press("e")
                await settle(pilot)
                self.assertIs(app.screen, screen)
                self.assertEqual(screen.full_command, original)
                self.assertEqual(
                    screen.prompt_str, "/aitask-work-report --columns now --tasks 1,2")
                screen.run_terminal()
                await settle(pilot)
                self.assertEqual(app.results, ["run"])
                self.assertEqual(screen.full_command, original)

        self.run_async(body())

    def test_trail_call_shape_resolves_its_configured_default(self):
        root = make_project(self.tmp, profile_aware=("pick", "trail"),
                            project_config=_TRAIL_CONFIG)

        async def body():
            app = _Host(trail_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                self.assertEqual(screen.default_profile, "remote")
                label = str(screen.query_one("#profile_row_label", Label).render())
                self.assertIn("Profile: remote", label)
                self.assertIs(
                    screen._load_active_profile_data()["skip_task_confirmation"], False)
                screen._on_profile_picked("fast")
                await settle(pilot)
                self.assertEqual(profile_flag(screen.full_command), "fast")
                screen._on_profile_picked("remote")
                await settle(pilot)
                self.assertIsNone(profile_flag(screen.full_command))
                screen._on_profile_saved_persistent({"name": "remote"})
                await settle(pilot)
                self.assertTrue(
                    (root / "aitasks/metadata/profiles/local/remote.yaml").is_file())

        self.run_async(body())

    def test_inherited_profile_overrides_are_ignored(self):
        root = make_project(self.tmp, profile_aware=("pick", "trail"),
                            project_config=_TRAIL_CONFIG)
        empty = self.tmp / "empty"
        empty.mkdir()
        foreign_user = self.tmp / "userconfig.yaml"
        foreign_user.write_text("default_profiles:\n  trail: fast\n")
        foreign_project = self.tmp / "project_config.yaml"
        foreign_project.write_text("")
        self.stack.enter_context(mock.patch.dict(os.environ, {
            "PROFILES_DIR": str(empty), "LOCAL_PROFILES_DIR": str(empty),
            "USERCONFIG": str(foreign_user), "PROJECT_CONFIG": str(foreign_project),
        }))

        async def body():
            from profile_editor import scan_profiles
            names = [p.name for p in scan_profiles(root)]
            self.assertEqual(names, ["default", "fast", "remote"])
            app = _Host(trail_kwargs(root))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                self.assertEqual(screen.default_profile, "remote")
                screen._on_profile_saved_persistent({"name": "remote"})
                await settle(pilot)
            self.assertTrue(
                (root / "aitasks/metadata/profiles/local/remote.yaml").is_file())
            log = rerender_log(root)
            self.assertIn("PROFILES_DIR:unset", log)
            self.assertIn("LOCAL_PROFILES_DIR:unset", log)

        self.run_async(body())
        # Positive control: the same stub under the raw inherited env does see
        # the override, so the assertions above can fail.
        (root / "rerender.log").unlink()
        import subprocess
        subprocess.run([str(root / ".aitask-scripts/aitask_skill_rerender.sh"), "x"],
                       check=True, capture_output=True)
        self.assertIn(f"PROFILES_DIR:{empty}", rerender_log(root))

    def test_refresh_failure_is_reported_as_such(self):
        root = make_project(self.tmp)

        async def body(fail: str | None):
            env = {"RERENDER_FAIL": fail} if fail else {}
            with mock.patch.dict(os.environ, env):
                if not fail:
                    os.environ.pop("RERENDER_FAIL", None)
                app = _Host(pick_kwargs(root))
                async with app.run_test(size=(120, 40)) as pilot:
                    await settle(pilot)
                    app.screen_obj._on_profile_saved_persistent({"name": "fast", "w": 1})
                    await settle(pilot)
                    return list(app.notices)

        notices = self.run_async(body("3"))
        self.assertTrue((root / "aitasks/metadata/profiles/local/fast.yaml").is_file())
        self.assertIn(("Saved profile 'fast' to profiles/local/", "information"), notices)
        warnings = [m for m, sev in notices if sev == "warning"]
        self.assertEqual(len(warnings), 1, notices)
        self.assertIn("exit 3", warnings[0])
        self.assertIn("render exploded for fast", warnings[0])
        notices = self.run_async(body(None))
        self.assertEqual([m for m, sev in notices if sev == "warning"], [])

    def test_picker_fits_a_narrow_pane(self):
        root = make_project(self.tmp, extra_profiles=_EXTRA)

        async def body():
            from profile_editor import ProfilePickerScreen
            app = _Host(pick_kwargs(root, narrow=True))
            async with app.run_test(size=(40, 44)) as pilot:
                await settle(pilot)
                await pilot.press("o")
                await settle(pilot)
                picker = app.screen
                self.assertIsInstance(picker, ProfilePickerScreen)
                self.assertIn("narrow", picker.classes)
                dialog = picker.query_one("#profile_pick_dialog").region
                lst = picker.query_one("#profile_pick_list").region
                self.assertGreaterEqual(lst.x, dialog.x)
                self.assertLessEqual(lst.right, dialog.right)
                self.assertLessEqual(lst.bottom, dialog.bottom)
                self.assertGreater(lst.height, 0)

        self.run_async(body())


class LaunchChainTests(unittest.TestCase):
    """The command the host launches, run through the REAL default resolver and
    the REAL renderer, under inherited profile overrides (t2363).

    The launched stub resolves its default profile and renders it in the
    agent's own environment; the dialog's command must make that pick the
    profile the dialog showed. Runs in an isolated copy of the framework so the
    renderer writes only there.
    """

    @classmethod
    def setUpClass(cls) -> None:
        import agent_launch_utils
        cls.real_resolver = staticmethod(agent_launch_utils.resolve_dry_run_command)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="t2363_chain_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        root = self.tmp / "proj"
        shutil.copytree(REPO_ROOT / ".aitask-scripts", root / ".aitask-scripts",
                        ignore=shutil.ignore_patterns("__pycache__"), symlinks=True)
        skills = root / ".claude" / "skills"
        skills.mkdir(parents=True)
        for d in (REPO_ROOT / ".claude" / "skills").iterdir():
            if d.is_dir() and not d.name.endswith("-"):
                shutil.copytree(d, skills / d.name, symlinks=True)
        meta = root / "aitasks" / "metadata"
        (meta / "profiles" / "local").mkdir(parents=True)
        for f in (REPO_ROOT / "aitasks" / "metadata" / "profiles").glob("*.yaml"):
            shutil.copy2(f, meta / "profiles" / f.name)
        for f in (REPO_ROOT / "aitasks" / "metadata").glob("*.json"):
            shutil.copy2(f, meta / f.name)
        (meta / "project_config.yaml").write_text(_TRAIL_CONFIG)
        self.root = root
        # Capability probe, independent of the code under test.
        probe = __import__("subprocess").run(
            [str(root / ".aitask-scripts/aitask_codeagent.sh"), "--with-agent-env",
             "--dry-run", "invoke", "trail", "42"],
            capture_output=True, text=True, cwd=str(root))
        if probe.returncode != 0 or not probe.stdout.startswith("DRY_RUN:"):
            self.skipTest(f"dry-run unavailable here: {probe.stderr.strip()[:200]}")
        empty = self.tmp / "empty"
        empty.mkdir()
        user = self.tmp / "userconfig.yaml"
        user.write_text("default_profiles:\n  trail: fast\n")
        self.inherited = {"PROFILES_DIR": str(empty), "LOCAL_PROFILES_DIR": str(empty),
                          "USERCONFIG": str(user)}
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.dict(os.environ, self.inherited))
        for name, value in (
            ("is_tmux_available", lambda: False),
            ("load_tmux_defaults", lambda r: {
                "default_session": "aitasks", "default_split": "horizontal",
                "prefer_tmux": False, "git_tui": "", "syncer_autostart": False,
            }),
        ):
            stack.enter_context(mock.patch.object(acs, name, value))
        stack.enter_context(
            mock.patch.object(keybinding_registry, "_OVERRIDES_CACHE", {}))
        stack.enter_context(
            mock.patch.object(shortcuts_mixin, "_LABEL_CASE_CACHE", True))

    def _launched_command(self, picks: list[str]) -> tuple[str, str]:
        """Open the board-Trail-shaped dialog, make `picks`, Run, and return
        (full_command as a host reads it, the row's profile)."""
        caller_cmd = self.real_resolver(self.root, "trail", "42")
        self.assertTrue(caller_cmd)

        async def body():
            import agent_launch_utils
            app = _Host(trail_kwargs(
                self.root, full_command=caller_cmd,
                default_agent_string=agent_launch_utils.resolve_agent_string(
                    self.root, "trail"),
            ))
            async with app.run_test(size=(120, 40)) as pilot:
                await settle(pilot)
                screen = app.screen_obj
                for name in picks:
                    screen._on_profile_picked(name)
                    await settle(pilot)
                    self.assertEqual(screen._selected_profile, name, app.notices)
                shown = screen._selected_profile
                screen.run_terminal()
                await settle(pilot)
                self.assertEqual(app.results, ["run"])
                return screen.full_command, shown

        return asyncio.run(body())

    def _as_launched(self, command: str, argv: list[str], with_prefix: bool):
        """Run `argv` the way the launched agent would: under the inherited
        env, behind the command's own `env -u …` prefix."""
        import subprocess
        prefix: list[str] = []
        if with_prefix:
            tokens = shlex.split(command)
            self.assertEqual(tokens[0], "env")
            prefix = ["env"]
            i = 1
            while i + 1 < len(tokens) and tokens[i] == "-u":
                prefix += tokens[i:i + 2]
                i += 2
        return subprocess.run(prefix + argv, capture_output=True, text=True,
                              cwd=str(self.root))

    def _effective(self, command: str, with_prefix: bool = True) -> str:
        named = profile_flag(command)
        if named:
            return named
        res = self._as_launched(
            command, [str(self.root / ".aitask-scripts/aitask_skill_resolve_profile.sh"),
                      "trail"], with_prefix)
        return res.stdout.strip()

    def test_launched_profile_matches_the_dialog(self):
        for picks, expect_flag in (([], None), (["fast"], "fast"),
                                   (["fast", "remote"], None)):
            with self.subTest(picks=picks):
                command, shown = self._launched_command(picks)
                self.assertEqual(profile_flag(command), expect_flag, command)
                effective = self._effective(command)
                self.assertEqual(effective, shown, command)
                render = self._as_launched(command, [
                    str(self.root / ".aitask-scripts/aitask_skill_render.sh"),
                    "aitask-trail", "--profile", effective, "--agent", "claude",
                ], with_prefix=True)
                self.assertEqual(render.returncode, 0, render.stderr)
                self.assertTrue(
                    (self.root / ".claude/skills" / f"aitask-trail-{effective}-"
                     / "SKILL.md").is_file())

    def test_negative_control_without_the_env_prefix(self):
        command, shown = self._launched_command([])
        self.assertEqual(shown, "remote")
        self.assertEqual(self._effective(command, with_prefix=False), "fast")
        render = self._as_launched(command, [
            str(self.root / ".aitask-scripts/aitask_skill_render.sh"),
            "aitask-trail", "--profile", "remote", "--agent", "claude",
        ], with_prefix=False)
        self.assertNotEqual(render.returncode, 0)
        self.assertIn("not found", render.stderr)


if __name__ == "__main__":
    unittest.main()
