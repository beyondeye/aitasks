---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [documentation]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2503
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-13 10:36
updated_at: 2026-12-13 17:49
completed_at: 2026-12-13 17:49
---

## Origin

Spawned from t2503 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/archive_scan.sh:162 / .aitask-scripts/lib/task_utils.sh:3858 — archive readers disagree when a numbered .tar.zst and .tar.gz bundle coexist: search_archived_task finds a task held only in the .tar.gz bundle, while resolve_task_file, resolve_plan_file, scan_max_task_id and iter_all_archived_files never read it (and the iterators read only the first legacy archive)`

## Diagnostic context

While t2503 wrote `website/content/docs/development/architecture.md`, review found that the archive readers follow three different rules:

- `search_archived_task` (`lib/archive_scan.sh`) and `_search_numbered_then_legacy` (`lib/archive_utils.sh`) search the numbered `.tar.zst` bundle, then the `.tar.gz` bundle at the same path whether or not the `.tar.zst` one exists, then `old.tar.zst` and `old.tar.gz`.
- `iter_all_archived_files`, `scan_max_task_id` (`lib/archive_scan.sh`) and `_search_all_archives` (`lib/archive_utils.sh`) skip a `.tar.gz` bundle when a `.tar.zst` twin exists, and read only the first legacy archive that exists (`break`).
- `resolve_task_file` / `resolve_plan_file` (`lib/task_utils.sh`, Tier 3) read one numbered bundle via `_find_archive_for_task` (`.tar.zst` if present, else `.tar.gz`), then both legacy archives.

So when both formats coexist (for example after a partial migration, or a `.tar.gz` bundle restored beside a newer `.tar.zst` one), a task held only in the `.tar.gz` bundle is found by one reader and invisible to the others. `scan_max_task_id` can then under-count, which feeds the ID-counter resync. The docs now state the three rules as they are (architecture.md "lib/archive_scan.sh"; task-format.md "Archive Storage"). If the readers are unified, update both pages in the same change.

## Suggested fix

Decide one policy (most likely: read both numbered formats and both legacy archives everywhere, or guarantee at write/migration time that twins never coexist), apply it in every reader above, and add a test fixture with coexisting `.tar.zst`/`.tar.gz` bundles and both legacy archives.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T13:09:39Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T14:18:53Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T15:49:52Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:8714dca90df40007

> **✅ gate:risk_evaluated** run=2026-12-13T15:49:52Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2506/risk_evaluated_2026-12-13T15:49:52Z-risk_evaluated-a1.log`
