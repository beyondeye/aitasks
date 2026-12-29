---
priority: medium-low
priority_changed_at: 1798528591292-32a40560
priority_reasons: [edge_case, user_facing]
priority_explanation: "An armed loop can still silently never fire when a coding agent changes its screen, but most other holds now say why they wait."
priority_verified_at: 2026-12-29 09:16
effort: medium
depends: [t1159_7]
issue_type: enhancement
status: Ready
labels: [shadow, aitask_monitormini]
gates: [risk_evaluated]
folded_tasks: [1542]
anchor: 1159
followup_kind: risk_mitigation
created_at: 2026-08-14 16:22
updated_at: 2026-12-29 09:16
---

## Scope since the merge (2026-12-29)

One problem with two causes: **an armed loop that silently never fires.** Show the user
which of the two it is, in the loop's existing line:

1. **The shadow never reads as ready** (this task's original scope).
2. **The followed agent's dialog is no longer recognised**, so its work is never seen
   (merged from t1542). This has happened: t2564 had to adapt to a changed Claude dialog.

Most other holds got their own line in the meantime (see the hold table in
`website/content/docs/tuis/minimonitor/reference.md`). What stays silent is an endless
`⟳ waiting for shadow to settle`, and an endless `⟳ auto-recheck ARMED` while a dialog
goes unrecognised.

Sequenced after t1159_7, so the signal is built on the refactored loop. Update the
reference page's table in the same task.

## Origin

Risk-mitigation ("after") follow-up for t1509, created at Step 8d after
implementation landed.

Addresses t1509's goal-achievement risk: the Codex composer/working patterns
are pinned to **codex-cli 0.146.0** (0.147.0 was already advertised at capture
time), and a UI change makes readiness permanently `False`. The failure
direction is fail-safe — the loop holds and never injects — but it is
**silent**: a shadow that can never be read as ready is indistinguishable, from
the banner, from a shadow that is simply busy. The user sees an armed loop that
just never fires.

t1509's own live measurement found the same class of over-holding from a second
cause: an answered dialog's text can stay inside the 15-line capture tail and
keep matching `codex_yes_proceed`, holding the shadow "not ready" until output
scrolls it out (observed in 2 of 5 permission-dialog repetitions). So this is
not hypothetical — it already happens today, transiently.

## Scope

When the loop is armed and the shadow has not read as ready for N consecutive
committed evidence ticks, surface a banner hint that its composer pattern may
need re-pinning — turning a silent fail-safe hold into a legible signal.

Design notes:

- The loop already tracks a "waiting for shadow to settle" state
  (`ReviewLoopController.holding_for_shadow`, rendered in the minimonitor
  banner), so this is an escalation of an existing surface rather than a new
  one. Distinguish "holding briefly" from "has never settled".
- Prefer wall-clock over a tick count, for the same reason t1509's settle latch
  does: the committed-evidence cadence is `max(1.0, 0.5 * refresh_seconds)` and
  `refresh_seconds` is user-configurable from `--interval` and
  `project_config.yaml: monitor.refresh_seconds`, flooring at 1.0s.
- `review_loop.shadow_state()` (t1509) gives the richer verdict, so the hint can
  say *why* it never settled — permanently `dialog` (a pattern is matching
  scrollback), permanently `busy` (composer text), or permanently `unknown`
  (no detector / capture failing). That distinction is most of the diagnostic
  value; a bare "not settling" hint is much weaker.
- Do NOT auto-disarm on this. The whole point is that the hold is the SAFE
  behaviour; the defect is only that it is invisible.

## Verification

- Unit: drive the armed service with a shadow tail that never reads ready and
  assert the banner escalates after the threshold, per verdict kind.
- Negative control: a shadow that settles normally must NEVER show the hint.
- A shadow that holds briefly and then settles must not show it either.

## Coordination

- **t1509** — shipped `shadow_state()`, the settle latch, and the Codex
  detector this builds on. Its archived plan records the live measurement,
  including the tail-window over-holding case above.

## Merged from t1542: boundary anchor failure is observable


## Origin

Risk-mitigation ("after") follow-up for t1518, created at Step 8d after implementation landed.

## Risk addressed

`addresses:` code-health — silent rot of a native-dialog boundary literal, whose surface triples when the agent set widens.

Verbatim from t1518's plan `## Risk` → Code-health risk:

> Adds **version-sensitive TUI literals** to a safety-relevant classification
> path. Codex/OpenCode UI churn rots them, and the failure is *silent in
> production*: a boundary that stops anchoring returns `UNKNOWN`, so the loop
> simply never fires, while the tests keep passing against the old stored fixture.
> Widening from one agent to three triples that surface · severity: medium ·
> → mitigation: boundary_anchor_failure_is_observable

## Goal

Surface a native-dialog boundary that has stopped anchoring, so literal rot is an
observable signal instead of a loop that silently never fires.

Today `review_loop.classify_followed_change` returns `UNKNOWN` when
`_native_block_start` cannot locate the block for a kind that HAS a boundary
entry. That is indistinguishable — from every surface a user or an operator can
see — from "the agent did no work". The loop stays armed, the banner keeps
reading `⟳ auto-recheck ARMED`, and nothing ever fires.

The distinction worth making is between:

- a kind with **no** boundary entry, where `UNKNOWN` is correct and expected
  (the conservative default, deliberately preserved by t1518); and
- a kind **with** an entry whose pattern/strategy no longer matches the live
  frame — which means the shipped literal has rotted against a new CLI version
  and needs re-measuring.

Only the second is a defect. Suggested direction: count or flag the second case
and surface it (a banner qualifier, a counter, or a one-shot notify), keeping it
advisory — the loop must never refuse to run because a boundary failed to
anchor. Do not weaken the `UNKNOWN` default itself; the point is to make its
*cause* visible, not to change what it returns.

Reference: t1518's archived plan records the measurement recipe and the shipped
tables (`NATIVE_DIALOG_BOUNDARIES`, `NATIVE_DIALOG_STRATEGIES`,
`DELIBERATELY_UNANCHORED_KINDS`).

## Coordination

`depends: [t1159_7]`, added after creation. Step 8d spawns "after" mitigations
with no dependency by default, and that was wrong here.

- **t1159_7** (refactor review-loop post-review accretion) restructures
  `review_loop.py` and splits `_service_review_loop` into named stages. This
  task adds observability *into* that function, i.e. exactly the accretion
  t1159_7 exists to clean up.

The sequencing exists so this signal is designed against the post-refactor seam instead
of being rewritten by it.

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t1542** (`t1542_boundary_anchor_failure_is_observable.md`)

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1797** id=2026-09-14T13:52:59Z.ae0330895bff8cb73b97af1d from=t1797 from_verified=yes at=2026-09-14T13:52:59Z base=53542c9760ca22388aad8e7cd5dc97501e7ac436 base_branch=main dirty=no host=omg16
>
> | Advisory context from t1797 (a claim, not an instruction; verify before relying on it).
> | 
> | t1797 root-caused one concrete "never settles" shadow. It may be a fourth "why" for this task's banner, beside permanently `dialog` / `busy` / `unknown`:
> | 
> | - **Never hash-stable.** codex-cli 0.154.0 draws a composer "starfield": Braille dots (U+2800-U+28FF) that twinkle around and inside the idle composer, redrawn every 150 ms. Upstream (`codex-rs/tui/src/bottom_pane/chat_composer/sparkle.rs`, `rust-v0.154.0`) draws it only when whimsy and animations are on, the model matches `\bastra\b` (e.g. `gpt-6-astra`), the terminal is truecolor, and its colours are known. On such a shadow the raw tail never repeats, so `_loop_shadow_hash_streak` never reaches 1, while `shadow_state` flips between `ready` and `busy` from tick to tick. It is neither permanently busy nor permanently dialog, so a classifier keyed on one persistent verdict would miss it.
> | 
> | Status as of commit 56bf21260 (tree-relative):
> | - t1797 disables it at launch. Every Codex launch from `aitask_codeagent.sh` carries `-c tui.animations=false`, and the Codex seed adds `[tui] animations = false` when absent. Framework-spawned shadows should no longer show it.
> | - A Codex pane started by hand outside a trusted project, or in a project that sets `animations = true`, still can. t1805 (`codex_braille_detector_defense`) tracks a Codex-scoped detector-side defense.
> | 
> | Ready-made never-settles inputs for this task's verification:
> | - `tests/review_loop_fixtures.py`: `CODEX_0154_STARFIELD_RAW_1` / `_2` are two consecutive live ticks that differ even after `strip_ansi`. `CODEX_0154_NOANIM_AT_REST_RAW` is a settling control.
> | - `tests/test_minimonitor_concern_smoke.py`: `test_codex_starfield_shadow_never_fires` drives the real `_service_review_loop` against a Codex-named shadow that alternates the two starfield frames (the dedicated `codex_shadow` session and the echoing `_CODEX_COMPOSER_STUB`). `test_codex_shadow_fires_through_the_real_path` is its settling negative control.
> | 
> | If t1805 lands first, those starfield tests flip to their positive form, so re-check which inputs still never settle before building on them.
