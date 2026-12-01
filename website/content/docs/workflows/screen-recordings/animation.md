---
title: "Animation from a Prototype Recording"
linkTitle: "Animation"
weight: 20
description: "Measure an animation's duration and easing from a recording, choose a curve, and translate it to Compose, CSS or SwiftUI"
depth: [intermediate]
---

Measure an animation's duration and easing from a recording of a prototype or an existing app, and write it as Compose, CSS or SwiftUI code.

## Before you start

When you have the animation's source, measure it there instead: Compose Animation Preview in Android Studio and the Animations panel in Chrome DevTools show the real durations and curves. A curve fitted from video is for when there is no source, such as a designer's prototype, a competitor's app or a production build.

Record one motion per recording, with the screen still for about half a second before and after it, at 60 fps or more. For the most precise timing, record with animations slowed down (see [Slowed capture](#slowed-capture)). More capture advice is in [Recording Tips]({{< relref "/docs/workflows/screen-recordings/recording-tips" >}}).

## 1. Run anim mode

Mention the recording and ask for the animation's timing; the agent runs the helper. To run it yourself:

```bash
./.aitask-scripts/aitask_screen_recording.sh anim prototype.mp4 --out /tmp/video-prep/prototype-anim
```

`anim` splits the recording into motion segments, `s01`, `s02`, … in time order, measures each one's progress frame by frame and fits easing curves to it. The Screen Recording Analysis reference explains [how `anim` finds and measures a motion]({{< relref "/docs/development/screen-recording-analysis" >}}#anim-mode-how-a-motion-is-measured).

## 2. Check the segment

1. Look at the segment's contact sheet, to confirm it is the animation you meant.
2. Read the segment's row and geometry line in `summary.md`. Its `motion` column names what moves. An edge kind, where one edge leads as in a slide or a bottom sheet entering, is measured exactly, overshoot included. For what the other kinds mean and how exact each one is, see [the `motion` kinds]({{< relref "/docs/development/screen-recording-analysis" >}}#anim-mode-how-a-motion-is-measured).
3. Act on any warning before trusting the fit. The [warnings table]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits) says what each one means and what to do.

## 3. Read the duration

1. Implement the fitted duration. The summary also gives a visible duration, which reads short when the motion starts or ends so slowly that its first or last frames barely change, as with ease-in-out and Material 3 decelerate curves. The fitted duration covers those slow tails. The analysis reference defines [how the two durations are measured]({{< relref "/docs/development/screen-recording-analysis" >}}#anim-mode-how-a-motion-is-measured).
2. Round it. Timing is precise to about one frame (±17 ms at 60 fps), so report "about 300 ms". Snap to a design-token duration only when it lies within one frame of the fitted value.
3. Re-record when the numbers look suspicious. A large frame interval in the summary means dropped frames and coarser timing; record again at a higher frame rate, or slowed, rather than trusting a fit to noisy data.

## 4. Choose a curve

The fit table is sorted by RMSE, the fitting error in progress units (1.0 is the whole movement).

- Fits within about 0.005 RMSE of each other are indistinguishable at this resolution. Pick the one the target platform names: Compose or Material 3 tokens for Android, CSS keywords for the web, the iOS defaults.
- Use the custom cubic-bezier only when it clearly wins: its RMSE is under half the best named curve's, and more than 0.01 lower.
- An overshoot above about 2 %, which the summary reports on its own line, means a spring. Use the spring fit, which also names the nearest Compose preset and gives a SwiftUI `response`.

## 5. Translate it to code

```kotlin
// Compose
tween(durationMillis = 300, easing = CubicBezierEasing(0f, 0f, 0.58f, 1f))
spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessMediumLow)
```
```css
transition: transform 300ms cubic-bezier(0, 0, 0.58, 1);
```
```swift
.animation(.timingCurve(0, 0, 0.58, 1, duration: 0.3), value: x)
.animation(.spring(response: 0.314, dampingFraction: 0.5), value: x)
```

## 6. When the fit looks wrong

- When several things move at once, the summary warns that the travel estimate varies. Run again with `--roi X,Y,W,H` around the one element, in source pixels, and repeat for each element. To read the region off a saved frame, convert it with the factor and offset the summary prints.
- When the automatic segments are wrong, or you want an exact span, `--window START-END` analyses exactly that span as one motion. Choose it so that its first frame is still before the motion and its last frame still after it.
- When the recording holds several animations, `--range START-END` limits segment detection to the span of the one you want.
- A fade combined with a move, a motion of only a few pixels and a full-screen push or slide each have their own workaround in the skill's [warnings and known limits]({{< relref "/docs/skills/aitask-screen-recording" >}}#warnings-and-limits). The [`--signal` option]({{< relref "/docs/skills/aitask-screen-recording" >}}#anim-only) chooses which progress signal is fitted.

## Slowed capture

A 60 fps recording times an animation to ±17 ms, and phone screen recorders drop frames under load. Slowing the animation down while recording gives proportionally more samples per curve.

1. On Android, set the animator duration scale, record, and set it back:

   ```bash
   adb shell settings put global animator_duration_scale 5
   # record the animation
   adb shell settings put global animator_duration_scale 1
   ```

2. Analyse with `--time-scale` set to the same factor:

   ```bash
   ./.aitask-scripts/aitask_screen_recording.sh anim slow.mp4 --time-scale 5 --out /tmp/video-prep/slow-anim
   ```

3. Implement the converted numbers. `--time-scale` divides durations and fits by the factor and multiplies spring stiffness by its square, so the numbers to implement are in real time. Everything that locates a moment in the recording, such as segment start times, frame file names, `curve.tsv` and the `--window` and `--range` values you pass, stays in recording time. The skill's [time-basis table]({{< relref "/docs/skills/aitask-screen-recording" >}}#time-basis-under---time-scale) lists every field.

   For example, a 300 ms ease-out recorded at scale 5 takes 1.5 s of the recording: implement about 300 ms, and to re-measure it as an exact span, pass recording seconds, `--window 0.3-2.3`. The analysis reference walks through [that recording's numbers]({{< relref "/docs/development/screen-recording-analysis" >}}#anim-mode-a-worked-example-of---time-scale).

4. Check the result before you implement it:
   - If it looks about N times too fast, the app's animations ignored the scale. Analyse again without `--time-scale`.
   - If every duration looks two to ten times too long on a recording you thought was normal speed, the device may have had a non-default animator duration scale left on.
   - On iOS, the Simulator's Slow Animations setting slows by a fixed factor. Measure an animation whose duration you know first, to confirm the factor before using `--time-scale`.

## See also

- [`/aitask-screen-recording`]({{< relref "/docs/skills/aitask-screen-recording" >}}): every option, the output layout, the time-basis table, and what each warning means
- [Bug Report from a Recording]({{< relref "/docs/workflows/screen-recordings/bug-report" >}}): when the animation is part of a bug
- [Recording Tips]({{< relref "/docs/workflows/screen-recordings/recording-tips" >}})
