---
Task: t2523_five_level_task_priority.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2523 — Five-level task priority

## Context

Task `priority` has three values, which leaves no room to tell "edge case worth
doing some day" from "matters for work in flight". The user decided
(2026-12-14) to widen **priority only** to five levels:
`low`, `medium-low`, `medium`, `medium-high`, `high`.

- Existing names stay valid, so no task file is migrated.
- `effort`, `risk_code_health` and `risk_goal_achievement` keep three levels.
- How priority is chosen at creation does not change: defaults stay `medium`,
  and the review severity→priority mapping stays 3→3.

Today priority shares one enum with effort and risk (`TASK_LEVELS` in
`lib/task_utils.sh`, `LEVELS` in `lib/task_levels.py`), so priority needs its
own enum. Every consumer that sorts, colours, shortens or validates priority
must place the two new values between their neighbours.

Checked and found not affected:
- Shadow-concern priority (`monitor/concern_*.py`, `_CONCERN_BADGE`): a
  different field, which stays at three levels.
- The applink router: passes the value through unchanged.
- The `aitasks_mobile` sibling repo: its only `priority` is endpoint ordering,
  so no note or cross-repo task is needed.
- Go engines and stats: do not read task priority.

## Implementation

### 1. Priority enum (bash + Python mirror)
- `.aitask-scripts/lib/task_utils.sh`, next to `TASK_LEVELS`:
  - `TASK_PRIORITY_LEVELS="high medium-high medium medium-low low"` (descending).
  - `is_valid_task_priority()`.
  - `task_priority_lines()` (descending) and `task_priority_lines_asc()`.
  - Update the `TASK_LEVELS` comment: it now serves effort and the two risk
    fields only.
- `.aitask-scripts/lib/task_levels.py`:
  - `PRIORITY_LEVELS`, `PRIORITY_LEVELS_ASCENDING`, `is_valid_priority()`.
  - `PRIORITY_RANK = {lvl: i for i, lvl in enumerate(PRIORITY_LEVELS_ASCENDING)}`
    (low=0 … high=4).
  - Update the docstring.

### 2. Validators: accept all five for priority, keep three elsewhere
- `aitask_create.sh:2382` and `aitask_update.sh:1997`: switch to
  `is_valid_task_priority`, with the message "must be high, medium-high, medium,
  medium-low, or low". Effort and risk keep `is_valid_task_level`.
- `chatlink/relay.py:53`: add `PAYLOAD_PRIORITIES` (five values) and use it for
  `self.priority`. Effort keeps `PAYLOAD_LEVELS`. `relay.py` must stay
  stdlib-only, so the tuple stays a local copy and a test pins it to
  `task_levels.PRIORITY_LEVELS`.
- `chatlink/relay_payload.py:49`: set `choices=PAYLOAD_PRIORITIES` (imported
  from `chatlink.relay`) and update the usage line at :22.
- `aitask_relay_payload.sh:13`: update the usage text.
- Trail schema: widen the `priority` enum at line 400 of both
  `.aitask-scripts/lib/implementation_trail.schema.json` and
  `aidocs/implementation_trail.schema.json`, keeping them byte-identical.
  `effort` stays at three.

### 3. Orderers
- `aitask_ls.sh:536-541`: renumber the scores to high=1, medium-high=2,
  medium=3, medium-low=4, low=5, with display text `Medium-High` / `Medium-Low`.
  Unknown and absent values keep defaulting to Medium, which is now
  `p_score=3` at :472 and :717. Update the help text at :35 and :79.
- `lib/roadmap_policy.py:81`: set `PRIORITY_BAND = dict(task_levels.PRIORITY_RANK)`
  (import `task_levels`, which already sits on the lib path). An unknown value
  keeps falling back to 0. Update the docstring at :79.

### 4. Display
- `board/board_widgets.py:472`, `_priority_border_color`: high `red`,
  medium-high `darkorange`, medium `yellow`, medium-low `darkkhaki`, else
  `gray`.
- `sitrep_tui/sitrep_tui_model.py:589`, `_LEVEL_SHORT`: add `medium-high` →
  `mhi` and `medium-low` → `mlo`. The widest cell is `mhi/med`, which still
  fits `PRI_EFF_W = 7`; update the comment at :540.
- Pass-through displays (monitor, codebrowser, trail view, detail read-only)
  need no change.

### 5. Pickers
- `aitask_create.sh:1292` and `aitask_update.sh:1417`: switch the priority
  pickers to `task_priority_lines`. The risk and effort pickers keep the
  3-level emitters.
- `aitask_issue_import.sh:1148` and `aitask_pr_import.sh:1222`:
  `printf "medium\nmedium-high\nhigh\nmedium-low\nlow"`, keeping medium first
  (it is the default). Update the help text at :1341 and :1416, and the help
  in create/update at :97, :179 and :182.
- `board/board_detail_screen.py:1921`: `CycleField("Priority",
  list(PRIORITY_LEVELS_ASCENDING), …)`. Effort keeps `LEVELS_ASCENDING`.
- **Keep the selected value visible at narrow widths** (board `CycleField`,
  `board_detail_screen.py:66`). The row is `height: 1`, and the five-option
  priority row is about 73 cells against about 51 content cells at 80 columns,
  so `medium-high` and `high` are cut off even when selected. The Type row is
  already cut off today.
  - **Opt-in, Priority only.** Add a constructor keyword
    `CycleField(..., adaptive=False)` and pass `adaptive=True` only for
    `#cf_priority`.
    - Effort, Status, Type and every board settings dialog field keep the
      current full row and click behaviour, byte for byte.
    - The Type row's existing clipping is not changed here. It is offered as a
      follow-up suggestion.
  - **One segment list drives rendering, measuring and clicks.** Add a pure
    `_layout(width) -> list[Segment]`, where each `Segment` has `text`, `markup`
    and `target`, and `target` is one of `None` (inert), `prev`, `next` or
    `opt:<i>`.
    - `render()` joins the segment markup.
    - The width of a layout is the sum of its segment text lengths, so the
      measurement equals the drawn width by construction. For example, the full
      five-option row is 73 cells and not just the 44 cells of padded options.
    - `_option_index_at(cx)` walks the same segments and returns the target of
      the segment under `cx`, or `None`.
  - **Layouts in precedence order.** `_layout` returns the first one whose
    width is ≤ the content width. Precedence is **value > arrows > label >
    counter**: the mouse controls outrank the label, so one click can never
    move the row into a layout with no mouse targets.
    1. **Full row** (today's text, every option is a target).
    2. **Label, arrows and counter**:
       `  Priority:  ◀ medium-high ▶  4/5` (35 cells).
    3. **Label and arrows**: `  Priority:  ◀ medium-high ▶` (28 cells).
    4. **Arrows and value**, no label: `◀ medium-high ▶`. This takes 15 cells
       for the longest value and fits the 24-cell content at 44 columns.
    5. **Value only**: `medium-high`. Keys still work.
    6. **Value truncated with `…`** to the width, as a last resort.
    - **Stability property.** At any width ≥ `max(len(opt)) + 4` (15 for
      priority), every selectable value gets a layout with both `prev` and
      `next` targets. Cycling by mouse therefore never strands the row without
      controls.
  - **Explicit click targets.** In the compact layouts only the ◀ cell
    (`prev`) and the ▶ cell (`next`) act. The label, the value, the counter and
    the padding are inert, so a click there changes nothing. The full row keeps
    today's targets.
  - **Width source.** Use `self.content_region.width` at render time.
    - `0` (not yet laid out, for example `render()` in a unit test) selects the
      full row, so existing render tests stay unchanged.
    - Call `refresh()` in `on_resize` and in `on_focus` / `on_blur`, because the
      focus style's thick left border takes a cell (52 → 51 at 80 columns).
  - This mirrors `profile_editor.CycleField`'s compact idea (`:477`), kept to
    one line because the board's CSS pins `CycleField { height: 1 }`. Its
    row-based click rule is deliberately **not** copied.
- **Board ordering is out of scope (decided with the user, 2026-12-14).** Cards
  keep their manual `boardidx` order (`board_task_manager.py:822`). The board
  shows priority by border colour and edits all five values. The task's
  acceptance line "board order the five values" is reworded to "board colours
  and edits all five". Update the task file's Acceptance after approval, in
  Step 7.

### 6. Producers: skills, procedures, docs
- **Task-format blocks** (`priority: low|medium-low|medium|medium-high|high`):
  - `seed/aitasks_agent_instructions.seed.md:12`
  - `AGENTS.md`, `.codex/instructions.md`, `.opencode/instructions.md`
  - `CLAUDE.md:213`, under the shared-file gate below.
- **CLAUDE.md shared-file gate.** Another session has uncommitted hunks in
  `CLAUDE.md` (the website/screenshots section).
  - Right before editing it, check `git diff CLAUDE.md`.
  - If only foreign hunks are still there, do **not** edit it. Leave the
    one-line change out of this commit and ask at review time: wait for their
    commit, or land it later.
  - If it is clean, edit and commit normally.
- **Claude Code skill sources:**
  - `.claude/skills/aitask-create/SKILL.md`:
    - Step 3a currently has 3 options, and AskUserQuestion allows at most 4.
      Change it to High / Medium-high / Medium / "Lower than medium", where the
      last option asks a second question: Medium-low / Low.
    - Update the value lists at :190 and :273.
  - `task-workflow/task-creation-batch.md:12`: the value list.
  - `aitask-explorechat/SKILL.md:112`: split it into priority (five values) and
    effort (three).
  - `aitask-trail/SKILL.md.j2:886-892`: the enum mention, if it names priority
    values.
  - The other skills only hard-code `medium` / `high`, which are still valid,
    so they are left as is.
- **Goldens and prerenders.**
  - Regenerate `tests/golden/procs/task-workflow/task-creation-batch-*.md`
    (pattern in `tests/test_skill_render_task_workflow.sh`).
  - Regenerate `tests/golden/skills/aitask-trail/*` if `.j2` changed.
  - Re-render the tracked headless prerenders of `task-creation-batch.md` with
    `aitask_skill_rerender.sh`.
  - Then run `./.aitask-scripts/aitask_skill_verify.sh`.
- **aidocs:** `aidocs/chat/qa_relay_protocol.md:226` (priority gets five values,
  effort keeps three), and `aidocs/framework/background_work_roadmap.md:70-83`
  (band values).
- **Website:**
  - `docs/development/task-format.md:36`.
  - `docs/commands/task-management.md:17,56,158,236`.
  - `docs/commands/issue-integration.md:25,46` and `docs/commands/pr-import.md:46`.
  - `docs/tuis/board/how-to.md:77`, `_index.md:37` and `reference.md:160-166,790`
    (the colour table gets five rows).
  - `docs/tuis/sitrep/reference.md:208` (`mhi` / `mlo`).
  - Then run `python3 check_links.py --build`.
- **Follow-up tasks** (CLAUDE.md rule) for porting the skill-text changes to
  Codex (`.agents/skills/`) and OpenCode (`.opencode/skills/`): suggested at
  the end, not created now.

### 7. Tests
- `tests/test_task_levels.sh`:
  - Keep the 3-level assertions.
  - Add: `is_valid_task_priority` accepts all five and rejects `med`,
    `Medium-High`, `medium_high` and `""`; `is_valid_task_level` still rejects
    `medium-low` and `medium-high`; the two emitter orders; the Python
    `PRIORITY_LEVELS` mirrors bash.
- Create/update batch, in a new test or an extension of an existing one:
  - Each of the five priorities is accepted by `aitask_create.sh --batch` and
    `aitask_update.sh --batch --priority`; `urgent` is refused.
  - `--effort medium-high` and `--risk-code-health medium-low` are refused.
- `tests/test_ls_display_and_filters.sh`: add `medium-high` and `medium-low`
  tasks and assert both the sort order (high > medium-high > medium >
  medium-low > low) and the `Priority: Medium-High` display.
- `tests/test_roadmap_policy.py`: `PRIORITY_BAND` ranks the five strictly, and
  two candidates that differ only in priority (`medium-high` vs `medium`)
  order correctly.
- `tests/test_sitrep_tui_actions.py`: `mhi/med` and `mlo/lo` cells stay within
  the width.
- Board colours: `_priority_border_color` returns a distinct colour for each of
  the five values.
- Board editor, checked on the **composited screen** and not on `render().plain`,
  which stays fully populated even when clipped:
  - Boot `KanbanApp` under `run_test(size=(80, 40))` and open the detail screen
    on a `medium` task.
  - Press `right` on `#cf_priority` twice and settle.
  - Read the composited strip of the row (the pattern already in
    `tests/test_board_detail_followup_kind.py:904-972`). Assert that
    `medium-high` and then `high` appear in it, and that saving writes
    `priority: high`.
  - Repeat at `(44, 40)`, a width the board detail tests already exercise,
    where the content is about 24 cells. Assert that the selected value is in
    the composited row after each cycle step: `medium-high`, then `high`, with
    the label kept if it fits.
  - Add a control at a wide size (for example `(200, 50)`) that asserts the
    full five-option row is drawn.
- Board editor, layout unit tests on the pure `_layout(width)`:
  - For every layout and every selected value, the sum of the segment widths
    equals `len(render().plain)`.
  - Breakpoints: the full row is chosen at a width of exactly 73 and not at 72.
    Each compact tier is chosen at its exact width and the next tier at one
    less, down to the truncated value at a width of 3.
  - The selected value (or its truncation) is always present.
  - Stability property: for every width from 15 to 80 and every selected
    value, the chosen layout contains both a `prev` and a `next` segment.
- Board editor, consecutive mouse clicks at `(44, 40)` through both new values:
  - Start on `medium`.
  - Click ▶, then ▶ (→ `medium-high` → `high`), then ◀, ◀, ◀
    (→ `medium-high` → `medium` → `medium-low`).
  - Each click is at the offset of the **current** composited row's arrow,
    re-read from the segment list after every step.
  - After each step, assert that the composited row shows the expected value
    and both ◀ and ▶.
- Board editor, mouse clicks on the composited compact row at `(80, 40)`, via
  `pilot.click` at offsets taken from the segment list:
  - ◀ moves back one value and ▶ moves forward one.
  - A click on the label, the value, the counter and the trailing padding
    changes nothing (no `Changed` message, and the value is unchanged).
- Non-adaptive fields are unchanged: Type and Effort, and a board settings
  dialog `CycleField`, render the same full row as before at `(44, 40)`.
  Existing suites cover this too: `test_board_detail_*.py` and
  `test_board_settings_dialog.py`.
- `tests/test_chatlink_relay.sh`: `medium-high` is accepted for priority and
  rejected for effort; `PAYLOAD_PRIORITIES == task_levels.PRIORITY_LEVELS`.
- `tests/test_trail_schema.py`: both schema copies stay identical, and a
  snapshot with `priority: medium-low` validates.

### Post-phase (risk mitigations)
- **final_priority_sweep**: re-run the inventory grep (`high.{0,3}medium.{0,3}low`,
  `"high": *[0-9]`, `== "high"`, `printf .*medium.*high.*low`, `choices=`) over
  `.aitask-scripts/`, `.claude/skills/`, `seed/`, `website/content/` and
  `aidocs/`. Every hit that concerns task priority must be updated or
  explicitly judged out of scope (effort, risk, concern) in the Final
  Implementation Notes.

## Verification
- `bash tests/test_task_levels.sh`, `bash tests/test_ls_display_and_filters.sh`,
  `bash tests/test_chatlink_relay.sh`, plus the new or extended create/update
  test.
- `bash tests/test_skill_render_task_workflow.sh`, the trail render test if it
  changed, and `./.aitask-scripts/aitask_skill_verify.sh`.
- `bash tests/run_all_python_tests.sh --test-dir tests`. Read the last verdict
  line; this covers roadmap, sitrep, board detail, trail schema and the
  followup_kind width test.
- `shellcheck` on the edited `aitask_*.sh` files.
- `cd website && python3 check_links.py --build`.
- End-to-end check in an isolated **Git-backed** fixture. Reuse
  `setup_project()` from `tests/test_create_silent_stdout.sh:57`:
  - A bare remote and a clone.
  - A configured test identity (`test@test.com`).
  - `aitask_claim_id.sh --init`, so IDs come from the fixture's own counter.
  - The scripts copied in with `setup_fake_aitask_repo`.
  - Never the real `aitasks/`.

  The test file opts into `assert_counters_init` / `assert_counters_load` if
  its bodies run in subshells. Steps:
  - `aitask_create.sh --batch --name x --desc d --priority medium-high --commit`
    creates a **numbered** task. Without `--commit` it would land in
    `aitasks/new/` as a draft, which `ait ls` does not scan.
  - Assert that the file contains `priority: medium-high`.
  - `aitask_update.sh --batch <N> --priority medium-low` rewrites it.
  - `aitask_ls.sh -v 99` lists the task between the `medium` and `low`
    fixtures, with `Priority: Medium-Low`.
  - This lives in the new create/update test from step 7, not as a manual
    command.
- Step 9 (Post-Implementation): archival via the shared workflow.

## Risk

### Code-health risk: medium
- Wide blast radius (~35 files across bash, Python, skills and docs). A
  consumer that is missed would silently rank `medium-high` as Medium (ls) or
  as low (roadmap, board). · severity: medium · → mitigation: inline post-phase final_priority_sweep
- Splitting the shared enum could accidentally widen effort or risk if a call
  site switches to the wrong validator. · severity: low · → mitigation: None (covered by the negative tests in step 7)

- The adaptive layout adds a segment-driven render and click path to the
  shared board `CycleField` class. It is opt-in (`adaptive=True` on Priority
  only), so every other field keeps its current code path. · severity: low ·
  → mitigation: None (non-adaptive regression test plus the existing board
  suites, as in step 7)

### Goal-achievement risk: low
- None identified. Board narrow-width visibility is now handled in step 5 with
  a composited-screen test, and board ordering is out of scope by user
  decision.

### Planned mitigations
- timing: post-phase | name: final_priority_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: missed priority consumer (code-health) | desc: re-run the inventory grep after implementation and resolve every task-priority hit

## Post-Review Changes

### Change Request 1 (2026-12-14 15:10)
- **Requested by user:** the other tasks' interfering changes were committed, so apply the two held-back lines.
- **Changes made:** `CLAUDE.md` task-format line widened to `priority: high|medium-high|medium|medium-low|low`; `website/content/docs/tuis/sitrep/reference.md` Pri/Eff row lists `mhi` / `mlo` (both files were clean at HEAD when edited).
- **Files affected:** `CLAUDE.md`, `website/content/docs/tuis/sitrep/reference.md`

### Change Request 2 (2026-12-14 16:05)
- **Requested by user:** verify and address five review concerns.
- **Changes made:**
  1. (high) `TaskCard._priority_border_color` raised `TypeError` on an unhashable hand-edited priority (`priority: [medium-high]`), killing board startup. Now returns gray for any non-string value. New `MalformedPriorityTests` (list / mapping / int priority + a well-formed control; detail dialog opens on a list priority), with the pre-fix control reproducing the crash. Roadmap (`_clean` → `str`) and sitrep (`_one_line`) already coerce to text, so they had no such hazard.
  2. `aitask-create` Step 3a second question ("How low is the priority?") gained the NON-SKIPPABLE banner (data-recording prompt, `skill_authoring_conventions.md` § "Mark workflow-defined AskUserQuestion prompts as NON-SKIPPABLE").
  3. Sitrep: `mhi` / `mlo` now priority-only (`_PRIORITY_SHORT`); effort keeps `_LEVEL_SHORT` and the 3-letter fallback (`medium-high` effort → `med`). Test added; reference row describes the two fields separately.
  4. `task_priority_lines[_asc]` derive from `TASK_PRIORITY_LEVELS`; new `task_priority_lines_default_first` (medium, then descending) drives both import pickers. Tests pin the orders and that a changed list changes every picker.
  5. Board how-to: "the row hides the position first and then the `Priority:` label".
- **Files affected:** `board/board_widgets.py`, `tests/test_board_priority_cycle.py`, `.claude/skills/aitask-create/SKILL.md`, `sitrep_tui/sitrep_tui_model.py`, `tests/test_sitrep_tui_actions.py`, `website/content/docs/tuis/sitrep/reference.md`, `lib/task_utils.sh`, `aitask_issue_import.sh`, `aitask_pr_import.sh`, `tests/test_task_levels.sh`, `website/content/docs/tuis/board/how-to.md`

### Change Request 3 (2026-12-14 16:40)
- **Requested by user:** the `__main__` guard in `tests/test_board_priority_cycle.py` sat before `MalformedPriorityTests`, so direct execution skipped it.
- **Changes made:** moved the guard to the end of the file; direct run covers all 16 tests.
- **Files affected:** `tests/test_board_priority_cycle.py`

## Final Implementation Notes
- **Actual work done:** Priority widened to five levels (`low`, `medium-low`, `medium`, `medium-high`, `high`) as planned; effort and both risk fields stay at three. Separate priority enum in bash (`TASK_PRIORITY_LEVELS`, `is_valid_task_priority`, derived emitters) and Python (`task_levels.PRIORITY_LEVELS` / `PRIORITY_RANK`). Validators (create, update, chatlink payload + `relay_payload.py` argparse, both trail schema copies), orderers (`aitask_ls.sh` scores 1–5, `roadmap_policy.PRIORITY_BAND = PRIORITY_RANK`), displays (board border colours incl. darkorange / darkkhaki, sitrep `mhi` / `mlo`), pickers (create / update / import fzf, board detail CycleField), skills (`aitask-create` two-step question, `task-creation-batch.md`, `aitask-explorechat`), four agent-instruction copies + `CLAUDE.md`, aidocs and 8 website pages. Board CycleField gained opt-in `adaptive=True` (Priority only): one segment list drives render, measurement and clicks; layouts full row → label+arrows+counter → label+arrows → arrows+value → value → truncated value; only the arrows act in compact layouts.
- **Deviations from plan:** Width source is `content_size.width` (plan said `content_region.width`; same value, and 0 before layout still selects the full row). The aitask-trail `.j2` needed no change (names no values). Board ordering stays manual by user decision (acceptance reworded on 2026-12-14).
- **Issues encountered:** (1) The new board test imported board modules directly; `test_board_fixture_harness.py`'s live-tree sweep requires going through `board_fixture` — rerouted via `self.ab`. (2) The sitrep reference page and `CLAUDE.md` held another session's uncommitted hunks; edits were withheld until those landed (Change Request 1). (3) Full Python suite: remaining failures not from this change — `test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay` fails identically on unmodified HEAD (scratch-worktree control: `sitrep_window` step 2 `'harvest' never appeared within 30s`); `test_sitrep_focus.py::HarvestTimeoutTests::test_pre_fix_control_naive_runner_orphan_writes` fails only under the parallel lane and passes in isolation (65 passed).
- **Key decisions:** Trail schema version NOT bumped: widening an enum is backward-compatible, and bumping the `1.1.0` const would invalidate stored trails. `chatlink/relay.py` keeps a local `PAYLOAD_PRIORITIES` (stdlib-only module), pinned to `task_levels.PRIORITY_LEVELS` by `test_chatlink_relay.sh`. Unknown / absent priority keeps its old fallback everywhere (ls Medium, roadmap 0, board gray). Final priority sweep (post-phase mitigation `final_priority_sweep`): every remaining `high|medium|low` hit is out of scope — effort/risk (`task_levels_lines`, `LEVELS`), shadow-concern priority (`aitask-shadow*` skills, `monitor/concern_*`, frozen benchmark renders), obsolete-relations bands (`obsolete_cli.py`, `relations_schema.py`), Claude effort levels, `aidocs/codeagents/opencode_tools.md` (OpenCode's own todo tool); the two other `_priority_border_color` overrides (`aitask_board.py` in-flight groups, `board_trail_view.py` always gray) do not read priority.
- **Documentation review:** 10 pages, all stamped this run.
  - `website/content/docs/development/task-format.md` — level ok, prose ok, reader not-run(not-beginner), claims ok.
  - `website/content/docs/commands/task-management.md` — ok / ok / not-run(not-beginner) / claims ok.
  - `website/content/docs/commands/issue-integration.md` — ok / ok / not-run(not-beginner) / claims ok.
  - `website/content/docs/commands/pr-import.md` — ok / ok / not-run(not-beginner) / claims ok.
  - `website/content/docs/tuis/board/how-to.md` — ok / ok / not-run(not-beginner) / claims ok.
  - `website/content/docs/tuis/board/reference.md` — ok / ok / not-run(not-beginner) / claims ok.
  - `website/content/docs/tuis/sitrep/reference.md` — ok / ok / not-run(not-beginner) / claims ok.
  - `website/content/docs/tuis/board/_index.md` — level ok, prose ok, reader subagent (2 passes: pass 1 found the five-colour list unneeded and medium-high/medium-low guessed terms, so the sentence now gives the red-to-gray range and links the reference table), claims ok. Unresolved, each left as it is: two-end colour range (deliberate, full list in reference); sync bullet reads self-contradictory, "select" means both cursor card and marked set, views / In-Flight / column-vs-status unexplained, no what-is-aitasks / prerequisites / refresh / troubleshooting — all pre-existing content outside this change.
  - `aidocs/chat/qa_relay_protocol.md`, `aidocs/framework/background_work_roadmap.md` — level findings:1 (no `depth`), prose ok, reader not-run(untagged), claims ok; left as it is: aidocs design docs sit outside the site's level model.
- **Upstream defects identified:**
  - `website/content/docs/tuis/board/_index.md` (Working with tasks, sync bullet) — "A sync first commits your uncommitted task changes, though it leaves some uncommitted" reads as self-contradictory to a new reader (fresh-reader test, 2 runs).
  - `tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay` — fails on unmodified HEAD: the `sitrep_window` recipe's step 2 waits for `'harvest'`, which never appears within 30s.
- **Follow-up suggestions (not created):** port the `aitask-create` / `aitask-explorechat` skill text to Codex (`.agents/skills/`) and OpenCode (`.opencode/skills/`); opt the board Type row into `adaptive=True` (it clips at 80 columns today); clarify the board overview's sync and select/mark wording.
