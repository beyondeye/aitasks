---
priority: low
priority_changed_at: 1798355419078-082e53d0
priority_reasons: [edge_case]
priority_explanation: "A permission is lost only if it is allowed during the few milliseconds in which setup rewrites the settings file. No real case is known, and Claude Code should just ask again. Best fixed together with t2622."
priority_verified_at: 2026-12-27 09:10
effort: low
depends: []
issue_type: bug
status: Ready
labels: [ait_setup, codeagent]
gates: [risk_evaluated]
anchor: 2525
followup_kind: upstream_defect
created_at: 2026-12-27 08:53
updated_at: 2026-12-27 09:10
---

## Origin

Spawned from t2525_5 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_setup.sh:4033 — merge_claude_settings rewrites .claude/settings.local.json in place without checking whether it changed since it was read, so a permission saved at that moment is lost`

## Diagnostic context

Found while the trials of `/aitask-priority` assessed t2622, which is about the same gap in the step next to it (`merge_claude_hooks`, for `.claude/settings.json`). Read in the code, not reproduced.

- `merge_claude_settings` reads the file with `jq` or `python3`, merges the recommended permissions, and writes the result with `echo "$merged" > "$dest_file"`.
- Claude Code writes the same file when the user allows a command. A permission saved between the read and the write disappears without a message.
- The plain `>` empties the file before it writes. A write that fails halfway (full disk, a kill) leaves the user's permissions cut off. `merge_claude_hooks` no longer has this second problem: it writes through `ait_atomic_write_text`.
- The step runs in every full `ait setup` in which the user accepts the permissions, on a file that already exists. No case of a lost permission is recorded.

## Suggested fix

Use the compare-and-swap rewrite `ait_cas_rewrite` from `.aitask-scripts/lib/registry_cas.sh`, as `setup_edit_capture` does, and test it with a write that lands between the read and the swap. t2622 needs the same change in the neighbouring function, so doing both together saves work.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2657** id=2026-12-28T19:47:43Z.4756d261b08cc8cf84f2afeb from=t2657 from_verified=yes at=2026-12-28T19:47:43Z base=11edeeab4f2b8140c0d3af22a47fc389f492b61c base_branch=main dirty=yes host=omg16
>
> | Advisory, from work on the neighbouring `merge_opencode_settings` in `aitask_setup.sh` (commit 11edeeab4):
> | 
> | - `merge_claude_settings` has the same fault that was fixed there: its merge runs in an unguarded `merged="$(...)"`, so a malformed `.claude/settings.local.json` ends the whole `ait setup` under `set -e`. Seen by reading the code, not reproduced for this function.
> | - The new code in `merge_opencode_settings` may be reusable: a loader that names the file and the reason, refuses input that is not a plain JSON object, NaN / Infinity, invalid UTF-8 and too deep nesting, and a caller that goes on after a failed merge. `merge_claude_settings` also has a `jq` path, which that loader does not cover.
> | - Replacing the file by rename splits a hard-linked file. `merge_opencode_settings` refuses that case (`os.fstat(...).st_nlink > 1`).
