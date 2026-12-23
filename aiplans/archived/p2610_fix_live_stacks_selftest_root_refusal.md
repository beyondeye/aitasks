---
Task: t2610_fix_live_stacks_selftest_root_refusal.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2610: accept the "on hold" refusal in the live_stacks self-test

## Context

`live_stacks.py --selftest` always ends in `SELFTEST FAILED`. Its admission check
"the script itself refuses live mode without root" runs `live_capture.py` as a
non-root user and expects "only as root" on stderr. t2484 deliberately put live mode
on hold, and `live_capture.py:733` now exits with "live mode is on hold" before the
root check at line 736. The refusal is right; the check is stale. t2514 may lift the
hold later, which makes the root message reachable again.

## Files to change

- `aidocs/benchmarks/monitor_cpu/live_stacks.py`

## Steps

1. In `admission_cases` (line 2834), accept either refusal:

   ```python
   # While live mode is on hold the script exits before its root check, so
   # either refusal is right here. capture_unit_cases pins the hold itself.
   check("the script itself refuses live mode without root",
         res.returncode != 0
         and res.stderr.startswith(("live_capture: live mode is on hold",
                                    "live_capture: live mode runs only as root")),
         res.stderr.strip())
   ```

   The check stays correct before and after the hold is lifted. Matching the start
   of stderr, not a substring, tells a deliberate `sys.exit` refusal from a crash: a
   traceback carrying the same message starts with "Traceback" and fails the check, as
   does an argparse error. Lifting the hold by accident is still
   caught by "live mode ... is refused outright: on hold" in `capture_unit_cases`
   (line 3133), which stays as it is. `live_capture.py` is not touched.

2. After the code is committed, send t2514 an advisory note with `./ait note`: this
   check accepts both messages and needs no edit, but the line-3133 check must change
   when the hold is lifted.

Not in scope: the `fast` profile level failures seen under load. By the code
(`if profile == "mid" and top is None`), they only lower that profile's reported
range and do not affect the verdict.

## Verification

- Run `admission_cases` and `capture_unit_cases` alone: every line `ok`.
- Control: the unmodified `admission_cases` fails on exactly this one check.
- Mutation on a scratch copy of the directory: with the hold's `sys.exit` removed
  from `live_capture.py`, the changed check still passes via "only as root", and the
  line-3133 hold check fails.
- Second mutation on the scratch copy: with the hold's `sys.exit(...)` turned into
  `raise RuntimeError(...)` with the same message, the changed check fails.
- `/usr/bin/python3 aidocs/benchmarks/monitor_cpu/live_stacks.py --selftest --quick`
  ends in `SELFTEST PASSED`. If a timing case fails under load, report which one.

Then Step 9 (Post-Implementation): gates, archival, push.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Final Implementation Notes
- **Actual work done:** The refusal check in `admission_cases` accepts either of the two exact `live_capture:` refusal prefixes at the start of stderr. `live_capture.py` and the separate hold check are unchanged.
- **Deviations from plan:** `--selftest --quick` does not end in `SELFTEST PASSED`. The refusal check passes, but an unrelated timing control fails (see the upstream defect below). The full-length self-test was not run.
- **Files added during implementation:** None
- **Issues encountered:** Controls run: the old check fails on the hold message; with the hold removed the new check passes on "only as root" and the hold check fails; with the hold raised as a `RuntimeError` the new check fails (admission cases only, because the exception also aborts `capture_unit_cases`).
- **Key decisions:** Prefix match instead of substring match, so a traceback carrying the same message is not taken for a refusal.
- **Documentation review:** No documentation changed
- **Upstream defects identified:**
  - `aidocs/benchmarks/monitor_cpu/live_stacks.py:3326 — the in-step negative control ("without jitter the true CPU falls outside the bounds") caught 0 of 4 processes in 2 of 2 full "--selftest --quick" runs (load about 5 rising to 18), so the self-test still ends in SELFTEST FAILED; run alone with the same arguments it caught 4 of 4 in 7 of 7 runs (load 11-16), also right after the hidden-work fixture. Cause unknown; the full-length self-test was not run`
