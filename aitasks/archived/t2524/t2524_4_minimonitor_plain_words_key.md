---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2524_1]
issue_type: feature
status: Done
labels: [minimonitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2524
implemented_with: claudecode/opus5_6
created_at: 2026-12-17 09:52
updated_at: 2026-12-23 08:43
completed_at: 2026-12-23 08:43
archival_id: arc_aaccfc23f321f861
---

## Context

Parent t2524 saves a plain-words description per task (store built by t2524_1:
`.aitask-scripts/lib/plain_words_store.py`, API
`read_entry(root, task_id) -> Entry(state, reasons, text, generated_at, producer, plan_source)`,
never raises; `root` is always explicit). This child adds a minimonitor key
that opens the followed agent's task description. Read
`aidocs/framework/tui_conventions.md` (key rules, modal rules, 40-column
pane) and `aidocs/framework/plain_words_store.md` first. Full contract: parent
plan `aiplans/p2524_cached_plain_words_task_description.md`.

## Behaviour

- Key `w` ("words"): free in both `ait monitor` and `ait minimonitor`
  (checked at planning time; re-check before binding).
- `action_show_plain_words` follows `action_open_scratchpad`
  (`.aitask-scripts/monitor/minimonitor_app.py`):
  `_find_own_agent_snapshot()` → `self._task_cache.get_task_id_for_pane(snap.pane)`
  (validate the id as `action_pick_task_by_number` does) →
  `self._root_for_snap(snap)` (never `self._project_root`; bare ids collide
  across projects) → `read_entry` in a worker (`run_worker(...,
  exit_on_error=False)`).
- Entry present: a `GuardedModalScreen` sized for 40 columns (down to ~24),
  modelled on `HarvestResultDialog` (`monitor/sitrep_close.py`): header with
  state + mark + refresh route ("open a shadow (`e`) and type `>tr`"), body
  `Static(Content(text))`, Esc/q close, help line. Never Rich markup.
- No entry / no task id / no followed agent: `notify(..., markup=False)`, e.g.
  "no saved description — open a shadow (`e`) and type `>t`".

## Key files to modify

- `.aitask-scripts/monitor/minimonitor_app.py` — BINDINGS entry + action.
- `.aitask-scripts/monitor/minimonitor_keys.py` — a `HintSeg` on band line 7
  (`c:concerns p:pick w:words`) within the 10-row (width 40) / 29-row
  (width 15) budgets and the 38-cell line limit; a `HelpEntry` in `KEY_HELP`
  in band order with its `# Source:` docs comment.
- `website/content/docs/tuis/minimonitor/reference.md` (keyboard table, Acts on
  = "Followed agent") and `how-to.md` (a "How to read the task in plain words"
  section modelled on "How to Open a Scratchpad").

## Verification

- `tests/test_minimonitor_key_hints_modes.py` (every binding in the band once,
  one help entry, line widths), `tests/test_minimonitor_top_chrome_render.py`,
  `tests/test_minimonitor_row_budget.py`, `tests/test_shortcut_scopes.py`,
  `bash tests/test_shortcuts_registry_coverage.sh`.
- New tests: the action with a fixture store under an explicit root shows the
  modal with the text and the stale mark; a bracket renders literally; no
  entry → notify; root comes from `_root_for_snap`.
- `cd website && python3 check_links.py --build`.
- At this child's checkpoint, offer a manual-verification sibling covering the
  live surfaces end to end (one `>t`, then board, trails and minimonitor show
  the text; editing the task body marks it out of date on all three; a draft
  appearing and being observed marks it out of date on all three; archiving
  removes the store entry).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2524_1** id=2026-12-21T10:23:16Z.2d7e96162b7554453549f728 from=t2524_1 from_verified=yes at=2026-12-21T10:23:16Z base=78d1c6e6d3a82a22df6291e83ac4b6b33fc247b8 base_branch=main dirty=yes host=omg16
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
> | So the plain-words wording that the minimonitor's stale mark use needs an entry for each of these codes. For `read_error`, refreshing will not help until the file can be read again.
> | 
> | The exact list is `UNKNOWN_REASONS` / `STALE_REASONS` in `.aitask-scripts/lib/plain_words_store.py`, and the staleness table in `aidocs/framework/plain_words_store.md`. This is advisory context, written against 78d1c6e6d.

> **✉ note:t2524_2** id=2026-12-21T17:33:27Z.25853a4ac6db21d55c77e7c3 from=t2524_2 from_verified=yes at=2026-12-21T17:33:27Z base=5b2d1d4268afe3a2c96e2d7fa47c42e89f5998c8 base_branch=main dirty=yes host=omg16
>
> | t2524_2 (commit 5b2d1d426) added the shared user-facing wording to `.aitask-scripts/lib/plain_words_store.py`: `describe_state(state, reasons)` (one sentence: state, then why), `describe_reason(reason)`, `describe_source(kind, capture)` (what the description was written from) and `STATE_LABELS` (fresh/stale/unknown/absent → "up to date"/"out of date"/"cannot be checked"/"none saved"). Advisory: consider using these for the stale mark and the source line instead of new wording, so the board, trails, minimonitor and the shadow say the same thing. `read_entry()` is unchanged. Refresh hint text: the shadow's `>tr` now exists (open a shadow on the agent, `e`, then `>tr`).

> **👁 note:read** id=2026-12-22T14:26:48Z.31a199900dfc7481bebecf07 by=t2524_4 at=2026-12-22T14:26:48Z mode=explicit ids=2026-12-21T10:23:16Z.2d7e96162b7554453549f728,2026-12-21T17:33:27Z.25853a4ac6db21d55c77e7c3

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-22T17:04:48Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-22T17:53:22Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T22:04:47Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T06:43:25Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b02e99806e5fefba

> **✅ gate:risk_evaluated** run=2026-12-23T06:43:25Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2524_4/risk_evaluated_2026-12-23T06:43:25Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T06:44:21Z status=pass attempt=1 type=human
>
> Note: archival:arc_aaccfc23f321f861
