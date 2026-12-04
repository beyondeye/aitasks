---
priority: medium
effort: low
depends: []
issue_type: manual_verification
status: Ready
labels: [shadow, skills, codex]
anchor: 2419
followup_kind: risk_mitigation
created_at: 2026-12-04 14:50
updated_at: 2026-12-04 14:50
---

## Origin

Risk-mitigation ("after") follow-up for t2419, created at Step 8d after implementation landed.

## Risk addressed

goal-achievement — dialog geometry, handoff/apply flow and launcher judgement end to end

- The 0.173 dialog geometry for long and wrapped commands is unmeasured · severity: medium · → mitigation: inline pre-phase measure_codex_0173_approval_dialog; shadow_ap_live_manual_check

## Goal

Manually check `>ap` from a real shadow following a real Codex approval, all the
way to a saved rule taking effect. The automated tests use captured fixtures, a
stub capture and a stub `codex`; this check covers the live parts they cannot.

## Verification Checklist

- [ ] Direct command: a shadow following a Codex agent with a live exec-approval dialog for a short direct command offers `>ap`; `>ap` explains options 1 and 2 and what option 2 would save, and proposes a narrow rule checked against a near miss.
- [ ] Wrapped/long command: for a command that wraps on screen, `>ap` reports it as clipped, proposes no rule and asks for the complete command.
- [ ] tmux-wrapped command (`tmux new-session -d … "bash -lc '…'"`): `>ap` gives no rule for the launcher, advises approving once and suggests a direct invocation.
- [ ] Resolved dialog: after the approval is answered (or esc), `>ap` reports it as resolved and offers no save.
- [ ] Save offer: for the narrow rule, the question shows the exact rule, what can vary and both destination files; "Save for this project" is the recommended option; "Save for my user" appears only when the rule is user-scope eligible.
- [ ] Handoff: on "Save for this project" the shadow prints an `aitask_shadow_rule_apply.sh …` command and does not run it itself.
- [ ] Apply in your own terminal: the command shows the rule, destination, admitted examples, source command and the `codex` path, re-reads the pane, and writes only after `y` (dialog unchanged) or `confirm` (changed); it prints `APPLIED:<path>` and the restart note.
- [ ] Read-back: pasting the `APPLIED:` line back, the shadow reads that file and confirms the rule is there.
- [ ] Restart Codex in the trusted project and run the same command: it runs without an approval prompt; the near-miss command still prompts.
- [ ] The original live approval in the followed pane was left for you to answer; the shadow never typed into it.
