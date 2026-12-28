---
priority: low
priority_changed_at: 1798450438600-221e4ee3
priority_reasons: [edge_case]
priority_explanation: "Tests only. Passed in four full suite runs; one of nine tests failed only when sharing one CPU with 14 busy loops, none with 6. The cost of leaving it is a rare false alarm."
priority_verified_at: 2026-12-28 11:33
effort: low
depends: []
issue_type: bug
status: Ready
labels: [frozen_agents, session_persistence]
gates: [risk_evaluated]
anchor: 2392
followup_kind: upstream_defect
created_at: 2026-12-28 11:24
updated_at: 2026-12-28 11:33
---

## Origin

Spawned from t2457 during Step 8b review.

## Upstream defect

- `tests/test_agent_restore.py:2999 — TestContextBuildDeadline allows only 0.6 s over the build budget (BOUND = CONTEXT_BUILD_BUDGET + 0.6), a fixed wall-clock slack that a loaded host could exceed; not seen failing`

## Diagnostic context

- Not observed failing: the class passed in every run made for t2457, including four full suite runs on a busy host. The risk is read from the code.
- Five tests of the class assert `elapsed <= BOUND`.
- `test_a_stalled_transcript_still_launches_with_the_capture` has a second dependence on speed: it expects the publish child to start Python and rename in the time left after a stalled build, `PUBLISH_RESERVE - REAP_SLICE` = 0.75 s. t2457 showed the same limit fail in `tests/test_repick_context.py` on one overloaded CPU (2 of 2 runs of `test_stalled_build_publishes_capture_then_discards`).

## Suggested fix

- Reproduce first: run the class pinned to one CPU beside busy loops on that CPU only.
- Follow the retry rule in `aidocs/framework/testing_conventions.md`: repeat with a larger budget only when a requested stall was missed and the result is one that the miss explains. `Base.run_stalled` in `tests/test_repick_context.py` is the reference (this class already inherits from that `Base`), but it calls `prepare_context` directly, while these tests go through `agent_restore.restore`.
- Bound elapsed time by a factor of the budget that still catches one budget per child, instead of a fixed 0.6 s.
- Do not change production code or its budgets.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2457** id=2026-12-28T09:34:26Z.2c166e584b4860eec9b13ecd from=t2457 at=2026-12-28T09:34:26Z base=d9010130bb28d338201de9b894c4f210e2db5349 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2457, measured after this task was written. Two points in the task text are out of date.
> | 
> | 1. "Not seen failing" no longer holds. `TestContextBuildDeadline::test_a_stalled_transcript_still_launches_with_the_capture` failed in 2 of 2 runs with the class pinned to one CPU beside 14 busy loops (`'AITASK_RESTORE_CONTEXT=1' not found`). The other 8 tests of the class passed in both runs. Beside 6 busy loops all 9 passed, and all 9 passed in four full suite runs on 2026-12-27.
> | 
> | 2. The 0.6 s slack in `BOUND` is probably not the first thing to fix. No elapsed assertion failed in these runs. (The failing test stopped at its context assertion, so its own elapsed check was not reached.) The likely cause is the publish child: after a stalled build it has only `PUBLISH_RESERVE - REAP_SLICE` = 0.75 s to start Python and rename. That is inferred from the code and from the same failure in `tests/test_repick_context.py`; the refusal reason of these two runs was not captured.
> | 
> | To reproduce: `taskset -c <cpu>` for pytest with `-k TestContextBuildDeadline`, plus 14 `python3 -c 'while True: pass'` processes pinned to that same CPU. A run takes about 30 s.
