---
title: "Contribution Metadata and Overlap Check"
linkTitle: "Contribution Check"
weight: 18
description: "The metadata block in contribution issues, which issues count as contributions, how the overlap check scores, comments and labels, its command line, its CI jobs per platform, and what ait setup installs"
depth: [advanced]
---

A contribution issue created by [`/aitask-contribute`]({{< relref "/docs/skills/aitask-contribute" >}}) carries a metadata block that describes the change. The overlap check, `aitask_contribution_check.sh`, compares that block with the blocks of the other open contribution issues and posts its analysis as a comment on the issue. CI runs it when a contribution issue arrives, and [`/aitask-contribution-review`]({{< relref "/docs/skills/aitask-contribution-review" >}}) reads both the block and the comment. Setting up the check and reviewing issues are covered in [Contribution Flow]({{< relref "/docs/workflows/contribute-and-manage/contribution-flow" >}}).

## The metadata block

`/aitask-contribute` writes the block as an HTML comment at the end of the issue body, after the diffs, so the rendered issue does not show it. The issue's title starts with `[Contribution] `.

```html
<!-- aitask-contribute-metadata
contributor: alice
contributor_email: 1234567+alice@users.noreply.github.com
based_on_version: 0.9.2
fingerprint_version: 1
areas: backend
file_paths: src/api/handlers.py,src/api/routes.py
file_dirs: src/api
change_type: enhancement
auto_labels: area:backend,scope:enhancement
-->
```

| Field | Value |
|-------|-------|
| `contributor` | The contributor's account name: the GitHub login or the GitLab username of the authenticated CLI. Without one, `git config user.name`. |
| `contributor_email` | The address used for commit attribution: `<id>+<login>@users.noreply.github.com` on GitHub, `<username>@users.noreply.gitlab.com` on GitLab, otherwise `git config user.email`. |
| `based_on_version` | The aitasks version installed in the contributor's checkout (the `.aitask-scripts/VERSION` file), also for a contribution to your own project; `unknown` when the file is missing. |
| `fingerprint_version` | Schema version, currently `1`. A block without it counts as no metadata. |
| `areas` | The code area the contribution was made in: a framework area, or a project area from `aitasks/metadata/code_areas.yaml`. A contribution from a custom path has `unknown`. The check reads the value as a comma-separated list. |
| `file_paths` | The changed files, sorted and comma-separated. |
| `file_dirs` | The unique parent directories of the changed files, comma-separated (a file at the repository root contributes its own name). |
| `change_type` | The scope chosen for the contribution: `bug_fix`, `enhancement`, `new_feature`, `documentation` or `other`. |
| `auto_labels` | Suggested labels, `area:<areas>,scope:<change_type>`. See [Labels](#labels) for which ones are applied. |

Fields are line-separated `key: value` pairs. A reader finds the first line that contains `<!-- aitask-contribute-metadata` and takes the lines after it up to the first line that contains `-->`. The block can sit anywhere in the body; `/aitask-contribute` always puts it last. `ait issue-import` reads `contributor` and `contributor_email` into the imported task, and the overlap check and the review skill read the other fields except `based_on_version`, which is informational: no tool reads it.

## Which issues count as contributions

A contribution issue is an open issue that has the `contribution` label or contains the `<!-- aitask-contribute-metadata` marker. The label alone is not enough, because both platforms drop labels silently: GitHub drops labels set by an issue author without push access, and GitLab drops labels set by an author who is not a project member. `/aitask-contribute` reads the label back after it creates the issue and warns when it is missing, and the issue is still created.

A label filter therefore misses an external contributor's issue: on GitHub, `label:contribution` in the UI and `gh issue list --label contribution`; on GitLab, the label filter of the issue list, `glab issue list --label contribution` and the `labels=contribution` API filter. On GitHub the installed workflow labels each contribution issue when it is opened, so the filter becomes a usable shortcut, but it still misses issues opened before the workflow was installed and issues whose labeling step failed (the workflow logs a warning and goes on). Nothing applies the label afterwards on GitLab. A GitHub search for the marker text is no substitute either: the marker sits inside an HTML comment, which search may not index.

The overlap check and the review helper both read every open issue, page by page, keep the contribution issues, and only then apply their limit, so newer ordinary issues cannot push an older contribution out of the result. Pull requests are left out. The result is sorted newest first and holds at most 50 issues unless `--limit` says otherwise.

The review helper's listing is the complete view:

```bash
./.aitask-scripts/aitask_contribution_review.sh list-issues
```

It prints one block per issue, or `NO_ISSUES` when there is none:

```text
@@@ISSUE:42@@@
TITLE:[Contribution] Retry failed uploads
HAS_METADATA:true
```

`HAS_METADATA:true` means the issue has a block with a `fingerprint_version`. Only those issues can be reviewed and imported, and `/aitask-contribution-review` offers only those when you run it without an issue number.

## The overlap check

The check scores the target issue against each other contribution issue that has a fingerprint, and posts one analysis comment.

### Scoring

Each pair of issues gets a score from the fields they share:

| Signal | Weight | Description |
|--------|--------|-------------|
| File path match | ×3 | Number of shared file paths |
| Directory match | ×2 | Number of shared directories |
| Area match | ×2 | Number of shared code areas |
| Change type match | +1 | Both issues have the same change type |

A score puts the pair in a class:

| Score | Class | Meaning |
|-------|-------|---------|
| 7 or more | high | Very likely related, a strong merge candidate |
| 4 to 6 | likely | Worth investigating |
| 1 to 3 | low | Probably unrelated |

Issues that share nothing (score 0) and issues without a fingerprint are left out. Low scores stay in the comment; `/aitask-contribution-review` takes from the overlap results only issues that scored 4 or more. It also takes every issue that the issue's body or any of its comments references as `#N` and that has a metadata block, open or not. The analysis comment links each issue in its table as `#N`, so in practice every listed issue with a metadata block becomes a candidate, whatever its score.

### The analysis comment

The comment is headed `## Contribution Overlap Analysis`. It has a table of the five highest-scoring issues, each with its link, its score and class, its title, and the shared files, directories, areas and change type with the points each one adds. Under the table, a `### Suggested Labels` section lists the issue's `auto_labels` that already exist as labels in the repository. The last line is a machine-readable block:

```html
<!-- overlap-results top_overlaps: 42:7,38:4 overlap_check_version: 1 -->
```

`top_overlaps:` lists the issues of the table as comma-separated `issue_number:score` pairs, highest score first. `overlap_check_version: 1` is the version of the scoring. The block is in the comment, never in the issue body.

When no issue scores above 0, the comment says that no overlapping contribution issues were found, and the block has no `top_overlaps:` field: `<!-- overlap-results overlap_check_version: 1 -->`. That comment lists no labels, although matching labels are still applied. An issue with no fingerprint gets the same comment, and no labels are applied to it.

### Labels

The issue author writes `auto_labels`, and the CI job runs on issues opened by anyone, so the check applies a suggested label only when it is in the `area:` or `scope:` namespace, has a value after the prefix, and already exists in the repository. It never creates a label. Any other suggested label that exists in the repository is listed in the comment and not applied; a suggested label that does not exist is neither listed nor applied. On GitHub the check reads the repository's labels with `gh label list --limit 200`, so a label outside the first 200 it returns counts as missing; on GitLab it reads every page. When the repository's labels cannot be read, nothing is listed or applied.

### Repeat runs and read failures

The check posts at most one analysis per issue. Before posting, it reads every comment on the issue, however long the thread, and looks for an `<!-- overlap-results` block:

- An analysis is found: the check posts nothing and reports that it skipped. An analysis found among the comments that could be read counts even when other comments could not be read.
- Every comment was read and none is an analysis: the check posts its comment.
- Some comments could not be read and none of those read is an analysis: the check posts nothing, applies the labels, and exits with a non-zero status, so a re-run decides.

A post that fails also ends the run with a non-zero status, before any label is applied.

## Running the check by hand

```bash
./.aitask-scripts/aitask_contribution_check.sh <issue_number> [OPTIONS]
```

| Flag | Description |
|------|-------------|
| `--platform github\|gitlab` | Platform to use. By default it is detected from the `origin` remote's URL, which must contain `github` or `gitlab`; pass the flag for a GitHub Enterprise or self-hosted GitLab URL without that word. |
| `--repo OWNER/REPO` | Target repository (default: the repository of the git remote; on GitLab, `CI_PROJECT_ID` takes precedence over `--repo` when it is set). |
| `--limit N` | How many contribution issues, newest first, to compare with the target (default: 50). All open issues are scanned and the limit applies after filtering. |
| `--dry-run` | Print the comment to stdout. Nothing is posted and no label is applied. |
| `--silent` | Suppress informational output. |

On GitHub the check needs `gh`, authenticated (a `GH_TOKEN` or `GITHUB_TOKEN` works), and `jq`. A GitHub Enterprise repository works, because the host is resolved the way `gh issue` commands resolve it; pass `--platform github` when its URL does not contain `github`. On GitLab it needs `jq` and either an authenticated `glab` or `GITLAB_TOKEN`, a project access token with `api` scope; `CI_JOB_TOKEN` cannot reach the issue, note and label endpoints. With `--repo`, or without an authenticated `glab`, the check calls the GitLab REST API with `GITLAB_TOKEN`, at `CI_API_V4_URL` when it is set and at gitlab.com otherwise.

The check exits with a non-zero status when the issue or the issue list cannot be fetched, when a post fails, and when an incomplete comment read stopped it from posting.

## CI on each platform

The shipped CI templates run the check from GitHub Actions or GitLab CI; Bitbucket has no issues to check.

### GitHub Actions

The workflow is `.github/workflows/contribution-check.yml`, a complete workflow of its own (template: `.aitask-scripts/ci_templates/github/contribution-check.yml`).

- Trigger: `issues.opened` when the body contains the `aitask-contribute-metadata` marker and the issue does not carry the `contribution` label yet (the run then applies the label), or `issues.labeled` when the label applied is `contribution`. An issue opened with the label is checked once, through its `labeled` event.
- Concurrency: a run for an issue waits while another run for the same issue is in progress (a per-issue concurrency group, `cancel-in-progress: false`). Events that do not qualify never enter the queue, so unrelated label events cannot displace a pending check.
- Token: the job uses `GITHUB_TOKEN`, which GitHub Actions provides, with `issues: write` permission. No setup is needed.
- CLI: `gh` is preinstalled on GitHub-hosted runners; the job installs `jq` when it is missing.
- Schedule: none. The workflow runs only on issue events.

### GitLab CI

The job is a `contribution-check:` job in `.gitlab-ci.yml` (template: `.aitask-scripts/ci_templates/gitlab/contribution-check-job.yml`). It runs in `stage: test` on `alpine:latest`, installs `bash`, `curl`, `jq` and `git`, and calls the GitLab REST API with curl.

- Trigger: a triggered pipeline (pipeline source `trigger`) with the `ISSUE_IID` variable set checks that one issue. A scheduled pipeline scans the open issues updated in the last 6 hours and checks each one that has the `contribution` label or the `aitask-contribute-metadata` marker. `ait setup` creates neither the trigger nor the schedule; set the schedule to run every 6 hours so that consecutive scans cover the whole time.
- Failures in a scan: a check that fails for one issue is logged, and the scan goes on with the next issue. A listing that fails or comes back incomplete fails the job.
- Token: a project access token with `api` scope, stored as the CI/CD variable `GITLAB_TOKEN`. `CI_JOB_TOKEN` cannot reach the issue, note and label endpoints.

### Bitbucket

Bitbucket Cloud has no issue tracker (Atlassian removed it and its API on 20 August 2026). There is nothing for an overlap check to read or comment on, so the contribution check and its CI pipeline are not available on Bitbucket. Running the check with `--platform bitbucket` stops with that explanation, and `ait setup` installs nothing on a Bitbucket remote.

If your `bitbucket-pipelines.yml` still has a `contribution-check` custom pipeline from an earlier setup, remove it and its schedule by hand: it reports success while checking nothing. `ait setup` warns when it finds one, and never edits the file itself.

## What ait setup installs

`ait setup` reads the platform from the `origin` remote's URL, then:

- creates the `contribution` label, through an authenticated `gh` or `glab`. Without one it warns, and you create the label in the platform's settings. On GitLab an existing label makes the creation fail, which setup reports as information;
- installs the CI configuration, after asking `[Y/n]` on a terminal (a run without a terminal accepts).

How it treats files that already exist:

| Platform and state | What setup does |
|---|---|
| GitHub, no workflow | Installs the template. |
| GitHub, the current template | Nothing; reports it up to date. |
| GitHub, an unmodified earlier shipped template (line endings ignored) | Offers to update it to the current template. Commit the updated file. |
| GitHub, a workflow you edited | Leaves it unchanged with a warning; merge the current template by hand. |
| GitLab, no `.gitlab-ci.yml` or an empty one | Writes the template as `.gitlab-ci.yml`. |
| GitLab, a file that mentions `contribution-check` anywhere (such as a current job) and has none of the outdated markers below | Nothing; reports it present. |
| GitLab, a file with a `contribution-check:` job from an earlier template | Leaves it unchanged and warns that the job predates the current template, naming what is wrong: a scheduled scan that lists only issues labeled `contribution` (so it misses non-members' issues), or a cutoff computed with `date -u -d '6 hours ago'`, which BusyBox `date` on the job's Alpine image rejects. Copy the job again from the template. |
| GitLab, any other non-empty file (one that does not mention `contribution-check`) | Leaves it unchanged and warns; merge the job by hand and keep `test` in your `stages:` list. |
| Bitbucket | Installs nothing; warns about a leftover `contribution-check` pipeline. |
| No remote, or a remote whose URL contains none of `github`, `gitlab` or `bitbucket` | Skips the label and the CI configuration. Run `ait setup` again after adding the remote; for a self-hosted server, follow [Manual setup]({{< relref "/docs/workflows/contribute-and-manage/contribution-flow" >}}#manual-setup). |

## Platform support

| Feature | GitHub | GitLab |
|---------|--------|--------|
| Contribution issue discovery | Label or metadata (scans all open issues) | Label or metadata (scans all open issues) |
| Event-driven check | Yes (`issues.opened`, `issues.labeled`) | Yes (triggered pipeline with `ISSUE_IID`) |
| Scheduled scan | No | Yes (every 6 hours, schedule created by you) |
| CLI | `gh` | `glab`, or curl with `GITLAB_TOKEN` |
| Token in CI | `GITHUB_TOKEN` (provided) | `GITLAB_TOKEN` (project access token you create) |
| `contribution` label created by setup | Yes | Yes |
| Comment posting | Yes | Yes |

Bitbucket is not in the table because Bitbucket Cloud has no issue tracker (see [Bitbucket](#bitbucket)).
