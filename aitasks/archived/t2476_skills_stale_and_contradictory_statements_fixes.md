---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [skills, gates]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2464
implemented_with: claudecode/opus5_5
created_at: 2026-12-09 09:14
updated_at: 2026-12-11 12:36
completed_at: 2026-12-11 12:36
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
15. **`aitask-qa/SKILL.md.j2:110`** "(formerly Step 8b in task-workflow, now
    deprecated)" — Step 8b is now "Upstream Defect Follow-up"
    (`task-workflow/SKILL.md:900`), so the pointer misleads. Drop the line.
16. **`task-workflow/code-agent-commit-attribution.md:23`** pins a model name
    in its example of a default trailer ("Claude Opus 4.6"). State the rule
    without a model name: the resolver trailer replaces the agent's own
    default `Co-Authored-By:` trailer and no other coauthor trailer is added.
17. **`task-workflow/plan-approved-stop.md:18–20`** explains the file by its
    history ("it previously lived inline in `planning.md` … t1380 Defect 1").
    Keep the reason (no caller may reproduce only the numbered steps and drop
    the gate recording above them), drop the history.
18. **Stray rendered skill folders** —
    `.claude/skills/aitask-pick-_skillrun_416236_1779701547729-` and
    `.claude/skills/task-workflow-_skillrun_416236_1779701547729-` are left
    over from a skill run and are listed to the model as skills. Find what
    leaves them behind and remove them. Related, to investigate only: every
    profile-aware skill is listed once per rendered variant (`-default-`,
    `-fast-`, `-remote-`) with the same description, and descriptions load in
    every session; check whether the variants can be kept out of the model's
    skill list without breaking the stub dispatch.

Items 15–18 come from a `/doctor prompt-audit` run on 2026-12-09, which also
confirmed item 1 against `ait:353`.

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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2464** id=2026-12-09T07:23:34Z.f7d7f547db3bc8a9a591ea0b from=t2464 at=2026-12-09T07:23:34Z base=fcb2a52b384de9271c10f08a2e371924165a512c base_branch=main dirty=yes host=omg16
>
> | Advisory, from a /doctor prompt-audit run on 2026-12-09 (line numbers as of the working tree that day). Three stale statements the earlier review did not list:
> | - task-workflow/code-agent-commit-attribution.md:23 pins a model name in its example of a default trailer ("Claude Opus 4.6"); the example works without the model name.
> | - aitask-qa/SKILL.md.j2:110 says it replaces a procedure "formerly Step 8b in task-workflow, now deprecated"; Step 8b in task-workflow/SKILL.md:900 is now "Upstream Defect Follow-up", so the pointer misleads.
> | - task-workflow/plan-approved-stop.md:18-20 explains the file by its history ("it previously lived inline in planning.md ... t1380 Defect 1"); the rule stands without it.
> | The audit also confirmed, against the code, two items this task may already hold: aitask-run-gates/SKILL.md:68-69 (`ait gate pass` "arrives in a later child" while `ait` line 353 dispatches it) and task-workflow/auto-verification.md:65-66 (tmux_bootstrap.sh:158 and monitor_app.py:84 no longer point at session creation or a key mapping).

> **👁 note:read** id=2026-12-11T06:26:33Z.c6a960e65676f19f853b39ba by=t2476 at=2026-12-11T06:26:33Z mode=explicit ids=2026-12-09T07:23:34Z.f7d7f547db3bc8a9a591ea0b

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-11T09:44:50Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-11T10:33:21Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-11T10:35:58Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:162901bc9b0e20e8

> **✅ gate:risk_evaluated** run=2026-12-11T10:35:58Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2476/risk_evaluated_2026-12-11T10:35:58Z-risk_evaluated-a1.log`
