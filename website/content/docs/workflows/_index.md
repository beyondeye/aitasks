---
title: "Workflow Guides"
linkTitle: "Workflows"
weight: 40
description: "End-to-end workflow guides for common aitasks operations"
---

This section describes common usage patterns that combine the CLI tools and code agent skills into end-to-end development workflows.

<!-- t594_7 note: these six groupings (Tasks / Parallel / Review & Quality / Git / Reporting / Maintenance) are candidate source data for a `workflow_category` Hugo taxonomy. When t594_7 adds Docsy label/taxonomy support, this manual grouping can be replaced by taxonomy-driven rendering. -->

## Tasks

The full task lifecycle — capturing ideas quickly, wrapping ad-hoc work into tracked tasks, decomposing large items into children, and consolidating overlap.

- [Capturing Ideas](capturing-ideas/) — Quickly capture task ideas without breaking your flow.
- [Retroactive Tracking](retroactive-tracking/) — Wrap ad-hoc changes into the aitasks framework after the fact.
- [Follow-Up Tasks](follow-up-tasks/) — Creating follow-up tasks, querying existing tasks, and updating them with new findings.
- [Task Notes](task-notes/) — Send durable advisory context to a task that already exists, with opportunistic live delivery.
- [Premise Staleness Check](premise-staleness/) — Advisory check, when a task is picked, that reports whether the files its premise depends on changed since it was last known valid.
- [Creating Tasks from Code](create-tasks-from-code/) — Browse source files, select a line range, and spawn a task pre-seeded with a file reference.
- [Task Decomposition](task-decomposition/) — Breaking complex tasks into manageable child subtasks.
- [Task Consolidation](task-consolidation/) — Merging overlapping or duplicate tasks into a single actionable task.
- [Exploration-Driven](exploration-driven/) — Start with codebase exploration, create tasks from findings.
- [Bug-Report Intake](bug-report-intake/) — Turn a Discord channel into a bug-report intake: a sandboxed agent explores the repo, asks the reporter questions in-thread, and files a task.

## Parallel

Running multiple tasks side by side, front-loading planning work, and farming out execution to remote web sandboxes.

- [Parallel Development](parallel-development/) — Working on multiple tasks simultaneously with concurrency safety.
- [Crash Recovery](crash-recovery/) — Resume a task whose prior agent died mid-implementation, with a survey of leftover work before deciding to reclaim or drop.
- [Freeze and Restore Agents](freeze-and-restore-agents/) — Freeze finished agents to free their processes while keeping their output readable in place, and bring them back by restore or re-pick.
- [Sitrep](sitrep/) — Keep one persisted todo list per repository, so finished agent windows can be closed without losing what they said was left to do.
- [Parallel Planning](parallel-planning/) — Front-load complex task design work while other implementations run in parallel.
- [Implementation Trails](implementation-trails/) — Record which tasks should land next, in what waves, and why, as a durable artifact you can refresh and read on the board.
- [Multi-Project](multi_project/) — Register linked projects by name, keep the project registry current, and create tasks, send notes and point at files in another project.
- [Cross-Project Dependencies](cross_project_dependencies/) — Block, read, update, and plan tasks across linked projects with cross-repo dependencies and the `--project` flag.
- [Claude Code Web](claude-web/) — Implement a task in a Claude Code Web session, then merge and archive it from your own machine.

## Review & Quality

Keeping the codebase correct and understandable — structured code review, test coverage analysis, and tracing why existing code exists.

- [Code Review](code-review/) — Systematic code review using review guides, separate from implementation.
- [QA and Testing](qa-testing/) — Systematic test coverage analysis and follow-up task creation.
- [Upstream Defect Follow-up](upstream-defect-followup/) — Automatic prompt to spawn a follow-up bug task when diagnosis surfaces a separate, pre-existing defect.
- [Manual Verification](manual-verification/) — Human-checked verification items (TUI flows, live agent launches, artifact inspection) as first-class gated tasks.
- [Risk Evaluation](risk-evaluation/) — Opt-in planning step that rates code-health and goal-achievement risk, then offers mitigations as spawned follow-up tasks or inline plan phases.
- [Shadow Agent](shadow-agent/) — Launch an advisory companion agent that reads a running agent's output, helps with prompts and plans, reviews the implementation, diagnoses failures, and spawns skill-learning sessions.
- [Explain](explain/) — Use code evolution history to rebuild understanding of why code exists.

## Screen Recordings

Hand your agent a screen recording instead of describing it: reproduce a bug from a clip, or implement an animation from a prototype.

- [Screen Recordings]({{< relref "/docs/workflows/screen-recordings" >}}) — Overview: choosing a walkthrough, reading order, privacy.
- [Bug Report from a Recording]({{< relref "/docs/workflows/screen-recordings/bug-report" >}}) — Key screens, brief glitch frames and a cited step-by-step report.
- [Spot a Hang, a Black Flash or a Silent Gap]({{< relref "/docs/workflows/screen-recordings/hang-black-silence" >}}) — Freeze, black and silence rows from ffmpeg's detectors.
- [Animation from a Prototype Recording]({{< relref "/docs/workflows/screen-recordings/animation" >}}) — Measured duration, easing and spring fits, translated to code.
- [Extract Exact Frames for Close Inspection]({{< relref "/docs/workflows/screen-recordings/exact-frames" >}}) — Full-resolution native frames at an exact time or over a span, with a geometry manifest.
- [Prepare Images by Hand, Then Feed Them to the Agent]({{< relref "/docs/workflows/screen-recordings/hand-edited-images" >}}) — Edit extracted frames in any tool and hand the folder back as labelled contact sheets.
- [Pick Frames Visually and Hand Them to the Agent]({{< relref "/docs/workflows/screen-recordings/pick-frames" >}}) — Choose frames on a page in your browser and paste the selection back to the agent.
- [Review or Measure a Curated Image Sequence]({{< relref "/docs/workflows/screen-recordings/image-sequences" >}}) — Run the bug review or the animation measurement on a folder of images.
- [Recording Tips]({{< relref "/docs/workflows/screen-recordings/recording-tips" >}}) — Capture a recording that analyses well on Android, iOS and desktop.

## Git

Round-tripping with issue trackers, pull requests, upstream contributions, releases, and reverts — the flows that cross aitasks' boundary with the wider git ecosystem.

- [Issue Tracker](issue-tracker/) — Round-trip workflow between issue trackers (GitHub, GitLab, Bitbucket) and aitasks.
- [PR Import](pr-workflow/) — End-to-end guide for creating aitasks from pull requests.
- [Contributions](contribute-and-manage/) — Sharing changes back upstream and managing incoming contributions with aitasks.
- [Releases](releases/) — Write release notes from your task data and tell the issues a release resolves.
- [Revert Changes](revert-changes/) — Reverting features or changes that are no longer needed.

## Reporting

Communicating work outward — summarizing what is planned and in progress for people who do not read the board.

- [Work Report](work-report/) — Draft a forward-looking status report from the board columns you already maintain.

## Maintenance

- [Repository Maintenance](repo-maintenance/) — Periodic upkeep: archiving old tasks, pruning explain caches, changelog/release prep, diagnosing the task-data worktree, and upgrading the framework.

---

**Next:** [Code Agent Skills]({{< relref "/docs/skills" >}})
