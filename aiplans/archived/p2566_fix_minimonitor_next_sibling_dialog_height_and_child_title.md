---
Task: t2566_fix_minimonitor_next_sibling_dialog_height_and_child_title.md
Base branch: main
Output branch: main
---

# t2566 — Narrow Pick Next Sibling dialog height + child-number title leak

## Context

In minimonitor (40x61), the **Pick Next Sibling** dialog (`n` on a finished
child) renders as a 54-row box with about 40 blank rows. Its Current line reads
`t2554_1: 1 comment guidance`.

1. **Height (regression from t2528).** `NextSiblingDialog.narrow #next-sib-dialog`
   is pinned at `height: 90%` so the `1fr` body works. On a tall pane the dialog
   is therefore mostly blank. The wide variant (`height: auto`) is unaffected.
2. **Title (pre-existing).** `TaskInfoCache._resolve` and
   `TaskInfoCache._unreadable_info` (`.aitask-scripts/monitor/monitor_core.py`)
   derive a heading-less title with `stem.split("_", 1)`, which keeps the child
   number (`1 comment guidance`). `lib/task_siblings._title` uses
   `split("_", 2)`, so the Suggested line was right and the Current line was
   wrong. Every `TaskInfo.title` consumer is affected: the agent list, the kill
   dialog, the detail dialog and this dialog.

**Decision (user):** `TaskPickConfirmDialog` keeps its fixed `height: 90%`. It
does show the same blank layout for short content (probe: 54 rows for a
one-line body at 40x61, and 45 at 120x50). But it is a task/plan document viewer
with a `p` toggle, and content-sizing it would resize the dialog on every
toggle. Its base `TaskDetailDialog` is also fixed (85%). Add a CSS comment
saying so, so the next reader does not "fix" it.

## Measured (headless probe, real dialog; dialog / body / dock rows)

| pane  | content        | now (90%)  | proposed   |
|-------|----------------|------------|------------|
| 40x61 | short, plain   | 54 / 45 / 5 | 13 / 4 / 5 |
| 40x61 | short, frozen  | 54 / 43 / 7 | 19 / 8 / 7 |
| 40x61 | long, frozen   | 54 / 43 / 7 | 26 / 15 / 7 |
| 40x20 | short, frozen  | 18 / 7 / 7  | 18 / 7 / 7 |
| 40x16 | long, frozen   | 14 / 3 / 7  | 14 / 3 / 7 |

Buttons and the checkbox are inside the dialog at every supported size
(16, 20 and 61 rows; t2528's `NarrowFitTests` covers 16, 20 and 50). Below 16
rows (40x12) the body and dock already overlap today. That is outside t2528's
range and not changed by this task.

## Implementation

### 1. Shared stem-title helper — `.aitask-scripts/lib/task_siblings.py`

Add a public function next to `_title`:

```python
def title_from_stem(stem: str, task_id: str) -> str:
    """The filename-derived title of a task with no ``# `` heading.

    Strips the task's own ``t<task_id>_`` prefix and reads underscores as
    spaces: ``t42_fix_login`` (``42``) -> ``fix login``,
    ``t2554_1_comment_guidance`` (``2554_1``) -> ``comment guidance``. Keyed on
    the id rather than a pattern guess, so a parent whose name starts with
    digits (``t42_2_step_plan``) keeps them. A stem without the prefix is
    returned unchanged.
    """
    prefix = f"t{task_id}_"
    if stem.startswith(prefix) and len(stem) > len(prefix):
        return stem[len(prefix):].replace("_", " ")
    return stem
```

Change `_title(body, stem)` to `_title(body, stem, task_id)`, and replace its two
fallback lines (`parts = stem.split("_", 2)` …) with
`return title_from_stem(stem, task_id)`. Leave the heading loop byte-identical,
because t1329 owns it. `_row` passes its `task_id`. Child stems behave as before
(`t5_2_stem_title_here` -> `stem title here`, pinned by
`tests/test_monitor_sibling_characterization.py`).

### 2. Use it in `.aitask-scripts/monitor/monitor_core.py`

`task_siblings` is already imported there.
- `_resolve` (≈ line 7466): replace the `stem.split("_", 1)` fallback with
  `title = task_siblings.title_from_stem(task_path.stem, task_id)`. Do not touch
  the heading loop above it (t1329's scope).
- `_unreadable_info` (≈ line 7354): same replacement,
  `title = task_siblings.title_from_stem(task_path.stem, task_id)`.

### 3. CSS — `.aitask-scripts/monitor/monitor_shared.py`

`NextSiblingDialog.DEFAULT_CSS`:
```css
NextSiblingDialog.narrow #next-sib-dialog {
    width: 90%; min-width: 30; height: auto; max-height: 90%;
    border-title-color: $warning; border-title-style: bold;
}
NextSiblingDialog.narrow #next-sib-body { height: auto; max-height: 100%; min-height: 3; }
```
Rewrite the t2528 comment above it to describe the content-sized dialog, capped
at 90%. The dialog grows to fit its body and docked controls. Only when the cap
binds does the body scroll give up rows first, so the docked status line, drop
box and buttons stay inside on a short pane. A fixed 90% height left a tall pane
mostly blank. Keep the existing notes on the single docked wrapper.

`TaskPickConfirmDialog.DEFAULT_CSS`: extend the comment on
`TaskPickConfirmDialog #task-detail-dialog { height: 90%; }`. The fixed height
is intentional, unlike `NextSiblingDialog.narrow`. This is a document viewer
whose `p` toggle swaps task and plan, a content-sized dialog would resize on
every toggle, and the base `TaskDetailDialog` is fixed as well. No rule changes.

### 4. Tests

**a. Geometry: `tests/test_monitor_sibling_row_render.py`**, new class
`NarrowSiblingDialogHeightTests` with a host like `_DialogHost` that can pass
`current_frozen_label` / `frozen_badge`:
- 40x61, short titles, plain and frozen: `#next-sib-dialog` region height `< 25`.
  This is the tall-pane regression.
- 40x16 and 40x20, plain and frozen: every `Button` / `Checkbox` region lies
  inside the `#next-sib-dialog` region, and the body and dock do not overlap.
- **Pre-fix control:** write the tests first and run them against the
  unchanged CSS. The tall-pane test must FAIL (dialog = 54) and the fit tests
  must pass. Then apply step 3 and run again: all pass.

**b. Title: new `tests/test_task_info_title_fallback.py`** (real `TaskInfoCache`
over a temp tree, as in `tests/test_task_info_cache_followup_kind.py`):
- heading-less child `aitasks/t700/t700_1_comment_guidance.md` ->
  `get_task_info("700_1").title == "comment guidance"`;
- heading-less parent `aitasks/t42_fix_login.md` -> `"fix login"`;
- parent whose name starts with digits, `t43_2_step_plan.md` -> `"2 step plan"`;
- a child file with no frontmatter (the Unreadable sentinel) -> title has no
  child number;
- a file with a `# Heading` still uses the heading;
- unit checks of `task_siblings.title_from_stem`, including the
  no-prefix -> unchanged case.
- Pre-fix control: the child and Unreadable cases fail against the unchanged
  `monitor_core.py`.

### Post-phase (risk mitigations)

- **note_t1329** — send t1329 an advisory note with
  `./ait note 1329 --from 2566 --file -`. It says that the filename fallback
  lines after both heading scans (`TaskInfoCache._resolve` and
  `lib/task_siblings._title`) now call `task_siblings.title_from_stem`, and
  that `_title` takes a `task_id` argument. Its heading-scan fix should keep
  those calls and only change the loops. Line numbers cited in its body have
  shifted. Send it after the Step 8 commit, so the SHA the note records
  includes the change.

## Verification

```bash
python3 tests/test_monitor_sibling_row_render.py
python3 tests/test_task_info_title_fallback.py
python3 tests/test_pick_frozen_drop.py              # t2528 NarrowFitTests unchanged
python3 tests/test_monitor_sibling_characterization.py
python3 tests/test_task_info_cache_archived.py
python3 tests/test_task_info_cache_followup_kind.py
python3 tests/test_monitor_unreadable_current_task.py
python3 tests/test_monitor_markup_literal_sinks.py
bash tests/test_no_lib_to_tui_import.sh
```
(Use the aitasks venv Python, `~/.aitask/venv/bin/python`, which has Textual.)
Manual check: in minimonitor at full height, press `n` on a finished child. The
dialog is about 13 rows, and the Current line reads `t<P>_<N>: <title>` with no
child number.

Step 9 (Post-Implementation): current-branch workflow. Commit code and plan
separately, then archive via the task-workflow Step 9.

## Risk

### Code-health risk: low
- The narrow sibling dialog's sizing changes from fixed to content-sized, which could regress t2528's guarantee that buttons stay inside the dialog on short panes · severity: low · → mitigation: covered in-plan by the new geometry tests plus t2528's unchanged `NarrowFitTests` (16/20/50 rows), no separate mitigation
- Adjacent-line edits to the same blocks t1329 changes (the heading scans in `_resolve` and `task_siblings._title`) could cause a merge conflict, or t1329 could re-introduce the old fallback · severity: low · → mitigation: inline post-phase note_t1329

### Goal-achievement risk: low
None identified.

### Planned mitigations
- timing: post-phase | name: note_t1329 | type: chore | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: adjacent-line overlap with t1329's heading-scan fix | desc: After the commit, send t1329 an advisory note: the filename fallback now calls task_siblings.title_from_stem, _title takes task_id, and line numbers have shifted

## Final Implementation Notes
- **Actual work done:** As planned. `lib/task_siblings.py` gained the public `title_from_stem(stem, task_id)`; `_title` now takes `task_id` and calls it (heading loop untouched). `monitor/monitor_core.py` uses it in both `TaskInfoCache._resolve` and `TaskInfoCache._unreadable_info`. `NextSiblingDialog.narrow` is now `height: auto; max-height: 90%` with a body of `height: auto; max-height: 100%; min-height: 3`, and its CSS comment explains the content-sized, capped model and why the height must not be pinned. `TaskPickConfirmDialog` CSS is unchanged; its comment says why its fixed height is deliberate.
- **Deviations from plan:** None in code. During the first Step 8 pass the documentation round's `--mark-presented` step was skipped before the approval prompt, so the commit check returned `SCOPE:never_presented` and nothing was committed. The scope was then recorded and the approval prompt re-issued.
- **Issues encountered:** None in the change itself. Pre-fix controls behaved as designed: the tall-pane test failed at 54 rows (plain and frozen), the short-pane fit test passed, and the title tests failed with `1 comment guidance` and `3 broken task`. All pass after the fix, as do `test_pick_frozen_drop.py` (t2528 NarrowFitTests), the sibling characterization tests, the three TaskInfoCache test files, `test_monitor_unreadable_current_task.py` and `test_monitor_markup_literal_sinks.py`.
- **Key decisions:** Strip the title prefix by the task's own id rather than by a regex guess, so a parent name that starts with digits (`t43_2_step_plan`) keeps them. `TaskPickConfirmDialog` stays fixed-height (user decision): it is a task/plan viewer with a `p` toggle.
- **Documentation review:** No documentation changed. Three uncommitted sitrep pages from another session (`aidocs/framework/sitrep.md`, `website/content/docs/skills/aitask-sitrep.md`, `website/content/docs/workflows/sitrep.md`) were excluded at the user's choice.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/shadow_approval.py:71 — lib/ module builds a path into the monitor TUI package (MONITOR_DIR = os.path.join(SCRIPTS_DIR, "monitor")), so tests/test_no_lib_to_tui_import.sh fails with a layer-inversion finding; unrelated to t2566 (last touched by t2419)`
  - Below 16 rows (40x12) the narrow sibling dialog's body and dock overlap, both before and after this change. That is outside t2528's supported range, so it is noted here rather than listed as a defect.
