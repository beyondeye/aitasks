---
priority: medium
effort: medium
depends: []
issue_type: refactor
status: Ready
labels: [task-workflow, skills]
gates: [risk_evaluated]
anchor: 2464
created_at: 2026-12-10 10:09
updated_at: 2026-12-10 10:09
---

## Goal

Move the mechanical parts of `risk-mitigation-followup.md` Parts 2 and 3
(Step 7 "before" creation, Step 8d "after" creation; ~260 lines) into a helper,
e.g. `.aitask-scripts/aitask_risk_mitigation.sh`. Estimated saving ~180
procedure lines.

## What moves

- Parse `### Planned mitigations`; partition `before`/`after` lines into
  to_create / witnessed (with landed vs unfinished) / stale witness /
  `dropped(t<old>)`.
- Adoption probe: exact `t<id>_<name>` stem match plus the `## Origin`
  provenance prefix with its trailing comma.
- Write the `created: t<id>` witness (append, or replace in place for a
  re-create) and commit it per item via `aitask_task_commit.sh`.
- Converge `depends:` and `risk_mitigation_tasks` (read-modify-write, add
  missing, subtract dropped, skip when unchanged) and the plan's
  `→ mitigation:` links.
- Return `risk_before_blocking`.

## What stays in prose

The stale-witness question, the multi-match adoption question, and writing
each mitigation's Goal text. Task creation itself can stay with the Batch
Task Creation Procedure; the helper reports what to create and records the id
afterwards.

## Verification

Fixture plans covering: fresh, interrupted after create before witness
(adoption), stale witness re-create and drop, fully converged re-entry (no
commit), landed vs unfinished witnesses.
