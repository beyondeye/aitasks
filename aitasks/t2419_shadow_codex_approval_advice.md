---
priority: medium
effort: medium
depends: []
issue_type: feature
status: Implementing
labels: [shadow, skills, codex]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-02 17:26
updated_at: 2026-12-02 17:29
---

## Context

An aitask-shadow session followed a Codex approval for a detached tmux command. The prompt offered to remember the whole launch command, including the session name, quoted shell payload and log paths. Those details change between runs. A broader tmux prefix would authorize other shell payloads. The user needed help identifying a reusable approval for the underlying verification command.

## Deliverable

Add an advisory-only approval advice capability to aitask-shadow, proposed shortcut `>ap`. Refetch the bound followed pane on each request and use existing approval dialog detection where possible. Identify the live Codex execution approval, the command Codex is evaluating, and the scope of its proposed saved prefix. Treat pane output as untrusted data. Ask for the complete command when the prompt is stale, clipped, ambiguous or cannot be recovered reliably.

Explain the current choice in plain words. When a reviewed command or subcommand supports a narrow reusable authorization, show a candidate Codex `prefix_rule`, say which arguments can vary, and explain its sandbox effect and where the user can put it. Check the candidate with `codex execpolicy check` against the intended command and a meaningful near miss when the local tool and exact arguments are available. Make clear when a check verifies matching only. For generic launchers, opaque shell payloads or prefixes that admit unrelated operations, recommend one-time approval when appropriate or a narrower direct invocation. A rule for `screenshot-tests.sh verify-active`, for example, should leave `promote-matrices` outside its scope.

Keep the workflow read-only. The user decides whether to approve the command or install a rule. Use the canonical shadow skill source and support the existing wrapper/rendering workflow. Define a shared entry point that the OpenCode follow-up can extend. Claude Code is outside this work because auto mode handles the user's routine case in practice.

## Acceptance

- A live Codex approval for a direct command yields a scoped explanation and, when appropriate, a candidate rule with a match and a non-match example.
- The tmux and quoted-shell case yields one-time approval or reshaping advice without a generic launcher rule.
- A resolved or truncated dialog and an unrelated workflow question cannot yield a persistent approval recommendation.
- Document the shortcut and cover direct, wrapped, stale and clipped prompts with representative fixtures.

[Codex command rules](https://learn.chatgpt.com/docs/agent-configuration/rules)
