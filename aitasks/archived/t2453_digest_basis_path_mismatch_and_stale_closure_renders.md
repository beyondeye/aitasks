---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [doc_review, task_workflow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2452
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 23:45
updated_at: 2026-12-09 12:01
completed_at: 2026-12-09 12:01
---

## Origin

Spawned from t2452 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/doc_review_record.py:653` — `cmd_digest` hashes any path through `file_state(path)` with no `safe_path` check, so it accepts absolute paths and `..` segments. `parse_basis` (`:463`) runs `--basis <sha>:<path>` through `safe_path` (`:105`), which refuses those same paths as `invalid_basis`. `digest` therefore hands out a hash for a path that `stamp` / `stamp-claims` then reject.
- `.aitask-scripts/aitask_skill_render.sh` — closure rendering never removes a procedure file that has dropped out of a profile's closure. `.claude/skills/task-workflow-default-/doc-review.md`, `.agents/skills/task-workflow-default-codex-/doc-review.md` and `.opencode/skills/task-workflow-default-/doc-review.md` have been stale since t2388 made the documentation review opt-in (`doc_review` absent in `default`). They still carry the pre-t2452 `--basis <sha>:<file>...` wording, and re-rendering does not touch or remove them.

## Diagnostic context

- t2452 fixed the `--basis` wording in `.claude/skills/task-workflow/doc-review.md`. Plan review confirmed that `digest` accepts an absolute path which `--basis` refuses. t2452 worked around this in prose only, by telling reviewers to give `digest` repo-relative paths.
- Re-rendering through `aitask_skill_render.sh aitask-pick --profile default --agent <a>` left the three `default` `doc-review.md` copies untouched (dated 2026-11-29). Nothing in the `default` variant trees references `doc-review.md`, so they are orphans, but an agent grepping the tree still finds the stale instructions.

## Suggested fix

- `digest`: validate each path with `safe_path` and print `DIGEST_FAILED:invalid_path|<path>` for one it would not accept as a basis. Add a case to `tests/test_doc_review_record.sh`. The step-3 prose sentence in doc-review.md can then be shortened.
- Renderer: after writing a closure, prune rendered files in that variant directory that are no longer in the closure. Scope the prune to the variant dir (the `*-` suffixed trees are gitignored renders), and test it with a profile whose closure shrinks.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-09T08:42:46Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-09T10:00:08Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-09T10:01:10Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:45f343dc4828a9ce

> **✅ gate:risk_evaluated** run=2026-12-09T10:01:10Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2453/risk_evaluated_2026-12-09T10:01:10Z-risk_evaluated-a1.log`
