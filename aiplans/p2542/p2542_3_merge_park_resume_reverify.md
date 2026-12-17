---
Task: t2542_3_merge_park_resume_reverify.md
Parent Task: aitasks/t2542_merge_workspace_publish_without_clean_root.md
Sibling Tasks: aitasks/t2542/t2542_1_*.md, aitasks/t2542/t2542_2_*.md, aitasks/t2542/t2542_4_*.md
Archived Sibling Plans: aiplans/archived/p2542/p2542_*_*.md
Base branch: main
Output branch: main
---

# t2542_3 — park, resume, re-verify

Design: parent plan `aiplans/p2542_merge_workspace_publish_without_clean_root.md`,
sections **Broker flow** (resume, `TARGET_ADVANCED`) and **t2542_3**.

## Steps

1. **Parking.** When `publish` answers one of these:
   - `ROOT_OVERLAP`
   - `ROOT_BUSY`
   - `ROOT_LOCKED`
   - `TARGET_NOT_CHECKED_OUT`

   then write `<git-common-dir>/aitask-merge/parked/<task>.json` (temp file,
   fsync, rename) and keep the refs. The record holds:
   - `M` and `X`;
   - the branch and `S`;
   - the round;
   - the repair commits;
   - the retry count.

   Then release the mutex. Add the verbs `parked` (list) and
   `discard-parked <task>`.

   A record, ref or commit that is missing or corrupt gives
   `PARKED_INVALID:<reason>`. After that, the merge is redone from the task
   branch.
2. **`resume <task>`.**
   - **Before taking the mutex:** check approval freshness, the source and the
     destination.
     - Source moved → `SOURCE_CHANGED`.
     - Approval revoked (Codex `merge-guard`) → `APPROVAL_REFUSED:<reason>`.

     Neither case is re-merged.
   - **Then:**
     - Target still at `X` and the evidence matches → `publish`.
     - Otherwise:
       1. re-merge the same approved revision on the new tip, in the workspace;
       2. replay the recorded repairs with `cherry-pick`;
       3. run `verify-begin`/`verify-end` again.

       A conflict goes to `MERGE_CONFLICT`.
3. **`TARGET_ADVANCED`.** It always re-merges and re-verifies. After 3 rounds, the
   broker answers with a verdict that asks the user.
4. **Approval binding.** Confirm that no approval site binds the target's old
   tip:
   - Step 9 `merge_approved`;
   - `aitask_gate.sh merge-guard` → `approval.py merge()`, which checks the
     destination, the source commit and the standing.

   Pin this with a test.
5. **Docs.**
   - One `merge-broker.md` row per new verdict.
   - `aidocs/codeagents/codex_questions.md` and
     `.agents/skills/codex_tool_mapping.md`: the guard is asked at `begin`,
     `publish` and `resume`.
   - No allowlist change.
   - Regenerate goldens.

## Verification

**Parking**
- An unrelated merge proceeds while another merge is parked.

**Resume**
- Resume with the target unchanged.
- Resume with the target advanced.
- Repairs are replayed.
- A re-merge conflict.

**Approval**
- The same `approved_rev` is accepted again.
- A different `approved_rev` is refused.
- An approval revoked while parked is refused, and nothing is published.
- A task branch moved while parked is refused, and nothing is published.
- Evidence from an older round is refused.

**Retries**
- The retry bound of 3.

**Suites:** as in t2542_1.
