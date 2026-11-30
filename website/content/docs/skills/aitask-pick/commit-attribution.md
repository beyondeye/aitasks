---
title: "Commit Attribution"
linkTitle: "Commit Attribution"
weight: 20
description: "How task-workflow composes contributor and code-agent coauthor trailers"
depth: [advanced]
---

When a task implementation is committed, the workflow can attach two kinds of attribution:

- an imported contributor trailer when the task carries `contributor` and `contributor_email` metadata
- a code-agent trailer for the agent recorded in `implemented_with`

This applies when the shared task workflow commits the implementation, after you approve **Commit changes**, in `/aitask-pick` and the other skills that route through it. Direct-commit variants such as `/aitask-pickrem`, `/aitask-pickweb`, and `/aitask-wrap` use the same composition rules.

## Commit Format

The commit subject always stays:

```text
<issue_type>: <description> (t<task_id>)
```

Optional attribution blocks are appended below the subject.

For a PR-imported task:

```text
feature: Add dark mode support (t42)

Based on PR: https://github.com/owner/repo/pull/15

Co-Authored-By: octocat <12345+octocat@users.noreply.github.com>
Co-Authored-By: Codex/GPT5.4 <codex@aitasks.io>
```

For an issue-imported task that carries contributor metadata but no `pull_request` URL:

```text
feature: Add portable sed helper (t142)

Co-Authored-By: contributor-name <contributor@example.com>
Co-Authored-By: Codex/GPT5.4 <codex@aitasks.io>
```

If the task has no contributor metadata, the imported-contributor block is omitted entirely.

## Contributor Metadata Sources

Contributor attribution is not limited to pull requests. The workflow uses imported task metadata:

- PR-imported tasks can provide `pull_request`, `contributor`, and `contributor_email`
- issue-imported tasks can also provide `contributor` and `contributor_email`, for example when `ait issue-import` imports an issue created via `/aitask-contribute`
- issue-imported tasks made from several merged contribution issues also provide `contributors` and `related_issues` (see [Merged contributions](#merged-contributions))

If a `pull_request` URL is present, the commit message includes a `Based on PR:` line ahead of the contributor trailer. Otherwise, the contributor block is just the `Co-Authored-By` line.

### Merged contributions

`ait issue-import --batch --merge-issues 38,39,42` imports several contribution issues as one task, and `/aitask-contribution-review` runs it when you choose to merge related issues. The task credits each contributor whose issue carries contributor metadata:

- The **primary issue** is the one whose diff has the most added and removed lines (the first such issue on a tie), and the task's `issue` field links it. When it names a contributor, the name goes into `contributor`, and the email into `contributor_email` when the metadata has one. The commit gets that contributor's `Co-Authored-By` trailer only when both are set.
- **Secondary contributors** are the authors of the other issues. They are stored in a `contributors:` list with one entry per issue; `email` is left out when the issue's metadata has none, and an issue that names no contributor gets no entry:

  ```yaml
  contributors:
    - name: bob
      email: bob@example.com
      issue: https://github.com/owner/repo/issues/38
  ```

  Secondary contributors get no trailer. The commit body names them on one line between the subject and the trailers, with each issue number taken from the entry's `issue` URL:

  ```text
  Also based on contributions from: bob (#38), charlie (#15)
  ```

- `related_issues` lists the URLs of all the source issues, the primary one included. It records where the task came from and does not change the commit message.

The commit of a merged task with a code-agent trailer:

```text
feature: Add dark mode and theme support (t42)

Also based on contributions from: bob (#38), charlie (#15)

Co-Authored-By: primary-author <primary@example.com>
Co-Authored-By: Codex/GPT5.4 <codex@aitasks.io>
```

### Contributor email formats

`ait pr-import` and `/aitask-pr-import` compute `contributor_email` from the PR author when they create the task, so the commit needs no platform lookup:

| Platform | `contributor_email` |
|---|---|
| GitHub | `<id>+<username>@users.noreply.github.com`, with the numeric user id from the GitHub API; `<username>@users.noreply.github.com` when the id lookup fails |
| GitLab | `<id>+<username>@noreply.gitlab.com`, with the numeric user id from the GitLab API; `<username>@noreply.gitlab.com` when the id lookup fails. When the API returns an empty user list, the importer stores `null+<username>@noreply.gitlab.com`, so check the `contributor_email` of a task imported from GitLab |
| Bitbucket | the author name itself when it is an email address, otherwise `<username>@bitbucket.org` (Bitbucket has no noreply scheme) |

An issue-imported task takes `contributor_email` from the contribution metadata that `/aitask-contribute` writes into the issue.

## Code-Agent Trailer Source

The code-agent trailer is resolved from the task's `implemented_with` metadata:

```yaml
implemented_with: codex/gpt5_4
```

The workflow runs:

```bash
ait codeagent coauthor "codex/gpt5_4"
```

That command returns machine-readable fields including:

- `AGENT_COAUTHOR_NAME`
- `AGENT_COAUTHOR_EMAIL`
- `AGENT_COAUTHOR_TRAILER`

The workflow appends `AGENT_COAUTHOR_TRAILER` directly to the final commit message.

## Coauthor Email Domain

The email domain for code-agent trailers comes from the project-level file `aitasks/metadata/project_config.yaml`:

```yaml
codeagent_coauthor_domain: aitasks.io
```

The resolver generates agent-specific emails such as:

- `codex@aitasks.io`
- `claudecode@aitasks.io`
- `opencode@aitasks.io`

`ait setup` seeds this field with `aitasks.io`, and teams can change it to any domain they want to use for custom code-agent attribution.

## Failure Behavior

- If contributor attribution is available, it is always kept.
- If `contributor` is set without `contributor_email`, no contributor trailer is added, because the platforms link a co-author only through a valid email.
- If `implemented_with` is missing, no code-agent trailer is added.
- If `ait codeagent coauthor` fails, only the code-agent trailer is skipped. The commit still proceeds with the normal subject line and any contributor attribution that was already available.

## Claude Code Note

Claude Code uses the same resolver as the other supported agents. The resolver's trailer is the only code-agent trailer in the commit message; the workflow adds no separate hardcoded Claude trailer.
