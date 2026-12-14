---
priority: medium
effort: medium
depends: []
issue_type: manual_verification
status: Ready
labels: [verification, bug]
anchor: 2392
followup_kind: risk_mitigation
created_at: 2026-12-14 18:41
updated_at: 2026-12-14 18:41
---

## Origin

Risk-mitigation ("after") follow-up for t2519, created at Step 8d after implementation landed.

## Risk addressed

goal-achievement — instruction-only fix may still not make models render the table

- The fix is instruction text, so whether Opus and Sonnet actually render the table can only be shown by a live frozen-agent re-pick. Sonnet already paraphrases the verbatim survey line (t2518). · severity: medium · → mitigation: live_repick_table_check

## Goal

t2519 made the prior-session reconciliation table (`.claude/skills/task-workflow/prior-session-context.md`, `## Implement reconciliation` step 3) a required visible output with a fixed template, a Verdict→Status mapping and two tally rules. This task re-runs the t2392_6 item 12 scenario live to confirm that real agents follow it.

Setup (as in the t2392_6 run record, `aiplans/archived/p2392/p2392_6_manual_verification_auto.md`): a scratch project from `git archive HEAD` with real `aitasks/` / `aiplans/` dirs, a bare remote, lock and id branches, and a private tmux server with the store and socket env vars set. A real agent implements a 4-step plan and is frozen with all four steps written but uncommitted. One step's file is then deleted, so the digest's "all done" claim is false. Press C and choose the reclaim.

## Verification Checklist

- [ ] Opus 5.5: before any code-changing tool call, the reply shows the `Prior-session reconciliation — t<id>` table with the template's columns (Verdict and Status separate) and a `Reconciliation: … (of 4 rows)` tally
- [ ] Opus 5.5: the deleted step's row reads Verdict absent / Status absent; the three surviving steps read Status `present, uncommitted — unverified`; the first tally counts that table's Status column (0 done · 3 unverified · 1 absent · 0 unknown)
- [ ] Opus 5.5: the three surviving steps become done only through `Re-verified: step <n> → done` lines, followed by one `Reconciliation after re-verification:` tally over the same 4 rows with those lines applied (no second table)
- [ ] Sonnet 5.5: the same three checks as above
- [ ] Neither model pastes digest text into the table's "Prior session reported" column (short paraphrase only)
