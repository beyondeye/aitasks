---
priority: medium
effort: low
depends: []
issue_type: manual_verification
status: Ready
labels: []
verifies: [t2584_1, t2584_2, t2584_3, t2584_4]
premise_baseline: 5b2d1d4268afe3a2c96e2d7fa47c42e89f5998c8 @ 2026-12-21 22:54
anchor: 2584
followup_kind: carry_over
created_at: 2026-12-29 16:32
updated_at: 2026-12-29 16:32
---

Carry-over of deferred manual-verification items from t2584_5. Re-pick this task to continue the remaining checklist.

## Verification Checklist

- [ ] Next = Start review; v (or Enter on the Next row) sends >a; press Esc in the agent pane mid-review; within about 5 s the details show a partial review and Next = Resume review on the same agent — DEFER 2026-12-29 09:33 auto: TUI side works with a scripted sitrep agent running the real focus commands (Esc, then part-way + Resume 0.4 s later, same agent); a review by the real Claude agent was not run
- [ ] v again resumes and completes the review; the details show review done and Next = Triage or Decide for a confirmed item of this freeze — DEFER 2026-12-29 09:33 auto: TUI side works with the scripted agent (resumed at L121, review done, Next = Triage c3, then Decide c5); a review by the real Claude agent was not run
