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
