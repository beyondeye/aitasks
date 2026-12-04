---
title: "Screen Recording Analysis Reference"
linkTitle: "Screen Recording Analysis"
weight: 68
description: "How the screen-recording helper picks key frames, detects freezes, black frames and silence, and measures an animation, with the summary lines and fields each step prints"
depth: [advanced]
---

The [`/aitask-screen-recording`]({{< relref "/docs/skills/aitask-screen-recording" >}}) helper analyses a recording in `bug` mode (which frames are worth reading, and where the screen froze, went black or fell silent) and in `anim` mode (how a motion moves). Every option, the output layout and the meaning of each warning are on the skill page. The steps for each job are in the [Screen Recordings workflows]({{< relref "/docs/workflows/screen-recordings" >}}).

## Bug mode: pick reasons

`bug` first runs ffmpeg's `mpdecimate` change detection, which keeps only the frames that differ visibly from the one before. From those kept frames it picks the ones worth reading, and gives each pick one or more reasons:

| Reason | Picked when | Set by |
|--------|-------------|--------|
| `start` / `end` | The frame is the first or the last frame change detection kept | — |
| `state` | The frame stayed on screen at least this long | `--min-dwell` (0.4 s) |
| `motion` | The frame is inside a run of frames that each stayed less than `--min-dwell`, and this much time has passed since the start of the run or the previous `motion` pick | `--interval` (1.0 s) |
| `brief` | A whole run of such short-lived frames was over within this long. The run's first frame is picked | `--brief-max` (0.12 s) |
| `black` | The frame is the first frame of an interval ffmpeg's `blackdetect` reported, also when change detection dropped it as a near-duplicate of the frame before, as it can when a dark screen gets slightly darker | `--black-min` decides which intervals are reported (see [detection](#bug-mode-freeze-black-and-silence-detection)) |

Because `--interval` is counted from the start of a run, a transition that lasts longer than `--brief-max` and shorter than `--interval` gets no pick of its own. The screens before and after it are picked as `state` when each stayed on screen long enough.

A frame with several reasons carries them joined by `+`, for example `start+state`. That token is the `why` column of the summary's Timeline table and of the `frame` rows in `timeline.tsv`, and it opens the second line of the contact-sheet label described below. The summary also restates the reasons with the values the run used, on the line that starts `- a 'state' stayed on screen >= `.

What "shown for" measures, for an ordinary pick and for a black frame, is on the skill page under [Output layout]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout). The summary's Timeline table prints it in three forms:

- `1.25 s`: the time until the next visible change.
- `0.050 s (black run)`: a black frame that change detection dropped, so the duration is the black run's length from `blackdetect`.
- `≥ 2.000 s (black run, span ended)`: the same, for a black run still going when the analysed span ended.

A frame's contact-sheet label has two lines: `#N <time>s` over `<reasons> <shown for>`, as in `#3 2.400s` over `state 1.25s`. The label uses the short forms `1.25s`, `0.050s` and `>=2.00s` for "shown for".

## Bug mode: freeze, black and silence detection

Every `bug` run also passes the recording through three ffmpeg detectors and lists each interval they report. The detector settings are fixed, except the freeze length:

| Kind | Detector as printed | Reported when |
|------|---------------------|---------------|
| `freeze` | `freezedetect=n=-60dB:d=2` (`d` is `--freeze-min`) | No change above the −60 dB noise floor in the analysed region for at least `--freeze-min` seconds |
| `black` | `blackdetect=d=0:pic_th=0.98:pix_th=0.1` | At least 98 % of the pixels are near black (`pix_th` sets how dark a pixel must be), for any length of time, a single frame included. With `--black-min` above 0, a shorter run is left out only when its end was observed |
| `silence` | `silencedetect=n=-60dB:d=2` | The audio stays below −60 dB for at least 2 s |

The detector strings appear in the summary's `- detectors on <region>: …` line, in the `why` column of each interval row in `timeline.tsv`, and under `detectors` in `run.json`. The freeze and black detectors read the same frames as change detection: the `--range` span, and the region left after `--crop-top` and `--crop-bottom`, or the `--roi` region.

The silence detector reads the audio track, trimmed to `--range`. It runs only when the recording has an audio stream. Without one, the `silence` entry in `run.json` `detectors` is null, and the summary says `silence not checked (no audio stream)`, or `silence not checked (no audio: image folder)` for a folder of images.

The summary's first block counts the intervals on one line:

```
- triage: 1 freeze, 2 black, 0 silence (see "Freeze, black and silence")
```

An end is observed when the detector marked it on a frame: the first frame that is no longer black, the first frame that changes again, or the audio frame where sound returns. When the state is still on as the analysed span ends, the summary's Freeze, black and silence table shows the end as `≥ <t> s (span ended)` and the duration as `≥ <d> s`. The row's `why` in `timeline.tsv` then notes `end not observed: still <kind> when the analysed span ended (real end unknown, end_s is a lower bound)`. The `timeline.tsv` and `run.json` forms of such an end are on the skill page under [Output layout]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout).

The analysed span for freeze and black ends where the video stream ends, as its packets prove it, or at the end of `--range`, so a longer audio track never stretches a black or frozen screen past the end of the video. When the packets cannot prove the end, the last video frame's time is the lower bound, and the summary says `video end from container duration (not proven): …`. When the video's timeline origin cannot be confirmed, that lower bound is the last frame change detection kept. For a folder of images, the last image is assumed to stay on screen for one frame interval, so the end is proven only when `--range` ends at or before the last image's time; otherwise the summary says `end of the analysed span assumed (not proven): …`. A silence still going at the end runs to the end of the audio track, or of `--range`.

Every black interval keeps its row whatever `--max-frames` allows and, while `--max-frames` leaves room, gets a frame taken from inside the interval; black frames rank high among the picks. Those rules are on the skill page: the `--max-frames` row under [Options]({{< relref "/docs/skills/aitask-screen-recording" >}}#bug-only), the `frame` row under [Output layout]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout), and the black-interval warning under [Warnings and limits]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits). When black intervals are left without an image, `run.json` `black_images_omitted` holds their number, each one's `why` in `timeline.tsv` notes `no image: --max-frames <N> reached`, and the warning about them is the summary's last line.

## Anim mode: how a motion is measured

`anim` turns each motion into a progress curve and fits easing curves to it, in four steps:

1. **Find the motions.** Change detection runs on the analysed region and `--range`. Runs of kept frames separated by a pause longer than `--gap` (0.12 s) become segments, numbered `s01`, `s02`, … in time order. A segment with fewer than `--min-frames` (2) changed frames is a cut: it is listed on the summary's `- single-frame changes (instant cuts, clock ticks, cursor blinks; not analysed): …` line, whatever the threshold, and not measured. A segment that begins at the start of the scanned span (the video, or the `--range` start) is never a cut, whatever its length. "Begins at the start" means its first change lies within `--gap` of that frame, a grouping heuristic: a clip with a short still lead-in qualifies too. Like every segment, it is measured only when its decoded span holds at least 3 frames; otherwise the segment table says `fewer than 3 frames in the window`. When it is measured it carries the note `may start mid-motion` (also under `--range`); a short one gets no note. If a `--range` cut off the still lead-in, widen it. With `--window`, this step is skipped and the window is one segment, `w01`.
2. **Decode every frame.** Each segment is decoded again at its native frame rate, from `--pad` (0.25 s) before its first changed frame to `--pad` after its last. The decoded span never starts before the still frame that precedes the segment, and never reaches the next segment or the end of the video.
3. **Measure progress.** The first decoded frame is the start picture, progress 0, and the last is the end picture, progress 1. `p_blend` measures how far the whole picture has changed from the start picture toward the end picture, so it never reads above 1. `p_edge` follows the leading edge of the area that differs from the start picture, so an overshoot reads above 1. With `--signal auto`, the edge signal is fitted unless no edge can be tracked or its travel estimate varies by more than 25 % across frames. An overshoot above 2 % is printed as `- overshoot: N% past the end position (spring-like)`.
4. **Fit curves.** Three kinds of curve are fitted to the progress, each with its own start time and duration: 13 named cubic-bezier curves (`linear` and the CSS keywords, the Compose and Material 2 curves, the Material 3 tokens), a free cubic-bezier, and a spring with a stiffness and a damping ratio. The fits are sorted by RMSE, and the summary shows the first six.

The summary's segment table gives each segment's geometry in its `motion` column, which is also `kind` in `fit.json`. Edge and size kinds end in the axis, such as `edge+-y`:

| `motion` | What moves | How exact |
|----------|------------|-----------|
| `edge+-x`, `edge+-y` | One edge of the changed area leads toward larger x (right) or larger y (down) while the opposite edge stays: a slide to the right or down, a bar growing from its left or top end | Exact, overshoot included |
| `edge--x`, `edge--y` | The same, toward smaller x (left) or smaller y (up): a bottom sheet entering | Exact, overshoot included |
| `grow-x`, `grow-y`, `shrink-x`, `shrink-y` | Both edges move, so the changed area grows or shrinks along that axis: a scale-up or scale-down | Approximate near the ends; the geometry line ends `(approximate near the ends)` |
| `fade/blend` | The blend signal was fitted: `--signal blend` was given; under `--signal auto`, no edge could be tracked (opacity, a cross-fade, a colour change) or the travel estimate varied by more than 25 %; or under `--signal edge`, no edge could be tracked at all (with a warning) | Exact only for a linear mix of the start and end pictures; otherwise the curve of the overall picture change. For a full-screen push or slide the curve is only a proxy; use the visible duration and its ±, which can read short when a slow start or end changes too little to be detected, and a gap or `unreliable` warning takes precedence |
| `returns` | The last frame matches the first: press feedback, a shake, a ripple | No progress curve and no fits; the visible duration is still given |
| `still` | No frame differs from the start picture | Nothing is measured; the summary says `nothing changed between the first and last frame of the window` |

When an edge or size track exists, the summary also prints a geometry line such as `- geometry: edge+ along y, 240 source px, travel spread 0.03`.

Each segment has two durations:

- **Visible duration** runs from one frame interval before the first changed frame to the settled frame, the first frame that matches the end picture. The summary's `- visible change:` line gives its parts as `first changed frame <A> s, settled at <B> s; frame interval <F> ms -> <D> ms`, where D = B − A + F. For a recording the summary gives it as ± one frame interval, which holds when the motion is aligned to the display refresh (vsync) and its start and end move at least a pixel per frame. It reads short when the start or the end of the curve moves less than about a pixel per frame, so that those frames barely differ from the start or end picture, as with ease-in-out and Material 3 decelerate curves.
- **Fitted duration** is the duration of a fitted curve: a tween's length from its fitted start, or, for the spring, the time until it stays within 1 % of the end. The fitted start may lie before the first changed frame, so the fitted duration covers the slow tails the visible duration misses. The fit table prints a spring's as `settles <d> ms`.

## Anim mode: a worked example of `--time-scale`

A 300 ms CSS ease-out recorded with the animator duration scale at 5 takes 1.5 s of the recording, starting at about 0.5 s. Analysed with `--time-scale 5`, the run reports:

| Where | Value | Time basis |
|-------|-------|------------|
| Segment table, `starts` | `0.517 s` | recording |
| Segment table, `visible duration` and `best fit` | `293 ms (±3)`, `custom cubic-bezier, 302 ms` | real |
| `- visible change:` line | `first changed frame 0.517 s, settled at 1.967 s; frame interval 16.7 ms -> 293 ms` | timestamps and interval: recording; the result after `->`: real |
| `fit.json` | `visible_duration_ms` 293.3, CSS ease-out `duration_ms` 302.4 | real |
| `fit.json` | `window_s` [0.267, 2.217], `frame_interval_ms` 16.67 | recording |
| `curve.tsv` | the settled frame at `t_rel_ms` 1466.7 | recording |

The visible duration is 1.967 − 0.517 + 0.0167 = 1.467 s of recording, divided by 5. The custom cubic-bezier converged on CSS ease-out's own control points, `cubic-bezier(0, 0, 0.58, 1)`, and the fit table's next row is CSS ease-out at the same 302 ms and RMSE. The motion to implement is about 300 ms of CSS ease-out, not 1467 ms. To measure the same motion again as an exact span, pass recording seconds: `--window 0.3-2.3`.

`curve.tsv` holds every decoded frame, including the still context before and after the motion, so its `t_rel_ms` column runs from about −233 to +1717 here. That extent is not the motion's duration: `t_rel_ms` 0 is one frame interval before the first changed frame, and the motion ends at the settled frame. Every field each basis covers is in the skill's [time-basis table]({{< relref "/docs/skills/aitask-screen-recording" >}}#time-basis-under---time-scale).

## Image folders: the summary's input line

For a folder of images, `bug` and `anim` replace the summary's `- video:` line, the first line under the title, with an `- input:` line:

```
- input: 48 images in /tmp/video-prep/proto-frames/frames (png), 360x800, 0.300-1.083 s, times from the file names (1 ms resolution); frame interval about 16.7 ms (the last image is assumed shown for one interval); audio: none
```

Its parts, in order: the image count; the folder's absolute path; the image formats read from the files' contents (`png`, `jpeg`, `webp`); the size, or for `bug` `mixed sizes (<WxH>: <n>, …) letterboxed onto <WxH>`; the first and last image's times; the timing source, `times from the file names (1 ms resolution)` or `timing assumed from --fps N, not measured`; and the estimated frame interval. How the timing, the frame interval and the gaps are derived is on the skill page under [Image folder input]({{< relref "/docs/skills/aitask-screen-recording" >}}#image-folder-input).
