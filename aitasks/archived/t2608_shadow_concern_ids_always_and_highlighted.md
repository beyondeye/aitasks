---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [shadow, concern_format, aitask_monitormini, aitask_monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2630]
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_6
created_at: 2026-12-22 17:03
updated_at: 2026-12-23 13:02
completed_at: 2026-12-23 13:02
archival_id: arc_9bbee65d78db4231
---

## Goal

Give every shadow concern a visible id, in the block and in the explanation, and
make that id the easiest thing to see in the concern picker.

Terminology: a **concern id** is a number plus an optional letter (`2`, `2a`).
It is not just a number: `>ct` labels alternatives with number + letter. A
**family** is an original and its alternatives (`2`, `2a`, `2b`).

## Problem

- Only `>ct` (`concern-triage.md`) assigns ids. The four reviews (`>pc`, `>pa`,
  `>d`, `>i`) never ask for one, in the prose list or in the block, so the user
  cannot match an explanation (with its `In plain words:` line) to a picker row.
- The id is only the first characters of the free-text region
  (`- [high | 2a rec covers 2,5] …`). `Concern` has no id field, and
  `_ConcernRow` draws the region dim, after the priority badge
  (`□  HIGH 2a rec …`). It is easy to select the wrong row.

## Requirements

### 1. Producers always number

- All four producers (`plan-challenge.md`, `plan-assumptions.md`,
  `plan-diagnose-errors.md`, `impl-challenge.md`) write the id at the start of
  the region (`<n> <label>`), the convention `>ct` already uses, and put the
  **same id** on the matching item of the human-readable list, the one that ends
  with `In plain words:`.
- `>ct` reuses the ids the block shows. Counting positions remains only as the
  fallback for a block without ids. Its prose already names ids; keep that.
- The region still has to fit on one row (about 30 characters, id included).
- Decide in planning, and write down: ids are per block (1..N in emitted order,
  assigned after rejection suppression), and what a recheck round does. An id is
  not a cross-round identity.
- Update `concern-format.md` ("Concern markers", "Triage blocks"), the
  `aitask-shadow` goldens, and the OpenCode code-span rule's examples if needed.

### 2. Picker shows the id next to the checkbox

- Derive the id from the region in `.aitask-scripts/monitor/concern_parser.py`.
  Append any new `Concern` field at the end: about 40 call sites construct it
  positionally.
- `_ConcernRow` (`monitor_shared.py`) draws it bold/highlighted right after the
  mark, before the badge, and removes it from the displayed region:
  `□ 2a HIGH rec covers 2,5`. Aim for the same total width: minimonitor's pane is
  about 40 columns, 28 for a row.
- `_prefix_seg` is measured and feeds the layout choice and both region budgets.
  The id must go through it. Check `_NARROW_PREFIX_COLS` and
  `_PrefixTemplateTests`. The id column is aligned within a block.
- Minimonitor and the full monitor share the row, so both get this. A block with
  no ids at all renders exactly as today.

### 3. Spacing between families

- Add a blank line after a family that has alternatives (`1`, `1a`), before the
  next concern, so alternatives read as belonging together.
- Visual only: no grouped selection, marking one variant does not touch its
  siblings (that stays deferred, see `shadow_agent.md` "Cost-benefit triage").
- A block without alternatives stays as compact as today.
- `_partitions()` splits rows into "Needs addressing" and "Informational", so a
  family can be split across sections. Group within a section only.
- The picker is short of rows at 40x20/40x24 (t1652, t1664). The blank line must
  not push the help line off or change the size tiers; drop it when it does not
  fit.

### 4. Robust to agent numbering errors

These should not happen, but the TUI must stay correct when they do:

- **The id is a label, never a key.** Rows keep being selected, forwarded,
  rejected and spun off by `original_index`. Pin this with a test on a block with
  duplicate ids.
- **Duplicate ids:** every affected row carries a visible warning mark.
- **Missing id** in a block where others have one: a placeholder keeps the column
  aligned.
- **The TUI never invents, corrects or renumbers an id**: it would then disagree
  with the shadow's explanation.
- **Near misses** (`#3`, `3.`, `3a:`, `(4)`, `4A`) read as the id. Anything
  unclear stays in the region as ordinary text. No text is ever lost.
- **Labels that merely start with a number** (`2 phase commit`, `404 handling`,
  `3-way merge`) are ambiguous in a block without ids. Decide per block rather
  than per row, and bound the id's length.
- Gaps and out-of-order ids are legal (triage and suppression cause them): no
  warning.
- **Id outside the bracket** (`- 5 [high | label] …`): today the row is silently
  joined onto the previous concern's body and `unrecovered_markers` reports
  nothing. Recover it or report it. Do not weaken the wrap-collision guard: a
  wrapped body line must not become a new item.
- `- [5 | high | label] …` parses today with region `high | label`. Check what
  that row should do.

### 5. Consumers of the region

- `body`, `region` as emitted, and the forwarded payload stay exactly what the
  shadow wrote (`concern_marker_line`).
- The already-spun-off check (`monitor_shared.py`, `concern_marker_line(concern)
  in already`) compares whole marker lines, so a changed id defeats it. Compare
  without the id, on both sides, including store entries written before this
  change.
- `build_spinoff_name` uses the region: the draft's name should not start with
  the id.
- `concern-format.md` and `shadow_agent.md` both state that the id prefix defeats
  that check. Update them with the fix. Producers keep matching rejections by
  meaning.

## Tests and docs

- `tests/test_concern_parser.py`, `test_concern_picker_modal.py`,
  `test_minimonitor_concern_action.py`, `test_monitor_concern_action.py`,
  `test_skill_render_aitask_shadow.sh`, plus the malformed-id cases above.
- Run `./.aitask-scripts/aitask_skill_verify.sh` and regenerate goldens in the
  same commit.
- `aidocs/framework/shadow_agent.md`; website: `skills/aitask-shadow.md`,
  `tuis/minimonitor/how-to.md` ("How to Pick Shadow Concerns"),
  `workflows/shadow-agent.md`. Run `check_links.py`.

## Coordination

- **t2468_1** (Ready) plans a measured A/B of the producers' emit text. This task
  edits that text, so whichever lands second must use the other's result as its
  baseline. t2468_2 and t2468_4 edit the same producer files.
- **t1652, t1664, t1667, t2425** edit the same picker for other goals.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-23T06:52:18Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-23T07:27:35Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T10:47:44Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T11:02:13Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7f07c18291c73b2c

> **✅ gate:risk_evaluated** run=2026-12-23T11:02:13Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2608/risk_evaluated_2026-12-23T11:02:13Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T11:02:40Z status=pass attempt=1 type=human
>
> Note: archival:arc_9bbee65d78db4231
