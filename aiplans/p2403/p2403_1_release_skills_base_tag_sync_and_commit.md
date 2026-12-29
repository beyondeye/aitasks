---
Task: t2403_1_release_skills_base_tag_sync_and_commit.md
Parent Task: aitasks/t2403_fix_changelog_release_and_contribution_import_defects.md
Sibling Tasks: aitasks/t2403/t2403_2_contribution_import_matching_and_dedupe.md, aitasks/t2403/t2403_3_platform_detection_and_gitlab_contributor.md, aitasks/t2403/t2403_4_revert_child_lookup_and_deferred_unpack.md
Archived Sibling Plans: aiplans/archived/p2403/p2403_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2403_1: Base tag, sync check and commit in the release skills

The task file's "Implementation Plan" holds the required behaviour (items 1 to 9). This plan gives
the order of work and the code details.

## Steps

1. **Test first.** Write `tests/test_changelog_gather.sh` (source `tests/lib/asserts.sh`). One
   helper builds a scratch repository with a bare remote, a `v1.0.0` tag on `main`, a maintenance
   branch cut from it, and a higher `v2.0.0` on `main` only. Run the maintenance-branch case
   against `git show HEAD:.aitask-scripts/aitask_changelog.sh` as the control: it must pick
   `v2.0.0`.
2. **Tags** in `aitask_changelog.sh`:
   ```bash
   get_latest_tag()  { git tag --list 'v*' --merged HEAD --sort=-version:refname | head -1; }
   get_highest_tag() { git tag --list 'v*' --sort=-version:refname | head -1; }
   ```
   `--base-tags` prints both, `none` when empty. In an unborn repository `--merged HEAD` fails:
   report `none`, do not abort.
3. **`gather`**:
   - Resolve the base once: `--from-start`, else `--from-tag` (checked with
     `git rev-parse --verify --quiet "${ref}^{commit}"`), else `get_latest_tag`. `--from-start`
     and `--from-tag` together are an error.
   - The commit range is `<tag>..HEAD`, or `HEAD` for `--from-start` with `BASE_TAG: none`.
   - Drop the `2>/dev/null || true` that hides a failing `git log`.
   - The higher-tag warning goes to stderr, so the parsed output does not change. It is printed
     only when the base came from the default.
4. **`--sync-status`**:
   - Branch: `git symbolic-ref --quiet --short HEAD`, else `detached`.
   - Upstream: `git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}'`, else
     `no_upstream`. Remote: `git config branch.<name>.remote`; `.` is a local upstream and needs
     no fetch.
   - Fetch that remote only. On failure print `fetch_failed` and exit 0. The behind count is
     `git rev-list --count HEAD..@{upstream}`.
   - Always one line, with empty fields where a value does not exist.
5. **`aitask-changelog/SKILL.md`**, Steps 0, 1, 4, 7b, 8, closing message and Notes, as listed in
   item 5 of the task. The skill reads the verbs; it does not repeat their git commands.
6. **`aitask-docs-gap/SKILL.md`**, Steps 0, 1, 3, 4 and 6, as listed in item 6. In Step 4 the
   "touched in the release window" branch applies only when there is a base tag.
7. **docs-gap fixture** in `tests/fixtures/docs_gap_first_release/`: a small project description
   with one shipped feature whose page omits an option, and one feature whose page covers it. A
   short README says how to run the trial. Run the final committed skill text on it three times
   in a fresh agent, in a scratch copy, stopping before Step 6 creates a task. Record the three
   results in the Final Implementation Notes.
8. **Docs** (item 8), then the notes to t2353, t2390 and t2475 with `./ait note` (item 9).

## Files to change

- `.aitask-scripts/aitask_changelog.sh`
- `.claude/skills/aitask-changelog/SKILL.md`
- `.claude/skills/aitask-docs-gap/SKILL.md`
- `tests/test_changelog_gather.sh` (new)
- `tests/fixtures/docs_gap_first_release/` (new)
- `website/content/docs/workflows/releases.md`
- `website/content/docs/skills/aitask-changelog.md`
- `website/content/docs/skills/aitask-docs-gap.md`
- `website/content/docs/commands/issue-integration.md`
- `aidocs/framework/release_process.md`

## Verification

- `bash tests/test_changelog_gather.sh` passes, and its control fails on the old code.
- `test_desync_state.py` and `test_shell_startup_closure.py` pass through
  `tests/run_all_python_tests.sh`.
- `shellcheck .aitask-scripts/aitask_changelog.sh` and `./.aitask-scripts/aitask_skill_verify.sh`
  are clean.
- `python3 check_links.py --build` in `website/` finds no broken link.
- In all three docs-gap trials the incomplete page is a gap and the complete page is not.

## Completion

Evaluate the risk of this plan when the task is picked and add a `## Risk` section (the
`risk_evaluated` gate needs it). After implementation follow **Step 9 (Post-Implementation)** of
the task workflow for cleanup, archival and merge.
