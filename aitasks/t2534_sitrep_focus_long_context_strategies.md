---
priority: medium
effort: medium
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

Investigate long-context strategies for the sitrep skill's focused review
(`>a <agent>`) of large frozen captures, beyond reading every chunk in order:

- **hierarchical summarization** (summaries of sections, then of summaries);
- **recursive / selective retrieval** (an index or first pass decides which
  passages get a full read).

## Requirements

- **Evaluate each strategy against the review-quality benchmark** (t2532), the
  same one the other focused-review changes use: recall, false positives,
  tokens, elapsed time, against the exhaustive single-agent baseline.
- **The exhaustive-review guarantee is kept, or a reduced-coverage mode is
  named explicitly.** Today `ait sitrep focus complete` refuses unless every
  byte of the capture was served, and "reviewed" means exactly that. A
  strategy that reads less must not record the review as done under the same
  name: it needs its own, clearly different state and wording (in `focus
  show`, in the sitrep list, in the drop confirmation), so nobody drops an
  agent believing its capture was fully read.
- Evidence stays exact: an item's `capture:` source is the capture's own
  bytes, never a summary.
- This is an investigation first: the deliverable may be "not worth it" with
  the numbers. Any implementation that follows is a separate task.

## Where to look

- `.aitask-scripts/lib/sitrep_focus.py` (coverage ledger, `complete`, the
  `.reviewed` marker), `.claude/skills/aitask-sitrep/SKILL.md.j2` (`>a`).
- `aidocs/framework/sitrep.md`.
- Related: `sitrep_focus_transcript_compression`,
  `sitrep_focus_subagent_review`.
