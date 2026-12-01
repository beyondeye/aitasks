---
title: "Screen Recordings"
linkTitle: "Screen Recordings"
weight: 77
description: "Hand your agent a screen recording: reproduce a bug or implement an animation from it"
depth: [intermediate]
---

A screen recording often shows a bug or a design most clearly: the glitch is in it, and so is the transition a designer wants. Coding agents read images, and most of them cannot open a video file. Mention or attach a recording, and the [`/aitask-screen-recording`]({{< relref "/docs/skills/aitask-screen-recording" >}}) skill has the agent run a helper that turns it into labelled contact sheets, single frames and measured numbers, which the agent reads instead.

```
recording.mp4 ──▶ aitask_screen_recording.sh bug|anim ──▶ summary.md
                                                           contact sheets
                                                           key frames
                                                           timeline / timing curves
                                                                │
                                         agent reads ◀──────────┘
                                                │
                    numbered bug report ◀───────┴───────▶ duration + easing, in code
```

## Choose a walkthrough

| You have… | You want… | Mode | Walkthrough |
|-----------|-----------|------|-------------|
| A clip of a bug | What happened, step by step, with the glitch frame | `bug` | [Bug Report from a Recording]({{< relref "/docs/workflows/screen-recordings/bug-report" >}}) |
| A clip where the app stops answering, the screen flashes black or the sound drops out | Where each frozen, black or silent stretch starts and how long it lasts | `bug` | [Spot a Hang, a Black Flash or a Silent Gap]({{< relref "/docs/workflows/screen-recordings/hang-black-silence" >}}) |
| A prototype or competitor clip | The duration and easing to implement | `anim` | [Animation from a Prototype Recording]({{< relref "/docs/workflows/screen-recordings/animation" >}}) |
| A glitch inside an animation | The glitch frame, then the duration and easing | `bug`, then `anim --window` | [Start with the bug report]({{< relref "/docs/workflows/screen-recordings/bug-report" >}}#6-a-bug-inside-an-animation) |
| A moment you have already found | Its exact frames at full resolution, to inspect or to edit by hand | `frames` | [Extract Exact Frames for Close Inspection]({{< relref "/docs/workflows/screen-recordings/exact-frames" >}}) |
| A folder of frames you cropped, annotated or thinned out | Labelled contact sheets of them, with each frame's time and the gap since the previous one | `sheet` | [Prepare Images by Hand, Then Feed Them to the Agent]({{< relref "/docs/workflows/screen-recordings/hand-edited-images" >}}) |
| More frames than matter | To choose the frames the agent reads yourself, on a page in your browser, and paste the selection back | `pick` | [Pick Frames Visually and Hand Them to the Agent]({{< relref "/docs/workflows/screen-recordings/pick-frames" >}}) |
| A folder of frames you curated, or screenshots | The bug review or the animation measurement of just those images | `bug DIR` / `anim DIR` | [Review or Measure a Curated Image Sequence]({{< relref "/docs/workflows/screen-recordings/image-sequences" >}}) |
| A recording still to make | One that analyses well, on Android, iOS or desktop | | [Recording Tips]({{< relref "/docs/workflows/screen-recordings/recording-tips" >}}) |

## Read the results

Read `summary.md` first: it says what was found, which files to open and any warnings. Then read the contact sheets. Open single frames and the data files only when you need detail or exact values. The images show what is on screen, and the numbers say when and how fast. The skill's [Step-by-Step]({{< relref "/docs/skills/aitask-screen-recording" >}}#step-by-step) names each file and what it costs to read.

## Privacy

Recordings often contain personal data. The skill writes its output to a scratch directory outside the repository and never copies the recording into it, and the helper uploads nothing.

## Requirements

ffmpeg and ffprobe 5.1 or later must be on `PATH`; `ait setup` does not install them. ImageMagick 7 (`magick`) is optional for `bug` and `anim`, where it adds the contact sheets and a PNG version of the animation plot; `sheet` needs it. See [Requirements]({{< relref "/docs/skills/aitask-screen-recording" >}}#requirements).
