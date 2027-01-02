---
priority: medium-high
priority_changed_at: 1798644175468-7b2a5c2f
priority_reasons: [correctness_risk, user_facing]
priority_explanation: "Outside contributors are expected; a wrong or double post or a published private email cannot be undone."
priority_verified_at: 2026-12-30 17:22
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [contribution, git-integration]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
implemented_with: claudecode/opus5_6
created_at: 2026-12-29 15:44
updated_at: 2027-01-02 20:54
---

## Context

`/aitask-contribute` posts an issue with a diff to a public tracker. Today it can use the wrong
host or repository, publish the contributor's private `git config` address, post something else
than the user approved, or post the issue twice. Platform detection matches a word anywhere in the
URL, and both GitLab private-email formats in the code are wrong.

Measured facts:
- `glab api` has no `--jq` flag (glab 1.138.0: `unknown flag: --jq`), so the GitLab account lookup
  always fails.
- `--list-changes` in a downstream project always stops with `Unknown platform:`.
- Preview and submission are two separate runs of the script that share nothing.

Parent: t2403, split into four independent children (any order). The approved parent plan is
`aiplans/p2403_fix_changelog_release_and_contribution_import_defects.md`; it was reviewed in five
rounds, so keep its decisions unless the code has changed. Line numbers below were read on
2026-12-28/29 and can move: search for the function name first.

## Key Files to Modify

- `.aitask-scripts/aitask_contribute.sh`: `github_resolve_contributor` /
  `gitlab_resolve_contributor`, `github_create_issue` (191), `gitlab_create_issue` (276), the
  label checks, `fetch_upstream_file` (488), `list_changed_files`, `generate_diff`,
  `resolve_contributor`, `build_issue_body`, `create_issue` (744), `parse_args`, `main` (885-1000).
- `.aitask-scripts/aitask_contribution_review.sh`: new verb for Step 6b.
- `.aitask-scripts/aitask_pr_import.sh`: email builders (124, 126, 310, 312).
- `.aitask-scripts/lib/task_utils.sh`: `detect_platform` (4138), `detect_platform_from_url`
  (4155), URL split, email builder.
- `.aitask-scripts/lib/release_publication.sh`: `release_publication_origin` calls the moved split.
- `.aitask-scripts/lib/repo_fetch.sh`: `repo_detect_platform_from_url` (53).
- `.aitask-scripts/aitask_setup.sh`: `_detect_git_platform` (267), the message near 6498.
- `.aitask-scripts/ci_templates/gitlab/contribution-check-job.yml`: header comment.
- `.claude/skills/aitask-contribute/SKILL.md`: Step 7 and the summary.
- `.claude/skills/aitask-contribution-review/SKILL.md`: Step 6b.
- Tests and docs named in the plan below.

## Reference Files for Patterns

- `.aitask-scripts/aitask_opencode_models.sh`: `load_discovery_file` (460) copies the file once,
  hashes the copy and uses that copy. Same pattern for the saved preview.
- `.aitask-scripts/lib/artifact_utils.sh`: `artifact_sha256`.
- `.aitask-scripts/lib/release_publication.sh`: `_rp_gh_repo`, `_rp_glab_repo`,
  `_rp_glab_host_args` show the CLI host arguments.
- `aitask_contribution_check.sh:416` `_bitbucket_issues_removed`: message wording.
- `aitask_update.sh` treats an explicitly empty `--contributor` / `--contributor-email` as "clear".
- `tests/test_contribute.sh`: tests 40-48 hold the `gh` / `glab` stubs for issue creation.
- `detect_platform*` is also used by `aitask_issue_import.sh`, `aitask_issue_update.sh`,
  `aitask_pr_close.sh`, `aitask_contribution_check.sh` and `aitask_release_notify.sh`.

## Implementation Plan

1. **Platform detection.** Match the platform word in the URL's **host**, not the whole URL.
   Handle `https://user@host:port/`, `ssh://git@host/`, `git@host:path`, and SSH aliases such as
   `github.com-work`. Keep one present tolerance: GitLab installed under a path
   (`https://corp.example/gitlab/group/repo`).
   - `lib/task_utils.sh`: the rule lives in `detect_platform_from_url`; `detect_platform` calls it.
   - `aitask_setup.sh:_detect_git_platform`: stays inline, because setup must be self-contained.
   - `lib/repo_fetch.sh:repo_detect_platform_from_url`: same host rule, still `.com`/`.org` only.
   - One URL table in a test runs through all three, so the copies cannot drift.
2. **Explicit destination for every issue call.** Today the host is dropped, and the CLI's own
   default host receives the diff.
   - Move the URL split out of `release_publication_origin` (`lib/release_publication.sh`) into
     `lib/task_utils.sh` as one function returning host and path without credentials. The release
     code calls it and behaves as before.
   - Pass `gh … -R HOST/OWNER/REPO` and `glab … -R https://HOST/GROUP/REPO` in issue creation,
     GitHub's retry without a label, and the label check. Pass `--hostname HOST` to `gh api user`
     and `glab api user`.
   - `--repo` also accepts `HOST/OWNER/REPO` or a URL. A bare slug means `github.com` or
     `gitlab.com`, in framework mode too.
   - Stop and ask for `--source` with a host-qualified `--repo` when the origin does not give a
     clear destination: an SSH host without a dot or with a hyphen in its last label
     (`gitlab-work`, `github.com-work`), the `ssh.github.com` / `altssh.gitlab.com` endpoints,
     an `http(s)` URL with its own port, or GitLab under a path. Detection may still name the
     platform for these; only posting is refused.
   - **Upstream comparison keeps its own value.** A downstream project compares its files with
     upstream through `source_upstream_url`, which adds a fixed public host to the slug. Store
     the parsed slug separately from the CLI destination and give that function only the slug.
     The fetch code supports `github.com`, `gitlab.com` and `bitbucket.org` with
     `<owner>/<repo>`. For any other host, or a nested GitLab group, stop before comparing, in
     `--list-changes` as well: a failed fetch would show every file as new. Clone and project
     mode compare with git and are not affected.
   - Resolve the platform before `--list-changes`, which today stops with `Unknown platform:`
     in a downstream project.
   - **Not in scope:** a host registry, persistent settings, SSH alias discovery, or a separate
     destination check.
3. **Publish exactly what was previewed.** Today the submission looks up the account, chooses
   the comparison mode, builds the diff and reads `origin` again. Each can differ from the
   approved preview.
   - `--dry-run --save-preview` also writes a private temporary file with the platform, full
     repository URL, title, complete issue body, label choice and attribution state. It prints
     `PREVIEW:<file>`, `PREVIEW_SHA256:<digest>`, `DESTINATION:<platform>|<URL>` and
     `ATTRIBUTION:<full|name_only|none>` on stderr. Plain `--dry-run` writes no file.
   - The digest covers the whole file and is not stored in it. The skill keeps it from the
     approved preview and passes it on, as `aitask_opencode_models.sh` does with
     `artifact_sha256`.
   - `--submit-preview <file> --preview-sha256 <digest>` posts that body to that destination and
     rebuilds nothing. It copies the file once to a private temporary file, checks the digest of
     the copy, and publishes from that copy only, so a later change to the file has no effect.
     It refuses a missing or different digest, a missing or incomplete file, and any content,
     area, `--source`, `--repo` or `--target` option beside it. All of this runs before any
     issue command.
   - The skill shows the destination in the "Create issue" question and submits only this way.
     An SSH alias that looks like a real host name is visible in that question.
   - **Cleanup.** `--discard-preview <file>` removes a saved preview, and only a file that
     `--save-preview` created (its name pattern, directly in the temporary directory, a regular
     file). The skill runs it on "Edit", before returning to Step 6, and on "Abort". Success
     removes the file. After a failed submission the file stays, and the message gives the exact
     retry command and the discard command. A failed submission can still have created the
     issue, so the message says to check the repository before retrying. There is no
     background cleanup.
   - A direct call without a preview works in one step, as today.
   - **One creation attempt unless the label is proven to be the cause.** Both create helpers
     now repeat the call without the label after any failure. If the server had accepted the
     first call and only the answer was lost, that posts a second issue.
     - GitHub: retry only when `gh` fails with `could not add label: 'contribution' not found`
       and prints no issue URL. In the `gh` source (2.107.0) this check runs before the create
       request, so nothing was posted.
     - GitLab: no automatic retry. `glab` (1.138.0) sends the label inside the create request
       and has no check before it, so no failure proves that the issue was not created. The
       `could not add label` text in the present GitLab test does not exist in `glab`.
     - Every other failure, and a success without an issue URL, stops after one attempt with the
       check-before-retry message above. The message also names `--no-label` for a new preview.
4. **Project-mode platform.** With `--target project` and no `--source`, use the detected
   platform of `origin`; if unknown, stop and ask for `--source`. Framework mode still defaults
   to GitHub. **A Bitbucket origin stops** with a message that Bitbucket's issue tracker was
   removed and that another tracker can be named with `--source` and `--repo` (wording as in
   `aitask_contribution_check.sh:416`). Full retirement stays with t2251.
5. **Never publish the `git config` identity.**
   - `resolve_contributor` uses only the platform's answer. If the lookup fails, leave out both
     `contributor` and `contributor_email` and say so on stderr. The issue still shows its author,
     and importing already accepts an issue without these fields.
   - On a GitHub host other than `github.com`, leave out the email: the `github.com` form would
     name someone else's account.
   - `Co-authored-by` credit is promised only for `ATTRIBUTION:full`, both in the closing message
     of `aitask_contribute.sh` and in the summary of `aitask-contribute/SKILL.md` (now
     unconditional). The state comes from the submitted preview, so it matches the issue. With
     several issues, the summary says it per issue.
   - **Updating an existing task keeps its credit.** Step 6b of
     `aitask-contribution-review/SKILL.md` always passes both contributor flags, and
     `aitask_update.sh` treats an empty value as "clear". Add a verb to
     `aitask_contribution_review.sh` that applies the incoming attribution and prints the result:

     | Incoming | Task already has a contributor | Task has none |
     |---|---|---|
     | name and email | replace both, as today | set both |
     | name only | keep the existing pair | set the name only |
     | none, or email only | keep the existing pair | set nothing |

     The name and email always change together, so a new name never meets an old email. The
     comment posted on the issue promises credit only when this contributor's email was stored.
6. **GitLab email.** GitLab's source (`lib/gitlab/private_commit_email.rb`) builds
   `<id>-<username>@users.noreply.<host>` and needs the numeric id to find the user.
   - Add one shared builder in `task_utils.sh`, used by `aitask_contribute.sh` and
     `aitask_pr_import.sh`. The host comes from `web_url` in the same API answer.
   - Accept only a numeric id, for GitHub too, so `null+user@…` cannot be stored. Without an id,
     `pr-import` stores no GitLab email; the attribution procedure already skips the trailer then.
   - Replace `glab api --jq`, a flag glab does not have, with `| jq -r`. Because of it the GitLab
     lookup always fails today.
7. **Several areas.** `--area a,b` in issue creation writes `areas: a,b` and
   `auto_labels: area:a,area:b,scope:x`; the readers already split on commas. The contribute
   skill passes the areas that the contribution's files belong to. `--list-changes` still takes
   one area.
8. **Messages.** `aitask_setup.sh:6498` points to the page on `https://www.aitasks.io/docs/`.
   The GitLab CI template header says that trigger mode needs `ISSUE_IID` passed through the
   trigger API (`variables[ISSUE_IID]=<n>`), and that an issue webhook does not set it.
   Reading `TRIGGER_PAYLOAD` instead is left out: GitLab does not document it for `rules:if`.
9. **Tests**: `test_contribute.sh`, `test_pr_contributor_metadata.sh`,
   `test_setup_contribution_workflow.sh`, `test_contribution_review.sh`, the release-notify
   tests (moved URL split), and the URL table. The CLI stubs reject `glab api --jq`, as the real one does. Key cases:
   - Between preview and submission, change `origin` (so that the comparison mode would change
     too), edit a contributed file, and make the account lookup fail, one at a time: the
     submitted body and destination are identical to the preview. Control: the old code
     publishes something else each time, and the `git config` address in the last case.
   - Lost response, for GitHub and GitLab: the stub records the issue, then fails. Exactly one
     create call runs, the command fails with the check-before-retry message, and the preview is
     kept. Control: the old code makes two calls and exits 0. Test 42 keeps its proven
     missing-label retry, with the message reduced to that cause. Test 46 changes to one attempt.
   - A valid preview file whose body, title, destination or attribution is changed after
     approval, one at a time: refused, and no issue command runs. The same for a missing digest,
     a missing or incomplete file, and a conflicting option.
   - Cleanup: the file is gone after success, after the "Edit" and the "Abort" command, and
     still there after a failed submission, from which the printed retry command works.
     `--discard-preview` refuses any other path and a symlink. A check on the skill text confirms
     that both the "Edit" and "Abort" branches run it.
   - A one-step submission whose lookup fails: no `git config` name or address in the body.
   - Closing message for each attribution state, and the skill's final summary for an issue
     without an email: no `Co-authored-by` promise.
   - Stubs whose default host differs from the origin's host: every create, retry, label-check
     and identity call carries the origin's host.
   - Downstream comparison: `--repo https://github.com/owner/repo` gives the same diff as the
     bare slug; a self-hosted repository and a nested GitLab group stop with no diff, in the
     preview and in `--list-changes`; plain `--list-changes` works.
   - Step 6b on a task that has a contributor and on one that has none, with full, name-only,
     email-only and missing incoming data, checking the frontmatter and the comment text.
   - Each refused remote form, and a Bitbucket origin: a clear message and **no** issue command.
   - A remote URL with a token: the token appears in no argument or output.
10. **Docs**: `development/contribution-check.md` (including its "otherwise
   `git config user.email`" row), `skills/aitask-pick/commit-attribution.md`,
   `skills/aitask-contribute.md`, `skills/aitask-contribution-review.md` (step 6b),
   `workflows/contribute-and-manage/contribution-flow.md`.
11. **Note** to t2251: project mode now refuses a Bitbucket origin; the explicit
    `--source bitbucket` path is unchanged and still theirs to retire.

## Working rules

- Shell style: `aidocs/framework/shell_conventions.md`. Skill edits:
  `aidocs/framework/skill_authoring_conventions.md`. Doc pages:
  `aidocs/framework/documentation_conventions.md` (describe current behaviour only).
- No task ids in source comments. Commit only named paths.
- Edit only the Claude skill source; Codex and OpenCode render it.
- Each regression test has a control showing that the old code fails it. Run the old code from a
  scratch copy (`git show HEAD:<path>`), never with `git stash` or `git restore`.

## Verification Steps

- `bash tests/test_contribute.sh`, `bash tests/test_pr_contributor_metadata.sh`,
  `bash tests/test_setup_contribution_workflow.sh`, `bash tests/test_contribution_review.sh`
- `bash tests/test_repo_fetch.sh`, `bash tests/test_contribution_check.sh`,
  `bash tests/test_release_notify.sh`, `bash tests/test_release_notify_branch_mode.sh`
- `shellcheck` on the edited scripts; `./.aitask-scripts/aitask_skill_verify.sh`
- `cd website && python3 check_links.py --build`
- Tests use stubs only. No test or trial may create a real issue.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2027-01-02T18:54:02Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2027-01-02T19:18:53Z status=pass attempt=1 type=human
