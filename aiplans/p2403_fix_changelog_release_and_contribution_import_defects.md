---
Task: t2403_fix_changelog_release_and_contribution_import_defects.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2403: Fix changelog, release and contribution-import defects (split into 4 children)

## Context

The Git-group docs audit (t2258_12) found about 16 defects in the release skills, the
contribution import path, and platform detection. The website documents them as present
limits. This task fixes the code and skills, and then the docs. The parent changes no code
itself.

**Change from the agreed split:** the user chose three children. Review of the first plan showed
that the revert fix needs its own archive-write and child-lookup work, which shares nothing with
the changelog work. It is now a fourth child.

All items were checked against `main`. "Review" marks a defect raised in plan review. All
20 concerns from the five review rounds were verified as valid.

| Item | Result | Goes to |
|---|---|---|
| Changelog tells everyone to run `create_new_release.sh` | present | child 1 |
| No base-tag choice, stops with no tag, `cat VERSION` fails | present; fails here too (no root `VERSION`) | child 1 |
| Commit fails on an untracked changelog file | present | child 1 |
| No heading for `enhancement` / `manual_verification` | **already fixed by t2476**; only the docs page is stale | child 1 (docs) |
| Sync check looks at `main` only | present in both skills | child 1 |
| docs-gap hardcodes doc paths | present | child 1 |
| First-release window makes every page look updated | in the first plan (review) | child 1 |
| Primary issue offered twice at archival | present, at 4 emit sites | child 2 |
| `check-imported` misses secondary sources and bundles, matches other repos | present | child 2 |
| The importer has its own number-only duplicate check | present, on 3 paths (review) | child 2 |
| `#N` scan reads the check's own comment | present | child 2 |
| `count_diff_lines` counts bullets | present; also counts long diffs twice | child 2 |
| Platform detection by URL substring | present, in 3 shell copies | child 3 |
| GitLab private email format | both existing forms are wrong | child 3 |
| `git config` email published in a public issue | present (review) | child 3 |
| Any failed create is retried without the label, which can post a duplicate | present (review) | child 3 |
| One area recorded, project mode defaults to GitHub | present | child 3 |
| Issue calls drop the origin's host | present (review) | child 3 |
| Project mode can select the removed Bitbucket tracker | would follow from the fix (review) | child 3 |
| Submission rebuilds the diff, identity and destination after the preview was approved | present (review) | child 3 |
| Updating an existing task can erase its contributor | present (review) | child 3 |
| `--list-changes` fails in a downstream project (`Unknown platform:`) | present, measured (new) | child 3 |
| Setup shows a repo-only docs path; CI template suggests a webhook | present | child 3 |
| revert unpacks only on the direct-argument path | present | child 4 |
| revert rejects child ids | present (review) | child 4 |
| revert unpacks before the user confirms | present (review) | child 4 |
| Reopening a child of an archived parent breaks its later archival | present (review) | child 4 |
| A partial revert of a parent can delete the children it keeps | present (review) | child 4 |
| An unreadable bundle looks like "no such task or plan" in the revert lookup | present (review); shared lookup is t2594's | child 4 |
| Skill claims Bitbucket works | **dropped**: in t2251's inventory | t2251 |
| "Port to `.agents/` and `.opencode/`" | **dropped**: those stubs read the Claude source | none |

## Child 1: `release_skills_base_tag_sync_and_commit` (bug, medium, effort medium)

The branching goes into tested verbs of `.aitask-scripts/aitask_changelog.sh`; the skills
only read their output.

1. **Base tag.** `get_latest_tag` uses `git tag --list 'v*' --merged HEAD --sort=-version:refname`,
   so the default is the highest tag that is an ancestor of `HEAD`. New verb `--base-tags`
   prints `MERGED_TAG:<tag|none>` and `HIGHEST_TAG:<tag|none>`. Plain `--gather` warns on
   stderr when a higher tag exists that is not an ancestor.
2. **First release.** New option `--from-start` gathers the whole history and prints
   `BASE_TAG: none`. With no tag and no option, `--gather` still stops, and its message names
   `--from-start` and `--from-tag`.
3. **Bad `--from-tag`.** Check it with `git rev-parse --verify --quiet "<ref>^{commit}"` and
   die. Today a typo prints "No commits found".
4. **Sync.** New verb `--sync-status` fetches the remote of the checked-out branch's upstream
   and prints one line, `SYNC:<state>|<branch>|<upstream>|<behind>`, with state `current`,
   `behind`, `no_upstream`, `detached` or `fetch_failed`.
5. **`aitask-changelog/SKILL.md`**
   - Step 0 uses `--sync-status` and offers `git pull --rebase` for the current branch. On
     failure, show git's own message (a dirty tree is not a conflict).
   - Step 1 asks for the base only when the two tags differ or there is none.
   - Step 4 takes the current version from the base tag, then from a root `VERSION` file, else
     asks. It never reads `.aitask-scripts/VERSION`, which is the framework's version in a
     user project.
   - Step 8 commits only the files this run wrote, adding untracked ones first, with the
     `ls-files --error-unmatch` pattern from `aitask-reviewguide-merge/SKILL.md:147-154`.
   - The closing message names the project's own release script or procedure when it has one,
     otherwise "tag and publish with your project's process". Reword the two other
     aitasks-only mentions (Step 7b, Notes).
6. **`aitask-docs-gap/SKILL.md`**
   - The same sync and base-tag steps. Step 3 takes the doc paths from the resolved doc-update
     guide. With base `none`, name the task `docs_gaps_first_release`.
   - **With base `none` there is no page diff at all.** "The page was touched in the release
     window" proves nothing when the window is the whole history. A feature counts as documented
     only after reading its mapped page and finding the shipped behaviour there.
7. **Tests**: new `tests/test_changelog_gather.sh` in scratch repos: maintenance branch with a
   higher unmerged tag, no tag, `--from-start`, bad ref, each `SYNC:` state, an upstream that is
   not `origin/main`. Run the maintenance-branch case against the old code as a control.
   For docs-gap, a fixture project without tags has one existing page that omits a shipped
   option and one page that covers its feature. Run the final skill text on it in a fresh agent,
   three times: the first page must be reported as a gap and the second must not.
8. **Docs**: `workflows/releases.md`, `skills/aitask-changelog.md`, `skills/aitask-docs-gap.md`,
   `commands/issue-integration.md` (`ait changelog`), `aidocs/framework/release_process.md`.
9. **Notes**: tell t2353 and t2390 (same `gather()`) and t2475 (its duplicated sync preamble)
   what changed.

## Child 2: `contribution_import_matching_and_dedupe` (bug, medium, effort medium)

1. **One shared lookup**, a small Python helper over `lib/archive_iter.py`, for
   `check-imported <number|url>` and for the importer.
   - Match on host, repository and number. Normalize case, trailing `/`, `#fragment`, and
     GitLab's `/-/issues/`, `/issues/` and `/-/work_items/` forms.
   - Read `issue:` **and** `related_issues:` from frontmatter only, in active tasks, **drafts**
     (`aitasks/new/draft_*.md`), loose archived tasks and bundles. Drafts matter because a batch
     import without `--commit` creates one. Reading all 2202 bundled records takes about 0.1 s.
   - Output: `IMPORTED:<path>`, `NOT_IMPORTED`, or `UNVERIFIED:<reason>` when a source could not
     be read and no match was found. A failed read is never reported as `NOT_IMPORTED`.
   - `check-imported` with a bare number still matches any repository, and the output says so.
     The skill passes the `url` from Step 1's `ISSUE_JSON`, and asks on `UNVERIFIED`.
2. **The importer uses it too.** `check_duplicate_import` (`aitask_issue_import.sh:483`) is a
   number-only grep that runs before the fetch. Replace it on all three paths: fetch first, then
   check with the fetched issue's `url`. `--all` already has each `url` in its list, so skipped
   duplicates need no extra fetch.

   | Path | `IMPORTED` | `UNVERIFIED` |
   |---|---|---|
   | single, `--all` | warn and import, as today | warn "could not check for duplicates" and import |
   | the same with `--skip-duplicates` | skip, as today | **stop with an error**: it can neither skip nor promise "no duplicate" |
   | merged import | warn, as today | warn |
   | interactive | "Skip / Import anyway", as today | the same choice, with the reason |

3. **`find-related`**: leave comments that contain `<!-- overlap-results` out of the `#N` scan.
   References from the body and from people's comments still count.
4. **Archival**: `aitask_archive.sh` skips a related issue equal to the task's own `issue:` at
   all four sites (parent, child, cached parent, folded; near lines 598, 935, 1119, 1189),
   through one local helper. `related_issues` keeps listing every source, because the lookup and
   the docs rely on it, and existing tasks benefit without migration.
5. **`count_diff_lines`** (`aitask_issue_import.sh:61`): count `+` and `-` lines only inside
   ` ```diff ` blocks, after the first `@@`. For each `#### ` file section take the largest
   block, so a long diff's preview and hidden full copy count once. No diff block means 0, and
   a tie keeps the first issue listed.
6. **Tests**: extend `test_contribution_review.sh`, `test_archive_related_issues.sh`,
   `test_issue_import_contributor.sh`, each case with a pre-fix control.
   - Lookup: secondary source, bundled task, same number in another repository, unreadable bundle.
   - **The importer itself**, on the single, `--skip-duplicates`, merged and interactive paths:
     a same-number issue from another repository is imported; an issue that is a bundled task's
     secondary source is found; an unreadable bundle gives the table's `UNVERIFIED` result.
   - Drafts: import an issue without `--commit`, add a marker line to the draft, then import it
     again with `--skip-duplicates`. The marker is still there and no second draft exists.
     Counting drafts is not enough: names have minute resolution, so a second import can
     overwrite the first. The same test covers a secondary source of a merged draft.
   - A low-score issue listed only in the analysis comment; a body whose bullets outnumber its
     diff lines. The existing Test 5 fixture has a diff with no `@@`, so check that case.
7. **Docs**: `skills/aitask-contribution-review.md` (steps 3 and 10),
   `development/contribution-check.md` ("Scoring"), `commands/issue-integration.md`
   (`--skip-duplicates`).

The pull-request importer has the same number-only check (`aitask_pr_import.sh:695`). It reads a
different field and is a separate defect, so it becomes a follow-up task.

## Child 3: `platform_detection_and_gitlab_contributor` (bug, medium, effort medium)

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

## Child 4: `revert_child_lookup_and_deferred_unpack` (bug, medium, effort medium)

The skill unpacks a whole family from its bundle before the user has confirmed anything. The
restored files are needed only when the revert task updates or deletes the original task, which
can be much later. So the skill only reads, and the revert task unpacks.

1. **Lookup.** Step 1 (direct argument) and Path C use
   `aitask_revert_analyze.sh --find-task <id>`, which already accepts `42` and `42_3` in every
   storage location. `aitask_query_files.sh resolve` rejects `42_3`. The original id, child or
   parent, is kept for the whole analysis.
2. **Checked lookup.** An unreadable bundle is now skipped, so `--find-task` can answer
   `not_found` or return an older copy from a lower bundle. In this script, list bundles with
   the existing `_archive_list_checked` (`lib/archive_utils.sh`) and add a location type
   `unreadable`: it is returned when a bundle fails to list before a match was found.
   `not_found` then means that every candidate was read. The preview and the child list below
   use the same lookup; an unreadable bundle is reported, never shown as "no children". The
   shared lookup used by other scripts stays with t2594.
3. **Read-only preview.** New verb `--show-task <id>` prints the task file from wherever
   `--find-task` found it, without writing. Step 2 uses it. `resolve_task_file` is not used here:
   for a bundled parent it can return a child (measured with t176; owned by t2593).
4. **Bundled children in the analysis.** `get_child_ids` lists loose files only, so a bundled
   parent reports `NO_CHILDREN` and loses its children's commits (measured with t176). Make it
   list bundled children too, with their names. Paths A and B already have this defect today.
5. **Remove the unpack from the skill.** Browsing, cancelling, reselecting and creating the
   revert task leave the archive untouched.
6. **Disposition check.** A read-only verb in `aitask_revert_analyze.sh`,
   `--check-disposition <delete|keep|ready> <id> [--partial [<affected child id>…]]`, finds each required
   record with the `--find-task` code and prints `RECORD:<id>|<task|plan>|<location>|<path>`
   lines and one result: `OK`, `NEEDS_UNPACK:<parent>` or `REFUSED:<reason>`.

   | Disposition | Required records |
   |---|---|
   | Delete | the task and its plan; for a parent, also every child's task and plan |
   | Keep archived | the task |
   | Move back to Ready | the task and its plan; for a child, also its **active** parent |

   - A partial revert of a parent also needs the task of each affected child, whatever the
     disposition, because each one gets revert notes.
   - Task and plan are checked separately: either can be loose while the other is bundled.
   - A missing task and any `unreadable` record are refused. A missing plan is accepted only as
     `not_found`, that is, after every candidate was read.
   - **A partial revert of a parent cannot use "Delete".** The present text removes the whole
     archived family, including the children that were kept, and then has nothing to add revert
     notes to. The skill does not offer it, the check refuses it, and the partial templates drop
     the text. A complete revert may still delete the family, but not while a child is active.
   - **Reopening a child** needs an active parent without uncommitted changes, and
     `aitask_update.sh --batch <parent> --add-child t<id> --validate-only` must accept it. If the
     parent is archived, the result is `REFUSED` and the user is offered "Keep archived".
     Without this, archiving the reopened child fails later: its parent no longer exists as an
     active task, or no longer lists it.
   - The skill runs the check before Step 3a's question, so it does not offer "Move back to
     Ready" when that would be refused.
7. **Order inside the revert task.** One shared "Post-Revert" block, used by all templates:
   1. Run the check. On `REFUSED`, change nothing and ask the user.
   2. On `NEEDS_UNPACK`, run `aitask_zip_old.sh unpack --commit <parent>`, then the check again.
   3. If a record is still bundled or unreachable, stop. Name it and its location, and say what
      to do (for example, a family split over two bundles needs a second unpack).
   4. Edit, move or delete the files at the paths from the last check.
   5. For a reopened child, run the same `--add-child`, which keeps its siblings in the list, and
      include the parent file in the disposition commit.

   The task records ids, not bundle paths, because `zip-old` may move files in between.
   **Not in scope:** reopening an archived parent automatically, general archive repair, a new
   archive command, or rollback.
8. **`unpack --commit`** (`aitask_zip_old.sh`):
   - Accepts a child id and restores its parent's family.
   - Refuses before any write when the affected bundles or records have uncommitted changes.
   - Commits every restored task and plan and every rewritten or deleted bundle together, by
     name, in one commit. On a conflict or failed commit it exits non-zero and lists the changed
     paths. Plain `unpack` is unchanged.
   - The skill text explains `UNPACK_CONFLICT:` and stops there. This is all of **t2595**, so
     fold t2595 into this child.
9. **Child ids in the disposition text.** "Move back to Ready" moves a child task to
   `aitasks/t<parent>/`, not `aitasks/`.
10. **Tests** (`test_revert_analyze.sh`, `test_zip_old.sh`, `test_skill_render_aitask_revert.sh`):
   - A child id from lookup through commits, areas and preview, for active, loose archived and
     bundled tasks. Direct and manual entry share these commands; the render test checks that
     both name them and that no `unpack` appears before Step 4.
   - A bundled parent reports its children and their commits.
   - After every read-only verb, the archive is byte-identical and `git status` is clean. This
     covers cancel and reselect, which run nothing else.
   - Disposition check, then unpack, then check again:
     - a child of an archived parent: `ready` is refused before any write, `keep` works;
     - a child of an active parent with siblings: after reopening, the parent lists the child and
       all its siblings, and the child can be archived again;
     - a loose task with a bundled plan, and a loose parent with a bundled affected child: both
       give `NEEDS_UNPACK`, and `OK` after it;
     - a record that stays bundled stops the flow with its name;
     - an unreadable bundle is refused, also when a lower bundle holds an older copy; a plan
       that really does not exist gives `OK`;
     - a parent with one reverted and one kept child: `delete --partial` is refused, `keep` adds
       notes to the reverted child only, and the kept child's task and plan are unchanged.
   - `unpack --commit`: a clean tree afterwards, a later `zip-old` runs, a dirty bundle and a
     conflict are refused, and another session's staged file stays out of the commit.
   - Regenerate the `tests/golden/skills/aitask-revert` goldens.
11. **Docs**: `skills/aitask-revert.md`, and the `zip-old` command page for `--commit`.
12. **Note** to t2474 (deep review of the same skill), t1553 (same analysis script) and t2594
    (`--find-task` no longer uses the shared lookup's unchecked listing).

## Steps after approval

1. Create the four children with the Batch Task Creation Procedure, without sibling
   dependencies. They can run in any order. Children 2 and 3 share
   `development/contribution-check.md`, `skills/aitask-contribution-review.md` and its `SKILL.md`,
   `aitask_contribution_review.sh` and `test_contribution_review.sh`; children 1 and 2 share `commands/issue-integration.md`
   (different sections).
2. Fold t2595 into child 4. Create three follow-up tasks:
   - the pull-request importer's number-only duplicate check;
   - the downstream comparison, which treats a failed download (for example, no network) as a
     new file;
   - `aitask_create.sh`, where two drafts with the same name in the same minute overwrite each
     other.
3. Write a full plan for each child under `aiplans/p2403/`, each with its own
   `## Files to change`, and commit them.
4. Set t2403 back to `Ready`, release its lock, and offer the manual-verification sibling and
   the "start first child / stop here" choice.
5. Cleanup, archival and merge follow Step 9 (Post-Implementation) in each child. The parent is
   archived with its last child.

Overlap with other active work was checked: t2264 (GitHub label paging), t2353 / t2390 (Go export
records), t2475 (skill boilerplate), t2251 (Bitbucket), t2593 (resolver pattern) and t2474
(revert skill review) stay separate.

## Verification

- Parent: `ait ls -v --children 2403 99` lists four children, each with a plan.
- Each child: its named tests, then `shellcheck` on the scripts it edits, and
  `python3 check_links.py --build` in `website/` for the docs.
- Children that edit skills (1 to 4) also run `./.aitask-scripts/aitask_skill_verify.sh`.

## Risk

The parent only creates tasks and plans. Each child evaluates its own risk when it is picked.

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.
