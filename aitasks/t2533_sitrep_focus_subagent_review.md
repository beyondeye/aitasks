---
priority: medium
effort: high
depends: [2520, 2532]
issue_type: feature
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
created_at: 2026-12-14 15:45
updated_at: 2026-12-14 15:45
---

## Origin

Follow-up requested by the user while planning t2520 (durable `>a` findings),
kept out of t2520's scope on purpose. Plan of t2520:
`aiplans/p2520_sitrep_focus_long_capture_budget.md`.

## Goal

An **optional** subagent-based review for large frozen captures in the sitrep
skill's `>a <agent>`:

- split the transcript into logical sections with a **controlled overlap**;
- independent reviewers each read one section and return **structured
  findings with source ranges** (capture coordinates: `L<a>-L<b>` or
  `L<n>@<s>-<e>`);
- a coordinator reconciles cross-section dependencies (a question in one
  section answered in another) and duplicates (the overlap), and builds the
  one batch the user approves.

## Requirements

- **Evaluate it against the review-quality benchmark** (t2532): recall, false
  positives, tokens and elapsed time versus the single-agent `>a`. Ship it
  only if it is better on a stated measure.
- **Single-agent compatibility stays.** `>a` without subagents keeps working
  unchanged; the subagent path is opt-in or chosen by a stated size rule.
- The coverage ledger and the findings list of t2520
  (`ait sitrep focus read | note | notes`) stay the single record of what was
  read and found: reviewers write findings through the same helper, or the
  coordinator does it for them — decide which, given that `note` appends in
  cursor order under a compare-and-swap (`--after`), which sections read in
  parallel do not naturally satisfy.
- One user approval for the whole batch; exact evidence ranges; the review is
  recorded as done only with full coverage.
- Section boundaries never cut inside a line segment that `read` would not cut
  (reuse `ait sitrep focus read`'s cursors).
- The sitrep agent is advisory-only; subagents inherit that guardrail and
  write nothing but findings.
- Agent-neutral design: the skill renders for Claude Code, Codex CLI and
  OpenCode from one template; say how each agent's subagent mechanism maps, or
  gate the feature per agent (read
  `aidocs/framework/agent_runtime_guards_audit.md` before adding an
  `{% if agent %}` gate).

## Where to look

- `.claude/skills/aitask-sitrep/SKILL.md.j2` (`>a`),
  `.aitask-scripts/lib/sitrep_focus.py`, `lib/sitrep_focus_notes.py`.
- `aidocs/framework/sitrep.md`, `aidocs/framework/skill_authoring_conventions.md`.
