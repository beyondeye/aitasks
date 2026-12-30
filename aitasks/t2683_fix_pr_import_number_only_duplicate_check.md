---
priority: medium-low
priority_changed_at: 1798644177025-60bd111f
priority_reasons: [correctness_risk]
priority_explanation: "Outside contributors are expected, so this will come up more often."
priority_verified_at: 2026-12-30 17:22
effort: low
depends: [t2403_2]
issue_type: bug
status: Ready
labels: [contribution, git-integration]
gates: [risk_evaluated]
anchor: 2258
followup_kind: upstream_defect
created_at: 2026-12-29 15:45
updated_at: 2026-12-30 17:22
---

## Origin

Found while planning t2403 (contribution-import defects). Kept separate because it reads a
different field.

## Upstream defect

- `.aitask-scripts/aitask_pr_import.sh:695` (`check_duplicate_pr_import`) — greps `pull_request:`
  for the pull-request number at the end of the URL. The same number in another repository counts
  as a duplicate, and `--skip-duplicates` then skips a pull request that was never imported. Tasks
  packed into archive bundles are not searched, so an old import is missed.

Callers: `import_single_pr` (837) and the interactive import (1040). Both check before the fetch.

## Suggested fix

t2403_2 adds a shared lookup for issues that matches host, repository and number, reads active
tasks, drafts, loose archived tasks and bundles, and answers `IMPORTED` / `NOT_IMPORTED` /
`UNVERIFIED`. Extend it to `pull_request:` (`/pull/`, `/merge_requests/`, `/pull-requests/`),
check after the fetch with the fetched URL, and use the same `UNVERIFIED` rules as the issue
importer.

## Verification

Tests for a same-number pull request in another repository, a bundled task, a draft and an
unreadable bundle, each with a control on the old code.
