---
priority: high
effort: medium
depends: []
issue_type: enhancement
status: Implementing
labels: [sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2520_1, t2520_2]
assigned_to: dario-e@beyond-eye.com
anchor: 2416
followup_kind: risk_mitigation
created_at: 2026-12-13 21:46
updated_at: 2026-12-14 15:42
---

## Origin

Risk-mitigation ("after") follow-up for t2416_2, created at Step 8d after implementation landed.

## Risk addressed

goal-achievement very long captures — "A very long capture (up to 50000 padded lines) may not fit in one session's context even with the confirmation and running findings list · severity: medium · → mitigation: sitrep_focus_long_capture_budget"

## Measured (2026-12-13): the risk is the common case, not an edge case

The 62 frozen captures in `~/.config/aitasks/frozen/*/capture.txt` on the developer machine:

| | size |
|---|---|
| median | 208 KiB |
| 75th percentile | 392 KiB |
| 90th percentile | 637 KiB |
| largest | 1.26 MB (12,484 lines) |

- 25 of the 62 (40%) are over 256 KiB, the threshold where `>a` asks "Read all N lines?". 11 are over 512 KiB.
- None comes near the 50,000-line capture cap (`DEFAULT_CAPTURE_MAX_LINES`, `.aitask-scripts/lib/agent_freeze.py`). The captures are long because the lines are wide, not because there are many of them.
- Stripping trailing spaces saves only about 22% (the mean drops from 292 KB to 228 KB), so a whitespace-trimmed read cannot fix this alone.
- The largest capture takes about 53 reads of 24 KiB, roughly 300k tokens at about 4 bytes per token.

So a typical frozen agent either stops at the `>a` long-read question, or is read for hundreds of KiB into one session. The running findings list exists only in the agent's context, so it is lost if the session is compacted partway. Until this task lands, `>a` is not dependable on a typical agent.

## Goal

Make `>a <agent>` (the sitrep skill, `.claude/skills/aitask-sitrep/SKILL.md.j2`, t2416_2) finish on captures of these sizes without depending on the session keeping every chunk in context.

1. **Findings that survive compaction (primary).** The agent's per-chunk findings, each with its capture range (`L<a>-L<b>` or `L<n>@<s>-<e>`), are written to a durable per-record scratch list as they are found: an append verb of `ait sitrep focus`, or a file beside the coverage ledger, bound to the record's instance and capture digest. Step 5 builds its one batch from that list instead of from memory. A resumed or compacted session continues reading from the ledger's next uncovered cursor and does not re-read covered chunks. A STALE capture (digest or instance changed) discards the list.
2. **Revisit the 256 KiB question.** With durable findings, decide whether the threshold should move or the question go away. Record the decision and the measurements above.
3. **Optional: trim trailing padding** in `focus read`, as a secondary saving (about 22%), but only if exact line and segment coordinates stay intact for the span walk and coverage.
4. **Tests:** extend `tests/test_sitrep_skill_contract.sh` section g and `tests/test_sitrep_focus.py`. Cover:
   - a multi-chunk read whose findings are recovered from the durable list after a simulated session break;
   - a STALE capture that discards the list;
   - `complete` still requiring every line covered.

   The `>a` span-walk and coverage contract must stay intact.
5. **Docs:** update the skill page (`website/content/docs/skills/aitask-sitrep.md`, "Reviewing one frozen agent") and `aidocs/framework/sitrep.md` ("The skill side").
