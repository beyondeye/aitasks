---
Task: t2408_fix_screen_recording_skill_contradicted_facts.md
Base branch: main
Output branch: main
---

# t2408 — Fix screen-recording skill facts the code contradicts

## Context

t2258_13 corrected the website pages for the Screen Recordings workflow against
the code. It left these out of scope, and they still state facts the code
contradicts: the skill source (`.claude/skills/aitask-screen-recording/SKILL.md`)
and its reference `references/animation.md`, one code comment, one generated
warning, and a few sentences on the site pages. This task aligns them with the
code.

### Facts verified in the code

- **Cuts** (`video_prep.py:1720`): `last - first + 1 < args.min_frames and first > 0`.
  `first` indexes the kept frames of the **scanned span**: the video, or, with
  `--range`, the trimmed range (`trim=` in `head`, `video_prep.py:1709-1714`).
  `motion_segments` (`vp_core.py:696-714`) sets `first = 0` when the first kept
  change lies within `--gap` (0.12 s) of the span's opening frame: a **grouping
  heuristic**, not proof that the span starts in motion. (A clip with a 50 ms
  still lead-in gets it, with its first changed frame at 67 ms.) Such a segment is
  never a cut, whatever its length. It is assigned the note `video starts
  mid-motion: progress is relative to frame 0` (`video_prep.py:1730`), **also
  under `--range`**, which overstates the heuristic. Like every segment it is measured only when its decoded span holds
  ≥ 3 frames; otherwise its row says `fewer than 3 frames in the window`
  (`video_prep.py:1757-1759`). **The note is printed only in a measured segment's
  detail section** (`video_prep.py:2073-2074`), and error rows skip that section
  (`:2048-2049`). So a short opening segment shows only the `fewer than 3 frames`
  row and no note.
- **Full-screen timing**: the generated warning (`vp_core.py:1173-1174`) says
  `timing is reliable`. It can appear alongside an image-folder gap warning and
  `unreliable (gap before the motion)`. Then the visible duration's ± can be
  large (e.g. 234 ms ± 200), so the timing holds only within the reported ±, and
  the gap warnings take precedence.
- **Cut summary line** (`video_prep.py:2027`): the label `single-frame changes
  (instant cuts, clock ticks, cursor blinks; not analysed)` is hard-coded. With
  `--min-frames 100` it lists multi-frame motions under that name.
- **Overshoot**: only `p_edge` can exceed 1 (`vp_core.py:794-806`). `p_blend` =
  1 − mad(frame,E)/mad(S,E) cannot.
- **Signal choice** (`vp_core.py:1155-1163`): `blend` is chosen when `--signal
  blend` is given, or under `--signal auto` when there is no track or its spread
  is > 0.25. Under `--signal edge` the track is used whenever one exists, whatever
  its spread. With no track there, the code falls back to blend and warns `no edge
  motion found; falling back to the blend signal`.
- **Fades**: `p_blend` equals the mix fraction exactly only when every frame is a
  linear mix of S and E (`references/animation.md` §3 derivation). Nothing checks
  that, so "exact for fades" is conditional.
- **grow/shrink**: both edges move; nothing requires centring (`vp_core.py:808-827`).
- **Visible duration**: `times[lm+1] - (times[fm] - dt)` (`vp_core.py:1185`) →
  D = B − A + F. A, B and F are printed in recording time; the `->` value is
  divided by `--time-scale` (`video_prep.py:2092-2094`). The reported ± is
  `duration_uncertainty` = max(F, step into the first changed image, step into
  the settled image) (`video_prep.py:1665`). That is one interval for a clean
  recording, wider around image-folder gaps (e.g. 217 ms ± 200 at F = 16.7 ms).
  `references/animation.md` §4 already describes both correctly.
- **Sheet tokens**: only the `bug` (`video_prep.py:1570`) and `sheet` (`:2323`)
  summaries print a sheet token cost. `anim` prints none.
- **Untimed sheet tiles**: line 2 of their label reads `no time in name`
  (`video_prep.py:2221`). Line 1 is `#order name`, like every other tile. The
  generated warning at `video_prep.py:2301` still says "labelled by index only".
- **Ports need no change.** `.agents/skills/aitask-screen-recording/SKILL.md` and
  `.opencode/skills/…/SKILL.md` are 17-18-line wrappers pointing at the Claude
  source, so no port follow-up tasks are needed.
- **Tests**: no test pins any wording changed here (searched `tests/` for
  `mid-motion`, `covers almost`, `proxy unless`, `index only`, `single-frame changes`). `test_screen_recording_cli.py:281`
  asserts `NotIn "single-frame changes"`, and the summary label stays as it is,
  so that assertion stays meaningful.

## Decisions

- **`SHEET_MAX_EDGE`**: keep `1600` and fix the comment. Lowering it to 1568 would
  not meet the standard tier anyway, whose token limit is 1568: a 1568×1568 sheet
  costs 56×56 = 3136 tokens. Meeting that limit would take ~1100 px sheets, a
  behaviour change.
- **Generated strings that state the false claims are fixed in code**, each a
  single literal that no test pins:
  - the sheet warning (`video_prep.py:2301`): "labelled by index only";
  - the opening-segment note (`video_prep.py:1730`): it asserts the video starts
    mid-motion;
  - the full-screen warning (`vp_core.py:1173-1174`): "timing is reliable".
  The warnings keep their prefixes (`… images carry no time in their names`,
  `the change covers almost the whole region (full-screen transition?):`), so the
  docs' warning-table keys still match.
- **Cut summary label (`video_prep.py:2027`)**: **deliberately retained**. Renaming
  it is a behaviour change, and the docs now say the line keeps its name whatever
  the threshold.
- **`--min-frames` help (`video_prep.py:2437`)**: **deliberately retained**. "segments
  with fewer changed frames are listed as cuts" is true apart from the opening-span
  exception, which the docs explain.
- **`aidocs/screen_recording_skill_design_review.md:39`** ("exact for fades"):
  **deliberately retained**. It is a historical design-review record, not guidance.

## Steps

1. **Code strings** (no logic change)
   - `video_prep.py:47` comment →
     `# sheet long-edge cap; can exceed the standard tier's 1568 px / 1568-token limit (core.READER_TIERS), so pre-4.7 models may downscale a sheet`
   - `video_prep.py:2301` warning: replace `labelled by index only` with
     `labelled "no time in name"`. The rest of the string is unchanged.
   - `video_prep.py:1730` note →
     `"may start mid-motion: the first change is within --gap of the span's first frame; progress is relative to frame 0"`
   - `vp_core.py:1173-1174` warning →
     `"the change covers almost the whole region (full-screen transition?): the curve shape is only a proxy unless it is a cross-fade; the timing holds within the visible duration's ±, and a gap or unreliable-fit warning takes precedence"`
   - `vp_core.py:701-702` docstring → "first == 0 means the first change lies
     within gap_max of times[0], so the opening frame is grouped into the first
     segment and serves as its start (reference) picture. The span may have
     started mid-motion, or after a still lead-in shorter than gap_max; nothing
     here tells which."

2. **`SKILL.md` "Read the results" (~:65-70)**
   - Item 2: "One Read each. They stay within 1600 px on a side, which can exceed
     the standard tier's limit, so models before Claude 4.7 may see a sheet
     downscaled. The `bug` and `sheet` summaries estimate their token cost; `anim`
     gives none. Every label fits its cell, …" (rest unchanged).
   - Item 3: "**Single frames**, only the ones you need in detail. Each image costs
     about ⌈w/28⌉·⌈h/28⌉ tokens, so whether a frame costs more or less than a
     sheet depends on the two images' sizes. Open frames selectively, and crop
     with `--roi`."

3. **`SKILL.md` "Anim mode" (~:134-161)**
   - Step 1: "Segments with fewer than `--min-frames` (2) changed frames are
     listed as cuts, not analysed, on the summary's `single-frame changes` line
     (that name is kept whatever the threshold). The exception is a segment that
     begins at the start of the scanned span (the video, or the `--range` start):
     it is never a cut. Any segment is measured only when its decoded span holds
     at least 3 frames. A measured opening segment also gets the note `may start
     mid-motion`, which means only that the first change came within `--gap` of
     the span's first frame, not that the span provably started in motion. A short
     one shows only `fewer than 3 frames in the window`, with no note. If a
     `--range` cut off the still lead-in, widen it."
   - Step 3: "Overshoot reads above 1." → "On the edge signal an overshoot reads
     above 1; the blend signal never exceeds 1."
   - `grow`/`shrink`: "both edges move, so the changed area grows or shrinks
     along that axis. Approximate near the ends."
   - `fade/blend`: "the blend signal was fitted. That happens when `--signal
     blend` was given, under `--signal auto` when no edge could be tracked or the
     travel estimate varied by more than 25 %, or under `--signal edge` when no
     edge could be tracked at all (warning `no edge motion found; falling back to
     the blend signal`; otherwise `--signal edge` keeps the track). Exact only
     when every frame is a linear mix of the start and end pictures (a plain
     opacity fade or cross-fade). Otherwise it is the curve of the overall picture
     change. For a full-screen push or slide the curve shape is only a proxy, and
     the timing is as good as the visible duration's ±: quote that ±, and if a
     gap or `unreliable (gap before the motion)` warning is present, it takes
     precedence over the full-screen warning."
   - Spread warning bullet: unchanged.
   - Durations: "*Visible duration* runs from one frame interval before the first
     changed frame to the settled frame. The summary's `visible change` line shows
     the first changed frame A, the settled frame B and the frame interval F in
     recording time; the value after `->` is D = B − A + F divided by
     `--time-scale`. Quote it with the ± the segment table reports: one frame
     interval for a clean recording, wider around gaps in an image folder." The
     next sentence ("It reads short when …") stays unchanged.

4. **`.claude/skills/aitask-screen-recording/references/animation.md`**
   - §1: after the cut sentence, add the opening-span exception, the ≥3-decoded-frames
     rule, the fact that the note is printed only for a measured opening segment,
     and the hard-coded summary line name (same facts as step 3).
   - §7 "Video starts mid-motion" row → situation "First change within `--gap` of
     the span's first frame (the span may start mid-motion)". What you get →
     "note `may start mid-motion` (measured segments only; a short opening segment
     shows just `fewer than 3 frames in the window`); progress relative to frame
     0". What to do → "widen `--range` to include the still lead-in; if the
     recording itself starts in motion, re-record with a still second before the
     animation".
   - §7 "Full-screen push/slide" row: "correct timing" → "timing within the
     visible duration's ±; a gap or `unreliable` warning takes precedence".
   - §3 blend bullet "**Exact** for a cross-fade or opacity change, where the image
     is a linear mix of S and E." → "**Exact only when** every frame is a linear
     mix of S and E (a plain cross-fade or opacity change). Nothing checks this,
     so a fade combined with other change reads as a proxy."
   - §3 kinds table: `grow` example "centred scale-up" → "scale-up (both edges
     move; no centring needed)", and the same for `shrink`. `fade/blend` accuracy:
     "exact for fades" → "exact only for a linear mix of S and E; otherwise the
     overall picture change".
   - §3 "Over 0.25 makes `--signal auto` fall back to blend." → append
     "`--signal edge` keeps the track; with no track at all it falls back to blend
     with a warning."

5. **`website/content/docs/skills/aitask-screen-recording.md`**
   - :102 `--min-frames` row: "Segments with fewer changed frames are listed as
     cuts on the summary's `single-frame changes` line, whatever the threshold. A
     segment at the start of the scanned span is never a cut."
   - :137 "…and are labelled by index only;" → "…and their label's time line reads
     `no time in name`;"
   - :430 meaning: "Segments with fewer than `--min-frames` changed frames (one
     frame at the default) are listed, not measured. The line keeps this name
     whatever the threshold."
   - :432 "they come last, labelled by index only" → "they come last, with `no
     time in name` as their label's time line"
   - :394 full-screen row meaning: "the timing is reliable" → "the timing holds
     within the visible duration's ±; a gap or `unreliable (gap before the
     motion)` warning in the same summary takes precedence"
   - :397 row key → `note: may start mid-motion: …`. Meaning → "The first change
     came within `--gap` of the scanned span's first frame (the recording, or the
     `--range` start). The motion may have begun before the span, or just after
     a short still lead-in; progress is relative to the span's first frame.
     Printed only for a measured segment; a short one shows `fewer than 3 frames
     in the window` instead". Action → "Widen `--range` to include the still
     lead-in; if the recording itself starts in motion, re-record with a still
     second before the animation".

6. **`website/content/docs/development/screen-recording-analysis.md`** step 1:
   "A segment that begins at the first frame of the video is never a cut" → "A
   segment that begins at the start of the scanned span (the video, or the
   `--range` start) is never a cut, whatever its length. "Begins at the start"
   means its first change lies within `--gap` of that frame, a grouping
   heuristic: a clip with a short still lead-in qualifies too. When it is measured
   it carries the note `may start mid-motion` (also under `--range`); a short one
   shows only `fewer than 3 frames in the window`. If a `--range` cut off the
   still lead-in, widen it." Add "whatever the threshold"
   to the line-name sentence. In the kinds table's `fade/blend` row:
   - Causes: "`--signal blend` was given; under `--signal auto`, no edge could be
     tracked … or the travel estimate varied by more than 25 %; or under `--signal
     edge`, no edge could be tracked at all (with a warning)".
   - Accuracy: "Exact only for a linear mix of the start and end pictures;
     otherwise the curve of the overall picture change. For a full-screen push or
     slide the curve is only a proxy, and the timing holds within the visible
     duration's ±; a gap or `unreliable` warning takes precedence".

7. Step 9 (Post-Implementation): commit
   `bug: Align screen-recording skill, reference and generated warnings with the code (t2408)`,
   then archive per the workflow.

## Verification

- Search for the claims that should be gone (each pattern must have no hits in
  these files):
  `grep -n "Single-frame changes are listed\|centred scal\|centred grow\|Exact for fades\|exact for fades\|downscale limit\|index only\|roughly as much\|from the first changed frame to\|timing is reliable\|timing is still right\|correct timing\|begins at the first frame of the video" .claude/skills/aitask-screen-recording/SKILL.md .claude/skills/aitask-screen-recording/references/animation.md website/content/docs/skills/aitask-screen-recording.md website/content/docs/development/screen-recording-analysis.md .aitask-scripts/screen_recording/video_prep.py .aitask-scripts/screen_recording/vp_core.py`
  and, for phrases split across Python literals, `grep -n "is reliable\|video starts mid-motion\|video started mid-motion" .aitask-scripts/screen_recording/*.py`
  - One exception is expected: `SKILL.md` ~:395 "a centred grow" describes a
    **test fixture** (the CLI tests' synthetic clip) and stays. Check it by hand.
  - Hits that are retained on purpose and are not this search's targets: the
    `--min-frames` help at `video_prep.py:2437`, the summary label at
    `video_prep.py:2027`, and `aidocs/screen_recording_skill_design_review.md:39`.
- `grep -n -i "mid-motion"` over the four doc files above (skill, reference, both
  site pages): every hit must (a) describe the note as the within-`--gap`
  heuristic, (b) say it appears only for a measured segment, and (c) offer
  widening `--range`. A table row counts when its own cells say so. Steps 3, 4, 5
  and 6 each carry all three.
- **Rendered-summary check** (scratch script under the session scratchpad, using
  `magick`): build two PNG folders named `f<NNN>_<s.mmm>s.png` at 60 fps.
  - **(A)** A full-screen grey cross-fade (whole frame changes, no edge) with
    ~12 frames deleted just before the motion. Run
    `./.aitask-scripts/aitask_screen_recording.sh anim <A> --out <scratch>/A`.
    `summary.md` must show the new full-screen warning text (the precedence
    clause), `unreliable (gap before the motion)` and the gap warning, and no
    `timing is reliable`.
  - **(A)** also: the segment table's ± must be the widened value, not one frame
    interval, matching the new skill wording.
  - **(B)** 3 still frames (50 ms) then a cross-fade. `summary.md` must show
    `note: may start mid-motion: the first change is within --gap …`.
- `python3 tests/test_screen_recording_core.py` passes.
- `python3 tests/test_screen_recording_cli.py` passes (needs ffmpeg). It exercises
  the sheet path whose warning string changed.
- `cd website && python3 check_links.py --build` passes.
- `grep -n "± one frame" .claude/skills/aitask-screen-recording/SKILL.md`: any
  remaining hit must be qualified by the reported ± (gaps widen it).
- Re-read each edited sentence against the cited code line.

## Risk

### Code-health risk: low
None identified. The code changes are a comment, a docstring and three
user-facing message literals, with no logic change, and no test pins them.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-03 09:40)
- **Requested by user:** (a) the new full-screen warning's "timing holds within the visible duration's ±" over-claims: a gap-free fade whose slow start stayed under the detection threshold reported 334 ms ±17 ms for a 517 ms motion; (b) progress 0 is the first decoded frame, which under `--range` can already be partway through the motion, not "the still picture before the motion".
- **Changes made:** `vp_core.py` full-screen warning now reads "use the visible duration and its ±, which can read short when a slow start or end changes too little to be detected; a gap or unreliable-fit warning takes precedence"; the same wording replaces "timing holds within…" in SKILL.md (fade/blend bullet), `references/animation.md` §7, the skill page warnings row and the analysis page kinds table. SKILL.md step 3 and `references/animation.md` §2 define progress 0 as the first decoded frame, normally the still picture, possibly partway through the motion.
- **Files affected:** `.aitask-scripts/screen_recording/vp_core.py`, `.claude/skills/aitask-screen-recording/SKILL.md`, `.claude/skills/aitask-screen-recording/references/animation.md`, `website/content/docs/skills/aitask-screen-recording.md`, `website/content/docs/development/screen-recording-analysis.md`
- **Concern resolutions:** (a) fixed (code string + 4 doc mirrors); (b) fixed (SKILL.md step 3, animation.md §2; the analysis page step 3 already said "first decoded frame").

### Change Request 2 (2026-12-04 08:10)
- **Requested by user:** `references/animation.md` §2 said S is partway through the motion *whenever* the note is present; a clip with three identical opening frames gets the note too.
- **Changes made:** §2 now says S *can* be partway through the motion with that note, and only then does progress cover just the rest; SKILL.md step 3 phrased the same way ("only in that case").
- **Files affected:** `.claude/skills/aitask-screen-recording/references/animation.md`, `.claude/skills/aitask-screen-recording/SKILL.md`
- **Concern resolutions:** fixed (skill and reference only; no site page touched).

## Final Implementation Notes
- **Actual work done:** All plan steps 1–6 implemented as written. Code (strings/comments only, no logic): `SHEET_MAX_EDGE` comment; sheet warning "labelled 'no time in name'"; opening-segment note "may start mid-motion: the first change is within --gap of the span's first frame; …"; full-screen warning rewritten (final wording per Change Request 1); `motion_segments` docstring. Skill source and `references/animation.md` aligned with the code for cuts, the opening-segment heuristic, overshoot, grow/shrink, fade/blend (incl. `--signal edge` fallback and linear-mix exactness), visible duration (A/B/F recording time, `->` ÷ `--time-scale`, reported ±), sheet sizing/cost, progress 0. Both site pages aligned (options table, untimed labels, warnings table rows, analysis-page step 1 and kinds table).
- **Deviations from plan:** The sheet warning uses single quotes (`'no time in name'`) — the planned double quotes broke the surrounding Python literal. Added "widen `--range`" to `references/animation.md` §1 so every mid-motion mention carries it. Post-review timing and progress-0 wording replaced the planned "timing holds within the ±" (see Post-Review Changes).
- **Issues encountered:** None beyond the quoting slip (caught by an `ast.parse` check).
- **Key decisions:** `SHEET_MAX_EDGE` stays 1600 (1568 px would still exceed the 1568-token limit: 56×56 = 3136); the hard-coded `single-frame changes` summary label and the `--min-frames` help are retained and documented; `aidocs/screen_recording_skill_design_review.md:39` retained as historical. The Codex/OpenCode files are wrappers pointing at the Claude source, so no port tasks.
- **Verification:** stale-claim greps clean (only the "centred grow" test-fixture line, by design); `tests/test_screen_recording_core.py` 123/123 OK; `tests/test_screen_recording_cli.py` 133/133 OK (before the final warning-wording change; no test references that warning); `check_links.py --build` SWEEP: PASSED; scratch fixtures: (A) full-screen fade with 12 frames deleted before the motion → new full-screen warning + gap warning + `unreliable (gap before the motion)` + ±217 ms; (B) 50 ms still lead-in → `note: may start mid-motion: …`. Fixture generator (session scratchpad, not kept): 60 fps `magick -size 180x320 xc:gray(V)` frames named `fNNN_<s.mmm>s.png`, V a linear 40→200 ramp over 18 frames; A = 30 still + ramp + 30 still with frames 18–29 removed; B = 3 still + ramp + 30 still; run `./.aitask-scripts/aitask_screen_recording.sh anim <dir> --out <out>`.
- **Documentation review:** `website/content/docs/skills/aitask-screen-recording.md` — level=ok prose=ok reader=not-run(not-beginner) claims=ok, 0 unresolved; `website/content/docs/development/screen-recording-analysis.md` — level=ok prose=ok reader=not-run(not-beginner) claims=ok, 0 unresolved (round 2, after Change Request 1; unchanged by Change Request 2). No page deleted or renamed.
- **Upstream defects identified:** None
