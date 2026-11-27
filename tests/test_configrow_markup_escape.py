"""ConfigRow draws its key and value literally (t2371).

`ConfigRow.render` used to interpolate key and value into a markup string, so a
profile value such as `[/bold]x` raised `MarkupError`. `rich.markup.escape` is
not enough under Textual's parser either: `[ on red]note` still drew as `note`
and a trailing backslash drew doubled. The row now assembles `Content` from
literal segments; trusted annotations travel in `suffix`.

Pinned here:
  - every form (wide, subordinate, compact) draws hostile keys/values verbatim;
  - for ordinary values a row WITHOUT `layer_badge` is identical to the old
    markup row in text AND style (the old render is kept below as `_old_render`,
    verbatim), including the layer colour that leaked past the never-drawn
    `[PROJECT]`/`[USER]` badge — the opt-in badge (t2380) must not move them;
  - a `layer_badge` row draws the badge literally in the layer colour, keeps
    hostile values verbatim, and wraps whole segments instead of clipping a
    long model name or the `(d to remove)` hint at 74 content columns (t2380);
  - `suffix` accepts trusted markup (str) and data-bearing `Content`;
  - the wide ProfileEditScreen and the settings Profiles tab render a hostile
    description and keep the raw value for save;
  - the Project Config `(preset: …)` annotation appears, and goes away after an
    edit to a non-preset value (no stale suffix);
  - the artifacts branch row is not double-escaped.

Run: python3 -m pytest tests/test_configrow_markup_escape.py -v
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "settings"))

from textual.app import App, ComposeResult  # noqa: E402
from textual.content import Content  # noqa: E402
from textual.geometry import Region  # noqa: E402
from textual.widgets import Input, Label  # noqa: E402

import keybinding_registry  # noqa: E402
import profile_editor as pe  # noqa: E402
from profile_editor import ConfigRow, ProfileEditScreen  # noqa: E402
from shortcuts_mixin import refresh_label_case  # noqa: E402

HOSTILE = ["[/bold]x", "[ on red]note", "trail\\", "[b]k", "\\[x]", "$key"]


def _old_render(row: ConfigRow) -> str:
    """The pre-t2371 `ConfigRow.render` body, verbatim (markup string)."""
    from rich.markup import escape
    if row.config_layer == "user":
        badge = "[#FFB86C][USER][/]"
    else:
        badge = "[#50FA7B][PROJECT][/]"
    if row.compact:
        return f"  [bold]{escape(row.key)}:[/bold]\n    {escape(row.value)}"
    pad = " " * row.extra_indent
    if row.subordinate:
        has_override = row.value not in ("(inherits project)", "(not set)", "")
        clear_hint = "  [dim](d to remove)[/dim]" if has_override else ""
        return f"      {pad}└ {badge}  {row.value}{clear_hint}"
    return f"  {pad}{badge}  [bold]{row.key}:[/bold]  {row.value}"


class _OldRow(ConfigRow):
    """Reference widget: same class/CSS as ConfigRow, old markup render."""

    def render(self):
        return _old_render(self)


def drawn(widget) -> list[str]:
    w, h = widget.outer_size
    if not w or not h:
        return []
    return [s.text.rstrip() for s in widget.render_lines(Region(0, 0, w, h))]


def drawn_segments(widget) -> list[list[tuple[str, object]]]:
    w, h = widget.outer_size
    return [[(seg.text, seg.style) for seg in strip]
            for strip in widget.render_lines(Region(0, 0, w, h))]


def _content(row: ConfigRow) -> Content:
    out = row.render()
    return out if isinstance(out, Content) else Content.from_markup(out)


class _RowHost(App):
    def __init__(self, rows) -> None:
        super().__init__()
        self._rows = rows

    def compose(self) -> ComposeResult:
        yield from self._rows


async def _settle(pilot, rounds: int = 3) -> None:
    for _ in range(rounds):
        await pilot.pause()


# Safe (markup-free) cases for the old-vs-new oracle: (kwargs, value).
_ORACLE_CASES = [
    dict(key="description", value="Minimal prompts"),
    dict(key="description", value="Minimal prompts", config_layer="user"),
    dict(key="k", value="claudecode/opus5", config_layer="user", subordinate=True),
    dict(key="k", value="(inherits project)", config_layer="user", subordinate=True),
    dict(key="brainstorm-x launch_mode", value="headless", extra_indent=4),
    dict(key="k", value="v", config_layer="user", subordinate=True, extra_indent=4),
    dict(key="default_email", value="userconfig", compact=True),
]


class RowRenderTests(unittest.TestCase):
    def run_rows(self, rows, body, size=(100, 30)):
        async def runner():
            app = _RowHost(rows)
            async with app.run_test(size=size) as pilot:
                await _settle(pilot)
                body(app)
        asyncio.run(runner())

    def test_hostile_values_draw_verbatim_in_every_form(self):
        rows = []
        for i, v in enumerate(HOSTILE):
            rows.append(ConfigRow(v, v, id=f"w{i}"))
            rows.append(ConfigRow(v, v, config_layer="user", subordinate=True,
                                  id=f"s{i}"))
            rows.append(ConfigRow(v, v, compact=True, id=f"c{i}"))

        def body(app):
            for i, v in enumerate(HOSTILE):
                wide = drawn(app.query_one(f"#w{i}"))
                self.assertEqual(wide[0], f"    {v}:  {v}", wide)
                sub = drawn(app.query_one(f"#s{i}"))
                self.assertEqual(sub[0], f"      └   {v}  (d to remove)", sub)
                comp = drawn(app.query_one(f"#c{i}"))
                self.assertEqual(comp[:2], [f"  {v}:", f"    {v}"], comp)
        self.run_rows(rows, body)

    def test_ordinary_rows_match_the_old_render_in_text_and_style(self):
        new_rows, old_rows = [], []
        for i, kw in enumerate(_ORACLE_CASES):
            new_rows.append(ConfigRow(id=f"n{i}", **kw))
            old_rows.append(_OldRow(id=f"o{i}", **kw))
        # Content level: same plain text and same span list, in order.
        for new, old in zip(new_rows, old_rows):
            want = Content.from_markup(_old_render(old))
            got = _content(new)
            self.assertEqual(got.plain, want.plain, new.id)
            self.assertEqual(list(got.spans), list(want.spans), new.id)

        def body(app):
            for i in range(len(_ORACLE_CASES)):
                new, old = app.query_one(f"#n{i}"), app.query_one(f"#o{i}")
                self.assertEqual(drawn_segments(new), drawn_segments(old),
                                 _ORACLE_CASES[i])
        self.run_rows(new_rows + old_rows, body)

    def test_control_characters_do_not_shift_styles(self):
        # A \r (or other control char) in a loaded value is stripped from the
        # drawn text; the styles after it — bold key, dim "(d to remove)" hint,
        # layer colour — must stay on the same characters as the old renderer.
        cases = [
            dict(key="k", value="op\rus", config_layer="user", subordinate=True),
            dict(key="k", value="a\x07b\rc", config_layer="user", subordinate=True,
                 extra_indent=4),
            dict(key="k\rey", value="v\rw"),
            dict(key="k\rey", value="v\rw", compact=True),
        ]
        for kw in cases:
            with self.subTest(kw=kw):
                got = _content(ConfigRow(**kw))
                want = Content.from_markup(_old_render(_OldRow(**kw)))
                self.assertEqual(got.plain, want.plain)
                self.assertEqual(list(got.spans), list(want.spans))
                if kw.get("subordinate"):
                    dim = [s for s in got.spans if s.style == "dim"]
                    self.assertEqual(got.plain[dim[0].start:dim[0].end],
                                     "(d to remove)")

    def test_str_suffix_is_trusted_markup(self):
        row = ConfigRow("k", "headless", id="r",
                        suffix="  [dim](framework default)[/dim]")
        old = _OldRow("k", "headless  [dim](framework default)[/dim]", id="o")
        got, want = _content(row), Content.from_markup(_old_render(old))
        self.assertEqual(got.plain, want.plain)
        self.assertEqual(list(got.spans), list(want.spans))
        self.assertNotIn("[dim]", got.plain)

    def test_content_suffix_carries_data_literally(self):
        for v in HOSTILE:
            suffix = Content.from_markup("  [dim](preset: $p)[/dim]", p=v)
            plain = _content(ConfigRow("k", "pytest", suffix=suffix)).plain
            self.assertEqual(plain, f"    k:  pytest  (preset: {v})")


PROJECT_COLOR, USER_COLOR = "#50FA7B", "#FFB86C"
LONG_PROJECT = "opencode/opencode_gemini_3_5_flash_lite"
LONG_USER = "opencode/opencode_muse_spark_1_3_contributor_free"


def _styles_at(content: Content, index: int) -> set[str]:
    return {str(s.style) for s in content.spans if s.start <= index < s.end}


class LayerBadgeTests(unittest.TestCase):
    """The opt-in `[PROJECT]`/`[USER]` badge (t2380)."""

    def run_rows(self, rows, body, size=(100, 30)):
        RowRenderTests.run_rows(self, rows, body, size)

    def test_badge_draws_in_every_non_compact_form(self):
        cases = [
            (dict(key="k", value="v"), "  [PROJECT]  k:  v"),
            (dict(key="k", value="v", config_layer="user"), "  [USER]  k:  v"),
            (dict(key="k", value="v", config_layer="user", subordinate=True),
             "      └ [USER]  v  (d to remove)"),
            (dict(key="k", value="(inherits project)", config_layer="user",
                  subordinate=True), "      └ [USER]  (inherits project)"),
            (dict(key="k", value="v", extra_indent=4), "      [PROJECT]  k:  v"),
            (dict(key="k", value="v", config_layer="user", subordinate=True,
                  extra_indent=4), "          └ [USER]  v  (d to remove)"),
        ]
        rows = [ConfigRow(id=f"b{i}", layer_badge=True, **kw)
                for i, (kw, _) in enumerate(cases)]

        def body(app):
            for i, (kw, want) in enumerate(cases):
                row = app.query_one(f"#b{i}")
                self.assertEqual(drawn(row), [want], kw)
                self.assertEqual(row.region.height, 1, kw)
        self.run_rows(rows, body)

    def test_badge_style_key_bold_and_hint_dim(self):
        wide = _content(ConfigRow("k", "v", layer_badge=True))
        b = wide.plain.index("[PROJECT]")
        for i in range(b, b + len("[PROJECT]")):
            self.assertIn(PROJECT_COLOR, _styles_at(wide, i))
        k = wide.plain.index("k:")
        self.assertIn("bold", _styles_at(wide, k))
        self.assertIn(PROJECT_COLOR, _styles_at(wide, wide.plain.index("v")))
        self.assertEqual(_styles_at(wide, 0), set())  # prefix stays unstyled

        sub = _content(ConfigRow("k", "op\rus", config_layer="user",
                                 subordinate=True, layer_badge=True))
        self.assertEqual(sub.plain, "      └ [USER]  opus  (d to remove)")
        u = sub.plain.index("[USER]")
        for i in range(u, u + len("[USER]")):
            self.assertIn(USER_COLOR, _styles_at(sub, i))
        dim = [s for s in sub.spans if s.style == "dim"]
        self.assertEqual(len(dim), 1)
        self.assertEqual(sub.plain[dim[0].start:dim[0].end], "(d to remove)")

    def test_hostile_values_beside_the_badge_draw_verbatim(self):
        values = HOSTILE + ["[USER]", "[/]", "[PROJECT]"]
        rows = []
        for i, v in enumerate(values):
            rows.append(ConfigRow(v, v, id=f"w{i}", layer_badge=True))
            rows.append(ConfigRow(v, v, config_layer="user", subordinate=True,
                                  id=f"s{i}", layer_badge=True))

        def body(app):
            for i, v in enumerate(values):
                self.assertEqual(drawn(app.query_one(f"#w{i}")),
                                 [f"  [PROJECT]  {v}:  {v}"])
                self.assertEqual(drawn(app.query_one(f"#s{i}")),
                                 [f"      └ [USER]  {v}  (d to remove)"])
        self.run_rows(rows, body)

    def test_compact_rows_never_draw_the_badge(self):
        row = ConfigRow("default_email", "userconfig", compact=True,
                        layer_badge=True)
        want = Content.from_markup(_old_render(_OldRow(
            "default_email", "userconfig", compact=True)))
        got = _content(row)
        self.assertEqual(got.plain, want.plain)
        self.assertEqual(list(got.spans), list(want.spans))

    def test_long_rows_wrap_whole_segments_at_74_columns(self):
        rows = [
            ConfigRow("brainstorm-module_decomposer", LONG_PROJECT, id="p",
                      layer_badge=True),
            ConfigRow("pick", LONG_USER, config_layer="user", subordinate=True,
                      id="u", layer_badge=True),
            ConfigRow("pick", "claudecode/opus5_5", id="f", layer_badge=True,
                      suffix=" [dim][96 (9 runs)][/dim]"),
        ]

        def body(app):
            self.assertEqual(drawn(app.query_one("#p")), [
                "  [PROJECT]  brainstorm-module_decomposer:",
                f"             {LONG_PROJECT}",
            ])
            self.assertEqual(drawn(app.query_one("#u")), [
                f"      └ [USER]  {LONG_USER}",
                "                (d to remove)",
            ])
            fits = app.query_one("#f")
            self.assertEqual(fits.region.height, 1)
            self.assertEqual(drawn(fits),
                             ["  [PROJECT]  pick:  claudecode/opus5_5 [96 (9 runs)]"])
        self.run_rows(rows, body, size=(74, 30))

    def test_continuation_indent_shrinks_to_keep_a_segment_whole(self):
        # 64 content cells (a 70-column Settings): the 16-cell indent plus the
        # 49-cell name would be 65, so Textual would split the name and push
        # the hint below the measured height. The indent shrinks to 15.
        row = ConfigRow("pick", LONG_USER, config_layer="user",
                        subordinate=True, id="u", layer_badge=True)

        def body(app):
            u = app.query_one("#u")
            self.assertEqual(drawn(u), [
                "      └ [USER]",
                f"               {LONG_USER}",
                "                (d to remove)",
            ])
            self.assertEqual(u.region.height, 3)
        self.run_rows([row], body, size=(64, 30))

    def test_segment_wider_than_the_row_clips_without_hidden_lines(self):
        # 38 cells: the name cannot fit on any line, so it is clipped at the
        # edge (nowrap) instead of adding a line the height did not count, and
        # the hint after it stays visible.
        row = ConfigRow("pick", LONG_USER, config_layer="user",
                        subordinate=True, id="u", layer_badge=True)

        def body(app):
            u = app.query_one("#u")
            self.assertEqual(drawn(u), [
                "      └ [USER]",
                LONG_USER[:38],
                "                (d to remove)",
            ])
            self.assertEqual(u.region.height, len(u._badge_lines(38)))
            # A too-wide segment WITH spaces is clipped too (nowrap), never
            # word-wrapped onto a line the height did not count.
            s = app.query_one("#s")
            self.assertEqual(drawn(s), [
                "  [PROJECT]  pick:  claudecode/opus5_5",
                ("word " * 10).strip()[:38],
            ])
            self.assertEqual(s.region.height, 2)
        spaced = ConfigRow("pick", "claudecode/opus5_5", id="s",
                           layer_badge=True,
                           suffix=" [dim]" + ("word " * 10).strip() + "[/dim]")
        self.run_rows([row, spaced], body, size=(38, 30))

    def test_key_moves_whole_to_a_continuation_line(self):
        # 38 cells (a 44-column Settings): "  [PROJECT]  " + the 29-cell key is
        # 42, so the key must not ride on line 1 with the badge, where nowrap
        # would clip it; it moves whole, as the value does.
        row = ConfigRow("brainstorm-module_decomposer", LONG_PROJECT, id="p",
                        layer_badge=True)

        def body(app):
            p = app.query_one("#p")
            self.assertEqual(drawn(p), [
                "  [PROJECT]",
                "         brainstorm-module_decomposer:",
                LONG_PROJECT[:38],  # 39 cells: wider than the row, clipped
            ])
            self.assertEqual(p.region.height, 3)
            key_line = p._badge_lines(38)[1]
            k = key_line.plain.index("brainstorm")
            self.assertIn("bold", _styles_at(key_line, k))
            self.assertIn(PROJECT_COLOR, _styles_at(key_line, k))
        self.run_rows([row], body, size=(38, 30))

    def test_continuation_lines_keep_styles(self):
        row = ConfigRow("pick", LONG_USER, config_layer="user", subordinate=True,
                        layer_badge=True)
        first, cont = row._badge_lines(74)
        self.assertEqual(cont.plain, "                (d to remove)")
        self.assertEqual(_styles_at(cont, 0), set())  # indent unstyled
        h = cont.plain.index("(")
        self.assertEqual(_styles_at(cont, h), {USER_COLOR, "dim"})
        dim = [s for s in cont.spans if s.style == "dim"]
        self.assertEqual(cont.plain[dim[0].start:dim[0].end], "(d to remove)")
        self.assertIn(USER_COLOR, _styles_at(first, first.plain.index("opencode")))


class _ProfileHost(App):
    def __init__(self, data: dict) -> None:
        super().__init__()
        self.data = data
        self.saved: list[dict] = []

    def compose(self) -> ComposeResult:
        yield Label("host")

    def on_mount(self) -> None:
        self.push_screen(ProfileEditScreen(
            dict(self.data),
            on_save_persistent=self.saved.append,
            on_save_one_shot=lambda d: None,
            title="Edit Profile: p",
            narrow=False,
        ))


class ProfileEditScreenTests(unittest.TestCase):
    def test_wide_editor_draws_hostile_description(self):
        async def runner(value):
            app = _ProfileHost({"name": "p", "description": value})
            async with app.run_test(size=(120, 44)) as pilot:
                await _settle(pilot, 4)
                screen = app.screen
                row = screen.query_one("#profile_str_description__modal", ConfigRow)
                row.scroll_visible(animate=False)
                await _settle(pilot, 2)
                # strip(): the modal's CSS pads the row by one column.
                self.assertEqual(drawn(row)[0].strip(), f"description:  {value}")
                data, errors = pe.collect_profile_values(
                    screen.query_one, {"name": "p"}, id_prefix="modal")
                self.assertEqual(errors, [])
                self.assertEqual(data.get("description"), value)
        for value in HOSTILE:
            with self.subTest(value=value):
                asyncio.run(runner(value))


class _SettingsFixture(unittest.TestCase):
    CONFIG = "codeagent_coauthor_domain: example.io\n"

    def setUp(self) -> None:
        keybinding_registry._reset_for_tests()
        refresh_label_case()
        self._prev_cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.meta = self.root / "aitasks" / "metadata"
        (self.meta / "profiles").mkdir(parents=True, exist_ok=True)
        (self.meta / "userconfig.yaml").write_text(
            "email: tester@example.com\n", encoding="utf-8")
        (self.meta / "project_config.yaml").write_text(self.CONFIG, encoding="utf-8")
        os.chdir(self.root)

    def tearDown(self) -> None:
        os.chdir(self._prev_cwd)
        self._tmp.cleanup()
        keybinding_registry._reset_for_tests()
        refresh_label_case()

    def run_settings(self, body):
        from settings_app import SettingsApp

        async def runner():
            app = SettingsApp()
            async with app.run_test(size=(140, 45)) as pilot:
                await _settle(pilot)
                await body(app, pilot)
        asyncio.run(runner())


class SettingsProfilesTabTests(_SettingsFixture):
    def test_hostile_description_renders_and_stays_raw(self):
        (self.meta / "profiles" / "p.yaml").write_text(
            'name: p\ndescription: "[/bold]x"\n', encoding="utf-8")

        async def body(app, pilot):
            await pilot.press("p")
            await _settle(pilot, 4)
            rows = [r for r in app.query_one("#profiles_content").query(ConfigRow)
                    if r.row_key == "description"]
            self.assertEqual(len(rows), 1)
            row = rows[0]
            row.scroll_visible(animate=False)
            await _settle(pilot, 2)
            self.assertEqual(row.value, "[/bold]x")
            self.assertIn("description:  [/bold]x", drawn(row)[0])
        self.run_settings(body)


class ProjectConfigPresetTests(_SettingsFixture):
    CONFIG = "test_command:\n  - pytest\n"

    def test_preset_annotation_appears_and_clears_after_edit(self):
        async def body(app, pilot):
            rows = [r for r in app.query_one("#project_content").query(ConfigRow)
                    if r.row_key == "test_command"]
            self.assertEqual(len(rows), 1)
            row = rows[0]
            await pilot.press("c")  # Project Config tab
            await _settle(pilot)
            row.scroll_visible(animate=False)
            await _settle(pilot, 2)
            line = " ".join(drawn(row))
            self.assertIn("(preset: Python (pytest))", line)
            self.assertNotIn("[dim]", line)

            app._editing_project_row_id = row.id
            app._handle_project_config_edit(
                {"key": "test_command", "value": "make check"})
            await _settle(pilot, 2)
            line = " ".join(drawn(row))
            self.assertIn("make check", line)
            self.assertNotIn("(preset:", line)
        self.run_settings(body)


class ArtifactsBranchTests(_SettingsFixture):
    CONFIG = 'artifacts:\n  backends:\n    gitbranch:\n      branch: "a[b]"\n'

    def test_loaded_branch_is_not_double_escaped(self):
        async def body(app, pilot):
            await pilot.press("k")
            await _settle(pilot)
            _field, row = app._artifacts_widgets()
            row.scroll_visible(animate=False)
            await _settle(pilot, 2)
            self.assertEqual(row.raw_value, "a[b]")
            line = drawn(row)[0]
            self.assertIn("gitbranch branch:  a[b]", line)
            self.assertNotIn("\\", line)
        self.run_settings(body)

    def test_edited_branch_redraws_plainly(self):
        from settings_app import EditArtifactBranchScreen

        async def body(app, pilot):
            await pilot.press("k")
            await _settle(pilot)
            _field, row = app._artifacts_widgets()
            row.focus()
            await _settle(pilot)
            await pilot.press("enter")
            await _settle(pilot)
            self.assertIsInstance(app.screen, EditArtifactBranchScreen)
            app.screen.query_one("#edit_branch_input", Input).value = "my-store"
            await pilot.press("enter")
            await _settle(pilot)
            self.assertNotIsInstance(app.screen, EditArtifactBranchScreen)
            self.assertEqual(row.raw_value, "my-store")
            line = drawn(row)[0]
            self.assertIn("gitbranch branch:  my-store", line)
            self.assertNotIn("\\", line)
        self.run_settings(body)


if __name__ == "__main__":
    unittest.main()
