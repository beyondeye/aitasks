---
Task: t2584_3_frozen_drop_surfaces_processing_line.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Sibling Tasks: aitasks/t2584/t2584_4_frozen_agent_workflow_user_docs.md, aitasks/t2584/t2584_5_manual_verification_sitrep_guided_frozen_agent_workflow.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_1_frozen_processing_status_core.md, aiplans/archived/p2584/p2584_2_sitrep_tui_frozen_tab_and_agent_details.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-24 18:50
---

# t2584_3 — Drop surfaces and one eligibility wording

## Context

A frozen agent can be *eligible to drop* (its harvest receipt covers the saved
output) while its review, triage or decisions are still open. The sitrep TUI
already shows both facts (t2584_2). The other drop surfaces do not:

- the `k` confirms (`ait frozenagent`, monitor, minimonitor) and the `F` fleet
  detail show no processing state;
- `h` waits up to 3 s before its dialog opens, then may say "safe to drop"
  while triage is open.

Outcome: each of these dialogs opens at once and fills in an advisory line with
the drop fact and the processing fact, worded by `lib/frozen_processing.py`
(`fp` below). Nothing about dropping itself changes.

## Verification of the earlier plan (2026-12-23)

- **Gates are clear.** The worktree has no foreign edits, and t2352 has landed
  and is archived, so the planned note to it is no longer needed. Its result
  (the producer stamps `PaneSnapshot.frozen_sitrep`) does not affect this line.
- **One widget instead of four copies.** The earlier plan gave each dialog a
  slot, a worker and an `update_status`. The logic is identical, so it goes into
  one self-contained widget that each dialog only places.
- **`load_safe()` is replaced** by `agent_sessions.read_drop_record_strict`.
  `load_safe` turns an unreadable registry into an empty one, which would read
  as "no longer frozen".
- **`describe_source` moves to `fp`.** It needs `ELIGIBILITY_TEXT`, and `fp`
  already imports `frozen_sitrep`; the other direction would be a cycle.
- **Focus.** `FreezeConfirmDialog` focuses its affirmative button today, and
  the `ait frozenagent` confirm focuses its scroll container. Both need an
  explicit focus on Cancel. Side effect: `k` then Enter now cancels.
- **Two `UNKNOWN_TEXT` sentences do not fit a one-shot dialog** and are reworded
  in step 1.

## Files to change

- `.aitask-scripts/lib/frozen_drop_line.py` (new)
- `.aitask-scripts/lib/frozen_processing.py`
- `.aitask-scripts/lib/frozen_sitrep.py`
- `.aitask-scripts/frozenagent/frozenagent_app.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.aitask-scripts/monitor/monitor_app.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/sitrep_close.py`
- `.aitask-scripts/monitor/frozen_fleet_dialog.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`
- `aidocs/framework/sitrep.md`
- `tests/test_monitor_frozen_drop_line.py` (new)
- `tests/test_frozen_processing.py`
- `tests/test_frozen_sitrep.py`
- `tests/test_frozenagent_app.py`
- `tests/test_monitor_sitrep_harvest_close.py`
- `tests/test_monitor_frozen_filter.py`
- `tests/test_monitor_markup_literal_sinks.py`
- `tests/test_frozen_fleet_dialog.py`

## Steps

1. **`fp`: the publication rule and the wording.**
   - `publish_reason(open_rec, status_, now) -> str`, pure, `""` when the status
     may be shown. In this order:
     - `now` is None or live → `record_gone`;
     - its `instance_token` differs from `open_rec`'s, or from a non-empty
       `status_.record.instance` → `instance_changed`;
     - not `fs.settled(now)` → `in_flight`. This check is separate because the
       token survives `restore_begin` and `lease_take`;
     - the status itself says `record_gone` although `now` is this same freeze →
       `changed_during_read`. `fp.status` reads a missing or blank registry as
       an empty one, so a registry that vanished briefly looks like a vanished
       agent; the final strict read wins. The test is on the reason, not on an
       empty instance, because `_guarded`'s second read reports `record_gone`
       with the instance filled in.
   - Move `describe_source` here from `frozen_sitrep`. It keeps both drop routes
     and "(raw output kept)", and uses `ELIGIBILITY_TEXT[ELIGIBLE]`: its sources
     are always certified (`LINKED_STATES`).
   - `UNKNOWN_TEXT`: `instance_changed` → "this agent changed since this dialog
     opened: it was restored and frozen again"; `in_flight` → "a restore, drop
     or harvest holds this agent; check again when that ends" (a dialog does not
     re-check by itself); `changed_during_read` → "something changed while this was
     read; check again"; new `no_record_id` → "the pane carries no record id".

2. **`lib/frozen_drop_line.py`: `ProcessingLine(Static)`.** Constructor:
   `record_id`, `expect_frozen_at=""`, `badge=""` (plain text), `id`, `classes`.
   - Text starts as `Processing: checking…`. All text is set as `Content(...)`,
     never parsed as markup.
   - `on_mount` takes the open record with `read_drop_record_strict` and starts
     its own worker (`exit_on_error=False`). An empty id, an unreadable
     registry, a missing record, or a `frozen_at` other than `expect_frozen_at`
     gives the matching unknown at once, with no derivation.
   - The worker imports `fp` in a thread (never at module import), then runs
     `wait_for(to_thread(fp.status_for, open_rec), PROCESSING_LINE_TIMEOUT)`
     (5 s).
   - Delivery, on the event loop with no `await` between check and update: stop
     if the widget is no longer attached; strict registry read;
     `publish_reason`; then `fp.drop_confirm_lines(status)`, or one line
     `Processing: unknown — <reason_text>`.
   - The badge is a snapshot verdict and may be older than this read. It is shown,
     as a last line `Badge: <text>`, only when `publish_reason` is empty **and**
     the fresh `status.drop` is `ELIGIBLE`. Pending, errors, every unknown and
     `harvest_first` show none. Its secondary words (`, triage`) may still be the
     earlier snapshot's.
   - Timeout → reason `timeout`; any other exception → `error`. If `fp` itself
     cannot be imported, a local literal says the check failed.
   - Dismissing the dialog unmounts the widget, and Textual then cancels its
     worker, so a late result is dropped.

3. **`ait frozenagent` `k`.** `ConfirmDialog(message, status_line=None)`:
   - The outer container becomes a plain `Vertical` (`#fa-confirm`, `width: 90%;
     max-width: 70`). The message and the status line go in an inner
     `VerticalScroll` (`#fa-confirm-body`, `height: auto; max-height: 45vh`); the
     button row is outside it, with `width: auto; min-width: 10` buttons.
     A probe at 40x20 showed that today's layout loses the Drop button's centre
     even while pending, and both buttons once the text is filled; with this
     layout every centre click lands at 40x20 and 80x24, pending and filled.
   - `AUTO_FOCUS = "#fa-confirm-no"`. `action_drop` passes `ProcessingLine(rid)`;
     its `confirmed` callback is unchanged. The viewer has no snapshot badge.

4. **Monitor and minimonitor `k`.** `FreezeConfirmDialog` gains keyword-only
   `status_line=None` and `focus_cancel=False`.
   - With a status line, the details and the line sit in a `VerticalScroll`
     (`height: auto; max-height: 45vh`, as in the harvest dialog), so both
     buttons stay on a 40x20 screen. Without one, the composition is exactly
     today's, so the freeze and close-viewers dialogs do not change.
   - Both `_confirm_drop_frozen` methods pass `focus_cancel=True` and
     `ProcessingLine(snap.frozen_record_id, badge=…)`. The badge is the existing
     `frozen_sitrep_badge_text(state)` when the snapshot state is one of
     `frozen_sitrep.SAFE_STATES`, else `""`. The body text itself carries no
     badge.

5. **`h`.** In `sitrep_close.py` remove the `describe_record` wait,
   `SITREP_LINE_TIMEOUT`, the `sitrep_line` parameter and the `frozen_sitrep`
   import. `HarvestResultDialog(record_id="")` shows a `ProcessingLine` inside
   its scrolling body only when the report is ok, the state is `frozen` and there
   is a record id. Focus, buttons and the confirm path stay as they are.

6. **`frozen_sitrep.py`.** Delete `describe`, `describe_record`, `_named`,
   `_cids`, `_MAX_NAMED` (and `_OPEN_ITEM_STATES` if nothing else uses it). The
   sitrep TUI's item details call `fp.describe_source`. Badges stay.

7. **Fleet `F`.** `FrozenDetailModal(status_line=None)` shows a `Processing`
   field after the plain fields. `show_detail` passes a `ProcessingLine` for
   every record row (with the census `frozen_at` as `expect_frozen_at`, so a
   verdict never sits beside another freeze's stamp) and for every error row
   that has an id. It does not depend on `body_loader`, so taskless agents and
   missing task files get it too. `status_for` resolves the root from the
   registry record and reports `root_unresolved` itself. List rows are unchanged.

8. **Docs.** `aidocs/framework/sitrep.md`, "The monitor surface": the `k` / `h` /
   `F` line, the publication rule and the wording rule; replace the `h` bullet
   about `describe_record`. The website pages belong to t2584_4, whose plan
   already lists this wording.

### Post-phase (risk mitigations)

1. [drop_line_order_tests] `tests/test_monitor_frozen_drop_line.py`: each dialog
   with its **real** controls, a temporary registry, and a fake `status_for` held
   on a `threading.Event`. Every case asserts that the fake was called.
   - **Drop confirms** (frozenagent, monitor, minimonitor): the result arrives
     before Drop; Drop while pending (the drop runs unchanged, the late result is
     dropped); Cancel and Escape while pending (nothing raises); Cancel is
     focused before and after the fill.
   - **`HarvestResultDialog`**: opens at once with a slow fake; Drop and Keep
     work pending and filled; dismissal while pending drops the late result.
   - **`FrozenDetailModal`**: close while pending; body and status finish in
     either order; a taskless record and a missing task file get the field.
   - **All four**: a finished result for freeze A is held, the record is
     re-frozen, then it is released → "changed since this dialog opened"; a held
     positive result, then `lease_take`, and separately `restore_begin` → the
     in-flight text; timeout and exception → an explicit unknown.

## Verification

- **Stale badge** (monitor and minimonitor drop dialogs): a `drop ok` snapshot
  state with a fresh `harvest_first`, an unknown, a timeout and a refused
  publication → no `drop ok` on the screen, nor while pending; with a fresh
  `eligible` → the badge is shown (positive control).
- **Viewer buttons**: centre clicks on Cancel and Drop at 40x20 and 80x24, before
  and after the async fill with a long result.
- **Transient registry loss**: the original freeze is readable at open and at
  delivery, and the store is blank, or missing, while the real `status_for` runs
  (at its first read, and at its second read through the `seam`) → "something
  changed while this was read", never "no longer frozen". Control: a record that
  is really gone at delivery → "no longer frozen".
- Existing tests that mount these dialogs get a temporary registry, so none reads
  the user's real one.
- Further cases: `publish_reason` as a table; unreadable registry is not "no
  longer frozen"; 40x20 geometry with a long line, both buttons clickable at
  their centre; markup characters shown literally; in a subprocess, importing the
  frozenagent app does not import `frozen_processing`; the `describe` and "safe
  to drop" cases replaced.
- `grep -rn 'safe to drop' .aitask-scripts` finds only the minimonitor comment.
- `bash tests/run_all_python_tests.sh --test-dir tests` (last line),
  `bash tests/test_no_lib_to_tui_import.sh`,
  `bash tests/test_monitor_harvest_close_live.sh`.
- Real agents are covered by the manual-verification sibling, t2584_5.

## Risk

### Code-health risk: medium
- `FreezeConfirmDialog` is shared with freeze and close-viewers · severity: medium · → mitigation: none (opt-in keywords; default composition unchanged and covered by existing tests)
- `k` then Enter now cancels instead of dropping · severity: low · → mitigation: none (required by the task)

### Goal-achievement risk: low
- A late or wrong-instance verdict is shown · severity: low (residual) · → mitigation: inline post-phase drop_line_order_tests

### Planned mitigations
- timing: post-phase | name: drop_line_order_tests | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Goal-achievement — async drop line wrong instance / late result | desc: walk every completion order of the async processing line in each drop dialog

## Step 9 (Post-Implementation)

Work is on the current branch, so there is nothing to merge. Commit
`feature: Show processing status on frozen-agent drop surfaces (t2584_3)`, then
run the gates and archive through the shared workflow's Step 9.

## Post-Review Changes

### Change Request 1 (2026-12-24 19:27)
- **Requested by user:** three concerns to verify: (1) the `h` dialog's buttons leave the screen at 40x24 to 40x27 on a review-bearing report; (2) the snapshot badge is shown beside an eligible drop whose processing is unknown; (3) the registry fixture is copied into four test modules.
- **Changes made:** all three were valid.
  1. `HarvestResultDialog._fit_body` measures the header, verdict and buttons and gives the scrolling body the rows that are left, on mount and on resize. The `-short` form now only drops padding and margins. Real centre clicks at 40x18 to 40x30, pending and filled, plus a live resize.
  2. The badge also requires `not status.has_unknown`; the missing-capture state is tested in both monitors, with a fully known positive control.
  3. The fixture moved to `tests/lib/scratch_registry.py`.
- **Files affected:** `.aitask-scripts/monitor/sitrep_close.py`, `.aitask-scripts/monitor/monitor_shared.py`, `.aitask-scripts/lib/frozen_drop_line.py`, `aidocs/framework/sitrep.md`, `tests/lib/scratch_registry.py` (new), `tests/test_monitor_frozen_drop_line.py` and the four test modules that use the fixture.
- **Concern resolutions:** `aidocs/framework/sitrep.md`, "Processing line on the drop surfaces": the badge rule and the small-screen rule were updated to match the fixes.

## Final Implementation Notes
- **Actual work done:** all eight steps and the post-phase tests. `lib/frozen_drop_line.py` (`ProcessingLine`) is placed by the `k` confirms of `ait frozenagent`, the monitor and the minimonitor, by the `h` result dialog and by the `F` record details. `fp.publish_reason` decides whether a finished status may still be shown. `describe_source` moved to `fp`; `frozen_sitrep.describe`, `describe_record` and their helpers are gone.
- **Deviations from plan:**
  - The `h` dialog needed its own sizing (`_fit_body`, and a `-short` form under 24 rows). The plan assumed its `45vh` body was enough, but its header and verdict wrap to different heights.
  - The badge also requires `not status.has_unknown`, not only a fresh `ELIGIBLE` drop: a missing capture is eligible while its processing is unknown.
  - `tests/test_frozenagent_app.py` was listed but needed no change; the viewer's dialog is covered in `tests/test_monitor_frozen_drop_line.py`.
  - The `F` status line has the id `frozen-detail-processing`.
- **Files added during implementation:** `tests/lib/scratch_registry.py`
- **Issues encountered:**
  - After the first approval, t1343_5 added uncommitted lines to `monitor/monitor_shared.py` in the shared checkout. The commit holds only this task's hunks of that file, built as a separate tree and tested in an isolated copy (996 passed).
  - The full suite passed once (16,025 passed) before the review changes. The rerun after them had one failure, `test_repick_context`, described under upstream defects; the whole suite was not run again after that.
  - `tests/test_monitor_harvest_close_live.sh` refuses to run inside tmux. It passed in a private mount namespace.
- **Key decisions:** the line is advisory: no button, harvest or drop reads it. The registry is read strictly, so an unreadable store never reads as a vanished agent. `k` starts on Cancel, so `k` then Enter cancels.
- **Documentation review:** `aidocs/framework/sitrep.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. Finding: the page sets no `depth` field; left as is, because `aidocs/` pages do not carry one.
- **Upstream defects identified:**
  - `tests/test_repick_context.py:807 — a test can fail with store_in_repo when a .git entry briefly exists in the suite's shared temp directory or a parent of it (seen once in two full runs with 10 workers; passes alone 4 of 4; what creates the entry was not found)`
- **Notes for sibling tasks:**
  - t2584_4 (website): `website/content/docs/workflows/sitrep.md` still describes a **Sitrep** line saying whether the agent is "safe to drop". It is now a processing line that says "eligible". The badge in the `k` dialog appears only when the drop is eligible and nothing is unknown.
  - t2584_5 (manual verification): try `k`, `h` and `F` with real agents, on a 40-column minimonitor too, and check that `k` then Enter cancels.
  - A test that mounts one of these dialogs must import `setUpModule` and `tearDownModule` from `tests/lib/scratch_registry.py`, or it reads the user's real session registry.
- **Manual-verification failure:** item "monitor h opens its harvest dialog without waiting and shows the processing line, never safe to drop beside an open triage" failed; follow-up task t2673.
