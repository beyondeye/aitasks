---
Task: t2462_5_manual_verification_frozen_viewers_open_close_dialog.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
---

# t2462_5 — manual verification, autonomous auto-execution record

Strategy: autonomous. Every item ran against the real code: the real
`ait frozenagent --record` viewer, the real `ait minimonitor` companion that
`reopen` started through `maybe_spawn_minimonitor` (`auto_spawn: true`), and the
real `ait monitor`. Except for item 1, the run used an isolated environment, so
the user's live viewers were never touched:

- a private tmux server `-L ait_verify_av2462_<rand>` (gateway via
  `AITASKS_TMUX_SOCKET`; `TMUX` / `TMUX_PANE` unset);
- a scratch store and capture dir (`AITASKS_AGENT_SESSIONS_FILE`,
  `AITASKS_FROZEN_DIR`, `AITASKS_REPICK_CONTEXT_DIR`, `AITASKS_AGENT_MARKS_FILE`);
- a scratch project registry (`AITASKS_PROJECTS_INDEX`) registering two scratch
  projects `projA` (session `sA`) and `projB` (session `sB`): each one a git
  repo with a copied `ait` and a symlinked `.aitask-scripts`. A third project,
  `projC`, was left unregistered;
- `AITASKS_MONITOR_SERVER=0` and `AITASKS_MAINTENANCE_CLAIM=0`, so the monitors
  in the private server ran the background maintenance themselves, on the real
  600 s interval;
- frozen records were seeded through the store CLI (`upsert`, `freeze-begin`,
  `freeze-commit`), exactly as `tests/test_frozen_close_live.sh` seeds them.

## Execution Log

### Item 1
- Item text: Freeze agents in two registered repos; `aitask_frozen.sh census --all-roots` lists both roots with open counts and per-record lines
- Approach: CLI invocation (read-only, real store) + isolated store
- Action run: `./.aitask-scripts/aitask_frozen.sh census --all-roots`
- Output (trimmed): `CENSUS_ROOT:ok|aitasks|34|0|0|0|0|0|…`, `CENSUS_ROOT:ok|aitasks_go|2|…`, `CENSUS_ROOT:ok|thinking_app|14|…`, `CENSUS_ROOT:ok|thinking_backend|22|…`, each followed by `CENSUS:<id>|open|%N|<window>|<task>|<at>|<root>` lines. Isolated: `CENSUS_ROOT:ok|projA|3|…`, `CENSUS_ROOT:ok|projB|2|…`, `CENSUS_ROOT:missing|projC|…`, `CENSUS_COUNT:6`
- Verdict: pass

### Item 2
- Item text: `aitask_frozen.sh close <id> --expect-pane <pane>` removes the viewer pane, its minimonitor and the window; the record stays frozen with an empty pane_id
- Approach: CLI invocation on the private server
- Action run: `aitask_frozen.sh close 2e5645b6 --expect-pane %2`, then `list-panes -a` and `aitask_agent_sessions.sh show`
- Output (trimmed): `CLOSED:2e5645b6|%2|minimonitor:closed` (rc 0); no pane `%2`/`%3` and no window `agent-pick-11`; `state:frozen`, `pane_id:` empty, `op_nonce:` empty
- Verdict: pass

### Item 3
- Item text: After that close, wait past one monitor maintenance interval (10+ min): reconcile does not resurrect the viewer
- Approach: real-time wait with a positive control. An exited viewer (canary: `kill -KILL` of the stand-in of `54e51872`), which a maintenance reconcile does respawn, proved when each pass ran.
- Action run: closed at 14:01:26Z. A direct `aitask_frozen.sh reconcile` gave `KEEP:2e5645b6|pane_gone`. The canary was armed at 14:02:09Z and was respawned at 14:06:22Z (the process start time of the new stand-in). It was re-armed at 14:07:38Z and respawned at 14:12:10Z. Census was then read at 14:12Z.
- Output (trimmed): `CENSUS:2e5645b6|gone|-|…`; no `agent-pick-11` window after two maintenance passes and 10 min 44 s
- Verdict: pass

### Item 4
- Item text: `aitask_frozen.sh reopen <id>` brings the viewer back with exactly one minimonitor in its window
- Approach: CLI invocation after the item 3 wait
- Action run: `aitask_frozen.sh reopen 2e5645b6`; `list-panes -t =sA:agent-pick-11`
- Output (trimmed): `REOPENED:2e5645b6|fresh|sA:agent-pick-11|%19`; panes `%19` (`@aitask_frozen 2e5645b6`, `ait frozenagent --record 2e5645b6`) and `%20` (`minimonitor:<pid>`); minimonitor count 1
- Verdict: pass

### Item 5
- Item text: `kill -KILL` a stand-in's process from another shell: census shows `exited`; `reopen <id>` restarts it in the same pane with one minimonitor
- Approach: CLI invocation
- Action run: `kill -KILL <pane_pid of %9>`; census; `aitask_frozen.sh reopen fc2eba28`
- Output (trimmed): `dead=1 pid=[]`; `CENSUS:fc2eba28|exited|%9|…`; `REOPENED:fc2eba28|respawned|sB:agent-pick-21|%9`; `%9` live with a new pid, and `%10` is its only minimonitor; census `open|%9`. F's `o` on an exited row (item 11) also restarted `%7` in place.
- Verdict: pass

### Item 6
- Item text: Press `q` in a stand-in: the viewer and its minimonitor close, the record is kept, and it is still closed 10+ minutes later
- Approach: TUI interaction (`send-keys q` to the real viewer) + the item 3 wait
- Action run: `send-keys -t %4 q` at 14:01:36Z; checked at once and again at 14:12Z
- Output (trimmed): viewer `%4`, minimonitor `%6` and window `agent-pick-12` gone; `state:frozen`, `pane_id:` empty, capture files kept; reconcile `KEEP:5877614a|pane_gone`; still `gone` after the 14:06:22Z and 14:12:10Z maintenance passes
- Verdict: pass

### Item 7
- Item text: Press `q` in `ait frozenagent` list mode: it quits normally
- Approach: TUI interaction
- Action run: a new window running `ait frozenagent; echo EXITED rc=$?`; `send-keys q`
- Output (trimmed): list rendered (`frozen records: 6`); after `q`: `EXITED rc=0`; census still had 6 records
- Verdict: pass

### Item 8
- Item text: Select text in a viewer and press Ctrl+C: it copies and does not exit or close the viewer
- Approach: TUI interaction: SGR mouse sequences sent with `send-keys -l` (press, drag, release over the capture line), then `C-c`, with `set-clipboard on` on the private server
- Action run: drag over row 2 of `%11`, then `send-keys C-c`; `show-buffer`
- Output (trimmed): notification `Copied 1 line(s)`; tmux buffer `captured output of agent-pick-`; pane alive, running the same command; census `open|%11`
- Verdict: pass

### Item 9
- Item text: Open `F` in the minimonitor at 40 columns: rows (repo + records with title, state, window, time) fit without clipped borders
- Approach: TUI interaction: minimonitor companion pane at 40×50
- Action run: `send-keys -t %12 F`; `capture-pane`
- Output (trimmed): the box border is intact on every row. The header reads `Frozen agents  6  in 3 repos`. Each repo row has its counts line (`0 open · 1 exited · 2 clos…`). Each record has three lines: `t11  #2e56`, `no title`, `closed · 12-21 14:00Z · a…`. The window name and the long counts line clip with an ellipsis inside the box; the full value shows under Enter details.
- Verdict: pass

### Item 10
- Item text: In F, close one repo's viewers: their windows and minimonitors go, records stay, and the outcome message reports the per-root result
- Approach: TUI interaction: F in projA's minimonitor (`%8`, 40 columns), Space on the `projB` header, `c`, then a click on Close
- Action run: as above; `list-panes -a`; census; `show`
- Output (trimmed): confirmation `Close 2 viewer(s)?`, followed by the documented text. Notifications `Closing 2 viewer(s)…`, then `Closed 2/2 viewer(s) / projB: 2 closed`. No `agent-pick-21` / `agent-pick-22` windows remained and no minimonitors there; both records `state:frozen` with `pane_id:` empty; census `gone`.
- Verdict: pass

### Item 11
- Item text: In F, open them again: viewers land with their minimonitors, current-repo viewers in the followed session, other repos in their own sessions
- Approach: TUI interaction from the full monitor in `sA` (projA). This also exercises item 13's "same actions".
- Action run: F; marked `t12` (closed, projA), `t13` (exited, projA) and the `projB` header (two closed); `o`
- Output (trimmed): `sA:agent-pick-12 %21` + minimonitor `%22`; `sA:agent-pick-13 %7` restarted in place; `sB:agent-pick-21 %23` + `%24` and `sB:agent-pick-22 %25` + `%26`; census showed all five `open`
- Verdict: pass

### Item 12
- Item text: In F, a non-ok foreign root and a survivor record are shown but cannot be selected
- Approach: TUI interaction. The fabricated survivor was a live `sleep` pane in a window `aitask-restore-<id>-deadbeef` with `@aitask_restore_attempt <id>:deadbeef`, which is the shape `is_restore_survivor` classifies.
- Action run: F → `a` (mark all), then Space and Enter on the `t23` (survivor) row and on the `t31` (projC) row
- Output (trimmed): `projC` / `missing — not selectable`; neither the survivor nor any projC row shows a mark box, and `a` and Space left them unmarked. Enter on the survivor row: `cannot be marked: it is a survivor, not a viewer`. Enter on the t31 row: `cannot be marked: its repository is missing; only registered repositories and this one can be acted on`.
- Verdict: pass

### Item 13
- Item text: Open `F` in the full monitor: same dialog and actions; `F` appears in minimonitor `H` help
- Approach: TUI interaction
- Action run: `ait monitor` in `sA`, `F`; minimonitor `H`, PageDown ×4
- Output (trimmed): the same dialog, with the same rows and counts (`2 closed · 1 survivor`, projC not selectable) and the same keys line; the `o` action worked (item 11). The minimonitor help lists `F  Frozen viewers — Lists every frozen agent by project…`.
- Verdict: pass

### Item 14
- Item text: Read the frozenagent, minimonitor, monitor and freeze-and-restore workflow pages: q / close / open / exited / Ctrl+C descriptions match the observed behavior
- Approach: file inspection against the observations above
- Action run: read `tuis/frozenagent/{reference,how-to}.md` (Closing a viewer, keys table, Close a viewer and open it again), `tuis/minimonitor/{reference,how-to}.md`, `tuis/monitor/{reference,how-to}.md` (Frozen viewers dialog, How to Close and Reopen Frozen Viewers), and `workflows/freeze-and-restore-agents.md` (A viewer's lifecycle)
- Output (trimmed): each documented claim matched what was observed. `q` and Ctrl+Q in the record's own viewer close it without asking, together with its minimonitor, and keep the record. In list mode and in a record opened from the list, `q` quits. Ctrl+C copies, and with nothing selected it shows the quit hint. An exited viewer is restarted in place by F's `o` or by maintenance within about 10 minutes. Close keeps the record and its capture. The confirmation text and the per-project report match. Open placement (this project → this session, another project → its own session) matches.
- Verdict: pass

### Extra checks (suggested by the t2462_2 note, advisory)
- Ctrl+Q in a record's own stand-in (`fc2eba28`, reopened as `%16`): the viewer, its minimonitor `%17` and its window closed; record frozen, `pane_id` empty. Matches `q`.
- Ctrl+C with nothing selected: `Do you want to quit? Press ctrl+q to quit the app`; pressing it again did not close or exit the viewer.
- `q` in a record opened from list mode (Enter on `t11`): the app exited rc 0. The record was untouched (still `gone`/frozen).
- Not run: rebinding Quit in the shortcut editor. It needs a user keymap edit and a viewer relaunch, and is covered by `QuitClosesStandinTests` (`quit_key`).

## Cleanup
- The private tmux server `ait_verify_av2462_6PWaJz` was killed through `ait_tmux kill-server`, and its socket and companion lock files were removed (only this run's).
- The scratch dir (store, captures, registry, scratch projects) was removed.
- Nothing in the real store, the real registry or the live `-L ait` server was modified; item 1 only read the real store.

## Final Implementation Notes
- **Actual work done:** all 14 checklist items were verified autonomously and all passed (14/14, none deferred). Item 1 used the real store (read-only). Items 2-14 used a private tmux server with a scratch store and registry, real viewers, real minimonitors and a real `ait monitor`. Items 3 and 6 used a real 10+ minute wait. An exited-viewer canary showed that maintenance passes ran at 14:06:22Z and 14:12:10Z, after both closes.
- **Deviations from plan:** frozen records were seeded through the store CLI, not produced by freezing live agents. A restore survivor (item 12) was fabricated as a live pane in an `aitask-restore-<id>-<nonce>` window carrying `@aitask_restore_attempt`, the shape `is_restore_survivor` classifies.
- **Issues encountered:** the monitor's footer at 200 columns is cut off before the `Frozen` hint, so the footer entry was not seen. `F` itself works, and the minimonitor hint `F:frozen` and the `H` help entry are both shown. The F outcome toast in the full monitor had expired before it was captured; the minimonitor's per-project report was captured (item 10).
- **Upstream defects identified:** None
- **Notes for sibling tasks:** None (last child). The t2462_2 note's extra checks were run (Ctrl+Q closes like `q`; Ctrl+C with no selection only hints; `q` in a record opened from list mode quits), except the Quit rebind, which unit tests cover.
