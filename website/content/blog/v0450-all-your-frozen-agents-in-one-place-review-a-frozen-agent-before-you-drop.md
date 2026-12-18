---
date: 2026-12-18T07:42:26+02:00
title: "v0.45.0: All your frozen agents in one place, Review a frozen agent before you drop it, and See who's waiting for your review"
linkTitle: "v0.45.0"
description: "This release is about knowing what your agents are up to, and what's left to do once they stop. Frozen agents are easier to manage as a group, sitrep can review one before you let it go, and the monitors now tell you when an agent is waiting on you."
author: "aitasks team"
---


This release is about knowing what your agents are up to, and what's left to do once they stop. Frozen agents are easier to manage as a group, sitrep can review one before you let it go, and the monitors now tell you when an agent is waiting on you.

## All your frozen agents in one place

Press `F` in the monitor or minimonitor to see every frozen agent, grouped by repository, along with whether its viewer is open, exited or closed. From there you can open or close viewers for a whole repository or a single agent, and `Enter` shows the task's full description. Pressing `q` in a viewer now really closes it. When you pick the next task, you can also tick a box to drop the frozen agent, and the drop only happens once the new agent is confirmed running.

## Review a frozen agent before you drop it

Sitrep's new `>a <agent>` reads through one frozen agent's session and turns anything worth keeping into sitrep items. It saves findings as it goes, so a long review picks up where it left off if the agent loses its context. From the sitrep TUI, press `v` on an item's details to ask for this review of one of its frozen sources.

## See who's waiting for your review

When an agent finishes implementing and stops at the review prompt, that's now recorded. The monitor and minimonitor show a REVIEW phase you can filter on, and the board no longer tells you to "resume implementation" for a task that is waiting on you. The done `✓` also turns blue only once the workflow has actually finished.

## Smarter shadow feedback

Each minimonitor row with a shadow now shows how many concerns need your attention, whether the review came back clean, and whether that feedback is still current. Two new shadow capabilities help you act on it: `>ct` weighs each concern's cost against its benefit, and `>pt` reviews a whole plan against one concern you name.

## Five priority levels and trail lookups

Task priority now has five levels, with `medium-low` and `medium-high` between the old three. And `ait trail member-of <id>` tells you which trails a task belongs to. When a trail member is archived, the workflow tells you what's next in that trail.

---

---

**Full changelog:** [v0.45.0 on GitHub](https://github.com/beyondeye/aitasks/releases/tag/v0.45.0)
