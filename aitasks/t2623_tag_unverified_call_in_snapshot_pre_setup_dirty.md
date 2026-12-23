---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [codeagent]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-23 09:44
updated_at: 2026-12-23 09:44
---

## Origin

Spawned from t2554_3 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_setup.sh:6682 (snapshot_pre_setup_dirty) — the _ait_list_framework_changes call has no unverified: tag, so tests/test_setup_failopen_probes.sh fails on HEAD`

## Diagnostic context

`bash tests/test_setup_failopen_probes.sh` gives 120 passed, 1 failed: `S: every call site carries its own unverified: tag`. The same failure appears on a clean copy without t2554_3's changes.

## Suggested fix

Read what the tag asserts in the test before adding it: the call must really handle a listing that could not be read. If it does not, fix that and then tag it.
