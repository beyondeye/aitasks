---
Task: t2392_6_manual_verification_repick_with_prior_session_context.md
Parent Task: aitasks/t2392_repick_with_prior_session_context.md
Sibling Tasks: aitasks/t2392/t2392_1_*.md, aitasks/t2392/t2392_2_*.md, aitasks/t2392/t2392_3_*.md, aitasks/t2392/t2392_4_*.md, aitasks/t2392/t2392_5_*.md
Archived Sibling Plans: aiplans/archived/p2392/p2392_*_*.md
Base branch: main
Output branch: main
---

# t2392_6 — Manual verification, autonomous auto-execution record

Strategy: autonomous (whole checklist), then live agent runs approved by the
user. Evidence below is metadata only: no digest text, user answers or tool
output from the sessions involved is copied here.

## Environment

- Framework: HEAD `d278f2c4a` (t2392_5). The live scratch project was built
  from `git archive HEAD` (no website/tests/goengines), with legacy-mode task
  data, a local bare remote, lock and id branches, and the scratch copy of the
  `fast` profile with `default_gates: []` and `doc_review: false`, to keep the
  runs short.
- Isolation: a private tmux server `ait_verify_auto_verify_2392_6_*` (never
  `-L ait`), with `AITASKS_AGENT_SESSIONS_FILE`, `AITASKS_FROZEN_DIR`,
  `AITASKS_REPICK_CONTEXT_DIR` and `AITASKS_TMUX_SOCKET` set globally on that
  server and pointing at scratch paths. The real stores were only read (items
  2 and 3).
- Agents: Claude Code with `claudecode/sonnet5_5` (run A, items 8 and 9
  reproduction, item 5) and `claudecode/opus5_5` (Opus reproduction, run B);
  Codex v0.177.3 with `codex/gpt6_2_sol` (item 17). The first Codex attempt
  with `codex/gpt5_5` never ran the skill (that model is not available on this
  account). It was a harness failure and was discarded.
- Fabricated records (items 5, 6, 8, 17 and the Opus reproduction) are schema
  records written with `agent_sessions.dump`, pointing at real transcripts:
  a real Claude JSONL, a 57 MiB concatenation of real Claude JSONLs, and a
  real Codex rollout. Runs A and B froze real live agents with
  `aitask_frozen.sh freeze <pane>`.

## Execution Log

### Item 1
- Approach: CLI. `repick_context.prepare_context` on two real Claude JSONLs (2.3 MB and 15 MB) into a scratch store, then a format check script.
- Output: 13383 and 15181 bytes (both <= 16384); 0 unprefixed excerpt lines; 9/9 `[user-typed]` blocks trace to genuine user text or slash commands; answers and rejection feedback tagged `[tool-output]`. The digest kept the latest plan, the Q&A with answers, user feedback and the last message.
- Verdict: pass

### Item 2
- Approach: CLI. `status` with `AITASK_RESTORE_CONTEXT` unset, 3 runs, with a `find` listing of the real store before and after.
- Output: `NO_PRIOR_CONTEXT:not_requested`, 0.001 s each; listing unchanged.
- Verdict: pass

### Item 3
- Approach: file inspection of the real store and a scratch-built store.
- Output: every directory `drwx------`, every file `-rw-------`.
- Verdict: pass

### Item 4
- Approach: live run A. A real Sonnet agent on scratch t1 was frozen at plan approval, then C was pressed in its stand-in viewer.
- Output: `dispatching…`, then `claude … /aitask-pick 1` in the pane within about 2 s. Store: `state=live`, `restore_mode=repick`, `ack=hook`, capture deleted, i.e. the `restored` outcome.
- Verdict: pass

### Item 5
- Approach: P on a frozen claudecode record (scratch t4).
- Output: `claude … /aitask-pick 4`. The restore env carries record, nonce, mode and expected session, with no `AITASK_RESTORE_CONTEXT`. The agent printed no Prior session line and claimed t4. Outcome `restored`; handoff store unchanged.
- Verdict: pass

### Item 6
- Approach: TUI on the private tmux server with fabricated records.
- Output: `opencode/openai_gpt_5_5` record: `Re-pick with context is not available: this record would relaunch as opencode — use P`. A claudecode record in a project without the consumer: `… this project has no consumer — use P`. In both cases no window was spawned, the record state and `restore_attempts` were unchanged, and no handoff directory was created. Two earlier attempts showed `cannot re-pick: the agent command could not be resolved`. Those were harness failures: the fixture's model strings were invalid or unavailable.
- Verdict: pass

### Item 7
- Approach: TUI at 200/100/80/60/45 columns, plus the `?` editor.
- Output: MultiRowFooter reflows to 2-3 rows with every key visible, including `C Re-pick+ctx`. The editor lists `frozenagent repick_context C Re-pick+ctx`.
- Verdict: pass

### Item 8
- Approach: C on a frozen claudecode record whose transcript is 57 MiB.
- Output: claude running in a new `agent-pick-3` window 632 ms after the keypress. Digest 16303 bytes, truncation `window:16MiB/57MiB`, `omitted:42`.
- Verdict: pass

### Item 9
- Approach: live run A (Sonnet, real freeze mid-planning after answering both questions), reproduced with a Sonnet replacement on a Ready-task record (t3) and once with Opus (t6).
- Output: Sonnet, 2 of 2 runs: `status` returned `PRIOR_CONTEXT:<record>|<nonce>|…` and `show` succeeded, but the survey line was paraphrased ("Digest … was read …" / "The digest covers other tasks …"). The attempt was not named. The crash-recovery block of run A wrote "Prior session: digest read, record <id>", again without the attempt. Opus 5.5, 1 of 1 runs (and again in run B): the line was verbatim with record and attempt. Codex `gpt6_2_sol` (item 17): verbatim.
- Verdict: left for the user (model-dependent)

### Item 10
- Approach: live run A.
- Output: both questions were asked again. "Previously answered: <earlier choice>" appeared on the earlier choice only, and the cursor was not placed on it. Different fresh answers were given, and the new plan used them.
- Verdict: pass

### Item 11
- Approach: framework `leak_check` of the saved plan against a scratch copy of the digest, plus an independent 8-word shared-run scan.
- Output: `CLEAN`, from both the agent and the independent run. The only shared runs are the Step 9 reference sentence that `planning.md` mandates in every plan.
- Verdict: pass

### Item 12
- Approach: live run B (Opus). A real agent was frozen at the Step 8 review with all four files written and uncommitted. `notes/gamma.txt` was then deleted, so the digest's "all done" claim was false, and C was pressed.
- Output: the crash-recovery block shows the git state (3 untracked files, named), resume target, plan and "digest says all 4 files were written, but notes/gamma.txt is MISSING". After the reclaim it re-verified steps 1, 2 and 4 as present and uncommitted, then recreated gamma. It did not treat the missing step as done. The per-step **table** that `prior-session-context.md` `## Implement reconciliation` step 3 requires was not shown: the only step-level text was a one-line thinking summary.
- Verdict: left for the user (behaviour correct, required table form missing; 1 run)

### Item 13
- Approach: live run A ("Approve and stop here") and run B ("Abort task").
- Output: after each Stopped banner the attempt's handoff directory was gone; only `.sweep.lock` remained.
- Verdict: pass

### Item 14
- Approach: this pick itself (`/aitask-pick 2392_6`, no frozen agent).
- Output: Step 4 Detect returned `NO_PRIOR_CONTEXT:not_requested`, with no line and no extra question.
- Verdict: pass

### Item 15
- Approach: file inspection of `workflows/freeze-and-restore-agents.md`.
- Output: covers when C pays off and that P is the default, which re-picks support C, and that only the agent's line confirms the read.
- Verdict: pass

### Item 16
- Approach: file inspection plus the live footer.
- Output: the `reference.md` key table has the C row. The pages have no screenshots. The footer sentence matches the live footer.
- Verdict: pass

### Item 17
- Approach: C on a frozen codex record (real rollout, Ready t5).
- Output: `Prior session: digest read — record <id>, attempt <nonce>, sources transcript:codex,capture, built …, 4119 bytes, truncation none` verbatim, then `RELEASED:`.
- Verdict: pass

## Cleanup

- The private tmux server was killed, and no process referencing the socket or scratch path remained.
- The scratch project trust block that Codex added to `~/.codex/config.toml` was removed; the file is byte-identical to the pre-run backup.
- The scratch directory (scratch project, bare remote, stores, digest copies and the 57 MiB transcript concatenation) was removed.
- Left in place: Claude Code's trust entry for the scratch path in `~/.claude.json`, and the run transcripts under `~/.claude/projects/-tmp-claude-1000-…-live-proj/`.

## Final Implementation Notes

- **Actual work done:** All 17 checklist items reached a terminal state: 15 pass, 2 fail. Items 1-3, 14 and 15-16 were checked by CLI, file inspection and the real TUI. Items 4-8, 10-13 and 17 were checked with live agents on an isolated scratch project, using a private tmux server and stores (see Environment).
- **Failures (follow-ups filed, origin t2392_3):**
  - t2518 (item 9): Claude Sonnet 5.5 paraphrases the `Prior session:` survey line and omits the attempt (2/2 runs). Opus 5.5 and Codex print it verbatim.
  - t2519 (item 12): the mid-implementation reconciliation behaves correctly, but the per-step table that `## Implement reconciliation` step 3 requires was not shown (1 run, Opus).
- **Deviations:** item 6 was exercised with an OpenCode record and a no-consumer project instead of a Codex record, per the t2392_5 note: Codex now passes the gate. Items 5, 8 and 17 and the Opus reproduction used schema-valid fabricated frozen records pointing at real transcripts, not real freezes. Runs A and B used real freezes.
- **Issues encountered:** these harness problems were not counted as feature results:
  - fixture model strings were invalid or unavailable (opencode `gpt5`/`openai_gpt_5_2`, codex `gpt5_5` on this account);
  - the minimonitor companion pane takes focus in a relaunched agent window, so keys must target the agent pane id;
  - an approval loop over-ran in run B, so the freeze happened at the Step 8 review rather than between steps. The missing-step case was then built by deleting one file after the freeze.
- **Notes for sibling tasks:** to reproduce, build a scratch project from `git archive HEAD` with real `aitasks/` and `aiplans/` dirs, a bare remote, and `aitask_lock.sh --init` / `aitask_claim_id.sh --init`. Set the four store and socket env vars globally on a private tmux server. Remove the Codex trust block for the scratch path from `~/.codex/config.toml` afterwards.
