#!/usr/bin/env python3
"""Tests for lib/frozen_processing.py: a frozen agent's processing statuses.

Real records, receipts and stores: the session store and the harvest run
through their CLIs, the focused review through its own entry point (fixtures
from tests/test_sitrep_focus.py), on a scratch registry and git repository.

Run: python3 tests/test_frozen_processing.py
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO / ".aitask-scripts" / "lib"))

import test_sitrep_focus as base  # noqa: E402  (a module, so its cases are not re-run)

import agent_sessions  # noqa: E402
import frozen_processing as fp  # noqa: E402
import sitrep_harvest as sh  # noqa: E402
from sitrep_corpus import REVIEW_TITLE_PREFIX  # noqa: E402
import sitrep_todo as st  # noqa: E402

#: An operation's lease: the registry accepts all three fields or none.
LEASE = {"op_nonce": "abcd1234", "op_owner_pid": os.getpid(),
         "op_started_at": "2026-11-02T00:00:00Z"}
NO_LEASE = {"op_nonce": "", "op_owner_pid": 0, "op_started_at": ""}
TEXT = b"alpha line\nbeta line\ngamma line\n"
STOPPED_A = (base.FIX / "pick_stopped_a.txt").read_bytes()
STOPPED_B = (base.FIX / "pick_stopped_b.txt").read_bytes()
TRUNCATED = (base.FIX / "truncated_banner.txt").read_bytes()


class Case(base.NotesCase):

    def st(self, rid: str, **kw) -> fp.AgentStatus:
        """A fresh status; the drop fact must equal the gate's own answer."""
        got = fp.status(rid, str(self.repo), str(self.store()), **kw)
        rec = self.record(rid)
        if rec is not None and got.drop.value != "unknown":
            self.assertEqual(got.drop.value == "eligible",
                             agent_sessions.capture_harvested(rec))
        return got

    def tracker(self, **kw) -> fp.FrozenProcessingTracker:
        return fp.FrozenProcessingTracker(**kw)

    def scan1(self, tracker, rid: str) -> fp.AgentStatus:
        return tracker.scan(str(self.repo))[rid]

    # --- store ---------------------------------------------------------------

    def wr(self, *args, text: "str | None" = None) -> str:
        p = subprocess.run([str(base.WR), *map(str, args)], input=text,
                           capture_output=True, text=True,
                           env=self.with_env(AITASK_SITREP_DIR=str(self.store())))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def add(self, kind: str, title: str = "an item", *, agent="", task="",
            related=(), sources=(), state="open", derived="agent") -> str:
        ctx = st.ContextEntry(
            background="Kept for a test.",
            origin=[(k, v) for k, v in (("agent", agent), ("task", task),
                                        ("date", "2026-11-02")) if v],
            sources=[("capture", p) for p in sources],
            related=[int(c[1:]) for c in related])
        out = self.wr("add", "--kind", kind, "--title", title, "--group", "now",
                      "--state", state, "--derived", derived, "--context-file", "-",
                      text="\n".join(ctx.body_lines()) + "\n")
        return re.search(r"ADDED:(c\d+)", out).group(1)

    def add_link(self, link: str, *, state="open") -> str:
        """An item the receipt can link, titled as the harvest titles it."""
        title = {"triage": f"{fp.TRIAGE_TITLE_PREFIX}t42",
                 "review": f"{REVIEW_TITLE_PREFIX} of t42"}[link]
        return self.add("question", title, derived="script", state=state)

    def set_state(self, cid: str, state: str) -> None:
        self.wr("set-state", cid, state)

    def dismiss(self, cid: str) -> None:
        self.wr("dismiss", cid)

    def store_items(self) -> st.TodoStore:
        return st.load_todo(str(self.store()))

    # --- receipt and review ----------------------------------------------------

    def certify(self, rid: str, *extra: str, order=None) -> None:
        lines = sh.receipt_base(self.cap(rid).read_bytes(), str(self.store()))
        if order:
            lines = [lines[i] for i in order]
        self.receipt_path(rid).write_text("\n".join([*lines, *extra]) + "\n")

    def complete(self, rid: str, items: str = "none") -> None:
        b = self.bind(rid)
        self.iread_all(rid, b)
        rc, out = self.ifocus("complete", rid, *b, "--items", items)
        self.assertEqual(rc, 0, out)

    def retain(self, rid: str, lines: str) -> str:
        rc, out = self.ifocus("retain", rid, *self.bind(rid), "--lines", lines)
        self.assertEqual(rc, 0, out)
        return out[-1].split("|")[1]

    def link(self, rid: str, kind: str = "triage") -> str:
        return re.search(rf"^{kind}=(c\d+)$", self.receipt_path(rid).read_text(),
                         re.M).group(1)

    def side(self, rid: str, suffix: str) -> Path:
        return Path(str(self.cap(rid)) + suffix)


class FieldTests(Case):

    def test_a_plain_agent_end_to_end(self):
        rid = self.make_record(TEXT)
        s = self.st(rid)
        self.assertEqual((s.capture.value, s.harvest.value, s.review.value, s.triage.value,
                          s.decisions.value, s.drop.value, s.finished.value, s.next.code),
                         ("present", "unharvested", "not_started", "none", "none",
                          "harvest_first", "no", "review_start"))
        self.assertEqual(s.finished.pending, ("review", "harvest"))
        self.assertEqual((s.record.task, s.record.window), ("t42", "agent-pick-1"))
        # Certified: eligible to drop, and visibly not finished.
        self.certify(rid)
        s = self.st(rid)
        self.assertEqual((s.harvest.value, s.drop.value, s.finished.value),
                         ("certified_unlinked", "eligible", "no"))
        self.certify(rid, "links=1")
        self.assertEqual(self.st(rid).harvest.value, "certified_linked")
        # Part of a review.
        b = self.bind(rid)
        self.ifocus("read", rid, *b, "--max-lines", "2")
        self.note_ok(rid, b, "none", "L2:0", ["L1-L1 something"])
        s = self.st(rid)
        self.assertEqual((s.review.value, s.review.covered, s.review.total, s.review.noted,
                          s.review.through, s.next.code),
                         ("partial", 2, 3, 1, "L2:0", "review_resume"))
        self.complete(rid)
        s = self.st(rid)
        self.assertEqual((s.review.value, s.finished.value, s.finished.reasons, s.next.code),
                         ("done", "yes", (), "drop_ready"))
        self.assertTrue(s.review.at)
        # The receipt goes away after the review.
        self.receipt_path(rid).unlink()
        s = self.st(rid)
        self.assertEqual((s.finished.value, s.next.code, s.drop.value),
                         ("no", "harvest", "harvest_first"))

    def test_refreeze_hides_the_old_marker(self):
        rid = self.make_record(TEXT)
        self.certify(rid, "links=1")
        self.complete(rid)
        before = self.st(rid)
        self.edit_record(rid, frozen_at="2031-01-01T00:00:00Z")
        s = self.st(rid)
        self.assertNotEqual(s.record.instance, before.record.instance)
        self.assertEqual((s.review.value, s.review.reason, s.finished.value, s.next.code),
                         ("stale", "instance", "no", "review_again"))

    def test_empty_capture_can_be_finished(self):
        rid = self.make_record(b"")
        s = self.st(rid)
        self.assertEqual((s.capture.value, s.harvest.value, s.review.value, s.drop.value,
                          s.drop.reason, s.finished.value, s.next.code),
                         ("empty", "not_needed", "not_started", "eligible",
                          "eligible_no_text", "no", "review_start"))
        self.ifocus("read", rid, *self.bind(rid))
        self.assertEqual(self.st(rid).review.value, "not_started")
        self.complete(rid)
        s = self.st(rid)
        self.assertEqual((s.review.value, s.finished.value), ("done", "yes"))

    def test_missing_capture_is_never_finished(self):
        rid = self.make_record(TEXT)
        self.certify(rid, "links=1")
        self.complete(rid)
        self.assertEqual(self.st(rid).finished.value, "yes")
        self.cap(rid).unlink()
        s = self.st(rid)
        self.assertEqual((s.capture.value, s.drop.value, s.review.value, s.review.reason,
                          s.finished.value, s.finished.reasons, s.next.code),
                         ("missing", "eligible", "unavailable", "capture_missing",
                          "unknown", ("capture_missing",), "none"))
        self.assertIn("the saved output is gone", s.next.reason)

    def test_unsettled_records_wait(self):
        rid = self.make_record(TEXT)
        for fields in (LEASE, {"state": "restoring", **LEASE}, {"state": "freezing"}):
            with self.subTest(fields):
                self.edit_record(rid, **{"state": "frozen", **NO_LEASE, **fields})
                s = self.scan1(self.tracker(), rid)
                self.assertEqual((s.next.code, s.finished.value, s.drop.reason),
                                 ("wait", "unknown", "in_flight"))
                self.assertEqual(s.record.window, "agent-pick-1")


class PublishTests(Case):
    """May a dialog still show a status when it is delivered?"""

    def test_the_table(self):
        rid = self.make_record(TEXT)
        rec = self.record(rid)

        def now(**kw):
            return dataclasses.replace(rec, **kw)
        good = self.st(rid)
        other = dataclasses.replace(
            good, record=dataclasses.replace(good.record, instance="0" * 16))
        gone = fp.unknown_status(fp.RecordInfo(rid), "record_gone")
        gone_late = fp.unknown_status(good.record, "record_gone")
        again = now(frozen_at="2030-01-01T00:00:00Z")
        for name, status, current, want in (
                ("unchanged", good, now(), ""),
                ("gone", good, None, "record_gone"),
                ("restored", good, now(state="live"), "record_gone"),
                ("frozen again", good, again, "instance_changed"),
                ("frozen again, leased", good,
                 dataclasses.replace(again, **LEASE), "instance_changed"),
                ("the status is of another freeze", other, now(), "instance_changed"),
                ("leased", good, now(**LEASE), "in_flight"),
                ("restoring", good, now(state="restoring", **LEASE), "in_flight"),
                ("said gone, still here", gone, now(), "changed_during_read"),
                ("said gone late, still here", gone_late, now(), "changed_during_read"),
                ("said gone and is", gone, None, "record_gone")):
            with self.subTest(name):
                self.assertEqual(want, fp.publish_reason(rec, status, current))


class TriageReadyTests(Case):

    def test_the_open_linked_items_triage_accepts_with_their_revs(self):
        rid = self.make_record(TEXT)
        both, closed = self.add_link("triage"), self.add_link("review")
        self.set_state(closed, "done")
        by_agent = self.add("question", f"{REVIEW_TITLE_PREFIX} of t42")
        self.certify(rid, "links=1", f"triage={both}", f"review={both}",
                     f"review={closed}", f"review={by_agent}")
        rev = lambda: self.store_items().items[int(both[1:])].rev  # noqa: E731
        t = self.tracker()
        first = rev()
        self.assertEqual(self.scan1(t, rid).triage_ready, ((both, first),))
        self.wr("update", both, "--title", f"{fp.TRIAGE_TITLE_PREFIX}t42 again")
        self.assertNotEqual(rev(), first)
        self.assertEqual(self.scan1(t, rid).triage_ready, ((both, rev()),),
                         "not the cached rev")
        self.set_state(both, "unknown")
        self.assertEqual(self.scan1(t, rid).triage_ready, ())
        self.assertEqual(fp.unknown_status(fp.RecordInfo(rid), "error").triage_ready, ())


class ListingTests(Case):

    def test_which_records_are_listed(self):
        a = self.make_record(TEXT)
        worktree = self.repo / "aiwork" / "t43_x"
        b = self.make_record(TEXT, root=worktree, window="agent-pick-43", task="43")
        self.make_record(TEXT, root=self.new_repo("other"), window="agent-pick-44", task="44")
        self.make_record(TEXT, window="agent-sitrep", task="")
        gone = self.make_record(TEXT, window="agent-pick-45", task="45")
        self.edit_record(gone, root=str(self.tmp / "nowhere"))
        live = self.make_record(TEXT, window="agent-pick-46", task="46")
        self.edit_record(live, state="live")
        calls = []
        real = sh.canonical_root
        with mock.patch.object(fp.sh, "canonical_root",
                               side_effect=lambda p: calls.append(p) or real(p)):
            got = {r.id for r in fp.list_records(str(self.repo))}
        self.assertEqual(got, {a, b})
        self.assertEqual(len(calls), len(set(calls)))
        self.assertEqual(fp.status_for(self.record(gone)).finished.reasons,
                         ("root_unresolved",))
        self.assertEqual(fp.status_for(self.record(b)).review.value, "not_started")

    def test_an_unreadable_registry_is_not_an_empty_list(self):
        rid = self.make_record(TEXT)
        t = self.tracker()
        self.assertEqual((set(t.scan(str(self.repo))), t.problem), ({rid}, ""))
        path = Path(self.env[agent_sessions.SESSIONS_ENV])
        saved = path.read_text()
        path.write_text("{ not json")
        self.assertEqual((t.scan(str(self.repo)), t.problem), ({}, "registry_unreadable"))
        self.assertEqual(self.st_raw(rid).finished.reasons, ("registry_unreadable",))
        path.write_text(saved)
        self.assertEqual((set(t.scan(str(self.repo))), t.problem), ({rid}, ""))

    def st_raw(self, rid):
        return fp.status(rid, str(self.repo), str(self.store()))

    def test_one_failure_stays_with_its_record(self):
        a = self.make_record(TEXT)
        b = self.make_record(TEXT, window="agent-pick-2", task="43")
        real = fp.sfo.snapshot

        def broken(rid, *args, **kw):
            if rid == a:
                raise RuntimeError("boom")
            return real(rid, *args, **kw)
        with mock.patch.object(fp.sfo, "snapshot", broken):
            got = self.tracker().scan(str(self.repo))
        self.assertEqual(got[a].finished.reasons, ("error:RuntimeError",))
        self.assertEqual(got[b].review.value, "not_started")

    def test_matches_uses_the_focus_rule(self):
        s = self.st(self.make_record(TEXT))
        for q in (s.record.id, "agent-pick-1", "42", "t42"):
            self.assertTrue(fp.matches(s, q), q)
        for q in ("", "4", "agent-pick", "t421"):
            self.assertFalse(fp.matches(s, q), q)


class UnknownTests(Case):

    def one(self, rid: str, reason: str, code: str) -> fp.AgentStatus:
        s = self.st(rid)
        self.assertEqual(s.finished.value, "unknown")
        self.assertIn(reason, s.finished.reasons)
        self.assertEqual(s.next.code, code)
        self.assertEqual(s.next.reason, fp.reason_text(reason, rid))
        derived = []
        t = self.tracker(seam=lambda p, r: derived.append(r) if p == "derived" else None)
        self.scan1(t, rid)
        self.scan1(t, rid)
        self.assertEqual(derived.count(rid), 2, "an unknown was cached")
        return s

    def test_whole_status_reasons(self):
        rid = self.make_record(TEXT)
        self.receipt_path(rid).write_text(
            sh.receipt_text(TEXT, "/elsewhere/.aitask-sitrep"))
        self.one(rid, "foreign_store", "refresh")
        self.receipt_path(rid).unlink()
        self.cap(rid).unlink()
        self.cap(rid).mkdir()
        self.one(rid, "capture_unreadable", "none")
        for rid_, root, want in ((rid, "/nonexistent", "foreign"),
                                 ("0" * 8, str(self.repo), "record_gone")):
            s = fp.status(rid_, root, str(self.store()))
            self.assertEqual(s.finished.reasons, (want,))

    def test_the_sitrep_agents_own_record(self):
        rid = self.make_record(TEXT, window="agent-sitrep", task="")
        self.assertEqual(self.st(rid).finished.reasons, ("sitrep_agent",))

    def test_receipt_unreadable(self):
        rid = self.make_record(TEXT)
        self.receipt_path(rid).write_bytes(b"\xff\xfe")
        s = self.one(rid, "receipt_unreadable", "refresh")
        self.assertEqual((s.harvest.value, s.drop.value), ("unknown", "unknown"))

    def test_review_files_unreadable(self):
        rid = self.make_record(TEXT)
        self.certify(rid, "links=1")
        self.side(rid, ".findings").mkdir()
        s = self.one(rid, "findings_unreadable", "none")
        self.assertEqual(s.review.value, "unknown")
        self.complete(rid)     # `complete` does not read the findings
        self.assertEqual(self.st(rid).finished.value, "yes")
        self.side(rid, ".reviewed").write_text("nonsense\n")
        self.one(rid, "marker_unreadable", "none")

    def test_items_gone(self):
        rid = self.make_record(TEXT)
        self.add("watch")
        self.certify(rid, "links=1", "triage=c7")
        s = self.one(rid, "item_missing:c7", "none")
        self.assertEqual(s.triage.value, "unknown")
        self.assertIn("c7", s.next.reason)
        self.certify(rid, "links=1")
        self.complete(rid, "c1")
        marker = self.side(rid, ".reviewed")
        marker.write_text(marker.read_text().replace("items=c1", "items=c8"))
        s = self.one(rid, "item_missing:c8", "none")
        self.assertEqual(s.decisions.value, "unknown")

    def test_store_unreadable(self):
        rid = self.make_record(TEXT)
        self.add("watch")
        (self.store() / "todo.md").write_text("garbage\n")
        self.one(rid, "store_unreadable", "none")

    def test_no_attribution(self):
        for i, window in enumerate(("has a space", "sitrep")):
            rid = self.make_record(TEXT, window=window, task=f"5{i}")
            self.edit_record(rid, task_id="")
            self.certify(rid, "links=1")
            self.complete(rid)
            s = self.one(rid, "attribution_missing", "none")
            self.assertEqual(s.finished.reasons, ("attribution_missing",))

    def test_every_reason_has_a_sentence_and_a_known_recovery(self):
        for code, text in fp.UNKNOWN_TEXT.items():
            self.assertTrue(text)
            self.assertNotIn("{", fp.reason_text(f"{code}:c1", "abcd1234"))
        self.assertLessEqual(set(fp.RECOVERY), set(fp.UNKNOWN_TEXT))
        self.assertLessEqual(set(fp.RECOVERY.values()), set(fp.NEXT_LABELS))
        self.assertEqual(fp.reason_text("never_heard_of_it"), fp.UNKNOWN_TEXT["error"])


class MissingTodoTests(Case):

    def reviewed(self) -> str:
        rid = self.make_record(TEXT)
        self.certify(rid, "links=1")
        self.complete(rid)
        return rid

    def test_a_store_never_initialized_has_no_items(self):
        rid = self.reviewed()
        self.assertFalse((self.store() / "todo.md").exists())
        s = self.st(rid)
        self.assertEqual((s.decisions.value, s.finished.value), ("none", "yes"))

    def test_an_established_store_without_todo_is_damage(self):
        rid = self.reviewed()
        q = self.add("question", agent="agent-pick-1", task="t42")
        self.assertEqual(self.st(rid).finished.reasons, (f"unconfirmed_item:{q}",))
        t = self.tracker()
        (self.store() / "todo.md").unlink()
        for _ in range(2):
            s = self.scan1(t, rid)
            self.assertEqual((s.decisions.reason, s.finished.value, s.next.code),
                             ("store_damaged", "unknown", "none"))
            self.assertIn("restore todo", s.next.reason)
        self.assertEqual(t.derives, 2)

    def test_damage_is_named_for_a_linked_agent_too(self):
        rid = self.make_record(base.BANNER)
        self.harvest_ok(rid)
        (self.store() / "todo.md").unlink()
        self.assertEqual(self.st(rid).triage.reason, "store_damaged")

    def test_a_cached_absence_does_not_hide_an_established_store(self):
        rid = self.reviewed()
        t = self.tracker()
        self.assertEqual(self.scan1(t, rid).finished.value, "yes")
        self.assertEqual(self.scan1(t, rid).finished.value, "yes")
        self.assertEqual(t.derives, 1, "the control must be a cache hit")
        self.store().mkdir(exist_ok=True)
        (self.store() / "store.init").write_text("")
        s = self.scan1(t, rid)
        self.assertEqual((s.finished.value, s.decisions.reason),
                         ("unknown", "store_damaged"))

    def test_established_during_the_derivation(self):
        rid = self.reviewed()

        def seam(point, _rid):
            if point == "derived":
                self.store().mkdir(exist_ok=True)
                (self.store() / "store.init").write_text("")
        self.assertEqual(self.st(rid, seam=seam).finished.reasons,
                         ("changed_during_read",))


class AttributionTests(Case):

    def test_two_records_with_matching_banners(self):
        """The harvest relates the second wrap-up question to the first. That
        is no evidence that it belongs to the first record's freeze."""
        for name, second in (("prose", STOPPED_B), ("same", STOPPED_A)):
            with self.subTest(name):
                repo = self.repo
                self.repo = self.new_repo(f"r-{name}")
                a = self.make_record(STOPPED_A, window=f"agent-{name}-1", task="77")
                b = self.make_record(second, window=f"agent-{name}-2", task="77")
                self.harvest_ok(a)
                self.harvest_ok(b)
                qa, qb = self.link(a), self.link(b)
                self.assertNotEqual(qa, qb)
                self.assertIn(int(qa[1:]), self.store_items().contexts[int(qb[1:])].related)
                self.complete(a)
                self.complete(b)
                self.assertEqual([(s.next.code, s.next.target) for s in map(self.st, (a, b))],
                                 [("triage", qa), ("triage", qb)])
                for mine, own, other in ((a, qa, qb), (b, qb, qa)):
                    self.set_state(qa, "open")
                    self.set_state(qb, "open")
                    self.dismiss(own)
                    s = self.st(mine)
                    self.assertEqual(s.triage.value, "answered")
                    self.assertEqual([c.cid for c in s.candidates], [other])
                    self.assertEqual(s.outstanding, ())
                    self.assertEqual((s.finished.value, s.finished.reasons),
                                     ("unknown", (f"unconfirmed_item:{other}",)))
                    self.assertEqual((s.next.code, s.next.target), ("none", ""))
                self.repo = repo

    def test_a_marker_cannot_claim_another_records_question(self):
        """`focus complete --items` takes any existing id."""
        a = self.make_record(STOPPED_A, window="agent-m-1", task="77")
        b = self.make_record(STOPPED_A, window="agent-m-2", task="77")
        self.harvest_ok(a)
        self.harvest_ok(b)
        qa, qb = self.link(a), self.link(b)
        self.complete(b, f"{qa},{qb}")
        self.dismiss(qb)
        for change in ((), ("--kind", "action")):
            with self.subTest(change):
                if change:
                    self.wr("update", qa, *change)
                s = self.st(b)
                self.assertEqual(s.review.items, (qa, qb))
                self.assertEqual(([i.cid for i in s.outstanding],
                                  [i.cid for i in s.candidates]), ([], [qa]))
                self.assertEqual((s.finished.reasons, s.next.code),
                                 ((f"unconfirmed_item:{qa}",), "none"))
        # The record whose receipt links it still owns it.
        self.assertIn(("triage", qa, "open"), self.st(a).links)

    def test_an_action_related_to_a_marker_only_question_stays_listed(self):
        """The other record's question cannot confirm it, but it still finds it."""
        a = self.make_record(STOPPED_A, window="agent-m-1", task="77")
        b = self.make_record(STOPPED_A, window="agent-m-2", task="77")
        self.harvest_ok(a)
        self.harvest_ok(b)
        qa, qb = self.link(a), self.link(b)
        self.complete(b, f"{qa},{qb}")
        self.dismiss(qa)
        self.dismiss(qb)
        self.assertEqual(self.st(b).finished.value, "yes")
        cid = self.add("action", agent="sitrep", related=[qa],
                       sources=[self.retain(b, "1-3")])
        # Retyping the question does not change who wrote it.
        for kind in ("question", "action", "watch", "task"):
            with self.subTest(kind):
                self.wr("update", qa, "--kind", kind)
                s = self.st(b)
                self.assertEqual(([i.cid for i in s.outstanding],
                                  [i.cid for i in s.candidates]), ([], [cid]))
                self.assertEqual(qa in [i.cid for i in s.tracked], kind in ("watch", "task"))
                self.assertEqual((s.finished.value, s.finished.reasons, s.next.code),
                                 ("unknown", (f"unconfirmed_item:{cid}",), "none"))

    def priority(self, *args, stdin="") -> list:
        p = subprocess.run([str(REPO / ".aitask-scripts" / "aitask_priority.sh"), *args],
                           cwd=self.repo, input=stdin, capture_output=True, text=True,
                           env=self.env)
        self.assertEqual((0, ""), (p.returncode, p.stderr), p.stdout)
        return p.stdout.splitlines()

    def test_priority_questions_never_keep_an_agent_unfinished(self):
        """A run with follow-ups, handled through its frozen agent alone: the harvest,
        the review and its linked triage question, and no `>t` for the run."""
        tids = ["154", "155", "156", "45_19"]
        for tid in tids:
            path = self.repo / "aitasks" / ("t45" if "_" in tid else "") / f"t{tid}_foo.md"
            path.parent.mkdir(exist_ok=True)
            path.write_text("---\npriority: medium\ndepends: []\nstatus: Ready\n"
                            f"created_at: 2026-01-01 10:00\n---\n\nBody of {tid}.\n")
        rid = self.make_record((base.FIX / "pick_complete_followups.txt").read_bytes(),
                               window="agent-pick-153", task="153")
        self.harvest_ok(rid)
        triage = self.link(rid)
        # Eligible as soon as harvested, with the triage question still open.
        self.assertEqual("open", self.store_items().items[int(triage[1:])].state)
        self.assertIn("unassessed=4|", self.priority("pending", "--summary")[0])
        self.assertFalse([i for i in self.store_items().items.values()
                          if i.ref.startswith("priority:")], "harvest creates no question")
        batch = self.priority("pending", "--batch", "10", "--run", "153")
        self.assertEqual([f"ASSESS:{t}|new|153|foo" for t in ("45_19", "154", "155", "156")],
                         batch[:-1])
        for tid in tids:
            token = next(ln.split("|")[1] for ln in self.priority("facts", tid)
                         if ln.startswith("ASSESSED:"))
            got = self.priority(
                "keep", tid, "--assessed", token, "--priority", "low", "--reasons",
                "edge_case", "--sure", "--depends-on", "facts",
                stdin="WHY: rare\nSCOPE: nothing\nUNCHECKED: none\nTEXT: none\n"
                      "DUPLICATE: none\n")
            self.assertEqual([f"KEPT:{tid}"], [ln.split("|")[0] for ln in got])
        questions = {i.ref: i.cid for i in self.store_items().items.values()
                     if i.ref.startswith("priority:")}
        self.assertEqual(4, len(questions))
        # A review that names them, and an agent that worked on an assessed task.
        self.complete(rid, ",".join(questions.values()))
        self.dismiss(triage)
        other = self.make_record(b"some output\n", window="agent-pick-154", task="154")
        self.harvest_ok(other)
        self.complete(other)
        for one, tracked in ((rid, set(questions.values())),
                             (other, {questions["priority:t154"]})):
            s = self.st(one)
            self.assertEqual(("yes", "drop_ready", (), ()),
                             (s.finished.value, s.next.code, s.outstanding, s.candidates))
            self.assertLessEqual(tracked, {i.cid for i in s.tracked})
            with mock.patch.object(fp.st, "parse_priority_ref", lambda ref: None):
                self.assertNotEqual("yes", self.st(one).finished.value, "control")
        self.sess("drop", rid)
        self.assertIsNone(self.record(rid))
        self.assertIn("waiting=4|", self.priority("pending", "--summary")[0])

    def reviewed_with_triage(self) -> tuple:
        rid = self.make_record(STOPPED_A, window="agent-pick-77", task="77")
        self.harvest_ok(rid)
        self.complete(rid)
        q = self.link(rid)
        self.dismiss(q)
        self.assertEqual(self.st(rid).finished.value, "yes")
        return rid, q

    def test_related_items_need_their_own_evidence(self):
        rid, q = self.reviewed_with_triage()
        other = self.make_record(b"quite different output\n", window="agent-pick-9", task="90")
        here, elsewhere = self.retain(rid, "1-3"), self.retain(other, "1")
        # A harvest-written question is owned through a receipt link only, even
        # when its passage is here.
        cases = [("here", (here,), True, "action", "agent"),
                 ("elsewhere", (elsewhere,), False, "action", "agent"),
                 ("both", (here, elsewhere), False, "action", "agent"),
                 ("no pointer", (), False, "action", "agent"),
                 ("agent question", (here,), True, "question", "agent"),
                 ("harvest question", (here,), False, "question", "script")]
        for name, sources, confirmed, kind, derived in cases:
            with self.subTest(name):
                cid = self.add(kind, name, agent="sitrep", related=[q], sources=sources,
                               derived=derived)
                s = self.st(rid)
                ids = ([i.cid for i in s.outstanding], [i.cid for i in s.candidates])
                self.assertEqual(ids, ([cid], []) if confirmed else ([], [cid]))
                if confirmed:
                    self.assertEqual((s.finished.value, s.next.code, s.next.target),
                                     ("no", "decide", cid))
                else:
                    self.assertEqual((s.finished.value, s.next.code), ("unknown", "none"))
                self.dismiss(cid)
                self.assertEqual(self.st(rid).finished.value, "yes")

    def test_evidence_that_goes_away_is_noticed_through_the_cache(self):
        rid, q = self.reviewed_with_triage()
        ptr = self.retain(rid, "1-3")
        cid = self.add("action", agent="sitrep", related=[q], sources=[ptr])
        t = self.tracker()
        self.scan1(t, rid)
        self.assertEqual(self.scan1(t, rid).next.target, cid)
        self.assertEqual(t.derives, 1, "the control must be a cache hit")
        (self.store() / ptr.split("#")[0]).unlink()
        s = self.scan1(t, rid)
        self.assertEqual(([i.cid for i in s.candidates], s.next.code), ([cid], "none"))

    def test_a_candidate_beside_a_confirmed_item(self):
        rid = self.make_record(TEXT)
        self.certify(rid, "links=1")
        by_task = self.add("question", "older session", task="t42")
        by_window = self.add("action", "same window", agent="agent-pick-1")
        self.add("question", "someone else", agent="agent-pick-3", task="t43")
        mine = self.add("question", "from this review", agent="agent-pick-1", task="t42")
        s = self.st(rid)
        self.assertEqual(s.next.code, "review_start")     # advice unchanged
        self.complete(rid, mine)
        s = self.st(rid)
        self.assertEqual(s.review.items, (mine,))
        self.assertEqual([i.cid for i in s.outstanding], [mine])
        self.assertEqual([i.cid for i in s.candidates], [by_task, by_window])
        self.assertEqual((s.next.code, s.next.target), ("decide", mine))
        self.assertEqual((s.finished.value, s.finished.pending),
                         ("unknown", (f"decision {mine}",)))
        self.dismiss(mine)
        self.assertEqual(self.st(rid).next.code, "none")
        self.dismiss(by_task)
        self.dismiss(by_window)
        self.assertEqual(self.st(rid).finished.value, "yes")

    def test_tasks_and_watches_are_handled(self):
        rid = self.make_record(TEXT)
        self.certify(rid, "links=1")
        ids = [self.add("task", agent="agent-pick-1"), self.add("watch", task="t42"),
               self.add("action", "do it", agent="agent-pick-1")]
        self.complete(rid, ",".join(ids))
        s = self.st(rid)
        self.assertEqual([i.cid for i in s.tracked], ids[:2])
        self.assertEqual((s.finished.value, s.next.target), ("no", ids[2]))
        self.set_state(ids[2], "done")
        self.assertEqual(self.st(rid).finished.value, "yes")


class NextActionTests(Case):

    def linked(self, *kinds_states) -> tuple:
        """A reviewed record whose receipt links one item per (link, state)."""
        rid = self.make_record(TEXT)
        cids, lines = [], ["links=1"]
        for link, state in kinds_states:
            cid = self.add_link(link, state=state)
            cids.append(cid)
            lines.append(f"{link}={cid}")
        self.certify(rid, *lines)
        self.complete(rid)
        return rid, cids

    def expect(self, rid: str, code: str, target: str = "", finished: str = "no") -> None:
        s = self.st(rid)
        self.assertEqual((s.next.code, s.next.target, s.finished.value),
                         (code, target, finished))
        word = {"triage": "triage", "decide": "decision", "inspect": "inspection of"}.get(code)
        if word:       # both renderings name the same step as the next action
            needs = fp.row_text(s)[1].split("  ·  ")[0]
            confirm = fp.drop_confirm_lines(s)
            for text in (needs, confirm[1]):
                self.assertIn(f"{word} {target}", text)
                self.assertEqual(text.count(f" {target}"), 1)
            self.assertEqual(confirm[2], f"Next: {s.next.label}")

    def test_an_unknown_link_is_inspected_never_triaged(self):
        for i, link in enumerate(("triage", "review")):
            with self.subTest(link):
                rid = self.make_record(TEXT, window=f"agent-u-{i}", task=f"6{i}")
                cid = self.add_link(link, state="unknown")
                self.certify(rid, "links=1", f"{link}={cid}")
                self.complete(rid)
                self.expect(rid, "inspect", cid)
                self.assertEqual(self.st(rid).triage.value, "open")
                self.dismiss(cid)
                self.expect(rid, "drop_ready", finished="yes")

    def test_an_open_link_comes_before_an_unknown_one(self):
        rid, (unk, opn) = self.linked(("triage", "unknown"), ("review", "open"))
        self.expect(rid, "triage", opn)
        self.dismiss(opn)
        self.expect(rid, "inspect", unk)

    def test_the_order_of_what_is_left(self):
        rid = self.make_record(TEXT)
        q = self.add_link("triage")
        unk = self.add("action", "state unknown", state="unknown")
        act = self.add("action", "still open")
        self.certify(rid, "links=1", f"triage={q}")
        self.expect(rid, "review_start")
        self.complete(rid, f"{unk},{act}")
        self.expect(rid, "triage", q)
        self.set_state(q, "done")
        self.expect(rid, "decide", act)
        self.dismiss(act)
        self.expect(rid, "inspect", unk)
        self.dismiss(unk)
        self.expect(rid, "drop_ready", finished="yes")


    def test_a_renamed_or_retyped_link_is_inspected(self):
        """Real harvests; `todo update` is how a user renames or retypes."""
        for i, (data, link) in enumerate(((STOPPED_A, "triage"), (TRUNCATED, "review"))):
            for j, change in enumerate((("--title", "Look at this later"),
                                        ("--kind", "action"))):
                with self.subTest(link=link, change=change):
                    repo, self.repo = self.repo, self.new_repo(f"r{i}{j}")
                    rid = self.make_record(data, window=f"agent-r-{i}{j}", task=f"8{i}{j}")
                    self.harvest_ok(rid)
                    self.complete(rid)
                    cid = self.link(rid, link)
                    for _link, other, _state in self.st(rid).links:
                        if other != cid:       # a broken banner links both kinds
                            self.dismiss(other)
                    self.expect(rid, "triage", cid)
                    self.wr("update", cid, *change)
                    self.expect(rid, "inspect", cid)
                    s = self.st(rid)
                    self.assertIn((link, cid, "open"), s.links)
                    self.assertIn("cannot be triaged", s.next.reason)
                    self.assertNotIn("its state is unknown", s.next.reason)
                    self.dismiss(cid)
                    self.expect(rid, "drop_ready", finished="yes")
                    self.repo = repo

    def test_an_agent_written_link_is_inspected(self):
        """The real triage verb refuses an item the harvest did not write."""
        for i, title in enumerate((f"{REVIEW_TITLE_PREFIX} of t42",
                                   f"{fp.TRIAGE_TITLE_PREFIX}t42")):
            with self.subTest(title):
                rid = self.make_record(TEXT, window=f"agent-w-{i}", task=f"9{i}")
                cid = self.add("question", title, derived="agent")
                self.certify(rid, "links=1", f"review={cid}")
                self.complete(rid)
                rc, out = self.run_cmd([REPO / ".aitask-scripts" / "aitask_sitrep.sh",
                                        "triage", cid, "--root", self.repo])[:2]
                self.assertEqual((rc, out[-1]), (2, f"NOT_TRIAGE:{cid}"))
                self.expect(rid, "inspect", cid)
                # Never edited: the reason must not claim that it was.
                reason = self.st(rid).next.reason
                self.assertIn("cannot be triaged", reason)
                self.assertNotRegex(reason, "renamed|changed|no longer")

    def test_a_link_that_can_be_triaged_comes_first(self):
        rid, (changed, good) = self.linked(("triage", "open"), ("review", "open"))
        self.wr("update", changed, "--title", "Look at this later")
        self.expect(rid, "triage", good)
        self.dismiss(good)
        self.expect(rid, "inspect", changed)

    def test_the_triage_titles_are_the_tuis(self):
        sys.path.insert(0, str(REPO / ".aitask-scripts" / "sitrep_tui"))
        self.addCleanup(sys.path.remove, str(REPO / ".aitask-scripts" / "sitrep_tui"))
        import sitrep_tui_model as model
        self.assertEqual(fp.TRIAGE_TITLE_PREFIX, model._TRIAGE_PREFIX)
        self.assertIs(fp.REVIEW_TITLE_PREFIX, model.REVIEW_TITLE_PREFIX)


class ReceiptTests(Case):

    def test_the_drops_own_receipt_read_fails(self):
        """The snapshot read the receipt; the drop's second read cannot."""
        rid = self.make_record(TEXT)
        self.certify(rid, "links=1")
        self.complete(rid)
        self.assertEqual(self.st(rid).next.code, "drop_ready")
        real, failed = fp.fs.read_versioned, []

        def second_read(path):
            if str(path) == str(self.receipt_path(rid)):
                failed.append(path)
                raise OSError(5, "injected")
            return real(path)
        t = self.tracker(seam=lambda p, _r: p == "snapshot" and setattr(
            fp.fs, "read_versioned", second_read))
        self.addCleanup(setattr, fp.fs, "read_versioned", real)
        s = self.scan1(t, rid)
        fp.fs.read_versioned = real
        self.assertEqual(len(failed), 1)
        self.assertEqual((s.harvest.value, s.drop.value, s.finished.value,
                          s.finished.reasons, s.next.code),
                         ("certified_linked", "unknown", "unknown",
                          ("receipt_unreadable",), "refresh"))
        t.seam = None
        self.assertEqual(self.scan1(t, rid).next.code, "drop_ready")

    def backfill(self, rid: str, *flags) -> str:
        return self.run_cmd([base.HV, "record", rid, *(flags or ("--backfill-links",))])[1][-1]

    def test_shapes_the_refresh_repairs(self):
        rid = self.make_record(STOPPED_A, window="agent-pick-77", task="77")
        for extra in (("links=2",), ("triage=c1",)):
            with self.subTest(extra):
                self.certify(rid, *extra)
                s = self.st(rid)
                self.assertEqual((s.drop.value, s.triage.reason, s.next.code),
                                 ("eligible", "receipt_malformed", "refresh"))
                self.assertIn("HARVESTED:", self.backfill(rid))
                self.assertNotEqual(self.st(rid).triage.value, "unknown")

    def test_damaged_links(self):
        """The same damage and the same words; whether Refresh repairs it
        depends on the capture, so the words promise neither."""
        texts = set()
        for i, (data, left) in enumerate(((STOPPED_A, True), (TEXT, False))):
            with self.subTest(left=left):
                rid = self.make_record(data, window=f"agent-d-{i}", task=f"7{i}")
                self.certify(rid, "links=1", "triage=3")
                s = self.st(rid)
                self.assertEqual((s.harvest.value, s.drop.value, s.triage.reason, s.next.code),
                                 ("certified_linked", "eligible", "receipt_links_damaged",
                                  "none"))
                self.assertIn("may skip", s.next.reason)
                self.assertIn(f"record {rid} --force", s.next.reason)
                texts.add(s.next.reason.replace(rid, "ID"))
                self.backfill(rid)
                s = self.st(rid)
                self.assertEqual(s.triage.value == "unknown", left)
                self.assertEqual(s.drop.value, "eligible")
                if left:
                    self.backfill(rid, "--force")
                    self.assertEqual(self.st(rid).triage.value, "open")
        self.assertEqual(len(texts), 1)

    def test_drop_follows_the_gate_not_the_ownership_check(self):
        rid = self.make_record(TEXT)
        for name, order, extra in (("reordered", (2, 0, 1), ("links=1",)),
                                   ("no store", (0, 2), ())):
            with self.subTest(name):
                self.certify(rid, *extra, order=order)
                s = self.st(rid)
                self.assertEqual((s.drop.value, s.harvest.value), ("eligible", "unharvested"))
        self.receipt_path(rid).write_text(
            f"sha256={hashlib.sha256(TEXT).hexdigest()}\nstore={self.store()}\ncert=1\n")
        self.assertEqual(self.st(rid).drop.value, "harvest_first")


class GuardTests(Case):

    def at(self, point: str, write):
        """A seam that writes once at ``point``; ``fired`` proves it ran."""
        fired = []

        def seam(p, _rid):
            if p == point and not fired:
                fired.append(p)
                write()
        return seam, fired

    def ready(self) -> str:
        rid = self.make_record(TEXT)
        self.add("watch", "unrelated")
        self.certify(rid)              # unlinked: the snapshot never reads todo.md
        self.complete(rid)
        return rid

    def test_a_question_written_during_the_derivation(self):
        rid = self.ready()
        for point in ("snapshot", "derived"):
            with self.subTest(point):
                new = []
                seam, fired = self.at(point, lambda: new.append(
                    self.add("question", point, agent="agent-pick-1")))
                t = self.tracker(seam=seam)
                s = self.scan1(t, rid)
                self.assertEqual(fired, [point])
                self.assertEqual(s.finished.reasons, ("changed_during_read",))
                s = self.scan1(t, rid)
                self.assertEqual([c.cid for c in s.candidates], new)
                self.dismiss(new[0])
                self.assertEqual(self.scan1(t, rid).finished.value, "yes")

    def test_a_marker_written_during_the_derivation(self):
        rid = self.ready()
        marker = self.side(rid, ".reviewed")
        text = marker.read_text()
        marker.unlink()
        for point in ("snapshot", "derived"):
            with self.subTest(point):
                seam, fired = self.at(point, lambda: marker.write_text(text))
                t = self.tracker(seam=seam)
                self.assertEqual(self.scan1(t, rid).finished.reasons,
                                 ("changed_during_read",))
                self.assertEqual(fired, [point])
                self.assertEqual(self.scan1(t, rid).finished.value, "yes")
                marker.unlink()

    def test_the_record_moves_during_the_derivation(self):
        rid = self.ready()
        for fields in (LEASE, {"task_id": "99"},
                       {"frozen_at": "2031-01-01T00:00:00Z"}):
            with self.subTest(fields):
                seam, fired = self.at("derived", lambda f=fields: self.edit_record(rid, **f))
                self.assertEqual(self.st(rid, seam=seam).finished.reasons,
                                 ("changed_during_read",))
                self.assertEqual(fired, ["derived"])
                self.edit_record(rid, **NO_LEASE)

    def test_a_cached_record_moves_during_the_scan(self):
        """The listing is read once; the first record's derivation outlasts it."""
        other = self.make_record(TEXT, window="agent-pick-0", task="40")
        self.edit_record(other, frozen_at="2020-01-01T00:00:00Z")   # listed first
        rid = self.ready()
        cases = [(LEASE, "in_flight", "wait"), ({"state": "live"}, "record_gone", "none"),
                 ({"window": "agent-pick-9"}, "", "drop_ready"),
                 ({"task_id": "99"}, "", "drop_ready"),
                 ({"root": str(self.new_repo("moved"))}, "foreign", "none")]
        start = {k: getattr(self.record(rid), k) for k in ("window", "task_id", "root", "state")}
        for fields, reason, code in cases:
            with self.subTest(fields):
                t = self.tracker()
                self.assertEqual(self.scan1(t, rid).next.code, "drop_ready")
                loads = []
                with mock.patch.object(agent_sessions, "load_safe",
                                       side_effect=lambda *a: loads.append(a) or
                                       agent_sessions.load(*a)):
                    self.scan1(t, rid)
                    self.assertEqual((t.derives, len(loads)), (2, 1), "one read per scan")
                self.side(other, ".findings").write_text("x\n")   # derived again
                t.seam, fired = self.at("derived", lambda f=fields: self.edit_record(rid, **f))
                got = t.scan(str(self.repo))
                self.assertEqual(list(got), [other, rid])
                self.assertEqual(fired, ["derived"])
                self.assertEqual((got[rid].next.code, got[rid].finished.reasons),
                                 (code, (reason,) if reason else ()))
                self.edit_record(rid, **NO_LEASE, **start)
                self.side(other, ".findings").unlink()

    def test_the_registry_breaks_during_the_scan(self):
        other = self.make_record(TEXT, window="agent-pick-0", task="40")
        self.edit_record(other, frozen_at="2020-01-01T00:00:00Z")
        rid = self.ready()
        t = self.tracker()
        self.scan1(t, rid)
        self.side(other, ".findings").write_text("x\n")
        path = Path(self.env[agent_sessions.SESSIONS_ENV])
        t.seam, fired = self.at("derived", lambda: path.write_text("{ not json"))
        self.assertEqual(self.scan1(t, rid).finished.reasons, ("registry_unreadable",))
        self.assertEqual(fired, ["derived"])

    def test_cache_hit_and_every_invalidation(self):
        rid = self.ready()
        t = self.tracker()
        first = self.scan1(t, rid)
        self.assertEqual(first.finished.value, "yes")
        self.assertEqual(self.scan1(t, rid), first)
        self.assertEqual(self.st(rid), first)
        self.assertEqual(t.derives, 1)

        def rewrite(path: Path):
            path.write_bytes(path.read_bytes())
        steps = [
            ("todo", lambda: self.add("watch", "one more")),
            ("receipt", lambda: self.certify(rid, "links=1")),
            ("ledger", lambda: rewrite(self.side(rid, ".reviewing"))),
            ("findings", lambda: self.side(rid, ".findings").write_text("x\n")),
            ("marker", lambda: rewrite(self.side(rid, ".reviewed"))),
            ("window", lambda: self.edit_record(rid, window="agent-pick-2")),
            ("task", lambda: self.edit_record(rid, task_id="99")),
            ("capture", lambda: rewrite(self.cap(rid))),
        ]
        for n, (name, change) in enumerate(steps, 2):
            with self.subTest(name):
                change()
                self.assertEqual(self.scan1(t, rid), self.st(rid))
                self.scan1(t, rid)
                self.assertEqual(t.derives, n)


class TextTests(Case):

    def test_eligible_and_finished_side_by_side(self):
        rid = self.make_record(TEXT)
        self.certify(rid, "links=1")
        s = self.st(rid)
        one, two = fp.row_text(s, {"review_start": "v"})
        self.assertIn("Drop: eligible", one)
        self.assertIn("Finished: no", one)
        self.assertEqual(two, "Needs: review  ·  Next: Start the review (v)")
        self.assertNotIn("(", fp.row_text(s)[1])
        lines = fp.drop_confirm_lines(s)
        self.assertEqual(len(lines), 3)
        self.assertIn("does not mean the agent is processed", lines[0])
        self.assertEqual(lines[1], "Processing: not finished — needs review")
        self.complete(rid)
        lines = fp.drop_confirm_lines(self.st(rid))
        self.assertEqual(lines[1:], ["Processing: finished"])

    def test_unknown_is_shown_and_names_stay_data(self):
        rid = self.make_record(TEXT, window="odd {k} [b]", task="42")
        self.receipt_path(rid).write_bytes(b"\xff")
        s = self.st(rid)
        one, two = fp.row_text(s)
        self.assertIn("odd {k} [b]", one)
        self.assertIn("Drop: ?", one)
        self.assertIn("Finished: ?", one)
        self.assertIn(fp.UNKNOWN_TEXT["receipt_unreadable"], two)
        lines = fp.drop_confirm_lines(s)
        self.assertLessEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("Drop: unknown — "))

    def test_no_wording_calls_a_drop_safe(self):
        src = Path(fp.__file__).read_text().lower()
        self.assertNotIn("safe to drop", src)
        self.assertNotIn("drop ok", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
