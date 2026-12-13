---
Task: t2510_1_integration_frontmatter_fields.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_1 — integration frontmatter fields

## Context

A parent task that owns an integration branch declares it in its own
frontmatter. `aitask_update.sh` rewrites frontmatter from a fixed positional
list (`write_task_file`, about line 706) and silently drops any key it does not
model, and `aitask_create.sh` has three serializers, so the five fields must be
modeled everywhere before anything else can rely on them. This child adds the
fields and nothing that uses them.

Design source of truth: `aiplans/p2510_parent_integration_branch_for_child_tasks.md`. Line numbers below were read on
2026-12-13 and will have drifted — locate by name.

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

## Files

- `.aitask-scripts/aitask_update.sh` — `BATCH_*` / `CURRENT_*` variables, `parse_args`, reset and parse cases, `write_task_file` (positional args + echo), save/restore in `handle_child_task_completion`, all three `write_task_file` calls, `has_update`, batch processing, validation. Flags `--integration-branch`, `--integration-base`, `--integration-target` (gated); `--integration-intent` / `--integration-landed` exist for the workflow helper only and are not documented as user setters.
- `.aitask-scripts/aitask_create.sh` — `create_child_task_file`, `create_draft_file`, `create_task_file`; the three branch flags are parent-only: rejected with `--parent`, with `xdeprepo`, and in legacy mode.
- `.aitask-scripts/lib/task_utils.sh` — a record canonicalizer for the two `<sha> @ <timestamp>` fields, next to `premise_baseline_canonical` (about line 4245); reuse its shape.
- `.aitask-scripts/aitask_fold_mark.sh` — scalar no-op comment.
- `.aitask-scripts/board/aitask_merge.py` — `_BASE_AWARE_FIELDS` (about line 239).
- `.aitask-scripts/board/board_detail_screen.py` — read-only detail rows (pattern: the "Plan approved" row, about line 1849).
- `seed/` agent-instructions seed + regenerated `AGENTS.md` / `.codex` / `.opencode` mirrors (guarded by `tests/test_agent_instructions.sh`), `CLAUDE.md` frontmatter block, `aidocs/framework/aitasks_extension_points.md` worked example.

## Reference

- `aidocs/framework/aitasks_extension_points.md` lines 8-290 — the checklist and the `plan_approved_at` / `premise_baseline` worked examples. Follow `premise_baseline` site by site.
- Tests to mirror: `tests/test_premise_baseline_field.sh`, `tests/test_plan_approved_at_roundtrip.sh`, `tests/test_premise_baseline_board_roundtrip.py`, `tests/test_aitask_merge.py`.

## Steps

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

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_1)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_1`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
