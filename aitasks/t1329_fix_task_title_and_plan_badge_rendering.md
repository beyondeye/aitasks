---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [tui, monitor]
gates: [risk_evaluated]
anchor: 1310
followup_kind: upstream_defect
created_at: 2026-07-29 13:46
updated_at: 2026-08-13 23:06
boardidx: 88064
---

## Origin

Spawned from t1310 during Step 8b review. All three defects are pre-existing and
were surfaced while building the minimonitor pick-by-number dialog — none is
caused by t1310's change.

## Upstream defects

- `.aitask-scripts/monitor/monitor_core.py:2955-2961` — `TaskInfoCache._resolve`
  extracts the task title by scanning for the first line starting with `# `,
  **without skipping fenced code blocks**. A `#` comment inside a ``` fence
  therefore becomes the task title. Observed live: t1310 renders as
  `t1310: on confirm:` because its description contains `# on confirm:` inside a
  Python code fence. Affects every consumer of `TaskInfo.title` — monitor and
  minimonitor `i`/`I`, the kill-confirm dialog, and the new pick-by-number
  confirm dialog.
- `.aitask-scripts/monitor/monitor_shared.py:264` —
  `TaskDetailDialog.action_toggle_plan` writes its view indicator as
  `f"[bold]t{id}: {title}[/] [{label}]"`. The `[{label}]` is unescaped, so Rich
  parses `[Plan]` / `[Task]` as a markup tag and it never reaches the screen.
  Pressing `p` in the task-detail dialog silently gives no visual confirmation
  of which view is showing. `_showing_plan` does flip, so only the indicator is
  affected.
- Risk-mitigation "before" task creation can emit a task file with **no number**
  in its filename: `aitasks/t_refresh_codeagent_suite_default_model_expectations.md`
  (created 2026-07-29 09:55, committed 10:15 by the t1311 flow as
  `9e7f18326 ait: Revert t1311 to Ready (risk mitigation pending)`). The file is
  still present. The board lists it, but nothing can address it by id.

## Diagnostic context

The first two were found by driving the new `p` flow in a real tmux pane: the
confirm dialog showed `t1310: on confirm:` as the title, and a test asserting
the `[Plan]` badge after pressing `p` failed while `_showing_plan` was correctly
`True`.

The third is the sole cause of a live test failure. `test_board_work_report.
WorkReportFullColumnUnderSearchTests.test_hidden_cards_still_listed` fails with
`AssertionError: 131 != 132`: `TaskManager.get_column_tasks` counts the
un-numbered file, while the work-report screen's `t(\d+(?:_\d+)?)` id extraction
drops it, so the two counts differ by exactly one. Confirmed by enumerating the
column and printing the entry with no parseable id. Reproduced with all of
t1310's source changes stashed out, so it is independent of t1310.

## Suggested fix

- Title extraction: track fenced-code state (``` and ~~~) while scanning and
  ignore `# ` lines inside a fence. Same scan is likely duplicated in the board
  — check `aitask_board.py` before fixing in one place only.
- Plan badge: escape the label, or use a Rich-safe separator (e.g.
  `… [/] \[{label}]` / `— {label}`). Add a render-level assertion, since
  `_showing_plan` flipping is not evidence the badge rendered.
- Un-numbered task file: find where risk-mitigation "before" creation can skip
  numbering, and decide what to do with the existing file (renumber or remove).
  Guard against unparseable ids in the work-report list so a stray file cannot
  break the count.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1794_9** id=2026-09-22T06:08:52Z.c969571107a366e91f97016f from=t1794_9 from_verified=yes at=2026-09-22T06:08:52Z base=4d1ea067ed3bb714e196165c4aea241d1b00e73a base_branch=main dirty=yes host=omg16
>
> | t1794 split the board mono-file `.aitask-scripts/board/aitask_board.py`
> | (children t1794_1..8 landed; the last extraction is commit 387d8cb20). Any
> | `aitask_board.py:NN` anchor in your body or plan is STALE: aitask_board.py is
> | now ~6.8k lines (was ~13.7k) and most classes moved. Re-derive by symbol
> | (grep the class/function name), not by line number.
> | 
> | Where symbols live now (.aitask-scripts/board/):
> | - aitask_board.py: KanbanApp (incl. action_* handlers, _do_archive,
> |   action_work_report, sync), Kanban/InFlight/Topic columns, board-only modals
> |   (delete/archive/rename/commit/settings/cross-repo/gate choice), key map,
> |   command palette provider
> | - board_task_manager.py: TaskManager (paths injected as required kw-only
> |   tasks_dir / metadata_file / gates_registry_file; no module-global reads)
> | - board_task_model.py: Task, MoveResult, MergeResult
> | - board_workflow_phase.py: workflow-phase / in-flight derivation
> | - board_widgets.py: TaskCard, ColumnHeader, PickerItem, badge/marker helpers,
> |   LoadingOverlay
> | - board_detail_screen.py: TaskDetailScreen + its field widgets and pickers
> | - board_column_dialogs.py: ColumnEdit/Select/Manage/MultiSelect screens,
> |   ColorSwatch, column confirm dialogs
> | - board_trail_view.py: pure trail rendering - trail cards/columns, trail
> |   modals (TrailDetailScreen, TrailSelectScreen, summary), TRAIL_CSS
> | - board_trail_screen.py: TrailScreenMixin (all By-Trail actions),
> |   TRAIL_BINDINGS, TrailHost protocol, TRAIL_ACTION_CAPABILITIES
> | - trails_app.py: the new stand-alone `ait trails` TUI, hosting the same mixin
> | 
> | Rules a change to these files must keep (full text: contracts C1-C3 in
> | aiplans/p1794_split_board_monofile_and_standalone_trail_tui.md; note that the
> | line ranges in that plan's "Target file map" are PRE-split mono-file anchors,
> | not current ones):
> | 1. Flat imports between board/*.py (`import board_x`), never `board.`-qualified.
> | 2. No board/*.py other than aitask_board.py reads TASKS_DIR / METADATA_FILE /
> |    etc. at import time - moved code receives paths by parameter.
> | 3. No board/*.py imports aitask_board.
> | All three are test-enforced (tests/test_board_package_contract.py,
> | tests/test_board_fixture_harness.py). Test patch targets follow the symbol:
> | patch board_task_manager.X (etc.), not aitask_board.X, for moved code.
> | 
> | Advisory, not an instruction: tree-relative claims above are as of the base
> | SHA this note records.
> | 
> | Your body (aitasks/t1329_fix_task_title_and_plan_badge_rendering.md) cites symbols you name -> current module: TaskManager -> board_task_manager.py.

> **✉ note:t2489** id=2026-12-11T12:54:15Z.b2fabd6a5a610b152b84b115 from=t2489 at=2026-12-11T12:54:14Z base=5cdc5e42bf648454b0bf48d1675bc192047b1b8c base_branch=main dirty=yes host=omg16
>
> | Second live reproduction of the title-from-code-fence defect, from t2489.
> | This note was written by an explore session that inspected t2489's task file; it is not t2489's own work.
> | 
> | Reproduction
> | - Folding t2490 into t2489 (commit d74ac9bbc on the task-data branch) added a fenced ```bash block to
> |   aitasks/t2489_fix_minimonitor_fleet_byhand_shell_leftovers.md (around line 174). The first line of
> |   that block is "# isolated server only, never the live -L ait server". The task body has no real
> |   "# " heading, so before the fold the title fell back to the filename stem.
> | - TaskInfoCache(Path('.')).get_task_info('2489').title now returns
> |   'isolated server only, never the live -L ait server'.
> | 
> | What the user sees: two different titles for one task in minimonitor
> | - The followed agent's own docked panel in window aitasks:agent-pick-2489 (pane %1022) still shows
> |   "fix minimonitor fleet byhand shell leftovers", the filename-derived title. That panel is built once,
> |   in the own-panel build in minimonitor_app.py (it assigns self._own_identity_text =
> |   self._own_agent_identity_text(own_snap) and returns early for the same pane). It was built before
> |   the fold and is never re-read.
> | - Every surface that re-resolves through TaskInfoCache (other minimonitors' list rows via
> |   _agent_card_text/_title_row, and the i/I info dialogs) shows the bash comment instead.
> | - So the same task shows a different title depending on which agent is selected or followed. The
> |   stale docked panel is a second, smaller issue to decide on: should the docked identity re-read the
> |   title when the task file identity changes? Today it is static on purpose (t1133/t1322), so changing
> |   that needs a deliberate decision. Fixing the fence scan alone removes the visible mismatch here.
> | 
> | Your body's anchors are stale
> | - monitor_core.py:2955-2961 is now TaskInfoCache._resolve, at "# Extract title: first markdown
> |   heading or derive from filename" (about line 7433 at this note's base). Find it by symbol.
> | - The same unfenced scan is in .aitask-scripts/lib/task_siblings.py:_title (about line 87),
> |   used for sibling rows.
> | - .aitask-scripts/aitask_explain_format_context.py (about line 167) runs the same scan over plan
> |   content.
> | - One shared fence-aware helper for all of them would stop them drifting apart. Check the board's
> |   title source as well, as your body already suggests.
> | 
> | Advisory, not an instruction. Line numbers are as of this note's base SHA.

> **✉ note:t2566** id=2026-12-17T13:00:28Z.2f8547c2d65e0a8faf1684c5 from=t2566 from_verified=yes at=2026-12-17T13:00:28Z base=e38763064a735cb8e5b3baa6e61b3d54b2e2efbf base_branch=main dirty=yes host=omg16
>
> | t2566 (commit e38763064) edited the lines right after both heading scans you plan to fix. Advisory context only; your own planning decides.
> | 
> | - The filename fallback after the heading scan is now one call to a shared helper:
> |   `task_siblings.title_from_stem(stem, task_id)` (`.aitask-scripts/lib/task_siblings.py:87`).
> |   It strips the task's own `t<task_id>_` prefix, so heading-less child files no
> |   longer show the child number (`t2554_1_comment_guidance` -> `comment guidance`).
> | - `TaskInfoCache._resolve`: the heading loop starts at "# Extract title" (`monitor_core.py:7458`);
> |   the fallback is `monitor_core.py:7466`. `TaskInfoCache._unreadable_info` uses the same helper (`:7354`).
> | - `lib/task_siblings._title` now takes a third argument, `task_id`
> |   (`task_siblings.py:105`); its heading loop is unchanged and its fallback is
> |   `return title_from_stem(stem, task_id)`.
> | - Line numbers cited in your body (e.g. "monitor_core.py:2955-2961", "task_siblings.py:_title about line 87")
> |   are stale as of this commit.
> | 
> | Suggestion: when you fix the fence-aware heading scan, change only the loops and
> | keep the `title_from_stem` calls, so the child-number fix is not undone. If you
> | share one heading scanner between the two sites, the fallback can join it.
