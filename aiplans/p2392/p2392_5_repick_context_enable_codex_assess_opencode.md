---
Task: t2392_5_repick_context_enable_codex_assess_opencode.md
Parent Task: aitasks/t2392_repick_with_prior_session_context.md
Sibling Tasks: aitasks/t2392/t2392_1_*.md, aitasks/t2392/t2392_2_*.md, aitasks/t2392/t2392_3_*.md, aitasks/t2392/t2392_4_*.md
Archived Sibling Plans: aiplans/archived/p2392/p2392_*_*.md
Base branch: main
Output branch: main
---

# t2392_5 — Enable "Re-pick with context" for Codex; assess OpenCode

## Context

The feature ships gated to re-picks that launch Claude Code:
`agent_restore.CONTEXT_CONSUMER_KINDS = ("claudecode",)`. This task widens the
gate for Codex, and decides OpenCode, on live proof only.

Design reference: `aiplans/p2392_repick_with_prior_session_context.md`,
Architecture §1. Read the archived plans of t2392_1, t2392_2 and t2392_3
first; they record the real CLI, env and grammar.

Read first: `aidocs/framework/adding_a_new_codeagent.md`,
`aidocs/framework/skill_authoring_conventions.md`,
`aidocs/framework/aitasks_extension_points.md` (before touching any install or
seed file).

**The rule of this task:** an agent kind enters `CONTEXT_CONSUMER_KINDS` only
after a recorded live run in which a replacement of that kind read the digest.
Rendered procedure text is not proof.

## Step 1 — Verify the service and the premise still hold

- Confirm the installed Codex CLI still has what the proof needs: the session
  hook (`seed/codex_config.seed.toml` installs it; check the project's own
  `.codex/config.toml`), rollout files under `$CODEX_HOME/sessions/`, and its
  shell environment policy setting. Check the vendor changelog if anything
  looks different from what the sibling plans describe.
- Confirm `CONTEXT_CONSUMER_KINDS` and `context_blocker` are still where
  t2392_2 put them.

## Step 2 — Pin the rollout shape

Repeat t2392_1's fixture step for Codex:
1. Throwaway `python3 -I` script in the scratchpad over
   `$CODEX_HOME/sessions/**/rollout-*.jsonl`: top-level `type` values, the
   `payload` shapes of message / function-call / function-output / patch
   records, sizes and longest lines.
2. Add the table to `tests/data/repick_context/README.md` (a Codex section,
   with the survey date).
3. Synthetic fixtures only: `codex_basic.jsonl`, `codex_hostile.jsonl`, each
   with at least two record types the parser must ignore.

## Step 3 — Rollout parser

In `.aitask-scripts/lib/repick_context.py`:
- a `codex` branch in the transcript stage, selected by the record's
  `agent_kind`, with the same bounded reading (tail window, oversized-line
  skip) and the same staged `os.replace`;
- extraction, as far as the pinned table supports it: typed user messages,
  last assistant text, function-call names, files touched by patches, last
  failed function outputs;
- the same formatter: tool output is `[tool-output]`, never `[user-typed]`;
- `sources` reads `["transcript:codex", "capture"]`.

Tests in `tests/test_repick_context.py`: the basic fixture; the hostile
fixture with the same assertions t2392_1 makes for Claude; bounded reading.

## Step 4 — Live proof for Codex

In an isolated tmux session on a scratch project (never the user's own
session):
1. Start a Codex agent on a task, give it a planning answer, freeze it.
2. Force the gate open for this run only through a test-mode override — add
   one if t2392_2 did not leave one (`AITASKS_REPICK_CONTEXT_KINDS`, honoured
   only when `AITASKS_TEST_MODE=1`) — and run
   `aitask_frozen.sh restore <id> --repick --with-context`.
3. In the replacement, record the output of:
   - `env | grep '^AITASK_RESTORE_'` from its shell tool;
   - `./.aitask-scripts/aitask_repick_context.sh status <task>` and `show`;
   - whether the helper ran without an approval prompt
     (`.codex/rules/default.rules`).
4. Let the rendered workflow run and record: the Check 9 survey line; a
   re-asked prior answer (how `AskUserQuestion` maps under
   `.agents/skills/codex_tool_mapping.md`); the leak check before the plan
   commit; the release at the end and the handoff dir gone.
5. Paste the recorded evidence, verbatim, into this plan's Final
   Implementation Notes — it is what closes the task.

If the env vars do not reach the shell tool: find the Codex setting that
filters them, decide with the user whether the framework should ship a change
to `seed/codex_config.seed.toml`, and stop here if not — Codex then stays
gated, with the reason documented.

If the consumer misbehaves under the tool mapping (for example the re-confirm
prompt cannot be asked): fix the procedure wording in
`.claude/skills/task-workflow/prior-session-context.md` (the single source),
regenerate goldens as t2392_3's plan describes, and repeat the run.

## Step 5 — Widen the gate

Only after Step 4 passed:
- `CONTEXT_CONSUMER_KINDS = ("claudecode", "codex")`;
- update the gate tests in `tests/test_agent_restore.py`: a launch resolving
  to Codex now passes; the legacy-record test changes its unsupported agent
  to `opencode` (or whatever stays unsupported), so the "stored kind passes
  but the launch is unsupported" case keeps its coverage;
- update the TUI refusal test the same way.

## Step 6 — OpenCode

Establish, and record:
- whether a frozen OpenCode record can exist and be re-picked at all today
  (no session hook is installed for it);
- whether the restore env reaches its shell tool.
Then either enable it capture-only with the same live proof as Step 4, or
leave it gated and write the reason into
`aidocs/framework/agent_session_store.md`.

## Step 7 — Docs

Update the pages t2392_4 wrote (the "which re-picks support it" statements in
`website/content/docs/workflows/freeze-and-restore-agents.md` and
`website/content/docs/tuis/frozenagent/reference.md`) and
`aidocs/framework/agent_session_store.md`. Run
`python3 check_links.py --build` in `website/`.

## Verification

```bash
bash tests/run_all_python_tests.sh --test-dir tests
./.aitask-scripts/aitask_skill_verify.sh
bash tests/test_skill_render_task_workflow.sh   # only if the procedure changed
```

Plus the recorded live run of Step 4 in Final Implementation Notes.

## Step 9 (Post-Implementation)
Archive through the standard Step 9 of task-workflow.
