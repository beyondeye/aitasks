---
title: "Spot a Hang, a Black Flash or a Silent Gap"
linkTitle: "Hang, Black Flash, Silence"
weight: 15
description: "Use the freeze, black and silence rows of bug mode to find a frozen screen, a black frame or a silent stretch in a recording"
depth: [intermediate]
---

Find the moment an app stopped answering, a screen flashed black or the sound dropped out, from the freeze, black and silence rows that `bug` mode lists beside its key frames.

## 1. Run bug mode

Every `bug` run lists these rows; there is nothing extra to switch on:

```bash
./.aitask-scripts/aitask_screen_recording.sh bug repro.mp4 --out /tmp/video-prep/repro-bug
```

If the status bar shows a clock, crop it with `--crop-top`. The freeze and black detectors look at the same region as change detection, so a ticking clock would keep breaking every freeze, and a visible status bar can stop a black screen from counting as black. [Narrow a noisy run]({{< relref "/docs/workflows/screen-recordings/bug-report" >}}#4-narrow-a-noisy-run) covers the crop flags.

## 2. Read the rows

`summary.md` counts the intervals near its top and lists each one in its Freeze, black and silence section, with a start, an end and a duration; `timeline.tsv` has the same rows. A freeze is at least `--freeze-min` (2 s) without a visible change in the analysed region. A black interval is a stretch in which almost the whole picture was near black: by default any stretch, down to a single frame, and `--black-min` sets a minimum. A silence is at least 2 s of near-silent audio, checked only when the recording has an audio track. A small change, such as a toggled checkbox, can sit inside a freeze; the frame picks still show it.

The Screen Recording Analysis reference explains [how each detector is set and how the summary prints its rows]({{< relref "/docs/development/screen-recording-analysis" >}}#bug-mode-freeze-black-and-silence-detection). The rows' fields in `timeline.tsv` and `run.json` are in the skill's [output layout for `bug`]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout).

Then judge each row by its frames:

- A freeze is not a bug by itself. A screen that stays still for 2 s is often just the user reading. It is a hang only when the frames show the user acting, such as a tap drawn by `show_touches` or a keyboard press, and nothing answering. Say which it is in the report, and cite the frames that show it.
- A dark screen can count as black. The black detector measures brightness, so a dark-mode screen that is almost entirely near black is a black row too. Look at the interval's frame before you call it a black flash.
- A recording with a variable frame rate still works. Android's `screenrecord` writes no frames while the screen is still, so a hang is a gap between two frames rather than a run of identical ones. The freeze detector measures from the frames' timestamps and reports that gap as a freeze.
- A freeze, black interval or silence still going at the end of the recording, or of the `--range` you passed, has no observed end. The summary shows its end and duration as lower bounds: it lasted at least that long.

## 3. More black intervals than images

A single black frame may be the whole bug, so no black interval is ever dropped: every black interval keeps its row and, while `--max-frames` leaves room, gets a frame of its own; black frames rank just below the first and last frame and above every other pick. When a recording has more black intervals than that, the extra ones keep their rows without an image, and [the summary warns about it]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits). Rather than raising `--max-frames`, take the listed times and run `bug` again with `--range START-END` around the ones you need to see.

## Related

- [`/aitask-screen-recording`]({{< relref "/docs/skills/aitask-screen-recording" >}}): every flag, the output layout, and the warnings
- [Bug Report from a Recording]({{< relref "/docs/workflows/screen-recordings/bug-report" >}}): turn the rows and frames into a numbered report
- [Recording Tips]({{< relref "/docs/workflows/screen-recordings/recording-tips" >}}): capture a recording that analyses well
