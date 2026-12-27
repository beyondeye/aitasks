---
priority: medium-low
priority_changed_at: 1798354900802-52df5959
priority_reasons: [edge_case, cleanup]
priority_explanation: "Occasional false failure in the full test run; the tested code is right and the real feature is not affected, but each one costs a check and a rerun."
priority_verified_at: 2026-12-27 09:01
effort: low
depends: []
issue_type: bug
status: Folded
labels: [test_infrastructure, testing]
gates: [risk_evaluated]
folded_into: 2457
anchor: 2584
followup_kind: upstream_defect
created_at: 2026-12-25 13:04
updated_at: 2026-12-27 09:02
---

## Origin

Spawned from t2584_3 during Step 8b review.

## Upstream defect

- `tests/test_repick_context.py:807 — a test can fail with store_in_repo when a .git entry briefly exists in the suite's shared temp directory or a parent of it (seen once in two full runs with 10 workers; passes alone 4 of 4; what creates the entry was not found)`

## Diagnostic context

- The failure was `PrepareContextTests::test_stalled_build_publishes_capture_then_discards`: expected `(True, "capture")`, got `(False, "store_in_repo")`.
- `.aitask-scripts/lib/repick_context.py` (near line 229) walks from the store's real path up to `/` and returns `store_in_repo` when any ancestor holds a `.git` entry. That refusal is correct for the product.
- The fixture's store appears to live under the suite's shared `TMPDIR`, so another test or process that briefly creates a `.git` in that directory or in `/tmp` would trigger the refusal. This is inferred from the code: the `.git` entry itself was not observed.
- One full run passed with 6 workers; the failing one used 10. The new tests of t2584_3 were checked with inotify and create no such entry.

## Suggested fix

Find the test that creates `.git` directly in the shared temp root (an inotify watch on `$TMPDIR` and `/tmp` during a full run shows it) and give it its own directory. Do not weaken the `store_in_repo` check.
