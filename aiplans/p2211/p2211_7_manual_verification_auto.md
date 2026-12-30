---
Task: t2211_7_manual_verification_sitrep_two_pane_window_with_sitrep_tui.md
Parent Task: aitasks/t2211_sitrep_two_pane_window_with_sitrep_tui.md
Archived Sibling Plans: aiplans/archived/p2211/p2211_*_*.md
Base branch: main
Output branch: main
---

# t2211_7 — Autonomous verification of the sitrep window

Result: 13 pass, 1 fail (item 9, filed as t2692).

## Test bed

- A standalone clone of the repository at dc01626af with its own bare `origin`,
  a task-data worktree and a copy of the real `.aitask-sitrep` store (578 items).
- A private tmux server (`ait_verify_…`), a scratch `HOME` and one attached
  terminal of 220x60.
- Items 1 to 9 ran with the stand-in agent of `website/screenshots`. Items 10 to
  13 ran with a real Claude Code agent (claudecode/opus5_6) started by the `A` key.

## Execution Log

### Item 1
- Approach: TUI. Action: `./ait sitrep tui`, keys `d`, `s`, End.
- Output: headings Now (144), Next (161), Waiting (15), Recently done (257),
  Dismissed (1); the footer flips Show done / Hide done; 13 directions with text.
- Verdict: pass

### Item 2
- Approach: TUI. Action: opened one item with every source type, c307 (review
  case) and c158 (watch); followed each link; compared git status and store
  hashes before and after.
- Output: every pointer kind opened, nothing was written.
- Observation: a task or plan pointer into a bundled archive reads "Not followed:
  … is not a file in the repository". 223 of the store's 826 task/plan pointers
  (179 items) are in that state.
- Verdict: pass

### Item 3
- Approach: TUI and the writer CLI. Output: 9 entries, newest first; entry to
  item and item to entry links work; three updates appeared after 0.8, 1.7 and
  1.7 s with the selection kept.
- Verdict: pass

### Item 4
- Action: `./ait sitrep` twice. Output: `SITREP_SPAWNED`, then `SITREP_FOCUSED`;
  agent 179x35 at 0,0, TUI under it, minimonitor 40 columns at full height.
- Verdict: pass

### Item 5
- Action: ended the agent, then `./ait sitrep`. Output: only the agent's pane went
  away; `SITREP_RESPAWNED_AGENT`; the same geometry as before.
- Verdict: pass

### Item 6
- Action: killed the TUI pane, `./ait sitrep`, `./ait monitor`. Output:
  `SITREP_ADDED_TUI`; CODE AGENTS (1) lists only agent-sitrep; the minimonitor too.
- Verdict: pass

### Item 7
- Action: `r`; `x` then Escape; `x` with a reason. Output: result panel shown;
  the cancelled dismissal left the item unchanged; the confirmed one moved it to
  Dismissed with its reason.
- Verdict: pass

### Item 8
- Action: ended the agent, `A`, Restart. Output: "press A: agent not running",
  then a new agent beside the TUI.
- Verdict: pass

### Item 9
- Action: `p`, `P`, `b` with no board running, `b` again with that board running,
  and `./ait board --focus <id>` run directly.
- Output: `/aitask-pick 1343_6` started in window agent-pick-1343_6; the push
  command was shown and no ref moved; the running board scrolled to the card.
  On 4 of 4 cold starts the card had focus but was below the visible rows.
- Verdict: fail → t2692

### Item 10
- Action: `t` on c263. Output: `>t c263` submitted, one confirmation, only c263
  closed among the triage and question items.
- Verdict: pass

### Item 11
- Action: `n` while a folder-trust dialog was open, while the agent's own question
  was open, and with a half-typed draft. Output: `refused:not_ready:dialog`,
  `refused:not_ready:dialog`, `refused:not_ready:draft`; pane contents unchanged.
- Not covered live: a tool-permission dialog, because the agent ran in auto mode.
- Verdict: pass

### Item 12
- Action: entered copy-mode as soon as the text appeared in the composer, 3 runs.
- Output: 2 runs hit the window: `typed_not_submitted:in_mode`, the composer held
  `>n`, the tmux buffer was unchanged. In the third, copy-mode came after the
  Enter, so the request was submitted.
- Verdict: pass

### Item 13
- Output: the greeting used only read commands and left the store unchanged; the
  menu has no `>s`, `>r` or `>x`; `>q c263 …` was answered and logged.
- Verdict: pass

### Item 14
- Action: `check_links.py --build`, read the four pages. Output: SWEEP PASSED; the
  TUIs index links to the page; the text matches the window seen above.
- Verdict: pass

## Cleanup

- The private tmux server, its client and the scratch directory.
- The transcript directory of the real test agent.
- Left in place: the trust entry for the scratch folder in `~/.claude.json`.

## Final Implementation Notes

- **Actual work done:** all 14 checklist items were checked in the test bed above;
  no source file was changed.
- **Issues encountered:** the cold start of `ait board --focus` leaves the focused
  card off screen in a long column (t2692).
- **Not a defect of this feature, but worth knowing:** the sitrep TUI does not open
  task or plan files that archival has moved into a bundle.
- **Notes for later checks:** build the test bed as a clone, not a worktree
  (`ait sitrep root` maps a worktree to the real store). Poll the pane for the
  request text to hit the copy-mode window.
