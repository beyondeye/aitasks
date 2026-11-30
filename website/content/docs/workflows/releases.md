---
title: "Releases Workflow"
linkTitle: "Releases"
weight: 80
description: "Write release notes from your task data and tell the issues a release resolves"
depth: [intermediate]
---

Write the notes for a new release of your project from the task data you already have. The task workflow writes each commit message as `<issue_type>: <description> (tNN)`, so every commit carries its task id, such as `(t212)`, and each finished task leaves an archived plan with its Final Implementation Notes. [`/aitask-changelog`]({{< relref "/docs/skills/aitask-changelog" >}}) reads both and drafts the `CHANGELOG.md` entry. Tagging and publishing the release stay with your project's own process.

The changelog is gathered from the highest `v*` tag in your local repository, on any branch, up to the commit you have checked out. The procedure below assumes that tag is the previous release of the line you are releasing. For a maintenance release or a project with no tag yet, see [Other release lines and a first release](#other-release-lines-and-a-first-release).

## Release a version

The example releases `v1.4.0` of a backend service whose last release is `v1.3.0`.

1. Switch to the branch you release from and bring it up to date with its remote:

   ```bash
   git switch main
   git pull --rebase
   ```

   The skill checks only whether `main` is behind `origin/main`, so it cannot tell you that another release branch is out of date.

2. Run `/aitask-changelog` in your code agent. It gathers the tasks committed since `v1.3.0` and drafts a user-facing summary for each, grouped by issue type. It asks for the version and suggests the next patch and minor versions after the one in a `VERSION` file at the repository root; you pick one or enter your own. It refuses a version that is not higher than the newest one in `CHANGELOG.md`. When the newest section of `CHANGELOG.md` already lists some of the tasks, you choose between keeping only the new ones, replacing that section, and stopping. Review and edit the draft:

   ```markdown
   ## v1.4.0

   ### Features

   - **Rate limit per api key** (t212): Each API key has its own request
     limit, so one busy client cannot slow down the others.

   ### Bug Fixes

   - **Logout on page refresh** (t219): Refreshing a page close to session
     expiry keeps you logged in.
   ```

   Once you approve it, the skill writes the entry to `CHANGELOG.md`. It also offers an informal, blog-style version for `CHANGELOG_HUMANIZED.md`, which you can skip. Then it commits both files in one commit that names `CHANGELOG.md` and `CHANGELOG_HUMANIZED.md`. That commit fails when either file is not yet tracked, for example on the first run or when you skipped the informal entry and the file does not exist, so check with `git status -- CHANGELOG.md` before you tag and commit the entry yourself if it is still uncommitted.

3. Optionally, run [`/aitask-docs-gap`]({{< relref "/docs/skills/aitask-docs-gap" >}}) to find changes in the release that shipped without documentation. When it finds gaps, it lists them and offers to create one documentation task for all of them or for the ones you choose, or to stop with the report only; when it finds none, it reports that the docs are complete.

4. Tag and publish the release with your project's own process: bump your version file if you have one, tag `v1.4.0`, push the tag, and create the release on your platform. The new `CHANGELOG.md` section can be its notes.

5. Optionally, tell the issues that the release resolves. When a task that came from an issue is archived and you close or comment on the issue, the issue is recorded in the [release ledger]({{< relref "/docs/commands/issue-integration" >}}#the-release-ledger). Once the release is published on GitHub or GitLab, preview the comments, then post them, with the same tag both times:

   ```bash
   ait release-notify --tag v1.4.0 --dry-run
   ait release-notify --tag v1.4.0
   ```

   Each issue whose task has commits in the release gets a "Released in v1.4.0" comment with a link to the release page. Always pass `--tag`: without it both runs take the highest `v*` tag, which after a maintenance release is not the release you just published.

   Posting runs only on the machine that `release_notify_host` in `aitasks/metadata/project_config.yaml` names ([the designated machine]({{< relref "/docs/commands/issue-integration" >}}#the-designated-machine)). With the key unset, a posting run posts nothing and shows the line to add; the `--dry-run` preview still lists what would be posted and reports the designation as unset. The `release_publication_*` keys in the same file set what a published release must have, such as a successful workflow run or uploaded assets ([publication policy]({{< relref "/docs/commands/issue-integration" >}}#publication-policy)). If the task data is behind its remote, the release is not yet published, or another check fails, nothing is posted, every issue stays pending, and the command says what to fix before you run it again.

## Other release lines and a first release

**A maintenance release.** Suppose `v1.4.0` exists and you release `v1.3.2` from a `release-1.3` branch. `/aitask-changelog` would gather from `v1.4.0`, the highest tag. Gather on the maintenance branch with an explicit base instead, and write the `## v1.3.2` entry from that output yourself or with your code agent:

```bash
git switch release-1.3
ait changelog --gather --from-tag v1.3.1
```

[`ait changelog`]({{< relref "/docs/commands/issue-integration" >}}#ait-changelog) lists each task with its issue type, plan file, notes and commits. To notify the issues, run `ait release-notify --tag v1.3.2`; it takes `v1.3.1`, the next lower tag, as the previous release.

**A first release.** With no `v*` tag in the repository, the gathering stops, so `/aitask-changelog` cannot draft the first entry. Write it by hand, for example from `git log --oneline`, and tag the release. The next release is gathered from that tag.

## Tips

- Run `/aitask-changelog` before you tag, so the notes are ready when you publish.
- Check that each summary in the draft describes what changed for your users, not file names or internals.
- After a release, `ait zip-old` bundles old archived task and plan files; see [Repository Maintenance]({{< relref "/docs/workflows/repo-maintenance" >}}).
