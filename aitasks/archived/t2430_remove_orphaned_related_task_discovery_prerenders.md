---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [task_workflow, skills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2388
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-05 22:16
updated_at: 2026-12-07 10:14
completed_at: 2026-12-07 10:14
---

## Origin

Spawned from t2388 during Step 8b review.

## Upstream defect

- `.claude/skills/task-workflow-remote-/related-task-discovery.md:1 — orphaned headless prerender (also in .agents/skills/task-workflow-remote-codex-/ and .opencode/skills/task-workflow-remote-/): nothing in the remote closure has referenced it since t777_14, walk-verify cannot see orphans, and the release manifest ships every committed file in those dirs`

## Diagnostic context

t2388 made the Step 8 documentation review opt-in, which took `doc-review.md` out of the `remote` profile's render closure. To find files that were left behind, it compared `git ls-files` of every dir in `ait_headless_prerender_dirs` (`.aitask-scripts/lib/headless_prerenders.sh`) against the `walk_closure` targets of `aitask-pickrem` / `aitask-pickweb` (`SKILL.md.j2`) for claude/codex/opencode under `aitasks/metadata/profiles/remote.yaml`. The result had no missing files and six orphans. Three were the `doc-review.md` copies t2388 removed. The other three are `related-task-discovery.md` in the three `task-workflow-remote-` trees. Nothing in the source `.claude/skills/task-workflow/` references `related-task-discovery.md`, and `git grep` at HEAD finds no reference in the remote prerender dirs. It was last committed in bef1f819d (t777_14).

Two gaps compound it:
- `skill_template.py walk-verify` (run by `aitask_skill_verify.sh`) checks only that closure targets match their fresh render. It never flags committed files outside the closure.
- `aitask_skill_rerender.sh` overwrites per file and never deletes, so a closure that shrinks always leaves its old files on disk.

## Suggested fix

Remove the three orphaned `related-task-discovery.md` prerenders, after confirming no consumer still reads them. Consider adding an orphan check to `aitask_skill_verify.sh`: tracked files in the headless prerender dirs that are not walk-closure targets should fail. Then a closure that shrinks can no longer ship stale files silently.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-06T15:44:02Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T07:13:51Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T08:14:27Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ba138b7754529784

> **✅ gate:risk_evaluated** run=2026-12-07T08:14:27Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2430/risk_evaluated_2026-12-07T08:14:27Z-risk_evaluated-a1.log`
