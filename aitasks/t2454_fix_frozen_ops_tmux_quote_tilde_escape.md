---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor, tmux]
gates: [risk_evaluated]
anchor: 2034
followup_kind: upstream_defect
created_at: 2026-12-08 10:04
updated_at: 2026-12-08 10:04
---

## Origin

Spawned from t2449 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_frozen_ops.py:491-503` — `tmux_quote` escapes `\`, `"` and `$` but not `~`. tmux expands a word-initial `~` even inside double quotes, so an `if-shell` branch it quotes (the `respawn-pane` command, the `rename-window` name) has a leading `~` replaced with the server's home.

## Diagnostic context

t2449 guarded the shadow phase stamp with `if-shell -F`, whose branch is a command string that the tmux server parses again. A byte-exact probe on tmux 3.8 (isolated `-L` socket) round-tripped a value containing `' " $ \ ; # #{pane_id} ~ , } |` plus multibyte text through `show-options -pqv`. It showed that a leading `~` inside a double-quoted tmux word is expanded to the server's `$HOME`. t2449 therefore fixed the gateway's copy, `tmux_exec.tmux_quote`, which now escapes `\`, `"`, `$` and `~` (see `tests/test_tmux_exec.py` and `tests/test_shadow_phase_stamp_guard_live.py`). `monitor_core._quote_arg` now delegates to it.

`agent_frozen_ops.tmux_quote` is an older, separate copy (t1773). It was left unchanged because another session had uncommitted edits to `agent_frozen_ops.py` at the time.

## Suggested fix

Delete the local `tmux_quote` in `agent_frozen_ops.py` and import it from `lib/tmux_exec.py`, keeping the name so its call sites do not change. Add a test with a value starting with `~` (for example a window name `~foo` through the `rename-window` branch) that fails on the old copy. Re-run the frozen-ops tests that use `tmux_quote`.
