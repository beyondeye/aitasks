#!/usr/bin/env python3
"""Contract for `agent_sessions.read_record_strict` / `close_verdict` (t2462_2).

`q` in a frozen record's own stand-in dispatches `close <id> --expect-pane
<pane>` through `tmux run-shell -b`, a detached job whose stdout the viewer
cannot read. The viewer therefore judges the outcome from the store, read
STRICTLY, and — only when the store alone cannot say — from its own pane.

Pinned here:

* `load()` classifies invalid UTF-8 as `MalformedSessionsError`, so it never
  escapes `load_safe` / `SessionsView` as a bare `UnicodeDecodeError`;
* `read_record_strict` never turns an unreadable store into "record gone";
* `close_verdict`'s rule order, its exact messages, and when it may call the
  pane probe (rules 5 and 7 only, at most once).

Run: python3 tests/test_frozen_close_verdict.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR / ".aitask-scripts" / "lib"))

import agent_sessions  # noqa: E402

RID = "7f3a2c1d"
PANE = "%9"
GRACE = 10.0


def _entry(**over) -> dict:
    base = {
        "id": RID, "root": "/tmp/proj", "window": "agent-pick-1705",
        "window_slot": 0, "pane_id": PANE, "pane_pid": 4242,
        "session": "aitasks", "operation": "pick", "task_id": "1705",
        "agent_string": "claudecode/opus5", "agent_kind": "claudecode",
        "codeagent_session_id": "", "transcript_path": "",
        "started_at": "2026-09-04T09:12:03Z", "state": "frozen",
        "state_at": "2026-09-04T09:20:00Z",
        "op_nonce": "", "op_owner_pid": 0, "op_started_at": "",
        "frozen_at": "2026-09-04T09:20:00Z",
        "capture_ansi": "", "capture_txt": "", "capture_lines": 0,
        "last_phase": "", "standin_pid": 0, "launch_pid": 0,
        "restore_attempts": 0, "restore_mode": "", "ack": "", "last_error": "",
    }
    base.update(over)
    return base


def _rec(**over) -> agent_sessions.SessionRecord:
    fields = {k: v for k, v in _entry(**over).items()}
    return agent_sessions.SessionRecord(**fields)


class _Probe:
    """A counting pane probe."""

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        return self.answer


def _dead(_pid) -> bool:
    return False


def _alive(_pid) -> bool:
    return True


class _StoreCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "agent_sessions.json"

    def write(self, entries: list[dict]) -> None:
        self.store.write_text(json.dumps({"version": 1, "sessions": entries}))


class LoadInvalidUtf8Tests(_StoreCase):

    def test_load_raises_malformed_not_unicode_error(self):
        self.store.write_bytes(b"\xff\xfe{")
        with self.assertRaises(agent_sessions.MalformedSessionsError):
            agent_sessions.load(self.store)

    def test_load_safe_returns_an_empty_store(self):
        self.store.write_bytes(b"\xff\xfe{")
        self.assertEqual(agent_sessions.load_safe(self.store).sessions, [])

    def test_sessions_view_reads_none_without_raising(self):
        self.store.write_bytes(b"\xff\xfe{")
        self.assertIsNone(agent_sessions.SessionsView(self.store).by_id(RID))


class ReadRecordStrictTests(_StoreCase):

    def test_ok_with_the_record(self):
        self.write([_entry()])
        status, rec = agent_sessions.read_record_strict(RID, self.store)
        self.assertEqual(status, "ok")
        self.assertEqual(rec.pane_id, PANE)

    def test_ok_and_missing(self):
        self.write([])
        self.assertEqual(agent_sessions.read_record_strict(RID, self.store),
                         ("ok", None))

    def test_a_missing_file_is_a_readable_empty_store(self):
        self.assertEqual(agent_sessions.read_record_strict(RID, self.store),
                         ("ok", None))

    def test_malformed_json_is_unreadable(self):
        self.store.write_text("{not json")
        self.assertEqual(agent_sessions.read_record_strict(RID, self.store),
                         ("unreadable", None))

    def test_invalid_bytes_are_unreadable(self):
        self.store.write_bytes(b"\xff\xfe{")
        self.assertEqual(agent_sessions.read_record_strict(RID, self.store),
                         ("unreadable", None))

    def test_a_directory_is_unreadable(self):
        self.store.mkdir()
        self.assertEqual(agent_sessions.read_record_strict(RID, self.store),
                         ("unreadable", None))

    # -- parser escapes (t2495): each was an exception out of every reader ----

    def _assert_unreadable_everywhere(self) -> None:
        self.assertEqual(agent_sessions.read_record_strict(RID, self.store),
                         ("unreadable", None))
        with self.assertRaises(agent_sessions.MalformedSessionsError):
            agent_sessions.load(self.store)
        self.assertEqual(agent_sessions.load_safe(self.store).sessions, [])

    def test_deeply_nested_json_is_unreadable(self):
        self.store.write_text("[" * 100000)
        self._assert_unreadable_everywhere()

    def test_an_escaped_nul_in_root_is_unreadable(self):
        self.write([_entry(root="/tmp/pro\u0000j")])
        self._assert_unreadable_everywhere()

    def test_a_lone_surrogate_in_root_is_unreadable(self):
        self.write([_entry(root="/tmp/pro\ud800j")])
        self._assert_unreadable_everywhere()

    def test_a_valid_root_is_still_canonicalized(self):
        real = Path(self._tmp.name) / "real"
        real.mkdir()
        link = Path(self._tmp.name) / "link"
        link.symlink_to(real)
        self.write([_entry(root=str(link))])
        _status, rec = agent_sessions.read_record_strict(RID, self.store)
        self.assertEqual(os.path.realpath(real), rec.root)


class CloseVerdictTests(unittest.TestCase):

    def verdict(self, status, rec, elapsed, probe=None, pid_alive=_dead, **kw):
        return agent_sessions.close_verdict(
            status, rec, elapsed, grace=GRACE, expect_pane=PANE,
            pane_probe=probe, pid_alive=pid_alive, **kw)

    # 1 — unreadable
    def test_unreadable_waits_then_reports_unknown(self):
        probe = _Probe("gone")
        self.assertEqual(self.verdict("unreadable", None, GRACE - 1, probe),
                         (False, "", False))
        self.assertEqual(
            self.verdict("unreadable", None, GRACE, probe),
            (True, "could not read the session store — outcome unknown", True))
        self.assertEqual(probe.calls, 0)

    # 2 — missing
    def test_a_missing_record(self):
        probe = _Probe("gone")
        self.assertEqual(self.verdict("ok", None, 1.0, probe),
                         (True, "record no longer exists", True))
        self.assertEqual(probe.calls, 0)

    # 3 — not frozen
    def test_not_frozen_wins_over_an_empty_location(self):
        probe = _Probe("gone")
        rec = _rec(state="restoring", pane_id="")
        self.assertEqual(
            self.verdict("ok", rec, 1.0, probe),
            (True, "record is now restoring (a restore took over) — not closed", True))
        self.assertEqual(probe.calls, 0)

    # 4 — live lease
    def test_a_live_lease_waits_until_the_ceiling(self):
        probe = _Probe("gone")
        rec = _rec(op_nonce="0a0b0c0d", op_owner_pid=1,
                   op_started_at="2026-09-04T09:21:00Z")
        ceiling = agent_sessions.CLOSE_OBSERVE_CEILING
        self.assertEqual(self.verdict("ok", rec, ceiling - 1, probe, _alive),
                         (False, "", False))
        self.assertEqual(
            self.verdict("ok", rec, ceiling, probe, _alive),
            (True, "record still busy — this close is unconfirmed; viewer kept", True))
        self.assertEqual(probe.calls, 0)

    def test_a_dead_owner_lease_falls_through(self):
        rec = _rec(op_nonce="0a0b0c0d", op_owner_pid=1,
                   op_started_at="2026-09-04T09:21:00Z", pane_id="")
        probe = _Probe("gone")
        self.assertEqual(self.verdict("ok", rec, 1.0, probe, _dead),
                         (True, "viewer closed — record kept", False))
        self.assertEqual(probe.calls, 1)

    # 5 — location cleared: the probe decides, before the grace
    def test_location_cleared_each_probe_answer(self):
        cases = {
            "gone": (True, "viewer closed — record kept", False),
            "present": (True, "record location cleared, but this viewer was left"
                              " open — Quit now exits it", True),
            "unknown": (True, "record location cleared — whether this viewer "
                              "closed is unknown", True),
        }
        for answer, expected in cases.items():
            with self.subTest(answer=answer):
                probe = _Probe(answer)
                self.assertEqual(self.verdict("ok", _rec(pane_id=""), 1.0, probe),
                                 expected)
                self.assertEqual(probe.calls, 1)

    def test_a_left_open_viewer_names_the_callers_quit_key(self):
        """The key is the caller's live binding, never a hardcoded `q`."""
        self.assertEqual(
            self.verdict("ok", _rec(pane_id=""), 1.0, _Probe("present"), quit_key="z"),
            (True, "record location cleared, but this viewer was left open"
                   " — z now quits it", True))

    def test_location_cleared_without_a_probe_is_unknown(self):
        self.assertEqual(
            self.verdict("ok", _rec(pane_id=""), 1.0, None),
            (True, "record location cleared — whether this viewer closed is unknown",
             True))

    # 6 — not_tracked_pane
    def test_the_record_tracks_another_pane(self):
        probe = _Probe("gone")
        self.assertEqual(
            self.verdict("ok", _rec(pane_id="%77"), 1.0, probe),
            (True, "record now tracks another viewer (%77) — not closed", True))
        self.assertEqual(probe.calls, 0)

    # 7 — past the grace, location unchanged
    def test_past_the_grace_each_probe_answer(self):
        cases = {
            "gone": (True, "viewer closed but its location was not recorded — "
                           "reopen from F or run close again", True),
            "unknown": (True, "tmux could not be read — outcome unknown", True),
            "present": (True, "close did not complete (refused or failed) — "
                              "record unchanged", True),
        }
        for answer, expected in cases.items():
            with self.subTest(answer=answer):
                probe = _Probe(answer)
                self.assertEqual(self.verdict("ok", _rec(), GRACE, probe), expected)
                self.assertEqual(probe.calls, 1)

    # 8 — before the grace, location unchanged
    def test_before_the_grace_it_waits_without_probing(self):
        probe = _Probe("gone")
        self.assertEqual(self.verdict("ok", _rec(), GRACE - 1, probe),
                         (False, "", False))
        self.assertEqual(probe.calls, 0)




class ReadDropRecordStrictTests(_StoreCase):
    """The DROP poll's reader (t2495): close's reader plus one refusal — a
    missing or blank store is unreadable, never an empty store."""

    def read(self):
        return agent_sessions.read_drop_record_strict(RID, self.store)

    def test_ok_with_the_record(self):
        self.write([_entry()])
        status, rec = self.read()
        self.assertEqual(("ok", PANE), (status, rec.pane_id))

    def test_a_readable_empty_store_is_the_drop(self):
        self.write([])
        self.assertEqual(("ok", None), self.read())

    def test_a_missing_store_is_unreadable(self):
        self.assertEqual(("unreadable", None), self.read())
        # ... while close's reader keeps its contract.
        self.assertEqual(("ok", None),
                         agent_sessions.read_record_strict(RID, self.store))

    def test_a_blank_store_is_unreadable(self):
        for text in ("", "  \n"):
            self.store.write_text(text)
            self.assertEqual(("unreadable", None), self.read(), repr(text))
        self.assertEqual(("ok", None),
                         agent_sessions.read_record_strict(RID, self.store))

    def test_every_corruption_is_unreadable(self):
        for raw in (b"{not json", b"\xff\xfe{", b"[" * 100000,
                    json.dumps({"version": 1, "sessions": [
                        _entry(root="/tmp/pro\u0000j")]}).encode()):
            self.store.write_bytes(raw)
            self.assertEqual(("unreadable", None), self.read(), raw[:20])

    def test_a_directory_is_unreadable(self):
        self.store.mkdir()
        self.assertEqual(("unreadable", None), self.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
