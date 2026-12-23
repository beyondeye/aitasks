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

- `.aitask-scripts/aitask_setup.sh:4051 — merge_claude_hooks reads, merges and replaces .claude/settings.json without checking for a change in between, so a concurrent write is lost`

## Diagnostic context

Review of t2554_3 found the same race in the new edit-capture setup, which writes the same file. There it was fixed with `ait_cas_rewrite` from `.aitask-scripts/lib/registry_cas.sh` (see `setup_edit_capture` in `aitask_setup.sh`), and tested through the `AIT_CAS_BEFORE_SWAP_HOOK` seam in `tests/test_edit_capture_setup.sh`. The session-hook path was left alone because it was outside that task.

## Suggested fix

Use the same compare-and-swap rewrite in `merge_claude_hooks`, and test it with a write that lands between the read and the swap.
