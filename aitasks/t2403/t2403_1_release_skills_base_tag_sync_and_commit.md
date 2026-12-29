---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [documentation, git-integration, claudeskills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
created_at: 2026-12-29 15:44
updated_at: 2026-12-29 16:29
---

## Context

`/aitask-changelog` and `/aitask-docs-gap` were written for this repository's own release process.
In other projects they give wrong or impossible instructions. They also pick a wrong base tag on a
maintenance branch, stop on a first release, and check only `main` for missing commits. The
changelog commit fails when a changelog file is new.

The missing headings for `enhancement` / `manual_verification` listed in the parent task are
already fixed (t2476). Only the docs page still describes the old state.

Parent: t2403, split into four independent children (any order). The approved parent plan is
`aiplans/p2403_fix_changelog_release_and_contribution_import_defects.md`; it was reviewed in five
rounds, so keep its decisions unless the code has changed. Line numbers below were read on
2026-12-28/29 and can move: search for the function name first.

## Key Files to Modify

- `.aitask-scripts/aitask_changelog.sh`: `get_latest_tag` (line 19), `gather` (101), argument
  parsing; new `--base-tags`, `--from-start`, `--sync-status`.
- `.claude/skills/aitask-changelog/SKILL.md`: Steps 0, 1, 4, 7b, 8, closing message, Notes.
- `.claude/skills/aitask-docs-gap/SKILL.md`: Steps 0, 1, 3, 4 (item 3, "Documented"), 6.
- `tests/test_changelog_gather.sh` (new) and `tests/fixtures/docs_gap_first_release/` (new).
- Docs under `website/content/docs/`, and `aidocs/framework/release_process.md`.

## Reference Files for Patterns

- `.claude/skills/aitask-reviewguide-merge/SKILL.md:147-154`: commit that adds untracked files first.
- `.aitask-scripts/lib/desync_state.py`: the existing behind/ahead helper, used by
  `check_data_desync` in the same script.
- The agents' permission allowlists already cover `aitask_changelog.sh` with any arguments.
- `tests/test_desync_state.py` and `tests/test_shell_startup_closure.py` also use this script.

## Implementation Plan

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

## Working rules

- Shell style: `aidocs/framework/shell_conventions.md`. Skill edits:
  `aidocs/framework/skill_authoring_conventions.md`. Doc pages:
  `aidocs/framework/documentation_conventions.md` (describe current behaviour only).
- No task ids in source comments. Commit only named paths.
- Edit only the Claude skill source; Codex and OpenCode render it.
- Each regression test has a control showing that the old code fails it. Run the old code from a
  scratch copy (`git show HEAD:<path>`), never with `git stash` or `git restore`.

## Verification Steps

- `bash tests/test_changelog_gather.sh`
- `bash tests/run_all_python_tests.sh` for `test_desync_state.py` and `test_shell_startup_closure.py`
- `shellcheck .aitask-scripts/aitask_changelog.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- `cd website && python3 check_links.py --build`
- The docs-gap fixture trial: three runs in a fresh agent, each reports the incomplete page as a
  gap and does not report the complete one.
