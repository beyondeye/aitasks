---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [tests]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 17:46
updated_at: 2026-12-24 19:23
---

## Origin

Spawned from t2615 during Step 8b review.

## Upstream defect

- `tests/test_skill_rerender.sh:131 — moves the live .opencode/skills directory away during a test (and writes _t777_20_test_* fixtures live), so suites beside it see no OpenCode skills and a killed run leaves the checkout without them`

## Diagnostic context

Lines 131-142 rename `.opencode/skills` to `.opencode/skills.bak_t77720` in the project checkout, run a case, and rename it back. The EXIT trap restores it, but `kill -9` skips the trap. During the window, `aitask_skill_verify.sh` reports missing OpenCode stubs, and OpenCode sessions in this checkout have no skills. The suite also writes `_t777_20_test_*` fixture skills into the live trees.

## Suggested fix

Run the suite in a scratch checkout, as `tests/test_skill_verify.sh` does since t2615, so the rename and the fixtures happen in the copy. Then drop `_t777_20_test_` from `FOREIGN_FIXTURE_PREFIXES` in that suite.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T17:23:13Z status=pass attempt=1 type=human
