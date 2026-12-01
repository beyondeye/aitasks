---
title: "Bug Report from a Recording"
linkTitle: "Bug Report"
weight: 10
description: "Turn a bug-report screen recording into key screens, the glitch frame, and a step-by-step report that cites them"
depth: [intermediate]
---

Turn a bug-report recording such as `repro.mp4` into a numbered account of what happened, with each step citing its time and frame, ready to become a task.

## Before you start

Ask the person recording to show touches, to keep the screen still for a moment around the problem and to turn on Do Not Disturb; [Recording Tips]({{< relref "/docs/workflows/screen-recordings/recording-tips" >}}) has the commands.

## 1. Run bug mode

Mention or attach the recording and the agent runs the helper for you. To run it yourself:

```bash
./.aitask-scripts/aitask_screen_recording.sh bug repro.mp4 --out /tmp/video-prep/repro-bug
```

Keep `--out` outside the repository. When the helper finishes, it prints the path of `summary.md`.

## 2. Read the results

The helper picks the frames worth reading and labels each one with why it was picked and how long it stayed on screen. Picks labelled `brief` show a change that was over within `--brief-max` (0.12 s): a flash, a glitch frame or a very quick transition. They are often the bug, so look at each of them. [How `bug` chooses its picks]({{< relref "/docs/development/screen-recording-analysis" >}}#bug-mode-pick-reasons) lists every reason and the option that sets it. The summary also lists every freeze, black interval and silent gap the helper found; [Spot a Hang, a Black Flash or a Silent Gap]({{< relref "/docs/workflows/screen-recordings/hang-black-silence" >}}) explains those rows.

Read the output in this order:

1. `summary.md`: the video's properties, the pick counts, an index of the contact sheets and the full timeline.
2. The contact sheets (`sheet_01.png`, …): up to eight frames each, every frame labelled with its number, time, reason and how long it stayed on screen.
3. Single frames (`frames/04_2.533s.png`), only the ones you need in detail. Every image you open costs image tokens; the summary estimates what the sheets cost.
4. `timeline.tsv`, the same timeline as tab-separated data, when you need exact values. Its columns are in the skill's [output layout for `bug`]({{< relref "/docs/skills/aitask-screen-recording" >}}#output-layout).

## 3. Write the report

Reconstruct the flow as numbered steps, each citing the time and the frame:

```
1. #1 at 0.00 s, frames/01_0.000s.png: the settings list is open
2. #3 at 2.40 s, frames/03_2.400s.png: "Notifications" is tapped (touch dot visible)
3. #4 at 2.53 s, frames/04_2.533s.png (brief, 0.05 s): the screen flashes white
4. #5 at 2.58 s, frames/05_2.583s.png: the notifications screen appears with the toggle off
```

Keep what the frames show separate from what you infer about the cause, because a frame shows only what was on screen.

To turn the report into tracked work, use [`/aitask-explore`]({{< relref "/docs/skills/aitask-explore" >}}) to look for the cause in the code first, or [`/aitask-create`]({{< relref "/docs/skills/aitask-create" >}}) to file it directly. Paste the numbered steps into the task description. The frame files live in a scratch directory, so describe what they show rather than linking them.

## 4. Narrow a noisy run

The clock, battery and notification icons in the status bar change often and add picks. Leave them out of change detection with `--crop-top <px>`, and the navigation bar with `--crop-bottom <px>`; the saved frames still show the full screen. The skill's [options shared by `bug` and `anim`]({{< relref "/docs/skills/aitask-screen-recording" >}}#shared-by-bug-and-anim) say how to read the bar's height off a saved frame.

When scrolling or a long animation fills the sheets with picks, sample it less often with `--interval 2`, or analyse only the interesting part with `--range START-END`. When only one area of the screen matters, give it as `--roi X,Y,W,H` in source pixels. When a small change, such as a toggle or a badge, gets no pick at all, make change detection more sensitive with `--decimate hi=256:lo=128:frac=0.1`. If the summary warns about something, [the skill's warnings table]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits) says what to do.

## 5. Audio and logs

The summary reports the audio track (none, silent, or present with its peak level), but nothing transcribes it. With `--extract-audio`, a track that is not silent is also written as a 16 kHz mono `audio.wav`.

On Android you can line frames up with log lines approximately. Run `adb shell date +%s.%N` right before you start recording, and capture the log with epoch timestamps:

```bash
adb logcat -c && adb logcat -v threadtime,epoch,usec > log.txt &
```

The clock reading is not the first frame's wall-clock time: the command and the recorder's start-up add an offset that nothing measures. Treat any log-to-frame match made this way as approximate. Before you rely on it, anchor it on an event that is both visible in the video and written to the log, such as a tap (drawn by `show_touches`) that the app logs. The container's `creation_time` is [no reliable reference for this either]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits). The helper provides no timing reference that the video and the log share, so exact alignment needs one you have verified.

## 6. A bug inside an animation

When the glitch is part of a transition, such as a stutter, a wrong curve or an element jumping, use the bug report to find the moment, then measure that span with `anim --window START-END`. See [Animation from a Prototype Recording]({{< relref "/docs/workflows/screen-recordings/animation" >}}).

## See also

- [`/aitask-screen-recording`]({{< relref "/docs/skills/aitask-screen-recording" >}}): every option, the output layout, and what each warning means
- [Screen Recordings]({{< relref "/docs/workflows/screen-recordings" >}}): overview
