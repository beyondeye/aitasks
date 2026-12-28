# Edit-hook probe fixtures

Evidence for `aidocs/framework/edit_hook_feasibility.md`: what a native edit
completion reports in Claude Code, Codex and OpenCode, and which rule can name
the task behind it. Checked by `tests/test_edit_hook_probe.sh`.

| File | Content |
| --- | --- |
| `trials_claude.json`, `trials_codex.json`, `trials_opencode.json` | Live trials, one per line, grouped by the agent that was launched. Failed and unusable trials are kept. |
| `replays.json` | Synthetic deliveries (`source: synthetic`): another process, a reused pid, a duplicate, no remote, a delayed lookup, a released claim. |
| `ownership.json` | Synthetic: claims, releases, a switch, a resume, a slow clock and another machine's lock, through the real lock script and read back from five sources. `reachable: false` marks the state that only the harness produces. |
| `results.json` | Evidence-level totals (proven edits only), all live identity events by outcome, cost, and the qualification of every candidate, computed from the files above. |
| `schema.json` | Required trial keys, allowed event keys, longest allowed string, and the fixed words a value may consist of. |
| `opencode_probe_plugin.js` | Probe plugin, copied into a disposable project only. |

## What an event may hold

Event and tool names, field **names and types**, short outcome words, hashed
ids, destinations as tokens (`$SHARED/src/a.txt`, `$TASKWT/…`, `$FENCED/…`),
times, and facts about the process tree. Never file content, patch text,
prompts, transcripts, environment values or real paths. The helper reads the
payload in memory and writes only the sanitized record. Process ids are used
during capture and not stored. Host names are compared in memory and not stored
either.

The test also looks for the name of the user who runs it: alone, as `name@host`
or `key=name`, and as part of a real path. A name that equals a fixed word, such
as `claude`, is ignored when it stands alone. Add new fixed words to `words`.

`truth` and the before/after hashes come from the harness, not from the agent.
The test recomputes `rules` from `evidence`, then `judged` from both, and refuses
a fixture where they disagree.

## Operation verdicts

| Verdict | Meaning |
| --- | --- |
| `reported` | The file holds the expected result and one event named it. |
| `missed` | The edit landed through the native tool, with no event. Expected in `coexist_*`, where the handler is disabled or broken. |
| `bypassed` | The file changed without a native edit call, for example from a shell. |
| `silent` | A failed or refused call left the file alone and claimed nothing. |
| `noop_reported` | Identical content was written, and the agent reported success. |
| `duplicate` | The same completion arrived twice. |
| `false_success`, `wrong_path` | Disqualifying. None was observed. |
| `untested` | The evidence cannot decide it: not attempted, or several attempts on one file. |

## Running live trials

They start real agents on your own account, so they are opt-in and budgeted:

```bash
AITASKS_EDIT_HOOK_LIVE=1 AITASKS_EDIT_HOOK_NEW_LEDGER=1 \
AITASKS_EDIT_HOOK_LEDGER=/path/ledger.jsonl AITASKS_EDIT_HOOK_OUT=/path/out \
AITASKS_EDIT_HOOK_RUNS="switch:claude tui1:codex" \
bash tests/test_edit_hook_probe.sh
python3 tests/lib/edit_hook_probe.py summarize /path/out tests/data/edit_hooks /path/ledger.jsonl
```

Both paths are required and must be kept between runs. Set
`AITASKS_EDIT_HOOK_NEW_LEDGER=1` on the first run only: it creates the ledger and
refuses an existing one. Every later run refuses a missing ledger, so a mistyped
path cannot start a new budget.

Scenarios: `canary`, `operations`, `switch`, `switch_tui`, `manual`,
`nested_same`, `nested_other`, `resume`, `destinations`, `subagent` and
`who_edits` (Claude), `who_edits`, `who_edits_mixed` and `who_edits_patches`
(Codex; the mixed one also starts Claude), `tui1` to `tui6`,
`coexist_off`, `coexist_broken`, `coexist_slow`, and, without
an agent, `replay`, `ownership` and `bench`. Set `AITASKS_EDIT_HOOK_WAVE=2` after
the first 15 turns per agent. The ledger refuses turn 121.
`AITASKS_EDIT_HOOK_BUDGET=<n>` sets a lower limit for the whole ledger, and
`AITASKS_EDIT_HOOK_MODEL=<id>` another Claude model.

### Field trial

`tests/lib/edit_field_trial.py` adds scenarios that ask whether `ait who-edits`
helps. They need Claude, except `cost_codex`. The findings are in
`aidocs/framework/edit_attribution_evaluation.md`.

| Scenario | Turns | Content |
| --- | --- | --- |
| `field` | 2 | Two agents on one file. Each looks up seven files before any commit and says whom to contact. |
| `field_more` | 4 | The same, then a session without capture, a partial and a full commit, and a later session. |
| `field_dest` | 1 | From a task's own worktree: a shared file, and the file of the same name there. |
| `field_guided` | 2 | Two open agents and a person. Prints `GUIDED_READY:` with an attach command and waits up to 45 minutes. |
| `cost` | 6 | The shipped hook on and off, three pairs. |
| `cost_codex` | 2 | The shipped Codex hook on and off, one pair. |

- Results go to the output folder and are not committed: they hold real paths.
- A wrong writer name ends the batch with a `guard_stop` file, like a guard change.
- A run that did not follow the planned order is marked `invalid` with its reasons.
  Its printed names are still checked.
- `field_guided` shows no `ait who-edits` output before all Git-only answers are
  saved. Input to an agent's window would spend a turn.

Each agent runs on a private tmux server, in a private mount namespace:

- The trial has a home folder of its own, mounted over the real one. It holds a
  synthetic `.claude.json` that trusts only the scratch folders, and the real
  `.claude`, `.codex`, `.opencode`, `.config`, `.local`, `.cache` and (read-only)
  `.aitask` and `.aitasks`. Nothing else from the real home is visible, so no
  trial can reach the real `~/.claude.json`.
- `~/.codex/config.toml` is covered by a synthetic file that trusts only the
  scratch folders, and `~/.codex/hooks.json` by an empty one. Claude settings,
  `~/.config/opencode` and `~/.config/aitasks` are read-only.
- `~/.claude/backups` and the Codex daemon directories are hidden, and OpenCode
  always runs `--standalone`.
- Credentials are read in place and never copied.
- Hashes of the protected files, trust grants and the pids of shared services
  are compared before and after each trial. A difference ends the whole batch and
  leaves a `guard_stop` file in the output folder. No live trial starts with that
  folder until someone has checked the change and removed the file.

**Covers that can be lost:** a cover or read-only mount on a single file
(`config.toml`, `hooks.json`, `settings.json`, `settings.local.json`) disappears
when a program outside the trial replaces that file by rename. The harness cannot
prevent this. A cover lost before the agent starts refuses the start. Later, every
poll of the harness (five per second) looks for a lost cover. When it finds one,
or cannot read the mounts of a running trial, it stops all running trials and ends
the batch with a `guard_stop` file. The check is best effort: a step of the
harness that blocks between two polls delays it.

Only files that exist are covered. If an agent creates one that was missing, such
as `config.toml`, it lands in the real folder, and the guard reports it after the
trial.

A live scenario stops before it spends a turn when the scratch folder lies inside
the home folder, or when `~/.claude` exists without a `backups` folder, which a
trial would otherwise create in the real one.

Agents still write their own session history. Without unprivileged mount
namespaces (Linux only) the live lanes skip.
