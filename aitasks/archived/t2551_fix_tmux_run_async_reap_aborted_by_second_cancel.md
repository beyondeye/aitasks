---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [minimonitor, performance]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
followup_kind: upstream_defect
implemented_with: codex/gpt6_2_sol
created_at: 2026-12-16 09:28
updated_at: 2026-12-16 22:45
completed_at: 2026-12-16 22:45
---

## Origin

Spawned from t2522 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/tmux_exec.py:833 — TmuxClient.run_async's reap after kill (timeout and cancellation branches) is aborted by a further cancellation, so a caller that cancels twice can return before the child is reaped (the status server now avoids this by cancelling once and awaiting)`

## Diagnostic context

t2522 added an `except asyncio.CancelledError:` branch to
`TmuxClient.run_async`. The branch kills the child, then reaps it inside
`contextlib.suppress(BaseException)` and re-raises. The `TimeoutError` branch
reaps inside `suppress(Exception)`.

The bug: a second cancellation during either reap ends the reap early. The
`BaseException` branch swallows the second cancel and re-raises the first. The
`Exception` branch lets the cancel propagate. In both cases the call returns
while the killed child is still unreaped, so it stays in `/proc` with
`returncode` None until asyncio's child watcher notices.

A t2522 reviewer reproduced this through the status server: the deadline
cancelled the overdue `show-options` reads, then `close()` cancelled them
again. After `close()`, both PIDs were still visible in 1 of 6 runs.

t2522 fixed only its own call site:
- the server cancels each read once and then only awaits it
  (`StatusServer._option_stragglers`);
- the gateway timeout is a later backstop (`OPTION_GATEWAY_BACKSTOP`), so the
  deadline's cancel cannot land inside the gateway's timeout reap.

Every other async caller of the gateway is still exposed.

## Suggested fix

Make the reap in both branches survive further cancellations. Once the child
has been killed, `proc.wait()` returns promptly, so the gateway can loop:
catch `CancelledError` around the wait, remember it, finish the reap, then
re-raise one `CancelledError`. Add a test that cancels a `run_async` call twice
(the second cancel during an observed slow reap) and asserts the child is
reaped before the task finishes. A pre-fix control should fail it.
`tests/test_monitor_status_server.py::OptionsDeadlineTests::test_close_during_the_reap_waits_for_it`
shows the observed-reap pattern.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T10:27:05Z status=pass attempt=1 type=human
>
> Note: approval:32bb230fa8694046be2954e639ab2957:b28705f6b2216228

> **✅ gate:review_requested** run=2026-12-16T10:31:02Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T11:03:23Z status=pass attempt=1 type=human
>
> Note: approval:4d14c2bd99ea4c43a2ce52caaae79bdb:e729f5041de6fe12

> **✅ gate:merge_approved** run=2026-12-16T14:15:50Z status=pass attempt=1 type=human
>
> Note: approval:84c8bce398634677836c2f8f0151741d:4f53cda18c2baa0c

> **🔄 gate:risk_evaluated** run=2026-12-16T20:45:05Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:4654d486d07ac755

> **✅ gate:risk_evaluated** run=2026-12-16T20:45:05Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2551/risk_evaluated_2026-12-16T20:45:05Z-risk_evaluated-a1.log`
