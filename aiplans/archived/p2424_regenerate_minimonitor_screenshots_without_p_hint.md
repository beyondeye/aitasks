---
Task: t2424_regenerate_minimonitor_screenshots_without_p_hint.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2424 — Regenerate minimonitor screenshots without the `P:parked/frozen` hint

## Context

t2418 removed the minimonitor's `P:parked/frozen` key hint (filtering moved into
the shift+arrow cycle). Two applied website screenshots still show the old hint:

| scene (recipe) | output | page (at HEAD) |
|---|---|---|
| `minimonitor_main_view` | `website/static/imgs/aitasks_minimonitor_main_view.svg` | `website/content/docs/tuis/minimonitor/_index.md:14` |
| `tui_switcher_from_minimonitor` | `website/static/imgs/aitasks_tui_switcher_from_minimonitor.svg` | `website/content/docs/tuis/minimonitor/how-to.md:176` |

Both recipes exist and none of their `expect:` texts mention the hint, so
replaying them against the committed TUI should already produce the fixed
image. The expected path changes **only the two SVGs**. Their markers were
applied earlier and are static-img shortcodes now, so `apply` copies images
only (`No markers — image only`) and edits no pages.

Scope (user decision): only these two. `aitasks_sitrep_tui_main_view.svg`
(`sitrep_window`) shows the same hint and goes to a follow-up task (step 5).

Flow: the `aitask-docs-screenshots` skill (`.claude/skills/aitask-docs-screenshots/SKILL.md`),
running Step 3 (repair) and then Step 4 (review/apply), limited to the two scenes.
Design record: `aidocs/framework/docs_screenshots.md`.

## Capture source: a clean worktree at a committed revision

The shared checkout carries other sessions' uncommitted edits in
`.aitask-scripts/monitor/` (`minimonitor_app.py`, `monitor_app.py`,
`monitor_core.py`, `monitor_shared.py`). The tool copies `.aitask-scripts` from
the checkout it runs in (`sample_project.REPO_ROOT` and `cli.WEBSITE` are derived
from the tool's own file path), so a capture from the shared checkout would show
uncommitted, unreviewed code. All captures therefore run from a **private
detached worktree** at one committed revision `R`:

```bash
R=$(git rev-parse HEAD)
git merge-base --is-ancestor 56ae4d585 "$R"          # R contains t2418 — must succeed
W=aiwork/t2424_capture                                # gitignored (.gitignore:18), on disk (no /tmp quota)
git worktree add --detach "$W" "$R"
git -C "$W" status --short                            # must be empty
MAIN=$(pwd)
S="$MAIN/website/screenshots/.staging/t2424"          # private staging, OUTSIDE the worktree (gitignored)
SHOTS() { (cd "$MAIN/$W" && website/screenshots.sh --staging "$S" --static "$MAIN/website/static" "$@"); }
```

- **Code and pages come from `R`.** The TUI copied into the sample project is
  `R`'s `.aitask-scripts`. `--content` stays at its default, the worktree's
  `website/content`, so the pages, alt text and captions each image is reviewed
  against are `R`'s.
- **Images go straight to the main checkout.** `--static` points at the main
  checkout's `website/static`. The manifest therefore records the destination
  state of the files that will actually be written, and `apply`'s
  `destination_modified` check protects those files. Every verb (`replay`,
  `session`, `recipe save`, `preview`, `apply`) goes through `SHOTS`, so
  staging, static and code root never disagree between calls.
- **Session isolation and batch retention.** `$S` is private to this run (a
  default-staging run enumerates only `<default>/sessions/*` and never lists
  the `t2424/` directory as a session), so `session stop --all` reaches only
  this run's sessions. `$S` sits **outside** the worktree: removing the
  worktree keeps every batch and its `preview.html`. A "Don't apply" batch
  therefore stays in staging, as the skill promises.
- **Pre-apply checks (step 3c), scoped to what is still pending.** With `E`
  being the scenes of the batch about to be applied, run in the main checkout:
  - **Pages vs the capture revision:**
    `git diff --quiet "$R" -- website/content/docs/tuis/minimonitor/_index.md website/content/docs/tuis/minimonitor/how-to.md`.
    This proves the page text is the one reviewed at `R`.
  - **Pending destinations only.** For each scene in `E` (never one already
    applied by an earlier cycle; its SVG has legitimately changed):
    `git diff --quiet "$R" -- website/static/imgs/<output>`, **and** the file's
    current sha256 must equal that scene's destination state recorded in
    `$S/<batch>/manifest.json` (`{sha256}`). The first check shows nobody else
    touched the image since `R`. The second shows the batch under review was
    staged against that same file.
  - If any of these fails, do not apply. Report it, then either recreate the
    worktree at the new HEAD (or wait for the edits to land) and redo the
    cycle for `E` against that revision.
- **Recipe repair stays private until approved.** Step 1 requires every
  in-scope recipe in the main checkout to equal `R`'s committed blob
  (`git diff --quiet "$R" -- website/screenshots/scenes/<scene>.yaml`). A local
  edit there means another session owns the recipe: stop and report. A repair
  writes only into the worktree's `website/screenshots/scenes/` (its source
  revision is `R`), and right away a copy goes to `$S/repaired/<scene>.yaml`
  so that removing the worktree cannot lose it. It reaches the main checkout
  only **after the user approved** the batch that uses it **and** `apply`
  printed `APPLIED:` for that scene. Immediately before the `cp`, re-check
  `git diff --quiet "$R" -- website/screenshots/scenes/<scene>.yaml` in the main
  checkout. If it fails, do not copy: report the conflict and leave the image
  applied but uncommitted for the user to decide. After "Don't apply", the
  repaired recipe stays only in `$S/repaired/` and is reported with its path.
- **Cleanup** (on every exit path, after `SHOTS session stop --all`):
  `git worktree remove "$W"`. Never `--force` before confirming that
  `git -C "$W" status --short` lists only things this run created (a repaired
  recipe already saved to `$S/repaired/`).

## Steps

1. **Worktree, tool and inventory** (skill Step 0/1): create the worktree as
   above. In it, run the `TOOL_PRESENT` check, `python3 website/check_screenshots.py --report`
   and `SHOTS list`. In the main checkout, save `git status --short -- website/`
   as the baseline. In the main checkout, the two minimonitor pages, the two
   SVGs and the two recipes must all be unchanged against `R`:
   `git diff --quiet "$R" -- <those six paths>`. Otherwise stop and report which
   path another session has edited.

**Reading `replay` output: separate the per-scene capture result from the PNG
result.** `cmd_replay` counts a `--png` render failure in its nonzero exit even
when the scene printed `STAGED:`. Never use the exit status alone to decide what
happened. Two kinds of `FAILED:` line exist, and the first field tells them apart:
- `FAILED:<scene id>|<where>|<reason>` (first field is a recipe id) → the
  **capture** failed: no SVG was staged, `record_failure` put the scene in the
  manifest's `failed`, and the route needs repair.
- `STAGED:<scene>|<svg>` → the capture worked, whatever the exit status. Then
  `preview_png` prints one of:
  - `PNG:<path>` → open it with Read. When the line carries the
    `rsvg-convert: NOT faithful` note, also inspect the SVG in the browser
    (below), because leading spaces are rendered wrong.
  - `PNG_UNAVAILABLE:…` **or** `FAILED:png|…` (first field is the literal
    `png`: the renderer reported success but wrote no file) → a **render**
    failure, not a route failure. The SVG is staged and the manifest has no
    failure recorded for it. Do **not** repair the recipe. Use the documented
    fallback: `SHOTS preview --batch <id>`, then open `<batch>/preview.html` in
    the browser (claude-in-chrome tools, a new tab) and inspect the staged SVG.
    If no rendering is possible at all, mark the scene **visual verification
    pending**.

Recipe repair is reserved for a `FAILED:<scene id>` capture failure, or for a
staged image that no longer matches its page at `R`.

2. **Repair-check each scene** (skill Step 3): `SHOTS replay --scene <scene> --png`,
   read as described above.
   - `STAGED:` → inspect the image (PNG, or the browser fallback). Confirm the
     minimonitor key-hint line no longer shows `P:parked/frozen`, and that the
     image still matches the recipe's `illustrates`, the page section at `R`, the
     alt and the caption. The recipe stays untouched (image-only path).
   - `FAILED:<scene id>` → inspect the kept session, then rediscover: an explore
     session, then a clean walk in a fresh session, then
     `SHOTS recipe save ... --replace` (keeps `id` and `output`). Never hand-edit
     the recipe. **A repaired recipe becomes part of this change**: save it to
     `$S/repaired/`, show it in the approval question (3b), and copy it to the
     main checkout only after its scene is `APPLIED:` (3c, guarded as above).
     It is then committed with the images (step 6).
3. **Review/apply cycle.** Start with the expected set
   `E = {minimonitor_main_view, tui_switcher_from_minimonitor}`. Each cycle
   works on the current `E`, and every cycle gets its own batch, preview and
   approval:

   a. **Stage** (skill Step 4.1): `SHOTS replay --scene <each id in E> --no-keep --png`
      → `BATCH:<id>`.
      **Staging gate (by scene id, not by count or exit status):** the set of
      scene ids on `STAGED:` lines must equal `E` exactly, and no
      `FAILED:<scene id>` capture line may appear. Render failures
      (`PNG_UNAVAILABLE:` / `FAILED:png|`) do not fail the gate, nor does the
      nonzero exit they cause. Inspect those scenes through the browser fallback.
      If the gate fails, do **not** preview or ask: repair the capture-failed
      scene(s) (step 2), then stage again into a new batch. This matters because
      `replay` prints `BATCH:` even when a scene fails, and `apply` would then
      copy the staged scenes, print `SKIPPED:` for the failed one and still
      exit 0.
      Inspect every image of **this** batch (PNG or browser fallback). These are
      the images that will be applied.
   b. **Preview + approval** (skill Step 4.2–4.3, NON-SKIPPABLE):
      `SHOTS preview --batch <id>`, then `AskUserQuestion` ("Apply" /
      "Don't apply"). The question names the batch id, the capture revision `R`
      (short sha), each scene in `E` → its page, the absolute `preview.html`
      path, any scenes with visual verification pending, any recipe repaired
      with `--replace` (and why), any scene already applied in an earlier cycle,
      and "not in this batch: sitrep_window (deferred to a follow-up)".
      "Don't apply" ends the cycle and leaves the site unchanged for the scenes
      in `E`.
   c. **Apply** (skill Step 4.4): in the main checkout, re-run
      `git status --short -- website/` and compare it with the step-1 baseline
      (the Pages rule), then run the pre-apply checks above for the current `E`.
      Only then run `SHOTS apply --batch <id>`. Let `A` be the set of scene ids
      on `APPLIED:` lines. For each scene in `A` that has a repaired recipe, do
      the guarded copy from `$S/repaired/`.
      - `A = E` (exit 0) → done.
      - `PARTIAL:` → **stop**. Show the user the listed paths (restore with git)
        and start no new cycle.
      - Otherwise (some scenes `REFUSED:` / `SKIPPED:`) → report each scene's
        line. Only the scenes in `A` were written; when `A` is empty, nothing
        was written. Confirm against the files themselves: in the main
        checkout, `git status --short -- website/static/imgs/` and
        `grep -c 'parked/frozen'` on each SVG. Then set `E := E \ A` and start a
        new cycle (3a): new batch, new preview, new approval. Never re-apply a
        batch.
4. **Site checks + cleanup** (skill Step 4.5 / Step 5), in the main checkout:
   `(cd website && python3 check_links.py --build)`,
   `python3 website/check_screenshots.py`, and `grep -c 'parked/frozen'` on both
   SVGs → 0. Then `SHOTS session stop --all`, `SHOTS session list` (must print
   nothing) and `git worktree remove "$W"`. Run the cleanup on **any** early stop
   too.
5. **Follow-up for the sitrep screenshot**: create a low-priority documentation
   task (`aitask_create.sh --batch`, labels `sitrep,website`) to replay
   `sitrep_window`. It carries the same gates: a clean worktree at a committed
   revision, private staging, the staging gate by scene id, the PNG fallback,
   and a retry set derived from `APPLIED:`.
6. **Step 9 (Post-Implementation)**: commit with an explicit path list,
   `documentation: Regenerate minimonitor screenshots without P hint (t2424)`:
   the two SVGs, **plus** any `website/screenshots/scenes/<scene>.yaml` copied
   in 3c. A recipe still equal to `R` is left out; a copied one must go in. Then archive the task and plan as the
   workflow describes.

## Verification

- Neither `aitasks_minimonitor_main_view.svg` nor
  `aitasks_tui_switcher_from_minimonitor.svg` contains `parked/frozen`.
- Both images were captured from the clean worktree at `R` (which contains
  t2418), reviewed against the pages at `R`, and applied only after the
  same-revision check passed in the main checkout.
- Across the reviewed batches, `apply` printed `APPLIED:` once for each of the two
  scene ids, and each applied batch had its own preview and approval.
- `cd website && python3 check_screenshots.py` and `python3 check_links.py --build` pass.
- Every applied image was inspected from its own batch (PNG, or the browser
  preview fallback), or was reported as visual verification pending. Each
  recipe either still equals `R`, or was repaired with `--replace`, approved,
  copied after `APPLIED:`, and committed.
- `SHOTS session list` is empty, the worktree has been removed, and every
  batch (including any not applied) is still under `$S`.

## Risk

### Code-health risk: low
None identified. Only two generated SVG assets change, plus a recipe only if a
route needs repair, and that recipe is committed alongside.

### Goal-achievement risk: low
None identified. Capturing from a clean worktree at `R` keeps other sessions'
uncommitted monitor/minimonitor edits out of the images, and the same-revision
check ties each image to the page text it was reviewed against.

## Final Implementation Notes
- **Actual work done:** Captured from a clean detached worktree `aiwork/t2424_capture` at `R = 3a607a43922bc37cf5b808c264c21e9ec7431ee9` (contains t2418 `56ae4d585`), with private staging `website/screenshots/.staging/t2424` (outside the worktree) and `--static` pointed at the main checkout. Both recipes replayed unchanged (`STAGED:` + `PNG:`, exit 0), and both PNGs were inspected. The new hint rows show `⇧↔:filter` and no `P:parked/frozen`. Final batch `20261207T092738Z-9b6e38` passed the staging gate (`STAGED:` ids == E, no `FAILED:`), and the user approved it after the preview. The pre-apply checks passed (website status equal to the baseline, `_index.md` unchanged vs R, the switcher section of `how-to.md` byte-equal to R's, and both destinations unchanged vs R and equal to the manifest's recorded sha256). `apply` printed `APPLIED:` for both scenes (`pages=0`, image-only). Both SVGs now have 0 `parked/frozen`. `check_screenshots.py` and `check_links.py --build` passed. Sessions were stopped, `session list` is empty, the worktree was removed, and all three batches were kept under `$S`.
- **Deviations from plan:** The step-1 six-path check failed on `website/content/docs/tuis/minimonitor/how-to.md`: another session had uncommitted edits to the key-hints prose (lines 202-208) that go with its uncommitted minimonitor code. Per the skill's NON-SKIPPABLE "Pages" question, the user chose "Proceed on these pages". The `how-to.md` pre-apply check was therefore narrowed to the section that holds the switcher image (`### How to Jump to Another TUI`, compared byte-for-byte with R). `apply` writes no page for these scenes. The step-2 repair-check replays used `--no-keep` (a failure would have been re-run with the session kept for inspection; none failed).
- **Issues encountered:** None in the capture route. The plan went through several review rounds: id-set staging gate, render-vs-capture failure split, `APPLIED:`-derived retry set, pending-only destination checks, a clean-revision capture source, staging outside the worktree, and a private recipe-repair handoff. None of them was exercised, because everything succeeded on the first pass.
- **Key decisions:** Scope limited to the two named screenshots (user decision). `sitrep_window` (`aitasks_sitrep_tui_main_view.svg`) shows the same stale hint and was deferred to follow-up t2441, which carries the same gates.
- **Documentation review:** No documentation changed (only two generated SVG assets under `website/static/imgs/`).
- **Upstream defects identified:** None
