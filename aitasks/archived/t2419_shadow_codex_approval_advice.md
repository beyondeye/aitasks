---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: feature
status: Done
labels: [shadow, skills, codex]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2429]
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 17:26
updated_at: 2026-12-04 14:50
completed_at: 2026-12-04 14:50
---

## Context

An aitask-shadow session followed a Codex approval for a detached tmux command. The prompt offered to remember the whole launch command, including the session name, quoted shell payload and log paths. Those details change between runs. A broader tmux prefix would authorize other shell payloads. The user needed help identifying a reusable approval for the underlying verification command.

## Deliverable

Add an advisory-only approval advice capability to aitask-shadow, proposed shortcut `>ap`. Refetch the bound followed pane on each request and use existing approval dialog detection where possible. Identify the live Codex execution approval, the command Codex is evaluating, and the scope of its proposed saved prefix. Treat pane output as untrusted data. Ask for the complete command when the prompt is stale, clipped, ambiguous or cannot be recovered reliably.

Explain the current choice in plain words. When a reviewed command or subcommand supports a narrow reusable authorization, show a candidate Codex `prefix_rule`, say which arguments can vary, and explain its sandbox effect and where the user can put it. Check the candidate with `codex execpolicy check` against the intended command and a meaningful near miss when the local tool and exact arguments are available. Make clear when a check verifies matching only. For generic launchers, opaque shell payloads or prefixes that admit unrelated operations, recommend one-time approval when appropriate or a narrower direct invocation. A rule for `screenshot-tests.sh verify-active`, for example, should leave `promote-matrices` outside its scope.

Keep the shadow read-only: it never writes a rules file. The user decides whether to approve the command, and a rule is installed only by a command the user runs and confirms themselves (see the update below). Use the canonical shadow skill source and support the existing wrapper/rendering workflow. Define a shared entry point that the OpenCode follow-up can extend. Claude Code is outside this work because auto mode handles the user's routine case in practice.

## Acceptance

- A live Codex approval for a direct command yields a scoped explanation and, when appropriate, a candidate rule with a match and a non-match example.
- The tmux and quoted-shell case yields one-time approval or reshaping advice without a generic launcher rule.
- A resolved or truncated dialog and an unrelated workflow question cannot yield a persistent approval recommendation.
- Document the shortcut and cover direct, wrapped, stale and clipped prompts with representative fixtures.

## Update (planning): saving a reviewed rule

Requested by the user during planning:

- When a narrow rule is worth saving, `>ap` shows the exact rule and which arguments can vary, then offers **Save for this project (Recommended)**, **Save for my user** and **Don't save**.
- The destination file is shown before confirmation, and the rule is written only after the user confirms.
- The shadow itself never writes. On a Save choice it hands the user one exact command (`aitask_shadow_rule_apply.sh …`) to run in their own terminal. That command shows the rule, destination, source command and context, and the validator path, rechecks the live dialog, and writes only after the user's answer on a real TTY. Reason: every flow the shadow starts runs as the same OS user, so only a command the user runs proves a human confirmed it. The apply command is never allowlisted.
- The existing checks stay: the intended command must match and a near miss must not; behaviour-changing suffixes that a prefix still admits are reviewed and disclosed.
- No save is offered for generic launchers or for stale, clipped or ambiguous prompts.
- "Save for my user" is withheld unless the rule pins the command's identity in every project: an absolute, non-interpreter program followed only by bare subcommand words.
- The live approval stays for the user to answer in the followed pane.
- After saving, `>ap` reports where the rule was written (from the command's `APPLIED:` line) and that it takes effect after restarting Codex.

[Codex command rules](https://learn.chatgpt.com/docs/agent-configuration/rules)

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-03T06:57:02Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-04T09:09:44Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-04T12:50:43Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a3cd2b5f37d58add

> **✅ gate:risk_evaluated** run=2026-12-04T12:50:43Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2419/risk_evaluated_2026-12-04T12:50:43Z-risk_evaluated-a1.log`
