#!/usr/bin/env python3
"""Tests for the plain-words description store (aitask_plain_words.sh).

Every behavioural case drives the public CLI (`plain_words_store.py <verb>`)
in a scratch project: the same commands a producer runs, no test-only
parameters in the production code. Design record:
aidocs/framework/plain_words_store.md.

Run: python3 -m pytest tests/test_plain_words_store.py
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIB = REPO / ".aitask-scripts" / "lib"
STORE_PY = LIB / "plain_words_store.py"
sys.path.insert(0, str(LIB))

import plain_words_store as pws  # noqa: E402
import relations_schema  # noqa: E402

CREATED = "2026-01-01 10:00"
BODY = "## Goal\n\nMake the widget faster.\n\n- [ ] measure\n- [ ] fix\n"
PLAN = ("---\nTask: t1_2_foo.md\nBase branch: main\n---\n\n# Plan\n\n"
        "## Steps\n\n1. Profile the widget.\n2. Cache the layout.\n"
        "- [ ] step one\n- [ ] step two\n")
TEXT = "Goal: make the widget faster.\n\nWhat changes: it opens at once.\n"

CAP_C1 = ("╭────╮\n│ # Plan        │\n"
          "│ 1. Profile the widget. │\n│ 2. Cache the layout. │\n"
          "╰────╯\n")
CAP_C1_REWRAPPED = "# Plan\n1. Profile the\nwidget.\n2. Cache the\n   layout.\n"
CAP_C2 = "# Plan\n1. Profile the widget.\n2. Cache the layout and the fonts.\n"
CAP_C3 = "# Plan\n1. Profile the widget.\n2. Drop the cache.\n"
CAP_P = "2. Cache the layout.\n"


class Project:
    """A scratch project: aitasks/, aiplans/ and the store, driven via the CLI."""

    def __init__(self, root: Path):
        self.root = root
        (root / "aitasks").mkdir()
        (root / "aiplans").mkdir()

    # --- fixtures -----------------------------------------------------------
    def task_path(self, tid):
        if "_" in tid:
            p, c = tid.split("_")
            return self.root / "aitasks" / f"t{p}" / f"t{p}_{c}_foo.md"
        return self.root / "aitasks" / f"t{tid}_foo.md"

    def write_task(self, tid="1_2", body=BODY, created=CREATED, extra=""):
        path = self.task_path(tid)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nstatus: Ready\n{extra}created_at: {created}\n---\n\n{body}")
        return path

    def plan_path(self, tid):
        if "_" in tid:
            p = tid.split("_")[0]
            return self.root / "aiplans" / f"p{p}" / f"p{tid}_foo.md"
        return self.root / "aiplans" / f"p{tid}_foo.md"

    def write_plan(self, tid="1_2", text=PLAN):
        path = self.plan_path(tid)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def write_draft(self, name="draft.md", text=PLAN.split("---\n", 2)[2]):
        path = self.root / "drafts" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        return str(path)

    def record_file(self, tid="1_2"):
        return self.root / ".aitask-plainwords" / tid / "record.json"

    def record(self, tid="1_2"):
        return json.loads(self.record_file(tid).read_text())

    # --- CLI ----------------------------------------------------------------
    def run(self, *args, stdin=""):
        proc = subprocess.run([sys.executable, str(STORE_PY), *args], cwd=self.root,
                              input=stdin.encode("utf-8"), capture_output=True)
        return proc.returncode, proc.stdout.decode("utf-8")

    @staticmethod
    def field(out, key):
        for line in out.splitlines():
            if line.startswith(key + ":"):
                return line[len(key) + 1:]
        return None

    def inputs(self, tid="1_2", *flags, stdin=""):
        rc, out = self.run("inputs", tid, *flags, stdin=stdin)
        assert rc == 0, out
        return out

    def basis(self, tid="1_2", *flags, stdin=""):
        return self.field(self.inputs(tid, *flags, stdin=stdin), "BASIS")

    def token(self, tid="1_2"):
        return self.field(self.show(tid), "RECORD")

    def save(self, basis, tid="1_2", text=TEXT, producer="shadow"):
        rc, out = self.run("save", tid, "--basis", basis, "--producer", producer, stdin=text)
        return out.strip() if rc == 0 else f"RC{rc}:{out.strip()}"

    def observe(self, token, *flags, tid="1_2", stdin=""):
        rc, out = self.run("observe", tid, "--expect-record", token, *flags, stdin=stdin)
        return out.strip() if rc == 0 else f"RC{rc}:{out.strip()}"

    def observe_capture(self, text, partial=False, tid="1_2"):
        flags = ["--plan-capture"] + (["--partial"] if partial else [])
        return self.observe(self.token(tid), *flags, tid=tid, stdin=text)

    def observe_draft(self, path, tid="1_2"):
        return self.observe(self.token(tid), "--plan-draft", path, tid=tid)

    def show(self, tid="1_2"):
        rc, out = self.run("show", tid)
        assert rc == 0, out
        return out

    def state(self, tid="1_2"):
        out = self.show(tid)
        reasons = sorted(line[7:] for line in out.splitlines() if line.startswith("REASON:"))
        return self.field(out, "STATE"), reasons

    def save_capture(self, text, partial=False, tid="1_2", body=TEXT):
        flags = ["--plan-capture"] + (["--partial"] if partial else [])
        return self.save(self.basis(tid, *flags, stdin=text), tid=tid, text=body)


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pws_test_"))
        self.p = Project(self.tmp)
        self.p.write_task()

    def tearDown(self):
        for dirpath, dirnames, _files in os.walk(self.tmp):
            for d in dirnames:
                try:
                    os.chmod(os.path.join(dirpath, d), 0o755)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def assertState(self, expected_state, expected_reasons, tid="1_2"):
        self.assertEqual((expected_state, sorted(expected_reasons)), self.p.state(tid))

    def saved_capture_record(self, cap=CAP_C1, partial=False):
        self.assertTrue(self.p.save_capture(cap, partial).startswith("SAVED:"))


class TestBasics(StoreTestCase):
    def test_absent_then_saved_fresh(self):
        self.assertState("absent", [])
        self.assertEqual("RECORD:-", [l for l in self.p.show().splitlines() if l.startswith("RECORD")][0])
        self.assertTrue(self.p.save(self.p.basis()).startswith("SAVED:"))
        self.assertState("fresh", [])
        out = self.p.show()
        self.assertEqual("shadow", self.p.field(out, "PRODUCER"))
        self.assertEqual("none", self.p.field(out, "PLAN_SOURCE"))
        texts = [pws.dec(l[5:]) for l in out.splitlines() if l.startswith("TEXT:")]
        self.assertEqual(TEXT.rstrip("\n").split("\n"), texts)

    def test_inputs_echoes_the_hashed_text(self):
        self.p.write_plan()
        out = self.p.inputs()
        self.assertEqual("file", self.p.field(out, "PLAN_SOURCE"))
        nonce = self.p.field(out, "TASK_TEXT_BEGIN")
        self.assertIn("Make the widget faster.", out.split(f"TASK_TEXT_BEGIN:{nonce}")[1])
        plan_part = out.split(f"PLAN_TEXT_BEGIN:{nonce}\n")[1].split(f"\nPLAN_TEXT_END:{nonce}")[0]
        self.assertNotIn("Base branch", plan_part)
        self.assertIn("2. Cache the layout.", plan_part)

    def test_inputs_then_edit_then_save_reads_stale(self):
        basis = self.p.basis()
        self.p.write_task(body=BODY + "\nAlso the menu.\n")
        self.assertTrue(self.p.save(basis).startswith("SAVED:"))
        self.assertState("stale", ["task_changed"])

    def test_stale_save_with_no_fresh_record_is_stored(self):
        self.p.save(self.p.basis())
        old = self.p.basis()
        self.p.write_task(body=BODY + "\nedit 1\n")
        self.assertState("stale", ["task_changed"])
        self.assertTrue(self.p.save(old, text="Goal: other.\n").startswith("SAVED:"))
        self.assertIn("TEXT:Goal: other.", self.p.show())

    def test_reverse_order_producers(self):
        for first in ("A", "B"):
            with self.subTest(first_saver=first):
                self.p.write_task()
                if self.p.record_file().exists():
                    self.p.record_file().unlink()
                b1 = self.p.basis()
                self.p.write_task(body=BODY + "\nedited\n")
                b2 = self.p.basis()
                if first == "B":   # B (current basis) saves, then A's older B1
                    self.assertTrue(self.p.save(b2, text="Goal: B.\n").startswith("SAVED:"))
                    self.assertEqual("KEPT_NEWER", self.p.save(b1, text="Goal: A.\n"))
                    self.assertIn("TEXT:Goal: B.", self.p.show())
                else:              # A's older B1 saves first (stale), then B's B2
                    self.assertTrue(self.p.save(b1, text="Goal: A.\n").startswith("SAVED:"))
                    self.assertTrue(self.p.save(b2, text="Goal: B.\n").startswith("SAVED:"))
                    self.assertState("fresh", [])
                    self.assertIn("TEXT:Goal: B.", self.p.show())

    def test_save_after_archival(self):
        basis = self.p.basis()
        self.p.task_path("1_2").unlink()
        self.assertEqual("ARCHIVED", self.p.save(basis))

    def test_saved_text_layout(self):
        basis = self.p.basis()
        self.assertEqual("BAD_TEXT:heading", self.p.save(basis, text="## Goal\nx\n"))
        self.assertEqual("BAD_TEXT:fence", self.p.save(basis, text="Goal: x\n```\ncode\n```\n"))
        self.assertEqual("absent", self.p.state()[0])
        self.assertEqual("EMPTY", self.p.save(basis, text="  \n"))
        self.assertEqual("TOO_LARGE", self.p.save(basis, text="x" * (16 * 1024 + 1)))
        self.assertTrue(self.p.save(basis, text="Goal: fix issue #12.\n\nWhat changes: y.\n\n"
                                                "Approach: z.\n").startswith("SAVED:"))
        before = self.p.show()
        self.assertEqual("BAD_TEXT:heading", self.p.save(basis, text="# Title\n"))
        self.assertEqual(before, self.p.show())

    def test_malformed_record_reads_unknown(self):
        self.p.save(self.p.basis())
        self.p.record_file().write_text("{not json")
        self.assertState("unknown", ["record_unreadable"])
        self.assertEqual("unknown", pws.read_entry(self.tmp, "1_2").state)

    def test_read_across_roots(self):
        other = Path(tempfile.mkdtemp(prefix="pws_other_"))
        try:
            q = Project(other)
            q.write_task(body="## Goal\n\nSomething else.\n")
            q.save(q.basis(), text="Goal: other project.\n")
            self.p.save(self.p.basis())
            self.assertEqual(TEXT, pws.read_entry(self.tmp, "1_2").text)
            self.assertEqual("Goal: other project.\n", pws.read_entry(other, "t1_2").text)
            self.assertEqual("fresh", pws.read_entry(other, "1_2").state)
        finally:
            shutil.rmtree(other, ignore_errors=True)

    def test_read_entry_never_raises(self):
        self.assertEqual(("unknown", ("read_error",)),
                         pws.read_entry(self.tmp, "not-an-id")[:2])
        self.assertEqual("absent", pws.read_entry(self.tmp, "9").state)


class TestIdentity(StoreTestCase):
    def test_reused_child(self):
        self.saved_capture_record()
        self.p.observe_capture(CAP_C2)        # an observation on the old record
        old_basis = self.p.basis()
        self.p.write_task(created="2026-02-02 11:11", body="## Goal\n\nA new task.\n")
        self.assertState("absent", ["other_incarnation"])
        self.assertEqual("BAD_BASIS:incarnation", self.p.save(old_basis))
        # The new task's first PARTIAL save succeeds over the old complete record.
        result = self.p.save_capture(CAP_P, partial=True, body="Goal: new.\n")
        self.assertTrue(result.startswith("SAVED:"), result)
        self.assertState("fresh", ["plan_partial"])
        rec = self.p.record()
        self.assertEqual("2026-02-02 11:11", rec["task_created_at"])
        self.assertEqual({"draft": None, "capture": None}, rec["observations"])

    def crlf_task(self, created=CREATED, body=BODY):
        path = self.p.write_task(created=created, body=body)
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        return path

    def test_crlf_task_keeps_its_identity(self):
        self.assertTrue(self.p.save(self.p.basis()).startswith("SAVED:"))
        old_basis = self.p.basis()
        self.crlf_task()
        # Line endings are not an edit: same incarnation, same body digest.
        self.assertState("fresh", [])
        self.assertIn(f"|{CREATED}|", self.p.basis())
        self.assertEqual(self.p.basis(), old_basis)

    def test_crlf_reused_child_is_another_incarnation(self):
        self.crlf_task()
        self.assertTrue(self.p.save(self.p.basis()).startswith("SAVED:"))
        self.assertEqual(CREATED, self.p.record()["task_created_at"])
        old_basis = self.p.basis()
        self.crlf_task(created="2026-02-02 11:11", body="## Goal\n\nA new task.\n")
        self.assertState("absent", ["other_incarnation"])
        self.assertEqual("BAD_BASIS:incarnation", self.p.save(old_basis))

    def test_reused_child_non_partial_first_save(self):
        self.assertTrue(self.p.save_capture(CAP_C1).startswith("SAVED:"))
        self.p.write_task(created="2026-02-02 11:11", body="## Goal\n\nA new task.\n")
        self.assertTrue(self.p.save(self.p.basis()).startswith("SAVED:"))
        self.assertState("fresh", [])

    def test_unreadable_record_is_replaced(self):
        self.p.save(self.p.basis())
        self.p.record_file().write_text("{}")
        self.assertTrue(self.p.save(self.p.basis()).startswith("SAVED:"))
        self.assertState("fresh", [])

    def test_cross_task_token(self):
        self.p.write_task("1_3")       # same created_at, byte-identical body
        self.p.save(self.p.basis("1_2"), tid="1_2")
        before = self.p.show("1_3")
        self.assertEqual("BAD_BASIS:task", self.p.save(self.p.basis("1_2"), tid="1_3"))
        self.assertEqual("BAD_RECORD:task",
                         self.p.observe(self.p.token("1_2"), "--plan-capture", tid="1_3",
                                        stdin=CAP_C1))
        self.assertEqual(before, self.p.show("1_3"))
        self.assertFalse(self.p.record_file("1_3").exists())

    def test_bad_grammar(self):
        self.assertEqual("BAD_BASIS:grammar", self.p.save("pw1|garbage"))
        self.assertEqual("BAD_RECORD:grammar",
                         self.p.observe("nope", "--plan-capture", stdin=CAP_C1))


class TestObservations(StoreTestCase):
    def test_draft_appears(self):
        self.assertEqual("OBSERVE_SKIPPED:no_record",
                         self.p.observe(pws.encode_record_token("1_2", CREATED, "0" * 32),
                                        "--plan-draft", self.p.write_draft()))
        self.p.save(self.p.basis())
        old = self.p.token()
        draft = self.p.write_draft()
        self.assertEqual("OBSERVED:draft", self.p.observe_draft(draft))
        self.assertState("stale", ["plan_appeared"])
        self.assertEqual("stale", pws.read_entry(self.tmp, "1_2").state)
        self.assertEqual("OBSERVE_SKIPPED:record_changed",
                         self.p.observe(old, "--plan-draft", draft))

    def test_observation_persistence(self):
        self.p.save(self.p.basis())
        a_none = self.p.basis()                       # producer A, no plan
        draft = self.p.write_draft()
        self.p.observe_draft(draft)                   # the shadow sees a draft
        self.assertTrue(self.p.save(a_none).startswith("SAVED:"))
        self.assertState("stale", ["plan_appeared"])
        self.assertIsNotNone(self.p.record()["observations"]["draft"])
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        self.assertState("fresh", [])
        self.assertIsNone(self.p.record()["observations"]["draft"])
        # A file basis clears it too. Start again from a `none` record, so the
        # observation below is a real pending one (on the fresh draft record a
        # `none` save is KEPT_NEWER and re-observing the same draft is a no-op).
        self.assertEqual("PRUNED:1_2", self.p.run("prune", "1_2")[1].strip())
        self.assertTrue(self.p.save(a_none).startswith("SAVED:"))
        self.assertEqual("OBSERVED:draft", self.p.observe_draft(draft))
        self.assertEqual(draft, self.p.record()["observations"]["draft"]["path"])
        self.assertState("stale", ["plan_appeared"])
        self.p.write_plan()
        self.assertTrue(self.p.save(self.p.basis()).startswith("SAVED:"))
        self.assertState("fresh", [])
        self.assertEqual({"draft": None, "capture": None}, self.p.record()["observations"])

    def test_record_token_covers_observations(self):
        self.saved_capture_record(CAP_C1)
        t0 = self.p.token()                                   # A and B both read T0
        self.assertEqual("OBSERVED:capture",
                         self.p.observe(t0, "--plan-capture", stdin=CAP_C2))   # A: C2
        t1 = self.p.token()
        self.assertNotEqual(t0, t1)
        self.assertEqual(self.p.field(self.p.show(), "BASIS"),
                         self.p.basis("1_2", "--plan-capture", stdin=CAP_C1))  # basis unchanged
        before = self.p.show()
        self.assertEqual("OBSERVE_SKIPPED:record_changed",
                         self.p.observe(t0, "--plan-capture", stdin=CAP_C1))   # B: late C1
        self.assertEqual(before, self.p.show())
        self.assertState("stale", ["plan_changed"])
        self.assertEqual("OBSERVE_CONFIRMED",
                         self.p.observe(t1, "--plan-capture", stdin=CAP_C1))   # B re-reads
        self.assertState("fresh", [])

    def test_revision_is_never_reused(self):
        self.saved_capture_record(CAP_C1)
        t0 = self.p.token()
        state0 = {k: self.p.record()[k] for k in ("basis", "observations")}
        # X reads T0 and captures C2, then pauses. Y observes C2, then C1.
        self.assertEqual("OBSERVED:capture", self.p.observe(t0, "--plan-capture", stdin=CAP_C2))
        self.assertEqual("OBSERVE_CONFIRMED", self.p.observe_capture(CAP_C1))
        t2 = self.p.token()
        state2 = {k: self.p.record()[k] for k in ("basis", "observations")}
        self.assertEqual(state0, state2)            # A-B-A: same evidence...
        self.assertNotEqual(t0, t2)                 # ...but a new revision
        # Why the token carries a revision: a content hash would recur.
        content_hash = lambda s: hashlib.sha256(json.dumps(s, sort_keys=True).encode()).hexdigest()
        self.assertEqual(content_hash(state0), content_hash(state2))
        before = self.p.show()
        self.assertEqual("OBSERVE_SKIPPED:record_changed",
                         self.p.observe(t0, "--plan-capture", stdin=CAP_C2))
        self.assertEqual(before, self.p.show())
        self.assertState("fresh", [])
        self.assertEqual("KEPT_NEWER", self.p.save_capture(CAP_C2))

    def test_noop_confirmation_rotates_revision(self):
        self.saved_capture_record(CAP_C1)
        t0 = self.p.token()                          # A reads T0, captures C2, pauses
        state0 = {k: self.p.record()[k] for k in ("basis", "observations")}
        self.assertEqual("OBSERVE_CONFIRMED",
                         self.p.observe(t0, "--plan-capture", stdin=CAP_C1))   # B confirms C1
        t1 = self.p.token()
        self.assertNotEqual(t0, t1)
        self.assertEqual(state0, {k: self.p.record()[k] for k in ("basis", "observations")})
        self.assertState("fresh", [])
        self.assertEqual("OBSERVE_SKIPPED:record_changed",
                         self.p.observe(t0, "--plan-capture", stdin=CAP_C2))   # A, late
        self.assertState("fresh", [])
        self.assertEqual("KEPT_NEWER", self.p.save_capture(CAP_C2))

    def test_calls_that_change_nothing_keep_the_revision(self):
        draft = self.p.write_draft()
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        t0 = self.p.token()
        self.assertEqual("OBSERVE_UNCHANGED", self.p.observe(t0, "--plan-draft", draft))
        self.assertEqual("BAD_TEXT:heading", self.p.save(self.p.basis(), text="# x\n"))
        self.assertEqual("OBSERVE_SKIPPED:record_changed",
                         self.p.observe("pwr1|1_2|2026-01-01 10:00|" + "f" * 32,
                                        "--plan-draft", draft))
        self.assertEqual(t0, self.p.token())


class TestCaptures(StoreTestCase):
    def test_screen_only_plan_inputs(self):
        out = self.p.inputs("1_2", "--plan-capture", stdin=CAP_C1)
        self.assertEqual("capture", self.p.field(out, "PLAN_SOURCE"))
        self.assertEqual("complete", self.p.field(out, "PLAN_CAPTURE"))
        self.assertIn("2. Cache the layout.", out)
        sha = pws.sha256_text(pws.normalize_capture(CAP_C1))
        self.assertIn(f"|capture|{sha}|-|complete", self.p.field(out, "BASIS"))
        part = self.p.inputs("1_2", "--plan-capture", "--partial", stdin=CAP_C1)
        self.assertEqual("partial", self.p.field(part, "PLAN_CAPTURE"))
        self.assertEqual("NO_CAPTURE", self.p.inputs("1_2", "--plan-capture", stdin="").strip())

    def test_scrolled_out_of_view(self):
        self.saved_capture_record()
        out = self.p.inputs()
        self.assertEqual("none", self.p.field(out, "PLAN_SOURCE"))
        self.assertEqual("capture", self.p.field(out, "KNOWN_PLAN_UNAVAILABLE"))
        self.assertNotIn("PLAN_TEXT_BEGIN", out)
        before = self.p.record_file().read_bytes()
        self.assertEqual("KEPT_NEWER", self.p.save(self.p.field(out, "BASIS")))
        self.assertEqual(before, self.p.record_file().read_bytes())
        self.assertState("fresh", [])

    def test_revised_capture_refresh(self):
        self.saved_capture_record(CAP_C1)
        self.p.observe_capture(CAP_C2)
        self.assertState("stale", ["plan_changed"])
        self.assertTrue(self.p.save_capture(CAP_C2).startswith("SAVED:"))
        self.assertState("fresh", [])
        self.assertEqual({"draft": None, "capture": None}, self.p.record()["observations"])

    def test_direct_refresh_needs_the_observation_first(self):
        self.saved_capture_record(CAP_C1)
        self.assertEqual("KEPT_NEWER", self.p.save_capture(CAP_C2))
        self.p.observe_capture(CAP_C2)
        self.assertTrue(self.p.save_capture(CAP_C2).startswith("SAVED:"))
        self.assertState("fresh", [])

    def test_draft_upgrades_a_capture(self):
        self.saved_capture_record(CAP_C1)
        draft = self.p.write_draft()
        self.assertTrue(self.p.save(self.p.basis("1_2", "--plan-draft", draft)).startswith("SAVED:"))
        self.assertState("fresh", [])

    def test_screen_only_plan_revision(self):
        self.saved_capture_record(CAP_C1)
        t0 = self.p.token()
        self.assertEqual("OBSERVE_CONFIRMED", self.p.observe_capture(CAP_C1_REWRAPPED))
        self.assertNotEqual(t0, self.p.token())
        self.assertEqual("OBSERVED:capture", self.p.observe_capture(CAP_C2))
        self.assertState("stale", ["plan_changed"])
        self.assertEqual("OBSERVE_CONFIRMED", self.p.observe_capture(CAP_C1))
        self.assertIsNone(self.p.record()["observations"]["capture"])
        self.assertState("fresh", [])
        self.assertEqual("OBSERVED:capture", self.p.observe_capture(CAP_P, partial=True))
        self.assertState("unknown", ["plan_unverifiable"])

    def test_partial_record_then_complete_capture(self):
        self.saved_capture_record(CAP_P, partial=True)
        self.assertState("fresh", ["plan_partial"])
        self.p.observe_capture(CAP_C1)
        self.assertState("unknown", ["plan_unverifiable"])

    def test_older_capture_after_newer_revision(self):
        self.saved_capture_record(CAP_C1)
        self.p.observe_capture(CAP_C2)
        self.assertTrue(self.p.save_capture(CAP_C1).startswith("SAVED:"))
        self.assertState("stale", ["plan_changed"])
        self.assertEqual(pws.sha256_text(pws.normalize_capture(CAP_C2)),
                         self.p.record()["observations"]["capture"]["sha256"])
        self.assertTrue(self.p.save_capture(CAP_C3).startswith("SAVED:"))   # revised again
        self.assertState("stale", ["plan_changed"])
        self.assertEqual("OBSERVE_CONFIRMED", self.p.observe_capture(CAP_C3))
        self.assertState("fresh", [])

    def test_older_capture_control_newer_save_is_fresh(self):
        self.saved_capture_record(CAP_C1)
        self.p.observe_capture(CAP_C2)
        self.assertTrue(self.p.save_capture(CAP_C2).startswith("SAVED:"))
        self.assertState("fresh", [])

    def test_partial_capture_refresh_is_kept_complete(self):
        self.saved_capture_record(CAP_C1)
        self.assertEqual("OBSERVED:capture", self.p.observe_capture(CAP_P, partial=True))
        self.assertState("unknown", ["plan_unverifiable"])
        before = self.p.record_file().read_bytes()
        self.assertEqual("KEPT_COMPLETE", self.p.save_capture(CAP_P, partial=True))
        self.assertEqual(before, self.p.record_file().read_bytes())
        self.assertState("unknown", ["plan_unverifiable"])
        # Recovery through a comparable source.
        self.assertEqual("OBSERVE_CONFIRMED", self.p.observe_capture(CAP_C1))
        self.assertState("fresh", [])
        self.p.observe_capture(CAP_P, partial=True)
        self.p.observe_capture(CAP_C2)
        self.assertState("stale", ["plan_changed"])
        self.assertTrue(self.p.save_capture(CAP_C2).startswith("SAVED:"))
        self.assertState("fresh", [])

    def test_kept_complete_over_draft_file_and_stale_records(self):
        # While a draft or the file exists, inputs prefers it over a capture,
        # so the partial basis is one taken before that record was written.
        partial = self.p.basis("1_2", "--plan-capture", "--partial", stdin=CAP_P)
        draft = self.p.write_draft()
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        before = self.p.record_file().read_bytes()
        self.assertEqual("KEPT_COMPLETE", self.p.save(partial))
        self.assertEqual(before, self.p.record_file().read_bytes())
        self.p.record_file().unlink()
        os.unlink(draft)
        self.p.write_plan()
        self.p.save(self.p.basis())
        self.assertEqual("KEPT_COMPLETE", self.p.save(partial))
        self.p.plan_path("1_2").unlink()                     # file record, now stale
        self.assertEqual("KEPT_COMPLETE", self.p.save_capture(CAP_P, partial=True))
        self.p.record_file().unlink()
        self.saved_capture_record(CAP_C1)
        self.p.write_task(body=BODY + "\nedited\n")          # stale complete record
        self.assertEqual("stale", self.p.state()[0])
        self.assertEqual("KEPT_COMPLETE", self.p.save_capture(CAP_P, partial=True))

    def test_partial_capture_saved_over_none_or_absent(self):
        self.assertTrue(self.p.save_capture(CAP_P, partial=True).startswith("SAVED:"))
        self.assertState("fresh", ["plan_partial"])
        self.p.record_file().unlink()
        self.p.save(self.p.basis())
        self.p.write_task(body=BODY + "\nx\n")
        self.assertTrue(self.p.save_capture(CAP_P, partial=True).startswith("SAVED:"))
        self.assertState("fresh", ["plan_partial"])


class TestDrafts(StoreTestCase):
    def test_fresh_source_downgrade(self):
        self.p.save(self.p.basis(), producer="sitrep")
        sitrep_none = self.p.basis()
        draft = self.p.write_draft()
        self.p.observe_draft(draft)
        self.p.save(self.p.basis("1_2", "--plan-draft", draft), text="Goal: draft based.\n")
        self.assertState("fresh", [])
        self.assertEqual("KEPT_NEWER", self.p.save(sitrep_none, producer="sitrep"))
        self.assertIn("TEXT:Goal: draft based.", self.p.show())
        # Control: the draft changes, the draft record goes stale, the none save is stored.
        Path(draft).write_text("# Plan\n\n1. Something else.\n")
        self.assertState("stale", ["plan_changed"])
        self.assertTrue(self.p.save(sitrep_none, producer="sitrep").startswith("SAVED:"))
        self.assertState("stale", ["plan_appeared"])
        self.assertEqual(draft, self.p.record()["observations"]["draft"]["path"])

    def test_both_fresh_later_save_overwrites(self):
        self.p.save(self.p.basis(), text="Goal: first.\n")
        self.p.save(self.p.basis(), text="Goal: second.\n")
        self.assertIn("TEXT:Goal: second.", self.p.show())

    def test_every_producer_is_accepted_and_recorded(self):
        for producer in ("shadow", "sitrep", "priority"):
            self.assertTrue(self.p.save(self.p.basis(), producer=producer)
                            .startswith("SAVED:"), producer)
            self.assertEqual(producer, pws.read_entry(self.p.root, "1_2").producer)
        self.assertEqual(("shadow", "sitrep", "priority"), pws.PRODUCERS)

    def test_known_draft_reused(self):
        draft = self.p.write_draft()
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        out = self.p.inputs()
        self.assertEqual("draft", self.p.field(out, "PLAN_SOURCE"))
        self.assertEqual("yes", self.p.field(out, "PLAN_KNOWN"))
        self.assertTrue(self.p.save(self.p.field(out, "BASIS"), producer="sitrep").startswith("SAVED:"))
        self.assertState("fresh", [])

    def test_known_draft_gone(self):
        draft = self.p.write_draft()
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        os.unlink(draft)
        self.assertState("unknown", ["plan_source_gone"])
        out = self.p.inputs()
        self.assertEqual("none", self.p.field(out, "PLAN_SOURCE"))
        self.assertEqual("draft", self.p.field(out, "KNOWN_PLAN_UNAVAILABLE"))
        self.assertTrue(self.p.save(self.p.field(out, "BASIS")).startswith("SAVED:"))
        self.assertState("unknown", ["plan_source_gone"])
        new = self.p.write_draft("new.md")
        self.p.save(self.p.basis("1_2", "--plan-draft", new))
        self.assertState("fresh", [])
        # The same recovery through a file basis (rule a): carry the gone
        # draft again, then save from the externalized plan.
        os.unlink(new)
        self.assertTrue(self.p.save(self.p.field(out, "BASIS")).startswith("SAVED:"))
        self.assertState("unknown", ["plan_source_gone"])
        self.p.write_plan()
        self.p.save(self.p.basis())
        self.assertState("fresh", [])

    def test_draft_status(self):
        self.p.write_plan()
        same = self.p.write_draft("same.md", PLAN.split("---\n", 2)[2].replace("- [ ] step one",
                                                                               "- [x] step one"))
        out = self.p.inputs("1_2", "--plan-draft", same)
        self.assertEqual("file", self.p.field(out, "PLAN_SOURCE"))
        self.assertEqual("same", self.p.field(out, "DRAFT_STATUS"))
        edited = self.p.write_draft("edited.md", "# Plan\n\n1. Rewrite the widget.\n")
        out = self.p.inputs("1_2", "--plan-draft", edited)
        self.assertEqual("differs", self.p.field(out, "DRAFT_STATUS"))
        self.assertEqual("file", self.p.field(out, "PLAN_SOURCE"))
        self.assertIn("2. Cache the layout.", out)
        self.p.plan_path("1_2").unlink()
        out = self.p.inputs("1_2", "--plan-draft", edited)
        self.assertEqual("draft", self.p.field(out, "PLAN_SOURCE"))
        self.assertIsNone(self.p.field(out, "DRAFT_STATUS"))
        self.assertFalse((self.tmp / ".aitask-plainwords").exists())


class TestStalenessRows(StoreTestCase):
    def test_file_rows(self):
        self.p.write_plan()
        self.p.save(self.p.basis())
        self.p.write_plan(text=PLAN.replace("Cache the layout", "Cache nothing"))
        self.assertState("stale", ["plan_changed"])
        self.p.plan_path("1_2").unlink()
        self.assertState("stale", ["plan_removed"])

    def test_draft_with_externalized_plan(self):
        draft = self.p.write_draft()
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        self.p.write_plan()                         # same body, YAML header added
        self.assertState("fresh", [])
        self.p.write_plan(text=PLAN.replace("Cache the layout", "Cache nothing"))
        self.assertState("stale", ["plan_changed"])

    def test_draft_rehashed_and_other_path(self):
        draft = self.p.write_draft()
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        Path(draft).write_text("# Plan\n\n1. Changed.\n")
        self.assertState("stale", ["plan_changed"])
        Path(draft).write_text(PLAN.split("---\n", 2)[2])
        self.p.observe_draft(self.p.write_draft("other.md"))
        self.assertState("stale", ["plan_changed"])

    def test_capture_or_none_then_plan_appears(self):
        self.saved_capture_record()
        self.p.write_plan()
        self.assertState("stale", ["plan_appeared"])

    def test_capture_with_draft_observation(self):
        self.saved_capture_record()
        self.p.observe_draft(self.p.write_draft())
        self.assertState("stale", ["plan_appeared"])

    def test_none_with_capture_observation(self):
        self.p.save(self.p.basis())
        self.p.observe_capture(CAP_C1)
        self.assertState("stale", ["plan_appeared"])

    def test_task_unreadable(self):
        self.p.save(self.p.basis())
        self.p.task_path("1_2").unlink()
        self.assertState("unknown", ["task_unreadable"])

    def test_capture_rows(self):
        self.saved_capture_record()
        self.p.observe_capture(CAP_C2)
        self.assertState("stale", ["plan_changed"])
        self.p.observe_capture(CAP_P, partial=True)
        self.assertState("unknown", ["plan_unverifiable"])

    def test_every_reason_is_kept(self):
        self.p.write_plan()
        self.p.save(self.p.basis())
        self.p.write_task(body=BODY + "\nedit\n")
        self.p.write_plan(text=PLAN + "\n3. More.\n")
        self.assertState("stale", ["plan_changed", "task_changed"])


class TestFailedSaves(StoreTestCase):
    def test_lock_busy_writes_nothing(self):
        for seeded in (False, True):
            with self.subTest(seeded=seeded):
                if seeded:
                    self.p.save(self.p.basis())
                before = self.p.show()
                lock = self.tmp / ".aitask-plainwords" / ".locks" / "1_2.lock"
                lock.parent.mkdir(parents=True, exist_ok=True)
                with open(lock, "a") as fh:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                    rc, out = self.p.run("save", "1_2", "--basis", self.p.basis(),
                                         "--producer", "shadow", stdin="Goal: x.\n")
                self.assertEqual((3, "LOCK_BUSY"), (rc, out.strip()))
                self.assertEqual(before, self.p.show())

    @unittest.skipIf(os.geteuid() == 0, "permissions do not bind root")
    def test_unwritable_store_writes_nothing(self):
        self.p.save(self.p.basis())
        before = self.p.show()
        sdir = self.tmp / ".aitask-plainwords" / "1_2"
        os.chmod(sdir, stat.S_IRUSR | stat.S_IXUSR)
        rc, out = self.p.run("save", "1_2", "--basis", self.p.basis(), "--producer",
                             "shadow", stdin="Goal: y.\n")
        os.chmod(sdir, 0o755)
        self.assertEqual(4, rc, out)
        self.assertTrue(out.startswith("WRITE_ERROR:"))
        self.assertEqual(before, self.p.show())

    @unittest.skipIf(os.geteuid() == 0, "permissions do not bind root")
    def test_unwritable_first_save(self):
        root = self.tmp / ".aitask-plainwords"
        root.mkdir()
        os.chmod(root, stat.S_IRUSR | stat.S_IXUSR)
        rc, out = self.p.run("save", "1_2", "--basis", self.p.basis(), "--producer",
                             "shadow", stdin="Goal: y.\n")
        os.chmod(root, 0o755)
        self.assertEqual(4, rc, out)
        self.assertEqual("absent", self.p.state()[0])


class TestPrune(StoreTestCase):
    def test_prune(self):
        rc, out = self.p.run("prune", "1_2")
        self.assertEqual((0, "PRUNED:absent"), (rc, out.strip()))
        self.assertFalse((self.tmp / ".aitask-plainwords").exists())
        self.p.save(self.p.basis())
        rc, out = self.p.run("prune", "1_2")
        self.assertEqual("PRUNED:1_2", out.strip())
        self.assertFalse((self.tmp / ".aitask-plainwords" / "1_2").exists())
        rc, out = self.p.run("prune", "1_2")
        self.assertEqual("PRUNED:absent", out.strip())

    def test_prune_refuses_a_symlink_and_a_broken_root(self):
        target = self.tmp / "elsewhere"
        target.mkdir()
        (target / "keep.txt").write_text("x")
        root = self.tmp / ".aitask-plainwords"
        root.mkdir()
        os.symlink(target, root / "1_2")
        rc, _out = self.p.run("prune", "1_2")
        self.assertEqual(4, rc)
        self.assertTrue((target / "keep.txt").exists())
        os.unlink(root / "1_2")
        shutil.rmtree(root)
        root.write_text("not a dir")
        rc, _out = self.p.run("prune", "1_2")
        self.assertEqual(4, rc)

    def test_usage_errors(self):
        self.assertEqual(2, self.p.run("show", "abc")[0])
        self.assertEqual(2, self.p.run("inputs", "1_2", "--partial")[0])
        self.assertEqual(2, self.p.run("save", "1_2", "--basis", "x", "--producer", "me")[0])
        self.assertEqual(2, self.p.run("inputs", "1_2", "--plan-draft", "/no/such.md")[0])


NOT_ROOT = unittest.skipIf(os.geteuid() == 0, "permissions do not bind root")


class TestFailedLookups(StoreTestCase):
    """A lookup that fails is never an absence: it reads `unknown` /
    `read_error`, answers READ_ERROR, and never clears evidence."""

    def locked(self, path):
        class _Ctx:
            def __enter__(self):
                os.chmod(path, 0)

            def __exit__(self, *exc):
                os.chmod(path, 0o755)
                return False
        return _Ctx()

    @NOT_ROOT
    def test_unreadable_plan_dir(self):
        self.p.save(self.p.basis())
        self.p.write_plan()
        self.assertState("stale", ["plan_appeared"])
        with self.locked(self.p.plan_path("1_2").parent):
            self.assertState("unknown", ["read_error"])
            out = self.p.inputs()
            self.assertTrue(out.startswith("READ_ERROR:"), out)
            self.assertIsNone(self.p.field(out, "PLAN_SOURCE"))
        self.assertState("stale", ["plan_appeared"])

    @NOT_ROOT
    def test_unreadable_task_dir(self):
        basis = self.p.basis()
        self.p.save(basis)
        with self.locked(self.p.task_path("1_2").parent):
            self.assertTrue(self.p.inputs().startswith("READ_ERROR:"))
            self.assertTrue(self.p.save(basis).startswith("READ_ERROR:"))
            self.assertState("unknown", ["read_error"])
        self.assertState("fresh", [])

    @NOT_ROOT
    def test_draft_behind_an_inaccessible_dir_is_kept(self):
        a = self.p.write_draft("a.md")
        b = self.p.write_draft("b.md", "# Plan\n\n1. Another way.\n")
        a_dir = self.tmp / "a_dir"
        a_dir.mkdir()
        a = str(Path(a).rename(a_dir / "a.md"))
        self.p.save(self.p.basis("1_2", "--plan-draft", a), text="Goal: A.\n")
        b_basis = self.p.basis("1_2", "--plan-draft", b)
        before = self.p.record_file().read_bytes()
        with self.locked(a_dir):
            self.assertState("unknown", ["read_error"])
            out = self.p.inputs()
            self.assertEqual("none", self.p.field(out, "PLAN_SOURCE"))
            self.assertEqual("draft", self.p.field(out, "KNOWN_PLAN_UNAVAILABLE"))
            # The existing record's evidence cannot be read: refused, unchanged.
            self.assertTrue(self.p.save(b_basis, text="Goal: B.\n").startswith("READ_ERROR:"))
        self.assertEqual(before, self.p.record_file().read_bytes())
        self.assertState("fresh", [])
        # Draft A is still evidence once it can be read again.
        self.assertEqual("KEPT_NEWER", self.p.save(b_basis, text="Goal: B.\n"))
        # Control: a draft that is really gone is accounted for by rule (b).
        os.unlink(a)
        self.assertTrue(self.p.save(self.p.basis("1_2", "--plan-draft", b),
                                    text="Goal: B.\n").startswith("SAVED:"))
        self.assertState("fresh", [])

    def test_unreadable_draft_bytes(self):
        draft = self.p.write_draft()
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        token = self.p.token()
        Path(draft).write_bytes(b"\xff\xfe not utf-8\n")
        self.assertState("unknown", ["read_error"])
        out = self.p.inputs()
        self.assertEqual("none", self.p.field(out, "PLAN_SOURCE"))
        self.assertEqual("draft", self.p.field(out, "KNOWN_PLAN_UNAVAILABLE"))
        rc, out = self.p.run("inputs", "1_2", "--plan-draft", draft)
        self.assertEqual(0, rc)
        self.assertTrue(out.startswith("READ_ERROR:"), out)
        # Observing the basis draft's own path is OBSERVE_UNCHANGED by contract
        # (its content is re-hashed by code); another unreadable draft is a read
        # error that writes nothing.
        other = self.p.write_draft("other.md")
        Path(other).write_bytes(b"\xff\n")
        self.assertTrue(self.p.observe(token, "--plan-draft", other).startswith("READ_ERROR:"))
        self.assertEqual(token, self.p.token())
        self.p.write_plan()
        rc, out = self.p.run("inputs", "1_2", "--plan-draft", draft)
        self.assertEqual(0, rc)
        self.assertTrue(out.startswith("READ_ERROR:"), out)
        self.assertNotIn("DRAFT_STATUS", out)

    def test_numeric_prefix_parent_names(self):
        task = self.p.root / "aitasks" / "t42_2026_release.md"
        task.write_text(f"---\nstatus: Ready\ncreated_at: {CREATED}\n---\n\n## Goal\n\nShip.\n")
        out = self.p.inputs("42")
        self.assertIn("|42|", self.p.field(out, "BASIS"))
        self.assertTrue(self.p.save(self.p.basis("42"), tid="42").startswith("SAVED:"))
        self.assertState("fresh", [], tid="42")
        (self.p.root / "aiplans" / "p42_2026_release.md").write_text(PLAN)
        self.assertState("stale", ["plan_appeared"], tid="42")
        self.assertEqual("file", self.p.field(self.p.inputs("42"), "PLAN_SOURCE"))
        # A child of 42 is not task 42, and task 42's plan is not the child's.
        self.p.write_task("42_1")
        self.assertEqual("none", self.p.field(self.p.inputs("42_1"), "PLAN_SOURCE"))

    def test_markdown_rule_is_not_a_yaml_header(self):
        text = "----\n## Goal\nKeep the old widget\n----\nrest\n"
        draft = self.p.write_draft("rule.md", text)
        out = self.p.inputs("1_2", "--plan-draft", draft)
        self.assertIn("Keep the old widget", out)
        self.p.save(self.p.field(out, "BASIS"))
        self.assertState("fresh", [])
        Path(draft).write_text(text.replace("Keep", "Remove"))
        self.assertState("stale", ["plan_changed"])
        # A real front-matter block is still dropped.
        self.assertEqual("# Plan\n", pws.strip_yaml_header("---\na: 1\n---\n# Plan\n"))

    def test_symlinked_store_root_creates_nothing(self):
        target = self.tmp / "elsewhere"
        target.mkdir()
        os.symlink(target, self.tmp / ".aitask-plainwords")
        rc, out = self.p.run("save", "1_2", "--basis", self.p.basis(), "--producer",
                             "shadow", stdin="Goal: x.\n")
        self.assertEqual(4, rc, out)
        self.assertEqual(4, self.p.run("prune", "1_2")[0])
        self.assertEqual([], os.listdir(target))

    @NOT_ROOT
    def test_save_and_observe_refused_while_plan_dir_unreadable(self):
        old_none = self.p.basis()
        self.p.write_plan()
        self.assertTrue(self.p.save(self.p.basis(), text="Goal: from the plan.\n").startswith("SAVED:"))
        self.assertEqual("KEPT_NEWER", self.p.save(old_none, text="Goal: old.\n"))
        before, token = self.p.record_file().read_bytes(), self.p.token()
        with self.locked(self.p.plan_path("1_2").parent):
            self.assertTrue(self.p.save(old_none, text="Goal: old.\n").startswith("READ_ERROR:"))
            self.assertTrue(self.p.observe(token, "--plan-capture",
                                           stdin=CAP_C1).startswith("READ_ERROR:"))
            self.assertEqual(before, self.p.record_file().read_bytes())
        self.assertEqual(token, self.p.token())
        self.assertState("fresh", [])
        self.assertEqual("KEPT_NEWER", self.p.save(old_none, text="Goal: old.\n"))

    @NOT_ROOT
    def test_draft_arg_in_an_unsearchable_dir(self):
        self.p.save(self.p.basis())
        token = self.p.token()
        d = self.tmp / "hidden"
        d.mkdir()
        draft = d / "plan.md"
        draft.write_text("# Plan\n\n1. x\n")
        with self.locked(d):
            for args in (("inputs", "1_2", "--plan-draft", str(draft)),
                         ("observe", "1_2", "--expect-record", token, "--plan-draft", str(draft))):
                rc, out = self.p.run(*args)
                self.assertEqual(0, rc, args)
                self.assertTrue(out.startswith("READ_ERROR:"), (args, out))
        self.assertEqual(token, self.p.token())
        # A malformed argument is still a usage error.
        self.assertEqual(2, self.p.run("inputs", "1_2", "--plan-draft", str(d / "none.md"))[0])
        self.assertEqual(2, self.p.run("inputs", "1_2", "--plan-draft", str(d / "plan.txt"))[0])

    def test_observed_draft_that_cannot_be_read(self):
        self.p.save(self.p.basis())
        draft = self.p.write_draft()
        self.assertEqual("OBSERVED:draft", self.p.observe_draft(draft))
        self.assertState("stale", ["plan_appeared"])
        Path(draft).write_bytes(b"\xff not utf-8\n")
        self.assertState("unknown", ["plan_appeared", "read_error"])
        self.assertEqual("draft", self.p.field(self.p.inputs(), "KNOWN_PLAN_UNAVAILABLE"))
        # Independently established reasons are kept.
        self.p.write_task(body=BODY + "\nedited\n")
        self.assertState("unknown", ["plan_appeared", "read_error", "task_changed"])
        if os.geteuid() != 0:
            Path(draft).write_text("# Plan\n")
            os.chmod(draft, 0)
            try:
                self.assertEqual("unknown", self.p.state()[0])
                self.assertIn("read_error", self.p.state()[1])
            finally:
                os.chmod(draft, 0o644)

    def test_unreadable_observation_does_not_block_the_authoritative_file(self):
        self.p.save(self.p.basis())
        draft = self.p.write_draft()
        self.assertEqual("OBSERVED:draft", self.p.observe_draft(draft))
        Path(draft).write_bytes(b"\xff not utf-8\n")
        self.assertState("unknown", ["plan_appeared", "read_error"])
        # Once the plan is externalized it is authoritative (rule (a)): the old
        # observation is no longer consulted, so the record is plainly stale and
        # a save from the file accounts for it.
        self.p.write_plan()
        self.assertState("stale", ["plan_appeared"])
        out = self.p.inputs()
        self.assertEqual("file", self.p.field(out, "PLAN_SOURCE"))
        self.assertTrue(self.p.save(self.p.field(out, "BASIS")).startswith("SAVED:"))
        self.assertState("fresh", [])
        self.assertEqual({"draft": None, "capture": None}, self.p.record()["observations"])

    def test_externalized_plan_skips_the_observed_draft_lookup(self):
        self.p.save(self.p.basis())
        draft = self.p.write_draft()
        self.assertEqual("OBSERVED:draft", self.p.observe_draft(draft))
        calls = []
        real = pws.draft_state

        def counting(path):
            calls.append(path)
            return real(path)
        pws.draft_state = counting
        try:
            # Control: with no plan externalized the observation is looked up.
            state, reasons, _rec = pws.record_verdict(str(self.tmp), "1_2")
            self.assertEqual(("stale", ["plan_appeared"]), (state, reasons))
            self.assertIn(draft, calls)
            calls.clear()
            self.p.write_plan()
            state, reasons, _rec = pws.record_verdict(str(self.tmp), "1_2")
            self.assertEqual(("stale", ["plan_appeared"]), (state, reasons))
            self.assertEqual([], calls)
        finally:
            pws.draft_state = real

    def test_unreadable_other_draft_on_a_draft_record(self):
        self.p.save(self.p.basis())
        draft_a = self.p.write_draft("a.md")
        basis_a = self.p.basis("1_2", "--plan-draft", draft_a)
        none_basis = self.p.basis()
        draft_b = self.p.write_draft("b.md", text="# Plan\n\n1. Another plan.\n")
        self.assertEqual("OBSERVED:draft", self.p.observe_draft(draft_b))
        self.assertTrue(self.p.save(basis_a).startswith("SAVED:"))   # carries B
        self.assertEqual(draft_b, self.p.record()["observations"]["draft"]["path"])
        self.assertState("stale", ["plan_changed"])
        Path(draft_b).write_bytes(b"\xff not utf-8\n")
        # The path difference still stands; B itself cannot be re-read.
        self.assertState("unknown", ["plan_changed", "read_error"])
        self.assertEqual("draft", self.p.field(self.p.inputs(), "KNOWN_PLAN_UNAVAILABLE"))
        before = self.p.record_file().read_bytes()
        result = self.p.save(none_basis)
        self.assertTrue(result.startswith("READ_ERROR:"), result)
        self.assertEqual(before, self.p.record_file().read_bytes())
        # With the plan externalized the file is authoritative again.
        self.p.write_plan()
        self.assertEqual("stale", self.p.state()[0])
        self.assertNotIn("read_error", self.p.state()[1])
        self.assertTrue(self.p.save(self.p.basis()).startswith("SAVED:"))
        self.assertState("fresh", [])

    @NOT_ROOT
    def test_record_dir_unreadable_is_not_absent(self):
        self.p.save(self.p.basis())
        before, token = self.p.record_file().read_bytes(), self.p.token()
        with self.locked(self.p.record_file().parent):
            self.assertState("unknown", ["read_error"])
            self.assertEqual("unknown", pws.read_entry(self.tmp, "1_2").state)
            self.assertTrue(self.p.inputs().startswith("READ_ERROR:"))
            any_basis = pws.encode_basis("1_2", CREATED, "0" * 64, {"kind": "none"})
            self.assertTrue(self.p.save(any_basis, text="Goal: x.\n").startswith("READ_ERROR:"))
            self.assertTrue(self.p.observe(token, "--plan-capture",
                                           stdin=CAP_C1).startswith("READ_ERROR:"))
        self.assertEqual(before, self.p.record_file().read_bytes())
        self.assertState("fresh", [])

    def test_fifos_fail_fast(self):
        import time
        locks = self.tmp / ".aitask-plainwords" / ".locks"
        locks.mkdir(parents=True)
        os.mkfifo(locks / "1_2.lock")
        start = time.monotonic()
        proc = subprocess.run([sys.executable, str(STORE_PY), "prune", "1_2"], cwd=self.tmp,
                              capture_output=True, timeout=10)
        self.assertEqual(4, proc.returncode, proc.stdout)
        self.assertLess(time.monotonic() - start, 3.0)
        os.unlink(locks / "1_2.lock")
        rdir = self.tmp / ".aitask-plainwords" / "1_2"
        rdir.mkdir()
        os.mkfifo(rdir / "record.json")
        proc = subprocess.run([sys.executable, str(STORE_PY), "show", "1_2"], cwd=self.tmp,
                              capture_output=True, timeout=10)
        self.assertIn(b"REASON:record_unreadable", proc.stdout)

    def test_inputs_reads_a_known_draft_only_as_the_fallback(self):
        import contextlib
        import io
        from unittest import mock
        draft = self.p.write_draft()
        self.p.save(self.p.basis("1_2", "--plan-draft", draft))
        reads = []
        real = pws.read_draft

        def counting(path):
            reads.append(path)
            return real(path)

        def inputs(**kw):
            reads.clear()
            cwd = os.getcwd()
            os.chdir(self.tmp)
            try:
                with mock.patch.object(pws, "read_draft", counting), \
                        contextlib.redirect_stdout(io.StringIO()) as buf:
                    pws.cmd_inputs(str(self.tmp), "1_2", **kw)
            finally:
                os.chdir(cwd)
            return buf.getvalue()

        self.assertIn("PLAN_KNOWN:yes", inputs())
        self.assertEqual([draft], reads)                  # the fallback reads it once
        self.assertIn("PLAN_KNOWN:no", inputs(draft=draft))
        self.assertEqual([draft], reads)                  # explicit: read once, not twice
        self.p.write_plan()
        self.assertIn("PLAN_SOURCE:file", inputs())
        self.assertEqual([], reads)                       # the file wins: not read

    def test_show_without_a_record_reads_no_task_files(self):
        from unittest import mock
        import contextlib
        import io
        with mock.patch.object(pws, "Live", side_effect=AssertionError("read")), \
                contextlib.redirect_stdout(io.StringIO()) as buf:
            pws.cmd_show(str(self.tmp), "1_2")
        self.assertIn("STATE:absent", buf.getvalue())

    def test_read_entry_without_a_record_reads_no_task_files(self):
        from unittest import mock
        with mock.patch.object(pws, "Live", side_effect=AssertionError("read")):
            self.assertEqual("absent", pws.read_entry(self.tmp, "1_2").state)


class TestDigestCouplingPin(StoreTestCase):
    """One saved record; each edit applied to a fresh copy of the inputs."""

    def edits(self):
        task = self.p.task_path("1_2")
        plan = self.p.plan_path("1_2")

        def sub(path, old, new):
            def apply():
                text = path.read_text()
                assert old in text, (path, old)
                path.write_text(text.replace(old, new, 1))
            return apply

        def append(path, extra):
            return lambda: path.write_text(path.read_text() + extra)

        fresh = {
            "status flip": sub(task, "status: Ready", "status: Implementing"),
            "assigned_to write": sub(task, "status: Ready\n", "status: Ready\nassigned_to: a@b.c\n"),
            "inbox note": append(task, "\n## Inbox\n\n> id=n1 from=t9\n> | hello\n"),
            "gate runs block": append(task, "\n## Gate Runs\n\n> **gate:x** run=1 status=pass\n"),
            "plan-verified entry": sub(plan, "Base branch: main\n",
                                       "Base branch: main\nplan_verified:\n  - a @ 2026-01-01 10:00\n"),
            "ticked plan checkbox": sub(plan, "- [ ] step one", "- [x] step one"),
            "ticked task checkbox": sub(task, "- [ ] measure", "- [X] measure"),
        }
        stale = {
            "one-word description edit": ("task_changed", sub(task, "faster", "quicker")),
            "plan step text edit": ("plan_changed", sub(plan, "Cache the layout", "Cache the fonts")),
            "post-review changes": ("plan_changed",
                                    append(plan, "\n## Post-Review Changes\n\n- use a lock\n")),
            "final implementation notes": ("plan_changed",
                                           append(plan, "\n## Final Implementation Notes\n\n- done\n")),
        }
        return fresh, stale

    def reset(self):
        self.p.write_task()
        self.p.write_plan()

    def test_table(self):
        self.reset()
        self.p.save(self.p.basis())
        saved = self.p.record_file().read_bytes()
        fresh, stale = self.edits()
        for name, apply in fresh.items():
            with self.subTest(stays_fresh=name):
                self.reset()
                apply()
                self.assertState("fresh", [])
        for name, (reason, apply) in stale.items():
            with self.subTest(goes_stale=name):
                self.reset()
                apply()
                self.assertState("stale", [reason])
        self.assertEqual(saved, self.p.record_file().read_bytes())

    def test_relations_normalize_plan_unchanged(self):
        """The store's normalizer is its own: relations keeps its semantics
        (final sections dropped, checkboxes kept) on the same fixtures."""
        rel = relations_schema.normalize_plan
        ticked = PLAN.replace("- [ ] step one", "- [x] step one")
        notes = PLAN + "\n## Final Implementation Notes\n\n- done\n"
        self.assertNotEqual(rel(PLAN), rel(ticked))
        self.assertEqual(pws.normalize_plan(PLAN), pws.normalize_plan(ticked))
        self.assertEqual(rel(PLAN), rel(notes))
        self.assertNotEqual(pws.normalize_plan(PLAN), pws.normalize_plan(notes))
        self.assertIsNot(pws.normalize_plan, rel)


if __name__ == "__main__":
    unittest.main()
