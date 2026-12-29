---
priority: medium-low
priority_changed_at: 1798528591678-65a35d82
priority_reasons: [correctness_risk]
priority_explanation: "One short list of live checks replaces 61 items. Automated tests in real tmux panes already cover many of the dialog cases."
priority_verified_at: 2026-12-29 09:16
effort: medium
depends: [t1159_4, t1159_7, t1518]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [t1159_1, t1159_2, t1159_3, t1159_4, 1518, 1520, 1540, 1499, 1606, 2651]
folded_tasks: [1529, 1541, 1556, 1564, 1618]
anchor: 1159
followup_kind: manual_verification
created_at: 2026-08-11 15:56
updated_at: 2026-12-29 09:16
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## What this list covers (rewritten 2026-12-29)

One current checklist for the whole shadow review loop. It replaces 61 overlapping
items spread over this task and five others, merged here: t1529, t1541, t1556, t1564
and t1618. It keeps what only a run with real agents can show. "Merged from" below says
where the other items went.

Run it after t1159_7 (the refactor), so that the final code is what gets checked.

- **Main setup:** Claude followed + Codex shadow, the pair in daily use. Items 1-14 can
  be done in one or two real `/aitask-pick` sessions.
- **Expected wording and behaviour:** `website/content/docs/tuis/minimonitor/reference.md`
  → "Auto-recheck loop", and the review-loop section of
  `aidocs/framework/shadow_agent.md`. Where an item here and those pages differ, the
  pages win.
- `ait minimonitor --loop-log` lists every hold and every automatic disarm. Successful
  sends are not in it.

## Verification Checklist

- [ ] [t1159_1] Open the picker with `c` on a finished review: it shows the round and its time, and the time matches the wall clock to the minute
- [ ] [t1159_1] A second round that raises the same concerns is announced again and names its round; a review with no concerns is not announced
- [ ] [t1159_2, t1606] Arm with `L` during a plan review: when the followed agent settles, exactly one recheck is typed AND submitted in the shadow, naming the expected round, and the line reads `⟳ recheck #N sent — waiting for shadow`
- [ ] [t1159_2] After that recheck, nothing more is sent until the followed agent has changed and settled again
- [ ] [t1159_2] While the shadow is still writing, the loop only waits (`⟳ waiting for shadow to settle`) and sends once the shadow is idle
- [ ] [t1606] With a Codex approval dialog open in the shadow when a request is due: the loop does not answer the dialog, stays armed, and sends by itself after the dialog is answered
- [ ] [t2651] Loop armed before the review starts, Codex shadow, a review with a costly concern: exactly one `>ct` is typed and submitted, the line reads `⟳ triage sent — waiting for shadow`, and the triaged block opens in the picker
- [ ] [t2651] The same with a Claude shadow
- [ ] [t2651] Confirm the picker for a costly review before `>ct` goes out: no `>ct` is sent for that review
- [ ] [t2651] The followed agent moves on before `>ct` goes out: nothing is sent for the outdated review
- [ ] [t2651] Set `tmux.shadow_loop_auto_triage: false` and press `L` twice: a costly review gets no `>ct`, rechecks still arrive
- [ ] [t1499] Let the shadow's feedback go stale: the red stale banner appears in the minimonitor, is easy to tell from the loop's line, and clears when the shadow reads again
- [ ] [t1159_3] Mark a concern with `t` in the picker: a draft with `followup_kind: review_finding` appears in `aitasks/new/`, the next review round does not raise that concern again, and `ait create` can turn the draft into a task
- [ ] [t1159_2, t2651] In all of the above, no text ever landed in the followed agent's pane
- [ ] [t1518] Codex as the followed agent: `L` arms; moving the cursor in its approval dialog sends nothing; after real work exactly one recheck is sent
- [ ] [t1518, t1520] OpenCode, once as the followed agent and once as the shadow: `L` arms, one recheck arrives, and nothing is sent while its permission dialog or its `ctrl+p` palette is open. Skip if you do not use OpenCode for this

## Merged from t1529, t1541, t1556, t1564 and t1618

The live checks still worth doing are in the list above. The rest was left out because:

- **Automated tests cover it.** Cursor moves in Claude, Codex and OpenCode dialogs, output
  above a dialog, very short panes, and arm-and-fire through the real path, all in real
  tmux panes (`tests/test_minimonitor_concern_smoke.py`). Re-arming during a delivery, a
  re-arm onto another shadow, swapping the shadow while armed, and which pane is reported
  gone (`tests/test_minimonitor_concern_action.py`). Compacting the key hints
  (`tests/test_minimonitor_top_chrome_render.py`).
- **Seen in daily use.** The loop log prints readable events, its files are private
  (0600 in a 0700 directory), and it recorded "the shadow pane is gone" (checked
  2026-12-28).
- **No longer true.** Ten-line key hints, the session bar on row 0, and the refusal
  naming an unsupported agent: Claude, Codex and OpenCode are all supported now.
- **Done elsewhere.** The documentation items: the reference page was compared with the
  code on 2026-12-28, and t1159_6 and t1159_7 keep it current.

The original checklists are in the merged tasks' files until this task is archived.

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t1529** (`t1529_manual_verification_shadow_readiness_detector_for_opencode_f.md`)
- **t1541** (`t1541_manual_verification_arm_review_loop_for_codex_opencode_follo.md`)
- **t1556** (`t1556_manual_verification_measure_claude_native_dialog_boundaries_.md`)
- **t1564** (`t1564_manual_verification_fix_failed_verification_t1498_item5_foll.md`)
- **t1618** (`t1618_manual_verification_stop_spurious_review_loop_auto_disarm_fo.md`)

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2651** id=2026-12-28T17:00:40Z.cd7d10d4e635089773a4b658 from=t2651 from_verified=yes at=2026-12-28T17:00:40Z base=4c9d14fd7234bdbb1f344fb00d6a05e507064bdf base_branch=main dirty=yes host=omg16
>
> | t2651 landed (commit 4c9d14fd7): with the auto-recheck loop armed, minimonitor now types `>ct` into the shadow by itself after a review with costly concerns. It is on by default, and `tmux.shadow_loop_auto_triage: false` turns it off from the next `L`. Its automated tests pass, including a delivery into a real tmux pane, but nobody has tried it with a live agent and shadow. The user chose to have these live checks run with this task instead of in a separate one. Suggested checklist items:
> | 
> | - [t2651] Claude shadow, loop armed before the review starts, a review with at least one costly concern (effort above low, a cost in simplicity above low, or no stated cost): exactly one `>ct` is typed and submitted in the shadow, the banner shows `⟳ triage sent — waiting for shadow`, and the triaged block arrives and opens in the picker.
> | - [t2651] The same with a Codex shadow, and a normal recheck is delivered there too. Codex 0.179.0 draws its input box between two rules, and every request was held until this commit.
> | - [t2651] Confirm the picker for a costly review before `>ct` goes out: no `>ct` is sent for that review. Leaving the picker with Esc does not stop it.
> | - [t2651] Set `tmux.shadow_loop_auto_triage: false`, press `L` twice to arm again: a costly review gets no `>ct`, and rechecks still arrive.
> | - [t2651] The followed agent moves on before `>ct` goes out: nothing is sent for the outdated review.
> | - [t2651] No text ever lands in the followed agent's pane during any of these.
> | 
> | `aidocs/framework/shadow_agent.md` (review-loop section) is the reference for the expected behaviour.
