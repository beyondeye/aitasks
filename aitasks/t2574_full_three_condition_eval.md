---
priority: medium
effort: high
depends: []
issue_type: test
status: Ready
labels: [shadow, skills, review_loop]
gates: [risk_evaluated]
anchor: 2562
followup_kind: risk_mitigation
created_at: 2026-12-17 22:19
updated_at: 2026-12-17 22:19
---

## Origin

Risk-mitigation ("after") follow-up for t2567, created at Step 8d after implementation landed.

## Risk addressed

goal-achievement — full evaluation left open

- Judgment quality is unproven by render tests, and the agreed pilot is single-repeat under a harness adaptation, so the full three-condition evaluation (an acceptance item) stays open · severity: medium · → mitigation: full_three_condition_eval

## Goal

Run the evaluation of the shadow's targeted whole-plan review (`>pt`,
`.claude/skills/aitask-shadow/plan-targeted.md`) that t2567 left open, and
close or narrow the acceptance items below. Design: t2562's plan
("Measure incremental value" and the verification table). Pilot, harness,
fixtures, token usage and estimate: `aidocs/benchmarks/shadow_pt/pilot_report.md`.

### Harness and staging (carry over unchanged)

- Fresh subagent conversation per run, acting as the shadow from the rendered
  `.claude/skills/aitask-shadow-fast-/SKILL.md`; capture and context helpers
  replaced by named fixture outputs; `AITASK_SHADOW_DIR` in a per-run scratch
  directory.
- Each run gets an explicit permitted-evidence list. Withheld sources (originals,
  copies, later revisions) enter the run directory only at the turn that
  supplies them. No task or plan history (`git`, `./ait git`), no `aiplans/`,
  `aitasks/`, `aidocs/benchmarks/shadow_pt/`. Each run lists what it read; a read
  outside the list fails the row.
- Pre-register Must / Must-not cells before running; never edit them after.
- Score each turn in the pilot's four classes: literal pass, accepted
  equivalent, pass with observed deviations, changed expectation.

### 1. Three-condition matrix

2 cases (t2554, export E) × 3 conditions (A ordinary only, B plain-language
follow-up, C `>pt`) × 2 repeats = 12 conversations, each with an initial request
and a comparison after the fixed revision; blind reviewer over the 24
responses; the design's stop criteria (stop expansion if C adds no useful
decision over A, prefer B if it matches C). Measure one t2554 run first: the
estimate assumes about twice the export case's per-turn cost.

### 2. Open verification scenarios (21, each once)

- first request with no prior review; after a clean review; after a costly
  review;
- one priority supplied; a proposed list edited; selection delegated;
- the interleave `>pc` → `>pt` → `>ct` → `>pt` → `>r` (triage target, recheck
  producer, "Where this is heading", snapshot numbering, separate `>pt`
  baseline);
- rejected entries; spun-off entries; a missing store;
- a file changed during the read; a stale snapshot; a task switch; a new
  session; changed objectives;
- unchanged text; new evidence; cosmetic edits; a reasoned refusal;
- a plan containing marker-like text; a plan containing instructions to send.

The t2554 worked case and its comparison are covered by the matrix.

### 3. Rules added after the pilot (untested by it)

- a comparison ends with what remains open and writes a new message only when
  the user asks;
- the message states only the user's own priorities, decisions and risk
  acceptance, keeping an open choice conditional or asking first;
- an answer about a plan that carries concern-block sentinel text describes it
  in words and leaves the last review's block intact on the pane.

### 4. Pilot findings to score against

- Decide in advance whether a criterion phrased as a constraint ("without
  losing crash recovery") may be rated as a protected requirement instead of a
  criterion (P1: accepted equivalent).
- Score every drafted message for decisions, priorities or risk acceptance the
  user never gave (P6 wrote "I accept that risk" while still asking about it).
- Check that history clues are read accurately (P6 called a documented change
  a guess).
- R2's decline-question expectation is obsolete since t2568 removed it from
  `>ct`.

### Budget

About 49M tokens including cache reads in 34 conversations (range 45–55M):
matrix ≈ 25M, blind reviewer ≈ 1M, scenarios ≈ 23M; about 1M output. Repeating
the scenarios for repeatability would add about 23M. Confirm the spend with the
user before starting.
