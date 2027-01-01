---
Task: t2403_3_platform_detection_and_gitlab_contributor.md
Parent Task: aitasks/t2403_fix_changelog_release_and_contribution_import_defects.md
Sibling Tasks: aitasks/t2403/t2403_1_release_skills_base_tag_sync_and_commit.md, aitasks/t2403/t2403_2_contribution_import_matching_and_dedupe.md, aitasks/t2403/t2403_4_revert_child_lookup_and_deferred_unpack.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2027-01-01 12:27
---

# t2403_3: Safe destination, identity and submission for contributions

## Context

`/aitask-contribute` posts an issue with a diff to a public tracker. Today it can use the wrong
host or repository, publish the contributor's private `git config` address, post something other
than the approved preview, or post twice. Platform detection matches a word anywhere in the URL,
and both GitLab private-email formats are wrong. Outside contributors are expected, and a wrong
post cannot be undone.

The task file's "Implementation Plan" (items 1 to 11) holds the required behaviour and stays in
force. This plan gives the order, the code details, and what the check against today's code added.

**Verified on 2026-12-30:** all named functions exist with the described defects. Locally
installed: `gh` 2.107.0 and `glab` 1.138.0, the versions the task measured. `glab api` has no
`--jq`; `gh … -R HOST/OWNER/REPO`, `glab … -R <full URL>`, `--hostname` on `api` and
`auth status` exist. Baseline: all nine affected shell test files pass.

## Decisions added by the check

1. **`aitask_setup.sh` has uncommitted edits, and t2381, which is in progress, claims the file.**
   My two edits (detection function, one message) are outside its hunks. I do them last. If the
   file is still dirty at commit time, I commit only my hunks, tested in a separate copy of HEAD.
2. **`--save-preview` refuses Bitbucket** with the "tracker was removed" message.
   `bitbucket_create_issue` passes no repository, so the destination could not be promised. The
   one-step `--source bitbucket` path stays as it is (t2251).
3. **`pr-import` stores no email without a numeric id, on GitHub too.** Today GitHub falls back to
   `<username>@users.noreply.github.com`. It also stores none when the account's host differs from
   the pull request's host: `gh api` asks `github.com` by default, so a GitHub Enterprise author
   would get a stranger's address.
4. **Only a downstream `--list-changes` resolves the destination.** Clone and project mode compare
   with git and must keep working on an SSH alias or a Bitbucket origin.
5. **`--repo a.b/c/d`**: three or more parts with a dot in the first one means `HOST/…`. Anything
   else without a scheme is a slug on the public host. A GitLab group with a dot in its name, or a
   host without a dot, needs the full URL. So every recovery message asks for a full URL, and the
   help says why.
6. **Registered area names are checked when an issue is created; custom paths are not.** Names in
   `--area` must exist. Files outside every listed area are announced with `--area-path` and
   recorded as `unknown`, the value a custom-only contribution has today. A mixed selection records
   both (`areas: scripts,unknown`); today it drops the custom part (reproduced). The overlap check
   stops counting a shared `unknown` as a shared area: it is not evidence, and with one real shared
   area it would reach the "likely" score.
7. **The origin is read as configured** (`git config --get-all remote.origin.url`), as
   `release_publication_origin` does, not with `git remote get-url`, which applies `insteadOf`
   rewrites and can name a mirror. This covers destination, platform and comparison mode in
   `aitask_contribute.sh`. Cost: an origin written with a rewrite shorthand (`gh:owner/repo`) is
   refused and needs `--repo`. An origin with more than one URL is refused too.
8. **The upstream fetch names its host.** `repo_fetch.sh` calls `glab api` / `gh api` without one,
   so a CLI default can supply another repository's file (reproduced).
9. **The metadata reader takes the last block that stands on its own line.** Today it takes the
   first line that contains the marker, so example metadata in a diff or in the motivation replaces
   the real block (reproduced). Only the marker choice changes; no new format or parser.

## Steps

### Pre-phase (risk mitigations)
- **`record_detection_answers`**: record what the three detection functions answer today for the
  URL table of step 2. Each changed answer must be one the task asks for; list them in the notes.

### Main steps

1. **URL split, `lib/task_utils.sh`.**
   - `ait_charset_only` (moved from `rp_charset_only`, which becomes a one-line caller).
   - `split_remote_url <url>` sets `AIT_URL_KIND` (scheme in lower case, `scp`, or `bare`),
     `AIT_URL_HOST`, `AIT_URL_PORT`, `AIT_URL_PATH`. User info is removed from the authority part
     only. `scp` follows git's rule: a colon before the first slash. Path loses a trailing `/` and
     `.git`. It never prints the URL.
   - `release_publication_origin` calls it and keeps its present limits (http, https, ssh, and
     `user@host:path` only). Release-notify tests give the same result before and after.
2. **Detection.** `detect_platform_from_url`, on the lower-case host:
   - public hosts first: the host itself, its subdomains, and `github.com-<alias>` forms;
   - then the words `gitlab`, `bitbucket`, `github` in the host;
   - then the path tolerance: first path part is exactly `gitlab`, with at least two parts after it.

   `detect_platform` calls it. `aitask_setup.sh:_detect_git_platform` has the same rule inline.
   `repo_fetch.sh` accepts only the public hosts and their subdomains. A URL without a scheme
   (`github.com/o/r/…`) keeps working. One table in `tests/test_repo_fetch.sh` runs through all
   three, with a second column for the public-only one.
   **Fetch host:** the four CLI backends in `repo_fetch.sh` (file and listing, gh and glab) pass
   `--hostname github.com` / `gitlab.com` to both `auth status` and `api`.
   **Metadata reader:** in `parse_contribute_metadata`, a line equal to
   `<!-- aitask-contribute-metadata` (trailing blanks and CR allowed) clears the fields and opens a
   block, and `-->` closes it without ending the scan, so the last block wins. The field cases stay
   as they are.
3. **Emails, `lib/task_utils.sh`.** `github_noreply_email <id> <username> <web_url>` prints
   `<id>+<user>@users.noreply.github.com` only for host `github.com`.
   `gitlab_noreply_email` prints `<id>-<user>@users.noreply.<host>`. Both print nothing without a
   numeric id. `aitask_pr_import.sh` reads `.html_url` / `.web_url` from the same answer as the id,
   and its three call sites pass the pull request URL for the host comparison.
4. **Destination, `aitask_contribute.sh`.** `resolve_destination` sets `CONTRIBUTE_PLATFORM`,
   `DEST_HOST`, `DEST_SLUG`, `DEST_URL` (`https://host/slug`) and `DEST_CLI_REPO` (`HOST/OWNER/REPO`
   for gh, `DEST_URL` for glab). Every `ARG_REPO:-DEFAULT` reader goes away.

   | Input | Platform | Destination |
   |---|---|---|
   | `--repo` with a host | `--source`, else from the host, else stop | that host |
   | `--repo` slug | `--source`, else origin (project) or github (framework) | public host |
   | project, no `--repo` | `--source`, else origin, else stop | origin |
   | framework, no `--repo` | `--source`, else github | `beyondeye/aitasks` |

   - Stop when the platform and a public host disagree, when a GitHub slug is not two parts, or
     when host or slug has other characters than the release code allows.
   - **One check, `require_clear_destination`, for the origin and for a `--repo` URL alike.** It
     refuses the unclear forms listed in item 2 of the task and a local path; for the origin also
     several URLs. So `--repo https://gitlab.example:8443/team/project` stops instead of losing its
     port. It runs before anything is built or sent.
   - Message for an alias or SSH endpoint: "pass `--source <platform>` and `--repo https://<web host>/<owner>/<repo>`, where the
     host is the one you open in the browser, not an SSH alias". For an HTTP(S) port or GitLab under
     a path: posting to such an address is not supported, because the port or path would be lost;
     name another repository, or open the issue by hand. Bitbucket origin without `--source`:
     tracker-removed message. Messages show host and path, never the raw URL.
   - `ssh://…:port` is accepted in both places: the port belongs to SSH.
   - `require_supported_upstream` runs in downstream mode before `--list-changes` and before the
     diff: public host of the platform, two-part slug. `fetch_upstream_file` uses `DEST_SLUG`.
   - `gh` / `glab` `auth status` and `api user` get `--hostname DEST_HOST`.
5. **Identity.** `resolve_contributor` sets `CONTRIBUTOR_NAME`, `CONTRIBUTOR_EMAIL` and
   `ATTRIBUTION` (`full`, `name_only`, `none`) directly. This replaces the two-line output, where a
   missing email would be read as the name. No `git config` fallback; a failed lookup is reported
   on stderr. The metadata block leaves out a line that has no value; `parse_contribute_metadata`
   and the contribution check accept that already.
6. **Create once.** GitHub retries only when the output has
   `could not add label: 'contribution' not found` and no issue URL. GitLab never retries.
   `create_issue` prints only the issue URL. On a failure, or a success without a URL, it stops
   with "the issue may exist, check `<DEST_URL>` before retrying" and names `--no-label`.
7. **Saved preview.**
   - Written with `jq` by `mktemp` as `<tmpdir>/aitask-contribute-preview.XXXXXX` (mode 600):
     `format`, `version`, `platform`, `url`, `title`, `body`, `label`, `attribution`. The body goes
     through stdin, not an argument. The body on stdout is read back from the file, so what is
     shown is what is stored.
   - `--submit-preview` allows only `--preview-sha256` and `--silent` beside it (an allowlist, so
     a future option is refused too). `--discard-preview` allows nothing beside it.
     `--save-preview` needs `--dry-run`.
   - Submission: copy once, `artifact_sha256` of the copy, compare, then one `jq -e` check for one
     document with exactly these keys and types, then parse the copy. The URL must be exactly
     `https://host/slug`. Only then the auth check and the create helper run.
   - Any failure after the digest check keeps the file and prints the retry and discard commands
     with `printf %q`. Success removes the file, under the same test as `--discard-preview`: name
     pattern, directly in the temporary directory, regular file, not a symlink, owned by the user.
   - `lib/artifact_utils.sh` is sourced inside the preview functions, so a plain run needs no new
     library. The closing message follows `ATTRIBUTION`.
8. **Several areas.** Split `--area` on commas, trim, drop repeats, refuse an empty part, check
   each name. `--list-changes` refuses more than one.

   | Selection | Arguments | `areas` | `auto_labels` |
   |---|---|---|---|
   | registered | `--area a,b` | `a,b` | `area:a,area:b,scope:x` |
   | custom only | `--area-path p/` | `unknown` | `scope:x` |
   | mixed | `--area a --area-path p/` | `a,unknown` | `area:a,scope:x` |

   Neither option given: `unknown`, as today. The custom files themselves are in `file_paths` and
   `file_dirs`. `compute_overlap_score` in `aitask_contribution_check.sh` skips `unknown`.
9. **`aitask-contribute/SKILL.md`, argument rules.** Replace the Step 0 convention and the two Notes
   lines that say "all invocations" with one table, and point every step at it:

   | Call | `--target project` | `--source` / `--repo` |
   |---|---|---|
   | `--list-areas` | project mode | never |
   | `--list-changes`, `--dry-run` (Steps 3, 4, 7) | project mode | when chosen, the same values in every call |
   | `--submit-preview`, `--discard-preview` | never | never: the saved file holds them |

   When a call refuses the origin, the skill asks for platform and full URL once and uses them in
   all later discovery and preview calls.

   **Flow.** Steps 4 and 7 pass the registered areas of the chosen files in `--area` and add
   `--area-path` when a chosen file comes from an "Other" path. A new project area is still added
   to `code_areas.yaml` only after the issue was created. Step 7
   previews with `--save-preview`, shows `DESTINATION` in the "Create issue" question, submits with
   the kept digest, and runs `--discard-preview` on both "Edit" and "Abort". On a failed submission
   it shows the message and does not retry by itself. The summary follows `ATTRIBUTION` per issue.
10. **`apply-attribution <task> --name --email --issue`** in `aitask_contribution_review.sh`: local,
    needs no platform. It follows the table in item 5 of the task and runs `aitask_update.sh` once.
    "Name only" on a task without a contributor also clears a leftover email. A name or email with
    control characters, `<`, `>`, quotes, backticks or `$` counts as missing. After a successful
    update it prints `ATTRIBUTION:<set|kept|name_only|none>|<yes|no>`; the second field is `yes`
    only for `set`. Step 6b calls it and picks the comment text from that field.
11. **Messages:** GitLab CI template header (`variables[ISSUE_IID]=<n>`, no webhook), then the two
    edits in `aitask_setup.sh`. The message links to
    `https://www.aitasks.io/docs/workflows/contribute-and-manage/contribution-flow/#manual-setup`.
12. **Tests** (item 9 of the task), plus:
    - a project origin with an `insteadOf` rewrite to an otherwise acceptable mirror: the
      destination is the configured host; the old code names the mirror;
    - the real fetch path, with `AITASK_CONTRIBUTE_UPSTREAM_DIR` unset and stubs whose default host
      serves different content: the diff is against the public host, for gh and glab;
    - reader: example block in the diff, in the motivation, with the real contributor lines left
      out, a single block in the middle of an old issue, CRLF, and `areas: a,b`;
    - `--source gitlab --repo gitlab-work/team/project` goes to the nested group on `gitlab.com`;
      `--repo https://gitlab-work/team/project` goes to host `gitlab-work`; the refusal message
      contains a full URL;
    - HTTP(S) port, as origin and as `--repo`, for http and https: refused, no issue command, and no
      destination without the port. `ssh://git@host:2222/…` is accepted in both places. GitLab under
      a path and an SSH alias given through `--repo`: refused;
    - custom-only and mixed selection, in framework and project mode with an unlisted directory:
      accepted, metadata as in the table of step 8, and `code_areas.yaml` unchanged by the script; an
      unknown name in `--area` is refused, also beside `--area-path`;
    - overlap check: two issues that share only `unknown` get no area points; a shared real area
      still counts;
    - skill commands: the test takes the command blocks of Steps 3, 4 and 7 from `SKILL.md`, fills
      in the placeholders and runs them for project mode with `--source gitlab`, through "Create
      issue", "Edit" and "Abort". Submit and discard must be accepted as written.

    **Docs** (item 10), including the `areas` and `auto_labels` rows, the area score, and the "first
    line that contains" sentence about the metadata block. The docs that say "the URL contains
    `github`" now say the host. **Note** to t2251 (item 11), adding that a saved preview refuses
    Bitbucket.

### Post-phase (risk mitigations)
- **`read_only_destination_check`**: run the real `gh` and `glab` with the exact repository and
  host arguments the script builds, on public repositories, with read-only commands only
  (`repo view`, `issue list`). No issue, comment or label is created. If a CLI is not signed in,
  say so and record the check as not done.

## Files to change

- `.aitask-scripts/aitask_contribute.sh`
- `.aitask-scripts/aitask_contribution_check.sh`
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
- `tests/test_contribution_check.sh`
- `tests/test_contribution_review.sh`
- `tests/test_issue_import_contributor.sh`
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

- `tests/test_contribute.sh`, `test_pr_contributor_metadata.sh`,
  `test_setup_contribution_workflow.sh`, `test_contribution_review.sh`, `test_repo_fetch.sh`,
  `test_contribution_check.sh`, `test_release_notify.sh`, `test_release_notify_branch_mode.sh`,
  `test_issue_import_contributor.sh`, `test_gitlab_contribution_job.py`: independent files, run at
  the same time.
- Every key case in item 9 has a control: the same case against `git show HEAD:<path>` in a
  scratch copy shows the old defect.
- The `gh` and `glab` stubs fail on an unknown command, on `glab api --jq`, and log every call. No
  test or trial creates a real issue.
- By hand, in a scratch project: `--dry-run --save-preview` shows destination, digest and
  attribution; changing `origin` afterwards does not change the saved file; `--discard-preview`
  removes it.
- `shellcheck` on the edited scripts, `./.aitask-scripts/aitask_skill_verify.sh`, and
  `cd website && python3 check_links.py --build`.

## Risk

### Code-health risk: medium
- `detect_platform*` serves six other scripts; a URL that today resolves through a word in its path will change its answer · severity: medium · → mitigation: inline pre-phase record_detection_answers
- The create, identity and destination code of `aitask_contribute.sh` is largely rewritten in one step · severity: medium · → mitigation: none beyond the old-code controls under Verification

### Goal-achievement risk: low
- Tests use stubs only, so a destination form that the real `gh` or `glab` reads differently would not show · severity: low · → mitigation: inline post-phase read_only_destination_check

### Planned mitigations
- timing: pre-phase | name: record_detection_answers | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: other scripts rely on detect_platform* | desc: Record today's answers of the three detection functions for the URL table before changing them
- timing: post-phase | name: read_only_destination_check | type: test | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: tests use stubs only | desc: Check the built gh and glab repository arguments with read-only calls on public repositories

## Completion

After implementation follow **Step 9 (Post-Implementation)** of the task workflow for cleanup,
archival and merge.
