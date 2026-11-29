---
priority: medium
effort: high
depends: []
issue_type: feature
status: Implementing
labels: [frozen_agents, task_workflow, claudeskills, session_persistence]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2392_1, t2392_2, t2392_3, t2392_4, t2392_5]
assigned_to: dario-e@beyond-eye.com
created_at: 2026-11-29 09:31
updated_at: 2026-11-29 23:19
---

## Goal

`ait frozenagent` offers two ways to continue a frozen agent: **Restore**
(`R`, resume the captured session) and **Re-pick** (`P`, a fresh
`/aitask-pick <id>`). Re-pick is already efficient, because the gate ledger,
the plan file and git state let task-workflow re-enter the task. It still
throws away everything the original agent knew and never wrote down:
exploration findings, the user's answers to planning questions, a draft plan
that was never externalized, and mid-implementation decisions and deviations.

Add an **opt-in** way to re-pick *with the prior session's context*. The
repicked agent gets a bounded, advisory digest of the frozen session, and
task-workflow uses it at defined points without changing what is
authoritative.

This is not usually needed. Plain Re-pick stays the default and keeps working
exactly as it does today.

## Findings from exploration

### What exists at freeze time
- The session record (`lib/agent_sessions.py` `SessionRecord`) holds
  `capture_txt` / `capture_ansi`. These are the scrollback captured by
  `agent_freeze._capture`: up to `frozen.capture_max_lines` lines (50000 by
  default), files mode 0600 in a 0700 per-record directory, because they are
  verbatim session text that can contain secrets.
- The record also holds `transcript_path` (the Claude Code JSONL file or the
  codex rollout), `codeagent_session_id`, `agent_kind`, `task_id` and
  `last_phase`.

### What repick does today
- The `P` binding goes to `frozenagent_app._start_restore(repick=True)`, then
  `aitask_frozen.sh restore <id> --repick`, then
  `agent_restore._restore_attempt`. It launches `build_repick_argv`, which is
  `pick_launch_argv(root, task_id, agent_string)`: a bare `/aitask-pick <id>`.
- The launched agent's env already carries the restore channel from
  `agent_restore._restore_env`: the record id, the nonce,
  `mode=repick`, and the expected session.
- **Blocker:** when the repicked agent's SessionStart hook acks,
  `agent_sessions.upsert` (in the restoring branch, and in the late-ack
  branch) calls `_apply_upsert_fields`, which overwrites
  `codeagent_session_id` / `transcript_path` with the *new* session's, and
  `_drop_captures`, which deletes `capture.txt`. By the time the new agent
  reaches task-workflow, the record no longer points at the old context. The
  old JSONL is still on disk, but nothing references it.
- Captures interact with the sitrep harvest receipts
  (`aitask_sitrep_harvest.sh`, `capture_harvested()`). Any retention change
  must keep that contract.

### How task-workflow would consume it
- **Gate on the explicit signal, not on the reclaim path.** Set a
  `prior_session` context variable early (Step 3 or 4) from the restore env,
  which says `mode=repick` plus the opt-in. Do not key it on which reclaim
  signal fires: the force-unlock takeover returns plain `OWNED` and never
  reaches crash recovery, and that is the same reason Re-entry Routing is
  gated on `resume_point`.
- **`crash-recovery.md` Step 1** is where the digest is *surveyed and
  displayed*: a "Prior session" line in the summary block, next to the
  worktree, ledger checkpoints and plan progress. The digest must also be
  *kept* as a context variable, because the steps that benefit from it run
  later.
- **Per `resume_point`:**
  - `PLAN` (ledger empty; often no externalized plan): Step 6.0 / 6.1
    planning gets the prior exploration, the user's answers and the draft plan.
    The Claude JSONL carries the plan-mode payload. The plan still goes
    through normal approval; the digest seeds it and approves nothing. This
    is the highest-value case.
  - `IMPLEMENT`: in Re-entry Routing, before Step 7 "Follow the approved
    plan", reconcile the worktree diff and the plan's checked steps with the
    digest's account of what was in progress. Step 8 / Final Implementation
    Notes picks up the deviations and decisions made mid-work.
  - `POSTIMPL`: display only. The code is committed and reviewed, so there
    is nothing to act on.
- **Authority:** the gate ledger, the plan file and git state stay
  authoritative. The digest is advisory, and any conflict resolves to
  git and the ledger. The workflow never treats the digest as approval or
  as completion evidence.
- **Decline path:** if crash recovery returns `decline` ("Pick a different
  task"), discard the digest and release any retained prior-session copies.
- **Freeze before the Step 4 claim** (task still `Ready`): crash recovery
  never runs. Define this as an explicit no-op, or a display-only line.

## Scope (to be decomposed at planning)

1. **Trigger:** a "Re-pick with context" action in `ait frozenagent`. It
   needs a new binding, so check the keybinding registry and shortcut
   scopes. The binding passes a flag through `aitask_frozen.sh restore
   --repick` and adds an env var to `_restore_env` (only well-formed values
   ride along; see the quoting note in `_restore_env`). Decide whether
   `ait ide` / `agent_reopen gone` should offer it too.
2. **Retention:** keep the prior `transcript_path` / session id and the
   capture past the repick ack, for example as `prior_*` record fields or a
   handoff directory, only when the opt-in is set. Give the retained copies
   a bounded lifetime and clean them up on decline and after the workflow
   ends. Keep the 0600/0700 privacy and never copy them into repo or task
   files.
3. **Digest helper:** a new `.aitask-scripts/` helper that turns a Claude
   JSONL transcript (preferred: user messages, AskUserQuestion answers, plan
   payloads, the last todo state, files touched, the last errors) or a codex
   rollout into a bounded digest. When there is no transcript it falls back to
   the tail of the scrollback capture. Opencode has no session. The output
   must be bounded and source-tagged. Follow
   `aidocs/framework/aitasks_extension_points.md` for the new helper
   (whitelists and so on).
4. **Workflow consumption:** edit the `.md.j2` sources and procedures for
   `task-workflow` (Step 3/4 flag, `crash-recovery.md` Step 1, the planning
   seeding, the Re-entry Routing IMPLEMENT reconciliation, and Step 8 notes),
   then regenerate the goldens and run `aitask_skill_verify.sh`.
5. **Docs:** the frozen-agents docs page and `aidocs` coverage for the new
   option.

## Open design questions for planning
- Should the opt-in be a separate TUI action, a profile key
  (`repick_prior_context: off|ask|auto`), or both?
- Should the digest come from a helper script or from a subagent reading the
  transcript? A helper is portable across agents; a subagent is richer but
  Claude-only.
- Should the context ever reach a plain crash reclaim with no frozen record?
  Recommendation: no, it needs explicit provenance. Do not identify the
  session by matching transcript text.

## Follow-ups
- Port the task-workflow changes to Codex CLI (`.agents/skills/`) and
  OpenCode (`.opencode/skills/`) as separate tasks.
