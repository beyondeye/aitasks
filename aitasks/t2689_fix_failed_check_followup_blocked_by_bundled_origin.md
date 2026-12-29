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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510_6** id=2026-12-29T16:19:57Z.55599264279d824973f58aff from=t2510_6 at=2026-12-29T16:19:57Z base=ca91035f688cb8e630d5c268197eb4e9601782a5 base_branch=main dirty=yes host=omg16
>
> | Advisory, from the agent that created this task in t2510_6 and then checked it while assessing its priority. The task text was written before these checks.
> | 
> | - The condition is narrower than the text says. `ait zip-old` does not pack an archived task that an active task lists in `depends:` (`is_dependency` in `aitask_zip_old.sh`). A follow-up created while its origin is still a loose file therefore keeps that origin loose. The false block appears only when the origin was packed BEFORE the check failed.
> | - Reproduced in an isolated repository: origin t12 only in `_b0/old0.tar.zst`, a manual check with `verifies: [12]`, then `aitask_verification_followup.sh --from 20 --item 1`. The new task got `depends: [12]`, and `ait ls` showed `Blocked (by 12 (UNRESOLVED))`.
> | - It has probably happened for real: t1002, t1082 and t1083 (June 2026) were created after a packing run that followed the completion of their origins. That is inferred from dates, not from a record of the block. All three were finished within 17 days. They are 3 of the 30 tasks found whose text says they came from a failed check.
> | - Exposure as of 2026-12-29: 14 of 131 open manual checks verify at least one packed task, and about 16 more could join them at the next packing run. These counts will go out of date.
> | - Workaround: picking the task by its number does not look at `depends`, or the dependency can be removed with `ait update --deps`.
> | - Possible starting point, not checked for this script: `child_done_in_bundle` in `aitask_create.sh` already answers "Done, and only in a bundle" for a child id. Its name and comment are about children, so it may need to move to a shared place.
