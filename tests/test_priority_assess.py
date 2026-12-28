#!/usr/bin/env python3
"""Tests for the priority-assessment helper and the skill that uses it.

Every behavioural case runs the public command (`aitask_priority.sh <verb>`) in a
scratch project. The save cases use a real branch-mode git repository and the real
`aitask_update.sh`.

Run: python3 -m pytest tests/test_priority_assess.py
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIB = REPO / ".aitask-scripts" / "lib"
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(REPO / "tests" / "lib"))

import plain_words_store as pws  # noqa: E402
import sitrep_todo as st  # noqa: E402
from priority_state import PRIORITY_REASONS  # noqa: E402
from task_levels import PRIORITY_LEVELS  # noqa: E402
from branch_mode_repo import data_git, head_files, make_branch_mode_repo  # noqa: E402

HELPER = REPO / ".aitask-scripts" / "aitask_priority.sh"
SKILL = REPO / ".claude" / "skills" / "aitask-priority"
CREATED = "2026-01-01 10:00"
BODY = "## Goal\n\nMake the widget faster.\n\n- [ ] measure\n- [ ] fix\n"
WHY = "Nobody has met this case yet."


def ago(days: float) -> str:
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")


def verified(level="high", days=1.0, why="It mattered.", reasons="user_facing") -> dict:
    return {"priority": level, "priority_changed_at": "1798132327416-5bbc49ea",
            "priority_reasons": f"[{reasons}]", "priority_explanation": f'"{why}"',
            "priority_verified_at": ago(days)}


class Project:
    def __init__(self, root: Path, *, git=False):
        self.root = root
        if git:
            make_branch_mode_repo(root, install_helper=False)
            shutil.rmtree(root / ".aitask-scripts")
            shutil.copy2(REPO / "ait", root / "ait")
        else:
            (root / "aitasks" / "metadata").mkdir(parents=True)
        (root / ".aitask-scripts").symlink_to(REPO / ".aitask-scripts")
        (root / "aitasks" / "metadata" / "project_config.yaml").write_text(
            "project:\n  name: scratch\n")
        self.tmp = root / "tmp"
        self.tmp.mkdir()

    def path(self, tid: str, *, archived=False, name="foo") -> Path:
        base = self.root / "aitasks" / ("archived" if archived else "")
        if "_" in tid:
            base = base / f"t{tid.split('_')[0]}"
        return base / f"t{tid}_{name}.md"

    def task(self, tid: str, body=BODY, *, archived=False, **meta) -> Path:
        """A task file. `None` leaves a default field out."""
        # Every default field in the update script's own order, so that a save changes
        # nothing else.
        fields = {"priority": "medium", **{k: v for k, v in meta.items()
                                           if k.startswith("priority")},
                  "effort": "low", "depends": "[]", "issue_type": "bug",
                  "status": "Done" if archived else "Ready", "labels": "[]",
                  "created_at": CREATED, "updated_at": ago(1), **meta}
        if archived:
            fields.setdefault("completed_at", ago(1))
        path = self.path(tid, archived=archived)
        path.parent.mkdir(parents=True, exist_ok=True)
        head = "".join(f"{k}: {v}\n" for k, v in fields.items() if v is not None)
        path.write_text(f"---\n{head}---\n\n{body}", encoding="utf-8")
        return path

    def run(self, *args, stdin=""):
        env = {k: v for k, v in os.environ.items()
               if k not in ("AITASKS_LOCK_DIR", "TASK_DIR", "AITASK_SITREP_DIR")}
        env["TMPDIR"] = str(self.tmp)
        return subprocess.run([str(self.root / ".aitask-scripts" / HELPER.name), *args],
                              cwd=self.root, input=stdin, capture_output=True, text=True,
                              env=env)

    def ok(self, *args, stdin="") -> "Lines":
        proc = self.run(*args, stdin=stdin)
        assert proc.returncode == 0, proc.stderr
        assert proc.stderr == "", proc.stderr
        return Lines(proc.stdout)

    # --- sitrep store ---------------------------------------------------------
    @property
    def store(self) -> Path:
        return self.root / ".aitask-sitrep"

    def source(self, name: str, text: str) -> str:
        name = pws.sha256_text(name)[:16]                  # as the store names them
        path = self.store / "sources" / f"{name}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return f"sources/{name}.txt#L1-L3"

    def banner(self, run: str, created="none", *, kind="complete", name=None) -> str:
        text = f"sitrep banner v1\nkind={kind}\ntask=t{run}\nname=foo\noutcome=archived\n"
        if created is not None:
            text += f"follow-ups created={created}\n"
        return self.source(name or f"banner{run}{kind}", text)

    def write_store(self, items=(), directions=None) -> None:
        """`items`: (ref, run id, [capture pointers])."""
        store = st.TodoStore(directions=directions or {})
        for num, (ref, run, captures) in enumerate(items, 1):
            store.items[num] = st.Item(num, num, "task", "open", "next",
                                       "2026-01-01T10:00:00Z", ref, "script", "-", "x")
            store.contexts[num] = st.ContextEntry(
                "x", [("agent", "a"), ("task", f"t{run}")], "",
                [("capture", c) for c in captures], [])
        self.store.mkdir(exist_ok=True)
        (self.store / "todo.md").write_text(st.render_todo(store), encoding="utf-8")


class Lines:
    """The KEY:a|b|c lines of one answer, decoded."""

    def __init__(self, out: str):
        self.out = out
        self.rows = [(line.split(":", 1)[0],
                      [pws.dec(f) for f in line.split(":", 1)[1].split("|")])
                     for line in out.splitlines()]

    def of(self, key: str) -> list:
        return [fields for k, fields in self.rows if k == key]

    def ids(self, key: str) -> list:
        return [fields[0] for fields in self.of(key)]

    def one(self, key: str) -> list:
        found = self.of(key)
        assert len(found) == 1, (key, self.out)
        return found[0]


class Base(unittest.TestCase):
    GIT = False

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="ait_priority_")
        self.addCleanup(self._tmp.cleanup)
        self.p = Project(Path(self._tmp.name) / "project", git=self.GIT)


class ResolveTests(Base):
    def test_every_skip_reason(self):
        p = self.p
        p.task("1", status="Implementing")
        p.task("2", status="Done")
        p.task("3", status="Folded")
        p.task("4", archived=True)
        p.path("5").write_text("no frontmatter\n")
        p.task("7")
        got = p.ok("resolve", "1", "2", "t3", "4", "5", "6", "other#7", "what?", "scratch#7",
                   "7", "t7")
        self.assertEqual("args", got.one("SOURCE")[0])
        self.assertEqual({"1": "picked", "2": "done", "3": "folded", "4": "archived",
                          "5": "unreadable", "6": "not_found", "other#7": "other_project",
                          "what?": "bad_id"},
                         {f[0]: f[1] for f in got.of("SKIPPED")})
        self.assertEqual(["7"], got.ids("TASK"))
        self.assertEqual("1", got.one("COUNT")[0])

    def _mixed(self):
        self.p.task("1", issue_type="manual_verification")
        self.p.task("2", **verified("low"))
        self.p.task("3", followup_kind="test_gap")
        self.p.task("4")

    def test_named_tasks_are_all_kept(self):
        self._mixed()
        for source in ("args", "user"):
            got = self.p.ok("resolve", "--from", source, "1", "2", "3", "4")
            self.assertEqual(["1", "2", "3", "4"], got.ids("TASK"), source)
            self.assertEqual([], got.of("SKIPPED"))

    def test_collected_manual_and_verified_tasks_are_dropped_counted_and_reported(self):
        self._mixed()
        self.p.write_store()
        self.p.banner("9", "t1, t2, t3, t4")
        for call in (("--from", "conversation", "1", "2", "3", "4"), ("--run", "9")):
            got = self.p.ok("resolve", *call)
            self.assertEqual([["3", "medium", "unverified", "foo"],
                              ["4", "medium", "assumed", "foo"]], got.of("TASK"))
            skipped = {f[0]: f[1:] for f in got.of("SKIPPED")}
            self.assertEqual("manual_verification", skipped["1"][0])
            self.assertEqual(["verified", "low"], skipped["2"][:2])
            self.assertRegex(skipped["2"][2], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
            self.assertEqual(["2", "manual_verification=1", "verified=1"], got.one("COUNT"))

    def test_malformed_calls(self):
        for call in (("resolve",), ("resolve", "--run", "x"), ("resolve", "--run", "1", "2"),
                     ("resolve", "--from", "sitrep", "1"), ("facts",), ("facts", "x"),
                     ("context",), ("nope",), ()):
            proc = self.p.run(*call)
            self.assertEqual((2, ""), (proc.returncode, proc.stdout), call)
            self.assertIn("aitask_priority.sh:", proc.stderr)


class ResolveRunTests(Base):
    CREATED_LINE = "● Bash(…)\n  ⎿  Created: aitasks/t{0}_foo.md\n"

    def setUp(self):
        super().setUp()
        for tid in "1234567":
            self.p.task(tid)

    def created(self, tid):
        return self.p.source(f"created{tid}", self.CREATED_LINE.format(tid))

    def test_no_store_and_damaged_store(self):
        self.assertEqual(["9", "no_store"], self.p.ok("resolve", "--run", "9").one("NO_RUN"))
        self.p.store.mkdir()
        (self.p.store / "todo.md").write_text("not a store\n")
        got = self.p.ok("resolve", "--run", "9").one("NO_RUN")
        self.assertEqual(["9", "store_unusable"], got[:2])
        # A banner that can still be read is used.
        self.p.banner("9", "t1")
        got = self.p.ok("resolve", "--run", "9")
        self.assertEqual(["1"], got.ids("TASK"))
        self.assertEqual(["created_lines", "unusable"], got.one("EVIDENCE")[:2])

    def test_banner_names_exactly_the_created_tasks(self):
        banner = self.p.banner("9", "t1, t2")
        note = self.p.source("prose", "See also t4 and the next sibling t5.\n")
        # Items of the same run that it did not create: its own stopped task, a crash
        # notice, a next-sibling record and one an agent wrote.
        self.p.write_store([("t9", "9", [banner]), ("t3", "9", [note]),
                            ("t5", "9", [banner]), ("t4", "9", [])])
        got = self.p.ok("resolve", "--run", "t9")
        self.assertEqual("banner", got.one("SOURCE")[0])
        self.assertEqual(["1", "2"], got.ids("TASK"))      # t1, t2 have no item at all
        self.assertEqual([], got.of("SKIPPED") + got.of("NOT_INCLUDED"))

    def test_banner_none_is_an_answer(self):
        self.p.write_store([("t3", "9", [self.p.banner("9", "none")])])
        got = self.p.ok("resolve", "--run", "9")
        self.assertEqual("banner", got.one("SOURCE")[0])
        self.assertEqual([], got.of("TASK"))
        self.assertEqual("0", got.one("COUNT")[0])

    def test_created_task_the_banner_does_not_name_is_reported_not_added(self):
        self.p.banner("9", "t1")
        self.p.write_store([("t1", "9", [self.created("1")]),
                            ("t6", "9", [self.created("6")])])
        got = self.p.ok("resolve", "--run", "9")
        self.assertEqual(["1"], got.ids("TASK"))
        self.assertEqual([["6", "created_line"]], got.of("NOT_INCLUDED"))

    def test_ids_qualified_with_this_project_are_the_same_tasks(self):
        self.p.banner("9", "scratch#t1, scratch#2, other#6")
        self.p.write_store([("t1", "9", [self.created("1")]),
                            ("scratch#2", "9", [self.created("2")]),
                            ("t6", "9", [self.created("6")])])
        for run in ("9", "scratch#9"):
            got = self.p.ok("resolve", "--run", run)
            self.assertEqual(["1", "2"], got.ids("TASK"), run)
            self.assertEqual([["other#6", "other_project"]], got.of("SKIPPED"), run)
            self.assertEqual([["6", "created_line"]], got.of("NOT_INCLUDED"), run)
        self.p.write_store([("scratch#2", "7", [self.created("2")])])
        self.assertEqual(["2"], self.p.ok("resolve", "--run", "7").ids("TASK"))
        self.assertEqual("1", self.p.ok("facts", "scratch#t1").one("TASK")[0])
        self.assertEqual(2, self.p.run("facts", "other#6").returncode)

    def test_without_a_banner_only_items_with_their_own_created_line(self):
        self.p.banner("9", "t7", kind="stopped")           # not a completion banner
        self.p.banner("8", "t7")                           # another run's banner
        self.p.write_store([("t1", "9", [self.created("1")]),
                            ("t2", "9", [self.created("1")]),   # somebody else's line
                            ("t3", "9", []),
                            ("t4", "8", [self.created("4")])])
        got = self.p.ok("resolve", "--run", "9")
        self.assertEqual("created_lines", got.one("SOURCE")[0])
        self.assertEqual(["1"], got.ids("TASK"))

    def test_nothing_recorded_for_the_run(self):
        self.p.banner("8", "t7")
        self.p.write_store([("t3", "9", [])])
        self.assertEqual(["9", "not_recorded"],
                         self.p.ok("resolve", "--run", "9").one("NO_RUN"))

    def test_foreign_and_unreadable_banner_tokens_are_reported(self):
        self.p.write_store()
        self.p.banner("9", "t1, mobile#t2, ???")
        got = self.p.ok("resolve", "--run", "9")
        self.assertEqual(["1"], got.ids("TASK"))
        self.assertEqual([["mobile#t2", "other_project"], ["???", "bad_id"]],
                         got.of("SKIPPED"))


class FactsTests(Base):
    def token(self, tid="1"):
        return self.p.ok("facts", tid).one("SHOWN")[1]

    def test_task_without_priority_fields(self):
        self.p.task("1", priority=None)
        got = self.p.ok("facts", "1")
        self.assertEqual(["1", "none", "assumed", "", "", ""], got.one("CURRENT"))
        self.assertEqual(list(PRIORITY_LEVELS), got.one("LEVELS"))
        self.assertEqual(list(PRIORITY_REASONS), got.ids("REASON_KIND"))

    def test_current_group_and_gone(self):
        self.p.task("1", **verified("low", why="a | b: 100%", reasons="edge_case, cleanup"))
        self.p.path("2").write_text("---\n: [\n---\n")
        got = self.p.ok("facts", "1", "2", "3")
        row = got.one("CURRENT")
        self.assertEqual(["1", "low", "verified"], row[:3])
        self.assertEqual(["edge_case,cleanup", "a | b: 100%"], row[4:])
        self.assertEqual([["2", "unreadable"], ["3", "not_found"]], got.of("GONE"))
        self.assertEqual("partial", got.one("EVIDENCE")[1])

    def test_relations(self):
        p = self.p
        p.task("10", depends="[3, 4, 99]")
        p.task("3", archived=True)
        p.task("4", **verified("high"))
        p.task("5", depends="[t10]")
        p.task("6", depends="[10]", status="Done")
        p.task("7", anchor="10", status="Implementing")
        p.task("8", anchor="10")
        p.task("10_1")
        p.task("10_2", status="Done")
        got = p.ok("facts", "10")
        self.assertEqual([["10", "3", "archived"], ["10", "4", "Ready"],
                          ["10", "99", "not_found"]],
                         [f[:3] for f in got.of("DEPENDS_ON")])
        self.assertEqual("verified", got.of("DEPENDS_ON")[1][4])
        self.assertEqual(["5"], [f[1] for f in got.of("NEEDED_BY")])
        self.assertEqual(["7"], [f[1] for f in got.of("SAME_TOPIC")])
        self.assertEqual(["10", "1"], got.one("OPEN_CHILDREN"))

    def test_token_changes_with_priority_group_description_and_reused_number(self):
        base = {"priority": "low", "priority_changed_at": "1798132327416-5bbc49ea",
                "priority_reasons": "[edge_case]", "priority_explanation": '"x"',
                "priority_verified_at": "2026-12-24 19:12"}
        other = {"priority": "high", "priority_changed_at": "1798132327417-5bbc49ea",
                 "priority_reasons": "[cleanup]", "priority_explanation": '"y"',
                 "priority_verified_at": "2026-12-24 19:13"}
        self.p.task("1", **base)
        prefix, group, text = self.token().split(":")
        for field, value in other.items():
            self.p.task("1", **{**base, field: value})
            got = self.token().split(":")
            self.assertNotEqual(group, got[1], field)
            self.assertEqual(text, got[2], field)
        self.p.task("1", **{**base, "created_at": "2026-02-02 10:00"})
        self.assertNotEqual(group, self.token().split(":")[1])
        self.p.task("1", BODY.replace("widget", "gadget"), **base)
        got = self.token().split(":")
        self.assertEqual((group, True), (got[1], got[2] != text))

    def test_token_ignores_notes_gate_records_checkboxes_and_other_fields(self):
        self.p.task("1")
        before = self.token()
        self.p.task("1", BODY.replace("- [ ] measure", "- [x] measure")
                    + "\n## Gate Runs\n\n> gate:plan_approved pass\n"
                    + "\n## Inbox\n\n- a note\n", labels="[ui]", updated_at=ago(0))
        self.assertEqual(before, self.token())

    def test_description_action(self):
        self.p.task("1")
        self.assertEqual(["1", "absent", "show"], self.p.ok("facts", "1").one("DESCRIPTION"))
        self.save_description("1", "priority")
        self.assertEqual(["1", "fresh", "show"], self.p.ok("facts", "1").one("DESCRIPTION"))
        self.p.task("1", BODY + "\nAnd the gadget.\n")
        self.assertEqual(["1", "stale", "refresh"], self.p.ok("facts", "1").one("DESCRIPTION"))

    def save_description(self, tid, producer):
        script = str(self.p.root / ".aitask-scripts" / "aitask_plain_words.sh")

        def call(*args, stdin=""):
            out = subprocess.run([script, *args], cwd=self.p.root, input=stdin,
                                 capture_output=True, text=True, check=True).stdout
            return dict(line.split(":", 1) for line in out.splitlines() if ":" in line)
        begun = call("begin", tid, "--mode", "show")
        ready = call("prepare", tid, "--mode", "show", "--expect-task", begun["TASK"],
                     "--expect-record", begun["RECORD"])
        self.assertEqual("generate", ready["ACTION"])
        done = call("finish", tid, "--expect-task", begun["TASK"], "--basis",
                    ready["BASIS"], "--producer", producer, stdin="Goal: faster.\n")
        self.assertEqual("show", done["ACTION"])
        entry = pws.read_entry(self.p.root, tid)
        self.assertEqual(("fresh", producer), (entry.state, entry.producer))

    def test_description_saves_for_the_next_caller_too(self):
        self.p.task("1")
        self.save_description("1", "sitrep")


class ContextTests(Base):
    def test_strong_relations_survive_many_newer_weak_ones(self):
        p = self.p
        p.task("1", labels="[ui, rare]", depends="[2]", anchor="50")
        p.task("2", **verified("low", days=300))                       # direct, old
        p.task("3", anchor="50", **verified("low", days=200))          # topic, old
        p.task("4", labels="[rare]", **verified("low", days=250))      # rare label
        for n in range(100, 140):
            p.task(str(n), labels="[ui]", **verified("high", days=1))
        got = p.ok("context", "1")
        ids = got.ids("CONFIRMED")
        self.assertEqual(["2", "3", "4"], ids[:3])
        self.assertEqual(20, len(ids))
        self.assertEqual(["direct:1", "topic:1", "labels:1"],
                         [f[4] for f in got.of("CONFIRMED")[:3]])
        self.assertEqual([["confirmed", "labels=23"]], got.of("CUT"))

    def test_each_assessed_task_keeps_its_strongest_example(self):
        p = self.p
        p.task("1", labels="[ui]", anchor="50")
        p.task("2", labels="[db]")
        p.task("3", labels="[db]", **verified("low", days=400))
        for n in range(100, 140):
            p.task(str(n), labels="[ui]", anchor="50", **verified("high", days=1))
        ids = p.ok("context", "1", "2").ids("CONFIRMED")
        self.assertIn("3", ids)
        self.assertEqual(20, len(ids))

    def test_direct_confirmed_ones_are_never_cut(self):
        p = self.p
        for n in range(100, 130):
            p.task(str(n), **verified("high", days=n))
        p.task("1", depends="[" + ", ".join(map(str, range(100, 130))) + "]")
        self.assertEqual(30, len(p.ok("context", "1").ids("CONFIRMED")))

    def test_finished_confirmed_tasks_count_and_assessed_ones_never_do(self):
        p = self.p
        p.task("1", **verified("high"))
        p.task("2", **verified("low"))
        p.task("3", archived=True, completed_at=ago(90), **verified("high", why="100% | sure"))
        got = p.ok("context", "1", "2")
        self.assertEqual(["3"], got.ids("CONFIRMED"))
        self.assertEqual(["high", "finished"], got.of("CONFIRMED")[0][1:3])
        self.assertEqual("100% | sure", got.of("CONFIRMED")[0][8])
        self.assertEqual([], got.of("RECENT"))                    # finished 90 days ago
        self.assertNotIn("1", [f[0] for k in ("IN_FLIGHT", "RECENT") for f in got.of(k)])

    def test_equally_related_tasks_are_ordered_by_the_minute(self):
        p = self.p
        now = datetime.now()

        def at(**back):
            return (now - timedelta(**back)).strftime("%Y-%m-%d %H:%M")
        p.task("1", labels="[ui]")
        for n in range(100, 120):                         # same day, hours ago
            when = at(hours=11)
            p.task(str(n), labels="[ui]", **{**verified("low"), "priority_verified_at": when})
            p.task(str(n + 100), labels="[ui]", status="Implementing", updated_at=when)
            p.task(str(n + 200), labels="[ui]", archived=True, completed_at=when)
        newest = at(minutes=1)
        p.task("900", labels="[ui]", **{**verified("high"), "priority_verified_at": newest})
        p.task("901", labels="[ui]", status="Implementing", updated_at=newest)
        p.task("902", labels="[ui]", archived=True, completed_at=newest)
        got = p.ok("context", "1")
        self.assertEqual(["900", "901", "902"],
                         [got.ids(k)[0] for k in ("CONFIRMED", "IN_FLIGHT", "RECENT")])
        self.assertEqual([newest, at(hours=11)],
                         [f[3] for f in got.of("CONFIRMED")[:2]])

    def test_dropped_tasks_are_not_called_finished(self):
        p = self.p
        p.task("1", labels="[ui]", depends="[2]")
        for tid, reason in (("2", "obsolete"), ("3", "superseded")):
            p.task(tid, labels="[ui]", archived=True, completed_at=ago(2),
                   archived_reason=reason, **verified("high"))
        p.task("4", labels="[ui]", archived=True, completed_at=ago(2), **verified("high"))
        got = p.ok("context", "1")
        self.assertEqual({"2": "obsolete", "3": "superseded", "4": "finished"},
                         {f[0]: f[2] for f in got.of("CONFIRMED")})
        self.assertEqual(["4"], got.ids("RECENT"))

    def test_only_the_confirmed_list_may_grow_beyond_its_limit(self):
        p = self.p
        p.task("1", labels="[ui]", depends="[" + ", ".join(map(str, range(100, 190))) + "]")
        p.task("2", labels="[db]")
        for n in range(100, 130):
            p.task(str(n), **verified("high", days=1))
            p.task(str(n + 30), status="Implementing", updated_at=ago(1))
            p.task(str(n + 60), archived=True, completed_at=ago(1))
        # each the best match of task 2, and older than everything direct
        p.task("300", labels="[db]", **verified("low", days=9))
        p.task("301", labels="[db]", status="Implementing", updated_at=ago(9))
        p.task("302", labels="[db]", archived=True, completed_at=ago(9))
        for n in range(310, 320):                         # more matches of task 2
            p.task(str(n), labels="[db]", status="Implementing", updated_at=ago(10))
        p.task("303", labels="[ui]", status="Implementing", updated_at=ago(0))
        p.task("304", status="Implementing", updated_at=ago(40))
        got = p.ok("context", "1", "2")
        listed = {k: got.ids(k) for k in ("CONFIRMED", "IN_FLIGHT", "RECENT")}
        self.assertEqual([31, 20, 15], [len(ids) for ids in listed.values()])
        for tid, ids in zip(("300", "301", "302"), listed.values()):
            self.assertIn(tid, ids)
        # after one match for each assessed task, the direct ones come first
        self.assertEqual(19, sum(130 <= int(i) < 160 for i in listed["IN_FLIGHT"]))
        self.assertEqual([["in_flight", "direct=11", "labels=11"],
                          ["finished", "direct=16"]], got.of("CUT"))
        self.assertEqual(["in_flight", "1"], got.one("NOT_LISTED")[:2])
        self.assertEqual([], got.of("RECENT_LABEL"))

    def test_more_assessed_tasks_than_the_limit(self):
        p = self.p
        ids = [str(n) for n in range(1, 26)]
        for tid in ids:
            p.task(tid, anchor=str(400 + int(tid)))
            for base, fields in ((100, verified("low")), (200, {"status": "Implementing"}),
                                 (300, {"archived": True})):
                p.task(str(base + int(tid)), anchor=str(400 + int(tid)),
                       updated_at=ago(1), completed_at=ago(1), **fields)
        got = p.ok("context", *ids)
        self.assertEqual([25, 20, 15], [len(got.of(k)) for k in
                                        ("CONFIRMED", "IN_FLIGHT", "RECENT")])
        self.assert_everything_is_accounted_for(got)

    def assert_everything_is_accounted_for(self, got):
        """What is listed, cut and not listed adds up to the totals in SCOPE."""
        scope = dict(f.split("=") for f in got.one("SCOPE"))
        listed = dict(f.split("=") for f in got.one("LISTED"))
        for kind, total, key in (("confirmed", "confirmed", "CONFIRMED"),
                                 ("in_flight", "in_flight", "IN_FLIGHT"),
                                 ("finished", "finished_14d", "RECENT")):
            self.assertEqual(int(listed[kind]), len(got.of(key)), kind)
            left_out = sum(int(f.split("=")[1]) for row in got.of("CUT")
                           if row[0] == kind for f in row[1:])
            left_out += sum(int(row[1]) for row in got.of("NOT_LISTED") if row[0] == kind)
            self.assertEqual(int(scope[total]), int(listed[kind]) + left_out, kind)

    def test_unconfirmed_pending_tasks_are_counted_not_listed(self):
        p = self.p
        p.task("1", labels="[ui]")
        p.task("2", labels="[ui]", priority="high")
        p.task("3", labels="[ui]", followup_kind="test_gap")
        got = p.ok("context", "1")
        self.assertIn("unconfirmed_pending_not_listed=2", got.one("SCOPE"))
        self.assertFalse({"2", "3"} & {f[0] for _, f in got.rows})

    def test_in_flight_and_recent(self):
        p = self.p
        p.task("1", labels="[ui]", anchor="50")
        p.task("2", status="Implementing", updated_at=ago(2))
        p.task("3", status="Implementing", updated_at=ago(40))
        p.task("4", status="Implementing", updated_at=ago(40), anchor="50")
        p.task("5", archived=True, labels="[ui]", completed_at=ago(3))
        p.task("6", archived=True, labels="[db]", completed_at=ago(3))
        p.task("7", archived=True, labels="[ui]", completed_at=ago(30))
        p.task("8", archived=True, labels="[ui]", archived_reason="obsolete")
        got = p.ok("context", "1")
        self.assertEqual(["4", "2"], got.ids("IN_FLIGHT"))
        self.assertEqual("40d", got.of("IN_FLIGHT")[0][3])
        self.assertEqual(["5"], got.ids("RECENT"))
        self.assertEqual([["db", "1"]], got.of("RECENT_LABEL"))
        self.assertEqual([["in_flight", "1"], ["finished", "1"]],
                         [f[:2] for f in got.of("NOT_LISTED")])
        self.assertEqual([], got.of("CUT"))                       # no list is full
        self.assertEqual(["in_flight=3", "finished_14d=2", "confirmed=0"],
                         got.one("SCOPE")[:3])
        self.assertEqual(["in_flight=2", "finished=1", "confirmed=0", "directions=0"],
                         got.one("LISTED"))
        self.assert_everything_is_accounted_for(got)

    def test_the_reasons_for_leaving_out_are_true(self):
        p = self.p
        p.task("1", labels="[ui]")
        p.task("2", status="Implementing", labels="[ui]", updated_at=ago(40))
        p.task("3", archived=True, labels="[db]")
        got = p.ok("context", "1")
        self.assertEqual([], got.of("CUT") + got.of("IN_FLIGHT") + got.of("RECENT"))
        why = {f[0]: f[2] for f in got.of("NOT_LISTED")}
        # t2 shares a label, so it must not be called unrelated.
        self.assertEqual("no direct or topic relation, and no update recorded in the last "
                         "14 days", why["in_flight"])
        self.assertEqual("no relation to the assessed tasks", why["finished"])
        self.assert_everything_is_accounted_for(got)

    def test_fourteen_days_end_after_fourteen_days(self):
        p = self.p
        p.task("1", labels="[ui]")
        for tid, days in (("2", 13.9), ("3", 14.1), ("4", 14.9)):
            p.task(tid, status="Implementing", updated_at=ago(days))
            p.task(f"1{tid}", archived=True, labels="[ui]", completed_at=ago(days))
        got = p.ok("context", "1")
        self.assertEqual([["2"], ["12"]], [got.ids("IN_FLIGHT"), got.ids("RECENT")])
        self.assertEqual("finished_14d=1", got.one("SCOPE")[1])

    def evidence(self, got):
        return {f[0]: f[1] for f in got.of("EVIDENCE")}

    def test_directions(self):
        p = self.p
        p.task("1")
        p.task("2", **verified("high"))
        got = p.ok("context", "1")
        self.assertEqual({"tasks": "ok", "archive": "ok", "directions": "missing"},
                         self.evidence(got))
        self.assertEqual(["2"], got.ids("CONFIRMED"))
        p.write_store()
        self.assertEqual("empty", self.evidence(p.ok("context", "1"))["directions"])
        checked = dict(summary="On its way.", digest="0" * 16,
                       checked_at="2026-01-01T10:00:00Z")
        p.write_store(directions={
            "a": st.Direction(rev=1, title="A"),
            "b": st.Direction(rev=2, title="B", rank=2, freshness="stale",
                              drift=[("member_closed", 1, ["t9"])], **checked),
            "c": st.Direction(rev=3, title="C", rank=1, freshness="current", **checked)})
        got = p.ok("context", "1")
        self.assertEqual([["c", "1", "current"], ["b", "2", "stale"],
                          ["a", "unranked", "unknown"]],
                         [f[:3] for f in got.of("DIRECTION")])
        self.assertEqual("ok", self.evidence(got)["directions"])
        self.assertIn("directions_not_current=2", got.one("SCOPE"))
        (p.store / "todo.md").write_text("damaged\n")
        got = p.ok("context", "1")
        self.assertEqual("unusable", self.evidence(got)["directions"])
        self.assertEqual(["2"], got.ids("CONFIRMED"))

    def test_unreadable_files_make_the_evidence_partial(self):
        self.p.task("1")
        self.p.path("2").write_text("---\n: [\n---\n")
        got = self.p.ok("context", "1", "2")
        self.assertEqual("partial", self.evidence(got)["tasks"])
        self.assertEqual(["2", "not_found"], got.one("GONE"))


class OrderTests(Base):
    def order(self, *lines):
        return self.p.ok("order", stdin="\n".join(lines) + "\n")

    def test_order_batches_and_shared_questions(self):
        p = self.p
        for n in range(1, 13):
            p.task(str(n), priority="medium")
        p.task("20", priority=None)
        got = self.order(
            "1|medium-low|sure|facts", "2|low|sure|user:focus", "3|low|unsure|facts",
            "4|medium|sure|user:focus", "5|high|unsure|user:who", "6|medium|sure|facts",
            "7|medium|sure|facts", "8|medium|sure|facts", "9|medium|sure|facts",
            "10|medium|sure|facts", "20|low|sure|facts", "77|low|sure|facts")
        self.assertEqual([["1", "user", "5"], ["2", "ask", "3"], ["3", "user", "2,4"],
                          ["4", "batch", "20,1,6,7,8"], ["5", "batch", "9,10"]],
                         got.of("NEXT"))
        distance = {f[0]: f[1:] for f in got.of("DISTANCE")}
        self.assertEqual(["2", "medium", "high"], distance["5"])
        self.assertEqual(["1", "medium", "medium-low"], distance["1"])
        self.assertEqual(["2", "none", "low"], distance["20"])
        self.assertEqual([["77", "not_found"]], got.of("GONE"))

    def test_a_batch_of_one_is_a_plain_question(self):
        self.p.task("1")
        self.assertEqual([["1", "ask", "1"]], self.order("1|low|sure|facts").of("NEXT"))

    def test_malformed_lines(self):
        self.p.task("1")
        for text in ("", "1|low|sure", "1|urgent|sure|facts", "1|low|maybe|facts",
                     "1|low|sure|user:", "x|low|sure|facts",
                     "1|low|sure|facts\n1|low|sure|facts"):
            proc = self.p.run("order", stdin=text)
            self.assertEqual((2, ""), (proc.returncode, proc.stdout), text)


class SaveTests(Base):
    GIT = True

    def setUp(self):
        super().setUp()
        self.path = self.p.task("1")
        self.p.task("2")
        self.commit("add tasks")

    def data(self, *args):
        subprocess.run(["git", "-C", str(self.p.root / ".aitask-data"), *args],
                       check=True, capture_output=True)

    def commit(self, message):
        self.data("add", "-A")
        self.data("commit", "-q", "-m", message)

    def token(self):
        return self.p.ok("facts", "1").one("SHOWN")[1]

    def save(self, token, level="low", reasons="edge_case", why=WHY):
        return self.p.ok("save", "1", "--shown", token, "--priority", level,
                         "--reasons", reasons, stdin=why + "\n")

    def snapshot(self):
        """The file, its index entry and HEAD."""
        rel = str(self.path.relative_to(self.p.root))
        return (self.path.read_bytes() if self.path.exists() else None,
                data_git(self.p.root, "ls-files", "--stage", "--", rel),
                data_git(self.p.root, "rev-parse", "HEAD"),
                data_git(self.p.root, "status", "--porcelain", "--", rel))

    def test_saves_the_whole_group_in_one_commit_with_only_that_file(self):
        self.p.path("2").write_text("somebody's edit to another task\n")
        before = data_git(self.p.root, "rev-parse", "HEAD")
        why = 'Only 1% of users: "big" boards | rare.\nNothing breaks.'
        got = self.save(self.token(), reasons="cleanup,edge_case", why=why)
        row = got.one("SAVED")
        self.assertEqual(["1", "low", "verified"], row[:3])
        self.assertEqual("edge_case,cleanup", row[4])
        current = self.p.ok("facts", "1").one("CURRENT")
        self.assertEqual(["low", "verified"], current[1:3])
        self.assertEqual(["edge_case,cleanup", " ".join(why.split())], current[4:])
        self.assertEqual(before, data_git(self.p.root, "rev-parse", "HEAD^"))
        self.assertEqual(["aitasks/t1_foo.md"], head_files(self.p.root))
        self.assertEqual("", self.snapshot()[3])

    def test_a_kept_level_is_confirmed(self):
        self.assertEqual("medium", self.save(self.token(), level="medium").one("SAVED")[1])

    def test_changed_priority_description_or_both_writes_nothing(self):
        token = self.token()
        text = self.path.read_text()
        for what, new in (
                ("priority", text.replace("priority: medium", "priority: high")),
                ("description", text.replace("widget", "gadget")),
                ("both", text.replace("priority: medium", "priority: high")
                 .replace("widget", "gadget"))):
            self.path.write_text(new)
            self.commit(what)
            before = self.snapshot()
            got = self.save(token)
            self.assertEqual(["1", what], got.one("CHANGED"))
            self.assertEqual(self.token(), got.one("SHOWN")[1])
            self.assertEqual("medium" if what == "description" else "high",
                             got.one("CURRENT")[1])
            self.assertEqual(before, self.snapshot())

    def test_picked_archived_or_missing_meanwhile(self):
        token = self.token()
        self.p.task("1", status="Implementing")
        self.assertEqual(["1", "picked"], self.save(token).one("GONE"))
        self.path.unlink()
        self.assertEqual(["1", "not_found"], self.save(token).one("GONE"))
        self.p.task("1", archived=True)
        self.assertEqual(["1", "archived"], self.save(token).one("GONE"))

    def test_bad_values_leave_the_file_as_it_was(self):
        token, before = self.token(), self.snapshot()
        for call in (dict(level="urgent"), dict(reasons="because"), dict(why="x" * 501),
                     dict(why=""), dict(reasons=","), dict(why="bell \a")):
            got = self.save(token, **call)
            self.assertEqual("1", got.one("REFUSED")[0], call)
            self.assertEqual(before, self.snapshot(), call)
        self.assertEqual(2, self.p.run("save", "1", "--shown", "nope", "--priority", "low",
                                       "--reasons", "edge_case", stdin=WHY).returncode)

    def test_a_failed_commit_is_reported_as_written_not_saved(self):
        token = self.token()
        hooks = self.p.root / ".git" / "hooks"
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-commit").write_text("#!/bin/sh\necho no commits today >&2\nexit 1\n")
        (hooks / "pre-commit").chmod(0o755)
        head = data_git(self.p.root, "rev-parse", "HEAD")
        got = self.save(token)
        self.assertEqual("1", got.one("WRITTEN_NOT_COMMITTED")[0])
        self.assertEqual([], got.of("SAVED"))
        self.assertEqual("low", self.p.ok("facts", "1").one("CURRENT")[1])
        self.assertEqual(head, data_git(self.p.root, "rev-parse", "HEAD"))

        # The same answer again, in the same minute: that one is written as well.
        self.data("commit", "-q", "--no-verify", "-am", "somebody commits it")
        self.assertEqual("1", self.save(self.token()).one("WRITTEN_NOT_COMMITTED")[0])

    def test_confirming_again_is_not_called_written_when_nothing_was(self):
        self.assertEqual("1", self.save(self.token()).one("SAVED")[0])
        # The update command refuses an id that two files carry.
        shutil.copy(self.path, self.p.path("1", name="bar"))
        self.commit("a duplicate")
        before = self.snapshot()
        got = self.save(self.token())
        self.assertIn("Error: Multiple task files", got.one("REFUSED")[1])
        self.assertNotIn("\x1b", got.out)
        self.assertEqual([], got.of("WRITTEN_NOT_COMMITTED") + got.of("SAVED"))
        self.assertEqual(before, self.snapshot())

    # --- somebody else's uncommitted edit --------------------------------------
    EDIT = "\n## Inbox\n\n- a note nobody committed yet\n"

    def assert_deferred(self, token, why):
        before = self.snapshot()
        self.assertEqual(["1", why], self.save(token).one("DEFERRED"))
        self.assertEqual(before, self.snapshot())

    def assert_saves_only_priority_lines(self, token):
        self.commit("the other session's own commit")
        self.assertEqual("1", self.save(token).one("SAVED")[0])
        diff = data_git(self.p.root, "show", "--format=", "-U0", "HEAD").splitlines()
        touched = {re.split(r"[:\s]", line[1:])[0] for line in diff
                   if line[:1] in "+-" and line[:3] not in ("+++", "---")}
        self.assertEqual({"priority", "priority_changed_at", "priority_reasons",
                          "priority_explanation", "priority_verified_at", "updated_at"},
                         touched)

    def test_unstaged_edit_defers(self):
        token = self.token()
        self.path.write_text(self.path.read_text() + self.EDIT)
        self.assert_deferred(token, "uncommitted_edits")
        self.assert_saves_only_priority_lines(token)

    def test_staged_edit_defers(self):
        token = self.token()
        self.path.write_text(self.path.read_text() + self.EDIT)
        self.data("add", "--", "aitasks/t1_foo.md")
        self.assert_deferred(token, "uncommitted_edits")
        self.assert_saves_only_priority_lines(token)

    def test_untracked_file_defers(self):
        self.data("rm", "-q", "--cached", "--", "aitasks/t1_foo.md")
        self.data("commit", "-q", "-m", "untrack")
        token = self.token()
        self.assert_deferred(token, "uncommitted_edits")
        self.assert_saves_only_priority_lines(token)

    def test_unreadable_status_defers(self):
        token = self.token()
        ait = self.p.root / "ait"
        real = ait.read_text()
        ait.write_text("#!/bin/sh\nexit 1\n")
        self.assert_deferred(token, "status_unreadable")
        ait.write_text(real)
        self.assertEqual("1", self.save(token).one("SAVED")[0])

    def test_deferred_answer_never_lands_on_a_rewritten_task(self):
        token = self.token()
        self.path.write_text(self.path.read_text().replace("widget", "gadget"))
        self.assert_deferred(token, "uncommitted_edits")
        self.commit("rewritten")
        before = self.snapshot()
        self.assertEqual(["1", "description"], self.save(token).one("CHANGED"))
        self.assertEqual(before, self.snapshot())


PURPOSE = """
The purpose of priority assessment is to help the user decide where their limited time and
attention are best spent.

Follow-up tasks are typically created from a narrow technical perspective. The agent that
created them understands why they exist, but may lack the broader perspective needed to judge
their importance.

Bring that broader perspective to the assessment. Form an independent judgment about how much
the task matters given the project's current state, direction and the user's interests. Consider
what difference it would make if the task were postponed indefinitely.

When that judgment depends on something only the user knows, help them clarify it through a
meaningful question.
"""
SURROUNDINGS = """
The broader project context used for priority assessment should be selective, transparent and
manageable. A large backlog contains considerable information noise, particularly from tasks
whose importance has never been evaluated by the user.

Give greater weight to relevant tasks whose priorities have been explicitly verified by the
user, especially recently verified ones. These provide a more reliable indication of what the
user considers important, including what they consider relatively unimportant.

This should create a virtuous cycle in which each priority assessment improves the context
available for subsequent assessments.

Make the comparison scope visible without overwhelming the user, surfacing individual tasks when
they materially influence a recommendation.
"""
FRAGMENTS = ("_plain_words_audience.md", "_plain_words_layout.md")


def paragraphs(text: str) -> list:
    return [" ".join(p.split()) for p in text.strip().split("\n\n")]


class SkillFileTests(unittest.TestCase):
    FILES = ("SKILL.md", "assess.md", "ask-and-save.md")

    def text(self, name):
        return (SKILL / name).read_text(encoding="utf-8")

    def test_no_template_markers(self):
        for name in self.FILES:
            for marker in ("{{", "{%", "{#"):
                self.assertNotIn(marker, self.text(name), name)

    def test_the_users_two_texts_stand_once_in_assess_with_the_purpose_first(self):
        assess = paragraphs(self.text("assess.md"))
        self.assertTrue(assess[0].startswith("# "))
        self.assertEqual(paragraphs(PURPOSE), assess[1:5])
        section = assess.index("## 3. Look at the project around them")
        self.assertEqual(paragraphs(SURROUNDINGS), assess[section + 1:section + 5])
        everywhere = [p for name in self.FILES for p in paragraphs(self.text(name))]
        for paragraph in paragraphs(PURPOSE) + paragraphs(SURROUNDINGS):
            self.assertEqual(1, everywhere.count(paragraph), paragraph)
        self.assertIn("assess.md` now, from its first line",
                      paragraphs(self.text("SKILL.md"))[2])

    def test_description_rules_are_referred_to_not_copied(self):
        templates = REPO / ".aitask-scripts" / "skill_templates"
        everything = " ".join(" ".join(self.text(n).split()) for n in self.FILES)
        for name in FRAGMENTS:
            self.assertIn(f".aitask-scripts/skill_templates/{name}", self.text("assess.md"))
            for line in (templates / name).read_text(encoding="utf-8").splitlines():
                if len(line) > 30:
                    self.assertNotIn(" ".join(line.split()), everything)

    def test_every_answer_of_the_helper_is_explained(self):
        source = (LIB / "priority_assess.py").read_text(encoding="utf-8")
        keys = set(re.findall(r'emit\(\s*"([A-Z_]+)"', source))
        self.assertGreater(len(keys), 25)
        everything = "".join(self.text(name) for name in self.FILES)
        self.assertEqual([], sorted(k for k in keys if f"`{k}:" not in everything))

    def test_the_last_check_before_a_question_covers_every_stored_assessment(self):
        ask = " ".join(self.text("ask-and-save.md").split())
        check = ask[ask.index("**First check that a stored assessment still holds.**"):]
        # It stands before the three kinds of question, so it applies to each of them.
        for kind in ("**One task (`ask`).**", "**Several you are sure about (`batch`).**",
                     "**Something only the user knows (`user`).**"):
            self.assertIn(kind, check)
        rule = check[:check.index("Ask with `AskUserQuestion`")]
        for part in ("directly before you show a question, every question, whichever kind",
                     "each task in it that has a **stored** assessment",
                     "Only that it is stored counts, not when or by whom",
                     "a minute ago in this conversation is checked like any other",
                     "aitask_priority.sh pending <id>", "`WAITING:` → it holds",
                     "leave the task out", "Assess it again with `assess.md`",
                     "the question you had prepared is void",
                     "never stored needs no check"):
            self.assertIn(part, rule)
        # One owner: sitrep's text sends its agent here and keeps no copy.
        sitrep = SKILL.parent / "aitask-sitrep"
        for name in ("SKILL.md.j2", "priority-questions.md"):
            text = " ".join((sitrep / name).read_text(encoding="utf-8").split())
            self.assertNotIn("still holds", text)
            self.assertNotIn("OUTDATED:", text)
        self.assertIn("**When the caller gives an order**, skip `order`: ask one question "
                      "per task", ask)

    def test_another_skill_gets_both_procedures_unchanged_and_nothing_of_the_shadow(self):
        with tempfile.TemporaryDirectory(prefix="ait_priority_") as tmp:
            root = Path(tmp).resolve()
            for skill in ("aitask-priority", "aitask-shadow"):
                shutil.copytree(REPO / ".claude" / "skills" / skill,
                                root / ".claude" / "skills" / skill)
            shutil.copytree(REPO / ".aitask-scripts" / "skill_templates",
                            root / ".aitask-scripts" / "skill_templates")
            entry = root / ".claude" / "skills" / "aitask-caller" / "SKILL.md.j2"
            entry.parent.mkdir()
            entry.write_text(
                "---\nname: aitask-caller-{{ profile.name }}-\n---\n"
                "Follow `.claude/skills/aitask-priority/assess.md` with producer `sitrep`,\n"
                "then `.claude/skills/aitask-priority/ask-and-save.md`.\n")
            profile = root / "fast.yaml"
            profile.write_text("name: fast\ndescription: x\n")
            for agent, tree in (("claude", ".claude"), ("codex", ".agents"),
                                ("opencode", ".opencode")):
                subprocess.run([sys.executable, str(LIB / "skill_template.py"), "walk-write",
                                str(entry), str(profile), agent, str(root)],
                               check=True, capture_output=True)
                skills = root / tree / "skills"
                made = {d.name: d for d in skills.iterdir() if "-fast" in d.name}
                self.assertFalse([n for n in made if "shadow" in n], agent)
                target = next(d for n, d in made.items() if n.startswith("aitask-priority"))
                self.assertEqual({"assess.md", "ask-and-save.md"},
                                 {f.name for f in target.iterdir()}, agent)
                for name in ("assess.md", "ask-and-save.md"):
                    self.assertEqual(self.text(name), (target / name).read_text(), agent)


if __name__ == "__main__":
    unittest.main()
