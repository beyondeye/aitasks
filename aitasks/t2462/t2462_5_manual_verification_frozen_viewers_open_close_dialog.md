---
priority: medium
effort: medium
depends: [t2462_4]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2462_1, 2462_2, 2462_3, 2462_4]
premise_baseline: 96ac873599d6ce453c2a1b36669f0fe27d8a4626 @ 2026-12-09 13:01
anchor: 2462
followup_kind: manual_verification
created_at: 2026-12-09 13:01
updated_at: 2026-12-09 13:01
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [ ] [t2462_1] Freeze agents in two registered repos; `aitask_frozen.sh census --all-roots` lists both roots with open counts and per-record lines
- [ ] [t2462_1] `aitask_frozen.sh close <id> --expect-pane <pane>` removes the viewer pane, its minimonitor and the window; the record stays frozen with an empty pane_id
- [ ] [t2462_1] After that close, wait past one monitor maintenance interval (10+ min): reconcile does not resurrect the viewer
- [ ] [t2462_1] `aitask_frozen.sh reopen <id>` brings the viewer back with exactly one minimonitor in its window
- [ ] [t2462_1] `kill -KILL` a stand-in's process from another shell: census shows `exited`; `reopen <id>` restarts it in the same pane with one minimonitor
- [ ] [t2462_2] Press `q` in a stand-in: the viewer and its minimonitor close, the record is kept, and it is still closed 10+ minutes later
- [ ] [t2462_2] Press `q` in `ait frozenagent` list mode: it quits normally
- [ ] [t2462_2] Select text in a viewer and press Ctrl+C: it copies and does not exit or close the viewer
- [ ] [t2462_3] Open `F` in the minimonitor at 40 columns: rows (repo + records with title, state, window, time) fit without clipped borders
- [ ] [t2462_3] In F, close one repo's viewers: their windows and minimonitors go, records stay, and the outcome message reports the per-root result
- [ ] [t2462_3] In F, open them again: viewers land with their minimonitors, current-repo viewers in the followed session, other repos in their own sessions
- [ ] [t2462_3] In F, a non-ok foreign root and a survivor record are shown but cannot be selected
- [ ] [t2462_3] Open `F` in the full monitor: same dialog and actions; `F` appears in minimonitor `H` help
- [ ] [t2462_4] Read the frozenagent, minimonitor, monitor and freeze-and-restore workflow pages: q / close / open / exited / Ctrl+C descriptions match the observed behavior
