---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [task_metadata]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-14 10:34
updated_at: 2026-12-15 00:13
completed_at: 2026-12-15 00:13
---

## Goal

Widen the task `priority` field from three levels to five:

`low`, `medium-low`, `medium`, `medium-high`, `high`

`effort` and the two risk fields (`risk_code_health`, `risk_goal_achievement`)
stay at `low` / `medium` / `high`.

## Why

The nominal priority of a task — above all of an auto-spawned follow-up — is
often wrong, and three levels leave no room to express the difference between
"an edge case worth doing some day" and "this one actually matters for work in
flight". Too many tasks end up `high` or `medium` with nothing to tell them
apart.

Decisions taken with the user (2026-12-14):

- **Five levels, keep `medium`.** The existing value names stay valid, so no
  task file needs migrating. A rename to `mid-*` was considered and rejected
  for that reason. A single extra top tier (`xhigh`) was the first idea; five
  graded levels replaced it.
- **Calibration at creation is deliberately NOT in scope.** Priority is going to
  be re-assessed later against the work in flight (see the sitrep follow-up
  priority assessment parent task), so improving the value creation seams write
  is not worth the effort. The expectation is that a finer scale improves
  calibration by itself.
- **Only priority changes.** Effort and risk levels keep three values.

## What is known about the code

- Priority, effort and both risk fields share ONE level enum today:
  `TASK_LEVELS` / `is_valid_task_level` / `task_levels_lines*` in
  `.aitask-scripts/lib/task_utils.sh` and its Python mirror
  `.aitask-scripts/lib/task_levels.py`. Priority needs its own enum (bash +
  Python mirror); the shared one keeps serving effort and risk.
- Files that mention priority together with `medium` (starting inventory, not a
  verified complete list — the plan must derive its own from a grep):
  `aitask_create.sh`, `aitask_update.sh`, `aitask_ls.sh`, `aitask_archive.sh`,
  `aitask_pr_import.sh`, `aitask_issue_import.sh`, `aitask_relay_payload.sh`,
  `aitask_create_manual_verification.sh`, `aitask_verification_followup.sh`,
  `board/board_widgets.py`, `board/board_detail_screen.py`,
  `lib/roadmap_policy.py`, `monitor/monitor_shared.py`,
  `chatlink/relay_payload.py`, `chatlink/relay.py`,
  `sitrep_tui/sitrep_tui_model.py`.
- `monitor/concern_dimensions.py` and `monitor/concern_parser.py` use
  high/medium/low for shadow *concern* priority — a different field. Decide
  explicitly whether it stays at three (default: yes, out of scope).

## Points the plan must settle

- **Ordering.** Every consumer that sorts or compares priorities (`ait ls`
  sorting, board ordering and colours, roadmap policy scoring, stats) must place
  the two new values between their neighbours. A consumer that maps unknown
  values to a default would silently mis-rank them — find each one.
- **Pickers and display.** fzf pickers, the board detail picker, colour/badge
  rendering and any fixed-width column that assumed at most six characters.
- **Other producers.** Skill and procedure text that states "high, medium, or
  low" for priority (task-creation-batch, explore, pr-import, the chat relay
  payload), `seed/` templates, the website docs, and `CLAUDE.md`'s task file
  format block. Skill text changes land in the Claude Code version first, with
  goldens regenerated; follow-up tasks for the other code agents as usual.
- **Mobile companion / applink.** Check whether the wire protocol or the sibling
  mobile project validates priority against the three values; if it does, send
  it a note or create a cross-repo task rather than editing across repos.

## Acceptance

- A task can be created and updated with each of the five values, in batch and
  interactive mode; an invalid value is still refused.
- Effort and risk fields still refuse `medium-low` / `medium-high`.
- Listing and roadmap order the five values correctly (tests cover the two new
  values on each ordering consumer). The board keeps its manual card order
  (`boardidx`); it colours and edits all five values, with the selected value
  visible at narrow widths (decided with the user, 2026-12-14).
- Existing tasks are untouched and still valid.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-14T14:03:30Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-14T22:05:37Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-14T22:13:12Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:19d74db8bd603057

> **✅ gate:risk_evaluated** run=2026-12-14T22:13:12Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2523/risk_evaluated_2026-12-14T22:13:12Z-risk_evaluated-a1.log`
