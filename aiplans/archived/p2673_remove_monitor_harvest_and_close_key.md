---
Task: t2673_remove_monitor_harvest_and_close_key.md
Base branch: main
Output branch: main
plan_verified: []
---

# Remove the monitor's harvest-and-close key `h` (t2673)

## Context

`h` in `ait monitor` and `ait minimonitor` harvests an agent into the sitrep list and then offers to close it. With the monitor status server on (the default) it always fails: `MonitorClient: '_tmux_async' is producer state`. The user decided on 2026-12-29 to remove it, not repair it: freezing (`f`) saves a capture of the agent's output, dropping (`k`) harvests that capture first when it is still due, and harvesting is automatic everywhere else.

After this task `h` is bound to nothing in both monitors, and all text that recommended it describes **freeze, then drop**. Accepted loss: no one-step "harvest and close" for a running agent. `k` on a running agent still kills it without saving.

## Decisions

1. **`aitask_sitrep_harvest.sh capture` stays**, as a command-line verb. Removing it would save about 20 lines of shell, but stored review cases already carry `source: capture` and must stay readable, and two test files use the verb to pin root-path safety and the corpus origins. t2182 does not need it (it harvests frozen `capture.txt` files through `record`). Only its header comment changes: "a capture on stdin (by hand, or from a script)".
2. **A saved shortcut for `harvest_close` is ignored.** `keybinding_registry.register_app_bindings` looks overrides up by the action of each existing binding, so an entry without a binding is never read. Pinned with a test for both scopes, like t2418's removal.
3. **Rename the module**, since nothing in it closes anything any more: `monitor/sitrep_close.py` → `monitor/sitrep_surface.py`, `SitrepCloseMixin` → `SitrepSurfaceMixin` ("The monitor surface" is the name the aidoc already uses). `tests/test_monitor_sitrep_harvest_close.py` → `tests/test_monitor_sitrep_surface.py`. Use `git mv`.
4. **Close the gap that hid the bug.** `tests/test_monitor_client_surface.py` keeps its file list by hand and missed this mixin. Add the module, plus a check that every tracked Python file under `.aitask-scripts/` in which the extractor finds monitor names is on the list.
5. **What every replacement text must say.** These rules hold for the code string, the skill, the website and the aidocs.
   - **Which agent `k` acts on.** In `ait monitor`, `k` drops the agent whose card is **focused**. In a minimonitor, `k` acts only on the agent that minimonitor **follows**, whichever card is highlighted (`MiniMonitorApp.action_kill_own_agent`), so the text says to use the frozen agent's own minimonitor. No text says "on its card in ait monitor / minimonitor".
   - **What a freeze keeps.** It saves a capture, not "the whole output": the last `frozen.capture_max_lines` lines of scrollback (50000 by default).
   - **What can come back.** Restore needs a recorded session that its CLI can resume; re-pick needs a task id. The texts name these as options "when available" and link [Freeze and restore agents](website/content/docs/workflows/freeze-and-restore-agents.md) for the conditions instead of repeating them.

## Working beside t2691

t2691 (Implementing, plan approved) has uncommitted edits in this checkout. Four of its files are also in this plan: `monitor_app.py`, `minimonitor_app.py`, `monitor_shared.py` and `website/content/docs/tuis/monitor/reference.md`. Both apps now import `suggested_ids`, which exists only in its uncommitted `concern_parser.py`. Committing the apps by path today would publish monitors that cannot start, while local tests still pass.

## Steps

### Pre-phase (risk mitigations)

1. [wait_for_t2691] Before the first edit, and again before the commit, run `git status --short` over this plan's files and `./.aitask-scripts/aitask_claims.sh scan`.
   - While another task has uncommitted edits in any file of step 1, step 1 and its tests do not start: the module rename has to reach both apps in one go. The same holds for `tuis/monitor/reference.md`. Work that shares no file (the skill, the other pages, the aidocs) can go first.
   - When t2691 has landed, re-read the shared files, then edit.
   - If it has not landed when the rest is done, ask the user whether to wait or how to coordinate. Never commit, stash, restore or rewrite its edits, and never commit a shared file that still holds them.

### 1. Code

- `monitor/sitrep_surface.py` (renamed). **Keep:** `_terminate_group`, `run_owned_group`, `SITREP_SH`, `HARVEST_ALL_TIMEOUT`, `HARVEST_CRASHED_TIMEOUT`, `SITREP_OPEN_TIMEOUT`, `SitrepNowCounter`, `format_sitrep_term`, the `sitrep_open_message` re-export, and the `S` half of the mixin (`action_open_sitrep`, `_default_sitrep_target`, `_dispatch_sitrep_open`, `_open_sitrep`). **Remove** everything else: the report classes and `parse_harvest_output`, `_int`, `item_titles`, `HarvestResultDialog`, the whole `h` section of the mixin with its two class-level floors, `SITREP_HARVEST_SH`, `HARVEST_ONE_TIMEOUT`, `HARVEST_CAPTURE_*`, and the imports only they used. Rewrite the module and mixin docstrings.
- `monitor/monitor_app.py`, `monitor/minimonitor_app.py`: drop the `h` binding and `_close_live_after_harvest`; fix the comment above the binding, the import and the base class.
- `monitor/minimonitor_keys.py`: drop the `harvest` hint segment and its help entry; fix the `sitrep_close.action_open_sitrep` source comment. Measure the band at widths 15 / 18 / 22 / 40 the way the comment there prescribes, and add the row to its table. Correct the history line about the rows `h` and `S` cost.
- `monitor/monitor_core.py`: remove `TmuxMonitor.kill_agent_run_guarded` and the imports only it used (`READBACK_FORMAT`, `readback_state` if nothing else there needs them). Reword the comments that name it: `_collapse_window_for`, `RunIdentity`, its `sitrep_tui_root` field, "The run kill above set the pattern". **`RunIdentity`, `RUN_IDENTITY_FORMAT`, `parse_run_identity` and `run_identity_condition` stay**: the sitrep request delivery (`agent_request_delivery.py`, `dispatch_condition`) and the minimonitor use them.
- `monitor/status_client.py`: drop `kill_agent_run_guarded` from `GATEWAY_NAMES`.
- `monitor/monitor_shared.py`: remove `_run_sitrep_harvest` (only `h` called it) and the import block that is then unused; fix the `_drop_frozen` comment.
- `lib/frozen_processing.py` `describe_source`: "To drop it, focus its card in  ait monitor  and press  k , or press  k  in the minimonitor of its own window (there k always acts on the agent that minimonitor follows, not on the highlighted card). If it has no card (e.g. after a tmux restart), run  ait frozenagent , open it (Enter) and press  k  (Drop)."
- Comments only: `lib/frozen_sitrep.py`, `lib/sitrep_harvest.py` (two), `lib/helper_panes.py` (three), `lib/maintenance_pass.py`, `sitrep_tui/sitrep_tui_actions.py` (also its import), `sitrep_tui/sitrep_tui_model.py`, and the header of `aitask_sitrep_harvest.sh`.

### 2. Tests

- `tests/test_monitor_sitrep_surface.py` (renamed). Keep: the owned-group runner, `RunIdentityParseTests`, the condition-grammar test, maintenance order, the count, `sitrep open` wording, the switcher's `S`, and the `S` key presses. Remove the classes for the removed parts. Trim the fakes to what is left; `snapshot` and `ident_line` stay where other tests import them.
  - New: `h` pressed on a focused agent card in each app, with the real bindings, opens no screen, starts no worker and calls nothing on the monitor. The same harness presses `S` and sees it act, so the check cannot pass on a dead harness.
  - New: no binding, hint segment or help entry in either app names `harvest_close`, and no binding uses the key `h`.
- `tests/test_monitor_frozen_drop_line.py`: remove the `HarvestH` and `HarvestReviewH` surfaces and every case or list that uses only them. The `k` and `F` surfaces keep all their cases.
- `tests/test_sitrep_window.py`: remove `test_h_refuses_the_tui_pane`.
- `tests/test_sitrep_corpus.sh` 5c: remove the block that calls `parse_harvest_output`. The two assertions above it already pin the cached review line. (The task did not list this file.)
- `tests/test_frozen_sitrep.py`: the drop-route wording test expects `k` and no ` h `, and pins the distinction of decision 5: the focused card for `ait monitor`, the followed agent for the minimonitor, and no "on its card in ait monitor / minimonitor". Check the longer line still fits the sitrep TUI's details pane.
- `tests/test_shortcut_overrides_survive.py`: the removed-action case for `harvest_close` in both scopes.
- `tests/test_monitor_client_surface.py`: decision 4. Confirm that the new completeness check fails when the module is taken off the list.
- `tests/test_maintenance_pass.py`, `tests/test_sitrep_tui_actions.py`: new module name. `tests/test_pick_frozen_drop.py`: docstring and test name.
- Delete `tests/test_monitor_harvest_close_live.sh` and `tests/test_kill_agent_run_guarded.sh`.

### 3. Sitrep skill

`.claude/skills/aitask-sitrep/SKILL.md.j2`, the two places that name the drop routes: `k` on the focused card in `ait monitor`, `k` in the minimonitor that follows this agent, `k` in the frozen-agent viewer, and `k` on the sitrep TUI's Frozen tab once the agent is finished. `R` and `P` are named only as "when available". `tests/test_sitrep_skill_contract.sh` pins the focused / follows wording. Regenerate the three goldens in the same commit and re-render.

### 4. Documentation

Read `aitasks/metadata/doc_update_guide.md` in full first; describe only the current state.

- `workflows/sitrep.md`: step 7 becomes "freeze, then drop". `f` ends the process and saves a capture of the output, which is then harvested by itself. What the capture covers and when a restore or re-pick is possible is left to the linked freeze-and-restore guide. `k` drops the agent when it is no longer needed, harvests first when that is still due, and keeps the agent if the harvest fails; the text names the focused card in monitor and the followed agent in a minimonitor. On a running agent `k` closes it without saving its output. The facts about **Drop**, **Processing** and the row badges in that step stay. Also the drop sentence of the `>a` section.
- `tuis/monitor/reference.md`: remove the `h` key row and the "Harvest (h)" section.
- `tuis/minimonitor/reference.md`: remove the `h` key row, and fix the cleanup paragraph that names harvest's **Close agent**.
- `tuis/frozenagent/reference.md`: the drop-confirmation intro names `k` only.
- Two pages the task did not list: `tuis/sitrep/how-to.md` ("press **h** or **k** on it") and `skills/aitask-sitrep.md` (`>a` names `h` → **Drop**).
- `aidocs/framework/sitrep.md`: the monitor-surface row, the "The TUI's two predicates" bullet, the `HARVEST_REVIEW` paragraph, the "Without the two flags" sentence, the "`h` — harvest-and-close" section (removed, keeping the owned-group runner bullet for its remaining user, the sitrep TUI), the processing-line section, "Drop routes", and the test table.
- `aidocs/framework/tui_conventions.md` (two passages that name `kill_agent_run_guarded`) and `aidocs/framework/tmux_gateway.md` (one table cell).
- Each of these texts follows decision 5, including "Drop routes" in `aidocs/framework/sitrep.md`.
- `CHANGELOG` and blog posts are history and stay as they are.

### 5. Pictures

Run the `aitask-docs-screenshots` skill for `minimonitor_main_view`, `tui_switcher_from_minimonitor` and `sitrep_window`; all three SVGs show `h:harvest`. Its batch approval by the user is required. If `sitrep_window` does not replay as it stands, leave it to t2669, which owns that recipe, and say so in the final report.

Take the pictures after t2691 has landed, so no unfinished work of another task is in them.

### 6. Notes to other tasks

After the commit, with `./ait note`:
- t2592: `_drop_after_harvest` and the harvest-and-close caller of `_kill_target_state` are gone; its test path is renamed.
- t2546: one bare-drop caller fewer; `k` and reconcile remain.
- t2590: the key was removed on purpose and should not come back.
- t2487: the `h` harvest target it lists no longer exists.
- t2669: whether its picture was regenerated here.

### Post-phase (risk mitigations)

1. [verify_committed_tree] Before committing, read `git diff` of every shared file and confirm that each hunk belongs to this task. After the path-scoped commit and before any push, check out that commit in a detached worktree under the session's scratch directory (`git worktree add --detach "$worktree_path" <commit>`), and give it its data layout as described below. There, import `monitor.monitor_app` and `monitor.minimonitor_app` with the framework's Python and run the changed test files. A failure is fixed before anything is pushed.

   **Data layout, for every temporary worktree** (this one and the baseline one under Verification). A fresh worktree has no `aitasks/`: here it is a gitignored symlink, and `test_sitrep_skill_contract.sh` and `test_skill_render_aitask_sitrep.sh` read `aitasks/metadata/profiles/default.yaml` through it. From the primary checkout run `./.aitask-scripts/aitask_init_data.sh --link-worktree "$worktree_path"` and check its result before any test:
   - `LINKED` or `ALREADY_LINKED`: continue.
   - A non-zero exit, or any other answer (`LEGACY_MODE` and `NOT_INITIALIZED` cannot be right in this repository): stop, report the message as it is, and count no test result from that worktree.

   The links lead to the live task data, so only tests that keep their writes in their own scratch directories run there. Remove the worktree with `git worktree remove "$worktree_path"`, never with `rm -rf`. If git refuses, look at what is in the way first.

Then Step 9 (Post-Implementation) of the task workflow: cleanup, archival and push.

## Files to change

- `.aitask-scripts/monitor/sitrep_close.py`
- `.aitask-scripts/monitor/sitrep_surface.py` (new)
- `.aitask-scripts/monitor/monitor_app.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/minimonitor_keys.py`
- `.aitask-scripts/monitor/monitor_core.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.aitask-scripts/monitor/status_client.py`
- `.aitask-scripts/lib/frozen_processing.py`
- `.aitask-scripts/lib/frozen_sitrep.py`
- `.aitask-scripts/lib/sitrep_harvest.py`
- `.aitask-scripts/lib/helper_panes.py`
- `.aitask-scripts/lib/maintenance_pass.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_model.py`
- `.aitask-scripts/aitask_sitrep_harvest.sh`
- `.claude/skills/aitask-sitrep/SKILL.md.j2`
- `tests/golden/skills/aitask-sitrep/SKILL-default-claude.md`
- `tests/golden/skills/aitask-sitrep/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-sitrep/SKILL-remote-claude.md`
- `tests/test_monitor_sitrep_harvest_close.py`
- `tests/test_monitor_sitrep_surface.py` (new)
- `tests/test_monitor_frozen_drop_line.py`
- `tests/test_sitrep_window.py`
- `tests/test_sitrep_corpus.sh`
- `tests/test_frozen_sitrep.py`
- `tests/test_sitrep_skill_contract.sh`
- `tests/test_shortcut_overrides_survive.py`
- `tests/test_monitor_client_surface.py`
- `tests/test_maintenance_pass.py`
- `tests/test_sitrep_tui_actions.py`
- `tests/test_pick_frozen_drop.py`
- `tests/test_monitor_harvest_close_live.sh`
- `tests/test_kill_agent_run_guarded.sh`
- `website/content/docs/workflows/sitrep.md`
- `website/content/docs/skills/aitask-sitrep.md`
- `website/content/docs/tuis/monitor/reference.md`
- `website/content/docs/tuis/minimonitor/reference.md`
- `website/content/docs/tuis/frozenagent/reference.md`
- `website/content/docs/tuis/sitrep/how-to.md`
- `website/static/imgs/aitasks_minimonitor_main_view.svg`
- `website/static/imgs/aitasks_sitrep_tui_main_view.svg`
- `website/static/imgs/aitasks_tui_switcher_from_minimonitor.svg`
- `aidocs/framework/sitrep.md`
- `aidocs/framework/tui_conventions.md`
- `aidocs/framework/tmux_gateway.md`

## Verification

- **Tests:** the changed test files, then the full `bash tests/run_all_python_tests.sh` (read its last line), and the shell tests `test_sitrep_corpus.sh`, `test_sitrep_harvest.sh`, `test_sitrep_skill_contract.sh`, `test_skill_render_aitask_sitrep.sh`, `test_no_raw_tmux.sh`. Independent ones run side by side.
- **Failures:** any failure is compared per assertion with a clean checkout of the starting commit in a separate detached worktree, never with a stash. That worktree gets the same `--link-worktree` setup, result check and removal as in the post-phase, so a missing `aitasks/` is not mistaken for a failure that was there before.
- **Real apps**, on a scratch project and a private tmux server, never the user's own: both monitors start with the status server on and with `AITASKS_MONITOR_SERVER=0`. In each mode `h` does nothing, `S` opens the sitrep window, `k` kills a running agent and drops a frozen one. The maintenance pass still runs `harvest all`.
- **Nothing left behind:** `git grep` for `harvest_close`, `harvest-and-close`, `sitrep_close`, `kill_agent_run_guarded`, `HarvestResultDialog`, `parse_harvest_output`, and for `h` as a key in all its spellings (`` `h` ``, `**h**`, `h:harvest`, `press  h`), over code, skills, `aidocs/` and `website/content/docs/`.
- **Committed tree:** the post-phase check passes: both apps import and the changed tests pass from the commit alone, without this checkout's other edits.
- **Wording:** read every changed passage against decision 5; `git grep` finds no "keeps the whole output" said of a freeze and no `k` "on its card" for a minimonitor.
- **Skill and site:** `./.aitask-scripts/aitask_skill_verify.sh`; `python3 check_links.py --build` and `python3 check_screenshots.py` in `website/`; `shellcheck` on the edited shell script.

## Risk

### Code-health risk: low
- Committing files that also hold t2691's uncommitted edits could publish monitors that do not start · severity: low (residual, addressed by inline pre-phase wait_for_t2691 and inline post-phase verify_committed_tree) · → mitigation: inline pre-phase wait_for_t2691, inline post-phase verify_committed_tree

### Goal-achievement risk: low
None identified.

### Planned mitigations

Both were asked for by the user in the plan review.

- timing: pre-phase | name: wait_for_t2691 | type: chore | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: mixed commit with t2691 | desc: start the shared files only after the other task's edits have landed
- timing: post-phase | name: verify_committed_tree | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: mixed commit with t2691 | desc: import both monitors and run the changed tests from the commit alone

## Post-Review Changes

### Change Request 1 (2026-12-30 19:55)
- **Requested by user:** four concerns from a review, to be verified and addressed when valid. All four were confirmed against the code.
- **Changes made:**
  1. Scanner scope: the completeness check in `tests/test_monitor_client_surface.py` reads tracked files plus the listed ones, no longer other untracked files. A fixture test holds a half-written untracked file.
  2. Scanner speed: files whose text has no `_monitor` are skipped before parsing (about 3 s down to 1 s). The check also requires every listed file to be found, so the filter cannot hide one.
  3. `aidocs/framework/tui_conventions.md`: the inventory of kills that sweep bound helpers now names `drop_record` in both forms and `close_record`.
  4. Comments: `lib/sitrep_harvest.py` names the sitrep TUI's harvest panel as the reader of a cached review line (a drop reads only the final line); `monitor/sitrep_surface.py` names the sitrep TUI as the only user of `run_owned_group`, and says the maintenance pass has its own runner.
- **Files affected:** `tests/test_monitor_client_surface.py`, `aidocs/framework/tui_conventions.md`, `.aitask-scripts/lib/sitrep_harvest.py`, `.aitask-scripts/monitor/sitrep_surface.py`
- **Concern resolutions:** 1 fixed; 2 fixed; 3 fixed (`tui_conventions.md`, "Direct kills sweep the helpers themselves"); 4 fixed

### Change Request 2 (2026-12-30 20:20)
- **Requested by user:** three further concerns, to be verified and addressed when valid. All three were confirmed.
- **Changes made:**
  1. `.aitask-scripts/retired_scripts_manifest.txt` regenerated with its header recipe: the path `monitor/sitrep_close.py` and its eight shipped blobs, so an upgrade removes the old module. `tests/test_retired_scripts_manifest.sh` passes 27/27 with the rename staged (in a private copy of the index).
  2. `tests/test_monitor_client_surface.py`: every git call clears the inherited repository selectors, named by `git rev-parse --local-env-vars`. The fixture test sets a foreign `GIT_INDEX_FILE` and `GIT_DIR`, and checks that the caller's index keeps its bytes.
  3. Same file: sources containing `getattr` are parsed too, so an attribute name written in pieces is still found; covered by the fixture.
- **Files affected:** `.aitask-scripts/retired_scripts_manifest.txt`, `tests/test_monitor_client_surface.py`

### Change Request 3 (2026-12-31)
- **Requested by user:** the scan's wildcard depends on inherited git pathspec settings that are not repository selectors. Confirmed.
- **Changes made:** the scan lists `.aitask-scripts/` and matches the `.py` suffix in Python. The fixture runs under `GIT_LITERAL_PATHSPECS`, `GIT_GLOB_PATHSPECS` and `GIT_NOGLOB_PATHSPECS`.
- **Files affected:** `tests/test_monitor_client_surface.py`

### Change Request 4 (2026-12-31)
- **Requested by user:** the fixture left an inherited `GIT_ICASE_PATHSPECS` in place, which git refuses beside the literal setting. Confirmed.
- **Changes made:** the setting is cleared and tested on its own like the other three.
- **Files affected:** `tests/test_monitor_client_surface.py`

## Final Implementation Notes
- **Actual work done:** the `h` key, its dialog, its report parsing, its guarded kill (`TmuxMonitor.kill_agent_run_guarded`) and `_run_sitrep_harvest` are gone from both monitors. `monitor/sitrep_close.py` became `monitor/sitrep_surface.py` with the `S` key, the count and `run_owned_group`. The code string, the sitrep skill, six website pages and three aidocs now describe freeze, then drop, and say that `k` acts on the focused card in `ait monitor` and on the followed agent in a minimonitor. Three pictures were retaken (batch `20261230T170607Z-9918e2`, approved by the user).
- **Deviations from plan:** three files were added to the change (below). Two old control tests compared a wider hint band with the full 29-row budget; the removal freed a row, so they now compare with the shipped band. Line references in the two edited `tui_conventions.md` passages were corrected; they were already stale before this task.
- **Files added during implementation:** `tests/test_minimonitor_claims_mark.py`, `tests/test_minimonitor_plain_words.py`, `.aitask-scripts/retired_scripts_manifest.txt`
- **Issues encountered:** the plan missed that a moved script must be added to the retirement manifest (`aidocs/framework/aitasks_extension_points.md`, "Retiring or moving a file"); the review caught it. The full Python suite ran once, before the review fixes: 3 failures, two of them the control tests above, the third `tests/test_sitrep_tui_frozen_tab.py` `test_the_agent_is_absent`, which passes alone. On a clean copy holding only this task's files all affected tests pass; `test_sitrep_corpus.sh` and `test_sitrep_skill_contract.sh` failed there once under heavy machine load and then passed in full, cause not found. The 10-minute background harvest was covered by tests only, not in the live check.
- **Key decisions:** decisions 1 to 5 above were kept as planned. The four review rounds are recorded under Post-Review Changes.
- **Documentation review:** `workflows/sitrep.md`, `skills/aitask-sitrep.md`, `tuis/monitor/reference.md`, `tuis/minimonitor/reference.md`, `tuis/frozenagent/reference.md`, `tuis/sitrep/how-to.md`: level ok, claims ok, reader not run (none is a beginner page). One prose finding on each: only the passages this task changed were judged, the rest of the page was not re-read; left as it is, because that text is unchanged. No page was deleted.
- **Upstream defects identified:**
  - `tests/test_cleanup_rule_parity.sh:282 — 32 of 87 checks fail with "module 'agent_freeze' has no attribute '_other_real_agents'": the test calls a function that no longer exists`
