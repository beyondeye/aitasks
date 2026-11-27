"""Text of the `ait trails` highlight overlay (t2335_3) — `lib/trail_overlay`.

Pure: a computed `CriticalPath` in, the marker line of a card and the banner
row out. The widgets and the session lifecycle are covered in
tests/test_trails_app.py; this file pins the words, the qualifiers and the
banner's shedding order.

Run: python3 -m unittest tests.test_trail_overlay -v
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", ".aitask-scripts", "lib"))

import trail_critical_path as tcp  # noqa: E402
import trail_overlay as ov  # noqa: E402
from trail_critical_path import TaskState, critical_path  # noqa: E402

L = "proj"


def ref(n) -> str:
    text = str(n)
    return text if "#" in text else f"{L}#{text}"


def doc(*waves):
    return {"waves": [
        {"ordinal": i, "entries": [
            {"task": ref(t), "classification": cls} for t, cls in entries]}
        for i, entries in enumerate(waves, start=1)]}


def task(status="Ready", *deps, xdeps=()):
    return TaskState(tcp.OPEN, "", status, tuple(ref(d) for d in deps),
                     tuple(xdeps))


def compute(document, highlight, states, remote=None, pending=()):
    return critical_path(document, [ref(h) for h in highlight],
                         states={ref(k): v for k, v in states.items()},
                         remote=remote or {}, remote_pending=frozenset(pending),
                         local_project=L)


class FreshnessTests(unittest.TestCase):

    def test_from_the_drift_verdict(self):
        self.assertEqual(ov.overlay_freshness(None), ov.FRESH_CHECKING)
        self.assertEqual(ov.overlay_freshness(("CURRENT", [])),
                         ov.FRESH_CURRENT)
        self.assertEqual(ov.overlay_freshness(("STALE", [("x", "y", "z")])),
                         ov.FRESH_STALE)
        self.assertEqual(ov.overlay_freshness(("UNAVAILABLE:infra", [])),
                         ov.FRESH_UNKNOWN)


class CardNoteTests(unittest.TestCase):

    def note(self, result, n, **kwargs):
        kwargs.setdefault("local_project", L)
        return ov.overlay_for_entry(ref(n), result, **kwargs)

    def test_every_readiness_value_has_its_own_words(self):
        document = doc([(40, "core"), (1, "core"), (2, "core"), (3, "core"),
                        (4, "core"), (5, "core"), (6, "core"), (7, "core"),
                        ("other#9", "core"), (8, "core")])
        states = {
            1: task(), 2: task("Postponed"), 3: task("Implementing"),
            4: TaskState(tcp.DONE, "", "Done", None, ()),
            5: TaskState(tcp.RELEASED, "", "Implementing", (), ()),
            6: TaskState(tcp.UNRESOLVED, "unreadable"),
            7: task("Ready", 40, 8), 8: task(""),
            40: TaskState(tcp.DONE, tcp.REASON_BUNDLE, "Done", None, ()),
        }
        result = compute(document, [1, 2, 3, 4, 5, 6, 7, "other#9"], states,
                         remote={"other#9": "Ready"})
        want = {
            1: "★ direction · next",
            2: "★ direction · on hold (Postponed)",
            3: "★ direction · in progress",
            4: "★ direction · landed",
            5: "★ direction · cleared for dependents, awaiting landing",
            6: "★ direction · unresolved (unreadable)",
            7: "★ direction · blocked by 2 · t40 unresolved (bundled)",
            "other#9": "★ direction · readiness unverified (cross-repo)",
        }
        for n, text in want.items():
            with self.subTest(n=n):
                self.assertEqual(self.note(result, n),
                                 (ov.OVERLAY_HIGHLIGHT, text))
        # a path node (8: empty status) and cards outside the overlay
        self.assertEqual(self.note(result, 8),
                         (ov.OVERLAY_PATH, "» critical path · on hold (no status)"))
        self.assertEqual(self.note(result, 40), ("", ""))
        self.assertEqual(self.note(result, 999), ("", ""))

    def test_path_and_advisory_notes(self):
        document = doc([(1, "hard_prerequisite"), (2, "core"), (3, "core")],
                       [(4, "core")])
        states = {1: TaskState(tcp.RELEASED, "", "Implementing", (), ()),
                  2: task(), 3: task("Ready", 2), 4: task("Ready", 3)}
        result = compute(document, [4], states)
        self.assertEqual(self.note(result, 1),
                         (ov.OVERLAY_PATH, "» critical path · awaiting landing"))
        self.assertEqual(self.note(result, 3),
                         (ov.OVERLAY_PATH, "» critical path · blocked"))
        self.assertEqual(self.note(result, 2),
                         (ov.OVERLAY_PATH, "» critical path · next"))
        document = doc([(1, "core")], [(2, "core")])
        result = compute(document, [2], {1: task(), 2: task()})
        self.assertEqual(self.note(result, 1),
                         (ov.OVERLAY_ADVISORY, "› advisory predecessor"))

    def test_next_qualifiers(self):
        document = doc([(1, "core")])
        key = "other#7"
        plain = compute(document, [1], {1: task()})
        relying = compute(document, [1], {1: task("Ready", xdeps=[key])},
                          remote={key: "Done"}, pending=[key])
        cases = (
            (plain, ov.FRESH_CURRENT, "next"),
            (plain, ov.FRESH_STALE, "next? (trail stale)"),
            (plain, ov.FRESH_UNKNOWN, "next? (freshness unknown)"),
            (plain, ov.FRESH_CHECKING, "next? (checking…)"),
            (relying, ov.FRESH_CURRENT, "next? (rechecking cross-repo)"),
            (relying, ov.FRESH_STALE,
             "next? (trail stale; rechecking cross-repo)"),
        )
        for result, freshness, text in cases:
            with self.subTest(text=text):
                self.assertEqual(
                    self.note(result, 1, freshness=freshness),
                    (ov.OVERLAY_HIGHLIGHT, f"★ direction · {text}"))

    def test_without_states_only_the_highlight_is_claimed(self):
        marked = frozenset({ref(1)})
        self.assertEqual(self.note(None, 1, highlight=marked),
                         (ov.OVERLAY_HIGHLIGHT, "★ direction"))
        self.assertEqual(self.note(None, 2, highlight=marked), ("", ""))
        self.assertEqual(self.note(None, 1, highlight=marked,
                                   label="highlighted"),
                         (ov.OVERLAY_HIGHLIGHT, "★ highlighted"))
        # spelled with a `t`, as a trail may store it
        self.assertEqual(
            ov.overlay_for_entry(f"{L}#t1", None, highlight=marked)[0],
            ov.OVERLAY_HIGHLIGHT)

    def test_the_markers_are_distinct_from_every_other_card_glyph(self):
        glyphs = set(ov.OVERLAY_GLYPHS.values())
        self.assertEqual(len(glyphs), 3)
        self.assertFalse(glyphs & set("◆▲●⇄○✔⚠↗"))


class BannerTests(unittest.TestCase):

    def result(self):
        document = doc([(1, "hard_prerequisite"), (2, "core"), (3, "core"),
                        (5, "core"), (6, "core")], [(4, "core")])
        states = {1: task(), 2: task(), 3: task("Ready", 50, xdeps=["o#1"]),
                  4: task("Ready", 3), 5: TaskState(tcp.UNRESOLVED, "missing"),
                  6: task(), 50: task()}
        return compute(document, [4, 6, 5, 77], states)

    def banner(self, width=0, **kwargs):
        kwargs.setdefault("title", "Stabilize CI")
        kwargs.setdefault("direction", "ci")
        kwargs.setdefault("shown", 4)
        kwargs.setdefault("total", 4)
        kwargs.setdefault("result", self.result())
        kwargs.setdefault("freshness", ov.FRESH_CURRENT)
        kwargs.setdefault("local_project", L)
        return ov.overlay_banner_text(width, **kwargs)

    def test_every_segment_in_order(self):
        self.assertEqual(
            self.banner(),
            "★ direction: Stabilize CI · 4 highlighted · "
            "» 2 on the critical path · › 1 advisory · "
            "1 outside the trail (not followed) · "
            "1 cross-repo blocker (not followed) · 1 not in trail · "
            "1 unresolved · next t1, t6 · h clears")

    def test_head_variants_and_zero_segments(self):
        empty = compute(doc([(1, "core")]), [1], {1: task()})
        self.assertEqual(self.banner(result=empty, shown=1, total=1),
                         "★ direction: Stabilize CI · 1 highlighted · "
                         "next t1 · h clears")
        self.assertEqual(self.banner(result=empty, shown=1, total=1,
                                     title=""),
                         "★ direction: ci · 1 highlighted · next t1 · "
                         "h clears")
        self.assertEqual(self.banner(result=empty, shown=1, total=1,
                                     title="", direction=""),
                         "★ highlight · 1 highlighted · next t1 · h clears")

    def test_states_pending(self):
        self.assertEqual(self.banner(result=None),
                         "★ direction: Stabilize CI · 4 highlighted · "
                         "resolving task states… · h clears")
        self.assertIn("trail not loaded",
                      self.banner(result=None, pending_note="trail not loaded"))

    def test_next_qualifiers_and_many_next(self):
        empty = compute(doc([(1, "core"), (2, "core"), (3, "core")]),
                        [1, 2, 3], {1: task(), 2: task(), 3: task()})
        base = dict(result=empty, shown=3, total=3)
        self.assertIn("next t1, t2 +1 · h clears", self.banner(**base))
        self.assertIn("next t1, t2 +1 (trail stale — R refreshes)",
                      self.banner(freshness=ov.FRESH_STALE, **base))
        self.assertIn("next? t1, t2 +1 (freshness unknown)",
                      self.banner(freshness=ov.FRESH_UNKNOWN, **base))
        self.assertIn("next? t1, t2 +1 (checking…)",
                      self.banner(freshness=ov.FRESH_CHECKING, **base))
        key = "other#7"
        relying = compute(doc([(1, "core")]), [1],
                          {1: task("Ready", xdeps=[key])},
                          remote={key: "Done"}, pending=[key])
        text = self.banner(result=relying, shown=1, total=1)
        self.assertIn("rechecking 1 cross-repo prerequisite…", text)
        self.assertIn("next? t1 (rechecking cross-repo)", text)
        text = self.banner(result=relying, shown=1, total=1,
                           freshness=ov.FRESH_STALE)
        self.assertIn(
            "next? t1 (trail stale — R refreshes; rechecking cross-repo)",
            text)
        checking = compute(doc([(1, "core")]), [1],
                           {1: task("Ready", xdeps=[key, "other#8"])},
                           pending=[key, "other#8"])
        self.assertIn("checking 2 cross-repo prerequisites…",
                      self.banner(result=checking, shown=1, total=1))

    def test_shedding_keeps_the_count_and_elides_the_title_first(self):
        full = self.banner()
        self.assertEqual(self.banner(len(full)), full)
        self.assertEqual(self.banner(10_000), full)
        long_title = "A direction title that is rather long"
        wide = self.banner(title=long_title, shown=256, total=300)
        count = "256 highlighted (showing 256 of 300)"
        previous = None
        for width in range(len(wide), 10, -1):
            text = self.banner(width, title=long_title, shown=256, total=300)
            with self.subTest(width=width):
                self.assertIn(count, text)
                self.assertTrue(text.startswith("★ direction: "))
                if width >= len("★ direction: A direc… · " + count):
                    self.assertLessEqual(len(text), width)
                # segments only ever disappear from the right
                parts = text.split(" · ")
                if previous is not None:
                    self.assertLessEqual(len(parts), len(previous))
                    self.assertEqual(parts[2:], previous[2:len(parts)])
                previous = parts
        # the title is elided before any count is shed
        tight = len(wide) - 5
        text = self.banner(tight, title=long_title, shown=256, total=300)
        self.assertIn("…", text.split(" · ")[0])
        self.assertTrue(text.endswith("h clears"))
        # the floor: head (elided title) and the count, nothing else
        self.assertEqual(self.banner(5, title=long_title, shown=256,
                                     total=300),
                         "★ direction: A direc… · " + count)

    def test_wide_characters_are_measured_in_cells(self):
        text = self.banner(40, title="日本語のタイトルです", shown=1, total=1,
                           result=compute(doc([(1, "core")]), [1],
                                          {1: task()}))
        from rich.text import Text
        self.assertLessEqual(Text(text).cell_len, 40)
        self.assertIn("1 highlighted", text)

    def test_safe_text(self):
        self.assertEqual(ov.overlay_safe_text("a\x07b\x1bc\x7fd"),
                         "a�b�c�d")
        self.assertEqual(ov.overlay_safe_text("Ünï | ★"), "Ünï | ★")


if __name__ == "__main__":
    unittest.main()
