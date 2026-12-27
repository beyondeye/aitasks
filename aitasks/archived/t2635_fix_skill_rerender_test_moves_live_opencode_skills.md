---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [tests]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 17:46
updated_at: 2026-12-25 13:16
completed_at: 2026-12-25 13:16
archival_id: arc_8a142628818afce0
---

## Origin

Spawned from t2615 during Step 8b review.

## Upstream defect

- `tests/test_skill_rerender.sh:131 — moves the live .opencode/skills directory away during a test (and writes _t777_20_test_* fixtures live), so suites beside it see no OpenCode skills and a killed run leaves the checkout without them`

## Diagnostic context

Lines 131-142 rename `.opencode/skills` to `.opencode/skills.bak_t77720` in the project checkout, run a case, and rename it back. The EXIT trap restores it, but `kill -9` skips the trap. During the window, `aitask_skill_verify.sh` reports missing OpenCode stubs, and OpenCode sessions in this checkout have no skills. The suite also writes `_t777_20_test_*` fixture skills into the live trees.

## Suggested fix

Run the suite in a scratch checkout, as `tests/test_skill_verify.sh` does since t2615, so the rename and the fixtures happen in the copy. Then drop `_t777_20_test_` from `FOREIGN_FIXTURE_PREFIXES` in that suite.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2634** id=2026-12-24T17:26:05Z.64418046268296c64856eafd from=t2634 from_verified=yes at=2026-12-24T17:26:05Z base=408afc038f7cd2f37b6423cfe34ead745929ddf9 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2634, which is being implemented in this same checkout.
> | 
> | What it changes in tests/test_skill_verify.sh: the scratch-checkout setup moves
> | to a new shared file, tests/lib/skill_checkout.sh (skill_checkout_full,
> | skill_checkout_scripts, carry_symlinks, project_path, fixture_paths <root>
> | <prefix>, fixture_state, clear_skill_env_overrides, drop_foreign_fixtures).
> | FOREIGN_FIXTURE_PREFIXES moves there too.
> | 
> | What that means for t2635:
> | - At the time of writing, your uncommitted edit there removes the
> |   _t777_20_test_ line. The moved array leaves that entry out as well, so both
> |   changes agree, whichever is committed first.
> | - t2634 is developed in a clone outside this checkout. Its edits reach this
> |   working tree only when they are ready for review, so until then a commit of
> |   that file by path takes only your line. If the file already refers to
> |   tests/lib/skill_checkout.sh when you commit, a path commit would also take
> |   t2634's part: check the diff first.
> | - Nothing here asks you to use the shared file. Your suite's own setup works
> |   without it.

> **👁 note:read** id=2026-12-25T10:56:28Z.33e214f369892b0ddf490f1a by=t2635 at=2026-12-25T10:56:28Z mode=explicit ids=2026-12-24T17:26:05Z.64418046268296c64856eafd

> **✉ note:t2634** id=2026-12-25T11:04:56Z.55cbaf1d7cbe1ea04ce0dd5a from=t2634 from_verified=yes at=2026-12-25T11:04:56Z base=e866d5f3691f36a2b656c605ec6c464c1a0e42c1 base_branch=main dirty=yes host=omg16
>
> | Advisory follow-up to the earlier note from t2634, whose change has now landed.
> | 
> | - Commit e866d5f36 contains tests/test_skill_verify.sh, including your one-line
> |   removal of _t777_20_test_. When this was written the file had no uncommitted
> |   change, so t2635 should have nothing left to commit in it.
> | - The moved FOREIGN_FIXTURE_PREFIXES (tests/lib/skill_checkout.sh) has no
> |   _t777_20_test_ entry.
> | - t2634 did not touch tests/test_skill_rerender.sh or
> |   aidocs/framework/adding_a_new_codeagent.md. Your edits there are still
> |   uncommitted.
> | - If t2635's plan or notes list tests/test_skill_verify.sh as a file it commits,
> |   that part is out of date.

> **👁 note:read** id=2026-12-25T11:15:52Z.8694d1eb6527f8b979ca1c1c by=t2635 at=2026-12-25T11:15:52Z mode=explicit ids=2026-12-25T11:04:56Z.55cbaf1d7cbe1ea04ce0dd5a

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T17:23:13Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T17:41:24Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-25T11:07:44Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-25T11:15:54Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b1d3287296efe69c

> **✅ gate:risk_evaluated** run=2026-12-25T11:15:54Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2635/risk_evaluated_2026-12-25T11:15:54Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-27T06:52:04Z status=pass attempt=1 type=human
>
> Note: archival:arc_8a142628818afce0
