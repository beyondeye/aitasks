---
Task: t2441_regenerate_sitrep_window_screenshot_without_p_hint.md
Base branch: main
Output branch: main
---

# t2441 — Regenerate the sitrep window screenshot without the `P:parked/frozen` hint

## Context

t2418 removed the minimonitor's `P:parked/frozen` key hint, and t2424 regenerated the
two minimonitor screenshots. `website/static/imgs/aitasks_sitrep_tui_main_view.svg`
(scene `sitrep_window`, page `website/content/docs/tuis/sitrep/_index.md:12`) still
shows the hint in its full-height minimonitor pane (`grep -c parked/frozen` = 1).

Two notes on the task (from t2513 and t2416_3; both acknowledged, both advisory)
report that `sitrep_window` no longer replays. Step 2 of the recipe,
`wait: {text: harvest, pane: agent-sitrep.1}`, times out after 30 s, even in a clean
tree. A recipe repair is therefore likely, followed by an image-only apply.

### What the code says (verified while planning)

- **Recipe** (`website/screenshots/scenes/sitrep_window.yaml`, recorded in
  f7367ae8a, 2026-11-22): it waits for `harvest`, then for its absence. Waits are
  case-sensitive substring matches. `--gone` returns on the **first** screen it
  reads without the text (`session.wait`, `website/screenshots/session.py:606`), so
  on its own it proves nothing about what happened before.
- **Startup run since t2410 (7a8cc524f)** (`sitrep_tui_actions.py:1154-1193`): a
  transient banner shows `1/3 Harvesting` → `2/3 Checking for crashes` →
  `3/3 Refreshing items`. The subprocess timeouts are long:
  `HARVEST_ALL_TIMEOUT = 300`, `HARVEST_CRASHED_TIMEOUT = 120`
  (`monitor/sitrep_close.py:74-79`), and refresh `REFRESH_TIMEOUT = 75`
  (`REFRESH_BUDGET = 60`). The worst case is about 495 s.
- **Completion verdict, lasting:** the header gains
  `· refreshed HH:MM ok` when the harvest, the crash check and the refresh are all
  ok, and `· refreshed HH:MM with errors` otherwise (`sitrep_tui_app.py:1096-1098`).
  `refreshed` is not a substring of the banner's `Refreshing`.
- **Completion toast, transient:** the three verdicts joined by ` · `. Harvest:
  `Nothing new to harvest`, `Harvested: …` or `Harvest failed: …`. Crash check:
  `Recovery: nothing in flight`, … or `Recovery check failed: …`. Refresh:
  `Refreshed: N checked, M changed[, K not verified][, K not reached]` or
  `Refresh failed: …`. The toast is a **warning** when the run failed **or** when
  it is a successful *partial* refresh (`not verified` / `not reached`). The header
  verdict `ok` covers that partial case, so a warning toast alone is not a failure.
- **Lowercase `harvest`** appears only in the toast, after all three steps. A run
  longer than 30 s therefore times out the old step 2. That is the hypothesis step 2
  tests.
- **Ordering at completion:** the `finally` block clears the banner, then
  `_render_header()` writes the verdict, then `notify()` posts the toast, all in one
  coroutine (`sitrep_tui_actions.py:1182-1193`). Once `refreshed` is on screen, the
  banner (`1/3 Harvesting`, which also contains `arvest`) is gone and the toast
  follows at once. The toast lasts 5 s (Textual `App.NOTIFICATION_TIMEOUT`); waits
  poll every 0.2 s (`session.POLL_INTERVAL`).
- **Every harvest verdict contains `arvest`** (`Nothing new to harvest`,
  `Harvested: …`, `Harvest failed: …`), and so does every toast.
- **`r` is a new run:** `action_harvest_refresh` starts a fresh harvest + crash
  check + refresh (`_harvest_refresh(show_panel=True)`). Its result dialog reports
  that run, not the startup run.
- **Page drift:** the page now says "The last tab lists the work directions" (the
  Directions tab, t2335_5). The recipe's `illustrates` predates it.
- **Frame text:** `svg_plain_text` (`website/screenshots/svg_export.py:75`) rebuilds
  each row of an exported SVG by column. All frame checks below use it, never a raw
  grep on the SVG.

## Capture source and gates (carried over from t2424, `aiplans/archived/p2424_*.md`)

The shared checkout has uncommitted edits by other sessions in
`.aitask-scripts/monitor/*` and `.aitask-scripts/sitrep_tui/sitrep_tui_model.py`, and
the tool copies `.aitask-scripts` from the checkout it runs in. So every capture runs
from a **clean detached worktree** at one committed revision `R`:

```bash
MAIN=$(pwd); R=$(git rev-parse HEAD)
git merge-base --is-ancestor 56ae4d585 "$R"            # R contains t2418
W=aiwork/t2441_capture
git worktree add --detach "$W" "$R"; git -C "$W" status --short   # must be empty
S="$MAIN/website/screenshots/.staging/t2441"           # private, outside the worktree
SHOTS() { (cd "$MAIN/$W" && website/screenshots.sh --staging "$S" --static "$MAIN/website/static" "$@"); }
SCN=website/screenshots/scenes/sitrep_window.yaml
SVG=website/static/imgs/aitasks_sitrep_tui_main_view.svg
PAGE=website/content/docs/tuis/sitrep/_index.md
```

- Code and pages come from `R` (`--content` defaults to the worktree's). Images go
  straight to the main checkout's `website/static`, so the manifest records the
  real destination state. Every verb goes through `SHOTS`.
- **Reading `replay` output:** `FAILED:<scene id>|…` is a capture failure.
  `STAGED:` is a success whatever the exit status. After it, `PNG:<path>` means
  inspect it with Read. `PNG_UNAVAILABLE:` or `FAILED:png|…` is a render failure:
  do not repair. Fall back to `SHOTS preview --batch <id>` and open `preview.html`
  in the browser (claude-in-chrome, new tab). If no rendering is possible, report
  "visual verification pending".
- **Settled-frame check** (every staged `sitrep_window` SVG: diagnosis, stability
  runs and the batch to apply). It is a scratchpad script,
  `<scratchpad>/settled_check.py <svg>`, outside the repo. It runs with the
  interpreter `website/screenshots.sh` uses, imports `svg_export.svg_plain_text`
  from the worktree's `website/screenshots/` and prints `SETTLED_OK` or
  `SETTLED_FAIL:<reasons>`. On the plain text:
  - **success verdict present** when the header verdict is visible at 140x42
    (established in step 2b): the regex `refreshed \d{2}:\d{2} ok\b` matches;
  - **no error verdict**: no `with errors`, `Harvest failed`,
    `Recovery check failed` or `Refresh failed`;
  - **no mid-run or toast frame**: no `arvest` (covers the banner's `Harvesting`
    and every toast), no `Checking for crashes`, `Refreshing items`, `Recovery:`,
    `Refreshed:` or `Nothing to refresh`, and none of the other toast fragments
    recorded in step 2b. Step 2b confirms that none of these occur on the settled
    screen itself;
  - no `parked/frozen`.

  The rendered image (PNG or browser) is also inspected for a banner row or a
  toast box.
- **Recipe guard, on both paths (image-only and repaired).**
  `RECIPE_OK := git -C "$MAIN" diff --quiet "$R" -- "$SCN"`. The comparison is the
  file on disk against `R`, so it catches uncommitted edits **and** commits landed
  after `R` (e.g. another session committing a recipe change while the user is
  reviewing). It runs at step 1, **immediately before every `apply`** (both
  paths), and immediately before the repaired-recipe copy. A failure before apply
  means do not apply: report, keep the batch, and stop.

## Steps

1. **Worktree, tool and inventory** (skill `aitask-docs-screenshots` Step 0/1; read
   `.claude/skills/aitask-docs-screenshots/SKILL.md`). Create the worktree as above.
   In it, run the `TOOL_PRESENT` check, `python3 website/check_screenshots.py --report`
   and `SHOTS list`. In the main checkout, save `git status --short -- website/` as
   the baseline. `$PAGE` and `$SVG` must be unchanged against `R`, and
   `RECIPE_OK` must hold. Write `<scratchpad>/settled_check.py`.

2. **Reproduce, then diagnose from launch.**
   a. `SHOTS replay --scene sitrep_window --no-keep --png`.
      - `STAGED:` (the failure does not reproduce at `R`): inspect the image against
        the page, alt and caption, and run the settled-frame check. Until 2b has
        settled the header-visibility question, read the header row in the plain
        text directly. If both pass, **skip steps 2b and 3**, and with them the
        post-phase. The recipe stays unchanged (image-only path). Record that the
        notes' failure did not reproduce, and go to step 4. Otherwise go to 2b.
      - `FAILED:sitrep_window|…`: go to 2b.
   b. **Watch a fresh discovery session from launch.** Run `SHOTS session start`
      (the recipe's dataset, size and window), the recipe's `setup` commands
      verbatim, and `run -- ./ait sitrep`. Then poll
      `SHOTS screen <id> --pane agent-sitrep.1` every ~2 s while the banner shows
      a stage, and every ~1 s from the moment the header verdict appears (the toast
      lasts 5 s). Keep a timestamped transition log: list shown; each banner stage
      with entry time; the header verdict and whether `refreshed HH:MM ok` fits at
      140x42 (fully visible, wrapped, or clipped); the toast's exact text and line
      breaks, its look (warning or info), and when it goes away; then the settled
      screen, which must contain none of the settled-frame check's forbidden texts.
      Look at `--window` once: the three-pane layout, and the minimonitor hint row
      showing `⇧↔:filter` with no `P:parked/frozen`. Keep the session for step 3.

      **Observation window.** Observe the **original startup run** from launch,
      through the header verdict, **through the toast's dismissal**, and then 10 s
      more to see the settled screen. Bound: 540 s for the run to reach a verdict
      (the ~495 s of subprocess timeouts plus margin), then 30 s for the toast and
      the settled screen. Anything not observed within the window (for example a
      toast that appeared and left between two polls, or a clipped header) is
      recorded as **missing evidence**, not guessed.

      **Classification**, from the original run's evidence, not from elapsed time
      or toast colour:
      - **Completed ok**: the header reads `refreshed HH:MM ok`. A warning toast
        that only reports `not verified` / `not reached` is a **successful partial
        refresh**, and `Nothing to refresh (…)` is a valid refresh result. Both
        still count as completed ok. This is outcome (a): a repair is possible.
        When the header is clipped, "ok" rests on the toast: all three verdicts
        were success wordings and none was a `… failed` verdict.
      - **Completed with errors**: the header reads `with errors`, or the toast
        carries a `Harvest failed` / `Recovery check failed` / `Refresh failed`
        verdict. Outcome (b), a confirmed failure: record the verdict text
        observed in the original run and report it.
      - **Still running at the bound**: the banner still shows a stage. Outcome
        (b'), a hang or slow stage, not yet a failure. Report which stage and for
        how long.

      For (b) or (b'), ask the user before going on. If more detail is wanted,
      pressing `r` afterwards opens a result dialog. That is a **separate
      reproduction**: a fresh harvest + refresh on state the first run may already
      have changed. Its output is logged and reported under that label, never as
      the startup run's result.

      Never fake the screen. Outcomes (b) and (b') are candidates for the
      workflow's upstream-defect follow-up.

3. **Repair the route** (skill Step 3 discovery loop; only for outcome (a), and only
   when 2a did not already pass).
   - **Waits: one lasting completion signal, then the toast observed and gone, in
     the same replay.** All on `--pane agent-sitrep.1`. `<T>` is 2b's measured run
     time with a 2x margin, capped at 540.

     **Header visible at 140x42 (primary route):**
     1. `wait --text "search results" --timeout 60`: the list is up.
     2. `wait --text "refreshed" --timeout <T>`: the lasting verdict is written.
        The banner is already cleared at this point.
     3. `wait --text "arvest" --timeout 10`: the toast is on screen. Every harvest
        verdict contains `arvest`, whatever the result, and the banner is gone (see
        Context). This is one read of the toast, well inside its 5 s life.
     4. `wait --gone "arvest" --timeout 30`: the toast has closed. Valid because
        step 3 of this same replay saw it, and 2b confirmed that `arvest` is not on
        the settled screen.

     Whether the verdict was `ok` is **not** a wait. The shot's expectations
     and the settled-frame check decide it: its `refreshed \d{2}:\d{2} ok\b` regex
     and the error-verdict list run on every staged SVG. No toast wording is
     required, so `Nothing to refresh (…)` and partial refreshes pass.

     **Header clipped (fallback only):** the success evidence must come from the
     toast, and **every replay must prove all three verdicts**. That includes the
     fresh replay inside `recipe save` and every later replay, because harvest,
     crash check and refresh succeed or fail independently, and a settled SVG cannot
     show a dismissed error toast. The banner's `Harvesting` rules out `arvest` as a
     wait. The success-only markers, from the verdict code (failure wordings in
     brackets):
     - harvest `<H>`: `Nothing new to harvest` or `Harvested:` [`Harvest failed:`].
       The banner's `Harvesting` matches neither.
     - crash check: `Recovery:`. Every success verdict starts `Recovery: …`
       (`nothing in flight`, `nothing crashed`, counts) [`Recovery check failed:`],
       so this one marker covers every success.
     - refresh `<F>`: `Refreshed:` or `Nothing to refresh (` [`Refresh failed:`].

     The waits are all in the same toast:
     1. `search results` as above.
     2. `wait --text "<H>" --timeout <T>`.
     3. `wait --text "Recovery:" --timeout 4`.
     4. `wait --text "<F>" --timeout 4`. Steps 3-4 read the same toast step 2 saw,
        well inside its 5 s life.
     5. `wait --gone "<H>" --timeout 30`.

     `<H>` and `<F>` are the wordings this fixture produces. The fallback may be
     saved only if, in every observed run (2b, the exploration and the fresh walk),
     `<H>` and `<F>` were the same wording and none of the three markers wrapped
     across a toast line at 140x42. Otherwise the fixture cannot supply reliable
     success markers, and that is a **report-and-stop outcome**: save no recipe,
     stage no batch for apply, and apply nothing. Report the limitation with the
     observed wordings, then run the step-5 cleanup. The task stays open until a
     route proves all three successes in every replay. There is no "accept anyway"
     option. Once that evidence exists, the normal step-4 batch approval applies
     unchanged. When the fallback is used, record "header verdict not visible;
     success shown by the three toast markers each replay waited on" in the
     approval question and in Final Implementation Notes.
   - Explore in the 2b session. Then walk the route cleanly in a **fresh** discovery
     session, take the shot, and run
     `SHOTS recipe save <id> --scene sitrep_window --replace` with these `--expect`
     texts: the existing ones (`Sitrep for lumen`, `All 4`, `Triage 1`, `Tasks 2`,
     `Watches 1`, `Decide: Should cached product images expire`, `agent-sitrep`),
     plus `Directions`, plus `refreshed` when visible. Give an `--illustrates` that
     names the Directions tab as the last tab and the finished startup refresh,
     matching the page at `R`. Save keeps `id`/`output` and replays the route in a
     fresh session before accepting it. `expect` cannot tell `ok` from
     `with errors`; the settled-frame check does (primary route), or the observed toast wording does (fallback).
   - Copy the worktree's `$SCN` to `$S/repaired/sitrep_window.yaml` at once, and
     record its sha256.

4. **Stage, review, apply** (skill Step 4; one batch per cycle,
   `E = {sitrep_window}`).
   a. `SHOTS replay --scene sitrep_window --no-keep --png` gives `BATCH:<id>`.
      **Staging gate by scene id:** the `STAGED:` ids must equal `E`, and there must
      be no `FAILED:sitrep_window`. `settled_check.py` must print `SETTLED_OK` on
      this batch's SVG. Inspect the image (PNG or the browser fallback) against
      the page at `R` (agent above, the TUI list with the tab bar including
      Directions, minimonitor on the right) and the alt and caption at
      `_index.md:12`.
   b. `SHOTS preview --batch <id>`, then **NON-SKIPPABLE** `AskUserQuestion`
      ("Apply" / "Don't apply"). The question names the batch id, `R` (short sha),
      scene → page, the absolute `preview.html` path, whether the recipe was
      repaired and why (the waits, and the updated `illustrates`/`expect`), the 2b
      classification, the stability-run results, and any pending visual
      verification.
   c. On "Apply", in the main checkout:
      - **Pre-apply checks, both paths:** `RECIPE_OK`;
        `git diff --quiet "$R" -- "$PAGE"`; `git diff --quiet "$R" -- "$SVG"`; the
        current sha256 of `$SVG` equals the manifest's recorded destination
        `{sha256}`; `git status --short -- website/` equals the step-1 baseline.
        The dirty `tuis/sitrep/reference.md` and the other pages are already in
        that baseline, and this scene writes no page. Any failure means do not
        apply: report it, keep the batch, and stop.
      - `SHOTS apply --batch <id>`. `PARTIAL:` means stop and report the paths.
        `REFUSED:` / `SKIPPED:` means report it, check the files
        (`git status --short -- website/static/imgs/`, `grep -c parked/frozen "$SVG"`),
        and start a new cycle with a new batch and a new approval; never re-apply a
        batch.
      - **`APPLIED:sitrep_window|…|pages=0` with a repaired recipe: guarded copy.**
        Re-check `RECIPE_OK`. Then copy atomically:
        `cp "$S/repaired/sitrep_window.yaml" "$SCN.t2441.tmp" && mv "$SCN.t2441.tmp" "$SCN"`.
        Then verify that `sha256($SCN)` equals the recorded repaired sha256.
      - **Reconciling a failed guard or copy:** the approved SVG is installed and
        the recipe is not. **Do not commit or archive.** Keep the batch and
        `$S/repaired/`. Report the cause and ask the user:
        - "Retry the copy" (after the conflict is resolved; the guard runs again);
        - "Restore the old image". Only when `sha256($SVG)` still equals the
          batch manifest's staged image hash, i.e. it is exactly what this run
          applied: `git -C "$MAIN" show "$R:$SVG" > "$SVG.t2441.tmp" && mv "$SVG.t2441.tmp" "$SVG"`.
          If the hash differs, touch nothing and report;
        - "Leave as is" (uncommitted, for the user to resolve).

        Remove a leftover `*.t2441.tmp` in every case.
      On "Don't apply", the batch and `$S/repaired/` stay, and their paths are
      reported.

5. **Site checks and cleanup** (main checkout):
   `(cd website && python3 check_links.py --build)`,
   `python3 website/check_screenshots.py`, and `grep -c parked/frozen "$SVG"`
   (expect 0). Then `SHOTS session stop --all`, `SHOTS session list` (must be
   empty) and `git worktree remove "$W"`. Use no `--force` unless
   `git -C "$W" status` lists only the repaired recipe, which is already in
   `$S/repaired/`. Run the cleanup on every early exit as well.

6. **Step 9 (Post-Implementation):** only when step 4c left the SVG and the recipe
   (when repaired) both installed. One commit with an explicit path list,
   `documentation: Regenerate sitrep window screenshot without P hint (t2441)`:
   `$SVG`, plus `$SCN` when it was repaired. Then archive per the workflow.

### Post-phase (risk mitigations)

1. [replay_stability_check] **When:** right after step 3's `recipe save --replace`
   succeeds and before step 4a. Skip it when no repair was needed.
   - Run `SHOTS replay --scene sitrep_window --no-keep --png` **twice**, which gives
     two separate batches that are never applied. Both must stage, and
     `settled_check.py` must print `SETTLED_OK` on **both** SVGs. Look at both
     renders for a banner row or a toast box.
   - Then, in the worktree (`cd "$MAIN/$W"`), run the live module once with the
     framework interpreter:
     `python3 -m pytest tests/test_screenshots_session_live.py -k test_the_shipped_multi_pane_recipes_replay -q`.
     It replays the other shipped multi-pane recipes too. It checks only that they
     stage; the startup state is covered by the completion waits and the two checked
     replays above.
   - If anything fails on `sitrep_window`, the route is not settled. Go back to
     step 3, save again with `--replace`, refresh `$S/repaired/`, and repeat this
     phase.
   - If another recipe fails, it is unchanged at `R` and not this task's change.
     Report it as found.
   - Record the results in Final Implementation Notes.

## Verification

- `$SVG` contains no `parked/frozen`, and `settled_check.py` printed `SETTLED_OK`
  on it (header verdict `ok` when visible; no error verdict, banner or toast). It
  was captured from the clean worktree at `R`, inspected, approved from its own
  batch preview, and `APPLIED:` once.
- `python3 website/check_screenshots.py` and `(cd website && python3 check_links.py --build)`
  pass.
- The image matches the sitrep page text, the alt and the caption at `R`.
- `RECIPE_OK` held immediately before apply. The recipe either equals `R`, or was
  repaired with completion waits (lasting header verdict, then the toast seen and gone), passed the post-phase stability runs, and
  was approved, guard-copied after `APPLIED:`, hash-verified and committed with the
  SVG.
- `SHOTS session list` is empty, the worktree is removed, and every batch is kept
  under `$S`.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: medium
- The cause of the replay failure is a hypothesis (the wait budget against the
  three-step startup run since t2410). If a harvest, crash or refresh step actually
  fails or hangs in the `agents` sample project, no honest route exists, and the
  task ends with a report instead of a new image. Step 2b observes from launch,
  bounded at 540 s, and classifies by the completion verdict before any repair;
  outcomes (b) and (b') are defined exits. · severity: medium · → mitigation: none
  (covered by plan step 2 and the workflow's upstream-defect follow-up)
- A repaired route that waits on a transient screen (a banner or a toast) could
  replay unreliably, capture a mid-run frame or an error frame, and flake the live
  suite's `test_the_shipped_multi_pane_recipes_replay`, which replays this recipe.
  · severity: low (residual — addressed by the completion waits, the
  settled-frame check, and inline post-phase replay_stability_check)
  · → mitigation: inline post-phase replay_stability_check

### Planned mitigations
- timing: post-phase | name: replay_stability_check | type: test | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: a repaired route that waits on a transient screen could replay unreliably | desc: Replay the repaired scene twice with settled-frame checks on both SVGs, then run the live multi-pane replay test once in the worktree, before staging

## Final Implementation Notes
- **Actual work done:** `website/static/imgs/aitasks_sitrep_tui_main_view.svg` regenerated through the `aitask-docs-screenshots` review/apply flow, image only (`APPLIED:sitrep_window|aitasks_sitrep_tui_main_view.svg|pages=0`). Final capture: clean detached worktree `aiwork/t2441_capture` at `R = 8c5ce54e5bab98cd8401c16b5f80eb0ee329c379` (contains t2418 `56ae4d585` and t2539's recipe commit `34f559f6c`), private staging `website/screenshots/.staging/t2441`, `--static` pointed at the main checkout. Applied batch `20261216T071741Z-f3351a` passed the staging gate (STAGED ids == {sitrep_window}, `failed: []`) and the settled-frame check (`refreshed 07:17 ok`, no banner/toast/error verdict, 0 `parked/frozen`). The PNG was inspected (minimonitor hint row shows `⇧←→:filter`; the tab bar includes `Directions 0`, matching the page), and the user approved after the preview. All pre-apply checks passed (recipe, page and SVG unchanged vs R; destination sha256 == manifest; `git status -- website/` == baseline). The installed SVG hashes to the staged image (`216d9633…`). `check_screenshots.py` and `check_links.py --build` pass. Sessions stopped, worktree removed, all four batches kept under `$S`.
- **Deviations from plan:** (1) Step 2a staged with the recipe as it stood at the first R (`45c4c7372`): the replay failure the t2513/t2416_3 notes reported did not reproduce from the CLI. So steps 2b and 3 and the `replay_stability_check` post-phase were skipped (image-only path, as the plan defines). (2) The first cycle (R=45c4c7372, batch `20261215T154437Z-226ba7`, approved) was **not applied**. The `git status -- website/` baseline check failed on unrelated trail pages, and the user chose "Apply (image only)". The recipe guard (`RECIPE_OK`) then failed immediately before `apply`: another session (t2539) was repairing `sitrep_window.yaml` uncommitted in the main checkout. Nothing was written. After t2539 committed (34f559f6c), the whole cycle was redone at R=8c5ce54e5 with a new batch, preview and approval. (3) The settled-frame checker's forbidden texts are scoped to the agent + sitrep TUI panes (left of the minimonitor border), because the minimonitor's own key hint `h:harvest` contains `arvest`. A negative control showed a TUI-pane toast is still caught.
- **Issues encountered:** Concurrent recipe repair by t2539, caught by the recipe guard as designed. Per t2539's note, the original `'harvest' never appeared` failure reproduces only under pytest: there the startup toast is laid out wider than the pane and clipped (`Nothing new to har`). That clipping is tracked as t2548.
- **Key decisions:** No recipe repair by t2441. It uses t2539's committed recipe, which waits for the header `refreshed`, the toast `Refreshed:` gone, and `nothing to do now` (the row tail the toast covers), and adds `refreshed` / `nothing to do now` to `expect`. In Step 8 the user excluded four unrelated `aidocs/` pages (another session's monitor-status work) from the doc scope.
- **Documentation review:** No documentation changed (only a generated SVG under `website/static/imgs/`).
- **Upstream defects identified:** None
