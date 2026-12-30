---
priority: medium
effort: medium
depends: [2211_3]
issue_type: bug
status: Ready
labels: [verification, bug]
anchor: 2175
followup_kind: verification_failure
created_at: 2026-12-30 11:09
updated_at: 2026-12-30 11:09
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

### Next steps

Reproduce the failure locally (see the commits and files above, and the origin archived plan for implementation context), identify the offending change, and fix. This task was auto-generated from a manual-verification failure in t2211_7 item #9.
