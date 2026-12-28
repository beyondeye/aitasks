---
Task: t2554_5_remaining_edit_adapters.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_6_coordination_and_retrospective.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_1_comment_guidance.md, aiplans/archived/p2554/p2554_2_edit_hook_feasibility.md, aiplans/archived/p2554/p2554_3_first_observed_edit.md, aiplans/archived/p2554/p2554_4_concurrent_use_evaluation.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-27 12:48
---

# t2554_5: record Codex edits for `ait who-edits`

## Context

`ait who-edits` shows which agent session changed a file. Today it only sees Claude Code edits. The evaluation in t2554_4 ended with the decision to expand. This task adds Codex, and records why OpenCode stays unsupported.

**Decisions by the user (2026-12-25)**
- Codex only. OpenCode is documented as unsupported, with evidence and an offline test.
- At most 12 live turns, failed runs included. The Claude Code turn in the mixed run counts too.

**What checking the old plan changed**
- Codex is now 0.179.0 (the probe used 0.178.0). A live check on 0.179.0 is needed.
- Codex runs a project hook only after the user has reviewed and accepted it. Setup cannot do that for them.
- Codex session ids start with a timestamp. Two sessions started within about a minute share the 8 characters that `who-edits` prints.
- In a normal launch all OpenCode sessions share one service process. Its environment names the pane that started it, not the pane that made the edit.

**What we give up**
- OpenCode edits, and Codex edits made through the shell.
- Codex patches that fail or are refused: Codex sends no event. In both partial patches of the earlier probe nothing was written either.
- Task names for Codex sessions that run through its shared daemon, and probably for npm installs, where a Node process owns the pane. Those edits are listed without a task.
- No question about Codex in the full `ait setup`. It is a flag only.

## Files to change

- `.aitask-scripts/lib/edit_observations.py`
- `.aitask-scripts/lib/claude_edit_hook.py`
- `.aitask-scripts/lib/codex_edit_hook.py` (new)
- `.aitask-scripts/aitask_edit_hook.sh`
- `.aitask-scripts/aitask_setup.sh`
- `tests/test_edit_observations.py`
- `tests/test_who_edits.sh`
- `tests/test_edit_capture_setup.sh`
- `tests/test_codex_edit_capture_setup.sh` (new)
- `tests/test_edit_hook_probe.sh`
- `tests/lib/edit_hook_live.py`
- `tests/lib/edit_field_trial.py`
- `tests/data/edit_hooks/codex_apply_patch.json` (new)
- `tests/data/edit_hooks/README.md`
- `website/content/docs/commands/who-edits.md`
- `website/content/docs/commands/setup-install.md`
- `aidocs/framework/file_claims.md`
- `aidocs/framework/edit_attribution_evaluation.md`
- `aidocs/framework/edit_hook_feasibility.md`

## Implementation

### Pre-phase (risk mitigations)

1. [codex_event_check] Before any product code: in a scratch project of the live harness, add a hook to the project's `.codex/config.toml` that saves its event, and run one Codex 0.179.0 turn that edits one file. Confirm that a project hook runs beside the harness's own hooks, that the hook process sits below the pane's Codex process, and note the event fields and the success text. If the hook does not run or no path can be read, stop and come back with a revised plan. If only the wording differs, use the observed text in step 1.

### 1. Capture (`edit_observations.py`, `aitask_edit_hook.sh`)

- The wrapper takes an optional agent argument: none means Claude Code, `codex` means Codex. Anything else is one line on stderr and exit 0. Installed Claude Code entries stay valid unchanged.
- `TOOLS` becomes a map: `claudecode` → `Edit`, `Write`; `codex` → `apply_patch`. `record_problem()` and `merge()` use the record's own agent.
- New reader for a Codex event. It accepts only `PostToolUse` with tool `apply_patch`, and skips the event when `tool_target_is_remote` is true or the response is not Codex's success text.
- The patch must start with `*** Begin Patch` and end with `*** End Patch`. Only the lines `*** Add File:`, `*** Update File:`, `*** Delete File:` and `*** Move to:` are read, never the content lines. A move records both paths. Relative paths start at the event's `cwd`.
- Each path is resolved with the existing `resolve_destination()`, whatever directory the agent is in. Paths in the main or an integration checkout are recorded. Paths in a task's own worktree, outside the repository or of unknown role are skipped without hiding the others. One path that cannot be stored costs one stderr line, not the whole patch.
- The identity is read once per event. There is one store write per checkout. Role lookups are cached per directory, so a large patch stays inside the hook's 5 seconds.
- `acting_agent()` takes the expected agent and still stops at the nearest one. A Codex process that is the shared daemon (`app-server` as its first argument, or an executable under `app-server-daemon/`) gives the new lock state `shared_service`: no task, with its own reason text.
- The "installed exactly as shipped" check asks the helper of the agent that sent the event.

### 2. Lookup

- Rows say `Claude Code` or `Codex`. Naming, evidence levels and order stay the same for both.
- For Codex the row shows the last 8 characters of the session id, as `session …1a2b3c4d`, because the first 8 can repeat.
- Usage text and reasons no longer speak of Claude Code only.

### 3. Install, status, remove (`codex_edit_hook.py`, `aitask_setup.sh`)

- New flags `--with-codex-edit-capture`, `--no-codex-edit-capture` and `--codex-edit-capture-status`. Each runs alone. The three existing flags and their output do not change.
- `setup_edit_capture` gets an agent parameter for the file, helper and messages. It keeps the `ait_cas_rewrite` write from `lib/registry_cas.sh`.
- The helper has the same commands, exit codes and status words as `claude_edit_hook.py`, and reuses its `entries()`, which gets the expected entry as a parameter.
- Entry, added as text at the end of `.codex/config.toml`:

  ```toml
  [[hooks.PostToolUse]]
  matcher = "apply_patch"

  [[hooks.PostToolUse.hooks]]
  type = "command"
  command = '"$(git rev-parse --show-toplevel)/.aitask-scripts/aitask_edit_hook.sh" codex'
  timeout = 5
  ```

- Removal finds the entry by its table headers, so it also works after a full setup has rewritten the file. Comments outside the entry stay.
- **Safety rule for both:** the new text must parse to the old settings plus or minus exactly this entry. Otherwise setup refuses and leaves the file as it was.
- It also refuses when the entry was edited, when `.codex/hooks.json` names the script, when the TOML is invalid, or when there is no `.codex/config.toml` ("run `ait setup` for Codex first").
- Status is `disabled` when the project sets `[features] hooks = false`.
- After an install, setup says that Codex asks for a review of the hook at its next start, that nothing is recorded until it is accepted, and that `installed` does not mean accepted. Setup never reads or writes the user's own Codex folder.
- A successful `--with-edit-capture` mentions the Codex flag when `.codex/config.toml` exists.

### 4. OpenCode stays unsupported

- An offline test builds the shared-service layout: a pane process that holds a task lock, an OpenCode service started below it, and an edit event from another session. Neither the lock holder nor the service may be named.
- The guide gives the reason in one sentence. `file_claims.md` holds the evidence, including that only a `--standalone` start could be matched.

### 5. Tests

- **Unit (`test_edit_observations.py`):** add, update, delete, move, several files; relative path; content lines that look like headers; damaged patch; failed response; remote target; one bad path among good ones. Destinations: main, integration, own worktree, the same relative path in both trees, and both directions between trees. Daemon and nested agents. Codex and Claude Code records on one path stay separate.
- **Late callback (`test_edit_observations.py`):** runs the shipped Codex `capture()` and `lookup()`. One process holds t42, edits, then switches to t43, and only then does the callback arrive.
  - With a changed hook entry (`async`, or another timeout) the edit is stored as `delivery_unverified`. The lookup shows the edit with "no task" and names neither t43 nor t42, both offline and with `--fetch` against a local bare remote that holds the lock history.
  - Control: the same sequence with the exact entry does name t43. This shows that the test can catch the wrong name, and why the exact entry is trusted only if the live barrier holds.
- **Setup (`test_codex_edit_capture_setup.sh`):** install and remove restore the exact bytes; existing hooks, comments and the question server survive; install, full config merge, status, remove; every refusal leaves the file unchanged; Claude Code and Codex capture installed together and removed one by one; a file that changes during setup.
- **End to end (`test_who_edits.sh`):** a Codex event through the real wrapper; a missing component or a full store never fails the edit; `AIT_EDIT_CAPTURE=0`.
- Existing Claude Code assertions stay as they are. If one has to change, that is a regression to explain.

### 6. Live check (at most 12 turns, small models, isolated scratch project)

The existing harness is adapted. It gets no new way to match edits to sessions, no stored state and no extra turns. All runs, the cost run included, use one ledger file and `--budget 12`.

| Run | Turns |
|---|---|
| Pre-phase `codex_event_check` | 1 |
| `who_edits` with two Codex sessions on one file and a task switch, twice | 4 |
| `who_edits_mixed`: Codex switches tasks, Claude Code edits the same file | 2 |
| `who_edits_patches`: several files, move, delete; then one patch across the shared checkout and a worktree | 2 |
| `cost_codex`: one pair, hook on and off | 2 |
| Reserve | 1 |

**Names (`who_edits`)**
- `observed_rows()` reads both agents' rows, and the expected session labels use the same rule as the command: first 8 characters for Claude Code, last 8 for Codex.
- A run passes only when `as_expected` is true. Missing rows, missing names and sessions that could not be told apart now fail the run. Before, they were only reported.
- Codex uses different call ids in its hook and its transcript. For Codex the id comparisons (missed, repeated, late) are skipped and reported as not comparable.

**Does Codex wait for its hook? (same runs, no extra turn)**
- The first session is held after its first edit by the existing `hold_after` barrier, while the harness moves it to another task. Right before the release, the file of its next edit must still be unchanged, and the hold must not have expired.
- The first observation must name the original task, and the edit after the release the new one.
- This barrier is the only evidence that Codex waits. The late-callback test in step 5 covers the other half: what the command does when waiting is not assured.
- The existing `replay:codex` cases stay as they are, as evidence about the probe's candidate rules. Some of those rules name the later task on purpose, and the replay never runs the shipped capture or lookup, so it proves nothing about them.
- **If waiting cannot be shown, no Codex edit gets a task name.** Every Codex edit is then stored as `delivery_unverified`, and the guide says so.

**Cost (`cost_codex` in `tests/lib/edit_field_trial.py`)**
- A scenario of its own. The registered `cost` stays as it is: it needs six turns, switches the Claude Code hook and counts Claude's `Edit` calls.
- One pair with 10 patches per session, one file each. It switches the real hook with `--with-codex-edit-capture` and `--no-codex-edit-capture`, and checks the status each time.
- A small reader takes start, end, path and success of each `apply_patch` call from the Codex transcript. The existing `usable_edits()` and `cost_figures()` then require a stored record inside each call with the hook on, and none with it off.
- One pair is reported as one pair, without a claim about spread. If fewer than 8 edits per side are usable, the live cost is "not measured" and the offline timing stands alone.
- The reader and the pair rules get offline tests with a synthetic transcript, in `tests/test_edit_hook_probe.sh` beside the existing ones.

A wrong task name in any run stops the work: fix the cause before going on. If the budget runs out, the remaining cases are reported as untested. One sanitized event (no content, no real paths) is kept as a fixture.

### 7. Documentation

- `who-edits.md`: a support table (agent, version checked, operations, how to install, measured cost, not covered), the Codex review step, and the wording that now names two agents.
- `setup-install.md`: the Codex flags.
- `file_claims.md`: record fields, the new lock state, the session label, the OpenCode evidence.
- `edit_attribution_evaluation.md`: the live results, with what was measured, excluded and untested.
- `edit_hook_feasibility.md`: a dated section "Update: shipped support" with a table for each agent and way of starting it: supported, unsupported or untested, the version checked, the best level and the measured latency. It links to the evaluation for details. The probe's own measurements and versions stay unchanged, and its support table links to the new section.
- Send the remaining gaps to t2554_6 with `./ait note`.

### Post-phase (risk mitigations)

1. [codex_review_prompt_check] In the scratch project, start Codex the way the framework starts it, with the shipped hook installed but not accepted, and without a prompt (no turn). Record what the screen shows, whether it waits for an answer, and that the hook has not run. Do not accept the hook. Make the setup message and the guide say exactly what was seen.

## Verification

```bash
bash tests/run_all_python_tests.sh tests/test_edit_observations.py
bash tests/test_who_edits.sh
bash tests/test_edit_capture_setup.sh
bash tests/test_codex_edit_capture_setup.sh
bash tests/test_edit_hook_probe.sh
bash tests/test_setup_questions_server.sh
bash tests/test_setup_agent_config_seeds.sh
shellcheck .aitask-scripts/aitask_setup.sh .aitask-scripts/aitask_edit_hook.sh
(cd website && python3 check_links.py --build)
```

- The live runs of step 6: every naming run matches the expected rows exactly, the barrier check holds, and the personal Codex and Claude Code configuration is unchanged before and after.
- Offline timing of the hook for a patch with 1, 10 and 50 files.

Then review, commit and archive as in Step 9 of the task workflow. The parent task and the other children stay active.

## Risk

### Code-health risk: medium
- The capture and lookup code is shared, so a mistake could change what Claude Code users see · severity: medium · → mitigation: none (existing Claude Code tests stay unchanged, and the mixed live run)
- Setup edits `.codex/config.toml`, a shared file that a full setup also rewrites · severity: low · → mitigation: none (the safety rule in step 3)

### Goal-achievement risk: medium
- The exact event and success text of Codex 0.179.0 are not confirmed yet. If they differ, nothing would be recorded · severity: low (residual: a later Codex version may change them) · → mitigation: inline pre-phase codex_event_check
- Codex holds the hook back until the user accepts it, and its review question may stop an agent that the framework starts · severity: medium (residual: the user must still accept it once) · → mitigation: inline post-phase codex_review_prompt_check

### Planned mitigations
- timing: pre-phase | name: codex_event_check | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement, unconfirmed Codex 0.179.0 event and success text | desc: One live Codex turn that confirms the project hook runs and shows its event before code depends on it
- timing: post-phase | name: codex_review_prompt_check | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement, the hook review may hold up a started agent | desc: Start Codex without a turn and with an unaccepted hook, then document what the user sees

## Final Implementation Notes

- **Actual work done:** `ait who-edits` records and names Codex `apply_patch` edits beside Claude Code's. Steps 1 to 7 and both risk mitigations are done.
  - Pre-phase `codex_event_check` (1 turn): a project hook runs beside other hooks, below the pane's own Codex process. A failing patch gives no event.
  - Post-phase `codex_review_prompt_check` (no turn): with the shipped hook not accepted, Codex 0.179.0 stops at its start at "Hooks need review" and waits. Nothing was recorded. The setup message and the guide say so.
  - Live runs, 12 of 12 turns: two runs of two Codex sessions with a task switch, one mixed with Claude Code, one with patches (several files, move, delete, two trees), one launched as the framework does. Every row, name and level matched, the barrier held, the personal configuration was unchanged.
  - Offline timing, p50 at a load of about 3: 139 ms for 1 file, 194 ms for 10, 321 ms for 50, 275 ms for 200 files with 4000 already stored.
- **Deviations from plan:**
  - The live cost of the Codex hook is not measured: the session without the hook put its ten edits into one patch, so no pair was usable. The rule for this was in the plan. With the hook on, 10 patches had a median of 249 ms.
  - The reserve turn went to a launch without `--no-daemon`. All other runs passed that flag, and the framework does not.
  - `tests/data/edit_hooks/codex_apply_patch.json` was not kept: the fixture rules of that folder refuse patch text. The two recorded events, with ids and folder replaced, are in `tests/test_edit_observations.py`.
  - `tests/test_edit_capture_setup.sh` is unchanged. The checks for both agents together are in `tests/test_codex_edit_capture_setup.sh`.
  - `bash tests/run_all_python_tests.sh <file>` runs the whole suite serially. The unit tests were run with `python -m pytest -q <file>` instead. The full Python suite passed once at the end (16292 and 67 tests).
- **Files added during implementation:** None
- **Issues encountered:** Removing the entry from a file that held nothing else gave an empty text, which the shared writer takes for a failed one. A newline is left instead. Two stand-ins in `tests/test_edit_observations.py` had to accept an argument; no existing assertion changed.
- **Commit note:** `tests/test_who_edits.sh` also held an uncommitted hunk of t2644 (four lines at the top). It was left out of the commit and stays in the working tree.
- **Key decisions:** Only an entry equal to the shipped one is trusted. A Codex app-server is never named (`shared_service`). Codex sessions are shown by the last 8 characters of their id. No question in the full `ait setup`.
- **Documentation review:** `who-edits.md` and `setup-install.md`: level ok, prose ok, reader not run (not beginner pages), claims ok. `file_claims.md`, `edit_attribution_evaluation.md`, `edit_hook_feasibility.md`: prose ok, claims ok, one finding each (no `depth` field), left as it is: they are contributor design docs without frontmatter, like the other pages in `aidocs/framework/`.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/agent_prompt_patterns.py:320` — the monitor does not recognise Codex's "Hooks need review" screen, so an agent that waits there is not shown as waiting for input
- **Notes for sibling tasks:** For t2554_6: not covered or not tested are OpenCode, Codex on its shared app-server (offline test only), an npm install of Codex, headless runs with the shipped hook, accepting the hook in the real dialog, the live cost for Codex, and single repeated or late Codex callbacks (its call ids differ between hook and transcript). Live scenarios: `who_edits`, `who_edits_mixed`, `who_edits_patches` in `tests/lib/edit_hook_live.py` and `cost_codex` in `tests/lib/edit_field_trial.py`. A naming run now fails unless every row matches.

## Post-Review Changes

### Change Request 1 (2026-12-27 22:22)
- **Requested by user:** six concerns from a review of the change, to be verified and fixed if valid. All six were confirmed in the code.
- **Changes made:**
  1. Codex setup followed a link to a config outside the project. `codex_edit_hook.py` now refuses `config.toml` or `hooks.json` when `.codex` or the file leads out of the project, for status, install, remove and for the copy that the shared writer passes. The shared writer is unchanged. A link inside the project still works.
  2. A busy or damaged record of one checkout cost the other checkout's edit. Each checkout is now written on its own. A failure is one line on stderr that names the checkout. `capture()` returns "" when nothing was stored.
  3. Lookup and Claude Code capture failed when `codex_edit_hook.py` was missing. It is now loaded only when a Codex edit is recorded.
  4. A wrong name did not stop later live runs. It now ends the batch like a guard change. This includes an answer about another path, and a name on the file in the task's own worktree, which was not judged before.
  5. The guide called offline figures "added time per edit" for Codex. They are now labelled as offline run time, and the live value as not measured.
  6. The patch run could pass without the planned patches. It now compares each patch's files with the plan and is inconclusive otherwise. The saved live run was judged again with this rule and did make the planned patches. This item was marked as a follow-up, but it was small.
- **Checks:** each new test fails when its fix is undone in a scratch copy. No further live turn was used.
- **Files affected:** `codex_edit_hook.py`, `edit_observations.py`, `edit_hook_live.py`, `test_codex_edit_capture_setup.sh`, `test_edit_observations.py`, `test_who_edits.sh`, `test_edit_hook_probe.sh`, `who-edits.md`, `file_claims.md`
- **Concern resolutions:** offline figures: fixed in `who-edits.md`. Links out of the project: fixed in the code, stated in `who-edits.md`. One record per checkout: stated in `file_claims.md`.

### Change Request 2 (2026-12-28 09:53)
- **Requested by user:** `merge()` checked the whole record twice for every file of a patch, so a large patch on a large record exceeded the hook's 5 seconds. Confirmed: 200 files on 4000 stored ones took 10.5 s (median) through the real hook.
- **Changes made:** `merge()` takes all paths of one edit and checks the record once before and once after. The same case now takes 0.28 s. What is refused and how older events are handled did not change. The offline figures were measured again. t2619 stays a separate optimization.
- **Checks:** a new test allows at most two checks whatever the patch size, and fails with the old loop. Another covers late events inside a patch.
- **Files affected:** `edit_observations.py`, `test_edit_observations.py`, `edit_attribution_evaluation.md`, `edit_hook_feasibility.md`, `who-edits.md`
- **Concern resolutions:** offline figures: replaced in all three pages.
