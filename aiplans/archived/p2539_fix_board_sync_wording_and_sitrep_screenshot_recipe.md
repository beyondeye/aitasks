---
Task: t2539_fix_board_sync_wording_and_sitrep_screenshot_recipe.md
Base branch: main
Output branch: main
---

# t2539 — Board sync wording + sitrep_window screenshot recipe

## Context

t2523's review surfaced two defects that predate it:

1. `website/content/docs/tuis/board/_index.md` (Working with tasks): the sync
   bullet reads as self-contradictory ("commits your uncommitted task changes,
   though it leaves some uncommitted"), and "select" means two things on the page
   (the card under the cursor vs. the marked set: "select (mark) several cards").
2. `tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay`
   fails: `FAILED:sitrep_window|step 2|'harvest' never appeared within 30s`.

### Diagnosis of (2) — measured, not the suspected cause

The task guessed t2416_3 changed the sitrep window's text. It did not:

- `website/screenshots.sh replay --scene sitrep_window` **passes** from the CLI,
  also with the test's `AITASKS_LOCK_DIR`, a `/tmp` root, and all six scenes in
  the test's order. It fails reproducibly **only under pytest**.
- A timestamped pane probe under pytest shows the startup harvest completing
  normally (header `refreshed HH:MM ok`) and its toast appearing — but the toast
  is laid out as if the screen were wider than the pane and is **clipped at the
  pane's right edge**: `▌ Nothing new to har` / `▌ Refreshed: 1 check`. The footer
  is clipped the same way until a later reflow. So the lowercase `harvest`
  (from the verdict "Nothing new to harvest") is cut in half, and step 2 times
  out. In the passing CLI run the same toast sits fully inside the pane.
- Steps 2–3 exist only to wait for the startup harvest + refresh to finish and
  its toast to clear before the capture. Waiting on right-edge toast text is
  the fragile part.

The robust completion signal is the header tail
`· refreshed <HH:MM> ok|with errors`, written by `_render_header()`
(`.aitask-scripts/sitrep_tui/sitrep_tui_app.py:1096-1098`) in the same
synchronous tick that posts the toast (`sitrep_tui_actions.py:1179-1196`). It
sits at the left edge of the header row, so pane clipping cannot hide it.

## Implementation

### 1. Board page wording — `website/content/docs/tuis/board/_index.md`

- Line 51: `or select (mark) several cards and move them together` →
  `or mark several cards and move them together` (links unchanged; the
  relative `how-to/#how-to-mark-tasks` link and its HTML comment stay as-is,
  check_links.py uses it as a control).
- Line 56, sync bullet: replace the contradictory sentence with one that says
  which changes stay uncommitted, matching How to Sync with Remote
  (`how-to.md`: "leaves some files uncommitted, among them the files of a task
  you locked from this board; Auto-commit policy lists them all"):

  > A sync first commits the task changes it can safely commit and leaves
  > protected changes uncommitted, such as the files of a task you locked from
  > this board; How to Sync with Remote says which, and which key syncs in each
  > view (…links unchanged…).

  (Not "leaves them for you to commit": per the Auto-commit policy in
  `website/content/docs/commands/sync.md`, a skipped file may belong to another
  running session, which commits it itself, and an unreadable lock branch can
  make the sweep skip everything. The how-to link keeps the details.)

  Final wording is checked by the Step 8 documentation review (main-concept
  page, fresh-reader test).

### 2. Re-discover the `sitrep_window` recipe (never hand-edited)

Per `aidocs/framework/docs_screenshots.md` "Recipe lifecycle": repair is the
discovery loop again, saved with `recipe save --replace` (keeps `id`/`output`).

Discovery session (`website/screenshots.sh`):

```
session start --size 140x42 --dataset agents --window agent-sitrep   -> SESSION:<id>
setup <id> -- ./ait lock --init
setup <id> -- "<the recipe's existing sitrep_todo add chain, verbatim>"
run   <id> -- ./ait sitrep
wait  <id> --pane agent-sitrep.1 --text "search results" --timeout 60
wait  <id> --pane agent-sitrep.1 --text "refreshed"        # header: startup run finished
wait  <id> --pane agent-sitrep.1 --gone "Refreshed:"       # toast (capital R + colon) cleared
wait  <id> --pane agent-sitrep.1 --text "nothing to do now" # text the toast covers is back
shot  <id> --scene sitrep_window --output aitasks_sitrep_tui_main_view.svg \
      --title "aitasks sitrep" --window agent-sitrep
recipe save <id> --scene sitrep_window --replace \
      --expect "Sitrep for lumen" --expect "All 4" --expect "Triage 1" \
      --expect "Tasks 2" --expect "Watches 1" \
      --expect "Decide: Should cached product images expire" --expect "agent-sitrep" \
      --expect "refreshed" --expect "nothing to do now" \
      --illustrates "<existing illustrates text, verbatim>"
```

Why the last wait and the two new `expect` texts: `wait_gone "Refreshed:"` alone
can pass while a clipped toast is still on screen (the clipping can cut that
text off too). `nothing to do now` is the tail of the c4 row ("Waiting on: t12_2
starts once t12_1 lands — nothing to do now"), and the toast covers it in both
layouts measured (unclipped: toast spans cols ~49–97; clipped under pytest: the
row shows "…t12_1 lands ▌"). `export()` (`website/screenshots/cli.py:278-307`)
checks every `expect` text **on the very frame that becomes the image**, so the
tool itself refuses a frame with a leftover toast; `refreshed` proves the
startup run finished on that frame.

### 3. Assert the captured frame in the existing pytest case

`tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay`
only checks that `sitrep_window` staged. Add, after the `staged` dict is built:

```python
sitrep = sx.svg_plain_text(staged["sitrep_window"].read_text(encoding="utf-8"))
# The startup harvest + refresh finished on the captured frame, and its
# toast is gone: the row tail it covers is visible again (t2539).
self.assertRegex(sitrep, r"refreshed \d\d:\d\d ok")
self.assertIn("nothing to do now", sitrep)
self.assertNotIn("Refreshed:", sitrep)
```

This runs in the pytest environment where the clipping occurs, so it inspects
exactly the frame that previously failed.

(Exact flags follow the verb reference in `website/screenshots/cli.py`; if the
journal produces a recipe whose `setup`/`capture` differ from today's apart
from steps 2–3, stop and look before keeping it.)

`"refreshed"` (lowercase) occurs only in the header tail on pane `.1`; the
footer says `r Refresh`, the toast `Refreshed:`. The image itself is **not**
regenerated/applied — only the route changes.

Run the board page through `cd website && python3 check_links.py --build`.

### Post-phase (risk mitigations)

1. [check_capture_clean] Check the frame **in the environment that failed**, not
   only the standalone replay (which already passed with the old recipe): run the
   pytest case with the step-3 assertions twice and confirm both pass (this is the
   acceptance check). To confirm the assertions themselves can fail, apply the same
   three checks (regex `refreshed \d\d:\d\d ok`, `nothing to do now` present,
   `Refreshed:` absent) to a **known toast-covered frame**: the pane text captured
   under pytest during diagnosis (header `refreshed 07:18 ok`, c4 row cut to
   "…t12_1 lands ▌", toast "Refreshed: 1 check"), saved to the scratchpad. They
   must fail on it (`nothing to do now` missing, `Refreshed:` present). (Not an
   old-recipe replay: that stops at step 2 before an SVG is staged, so the
   assertions would never run.) If the new recipe's frame fails the checks,
   tighten the recorded wait (re-discover; never hand-edit) and record the
   deviation.

## Verification

- `cd website && python3 check_links.py --build` → clean.
- `git diff website/screenshots/scenes/sitrep_window.yaml` → only the steps after
  step 1 and the two added `expect` texts change.
- `website/screenshots.sh replay --scene sitrep_window --no-keep` → `STAGED:`.
- Under pytest (the failing environment, now with the frame assertions of §3), twice:
  `~/.aitask/venv/bin/python -m pytest -q "tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay"` → pass.
- `python3 website/check_screenshots.py` → clean.

## Step 9

Post-implementation per task-workflow Step 9 (current branch, no worktree):
archive t2539 and its plan.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- The new step 3 (`wait_gone "Refreshed:"`) can pass vacuously when the toast carries no `Refreshed:` (a failed or empty refresh reads "Refresh failed:" / "Nothing to refresh") or when a worse resize race clips the toast entirely, so a capture could include a leftover toast without any step failing · severity: low (residual — the `nothing to do now` wait + frame-level `expect` refuse a covered frame, and the pytest assertions check it where clipping occurs; verified by inline post-phase check_capture_clean) · → mitigation: inline post-phase check_capture_clean

### Planned mitigations
- timing: post-phase | name: check_capture_clean | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: wait_gone "Refreshed:" passing vacuously | desc: replay the saved recipe and assert the captured frame has the refreshed header and no leftover toast text

## Post-Review Changes

### Change Request 1 (2026-12-15 16:40)
- **Requested by user:** (1) the "mark several cards with **Space**" instruction sits under a lead-in covering both the board and the details dialog, but marking is refused while a dialog is open and only works on parent cards in the All, Locked and Free views; (2) the sync example "a task a coding agent is still working on" is wrong when the agent's lock was removed: the sweep commits a task with no lock.
- **Changes made:** dropped the key from the mark clause ("or mark several cards and move them together"; the linked How to Mark Tasks gives the key and the view limits); sync sentence now "A sync also commits your task changes on its own before sending them, and leaves uncommitted the files it cannot safely commit, such as those of a task locked by a program that is still running, for example a coding agent at work on it" (a fourth fresh-reader pass flagged "session" as undefined; "program" matches the page's own definition of a coding agent).
- **Files affected:** website/content/docs/tuis/board/_index.md
- **Concern resolutions:** (1) fixed on the board overview page; verified `toggle_mark` is hidden in In-Flight/By-Topic/By-Trail and refused under modals (`aitask_board.py:2644-2660`). (2) fixed on the board overview page; verified the sweep commits `free`/`dead` holders and protects only `alive`/`unknown` (`aitask_sync.sh:1225-1241`).

## Final Implementation Notes
- **Actual work done:** (1) Board overview page (`website/content/docs/tuis/board/_index.md`): "select (mark) several cards" → "mark several cards"; the self-contradictory sync sentence → "A sync also commits your task changes on its own before sending them, and leaves uncommitted the files it cannot safely commit, such as those of a task locked by a program that is still running, for example a coding agent at work on it; How to Sync with Remote says which files, …". (2) `website/screenshots/scenes/sitrep_window.yaml` re-discovered through the discovery loop and saved with `recipe save --replace`: step-2 wait `harvest` → `refreshed` (header tail), `wait_gone` `harvest` → `Refreshed:` (toast), new wait `nothing to do now` (row tail the toast covers), expects `refreshed` + `nothing to do now` added; setup/launch/capture/illustrates unchanged. (3) `tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay` now asserts on the staged sitrep_window SVG: `refreshed HH:MM ok` present, `nothing to do now` present, `Refreshed:` absent.
- **Deviations from plan:** board wording went through two review change requests and five fresh-reader passes (see Post-Review Changes); the final sync wording names a running lock holder ("a program that is still running") instead of "protected changes" / "a task you locked from this board", and the mark clause names no key (the Space key was added, then removed because marking is refused under the details dialog and hidden in the In-Flight / By-Topic / By-Trail views). The recipe and test landed as planned.
- **Issues encountered:** the failure was not the suspected t2416_3 wording change: the replay passes from the CLI and fails only under pytest, where the sitrep startup toast is laid out wider than the pane and clipped at the right edge ("Nothing new to har"), so the case-sensitive `harvest` wait never matched. Waiting on the left-edge header tail plus a toast-covered row tail is immune to the clipping.
- **Key decisions:** wait on state the clipping cannot hide (header tail, row tail) and check it again on the exact exported frame (`expect`) and in pytest (frame assertions), rather than on right-edge toast text. Negative control: the three assertions were applied to the toast-covered pane text captured under pytest during diagnosis and failed as intended (`nothing to do now` missing, `Refreshed:` present). Acceptance: the pytest case passed twice (79s, 86s); standalone `replay --scene sitrep_window --no-keep` STAGED; `check_screenshots.py` passed; `check_links.py --build` passed after every page edit.
- **Documentation review:** `website/content/docs/tuis/board/_index.md` (main-concept): level=ok, prose=ok, reader=subagent (5 passes; the 5th on the final wording read both changed passages correctly), claims=ok (basis `.aitask-scripts/board/aitask_board.py`, `.aitask-scripts/aitask_sync.sh`, `.aitask-scripts/lib/pid_anchor.sh`). Unresolved findings and dispositions: (a) "C commits every modified task" vs sync's skip — left as is, accurate: C commits what the user confirms in its commit dialog (`aitask_board.py` `action_commit_all`), the skip is sync's automatic sweep only; (b) whether a person's / remote / exited lock counts as "a program that is still running" — left as is: "such as" is one example and the linked how-to gives the full rule; (c)–(h) on text t2539 did not change — lead-in "From the board and from the details dialog you can:" covers non-dialog actions; views never listed and sync key not named; pick key / lock email unexplained; `?` in-place editor vs help screen; column vs status and first-launch column count; details too fine for main-concept (double cyan border, coloured column header, "Header: the title bar", footer-rows link) — left as is here and listed under Upstream defects. No page deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py:1179-1196 — under a pytest-started tmux server the startup harvest/refresh toast (and footer) is laid out wider than the pane and clipped at its right edge until a later reflow; a resize/layout race in the sitrep TUI (or Textual), worked around in the sitrep_window recipe by waiting on left-edge text`
  - `website/content/docs/tuis/board/_index.md:48-56 — pre-existing main-concept gaps a fresh reader hit on every pass: the "From the board and from the details dialog you can:" lead-in covers actions that do not work from the dialog (marking, column editing, sync); views are never listed and the sync key is never named; "pick" and the lock email are unexplained; "?" reads as an editor, not a help screen; column vs status is unclear; several details are too fine for the level`
