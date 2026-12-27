---
priority: high
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: [t1343_1]
issue_type: feature
status: Done
labels: [aitask_monitormini]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-24 15:16
updated_at: 2026-12-27 09:00
completed_at: 2026-12-27 09:00
archival_id: arc_bc0cea1766f12d50
---

## Context

Many agents edit one shared checkout. Parent t1343 adds an advisory signal: each running task declares the files it will edit, a scan compares the declarations (t1343_1, delivered), and minimonitor shows the result (t1343_3). Nothing in this feature blocks, sends keys or stops an agent.

About 90 minimonitors run at once. The first plan for t1343_3 had each of them find its checkout, watch the scan file and compete to refresh it. On 2026-12-24 the user decided the opposite: the shared status server does the work once and every minimonitor only draws the result, as with the frozen-agent badges. That made t1343_3 too large, so it was split:

- this task: overlap computation, server scheduling, protocol, client access, local fallback and load measurements. It changes nothing on screen;
- t1343_3: the mark, pinned card, session counter, detail dialog, key and user docs. It depends on this task;
- t1343_4: manual verification, last.

The approved plan is this task's plan file, `aiplans/p1343/`. It holds the complete overlap rules, the wire additions and replacement rules, the time limits and the acceptance limits. Read it first.

Decisions that bind this task:

- The regular stream stays compact. File paths are sent only on request.
- Results expire 30 s after their scan, judged by the reader's clock, also when the server stops responding.
- One implementation of the overlap rules, used by the server and by the local fallback.
- Protocol changes are additive; `proto` stays 1.
- No scan without a subscriber that asked for overlaps.
- The existing scan snapshot and lock stay the coordination point between servers and other consumers.
- A server restart must still finish within its 5 s limit.

## Key Files to Modify

- `.aitask-scripts/lib/claims_overlap.py` (new): parsing, levels, details, `OverlapService`.
- `.aitask-scripts/lib/bounded_run.py`: optional `grace` on `run_bounded`.
- `.aitask-scripts/lib/file_claims.py`: optional `cancelled` and `grace` on `cached_scan`, `_refresh` and `resolve_root`; optional `timeout` on `resolve_root`.
- `.aitask-scripts/monitor/status_protocol.py`, `status_server.py`, `status_client.py`, `monitor_shared.py` (`build_monitor_client`).
- Tests, fixture, benchmark and the two contract documents listed in the plan.

## Reference Files for Patterns

- `aidocs/framework/monitor_status_protocol.md`: "Shared jobs", "Frozen-agent badges", the `options` member, "Exit" and "Restart".
- `.aitask-scripts/lib/frozen_sitrep_pass.py`: background work off the tick, with pause, resume and close.
- `status_server.py`: `_maintenance_loop`, `server_info`, `_commit` (how `options` is dropped when a frame is too large), `_subscribe`, `_drop`, `close`.
- `status_client.py`: `job_runner`, `_switch_subscribed`, `_enter_fallback`, `_quiet_request`.
- `file_claims.py`: `cached_scan`, `expired_form`, `compute_verdicts`. Contract: `aidocs/framework/file_claims.md`.
- `aidocs/framework/testing_conventions.md`, `aidocs/framework/tmux_gateway.md`.

## Implementation Plan

1. Overlap rules and details as pure functions.
2. `OverlapService`: checkout lookup, scan schedule, limits, bounded stop.
3. Additive protocol members, the `overlap_detail` request and explicit replacement rules.
4. Server: own 1 s loop, demand from interested subscribers only, publication, details from memory.
5. Client: one read interface, with `job_runner` as the only decision between server, local and none.
6. Contract documents.
7. Load measurement at 1, 30 and 90 subscribers.

## Verification Steps

- `tests/test_claims_overlap.py`, `tests/test_monitor_overlaps.py`, the existing status protocol, server and client tests, then `bash tests/run_all_python_tests.sh`.
- Real restarts with `ait monitor --restart-server` on an isolated tmux server: a hung checkout lookup, a scan child that ignores TERM, and both. The old server is gone within 5 s and leaves no process.
- Load measurement: scans, parses and lookups are the same at 1, 30 and 90 subscribers, and the 95th percentile of the status refresh time rises by at most 10 ms. If a limit is missed, show the numbers before t1343_3 starts.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-25T06:14:51Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-25T07:08:54Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-27T06:54:57Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-27T07:00:36Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ad0820dfba1c0422

> **✅ gate:risk_evaluated** run=2026-12-27T07:00:36Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/1343_5/risk_evaluated_2026-12-27T07:00:36Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-27T07:01:22Z status=pass attempt=1 type=human
>
> Note: archival:arc_bc0cea1766f12d50
