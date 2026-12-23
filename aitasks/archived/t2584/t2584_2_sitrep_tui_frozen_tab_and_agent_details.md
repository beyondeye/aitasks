---
priority: medium-high
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: [t2584_1, 2583]
issue_type: feature
status: Done
labels: [sitrep, frozen_agents, ui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2584
implemented_with: claudecode/opus5_6
created_at: 2026-12-21 22:52
updated_at: 2026-12-23 19:13
completed_at: 2026-12-23 19:13
archival_id: arc_996659584883e35d
---

## Context

Part of t2584. This child adds the sitrep TUI's **Frozen** tab and the
per-agent `FrozenAgentScreen`: a guided workflow for one frozen agent (gaps
G1–G4). It consumes `lib/frozen_processing.py` from t2584_1. The full design,
including the decision loop and the guarded action wiring, is in the committed
parent plan `aiplans/p2584_sitrep_guided_frozen_agent_workflow.md`
("Architecture", "The decision loop", "t2584_2"). Read it first, and read
t2584_1's archived plan for the API that actually landed.

This view is also the first example of t2590's guided interaction model: one
visible next action, a direct way to start it, the same agent kept selected,
and a reassessment after each result. Build it so that t2590 can reuse it.

**Depends on t2583** (sitrep header layout, `compose()` / CSS) having landed.
Rebase onto it.

## Key files to modify

- `.aitask-scripts/sitrep_tui/sitrep_tui_model.py`:
  - `FROZEN_KIND`, plus a new `ListTab("frozen", "Frozen", …)` after
    Directions; the count comes from a cheap registry read on the agent-poll
    tick, and the `!` flag from the last scan;
  - `NEXT_STEPS["decide"]` How text: keep the optional `{k_ask}` and add
    "when it is decided, press {k_dismiss} and give the decision as the
    reason" (effective keys).
- NEW `.aitask-scripts/sitrep_tui/sitrep_tui_frozen.py` (model, no Textual).
  It builds two-line rows: agent / task / frozen time / `Drop: eligible |
  harvest first | ?` / `Finished: yes | no | ?`, then `Needs: …`, then
  `Next: <label> (<key>)`.
- `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`:
  - the Frozen tab reuses `#st-list` the way Directions does (`frz:<id>`
    rows); the situation pane and `d` are hidden;
  - `f` = Find agent (an Input dialog; `frozen_processing.matches`), `F` =
    clear;
  - Enter → `FrozenAgentScreen(record_id)` (scope `sitrep_tui.frozen`,
    registered in `lib/shortcut_scopes.py`): each status on its own line,
    then Drop eligibility and Processing side by side, then row 0 `▶ Next:`
    (Enter runs it), then the linked, outstanding, candidate and tracked items
    (Enter → the existing item details, pushed on top);
  - public entry points `show_frozen_agent(record_id=None,
    open_details=False)` and the constructor's `initial_tab=`.
- `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`:
  - a scan worker (`sitrep-frozen-status`, one at a time plus a dirty rerun).
    It runs only while the tab or the screen is shown, every 5 s, and on
    resume, after a request result and after `r`. Results apply only from a
    scan started after the activation. Selection is kept by record id;
  - **one guarded callback per action**, shared by Enter on the Next row and
    the direct key:
    - `r`: extend `action_harvest_refresh`'s guard (around line 1146) to admit
      `FrozenAgentScreen` only;
    - `t`: the explicit target cid; re-resolve it against the store (gone /
      rev moved / `_item_action_ok` → a toast plus a rescan, nothing sent);
      the existing `_send_request` with a `precheck` / `enter_check` (a fresh
      `load_snapshot` rev/kind check plus a fresh `frozen_processing.status`:
      still frozen at the shown instance, c<N> still confirmed current),
      modelled on `_frozen_review_precheck`;
    - `v`: `>a <id>` with the instance check;
    - `_start_request`'s guard (around line 1402) admits `FrozenAgentScreen`
      for exactly `request_triage` and `request_frozen_review`;
    - no generic dispatcher; never resolve the target from the underlying
      list;
  - after a successful `x` dismissal, `_close_details_of` must reveal the
    agent screen (never pop past it);
  - a `submitted` request toasts "sent — re-checking"; only rescanned evidence
    changes a status.
- `.aitask-scripts/sitrep_tui/sitrep_tui_requests.py` and the app's
  saved-shortcut settling (`FROZEN_REQUESTS`, `DETAIL_ONLY_ACTIONS`,
  `_settle_detail_scope`): `request_frozen_review` also acts on the Frozen
  tab and in the new scope.
- `aidocs/framework/sitrep.md` "The sitrep TUI" (Views, Actions, the
  requests table's `v` row, scopes, the decision loop).

## Pre-phase (risk mitigation, do first)

[frozen_scope_shortcut_tests] Before changing `DETAIL_ONLY_ACTIONS` /
`_settle_detail_scope`:

- pin today's `v` settlement in `SavedShortcutTests`
  (`tests/test_sitrep_tui_frozen_review.py`): the app, shared and details
  scopes, the occupied fallback, and `open_item: v` / `close: v`;
- then add cases for the Frozen tab and the `sitrep_tui.frozen` scope: `v`
  is moved or unbound with a notice naming `>a`, and never silently shadowed.

## Reference files

- `sitrep_tui_directions.py` and the Directions tab in `sitrep_tui_app.py`
  (tab-as-view pattern, `DirectionDetailScreen`);
- `_frozen_worker` / `_on_frozen_scanned` / `request_frozen_sources` in
  `sitrep_tui_actions.py` (scan-only-while-shown plus the freshness threshold);
- `_start_frozen_review` / `_frozen_review_precheck` / `_after_frozen_refusal`
  (guarded request pattern);
- `_dismiss_flow` / `DismissDialog` (the decision recording path);
- the tests `tests/test_sitrep_tui_frozen_source.py` and
  `tests/test_sitrep_tui_frozen_review.py` (harness, fakes,
  `FROZEN_RESCAN_INTERVAL` patch).

## Verification

- NEW `tests/test_sitrep_tui_frozen_tab.py`:
  - rows for unharvested, unlinked, in-flight, missing-capture and finished
    agents;
  - Find by id, window and task, including ambiguous;
  - pressed keys and Enter on the Next row for `v` / `t` / `r` / decide
    through fake delivery;
  - stale targets (rev moved, item gone, re-frozen, no longer linked) and
    unavailable ones (agent not running, request in flight) refuse visibly
    with nothing sent;
  - selection kept; no scan while hidden; a late result dropped;
  - the decide How text under remapped `dismiss_item` / `request_ask`.
- **E2E** `FrozenWorkflowE2E`. It uses a real store, a scratch sessions file,
  real focus side files, and a fake delivery whose `>a` runs the real focus
  verbs:
  - an unlinked agent is listed;
  - `v` → partial read, then an interruption → Resume review on the same
    record;
  - `v` → completes, writing one open attributed question → Decide c<N>;
  - Enter → `x` → Cancel → nothing written; Escape → back on the agent;
  - `x` → reason → confirm → the details close onto the same agent → Finished:
    yes, Next = drop_ready;
  - `n` / `>n` is never sent, and the selection never changes.
- `bash tests/run_all_python_tests.sh --test-dir tests` (verdict on the last
  line).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-23T13:43:03Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-23T14:58:03Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T16:51:52Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T17:13:45Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7630f5a13b977d6f

> **✅ gate:risk_evaluated** run=2026-12-23T17:13:45Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2584_2/risk_evaluated_2026-12-23T17:13:45Z-risk_evaluated-a1.log`
