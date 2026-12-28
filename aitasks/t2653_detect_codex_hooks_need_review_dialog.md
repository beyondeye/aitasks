---
priority: medium
priority_changed_at: 1798449540149-707f6c39
priority_reasons: [user_facing, enables_planned]
priority_explanation: "Full setup is planned to offer a Codex hook (t2554_7). Each user's next Codex start then waits for a trust answer, and the monitor should show that agent only as idle."
priority_verified_at: 2026-12-28 11:19
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor, codex]
gates: [risk_evaluated]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-28 10:24
updated_at: 2026-12-28 11:19
---

## Origin

Spawned from t2554_5 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_prompt_patterns.py:320` — the monitor does not recognise Codex's "Hooks need review" screen, so an agent that waits there is not shown as waiting for input

## Diagnostic context

Codex shows this screen at its start when the project's `.codex/config.toml` holds a hook that is new or changed and that the user has not accepted. It waits there before it reads the prompt, also when the framework started the agent. `ait setup --with-codex-edit-capture` adds such a hook. The session hook that `ait setup` installs for Codex is a project hook too, so it probably causes the same screen (not checked).

Captured from Codex 0.179.0 on 2026-12-27, started with the framework's arguments. The text sits at the top of the pane, and the rest of the pane below it is blank:

```text
  Hooks need review
  1 hook is new or changed.
  Hooks can run outside the sandbox after you trust them.


› 1. Review hooks
  2. Trust all and continue
  3. Continue without trusting (hooks won't run)

  enter confirm · esc skip
```

None of the `codex` patterns matches this text. About one second before, the normal composer was visible for a moment.

## Suggested fix

Add a pattern for this screen beside `codex_update_prompt`, which has the same shape: options at the top of the pane, one hint line, blank rows below (`skip_trailing_blank_rows`). Capture the screen again as a test fixture and add a negative case for the same text quoted in normal output. See `aidocs/framework/monitor_idle_and_prompt_detection.md`.
