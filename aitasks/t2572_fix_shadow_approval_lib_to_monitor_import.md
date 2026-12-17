---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2528
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-17 14:59
updated_at: 2026-12-17 22:00
---

## Origin

Spawned from t2566 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/shadow_approval.py:71` — lib/ module builds a path into the monitor TUI package (`MONITOR_DIR = os.path.join(SCRIPTS_DIR, "monitor")`), so `tests/test_no_lib_to_tui_import.sh` fails with a layer-inversion finding; unrelated to t2566 (last touched by t2419).

## Diagnostic context

While verifying t2566, `bash tests/test_no_lib_to_tui_import.sh` reported
`Results: 12 passed, 1 failed`:

```
FAIL: lib/ reaches up into a TUI package (layer inversion):
  INVERSION: shadow_approval.py:monitor:71:MONITOR_DIR = os.path.join(SCRIPTS_DIR, "monitor")
  -> move the shared code down into lib/ (as t1217 did for task_yaml),
     or, if genuinely sanctioned, add '<file>:<pkg>' to ALLOWLIST with a reason.
```

`lib/shadow_approval.py` prepends `monitor/` to `sys.path` so it can
`from prompt_patterns import PROMPT_PATTERNS_BY_AGENT`. t2566 did not touch this
file; the guard was already red before t2566's change.

## Suggested fix

Either move `monitor/prompt_patterns.py` (or the part `shadow_approval` needs)
down into `lib/`, leaving a re-export in `monitor/` for its existing importers,
as t1217 did for `task_yaml`. Or, if the dependency is sanctioned, add
`shadow_approval.py:monitor` to the guard's ALLOWLIST with a reason. Then
`bash tests/test_no_lib_to_tui_import.sh` must pass.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-17T20:00:30Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-17T20:29:23Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T21:43:57Z status=pass attempt=1 type=human
