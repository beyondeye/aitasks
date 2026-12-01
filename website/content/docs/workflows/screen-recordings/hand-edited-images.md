---
title: "Prepare Images by Hand, Then Feed Them to the Agent"
linkTitle: "Hand-Edited Images"
weight: 27
description: "Extract frames, crop, annotate or delete them in any tool, and hand the folder back as labelled contact sheets"
depth: [intermediate]
---

Choose and edit the frames the agent reads yourself: extract them, crop, annotate or delete them in any image tool, and hand the folder back as labelled contact sheets that keep each frame's time.

```
recording.mp4 ──▶ frames --range ──▶ frames/t<ms>.png ──▶ you: crop, annotate, delete
                                                                     │
                       agent reads ◀── sheet_01.png … ◀── sheet frames/
```

`sheet` works on any folder of png, jpg or webp images, not only on extracted frames.

## 1. Extract

Write every frame of the span you care about at full resolution, or the frames on screen at a few times (see [Extract Exact Frames for Close Inspection]({{< relref "/docs/workflows/screen-recordings/exact-frames" >}})):

```bash
./.aitask-scripts/aitask_screen_recording.sh frames repro.mp4 --range 7-7.5 --out /tmp/video-prep/repro-frames
```

The frames land in `/tmp/video-prep/repro-frames/frames/`, named by their presentation time in milliseconds: `t00007040.png` is the frame at 7.040 s.

## 2. Edit

1. Open the frames in any tool. Crop them to the part that matters, annotate them with arrows, circles or a word of explanation, and delete the frames you do not need.
2. Keep the time at the start of each file name. Saving over the file keeps it, and a "save as" copy such as `t00007040_annotated.png` still carries 7.040 s. A renamed file such as `glitch.png` carries no time: it is still drawn, but last and without a time. The skill page lists [which names carry a time]({{< relref "/docs/skills/aitask-screen-recording" >}}#sheet).
3. Leave `frames.tsv` in the folder. `sheet` uses it to tell edited frames from untouched ones.

## 3. Build the sheets

```bash
./.aitask-scripts/aitask_screen_recording.sh sheet /tmp/video-prep/repro-frames/frames --out /tmp/video-prep/repro-sheet
```

`sheet` reads the folder's top level and writes `sheet_01.png`, `sheet_02.png` and so on, with `summary.md` and `tiles.tsv` beside them. `--per-sheet` sets the maximum number of images on one sheet. Images of different sizes, as cropping leaves them, keep their aspect ratio. `sheet` needs ImageMagick 7 (`magick`) and no ffmpeg. The skill page describes the [`sheet` options and layout]({{< relref "/docs/skills/aitask-screen-recording" >}}#sheet) and [what a `sheet` run writes]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout).

## 4. Read the labels

Each tile carries two lines:

```
#4 t00007100_annotated.png
7.100 s +66 ms
```

`#4` is the image's place in the order, followed by its file name, and `7.100 s` is the time the name carries. `+66 ms` is the time since the previous image with a time. At 60 fps consecutive frames are about 17 ms apart, so `+66 ms` means frames were deleted there, or the screen stayed still in a variable-frame-rate recording.

A label marked `edited` belongs to an image that no longer matches its row in the folder's `frames.tsv`. Its pixels changed, so where they came from in the recording is no longer known.

The summary's **Gaps** section lists the steps that are much longer than the others. It is a hint: a gap is either frames you deleted, or a screen that held still.

The skill page explains [every part of a label]({{< relref "/docs/skills/aitask-screen-recording" >}}#sheet) and the [`tiles.tsv` columns]({{< relref "/docs/skills/aitask-screen-recording" >}}#tilestsv).

## 5. Hand it to the agent

Point the agent at the summary, or let the skill run `sheet` itself when you tell it where the folder is. The agent reads `summary.md` first, then the sheets, and cites tiles as `#4 at 7.100 s`. When it needs one image in detail, it reads that file directly. The file is full resolution and costs more, as [step 3 of the exact-frames walkthrough]({{< relref "/docs/workflows/screen-recordings/exact-frames" >}}#3-check-the-cost-before-reading) explains.

## Reference

Every option, the output layout, the `tiles.tsv` columns and [what each `sheet` warning means]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits) are on the [skill page]({{< relref "/docs/skills/aitask-screen-recording" >}}#sheet).
