#!/usr/bin/env python3
"""Behavioural pins for the sitrep TUI's read views (`ait sitrep tui`, t2211_1).

The fixture store is built ONCE per run through the REAL writer
(`aitask_sitrep_todo.sh` add / set-state / dismiss / retain / retain-raw /
retain-case / upsert-context / situation / qa) inside a scratch git repository,
then copied per test. The writer runs with ``cwd=<root>`` and without
``AITASK_SITREP_DIR`` -- the TUI reads ``<canonical root>/.aitask-sitrep``,
the location every read-side consumer uses.

Groups worth naming:

``PointerTests``
    Store text is agent-written, so the followers re-validate every pointer.
    The symlink-escape refusal carries a negative control: with the realpath
    containment patched out, the same assertion must fail.

``AgeTests`` / ``AgeRefreshTests``
    The store grammar accepts timestamps that are no calendar date
    (``2026-02-31T12:00:00Z``), and the clock seam is syntax-checked only, so
    rendering must never raise; an idle store must still age its labels on the
    poll tick, without reparsing.

``ScrollTests``
    Detail and Q&A-entry screens split a focusable text pane from the links
    list; a long context and a long Q&A body are both readable to the end, and
    the last link reachable, with keys only, in a 100x16 pane.

Run: python3 -m unittest tests.test_sitrep_tui_app
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / ".aitask-scripts"
for _p in (str(SCRIPTS), str(SCRIPTS / "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sitrep_corpus as C  # noqa: E402
import sitrep_direction as SD  # noqa: E402
import sitrep_harvest as H  # noqa: E402
import sitrep_todo as st  # noqa: E402
from sitrep_tui import sitrep_tui_app as appmod  # noqa: E402
from sitrep_tui import sitrep_tui_directions as dirs  # noqa: E402
from sitrep_tui import sitrep_tui_model as model  # noqa: E402
from sitrep_tui import sitrep_tui_widgets as widgets  # noqa: E402
from textual.content import Content  # noqa: E402
from textual.geometry import Region  # noqa: E402
from textual.widgets import OptionList, Static, TextArea  # noqa: E402

WRITER = SCRIPTS / "aitask_sitrep_todo.sh"
SITREP_SH = SCRIPTS / "aitask_sitrep.sh"
NOW = "2026-11-05T12:00:00Z"
HOSTILE = "[bold]x[/] $x [link=y]z"
IMPOSSIBLE = "2026-02-31T12:00:00Z"
SIZE = (100, 16)


@unittest.skipUnless(os.name == "posix", "POSIX terminal driver")
class TerminalSizeTests(unittest.TestCase):
    def setUp(self):
        from textual.app import App
        from textual.drivers.linux_driver import LinuxDriver

        self.linux_driver = LinuxDriver
        self.app = object.__new__(appmod.SitrepTuiApp)
        with mock.patch.object(App, "get_driver_class", return_value=LinuxDriver):
            driver_class = self.app.get_driver_class()
        # Size detection needs no signal handlers or event loop.
        self.driver = object.__new__(driver_class)

    def test_output_terminal_is_measured_again_after_resize(self):
        with mock.patch.object(os, "get_terminal_size",
                               side_effect=[(99, 16), (117, 21)]) as measure:
            self.assertEqual(self.driver._get_terminal_size(), (99, 16))
            self.assertEqual(self.driver._get_terminal_size(), (117, 21))
            self.assertEqual(measure.call_args_list, [mock.call(2), mock.call(2)])

    def test_unavailable_or_empty_output_uses_input_terminal(self):
        for invalid in (OSError("no tty"), (0, 16), (99, 0)):
            with self.subTest(invalid=invalid), mock.patch.object(
                    os, "get_terminal_size", side_effect=[invalid, (99, 16)]) as measure:
                self.assertEqual(self.driver._get_terminal_size(), (99, 16))
                self.assertEqual(measure.call_args_list, [mock.call(2), mock.call(0)])

    def test_no_usable_terminal_uses_textual_fallback(self):
        with mock.patch.object(os, "get_terminal_size", side_effect=OSError("no tty")), \
                mock.patch.object(self.linux_driver, "_get_terminal_size",
                                  return_value=(80, 24)) as fallback:
            self.assertEqual(self.driver._get_terminal_size(), (80, 24))
            fallback.assert_called_once_with()

    def test_custom_driver_is_preserved(self):
        from textual.app import App

        class CustomDriver(self.linux_driver):
            pass

        with mock.patch.object(App, "get_driver_class", return_value=CustomDriver):
            self.assertIs(self.app.get_driver_class(), CustomDriver)


def _env(now: str = NOW) -> dict:
    env = dict(os.environ)
    env.pop("AITASK_SITREP_DIR", None)
    env["AITASK_SITREP_NOW"] = now
    env["AIT_SKIP_TERMINAL_CHECK"] = "1"
    return env


def writer(root, *args, stdin: str = "", now: str = NOW) -> str:
    p = subprocess.run([str(WRITER), *args], cwd=str(root), input=stdin,
                       capture_output=True, text=True, env=_env(now), timeout=60)
    if p.returncode != 0:
        raise AssertionError(f"writer {args} exit {p.returncode}: {p.stdout}{p.stderr}")
    return p.stdout.strip()


def _git(root, *args) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def _ptr(out: str, prefix: str) -> str:
    line = next(ln for ln in out.splitlines() if ln.startswith(prefix))
    return line[len(prefix):]


def _added(out: str) -> int:
    return int(_ptr(out, "ADDED:c"))


def _context(background: str, sources: list, related: str = "", direction: str = "") -> str:
    lines = [f"- background: {background}", "- origin: agent=agent-pick-10 date=2026-11-01"]
    if direction:
        lines.append(f"- direction: {direction}")
    if sources:
        lines.append("- sources:")
        lines.extend(f"  - {t}: {p}" for t, p in sources)
    if related:
        lines.append(f"- related: {related}")
    return "\n".join(lines) + "\n"


def build_fixture(base: Path) -> dict:
    """The scratch repo + store. Returns the facts the tests assert against."""
    root = base / "repo"
    outside = base / "outside"
    (root / "aitasks").mkdir(parents=True)
    (root / "aiplans").mkdir()
    (root / "docs").mkdir()
    outside.mkdir()
    (root / "aitasks" / "t10_demo.md").write_text("# t10 demo task\nbody\n")
    (root / "aiplans" / "p10_demo.md").write_text("# p10 demo plan\n")
    (root / "docs" / "notes.md").write_text("".join(f"note line {i}\n" for i in range(1, 6)))
    (root / "aitasks" / "t11_hostile.md").write_text(
        f"---\nstatus: Ready\nlabels: [sitrep]\n---\n# Hostile task\n\n{HOSTILE}\n")
    (outside / "secret.txt").write_text("SECRET OUTSIDE THE REPO\n")
    os.symlink(outside / "secret.txt", root / "escape.md")
    _git(root, "init", "-q")
    _git(root, "-c", "user.email=t@example.com", "-c", "user.name=t", "add", "-A")
    _git(root, "-c", "user.email=t@example.com", "-c", "user.name=t",
         "commit", "-qm", "fixture")
    sha = _git(root, "rev-parse", "HEAD")

    passage = _ptr(writer(root, "retain", stdin="line one\nline two\nline three\n"),
                   "RETAINED:")
    raw_out = _ptr(writer(root, "retain-raw", stdin="raw agent output\nmore\n"),
                   "RETAINED_RAW:")
    raw_rel, raw_sha, _n = raw_out.split("|")
    origin = (f"{st.CASE_ORIGIN_HEADER}\ninput={raw_rel}\ninput_sha256={raw_sha}\n")
    writer(root, "retain-case", stdin=origin)
    origin_ptr = _ptr(writer(root, "retain", stdin=origin), "RETAINED:")
    analysis = C.render_analysis("ab" * 8, "cases/x.txt", "review",
                                 [H.Reason("banner_unparsed", "L6", 6, 6)], [], [])
    writer(root, "retain-case", stdin=analysis)
    analysis_ptr = _ptr(writer(root, "retain", stdin=analysis), "RETAINED:")

    ids = {}
    ids["task"] = _added(writer(root, "add", "--kind", "task", "--title", "Harvest parser",
                                "--ref", "t10", "--group", "now"))
    ids["push"] = _added(writer(root, "add", "--kind", "action", "--title", "Push main",
                                "--group", "now", "--derived", "agent"))
    ids["question"] = _added(writer(root, "add", "--kind", "question", "--title",
                                    "Should refresh run?", "--group", "waiting",
                                    "--state", "unknown"))
    ids["watch"] = _added(writer(root, "add", "--kind", "watch", "--title", "CI on sitrep",
                                 "--group", "next"))
    ids["dismissed"] = _added(writer(root, "add", "--kind", "task", "--title",
                                     "Old follow-up", "--group", "next"))
    writer(root, "dismiss", f"c{ids['dismissed']}", "--outcome", "user: duplicate")
    ids["done"] = _added(writer(root, "add", "--kind", "action", "--title", "Deployed",
                                "--group", "next"))
    writer(root, "set-state", f"c{ids['done']}", "done", "--checked-at",
           "2026-11-05T09:00:00Z", "--outcome", "pushed and deployed")
    ids["review"] = _added(writer(root, "add", "--kind", "question", "--title",
                                  "Analyze unparsed agent output", "--group", "now"))
    ids["hostile"] = _added(writer(root, "add", "--kind", "task", "--title", HOSTILE,
                                   "--group", "next"))
    ids["baddate"] = _added(writer(root, "add", "--kind", "watch", "--title", "Odd clock",
                                   "--group", "waiting"))
    writer(root, "set-state", f"c{ids['baddate']}", "open", "--checked-at", IMPOSSIBLE)
    ids["long"] = _added(writer(root, "add", "--kind", "task", "--title",
                                "Long context " + "with a title wider than the pane " * 4,
                                "--group", "next"))

    c1_sources = [
        ("task", "aitasks/t10_demo.md"), ("plan", "aiplans/p10_demo.md"),
        ("file", "docs/notes.md#L3"), ("capture", passage), ("commit", sha),
        ("url", "https://example.com/x"), ("file", "escape.md"),
    ]
    writer(root, "upsert-context", f"c{ids['task']}", stdin=_context(
        "Turns finished-agent output into items.", c1_sources,
        related=f"c{ids['question']}, c{ids['push']}", direction="sitrep"))
    writer(root, "upsert-context", f"c{ids['review']}", stdin=_context(
        "An unparsed capture kept for review.",
        [("capture", passage), ("capture", origin_ptr), ("capture", analysis_ptr)]))
    long_sources = [("file", f"docs/notes.md#L{i}") for i in range(1, 51)]
    writer(root, "upsert-context", f"c{ids['long']}", stdin=_context(
        "Long background. " * 22, long_sources))
    # t2211_8: the shapes the "What to do" mapping and the plain source labels
    # distinguish. Retained BANNER / KEY files are what harvest keeps for a
    # finished run beside its closing message.
    banner = _ptr(writer(root, "retain", stdin=f"{H.BANNER_FILE_HEADER}\nkind=complete\n"
                                                "task=t10\n"), "RETAINED:")
    key_complete = _ptr(writer(root, "retain", stdin=f"{H.KEY_COMPLETE_HEADER}\n"
                                                     "task=t10\n"), "RETAINED:")
    key_run = _ptr(writer(root, "retain", stdin=f"{H.KEY_RUN_HEADER}\nrun=1\n"),
                   "RETAINED:")
    ids["triage"] = _added(writer(root, "add", "--kind", "question", "--title",
                                  "Triage wrap-up of t10 demo: turn its closing notes "
                                  "into action/watch items", "--group", "now"))
    writer(root, "upsert-context", f"c{ids['triage']}", stdin=_context(
        "Closing message and banner of the t10 run.",
        [("capture", passage), ("capture", banner), ("capture", key_complete),
         ("capture", key_run), ("task", "aitasks/t10_demo.md"),
         ("plan", "aiplans/p10_demo.md"), ("commit", sha)]))
    ids["pushref"] = _added(writer(root, "add", "--kind", "action", "--title",
                                   "Push the fixture commit", "--ref", f"push:main@{sha}",
                                   "--group", "next", "--derived", "agent"))
    ids["xref"] = _added(writer(root, "add", "--kind", "task", "--title",
                                "other#7 shared fix", "--ref", "other#7", "--group", "next"))
    ids["trailwatch"] = _added(writer(root, "add", "--kind", "watch", "--title",
                                      "Trail wave 2", "--group", "waiting"))
    writer(root, "upsert-context", f"c{ids['trailwatch']}", stdin=_context(
        "Watches a trail.", [("trail", "art:trail-demo")]))
    ids["unknowntask"] = _added(writer(root, "add", "--kind", "task", "--title",
                                       "t20 recheck", "--ref", "t20", "--group", "waiting",
                                       "--state", "unknown"))
    for status in ("Ready", "Postponed", "Implementing"):
        num = _added(writer(root, "add", "--kind", "task", "--title",
                            f"t1{len(status)} {status.lower()} task",
                            "--ref", f"t1{len(status)}", "--group", "next"))
        writer(root, "set-state", f"c{num}", "open", "--checked-at",
               "2026-11-05T11:55:00Z", "--outcome", f"status: {status}")
        ids[f"status_{status.lower()}"] = num
    writer(root, "upsert-context", f"c{ids['hostile']}", stdin=_context(
        "A hostile item.", [("task", "aitasks/t11_hostile.md")]))
    writer(root, "situation", "sitrep", stdin="Harvest is next.\n")
    writer(root, "situation", "board", stdin="Board work is idle.\n")
    writer(root, "qa", "--items", f"c{ids['task']}",
           stdin="Q: why harvest first?\nA: refresh needs its items.\n",
           now="2026-11-05T11:00:00Z")
    writer(root, "qa", "--items", f"c{ids['question']},c{ids['task']}",
           stdin="".join(f"answer line {i} of a long answer\n" for i in range(1, 61)),
           now="2026-11-05T12:00:00Z")
    return {"ids": ids, "sha": sha, "passage": passage, "origin_ptr": origin_ptr,
            "banner": banner, "keys": (key_complete, key_run),
            "analysis_ptr": analysis_ptr, "raw_rel": raw_rel, "raw_sha": raw_sha}


# -- directions (t2335_5): writer-built direction fixtures ---------------------------

REFRESH = SCRIPTS / "aitask_sitrep_refresh.sh"


def item_rev(root, num: int) -> int:
    line = next(ln for ln in writer(root, "list").splitlines()
                if ln.startswith(f"ITEM:c{num}|"))
    return int(line.split("|")[1])


def dir_state(root, slug: str) -> tuple:
    """``(rev, stamp)`` of ``slug`` as the ``directions`` verb prints it
    (rev 0 for a direction with no block)."""
    line = next(ln for ln in writer(root, "directions", slug).splitlines()
                if ln.startswith(f"DIRECTION:{slug}|"))
    fields = line.split("|")
    return (0 if fields[1] == "-" else int(fields[1])), fields[2]


def assign(root, slug: str, *nums: int) -> None:
    writer(root, "direction-assign", "--batch",
           stdin="".join(f"c{n}|{item_rev(root, n)}|{slug}\n" for n in nums))


def direction_set(root, slug: str, *args: str, stdin: str = "") -> None:
    rev, _stamp = dir_state(root, slug)
    writer(root, "direction-set", slug, "--expect-rev", str(rev) if rev else "absent",
           *args, stdin=stdin)


def summarise(root, slug: str, summary: str, members: str = "=", trails: str = "=",
              nxt: str = "=") -> None:
    """Save ``summary`` with a real retained baseline (the refresh's
    ``snapshot`` verb), as ``>d`` saves one."""
    p = subprocess.run([str(REFRESH), "snapshot", "--root", str(root)], cwd=str(root),
                       input=f"{slug}|{members}|{trails}|{nxt}\n", capture_output=True,
                       text=True, env=_env(), timeout=120)
    line = next(ln for ln in p.stdout.splitlines() if ln.startswith(f"SNAPSHOT:{slug}|"))
    digest = line.split("|")[1]
    direction_set(root, slug, "--summary-file", "-", "--digest", digest,
                  stdin=summary + "\n")


def set_freshness(root, slug: str, freshness: str, checked_at: str, drift: str = "") -> None:
    rev, stamp = dir_state(root, slug)
    writer(root, "direction-freshness", "--batch",
           stdin=f"{slug}|{rev}|{stamp}|{freshness}|{checked_at}|{drift}\n")


def rank(root, *slugs: str) -> None:
    current = [ln.split("|")[0][len("DIRECTION:"):]
               for ln in writer(root, "directions").splitlines()
               if ln.startswith("DIRECTION:") and ln.split("|")[3] != "-"]
    lines = []
    for slug in slugs:
        rev, _ = dir_state(root, slug)
        lines.append(f"{slug}|{rev if rev else 'absent'}\n")
    writer(root, "direction-rank", "--expect-ranked", ",".join(current) or "-",
           stdin="".join(lines))


def add_directions(root) -> dict:
    """The directions world on top of the base fixture (which already has
    `sitrep` -- a block and one member -- and `board` -- situation only):

    * ``alpha`` rank 1, "Alpha work", trail art:trail-demo, next t30, members
      in all three groups (t30 now, Mobile#42 next, aitasks#t12_3 waiting),
      a real summary, ``current``;
    * ``beta`` rank 2, no title, no trail, one member (t31), ``stale`` with
      ``task_archived:3:t2298+t2299``;
    * ``gamma`` a member (t32) and NO block: no record.
    """
    ids = {}
    ids["a_now"] = _added(writer(root, "add", "--kind", "task", "--title", "Alpha now",
                                 "--ref", "t30", "--group", "now"))
    ids["a_next"] = _added(writer(root, "add", "--kind", "task", "--title", "Alpha next",
                                  "--ref", "Mobile#42", "--group", "next"))
    ids["a_wait"] = _added(writer(root, "add", "--kind", "task", "--title", "Alpha wait",
                                  "--ref", "aitasks#t12_3", "--group", "waiting"))
    ids["b_one"] = _added(writer(root, "add", "--kind", "task", "--title", "Beta one",
                                 "--ref", "t31", "--group", "next"))
    ids["g_one"] = _added(writer(root, "add", "--kind", "task", "--title", "Gamma one",
                                 "--ref", "t32", "--group", "now"))
    assign(root, "alpha", ids["a_now"], ids["a_next"], ids["a_wait"])
    assign(root, "beta", ids["b_one"])
    assign(root, "gamma", ids["g_one"])
    direction_set(root, "alpha", "--title", "Alpha work", "--trails", "art:trail-demo",
                  "--next", "t30")
    direction_set(root, "beta", "--next", "c%d" % ids["b_one"])
    rank(root, "alpha", "beta")
    summarise(root, "alpha", "Alpha is on track; t30 lands next.")
    set_freshness(root, "alpha", "current", "2026-11-05T11:00:00Z")
    set_freshness(root, "beta", "stale", "2026-11-05T10:00:00Z", "task_archived:3:t2298+t2299")
    return ids


#: The directions order `add_directions` gives: ranked, then unranked by slug.
DIRECTIONS_ORDER = ["alpha", "beta", "board", "gamma", "sitrep"]


class _Fixture:
    _template: "tempfile.TemporaryDirectory | None" = None
    facts: dict = {}

    @classmethod
    def template(cls) -> Path:
        if _Fixture._template is None:
            _Fixture._template = tempfile.TemporaryDirectory(prefix="sitrep_tui_fx_")
            _Fixture.facts = build_fixture(Path(_Fixture._template.name))
        return Path(_Fixture._template.name)


class _DirFixture:
    """The base fixture plus ``add_directions``, built once (t2335_5)."""
    _template: "tempfile.TemporaryDirectory | None" = None
    ids: dict = {}

    @classmethod
    def template(cls) -> Path:
        if cls._template is None:
            cls._template = tempfile.TemporaryDirectory(prefix="sitrep_tui_dirfx_")
            shutil.copytree(_Fixture.template(), cls._template.name, symlinks=True,
                            dirs_exist_ok=True)
            cls.ids = add_directions(Path(cls._template.name) / "repo")
        return Path(cls._template.name)


def setUpModule():  # noqa: N802
    _Fixture.template()


def cleanup_fixtures() -> None:
    """Remove the built templates AND forget them, so a later module (the
    request and trail suites reuse ``_DirFixture``) rebuilds instead of
    copying a deleted directory (t2335_5 review)."""
    for cls in (_DirFixture, _Fixture):
        if cls._template is not None:
            cls._template.cleanup()
            cls._template = None
    _Fixture.facts = {}
    _DirFixture.ids = {}


def tearDownModule():  # noqa: N802
    cleanup_fixtures()


class _Case:
    """Per-test copy of the fixture (symlinks kept as symlinks)."""

    def make_copy(self, template: "Path | None" = None) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="sitrep_tui_")
        base = Path(self._tmp.name)
        shutil.copytree(template or _Fixture.template(), base, symlinks=True,
                        dirs_exist_ok=True)
        # The escape symlink points at the TEMPLATE's outside/ -- re-point it
        # at this copy's so each test is self-contained.
        link = base / "repo" / "escape.md"
        link.unlink()
        os.symlink(base / "outside" / "secret.txt", link)
        self.root = str(base / "repo")
        self.store_dir = os.path.join(self.root, ".aitask-sitrep")
        self.ids = _Fixture.facts["ids"]
        self.facts = _Fixture.facts

    def drop_copy(self) -> None:
        self._tmp.cleanup()


# -- the model -------------------------------------------------------------------

class SnapshotTests(_Case, unittest.TestCase):
    def setUp(self):
        self.make_copy()
        self.addCleanup(self.drop_copy)

    def test_groups_hide_closed_slots_until_asked(self):
        snap = model.load_snapshot(self.store_dir)
        self.assertEqual(snap.todo_error, "")
        slots = [s for s, _h, _i in model.group_items(snap.store, False)]
        self.assertEqual(slots, ["now", "next", "waiting"])
        groups = {s: [it.num for it in items]
                  for s, _h, items in model.group_items(snap.store, True)}
        self.assertEqual(groups["done"], [self.ids["done"]])
        self.assertEqual(groups["dismissed"], [self.ids["dismissed"]])
        self.assertIn(self.ids["task"], groups["now"])

    def test_unchanged_digest_skips_the_parse(self):
        snap = model.load_snapshot(self.store_dir)
        with mock.patch.object(st, "parse_todo", wraps=st.parse_todo) as spy:
            self.assertIsNone(model.load_snapshot(self.store_dir, snap.digest))
            self.assertEqual(spy.call_count, 0)
            writer(self.root, "add", "--kind", "task", "--title", "New", "--group", "now")
            again = model.load_snapshot(self.store_dir, snap.digest)
            self.assertEqual(spy.call_count, 1)
        self.assertIsNotNone(again)
        self.assertEqual(len(again.store.items), len(snap.store.items) + 1)

    def test_a_damaged_todo_is_an_error_string_not_an_exception(self):
        Path(self.store_dir, "todo.md").write_text("garbage\n")
        snap = model.load_snapshot(self.store_dir)
        self.assertIsNone(snap.store)
        self.assertIn("todo.md", snap.todo_error)
        self.assertIsNotNone(snap.qa)

    def test_a_never_initialized_store_is_empty(self):
        snap = model.load_snapshot(os.path.join(self.root, "no-store-here"))
        self.assertEqual((snap.todo_error, snap.qa_error), ("", ""))
        self.assertEqual(snap.store.items, {})
        self.assertEqual(snap.qa.entries, [])

    def test_qa_newest_first_and_backlinks(self):
        snap = model.load_snapshot(self.store_dir)
        order = [e.ts for _i, e in model.qa_newest_first(snap.qa)]
        self.assertEqual(order, ["2026-11-05T12:00:00Z", "2026-11-05T11:00:00Z"])
        back = [e.ts for _i, e in model.qa_backlinks(snap.qa, self.ids["question"])]
        self.assertEqual(back, ["2026-11-05T12:00:00Z"])
        self.assertEqual(model.referenced_by(snap.store, self.ids["question"]),
                         [self.ids["task"]])


def _item(**kw) -> st.Item:
    base = dict(num=900, rev=1, kind="question", state="open", group="now",
                checked_at="never", ref="", derived="agent", outcome="", title="T")
    base.update(kw)
    return st.Item(**base)


class NextStepTests(_Case, unittest.TestCase):
    """The ONE kind/state -> "What to do" + "How" table (t2211_8), per row,
    through the real fixture store and the refresh's own target rule."""

    def setUp(self):
        self.make_copy()
        self.addCleanup(self.drop_copy)
        self.store = model.load_snapshot(self.store_dir).store
        self.checks = model.refresh_checks(self.store)

    def step(self, name: str) -> model.NextStep:
        num = self.ids[name]
        return model.next_step(self.store.items[num], self.checks.get(num))

    def cid(self, name: str) -> str:
        return f"c{self.ids[name]}"

    def test_every_row_of_the_table(self):
        sha = self.facts["sha"]
        cases = {
            "triage": ("triage", "Triage t10's wrap-up: decide which closing notes "
                                 "become actions or watches", [">t"]),
            "review": ("review", "Review unparsed agent output", [">t"]),
            "task": ("pick", "Pick t10: Harvest parser",
                     ["Press  p  to launch  /aitask-pick 10 ", "  b  to show it in the board"]),
            "xref": ("pick_xref", "Pick other#7: shared fix",
                     ["project other", "/aitask-pick 7 "]),
            "hostile": ("pick_noref", f"Pick: {HOSTILE}", ["/aitask-pick <id>"]),
            "pushref": ("push", "Do: Push the fixture commit",
                        ["branch main", f"commit {sha[:12]}", "never runs it",
                         "press  P  to show"]),
            "push": ("do", "Do: Push main", ["press  x  to dismiss it with a reason"]),
            "trailwatch": ("watch", "Waiting on: Trail wave 2 — nothing to do now",
                           ["Press  r  to harvest + refresh"]),
            "watch": ("watch_manual", "Waiting on: CI on sitrep — nothing to do now",
                      ["does not check", f">q {self.cid('watch')} "]),
            "done": ("done", "Done: Deployed — pushed and deployed", ["Nothing to do"]),
            "dismissed": ("dismissed", "Dismissed: Old follow-up — user: duplicate",
                          ["Nothing to do"]),
            "unknowntask": ("unknown", "Unknown — needs a re-check: t20 recheck",
                            ["Press  r  to harvest + refresh"]),
            "question": ("unknown_manual", "Unknown — needs a re-check: Should refresh run?",
                         ["no automatic check", f">q {self.cid('question')} ",
                          "press  x  to dismiss it"]),
        }
        seen = set()
        for name, (key, what, hows) in cases.items():
            with self.subTest(item=name):
                step = self.step(name)
                self.assertEqual(step.key, key)
                self.assertEqual(step.what, what)
                for how in hows:
                    self.assertIn(how, step.how)
                seen.add(key)
        decide = model.next_step(_item(title="Ship on Friday?"))
        self.assertEqual((decide.key, decide.what), ("decide", "Decide: Ship on Friday?"))
        self.assertIn(">q c900 ", decide.how)
        seen.add(decide.key)
        priority = _item(ref="priority:t42_3", derived="agent",
                         title="How much does t42_3 matter?",
                         outcome="out of date: its priority changed")
        step = model.next_step(priority)
        self.assertEqual((step.key, step.what),
                         ("priority", "Decide how much t42_3 matters — out of date: its "
                                      "priority changed"))
        self.assertIn("Press  i  to go through the priority questions", step.how)
        self.assertIn("( >i )", step.how)
        self.assertIn("Press  I ", model.next_step(priority, keys={"k_priority": "I"}).how)
        self.assertEqual(model.item_type(priority), "triage")
        self.assertIsNone(model.task_ref_id(priority), "it is no pick")
        seen.add(step.key)
        for kw in ({"kind": "mystery"}, {"state": "weird"}):
            with self.subTest(raw=kw):
                raw = model.next_step(_item(title="Odd", **kw))
                self.assertEqual(raw.key, "raw")
                self.assertEqual(raw.what, f"{kw.get('kind', 'question')} / "
                                           f"{kw.get('state', 'open')}: Odd")
                seen.add(raw.key)
        rec = model.next_step(_item(kind="task", ref="recover:t42", title="Recover t42 x",
                                    outcome="mystery · ?"))
        self.assertEqual((rec.key, rec.what), ("recover", "Recover: Recover t42 x — mystery · ?"))
        self.assertIn("show t42 in the board", rec.how)
        seen.add(rec.key)
        self.assertEqual(seen, set(model.NEXT_STEPS),
                         "every table row is reachable and every key is in the table")

    def test_recovery_guidance_per_category(self):
        """t2299_3: the What / How of a crash-recovery item follow the
        category of its outcome; the keys named are the EFFECTIVE ones."""
        cases = {
            "crashed": ["Resume: press  p  to launch  /aitask-pick 42 ",
                        "crash recovery survey", "Do not git restore / git stash"],
            "orphan": ["Resume or clean up: press  p  to launch  /aitask-pick 42 ",
                       "b  to show it in the board"],
            "stale_lock": ["ait lock --unlock 42 ", "shown, never run", "( r )",
                           "done when the task is no longer Implementing",
                           "otherwise it becomes an orphan to resume"],
        }
        for cat, hows in cases.items():
            with self.subTest(category=cat):
                item = _item(kind="task", ref="recover:t42", title=f"Recover t42 ({cat})",
                             outcome=f"{cat} · evidence")
                self.assertEqual(model.classify(item), "recover")
                self.assertEqual(model.recover_category(item), cat)
                step = model.next_step(item)
                self.assertEqual(step.what, f"Recover: Recover t42 ({cat}) — {cat} · evidence")
                for how in hows:
                    self.assertIn(how, step.how)
        crashed = _item(kind="task", ref="recover:t42_3", title="R", outcome="crashed · x")
        remapped = model.next_step(crashed, keys={"k_pick": "F5"})
        self.assertIn("press  F5  to launch  /aitask-pick 42_3 ", remapped.how)
        # an unparseable outcome: the generic text, no pick promise
        odd = model.next_step(_item(kind="task", ref="recover:t42", title="R", outcome=""))
        self.assertEqual(odd.key, "recover")
        self.assertNotIn("/aitask-pick", odd.how)
        self.assertEqual(model.recover_category(_item(kind="task", ref="t42",
                                                      outcome="crashed · x")), "")
        # the task id is the recover ref's (pick, board, metadata columns)
        self.assertEqual(model.task_ref_id(crashed), "42_3")
        # only an OPEN recover item is a recovery step
        done = _item(kind="task", ref="recover:t42", state="done", title="R",
                     outcome="recovered · x")
        self.assertEqual(model.classify(done), "done")

    def test_watch_and_unknown_guidance_follow_what_refresh_checks(self):
        self.assertEqual(self.checks.get(self.ids["trailwatch"]), "trail")
        self.assertNotIn(self.ids["watch"], self.checks)
        self.assertNotIn("Press  r ", self.step("watch").how,
                         "refresh never checks a watch without a trail")
        # Control: the same trail watch with no refresh check is manual -- the
        # key follows refresh's rule, not the kind alone.
        item = self.store.items[self.ids["trailwatch"]]
        self.assertEqual(model.next_step(item, None).key, "watch_manual")
        self.assertEqual(model.refresh_checks(None), {})
        with mock.patch.object(model.sitrep_refresh, "select_targets",
                               side_effect=RuntimeError("boom")):
            self.assertEqual(model.refresh_checks(self.store), {})

    def test_pick_carries_the_live_status_verbatim(self):
        statuses = ("Ready", "Postponed", "Implementing")
        for status in statuses:
            with self.subTest(status=status):
                what = self.step(f"status_{status.lower()}").what
                self.assertIn(f"(status: {status}): ", what)
                for other in statuses:
                    if other != status:
                        self.assertNotIn(other, what)
        self.assertEqual(model.next_step(_item(kind="task", ref="t5", title="t5 x",
                                               outcome="archived")).what,
                         "Pick t5 — archived: x")
        self.assertEqual(self.step("task").what, "Pick t10: Harvest parser")

    def test_store_braces_are_literal(self):
        title = "{0} {title} {cid} {"
        self.assertEqual(model.next_step(_item(title=title)).what, f"Decide: {title}")

    def test_next_step_never_raises(self):
        broken = _item(title=None)
        self.assertEqual(model.next_step(broken).key, "raw")


class ColumnAndLabelTests(_Case, unittest.TestCase):
    def setUp(self):
        self.make_copy()
        self.addCleanup(self.drop_copy)
        self.now = model._parse_ts(NOW)

    def test_header_and_row_columns_align(self):
        for cid_w in (5, 7):
            with self.subTest(cid_w=cid_w):
                header = model.header_text(cid_w)
                item = _item(num=12, kind="watch", title="CI",
                             checked_at="2026-11-05T11:55:00Z")
                row = model.row_text(item, self.now, cid_w)
                self.assertTrue(row.startswith("c12 "))
                self.assertTrue(row[header.index("Checked"):].startswith("5m ago "))
                self.assertTrue(row[header.index("What to do"):]
                                .startswith("Waiting on: CI"))

    def test_cid_width_grows_with_the_store(self):
        store = model.load_snapshot(self.store_dir).store
        self.assertEqual(model.cid_width(store), 5)
        store.items[123456] = _item(num=123456)
        self.assertEqual(model.cid_width(store), 7)
        self.assertEqual(model.cid_width(None), 5)

    def test_long_ages_are_compacted_to_the_column(self):
        def ago(days):
            return (self.now - model._dt.timedelta(days=days)).strftime(model._TS_FORMAT)
        for days, cell in ((999, "999d ago"), (1000, "2y ago"), (1042, "2y ago")):
            with self.subTest(days=days):
                self.assertEqual(model.age_cell(ago(days), self.now), cell)
                self.assertEqual(model.age_text(ago(days), self.now), f"{days}d ago",
                                 "the details keep the full age")
        self.assertEqual(model.age_cell("0001-01-01T00:00:00Z", self.now), "long ago")
        header = model.header_text()
        for days in (999, 1042):
            row = model.row_text(_item(kind="watch", title="CI", checked_at=ago(days)),
                                 self.now)
            self.assertEqual(row.index("Waiting on: CI"), header.index("What to do"),
                             f"a {days}-day age keeps the action under its header")

    def test_age_cell_table(self):
        for value, want in (("never", "—"), ("", "—"), (IMPOSSIBLE, "invalid"),
                            ("2026-11-06T12:00:00Z", "future"),
                            ("2026-11-05T11:55:00Z", "5m ago"),
                            ("2026-11-05T12:00:00Z", "just now")):
            with self.subTest(value=value):
                cell = model.age_cell(value, self.now)
                self.assertEqual(cell, want)
                self.assertLessEqual(len(cell), model.COLUMNS[1][1])

    def test_about_text(self):
        self.assertEqual(model.about_text(""), "")
        self.assertEqual(model.about_text("t2182"), "t2182")
        self.assertEqual(model.about_text("other#7"), "task 7 in project other")
        sha = "a" * 40
        self.assertEqual(model.about_text(f"push:main@{sha}"),
                         f"push of branch main (commit {sha[:12]})")

    def test_source_labels(self):
        sd = self.store_dir
        f = self.facts
        self.assertIsNone(model.source_label(sd, "capture", f["keys"][0]))
        self.assertIsNone(model.source_label(sd, "capture", f["keys"][1]))
        self.assertEqual(model.source_label(sd, "capture", f["banner"]),
                         "Workflow result, lines 1–3")
        self.assertEqual(model.source_label(sd, "capture", f["passage"]),
                         "Closing message, lines 1–3")
        self.assertEqual(model.source_label(sd, "capture", f["analysis_ptr"]),
                         f"Review case: parser analysis, lines 1–"
                         f"{f['analysis_ptr'].rsplit('-L', 1)[1]}")
        # The excerpt exactly as the real producer writes it: the header line
        # carries " lines=<a>-<b>" after the header text.
        data = C.excerpt_bytes(b"out 1\nout 2\nout 3\n", H.Reason("banner_unparsed", "L2", 2, 2))
        self.assertTrue(data.decode().startswith(f"{C.EXCERPT_HEADER} lines="))
        excerpt = _ptr(writer(self.root, "retain", stdin=data.decode()), "RETAINED:")
        self.assertEqual(model.source_label(sd, "capture", excerpt),
                         "Excerpt of the unparsed output, lines 1–"
                         + excerpt.rsplit("-L", 1)[1])
        self.assertEqual(model.source_label(sd, "capture", "sources/zz.txt"), "Retained text")
        for stype, ptr, want in (
                ("task", "aitasks/t10_demo.md", "Task t10"),
                ("task", "aitasks/archived/t2175/t2175_2_x.md", "Task t2175_2 (archived)"),
                ("task", "aitasks/README.md", "Task file aitasks/README.md"),
                ("plan", "aiplans/archived/p2175/p2175_2_x.md", "Plan of t2175_2 (archived)"),
                ("plan", "notes/x.md", "Plan file notes/x.md"),
                ("file", "docs/notes.md", "File docs/notes.md"),
                ("file", "docs/notes.md#L3-L9", "File docs/notes.md, lines 3–9"),
                ("commit", "d0c48e88d", "Commit d0c48e88d"),
                ("commit", "a" * 40, "Commit " + "a" * 12),
                ("trail", "art:trail-x", "Trail art:trail-x"),
                ("artifact", "art:y", "Artifact art:y"),
                ("url", "https://x", "Web link https://x (shown, never opened)"),
                ("weird", "v", "weird: v")):
            with self.subTest(stype=stype, ptr=ptr):
                self.assertEqual(model.source_label(sd, stype, ptr), want)

    def test_markdown_source(self):
        self.assertEqual(model.markdown_source("# T\nbody\n"), "# T\nbody\n")
        self.assertEqual(model.markdown_source("---\na: 1\n---\n# T\n"),
                         "```yaml\na: 1\n```\n\n# T\n")
        self.assertEqual(model.markdown_source("---\na: ````x\n---\nB\n"),
                         "`````yaml\na: ````x\n`````\n\nB\n")
        self.assertEqual(model.markdown_source("---\nno end\n"), "---\nno end\n")

    def test_markdown_flag_on_followed_pointers(self):
        for stype, ptr, want in (("task", "aitasks/t10_demo.md", True),
                                 ("plan", "aiplans/p10_demo.md", True),
                                 ("file", "docs/notes.md#L2", True),
                                 ("capture", self.facts["passage"], False),
                                 ("url", "https://x", False)):
            with self.subTest(stype=stype):
                view = model.follow_pointer(self.root, self.store_dir, stype, ptr)
                self.assertEqual(view.markdown, want)


class AgeTests(unittest.TestCase):
    def test_age_table(self):
        now = model._parse_ts("2026-11-05T12:00:00Z")
        cases = {
            "never": "never",
            "": "never",
            "2026-11-05T11:59:30Z": "just now",
            "2026-11-05T11:55:00Z": "5m ago",
            "2026-11-05T09:00:00Z": "3h ago",
            "2026-11-03T12:00:00Z": "2d ago",
            "2026-11-06T12:00:00Z": "in the future",
            IMPOSSIBLE: f"at {IMPOSSIBLE} (invalid date)",
        }
        for value, want in cases.items():
            with self.subTest(value=value):
                self.assertEqual(model.age_text(value, now), want)

    def test_the_store_grammar_accepts_an_impossible_date(self):
        # The premise of the fallback: the writer's normalizer is syntax-only.
        self.assertEqual(st.normalize_ts(IMPOSSIBLE, True), IMPOSSIBLE)

    def test_resolve_now_never_raises(self):
        for seam in (IMPOSSIBLE, "not-a-time", ""):
            with self.subTest(seam=seam), \
                    mock.patch.dict(os.environ, {"AITASK_SITREP_NOW": seam}):
                got = model.resolve_now()
                self.assertGreater(got.year, 2000)
        with mock.patch.dict(os.environ, {"AITASK_SITREP_NOW": NOW}):
            self.assertEqual(model.resolve_now(), model._parse_ts(NOW))


class PointerTests(_Case, unittest.TestCase):
    def setUp(self):
        self.make_copy()
        self.addCleanup(self.drop_copy)

    def follow(self, stype, ptr, **kw):
        return model.follow_pointer(self.root, self.store_dir, stype, ptr, **kw)

    def test_path_refusals(self):
        for ptr, why in (("../outside/secret.txt", "'..'"),
                         ("docs/../../outside/secret.txt", "'..'"),
                         ("/etc/passwd", "repo-relative"),
                         ("~/x", "repo-relative"),
                         ("docs\\notes.md", "repo-relative"),
                         ("docs/missing.md", "not a file"),
                         ("", "empty")):
            with self.subTest(ptr=ptr):
                with self.assertRaises(model.PointerRefused) as cm:
                    model.safe_repo_path(self.root, ptr)
                self.assertIn(why, str(cm.exception))

    def _assert_symlink_escape_refused(self):
        with self.assertRaises(model.PointerRefused) as cm:
            model.safe_repo_path(self.root, "escape.md")
        self.assertIn("outside the repository", str(cm.exception))

    def test_symlink_escape_is_refused(self):
        self._assert_symlink_escape_refused()
        view = self.follow("file", "escape.md")
        self.assertIn("outside the repository", view.error)
        self.assertNotIn("SECRET", view.text)

    def test_negative_control_the_containment_check_is_what_refuses(self):
        with mock.patch.object(model, "_inside", lambda _root, _path: True):
            with self.assertRaises(AssertionError):
                self._assert_symlink_escape_refused()

    def test_a_path_with_a_fragment_focuses_its_line(self):
        full, a, b = model.safe_repo_path(self.root, "docs/notes.md#L3")
        self.assertEqual((a, b), (3, 3))
        view = self.follow("file", "docs/notes.md#L3")
        self.assertEqual(view.error, "")
        self.assertEqual(view.focus_line, 3)
        self.assertIn("note line 3", view.text)

    def test_task_and_plan(self):
        self.assertIn("t10 demo task", self.follow("task", "aitasks/t10_demo.md").text)
        self.assertIn("p10 demo plan", self.follow("plan", "aiplans/p10_demo.md").text)

    def test_capture_slices_the_retained_lines(self):
        hexname = self.facts["passage"].split("/")[1].split(".")[0]
        view = self.follow("capture", f"sources/{hexname}.txt#L2-L3")
        self.assertEqual(view.text, "line two\nline three")
        self.assertEqual(view.first_line, 2)
        self.assertIn("[CAPTURE]", view.title)
        self.assertIn("Not followed", self.follow("capture", "sources/zz.txt#L1").error)
        self.assertIn("no retained file",
                      self.follow("capture", f"sources/{'0' * 16}.txt#L1").error)

    def test_case_records_are_labelled_only_with_their_trusted_twin(self):
        self.assertEqual(model.capture_label(self.store_dir, self.facts["origin_ptr"]), "CASE")
        self.assertEqual(model.capture_label(self.store_dir, self.facts["analysis_ptr"]),
                         "ANALYSIS")
        os.remove(os.path.join(self.store_dir, "cases",
                               os.path.basename(self.facts["origin_ptr"].split("#")[0])))
        self.assertEqual(model.capture_label(self.store_dir, self.facts["origin_ptr"]),
                         "CAPTURE")

    def test_commit_shows_the_stat(self):
        view = self.follow("commit", self.facts["sha"])
        self.assertEqual(view.error, "")
        self.assertIn("docs/notes.md", view.text)
        self.assertIn("Not followed", self.follow("commit", "--all").error)

    def test_url_is_shown_not_opened(self):
        view = self.follow("url", "https://example.com/x")
        self.assertEqual(view.text, "https://example.com/x")
        self.assertIn("never opened", view.note)

    def _stub_scripts(self) -> Path:
        d = Path(self._tmp.name) / "stub_scripts"
        d.mkdir()
        log = d / "calls.log"
        for name, body in (("aitask_artifact.sh", 'echo "ARTIFACT BODY $*"'),
                           ("aitask_trail_gather.sh", 'echo "CURRENT"')):
            p = d / name
            p.write_text(f'#!/usr/bin/env bash\nprintf "%s\\n" "{name} $*" >> "{log}"\n{body}\n')
            p.chmod(0o755)
        return d

    def test_trail_and_artifact_argv_and_refusals(self):
        stub = self._stub_scripts()
        log = stub / "calls.log"
        view = self.follow("trail", "art:trail-x", scripts_dir=stub)
        self.assertIn("CURRENT", view.text)
        self.assertIn("ARTIFACT BODY get art:trail-x", view.text)
        self.assertEqual(log.read_text().splitlines(),
                         ["aitask_artifact.sh get art:trail-x",
                          "aitask_trail_gather.sh drift --trail art:trail-x"])
        log.unlink()
        self.assertIn("ARTIFACT BODY get art:a1",
                      self.follow("artifact", "art:a1", scripts_dir=stub).text)
        log.unlink()
        for stype, ptr, why in (("trail", "-rf", "must not start with '-'"),
                                ("artifact", "--out=/tmp/x", "must not start with '-'"),
                                ("trail", "../x", "'..'"),
                                ("artifact", "a b", "one word")):
            with self.subTest(stype=stype, ptr=ptr):
                self.assertIn(why, self.follow(stype, ptr, scripts_dir=stub).error)
        self.assertFalse(log.exists(), "a refused pointer must never reach a CLI")

    def test_a_failing_cli_is_shown_not_raised(self):
        stub = self._stub_scripts()
        (stub / "aitask_artifact.sh").write_text("#!/usr/bin/env bash\necho boom >&2\nexit 3\n")
        view = self.follow("artifact", "art:a1", scripts_dir=stub)
        self.assertIn("exit 3", view.error)
        self.assertIn("boom", view.error)

    def test_case_raw_input_is_verified_before_it_is_shown(self):
        extras = model.case_extras(self.store_dir, self.facts["origin_ptr"])
        self.assertEqual(extras, (self.facts["raw_rel"], self.facts["raw_sha"]))
        self.assertIsNone(model.case_extras(self.store_dir, self.facts["passage"]))
        view = model.follow_raw(self.store_dir, *extras)
        self.assertEqual((view.error, view.text), ("", "raw agent output\nmore\n"))
        raw = Path(self.store_dir, self.facts["raw_rel"])
        raw.chmod(0o644)
        raw.write_text("tampered\n")
        self.assertIn("sha256", model.follow_raw(self.store_dir, *extras).error)

    def test_review_line_names_the_case(self):
        snap = model.load_snapshot(self.store_dir)
        line = model.review_line(self.store_dir, snap.store.contexts[self.ids["review"]])
        self.assertIn(f"Review case {'ab' * 8} (banner_unparsed)", line)
        self.assertEqual(model.review_line(self.store_dir, None), "")


# -- the app ---------------------------------------------------------------------

class _AppCase(_Case, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.make_copy()
        self.addCleanup(self.drop_copy)
        patcher = mock.patch.dict(os.environ, {"AITASK_SITREP_NOW": NOW})
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_app(self, interval: float = 3600.0) -> appmod.SitrepTuiApp:
        return appmod.SitrepTuiApp(self.root, self.store_dir, reload_interval=interval)

    @staticmethod
    def main_list(app) -> OptionList:
        return app.screen_stack[0].query_one("#st-list", OptionList)

    def select(self, app, cid: str) -> None:
        ol = self.main_list(app)
        ol.highlighted = ol.get_option_index(cid)

    @staticmethod
    def label(ol: OptionList, oid: str) -> str:
        return str(ol.get_option(oid).prompt)

    async def open_details(self, app, pilot, num: int):
        self.select(app, f"c{num}")
        await pilot.press("enter")
        await pilot.pause()
        self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
        return app.screen

    async def choose_link(self, app, pilot, oid: str) -> None:
        links = app.screen.query_one(".sp-links", OptionList)
        links.highlighted = links.get_option_index(oid)
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

    async def assert_no_workers(self, app) -> None:
        await app.workers.wait_for_complete()
        self.assertEqual(len(app.workers), 0)


class MainScreenTests(_AppCase):
    async def test_groups_rows_and_the_closed_toggle(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            ol = self.main_list(app)
            ids = [ol.get_option_at_index(i).id for i in range(ol.option_count)]
            self.assertEqual([i for i in ids if i.startswith("hdr:")],
                             ["hdr:now", "hdr:next", "hdr:waiting"])
            self.assertNotIn(f"c{self.ids['done']}", ids)
            # The TUI labels the mixed group "Now" (picks, triage, decisions and
            # actions share it); the store's own heading stays "### Pick now".
            self.assertTrue(self.label(ol, "hdr:now").startswith("Now (4)"))
            with open(os.path.join(self.store_dir, "todo.md"), encoding="utf-8") as fh:
                self.assertIn("\n### Pick now\n", fh.read(), "store format unchanged")
            row = self.label(ol, f"c{self.ids['task']}")
            self.assertIn("Pick t10: Harvest parser", row)
            self.assertIn(" — ", row, "checked never is a dash in the list")
            # Rendered, not just configured: the long-title row is wider than
            # the pane, and every option still takes exactly one line.
            self.assertGreater(len(self.label(ol, f"c{self.ids['long']}")), SIZE[0])
            self.assertEqual(ol.virtual_size.height, ol.option_count,
                             "rows are one line, cut with an ellipsis")
            self.assertLess(row.index("—"), row.index("Harvest parser"),
                            "the age precedes the free text, so truncation spares it")
            self.assertIs(app.focused, ol)
            enter = app.screen.active_bindings.get("enter")
            self.assertIsNotNone(enter)
            self.assertEqual(enter.binding.action, "open_item")
            self.assertTrue(enter.binding.show)
            await pilot.press("d")
            await pilot.pause()
            ids = [ol.get_option_at_index(i).id for i in range(ol.option_count)]
            self.assertIn("hdr:done", ids)
            self.assertIn("hdr:dismissed", ids)
            self.assertIn("pushed and deployed", self.label(ol, f"c{self.ids['done']}"))
            header = str(app.screen_stack[0].query_one("#st-status", Static).content)
            self.assertIn("open in Now", header)
            self.assertNotIn("Pick now", header)
            situation = str(app.screen_stack[0].query_one("#st-situation-text", Static).content)
            self.assertIn("sitrep\n", situation)
            self.assertNotIn("####", situation)
            self.assertIn("Board work is idle.", situation)
            await self.assert_no_workers(app)

    async def test_a_store_with_direction_records_shows_situation_text_only(self):
        # t2335_1: directions carry records since format 4. The
        # Directions tab is a later task; until then the situation pane shows
        # the TEXT per direction and nothing of the record.
        def rev(slug):
            line = writer(self.root, "directions", slug).splitlines()[0]
            return line.split("|")[1]
        writer(self.root, "direction-set", "sitrep", "--expect-rev", rev("sitrep"),
               "--title", "Sitrep work", "--trails", "art:trail-sitrep-1",
               "--next", "t10")
        writer(self.root, "direction-set", "textless", "--expect-rev", "absent",
               "--title", "A record with no situation text")
        writer(self.root, "direction-rank", "--expect-ranked", "-",
               stdin=f"sitrep|{rev('sitrep')}\ntextless|{rev('textless')}\n")
        with open(os.path.join(self.store_dir, "todo.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("todo format=5 -->", text)
        self.assertIn("- title: Sitrep work\n- rank: 1\n", text)
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertEqual(app.todo_error, "")
            self.assertEqual(app.store.directions["sitrep"].rank, 1)
            situation = str(app.screen_stack[0].query_one("#st-situation-text",
                                                          Static).content)
            self.assertIn("sitrep\nHarvest is next.", situation)
            self.assertIn("board\nBoard work is idle.", situation)
            self.assertNotIn("####", situation)
            # Each slug is a styled heading, the text after it plain.
            content = app.screen_stack[0].query_one("#st-situation-text", Static).content
            for slug in ("sitrep", "board"):
                start = content.plain.index(f"{slug}\n")
                styles = [str(s.style) for s in content.spans
                          if s.start == start and s.end == start + len(slug)]
                self.assertTrue(any("bold" in st for st in styles), (slug, styles))
            self.assertEqual(app.screen_stack[0].query_one("#st-situation").border_title,
                             "Situation · 2 directions")
            for hidden in ("- title:", "- rank:", "- freshness:", "Sitrep work",
                           "| rev=", "textless"):
                self.assertNotIn(hidden, situation)
            self.assertTrue(self.label(self.main_list(app), "hdr:now").startswith("Now ("))
            await self.assert_no_workers(app)

    async def test_hostile_markup_and_an_impossible_date_render_literally(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            ol = self.main_list(app)
            self.assertIn(HOSTILE, self.label(ol, f"c{self.ids['hostile']}"))
            self.assertIn(" invalid ", self.label(ol, f"c{self.ids['baddate']}"))
            screen = await self.open_details(app, pilot, self.ids["hostile"])
            self.assertIn(HOSTILE, str(screen.query_one("#sd-title", Static).content))
            await pilot.press("escape")
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["baddate"])
            body = str(screen.query_one("#sd-body", Static).content)
            self.assertIn(f"Checked     {IMPOSSIBLE} (at {IMPOSSIBLE} (invalid date))", body)
            self.assertTrue(app.is_running)


class DetailTests(_AppCase):
    async def test_details_fields_context_and_links(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["task"])
            body = str(screen.query_one("#sd-body", Static).content)
            for want in ("What to do  Pick t10: Harvest parser\n",
                         "How         Press  p  to launch  /aitask-pick 10 ",
                         "About       t10\n",
                         "Checked     never\n", "Background  Turns finished-agent",
                         "Origin\n  Agent     agent-pick-10\n  Date      2026-11-01\n",
                         "Direction   sitrep"):
                self.assertIn(want, body)
            for internal in ("kind", "state:", "derived", "rev ", "group"):
                self.assertNotIn(internal, body, "internal store words stay internal")
            links = screen.query_one("#sd-links", OptionList)
            labels = [str(links.get_option_at_index(i).prompt)
                      for i in range(links.option_count)]
            self.assertIn("Closing message, lines 1–3", labels)
            self.assertIn("Web link https://example.com/x (shown, never opened)", labels)
            self.assertIn("Task t10", labels)
            self.assertIn("Plan of t10", labels)
            self.assertIn("File docs/notes.md, line 3", labels)
            self.assertIn(f"Commit {self.facts['sha'][:12]}", labels)
            self.assertTrue(any(lb.startswith(f"Related: item c{self.ids['question']} — ")
                                for lb in labels))
            self.assertIn("Q&A entry 2026-11-05T12:00:00Z", labels)
            self.assertIs(app.focused, links)
            await self.assert_no_workers(app)

    async def test_a_source_opens_the_viewer_and_the_escape_is_refused(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, self.ids["task"])
            await self.choose_link(app, pilot, "src:2")   # file: docs/notes.md#L3
            self.assertIsInstance(app.screen, appmod.PointerViewerScreen)
            area = app.screen.query_one("#pv-text", TextArea)
            self.assertIn("note line 3", area.text)
            self.assertEqual(area.cursor_location[0], 2)
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            await self.choose_link(app, pilot, "src:6")   # file: escape.md
            self.assertIsInstance(app.screen, appmod.PointerViewerScreen)
            note = str(app.screen.query_one("#pv-note", Static).content)
            self.assertIn("outside the repository", note)
            self.assertNotIn("SECRET", app.screen.query_one("#pv-text", TextArea).text)
            await self.assert_no_workers(app)

    async def test_related_and_referenced_by_link_both_ways(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, self.ids["task"])
            await self.choose_link(app, pilot, f"rel:{self.ids['question']}")
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            links = app.screen.query_one("#sd-links", OptionList)
            self.assertIsNotNone(links.get_option(f"ref:{self.ids['task']}"))
            await self.assert_no_workers(app)

    async def test_review_item_offers_the_verified_raw_input(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["review"])
            body = str(screen.query_one("#sd-body", Static).content)
            self.assertIn(f"Review case {'ab' * 8}", body)
            links = screen.query_one("#sd-links", OptionList)
            self.assertEqual(str(links.get_option("src:1").prompt),
                             "Review case: origin record, lines 1–3")
            self.assertEqual(str(links.get_option("raw:1").prompt).strip(),
                             "Raw input (review case)")
            await self.choose_link(app, pilot, "raw:1")
            self.assertIsInstance(app.screen, appmod.PointerViewerScreen)
            self.assertEqual(app.screen.query_one("#pv-text", TextArea).text,
                             "raw agent output\nmore\n")
            await self.assert_no_workers(app)


class QaTests(_AppCase):
    async def test_qa_log_entry_item_and_back(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("l")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.QaLogScreen)
            ql = app.screen.query_one("#ql-list", OptionList)
            self.assertTrue(str(ql.get_option_at_index(0).prompt)
                            .startswith("2026-11-05T12:00:00Z"))
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.QaEntryScreen)
            links = app.screen.query_one("#qe-links", OptionList)
            links.highlighted = links.get_option_index(f"item:{self.ids['question']}")
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            self.assertIsNotNone(app.screen.query_one("#sd-links", OptionList)
                                 .get_option("qa:1"))
            await self.choose_link(app, pilot, "qa:1")
            self.assertIsInstance(app.screen, appmod.QaEntryScreen)
            await self.assert_no_workers(app)


class QaIdentityTests(_AppCase):
    """Q&A entries have no id; a restore + append reuses a position. A listed
    entry must open as itself, never as whatever now sits at its position."""

    LONG = "answer line 1 of a long answer"

    def restore_and_append(self) -> None:
        out = writer(self.root, "restore", "qa")
        self.assertIn("RESTORED:", out)
        writer(self.root, "qa", "--items", f"c{self.ids['question']}",
               stdin="Replacement answer\n", now="2026-11-05T13:00:00Z")
        log = st.load_qa(self.store_dir)
        # The premise: the listed 12:00 entry's position now holds 13:00.
        self.assertEqual(log.entries[1].ts, "2026-11-05T13:00:00Z")

    def assert_opened_the_listed_entry(self, app) -> None:
        self.assertIsInstance(app.screen, appmod.QaEntryScreen)
        body = str(app.screen.query_one("#qe-body", Static).content)
        self.assertIn(self.LONG, body)
        self.assertNotIn("Replacement answer", body)
        title = str(app.screen.query_one("#qe-title", Static).content)
        self.assertIn("2026-11-05T12:00:00Z", title)
        self.assertIn("no longer in the current log", title)

    async def test_the_log_listing_opens_the_entry_it_showed(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("l")
            await pilot.pause()
            ql = app.screen.query_one("#ql-list", OptionList)
            self.assertEqual(ql.highlighted_option.id, "qa:1")
            self.restore_and_append()
            await app._poll_store()
            await pilot.pause()
            self.assertEqual(app.qa.entries[1].ts, "2026-11-05T13:00:00Z")
            await pilot.press("enter")
            await pilot.pause()
            self.assert_opened_the_listed_entry(app)

    async def test_an_item_backlink_opens_the_entry_it_showed(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, self.ids["question"])
            self.restore_and_append()
            await app._poll_store()
            await pilot.pause()
            await self.choose_link(app, pilot, "qa:1")
            self.assert_opened_the_listed_entry(app)

    async def test_an_unchanged_entry_carries_no_stale_note(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("l")
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            title = str(app.screen.query_one("#qe-title", Static).content)
            self.assertNotIn("no longer", title)


class FooterTests(_AppCase):
    """Every browsing screen surfaces its Enter in the footer, and that Enter
    is live only over the links list."""

    def assert_open_shown(self, app) -> None:
        active = app.screen.active_bindings.get("enter")
        self.assertIsNotNone(active)
        self.assertEqual(active.binding.action, "open_link")
        self.assertTrue(active.binding.show)
        self.assertTrue(active.enabled)

    async def test_details_qa_log_and_entry_show_open(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, self.ids["task"])
            self.assert_open_shown(app)
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("l")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.QaLogScreen)
            self.assert_open_shown(app)
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.QaEntryScreen)
            self.assert_open_shown(app)
            await self.assert_no_workers(app)

    async def test_enter_over_the_text_pane_falls_through(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["long"])
            await pilot.press("tab")
            await pilot.pause()
            self.assertIs(app.focused, screen.query_one("#sd-text"))
            active = app.screen.active_bindings.get("enter")
            self.assertFalse(active is not None and active.binding.action == "open_link"
                             and active.enabled)
            await pilot.press("enter")
            await pilot.pause()
            await app.workers.wait_for_complete()
            self.assertIs(app.screen, screen, "Enter on the text pane opens nothing")
            await self.assert_no_workers(app)


class ReloadTests(_AppCase):
    async def test_a_digest_change_reloads_and_keeps_the_selection(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, f"c{self.ids['question']}")
            new = _added(writer(self.root, "add", "--kind", "task", "--title", "Brand new",
                                "--group", "now"))
            await app._poll_store()
            await pilot.pause()
            ol = self.main_list(app)
            self.assertIn("Brand new", self.label(ol, f"c{new}"))
            self.assertEqual(ol.highlighted_option.id, f"c{self.ids['question']}")

    async def test_a_vanished_selection_moves_to_the_nearest_row(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            cid = f"c{self.ids['question']}"
            self.select(app, cid)
            pos = app._order.index(cid)
            expected = app._order[pos + 1]
            writer(self.root, "dismiss", cid, "--outcome", "user: gone")
            await app._poll_store()
            await pilot.pause()
            self.assertNotIn(cid, app._order)
            self.assertEqual(self.main_list(app).highlighted_option.id, expected)

    async def test_the_real_timer_tick_picks_up_a_change(self):
        app = self.make_app(interval=0.2)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            new = _added(writer(self.root, "add", "--kind", "task", "--title", "Ticked",
                                "--group", "now"))
            for _ in range(50):
                await pilot.pause(0.1)
                if f"c{new}" in app._order:
                    break
            self.assertIn(f"c{new}", app._order)

    async def test_damage_keeps_the_last_good_view_under_a_banner(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            before = list(app._order)
            strip = app.screen_stack[0].query_one("#st-tabs")
            tabs_before = strip.drawn_text
            self.assertIn(" All 14 ", tabs_before)
            Path(self.store_dir, "todo.md").write_text("garbage\n")
            await app._poll_store()
            await pilot.pause()
            banner = app.screen_stack[0].query_one("#st-banner", Static)
            self.assertTrue(banner.has_class("visible"))
            self.assertIn("Store unusable", str(banner.content))
            self.assertIn("Showing the last good view", str(banner.content))
            self.assertEqual(app._order, before)
            self.assertEqual(strip.drawn_text, tabs_before, "the last good counts")

    async def test_a_store_damaged_before_start_shows_the_banner(self):
        Path(self.store_dir, "todo.md").write_text("garbage\n")
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            banner = app.screen_stack[0].query_one("#st-banner", Static)
            self.assertTrue(banner.has_class("visible"))
            self.assertNotIn("last good view", str(banner.content))
            self.assertEqual(app._order, [])
            header = str(app.screen_stack[0].query_one("#st-status", Static).content)
            self.assertIn("store unusable", header)
            self.assertEqual(app.screen_stack[0].query_one("#st-tabs").drawn_text,
                             " All 0 │ Triage 0 │ Tasks 0 │ Recovery 0 │ Watches 0 "
                             "│ Directions 0 │ Frozen 0 ")


class AgeRefreshTests(_AppCase):
    async def test_ages_follow_the_clock_without_a_reparse(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("d")
            await pilot.pause()
            cid = f"c{self.ids['done']}"
            ol = self.main_list(app)
            self.assertIn("3h ago", self.label(ol, cid))
            self.select(app, cid)
            await pilot.press("enter")
            await pilot.pause()
            body = app.screen.query_one("#sd-body", Static)
            self.assertIn("(3h ago)", str(body.content))
            with mock.patch.dict(os.environ, {"AITASK_SITREP_NOW": "2026-11-05T14:00:00Z"}), \
                    mock.patch.object(st, "parse_todo", wraps=st.parse_todo) as spy:
                await app._poll_store()
                await pilot.pause()
                self.assertEqual(spy.call_count, 0)
            self.assertIn("5h ago", self.label(ol, cid))
            self.assertIn("(5h ago)", str(body.content))
            self.assertEqual(ol.highlighted_option.id, cid)


class ScrollTests(_AppCase):
    async def _scroll_then_last_link(self, app, pilot, text_id: str, links_id: str):
        text = app.screen.query_one(text_id)
        links = app.screen.query_one(links_id, OptionList)
        self.assertIs(app.focused, links)
        await pilot.press("tab")
        await pilot.pause()
        self.assertIs(app.focused, text)
        self.assertGreater(text.max_scroll_y, 0, "the fixture must overflow the pane")
        await pilot.press("end")
        await pilot.pause()
        self.assertEqual(text.scroll_y, text.max_scroll_y)
        self.assertGreater(text.region.height, 0)
        await pilot.press("tab")
        await pilot.pause()
        self.assertIs(app.focused, links)
        await pilot.press("end")
        await pilot.pause()
        last = links.get_option_at_index(links.option_count - 1)
        self.assertEqual(links.highlighted_option.id, last.id)
        self.assertEqual(text.scroll_y, text.max_scroll_y, "the text kept its place")

    async def test_long_context_and_last_source_reachable_by_keys(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, self.ids["long"])
            await self._scroll_then_last_link(app, pilot, "#sd-text", "#sd-links")
            await pilot.press("enter")
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.PointerViewerScreen)
            self.assertIn("docs/notes.md#L50", str(app.screen.query_one("#pv-title",
                                                                        Static).content))
            await self.assert_no_workers(app)

    async def test_long_qa_body_and_its_last_item_reachable_by_keys(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("l")
            await pilot.pause()
            await pilot.press("enter")    # the newest entry is the long one
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.QaEntryScreen)
            await self._scroll_then_last_link(app, pilot, "#qe-text", "#qe-links")
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)


# -- readability (t2211_8) --------------------------------------------------------

def _row_y(ol: OptionList, index: int) -> int:
    """The content row (0 = first visible) that renders option ``index`` --
    found from the rendered strip's own ``option`` meta, never assumed."""
    for y in range(ol.content_region.height):
        for seg in ol.render_line(y):
            if seg.style is not None and seg.style.meta.get("option") == index:
                return y
    raise AssertionError(f"option {index} is not on screen")


async def _click_option(pilot, ol: OptionList, index: int) -> None:
    dx = ol.content_region.x - ol.region.x
    dy = ol.content_region.y - ol.region.y
    await pilot.click(ol, offset=(dx + 2, dy + _row_y(ol, index)))
    await pilot.pause()


class HeaderTests(_AppCase):
    async def test_a_fixed_header_names_the_columns_over_the_rows(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            main = app.screen_stack[0]
            header = main.query_one("#st-columns", Static)
            ol = self.main_list(app)
            text = str(header.content)
            self.assertEqual(text, model.header_text(model.cid_width(app.store)))
            for col in ("Item", "Checked", "What to do"):
                self.assertIn(col, text)
            self.assertNotIn(header, list(ol.children))
            self.assertEqual(header.content_region.x, ol.content_region.x,
                             "header columns sit over the row columns")
            self.assertLess(header.region.y, ol.region.y)
            before = header.region
            ol.highlighted = ol.option_count - 1
            await pilot.pause()
            self.assertGreater(ol.scroll_y, 0, "the fixture must scroll the list")
            self.assertEqual(header.region, before, "the header does not scroll")
            self.assertTrue(header.display)
            triage = self.label(ol, f"c{self.ids['triage']}")
            self.assertIn("Triage t10's wrap-up", triage)
            for internal in ("question", " open "):
                self.assertNotIn(internal, triage)
            await self.assert_no_workers(app)


class TopZoneTests(_AppCase):
    """The title row, the status row and the situation pane are distinct
    zones, each within its row budget."""

    @staticmethod
    def zone(app, wid: str):
        return app.screen_stack[0].query_one(wid)

    @staticmethod
    def drawn(widget) -> str:
        """The row as drawn, after the one-line cut -- not its content."""
        return widget.render_line(0).text

    async def test_title_and_status_are_separate_one_row_widgets(self):
        for size in (SIZE, (30, 16)):
            with self.subTest(size=size):
                app = self.make_app()
                async with app.run_test(size=size) as pilot:
                    await pilot.pause()
                    title, status = self.zone(app, "#st-title"), self.zone(app, "#st-status")
                    self.assertIsNot(title, status)
                    self.assertEqual(str(title.content), f"Sitrep · {self.root}")
                    self.assertNotIn("open in Now", str(title.content))
                    self.assertIn("open in Now", str(status.content))
                    self.assertNotIn("Sitrep ·", str(status.content))
                    self.assertEqual((title.outer_size.height, status.outer_size.height),
                                     (1, 1))
                    self.assertLess(title.region.y, status.region.y)
                    if size[0] == 30:
                        self.assertTrue(self.drawn(status).rstrip().endswith("…"),
                                        self.drawn(status))
                    await self.assert_no_workers(app)

    async def test_actionable_states_lead_the_status_row_and_survive_the_cut(self):
        for size in (SIZE, (30, 16)):
            with self.subTest(size=size):
                app = self.make_app()
                async with app.run_test(size=size) as pilot:
                    await pilot.pause()
                    status = self.zone(app, "#st-status")
                    # Healthy control: no alert, the row starts with the count.
                    app.agent_state = "running"
                    app._last_refresh = ("10:47", True)
                    app._render_header()
                    await pilot.pause()
                    self.assertFalse(status.has_class("alert"))
                    self.assertRegex(str(status.content), r"^\d+ items · ")
                    self.assertIn("refreshed 10:47 ok", str(status.content))
                    # Unhealthy: agent gone, last run had errors.
                    app.agent_state = "absent"
                    app._last_refresh = ("10:47", False)
                    app._render_header()
                    await pilot.pause()
                    self.assertTrue(status.has_class("alert"))
                    self.assertEqual(status.outer_size.height, 1)
                    full = str(status.content)
                    self.assertTrue(full.startswith(
                        "press A: agent not running · refreshed 10:47 with errors · "), full)
                    for part in ("open in Now", "read "):
                        self.assertIn(part, full, "the full text is kept")
                    row = self.drawn(status)
                    self.assertIn("press A:", row)
                    if size == SIZE:
                        self.assertIn("with errors", row)
                    await self.assert_no_workers(app)

    async def test_the_status_tooltip_is_the_same_plain_content(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            app._apply_label_filter(["[bold]x[/]"])
            await pilot.pause()
            status = self.zone(app, "#st-status")
            self.assertIsInstance(status.tooltip, Content)
            self.assertIs(status.tooltip, status.content)
            self.assertIn("filtered by: [bold]x[/]", status.tooltip.plain)
            await self.assert_no_workers(app)

    async def test_the_status_tooltip_fits_a_narrow_pane_and_shows_all_of_it(self):
        from textual.widgets import Tooltip
        app = self.make_app()
        async with app.run_test(size=(30, 16), tooltips=True) as pilot:
            await pilot.pause()
            app.agent_state = "absent"
            app._last_refresh = ("10:47", False)
            app._render_header()
            await pilot.pause()
            await pilot.hover("#st-status")
            tip = app.screen.query_one(Tooltip)
            for _ in range(40):
                if tip.display and tip.outer_size.height:
                    break
                await pilot.pause(0.05)
            self.assertTrue(tip.display, "the tooltip opened")
            self.assertLessEqual(tip.region.right, 30, tip.region)
            self.assertLessEqual(tip.region.bottom, 16, tip.region)
            drawn = " ".join(tip.render_line(y).text for y in range(tip.outer_size.height))
            full = str(self.zone(app, "#st-status").content)
            self.assertEqual(" ".join(drawn.split()), " ".join(full.split()),
                             "every word of the status is drawn")
            await self.assert_no_workers(app)

    async def test_long_situation_text_is_capped_titled_and_scrolls(self):
        writer(self.root, "situation", "zlong",
               stdin="".join(f"Long situation line {i}.\n" for i in range(12)))
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            pane = self.zone(app, "#st-situation")
            self.assertFalse(pane.has_class("hidden"))
            self.assertEqual(pane.outer_size.height, 6, "the cap includes the top rule")
            self.assertEqual(pane.border_title, "Situation · 3 directions")
            top = pane.render_lines(Region(0, 0, pane.outer_size.width, 1))[0].text
            self.assertIn("Situation · 3 directions", top, "the title is drawn on the rule")
            self.assertGreater(pane.max_scroll_y, 0)
            pane.scroll_end(animate=False)
            await pilot.pause()
            self.assertEqual(pane.scroll_y, pane.max_scroll_y)
            self.assertGreaterEqual(self.main_list(app).size.height, 1,
                                    "the list keeps rows")
            await self.assert_no_workers(app)


class ClickSelectsTests(_AppCase):
    """A click only selects; Enter opens -- on all four lists."""

    async def test_main_list(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            ol = self.main_list(app)
            target = 2                       # hdr:now, first item, second item
            self.assertNotEqual(ol.highlighted, target)
            await _click_option(pilot, ol, target)
            self.assertEqual(ol.highlighted, target)
            self.assertEqual(len(app.screen_stack), 1, "a click opens nothing")
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            self.assertEqual(f"c{app.screen._num}", ol.get_option_at_index(target).id)
            await self.assert_no_workers(app)

    async def test_details_links(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["task"])
            links = screen.query_one("#sd-links", OptionList)
            self.assertEqual(links.highlighted, 0)
            await _click_option(pilot, links, 1)
            await app.workers.wait_for_complete()
            await pilot.pause()
            self.assertEqual(links.highlighted, 1)
            self.assertIs(app.screen, screen, "a click follows no pointer")
            await pilot.press("enter")
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.PointerViewerScreen)
            await self.assert_no_workers(app)

    async def test_qa_log_and_entry_links(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("l")
            await pilot.pause()
            log = app.screen
            ql = log.query_one("#ql-list", OptionList)
            await _click_option(pilot, ql, 1)
            self.assertEqual(ql.highlighted, 1)
            self.assertIs(app.screen, log)
            await _click_option(pilot, ql, 0)
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.QaEntryScreen)
            entry = app.screen
            links = entry.query_one("#qe-links", OptionList)
            await _click_option(pilot, links, 1)
            self.assertEqual(links.highlighted, 1)
            self.assertIs(app.screen, entry)
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            await self.assert_no_workers(app)

    async def test_control_a_plain_option_list_click_selects(self):
        """The click above really reaches the list: the stock OptionList posts
        OptionSelected for the same click, so "nothing opened" is not vacuous."""
        from textual.app import App
        from textual.widgets.option_list import Option

        selected = []

        class Plain(App):
            def compose(self):
                yield OptionList(*[Option(f"row {i}", id=f"r{i}") for i in range(5)])

            def on_option_list_option_selected(self, event):
                selected.append(event.option.id)

        app = Plain()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await _click_option(pilot, app.query_one(OptionList), 2)
            self.assertEqual(selected, ["r2"])


class LabelledDetailsTests(_AppCase):
    LABELS = {"Item", "Context", "What to do", "How", "About", "Checked", "Outcome",
              "Background", "Origin", "Agent", "Date", "Direction",
              "Priority", "effort", "Task status", "Task",   # t2211_3
              "Created"}                                       # t2211_9: "Priority · effort" is one line

    async def test_labels_are_styled_and_values_stay_plain(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            for name in ("hostile", "task"):
                screen = await self.open_details(app, pilot, self.ids[name])
                content = screen.body_content(model.resolve_now())
                plain = content.plain
                if name == "hostile":
                    self.assertIn(HOSTILE, plain)
                    self.assertIn(HOSTILE, str(screen.query_one("#sd-body", Static).content))
                styled = [plain[s.start:s.end].strip() for s in content.spans]
                self.assertTrue(styled)
                for text in styled:
                    self.assertIn(text, self.LABELS, "only labels carry a style")
                await pilot.press("escape")
                await pilot.pause()
            self.assertTrue(app.is_running)
            await self.assert_no_workers(app)

    async def test_details_reuse_the_apps_refresh_checks(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertEqual(app._checks.get(self.ids["trailwatch"]), "trail")
            with mock.patch.object(model, "refresh_checks",
                                   side_effect=AssertionError("re-scanned")):
                screen = await self.open_details(app, pilot, self.ids["trailwatch"])
            self.assertEqual(screen._step.key, "watch", "the cached check is used")
            self.assertIn("Press  r ", screen.body_text(model.resolve_now()))
            await self.assert_no_workers(app)

    async def test_about_and_mentioned_by(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["triage"])
            self.assertNotIn("About", screen.body_text(model.resolve_now()),
                             "an item without a ref has no About line")
            await pilot.press("escape")
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["question"])
            labels = [str(o.prompt) for o in
                      screen.query_one("#sd-links", OptionList)._options]
            task_title = app.store.items[self.ids["task"]].title
            self.assertIn(f"Mentioned by item c{self.ids['task']} — {task_title}", labels)
            await self.assert_no_workers(app)

    async def test_sources_show_plain_labels_and_hide_key_receipts(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["triage"])
            links = screen.query_one("#sd-links", OptionList)
            labels = [str(links.get_option_at_index(i).prompt)
                      for i in range(links.option_count)]
            self.assertEqual(labels[:5], [
                "Closing message, lines 1–3", "Workflow result, lines 1–3",
                "Task t10", "Plan of t10", f"Commit {self.facts['sha'][:12]}"])
            ids = [links.get_option_at_index(i).id for i in range(links.option_count)]
            self.assertNotIn("src:2", ids)          # the two KEY receipts
            self.assertNotIn("src:3", ids)
            joined = "\n".join(labels)
            self.assertNotIn("KEY", joined)
            self.assertNotIn("sources/", joined)
            self.assertNotRegex(joined, r"[0-9a-f]{16}")
            await self.choose_link(app, pilot, "src:4")     # ids stay source-indexed
            self.assertIn("aitasks/t10_demo.md",
                          str(app.screen.query_one("#pv-title", Static).content))
            await self.assert_no_workers(app)


class MarkdownViewerTests(_AppCase):
    async def test_task_pointer_renders_markdown_literally_and_toggles(self):
        from textual.widgets import Markdown
        from textual.widgets._markdown import MarkdownFence, MarkdownParagraph

        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, self.ids["hostile"])
            await self.choose_link(app, pilot, "src:0")   # task: aitasks/t11_hostile.md
            viewer = app.screen
            self.assertIsInstance(viewer, appmod.PointerViewerScreen)
            md_pane = viewer.query_one("#pv-md")
            area = viewer.query_one("#pv-text", TextArea)
            md = viewer.query_one(Markdown)
            self.assertFalse(md._open_links, "links in a repo file are never opened")
            self.assertTrue(md_pane.display)
            self.assertFalse(area.display)
            self.assertIs(app.focused, md_pane)
            paragraphs = [p._content.plain for p in md.query(MarkdownParagraph)]
            self.assertIn(HOSTILE, paragraphs, "store text is not parsed as markup")
            self.assertTrue(md.query(MarkdownFence), "front matter is a fenced block")
            toggle = viewer.active_bindings.get("m")
            self.assertTrue(toggle is not None and toggle.enabled and toggle.binding.show)
            await pilot.press("m")
            await pilot.pause()
            self.assertFalse(md_pane.display)
            self.assertTrue(area.display)
            self.assertIs(app.focused, area)
            self.assertIn(HOSTILE, area.text)
            await pilot.press("m")
            await pilot.pause()
            self.assertTrue(md_pane.display)
            await self.assert_no_workers(app)

    async def test_line_pointer_starts_raw_and_capture_has_no_markdown(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, self.ids["task"])
            await self.choose_link(app, pilot, "src:2")   # file: docs/notes.md#L3
            viewer = app.screen
            self.assertFalse(viewer.query_one("#pv-md").display)
            area = viewer.query_one("#pv-text", TextArea)
            self.assertTrue(area.display)
            self.assertEqual(area.cursor_location[0], 2)
            await pilot.press("escape")
            await pilot.pause()
            await self.choose_link(app, pilot, "src:3")   # capture
            viewer = app.screen
            self.assertFalse(viewer.query("#pv-md"))
            toggle = viewer.active_bindings.get("m")
            self.assertFalse(toggle is not None and toggle.enabled)
            await self.assert_no_workers(app)


# -- the launcher ----------------------------------------------------------------

# -- item-type tabs (t2334) --------------------------------------------------------

#: The fixture's items per tab, by `ids` name (every state).
TAB_MEMBERS = {
    "triage": {"question", "review", "triage"},
    "tasks": {"task", "push", "dismissed", "done", "hostile", "long", "pushref", "xref",
              "unknowntask", "status_ready", "status_postponed", "status_implementing"},
    "recovery": set(),
    "watches": {"watch", "baddate", "trailwatch"},
    # t2335_5: the Directions tab holds no item.
    "directions": set(),
    # Nor does the Frozen tab.
    "frozen": set(),
}
#: The fixture's items whose state is not `open` (not counted on the strip).
NOT_OPEN = {"question", "dismissed", "done", "unknowntask"}
#: The fixture's directions: `sitrep` (a member and a block) and `board` (a
#: block with situation text only). Neither is `current`, so the Directions
#: tab carries its `!` mark.
FIXTURE_DIRECTIONS = 2
#: The Directions tab's mark while a direction is not current.
FLAG = "!"


def _strip_rows(counts, active: str = "all", flag: str = "", frozen_flag: str = "") -> list:
    flags = {model.DIRECTIONS_KIND: flag, model.FROZEN_KIND: frozen_flag}
    return [(t.id, t.label, t.short, t.mark, n, t.id == active, flags.get(t.kind, ""))
            for t, n in zip(model.LIST_TABS, counts)]


def _strip_line(counts, width: int, flag: str = "", frozen_flag: str = "") -> str:
    return "│".join(text for _id, text, _a in widgets.strip_segments(
        _strip_rows(counts, flag=flag, frozen_flag=frozen_flag), width))


def recover_item(root, tid: str, category: str, inc: str) -> int:
    """A crash-recovery item -- `add` refuses `recover:` refs; only
    `recovery-apply` writes them (the RecoverPickTests recipe)."""
    ctx = (f"- background: recovery fixture\n"
           f"- origin: task=t{tid} incarnation={inc}\n")
    out = writer(root, "recovery-apply", "--ref", f"recover:t{tid}", "--expect-rev", "absent",
                 "--incarnation", inc, "--state", "open",
                 "--outcome", f"{category} · fixture evidence",
                 "--title", f"Recover t{tid} ({category})", "--group", "now",
                 "--checked-at", "now", "--context-file", "-", stdin=ctx)
    return int(out.split(":")[1].split("|")[0][1:])


class ItemTypeTabTests(_Case, unittest.TestCase):
    def setUp(self):
        self.make_copy()
        self.addCleanup(self.drop_copy)
        self.store = model.load_snapshot(self.store_dir).store
        self.checks = model.refresh_checks(self.store)

    def test_every_class_and_kind_lands_in_a_type(self):
        # A new classify key or store kind cannot silently fall out of every tab.
        self.assertEqual(set(model.CLASS_ITEM_TYPE), set(model.NEXT_STEPS))
        for key, kind in model.CLASS_ITEM_TYPE.items():
            self.assertIn(kind, (*model.ITEM_TYPES, model.BY_KIND), key)
        self.assertEqual(set(model.KIND_ITEM_TYPE), set(st.KINDS))
        self.assertTrue(set(model.KIND_ITEM_TYPE.values()) <= set(model.ITEM_TYPES))
        item_tabs = [t for t in model.LIST_TABS if t.kind == "items"]
        self.assertEqual([t.item_type for t in item_tabs[1:]], list(model.ITEM_TYPES))
        self.assertIsNone(model.LIST_TABS[0].item_type)
        # The non-item tabs come last.
        self.assertEqual([t.id for t in model.LIST_TABS if t.kind != "items"],
                         ["directions", "frozen"])
        self.assertEqual([t.kind for t in model.LIST_TABS[-2:]],
                         [model.DIRECTIONS_KIND, model.FROZEN_KIND])

    def test_marks_and_shorts_are_distinct(self):
        for field in ("id", "label", "short", "mark"):
            values = [getattr(t, field) for t in model.LIST_TABS]
            self.assertEqual(len(set(values)), len(values), field)
        for tab in model.LIST_TABS:
            self.assertEqual(widgets.cell_len(tab.mark), 1, tab.id)

    def test_every_item_is_in_exactly_one_type_tab(self):
        self.assertEqual(set().union(*TAB_MEMBERS.values()), set(self.ids))
        for name, num in self.ids.items():
            item, check = self.store.items[num], self.checks.get(num)
            holders = [t.id for t in model.LIST_TABS[1:] if t.holds(item, check)]
            want = [k for k, names in TAB_MEMBERS.items() if name in names]
            self.assertEqual(holders, want, name)
            self.assertEqual(len(holders), 1, name)
            self.assertTrue(model.LIST_TABS[0].holds(item, check), name)
            self.assertFalse(model.tab_by_id("directions").holds(item, check), name)
            self.assertFalse(model.tab_by_id("frozen").holds(item, check), name)

    def test_recovery_items_open_and_closed(self):
        for state in ("open", "done", "dismissed", "unknown"):
            item = _item(kind="task", ref="recover:t42", title="R", state=state,
                         outcome="crashed · x")
            self.assertEqual(model.item_type(item), "recovery", state)
        self.assertEqual(model.item_type(_item(kind="question", state="unknown")), "triage")
        self.assertEqual(model.item_type(_item(kind="action", state="done")), "tasks")
        self.assertEqual(model.item_type(_item(kind="nonsense", state="open")), "tasks")

    def test_a_review_title_alone_is_not_a_review(self):
        """`>t` accepts only what a script wrote; the same title typed by the
        agent is a question to decide, still on the Triage tab."""
        title = "Analyze unparsed agent output of t42"
        by_script = _item(kind="question", title=title, state="open", derived="script")
        by_agent = _item(kind="question", title=title, state="open", derived="agent")
        self.assertEqual(model.classify(by_script), "review")
        self.assertEqual(model.classify(by_agent), "decide")
        self.assertEqual(model.item_type(by_agent), "triage")

    def test_counts_are_open_items_only(self):
        counts = model.tab_counts(self.store, self.checks)
        want = {k: len(names - NOT_OPEN) for k, names in TAB_MEMBERS.items()}
        want["all"] = len(set(self.ids) - NOT_OPEN)
        want["directions"] = FIXTURE_DIRECTIONS
        want["frozen"] = 0     # the app counts the agents itself
        self.assertEqual(counts, want)
        self.assertEqual(model.tab_counts(None, {}), {t.id: 0 for t in model.LIST_TABS})

    def test_layouts_by_width(self):
        counts = [14, 2, 9, 0, 3, 2, 5]
        self.assertEqual(_strip_line(counts, 100),
                         " All 14 │ Triage 2 │ Tasks 9 │ Recovery 0 │ Watches 3 "
                         "│ Directions 2 │ Frozen 5 ")
        self.assertEqual(_strip_line(counts, 62),
                         " All 14 │ Tri 2 │ Tsk 9 │ Rec 0 │ Wat 3 │ Dir 2 │ Frz 5 ")
        self.assertEqual(_strip_line(counts, 45), "All14│Tri2│Tsk9│Rec0│Wat3│Dir2│Frz5")
        self.assertEqual(_strip_line(counts, 35), "All14│Tri2│Tsk9│Rec0│Wat3│Dir2│Frz5")
        self.assertEqual(_strip_line(counts, 30), "A14│?2│T9│R0│W3│D2│F5")
        self.assertEqual(_strip_line(counts, 0),
                         " All 14 │ Triage 2 │ Tasks 9 │ Recovery 0 │ Watches 3 "
                         "│ Directions 2 │ Frozen 5 ",
                         "an unknown width draws the full labels")

    def test_the_flag_follows_the_count_in_every_layout(self):
        # t2335_5: the Directions tab's `!` (a direction is not current).
        counts = [14, 2, 9, 0, 3, 2, 5]
        self.assertEqual(_strip_line(counts, 100, FLAG, FLAG),
                         " All 14 │ Triage 2 │ Tasks 9 │ Recovery 0 │ Watches 3 "
                         "│ Directions 2! │ Frozen 5! ")
        self.assertEqual(_strip_line(counts, 36, FLAG), "All14│Tri2│Tsk9│Rec0│Wat3│Dir2!│Frz5")
        self.assertEqual(_strip_line(counts, 30, FLAG, FLAG), "A14│?2│T9│R0│W3│D2!│F5!")
        # Capped: the flag is budgeted, never cut.
        line = _strip_line([10000] * 7, 30, FLAG, FLAG)
        self.assertEqual(line, "A9+│?9+│T9+│R9+│W9+│D+!│F+!")
        self.assertLessEqual(widgets.cell_len(line), 30)
        # A six-tuple row (no flag element) draws as before.
        rows6 = [r[:6] for r in _strip_rows(counts)]
        self.assertEqual(widgets.strip_segments(rows6, 100),
                         widgets.strip_segments(_strip_rows(counts), 100))

    def test_mnemonic_layouts_keep_seven_distinct_targets_at_30(self):
        cases = [
            ([300, 100, 100, 100, 100, 7, 3], "", "",
             "A300│?100│T100│R100│W100│D7│F3"),                     # exact 3-digit
            ([300, 100, 100, 100, 100, 7, 3], FLAG, FLAG,
             "A9+│?9+│T9+│R9+│W9+│D7!│F3!"),
            ([2000, 1000, 1000, 0, 0, 3, 0], FLAG, "",
             "A2000│?1000│T1000│R0│W0│D3!│F0"),                     # equal 4-digit
            ([10000, 1000, 1000, 100, 7900, 12, 40], "", "",
             "A9+│?9+│T9+│R9+│W9+│D12│F40"),                        # mixed
            ([10000] * 7, "", "", "A9+│?9+│T9+│R9+│W9+│D9+│F9+"),   # overflow
            ([10000] * 7, FLAG, FLAG, "A9+│?9+│T9+│R9+│W9+│D+!│F+!"),
            ([30010, 10000, 10000, 10000, 10, 4, 2], "", FLAG,
             "A9+│?9+│T9+│R9+│W10│D4│F2!"),
        ]
        for counts, flag, frozen_flag, want in cases:
            with self.subTest(counts=counts, flag=flag, frozen_flag=frozen_flag):
                segs = widgets.strip_segments(
                    _strip_rows(counts, flag=flag, frozen_flag=frozen_flag), 30)
                line = "│".join(text for _i, text, _a in segs)
                self.assertEqual(line, want)
                self.assertLessEqual(widgets.cell_len(line), 30)
                self.assertEqual([i for i, _t, _a in segs], [t.id for t in model.LIST_TABS])
                texts = [t for _i, t, _a in segs]
                self.assertEqual(len(set(texts)), 7, "distinguishable")
        # Seven tabs fit the capped layout from 27 cells (7 x 3 + 6 separators).
        self.assertEqual(widgets.cell_len(_strip_line([10000] * 7, 27)), 27)
        self.assertEqual(_strip_line([10000] * 7, 27), "A9+│?9+│T9+│R9+│W9+│D9+│F9+")


#: A 30-column pane tall enough that the screen does not scroll: at 30x16 the
#: wrapped header overflows the screen, whose vertical scrollbar then leaves
#: the strip 28 cells.
NARROW = (30, 40)


class TabTests(_AppCase):
    @staticmethod
    def strip(app):
        return app.screen_stack[0].query_one("#st-tabs", widgets.ItemTabStrip)

    @staticmethod
    def header(app) -> str:
        return str(app.screen_stack[0].query_one("#st-status", Static).content)

    def names_in(self, app) -> set:
        by_cid = {f"c{n}": name for name, n in self.ids.items()}
        return {by_cid.get(cid, cid) for cid in app._order}

    def active_segment(self, strip) -> str:
        reverse = [strip.drawn.plain[s.start:s.end] for s in strip.drawn.spans
                   if "reverse" in str(s.style)]
        self.assertEqual(len(reverse), 1, strip.drawn_text)
        return reverse[0]

    @staticmethod
    def rendered_line(strip) -> str:
        """The strip's row as Textual renders it after layout (not the text
        handed to it): what the user sees, clipping included."""
        return "".join(seg.text for seg in strip.render_line(0))

    def assert_rendered_whole(self, strip) -> None:
        """Every tab is on screen, unclipped: the rendered row is the drawn
        text (no ellipsis), within the strip's width, and every span ends
        inside it."""
        width = strip.size.width
        line = self.rendered_line(strip)
        self.assertLessEqual(widgets.cell_len(line), width)
        self.assertEqual(line.rstrip(), strip.drawn_text.rstrip())
        self.assertNotIn("…", line)
        self.assertEqual([t for _s, _e, t in strip.spans], [t.id for t in model.LIST_TABS])
        for start, end, tab_id in strip.spans:
            self.assertLessEqual(end, width, tab_id)

    @staticmethod
    def layout_for_width(strip) -> str:
        return "│".join(t for _i, t, _a in
                        widgets.strip_segments(strip._rows, strip.size.width))

    async def settle(self, pilot, strip, rounds: int = 100) -> None:
        """Pause until the strip has redrawn for the width it now has. A resize
        (here: the screen scrollbar appearing) reaches the strip as a queued
        Resize event, so under load the size can change a few frames before
        the redraw. Bounded: a strip that never redraws fails the caller's
        assertions."""
        for _ in range(rounds):
            if strip.drawn_text == self.layout_for_width(strip):
                return
            await pilot.pause()

    async def click_tab(self, pilot, app, tab_id: str) -> None:
        start, end, _t = next(sp for sp in self.strip(app).spans if sp[2] == tab_id)
        await pilot.click("#st-tabs", offset=((start + end - 1) // 2, 0))
        await pilot.pause()

    async def test_arrows_cycle_and_wrap_and_filter_the_rows(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            strip = self.strip(app)
            self.assertEqual(app._tab, "all")
            self.assertTrue(strip.drawn_text.startswith(" All 14 "), strip.drawn_text)
            self.assertEqual(self.active_segment(strip), " All 14 ")
            open_all = set(self.ids) - {"done", "dismissed"}
            self.assertEqual(self.names_in(app), open_all)
            for tab in model.LIST_TABS[1:]:
                await pilot.press("right")
                await pilot.pause()
                self.assertEqual(app._tab, tab.id)
                self.assertEqual(self.names_in(app),
                                 TAB_MEMBERS[tab.id] - {"done", "dismissed"}, tab.id)
                self.assertTrue(self.active_segment(strip).startswith(f" {tab.label} "))
            await pilot.press("right")
            await pilot.pause()
            self.assertEqual(app._tab, "all", "right wraps")
            await pilot.press("left")
            await pilot.pause()
            self.assertEqual(app._tab, "frozen", "left wraps to the last tab")
            await self.assert_no_workers(app)

    async def test_an_empty_tab_is_selectable_and_highlights_nothing(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            for _ in range(3):
                await pilot.press("right")
            await pilot.pause()
            self.assertEqual(app._tab, "recovery")
            self.assertIn(" Recovery 0 ", self.strip(app).drawn_text)
            ol = self.main_list(app)
            self.assertEqual([ol.get_option_at_index(i).id for i in range(ol.option_count)],
                             ["empty"])
            self.assertTrue(ol.get_option("empty").disabled)
            self.assertIn("Nothing in Recovery.", self.label(ol, "empty"))
            self.assertIsNone(ol.highlighted)
            self.assertFalse(app.check_action("open_item", ()))
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod._SitrepScreen)

    async def test_zero_open_still_lists_the_unknown_row(self):
        for name in ("triage", "review"):
            writer(self.root, "set-state", f"c{self.ids[name]}", "done",
                   "--outcome", "handled")
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("right")
            await pilot.pause()
            self.assertEqual(app._tab, "triage")
            self.assertIn(" Triage 0 ", self.strip(app).drawn_text)
            self.assertEqual(self.names_in(app), {"question"})

    async def test_a_recovery_item_shows_in_recovery_after_a_reload(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            for _ in range(3):
                await pilot.press("right")
            await pilot.pause()
            num = recover_item(self.root, "30", "crashed", "0123456789ab")
            await app._poll_store()
            await pilot.pause()
            self.assertEqual(app._tab, "recovery", "a reload keeps the tab")
            self.assertIn(" Recovery 1 ", self.strip(app).drawn_text)
            self.assertEqual(app._order, [f"c{num}"])
            self.assertEqual(self.main_list(app).highlighted_option.id, f"c{num}")

    async def test_a_recovery_items_origin_shows_its_episode(self):
        # t2357: the `incarnation` origin key is labelled and kept in the column,
        # never glued to its id ("  incarnation0123456789ab").
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            num = recover_item(self.root, "30", "crashed", "0123456789ab")
            await app._poll_store()
            await pilot.pause()
            screen = await self.open_details(app, pilot, num)
            body = str(screen.query_one("#sd-body", Static).content)
            self.assertIn("Origin\n  Task      t30\n  Episode   0123456789ab", body)
            self.assertNotIn("incarnation", body)

    async def test_narrow_strip_keeps_every_target_and_clicks_select(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.resize_terminal(*NARROW)
            await pilot.pause()
            strip = self.strip(app)
            await self.settle(pilot, strip)
            self.assertEqual(strip.size.width, 30)
            # Seven tabs and the Directions mark: the mnemonic layout at 30.
            self.assertEqual(strip.drawn_text, "A14│?2│T9│R0│W3│D2!│F0")
            self.assert_rendered_whole(strip)
            self.assertEqual(self.active_segment(strip), "A14")
            for tab in reversed(model.LIST_TABS):
                await self.click_tab(pilot, app, tab.id)
                self.assertEqual(app._tab, tab.id)
                self.assertTrue(self.active_segment(strip).startswith(tab.mark))
            await pilot.resize_terminal(*SIZE)
            await pilot.pause()
            await self.settle(pilot, strip)
            self.assertTrue(strip.drawn_text.startswith(" All 14 │ Triage 2 "))

    async def test_large_counts_rendered_and_clicked_at_30(self):
        cases = [
            ({"all": 300, "triage": 100, "tasks": 100, "recovery": 100,
              "watches": 100, "directions": 7}, "A9+│?9+│T9+│R9+│W9+│D7!│F0"),
            ({"all": 10000, "triage": 1000, "tasks": 1000, "recovery": 100,
              "watches": 7900, "directions": 12}, "A9+│?9+│T9+│R9+│W9+│D+!│F0"),
            ({t.id: 10000 for t in model.LIST_TABS}, "A9+│?9+│T9+│R9+│W9+│D+!│F0"),
        ]
        for counts, want in cases:
            with self.subTest(want=want), \
                    mock.patch.object(model, "tab_counts", return_value=counts):
                app = self.make_app()
                async with app.run_test(size=NARROW) as pilot:
                    await pilot.pause()
                    strip = self.strip(app)
                    await self.settle(pilot, strip)
                    self.assertEqual(strip.size.width, 30)
                    for tab, segment in zip(model.LIST_TABS, want.split("│")):
                        await self.click_tab(pilot, app, tab.id)
                        self.assertEqual(app._tab, tab.id)
                        self.assertEqual(strip.drawn_text, want)
                        self.assertLessEqual(widgets.cell_len(strip.drawn_text), 30)
                        self.assert_rendered_whole(strip)
                        self.assertEqual(self.active_segment(strip), segment)

    #: A pane short enough that the main screen overflows and scrolls (the
    #: top rows are fixed, so the stack overflows only below ~14 rows).
    OVERFLOW_SIZE = (30, 12)

    async def test_a_short_pane_that_scrolls_keeps_every_tab(self):
        """On a pane this short the main screen overflows, and its scrollbar
        leaves the strip fewer than 30 cells. The layout follows the cells it
        really has, and every count and click target stays on screen."""
        counts = {"all": 10000, "triage": 1000, "tasks": 1000, "recovery": 100,
                  "watches": 7900, "directions": 12}
        with mock.patch.object(model, "tab_counts", return_value=counts):
            app = self.make_app()
            async with app.run_test(size=self.OVERFLOW_SIZE) as pilot:
                await pilot.pause()
                strip = self.strip(app)
                await self.settle(pilot, strip)
                screen = app.screen_stack[0]
                self.assertGreater(screen.max_scroll_y, 0, "the main screen overflows")
                self.assertTrue(screen.show_vertical_scrollbar)
                self.assertLess(strip.size.width, 30, "the screen scrollbar takes cells")
                counts["frozen"] = 0     # the app's own count
                self.assertEqual(strip.drawn_text, "".join(
                    t if i == 0 else "│" + t for i, (_id, t, _a) in enumerate(
                        widgets.strip_segments(
                            [(t.id, t.label, t.short, t.mark, counts[t.id], False,
                              FLAG if t.kind == model.DIRECTIONS_KIND else "")
                             for t in model.LIST_TABS], strip.size.width))))
                self.assert_rendered_whole(strip)
                for tab in model.LIST_TABS:
                    await self.click_tab(pilot, app, tab.id)
                    await self.settle(pilot, strip)
                    self.assertEqual(app._tab, tab.id)
                    self.assertEqual(strip.drawn_text, self.layout_for_width(strip))
                    self.assert_rendered_whole(strip)

    async def test_d_composes_with_the_tab(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("right", "right")
            await pilot.pause()
            self.assertEqual(app._tab, "tasks")
            self.assertIn("· 1 done, 1 dismissed hidden", self.header(app))
            before = self.names_in(app)
            await pilot.press("d")
            await pilot.pause()
            self.assertEqual(self.names_in(app) - before, {"done", "dismissed"})
            await pilot.press("right", "right")
            await pilot.pause()
            self.assertEqual(app._tab, "watches")
            self.assertEqual(self.names_in(app), TAB_MEMBERS["watches"])
            await pilot.press("d")
            await pilot.pause()
            self.assertEqual(self.names_in(app), TAB_MEMBERS["watches"])
            self.assertNotIn("hidden", self.header(app), "no closed watch to report")

    async def test_the_label_filter_composes_with_the_tab(self):
        labelled = _added(writer(self.root, "add", "--kind", "task", "--title",
                                 "t11 labelled", "--ref", "t11", "--group", "next"))
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("right", "right")
            await pilot.pause()
            tasks_shown = set(app._order)
            self.assertIn(f"c{labelled}", tasks_shown)
            await pilot.press("f")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.actions.LabelFilterDialog)
            app.screen.query_one("#lf-list").select("sitrep")
            await pilot.press("enter")
            await pilot.pause()
            self.assertEqual(app._label_filter, frozenset({"sitrep"}))
            self.assertEqual(app._order, [f"c{labelled}"])
            head = self.header(app)
            self.assertIn("filtered by: sitrep", head)
            self.assertIn(f"· {len(tasks_shown) - 1} hidden (F clears)", head)
            self.assertIn(" Tasks 10 ", self.strip(app).drawn_text,
                          "the count ignores the label filter")
            await pilot.press("left")
            await pilot.pause()
            self.assertEqual(app._tab, "triage")
            ol = self.main_list(app)
            self.assertEqual(ol.option_count, 1)
            self.assertEqual(ol.get_option_at_index(0).id, "empty")
            self.assertIsNone(ol.highlighted)
            self.assertIn(f"· {len(TAB_MEMBERS['triage'])} hidden (F clears)", self.header(app))

    async def test_a_reload_keeps_the_tab_and_the_selection(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("right", "right")
            await pilot.pause()
            cid = f"c{self.ids['pushref']}"
            self.select(app, cid)
            writer(self.root, "add", "--kind", "task", "--title", "Brand new", "--group", "now")
            await app._poll_store()
            await pilot.pause()
            self.assertEqual(app._tab, "tasks")
            ol = self.main_list(app)
            self.assertEqual(ol.highlighted_option.id, cid)
            pos = app._order.index(cid)
            expected = app._order[pos + 1]
            writer(self.root, "dismiss", cid, "--outcome", "user: gone")
            await app._poll_store()
            await pilot.pause()
            self.assertEqual(app._tab, "tasks")
            self.assertNotIn(cid, app._order)
            self.assertEqual(ol.highlighted_option.id, expected, "nearest row in the tab")

    async def test_a_tab_switch_keeps_a_shown_item_else_goes_to_the_top(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            ol = self.main_list(app)
            cid = f"c{self.ids['triage']}"
            self.select(app, cid)
            await pilot.press("right")
            await pilot.pause()
            self.assertEqual(app._tab, "triage")
            self.assertEqual(ol.highlighted_option.id, cid)
            await pilot.press("right")
            await pilot.pause()
            self.assertEqual(app._tab, "tasks")
            self.assertEqual(ol.highlighted_option.id, app._order[0])
            await pilot.press("right", "right")
            await pilot.pause()
            self.assertEqual(app._tab, "watches")
            self.assertEqual(ol.highlighted_option.id, app._order[0],
                             "from the empty Recovery tab to the first row")

    async def test_arrows_fall_through_on_sub_screens(self):
        # A labelled task, so the label dialog can open.
        writer(self.root, "add", "--kind", "task", "--title", "t11 labelled",
               "--ref", "t11", "--group", "next")
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, self.ids["task"])
            for key in ("left", "right"):
                await pilot.press(key)
                await pilot.pause()
                self.assertEqual(app._tab, "all", key)
                self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            # The source viewer's TextArea still gets the arrows.
            await self.choose_link(app, pilot, "src:2")
            self.assertIsInstance(app.screen, appmod.PointerViewerScreen)
            area = app.screen.query_one("#pv-text", TextArea)
            area.focus()
            await pilot.pause()
            row, col = area.cursor_location
            await pilot.press("right")
            await pilot.pause()
            self.assertEqual(area.cursor_location, (row, col + 1))
            self.assertEqual(app._tab, "all")
            await pilot.press("escape", "escape")
            await pilot.pause()
            # The label dialog: the arrows stay inside it.
            self.assertIsInstance(app.screen, appmod._SitrepScreen)
            await pilot.press("f")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.actions.LabelFilterDialog)
            await pilot.press("right", "left")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.actions.LabelFilterDialog)
            self.assertEqual(app._tab, "all")
            await self.assert_no_workers(app)

    async def test_a_remapped_key_steps_the_tab(self):
        import keybinding_registry
        keybinding_registry._reset_for_tests()
        self.addCleanup(keybinding_registry._reset_for_tests)
        # `down` is also bound by the focused list (cursor_down): the tab
        # binding must still win, which only `priority` gives it.
        keybinding_registry._OVERRIDES_CACHE = {"sitrep_tui": {"next_tab": "N",
                                                               "prev_tab": "down"}}
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertIs(app.focused, self.main_list(app))
            await pilot.press("N")
            await pilot.pause()
            self.assertEqual(app._tab, "triage")
            await pilot.press("down")
            await pilot.pause()
            self.assertEqual(app._tab, "all", "a key the focused list claims")
            self.assertEqual(app.screen.active_bindings["down"].binding.action, "prev_tab")

    async def test_the_footer_shows_next_tab_over_the_lists_own_right(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertIs(app.focused, self.main_list(app))
            right = app.screen.active_bindings["right"].binding
            self.assertEqual((right.action, right.description, right.show),
                             ("next_tab", "Next tab", True))
            footer = " ".join(str(w.render()) for w in app.screen.query("FooterKey"))
            self.assertIn("Next tab", footer)
            await self.open_details(app, pilot, self.ids["task"])
            footer = " ".join(str(w.render()) for w in app.screen.query("FooterKey"))
            self.assertNotIn("Next tab", footer, "inert, hence hidden, on details")


# -- the Directions tab (t2335_5) ---------------------------------------------------

STORE_V3 = REPO / "tests" / "fixtures" / "sitrep" / "store_v3"


def _mem_store(rows, directions=None) -> st.TodoStore:
    """An in-memory store: ``rows`` are ``(num, state, group, ref, direction)``."""
    store = st.TodoStore()
    for num, state, group, ref, direction in rows:
        store.items[num] = st.Item(num, num, "task", state, group, "never", ref,
                                   "script", "", f"item {num}")
        if direction:
            store.contexts[num] = st.ContextEntry(background="b", origin=[("agent", "a")],
                                                  direction=direction)
    store.directions.update(directions or {})
    return store


class DirectionModelTests(_Case, unittest.TestCase):
    def setUp(self):
        self.make_copy(_DirFixture.template())
        self.addCleanup(self.drop_copy)
        patcher = mock.patch.dict(os.environ, {"AITASK_SITREP_NOW": NOW})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dids = _DirFixture.ids
        self.store = model.load_snapshot(self.store_dir).store
        self.views = {v.slug: v for v in dirs.direction_views(self.store)}

    def test_order_is_ranked_then_unranked_by_slug(self):
        views = dirs.direction_views(self.store)
        self.assertEqual([v.slug for v in views], DIRECTIONS_ORDER)
        self.assertEqual([v.rank for v in views], [1, 2, 0, 0, 0])
        self.assertEqual(dirs.direction_views(None), [])

    def test_each_freshness_state(self):
        v = self.views
        self.assertEqual((v["alpha"].freshness, v["alpha"].drift), ("current", ()))
        self.assertEqual(v["beta"].freshness, "stale")
        self.assertEqual(v["beta"].drift, (("task_archived", 3, ("t2298", "t2299")),))
        self.assertEqual(v["board"].freshness, "unknown", "a block never checked")
        # A direction with members and no block has no record: the refresh's
        # own verdict for it is stale / never_summarized.
        self.assertFalse(v["gamma"].has_record)
        self.assertEqual((v["gamma"].freshness, v["gamma"].rev), ("stale", 0))
        self.assertEqual(v["gamma"].drift, (("never_summarized", 0, ()),))
        self.assertTrue(dirs.needs_attention(list(v.values())))
        self.assertFalse(dirs.needs_attention([v["alpha"]]))
        self.assertEqual([dirs.freshness_word(x) for x in ("current", "stale", "unknown",
                                                           "odd")],
                         ["current", "STALE", "unknown", "odd"])

    def test_every_refresh_reason_code_has_text(self):
        self.assertEqual(set(dirs.REASON_TEXT), set(SD.VOCABULARY))
        for code, text in dirs.REASON_TEXT.items():
            self.assertTrue(text and text != code, code)

    def test_reason_rendering(self):
        self.assertEqual(dirs.reason_text(("task_archived", 3, ["t1", "t2"])),
                         "task archived: t1, t2 (+1 more)")
        self.assertEqual(dirs.reason_text(("member_added", 1, ["c4"])), "item added: c4")
        self.assertEqual(dirs.reason_text(("inputs_changed", 0, [])), "inputs changed")
        self.assertEqual(dirs.reason_text(("trail_stale", 4, [])), "trail drifted (4)")
        self.assertEqual(dirs.reason_text(("brand_new_code", 2, ["x"])),
                         "brand_new_code: x (+1 more)", "an unknown code is shown raw")
        self.assertEqual(dirs.reason_text("garbage"), "garbage", "never raises")

    def test_rows_are_two_lines_and_the_second_follows_the_freshness(self):
        now = model.resolve_now()
        rows = {slug: dirs.direction_row_text(v, now).split("\n")
                for slug, v in self.views.items()}
        for slug, lines in rows.items():
            self.assertEqual(len(lines), 2, slug)
            self.assertTrue(lines[1].startswith(dirs.LINE2_INDENT), slug)
        self.assertEqual(rows["alpha"][1].strip(), "Alpha is on track; t30 lands next.")
        self.assertEqual(rows["beta"][1].strip(), "task archived: t2298, t2299 (+1 more)",
                         "a STALE row shows its first drift reason, not the summary")
        self.assertEqual(rows["gamma"][1].strip(), "never summarised")
        self.assertEqual(rows["board"][1].strip(), "(no summary yet)")
        self.assertIn("current", rows["alpha"][0])
        self.assertIn("1h ago", rows["alpha"][0])
        self.assertIn("3 items", rows["alpha"][0])
        self.assertIn("t30", rows["alpha"][0])
        self.assertTrue(rows["alpha"][0].endswith("Alpha work"))
        self.assertTrue(rows["beta"][0].startswith("2  STALE"))
        self.assertTrue(rows["beta"][0].endswith(" beta"), "no title: the slug")
        self.assertTrue(rows["gamma"][0].startswith("-  STALE"), "unranked")

    def test_header_and_rows_align(self):
        header = dirs.direction_header_text()
        line1 = dirs.direction_row_text(self.views["alpha"], model.resolve_now()).split("\n")[0]
        for heading, value in (("Fresh", "current"), ("Items", "3 items"), ("Next", "t30"),
                               ("Direction", "Alpha work")):
            self.assertEqual(line1.index(value), header.index(heading), heading)
        long_next = dataclasses_replace(self.views["alpha"], next="proj#1234_56")
        line1 = dirs.direction_row_text(long_next, model.resolve_now()).split("\n")[0]
        self.assertEqual(line1.index("Alpha work"), header.index("Direction"),
                         "a long next is cut to its cell")
        self.assertIn("proj#1234…", line1)

    def test_a_rank_keeps_all_its_digits_and_the_columns_align(self):
        base_view = self.views["alpha"]
        views = [dataclasses_replace(base_view, slug=f"r{n}", rank=n) for n in (1, 100, 101)]
        rank_w = dirs.rank_width(views)
        self.assertEqual(rank_w, 3)
        self.assertEqual(dirs.rank_width([self.views["gamma"]]), 2, "the minimum")
        header = dirs.direction_header_text(rank_w)
        now = model.resolve_now()
        firsts = [dirs.direction_row_text(v, now, rank_w).split("\n")[0] for v in views]
        self.assertEqual([f.split()[0] for f in firsts], ["1", "100", "101"],
                         "never cut to 1…")
        for line in firsts:
            self.assertEqual(line.index("current"), header.index("Fresh"))
            self.assertEqual(line.index("Alpha work"), header.index("Direction"))

    def test_the_highlight_set(self):
        ids, unsendable = dirs.direction_task_ids(self.store, "alpha")
        self.assertEqual(ids, ["30", "aitasks#12_3"])
        self.assertEqual(unsendable, ["Mobile#42"])
        store = _mem_store([(1, "open", "now", "t5", "d"), (2, "done", "now", "t6", "d"),
                            (3, "unknown", "next", "t5", "d"),
                            (4, "open", "now", "recover:t7", "d"),
                            (5, "open", "now", "mobile.app#9", "d"),
                            (6, "open", "now", "push:main@abcdef1", "d"),
                            (7, "open", "now", "proj#t8_2", "d")])
        self.assertEqual(dirs.direction_task_ids(store, "d"),
                         (["5", "7", "proj#8_2"], ["mobile.app#9"]),
                         "closed skipped, duplicate collapsed, recover named, a "
                         "push ref is no task")
        self.assertEqual(dirs.direction_task_ids(None, "d"), ([], []))

    def test_the_title_sent_is_never_the_slug_fallback(self):
        self.assertEqual(dirs.highlight_title(self.views["alpha"]), "Alpha work")
        self.assertIsNone(dirs.highlight_title(self.views["beta"]), "untitled")
        self.assertEqual(self.views["beta"].title, "beta", "displayed as the slug")
        ok = dataclasses_replace(self.views["alpha"], record_title="x" * 120)
        self.assertEqual(dirs.highlight_title(ok), "x" * 120)

    def test_current_rev(self):
        self.assertEqual(dirs.current_rev(self.store, "gamma"), 0)
        self.assertEqual(dirs.current_rev(self.store, "alpha"),
                         self.store.directions["alpha"].rev)
        self.assertIsNone(dirs.current_rev(self.store, "nope"))
        self.assertIsNone(dirs.current_rev(None, "alpha"))

    def test_counts_and_texts(self):
        self.assertEqual(model.tab_counts(self.store)["directions"], len(DIRECTIONS_ORDER))
        self.assertEqual(dirs.unassigned_text(1), "1 item in no direction")
        self.assertEqual(dirs.unassigned_text(0), "0 items in no direction")

    def test_a_format_3_store_reads(self):
        snap = model.load_snapshot(str(STORE_V3))
        self.assertEqual(snap.todo_error, "")
        views = dirs.direction_views(snap.store)
        # Its recovery item names `sitrep` explicitly, so no crashed-agents.
        self.assertEqual([v.slug for v in views], ["board", "sitrep"])
        for v in views:
            self.assertEqual(v.rev, 0, v.slug)
            self.assertEqual(len(dirs.direction_row_text(v, model.resolve_now())
                                 .split("\n")), 2)


def dataclasses_replace(view, **kw):
    import dataclasses
    return dataclasses.replace(view, **kw)


class _DirAppCase(_AppCase):
    def setUp(self):
        self.make_copy(_DirFixture.template())
        self.addCleanup(self.drop_copy)
        patcher = mock.patch.dict(os.environ, {"AITASK_SITREP_NOW": NOW})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dids = _DirFixture.ids

    async def to_dirs(self, app, pilot) -> None:
        app._select_tab("directions")
        await pilot.pause()

    def row_ids(self, app) -> list:
        ol = self.main_list(app)
        return [ol.get_option_at_index(i).id for i in range(ol.option_count)]

    def select_row(self, app, oid: str) -> None:
        ol = self.main_list(app)
        ol.highlighted = ol.get_option_index(oid)
        app.refresh_bindings()

    async def open_direction(self, app, pilot, slug: str):
        self.select_row(app, f"dir:{slug}")
        await pilot.press("enter")
        await pilot.pause()
        self.assertIsInstance(app.screen, appmod.DirectionDetailScreen)
        return app.screen


class DirectionsTabTests(_DirAppCase):
    async def test_the_tab_counts_directions_with_a_mark(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            strip = app.screen_stack[0].query_one("#st-tabs", widgets.ItemTabStrip)
            self.assertEqual(strip.spans[-2][2], "directions")
            self.assertIn("│ Directions 5! │", strip.drawn_text)
            with mock.patch.object(appmod.dirs, "needs_attention", return_value=False):
                app._render_tabs()
            self.assertIn("│ Directions 5 │", strip.drawn_text)

    async def test_rows_in_order_then_the_no_direction_line(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.to_dirs(app, pilot)
            self.assertEqual(self.row_ids(app),
                             [f"dir:{s}" for s in DIRECTIONS_ORDER] + ["unassigned"])
            ol = self.main_list(app)
            self.assertEqual(ol.highlighted_option.id, "dir:alpha", "first row on switch")
            self.assertEqual(self.label(ol, "dir:alpha").count("\n"), 1)
            n = len(st.unassigned_items(app.store))
            self.assertEqual(self.label(ol, "unassigned"), dirs.unassigned_text(n))
            self.assertFalse(ol.get_option("unassigned").disabled)
            columns = str(app.screen_stack[0].query_one("#st-columns", Static).content)
            self.assertEqual(columns, dirs.direction_header_text())
            self.assertEqual(app._order, [], "no item rows on this tab")

    async def test_the_empty_state_names_the_effective_key(self):
        import keybinding_registry
        real = keybinding_registry.resolve_key

        def remap(scope, action, default=None):
            return "X" if action == "request_directions" else real(scope, action, default)

        app = self.make_app()
        with mock.patch.object(appmod.dirs, "direction_views", return_value=[]), \
                mock.patch.object(keybinding_registry, "resolve_key", side_effect=remap):
            async with app.run_test(size=SIZE) as pilot:
                await pilot.pause()
                await self.to_dirs(app, pilot)
                self.assertEqual(self.row_ids(app), ["dirnone", "unassigned"])
                ol = self.main_list(app)
                self.assertTrue(ol.get_option("dirnone").disabled)
                self.assertIn("press X to ask the agent to propose them (>d)",
                              self.label(ol, "dirnone"))
                self.assertEqual(ol.highlighted_option.id, "unassigned")

    async def test_the_no_direction_line_opens_all_filtered_and_f_or_a_switch_clears(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            want = {f"c{n}" for n in st.unassigned_items(app.store)}
            await self.to_dirs(app, pilot)
            self.select_row(app, "unassigned")
            await pilot.press("enter")
            await pilot.pause()
            self.assertEqual(app._tab, "all")
            self.assertTrue(app._unassigned_only)
            self.assertEqual(set(app._order), want, "exactly the items in no direction")
            header = str(app.screen_stack[0].query_one("#st-status", Static).content)
            self.assertIn("in no direction (F clears)", header)
            self.assertTrue(app.check_action("clear_label_filter", ()))
            await pilot.press("F")
            await pilot.pause()
            self.assertFalse(app._unassigned_only)
            self.assertGreater(len(app._order), len(want))
            # Again, then a tab switch clears it too.
            await self.to_dirs(app, pilot)
            self.select_row(app, "unassigned")
            await pilot.press("enter")
            await pilot.pause()
            self.assertTrue(app._unassigned_only)
            await pilot.press("right")
            await pilot.pause()
            self.assertFalse(app._unassigned_only)

    async def test_enter_opens_the_details_with_groups_and_trails(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.to_dirs(app, pilot)
            screen = await self.open_direction(app, pilot, "alpha")
            body = screen.body_text(model.resolve_now())
            for want in ("Rank        1", "Freshness   current · checked", "Next        t30",
                         "Items       3 open, 3 in all", "Trails      1 linked",
                         "Alpha is on track; t30 lands next."):
                self.assertIn(want, body)
            links = screen.query_one("#dd-links", OptionList)
            ids = [links.get_option_at_index(i).id for i in range(links.option_count)]
            d = self.dids
            self.assertEqual(ids, ["hdr:now", f"item:{d['a_now']}", "hdr:next",
                                   f"item:{d['a_next']}", "hdr:waiting",
                                   f"item:{d['a_wait']}", "trail:art:trail-demo"])
            self.assertEqual([str(links.get_option(h).prompt) for h in
                              ("hdr:now", "hdr:next", "hdr:waiting")],
                             ["Now (1)", "Next (1)", "Waiting (1)"])
            self.assertEqual(screen.direction_slug, "alpha")
            self.assertEqual(screen.direction_rev, app.store.directions["alpha"].rev)
            links.highlighted = links.get_option_index(f"item:{d['a_now']}")
            links.focus()
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            self.assertEqual(app.screen.item_num, d["a_now"])

    async def test_details_without_a_trail_or_a_record(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.to_dirs(app, pilot)
            screen = await self.open_direction(app, pilot, "beta")
            body = screen.body_text(model.resolve_now())
            self.assertIn("Drift\n- task archived: t2298, t2299 (+1 more)", body)
            self.assertIn("No summary yet.", body)
            self.assertIn("No situation text.", body)
            links = screen.query_one("#dd-links", OptionList)
            row = links.get_option("trailnone")
            self.assertTrue(row.disabled)
            self.assertIn("No linked trail — D asks the agent to re-summarise (>d beta)",
                          str(row.prompt))
            await pilot.press("escape")
            await pilot.pause()
            screen = await self.open_direction(app, pilot, "gamma")
            self.assertIn("Record      none yet", screen.body_text(model.resolve_now()))
            await pilot.press("escape")
            await pilot.pause()
            screen = await self.open_direction(app, pilot, "board")
            self.assertIn("Situation\nBoard work is idle.",
                          screen.body_text(model.resolve_now()))

    async def test_the_situation_pane_and_item_keys_are_hidden_on_the_tab(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            pane = app.screen_stack[0].query_one("#st-situation")
            self.assertFalse(pane.has_class("hidden"))
            await self.to_dirs(app, pilot)
            self.assertTrue(pane.has_class("hidden"))
            for action in ("toggle_closed", "filter_labels", "clear_label_filter",
                           "toggle_situation", "dismiss_item", "pick_task",
                           "open_in_board", "show_push", "request_triage"):
                self.assertFalse(app.check_action(action, ()), action)
            self.assertTrue(app.check_action("open_item", ()))
            self.assertTrue(app.check_action("next_tab", ()))
            await pilot.press("left")
            await pilot.pause()
            self.assertFalse(pane.has_class("hidden"))

    async def test_ages_follow_the_clock_and_a_reload_keeps_the_row(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.to_dirs(app, pilot)
            ol = self.main_list(app)
            self.assertIn("1h ago", self.label(ol, "dir:alpha"))
            os.environ["AITASK_SITREP_NOW"] = "2026-11-05T14:30:00Z"
            app._refresh_ages()
            self.assertIn("3h ago", self.label(ol, "dir:alpha"))
            self.select_row(app, "dir:gamma")
            writer(self.root, "add", "--kind", "task", "--title", "New", "--group", "now")
            await app._poll_store()
            await pilot.pause()
            self.assertEqual(ol.highlighted_option.id, "dir:gamma", "kept by id")
            self.assertEqual(app._tab, "directions")

    async def test_a_failed_reload_attempt_is_never_a_usable_store(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertTrue(await app._reload_now())
            with mock.patch.object(model, "load_snapshot",
                                   side_effect=RuntimeError("read failed")):
                self.assertFalse(await app._reload_now(),
                                 "the cached store proves nothing")
                await app._poll_store()          # the timer path never raises
            self.assertIsNotNone(app.store)
            self.assertEqual(app.todo_error, "")
            self.assertTrue(await app._reload_now(), "a later good read")

    def _views_rev(self, app, slug: str) -> int:
        return dirs.find_view(app._dir_views, slug).rev

    async def test_a_failed_apply_is_retried_against_the_same_bytes(self):
        """One generation or none: a failure while deriving the views keeps
        the old store AND views, and the next read re-applies the same bytes
        (the digest is not marked applied) instead of skipping them."""
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            old = app.store.directions["alpha"].rev
            direction_set(self.root, "alpha", "--title", "Retried")
            real = dirs.direction_views
            calls = []

            def once(store):
                calls.append(1)
                if len(calls) == 1:
                    raise RuntimeError("views failed")
                return real(store)

            with mock.patch.object(appmod.dirs, "direction_views", side_effect=once):
                self.assertFalse(await app._reload_now())
                self.assertEqual(app.store.directions["alpha"].rev, old, "old store kept")
                self.assertEqual(self._views_rev(app, "alpha"), old, "old views kept")
                self.assertIsNone(app._digest, "not marked applied")
                self.assertTrue(await app._reload_now(), "the retry applies")
            new = app.store.directions["alpha"].rev
            self.assertGreater(new, old)
            self.assertEqual(self._views_rev(app, "alpha"), new, "store and views agree")
            self.assertEqual(len(calls), 2, "the same bytes were parsed and applied again")

    async def test_a_failed_render_after_the_commit_is_redrawn_on_retry(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.to_dirs(app, pilot)
            direction_set(self.root, "alpha", "--title", "Redrawn")
            real = app._rebuild_list
            calls = []

            def once(*a, **k):
                calls.append(1)
                if len(calls) == 1:
                    raise RuntimeError("render failed")
                return real(*a, **k)

            with mock.patch.object(app, "_rebuild_list", side_effect=once):
                self.assertFalse(await app._reload_now())
                rev = app.store.directions["alpha"].rev
                self.assertEqual(self._views_rev(app, "alpha"), rev, "one generation")
                self.assertIsNone(app._digest)
                self.assertTrue(await app._reload_now())
            await pilot.pause()
            self.assertEqual(app._dir_revs["alpha"], rev, "the list was redrawn")
            self.assertIn("Redrawn", app._dir_labels["dir:alpha"])

    async def test_wide_ranks_render_whole_in_the_tab(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            app._dir_views = [dataclasses_replace(v, rank=100 + i)
                              for i, v in enumerate(app._dir_views[:2])] + app._dir_views[2:]
            await self.to_dirs(app, pilot)
            ol = self.main_list(app)
            self.assertTrue(self.label(ol, "dir:alpha").startswith("100 "))
            self.assertTrue(self.label(ol, "dir:beta").startswith("101 "))
            columns = str(app.screen_stack[0].query_one("#st-columns", Static).content)
            self.assertEqual(columns, dirs.direction_header_text(3))

    async def test_two_lines_per_direction_cut_never_wrapped_at_80_columns(self):
        direction_set(self.root, "alpha", "--title", "A" * 40 + " long title " * 6)
        for size in ((80, 20), (80, 16)):
            with self.subTest(size=size):
                app = self.make_app()
                async with app.run_test(size=size) as pilot:
                    await pilot.pause()
                    await self.to_dirs(app, pilot)
                    await pilot.pause()
                    ol = self.main_list(app)
                    width = ol.scrollable_content_region.width
                    rendered = ["".join(seg.text for seg in ol.render_line(y)).rstrip()
                                for y in range(ol.size.height)]
                    want = []
                    now = model.resolve_now()
                    for view in app._dir_views:
                        for line in dirs.direction_row_text(view, now).split("\n"):
                            want.append(line if widgets.cell_len(line) <= width
                                        else line[:width - 1] + "…")
                    shown = min(len(want), ol.size.height)
                    self.assertGreaterEqual(shown, 8, "four directions in a short pane")
                    # Every row is exactly its two lines, each cut to the width:
                    # a wrap would shift every later line.
                    self.assertEqual(rendered[:shown], [w.rstrip() for w in want[:shown]])
                    self.assertTrue(rendered[0].endswith("…"), "the long title is cut")
                    for line in rendered:
                        self.assertLessEqual(widgets.cell_len(line), width)

    async def test_a_format_3_store_renders_the_tab(self):
        root = Path(self._tmp.name) / "v3"
        shutil.copytree(STORE_V3, root / ".aitask-sitrep")
        app = appmod.SitrepTuiApp(str(root), str(root / ".aitask-sitrep"),
                                  reload_interval=3600.0)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertEqual(app.todo_error, "")
            await self.to_dirs(app, pilot)
            self.assertEqual(self.row_ids(app), ["dir:board", "dir:sitrep", "unassigned"])
            self.assertIn("unknown", self.label(self.main_list(app), "dir:board"))


class LauncherTests(unittest.TestCase):
    def run_tui(self, *args):
        return subprocess.run([str(SITREP_SH), "tui", *args], capture_output=True,
                              text=True, env=_env(), timeout=60,
                              stdin=subprocess.DEVNULL)

    def test_usage_and_root_errors_exit_before_textual_starts(self):
        p = self.run_tui("--help")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--root", p.stdout)
        p = self.run_tui("--root", "")
        self.assertEqual(p.returncode, 2, p.stderr)
        p = self.run_tui("--root", "a/../b")
        self.assertEqual(p.returncode, 2, p.stderr)
        p = self.run_tui("--root", "/nonexistent/sitrep/root")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("ROOT_FAILED:", p.stderr)


if __name__ == "__main__":
    unittest.main()
