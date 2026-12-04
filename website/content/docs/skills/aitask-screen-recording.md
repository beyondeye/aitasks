---
title: "/aitask-screen-recording"
linkTitle: "/aitask-screen-recording"
weight: 115
description: "Turn a screen recording into contact sheets, key frames, a timeline and measured animation timing an agent can read"
maturity: [experimental]
depth: [intermediate]
---

Turns a screen recording — `.mp4`, `.mov`, `.webm` or `.mkv` from a phone, an emulator or a desktop — into things a coding agent can actually read: a few labelled **contact sheets**, **individual frames** for close-ups, and **numbers** (timestamps, how long each screen stayed up, and for animations the measured progress curve with fitted easing). Coding agents read images; most cannot open a video file. Some agent CLIs may accept video directly, but that is unverified, and the skill does not depend on it.

Use the images for *what* is on screen and the numbers for *when* and *how fast*. An agent looking at frames cannot judge a 17 ms difference or tell CSS ease-out from Material 3 standard easing; the measurements can.

You rarely invoke the skill by name: it triggers when you mention or attach a recording ("see repro.mp4", "match this transition"). The work is done by a helper script you can also run yourself.

**Usage:**
```
/aitask-screen-recording                      # or just mention/attach a recording
./.aitask-scripts/aitask_screen_recording.sh info VIDEO
./.aitask-scripts/aitask_screen_recording.sh bug  VIDEO|IMAGE_DIR [--out DIR] [options]
./.aitask-scripts/aitask_screen_recording.sh anim VIDEO|IMAGE_DIR [--out DIR] [options]
./.aitask-scripts/aitask_screen_recording.sh frames VIDEO (--range START-END | --at T[,T...]) [options]
./.aitask-scripts/aitask_screen_recording.sh sheet DIR [--per-sheet N] [--out DIR]
./.aitask-scripts/aitask_screen_recording.sh pick DIR [--open] [--out DIR]
./.aitask-scripts/aitask_screen_recording.sh <mode> --help
```

> **Note:** Must be run from the project root directory. See [Skills overview](..) for details.

For end-to-end walkthroughs of the two use cases, see the [Screen Recordings workflow]({{< relref "/docs/workflows/screen-recordings" >}}).

## Step-by-Step

This is the flow for `bug` and `anim`. `info` is a one-shot probe: it prints the video's properties and writes no directory and no `summary.md`. `frames` is the drill-down once you know the moment: it writes exact native frames at full resolution (see [Frames](#frames)). `sheet` is the way back in for images you prepared yourself: it turns a folder of them into labelled contact sheets (see [Sheet](#sheet)). `pick` lets you choose the frames yourself: it builds a page you open in a browser and copy your selection back from (see [Pick](#pick)).

1. **Pick a mode** — `bug` for what happened, `anim` for how something moves (see [Modes](#modes))
2. **Run the helper** — with `--out` pointing at a scratch location outside the repository
3. **Read `summary.md` first** — what was found, which files to open, and any warnings
4. **Read the contact sheets** — one read each; they are sized to stay small, and a `bug` summary estimates their image-token cost
5. **Read single frames only as needed** — every image you open costs image tokens
6. **Read the data files** — `timeline.tsv` (bug) or `curve.tsv` and `fit.json` (anim), when exact values matter
7. **Report** — a bug as numbered steps citing time and frame, an animation as a duration and a named curve

## Modes

| Mode | Use it when | What it does |
|------|-------------|--------------|
| `info` | You only need the file's properties | Probes the video. Prints JSON (size, rotation, duration, frame rate, codec, audio, `creation_time`) to stdout and a one-line summary to stderr. Takes no options and writes no files |
| `bug` | You want to know what happened: a bug reproduced, a flow described | Picks the key screens — every screen that stayed up, brief flashes, samples of long motion — and writes them as frames, sheets and a timeline. Also lists every freeze, black interval and silent gap the ffmpeg detectors find, with a frame for each black interval |
| `anim` | You want to know how something moves, usually to implement it | Finds each motion, measures its progress frame by frame, and fits named easing curves, a custom cubic-bezier and a spring |
| `frames` | You want a close look at an exact moment, or frames to edit by hand and hand back | Writes every native frame of a range, or the frame on screen at given times, at full resolution, named by each frame's presentation time, with a `frames.tsv` manifest of their geometry |
| `sheet` | You have a folder of images, for example frames you cropped, annotated or thinned out by hand | Builds labelled contact sheets from every png, jpg and webp image in the folder, ordered by the time in their file names, each labelled with that time and the time since the previous image. Needs ImageMagick |
| `pick` | You want to choose the frames the agent reads yourself, by eye | Builds a static page (no server) of every frame of a `bug`, `frames` or `anim` run, or of a folder of images. You select frames, may mark a start and an end frame and drag a rectangle, then copy a plain-text block of the frames' absolute paths back to the agent. Needs only a browser |

`bug` and `anim` also take a folder of images in place of the recording, for example frames you extracted and then thinned out or edited (see [Image folder input](#image-folder-input)).

For a bug *inside* an animation, run `bug` first to find the moment, then `anim --window START-END` around it. For detail too small to read in a sheet, run `frames --at T` at the time `bug` or `anim` reported.

## Options

Every flag below appears in the helper's `<mode> --help`. Times are in seconds of the recording.

### Shared by `bug` and `anim`

These do not apply to `info`.

| Flag | Default | Effect |
|------|---------|--------|
| `--out DIR` | `$TMPDIR/video-prep/<name>-<mode>` | Output directory (see [Output layout](#output-layout)) |
| `--crop-top PX` | 0 | Ignore this many pixels at the top (status bar) when detecting change |
| `--crop-bottom PX` | 0 | Ignore this many pixels at the bottom (navigation bar) |
| `--roi X,Y,W,H` | — | Analyse only this region instead |
| `--range START-END` | whole video | Analyse only this span, e.g. `3-9.5` |
| `--decimate OPTS` | ffmpeg defaults | Change-detection sensitivity, passed to ffmpeg's `mpdecimate`, e.g. `hi=256:lo=128:frac=0.1` |
| `--fps N` | — | Image folder only, when the names carry no times: take the images in natural name order (`img2` before `img10`) at N per second. The timing is an assumption, and the summary says so |

`--roi` takes source pixels in display orientation (after any rotation), and takes precedence over `--crop-top` / `--crop-bottom`. The summary prints the factor between saved-frame and source coordinates, so you can read a region off a frame and convert it. On Android the status bar is about 3–4 % of the screen height; for an exact `--crop-top`, read its height off a saved frame and convert it the same way.

### `bug` only

| Flag | Default | Effect |
|------|---------|--------|
| `--min-dwell S` | 0.4 | A screen shown at least this long is a `state` pick |
| `--interval S` | 1.0 | During continuous change, one `motion` pick per this many seconds |
| `--brief-max S` | 0.12 | A change over within this long is a `brief` pick (flash, glitch, very quick transition) |
| `--max-frames N` | 40 | Cap on picks; extra picks are dropped and reported. Black frames rank below the first and last frame and above every other pick |
| `--per-sheet N` | 8 | Frames per contact sheet |
| `--view-size PX` | 1000 | Long edge of saved frames |
| `--extract-audio` | off | Also write a 16 kHz mono `audio.wav` when the audio track is not silent |
| `--freeze-min S` | 2 | No visible change for this long is a `freeze` row |
| `--black-min S` | 0 | Shortest black run to report; `0` reports every black frame. A run whose end was not observed is always reported |

### `anim` only

| Flag | Default | Effect |
|------|---------|--------|
| `--window START-END` | — | Analyse exactly this span as one motion; its first frame must be still before the motion and its last frame still after it |
| `--time-scale N` | 1 | The recording was made with animations slowed N× (see [Time basis](#time-basis-under---time-scale)) |
| `--signal auto\|edge\|blend` | `auto` | Which progress signal to fit. `curve.tsv` has a column for each, but `p_edge` is blank when no moving edge can be tracked (fades, cross-fades) |
| `--gap S` | 0.12 | A pause longer than this splits motion segments |
| `--pad S` | 0.25 | Seconds of context decoded around each segment |
| `--min-frames N` | 2 | Segments with fewer changed frames are listed as cuts, not analysed, on the summary's `single-frame changes` line whatever the threshold. A segment at the start of the scanned span is never a cut |
| `--max-segments N` | 8 | Cap on analysed segments; later ones are skipped and reported |
| `--max-view-frames N` | 30 | Sampling target for saved frames per segment. Long segments are thinned evenly to about this many, plus the boundary frames that are always kept (the first and last frames shown, and the first and last moving frames with their neighbours), so a segment can save a few more |
| `--per-sheet N` | 30 | Frames per contact sheet |
| `--view-size PX` | 800 | Long edge of saved frames |
| `--analysis-pixels N` | 160000 | Pixel budget per frame for measuring (more is finer and slower) |

### `frames`

`frames` takes its own set of flags; it shares none of `bug`'s or `anim`'s analysis options. Exactly one of `--range` and `--at` is required.

| Flag | Default | Effect |
|------|---------|--------|
| `--range START-END` | — | Every native frame presented from START up to, not including, END, e.g. `7-7.5`. Decoded with `-fps_mode passthrough`, so no frame is dropped or repeated |
| `--at T[,T...]` | — | The frame on screen at each time: the latest frame presented at or before it. Times that land on the same frame give one file |
| `--roi X,Y,W,H` | — | Write only this region, in source pixels in display orientation |
| `--crop-top PX` | 0 | Cut this many pixels off the top of the written frames |
| `--crop-bottom PX` | 0 | Cut this many pixels off the bottom |
| `--max-frames N` | 60 | Write at most this many frames, the earliest; the rest are reported, for `--range` with the `--range` that continues. With `--at` the cap counts distinct frames, since several times can land on one frame; the summary's table of requested times marks each time whose frame was not written, to request again in a second run |
| `--out DIR` | `$TMPDIR/video-prep/<name>-frames` | Output directory |

In `frames` the crop flags crop the *written image*. In `bug` the same flags only change what change detection looks at; `bug` frames always show the full screen. Frames are written at full resolution (scale 1).

Selection compares each frame's exact presentation time (pts × the stream's time base) with the requested times. The milliseconds in a file name, and every time the summary prints, are rounded, so they are labels rather than selectors: a rounded time passed back as `--at` can select the neighbouring frame. At 60 fps, `t00000033.png` is the frame at 33.33 ms, and `--at 0.033` selects the frame before it.

### `sheet`

`sheet` takes a folder instead of a video and shares no option with the other modes.

| Flag | Default | Effect |
|------|---------|--------|
| `DIR` | — | The folder to read. Only its top level is read; hidden files, subfolders and files other than `.png`, `.jpg`, `.jpeg` and `.webp` (any case) are ignored and counted in the summary |
| `--per-sheet N` | 8 | At most this many images on one sheet. A sheet holds fewer when the labels would not otherwise fit their cells; the summary says so |
| `--out DIR` | `$TMPDIR/video-prep/<folder>-sheet` | Output directory |

**Which names carry a time.** A file name carries a time when it starts with one of the names the helper writes — `t00007040` (`frames`), `04_5.500s` (`bug`) or `f013_0.483s` (`anim`) — followed either by the extension or by `_`, `-`, `.`, a space or `(` and anything else. So `t00007040.png`, `t00007040_annotated.png` and `t00007040 (1).jpg` all carry 7.040 s; `t7040.png`, `IMG_0042.png` and `t00007040x.png` carry none. Images with a time come first, ordered by it (equal times by name). Images without one come last, in name order with numbers compared as numbers (`b2` before `b10`), and their label's time line reads `no time in name`; nothing assigns them a time.

**What a label says.** Each tile is labelled `#order name` over `time s +N ms`:

- `+N ms` is the time since the previous image that has a time, so a deleted frame shows up as a larger step. It comes from the rounded milliseconds in the names, so it is accurate to ±1 ms.
- `first` takes the place of the `+N ms` step on the first image with a time. `no time in name` replaces the whole time line of an image without one.
- `edited` marks an image whose SHA-256 no longer matches its row in the folder's `frames.tsv` (see [`frames.tsv`](#framestsv)): its pixels changed, so its recorded geometry no longer applies. The row is found by file name, so a renamed copy has no row and gets no marker.

The summary's **Gaps** list names every step over 1.5 times the median step, when there are at least three images with a time. It is a heuristic: a large step is a deleted image, or a screen that stayed still in a variable-frame-rate recording.

**Layout.** Images of different sizes are letterboxed into equal cells, never stretched: each keeps its aspect ratio and is scaled to fit its cell, up or down. Each cell is at least as wide as its widest label, and each row leaves room for the two label lines. Both are measured with the font the labels are drawn in: ImageMagick's default font, or fontconfig's sans-serif font when the default draws no text (its font files are not installed). A file name too long for its cell is shortened in the middle with `...`. Sheets stay within 1600 px on a side. An image ImageMagick cannot read is left out and listed in the summary; the order and `+N` skip it. An animated image contributes its first frame.

### `pick`

`pick` takes a run directory or a folder and shares no option with the other modes.

| Flag | Default | Effect |
|------|---------|--------|
| `DIR` | — | A `bug`, `frames` or `anim` run directory, a `frames/` directory, or any folder of png, jpg and webp images |
| `--open` | off | Open the page in the default browser when there is a display to show it on (see [No display](#no-display)) |
| `--out DIR` | `$TMPDIR/video-prep/<name>-pick` | Output directory |

**What it reads.** A run directory is recognised before anything else, by its `run.json` or by its shape:

- a `bug` or `frames` run gives its `frames/` directory. A `bug` run's contact sheets in the run root are never taken for frames;
- an `anim` run gives every `sNN/frames/` (`w01/frames/` after `--window`), one group per segment.

Anything else is read as a folder of images, top level only. A `sheet` or `pick` output is refused, with the folder it was made from when that is known. Frames are ordered as `sheet` orders them: by the time in their names, then the untimed ones by name.

**Snapshot first.** Every image is copied into `<out>/src/` and hashed there before anything else is read, so the page shows exactly the bytes that were hashed, even if the originals change meanwhile. A name the copy block could not carry on one line (control characters, `?`, a leading `-` or `.`, and the like) is copied as `renamed_NNNN.<ext>`, never over another snapshot, and the summary lists the renames.

**On the page.** Each thumbnail is labelled like a [`sheet`](#sheet) tile: `#order name` over the time its name carries and the step since the previous frame with a time (`first` for the first, `no time in name` for an untimed one). The focused frame is shown large in the preview beside the grid.

| To… | Do this |
|-----|---------|
| Select or deselect a frame | Click it, or press <kbd>Space</kbd> on the focused frame |
| Select a run of frames | Click the first, then shift-click the last; or hold <kbd>Shift</kbd> while moving with the arrow keys, <kbd>Home</kbd> or <kbd>End</kbd> |
| Move between frames | <kbd>←</kbd> <kbd>→</kbd>, <kbd>↑</kbd> <kbd>↓</kbd> (one row up or down), <kbd>Home</kbd>, <kbd>End</kbd> |
| Mark the start or the end frame | <kbd>s</kbd> or <kbd>e</kbd>, or **Mark start** / **Mark end**, marks the focused frame and also selects it; <kbd>x</kbd> clears both marks, as does **Clear marks** |
| Draw a rectangle | Drag on the preview; <kbd>Esc</kbd> clears it, as does **Clear rectangle** |
| Add a note to a frame | Type in the note field under the preview; <kbd>Enter</kbd> or <kbd>Esc</kbd> leaves the field. Notes of frames you did not select stay out of the block |
| Deselect every frame | **Clear selection** |
| Copy the block | **Copy**, or <kbd>c</kbd> |

While the note field has the focus, the keys type into it. With <kbd>Ctrl</kbd>, <kbd>Cmd</kbd> or <kbd>Alt</kbd> held, the page ignores the keys above.

**The copy block.** The page builds a plain-text block for the agent and copies it to the clipboard. Where the browser refuses, it selects the text for you to copy.

```
# 3 frames picked in /tmp/video-prep/rec-anim-pick/index.html (set 1a2b3c4d)
# viewing range: 0.483-0.517 s (first to last selected frame; a viewing range, not a measurement window)
/tmp/video-prep/rec-anim-pick/src/s01/f013_0.483s.png	t=483 ms	first
/tmp/video-prep/rec-anim-pick/src/s01/f014_0.500s.png	t=500 ms	+17 ms	note: button starts to move
/tmp/video-prep/rec-anim-pick/src/s01/f015_0.517s.png	t=517 ms	+17 ms
# --window 0.4825-0.5175  (user-marked endpoints (unverified): start f013_0.483s.png at 483 ms, end f015_0.517s.png at 517 ms; check the anim run's own endpoint diagnostics before trusting it)
# --roi 37,151,201,243  (source-video pixels, mapped through the frames.tsv geometry of f013_0.483s.png, SHA-256 verified)
# source: anim run of /home/me/rec.mp4
```

- **Frame lines** are tab-separated. Each gives the snapshot's absolute path, the time its name carries, the step since the previous *selected* frame (`first` for the first) and your note, if any.
- **The viewing range** runs from the first to the last selected time. It is only that: the picker looks at no pixels, so it never calls a frame still or settled.
- **`--window`** appears only when you mark a start frame and an end frame, and it is labelled `user-marked endpoints (unverified)`. Its bounds are 0.5 ms before the start frame's time and 0.5 ms after the end frame's. A name's time is within 0.5 ms of the frame's exact presentation time, so `anim --window` then starts at the start frame and ends at the end frame. With marks that cannot make a window (only one, the same frame twice, an end before the start, a frame with no time in its name), the block says `# no --window:` and why.
- **`--roi`** appears for a rectangle drawn on a frame whose snapshot has the SHA-256 recorded in its `frames.tsv` row. It is mapped to source-video pixels through that row (see [`frames.tsv`](#framestsv)), rounded outward to whole pixels. Without such a row the block gives the rectangle in the image's own pixels, says so, and names the reason, and the page shows the same reason under the preview.
- **The `# source:` line** names the recording only from the absolute path and size the run recorded (`video_abspath`, `video_size` in its `run.json`). Otherwise it reads `<VIDEO>`, with the reason.

**Remembered selection.** The browser remembers the selection, marks, notes and rectangle for these exact images: the storage key is a fingerprint of the snapshot's bytes, so a page rebuilt from changed images starts empty. The page works when the browser blocks storage.

### No display

With `--open`, `pick` opens the page with `xdg-open` (Linux), `open` (macOS), or `wslview` on WSL (`explorer.exe` when `wslview` is missing). It does not try in an SSH session, or on Linux when neither `DISPLAY` nor `WAYLAND_DISPLAY` is set, or when no opener is on `PATH`. Then it prints `OPEN: not opened: …` with the reason and exits 0. The page is written either way, and `PAGE: <path>` names it.

## Image folder input

`bug DIR` and `anim DIR` run the same analysis on a folder of images as on a recording. The images are fed to ffmpeg as one stream in a private temporary directory; nothing is written into the folder.

- **What is read:** the png, jpg, jpeg and webp files at the folder's top level. Hidden files, subfolders and other files (such as `frames.tsv`) are ignored. At least 2 images are needed.
- **Timing from the names:** every name must carry a time, in one of the forms the helper writes (`t00007040.png`, `04_5.500s.png`, `f013_0.483s.png`), optionally followed by a suffix as an editor's "save as" leaves it (`t00007040_annotated.png`). The images are ordered by that time, which is in whole milliseconds. Two images with the same time, or a folder where only some names carry a time, are refused.
- **Timing from `--fps N`:** for a folder where no name carries a time. Image k is placed at k / N seconds. `--fps` is refused when any name carries a time.
- **The last image** is assumed to stay on screen for one frame interval, so the end of the analysed span is never proven.
- **Frame interval and gaps:** the frame interval is estimated from the shortest steps between images, so it stays the native one when frames were deleted. A step longer than 1.5 times it is reported as a gap, with an estimate of the frames missing. This is a heuristic: a gap is either frames that were deleted or a still screen in a variable-frame-rate recording. When every second frame is gone, the sequence looks like a recording at half the rate, and no gap is found.
- **Timing around gaps (`anim`):** the visible duration's ± grows to the longest step at either end of the motion. When the step before the first changed image is longer than the fitter's onset search (8 frame intervals), the fitted durations are marked unreliable: the summary shows `unreliable (gap before the motion)` in place of the best fit, and `fit.json` sets `fits_reliable: false` with the reason.
- **Sizes:** `anim` needs images of one size and names the ones that differ. `bug` letterboxes mixed sizes, centred and unscaled, onto a canvas as large as the largest width and height, padded in mid-grey. A letterboxed run writes no `frames.tsv`, and refuses `--roi` and the crop flags.
- **Pixel formats:** when the images decode to different pixel formats (gray and RGB, for example), they are converted to one format first, so change, freeze and black detection see one uninterrupted stream. The summary says when this happened.
- **No audio:** there is no silence detection, and `--extract-audio` is refused.

The line under the summary's title describes the folder; the Screen Recording Analysis reference lists the parts of [the summary's input line]({{< relref "/docs/development/screen-recording-analysis" >}}#image-folders-the-summarys-input-line).

## Output layout

Every `bug`, `anim`, `frames`, `sheet` and `pick` run writes a directory and prints its summary path as the last line of stdout: `SUMMARY: <path>`.

The default location is `$TMPDIR/video-prep/<name>-<mode>` (`/tmp/video-prep/…` when `TMPDIR` is unset), where `<name>` is the video's file name without extension, the folder's name for `sheet`, or the run directory's or folder's name for `pick`. `--out` overrides it. An existing non-empty directory is never overwritten: the helper writes to `<dir>-2`, `<dir>-3`, and so on instead.

The `run.json` of every `bug`, `anim` and `frames` run records the recording's provenance. `video_abspath` is its absolute path, resolved in the directory the helper ran in. `video_size` is its size in bytes. The `video` and `options.video` fields keep the path as it was given, which may be relative. `bug` and `anim` also record `input`: `video`, or `images` for a folder.

A `bug` or `anim` run on a folder of images has `video_abspath` and `video_size` set to null and records instead:

- `input_dir_abspath` and `images` (the count);
- `timing`: `source` (`filenames` or `fps`), `fps`, `resolution_ms` (1 for names), `base_interval_s` (the estimated frame interval) and `last_image_assumed_s`;
- `gaps`: one entry per gap, with the images `after` and `before` it, `at_s`, `delta_s` and `est_missing`;
- `sizes` (images per size), `letterboxed` (the canvas, or null) and `normalized` (the pixel format converted to and why, or null).

The frames' `frames.tsv` rows give `time_source` `filename` or `fps`.

**`bug`:**

```
<out>/
├── summary.md          # read first: findings, files to open, warnings
├── run.json            # options, probed video, intervals, video end, cap_hit
├── timeline.tsv        # idx, time_s, shown_for_s, why, file, kind, end_s
├── sheet_01.png …      # labelled contact sheets (needs ImageMagick)
├── frames/01_0.000s.png …   # one full-screen frame per pick
├── frames/frames.tsv   # time, pts, geometry and SHA-256 of each frame (see frames.tsv)
└── audio.wav           # only with --extract-audio and a non-silent track
```

`timeline.tsv` has two kinds of row, told apart by `kind`:

- **`frame`** — one picked frame. `shown_for_s` is how long the picture stayed until the next visible change. For a black frame that mpdecimate dropped as a near-duplicate of the frame before it, `shown_for_s` is the black run's duration from blackdetect instead, and it is empty when that run's end was not observed.
- **`freeze` / `black` / `silence`** — one detected interval. `time_s` is the start and `end_s` the end. `why` names the detector and its settings, and notes when the end was not observed (then `end_s` is a lower bound) or when a black interval got no image. `file` is a black interval's frame.

`run.json` repeats the intervals under `intervals` (`start_s`, `end_s`, `end_observed`, `duration_s`, `frame_time_s`, `file`). Alongside them it records `detectors`, `video_end_s` / `video_end_proven` (the end of the analysed video span, from the video stream's own packets), `cap_hit` (`--max-frames` removed at least one pick), `black_images_omitted` and `manifest` (the path of `frames/frames.tsv`).

The Screen Recording Analysis reference explains [how `bug` picks its frames]({{< relref "/docs/development/screen-recording-analysis" >}}#bug-mode-pick-reasons) and [how the freeze, black and silence detectors are set]({{< relref "/docs/development/screen-recording-analysis" >}}#bug-mode-freeze-black-and-silence-detection), with the summary lines they print.

**`anim`:**

```
<out>/
├── summary.md          # read first: one row per segment, fits, warnings
├── run.json            # options, probed video, segments, cuts, cap_hit, caps
└── s01/ … (or w01/ with --window)
    ├── frames/f013_0.483s.png …   # the motion plus two frames of context
    ├── frames/frames.tsv          # time, pts, geometry and SHA-256 of each frame
    ├── sheet_01.png …             # labelled contact sheets (needs ImageMagick)
    ├── curve.tsv       # every decoded frame: progress signals, bounding boxes
    ├── fit.json        # kind, durations and their ±, travel, overshoot, all fits, reliability, warnings
    └── plot.png        # measured progress with the best fits (plot.svg without ImageMagick)
```

`fit.json` gives the visible duration's uncertainty as `visible_duration_uncertainty_ms`: one frame interval for a recording, or wider for a folder of images with gaps at the motion's ends. `fits_reliable` is false, with `fits_unreliable_reason`, when the fitted durations cannot be trusted (see [Image folder input](#image-folder-input)). The Screen Recording Analysis reference explains [how `anim` finds and measures a motion]({{< relref "/docs/development/screen-recording-analysis" >}}#anim-mode-how-a-motion-is-measured), including each `kind` and the two durations.

`anim` frames show the analysed region (after `--roi` or the crop flags). `bug` frames always show the full screen, because the status bar can matter to a bug report even when it is excluded from change detection.

`anim`'s `run.json` sets `cap_hit` when a cap left something out, with the details under `caps`:

- `max_segments`: `limit`, how many segments were `skipped`, and `first_skipped_s`, the start of the first skipped one;
- `max_view_frames`: `limit` and `thinned`, one entry per segment whose saved frames were thinned, with how many were `saved`, `of` how many, and the `range` to pass to `frames --range` for every native frame of it.

The summary names a thinned segment on its own line and gives that `frames` command, with the run's region flags.

**`frames`:**

```
<out>/
├── summary.md          # read first: the request, the image budget, the frames, the geometry
├── run.json            # options, probed video, cap_hit, omitted, image_budget, requested (--at)
└── frames/
    ├── t00007040.png … # one full-resolution frame each, named by its time in ms
    └── frames.tsv      # time, pts, geometry and SHA-256 of each frame
```

A file name carries the frame's presentation time in integer milliseconds, rounded to the nearest one: `t00007040.png` is the frame presented at 7.040 s. That time comes from the frame's own presentation timestamp, never from its position times the frame rate, so a variable-frame-rate recording is named correctly. With `--at`, `run.json` lists each requested time under `requested`: the `frame_t_s` it resolved to, the `file`, `on_screen_proven` and, when that is false, `unproven_because`. A frame is proven to be on screen at T when a later frame exists, or when T falls inside the frame's own duration; that duration's end is exclusive. A time at or past the end of the last frame is an error only when the video's packets prove that frame is the last one. When ffmpeg reports no frame durations (5.1 does not), the end comes from the video's packets, which give it to 6 decimals, so a time within 2 µs of it is left unproven rather than decided. When they cannot (a raw stream without timestamps, for example), the frame is written and labelled unproven instead. `cap_hit` is set when `--max-frames` left frames out; `omitted`, `omitted_from_s` and `omitted_to_s` say which.

**`sheet`:**

```
<out>/
├── summary.md          # read first: sheets, warnings, gaps, one row per tile
├── run.json            # options, folder, untimed / unreadable / ignored files, sheets, tokens
├── tiles.tsv           # one row per tile: where it is, which file, its time and label
└── sheet_01.png …      # labelled contact sheets
```

The line before `SUMMARY:` on stdout gives the number of sheets and their approximate image-token cost. `run.json` also records `per_sheet_requested`, `tiles_per_sheet` (the tiles on each sheet) and `per_sheet_reduced`, which is true when a sheet holds fewer than `--per-sheet` images because the labels would not otherwise fit. A last sheet that is short because the images ran out does not count.

**`pick`:**

```
<out>/
├── summary.md          # read first: input, frames with and without a trusted geometry, renames
├── run.json            # options, input_layout, source, roi_trusted, roi_disabled, fingerprint, opened
├── index.html          # the page: open it in any browser (static, no server)
├── pick.json           # the data embedded in the page, for tools
└── src/                # the snapshot: every image as the page shows it (src/s01/… per anim segment)
```

Stdout ends with `pick: N frames, …`, then `OPEN: …` (`opened`, `not opened: <reason>` or `not requested`), then `PAGE: <path>`, then `SUMMARY: <path>`.

A recording whose frame size changes partway through is refused by `frames` when any frame it would write (after the `--max-frames` cut) has a size other than the probed one: ffmpeg would rescale those frames to the first frame's size, so neither their pixels nor their geometry would be true. `bug` and `anim` still run on such a recording, but write no `frames.tsv` and say why (see [Warnings and limits](#warnings-and-limits)).

### `frames.tsv`

Every `frames/` directory, in `bug`, `anim` and `frames` alike, carries a `frames.tsv` with one row per image:

| Column | Meaning |
|--------|---------|
| `file` | The image's file name, in the same directory |
| `t_ms` | Its presentation time, rounded to the nearest millisecond, the same value the file name carries |
| `pts` | Its presentation timestamp in the stream's time base, exact |
| `time_source` | `pts*time_base` when the time was computed from the time base ffmpeg reported, or `pts_time` when it came from ffmpeg's printed time instead (older ffmpeg versions print too few digits for millisecond precision past 1000 s) |
| `src_w`, `src_h` | The source video's size in display orientation, the pixels `--roi` takes |
| `crop_x`, `crop_y`, `crop_w`, `crop_h` | The region of the source the image shows |
| `out_w`, `out_h` | The image's size, read from the file |
| `scale_x`, `scale_y` | `out / crop`: 1 for `frames`, below 1 when `bug` or `anim` downscaled the frame |
| `sha256` | The SHA-256 of the image as written |

To map a point in the image back to the source: source x = `crop_x` + image x / `scale_x`, and the same for y.

**The geometry is valid only for an unedited image.** It describes the file whose hash is `sha256`. Once a frame is cropped, resized, annotated or otherwise edited, its hash changes and its geometry is unknown. A tool that maps points through this record must check the hash first.

### `tiles.tsv`

`sheet` writes one row per tile drawn:

| Column | Meaning |
|--------|---------|
| `sheet`, `tile`, `row`, `col` | Where the tile is: the sheet file, its position on that sheet, and its row and column (from 1) |
| `order` | Its number in the overall order, the `#` on its label |
| `file` | The image's exact file name in the folder. A name containing a tab, a newline or a double quote is written in double quotes, with inner quotes doubled (standard CSV quoting with a tab delimiter), and bytes that are not UTF-8 are written unchanged, so the column always names the real file. Labels and `summary.md` show tabs, newlines and other control characters as `?` |
| `t_ms` | The time its name carries, in ms; empty when it carries none |
| `delta_ms` | Milliseconds since the previous image with a time; empty for the first and for untimed images |
| `time_from` | `name:frames`, `name:bug` or `name:anim` (which name form carried the time), or `none` |
| `frames_tsv` | `match` when the image's SHA-256 equals its row in the folder's `frames.tsv`, `edited` when it differs, empty when there is no such row |
| `img_w`, `img_h` | The image's size (its first frame's, for an animated image) |
| `frames_in_file` | How many frames the file holds; only the first is drawn |
| `cell_w` | The width of the tiles on that sheet, in px |
| `fit_scale` | The factor the image was scaled by to fit its cell, keeping its aspect ratio |
| `label` | The label as drawn, its two lines joined by ` \| ` |

### Time basis under `--time-scale`

`--time-scale N` converts the numbers you implement into real time. Everything that locates a moment *in the recording* stays in recording time, so you can find it in the video and pass it back as `--window` or `--range`.

| Converted to real time (÷ N; spring stiffness × N²) | Left in recording time |
|---|---|
| `summary.md`: the visible duration and its ± frame interval in the segment table, the result after `->` on the "visible change" line, every fit row (tween duration, spring settle time, stiffness, Compose preset, SwiftUI response), and the ± an image-folder warning recommends | `summary.md`: the "starts" column, the window in each segment heading, the first-changed and settled timestamps and the frame interval on the "visible change" line, the cut times, and the step lengths in image-folder warnings (marked `(recording time)` when N is not 1) |
| `fit.json`: `visible_duration_ms`, `visible_duration_uncertainty_ms` and every `fits[]` entry (`duration_ms`, spring parameters, `compose`, `swiftui_response_s`) | `fit.json`: `window_s`, `frame_interval_ms` |
| Sheet labels: the second line, the ± ms offset from the motion start | Sheet labels: the first line, the `<t>s` timestamp |
| The plot's time axis ("ms since fitted start (real time, /N)") | `curve.tsv`: both `time_s` and `t_rel_ms` |
| | Frame file names (`f013_0.483s.png`), and the `--window` / `--range` values you pass |

Implement the converted numbers; choose `--window` and `--range` spans from the recording-time ones. The [worked example of `--time-scale`]({{< relref "/docs/development/screen-recording-analysis" >}}#anim-mode-a-worked-example-of---time-scale) applies this table to one recording.

## Warnings and limits

Each line below is printed in `summary.md` (anim warnings also appear in `fit.json`), or on stderr for errors.

| Mode | What you see | What it means | What to do |
|------|--------------|---------------|------------|
| bug | `Warning: N picks were dropped. Narrow with --range, …` | More picks than `--max-frames`; motion samples went first, then brief picks, then the shortest-lived states, then black frames | Narrow with `--range`, or raise `--interval` / `--min-dwell`, rather than raising `--max-frames` |
| bug | `Warning: N black intervals have no image (--max-frames M reached). …` | More black intervals than the budget leaves room for. Every interval keeps its row in `summary.md` and `timeline.tsv`; only the image is missing | Run again with `--range` around the listed times to see their frames |
| bug | `Nothing on screen changed in the analysed region.` | No visible change was detected by mpdecimate. The triage rows may still list black frames it treated as duplicates | Check `--range` and the crop flags; for a small change, a more sensitive `--decimate` |
| bug | `video end from container duration (not proven): …` | The end of the video stream could not be read from its packets (unknown last-frame duration, missing timestamps, or an unconfirmed timeline origin) | Intervals still going at the end are reported with the last frame as their lower bound; treat their durations as approximate |
| bug | ``(no sheets: ImageMagick `magick` not found; read frames/ directly)`` | ImageMagick is not installed. In `anim` the sheets are simply absent from each segment's file list | Read `frames/` directly, or install ImageMagick 7 |
| anim | `travel estimate varies by N% across frames: …` | More than one thing moves, or a fade is combined with the move | Rerun with `--roi` around the one element |
| anim | `the change covers almost the whole region (full-screen transition?): …` | A full-screen push or slide; the curve shape is only a proxy unless it is a cross-fade. Use the visible duration and its ±, which can read short when a slow start or end changes too little to be detected; a gap or `unreliable (gap before the motion)` warning in the same summary takes precedence | `--roi` on a strip only the incoming edge crosses |
| anim | `the picture returns to where it started (press feedback, shake, ripple?): …` | The motion ends where it began; there is no progress curve | Read the sheet; the visible duration is still given |
| anim | `no edge motion found; falling back to the blend signal` | `--signal edge` was requested but no moving edge was found | Use the blend fit, or isolate the element with `--roi` |
| anim | `note: may start mid-motion: …` | The first change came within `--gap` of the scanned span's first frame (the recording, or the `--range` start). The motion may have begun before the span, or just after a short still lead-in; progress is relative to the span's first frame. Printed only for a measured segment; a short one shows `fewer than 3 frames in the window` instead | Widen `--range` to include the still lead-in; if the recording itself starts in motion, re-record with a still second before the animation |
| anim | `N later segments skipped (--max-segments N; the first starts at T s): …` | More motion segments than the cap | Narrow with `--range`, or raise `--max-segments` |
| anim | `saved frames: N of M (thinned by --max-view-frames K); every native frame at full resolution: frames … --range A-B` | The segment's saved frames and sheet skip frames | Run the `frames` command the line gives |
| anim | `warning: N gap(s) in the sequence, steps longer than 1.5 x the F ms frame interval (heuristic: …); timing is not native-frame accurate there: after … at T s, step S ms (about K missing); …` | An image folder has steps much longer than its frame interval: frames were deleted, or the screen held still in a variable-frame-rate recording | Check the listed places; the timing there is coarser |
| anim | `duration uncertainty widened to ±X ms by a S ms step before the first changed image (frames may be missing there)` (or `into the settled image`; `S ms step (recording time)` under `--time-scale`, where ±X is real time) | In an image folder, the motion's start or end falls in a gap, so it is known only within that step | Use the ± given; extract every frame of the span again if you need native precision |
| anim | `N gap(s) inside this motion (after …): fewer points there, the fit is less constrained` | Frames are missing during the motion itself | Compare the fits' rmse; prefer the visible duration if they disagree |
| anim | `unreliable (gap before the motion)` (segment table) and `warning: fitted durations are unreliable: the motion may have started up to X ms before the first changed image (…), beyond the fitter's onset search (8 frame intervals); use the visible duration ±X ms instead` | Frames are missing just before the motion, further back than the fitter searches for its start, so a fitted duration can come out too short with a low rmse | Use the visible duration and its ±; the fits stay in `fit.json` for inspection only |
| bug | `mixed sizes (…) letterboxed onto WxH, padded in mid-grey and converted to …; the padding is part of what change and black detection see` | The folder's images have different sizes | A black image on grey padding may not count as black; review those frames by eye |
| bug | `no frames/frames.tsv (no geometry is recorded): mixed image sizes letterboxed onto a WxH canvas: …` | Letterboxed frames do not map to one source geometry | Expected; `pick` cannot map a rectangle on them |
| bug, anim | `normalised to rgb24 before analysis (…), so the detectors see one uninterrupted stream` (or `rgba`) | The images decode to different pixel formats | Nothing to do; precision beyond 8 bits per channel is reduced, and the summary says so |
| bug | `end of the analysed span assumed (not proven): image folder: the last image's display time is assumed (one frame interval)` | An image has no duration of its own | A freeze or black run still going at the last image has the last image's time as its lower bound |
| anim | `anim needs images of one size: most are WxH (N images), these differ: … Crop or scale them to one size, or review them with bug (which letterboxes mixed sizes)` (error) | Measuring motion needs one geometry | Crop or scale the odd images, or use `bug` |
| bug | `--roi / --crop-top / --crop-bottom need images of one size; …` (error) | A region would be in letterboxed canvas pixels | Drop the region flags, or use images of one size |
| bug, anim | `the image names carry no times (…); give --fps N to time them in natural name order` (error) | No name carries a time | Rename them, or give `--fps` |
| bug, anim | `N of M image names carry no time: …; rename them like the others (t<ms>.png) or move them out` (error) | Only some names carry a time | Rename or remove the listed images |
| bug, anim | `… and … carry the same time (N ms); keep one of them` (error) | Two images, often an original and its edited copy, claim one moment | Keep one of them in the folder |
| bug, anim | `--fps is only for images whose names carry no time, but …` (error) | `--fps` would discard the times the names carry | Drop `--fps` |
| bug, anim | `--fps applies only to a folder of images` (error) | `--fps` was given with a recording | Drop `--fps`; a recording carries its own times |
| bug, anim | `… decodes to more than one frame (an animated image?); keep still images only` (error) | An animated image would add frames at no named time | Export the frames you want as separate images |
| bug, anim | `this ffmpeg's concat demuxer does not keep the image times: …` (error) | This ffmpeg places the images at other times than their names give; the run stops rather than mis-time them | Check `ffmpeg -version` and try a current release, or analyse the original recording instead |
| bug, anim | `could not give the images one uniform format: …` (error) | Converting the images to one format still left ffmpeg rebuilding its filters | Convert the images to one format and size yourself |
| bug, anim | `…: no png/jpg/jpeg/webp images at its top level` (error; `(it has a frames/ folder: pass that)` when there is one) | Nothing to analyse; subfolders are not read | Pass the `frames/` folder itself |
| bug | `--extract-audio: a folder of images has no audio` (error) | There is no audio track | Drop `--extract-audio` |
| frames | `Warning: --max-frames N reached: K more frames presented from A s to B s were not written. Continue with --range …` | The range has more frames than the cap; the earliest N were written. The continuation starts strictly after the last written frame and no later than the first omitted one, so repeating it never writes a frame twice or skips one | Run the `--range` it gives for the rest, or narrow the range. When no decimal with up to 9 places fits between the two frames, the warning says so and suggests raising `--max-frames` |
| frames | `the frame at T s is WxH, but the video was probed as W0xH0: the frame size changes mid-stream …` (error) | A requested frame has another size than the probed one, and ffmpeg would rescale it | Request frames from before the change; later ones are not supported |
| bug, anim | `no frames/frames.tsv (no geometry is recorded): … the frame size changes mid-stream …` | The saved frames include one of another size, so their geometry cannot be recorded; `run.json` has `manifest: null` and the reason in `manifest_note` (anim: in the segment's warnings) | Treat those frames as possibly rescaled |
| frames | `Warning: each frame is over the standard tier's limit (long edge 1568 px, 1568 visual tokens): …` | Models before Claude 4.7 see the frame downscaled | Crop to the detail with `--roi` |
| frames | `Warning: each frame is over the high-resolution tier's limit too (long edge 2576 px, 4784 visual tokens): …` | Every model sees the frame downscaled | Crop with `--roi` |
| frames | `Warning: frames are over 3000 px on a side: …` | A request that carries more than 20 images, counting earlier images in the conversation, rejects them | Crop with `--roi`, or read only a few |
| frames | `no frame is presented in A-B s …` (error) | Nothing was presented in the range; a variable-frame-rate recording writes no frames while the screen is still | `--at A` gives the picture on screen at A |
| frames | `--at T is past the video end: the last frame is presented at A s until B s` (error; `(from the video's packets)` when ffmpeg reported no frame durations) | The video's packets prove the last frame, and T is at or after its end | Use a time before B |
| frames | `on screen at T s not proven: …` (frames table) | Nothing proves the video goes on to T: the last frame's duration is unknown, or whether a later frame exists is not known | The frame is the last one presented at or before T; check the recording's real length before relying on it |
| anim | `fewer than 3 frames in the window` (segment table) | The segment or `--window` is too short to measure | Widen `--window`, or check the frame rate |
| anim | `single-frame changes (instant cuts, clock ticks, cursor blinks; not analysed)` | Segments with fewer than `--min-frames` changed frames (one frame at the default) are listed, not measured. The line keeps this name whatever the threshold | Usually noise; crop the status bar if they are clock ticks |
| anim | `nothing changed between the first and last frame of the window` | The `--window` span has no net change | Move the window onto the motion |
| sheet | `Warning: N images carry no time in their names …` | Their names do not start with a name the helper writes; they come last, with `no time in name` as their label's time line | Rename them to keep the time at the start, e.g. `t00007040_notes.png` |
| sheet | `Warning: names of different kinds (…)` | The folder mixes `frames`, `bug` and `anim` names | Fine when they come from one recording; times from different recordings do not compare |
| sheet | `Warning: N images could not be read and are left out …` | ImageMagick cannot decode them (damaged, or not really an image) | Re-export them; the order and `+N` skip them meanwhile |
| sheet | `animated: first frame used for …` | An animated image is drawn as its first frame | Export the frames you want as separate images |
| sheet | `ignored N entries …` | Hidden files, subfolders and non-image files are not read | Move the images to the top level of the folder |
| sheet | `Warning: --per-sheet N does not fit with readable labels …` | The labels need wider cells than N images per sheet leave room for, so more sheets were written | Nothing to do; lower `--per-sheet` to choose the split yourself |
| bug, anim, sheet | `ImageMagick draws no text with its default font (a sample label measures N px wide; …), so the sheet labels would be blank; …` or `ImageMagick could not draw a sample label with its default font (…), and …` (error) | Neither the default font nor fontconfig's sans-serif font drew the label. In the first form the default font drew nothing, usually because ImageMagick's font configuration names font files that are not installed; the second carries the message magick gave for each font it tried (an unreadable font file, a security policy denying `LABEL`, …) | For the first form, check `magick -list font`, then install a sans-serif font or the fonts ImageMagick's `type.xml` names (for example gsfonts or urw-base35). For the second, act on magick's own message |
| sheet | ``sheet needs ImageMagick 7 (`magick`) on PATH …`` (error) | `sheet` draws sheets and has nothing else to offer without ImageMagick | Install ImageMagick 7 |
| sheet | `…: no png, jpg or webp images (only the top level is read)` (error) | Nothing to draw | Check the folder; images in subfolders are not read |
| sheet | `…: none of the N images could be read: …` (error) | ImageMagick could decode none of the images | Re-export them as png, jpg or webp |
| pick | `OPEN: not opened: no display: …` | An SSH session, or Linux with neither `DISPLAY` nor `WAYLAND_DISPLAY` set. The page is written anyway | Open the `PAGE:` path in a browser on a machine that can show it, or let the agent choose the frames |
| pick | `OPEN: not opened: no opener found …` | `xdg-open`, `open` or `wslview` is not on `PATH` | Open the `PAGE:` path by hand |
| pick | `source --roi disabled: no frames.tsv beside the image` / `frames.tsv has no row for …` (page and block) | Nothing records where the image came from, so a rectangle cannot be mapped to the recording | Use the rectangle as image pixels, or pick from the run's own frames |
| pick | `source --roi disabled: the image changed since extraction: its SHA-256 … differs from frames.tsv …` | The image was edited after extraction. Even a crop resized back to the same size, or a shift inside the same canvas, changes the hash. No corrected transform is accepted for an edited image | Draw the rectangle on an unedited frame, or extract the region with `frames --roi` |
| pick | `# --window A-B  (user-marked endpoints (unverified): …)` (block) | You marked a start and an end frame. Nothing checked that they are still frames | Run `anim VIDEO --window A-B` and trust it only if its endpoint diagnostics agree |
| pick | `# no --window: …` (block) | The marks cannot make a window: only one mark, the same frame twice, an end before the start, or a frame with no time in its name | Mark a start and a later end frame, both with times |
| pick | `# source: … <VIDEO> (…)` (block) | The recording cannot be named from a proven path: the run predates the recorded provenance, the file is missing, or its size changed. A run on a folder of images says `the run read a folder of images (…), not a video` | Give the agent the recording's path yourself; for a folder run, the folder named is the source |
| pick | `… is a sheet output; pick the folder it was made from (…)` (error) | `pick` reads frames, not contact sheets | Run `pick` on the folder named |
| pick | `… is a bug run, but …/frames is missing` (error) | The run's `run.json` names a mode whose frames directory is gone | Pick from a complete run |
| pick | `no png, jpg or webp images in …` (error) | Nothing to show | Check the path |

Other known limits:

- **Several video tracks in one file:** only one is analysed, the default-disposition track, or the first when none is marked default. The summary's video line names it (`video stream #N of M`).
- **`creation_time` is a poor reference for aligning logs.** Depending on the recorder, the container's `creation_time` (in `info`'s output and the `bug` summary) marks the start or the end of the recording.
- **Several elements animating at once** give a mixed curve. Run once per element with `--roi`.
- **A fade combined with movement** — fit `--signal blend` for the opacity, and `--roi` with `--signal edge` for the motion, and report both.
- **Image folders are timed to the millisecond** their names carry, or by an assumed `--fps`; they are never more precise than that, and a gap's position is only as good as the names around it.
- **Low frame rate or dropped frames** (a large frame interval in the summary) make the timing coarser. Precision is ±1 frame: ±17 ms at 60 fps. A slowed capture with `--time-scale` gives proportionally more samples.
- **Tiny motion** (a few pixels) is quantised. A tight `--roi` raises the analysis resolution, and so does `--analysis-pixels 400000`.
- **A marked `--window` at very high frame rates.** The window's 0.5 ms margins keep the neighbouring frames out while frames are more than about 1.2 ms apart (below about 800 fps). Above that, a neighbour can fall inside the window.
- **Edited images keep no geometry.** `pick` maps a rectangle to the recording only through an unedited frame's `frames.tsv` row; it accepts no corrected transform for an image you cropped or resized.
- **Material 3 emphasized easing** is a path, not a cubic-bezier, so it cannot be fitted; expect it to land between M3 standard and the custom fit.
- **Image budgets.** An image costs about ⌈width / 28⌉ × ⌈height / 28⌉ visual tokens. Claude models before Claude 4.7 downscale an image whose long edge is over 1568 px or whose cost is over 1568 tokens. Claude 4.7 and later models downscale above 2576 px or 4784 tokens. A request that carries more than 20 images rejects any image over 3000 px on a side. Contact sheets stay within 1600 px on a side, which can exceed the standard tier's limits, so models before Claude 4.7 may see a sheet downscaled; the `bug` and `sheet` summaries estimate their token cost, and an `anim` summary gives none. A frame `bug` or `anim` saves has a long edge of at most `--view-size` (1000 or 800 px by default), since larger frames are downscaled to it; whether it costs more or less than a sheet depends on the two images' sizes, which the formula above turns into tokens. A full-resolution `frames` frame can cost far more: a 1080×2400 phone frame is about 3354 tokens, and the summary warns about each limit it crosses. Read frames selectively, and crop with `--roi`.

## Requirements

- **ffmpeg and ffprobe 5.1 or later** on `PATH` — required. They are not installed by `ait setup`; install them with your system's package manager.
- **ImageMagick 7** (`magick`) — optional. Without it there are no contact sheets and the animation plot is written as `plot.svg` only; frames and data files are unaffected. `sheet` needs it and stops with an error when it is missing.
- `sheet` alone needs no ffmpeg. `bug` and `anim` on a folder of images do need it: they rely on the concat demuxer's per-file `option` directive, and stop with an error rather than mis-time the images when an ffmpeg does not keep the times.
- `pick` needs neither ffmpeg nor ImageMagick, only a browser to open the page in.
- The helper itself is Python standard library only and runs on the framework's interpreter.

## Privacy

Recordings often show personal data.

- Point `--out` at a scratch location outside the repository.
- Never copy the recording into the repository.
- The helper uploads nothing. The skill does not send a recording to any external service unless you explicitly agree for that file.

## Workflows

- [Screen Recordings]({{< relref "/docs/workflows/screen-recordings" >}}) — overview: choosing a walkthrough, reading order, privacy
- [Bug Report from a Recording]({{< relref "/docs/workflows/screen-recordings/bug-report" >}})
- [Spot a Hang, a Black Flash or a Silent Gap]({{< relref "/docs/workflows/screen-recordings/hang-black-silence" >}})
- [Animation from a Prototype Recording]({{< relref "/docs/workflows/screen-recordings/animation" >}})
- [Extract Exact Frames for Close Inspection]({{< relref "/docs/workflows/screen-recordings/exact-frames" >}})
- [Prepare Images by Hand, Then Feed Them to the Agent]({{< relref "/docs/workflows/screen-recordings/hand-edited-images" >}})
- [Pick Frames Visually and Hand Them to the Agent]({{< relref "/docs/workflows/screen-recordings/pick-frames" >}})
- [Review or Measure a Curated Image Sequence]({{< relref "/docs/workflows/screen-recordings/image-sequences" >}})
- [Recording Tips]({{< relref "/docs/workflows/screen-recordings/recording-tips" >}})

## Related

- [`/aitask-explore`]({{< relref "/docs/skills/aitask-explore" >}}) — investigate a bug you reconstructed from a recording, then create a task
- [`/aitask-create`]({{< relref "/docs/skills/aitask-create" >}}) — file a task directly from the report
- [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) — implement the task, with the recording's frames and numbers as context
