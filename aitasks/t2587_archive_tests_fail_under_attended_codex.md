---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [test_infrastructure, task-archive]
gates: [risk_evaluated]
anchor: 2524
followup_kind: upstream_defect
created_at: 2026-12-21 12:21
updated_at: 2026-12-21 12:21
---

## Origin

Spawned from t2524_1 during Step 8b review.

## Upstream defect

- tests/test_archive_scratchpad_prune.sh — fails whenever `CODEX_THREAD_ID` is set (exit 2 at case 1), though it passes without it.
- The same holds for nine more archive test files, measured 2026-12-21 against main after 78d1c6e6d (each passes with `CODEX_THREAD_ID` unset):
  - exit 1: `tests/test_archive_carryover.sh`, `tests/test_archive_carryover_anchor.sh`, `tests/test_archive_verification_gate.sh`, `tests/test_verification_stale.sh`;
  - exit 2: `tests/test_archive_folded.sh`, `tests/test_archive_no_overbroad_add.sh`, `tests/test_archive_obsolete.sh`, `tests/test_archive_related_issues.sh`, `tests/test_archive_shadow_prune.sh`.

## Diagnostic context

`aitask_archive.sh`'s `approval_guard` runs only when `CODEX_THREAD_ID` is set
(an attended Codex tool shell). It calls `"$SCRIPT_DIR/aitask_gate.sh"
approvals-settled <task>`, and when that call fails it reads
`APPROVALS:blocked|approval state could not be read`, printing
`APPROVAL_BLOCKED` and exiting 2. The scratch repositories these tests build
copy `aitask_archive.sh` but not `aitask_gate.sh`, so under attended Codex
every archival in them is blocked and the suites fail. Run from a Codex
session, they are therefore red for a reason unrelated to the code under test.
(`gate_guard` has the same dependency, but it falls back to `NO_GATES` on
failure, so it does not block.)

t2524_1 hit this in its new `tests/test_archive_plain_words_prune.sh` (a
review concern) and fixed it there by copying the real `aitask_gate.sh` into
the fixture: the suite then passes with and without `CODEX_THREAD_ID`, all 66
assertions. None of the ten files above mentions `CODEX_THREAD_ID` or copies
`aitask_gate.sh`; no shared helper under `tests/lib/` handles it either.

Reproduce: `CODEX_THREAD_ID=probe bash tests/test_archive_scratchpad_prune.sh; echo $?`

## Suggested fix

Ship the real `aitask_gate.sh` in each scratch repo that copies
`aitask_archive.sh`, preferably once in a shared fixture helper (for example
the archive setup used by these tests, or `tests/lib/test_scaffold.sh`)
rather than per file, then re-run all ten with and without `CODEX_THREAD_ID`.
Do not unset `CODEX_THREAD_ID` in the tests: that would hide the approval
check instead of exercising it.
