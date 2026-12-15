---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: []
issue_type: feature
status: Done
labels: [task-workflow, git]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
implemented_with: claudecode/opus5_5
created_at: 2026-12-13 17:53
updated_at: 2026-12-15 12:15
completed_at: 2026-12-15 12:15
---

## Context

A parent task that owns an integration branch declares it in its own
frontmatter. `aitask_update.sh` rewrites frontmatter from a fixed positional
list (`write_task_file`, about line 706) and silently drops any key it does not
model, and `aitask_create.sh` has three serializers, so the five fields must be
modeled everywhere before anything else can rely on them. This child adds the
fields and nothing that uses them.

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

- `.aitask-scripts/aitask_update.sh` — `BATCH_*` / `CURRENT_*` variables, `parse_args`, reset and parse cases, `write_task_file` (positional args + echo), save/restore in `handle_child_task_completion`, all three `write_task_file` calls, `has_update`, batch processing, validation. Flags `--integration-branch`, `--integration-base`, `--integration-target` (gated); `--integration-intent` / `--integration-landed` exist for the workflow helper only and are not documented as user setters.
- `.aitask-scripts/aitask_create.sh` — `create_child_task_file`, `create_draft_file`, `create_task_file`; the three branch flags are parent-only: rejected with `--parent`, with `xdeprepo`, and in legacy mode.
- `.aitask-scripts/lib/task_utils.sh` — a record canonicalizer for the two `<sha> @ <timestamp>` fields, next to `premise_baseline_canonical` (about line 4245); reuse its shape.
- `.aitask-scripts/aitask_fold_mark.sh` — scalar no-op comment.
- `.aitask-scripts/board/aitask_merge.py` — `_BASE_AWARE_FIELDS` (about line 239).
- `.aitask-scripts/board/board_detail_screen.py` — read-only detail rows (pattern: the "Plan approved" row, about line 1849).
- `seed/` agent-instructions seed + regenerated `AGENTS.md` / `.codex` / `.opencode` mirrors (guarded by `tests/test_agent_instructions.sh`), `CLAUDE.md` frontmatter block, `aidocs/framework/aitasks_extension_points.md` worked example.

## Reference files for patterns

- `aidocs/framework/aitasks_extension_points.md` lines 8-290 — the checklist and the `plan_approved_at` / `premise_baseline` worked examples. Follow `premise_baseline` site by site.
- Tests to mirror: `tests/test_premise_baseline_field.sh`, `tests/test_plan_approved_at_roundtrip.sh`, `tests/test_premise_baseline_board_roundtrip.py`, `tests/test_aitask_merge.py`.

## Implementation plan

1. **Pre-phase `[frontmatter_roundtrip_all_writers]` (risk mitigation, do first).** Write `tests/test_integration_fields_roundtrip.sh` (+ a Python test for board save and `aitask_merge.py`). It drives every writer — `aitask_update.sh` batch edits, the `handle_child_task_completion` rewrite, the parent rewrite done by child creation and by child archival, all three `aitask_create.sh` serializers, board save, frontmatter merge — over a parent carrying all five fields, and asserts each survives byte-for-byte. It fails before the fields are modeled; that red run is the control.
2. Model the five fields in `aitask_update.sh` at every site listed under Key files.
3. Validation: the three branch fields use the existing branch rule (`^[A-Za-z0-9._/-]+$` + `git check-ref-format --branch`); the two records use the new canonicalizer. Add a test that a well-formed record is accepted and that the branch rule would have rejected it (so the two validators can never be swapped).
4. Setter gate: without `AIT_INTEGRATION_PREVIEW=1` the three branch flags refuse with "integration branches are not enabled yet". In legacy mode they refuse with the legacy explanation regardless of the variable. Detect legacy mode the way `aitask_init_data.sh` reports `LEGACY_MODE`.
5. `aitask_create.sh`: serializers + parent-only rejection (`--parent`, `xdeprepo`).
6. Fold comment, merge field class, board detail rows.
7. Seed + mirrors, `CLAUDE.md` frontmatter block, extension-points worked example. Do **not** touch `website/` — t2510_10 owns the docs, and the current-state-only rule forbids documenting a gated feature.

## Verification

- `bash tests/test_integration_fields_roundtrip.sh` and the new Python test pass; the step-1 red run was observed first.
- `bash tests/test_premise_baseline_field.sh`, `bash tests/test_plan_approved_at_roundtrip.sh`, `bash tests/test_agent_instructions.sh` still pass.
- `shellcheck .aitask-scripts/aitask_update.sh .aitask-scripts/aitask_create.sh`.
- `bash tests/run_all_python_tests.sh --test-dir tests` — read only the last line.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510** id=2026-12-13T16:08:54Z.568874dc934f3799de72894a from=t2510 at=2026-12-13T16:08:54Z base=27f2f9e526020bd24d1b0211c34f746bd0e8f268 base_branch=main dirty=yes host=omg16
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
> | For this task specifically: model ONE record field instead of two (validator, serializers, merge class, board row, seed/CLAUDE.md text); the round-trip test covers four fields; the record validator must accept both states and still be distinct from the branch-name rule. No setter flag for it, as before.

> **👁 note:read** id=2026-12-13T16:16:01Z.a58ad4a34a18874b482c4368 by=t2510_1 at=2026-12-13T16:16:01Z mode=explicit ids=2026-12-13T16:08:54Z.568874dc934f3799de72894a

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-14T09:22:22Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-14T16:07:57Z status=pass attempt=1 type=human

> **✅ gate:merge_approved** run=2026-12-15T07:09:00Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-15T10:13:06Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:f6683bfa59254dfc

> **✅ gate:risk_evaluated** run=2026-12-15T10:13:06Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_1/risk_evaluated_2026-12-15T10:13:06Z-risk_evaluated-a1.log`
