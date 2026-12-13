---
Task: t2392_5_repick_context_enable_codex_assess_opencode.md
Parent Task: aitasks/t2392_repick_with_prior_session_context.md
Sibling Tasks: aitasks/t2392/t2392_1_*.md, aitasks/t2392/t2392_2_*.md, aitasks/t2392/t2392_3_*.md, aitasks/t2392/t2392_4_*.md, aitasks/t2392/t2392_6_*.md
Archived Sibling Plans: aiplans/archived/p2392/p2392_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-13 10:40
---

# t2392_5 — Enable "Re-pick with context" for Codex; keep OpenCode gated

## Context

"Re-pick with context" (`ait frozenagent` key `C`, `aitask_frozen.sh restore <id>
--repick --with-context`) ships gated to re-picks that **launch** Claude Code:
`agent_restore.CONTEXT_CONSUMER_KINDS = ("claudecode",)`. This task widens the
gate to Codex, but **only after a recorded live run** in which a Codex
replacement read the digest. It also gives Codex records a real digest source
(their rollout) instead of the capture tail. OpenCode stays gated (user
decision, 2026-12-13). A follow-up task covers agy and OpenCode 2.x, and that
follow-up is added to the `trail-agy-and-opencode2-support` trail.

**The rule:** an agent kind enters `CONTEXT_CONSUMER_KINDS` only after a recorded
live run in which a replacement of that kind read the digest. Rendered procedure
text is not proof.

## Verification of the original plan (2026-12-13)

Facts re-checked against the tree; the original plan is updated where they differ.

- The gate is still where t2392_2 put it:
  - `CONTEXT_CONSUMER_KINDS`: `.aitask-scripts/lib/agent_restore.py:236`;
  - `CONTEXT_CONSUMER_MARKERS`: `:242`;
  - `context_blocker`: `:385`.

  `repick_launch` reads the launch agent off `env AITASK_AGENT_STRING=`, and
  `agent_sessions.agent_kind_of("codex/…")` gives `codex`.
- **Note from t2392_2 (confirmed):** `CONTEXT_CONSUMER_MARKERS` is one tuple for
  every kind, and its second entry is the Claude procedure path. Codex renders
  its task-workflow from that same Claude source
  (`aitask_skill_render.sh … --agent codex` reads `.claude/skills/task-workflow/`).
  So that source file is a real precondition for Codex too. A Codex consumer
  also needs the Codex stub and the Codex tool mapping. The markers become a
  **per-kind** map (Step 3).
- No test-mode kinds override exists (`AITASKS_REPICK_CONTEXT_KINDS` is absent).
  **None is added.** The live proof runs a scratch copy of the framework that
  carries the candidate change from this working tree, so production code gets
  no gate-opening seam.
- Installed: `codex-cli 0.177.3`, `opencode v2.5.1`. The project's
  `.codex/config.toml` has no SessionStart hook table. Hooks reach Codex sessions
  through the user's `~/.codex/hooks.json` / config, and `seed/codex_config.seed.toml`
  installs one. That file also has an uncommitted `[mcp_servers.aitask_questions]`
  hunk from another session, which this task must not touch. The
  `.codex/rules/default.rules:55` and seed rules already allow
  `./.aitask-scripts/aitask_repick_context.sh`.
- **The Codex rollout format differs from the original plan's assumption.**
  Codex now runs tools through a code-mode `exec` custom tool (JS input), so the
  `response_item` layer has no per-tool names, and its user messages mix in
  injected text (AGENTS.md, `<environment_context>`, `<skill>`). The clean,
  typed layer is `event_msg` / `payload.type == "item_completed"` (the survey
  below). The parser reads that layer only.
- Risk: the default handoff store `~/.config/aitasks/repick_context` lies outside
  the workspace. The `release` verb writes there, and Codex's `workspace-write`
  sandbox may refuse it. The pre-phase probe settles this before any code is
  written.

### Rollout survey (throwaway inline `python3 -I` reads, counts only, no content kept)

300 most recent rollouts (cli 0.170–0.177; median 2.4 MiB, p90 4.9 MiB, max
20.7 MiB; longest line median 56 KiB, max 2.9 MiB; 0 unparseable lines).
`item_completed` appears in every file from 0.147 on (sampled across versions);
a few 0.140–0.146 files lack it — those fall back to the capture digest.

| `item.type` | count | read | fields |
|---|---|---|---|
| `CommandExecution` | 44785 | yes | `command` (str), `exit_code`, `status` (`completed`/`failed`), `aggregated_output` |
| `Reasoning` | 12437 | **no** | — |
| `AgentMessage` | 6806 | yes | `content[]` (`type: Text`), `questions[]` (`title`, `options[]`) |
| `UserMessage` | 2796 | yes | `content[]` (`type: text`, `text`) — typed input only (e.g. `$aitask-pick …`) |
| `McpToolCall` | 351 | yes | `server`, `tool`, `arguments`, `result.{content[].text, isError}` |
| `FileChange` | 290 | yes | `changes{<path>: {type: add, content} \| {type: update, unified_diff, move_path}}` |
| `Extension`, `ImageView`, `SubAgentActivity`, `ContextCompaction` | <200 | counted only | — |

Q&A under Codex goes through the `aitask_questions` MCP server:
- `aitask_question_ask.arguments.questions[]` is `{id, kind, text, options[].label}`;
- each result's `content[0].text` is JSON, `{session_id, pending[], answers{<qid>: {label, raw, value,…}}, state, …}`;
- the answers arrive on later `resume` / `consume` / `acknowledge` / `status` results of the same `session_id`.

## Implementation

### Pre-phase (risk mitigations)

1. [probe_codex_env_and_sandbox] Before writing code, run a cheap live probe in
   an isolated scratch project and private tmux server (the isolation of Step 4).

   **The store must be a surrogate with the default store's sandbox
   permissions.** Codex `workspace-write` allows writes to the workspace, `/tmp`
   and `$TMPDIR`. A store under the scratchpad (`/tmp/…`) would therefore pass
   even if the real default `~/.config/aitasks/repick_context` is refused.

   - Use `PROBE_STORE=~/.config/aitasks/repick_context_probe_t2392_5_<rand>`:
     the same parent as the default, with no `.git` ancestor (checked: none at
     `~`, `~/.config` or `~/.config/aitasks`), outside `/tmp`, outside
     `$TMPDIR` and outside the scratch project.
   - Create it with `mkdir -m 700`, before the run.
   - Before trusting the result, assert from outside the agent that:
     - the agent pane's `TMPDIR` and `cwd` are not ancestors of it;
     - the scratch project's `.codex/config.toml` has no `writable_roots` entry
       covering it.
   - Remove it afterwards: it is this session's own directory, and nothing
     else.

   Start Codex with the three `AITASK_RESTORE_*` vars plus
   `AITASKS_REPICK_CONTEXT_DIR=$PROBE_STORE` set in the pane's launch env, and
   ask it to run:
   - `env | grep -E '^AITASK(S)?_RE'`;
   - `./.aitask-scripts/aitask_repick_context.sh status <task>`, against a
     handoff hand-published with `repick_context.prepare_context` into
     `$PROBE_STORE`;
   - `… release <task>`.

   **Pass criteria.** The helper exits 0 for both `RELEASED:` and `NOOP:`, so the
   exit status proves nothing. All of the following must hold:
   - the vars arrive (names present, values equal to what was set);
   - `status` prints `PRIOR_CONTEXT:<record>|<nonce>|…` with the published
     nonce;
   - the helper runs with no approval prompt;
   - `release` prints exactly `RELEASED:<record>|<nonce>`;
   - a check from **outside** the agent shows `$PROBE_STORE/<record>/<nonce>`
     is gone.

   Routing on the result:
   - **Everything passes** → continue.
   - **The vars are filtered** → name the `shell_environment_policy` cause.
   - **`release` is `NOOP:` / refused, or the directory survives** → name the
     sandbox cause and propose a narrow fix (for example a store-dir
     `writable_roots` entry in `seed/codex_config.seed.toml`, after reading
     `aidocs/framework/aitasks_extension_points.md`).

   In either failure case, **ask the user** whether the framework should ship
   the fix. If they say no, stop: Codex stays gated, the reason goes into
   `aidocs/framework/agent_session_store.md`, and Steps 2–3 still land (the
   parser and the per-kind markers are useful on their own). Steps 5 and 7's
   support statements do **not** run: enablement and the docs that claim Codex
   support are both conditional on this probe **and** Step 4 passing.

   This first run is the **pre-fix run**. It measures today's permissions, so
   it uses a sibling of the default store with nothing granted.

   **If a fix is approved, a separate post-fix run is required.** A fix that
   grants writes to the exact default store would leave the sibling surrogate
   at the old permissions, so the sibling cannot validate it. The post-fix run:
   - **Path.** Uses an isolated equivalent of the **actual default path**: a
     scratch `HOME=<scratch>/home` (with the real `CODEX_HOME` kept for auth),
     so the default resolves to `<scratch>/home/.config/aitasks/repick_context`.
     `AITASKS_REPICK_CONTEXT_DIR` is **unset**, so both the coordinator and the
     agent resolve the default exactly as production does. The scratch home
     must sit outside `/tmp` and `$TMPDIR` (for example under `~/.cache/`, not
     the scratchpad), so `workspace-write`'s temp grants cannot cover it.
   - **Config.** Uses the scratch project's `.codex/config.toml` generated from
     the **shipped** `seed/codex_config.seed.toml` with the fix, not
     hand-edited.
   - **Permissions.** Verifies the effective sandbox permissions before trusting
     the outcome. `codex sandbox -- <cmd>` (codex-cli 0.177.3 form), run from
     the scratch project with the same scratch `HOME` so it loads the same
     config and `workspace-write` mode (confirm the profile flags with
     `codex sandbox --help` in the run), must be able to create and remove a
     file in the resolved default store, and must **not** be able to write to
     a sibling of it. The second check
     proves the grant is the fix's and not a broad one.
   - **Pass.** Then the same criteria as above: `RELEASED:<record>|<nonce>`,
     plus the attempt directory gone, checked from outside.

   The scratch home is removed afterwards. If the post-fix run fails, Codex
   stays gated, as above.

### Step 1 — Pin the Codex rollout shape

- Add a `## Codex rollout survey (2026-12-13)` section to
  `tests/data/repick_context/README.md`, holding the table above, the
  `aitask_questions` shapes, the version boundary, and the statement that
  `response_item` / `turn_context` / `token_usage_record` / `world_state` /
  `compacted` / `session_meta` are ignored (and why: `response_item` duplicates
  the turn and carries injected user text).
- Synthetic fixtures only, with made-up text:
  - `codex_basic.jsonl` — a `session_meta` line plus every read item type once:
    - an ask, then a consume carrying the answer;
    - one ask per answer shape, each answered on a later result:
      - a listed choice with a `note`;
      - an Other answer with `other_text`;
      - a `multi` answer. The server stores the ids **in option order**
        (`aitask_questions/selection.py` `advance`). So the ask's option ids
        are deliberately out of alphabetical order (e.g. `zeta`, `alpha`,
        `mid`), and the stored value is `["zeta", "mid"]`;
      - a `multi` answer with an empty list;
      - a `text` answer.

      Tests assert the rendered answer for each: the note and the other_text
      survive, and the multi answer renders `selected: <Zeta label>, <Mid
      label>` in the saved order, with labels and never sorted;
    - a failed command;
    - a FileChange `add` under `aiplans/` and an `update`;
    - also ignored lines (`response_item` user message with
      `<environment_context>`, `turn_context`, `token_usage_record`,
      `Reasoning`).
  - `codex_hostile.jsonl` — the t2392_1 hostile shapes placed inside a command's
    `aggregated_output`, an MCP answer `raw`, and an AgentMessage: directives, a
    canary secret, forged `[user-typed]` tags, headings, fences, `> | `
    look-alikes, `\r`, U+2028.
  - `codex_unusable.jsonl` — a pre-0.147-shaped file: only `response_item`s and
    one unparseable line, which tests the capture fallback.

### Step 2 — Codex parser (`.aitask-scripts/lib/repick_context.py`)

- `class CodexExtract(ClaudeExtract)`: reuse `__init__`, `_touch`, `usable()`
  and `sections()`, and override only `feed_line`.
  - Count an unparseable line in `unparseable` and a bad shape in `malformed`,
    as the Claude parser does.
  - Accept only `rec["type"] == "event_msg"` with
    `payload.type == "item_completed"` and a dict `payload.item`.
  - Dispatch on `item.type`:
    - `UserMessage` → join the `text` of `content[]` blocks of type `text` →
      `user_msgs` (`[user-typed]`).
    - `AgentMessage` → text of `content[]` (type `Text`/`text`) →
      `last_assistant`. Each `questions[]` entry (title + option labels) is
      appended to `qa` with answer `""`, which renders as "(no answer
      recorded)".
    - `McpToolCall`:
      - `tools["mcp:<server>.<tool>"] += 1`.
      - `result.isError` → `errors` from the result text.
      - When `server == "aitask_questions"`, parse `result.content[0].text` as
        JSON (bounded: it is inside a line ≤ `MAX_LINE`; tolerate failure as
        `malformed`).
      - On `aitask_question_ask`, store `{qid: question text + " — options: …"}`
        from `arguments.questions` under the result's `session_id` (an LRU of
        64 sessions, like `_ask_pending`).
      - From the ask, also keep each question's `kind` and its option
        `id → label` map.
      - On any result with a non-empty `answers` dict, pair each `qid` once per
        `(session_id, qid)` → `qa.append((question, rendered answer))`. The
        answer is `[tool-output]`. The answer record shapes come from
        `.aitask-scripts/aitask_questions/store.py`, and are rendered in this
        order:
        - `other_text` present (an Other answer, `label == "Other"`) →
          `Other: <other_text>`. Never the bare generic "Other" label.
        - a list `value` (a `multi` answer: ordered option ids, no label) →
          `selected: <label1>, <label2>, …`, mapping ids through the ask's
          option map and falling back to the id when unknown. An empty list →
          `selected: (none)`.
        - `label` present (a listed choice) → `<label>`, plus
          `\nnote: <note>` when a `note` is present.
        - a string `value` with no `label` (a `text`-kind answer) → the value.
        - otherwise → `raw` if it is a string, else `(no answer recorded)`.
      - All of this text passes through the same sanitize / clip path as every
        other excerpt.
    - `FileChange`:
      - `tools["apply_patch"] += 1`;
      - `_touch(path)` for each key of `changes` (and for `move_path`);
      - a change of type `add` with string `content` whose path matches
        `_PLAN_PATH_RE` → `plan_write`.
    - `CommandExecution`:
      - `tools["shell"] += 1`;
      - when `status == "failed"` or the int `exit_code` is not 0 →
        `errors.append(f"$ {command}\n(exit {exit_code})\n{output tail}")`.
        The output tail is the last 2 KiB of `aggregated_output`; the whole
        entry renders `[tool-output]`.
    - Other item types → `tools[item.type] += 1`.
- Generalize `extract_transcript(path, extractor=ClaudeExtract)`, which keeps the
  same window, oversized-line skip and truncation tokens. Add
  `TRANSCRIPT_EXTRACTORS = {"claudecode": ClaudeExtract, "codex": CodexExtract}`.
- `_cmd_build`: replace `if base["agent_kind"] == "claudecode"` with a lookup in
  `TRANSCRIPT_EXTRACTORS`. Use `sources = [f"transcript:{kind}", "capture"]`.
  The staged commit is unchanged.
- Tests in `tests/test_repick_context.py`, mirroring the Claude ones:
  - the basic fixture extracts each category;
  - the ignored lines do not leak (no `<environment_context>`, no Reasoning);
  - the hostile fixture carries the t2392_1 assertions (no forged origin tag,
    canary only inside `[tool-output]`, `> | ` prefixing, control chars
    sanitized);
  - the unusable fixture → capture-only digest;
  - bounded reading on a generated large Codex file;
  - a full `build` of a codex record reports `transcript:codex` in `meta.json`
    sources.

### Step 3 — Per-kind consumer markers (`.aitask-scripts/lib/agent_restore.py`)

- Replace the tuple with
  `CONTEXT_CONSUMER_MARKERS: dict[str, tuple[str, ...]]`:
  - `"claudecode"`: the helper and `.claude/skills/task-workflow/prior-session-context.md` (unchanged);
  - `"codex"`: the helper, the same procedure source (Codex renders from it),
    `.agents/skills/aitask-pick/SKILL.md` (the Codex stub) and
    `.agents/skills/codex_tool_mapping.md`.
- `context_blocker` checks `CONTEXT_CONSUMER_MARKERS.get(kind, ())` and still
  requires `kind in CONTEXT_CONSUMER_KINDS`.
- Update the module docstring (lines ~90–95) and the constant's comment.
- Tests in `tests/test_agent_restore.py` (`TestContextGate`):
  - `_consumer_root(tmp, kind=…)` writes that kind's markers;
  - claudecode is unchanged;
  - a root missing any one marker of its kind is refused as `destination`;
  - a codex launch with only the Claude markers is refused as `destination`,
    once codex is enabled (the note's case);
  - claudecode with only the Codex-only markers is refused.

### Step 4 — Live proof for Codex (scratch project, private everything)

Setup follows the live-e2e checklist:
- **Scratch project.** `ait setup`-equivalent assets copied in: `ait`,
  `.aitask-scripts`, `.claude/skills`, `.agents/skills`, `.codex` from `seed/`
  (config + rules + session hook), `seed/models_*.json`, `seed/profiles/`, and a
  seeded task with a planning question.
- **Private stores.** The project lives under the session scratchpad, and
  `TMUX_TMPDIR`, `AITASKS_TMUX_SOCKET=<private>`, `AITASKS_AGENT_SESSIONS_FILE`
  and `AITASKS_FROZEN_DIR` point at scratch paths.
- **The handoff store.** With no fix shipped, `AITASKS_REPICK_CONTEXT_DIR` is
  the pre-phase's sibling surrogate: a fresh
  `~/.config/aitasks/repick_context_probe_t2392_5_<rand>`, with the same
  outside-the-agent checks. That proves the end-to-end release under the
  default store's sandbox permissions, not under a writable temp root. With an
  approved sandbox fix, Step 4 instead runs in the **post-fix** configuration
  of the pre-phase: scratch `HOME`, `AITASKS_REPICK_CONTEXT_DIR` unset, the
  shipped seed config, and effective permissions verified first.
- All of these are exported into the private tmux server's global env before
  the server starts. Every raw tmux call names `-L`.
- **Real Codex.** The real `codex` (real `CODEX_HOME` for auth).

Preflight: the binary is the real CLI, the profile resolves, the Codex variant
renders, the questions MCP answers, and the rule is present.

1. Launch Codex on the seeded task through the framework's pick launcher, so the
   pane is stamped. When it asks the seeded planning question:
   - **Reply with the exact option label `<label B>` and nothing else.**
     `aitask_questions/store.py` `match_choice` accepts only exact, normalized
     or word-start matches, so a longer sentence would be rejected and nothing
     recorded.
   - **Verify the choice was accepted before going on.** From outside the agent,
     the questions store's record for that session must show
     `answers[<qid>].label == <label B>` in a completed state.
   - **Then send the canary as a separate typed message**, e.g.
     `context marker approach-B-canary-<rand>`, and let the agent reply.
   - Only then run `aitask_frozen.sh freeze <pane>`. Check that the record carries
   `agent_kind: codex` and a `transcript_path` rollout.
2. With the scratch copy carrying Steps 2–3 **plus** `codex` in
   `CONTEXT_CONSUMER_KINDS`, run `aitask_frozen.sh restore <id> --repick
   --with-context`. Check the result line and that the handoff's `meta.json`
   `sources` reads `transcript:codex,…`.
3. In the replacement Codex, observe:
   - `env | grep '^AITASK_RESTORE_'`;
   - `aitask_repick_context.sh status <task>` (`PRIOR_CONTEXT:…`) and `show`;
   - that the helper ran with no approval prompt.

   **Assert the digest content in the scratch run, and keep it there.** From
   outside the agent, run `show` into a scratch file, then check each origin
   separately:
   - (i) the typed reply: a `[user-typed]` excerpt that is exactly `<label B>`;
   - (ii) the resulting tool record: a Q&A pair whose question names the
     seeded question and whose `[tool-output]` answer renders `<label B>`;
   - (iii) the canary: the **original marker message** (`context marker
     approach-B-canary-<rand>`) is present as a `[user-typed]` excerpt.
     Repetitions authored elsewhere (the agent echoing it under
     `[assistant]`, or a command output under `[tool-output]`) are allowed
     under their actual origins. Mis-attribution, meaning agent or tool text
     shown as `[user-typed]`, is asserted by the controlled parser fixtures
     (Step 2: `codex_basic` / `codex_hostile`), not by this live run;
   - (iv) the `transcript:codex` source in the header.

   Only the booleans leave the scratch dir.
4. Let the rendered workflow run, and check:
   - the Check 9 / Step 4 survey line;
   - **the re-confirmation reflects the seeded answer, and still waits.** In the
     scratch run, read the pending question from outside the agent (the
     `aitask_questions` store's pending record for that session). A bare
     option label proves nothing, because a plain pick lists the same labels.
     The question passes only on an **explicit prior-answer annotation bound to
     the chosen option**. That is `prior-session-context.md` rule 2's output
     for a `[user-typed]` answer that matches an option, and (i) above proves
     such an answer is in the digest. The option whose label is `<label B>`
     must have a description containing "Previously answered", and **no
     other** option may carry that annotation. (The canary is a separate,
     unrelated message, so it is not used as the binding here.)

     Keep the other checks too:
     - the question is in a pending state, with no answer recorded and no
       pre-selection, so the workflow neither adopted the prior answer
       silently nor skipped the question;
     - answer it fresh with a **different** option, and check that the fresh
       option, not `<label B>`, is the one recorded;
   - the leak check before the plan commit;
   - that the release printed exactly `RELEASED:<record>|<nonce>`;
   - that `<store>/<record>/<nonce>` is gone, checked from outside the agent.

   Stop the scratch agent afterwards, kill only the private server, and remove
   the surrogate store, the scratch project and the scratch fixtures.
5. **Record metadata only in Final Implementation Notes — never digest text**,
   because the prior-session procedure keeps digest text out of those notes.
   The record:
   - versions: codex-cli and the scratch commit;
   - the store class: surrogate path pattern, not under `/tmp` / `$TMPDIR` /
     the workspace;
   - the env var **names** seen, and whether their values matched;
   - the `PRIOR_CONTEXT:` line's fields: record, nonce, sources, created_at,
     bytes, truncation;
   - the seeded choice accepted before freeze, yes/no;
   - the digest origin booleans (i)–(iv): typed reply `[user-typed]`, Q&A
     `[tool-output]` answer, the original marker message as `[user-typed]`,
     `transcript:codex` source;
   - the survey line;
   - the re-confirmation outcomes only:
     - asked, yes/no;
     - "Previously answered" present on the chosen option and on no other,
       yes/no;
     - was pending with no answer when observed, yes/no;
     - the fresh answer was the one recorded, yes/no;
   - the leak-check verdict (`CLEAN`, or `LEAK:<file>|<line>` locations without
     text);
   - the `RELEASED:` line, and the directory-gone check;
   - no-approval-prompt yes/no.

   If the consumer misbehaves under the tool mapping, fix the wording in
   `.claude/skills/task-workflow/prior-session-context.md` (the single source),
   regenerate goldens per `aidocs/framework/skill_authoring_conventions.md`, and
   re-run.

### Step 5 — Widen the gate (only after Step 4 passed)

- `CONTEXT_CONSUMER_KINDS = ("claudecode", "codex")`.
- `tests/test_agent_restore.py`:
  - `test_a_blank_string_is_judged_by_what_the_default_launches` now uses
    `opencode` as the refused default;
  - `test_codex_and_opencode_launches_are_refused` becomes "codex passes,
    opencode / agy refused";
  - keep the stored-kind-passes-but-launch-unsupported case on `opencode`;
  - the refusal-note test keeps `context_unsupported:codex` text checks only as
    a note-formatting case (the note function is kind-agnostic), or switches to
    `opencode`.
- `tests/test_frozenagent_app.py`: check the refusal test (`:2080` uses
  `destination` and is unaffected), and switch any codex-refusal case to
  `opencode`.

### Step 6 — OpenCode: leave gated, record why

Add to `aidocs/framework/agent_session_store.md` "The support gate" why OpenCode
stays out:
- no session hook installed, so no record identity or transcript;
- `resume_unsupported:opencode`;
- a capture-only digest with no live proof;
- the follow-up task for agy and OpenCode 2.x (from Step 8).

### Step 7 — Docs

**Conditional:** the Codex support statements below are written only when the
pre-phase probe and Step 4 both passed, including `RELEASED:` and the
directory-gone check at the surrogate store. Otherwise only the
`agent_session_store.md` changes land: the per-kind markers, the Codex parser
as a digest source for re-picks launched as Claude, and why Codex and OpenCode
stay gated.

The five spots from t2392_4's note, found by heading:
- `website/content/docs/workflows/freeze-and-restore-agents.md`: the "Limits"
  bullet and the summary-source sentence. It becomes Claude Code or Codex, and
  a Codex agent's summary comes from its session log.
- `website/content/docs/tuis/frozenagent/reference.md`: "### Re-pick with
  context" and the refusal-table row.
- `website/content/docs/tuis/frozenagent/how-to.md`: step 2.
- `website/content/docs/development/framework-session.md`: "### Support check"
  and "### The summary".
- `aidocs/framework/agent_session_store.md`: "### The support gate". Also
  correct the stale `CONTEXT_CONSUMER_MARKERS` description to the per-kind map.

The prose follows `aidocs/framework/documentation_conventions.md` (current
state only). Run `python3 check_links.py --build` in `website/`.

### Post-phase (risk mitigations)

Shared mechanics: `PYTHONPATH` cannot select the old module here.
`tests/test_repick_context.py` and `tests/test_agent_restore.py` both
`sys.path.insert(0, <checkout>/.aitask-scripts/lib)`, and the parser tests run
the module by its checkout path (`LIB`, `subprocess.run([sys.executable, LIB, …])`;
`repick_context.LIB_PATH` comes from `__file__`). So each control runs in a
**scratch tree with the repo layout**:
- `git archive HEAD .aitask-scripts tests | tar -x -C <scratch>`;
- the working-tree versions of the test file and its `tests/data/repick_context/`
  fixtures are copied over it;
- the target module stays at HEAD.

Never stash, and never restore the shared worktree. Before interpreting any
failure, run a preflight inside the scratch tree:
`python3 -I -c 'import sys; sys.path.insert(0, ".aitask-scripts/lib"); import <mod>; print(<mod>.__file__)'`
plus the test module's own `REPO_ROOT` / `LIB`. Both must resolve inside the
scratch tree. Then classify each failing assertion as either expected
(new-behaviour) or environment (anything else). Only the first kind counts.

1. [gate_tests_negative_control] With HEAD's `agent_restore.py`, run the new and
   updated `TestContextGate` tests. The Codex-passes and per-kind marker tests
   must fail for the expected reason, and the claudecode-unchanged tests must
   pass. On the change, all must pass. Record the counts in Final Implementation
   Notes.
2. [parser_tests_negative_control] The same, with HEAD's `repick_context.py`.
   Every Codex parser test must fail for the expected reason (no
   `CodexExtract` / no `transcript:codex`), and the Claude parser tests must
   pass.

### Step 8 — Follow-up and trail (after the Step 8 commit)

- Create the follow-up task (batch, feature, low priority):
  "Re-pick with context: support agy and OpenCode 2.x". Its body:
  - the current gate and the per-kind markers;
  - the bar for adding a kind: the live-proof requirement and this task's
    recorded run as the template;
  - what each agent lacks: no transcript parser, and no hook for opencode;
  - links to t835 (agy) and t2498 (OpenCode 2.x).
- Add it to the `art:trail-agy-and-opencode2-support` implementation trail by
  refreshing that trail through the `aitask-trail` skill, with the new task
  added to its scope.

## Verification

```bash
python3 -m pytest tests/test_repick_context.py tests/test_agent_restore.py tests/test_frozenagent_app.py -q
bash tests/test_repick_context_cli.sh
bash tests/run_all_python_tests.sh --test-dir tests      # full suite; read the last line
./.aitask-scripts/aitask_skill_verify.sh
bash tests/test_prior_session_context_procedure.sh       # and goldens, only if the procedure changed
(cd website && python3 check_links.py --build)
```

Plus:
- the pre-phase probe results, and the post-fix run results when a fix was
  approved;
- the Step 4 live run, recorded as **Step 4 item 5's metadata-only evidence
  list**. No `show` output and no digest or answer text goes into the plan or
  any committed file;
- both negative controls.

## Step 9 (Post-Implementation)

Archive through the standard Step 9 of task-workflow.

## Risk

### Code-health risk: medium
- The per-kind marker map changes `context_blocker`, which the CLI and the
  `ait frozenagent` `C` preflight share; a slip would refuse or admit claudecode
  re-picks wrongly · severity: low (claudecode cases pinned unchanged in
  `TestContextGate`; residual — discrimination shown by inline post-phase
  gate_tests_negative_control) · → mitigation: inline post-phase gate_tests_negative_control
- Generalizing `extract_transcript` / `_cmd_build` could regress the Claude
  digest · severity: low (the existing Claude parser tests run unchanged) · → mitigation: none
- `CodexExtract` subclasses `ClaudeExtract` and so couples to its internals
  (`qa`, `errors`, `_touch`) · severity: low (same module, same formatter
  contract) · → mitigation: none
- The live run could reach the user's real tmux server or stores · severity:
  medium (designed in: private socket, `TMUX_TMPDIR` and every store env pinned
  before the server starts, `-L` on every raw call, kill only the private
  server) · → mitigation: none

### Goal-achievement risk: medium
- The Codex sandbox may refuse `release` on the out-of-workspace store, or the
  shell env policy may filter the `AITASK_RESTORE_*` vars, so Codex cannot be
  enabled without a seed config change · severity: medium (residual — surfaced
  before any code by inline pre-phase probe_codex_env_and_sandbox, at a surrogate
  store with the default store's sandbox class and on `RELEASED:` plus
  directory-gone, never exit 0; a needed seed change still goes to the user) · → mitigation: inline pre-phase probe_codex_env_and_sandbox
- Live-proof evidence could copy digest text (user answers, tool output) into
  the committed plan · severity: low (designed in: content asserted inside the
  scratch run; the notes carry metadata and outcome lines only) · → mitigation: none
- Codex question answers could be rendered lossily (the generic Other label,
  a dropped note, a multi-select order) · severity: low (designed in: an
  answer-shape render order taken from `aitask_questions/store.py`, one fixture
  per shape) · → mitigation: none
- The parser depends on Codex's `item_completed` event layer, which is not a
  documented interface and may change between CLI versions · severity: medium
  (designed in: anything unrecognised yields no usable records → capture-only
  digest; the shape is pinned in the fixtures README with its survey date) · → mitigation: none
- The new parser tests could pass vacuously · severity: low (residual —
  addressed by inline post-phase parser_tests_negative_control) · → mitigation: inline post-phase parser_tests_negative_control

### Planned mitigations
- timing: pre-phase | name: probe_codex_env_and_sandbox | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: Codex sandbox / env-policy may block enabling Codex | desc: live probe that the restore env reaches Codex's shell and the helper's status/release run unprompted under workspace-write, before any code
- timing: post-phase | name: gate_tests_negative_control | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: per-kind marker gate regression / vacuous gate tests | desc: run the new gate tests against HEAD's agent_restore.py from a scratch lib dir; they must fail there and pass on the change
- timing: post-phase | name: parser_tests_negative_control | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: vacuous Codex parser tests | desc: run the Codex parser tests against HEAD's repick_context.py from a scratch lib dir; every Codex test must fail there

## Final Implementation Notes

- **Actual work done:**
  - `CodexExtract` (a `ClaudeExtract` subclass) reads only `event_msg` / `item_completed`. `extract_transcript(path, extractor)` and `TRANSCRIPT_EXTRACTORS` are new, and `_cmd_build` picks the parser by record kind, so the source is `transcript:<kind>`.
  - There are three synthetic Codex fixtures and a Codex survey section in `tests/data/repick_context/README.md`.
  - `CONTEXT_CONSUMER_MARKERS` is a per-kind dict, and `CONTEXT_CONSUMER_KINDS = ("claudecode", "codex")`.
  - The gate and parser tests cover all of this, and the `codex` refusal cases now use `opencode` / `agy`.
  - Docs: the four website pages and `aidocs/framework/agent_session_store.md` "### The support gate" (per-kind markers, digest source, the bar for adding a kind, why OpenCode/agy stay out).
  - Follow-up: t2508.
- **Deviations from plan:**
  - The live proof exposed two consumer problems, and the fix went outside the files the plan named:
    1. The replacement paraphrased the survey line. `prior-session-context.md` now requires it verbatim; the three tracked remote renders were refreshed, and there is no golden for this procedure.
    2. In run 2, Codex treated the re-pick as a restart. The tool mapping's outstanding-question rule made it resume the frozen session's open plan-approval question and skip Step 4 (no `status` / `show` / claim).
  - The user chose to fix the mapping and re-run. `.agents/skills/codex_tool_mapping.md` now says a new skill invocation is not a restart and recovers a question only at its checkpoint, and `aidocs/codeagents/codex_questions.md` was updated to match.
  - Runs 3 and 4 then passed. The plan's "re-run" became two full runs.
- **Issues encountered:**
  - No sandbox fix was needed, so no post-fix run happened.
  - The scratch `.gitignore` initially came from this repo and ignored `aitasks/` and `aiplans/` (data-branch layout). It was filtered from run 2 on; the context checks do not depend on it.
  - The live-run questions server state was pointed at a scratch dir through an `env` entry in the scratch `.codex/config.toml`'s MCP table, because MCP servers get a filtered env. No other config difference from the seed.
- **Key decisions:**
  - Gate test helpers accept the pre-per-kind tuple, so the negative control can import the module and separate new-shape failures from the unchanged ones.
  - Codex question answers render in the order: Other text, multi labels, label plus note, text value, raw.
- **Documentation review** (final state, after both review rounds):
  - `development/framework-session.md` (advanced), `tuis/frozenagent/how-to.md` (intermediate), `tuis/frozenagent/reference.md` (advanced), `workflows/freeze-and-restore-agents.md` (intermediate) and `aidocs/codeagents/codex_questions.md` (advanced): level=ok, prose=ok, reader=not-run(not-beginner), claims=ok.
  - `aidocs/framework/agent_session_store.md`: level=findings:1 (no `depth` field), left as it is because no `aidocs/framework` page carries one (0 of 36); prose=ok, reader=not-run(untagged), claims=ok.
  - Fixes applied in the first round:
    - the Codex rollout's "completed-item events" clause was cut from `framework-session.md` as contributor-only; the aidocs page states it;
    - an em-dash connector in `agent_session_store.md` was rewritten.
  - The capability-token requirement was added to the aidocs gate section, `framework-session.md` and the `reference.md` refusal row. No fact moved between pages, and no page was deleted or renamed.
  - `check_links.py --build`: SWEEP: PASSED.
- **Verification:**
  - pytest on the three touched test files: 358 passed before review, 366 after both review rounds;
  - `test_repick_context_cli.sh` 36/36, `test_prior_session_context_procedure.sh` 190/190, `aitask_skill_verify.sh` OK.
  - Full Python suite: `PYTHON SUITE: FAILED (exit=1)` with 36 failures, none from this change:
    - the 34 in `test_shadow_approval.py`, `test_shadow_rule_apply.py` and `test_shadow_q_harness.py` fail identically on a clean `git archive HEAD` tree (cause: see Upstream defects);
    - `test_screenshots_session_live.py::…multi_pane_recipes_replay` fails on HEAD too (`sitrep_window` never shows `harvest`);
    - `test_sitrep_focus.py::…naive_runner_orphan_writes` passes in isolation on both trees, a load flake.
- **Post-review changes:** two review rounds, logged under `## Post-Review Changes` below.
- **Upstream defects identified:**
  - `tests/shadow_approval_stub.py:87-91` — `path_without_codex` drops every PATH directory holding a `codex`. On a host where codex is installed in `/usr/bin` (a system package), that removes `/usr/bin` itself, so the `#!/usr/bin/env bash` wrapper cannot find `bash` and exits 127. 34 tests in `test_shadow_approval.py` / `test_shadow_rule_apply.py` / `test_shadow_q_harness.py` fail this way at HEAD.
  - `tests/test_screenshots_session_live.py` (`AgentsDatasetTests.test_the_shipped_multi_pane_recipes_replay`) — the `sitrep_window` recipe fails at step 2 (`'harvest' never appeared within 30s`) at HEAD too. The cause was not diagnosed.

### Live evidence (metadata only; no digest or answer text)

- **Versions:** codex-cli 0.177.3. Scratch projects were built from `git archive HEAD` (9657f829a for the probe and runs 1–2, 95bc6e5b7 for runs 3–4; 95bc6e5b7 touches only sitrep files) plus this task's working-tree files. `codex` was added to `CONTEXT_CONSUMER_KINDS` in the scratch copy only.
- **Store class:** surrogate `~/.config/aitasks/repick_context_probe_t2392_5_<rand>`, mode 0700. It is not under `/tmp`, `$TMPDIR` (unset) or the workspace, has no `.git` ancestor, and has no `writable_roots` in the seed config. The probe's `/status` showed workspace-write with network and ask-for-approval coming from the project config.
- **Pre-phase probe:**
  - env var names `AITASK_RESTORE_CONTEXT`, `AITASK_RESTORE_RECORD`, `AITASK_RESTORE_NONCE`, `AITASKS_REPICK_CONTEXT_DIR`: present, values matched;
  - `PRIOR_CONTEXT:8458c5a3|8cb94863|capture|…|348|none`;
  - `RELEASED:8458c5a3|8cb94863`; the attempt directory was gone (outside check);
  - no approval prompt (0 approval events in the rollout).
- **Run 1:**
  - seeded choice accepted before freeze (exact match): yes;
  - record `codex`, rollout transcript, capture;
  - `meta.json` sources `transcript:codex, capture`, 15159 bytes, truncation none;
  - origins (i)–(iv) all true; the marker also appears under `[assistant]` and `[capture]`;
  - the replacement ran status, then show, then claim; the reclaim was asked; the re-ask was pending with no answer and no selection, with "Previously answered" on the chosen option only, and the fresh other option was recorded;
  - leak checks `LEAK:aiplans/p1_…|13` → rewritten → `CLEAN`, then `LEAK:-|1` → `CLEAN`;
  - `RELEASED:c4e2a23d|36c0a1f1`, directory gone; 0 approval events;
  - **survey line not verbatim** (paraphrased) → procedure fix.
- **Run 2 (procedure fix):** origins (i)–(iv) all true, but the replacement resumed the frozen session's outstanding plan-approval question and never ran status or show → tool-mapping fix. The run was stopped and its handoff removed.
- **Run 3 (both fixes):**
  - accepted before freeze: yes; sources `transcript:codex, capture`, 14980 bytes, truncation none; origins (i)–(iv) all true;
  - order: status, show, survey line (verbatim), claim, reclaim ask, greeting re-ask, plan-approval ask, release;
  - re-ask: pending, no answer or selection, annotation on the chosen option only; the fresh other option was recorded;
  - leak checks `CLEAN, CLEAN, LEAK:-|1, CLEAN`;
  - `RELEASED:ba627da8|b0c00664`, directory gone; 0 approval events.
- **Run 4 (stability):** same outcomes as run 3. 15541 bytes, truncation none, `RELEASED:25514888|73a9fe4e`, directory gone, 0 approval events.
- **Negative controls** (scratch `git archive HEAD` trees, preflight resolved every module inside the scratch tree, target at HEAD):
  - gate: 6 failed, all for the expected reason (`codex` not a consumer kind, or no per-kind marker map); the 9 unchanged-behaviour tests passed;
  - parser: 15 failed, all for the expected reason (no `CodexExtract` / `_render_answer`; a codex record falls back to `capture`); the 59 Claude-side tests passed.
- **Cleanup:**
  - private tmux servers killed (sockets under the scratch `TMUX_TMPDIR`);
  - every surrogate store removed;
  - scratch projects and digest copies deleted;
  - the scratch-path project-trust and hook-trust entries Codex added to `~/.codex/config.toml` removed (backup in the session scratchpad).

## Post-Review Changes

### Change Request 1 (2026-12-13)
- **Requested by user:** three review concerns to verify and address:
  - the Codex gate admits a destination with the pre-fix files;
  - a failed command's exit status and output tail get clipped;
  - an unapplied FileChange reaches the files and plan sections.
- **Changes made:** all three verified and fixed:
  1. **Pre-fix files passed the gate.** Confirmed: the four files copied from HEAD passed `context_blocker`.
     - Added `CONTEXT_CONSUMER_CAPABILITIES`: versioned `ait-capability:` tokens that must appear in the destination's tool mapping (`repick-new-invocation-not-restart-v1`) and procedure (`repick-survey-line-verbatim-v1`).
     - Each token is an HTML comment placed just before its rule, and the procedure is copied byte-identically to the three remote renders.
     - Files are read with `O_NOFOLLOW`; a file must be regular and at most 512 KiB.
     - New tests: tokens required, one test per missing token, the shipped files with the token lines removed are refused (the pre-fix control with real files), each token sits before its rule, a symlink is refused, and claudecode needs no token.
     - The comments change no behaviour, so the live runs 3 and 4 still stand for the rule text.
  2. **A clipped failed command lost its status and tail.** Fixed: `_command_error` clips the command to 240 chars, always keeps `(exit N)`, and keeps the END of the output inside `EXCERPT_CLIP`. Tests cover a long command, an argv command and verbose output.
  3. **An unapplied FileChange counted as an edit.**
     - Only `status == "completed"` counts as applied; any other status becomes an `apply_patch <status>: <paths>` tool error.
     - A local survey found all 425 FileChange items in 600 rollouts `completed`. The fixture is synthetic: a `failed` FileChange added to `codex_basic.jsonl`, documented in the README.
  - Negative controls (each fix reverted in a scratch tree): 2 parser tests and 3 gate tests fail as expected, and the 14 other gate tests pass.
- **Files affected:** `.aitask-scripts/lib/agent_restore.py`, `.aitask-scripts/lib/repick_context.py`, `.agents/skills/codex_tool_mapping.md`, `.claude/skills/task-workflow/prior-session-context.md` (+ 3 render copies), `tests/test_agent_restore.py`, `tests/test_repick_context.py`, `tests/data/repick_context/codex_basic.jsonl`, `tests/data/repick_context/README.md`, `aidocs/framework/agent_session_store.md`, `website/content/docs/development/framework-session.md`, `website/content/docs/tuis/frozenagent/reference.md`.
- **Concern resolutions:**
  - Concern 1: fixed in the code, with the version requirement documented in the aidocs gate section, `development/framework-session.md` (support check) and the `tuis/frozenagent/reference.md` refusal row.
  - Concerns 2 and 3: fixed in the code only; no page states the excerpt layout or the FileChange handling.

### Change Request 2 (2026-12-13)
- **Requested by user:** a capability token matched as a raw substring (low), so `…-v10` satisfied `…-v1`.
- **Changes made:**
  - Confirmed and fixed: the token must have no letter, digit, `_`, `-` or `.` directly before or after it.
  - New test `test_a_token_must_match_completely`: the v10 / suffixed / dotted / prefixed variants are refused, and the shipped comment forms are accepted.
  - With substring matching restored, the test fails in its variant loop and the 17 other gate tests pass.
- **Files affected:** `.aitask-scripts/lib/agent_restore.py`, `tests/test_agent_restore.py`, `aidocs/framework/agent_session_store.md`.
- **Concern resolutions:** fixed in `agent_restore.py`; the rule is documented in the aidocs gate section. The site pages name the exact token lines, which stay correct.
- **Verification after both rounds:**
  - 366 passed (the three test files), CLI 36/36, procedure 190/190, `aitask_skill_verify.sh` OK, `check_links.py --build` PASSED;
  - the doc review was re-stamped: `SET:current`, `OPEN_FINDINGS:0`.
