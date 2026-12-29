---
priority: low
priority_changed_at: 1798561170375-2d7f4a9e
priority_reasons: [edge_case, user_facing]
priority_explanation: "Rare: 3 of 30 fix tasks from failed checks, all in June 2026 and all finished within 17 days. The false block is visible in the list, and picking the task by number still works. 14 open checks could trigger it (2026-12-29)."
priority_verified_at: 2026-12-29 18:19
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-workflow]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-29 18:13
updated_at: 2026-12-29 18:19
---

## Origin

Spawned from t2510_6 during Step 8b review.

## Upstream defect

- `aitask_verification_followup.sh:262 — a failed-check follow-up of an ordinary task depends on its origin even when that origin is already bundled by ait zip-old; the resolver reads loose files only, so the new task stays blocked for good`

## Diagnostic context

Dependencies are resolved from loose task files only: active files and `aitasks/archived/`. Once `ait zip-old` has packed a completed task into a bundle, a new dependency on it can never be satisfied, and `ait ls` and the board show the dependent as blocked for good.

t2510_6 met this in two places and fixed both:

- A failed check under a parent **with an integration branch**: `followup-route` answers `origin=done:<id>`, and the script leaves the dependency out and writes "Follows t<id> (completed and archived)" into the description.
- The automatic dependency on the previous child in `aitask_create.sh`: `child_done_in_bundle` leaves it out when that child is `Done` and only in a bundle.

The ordinary route of `aitask_verification_followup.sh`, for every other task, still sets `--deps <origin>` unconditionally. It was out of scope for t2510_6, which promised unchanged behaviour for undeclared parents.

## Suggested fix

Leave the dependency out when the origin is positively `Done` and only in a bundle, and name the origin in the description as the integration route does. Keep it for active and loose archived origins. Add a case with a bundled origin and read `aitask_gate.sh deps-blocking-scan` afterwards.
