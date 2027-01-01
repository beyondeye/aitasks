---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2510_7]
issue_type: test
status: Done
labels: [task-workflow, git]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
implemented_with: claudecode/opus5_6
created_at: 2026-12-13 17:53
updated_at: 2027-01-01 12:11
completed_at: 2027-01-01 12:11
archival_id: arc_58ca88300f165ac7
---

## Context

Before the mode is switched on, one scripted run must show the pieces
work together on a real repository layout. It runs with the preview variable
set in its own scratch project, so nothing in a real project changes.

Part of t2510 (parent integration branch for child tasks). Parent task:
`aitasks/t2510_parent_integration_branch_for_child_tasks.md`.

## Shared design (read first)

The approved design for the whole feature is in the parent plan,
`aiplans/p2510_parent_integration_branch_for_child_tasks.md` (sections **Decisions**, **Design / Shape**, **Rollout**,
**Review concerns addressed**). It is the source of truth; this task implements
one slice of it. The rules every slice must respect:

- **Fields** (parent tasks only): `integration_branch`, `integration_base`,
  `integration_target` (branch names), and the workflow-written records
  `integration_intent` and `integration_landed` (`<full sha> @ YYYY-MM-DD HH:MM`).
  Children never carry them; they look the parent up.
- **One resolver**: `./.aitask-scripts/aitask_integration.sh resolve <task_id>`
  prints `NONE` or
  `INTEGRATION:<branch>|<base>|<target>|parent=<id>|worktree=<path>|cut=<yes|no>`.
  Scripts and skills never re-derive the mode.
- **Rollout gate**: until t2510_9 lands, `resolve` answers `NONE` unless
  `AIT_INTEGRATION_PREVIEW=1`, and the setters refuse. Every child lands on
  `main` on its own, so nothing here may change behaviour for a real project
  while the gate is closed. Add a test that, without the variable, a declared
  parent behaves exactly like an undeclared one.
- **Legacy mode** (task data on the code branch): integration branches are
  refused and `resolve` answers `NONE`.
- **Tasks without the declaration behave exactly as today.**

## Key files to modify

- **New** `tests/test_integration_e2e.sh` (bash, self-contained; opt into the file-backed counters if test bodies run in subshells).
- Fixes found here go to the owning child's code; if that child is already archived, fix here and record it in the plan.

## Reference files for patterns

- Parent task `aitasks/t2510_parent_integration_branch_for_child_tasks.md` — the acceptance criteria list; every item needs a named assertion.
- `tests/lib/run_tmpdir.sh`, `tests/lib/asserts.sh`, `tests/lib/test_scaffold.sh`; CLAUDE.md "Testing" (subshell counters, `/tmp` leaks).
- Archived sibling plans in `aiplans/archived/p2510/` — the verbs' real argv; copy them, do not re-derive.

## Implementation plan

1. Scratch project with a separate task-data branch, a bare origin, and base different from target (`develop` -> `main`).
2. Drive the helpers the workflow calls, in workflow order (the skill text itself is covered by render tests): declare the parent; child A shared mode (`ensure` cuts from base, commit lands on the integration branch, root HEAD never moves); child B shared mode with A archived; child C own-worktree mode merged with `--in-worktree` while the root is dirty; a follow-up child routed by `followup-route`; a manual-verification child whose automated check passes in the integration worktree and **fails on `main`** (the control); a resume of a child under a different profile keeping the header's mode.
3. Final merge: refused while a child is pending; refused with a dirty root and the parent stays in flight; then the full path — sync, verify, `final-land`, `integration_landed`, cleanup, archive — and `main` holds every child's commit only now.
4. Assert throughout: the main checkout's branch never changes; nothing reaches the target before the final merge; the parent is archived only after it.
5. One acceptance-criterion-to-assertion table in the plan's Final Implementation Notes.
6. **Session death during a landing** (deferred from t2510_5 by the user on 2026-12-28; the gap stays open only while the preview gate exists). Force it with files and signals, never with sleeps: stop the landing's git process while it writes (for example with a slow smudge filter), kill the session process and `final-land`, let another task take over the dead merge reservation, merge and release it. Then try to create a child, and let the old git process finish. Assert whether a child was admitted beside a completed landing, and whether both merges are intact. If the gap shows, pin it as a **known gap**; do not hide it. Read first: the inherited writer lock in t2542_1, if its experiments have run, and t2629, which has the same pattern in the gate ledger. Neither is a dependency.

## Verification

- `bash tests/test_integration_e2e.sh` passes; `bash tests/run_shell_test.sh tests/test_integration_e2e.sh` reports no leftovers.
- Negative controls: with the preview variable unset the same script's declared parent behaves as an ordinary parent (auto-archived with its last child).
- **Acceptance criterion — session death during a landing:** the test of implementation step 6 exists, is deterministic, and states its result (gap shown or closed). The result is in the plan's Final Implementation Notes and was sent to t2510_9 with `./ait note`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510** id=2026-12-13T16:09:06Z.46ecfe9b439c91c1fa6e35fe from=t2510 at=2026-12-13T16:09:06Z base=27f2f9e526020bd24d1b0211c34f746bd0e8f268 base_branch=main dirty=yes host=omg16
>
> | Design change requested by the user on 2026-12-13, after the t2510 plan and this
> | task's description/plan were written (advisory context for planning this task —
> | re-verify against the parent plan before acting on it).
> | 
> | The two workflow-written records `integration_intent` and `integration_landed`
> | are to be CONSOLIDATED INTO ONE frontmatter field. The parent plan
> | (aiplans/p2510_parent_integration_branch_for_child_tasks.md) and this task's
> | "Shared design" block still describe two fields and say "five fields"; treat
> | that as superseded: four fields in total (integration_branch, integration_base,
> | integration_target, plus the one record).
> | 
> | The user did not specify the field's name or encoding. One shape that keeps the
> | semantics of the plan's Final merge steps 3-4 and the Reconcile rule is a single
> | record carrying a state, e.g. `integration_landing: <intent|landed> <full sha> @
> | YYYY-MM-DD HH:MM` — "intent" written before the fast-forward, rewritten in place
> | to "landed" after it; reconcile promotes intent to landed when the target
> | contains the commit, or clears the field when it does not. That shape is a
> | suggestion from the planning session, not a decision: t2510_1 owns the field
> | and should settle name and encoding with the user.
> | 
> | For this task specifically: assertions that name integration_intent / integration_landed should assert the single record and its state instead; use whatever name t2510_1 ships (read its archived plan).

> **✉ note:t2510_6** id=2026-12-29T16:13:56Z.cda0c3e5ae341b1648f963a0 from=t2510_6 from_verified=yes at=2026-12-29T16:13:56Z base=ca91035f688cb8e630d5c268197eb4e9601782a5 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_6 (follow-up routing), for your end-to-end run. On local `main` as ca91035f6.
> | 
> | - `followup-route <task> <kind> [--blocks-origin] [--origin <id>]` answers NONE, LANDED:, LANDED_NOT_HERE: or DEFAULT:<route>|parent=|routes=|origin=. The routes are child, after_merge and standalone. After-mitigations and most kinds default to after_merge, no longer to child (user decision, 2026-12-28; row D2 of the parent plan is updated).
> | - Scenarios worth one pass in the full run: a failed manual check creates a child bug task that holds up the final merge; an after_merge follow-up is refused at an explicit pick before the landing (`NOT_AVAILABLE:`, exit 1, also with --force), and can be claimed after `final-land`; a carry-over of deferred checks waits for the parent and does not hold up the merge.
> | - `origin=` can also be `parent:<id>`: the follow-up is about the parent itself (a failed check of a task with `verifies: [<parent>]`), so the child gets no dependency.
> | - A claim now prints `PRIOR_STATUS:<status>` before `OWNED:`; parse the claim's output by prefix, not by line number.
> | - Real argv is in tests/test_integration_followup_routing.sh, tests/test_integration_start_check.sh and tests/test_integration_dependents.sh.

> **👁 note:read** id=2026-12-30T17:02:25Z.2087b2900f27840e616f6c57 by=t2510_8 at=2026-12-30T17:02:25Z mode=explicit ids=2026-12-13T16:09:06Z.46ecfe9b439c91c1fa6e35fe,2026-12-29T16:13:56Z.cda0c3e5ae341b1648f963a0

> **✉ note:t2296** id=2026-12-31T10:52:43Z.9a8fa371fe3e51a0987d76c1 from=t2296 from_verified=yes at=2026-12-31T10:52:43Z base=f3a4ab46afb319ae1c3655627e159c79bf28d597 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2296. The untracked tests/test_integration_e2e.sh in the shared working
> | tree fails the cd lint (tests/test_cd_guard_lint.sh, class "unconfined-andchain"). The
> | place is the last line of the function setup(), line 107 as of this moment:
> | 
> |     ( cd "$R" && ./.aitask-scripts/aitask_claim_id.sh --init; ./.aitask-scripts/aitask_lock.sh --init ) >/dev/null 2>&1
> | 
> | After the `;` the chain is broken: if the cd fails, `aitask_lock.sh --init` still runs,
> | in the directory the test was in before.
> | 
> | The committed tree passes the lint 92/92 at 127a9bd24, so it starts to fail on main if
> | this lands as it is.
> | 
> | A form the scanner accepts:
> | 
> |     ( cd "$R" || exit 1; ./.aitask-scripts/aitask_claim_id.sh --init; ./.aitask-scripts/aitask_lock.sh --init ) >/dev/null 2>&1
> | 
> | Check with: python3 tests/lib/cd_guard_scan.py --check tests/test_integration_e2e.sh

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T21:41:32Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T21:55:38Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2027-01-01T10:11:11Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2027-01-01T10:11:36Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ed97711e59721c72

> **✅ gate:risk_evaluated** run=2027-01-01T10:11:36Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_8/risk_evaluated_2027-01-01T10:11:36Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2027-01-01T10:12:02Z status=pass attempt=1 type=human
>
> Note: archival:arc_58ca88300f165ac7
