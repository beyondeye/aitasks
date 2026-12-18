---
priority: high
effort: high
depends: [1275]
issue_type: feature
status: Implementing
labels: [task_workflow, aitask_monitormini, bash_scripts, git]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t1343_1, t1343_2, t1343_3]
folded_tasks: [666]
assigned_to: dario-e@beyond-eye.com
created_at: 2026-07-29 22:01
updated_at: 2026-12-18 12:45
boardidx: 102400
---

## Problem

When many code agents run in parallel against the same repository, there is no
way to tell whether it is safe to start a new one — or to let a planning agent
progress into implementation — given what the other running agents are already
editing. Agents routinely end up editing the same files, and the collision is
only discovered after time has been lost. Follow-up tasks and risk-mitigation
tasks created by a human are especially prone to this, because they are written
against the same area as the work that spawned them.

**Nothing in the framework protects against this today.** The only existing
overlap check, `.aitask-scripts/aitask_remote_drift_check.sh`, compares
`BASE..origin/BASE` (`:202`) — i.e. commits *already pushed to origin*. Agents
working in a shared local checkout have pushed nothing, so the check reports
`NO_OVERLAP` for exactly the collisions that matter.

## Why attribution must be declared, not observed

`create_worktree: false` in `aitasks/metadata/profiles/fast.yaml:5`, and the
`default` profile asks with "No, work on current branch" as the first/default
option (`.claude/skills/task-workflow/SKILL.md:252-260`). So in practice most
concurrent agents share **one** working tree.

In a shared working tree `git status` can say *"this file is dirty"* but never
*"task 1234 dirtied it"*. There is no per-task file manifest anywhere in the
framework: plan→file linkage is prose (regex-scraped on demand), task→file
linkage for completed work is the `(tN)` commit-message tag, and for in-flight
work it is the `aiwork/<name>` worktree convention — which does not exist when
`create_worktree` is false.

⇒ Each running task must **declare** what it intends to touch. That declaration
is the core new artifact.

## Goal

An **advisory** (never blocking, never auto-acting) signal that answers:

1. Which currently-running tasks intend to touch overlapping files?
2. Which of them are actually in the implementation phase (as opposed to still
   planning, where nothing has been written yet)?
3. Is this task safe to progress from planning into implementation right now?

surfaced (a) live in `ait minimonitor` as a mark on the agent rows, and (b) as a
check at the planning→implementation boundary, where it can actually prevent the
loss rather than report it afterwards.

## Design (established during exploration — confirm in planning)

### 1. Ephemeral per-task claim registry

A git-ignored, repo-local file per task, keyed by task id, holding the paths that
task intends to modify plus liveness/provenance fields.

- **Location:** beside the existing gate sidecars, `.aitask-gates/<task_id>/`
  (already git-ignored via `.gitignore:19`, already keyed by task id, already
  carrying that task's phase). Confirm during planning whether a sibling file
  there or a new top-level dir is cleaner.
- **Explicitly NOT the task file.** Task files live on the shared `aitask-data`
  branch; a high-churn field there means a commit per update on a branch that
  concurrent writers already diverge on. Measured shape: ~1ms for a plain local
  write vs 0.3–1.5s plus lock contention for an `ait git` commit.
- **Explicitly NOT `file_references:`.** That field exists
  (`aitask_create.sh --file-ref`, reader `.aitask-scripts/aitask_find_by_file.sh`,
  union-on-fold in `aitask_fold_mark.sh:172-176`) but was designed for review
  findings with line ranges feeding `--auto-merge` at creation, and adoption is 2
  of ~196 active tasks. Reusing it would overload a field with different
  semantics and persist ephemeral data in the durable record.
- **Liveness/reaping:** carry pid + starttime via `.aitask-scripts/lib/pid_anchor.sh`
  (already provides PID-recycling-safe liveness, used by `aitask_lock.sh`).
  Reaping is **fail-closed**: a claim whose liveness cannot be determined is
  kept, not dropped.

### 2. Claim production — derived by default, zero agent overhead

- **Primary (free):** derive the path set from the plan at plan externalization
  (`.claude/skills/task-workflow/planning.md:357`, helper
  `aitask_plan_externalize.sh`) using the same extractor the drift check uses.
  A script greps the just-written plan — zero extra agent turns, zero tokens.
- **Refresh:** at Step 8 pre-commit, widen the claim from `git status`
  (`.claude/skills/task-workflow/SKILL.md:452-456`).
- **Optional early claim:** one helper call during §6.1, before `ExitPlanMode`,
  so a planning agent becomes visible before approval. Costs ~1 tool call. Make
  this opt-in (profile key), not mandatory.

**Extractor must be hoisted, not duplicated.** The path-scrape currently inlined
at `aitask_remote_drift_check.sh:210-219` becomes a shared function used by both
callers. See `depends:` note on t1275 below — that extractor has a live bug.

### 3. The PLAN-phase blind spot (accepted, fail-closed)

In Claude Code the plan exists only at `~/.claude/plans/<random>.md` until
`ExitPlanMode` — a flat per-user directory with random names and no task
association, which `aitask_plan_externalize.sh:405-430` disambiguates purely by
mtime and which **refuses when more than one recent candidate exists**. With
several agents planning at once it is unattributable by construction and cannot
be used as a live source.

⇒ An agent still in PLAN phase with no claim renders as **unknown**, never as
**safe**. (Asymmetry worth noting: OpenCode / Codex CLI write plans directly to
`aiplans/`, so they *are* visible pre-approval.)

### 4. Phase signal — already available

`./.aitask-scripts/aitask_query_files.sh inflight` already emits
`INFLIGHT:<id>|<path>|<PLAN|IMPLEMENT|POSTIMPL>|<archive_status>`
(`aitask_query_files.sh:94-96`), derived from the gate ledger — no tmux, no git.
Coverage caveat: gated tasks only; decide in planning what an ungated task shows.

### 5. Detection — deterministic, no LLM

With ≤ ~15 live tasks the whole computation is a set intersection over already-
parsed data. Detection must **not** be an LLM skill. Reserve an on-demand LLM
adjudication path ("same file, different functions — actually fine?") that is off
the hot path and writes an advisory verdict with a provenance stamp.

New helper (name to confirm): a scan command emitting a line protocol in the
style of `aitask_remote_drift_check.sh` / `lib/desync_state.py`, e.g.
`PAIR:<a>:<b>:<n>:<paths>`, `PHASE:<id>:<phase>`, `UNCLAIMED:<path>`, `CLEAN:<id>`.
"Dirty file claimed by no running task" is itself a useful signal.

### 6. Display in minimonitor

- Render seam: `_agent_card_text` (`.aitask-scripts/monitor/minimonitor_app.py:643`),
  the single builder for a general-list agent row; glyph vocabulary lives in
  `.aitask-scripts/monitor/monitor_shared.py` (`_state_color:88`,
  `format_state_dot:110`, `format_shadow_glyph:121`).
- Read pattern: mtime-gated re-read exactly like `GateSummaryCache`
  (`monitor_core.py:2459-2514`), or subprocess + TTL cache exactly like
  `.aitask-scripts/monitor/desync_summary.py` (30s TTL, line protocol, compact
  badge). Both precedents already ship; pick one, do not invent a third.
- Minimonitor already holds, per tick and for free: every agent pane across
  sessions, `session → project_root` (`monitor_core.py:1358`), the task id
  (`TaskInfoCache.get_task_id_for_pane`, `monitor_core.py:2617`) and the parsed
  task frontmatter. Filtering to "same repo" is a filter on `project_root`.
- Three-state, advisory: **unknown** / **clear** / **overlapping**. Per project
  convention prefer an always-on glyph pair over presence/absence.
- A session-bar counter and a detail modal listing the conflicting pairs/files.

### 7. Peer Conflict Check at the planning Checkpoint

The place where time is actually saved. `.claude/skills/task-workflow/planning.md:418-458`
already runs the **Remote Drift Check** right before Step 7. A **Peer Conflict
Check** procedure sits beside it with the same shape: "your plan overlaps N files
with in-flight task tXXX, currently in IMPLEMENT phase" → proceed / wait /
re-scope. Advisory: the user always decides.

### 8. Not a shadow subskill

`aidocs/framework/shadow_agent.md:217-241` explicitly forbids the shadow becoming
"a flow step, a prerequisite, or a gate", and the shadow is bound 1:1 to a single
followed agent. Conflict safety is a **fleet-level** question over N agents —
that is minimonitor's domain. The shadow may *consume* the report; it must not
own it.

## Dependency

`depends: [1275]` — t1275 records that the path extractor at
`aitask_remote_drift_check.sh:216-219` keeps only paths under a hardcoded
allowlist of *this* repository's top-level directories, so in any consumer
project the intersection is always empty and the helper silently degrades to a
no-op. That extractor is about to gain a second caller; fix it before sharing it.

## Follow-up (separate task): t1344

`t1344_worktree_aware_conflict_semantics_line_ranges` (`depends: [1343]`) covers
worktree/branch-aware safety semantics and line-range granularity: agents working
in **separate worktrees on separate branches** do not clobber each other at edit
time — overlap becomes a *merge* risk, and non-overlapping hunks in the same file
may be perfectly safe. That needs line-range information, whose cost and
reliability are unknown (plans state paths, not line numbers; `git diff -U0`
hunks are reliable but only observational, after the edit). Tracked separately.

## Acceptance criteria

- [ ] A task's intended file set is recorded in an ephemeral, git-ignored,
      per-task claim store, produced automatically at plan externalization with
      no added agent turns, and refreshed at pre-commit.
- [ ] The path extractor is a single shared function; `aitask_remote_drift_check.sh`
      and the new scanner both call it (no duplicated regex).
- [ ] A scan command reports, for the currently-running tasks of one repo, the
      overlapping pairs with the offending paths, each task's phase, and any
      dirty file claimed by no running task — deterministically, with no LLM,
      in well under a second for ~15 live tasks.
- [ ] Stale claims are reaped fail-closed: a claim whose owner's liveness cannot
      be determined is retained (negative-control test).
- [ ] `ait minimonitor` renders a three-state advisory mark per agent row
      (unknown / clear / overlapping), asserted at render level
      (`widget.render().plain`), plus a session-bar counter.
- [ ] An agent in PLAN phase with no claim renders as **unknown**, never as
      **clear** (explicit test).
- [ ] A Peer Conflict Check runs at the planning Checkpoint beside the Remote
      Drift Check and surfaces overlaps with in-flight tasks; it is advisory —
      the user chooses proceed / wait / re-scope.
- [ ] Nothing blocks or auto-acts: no task status is changed, no agent is killed,
      no keystroke is sent, on the strength of this signal.
- [ ] Unit tests for the store/scan logic run without tmux and without a live
      agent; minimonitor tests follow the existing `tests/test_minimonitor_*.py`
      pattern.
- [ ] Docs updated: `website/content/docs/tuis/minimonitor/how-to.md` (new mark +
      semantics) and the task-workflow docs for the Peer Conflict Check.

## Open questions for planning

1. Claim store layout: a file inside `.aitask-gates/<id>/` vs a new top-level
   git-ignored dir. What purges it — archival, a reaper, or both?
2. What does an **ungated** task show, given `inflight` only covers gated tasks?
3. Should the optional early (pre-`ExitPlanMode`) claim be a profile key, and
   default on or off?
4. Glyph and key choice in minimonitor — must not collide with t1326.
   **RESOLVED by t1326, which landed first.** What it took and what it left:
   - **Key:** `space` is taken (both TUIs). Still free in both: `x`, `f`, `g`,
     `b`, `v`, `w`, `y`.
   - **Glyphs:** `★`/`☆` are taken (`MARK_GLYPH` / `MARK_EMPTY_GLYPH` in
     `monitor_shared.py`), alongside the pre-existing `●` (state), `◆`/`◆!`
     (shadow) and `≈`/`=` (compare mode). `☑`/`☐` are also spoken for — they
     mean "selected for this action" in `ConcernPickerModal`.
   - **Reusable plumbing:** `format_*_glyph(bool) -> str` returning Rich markup;
     the leftmost-glyph row layout; the `AgentMarksMixin` shape (guarded
     `action_*`, an injectable `_run_marks_cmd` subprocess seam, and
     `call_later(self._refresh_data)` to repaint). Reuse the shape, not the file.
   - **NOT reusable:** the store. t1326's is per-user and cross-repo
     (`~/.config/aitasks/agent_marks.json`); t1343's claims are repo-local and
     ephemeral. Deliberately kept as separate files — do not generalize
     `agent_marks.py` into a multi-kind container.
   - **Width:** the minimonitor row is at its budget. t1326 already cut the
     window-name cap 22 → 20 to pay for two columns; a third always-on glyph
     needs its own budget decision, not another silent cut.
5. Does the same mark belong in `ait monitor` (`_format_agent_card_text`,
   `monitor_app.py`) as well, or is minimonitor enough for v1? (t1326 chose
   both, so the seam is already wired in each app.)
6. Should the on-demand LLM adjudication path be in v1 at all, or deferred?

## Merged from t666: planning check sibling task overlap


Add a step to the planning workflow that requires the agent to search for
in-flight sibling/parent tasks on overlapping components/labels before
adding child tasks that may compete with existing fixes.

## Origin

Spawned from t664 (review claude memories). Encodes the rule from the
auto-memory `feedback_check_sibling_tasks_before_planning_overlap.md`,
which captured a user correction during t653 planning where the agent
proposed an `agentcrew` heartbeat fix child without checking that t650
already had three children mid-flight on the same heartbeat issue. User
pushback: "we have started planning how to tackle this issue in task 650,
look at it before suggesting more changes."

## Rule (verbatim from memory)

> When planning a fix for a multi-layer bug, the user expects you to find
> tasks already addressing nearby layers and **defer to them** instead of
> adding overlapping children.
>
> **Why:** Duplicate or competing children fragment the fix, increase merge
> risk, and confuse "which layer fixed it." The user prefers one canonical
> fix path per layer; siblings should be **complementary, not redundant**.
>
> **How to apply:**
> - Before writing a multi-child plan, `ls aitasks/` and search for tasks
>   with overlapping labels (e.g., `agentcrew`, `ait_brainstorm`) — not just
>   by name. Read child task files of any candidate parent, not only its
>   frontmatter.
> - If a sibling/parent already covers a layer, drop that layer from your
>   plan and add `depends: [<that_parent>]` to your task. Reference the
>   deferral explicitly in the Context section so reviewers can verify the
>   boundary.
> - Keep a child only if it adds defense-in-depth value the existing fix
>   demonstrably does not provide; if it's belt-and-suspenders for the same
>   scenario, drop it.
> - This is not about avoiding all overlap — complementary fixes are fine —
>   but about not *competing* for the same layer.

## Where to add

Target file: `.claude/skills/task-workflow/planning.md`

Section: §6.1 Planning, in the **Complexity Assessment** sub-section,
right before the "If creating child tasks:" branch (or as a new sub-step
between complexity assessment and child-task creation).

Suggested placement: a new sub-step labeled **Sibling-task overlap check**
that fires when the user has confirmed creating child tasks. The check:

1. Identify the labels and component areas the planned children will
   touch.
2. Run `aitask_ls.sh -v -l <label>` for each relevant label, plus a `grep`
   over `aitasks/` for component-name matches.
3. For each match, read the candidate parent's child task files (not just
   frontmatter) to check for in-flight overlap.
4. If overlap is found:
   - Drop the redundant child(ren) from this plan, OR
   - Add `depends: [<other_parent>]` to this task and reference the
     deferral in the Context section.
   - Keep a child only if it adds defense-in-depth value the existing fix
     demonstrably does not provide.

## Implementation suggestions

- Express the step as a numbered procedure with a concrete command
  example, similar to other planning.md sub-steps (e.g., "Ad-Hoc Fold
  Procedure" at lines 113-139).
- Include the t650 vs t653 correction as the worked example.
- Cross-reference CLAUDE.md "Planning Conventions" if helpful (the
  "Refactor duplicates before adding to them" rule there is adjacent in
  spirit).

## Cross-agent parity follow-up

Per CLAUDE.md "WORKING ON SKILLS / CUSTOM COMMANDS":
> Skill/custom command changes and development, if not specified
> otherwise, should be done in the Claude Code version first. When such
> changes take place, suggest to the user to create separate aitasks to
> update the corresponding skills/commands in their codex cli / gemini cli
> / opencode versions.

After this Claude Code change lands, suggest follow-up tasks to mirror
the change in:
- `.opencode/skills/task-workflow/planning.md`
- `.gemini/skills/task-workflow/planning.md`
- `.agents/skills/task-workflow/planning.md`

## Verification

- `git diff .claude/skills/task-workflow/planning.md` shows a new
  numbered sub-step in §6.1.
- The new step references the t650 vs t653 example.
- No other files modified.
- Manual: walk through the planning of a hypothetical multi-child
  parent task and confirm the new step would surface adjacent in-flight
  work.

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t666** (`t666_planning_check_sibling_task_overlap.md`)

## Coordination — t1569_4 (advisory preflight, landed first)

`t1569_4` wires the shared parallel-admission checker
(`.aitask-scripts/aitask_parallel_admission.sh`) into `task-workflow` as a
preflight at **this task's boundary** — planning→implementation, immediately
after the remote-drift check. It is **advisory**, matching this task's own
"never blocking, never auto-acting" framing: no verdict stops the workflow, and
the profile knob is `parallel_admission: confirm | warn | off` with deliberately
no `block` value.

**Why that matters here.** t1569_4's evidence is regex-extracted from plan prose
via `lib/plan_paths.py`, which has no code-fence awareness — a path a plan merely
*runs* inside a fenced command is indistinguishable from one it declares it will
edit. A false `CONFLICT` was measured live. That is precisely the gap this task's
**declared** claim registry closes.

**The contract between the two:** when this task's structured per-task
declaration of intended edits exists, it — not regex-scraped plan prose —
becomes the only admissible basis for a **hard** conflict, and an absent or
unclear declaration must require confirmation rather than a guess. t1569_4's
Final Implementation Notes carry live verdict rates and the false-CONFLICT
observation as calibration evidence for setting that threshold.

## Coordination: t1719 adopts this model as the admission checker's backend

**t1719** (`adopt_declared_claims_backend_for_admission_checker`,
`depends: [1343, 1569_4]`) will swap the shared parallel-admission checker's
evidence backend to this task's declared-claims model, behind an unchanged
verdict contract.

Two things changed since this task was written that make it more valuable, not
less:

- `depends: [1275]` is **satisfied** — t1275 landed 2026-08-25.
- t1569_4's preflight and t1569_6's backlog roadmap are the **consumer surfaces
  this task previously lacked**. Both currently hedge every verdict with "no
  known conflict at check time, never safe to run in parallel", because the
  present checker observes a surface rather than reserving it. A claim registry
  is what closes that race.

Measured 2026-09-06 over 255 roadmap candidates: **214 `UNCHECKABLE`, all
`no_plan`**, and **zero** `CLEAR` — the in-flight surface is read from plan
files, and most `Implementing` tasks have none. A claim store written at claim
time covers exactly that window.

Also coordinate with **t1688**, which widens the evidence available today (a
task-body surface). Complementary to this task, not a duplicate — settle the
sequencing before implementing either.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1688_2** id=2026-09-18T09:47:24Z.f8d5dc91c92ed39c4f5e51d4 from=t1688_2 from_verified=yes at=2026-09-18T09:47:24Z base=2070c66aebb47673c80e887e0011c66bf5b70f98 base_branch=main dirty=yes host=omg16
>
> | Advisory from t1688_2 (code commit af5948e87) — not an instruction.
> | 
> | PINNED 6 is unchanged: a `task_declared` (description-derived) overlap still
> | never grades CONFLICT; it renders `OVERLAP:<ref>|declared|…` plus a
> | `task_declared_overlap` caveat under CLEAR_CAVEATED. By explicit user decision
> | t1688_2 did NOT lift it. Whether description evidence may grade CONFLICT
> | (parity with plans) is left to you, since hard stops / declared intent are yours.
> | 
> | Evidence you may want:
> | - t1814 and t1824 (frozen corpus) measured description precision at or above
> |   plan precision: ~0.446 (current) / 0.456 (creation-time) vs ~0.407 for
> |   pre-implementation plans at hub threshold 10. Tables:
> |   aiplans/archived/p1814_measure_task_declared_precision.md and p1824's plan.
> | - MOMENT-RELATIVE (live corpus, 2026-09-17): a replay census recorded 8
> |   `task_declared_overlap` caveats over 131 candidates; ~30 minutes later a
> |   re-check of ~80 CLEAR_CAVEATED candidates found ZERO, because the
> |   claimed-but-unplanned tasks had since been planned or landed. So description
> |   overlaps are short-lived as well as weak, and a precision claim about them
> |   needs t1814's frozen-corpus method, not a live sample.
> | - A `task_declared` surface is a regex heuristic over description prose, not a
> |   declaration. Nothing in t1688 is an admissible basis for a hard stop.

> **✉ note:t1351** id=2026-10-15T12:34:30Z.8b2d46d17192b52e62c90156 from=t1351 from_verified=yes at=2026-10-15T12:34:30Z base=a30e849dc0092fcb95129402843b54e9624e7ebd base_branch=main dirty=yes host=omg16
>
> | t1351 (code commit a30e849dc on main) changed the minimonitor agent row that t1343's "Display in minimonitor" step adds a mark to. Advisory context for when you plan it. Line numbers are as of a30e849dc.
> | 
> | - **Stale reference:** your body points `_agent_card_text` at `.aitask-scripts/monitor/minimonitor_app.py:643`; at a30e849dc it is ~L2380.
> | - **The row now has a written budget, in cells.** It is the block headed `# -- Row width budget` at ~L153 of that file. At width 40, row 1 has 36 cells: 40 − 2 card padding − 2 list scrollbar, which is always reserved. The live row is `<mark>␠<dot>[␠<shadow>]␠<glyph>␠<name>␠␠<status>`, with the status reserved at `PANE_STATUS_MAX_CELLS = 11`. The name gets whatever is left after the row's actual rendered prefix (`_name_room`, ~L227), so a new glyph is paid for automatically by the name's tail. Agent rows now also drop the agent prefix (`agent-pick-42` → `pick-42`).
> | - **A floor test your glyph must pass:** `tests/test_minimonitor_row_budget.py::NameFloorTests::test_widest_live_row_leaves_the_floor` requires at least `_MIN_NAME_CELLS = 12` name cells at width 40 for the widest prefix (★ ● ◆! ≈, 9 cells, which leaves 14). By that arithmetic, one more always-on glyph costing 2 cells (space + 1-cell glyph) lands exactly on 12. A wider mark, or a second glyph, breaks the floor.
> | - **The recorded decision for that case** (in the budget block): when a glyph breaks the floor, the next thing to shed is status verbosity (the elapsed counter), never a second line per card.
> | - **Glyph width:** the budget counts East Asian Ambiguous glyphs (★ ● ◆ ≈) as 1 cell. A candidate glyph that is emoji-capable or double-width would cost more than the arithmetic above assumes.
> | 
> | Advisory only. Whether this changes your glyph choice or layout is t1343's call.

> **✉ note:t2554** id=2026-12-16T14:59:31Z.e76888b0d6e261953f57808c from=t2554 from_verified=yes at=2026-12-16T14:59:31Z base=693a807f48fa75fe3f8e40adbd249f6e5a0d7023 base_branch=main dirty=yes host=omg16
>
> | Advisory from the approved t2554 split (parent plan bfe0ccd0e). t1343 owns the one local gitignored registry, approved intent, scan and minimonitor. A small independently delivered registry and read interface would let t2554_3 ship without waiting for UI work. If t1343 splits, the registry child's actual ID can narrow that dependency. No reverse dependency is needed. t2554_2 probes native tools before settling the writer. The pilot needs only a last successful edit time per task, verified session, target checkout and literal path. Shared destinations include t2510 integration worktrees. Dedicated checkout matches are Git-derived merge hints. Dirt never widens a writer's claim. Keep observations through commits and separate from declaration cleanup. t1719 owns the existing admission preflight integration.
> | 
> | - **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.

> **✉ note:t2554_2** id=2026-12-17T10:02:24Z.7e033da02c68377dda11504b from=t2554_2 from_verified=yes at=2026-12-17T10:02:24Z base=29779c9d2654d553058594487b2f803e38cd575c base_branch=main dirty=yes host=omg16
>
> | Minimum evidence an observed edit would need from the registry, from the t2554_2 probe (`aidocs/framework/edit_hook_feasibility.md`, commit 29779c9d2). This is input for the writer and read seam, not a frozen format.
> | 
> | - Per observation: repository path and checkout, last edit time, agent kind, session tag, the task in the session record, the task in the local lock ref, and the agent's process id and start time. The last two let a later lookup check the lock history. t2554_3 still has to decide whether storing them is acceptable.
> | - Keep the recorded evidence, and work out "confirmed", "probable" or "no task" when reading. The level can change once the lock branch is fetched.
> | - Keep declarations as a separate kind of evidence. They are the only evidence available for every agent, and neither kind should raise, lower or hide the other.
> | - An observation with no task is still useful: agent, session tag and time.
> | - Some edits never appear (shell edits, unsupported sessions), so an empty result must not read as "free".

> **👁 note:read** id=2026-12-17T19:29:21Z.3d3ec2f28f5c9704b41b7709 by=t1343 at=2026-12-17T19:29:21Z mode=explicit ids=2026-09-18T09:47:24Z.f8d5dc91c92ed39c4f5e51d4,2026-10-15T12:34:30Z.8b2d46d17192b52e62c90156,2026-12-16T14:59:31Z.e76888b0d6e261953f57808c,2026-12-17T10:02:24Z.7e033da02c68377dda11504b
