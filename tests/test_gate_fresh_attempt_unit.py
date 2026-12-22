#!/usr/bin/env python3
"""Unit tests for the fresh-attempt helpers and the strict `run` parser.

Pure functions only — no ledger, no subprocess. The end-to-end behaviour of
`ait gates run <id> --fresh-attempt` lives in tests/test_gate_fresh_attempt.sh.

Run: python3 tests/test_gate_fresh_attempt_unit.py
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".aitask-scripts", "lib"))

import gate_orchestrator as go  # noqa: E402

PASS = 0
FAIL = 0


def check(desc, expected, actual):
    global PASS, FAIL
    if expected == actual:
        PASS += 1
    else:
        FAIL += 1
        print(f"FAIL: {desc}\n  expected: {expected!r}\n  actual:   {actual!r}")


def usage_error(argv, parser=go._parse_run_args):
    try:
        parser(argv)
    except go._UsageError as exc:
        return str(exc)
    return None


def main() -> int:
    global PASS, FAIL
    PASS = FAIL = 0
    REG = {
        "b": {"type": "machine", "verifier": "x", "unlocks": ["t"]},
        "t": {"type": "machine", "verifier": "x", "unlocks": []},
        "h": {"type": "human", "unlocks": []},
        "p": {"type": "machine", "kind": "procedure", "verifier": "x", "unlocks": []},
        "nv": {"type": "machine", "verifier": "", "unlocks": []},
        "odd": {"type": "", "verifier": "x", "unlocks": []},
    }

    # --- classify_gates / classify_set ----------------------------------------
    check("run set / ledger-read / unclassifiable split",
          (["b", "t", "nv"], ["h", "p"], ["odd", "missing"]),
          go.classify_gates(["b", "t", "h", "p", "nv", "odd", "missing"], REG))
    check("empty set", "empty", go.classify_set([], REG))
    check("human + procedure only -> nonmachine", "nonmachine", go.classify_set(["h", "p"], REG))
    check("a machine gate -> machine", "machine", go.classify_set(["h", "b"], REG))
    check("only an unregistered gate -> machine, never nonmachine",
          "machine", go.classify_set(["missing"], REG))
    check("an unknown type -> machine", "machine", go.classify_set(["h", "odd"], REG))
    check("missing registry -> machine", "machine", go.classify_set(["b"], {}))

    # --- combine_verdict -------------------------------------------------------
    cv = go.combine_verdict
    check("all pass", "pass", cv({"a": "pass", "b": "skip"}))
    check("fail beats pending", "fail", cv({"a": "fail", "b": "not_run:upstream_pending"}))
    check("error beats fail", "error", cv({"a": "fail", "b": "error"}))
    check("pending beats pass", "pending", cv({"a": "pass", "b": "not_run:upstream_pending"}))
    check("upstream_failed ranks as fail", "fail", cv({"b": "not_run:upstream_failed"}))
    check("upstream_error ranks as error", "error", cv({"b": "not_run:upstream_error"}))
    check("a write error forces error", "error", cv({"a": "pass"}, ["a"]))
    check("an unclassifiable gate forces error", "error", cv({"a": "pass"}, [], ["z"]))
    check("nothing ran, nothing unmet -> pass", "pass", cv({}))
    check("worst cause of several", "upstream_error",
          go.worst_cause(["upstream_pending", "upstream_error", "upstream_failed"]))

    # --- topo_waves --------------------------------------------------------------
    linear = {"a": {"type": "machine"}, "b": {"type": "machine"}, "c": {"type": "machine"}}
    check("linear default: one gate per wave", ([["a"], ["b"], ["c"]], []),
          go.topo_waves(["a", "b", "c"], linear))
    fan = {"a": {"unlocks": ["b", "c"]}, "b": {"unlocks": []}, "c": {"unlocks": []}}
    check("fan-out: siblings share a wave", ([["a"], ["b", "c"]], []),
          go.topo_waves(["a", "b", "c"], fan))
    check("fan-out: declared order inside the wave", ([["a"], ["c", "b"]], []),
          go.topo_waves(["a", "c", "b"], fan))
    cyc = {"a": {"unlocks": ["b"]}, "b": {"unlocks": ["a"]}, "c": {"unlocks": []}}
    check("cycle: members left over, the rest still waved", ([["c"]], ["a", "b"]),
          go.topo_waves(["a", "b", "c"], cyc))

    # --- format_attempt_line ---------------------------------------------------
    check("full line", "ATTEMPT:X|set=machine|verdict=fail|ran=b|not_run=t:upstream_failed|kept=h",
          go.format_attempt_line("X", "machine", "fail", ["b"], [("t", "upstream_failed")], ["h"]))
    check("empty lists render as empty values", "ATTEMPT:X|set=empty|verdict=none|ran=|not_run=|kept=",
          go.format_attempt_line("X", "empty", "none", [], [], []))
    check("several entries are comma-joined",
          "ATTEMPT:X|set=machine|verdict=pending|ran=|not_run=b:upstream_pending,t:upstream_pending|kept=",
          go.format_attempt_line("X", "machine", "pending", [],
                                 [("b", "upstream_pending"), ("t", "upstream_pending")], []))

    # --- strict parser ---------------------------------------------------------
    for argv, needle in [
        (["f", "--bogus"], "unknown option --bogus"),
        (["f", "--gate", "--bogus"], "missing value for --gate"),
        (["f", "--fresh-attempt", "--gate"], "missing value for --gate"),
        (["f", "--gate", "g", "--fresh-attempt"], "--fresh-attempt cannot be combined"),
        (["f", "--fresh-attempt", "--dry-run"], "--fresh-attempt cannot be combined"),
        (["f", "--gate", "g", "--dry-run"], "--gate and --dry-run cannot be combined"),
        (["f", "--registry"], "missing value for --registry"),
        (["f", "--registry", ""], "empty value for --registry"),
        (["f", "--max-parallel", "x"], "--max-parallel must be an integer"),
        (["f", "--gate", "a", "--gate", "b"], "--gate given more than once"),
        (["f", "--fresh-attempt", "--fresh-attempt"], "--fresh-attempt given more than once"),
        (["f", "g"], "expected exactly one <task-file>, got 2"),
        ([], "expected exactly one <task-file>, got 0"),
    ]:
        err = usage_error(argv)
        check(f"usage error for {argv}", True, err is not None and needle in err)
    check("unlocked rejects an unknown option", True,
          "unknown option" in (usage_error(["f", "--bogus"], go._parse_unlocked_args) or ""))

    a = go._parse_run_args(["f", "--task-id", "7", "--fresh-attempt", "--max-parallel", "3"])
    check("accepted form", ("f", "7", True, False, None, 3),
          (a["task_file"], a["task_id"], a["fresh_attempt"], a["dry_run"], a["gate"], a["max_parallel"]))
    check("defaults", (go.DEFAULT_REGISTRY, 2, False),
          (go._parse_run_args(["f"])["registry"], go._parse_run_args(["f"])["max_parallel"],
           go._parse_run_args(["f"])["fresh_attempt"]))
    for mp in ("0", "-1"):
        parsed = go._parse_run_args(["f", "--max-parallel", mp])["max_parallel"]
        eng = go.Engine("unused.md", "1", os.path.join(HERE, "no_such_registry.yaml"), parsed, [])
        check(f"--max-parallel {mp} is accepted", int(mp), parsed)
        check(f"--max-parallel {mp} clamps to one worker", 1, eng.max_parallel)
    for text, val in (("+2", 2), ("1_0", 10), (" 3", 3)):
        check(f"--max-parallel {text!r} parses as int() does", val,
              go._parse_run_args(["f", "--max-parallel", text])["max_parallel"])
    # Pin the interpreter's int digit limit so the check does not depend on
    # PYTHONINTMAXSTRDIGITS; an interpreter without one has nothing to test.
    if hasattr(sys, "set_int_max_str_digits"):
        old_limit = sys.get_int_max_str_digits()
        sys.set_int_max_str_digits(4300)
        try:
            check("an over-long --max-parallel is a usage error", True,
                  "--max-parallel must be an integer"
                  in (usage_error(["f", "--max-parallel", "9" * 4301]) or ""))
        finally:
            sys.set_int_max_str_digits(old_limit)
    else:
        print("SKIP: over-long --max-parallel (no int digit limit)")
    check("--max-parallel does not take the next option as its value", True,
          "missing value for --max-parallel" in (usage_error(["f", "--max-parallel", "--dry-run"]) or ""))
    check("check-args: valid run line", 0, go.main(["check-args", "run", "f", "--fresh-attempt"]))
    check("check-args: bad run line", 2, go.main(["check-args", "run", "f", "--bogus"]))
    check("check-args: bad unlocked line", 2, go.main(["check-args", "unlocked", "f", "--bogus"]))
    check("check-args: valid unlocked line", 0, go.main(["check-args", "unlocked", "f", "--registry", "r"]))
    check("check-args: unknown verb", 2, go.main(["check-args", "list", "f"]))
    check("topo_waves reuses a given predecessor map", ([["c"], ["a"], ["b"]], []),
          go.topo_waves(["a", "b", "c"], {}, {"a": ["c"], "b": ["a"], "c": []}))
    check("--max-parallel takes a negative integer as its value", True,
          usage_error(["f", "--max-parallel", "-1"]) is None)
    check("main returns 2 on a usage error", 2, go.main(["run", "f", "--bogus"]))

    print(f"\nResults: {PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


class ScriptChecksTest(unittest.TestCase):
    """Collects the script-style checks under unittest discovery (t1211)."""

    def test_all_checks_pass(self):
        self.assertEqual(main(), 0, "script checks failed — see stdout above")


if __name__ == "__main__":
    sys.exit(main())
