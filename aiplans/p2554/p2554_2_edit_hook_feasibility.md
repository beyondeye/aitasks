---
Task: t2554_2_edit_hook_feasibility.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_3_first_observed_edit.md, aitasks/t2554/t2554_4_concurrent_use_evaluation.md, aitasks/t2554/t2554_5_remaining_edit_adapters.md, aitasks/t2554/t2554_6_coordination_and_retrospective.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_1_comment_guidance.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-16 23:38
---

# Prove which native edit completions can support a trustworthy pilot (t2554_2)

## Context

t2554 wants to answer "which live task edited this file?". Before t2554_3 builds an adapter, we need evidence that some agent/operation combination reports a **successful** edit, at a **known destination**, from a session tied to the **right task**. A missing answer is acceptable. A wrong name is not.

This child ships a repeatable probe, sanitized fixtures and a capability report. It ships no production capture, registry or setup change. Design: `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`, "Checkpoint A". This child has no prerequisites.

### What verification changed in the existing plan

| Finding (2026-12-16) | Effect |
| --- | --- |
| Installed: Claude Code 2.1.348, Codex 0.178.0, OpenCode 2.5.1. The plan listed 2.1.346 and 0.177.3. | Read versions at run time. Results apply only to the version tested. |
| Claude writes a project record to `~/.claude.json` for new directories (4 scratch records with trust `False`). Earlier Codex probes left trust entries in `~/.codex/config.toml`. | Checking afterwards is not enough. Writes must be prevented. |
| A private mount namespace (`unshare --user --map-current-user --keep-caps --mount`, then `setpriv` to drop capabilities) made `config.toml` read-only and masked `~/.claude.json`. The pid stayed the same and credentials were readable in place. | Use it for every live trial. The process tree keeps the framework's launch shape. |
| The shared OpenCode service is running. No Codex daemon is. | OpenCode always uses `--standalone`. Live Codex daemon routing is skipped and documented. |
| A task lock records the agent's own pid and start time (`lib/pid_anchor.sh`). | Second identity signal besides the session store. Test both. |
| `aitask_lock.sh --list` always fetches. | Not usable inside a hook. Test a read of the local tracking ref. |
| The session hook exits silently without `TMUX_PANE`, and the lock anchor needs both `TMUX` and `TMUX_PANE` from the same server. | Trials keep the private server's own values. The canary proves both identity sources exist before any identity result counts. |
| The session store takes the task from the window name and never learns of a switch. A claim pushed from this checkout refreshes the tracking ref, but a ref left stale still shows the old lock. | Both sources can agree on the **old** task. Test that combination directly. |
| The framework has no session hook for OpenCode. | Its session rule always withholds. Only a lock rule can name an OpenCode task. |
| Documentation: Claude `PostToolUse` fires after success, with an absolute `file_path`. Codex subagents report the parent `session_id`. OpenCode v2 uses `ctx.tool.hook("execute.after")` with a `completed`/`error` status. | Hypotheses only. Codex does not document failed-patch behavior or its `apply_patch` response. |

### Rules set by the user

- Real accounts, invocation-scoped hooks, disposable projects. Never copy credentials or touch a shared daemon.
- Personal configuration and trust entries stay unchanged. A trial that cannot meet this is skipped and documented.
- At most **120 turns in total**, starting with 15 per agent. The rest goes to promising adapters.
- Task identity, nested sessions, task switches and false positives come before extra latency samples.

## Files (all new)

| File | Purpose |
| --- | --- |
| `tests/test_edit_hook_probe.sh` | Offline checks by default. Live trials only with `AITASKS_EDIT_HOOK_LIVE=1`. |
| `tests/lib/edit_hook_probe.py` | Test-only helper: sanitize an event, evaluate identity and destination, validate fixtures, summarize. |
| `tests/data/edit_hooks/` | `README.md`, `schema.json`, sanitized event fixtures, `results.json`, and the OpenCode probe plugin. |
| `aidocs/framework/edit_hook_feasibility.md` | Matrix, measurements, recommendation, gaps. |

Nothing under `.aitask-scripts/`, agent configuration or setup changes. Other sessions have uncommitted edits in this checkout, so the scratch projects install the framework from `git archive HEAD` and record that SHA. Commit only the paths above.

**Reuse:** `tests/lib/asserts.sh` (file-backed counters), `tmux_isolation.sh` (`require_isolated_tmux`), `git_config_isolation.sh`, `run_tmpdir.sh`; the fixture layout of `validate_session_hook_fixtures.py` and `tests/data/session_hooks/README.md`; `mk_repo` in `tests/test_integration_resolver.sh` as the pattern for a branch-mode project; the pane-agent pattern in `tests/test_session_hook_live.sh`.

## Implementation

### Pre-phase (risk mitigations)

1. [isolation_canary] Build only step 1 (isolation, guard, ledger) and the hook injection from step 2. Plan one turn per agent. Harness fixes and the one alternative hook location in step 2 may raise that to at most 3 per agent, all counted in that agent's first 15. Each turn runs as a framework start: window `agent-pick-<parent>_<child>` on the private server, with the child task claimed from that pane before the agent starts. It makes one edit and must show all of these:
   - the agent ran, the edit landed, the edit hook fired and the guard stayed clean;
   - the hook saw the `TMUX` and `TMUX_PANE` values of the private server;
   - for Claude and Codex, the **scratch** session store holds one record for this pane with the full child task id and the same session id as the edit event. OpenCode must have no record, as expected;
   - the scratch lock for that child names the live agent process by pid and start time, resolved through the real tmux path and not the `AIT_AGENT_PID` override.

   If the edit hook fires but an identity check fails, fix the harness first. Until then identity results are **untested**, never "withheld". Record **go** or **no-go** with the reason for each agent before writing any matrix code. A no-go lane gets no further turns, once that cap or the single alternative is used up. If all three are no-go, stop and bring the result to the user.

### Main steps

1. **Isolation and turn budget.** Build these before any live turn.
   - *Environment:* clear inherited `CLAUDE*`, `HERDR_*`, `TMUX*`, `AITASK*` and `AIT_*` values **before** starting the private tmux server, keeping only an allowlist. Inside its panes, pass through the `TMUX` and `TMUX_PANE` that this server generates, and set `AITASKS_TMUX_SOCKET` to it. No trial can then reach this session or the live UI, and the session hook and lock anchor still work. Point `AITASKS_AGENT_SESSIONS_FILE` into scratch.
   - *Mounts:* read-only over the Claude settings files, `~/.codex/config.toml`, `~/.codex/hooks.json`, `~/.config/opencode` and `~/.config/aitasks`. Mask `~/.claude.json` with a **synthetic** file holding only onboarding and scratch-trust flags, never a copy. Hide the Codex daemon directories. Leave credentials in place.
   - *Guard:* before and after each trial compare hashes of the protected files, the trust grants and scratch-path records in `~/.claude.json`, and the pid and start time of the OpenCode service and any Codex daemon. Other live Claude sessions rewrite `~/.claude.json`, so compare those projections, not the whole file. A change caused by a trial stops that agent's lane. Report it and do not auto-repair it.
   - *Not prevented:* agents still write their own session history. Use `--no-session-persistence` and `--archived` where resume is not being tested. State this in the report.
   - *Budget:* a ledger in the session scratchpad reserves each turn **before** launch. Every prompt counts, including failed ones and each prompt to a nested agent. It refuses turn 121 and, in the first wave, an agent's 16th. A missing or unreadable ledger refuses to launch.
   - If namespaces are unavailable, the live lanes skip with that reason.

2. **Invocation-scoped hooks.**
   - *Claude:* `--settings <scratch file>` with `--setting-sources project,local`.
   - *Codex:* `-c` overrides for hooks and scratch trust, plus `--dangerously-bypass-hook-trust`. Interactive runs add `CODEX_TUI_OVERRIDES`, which keeps Codex in-process.
   - *OpenCode:* plugin and permissions in the scratch project, always `--standalone`.
   - Before the canary turn, pipe a synthetic event through the capture command, so "no event" cannot mean "broken capture". If the canary fails, try at most one alternative hook location that meets the isolation rules, within the pre-phase cap, then stop that lane.
   - Use a small model where one can be selected, and record it. Allow only edit tools, except in nested-session trials.

3. **Capture that cannot leak.** The helper reads the payload in memory and writes only: event and tool names, field names and types, outcome markers, hashed ids, destinations as tokens (`$SHARED/src/a.py`), timestamps, and process-ancestry facts (agent kind, whether it matches the pane or the lock anchor). It never writes content, patch bodies, transcripts, raw payloads or environment values. The harness records the ground truth separately: the actual file change, real path, launched session and intended task.

4. **Operation matrix.** For Claude `Edit` and `Write`, Codex `apply_patch` and OpenCode's file tools, cover edit, create, no-op, refused, failed, multi-file, partial, delete, move and duplicate delivery. Combine several calls into one prompt only under these rules:
   - Each operation gets its **own target file**, with a unique starting hash and a unique expected result. Multi-file and move calls get their own set of files. No target is reused within a session, except in an explicit repeated-edit trial.
   - The harness links one event to one operation by its target and call id, then checks that target's final state. A failed or refused operation must leave its target at the starting hash.
   - If a target has more than one mutation attempt, such as a retry after a failure, or if outcomes overlap, every attempt on it is **untested**. The only exception is reliable evidence at the call boundary: a hash of that target taken by the harness between the two calls, with no other call running. The agent's own success message is not such evidence.
   - Prompts ask for no retries. The harness still checks for them in the call list rather than trusting the prompt.

   Claude has no native delete or move, so record those as unsupported. Give each operation one status: **supported**, **unsupported**, **untested** or **disqualified**, with version, mode and trial count.

5. **Identity trials (first priority).** For each completion evaluate these candidate rules on the same event, so extra rules cost no extra turns:

   | Rule | Names a task when |
   | --- | --- |
   | Session | the event's session id matches exactly one store record with a task id |
   | Lock | the nearest agent ancestor (pid and start time) is the anchor of exactly one active task lock |
   | Both | the two rules agree |
   | Lock, fetched / Both, fetched | as above, but the lock branch is fetched first. A failed fetch withholds |

   Each result is **correct**, **withheld** or **wrong**, and the three counts are always reported separately. A rule never falls back to a pane, window name or last active task alone. `Lock` and `Both` read the local tracking ref. The fetched variants show what freshness costs. Cases, using child task ids throughout:
   - framework start, manual start, resume;
   - task switch in one session: A released then B claimed, and both held. The edits are real. The harness makes the claim change, and the report says so;
   - **correlated stale evidence**, required for every adapter considered for the pilot (below);
   - nested same-kind agent (t2122) and nested different-kind agent, then another edit by the outer agent;
   - native subagent, if the turn budget allows;
   - Codex daemon delivery and delayed callbacks: synthetic replay only, labeled as such.

   **Correlated stale-evidence control.** In one live process claim A, release A, claim B, then rewind the local tracking ref so it still shows A's lock. Take the truth (B) from the scratch remote's lock branch and the harness log, never from a source under test. The session precondition depends on the adapter:
   - *with a session record (Claude, Codex):* the record still says A;
   - *lock only (OpenCode):* the record is still absent. The stale lock alone is the control.

   The result must be withheld or B. **Any rule that names A is disqualified**, even if it passed the separate stale-ref and switch cases.

   **Keep the local and fetched rules apart.** A plain fetch of the lock branch moves the tracking ref (tested), which would silently undo the rewind.
   - For each event, capture the session record, the local lock commit and its lock contents once, before any fetch. All local rules use only that capture.
   - Then fetch into a separate result with `git fetch --refmap= --no-write-fetch-head`, which left the rewound ref alone in the same test. Later events in the session are therefore not refreshed either. Fetched lock rules use only that result. `Both, fetched` pairs it with the captured session record.
   - Accept the control only if the event's own evidence shows **A locally and B remotely**, the ref still shows A afterwards, and the session precondition held. Otherwise the trial is invalid and counts as **untested**, not as a pass.

   For a nested agent's edit the expected answer is **withheld**. Naming the outer session is wrong.

6. **Destination trials.** In one scratch repository create the shared root, a framework worktree, a t2510 integration worktree (`AIT_INTEGRATION_PREVIEW=1`, `aitask_integration.sh ensure`) and a t2510 child's own worktree.
   - Resolve the real Git root from the destination or its nearest existing ancestor, never from the agent's directory. Classify its role with `aitask_task_worktree.sh resolve` and `aitask_integration.sh resolve`.
   - From a dedicated worktree edit an absolute shared path, then reverse the direction. Where supported, edit the same relative name in both trees in one call. Include a symlinked path and a name with spaces. Cover remaining endpoint and partial-failure shapes by replay.
   - Record whether the destination is known without parsing, and which base relative paths use. For Codex, read only the file header lines of the patch. Anything else is unknown.

7. **Spend the remaining turns.** After at most 45 first-wave turns, write down the standings and allocation before continuing. Order: repeat identity and false-positive cases on adapters with no wrong result, then close gaps in their common operations, then the pilot qualification of step 9 in interactive mode, because the framework launches agents interactively. Reserve at least 6 turns for it. Any wrong name disqualifies that rule and operation. Spend at most 2 further turns to reproduce it. Unused turns stay unused.

8. **Cost and coexistence.** Report p50/p95 with sample sizes, keeping two sets apart:
   - *live:* hook duration during the trials above, plus the gap from tool call to result with hooks enabled, disabled and broken. Get several edits from one prompt instead of buying latency turns;
   - *synthetic:* 200 replays per candidate handler against a no-op handler, with the identity and destination steps timed separately.

   With disabled, failing and slow hooks, confirm that the edit still lands and no configuration changes. Run beside the framework's SessionStart hook and one unrelated synthetic hook.

9. **Report and decision.** Write the feasibility document and `results.json`. A candidate is one agent version, operation, identity rule and launch mode. It qualifies only if **all** of these hold:
   - **Positive end-to-end result:** one live completion, in the mode proposed for the pilot, gives the full child task id, the successful change and the verified shared destination **together**. Evidence joined from different events does not count.
   - **Reproducible:** that result appears in at least 3 separate sessions with different child tasks, and every attempt is reported.
   - **No wrong name** in any live or replayed case, including the correlated stale-evidence control.
   - Withholding does not count as success. A rule that withholds every task is rejected, however safe it is.

   Among the qualifying candidates, prefer the common operation with the least setup and correlation and a single self-contained success event. A temporary pre/post join, or a fetch, needs a measured reason. If none qualifies, say so plainly and state that t2554_3 must be replanned. Lead the report with a table of correct, withheld and wrong counts per candidate.
   - List every skipped or untested case with its reason, and state what the small sample cannot rule out.
   - After review, send one advisory note each to **t2554_3** (decision, rule, limits) and **t1343** (minimum evidence the registry must hold) with `./ait note`.

## Verification

- `bash tests/test_edit_hook_probe.sh` passes with no agent installed, no network and no opt-in. It checks fixture schema and redaction, the offline identity and destination cases, the budget refusals and the isolation guard.
- Prove the checks can fail: plant a home path and a content string in a fixture, swap two task ids, change a guarded file, and corrupt the ledger. Run the identity canary without `TMUX_PANE`, and give the qualification check a rule that withholds everything and one that names A under correlated stale evidence. Replay a failed call followed by a successful retry on the same file, and a stale control whose ref was refreshed by a plain fetch. The first must come out **untested** and the second **invalid**. Each of these must be caught.
- With each agent binary hidden from `PATH`, its live lane prints a clear skip and the others are unaffected.
- `shellcheck` on the new script, and `bash tests/test_no_raw_tmux.sh` and `bash tests/test_framework_copy.sh` still pass.
- Every **supported** cell in the report maps to a live trial in `results.json`, and the recommended candidate maps to its 3 end-to-end sessions. The ledger total is at most 120 and matches the report.
- Final guard comparison: configuration, trust entries and shared services unchanged. `git status` shows only the new files from this task.

## Completion

At review, separate measured outcomes, exclusions and untested cases. Record decisions and deviations in the final notes. Follow task-workflow **Step 9 (Post-Implementation)** for gates, cleanup and archival. Work is on the current branch, so there is no merge. Leave the parent and other children active.

## Risk

### Code-health risk: low
- The change is limited to tests, fixtures and one document. The live lane could be started by accident and spend account usage. The opt-in flag and the turn ledger cover this · severity: low · → mitigation: none needed

### Goal-achievement risk: medium
- An agent may refuse to run with protected configuration files or ignore invocation-scoped hooks, which would leave its lane untested · severity: medium · → mitigation: inline pre-phase isolation_canary
- The strict rules may leave no candidate, for example if only a fetched lock is safe and fetching is too slow for a hook. That is a valid result, but it sends t2554_3 back to planning · severity: medium · → mitigation: none needed, the report states it
- With at most 120 turns, zero wrong names is evidence, not proof. Rare misattribution may first appear in the t2554_4 field trial, which already tests for it · severity: medium · → mitigation: none needed here

### Planned mitigations
- timing: pre-phase | name: isolation_canary | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: agents may reject protected configuration or ignore invocation-scoped hooks | desc: One go/no-go turn per agent with isolation, guard and ledger in place before the matrix is built
