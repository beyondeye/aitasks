# Antigravity CLI (`agy`): measured surface for framework integration

Input reference for the t835 family (adding `agy` as a supported code agent).
It records what agy **is**, measured on a real install, so that each t835 child
plans against facts rather than against the geminicli-era assumptions in
`geminicli_to_agy.md` (kept only until t835_5 removes it).

**Measured on:** agy **1.5.29** (Arch package `antigravity-cli`, binary
`/usr/bin/agy`), Linux, personal Google OAuth account, 2026-12-12. Releases are
almost daily: re-run the probes in the last section before relying on a detail,
and update this file when a fact changes. Facts marked *(docs)* come from
antigravity.google documentation and were not reproduced locally; facts marked
*(changelog)* come from `agy changelog`.

## 1. Launch surface

| Need | agy 1.5.29 |
|---|---|
| Binary | `agy` (the desktop app ships separately as `antigravity`) |
| Model | `--model <slug>`; a base name without effort picks the model's default effort |
| Effort | `--effort none\|low\|medium\|high\|xhigh\|max` |
| Model list | `agy models` → `<slug>\t<label>` per line, account-dependent (e.g. `gemini-4-hydrogen-high\tGemini 4 Hydrogen (High)`, `claude-opus-5-5-high\tClaude Opus 5.5 (High)`) |
| Unknown model | headless `-p` exits non-zero and lists the models; interactive falls back with a warning *(changelog)* |
| Initial prompt, interactive | `-i` / `--prompt-interactive "<prompt>"` |
| Headless | `-p` / `--print`, `--output-format text\|json\|stream-json`, `--print-timeout` (exit 3 when it fires) |
| Mode | `--mode accept-edits\|auto\|plan`; `default` comes from settings |
| Resume | `-c` / `--continue`; `-r` / `--conversation <id>` (headless exits non-zero on an unknown id) |
| One-session settings | `--settings '<json or path>'`: settings.json keys applied to this session only, never saved |
| Skip approvals | `--dangerously-skip-permissions` (headless still denies what an enterprise admin requires to be reviewed) |
| Other | `--sandbox`, `--add-dir`, `--agent`, `--disable-slash-commands`; subcommands `acp`, `plugin`, `mcp`, `conversations`, `login --status`, `usage`, `changelog` |

The persisted model choice is `~/.gemini/antigravity-cli/settings.json`
`.model` and holds the **label**, not the slug (e.g.
`"Gemini 3.5 Flash (High)"`). It can be stale: on the measured machine it named
a model that `agy models` no longer lists.

## 2. Identity inside an agy session

Every command agy runs (`run_command`) inherits:

| Variable | Use |
|---|---|
| `ANTIGRAVITY_AGENT=1` | marks a shell as agy-spawned: the agent discriminator a helper can test |
| `ANTIGRAVITY_CONVERSATION_ID` / `ANTIGRAVITY_ROOT_CONVERSATION_ID` | conversation id, the argument `agy --conversation <id>` takes to resume |
| `ANTIGRAVITY_LS_VERSION=cli-1.5.29` | CLI version |
| `ANTIGRAVITY_APP_DATA_DIR`, `ANTIGRAVITY_PROJECT_ID`, `ANTIGRAVITY_TRAJECTORY_ID`, `ANTIGRAVITY_SOURCE_METADATA` (JSON: conversation id, step index, current tool call) | not needed for identity |
| `ANTIGRAVITY_CSRF_TOKEN`, `ANTIGRAVITY_LS_ADDRESS` | local-server credentials: never log or persist |

**The model is not exposed anywhere measured:** not in the environment, not in
`ANTIGRAVITY_SOURCE_METADATA`, and not in the `-p --output-format json` result
(which carries `conversation_id`, `status`, `response`, `duration_seconds`,
`num_turns`, `usage`). A launcher that passes `--model` knows the slug. For a
session the user started, the only local surface found is the persisted label in
`settings.json` (see §1), mapped to a slug through `agy models`.

## 3. Built-in tools

From the `init` event of `agy -p … --output-format stream-json`:

`ask_custom_permission`, `ask_permission`, `ask_question`, `command_status`,
`define_subagent`, `find_by_name`, `finish`, `generate_image`, `grep_search`,
`invoke_subagent`, `list_dir`, `list_permissions`, `manage_task`,
`multi_replace_file_content`, `notebook_edit`, `read_url_content`,
`replace_file_content`, `run_command`, `run_workflow`, `schedule`,
`search_web`, `sed_file`, `send_command_input`, `view_file`, `wait`,
`write_to_file`, plus `browser_*` tools, `call_mcp_tool`, `read_resource`, and
others.

Mapping from the Claude Code names the skills are written in:

| Claude Code | agy |
|---|---|
| AskUserQuestion | `ask_question` |
| Bash | `run_command` |
| Read | `view_file` |
| Edit | `replace_file_content` / `multi_replace_file_content` |
| Write | `write_to_file` |
| Grep | `grep_search` |
| Glob | `find_by_name` |
| WebFetch | `read_url_content` |
| WebSearch | `search_web` |

`ask_question`'s option shape (multi-select, option count, "Other") is not yet
measured.

## 4. Skills and rules

- **Discovery** *(docs)*: `<workspace>/.agents/skills/<folder>/SKILL.md` (also
  in each parent folder up to the repo root), legacy `.agent/skills/`,
  workspace plugins `<workspace>/.agents/plugins/<plugin>/skills/`, and
  user-global `~/.gemini/config/skills/`, `~/.gemini/antigravity-cli/skills/`,
  `~/.gemini/skills/` and `~/.agents/skills/` *(changelog 1.5.17)*.
  **`.agents/skills/` is the same physical root Codex reads.**
- **Frontmatter:** `description` (required); `name` (optional, defaults to the
  folder name). `agy plugin validate` warns when `name` differs from the folder.
  Same-named skills in *different* scopes are isolated *(changelog)*.
- **Name resolution (measured):**
  - Two folders in `.agents/skills/` with the same `name:`: the first
    folder in alphabetical order wins, and the other is dropped with no
    warning (`dupa` beat `dupb`).
  - The same name in `.agents/skills/` and in a workspace plugin's
    `.agents/plugins/<p>/skills/`: **the workspace skill wins**.
  - The same name in legacy `.agent/skills/` and in `.agents/skills/`:
    **`.agent/skills/` wins**. This precedence is undocumented, and the
    path is called legacy.
  - A skill that only a workspace plugin provides loads without
    installing or enabling the plugin.
- **Invocation:** every skill is a `/<name>` slash command, and the text after
  it is passed as arguments: `/echo-args 42 --fast` → the skill saw `42 --fast`
  (measured). An explicit `/<skill>` also tells the agent the SKILL.md path.
- **Size limits** *(docs)*: preload truncates a skill body at 24,000 bytes; one
  file read returns at most 800 lines / 46,080 bytes. **Measured:** a stub
  dispatching by "read the file at … and execute it" to a 205 KB,
  2,108-line variant was followed to the end in one turn: the agent
  returned a token from the middle and one from the last line
  (~93k input tokens). The limits cap single reads; they do not stop a
  dispatched variant from being read in full. Also *(docs)*: skills, subagents,
  workflows and MCP tools share a 20,000-token customization budget (each skill
  costs its name + path + description). For scale: the framework's rendered
  `task-workflow-*-codex-` variants are 133–149 KB, and the 88 folders under
  `.agents/skills/` carry about 13 KB of descriptions.
- **Rules:** workspace `AGENTS.md` and `GEMINI.md` are read as rules (20k-token
  rules budget, optional `description:` frontmatter).
- **Plugins:** `agy plugin import` converts Claude Code plugins (commands →
  skills; `PreToolUse` / `PostToolUse` / `Stop` / `SessionStart` hooks with tool
  names mapped, e.g. `Bash` → `run_command`) *(changelog)*.
- **Hooks:** `<workspace>/.agents/hooks.json` and the user-level
  `~/.gemini/config/hooks.json`; events include `PreToolUse`, `PostToolUse`,
  `Stop`, `UserPromptSubmit`, `PreInvocation` and `PostInvocation`; payloads
  carry `rootConversationId` *(changelog)*. Whether a native session-start event
  exists, outside the plugin conversion, is not measured.

## 5. Security model

- **Rules:** `permissions.allow` / `ask` / `deny` lists of `action(target)`
  entries, precedence deny > ask > allow *(docs)*. Actions: `command`,
  `read_file`, `write_file`, `read_url`, `execute_url`, `mcp`, and `unsandboxed`
  (business/enterprise only). `command(<prefix>)` matches **word by word** (so
  `command(./ait)` matches `./ait git push`, while `command(./.aitask-scripts/aitask_)`
  matches nothing); `command(regex:<re>)` and `command(*)` also exist. Shell
  constructs such as `$(…)`, backticks and redirections disable prefix matching
  for the whole line, leaving only an exact full-line match.
- **Where rules live:** the user's `~/.gemini/antigravity-cli/settings.json`
  (`permissions`), and per-project grants under `~/.gemini/config/projects/`.
  **No documented repository-shipped permission file exists**: a cloned repo
  cannot grant itself commands, by design. `~/.gemini/policies/*.toml` is the
  old **gemini-cli** format; agy does not use it.
- **Per-launch rules work (measured):** with `--mode accept-edits` and
  `--settings '{"toolPermission":"request-review","enableTerminalSandbox":false,"permissions":{"allow":["command(uname)"]}}'`,
  `uname -s` ran. Without the rule, the same headless run was soft-denied
  (exit 0, empty response, stderr names the missing `command` permission).
  The user's `settings.json` was not modified. Not measured: whether
  `--settings` permissions merge with the user's own rules or replace
  them. `--settings` rejects `"agentMode":"default"` (`unrecognized value`),
  so the default mode needs another spelling or simply no key.
- **Modes:** `auto` is the default where available (Linux/macOS, non-enterprise).
  Commands run in a kernel-namespace sandbox (no network; `~/.ssh`, `~/.config`,
  `.env` and similar hidden; writes limited to the workspace, temp and build
  caches). An AI reviewer escalates commands that must leave the sandbox and
  approves the safe-looking ones without asking. `default` reviews diffs and
  follows `toolPermission` (`request-review` by default; also
  `proceed-in-sandbox`, `strict`, `always-proceed`). `accept-edits`
  auto-approves workspace edits. `plan` makes the agent plan before editing.
- **Measured in auto mode** (headless): `head ~/.config/aitasks/projects.yaml`
  (file invisible), `tmux ls` (`/tmp/tmux-1000 has unsafe permissions`) and
  `git ls-remote https://…` (DNS blocked) all failed inside the sandbox. The
  reviewer then re-ran all three outside it and they succeeded. Expect most
  `ait` commands (tmux, `~/.config/aitasks`, `~/.aitask`, git push) to need
  escalation.
- **Headless denial:** an action `-p` cannot get approved is soft-denied. The
  run continues, exits 0, and prints a notice on stderr *(docs)*. A caller must
  scan stderr; the exit code alone does not show a denial.
- **Known rough edge:** reports on issue #565 (latest on 1.5.25, 2026-12-05)
  that allow rules keep re-prompting for commands that leave the sandbox. The
  reporter closed the issue, it has no maintainer reply, and no fix version is
  known.

## 6. Probes (re-run to refresh this file)

Run them in a scratch git repo, never in a real project:

```bash
agy --version; agy --help; agy models; agy changelog | head -60
# tool list + permission mode
agy -p 'Reply with exactly the word OK.' --mode plan \
    --output-format stream-json --print-timeout 90s | jq -c '.init // empty'
# skill arguments (needs .agents/skills/echo-args/SKILL.md that echoes ARGS)
agy -p '/echo-args 42 --fast' --mode plan --output-format json | jq -r .response
# environment of agy-run commands (redacting long values)
agy -p 'Run with run_command and reply with raw output only: env | grep -i antigrav | sed -E "s/=.{40,}/=<long>/"' \
    --mode auto --output-format json | jq -r .response
```
