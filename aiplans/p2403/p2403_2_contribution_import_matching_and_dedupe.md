---
Task: t2403_2_contribution_import_matching_and_dedupe.md
Parent Task: aitasks/t2403_fix_changelog_release_and_contribution_import_defects.md
Sibling Tasks: aitasks/t2403/t2403_1_release_skills_base_tag_sync_and_commit.md, aitasks/t2403/t2403_3_platform_detection_and_gitlab_contributor.md, aitasks/t2403/t2403_4_revert_child_lookup_and_deferred_unpack.md
Archived Sibling Plans: aiplans/archived/p2403/p2403_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2403_2: One duplicate lookup for contribution imports

The task file's "Implementation Plan" holds the required behaviour (items 1 to 7). This plan gives
the order of work and the code details.

## Steps

1. **`lib/imported_issue_lookup.py`**: `lookup <task_dir> <archived_dir> <number|url>`.
   - `issue_key(url)` returns `(host, repo path, number)` in lower case, or `None` for a URL it
     does not know. Strip query, fragment and trailing `/`; accept `/-/issues/N`, `/issues/N`
     and `/-/work_items/N`. Drop user info and a default port; keep any other port.
   - Sources, in this order, first match wins: active `t*.md` and `t*/t*.md`, drafts
     `new/draft_*.md`, then `iter_all_archived_markdown(errors=…)`, then
     `iter_legacy_archive(errors=…)`. The general archive reader leaves the legacy bundles out.
   - Read frontmatter only: `issue` and every entry of `related_issues`.
   - Print one line. A match wins over read errors. No match with any read error, or with
     malformed frontmatter that could hide a match, is `UNVERIFIED:<reason>`. For a bare number
     add a second line saying that the repository was not compared.
   - Exit status is 0 for all three answers. The shell side treats a crash, empty output or a
     missing Python as `UNVERIFIED`.
2. **`cmd_check_imported`** calls it. `aitask-contribution-review/SKILL.md` Step 1b passes the
   issue `url`, and asks "Proceed / Abort" on `UNVERIFIED`, showing the reason.
3. **Importer.** Replace `check_duplicate_import` with one function that takes a URL and sets a
   state and a path, and move the check after the fetch in `import_single_issue`,
   `merge_issues` and `interactive_import_issue`, following the task's table.
   - `--all` reads number and URL from the list and checks before fetching the issue.
   - `--range` has no list, so it fetches first.
   - The success count in the `--all` and `--range` loops counts skipped issues as imported
     today. Leave that alone.
4. **`find-related`**: build `comments_text` with a jq filter that drops comments whose body
   contains `<!-- overlap-results`. Source A still reads the full comments.
5. **`aitask_archive.sh`**: one helper `emit_related_issues <prefix> <id> <issue> <list>` that
   leaves out entries equal to the task's own `issue:`. Compare with the same trimming at all
   four sites. At the cached-parent site use the cached issue value, because the file has already
   been rewritten there.
6. **`count_diff_lines`**: one awk pass with states "outside", "in diff block before `@@`" and
   "in hunk". A `#### ` line outside a block starts a new section; add the largest block per
   section. Decide the "no `@@`" case with the existing Test 5 fixture: count the lines of a
   diff block without a hunk header, and still ignore `+++` / `---`.
7. **Tests** (item 6). The scratch projects copy library files one at a time: add the new helper
   and what it needs. Then the docs (item 7).

## Files to change

- `.aitask-scripts/lib/imported_issue_lookup.py` (new)
- `.aitask-scripts/aitask_contribution_review.sh`
- `.aitask-scripts/aitask_issue_import.sh`
- `.aitask-scripts/aitask_archive.sh`
- `.claude/skills/aitask-contribution-review/SKILL.md`
- `tests/test_contribution_review.sh`
- `tests/test_archive_related_issues.sh`
- `tests/test_issue_import_contributor.sh`
- `tests/test_imported_issue_lookup.py` (new)
- `website/content/docs/skills/aitask-contribution-review.md`
- `website/content/docs/development/contribution-check.md`
- `website/content/docs/commands/issue-integration.md`

## Verification

- `test_contribution_review.sh`, `test_archive_related_issues.sh`,
  `test_issue_import_contributor.sh` and `test_imported_issue_lookup.py` pass; each new case
  fails on the old code.
- `test_issue_import_amend_guard.sh` and `test_contribution_check.sh` still pass.
- `check-imported` with a real imported issue URL finds it in this repository, and the lookup
  over all bundles takes well under a second.
- `shellcheck`, `./.aitask-scripts/aitask_skill_verify.sh` and `check_links.py --build` are clean.

## Completion

Evaluate the risk of this plan when the task is picked and add a `## Risk` section (the
`risk_evaluated` gate needs it). After implementation follow **Step 9 (Post-Implementation)** of
the task workflow for cleanup, archival and merge.
