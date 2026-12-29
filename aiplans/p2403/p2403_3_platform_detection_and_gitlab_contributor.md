---
Task: t2403_3_platform_detection_and_gitlab_contributor.md
Parent Task: aitasks/t2403_fix_changelog_release_and_contribution_import_defects.md
Sibling Tasks: aitasks/t2403/t2403_1_release_skills_base_tag_sync_and_commit.md, aitasks/t2403/t2403_2_contribution_import_matching_and_dedupe.md, aitasks/t2403/t2403_4_revert_child_lookup_and_deferred_unpack.md
Archived Sibling Plans: aiplans/archived/p2403/p2403_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2403_3: Safe destination, identity and submission for contributions

The task file's "Implementation Plan" holds the required behaviour (items 1 to 11). This plan gives
the order of work and the code details.

## Steps

1. **URL functions in `lib/task_utils.sh`.** Move the split out of `release_publication_origin`:
   `split_remote_url <url>` sets host, path, scheme kind (`http`, `ssh`, `scp`) and explicit port,
   without user info. Its character checks (`rp_charset_only`) move or stay reachable, because
   `test_contribute.sh` copies only a few library files. Run both release-notify tests before and
   after: the output must not change.
2. **Detection.** `detect_platform_from_url` tests the host, then the "GitLab under a path"
   tolerance. `detect_platform` calls it. Apply the same rule inline in `aitask_setup.sh` and,
   for the public hosts only, in `repo_fetch.sh`. One URL table in `tests/test_repo_fetch.sh`
   runs through all three functions.
3. **Emails.** `gitlab_noreply_email <id> <username> <web_url>` and the GitHub twin in
   `task_utils.sh`; both print nothing without a numeric id. Use them in `aitask_contribute.sh`
   and `aitask_pr_import.sh`.
4. **Destination** in `aitask_contribute.sh`: `resolve_destination` runs before `--list-changes`
   and sets the platform, host, slug and full URL once. All `ARG_REPO:-DEFAULT` readers change to
   these values: the CLI calls use the full form, `fetch_upstream_file` only the slug. It refuses
   the unclear remotes and the Bitbucket origin. The unsupported-upstream check runs in
   downstream mode only, for `--list-changes` and for the diff.
5. **Identity.** Remove the `git config` fallback from `resolve_contributor`. The metadata block
   leaves out both lines when there is no name. Check that `parse_contribute_metadata` and the
   contribution check accept that.
6. **Create once.** In `github_create_issue`, retry only on the proven missing-label message with
   no issue URL in the output. In `gitlab_create_issue`, remove the retry. `create_issue` prints
   the check-before-retry message on any failure and on a success without a URL.
7. **Saved preview.** `--dry-run --save-preview`, `--submit-preview <file> --preview-sha256 <hex>`
   and `--discard-preview <file>`:
   - JSON written with `jq`, by `mktemp` with a fixed name pattern, mode 600, with a format
     version. The body is stored exactly, including its trailing newline.
   - Submission copies, hashes with `artifact_sha256`, compares, then parses the copy. All fields
     are required and typed. Then only `source_check_cli` and the create helper run.
   - Conflicting options are refused in `parse_args`, before any other work.
   - `source_check_cli` and the label check use the saved platform and host.
8. **Several areas** (item 7): split on commas in `resolve_area_dirs` callers and in the metadata
   builder. Validate every area name.
9. **`aitask-contribute/SKILL.md` Step 7**: preview with `--save-preview`, show the destination,
   submit with the digest, discard on "Edit" and "Abort", summary per issue from `ATTRIBUTION:`.
10. **Step 6b** of `aitask-contribution-review/SKILL.md` and its verb `apply-attribution <task>
    --name --email --issue` in `aitask_contribution_review.sh`. It prints
    `ATTRIBUTION:<set|kept|name_only|none>|<credited: yes or no>`; the skill picks the comment
    text from it. `--issue` is written as today.
11. **Messages** (item 8), tests (item 9), docs (item 10), note to t2251 (item 11).

## Files to change

- `.aitask-scripts/aitask_contribute.sh`
- `.aitask-scripts/aitask_contribution_review.sh`
- `.aitask-scripts/aitask_pr_import.sh`
- `.aitask-scripts/aitask_setup.sh`
- `.aitask-scripts/lib/task_utils.sh`
- `.aitask-scripts/lib/release_publication.sh`
- `.aitask-scripts/lib/repo_fetch.sh`
- `.aitask-scripts/ci_templates/gitlab/contribution-check-job.yml`
- `.claude/skills/aitask-contribute/SKILL.md`
- `.claude/skills/aitask-contribution-review/SKILL.md`
- `tests/test_contribute.sh`
- `tests/test_contribution_review.sh`
- `tests/test_pr_contributor_metadata.sh`
- `tests/test_setup_contribution_workflow.sh`
- `tests/test_repo_fetch.sh`
- `tests/test_release_notify.sh`
- `website/content/docs/development/contribution-check.md`
- `website/content/docs/skills/aitask-pick/commit-attribution.md`
- `website/content/docs/skills/aitask-contribute.md`
- `website/content/docs/skills/aitask-contribution-review.md`
- `website/content/docs/workflows/contribute-and-manage/contribution-flow.md`

## Verification

- All tests named in the task pass; every key case in item 9 has a control on the old code.
- No test calls a real `gh` or `glab`: the stubs fail on an unknown command.
- Manual check, without creating an issue: `--dry-run --save-preview` in a scratch project shows
  the right destination, digest and attribution, and `--discard-preview` removes the file.
- `shellcheck`, `./.aitask-scripts/aitask_skill_verify.sh` and `check_links.py --build` are clean.

## Completion

Evaluate the risk of this plan when the task is picked and add a `## Risk` section (the
`risk_evaluated` gate needs it). After implementation follow **Step 9 (Post-Implementation)** of
the task workflow for cleanup, archival and merge.
