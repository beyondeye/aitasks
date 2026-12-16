---
Task: t2536_review_requested_checkpoint_and_review_phase.md
Base branch: main
Output branch: main
---

# t2536 — `review_requested` checkpoint, a REVIEW display phase, and a review hold

## Context

When an agent finishes implementing and waits at the task-workflow Step 8 review
prompt, nothing is recorded. The gate ledger only gets `review_approved` after
the user approves. That causes four problems:

- **Phase.** The ledger-derived phase reads `IMPLEMENT` both for "still coding"
  and for "waiting for review". The live `step8_review` prompt maps to
  `IMPLEMENT ⏸`, and that is lost on scroll, crash or respawn.
- **Filtering.** The minimonitor shift+arrow filter cannot list only the agents
  that are waiting for review.
- **Board.** The board says "plan approved — resume implementation", or "all
  gates pass — archive/re-enter", for a task that is waiting for a person.
- **Archival.** After a crash at Step 8, pick-time Check 4 can offer
  **archival** of work that has no recorded review approval. This happens
  whenever the task's active gates pass: `archive-ready` reports `ALL_PASS`
  while `resume-point` reports `IMPLEMENT`. The code may or may not be
  committed, because Step 8 commits before it records `review_approved`.

Planning also confirmed a related latent hole. `task-abort.md` re-opens
`plan_approved` but leaves an earlier `review_approved` pass standing. A
re-planned task can then route to `POSTIMPL` and skip its new review. The
review-cycle invalidation below closes it.

Outcome:

- a record-only `review_requested` gate, recorded once at Step 8 entry;
- a display-only `REVIEW` phase with its own minimonitor mark and filter stop;
- a **review hold** that withholds pick-time archival until a review approval is
  recorded after the latest request;
- a new review cycle always invalidates the previous approval, so routing,
  display and board agree;
- the board maps attended review onto `awaiting_review`.

The `resume_point` contract stays 3-state. Commit history is never used to
route or to infer approval. No new approval-recording path is added.

## Decisions (settled in planning + review)

### The gate
- **Shape:** `review_requested`, `type: human`, no verifier, no signal,
  `blocks_dependents: false` — the same shape as `plan_approved`.
  - `machine` is ruled out: the drift test fails any machine gate that has no
    verifier (`NO_VERIFIER:`).
  - It is not in `HUMAN_APPROVAL_GATES` / `APPROVAL_GATES`. The Codex receipt
    guard (`aitask_gate.sh` ~518) only fires for `status=pass` on those gates.
- **An observation, not an outcome:** `gate_ledger.OBSERVATION_GATES`
  excludes it from `compact_gate_summary`.
- **Wording rule.** The new messages say only that a review was requested and
  that no review approval is recorded. Those messages are:
  - the Check 4 hold message;
  - the pick Step 2.0 label;
  - the ledger reason;
  - the board next-action lines;
  - the re-open, invalidation and self-heal notes;
  - the registry description.

  None of them says "uncommitted", "never committed" or "implementation
  complete". The canonical Step 8 question ("Implementation complete. Please
  review and test the changes…") is **unchanged**; the prompt-drift test and the
  `step8_review` anchor depend on it.

### Review-cycle invalidation (a new cycle never inherits an old approval)
Step 8's approval prompt is reached only from Step 7. Re-entry `POSTIMPL` skips
Steps 6–8. So a `review_approved` pass that is current when Step 8 starts always
belongs to an earlier cycle. All three writes below are ledger-conditional and
profile-invariant, following the `task-abort.md` precedent. Each is a non-pass
status, so no Codex receipt is involved.

**Write results are read from the ledger, never from the recorder's exit
status.** `aitask_gate_record.sh` is best-effort: it exits 0 even when its
append fails (pinned by `tests/test_gate_record.sh` ~104), and exits 3 only for
a refused Codex approval. So every step below that depends on a write
re-reads the ledger through a decision verb. A write that did not land is
warned about and never treated as done. The best-effort contract is
preserved: a failed write never stops the user's workflow, except for the one
`POSTIMPL` case in item 3, where continuing would skip a review.

1. **Step 8 entry, at its very top, before the procedure gates:**
   - **Invalidate a previous review approval.** If
     `aitask_gate.sh recorded-pass <id> review_approved` exits 0, record
     `review_approved pending type=human note=new-review-cycle`.
   - **Verify it.** Re-run `recorded-pass <id> review_approved`. Exit 0 here
     means the write did not land: warn ("a review approval from an earlier
     cycle is still recorded; it could not be re-opened, so this cycle's review
     request will not be recorded"). Continue Step 8 normally.
   - The request recording (item 4) checks the same verified ledger state
     later. A "Need more changes" round returns to the top of Step 8, so the
     invalidation is simply retried there.
2. **`task-abort.md`:** next to its `plan_approved fail` demotion, also run
   `recorded-pass <id> review_approved`. On exit 0 it records
   `review_approved pending type=human note=aborted`, then re-reads
   `recorded-pass`. If the approval is still recorded, warn with the exact
   manual repair command. The abort itself always completes, as it does today
   for its `plan_approved` write. An abort re-opens the whole cycle, which
   closes the crash-between-re-plan-and-Step-8 → `POSTIMPL` hole.
3. **Re-entry `POSTIMPL` route, first (self-heal), at most once per session**
   (context flag `review_cycle_repair_attempted`).
   - **Trigger:** `aitask_gate.sh review-hold <id>` exits 0. That means the
     current approval predates the latest request — a ledger the workflow
     never writes itself; it comes from a hand edit or a failed write.
   - **Write:** record
     `review_approved pending type=human note=superseded-by-review-request`.
   - **Re-route:** re-run `aitask_gate.sh resume-point <id>`, set
     `resume_point` to the value it **actually returns**, and route on it as
     the Re-entry Routing gate does:
     - **`PLAN`** (for example, attended Codex demotes `IMPLEMENT` because the
       plan approval no longer stands — the `NOTES` case): leave Re-entry
       Routing and continue to Step 5 → Step 6, the normal planning path.
     - **`IMPLEMENT`**: take the `IMPLEMENT` route from its start (drift check,
       admission, ownership, fork, attribution, display re-open, Step 7).
     - **`POSTIMPL`** (the write did not land): **do not proceed to Step 9 and
       do not retry.** Show the warning with the manual repair command, then
       the Stopped banner with `outcome=in-flight`, reason "a review request
       is recorded after the current review approval and the approval could
       not be re-opened", and next "re-open it with the command above, then
       `/aitask-pick <id>`". The flag prevents a loop within the session, and
       the repair command breaks it across sessions.
4. **Request recording — after all of Step 8's preparatory work.** That work
   is the procedure gates, the related-work re-check, the documentation review
   and "Show change summary". The recording goes **immediately before** the
   `AskUserQuestion` approval prompt, in the `record_gates` arm, once per
   session.
   - **Precondition:** `review_requested_recorded` is not `true` AND
     `recorded-pass <id> review_approved` exits **1**. That second check is the
     verified ledger state after item 1.
   - **Write:** run the Gate Recording Procedure with
     `gate_name=review_requested status=pass fields="type=human"`.
   - **Confirm that this append landed — separately from display
     eligibility.** Read `./.aitask-scripts/aitask_gate.sh status <id>` (the
     bash path; no Python needed) before and after the write. Take its
     `review_requested:` line:
     - `A0` is the line's `attempt N` before the write, or 0 when the line is
       absent or carries no attempt (a `pending` re-open).
     - The append **landed** iff, after the write, the line reads
       `review_requested: pass (attempt A1, …)` with `A1 > A0`.
     - Attempt numbers are auto-assigned as "terminal runs + 1" for every
       terminal block (`cmd_append`; `pending` does not advance them), so a
       landed `pass` always raises the number. A failed append leaves the line
       unchanged.
     - Set `review_requested_recorded = true` iff the append landed.
       Otherwise warn and leave the flag unset; the next "Need more changes"
       round retries, as does the next session's Step 8.
     - Neither `recorded-pass review_requested` nor `review-requested` is used
       here:
       - an earlier cycle's request keeps `recorded-pass` at 0 after a failed
         append;
       - display freshness also requires a recorded `plan_approved` pass, which
         a profile's best-effort plan recording may have missed. A landed
         request would then never confirm, and every round would append
         another.

     Whether the request *shows* as REVIEW is a separate display question,
     and it never drives retries.
   - In every case the approval prompt follows as today.

### Two predicates over one ordered history
Definitions:
- `Lreq` = the line of the latest `review_requested` block with status `pass`.
- `Lapp` = the line of the latest `review_approved` block with status `pass`.

Both come from `parse_gate_run_blocks`, in file order.

- **Hold** (`review_hold_from_text`): true when `Lreq` exists and either there
  is no `Lapp` or `Lapp < Lreq`.
  - It ignores `plan_approved`.
  - It ignores `pending`, `fail` and `skip` blocks.
- **Display freshness → REVIEW** (`review_requested_from_text`): true when ALL
  of these hold:
  - the hold is true;
  - the current `plan_approved` is `pass`;
  - the current `review_requested` is `pass`;
  - the current request block comes after the current `plan_approved` block.
- **Stale approval** (`review_approval_stale_from_text`): true when the hold is
  true AND the current `review_approved` is `pass`. Because of invalidation
  this is unreachable through the workflow. Display and board treat it as
  `IMPLEMENT` (then `REVIEW` when fresh), and the skill self-heals it (item 3
  above). So display, board, Check 4 and routing all agree even on a malformed
  ledger.

Hold lifetime:

| event | hold | display | resume-point |
|---|---|---|---|
| first request | set | REVIEW | IMPLEMENT |
| Re-entry `pending` re-open; 2nd, 3rd … interruption | kept | IMPLEMENT | IMPLEMENT |
| plan re-approved | kept | IMPLEMENT | IMPLEMENT |
| abort (`plan_approved fail` + `review_approved` pending) | kept | PLAN | PLAN |
| `review_approved pass` after the latest request (the normal Step 8 mechanism, each agent's own receipts) | released | POSTIMPL | POSTIMPL |
| re-plan → new cycle: Step 8 invalidates the old approval, then the new request | set | REVIEW | IMPLEMENT |
| a commit of any kind | no effect | — | — |

### Release only through the normal approval mechanism (no cross-profile release)
- The hold only withholds the **pick-time archival offer** (Check 4) and the
  "ready to archive" label. Step 8 and Step 9 never consult it.
- A task whose request was recorded under `fast` and is resumed under `default`
  goes through Step 7 → Step 8 → Step 9 and is archived in-session, exactly as
  today.
- No profile gets a new `review_approved pass` write. Codex receipt provenance
  is untouched, so there is nothing new to make idempotent.
- On a profile without gate recording, a hold persists until the task is
  archived. The only effect is that a re-pick after a *second* crash resumes
  instead of offering one-click archival. That is the safe direction.

### Workflow behaviour
- **Check 4:** at `ALL_PASS`, run `aitask_gate.sh review-hold <id>` first.
  - Exit 0 → show "a review was requested for this task and no review approval
    is recorded after it — resuming", make no archival offer, and fall through
    to Check 5.
  - Exit 1 → unchanged.
  - `resume-point`, `archive-ready` and `INFLIGHT:` are unchanged.
- **Re-entry `IMPLEMENT`:** a display-only re-open runs when
  `aitask_gate.sh review-requested <id>` exits 0 (only a request that is fresh,
  i.e. showing REVIEW, needs re-opening): record
  `review_requested pending … note=reentered-implementation`. Then go to Step 7
  as today. Step 7 works from the current checkout, including the prior-session
  reconciliation. The hold is unaffected.
- **Record once:** `review_requested_recorded`, set only on a verified write,
  guards the Step 8 recording across "Need more changes" loops. The
  invalidation write is idempotent by its ledger condition.
- **The display re-open on `IMPLEMENT`:** if its write fails, the display
  keeps showing REVIEW while the work is redone. That is cosmetic, and the hold
  and routing are unaffected. It is warned about and not verified further.
- **Profiles without gate recording** get REVIEW from the live tier only, and
  never set a hold. Accepted and documented.
- **Consumers that do not distinguish REVIEW** treat it as IMPLEMENT through
  `workflow_phase.stage_of()`, never as UNKNOWN.
- **Glyph and colour:** `◊` U+25CA in `#a0359c`.
  - covered by both Nerd Fonts, EAW Neutral, not emoji;
  - WCAG contrast 3.08 / 3.11 / 4.57 against the focus, dark and light
    backgrounds;
  - luminance ratio 1.30 / 1.86 against the IMPLEMENT and POSTIMPL colours.
- **Board:** reuse `awaiting_review` and the human lane.

## Coordination — shared files (gate at the moment of each first edit)
- **The monitor trio is in flight under t2462_3** (Implementing: frozen-fleet
  dialog). t2528 already landed (`79a50a3ca`). As of planning, t2462_3 has
  uncommitted changes in all three of my monitor targets:
  `monitor/monitor_shared.py`, `monitor/minimonitor_app.py` and
  `monitor/minimonitor_keys.py`.
  - Do every monitor edit **last**: steps 7, 8 (`review_loop.py` is not part
    of the trio) and 10.
  - Immediately before the first of those edits, check **the three files
    together**: `git diff --quiet HEAD -- <all three>`. Also confirm t2462_3
    is no longer `Implementing`, or that its commit touching them is in HEAD
    (`git log -1 --format=%h -- <file>` advanced past the planning-time HEAD).
  - If any of the three is still dirty, **stop and ask the user** (wait for
    t2462_3, or agree an explicit handover). Never edit around another
    session's hunks.
  - Once clean, keep the sha-chain on all three until my commit.
- **t2285** plans edits to `workflow_phase.phase_from_ledger_text` and a reader
  next to `gate_ledger.read_active_gates_profile_from_text`.
  - Its marker → PLAN rule runs first, then REVIEW.
  - Gate both files at my first edit, then keep a sha-chain until the commit:
    sha unchanged, `HEAD:` unchanged, `git diff --cached --quiet -- <file>`.
  - After landing, send a note through `/aitask-note`.
- **Every other file:** `git diff --quiet HEAD -- <file>` before the first
  edit. Commit by path only.

## Implementation

### 1. Gate registry
- `gates_reference.yaml`: add `review_requested` after `plan_approved`.
  - Description: "A Step 8 implementation review was requested (observation;
    the sign-off is review_approved)".
  - A comment covering: record-only, never executed, excluded from summaries,
    feeds the REVIEW phase and the review hold but never `resume_point`, and is
    never declared in a task's `gates:`.
  - A line in the attended-checkpoints header comment.
- Run the EDIT PROTOCOL: copy to `.aitask-data/aitasks/metadata/gates.yaml`,
  then
  `./.aitask-scripts/aitask_task_commit.sh -m "ait: Refresh gate registry from reference" aitasks/metadata/gates.yaml`.
- `tests/test_gates_reference_drift.sh`: add it to `expected_gates`.

### 2. `lib/gate_ledger.py` (the resume contract is untouched)
- `OBSERVATION_GATES`, applied in `compact_gate_summary`.
- `review_hold_from_text`, `review_requested_from_text` and
  `review_approval_stale_from_text`, all over one shared
  `_review_cycle(text)` helper that returns `Lreq`, `Lapp` and the current
  runs. They are public API, like `resume_point_from_text`. The docstring holds
  the lifetime table.
- `TaskGateState`: add `review_requested`, `review_hold` and
  `review_approval_stale`.
- CLI: a `review-hold <task-file>` subcommand (exit 0/1).
- `_resume_point_from_state`, `resume_point*` and `archive_status*` are NOT
  touched.

### 3. `aitask_gate.sh` — decision verbs `review-hold <task-id>` and `review-requested <task-id>`
- Both mirror `cmd_recorded_pass` and delegate to Python (`delegate_python`):
  - `review-hold` → `review_hold_from_text`;
  - `review-requested` → `review_requested_from_text` (display freshness).
- Both are Python-only, because their predicates need history order. With no
  interpreter they degrade to exit 1.
  - For the hold, that is today's behaviour everywhere.
  - For `review-requested`, the only consumer is the display re-open, which is
    then skipped (cosmetic).
  - Step 8's landed-confirmation uses the bash `status` path, so it never
    depends on these verbs and never duplicates.
  - Both comments say so.
- Add both to the usage text, the dispatcher, and `gate-cli.md` under decision
  verbs. The `gate_ledger.py` CLI gains the matching `review-requested`
  subcommand.

### 4. `lib/workflow_phase.py`
- `PHASES` gains `REVIEW`. Add `PHASE_STAGE = {"REVIEW": "IMPLEMENT"}` and
  `stage_of()`.
- `WORKFLOW_PROMPTS["step8_review"]` → `"REVIEW", "WAITING"`. The anchor is
  unchanged.
- `phase_from_ledger_text`:
  - when `review_approval_stale_from_text`, take the `IMPLEMENT` branch
    instead of `POSTIMPL`;
  - from the `IMPLEMENT` branch, `review_requested_from_text` gives
    `("REVIEW", "a review request is recorded after the current plan approval; no review approval recorded after it")`.
  - The docstring explains how this composes with t2285.

### 5. task-workflow skill (source `.claude/skills/task-workflow/`)
- **Context Requirements:** add `review_requested_recorded` and
  `review_cycle_repair_attempted`, both booleans initialised to `false`.
- **Step 3 Check 4:** the `review-hold` branch, as described in Decisions.
- **Step 8 top (profile-invariant, before the procedure-gate dispatch):**
  **Invalidate a previous review approval** with its verification (item 1).
- **Step 8, after "Show change summary" and immediately before "Ask for user
  approval using `AskUserQuestion`"** (`record_gates` arm): **Record
  review-requested checkpoint (once per session)** with its precondition and
  verification (item 4).
- The existing `review_approved` recording is NOT changed. Neither is the
  canonical question.
- **Re-entry `IMPLEMENT`:** the display-only re-open goes immediately before
  "go straight to Step 7's Follow the approved plan".
- **Re-entry `POSTIMPL`:** the self-heal (item 3), with its three
  actual-value branches, goes first, before the merge-target sync pre-flight.
- **Procedures index:** update the `gate-recording.md` entry.
- **`gate-recording.md`:**
  - add the call site and the `gate_name` row;
  - add a note on the observation, the two predicates, record-once and
    invalidation;
  - extend the "deliberate non-guarded paths" note to cover the
    invalidation, the re-open and the self-heal.
- **`task-abort.md`:** add the `review_approved` re-open (invalidation item 2)
  next to its `plan_approved` one.
- **Verification:** run `aitask_skill_verify.sh`. Regenerate
  `tests/golden/procs/task-workflow/`, re-render the tracked headless
  prerenders (remote, codex, opencode), and run walk-verify.

### 6. aitask-pick Step 2.0 label (`.claude/skills/aitask-pick/SKILL.md.j2` ~184)
- When `review-hold` exits 0, show "review requested, no approval recorded —
  resume" before the `ALL_PASS` label.
- Update the Notes bullet (~367).
- Run verify and regenerate the goldens.

### 7. Minimonitor
- `_STATUS_FILTERS` / `_PHASE_FILTERS` gain REVIEW, between IMPLEMENT and
  POSTIMPL.
- Check that an older peer never writes the shared value back.
- `_feedback_phase_retired` compares `stage_of(...)`.
- Add REVIEW to the `minimonitor_keys.py` help.

### 8. Other consumers
- `review_loop.compose_recheck_prompt` branches on `stage_of`.
- `aitask-shadow/SKILL.md.j2`:
  - add REVIEW to the PHASE list;
  - route REVIEW → `impl-challenge.md`;
  - regenerate the goldens.
- No change for the pass-through consumers: `SHADOW_PHASE_OPTION`, `--phase`,
  `monitor_app`.
- `board/board_workflow_phase.py`:
  - Add the `WorkflowPhase.attended_review` and `review_hold` flags.
  - B2 derivation: a `POSTIMPL` with `state.review_approval_stale` is treated
    as the `IMPLEMENT` arm.
  - The `IMPLEMENT` arm with `state.review_requested` gives `awaiting_review`
    with `attended_review=True`. Otherwise it gives `plan_approved`.
  - **Every ledger-derived `WorkflowPhase` carries
    `review_hold=state.review_hold`.** That covers:
    - the final B2 return, i.e. every ladder rung, **including the
      planning fallback** (`resume_point` `PLAN` → `implementing`) and
      `awaiting_review` / `needs_attended_agent`;
    - the branch-A `plan_approved` / `ledger` return.

    The `marker`, `error` and no-ledger returns have no state and keep `False`.
    The aborted-review case (`plan_approved fail`, request pass, active tests
    passed → `ALL_PASS` + `PLAN` + hold) therefore never reaches the
    archive/re-enter rung.
  - `_inflight_next_action`. Actionable gate guidance keeps its precedence:
    the hold only replaces the **archival** advice and the **ordinary resume**
    advice.
    - **Attended rung** (`phase.attended_review`): new, after
      `stale_signed` and before the complete-progress rung. Text: "review
      requested — no approval recorded; review at the agent".
      - It shadows nothing. `attended_review` is set only on the ladder's
        `IMPLEMENT` arm, which is reached only when there is no pending human
        gate, no failed gate, no stale signature and no pending procedure
        gate (the earlier ladder branches).
    - **Complete-progress rung:** when `phase.review_hold`, it returns the hold
      line, "no review approval recorded since the last review request —
      resume", instead of "all gates pass — archive/re-enter".
      - A complete fraction means no active gate is failed or pending, so
        nothing actionable is hidden.
    - **Ordinary resume rungs** (`plan_approved` → "plan approved — resume
      implementation", and the final "resume or continue planning"): when
      `phase.review_hold`, they return the hold line instead.
    - **`post_impl`, `needs_attended_agent`, failed gate and pending human
      gate keep their current text and order**, whatever the hold.
- `board_detail_screen` and `_gate_summary` need no change.

### 9. Docs (current state only)
- Website:
  - `minimonitor/reference.md` (glyph and filter tables);
  - `minimonitor/how-to.md:194`;
  - `monitor/reference.md:~181`;
  - `board/reference.md:~507` (the attended-review and hold rows).
- aidocs:
  - `shadow_agent.md`;
  - `aidocs/gates/ledger-driven-reentry.md`: the predicates, the lifetime
    table, review-cycle invalidation (Step 8 entry, abort, the `POSTIMPL`
    self-heal), the display-only re-open, release only through normal
    approval, `resume-point` still 3-state, and that a commit is never an
    approval.
- Run `check_links.py --build`.

### 10. Glyph evidence + `PHASE_MARKS` (LAST — gated on t2462_3 with the monitor trio)
- `regen_font_coverage.py`: add `0x25CA`, then regenerate
  `font_coverage.json`.
- `monitor_shared.py`: add `PHASE_COLOUR_REVIEW`, and `"REVIEW": ("◊", …)`
  between IMPLEMENT and POSTIMPL.

## Tests
Every scenario builds its **own fixture ledger**. No case inherits blocks
appended by an earlier case.

- **New `tests/test_workflow_phase_review.py`** (pure, with real task-text
  fixtures):
  1. Ledger REVIEW plus `resume_point` IMPLEMENT.
  2. Display-stale cases (later plan approval, `pending` re-open, `skip`) give
     IMPLEMENT; a re-opened plan gives PLAN.
  3. A normal approval gives POSTIMPL.
  4. No ledger gives UNKNOWN.
  5. The live step8 anchor gives REVIEW/WAITING, with or without a ledger.
  6. A running pane over a REVIEW ledger gives REVIEW/RUNNING/`ledger`.
  7. `format_signal` / `parse_signal` round trip and the renderers.
  8. `stage_of`.
  9. `GateSummaryCache.phase_for` over a temp file gives REVIEW.
  10. `compact_gate_summary` is unchanged by the request and by the re-open
      (control: without the exclusion the counts move).
  11. **Hold, display and stale-approval predicates** for every lifetime-table
      row, including:
      - **the reviewer's sequence**: plan pass, request pass, approval pass,
        plan pass, request pass, with no invalidation (malformed). Expect hold
        true, stale true, display REVIEW, ledger phase REVIEW, while raw
        `resume_point` stays POSTIMPL (the contract is unchanged);
      - **the same sequence with the workflow's invalidation block** before
        the second request. Expect hold true, stale false, display REVIEW,
        `resume_point` IMPLEMENT.
- **New `tests/test_review_hold_pick_sequence.sh`** (bash, with the scaffolding
  from `test_gate_recorded_pass.sh`; each case calls `setup` fresh). It drives
  the real verbs `archive-ready`, `review-hold`, `resume-point`,
  `recorded-pass`, `append` and `aitask_query_files.sh inflight`. Below,
  "hold N" means `review-hold` exits with status N: 0 = active, 1 = released or
  never set.
  - (a) **Crash at Step 8.** Active `[tests_pass]` passes. Expect `ALL_PASS`,
    hold exit 0, IMPLEMENT, and an unchanged `inflight` line.
  - (b) **Re-open, then a second and a third interruption.** The re-open runs
    on the first re-entry only; `review-requested` then exits 1.
    Expect the hold to stay 0 throughout, `ALL_PASS`, IMPLEMENT.
  - (c) **Plan re-approved after the request.** Expect hold 0, IMPLEMENT.
  - (d) **Abort.** Apply the abort writes (`plan_approved fail` plus
    `review_approved pending` when it had passed). Expect hold 0, PLAN.
  - (e) **Normal completion**, on a fresh fixture: plan, request, approval.
    Expect hold 1, POSTIMPL, and the archival route preserved.
  - (f) **Full second cycle**, on a fresh fixture: plan, request, approval,
    then the abort writes, then a new plan pass. Then Step 8 entry: the
    invalidation is a no-op (already pending), followed by the request.
    Expect hold 0, IMPLEMENT, Check 4 withheld. Then the approval: hold 1,
    POSTIMPL.
  - (g) **Second cycle without an abort** (a manual reset): plan, request,
    approval, plan. At Step 8 entry, `recorded-pass review_approved` exits 0,
    so the invalidation is written, then the request. Expect IMPLEMENT and
    hold 0.
  - (h) **Malformed ledger, self-heal outcomes** (the reviewer's sequence,
    with no invalidation). Before the write: hold 0, `resume-point` POSTIMPL.
    Each outcome runs on its own fixture, and each asserts the value the skill
    routes on:
    - (h1) the write lands, not Codex → `resume-point` IMPLEMENT;
    - (h2) the write lands, attended Codex, plan text grown by `## Final
      Implementation Notes` (the `NOTES` verdict) → `resume-point` **PLAN**;
    - (h3) **the write fails** (fault injected as below) →
      `aitask_gate_record.sh` exits **0**, yet `recorded-pass review_approved`
      still exits 0, hold is still 0 and `resume-point` is still **POSTIMPL**.
      These are exactly the facts the skill reads to stop with
      `outcome=in-flight` instead of advancing to Step 9.
  - (k) **Append failure at Step 8 entry.** With a previous approval, inject an
    append failure into the invalidation write. Expect:
    - the wrapper exits 0;
    - the ledger has no new block;
    - `recorded-pass review_approved` still exits 0, so the item-4
      precondition is false and no request is recorded;
    - `review-hold` is unchanged.

    Then inject a failure into the request write itself. Expect the wrapper
    to exit 0, the landed verdict to be "not landed" (the flag stays unset), and
    hold 1.
  - **Landed-confirmation helper.** The test contains a tiny shell function
    that implements exactly the skill's documented rule over two
    `aitask_gate.sh status` outputs (before and after): it reports `landed`
    iff the after-line is `pass` with an attempt greater than `A0`. Every case
    below asserts this verdict and the ledger facts. The render test pins the
    skill text to the same rule.
  - (m) **Failed request append with a prior request and a re-approved
    plan.** Fixture: plan pass, request pass (attempt 1), a later plan pass.
    Inject a failure into the Step 8 append and expect:
    - the wrapper exits 0;
    - `recorded-pass review_requested` **exits 0**, proving why it is not the
      check;
    - the verdict is **not landed** (attempt still 1), so the flag stays
      unset.

    **Retry** without injection: the verdict is landed (attempt 2),
    `review-requested` exits 0, and hold is 0.
  - (n) **Failed request append after a completed earlier review.** Fixture:
    plan, request, approval, the abort writes, then a new plan pass. Inject a
    failure and expect:
    - not landed;
    - hold **1** (released by the old approval).

    **Retry:** landed, and hold is 0.
  - (o) **Missing plan approval.** Fixture: `Implementing` with no
    `plan_approved` block, as if the profile's best-effort plan recording
    failed. A real request append gives:
    - the verdict **landed** (attempt 1 > 0);
    - `review-requested` **exits 1** (not display-eligible), proving why
      display freshness is not the check;
    - hold **0** (the hold ignores `plan_approved`).

    A second round's precondition sees the flag set, so no second block is
    appended; the test asserts exactly one request block exists.
  - (p) **Freshness reader unavailable.** Make the Python interpreter
    unresolvable for `aitask_gate.sh`, using the mechanism the existing
    bash↔python parity tests use, found at implementation time. Then:
    - `status` still prints the attempt (bash path), so a real append's
      verdict is **landed**;
    - `review-requested` and `review-hold` degrade to exit 1;
    - exactly one request block after two rounds.

    A failed append in the same mode gives **not landed**, so retries are
    preserved for real failures.
  - (q) **Before a `pending` re-open.** Fixture: request pass (attempt 1),
    then the re-open `pending` (the line now has no attempt, so `A0` = 0).
    - A real append lands with attempt 2 > 0.
    - A failed append leaves the line `pending`: not landed.
  - **Fault injection.** It must leave the gate verbs readable while the
    append fails. The mechanism is chosen at implementation time from what
    `aitask_gate.sh append` actually checks before writing (for example,
    making `assert_task_data_writable` fail, or a read-only task-file
    directory in the scratch `TASK_DIR`). Running as root skips the
    read-only-directory variant with a logged SKIP, never a pass. The control
    is the same sequence without injection, where the block lands.
  - (i) **Never requested.** Expect hold 1, and every existing verb returns
    today's values.
  - (j) **Codex-attended**, reusing the `test_gate_codex_approvals.sh`
    fixture (`CODEX_THREAD_ID` plus a project `.codex/config.toml`):
    - all new writes are accepted with **no** approval evidence: the request
      pass, the invalidation `pending`, the re-open `pending`, the self-heal
      `pending`, and the abort `pending`;
    - an evidence-less `review_approved pass` is still refused
      (`EXIT_APPROVAL_REFUSED`), so the existing guard is unchanged and no new
      path records an approval.
- **Board:** `tests/test_board_workflow_phase.py`:
  - attended review gives `awaiting_review`, the human lane and the attended
    line;
  - all-pass (1,1) with attended review gives the attended line, NOT
    archive/re-enter;
  - all-pass with a hold after a re-open gives the hold line;
  - **aborted review, planning fallback**: `Implementing`, `plan_approved`
    fail, request pass, active `[tests_pass]` passed. Expect progress (1,1),
    `resume_point` PLAN, `implementing` with `review_hold=True`, and next
    action = the hold line, NOT archive/re-enter;
  - the branch-A ledger return carries the hold;
  - **actionable guidance wins over the hold.** Each fixture below has an
    outstanding request (`review_hold=True` asserted on the phase), and its
    next action must equal today's text for the same ledger without the
    request:
    - with failed active `tests_pass` → "failed gate — inspect/sign off or
      fail";
    - with a pending `docs_updated` procedure gate → "needs an attended agent:
      docs_updated";
    - with a pending human gate → "pending human gate";
    - with a stale signature → "awaiting re-sign: …";
  - **ordinary resume advice is replaced:** a hold with the `plan_approved`
    phase and incomplete progress, and a hold on the planning fallback with
    incomplete progress, both give the hold line;
  - **the malformed sequence (stale approval)** gives `awaiting_review` and
    the attended line, NOT `post_impl`;
  - **the full second cycle** gives `awaiting_review`;
  - blockers still win;
  - with no request, today's lines are unchanged;
  - the lane map is total.
- **`tests/test_workflow_phase.py`:** deliberately update the `PHASES`
  assertion (~443), `test_last_anchor_wins` (~225), and
  `test_review_anchor_maps_to_implement` (~337), renamed
  `…_maps_to_review`.
- **`tests/test_skill_render_task_workflow.sh`:**
  - **Synthetic `record_gates` profile (~968):** presence checks only:
    - `gate_name=review_requested` and `review_requested_recorded` are
      present;
    - Check 4 contains `review-hold <taskid>`;
    - the confirmation reads `aitask_gate.sh status <task_id>` before and
      after the write and compares the `review_requested` attempt;
    - neither `review-requested <task_id>` nor
      `recorded-pass <task_id> review_requested` appears in the recording
      block.

    That fixture has no `doc_review`, so it is not used for the full
    ordering.
  - **Real `fast` profile render** (`aitasks/metadata/profiles/fast.yaml`:
    `record_gates: true`, `doc_review: true`, so the procedure-gate block is
    rendered). Assert the full Step 8 ordering with an `ordered` check over the
    Step 8 slice:
      1. the invalidation and its `recorded-pass … review_approved`
         verification;
      2. `**Procedure-backed gates — run before review`;
      3. **Related work during this implementation**;
      4. **Documentation review**;
      5. **Show change summary**;
      6. the request recording (`gate_name=review_requested`) with its
         `review_approved` precondition and its before/after `status`
         attempt confirmation;
      7. **Ask for user approval using `AskUserQuestion`**.

      Assert that nothing else lies between steps 6 and 7.
    - the flag is set only after the verification line.
  - **`POSTIMPL` self-heal, in both renders:**
    - it precedes the merge-target pre-flight;
    - it re-runs `resume-point` and names the three branches `PLAN` → Step 5,
      `IMPLEMENT` → the IMPLEMENT route, and `POSTIMPL` → Stopped
      `outcome=in-flight` (never Step 9);
    - it is guarded by `review_cycle_repair_attempted`.
  - **Default profile (~1022):** replace the blanket ban with:
    - every `aitask_gate_record.sh` line in SKILL.md records a `pending`
      status and nothing else (the invalidation, the re-open, the self-heal);
    - no `gate_name=`, no `Gate Recording Procedure`, no `… pass` recording.

    The guarantee "default records no checkpoint pass" is kept.
  - **Both renders:**
    - the canonical Step 8 question is still present verbatim;
    - the invalidation is at the Step 8 top, before the procedure gates. That
      block is absent from the default render, so **default uses the anchors
      it actually has**: the "Explicit acceptance required — every iteration"
      paragraph, then the invalidation, then "Related work during this
      implementation", then "Show change summary", then "Ask for user approval
      using `AskUserQuestion`". The default render contains no
      `gate_name=review_requested`.
    - the `IMPLEMENT` re-open is conditioned on `review-requested <task_id>`;
    - the new message strings (the Check 4 hold message, the re-open,
      invalidation and self-heal notes) contain none of "never committed",
      "uncommitted work" or "implementation complete". The check is scoped by
      exact anchors, not run over the whole file.
- **task-abort:** extend the existing abort render/golden coverage, so the
  `review_approved` re-open appears next to the `plan_approved` one and is
  conditioned on `recorded-pass`.
- **`tests/test_gate_ledger_public_api.py`:** add the three readers and
  `OBSERVATION_GATES`; the `TaskGateState` fields agree.
- **Minimonitor:**
  - `test_minimonitor_filter_and_jump.py`: cycle, a REVIEW stop showing only
    REVIEW, validation, the hiding list;
  - `test_minimonitor_gate_phase_row.py`: the marks table and colour;
  - `test_mark_glyphs_single_source.py`: the glyph list;
  - `test_minimonitor_concern_action.py`: retirement compares stages.
- **`tests/test_review_loop.py`:** REVIEW gets the impl wording.
- **Unchanged-contract guards:**
  - `test_gate_reentry.sh`, `test_query_files_inflight.sh`,
    `test_gate_recorded_pass.sh`, `test_gate_codex_approvals.sh`;
  - `test_workflow_phase_prompt_drift.sh`, `test_gates_reference_drift.sh`,
    `test_doc_review_step8_contract.sh`;
  - the pick and shadow render tests.
- **Pre-fix control:** run the two new files against HEAD in a detached
  scratch worktree under the scratchpad, and classify every assertion:
  - must fail at HEAD: REVIEW, the exclusion, `review-hold`, the lifetime;
  - must pass at HEAD: `resume-point`, `archive-ready`, `inflight`, the Codex
    guard.

  Remove the worktree afterwards. No stash or restore.

## Verification
- Run the targeted suites above.
- Full Python suite: `set -o pipefail; bash tests/run_all_python_tests.sh`,
  reading the last line and attributing every failure.
- `shellcheck` on `aitask_gate.sh` and the new bash test.
- `aitask_skill_verify.sh`.
- `check_links.py --build`.
- Manual checks (offered at Step 8c):
  - a `fast` task at Step 8 shows `◊ REVIEW ⏸`;
  - after a respawn it shows `◊ REVIEW` and the counts are unchanged;
  - the REVIEW filter stop lists only that task;
  - kill the session at Step 8, then again mid-resume: neither re-pick offers
    archival;
  - an approval releases the hold.

## Risk

### Code-health risk: medium
- **New `PHASES` member:** a consumer the audit missed would treat REVIEW as
  unmatched · severity: medium · the full importer and literal audit,
  `stage_of`, and per-consumer tests · → mitigation: none
- **Three predicates over one gate pair:** future callers could confuse
  display freshness, the hold and the stale approval · severity: low · one
  shared `_review_cycle` helper, a lifetime-table docstring, contract tests
  · → mitigation: none
- **Three new ledger-conditional unguarded writes** (the invalidation, the
  `POSTIMPL` self-heal, the abort `review_approved` re-open) · severity: low ·
  they follow the `task-abort.md` precedent, always use `pending` (no receipt),
  are verified through the ledger rather than through the best-effort
  wrapper's exit status, and are pinned by ordered render tests, the Codex
  fixture and the injected append failures · → mitigation: none
- **A failed abort-time `review_approved` re-open followed by a crash before
  the next Step 8** routes `POSTIMPL` (no new request exists yet, so there is no
  hold) · severity: low · the abort warns with the repair command. The
  previous-cycle hole exists today, and the Step 8 invalidation closes it for
  every cycle that reaches Step 8 · → mitigation: none
- **Cross-version peers:** an older minimonitor reads REVIEW as `all`, and an
  older stamp reader reads it as UNKNOWN · severity: low · both show more, and
  this is documented · → mitigation: none
- **Shared in-flight files** (t2462_3's monitor trio, t2285) · severity: low ·
  edit-time gates (the trio checked together),
  a sha-chain, stop-and-ask, a note · → mitigation: none
- **Large render surface:** three skills' goldens plus the prerenders ·
  severity: low · verify, render tests, diff review · → mitigation: none

### Goal-achievement risk: medium
- **After a crash at Step 8, re-entry resumes at Step 7, not directly at the
  review** · severity: medium · optional per the task. The hold keeps archival
  withheld across any number of interruptions · → mitigation:
  t2565 (resume_review_requested_at_step8)
- **On a profile without gate recording, a hold recorded earlier under a
  gate-recording profile persists until in-session archival** · severity: low ·
  it only withholds a re-pick archival offer and never blocks Step 8 or Step 9.
  It is released by any later gate-recording approval · → mitigation: none
- **Profiles without gate recording get REVIEW only from the live tier and
  never set a hold** · severity: low · accepted and documented · → mitigation:
  none
- **During "Need more changes" the phase reads REVIEW (RUNNING)** · severity:
  low · intended · → mitigation: none

### Planned mitigations
- timing: after | name: resume_review_requested_at_step8 | type: enhancement | priority: low | effort: medium | inline_risk: medium | added_complexity: medium | addresses: crash at Step 8 re-runs Step 7 before the review instead of resuming at the review | desc: Let Re-entry Routing resume a task whose review hold is active straight at the Step 8 review, only after establishing that the approved plan's implementation is present in the CURRENT checkout (working-tree/HEAD inspection against the plan's touched paths, never commit-history grep, which matches message bodies and unrelated or reverted branches); fall back to Step 7 when presence is not established — Re-entry Routing, crash-recovery.md and goldens (resume_point contract kept 3-state) | created: t2565

## Post-implementation
Step 9: commit by path only, with
`feature: Record a review_requested checkpoint, a REVIEW workflow phase and a review hold (t2536)`.
Then the gates and archival. After landing, send the note to t2285.

## Post-Review Changes

### Change Request 1 (2026-12-16 17:41)
- **Requested by user:** verify and address four review concerns. (1) The
  real Claude Code Step 8 prompt is not recognised (new `Ask · <Header>` header,
  new footer). (2) The review hold ignores an approval that was explicitly
  re-opened after the request (abort, re-plan, Step 8 invalidation), so Check 4
  still offers archival. (3) The board's two new action lines claim more than
  the ledger records. (4) `phase_from_ledger_text` parses the history up to
  four times.
- **Changes made:**
  - (1) Confirmed live on Claude Code 2.1.348: every question widget renders
    `Ask · <Header>` (a tab row for several questions) and the footer
    `↑/↓ to navigate · enter to select · esc to cancel` (plus `←/→ to switch`
    for several questions). Neither regex matched. Measured with throwaway
    haiku sessions on a private tmux socket: plan-approval and tool-permission
    footers do not collide with the new question footer. An answered widget's
    header survives in scrollback, but the footer does not. The question text
    sits behind a `│` gutter and wraps; at 80 columns the Step 8 anchor is split.
    `claude_askuserquestion` accepts both footers; `_QUESTION_HEADER_RE`
    accepts the chip and both `Ask` shapes; `phase_from_screen` re-joins Claude
    gutter runs (`_claude_logical_lines`) before matching anchors. The same
    pattern and boundary also serve `review_loop` and `shadow_approval`.
  - (2) The hold is now "a request with no STANDING approval after it": the old
    condition, or the current `review_approved` is not `pass`. Display
    freshness and stale approval keep the narrower "no approval pass after the
    request" condition; at POSTIMPL (which needs a current approval pass) hold
    and stale coincide, so the self-heal trigger is unchanged.
  - (3) Board lines are now `review requested — check agent` and
    `no review approval recorded — resume`.
  - (4) Deferred to t2563 (low; coordinate with t2285).
- **Files affected:** `.aitask-scripts/monitor/prompt_patterns.py`,
  `.aitask-scripts/lib/workflow_phase.py`, `.aitask-scripts/lib/gate_ledger.py`,
  `.aitask-scripts/aitask_gate.sh` (usage text),
  `.aitask-scripts/board/board_workflow_phase.py`,
  `.claude/skills/task-workflow/gate-cli.md` (+ the three remote prerenders),
  `aidocs/gates/ledger-driven-reentry.md`, `aidocs/framework/shadow_agent.md`,
  `aidocs/framework/monitor_idle_and_prompt_detection.md`,
  `website/content/docs/tuis/board/reference.md`,
  `tests/test_workflow_phase_review.py` (real 2.1.348 captures; new lifetime
  rows), `tests/test_review_hold_pick_sequence.sh` (cases f, g, k, n),
  `tests/test_board_workflow_phase.py`, `tests/test_prompt_detection.py`.
- **Concern resolutions:**
  - (1) fixed — patterns + boundary + gutter join; the 2.1.348 widget shape is
    recorded in `shadow_agent.md` and the drift note in
    `monitor_idle_and_prompt_detection.md`. Pre-fix control: 17 subtests fail on
    the old matching; disabling only the gutter join fails the 80-column cases.
  - (2) fixed — `gate_ledger._review_cycle`; definitions updated in
    `gate-cli.md`, the `aitask_gate.sh` usage, `ledger-driven-reentry.md` and
    the board reference page.
  - (3) fixed — `board_workflow_phase.py` and the board reference page (which
    now also says the ledger cannot tell whether the agent is still at the
    prompt).
  - (4) deferred — t2563.
  - Surfaced while measuring, not part of the concerns: `claude_help_bar` no
    longer matches the 2.1.348 permission dialog footer (pre-existing; recorded
    in the drift note; offered as an upstream follow-up at Step 8b).

### Change Request 2 (2026-12-16 18:21)
- **Requested by user:** verify and address four more concerns. (1) The monitors
  hand the raw `capture-pane -e` text to `workflow_phase.compose`, and the
  2.1.348 header and gutter carry SGR escapes, so the live Step 8 prompt is
  still missed. (2) The Check 4 message, the pick label and the board line say
  "no approval recorded" although the hold now also covers a re-opened
  approval. (3) Inside a joined gutter paragraph the later WORKFLOW_PROMPTS
  table entry wins instead of the last anchor in reading order. (4) Drop pure
  task-id attribution tags from new comments (t2554_1's uncommitted guidance).
- **Changes made:**
  - (1) `GateSummaryCache.phase_for` strips ANSI (existing `strip_ansi`) before
    composing; it is the one place all three monitors hand a screen to
    `workflow_phase`, which keeps no monitor import. Measured the styling on a
    fresh 2.1.348 probe capture (`\x1b[1mAsk\x1b[0m…`, `\x1b[2m│\x1b[0m`).
  - (2) "no current review approval" wording: Check 4 message, pick Step 2.0
    label (`review requested, no current approval — resume`) and Notes, board
    line (`no current review approval — resume`), board reference page, tests,
    goldens and prerenders.
  - (3) `phase_from_screen` takes, within each logical line, the anchor whose
    match starts last.
  - (4) Left as is (see resolutions).
- **Files affected:** `.aitask-scripts/monitor/monitor_core.py`,
  `.aitask-scripts/lib/workflow_phase.py`, `.aitask-scripts/board/board_workflow_phase.py`,
  `.claude/skills/task-workflow/SKILL.md`, `.claude/skills/aitask-pick/SKILL.md.j2`,
  goldens (task-workflow SKILL-*, aitask-pick SKILL-*-claude) and remote
  prerenders, `website/content/docs/tuis/board/reference.md`,
  `tests/test_workflow_phase_review.py` (styled capture through
  `_finalize_capture` + `phase_for`; reading-order cases),
  `tests/test_board_workflow_phase.py`.
- **Concern resolutions:**
  - (1) fixed — `monitor_core.GateSummaryCache.phase_for`; pre-fix control
    (strip disabled) fails all three ledger cases.
  - (2) fixed — every site listed above; the board reference page states it.
  - (3) fixed — `workflow_phase.phase_from_screen`; pre-fix control
    (table-order selection) fails both reading-order cases.
  - (4) left as is — the guidance is not committed and the HEAD convention still
    tags task ids; it is a source-comment style item with no doc effect, and the
    reviewer marked it follow-up. t2554_1's rollout owns applying it.

### Change Request 3 (2026-12-16 18:35)
- **Requested by user:** (1) the comment rule from t2554_1 has landed
  (`d9037b286`; CLAUDE.md/AGENTS.md): drop attribution-only task IDs from the
  source comments this task added. (2) Strip ANSI only when `compose` will read
  the screen. (3) Align the remaining hold explanations with
  `gate_ledger._review_cycle`.
- **Changes made:**
  - (1) Removed every `t2536` comment/docstring/label tag from this task's
    added source lines (scripts, tests, `gates_reference.yaml`); kept test
    identifiers (`t2536_*.md` fixtures, `_t2536_order`) and design
    explanations. Re-synced the live `gates.yaml` (comment-only change).
  - (2) `GateSummaryCache.phase_for` strips only when `awaiting_input is True`;
    a spy test pins zero strips for a running pane and one for a waiting one.
  - (3) Pick Step 2.0 note, `WorkflowPhase.review_hold` comment, the
    `test_workflow_phase_review.py` introduction and the `gate-recording.md`
    note now say "no standing approval (none recorded, or one re-opened since)".
- **Files affected:** the scripts and tests carrying the removed tags,
  `.aitask-scripts/gates_reference.yaml` (+ live `gates.yaml`),
  `.aitask-scripts/monitor/monitor_core.py`, `.claude/skills/aitask-pick/SKILL.md.j2`,
  `.claude/skills/task-workflow/gate-recording.md`,
  `.aitask-scripts/board/board_workflow_phase.py`, goldens and remote
  prerenders.
- **Concern resolutions:** no documentation page changed in this request; the
  pages whose implementation sources changed get their claims re-checked.

## Final Implementation Notes
- **Actual work done:** everything in the plan:
  - the record-only `review_requested` gate (registry + live registry);
  - `gate_ledger` readers (`_review_cycle`, `review_hold_from_text`,
    `review_requested_from_text`, `review_approval_stale_from_text`,
    `OBSERVATION_GATES`, `TaskGateState` fields, CLI subcommands);
  - `aitask_gate.sh review-hold` / `review-requested`;
  - the REVIEW display phase (`PHASES`, `PHASE_STAGE`, `stage_of`, step8
    anchor → REVIEW, ledger refinement);
  - task-workflow Step 8 invalidation and request recording, Check 4 hold,
    IMPLEMENT display re-open, POSTIMPL self-heal, `task-abort.md` re-open,
    `gate-recording.md` / `gate-cli.md`;
  - the pick Step 2.0 label;
  - the board's attended-review / hold action lines;
  - the `review_loop` and shadow stage mapping;
  - the minimonitor REVIEW filter stop, stage-based feedback retirement,
    `◊` glyph in `#a0359c` and font-coverage evidence;
  - docs (monitor/minimonitor/board reference, minimonitor how-to,
    `shadow_agent.md`, `ledger-driven-reentry.md`,
    `monitor_idle_and_prompt_detection.md`);
  - new tests `tests/test_workflow_phase_review.py` and
    `tests/test_review_hold_pick_sequence.sh`, plus updates to the existing
    render, board, minimonitor, prompt-detection and API tests.
- **Deviations from plan:**
  - Sequence case (h2) uses an UNBOUND Codex plan pass instead of the planned
    NOTES fixture; the routing fact it pins (the self-heal re-routes to PLAN)
    is the same.
  - The stale-signature precedence board test runs at function level: a real
    stale signature needs the git digest fixture.
  - The review rounds widened the hold from "no approval pass after the
    request" to "no standing approval after the request"
    (Change Request 1). Display freshness and stale approval keep the narrower
    condition.
  - Not in the plan; the review rounds found it: Claude Code 2.1.348's
    question widget was not recognised at all (new footer, `Ask · <Header>`
    header, styled, wrapped `│` gutter). Fixed in `prompt_patterns.py`,
    `workflow_phase.py` (header, gutter join, reading-order anchors) and
    `monitor_core.GateSummaryCache.phase_for` (ANSI strip when awaiting
    input). This also restores awaiting-input detection of Claude questions for
    the monitors, `review_loop` and `shadow_approval`.
  - Task-ID attribution tags were removed from the added source comments once
    t2554_1's rule landed (`d9037b286`).
- **Issues encountered:**
  - Line-based order checks failed on anchors sharing a line (switched to
    offsets).
  - The order of live-agent counts and of shared-filter writes changed with the
    new REVIEW stop; the pins in `test_minimonitor_filter_and_jump.py`,
    `test_minimonitor_shared_filter.py`, `test_gate_registry_parser_quirks.py`
    (9 gates) and `test_board_task_manager.py` were updated. The board's two
    action strings are inlined rather than module constants, which keeps the
    moved-names contract unchanged.
- **Key decisions:**
  - `resume_point` stays 3-state.
  - REVIEW maps to the IMPLEMENT stage everywhere a consumer branches.
  - Writes are verified on the ledger, never via the recorder's exit status.
  - The Step 8 request is confirmed by the `status` attempt comparison.
  - The hold withholds only archival advice.
  - The ANSI strip lives at the monitors' one composition boundary, so
    `workflow_phase` keeps no monitor import.
- **Documentation review:**
  - `aidocs/gates/ledger-driven-reentry.md`, `aidocs/framework/shadow_agent.md`
    and `aidocs/framework/monitor_idle_and_prompt_detection.md`:
    level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. The one
    finding is "page sets no `depth` field", left as is: aidocs are contributor
    references outside the site's reader-level model, and the gap predates this
    task.
  - `website/content/docs/tuis/board/reference.md` and
    `website/content/docs/tuis/minimonitor/how-to.md`: level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok.
  - Excluded by the user (not this task's edits):
    `aidocs/codeagents/codex_questions.md`,
    `aidocs/framework/aitasks_extension_points.md`,
    `website/content/docs/development/merge-mutex.md`,
    `website/content/docs/installation/known-issues.md`.
  - `website/content/docs/tuis/minimonitor/reference.md` and
    `website/content/docs/tuis/monitor/reference.md`: level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok. The change surface classified both
    OTHER (dirty at claim time) although every hunk is this task's; the final
    commit guard refused them as unpresented, and the user chose to review and
    include them. The monitor REVIEW row now says a review was requested rather
    than that one is waiting. `check_links.py --build` passed.
- **Upstream defects identified:**
  - `.aitask-scripts/monitor/prompt_patterns.py:225 — claude_help_bar no longer matches Claude Code 2.1.348's tool-permission footer ("tab to amend · ctrl+x r to report unwanted prompt · esc to cancel"); the dialog is flagged only via claude_proceed when its question line falls in the 6-line window`
  - `tests/test_workflow_phase_standalone.sh:157 — "two documented shadow-side sites" fails at HEAD: minimonitor_app.py has no agent_key_from_command(shadow_command) call left`
  - `tests/test_sitrep_focus.py:1051 — HarvestTimeoutTests pre-fix control fails under the parallel suite's load and passes alone (timing flake)`
