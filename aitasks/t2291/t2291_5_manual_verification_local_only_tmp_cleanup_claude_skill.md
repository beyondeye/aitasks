---
priority: medium
effort: medium
depends: [t2291_2, t2291_3, t2291_4]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [t2291_1, t2291_2, t2291_3, t2291_4]
premise_baseline: b2ba9815b0c5cecf83b99d9daab9afb19ad84b55 @ 2027-01-01 13:38
anchor: 2291
followup_kind: manual_verification
created_at: 2027-01-01 13:38
updated_at: 2027-01-01 13:38
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [ ] [t2291_1] On real data, `./ait tmp-cleanup scan` lists every session folder once, its totals add up, and the reasons are understandable without reading the code. Nothing is deleted.
- [ ] [t2291_1] Pick three folders the scan marks `remove` and three it keeps, look inside them, and agree with each verdict.
- [ ] [t2291_2] On real data, `/aitask-tmp-cleanup` with no argument finds folders in at least two projects, and its total equals the helper's total.
- [ ] [t2291_2] The question names the number of folders and the total size. Answer no, then check that nothing was deleted.
- [ ] [t2291_2] Folders with unsaved Git work get their own question that names each repository. Chrome profiles and test leftovers get one question per source. Answer no to each.
- [ ] [t2291_2] In a test world (`AITASKS_TEST_MODE=1` and `AITASKS_TMP_CLEANUP_WORLD`), answer yes: each listed folder is reported as deleted or kept, and the freed space is shown.
- [ ] [t2291_3] In a test world with the setting on, drop a frozen agent from the monitor after the folder line appears. The line shows path, task and size, and the folder is gone afterwards.
- [ ] [t2291_3] Same test world: repeat in the minimonitor at 40x20. The line is readable, both buttons stay on screen, and the folder is gone.
- [ ] [t2291_3] Same test world: repeat from the frozen-agent viewer and from sitrep.
- [ ] [t2291_3] Same test world: confirm a drop immediately, before the line shows details. The agent is dropped as usual and the folder stays.
- [ ] [t2291_3] With the setting off, the drop dialogs look the same as before the change and no folder line appears.
- [ ] [t2291_3] After all checks, the real setting file is unchanged. Do not turn the real setting on to test: an open monitor would sweep real folders.
- [ ] [t2291_4] `ait sitrep` shows the finished folders and their size without delaying the start, and the numbers match `./ait tmp-cleanup summary`.
- [ ] [t2291_4] The sitrep agent's greeting shows the same line, names `/aitask-tmp-cleanup`, and offers no way to delete from sitrep.
