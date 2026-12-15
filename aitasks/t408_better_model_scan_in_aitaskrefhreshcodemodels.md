---
priority: medium
effort: medium
depends: []
issue_type: feature
status: Ready
labels: [modelvrapper]
created_at: 2026-03-17 12:31
updated_at: 2026-03-17 12:54
boardcol: backlog
boardidx: 70
---

in the skill aitask-refresh-code-models, we search the internet for updated code models, except for opencode where we query the opencode itseld for available llm models. I am asking myself if also codex/claudecode/geimini have similar functionality, and if yes substitute scanning the internet for new code models with just querying the clis

## Research Findings (2026-03-17)

**None of the three CLIs have built-in model listing commands:**

| CLI | Model Listing? | Notes |
|-----|----------------|-------|
| `claude` (Claude Code) | No | Has `--model` flag and `agents` subcommand, but no `models` listing command |
| `codex` (Codex CLI) | No | Has `-m` flag, no model discovery subcommand |
| `gemini` (Gemini CLI) | No | Has `-m` flag and `--list-extensions`, but no model listing |
| `opencode` | Yes | `opencode models --verbose` — already implemented via `aitask_opencode_models.sh` |

**Alternative considered:** Provider REST APIs (Anthropic `/v1/models`, OpenAI `/v1/models`, Google `/v1beta/models`) could list models if API keys were available, but CLIs use OAuth/stored credentials that aren't easily extractable for scripting.

**Conclusion:** Keep web scraping approach for claude/codex/gemini. Revisit periodically as CLIs evolve — any of them could add a `models` subcommand in future versions.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2502** id=2026-12-15T08:48:19Z.2d4d149ced8b9b4d17a57822 from=t2502 from_verified=yes at=2026-12-15T08:48:19Z base=a3730b4946c095049f53ed370747d20bbb9940c0 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2502 (code commit a3730b494, on main):
> | 
> | The task body's table row for opencode ("`opencode models --verbose` — already implemented via `aitask_opencode_models.sh`") is out of date. OpenCode 2.x removed `--verbose`. The script now picks its discovery command from the `opencode --version` major: on 2.x it uses `opencode api model.list --param location[directory]=$PWD` (cli_id = `providerID/id`); on 1.x it keeps `models --verbose`. It also gained a reviewed-refresh path (`--dump-discovery`, `--from-discovery`, `--write-receipt` / `--receipt`) and a field-level `--dry-run` report. If this task changes how the refresh skill drives OpenCode, build on those flags rather than the `--verbose` parser.
