---
Task: t2584_3_frozen_drop_surfaces_processing_line.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Sibling Tasks: aitasks/t2584/t2584_1_frozen_processing_status_core.md, aitasks/t2584/t2584_2_sitrep_tui_frozen_tab_and_agent_details.md, aitasks/t2584/t2584_4_frozen_agent_workflow_user_docs.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_*_*.md
Base branch: main
Output branch: main
---

# t2584_3 — Drop surfaces and one eligibility wording

The spec is the parent plan, `aiplans/p2584_sitrep_guided_frozen_agent_workflow.md`
("t2584_3" and "Post-phase"). Read t2584_1's archived plan for the API that
landed.

## Files to change

- `.aitask-scripts/frozenagent/frozenagent_app.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.aitask-scripts/monitor/monitor_app.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/sitrep_close.py`
- `.aitask-scripts/monitor/frozen_fleet_dialog.py`
- `.aitask-scripts/lib/frozen_sitrep.py`
- `.aitask-scripts/lib/frozen_processing.py`
- `aidocs/framework/sitrep.md`
- `tests/test_frozenagent_app.py`
- `tests/test_monitor_sitrep_harvest_close.py`
- `tests/test_frozen_fleet_dialog.py`
- `tests/test_frozen_sitrep.py`
- `tests/test_monitor_frozen_drop_line.py` (new)

## Step 0 — Gates and note

- `git status --short` on every file above. `frozen_sitrep.py`,
  `minimonitor_keys.py`-adjacent files and `monitor_shared.py` (t2352) may
  carry foreign edits; wait for them and rebase.
- Send t2352 an `ait note` (via `/aitask-note`): the drop line is a separate
  one-shot read at dialog open, independent of the badge pipeline it is
  moving.

## Steps

1. **A shared helper in lib**: `frozen_processing.publishable(status,
   open_token, current_rec) -> (ok, reason)`. It checks the instance token
   against both the open token and `status.record.instance`, and
   `frozen_sitrep.settled(current_rec)`. Each dialog calls it on the event
   loop with `agent_sessions.load_safe().by_id(rid)`.
2. **frozenagent `k`**: in `ConfirmDialog`, an optional `pending_text` slot,
   `update_status(lines)` and a Cancel focus on mount. `action_drop` reads the
   open token from `self._view.by_id(rid)` and starts a worker that lazily
   imports `frozen_processing`, then calls `asyncio.wait_for(to_thread(status),
   5)`, `publishable`, and finally `update_status`, unless the dialog is
   already dismissed.
3. **Monitor / minimonitor `k`**: in `FreezeConfirmDialog`, `status_slot` and
   `focus_cancel` (drop only). `_confirm_drop_frozen` adds the badge text plus
   a processing slot and runs the same worker pattern (`run_worker`,
   `exit_on_error=False`).
4. **`h`**: in `sitrep_close.py`, remove the `describe_record` wait and the
   `Sitrep:` line; `HarvestResultDialog` gets a status slot that is filled
   asynchronously on the ok frozen path.
5. **Wording**: in `frozen_sitrep.py`, delete `describe` / `describe_record`
   and reword `describe_source` to `ELIGIBILITY_TEXT`. Fix
   `tests/test_frozen_sitrep.py` / `tests/test_monitor_sitrep_harvest_close.py`
   to match.
6. **Fleet `F`**: `FrozenDetailModal(status_loader=…)` with its own worker
   and a `Processing` field (pending / filled / unknown); `show_detail` passes
   a loader for every record (id plus census root), independent of the task.
7. **Docs**: `aidocs/framework/sitrep.md` "The monitor surface".

### Post-phase (risk mitigations)

1. [drop_line_order_tests] Add `tests/test_monitor_frozen_drop_line.py`, plus
   the cases in the per-app tests, with an Event-gated fake `status` and each
   dialog's real controls. Every listed ordering must actually be exercised
   (assert the fake was called).
   - **Drop confirms**:
     - the result arrives before Drop;
     - Drop while pending → the drop is unchanged and the late result is
       dropped;
     - Cancel / Escape while pending → no raise;
     - Cancel stays focused.
   - **`HarvestResultDialog`**:
     - it opens at once with a slow fake;
     - Confirm / Close behave as today;
     - dismissal while pending drops the late result.
   - **`FrozenDetailModal`** (Enter / q / Escape only):
     - close while pending → no late update;
     - the body and status workers finish in either order;
     - a taskless record still gets the field.
   - **All four**:
     - an instance moved → "changed since this dialog opened";
     - late publication (hold a completed freeze-A result, re-freeze,
       release);
     - hold a positive result, then `lease_take`, then release; a second case
       with `restore_begin` → in-flight / unknown;
     - timeout and exception → an explicit unknown.

## Verification

- The tests above; `grep -rn 'safe to drop' .aitask-scripts` should be empty
  (except the minimonitor code comment).
- `bash tests/run_all_python_tests.sh --test-dir tests`;
  `bash tests/test_no_lib_to_tui_import.sh`.

## Risk

### Code-health risk: medium
- Shared dialogs (`FreezeConfirmDialog` is also freeze's confirm) · severity: medium · → mitigation: none (opt-in kwargs; freeze tests unchanged)
- Foreign edits in `monitor_shared.py` / `frozen_sitrep.py` · severity: medium · → mitigation: none (Step 0 gate)

### Goal-achievement risk: low
- A late or wrong-instance verdict · severity: low (residual — addressed by inline post-phase drop_line_order_tests) · → mitigation: inline post-phase drop_line_order_tests

### Planned mitigations
- timing: post-phase | name: drop_line_order_tests | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Goal-achievement — async drop line wrong instance / late result | desc: walk every completion order of the async processing line in each drop dialog

## Step 9

Commit `feature: Show processing status on frozen-agent drop surfaces (t2584_3)`,
then archive via the shared workflow's Step 9.
