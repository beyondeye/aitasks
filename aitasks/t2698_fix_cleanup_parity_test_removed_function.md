---
priority: low
priority_changed_at: 1798799446270-30b633d1
priority_reasons: [edge_case, correctness_risk]
priority_explanation: "Test repair; a passing test covers the basic cases. It uncovers one rare bug: on tmux 3.8a an ended pane beside an agent is overlooked, so closing the agent closes the whole window. None of 32 open agent windows had two agent panes (2027-01-01)."
priority_verified_at: 2027-01-01 12:30
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor, frozen_agents, tests]
gates: [risk_evaluated]
anchor: 2584
followup_kind: upstream_defect
created_at: 2026-12-31 13:01
updated_at: 2027-01-01 12:30
---

## Origin

Spawned from t2673 during Step 8b review.

## Upstream defect

- `tests/test_cleanup_rule_parity.sh:282 — 32 of 87 checks fail with "module 'agent_freeze' has no attribute '_other_real_agents'": the test calls a function that no longer exists`

## Diagnostic context

t2673 ran this test because it changes code near the pane-kill rule. The result was 55 of 87 passed, 32 failed. A clean checkout of the commit t2673 started from (`d5349de87`) gives the same 32 failures, so they are not from t2673.

`coordinator_verdict()` in the test calls `agent_freeze._other_real_agents(target)`. The function moved in t2462_1 (`1eedc6397`): it is now `other_real_agents(pane_id)` in `.aitask-scripts/lib/agent_frozen_ops.py:1228`, with the same result (a count, or `None` when it could not be taken).

The failure is easy to miss: the test refuses to run beside a live framework tmux server, which is where agents normally work. It was run in an isolated namespace here. t2084 plans to run this same test.

While it fails, nothing checks on a real tmux server that the frozen-agent drop counts window occupants like the other two cleanup paths.

## Suggested fix

Not tried: call `agent_frozen_ops.other_real_agents` in `coordinator_verdict()`, and correct the two comments in the file that name the old function (lines 8 and 267). Then run the whole test and look at every remaining failure, since the 32 rows have not been compared since the move.
