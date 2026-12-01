---
title: "Extract Exact Frames for Close Inspection"
linkTitle: "Exact Frames"
weight: 25
description: "Write the exact native frames of a moment at full resolution, with a manifest that records where each image came from"
depth: [intermediate]
---

Write the exact frames of one moment or a short span at full resolution, to read small text, check a few pixels, or edit the frames by hand before handing them back to the agent.

`bug` and `anim` save a few downscaled frames chosen for you, which suits reading a whole recording. `frames` writes the recording's own native frames, named by their presentation time, with a manifest that records where each image came from.

## 1. Find the moment

Start with `bug` or `anim`. Their summaries cite times: a pick at `5.500 s`, a black interval at `5.000 s`, a segment window. When an `anim` segment's saved frames were thinned, its summary line gives the `frames --range` command that writes every native frame of that segment.

## 2. Extract

For the frame on screen at one or more times, pass `--at`. Each time gives the latest frame presented at or before it:

```bash
./.aitask-scripts/aitask_screen_recording.sh frames repro.mp4 --at 5.5,7.04 --out /tmp/video-prep/repro-frames
```

For every frame of a span, pass `--range A-B`, which writes every native frame presented from A up to, but not including, B:

```bash
./.aitask-scripts/aitask_screen_recording.sh frames repro.mp4 --range 7-7.5 --out /tmp/video-prep/repro-frames
```

A time before the first frame is an error, and so is a time past the video's end when the video proves where that end is. When it cannot, as for a raw stream without timestamps, the frame is still written and [marked as not proven to be on screen]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout). A variable-frame-rate recording, as Android's screen recorder writes, has no frames while the screen is still, so for a span inside such a stretch use `--at A`, the picture on screen at A.

To write only the part that matters, add `--roi X,Y,W,H` (in source pixels, in display orientation; odd offsets and sizes are kept exactly) or `--crop-top` / `--crop-bottom`. In `frames` these flags crop the written images.

Files land in `<out>/frames/` as `t<ms>.png`: `t00007040.png` is the frame presented at 7.040 s. The millisecond in the name is rounded, so to get one particular frame again with `--at`, give a time that clearly falls inside its interval on screen. The [`frames` options]({{< relref "/docs/skills/aitask-screen-recording" >}}#frames) give the exact selection rules.

On a recording whose frame size changes partway through, `frames` refuses a run when any frame it would write, after the `--max-frames` cut, has a size other than the one the video stream reports, and then writes nothing. Frames from before the change work. See [recordings that change size]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout).

## 3. Check the cost before reading

A full-resolution frame can cost several times as much to read as a frame `bug` or `anim` saves, since those keep a long edge of at most `--view-size`, 1000 or 800 px by default: a 1080×2400 phone frame is about 3354 image tokens, against about 612 for the frame `bug` saves of it. Models before Claude 4.7 (the standard tier) see the full-resolution frame downscaled. The summary gives each frame's cost and the total, and warns when a frame crosses a model's size limit; the line the helper prints when it finishes gives each frame's cost. Read only the frames you need, and crop with `--roi` to the detail that matters. A cropped frame is cheaper and keeps its full sharpness. The skill page lists the [image budgets]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits) of each model tier.

## 4. Map a region back

`frames/frames.tsv` records, for each image, its exact time, the part of the source it shows, its scale and its hash. A point in the image maps back to the source as `crop_x + x / scale_x`, and the same for y. That is how a region you read off a frame becomes a `--roi` for another run. `bug` and `anim` write the same manifest beside the frames they save. The skill page lists the [`frames.tsv` columns]({{< relref "/docs/skills/aitask-screen-recording" >}}#framestsv).

The mapping holds only for an unedited frame. Once you crop, resize or annotate a frame, its hash no longer matches its row, and where its pixels came from is unknown. The frame is still fine to look at. When you edit a frame, keep its time at the start of the file name. To hand edited frames back to the agent as labelled contact sheets, see [Prepare Images by Hand, Then Feed Them to the Agent]({{< relref "/docs/workflows/screen-recordings/hand-edited-images" >}}).

## 5. Past the cap

One run writes at most `--max-frames` frames (60 by default, one second at 60 fps), the earliest ones, and the summary says how many were left out. For a `--range`, it gives a `--range` that continues after the last frame written: run that continuation, or narrow the range, rather than raising the cap and reading everything at once. In the rare case that no such start can be written exactly, it says to raise `--max-frames` instead. For `--at`, the cap counts distinct frames, since several times can land on one frame; the summary's table of requested times marks each time whose frame was not written, and you request those in a second run. The [cap warning]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits) explains why following the continuations writes each frame once.

## Reference

Every flag, the full output layout and the `frames.tsv` columns are on the [skill page]({{< relref "/docs/skills/aitask-screen-recording" >}}#frames).
