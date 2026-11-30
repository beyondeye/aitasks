---
title: "Contribute and Manage Contributions"
linkTitle: "Contributions"
weight: 36
description: "End-to-end guide for sharing changes and managing incoming contributions with aitasks"
depth: [intermediate]
---

aitasks covers both sides of a contribution: contributors who want to share a change, and maintainers who review incoming work and implement it. Each maintainer path ends in a task that goes through the normal task workflow, and the person who contributed is credited in its commit.

## Choose a path

- **Import an issue.** Maintainers turn issues from their issue tracker, such as bug reports and feature requests, into tasks with `ait issue-import` and implement them as usual. When the task is archived, you are asked what to do with the issue: close it with the implementation notes, comment on it, close it without a comment, or leave it alone. See [Issue Tracker]({{< relref "/docs/workflows/issue-tracker" >}}).
- **Import a pull request.** Instead of merging a pull request as submitted, a maintainer runs `/aitask-pr-import`: it analyzes the PR with AI, checks the approach against the project's conventions, and creates a task with an implementation plan that keeps the contributor's intent. When the task is archived, you are asked whether to close the pull request with the implementation notes. See [PR Import]({{< relref "/docs/workflows/pr-workflow" >}}).
- **Contribute without forking.** A contributor who changed the aitasks framework, or a project that uses aitasks, runs [`/aitask-contribute`]({{< relref "/docs/skills/aitask-contribute" >}}) in their own checkout, with no fork, branch or pull request. The skill helps pick the changed area and files, summarizes the diffs, asks for the motivation and opens a structured issue on the destination repository, with metadata that lets the maintainer's tools detect overlapping contributions. One session can split unrelated changes into several issues.
- **Review and import contribution issues.** Maintainers run [`/aitask-contribution-review`]({{< relref "/docs/skills/aitask-contribution-review" >}}) on an incoming contribution issue. It checks whether the issue was already imported, finds related contributions by their overlap scores and `#N` references, reads their diffs, and recommends merging several issues into one task, importing the issue alone, folding existing tasks into it or updating an existing task instead. An optional CI check scores each new contribution issue against the open ones. See [Contribution Flow]({{< relref "/docs/workflows/contribute-and-manage/contribution-flow" >}}).

## Attribution

The contributor's name and email travel with the work. A contribution issue carries them in its metadata, and an imported pull request carries its author's; the import stores them in the task's `contributor` and `contributor_email` fields. When you commit the task, the workflow adds a `Co-Authored-By` trailer for that person, the same way for both paths (see [Commit Attribution]({{< relref "/docs/skills/aitask-pick/commit-attribution" >}})). When several contribution issues are imported as one task, the commit credits all their contributors (see [merged contributions]({{< relref "/docs/skills/aitask-pick/commit-attribution" >}}#merged-contributions)).
