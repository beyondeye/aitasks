---
date: 2026-12-11T15:03:17+02:00
title: "v0.44.0: Re-pick a task with its history, One filter for every minimonitor, and Lighter monitoring"
linkTitle: "v0.44.0"
description: "This release is mostly about agents you've put aside and the minimonitor that watches them. A re-picked task can now pick up where the last session left off, and minimonitors are easier to steer and cheaper to run."
author: "aitasks team"
---


This release is mostly about agents you've put aside and the minimonitor that watches them. A re-picked task can now pick up where the last session left off, and minimonitors are easier to steer and cheaper to run.

## Re-pick a task with its history

When you re-pick a frozen agent's task, you no longer have to start from scratch. Press `C` in `ait frozenagent` and the new agent gets a summary of what the previous session was doing. It checks that summary against the approved plan before it continues. Plain Restore and Re-pick still work the way they always have.

## One filter for every minimonitor

The minimonitor filter is now a single cycle (all, active, the three workflow phases, inactive and a new `starred` stop). Every minimonitor on the same tmux server follows it, and the key-hint mode is shared the same way. You can also clear out or restart every minimonitor companion at once with `ait minimonitor --despawn-all` and `--respawn-all`.

## Lighter monitoring

Background maintenance now runs once per tmux server instead of in every monitor. Subscribed minimonitors have also stopped calling tmux on every tick. With many agents open, you should see noticeably less CPU use.

## Keep the "what's next" suggestion

When a child task finishes, sitrep now saves which sibling to pick next. You can close the finished agent's window without losing that suggestion. Run `ait sitrep next-sibling <parent>` whenever you want a fresh one.

## Safer Codex approvals

When Codex asks whether to always allow a command, the shadow's new `>ap` capability explains what you'd be approving. It suggests a narrow rule only when it can verify one is safe. You save the rule yourself, so nothing gets approved behind your back.

---

---

**Full changelog:** [v0.44.0 on GitHub](https://github.com/beyondeye/aitasks/releases/tag/v0.44.0)
