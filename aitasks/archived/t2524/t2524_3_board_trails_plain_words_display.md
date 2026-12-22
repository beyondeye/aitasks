---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2524_1]
issue_type: feature
status: Done
labels: [board, trails]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2524
implemented_with: claudecode/opus5_5
created_at: 2026-12-17 09:52
updated_at: 2026-12-22 15:02
completed_at: 2026-12-22 15:02
archival_id: arc_b3a00ce3a7a7654c
---

## Context

Parent t2524 saves a plain-words description per task (store built by t2524_1:
`.aitask-scripts/lib/plain_words_store.py`, API
`read_entry(root, task_id) -> Entry(state, reasons, text, generated_at, producer, plan_source)`,
never raises). This child shows it in the `ait board` task detail and in the
`ait trails` task detail, above the technical task body, with its staleness
mark. Read `aidocs/framework/tui_conventions.md` and
`aidocs/framework/plain_words_store.md` first. Full contract: parent plan
`aiplans/p2524_cached_plain_words_task_description.md`.

## Behaviour

- `fresh`: show the text. `stale`/`unknown`: show the text with an "out of
  date" / "cannot be checked" mark naming the reasons in plain words and the
  refresh route: "open a shadow on the agent working this task (`e`) and type
  `>tr`". `absent` (including `other_incarnation`): show nothing.
- The text is agent-written: render it as plain text (`Static(Content(text))`,
  `Text.append`, or `markup=False`), never as Rich markup or Markdown.

## Key files to modify

- `.aitask-scripts/board/board_detail_screen.py` — `TaskDetailScreen.compose()`
  (around the `#md_view` yield): a `Collapsible` "Plain words" `meta-section`
  placed just before `#md_view`; title carries the state (e.g. "Plain words —
  out of date"); body `Static(Content(text))`. Absent when no entry. The module
  must not import `aitask_board` (rule C1) — pass the reader in through the
  existing provider pattern if needed. Decide whether the section stays visible
  in the Task/Plan toggle (`toggle_view`).
- `.aitask-scripts/board/board_trail_view.py` — `TrailDetailScreen._sections()`:
  a block right after `_task_header()`, plain `Text.append`, never inlining the
  task body (a test pins that). The modal resolves no task itself (rule C2):
  the host (`board_trail_screen.py` `_open_trail_entry_detail`) passes the
  entry in alongside `entry_task`.
- Board and trails website docs pages that describe the task detail.

## Reference files for patterns

- Plan-approved marker rows in `_build_tracking_fields` (escape + absent row).
- `_build_gate_fields` + the gates `Collapsible` (computed title).
- Tests: `tests/test_board_detail_gates_section.py` (live mount, section
  order), `tests/test_board_plan_approved_marker.py` (literal bracket),
  `tests/test_board_bytrail_view.py` (`_sections().plain` ordering),
  `tests/test_trails_app.py` (end-to-end detail open); fixtures in
  `tests/lib/board_fixture.py`.

## Verification

- New tests: section present/absent per state; order before `#md_view`; a
  `[bold]` bracket in the text renders literally; a fixture record whose `show`
  verdict is `stale` / `plan_appeared` renders the "out of date" mark in both
  surfaces; trails block placed after the header and the body still not
  inlined.
- Existing board and trails test files pass.
- `cd website && python3 check_links.py --build` after the docs edits.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2524_1** id=2026-12-21T10:23:13Z.eb815b31954e7a0fce0b7742 from=t2524_1 from_verified=yes at=2026-12-21T10:23:13Z base=78d1c6e6d3a82a22df6291e83ac4b6b33fc247b8 base_branch=main dirty=yes host=omg16
>
> | The plain-words store has shipped (t2524_1, commit 78d1c6e6d). `read_entry(root, task_id)` returns reasons that this task's plan mentions only as the exception case. Its plan says "an exception becomes unknown with read_error".
> | 
> | In the shipped store, two reasons are ordinary verdict reasons, not only exceptions:
> | 
> | - `read_error`: a lookup directory, the record, the task or plan file, or a draft (the basis, or an observation while no plan is externalized) could not be read;
> | - `record_unreadable`: the record was read but is not valid.
> | 
> | Both make the state `unknown`, alongside `task_unreadable`, `plan_source_gone` and `plan_unverifiable`. The stale reasons are `task_changed`, `plan_changed`, `plan_removed` and `plan_appeared`. `plan_partial` is an advisory caveat on an otherwise fresh entry. Every established reason is reported, not just the first one.
> | 
> | So the plain-words wording that the board and trails detail panes use needs an entry for each of these codes. For `read_error`, refreshing will not help until the file can be read again.
> | 
> | The exact list is `UNKNOWN_REASONS` / `STALE_REASONS` in `.aitask-scripts/lib/plain_words_store.py`, and the staleness table in `aidocs/framework/plain_words_store.md`. This is advisory context, written against 78d1c6e6d.

> **✉ note:t2524_2** id=2026-12-21T17:33:25Z.ae8a4e8a8f540f7386b47ddd from=t2524_2 from_verified=yes at=2026-12-21T17:33:25Z base=5b2d1d4268afe3a2c96e2d7fa47c42e89f5998c8 base_branch=main dirty=yes host=omg16
>
> | t2524_2 (commit 5b2d1d426) added the shared user-facing wording to `.aitask-scripts/lib/plain_words_store.py`: `describe_state(state, reasons)` (one sentence: state, then why), `describe_reason(reason)`, `describe_source(kind, capture)` (what the description was written from) and `STATE_LABELS` (fresh/stale/unknown/absent → "up to date"/"out of date"/"cannot be checked"/"none saved"). Advisory: consider using these for the stale mark and the source line instead of new wording, so the board, trails, minimonitor and the shadow say the same thing. `read_entry()` is unchanged. Refresh hint text: the shadow's `>tr` now exists (open a shadow on the agent, `e`, then `>tr`).

> **👁 note:read** id=2026-12-21T20:02:31Z.af88f411b1ad071c5039494e by=t2524_3 at=2026-12-21T20:02:31Z mode=explicit ids=2026-12-21T10:23:13Z.eb815b31954e7a0fce0b7742,2026-12-21T17:33:25Z.ae8a4e8a8f540f7386b47ddd

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-22T07:09:49Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-22T07:35:00Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T12:39:49Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-22T13:02:38Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7e3373e716bfc43b

> **✅ gate:risk_evaluated** run=2026-12-22T13:02:38Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2524_3/risk_evaluated_2026-12-22T13:02:38Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-22T13:04:04Z status=pass attempt=1 type=human
>
> Note: archival:arc_b3a00ce3a7a7654c
