"""The pure critical-path function of a trail highlight set (t2335_3).

`trail_critical_path.critical_path` is handed a trail document, a highlight
set and the resolved state of every task; it does no I/O. These tests give it
states and remote statuses as plain dicts and pin the rule:

* which edges block (live `depends:`, saved fallback edges, earlier-wave
  `hard_prerequisite` entries, cross-repo prerequisites) and which only advise;
* what satisfies each edge kind (Done; gate-released for depends edges only; a
  bundle-only Done for everything except a live depends edge);
* the readiness of every highlighted member and path node, with NEXT meaning
  pick eligibility (status Ready and nothing known blocking).

Every call goes through `cp()`, which also asserts the invariants that must
hold for any input: one readiness from the allowed set per node, and a
`blocked` node always has a direct blocker.

Run: python3 -m unittest tests.test_trail_critical_path -v
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", ".aitask-scripts", "lib"))

import trail_critical_path as tcp  # noqa: E402
from trail_critical_path import TaskState, critical_path  # noqa: E402

L = "proj"


def ref(n) -> str:
    text = str(n)
    return text if "#" in text else f"{L}#{text}"


def entry(task, cls="core", depends=None):
    out = {"task": ref(task), "classification": cls,
           "snapshot": {"status": "Ready"}}
    if depends is not None:
        out["snapshot"]["depends"] = [ref(d) for d in depends]
    return out


def wave(ordinal, *entries):
    return {"ordinal": ordinal, "entries": list(entries)}


def trail(*waves, relations=()):
    return {"waves": list(waves),
            "relations": [{"from": ref(a), "to": ref(b), "type": kind}
                          for a, b, kind in relations]}


def task(status="Ready", *deps, xdeps=()):
    return TaskState(tcp.OPEN, "", status, tuple(ref(d) for d in deps),
                     tuple(xdeps))


DONE = TaskState(tcp.DONE, "", "Done", None, ())
BUNDLED = TaskState(tcp.DONE, tcp.REASON_BUNDLE, "Done", None, ())


def released(*deps):
    return TaskState(tcp.RELEASED, "", "Implementing",
                     tuple(ref(d) for d in deps), ())


def gone(reason="missing"):
    return TaskState(tcp.UNRESOLVED, reason)


def states(**by_id):
    """``states(t1=task(), t2=DONE)`` -> ``{"proj#1": …}``."""
    return {ref(key[1:]): value for key, value in by_id.items()}


HIGHLIGHT_READINESS = set(tcp.READINESS)
PATH_READINESS = set(tcp.READINESS) - {tcp.R_LANDED}


def cp(doc, highlight, st, remote=None, pending=()):
    result = critical_path(doc, [ref(h) for h in highlight], states=st,
                           remote=remote or {},
                           remote_pending=frozenset(pending), local_project=L)
    for node in result.highlighted:
        assert node.readiness in HIGHLIGHT_READINESS, node
    for node in result.path:
        assert node.readiness in PATH_READINESS, node
        assert node.state != tcp.DONE, node
    blocked_nodes = {e[0] for e in result.blocked_by}
    xdep_blocked = {row[0] for row in result.cross_repo if row[3]}
    for node in result.highlighted + result.path:
        if node.readiness == tcp.R_BLOCKED:
            assert node.ref in blocked_nodes or node.ref in xdep_blocked, node
    for node in result.highlighted:
        if node.readiness == tcp.R_BLOCKED:
            assert node.blockers, node
    for item in result.next_actionable:
        assert result.node(item).readiness == tcp.R_NEXT
    path_refs = {n.ref for n in result.path}
    assert not path_refs & {n.ref for n in result.highlighted}
    return result


def refs(nodes):
    return [n.ref for n in nodes]


def readiness(result, n):
    return result.node(ref(n)).readiness


class ShapeTests(unittest.TestCase):

    def test_chain(self):
        doc = trail(wave(1, entry(1), entry(2), entry(3)))
        st = states(t1=task(), t2=task("Ready", 1), t3=task("Ready", 2))
        r = cp(doc, [3], st)
        self.assertEqual(refs(r.path), [ref(1), ref(2)])
        self.assertEqual(r.next_actionable, (ref(1),))
        self.assertEqual(readiness(r, 3), tcp.R_BLOCKED)
        self.assertEqual(readiness(r, 2), tcp.R_BLOCKED)
        self.assertEqual([b[0] for b in r.highlighted[0].blockers],
                         [ref(2), ref(1)])
        self.assertEqual({n.via for n in r.path}, {tcp.VIA_DEPENDS})
        self.assertIn((ref(3), ref(2), tcp.VIA_DEPENDS, tcp.OPEN, ""),
                      r.blocked_by)
        self.assertIn((ref(2), ref(1), tcp.VIA_DEPENDS, tcp.OPEN, ""),
                      r.blocked_by)

    def test_diamond(self):
        doc = trail(wave(1, entry(1), entry(2), entry(3), entry(4)))
        st = states(t1=task(), t2=task("Ready", 1), t3=task("Ready", 1),
                    t4=task("Ready", 2, 3))
        r = cp(doc, [4], st)
        self.assertEqual(refs(r.path), [ref(1), ref(2), ref(3)])
        self.assertEqual(r.next_actionable, (ref(1),))
        self.assertEqual(len(r.highlighted[0].blockers), 3)

    def test_advisory_only_edges(self):
        doc = trail(wave(1, entry(1), entry(2)),
                    relations=[(1, 2, "advisory_precedes")])
        r = cp(doc, [2], states(t1=task(), t2=task()))
        self.assertEqual(r.path, ())
        self.assertEqual([a[0] for a in r.advisory], [ref(1)])
        self.assertEqual(r.next_actionable, (ref(2),))

    def test_other_relation_types_are_no_edges(self):
        doc = trail(wave(1, entry(1), entry(2), entry(3), entry(4)),
                    relations=[(1, 4, "coordinates_with"), (2, 4, "verifies"),
                               (3, 4, "informs")])
        r = cp(doc, [4], states(t1=task(), t2=task(), t3=task(), t4=task()))
        self.assertEqual((r.path, r.advisory), ((), ()))
        self.assertEqual(r.next_actionable, (ref(4),))

    def test_later_wave_highlight_follows_the_classification(self):
        doc = trail(
            wave(1, entry(1, "hard_prerequisite"), entry(2, "core"),
                 entry(3, "preferred_predecessor"), entry(4, "optional"),
                 entry(5, "coordination_only")),
            wave(2, entry(6), entry(7)))
        st = states(**{f"t{i}": task() for i in range(1, 8)})
        r = cp(doc, [6], st)
        self.assertEqual(refs(r.path), [ref(1)])
        self.assertEqual(r.path[0].via, tcp.VIA_WAVE)
        self.assertEqual([a[0] for a in r.advisory], [ref(2), ref(3)])
        self.assertEqual(readiness(r, 6), tcp.R_BLOCKED)
        self.assertEqual(r.next_actionable, (ref(1),))
        shown = set(refs(r.path)) | {a[0] for a in r.advisory}
        self.assertFalse(shown & {ref(4), ref(5), ref(7)})

    def test_optional_entry_with_a_hard_dependency_is_on_the_path(self):
        doc = trail(wave(1, entry(1, "optional")), wave(2, entry(2)))
        r = cp(doc, [2], states(t1=task(), t2=task("Ready", 1)))
        self.assertEqual(refs(r.path), [ref(1)])
        self.assertEqual(r.path[0].via, tcp.VIA_DEPENDS)

    def test_a_task_in_two_waves_uses_its_earliest(self):
        doc = trail(wave(1, entry(1, "hard_prerequisite"), entry(2)),
                    wave(2, entry(3, "hard_prerequisite")),
                    wave(3, entry(2)))
        r = cp(doc, [2], states(t1=task(), t2=task(), t3=task()))
        # wave 1 is where task 2 first appears: nothing earlier blocks it.
        self.assertEqual(r.path, ())
        self.assertEqual(r.highlighted[0].waves, (1, 3))
        self.assertEqual(r.next_actionable, (ref(2),))

    def test_done_predecessors_are_reported_not_on_the_path(self):
        doc = trail(wave(1, entry(1, "hard_prerequisite"), entry(2)),
                    wave(2, entry(3)))
        r = cp(doc, [3], states(t1=DONE, t2=DONE, t3=task("Ready", 2)))
        self.assertEqual(r.path, ())
        self.assertEqual([x[0] for x in r.landed], [ref(1), ref(2)])
        self.assertEqual(r.next_actionable, (ref(3),))

    def test_empty_highlight_is_an_empty_result(self):
        doc = trail(wave(1, entry(1)))
        self.assertEqual(cp(doc, [], states(t1=task())), tcp.CriticalPath())

    def test_lite_trail_without_relations_or_snapshots(self):
        doc = {"waves": [{"ordinal": 1, "entries": [
            {"task": ref(1), "classification": "hard_prerequisite"}]},
            {"ordinal": 2, "entries": [{"task": ref(2)}]}]}
        r = cp(doc, [2], states(t1=task(), t2=task()))
        self.assertEqual(refs(r.path), [ref(1)])

    def test_hand_edited_document_never_raises(self):
        doc = {"waves": [{"ordinal": "x", "entries": [{"task": ref(1)}]},
                         {"ordinal": 1, "entries": "nope"}, 7,
                         {"ordinal": 2, "entries": [
                             {"task": 12}, None, {"task": ref(2),
                                                  "snapshot": "bad"}]}],
               "relations": [{"from": ref(1)}, "x", {"from": 3, "to": None}]}
        r = cp(doc, [2], states(t2=task()))
        self.assertEqual(r.next_actionable, (ref(2),))
        self.assertEqual(cp(None, [2], {}).not_in_trail[0][0], ref(2))

    def test_two_highlighted_tasks_blocking_each_other(self):
        doc = trail(wave(1, entry(1), entry(2)))
        r = cp(doc, [1, 2], states(t1=task("Ready", 2), t2=task("Ready", 1)))
        self.assertEqual(r.path, ())
        self.assertEqual({n.readiness for n in r.highlighted}, {tcp.R_BLOCKED})
        self.assertEqual(r.next_actionable, ())

    def test_cycle_among_path_nodes(self):
        doc = trail(wave(1, entry(1), entry(2), entry(3)))
        st = states(t1=task("Ready", 2), t2=task("Ready", 1),
                    t3=task("Ready", 1))
        r = cp(doc, [3], st)
        self.assertEqual(refs(r.path), [ref(1), ref(2)])
        self.assertEqual(r.next_actionable, ())

    def test_canonicalization(self):
        doc = {"waves": [{"ordinal": 1, "entries": [
            {"task": f"{L}#t1"}, {"task": f"{L}#2"}]}]}
        st = states(t1=task(), t2=task("Ready", 1))
        for spelling in ("2", "t2", f"{L}#2", f"{L}#t2"):
            r = critical_path(doc, [spelling], states=st, remote={},
                              local_project=L)
            self.assertEqual(refs(r.highlighted), [ref(2)], spelling)
            self.assertEqual(refs(r.path), [ref(1)], spelling)
        self.assertIsNone(tcp.canonical_ref("12"))          # no project
        self.assertIsNone(tcp.canonical_ref("nope", L))
        self.assertEqual(tcp.canonical_ref("o#t3_1", L), "o#3_1")

    def test_duplicates_collapse_and_order_is_deterministic(self):
        doc = trail(wave(2, entry(10), entry(9)), wave(1, entry(30), entry(4)))
        st = states(t10=task("Ready", 30, 4, 9), t9=task(), t30=task(),
                    t4=task())
        a = cp(doc, [10, 10, "t10"], st)
        b = cp(doc, [10], dict(reversed(list(st.items()))))
        self.assertEqual(a, b)
        self.assertEqual(refs(a.path), [ref(4), ref(30), ref(9)])
        self.assertEqual(len(a.highlighted), 1)


class LiveVersusSavedEdgeTests(unittest.TestCase):

    def test_removed_live_dependency_is_superseded(self):
        doc = trail(wave(1, entry(1), entry(2, depends=[1])),
                    relations=[(1, 2, "hard_depends")])
        r = cp(doc, [2], states(t1=task(), t2=task()))
        self.assertEqual(r.superseded, ((ref(1), ref(2)),))
        self.assertEqual(r.path, ())
        self.assertEqual(r.next_actionable, (ref(2),))

    def test_added_live_dependency_blocks(self):
        doc = trail(wave(1, entry(1), entry(2, depends=[])))
        r = cp(doc, [2], states(t1=task(), t2=task("Ready", 1)))
        self.assertEqual(refs(r.path), [ref(1)])
        self.assertEqual(readiness(r, 2), tcp.R_BLOCKED)
        self.assertEqual(r.superseded, ())

    def test_unavailable_live_depends_fall_back_to_saved_edges(self):
        doc = trail(wave(1, entry(1), entry(3), entry(2, depends=[1])),
                    relations=[(3, 2, "hard_depends")])
        r = cp(doc, [2], states(t1=task(), t3=task(), t2=gone("unreadable")))
        self.assertEqual(refs(r.path), [ref(1), ref(3)])
        self.assertEqual(readiness(r, 2), tcp.R_UNRESOLVED)
        self.assertEqual(r.superseded, ())
        self.assertIn((ref(2), "unreadable"), r.unresolved)

    def test_a_ref_absent_from_states_is_unresolved(self):
        doc = trail(wave(1, entry(1), entry(2)))
        r = cp(doc, [2], states(t2=task("Ready", 1)))
        self.assertEqual(r.path[0].state, tcp.UNRESOLVED)
        self.assertEqual(r.path[0].reason, "not_resolved")
        self.assertEqual(r.next_actionable, ())

    def test_missing_and_unreadable_prerequisites_block(self):
        doc = trail(wave(1, entry(1, "hard_prerequisite"), entry(2)),
                    wave(2, entry(3)))
        st = states(t1=gone("missing"), t2=gone("unreadable"),
                    t3=task("Ready", 2))
        r = cp(doc, [3], st)
        self.assertEqual(refs(r.path), [ref(1), ref(2)])
        self.assertEqual({n.readiness for n in r.path}, {tcp.R_UNRESOLVED})
        self.assertEqual(readiness(r, 3), tcp.R_BLOCKED)
        self.assertEqual(r.next_actionable, ())

    def test_outside_prerequisites_are_reported_and_not_followed(self):
        doc = trail(wave(1, entry(1)))
        st = states(t1=task("Ready", 50), t50=task("Ready", 51),
                    t51=task("Ready", 52), t52=task("Ready", 53),
                    t53=task("Ready", 54), t54=task())
        r = cp(doc, [1], st)
        self.assertEqual(r.outside, ((ref(50), tcp.OPEN, ""),))
        self.assertEqual(r.path, ())
        self.assertEqual(readiness(r, 1), tcp.R_BLOCKED)
        self.assertEqual(r.next_actionable, ())      # 50 is never NEXT

    def test_done_outside_prerequisite_clears(self):
        doc = trail(wave(1, entry(1)))
        r = cp(doc, [1], states(t1=task("Ready", 50), t50=DONE))
        self.assertEqual(r.outside, ())
        self.assertEqual([x[0] for x in r.landed], [ref(50)])
        self.assertEqual(r.next_actionable, (ref(1),))

    def test_bad_dependency_token_blocks(self):
        doc = trail(wave(1, entry(1)))
        bad = f"{L}#?glob_"
        st = {ref(1): TaskState(tcp.OPEN, "", "Ready", (bad,), ()),
              bad: gone("bad_dep_token")}
        r = cp(doc, [1], st)
        self.assertEqual(r.outside, ((bad, tcp.UNRESOLVED, "bad_dep_token"),))
        self.assertEqual(readiness(r, 1), tcp.R_BLOCKED)


class SelfDependencyTests(unittest.TestCase):
    """A task that lists itself in `depends:` is blocked by the picker
    (`LocalDepResolver`: the task is not Done). The advice must agree."""

    def test_a_ready_task_depending_on_itself_is_never_next(self):
        doc = trail(wave(1, entry(1), entry(2)))
        r = cp(doc, [1], states(t1=task("Ready", 1), t2=task()))
        node = r.highlighted[0]
        self.assertEqual(node.readiness, tcp.R_BLOCKED)
        self.assertEqual(r.next_actionable, ())
        edge = (ref(1), tcp.VIA_DEPENDS, tcp.UNRESOLVED, tcp.REASON_SELF)
        self.assertEqual(node.blockers, (edge,))
        self.assertEqual(r.blocked_by, ((ref(1),) + edge,))
        self.assertEqual((r.path, r.outside), ((), ()))     # not followed

    def test_beside_a_real_dependency_and_on_a_path_node(self):
        doc = trail(wave(1, entry(1), entry(2), entry(3)))
        st = states(t1=task(), t2=task("Ready", 2, 1), t3=task("Ready", 2))
        r = cp(doc, [3], st)
        self.assertEqual(refs(r.path), [ref(1), ref(2)])
        self.assertEqual(readiness(r, 2), tcp.R_BLOCKED)
        self.assertEqual(r.next_actionable, (ref(1),))
        self.assertIn((ref(2), ref(2), tcp.VIA_DEPENDS, tcp.UNRESOLVED,
                       tcp.REASON_SELF), r.blocked_by)
        # the highlighted task's transitive blockers name the invalid edge once
        self.assertEqual(
            [b for b in r.highlighted[0].blockers
             if b[3] == tcp.REASON_SELF],
            [(ref(2), tcp.VIA_DEPENDS, tcp.UNRESOLVED, tcp.REASON_SELF)])
        # once the real dependency lands, the self-edge alone still blocks
        st = states(t1=DONE, t2=task("Ready", 2, 1), t3=task("Ready", 2))
        r = cp(doc, [3], st)
        self.assertEqual(readiness(r, 2), tcp.R_BLOCKED)
        self.assertEqual(r.next_actionable, ())

    def test_a_done_or_non_member_task_with_a_self_dependency(self):
        doc = trail(wave(1, entry(1)))
        done = TaskState(tcp.DONE, "", "Done", (ref(1),), ())
        r = cp(doc, [1], states(t1=done))
        self.assertEqual(r.highlighted[0].readiness, tcp.R_LANDED)
        self.assertEqual(r.blocked_by, ())
        # A non-member highlight's records name trail MEMBERS only, and it
        # is not one: no self-dependency record, the member edge stays.
        r = cp(doc, [90], states(t1=task(), t90=task("Ready", 90, 1)))
        self.assertEqual(
            r.blocked_by,
            ((ref(90), ref(1), tcp.VIA_DEPENDS, tcp.OPEN, ""),))
        self.assertEqual(r.next_actionable, (ref(1),))
        # ... and with ONLY the self-dependency, nothing at all.
        r = cp(doc, [90], states(t1=task(), t90=task("Ready", 90)))
        self.assertEqual((r.blocked_by, r.path, r.outside), ((), (), ()))
        self.assertEqual([n[0] for n in r.not_in_trail], [ref(90)])


class ReleasedTests(unittest.TestCase):

    def test_released_clears_depends_edges_but_not_wave_order(self):
        doc = trail(wave(1, entry(1, "hard_prerequisite"), entry(2)),
                    wave(2, entry(3)))
        st = states(t1=released(), t2=task("Ready", 1), t3=task())
        r = cp(doc, [2, 3], st)
        self.assertEqual(readiness(r, 2), tcp.R_NEXT)
        self.assertEqual(readiness(r, 3), tcp.R_BLOCKED)
        self.assertEqual(refs(r.path), [ref(1)])
        self.assertEqual(readiness(r, 1), tcp.R_RELEASED)
        self.assertEqual(r.path[0].via, tcp.VIA_WAVE)
        self.assertEqual(r.next_actionable, (ref(2),))
        self.assertEqual(r.landed, ())
        self.assertEqual(r.released, ())      # reported once, as a path node

    def test_released_predecessor_reached_by_depends_only(self):
        doc = trail(wave(1, entry(1), entry(2)))
        r = cp(doc, [2], states(t1=released(), t2=task("Ready", 1)))
        self.assertEqual([x[0] for x in r.released], [ref(1)])
        self.assertEqual(r.path, ())
        self.assertEqual(r.next_actionable, (ref(2),))


class ReadinessTests(unittest.TestCase):

    def test_next_is_pick_eligibility(self):
        doc = trail(wave(1, entry(1), entry(2), entry(3), entry(4), entry(5)))
        st = states(t1=task("Ready"), t2=task("Postponed"),
                    t3=task("Implementing"), t4=task("Editing"), t5=task(""))
        r = cp(doc, [1, 2, 3, 4, 5], st)
        self.assertEqual([n.readiness for n in r.highlighted],
                         [tcp.R_NEXT, tcp.R_ON_HOLD, tcp.R_IN_PROGRESS,
                          tcp.R_ON_HOLD, tcp.R_ON_HOLD])
        self.assertEqual(r.next_actionable, (ref(1),))
        self.assertEqual(r.highlighted[1].status, "Postponed")

    def test_a_postponed_task_with_a_blocker_is_blocked(self):
        doc = trail(wave(1, entry(1), entry(2)))
        r = cp(doc, [2], states(t1=task(), t2=task("Postponed", 1)))
        self.assertEqual(readiness(r, 2), tcp.R_BLOCKED)

    def test_highlighted_done_task_is_landed_and_not_expanded(self):
        doc = trail(wave(1, entry(1), entry(2, depends=[1])),
                    relations=[(1, 2, "hard_depends")])
        r = cp(doc, [2], states(t1=task(), t2=DONE))
        node = r.highlighted[0]
        self.assertEqual((node.readiness, node.blockers), (tcp.R_LANDED, ()))
        self.assertEqual((r.path, r.next_actionable, r.blocked_by),
                         ((), (), ()))

    def test_highlighted_released_task(self):
        doc = trail(wave(1, entry(1), entry(2)))
        r = cp(doc, [2], states(t1=task(), t2=released(1)))
        self.assertEqual(readiness(r, 2), tcp.R_RELEASED)
        # Expanded: what it still waits on is on the path, but a released node
        # is never `blocked`, so it prints no direct-blocker edge.
        self.assertEqual(refs(r.path), [ref(1)])
        self.assertEqual(r.blocked_by, ())
        self.assertEqual([b[0] for b in r.highlighted[0].blockers], [ref(1)])
        self.assertEqual(r.next_actionable, (ref(1),))

    def test_unknown_state_raises(self):
        doc = trail(wave(1, entry(1)))
        with self.assertRaises(ValueError):
            cp(doc, [1], {ref(1): TaskState("bogus")})


class CrossRepoTests(unittest.TestCase):
    KEY = "other#7"

    def run_with(self, remote=None, pending=()):
        doc = trail(wave(1, entry(1)))
        return cp(doc, [1], states(t1=task("Ready", xdeps=[self.KEY])),
                  remote=remote, pending=pending)

    def test_open_remote_prerequisite_blocks(self):
        r = self.run_with({self.KEY: "Implementing"})
        self.assertEqual(readiness(r, 1), tcp.R_BLOCKED)
        self.assertEqual(r.cross_repo,
                         ((ref(1), self.KEY, "Implementing", True),))
        self.assertEqual(r.highlighted[0].blockers[0][:2],
                         (self.KEY, tcp.VIA_XDEP))
        self.assertEqual(r.next_actionable, ())

    def test_done_remote_prerequisite_clears(self):
        r = self.run_with({self.KEY: "Done"})
        self.assertEqual(r.cross_repo, ((ref(1), self.KEY, "Done", False),))
        self.assertEqual(r.next_actionable, (ref(1),))
        self.assertFalse(r.highlighted[0].rechecking)

    def test_unchecked_and_pending_keys_block(self):
        r = self.run_with()
        self.assertEqual(r.cross_repo[0][2:], (tcp.X_UNCHECKED, True))
        self.assertEqual(readiness(r, 1), tcp.R_BLOCKED)
        r = self.run_with(pending=[self.KEY])
        self.assertEqual(r.cross_repo[0][2:], (tcp.X_CHECKING, True))
        self.assertEqual(r.checking, (self.KEY,))
        self.assertEqual(r.next_actionable, ())

    def test_not_found_and_unreachable_block(self):
        for status in ("NOT_FOUND", ""):
            r = self.run_with({self.KEY: status})
            self.assertTrue(r.cross_repo[0][3], status)
            self.assertEqual(readiness(r, 1), tcp.R_BLOCKED)

    def test_cached_done_being_rechecked_qualifies_next(self):
        r = self.run_with({self.KEY: "Done"}, pending=[self.KEY])
        node = r.highlighted[0]
        self.assertEqual(node.readiness, tcp.R_NEXT)   # old evidence decides
        self.assertTrue(node.rechecking)
        self.assertEqual(r.rechecking, (self.KEY,))
        self.assertEqual(r.checking, ())

    def test_foreign_member_resolved_from_remote(self):
        doc = trail(wave(1, entry("other#7", "hard_prerequisite")),
                    wave(2, entry(1)))
        st = states(t1=task())
        r = cp(doc, [1], st, remote={"other#7": "Done"})
        self.assertEqual(r.next_actionable, (ref(1),))
        self.assertEqual([x[0] for x in r.landed], ["other#7"])
        r = cp(doc, [1], st, remote={"other#7": "Ready"})
        self.assertEqual(refs(r.path), ["other#7"])
        self.assertEqual(r.path[0].readiness, tcp.R_UNVERIFIED)
        self.assertEqual(readiness(r, 1), tcp.R_BLOCKED)
        r = cp(doc, [1], st)
        self.assertEqual((r.path[0].state, r.path[0].reason),
                         (tcp.UNRESOLVED, tcp.X_UNCHECKED))

    def test_rechecked_foreign_member_flags_its_dependent(self):
        doc = trail(wave(1, entry("other#7", "hard_prerequisite")),
                    wave(2, entry(1)))
        r = cp(doc, [1], states(t1=task()), remote={"other#7": "Done"},
               pending=["other#7"])
        self.assertEqual(readiness(r, 1), tcp.R_NEXT)
        self.assertTrue(r.highlighted[0].rechecking)

    def test_highlighted_foreign_ready_member_is_unverified(self):
        doc = trail(wave(1, entry("other#7")))
        r = cp(doc, ["other#7"], {}, remote={"other#7": "Ready"})
        node = r.highlighted[0]
        self.assertEqual((node.readiness, node.blockers),
                         (tcp.R_UNVERIFIED, ()))
        self.assertEqual((r.next_actionable, r.blocked_by), ((), ()))

    def test_foreign_saved_prerequisite_without_a_card_is_probed(self):
        """A foreign member's dependencies are only known from the saved
        evidence. A foreign task named there has no card, so nothing else
        would put it in the probe set — and unprobed it reads as a blocker."""
        doc = trail(wave(1, entry("other#7", depends=["other#5"]),
                         entry("far#2")),
                    relations=[("third#9", "far#2", "hard_depends")])
        keys = tcp.remote_keys(doc, {}, local_project=L)
        self.assertEqual(keys, {"other#7": ("other", "7"),
                                "other#5": ("other", "5"),
                                "far#2": ("far", "2"),
                                "third#9": ("third", "9")})
        base = {"other#7": "Ready", "far#2": "Ready"}
        # unprobed: a blocker, visibly unchecked
        r = cp(doc, ["other#7"], {}, remote=base)
        self.assertEqual(r.highlighted[0].readiness, tcp.R_BLOCKED)
        self.assertEqual(r.outside,
                         (("other#5", tcp.UNRESOLVED, tcp.X_UNCHECKED),))
        # with the probe set above: Done clears, anything else blocks
        r = cp(doc, ["other#7", "far#2"], {},
               remote=dict(base, **{"other#5": "Done", "third#9": "Ready"}))
        self.assertEqual(r.node("other#7").readiness, tcp.R_UNVERIFIED)
        self.assertEqual(r.node("far#2").readiness, tcp.R_BLOCKED)
        self.assertEqual(r.outside, (("third#9", tcp.OPEN, ""),))
        self.assertEqual([x[0] for x in r.landed], ["other#5"])
        # a prerequisite of that prerequisite is not followed
        self.assertNotIn("other#4", keys)

    def test_local_saved_prerequisites_are_not_probe_keys(self):
        doc = trail(wave(1, entry(1, depends=[50])),
                    relations=[(60, 1, "hard_depends")])
        self.assertEqual(tcp.remote_keys(doc, {}, local_project=L), {})

    def test_remote_keys_cover_members_and_xdeps_only(self):
        doc = trail(wave(1, entry(1), entry("other#7"), entry(2)))
        st = states(t1=task("Ready", 50, xdeps=["x#1"]), t2=DONE,
                    t50=task("Ready", xdeps=["x#9"]))
        self.assertEqual(
            tcp.remote_keys(doc, st, local_project=L),
            {"other#7": ("other", "7"), "x#1": ("x", "1")})


class BundledAndNonMemberTests(unittest.TestCase):
    """The fixtures the t2367 rule review added."""

    def test_a_live_edge_from_a_bundle_only_task_blocks(self):
        doc = trail(wave(1, entry(40), entry(1)))
        r = cp(doc, [1], states(t40=BUNDLED, t1=task("Ready", 40)))
        self.assertEqual(readiness(r, 1), tcp.R_BLOCKED)
        self.assertEqual(r.blocked_by,
                         ((ref(1), ref(40), tcp.VIA_DEPENDS, tcp.UNRESOLVED,
                           tcp.REASON_BUNDLED),))
        self.assertEqual(r.next_actionable, ())
        self.assertEqual(r.landed, ((ref(40), (1,), tcp.REASON_BUNDLE),))
        self.assertEqual(r.path, ())

    def test_b_wave_edge_from_a_bundle_only_task_is_satisfied(self):
        doc = trail(wave(1, entry(40, "hard_prerequisite")), wave(2, entry(1)))
        r = cp(doc, [1], states(t40=BUNDLED, t1=task()))
        self.assertEqual(r.next_actionable, (ref(1),))
        self.assertEqual(r.blocked_by, ())

    def test_c_saved_fallback_edge_from_a_bundle_only_task_is_satisfied(self):
        doc = trail(wave(1, entry(40), entry(1, depends=[40]),
                         entry("other#7", depends=[40])),
                    relations=[(40, 1, "hard_depends")])
        r = cp(doc, [1, "other#7"], states(t40=BUNDLED, t1=gone("unreadable")),
               remote={"other#7": "Ready"})
        self.assertEqual(readiness(r, 1), tcp.R_UNRESOLVED)
        self.assertEqual(r.node("other#7").readiness, tcp.R_UNVERIFIED)
        self.assertEqual(r.blocked_by, ())

    def test_d_non_member_highlight_depending_on_an_open_member(self):
        doc = trail(wave(1, entry(1)))
        st = states(t1=task(), t90=task("Ready", 1, 91, xdeps=["x#1"]),
                    t91=task())
        r = cp(doc, [90], st)
        self.assertEqual(r.not_in_trail, ((ref(90), tcp.OPEN, ""),))
        self.assertEqual(r.highlighted, ())
        self.assertEqual(refs(r.path), [ref(1)])
        self.assertEqual(r.blocked_by,
                         ((ref(90), ref(1), tcp.VIA_DEPENDS, tcp.OPEN, ""),))
        self.assertEqual(r.next_actionable, (ref(1),))   # the member, never 90
        self.assertEqual(r.outside, ())                  # its outside deps: unreported
        self.assertEqual(r.cross_repo, ())
        self.assertNotIn("x#1", tcp.remote_keys(doc, st, local_project=L))

    def test_e_non_member_highlight_with_a_satisfied_prerequisite(self):
        doc = trail(wave(1, entry(3), entry(2)))
        base = {"t3": task(), "t90": task("Ready", 2)}
        r = cp(doc, [90], states(t2=DONE, **base))
        self.assertEqual([x[0] for x in r.landed], [ref(2)])
        self.assertEqual((r.path, r.blocked_by, r.next_actionable),
                         ((), (), ()))
        r = cp(doc, [90], states(t2=released(3), **base))
        self.assertEqual([x[0] for x in r.released], [ref(2)])
        self.assertEqual((r.path, r.blocked_by, r.next_actionable),
                         ((), (), ()))
        r = cp(doc, [90], states(t2=BUNDLED, **base))
        self.assertEqual(r.landed, ((ref(2), (1,), tcp.REASON_BUNDLE),))
        self.assertEqual(r.blocked_by,
                         ((ref(90), ref(2), tcp.VIA_DEPENDS, tcp.UNRESOLVED,
                           tcp.REASON_BUNDLED),))
        self.assertEqual((r.path, r.next_actionable), ((), ()))

    def test_f_completed_non_member_highlight_is_not_expanded(self):
        doc = trail(wave(1, entry(2)))
        for own in (TaskState(tcp.DONE, "", "Done", (ref(2),), ()), BUNDLED,
                    gone("missing")):
            r = cp(doc, [90], states(t2=task(), t90=own))
            self.assertEqual(r.not_in_trail, ((ref(90), own.state, own.reason),))
            self.assertEqual((r.path, r.blocked_by, r.next_actionable),
                             ((), (), ()), own)
        # control: the emptiness above comes from the highlight's own state.
        r = cp(doc, [90], states(t2=task(), t90=task("Ready", 2)))
        self.assertEqual(refs(r.path), [ref(2)])
        self.assertEqual(r.next_actionable, (ref(2),))

    def test_mixed_tree_outside_highlight_member_bundled_prerequisite(self):
        doc = trail(wave(1, entry(40), entry(2)))
        st = states(t90=task("Ready", 2), t2=task("Ready", 40), t40=BUNDLED)
        r = cp(doc, [90], st)
        self.assertEqual(r.not_in_trail, ((ref(90), tcp.OPEN, ""),))
        self.assertEqual(refs(r.path), [ref(2)])
        self.assertEqual(readiness(r, 2), tcp.R_BLOCKED)
        self.assertEqual(r.blocked_by, (
            (ref(2), ref(40), tcp.VIA_DEPENDS, tcp.UNRESOLVED,
             tcp.REASON_BUNDLED),
            (ref(90), ref(2), tcp.VIA_DEPENDS, tcp.OPEN, "")))
        self.assertEqual(r.landed, ((ref(40), (1,), tcp.REASON_BUNDLE),))
        self.assertEqual(r.next_actionable, ())

    def test_released_member_with_a_bundled_dependency_stays_released(self):
        doc = trail(wave(1, entry(40), entry(2)))
        r = cp(doc, [2], states(t2=released(40), t40=BUNDLED))
        node = r.highlighted[0]
        self.assertEqual(node.readiness, tcp.R_RELEASED)
        self.assertEqual(r.blocked_by, ())
        self.assertEqual(node.blockers,
                         ((ref(40), tcp.VIA_DEPENDS, tcp.UNRESOLVED,
                           tcp.REASON_BUNDLED),))

    def test_unparseable_highlight_is_reported(self):
        doc = trail(wave(1, entry(1)))
        r = critical_path(doc, ["what?"], states={}, remote={},
                          local_project=L)
        self.assertEqual(r.not_in_trail,
                         (("what?", tcp.UNRESOLVED, "bad_ref"),))


class TrailRefsTests(unittest.TestCase):

    def test_trail_refs_are_the_local_refs_the_advice_can_touch(self):
        doc = trail(wave(1, entry(1, depends=[50]), entry("other#7")),
                    relations=[(60, 1, "hard_depends"),
                               ("other#8", 1, "advisory_precedes")])
        self.assertEqual(tcp.trail_refs(doc, ["t9", "other#3"],
                                        local_project=L),
                         {ref(1), ref(50), ref(60), ref(9)})


if __name__ == "__main__":
    unittest.main()
