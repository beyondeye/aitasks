---
title: "Contribution Flow"
linkTitle: "Contribution Flow"
weight: 10
description: "How incoming contribution issues are analyzed for duplicates, scored for overlap, and reviewed with AI"
depth: [advanced]
---

Contribution issues reach your repository from [`/aitask-contribute`]({{< relref "/docs/skills/aitask-contribute" >}}). Only an issue that carries its metadata block can be reviewed and imported with [`/aitask-contribution-review`]({{< relref "/docs/skills/aitask-contribution-review" >}}), so an issue written by hand needs the same block. To import them as tasks without duplicates, set up the CI overlap check, which scores each new contribution issue against the other open ones and comments on it, and review each issue with that skill, which uses that analysis and the code diffs to propose how to import. The metadata format, the scoring and the CI behaviour are specified in [Contribution Metadata and Overlap Check]({{< relref "/docs/development/contribution-check" >}}).

## Set up the overlap check

1. Run `ait setup` in your repository. It recognizes the platform when the `origin` remote's URL contains `github` or `gitlab`, and creates the `contribution` label, through an authenticated `gh` or `glab`; without one, create the label yourself in the platform's settings. A self-hosted server whose URL contains neither word gets no label and no CI configuration; use [Manual setup](#manual-setup) instead. Then setup asks before installing the CI configuration:
   - on GitHub, `.github/workflows/contribution-check.yml`, which runs on issue events and needs no further setup;
   - on GitLab, `.gitlab-ci.yml` with a `contribution-check:` job, written only when the file does not exist yet or is empty.
2. On GitLab, finish the job's setup:
   - create a project access token with `api` scope and store it as the CI/CD variable `GITLAB_TOKEN` (`CI_JOB_TOKEN` cannot read or write issues, notes and labels);
   - keep `test` in your `stages:` list, since the job uses `stage: test`;
   - create a pipeline schedule that runs every 6 hours; each scheduled run checks the contribution issues updated in the last 6 hours. To check an issue as soon as it arrives, also start the pipeline through a trigger that sets the `ISSUE_IID` variable.
3. Commit the CI file and push it, since CI runs what the remote has. At its end `ait setup` offers to commit the framework files it wrote, the CI file among them.

A workflow you have edited, or a non-empty `.gitlab-ci.yml` that does not mention `contribution-check`, is left unchanged with a warning: merge the current template into it by hand, as in [Manual setup](#manual-setup). In `.gitlab-ci.yml`, when a `contribution-check:` job was copied from an older template, setup warns about it and leaves the file unchanged; copy the job again from the current template. [What ait setup installs]({{< relref "/docs/development/contribution-check" >}}#what-ait-setup-installs) lists how setup treats each existing file.

The check is not available on Bitbucket, because Bitbucket Cloud has no issue tracker; see [Bitbucket]({{< relref "/docs/development/contribution-check" >}}#bitbucket) for removing a leftover pipeline. The per-platform triggers and tokens are in [CI on each platform]({{< relref "/docs/development/contribution-check" >}}#ci-on-each-platform).

### Manual setup

Use these steps when you do not run `ait setup`, or when your project already has a CI configuration. The templates are in `.aitask-scripts/ci_templates/`:

- GitHub: copy `.aitask-scripts/ci_templates/github/contribution-check.yml` to `.github/workflows/contribution-check.yml`. It is a complete workflow of its own.
- GitLab: with no `.gitlab-ci.yml` yet, copy `.aitask-scripts/ci_templates/gitlab/contribution-check-job.yml` to `.gitlab-ci.yml`. Otherwise add its `contribution-check:` job to your existing file, and check that the job's `stage: test` is in your `stages:` list (or change the job's stage to one you declare). Then finish the GitLab steps above.

Create the `contribution` label manually on your platform.

## Find contribution issues

Do not rely on the `contribution` label to find contributions. GitHub silently drops labels from issue authors without push access, and GitLab drops them from authors who are not project members, so an external contributor's issue is often open without the label, and label filters in the UI, the CLI and the API do not show it. On GitHub the installed workflow adds the label when the issue is opened, but it still misses issues opened before the workflow was installed; on GitLab nothing adds it afterwards.

Run `/aitask-contribution-review` without an issue number instead. It lists those of the 50 newest open contribution issues that carry metadata, newest first, whether or not they are labeled, and lets you pick one. [Which issues count as contributions]({{< relref "/docs/development/contribution-check" >}}#which-issues-count-as-contributions) explains the rule and the `list-issues` helper behind the listing.

## Review and import an issue

1. Run `/aitask-contribution-review 42` for issue #42, or pick the issue from the listing. The skill shows the contributor, the areas, the change type and the changed files. If a task's `issue` field ends in the same issue number, the skill names that task, and you choose whether to continue anyway or stop. The match uses the number only, and it misses an issue that was imported as a secondary source of a merged task or whose task `ait zip-old` has bundled, so open the named task and check its issue link before you decide.
2. Check the related issues. The skill collects the issues that the CI analysis scored 4 or more and the contribution issues that the issue or its comments reference as `#N`, and shows them in a table with their scores, contributors and changed files. When the issue has no analysis comment yet, it offers to run the overlap check locally; that run posts nothing.
3. Read the AI analysis of the diffs. It reads the actual code changes of the issue and of each related issue, and looks for the same files or functions touched (the strongest sign that they belong together), the same bug fixed in different ways (merge them and keep the best approach), complementary changes (merge and combine them), or issues that are unrelated despite similar metadata (keep them apart).
4. Choose how to import: merge the related issues into one task, import only this issue, or skip without creating a task.
5. If existing tasks already cover the contribution's scope, choose how to handle them: fold them into the new task, update one of them with the contribution instead of creating a task, or ignore the overlap.
6. The skill runs the import, `ait issue-import --merge-issues` for a merged task or `--issue` for a single one, and commits the new task. One run creates at most one task, so run the skill again for each unrelated issue.

The new task carries the contributor's name and email in `contributor` and `contributor_email`, and its `issue` field links the contribution issue. Implement it with `/aitask-pick` as usual. When you commit the task, the workflow adds a `Co-Authored-By` trailer for the contributor (see [Commit Attribution]({{< relref "/docs/skills/aitask-pick/commit-attribution" >}})). A merged import credits every contributor, and the task lists all its source issues (see [merged contributions]({{< relref "/docs/skills/aitask-pick/commit-attribution" >}}#merged-contributions)). When the task is archived, you are asked whether to close the contribution issue with the implementation notes, or to comment on it, and the same for each other source issue of a merged import.

The skill's full step list, including the fold and update paths, is on the [`/aitask-contribution-review`]({{< relref "/docs/skills/aitask-contribution-review" >}}) page.
