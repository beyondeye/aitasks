---
priority: medium
effort: high
depends: [t835_3]
issue_type: feature
status: Ready
labels: [codeagent, monitor]
premise_baseline: a546474b2f14d863318d9d0ca92e6c16807bdd34 @ 2026-12-12 18:45
anchor: 835
created_at: 2026-12-12 18:44
updated_at: 2026-12-12 18:45
---

## Context

New child, split out on 2026-12-12 when t835 was refreshed against agy
1.5.29. Since the May child split, the framework gained per-agent
**runtime-coupling** sites that depend on how a code agent's terminal
interface and session behave, not on its registration. None of the
other t835 children covers them. `aidocs/framework/adding_a_new_codeagent.md`
§24 (refreshed by t2499) inventories them; take the authoritative list
and line numbers from there. Measured agy facts:
`aidocs/codeagents/agy_cli.md`.

Most of this work needs **live captures of agy's interface** in a tmux
pane: permission prompts, `ask_question` dialogs, the idle composer and
the busy state. Use a scratch project, and record agy's version with
every captured pattern.

## Sites (current code; codex is the reference at each)

- `lib/agent_sessions.py` — `_ARGV0_AGENT_KIND` (argv0 → agent kind:
  add `agy`), the foreground-agent classification, and the
  resume-capable checks (today codex and claude only).
- `lib/agent_freeze.py` — freeze/restore: the resume path and stored
  agent kind.
- `aitask_session_hook.sh` and session-id binding — agy exposes
  `ANTIGRAVITY_CONVERSATION_ID` in every shell it runs, and
  `agy --conversation <id>` resumes. Decide how the id reaches the store:
  an agy hook in `<workspace>/.agents/hooks.json` (check that a
  session-start event exists natively, not only through plugin import),
  or a first-command binding. Setup installs whatever this decides
  (coordinate with t835_3).
- `monitor/prompt_patterns.py` — `PROMPT_PATTERNS_BY_AGENT["agy"]`
  (t835_1 adds it empty): permission prompt, question dialog, busy/idle.
  See `aidocs/framework/monitor_idle_and_prompt_detection.md`.
- `lib/shadow_approval.py` — approval/question widget detection for agy.
- `lib/workflow_phase.py` — question-header patterns and per-agent
  pattern keys.
- `monitor/review_loop.py` — `REVIEW_LOOP_AGENTS`,
  `PAYLOAD_GRAMMAR_AGENTS`, composer-state and readiness functions
  (composer geometry).
- `aitask_questions/owner.py` — argv-based owner detection.
- Codex carries TUI overrides on every launch (`CODEX_TUI_OVERRIDES` in
  `lib/agent_string.sh`) so the monitor can settle on an idle pane.
  Check whether agy needs equivalents: `altScreenMode`, animated
  indicators, OSC 9;4 progress (`AGY_CLI_OSC94=off`), the statusLine.
  `--settings` can carry per-launch settings.
- `lib/allowlist_effective.py` (the permission reader) belongs to
  **t835_3**, together with the allowlist itself. It is not in this
  task.

## Carried notes

- t835_7's inbox holds t1899's request: measure how agy's interface
  renders shadow concern blocks (marker glyph bytes, `[`/`]` brackets,
  fences, `Round:`) and run `parse_concerns` / `unrecovered_markers` on a
  real capture, on both the automatic and the manual `c` paths. Do that
  measurement here; t835_7 then only re-checks it.

## Verification Steps

- Each new pattern has a test fixture holding real captured bytes from
  agy (version recorded), plus a negative control.
- **Live:** `ait monitor` flags an agy pane that waits on a permission
  prompt or an `ask_question` dialog, and reads it as idle once it is
  idle.
- **Live:** freeze and restore of an agy pane resumes the same
  conversation (`agy --conversation <id>`), or the task records why agy
  is left `RESUME_UNSUPPORTED`.
- The test suites for every touched module pass, and
  `tests/test_no_raw_tmux.sh` still passes.
