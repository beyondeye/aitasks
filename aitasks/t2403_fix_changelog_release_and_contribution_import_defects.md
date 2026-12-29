---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [documentation, git-integration, contribution]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2403_1, t2403_2, t2403_3, t2403_4]
assigned_to: dario-e@beyond-eye.com
anchor: 2258
followup_kind: upstream_defect
created_at: 2026-11-30 11:31
updated_at: 2026-12-29 15:44
---

## Origin

Spawned from t2258_12 during Step 8b review (Git-group docs audit). The docs now describe the current behaviour, including the limits below; this task fixes the code and skills themselves. The first item is the follow-up the t2258_12 plan promised in its Step 8 (plan review, concern 4). Skill changes go to the Claude Code tree first; suggest separate tasks to port them to `.agents/` and `.opencode/` (CLAUDE.md "Working on Skills").

## Upstream defect

- `.claude/skills/aitask-changelog/SKILL.md:328,341` — tells every user to run the aitasks-only `./create_new_release.sh` (Step 8 follow-up task).
- `.claude/skills/aitask-changelog/SKILL.md:51,141-156` — no base-tag choice (always the highest local `v*` tag across branches, not an ancestor check); stops with no tag; `cat VERSION` has no missing-file path.
- `.claude/skills/aitask-changelog/SKILL.md:318-324` — `git commit -- CHANGELOG.md CHANGELOG_HUMANIZED.md` fails when either file is untracked (first run, skipped humanized entry).
- `.claude/skills/aitask-changelog/SKILL.md:85-93` — no heading for `enhancement` or `manual_verification`.
- `.claude/skills/aitask-changelog/SKILL.md:20-44`, `.claude/skills/aitask-docs-gap/SKILL.md:35-58` — sync check covers `main` only but pulls into the checked-out branch.
- `.claude/skills/aitask-docs-gap/SKILL.md` Step 3 — release-window doc diff hardcodes `website/content/docs/ aidocs/`.
- `.claude/skills/aitask-revert/SKILL.md.j2:26-29,40-92` — only the direct-argument path unpacks a deep-archived task.
- `.aitask-scripts/aitask_archive.sh:478-481` + `aitask_issue_import.sh:892-898` — the primary issue of a merged import is offered twice at archival (`related_issues` includes it).
- `.aitask-scripts/aitask_contribution_review.sh:554-571` — `check-imported` misses secondary sources of a merged import; same-numbered URLs from another repo match; it cannot see tasks in `ait zip-old` bundles.
- `.aitask-scripts/aitask_contribute.sh:268` — GitLab contributor email `<username>@users.noreply.gitlab.com` differs from pr-import's `noreply.gitlab.com` form; `:692,701` records one area while the skill allows several; `:921` defaults to github in project mode.
- `.aitask-scripts/aitask_setup.sh:270`, `lib/task_utils.sh:3248` — URL substring detection order (gitlab → bitbucket → github) misclassifies a GitHub repo whose name contains "gitlab"/"bitbucket"; `aitask_setup.sh:5901` shows readers an aitasks-repo docs path.
- `.aitask-scripts/ci_templates/gitlab/contribution-check-job.yml:8-9` — suggests a project webhook, but the rule needs `ISSUE_IID`.
- `.claude/skills/aitask-contribution-review/SKILL.md:38,308,310` — claims Bitbucket works (coordinate with t2251).
- `.aitask-scripts/aitask_contribution_review.sh:358-367,410-439` — the `#N` scan also reads the check's own analysis comment, whose table links every listed issue (`aitask_contribution_check.sh:712`), so every scored issue with metadata becomes a LINKED candidate whatever its score.
- `.aitask-scripts/aitask_pr_import.sh:305-313` — `gitlab_resolve_contributor_email` yields `null+<user>@noreply.gitlab.com` when glab returns an empty user list; unverified: GitLab's own noreply format may be `<id>-<username>@users.noreply.gitlab.com`, not `<id>+<username>@noreply.gitlab.com`.
- `.aitask-scripts/aitask_issue_import.sh:64` (`count_diff_lines`) — counts every body line starting with a single `+`/`-` (scope bullets included) to pick the primary issue (reported by the t2258_12 evidence round; unverified impact).

## Diagnostic context

All items were found by the t2258_12 restructure agents and its independent reviews while checking each moved documentation fact against the code (archived plan: `aiplans/archived/p2258/p2258_12_audit_workflows_git.md`, sections "Final Implementation Notes" and "Post-Review Changes"). The docs (`workflows/releases.md`, `skills/aitask-changelog.md`, `skills/aitask-contribution-review.md`, `development/contribution-check.md`, `skills/aitask-pick/commit-attribution.md`, `aidocs/framework/release_process.md`) state the present limits; update them when a fix lands.

## Suggested fix

Split into children by area during planning: (1) the changelog / docs-gap skills (completion message naming the project's own release process, a base-tag choice with an ancestor check, first-release handling, `git add` before the pathspec commit, headings for every type, branch-aware sync); (2) the contribution import path (check-imported matching full URL, `related_issues` and bundles; the `#N` self-reference; primary-issue dedupe at archival; diff counting); (3) platform detection and setup messages; (4) the GitLab noreply email (verify GitLab's current format first).
