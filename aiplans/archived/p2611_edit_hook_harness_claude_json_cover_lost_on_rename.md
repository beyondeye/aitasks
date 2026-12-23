---
Task: t2611_edit_hook_harness_claude_json_cover_lost_on_rename.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2611: keep live edit-hook trials away from the real `~/.claude.json`

## Context

`tests/lib/edit_hook_live.py` runs real agents in a private mount namespace and covers `~/.claude.json` with a bind mount **on that file**. When a program outside the namespace replaces the file by rename, the kernel drops every mount on the old file, and the trial then sees the real one. A t2554_3 run wrote a scratch-project record there. Any open Claude session can cause this, so `who_edits` is switched off. t2554_4 depends on this repair.

Outcome: a trial has no path to the real `~/.claude.json`, whatever other sessions do.

## Approach

**Mount over the home folder, not over the file.** Each trial gets its own home view, a folder inside the lab:

- `.claude.json` is an ordinary synthetic file in the view. No mount can be lost, and the agent's own save-by-rename also stays in the view.
- The folders that agents need are bound from the real home: `.claude`, `.codex`, `.opencode`, `.config`, `.local`, `.cache` (writable), `.aitask`, `.aitasks` (read-only). Credentials stay in their real folder: read in place, refreshed in place, never copied.
- The view is then mounted recursively over `$HOME`. Another session's rename inside the home folder does not touch that mount.

**Files inside `.claude` and `.codex`** (`settings*.json`, `config.toml`, `hooks.json`) have the same weakness, because their mounts sit on real files. Giving those folders a view too would put a mount or link on the credentials file, and a refreshed login could then be lost. So these covers stay, and the harness **detects** a lost one, stops every running trial and ends the batch. This is best-effort detection, not prevention: the check runs on each poll of `Lab.wait()` (0.2 s), and a callback that blocks between polls delays it. The docs will say so. `~/.claude.json` does not depend on this check, because the home view protects it.

**`~/.claude/backups`** gets a private tmpfs. Claude keeps only a few backups of `.claude.json` there, so a trial could push the user's real ones out.

## Files to change

- `tests/lib/edit_hook_live.py`
- `tests/test_edit_hook_probe.sh`
- `tests/data/edit_hooks/README.md`
- `aidocs/framework/edit_hook_feasibility.md`

## Implementation steps

1. **Confirm the cause offline first.** In the scratchpad, run the current `NAMESPACE` script with a scratch `HOME` and a shell in place of the agent. Rename a new file over `.claude.json` from outside, then read and write it inside. Record the result. If the cover is *not* lost, stop and re-plan.

2. **`NAMESPACE` script** (`edit_hook_live.py`): it takes `lab` and `view`, then the command.
   ```bash
   lab=$1 view=$2; shift 2
   for d in .claude .codex .opencode .config .local .cache .aitask .aitasks; do
       [ -d "$HOME/$d" ] || continue
       mkdir "$view/$d"; mount --bind "$HOME/$d" "$view/$d"
   done
   ro "$view/.aitask"; ro "$view/.aitasks"
   mount --rbind "$view" "$HOME"
   ```
   Then the existing `ro`/`cover` lines, without the `.claude.json` mount, and `.claude/backups` added to the tmpfs loop.

   **Expected covers:** `ro` and `cover` append each target to `$view.covers` once they have protected it; the script adds `$HOME` itself. An absent optional file returns early, so it is never expected. Immediately before `exec`, every expected target must be a mount point in `/proc/self/mountinfo`. The missing ones go to `$view.lost`, and the script exits 98 without starting the agent. The expected list, not a snapshot of the final mounts, is also what step 4 compares with. So a cover lost during setup is caught too. The script also checks `[ "$HOME/.claude.json" -ef "$view/.claude.json" ]`.

3. **Launch code:**
   - Add a module function `namespace_argv(lab_dir, view, argv)` that builds the `unshare … bash ns.sh …` command, so the offline test runs exactly what a trial runs.
   - `Lab.start()` creates `home_<trial>/` and writes the synthetic `.claude.json` there, instead of the shared `claude.json`. The handle keeps the view path and is added to `lab.handles`.
   - Add `check_layout(lab_dir, home)`: it raises `Skip` when the lab lies inside the home folder, because the view would hide it. `run_batch` calls it for live scenarios, inside its `try` and **before the scenario function starts**. No scenario can then reserve a turn first; `nested` reserves the inner agent's turn before it calls `Lab.start()`.

4. **Lost-cover check in the existing waits:**
   - `lost_covers(handle)` returns the content of `$view.lost`, or else the targets in `$view.covers` that are missing from `/proc/<pid>/mountinfo`. No record yet, or a process that has exited (pid and start time no longer match), gives an empty list.
   - `Lab.check_covers()` runs it for **every** handle in `lab.handles`. On a loss it kills the panes of all handles and raises `GuardChanged("<trial>: cover lost: …")`, which already ends the batch and leaves `guard_stop`.
   - `Lab.wait()` calls it at the start of each poll, before it reads the pane status, and again after each `on_event` returns, **before** it touches the `.go` file that releases the held agent. It calls it a third time before **every** return (pane exit, interactive turn end, timeout). The namespace script can write `$view.lost` and exit 98 after the first check of a poll, and the exit status alone would hide that. `lost_covers` reads `$view.lost` first and without looking at the process, so this works when the process is already gone. While `who_edits` waits for session B inside A's callback, that inner wait therefore checks A as well. There is no thread and no separate watchdog.

5. **Offline regression tests** (`tests/test_edit_hook_probe.sh`), with a scratch `HOME` and lab under `$RUN_TMPDIR`. They skip with a message when private namespaces are unavailable; every wait has a time limit.
   - *Control (old layout):* only the file is mounted, as before this change. After a rename outside, the inside reads the other session's bytes, **and** an inside write lands in the outside file. Both are asserted by content. This is the one test that reproduces the original defect.
   - *Fix:* same rename with `namespace_argv`: the inside still reads the synthetic file. Then write inside, once in place and once by rename: the outside file keeps the other session's bytes, and both writes are in the view.
   - *Credentials:* an outside replacement of `.claude/.credentials.json` is visible inside, an inside write reaches the real file, and no file in the lab holds its content.
   - *Inner covers:* `settings.json` is not writable, and `config.toml` shows the synthetic text. `lost_covers` is empty before and names `.codex/config.toml` after a rename outside. An absent `hooks.json` is not expected and causes no refusal.
   - *Loss during setup:* a `mount` wrapper on the test's `PATH` pauses at a later mount while the test renames `config.toml` outside. The script exits 98, `$view.lost` names the file, and the command never ran.
   - *Nested wait:* two real namespaced shells stand in for A and B. A's callback waits for B, and A's cover is dropped during that inner wait. `GuardChanged` names A before the inner time limit, both panes are gone, and A's `.go` file does not exist. A second case drops the cover inside a blocking callback with no inner wait: the check after the callback raises, again without `.go`.
   - *Startup failure between check and exit:* a stub for `pane_dead` writes `$view.lost` and only then reports exit 98, so the first check of that poll saw nothing. Run through `run_batch` with a guard that never changes: `wait()` raises `GuardChanged`, `guard_stop` exists, and the next scenario does not start.
   - *Backups:* a file written to `.claude/backups` inside does not appear outside.
   - *Refusal:* with a lab inside the home folder, `run_batch` leaves the ledger unchanged and starts nothing, for `canary:claude` and for `nested_other:claude`. The control calls the `nested_other` scenario directly, without the check, on a stub lab whose `start` raises before anything is launched. It uses a disposable ledger, and `BINARIES` and `version_of` are replaced by fakes, as the existing `batch()` helper does. It asserts exactly one reserved turn, for the inner agent.
   - *Existing batch tests:* `FakeLab` gets a scratch `dir` for the layout check, and these tests use a scratch `HOME`, so a `TMPDIR` inside the real home cannot make them refuse.
   - No offline test needs an installed agent or an account.

6. **Re-enable `who_edits`:** remove `UNSAFE` and its branch in `run_batch`, since it has no other entry. Remove the test that expects the skip.

7. **Docs, current state only.** README: replace "Known gap" with the home view, the inner covers and their detection limit. Feasibility doc: the recorded incident stays; state the confirmed cause and that the cover is repaired, and add the live result if step 8 runs.

8. **Live check (consent given for 2 Claude turns), only after every offline test passes.** `who_edits:claude`, 2 turns on the small model, with a new ledger and output folder in the scratchpad, while other Claude sessions stay open. Expect: guard clean, `wrong: []`, `as_expected: true`. This is also the first live run of the hook entry with quotes around `$CLAUDE_PROJECT_DIR`. A second run needs new consent.

### Post-phase (risk mitigations)

1. [live_canaries_other_agents] Run `canary:codex` and `canary:opencode` once each, with the ledger from step 8 (consent given for 1 turn per agent). Expect: each agent starts, edits its file, and the guard is clean. If an agent misses a home entry, add that entry to the list in step 2 and rerun the offline tests; another live turn needs new consent.

Then Step 9 (Post-Implementation): review, commit, archive.

## Verification

- `bash tests/test_edit_hook_probe.sh`: all pass, and the namespace tests did not skip on this machine.
- The original defect counts as reproduced only through the *Control (old layout)* test, which asserts the exposed content. Putting the file mount back on top of the home view is not used as evidence: that mount would sit on a lab file, so a rename outside could not drop it, and the *Fix* test would fail for another reason.
- `python3 -m unittest tests.test_edit_observations` (imports the harness) and `shellcheck tests/test_edit_hook_probe.sh` show nothing new.
- After every run, the real `~/.claude.json` has no new record for a scratch folder.

Out of scope: editing or cleaning the user's `~/.claude.json`, including the old scratch record.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
- The offline tests use a shell, not an agent. An agent may need a home entry that the view leaves out, and then its live lane would not start. Step 8 covers Claude only; Codex and OpenCode share the view · severity: low (residual — addressed by inline post-phase live_canaries_other_agents) · → mitigation: inline post-phase live_canaries_other_agents

### Planned mitigations
- timing: post-phase | name: live_canaries_other_agents | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: an agent may need a home entry that the view leaves out | desc: run canary:codex and canary:opencode once each through the new home view

## Post-Review Changes

### Change Request 1 (2026-12-23 17:00)
- **Requested by user:** three review concerns: a missing `~/.claude/backups` is created in the real home; an exited, unreaped process is reported as a lost cover; fixture paths are not quoted.
- **Changes made:** all three were reproduced first. `check_layout` refuses a home with `.claude` but no `backups` before a turn is spent, and the namespace script refuses it too. `lost_covers` treats a process without a readable mount list as gone. The fixture quotes its paths and always runs under a folder with a space; it skips the tmux part when the socket path would exceed the system limit. That test also found the launcher path unquoted in `Lab.start`, which is fixed.
- **Files affected:** `tests/lib/edit_hook_live.py`, `tests/test_edit_hook_probe.sh`, `tests/data/edit_hooks/README.md`
- **Concern resolutions:** README, backups isolation: fixed (it now states both refusals, and that only existing files are covered).

### Change Request 2 (2026-12-23 17:20)
- **Requested by user:** two review concerns: a running trial whose mounts cannot be read was silently treated as ended; the socket-length check counted characters, not bytes.
- **Changes made:** `lost_covers` tells an exiting process apart by the kernel's exiting flag and otherwise raises `Unchecked`; `check_covers` then stops the batch and names the reason. The length check uses the encoded path. Checked first: the mount list of a non-dumpable process is readable, so a hardened agent does not trigger the stop.
- **Files affected:** `tests/lib/edit_hook_live.py`, `tests/test_edit_hook_probe.sh`, `tests/data/edit_hooks/README.md`
- **Concern resolutions:** README, detection: fixed (it now names the unreadable case).

### Change Request 3 (2026-12-23 17:35)
- **Requested by user:** an unreadable `/proc/<pid>/stat` was still taken for a vanished process.
- **Changes made:** `lost_covers` reads `stat` once itself. Only "no such file" or "no such process" means that the trial is gone; any other error raises `Unchecked`. Tests cover unreadable `mountinfo`, `stat` and both, and a reused pid.
- **Files affected:** `tests/lib/edit_hook_live.py`, `tests/test_edit_hook_probe.sh`

### Change Request 4 (2026-12-23 17:50)
- **Requested by user:** when `Lab.start` cannot read a process's start time, the trial was never checked.
- **Changes made:** `lost_covers` raises `Unchecked` for a process that exists while its start time was not recorded. The test launches a real pane with that read failing.
- **Files affected:** `tests/lib/edit_hook_live.py`, `tests/test_edit_hook_probe.sh`

## Final Implementation Notes

- **Actual work done:** Each live trial gets its own home folder in the lab, with a synthetic `.claude.json`; the agents' real folders are bound into it and it is mounted over `$HOME`. The namespace script records the covers it expects and refuses the start when one is missing. `Lab.check_covers()` checks every running trial on each poll, after each callback and before each return, and stops the batch on a lost or unreadable cover. `check_layout` refuses a lab inside the home folder, or a home with `.claude` but no `.claude/backups`, before a turn is spent. `who_edits` is enabled again. README and feasibility document describe the current state.
- **Deviations from plan:** `check_layout` also refuses a missing backups folder, and unreadable process information stops the batch; both came from the review. The launcher path given to tmux is now quoted.
- **Issues encountered:** `python3` on PATH is a wrapper in the real `~/.aitask`, so the tests set a scratch `HOME` inside the script, not on its command line. A long `TMPDIR` exceeds the tmux socket limit; the waits then skip with a message.
- **Key decisions:** Credentials stay in their real folder, never copied. Covers on single files inside `.claude` and `.codex` can still be lost through a rename, so they are detected, not prevented. Files that do not exist at the start are not covered.
- **Files added during implementation:** None
- **Documentation review:** `aidocs/framework/edit_hook_feasibility.md`: level findings:1, prose ok, reader not run (page has no level), claims ok. The finding (no `depth` field) stays, because pages under `aidocs/` carry no frontmatter. `aidocs/framework/sitrep.md` was excluded: it belongs to another session.
- **Verification:** `tests/test_edit_hook_probe.sh` 179 passed; `tests.test_edit_observations` OK; every mutant of the harness was caught. Live, with 4 turns: `who_edits:claude` (2), `canary:codex` (1), `canary:opencode` (1), all passed with a clean guard. These live runs came before the review changes, which were tested offline only. No session replaced `~/.claude.json` during the `who_edits` run, so the rename is covered by the offline test only.
- **Upstream defects identified:** None
