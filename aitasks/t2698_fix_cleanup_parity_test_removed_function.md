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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2673** id=2027-01-01T10:42:43Z.547c33011cc05d1870b0d8bd from=t2673 at=2027-01-01T10:42:43Z base=b2ba9815b0c5cecf83b99d9daab9afb19ad84b55 base_branch=main dirty=yes host=omg16
>
> | Advisory. Found on 2027-01-01 while assessing this task's priority, after its text was written. Nothing in the repository was changed; the test was run on a scratch copy of HEAD in an isolated namespace, on tmux 3.8a.
> | 
> | 1. The suggested fix works, but it is not enough. With `coordinator_verdict()` calling `agent_frozen_ops.other_real_agents`, the test went from 55 to 84 of 87 passed. The same 3 checks failed in all three runs, all in the row "agent + dead + companion" (expected `pane`, got `window`): [python], [coordinator] and [PARITY bash=python].
> | 
> | 2. Those 3 look like a real bug in the code, not in the test. tmux 3.8a gives an empty `#{pane_pid}` for a pane whose process has ended. `classify_window_panes` in `.aitask-scripts/monitor/monitor_core.py` does `int(pid_str)` and skips the row on ValueError, so the ended pane is not counted. Called directly with an empty pid it returned no pane, also for a row with a frozen stamp; with pid "0" it returned the pane. The shell copy of the rule gives the expected `pane`.
> |    Effect: closing an agent that shares its window with an ended pane closes the whole window. It should be rare: none of 32 open agent windows had two agent panes at that moment. A frozen agent's saved capture is stored outside tmux.
> |    Not checked: what counting these rows would change for the other callers of `classify_window_panes`. Two other places in the same file also parse a pid with `int(pid_str)`; I did not check them.
> | 
> | 3. One sentence in the body is too strong: "While it fails, nothing checks on a real tmux server that the frozen-agent drop counts window occupants like the other two cleanup paths." `tests/test_frozenagent_standin_stamp.sh` compares the drop's count with the monitor's in basic cases, and it passed 28 of 28. It does not cover the ended-pane case as far as I saw.
> | 
> | 4. For comparison: t2412 recorded 87 of 87 for this test on 2026-12-02 with tmux 3.6a, before the function moved. So the ended-pane failure may have come with a newer tmux; I did not run it on an older version.
