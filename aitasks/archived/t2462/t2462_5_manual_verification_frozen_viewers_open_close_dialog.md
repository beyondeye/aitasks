---
priority: medium
effort: medium
depends: [t2462_4]
issue_type: manual_verification
status: Done
labels: [verification, manual]
active_gates: []
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.08c6f06389cd
verifies: [t2462_1, t2462_2, t2462_3, t2462_4]
premise_baseline: 96ac873599d6ce453c2a1b36669f0fe27d8a4626 @ 2026-12-09 13:01
assigned_to: dario-e@beyond-eye.com
anchor: 2462
followup_kind: manual_verification
created_at: 2026-12-09 13:01
updated_at: 2026-12-21 16:14
completed_at: 2026-12-21 16:14
archival_id: arc_7a3e13b602fa5ba0
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [x] [t2462_1] Freeze agents in two registered repos; `aitask_frozen.sh census --all-roots` lists both roots with open counts and per-record lines — PASS 2026-12-21 16:13 auto: real store census --all-roots lists 4 registered roots (aitasks 34, aitasks_go 2, thinking_app 14, thinking_backend 22 open) with per-record CENSUS lines; isolated run also listed projA/projB (+ non-ok projC)
- [x] [t2462_1] `aitask_frozen.sh close <id> --expect-pane <pane>` removes the viewer pane, its minimonitor and the window; the record stays frozen with an empty pane_id — PASS 2026-12-21 16:13 auto: isolated real viewer: close 2e5645b6 --expect-pane %2 -> CLOSED:...|minimonitor:closed; viewer %2, minimonitor %3 and window gone; record state frozen, pane_id empty, no lease
- [x] [t2462_1] After that close, wait past one monitor maintenance interval (10+ min): reconcile does not resurrect the viewer — PASS 2026-12-21 16:13 auto: closed 14:01:26Z; maintenance passes at 14:06:22Z and 14:12:10Z (proven by an exited-viewer canary respawned each time); census still gone, no viewer window at 14:12Z
- [x] [t2462_1] `aitask_frozen.sh reopen <id>` brings the viewer back with exactly one minimonitor in its window — PASS 2026-12-21 16:13 auto: after the wait, reopen 2e5645b6 -> REOPENED|fresh|sA:agent-pick-11|%19; window holds the viewer plus exactly one minimonitor (%20)
- [x] [t2462_1] `kill -KILL` a stand-in's process from another shell: census shows `exited`; `reopen <id>` restarts it in the same pane with one minimonitor — PASS 2026-12-21 16:13 auto: kill -KILL of stand-in pid -> pane_dead=1, census exited|%9; reopen -> REOPENED|respawned, same pane %9, live, one minimonitor (%10); F 'o' on an exited row also restarted %7 in place
- [x] [t2462_2] Press `q` in a stand-in: the viewer and its minimonitor close, the record is kept, and it is still closed 10+ minutes later — PASS 2026-12-21 16:13 auto: send-keys q in real stand-in %4 -> viewer, minimonitor %6 and window gone; record frozen, pane_id empty, capture kept; still closed at 14:12Z after two maintenance passes
- [x] [t2462_2] Press `q` in `ait frozenagent` list mode: it quits normally — PASS 2026-12-21 16:13 auto: ait frozenagent (list mode) + q -> app exited rc=0, records unchanged (6)
- [x] [t2462_2] Select text in a viewer and press Ctrl+C: it copies and does not exit or close the viewer — PASS 2026-12-21 16:13 auto: SGR mouse drag over a viewer line then Ctrl+C -> 'Copied 1 line(s)', tmux buffer holds the text (OSC52), viewer pane still alive and census open
- [x] [t2462_3] Open `F` in the minimonitor at 40 columns: rows (repo + records with title, state, window, time) fit without clipped borders — PASS 2026-12-21 16:13 auto: minimonitor F at 40 cols: header, per-repo rows with counts, 3-line records (t<id> #short, title, state/time/window) inside intact borders; long window names and counts clip with an ellipsis inside the box
- [x] [t2462_3] In F, close one repo's viewers: their windows and minimonitors go, records stay, and the outcome message reports the per-root result — PASS 2026-12-21 16:13 auto: F in projA minimonitor (40 cols), Space on projB header, c, confirm 'Close 2 viewer(s)?' -> report 'Closed 2/2 viewer(s) / projB: 2 closed'; both viewers, minimonitors and windows gone, records frozen with empty pane_id
- [x] [t2462_3] In F, open them again: viewers land with their minimonitors, current-repo viewers in the followed session, other repos in their own sessions — PASS 2026-12-21 16:13 auto: F in the full monitor (sA, projA), o on t12 (closed), t13 (exited) and projB -> t12 new window in sA, t13 restarted in place, projB records new windows in sB; each new window got one minimonitor
- [x] [t2462_3] In F, a non-ok foreign root and a survivor record are shown but cannot be selected — PASS 2026-12-21 16:13 auto: projC (unregistered) shows 'missing - not selectable' with no mark box; a fabricated restore survivor (aitask-restore-<id>-<nonce> window + @aitask_restore_attempt) shows survivor with no box; 'a' and Space leave both unmarked; Enter explains why
- [x] [t2462_3] Open `F` in the full monitor: same dialog and actions; `F` appears in minimonitor `H` help — PASS 2026-12-21 16:13 auto: F in ait monitor opens the same dialog (same rows/counts/keys), and its o action worked (item 11); minimonitor H help lists 'F  Frozen viewers'
- [x] [t2462_4] Read the frozenagent, minimonitor, monitor and freeze-and-restore workflow pages: q / close / open / exited / Ctrl+C descriptions match the observed behavior — PASS 2026-12-21 16:13 auto: frozenagent reference/how-to, minimonitor reference/how-to, monitor reference/how-to and freeze-and-restore lifecycle read; q/ctrl+q close, list-mode q quits, ctrl+c copies / quit hint, exited -> in place or maintenance, close keeps record - all match observed

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2462_2** id=2026-12-15T08:06:35Z.164402f624f68de2fde20748 from=t2462_2 from_verified=yes at=2026-12-15T08:06:35Z base=abd02260f80f9e63e46fba56c564df23e16dfe7f base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2462_2 (code commit abd02260f), for the manual-verification checklist. These may be worth adding beside the existing t2462_2 items:
> | 
> | - Ctrl+Q in a record's own stand-in should behave exactly like `q`: it closes the viewer and minimonitor and keeps the record. It is Textual's built-in binding for the same Quit action, and the override applies to it.
> | - Rebind the viewer's Quit (shortcut editor, then relaunch the viewer). The new key should close the stand-in, `q` should no longer do so, and any "press again" message should name the new key.
> | - Ctrl+C in a stand-in with nothing selected should only show the quit hint; it must never close.
> | - `q` in a record opened from list mode should quit normally, not close.
> | 
> | Automated coverage already exists: tests/test_frozen_close_live.sh case 4c (a real viewer, `q` via send-keys, reconcile prints KEEP:<id>|pane_gone) and QuitClosesStandinTests in tests/test_frozenagent_app.py.

> **👁 note:read** id=2026-12-21T10:43:35Z.75796f318edf31c49a565edd by=t2462_5 at=2026-12-21T10:43:35Z mode=explicit ids=2026-12-15T08:06:35Z.164402f624f68de2fde20748

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:workflow_done** run=2026-12-21T14:15:36Z status=pass attempt=1 type=human
>
> Note: archival:arc_7a3e13b602fa5ba0
