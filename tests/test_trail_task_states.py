"""Resolved task states for trail advice (t2335_3) — `lib/trail_task_states`.

The resolver is the one place a local task's state is decided for both the
`critical-path` CLI verb and the `ait trails` overlay. These tests drive it
over real fixture trees (active files, loose archived files, archive bundles)
and pin the fail-closed table: only a readable copy that says Done clears, and
a lower-precedence copy never stands in for a higher one that cannot be read.

The bundle read is the slow step, so the resolver rechecks the precedence
chain after it. `SourceOfTheArchivedCopyTests` wraps the bundle-only reader to
change the tree between the two reads.

Run: python3 -m unittest tests.test_trail_task_states -v
"""

from __future__ import annotations

import gzip
import io
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / ".aitask-scripts"
if str(SCRIPTS / "lib") not in sys.path:
    sys.path.insert(0, str(SCRIPTS / "lib"))

import archive_iter  # noqa: E402
import trail_critical_path as tcp  # noqa: E402
import trail_task_states as tts  # noqa: E402

L = "fixture"
GATES_REFERENCE = SCRIPTS / "gates_reference.yaml"
PASS_MARK = ("> **✅ gate:{gate}** run=2026-01-01T00:00:00Z status=pass "
             "attempt=1 type=human")


def ref(n) -> str:
    return f"{L}#{n}"


def task_text(status, *, depends="[]", extra=(), marks=()) -> str:
    fm = ["---", "priority: high", "effort: low", f"depends: {depends}",
          "issue_type: feature", f"status: {status}", *extra, "---"]
    body = ["", "# body", ""]
    if marks:
        body += ["## Gate Runs", ""] + list(marks)
    return "\n".join(fm + body) + "\n"


def task_path(tasks: Path, task_id: str, *, archived=False) -> Path:
    base = tasks / "archived" if archived else tasks
    if "_" in task_id:
        parent, child = task_id.split("_", 1)
        return base / f"t{parent}" / f"t{parent}_{child}_x.md"
    return base / f"t{task_id}_x.md"


def write_task(tasks: Path, task_id: str, status="Ready", *, archived=False,
               text=None, **kwargs) -> Path:
    path = task_path(tasks, task_id, archived=archived)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if text is not None else task_text(status, **kwargs),
                    encoding="utf-8")
    return path


def write_bundle(tasks: Path, files: dict) -> Path:
    """A real numbered bundle (`.tar.gz`: no external binary needed). Every id
    in ``files`` must be below 100 (bundle 0)."""
    d = tasks / "archived" / "_b0"
    d.mkdir(parents=True, exist_ok=True)
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        for name, text in files.items():
            payload = text.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    path = d / "old0.tar.gz"
    path.write_bytes(gzip.compress(raw.getvalue()))
    return path


class _TreeCase(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="trail_states_")
        self.addCleanup(self._tmp.cleanup)
        self.tree = Path(self._tmp.name) / "tree"
        self.tasks = self.tree / "aitasks"
        (self.tasks / "metadata").mkdir(parents=True)
        (self.tasks / "metadata" / "gates.yaml").write_text(
            GATES_REFERENCE.read_text(encoding="utf-8"), encoding="utf-8")
        # The gate evaluator reads the code digest of the cwd project.
        self._cwd = os.getcwd()
        os.chdir(self.tree)
        self.addCleanup(os.chdir, self._cwd)

    def resolve(self, *ids, follow=True):
        return tts.resolve_local_states(
            {ref(i) for i in ids}, local_project=L, tasks_dir=self.tasks,
            follow_depends=follow)

    def one(self, task_id):
        return self.resolve(task_id, follow=False)[ref(task_id)]

    def assertState(self, task_id, state, reason=""):
        got = self.one(task_id)
        self.assertEqual((got.state, got.reason), (state, reason), task_id)
        return got


class StateTableTests(_TreeCase):

    def test_active_files(self):
        write_task(self.tasks, "1", "Done")
        write_task(self.tasks, "2", "Ready", depends="[1, t3_1]")
        write_task(self.tasks, "4", "Postponed")
        self.assertState("1", tcp.DONE)
        got = self.assertState("2", tcp.OPEN)
        self.assertEqual(got.status, "Ready")
        self.assertEqual(got.depends, (ref(1), ref("3_1")))
        self.assertEqual(got.xdeps, ())
        self.assertEqual(self.assertState("4", tcp.OPEN).status, "Postponed")

    def test_folded(self):
        write_task(self.tasks, "1", "Folded")
        write_task(self.tasks, "2", "Ready", extra=["folded_into: 9"])
        self.assertState("1", tcp.UNRESOLVED, "folded")
        self.assertState("2", tcp.UNRESOLVED, "folded")

    def test_loose_archived(self):
        write_task(self.tasks, "1", "Done", archived=True)
        write_task(self.tasks, "2_1", "Done", archived=True)
        write_task(self.tasks, "3", "Ready", archived=True)
        self.assertState("1", tcp.DONE, "archived")
        self.assertState("2_1", tcp.DONE, "archived")
        self.assertState("3", tcp.UNRESOLVED, "archived_not_done")

    def test_bundled(self):
        write_bundle(self.tasks, {"t50_a.md": task_text("Done"),
                                  "t51_b.md": task_text("Implementing"),
                                  "t52/t52_1_c.md": task_text("Done"),
                                  "t53_d.md": "no frontmatter\n"})
        self.assertState("50", tcp.DONE, tcp.REASON_BUNDLE)
        self.assertState("52_1", tcp.DONE, tcp.REASON_BUNDLE)
        self.assertState("51", tcp.UNRESOLVED, "bundle_not_done")
        self.assertState("53", tcp.UNRESOLVED, "unreadable")

    def test_missing(self):
        self.assertState("77", tcp.UNRESOLVED, "missing")
        write_bundle(self.tasks, {"t50_a.md": task_text("Done")})
        self.assertState("77", tcp.UNRESOLVED, "missing")

    def test_unreadable_bundle_is_not_missing(self):
        d = self.tasks / "archived" / "_b0"
        d.mkdir(parents=True)
        (d / "old0.tar.gz").write_bytes(b"not an archive")
        self.assertState("50", tcp.UNRESOLVED, "unreadable")

    def test_malformed_active_file_beats_done_copies_below_it(self):
        write_task(self.tasks, "50", text="broken, no frontmatter\n")
        write_task(self.tasks, "50", "Done", archived=True)
        write_bundle(self.tasks, {"t50_a.md": task_text("Done")})
        self.assertState("50", tcp.UNRESOLVED, "unreadable")

    def test_active_dir_stat_failure_with_a_bundled_done_copy(self):
        write_bundle(self.tasks, {"t50_a.md": task_text("Done")})
        target = os.path.abspath(str(self.tasks))
        real = os.stat

        def fake(path, *args, **kwargs):
            if os.path.abspath(str(path)) == target:
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, *args, **kwargs)

        with patch.object(os, "stat", side_effect=fake):
            self.assertState("50", tcp.UNRESOLVED, "unreadable")
        self.assertState("50", tcp.DONE, tcp.REASON_BUNDLE)

    def test_malformed_depends_and_xdeps(self):
        write_task(self.tasks, "1", "Ready", depends="999")
        write_task(self.tasks, "2", "Ready",
                   extra=["xdeprepo: other", "xdeps: 7"])
        self.assertState("1", tcp.UNRESOLVED, "malformed_depends")
        self.assertState("2", tcp.UNRESOLVED, "malformed_xdeps")

    def test_bad_dependency_token(self):
        write_task(self.tasks, "1", "Ready", depends="[2, 'what|ever', abc]")
        write_task(self.tasks, "2", "Done")
        states = self.resolve("1")
        got = states[ref(1)]
        self.assertEqual(got.state, tcp.OPEN)
        bad = [d for d in got.depends if tts.is_bad_token_ref(d)]
        self.assertEqual(len(bad), 2)
        for token in bad:
            self.assertNotIn("|", token)
            self.assertEqual((states[token].state, states[token].reason),
                             (tcp.UNRESOLVED, "bad_dep_token"))

    def test_gate_released_upstream(self):
        write_task(self.tasks, "1", "Implementing",
                   extra=["gates: [review_approved]"],
                   marks=[PASS_MARK.format(gate="review_approved")])
        write_task(self.tasks, "2", "Implementing",
                   extra=["gates: [review_approved, merge_approved]"],
                   marks=[PASS_MARK.format(gate="review_approved")])
        self.assertEqual(self.assertState("1", tcp.RELEASED).status,
                         "Implementing")
        self.assertState("2", tcp.OPEN)

    def test_xdep_pairs_are_read(self):
        write_task(self.tasks, "1", "Ready",
                   extra=["xdeprepo: other", "xdeps: [7, t8_1, 7]"])
        write_task(self.tasks, "2", "Ready", extra=["xdeps: [7]"])
        self.assertEqual(self.one("1").xdeps, ("other#7", "other#8_1"))
        self.assertEqual(self.one("2").xdeps, ())     # both-or-neither

    def test_second_pass_stops_at_outside_refs(self):
        write_task(self.tasks, "1", "Ready", depends="[50]")
        write_task(self.tasks, "50", "Ready", depends="[51]")
        write_task(self.tasks, "51", "Ready", depends="[52]")
        write_task(self.tasks, "52", "Ready")
        states = self.resolve("1")
        self.assertEqual(set(states), {ref(1), ref(50)})
        self.assertEqual(states[ref(50)].depends, (ref(51),))

    def test_resolve_for_trail_covers_what_the_function_asks_about(self):
        write_task(self.tasks, "1", "Ready", depends="[50]")
        write_task(self.tasks, "2", "Ready")
        write_task(self.tasks, "50", "Ready")
        write_task(self.tasks, "9", "Ready", depends="[2]")
        doc = {"waves": [{"ordinal": 1, "entries": [
            {"task": ref(1), "snapshot": {"depends": [ref(60)]}},
            {"task": ref(2)}, {"task": "other#7"}]}]}
        states = tts.resolve_for_trail(doc, ["9"], local_project=L,
                                       tasks_dir=self.tasks)
        self.assertEqual(set(states),
                         {ref(1), ref(2), ref(9), ref(50), ref(60)})
        self.assertEqual(states[ref(60)].reason, "missing")
        result = tcp.critical_path(doc, ["9"], states=states, remote={},
                                   local_project=L)
        self.assertEqual(result.next_actionable, (ref(2),))


class ConfiguredArchiveDirTests(_TreeCase):
    """An `archived_dir` override (`ARCHIVED_DIR`) applies to the loose lookup
    AND the bundle reader — one archive location, not two."""

    def setUp(self):
        super().setUp()
        self.other = self.tree / "elsewhere" / "archive"
        self.other.mkdir(parents=True)

    def resolve_in(self, *ids):
        return tts.resolve_local_states(
            {ref(i) for i in ids}, local_project=L, tasks_dir=self.tasks,
            archived_dir=self.other, follow_depends=False)

    def test_loose_and_bundled_copies_in_the_configured_directory(self):
        (self.other / "t1_x.md").write_text(task_text("Done"),
                                            encoding="utf-8")
        (self.other / "t2").mkdir()
        (self.other / "t2" / "t2_1_x.md").write_text(task_text("Done"),
                                                     encoding="utf-8")
        d = self.other / "_b0"
        d.mkdir()
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as tar:
            payload = task_text("Done").encode("utf-8")
            info = tarfile.TarInfo("t50_a.md")
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        (d / "old0.tar.gz").write_bytes(gzip.compress(raw.getvalue()))
        states = self.resolve_in("1", "2_1", "50", "77")
        self.assertEqual((states[ref(1)].state, states[ref(1)].reason),
                         (tcp.DONE, "archived"))
        self.assertEqual((states[ref("2_1")].state, states[ref("2_1")].reason),
                         (tcp.DONE, "archived"))
        self.assertEqual((states[ref(50)].state, states[ref(50)].reason),
                         (tcp.DONE, tcp.REASON_BUNDLE))
        self.assertEqual(states[ref(77)].reason, "missing")

    def test_the_default_location_is_not_read_under_an_override(self):
        write_task(self.tasks, "1", "Done", archived=True)   # tasks/archived
        self.assertEqual(self.resolve_in("1")[ref(1)].reason, "missing")
        self.assertState("1", tcp.DONE, "archived")          # no override

    def test_an_unreadable_configured_directory_is_not_absence(self):
        (self.other / "t1_x.md").write_text(task_text("Done"),
                                            encoding="utf-8")
        target = os.path.abspath(str(self.other))
        real = os.listdir

        def fake(path, *args, **kwargs):
            if os.path.abspath(str(path)) == target:
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, *args, **kwargs)

        with patch.object(os, "listdir", side_effect=fake):
            self.assertEqual(self.resolve_in("1")[ref(1)].reason, "unreadable")


class ListingReuseTests(_TreeCase):
    """Within one resolution pass a directory's listing is reused where it
    cannot hide a higher-precedence copy. A loose archived hit and the
    precedence recheck after a bundle read both read the tree afresh."""

    def counting(self):
        calls = []
        real = os.listdir

        def fake(path, *args, **kwargs):
            calls.append(os.path.abspath(str(path)))
            return real(path, *args, **kwargs)
        return calls, patch.object(os, "listdir", side_effect=fake)

    def test_each_directory_is_listed_once_per_pass(self):
        for i in range(1, 9):
            write_task(self.tasks, str(i), "Ready")
        (self.tasks / "archived").mkdir(exist_ok=True)
        calls, patcher = self.counting()
        with patcher:
            states = self.resolve(*[str(i) for i in range(1, 9)], "30", "31",
                                  follow=False)
        self.assertEqual(len(states), 10)
        top = os.path.abspath(str(self.tasks))
        arch = os.path.abspath(str(self.tasks / "archived"))
        self.assertEqual(calls.count(top), 1)
        self.assertEqual(calls.count(arch), 1)

    def test_a_loose_archived_hit_costs_one_fresh_walk(self):
        write_task(self.tasks, "1", "Ready")
        write_task(self.tasks, "20", "Done", archived=True)
        calls, patcher = self.counting()
        with patcher:
            states = self.resolve("1", "20", follow=False)
        self.assertEqual(states[ref(20)].state, tcp.DONE)
        top = os.path.abspath(str(self.tasks))
        self.assertEqual(calls.count(top), 2)       # the pass, then the walk

    def _after_first_listing_of(self, directory, action):
        """Patch ``os.listdir``: run ``action`` once, right after the first
        listing of ``directory`` was taken (so the pass has cached it)."""
        target = os.path.abspath(str(directory))
        real = os.listdir
        done = []

        def fake(path, *args, **kwargs):
            entries = real(path, *args, **kwargs)
            if os.path.abspath(str(path)) == target and not done:
                done.append(1)
                action()
            return entries
        return patch.object(os, "listdir", side_effect=fake)

    def test_an_active_copy_appearing_mid_pass_outranks_the_loose_one(self):
        """The listing of the active directory is from before the active copy
        appeared; the loose archived Done copy must not stand in for it."""
        import trail_task_states
        write_task(self.tasks, "1", "Ready")
        write_task(self.tasks, "20", "Done", archived=True)
        write_task(self.tasks, "21", "Ready", depends="[20]")
        doc = {"waves": [{"ordinal": 1, "entries": [
            {"task": ref(20)}, {"task": ref(21)}]}]}

        def run(action):
            with self._after_first_listing_of(self.tasks, action):
                states = trail_task_states.resolve_for_trail(
                    doc, [ref(21)], local_project=L, tasks_dir=self.tasks)
            return states, tcp.critical_path(
                doc, [ref(21)], states=states, remote={}, local_project=L)

        states, result = run(lambda: write_task(self.tasks, "20", "Ready"))
        self.assertEqual((states[ref(20)].state, states[ref(20)].status),
                         (tcp.OPEN, "Ready"))
        self.assertEqual(result.node(ref(21)).readiness, tcp.R_BLOCKED)
        self.assertNotIn(ref(21), result.next_actionable)
        # an unreadable active copy outranks it as well
        task_path(self.tasks, "20").unlink()
        states, _ = run(lambda: task_path(self.tasks, "20").write_text(
            "no frontmatter", encoding="utf-8"))
        self.assertEqual((states[ref(20)].state, states[ref(20)].reason),
                         (tcp.UNRESOLVED, "unreadable"))
        # control: nothing appears -> the loose Done copy clears the edge
        task_path(self.tasks, "20").unlink()
        states, result = run(lambda: None)
        self.assertEqual(states[ref(20)].state, tcp.DONE)
        self.assertEqual(result.next_actionable, (ref(21),))

    def test_a_listed_file_archived_mid_pass_is_found_where_it_went(self):
        import dep_resolution
        write_task(self.tasks, "5", "Ready")
        resolver = dep_resolution.LocalDepResolver(str(self.tasks))
        resolver.begin_cycle()
        listings = {}
        self.assertEqual(resolver.lookup("5", listings=listings).kind,
                         dep_resolution.FOUND)
        task_path(self.tasks, "5").unlink()
        write_task(self.tasks, "5", "Done", archived=True)
        found = resolver.lookup("5", listings=listings)
        self.assertEqual((found.kind, found.facts.status),
                         (dep_resolution.FOUND, "Done"))

    def test_a_listing_error_holds_for_the_whole_pass(self):
        write_task(self.tasks, "1", "Ready")
        write_task(self.tasks, "2", "Done", archived=True)
        target = os.path.abspath(str(self.tasks))
        real = os.listdir
        seen = []

        def fake(path, *args, **kwargs):
            if os.path.abspath(str(path)) == target:
                seen.append(1)
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, *args, **kwargs)

        with patch.object(os, "listdir", side_effect=fake):
            states = self.resolve("1", "2", "3", follow=False)
        self.assertEqual({s.reason for s in states.values()}, {"unreadable"})
        self.assertEqual(len(seen), 1)

    def test_the_recheck_after_a_bundle_read_lists_afresh(self):
        write_bundle(self.tasks, {"t50_a.md": task_text("Done")})
        calls, patcher = self.counting()
        with patcher:
            self.assertState("50", tcp.DONE, tcp.REASON_BUNDLE)
        top = os.path.abspath(str(self.tasks))
        self.assertEqual(calls.count(top), 2)       # the pass, then the recheck

    def test_explicit_listings_and_the_uncached_default(self):
        import dep_resolution
        write_task(self.tasks, "1", "Ready")
        resolver = dep_resolution.LocalDepResolver(str(self.tasks))
        resolver.begin_cycle()
        listings = {}
        self.assertEqual(resolver.lookup("2", listings=listings).kind,
                         dep_resolution.ABSENT)
        write_task(self.tasks, "2", "Ready")
        # the pass keeps its listing; a plain call sees the new file
        self.assertEqual(resolver.lookup("2", listings=listings).kind,
                         dep_resolution.ABSENT)
        self.assertEqual(resolver.lookup("2").kind, dep_resolution.FOUND)
        # the task FILE is still read on every call within a pass
        self.task_one = task_path(self.tasks, "1")
        self.task_one.write_text(task_text("Done"), encoding="utf-8")
        self.assertEqual(resolver.lookup("1", listings=listings).facts.status,
                         "Done")


class SourceOfTheArchivedCopyTests(_TreeCase):
    """A loose and a bundled copy read the same once returned, and the source
    decides whether a live dependency blocks. The resolver therefore reads
    bundles with the bundle-only reader and rechecks the chain afterwards."""

    DOC = {"waves": [{"ordinal": 1, "entries": [
        {"task": ref(50)}, {"task": ref(1)}]}]}

    def setUp(self):
        super().setUp()
        write_bundle(self.tasks, {"t50_a.md": task_text("Done")})
        write_task(self.tasks, "1", "Ready", depends="[50]")
        self.calls = 0

    def run_with(self, between=None):
        """Resolve the tree, running ``between`` after the bundle was read and
        before the recheck."""
        real = archive_iter.find_bundled_markdown_by_id

        def wrapped(task_id, archived_dir, *, errors=None):
            self.calls += 1
            found = real(task_id, archived_dir, errors=errors)
            if between is not None:
                between()
            return found

        with patch.object(tts.archive_iter, "find_bundled_markdown_by_id",
                          wrapped):
            states = tts.resolve_for_trail(self.DOC, ["1"], local_project=L,
                                           tasks_dir=self.tasks)
        result = tcp.critical_path(self.DOC, ["1"], states=states, remote={},
                                   local_project=L)
        return states[ref(50)], result

    def test_a_loose_done_copy_appearing_is_a_loose_copy(self):
        state, result = self.run_with(
            lambda: write_task(self.tasks, "50", "Done", archived=True))
        self.assertEqual((state.state, state.reason), (tcp.DONE, "archived"))
        self.assertEqual(result.next_actionable, (ref(1),))
        self.assertEqual(result.blocked_by, ())

    def test_b_an_unparseable_loose_copy_appearing_blocks(self):
        state, result = self.run_with(lambda: write_task(
            self.tasks, "50", archived=True, text="broken\n"))
        self.assertEqual((state.state, state.reason),
                         (tcp.UNRESOLVED, "unreadable"))
        self.assertEqual(result.next_actionable, ())

    def test_c_an_active_copy_appearing_is_open_never_done(self):
        state, result = self.run_with(
            lambda: write_task(self.tasks, "50", "Ready"))
        self.assertEqual((state.state, state.status), (tcp.OPEN, "Ready"))
        self.assertEqual(result.next_actionable, (ref(50),))

    def test_d_control_nothing_appears(self):
        state, result = self.run_with()
        self.assertEqual((state.state, state.reason),
                         (tcp.DONE, tcp.REASON_BUNDLE))
        self.assertEqual(self.calls, 1)
        self.assertEqual(result.next_actionable, ())
        self.assertEqual(result.blocked_by,
                         ((ref(1), ref(50), tcp.VIA_DEPENDS, tcp.UNRESOLVED,
                           tcp.REASON_BUNDLED),))

    def test_e_a_loose_copy_from_the_start_never_reads_the_bundle(self):
        write_task(self.tasks, "50", "Done", archived=True)
        state, result = self.run_with()
        self.assertEqual((state.state, state.reason), (tcp.DONE, "archived"))
        self.assertEqual(self.calls, 0)
        self.assertEqual(result.next_actionable, (ref(1),))


if __name__ == "__main__":
    unittest.main()
