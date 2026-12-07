---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [sitrep, tui, tmux]
gates: [risk_evaluated]
anchor: 2175
followup_kind: risk_mitigation
created_at: 2026-11-16 09:38
updated_at: 2026-11-16 09:38
---

## Origin

Risk-mitigation ("after") follow-up for t2309, created at Step 8d after implementation landed.

## Risk addressed

goal-achievement — write-side one-round-trip mode residual left open by scope

- The write-side one-round-trip mode residual stays open by scope decision. Closing it needs the paste transport plus t1525's live drain sweep. · severity: low · → mitigation: guarded_prompt_write_for_shadow

## Goal

t2309 made the minimonitor shadow recheck's **Enter** a guarded, acked dispatch
(`monitor_core.guarded_send_key`, bound to the shadow `RunIdentity` that
`_fire_shadow_recheck` now reads before the write). The literal **prompt write** is
still a plain `monitor.send_keys(shadow_pane, prompt, literal=True)`, so a tmux mode
entered in the one round trip between the pre-write `query_pane_mode` read and that
write is still not closed (`aidocs/framework/shadow_agent.md` item 9, "Accepted
residual (the write only)").

- Move the write in `_fire_shadow_recheck` (`.aitask-scripts/monitor/minimonitor_app.py`)
  to `monitor_core.guarded_paste_text(monitor, identity, prompt, nonce)`. This is the
  sitrep path's phase-2 transport: the text goes via stdin into a named buffer, and one
  `if-shell` with the identity + not-in-mode condition does the paste, acked by a nonce.
  Map its answers onto the loop's codes the way t2309 mapped the Enter:
  `skipped:in_mode` → `HOLD_SHADOW_IN_MODE` (nothing written);
  `skipped:identity_changed` → a disarm; `unknown` → decide (the paste may have landed);
  `failed` → `DISARM_PROMPT_WRITE_FAILED`.
- **Re-run t1525's live drain sweep.** `review_loop.COMPOSER_DRAIN_SECONDS` was measured
  against `send-keys -l` followed by Enter, over every agent in `SHADOW_READY_DETECTORS`
  (claude, codex, opencode). `paste-buffer` delivers differently: codex in particular
  coalesces input bursts. Re-measure that the Enter after a paste is not consumed as text,
  and that `composer_payload` / `payload_matches` still prove a pasted prompt at shadow
  widths 60 and 44. Record the measurements.
- Update `tests/test_submit_labels_pinned.py`, `tests/test_minimonitor_concern_action.py`
  (the `_LoopFakeMon` literal-write model), the live smoke in
  `tests/test_minimonitor_concern_smoke.py`, and `shadow_agent.md` items 7 and 9.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2405** id=2026-12-07T12:52:28Z.e219333a58808c028d4c7947 from=t2405 from_verified=yes at=2026-12-07T12:52:28Z base=4aa311b8a490f4aa8bf8948e3710be9447f756c9 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2405 (committed e46aa1a6c). This is relevant if you re-measure the OpenCode composer proof (`composer_payload` / `payload_matches`) for a pasted shadow prompt.
> | 
> | - OpenCode composer rows are now cut at the box's right edge (`review_loop._clip_box_row`).
> |   - A row is cut only when every character before the edge is printable ASCII or one of OpenCode's measured glyphs (`_ESTABLISHED_ONE_CELL`). Any other character leaves the row uncut.
> |   - At wide panes (measured at 159 columns; the box ended at 115) OpenCode draws a right-hand column, the project path, on the box's own lines. A non-ASCII prompt on such a row therefore reads as unprovable or not matching, by design (fail closed).
> |   - At the shadow widths 60 and 44 there was no right-hand column in t2405's captures, so the cut should not matter there. That is worth re-checking with your own captures rather than assuming it.
> | - A non-blank character in the box's 2-cell right padding makes the payload unprovable and the state busy.
> | - The status row now accepts two fields (`Build · GPT-6.2 Sol OpenAI`, no Ctrl+T variant) as well as three.
> | - `agent_submit.display_width` now delegates to `review_loop.display_width`, an estimate measured against tmux 3.8. Mn, Me and Cf characters (not the soft hyphen), U+FFA0 and U+3164 now count 0. The wrap checks use it. Follow-up t2447 tracks making those checks fail closed on uncertain widths.
> | - `tests/sitrep_composer_replay.py` shows how to build captures that tmux itself lays out (private socket, absolute cursor move, self-check against a live capture). The resulting fixtures are `TMUX_REPLAY_FIXTURES` in `tests/sitrep_request_fixtures.py`.
> | 
> | These are tree-relative claims as of e46aa1a6c. They change no requirement of t2312.
