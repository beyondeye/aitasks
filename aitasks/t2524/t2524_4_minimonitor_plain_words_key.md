---
priority: medium
effort: medium
depends: [2524_1]
issue_type: feature
status: Ready
labels: [minimonitor]
gates: [risk_evaluated]
anchor: 2524
created_at: 2026-12-17 09:52
updated_at: 2026-12-17 09:52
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
