---
priority: low
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [doc_review, task_workflow]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 18:25
updated_at: 2026-12-07 23:46
completed_at: 2026-12-07 23:46
---

## Origin

Found in thinking_app#t629 at Step 8 (Documentation Review Procedure, review round), 2026-12-07.

## Upstream defect

- `.claude/skills/task-workflow/doc-review.md` (`## Review round`, step 6 "Stamp", and step 3's `stamp-claims` example) — writes the basis argument as `--basis <sha>:<file>...`, which reads as ONE flag taking several values. `aitask_doc_review.sh stamp` accepts exactly one value per `--basis` and treats the extras as page paths, refusing with `doc_review: stamp takes exactly one path`.

## Diagnostic context

- Following the procedure literally, `stamp <task> --review-key <k> --snapshot <sha> ... --basis <sha1>:<f1> <sha2>:<f2> ... -- <page>` failed with `doc_review: stamp takes exactly one path`; repeating the flag (`--basis <sha1>:<f1> --basis <sha2>:<f2> ...`) stamped correctly.
- The helper's own header already documents the right form: `[--basis <sha>:<path>]...` (and the same for `stamp-claims`), so only the workflow prose is wrong.
- Every rendered profile variant (`task-workflow-<profile>-/doc-review.md`) and the codex/opencode copies inherit the same wording.

## Suggested fix

Write the repeatable form in doc-review.md everywhere `--basis` appears, e.g. `--basis <sha>:<file> [--basis <sha>:<file>]...`, matching the helper header; re-render the profile variants.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T21:12:34Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T21:43:37Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T21:46:25Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:78ad7bd29e6e9852

> **✅ gate:risk_evaluated** run=2026-12-07T21:46:25Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2452/risk_evaluated_2026-12-07T21:46:25Z-risk_evaluated-a1.log`
