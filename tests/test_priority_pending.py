#!/usr/bin/env python3
"""Tests for the assessments that wait for the user (lib/priority_pending.py).

The public command (`aitask_priority.sh pending|keep|settle`) runs in a scratch project,
with the real sitrep writer. The cases with a real harvest and a frozen agent are in
test_frozen_processing.py, the refresh's own rule in test_sitrep_refresh.py.

Run: python3 -m pytest tests/test_priority_pending.py
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

import test_priority_assess as base  # noqa: E402  (a module, so its cases are not re-run)

import priority_assess as pa  # noqa: E402
import priority_pending as pp  # noqa: E402
import sitrep_todo as st  # noqa: E402

WRITER = REPO / ".aitask-scripts" / "aitask_sitrep_todo.sh"
PARTS = {"WHY": "Everyone who syncs meets this.",
         "SCOPE": "Compared with 3 of 5 tasks in progress and 1 confirmed priority",
         "UNCHECKED": "whether the mobile app reads the field",
         "TEXT": "it names the wrong script", "DUPLICATE": "none"}
CREATED_LINE = "● Bash(…)\n  ⎿  Created: aitasks/t{0}_foo.md\n"


def stdin_of(parts: dict) -> str:
    return "".join(f"{name}: {text}\n" for name, text in parts.items())


class Case(base.Base):

    def setUp(self):
        super().setUp()
        self.p.store.mkdir()
        self.wr("add", "--kind", "action", "--title", "something else")

    # --- the list -----------------------------------------------------------
    def wr(self, *args, text="") -> str:
        proc = subprocess.run([str(WRITER), *map(str, args)], input=text, text=True,
                              capture_output=True, cwd=self.p.root,
                              env={**os.environ, "AITASK_SITREP_DIR": str(self.p.store)})
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        return proc.stdout

    def add(self, ref, *, run="9", kind="task", derived="script", captures=(), skill="pick"):
        """An item as the harvest or the sitrep agent writes one; its number."""
        origin = [("agent", "agent-x")] + ([("task", f"t{run}")] if run else [])
        entry = st.ContextEntry("Kept for a test.", origin + [("skill", skill)], "",
                                [("capture", c) for c in captures], [])
        out = self.wr("add", "--kind", kind, "--title", f"{ref} foo", "--ref", ref,
                      "--group", "next", "--derived", derived, "--context-file", "-",
                      text="\n".join(entry.body_lines()) + "\n")
        return int(out.split(":c")[1])

    def passage(self, name, text) -> str:
        return self.p.source(name, text + "\n\n")

    def items(self) -> dict:
        return st.load_todo_for_read(str(self.p.store)).items

    def question(self, tid) -> "st.Item | None":
        return next((i for i in self.items().values() if i.ref == f"priority:t{tid}"), None)

    # --- the verbs -------------------------------------------------------------
    def assessed(self, tid) -> str:
        return self.p.ok("facts", tid).one("ASSESSED")[1]

    def keep(self, tid, level="high", *, named="", sure=True, on="facts", token=None,
             parts=PARTS):
        return self.p.ok("keep", tid, "--assessed", token or self.assessed(tid),
                         "--priority", level, "--reasons", "user_facing,edge_case",
                         "--sure" if sure else "--unsure", "--depends-on", on,
                         *(["--named", named] if named else []), stdin=stdin_of(parts))

    def kept(self, tid, *args, **kw):
        got = self.keep(tid, *args, **kw)
        self.assertEqual([tid], got.ids("KEPT"), got.out)
        return got

    def pending(self, *args):
        return self.p.ok("pending", *args)

    def summary(self) -> dict:
        row = self.pending("--summary").one("SUMMARY")
        return {k: int(v) for k, v in (f.split("=") for f in row)}

    def state(self, tid) -> list:
        """The one state line of a task: its key and its fields."""
        rows = [(k, f) for k, f in self.pending(tid).rows if k not in ("STORED", "INFLUENCED")]
        self.assertEqual(1, len(rows), rows)
        return [rows[0][0], *rows[0][1][1:]]

    def edit(self, tid, old, new):
        path = self.p.path(tid)
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1))

    @contextlib.contextmanager
    def inside(self):
        """This process in the project, for a call that takes `now`."""
        before = os.getcwd()
        os.chdir(self.p.root)
        try:
            yield
        finally:
            os.chdir(before)


class EligibleTests(Case):

    def test_everything_a_run_recorded_is_eligible(self):
        for tid in ("1", "2", "3", "5", "6"):
            self.p.task(tid)
        self.p.banner("9", "t1, t2")
        self.add("t2", run="8", captures=[self.passage("c2", CREATED_LINE.format(2))])
        self.add("t3", captures=[self.passage("c3", CREATED_LINE.format(3))])
        self.add("t5", captures=[self.passage("c5", "t5 was mentioned\n")])
        self.add("t6", run="", captures=[self.passage("c6", CREATED_LINE.format(6))])
        got = self.pending()
        self.assertEqual([["1", "9", "foo"], ["2", "9,8", "foo"], ["3", "9", "foo"],
                          ["6", "-", "foo"]], sorted(got.of("UNASSESSED")))
        self.assertEqual(4, self.summary()["unassessed"])

    def test_a_task_only_the_approved_review_found(self):
        for tid in "12349":
            self.p.task(tid)
        self.p.banner("9", "t1")
        seen = self.passage("said", "I also made t2 for the rest\n")
        self.add("t2", derived="agent", skill="aitask-sitrep", captures=[seen])
        self.add("t3", derived="agent", skill="aitask-sitrep")    # remembered on request
        self.add("t9", derived="agent", skill="aitask-sitrep", captures=[seen])  # the run
        before = self.p.ok("resolve", "--run", "9").out
        self.assertEqual(["1", "2"], sorted(self.pending().ids("UNASSESSED")))
        with self.inside():
            self.assertEqual({"review"}, pp.survey().followups["2"].evidence)
        self.assertEqual(["1"], self.p.ok("resolve", "--run", "9").ids("TASK"))
        self.assertNotIn("NOT_INCLUDED", before)

    def test_a_banner_that_says_none_beside_a_created_line(self):
        self.p.task("1")
        self.p.banner("9", "none")
        self.add("t1", captures=[self.passage("c1", CREATED_LINE.format(1))])
        self.assertEqual(["1"], self.pending().ids("UNASSESSED"))
        got = self.p.ok("resolve", "--run", "9")
        self.assertEqual([], got.of("TASK"))
        self.assertEqual([["1", "created_line"]], got.of("NOT_INCLUDED"))

    def test_left_out(self):
        self.p.task("1", issue_type="manual_verification")
        self.p.task("2", **base.verified("low"))
        self.p.task("3", archived=True)
        self.p.task("4", status="Folded")
        self.p.task("5", status="Implementing")
        self.p.task("6")
        self.p.task("7")
        self.p.banner("9", "t1, t2, t3, t4, t5, t6, t7, t8, other#5, other#6")
        self.wr("dismiss", f"c{self.add('t6')}")
        self.add("other#5")
        self.wr("set-state", f"c{self.add('other#6')}", "done")
        got = self.pending()
        self.assertEqual(["7"], got.ids("UNASSESSED"))
        self.assertEqual({"unassessed": 1, "outdated": 0, "waiting": 0, "settled": 0,
                          "unchecked": 0, "other_project": 1}, self.summary())
        for tid, why in (("1", "manual_verification"), ("2", "verified"), ("3", "archived"),
                         ("6", "dismissed")):
            token = self.assessed(tid) if tid != "3" else self.assessed("7")
            self.assertEqual([tid, why], self.keep(tid, token=token).one("REFUSED"))
        self.assertIsNone(self.question("6"))

    def test_a_done_task_item_does_not_hide_a_released_task(self):
        self.p.task("1", status="Implementing")
        self.p.banner("9", "t1")
        self.wr("set-state", f"c{self.add('t1')}", "done")
        self.assertEqual(0, self.summary()["unassessed"])
        self.edit("1", "status: Implementing", "status: Ready")
        self.assertEqual(1, self.summary()["unassessed"])

    def test_what_cannot_be_read_is_never_no_work(self):
        self.p.task("1")
        self.p.banner("9", "t1, t2, t5_1")
        self.p.path("2").write_text("no frontmatter\n")
        self.p.task("3")
        pointer = self.passage("gone", CREATED_LINE.format(3))
        self.add("t3", captures=[pointer])
        (self.p.store / pointer.split("#")[0]).unlink()
        hidden = self.p.root / "aitasks" / "t5"
        hidden.mkdir()
        (hidden / "t5_1_foo.md").write_text("x")
        got = self.pending()
        self.assertEqual([["2", "task_unreadable", "9"], ["3", "passage_missing", "9"],
                          ["5_1", "task_unreadable", "9"]], sorted(got.of("UNCHECKED")))
        if os.geteuid():
            hidden.chmod(0)
            self.addCleanup(hidden.chmod, 0o700)
            self.assertIn("5_1", self.pending().ids("UNCHECKED"))

    def test_an_unusable_list_is_a_failure_and_a_missing_one_says_so(self):
        self.p.task("1")
        self.p.banner("9", "t1")
        (self.p.store / "todo.md").write_text("not a store\n")
        for call in (("--summary",), (), ("--batch", "10"), ("1",), ("--questions",)):
            got = self.pending(*call)
            self.assertEqual(["SUMMARY_FAILED"], [k for k, _ in got.rows], call)
        self.assertEqual("1", self.keep("1").one("KEEP_FAILED")[0])
        self.assertEqual(1, len(self.p.ok("settle").of("SETTLE_FAILED")))
        for path in sorted(self.p.store.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        self.p.store.rmdir()
        self.assertEqual("NO_STORE:\n", self.pending("--summary").out)
        self.assertEqual("NO_STORE:\n", self.p.ok("settle").out)
        self.assertEqual(["1", "no_store"], self.keep("1").one("REFUSED"))
        self.assertFalse(self.p.store.exists())

    def test_malformed_calls(self):
        self.p.task("1")
        token = self.assessed("1")
        good = ["keep", "1", "--assessed", token, "--priority", "high", "--reasons",
                "edge_case", "--sure", "--depends-on", "facts"]
        for call in (("pending", "x"), ("pending", "--summary", "--questions"),
                     ("pending", "--run", "1"), ("pending", "--batch", "0"),
                     ("pending", "--batch", "3", "1"), ("settle", "1"),
                     good[:-2], [*good[:3], "pa1:x", *good[4:]], [*good[:-1], "user:"],
                     [*good, "--named", "2"], [*good, "--named", "2=Ready/urgent"]):
            proc = self.p.run(*call, stdin=stdin_of(PARTS))
            self.assertEqual((2, ""), (proc.returncode, proc.stdout), call)
            self.assertIn("aitask_priority.sh:", proc.stderr)
        self.assertEqual(2, self.p.run(*good, stdin="just text\n").returncode)
        self.assertEqual(2, self.p.run(*good, stdin="WHY: a\nWHY: b\n").returncode)


class QueueTests(Case):

    def created(self, *tids, start=0):
        for n, tid in enumerate(tids):
            self.p.task(tid, created_at=f"2026-01-{1 + (start + n) // 24:02d} "
                                        f"{(start + n) % 24:02d}:00")

    def batch(self, *args):
        got = self.pending("--batch", "10", *args)
        left = dict(f.split("=") for f in got.one("REMAINING"))
        return got.of("ASSESS"), {k: int(v) for k, v in left.items()}

    def test_25_follow_ups_take_three_passes_oldest_first(self):
        tids = [str(n) for n in range(100, 125)]
        # Created in another order than their numbers.
        order = tids[12:] + tids[:12]
        self.created(*order)
        self.p.banner("9", ", ".join(f"t{t}" for t in tids))
        seen = []
        for number, left in ((10, 15), (10, 5), (5, 0)):
            chosen, remaining = self.batch()
            self.assertEqual({"unassessed": left, "outdated": 0}, remaining)
            self.assertEqual(number, len(chosen))
            for tid, kind, run, title in chosen:
                self.assertEqual(("new", "9", "foo"), (kind, run, title))
                self.kept(tid)
                seen.append(tid)
        self.assertEqual(order, seen)
        self.assertEqual(([], {"unassessed": 0, "outdated": 0}), self.batch())
        self.assertEqual((25, 0), (self.summary()["waiting"], self.summary()["unassessed"]))

    def test_new_arrivals_queue_behind(self):
        self.created(*(str(n) for n in range(100, 112)))
        self.p.banner("9", ", ".join(f"t{n}" for n in range(100, 112)))
        first = [c[0] for c in self.batch()[0]]
        self.created("7", start=30)
        self.p.banner("8", "t7")
        self.assertEqual(first, [c[0] for c in self.batch()[0]])
        for tid in first:
            self.kept(tid)
        self.assertEqual(["110", "111", "7"], [c[0] for c in self.batch()[0]])

    def test_neither_kind_starves_the_other(self):
        new = [str(n) for n in range(200, 225)]
        old = [str(n) for n in range(300, 312)]
        self.created(*new, *old)
        self.p.banner("9", ", ".join(f"t{t}" for t in new))
        self.p.banner("8", ", ".join(f"t{t}" for t in old))
        for tid in old:
            self.kept(tid)
            self.edit(tid, "Make the widget faster.", "Make the widget slower.")
        chosen, remaining = self.batch()
        self.assertEqual(["new", "outdated"] * 5, [c[1] for c in chosen])
        self.assertEqual([t for pair in zip(new, old) for t in pair][:10],
                         [c[0] for c in chosen])
        self.assertEqual({"unassessed": 20, "outdated": 7}, remaining)
        # Unused places go to the other kind.
        got = self.pending("--batch", "40").of("ASSESS")
        self.assertEqual((25, 12), (sum(c[1] == "new" for c in got),
                                    sum(c[1] == "outdated" for c in got)))
        # One that was assessed again leaves the queue; one that failed is skipped.
        self.kept(old[0])
        chosen, remaining = self.batch("--skip", f"{new[0]},t{new[1]}")
        self.assertEqual([new[2], old[1]], [c[0] for c in chosen[:2]])
        self.assertEqual({"unassessed": 20, "outdated": 6}, remaining)

    def test_only_the_new_ones_of_the_named_runs(self):
        self.created("1", "2", "3", "4")
        self.p.banner("9", "t1, t2")
        self.p.banner("8", "t3, t2")
        self.p.banner("7", "t4")
        self.assertEqual(["1", "2"], [c[0] for c in self.batch("--run", "t9")[0]])
        self.assertEqual(["2", "3", "4"],
                         [c[0] for c in self.batch("--run", "8", "--run", "7")[0]])
        self.kept("1")
        self.edit("1", "faster", "slower")
        self.assertEqual((["2"], {"unassessed": 0, "outdated": 0}),
                         ([c[0] for c in self.batch("--run", "9")[0]],
                          self.batch("--run", "9")[1]))

    def test_one_question_per_task_in_the_sorted_order(self):
        levels = {"1": ("low", "high", True, "facts"),        # 4 off
                  "2": ("medium", "high", True, "facts"),     # 2 off
                  "3": ("high", "high", True, "facts"),       # 0 off
                  "4": ("medium", "low", False, "facts"),     # 2 off, unsure
                  "5": ("low", "medium-low", True, "user:focus"),   # 1 off
                  "6": ("high", "high", True, "user:focus")}  # 0 off
        for tid, (now, *_rest) in levels.items():
            self.p.task(tid, priority=now)
        self.p.banner("9", ", ".join(f"t{t}" for t in levels))
        for tid, (_now, level, sure, on) in levels.items():
            self.kept(tid, level, sure=sure, on=on)
        got = self.pending("--questions")
        self.assertEqual([["1", "1", "4", "low", "high"], ["2", "4", "2", "medium", "low"],
                          ["3", "2", "2", "medium", "high"],
                          ["4", "5", "1", "low", "medium-low"],
                          ["5", "6", "0", "high", "high"], ["6", "3", "0", "high", "high"]],
                         got.of("QUESTION"))
        self.assertEqual(got.of("QUESTION"), self.pending().of("QUESTION"))
        # `order` over the same tasks still groups them.
        lines = "".join(f"{t}|{level}|{'sure' if sure else 'unsure'}|{on}\n"
                        for t, (_n, level, sure, on) in levels.items())
        grouped = [f[1:] for f in self.p.ok("order", stdin=lines).of("NEXT")]
        self.assertIn(["user", "5,6"], grouped)
        self.assertIn(["batch", "1,2,3"], grouped)


class FreshnessTests(Case):
    """Each reason, with a control that shows the comparison is what finds it."""

    def setUp(self):
        super().setUp()
        self.p.task("1", depends="[2]")
        self.p.task("2", status="Implementing")
        self.p.task("3", priority="low")
        self.p.banner("9", "t1, t3")

    CHANGES = {
        "priority": ("priority: medium", "priority: low"),
        "description": ("Make the widget faster.", "Make the widget blue."),
        "depends": ("depends: [2]", "depends: [2, 3]"),
    }

    def test_edits_between_reading_and_keeping(self):
        for part, (old, new) in self.CHANGES.items():
            with self.subTest(part):
                token = self.assessed("1")
                self.edit("1", old, new)
                self.assertEqual(["1", part], self.keep("1", token=token).one("CHANGED"))
                self.assertIsNone(self.question("1"))
                self.edit("1", new, old)

    def test_edits_after_keeping(self):
        self.kept("1")
        for part, (old, new) in self.CHANGES.items():
            with self.subTest(part):
                self.assertEqual("WAITING", self.state("1")[0])
                self.edit("1", old, new)
                self.assertEqual(["OUTDATED", part], self.state("1")[:2])
                self.assertEqual({"waiting": 0, "outdated": 1},
                                 {k: self.summary()[k] for k in ("waiting", "outdated")})
                self.edit("1", new, old)

    def test_the_shown_token_alone_would_miss_the_dependencies(self):
        with self.inside():
            before = pa.find_task("1")[0]
            self.edit("1", *self.CHANGES["depends"])
            after = pa.find_task("1")[0]
        self.assertEqual(pa.shown_token(before), pa.shown_token(after))
        self.assertNotEqual(pa.assessed_token(before), pa.assessed_token(after))

    def test_a_task_that_influenced_the_recommendation(self):
        for part, (old, new) in {"status": ("status: Implementing", "status: Ready"),
                                 "level": ("priority: medium", "priority: high")}.items():
            with self.subTest(part):
                self.edit("2", old, new)
                got = self.keep("1", named="2=Implementing/medium/assumed")
                self.assertEqual(["1", "named:2"], got.one("CHANGED"))
                self.edit("2", new, old)
                self.kept("1", named="2=Implementing/medium/assumed")
                self.edit("2", old, new)
                self.assertEqual(["OUTDATED", "named:2"], self.state("1")[:2])
                self.edit("2", new, old)
        self.kept("1", named="2=Implementing/medium/assumed")
        self.edit("2", "priority: medium\n",
                  f"priority: medium\npriority_verified_at: {base.ago(0)}\n")
        self.assertEqual(["OUTDATED", "named:2"], self.state("1")[:2])
        self.p.path("2").unlink()
        self.assertEqual(["OUTDATED", "named:2"], self.state("1")[:2])

    def test_the_status_words_of_facts_and_context(self):
        self.p.task("4", archived=True)
        self.p.task("5", archived=True, archived_reason="superseded")
        self.p.task("6", status="Done")
        same = ["2=Implementing/medium", "3=Ready/low", "4=archived/medium",
                "4=finished/medium", "4=Done/medium", "5=superseded/medium",
                "5=archived/medium", "6=Done/medium", "6=finished/medium"]
        for named in same:
            self.assertEqual([], self.keep("1", named=named + "/assumed").of("CHANGED"), named)
        for named in ("2=Ready/medium", "2=finished/medium", "4=Ready/medium",
                      "4=archived/low", "7=Ready/medium"):
            self.assertEqual("named:" + named[0],
                             self.keep("1", named=named + "/assumed").one("CHANGED")[1])
        proc = self.p.run("keep", "1", "--assessed", self.assessed("1"), "--priority",
                          "high", "--reasons", "edge_case", "--sure", "--depends-on",
                          "facts", "--named", "2=runnig/medium/assumed", stdin=stdin_of(PARTS))
        self.assertEqual(2, proc.returncode)
        # What the two verbs print is what `keep` takes.
        printed = {f[1]: "/".join(f[2:5]) for f in self.p.ok("facts", "1").of("DEPENDS_ON")}
        self.kept("1", named=f"2={printed['2']}")

    def test_an_influence_confirmed_at_the_same_level_while_assessing(self):
        token, shown = self.assessed("1"), "2=Implementing/medium"
        self.edit("2", "priority: medium\n",
                  f"priority: medium\npriority_verified_at: {base.ago(0)}\n")
        got = self.keep("1", token=token, named=f"{shown}/assumed")
        self.assertEqual(["1", "named:2"], got.one("CHANGED"))
        self.assertIsNone(self.question("1"))
        self.kept("1", token=token, named=f"{shown}/verified")
        self.assertEqual("WAITING", self.state("1")[0])
        for named in (shown, f"{shown}/confirmed"):
            proc = self.p.run("keep", "1", "--assessed", token, "--priority", "high",
                              "--reasons", "edge_case", "--sure", "--depends-on", "facts",
                              "--named", named, stdin=stdin_of(PARTS))
            self.assertEqual(2, proc.returncode, named)

    def test_seven_days(self):
        self.kept("1")
        at = datetime.strptime(self.pending("1").one("WAITING")[2], "%Y-%m-%d %H:%M")
        with self.inside():
            for later, state in ((timedelta(days=7), "waiting"),
                                 (timedelta(days=7, minutes=1), "outdated")):
                one = pp.survey(now=at + later).followups["1"]
                self.assertEqual(state, one.state)
        self.assertEqual(["age"], one.why)

    def test_what_does_not_change_the_question(self):
        self.kept("1")
        self.edit("1", "- [ ] measure", "- [x] measure")
        self.edit("1", "updated_at: ", "updated_at: 2027-01-01 10:00 #")
        with open(self.p.path("1"), "a") as fh:
            fh.write("\n## Gate Runs\n\n> **✅ gate:plan_approved** run=x status=pass\n")
        self.assertEqual("WAITING", self.state("1")[0])

    def test_a_damaged_passage_is_out_of_date(self):
        self.kept("1")
        entry = st.load_todo_for_read(str(self.p.store)).contexts[self.question("1").num]
        path = self.p.store / dict(entry.sources)["capture"].split("#")[0]
        text = path.read_text()
        for bad in (text.replace("level=high", "level=urgent"), text + "extra=1\n",
                    text.replace("scope=", "sc="), "", text.rstrip("\n")):
            path.write_text(bad)
            self.assertEqual(["OUTDATED", "unreadable"], self.state("1")[:2])
        path.unlink()
        self.assertEqual(["OUTDATED", "unreadable"], self.state("1")[:2])
        self.kept("1")
        self.assertEqual("WAITING", self.state("1")[0])

    def test_a_damaged_passage_beside_a_confirmed_priority(self):
        """Nobody can tell whether the confirmation is newer than the assessment."""
        self.p.task("4")
        self.p.banner("8", "t4")
        for tid in "134":
            self.kept(tid)
        for tid in "13":
            entry = st.load_todo_for_read(str(self.p.store)).contexts[self.question(tid).num]
            (self.p.store / dict(entry.sources)["capture"].split("#")[0]).write_text("")
        self.assertEqual(["OUTDATED", "unreadable"], self.state("1")[:2])
        self.edit("1", "priority: medium\n",
                  f"priority: medium\npriority_verified_at: {base.ago(0)}\n")
        self.assertEqual(["UNCHECKED", "decision_unknown"], self.state("1")[:2])
        self.assertEqual(1, self.summary()["unchecked"])
        self.assertEqual(["4"], [f[1] for f in self.pending("--questions").of("QUESTION")])
        self.assertNotIn("1", self.pending("--batch", "10").ids("ASSESS"))
        self.assertEqual("0", self.p.ok("settle").one("SETTLED_ALL")[0])
        self.assertEqual("open", self.question("1").state)
        # Unchanged: a damaged one that nobody confirmed, and a confirmed task without a
        # question.
        self.assertEqual(["OUTDATED", "unreadable"], self.state("3")[:2])
        self.p.task("5", **base.verified("low"))
        self.assertEqual("SETTLED", self.state("5")[0])
        # Picked: over, whatever the passage says.
        self.edit("1", "status: Ready", "status: Implementing")
        self.assertEqual(["SETTLED", "picked"], self.state("1")[:2])

    def test_a_task_only_mentioned_in_the_text_is_not_watched(self):
        """Why the instructions ask for it in `--named`."""
        parts = {**PARTS, "UNCHECKED": "whether t2 makes this needless",
                 "OTHER:low": "once t2 is finished"}
        self.kept("1", parts=parts)
        self.kept("3", parts=parts, named="2=Implementing/medium/assumed")
        self.edit("2", "status: Implementing", "status: Done")
        self.assertEqual("WAITING", self.state("1")[0])
        self.assertEqual(["OUTDATED", "named:2"], self.state("3")[:2])

    def test_only_the_bytes_that_were_stored_are_used(self):
        """A changed passage that still parses, and the intact one of another task."""
        self.kept("1", "high")
        store = st.load_todo_for_read(str(self.p.store))
        entry = store.contexts[self.question("1").num]
        path = self.p.store / dict(entry.sources)["capture"].split("#")[0]
        path.write_text(path.read_text().replace("level=high", "level=low"))
        self.assertIsNotNone(pp.parse(path.read_text()), "it is a well-formed assessment")
        self.assertEqual(["OUTDATED", "unreadable"], self.state("1")[:2])
        self.assertEqual([], self.pending("--questions").of("QUESTION"))
        self.assertIn(["1", "outdated"], [f[:2] for f in self.pending("--batch", "5").of("ASSESS")])
        self.kept("1", "medium")
        self.assertEqual("WAITING", self.state("1")[0])

        self.kept("3", "low")
        other = st.load_todo_for_read(str(self.p.store)).contexts[self.question("3").num]
        item = self.question("1")
        self.wr("priority-apply", "--ref", "priority:t1", "--expect-rev", item.rev,
                "--title", item.title, "--context-file", "-",
                text="\n".join(other.body_lines()) + "\n")
        self.assertEqual(["OUTDATED", "unreadable"], self.state("1")[:2])
        self.assertEqual("WAITING", self.state("3")[0])

    def test_every_comparison_is_needed(self):
        """With one comparison removed, its own case above goes unnoticed."""
        self.kept("1", named="2=Implementing/medium/assumed")
        with self.inside():
            question = pp.survey().followups["1"].question
            for part, (old, new) in self.CHANGES.items():
                self.edit("1", old, new)
                task = pa.find_task("1")[0]
                self.assertEqual([part], pp.out_of_date(question, task))
                with mock.patch.object(pp, "changed_parts", lambda *a: []):
                    self.assertEqual([], pp.out_of_date(question, task))
                self.edit("1", new, old)
            self.edit("2", "status: Implementing", "status: Ready")
            task = pa.find_task("1")[0]
            self.assertEqual(["named:2"], pp.out_of_date(question, task))
            blind = pp.Question(**{**vars(question), "named": ()})
            self.assertEqual([], pp.out_of_date(blind, task))


class HandOverTests(Case):

    def setUp(self):
        super().setUp()
        self.p.task("1")
        self.p.task("2", archived=True, **base.verified("low", days=3))
        self.p.banner("9", "t1")

    def test_another_conversation_gets_everything(self):
        parts = {**PARTS, "WHY": "50% of users | everyone = all, on\n  two lines",
                 "OTHER:medium": "if nobody syncs this month",
                 "OTHER:low": "if it is replaced"}
        before = self.p.path("1").read_bytes()
        self.kept("1", "medium-high", sure=False, on="user:sync", parts=parts,
                  named="2=finished/low/verified")
        got = self.pending("1")
        stored = {f[1]: f[2] for f in got.of("STORED")}
        self.assertEqual({
            "recommended": "medium-high", "reasons": "edge_case,user_facing",
            "explanation": "50% of users | everyone = all, on two lines",
            "certainty": "unsure", "depends_on": "user:sync", "scope": PARTS["SCOPE"],
            "unchecked": PARTS["UNCHECKED"], "text": PARTS["TEXT"], "duplicate": "none",
            "other:medium": "if nobody syncs this month", "other:low": "if it is replaced",
        }, stored)
        influenced = got.one("INFLUENCED")
        self.assertEqual(["1", "2", "closed", "low"], influenced[:4])
        self.assertRegex(influenced[4], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertEqual("foo", influenced[5])
        waiting = got.one("WAITING")
        self.assertEqual("foo", waiting[-1])
        self.assertRegex(waiting[2], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        # The level and the token to save with are read again.
        self.assertEqual("medium", self.p.ok("facts", "1").one("CURRENT")[1])
        self.assertEqual(before, self.p.path("1").read_bytes(), "no task file is touched")

    def test_every_part_is_required(self):
        for name in PARTS:
            for parts in ({k: v for k, v in PARTS.items() if k != name},
                          {**PARTS, name: "  "}):
                got = self.keep("1", parts=parts).one("REFUSED")
                self.assertIn(f"missing: {name}", got[1])
        self.assertIn("OTHER:low", self.keep("1", parts={**PARTS, "OTHER:low": ""})
                      .one("REFUSED")[1])
        self.assertIn("unknown level", self.keep("1", "urgent").one("REFUSED")[1])
        self.assertIn("unknown level", self.keep(
            "1", parts={**PARTS, "OTHER:urgent": "x"}).one("REFUSED")[1])
        self.assertEqual(1, len(self.keep("1", parts={**PARTS, "WHY": "x" * 501})
                                .of("REFUSED")))
        self.assertIsNone(self.question("1"))

    def test_the_item(self):
        num = self.add("t1", captures=[self.passage("c1", CREATED_LINE.format(1))])
        self.kept("1")
        item = self.question("1")
        self.assertEqual(("question", "open", "next", "agent", ""),
                         (item.kind, item.state, item.group, item.derived, item.outcome))
        self.assertEqual("How much does t1 matter? Recommended: high (now medium)",
                         item.title)
        self.assertEqual([num], st.load_todo_for_read(str(self.p.store))
                         .contexts[item.num].related)
        # Assessed again: the same item, the same place in the list.
        self.kept("1", "low")
        self.assertEqual((item.num, "How much does t1 matter? Recommended: low (now medium)"),
                         (self.question("1").num, self.question("1").title))
        self.wr("dismiss", f"c{item.num}")
        self.assertEqual(["1", "dismissed"], self.keep("1").one("REFUSED"))
        self.assertEqual(0, sum(self.summary().values()))

    def test_somebody_else_writes_the_item_meanwhile(self):
        self.kept("1")
        item = self.question("1")
        real = pp.Store.run
        calls = []

        def run(store, args, stdin=b""):
            if args[0] == "priority-apply" and not calls:
                calls.append(1)
                self.wr("set-state", f"c{item.num}", "open", "--outcome", "refreshed")
            return real(store, args, stdin)

        with self.inside(), mock.patch.object(pp.Store, "run", run):
            task = pa.find_task("1")[0]
            question = pp.survey().followups["1"].question
            with contextlib.redirect_stdout(None):
                pp._store_question(task, pp.Question(**{**vars(question), "level": "low"}))
        self.assertEqual([1], calls)
        self.assertIn("Recommended: low", self.question("1").title)
        self.assertEqual("", self.question("1").outcome)


class SettleTests(Case):

    def setUp(self):
        super().setUp()
        for tid in "123456":
            self.p.task(tid)
        self.p.banner("9", "t1, t2, t3, t4, t5, t6")
        self.nums = {}
        for tid in "123456":
            if tid == "6":
                self.item6 = self.add("t6")
            self.kept(tid)
            self.nums[tid] = self.question(tid).num

    def test_every_way_to_be_over(self):
        self.edit("1", "status: Ready", "status: Implementing")
        self.p.path("2").unlink()
        self.p.task("2", archived=True, archived_reason="obsolete")
        self.edit("3", "status: Ready", "status: Folded")
        self.p.task("4", **base.verified("low"))
        self.wr("dismiss", f"c{self.item6}")
        got = {f[0]: f[1] for f in self.pending().of("SETTLED")}
        self.assertEqual({"1", "2", "3", "4", "6"}, set(got))
        self.assertEqual(("picked", "obsolete", "merged into another task",
                          "the follow-up was dismissed"),
                         (got["1"], got["2"], got["3"], got["6"]))
        self.assertRegex(got["4"], r"^decided: low, confirmed \d{4}-")
        self.assertEqual({"settled": 5, "waiting": 1, "unassessed": 0},
                         {k: self.summary()[k] for k in ("settled", "waiting", "unassessed")})
        done = self.p.ok("settle")
        self.assertEqual({"1", "2", "3", "4", "6"}, set(done.ids("CLOSED")))
        self.assertEqual("5", done.one("SETTLED_ALL")[0])
        items = self.items()
        self.assertEqual({t: "open" if t == "5" else "done" for t in self.nums},
                         {t: items[n].state for t, n in self.nums.items()})
        self.assertEqual("picked", items[self.nums["1"]].outcome)
        self.assertEqual("0", self.p.ok("settle").one("SETTLED_ALL")[0])
        # Released: up for assessment again, in the same item.
        self.edit("1", "status: Implementing", "status: Ready")
        self.assertEqual("UNASSESSED", self.state("1")[0])
        self.kept("1")
        self.assertEqual((self.nums["1"], "open"),
                         (self.question("1").num, self.question("1").state))

    def test_only_a_new_decision_marker_closes_a_question(self):
        """A confirmation date beside the marker the assessment had is an edit of the
        file, not a decision: the question goes out of date and can be asked again."""
        changed_at = "priority_changed_at: 1798132327416-5bbc49ea\n"
        self.edit("2", "priority: medium\n", "priority: medium\n" + changed_at)
        self.kept("2")
        for tid in "12":                # without a marker, and with one
            with self.subTest(tid):
                self.edit(tid, "priority: medium\n",
                          f"priority: medium\npriority_verified_at: {base.ago(0)}\n")
                self.assertEqual(["OUTDATED", "priority"], self.state(tid)[:2])
                self.assertEqual("0", self.p.ok("settle").one("SETTLED_ALL")[0])
                self.assertEqual("open", self.question(tid).state)
                self.kept(tid)
                self.assertEqual("WAITING", self.state(tid)[0])
        self.edit("1", "priority: medium\n", "priority: medium\n" + changed_at)
        self.edit("2", "416-5bbc49ea", "417-5bbc49ea")
        self.assertEqual({"1", "2"}, set(self.p.ok("settle").ids("CLOSED")))
        self.assertEqual(["2", "verified"], self.keep("2").one("REFUSED"))

    def test_only_what_was_closed_is_counted(self):
        for tid in "12":
            self.edit(tid, "status: Ready", "status: Implementing")
        real, calls = pp.Store.run, []

        def run(store, args, stdin=b""):
            if args[0] == "set-state" and not calls:
                calls.append(1)
                self.wr("set-state", f"c{self.nums['1']}", "open", "--outcome", "refreshed")
            return real(store, args, stdin)

        out = io.StringIO()
        with self.inside(), mock.patch.object(pp.Store, "run", run), \
                contextlib.redirect_stdout(out):
            pp.cmd_settle(None)
        lines = out.getvalue().splitlines()
        self.assertIn("NOT_CLOSED:1|stale", lines)
        self.assertEqual("SETTLED_ALL:1", lines[-1])
        self.assertEqual("open", self.question("1").state)
        self.assertEqual("1", self.p.ok("settle").one("SETTLED_ALL")[0])

    def test_a_task_turned_into_a_manual_check_is_not_asked(self):
        self.edit("1", "issue_type: bug", "issue_type: manual_verification")
        self.assertEqual(["SETTLED", "a manual verification task"], self.state("1")[:2])
        self.assertNotIn("1", [f[1] for f in self.pending("--questions").of("QUESTION")])
        self.assertEqual(["1"], self.p.ok("settle").ids("CLOSED"))
        self.assertEqual("done", self.question("1").state)
        self.assertNotIn("1", self.pending().ids("UNASSESSED"))

    def test_dismissed_between_ordering_and_asking(self):
        """The check directly before the question says to leave it out, and why."""
        order = [f[1] for f in self.pending("--questions").of("QUESTION")]
        self.assertIn("1", order)
        self.assertEqual("WAITING", self.state("1")[0])
        self.wr("dismiss", f"c{self.nums['1']}")
        self.wr("dismiss", f"c{self.item6}")
        self.assertEqual(["SETTLED", "the question was dismissed"], self.state("1")[:2])
        self.assertEqual(["SETTLED", "the follow-up was dismissed"], self.state("6")[:2])
        self.p.ok("settle")
        self.assertEqual("dismissed", self.question("1").state)
        self.assertEqual(["SETTLED", "the follow-up was dismissed"], self.state("6")[:2])
        self.assertEqual([t for t in order if t not in "16"],
                         [f[1] for f in self.pending("--questions").of("QUESTION")])
        self.assertEqual({"settled": 0, "unassessed": 0},
                         {k: self.summary()[k] for k in ("settled", "unassessed")})
        # Somebody who names the task can still have it assessed: nothing is refused
        # before `keep`, and a standalone run does not call that.
        self.assertEqual(["1"], self.p.ok("facts", "1").ids("ASSESSED"))
        self.assertEqual([["1", "dismissed"]], self.keep("1").of("REFUSED"))

    def test_an_agents_change_makes_it_outdated_not_decided(self):
        self.edit("1", "priority: medium\n",
                  "priority: high\npriority_changed_at: 1798132327417-5bbc49eb\n")
        self.assertEqual(["OUTDATED", "priority"], self.state("1")[:2])

    def test_an_unreadable_task_settles_nothing(self):
        self.p.path("1").write_text("no frontmatter\n")
        self.assertEqual(["UNCHECKED", "task_unreadable"], self.state("1")[:2])
        self.p.ok("settle")
        self.assertEqual("open", self.question("1").state)

    def test_a_reused_child_number_is_another_task(self):
        self.p.task("7_1")
        self.p.banner("7", "t7_1")
        self.kept("7_1")
        self.p.task("7_1", created_at="2026-05-05 05:05")
        self.assertEqual(["OUTDATED", "priority"], self.state("7_1")[:2])


class RefreshTests(Case):
    GIT = True

    def refresh(self) -> dict:
        """{task id: outcome part of its REFRESH_ITEM line}"""
        proc = subprocess.run(
            [str(REPO / ".aitask-scripts" / "aitask_sitrep_refresh.sh"), "--root",
             str(self.p.root)], capture_output=True, text=True, cwd=self.p.root,
            env={k: v for k, v in os.environ.items() if k != "AITASK_SITREP_DIR"})
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        by_num = {f"c{i.num}": i.ref.removeprefix("priority:t")
                  for i in self.items().values() if i.ref.startswith("priority:")}
        rows = [ln.split(":", 1)[1].split("|") for ln in proc.stdout.splitlines()
                if ln.startswith("REFRESH_ITEM:")]
        return {by_num[r[0]]: r[2:] for r in rows if r[0] in by_num}

    def test_refresh_closes_marks_and_leaves_alone(self):
        for tid in (*"123456789", "10"):
            self.p.task(tid)
        self.p.banner("9", "t1, t2, t3, t4, t5, t6")
        before = {i.num for i in self.items().values()}
        self.refresh()
        self.assertEqual(before, {i.num for i in self.items().values()},
                         "refresh creates no question")
        self.assertEqual(6, self.summary()["unassessed"])
        for tid in "12345":
            self.kept(tid, named="6=Ready/medium/assumed" if tid == "5" else "")
        self.edit("1", "status: Ready", "status: Implementing")
        self.edit("2", "faster", "slower")
        self.p.path("3").write_text("no frontmatter\n")
        self.edit("6", "status: Ready", "status: Editing")
        for tid in ("7", "8", "9", "10"):
            self.kept(tid)
        self.edit("7", "issue_type: bug", "issue_type: manual_verification")
        for tid in ("9", "10"):
            self.edit(tid, "priority: medium\n",
                      f"priority: medium\npriority_verified_at: {base.ago(0)}\n")
        entry = st.load_todo_for_read(str(self.p.store)).contexts[self.question("10").num]
        (self.p.store / dict(entry.sources)["capture"].split("#")[0]).unlink()
        entry = st.load_todo_for_read(str(self.p.store)).contexts[self.question("8").num]
        passage = self.p.store / dict(entry.sources)["capture"].split("#")[0]
        passage.write_text(passage.read_text().replace("level=high", "level=low"))
        third, tenth = self.question("3"), self.question("10")
        got = self.refresh()
        self.assertEqual(["open->done", "applied", "picked"], got["1"])
        self.assertEqual("out of date: its description changed", got["2"][-1])
        self.assertEqual(["open->done", "applied", "a manual verification task"], got["7"])
        self.assertEqual("out of date: the stored assessment cannot be read", got["8"][-1])
        self.assertEqual("out of date: its priority changed", got["9"][-1])
        self.assertEqual("open", self.question("9").state)
        self.assertEqual("unverified", got["3"][1])
        self.assertEqual("unverified", got["10"][1])
        self.assertEqual((third, tenth), (self.question("3"), self.question("10")),
                         "nothing was written")
        self.assertEqual("", got["4"][-1])
        self.assertEqual("out of date: t6 changed", got["5"][-1])
        self.assertEqual(("open", "out of date: its description changed"),
                         (self.question("2").state, self.question("2").outcome))
        # Assessed again: the mark is gone at once, and stays gone.
        self.kept("2")
        self.assertEqual("", self.question("2").outcome)
        self.assertEqual("", self.refresh()["2"][-1])


class SavedElsewhereTests(Case):
    """With the real `save`: the level kept, in the same minute."""
    GIT = True

    def setUp(self):
        super().setUp()
        for tid in "12":
            self.p.task(tid, depends="[3]" if tid == "2" else "[]")
        self.p.task("3", status="Implementing")
        base.data_git(self.p.root, "add", "-A")
        base.data_git(self.p.root, "commit", "-qm", "tasks")
        self.p.banner("9", "t1, t2")

    def save(self, tid, level="medium", token=None):
        return self.p.ok("save", tid, "--shown",
                         token or self.p.ok("facts", tid).one("SHOWN")[1],
                         "--priority", level, "--reasons", "edge_case", stdin=base.WHY)

    def test_decided_after_and_before_the_question_existed(self):
        self.kept("1")
        self.assertEqual("1", self.save("1").one("SAVED")[0])
        self.assertEqual("SETTLED", self.state("1")[0])
        self.save("2")
        self.assertEqual(["2", "verified"], self.keep("2").one("REFUSED"))
        self.assertEqual(0, self.summary()["unassessed"])

    def test_a_blocker_finishes_between_two_questions(self):
        """The standalone `/aitask-priority`: both questions come from stored
        assessments, and the first is answered before the second is asked."""
        self.kept("1")
        self.kept("2", named="3=Implementing/medium/assumed")
        tokens = {t: self.p.ok("facts", t).one("SHOWN")[1] for t in "12"}
        self.assertEqual(["1", "2"], self.pending("1", "2").ids("WAITING"))
        self.assertEqual("1", self.save("1", token=tokens["1"]).one("SAVED")[0])
        self.edit("3", "status: Implementing", "status: Done")
        got = self.pending("2").one("OUTDATED")
        self.assertEqual(["2", "named:3"], got[:2])
        # Control: nothing else would have caught it. The save is still accepted.
        self.assertEqual("2", self.save("2", token=tokens["2"]).one("SAVED")[0])

    def test_confirmed_and_damaged_between_two_questions(self):
        """The check before the second question gets the one answer that the shared
        procedure leaves out instead of assessing it again."""
        self.kept("1")
        self.kept("2")
        self.assertEqual(["1", "2"], self.pending("1", "2").ids("WAITING"))
        self.save("1")
        self.save("2")
        entry = st.load_todo_for_read(str(self.p.store)).contexts[self.question("2").num]
        (self.p.store / dict(entry.sources)["capture"].split("#")[0]).write_text("")
        self.assertEqual("SETTLED", self.state("1")[0])
        self.assertEqual(["UNCHECKED", "decision_unknown"], self.state("2")[:2])
        self.assertEqual([], self.pending("--questions").of("QUESTION"))
        rules = (REPO / ".claude/skills/aitask-priority/ask-and-save.md").read_text()
        rules = rules[rules.index("- `WAITING:` → it holds"):]
        rules = rules[:rules.index("\n\n")].split("\n- ")
        mine = [n for n, rule in enumerate(rules) if "|decision_unknown|" in rule]
        fallback = [n for n, rule in enumerate(rules) if rule.startswith("anything else")]
        self.assertEqual((1, 1), (len(mine), len(fallback)))
        self.assertLess(mine[0], fallback[0], "the exception comes before the general rule")
        rule = " ".join(rules[mine[0]].split())
        for part in ("leave the task out", "Do not assess it again", "do not ask",
                     "reads confirmed"):
            self.assertIn(part, rule)

    def test_one_member_of_a_question_about_several(self):
        self.p.task("4")
        self.p.banner("8", "t4")
        base.data_git(self.p.root, "add", "-A")
        base.data_git(self.p.root, "commit", "-qm", "more")
        for on in ("facts", "user:focus"):
            with self.subTest(on):
                for tid in ("1", "2", "4"):
                    self.kept(tid, on=on)
                line = "{}|high|sure|%s\n" % on
                kind = "user" if on != "facts" else "batch"
                order = self.p.ok("order", stdin="".join(map(line.format, ("1", "2", "4"))))
                self.assertEqual([["1", kind, "1,2,4"]], order.of("NEXT"))
                self.edit("2", "depends: [3]", "depends: []")
                got = self.pending("1", "2", "4")
                self.assertEqual(["1", "4"], got.ids("WAITING"))
                self.assertEqual(["2", "depends"], got.one("OUTDATED")[:2])
                again = self.p.ok("order", stdin="2|low|unsure|facts\n" + "".join(
                    map(line.format, ("1", "4"))))
                self.assertEqual([["1", "ask", "2"], ["2", kind, "1,4"]], again.of("NEXT"))
                self.edit("2", "depends: []", "depends: [3]")
        # And one settled elsewhere.
        self.save("4")
        got = self.pending("1", "2", "4")
        self.assertEqual((["1", "2"], ["4"]), (got.ids("WAITING"), got.ids("SETTLED")))
        # Still so once the refresh has closed its question.
        self.p.ok("settle")
        self.assertEqual("SETTLED", self.state("4")[0])


class SkillTextTests(Case):
    """The commands the skill texts name, run as they stand there."""
    SKILLS = REPO / ".claude" / "skills"

    def text(self, name) -> str:
        return (self.SKILLS / name).read_text(encoding="utf-8")

    def test_the_command_of_what_now_reports_before_any_question(self):
        section = self.text("aitask-sitrep/SKILL.md.j2").split("### `>n`")[1].split("\n### ")[0]
        commands = [ln.split() for ln in section.splitlines() if "aitask_priority.sh" in ln]
        self.assertEqual(1, len(commands))
        for tid in "123":
            self.p.task(tid)
        self.p.banner("9", "t1, t2, t3")
        self.assertFalse([i for i in self.items().values() if i.ref.startswith("priority:")])
        self.assertEqual(["unassessed=3", "outdated=0", "waiting=0"],
                         self.p.ok(*commands[0][1:]).one("SUMMARY")[:3])
        for name in ("unassessed", "outdated", "waiting", "unchecked", "NO_STORE:",
                     "SUMMARY_FAILED:"):
            self.assertIn(name, section)

    def test_priority_questions_alone_do_not_ask_for_directions(self):
        """The list `>n` reads when nothing but a priority question is open."""
        self.wr("set-state", "c1", "done")
        self.p.task("1")
        self.p.banner("9", "t1")
        self.kept("1")
        self.assertEqual(["NO_DIRECTIONS", "UNASSIGNED:0|"],
                         self.wr("directions").splitlines())
        self.assertIn("|question|", self.wr("list"))
        section = self.text("aitask-sitrep/SKILL.md.j2").split("### `>n`")[1].split("\n### ")[0]
        tier = " ".join(section.split("*Directions.*")[1].split("- rev `-`")[0].split())
        self.assertTrue(tier.startswith("`UNASSIGNED:<n>` with n above 0 → a bare `>d`. "
                                        "With `UNASSIGNED:0` there is nothing to group, "
                                        "also when it says `NO_DIRECTIONS`"), tier)

    def test_the_keep_example_is_accepted_as_written(self):
        self.p.task("1")
        self.p.task("2", status="Implementing")
        self.p.banner("9", "t1")
        text = self.text("aitask-sitrep/priority-questions.md")
        block = text[text.index("       ./.aitask-scripts/aitask_priority.sh keep"):]
        block = block[:block.index("       KEEP\n") + len("       KEEP\n")]
        block = "".join(ln[7:] + "\n" for ln in block.splitlines())
        for old, new in {"<id> --assessed": "1 --assessed",
                         "<ASSESSED token>": self.assessed("1"),
                         "--priority <level>": "--priority high",
                         "<kind,kind>": "user_facing,edge_case",
                         "--sure|--unsure": "--unsure", "facts|user:<key>": "user:sync",
                         "[--named <id>=<status>/<level>/<state>,...]":
                             "--named 2=Implementing/medium/assumed",
                         "OTHER:<level>": "OTHER:low"}.items():
            self.assertIn(old, block)
            block = block.replace(old, new)
        proc = subprocess.run(["bash", "-c", block.replace(
            "./.aitask-scripts/", f"{REPO}/.aitask-scripts/")], cwd=self.p.root, text=True,
            capture_output=True, env={**os.environ, "AITASK_SITREP_DIR": str(self.p.store)})
        self.assertTrue(proc.stdout.startswith("KEPT:1|c"), proc.stdout + proc.stderr)
        self.assertEqual("<why it looks like a duplicate or no longer needed, or none>",
                         {f[1]: f[2] for f in self.pending("1").of("STORED")}["duplicate"])

    def test_both_texts_ask_for_every_task_an_assessment_rests_on(self):
        for name, words in {"aitask-priority/assess.md":
                            ("every task you can identify whose status could change",
                             "only beside another level or among what you could not check"),
                            "aitask-sitrep/priority-questions.md":
                            ("every task whose status could change the recommendation",
                             "`OTHER:`", "`UNCHECKED:`", "when you mention it only there")
                            }.items():
            text = " ".join(self.text(name).split())
            for part in words:
                self.assertIn(part, text)

    def test_every_answer_and_stored_field_is_explained(self):
        texts = "".join(self.text(n) for n in (
            "aitask-sitrep/priority-questions.md", "aitask-priority/assess.md",
            "aitask-priority/ask-and-save.md"))
        source = (REPO / ".aitask-scripts/lib/priority_pending.py").read_text()
        keys = set(base.re.findall(r'emit\(\s*"([A-Z_]+)"', source)) | {
            s.upper() for s in pp.STATES}
        self.assertGreater(len(keys), 15)
        self.assertEqual([], sorted(k for k in keys if f"`{k}:" not in texts))
        self.p.task("1")
        self.p.banner("9", "t1")
        self.kept("1", parts={**PARTS, "OTHER:low": "if rare"})
        for field in {f[1].split(":")[0] for f in self.pending("1").of("STORED")}:
            self.assertRegex(self.text("aitask-priority/assess.md"), f"`{field}[:`]")
        for marker in ("{{", "{%", "{#"):
            self.assertNotIn(marker, texts)


if __name__ == "__main__":
    unittest.main()
