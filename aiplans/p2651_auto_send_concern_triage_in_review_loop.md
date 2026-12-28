---
Task: t2651_auto_send_concern_triage_in_review_loop.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2651: the auto-recheck loop sends `>ct` after a costly review

## Context

Minimonitor's `L` loop asks the shadow for the next review round by itself. When
a round raises costly concerns, the user still has to type `>ct` in the shadow
to get cheaper alternatives before picking. This task makes the armed loop type
that `>ct`. It is on by default, a setting turns it off, and `L` stays a plain
arm/disarm key.

Outcome: with the loop armed, a new costly round leads to one `>ct` in the
shadow, the triaged block arrives, and the user picks from that. The recheck
cycle is unchanged. The followed agent's pane is never written.

## Decisions

- **What triggers a triage.** A new round identity `(round, reviewed_at)` in a
  strict, complete, fully readable block that carries one of the four review
  producers' labels and holds at least one costly concern. The label is required
  positively: a triage whose own label was clipped or damaged passes every other
  check, so "not labelled a triage" is not enough. What this gives up: a review
  whose label is missing gets no automatic triage.
- **The review must be current, checked twice.** A cheap tick-time filter needs
  the *combined* freshness (stored read recency joined with block age) to be
  `False`. Read recency alone is not enough, because during a recheck the shadow
  has re-read the agent while the old block is still on screen. The stored
  verdict also survives failed reads, so a reserved triage takes one fresh
  reading and goes on only with an explicit `False`. That reading can take
  seconds, so it comes before the final readiness capture, never between that
  capture and the write. What this gives up: agent output that arrives during
  the short capture, identity and pane-mode reads is not noticed, and one triage
  may go to a review that has just become stale.
- **A review already on screen when `L` is pressed counts as seen** (confirmed
  with the user). Its identity is captured during the `L` press itself, before
  the slower agent resolution, so a review that completes after that counts as
  new. If the screen cannot be read then, the fallback is conservative: only a
  review whose `reviewed_at` is later than the `L` press counts as new.
- **Confirming the picker settles that round.** The new-concerns toast invites
  `c`, which can open the picker before the triage goes out. Once the user
  confirms, a triage of that round is pointless, so the round is marked handled.
  `Esc` marks nothing. This also applies to a triage already being delivered:
  it is withdrawn at the last check before the write or the Enter.
- **The setting is read each time the loop is armed.** A change applies at the
  next `L`, with no minimonitor restart. Key: `tmux.shadow_loop_auto_triage`.
- **Setting off means today's loop.** No arm-time capture, no triage baseline,
  no triage work on a tick and no freshness reading at delivery. The only
  addition is the read of the local config file at `L`.
- **No new published status.** `LOOP_DELIVERING` and `LOOP_HOLDING` cover both
  kinds. Their wording changes from "recheck" to "request".
- **Successful sends stay unlogged**, as today. Hold and disarm records gain a
  `delivery` field (`recheck` or `triage`).
- **This task lands before t1159_7.** `_service_review_loop` keeps its signature.

## Implementation

### Pre-phase (risk mitigations)

1. [measure_ct_composer] Before any code change, start Claude Code, Codex and
   OpenCode in a private tmux socket from a neutral scratch directory. At widths
   60 and 44, type `>ct` with `send-keys -l` and no Enter, capture the raw pane,
   and check that `review_loop.shadow_state` reads BUSY and that
   `composer_payload` with `agent_submit.payload_matches` proves `>ct`. Record
   the captures as `<agent>_w<W>_triage` entries in
   `tests/shadow_recheck_fixtures.py`, scrubbed as its header describes, so the
   composer test uses real captures. Close only the sessions started here. If an
   agent cannot be proved, stop and bring the finding back before building on it.

1. **`concern_parser.py`**, next to `needs_addressing` / `has_impact_vector`:
   - `is_costly(concern)`: the only code home of the rule in
     `concern-triage.md` step 3. True when `effort` is anything but `low`
     (unspecified included), when `worsens is None`, or when a `simplicity`
     entry has a magnitude other than `low` (unspecified included).
     `worsens == ()` is a stated price. So is a `Worsens:` that names only
     other dimensions.
   - `is_triage_block(text)`: extracted from `parse_concerns`, which then calls
     it. No behaviour change there.
   - `REVIEW_LABELS` and `review_label(text)`: which of the four producer labels
     stands directly above the newest block, matched the way `_TRIAGE_LABEL` is.
     A test pins the set to the table in `concern-format.md`.
   - `costly_round(text)`: returns `round_identity(text)` when
     `has_concern_block(text)`, not `block_head_truncated(text)`, no
     `unrecovered_markers(text)`, `review_label(text)` is recognised, and any
     `is_costly`. Otherwise `None`. A block without a valid header therefore
     never triggers.

2. **`review_loop.py`** (stays pure):
   - Add `TRIAGE_PROMPT = ">ct"`, `ACTION_TRIAGE`, `DELIVERY_RECHECK` and
     `DELIVERY_TRIAGE`.
   - Controller state: `_handled_rounds` (a set, reset by
     `arm(..., handled_round=None)`, which seeds it), `last_triage_round`, `delivery_kind`, and the reserved round.
   - `tick(..., triage_round=None)`. In WAITING, after the modal check and after
     the recheck trigger did not apply: if `triage_round` is set and not handled,
     either hold (`holding_for_shadow`) when the shadow is not ready, or reserve
     with the same generation, token and `DELIVERING` mechanism and return
     `ACTION_TRIAGE`. One reservation path means the two kinds can never be in
     flight together.
   - `confirm_triage(token)`: returns to WAITING, streak 0, marks the round
     handled and sets `last_triage_round`. It does not touch `work_seen`,
     `rounds_fired`, `fired_at` or FIRED. `abort_fire` is reused as is, and
     `confirm_fire` refuses a triage token.
   - `mark_round_handled(identity)` and `round_handled(identity)`: used by the
     picker, by a positively labelled triage block seen on a tick (a manual
     `>ct`), and by the delivery checks.
   - Three new hold codes. `HOLD_TRIAGE_NOT_CURRENT` and `HOLD_TRIAGE_WITHDRAWN`
     mean nothing was written; they are recorded without a banner, like
     `HOLD_SHADOW_NOT_SETTLED`. `HOLD_PRE_ENTER_TRIAGE_WITHDRAWN` means the text
     was typed and the Enter withheld; it has a banner, and its message says the
     request text was left in the shadow composer.
   - `HOLDS_WITH_TEXT`: the `HOLD_PRE_ENTER_*` codes, whose text may still be in
     the composer.
   - Reword `LOOP_REASON_MESSAGES` from "recheck" to "request" wherever the text
     is about the delivery. Keep the phrase "left in the shadow composer", which
     a test pins. The hold banners are already neutral.

3. **`monitor_core.py`**: `shadow_loop_auto_triage_setting(tmux_cfg)`. Returns the
   value when it is a bool, else `True`. Total over a missing or `None` section.

4. **`minimonitor_app.py`**:
   - `action_toggle_review_loop`: when arming, read the setting through
     `load_project_tmux_config(self._project_root)` into `_loop_auto_triage`,
     before any other step uses it.
     - **Off:** `handled_round` and `_loop_triage_since` are `None`, and
       `capture_shadow_text` is not called. Arming runs as it does today.
     - **On:** right after the shadow pane is found, and before agent
       resolution, take one `capture_shadow_text`, with the generation snapshot
       moved above it so the existing lifecycle checks cover it. A complete
       block's identity goes to `ctrl.arm(handled_round=…)`. An unclosed block
       is not seen: it counts as new when it completes. When the capture failed,
       the block's head is clipped, or a complete block has no valid identity,
       set `_loop_triage_since` to the wall time of the key press.
   - Extract the block-age computation from `_refresh_shadow_stale_banner` into
     `_block_age_for(snap, text)` and reuse it in both places.
   - `_loop_triage_round(snap, shadow_pane, text)`: `None` when the setting is
     off, when the combined freshness is not `False`, when `costly_round` is
     `None`, or when `_loop_triage_since` is set and `reviewed_at` is not later.
   - `_service_review_loop`: with the setting on, a labelled triage block on
     screen marks its round handled. Then pass `triage_round` to `ctrl.tick`
     (always `None` with the setting off). On `ACTION_TRIAGE`, use the same outcome
     handling as `ACTION_FIRE` with `confirm_triage`. Hold and disarm details
     gain `delivery`.
   - `_fire_shadow_recheck(..., triage_round=None)`: set, it sends
     `TRIAGE_PROMPT`; `None` composes the recheck. Every guard (fresh-capture match, settle
     latch, run identity, frozen, pane mode, composer proof, guarded Enter)
     stays on the one shared path.
   - Fresh reading, triage only, as the **first** step of
     `_fire_shadow_recheck`, before its `capture_raw_tail`: call
     `compute_shadow_staleness` for this pane pair and combine the result with
     the block age. Re-check the token after the await. Anything but `False`
     returns `HOLD_TRIAGE_NOT_CURRENT`. The reading does not touch the stored
     recency or the banner. The existing sequence then runs unchanged: final
     raw-tail capture that must match the tick's tail, settle latch, run
     identity, frozen, pane mode, write. A user who starts typing during the
     slow reading therefore changes that final capture, and nothing is written.
     No new await is added after it.
   - `_triage_withdrawn(round)`, synchronous: a modal is open, or the reserved
     round is handled. Checked immediately before the literal write
     (`HOLD_TRIAGE_WITHDRAWN`) and in the existing `_submit_shadow_prompt`
     checkpoint, after the supersession test, before each Enter
     (`HOLD_PRE_ENTER_TRIAGE_WITHDRAWN`). The checkpoint vetoes only when the
     composer is proved to hold exactly the prompt, so "text left" is always
     true; in every other case the engine already refuses the Enter. Typed text
     is never erased and `agent_submit.py` does not change.
   - Retiring a triage hold: `_loop_hold` records which round a triage hold
     belongs to (`_loop_hold_round`, `None` for a recheck, updated even when the
     reason repeats). Each committed tick clears the hold once that round is
     handled, a different valid round is on screen, or the combined freshness is
     `True`. A hold in `HOLDS_WITH_TEXT` also waits until the composer reads
     READY or WORKING, so a leftover `>ct` stays reported. Recheck holds and
     unknown readings are left alone.
   - Banner in plain WAITING: `⟳ triage sent — waiting for shadow` while the
     current, non-triage block on screen is `last_triage_round`. Otherwise as
     today.
   - Toast for a new block: when the loop is armed and that round is due a
     triage, append that `>ct` is about to be sent so the user can wait. A
     triage block reads "Shadow triaged N concern(s)".
   - Stash the round identity when the picker opens. `_on_concerns_picked` marks
     it handled when `result is not None`.
   - The two "recheck sent, but …" notifications become "request sent, but …".

5. **Other surfaces**: `review_loop_log.format_event` prints `delivery`. The
   legend in `monitor_shared.py` and the `L` help in `minimonitor_keys.py` cover
   both requests. `TMUX_CONFIG_SCHEMA` gets the bool, and the seed config gets a
   commented entry in the existing format.

6. **Skill text.** The shadow still never starts a triage itself. A `>ct` typed
   by the armed loop is a request made for the user who armed it. Say so in
   `concern-triage.md` ("On request only"), the `>ct` bullet of `SKILL.md.j2`
   and "Triage blocks" in `concern-format.md`. Keep the phrases that
   `test_skill_render_aitask_shadow.sh` pins. `concern-format.md` also says the
   parser reads none of the four review labels and that a missing label costs
   only a highlight. Correct both: the loop now reads them, and a review without
   its label gets no automatic triage. The "Offer it after a costly round"
   line stays, since the shadow cannot tell whether a loop is armed. Regenerate
   the three SKILL goldens.

7. **Docs.** Update the contributor contract and the website pages listed below:
   the second request, when it is sent, how to turn it off, that the setting
   applies at the next arm, and "request" wording in the state and hold tables.
   "It runs only when you ask" in `aitask-shadow.md` gains the armed loop.

8. **Notes to related tasks** after the commit, with `./ait note`: t1159_7 (new
   action, kwarg and helpers in the code it refactors), t1159_6 and t1503 (a
   triage is not a round and does not raise `rounds_fired`), and t1159_5 (live
   checks to add for the triage).

## Files to change

- `.aitask-scripts/monitor/concern_parser.py`
- `.aitask-scripts/monitor/review_loop.py`
- `.aitask-scripts/monitor/review_loop_log.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/minimonitor_keys.py`
- `.aitask-scripts/monitor/monitor_core.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.aitask-scripts/settings/settings_app.py`
- `seed/project_config.yaml`
- `.claude/skills/aitask-shadow/concern-triage.md`
- `.claude/skills/aitask-shadow/concern-format.md`
- `.claude/skills/aitask-shadow/SKILL.md.j2`
- `tests/golden/skills/aitask-shadow/SKILL-default-claude.md`
- `tests/golden/skills/aitask-shadow/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-shadow/SKILL-remote-claude.md`
- `tests/test_concern_parser.py`
- `tests/test_review_loop.py`
- `tests/test_review_loop_log.py`
- `tests/test_minimonitor_concern_action.py`
- `tests/test_minimonitor_concern_smoke.py`
- `tests/test_shadow_loop_state.py`
- `tests/test_shadow_recheck_composer.py`
- `tests/shadow_recheck_fixtures.py`
- `tests/test_skill_render_aitask_shadow.sh`
- `aidocs/framework/shadow_agent.md`
- `website/content/docs/tuis/minimonitor/how-to.md`
- `website/content/docs/tuis/minimonitor/reference.md`
- `website/content/docs/tuis/minimonitor/_index.md`
- `website/content/docs/tuis/monitor/reference.md`
- `website/content/docs/skills/aitask-shadow.md`
- `website/content/docs/workflows/shadow-agent.md`

## Verification

**Tests to add**

- Parser: `is_costly` at each effort and simplicity magnitude, unspecified,
  `Worsens: nothing`, other dimensions only, no trailer. `costly_round` returns
  `None` for a triage block, a capture that starts exactly at the opening fence,
  a damaged label, an unclosed, clipped or malformed block, and a missing or
  damaged header. `REVIEW_LABELS` matches the producers.
- Controller: one triage per identity; none for a handled round, with a modal
  open, or when `triage_round` is `None`; an abort retries; a stale token is
  refused; work seen before or during a triage still leads to a recheck with no
  45 s wait; a recheck and a triage never overlap; `rounds_fired` unchanged.
- App: exactly `>ct` then Enter, to `%5` only, never `%1`. Nothing sent when
  read recency or block age is stale or unknown, after a confirmed pick, or with
  the setting off. `Esc` in the picker
  still allows it. Each existing guard (pane mode, frozen, run changed, user
  text in the composer, dialog) is exercised with the triage prompt. Toast,
  banner and `delivery` log field.
- Freshness at delivery: an earlier `False`, then a failed read, with a recent
  block: nothing is sent. A disarm during that read is refused by the token.
- Typing during the freshness reading: a `get_pane_option` hook changes the
  composer while the reading is awaited. No literal write and no Enter are
  recorded, and the hold is `HOLD_SHADOW_NOT_SETTLED`. The test also asserts the
  call order: reading, raw-tail capture, identity, pane mode, write. For a
  recheck the reading is not made at all.
- Setting off: `L` makes no `capture_shadow_text` call and leaves
  `_loop_triage_since` and the handled rounds empty. A costly review sends
  nothing, and a normal recheck is still delivered in that same armed loop. With
  the setting on, the same test sees exactly one capture.
- Arming: a block already on screen is not triaged. One that completes between
  arming and the first service tick is, also when agent resolution is slow. With
  an unreadable screen at arm, a review older than the key press is not triaged
  and a later one is.
- Picker during delivery: opened before the write, nothing is written; confirmed
  during the drain, no Enter goes out, `>ct` stays in the composer and the hold
  is shown. Opened and cancelled during the drain, the Enter goes out.
- Hold retirement: a triage held by pane mode, then a confirmed pick (and
  separately a manual triage): banner and `published_status` return to waiting.
  A recheck hold, an unknown reading, and a hold with text still in the composer
  stay.
- Negative controls: each test above for freshness, label, arm-time baseline,
  the setting-off gate, withdrawal and hold retirement must fail when its
  condition is removed. For the typing test the control moves the reading back
  after the raw-tail capture, and the write must then appear.
- Composer: the measured `>ct` captures prove for all three agents at widths 60
  and 44, and `>ct` plus user text (via `composer_render`) does not.
- Smoke: a triage delivery into a real tmux pane, beside the recheck one.

**Commands**

- `python3 -m pytest` on the changed test modules plus
  `tests/test_submit_labels_pinned.py`, `tests/test_agent_submit.py`,
  `tests/test_minimonitor_top_chrome_render.py` and the settings tests, then
  `bash tests/run_all_python_tests.sh` (read the `PYTHON SUITE:` line)
- `bash tests/test_skill_render_aitask_shadow.sh`,
  `bash tests/test_shadow_phase_advisory.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- `cd website && python3 check_links.py --build`

## Risk

### Code-health risk: medium

- The loop types into a live agent pane, and a second delivery kind touches the
  controller that keeps those writes single and safe · severity: medium · →
  mitigation: none (one shared reservation and delivery path, triage-only
  checks that can only refuse, guard tests per kind)
- Rewording shared hold and disarm messages can break text pinned in tests and
  docs · severity: low · → mitigation: none (the vocabulary tests cover it)

### Goal-achievement risk: low

- The composer proof has not been measured on a prompt as short as `>ct`. If one
  agent draws it differently, the loop would hold on every triage · severity:
  low (residual — addressed by inline pre-phase measure_ct_composer) · →
  mitigation: inline pre-phase measure_ct_composer
- A triage that starts while the user is already picking would be noise ·
  severity: low · → mitigation: none (modal pause, a confirmed pick settles the
  round, a delivery in progress is withdrawn)

### Planned mitigations
- timing: pre-phase | name: measure_ct_composer | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: the composer proof is unmeasured for a prompt as short as `>ct` | desc: Measure `>ct` typed but not submitted in the Claude, Codex and OpenCode composers at widths 60 and 44 and record the captures as fixtures

## Post-implementation

Step 9 of the task workflow: review, commit as `feature: … (t2651)`, then gates
and archival.
