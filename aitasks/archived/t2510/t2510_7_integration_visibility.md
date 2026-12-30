---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2510_6]
issue_type: feature
status: Done
labels: [task-workflow, ui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
implemented_with: claudecode/opus5_6
created_at: 2026-12-13 17:53
updated_at: 2026-12-30 18:45
completed_at: 2026-12-30 18:45
archival_id: arc_787905f33125c5f7
---

## Context

With an integration branch, an archived child is not on `main` yet, and a
parent with no pending children is not finished. The listing, the board and the
monitor must say so, or archived children read as landed.

Part of t2510 (parent integration branch for child tasks). Parent task:
`aitasks/t2510_parent_integration_branch_for_child_tasks.md`.

## Shared design (read first)

The approved design for the whole feature is in the parent plan,
`aiplans/p2510_parent_integration_branch_for_child_tasks.md` (sections **Decisions**, **Design / Shape**, **Rollout**,
**Review concerns addressed**). It is the source of truth; this task implements
one slice of it. The rules every slice must respect:

- **Fields** (parent tasks only): `integration_branch`, `integration_base`,
  `integration_target` (branch names), and the workflow-written records
  `integration_intent` and `integration_landed` (`<full sha> @ YYYY-MM-DD HH:MM`).
  Children never carry them; they look the parent up.
- **One resolver**: `./.aitask-scripts/aitask_integration.sh resolve <task_id>`
  prints `NONE` or
  `INTEGRATION:<branch>|<base>|<target>|parent=<id>|worktree=<path>|cut=<yes|no>`.
  Scripts and skills never re-derive the mode.
- **Rollout gate**: until t2510_9 lands, `resolve` answers `NONE` unless
  `AIT_INTEGRATION_PREVIEW=1`, and the setters refuse. Every child lands on
  `main` on its own, so nothing here may change behaviour for a real project
  while the gate is closed. Add a test that, without the variable, a declared
  parent behaves exactly like an undeclared one.
- **Legacy mode** (task data on the code branch): integration branches are
  refused and `resolve` answers `NONE`.
- **Tasks without the declaration behave exactly as today.**

## Key files to modify

- `.aitask-scripts/aitask_ls.sh` — `parse_yaml_frontmatter` (505), `process_task_file` (747), verbose segments 862-905 (pattern: `plan_info` 901-903).
- `.aitask-scripts/board/board_widgets.py` — `TaskCard.compose()` (348), `status_parts` (427-446), `_plan_approved_marker` (547) as the pattern; `board_detail_screen.py` (rows near 1849; `ChildrenField` 447).
- `.aitask-scripts/monitor/monitor_core.py` — `TaskInfo` (6739; built at 7330 and 7481); `monitor_shared.py` `TaskDetailDialog` (2540, fields 2585-2588).

## Reference files for patterns

- `aidocs/framework/tui_conventions.md` (board package import contract), `aidocs/framework/testing_conventions.md` (`App.run_test` and `@work`).
- `tests/test_ls_display_and_filters.sh`, `tests/test_board_plan_approved_marker.py`.

## Implementation plan

1. One derivation, shared: a small function (Python, plus the shell equivalent in `aitask_ls.sh`) returning the integration state of a task from frontmatter only — `declared, not cut` / `not landed` / `landed <sha>` for a parent, and "on integration branch of t<N>, not on <target>" for a child of an unlanded parent. It respects the preview gate and legacy mode the same way the resolver does; do not shell out to the resolver per row.
2. `aitask_ls.sh -v`: a trailing `, Integration: <branch> (not landed)` segment; a parent with no pending children and no landing reads "awaiting final merge" instead of plain Ready.
3. Board: card badge + two detail rows; archived children of an unlanded parent carry the marker wherever archived tasks are shown.
4. Monitor / minimonitor: `TaskInfo` carries the state; `TaskDetailDialog` shows one line. If the new helper is imported by a tmux-facing module, update the tests' patch lists.
5. Check label width budgets on the card — the marker must fit one row at the narrowest supported width.

## Verification

- Extend `tests/test_ls_display_and_filters.sh`; new `tests/test_board_integration_marker.py` and a monitor `TaskInfo` test; all with the gate closed (nothing shown) and open.
- `bash tests/run_all_python_tests.sh --test-dir tests` — last line only; `shellcheck .aitask-scripts/aitask_ls.sh`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510** id=2026-12-13T16:09:03Z.874f57e65fe1ff0abc1c273e from=t2510 at=2026-12-13T16:09:03Z base=27f2f9e526020bd24d1b0211c34f746bd0e8f268 base_branch=main dirty=yes host=omg16
>
> | Design change requested by the user on 2026-12-13, after the t2510 plan and this
> | task's description/plan were written (advisory context for planning this task —
> | re-verify against the parent plan before acting on it).
> | 
> | The two workflow-written records `integration_intent` and `integration_landed`
> | are to be CONSOLIDATED INTO ONE frontmatter field. The parent plan
> | (aiplans/p2510_parent_integration_branch_for_child_tasks.md) and this task's
> | "Shared design" block still describe two fields and say "five fields"; treat
> | that as superseded: four fields in total (integration_branch, integration_base,
> | integration_target, plus the one record).
> | 
> | The user did not specify the field's name or encoding. One shape that keeps the
> | semantics of the plan's Final merge steps 3-4 and the Reconcile rule is a single
> | record carrying a state, e.g. `integration_landing: <intent|landed> <full sha> @
> | YYYY-MM-DD HH:MM` — "intent" written before the fast-forward, rewritten in place
> | to "landed" after it; reconcile promotes intent to landed when the target
> | contains the commit, or clears the field when it does not. That shape is a
> | suggestion from the planning session, not a decision: t2510_1 owns the field
> | and should settle name and encoding with the user.
> | 
> | For this task specifically: the 'not landed' / 'landed <sha>' markers derive from the single record's state; an intent-state record is still 'not landed'.

> **✉ note:t2510_6** id=2026-12-29T16:13:54Z.620abc1b59dfff41a9a32fa6 from=t2510_6 from_verified=yes at=2026-12-29T16:13:54Z base=ca91035f688cb8e630d5c268197eb4e9601782a5 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_6 (follow-up routing); on local `main` as ca91035f6.
> | 
> | - The frontmatter classifier you need for "one derivation, shared" already exists as a Python module: `.aitask-scripts/lib/integration_state.py`. `classify(text, filename)` answers NONE / DECLARED / LANDING:<intent|landed> / INCONSISTENT / UNREADABLE; `unmentioned(text)` is the cheap pre-check for listings; `task_data_is_legacy(path)` applies the legacy rule per file. The shell glue in `lib/integration_fields.sh` runs the same module.
> | - `gate_ledger.py` now holds the dependents of an integration parent until its record says `landed`: decision `BLOCKED` with pending `integration_landing`. `ait ls`, board and minimonitor get that through the existing resolver, so a dependent already shows as blocked; you may want to display that pending name in words.
> | - Listings read only the record, on purpose (no Git per row; tests/test_integration_start_check.sh counts the calls). A dependent can therefore be shown as ready in a checkout whose target branch does not have the commit yet; the claim refuses it then.

> **👁 note:read** id=2026-12-29T17:24:23Z.6c45db046622219dda9718ec by=t2510_7 at=2026-12-29T17:24:23Z mode=explicit ids=2026-12-13T16:09:03Z.874f57e65fe1ff0abc1c273e,2026-12-29T16:13:54Z.620abc1b59dfff41a9a32fa6

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T12:28:45Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T13:14:23Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-30T16:44:44Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-30T16:45:50Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:9c7ef720d8ef2c61

> **✅ gate:risk_evaluated** run=2026-12-30T16:45:50Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_7/risk_evaluated_2026-12-30T16:45:50Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-30T16:46:21Z status=pass attempt=1 type=human
>
> Note: archival:arc_787905f33125c5f7
