---
title: "/aitask-changelog"
linkTitle: "/aitask-changelog"
weight: 60
description: "Generate a changelog entry from commits and archived plans"
maturity: [stable]
depth: [intermediate]
---

Generate a changelog entry by analyzing commits and archived plans since the last release. Orchestrates the `ait changelog` command with AI-powered summarization.

**Usage:**
```
/aitask-changelog
```

> **Note:** Must be run from the project root directory. See [Skills overview](..) for details.

## Step-by-Step

1. **Sync check** — Fetches from `origin` and, when local `main` is behind `origin/main`, offers to run `git pull --rebase origin main` into the branch you have checked out, to continue with the local history, or to abort. A failed fetch only warns. The check looks at `main` alone, so when you release from another branch, bring that branch up to date yourself before you start, and if the check offers the pull, choose **Skip sync (changelog may be incomplete)**
2. **Gather release data** — Runs [`ait changelog --gather`]({{< relref "/docs/commands/issue-integration" >}}#ait-changelog), which starts at the highest local `v*` tag (by version, on any branch) and collects the commits from that tag to the commit you have checked out, with each task's issue type, plan file and implementation notes. The skill passes no base tag of its own, and with no `v*` tag in the repository the gathering stops. When no commit carries a task id, the skill offers to draft an entry from the raw commit messages or to abort
3. **Summarize plans** — Reads each task's archived plan file and generates concise user-facing summaries (what changed from the user's perspective, not internal details)
4. **Draft changelog entry** — Groups the summaries by issue type, one heading per type that has entries: `### Features` (feature), `### Bug Fixes` (bug), `### Improvements` (refactor), `### Documentation`, `### Performance`, `### Style Changes` (style), `### Tests` (test) and `### Maintenance` (chore). Tasks of type `enhancement` and `manual_verification` are gathered too, but no heading is defined for them, so check whether the draft includes them and under which heading. Format: `- **Task name** (tNN): summary`
5. **Version number** — Reads the `VERSION` file and the newest version in CHANGELOG.md, suggests the next patch and minor versions after the version in the `VERSION` file, and asks you to pick one or enter your own
6. **Version validation** — Ensures the selected version is strictly greater than the latest version in CHANGELOG.md (semver comparison)
7. **Overlap detection** — Checks if any gathered tasks already appear in the latest changelog section. If overlap found, offers: "New tasks only", "Replace latest section", or "Abort"
8. **Review and finalize** — Shows the complete formatted entry for approval. Options: "Write to CHANGELOG.md", "Edit entry", or "Abort"
9. **Write CHANGELOG.md** — Inserts the entry after the `# Changelog` header (or in place of the latest section, when you chose to replace it), and creates the file when it does not exist
10. **Informal entry (optional)** — Drafts a blog-style version of the same release for `CHANGELOG_HUMANIZED.md`: a short intro and the 3 to 5 most notable features, each under its own `##` heading. You can write it, edit it, or skip it
11. **Commit** — Commits `CHANGELOG.md` and `CHANGELOG_HUMANIZED.md` in one commit that names both paths. It fails when either file is not yet tracked (a first run, or no `CHANGELOG_HUMANIZED.md` because the informal entry was skipped); commit `CHANGELOG.md` yourself in that case

## Key Features

- User-facing summaries: focuses on what changed, not implementation details
- Version validation prevents duplicate or regressive version numbers
- Overlap detection handles incremental changelog updates when some tasks were already documented
- Supports both new CHANGELOG.md creation and insertion into existing files

## Workflows

For where the skill fits in a release, including a maintenance release and a project's first release, see [Releases]({{< relref "/docs/workflows/releases" >}}).
