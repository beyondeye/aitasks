#!/usr/bin/env python3
"""``ait frozen drop <id> --expect-instance T --expect-digest D``: a drop bound to
the frozen CAPTURE somebody approved, whether its viewer is open or closed.

Real records, registry, lease, harvest and receipt in a scratch repository;
only tmux is absent (these agents' viewers are closed). Pinned: a mismatch is
refused under the lease, before the harvest, with the lease given back and
everything kept; a match drops; a drop without the expectation takes no new step.

Run: ~/.aitask/venv/bin/python -m pytest tests/test_frozen_capture_bound_drop.py -q
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import unittest
from unittest import mock

import test_frozen_processing as tfp  # noqa: E402  (helpers only)

import agent_freeze  # noqa: E402
import agent_sessions  # noqa: E402

EMPTY = hashlib.sha256(b"").hexdigest()


class CaptureBoundDropTests(tfp.Case):
    def setUp(self):
        super().setUp()
        self.harvests: list = []
        real = agent_freeze._harvest_record

        def harvest(rid, timeout):
            self.harvests.append(rid)
            return real(rid, timeout)
        for patcher in (
                mock.patch.dict(os.environ, self.env, clear=True),
                mock.patch.object(agent_freeze, "_harvest_record", harvest),
                mock.patch.object(agent_freeze, "_spawn_context_sweep"),
                mock.patch.object(agent_freeze.frozen_ops, "find_restore_survivors",
                                  return_value=[])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def approved(self, rid) -> list:
        """What a surface showing this agent now would pass."""
        rec = self.st(rid).record
        return ["--expect-instance", rec.instance, "--expect-digest", rec.digest]

    def drop(self, *args) -> tuple:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = agent_freeze.main(["drop", *args])
        return rc, out.getvalue().strip()

    def assert_refused(self, rid, args, why):
        self.assertEqual(self.drop(rid, *args), (1, f"DROP_REFUSED:{rid}|{why}"))
        self.assertEqual(self.harvests, [], "refused before the harvest")
        rec = agent_sessions.load().by_id(rid)
        self.assertEqual(rec.op_nonce, "", "the lease is given back")
        self.assertTrue(self.cap(rid).exists())

    def test_a_match_drops_an_agent_whose_viewer_is_closed(self):
        rid = self.make_record(tfp.TEXT)
        self.assertEqual(agent_sessions.load().by_id(rid).pane_id, "")
        self.assertEqual(self.drop(rid, *self.approved(rid)), (0, f"DROPPED:{rid}"))
        self.assertEqual(self.harvests, [rid])
        self.assertIsNone(agent_sessions.load().by_id(rid))

    def test_an_empty_capture_can_match(self):
        rid = self.make_record(b"")
        self.assertIn(EMPTY, self.approved(rid))
        self.assertEqual(self.drop(rid, *self.approved(rid)), (0, f"DROPPED:{rid}"))

    def test_the_repository_may_be_recorded_by_another_path(self):
        rid = self.make_record(tfp.TEXT)
        link = self.tmp / "by-link"
        link.symlink_to(self.repo)
        args = self.approved(rid)
        self.edit_record(rid, root=str(link))
        self.assertEqual(self.drop(rid, *args), (0, f"DROPPED:{rid}"))

    def test_changed_bytes_are_refused(self):
        for before, after in ((tfp.TEXT, tfp.TEXT + b"one more line\n"),
                              (b"", tfp.TEXT)):      # approved empty, now full
            with self.subTest(before=before[:5]):
                rid = self.make_record(before)
                args = self.approved(rid)
                self.rewrite_in_place(rid, after)
                self.certify(rid, "links=1")          # and harvested meanwhile
                self.assert_refused(rid, args, "digest_changed")

    def test_another_freeze_is_refused(self):
        rid = self.make_record(tfp.TEXT)
        args = self.approved(rid)
        self.edit_record(rid, frozen_at="2031-01-01T00:00:00Z")
        self.assert_refused(rid, args, "instance_changed")

    def test_a_restored_agent_is_refused(self):
        rid = self.make_record(tfp.TEXT)
        args = self.approved(rid)
        self.edit_record(rid, state=agent_sessions.STATE_LIVE)
        self.assert_refused(rid, args, "not_frozen")

    def test_what_cannot_be_read_is_refused(self):
        rid = self.make_record(tfp.TEXT)
        args = self.approved(rid)
        with mock.patch("sitrep_focus.snapshot", side_effect=RuntimeError("x")):
            self.assert_refused(rid, args, "unverified:RuntimeError")

    def test_without_the_expectation_nothing_new_runs(self):
        rid = self.make_record(tfp.TEXT)
        with mock.patch.object(agent_freeze, "_capture_mismatch",
                               side_effect=AssertionError("must not run")):
            self.assertEqual(self.drop(rid), (0, f"DROPPED:{rid}"))


class GrammarTests(unittest.TestCase):
    RID, TOK, DIG = "7f3a2c1d", "0123456789abcdef", "a" * 64

    def split(self, *argv):
        return agent_freeze._split_capture_expectation(list(argv))

    def test_the_pair(self):
        pair = ("--expect-instance", self.TOK, "--expect-digest", self.DIG)
        self.assertEqual(self.split(self.RID, *pair), ([self.RID], self.TOK, self.DIG))
        self.assertEqual(self.split(self.RID, *pair[2:], "--skip-harvest", *pair[:2]),
                         ([self.RID, "--skip-harvest"], self.TOK, self.DIG))

    def test_other_arguments_pass_through_untouched(self):
        for argv in ((), ("x",), (self.RID, "--expect-pane", "%1"), (self.RID, "--bogus")):
            self.assertEqual(self.split(*argv), (list(argv), "", ""))

    def test_usage_errors(self):
        i, d = ("--expect-instance", self.TOK), ("--expect-digest", self.DIG)
        for argv in ((self.RID, *i), (self.RID, *d), (self.RID, *i, *i, *d),
                     (self.RID, *i, "--expect-digest"), (*i, *d), ("nope", *i, *d),
                     (self.RID, "--expect-instance", "short", *d),
                     (self.RID, *i, "--expect-digest", "-"),
                     (self.RID, *i, *d, "--expect-pane", "%1", "--expect-standin-pid", "3")):
            with self.subTest(argv=argv):
                self.assertIsNone(self.split(*argv))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(agent_freeze.main(["drop", self.RID, *i]), 2)
        self.assertIn("--expect-digest", err.getvalue())

    def test_half_an_expectation_is_a_programming_error(self):
        for kw in ({"expect_instance": self.TOK}, {"expect_digest": self.DIG},
                   {"expect_instance": self.TOK, "expect_digest": self.DIG,
                    "expect_pane": "%1", "expect_standin_pid": 3}):
            with self.assertRaises(ValueError):
                agent_freeze.drop_record(self.RID, **kw)


if __name__ == "__main__":
    unittest.main(verbosity=1)
