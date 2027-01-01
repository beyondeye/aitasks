---
priority: medium
effort: high
depends: []
issue_type: feature
status: Ready
labels: [codeagent, skills, monitor, ait_setup]
gates: [risk_evaluated]
attachments:
  - hash: sha256:a17d6f94ea14413264f1950eb234b4c43c7d6dc8f0ffd7b44b57e66c097d08d9
    name: grok_1.0.106_probe.tar.gz
    mime: application/gzip
    size: 6786
    added_at: 2027-01-01 11:33
    backend: local
created_at: 2027-01-01 10:46
updated_at: 2027-01-01 11:38
---

## Goal

Add **Grok Build** (xAI's terminal coding agent, binary `grok`) as a
first-class supported code agent, following
`aidocs/framework/adding_a_new_codeagent.md` (§§1-23 to register it, §24 for
the runtime coupling).

Grok Build 1.0.106 was checked against that document on 2027-01-01, first
without model calls and then in short live sessions. It can run our kind of
workflow and nothing blocked it. It also avoids the two hardest problems of the
agy work (t835): it has its own skills root, and a repository can ship
permission rules.

## First step: repeat the measurement on Grok Build 2.x

**Everything measured below is 1.x only.** xAI's changelog
(https://grok.com/product/build/changelog, read 2027-01-01) is at 2.0.31 and says
that 2.0 unifies the terminal interface with Cursor's agent harness. The screens,
hooks and background service may all differ.

**Do not replace the installed package to get 2.x.** The user wants an install that
Omarchy supports (decided 2027-01-01). Omarchy's `grok-cli` package is still 1.x
in all its channels. The change to 2.x is proposed but not merged:
- Package: https://github.com/omacom/omarchy-pkgs/pull/4227. Once merged, it upgrades
  the same package in place, with the same `/usr/bin/grok`.
- Omarchy's Agents panel hides Grok 2.x or shows its sign-in as expired:
  https://github.com/omacom/omarchy/issues/22725, proposed fix
  https://github.com/omacom/omarchy/pull/22728.

Check both first. If the package has landed, `omarchy update` is the way to get 2.x.
If not, the measurement need not wait: the package recipe in that pull request
downloads one self-contained program and lists its checksum. Put that file in a
scratch directory, check it against the checksum, name it `grok`, and run it with the
attached setup and a separate Grok folder. Nobody has tried this yet. Ask the user
before downloading and running it. It may need a new sign-in: use the separate folder
for that too, and do not let 2.x write to `~/.grok`, because `genv.sh` points at the
login file there.

1. Decide which generation to support. 2.x only is the likely answer: 1.x is the
   legacy line, and the Omarchy package is expected to move to 2.x. Until it does,
   Omarchy users have 1.x, so check the package again before dropping 1.x.
2. Repeat the probes on that version. The setup and the 1.x screen captures are
   attached to this task: `./ait attach ls 2703`.
3. Write the result to `aidocs/codeagents/grok_cli.md`, in the style of
   `aidocs/codeagents/agy_cli.md`: each fact marked as measured or documented, and
   the probes listed so that they can be re-run.

The user is signed in on this machine. Model calls spend the user's quota: ask
before running them.

The task is large. Expect to split it into children at planning, with the
measurement first and a manual-verification child last.

## Problems aitasks must handle

All seen on 1.0.106.

1. **A question that times out reads as a refusal.** After the timeout (30 minutes
   by default) the agent is told that the user declined to answer and that it
   should continue with its best judgment, and it goes on. That is unsafe for our
   approval questions. With `GROK_ASK_USER_QUESTION_TIMEOUT_ENABLED=false` the
   question kept waiting. Set it on every ait launch. [live, with the timeout
   shortened to 12 seconds]
2. **Our session hook never runs.** `SessionStart` reports `source` as `new` or
   `load`, and the matcher in our `.claude/settings.json` is `startup|resume`.
   Grok needs its own hook entry. On `new` the payload has no `transcript_path`;
   on `load`, and in later events, it does. The path ends in
   `<session-id>/updates.jsonl`, which `aitask_session_hook.sh` does not recognise
   as an agent kind. [live]
3. **Edits are not recorded.** `PostToolUse` fires for our `Edit|Write` matcher,
   but `tool_name` is `search_replace` or `write`, and `edit_observations.py`
   accepts only `Edit` and `Write`. `tool_input.file_path` is present. [live]
4. **A refused headless run exits 0.** The JSON result has `subtype: error`,
   `is_error: true` and `stopReason: cancelled`, and stderr says
   `permission required: …`. Check those, not the exit code. [live]
5. **`/aitask-pick` runs the Codex version today**, because `.agents/` ranks above
   `.claude/`. A stub in `.grok/skills/` wins over both. [`grok inspect`]
6. **Folder trust.** The first interactive start in a folder asks "Do you trust the
   contents of this directory?" (`y` / `n`). Until then, project skills, rules and
   hooks do not load. `--trust` and `GROK_FOLDER_TRUST=0` skip the question. Decide
   how `ait setup` and ait launches handle it. [live, guide]

## What is known

**[live]** = measured on 1.0.106 with grok-4.7. **[inspect]** = `grok inspect` or
`--help`, no model call. **[guide]** = the user guide in
`~/.grok/docs/user-guide/`, not checked.

### Launch and models (§2, §3, §6)
- `grok -m <model> "/<skill> <args>"` starts the interactive session and runs the
  skill with its arguments. `-p` does the same headless. [live]
- Effort is `--effort` / `--reasoning-effort`. [inspect]
- `grok models`, signed in: `grok-4.7` (default), `grok-4.7-build-fast`,
  `grok-4.6`, `grok-4.5`. Signed out it lists only 4.6 and 4.5. [live]
- Grok 5 is a closed beta for selected enterprise teams. `-m grok-5-beta` answers
  "unknown model id" on this account. [live]
- On this machine `/usr/bin/grok` is the Arch/Omarchy package's wrapper, which
  turns the self-updater off and execs `/usr/lib/grok-cli/grok`.
- The registry already has Grok models under the `opencode` agent. Those are a
  different agent and stay as they are.

### Skills and instructions (§1, §16)
- Skill roots rank `.grok/` > `.agents/` > `.claude/` > `.cursor/`. [guide; the first
  three also by inspect] So `.grok/skills` can be a non-shared root with the
  simple `<skill>-<profile>-/` naming, like Claude and OpenCode.
- Discovery ignores `.gitignore`, so rendered variant directories are listed too.
  [guide]
- A skill that says "read this file and follow it" worked with a 185 KB,
  1,372-line file: Grok read it in parts and returned a token from the middle and
  one from the last line. Our largest rendered workflow is 166 KB. [live]
- Both `CLAUDE.md` and `AGENTS.md` are loaded. [inspect]
- Tool names: `run_terminal_command`, `read_file`, `search_replace`, `write`,
  `grep`, `list_dir`, `todo_write`, `spawn_subagent`, `ask_user_question`,
  `enter_plan_mode`, `exit_plan_mode`, `web_search`, `web_fetch`. [live]

### Questions
- `ask_user_question` takes several questions, single or multi-select, with label,
  description and optional preview, and adds a free-text row. Both kinds returned
  the right answers. [live]
- On a single-select question the digit selects and moves on. On a multi-select
  the digits toggle and Enter submits. [live]

### Permissions (§13, §17, §20)
- `[permission] allow = ["Bash(./scripts/x.sh*)"]` in the project's
  `.grok/config.toml` let that command run headless. [live]
- Grok also reads `.claude/settings.local.json`: all 189 of our rules loaded.
  [inspect] Decide whether to ship native rules or rely on that.
- Two surprises, cause not investigated: `--allow Bash` did not cover a command
  with pipes and `$(…)`, and `--permission-mode acceptEdits` did not allow an edit
  in a headless run. `--allow Edit --allow Write` did. [live]
- Rejecting a command ends the turn. Some commands, such as `touch`, run without
  asking. [live]
- The OS sandbox is off by default. [guide] The interactive session starts in
  auto-review mode. [live]

### Sessions, identity and hooks (§24)
- Agent shell commands get `GROK_AGENT=1` and `GROK_SESSION_ID`, the id that
  `grok --resume <id>` takes. The guide does not mention the second one for shell
  commands. [live]
- Resume restores the conversation, interactive and headless. [live]
- The pane's process name is `grok`, with no child processes at rest. Hooks ran as
  direct children of that process and received `TMUX_PANE`. [live]
- Sessions are stored in `~/.grok/sessions/<encoded-cwd>/<session-id>/`, where
  `summary.json` holds the model id. [guide]
- The guide describes a background-daemon route whose sessions send no
  `transcript_path`. None of these runs showed it. Check it on 2.x.

### Screens for the monitor (§7, §7b)
Captured at 120 columns, plain and with colours: resting composer, wrapped typed
text, busy, permission prompt, both question kinds, a timed-out question, a resumed
session and the trust prompt. They are in the attachment. Re-capture them on the
supported version before writing patterns.

## Still to measure
- Everything above on 2.x.
- The pane's process name on 2.x. The download is called `agent-host`; Omarchy's
  package installs it as `grok`, and xAI's own installer adds both names and
  `cursor-agent`. Process detection must cover the names users will really have.
- A real ait launch in this repository, freeze and restore, and other pane widths.
- How the screen shows shadow concern blocks.
- Model self-detection for a session the user started.

## Order relative to other work
- Recommended after **t2498** (OpenCode 2.x), which is expected to introduce a
  shared launch-argv builder. This is advice, not a dependency: the
  measurement can be done at any time.
- Independent of **t835** (agy), but both edit the same per-agent lists and
  monitor files, so avoid running those children at the same time.
- The sequence is in the trail `art:trail-agy-and-opencode2-support`.

## Safe probing
Use the attached setup. It runs Grok in a scratch project with a separate Grok
folder, and reuses the user's login without their personal settings.
`grok inspect --json` shows the skills, rules, hooks and instructions Grok would
use, without a model call.
