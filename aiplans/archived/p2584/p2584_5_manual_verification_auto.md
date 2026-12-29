---
Task: t2584_5_manual_verification_sitrep_guided_frozen_agent_workflow.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_1_frozen_processing_status_core.md, aiplans/archived/p2584/p2584_2_sitrep_tui_frozen_tab_and_agent_details.md, aiplans/archived/p2584/p2584_3_frozen_drop_surfaces_processing_line.md, aiplans/archived/p2584/p2584_4_frozen_agent_workflow_user_docs.md
Base branch: main
Output branch: main
---

# t2584_5 — Manual verification, autonomous run

## Setup

- Code under test: a clean export of `436a3b973` (v0.46.0), because the shared
  checkout held another session's uncommitted edits in `sitrep_tui/`.
- A sample project from `website/screenshots`, on a private tmux server, with a
  scratch `HOME`, session registry, frozen directory and sitrep store. The real
  registry and store were not used.
- Real: the freeze and drop engine, the harvest, the store writer, the sitrep TUI,
  the request delivery, the monitor, the minimonitor and `ait frozenagent`.
- **Not real: the agents.** The frozen agents printed prepared transcripts. The
  sitrep agent was a script with a Claude-shaped composer that ran the real
  `ait sitrep focus` and writer commands. Running a nested real Claude was refused
  by the permission check. Items 3 and 4 are deferred for that reason.
- During setup, six panes started the real `claude` binary by mistake, because
  tmux gives a new window its creating client's `PATH`. All six stopped at the
  first-run setup screen (scratch `HOME`, no login) and were closed. Every later
  launch was checked to be the stand-in.

## Execution Log

### Item 1
- Item text: the Frozen tab lists an agent with no item Frozen line; `f` finds it by id, window and task
- Approach: TUI interaction
- Action run: froze five agents, opened `ait sitrep`, froze a sixth; `f` with `a5ed8af7`, `agent-pick-7`, `t7`, `7`, `agent-pick-15`, `t15`, `nosuch`
- Output (trimmed): one match each; `nosuch` gives "No frozen agent has the window, task or id". A freeze starts its own harvest, so the receipt of one agent was removed to see `Drop: harvest first`.
- Verdict: pass

### Item 2
- Item text: details show each status on its own line, Drop and Processing side by side
- Approach: TUI interaction
- Action run: Enter on a linked and on an unlinked agent; windows of 200x50, 160x45, 140x40 and 120x40
- Output (trimmed): `Drop  eligible — … (this does not mean the agent is processed)` directly above `Processing  not finished — needs review`
- Verdict: pass, with the finding under "Findings" below

### Item 3
- Item text: `v` sends `>a`; Esc mid-review; partial review and Resume within about 5 s
- Approach: TUI interaction, scripted sitrep agent
- Action run: `v`, then Escape in the agent pane after the first chunk
- Output (trimmed): `>a 2f420e75` arrived; `Review part-way — 120 of 393 lines read`; `Next: Resume the review` 0.4 s after Esc, same agent
- Verdict: defer (the TUI side works; no real Claude review was run)

### Item 4
- Item text: `v` again completes the review; Next = Triage or Decide
- Approach: TUI interaction, scripted sitrep agent
- Action run: `v`
- Output (trimmed): the review went on from `L121:0`; `Review done`; `Next: Triage c3`, and after the triage `Next: Decide c5`
- Verdict: defer (same reason as item 3)

### Item 5
- Item text: an item answered with `t` shows as decided after the rescan, without `n` or `>n`
- Approach: TUI interaction, scripted sitrep agent
- Action run: `t` on the agent's details
- Output (trimmed): the agent received `>t c3` and nothing else; `Triage answered`, `Next: Decide c5` after 6.4 s
- Verdict: pass

### Item 6
- Item text: Decide opens the item; How names the effective keys; Cancel writes nothing; both ways return to the same agent
- Approach: TUI interaction
- Action run: Enter, `x`, Cancel, Escape; Enter, `x`, a reason, Enter. Then a second TUI with `dismiss_item: X` and `request_ask: B`
- Output (trimmed): `todo.md` had the same sha256 before and after Cancel; `c5` dismissed with `user: keep the home page`; after the remap How named `B` and `X`, and `X` opened the dialog
- Verdict: pass

### Item 7
- Item text: Finished: yes with Next = drop_ready; the selected agent never changed
- Approach: TUI interaction
- Action run: read the details and the tab row after item 6
- Output (trimmed): `Processing finished`, `Next: Ready to drop`, record `2f420e75` throughout
- Verdict: pass

### Item 8
- Item text: `ait frozenagent` `k` confirm
- Approach: TUI interaction with timed captures
- Action run: `k`, then Enter
- Output (trimmed): `Processing: checking…` at 0.05 s, the two lines at 0.14 s; Enter kept the record, so Cancel had the focus; "safe to" never appeared
- Verdict: pass

### Item 9
- Item text: monitor `k` confirm
- Approach: TUI interaction with timed captures
- Action run: `k`, then Enter
- Output (trimmed): checking at 0.05 s; processing line and `Badge: drop ok, triage` at 0.21 s; Enter kept the record
- Verdict: pass

### Item 10
- Item text: minimonitor `k` confirm at 40 columns
- Approach: TUI interaction
- Action run: `aitask_frozen.sh companions`, then `k` and Enter in the 40x50 companion
- Output (trimmed): the line wraps between words, both buttons are visible, Enter kept the record
- Verdict: pass

### Item 11
- Item text: monitor `h` opens its harvest dialog with the processing line
- Approach: TUI interaction with timed captures
- Action run: `h` on two agents in the monitor and on one in the minimonitor; again with `AITASKS_MONITOR_SERVER=0`
- Output (trimmed): `Error: MonitorClient: '_tmux_async' is producer state, not served by the subscription`, three times out of three. With the server off, the dialog opened after 0.4 s with the right lines.
- Verdict: fail → t2673

### Item 12
- Item text: `F` detail on a taskless agent
- Approach: TUI interaction
- Action run: `F`, Enter on `agent-raw-1`, then Enter, `q` and Escape, each from a fresh detail
- Output (trimmed): `Task none` … `Processing: not finished — needs review`; every key returned to the list
- Verdict: pass

### Item 13
- Item text: a missing capture reads Drop eligible, never Finished: yes
- Approach: TUI interaction on scratch records
- Action run: moved `capture.txt` away for an unreviewed agent and for one that already read `Finished: yes`
- Output (trimmed): both read `Drop: eligible · Finished: ?` with the reason; `k` refused and gave the reason
- Verdict: pass

### Extra checks (from the t2584_2 note)
- `k` on an unfinished agent: "Not finished — still needs review, triage c1", nothing dropped.
- `k` on a finished agent whose viewer was open: the viewer pane closed, the record and capture were deleted, the items stayed. Enter alone cancelled.
- Drop dialog on a small pane: the deletion warning is visible at 14 and 12 rows. At 10 rows only the title and the buttons are.

## Findings

- **t2673:** `h` is broken in the monitor and the minimonitor in their default server mode.
- **t2686: the Processing line can be scrolled out of view.** With three groups
  of links and a 20-row TUI pane (the default split of a 50-row window), the last
  visible line of the agent's details is `Drop  eligible …`, and `Processing  not
  finished …` needs one more row. Seen on two agents; it fits from 22 rows. The
  links list takes up to 50% of the screen (`_SPLIT_CSS`, `.sp-links`).

## Cleanup

- Killed the private tmux server `ait_verify_00184105`; its scratch project went with it.
- Removed the run's scratch directory.
- The user-level session registry, project index and Claude config hold no trace of
  the scratch project.

## Final Implementation Notes

- **Actual work done:** 13 checklist items run autonomously: 10 pass, 1 fail,
  2 deferred. No code was changed.
- **Deviations from plan:** none planned in advance; the autonomous strategy
  documents the run at the end. The sitrep agent and the frozen agents were
  scripted, so items 3 and 4 were deferred by the user and go to a carry-over task.
- **Issues encountered:** six panes started the real `claude` binary by mistake
  (see Setup). They were closed at the first-run screen.
- **Key decisions:** the failed item is attributed to t2584_3, which it verifies.
  The failing call itself is older (`52b8b65dc`, t2175_5); t2673 says so.
- **Upstream defects identified:** t2673 (harvest key in server mode) and t2686
  (Processing line out of view), both already filed.
- **Notes for the carry-over:** run items 3 and 4 with a real Claude sitrep agent.
  The TUI side is known to work; what is open is whether the agent records its
  progress when interrupted and confirms the items it writes.
