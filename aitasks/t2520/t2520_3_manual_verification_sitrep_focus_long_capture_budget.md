---
priority: medium
effort: medium
depends: [t2520_2, t2544]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [t2520_1, t2520_2]
premise_baseline: 4952425ef3934e04d6ab39643c51fb35ce8b0f6d @ 2026-12-14 15:43
anchor: 2416
followup_kind: manual_verification
created_at: 2026-12-14 15:43
updated_at: 2026-12-15 12:32
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [ ] [t2520_2] Pick the largest real frozen agent (`ait sitrep`, then `>a <agent>`): the long-read question appears only when more than 512 KiB is unread, and names the unread size and the number of reads
- [ ] [t2520_2] While `>a` reads, `ait sitrep focus notes <id> --instance <T> --digest <D>` (values from `ait sitrep focus show <agent>`) shows `count=` and `through=` advancing after each chunk
- [ ] [t2520_2] Force a compaction during the read (`/compact`): `>a` restarts at step 1, says the review is resumed, continues from the stored cursor, and reads no earlier chunk again
- [ ] [t2520_2] Let the read reach the end, then force a compaction during reconciliation (before the approval question): `>a` makes no `focus read` call, works through the stored findings from the first page, and asks exactly one approval question
- [ ] [t2520_2] After approval the items written carry `capture:` sources that match the findings' ranges, and `ait sitrep focus show <agent>` reports `REVIEWED:done`
- [ ] [t2520_2] Run `>a` on the same agent again right after an interrupted write (stop it after the first item lands): the landed item is recognised (not written twice) and an unrelated item with the same title stays untouched
- [ ] [t2520_1] On a capture that was re-frozen (restore the agent, freeze it again), `ait sitrep focus notes` reports the old list as discarded and `>a` starts the read from the beginning
- [ ] [t2520_2] The final verdict of an unfinished review names how many findings are kept and where the next `>a` resumes

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2520_1** id=2026-12-15T10:32:40Z.cc9069e2255c0d6528f78d07 from=t2520_1 at=2026-12-15T10:32:40Z base=45c4c73721a9ff8cea27d06e9e5f9ff77b02c9f6 base_branch=main dirty=yes host=omg16
>
> | This task now also depends on t2544, which fixes `focus complete` (a stale run
> | could replace a newer review's marker). Two checklist items read REVIEWED:done
> | or rerun an interrupted review, so they should run on the fixed version. The
> | checklist itself is unchanged. Advisory.
