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

Stop making the agent classify helper output by hand. Estimated saving ~60
procedure lines across `resource-admission.md` (the fenced classifier block
added in t2465), `remote-drift-check.md` `## Classifying a helper run`, and the
crash-survey counting block in `crash-recovery.md`.

## Approach

- `aitask_resource_admission.sh` and `aitask_remote_drift_check.sh` print a
  final class line (e.g. `ADMISSION_CLASS:admit|refuse|error|infra`) computed
  from their own emitted lines and exit status. The procedure rule becomes:
  missing or malformed class line → incomplete. Keep the existing VERDICT/
  REASON lines for compatibility.
- A survey helper (or `aitask_crash_survey.sh`) prints `COUNTS:…` /
  `COUNTS:unknown`, the first 20 rows and an "… and N more" line, using
  `--untracked-files=all`.
- Delete the fenced classifier and its extraction test in
  `tests/test_resource_admission.sh`, replacing it with direct tests of the
  class line (same fixture table: admit+refused, duplicate VERDICT, DETAIL only,
  rc 137, etc.).

## Verification

Same fixture table as t2465's classifier tests, run against the scripts; a
killed helper (no class line) must still read as incomplete in the procedure.
