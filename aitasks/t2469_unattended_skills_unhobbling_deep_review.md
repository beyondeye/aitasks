---
priority: high
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [aitakspickrem, skills, remote]
anchor: 2464
created_at: 2026-12-09 09:14
updated_at: 2026-12-09 09:40
---

## Goal

Review the three unattended skills — `aitask-pickrem`, `aitask-pickweb`,
`aitask-explorechat` — for the failure modes the article singles out in flows
with no user present: no time or budget signal, unnamed early stops, ambiguous
approvals, and no defined way to report a problem. A light sweep found two
outcome risks that should be fixed first.

## High — false success in an unattended run

- `aitask-pickrem/SKILL.md.j2:357` "If no changes detected, display warning "No
  changes detected after implementation" and skip to Step 10." An empty run is
  then archived and pushed as complete, skipping the Step 9.5 gates.
- `aitask-pickweb/SKILL.md.j2:273` same sentence, "skip to Step 8" — Step 8
  writes the completion marker, so `aitask-web-merge` sees a finished branch.

Treat an unexpected empty diff as a problem (Stopped banner with a reason)
unless the plan declared a no-code task.

## High — plan approval with nobody to approve

`aitask-pickrem/SKILL.md.j2:9, 268, 272, 628` and `aitask-pickweb/SKILL.md.j2:209,
213`: the overview promises "**zero interactive prompts**", yet the plan step
says "Use `ExitPlanMode` when ready for user approval" / "After the user
approves the plan via `ExitPlanMode`". State whether this is a kept human
approval (and what happens when nobody answers) or is skipped when headless.
The sweep did not verify how `ExitPlanMode` behaves in a headless session —
establish that first.

## Medium

- **No budget, no backstop (C2).** Neither pick skill has an elapsed-time or
  budget signal; both bound their fix loops only by "after reasonable attempts"
  (pickrem 338, 440; pickweb 254), and the shared `build-verification.md:108`
  says "Repeat until it no longer fails". Give a concrete bound and say whether
  to finish fast or use the budget. Name the early stops to avoid.
- **Silent continues.** pickrem:41 treats `NO_DATA_BRANCH` as "Proceed
  silently" where pickweb stops on it; pickrem:129 "continue silently" on a
  sync failure. Audit every "silently" and "skip to Step N" path.
- **pickweb:368–370** "optionally clean them up" with `rm -rf` deletes the plan
  file that holds the only record of why an unattended run failed.
- **pickweb:136** "**Always proceed** regardless of lock status" — an unattended
  run works a task someone else holds. Probably deliberate; write down why.
- **`aitask-explorechat`:** the only budget signal is "typically 2–4" rounds
  (62–64); worst case is five relay calls at 540 s each plus exploration.
  Confirm whether the chatlink gateway enforces a wall-clock limit and surface
  it in the prompt. Its only problem-report path is "exit nonzero immediately
  without asking anything" (48–49), which carries no reason and covers no
  mid-run failure; the payload retry at 165–166 is unbounded. Frontmatter says
  `user-invocable: true` while the description says "Not a user task command."

## Emphasis prefixes

`aitask-pickrem/SKILL.md.j2:24, 372` and `aitask-pickweb/SKILL.md.j2:27, 288`
open with "**IMPORTANT:**" / "**IMPORTANT for child tasks:**". Drop the prefix
and keep the sentence. `tests/golden/skills/aitask-pickrem/SKILL-remote-claude.md`
and `aitask-pickweb/SKILL-remote-claude.md` hold the old wording.

## Duplication to remove while here

pickrem and pickweb share near-verbatim blocks (task-file resolution and
context variables, status checks, the planning bullet list, testing and build
verification, the Final Implementation Notes template). The inbox-surfacing
paragraph exists in four copies (pick, pickrem, pickweb, task-workflow Step 3).
Both skills render a ~500-word "Extended Profile Schema" + Notes into every
variant (pickrem 593–634, pickweb 382–412). Candidates for shared procedure
files, as both already do for `workflow-end.md` and `build-verification.md`.

## Already good — keep

The Stopped banner with `outcome` / reason / next on almost every refusal; the
lock-outcome table whose rows carry their reasons ("unattended, "cannot tell"
must never resolve to "take it""); "Never self-signal" for human gates;
explorechat's non-skippable final confirmation and its two-round bound.

## Completion criteria

Both high items closed with a test that an empty-diff run does not archive or
write a completion marker; headless plan-approval semantics written down and
verified in a real headless run; every loop bounded; a named problem-report
path in each of the three skills.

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
