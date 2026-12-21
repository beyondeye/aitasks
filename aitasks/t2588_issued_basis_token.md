---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [task_metadata, shadow]
gates: [risk_evaluated]
anchor: 2524
followup_kind: risk_mitigation
created_at: 2026-12-21 12:21
updated_at: 2026-12-21 12:21
---

## Origin

Risk-mitigation ("after") follow-up for t2524_1, created at Step 8d after implementation landed.

## Risk addressed

shadow ignoring `inputs` (goal-achievement)

- **Text not written from `inputs`.** Only the skill text (t2524_2) makes a
  producer write from the `inputs` output. A non-matching basis saves as stale
  or is refused, so the residual is text quality, not a wrong verdict.
  - severity: low
  - → mitigation: issued_basis_token

## Goal

Narrowed guarantee for the plain-words store
(`.aitask-scripts/lib/plain_words_store.py`, contract in
`aidocs/framework/plain_words_store.md`): `save` would accept only a basis
token the helper itself issued from `inputs` for this task incarnation. That
proves an `inputs` call preceded the save; it never proves the text was
composed from that call's output.

Acceptance starts by weighing what an issued-token state would cost (it is
new per-task state the store would have to keep, expire and lock, next to a
basis token that today is a pure function of the evidence) against that
narrower benefit. Closing with that analysis and no code is an accepted
outcome.
