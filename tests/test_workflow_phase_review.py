"""The review cycle: the REVIEW display phase and the review hold.

Pure: real task text in, the production readers out. Every scenario builds its
own ledger, so no case inherits blocks appended by an earlier one.

Three predicates over ONE ordered history (``gate_ledger._review_cycle``):

* *outstanding* — a ``review_requested`` pass with no ``review_approved`` pass
  after it;
* **hold** — outstanding, OR the current ``review_approved`` is not ``pass``
  after an earlier approval (an approval re-opened since): no approval stands
  after the request (withholds pick-time archival);
* **display freshness** — outstanding, plus the CURRENT plan approval and
  request are both ``pass`` and the request comes after the plan approval
  (REVIEW);
* **stale approval** — outstanding while the current ``review_approved`` is
  ``pass`` (a ledger the workflow never writes; displayed as IMPLEMENT/REVIEW).

``resume_point`` stays 3-state throughout — asserted on every row.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS_DIR / "lib"))
sys.path.insert(0, str(SCRIPTS_DIR))

import gate_ledger as gl  # noqa: E402
import workflow_phase as wp  # noqa: E402

FM = ("---\npriority: medium\neffort: low\nstatus: Implementing\n"
      "issue_type: feature\n---\n\n# Demo\n\n")
_ICON = {"pass": "✅", "fail": "❌", "skip": "⏭", "pending": "⏸"}


def run(gate: str, status: str = "pass", minute: int = 0, **fields) -> str:
    extra = "".join(f" {k}={v}" for k, v in fields.items())
    return (f"> **{_ICON[status]} gate:{gate}** "
            f"run=2026-01-01T00:{minute:02d}:00Z status={status} attempt=1 "
            f"type=human{extra}\n")


def ledger(*names_statuses) -> str:
    """``ledger(("plan_approved","pass"), ...)`` → full task text, in order."""
    runs = [run(g, s, i) for i, (g, s) in enumerate(names_statuses)]
    return FM + "## Gate Runs\n\n" + "\n".join(runs)


P, R, A = "plan_approved", "review_requested", "review_approved"

# name -> (sequence, hold, fresh(display REVIEW), stale, ledger phase, resume)
LIFETIME = {
    "first_request": (
        [(P, "pass"), (R, "pass")],
        True, True, False, "REVIEW", "IMPLEMENT"),
    "reopened": (
        [(P, "pass"), (R, "pass"), (R, "pending")],
        True, False, False, "IMPLEMENT", "IMPLEMENT"),
    "second_and_third_interruption": (
        [(P, "pass"), (R, "pass"), (R, "pending")],
        True, False, False, "IMPLEMENT", "IMPLEMENT"),
    "plan_reapproved": (
        [(P, "pass"), (R, "pass"), (P, "pass")],
        True, False, False, "IMPLEMENT", "IMPLEMENT"),
    "request_skipped": (
        [(P, "pass"), (R, "pass"), (R, "skip")],
        True, False, False, "IMPLEMENT", "IMPLEMENT"),
    "aborted": (
        [(P, "pass"), (R, "pass"), (P, "fail")],
        True, False, False, "PLAN", "PLAN"),
    "approved": (
        [(P, "pass"), (R, "pass"), (A, "pass")],
        False, False, False, "POSTIMPL", "POSTIMPL"),
    "new_cycle_with_invalidation": (
        [(P, "pass"), (R, "pass"), (A, "pass"), (P, "pass"),
         (A, "pending"), (R, "pass")],
        True, True, False, "REVIEW", "IMPLEMENT"),
    # The reviewer's malformed sequence: no invalidation before the second
    # request. Raw resume_point stays POSTIMPL (contract unchanged); every
    # display surface reads it as a review in progress.
    "malformed_no_invalidation": (
        [(P, "pass"), (R, "pass"), (A, "pass"), (P, "pass"), (R, "pass")],
        True, True, True, "REVIEW", "POSTIMPL"),
    "full_second_cycle_after_abort": (
        [(P, "pass"), (R, "pass"), (A, "pass"), (P, "fail"), (A, "pending"),
         (P, "pass"), (R, "pass")],
        True, True, False, "REVIEW", "IMPLEMENT"),
    "second_cycle_approved": (
        [(P, "pass"), (R, "pass"), (A, "pass"), (P, "fail"), (A, "pending"),
         (P, "pass"), (R, "pass"), (A, "pass")],
        False, False, False, "POSTIMPL", "POSTIMPL"),
    # An approval that came after the request and was then explicitly
    # re-opened no longer stands: the hold is back on before any new request.
    "approval_reopened_by_abort": (
        [(P, "pass"), (R, "pass"), (A, "pass"), (P, "fail"), (A, "pending")],
        True, False, False, "PLAN", "PLAN"),
    "replanned_after_abort_before_request": (
        [(P, "pass"), (R, "pass"), (A, "pass"), (P, "fail"), (A, "pending"),
         (P, "pass")],
        True, False, False, "IMPLEMENT", "IMPLEMENT"),
    "invalidated_at_step8_before_request": (
        [(P, "pass"), (R, "pass"), (A, "pass"), (P, "pass"), (A, "pending")],
        True, False, False, "IMPLEMENT", "IMPLEMENT"),
    # A manual reset without an abort leaves the approval standing, so the
    # task still routes POSTIMPL; Step 8 never runs to invalidate it.
    "replanned_without_abort": (
        [(P, "pass"), (R, "pass"), (A, "pass"), (P, "pass")],
        False, False, False, "POSTIMPL", "POSTIMPL"),
    "never_requested": (
        [(P, "pass")],
        False, False, False, "IMPLEMENT", "IMPLEMENT"),
    "no_plan_approval": (
        [(R, "pass")],
        True, False, False, "PLAN", "PLAN"),
    "pending_approval_does_not_release": (
        [(P, "pass"), (R, "pass"), (A, "pending")],
        True, True, False, "REVIEW", "IMPLEMENT"),
    "failed_approval_does_not_release": (
        [(P, "pass"), (R, "pass"), (A, "fail")],
        True, True, False, "REVIEW", "IMPLEMENT"),
}


class LifetimeTableTest(unittest.TestCase):
    def test_every_row(self):
        for name, (seq, hold, fresh, stale, phase, resume) in LIFETIME.items():
            with self.subTest(row=name):
                text = ledger(*seq)
                self.assertEqual(gl.review_hold_from_text(text), hold)
                self.assertEqual(gl.review_requested_from_text(text), fresh)
                self.assertEqual(gl.review_approval_stale_from_text(text), stale)
                self.assertEqual(wp.phase_from_ledger_text(text)[0], phase)
                self.assertEqual(gl.resume_point_from_text(text), resume)

    def test_state_fields_agree_with_text_readers(self):
        with tempfile.TemporaryDirectory() as d:
            for name, (seq, hold, fresh, stale, _, _) in LIFETIME.items():
                with self.subTest(row=name):
                    path = Path(d) / f"t1_{name}.md"
                    path.write_text(ledger(*seq), encoding="utf-8")
                    state = gl.read_task_gate_state(str(path))
                    self.assertEqual(
                        (state.review_hold, state.review_requested,
                         state.review_approval_stale),
                        (hold, fresh, stale))

    def test_resume_contract_stays_three_state(self):
        for name, (seq, *_rest) in LIFETIME.items():
            with self.subTest(row=name):
                self.assertIn(gl.resume_point_from_text(ledger(*seq)),
                              ("PLAN", "IMPLEMENT", "POSTIMPL"))

    def test_review_reason_wording(self):
        phase, detail = wp.phase_from_ledger_text(ledger((P, "pass"), (R, "pass")))
        self.assertEqual(phase, "REVIEW")
        self.assertIn("review request", detail)
        for bad in ("never committed", "uncommitted", "implementation complete"):
            self.assertNotIn(bad, detail.lower())

    def test_no_ledger_is_unknown(self):
        self.assertEqual(wp.phase_from_ledger_text(FM)[0], "UNKNOWN")
        self.assertFalse(gl.review_hold_from_text(FM))
        self.assertFalse(gl.review_requested_from_text(FM))


class LiveTierTest(unittest.TestCase):
    """The live Step 8 anchor and a running pane over a REVIEW ledger."""

    REVIEW_Q = ("Implementation complete. Please review and test the changes. "
                "When ready, select an option:")

    def _screen(self, question: str) -> str:
        # The measured AskUserQuestion shape, shared with test_workflow_phase.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_workflow_phase import question_screen
        return question_screen(question)

    def test_live_anchor_is_review_waiting_with_or_without_ledger(self):
        for text in (FM, ledger((P, "pass")), ledger((P, "pass"), (R, "pass"))):
            with self.subTest(text=text[-60:]):
                sig = wp.phase_signal(
                    task_text=text, screen_text=self._screen(self.REVIEW_Q),
                    awaiting_input=True, awaiting_input_kind="claude_askuserquestion",
                    agent="claude")
                self.assertEqual((sig.phase, sig.waiting), ("REVIEW", "WAITING"))

    def test_running_pane_over_review_ledger(self):
        sig = wp.phase_signal(task_text=ledger((P, "pass"), (R, "pass")),
                              awaiting_input=False, agent="claude")
        self.assertEqual((sig.phase, sig.waiting, sig.source),
                         ("REVIEW", "RUNNING", "ledger"))

    def test_signal_round_trip_and_renderers(self):
        sig = wp.PhaseSignal(phase="REVIEW", waiting="WAITING", source="ledger")
        line = wp.format_signal(sig)
        self.assertIn("PHASE:REVIEW", line)
        self.assertEqual(wp.parse_signal(line).phase, "REVIEW")
        self.assertEqual(wp.render_phase(sig), "phase: REVIEW ⏸")
        self.assertEqual(wp.render_phase_narrow(sig), "REVIEW ⏸")


# --- Claude Code 2.1.348 question widget ----------------------------------
#
# Captured from a real `claude` 2.1.348 pane (`tmux capture-pane -p`, tail of
# the pane), asking the canonical Step 8 question at three widths. The prompt
# that asked for it is still on screen ABOVE the widget and quotes the anchor
# too, which is exactly the stale text the block boundary must exclude. At 80
# columns the anchor is split across two `│` gutter lines.
ASK_2348_W100 = (
    '  level=ok prose=ok. Two pages changed and every test passes in the suites that were run.\n'
    '  Implementation complete. Please review and test the changes. When ready, select an option:" and\n'
    '  options "Commit changes" (Changes reviewed and tested, ready to commit), "Need more changes"\n'
    '  (Adjustments needed before committing), "Abort task" (Discard changes and revert task status). Do\n'
    '  nothing else.\n'
    '\n'
    '────────────────────────────────────────────────────────────────────────────────────────────────────\n'
    '  Ask · Review\n'
    '\n'
    '  │ Docs: guide.md level=ok prose=ok. Two pages changed and every test passes in the suites that\n'
    '  │ were run. Implementation complete. Please review and test the changes. When ready, select an\n'
    '  │ option:\n'
    '  ❯ 1. Commit changes\n'
    '       Changes reviewed and tested, ready to commit\n'
    '    2. Need more changes\n'
    '       Adjustments needed before committing\n'
    '    3. Abort task\n'
    '       Discard changes and revert task status\n'
    '    4. Type something else\n'
    '\n'
    '  ↑/↓ to navigate · enter to select · esc to cancel\n'
)
ASK_2348_W80 = (
    '  in the suites that were run. Implementation complete. Please review and test\n'
    '  the changes. When ready, select an option:" and options "Commit changes"\n'
    '  (Changes reviewed and tested, ready to commit), "Need more changes"\n'
    '  (Adjustments needed before committing), "Abort task" (Discard changes and\n'
    '  revert task status). Do nothing else.\n'
    '\n'
    '────────────────────────────────────────────────────────────────────────────────\n'
    '  Ask · Review\n'
    '\n'
    '  │ Docs: guide.md level=ok prose=ok. Two pages changed and every test passes\n'
    '  │ in the suites that were run. Implementation complete. Please review and\n'
    '  │ test the changes. When ready, select an option:\n'
    '  ❯ 1. Commit changes\n'
    '       Changes reviewed and tested, ready to commit\n'
    '    2. Need more changes\n'
    '       Adjustments needed before committing\n'
    '    3. Abort task\n'
    '       Discard changes and revert task status\n'
    '    4. Type something else\n'
    '\n'
    '  ↑/↓ to navigate · enter to select · esc to cancel\n'
)
ASK_2348_W66 = (
    '\n'
    '──────────────────────────────────────────────────────────────────\n'
    '  Ask · Review\n'
    '\n'
    '  │ Docs: guide.md level=ok prose=ok. Two pages changed and\n'
    '  │ every test passes in the suites that were run.\n'
    '  │ Implementation complete. Please review and test the changes.\n'
    '  │ When ready, select an option:\n'
    '  ❯ 1. Commit changes\n'
    '       Changes reviewed and tested, ready to commit\n'
    '    2. Need more changes\n'
    '       Adjustments needed before committing\n'
    '    3. Abort task\n'
    '       Discard changes and revert task status\n'
    '    4. Type something else\n'
    '\n'
    '  ↑/↓ to navigate · enter to select · esc to cancel\n'
)

# Measured shapes, written out rather than captured (their live panes held
# unrelated session text): the multi-question tab row and its footer, the
# 2.1.348 plan-approval and tool-permission footers, and an answered widget
# left in scrollback with the agent running again below it.
ASK_2348_MULTI = (
    "\u2500" * 60 + "\n"
    "  Ask  Review   Docs   Submit\n"
    "\n"
    "  \u2502 Implementation complete. Please review and test the changes.\n"
    "  \u2502 When ready, select an option:\n"
    "  \u276f 1. Commit changes\n"
    "    2. Need more changes\n"
    "    3. Abort task\n"
    "\n"
    "  \u2191/\u2193 to navigate \u00b7 \u2190/\u2192 to switch \u00b7 "
    "enter to select \u00b7 esc to cancel\n"
)
PLAN_2348_FOOTER = (" Would you like to proceed?\n \u276f 1. Yes, and use auto mode\n"
                    "   2. Yes, manually approve edits\n   3. Tell Claude what to change\n"
                    " ctrl+g to edit in Micro \u00b7 ~/.claude/plans/x.md \u00b7 esc to cancel\n")
PERM_2348_FOOTER = (" Do you want to proceed?\n \u276f 1. Yes\n   4. No\n"
                    " tab to amend \u00b7 ctrl+x r to report unwanted prompt \u00b7 "
                    "esc to cancel\n")
ANSWERED_2348 = (
    "\u2500" * 60 + "\n"
    "  Ask \u00b7 Review\n"
    "\n"
    "  \u2502 Implementation complete. Please review and test the changes.\n"
    "  \u2502 When ready, select an option:\n"
    "\n"
    "\u25cf Answered Claude's questions:\n"
    "  \u23bf  \u00b7 Implementation complete. \u2192 Need more changes\n"
    "\n"
    "\u25cf Bash(./run_tests.sh)\n"
    "  \u23bf  Running\u2026\n"
    "\n"
    "\u2722 Working\u2026 (12s)\n"
)


def _classify(text: str):
    sys.path.insert(0, str(SCRIPTS_DIR))
    from monitor.monitor_core import (COMPARE_MODE_STRIPPED, PaneCategory,
                                      classify_content)
    from monitor.prompt_patterns import all_patterns
    return classify_content(text, COMPARE_MODE_STRIPPED, all_patterns(),
                            PaneCategory.AGENT, "claude")


class ClaudeWidget2348Test(unittest.TestCase):
    """The real 2.1.348 widget, end to end: classification, then composition,
    with no ledger, a plan approval only, and the request checkpoint."""

    LEDGERS = {
        "no ledger": (FM, "IMPLEMENT"),
        "plan approval only": (ledger((P, "pass")), "IMPLEMENT"),
        "request checkpoint": (ledger((P, "pass"), (R, "pass")), "REVIEW"),
    }
    CAPTURES = {"w100": ASK_2348_W100, "w80": ASK_2348_W80,
                "w66": ASK_2348_W66, "multi": ASK_2348_MULTI}

    def test_every_capture_is_a_live_question_widget(self):
        for name, text in self.CAPTURES.items():
            with self.subTest(capture=name):
                res = _classify(text)
                self.assertTrue(res.awaiting_input)
                self.assertEqual(res.awaiting_input_kind, "claude_askuserquestion")

    def test_step8_widget_composes_to_review_waiting(self):
        for cname, text in self.CAPTURES.items():
            res = _classify(text)
            for lname, (task_text, _) in self.LEDGERS.items():
                with self.subTest(capture=cname, ledger=lname):
                    sig = wp.phase_signal(
                        task_text=task_text, screen_text=text,
                        awaiting_input=res.awaiting_input,
                        awaiting_input_kind=res.awaiting_input_kind,
                        agent="claude")
                    self.assertEqual((sig.phase, sig.waiting),
                                     ("REVIEW", "WAITING"), sig)

    def test_the_80_column_anchor_really_is_split(self):
        """Witness for the gutter join: no single line holds the anchor."""
        whole = "Implementation complete. Please review and test the changes"
        self.assertFalse(any(whole in line for line in ASK_2348_W80.splitlines()))
        self.assertIsNotNone(wp.phase_from_screen(ASK_2348_W80, "claude"))

    def test_the_anchor_above_the_header_is_not_the_current_question(self):
        """Swap the widget's own question for another: the copy of the anchor
        in the prompt above the `Ask` header must not be picked up."""
        lines = ASK_2348_W100.split("\n")
        swapped = "\n".join(
            ("  \u2502 Which color do you prefer?" if "\u2502" in l and l.strip() != "\u2502" else l)
            for l in lines)
        self.assertIn("Implementation complete. Please review and", swapped)
        self.assertIsNone(wp.phase_from_screen(swapped, "claude"))
        res = _classify(swapped)
        sig = wp.phase_signal(task_text=ledger((P, "pass")), screen_text=swapped,
                              awaiting_input=res.awaiting_input,
                              awaiting_input_kind=res.awaiting_input_kind,
                              agent="claude")
        self.assertEqual(sig.phase, "IMPLEMENT")

    def test_an_answered_widget_in_scrollback_is_not_live(self):
        res = _classify(ANSWERED_2348)
        self.assertFalse(res.awaiting_input)
        for lname, (task_text, ledger_phase) in self.LEDGERS.items():
            with self.subTest(ledger=lname):
                sig = wp.phase_signal(task_text=task_text, screen_text=ANSWERED_2348,
                                      awaiting_input=res.awaiting_input,
                                      awaiting_input_kind=res.awaiting_input_kind,
                                      agent="claude")
                self.assertNotEqual(sig.waiting, "WAITING")
                if lname == "no ledger":
                    self.assertEqual(sig.phase, "UNKNOWN")
                else:
                    self.assertEqual(sig.phase, ledger_phase)

    def test_dialog_footers_are_not_claimed_by_the_question_pattern(self):
        self.assertEqual(_classify(PLAN_2348_FOOTER).awaiting_input_kind,
                         "claude_plan_approval")
        self.assertNotEqual(_classify(PERM_2348_FOOTER).awaiting_input_kind,
                            "claude_askuserquestion")

    def test_the_pre_2348_shape_still_resolves(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_workflow_phase import question_screen
        text = question_screen("Implementation complete. Please review and "
                               "test the changes. When ready, select an option:")
        self.assertEqual(_classify(text).awaiting_input_kind, "claude_askuserquestion")
        self.assertEqual(wp.phase_from_screen(text, "claude")[0], "REVIEW")


# The same 80-column widget captured with `capture-pane -p -e`, the monitors'
# production flags: the `Ask` header and every `│` gutter carry SGR escapes.
ASK_2348_W80_STYLED = (
    '  \x1b[38;5;231m(Adjustments needed before committing), "Abort task" (Discard changes and \x1b[39m\n'
    '  \x1b[38;5;231mrevert task status). Do nothing else.\x1b[39m\n'
    '\x1b[49m\n'
    '────────────────────────────────────────────────────────────────────────────────\n'
    '  \x1b[1mAsk\x1b[0m\x1b[38;5;248m · \x1b[39mReview\n'
    '\n'
    '  \x1b[2m│\x1b[0m Docs: guide.md level=ok prose=ok. Two pages changed and every test passes\n'
    '  \x1b[2m│\x1b[0m in the suites that were run. Implementation complete. Please review and\n'
    '  \x1b[2m│\x1b[0m test the changes. When ready, select an option:\n'
    '  \x1b[38;5;153m❯\x1b[39m \x1b[38;5;248m1.\x1b[39m \x1b[38;5;153mCommit changes\x1b[39m\n'
    '       \x1b[38;5;248mChanges\x1b[39m \x1b[38;5;248mreviewed\x1b[39m \x1b[38;5;248mand\x1b[39m \x1b[38;5;248mtested,\x1b[39m \x1b[38;5;248mready\x1b[39m \x1b[38;5;248mto\x1b[39m \x1b[38;5;248mcommit\x1b[39m\n'
    '    \x1b[38;5;248m2.\x1b[39m Need more changes\n'
    '       \x1b[38;5;248mAdjustments\x1b[39m \x1b[38;5;248mneeded\x1b[39m \x1b[38;5;248mbefore\x1b[39m \x1b[38;5;248mcommitting\x1b[39m\n'
    '    \x1b[38;5;248m3.\x1b[39m Abort task\n'
    '       \x1b[38;5;248mDiscard\x1b[39m \x1b[38;5;248mchanges\x1b[39m \x1b[38;5;248mand\x1b[39m \x1b[38;5;248mrevert\x1b[39m \x1b[38;5;248mtask\x1b[39m \x1b[38;5;248mstatus\x1b[39m\n'
    '    \x1b[38;5;248m4.\x1b[39m \x1b[38;5;248mType\x1b[39m \x1b[38;5;248msomething\x1b[39m \x1b[38;5;248melse\x1b[39m\n'
    '\n'
    '  \x1b[38;5;248m↑/↓\x1b[39m \x1b[38;5;248mto\x1b[39m \x1b[38;5;248mnavigate\x1b[39m \x1b[38;5;248m·\x1b[39m \x1b[38;5;248menter\x1b[39m \x1b[38;5;248mto\x1b[39m \x1b[38;5;248mselect\x1b[39m \x1b[38;5;248m·\x1b[39m \x1b[38;5;248mesc\x1b[39m \x1b[38;5;248mto\x1b[39m \x1b[38;5;248mcancel\x1b[39m\n'
)


class StyledMonitorPathTest(unittest.TestCase):
    """The styled capture through the monitors' real path:
    `TmuxMonitor._finalize_capture`, then `GateSummaryCache.phase_for`."""

    def _signal(self, task_text: str):
        from monitor import monitor_core
        from monitor.tmux_monitor import PaneCategory, TmuxMonitor, TmuxPaneInfo
        pane = TmuxPaneInfo(window_index="1", window_name="agent-pick-1",
                            pane_index="0", pane_id="%t", pane_pid=0,
                            current_command="claude", width=80, height=40,
                            category=PaneCategory.AGENT, session_name="aitasks")
        snap = TmuxMonitor(session="aitasks", idle_threshold=0.05)._finalize_capture(
            pane, ASK_2348_W80_STYLED)
        self.assertEqual(snap.awaiting_input_kind, "claude_askuserquestion")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t1_demo.md"
            path.write_text(task_text, encoding="utf-8")
            info = monitor_core.TaskInfo(
                task_id="1", task_file="aitasks/t1_demo.md", title="Demo",
                priority="", effort="", issue_type="", status="", body=task_text,
                plan_content=None, task_file_abs=str(path))
            return monitor_core.GateSummaryCache().phase_for(
                info, screen_text=snap.content, awaiting_input=snap.awaiting_input,
                awaiting_input_kind=snap.awaiting_input_kind, agent="claude",
                current_command="claude")

    def test_the_capture_really_is_styled(self):
        self.assertIn("\x1b[1mAsk\x1b[0m", ASK_2348_W80_STYLED)
        self.assertIn("\x1b[2m\u2502", ASK_2348_W80_STYLED)
        self.assertIsNone(wp.phase_from_screen(ASK_2348_W80_STYLED, "claude"))

    def test_styled_review_prompt_is_review_waiting_from_the_screen(self):
        for lname, text in (("no ledger", FM), ("plan approval only", ledger((P, "pass"))),
                            ("request checkpoint", ledger((P, "pass"), (R, "pass")))):
            with self.subTest(ledger=lname):
                sig = self._signal(text)
                self.assertEqual((sig.phase, sig.waiting), ("REVIEW", "WAITING"), sig)
                self.assertEqual(sig.source, "workflow-prompt", sig)


    def test_a_running_pane_skips_the_strip(self):
        """`compose` never reads the screen of a pane not awaiting input, so
        the per-refresh strip is skipped there; the ledger answers alone."""
        from monitor import monitor_core
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t1_demo.md"
            body = ledger((P, "pass"), (R, "pass"))
            path.write_text(body, encoding="utf-8")
            info = monitor_core.TaskInfo(
                task_id="1", task_file="aitasks/t1_demo.md", title="Demo",
                priority="", effort="", issue_type="", status="", body=body,
                plan_content=None, task_file_abs=str(path))
            cache = monitor_core.GateSummaryCache()
            with mock.patch.object(monitor_core, "strip_ansi",
                                   wraps=monitor_core.strip_ansi) as spy:
                sig = cache.phase_for(info, screen_text=ASK_2348_W80_STYLED,
                                      awaiting_input=False, agent="claude")
                self.assertEqual(spy.call_count, 0)
                cache.phase_for(info, screen_text=ASK_2348_W80_STYLED,
                                awaiting_input=True,
                                awaiting_input_kind="claude_askuserquestion",
                                agent="claude")
                self.assertEqual(spy.call_count, 1)
        self.assertEqual((sig.phase, sig.waiting), ("REVIEW", "RUNNING"))


class AnchorReadingOrderTest(unittest.TestCase):
    """Last anchor in READING order inside one joined gutter paragraph, where
    the two anchors' text order is the reverse of WORKFLOW_PROMPTS order."""

    @staticmethod
    def _widget(*lines: str) -> str:
        return ("\u2500" * 60 + "\n  Ask \u00b7 Review\n\n"
                + "".join(f"  \u2502 {l}\n" for l in lines)
                + "  \u276f 1. Yes\n    2. No\n\n"
                "  \u2191/\u2193 to navigate \u00b7 enter to select \u00b7 esc to cancel\n")

    def test_quoted_merge_prompt_then_the_review_question(self):
        text = self._widget(
            "Earlier you saw: Proceed with merge of code changes into main?",
            "Implementation complete. Please review and test the changes.")
        self.assertEqual(wp.phase_from_screen(text, "claude")[0], "REVIEW")

    def test_review_question_then_a_plan_saved_line(self):
        text = self._widget(
            "Implementation complete. Please review and test the changes. Plan",
            "saved to aiplans/p1.md, as noted.")
        self.assertEqual(wp.phase_from_screen(text, "claude")[0], "PLAN")

    def test_the_order_really_differs_from_the_table(self):
        names = [p.name for p in wp.WORKFLOW_PROMPTS]
        self.assertLess(names.index("step8_review"), names.index("merge_approval"))
        self.assertLess(names.index("plan_checkpoint"), names.index("step8_review"))


class StageTest(unittest.TestCase):
    def test_stage_of(self):
        self.assertEqual(wp.stage_of("REVIEW"), "IMPLEMENT")
        for p in ("PLAN", "IMPLEMENT", "POSTIMPL", "UNKNOWN"):
            self.assertEqual(wp.stage_of(p), p)
        self.assertIn("REVIEW", wp.PHASES)
        # Every PHASE_STAGE target is itself a phase that maps to itself.
        for src, dst in wp.PHASE_STAGE.items():
            self.assertIn(src, wp.PHASES)
            self.assertIn(dst, wp.PHASES)
            self.assertEqual(wp.stage_of(dst), dst)


class MonitorCacheTest(unittest.TestCase):
    def test_gate_summary_cache_phase_for_reads_review(self):
        from monitor import monitor_core
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t1_demo.md"
            body = ledger((P, "pass"), (R, "pass"))
            path.write_text(body, encoding="utf-8")
            info = monitor_core.TaskInfo(
                task_id="1", task_file="aitasks/t1_demo.md", title="Demo",
                priority="", effort="", issue_type="", status="", body=body,
                plan_content=None, task_file_abs=str(path))
            cache = monitor_core.GateSummaryCache()
            self.assertEqual(cache.phase_for(info).phase, "REVIEW")


class ObservationExclusionTest(unittest.TestCase):
    def _summary(self, *seq) -> str:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t1_x.md"
            path.write_text(ledger(*seq), encoding="utf-8")
            return gl.compact_gate_summary(gl.read_task_gate_state(str(path)))

    def test_request_and_reopen_do_not_move_the_counts(self):
        base = self._summary((P, "pass"))
        self.assertEqual(self._summary((P, "pass"), (R, "pass")), base)
        self.assertEqual(self._summary((P, "pass"), (R, "pass"), (R, "pending")), base)

    def test_control_without_the_exclusion_the_counts_move(self):
        base = self._summary((P, "pass"))
        with mock.patch.object(gl, "OBSERVATION_GATES", frozenset()):
            self.assertNotEqual(self._summary((P, "pass"), (R, "pass")), base)
            self.assertNotEqual(
                self._summary((P, "pass"), (R, "pass"), (R, "pending")), base)


if __name__ == "__main__":
    unittest.main()
