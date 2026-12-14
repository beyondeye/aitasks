---
priority: high
effort: high
depends: [2520]
issue_type: test
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
created_at: 2026-12-14 15:44
updated_at: 2026-12-14 15:44
---

## Origin

Follow-up requested by the user while planning t2520 (durable `>a` findings),
kept out of t2520's scope on purpose. Plan of t2520:
`aiplans/p2520_sitrep_focus_long_capture_budget.md`.

## Problem

The tests of the focused review (`>a <agent>` in the sitrep skill,
`ait sitrep focus …`) prove **mechanical coverage**: every byte of the capture
was served, findings are stored, pages are complete. They say nothing about
whether the review **found the right things**. Mechanical coverage alone does
not establish review quality, and several planned changes (transcript
compression, cross-chunk reasoning, subagent review, hierarchical
summarization) cannot be judged without a quality measure.

## Goal

A review-quality benchmark: representative transcripts with **known expected
findings**, and a harness that measures a review against them.

## Requirements

- **Transcripts** covering at least:
  - distant resolutions (a question or failure early, its answer or fix many
    chunks later);
  - contradictory decisions (a decision that is later revised or reversed);
  - repeated output (redraws, identical blocks, long tool output);
  - interrupted sessions (the transcript ends mid-work; a compaction summary
    in the middle);
  - sizes spanning the measured distribution (62 real captures: median
    208 KiB, p90 637 KiB, largest 1.26 MB).
  Real captures hold private project content: use synthetic transcripts, or
  real ones only after a reviewed anonymisation, and say which.
- **Expected findings** per transcript: the items a correct review produces,
  each with its evidence range, plus the things that must NOT become items
  (resolved, cancelled, superseded-by-a-later-decision work).
- **Measures**: recall, false positives, tokens, elapsed time. Report them per
  transcript and in aggregate, with the run-to-run spread (reviews are not
  deterministic — one run is not a measurement).
- **Scoring through the real code path**: the review under test runs the real
  `>a` flow (real helper, real skill text) on a scratch registry and store;
  the score is computed from what was actually written (items, their
  `capture:` sources), not from the agent's own report.
- A baseline run of the current single-agent `>a`.
- Decide and document what the benchmark is not: it is not a CI gate (it
  spends agent tokens); say how and when it is run.

## Consumers

`sitrep_focus_transcript_compression`, `sitrep_focus_cross_chunk_reasoning`,
`sitrep_focus_stored_draft_batch`, `sitrep_focus_subagent_review` and
`sitrep_focus_long_context_strategies` are evaluated against this benchmark.

## Where to look

- `.claude/skills/aitask-sitrep/SKILL.md.j2` (`>a`),
  `.aitask-scripts/lib/sitrep_focus.py`, `tests/test_sitrep_skill_contract.sh`
  (`focus_repo`, `mk_record` build scratch registries and records).
- `aidocs/framework/sitrep.md`.
