---
priority: medium
effort: low
depends: [t2335_5]
issue_type: manual_verification
status: Done
labels: [sitrep, tui, trails]
active_gates: []
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.08c6f06389cd
verifies: [2335]
premise_baseline: c443f811efd914e808d99dce252774f7a6f398de @ 2026-11-19 05:12
assigned_to: dario-e@beyond-eye.com
anchor: 2175
created_at: 2026-11-19 05:12
updated_at: 2026-11-29 18:20
completed_at: 2026-11-29 18:20
---

## Goal

Check the work-directions flow end to end in a real terminal, in a scratch repo and a scratch tmux session (not the main aitasks one).

## Verification Checklist

- [x] With several open items and no directions, the Directions tab shows the empty state; the request key types `>d` into the sitrep agent — PASS 2026-11-29 17:47 auto: scratch sample project (6 items, no directions), ait sitrep in isolated tmux; Directions tab shows 'No directions yet -- press D… (>d)' + '6 items in no direction'; D delivered exactly '>d\r' to a Claude-shaped composer fake (toast: Sent to the sitrep agent: >d)
- [x] `>d` proposes directions, summaries, linked trails and ONE ranked order, asks once, and after "yes" the Directions tab shows the rows in that order — PASS 2026-11-29 18:07 auto (live Claude sitrep agent, scratch project): D on the empty state -> agent snapshotted 2 proposals, then ONE AskUserQuestion listing both directions with titles, summaries, linked trail (checkout-launch -> art:trail-checkout-launch; maintenance: none), next steps and one ranked order with reasons; nothing saved before the answer; after save + r the tab showed the rows current in the saved order
- [x] Reordering at the confirmation is honoured and persists across a TUI restart — PASS 2026-11-29 18:07 auto (live agent): answered the confirmation with 'swap the order' -> saved without re-asking, RANKED maintenance #1 / checkout-launch #2 (direction-rank in the agent's transcript); the order held after quitting and relaunching ait sitrep tui
- [x] Completing or archiving a member task, then pressing r, turns that direction STALE with a readable reason; the others stay current — PASS 2026-11-29 17:49 auto: 2 directions saved via the >d writer sequence, r -> both current; t7 (member c5 of catalog) set Done, then archived; r -> catalog 'STALE … item closed: c5', checkout stays current
- [x] Harvesting a new wrap-up raises the "N items in no direction" count; Enter on that line lists exactly those items — PASS 2026-11-29 17:50 auto: harvested a t15 pick wrap-up (banner --task 15) -> c7 triage + c8 t12_3 added; '1 item in no direction' became '3 items in no direction'; Enter on it -> All tab filtered 'in no direction (F clears)' listing exactly c6,c7,c8 = writer UNASSIGNED:3|c6,c7,c8
- [x] The request key on a stale direction types `>d <direction>`; after the agent rewrites it the row reads current and the rank of the other directions is unchanged — PASS 2026-11-29 18:15 auto: D on the STALE checkout-launch row typed '>d checkout-launch' (fake composer: exact bytes; live agent: one submitted '>d checkout-launch' in history). Live agent re-snapshotted with '=' members, asked once, saved one paired direction-set (rev 51->57, unknown); r -> current; maintenance kept rank 1 and rev 38, checkout-launch rank 2
- [x] z on a direction opens `ait trails` with the member tasks highlighted and the critical path marked; the banner names the overlay and the clear key removes it — PASS 2026-11-29 17:52 auto: z on 'checkout' (linked art:trail-checkout-launch) opened ait trails in a new window: banner '★ direction: Checkout launch · 3 highlighted · next t14 · h clears'; only t14/t12_1/t12_2 carry '★ direction' + heavy border; critical path t14 'next' -> t12_1 'blocked by 1' -> t12_2 'blocked by 2'; h removed banner, tab star and all markers
- [x] Markers are distinguishable without colour (try a monochrome or low-colour terminal) — PASS 2026-11-29 17:52 auto: judged from colourless tmux capture-pane text: trails overlay = '★ direction' line + heavy ┃ border vs dashed ╏/light │ (non-members), 'next'/'blocked by N' words; sitrep rows 'STALE'/'current'/'unknown' words, tab flag '!'; nothing relies on colour
- [x] For a direction whose tasks are in no trail, the agent offers `/aitask-trail` and creates nothing until told yes — PASS 2026-11-29 18:08 auto (live agent): after saving 'maintenance' (t11, t7: complete scan, no trail) the agent offered '/aitask-trail ... say yes and that skill will ask again before it writes anything'; ait artifact list still shows only art:trail-checkout-launch (nothing created; the yes path was not exercised)
- [x] Asking the agent "what is blocking <direction>" answers from the sources, flags a stale direction first, and logs the Q&A — PASS 2026-11-29 18:13 auto (live agent): after t15 Done + r (checkout-launch STALE 'item closed: c7') asked 'what is blocking checkout-launch?' -> answer opened with 'checkout-launch now shows stale' and its two reasons, then a per-task blocked-by table from the store, the trail critical-path and picker statuses (t14 the only unblocked task); logged via qa --items c1,c2,c3,c6,c7 (QA:2026-11-29T16:08:50Z)
- [x] `>p` names the next step of the top-ranked direction and still picks nothing — PASS 2026-11-29 18:16 auto (live agent): n typed '>p' (toast 'Sent to the sitrep agent: >p'); answer 'Pick t7 next. Run /aitask-pick 7 in another agent window.' = next step of #1 maintenance, with #2 checkout-launch's t14 as the alternative; git log/lock branch/task statuses unchanged, no window spawned
- [x] Left / right cycles all tabs including Directions; at 80 columns the strip and the two-line rows stay unwrapped — PASS 2026-11-29 17:54 auto: separate ait sitrep tui in an 80x30 tmux window; Right x6 cycled All→Triage→Tasks→Recovery→Watches→Directions→All (active tab read from the strip's reverse style), Left steps back; strip one 67-cell line; two-line direction rows elided with … (long title on line 1, long summary on line 2), never wrapped
- [x] A format-3 store from before the upgrade opens without error and is upgraded only by the first changing write — PASS 2026-11-29 17:56 auto: (a) copy of tests/fixtures/sitrep/store_v3 opened in ait sitrep tui without error; startup refresh changed c1/c6 (open->unknown) and that write upgraded it (format3 bytes -> recovered/, format-4 .bak, theme->direction). (b) minimal format-3 store with nothing to refresh: TUI open + startup harvest/refresh left todo.md/qa.md byte-identical (sha256) at format=3, Directions tab showed the block-less 'sitrep' STALE/never summarised; first changing write (dismiss c3 from the TUI) upgraded to format=4 with recovered/todo.md.format3.* + .bak

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2335_4** id=2026-11-27T12:17:56Z.61b825d810aae5b8ebb165ac from=t2335_4 from_verified=yes at=2026-11-27T12:17:56Z base=b625ddd285ba5aa1dde576919538b24330b58d0c base_branch=main dirty=yes host=omg16
>
> | Advisory (as of commit b625ddd28), for the checklist wording. Check against the code.
> | - "after the agent rewrites it the row reads current": a direction saved by `>d` reads `unknown` until a refresh (`r`) runs; `current` appears only after that.
> | - `>w` can now decline to write and offer `>d <direction>` when its text would contradict the saved summary; that is intended.
> | - The `>d` confirmation shows the full new situation text when it replaces one, and the full ranked order.
> | - Not exercised by a live agent in t2335_4 (the author walked the rendered text in a scratch repo): the whole `>d` flow, including a dropped direction that cancels a move, a rank-only save, and a next step refused because the picker lists the task as Blocked or Has children.

> **👁 note:read** id=2026-11-29T15:41:37Z.bcf63fd855588223d0259836 by=t2335_6 at=2026-11-29T15:41:37Z mode=explicit ids=2026-11-27T12:17:56Z.61b825d810aae5b8ebb165ac
