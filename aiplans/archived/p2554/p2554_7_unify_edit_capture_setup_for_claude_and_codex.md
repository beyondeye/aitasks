---
Task: t2554_7_unify_edit_capture_setup_for_claude_and_codex.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_6_coordination_and_retrospective.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_1_comment_guidance.md, aiplans/archived/p2554/p2554_2_edit_hook_feasibility.md, aiplans/archived/p2554/p2554_3_first_observed_edit.md, aiplans/archived/p2554/p2554_4_concurrent_use_evaluation.md, aiplans/archived/p2554/p2554_5_remaining_edit_adapters.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2554_7: ask about edit capture for Claude Code and Codex in one place

## Context

`ait who-edits` can record edits from Claude Code and Codex, but the full `ait setup` only asks about Claude Code. Codex users have to find a separate command, and someone who only uses Codex may never see it. The question also comes too early: `offer_edit_capture` runs before `setup_codex_agent` has created `.codex/config.toml`.

After this task, one section right after the Codex setup asks about each agent separately, both with default No. A Yes installs that agent's hook at once. The change is then part of setup's usual commit question.

The installer (`setup_edit_capture`) already handles both agents. Only two of its messages change.

**What stays the same**
- The six standalone flags: what they do, their status words and exit codes. One wrong Codex message is corrected (step 4).
- The Claude Code question also appears when the `claude` program is not found, like setup's other Claude Code steps.
- When hooks are switched off in the project, setup still asks, installs on Yes, says that nothing is recorded yet, and leaves that setting alone.
- A No is not remembered.

**Not included:** detecting Codex's review screen in the monitor (t2653), and OpenCode.

## Files to change

- `.aitask-scripts/aitask_setup.sh`
- `tests/test_edit_capture_setup.sh`
- `tests/test_codex_edit_capture_setup.sh`
- `website/content/docs/commands/setup-install.md`
- `website/content/docs/commands/who-edits.md`
- `aidocs/framework/adding_a_new_codeagent.md`

## Implementation

### 1. Know whether the Codex setup ran (`aitask_setup.sh`)

- Add the global `CODEX_SETUP_ACCEPTED=0` beside `CODEX_QUESTIONS_ACTION=""` (line 890).
- `setup_codex_cli` sets it to 1 right after the user accepted "Install Codex CLI skills and config?". It stays 0 when Codex is not installed, its staging files are missing, or the user declined.

### 2. Move the call (`setup_code_agents`)

Move `offer_edit_capture || true` from after `setup_claude_hooks` to directly after `setup_codex_agent`, **before** the OpenCode block. Both settings files are ready there, and nothing rewrites them later. The session hook question stays where it is.

It must not come after OpenCode: a malformed `opencode.json` ends the whole setup inside `merge_opencode_settings` (reproduced, exit 1), and both questions would be lost. The Codex merge is guarded, so a broken `.codex/config.toml` only leaves Codex out.

### 3. One section for both agents (`offer_edit_capture`)

First decide for each agent, Claude Code then Codex, using `setup_edit_capture status "" <agent>`:

| Situation | Result |
|---|---|
| Codex setup did not run (`CODEX_SETUP_ACCEPTED` is 0) | Codex is left out, without a message |
| Codex setup ran but there is no `.codex/config.toml` | One line: not offered, and why |
| `installed` | One line: already installed. For Codex it adds that recording needs the hook to be accepted in Codex |
| `disabled` | The same line, plus the setting that keeps hooks off. For Codex it names both requirements (step 4) |
| `ambiguous:…`, `invalid:…`, unknown | Warning with the reason, not asked, file unchanged |
| `missing`, no terminal | One line with that agent's flag. Never installs |
| `missing`, terminal | Asked |

If at least one agent is to be asked, print the shared explanation once: what is recorded (path, tool, time, session, machine, process, task, no content), that records stay on this machine in `.aitask-gates/`, and that a hook goes into a shared project file and so applies to everyone who uses the project.

Then for each agent:

- **Claude Code:** names `.claude/settings.json` and the cost of about 0.2 seconds per edit. `Enable edit capture for Claude Code? [y/N]`
- **Codex:** names `.codex/config.toml` and says, before the question, that Codex records nothing until each user has reviewed and accepted the hook. The next Codex start in the project stops at "Hooks need review" and waits, also when the framework starts it. `Enable edit capture for Codex? [y/N]`

Yes runs `( setup_edit_capture install full <agent> ) || true` immediately. Anything else, including Enter and end of input, means No and prints the flag for later. Each question starts with an empty answer, so the first answer can never count for the second. The subshell and `|| true` keep a failure for one agent away from the other.

### 4. Messages and help

- `setup_edit_capture`: print "For Codex sessions as well: ait setup --with-codex-edit-capture" only for the standalone command, since the full setup now asks.
- `_edit_capture_disabled`: "Edits are recorded once that setting is removed" is wrong for Codex, because the hook must also be accepted. For Codex it now says that two things are needed: the setting removed, and then the hook accepted by each user in Codex. The full setup and the standalone flag share this function, so both are corrected. The Claude Code text stays.
- Update the comments above `setup_edit_capture` and `offer_edit_capture`.
- `usage()`: a full setup in a terminal asks about both agents (default No), and about Codex only when its setup ran.

### 5. Tests

Both files drive the **real** `setup_code_agents` at a real terminal through `tests/lib/pty_drive.py`. Only `_is_agent_installed` is replaced.

`tests/test_edit_capture_setup.sh` (Codex not installed): the existing question cases with the new wording. The Codex question never appears, also when a `.codex/config.toml` exists, and that file does not change.

`tests/test_codex_edit_capture_setup.sh` (new section, scratch project with the Codex staging files):

- **Fresh project:** the prompts come in this order: session hook, Codex install, question server, Claude Code capture, Codex capture. The review warning stands between the last two questions. The run goes from `snapshot_pre_setup_dirty` to `commit_framework_files`, and the commit contains both settings files.
- **All four answers:** only the selected file gets a hook. Everything else in both files stays the same (compared as parsed data, because the Codex merge rewrites the layout).
- **Yes, then Enter:** Claude Code gets `y` and Codex only Enter. Claude Code is installed, Codex is not. This catches a reused first answer and a wrong default.
- **Rerun:** installed agents are not asked again. With one installed, only the other is asked.
- **Codex left out:** the user declines the Codex setup, or its staging files are missing. The existing config is unchanged.
- **No config file:** Codex setup accepted, but no config was created. Says so and does not ask.
- **No terminal:** neither hook is installed, and both flags are named.
- **One agent fails:** a changed Claude Code entry, or a read-only `.claude/settings.json` after a Yes, still leaves the Codex question and install working. A changed Codex entry leaves Claude Code working.
- **OpenCode after it:** with OpenCode present and a malformed `opencode.json`, both questions come before "Install OpenCode skills and config?", and both accepted hooks are installed whatever OpenCode's setup does.
- **Hooks off for Codex** (`hooks = false`): installed, and the setting stays. The message names both requirements, removing the setting and accepting the hook, in the full setup, on a rerun and with the standalone flag. It no longer says that removing the setting is enough.
- The user's own Codex folder is never created.

The existing standalone install, status and remove assertions stay unchanged.

### 6. Documentation

- `setup-install.md`: step 11 and the "Edit capture" section describe the two questions, when Codex is asked, and the review in Codex. Remove "The full `ait setup` does not ask about it".
- `who-edits.md`: the "Turned on by" row and both agent sections, with the new question wording and position. The `disabled` paragraph for Codex names both requirements.
- `adding_a_new_codeagent.md` §17d: `offer_edit_capture` comes directly after the setup of the agents it covers (Claude Code, Codex). A new agent that supports edit capture goes above it. Any other agent goes below it, so that its failure cannot cost the user these questions. All stay above `prune_retired_skills`.

## Verification

Run in parallel, each with its own exit status:

```bash
bash tests/test_edit_capture_setup.sh
bash tests/test_codex_edit_capture_setup.sh
bash tests/test_setup_questions_server.sh
bash tests/test_session_hook_install.sh
bash tests/test_setup_hooks_only.sh
bash tests/test_agent_instructions.sh
bash tests/test_data_branch_setup.sh
bash tests/test_setup_git.sh
bash tests/test_headless_prerender_delivery.sh
bash tests/test_codex_entrypoints_tool_mapping.sh
shellcheck .aitask-scripts/aitask_setup.sh   # no new findings compared with HEAD
(cd website && python3 check_links.py --build)
```

- **Negative control:** in a scratch copy, put the old call position and the old function back. The new order, Codex and failure cases must fail. Two smaller ones: placing the call after OpenCode must fail the OpenCode case, and reusing the first answer must fail the "Yes, then Enter" case.
- Read one full terminal transcript to check the wording.
- **Check asked for by t2554_6:** after the first edit of a tracked file here, `./ait who-edits -- <path>` should list it under "Observed edits" with t2554_7. If the row is missing or names another task, report it.

**For a follow-up, not fixed here:** `merge_opencode_settings` ends the whole `ait setup` on a malformed `opencode.json`. It is recorded in the final notes as an upstream defect.

Then review, commit and archive as in **Step 9 (Post-Implementation)** of the task workflow. Work is on the current branch, so there is no merge. The parent task and t2554_6 stay active.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-28 12:50)
- **Requested by user:** (1a, blocking) A failed write of the Codex skill wrappers ends the setup before the Claude Code question. Guard those writes, offer Claude Code only, then pass the failure on. Only this failure, with one regression case. (2, follow-up) The full-setup preservation check drops the whole `PostToolUse` list, so it cannot see a lost handler of the user's own.
- **Changes made:** Both were verified and fixed.
  - 1a: reproduced against HEAD (HEAD asks about Claude Code before `cp` fails, the new order did not). `setup_codex_cli` keeps the status of the first failed `mkdir` or `cp` for `.agents/skills/`, calls `offer_edit_capture` with a local `CODEX_SETUP_ACCEPTED=0`, says why setup stops, and returns that status.
  - 2: `others` now leaves out only setup's own entry, and both files start with an unrelated handler for the same event.
- **Files affected:** `.aitask-scripts/aitask_setup.sh`, `tests/test_codex_edit_capture_setup.sh`
- **Controls:** without the offer, without the local 0, and with an install that loses the user's handler, the new checks fail (3 each).
- **Left for later in this round, fixed in Change Request 3:** a read-only `.codex/instructions.md`, and a file in place of the `.codex/rules` folder.

### Change Request 2 (2026-12-28 13:05)
- **Requested by user:** (blocking) A read-only `AGENTS.md` or `CLAUDE.md` ends the setup before both questions, while HEAD asked about Claude Code first. Move both updates after the questions, keep them unconditional and keep their failure reporting, and cover both files with one parameterized test.
- **Changes made:** Reproduced for both files. In `setup_code_agents`, `update_agentsmd` and `update_claudemd_git_section` now run directly after `offer_edit_capture` and before OpenCode's setup. After OpenCode, a malformed `opencode.json` would have cost the project these updates.
- **Files affected:** `.aitask-scripts/aitask_setup.sh`, `tests/test_codex_edit_capture_setup.sh`
- **Control:** the new cases fail on the version before this change (4 checks).
- **Side effect:** when the Codex setup itself fails and ends the run, the two instruction files are updated on the next run. Before, they were updated ahead of it.

### Change Request 3 (2026-12-28 13:35)
- **Requested by user:** (1, blocking) A read-only `.codex/instructions.md` or a file in place of `.codex/rules` ends the setup before the Claude Code question. Share the fallback or reorder, without switching off errexit broadly or weakening the instruction writer's own error stop. (2, follow-up) The instruction file test depends on English system messages.
- **Changes made:** Both were verified and fixed.
  - 1: the fallback is now the helper `_codex_setup_failed <status> <what>`. All unguarded writes of `setup_codex_cli` use it: the skill wrappers, the `.codex` folder (found while checking), `.codex/instructions.md` and `.codex/rules/`. `insert_aitasks_instructions` is unchanged and runs in a subshell with its own errexit. The simple form, `insert ... || rc=$?`, was measured: after a failed `awk` it goes on, empties the file and reports success.
  - 2: the test now checks the file name and the order. It passes with `LC_ALL=en_US.utf8 LANGUAGE=de`.
- **Files affected:** `.aitask-scripts/aitask_setup.sh`, `tests/test_codex_edit_capture_setup.sh`
- **Controls:** the version before this change fails 9 checks, the simple form of the instruction write fails 4.
- **Behaviour:** after any of these failures Codex is not offered, because its setup is incomplete.

## Final Implementation Notes
- **Actual work done:** `offer_edit_capture` asks about Claude Code and Codex in one section, both default No, and installs each accepted hook at once through `setup_edit_capture`. `setup_code_agents` now runs in this order: Claude Code permissions, session hook, Codex setup, edit capture questions, `AGENTS.md` and `CLAUDE.md`, OpenCode, pruning. Codex is asked about only when its setup was accepted in the same run (`CODEX_SETUP_ACCEPTED`) and its config exists. The Codex message for `hooks = false` names both requirements, also for the standalone flag. Help, two website pages and one contributor document describe the new behaviour.
- **Deviations from plan:** Moving the call later exposed the Claude Code question to failures that used to come after it. Three review rounds closed this: `_codex_setup_failed` asks about Claude Code when a write of the Codex setup fails, and the two instruction files are now updated after the questions. The documentation also says that setup leaves a settings file uncommitted if it already had uncommitted changes.
- **Files added during implementation:** None
- **Issues encountered:** `insert ... || rc=$?` switches off errexit inside the called function. After a failed `awk`, the instruction writer then went on and emptied the file. It runs in a subshell with its own errexit instead. A test must not put a fake program in `$RUN_TMPDIR/bin`, because that folder is on the test's `PATH` for good.
- **Key decisions:** After a failed Codex setup, Codex is not offered, because its setup is incomplete. The instruction files are updated before OpenCode's setup, so a malformed `opencode.json` cannot cost the project these updates.
- **Documentation review:** `website/content/docs/commands/setup-install.md`: level=findings:1, prose=findings:1, reader=not-run(not-beginner), claims=ok; both findings are in older text about other features and were left. `website/content/docs/commands/who-edits.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok. `aidocs/framework/adding_a_new_codeagent.md`: level=findings:1 (no depth field, like the other contributor documents, left), prose=ok, reader=not-run(untagged), claims=ok.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_setup.sh:5758 — merge_opencode_settings ends the whole ait setup on a malformed opencode.json: the Python call in an unguarded assignment fails under set -e, before any message names the file`
- **Notes for sibling tasks:** The live check asked for by t2554_6 worked: in a session started after edit capture was turned on here, the first Edit of a tracked file showed up in `ait who-edits` as `t2554_7 probably`, and as `confirmed` with `--fetch`. Edits made through shell scripts were not recorded, as documented. For setup changes, `tests/test_codex_edit_capture_setup.sh` drives the real `setup_code_agents` at a terminal; `full <answer>...` and `codex_fails` are the helpers to reuse. Detecting the Codex review screen in the monitor stays with t2653.
