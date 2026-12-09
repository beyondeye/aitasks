---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [skills, gates]
anchor: 2464
created_at: 2026-12-09 09:14
updated_at: 2026-12-09 09:14
---

## Goal

Fix stale or contradictory statements found in the smaller skills during the
skills review. Each is a wrong or self-contradicting instruction, independent
of any restructuring.

## Items

1. **`ait gate pass` exists; two skills say it does not.**
   `aitask-run-gates/SKILL.md:68–69` "Signal *creation* tooling (`ait gate pass`)
   arrives in a later child (t635_15); for now, surface the pending state and
   stop." and `aitask-resume/SKILL.md.j2:110` say the same. `ait:353` dispatches
   `pass` to `aitask_gate_pass.sh`, and `aitask-gate-template/SKILL.md:184–187`
   documents it. Point both at the real command.
2. **`aitask-run-gates/SKILL.md:44`** "within their retry budgets
   (`max_parallel_gates` from the active profile)" names the parallelism knob;
   the retry bound is `max_retries` in `gates.yaml`. `:24–26` lets the agent
   force-run a gate "even if it already passed and overrides its retry budget"
   with no limit on how often — say it is user-requested only.
3. **`aitask-resume/SKILL.md.j2:13–15` vs `:98–100`** — "it does **not** run gate
   verifiers. It is the seed of the future `aitask-run-gates` orchestrator"
   against "the per-gate verifier engine has landed … this skill is its
   conversational front".
4. **`aitask-changelog/SKILL.md:85–93`** — the type→heading mapping omits
   `enhancement` and `manual_verification`, both listed at `:57`, so those
   entries have no section.
5. **`aitask-fold/SKILL.md.j2:61`** "same pattern as Step 1c" — no Step 1c exists
   in that file or in `related-task-discovery.md`.
6. **`aitask-qa/SKILL.md.j2:109`** "read-only analysis" vs `:67` "implement,
   commit"; `test-plan-proposal.md:39` suggests `git stash`, against the
   shared-worktree rule.
7. **`aitask-explorechat/SKILL.md:3–4`** description "Not a user task command."
   with `user-invocable: true`.
8. **`aitask-contribute/SKILL.md:301`** "4 fields … unlike framework mode's 3
   fields" against the 5-field line at `:31`.
9. **`aitask-add-model/SKILL.md:274`** "Broader audit:
   aidocs/framework/model_reference_locations.md — currently stale", with a
   hard-coded line number (`claudecode_tools.md:5`).
10. **`aitask-audit-wrappers/SKILL.md:190–195`** — the output table omits
    `HELPER:`, `MISSING:` and `FORBIDDEN:`.
11. **`aitask-wrap/SKILL.md.j2` step 4e** — bare `git push`; confirm against the
    rule `aitask-web-merge` applies and fix if it is the same hazard.
12. **`aitask-gate-template/SKILL.md:59–60`** "A verifier MUST: 1. Read the task
    file" vs the scaffold script (76–104), which does not.
13. **`aitask-reviewguide-import/SKILL.md:146`** hard-codes the review-type list
    that `:131` reads from `reviewtypes.txt`.
14. **`aitask-reviewguide-classify/SKILL.md:149`** — list numbering jumps from
    item 5 to item 7.

## Completion criteria

Each item corrected against the code it describes (name the script or line
that settles it in the commit message or plan notes).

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
