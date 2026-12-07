---
Task: t2439_fix_board_defects_found_in_docs_audit.md
Base branch: main
Output branch: main
---

# Plan: Fix board defects found in the docs audit (t2439)

## Context

The t2258_15 board-docs audit checked the board reference claim by claim against
the code and found five defects. The docs currently describe the buggy behaviour
(warnings, exceptions), so each fix also removes or corrects the matching doc
sentence. Work on the current branch (profile `fast`).

## Steps

### 1. Palette "Sync with Remote" always syncs — `.aitask-scripts/board/aitask_board.py`

Problem: palette entry (`_COMMANDS`, ~:1939) calls `action_sync_remote`, which on a
focused In-Flight card records a human-gate sign-off (`_record_focused_human_gate("pass")`)
with no confirmation. The palette dismisses before running the command, so focus
is back on the card.

Fix: split the sync body out of the key handler.
- New `action_sync_with_remote(self)`: the current body minus the In-Flight branch
  (`_modal_is_active()` guard, push `LoadingOverlay`, `_run_sync(...)`).
- `action_sync_remote` (bound to `s`, binding unchanged so keymaps/shortcut editor
  and By-Trail tests are untouched): **keeps its own `_modal_is_active()` guard
  first** (unchanged ordering: a modal rejects the action before the focused card
  is even looked at), then the In-Flight sign-off branch, then
  `self.action_sync_with_remote()`. The palette path keeps its independent guard
  inside `action_sync_with_remote` (the second check on the key path is a no-op).
- `_COMMANDS`: `("Sync with Remote", "action_sync_with_remote", ...)`.
- Comment on the palette entry explaining why it does not use the `s` action
  (same reasoning as the existing "palette calls action_* directly" comment at ~:4378).

### 2. Multi-entry Verifies picker removes from `verifies` — `.aitask-scripts/board/board_detail_screen.py`

Problem: `VerifiesField._open_verify` (:270-289) reuses `DependencyPickerScreen`, whose
`DepPickerItem._ask_remove_dep` always calls `_remove_dep_from_task` (edits `depends`).

Fix: parameterize the picker rather than duplicating it.
- `DependencyPickerScreen.__init__(..., remove_fn=None, title="Select dependency to open:")`;
  stores both, uses `title` for the Label, passes `remove_fn` to each `DepPickerItem`.
- `DepPickerItem.__init__(..., remove_fn=None)`; `_ask_remove_dep` calls
  `(self.remove_fn or _remove_dep_from_task)(self.owner_task, self.dep_num)`.
  (Resolve the default at call time: `_remove_dep_from_task` is defined earlier in
  the module, so either works; call-time keeps test monkeypatching of the module
  function effective.)
- `VerifiesField._open_verify`: pass `remove_fn=_remove_verify_from_task,
  title="Select verified task to open:"`. `_remove_verify_from_task` is defined
  after the class but is resolved at call time — fine.
- Dependency callers (`DependsField._open_dep`, `:215`) keep the default remover.

**Read-only details never remove.** Neither field checks read-only today, yet an
archived task's detail opens with `read_only=True` (`open_task_detail` defaults it
from `task.archived`), and `Task.load()` + `save_with_timestamp()` on an archived
task can rewrite archived metadata or create a loose file. Wiring the verifies
remover into the multi-entry picker would extend that to a new path, so close it
in the same change, for both fields (same mechanism, one flag):
- `DependsField` / `VerifiesField` take `read_only: bool = False`;
  `TaskDetailScreen._build_relations_fields` (~:1647, :1666) passes
  `read_only=self.read_only`.
- Single missing entry + read-only → `self.app.notify(f"{label} not found",
  severity="warning")` instead of `RemoveDepConfirmScreen`.
- Multi-entry picker: `DependencyPickerScreen(..., read_only=...)` →
  `DepPickerItem(read_only=...)`; on a not-found item, read-only notifies the same
  way; valid entries still navigate (`replace_screen_with_detail`) as now.

**Pending CycleField edits block removal.** Removal writes immediately and then
`_reload_detail_screen` replaces the detail screen, silently dropping unsaved
priority/effort/status/type edits. `TaskDetailScreen.has_unsaved_edits()`
(~:1915) exists for exactly this (its docstring names immediate-write fields);
`FollowupKindField` already consults it. Reuse it:
- The fields capture their owning detail screen when they open a removal
  (`self.screen` for the single-entry path; passed as `detail_screen=` into
  `DependencyPickerScreen` → `DepPickerItem` for the picker, since the picker is
  itself the active screen there).
- Helper `_removal_blocked(app, detail_screen) -> bool`: if
  `getattr(detail_screen, "has_unsaved_edits", None)` returns True, notify
  "Save your pending changes first, or close and reopen Task Detail to discard
  them — removing an entry writes immediately and reloads this screen."
  (severity warning) and return True. Checked before pushing
  `RemoveDepConfirmScreen`, on both the Depends and Verifies paths.
  Deliberately **not** "revert": Task Detail's **Revert** runs `git checkout` on
  the file (discarding unrelated unstaged changes on disk) and can be disabled
  when the only changes are pending in the form. (`FollowupKindField`'s existing
  "save or revert" wording has the same flaw — out of scope here; report it as a
  follow-up candidate at Step 8 rather than widening this task.)

### 3. Status scan sees files in untracked dirs — `.aitask-scripts/board/board_task_manager.py:779`

Add `--untracked-files=all` to the porcelain call:
`[*_task_git_cmd(), "status", "--porcelain", "--untracked-files=all", "--", "aitasks/"]`.
Without it git collapses a new directory to `?? aitasks/t130/` (no `.md` suffix → skipped).
The commit path (`commit_task_paths`) already stages untracked task files (t1702),
so `c` then works. Cost: the scan is path-limited to `aitasks/`; listing individual
files there is negligible.

### 4. Comment fix — `aitask_board.py` ~:2731-2735

"(there `r` is the refresh launch)" → "(there `R` is the agent refresh launch)"
(`board_trail_screen.py:120`: `R` = `trail_refresh_agent`; `r` is the local refresh).

### 5. Drop internal id from user-facing messages — `aitask_board.py` :4384, :5688

- :4384 → `"Select tasks, or a column, to move — moving a whole group as a block is not implemented yet."`
- :5688 → `f"Moving the group '{...}' as a block is not implemented yet."`
(Code comments referencing t1243_11 stay — they are developer-facing.)

### 6. Docs — `website/content/docs/tuis/board/`

- `how-to.md:265` step 1: drop "and the palette's **Sync with Remote**" from the
  In-Flight exception; say the palette's **Sync with Remote** always syncs. E.g.:
  "…; on a focused In-Flight card **s** signs off a gate instead, so use the
  palette's **Sync with Remote**, or switch to another view (for example **a**), to sync."
- `reference.md:554`: replace the "palette … records a sign-off too" sentence with
  "The command palette's **Sync with Remote** always syncs, also on a focused In-Flight card."
- `reference.md:773`: drop ` (t1243_11)` from the quoted message.
- `reference.md:907` (Verifies row): the not-found removal now also applies in the
  picker: "When an entry cannot be found, `Enter` on it (directly for a single
  entry, or in the picker) offers to remove it from `verifies`; in a read-only
  (archived) detail it only reports that the task was not found. While you have
  unsaved edits in the form, removal waits: save them first, or close and reopen
  Task Detail to discard them." Same read-only and pending-edit notes on the
  Depends row, wording kept parallel.
- `reference.md:951` (Modified tasks): drop the "except a new task file inside a
  directory git does not track yet…" clause.
- `reference.md:955` (Revert): the example relied on that exception. Rewrite the
  example: Revert fails when git does not track the task file yet (a new task file
  is marked modified, so Revert is enabled, but there is no committed version to
  restore). Verify against the revert code (`git checkout`/`restore` on an
  untracked file) before wording it.
- Read `aidocs/framework/documentation_conventions.md` constraints (current-state only).
- Run `python3 website/check_links.py --build` (from `website/`).

### 7. Tests — new `tests/test_board_audit_defect_fixes.py`

Use `tests/lib/board_fixture.py` (`FixtureBoardTestBase`, branch-mode git fixture).
- **Palette sync (unit, no Pilot):** look up the "Sync with Remote" attr in
  `KanbanCommandProvider._COMMANDS`; call `getattr(KanbanApp, attr)` on a stub
  `self` (SimpleNamespace with `_modal_is_active=lambda: False`,
  `base_filter="inflight"`, `_focused_card` returning
  `object.__new__(InFlightTaskCard)`, recorders for `_record_focused_human_gate`,
  `push_screen`, `_run_sync`, and `action_sync_with_remote` bound to the stub).
  Assert `_run_sync` called and no gate recorded. Control in the same file:
  `action_sync_remote` with the same stub records `"pass"` and does not sync
  (the `s` key behaviour is preserved). **Modal-active cases:** with
  `_modal_is_active=lambda: True` and an In-Flight card focused, both
  `action_sync_remote` and the palette action record no gate, push nothing and
  do not sync. Pre-fix the palette attr was `action_sync_remote` → the first
  test fails (red proof).
- **Verifies picker (Pilot, real editable detail screen):** take a loaded fixture
  task as owner, set `verifies: [<real id>, 99999]` and `depends: [99999]`, save;
  boot `KanbanApp`, `app.open_task_detail(owner)`, find the detail's
  `VerifiesField` and open it (`_open_verify()`); assert a
  `DependencyPickerScreen` with the verifies title; focus the `DepPickerItem`
  with `dep_task is None`, press enter, confirm in `RemoveDepConfirmScreen`;
  let the real `_reload_detail_screen` run (no stub). Reload owner from disk:
  `verifies` lost 99999, `depends` still `[99999]`; the active screen is a fresh
  detail of the owner. Restore the task file in cleanup.
- **Pending edit blocks removal (Pilot):** same editable detail; change a
  CycleField (post `CycleField.Changed` / set `_current_values["priority"]` via
  the field's own cycle so `has_unsaved_edits()` is True); press enter on the
  not-found Verifies picker item and on a single-entry not-found Depends → no
  confirm screen, warning notified, file bytes unchanged, the detail screen is
  the same instance and still has the pending edit.
- **Read-only archived detail (Pilot, real archived task):** write
  `aitasks/archived/t9991_<name>.md` (status Done, `verifies: [<real id>, 99998, 99999]`,
  `depends: [99998]`) into the fixture tree; resolve it with
  `manager.find_task_including_archived("9991")`, open it with
  `app.open_task_detail(task)` (read-only from `task.archived`). From the actual
  detail screen's `VerifiesField`: open the picker, press enter on a not-found
  item → no `RemoveDepConfirmScreen`, a warning is notified, the archived file's
  bytes are unchanged and no loose file appears; press enter on the valid item →
  its detail opens. Same not-found check for the `DependsField` single entry.
  Cleanup removes the archived file.
- **Git status + child commit (real git, board action):** in the fixture tree
  create a parent's first child in an untracked directory
  (`aitasks/t<parent>/t<parent>_1_new.md`, parent a fixture task). Assert
  `make_task_manager().refresh_git_status()` lists it; then boot `KanbanApp`,
  assert `app.manager.is_modified(<loaded child>)`, focus the child's card
  (expand the parent's children the way the existing child-card tests do — find
  the helper at implementation time) and press `c`: the commit dialog opens
  listing that child file. Don't confirm the commit (the scoped-commit staging of
  an untracked file is already covered). Cleanup removes the directory.
  Pre-fix: not modified, `c` hidden/disabled.
- **Messages:** extract the backtick-quoted message from the reference.md row
  ("a group header focused") and assert it contains no task id and that its text
  appears in `aitask_board.py` source (adjacent string literals joined) — a small
  doc↔code drift guard for the user-facing refusal.

Run the new file plus affected existing suites:
`tests/test_board_move_command.py`, `tests/test_board_detail_nested_actions.py`,
`tests/test_board_detail_screen.py`, `tests/test_board_bytrail_view.py`,
`tests/test_board_render_scoping.py`, `tests/test_board_refresh_degrade.py`,
`tests/test_board_reference_doc_literals.py`, `tests/test_board_footer_visibility.py`
(via `python3 -m pytest <files>` or `bash tests/run_all_python_tests.sh --test-dir`).
**Red proof:** write the new test file first and run it against the unmodified
code — the palette, Verifies-picker, git-status and message tests must fail —
then apply steps 1-5 and rerun to green. (No stash/restore of shared files.)

## Verification

- New test file passes; listed existing board suites pass.
- `shellcheck` not needed (no shell changes).
- `cd website && python3 check_links.py --build` passes.
- Manual sanity: none required beyond tests (TUI behaviour covered by Pilot/unit tests).

## Step 9 (Post-Implementation)

Standard commit (`bug: Fix board defects found in the docs audit (t2439)`),
plan finalization, archival via the workflow's Step 9.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
