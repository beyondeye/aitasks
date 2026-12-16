---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: feature
status: Done
labels: [trails, task_workflow, ait_dispatcher, claudeskills]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-15 09:24
updated_at: 2026-12-16 08:50
completed_at: 2026-12-16 08:50
---

## Problem

Finding the implementation trails a task belongs to comes up again and again,
both in conversation ("what is next in the trail?") and after a task is archived.
The framework can already answer it:

```bash
./.aitask-scripts/aitask_trail_gather.sh membership --tasks 2523,2524
# IN_TRAIL:aitasks#2523|art:trail-sitrep-followups|3|Sitrep follow-ups (topic t2175)
# MEMBERSHIP:in=1|none=0|unknown=0|scan=complete|-
```

But only the sitrep skill, the sitrep TUI trails pane and
`aidocs/framework/sitrep.md` know this verb exists. The script header calls it
an internal skill helper, and `ait` has no subcommand for it (`ait trails` is
the TUI). A general agent finds it only by reading the source. Without it, the
agent either fetches every `art:trail-*` artifact and greps them, or misuses
`/aitask-trail`. A bare task id there means **create** a new trail, and
`/aitask-trail show` with no handle resolves to `MODE:create TARGET:show`.

## Goal

An agent that works with trails can find a task's trails without reading
framework source, and the task workflow says what comes next in a task's trail
once the task is done.

The knowledge must live **where trail work happens**: the `ait` command surface
and the `aitask-trail` skill. It must not be repeated in CLAUDE.md,
AGENTS.md or the seed agent instructions; the user rejected spreading the same
instruction over several always-loaded files.

## Scope

### 1. Public command
- Add `ait trail member-of <id> [<id>...]` to the `ait` dispatcher, delegating
  to `aitask_trail_gather.sh membership`.
  - Accept the usual id forms as positionals: `2523`, `t2523`, `2525_1` and
    cross-repo `proj#42`. No `--tasks` comma list is needed.
  - Keep the existing `IN_TRAIL:` / `NO_TRAIL:` / `MEMBERSHIP:` line protocol
    as the default output, so scripts and skills can parse it.
  - Add `--format human`: a short table with task, trail handle, wave and title.
- Consider also exposing `ait trail drift <handle>`, the natural next question
  ("is that trail still current?"). Decide at planning time.
- Also needed (`aidocs/framework/aitasks_extension_points.md`):
  - Help text for the new subcommand.
  - Helper whitelist entries for every supported agent, so running it never
    triggers a permission prompt.
  - A test pinning the argument parsing and the passthrough.

### 2. The `aitask-trail` skill documents and uses it
This is the one place the instruction lives: an agent working with trails reads
this skill.
- Document `ait trail member-of` in the skill as the way to answer "which
  trails is task X in / what is next after X".
- A bare task id argument checks membership **before** creating. If the task is
  already in one or more trails, offer to show or refresh the existing trail
  instead of always creating a new one.
- Re-check the argument grammar so a bare word like `show` with no handle is
  not taken as a create target. It should be a usage error, or a prompt for the
  handle. `aitask_trail_depth.sh` and `tests/test_trail_depth_resolve.sh` own
  this grammar.

### 3. Task workflow: "next in trail" after archival
- Run this **only after archival succeeds, and only after the final task work
  summary has been printed**:
  - Not at pick time.
  - Not on abort.
  - Not when archival failed.
- For each trail the archived task belongs to, print:
  - The trail handle and title.
  - The task's wave.
  - The next not-done members, with their live status, in the trail's order.
  - The live drift verdict (`CURRENT`, or `STALE` with its reasons). On `STALE`,
    suggest `/aitask-trail --refresh <handle>`.
- When the task is in no trail, print nothing.
- Read-only: never refresh or write the trail from the workflow.
- `workflow-end.md` currently makes the completion banner the final output, so
  that rule needs a deliberate amendment. Decide at planning time whether the
  trail block follows the banner or becomes an optional trailing part of it,
  keeping "after the work summary" as the user requires.
- This change applies to all task-workflow profiles, and regenerating the
  goldens and prerenders is part of it (`skill_authoring_conventions.md`).

## Coordination with sitrep (avoid duplicate work)

The "what comes next in the trail" question already belongs to sitrep. The
workflow block must be a thin, one-shot report that feeds sitrep. It must not be
a second trail tracker. What sitrep already does (checked 2026-12-15):
- **Harvest** (`lib/sitrep_harvest.py`, `TRAIL_RE` / `trail_handles`) scans a
  finished agent's closing output for `art:trail-…` handles. It proposes one
  trail watch per handle ("Trail <HANDLE>: follow its next wave"), and nothing
  for a handle that is already watched.
- **Refresh** (`lib/sitrep_refresh.py`, `trail_verdict` and `check_trail`)
  re-checks every watched trail: "next wave k/N" plus its drift.
- **Skill** (`aitask-sitrep/SKILL.md.j2`, the trail evidence step) runs
  `membership` and then `critical-path --trail <h> --highlight <ids>`. The
  latter already emits `FRESHNESS:`, `NEXT:<ref>|<waves>|<freshness>` and a
  `released=` count (tasks unblocked by the highlighted ones).

Rules for this task:
1. **No new "next" logic.** The workflow block is built from `membership` plus
   `critical-path --highlight <archived id>`, the same primitives and verdicts
   sitrep uses. Do not compute next members or drift a second way. If
   `critical-path` cannot answer "what does archiving X release / what is next
   in X's wave" in the needed form, extend that verb, which both consumers then
   share. Do not write a workflow-only variant.
2. **Print the trail handle verbatim** (`art:trail-…`) in the block, so sitrep
   harvest picks it up as it does any closing-message handle. Check that the
   block lands inside the passage harvest reads. Also check that re-archiving
   members of an already-watched trail stays silent (`TRAIL_WATCHED` means no
   new proposal), so the workflow adds no sitrep noise.
3. **The workflow never writes sitrep state.** It does not create or update
   items or watches; tracking, advice and ranking remain sitrep's.
4. **One owner for the `aitask_trail_gather.sh` protocol docs.** Part 2 makes
   the `ait trail` command help and the `aitask-trail` skill the owner of the
   `membership` / `critical-path` protocol. t2470 item 6 (sitrep documents
   "another skill's tool") then points sitrep at that owner. Agree with t2470
   which task moves the sitrep text, so it is not done twice. A note has been
   sent to t2470.
5. **File overlap with t2470.** Its `aitask-trail` items (the `--with-inflight`
   contract, the restated grammar, the run summary split) edit the same
   `SKILL.md.j2` as part 2. Whichever task lands second rebases onto the first.
   Check t2470's status at planning time.
6. Also check the t2525 chain (t2525_2 changes harvest), so the handle
   detection that rule 2 relies on is not changed underneath it.

## Out of scope
- Mentions in CLAUDE.md, AGENTS.md or `seed/aitasks_agent_instructions.seed.md`.
- Ports to Codex or OpenCode. Claude Code first, per CLAUDE.md; suggest port
  tasks at the end.

## Related observation (not this task)
The membership output's label column shows the trail's creation-time label,
"Sitrep follow-ups (topic t2175)", while the trail's title is now "Sitrep
follow-ups and follow-up priority assessment" after its scope was widened. The
label is not refreshed when a trail's scope changes. Check whether the label
should track the title, and if it should, handle that separately.

## Acceptance
- `ait trail member-of 2523` lists `art:trail-sitrep-followups`, wave 3, in the
  line protocol and in `--format human`. A task in no trail gives `NO_TRAIL:`.
- The `aitask-trail` skill documents the command. Its bare task id flow offers
  the existing trail before creating a new one.
- After a trail member is archived, the workflow's last output names the trail
  (its handle verbatim), the next members and the drift verdict. These come from
  `membership` + `critical-path`, with no workflow-only computation. A task in
  no trail gets no extra output.
- Sitrep harvest of that closing output proposes a trail watch for an
  unwatched trail, and nothing for a trail that is already watched.
- The `membership` / `critical-path` protocol is documented in one owner, and
  sitrep points to it. That ownership is settled with t2470.
- Whitelists, help, tests and goldens are updated, and skill verify passes.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T15:30:00Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T06:48:48Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-16T06:50:29Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e0c2c51666efac42

> **✅ gate:risk_evaluated** run=2026-12-16T06:50:29Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2540/risk_evaluated_2026-12-16T06:50:29Z-risk_evaluated-a1.log`
