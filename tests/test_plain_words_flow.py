#!/usr/bin/env python3
"""Tests for the plain-words producer flow (begin / prepare / finish / readback).

The flow verbs carry the shadow's `>t` / `>tr` orchestration as code: which
store call comes next, every refusal and failure route, the readback rule.
Each case drives the public CLI in a scratch project, as the shadow does; the
identity isolation controls call the flow in-process with test-only patches.
The project fixture and the plan / capture fixtures are the store suite's.
Contract: aidocs/framework/plain_words_store.md, "Producer flow".

Run: python3 -m pytest tests/test_plain_words_flow.py
"""
from __future__ import annotations

import fcntl
import os
import stat
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_plain_words_store as base  # noqa: E402  (module alias only)

pws = base.pws
import plain_words_flow as flow  # noqa: E402

TEXT = base.TEXT
CAP_C1, CAP_C2, CAP_C3, CAP_P = base.CAP_C1, base.CAP_C2, base.CAP_C3, base.CAP_P
NEW_CREATED = "2026-02-02 09:00"
OTHER_DRAFT = "# Plan\n\n1. Rewrite the widget from scratch.\n"
NOT_ROOT = unittest.skipIf(os.geteuid() == 0, "permissions do not bind root")


def parse(out):
    """{action, keys, says, text, head, body} of one flow answer."""
    lines = out.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    res = {"keys": {}, "says": [], "text": None, "head": [], "body": []}
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("SHOW_TEXT_BEGIN:"):
            end = lines.index("SHOW_TEXT_END:" + line.split(":", 1)[1], i)
            res["text"] = "\n".join(lines[i + 1:end])
            i = end + 1
            continue
        if line.startswith("TASK_TEXT_BEGIN:"):
            res["body"] = lines[i:]
            break
        res["head"].append(line)
        key, _, value = line.partition(":")
        if key == "SAY":
            res["says"].append(pws.dec(value))
        else:
            res["keys"].setdefault(key, []).append(value)
        i += 1
    res["action"] = (res["keys"].get("ACTION") or [None])[0]
    return res


def decision(d):
    return parse("\n".join(d.lines()) + "\n")


class FlowCase(base.StoreTestCase):
    # --- driving the verbs ---------------------------------------------------
    def flow(self, *args, stdin=""):
        rc, out = self.p.run(*args, stdin=stdin)
        self.assertEqual(0, rc, out)
        self.assertTrue(out.startswith("ACTION:"), out)
        res = parse(out)
        self.assertEqual(1, len(res["keys"]["ACTION"]), out)
        res["raw"] = out
        return res

    @staticmethod
    def key(res, name):
        values = res["keys"].get(name)
        return values[0] if values else None

    def begin(self, mode="show", tid="1_2"):
        return self.flow("begin", tid, "--mode", mode)

    def tokens(self, mode="show", tid="1_2"):
        res = self.begin(mode, tid)
        self.assertEqual("continue", res["action"], res["raw"])
        return self.key(res, "TASK"), self.key(res, "RECORD")

    def prepare(self, task, record, *flags, mode="show", tid="1_2", stdin=""):
        return self.flow("prepare", tid, "--mode", mode, "--expect-task", task,
                         "--expect-record", record, *flags, stdin=stdin)

    def finish(self, task, basis, *flags, text=TEXT, tid="1_2"):
        return self.flow("finish", tid, "--expect-task", task, "--basis", basis,
                         "--producer", "shadow", *flags, stdin=text)

    def readback(self, task, *flags, tid="1_2"):
        return self.flow("readback", tid, "--expect-task", task, *flags)

    def full(self, mode="show", flags=(), stdin="", text=TEXT, finish_flags=()):
        """One `>t` / `>tr`: (prepare answer, finish answer or None)."""
        task, record = self.tokens(mode)
        prep = self.prepare(task, record, *flags, mode=mode, stdin=stdin)
        if prep["action"] != "generate":
            return prep, None
        return prep, self.finish(task, self.key(prep, "BASIS"), *finish_flags, text=text)

    def full_capture(self, cap, mode="show", partial=False):
        flags = ["--plan-capture"] + (["--partial"] if partial else [])
        return self.full(mode, flags, stdin=cap)

    # --- assertions ------------------------------------------------------------
    def assertSays(self, res, fragment):
        self.assertTrue(any(fragment in s for s in res["says"]),
                        f"{fragment!r} not in {res['says']}")

    def assertNotSays(self, res, fragment):
        self.assertFalse(any(fragment in s for s in res["says"]), res["says"])

    def assertShows(self, res, text=TEXT):
        self.assertEqual("show", res["action"], res["raw"])
        self.assertEqual(text.rstrip("\n"), res["text"])

    def record_bytes(self):
        path = self.p.record_file()
        return path.read_bytes() if path.exists() else None

    @contextmanager
    def lock_held(self):
        lock = self.tmp / ".aitask-plainwords" / ".locks" / "1_2.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        with open(lock, "a") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            yield

    @contextmanager
    def mode(self, path, bits):
        os.chmod(path, bits)
        try:
            yield
        finally:
            os.chmod(path, 0o755)

    def recreate(self, created=NEW_CREATED):
        self.p.task_path("1_2").unlink()
        self.p.write_task(created=created)

    def saved_first(self, **kw):
        _prep, fin = self.full(**kw)
        self.assertEqual("show", fin["action"], fin["raw"])
        return fin


class TestBegin(FlowCase):
    def test_screen_table(self):
        self.assertEqual("plan", self.key(self.begin("show"), "SCREEN"))
        self.assertEqual("no", self.key(self.begin("show"), "ENTRY"))
        self.p.write_plan()
        self.assertEqual("draft", self.key(self.begin("show"), "SCREEN"))
        self.assertEqual("draft", self.key(self.begin("refresh"), "SCREEN"))

    def test_entry_from_file_or_draft_needs_no_capture_in_show_mode(self):
        draft = self.p.write_draft()
        self.saved_first(flags=("--plan-draft", draft))
        self.assertEqual("draft", self.p.field(self.p.show(), "PLAN_SOURCE"))
        self.assertEqual("none", self.key(self.begin("show"), "SCREEN"))
        self.assertEqual("plan", self.key(self.begin("refresh"), "SCREEN"))
        plan = self.p.write_plan()
        self.saved_first(mode="refresh")
        self.assertEqual("file", self.p.field(self.p.show(), "PLAN_SOURCE"))
        plan.unlink()  # a file entry whose plan is gone is still re-hashed by code
        self.assertEqual("none", self.key(self.begin("show"), "SCREEN"))
        self.assertEqual("yes", self.key(self.begin("show"), "ENTRY"))

    def test_capture_entry_asks_for_the_screen(self):
        self.full_capture(CAP_C1)
        self.assertEqual("plan", self.key(self.begin("show"), "SCREEN"))

    def test_not_active_stops(self):
        res = self.begin(tid="9")
        self.assertEqual("stop", res["action"])
        self.assertSays(res, "not an active task")

    def test_task_token_names_the_incarnation(self):
        first, _r = self.tokens()
        self.assertEqual(first, self.tokens()[0])
        self.recreate()
        self.assertNotEqual(first, self.tokens()[0])
        self.assertEqual(("1_2", NEW_CREATED), pws.parse_task_token(self.tokens()[0]))


class TestFirstAndSecond(FlowCase):
    def test_first_saves_second_shows_the_saved_text(self):
        prep, fin = self.full()
        self.assertEqual("generate", prep["action"])
        self.assertSays(prep, "written from the task description alone")
        self.assertTrue(prep["body"][0].startswith("TASK_TEXT_BEGIN:"))
        self.assertShows(fin)
        self.assertTrue(self.key(fin, "SAVE_RESULT").startswith("SAVED:"))
        self.assertEqual("SAVE_RESULT", fin["head"][1].split(":")[0])
        self.assertEqual("shadow", self.p.field(self.p.show(), "PRODUCER"))
        self.assertSays(fin, "Saved; the next `>t`")
        before = self.record_bytes()
        second, none = self.full()
        self.assertIsNone(none)
        self.assertShows(second)
        self.assertEqual("fresh", self.key(second, "STATE"))
        self.assertSays(second, "It is up to date.")
        self.assertEqual(before, self.record_bytes())

    def test_refresh_regenerates(self):
        self.saved_first()
        rev = self.p.token()
        _prep, fin = self.full(mode="refresh", text="Goal: a new text.\n")
        self.assertShows(fin, "Goal: a new text.\n")
        self.assertNotEqual(rev, self.p.token())


class TestIdentity(FlowCase):
    def test_reused_child_between_begin_and_prepare(self):
        for seeded in (False, True):
            with self.subTest(seeded=seeded):
                self.recreate(created=base.CREATED)
                if seeded:
                    self.full_capture(CAP_C1)
                task, record = self.tokens()
                self.recreate()
                before = self.record_bytes()
                res = self.prepare(task, record, "--plan-capture", stdin=CAP_C2)
                self.assertEqual("stop", res["action"])
                self.assertSays(res, "now names a different task")
                self.assertIsNone(res["text"])
                self.assertEqual(before, self.record_bytes())
                if not seeded:
                    self.assertIsNone(before)

    def _reused_child_prepare(self):
        task, record = self.tokens()
        self.recreate()
        return flow.cmd_prepare(str(self.tmp), "1_2", "show", task, record,
                                capture=True, capture_text=CAP_C2)

    def test_isolation_controls(self):
        # Each check stops a reused child on its own; with both bypassed the
        # same sequence reaches generate, so the fixture really is one.
        self.assertEqual("stop", decision(self._reused_child_prepare())["action"])
        self.recreate(created=base.CREATED)
        with mock.patch.object(flow, "_check_intake_identity", return_value=True):
            res = decision(self._reused_child_prepare())
        self.assertEqual("stop", res["action"])
        self.assertSays(res, "now names a different task")
        self.recreate(created=base.CREATED)
        with mock.patch.object(flow, "_check_intake_identity", return_value=True), \
                mock.patch.object(flow, "_check_basis_identity", return_value=True):
            res = decision(self._reused_child_prepare())
        self.assertEqual("generate", res["action"])

    def test_inputs_basis_is_checked_against_the_task_token(self):
        task, record = self.tokens()
        real = pws._inputs_lines

        def recreate_then_read(*args, **kw):
            self.recreate()
            return real(*args, **kw)

        with mock.patch.object(pws, "_inputs_lines", side_effect=recreate_then_read):
            res = decision(flow.cmd_prepare(str(self.tmp), "1_2", "show", task, record,
                                            capture=True, capture_text=CAP_C1))
        self.assertEqual("stop", res["action"])
        self.assertSays(res, "now names a different task")
        self.assertEqual([], res["body"])
        self.assertIsNone(self.record_bytes())

    def test_finish_identity(self):
        task, record = self.tokens()
        basis = self.key(self.prepare(task, record), "BASIS")
        res = self.finish("pwt1|1_2|nope|x", basis)
        self.assertEqual(("stop", "-"), (res["action"], self.key(res, "SAVE_RESULT")))
        self.assertSays(res, "task token was not passed back intact")
        self.recreate()
        res = self.finish(task, basis)  # the live task is another incarnation
        self.assertEqual(("stop", "-"), (res["action"], self.key(res, "SAVE_RESULT")))
        self.assertSays(res, "now names a different task")
        fresh_task, _r = self.tokens()
        res = self.finish(fresh_task, basis)  # basis of the old incarnation
        self.assertEqual(("stop", "-"), (res["action"], self.key(res, "SAVE_RESULT")))
        self.assertIsNone(res["text"])
        self.assertIsNone(self.record_bytes())
        self.p.write_task(tid="1_3")
        other = self.p.basis("1_3")
        res = self.finish(fresh_task, other)
        self.assertEqual("stop", res["action"])
        self.assertIsNone(self.record_bytes())

    def test_malformed_task_token_in_prepare_and_readback(self):
        for res in (self.prepare("garbage", "-"), self.readback("garbage", "--had-text")):
            self.assertEqual("stop", res["action"])
            self.assertSays(res, "task token was not passed back intact")


class TestCaptureRefresh(FlowCase):
    def test_refresh_observes_before_inputs(self):
        self.full_capture(CAP_C1)
        prep, fin = self.full_capture(CAP_C2, mode="refresh")
        self.assertEqual("generate", prep["action"])
        self.assertEqual("SAVED", self.key(fin, "SAVE_RESULT").split(":")[0])
        self.assertEqual("fresh", self.key(fin, "STATE"))
        # Control: inputs + save without the observe keeps the older record.
        self.full_capture(CAP_C1, mode="refresh")
        basis = self.p.basis("1_2", "--plan-capture", stdin=CAP_C2)
        self.assertEqual("KEPT_NEWER", self.p.save(basis))

    def test_another_writer_wins(self):
        self.full_capture(CAP_C1)
        task, record = self.tokens("refresh")
        self.assertEqual("OBSERVED:capture", self.p.observe_capture(CAP_C3))
        self.assertTrue(self.p.save_capture(CAP_C3, body="Goal: C3.\n").startswith("SAVED:"))
        before = self.record_bytes()
        res = self.prepare(task, record, "--plan-capture", mode="refresh", stdin=CAP_C2)
        self.assertShows(res, "Goal: C3.\n")
        self.assertSays(res, "Another description was saved while this one was being prepared")
        self.assertEqual(before, self.record_bytes())
        self.assertIsNone(self.p.record()["observations"]["capture"])

    def test_record_token_dash_while_a_record_now_exists(self):
        task, record = self.tokens()
        self.assertEqual("-", record)
        self.p.save_capture(CAP_C1)
        res = self.prepare(task, record, "--plan-capture", stdin=CAP_C2)
        self.assertSays(res, "Another description was saved")
        self.assertEqual("show", res["action"])

    def test_capture_recovery_through_show_mode(self):
        self.full_capture(CAP_C1)
        changed, _ = self.full_capture(CAP_C2)
        self.assertShows(changed)
        self.assertEqual(("stale", ["plan_changed"]),
                         (self.key(changed, "STATE"), changed["keys"]["REASON"]))
        self.assertSays(changed, "It is out of date: the plan changed")
        restored, _ = self.full_capture(CAP_C1)
        self.assertEqual("fresh", self.key(restored, "STATE"))
        partial, _ = self.full_capture(CAP_P, partial=True)
        self.assertEqual("unknown", self.key(partial, "STATE"))
        self.assertSays(partial, "only partly visible")
        recovered, _ = self.full_capture(CAP_C1)
        self.assertEqual("fresh", self.key(recovered, "STATE"))

    def test_bad_record_token_reads_back(self):
        self.full_capture(CAP_C1)
        task, _record = self.tokens()
        res = self.prepare(task, "pwr1|1_2|x|nothex", "--plan-capture", stdin=CAP_C2)
        self.assertShows(res)
        self.assertSays(res, "record token was not passed back intact")


class TestPrepareFailures(FlowCase):
    def test_lock_busy_during_the_plan_check(self):
        self.full_capture(CAP_C1)
        task, record = self.tokens()
        before = self.record_bytes()
        with self.lock_held():
            res = self.prepare(task, record, "--plan-capture", stdin=CAP_C2)
        self.assertShows(res)
        self.assertSays(res, "could not be recorded (lock busy)")
        self.assertEqual([], res["body"])
        self.assertEqual(before, self.record_bytes())

    def test_lock_busy_without_a_record_reaches_finish(self):
        task, record = self.tokens()
        with self.lock_held():
            prep = self.prepare(task, record, "--plan-capture", stdin=CAP_C1)
            self.assertEqual("generate", prep["action"])
            fin = self.finish(task, self.key(prep, "BASIS"))
        self.assertEqual("show_unsaved", fin["action"])
        self.assertEqual(("LOCK_BUSY", "lock busy", "absent"),
                         (self.key(fin, "SAVE_RESULT"), pws.dec(self.key(fin, "UNSAVED")),
                          self.key(fin, "READBACK")))
        self.assertSays(fin, "Not saved — lock busy; the next `>t` will try again")
        self.assertSays(fin, "written from the plan as shown on the followed screen")
        self.assertIsNone(fin["text"])
        self.assertIsNone(self.record_bytes())

    def test_draft_gone_between_begin_and_prepare(self):
        for seeded in (False, True):
            with self.subTest(seeded=seeded):
                if seeded:
                    self.full_capture(CAP_C1)
                draft = self.p.write_draft()
                task, record = self.tokens()
                os.unlink(draft)
                before = self.record_bytes()
                res = self.prepare(task, record, "--plan-draft", draft)
                self.assertEqual("show" if seeded else "stop", res["action"])
                self.assertSays(res, "could not be read back (the draft file is gone")
                self.assertEqual(before, self.record_bytes())

    def test_empty_capture(self):
        for seeded in (False, True):
            with self.subTest(seeded=seeded):
                if seeded:
                    self.full_capture(CAP_C1)
                task, record = self.tokens()
                res = self.prepare(task, record, "--plan-capture", stdin="  \n")
                self.assertEqual("show" if seeded else "stop", res["action"])
                self.assertSays(res, "the on-screen plan text was empty")

    @NOT_ROOT
    def test_unreachable_draft(self):
        draft = self.p.write_draft()
        task, record = self.tokens()
        with self.mode(Path(draft).parent, 0):
            res = self.prepare(task, record, "--plan-draft", draft)
        self.assertEqual("stop", res["action"])
        self.assertSays(res, "the draft file could not be read")


class TestDrafting(FlowCase):
    def test_cached_entries_defer_to_a_draft_in_both_modes(self):
        for source in ("none", "file"):
            with self.subTest(source=source):
                plan = self.p.plan_path("1_2")
                if plan.exists():
                    plan.unlink()
                if source == "file":
                    self.p.write_plan()
                self.saved_first(mode="refresh")
                self.assertEqual(source, self.p.field(self.p.show(), "PLAN_SOURCE"))
                self.p.write_plan()
                draft = self.p.write_draft("d2.md", OTHER_DRAFT)
                for mode in ("show", "refresh"):
                    before = self.record_bytes()
                    res, none = self.full(mode, ("--plan-draft", draft))
                    self.assertIsNone(none)
                    self.assertShows(res)
                    self.assertSays(res, "A revised plan is being drafted")
                    self.assertEqual(before, self.record_bytes())
                    if source == "none":
                        # The source names what it was written from, never the
                        # present: the state sentence says a plan appeared.
                        self.assertSays(res, "from the task description alone.")
                        self.assertSays(res, "It is out of date: a plan has appeared since.")
                        self.assertNotSays(res, "no plan yet")

    def test_no_entry_generates_and_finish_repeats_the_sentence(self):
        self.p.write_plan()
        draft = self.p.write_draft("d2.md", OTHER_DRAFT)
        prep, fin = self.full(flags=("--plan-draft", draft),
                              finish_flags=("--plan-draft", draft))
        self.assertEqual("file", self.key(prep, "PLAN_SOURCE"))
        self.assertSays(prep, "A revised plan is being drafted")
        self.assertShows(fin)
        self.assertSays(fin, "A revised plan is being drafted")

    def test_unreadable_draft_is_named_not_taken_as_same(self):
        self.p.write_plan()
        self.saved_first(mode="refresh")
        draft = Path(self.p.write_draft("bad.md"))
        draft.write_bytes(b"# Plan\n\xff\xfe not text\n")
        res, none = self.full("show", ("--plan-draft", str(draft)))
        self.assertIsNone(none)
        self.assertShows(res)
        self.assertSays(res, "could not be checked: the draft file could not be read")
        self.assertNotSays(res, "being drafted on the followed screen; refresh")

    def test_same_draft_says_nothing(self):
        self.p.write_plan()
        draft = self.p.write_draft()
        prep, fin = self.full(flags=("--plan-draft", draft),
                              finish_flags=("--plan-draft", draft))
        self.assertIn("DRAFT_STATUS:same", prep["head"])
        self.assertNotSays(prep, "being drafted")
        self.assertNotSays(fin, "being drafted")


class TestProgress(FlowCase):
    def test_marks_are_read_fresh_without_a_screen_look(self):
        draft = self.p.write_draft()
        self.saved_first(flags=("--plan-draft", draft))
        self.assertEqual("none", self.key(self.begin(), "SCREEN"))
        first, _ = self.full()
        self.assertEqual(("draft", "0/2"), (self.key(first, "PROGRESS_SOURCE"),
                                            self.key(first, "PROGRESS_MARKS")))
        before = self.record_bytes()
        Path(draft).write_text(Path(draft).read_text().replace("- [ ]", "- [x]"))
        later, _ = self.full()
        self.assertEqual("2/2", self.key(later, "PROGRESS_MARKS"))
        self.assertEqual("fresh", self.key(later, "STATE"))
        self.assertEqual(before, self.record_bytes())

    def test_marks_follow_the_externalized_plan(self):
        self.p.write_plan()
        _prep, fin = self.full()
        self.assertEqual(("file", "0/2"), (self.key(fin, "PROGRESS_SOURCE"),
                                           self.key(fin, "PROGRESS_MARKS")))

    def test_no_plan_no_marks(self):
        _prep, fin = self.full()
        self.assertIsNone(self.key(fin, "PROGRESS_MARKS"))


class TestKeep(FlowCase):
    def test_scrolled_out_capture_keeps_the_entry(self):
        self.full_capture(CAP_C1)
        before = self.record_bytes()
        res, none = self.full(mode="refresh")
        self.assertIsNone(none)
        self.assertShows(res)
        self.assertSays(res, "is not visible from here, so the saved description is kept")
        self.assertEqual(before, self.record_bytes())

    def test_missing_draft_keeps_the_entry_and_says_why(self):
        draft = self.p.write_draft()
        self.saved_first(flags=("--plan-draft", draft))
        os.unlink(draft)
        res, _ = self.full(mode="refresh")
        self.assertShows(res)
        self.assertSays(res, "is not visible from here")
        self.assertSays(res, "the plan it was written from no longer exists")
        self.assertEqual("unknown", self.key(res, "STATE"))

    def test_partial_refresh_keeps_the_complete_one(self):
        self.full_capture(CAP_C1)
        task, record = self.tokens("refresh")
        prep = self.prepare(task, record, "--plan-capture", "--partial", mode="refresh",
                            stdin=CAP_P)
        self.assertEqual("generate", prep["action"])
        self.assertEqual("partial", self.key(prep, "PLAN_CAPTURE"))
        before = self.record_bytes()
        fin = self.finish(task, self.key(prep, "BASIS"), text="Goal: partial.\n")
        self.assertEqual("KEPT_COMPLETE", self.key(fin, "SAVE_RESULT"))
        self.assertShows(fin)
        self.assertSays(fin, "the description built from the complete plan is kept")
        self.assertEqual(before, self.record_bytes())


class TestFinish(FlowCase):
    def test_readback_agrees_with_an_edit_after_prepare(self):
        task, record = self.tokens()
        prep = self.prepare(task, record)
        self.p.write_task(body=base.BODY + "\nAlso the menu.\n")
        fin = self.finish(task, self.key(prep, "BASIS"))
        self.assertShows(fin)
        self.assertEqual("stale", self.key(fin, "STATE"))
        self.assertSays(fin, "the task description changed since it was written")

    @NOT_ROOT
    def test_unwritable_first_save(self):
        task, record = self.tokens()
        prep = self.prepare(task, record)
        store = self.tmp / ".aitask-plainwords"
        store.mkdir()
        (store / ".locks").mkdir()
        with self.mode(store, stat.S_IRUSR | stat.S_IXUSR):
            fin = self.finish(task, self.key(prep, "BASIS"))
        self.assertEqual("show_unsaved", fin["action"])
        self.assertTrue(self.key(fin, "SAVE_RESULT").startswith("WRITE_ERROR:"))
        self.assertEqual(("write error", "absent"),
                         (pws.dec(self.key(fin, "UNSAVED")), self.key(fin, "READBACK")))

    def test_failure_with_an_existing_entry_shows_it(self):
        self.saved_first()
        task, record = self.tokens("refresh")
        prep = self.prepare(task, record, mode="refresh")
        with self.lock_held():
            fin = self.finish(task, self.key(prep, "BASIS"), text="Goal: other.\n")
        self.assertShows(fin)
        self.assertSays(fin, "The new description could not be saved (lock busy)")

    @NOT_ROOT
    def test_unreadable_store_at_readback(self):
        task, record = self.tokens()
        prep = self.prepare(task, record)
        store = self.tmp / ".aitask-plainwords"
        store.mkdir()
        with self.mode(store, 0):
            fin = self.finish(task, self.key(prep, "BASIS"))
        self.assertEqual("show_unsaved", fin["action"])
        self.assertEqual("unavailable", self.key(fin, "READBACK"))
        self.assertSays(fin, "Could not check whether this was saved")

    def test_archived_between_prepare_and_finish(self):
        task, record = self.tokens()
        prep = self.prepare(task, record)
        self.p.task_path("1_2").unlink()
        fin = self.finish(task, self.key(prep, "BASIS"))
        self.assertEqual("stop", fin["action"])
        self.assertSays(fin, "not an active task")
        self.assertIsNone(fin["text"])

    def test_bad_text_retry_then_unsaved(self):
        task, record = self.tokens()
        basis = self.key(self.prepare(task, record), "BASIS")
        bad = "## Task\n\nGoal: x.\n"
        first = self.finish(task, basis, text=bad)
        self.assertEqual(("retry", "layout", "BAD_TEXT:heading"),
                         (first["action"], self.key(first, "RETRY"),
                          self.key(first, "SAVE_RESULT")))
        second = self.finish(task, basis, "--attempt", "2", text=bad)
        self.assertEqual("show_unsaved", second["action"])
        self.assertEqual("layout", pws.dec(self.key(second, "UNSAVED")))
        for text, kind in (("  \n", "empty"), ("x" * (17 * 1024), "too_long")):
            res = self.finish(task, basis, text=text)
            self.assertEqual(("retry", kind), (res["action"], self.key(res, "RETRY")))

    def test_bad_basis_retry_then_stop_without_text(self):
        task, _record = self.tokens()
        first = self.finish(task, "garbage")
        self.assertEqual(("retry", "basis"), (first["action"], self.key(first, "RETRY")))
        second = self.finish(task, "garbage", "--attempt", "2")
        self.assertEqual(("stop", "BAD_BASIS:grammar"),
                         (second["action"], self.key(second, "SAVE_RESULT")))
        self.assertSays(second, "not passed back intact twice")
        self.assertIsNone(second["text"])
        self.assertIsNone(self.record_bytes())

    @NOT_ROOT
    def test_read_error_routes(self):
        task, record = self.tokens()
        basis = self.key(self.prepare(task, record), "BASIS")
        with self.mode(self.tmp / "aiplans", 0):
            prep = self.prepare(task, record)
            fin = self.finish(task, basis)
        self.assertEqual("stop", prep["action"])
        self.assertSays(prep, "could not be read")
        self.assertEqual("show_unsaved", fin["action"])
        self.assertTrue(self.key(fin, "SAVE_RESULT").startswith("READ_ERROR:"))
        self.assertEqual("read error", pws.dec(self.key(fin, "UNSAVED")))


class TestStoredButUnread(FlowCase):
    """A save the store took or refused on purpose never ends in the shadow's
    own text, even when the readback after it fails."""

    def _finish_with_failed_readback(self, basis, text=TEXT):
        task, _r = self.tokens()
        with mock.patch.object(pws, "record_verdict", side_effect=OSError("boom")):
            return decision(flow.cmd_finish(str(self.tmp), "1_2", task, basis, "shadow",
                                            text=text))

    def test_kept_complete_then_failed_readback(self):
        self.full_capture(CAP_C1)
        basis = self.p.basis("1_2", "--plan-capture", "--partial", stdin=CAP_P)
        before = self.record_bytes()
        res = self._finish_with_failed_readback(basis, text="Goal: partial.\n")
        self.assertEqual(("stop", "KEPT_COMPLETE", "unavailable"),
                         (res["action"], self.key(res, "SAVE_RESULT"),
                          self.key(res, "READBACK")))
        self.assertSays(res, "kept the description it already had")
        self.assertIsNone(res["text"])
        self.assertEqual(before, self.record_bytes())

    def test_saved_then_failed_readback(self):
        res = self._finish_with_failed_readback(self.p.basis())
        self.assertEqual("stop", res["action"])
        self.assertTrue(self.key(res, "SAVE_RESULT").startswith("SAVED:"))
        self.assertSays(res, "Saved, but the stored description could not be read back")
        self.assertIsNone(res["text"])

    def test_failure_with_failed_readback_still_shows_unsaved(self):
        # Control: a real save failure keeps the unsaved fallback.
        task, _r = self.tokens()
        basis = self.p.basis()
        with self.lock_held(), \
                mock.patch.object(pws, "record_verdict", side_effect=OSError("boom")):
            res = decision(flow.cmd_finish(str(self.tmp), "1_2", task, basis, "shadow",
                                           text=TEXT))
        self.assertEqual(("show_unsaved", "unavailable"),
                         (res["action"], self.key(res, "READBACK")))


@NOT_ROOT
class TestUnreadableTaskIdentity(FlowCase):
    """A task file that cannot be read has no known incarnation: nothing the
    shadow wrote for the token's task is shown for it."""

    def test_recreated_then_unreadable_child(self):
        task, _r = self.tokens()
        self.recreate()
        os.chmod(self.p.task_path("1_2"), 0)
        try:
            res = self.readback(task, "--had-text")
        finally:
            os.chmod(self.p.task_path("1_2"), 0o644)
        self.assertEqual("stop", res["action"])
        self.assertSays(res, "could not be read")
        self.assertIsNone(res["text"])
        # Control: the same recreated task, readable, stops as another task.
        self.assertSays(self.readback(task, "--had-text"), "now names a different task")

    def test_finish_readback_after_a_failure(self):
        task, _r = self.tokens()
        basis = self.p.basis()
        path = self.p.task_path("1_2")

        def fail_then_hide(*_a, **_k):
            os.chmod(path, 0)
            return ["LOCK_BUSY"]

        try:
            with mock.patch.object(pws, "_save_lines", side_effect=fail_then_hide):
                res = decision(flow.cmd_finish(str(self.tmp), "1_2", task, basis,
                                               "shadow", text=TEXT))
        finally:
            os.chmod(path, 0o644)
        self.assertEqual(("stop", "LOCK_BUSY"), (res["action"], self.key(res, "SAVE_RESULT")))
        self.assertIsNone(res["text"])


class TestLostOutput(FlowCase):
    def test_lost_finish_after_a_save_prefers_the_stored_entry(self):
        task, record = self.tokens()
        prep = self.prepare(task, record)
        self.p.run("finish", "1_2", "--expect-task", task, "--basis",
                   self.key(prep, "BASIS"), "--producer", "shadow", stdin=TEXT)
        res = self.readback(task, "--had-text")
        self.assertShows(res)
        self.assertSays(res, "The store's answer was lost")

    def test_lost_finish_after_kept_newer_shows_the_kept_one(self):
        old_basis = self.p.basis()
        self.p.write_task(body=base.BODY + "\nAlso the menu.\n")
        self.assertTrue(self.p.save(self.p.basis(), text="Goal: kept.\n").startswith("SAVED:"))
        task, _record = self.tokens()
        rc, out = self.p.run("finish", "1_2", "--expect-task", task, "--basis", old_basis,
                             "--producer", "shadow", stdin=TEXT)
        self.assertIn("SAVE_RESULT:KEPT_NEWER", out)
        self.assertShows(self.readback(task, "--had-text"), "Goal: kept.\n")

    def test_absent_unavailable_and_identity(self):
        task, _record = self.tokens()
        res = self.readback(task, "--had-text")
        self.assertEqual(("show_unsaved", "absent"), (res["action"], self.key(res, "READBACK")))
        self.assertSays(res, "Not saved — no answer from the store")
        res = self.readback(task)
        self.assertEqual("stop", res["action"])
        self.assertIsNone(res["text"])
        if os.geteuid() != 0:
            store = self.tmp / ".aitask-plainwords"
            store.mkdir()
            with self.mode(store, 0):
                res = self.readback(task, "--had-text")
            self.assertEqual(("show_unsaved", "unavailable"),
                             (res["action"], self.key(res, "READBACK")))
            with self.mode(store, 0):
                self.assertEqual("stop", self.readback(task)["action"])
        self.recreate()
        res = self.readback(task, "--had-text")
        self.assertEqual("stop", res["action"])
        self.assertSays(res, "now names a different task")
        self.p.task_path("1_2").unlink()
        res = self.readback(task, "--had-text")
        self.assertEqual("stop", res["action"])
        self.assertSays(res, "not an active task")


class TestShape(FlowCase):
    def test_show_text_is_the_saved_text(self):
        text = "Goal: 100% sure | piped.\n\nWhat changes: ACTION:stop is just text.\n"
        _prep, fin = self.full(text=text)
        self.assertShows(fin, text)
        self.assertEqual(text, self.p.record()["text"])

    def test_usage_errors_exit_2(self):
        task, _record = self.tokens()
        for args in (("begin", "1_2"),
                     ("begin", "1_2", "--mode", "other"),
                     ("prepare", "1_2", "--mode", "show", "--expect-task", task),
                     ("prepare", "1_2", "--mode", "show", "--expect-task", task,
                      "--expect-record", "-", "--partial"),
                     ("finish", "1_2", "--expect-task", task, "--basis", "x",
                      "--producer", "me"),
                     ("readback", "abc", "--expect-task", task)):
            with self.subTest(args=args):
                self.assertEqual(2, self.p.run(*args)[0])

    def test_wording_helpers(self):
        self.assertEqual("It is up to date.", pws.describe_state("fresh", []))
        self.assertEqual("It is out of date: a plan has appeared since.",
                         pws.describe_state("stale", ["plan_appeared"]))
        self.assertIn("cannot be checked", pws.describe_state("unknown", ["read_error"]))
        self.assertIn("only partly visible", pws.describe_source("capture", "partial"))
        for reason in pws.UNKNOWN_REASONS + pws.STALE_REASONS + ("plan_partial",):
            self.assertIn(reason, pws.REASON_TEXT)


if __name__ == "__main__":
    unittest.main()
