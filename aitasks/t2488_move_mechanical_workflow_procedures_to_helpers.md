---
priority: medium
effort: high
depends: []
issue_type: refactor
status: Ready
labels: [task-workflow, skills]
gates: [risk_evaluated]
children_to_implement: [t2488_1, t2488_2, t2488_3, t2488_4, t2488_5, t2488_6, t2488_7]
anchor: 2464
created_at: 2026-12-10 10:08
updated_at: 2026-12-10 10:09
---

## Goal

Move the mechanical parts of `.claude/skills/task-workflow/` — logic an agent
currently executes by hand from prose (parsing, partitioning, ordering of
helper calls, output classification) — into helper scripts under
`.aitask-scripts/`, leaving judgement and user prompts in the procedures.

## Why

- The procedure tree is ~8,775 lines; an estimated ~700 (range 550–850) are
  algorithms written as prose. Each removed line also drops out of the three
  remote prerender trees and the goldens.
- Prose logic is only testable by grepping rendered text or extracting fenced
  blocks from markdown (t2465 had to extract the resource-admission classifier
  from `resource-admission.md` to test it). In a script it gets ordinary unit
  tests.
- Measured context: t2465 grew the touched procedure files from 5,570 to 5,955
  lines (+529/−144) and the two broker/admission scripts by +481/−27.

## Children (estimated procedure-line savings)

1. Risk-mitigation creation and wiring helper — ~180
2. Guarded code-commit helper — ~120
3. Plan-header read-and-validate helper — ~60
4. Helpers emit their own completeness classification — ~60
5. Email resolution helper — ~40
6. Pick-time preflight route helper (Step 3 checks 1–5) — ~40
7. Merge-broker `release` verb and per-verdict next-step text — ~200

Suggested order: 1 and 2 first (largest saving, lowest risk), then 3–6 (small,
independent), 7 last and alone — it touches the merge mutex every Step 9 merge
depends on.

## Out of scope / constraints

- Judgement-heavy procedures stay prose: `planning.md`, doc-review's review
  round, SKILL.md Step 7, every AskUserQuestion.
- Net repo lines will not fall by the full amount — expect ~400–600 lines of
  bash plus tests to come back. Report per child: procedure lines removed,
  script lines added, tests added.
- Claude Code tree first; regenerate goldens and remote prerenders in the same
  commit (`aitask_skill_verify.sh`). Porting to `.agents/` and `.opencode/`
  are separate follow-up tasks.
- Each child keeps the existing verdict vocabulary where a consumer depends on
  it, and proves a moved check with a negative control (old prose behaviour vs
  new helper on the same fixtures).
