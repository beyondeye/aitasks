---
priority: medium
effort: high
depends: []
issue_type: feature
status: Ready
labels: [codeagent, skills, monitor, ait_setup]
gates: [risk_evaluated]
created_at: 2027-01-01 10:46
updated_at: 2027-01-01 10:46
---

## Goal

Add **Grok Build** (xAI's terminal coding agent, binary `grok`) as a
first-class supported code agent, following
`aidocs/framework/adding_a_new_codeagent.md` (§§1-23 to register it, §24 for
the runtime coupling).

An exploration on 2027-01-01 checked Grok Build 1.0.106 against that document.
On paper it meets the requirements, and it avoids the two hardest problems of
the agy work (t835): it has its own skills root, and a repository can ship
permission rules. Nothing has been tested with a live model turn yet.

## Start with a live measurement

Do this before planning the rest. Write the result to
`aidocs/codeagents/grok_cli.md`, in the style of `aidocs/codeagents/agy_cli.md`,
with each fact marked as measured or documented, and the probes listed so that
they can be re-run.

It needs a signed-in Grok (`grok login`, or `XAI_API_KEY`). At exploration time
this machine had no `~/.grok`, so the user has to sign in first. Model calls
spend the user's quota: ask before running them.

The task is large. Expect to split it into children at planning, with the
measurement first and a manual-verification child last.

## What is known

Evidence: **[ran]** = run on 1.0.106 under a throwaway HOME, signed out, no model
calls. **[guide]** = the user guide Grok writes to `~/.grok/docs/user-guide/`.
**[source]** = github.com/xai-org/grok-build, branch main, last pushed
2026-09-29, which may differ from 1.0.106.

### Launch and models (§2, §3, §6)
- `grok -m <model> "<prompt>"` starts the TUI with an initial prompt. Headless is
  `-p`. Effort is `--effort` / `--reasoning-effort`. [ran: --help]
- `grok models` lists `grok-4.6` (default) and `grok-4.5` while signed out.
  The list may differ once signed in. [ran]
- On this machine `/usr/bin/grok` is the Arch/Omarchy package's shell wrapper. It
  sets `GROK_DISABLE_AUTOUPDATER=1` and execs `/usr/lib/grok-cli/grok`. Other
  installs may update themselves. [ran]
- The registry already has Grok models under the `opencode` agent
  (`opencode_grok_4_6` and others). Those are a different agent and stay as they are.

### Skills and instructions (§1, §16)
- Skill roots rank `.grok/` > `.agents/` > `.claude/` > `.cursor/`, and the
  highest one wins for a given name. [guide]
- On a copy of this repository, `/aitask-pick` resolved to
  `.agents/skills/aitask-pick/SKILL.md`, the **Codex** stub (`--agent codex`, Codex
  tool mapping). After adding `.grok/skills/aitask-pick/SKILL.md`, that one won.
  [ran: `grok inspect --json`]
- So `.grok/skills` can be a non-shared root with the simple
  `<skill>-<profile>-/` naming, like Claude and OpenCode.
- Discovery ignores `.gitignore`, so rendered variant directories are listed too.
  [guide]
- A skill body is inlined up to 100,000 bytes, which is also the `read_file` cap.
  [guide] The rendered `task-workflow-fast-/SKILL.md` is 166,251 bytes, so Grok
  must read it in parts. Check that it follows such a file to the end.
- Text after `/<skill>` is passed as arguments. [guide]
- Both `CLAUDE.md` and `AGENTS.md` are loaded. [ran]
- Tool names: `run_terminal_command`, `read_file`, `search_replace`, `grep`,
  `list_dir`, `web_search`, `web_fetch`, `spawn_subagent`, `ask_user_question`. [guide]

### Questions
- `ask_user_question` takes several questions, each with options (label,
  description, optional preview) and `multi_select`. The card has a free-text
  row. [source, guide]
- **It times out after 30 minutes by default**, and the agent then gets the same
  text as if the user had dismissed the question. [source, guide] For our approval
  questions that is unsafe. `GROK_ASK_USER_QUESTION_TIMEOUT_ENABLED=false`, set per
  launch, should turn it off; confirm it live.

### Permissions and trust (§13, §17, §20)
- A project can commit allow/ask/deny rules in `.grok/config.toml`. [guide]
- Grok also reads `.claude/settings.local.json`: all 189 rules loaded, none
  skipped. [ran] Decide whether to ship native rules or rely on that.
- Project skills, instructions, rules and hooks load only in a trusted folder
  (`--trust`, a prompt, or `GROK_FOLDER_TRUST=0`). [guide; the variable: ran]
  Decide how `ait setup` and ait launches handle trust.
- The OS sandbox is off by default. The TUI starts in auto-review mode. [guide]

### Sessions, identity and hooks (§24)
- Resume is `grok --resume <id>`. Sessions are stored in
  `~/.grok/sessions/<encoded-cwd>/<session-id>/`, and `summary.json` there holds the
  model id, which may serve for model self-detection. [guide]
- Agent shell commands get `GROK_AGENT=1`. No session id variable is documented
  for them. Hooks get `GROK_SESSION_ID`. [guide]
- In a trusted folder Grok loads the hooks in our `.claude/settings.json`. [ran]
  From reading our code and the guide, not from a live session:
  - `aitask_session_hook.sh`: the transcript path ends in
    `<session-id>/updates.jsonl`, which matches neither known shape, so the record
    would get no agent kind and restore would re-pick.
  - `aitask_edit_hook.sh`: it accepts only `Edit` and `Write`, and Grok sends its
    own tool names, so its edits would most likely not be recorded.
- Some sessions run on a background daemon. They send no `transcript_path`.
  [guide] If the daemon also runs the hooks, the pane-ancestry check in
  `aitask_session_hook.sh` may refuse or misattribute them, as happened with the
  Codex app-server daemon. Measure which route a normal ait launch takes, and
  whether it can be pinned.

## Still to measure
- An `ait`-style launch with a slash command as the initial prompt, with arguments.
- Monitor and review-loop screen patterns, composer shape, question card and
  permission prompt (§7, §7b). All need live captures.
- The pane process name, and whether helper processes look like agent panes.
- Everything above marked [guide] or [source] that a design decision rests on.

## Order relative to other work
- Recommended after **t2498** (OpenCode 2.x), which is expected to introduce a
  shared launch-argv builder. This is advice, not a dependency: the
  measurement can be done at any time.
- Independent of **t835** (agy), but both edit the same per-agent lists and
  monitor files, so avoid running those children at the same time.
- The agy and OpenCode 2 trail is `art:trail-agy-and-opencode2-support`; this task
  is not in it yet.

## Safe probing
Run `grok` under a throwaway HOME and XDG directories, in a scratch repository.
`grok inspect --json` shows the skills, rules, hooks and instructions it would
use, without a model call.
