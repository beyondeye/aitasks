---
priority: medium
effort: medium
depends: [2520]
issue_type: performance
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
created_at: 2026-12-14 15:43
updated_at: 2026-12-14 15:43
---

## Origin

Follow-up requested by the user while planning t2520 (durable `>a` findings),
kept out of t2520's scope on purpose. Plan with the measurements:
`aiplans/p2520_sitrep_focus_long_capture_budget.md` (archived under
`aiplans/archived/` once t2520 lands).

## Goal

Reduce what a focused review (`>a <agent>` in the sitrep skill,
`ait sitrep focus read`) has to read, with a **reversible** transcript
compression and deduplication: repeated terminal redraws, identical output
blocks, whitespace, decorative content.

## What is already measured (2026-12-13, 62 real frozen captures)

Captures in `~/.config/aitasks/frozen/*/capture.txt` on the developer machine:
median 208 KiB, p75 392 KiB, p90 637 KiB, largest 1.26 MB / 12,484 lines.

Preliminary experiment (bytes only, not tokens):
- collapsing identical blocks of 8 or more lines: 18% of bytes overall, 26%
  across the 11 largest captures, 40% on the largest one;
- trailing spaces (terminal padding): about 22% of bytes.

## Requirements

- **Measure actual token savings**, not bytes: the cost that matters is the
  reviewing agent's context. Report per-capture and aggregate numbers, and
  the elapsed-time effect.
- **Preserve original coordinates.** Findings, the coverage ledger
  (`<capture.txt>.reviewing`), `retain --lines` and the stored findings list
  all address the capture by line and by byte offset inside a line. A
  compressed view must map back to those coordinates exactly.
- **Preserve occurrence order.** A block that repeats must still be visible
  as repeating, where and how often.
- **Exact evidence retrieval.** `ait sitrep focus retain` must keep storing
  the capture's exact bytes; nothing compressed is ever stored as evidence.
- The chunk display today is reversible (the contract test's span walk
  rebuilds the exact bytes from a chunk). Trailing-padding trim was
  deliberately **not** done in t2520 because it changes that contract and the
  span-walk grammar; decide here whether a reversible encoding of padding
  (for example a run-length marker) is worth it.
- Coverage must stay honest: a collapsed repeat counts as served only when
  the agent was shown enough to know what it contained.

## Where to look

- `.aitask-scripts/lib/sitrep_focus.py` (`serve_chunk`, `pack`, `unescape`,
  the WIRE grammar in the header, the coverage ledger).
- `tests/test_sitrep_focus.py` (ReadTests, LongLineTests, BoundaryUnitTests),
  `tests/test_sitrep_skill_contract.sh` (`span_walk`, `read_all`).
- `aidocs/framework/sitrep.md`, "Focused review of one frozen agent".

## Suggested shape

Start with the measurement (a throwaway script over scratch copies of the
captures — never the real registry), then decide. If the review-quality
benchmark task (`sitrep_focus_review_quality_benchmark`) exists by then, use
it to show that compression does not lose findings.
