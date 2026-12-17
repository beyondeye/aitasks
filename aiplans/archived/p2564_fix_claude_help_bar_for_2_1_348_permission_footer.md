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

## Measurement notes (Step 1 / pre-phase measure_every_selection_state)

Measured 2026-12-17, Claude Code 2.1.348 (Haiku 5.5), private socket
`tmux -L t2564_probe`, `capture-pane -p -e -S -200`, cursor position verified
from the capture before every frame (blind Up/Down presses were dropped).

| dialog | option selected | footer (exact) |
|---|---|---|
| Bash (`Do you want to proceed?`, 4 options) | 1. Yes | `tab to amend · ctrl+x r to report unwanted prompt · esc to cancel` |
| Bash | 2. Yes, and don't ask again for: … | `ctrl+x r to report unwanted prompt · esc to cancel` |
| Bash | 3. Yes, and switch to auto mode … | `ctrl+x r to report unwanted prompt · esc to cancel` |
| Bash | 4. No | `tab to amend · ctrl+x r to report unwanted prompt · esc to cancel` |
| Bash | 1, amend mode (after Tab, while typing) | `ctrl+x r to report unwanted prompt · esc to cancel` |
| Write (`Do you want to create probe.txt?`, 3 options) | 1. Yes | `tab to amend · ctrl+x r to report unwanted prompt · esc to cancel` |
| Write | 2. Yes, and switch to accept edits …; always allow access to <dir> … | `ctrl+x r to report unwanted prompt · esc to cancel` |
| Write | 3. No | `tab to amend · ctrl+x r to report unwanted prompt · esc to cancel` |

Same two footers at 120x30, 80x24, 100x11, 120x10, 80x11. Every footer is the
last non-blank row: only blank rows follow it (1–3; the count changes with
selection at 80 columns because option 2's label is truncated to one row with
`…` when selected and wraps to two otherwise). The row directly above it is a
blank row (tall panes) or a scroll indicator `↑ N more lines` (short panes) —
never an option row, so no option-row requirement is possible.

Kind reported by production at HEAD (window = last 6 rows incl. trailing blanks):

| geometry | header row (from bottom) | kind, every option state |
|---|---|---|
| 120x30 | -8 | none (reads idle) |
| 80x24 | -9 | none |
| 100x11 | -7 | none |
| 80x11 | -8 | none |
| 120x10 | -6 | `claude_proceed` |

So at HEAD a 2.1.348 permission dialog is undetected at every tall geometry:
2.1.348 draws a blank row between the options and the footer, which pushes even
a 4-option header to -7/-8. The Write dialog's header (`Do you want to create
<file>?`) is not `Do you want to proceed?` at all, so `claude_proceed` and the
review-loop boundary never anchor it; the footer is its only detection.

Cutoff transition: a cursor move never moves the header (the dialog keeps its
top row; a selection-driven row-count change only moves the footer into or out
of a trailing blank row). It IS reproduced live by **amend typing**: at 120x10
the header is at -6 (`claude_proceed`); typing amend text into option 1 until
it wraps moves it to -7 (no kind at HEAD, `claude_help_bar` after the fix) —
captured as `amend/a2_short` → `amend/a3_wrap1`.

Side observation (out of scope): the workspace-trust dialog is un-numbered
again on 2.1.348 (`❯ No, exit` / `Yes, I trust this folder`), with footer
`enter to confirm · esc to cancel`.

## Control results (pre-fix controls + post-phase overreach_negative_control)

Each mutation was applied alone and the source was restored from a scratch copy
(sha256 checked) before the next. Every control failed where it was aimed:

| mutation of the 2.1.348 arm | failing assertions |
|---|---|
| arm removed (pre-fix control 1) | `_check_claude_2348_permission_footer_detected`; `ClaudePermissionBoundaryTests` option-2-detected + geometry-kind; all four `ClaudePermission2348SelectionTests` tests; `test_claude_2348_permission_footer_unsupported` |
| bare `esc to cancel` | negative control "bare cancel"; `_check_codex_mcp_form_detected` (Claude help bar shadows the Codex form); all three `PermissionFooterTranscriptCopyTests` consumers; 11 Codex `test_shadow_approval` parse tests. No `ScopedBoundaryDoesNotOverreachTests` subtest failed: its frames contain no `esc to cancel` |
| plain substring (no anchoring) | negative control "inline in prose"; all three transcript-copy consumers |
| `\Z` live-ending suffix dropped (`$` instead) | negative control "standalone, more output after"; the SHORT transcript-copy frame through all three consumers (`classify_content`, `shadow_state`/`shadow_prompt_ready`, `shadow_approval.parse_capture`) |
| `\s+` separators | negative control "split report\|cancel (full)" only (the premise check confirms neither split row matches alone) |
| `SAME_DIALOG_KINDS` comparison removed (pre-fix control 2) | `test_amend_wrap_crossing_the_cutoff_is_selection_only` only |

Sitrep: `HarvestTimeoutTests` (3 tests) passed alone (14.6 s) and 5/5 runs
under one `yes` loop per CPU (load average ~30).

## Sitrep control: second root cause, found by the full suite

The first full-suite run failed `test_pre_fix_control_naive_runner_orphan_writes`
(todo written, no receipt), although it had passed alone and 5/5 under load. Cause:
`tests/run_all_python_tests.sh` exports `PYTHONUNBUFFERED=1`; the orphan worker
inherits the leader's stdout/stderr pipes, and once the naive runner closes them
the orphan's first `print` (after the todo write, before the receipt) raises
BrokenPipeError. Buffered, the failure only happens at exit, after the receipt.
Deterministic under `PYTHONUNBUFFERED=1`, and the committed (HEAD) test fails the
same way, so it predates this task's change. Fix: `_naive` keeps the leader's
pipe read ends open until the orphan has exited, then closes them. Verified:
`HarvestTimeoutTests` 2/2 buffered, 2/2 unbuffered, 5/5 unbuffered under one
`yes` loop per CPU, and the whole `test_sitrep_focus.py` (106) under `-n 4
--dist loadfile` with `PYTHONUNBUFFERED=1`.

Full suite otherwise: 15122 passed; the only other failure,
`test_textual_markup_colours` on `frozen_fleet_dialog.py:64` `bright_blue`, comes
from another session's uncommitted edit to that file (not in HEAD, not touched here).

## Post-Review Changes

### Change Request 1 (2026-12-17 12:05)
- **Requested by user:** [medium, blocking] A Bash -> Write transition loses the
  work signal. Both dialogs report `claude_help_bar`, the Bash-only boundary
  cannot locate the Write prompt, so the change is UNKNOWN and no recheck fires.
  Give the Write prompt measured boundary coverage; test real progress into Write
  and navigation within one Write dialog.
- **Verified:** CONFIRMED. Reproduced with the recorded frames: Bash -> Write,
  Write -> Bash and Write sel1 -> sel2 all classified `unknown`. This change caused
  the regression: before it, these 2.1.348 dialogs were undetected, so every change
  was WORK (spurious fires on navigation, but progress never lost). Detection
  without a boundary turned that into lost progress for every permission dialog
  whose header the boundary did not know (Write, and Edit too).
- **Changes made:**
  - Live probe (private socket `t2564_probe2`, Haiku, 120x30): one turn running
    Bash -> Write -> Edit, each dialog approved on option 1, the next captured
    when it appeared, cursor verified; `#{history_size}` 18 / 21 / 29. Headers:
    `Do you want to proceed?`, `Do you want to create probe3.txt?`, `Do you want
    to make this edit to probe3.txt?` (bare file name even for a long path); all
    three share the footer and report `claude_help_bar`.
  - `prompt_patterns.py`: one literal `_CLAUDE_PROCEED_HEADER` now builds both
    the unchanged kind selector `CLAUDE_PROCEED_LINE_RE` (byte-identical pattern)
    and a new boundary `CLAUDE_PERMISSION_HEADER_RE` = whole-line proceed |
    create <file> | make this edit to <file>, file = one token without space,
    `/` or `?`. The selector stays proceed-only, so detection kinds do not change.
  - `review_loop.py`: `_CLAUDE_PERMISSION_RE = CLAUDE_PERMISSION_HEADER_RE`.
  - Tests: `test_boundary_and_prompt_pattern_share_one_object` replaced by
    `..._share_one_literal` (same literal + framing; every selector-matched line
    on every captured frame is boundary-matched); header-union test (3 headers
    anchor; prose, typed copy, path, trailing text do not); live-sequence tests:
    navigation inside Bash / Write / Edit -> SELECTION_ONLY, Bash -> Write,
    Write -> Edit, Bash -> Edit -> WORK with no history signal and with equal
    history; each header anchors its own dialog. `CLAUDE_2348_SEQ_*` fixtures.
  - Controls: proceed-only boundary fails the 4 new boundary tests; an
    unrestricted `.+` file token fails the header-union test only.
  - Docs: both aidocs pages updated (boundary covers the measured Bash/Write/Edit
    headers; new guard name); claim check corrected "five geometries" -> four
    stored, and qualified "only the boundary sees it" by the history signal.
- **Files affected:** `.aitask-scripts/monitor/prompt_patterns.py`,
  `.aitask-scripts/monitor/review_loop.py`, `tests/review_loop_fixtures.py`,
  `tests/test_review_loop.py`, `aidocs/framework/monitor_idle_and_prompt_detection.md`,
  `aidocs/framework/shadow_agent.md`.
- **Concern resolutions:** the one item: fixed (boundary + tests + both aidocs
  pages, as above). Not covered, by design: permission dialogs not measured
  (WebFetch, MCP tools) and file names with a space stay UNKNOWN.
- **Verification:** `test_review_loop.py` + `test_shadow_approval.py` 261 passed;
  `test_prompt_detection.py` 35/35; drift .sh, concern smoke + scoping live 24;
  all 25 test modules importing prompt_patterns/review_loop 1532 passed
  (`-n 4`, `PYTHONUNBUFFERED=1`); standalone .sh 13/13.

### Change Request 2 (2026-12-17 12:40)
- **Requested by user:** two blocking concerns. (a) After an identical prefix, at
  equal geometry and history, Bash -> Write and Write -> Edit return
  SELECTION_ONLY: the boundary branch compares prefixes and ignores the
  different matched headers. (b) The whole-tail boundary search falls back to an
  older matching question when the live header is unsupported (spaced file name
  + an earlier `Do you want to create README.md?` line), classifying new output
  above the live prompt as SELECTION_ONLY.
- **Verified:** both CONFIRMED with derived frames. (a) Header-down live blocks
  behind one shared prefix: Bash -> Write and Write -> Edit `selection_only`.
  With realistic blocks (from the dialog's top rule down) it was already `work`,
  because each dialog's title/preview sits above its header, but the classifier
  itself ignored the header difference. (b) `selection_only` over added output.
- **Changes made:**
  - `review_loop.classify_followed_change`: after the prefix check, compare the
    two boundary rows (stripped); different -> WORK.
  - `review_loop._boundary_index` takes an optional stop pattern;
    `NATIVE_DIALOG_BOUNDARY_STOPS` gives the two Claude permission kinds
    `_RULE_ROW_RE` (`─`/`╌`/`━` x8+, whole line). Survey of all 42 captured
    permission frames (2.1.233 + 2.1.348, every geometry, incl. truncated short
    panes): a rule row always sits above the header (2 rows on 2.1.348, 6 on
    2.1.233) and never below it, so a rule met first means the live header did
    not match -> None -> UNKNOWN.
  - Tests: identical-prefix transitions (Bash->Write, Write->Edit, Bash->Edit,
    Edit->Bash) -> WORK with a same-construction navigation control ->
    SELECTION_ONLY; older matching question cannot claim the dialog -> UNKNOWN,
    with a supported-header control -> WORK; every captured permission frame
    still anchors on a header with no rule row below it (>= 40 frames).
  - Controls: removing the header-row comparison fails only the
    identical-prefix test; removing the stop fails only the older-match test.
  - Docs: `shadow_agent.md` documents both rules.
- **Files affected:** `.aitask-scripts/monitor/review_loop.py`,
  `tests/test_review_loop.py`, `aidocs/framework/shadow_agent.md`.
- **Concern resolutions:** (a) fixed (review_loop.py + test + shadow_agent.md);
  (b) fixed (review_loop.py + tests + shadow_agent.md).
- **Verification:** test_review_loop 220 passed; the 25 modules importing
  prompt_patterns/review_loop 1535 passed (`-n 4`, `PYTHONUNBUFFERED=1`);
  prompt detection 35/35; drift and standalone .sh pass.

## Final Implementation Notes
- **Actual work done:** Steps 1-6 as planned, plus two review rounds.
  - `claude_help_bar` gains a 2.1.348 arm: the two measured permission footers
    (`tab to amend · ctrl+x r to report unwanted prompt · esc to cancel` and the
    `ctrl+x r …` form), whole line, `[ \t]+` separators, last non-blank row
    (`(?:\n[ \t]*)*\Z`).
  - `review_loop.SAME_DIALOG_KINDS` / `_dialog_of`: `claude_proceed` and
    `claude_help_bar` are one dialog for the kind-change check.
  - Review round 1: the review-loop boundary `CLAUDE_PERMISSION_HEADER_RE` lists
    the measured Bash, Write and Edit headers, built from the same literal as the
    unchanged kind selector `CLAUDE_PROCEED_LINE_RE`.
  - Review round 2: the boundary rows are compared too, and the upward boundary
    search stops at the live dialog's rule row (`NATIVE_DIALOG_BOUNDARY_STOPS`).
  - Standalone check re-pointed to 1 resolver + 2 call sites.
  - Sitrep `HarvestTimeoutTests` de-flaked (checkpoint-driven naive runner, real
    timeout 10 s, pipes held open until the orphan exits).
  - Docs: both aidocs pages.
- **Deviations from plan:**
  - No derived cutoff-transition pair was needed: a live one was captured
    (amend text wrapping at 120x10).
  - The review found a regression the plan did not foresee. Detecting the
    2.1.348 dialogs, without a boundary for every header, turned lost-signal
    WORK into UNKNOWN for Write and Edit. A second live probe captured a
    Bash -> Write -> Edit turn; the plan's "Write stays UNKNOWN" design was
    replaced by header coverage.
  - The sitrep control had a second, pre-existing cause (`PYTHONUNBUFFERED` +
    closed pipes), found by the full suite and fixed here.
- **Issues encountered:**
  - Blind `Up`/`Down` presses dropped in the probe; each capture verifies its
    cursor.
  - The full suite failed the sitrep control deterministically under the
    runner's `PYTHONUNBUFFERED=1`; the committed HEAD test fails the same way.
  - The full suite's other failure, `test_textual_markup_colours` on
    `frozen_fleet_dialog.py:64` (`bright_blue`), comes from another session's
    uncommitted edit to that file; it is not in HEAD and this task does not
    touch it.
  - Side observation, not investigated: the 2.1.348 workspace-trust dialog
    renders its options un-numbered (`❯ No, exit` / `Yes, I trust this folder`)
    with footer `enter to confirm · esc to cancel`.
- **Key decisions:**
  - The boundary is wider than the kind selector, so detection kinds are
    unchanged; one shared literal plus a guard test replaces the one-object
    sharing.
  - The file name in the Write/Edit headers is one token (no space, `/`, `?`),
    so prose questions do not anchor; a spaced name stays UNKNOWN.
  - Unmeasured permission dialogs (WebFetch, MCP tools) stay UNKNOWN.
  - The rule-row stop is scoped to the two Claude permission kinds, grounded
    in a 42-frame survey.
- **Documentation review:**
  - `aidocs/framework/monitor_idle_and_prompt_detection.md`: level=findings:1
    prose=ok reader=not-run(untagged) claims=ok.
  - `aidocs/framework/shadow_agent.md`: level=findings:1 prose=ok
    reader=not-run(untagged) claims=ok.
  - The one finding on each (no `depth` field) is left as is: aidocs/ pages are
    outside the site's reader-level model.
  - The claim check corrected three statements: "five geometries" -> four
    stored; "only the boundary sees it" qualified by the history signal; "a live
    Bash -> Write step" -> one that scrolled nothing.
- **Upstream defects identified:** None
