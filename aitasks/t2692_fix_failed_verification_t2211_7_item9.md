---
priority: medium-low
priority_changed_at: 1798630082025-1fb673b8
priority_reasons: [user_facing]
priority_explanation: "Opening the board on a task leaves its card out of view in a long column, and a refresh probably does too. Nothing is lost and Enter still opens the task. The board is used now and then."
priority_verified_at: 2026-12-30 13:28
effort: medium
depends: [t2211_3]
issue_type: bug
status: Ready
labels: [verification, bug]
anchor: 2175
followup_kind: verification_failure
created_at: 2026-12-30 11:09
updated_at: 2026-12-30 13:28
---

## Failed verification item from t2211_3

> [t2211_3] On a task item: pick launches /aitask-pick <id> in a new agent window; open-in-board opens or focuses the board on that card; on a push item the push command is shown, not run

### Source

- **Manual-verification task:** `aitasks/t2211/t2211_7_manual_verification_sitrep_two_pane_window_with_sitrep_tui.md` (item #9)
- **Origin feature task:** t2211_3
- **Origin archived plan:** `aiplans/archived/p2211/p2211_3_sitrep_tui_actions_respawn_launches_board_focus.md`

### Commits that introduced the failing behavior

- 706bf2f6d feature: Sitrep TUI actions, agent respawn, launches and ait board --focus (t2211_3)

### Files touched by those commits

- aidocs/framework/sitrep.md
- aidocs/framework/tmux_gateway.md
- aidocs/framework/tui_conventions.md
- .aitask-scripts/aitask_sitrep_todo.sh
- .aitask-scripts/board/aitask_board.py
- .aitask-scripts/board/board_focus_request.py
- .aitask-scripts/lib/agent_launch_utils.py
- .aitask-scripts/monitor/sitrep_close.py
- .aitask-scripts/sitrep_tui/sitrep_tui_actions.py
- .aitask-scripts/sitrep_tui/sitrep_tui_app.py
- .aitask-scripts/sitrep_tui/sitrep_tui_model.py
- tests/lib/board_fixture.py
- tests/test_board_focus_mailbox_live.py
- tests/test_board_focus.py
- tests/test_board_focus_writer.py
- tests/test_sitrep_todo.sh
- tests/test_sitrep_tui_actions.py
- tests/test_sitrep_tui_app.py

### What failed, and what did not

Only the cold start of the board fails. Pick, the push command and a request to
an already running board work.

Seen in a clone of this repository (626 cards in Unsorted / Inbox, terminal
220x59), 4 of 4 cold starts:

- `b` on the item of t2689 with no board running opened a `board` window with
  `./ait board --focus 2689`. The card had focus (Enter opened t2689), but the
  column stopped at t2673-t2679, so t2689 was below the visible rows. It was
  still there after 24 s.
- `./ait board --focus 2689` run directly did the same.
- `./ait board --focus 2660` run directly focused t2660, but showed
  t2627-t2641.
- A second `b` with that board running scrolled to t2689 correctly.

Expected: after a cold start the focused card is on screen, as it is after a
request to a running board.

Where to look (not verified): `BoardFocusMailboxMixin.focus_task_by_id` checks
that the card is focused, not that it is visible, and `_refocus_card` in
`aitask_board.py` scrolls again only when the card has no size yet. The cards
above may still change height after that first scroll.

### Next steps

Reproduce the failure locally (see the commits and files above, and the origin archived plan for implementation context), identify the offending change, and fix. This task was auto-generated from a manual-verification failure in t2211_7 item #9.
