---
title: "Code Agent Skills"
linkTitle: "Skills"
weight: 50
description: "Reference for aitasks skills across supported code agents"
---

aitasks provides code agent skills that automate the full task lifecycle. Claude Code is the source of truth (`/aitask-*`); OpenCode and other slash-style agents use the same syntax, while Codex CLI wrappers use `$aitask-*`.

_Claude Code, Codex CLI, OpenCode, and other supported coding agents (agent availability depends on installed wrappers)_.

> **Start here:** [`/aitask-pick`](aitask-pick/) is the hub skill — it drives the full pick → plan → implement → review → archive lifecycle. Read that first, then branch based on use case: creation with [`/aitask-explore`](aitask-explore/), batch/remote with [`/aitask-pickrem`](aitask-pickrem/) or [`/aitask-pickweb`](aitask-pickweb/), review with [`/aitask-review`](aitask-review/) and [`/aitask-qa`](aitask-qa/).

> **Multi-agent support:** Codex CLI wrappers are installed in `.agents/skills/`; OpenCode wrappers are installed in `.opencode/skills/`; Claude Code skills live in `.claude/skills/`. Invoke skills with `/aitask-pick`, `/aitask-create`, etc. in Claude Code, OpenCode, and other slash-style agents, or with `$aitask-pick`, `$aitask-create`, etc. in Codex CLI. Run `ait setup` to install the wrappers detected for your agent. `ait setup` also registers a question server for Codex CLI, so interactive prompts work in default mode; OpenCode uses native `skill` and native `ask`. If OpenCode is launched in plan mode, its read-only tool restriction may cause task locking to be skipped — see [Known Issues]({{< relref "/docs/installation/known-issues" >}}).

> **Run from the project root.** aitasks expects to be invoked from the directory containing `.git/` — the root of your project's git repository. All skills use relative paths (e.g., `./.aitask-scripts/aitask_ls.sh`) and expect to start there. Launching an agent from a subdirectory can break path-based permissions and wrapper assumptions, and in Claude Code it will also trigger repeated permission prompts. Always `cd` there before launching your agent.

## Skill Overview

### Task Implementation

Core workflow skills for picking and implementing tasks.

| Skill | Description |
|-------|-------------|
| [`/aitask-pick`](aitask-pick/) | The central skill — select and implement the next task (planning, branching, implementation, archival) |
| [`/aitask-resume`](aitask-resume/) | Resume an in-flight task from its gate-ledger checkpoint — programmatic re-entry surface |
| [`/aitask-pickrem`](aitask-pickrem/) | Autonomous remote variant of /aitask-pick — zero interactive prompts, profile-driven |
| [`/aitask-pickweb`](aitask-pickweb/) | Sandboxed variant for Claude Code Web — local metadata storage, requires follow-up with /aitask-web-merge |
| [`/aitask-web-merge`](aitask-web-merge/) | Merge completed Claude Web branches to main and archive task data |

### Gates

Run and satisfy a task's verification gates. For the CLI equivalents, see [Gates]({{< relref "/docs/commands/gates" >}}).

| Skill | Description |
|-------|-------------|
| [`/aitask-run-gates`](aitask-run-gates/) | Run a task's declared gates and explain the result — the conversational front of the gate orchestrator |
| [`/aitask-gate-docs-updated`](aitask-gate-docs-updated/) | The `docs_updated` verifier — updates the project's documentation, with your confirmation, during task review |
| [`/aitask-docs-review`](aitask-docs-review/) | Review doc pages against the project's doc-update guide: reader level, prose, and a fresh-reader test for beginner pages |

### Task Management

Create, organize, and wrap tasks.

| Skill | Description |
|-------|-------------|
| [`/aitask-create`](aitask-create/) | Create tasks interactively via code agent prompts |
| [`/aitask-explore`](aitask-explore/) | Explore the codebase interactively, then create a task from findings |
| [`/aitask-fold`](aitask-fold/) | Identify and merge related tasks into a single task |
| [`/aitask-priority`](aitask-priority/) | Explain tasks in simple words, recommend a priority for each with reasons, and save the one you confirm |
| [`/aitask-trail`](aitask-trail/) | Create, refresh, or show an implementation trail — which tasks should land next, in what waves, and why |
| [`/aitask-backlog-roadmap`](aitask-backlog-roadmap/) | Rank the background-work backlog into a conflict-aware implementation trail — an advisory estimate of what to pick up alongside work in flight |
| [`/aitask-sitrep`](aitask-sitrep/) | The repository's sitrep steward — one persisted todo list, finished agents' wrap-ups turned into action and watch items. Opened with `ait sitrep` |
| [`/aitask-revert`](aitask-revert/) | Revert changes associated with completed tasks — fully or partially |
| [`/aitask-wrap`](aitask-wrap/) | Wrap uncommitted changes into an aitask with retroactive documentation |
| [`/aitask-note`](aitask-note/) | Send durable context to a task that already exists — advisory input its next reader chooses to consume |

### Contributions

Import external work and contribute changes back.

| Skill | Description |
|-------|-------------|
| [`/aitask-pr-import`](aitask-pr-import/) | Import a pull request as an aitask with AI-powered analysis and implementation plan |
| [`/aitask-contribute`](aitask-contribute/) | Turn local changes into structured contribution issues for upstream repos |
| [`/aitask-contribution-review`](aitask-contribution-review/) | Analyze contribution issues for duplicates and overlaps, then import as tasks |

### Code Review

Review code and manage review guides.

| Skill | Description |
|-------|-------------|
| [`/aitask-explain`](aitask-explain/) | Explain files: functionality, usage examples, and code evolution traced through aitasks |
| [`/aitask-qa`](aitask-qa/) | Run QA analysis on any task — discover tests, run them, identify gaps, and create follow-up test tasks |
| [`/aitask-review`](aitask-review/) | Review code using configurable review guides, then create tasks from findings |
| [`/aitask-shadow`](aitask-shadow/) | Advisory companion beside a running agent: explains its output, helps you decide, examines its plan, reviews its implementation. Launched from minimonitor or monitor |
| [`/aitask-reviewguide-classify`](aitask-reviewguide-classify/) | Classify a review guide by assigning metadata and finding similar guides |
| [`/aitask-reviewguide-merge`](aitask-reviewguide-merge/) | Compare two similar review guides and merge, split, or keep separate |
| [`/aitask-reviewguide-import`](aitask-reviewguide-import/) | Import external content as a review guide with proper metadata |

### Skill Authoring

Create reusable skills from source material.

| Skill | Description |
|-------|-------------|
| [`/aitask-learn-skill`](aitask-learn-skill/) | Learn a new static skill from a pane, file, URL, or repository source |

### Design

Reason about design proposals before committing to one, and read designs and bugs out of screen recordings.

| Skill | Description |
|-------|-------------|
| [`/aitask-brainstorm-discuss`](aitask-brainstorm-discuss/) | Discuss brainstorm proposals with an advisory agent: compare, explain, question, and check for flaws and risks. Launched from the brainstorm TUI |
| [`/aitask-screen-recording`](aitask-screen-recording/) | Turn a screen recording into contact sheets, key frames and measured animation timing — for bug reports and for implementing motion |

### Configuration & Reporting

Settings, statistics, and model management.

| Skill | Description |
|-------|-------------|
| [`/aitask-add-model`](aitask-add-model/) | Register a known code agent model, optionally promoting it to the default |
| [`/aitask-refresh-code-models`](aitask-refresh-code-models/) | Research latest AI code agent models and update model configuration files |
| [`/aitask-stats`](aitask-stats/) | View completion statistics |
| [`/aitask-changelog`](aitask-changelog/) | Generate changelog entries from commits and plans |
| [`/aitask-docs-gap`](aitask-docs-gap/) | Find website docs gaps for a release and create one documentation task |
| [`/aitask-work-report`](aitask-work-report/) | Draft a manager-facing work report from selected board columns |
| [Verified Scores](verified-scores/) | How skill satisfaction ratings accumulate into verified model scores |

---

**Next:** [Command Reference]({{< relref "commands" >}})
