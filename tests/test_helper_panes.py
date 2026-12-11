"""The bound-helper pane rule is defined once and reached by every consumer (t2073_3).

`lib/helper_panes.py` owns the helper-target options (`@aitask_shadow_target`,
`@aitask_scratchpad_target`) and the one predicate over them. This file pins:

* identity — `monitor_core` and the `tmux_monitor` shim re-export the SAME
  objects, so no consumer can hold a private copy of the tuple;
* every Python format that classifies helpers carries every option in the
  tuple (`FROZEN_AWARE_PANE_FORMAT`, `_LIST_PANES_FORMAT`, and the format the
  minimonitor occupancy check sends);
* the bash copy (`aitask_companion_cleanup.sh`) names every option in BOTH of
  its `-F` formats — the tripwire that fails when a kind is added here and not
  there;
* the occupancy check: a scratchpad bound to the agent does not count toward
  the 3-real-pane overcrowding limit, with a negative control;
* the direct-kill sweep (t2088): `helpers_bound_to` (frozen first, exact
  target, target-alive => nothing, malformed rows skipped) and
  `kill_bound_helpers` against an in-memory server that evaluates the guarded
  `if-shell -F` dispatch — including races where the model changes between
  the listing and the dispatch (restart, freeze, rebind, process replaced).

Run: python3 tests/test_helper_panes.py
"""

from __future__ import annotations

import contextlib
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / "tests" / "lib"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import agent_launch_utils  # noqa: E402
import helper_panes  # noqa: E402
from monitor import monitor_core, tmux_monitor  # noqa: E402
from tmux_server_model import TmuxServerModel  # noqa: E402

FROZEN = monitor_core.FROZEN_OPTION
SHADOW = helper_panes.SHADOW_TARGET_OPTION
SCRATCH = helper_panes.SCRATCHPAD_TARGET_OPTION

CLEANUP_SCRIPT = REPO_ROOT / ".aitask-scripts" / "aitask_companion_cleanup.sh"


class IdentityTests(unittest.TestCase):
    """One definition: the re-exports are the same objects, not copies."""

    def test_monitor_core_reexports_the_same_objects(self):
        for name in ("BOUND_HELPER_TARGET_OPTIONS", "SHADOW_TARGET_OPTION",
                     "SCRATCHPAD_TARGET_OPTION", "SCRATCHPAD_STORE_OPTION",
                     "is_bound_helper", "bound_helper_sweep_format",
                     "helpers_bound_to", "kill_bound_helpers"):
            with self.subTest(name=name):
                self.assertIs(getattr(monitor_core, name),
                              getattr(helper_panes, name))

    def test_tmux_monitor_shim_reexports_the_same_objects(self):
        for name in ("BOUND_HELPER_TARGET_OPTIONS", "SHADOW_TARGET_OPTION",
                     "SCRATCHPAD_TARGET_OPTION", "is_bound_helper"):
            with self.subTest(name=name):
                self.assertIs(getattr(tmux_monitor, name),
                              getattr(helper_panes, name))

    def test_the_tuple_holds_both_kinds_and_not_the_store_option(self):
        self.assertEqual(
            helper_panes.BOUND_HELPER_TARGET_OPTIONS,
            ("@aitask_shadow_target", "@aitask_scratchpad_target"),
        )
        self.assertNotIn(helper_panes.SCRATCHPAD_STORE_OPTION,
                         helper_panes.BOUND_HELPER_TARGET_OPTIONS,
                         "the store option is a duplicate-lookup key, not a "
                         "helper marker")


class PythonFormatTests(unittest.TestCase):
    """Every Python helper-classifying format carries every helper option."""

    def test_frozen_aware_format(self):
        specs = monitor_core.FROZEN_AWARE_PANE_FORMAT.split("\t")
        self.assertEqual(len(specs), monitor_core._FROZEN_AWARE_ARITY)
        for opt in helper_panes.BOUND_HELPER_TARGET_OPTIONS:
            self.assertIn(f"#{{{opt}}}", specs)

    def test_sweep_format(self):
        """The direct-kill sweep reads the frozen marker and every helper option."""
        specs = helper_panes.bound_helper_sweep_format(FROZEN).split("\t")
        self.assertEqual(specs[:4],
                         ["#{pane_id}", "#{pane_pid}", "#{pid}", f"#{{{FROZEN}}}"])
        self.assertEqual(specs[4:],
                         [f"#{{{o}}}" for o in helper_panes.BOUND_HELPER_TARGET_OPTIONS])

    def test_discovery_format(self):
        specs = monitor_core.TmuxMonitor._LIST_PANES_FORMAT.split("\t")
        for opt in helper_panes.BOUND_HELPER_TARGET_OPTIONS:
            self.assertIn(f"#{{{opt}}}", specs)


class CleanupScriptTripwireTests(unittest.TestCase):
    """The bash copy reads every option — in job 1 AND job 2."""

    def _formats(self) -> list[str]:
        text = CLEANUP_SCRIPT.read_text()
        return re.findall(r"-F '([^']*)'", text)

    def test_both_jobs_have_a_format(self):
        formats = self._formats()
        self.assertEqual(len(formats), 2,
                         f"expected job 1 + job 2 `-F` formats, got {formats}")

    def test_every_helper_option_appears_in_both_formats(self):
        for fmt in self._formats():
            for opt in helper_panes.BOUND_HELPER_TARGET_OPTIONS:
                with self.subTest(fmt=fmt, opt=opt):
                    self.assertIn(f"#{{{opt}}}", fmt.split("|"))

    def test_negative_control_a_missing_option_is_detected(self):
        """The check above is not vacuous: an option absent from a format fails it."""
        fmt = self._formats()[0].replace("|#{@aitask_scratchpad_target}", "")
        self.assertNotIn("#{@aitask_scratchpad_target}", fmt.split("|"))


class _OccupancyTmux:
    """Answers `list-panes -F` from a pane model; records `split-window`."""

    def __init__(self, panes: list[dict[str, str]]):
        self.panes = panes
        self.calls: list[list[str]] = []

    def run(self, args, **_kw):
        self.calls.append(list(args))
        if args[0] == "list-panes":
            fmt = args[args.index("-F") + 1]
            rows = ["|".join(p.get(spec.strip("#{}"), "")
                             for spec in fmt.split("|"))
                    for p in self.panes]
            return 0, "\n".join(rows) + "\n"
        if args[0] == "split-window":
            return 0, "%99\n"
        return 1, ""

    def spawn(self, *_a, **_kw):
        return None

    def splits(self) -> list[list[str]]:
        return [c for c in self.calls if c[0] == "split-window"]


class OccupancyCheckTests(unittest.TestCase):
    """`_companion_check_and_split` counts bound helpers as non-occupants."""

    def _run(self, panes):
        stub = _OccupancyTmux(panes)
        saved = agent_launch_utils._TMUX
        agent_launch_utils._TMUX = stub
        try:
            result = agent_launch_utils._companion_check_and_split(
                "demo", "1", "%1", 40, None)
        finally:
            agent_launch_utils._TMUX = saved
        return result, stub

    @staticmethod
    def _pane(pane_id: str, **opts: str) -> dict[str, str]:
        return {"pane_id": pane_id, "pane_dead": "0",
                "pane_start_command": "claude", **opts}

    def test_the_sent_format_carries_every_helper_option(self):
        _result, stub = self._run([self._pane("%1")])
        fmt = stub.calls[0][stub.calls[0].index("-F") + 1]
        for opt in helper_panes.BOUND_HELPER_TARGET_OPTIONS:
            self.assertIn(f"#{{{opt}}}", fmt.split("|"))
        self.assertTrue(fmt.endswith("#{pane_start_command}"),
                        "the free-text start command must stay LAST")

    def test_a_bound_scratchpad_does_not_count_toward_the_limit(self):
        panes = [self._pane("%1"), self._pane("%2"),
                 self._pane("%3", **{"@aitask_scratchpad_target": "%1"})]
        (split_ran, companion, _agent), stub = self._run(panes)
        self.assertTrue(split_ran)
        self.assertEqual(companion, "%99")
        self.assertEqual(len(stub.splits()), 1)

    def test_negative_control_three_real_panes_refuse(self):
        panes = [self._pane("%1"), self._pane("%2"), self._pane("%3")]
        (split_ran, _companion, _agent), stub = self._run(panes)
        self.assertFalse(split_ran)
        self.assertEqual(stub.splits(), [])

    def test_a_frozen_standin_with_a_retained_target_still_counts(self):
        """Frozen first: a stand-in occupies the window whatever it carries."""
        panes = [self._pane("%1"), self._pane("%2"),
                 self._pane("%3", **{"@aitask_scratchpad_target": "%1",
                                     "@aitask_frozen": "7f3a2c1d"})]
        (split_ran, _companion, _agent), stub = self._run(panes)
        self.assertFalse(split_ran)
        self.assertEqual(stub.splits(), [])


class AgentCheckAndOutcomeTests(unittest.TestCase):
    """t2489: the caller's agent rule re-checked under the lock, the refusal
    reason reported, and the read-only occupancy twin of the split's scan."""

    _pane = staticmethod(OccupancyCheckTests._pane)

    def _run(self, panes, **kw):
        stub = _OccupancyTmux(panes)
        with patch.object(agent_launch_utils, "_TMUX", stub):
            result = agent_launch_utils._companion_check_and_split(
                "demo", "1", "%1", 40, None, **kw)
        return result, stub

    def test_agent_check_false_refuses_before_the_split(self):
        seen = []
        outcome: dict = {}

        def gone(pane):
            seen.append(pane)
            return False
        (split_ran, _c, _a), stub = self._run([self._pane("%1")],
                                              agent_check=gone, outcome=outcome)
        self.assertFalse(split_ran)
        self.assertEqual(seen, ["%1"])
        self.assertEqual(stub.splits(), [])
        self.assertEqual(outcome, {"reason": "agent_gone"})

    def test_agent_check_true_and_absent_split_identically(self):
        (ran_with, _c, _a), with_check = self._run([self._pane("%1")],
                                                   agent_check=lambda p: True)
        (ran_without, _c, _a), without = self._run([self._pane("%1")])
        self.assertTrue(ran_with and ran_without)
        self.assertEqual(with_check.splits(), without.splits())

    def test_outcome_names_each_refusing_gate(self):
        three = [self._pane("%1"), self._pane("%2"), self._pane("%3")]
        marked = [self._pane("%1"),
                  self._pane("%2", pane_start_command="ait minimonitor")]
        for panes, reason in ((three, "crowded"), (marked, "present"),
                              ([self._pane("%7")], "not_in_window")):
            with self.subTest(reason=reason):
                outcome: dict = {}
                (split_ran, _c, _a), _stub = self._run(panes, outcome=outcome)
                self.assertFalse(split_ran)
                self.assertEqual(outcome, {"reason": reason})

    def test_limit_constant_is_the_split_limit(self):
        self.assertEqual(agent_launch_utils.COMPANION_PANE_LIMIT, 3)
        two = [self._pane("%1"), self._pane("%2")]
        with patch.object(agent_launch_utils, "COMPANION_PANE_LIMIT", 2):
            (split_ran, _c, _a), _stub = self._run(two)
        self.assertFalse(split_ran)

    def test_window_occupancy(self):
        panes = [self._pane("%1"), self._pane("%2"),
                 self._pane("%3", **{"@aitask_scratchpad_target": "%1"})]
        stub = _OccupancyTmux(panes)
        with patch.object(agent_launch_utils, "_TMUX", stub):
            self.assertEqual(agent_launch_utils.companion_window_occupancy("%1"),
                             (False, 2))
            self.assertIsNone(agent_launch_utils.companion_window_occupancy("%9"))
            self.assertIsNone(agent_launch_utils.companion_window_occupancy(""))
            self.assertIs(agent_launch_utils.companion_present("%1"), False)
        self.assertEqual(stub.calls[0][:3], ["list-panes", "-t", "%1"])

    def test_maybe_spawn_forwards_the_check_and_reports_the_lock(self):
        alu_ = agent_launch_utils
        seen = []

        def split(*args, **kw):
            seen.append(kw)
            kw["outcome"]["reason"] = "agent_gone"
            return False, None, ""

        def check(pane):
            return True
        for held_value, reason in ((True, "agent_gone"), (False, "lock")):
            with self.subTest(held=held_value):
                outcome: dict = {}
                held = contextlib.contextmanager(
                    lambda *a, _v=held_value, **k: (yield _v))
                with tempfile.TemporaryDirectory() as root, \
                        patch.object(alu_, "_companion_spawn_lock", held), \
                        patch.object(alu_, "_companion_check_and_split", split):
                    pane = alu_.maybe_spawn_minimonitor(
                        "demo", "agent-t1", window_index="1", agent_pane="%1",
                        project_root=Path(root), agent_check=check,
                        outcome=outcome)
                self.assertIsNone(pane)
                self.assertEqual(outcome, {"reason": reason})
        self.assertIs(seen[0]["agent_check"], check)
        outcome = {}
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(alu_.maybe_spawn_minimonitor(
                "demo", "board", window_index="1", project_root=Path(root),
                outcome=outcome))
        self.assertEqual(outcome, {"reason": "prefix"})


# --- companion geometry beside a helper (t2461) -------------------------------

alu = agent_launch_utils
RowPane = alu._RowPane
NO_SB = "||"                         # three empty scrollbar fields (tmux 3.3a)
SB_LEFT_3_1 = "on|left|width=3,pad=1"


def _rp(left, top=0, width=40, height=50, shadow="", sb=NO_SB, pad="", frozen=""):
    return RowPane(left, top, width, height, shadow, sb, pad, frozen)


class _RowTmux(_OccupancyTmux):
    """`_OccupancyTmux` whose FIRST `list-panes` answers from ``pre`` (the
    eligibility scan) and every later one from ``post`` (the post-split
    geometry read). ``post_rc`` fails the geometry read; `resize-pane` is
    recorded and succeeds."""

    def __init__(self, pre, post=None, post_rc=0):
        super().__init__(pre)
        self.post = post if post is not None else pre
        self.post_rc = post_rc
        self._lists = 0

    def run(self, args, **kw):
        if args[0] == "list-panes":
            self._lists += 1
            if self._lists > 1:
                self.calls.append(list(args))
                if self.post_rc:
                    return self.post_rc, ""
                fmt = args[args.index("-F") + 1]
                rows = ["|".join(p.get(spec.strip("#{}"), "") for spec in fmt.split("|"))
                        for p in self.post]
                return 0, "\n".join(rows) + "\n"
        if args[0] == "resize-pane":
            self.calls.append(list(args))
            return 0, ""
        return super().run(args, **kw)

    def resizes(self):
        return [c for c in self.calls if c[0] == "resize-pane"]


def _geo(pane_id, left, width, top=0, height=50, ww=160, shadow="", sb=NO_SB, pad="",
         frozen=""):
    """A post-split geometry row as a pane dict keyed by `#{…}` spec name."""
    on, pos, style = sb.split("|")
    return {"pane_id": pane_id, "pane_left": str(left), "pane_top": str(top),
            "pane_width": str(width), "pane_height": str(height),
            "window_width": str(ww), SHADOW: shadow, SCRATCH: pad,
            "@aitask_frozen": frozen, "pane-scrollbars": on,
            "pane-scrollbars-position": pos, "pane-scrollbars-style": style}


class CompanionGeometryTests(unittest.TestCase):
    """A companion added beside a helper is a full-height right column (t2461)."""

    DEFAULT_ARGV_TAIL = ["-P", "-F", "#{pane_id}", "-l", "40", "-t", "%1"]

    @staticmethod
    def _pane(pane_id, **opts):
        return OccupancyCheckTests._pane(pane_id, **opts)

    def _split(self, stub, **kw):
        saved = alu._TMUX
        alu._TMUX = stub
        try:
            return alu._companion_check_and_split("demo", "1", "%1", 40, None, **kw)
        finally:
            alu._TMUX = saved

    # -- the split argv -------------------------------------------------------

    def test_a_shadow_in_the_window_makes_the_split_full_height(self):
        stub = _RowTmux([self._pane("%1"), self._pane("%2", **{SHADOW: "%1"})])
        self._split(stub)
        self.assertEqual(stub.splits(),
                         [["split-window", "-h", "-f", *self.DEFAULT_ARGV_TAIL,
                           *alu._COMPANION_ARGV]])

    def test_a_scratchpad_in_the_window_makes_the_split_full_height(self):
        stub = _RowTmux([self._pane("%1"), self._pane("%2", **{SCRATCH: "%1"})])
        self._split(stub)
        (argv,) = stub.splits()
        self.assertEqual(argv.count("-f"), 1)

    def test_negative_control_no_helper_keeps_the_default_split(self):
        for panes in ([self._pane("%1")], [self._pane("%1"), self._pane("%2")]):
            with self.subTest(panes=len(panes)):
                stub = _RowTmux(panes)
                self._split(stub)
                self.assertEqual(stub.splits(),
                                 [["split-window", "-h", *self.DEFAULT_ARGV_TAIL,
                                   *alu._COMPANION_ARGV]])
                # No helper: no geometry read and no resize.
                lists = [c for c in stub.calls if c[0] == "list-panes"]
                self.assertEqual(len(lists), 1)
                self.assertEqual(stub.resizes(), [])

    def test_a_frozen_standin_with_a_retained_target_is_not_a_helper(self):
        stub = _RowTmux([self._pane("%1"),
                         self._pane("%2", **{SHADOW: "%1", FROZEN: "7f3a"})])
        self._split(stub)
        (argv,) = stub.splits()
        self.assertNotIn("-f", argv)

    def test_full_height_beside_a_helper_adds_f_once(self):
        stub = _RowTmux([self._pane("%1"), self._pane("%2", **{SHADOW: "%1"})])
        self._split(stub, full_height=True)
        (argv,) = stub.splits()
        self.assertEqual(argv.count("-f"), 1)

    def test_scan_reports_has_helper(self):
        fmt = alu._companion_pane_format()
        for opts, expect in (({SHADOW: "%1"}, True), ({SCRATCH: "%1"}, True),
                             ({}, False), ({SHADOW: "%1", FROZEN: "x"}, False)):
            with self.subTest(opts=opts):
                stub = _OccupancyTmux([self._pane("%1"), self._pane("%2", **opts)])
                _rc, out = stub.run(["list-panes", "-F", fmt])
                self.assertIs(alu._scan_companion_window(out).has_helper, expect)

    # -- the target arithmetic ------------------------------------------------

    def test_row_target_table(self):
        cases = {
            (118, 0, 60): 58,     # W=160: the configured widths fit
            (78, 0, 60): 20,      # W=120: the agent floor
            (58, 0, 60): 20,      # W=100
            (20, 0, 1): 19,       # W=62, a one-column shadow keeps 19, not 10
            (21, 0, 1): 20,       # W=63
            (118, 0, 0): 117,     # shadow_pane_width 0 is a one-column shadow
            (118, 4, 0): 113,     # ... whose minimum cell with scrollbars is 5
            (118, 1, 60): 58,
            (78, 1, 60): 20,
            (10, 4, 1): 5,        # W=52, scrollbars 3+1: both at their minimum
            (9, 4, 1): None,      # W=51: both minima cannot fit
            (1, 0, 60): None,
        }
        for args, expect in cases.items():
            with self.subTest(args=args):
                self.assertEqual(alu._companion_row_target(*args), expect)

    def test_row_target_invariant(self):
        for avail in range(2, 301):
            for overhead in range(0, 7):
                for sw in (-3, 0, 1, 30, 60, 200):
                    t = alu._companion_row_target(avail, overhead, sw)
                    mc = overhead + 1
                    if avail - mc < mc:
                        self.assertIsNone(t, (avail, overhead, sw))
                    else:
                        self.assertTrue(mc <= t <= avail - mc, (avail, overhead, sw, t))

    # -- the layout guard -----------------------------------------------------

    def layout(self, **rows):
        return alu._companion_row_layout({k.replace("p", "%"): v for k, v in rows.items()},
                                         "%1", "%9")

    def test_layout_accepts_the_ordinary_row(self):
        self.assertTrue(self.layout(p1=_rp(0, width=43), p2=_rp(44, width=75, shadow="%1"),
                                    p9=_rp(120)))

    def test_layout_accepts_title_rows(self):
        self.assertTrue(self.layout(p1=_rp(0, 1, 43, 34), p2=_rp(44, 1, 75, 34, "%1"),
                                    p9=_rp(120, 1, 40, 34)))

    def test_layout_accepts_a_pad_stacked_under_the_agent(self):
        self.assertTrue(self.layout(p1=_rp(0, 0, 58, 37), p3=_rp(0, 38, 58, 12, pad="%1"),
                                    p2=_rp(59, 0, 60, 50, "%1"), p9=_rp(120)))

    def test_layout_refuses_any_other_pane_stacked_in_the_agent_column(self):
        """Only scratchpads bound to THIS agent may share its column. The same
        geometry with an unmarked pane (a second agent, a shell) or a pad bound
        to another agent is a layout someone arranged."""
        row = dict(p1=_rp(0, 0, 58, 37), p2=_rp(59, 0, 60, 50, "%1"), p9=_rp(120))
        for name, pad in (("unmarked pane", ""), ("pad bound to another agent", "%5")):
            with self.subTest(name):
                self.assertFalse(self.layout(**row, p3=_rp(0, 38, 58, 12, pad=pad)))
        self.assertTrue(self.layout(**row, p3=_rp(0, 38, 58, 12, pad="%1")))

    def test_layout_reads_bindings_whitespace_stripped(self):
        """The same rule as the other binding readers: a padded binding to the
        agent binds, a padded binding to another pane does not, and blank
        values (target or frozen) count as unset."""
        pad_row = dict(p1=_rp(0, 0, 58, 37), p9=_rp(120))
        for shadow, pad, frozen, ok in ((" %1 ", "%1", "", True),
                                        ("%1", "\t%1 ", "", True),
                                        (" %7 ", "%1", "", False),
                                        ("%1", " %7", "", False),
                                        ("%1", "%1", "  ", True)):
            with self.subTest(shadow=shadow, pad=pad, frozen=frozen):
                rows = dict(pad_row, p2=_rp(59, 0, 60, 50, shadow),
                            p3=_rp(0, 38, 58, 12, pad=pad, frozen=frozen))
                self.assertEqual(self.layout(**rows), ok)
        # A blank shadow target is no shadow at all.
        self.assertFalse(self.layout(p1=_rp(0, width=58), p2=_rp(59, width=60, shadow="  "),
                                     p9=_rp(120)))

    def test_layout_never_counts_a_frozen_standin_as_a_helper(self):
        """Frozen first: a stand-in that retained a pad target bound to the
        agent, or a shadow target, is an occupant, not a helper. Positive
        controls: the same panes unfrozen are accepted."""
        row = dict(p1=_rp(0, 0, 58, 37), p2=_rp(59, 0, 60, 50, "%1"), p9=_rp(120))
        self.assertFalse(self.layout(**row, p3=_rp(0, 38, 58, 12, pad="%1", frozen="1")))
        self.assertTrue(self.layout(**row, p3=_rp(0, 38, 58, 12, pad="%1")))
        shadow_row = dict(p1=_rp(0, width=58), p9=_rp(120))
        self.assertFalse(self.layout(**shadow_row,
                                     p2=_rp(59, width=60, shadow="%1", frozen="1")))
        self.assertTrue(self.layout(**shadow_row, p2=_rp(59, width=60, shadow="%1")))

    def test_layout_accepts_a_tiny_shadow_without_its_scrollbar(self):
        """Measured post-split: the 1-column shadow draws no scrollbar, so its
        left is unshifted while the others' are shifted by 4."""
        self.assertTrue(self.layout(p1=_rp(4, 0, 110, 30, sb=SB_LEFT_3_1),
                                    p2=_rp(118, 0, 1, 30, "%1", SB_LEFT_3_1),
                                    p9=_rp(124, 0, 36, 30, sb=SB_LEFT_3_1)))

    def test_layout_refuses_mixed_scrollbar_settings(self):
        """Everything else is the accepted ordinary row; only the companion's
        scrollbar style differs from the agent's and the shadow's."""
        wide = "on|left|width=5,pad=1"
        self.assertFalse(self.layout(p1=_rp(6, width=37, sb=wide),
                                     p2=_rp(50, width=64, shadow="%1", sb=wide),
                                     p9=_rp(121, width=39, sb="on|left|width=1,pad=0")))
        # Positive control: the same row with one shared setting is accepted.
        self.assertTrue(self.layout(p1=_rp(6, width=37, sb=wide),
                                    p2=_rp(50, width=64, shadow="%1", sb=wide),
                                    p9=_rp(126, width=34, sb=wide)))

    def test_layout_refuses_every_other_arrangement(self):
        base = dict(p1=_rp(0, width=43), p2=_rp(44, width=75, shadow="%1"), p9=_rp(120))
        cases = {
            "extra pane in another column": dict(base, p1=_rp(0, width=20),
                                                 p3=_rp(21, width=22)),
            "vertical shadow": dict(p1=_rp(0, 0, 119, 37),
                                    p2=_rp(0, 38, 119, 12, "%1"), p9=_rp(120)),
            "two shadows": dict(base, p3=_rp(0, 38, 43, 12, "%1")),
            "shadow bound to another agent": dict(base, p2=_rp(44, width=75, shadow="%7")),
            "pane right of the companion": dict(base, p9=_rp(110, width=30),
                                                p4=_rp(141, width=19)),
            "shorter shadow": dict(base, p2=_rp(44, 0, 75, 40, "%1")),
            "companion missing": dict(p1=base["p1"], p2=base["p2"]),
        }
        for name, rows in cases.items():
            with self.subTest(name):
                self.assertFalse(self.layout(**rows))

    # -- the restore, end to end through the split -----------------------------

    def _restore(self, post, shadow_width=60, post_rc=0):
        pre = [self._pane("%1"), self._pane("%2", **{SHADOW: "%1"})]
        stub = _RowTmux(pre, post, post_rc)
        result = self._split(stub, shadow_width=shadow_width)
        return result, stub

    def test_a_drifted_row_gets_one_agent_resize(self):
        result, stub = self._restore([_geo("%1", 0, 43), _geo("%2", 44, 75, shadow="%1"),
                                      _geo("%99", 120, 40)])
        self.assertEqual(result, (True, "%99", "%1"))
        self.assertEqual(stub.resizes(), [["resize-pane", "-t", "%1", "-x", "58"]])

    def test_scrollbar_overhead_bounds_the_target(self):
        _result, stub = self._restore(
            [_geo("%1", 4, 110, sb=SB_LEFT_3_1),
             _geo("%2", 118, 1, shadow="%1", sb=SB_LEFT_3_1),
             _geo("%99", 124, 36, sb=SB_LEFT_3_1)], shadow_width=1)
        self.assertEqual(stub.resizes(), [["resize-pane", "-t", "%1", "-x", "113"]])

    def test_no_resize_when_the_minima_cannot_fit(self):
        _result, stub = self._restore(
            [_geo("%1", 4, 1, ww=51, sb=SB_LEFT_3_1),
             _geo("%2", 6, 1, ww=51, shadow="%1", sb=SB_LEFT_3_1),
             _geo("%99", 15, 36, ww=51, sb=SB_LEFT_3_1)], shadow_width=1)
        self.assertEqual(stub.resizes(), [])

    def test_a_frozen_standin_with_a_retained_pad_target_gets_no_resize(self):
        """End to end through the real geometry read: the frozen field is read
        and wins over the retained scratchpad target."""
        post = [_geo("%1", 0, 55, height=25), _geo("%2", 56, 63, shadow="%1"),
                _geo("%99", 120, 40)]
        for frozen, resizes in (("1", 0), ("", 1)):
            with self.subTest(frozen=frozen):
                _result, stub = self._restore(
                    post + [_geo("%3", 0, 55, top=26, height=24, pad="%1", frozen=frozen)])
                self.assertEqual(len(stub.resizes()), resizes)

    def test_a_padded_binding_to_the_agent_gets_the_restore(self):
        _result, stub = self._restore([_geo("%1", 0, 54), _geo("%2", 55, 64, shadow=" %1 "),
                                       _geo("%99", 120, 40)])
        self.assertEqual(stub.resizes(), [["resize-pane", "-t", "%1", "-x", "58"]])

    def test_a_shadow_bound_to_another_agent_gets_no_resize(self):
        """A shadow moved in from another window (join-pane keeps its binding).
        The split is still full height (the scan sees a bound helper); only the
        restore stays out. Positive control: the same row bound to %1."""
        for target, resizes in (("%7", 0), ("%1", 1)):
            with self.subTest(target=target):
                pre = [self._pane("%1"), self._pane("%2", **{SHADOW: target})]
                stub = _RowTmux(pre, [_geo("%1", 0, 54), _geo("%2", 55, 64, shadow=target),
                                      _geo("%99", 120, 40)])
                self._split(stub)
                (split,) = [c for c in stub.calls if c[0] == "split-window"]
                self.assertIn("-f", split)
                self.assertEqual(len(stub.resizes()), resizes)

    def test_two_stacked_agents_beside_a_shadow_get_no_resize(self):
        _result, stub = self._restore([_geo("%1", 0, 55, height=25),
                                       _geo("%3", 0, 55, top=26, height=24),
                                       _geo("%2", 56, 63, shadow="%1"),
                                       _geo("%99", 120, 40)])
        self.assertEqual(stub.resizes(), [])

    def test_no_resize_when_the_companion_is_wider_than_its_cell(self):
        _result, stub = self._restore([_geo("%1", 0, 43), _geo("%2", 44, 75, shadow="%1"),
                                       _geo("%99", 120, 41)])
        self.assertEqual(stub.resizes(), [])

    def test_no_resize_on_unreadable_geometry(self):
        """The other suites' gateways render geometry fields as ""."""
        post = [dict(_geo("%1", 0, 43), pane_left=""), _geo("%2", 44, 75, shadow="%1"),
                _geo("%99", 120, 40)]
        _result, stub = self._restore(post)
        self.assertEqual(stub.resizes(), [])

    def test_a_failed_geometry_read_keeps_the_spawn_result(self):
        result, stub = self._restore([], post_rc=1)
        self.assertEqual(result, (True, "%99", "%1"))
        self.assertEqual(stub.resizes(), [])

    # -- the shadow_pane_width readers -----------------------------------------

    def test_the_launch_reader_matches_the_old_inline_read(self):
        for cfg, expect in (({}, 60), ({"shadow_pane_width": "wide"}, 60),
                            ({"shadow_pane_width": 0}, 0), ({"shadow_pane_width": -3}, -3),
                            ({"shadow_pane_width": "45"}, 45),
                            ({"shadow_pane_width": True}, 1),
                            ({"shadow_pane_width": None}, 60),
                            ({"shadow_pane_width": float("inf")}, 60),
                            ({"shadow_pane_width": float("-inf")}, 60),
                            ({"shadow_pane_width": float("nan")}, 60)):
            with self.subTest(cfg=cfg):
                self.assertEqual(alu.shadow_pane_width_setting(cfg), expect)

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML not installed")
    def test_a_bad_shadow_width_never_masks_the_minimonitor_settings(self):
        """YAML `.inf` through the public entry point: `auto_spawn: false`
        still refuses an automatic spawn, and an explicit one still splits at
        the configured `width: 73`."""
        with tempfile.TemporaryDirectory() as root:
            meta = Path(root, "aitasks", "metadata")
            meta.mkdir(parents=True)
            (meta / "project_config.yaml").write_text(
                "tmux:\n  shadow_pane_width: .inf\n"
                "  minimonitor:\n    auto_spawn: false\n    width: 73\n")
            for explicit in (False, True):
                with self.subTest(explicit=explicit):
                    splits = []

                    def split(*args, **kw):
                        splits.append((args[3], kw.get("shadow_width")))
                        return True, "%99", "%1"
                    held = contextlib.contextmanager(lambda *a, **k: (yield True))
                    stub = _OccupancyTmux([])
                    stub.spawn = lambda *a, **k: None
                    with patch.object(alu, "_TMUX", stub), \
                            patch.object(alu, "_companion_spawn_lock", held), \
                            patch.object(alu, "_companion_check_and_split", split), \
                            patch.object(alu, "attach_companion_cleanup_hook"):
                        pane = alu.maybe_spawn_minimonitor(
                            "demo", "agent-t1", window_index="1", agent_pane="%1",
                            explicit=explicit, project_root=Path(root))
                    if explicit:
                        self.assertEqual(pane, "%99")
                        self.assertEqual(splits, [(73, 60)])
                    else:
                        self.assertIsNone(pane)
                        self.assertEqual(splits, [])

    def test_the_effective_width_is_at_least_one_column(self):
        for cfg, expect in (({"shadow_pane_width": 0}, 1), ({"shadow_pane_width": -3}, 1),
                            ({}, 60), ({"shadow_pane_width": 45}, 45)):
            with self.subTest(cfg=cfg):
                self.assertEqual(alu.shadow_pane_effective_width(cfg), expect)


# --- the direct-kill sweep (t2088) -------------------------------------------

def _row(pane_id, pane_pid="100", server="9999", frozen="", shadow="",
         scratch=""):
    """One `bound_helper_sweep_format` row, BUILT FROM that format."""
    values = {"#{pane_id}": pane_id, "#{pane_pid}": pane_pid,
              "#{pid}": server, f"#{{{FROZEN}}}": frozen,
              f"#{{{SHADOW}}}": shadow, f"#{{{SCRATCH}}}": scratch}
    return "\t".join(values[s] for s in
                     helper_panes.bound_helper_sweep_format(FROZEN).split("\t"))


def _ids(cands):
    return [c.pane_id for c in cands]


class HelpersBoundToTests(unittest.TestCase):
    """The pure candidate parse."""

    def test_shadow_and_pad_bound_to_the_target_are_candidates(self):
        out = "\n".join([_row("%2", shadow="%1"), _row("%3", scratch="%1"),
                         _row("%4")]) + "\n"
        cands = helper_panes.helpers_bound_to(out, "%1")
        self.assertEqual(_ids(cands), ["%2", "%3"])
        self.assertEqual([c.option for c in cands], [SHADOW, SCRATCH])

    def test_a_frozen_pane_with_a_retained_target_is_never_a_candidate(self):
        out = _row("%2", frozen="7f3a2c1d", scratch="%1") + "\n"
        self.assertEqual(helper_panes.helpers_bound_to(out, "%1"), [])

    def test_negative_control_the_same_row_unstamped_is_a_candidate(self):
        out = _row("%2", scratch="%1") + "\n"
        self.assertEqual(_ids(helper_panes.helpers_bound_to(out, "%1")), ["%2"])

    def test_a_helper_bound_to_a_sibling_is_not_a_candidate(self):
        out = _row("%3", shadow="%5") + "\n"
        self.assertEqual(helper_panes.helpers_bound_to(out, "%1"), [])

    def test_the_target_still_listed_means_nothing(self):
        """The kill did not take, or a restart recycled the id: hands off."""
        out = "\n".join([_row("%1"), _row("%2", shadow="%1")]) + "\n"
        self.assertEqual(helper_panes.helpers_bound_to(out, "%1"), [])

    def test_a_wrong_arity_row_is_skipped(self):
        out = "%2\t100\t9999\t\t%1\n"
        self.assertEqual(helper_panes.helpers_bound_to(out, "%1"), [])

    def test_a_last_row_with_empty_trailing_fields_still_parses(self):
        """No whole-buffer strip: the final record keeps its empty fields (t1686)."""
        out = "\n".join([_row("%3", scratch="%1"), _row("%2", shadow="%1"),
                         _row("%4")])
        self.assertEqual(_ids(helper_panes.helpers_bound_to(out, "%1")),
                         ["%3", "%2"])

    def test_unsafe_values_are_skipped(self):
        """Nothing malformed may reach a guard condition."""
        out = "\n".join([_row("%2}", shadow="%1"),
                         _row("%3", pane_pid="1,2", shadow="%1"),
                         _row("%4", server="x", shadow="%1")]) + "\n"
        self.assertEqual(helper_panes.helpers_bound_to(out, "%1"), [])
        self.assertEqual(
            helper_panes.helpers_bound_to(_row("%2", shadow="#{x}") + "\n",
                                          "#{x}"), [])


def _model(**extra_panes):
    panes = {
        "%2": {"pane_id": "%2", "pane_pid": "202", "window": "w", SHADOW: "%1"},
        "%3": {"pane_id": "%3", "pane_pid": "303", "window": "w", SCRATCH: "%1"},
        "%4": {"pane_id": "%4", "pane_pid": "404", "window": "w"},
        "%5": {"pane_id": "%5", "pane_pid": "505", "window": "w", SCRATCH: "%4"},
    }
    panes.update(extra_panes)
    return TmuxServerModel(panes)


def _sweep(model, target="%1"):
    return helper_panes.kill_bound_helpers(model, target, frozen_option=FROZEN)


class KillBoundHelpersTests(unittest.TestCase):
    """The guarded sweep against a server model that evaluates conditions."""

    def test_kills_only_the_target_s_helpers(self):
        model = _model()
        self.assertEqual(_sweep(model), ["%2", "%3"])
        self.assertEqual(sorted(model.panes), ["%4", "%5"])

    def test_no_bare_kill_pane_is_ever_issued(self):
        model = _model()
        _sweep(model)
        kills = [c for c in model.calls if c[0] == "kill-pane"]
        self.assertEqual(len(kills), 2)
        self.assertEqual(model.bare_kills(), [],
                         "every kill must sit inside an if-shell branch")

    def test_a_failed_listing_dispatches_nothing(self):
        model = _model()
        model.list_ok = False
        self.assertEqual(_sweep(model), [])
        self.assertEqual([c[0] for c in model.calls], ["list-panes"])

    def test_a_kill_that_did_not_take_is_not_reported(self):
        model = _model()
        model.kill_ok = False
        self.assertEqual(_sweep(model), [])
        self.assertIn("%2", model.panes)

    def test_a_frozen_pane_with_a_retained_target_survives(self):
        model = _model(**{"%6": {"pane_id": "%6", "pane_pid": "606",
                                 FROZEN: "7f3a2c1d", SHADOW: "%1"}})
        _sweep(model)
        self.assertIn("%6", model.panes)

    def test_the_target_still_alive_kills_nothing(self):
        model = _model(**{"%1": {"pane_id": "%1", "pane_pid": "101"}})
        self.assertEqual(_sweep(model), [])
        self.assertEqual(sorted(model.panes), ["%1", "%2", "%3", "%4", "%5"])

    def test_an_unsafe_target_dispatches_nothing(self):
        model = _model()
        self.assertEqual(_sweep(model, target="%1}"), [])
        self.assertNotIn("if-shell", [c[0] for c in model.calls])


class SweepRaceTests(unittest.TestCase):
    """The model changes BETWEEN the listing and the guarded dispatch.

    Each mutation must leave the candidate alive and unreported; the control
    with no mutation kills it. One candidate (%2), so each assertion is about
    exactly the pane the mutation touched.
    """

    def _race(self, mutate):
        model = TmuxServerModel({
            "%2": {"pane_id": "%2", "pane_pid": "202", SHADOW: "%1"},
            "%4": {"pane_id": "%4", "pane_pid": "404"},
        })
        fired = []

        def hook():
            if not fired:
                fired.append(True)
                if mutate is not None:
                    mutate(model)
        model.before_dispatch = hook
        killed = _sweep(model)
        self.assertEqual(fired, [True], "the dispatch was never reached")
        return model, killed

    def test_control_no_mutation_kills_the_candidate(self):
        model, killed = self._race(None)
        self.assertEqual(killed, ["%2"])
        self.assertNotIn("%2", model.panes)

    def test_restart_recycles_the_id_into_an_unrelated_pane(self):
        def restart(m):
            m.server_pid = "7777"
            m.panes["%2"] = {"pane_id": "%2", "pane_pid": "999"}
        model, killed = self._race(restart)
        self.assertEqual(killed, [])
        self.assertIn("%2", model.panes)

    def test_restart_recycles_the_id_into_a_pane_bound_to_the_same_id(self):
        """Same id, same binding, same process id — only the server differs.

        Proves the server-pid half alone rejects it.
        """
        def restart(m):
            m.server_pid = "7777"
        model, killed = self._race(restart)
        self.assertEqual(killed, [])
        self.assertIn("%2", model.panes)

    def test_the_candidate_is_frozen_after_the_listing(self):
        def freeze(m):
            m.panes["%2"][FROZEN] = "7f3a2c1d"
        model, killed = self._race(freeze)
        self.assertEqual(killed, [])
        self.assertIn("%2", model.panes)

    def test_the_candidate_is_rebound_to_another_agent(self):
        def rebind(m):
            m.panes["%2"][SHADOW] = "%4"
        model, killed = self._race(rebind)
        self.assertEqual(killed, [])
        self.assertIn("%2", model.panes)

    def test_the_candidate_s_process_is_replaced(self):
        def respawn(m):
            m.panes["%2"]["pane_pid"] = "203"
        model, killed = self._race(respawn)
        self.assertEqual(killed, [])
        self.assertIn("%2", model.panes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
