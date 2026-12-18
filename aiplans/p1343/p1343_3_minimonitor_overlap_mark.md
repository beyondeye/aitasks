---
Task: t1343_3_minimonitor_overlap_mark.md
Parent Task: aitasks/t1343_parallel_agent_file_conflict_advisory.md
Sibling Tasks: aitasks/t1343/t1343_1_claim_store_and_scan.md, aitasks/t1343/t1343_2_plan_file_list_workflow.md
Archived Sibling Plans: aiplans/archived/p1343/p1343_*_*.md
Base branch: main
Output branch: main
---

# t1343_3: Minimonitor overlap mark and detail view

Written at the parent split on 2026-12-18. Verify it against the code and against the delivered sibling work before implementing. The approved parent design is `aiplans/p1343_parallel_agent_file_conflict_advisory.md`.

## Context

This child shows the scan result where the user already watches agents: a mark on each minimonitor row, a counter in the session bar, and a detail view. It depends only on child 1 (`ait claims scan --max-age`, the snapshot file `.aitask-gates/.claims-scan`, and its `TASK:` / `PAIR:` / `SCAN:` lines). Read child 1's archived plan and `aidocs/framework/file_claims.md` for the delivered output contract before planning. It is independent of child 2, but until child 2 lands almost every row will show `~`.

Decisions from the parent that bind this child:

- Declarations come only from a `## Files to change` list in the plan. Prose never creates a claim.
- Claims live in a gitignored store under `.aitask-gates/<task_id>/claims/` in the main checkout.
- The warning before implementation belongs to t1719.
- The signal is advisory. Nothing blocks, sends keys or stops an agent.
- The scan never calls the gate probe or the git history map.

## Files to change

- `.aitask-scripts/monitor/claims_summary.py` (new)
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/minimonitor_keys.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `tests/test_minimonitor_claims_mark.py` (new)
- `tests/test_minimonitor_row_budget.py`
- `website/content/docs/tuis/minimonitor/how-to.md`
- `website/content/docs/tuis/minimonitor/reference.md`

## Reference files

- `.aitask-scripts/monitor/desync_summary.py`: the 30 s cached subprocess reader to model on.
- `GateSummaryCache` in `.aitask-scripts/monitor/monitor_core.py`.
- `minimonitor_app.py`: the row width budget block (`_MIN_NAME_CELLS = 12`, `PANE_STATUS_MAX_CELLS = 11`, `_name_room`), `_agent_card_text`, `_rebuild_session_bar`.
- `aidocs/framework/tui_conventions.md`, `aidocs/framework/tmux_gateway.md`, `aidocs/framework/testing_conventions.md` (`App.run_test` and `@work` workers).
- Bound minimonitor keys seen on 2026-12-17: tab, enter, k, n, p, e, E, o, c, j, q, s, i, I, m, M, d, space, L, f, Z, F, h, S, x, H and shift+arrows. `w` was free. Recheck.
- Other sessions had uncommitted changes in `minimonitor_app.py`, `minimonitor_keys.py` and `monitor_shared.py` on 2026-12-17. Check `git status` and the in-flight tasks before the first edit, and wait or ask if they are still dirty.

## Implementation

**Files**
- `.aitask-scripts/monitor/claims_summary.py` (new), modelled on `desync_summary.py`
- `.aitask-scripts/monitor/minimonitor_app.py`, `minimonitor_keys.py`, `monitor_shared.py`
- `tests/test_minimonitor_claims_mark.py` (new), `tests/test_minimonitor_row_budget.py`
- `website/content/docs/tuis/minimonitor/how-to.md`, `reference.md`

**Steps**
1. Reader: async only, one entry per project root. Read the snapshot file directly and start `ait claims scan --max-age 30` only when it is old. Keep the snapshot's generation time with the cached value and judge expiry from it at render time, so a row turns `~` when the data passes 30 s even if no refresh arrives. Errors, timeouts and `SCAN:expired` give `unknown` for every row.
2. Row mark after the compare-mode glyph, always present on live agent rows: `⇄` red for overlap, `·` green for clear, `~` dim for unknown. Shapes differ, so colour is not needed. Parked and frozen rows get none.
3. Width: the mark costs 2 cells. The widest prefix goes from 9 to 11, which leaves exactly the 12-cell name floor at width 40. Update the budget comment. If the prefix has grown by then, follow the recorded rule and shorten the status, never add a row.
4. Session bar: `N⇄` when N is above zero, counted from the same data as the rows.
5. Key `w` opens a detail view for the followed agent: shared paths with each task's phase and liveness, possible overlaps, and peers that declared nothing. `w` was free on 2026-12-17. Recheck.
6. Wording: "no declared overlap", never "safe". Nothing here changes a task, sends keys or stops an agent.

**Tests**: rendered text (`widget.render().plain`) for all three states; a planning agent without a claim is `~`, never `·`; two projects do not mix; a slow or failing scan does not block the refresh; a row shown as `·` turns `~` once its snapshot expires with the refresh lock held elsewhere, while a new overlap exists; name floor at width 40; counter matches rows.

## Limits to state in the docs

- The signal starts mostly `unknown`. Today's plans have no list, and one undeclared live peer is enough to prevent `clear`.
- It shows intent, not edits. A file edited without the list or `add` is invisible until t2554_3.
- Until t1719 lands, nothing warns before implementation. `fast` keeps the preflight off until t1719 decides otherwise.
- Approval follows the plan text. Appended progress or closing notes turn a task's rows `unknown` until its next approval.
- It covers tasks on this machine's checkout. Claims made elsewhere are not visible.

## Verification

- `bash tests/run_all_python_tests.sh --test-dir tests` (or the two test modules directly), including the row budget test at width 40.
- In `website/`: `python3 check_links.py --build`. Consider whether a docs screenshot marker is needed (`aidocs/framework/docs_screenshots.md`).
- By hand: with two live tasks approved on the same file, both rows show `⇄`, the bar shows `2⇄`, and `w` names the file.
- Finish with task-workflow Step 9 (Post-Implementation).

## Risk

### Code-health risk: low
- Adds two cells to a row whose budget is already exact at width 40. The budget test is the guard.

### Goal-achievement risk: medium
- A stale green mark would mislead. Expiry is judged at render time from the snapshot's generation time, and it is tested under lock contention.
