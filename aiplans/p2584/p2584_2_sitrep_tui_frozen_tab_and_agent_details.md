---
Task: t2584_2_sitrep_tui_frozen_tab_and_agent_details.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Sibling Tasks: aitasks/t2584/t2584_1_frozen_processing_status_core.md, aitasks/t2584/t2584_3_frozen_drop_surfaces_processing_line.md, aitasks/t2584/t2584_4_frozen_agent_workflow_user_docs.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_*_*.md
Base branch: main
Output branch: main
---

# t2584_2 — Sitrep TUI: Frozen tab + agent details + decision loop

The spec is the parent plan, `aiplans/p2584_sitrep_guided_frozen_agent_workflow.md`
("The decision loop", "Every Next-row action…", "t2584_2"). Read t2584_1's
archived plan for the `frozen_processing` API as it landed.

## Files to change

- `.aitask-scripts/sitrep_tui/sitrep_tui_model.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_frozen.py` (new)
- `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_requests.py`
- `.aitask-scripts/lib/shortcut_scopes.py`
- `aidocs/framework/sitrep.md`
- `tests/test_sitrep_tui_frozen_tab.py` (new)
- `tests/test_sitrep_tui_frozen_review.py`

## Step 0 — Gate

t2583 (header layout) must have landed: `./ait ls` shows it archived, and
`git status --short` on `sitrep_tui_app.py` and the widgets shows no foreign
edits. Re-read `compose()` / CSS after it lands.

### Pre-phase (risk mitigations)

1. [frozen_scope_shortcut_tests] In `SavedShortcutTests`
   (`tests/test_sitrep_tui_frozen_review.py`), first pin today's `v`
   settlement: the app, shared and details scopes, the occupied fallback, and
   the `open_item: v` / `close: v` cases. They must pass unmodified. Then add
   the failing Frozen tab and `sitrep_tui.frozen` cases: a saved
   `sitrep_tui.frozen` shortcut on `v` moves review, or unbinds it with a
   notice naming `>a`, and never shadows it silently.

## Steps

1. **Model**:
   - `sitrep_tui_model.py`: `FROZEN_KIND`, plus `ListTab("frozen", "Frozen",
     "Frz", <free mark>, None, kind=FROZEN_KIND)` after Directions;
     `tab_counts` gets the frozen count from the app (a registry count on the
     agent tick);
   - `NEXT_STEPS["decide"]` How text: add the `{k_dismiss}` sentence.
2. **`sitrep_tui_frozen.py`**: row ids `frz:<id>`; two-line rows from
   `frozen_processing.row_text` with keys resolved via `key_for`; an empty
   state; the Find filter.
3. **App**:
   - the Frozen tab path in `_rebuild` (like `_rebuild_directions`);
   - `check_action` / `_MAIN_ACTIONS` for `f` / `F` / `v` / `t` / `r` on the
     tab, with labels "Find agent" / "Clear find";
   - `FrozenAgentScreen(record_id)` with `_SPLIT_CSS`, scope
     `sitrep_tui.frozen`, `wants_frozen_status`, `set_status(status)`, the
     links list (Next row, linked, outstanding, candidates, tracked);
   - `show_frozen_agent()` and `initial_tab=`.
4. **Actions**:
   - the scan worker and timer (5 s, `FROZEN_STATUS_INTERVAL`), only while
     shown; the freshness threshold; selection kept;
   - the guarded callbacks per action (`r` narrow guard; `t` explicit target
     with `_item_action_ok` plus prechecks; `v` with the instance check;
     `decide` → push the item details);
   - `_start_request` admits `FrozenAgentScreen` for `request_triage` and
     `request_frozen_review` only;
   - `_close_details_of` reveals the agent screen;
   - the "sent — re-checking" toast, then a rescan.
5. **Requests / settling**: `FROZEN_REQUESTS`, `DETAIL_ONLY_ACTIONS` and
   `_settle_detail_scope` extended to the new scope (pre-phase tests green).
6. **Docs**: in `aidocs/framework/sitrep.md` "The sitrep TUI", update Views,
   Actions, the requests table, scopes and the decision loop.

## Verification

- `tests/test_sitrep_tui_frozen_tab.py`: the component cases in the parent
  plan under t2584_2, with real pressed keys and stale/unavailable refusals;
  plus the `FrozenWorkflowE2E` scenario (an unlinked agent → start →
  interrupt → resume → decide (Cancel, then confirm) → Finished, with no `>n`
  and the selection stable).
- `bash tests/run_all_python_tests.sh --test-dir tests` (last-line verdict).

## Risk

### Code-health risk: medium
- `v` saved-shortcut settling in the new scopes · severity: low (residual — addressed by inline pre-phase frozen_scope_shortcut_tests) · → mitigation: inline pre-phase frozen_scope_shortcut_tests
- Overlap with t2583 in compose/CSS · severity: medium · → mitigation: none (Step 0 gate)

### Goal-achievement risk: low
- Guided actions silently doing nothing on the new screen · severity: low (residual — narrow guard extensions + real-binding tests) · → mitigation: none (designed in)

### Planned mitigations
- timing: pre-phase | name: frozen_scope_shortcut_tests | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Code-health — `v` saved-shortcut settling in new scopes | desc: pin today's `v` settlement, then add Frozen tab / sitrep_tui.frozen scope cases

## Step 9

Commit `feature: Add sitrep TUI Frozen tab and guided agent details (t2584_2)`,
then archive via the shared workflow's Step 9.
