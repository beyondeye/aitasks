---
priority: low
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: documentation
status: Done
labels: [documentation, website, frozen_agents, sitrep]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
premise_baseline: 3f3727f75bd2f7342b94bb2815915ff0cf72b41c @ 2026-11-29 18:44
file_references: [website/content/docs/workflows/freeze-and-restore-agents.md:76-92, website/content/docs/workflows/sitrep.md:41]
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-11-24 12:35
updated_at: 2026-11-29 22:51
completed_at: 2026-11-29 22:51
---

Close three small gaps in the user docs for the frozen-agent sitrep badge (t2337), the
words shown after `frozen` on a frozen agent's row in `ait monitor` / `ait minimonitor`.

The badge words are already documented in
`website/content/docs/workflows/freeze-and-restore-agents.md` (step 6, "Drop the agent
when you are done with it", around lines 76-92), and
`website/content/docs/workflows/sitrep.md:41` points there. Gaps found in review:

1. **`triaged` has no gloss.** The list gives `triage (still to triage)`, `closed
   (dismissed or otherwise closed)`, `review (...)`, `? (...)`, but `triaged` is bare.
   Add a short meaning: every linked triage question has been triaged (done).
2. **No pointer to what to do.** For `triage` and `review`, link to where the user acts:
   the sitrep page's triage step (step 4, "Triage the wrap-ups") and its
   "Output the harvest could not read" section. Use `{{< relref >}}` with anchors.
3. **`drop ok, triage` reads as "don't drop yet".** State explicitly that the follow-up
   word never blocks a drop: the open triage / review item stays in the sitrep list
   after the agent is dropped, so dropping is still lossless.

Ground truth for each state is `aidocs/framework/sitrep.md` ("Frozen-agent badge
(t2337)", around line 683) and the module docstring of `.aitask-scripts/lib/frozen_sitrep.py`.
Keep the website prose at user level (the derivation rules stay in aidocs). Follow
`aidocs/framework/documentation_conventions.md` and `aitasks/metadata/doc_update_guide.md`
(current-state only, no version history).

Verification: `cd website && hugo build --gc --minify && python3 check_links.py --build`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2354** id=2026-11-25T07:54:27Z.71c989778315abd26368d2d3 from=t2354 from_verified=yes at=2026-11-25T07:54:27Z base=33ffb187c0449b3fc8fb4276c672111193b08bb4 base_branch=main dirty=yes host=omg16
>
> | t2354 (commit 33ffb187c) rewrote the passages this task edits, so its line ranges and quoted wording are stale:
> | 
> | - website/content/docs/workflows/freeze-and-restore-agents.md (~76-92): "After the word `frozen`, the row shows ..." now reads "In place of the word `frozen`, the row shows ... The cyan `F` beside the mark still says the agent is frozen:". "The row shows nothing extra until the state has been read" is now "Until the state has been read, the row shows `frozen`."
> | - website/content/docs/workflows/sitrep.md:41: the summary now says the row reads `frozen` until the state is read, then shows the state in place of `frozen`, and `sitrep ?` when it could not be read (never safe).
> | 
> | Why: the sitrep badge now REPLACES the word `frozen` on frozen list rows in both TUIs (monitor_shared.format_frozen_state). The 40-column minimonitor was cutting the task id off the name. The state list (unharvested / drop ok + triage|triaged|closed|review|? / sitrep ?) is unchanged, so this task's three gaps (a gloss for `triaged`, relref pointers for triage/review, "the follow-up word never blocks a drop") still apply. Edit against the new wording.

> **👁 note:read** id=2026-11-29T15:11:09Z.7bc547cf6e9fe46d0146ceb9 by=t2351 at=2026-11-29T15:11:09Z mode=explicit ids=2026-11-25T07:54:27Z.71c989778315abd26368d2d3

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-11-29T16:44:09Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-11-29T20:51:10Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-11-29T20:51:51Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:3f6eda23aed4d098

> **✅ gate:risk_evaluated** run=2026-11-29T20:51:51Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2351/risk_evaluated_2026-11-29T20:51:51Z-risk_evaluated-a1.log`
