---
Task: t2564_fix_claude_help_bar_for_2_1_348_permission_footer.md
Base branch: main
Output branch: main
---

# t2564 — `claude_help_bar` for Claude Code 2.1.348, plus two stale/flaky tests

## Context

Claude Code 2.1.348 (installed here) changed the tool-permission dialog footer
from `Esc to cancel · Tab to amend · ctrl+e to explain` to
`tab to amend · ctrl+x r to report unwanted prompt · esc to cancel` (lower case,
`esc to cancel` moved to the end). `claude_help_bar`
(`.aitask-scripts/monitor/prompt_patterns.py:225`) matches none of it, so the
dialog is flagged only when its `Do you want to proceed?` header happens to fall
inside the 6-line detection window (`claude_proceed`). With more option rows or
wrapped options (long "always allow access to <dir>" labels at 80 columns) the
header leaves the window and the pane reads as **idle** — monitor, minimonitor,
the review loop and `lib/shadow_approval.py` (which reuses the same regex
objects) all miss it. Recorded in
`aidocs/framework/monitor_idle_and_prompt_detection.md` ("Measured drift,
2.1.348").

Two unrelated test defects were spawned with it from t2536:
- `tests/test_workflow_phase_standalone.sh:157` counts
  `agent_key_from_command(shadow_command)` in `minimonitor_app.py` and expects 2.
  t1509 replaced both sites with one resolver,
  `_resolve_shadow_agent_key` (`minimonitor_app.py:6476`, which calls
  `workflow_phase.agent_key_from_pane` once) awaited from two call sites
  (`:6562`, `:6723`). The count has been 0 since; the check is stale, not the code.
- `tests/test_sitrep_focus.py` `HarvestTimeoutTests._naive` (the pre-fix control
  at `:1051`) kills the harvest runner via `subprocess.run(..., timeout=2)`. Under
  parallel-suite load the bash leader can be killed before the Python worker
  reaches the pause fifo, so `wait_reached` fails ("never reached"). It is a
  timing race, not a product bug.

Working on the current branch (`main`), profile `fast`.

### Pre-phase (risk mitigations)

1. [measure_every_selection_state] During Step 1, capture the footer line with
   the cursor on **each** option (1..N) of **both** the Edit/Write dialog and the
   Bash dialog, at both geometries, and write them into the plan's notes as a
   table (dialog × option → exact footer text). Step 2's regex is finalized only
   against that table; every row must match the new arm.

## Step 1 — Live measurement (2.1.348 permission dialog)

Throwaway Haiku session on a **private tmux socket** (`tmux -L t2564_probe`, raw
tmux is fine — this is a scratch probe, not framework code), cwd = a scratch dir
under the session scratchpad. Ask it to write a file in a second, long-named
scratch directory outside its cwd (forces the Edit/Write permission dialog whose
option 2 is "Yes, and always allow access to <dir> …"), and in a later turn a
Bash command (the Bash dialog's option set).

At **120x30** and **80x24** capture with
`capture-pane -p -e -S -200` (the t1540 fixture path):
- SEL1 (option 1 selected), SEL2 (cursor moved to option 2 — the state where
  2.1.233 dropped `Tab to amend`), plus option 3/4 footers for the record;
- LATER: the same dialog kind after a further turn (transcript above changed).

Record for every frame: the exact bottom line (footer), what sits directly
above it (option row? blank row? description row?), whether anything is drawn
**below** it (status line, blank rows), the header's distance from the bottom,
the frame's row count, and the kind production reports
(`monitor_core.classify_content(..., pp.all_patterns(), PaneCategory.AGENT, "claude")`).
Specifically look for a **cutoff transition**: a selection move that adds or
removes a row (selected-option description, wrapped label) so the
`Do you want to proceed?` header crosses the 6-line window and the reported kind
flips `claude_proceed` ↔ `claude_help_bar` between two adjacent selection
frames. Step through every adjacent pair (1→2, 2→3, 3→4 and back) at both
geometries, plus a narrower geometry (e.g. 80x12) chosen to put the header
right at the cutoff if the first two never straddle it.
Kill the probe server afterwards (`tmux -L t2564_probe kill-server`, our own socket only).

## Step 2 — Widen `claude_help_bar` (prompt_patterns.py)

Keep the existing 2.1.233 arm verbatim (strict widening of what matched
before) and add a 2.1.348 arm that matches the **complete observed footer
line(s)**, never a loose combination of affordances:

- **Whole line, one line.** `(?m)^[ \t]*<footer>[ \t]*$`, separators written as
  `[ \t]+·[ \t]+` — never `\s`, which crosses newlines and let affordances split
  across separate lines match the earlier draft.
- **Exact affordance sequence(s) as measured**, as a small alternation of the
  full footers seen in the Step 1 table (e.g.
  `tab to amend · ctrl\+x r to report unwanted prompt · esc to cancel` and, if
  option 2 drops amend, `ctrl\+x r to report unwanted prompt · esc to cancel`).
  No open-ended `(?: · [^·]+)*` filler. Never bare `esc to cancel` (shared with
  the question widget and plan approval — t1474 rule).
- **The suffix is the measured live ending, always.** The live dialog
  *replaces* the composer, so what follows the footer down to the end of the
  capture is what tells a live dialog from a quoted copy (a transcript example
  with `4. No` and the exact footer, followed by the at-rest composer, has a
  numbered row directly above its footer too). So:
  - if nothing is ever drawn below the live footer → the footer must be the
    last non-blank row: `[ \t]*(?:\n[ \t]*)*\Z` (as `codex_mcp_form` does);
  - if the captures show rows below it (e.g. a status line) → the suffix
    matches **exactly the observed live rows** (their count and shape), and
    must not admit any composer row: no full-width `─` rule line and no
    `❯`+NBSP prompt line (the composer grammar `review_loop` documents).
  A numbered option row above the footer may be required **in addition** when
  every capture shows one. It is never the only structural requirement.
  Check `classify_content` and `shadow_approval.check` (which `.search` the tail,
  with or without a trailing newline) both still match the real frames.

If some selection state shows neither affordance, report it and keep the
pattern bounded. Known limit (same disposition as `claude_trust_folder`): a
geometry-faithful reproduction of the dialog's last rows *is* the dialog as far
as captured text goes — document it in the comment. Update the comment
block above the pattern with the 2.1.348 measurement (states, geometries,
footers), and that it is still listed last so the question widget
(`↑/↓ to navigate · enter to select · esc to cancel`) and plan approval
(`ctrl+g to edit in … · esc to cancel`) keep first-wins precedence.

`shadow_approval.py` needs no change (it imports the pattern object and treats
both kinds alike) — verified by a test below.

## Step 2b — Same-dialog kind equivalence in the review loop

`review_loop.classify_followed_change` returns WORK on
`prev_kind != curr_kind` before any boundary lookup. `claude_proceed` and
`claude_help_bar` are the **same permission dialog**, reported by different
kinds depending only on whether its header is inside the 6-line window; they
already share one boundary object. So a selection move that changes the
dialog's row count by one can flip the kind and fire the loop on a cursor move
(the pre-fix form of this was `claude_proceed` ↔ no kind, also WORK).

Fix, scoped to that one dialog:
- `.aitask-scripts/monitor/review_loop.py`: add
  `SAME_DIALOG_KINDS: dict[tuple[str, str], str]` mapping
  `("claude", "claude_proceed")` and `("claude", "claude_help_bar")` to one
  dialog id (`"claude_permission"`), with the comment explaining the one-dialog,
  two-kinds rationale (cross-referencing `_CLAUDE_PERMISSION_RE`). In
  `classify_followed_change`, compare `_dialog_of(agent_key, prev_kind)` vs
  `_dialog_of(agent_key, curr_kind)` (identity mapping for every other kind)
  instead of the raw kinds. The boundary lookup is unchanged — both kinds
  resolve to the same `_CLAUDE_PERMISSION_RE`, so the block comparison is the
  same whichever kind is current.
- Only applied when live captures reproduce the flip **or** a constructed pair
  shows it; either way the equivalence is restricted to the two kinds that
  already share a boundary object, and a guard test asserts every
  `SAME_DIALOG_KINDS` group shares one boundary
  (`NATIVE_DIALOG_BOUNDARIES[k1] is NATIVE_DIALOG_BOUNDARIES[k2]`), so the
  table cannot widen to unrelated dialogs.
- Kinds of different dialogs (e.g. `claude_plan_approval` → `claude_help_bar`,
  `claude_askuserquestion` → `claude_proceed`) still classify WORK — a test pins
  this.

## Step 3 — Tests for the pattern

- `tests/review_loop_fixtures.py`: add the captured 2.1.348 frames
  (`CLAUDE_2348_PERMISSION_SEL1/SEL2/LATER_RAW` per geometry measured), stored at
  full extent, with a docstring paragraph like the t1540 one (version, date,
  geometry, which kind each reports and why).
- `tests/test_review_loop.py` `ClaudePermissionBoundaryTests.GEOMETRIES`: add
  2.1.348 rows **only for SEL1/SEL2/LATER trios whose frames all report one
  stable kind** (the table asserts a single expected kind for every frame of a
  row). This brings them under the existing trio guard, SELECTION_ONLY, WORK,
  stripped-differ, geometry-kind and option-2-detected tests. At least one row
  must be a geometry where the header is outside the window (stable kind
  `claude_help_bar`): that is the case the defect is about. Pairs that cross
  the cutoff never go in this table; they go in the per-frame tests below.
- **Production-classified selection pairs** (new
  `ClaudePermission2348SelectionTests` in `tests/test_review_loop.py`): for
  every adjacent captured selection pair (1→2, 2→3, 3→4 and reverse, every
  geometry), classify **each frame separately** through
  `mc.classify_content(...)` and feed *those* kinds and `awaiting_input` into
  `rl.classify_followed_change` — never one forced kind for both frames, which
  is how the existing `GEOMETRIES` helper hides a flip. Each pair is a record
  `(sel_a, sel_b, expected_kind_a, expected_kind_b)`, and every frame's own
  expected kind is asserted before classification, so a crossing pair is
  pinned per frame. Expect `SELECTION_ONLY`.
  Include the cutoff-transition pair (header crossing the window, kinds
  differing): a premise assertion that the two frames really report different
  kinds, then `SELECTION_ONLY`. If no live capture straddles the cutoff, derive
  the pair from real frames by removing one dialog row above the options of a
  captured frame (documented as derived, not captured), so the transition is
  still covered. Plus each SEL1→LATER pair (production kinds) → `WORK`.
- `SAME_DIALOG_KINDS` guard tests (Step 2b): group members share one boundary
  object; a cross-dialog kind change still returns WORK.
- `tests/test_prompt_detection.py`: a `_check_claude_2348_permission_footer_detected`
  with captured footer snippets for every measured selection state, where the
  header is **outside** the 6-line window → `awaiting_input` True, kind
  `claude_help_bar`. Negative controls:
  - the 2.1.348 question-widget and plan-approval footers keep their own kinds;
  - a bare `… · esc to cancel` line (no permission affordance) → no kind;
  - **the new footer quoted in ordinary output** — inline in a prose sentence,
    in backticks, and as a stand-alone line followed by more agent output → no
    kind;
  - **a transcript example shaped like the dialog's tail** — a numbered row
    (`   4. No`) directly above the exact footer, followed by an empty
    composer, in **two depths**:
    - *short* (the one that proves the suffix): only the three composer rows
      (rule / `❯`+NBSP prompt / rule) below the footer, so the numbered row
      **and** the footer sit inside the last 6 lines. Premise assertion: both
      are within `lines[-6:]` of the stripped frame (and within
      `shadow_approval.TAIL_LINES`), so removing the live-ending suffix is
      visible to every consumer, not only to shadow readiness;
    - *full* (realism): the complete at-rest ending from
      `CLAUDE_AT_REST_RAW` (composer plus status rows), which pushes the
      footer out of the 6-line window. It stays as a regression case but is
      not relied on for the suffix check.
    Both built from real at-rest capture rows. Asserted through
    **both consumers**: `monitor_core.classify_content` reports no kind (not
    `claude_help_bar`), and `review_loop.shadow_state` / `shadow_prompt_ready`
    give the same ready answer as for the same composer without the example
    above it (never `dialog`). Same frame through
    `shadow_approval.check` → `DETAIL` not `claude_permission`;
  - **affordances split across lines, with the split between the report and
    cancel affordances** (`tab to amend · ctrl+x r to report unwanted prompt ·`
    on one line, `esc to cancel` on the next), so neither row is itself an
    accepted footer, including the shorter `ctrl+x r …` form if that is
    measured → no kind.
  Register it in the file's check list.
- `ScopedBoundaryDoesNotOverreachTests` keeps passing unchanged (the widening
  must not reach at-rest/typed/streaming frames).
- Shadow side: next to the existing `F.CLAUDE_PERMISSION` case
  (`tests/test_shadow_approval.py:124`, fixtures in
  `tests/shadow_approval_fixtures.py`), add a 2.1.348 frame with the header out
  of the window → `APPROVAL=UNSUPPORTED`, `AGENT=claude`,
  `DETAIL=claude_permission`.
- Pre-fix controls (temporary, restored after): (1) revert only the regex →
  the new `claude_help_bar` detection assertions fail; (2) remove only the
  `SAME_DIALOG_KINDS` comparison → the cutoff-transition pair returns WORK.

## Step 4 — Re-point the standalone site-count check

`tests/test_workflow_phase_standalone.sh` Guard 3: replace the stale count with
the current structure, keeping hit counts (never `grep -q`):
- `workflow_phase.agent_key_from_pane, command` in `minimonitor_app.py` → `1`
  ("one shadow-side resolver derives the shadow agent");
- `await self._resolve_shadow_agent_key(` → `2` ("two documented shadow-side
  call sites go through it");
- update the comment ("two shadow-side sites … since t1509 one resolver,
  `_resolve_shadow_agent_key`, awaited from two sites"). Keep the stray check.

## Step 5 — De-flake the sitrep pre-fix control

`tests/test_sitrep_focus.py` `HarvestTimeoutTests._naive`: replace the fixed
2-second `subprocess.run(..., timeout=2)` with a deterministic reproduction of
the same naive behaviour — `Popen` the runner (stdout/stderr pipes), wait until
the worker reports `apply:validated <pid>` (`self.wait_reached(fifo)`), then
kill **only the bash leader** (`p.kill(); p.wait()`) and close its pipes, which
is exactly what `subprocess.run(timeout=)` does. The rest (lease release, fifo
release, orphan-write / guard-stop assertions) is unchanged. Both callers
(`test_pre_fix_control_naive_runner_orphan_writes`,
`test_guard_only_control_orphan_stops`) keep their assertions. Comment explains
why: a fixed timeout raced the worker's start under load.

`test_timeout_kills_the_worker_before_release` exercises the **real** harvest
timeout (`AITASK_SITREP_HARVEST_TIMEOUT=2`), whose clock starts when harvest
starts, so a loaded worker can miss `apply:validated` before the 2 s expire.
Give it startup headroom while keeping it a real-timeout test:
- a class constant `REAL_TIMEOUT_S = 10` (comment: headroom for worker startup
  under parallel-suite load; the worker parks on the fifo, so the test costs
  ~timeout + grace, ≈ +8 s over today), used for the env value and the expected
  `FOCUS_FAILED:<rid>|harvest_timeout:10s` string;
- `wait_reached(fifo, timeout=REAL_TIMEOUT_S + 30)` — the worker must reach the
  checkpoint *before* the timeout fires (premise), with a failure message saying
  so if it does not;
- every existing assertion kept: whole group killed (`pid_alive(worker)` False),
  lease released (`op_nonce == ""`), no fifo reader, no todo write, no sources,
  no receipt, returncode 1.

## Step 6 — Docs

- `aidocs/framework/monitor_idle_and_prompt_detection.md`: update the 2.1.348
  drift note — `claude_help_bar` now accepts the 2.1.348 footer (with the
  measured option-state footers); remove the "reads as idle" statement.
- `aidocs/framework/shadow_agent.md` (~:1890–1930, the permission-boundary
  section): name both footer generations, and document that the two kinds are
  one dialog for the kind-change check (`SAME_DIALOG_KINDS`) — why, and that
  members must share one boundary object.

### Post-phase (risk mitigations)

1. [overreach_negative_control] Four temporary mutations of the new 2.1.348
   arm, one at a time, each restored before the next, each expected to fail a
   *specific* negative control (the bare-cancel one alone would pass with the
   other two defects present):
   - bare `esc to cancel` → the bare-footer control fails;
   - drop the line/structural anchoring (plain substring of the full footer) →
     the quoted-in-ordinary-output controls fail;
   - drop only the live-ending suffix (keep whole-line + numbered-row-above) →
     the **short** transcript-example-above-composer control fails through
     all three consumers (`classify_content`, `shadow_state` /
     `shadow_prompt_ready`, `shadow_approval.check`);
   - separators `\s+` instead of `[ \t]+` → the report/cancel split-line
     control fails (premise: under the shipped regex it passes, and neither of
     its rows matches on its own).
   Also record which `ScopedBoundaryDoesNotOverreachTests` subtests fail under
   the first mutation. Restore, confirm everything passes, and record the
   results in the plan's notes.

## Verification

```bash
python3 tests/test_prompt_detection.py
python3 -m pytest tests/test_review_loop.py -q        # or unittest
bash tests/test_workflow_phase_standalone.sh
python3 -m pytest tests/test_sitrep_focus.py -q -k HarvestTimeout
bash tests/test_workflow_phase_prompt_drift.sh
python3 -m pytest tests/test_minimonitor_concern_smoke.py tests/test_prompt_scoping_live.py -q
python3 -m pytest tests/test_shadow_approval.py -q
bash tests/run_all_python_tests.sh 2>&1 | tail -3    # check ${PIPESTATUS[0]}
```

Sitrep de-flake: run the whole `HarvestTimeoutTests` class (all three tests,
including `test_timeout_kills_the_worker_before_release`) ~5 times under load —
background `yes > /dev/null` loops, one per CPU, started by us and killed by
PID afterwards — and once alone; all must pass.

## Risk

### Code-health risk: low
- The widened `claude_help_bar` could match a non-permission Claude surface that ends in `… · esc to cancel` and report a wrong kind (and anchor the review-loop boundary on an unmeasured dialog) · severity: low · → mitigation: inline post-phase overreach_negative_control

- `SAME_DIALOG_KINDS` relaxes the review loop's kind-change short-circuit; if it ever grouped kinds of different dialogs, real progression between them would read as SELECTION_ONLY and the loop would stay silent · severity: low · → mitigation: covered in-plan by the Step 2b shared-boundary guard test and the cross-dialog WORK test (no separate mitigation)

### Goal-achievement risk: low
- The option-2 (and option-3/4) footers of the 2.1.348 permission dialog are not yet measured; if one selection state shows neither `tab to amend` nor `ctrl+x r to report`, a cursor move still flips `awaiting_input` and the review loop fires on it · severity: medium · → mitigation: inline pre-phase measure_every_selection_state

### Planned mitigations
- timing: pre-phase | name: measure_every_selection_state | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — unmeasured option-state footers | desc: capture the footer for every option state of both permission dialogs before finalizing the regex
- timing: post-phase | name: overreach_negative_control | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — over-broad help-bar matching | desc: mutate the new arm to bare `esc to cancel` and confirm the scope tests fail, then restore

## Step 9 (Post-Implementation)

Review, commit (`bug: … (t2564)`), plan consolidation and archival per
task-workflow Step 8/9.
