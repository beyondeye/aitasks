#!/usr/bin/env python3
"""Unit tests for direction freshness (lib/sitrep_direction.py, t2335_2).

Pure tables: the snapshot grammar, one case per classified reason, every
combination of the verdict's evidence parts, the one-fetch trail read, and the
proposal grammar. The end-to-end runs (real refresh, real writer) are in
tests/test_sitrep_refresh.sh, Tests 17 to 22.

Run: python3 tests/test_sitrep_direction.py
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR / ".aitask-scripts" / "lib"))

import sitrep_direction as sd  # noqa: E402
import sitrep_todo as st  # noqa: E402

HASH_A = "a" * 12
HASH_B = "b" * 12


def _item(num, **kw):
    base = dict(rev=num, kind="task", state="open", group="next", checked_at="never",
                ref="", derived="script", outcome="", title=f"item {num}")
    base.update(kw)
    return st.Item(num, **base)


def _store(*items, directions=None, members=None):
    """A store whose items in `members` ({num: slug}) name that direction."""
    s = st.TodoStore()
    for it in items:
        s.items[it.num] = it
    for num, slug in (members or {}).items():
        s.contexts[num] = st.ContextEntry(background="b", origin=[("date", "2026-11-01")],
                                          direction=slug)
    s.directions = directions or {}
    return s


class Facts:
    def __init__(self, found, status="", receiver=""):
        self.found, self.status, self.receiver = found, status, receiver


class FakeChecker:
    """Task lookups from a table; `projects.resolve` from a dict."""

    def __init__(self, tasks=None, projects=None):
        self.root = "/root"
        self.tasks = tasks or {}
        self.projects = self
        self._projects = projects or {}
        self.lookups = []

    def resolve(self, name):
        return self._projects.get(name, "")

    def index(self, root):
        checker = self

        class Index:
            def lookup(self, tid):
                checker.lookups.append((root, tid))
                return checker.tasks.get((root, tid), Facts("missing"))
        return Index()


class Blob(tuple):
    def __new__(cls, raw):
        self = super().__new__(cls, ({"waves": []}, "", []))
        self.blob_raw = raw
        self.blob_hash = "sha256:" + hashlib.sha256(raw).hexdigest()
        return self


class ReaderCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ait_dir_test_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def reader(self, checker=None, blobs=None, drift=None):
        self.loads, self.drift_calls = [], []
        blobs = blobs or {}

        def load(handle):
            self.loads.append(handle)
            got = blobs.get(handle)
            if callable(got):
                got = got()
            return got if got is not None else (None, "artifact unresolved", [])

        def facts(root, path):
            self.drift_calls.append(path)
            with open(path, "rb") as fh:
                data = fh.read()
            return (drift or (lambda d: ("current", "")))(data)

        return sd.Reader(checker or FakeChecker(), load, facts, self.tmp)


class TaskValues(ReaderCase):
    def test_each_lookup_result_has_one_value(self):
        c = FakeChecker(tasks={
            ("/root", "1"): Facts("active", "Implementing"),
            ("/root", "2"): Facts("active", "Done"),
            ("/root", "3"): Facts("archived", "Done"),
            ("/root", "4"): Facts("fold_scan", "Folded", receiver="9"),
            ("/root", "5"): Facts("error"),
            ("/other", "7_2"): Facts("active", "Ready"),
        }, projects={"other": "/other"})
        r = self.reader(c)
        self.assertEqual(r.task_value("t1"), "Implementing")
        self.assertEqual(r.task_value("t2"), "Done")
        self.assertEqual(r.task_value("t3"), "archived:Done")
        self.assertEqual(r.task_value("t4"), "folded:t9")
        self.assertEqual(r.task_value("t5"), "unreadable")
        self.assertEqual(r.task_value("t6"), "missing")
        self.assertEqual(r.task_value("other#7_2"), "Ready")
        self.assertEqual(r.task_value("nowhere#7"), "unreadable",
                         "an unresolved project is not a missing task")

    def test_next_values(self):
        c = FakeChecker(tasks={("/root", "1"): Facts("active", "Ready"),
                               ("/root", "2"): Facts("archived", "Done"),
                               ("/root", "3"): Facts("error")})
        r = self.reader(c)
        s = _store(_item(1), _item(2, state="done"), _item(3, state="unknown"))
        self.assertEqual(r.next_value(s, "c1"), "valid")
        self.assertEqual(r.next_value(s, "c3"), "valid")
        self.assertEqual(r.next_value(s, "c2"), "closed")
        self.assertEqual(r.next_value(s, "c9"), "missing")
        self.assertEqual(r.next_value(s, "t1"), "valid")
        self.assertEqual(r.next_value(s, "t2"), "closed")
        self.assertEqual(r.next_value(s, "t3"), "unreadable")
        self.assertEqual(r.next_value(s, "t4"), "missing")


class TrailValues(ReaderCase):
    def test_hash_and_verdict_come_from_one_fetch(self):
        """The handle answers version A, then version B. The value must pair
        A's hash with A's verdict, from exactly one load, and the drift helper
        must be given the fetched bytes as a FILE, never the handle."""
        versions = [Blob(b'{"v": "A"}'), Blob(b'{"v": "B"}')]

        def repointing():
            return versions.pop(0) if len(versions) > 1 else versions[0]

        def drift(data):
            return ("stale", "plan_changed") if b'"A"' in data else ("current", "")

        r = self.reader(blobs={"art:trail-x": repointing}, drift=drift)
        value, code = r.trail_value("art:trail-x")
        hash_a = hashlib.sha256(b'{"v": "A"}').hexdigest()[:12]
        self.assertEqual((value, code), (f"{hash_a}:stale", "plan_changed"))
        self.assertEqual(self.loads, ["art:trail-x"], "one load per handle")
        self.assertEqual(len(self.drift_calls), 1)
        self.assertTrue(os.path.isfile(self.drift_calls[0]))
        self.assertNotIn("art:", self.drift_calls[0])
        # A second direction sharing the trail reads the cached result.
        self.assertEqual(r.trail_value("art:trail-x")[0], f"{hash_a}:stale")
        self.assertEqual(self.loads, ["art:trail-x"])

    def test_unreadable_blob_or_drift(self):
        plain_stub = ({"waves": []}, "", [])     # a 3-tuple: no bytes, no hash
        r = self.reader(blobs={"art:trail-ok": Blob(b"{}"), "art:trail-stub": plain_stub},
                        drift=lambda d: ("", ""))
        self.assertEqual(r.trail_value("art:trail-missing"), ("unreadable", ""))
        self.assertEqual(r.trail_value("art:trail-stub"), ("unreadable", ""))
        self.assertEqual(r.trail_value("art:trail-ok"), ("unreadable", ""),
                         "a drift helper that gave no verdict")

    def test_a_blob_whose_bytes_do_not_hash_to_its_name_is_unreadable(self):
        blob = Blob(b"{}")
        blob.blob_hash = "sha256:" + "0" * 64
        r = self.reader(blobs={"art:trail-x": blob})
        self.assertEqual(r.trail_value("art:trail-x"), ("unreadable", ""))


class Snapshots(ReaderCase):
    def test_snapshot_round_trips_through_the_store_parser(self):
        c = FakeChecker(tasks={("/root", "10"): Facts("active", "Implementing"),
                               ("/root", "2"): Facts("active", "Ready")})
        s = _store(_item(1, ref="t10"), _item(2, ref="t2", kind="question"),
                   _item(3, ref="push:main@1a2b3c4d5e6f", kind="action"),
                   _item(4, ref="t10", state="done"), _item(12, ref="", state="unknown"),
                   directions={"alpha": st.Direction(rev=5, trails=["art:trail-x"], next="c1")},
                   members={1: "alpha", 2: "alpha", 3: "alpha", 4: "alpha", 12: "alpha"})
        snap = sd.snapshot_for(s, "alpha", self.reader(c, blobs={"art:trail-x": Blob(b"{}")}))
        h = hashlib.sha256(b"{}").hexdigest()[:12]
        self.assertEqual(snap.text, "".join(line + "\n" for line in [
            "sitrep direction baseline v1", "direction: alpha",
            "member: c1|open|t10", "member: c2|open|t2",
            "member: c3|open|push:main@1a2b3c4d5e6f", "member: c12|unknown|",
            "task: t10|Implementing", "task: t2|Ready",
            f"trail: art:trail-x|{h}:current", "next: c1|valid"]))
        b = st.parse_baseline(snap.text)
        self.assertEqual([m[0] for m in b.members], [1, 2, 3, 12], "pending members only")
        self.assertEqual(snap.all_members, frozenset({1, 2, 3, 4, 12}))
        self.assertEqual(snap.digest, hashlib.sha256(snap.text.encode()).hexdigest()[:16])
        self.assertEqual(snap.unreadable, [])

    def test_proposed_set_overrides_the_stored_one(self):
        s = _store(_item(1), _item(2), _item(3, state="done"),
                   directions={"alpha": st.Direction(rev=5, next="c1")}, members={1: "alpha"})
        r = self.reader()
        stored = sd.snapshot_for(s, "alpha", r)
        self.assertEqual([m[0] for m in stored.members], [1])
        proposed = sd.snapshot_for(s, "alpha", r, members=[2, 3], trails=[], nxt="")
        self.assertEqual([m[0] for m in proposed.members], [2])
        self.assertEqual(proposed.all_members, frozenset({2, 3}))
        self.assertIsNone(proposed.next)
        with self.assertRaises(st.RequestError):
            sd.snapshot_for(s, "alpha", r, members=[99])

    def test_unreadable_inputs_are_values_not_gaps(self):
        c = FakeChecker(tasks={("/root", "1"): Facts("error"), ("/root", "2"): Facts("error")})
        s = _store(_item(1, ref="t1"),
                   directions={"alpha": st.Direction(rev=5, trails=["art:trail-x"], next="t2")},
                   members={1: "alpha"})
        snap = sd.snapshot_for(s, "alpha", self.reader(c))
        self.assertIn("task: t1|unreadable\n", snap.text)
        self.assertIn("trail: art:trail-x|unreadable\n", snap.text)
        self.assertIn("next: t2|unreadable\n", snap.text)
        self.assertEqual(snap.unreadable,
                         [("task", "t1"), ("trail", "art:trail-x"), ("next", "t2")])
        st.parse_baseline(snap.text)

    def test_an_oversized_snapshot_is_sealed_without_parsing(self):
        members = [(n, "open", f"t{n}") for n in range(1, 16000)]
        snap = sd.build_snapshot("big", members, [(f"t{n}", "Ready") for n in range(1, 16000)], [])
        self.assertTrue(snap.too_large)
        self.assertGreater(snap.size, st.MAX_BASELINE_BYTES)


def _snap(members=(), tasks=(), trails=(), nxt=None, codes=None, all_members=None):
    members = list(members)
    return sd.build_snapshot("alpha", members, list(tasks), list(trails), nxt, codes,
                             all_members if all_members is not None
                             else [m[0] for m in members])


class Classify(unittest.TestCase):
    def pairs(self, before, after):
        return sd.classify(st.parse_baseline(before.text), after)

    def test_member_reasons(self):
        before = _snap([(1, "open", ""), (2, "open", ""), (3, "open", "")])
        after = _snap([(1, "open", ""), (4, "open", "")], all_members=[1, 2, 4])
        self.assertEqual(self.pairs(before, after),
                         [("member_added", "c4"), ("member_closed", "c2"),
                          ("member_removed", "c3")])

    def test_task_reasons(self):
        m = [(n, "open", f"t{n}") for n in (1, 2, 3, 4, 5)]
        before = _snap(m, [("t1", "Implementing"), ("t2", "Ready"), ("t3", "Ready"),
                           ("t4", "Ready"), ("t5", "unreadable")])
        after = _snap(m, [("t1", "Done"), ("t2", "archived:Done"), ("t3", "missing"),
                          ("t4", "Implementing"), ("t5", "Done")])
        self.assertEqual(self.pairs(before, after),
                         [("task_completed", "t1"), ("task_completed", "t5"),
                          ("task_archived", "t2"), ("task_deleted", "t3")])

    def test_ready_to_implementing_is_not_classified(self):
        m = [(1, "open", "t1")]
        self.assertEqual(self.pairs(_snap(m, [("t1", "Ready")]),
                                    _snap(m, [("t1", "Implementing")])), [])

    def test_a_member_state_or_ref_change_is_not_classified(self):
        self.assertEqual(self.pairs(_snap([(1, "open", "t1")], [("t1", "Ready")]),
                                    _snap([(1, "unknown", "t1")], [("t1", "Ready")])), [])

    def test_trail_reasons(self):
        t = "art:trail-x"
        self.assertEqual(self.pairs(_snap(trails=[(t, f"{HASH_A}:current")]),
                                    _snap(trails=[(t, f"{HASH_A}:stale")],
                                          codes={t: "plan_changed"})),
                         [("trail_stale", f"{t}=plan_changed")])
        self.assertEqual(self.pairs(_snap(trails=[(t, f"{HASH_A}:current")]),
                                    _snap(trails=[(t, f"{HASH_B}:current")])),
                         [("trail_new_version", t)])
        self.assertEqual(self.pairs(_snap(trails=[(t, f"{HASH_A}:current")]),
                                    _snap(trails=[(t, f"{HASH_B}:stale")])),
                         [("trail_stale", t), ("trail_new_version", t)])
        self.assertEqual(self.pairs(_snap(trails=[(t, f"{HASH_A}:stale")]),
                                    _snap(trails=[(t, f"{HASH_A}:current")])), [],
                         "a trail that became current again has no code of its own")

    def test_trail_stale_key_falls_back_to_the_handle(self):
        long_handle = "art:trail-" + "x" * 122          # 132 characters
        self.assertEqual(sd._trail_key(long_handle, "plan_changed"), long_handle)
        self.assertEqual(sd._trail_key("art:trail-x", "Not A Code"), "art:trail-x")
        got = self.pairs(_snap(trails=[(long_handle, f"{HASH_A}:current")]),
                         _snap(trails=[(long_handle, f"{HASH_A}:stale")],
                               codes={long_handle: "plan_changed"}))
        self.assertEqual(got, [("trail_stale", long_handle)])
        self.assertEqual(sd.reasons(got), [("trail_stale", 1, [long_handle])])

    def test_next_invalid(self):
        self.assertEqual(self.pairs(_snap(nxt=("t5", "valid")), _snap(nxt=("t5", "closed"))),
                         [("next_invalid", "t5")])
        self.assertEqual(self.pairs(_snap(nxt=("c5", "valid")), _snap(nxt=("c5", "missing"))),
                         [("next_invalid", "c5")])
        self.assertEqual(self.pairs(_snap(nxt=("t5", "closed")), _snap(nxt=("t5", "valid"))), [])
        self.assertEqual(self.pairs(_snap(nxt=("t5", "valid")), _snap(nxt=("t6", "closed"))), [],
                         "a changed next KEY is not next_invalid")

    def test_many_causes_of_one_code_are_one_reason(self):
        before = _snap([(n, "open", "") for n in range(1, 24)], nxt=("t5", "valid"))
        after = _snap([(21, "open", ""), (22, "open", ""), (23, "open", ""), (30, "open", "")],
                      nxt=("t5", "closed"), all_members=list(range(1, 24)) + [30])
        got = sd.reasons(self.pairs(before, after))
        self.assertEqual(got, [("member_added", 1, ["c30"]),
                               ("member_closed", 20, ["c1", "c2", "c3"]),
                               ("next_invalid", 1, ["t5"])])
        self.assertEqual(sd.render_drift(got),
                         "member_added:1:c30, member_closed:20:c1+c2+c3, next_invalid:1:t5")


class Verdicts(unittest.TestCase):
    """Every combination of the evidence parts N (never), U (unread), C."""

    def setUp(self):
        self.base = _snap([(1, "open", "t1"), (2, "open", "")], [("t1", "Ready")],
                          [("art:trail-x", f"{HASH_A}:current")], ("t1", "valid"))
        self.record = st.Direction(rev=5, summary="s", digest=self.base.digest)

    def load(self, status="ok", baseline=None):
        b = baseline or self.base
        return lambda store_dir, digest, slug: (
            status, st.parse_baseline(b.text) if status == "ok" else None)

    def run_verdict(self, snap, record=None, status="ok"):
        ev = sd.evidence(record if record is not None else self.record, "/store", "alpha",
                         snap, load=self.load(status))
        fresh, drift = sd.verdict(ev)
        return fresh, sd.render_drift(drift)

    def test_equal_digests_are_current(self):
        self.assertEqual(self.run_verdict(self.base), ("current", ""))

    def test_no_digest_is_never_summarized(self):
        self.assertEqual(self.run_verdict(self.base, st.Direction(rev=5)),
                         ("stale", "never_summarized:1"))
        ev = sd.evidence(None, "/store", "alpha", self.base, load=self.load())
        self.assertEqual(sd.verdict(ev)[0], "stale", "a direction with no block at all")

    def test_classified_difference_is_stale(self):
        changed = _snap([(1, "open", "t1")], [("t1", "Done")],
                        [("art:trail-x", f"{HASH_A}:current")], ("t1", "closed"),
                        all_members=[1, 2])
        self.assertEqual(self.run_verdict(changed),
                         ("stale", "member_closed:1:c2, task_completed:1:t1, next_invalid:1:t1"))

    def test_unclassified_difference_is_inputs_changed(self):
        changed = _snap([(1, "open", "t1"), (2, "open", "")], [("t1", "Implementing")],
                        [("art:trail-x", f"{HASH_A}:current")], ("t1", "valid"))
        self.assertEqual(self.run_verdict(changed), ("stale", "inputs_changed:1"))

    def test_unreadable_trail_with_equal_digests_is_never_current(self):
        """NEGATIVE CONTROL: the baseline itself was saved over an unreadable
        trail, so the digests are EQUAL. The verdict must still be unknown."""
        unread = _snap([(1, "open", "t1")], [("t1", "Ready")],
                       [("art:trail-x", "unreadable")])
        record = st.Direction(rev=5, summary="s", digest=unread.digest)
        ev = sd.evidence(record, "/store", "alpha", unread, load=self.load(baseline=unread))
        self.assertTrue(ev.same, "the digests really are equal")
        fresh, drift = sd.verdict(ev)
        self.assertEqual((fresh, sd.render_drift(drift)),
                         ("unknown", "trail_unreadable:1:art:trail-x"))

    def test_unreadable_task_and_next(self):
        unread = _snap([(1, "open", "t1"), (2, "open", "")], [("t1", "unreadable")],
                       [("art:trail-x", f"{HASH_A}:current")], ("t1", "unreadable"))
        self.assertEqual(self.run_verdict(unread), ("unknown", "task_unreadable:1:t1"),
                         "the same key read twice is one cause")

    def test_a_partial_read_keeps_the_reasons_it_established(self):
        partial = _snap([(1, "open", "t1"), (3, "open", "")], [("t1", "Done")],
                        [("art:trail-x", "unreadable")], ("t1", "closed"),
                        all_members=[1, 2, 3])
        self.assertEqual(self.run_verdict(partial),
                         ("unknown", "trail_unreadable:1:art:trail-x, member_added:1:c3, "
                                     "member_closed:1:c2, task_completed:1:t1, "
                                     "next_invalid:1:t1"))

    def test_every_unusable_baseline_status_is_unknown(self):
        for status in ("missing", "not_regular", "unreadable", "hash_mismatch",
                       "bad_grammar", "wrong_direction"):
            self.assertEqual(self.run_verdict(self.base, status=status),
                             ("unknown", "baseline_unreadable:1"), status)

    def test_overlap_no_digest_and_unreadable_trail(self):
        unread = _snap([(1, "open", "")], trails=[("art:trail-x", "unreadable")])
        self.assertEqual(self.run_verdict(unread, st.Direction(rev=5)),
                         ("unknown", "never_summarized:1, trail_unreadable:1:art:trail-x"))

    def test_overlap_damaged_baseline_and_unreadable_task(self):
        unread = _snap([(1, "open", "t1")], [("t1", "unreadable")])
        self.assertEqual(self.run_verdict(unread, status="hash_mismatch"),
                         ("unknown", "baseline_unreadable:1, task_unreadable:1:t1"))

    def oversized(self):
        members = [(n, "open", f"t{n}") for n in range(1, 16000)]
        return sd.build_snapshot("alpha", members,
                                 [(f"t{n}", "Ready") for n in range(1, 16000)], [])

    def test_oversized_snapshot_is_unknown(self):
        self.assertEqual(self.run_verdict(self.oversized()),
                         ("unknown", "baseline_too_large:1, member_added:15997:c3+c4+c5"))

    def test_overlap_oversized_and_no_digest(self):
        self.assertEqual(self.run_verdict(self.oversized(), st.Direction(rev=5)),
                         ("unknown", "never_summarized:1, baseline_too_large:1"))

    def test_incomplete_check(self):
        fresh, drift = sd.incomplete()
        self.assertEqual((fresh, sd.render_drift(drift)), ("unknown", "check_incomplete:1"))

    def test_every_reason_is_in_the_vocabulary_and_passes_the_store_grammar(self):
        for code in sd.VOCABULARY:
            st.parse_drift(sd.render_drift(sd.reasons([(code, "")])))
        self.assertEqual(len(set(sd.VOCABULARY)), len(sd.VOCABULARY))
        self.assertLessEqual(len(sd.VOCABULARY), st.MAX_DRIFT_CODES)
        for code in sd.UNKNOWN_CODES:
            self.assertIn(code, sd.VOCABULARY)

    def test_differences_for_the_recheck(self):
        changed = _snap([(1, "open", "t1"), (2, "open", "")], [("t1", "Done")],
                        [("art:trail-x", f"{HASH_A}:current")], ("t1", "valid"))
        self.assertEqual(sd.render_drift(sd.differences("/s", "alpha", self.base.digest, changed,
                                                        load=self.load())),
                         "task_completed:1:t1")
        self.assertEqual(sd.render_drift(sd.differences("/s", "alpha", self.base.digest, changed,
                                                        load=self.load("missing"))),
                         "baseline_unreadable:1")

    def test_an_equal_digest_does_not_authorize_a_save_over_an_unusable_baseline(self):
        """The recheck's guard: the inputs did not move (equal digest), but the
        retained baseline no longer loads. `direction-set` would refuse it
        AFTER the assignments, so the recheck must refuse it before."""
        self.assertEqual(sd.differences("/s", "alpha", self.base.digest, self.base,
                                        load=self.load()), [], "control: ok and equal")
        for status in ("missing", "not_regular", "unreadable", "hash_mismatch",
                       "bad_grammar", "wrong_direction"):
            got = sd.differences("/s", "alpha", self.base.digest, self.base,
                                 load=self.load(status))
            self.assertEqual(sd.render_drift(got), "baseline_unreadable:1", status)


class Proposals(unittest.TestCase):
    def test_fields(self):
        got = sd.parse_proposal("alpha|c1, c2|art:trail-x|t5\nbeta|=|-|=\n\n", False)
        self.assertEqual((got[0].slug, got[0].members, got[0].trails, got[0].next),
                         ("alpha", [1, 2], ["art:trail-x"], "t5"))
        self.assertEqual((got[1].members, got[1].trails, got[1].next), (None, [], None))
        with_digest = sd.parse_proposal("alpha|-|-|-|0123456789abcdef", True)[0]
        self.assertEqual((with_digest.members, with_digest.next, with_digest.digest),
                         ([], "", "0123456789abcdef"))

    def test_refusals(self):
        bad = [("", False), ("alpha|c1|-", False), ("alpha|c1|-|-|0123456789abcdef", False),
               ("alpha|c1|-|-", True), ("alpha|c1|-|-|xyz", True),
               ("Alpha|c1|-|-", False), ("alpha|c1,c1|-|-", False), ("alpha|x1|-|-", False),
               ("alpha|-|trail-x|-", False), ("alpha|-|art:trail-x,art:trail-x|-", False),
               ("alpha|-|-|nonsense ref", False), ("alpha|-|-|-\nalpha|-|-|-", False)]
        for text, with_digest in bad:
            with self.assertRaises(st.RequestError, msg=text):
                sd.parse_proposal(text, with_digest)


if __name__ == "__main__":
    unittest.main(verbosity=2)
