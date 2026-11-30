---
title: "PR Import Workflow"
linkTitle: "PR Import"
weight: 35
description: "End-to-end guide for creating aitasks from pull requests"
depth: [intermediate]
---

Import a pull request as a task when it has the right idea but cannot be merged as it stands, for example because it needs tests, more review or a different approach to fit your code. The task carries the PR's description and discussion, or the code agent's analysis of the PR when you use `/aitask-pr-import`, as context, goes through planning, implementation and review like any other task, and credits the PR's author in the commit. The PR can be a GitHub pull request, a GitLab merge request or a Bitbucket Cloud pull request; the platform is detected from your git remote.

## Import a PR with analysis

[`/aitask-pr-import`]({{< relref "/docs/skills/aitask-pr-import" >}}) has the code agent analyze the PR against your codebase before it writes the task.

1. Run `/aitask-pr-import` from the project root.
2. Choose how to find the PR: **Enter PR number**, **Browse open PRs**, or **Use existing PR data** for a PR you extracted earlier with `ait pr-import --batch --pr 42 --data-only`.
3. Read the analysis the agent writes about the PR and how it fits your code.
4. Choose **Continue analyzing** to ask about the PR or the code it touches, as many times as you need, then **Create task from this PR**. **Abort** ends the analysis without a task.
5. If pending tasks overlap the PR's scope, the agent lists them. Select the ones the new task fully covers, and they are [folded]({{< relref "/docs/concepts/folded-tasks" >}}) into it.
6. Check the proposed task name, priority, effort, type and labels, then choose **Create task as proposed** or **Modify before creating**.
7. Choose **Save for later** to pick the task up later with `/aitask-pick`, or **Continue to implementation** to plan and implement it now. **Save for later** is the default. A profile with `explore_auto_continue: true` skips this question and continues.

## Import directly

[`ait pr-import`]({{< relref "/docs/commands/pr-import" >}}#ait-pr-import) creates a task from the PR's title, description, comments and metadata (in batch mode also its reviews) without the code agent's analysis. Use it for straightforward PRs, or to import many at once.

```bash
ait pr-import                                          # Choose PRs interactively in fzf
ait pr-import --batch --pr 42                          # Import one PR as a task
ait pr-import --batch --all --skip-duplicates          # Import every open PR not imported yet
ait pr-import --batch --pr 42 --data-only              # Extract the PR's data for /aitask-pr-import
ait pr-import --batch --pr 15 --source gitlab --repo group/project   # A merge request in another GitLab project
ait pr-import --batch --pr 7 --source bitbucket        # A Bitbucket Cloud pull request
```

In interactive mode you choose the PRs, preview each one, and then import it as a basic task, extract its data for `/aitask-pr-import`, or skip it. The command page lists every flag.

Both ways store the PR's URL in the task's `pull_request` field and its author in `contributor` and `contributor_email` (see the [task file format]({{< relref "/docs/development/task-format" >}})).

## After the task is done

Pick the task with [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) and work through it as usual.

1. When you commit the implementation, the commit message gets a `Based on PR:` line with the PR's URL and a `Co-Authored-By` trailer that credits the PR's author:

   ```text
   feature: Add dark mode support (t42)

   Based on PR: https://github.com/owner/repo/pull/15

   Co-Authored-By: octocat <12345+octocat@users.noreply.github.com>
   ```

   [Commit Attribution]({{< relref "/docs/skills/aitask-pick/commit-attribution" >}}) shows the full commit format and the [author email used on each platform]({{< relref "/docs/skills/aitask-pick/commit-attribution" >}}#contributor-email-formats).

2. When the task is archived, you are asked what to do with the PR: close it with a comment that carries the task's implementation notes and commits, post the comment and leave the PR open, close it without a comment, or leave it alone. On Bitbucket, closing declines the PR. [Closing the source PR]({{< relref "/docs/commands/pr-import" >}}#closing-the-source-pr) lists what the comment contains.
