---
Task: t2416_1_frozen_review_capture_and_evidence.md
Parent Task: aitasks/t2416_sitrep_focused_frozen_agent_review.md
Sibling Tasks: aitasks/t2416/t2416_*_*.md
Archived Sibling Plans: aiplans/archived/p2416/p2416_*_*.md
Base branch: main
Output branch: main
---

## Goal

A frozen record can survive restore and re-freeze with new output under the same id. The sitrep agent needs scoped reads and a trustworthy completion marker before it can skip a full read on a later invocation.

## Implementation

1. Resolve an exact record id, window name or task id to one settled frozen record for the current repository. Reject ambiguity, stale instances, foreign stores and live records before any harvest or write.
2. Expose the capture byte digest, line and byte counts, bounded line reads, review status and receipt links for the same instance. Recheck identity and digest across reads and writes, including restore/re-freeze and changed-in-place captures. Preserve the existing single-record harvest and handle certified pre-link receipts.
3. Retain selected passages via the existing store writer, returning valid retained-file-relative line references. Respect its size and encoding limits. Record full-read completion atomically in a dedicated sibling of the capture, bound to the record, store and digest, only after successful approved work. Keep completion separate from drop certification and the existing badge.

For reads, define how the last chunk signals EOF, how line numbers map to retained excerpts and how a changed version invalidates earlier results. Compute identity from raw bytes before display decoding. Exercise the command through the same repository root resolution as harvest.

Exercise a legacy certified receipt missing links through record --backfill-links for just the resolved record. Never infer origin from similar titles. Publish a completion marker for an empty set of findings only after the entire capture was accounted for and the result accepted.

## Files and existing patterns

- .aitask-scripts/aitask_sitrep.sh — expose focused review operations to the sitrep agent.
- .aitask-scripts/lib/frozen_sitrep.py — reuse settled-record checks, version checks and linked-item states.
- .aitask-scripts/lib/agent_sessions.py and .aitask-scripts/lib/sitrep_harvest.py for registry, repository ownership, capture receipts and legacy link backfill.
- .aitask-scripts/aitask_sitrep_todo.sh retain and .aitask-scripts/lib/sitrep_todo.py op_retain for content-addressed passages and line pointers.

## Verification

- Exercise exact, ambiguous, foreign, live, missing and changing records with isolated registry/store fixtures. Read a capture across several chunks and recover the exact source lines after removing the fixture capture.
- Check old receipts, empty captures, retries, failed writes and a re-freeze of the same record with changed bytes. Run the existing frozen-sitrep and harvest suites and confirm the drop gate has the same outcomes.

## Completion

Record the reviewed change and verification outcome, then follow Step 9 for cleanup and archival so t2416_2 can use the published interface.
