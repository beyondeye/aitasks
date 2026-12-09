---
priority: medium
effort: medium
depends: []
issue_type: refactor
status: Ready
labels: [qa, skills, skill_optiomizations]
anchor: 2464
created_at: 2026-12-09 09:14
updated_at: 2026-12-09 09:14
---

## Goal

Deep review of `aitask-qa` (3,972 words, 8 files). It is the skill whose shape
is closest to what the article calls verification ritual, and it has the
highest per-run cost of the mid-size skills.

## Findings

1. **A1 / A2, high** — `test-execution.md:101` "**Re-run all tests fresh** (not
   cached) — run the full test command again", then `:106` "**Read full output**
   and verify each result individually" and a Claim / Evidence / Verified table
   (109–113). Step 4e re-runs a suite that 4b just ran; lines 117–120 exist only
   to handle the second run disagreeing with the first. Decide whether tier `e`
   should exist as a verification gate at all, or reduce it to one rule: report
   only what executed output shows, and treat did-not-run as its own state.
2. **B1, medium** — `test-execution.md:73–93` a weighted "health score" with a
   self-assessed component ("**Edge cases (20% weight):** Agent assessment on
   0-100 scale based on test plan analysis") and N/A-redistribution rules. Step
   4d runs before Step 5, where the test plan it scores is produced. Replace
   with a plain statement (passed / failed / did not run / changed files without
   tests) or move the arithmetic into a helper.
3. **D1, medium** — `SKILL.md.j2:109` "This skill does NOT modify task status or
   claim ownership — it is read-only analysis" clashes with `:67` "If "Implement
   tests now" → implement, commit, proceed to Step 7". State the real boundary.
4. **B1 / D1, low** — `test-discovery.md:24–30`, `change-analysis.md:54–59`:
   micro-steps a model does unprompted; the tier-skip rule is stated three ways
   per step.
5. **Outside the rubric** — `test-plan-proposal.md:39` suggests `git stash` to
   revert a fix, which conflicts with this repo's shared-worktree rule (never
   stash to get a baseline).

## Justified — keep

`VERDICT:skip` handling at `test-execution.md:42–56` (a real exit-contract
gotcha); the red-green cycle for bug tasks (a completion criterion).

## Completion criteria

One completion check against stated criteria instead of 4b + 4e; the score
replaced or scripted and the 4d-before-5 ordering fixed; the read-only
statement corrected; steps 2a–3c collapsed to a goal per tier.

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
