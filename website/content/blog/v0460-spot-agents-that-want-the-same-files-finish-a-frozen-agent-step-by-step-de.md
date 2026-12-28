---
date: 2026-12-28T23:50:55+02:00
title: "v0.46.0: Spot agents that want the same files, Finish a frozen agent step by step, and Decide which follow-ups matter"
linkTitle: "v0.46.0"
description: "This release is about running several agents side by side without losing track. You can see when two of them are heading for the same files, finish off frozen agents one step at a time, and decide which follow-up tasks really matter. Claude Opus 5.6 and Sonnet 5.6 are also the new default models."
author: "aitasks team"
---


This release is about running several agents side by side without losing track. You can see when two of them are heading for the same files, finish off frozen agents one step at a time, and decide which follow-up tasks really matter. Claude Opus 5.6 and Sonnet 5.6 are also the new default models.

## Spot agents that want the same files

Each plan now lists the files it will change, and the minimonitor compares those lists for you. When two running tasks share files, you'll see `⇄` and the other task's number on the agent's card, and `O` shows you which files. If you want to know who has already been changing a file, `ait who-edits -- <path>` tells you. For that, turn on edit recording for Claude Code or Codex in `ait setup`, since it's off by default. None of this blocks an agent, it just tells you early.

## Finish a frozen agent step by step

The sitrep TUI has a new **Frozen** tab with every frozen agent in your repository and what each one still needs. Open one and it names the next step, whether that's a review, a question to triage or a decision, and `Enter` starts it. "May be dropped" and "finished" are now two separate facts, and every drop dialog shows both, so you know what you'd be leaving behind.

## Decide which follow-ups matter

Agents create follow-up tasks and guess their priority. The new `/aitask-priority` skill explains each task in simple words, recommends a priority with reasons, and saves the one you confirm. Sitrep does the same for the follow-ups your finished agents leave behind, and you can go through its questions with `i` in the sitrep TUI.

## Task descriptions you can actually read

When you ask the shadow for a task in plain words with `>t`, the answer is now saved. You can read it again in the board, in trails, or by pressing `w` in the minimonitor, and it tells you when the task or plan has changed since. `>tr` writes a fresh one.

## A review loop that looks for cheaper fixes

With the `L` loop armed, a review that raises a costly concern now gets a cost-benefit triage by itself, so the cheaper alternatives are ready when you pick. Concerns are numbered too, which makes it easy to match an explanation to its row in the picker. If you'd rather ask for the triage yourself, set `tmux.shadow_loop_auto_triage` to `false`.

---

---

**Full changelog:** [v0.46.0 on GitHub](https://github.com/beyondeye/aitasks/releases/tag/v0.46.0)
