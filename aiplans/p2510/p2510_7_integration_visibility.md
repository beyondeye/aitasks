---
Task: t2510_7_integration_visibility.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_10_integration_branch_docs.md, aitasks/t2510/t2510_11_retrospective.md, aitasks/t2510/t2510_8_e2e_acceptance_under_preview.md, aitasks/t2510/t2510_9_activate_integration_mode.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_12_fresh_attempt_gate_verification.md, aiplans/archived/p2510/p2510_1_integration_frontmatter_fields.md, aiplans/archived/p2510/p2510_2_integration_resolver_and_worktree.md, aiplans/archived/p2510/p2510_3_child_inheritance_in_workflow.md, aiplans/archived/p2510/p2510_4_child_merge_in_integration_worktree.md, aiplans/archived/p2510/p2510_5_gated_final_merge_and_parent_archival.md, aiplans/archived/p2510/p2510_6_followup_routing.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-30 14:23
---

# t2510_7 — Integration visibility

## Context

A parent task can own an integration branch: its children land there, and one
final merge brings everything to `main`. Until then two things read wrong. An
archived child looks landed although its code is not on `main`, and a parent
with no children left looks like ordinary `Ready` work although it only waits
for its final merge. `ait ls -v`, the board and the monitor must say so.

Everything stays behind `AIT_INTEGRATION_PREVIEW=1` until t2510_9. With the
variable unset, or in legacy mode, nothing changes on any surface.

Design source: `aiplans/p2510_parent_integration_branch_for_child_tasks.md`.
This replaces the plan of 2026-12-13, checked against the tree at `dc01626af`.

## What changed against the older plan

1. **One record, three states.** The landing record is the single field
   `integration_landing`. No record: not landed. `landed`: landed. `intent`: **not
   known**. A final merge was started and its result was never recorded, so the
   target may or may not have the code. `final-status` calls this `UNRECONCILED`;
   the display says "not confirmed" and claims neither. Dependents stay held
   during `intent`, as today: `holds_dependents()` does not change its answers.
2. **The classifier exists.** `lib/integration_state.py` (t2510_6) is extended.
   There is no second grammar in shell: `ait ls` asks it once per run.
3. **"Declared, not cut" is dropped.** Only Git knows whether the branch exists,
   and listings run no Git. Such a parent reads "not landed", which is true.
4. **`Status: Ready` stays in `ait ls -v`.** The task asks for "awaiting final
   merge" *instead of* Ready. But `/aitask-pick`'s filtered list keeps only rows
   that begin with `Ready, `, and `aitask-sitrep` needs exactly `Status: Ready`.
   Picking this parent is what starts the final merge, so it must stay pickable.
   The words go into the Integration segment of the same row.
5. **Two detail rows exist already** (raw values, t2510_1). One wrapping row with
   the state in words is added.
6. **A child's marker speaks about the parent's merge**, not about where the
   child's code is. A parent can declare its branch after some children are done,
   and those landed on `main` directly. So "on integration branch, not on
   `<target>`" could be false; "the parent's branch is awaiting merge" is always true.

## What is shown

| Task | `ait ls -v`, board detail, monitor | Card |
|---|---|---|
| parent, `intent` (whatever its children) | `<branch> (final merge into <target> not confirmed)` | `🔀 merge not confirmed` |
| parent, children open | `<branch> (not landed)` | `🔀 not landed` |
| parent, no child open, archived children found | `<branch> (awaiting final merge into <target>)` | `🔀 awaiting final merge` |
| parent, no child open, no loose archived child | `<branch> (not landed, no open children: check the final merge status)` | `🔀 check final merge` |
| parent, `landed` | `<branch> (landed <10 digits> on <target>)` | `🔀 landed` |
| child that is Done, parent `intent` | `Parent t<N>'s merge into <target> is not confirmed` | `🔀 t<N> merge not confirmed` |
| child that is Done, parent without a record | `Parent t<N>'s integration branch is awaiting merge into <target>` | `🔀 t<N> merge pending` |
| fields unusable, or the child's parent file unreadable | `unknown (<reason>)` | `🔀 integration unknown` |
| anything else | nothing | nothing |

- **Children:** only a `Done` child without `archived_reason` gets the marker. A
  child still to do is not finished work, and a superseded one has no code.
- **Which parent file:** only an active one counts. An archived parent has landed,
  because the archive guard refuses it before that.
- **Order:** the same as `next_state` in `aitask_integration.sh`: `intent` first, then
  `landed`, then the children. Picking the parent settles an `intent`.
- **"No loose archived child"** covers a parent whose children were all bundled by
  `ait zip-old`, and one that was never split. The listing cannot tell them apart
  without opening bundles. So it says to check, and does not say that a merge is due.
- Card texts contain no branch name, so their length does not depend on
  configuration.

## Steps

### 1. One derivation — `.aitask-scripts/lib/integration_state.py`

- Split `classify()` into parsing plus `classify_meta(meta, filename)`, so a
  caller with parsed metadata does not parse again. Output is unchanged.
- Move the preview check into `preview_enabled()`, used by `holds_dependents()`
  and the new code, so t2510_9 removes it in one place here. Factor the
  "task directory of this file" walk out of `task_data_is_legacy()`.
- Add:

```python
class Shown(NamedTuple):
    text: str   # full words: ait ls, board detail, monitor
    card: str   # short and fixed: a board card

def shown(meta: dict, task_file: str) -> Shown | None: ...
```

  Order: preview off → `None`; legacy → `None`; a parent (or any file that carries
  the keys) → from `classify_meta`; a `Done` child → read the active parent file
  found next to its directory, `unmentioned()` first, then `classify`.
- `task_file` may name a file that is not on disk (a bundled child): only its
  directory is used.
- **Open children, by the workflow's rule** (`final_evidence`): a child is open when
  `children_to_implement` names it, or when it has a file in the active `t<N>/`
  whose status is not `Folded`. So a leftover folded file does not hide "awaiting
  final merge", and a Done child that is not archived yet still counts as open. A
  child file that cannot be read counts as open: "not landed" is true either way.
- "Archived children found" = a child file in `archived/t<N>/`. Both listings are
  made only for a declared parent without a record, and child files are read only
  when `children_to_implement` is empty.
- An I/O error or an unreadable parent gives `unknown (<reason>)`, never `None`. If
  several active files have the parent's id and one mentions integration, that is
  `unknown (duplicate_parent)`.
- New script mode `shown <tasks_dir>`: one `<path>\t<text>` row per active task
  that has a state, then `SCAN_OK` as the last line. A child's own file is read
  only when its parent has a state to show.

### 2. `ait ls -v` — `aitask_ls.sh`, `lib/integration_fields.sh`

- `integration_fields.sh`: `integration_shown_scan <tasks_dir>` runs that mode
  with the resolved Python.
- `aitask_ls.sh`: `build_integration_map`, in the shape of
  `build_dep_blocking_map` (indexed arrays, `SCAN_OK` required as the exact last
  line). It runs once, and only with `-v`, the preview on and no legacy mode. The
  library is sourced inside that function, so an ordinary listing loads and starts
  nothing new.
- Add `${integration_info}` as the last segment: `, Integration: <text>`.
- A failed scan warns on stderr, and each row whose file mentions integration
  (`integration_frontmatter_unmentioned`) gets `, Integration: unknown (scan failed)`.
- Sorting, filters, `Status:` and the plain listing do not change.

### 3. Board

- `board_task_manager.py`: `TaskManager.integration_shown(task)` calls `shown()`
  with the task's metadata and path. File access stays in the manager, because
  `board_widgets.py` promises to read no path.
- `board_widgets.py`: one helper on `TaskCard` that yields the `🔀 …` label
  (`classes="task-info"`, `markup=False`) when there is a manager and a state.
  `TaskCard.compose` places it after the status line.
- `InFlightTaskCard` (`aitask_board.py`) and `TrailTaskCard`
  (`board_trail_view.py`) compose themselves, so each calls the helper too.
- `TrailGhostCard` is where archived children appear as `✔` and struck through.
  It has no manager by design, so `TrailColumn` asks its own manager about
  `view.archived_task` and passes the card text in.
- `board_detail_screen.py`: after the two raw rows, `Integration state: <text>` for
  active and archived tasks. The other rows carry `.meta-ro`, which fixes the
  height to one line and would cut this sentence off. So the row is a wrapping
  field on the `PriorityWhyField` pattern: a `ReadOnlyField` with its own
  `height: auto` CSS and **without** the `meta-ro` class. Share that rule between
  the two fields through a small common base class. The text is plain `Content`.
- The dependency, verifies and folded pickers list only id and name, no status.
  They stay as they are; Enter opens the detail, which has the row.

### 4. Monitor and minimonitor

- `monitor_core.py`: `TaskInfo.integration: str = ""`, set in `_resolve` and
  `_resolve_packed`. The packed memo is keyed on the bundles and would keep the
  old text after the parent lands, so it stores the metadata as well and the text
  is worked out on every call.
- An entry is cached by the child's own file, so the text is as old as the last
  resolve. The task-info dialogs invalidate the entry before they open. Confirm
  this for each `TaskDetailDialog` / `TaskPickConfirmDialog` caller, and add the
  missing `invalidate` where one does not.
- `monitor_shared.py`: `TaskDetailDialog._integration_widget()` gives a plain
  `Static(Content("Integration: <text>"), id="task-detail-integration")`, or nothing
  when the text is empty. It goes **inside `#task-detail-scroll`, directly before the
  Markdown body**, and `_meta_widget` does not change. The meta sits outside the
  scroll in the regular `i` / `I` dialog, so a wrapped line there would push the
  body behind the footer in a 40-column minimonitor pane.
  - `_detail_widgets` (regular dialog and wide pick dialog) puts it in the scroll.
  - `_compose_narrow` (narrow pick dialog) yields it between the meta and the body,
    which are in its scroll already. Its other widgets and their order stay.
  - `action_toggle_plan` replaces only the Markdown child, so the line stays above
    the plan too. No change there.
- `integration_state` calls no tmux, so no test patch list changes. Confirm by
  running the monitor tests.

### 5. Measure

- Time `ait ls -v` with the preview off (no change) and on, in this repository.
- Time a By-Trail render with about 100 archived children of one parent. If the
  parent reads cost more than about 50 ms, read each parent once per render.
- Record both numbers in the Final Implementation Notes.

## Files to change

- `.aitask-scripts/lib/integration_state.py`
- `.aitask-scripts/lib/integration_fields.sh`
- `.aitask-scripts/aitask_ls.sh`
- `.aitask-scripts/board/board_task_manager.py`
- `.aitask-scripts/board/board_widgets.py`
- `.aitask-scripts/board/board_trail_view.py`
- `.aitask-scripts/board/board_detail_screen.py`
- `.aitask-scripts/board/aitask_board.py`
- `.aitask-scripts/monitor/monitor_core.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `tests/test_integration_state_shown.py` (new)
- `tests/test_board_integration_marker.py` (new)
- `tests/test_task_info_integration.py` (new)
- `tests/test_ls_display_and_filters.sh`
- `tests/test_integration_final_merge.sh`

## Verification

**New tests.** Each surface is tested with the preview off (output identical to an
undeclared parent), on, and on in legacy mode.

- `test_integration_state_shown.py`: every row of the table; `intent` wins over open
  children and never reads as landed or as not landed, for parent and child; the
  open-children rule with a file that is Folded (alone, and next to a Ready one),
  Done but not archived, listed without a file, and unreadable; a child that is Ready, superseded, or has an archived parent shows
  nothing; an unreadable parent and duplicate parents read unknown; a bundled
  child's path that is not on disk; relative and absolute paths; the scan's rows
  and last line; `classify` gives the same answers as before the split.
  Also: a child finished before the parent declared its branch gets a text that is
  true for it (it names only the parent's merge); no child text says where the
  child's code is; all children bundled and never split both read "check", while one
  loose archived child gives "awaiting final merge".
- `test_ls_display_and_filters.sh`: the exact bracket for each parent state and for
  a Done child; the awaiting row still begins with `Status: Ready, ` and passes the
  awk filter of the pick skill; a broken scan warns and marks the row; no scan
  process without `-v` or with the preview off.
- `test_board_integration_marker.py`: the label on Kanban, child, In-Flight, trail
  and ghost cards; the detail row for a parent and for an archived child.
  - *Cards:* every card text, with id `t12345`, keeps to one row in a mounted
    40-column Kanban column, on the narrower child card too.
  - *Detail:* mounted with the board's real CSS at 80 columns, section open, with a
    long branch name with no place to break and a long target. For every parent and
    child sentence the whole text is on the rendered lines, up to its last word. The
    same row with the `meta-ro` class must fail this check.
- `test_integration_final_merge.sh`, on the real workflow states:
  - `t_recovery`: after the session that died **with** the target moved (t110), and after
    the merge that never happened (t111), the parent's `ait ls -v` row and its
    archived child's text read "not confirmed". After `reconcile`, `promoted` gives
    "landed" and no child marker; `cleared` gives the not-landed texts again.
  - `t_state`: with the folded child file present (`READY`), the row reads "awaiting
    final merge"; with the Done, not archived child it reads "not landed".
- `test_task_info_integration.py`: loose, archived and bundled children; a bundled
  child's text disappears after the parent lands, with the bundle untouched. Dialogs,
  with a long branch name and a long title:
  - *Regular `TaskDetailDialog`*, mounted at 40x16 and 40x20: by scrolling, the whole
    explanation, the last line of the task body and, after `p`, the last line of the
    plan all become visible on screen rows above the footer. After `p` back, the body
    again. Checked on what is painted, not on widget existence.
  - *Control:* the same check fails when the line is put into the meta widget.
  - *Narrow pick dialog* at 40x16: the line is readable by scrolling, the buttons stay
    where they are without it. *Wide dialogs:* the line is complete.
  - With no text, the widget tree of all three dialogs is the same as today.

**Existing tests:** `test_integration_*.sh`, `test_local_dep_parity.py`,
`test_dependency_unblock.sh`, `test_deps_unblock_batch.sh`,
`test_ls_boardcol_filter.sh`, `test_ls_unnumbered_task_file.sh`,
`test_skill_render_aitask_pick.sh`, then `bash tests/run_all_python_tests.sh`
(verdict from the last line). `shellcheck` on both shell files.

**By hand:** a scratch project with the preview on, holding one family with an open
child and one awaiting its merge. Look at `ait ls -v`, the board and the board
detail of an archived child.

## Out of scope

- Website docs (t2510_10). The pick skill's description of the `-v` row belongs to
  t2510_9, when the segment can first appear; the Final Implementation Notes will
  say so.
- Finished-pane wording in the monitor ("done", "archived"): it describes the
  agent's run, not where the code is.

Then Step 9 (Post-Implementation) of the task workflow: commit by path, archive,
push the task data.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-30)
- **Requested by user:** three concerns about Go files under `goengines/internal/testmap/deps/`.
- **Changes made:** none. This task has no Go change; the code they describe is
  uncommitted work in the `aitasks_go` repository, whose task owns it.

### Change Request 2 (2026-12-30)
- **Requested by user:** five concerns about the display, all confirmed by reproduction.
- **Changes made:**
  1. Two active files with one parent id, one of them with integration fields: every
     direct display of either file and of their children says
     `unknown (duplicate_parent)`. Wholly undeclared duplicates stay silent.
  2. `name_ok` refuses `HEAD` and a trailing line break, and `LANDING_RE` is matched in
     full. The rule now agrees with `git check-ref-format --branch` for names of the
     allowed characters. The shell classifier already gave the same answers through
     git. `holds_dependents` now holds the dependents of such a parent.
  3. A dangling link as the parent file is `unknown (io_error)`; a file that is gone
     stays silent.
  4. `integration_state.Reads` replaces the `parents` dict: one listing or one render
     lists the task directory once and reads each parent file once. The board's cards
     share one per refresh, a By-Trail column has its own, details always read afresh.
  5. The regular `TaskDetailDialog` keeps title and meta inside its scroll when it is
     opened in a pane of fewer than 24 rows, like the narrow pick dialog. The
     arrangement is chosen when the dialog opens.
- **Files affected:** `lib/integration_state.py`, `board/board_task_manager.py`,
  `board/board_widgets.py`, `board/board_trail_view.py`, `board/aitask_board.py`,
  `monitor/monitor_shared.py`, and the four test files of this task.

### Change Request 3 (2026-12-30)
- **Requested by user:** three concerns, all confirmed.
- **Changes made:**
  1. Branch combinations that `resolve_mode` refuses (`alias:branch_is_base`,
     `alias:branch_is_target`, `reserved:data_branch`) are shown as unknown with the
     resolver's reason, for the parent and its children, whatever the landing record
     says. The check is in the display only (`_display_state`): the classifier and
     the resolver's messages do not change. `t_state` in
     `test_integration_final_merge.sh` compares both sides.
  2. `refresh_column` and `refresh_columns` start a new `Reads` too, one per
     operation. With `refresh_board` these are all routes that recompose cards.
  3. The regular `TaskDetailDialog` always keeps title and meta inside its scroll;
     `SMALL_PANE_ROWS` is gone. This replaces item 5 of Change Request 2. Cost: they
     scroll out of view on large screens too. Both pick dialogs are unchanged.
- **Files affected:** `lib/integration_state.py`, `board/aitask_board.py`,
  `board/board_task_manager.py`, `monitor/monitor_shared.py`, and the five test files, and
  `tests/test_pick_frozen_drop.py`, whose toggle test expected the body to be the only
  thing in the regular dialog's scroll.

### Change Request 4 (2026-12-30)
- **Requested by user:** the scan reads active children of a declared parent more than
  once (seven reads for three finished children); reuse the contents if measurements
  justify it.
- **Changes made:** none. The count is right, but reuse saves nothing measurable: with
  8 KB task files, 3 children 0.98 ms against 0.90 ms, 20 children 4.11 ms against
  4.11 ms, 10 declared parents with 20 finished children each 42 ms against 43 ms. The
  reads come from the page cache. Only children of declared parents are affected.
- **Files affected:** none.

## Final Implementation Notes
- **Actual work done:** `ait ls -v`, the board (Kanban, child, In-Flight, By-Trail and
  archived ghost cards, task details) and the task dialogs of the monitor and the
  minimonitor say where an integration branch stands. All words come from
  `integration_state.shown()`. Everything is off without `AIT_INTEGRATION_PREVIEW=1` and
  in legacy mode. No surface runs git per row.
- **Deviations from plan:**
  - `Status:` stays `Ready` in `ait ls -v` for a parent that awaits its final merge; the
    words are in the Integration segment. Picking that parent starts the merge, and the
    pick and sitrep filters need `Status: Ready`.
  - The scan reads every child file, so a child that carries the fields itself shows
    `unknown (declared_on_child)` in the listing too. A file that cannot be decoded and
    does not mention integration says nothing.
  - Added in review: `Reads`, `_display_state`, the stricter branch-name rule, and the
    regular task dialog with its title and meta inside the scroll (see Post-Review
    Changes).
- **Files added during implementation:** `tests/test_pick_frozen_drop.py`
- **Issues encountered:** tests build `TaskManager` with `__new__`, so a new attribute
  that cards read needs a class-level default. `TaskDetailScreen._build_tracking_fields`
  must read only its arguments; the caller passes the integration state in.
- **Key decisions:** an `intent` record claims neither outcome. A finished child's text
  speaks only of its parent's merge, because it may have landed before the parent
  declared its branch. The resolver's refusals are repeated in the display only, so the
  classifier's answers and the resolver's messages stay as they were.
- **Measured:** the scan takes 0.11-0.13 s here (about 900 files), and `ait ls -v 5`
  18.7 s with the preview off against 18.95 s on (the command was that slow before). 100
  archived children of one parent on the board: under 1 ms with shared reads, 37 ms
  without.
- **Tests:** full Python suite on the final code: 16797 passed, 1 failed (the dialog
  toggle test above, updated and rerun since). All integration and listing shell tests
  pass.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:**
  - `tests/test_workflow_phase_standalone.sh:154 — the guard expects five agent_key_from_pane(pane.current_command call sites in monitor_core.py and finds four, so it fails at HEAD; existing tasks t2296 and t2341 already cover this test file`
- **Notes for sibling tasks:**
  - t2510_9 removes the preview gate in two places: `preview_enabled()` in
    `lib/integration_state.py` and the `AIT_INTEGRATION_PREVIEW` check in
    `aitask_ls.sh`. The pick skill's description of an `ait ls -v` row should then
    mention the Integration segment.
  - `holds_dependents()` still releases the dependents of a parent whose `landed` record
    sits on branches the resolver refuses (an alias, or `aitask-data`), while the
    display says unknown. Not changed here: this task leaves dependency enforcement
    alone, apart from malformed branch names, which now hold.
  - t2510_10 owns the user documentation of the new words.
  - A new card kind yields `TaskCard._integration_label()`. A new partial refresh of the
    board must renew `manager.integration_reads`, as `refresh_column` does.
