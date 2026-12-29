---
priority: medium
priority_changed_at: 1798528590131-30fc26d9
priority_reasons: [cleanup, enables_planned]
priority_explanation: "The loop's main method is 285 lines and still growing. The refactor comes before the loop diagnostics and the manual checks."
priority_verified_at: 2026-12-29 09:16
effort: medium
depends: [t1159_2]
issue_type: refactor
status: Ready
labels: [shadow, aitask_monitormini]
anchor: 1159
followup_kind: review_finding
created_at: 2026-08-13 09:33
updated_at: 2026-12-29 09:16
---

Review the code quality of the t1159_2 auto-recheck loop implementation and refactor where warranted. Spawned at the user's request after t1159_2's archival: the implementation went through **seven adversarial review rounds** (2 at plan time, 5 post-implementation — see `aiplans/archived/p1159/p1159_2_auto_recheck_loop.md`, "Plan-review hardening" rounds 1-4 and Change Requests 1-6), each of which patched a real edge case *in place*. The result is significantly more robust than the approved design but also significantly different from it, and the accretion shows: many small interacting guards were bolted on where the defect surfaced rather than where the concept belongs.

## State on 2026-12-29

Still needed, and more so than when this was written: `_service_review_loop` is 285 lines
long, the baseline is still a positional 5-tuple, and t2651 (automatic `>ct`) and t2602
(publishing the loop's state) were added to the same method since. The test counts below
are older; t2651's note in the Inbox has newer ones. Count again before starting.

**Documentation, in this task:** after the refactor, check the review-loop section of
`aidocs/framework/shadow_agent.md`, including its claim about the digest in
`review_loop.py`'s module docstring, and the loop tables in
`website/content/docs/tuis/minimonitor/reference.md`. Also remove the paragraph
"Relationship to t1503" from `shadow_agent.md`: t1503 was closed as obsolete on
2026-12-29.

## What accreted (read the archived plan's CR1-CR6 for each mechanism's rationale)

- `.aitask-scripts/monitor/minimonitor_app.py` `_service_review_loop` now interleaves, in one long method: the armed check; a monotonic min-interval evidence serializer; discovery-based tri-state agent presence; baseline maintenance (a 5-tuple of content/kind/pane_id/history/geometry) with identity-replacement and preservation rules; mid-loop shadow-agent capability re-resolution; a raw-tail hash ring; a lifecycle-generation snapshot/abandon around the readiness await; the sticky `_loop_stale_false_pending` accumulator with consumption gating AND an ordered replay tick; the modal probe; the main controller tick; and three action-handling branches with banner maintenance. Each piece is individually contract-pinned but the composition is hard to follow.
- `.aitask-scripts/monitor/review_loop.py` `ReviewLoopController.tick` carries ordering-sensitive stages (presence → observations → currency-edge consume → DELIVERING/FIRED → modal → debounce/fire) whose ordering constraints live only in comments; `_prev_stale` seeding rules differ between `arm()` and `disarm()` for documented but subtle reasons.

## Refactor directions to evaluate (not prescriptions)

- Promote the app-side evidence plumbing (pending-False accumulator + ordered replay + consumption gating + lifecycle generation) into the pure module — e.g. an `EvidenceChannel`/`ObservationLog` object the service feeds raw observations into and the controller drains — so the ordering contract is a tested pure abstraction instead of service-body choreography. The deferred-observation replay contract (ordered own-step replay; consumption-gated clearing; generation across awaits) is the shape to encode.
- Split `_service_review_loop` into named stages (gather-evidence / decide / act) with the tick-input assembly in one dataclass, so overlapping-invocation reasoning attaches to one seam.
- Re-check every docstring and the `shadow_agent.md` safety-contract items against the final code — several were written mid-accretion.
- Consider whether the baseline 5-tuple should be a small NamedTuple with named fields (indexed access `base[2]`/`base[4]` is fragile).

## Hard constraints

- **Behavior is the spec and it is test-pinned**: **118 pure tests** (`tests/test_review_loop.py`), **177 tests** in `tests/test_minimonitor_concern_action.py` (of which ~40 are loop tests), **11 tests** in `tests/test_minimonitor_concern_smoke.py` (the live injection smoke plus a live followed-pane classification class), and the hints/bindings parity audit. Every reproduction from the review rounds is among them. The refactor must keep all of them green *unmodified* (fixture-shape edits only where an internal seam moves — never weaken an assertion; each guard exists because its violation was reproduced).

  **Counts re-derived 2026-08-17 (t1518), and they moved a lot** — the original
  figures were `53` pure and `~35` loop tests. Re-count before relying on them
  again rather than trusting this line; the point of the numbers is to notice a
  test that *disappeared* during the refactor, which a stale figure cannot do.
  What t1518 added, all of it new surface this refactor must preserve:
  - `NativeDialogBoundaryTests` and `ConservativeDefaultSurvivesTests` over real
    captured frames — both directions per agent per native dialog;
  - `ArmedAgentKindCoverageTests`, a **total** invariant over every prompt kind
    an armed agent can report, with three built-in negative controls. Its kind
    set is derived from the production seam (`scope_patterns(all_patterns(),
    agent)`), so it follows the scoping rule rather than restating it;
  - `FollowedPaneClassificationSmokeTests` in the smoke module — real tmux panes
    driven through `action_toggle_review_loop` and `_service_review_loop`. **This
    one pins the entry signature of `_service_review_loop` from a live test**, so
    a stage split that changes its parameters must update it.
  - Three tables the refactor should keep together and keep documented:
    `NATIVE_DIALOG_BOUNDARIES`, `NATIVE_DIALOG_STRATEGIES` (defined even when
    empty — the lookup in `_native_block_start` is unconditional) and
    `DELIBERATELY_UNANCHORED_KINDS`.

  Note also that `tests/test_minimonitor_concern_action.py` had `unittest.main()`
  stranded mid-file until t1518 moved it to the end; running that file directly
  used to report a green `Ran 55 tests` while skipping every loop test. If a
  count here ever looks implausibly low, check the entry point first.
- The safety contract in `aidocs/framework/shadow_agent.md` → "Review-loop automation" (10 items + two documented residuals) is the external spec; update it only if the refactor genuinely relocates a mechanism.
- Advisory-only contract: phase must never gate firing (the negative control must keep passing).

## Coordination

- **t1159_3** (spin-off triage arm) and **t1159_6** (concern status line) both edit `minimonitor_app.py`; whichever lands second rebases trivially if this refactor keeps `_service_review_loop`'s entry signature stable — otherwise coordinate.
- **t1524** (show why an armed loop never fires; t1542 merged in) waits for this task, so
  that its signal is built on the refactored loop.
- **t1159_5** (aggregate manual verification) should ideally run AFTER this refactor so the human-verified build is the final shape.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2651** id=2026-12-28T17:00:32Z.3c31c5830a6c6072b1951681 from=t2651 from_verified=yes at=2026-12-28T17:00:32Z base=4c9d14fd7234bdbb1f344fb00d6a05e507064bdf base_branch=main dirty=yes host=omg16
>
> | t2651 landed (commit 4c9d14fd7) in the code this task refactors: the armed loop now also types `>ct` into the shadow, once per costly review. Advisory context, as of that commit.
> | 
> | New surface:
> | 
> | - `review_loop.py`: `ACTION_TRIAGE`, `DELIVERY_RECHECK` / `DELIVERY_TRIAGE`, `tick(..., triage_round=None)`, `confirm_triage`, `mark_round_handled` / `round_handled`, three hold codes for a triage, and `HOLDS_WITH_TEXT`. Both request kinds use the one existing reservation and token, so they cannot be in flight together.
> | - `minimonitor_app.py`: `_loop_triage_round`, `_triage_still_current`, `_triage_withdrawn`, `_retire_triage_hold`, `_measure_recency`, `_block_age_for`, `_triage_pending_on_screen`. `_service_review_loop` keeps its entry signature. `_fire_shadow_recheck` gained `triage_round=None` and now sends either request, so its name is narrower than its job.
> | - `aidocs/framework/shadow_agent.md` describes the triage in the review-loop section and in the hold table.
> | 
> | Orderings that are easy to undo. Each has a test that fails without it:
> | 
> | - The fresh reading of the shadow's read mark (triage only) comes before the final raw-tail capture, never between that capture and the write. It can take seconds, and the user may start typing meanwhile.
> | - `_loop_triage_round` asks the cheap questions first and calls `costly_round`, which scans the whole block, last.
> | - With `tmux.shadow_loop_auto_triage` off, arming makes no extra capture and a delivery takes no freshness reading.
> | - The arm-time baseline is captured during the `L` press, before the slower agent resolution.
> | 
> | Possible simplification: the older check for new concerns still scans the block twice per tick. One shared strict scan result could serve that check and `costly_round`. The measured cost is under 1 ms per tick, so this is about clarity, not speed.
> | 
> | Counted at 4c9d14fd7 as `def test_` methods: 236 in `tests/test_review_loop.py`, 336 in `tests/test_minimonitor_concern_action.py`, 21 in `tests/test_minimonitor_concern_smoke.py`. The counts in this task's body are older.
