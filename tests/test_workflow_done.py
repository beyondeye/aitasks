"""The workflow-end record and the DONE / ARCH split it feeds.

A task-workflow run records a `workflow_done` pass as the last command of its
`## Complete` ending, bound to the `archival_id` its archive wrote. These tests
pin the pieces that turn that record into display state:

* the reader (`gate_ledger.workflow_end_recorded`) — fresh, stale, malformed;
* `archival_id` serialization (the `arc_` prefix keeps YAML on a string);
* `workflow_done` is an observation: no gate summary counts it;
* the DONE phase comes only from the reader's verdict;
* `GateSummaryCache` keys on the identity sampled before the body was read;
* packed (bundled) tasks resolve, memoized on their bundle's identity;
* the guarded writer (`gate_ledger.append_guarded`) is append-only.

Run: python3 tests/test_workflow_done.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR / "lib"))

import gate_ledger as gl  # noqa: E402
import task_yaml  # noqa: E402
import workflow_phase as wp  # noqa: E402
from monitor import monitor_core  # noqa: E402
from monitor.monitor_core import (  # noqa: E402
    COMPLETION_ARCHIVED, COMPLETION_DONE, TaskInfoCache, task_completion,
)
from monitor.monitor_shared import GateSummaryCache  # noqa: E402

AID = "arc_0123456789abcdef"
OTHER = "arc_fedcba9876543210"
HEADER = ("## Gate Runs\n<!-- Appended by the gate framework. Do not edit by "
          "hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->\n")


def _block(gate, status="pass", note=None, run="2026-12-17T10:00:00Z"):
    icon = {"pass": "✅", "pending": "⏳", "fail": "❌"}[status]
    out = f"\n> **{icon} gate:{gate}** run={run} status={status} attempt=1 type=human\n"
    if note is not None:
        out += f">\n> Note: {note}\n"
    return out


def _task(*, status="Done", aid=AID, blocks=(), extra_fm="", body="# T\n\nbody\n"):
    fm = f"---\npriority: low\nstatus: {status}\nupdated_at: 2026-12-17 10:00\n"
    if aid is not None:
        fm += f"archival_id: {aid}\n"
    fm += extra_fm + "---\n"
    text = fm + body
    if blocks:
        text += "\n" + HEADER + "".join(blocks)
    return text


ARCHIVED = "/r/aitasks/archived/t42_x.md"
ACTIVE = "/r/aitasks/t42_x.md"


class ReaderMatrixTest(unittest.TestCase):
    def check(self, text, path, expected, *, bundled=False):
        self.assertIs(gl.workflow_end_recorded(text, path, bundled=bundled), expected)

    def test_fresh_record(self):
        self.check(_task(blocks=[_block("workflow_done", note=f"archival:{AID}")]),
                   ARCHIVED, True)

    def test_a_record_for_another_archival_is_stale(self):
        """Same `updated_at` minute, different id: only the id tells them apart."""
        self.check(_task(blocks=[_block("workflow_done", note=f"archival:{OTHER}")]),
                   ARCHIVED, False)

    def test_no_or_invalid_id(self):
        rec = [_block("workflow_done", note=f"archival:{AID}")]
        for aid in (None, "arc_xyz", "0123456789abcdef", "arc_0123456789ABCDEF",
                    "arc_0123456789abcdef0"):
            with self.subTest(aid=aid):
                self.check(_task(aid=aid, blocks=rec), ARCHIVED, False)

    def test_no_note(self):
        self.check(_task(blocks=[_block("workflow_done")]), ARCHIVED, False)

    def test_the_last_block_wins(self):
        self.check(_task(blocks=[_block("workflow_done", note=f"archival:{AID}"),
                                 _block("workflow_done", "pending",
                                        note=f"archival:{AID}")]),
                   ARCHIVED, False)

    def test_an_active_task_is_never_recorded(self):
        rec = [_block("workflow_done", note=f"archival:{AID}")]
        self.check(_task(status="Ready", blocks=rec), ACTIVE, False)
        self.check(_task(status="Implementing", blocks=rec), ACTIVE, False)

    def test_status_done_or_archived_path_is_enough(self):
        rec = [_block("workflow_done", note=f"archival:{AID}")]
        self.check(_task(status="Done", blocks=rec), ACTIVE, True)
        self.check(_task(status="Implementing", blocks=rec), ARCHIVED, True)

    def test_a_truncated_trailing_block_is_not_a_pass(self):
        full = _task(blocks=[_block("workflow_done", note=f"archival:{AID}")])
        cut = full[:full.rindex("archival:") + len("archival:arc_01")]
        self.check(cut, ARCHIVED, False)
        marker_only = _task() + "\n" + HEADER + "\n> **✅ gate:workflow_d"
        self.check(marker_only, ARCHIVED, False)

    def test_a_body_line_never_supplies_the_id(self):
        body = f"# T\n\narchival_id: {AID}\n"
        self.check(_task(aid=None, body=body,
                         blocks=[_block("workflow_done", note=f"archival:{AID}")]),
                   ARCHIVED, False)

    def test_bundled_member_follows_the_same_rule(self):
        rec = [_block("workflow_done", note=f"archival:{AID}")]
        member = "aitasks/archived/t42_x.md"
        self.check(_task(status="Implementing", blocks=rec), "t42_x.md", True,
                   bundled=True)
        self.check(_task(blocks=[_block("workflow_done",
                                        note=f"archival:{OTHER}")]),
                   member, False, bundled=True)


class SerializationTest(unittest.TestCase):
    def test_prefixed_id_round_trips_as_the_same_string(self):
        text = _task()
        meta, body, order = task_yaml.parse_frontmatter(text)
        self.assertEqual(meta["archival_id"], AID)
        self.assertIsInstance(meta["archival_id"], str)
        again = task_yaml.serialize_frontmatter(meta, body, order)
        self.assertEqual(gl.archival_id_from_text(again), AID)

    def test_unprefixed_control_is_not_a_string_and_reads_as_no_id(self):
        text = _task(aid="0123456701234567")
        meta, _, _ = task_yaml.parse_frontmatter(text)
        self.assertNotIsInstance(meta["archival_id"], str)
        self.assertEqual(gl.archival_id_from_text(text), "")


class ObservationTest(unittest.TestCase):
    def _summary(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "aitasks" / "archived" / "t42_x.md"
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")
            return gl.compact_gate_summary(gl.read_task_gate_state(str(path)))

    def test_workflow_done_is_not_counted(self):
        base = [_block("plan_approved")]
        with_rec = base + [_block("workflow_done", note=f"archival:{AID}")]
        self.assertEqual(self._summary(_task(blocks=with_rec)),
                         self._summary(_task(blocks=base)))

    def test_negative_control_a_checkpoint_is_counted(self):
        base = [_block("plan_approved")]
        more = base + [_block("review_approved")]
        self.assertNotEqual(self._summary(_task(blocks=more)),
                            self._summary(_task(blocks=base)))

    def test_state_carries_the_verdict(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "aitasks" / "archived" / "t42_x.md"
            path.parent.mkdir(parents=True)
            path.write_text(_task(blocks=[_block("workflow_done",
                                                 note=f"archival:{AID}")]),
                            encoding="utf-8")
            self.assertTrue(gl.read_task_gate_state(str(path)).workflow_end_recorded)


class PhaseTest(unittest.TestCase):
    def test_done_only_with_the_verdict(self):
        text = _task(blocks=[_block("plan_approved"), _block("review_approved"),
                             _block("workflow_done", note=f"archival:{AID}")])
        self.assertEqual(wp.phase_from_ledger_text(text)[0], "POSTIMPL")
        self.assertEqual(wp.phase_from_ledger_text(text, end_recorded=True)[0],
                         "DONE")

    def test_a_workflow_done_only_ledger_is_unknown(self):
        text = _task(status="Implementing",
                     blocks=[_block("workflow_done", note=f"archival:{AID}")])
        self.assertEqual(wp.phase_from_ledger_text(text)[0], wp.UNKNOWN_PHASE)

    def test_a_review_request_only_ledger_keeps_its_phase(self):
        """Only the workflow-end record is set aside, nothing else."""
        text = _task(status="Implementing", blocks=[_block("review_requested")])
        self.assertEqual(wp.phase_from_ledger_text(text)[0], "PLAN")

    def test_stage(self):
        self.assertEqual(wp.stage_of("DONE"), "POSTIMPL")
        self.assertIn("DONE", wp.PHASES)

    def test_phase_signal_reads_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "aitasks" / "archived" / "t42_x.md"
            path.parent.mkdir(parents=True)
            path.write_text(_task(blocks=[_block("plan_approved"),
                                          _block("workflow_done",
                                                 note=f"archival:{AID}")]),
                            encoding="utf-8")
            self.assertEqual(wp.phase_signal(str(path)).phase, "DONE")
            path.write_text(_task(blocks=[_block("plan_approved"),
                                          _block("workflow_done",
                                                 note=f"archival:{OTHER}")]),
                            encoding="utf-8")
            self.assertNotEqual(wp.phase_signal(str(path)).phase, "DONE")


def _project(tmp: str) -> Path:
    root = Path(tmp) / "proj"
    (root / "aitasks" / "archived").mkdir(parents=True)
    (root / "aiplans" / "archived").mkdir(parents=True)
    return root


class GateSummaryCacheIdentityTest(unittest.TestCase):
    """The cache keys on the identity sampled BEFORE the body was read.

    Repro: a write lands between ``TaskInfoCache``'s read and the gate cache's
    call. A fresh ``os.stat`` there would file the OLD body's phase under the
    NEW identity, and the next tick — a new info with the new body and that
    same identity — would be served the stale phase for as long as the file
    stays unchanged.
    """

    def test_a_write_between_the_reads_is_not_pinned(self):
        with tempfile.TemporaryDirectory() as d:
            root = _project(d)
            path = root / "aitasks" / "t42_x.md"
            path.write_text(_task(status="Implementing", aid=None,
                                  blocks=[_block("plan_approved")]),
                            encoding="utf-8")
            tc, gc = TaskInfoCache(root), GateSummaryCache()
            old = tc.get_task_info("42")
            # The write lands after the body read, before the gate cache call.
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(_block("review_requested", run="2026-12-17T11:00:00Z"))
            st = os.stat(path)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            self.assertEqual(gc.ledger_phase_for(old)[0], "IMPLEMENT")
            new = tc.get_task_info("42")
            self.assertIsNot(new, old)
            self.assertEqual(gc.ledger_phase_for(new)[0], "REVIEW")

    def test_control_an_unchanged_file_is_served_from_cache(self):
        with tempfile.TemporaryDirectory() as d:
            root = _project(d)
            path = root / "aitasks" / "t42_x.md"
            path.write_text(_task(status="Implementing", aid=None,
                                  blocks=[_block("plan_approved")]),
                            encoding="utf-8")
            tc, gc = TaskInfoCache(root), GateSummaryCache()
            info = tc.get_task_info("42")
            gc.ledger_phase_for(info)
            calls = {"n": 0}
            orig = wp.phase_from_ledger_text

            def spy(*a, **k):
                calls["n"] += 1
                return orig(*a, **k)

            monitor_core.workflow_phase.phase_from_ledger_text = spy
            try:
                gc.ledger_phase_for(tc.get_task_info("42"))
            finally:
                monitor_core.workflow_phase.phase_from_ledger_text = orig
            self.assertEqual(calls["n"], 0)


@unittest.skipUnless(shutil.which("zstd") and shutil.which("tar"),
                     "needs tar and zstd")
class PackedTaskTest(unittest.TestCase):
    """A task packed into an archive bundle, built with zip-old's own
    `tar -cf - -C <dir> . | zstd` pipeline."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = _project(self._tmp.name)
        self.archived = self.root / "aitasks" / "archived"
        self.bundle = monitor_core.archive_iter.archive_path_for_id(42, self.archived)
        self.calls = {"n": 0}
        orig = monitor_core.archive_iter.find_bundled_markdown_by_id

        def spy(*a, **k):
            self.calls["n"] += 1
            return orig(*a, **k)

        monitor_core.archive_iter.find_bundled_markdown_by_id = spy
        self.addCleanup(setattr, monitor_core.archive_iter,
                        "find_bundled_markdown_by_id", orig)

    def pack(self, text):
        stage = Path(self._tmp.name) / "stage"
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir()
        (stage / "t42_x.md").write_text(text, encoding="utf-8")
        self.bundle.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(f'tar -cf - -C "{stage}" . | zstd -q -f -o "{self.bundle}"',
                       shell=True, check=True)

    def test_without_a_record_it_is_archived(self):
        self.pack(_task(blocks=[_block("plan_approved")]))
        info = TaskInfoCache(self.root).get_task_info("42")
        self.assertTrue(info.bundled)
        self.assertEqual(info.task_file_abs, "")
        self.assertIsNone(info.file_identity)
        self.assertEqual(task_completion(info), COMPLETION_ARCHIVED)
        self.assertNotEqual(GateSummaryCache().phase_for(info).phase, "DONE")

    def test_a_fresh_record_is_done_and_reaches_the_done_phase(self):
        self.pack(_task(blocks=[_block("plan_approved"), _block("review_approved"),
                                _block("workflow_done", note=f"archival:{AID}")]))
        info = TaskInfoCache(self.root).get_task_info("42")
        self.assertEqual(task_completion(info), COMPLETION_DONE)
        phase = GateSummaryCache().phase_for(info).phase
        self.assertEqual(phase, "DONE")
        # The minimonitor's DONE stop lists it; POSTIMPL does not.
        from monitor import minimonitor_app as mm
        self.assertIn("DONE", mm._PHASE_FILTERS)
        self.assertNotEqual(phase, "POSTIMPL")

    def test_one_decompression_while_the_bundle_is_unchanged(self):
        self.pack(_task())
        tc = TaskInfoCache(self.root)
        tc.get_task_info("42")
        tc.invalidate("42")
        tc.get_task_info("42")
        self.assertEqual(self.calls["n"], 1)

    def test_a_replaced_bundle_is_read_again(self):
        self.pack(_task())
        tc = TaskInfoCache(self.root)
        self.assertEqual(task_completion(tc.get_task_info("42")), COMPLETION_ARCHIVED)
        self.pack(_task(blocks=[_block("workflow_done", note=f"archival:{AID}")])
                  + "\n" * 3)
        tc.invalidate("42")
        self.assertEqual(task_completion(tc.get_task_info("42")), COMPLETION_DONE)
        self.assertEqual(self.calls["n"], 2)

    def test_a_loose_copy_wins_immediately(self):
        self.pack(_task())
        tc = TaskInfoCache(self.root)
        tc.get_task_info("42")
        (self.root / "aitasks" / "t42_x.md").write_text(
            _task(status="Implementing", aid=None), encoding="utf-8")
        tc.invalidate("42")
        info = tc.get_task_info("42")
        self.assertFalse(info.bundled)
        self.assertEqual(task_completion(info), "")
        self.assertEqual(self.calls["n"], 1)

    def test_a_corrupt_preferred_bundle_voids_a_fallback_hit(self):
        """A corrupt numbered .tar.zst beside a readable .tar.gz twin holding an
        older, completed copy: the hit comes from the fallback while the
        preferred bundle could not be read, so it is neither accepted nor
        memoized -- the pane stays live (unreadable), never DONE."""
        stage = Path(self._tmp.name) / "stage_gz"
        stage.mkdir()
        (stage / "t42_x.md").write_text(
            _task(blocks=[_block("workflow_done", note=f"archival:{AID}")]),
            encoding="utf-8")
        self.bundle.parent.mkdir(parents=True, exist_ok=True)
        gz = self.bundle.with_suffix("").with_suffix(".tar.gz")
        subprocess.run(["tar", "-czf", str(gz), "-C", str(stage), "."], check=True)
        # Control: the twin alone is a readable DONE hit.
        tc = TaskInfoCache(self.root)
        self.assertEqual(task_completion(tc.get_task_info("42")), COMPLETION_DONE)
        self.bundle.write_bytes(b"not a zstd stream")
        tc = TaskInfoCache(self.root)
        info = tc.get_task_info("42")
        self.assertTrue(info.unreadable)
        self.assertEqual(task_completion(info), "")
        self.assertEqual(tc._packed_memo, {})

    def test_misses_and_errors_are_not_memoized(self):
        tc = TaskInfoCache(self.root)
        self.assertIsNone(tc.get_task_info("42"))
        tc.invalidate("42")
        self.assertIsNone(tc.get_task_info("42"))
        self.assertEqual(self.calls["n"], 2)
        self.bundle.parent.mkdir(parents=True, exist_ok=True)
        self.bundle.write_bytes(b"not a zstd stream")
        tc.invalidate("42")
        info = tc.get_task_info("42")
        self.assertTrue(info.unreadable)
        self.assertEqual(task_completion(info), "")
        tc.invalidate("42")
        tc.get_task_info("42")
        self.assertEqual(self.calls["n"], 4)


class AppendGuardedTest(unittest.TestCase):
    """`append_guarded` validates the bytes it extends and only appends."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "aitasks" / "archived" / "t42_x.md"
        self.path.parent.mkdir(parents=True)

    def run_guarded(self, expected=AID):
        return gl.append_guarded(str(self.path), expected, "workflow_done", "pass",
                                 {"type": "human", "note": f"archival:{expected}"})

    def test_appends_and_returns_the_expected_blob(self):
        self.path.write_text(_task(), encoding="utf-8")
        before = self.path.read_bytes()
        outcome, blob = self.run_guarded()
        self.assertEqual(outcome, "appended")
        after = self.path.read_bytes()
        self.assertTrue(after.startswith(before))
        self.assertEqual(blob, gl.git_blob_id(after))
        self.assertTrue(gl.workflow_end_recorded(after.decode(), str(self.path)))

    def test_refusals_leave_the_file_untouched(self):
        for name, text, expected, reason in (
                ("stale", _task(), OTHER, "stale_archival"),
                ("not done", _task(status="Ready"), AID, "not_done"),
                ("no id", _task(aid=None), AID, "no_archival_id")):
            with self.subTest(name):
                self.path.write_text(text, encoding="utf-8")
                before = self.path.read_bytes()
                outcome, detail = self.run_guarded(expected)
                self.assertEqual(outcome, "skipped")
                self.assertEqual(detail, reason)
                self.assertEqual(self.path.read_bytes(), before)

    def test_only_workflow_done_pass_is_written(self):
        """This entry point has no attended-approval check, so every other gate
        or status is refused before the file is touched."""
        for gate, status in (("review_approved", "pass"), ("plan_approved", "pass"),
                             ("workflow_done", "pending"), ("workflow_done", "fail")):
            with self.subTest(f"{gate} {status}"):
                self.path.write_text(_task(), encoding="utf-8")
                before = self.path.read_bytes()
                outcome, detail = gl.append_guarded(
                    str(self.path), AID, gate, status, {"type": "human"})
                self.assertEqual((outcome, detail), ("skipped", "gate_not_guarded"))
                self.assertEqual(self.path.read_bytes(), before)

    def test_bytes_that_differ_from_the_base_blob_are_refused(self):
        """An uncommitted draft already in the file never rides into the record."""
        self.path.write_text(_task(), encoding="utf-8")
        committed = gl.git_blob_id(self.path.read_bytes())
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write("an uncommitted draft\n")
        before = self.path.read_bytes()
        outcome, detail = gl.append_guarded(
            str(self.path), AID, "workflow_done", "pass",
            {"type": "human", "note": f"archival:{AID}"}, base_blob=committed)
        self.assertEqual((outcome, detail), ("skipped", "target_dirty"))
        self.assertEqual(self.path.read_bytes(), before)
        # Control: the matching base blob appends.
        self.path.write_text(_task(), encoding="utf-8")
        outcome, _ = gl.append_guarded(
            str(self.path), AID, "workflow_done", "pass",
            {"type": "human", "note": f"archival:{AID}"}, base_blob=committed)
        self.assertEqual(outcome, "appended")

    def test_a_moved_path_is_never_recreated(self):
        outcome, detail = self.run_guarded()
        self.assertEqual((outcome, detail), ("skipped", "target_moved"))
        self.assertFalse(self.path.exists())

    def test_a_symlink_is_not_followed(self):
        real = self.path.parent / "real.md"
        real.write_text(_task(), encoding="utf-8")
        before = real.read_bytes()
        self.path.symlink_to(real)
        outcome, _ = self.run_guarded()
        self.assertEqual(outcome, "skipped")
        self.assertEqual(real.read_bytes(), before)

    def test_sha256_object_format(self):
        self.path.write_text(_task(), encoding="utf-8")
        outcome, blob = gl.append_guarded(
            str(self.path), AID, "workflow_done", "pass",
            {"note": f"archival:{AID}"}, object_format="sha256")
        self.assertEqual(outcome, "appended")
        self.assertEqual(len(blob), 64)
        self.assertEqual(blob, gl.git_blob_id(self.path.read_bytes(), "sha256"))


if __name__ == "__main__":
    unittest.main()
