"""lib/priority_state.py: the state reader, the change stamp, the board's write
and the values the shell asks it to check."""
from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LIB = REPO_ROOT / ".aitask-scripts" / "lib"
sys.path.insert(0, str(LIB))

import priority_state as ps  # noqa: E402
from task_yaml import parse_frontmatter, serialize_frontmatter  # noqa: E402

DATE = "2026-12-24 10:15"


class StateTests(unittest.TestCase):

    def test_state_table(self):
        table = [
            ({"priority_verified_at": DATE}, "verified"),
            ({"priority_verified_at": DATE, "followup_kind": "docs_gap"}, "verified"),
            ({"followup_kind": "docs_gap"}, "unverified"),
            ({"followup_kind": "not_a_kind"}, "unverified"),
            ({"followup_kind": ""}, "assumed"),
            ({}, "assumed"),
        ]
        for meta, want in table:
            with self.subTest(meta=meta):
                self.assertEqual(ps.priority_state(meta), want)

    def test_malformed_date_is_never_verified(self):
        for bad in ("", "yes", "2026-12-24", "2026-13-24 10:15", "2026-02-30 10:15",
                    DATE + ":00", DATE + "\n", " " + DATE, "2026-1-24 10:15",
                    None, True, 20261224, [DATE], {"a": 1},
                    "٢٠٢٦-12-24 10:15"):
            with self.subTest(bad=bad):
                self.assertEqual(ps.priority_state({"priority_verified_at": bad}),
                                 "assumed")
                self.assertEqual(ps.priority_state({"priority_verified_at": bad,
                                                    "followup_kind": "docs_gap"}),
                                 "unverified")


class StampTests(unittest.TestCase):

    def test_format_and_clock(self):
        before = time.time_ns() // 1_000_000
        stamp = ps.new_change_stamp()
        after = time.time_ns() // 1_000_000
        self.assertRegex(stamp, r"\A\d{13}-[0-9a-f]{8}\Z")
        self.assertTrue(before <= ps.parse_change_stamp(stamp)[0] <= after)
        self.assertEqual(len({ps.new_change_stamp() for _ in range(50)}), 50)

    def test_order_and_malformed(self):
        order = ["1766561460123-00000000", "1766561460123-9f3a1c02",
                 "1766561460124-00000000"]
        self.assertEqual(sorted(reversed(order), key=ps.parse_change_stamp), order)
        for bad in (None, 1766561460123, "", "1766561460123", "1766561460-9f3a1c02",
                    "1766561460123-9F3A1C02", "1766561460123-9f3a1c02\n"):
            with self.subTest(bad=bad):
                self.assertIsNone(ps.parse_change_stamp(bad))


class BoardWriteTests(unittest.TestCase):
    TEXT = ("---\npriority: medium\neffort: low\nstatus: Ready\n"
            "priority_reasons: [cleanup]\npriority_explanation: old text\n---\nBody\n")

    def _apply(self, level):
        meta, body, order = parse_frontmatter(self.TEXT)
        ps.apply_user_priority(meta, order, level)
        return meta, serialize_frontmatter(meta, body, order)

    def test_changed_level(self):
        meta, text = self._apply("low")
        self.assertEqual(ps.priority_state(meta), "verified")
        self.assertNotIn("cleanup", text)
        self.assertNotIn("old text", text)
        self.assertRegex(text, r"\A---\npriority: low\npriority_changed_at: \d{13}-")

    def test_same_level_keeps_the_reasoning_and_moves_the_group(self):
        meta, text = self._apply("medium")
        keys = [line.split(":")[0] for line in text.split("---")[1].split("\n") if line]
        self.assertEqual(keys[:5], list(ps.PRIORITY_GROUP_FIELDS))
        self.assertEqual(keys[5:], ["effort", "status"])

    def test_written_values_read_back_as_the_same_strings(self):
        meta, text = self._apply("medium")
        self.assertEqual(parse_frontmatter(text)[0], meta)


class ShellValueTests(unittest.TestCase):

    def test_reasons(self):
        self.assertEqual(ps.canonical_reasons("cleanup, edge_case,cleanup"),
                         "edge_case,cleanup")
        with self.assertRaisesRegex(ValueError, "nope"):
            ps.canonical_reasons("cleanup,nope")

    def test_explanation_survives_the_yaml_reader_and_writer(self):
        for text in ('say "hi" \\ # not a comment: really', "naïve — ✓ 🎯", "- [x] 'a'",
                     "null", "---", "é" * 500, "🎯" * 250, "word " * 99 + "end"):
            with self.subTest(text=text[:20]):
                doc = f"---\npriority: low\npriority_explanation: " \
                      f"{ps.quoted_explanation(text)}\n---\nBody\n"
                meta, body, order = parse_frontmatter(doc)
                self.assertEqual(meta["priority_explanation"], text)
                again = serialize_frontmatter(meta, body, order)
                # One physical line, which is all the shell parser can read.
                self.assertEqual(len(again.split("\n")), len(doc.split("\n")), again)
                self.assertEqual(parse_frontmatter(again)[0], meta)

    def test_explanation_refusals(self):
        self.assertEqual(ps.quoted_explanation("  \n "), "")
        for bad in ("a\nb", "a\tb", "a\x00b", "a\x85b", "a\u2028b", "a\x7fb",
                    "\udc80", "a\ufeffb", "x" * 501):
            with self.subTest(bad=bad[:5]), self.assertRaises(ValueError):
                ps.quoted_explanation(bad)

    def test_requoting_reads_every_spelling_of_the_same_text(self):
        for raw in ("Blocks UI", '"Blocks UI"', "'Blocks UI'"):
            self.assertEqual(ps.requoted_explanation(raw),
                             ps.quoted_explanation("Blocks UI"))
        for raw in ("[a]", "12", "null", '"open'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                ps.requoted_explanation(raw)

    def test_only_calendar_dates(self):
        for good in (DATE, "2028-02-29 09:00"):
            self.assertEqual(ps.checked_date(good), good)
        for bad in ("2026-02-30 09:00", "2026-02-29 09:00", "2026-04-31 09:00", "now", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ps.checked_date(bad)

    def test_command_line(self):
        def run(*args):
            return subprocess.run([sys.executable, str(LIB / "priority_state.py"), *args],
                                  capture_output=True, text=True)
        self.assertRegex(run("--stamp").stdout, r"\A\d{13}-[0-9a-f]{8}\n\Z")
        self.assertEqual(run("--check-reasons", "cleanup").stdout, "cleanup\n")
        self.assertEqual(json.loads(run("--quote-explanation", "a: b").stdout), "a: b")
        bad = run("--check-reasons", "nope")
        self.assertEqual((bad.returncode, bad.stdout), (1, ""))
        self.assertEqual(run().returncode, 2)


if __name__ == "__main__":
    unittest.main()
