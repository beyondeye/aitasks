---
priority: medium
effort: low
depends: []
issue_type: bug
status: Folded
labels: [testing, shell]
gates: [risk_evaluated]
folded_into: 2596
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-28 21:47
updated_at: 2026-12-28 22:58
---

## Origin

Spawned from t2657 during Step 8b review.

## Upstream defect

- `tests/test_atomic_task_file_writes.sh:603 — calls "aitask_projects.sh remove" without --force and without redirecting stdin, so the test waits forever when stdin is an open pipe or socket`

## Diagnostic context

`remove` asks "Remove 'alpha' from registry? [y/N]" and reads the answer from stdin. The test hides the question by sending its output to `/dev/null`. When an agent started the test in the background, stdin was an open socket, and the test hung until it was stopped. With `</dev/null` it finishes in about 5 seconds.

Read in the code, not tested: with an empty stdin the answer counts as "no", so `remove` aborts and the registry is not rewritten. The next assertion, "an existing registry's mode survives a rewrite", then passes without any rewrite.

## Suggested fix

Call `remove alpha --force`, as `tests/test_projects_cmd.sh:159` does, and assert that `alpha` is gone from the registry, so that the mode check follows a real rewrite.
