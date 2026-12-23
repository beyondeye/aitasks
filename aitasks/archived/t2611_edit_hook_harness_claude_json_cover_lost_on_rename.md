---
priority: high
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2554_3]
issue_type: test
status: Done
labels: [testing, codeagent]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-22 22:48
updated_at: 2026-12-23 17:38
completed_at: 2026-12-23 17:38
archival_id: arc_25ec98f2e48256a8
---

## Context

The live edit-hook harness (`tests/lib/edit_hook_live.py`) covers the real `~/.claude.json` with a synthetic file, through a bind mount in a private mount namespace. In the third live `who_edits` run of t2554_3 (2026-12-22, Claude Code 2.1.354), a record for the scratch project still landed in the real `~/.claude.json`. The harness's guard found it afterwards. The record grants no trust (`hasTrustDialogAccepted: false`).

**Likely cause, not traced for that run:** when a program outside the namespace replaces `~/.claude.json` by rename, the bind mount over it is dropped, and a trial process then sees the real file. A small scratch experiment showed that effect: `mount --bind fake real` in a private namespace, then `mv new real` outside it, and a read inside returns the new file. Any other live Claude Code session can trigger it. Every live Claude scenario shares this cover, not only `who_edits`.

`who_edits` is switched off through `UNSAFE` in `edit_hook_live.py`. The incident is recorded in `aidocs/framework/edit_hook_feasibility.md` ("What was built") and `tests/data/edit_hooks/README.md` ("Known gap").

## What to do

1. Confirm the cause offline, with the namespace script the harness uses.
2. Make a live trial unable to write the real `~/.claude.json` while other Claude sessions are running. Credentials must still be read in place and never copied.
3. Check the other covered files (`~/.codex/config.toml`, `~/.codex/hooks.json`) and the read-only binds for the same weakness.
4. Add an offline regression test that replaces the covered file by rename while the namespace is up.
5. Then remove `who_edits` from `UNSAFE`. A new live run needs the user's consent for its turns. The hook entry with quotes around `$CLAUDE_PROJECT_DIR` has not run in a live session yet.

## Out of scope

Editing or cleaning the user's `~/.claude.json`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-23T14:32:13Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-23T14:44:00Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T15:35:45Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T15:38:13Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7774d36fdccff211

> **✅ gate:risk_evaluated** run=2026-12-23T15:38:13Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2611/risk_evaluated_2026-12-23T15:38:13Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T15:46:08Z status=pass attempt=1 type=human
>
> Note: archival:arc_25ec98f2e48256a8
