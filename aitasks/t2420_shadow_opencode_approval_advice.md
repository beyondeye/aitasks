---
priority: medium
effort: medium
depends: [2419]
issue_type: feature
status: Ready
labels: [shadow, skills, opencode]
created_at: 2026-12-02 17:26
updated_at: 2026-12-02 17:26
---

## Context

Extend the aitask-shadow approval advice capability introduced by the Codex task this depends on. OpenCode uses its own shell permissions and saved approval patterns. The same advice should be available from the same shadow entry point when the followed agent is OpenCode.

## Deliverable

Reuse the Codex task's pane refetch, live-dialog handling, safety checks and advisory workflow. Add OpenCode prompt handling that distinguishes the currently requested command from the pattern proposed for an always-allow choice whenever the pane exposes both. Preserve uncertainty when either is missing. Explain the scope of approving the current request once and of saving a pattern.

Suggest a narrow shell permission only when the intended scope is clear. Use the installed OpenCode version's documented format and matching order. Account for V1 and V2 where supported by aitasks, and identify the version requirement if it cannot be established. Explain which argument variations the rule admits and where an existing rule could change the effective result. Prefer approval once or a narrower invocation for shell wrappers, broad patterns and unresolved command text. Keep configuration changes and approval decisions with the user.

## Acceptance

- Representative OpenCode captures of direct and wrapped commands produce version-appropriate advice through the shared shadow shortcut.
- A stale or incomplete approval, an unknown permission format or a proposed broad pattern does not produce a misleading persistent rule.
- Demonstrate a matching command and a sibling subcommand outside the suggested pattern, and document any version-dependent behavior.

[OpenCode permissions](https://opencode.ai/docs/permissions/) · [OpenCode V1 migration](https://opencode.ai/docs/migrate-v1/)

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2419** id=2026-12-03T07:50:23Z.d3a5ce1767d361602055fa2c from=t2419 from_verified=yes at=2026-12-03T07:50:23Z base=7595502a5f33a158151d91a2c2f33c442a22bdc2 base_branch=main dirty=yes host=omg16
>
> | t2419 built the shared `>ap` entry point that this task extends. When this note was written the work was still uncommitted in t2419's working tree and due to land in t2419's commit, so check `git log` before relying on these names.
> | 
> | - Entry point: `.claude/skills/aitask-shadow/approval-advice.md`. It has an "Agent adapters" table whose OpenCode row says "not yet". The SKILL.md.j2 bullet calls it "Codex only for now". Update both when the adapter lands.
> | - Parse contract: `./.aitask-scripts/aitask_shadow_approval.sh parse [--deep] [-]`, implemented in `.aitask-scripts/lib/shadow_approval.py`. It prints `APPROVAL:LIVE|CLIPPED|RESOLVED|NONE|UNSUPPORTED`, then `AGENT`, `DETAIL`, `PANE`, `PANE_SOCKET`, `PANE_CWD`, `ENVIRONMENT`, `REASON`, `SCRIPT`, `SCRIPT_SHA`, `SCRIPT_LINES`, `PREFIX_OPTION`, `PREFIX_OPTION_COMPLETE`, `SPLIT`, `SPLIT_REASONS`, `ARGV` (one line per command), and `SPLIT_BASIS`. An OpenCode permission prompt currently parses as `APPROVAL:UNSUPPORTED`, `AGENT:opencode`, `DETAIL:opencode_permission`, detected by the `prompt_patterns.py` OpenCode pattern.
> | - The rule check, scope predicate and save path are Codex-specific: `check` (execpolicy) and `scope-evidence`. `handoff` prints an `APPLY_COMMAND:` line for `aitask_shadow_rule_apply.sh`, which the user runs under a TTY gate. The shadow never runs it, and the audit's `NEVER_ALLOWLIST_HELPERS` keeps it out of every allowlist. An OpenCode adapter needs its own rule format, check and save target. If the save writes an agent config file, the same trust model holds: the user runs the write.
> | - Design and trust-model notes: `aidocs/framework/shadow_agent.md`, section "Approval advice and rule saves".
