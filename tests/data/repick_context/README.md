# Repick-context fixtures

Fixtures for `tests/test_repick_context.py` and
`tests/test_repick_context_cli.sh`, the tests of the prior-session digest
builder `.aitask-scripts/lib/repick_context.py` (t2392_1; the Codex rollout
parser is t2392_5).

**Every fixture is synthetic.** The text, paths, ids and timestamps were made
up for these tests, and no real session content is committed. The fixtures
copy only the *shape* of the records surveyed below.

## Survey (2026-12-04)

The survey covered every Claude Code transcript (`*.jsonl`) under one local
project directory: 317 files, 0 unparseable lines. A throwaway script outside
the repo counted record types, content-block types, tool names, flags and the
input/result keys of the tools the parser reads. It printed counts only.

### Sizes

| | median | p90 | max |
|---|---|---|---|
| file size | 3.0 MiB | 7.1 MiB | 52.7 MiB |
| longest line in a file | 127 KiB | 130 KiB | 3.1 MiB |

The file sizes justify the 16 MiB tail window. The longest lines justify the
1 MiB "skip unparsed" limit: it is above every typical line and below the
outliers.

### Top-level record types

| `type` | count | read by the parser |
|---|---|---|
| `assistant` | 78100 | **yes** |
| `api-request-blob` | 45222 | no |
| `user` | 42725 | **yes** |
| `attachment` | 37666 | no |
| `api-request` | 36101 | no |
| `mode`, `session-owner`, `atis-latch`, `permission-mode`, `last-prompt`, `ai-title` | ~20000 each | no |
| `data-flow-records` | 16636 | no |
| `agent-name` | 10365 | no |
| `tools-used`, `queue-operation`, `file-history-delta`, `system`, `file-history-snapshot`, `api-request-shape`, `cost-state`, `frame-link`, `derived-from`, `data-flow-incomplete`, `artifact-*` | < 2200 each | no |

The parser reads only `user` and `assistant`. Every other type is ignored
without being interpreted. `api-request-blob` records carry `tool_use`,
`tool_result` and `text` blocks too, but they are request copies, so reading
them would count each turn twice. There is no byte-level pre-filter: parsing
every line of the 16 MiB window on the largest surveyed file took about 27 ms.

### Content blocks (`message.content`, list form)

| record | block `type` | count |
|---|---|---|
| assistant | `tool_use` | 40945 |
| assistant | `thinking` | 25223 (never read) |
| assistant | `text` | 11932 |
| user | `tool_result` | 40935 |
| user | `text` | 407 |

`user.message.content` is a string in 1383 records and a list in 41342.

### Flags on `user` records

| flag | count | meaning for the parser |
|---|---|---|
| `toolUseResult` | 40935 | a tool result, never `user-typed` |
| `sourceToolAssistantUUID` | 40935 | same |
| `isMeta` | 714 | injected (skill loads, reminders), dropped |
| `isCompactSummary` | 41 | compaction summary, dropped |
| `isSidechain` | 0 set | sub-agent records, skipped when set |

### Origin of string-content `user` records

| shape | count | parser |
|---|---|---|
| `isMeta`, plain text or `<local-command-caveat>` / `<system-reminder>` | 322 | dropped |
| `<command-message>` / `<command-name>` … `<command-args>` | 421 | `user-typed`, as `<command-name> <command-args>` |
| `<task-notification>` (`origin.kind = task-notification`) | 231 | dropped |
| `<local-command-stdout>`, `<bash-stdout>` | 132 | dropped |
| `<bash-input>` (a `!` command the user typed) | 2 | `user-typed`, as `! <command>` |
| plain text, not meta | 206 | `user-typed` |
| list of `text` blocks, not meta | 15 | `user-typed` |

Only the injected wrappers listed above are dropped: `local-command-stdout`,
`local-command-stderr`, `local-command-caveat`, `task-notification`,
`system-reminder`, `bash-stdout`, `bash-stderr` and `user-prompt-submit-hook`.
Typed content that just *starts* with `<` is kept as `user-typed`. One survey
found 26 such records, all `<pasted_content …>` with `promptSource: typed` and
`origin.kind: human`; HTML and XML pasted by hand look the same.

Every line in the window is parsed. A line that does not parse counts as
`unparseable:<n>` in the truncation tokens. A record whose consumed fields have
an unexpected shape counts as `malformed:<n>`. Parsing continues past both.

Other origin signals that were observed: `promptSource` takes the values
`typed`, `system`, `suggestion_accepted` and `queued`, and `origin.kind` takes
`human`, `task-notification` and `peer`. A record with `promptSource: system`,
or with an `origin.kind` other than `human`, is never `user-typed`.

### Tools whose input the parser reads

| tool | uses | fields read |
|---|---|---|
| `AskUserQuestion` | 1603 | `input.questions[].question`, `.header`, `.options[].label` |
| ↳ its `tool_result` | 1594 | `tool_use_id` (pairing). The answers come from the record's `toolUseResult.answers` (dict question → answer string, 1549 records), else from the block's `content` string |
| `ExitPlanMode` | 1414 | `input.plan` (present in 702), `input.planFilePath` |
| `Write` | 1488 | `input.file_path`; `input.content` only when the path is a plan file (`/.claude/plans/` or `aiplans/`) |
| `Edit` | 11282 | `input.file_path` |
| `NotebookEdit` | 0 observed | `input.notebook_path` (Claude Code tool schema) |
| `TodoWrite` | 0 observed | `input.todos[].content`, `.status` (Claude Code tool schema) |

Every `tool_use` name is counted for the "Tools used" list. Error results are
`tool_result` blocks with `is_error: true` (1263 observed). Their text is the
`content` string, or the `text` of the content blocks when `content` is a list.

`TodoWrite` and `NotebookEdit` did not occur in the surveyed sessions. The
parser reads them from the documented Claude Code tool schema, and the
fixtures exercise that schema. If real transcripts turn out to differ, update
this table and the fixtures together.

## Codex rollout survey (2026-12-13)

The survey covered the 300 most recent Codex rollouts
(`~/.codex/sessions/**/rollout-*.jsonl`, codex-cli 0.170–0.177.3) with the
same counts-only method: 0 unparseable lines.

| | median | p90 | max |
|---|---|---|---|
| file size | 2.4 MiB | 4.9 MiB | 20.7 MiB |
| longest line in a file | 56 KiB | — | 2.9 MiB |

The Claude window (16 MiB) and line limit (1 MiB) fit these sizes too.

### What the parser reads

Only `type: event_msg` records whose `payload.type` is `item_completed`. Each
carries one `payload.item`, typed by `item.type`:

| `item.type` | count | read | fields read |
|---|---|---|---|
| `CommandExecution` | 44785 | **yes** | `command` (a string, or an argv list `[shell, "-lc", script]`), `exit_code`, `status` (`completed` / `failed`), `aggregated_output` (last 2 KiB of a failure) |
| `Reasoning` | 12437 | no | — |
| `AgentMessage` | 6806 | **yes** | `content[]` blocks of type `Text`; `questions[]` (`title`, `options[]` strings) |
| `UserMessage` | 2796 | **yes** | `content[]` blocks of type `text` — the typed input only |
| `McpToolCall` | 351 | **yes** | `server`, `tool`, `arguments`, `result.content[].text`, `result.isError` |
| `FileChange` | 290 | **yes** | `status`; `changes{<path>: {type: add, content} \| {type: update, unified_diff, move_path}}`. Only a `completed` patch counts as applied (all 425 in a later 600-rollout sample were); any other status is reported as a tool error and its paths and content never reach the files or plan sections |
| `Extension`, `ImageView`, `SubAgentActivity`, `ContextCompaction` | < 200 each | counted only | — |

`item_completed` is present in every sampled rollout from codex-cli 0.147 on.
A few 0.140–0.146 rollouts lack it; they yield no usable records, so the digest
falls back to the capture tail.

### What it ignores, and why

`response_item`, `turn_context`, `token_usage_record`, `world_state`,
`compacted` and `session_meta` are never interpreted. `response_item` repeats
each turn (reading it would count it twice) and its user messages carry
injected text — AGENTS.md, `<environment_context>`, `<skill>` bodies — that
the user never typed. Tools run through a code-mode `exec` tool whose input is
JavaScript, so that layer has no per-tool names either.

### Questions and answers

Under Codex, workflow questions go through the `aitask_questions` MCP server.

- `aitask_question_ask`: `arguments.questions[]` is `{id, kind, text,
  options[{id, label, description}]}`.
- Every result's `content[0].text` is a JSON object with `session_id`,
  `state`, `pending[]` and `answers{<qid>: …}`. Answers arrive on later
  `resume` / `consume` / `acknowledge` / `status` results of the same
  `session_id`; each `(session_id, qid)` pair is recorded once.
- Answer shapes (`.aitask-scripts/aitask_questions/store.py`) and how they
  render, first match wins:

  | answer | rendered |
  |---|---|
  | `other_text` set (`label: "Other"`) | `Other: <other_text>` |
  | `value` is a list (`multi`, option ids in option order) | `selected: <label>, …`, or `selected: (none)` |
  | `label` set (a listed choice) | `<label>`, plus `note: <note>` when set |
  | `value` is a string (`text` kind) | the value |
  | otherwise | `raw`, else `(no answer recorded)` |

Answers render under `[tool-output]`, like every tool result.

## Files

| file | purpose |
|---|---|
| `claude_basic.jsonl` | every extracted category once, plus records of types the parser does not read (`api-request-blob`, `permission-mode`, `attachment`) |
| `claude_hostile.jsonl` | a tool result holding directives, a canary secret, forged tags, headings, fences, `> \| ` look-alikes, `\r` and U+2028 |
| `claude_unusable.jsonl` | only unread record types plus one unparseable line (capture-fallback test) |
| `codex_basic.jsonl` | a Codex rollout with every read item type and every answer shape once, a `failed` FileChange carrying proposed changes (the `multi` ask lists its option ids out of alphabetical order), plus ignored records (`response_item`, `turn_context`, `token_usage_record`, `Reasoning`, `compacted`) |
| `codex_hostile.jsonl` | the hostile shapes inside a command's output, an Other answer and an agent message, plus an injected `response_item` user message |
| `codex_unusable.jsonl` | a pre-0.147-shaped rollout: only ignored records plus one unparseable line |
| `capture_basic.txt` | a short scrollback capture |
| `capture_hostile.txt` | a capture holding the same hostile shapes |

The large-transcript and large-rollout fixtures are generated at test run time so megabytes are
not committed.
