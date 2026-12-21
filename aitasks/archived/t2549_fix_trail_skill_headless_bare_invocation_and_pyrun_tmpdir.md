---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [trails, claudeskills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2540
followup_kind: upstream_defect
implemented_with: codex/gpt6_2_sol
created_at: 2026-12-16 08:49
updated_at: 2026-12-21 11:45
completed_at: 2026-12-21 11:45
archival_id: arc_d545d01a243f0328
---

## Origin

Spawned from t2540 during Step 8b review.

## Upstream defect

- `.claude/skills/aitask-trail/SKILL.md.j2:360 — the "Bare invocation" bullet of Step 2a asks "What should this trail cover?" with AskUserQuestion under the headless (remote) profile too; only the task-id bullet was made headless-safe here`
- `tests/run_all_python_tests.sh — a full-suite run's private TMPDIR (/tmp/ait_pyrun__*) disappeared mid-run on 2026-12-15, failing every later test with FileNotFoundError; cause not established (possibly a concurrent guarded run reclaiming it via tests/lib/tmpdir_guard.sh)`

## Diagnostic context

t2540 made the task-id bullet of `/aitask-trail` Step 2a self-contained for the
headless profile after review found it fell through to the attended questions
(no questions, scope fixed to task only, never show/refresh; pinned by
`tests/test_trail_skill_contract.sh`, which asserts zero AskUserQuestion in that
bullet for the remote golden). The neighbouring "Bare invocation" bullet was out
of scope and still renders an AskUserQuestion under `remote`, so a headless bare
`/aitask-trail` can still stall at its first question.

While verifying t2540, `bash tests/run_all_python_tests.sh` failed thousands of
tests across unrelated modules: every failure was a `FileNotFoundError` under the
run's own `/tmp/ait_pyrun__zqkUgQ/`, i.e. the private TMPDIR vanished partway
through. A re-run completed normally (14,891 passed; 9 load-sensitive failures
that pass alone). Other agent sessions were running tests on the same machine at
the time.

## Suggested fix

1. Give the bare-invocation bullet a headless branch with a deterministic
   outcome (e.g. stop with a message that a headless create needs a task id or
   `--topics`), and extend the remote contract check to the whole of Step 2a.
2. Find what removes a live `ait_pyrun__*` directory: check whether the
   `tmpdir_guard.sh` reclaim of "provably unused" guard dirs can match a dir
   that a running suite still uses, and add a negative control for it.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-18T10:52:34Z status=pass attempt=1 type=human
>
> Note: approval:91a798e6f2834f9d90377180e09a3835:b2956c2b19c19a44

> **✅ gate:review_requested** run=2026-12-18T11:02:25Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T09:08:44Z status=pass attempt=1 type=human
>
> Note: approval:9dc180716dc544e784a1aca9650d0525:6e4c11138b4fa0d7

> **🔄 gate:risk_evaluated** run=2026-12-21T09:44:55Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d2a2679f50cb127f

> **✅ gate:risk_evaluated** run=2026-12-21T09:44:55Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2549/risk_evaluated_2026-12-21T09:44:55Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T09:45:43Z status=pass attempt=1 type=human
>
> Note: archival:arc_d545d01a243f0328
