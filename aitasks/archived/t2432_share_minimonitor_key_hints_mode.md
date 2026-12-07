---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [minimonitor, tmux, ui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2418
implemented_with: claudecode/opus5_5
created_at: 2026-12-06 10:32
updated_at: 2026-12-07 12:22
completed_at: 2026-12-07 12:22
---

## Goal

Share the minimonitor key-hint band mode, collapsed or full (toggled with `x`), across every
minimonitor on the tmux server. It should work the way t2418 shares the status/phase filter: pressing
`x` in one pane collapses or expands the band in all running minimonitors, and a minimonitor opened
later starts in the shared mode.

## Current state

- `action_toggle_key_hints` (`.aitask-scripts/monitor/minimonitor_app.py`, ~line 2065) flips
  `_key_hints_collapsed` for this instance only. It re-syncs the band (`_sync_key_hints_text`),
  schedules `_refresh_short_mode`, and persists the mode through
  `userconfig_persist.set_minimonitor_key_hints_collapsed` (`.aitask-scripts/lib/userconfig_persist.py`,
  key `minimonitor_key_hints: collapsed|full` in `aitasks/metadata/userconfig.yaml`). A failed save
  only warns.
- At startup the app reads that value (`key_hints_collapsed=userconfig_persist.get_minimonitor_key_hints_collapsed()`,
  ~line 7438). New instances therefore inherit the mode, but **running instances never follow a toggle
  made in another pane**.
- The filter has already been shared since t2418, through the server-scoped user option
  `MINIMONITOR_FILTER_OPTION = "@aitask_minimonitor_filter"` (~line 1210). Every refresh kicks one
  read worker off the input path (`_kick_shared_filter_read` / `_read_shared_filter`). One publisher
  worker writes in press order (`_kick_filter_publish` / `_publish_filter_loop`). Gen/seq counters
  drop stale reads, failed publishes are reconciled through `_on_filter_publish_failed`, a 5 s
  first-read gate (`FILTER_SYNC_DEADLINE`) applies, and `q` waits for an unshared write
  (`FILTER_QUIT_GRACE`). Values are validated fail-safe (`_validate_shared_filter`).

## Design decisions (settled during exploration)

1. **No copy of the filter state machine.** Generalise the share mechanics into one small "shared
   server option" helper: read worker, publisher worker, gen/seq staleness, publish-failure
   reconciliation, and validation. The filter and the key-hint mode then both use it. The filter's
   refactor must keep every t2418 guarantee and keep `tests/test_minimonitor_shared_filter.py` and
   `tests/test_minimonitor_shared_filter_live.py` green unchanged, apart from mechanical renames.
   Filter-specific behaviour stays filter-specific: the first-read gate with queued steps, the `q`
   quit wait, and adoption as navigation.
2. **New option** `@aitask_minimonitor_key_hints`, server-scoped (`set-option -s`), values
   `collapsed|full`. Every read goes through a validator, and an unknown, empty or unset value counts
   as "not set". Ideally the per-refresh read fetches both options in one tmux call, for example
   `show-options -s` filtered to the two names, rather than adding a second round trip each tick.
3. **Publish the absolute value**, never a "flip". `x` computes the new mode locally and publishes it.
4. **Precedence between the two stores.** The server option is the live value when it is set.
   userconfig.yaml (per-repo) stays the startup and cross-restart default when the server option is
   unset. `x` writes both: the server option so the change is live, userconfig so it is remembered.
   Adopting a peer's value does **not** write userconfig. This keeps a pane from repo B from rewriting
   repo A's saved default, and avoids N panes all writing the same file. State this precedence in the
   code comment and in the docs.
5. **Lighter guarantees than the filter.** The band only changes layout and can never hide agents,
   so there is no first-read gate and no `q` quit wait. If a publish fails, warn once, keep the local
   mode, and let the next read reconcile.
6. **Adoption** sets `_key_hints_collapsed`, calls `_sync_key_hints_text()`, and schedules
   `_refresh_short_mode` (via `_schedule_short_mode_refresh`). No list refresh and no toast.

## Related tasks / ordering

- **t2427** (Implementing; adds a starred-agents filter stop), **t2421** (re-render from held
  snapshots on filter adoption) and **t2423** (keep a surviving selection on adoption) all edit the
  same filter-sharing code this task refactors. Gate the plan on their state. Rebase onto whichever
  has landed, and send a note (`./ait note`) to any still pending whose line references the helper
  extraction breaks.
- **t2213** (userconfig write lock): `x` keeps writing userconfig, and this task does not change that
  write path's concurrency. Adoption is read-only for userconfig.

## Verification

- Unit tests next to the shared-filter tests:
  - a peer's `collapsed`/`full` is adopted: band text and `collapsed` class change, and a short-mode
    refresh is scheduled;
  - `x` publishes the absolute value and writes userconfig;
  - adoption does not write userconfig;
  - a garbage or unset option leaves the local mode alone;
  - a stale read (gen moved) is dropped;
  - a failed publish warns and reconciles at the next read;
  - with the server option unset, startup uses the userconfig value.
- The existing shared-filter suites and `tests/test_minimonitor_key_hints_modes.py` /
  `tests/test_minimonitor_top_chrome_render.py` pass.
- A live two-minimonitor check (extend `tests/test_minimonitor_shared_filter_live.py` or a sibling):
  `x` in one pane collapses the other within one refresh.

## Docs

- `website/content/docs/tuis/minimonitor/how-to.md` ("How to Collapse the Key Hints or Open the Full
  Key Help") and `reference.md` ("Key hints"): the mode is shared live across minimonitors on the
  tmux server. userconfig.yaml is the default a minimonitor starts with when the server holds no
  value, and the server's value is lost when that server exits.
- `aidocs/framework/monitor_status_protocol.md` and `aidocs/framework/tmux_gateway.md` mention
  `@aitask_minimonitor_filter`. Add the new option wherever that one is listed.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T08:32:04Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T10:22:43Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:569baab6672e5b57

> **✅ gate:risk_evaluated** run=2026-12-07T10:22:43Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2432/risk_evaluated_2026-12-07T10:22:43Z-risk_evaluated-a1.log`
