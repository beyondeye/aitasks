---
title: "Review or Measure a Curated Image Sequence"
linkTitle: "Curated Image Sequences"
weight: 29
description: "Run the bug review or the animation measurement on a folder of images you extracted and curated, instead of the recording"
depth: [intermediate]
---

Run the `bug` review or the `anim` measurement on a folder of images you extracted and curated, in place of the recording. The times come from the image names, so the results stay in the recording's time.

```
recording.mp4 ──▶ frames --range ──▶ frames/t<ms>.png ──▶ you: delete, retouch
                                                                   │
            summary.md, sheets, fits ◀── bug|anim frames/ ◀────────┘
```

Use it when:

- you want the review or the measurement to see only the frames you kept;
- you have screenshots without a recording, named by time or taken at a known rate;
- you edited frames by hand and want a measurement of the edited sequence rather than of the original.

To look at the images yourself, as contact sheets, see [Prepare Images by Hand, Then Feed Them to the Agent]({{< relref "/docs/workflows/screen-recordings/hand-edited-images" >}}) instead.

## 1. Extract and curate

1. Write every frame of the span you care about (see [Extract Exact Frames for Close Inspection]({{< relref "/docs/workflows/screen-recordings/exact-frames" >}})):

   ```bash
   ./.aitask-scripts/aitask_screen_recording.sh frames prototype.mp4 --range 0.3-1.1 --out /tmp/video-prep/proto-frames
   ```

   `frames` writes at most 60 frames unless `--max-frames` says otherwise, so raise it for spans longer than a second at 60 fps.

2. Delete, crop or retouch frames in the `frames/` folder. For `anim`, every image must keep one size: crop every frame to the same box, or extract only that region with `frames --roi`. Keep the time at the start of each name: `t00000517.png`, or `t00000517_retouched.png` for a "save as" copy. Leave `frames.tsv` where it is; it is ignored.

For screenshots whose names carry no time, such as `shot1.png`, `shot2.png`, …, pass `--fps N` in the next step. The images are then taken in natural name order (`shot2` before `shot10`) at N per second, and the summary says the timing is assumed. Every name in a folder must carry a time, or none may. The skill page gives [the timing rules for an image folder]({{< relref "/docs/skills/aitask-screen-recording" >}}#image-folder-input).

## 2. Run `bug` or `anim` on the folder

```bash
./.aitask-scripts/aitask_screen_recording.sh anim /tmp/video-prep/proto-frames/frames --out /tmp/video-prep/proto-anim
./.aitask-scripts/aitask_screen_recording.sh bug  /tmp/video-prep/proto-frames/frames --out /tmp/video-prep/proto-bug
```

Every other option works as it does for a recording: `--window`, `--range` and `--roi` take the same recording-time seconds and source pixels. The summary describes the folder on the line under its title; the Screen Recording Analysis reference lists [the parts of that input line]({{< relref "/docs/development/screen-recording-analysis" >}}#image-folders-the-summarys-input-line).

## 3. Gaps and unreliable fits

Where a step between two images is much longer than the frame interval, the `anim` summary reports a gap and says where it is. A gap is either frames that were deleted, or a still screen in a variable-frame-rate recording, which emits no frames while nothing changes. The timing there is coarser:

- A gap at the motion's start or end widens the visible duration's ±, and the summary says which step widened it.
- When frames are missing just before the motion, further back than the fitter looks for the motion's start, a fitted duration can come out too short and still look like a close fit. The summary then marks the fitted durations unreliable. Use the visible duration and its ± instead, or extract the span again without deleting frames there.

`anim` measures one geometry, so it needs images of one size, and it stops and lists the ones that differ. `bug` accepts mixed sizes and pads them onto one canvas in mid-grey, so a black image on that padding may not count as black.

The skill page gives [how the frame interval and gaps are derived]({{< relref "/docs/skills/aitask-screen-recording" >}}#image-folder-input), and [each warning an image folder can print]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits).

## Reference

Every flag, the [`run.json` and `fit.json` fields]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout) of an image-folder run and the exact warning strings are on the [skill page]({{< relref "/docs/skills/aitask-screen-recording" >}}#image-folder-input).
