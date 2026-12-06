# Repick-context fixtures

Fixtures for `tests/test_repick_context.py` and
`tests/test_repick_context_cli.sh`, the tests of the prior-session digest
builder `.aitask-scripts/lib/repick_context.py` (t2392_1).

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

## Files

| file | purpose |
|---|---|
| `claude_basic.jsonl` | every extracted category once, plus records of types the parser does not read (`api-request-blob`, `permission-mode`, `attachment`) |
| `claude_hostile.jsonl` | a tool result holding directives, a canary secret, forged tags, headings, fences, `> \| ` look-alikes, `\r` and U+2028 |
| `claude_unusable.jsonl` | only unread record types plus one unparseable line (capture-fallback test) |
| `capture_basic.txt` | a short scrollback capture |
| `capture_hostile.txt` | a capture holding the same hostile shapes |

The large-transcript fixture is generated at test run time so megabytes are
not committed.
