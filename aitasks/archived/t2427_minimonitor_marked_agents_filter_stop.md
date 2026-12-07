---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: feature
status: Done
labels: [minimonitor, agent_marks]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-04 11:00
updated_at: 2026-12-07 18:00
completed_at: 2026-12-07 18:00
---

## Goal

Add a stop to minimonitor's list filter (`Shift+Left` / `Shift+Right`) that
shows **only starred agents**, meaning agents with a priority mark (`★`,
`agent_marks.KIND_PRIORITY`).

## Current state

- The cycle is the single tuple `_STATUS_FILTERS` in
  `.aitask-scripts/monitor/minimonitor_app.py` (~line 1198):
  `("all", "active", "PLAN", "IMPLEMENT", "POSTIMPL", "inactive")`, together with
  `_PHASE_FILTERS` and `_OTHER_PANE_FILTERS`. `_step_status_filter` walks it and
  wraps in both directions.
- The filter is applied in `_build_list_entries` (~line 3745). Agent panes are
  sorted by `inactive = s.parked or s.frozen`, then by phase. OTHER panes are
  kept only for stops in `_OTHER_PANE_FILTERS`.
- Mark lookup: `AgentMarksMixin._mark_kind(snap)` / `_is_marked(snap)` in
  `.aitask-scripts/monitor/monitor_shared.py` (~line 919). The lookup is total and
  fail-closed (no resolvable project root ⇒ `KIND_NONE`). A mark is priority OR
  parked, never both, but a priority-marked agent can still be **frozen**.
- The filter is shared across every minimonitor on the tmux server through
  `@aitask_minimonitor_filter` (t2418). `_validate_shared_filter` accepts only
  values in `_STATUS_FILTERS`, so the new stop is accepted automatically. An
  OLDER minimonitor that reads `marked` falls back to `all`, which fails safe and
  never hides agents.

## Proposed design

- New stop `marked`, placed **last**:
  `all, active, PLAN, IMPLEMENT, POSTIMPL, inactive, marked`. `Shift+Left` from
  `all` then reaches it in one press.
- `marked` shows every agent pane whose `_mark_kind(snap) == KIND_PRIORITY`,
  frozen or not. A frozen starred agent is still shown and renders its own frozen
  state. Parked agents are excluded by construction. The OTHER section is hidden,
  so `marked` is not in `_OTHER_PANE_FILTERS`. As with every stop, the followed
  agent's pinned card is never filtered.
- The phase (`_live_task_phase`) should still be resolved for live starred
  agents so their cards render the phase as they do under `all`.
- Banner: `filter: marked  ⇧←→`, using the existing `_filter_banner_text` path
  with no special case.
- Toggling a star (`Space`) while `marked` is active must change the card set on
  the next build, so the in-place planner falls back to a full rebuild. Verify
  that unmarking a listed agent removes it and that marking one adds it. The mark
  refresh (`_refresh_marks`) runs before `_build_list_entries` in the tick.
  Confirm the same holds when a mark change arrives from another
  monitor/minimonitor (store refresh).
- Decide in planning whether the stop is named `marked` or `starred`. The UI
  vocabulary elsewhere says "prioritized mark"; keep the docs consistent with
  whatever is chosen.

## Touchpoints

- `.aitask-scripts/monitor/minimonitor_app.py`: `_STATUS_FILTERS`, the
  comment block above it, and the filter branch in `_build_list_entries`.
- `.aitask-scripts/monitor/minimonitor_keys.py` (~line 362): the
  `filter_prev`/`filter_next` HelpEntry text, which lists every stop.
- `website/content/docs/tuis/minimonitor/reference.md`: the "List filter" table.
- `website/content/docs/tuis/minimonitor/how-to.md`: "How to Filter the List by
  Phase or State", including the section title/wording if it no longer only
  covers phase or state, and the marks how-to that mentions the filter.
  Run `python3 check_links.py --build` in `website/` if a heading or anchor
  changes.
- Tests that pin the cycle: `tests/test_minimonitor_filter_and_jump.py`
  (~lines 200-211: forward/back order; ~line 280: the stops that hide OTHER),
  and `tests/test_minimonitor_shared_filter.py` (~line 218: loops every stop).
  Add listing cases for `marked`: starred live, starred frozen, parked (hidden),
  unmarked (hidden), OTHER (hidden), and an unresolvable root (hidden, fail-closed).

## Coordination

- When this task was explored, another session had **uncommitted** edits in
  `minimonitor_app.py`, `minimonitor_keys.py`, `monitor_shared.py` and the
  minimonitor docs (t2426, the shadow-approval work; `reference.md` was still
  untracked). Start from their landed state, and re-check `git status` before
  editing.
- t2421, t2422 and t2423 refactor the shared-filter adoption/state code in the
  same file. They do not add stops and are not merged here. Check whether any
  of them has landed and rebase on it.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2432** id=2026-12-07T08:34:25Z.4d521ec6c60b017dd47bf4e7 from=t2432 from_verified=yes at=2026-12-07T08:34:25Z base=3a607a43922bc37cf5b808c264c21e9ec7431ee9 base_branch=main dirty=yes host=omg16
>
> | t2432 (share the minimonitor key-hint mode across instances) is editing files this task also touches, by agreed handoff while t2427's session is paused: .aitask-scripts/monitor/minimonitor_app.py, tests/test_minimonitor_shared_filter.py, website/content/docs/tuis/minimonitor/reference.md and how-to.md. Start from t2432's landed commit when you resume.
> | 
> | What changes for you: the filter-sharing state moves into a helper, monitor/shared_server_option.py (SharedServerOption), held by the app as `app._filter_share`. The test attributes `app._shared_filter_seen` / `_filter_publishing` / `_filter_read_inflight` become `app._filter_share.seen` / `.publishing` / `.read_inflight`. The names you cite are unchanged: `_STATUS_FILTERS`, `_validate_shared_filter`, `_build_list_entries`, `_adopt_shared_filter`. Line numbers in your task body will have shifted.

> **✉ note:t2432** id=2026-12-07T10:22:22Z.b5ec79f1ec7a0be02e7e03f1 from=t2432 from_verified=yes at=2026-12-07T10:22:22Z base=622ec2c2d26998ae2b8a2800b4c411ec8c7a1881 base_branch=main dirty=yes host=omg16
>
> | Advisory (from t2432): t2432 has landed in 622ec2c2d ("enhancement: Share the minimonitor key-hint mode across instances"), so the minimonitor files t2427 was paused for are committed and clean of t2432's work. Resume from that commit.
> | 
> | What moved, as of 622ec2c2d:
> | - The filter's share state (seen value, generation, publisher/reader workers, change/shared sequence numbers) now lives in `SharedServerOption` (.aitask-scripts/monitor/shared_server_option.py), held as `app._filter_share`.
> | - Tests that read `app._shared_filter_seen` / `app._filter_publishing` / `app._filter_read_inflight` now read `app._filter_share.seen` / `.publishing` / `.read_inflight` (tests/test_minimonitor_shared_filter.py already updated).
> | - A filter read lands in `_on_shared_filter_read(value)`; `_adopt_shared_filter`, `_STATUS_FILTERS`, `_build_list_entries` and the first-read gate / q wait are unchanged in behaviour. Line numbers in minimonitor_app.py shifted.
> | - minimonitor reference.md / how-to.md "Key hints" sections changed; the "List filter" sections did not.

> **👁 note:read** id=2026-12-07T12:51:56Z.815a452e34ec35ba21303b40 by=t2427 at=2026-12-07T12:51:56Z mode=explicit ids=2026-12-07T08:34:25Z.4d521ec6c60b017dd47bf4e7

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T12:52:16Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T15:55:35Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T16:00:49Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:2a16c9df2e629251

> **✅ gate:risk_evaluated** run=2026-12-07T16:00:49Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2427/risk_evaluated_2026-12-07T16:00:49Z-risk_evaluated-a1.log`
