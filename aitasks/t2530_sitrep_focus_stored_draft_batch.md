---
priority: medium
effort: high
depends: [2520]
issue_type: enhancement
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
created_at: 2026-12-14 15:44
updated_at: 2026-12-14 15:44
---

## Origin

Split out of t2520 (durable `>a` findings) after four plan-review rounds: the
stored *draft batch* kept gaining state with each round, so t2520 ships only
the stored findings list and this task owns the batch. Plan of t2520:
`aiplans/p2520_sitrep_focus_long_capture_budget.md` (archived under
`aiplans/archived/` once t2520 lands).

## What t2520 leaves open

After t2520, `>a <agent>` stores its findings per chunk
(`ait sitrep focus note` / `notes`) and resumes a broken-off read. But the
**batch of proposals** built from those findings (step 5 of `>a`) still lives
in the session:

- a compaction during reconciliation redoes the whole reconciliation;
- the findings list is capped at 2000 findings / 128 KiB so that one session
  can fold it — a longer review stops as not done;
- the final approval is asked only by a session that folded every page itself.

## Goal

Store the batch itself so that reconciliation and the final approval survive a
session break, and lift the findings cap.

## Design reached during t2520 planning (starting point, not binding)

- A file `<capture.txt>.batch` beside the findings list, bound to the capture
  digest, the record instance and the sha256 of the findings lines; a revision
  number; a reconcile cursor (findings folded through `<k>`); entries with
  provenance (the findings each entry came from).
- `reconcile <id> … --rev <r> --through <k> [--ops-file]`: JSON-line ops
  `new` (kind, group, title, ref, range, context lines, findings), `new`
  covered-by-`c<M>`, `edit` (only the changed fields; findings added), `drop`;
  compare-and-swap on `--rev`; refusals `stale_rev`, `findings_open`, `behind`,
  `not_noted`, `bad_op|<line>|<why>`, `batch_full`.
- `batch`: one metadata line; pages of full entries or of brief index rows;
  `--key K` for one entry; `--provenance K --from j` for an entry's findings.
- `complete … --batch-rev r` checks the approved revision.
- Entries validated with the todo writer's own validators
  (`sitrep_todo.normalize_ref`, `validate_context_input`, `KINDS`, `GROUPS`,
  `MAX_TITLE`, `MAX_BACKGROUND`, `MAX_CONTEXT_BYTES`).

## Requirements (the ten review concerns — each needs a design answer and a test)

1. **Bounded entry rows, paged provenance.** One entry may aggregate every
   finding (2000 numbers); it must still fit the smallest page budget.
   Provenance is bounded or separately pageable, and every accepted budget
   makes forward progress. Test: one entry aggregating all 2000 findings at
   the minimum budget.
2. **Verifiable pages, bounded retry.** Header/footer, contiguous numbering,
   expected counts; a clipped or missing row is detected and retried at the
   same cursor a bounded number of times. Test both readers.
3. **The writer's own representations.** Refs and sources exactly as the todo
   writer accepts them: long push refs (`push:<branch>@<sha>`, no length cap),
   trail watches (trail handles), cross-project tasks (`<project>#<N>`),
   related triage items. Test resumed round trips for each.
4. **Serialized compare-and-swap writes.** Read-modify-write under a lock or
   exclusive ownership; stale updates rejected. Test interleaved writers.
5. **Approval bound to a batch identity.** The approval and every write after
   it name the exact batch version; a batch that was discarded and rebuilt
   must not be able to reuse the approved identity (a revision counter alone
   restarts — add a batch id). **Every entry or page read during the writes
   must match the approved identity; on a mismatch stop further writes at
   once.** Test a revision change after the first item landed and before the
   next entry is fetched, and a changed batch during the approval question.
6. **Revalidation on resume.** Persisted proposals are re-checked against the
   current list, git and the task files before approval. Test a resumed
   review whose pending work was completed elsewhere.
7. **Field-preserving updates.** A resumed update either reads the full entry
   through a bounded lookup or uses an op that adds provenance without
   resending fields. Test that every field and evidence coordinate survives.
8. **A bounded approval stage.** 100 entries of up to 8000 bytes is almost
   800 KB; revalidating and presenting them must not need the full batch in
   context, and a compaction before the answer must not restart everything.
   Build the approval from bounded approval-specific summaries with exact
   entry identity and ranges, or another resumable approach. Test a
   near-maximum batch with many distinct large entries and an interruption
   during final assembly, reaching one complete approval.
9. **One completion form.** `--batch-rev` must not be required where no
   findings list exists, and the contract test's example runner rejects
   unfilled placeholders: keep separate legacy and revision-bound completion
   examples, or select the form explicitly. Define and test the zero-findings
   path through eof, reconciliation, approval and completion, including the
   empty capture.
10. **Evidence preflight.** Before approval, validate the proposed evidence
    against `retain`'s passage rules (empty, too large, not UTF-8, NUL) and
    the final context size with the real predicted pointer
    (`sources/<16 hex>.txt#L…`, whose line suffix varies) or a conservative
    bound, so a mapping accepted for approval cannot fail later for a
    deterministic reason. Boundary tests.

Also keep: one user approval for the whole batch; exact evidence references;
`complete` still requires full coverage.

## Scope check before planning

This is a large task: t2520's plan was sent back five times, each round
finding new gaps in the batch design. Consider splitting it into children by
concern group (store + pages; identity + approval; skill text). If the
benchmark task (`sitrep_focus_review_quality_benchmark`) exists, use it to
decide whether a stored batch improves review quality enough to justify the
state it adds.

## Where to look

- `.aitask-scripts/lib/sitrep_focus.py`, `lib/sitrep_focus_notes.py` (after
  t2520), `lib/sitrep_todo.py`, `lib/sitrep_harvest.py`.
- `.claude/skills/aitask-sitrep/SKILL.md.j2`, the `>a` capability.
- `tests/test_sitrep_focus.py`, `tests/test_sitrep_skill_contract.sh`
  (section g).
- `aidocs/framework/sitrep.md`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2520_1** id=2026-12-15T10:15:33Z.0a8af24fd70a5f2385af1356 from=t2520_1 from_verified=yes at=2026-12-15T10:15:33Z base=45c4c73721a9ff8cea27d06e9e5f9ff77b02c9f6 base_branch=main dirty=yes host=omg16
>
> | t2520_1 landed (commit b0a2cf3c8) with shared pieces that the planned
> | `<capture.txt>.batch` file would need. Advisory; check them against
> | .aitask-scripts/lib/sitrep_focus.py.
> | 
> | 1. Lock: use `_locked_binding(snap, root, point)`, not a new lock. It takes the
> |    record's focus lock (<frozen root>/.focus-locks/<id>.lock), then takes a
> |    fresh snapshot and checks it against the caller's instance and digest. A
> |    lock without that check lets a session from before a re-freeze read the
> |    newer file as empty and replace it. A lock file inside the capture
> |    directory does not work either: a restore deletes that directory.
> | 2. Reading: use `_open_regular`. It refuses symlinks and directories, and a
> |    FIFO cannot block the lock holder.
> | 3. A file that cannot be READ is a failure and is left alone
> |    (`findings_unreadable`). Only contents that were read and are malformed or
> |    belong to another capture may be replaced.
> | 4. `parse_file` in lib/sitrep_focus_notes.py shows the count + checksum form
> |    that keeps a truncated file from reading as a shorter list.
