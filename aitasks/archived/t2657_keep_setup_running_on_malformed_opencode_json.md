---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [setup, opencode]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-28 15:14
updated_at: 2026-12-28 21:48
completed_at: 2026-12-28 21:48
archival_id: arc_cdf91fefdeb04472
---

## Origin

Spawned from t2554_7 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_setup.sh:5758 — merge_opencode_settings ends the whole ait setup on a malformed opencode.json: the Python call in an unguarded assignment fails under set -e, before any message names the file`

## Diagnostic context

Found while placing the edit capture questions in `setup_code_agents`. With `opencode.json` containing only `{` and OpenCode's setup accepted, Python raises `JSONDecodeError`, the assignment `merged="$(…)"` fails and `set -e` ends the run with exit status 1. The user sees a Python traceback that does not name the file. Everything after OpenCode's setup is skipped, including `prune_retired_skills` and setup's question about committing the framework files.

t2554_7 only avoided the effect on its own questions, by asking them before OpenCode's setup. The defect itself is unchanged.

The Codex merge handles the same situation: `apply_codex_config` runs inside an `if`, and a failed merge leaves `.codex/config.toml` unchanged with a warning.

## Suggested fix

Guard the merge like the Codex one: on failure, warn with the file name, leave `opencode.json` unchanged and let setup go on. The function also writes the result with a plain `echo … > "$dest_file"`. Check whether a failed write there needs the same treatment. `tests/test_codex_edit_capture_setup.sh` has a case with a malformed `opencode.json` that can serve as a starting point; it accepts any exit status today.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T15:26:55Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T15:29:38Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T19:43:42Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T19:47:50Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d49b0a9e6c19ac1e

> **✅ gate:risk_evaluated** run=2026-12-28T19:47:50Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2657/risk_evaluated_2026-12-28T19:47:50Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T19:48:21Z status=pass attempt=1 type=human
>
> Note: archival:arc_cdf91fefdeb04472
