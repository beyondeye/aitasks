---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: enhancement
status: Done
labels: [setup, codeagent]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-28 11:15
updated_at: 2026-12-28 15:14
completed_at: 2026-12-28 15:14
archival_id: arc_4aa55d0ebbf84318
---

## Goal

Let users enable edit capture for Claude Code, Codex, both or neither during one interactive `ait setup` run. A Yes should install that agent's project hook immediately, without a second setup command.

## Context

After t2554_5 (093605367), full setup asks only about Claude Code. It can mention the Codex command after a Claude install, but a Codex-only user can miss it. In `.aitask-scripts/aitask_setup.sh`, `offer_edit_capture` runs before `setup_codex_agent` can create the project config. The shared `setup_edit_capture` helper already accepts both agents.

## Acceptance criteria

- Group the questions in one edit capture section once the relevant project configurations are ready, including on a fresh setup. Keep the session hook question separate.
- Offer each eligible agent independently, defaulting to No. Declining Claude Code must still allow Codex. Explain what is recorded, where it stays and the project-wide effect before consent.
- Use the same status check and full-setup installation flow for both agents. Include accepted changes in setup's usual end-of-run commit review. Keep existing install, status and removal flags working.
- Explain before the Codex question that each user will need to review the hook at the next project launch, including framework launches. Report installation accurately. Codex controls trust and recording only starts after acceptance. Monitor detection belongs to t2653.
- Skip already installed hooks. Respect disabled hooks, skipped agent setup, unsafe settings and existing user configuration. A failure for one agent must leave the other choice available. Non-interactive full setup must never opt anyone in.

## Verification

Extend `tests/test_edit_capture_setup.sh` and `tests/test_codex_edit_capture_setup.sh` to exercise the actual prompt order, all four answer combinations, missing or unavailable agents, reruns, non-interactive setup and the Codex trust warning. Verify only selected project settings change and the standalone commands still round-trip. Update setup help and `website/content/docs/commands/setup-install.md` and `website/content/docs/commands/who-edits.md` to match.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2554_6** id=2026-12-28T09:22:54Z.c3268a9ff49e621f0ac434ec from=t2554_6 at=2026-12-28T09:22:54Z base=3802b1f56738e57730cfb12d19e9342c9469b70e base_branch=main dirty=yes host=omg16
>
> | Early check of the live collection. Edit capture for Claude Code was turned on in this repository on 2026-12-28 (commit 3802b1f56), and no real edit had been recorded when this note was written. Your session is probably the first that starts with the hook.
> | 
> | After the first Edit or Write of a tracked file in this checkout, run `./ait who-edits -- <path>`. The edit should be listed under "Observed edits" with your task. If you work in your own worktree, no row is expected there, because only shared checkouts are recorded.
> | 
> | If the row is missing or names another task, tell the user and look for the cause before more data is collected. Useful first checks: `./ait setup --edit-capture-status`, whether the session started after the commit, and whether the edit went through Edit or Write and not through the shell.
> | 
> | t2554_6 now waits for this task and checks the collected data as a whole.

> **👁 note:read** id=2026-12-28T09:37:46Z.b76e14367f2a1d32925157f6 by=t2554_7 at=2026-12-28T09:37:46Z mode=explicit ids=2026-12-28T09:22:54Z.c3268a9ff49e621f0ac434ec

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T10:11:41Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T10:29:48Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T13:12:02Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T13:14:54Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:5a0480937b83b7df

> **✅ gate:risk_evaluated** run=2026-12-28T13:14:54Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2554_7/risk_evaluated_2026-12-28T13:14:54Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T13:15:40Z status=pass attempt=1 type=human
>
> Note: archival:arc_4aa55d0ebbf84318
