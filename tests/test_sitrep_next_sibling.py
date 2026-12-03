"""lib/sitrep_next_sibling.py: the parent's next-sibling record (t2414).

Covers the evaluation rules (agent pick, mechanical pick, undetermined answers),
the evidence format, the title fit, the git-order rule, the shared probe budget
and the record writes against the real store writer, in scratch git repos.
End to end through the harvest and the `next-sibling` verb:
tests/test_sitrep_harvest.sh cases 22 and 23.

Run: python3 tests/test_sitrep_next_sibling.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / ".aitask-scripts" / "lib"))

import sitrep_corpus as sc  # noqa: E402
import sitrep_harvest as sh  # noqa: E402
import sitrep_next_sibling as ns  # noqa: E402
import sitrep_todo as st  # noqa: E402
import task_siblings as ts  # noqa: E402

WRITER = str(PROJECT / ".aitask-scripts" / "aitask_sitrep_todo.sh")
IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
T0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 12, 2, 11, 0, tzinfo=timezone.utc)


def git(repo, *args, env=None) -> str:
    e = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.test",
             GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.test")
    e.update(env or {})
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True, env=e).stdout.strip()


def commit(repo, msg="c", env=None) -> str:
    git(repo, "commit", "-q", "--allow-empty", "-m", msg, env=env)
    return git(repo, "rev-parse", "HEAD")


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class Repo(unittest.TestCase):
    """A scratch repo with parent t5 and helpers to write its children."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self._tmp.name)
        self.tasks = Path(self.root) / "aitasks"
        (self.tasks / "metadata").mkdir(parents=True)
        (self.tasks / "metadata" / "project_config.yaml").write_text("")
        self.task(self.tasks / "t5_parent_thing.md", "Ready", title="Parent")
        self.task(self.tasks / "t9_other.md", "Ready")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        self.c0 = commit(self.root, "init")
        self._prev_now = os.environ.get("AITASK_SITREP_NOW")
        os.environ["AITASK_SITREP_NOW"] = "2026-12-02T10:00:00Z"

    def tearDown(self) -> None:
        if self._prev_now is None:
            os.environ.pop("AITASK_SITREP_NOW", None)
        else:
            os.environ["AITASK_SITREP_NOW"] = self._prev_now
        for p in self.tasks.rglob("*"):
            os.chmod(p, 0o755 if p.is_dir() else 0o644)
        self._tmp.cleanup()

    @staticmethod
    def task(path: Path, status: str, extra: str = "", title: str = "T") -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nstatus: {status}\n{extra}---\n\n# {title}\n", encoding="utf-8")

    def kid(self, n: int, status: str = "Ready", extra: str = "", title: str = "") -> Path:
        p = self.tasks / "t5" / f"t5_{n}_kid{n}.md"
        self.task(p, status, extra, title or f"Kid {n}")
        return p

    def done(self, n: int) -> None:
        self.task(self.tasks / "archived" / "t5" / f"t5_{n}_kid{n}.md", "Done")

    def ev(self, **kw):
        kw.setdefault("budget", ts.ProbeBudget(3.0))
        return ns.evaluate(self.root, "5", **kw)


# --- evaluation -------------------------------------------------------------------

class EvaluateTests(Repo):
    def test_valid_agent_pick(self) -> None:
        self.done(1)
        self.kid(2), self.kid(3)
        e = self.ev(finished="5_1", agent="5_3", agent_reason="reuses X", agent_from="5_1")
        self.assertEqual((e.recommendation, e.source, e.eligibility, e.reason, e.group()),
                         ("t5_3", "agent", "eligible", "reuses X", "now"))
        self.assertEqual(e.warns, [])

    def test_invalid_agent_picks_fall_back(self) -> None:
        self.done(1)
        self.kid(2)                                     # the mechanical answer
        self.kid(3, "Implementing")
        self.kid(4, extra="depends: [t9]\n")
        self.kid(6, extra="depends: [t404]\n")
        self.task(self.tasks / "t6" / "t6_1_x.md", "Ready")
        cases = {"6_1": "not_sibling", "5_1": "not_ready:archived", "5_7": "not_found",
                 "5_3": "not_ready:Implementing", "5_4": "blocked", "5_6": "unverified",
                 "5": "not_sibling"}
        for agent, why in cases.items():
            with self.subTest(agent=agent):
                e = self.ev(finished="5_8", agent=agent)
                self.assertEqual(e.agent_check, why)
                self.assertEqual(e.warns, [f"next_sibling_invalid:t{agent}:{why}"])
                self.assertEqual((e.recommendation, e.source), ("t5_2", "mechanical"))
        e = self.ev(finished="5_2", agent="5_2")
        self.assertEqual(e.agent_check, "not_sibling", "the finished task itself")

    def test_unchecked_agent_pick_is_not_valid(self) -> None:
        self.kid(2, extra="xdeprepo: o\nxdeps: [1]\n")
        self.kid(3)
        e = self.ev(finished="5_1", agent="5_2", probe=lambda *a: None)
        self.assertEqual(e.agent_check, "unchecked")
        self.assertEqual(e.recommendation, "t5_3")
        self.assertEqual(e.incomplete, ["t5_2"], "the gap below the pick is named")

    def test_agent_none_over_an_incomplete_scan_is_undetermined(self) -> None:
        (self.tasks / "t5").mkdir()
        (self.tasks / "t5" / "t5_2_bad.md").write_text("no frontmatter\n")
        e = self.ev(finished="5_1", agent="none", agent_reason="nothing left")
        self.assertFalse(e.determined)
        self.assertEqual((e.recommendation, e.source), ("unverified", "-"))
        self.assertEqual(e.undetermined, ["skipped:t5_2:unparseable"])

    def test_agent_none_over_an_incomplete_scan_falls_back(self) -> None:
        (self.tasks / "t5").mkdir()
        (self.tasks / "t5" / "t5_2_bin.md").write_bytes(b"---\nstatus: Ready\n---\n\xff\n")
        self.kid(3)
        e = self.ev(finished="5_1", agent="none")
        self.assertTrue(e.determined)
        self.assertEqual((e.recommendation, e.source, e.incomplete),
                         ("t5_3", "mechanical", ["t5_2"]))
        self.assertEqual((e.agent_suggestion, e.agent_check), ("none", "ok"))

    def test_valid_agent_pick_carries_the_incomplete_note(self) -> None:
        (self.tasks / "t5").mkdir()
        (self.tasks / "t5" / "t5_2_bad.md").write_text("no frontmatter\n")
        self.kid(3)
        mech = self.ev(finished="5_1")
        agent = self.ev(finished="5_1", agent="5_3")
        self.assertEqual((mech.source, mech.incomplete), ("mechanical", ["t5_2"]))
        self.assertEqual((agent.source, agent.incomplete), ("agent", ["t5_2"]))
        self.assertIn("check incomplete: t5_2", ns.fit_title("b", agent, T0))

    def test_undecodable_child_is_a_gap(self) -> None:
        (self.tasks / "t5").mkdir()
        (self.tasks / "t5" / "t5_2_bin.md").write_bytes(b"---\nstatus: Ready\n---\n\xff\n")
        e = self.ev(finished="5_1")
        self.assertEqual(e.undetermined, ["skipped:t5_2:undecodable"])

    def test_agent_none_is_respected(self) -> None:
        self.kid(2)
        e = self.ev(finished="5_1", agent="none", agent_reason="all left need design")
        self.assertEqual((e.recommendation, e.source, e.group()), ("none", "agent", "waiting"))

    def test_mechanical_pick(self) -> None:
        self.kid(2, extra="depends: [t9]\n")
        self.kid(3)
        self.kid(4)
        e = self.ev(finished="5_1")
        self.assertEqual((e.recommendation, e.source, e.group(), e.incomplete),
                         ("t5_3", "mechanical", "next", []))

    def test_ready_but_none_eligible(self) -> None:
        self.kid(2, extra="depends: [t9]\n")
        self.kid(3, extra="depends: [t404]\n")
        e = self.ev()
        self.assertEqual((e.recommendation, e.group(), e.determined), ("none", "waiting", True))
        self.assertEqual(e.blockers, ["t404 (UNRESOLVED)", "t9"])
        self.assertIn("t5_2 on t9", ns.fit_title("t5 P", e, T0))

    def test_nothing_ready(self) -> None:
        self.kid(2, "Implementing")
        self.kid(3, "Postponed")
        e = self.ev()
        self.assertEqual(e.recommendation, "none")
        self.assertIn("(2 pending: t5_2 Implementing, t5_3 Postponed;", ns.fit_title("b", e, T0))

    def test_sole_ready_child_unchecked_is_undetermined(self) -> None:
        self.kid(2, extra="xdeprepo: o\nxdeps: [1]\n")
        e = self.ev(probe=lambda *a: None)
        self.assertFalse(e.determined)
        self.assertEqual(e.recommendation, "unverified")
        self.assertEqual(e.undetermined, ["unchecked:t5_2:o#1"])
        self.assertEqual(e.warns, ["next_sibling_unverified:unchecked:t5_2:o#1"])

    def test_unverified_below_an_eligible_child_adds_no_note(self) -> None:
        self.kid(2, extra="depends: [t404]\n")
        self.kid(3)
        e = self.ev()
        self.assertEqual((e.recommendation, e.incomplete, e.determined), ("t5_3", [], True))

    def test_only_pending_child_unparseable_is_undetermined(self) -> None:
        (self.tasks / "t5").mkdir()
        (self.tasks / "t5" / "t5_2_bad.md").write_text("no frontmatter\n")
        e = self.ev(finished="5_1")
        self.assertFalse(e.determined)
        self.assertEqual(e.undetermined, ["skipped:t5_2:unparseable"])

    @unittest.skipIf(IS_ROOT, "root reads mode-000 files")
    def test_only_pending_child_unreadable_is_undetermined(self) -> None:
        os.chmod(self.kid(2), 0)
        e = self.ev()
        self.assertFalse(e.determined)
        self.assertEqual(e.undetermined, ["skipped:t5_2:unreadable"])

    def test_one_budget_shared_by_several_evaluations(self) -> None:
        self.kid(2, extra="xdeprepo: o\nxdeps: [1]\n")
        self.kid(3, extra="xdeprepo: o\nxdeps: [2]\n")
        clock, calls = FakeClock(), []
        budget = ts.ProbeBudget(3.0, clock)

        def slow(repo, tid, timeout):
            calls.append(tid)
            clock.now += timeout
            return None

        first = ns.evaluate(self.root, "5", budget=budget, probe=slow)
        second = ns.evaluate(self.root, "5", budget=budget, probe=slow)
        self.assertEqual(calls, ["1"], "the budget is spent once, across evaluations")
        self.assertFalse(first.determined or second.determined)


# --- evidence, title, base title ----------------------------------------------------

class FormatTests(Repo):
    def test_evidence_round_trip_and_malformed(self) -> None:
        self.kid(2)
        e = self.ev(finished="5_1", agent="5_2", agent_reason="why\nnot", agent_from="5_1")
        text = ns.evidence_text(e, now=T0, trigger="wrap-up t5_1", commit="abc1234",
                                observed_head="", wrapup="sources/x.txt#L1-L2", triage=3,
                                base_title="t5 P", title="t5 P ⟶ next: t5_2", item="created")
        f = ns.parse_evidence(text)
        self.assertEqual((f["recommendation"], f["agent_reason"], f["triage"], f["child"]),
                         ("t5_2", "why not", "c3", ["t5_2|Ready|eligible|-"]))
        self.assertIsNone(ns.parse_evidence("sitrep next sibling v1\nbad line\n"))
        self.assertIsNone(ns.parse_evidence("sitrep next sibling v1\nparent=t5\n"))
        self.assertIsNone(ns.parse_evidence(text.replace("v1", "v9", 1)))
        dup = text.replace("title=", "parent=t6\ntitle=", 1)
        self.assertIsNone(ns.parse_evidence(dup), "a repeated single key is malformed")

    def test_fit_title_bound(self) -> None:
        for n in range(2, 30):
            self.kid(n, extra="depends: [t9]\n", title=f"a fairly long child title {n}")
        e = self.ev()
        base = "t5 " + "very long parent title " * 12
        title = ns.fit_title(base, e, T0)
        self.assertLessEqual(len(title), st.MAX_TITLE)
        self.assertTrue(title.endswith("; 2026-12-02 10:00Z)"), title)
        self.assertIn(" more", title, "the detail list shrinks first")
        short = ns.fit_title("t5 P", e, T0)
        self.assertTrue(short.startswith("t5 P ⟶ next: none available ("))
        fields = ns.parse_evidence(ns.evidence_text(
            e, now=T0, trigger="refresh", commit="", observed_head="", wrapup="",
            triage=0, base_title=base, title=title, item="created"))
        self.assertEqual(len(fields["child"]), 28, "the full detail stays in the evidence")

    def test_long_rec_name_and_base(self) -> None:
        self.kid(2, title="n" * 300)
        e = self.ev()
        title = ns.fit_title("b" * 300, e, T0)
        self.assertLessEqual(len(title), st.MAX_TITLE)
        self.assertIn("…" + ns.SEPARATOR + "t5_2 (mechanical; 2026-12-02 10:00Z)", title)

    def test_base_title_of(self) -> None:
        latest = {"title": "Plan t5 ⟶ next: t5_2 (agent; x)", "base_title": "Plan t5",
                  "suffix_chars": str(len(" ⟶ next: t5_2 (agent; x)"))}
        no_len = dict(latest, suffix_chars="0")
        self.assertEqual(ns.base_title_of("Other ⟶ next: t5_2 (agent; x)", no_len),
                         "Other ⟶ next: t5_2 (agent; x)", "no recorded suffix: whole title")
        self.assertEqual(ns.base_title_of(latest["title"], latest), "Plan t5")
        renamed = "Plan t5 carefully ⟶ next: t5_2 (agent; x)"
        self.assertEqual(ns.base_title_of(renamed, latest), "Plan t5 carefully")
        self.assertEqual(ns.base_title_of("Just a reminder", latest), "Just a reminder")
        edited = "Plan t5 ⟶ next: my own note"
        self.assertEqual(ns.base_title_of(edited, latest), edited,
                         "a suffix the record did not generate is the user's")
        first = "Restore staging ⟶ next: get signoff"
        self.assertEqual(ns.base_title_of(first, None), first, "first attachment: whole title")
        truncated = {"title": "Plan t… ⟶ next: t5_2 (agent; x)", "base_title": "Plan t5 long",
                     "suffix_chars": "24"}
        self.assertEqual(ns.base_title_of(truncated["title"], truncated), "Plan t5 long")
        sep_in_child = {"title": "Plan t5 ⟶ next: t5_2 Deploy ⟶ next: verify (agent; x)",
                        "base_title": "Plan t5", "suffix_chars": "46"}
        self.assertEqual(ns.base_title_of(
            "Renamed ⟶ next: t5_2 Deploy ⟶ next: verify (agent; x)", sep_in_child), "Renamed")


# --- git order ---------------------------------------------------------------------

class OrderTests(Repo):
    def test_over_a_wrapup(self) -> None:
        r = commit(self.root, "r")
        newer = commit(self.root, "newer")
        latest = {"trigger": "wrap-up t5_1", "commit": r}
        self.assertTrue(ns.supersedes(self.root, latest, newer))
        self.assertFalse(ns.supersedes(self.root, latest, r), "the same commit")
        self.assertFalse(ns.supersedes(self.root, latest, self.c0), "an older commit")
        self.assertFalse(ns.supersedes(self.root, latest, "deadbeefdeadbeef"), "unknown sha")
        self.assertFalse(ns.supersedes(self.root, {"trigger": "wrap-up t5_1", "commit": "-"},
                                       newer), "missing key")
        git(self.root, "checkout", "-q", "-b", "side", self.c0)
        side = commit(self.root, "side")
        self.assertFalse(ns.supersedes(self.root, latest, side), "a diverged archive")

    def test_over_a_refresh(self) -> None:
        future = {"GIT_COMMITTER_DATE": "2030-01-01T00:00:00Z",
                  "GIT_AUTHOR_DATE": "2030-01-01T00:00:00Z"}
        visible = commit(self.root, "archived before the refresh", env=future)
        head = commit(self.root, "head at refresh")
        latest = {"trigger": "refresh", "observed_head": head}
        self.assertFalse(ns.supersedes(self.root, latest, visible),
                         "visible at the refresh, whatever its timestamp")
        self.assertFalse(ns.supersedes(self.root, latest, head))
        after = commit(self.root, "after")
        self.assertTrue(ns.supersedes(self.root, latest, after))
        git(self.root, "checkout", "-q", "-b", "side", visible)
        side = commit(self.root, "side")
        self.assertFalse(ns.supersedes(self.root, latest, side), "diverged from H")

    def test_task_data_repo_in_branch_mode(self) -> None:
        self.assertEqual(ns.task_data_repo(self.root), self.root)
        data = Path(self.root) / ".aitask-data"
        data.mkdir()
        git(data, "init", "-q")
        self.assertEqual(ns.task_data_repo(self.root), str(data))
        self.assertEqual(ns.observed_head(str(data)), "", "no commit yet")


# --- the record against the real writer -----------------------------------------------

class RecordTests(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.sdir = os.path.join(self.root, ".aitask-sitrep")
        self.store = sh.Store(self.root, self.sdir)
        self.store.load()

    def wr(self, *args, stdin: str = "") -> str:
        env = dict(os.environ, AITASK_SITREP_DIR=self.sdir)
        return subprocess.run([WRITER, *args], input=stdin, capture_output=True, text=True,
                              env=env, check=True).stdout

    def item(self, num):
        self.store.load()
        return self.store.items[num], self.store.contexts.get(num)

    def wrapup(self, finished: str, agent: str = "", triage: int = 0, now=T0, origin=None):
        c = commit(self.root, f"archive t{finished}")
        e = ns.evaluate(self.root, "5", finished=finished, agent=agent, agent_from=finished,
                        budget=ts.ProbeBudget(3.0))
        return ns.apply_record(self.store, self.root, "5", e, trigger=f"wrap-up t{finished}",
                               wrapup="-", commit=c, triage=triage,
                               origin=origin or [("task", f"t{finished}")], now=now), c

    def refresh(self, now=T1, probe=None):
        return ns.refresh(self.store, self.root, "5", budget=ts.ProbeBudget(3.0), probe=probe,
                          now=now)

    def test_create_then_update_keeps_initial_evidence(self) -> None:
        self.kid(2), self.kid(3)
        res, _ = self.wrapup("5_1", agent="5_3")
        self.assertEqual(res.action, "added")
        it, ctx = self.item(res.num)
        self.assertEqual((it.ref, it.group, it.kind), ("t5", "now", "task"))
        self.assertEqual(it.title, "t5 parent_thing ⟶ next: t5_3 Kid 3 (agent; 2026-12-02 10:00Z)")
        self.assertEqual(ctx.sources[0], ("task", "aitasks/t5_parent_thing.md"))
        self.kid(3, "Implementing")
        res2, c2 = self.wrapup("5_2", now=T1)
        self.assertEqual(res2.action, "updated")
        it, ctx = self.item(res.num)
        self.assertEqual(it.title, "t5 parent_thing ⟶ next: none available "
                         "(1 pending: t5_3 Implementing; 2026-12-02 11:00Z)")
        evs = ns.evidence_of(self.store, ctx, "5")
        self.assertEqual([e["trigger"] for _, e in evs], ["wrap-up t5_1", "wrap-up t5_2"])
        self.assertIn(("commit", c2), ctx.sources)

    def test_attach_keeps_an_existing_items_intent(self) -> None:
        self.kid(2)
        self.wr("add", "--kind", "task", "--title", "Remember to review t5's design",
                "--ref", "t5", "--group", "waiting", "--context-file", "-",
                stdin="- background: The user's own reminder.\n- origin: date=2026-12-01\n"
                      "- sources:\n  - file: docs/design.md\n")
        self.store.load()
        num = self.store.ref_owner("t5")
        res, _ = self.wrapup("5_1")
        self.assertEqual((res.num, res.action), (num, "updated"), "first attachment")
        it, ctx = self.item(num)
        self.assertEqual(it.title, "Remember to review t5's design ⟶ next: t5_2 Kid 2 "
                         "(mechanical; 2026-12-02 10:00Z)")
        self.assertEqual((it.group, ctx.background), ("waiting", "The user's own reminder."))
        self.assertEqual(ctx.sources[0], ("file", "docs/design.md"))
        # A second write does not double the suffix ...
        self.refresh()
        it, _ = self.item(num)
        self.assertEqual(it.title.count(ns.SEPARATOR), 1)
        # ... and a rename between two writes is kept.
        renamed = it.title.replace("Remember to review", "Review", 1)
        self.wr("update", f"c{num}", "--title", renamed)
        self.refresh()
        it, _ = self.item(num)
        self.assertTrue(it.title.startswith("Review t5's design ⟶ next: t5_2"), it.title)

    def test_first_attachment_keeps_a_separator_the_user_wrote(self) -> None:
        self.kid(2)
        self.wr("add", "--kind", "task", "--title", "Restore staging ⟶ next: get signoff",
                "--ref", "t5", "--context-file", "-",
                stdin="- background: x\n- origin: date=2026-12-01\n")
        self.assertEqual(self.refresh()[0].split("|")[2], "updated")
        it, _ = self.item(1)
        self.assertTrue(it.title.startswith(
            "Restore staging ⟶ next: get signoff ⟶ next: t5_2 Kid 2 (mechanical;"), it.title)
        self.refresh(now=datetime(2026, 12, 3, tzinfo=timezone.utc))
        it, _ = self.item(1)
        self.assertTrue(it.title.startswith(
            "Restore staging ⟶ next: get signoff ⟶ next: t5_2 Kid 2 (mechanical;"), it.title)
        self.assertEqual(it.title.count(ns.SEPARATOR), 2)

    def test_rename_with_a_separator_in_the_child_heading(self) -> None:
        self.kid(2, title="Deploy ⟶ next: verify")
        self.refresh()
        it, _ = self.item(1)
        self.assertEqual(it.title.count(ns.SEPARATOR), 2)
        renamed = "Parent renamed" + it.title[it.title.index(ns.SEPARATOR):]
        self.wr("update", "c1", "--title", renamed)
        self.refresh(now=datetime(2026, 12, 3, tzinfo=timezone.utc))
        it, _ = self.item(1)
        self.assertTrue(it.title.startswith(
            "Parent renamed ⟶ next: t5_2 Deploy ⟶ next: verify (mechanical; 2026-12-03"), it.title)
        self.assertEqual(it.title.count(ns.SEPARATOR), 2)

    def test_a_huge_evaluation_is_bounded_and_still_written(self) -> None:
        deps = ", ".join(f"t{9000 + i}" for i in range(60))
        for n in range(2, 402):
            self.kid(n, extra=f"depends: [{deps}]\n", title="a long child title " * 4)
        self.kid(402)
        line, _ = self.refresh()
        self.assertTrue(line.startswith("NEXT_SIBLING:t5|c1|added|t5_402|eligible|mechanical|"),
                        line)
        it, ctx = self.item(1)
        self.assertIn("⟶ next: t5_402", it.title)
        ptr, ev = ns.evidence_of(self.store, ctx, "5")[-1]
        text = self.store.read_retained(ptr)
        self.assertLessEqual(len(text.encode()), ns.EVIDENCE_MAX_BYTES)
        self.assertEqual(ev["abbreviated"], "yes")
        self.assertGreater(int(ev["child_omitted"]), 0)
        self.assertEqual(len(ev["child"]) + int(ev["child_omitted"]), 401)
        self.assertEqual(ev["recommendation"], "t5_402")

    def test_dismissed_record_is_never_touched(self) -> None:
        self.kid(2)
        res, _ = self.wrapup("5_1")
        self.wr("dismiss", f"c{res.num}")
        before = self.item(res.num)
        self.assertEqual(self.wrapup("5_3")[0].action, "kept_dismissed")
        self.assertEqual(self.refresh()[0], f"NEXT_SIBLING_KEPT:t5|c{res.num}|dismissed")
        self.assertEqual(self.item(res.num), before)

    def test_not_newer_wrapup_preserves_the_record(self) -> None:
        self.kid(2), self.kid(3)
        res, _ = self.wrapup("5_1")
        line, rc = self.refresh()
        self.assertEqual((line.split("|")[2], rc), ("updated", 0))
        before = self.item(res.num)
        old = self.c0                       # an archive the refresh already saw
        e = ns.evaluate(self.root, "5", finished="5_4", budget=ts.ProbeBudget(3.0))
        r = ns.apply_record(self.store, self.root, "5", e, trigger="wrap-up t5_4",
                            commit=old, now=T1)
        self.assertEqual((r.action, r.warns), ("kept_not_newer", ["next_sibling_not_newer:t5"]))
        self.assertEqual(self.item(res.num), before)

    def test_undetermined_never_replaces_a_record(self) -> None:
        self.kid(2, extra="xdeprepo: o\nxdeps: [1]\n")
        line, _ = self.refresh(probe=lambda *a: None)
        self.assertEqual(line, "NEXT_SIBLING_UNVERIFIED:t5|c1|unchecked:t5_2:o#1")
        it, _ = self.item(1)
        self.assertIn("⟶ next: unverified (t5_2 o#1 unchecked; 2026-12-02 11:00Z)", it.title)
        self.assertEqual(it.group, "waiting")
        line, _ = self.refresh(probe=lambda *a: "Done")
        self.assertTrue(line.startswith("NEXT_SIBLING:t5|c1|updated|t5_2|eligible|mechanical|"))
        self.assertTrue(line.endswith("|-"), "no incomplete checks")
        before = self.item(1)
        line, _ = self.refresh(probe=lambda *a: None, now=datetime(2026, 12, 3, tzinfo=timezone.utc))
        self.assertEqual(line, "NEXT_SIBLING_UNVERIFIED:t5|c1|unchecked:t5_2:o#1")
        self.assertEqual(self.item(1), before, "recommendation and time kept")

    def test_related_and_sources_stay_bounded(self) -> None:
        for n in range(2, 8):
            self.kid(n)
        t0 = int(self.wr("add", "--kind", "question", "--title", "triage 1")
                 .strip().split(":c")[1])
        res, _ = self.wrapup("5_1", triage=t0)
        self.wr("add", "--kind", "action", "--title", "user item", "--context-file", "-",
                stdin="- background: x\n- origin: date=2026-12-01\n")
        self.store.load()
        user = max(self.store.items)
        triages = []
        for n in range(2, 6):
            tri = int(self.wr("add", "--kind", "question", "--title", f"triage {n}")
                      .strip().split(":c")[1])
            triages.append(tri)
            self.store.load()
            it, ctx = self.item(res.num)
            if n == 2:
                body = st.ContextEntry(background=ctx.background, origin=ctx.origin,
                                       sources=ctx.sources, related=[user])
                self.wr("upsert-context", f"c{res.num}",
                        stdin="\n".join(body.body_lines()) + "\n")
                self.store.load()
            self.task(self.tasks / "t5" / f"t5_{n}_kid{n}.md", "Done")
            r, _ = self.wrapup(f"5_{n}", triage=tri)
            self.assertEqual(r.action, "updated")
        it, ctx = self.item(res.num)
        self.assertEqual(sorted(ctx.related), sorted([user, t0, triages[-1]]),
                         "the user link plus the initial and latest owned links only")
        self.assertEqual(len(ns.evidence_of(self.store, ctx, "5")), 2)
        self.assertLessEqual(len("\n".join(ctx.body_lines(1)).encode()), st.MAX_CONTEXT_BYTES)
        line, _ = self.refresh()
        self.assertTrue(line.startswith(f"NEXT_SIBLING:t5|c{res.num}|updated|t5_6|"))
        _, ctx = self.item(res.num)
        self.assertEqual(sorted(ctx.related), sorted([user, t0]),
                         "a refresh owns no triage link; the initial one stays")

    def test_refresh_carries_and_rechecks_the_agent_pick(self) -> None:
        self.kid(2), self.kid(3)
        self.wrapup("5_1", agent="5_3")
        line, _ = self.refresh()
        self.assertEqual(line.split("|")[3:6], ["t5_3", "eligible", "agent, re-checked"])
        self.kid(3, "Implementing")
        line, _ = self.refresh()
        self.assertEqual(line.split("|")[3:6], ["t5_2", "eligible", "mechanical"])

    def test_wrapup_agent_none_with_a_skipped_child_keeps_the_parent(self) -> None:
        (self.tasks / "t5").mkdir()
        (self.tasks / "t5" / "t5_2_bad.md").write_text("no frontmatter\n")
        b = types.SimpleNamespace(task="5_1", next_sibling="none", next_sibling_reason="",
                                  commit=commit(self.root))
        r = ns.record_wrapup(self.store, self.root, b, triage=0, wrapup="-", origin=[],
                             budget=ts.ProbeBudget(1.0))
        self.assertEqual(r.action, "added")
        self.assertIn("next_sibling_unverified:skipped:t5_2:unparseable", r.warns)
        it, _ = self.item(r.num)
        self.assertIn("⟶ next: unverified (", it.title)

    def test_refresh_with_an_undecodable_sole_child(self) -> None:
        (self.tasks / "t5").mkdir()
        (self.tasks / "t5" / "t5_2_bin.md").write_bytes(b"---\nstatus: Ready\n---\n\xff\n")
        self.assertEqual(self.refresh()[0],
                         "NEXT_SIBLING_UNVERIFIED:t5|c1|skipped:t5_2:undecodable")

    def test_an_owner_of_another_kind_is_left_alone(self) -> None:
        self.kid(2)
        self.wr("add", "--kind", "action", "--title", "Review t5's design first", "--ref", "t5",
                "--context-file", "-", stdin="- background: mine\n- origin: date=2026-12-01\n")
        before = self.item(1)
        res, _ = self.wrapup("5_1")
        self.assertEqual((res.num, res.action), (1, "kept_other_kind"))
        self.assertEqual(res.warns, ["next_sibling_ref_taken:t5:c1:action"])
        self.assertEqual(self.refresh()[0], "NEXT_SIBLING_KEPT:t5|c1|kind:action")
        self.assertEqual(self.item(1), before)

    def test_refresh_line_names_the_incomplete_checks(self) -> None:
        (self.tasks / "t5").mkdir()
        (self.tasks / "t5" / "t5_2_bad.md").write_text("no frontmatter\n")
        self.kid(3)
        self.assertEqual(self.refresh()[0], "NEXT_SIBLING:t5|c1|added|t5_3|eligible|"
                         "mechanical|2026-12-02T11:00:00Z|t5_2")
        self.kid(2)
        self.assertTrue(self.refresh()[0].endswith("|mechanical|2026-12-02T11:00:00Z|-"))

    def test_dry_replay_matches_apply_for_out_of_order_wrapups(self) -> None:
        self.kid(3)
        self.kid(4)
        old = commit(self.root, "archive t5_1")[:12]
        new = commit(self.root, "archive t5_2")[:12]

        def banner(task, sha, prose):
            return (f"{prose}\n\n✔ aitask workflow complete — t{task} kid\n"
                    f"  outcome: archived (commit {sha}) · pushed: yes\n"
                    f"  follow-ups created: none\n")
        data = (banner("5_2", new, "Newer run.") + "\n" + banner("5_1", old, "Older run.")).encode()

        def ns_lines(lines):
            out = []
            for line in lines:
                if "next_sibling" in line:
                    out.append(line.split("|", 1)[1])
                elif line.startswith("HARVEST_ITEM:") and line.endswith("|task|t5"):
                    out.append(line.split("|")[2])
            return out

        dry, _ = sc.dry_harvest(data, False, self.root, self.sdir,
                                first={"label": "capture", "agent": "a"})
        src = sh.Source(label="capture", data=data, root=self.root, agent="a",
                        date="2026-12-02")
        self.store.load()
        real = sh.Harvest(src, self.store)
        real.run()
        self.assertEqual(ns_lines(real.lines_out), ["added", "next_sibling_not_newer:t5", "exists"])
        self.assertEqual(ns_lines(dry.lines_out), ns_lines(real.lines_out))

    def test_refresh_none_lines(self) -> None:
        self.assertEqual(self.refresh()[0], "NEXT_SIBLING_NONE:t5|no_children")
        self.assertEqual(ns.refresh(self.store, self.root, "77", now=T1)[0],
                         "NEXT_SIBLING_NONE:t77|not_found")

    def test_record_wrapup_skips_a_parent_without_pending_children(self) -> None:
        b = types.SimpleNamespace(task="5_1", next_sibling="", next_sibling_reason="",
                                  commit=commit(self.root))
        r = ns.record_wrapup(self.store, self.root, b, triage=0, wrapup="-", origin=[],
                             budget=ts.ProbeBudget(1.0))
        self.assertEqual((r.num, r.action), (0, "none"))


if __name__ == "__main__":
    unittest.main()
