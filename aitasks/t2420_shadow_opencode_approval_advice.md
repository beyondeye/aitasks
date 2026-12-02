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
