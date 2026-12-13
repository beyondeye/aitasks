---
priority: low
effort: medium
depends: []
issue_type: refactor
status: Ready
labels: [skills, aitask_wrap, aitask-create, aitask_reviewguide]
anchor: 2464
created_at: 2026-12-09 09:14
updated_at: 2026-12-09 09:14
---

## Goal

Deep review of five interactive skills where a light sweep found more
scripting than the job needs: `aitask-revert`, `aitask-wrap`, `aitask-create`,
`aitask-reviewguide-merge`, `aitask-reviewguide-classify`.

## aitask-revert (4,298 words)

- **D1, high** — `SKILL.md.j2:391` and `:462`: the three-way disposition block is
  duplicated verbatim across templates (391–420 ≡ 462–493); area selection at
  236–250 ≡ 290–304; the confirm prompt three times (222, 276, 320); the Revert
  Notes block about seven times. Roughly half the file is repetition.
- **C3 / B1, medium, propagates into created tasks** — `:365` (also 448, 528)
  "the implementing agent MUST:" bakes a capitalised block into every revert
  task and requires a per-file written justification ("Motivation for each
  revert action") before any change. The approval is legitimate (reverts are
  destructive); the fixed written-deliberation format is not.
- **B1** — 334–600: four fixed fill-in templates (~270 lines) where a
  required-content list would do. Decide whether description assembly belongs
  in `aitask_revert_analyze.sh`.

## aitask-wrap (2,175 words)

- **A2** — `SKILL.md.j2:195` "Ready to commit and wrap these changes?" directly
  follows `:146` "Does this analysis look correct?" with no new information in
  between. One confirmation.
- **C1** — `:337` "If the diff exceeds ~2000 lines, truncate for analysis but
  still include all files in the commit" produces a task and plan documenting
  changes that were not read.
- **B1 / D1** — nested field menus (153–176); "Edge Cases" (333–343) restates
  Steps 0 and 1; fixed effort thresholds (`:81`).
- **Check** — step 4e uses a bare `git push`, which `aitask-web-merge` calls
  unsafe.

## aitask-create (1,736 words)

- **B1, high** — `SKILL.md:111–164` "Collect the task definition iteratively,
  asking after each chunk…": a chunked prompt loop plus a manual file picker
  where one ask for what is missing would do.
- **D1 / B2** — 101–107 re-implements name sanitization the script already does
  (`:270` says the name "will be sanitized"); child numbering computed by hand;
  268–291 is 24 lines of flag reference duplicating `--help` and
  `task-creation-batch.md`. Step 7 (194–196) is a no-op step.
- Decide whether the interactive path should simply call the batch script.
- Keep: draft-then-finalize order and the finalization-failure handling.

## aitask-reviewguide-merge (2,079 words) and -classify (1,532 words)

- Only merge's Step 6 is order-bearing (write target → delete source → repoint
  `similar_to` → scoped commit); Steps 1–5 and 8–13 are UI and loop scripting.
  `:92–94` puts a canned threshold table with fixed strings on top of a
  comparison `:287` calls semantic. Notes 290–295 restate Step 6.
- classify: only apply → vocabulary → commit matters; the commit block appears
  twice (132–151, 210–225) and the list jumps from item 5 to 7 (`:149`).

## Completion criteria

Per skill: goal + the real invariants + a completion criterion; duplicated
blocks stated once; the revert task template asks for approval with its reason
and no fixed deliberation format; wrap reads the whole diff or asks.

## Source and method

Found by a review of all framework skills against "Unhobbling agent harnesses"
(claude.dev blog, 2026-12-08, https://claude.dev/blog/unhobbling-agent-harnesses/)
and the pages it links (prompting guides for the Claude 5 family, "The new
rules of context engineering", "How the Claude Code team thinks about
verification", "When to fold subagents into your main agent loop").

Finding codes used below: **A1** verification ritual · **A2** redundant review
step / unbounded retry · **A3** reasoning scaffold · **B1** prescribed HOW where
goal + reason + completion criterion would do · **B2** logic or tool contract
carried in the prompt that belongs in the tool · **B3** mis-calibrated
sub-agents · **C1** arbitrary cap · **C2** no time/budget signal or backstop ·
**C3** emphasis instead of a reason · **D1** duplicated or clashing instruction ·
**D3** rare-branch content loaded on every run · **D4** unattended stop /
approval / problem-report handling.

Line numbers are as of commit `fcb2a52b384d`; re-locate by the quoted text.

## Constraints

- The article's own caveat applies: the guidance may not fit every harness, so
  measure before and after rather than cutting on opinion (t2186 is the generic
  prompt eval harness). Keep what enforces a real boundary: required user
  approvals, locks, path-scoped commits, order-sensitive git and state steps.
- Many of these texts are pinned by tests and goldens. Run
  `./.aitask-scripts/aitask_skill_verify.sh` and regenerate the affected
  goldens in the same commit (see "Regenerate goldens after any .md.j2 or
  closure edit" in `aidocs/framework/skill_authoring_conventions.md`).
- Change the Claude Code tree first; propose separate tasks for the
  `.agents/` and `.opencode/` ports.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2494** id=2026-12-13T19:55:15Z.3887c0f978cd94fb73bf940e from=t2494 from_verified=yes at=2026-12-13T19:55:15Z base=63a0a80c2e20b8e3f0ca6a4b63f8b501a62b6211 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2494 (commit 63a0a80c2). Your "Check" item for aitask-wrap step 4e ("uses a bare `git push`, which `aitask-web-merge` calls unsafe") rests on a premise that changed at this commit:
> | 
> | - `./ait git push` now publishes only `refs/heads/aitask-data`, to git's own push destination. A `remote.<r>.push` refspec or `push.default` set for the code no longer publishes `main` from the data worktree. A misconfigured data branch, or a git push policy that would refuse the push, is refused before anything is sent (`push_target_invalid`).
> | - The reason text was rewritten in `.claude/skills/aitask-wrap/SKILL.md.j2` step 4e and `.claude/skills/aitask-web-merge/SKILL.md` step 6b. Both still route through `aitask_web_merge.sh publish-data` (wrap with `--data-only`). The remaining stated reason is that `./ait git push` skips those checks and, in legacy mode (task data on `main`), is a plain push of `main`.
> | 
> | Worth re-checking the finding against the current 4e text before acting on it. It may now be moot, or need rewording. This is context only, not a request.
