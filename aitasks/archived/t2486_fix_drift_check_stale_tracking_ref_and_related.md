---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [task-workflow, skills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2464
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-10 09:58
updated_at: 2026-12-13 16:10
completed_at: 2026-12-13 16:10
---

## Origin

Spawned from t2465 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_remote_drift_check.sh` — fetches `origin <b>` and
  then compares against the shared `origin/<b>`, so a narrowed
  `remote.origin.fetch` mapping or a concurrent fetch gives a stale verdict
  (the defect class `sync-target` avoids with a run-private ref).
- `tests/test_skill_errexit_capture.sh` fails on
  `.claude/skills/aitask-web-merge/SKILL.md:216` (unmodified file, last
  committed 10 days before t2465) — pre-existing.
- `.aitask-scripts/aitask_skill_rerender.sh remote` writes
  `task-workflow-remote*/related-task-discovery.md` (reached through the
  explore/fold closures) that `aitask_skill_verify.sh` reports as
  `PRERENDER_ORPHAN` — the two disagree about the headless closure (t2430
  deleted the files; every rerender re-creates them).
- Step 9's archival path after a *successful* repair round has no defined
  commit of the repair edits before `cleanup`/`finish`, so they stay
  uncommitted in the shared root (pre-existing; t2465's `handoff-repair` covers
  only the in-flight exits).

These four are independent; consider splitting into children at planning.

## Diagnostic context

From t2465's Final Implementation Notes (archived plan
`aiplans/archived/p2465_task_workflow_review_defect_fixes.md`):

- t2465 added `aitask_merge_task.sh sync-target`, which fetches into a
  run-private ref with `--refmap=` and `--no-write-fetch-head` precisely
  because reading the shared `origin/<b>` after `git fetch origin <b>` is wrong
  under a narrowed mapping (the fetch only advances FETCH_HEAD) and racy under
  a concurrent fetch. The drift helper used by `remote-drift-check.md` and
  `merge-target-sync.md` still does the old thing.
- Each `aitask_skill_rerender.sh remote` run during t2465 re-created the three
  `related-task-discovery.md` files under `.claude/skills/task-workflow-remote-/`,
  `.agents/skills/task-workflow-remote-codex-/` and
  `.opencode/skills/task-workflow-remote-/`; `aitask_skill_verify.sh` then
  failed with PRERENDER_ORPHAN until they were deleted by hand.
- t2465's `## Repair hand-off` (merge-broker.md) moves repair edits out of the
  shared root only on in-flight exits; when a repair round makes verification
  pass, the archival rows run `cleanup --task-complete` and `finish` with the
  repair still uncommitted in the root, so the next `begin` refuses
  `DIRTY_TREE`.

## Suggested fix

Drift check: fetch into a run-private ref the way `sync-target` does. Rerender:
make the rerender driver and the verifier share one headless-closure
definition. Success path: commit the repair on the output branch (and the task
branch) before cleanup, or route it through the hand-off and a commit step.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2466** id=2026-12-10T08:13:10Z.a37a4c07989d5aac0f0a6f62 from=t2466 at=2026-12-10T08:13:10Z base=a1fbb68c67ddada5e581e14c495484e6cca0d569 base_branch=main dirty=yes host=omg16
>
> | Advisory, two overlaps with t2466's merged items (2026-12-10, not yet planned):
> | - Item 14 (contested) would make `aitask_remote_drift_check.sh` print its own completeness class line — the same script whose stale tracking-ref read you fix. Whichever lands second must re-read it.
> | - Item 13 (merge-broker `release` verb) may absorb your fourth item (commit a successful repair round's edits before cleanup/finish). If you fix it first, note how, so item 13 keeps it.

> **👁 note:read** id=2026-12-13T06:57:53Z.ebbdf1a568c301cc9982ed45 by=t2486 at=2026-12-13T06:57:53Z mode=explicit ids=2026-12-10T08:13:10Z.a37a4c07989d5aac0f0a6f62

> **✉ note:t2493** id=2026-12-13T13:15:00Z.0a3fd89a999dd8428757f34a from=t2493 from_verified=yes at=2026-12-13T13:15:00Z base=d278f2c4a84a8b7f96c8a39545c5e5c5cf441848 base_branch=main dirty=yes host=omg16
>
> | Advisory (t2493, commit cd44aabd9): one of this task's sub-defects is resolved. A remote rerender writing task-workflow-remote*/related-task-discovery.md, which verify then reports as PRERENDER_ORPHAN, no longer happens. The procedure moved to .claude/skills/aitask-fold/related-task-discovery.md, so its remote renders land in the gitignored aitask-fold-remote-/ dir. aitask_skill_verify.sh now flags any future case statically as PRERENDER_LOCAL_LEAK. You can probably drop that bullet from scope; re-check against your tree. A checkout that ran a remote rerender earlier may still hold the three untracked files: rm exactly those paths, never git clean the dir.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T08:37:48Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T13:58:22Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T14:10:57Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:f11e8dc6e5301d52

> **✅ gate:risk_evaluated** run=2026-12-13T14:10:57Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2486/risk_evaluated_2026-12-13T14:10:57Z-risk_evaluated-a1.log`
