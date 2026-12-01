---
title: "Pick Frames Visually and Hand Them to the Agent"
linkTitle: "Pick Frames Visually"
weight: 28
description: "Choose the frames that matter on a page in your browser, mark a span or a region, and paste the selection back to the agent"
depth: [intermediate]
---

Choose the frames the agent reads on a page in your browser, optionally mark a span or a region, and paste your selection back to the agent.

```
bug / anim / frames run ──▶ pick --open ──▶ index.html in your browser
                                                  │  click, shift-click, s / e, drag
       agent reads the listed frames ◀── paste ◀──┘  Copy
```

The page is a single file with no server behind it. Nothing is uploaded.

## 1. Extract, then let the agent ask

After an extraction that wrote frames (`bug`, `anim` or `frames`), the agent asks once whether you want to pick the frames yourself, unless you already told it which frames matter. You can also ask for the picker yourself. Answer yes, and it runs:

```bash
./.aitask-scripts/aitask_screen_recording.sh pick /tmp/video-prep/rec-anim --open --out /tmp/video-prep/rec-pick
```

`pick` takes a run directory, a `frames/` directory or any folder of images. It first copies every image into its own `src/` folder and hashes it there, so the page shows exactly the bytes it checked, even if you go on editing the originals. The skill page lists [what `pick` reads from each kind of run]({{< relref "/docs/skills/aitask-screen-recording" >}}#pick).

## 2. Choose on the page

Each thumbnail shows the time its file name carries and the step since the previous frame.

1. Click the frames that matter. To select a run of frames, click the first and shift-click the last.
2. To mark a span you want measured, press <kbd>s</kbd> on its start frame and <kbd>e</kbd> on its end frame.
3. To mark a region, drag a rectangle on the large preview.
4. To say something about a frame, type in the note field under the preview.
5. Press **Copy**, or <kbd>c</kbd>.

The browser remembers your selection for these exact images, so reopening the page brings it back. The skill page lists [every key on the page]({{< relref "/docs/skills/aitask-screen-recording" >}}#pick).

## 3. Paste the block

**Copy** puts a plain-text block on the clipboard. When the browser does not allow that, the page selects the text so you can copy it with <kbd>Ctrl</kbd>+<kbd>C</kbd> (<kbd>Cmd</kbd>+<kbd>C</kbd> on a Mac). Paste it into the agent:

```
# 2 frames picked in /tmp/video-prep/rec-pick/index.html (set 1a2b3c4d)
# viewing range: 0.483-0.600 s (first to last selected frame; a viewing range, not a measurement window)
/tmp/video-prep/rec-pick/src/s01/f013_0.483s.png	t=483 ms	first	note: button starts to move
/tmp/video-prep/rec-pick/src/s01/f020_0.600s.png	t=600 ms	+117 ms
# source: anim run of /home/me/rec.mp4
```

Every frame line starts with an absolute path, so the agent reads exactly the files you picked, whichever agent you use.

## Mark a span only when you mean to measure it

The picker looks at no pixels. From pixels alone, a settled frame, the turning point of a spring, subpixel motion and a duplicated capture frame can look the same, so the first to last frame you select is only a viewing range: it shows the agent where to look.

When you mark a start frame and a later end frame (<kbd>s</kbd>, <kbd>e</kbd>), both with a time in their file names, the block adds a `--window` that starts at your start frame and ends at your end frame, labelled as unverified. With only one mark, both marks on the same frame, the end before the start, or a mark on a frame whose name carries no time, as in a folder of untimed images, the block adds no `--window` and says why instead. The agent runs `anim` on that window and trusts it only when `anim`'s own results agree that the window's first frame is still before the motion and its last frame still after it. The skill page explains [how the copy block sets `--window`]({{< relref "/docs/skills/aitask-screen-recording" >}}#pick).

## When the region stays in image pixels

A rectangle you drag becomes a `--roi` in the recording's own pixels only when it is drawn on an unedited frame from a run's `frames/` folder. On an edited image, or one that no `frames.tsv` row describes, the block gives the rectangle in the image's own pixels, and the page shows the reason under the preview. Draw the region on an unedited frame instead, or extract it with `frames --roi`. The skill page explains [how the copy block maps a rectangle]({{< relref "/docs/skills/aitask-screen-recording" >}}#pick), and [the `pick` warnings]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits) say what counts as an edit.

## No display

When there is no display to open the page on, as in an SSH session, `pick` still writes the page and names its path, and the agent chooses the frames itself. Open the page from a machine with a browser if you still want to pick. The skill page explains [how `pick` opens the page]({{< relref "/docs/skills/aitask-screen-recording" >}}#no-display).

## Related

- [`pick` reference]({{< relref "/docs/skills/aitask-screen-recording" >}}#pick): what it reads, every key, the copy block line by line, and the warnings
- [Animation from a Prototype Recording]({{< relref "/docs/workflows/screen-recordings/animation" >}}): measuring the span you marked
- [Extract Exact Frames for Close Inspection]({{< relref "/docs/workflows/screen-recordings/exact-frames" >}}): full-resolution frames of a span, to pick from
