---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: feature
status: Done
labels: [shadow, aitask_monitormini, review_loop, ait_settings]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1159
implemented_with: claudecode/opus5_6
created_at: 2026-12-28 08:47
updated_at: 2026-12-28 19:00
completed_at: 2026-12-28 19:00
archival_id: arc_47dcbee201d3b5dc
---

Make the minimonitor auto-recheck loop (`L`) send `>ct` (cost-benefit triage) to the shadow by itself when a review raises costly concerns.

## Why

The usual flow is: the user types `>pc` or `>i3`, sees that some concerns ask for a lot of work, types `>ct` to get cheaper alternatives, and only then picks what to forward to the followed agent. The loop already automates the rechecks between rounds, but the `>ct` step is still typed by hand every time. t2527, which added `>ct`, explicitly deferred "any auto-recheck wiring" (`aidocs/framework/shadow_agent.md`, "Cost-benefit triage"); no other pending task covers it.

## Decided with the user

- **On by default.** While the loop is armed, a new review with costly concerns is followed by an automatic `>ct`.
- **The plain loop stays available through a setting** with a default (on), editable in `ait settings`. `L` remains a simple arm/disarm key; it does not cycle modes.
- **Any new review round counts** while the loop is armed: the ones the loop requested and the ones the user typed (`>pc`, `>i3`, `>r` ...). There is no need to track who asked.

## Required behaviour

- **Trigger rule = the skill's own rule.** Send only when at least one concern would be selected by a bare `>ct` on a fresh block (`concern-triage.md` step 3): `Effort` medium or higher, or `Worsens: simplicity` medium or higher, with a missing or unspecified effort or simplicity magnitude counting as costly; `Worsens: nothing` is a stated price. Otherwise the loop would send a `>ct` that has nothing to do. Put the predicate next to `needs_addressing` / `has_impact_vector` in `concern_parser.py`. `Concern.effort`, `Concern.worsens` and `ImpactEntry.magnitude` already keep "unspecified" apart from "low", and `worsens` keeps `None` (not priced) apart from `()` (priced as nothing).
- **At most once per review round**, keyed on the validated `(round, reviewed_at)` (`concern_parser.round_identity`). A triage block copies the reviewed block's `Round:` line character for character, so the block that comes back has the same key.
- **Never for a block that is already a triage** (label line `Review: concern triage`, `_TRIAGE_LABEL`), for example when the user typed `>ct` first.
- **Only while the review is current:** require `stale is False`. If the followed agent has moved on, the next recheck matters and a triage of the old block does not. Unknown never sends.
- **Only into an idle shadow, and only on a complete block:** same readiness, settle latch, pane-mode, run-identity and composer-proof guards as the recheck. A truncated or unreadable block sends nothing.
- **Paused while a modal (the concern picker) is open**, as for rechecks.
- **The followed pane is never written.** The user still picks and forwards by hand.

## Design notes from the exploration

- **A `>ct` must not go through the recheck's confirm.** `ReviewLoopController.confirm_fire` closes the work latch (`work_seen = False`), increments `rounds_fired`, stamps the 45 s cooldown and enters FIRED, which waits for the shadow to re-read the followed pane. A triage reads nothing new from that pane. Reusing `confirm_fire` could throw away agent work that still needs a recheck. The triage needs its own reservation outcome, while keeping "at most one delivery in flight" (token and generation).
- The delivery path (`_fire_shadow_recheck` -> `_submit_shadow_prompt` -> `agent_submit.submit_typed_text`) can be reused with another prompt string; today it composes the recheck prompt inline. Check that `composer_payload` / `payload_matches` prove a prompt as short as `>ct` for claude, codex and opencode shadows: they were measured with the longer recheck prompt.
- `stale is False` arrives when the shadow *starts* re-reading, before the new block exists. The trigger is "new complete block with a new round identity, and the shadow is ready and settled", not the staleness edge.
- `_maybe_offer_concerns` already parses the deep capture each tick and passes `tick_text` to `_service_review_loop`, so no extra capture should be needed.
- **Arming with a review already on screen:** decide at planning whether that block counts as new. The user may have finished picking from it.
- **Toasts:** the "Shadow raised N concern(s) - press 'c' to pick" toast fires on the original block and again on the triaged one. When a triage is about to be sent, the first toast should say so, so the user does not pick from the block that is being simplified.
- **Loop status:** the banner (`#mini-loop-status`), `published_status`, the `LOOP_*` values with the `LOOP_STATUS_GLYPHS` marks and legend in `monitor_shared.py`, and the hold / disarm messages all say "recheck". They need wording that is true for a triage too. The event log (`review_loop_log.py`) should tell the two kinds of delivery apart.
- **Setting:** a boolean in the `tmux:` block beside `shadow_same_window` / `shadow_pane_width` fits (`TMUX_CONFIG_SCHEMA` in `settings_app.py`, commented entry in `seed/project_config.yaml`). Decide whether a running minimonitor picks up a change at the next arm or only after a restart, and document it.

## Skill text

`concern-triage.md` ("On request only. Never run it unasked"), the `>ct` bullet in `SKILL.md.j2` ("never run it unasked") and `concern-format.md` must stay true. The shadow still never starts a triage itself; the loop's typed `>ct` is a request made for the user who armed it. Say that, and check whether the "Offer it after a costly round" line still reads well when the loop sends `>ct` right after it. Regenerate the goldens and run `./.aitask-scripts/aitask_skill_verify.sh`.

## Docs and help to update

- `aidocs/framework/shadow_agent.md`: "Review-loop automation" (safety contract) and the "Deferred ... any auto-recheck wiring" sentence in "Cost-benefit triage"
- `minimonitor_keys.py`: the `toggle_review_loop` help entry
- `website/content/docs/tuis/minimonitor/how-to.md`, `reference.md` and `_index.md`; `docs/skills/aitask-shadow.md` ("It runs only when you ask"); `docs/workflows/shadow-agent.md`; the Tmux settings list in `docs/tuis/monitor/reference.md`

## Tests

- Predicate: effort and simplicity at each magnitude, unspecified, `Worsens: nothing`, no trailer.
- Controller: once per round identity; none for a triage block; none when stale is True or unknown; none with a modal open; work seen before or during a triage still leads to a recheck; a recheck and a triage are never in flight together; the setting off gives today's behaviour unchanged.
- Delivery: `>ct` goes to the shadow pane only, with every existing guard applied.
- Existing suites: `tests/test_review_loop.py`, `tests/test_minimonitor_concern_action.py`, `tests/test_minimonitor_concern_smoke.py`, `tests/test_concern_parser.py`, `tests/test_shadow_loop_state.py`.

## Coordination

- **t1159_7** (refactor of `_service_review_loop` and the controller) edits the same code. Check at planning which lands first.
- **t1159_6** (always-on status line) and **t1503** (non-convergence signal) show loop state and count rounds: a triage is not a round.
- **t1650** (delta-scoped recheck, Postponed) and **t2485** (shadow capture off the tick) touch the same prompt and capture paths.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2584_4** id=2026-12-28T16:01:34Z.7c029319758dba292996137c from=t2584_4 from_verified=yes at=2026-12-28T16:01:34Z base=0d5480b9c733756d8c715249254424277977bef1 base_branch=main dirty=yes host=omg16
>
> | Two docs pages hold uncommitted edits of both our tasks (shared checkout, seen 2026-12-28): website/content/docs/tuis/monitor/reference.md and website/content/docs/tuis/minimonitor/reference.md.
> | 
> | t2584_4's lines there:
> | - monitor: the `k` row in "Pane interaction", the frozen-agent sentence under "Harvest (h)", and the `Enter` row of the F dialog's keys table;
> | - minimonitor: the `k` row of the first keys table.
> | Each links to "Drop confirmation" in tuis/frozenagent/reference.md, which is committed in 0d5480b9c, so the links resolve.
> | 
> | A `git commit -- <path>` of either page takes these lines along. They are finished and were reviewed, so that is fine for t2584_4. Please do not drop them. t2584_4 waits for t2651 to land and then commits whatever is left.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T14:05:51Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T15:20:45Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T16:46:42Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T17:00:49Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:51304c4185487775

> **✅ gate:risk_evaluated** run=2026-12-28T17:00:49Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2651/risk_evaluated_2026-12-28T17:00:49Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T17:01:24Z status=pass attempt=1 type=human
>
> Note: archival:arc_47dcbee201d3b5dc
