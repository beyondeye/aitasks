---
priority: high
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [minimonitor, monitor, sitrep]
file_references: [.aitask-scripts/monitor/sitrep_close.py:505-560, .aitask-scripts/monitor/status_client.py:101-114, .aitask-scripts/monitor/minimonitor_keys.py:140-160]
premise_baseline: 7a8cc524f28000f308337d95f94e3e8e1c6332e7 @ 2026-12-02 14:18
created_at: 2026-12-02 14:18
updated_at: 2026-12-02 14:18
---

## Problem

Two problems with the harvest key `h`, found 2026-12-02 while trying to harvest
the frozen agent `agent-pick-2179_2` from a minimonitor in another window
(`agent-raw-3`).

### 1. `h` fails with `internal:AttributeError` under the status server

The dialog read `Harvest agent: agent-raw-3` / `HARVEST FAILED:
internal:AttributeError — the agent is kept`.

`SitrepCloseMixin` (`.aitask-scripts/monitor/sitrep_close.py`) calls the
private `self._monitor._tmux_async` in `_read_run_identity` (identity read,
before any harvest) and in `_harvest_for_close` (live-pane capture). When the
app is subscribed to the shared status server, `self._monitor` is a
`MonitorClient` in SERVER mode, whose `__getattr__`
(`.aitask-scripts/monitor/status_client.py`) forwards only `GATEWAY_NAMES`. That
set holds the public `tmux_run_async` (same arguments, same `(rc, stdout)`
result) but not `_tmux_async`:

```
MonitorClient: '_tmux_async' is producer state, not served by the subscription
```

The identity read comes first, so `h` should fail for live and frozen agents
alike in that mode. This is confirmed in the minimonitor. `ait monitor` shares
the mixin, so it is expected to fail too (not tried). The CLI harvest
(`aitask_sitrep_harvest.sh record <id> --force`) works.

The tests miss it because their fake monitors define `_tmux_async` themselves:
`tests/test_monitor_sitrep_harvest_close.py:335`,
`tests/test_sitrep_window.py:1572`, `tests/test_monitor_harvest_close_live.sh:386`.

The reason `internal:AttributeError` is also opaque on its own: it names only
the exception class.

### 2. Nothing says the minimonitor's `h` acts only on the followed agent

In a minimonitor, `h` harvests (and then offers to close) the agent the
minimonitor follows (`_current_agent_snapshot` → `_find_own_agent_snapshot`),
never the highlighted list row. The user had another agent's row in view,
pressed `h`, and could not tell from the footer, the toast or the dialog that
`h` had targeted a different agent:

- The footer reads `h:harvest`. "(followed)" was cut to fit the footer's row
  budget (see the history notes in `.aitask-scripts/monitor/minimonitor_keys.py`),
  unlike `I:info (followed)` and `space:mark ★ (followed)`.
- The dialog header reads `Harvest agent: <window>` with no "followed".
- Only the `?` help entry says "Harvest the followed agent".

The same applies to `f` (freeze) and `k` (kill), which also act on the followed
agent.

## Proposed

1. **Fix the call sites.** Switch both `_tmux_async` calls in `sitrep_close.py`
   to `tmux_run_async`, and update the three test fakes. Add a regression test
   that fails on the old code, for example one of:
   - `action_harvest_close` driven through a real `MonitorClient` in SERVER
     mode;
   - a static check that every `self._monitor.<name>` used by `sitrep_close.py`
     is in `GATEWAY_NAMES`.

   Grep the other monitor mixins for private `self._monitor._…` uses that are
   not in `GATEWAY_NAMES`.
2. **Clearer internal-failure reason.** Keep the short reason in the toast. The
   dialog should also show the exception message, so a failure like the one
   above can be diagnosed without a reproduction.
3. **Name the target.** In the minimonitor:
   - The dialog header says `Harvest followed agent: <window>`.
   - When the highlighted card is a different agent, the dialog adds one line
     naming both: "`h` acts on the agent this minimonitor follows
     (<followed>), not the highlighted <other>. To harvest <other>, switch to
     its window (`s`) and press `h` there."
   - Decide at planning whether to proceed with a note (recommended, since
     harvesting is non-destructive and closing is confirmed in the dialog) or
     refuse before harvesting.
   - Change the footer label only if the row budget in `minimonitor_keys.py`
     allows it, and pay for any new row as earlier tasks did.
   - Consider the same note for `f` and `k`.
4. Update the minimonitor docs wherever they describe `h`.

## Verification

- With the minimonitor subscribed to the status server, `h` on a live agent and
  on a frozen agent's own window both reach the result dialog with no
  `AttributeError`.
- With another agent's row highlighted, the dialog names the followed agent and
  the note above.
