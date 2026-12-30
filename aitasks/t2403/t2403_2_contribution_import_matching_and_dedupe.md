---
priority: medium
priority_changed_at: 1798644175992-3e865dea
priority_reasons: [correctness_risk]
priority_explanation: "Outside contributors are expected, so this will come up more often."
priority_verified_at: 2026-12-30 17:22
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [contribution, git-integration]
gates: [risk_evaluated]
anchor: 2258
created_at: 2026-12-29 15:44
updated_at: 2026-12-30 17:22
---

## Context

Importing a contribution issue asks "was this already imported?". Today both answers in the code
are a grep for the issue number at the end of an `issue:` line. That matches the same number in
another repository, and misses secondary sources of a merged import and tasks packed into archive
bundles. Archival also offers the primary issue twice, the related-issue scan reads the numbers in
the check's own comment, and the diff size that picks the primary contributor counts bullets.

Parent: t2403, split into four independent children (any order). The approved parent plan is
`aiplans/p2403_fix_changelog_release_and_contribution_import_defects.md`; it was reviewed in five
rounds, so keep its decisions unless the code has changed. Line numbers below were read on
2026-12-28/29 and can move: search for the function name first.

## Key Files to Modify

- `.aitask-scripts/lib/imported_issue_lookup.py` (new): the shared lookup.
- `.aitask-scripts/aitask_contribution_review.sh`: `cmd_check_imported`, `cmd_find_related`
  (Source B joins all comments into the scan text).
- `.aitask-scripts/aitask_issue_import.sh`: `count_diff_lines` (61), `check_duplicate_import` (483)
  and its callers `import_single_issue` (502), `merge_issues` (733), `interactive_import_issue`
  (1000); the `--all` and `--range` loops in the batch entry.
- `.aitask-scripts/aitask_archive.sh`: the four `*_RELATED_ISSUE` emit sites.
- `.claude/skills/aitask-contribution-review/SKILL.md`: Step 1b.
- Tests and docs named in the plan below.

## Reference Files for Patterns

- `.aitask-scripts/lib/archive_iter.py`: `iter_all_archived_markdown(..., errors=)` and
  `parse_archived_frontmatter`. **It does not read the legacy `old.tar.*`**: add
  `iter_legacy_archive(..., errors=)`. Pass `errors` so that a failed read becomes `UNVERIFIED`.
- `source_list_issues` returns `url` for GitHub and GitLab; `source_fetch_issue` returns `.url`.
- `aitask_create.sh` `get_draft_filename`: draft names have minute resolution.
- `tests/lib/gh_contribution_stub.sh`, `tests/lib/glab_contribution_stub.sh`: CLI stubs.
- The scratch projects in the tests copy library files one by one, so add the new file (and
  `archive_iter.py`, `python_resolve.sh`) there.
- `--range` has no list to read URLs from: each number is fetched before the check.

## Implementation Plan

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

## Working rules

- Shell style: `aidocs/framework/shell_conventions.md`. Skill edits:
  `aidocs/framework/skill_authoring_conventions.md`. Doc pages:
  `aidocs/framework/documentation_conventions.md` (describe current behaviour only).
- No task ids in source comments. Commit only named paths.
- Edit only the Claude skill source; Codex and OpenCode render it.
- Each regression test has a control showing that the old code fails it. Run the old code from a
  scratch copy (`git show HEAD:<path>`), never with `git stash` or `git restore`.

## Verification Steps

- `bash tests/test_contribution_review.sh`
- `bash tests/test_archive_related_issues.sh`
- `bash tests/test_issue_import_contributor.sh`
- `bash tests/test_issue_import_amend_guard.sh` and `bash tests/test_contribution_check.sh`
- `shellcheck` on the edited scripts; `./.aitask-scripts/aitask_skill_verify.sh`
- `cd website && python3 check_links.py --build`
