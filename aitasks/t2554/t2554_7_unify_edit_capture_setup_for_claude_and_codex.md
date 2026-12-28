---
priority: medium
effort: low
depends: []
issue_type: enhancement
status: Ready
labels: [setup, codeagent]
gates: [risk_evaluated]
anchor: 1343
created_at: 2026-12-28 11:15
updated_at: 2026-12-28 11:15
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
