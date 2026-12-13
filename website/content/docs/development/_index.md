---
title: "Development Guide"
linkTitle: "Development"
weight: 70
description: "The framework's public architecture: file formats, where state lives, the rules of its subsystems, and the scripts an integrator can call"
depth: [advanced]
---

These pages describe how aitasks is put together, for readers who configure or extend it, integrate it with other tools, or read its scripts: the formats of task and plan files, where each piece of state is stored, which component writes it, and the exact rules of subsystems such as gates and the merge mutex.

## Architecture and file formats

- [Framework Architecture]({{< relref "/docs/development/architecture" >}}): the `ait` dispatcher, the directory layout, the shared shell libraries, and the branches that hold task IDs, task locks and task data.
- [Task File Format]({{< relref "/docs/development/task-format" >}}): the YAML frontmatter of task files, plan files and archive storage.
- [Review Guide Format]({{< relref "/docs/development/review-guide-format" >}}): review guide files, their vocabulary files and how guides are matched to code.
- [Framework Session Store]({{< relref "/docs/development/framework-session" >}}): session records, frozen captures and re-pick handoffs.

## Workflow rules

- [Gate rules]({{< relref "/docs/development/gates" >}}): how a task's enforced gate set is derived, how results are recorded, and when gates let a task archive.
- [Merge Mutex]({{< relref "/docs/development/merge-mutex" >}}): which merges it serializes and how to clear one a dead session left held.
- [Premise Staleness Rules]({{< relref "/docs/development/premise-staleness" >}}): which tasks the premise check evaluates and what each answer does.
- [Manual Verification Rules]({{< relref "/docs/development/manual-verification" >}}): the checklist format, the verification loop and autonomous runs.
- [Contribution Metadata and Overlap Check]({{< relref "/docs/development/contribution-check" >}}): the metadata block in contribution issues and how the overlap check scores them.

## Skills, agents and runtimes

- [Skill Templating and Dispatch]({{< relref "/docs/development/skill-templating" >}}): how a profile-aware skill renders into its per-profile, per-agent variant.
- [Adding a New Code Agent]({{< relref "/docs/development/adding-a-new-code-agent" >}}): where the checklist for supporting another coding agent lives.
- [Framework Development Skills]({{< relref "/docs/development/skills" >}}): skills used to develop the framework itself.
- [PyPy Runtime]({{< relref "/docs/development/pypy" >}}): how the board's PyPy interpreter is chosen, with diagnostics and overrides.
- [Screen Recording Analysis Reference]({{< relref "/docs/development/screen-recording-analysis" >}}): how the screen-recording helper picks frames and measures animations.

## Changing the framework itself

The pages above describe the framework as it runs in your project. Working on aitasks in its own repository, for example to fix a script or add a feature, is covered by the repository's contributor documentation: [`CLAUDE.md`](https://github.com/beyondeye/aitasks/blob/main/CLAUDE.md) for running the tests and the linter, and the engineering docs under [`aidocs/framework/`](https://github.com/beyondeye/aitasks/tree/main/aidocs/framework) for coding, testing and documentation conventions and for how the aitasks repository cuts its own releases. Building this website locally is described in [`website/README.md`](https://github.com/beyondeye/aitasks/blob/main/website/README.md).

To release your own project with aitasks, see the [Releases workflow]({{< relref "/docs/workflows/releases" >}}).
