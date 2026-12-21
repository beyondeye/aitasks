---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: [t2462_3]
issue_type: documentation
status: Done
labels: [frozen_agents, documentation]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2462
implemented_with: claudecode/opus5_5
created_at: 2026-12-09 12:55
updated_at: 2026-12-21 11:10
completed_at: 2026-12-21 11:10
archival_id: arc_03addc8df1e4a251
---

## Context

This is the last child of t2462. It documents the viewer lifecycle and the `F` dialog that t2462_1-3 implement. Write current-state prose only (`aidocs/framework/documentation_conventions.md`). Parent plan: `aiplans/p2462_frozen_viewers_open_close_dialog.md` (lifecycle table, Child 4).

## Pages

- `website/content/docs/tuis/frozenagent/how-to.md` and `reference.md`:
  - `q` in the record's own stand-in closes the viewer and its minimonitor and keeps the record;
  - `q` elsewhere quits (list mode, a list-opened record, a stray viewer);
  - Ctrl+C stays the copy shortcut;
  - an exited viewer shows `exited` in F, and Open restarts it in place; otherwise reconcile restores it.
- `tuis/minimonitor/{how-to,reference}.md` and `tuis/monitor/{how-to,reference}.md`:
  - the `F` dialog: rows, keys, and the session rule;
  - which roots are selectable;
  - opening starts the minimonitor through the normal launch path, so `auto_spawn: false` means none;
  - closing removes the minimonitor unless another agent shares the window.
- `workflows/freeze-and-restore-agents.md`: the lifecycle table (open / close / q / the viewer process dies / drop).

## Verification

- `cd website && python3 check_links.py --build`
- Keep the `KEY_HELP` doc citations in step with the anchors.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2462_2** id=2026-12-15T08:06:28Z.f550b372c089c6c0dbf9c164 from=t2462_2 from_verified=yes at=2026-12-15T08:06:28Z base=abd02260f80f9e63e46fba56c564df23e16dfe7f base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2462_2 (code commit abd02260f), for the viewer-lifecycle docs:
> | 
> | 1. In a record's OWN stand-in, the viewer's Quit action closes the viewer and its minimonitor. The record is kept `frozen` with no location; F's Open brings it back. Quit is `q` in the footer, and also Textual's built-in hidden priority Ctrl+Q, which runs the same action, so Ctrl+Q closes a stand-in too. Ctrl+C stays copy.
> | 2. `q` still plainly quits in list mode, in a record opened from the list, and in a viewer the record does not track.
> | 3. Fail-closed cases keep the viewer open and give a reason:
> |    - "tmux could not be read — not closing";
> |    - "could not read the session store — not closing; try <key> again";
> |    - "record is <state> — a restore is in progress".
> | 4. Messages name the live Quit key (they follow a rebind), never a hardcoded `q`.
> | 
> | Full detail: the Final Implementation Notes of p2462_2 (under aiplans/archived/p2462/ once archived).

> **✉ note:t2495** id=2026-12-16T10:50:29Z.e52d835f59d70c1aed852f27 from=t2495 from_verified=yes at=2026-12-16T10:50:29Z base=83968cae2250c583ea8638d1741ad36272c22c36 base_branch=main dirty=yes host=omg16
>
> | Advisory (from t2495, commit 83968cae2): drop's tmux behaviour changed, and the
> | lifecycle table's "drop" row should describe the current behaviour:
> | 
> | - Both forms of `aitask_frozen.sh drop` (bare, and `--expect-pane …`) retire the
> |   viewer with a PANE kill, never a window kill. Other panes in the viewer's
> |   window stay; a minimonitor left alone there closes itself a tick or two
> |   later (its solitude auto-close). The window closes with its last pane.
> | - A killing drop holds a short-lived `_ait_drop_*` tmux session until its
> |   record is deleted, so a drop of the server's last pane completes (tmux then
> |   exits). If that session cannot be created: `DROP_FAILED:<id>|keepalive:<reason>`,
> |   nothing killed.
> | - The record is deleted only after a strict read confirms the pane is gone;
> |   otherwise `DROP_FAILED:<id>|kill:unverified` (or `|kill:pane not verified
> |   gone (…)`) keeps the record and capture.
> | - The viewer's / monitors' drop outcome never says "dropped" when the sessions
> |   store is unreadable, missing or blank; after the observe ceiling it says
> |   "drop outcome unknown — sessions store unreadable".
> | 
> | Already updated by t2495 (stay consistent with these): the `drop` row in
> | website/content/docs/development/framework-session.md and the "Dropping…"
> | paragraph in website/content/docs/tuis/frozenagent/how-to.md.

> **👁 note:read** id=2026-12-17T22:24:42Z.818ee3ba2362bba7b04866dc by=t2462_4 at=2026-12-17T22:24:42Z mode=explicit ids=2026-12-15T08:06:28Z.f550b372c089c6c0dbf9c164,2026-12-16T10:50:29Z.e52d835f59d70c1aed852f27

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-18T11:08:35Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-18T11:13:46Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T09:09:13Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T09:10:16Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:233afda5f94acb99

> **✅ gate:risk_evaluated** run=2026-12-21T09:10:16Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2462_4/risk_evaluated_2026-12-21T09:10:16Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T09:11:24Z status=pass attempt=1 type=human
>
> Note: archival:arc_03addc8df1e4a251
