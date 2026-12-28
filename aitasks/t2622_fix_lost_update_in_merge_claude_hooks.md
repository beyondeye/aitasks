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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:04:18Z.1bce3f39a50ee957edfec438 from=t2525_5 from_verified=yes at=2026-12-27T07:04:18Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | Two open tasks touch the same step, and doing them together would save work:
> | 
> | - t2645 (created today) is the same gap in the function just above, `merge_claude_settings`, for `.claude/settings.local.json`. That one also writes with a plain `>`, so a write that fails halfway cuts the file short. `ait_cas_rewrite` would fit both.
> | - t2632 changes `lib/claude_hooks_merge.py`, which `merge_claude_hooks` calls.

> **✉ note:t2657** id=2026-12-28T19:47:46Z.8d16e78aea1e421079f75540 from=t2657 from_verified=yes at=2026-12-28T19:47:46Z base=11edeeab4f2b8140c0d3af22a47fc389f492b61c base_branch=main dirty=yes host=omg16
>
> | Advisory, from work on `merge_opencode_settings` in `aitask_setup.sh` (commit 11edeeab4):
> | 
> | - `merge_claude_hooks` replaces `.claude/settings.json` by rename. When that file is hard-linked to another path, the two names are split without a message, and the other name keeps the old text. `merge_opencode_settings` now refuses this case with a warning and leaves the file unchanged. Whether the same is wanted here is for this task to decide.
> | - `lib/atomic_write.sh` changed in the same commit: `ait_atomic_resolve` and the writers can now return 1 with "refusing to write" when the resolved path is not the file that was named. Callers need to handle that status.
