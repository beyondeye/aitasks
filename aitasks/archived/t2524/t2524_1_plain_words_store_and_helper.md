---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: []
issue_type: feature
status: Done
labels: [task_metadata, shadow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2588]
assigned_to: dario-e@beyond-eye.com
anchor: 2524
implemented_with: claudecode/opus5_5
created_at: 2026-12-17 09:51
updated_at: 2026-12-21 12:24
completed_at: 2026-12-21 12:24
archival_id: arc_1a4b45aa399f0862
---

## Context

Parent t2524 saves the shadow's `>t` plain-words task description per task,
marks it out of date when its inputs change, and shows it in the minimonitor,
the board task detail and the trails task detail without an agent running.
This child builds the store every other part reads and writes: children 2
(shadow `>t`/`>tr`), 3 (board + trails), 4 (minimonitor) and t2525 (sitrep
harvest assessment) all consume it.

The full contract was settled over several review rounds and lives in the
parent plan: `aiplans/p2524_cached_plain_words_task_description.md`, section
"Shared contract". Implement it exactly; the child plan copies it in full.

Decisions already taken (do not reopen):
- Local, git-ignored store `.aitask-plainwords/<task_id>/record.json` (bare
  id; child `<p>_<c>`), lifecycle modelled on the scratchpad store.
- Identity is the task incarnation `(task_id, created_at)`; the basis token
  carries the task id explicitly (146 of 211 child tasks share a created_at
  minute).
- Staleness is decided by code with cache-specific normalizers: task body via
  `plan_paths.task_body_text` + checkbox normalization; plan with YAML header
  dropped + checkbox normalization, everything else kept (Post-Review Changes
  and Final Implementation Notes count as changes); screen captures normalized
  (box-drawing chars removed, whitespace collapsed, checkboxes normalized).
  `relations_schema.normalize_plan` is NOT used and must stay unchanged.
- Known plan evidence (draft path / capture digest; fingerprints only, never
  plan text) is kept until a later basis accounts for it by positive
  comparison: (a) file basis, (b) existing-draft basis (same path, a gone
  draft, or any capture), (c) capture with the same digest. K holds at most one
  item per kind, the latest (an observation supersedes the record's own basis
  of that kind). No time ordering, failed lookup or user statement clears
  evidence.
- `save` refusal order: ARCHIVED, EMPTY/TOO_LARGE, BAD_TEXT (heading, fence;
  added 2026-12-17, see "Saved text layout" in the child plan), BAD_BASIS (grammar, task,
  incarnation), KEPT_NEWER (existing fresh and incoming not fresh or U
  non-empty); otherwise atomic write carrying U as observations.
- `inputs` reuses only a known draft whose file exists; otherwise with
  unreadable known evidence it prints `KNOWN_PLAN_UNAVAILABLE:<kind>`.

## Key files to create / modify

- `.aitask-scripts/lib/plain_words_store.py` (new) — record format 1,
  normalizers, basis token, known-evidence rule (one function), verbs
  `inputs`, `save`, `observe`, `show`, `prune`, and the never-raising
  `read_entry(root, task_id) -> Entry` API for TUIs. fcntl lock at
  `.aitask-plainwords/.locks/<id>.lock` (outside the store dir).
- `.aitask-scripts/aitask_plain_words.sh` (new) — `require_ait_python` +
  `exec`, like `aitask_relations.sh`.
- `.aitask-scripts/aitask_archive.sh` — `prune_plain_words` (best-effort,
  `|| true`) next to every `prune_scratchpad` call site (parent, child, both
  folded-task branches, parent-after-last-child).
- `.aitask-scripts/aitask_setup.sh` — `setup_plain_words_gitignore`, modelled
  on `setup_scratchpad_gitignore`; `.gitignore` entry `.aitask-plainwords/`.
- Allowlist touchpoints (5): `.claude/settings.local.json`,
  `.codex/rules/default.rules`, `seed/claude_settings.local.json`,
  `seed/codex_rules.default.rules`, `seed/opencode_config.seed.json`.
- `aidocs/framework/plain_words_store.md` (new) — contract, lifecycle,
  evidence rule, staleness table; pointer from
  `aidocs/framework/shadow_agent.md`.

## Reference files for patterns

- `.aitask-scripts/aitask_scratchpad_store.sh` — lifecycle lock, task_is_active,
  prune own-root check, regular-files-only removal.
- `.aitask-scripts/lib/doc_review_record.py` — Python store with fcntl lock,
  `atomic_write_text`, KEY:value output with percent-encoding.
- `.aitask-scripts/lib/plan_paths.py` `task_body_text`;
  `.aitask-scripts/lib/relations_store.py` `_find_plan` (plan lookup shape).
- `tests/test_setup_git.sh` rows for `setup_scratchpad_gitignore`;
  `tests/test_archive_scratchpad_prune.sh`; `tests/test_scratchpad_store.sh`.
- `aidocs/framework/aitasks_extension_points.md` "Adding a new helper script".

## Implementation plan

See the child plan (`aiplans/p2524/p2524_1_*.md`) for the step-by-step plan,
the full test matrix and the two inline post-phase risk mitigations
(archive_prune_failure_test, digest_coupling_pin). After implementation, the
"after" mitigation `issued_basis_token` is offered as a follow-up at Step 8d.

## Verification

- `python3 -m pytest tests/test_plain_words_store.py` (full matrix in the plan)
- `bash tests/test_archive_plain_words_prune.sh`
- `bash tests/test_setup_git.sh`
- `shellcheck .aitask-scripts/aitask_plain_words.sh .aitask-scripts/aitask_archive.sh .aitask-scripts/aitask_setup.sh`
- `./.aitask-scripts/aitask_audit_wrappers.sh audit-helper-whitelist`

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2577** id=2026-12-21T07:34:14Z.8917ba47a7d4cd3c5ac00991 from=t2577 from_verified=yes at=2026-12-21T07:34:14Z base=8def116c84557a50943c5c76f23fd48be17a60d8 base_branch=main dirty=yes host=omg16
>
> | Advisory, FYI (a claim, not an instruction).
> | 
> | t2577 deliberately left aidocs/framework/shadow_agent.md unedited. As of the moment t2577 committed (8def116c8), the file held uncommitted changes in the working tree: a paragraph near line 152 about the plain-words store, which matches your plan. A path-scoped commit of that file from t2577 would have published it under t2577's message.
> | 
> | Carry-over task t2582 (depends: [2524_1]) will repoint that file's stale `prompt_patterns.py` / `monitor/prompt_patterns.py` mentions to `lib/agent_prompt_patterns.py` once your work has landed. Nothing is needed from you beyond committing shadow_agent.md as you normally would.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-18T05:43:04Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T10:01:38Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T10:01:45Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T10:24:02Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:9dbbdaddfe1eccf9

> **✅ gate:risk_evaluated** run=2026-12-21T10:24:02Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2524_1/risk_evaluated_2026-12-21T10:24:02Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T10:25:03Z status=pass attempt=1 type=human
>
> Note: archival:arc_1a4b45aa399f0862
