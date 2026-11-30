---
title: "Issue Tracker Development Workflow"
linkTitle: "Issue Tracker"
weight: 30
description: "Round-trip workflow between issue trackers (GitHub, GitLab, Bitbucket) and aitasks"
aliases: ["/docs/workflows/github-issues/"]
depth: [intermediate]
---

Turn the issues in your issue tracker into tasks, implement them with the usual task workflow, and report back on each issue when its task is done and again when a release ships it. [`ait issue-import`]({{< relref "/docs/commands/issue-integration" >}}#ait-issue-import) and [`ait issue-update`]({{< relref "/docs/commands/issue-integration" >}}#ait-issue-update) talk to the tracker. The import detects it from your git remote, and the update from the issue's URL.

## The full cycle

1. **Import.** Run `ait issue-import`, browse the open issues in fzf, preview them, and choose the ones to import as tasks. The issue's labels become task labels, and the task type is auto-detected from labels (bug, chore, documentation, feature, performance, refactor, style, test), so a label such as `docs` sets `documentation`. `feature` is the fallback: it is set when no label matches one of the other types. The task's `issue` field links back to the issue.

2. **Implement.** Pick the task with [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) and plan, implement and review it as usual.

3. **Update the issue.** When the task is archived, you are asked what to do with its issue: **Close with notes**, **Comment only**, **Close silently** or **Skip**. The comment carries the implementation notes from the task's plan and lists the task's commits ([how `ait issue-update` finds them]({{< relref "/docs/commands/issue-integration" >}}#ait-issue-update)). A task imported from several merged issues then asks the same question for each issue it was merged from.

4. **Report the release.** An issue you closed or commented on is recorded in the [release ledger]({{< relref "/docs/commands/issue-integration" >}}#the-release-ledger). Only GitHub and GitLab issues are recorded. After you publish a release that contains the task's commits, run [`ait release-notify`]({{< relref "/docs/commands/issue-integration" >}}#ait-release-notify): it comments "Released in vX.Y.Z" on the issue with a link to the release, so the reporter learns which version ships the fix. It posts only after the release is verifiably published, and only from the machine the project names in `release_notify_host` ([the designated machine]({{< relref "/docs/commands/issue-integration" >}}#the-designated-machine)).

## Batch import

```bash
ait issue-import --batch --all --skip-duplicates    # Import all open issues
ait issue-import --batch --range 10-20 --parent 5   # Import as children of task 5
```
