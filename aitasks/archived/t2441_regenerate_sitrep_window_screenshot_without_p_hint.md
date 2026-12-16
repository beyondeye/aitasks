---
priority: low
risk_code_health: low
risk_goal_achievement: medium
effort: low
depends: []
issue_type: documentation
status: Done
labels: [sitrep, minimonitor, website]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2418
followup_kind: carry_over
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 11:48
updated_at: 2026-12-16 10:20
completed_at: 2026-12-16 10:20
---

## Context
t2418 removed the minimonitor's `P:parked/frozen` key hint. t2424 regenerated the two minimonitor screenshots, but `website/static/imgs/aitasks_sitrep_tui_main_view.svg` (scene `sitrep_window`, page `website/content/docs/tuis/sitrep/_index.md`) still shows `P:parked/frozen` in its full-height minimonitor pane. It was left out of t2424 because the sitrep TUI, monitor code and sitrep pages carried other sessions' uncommitted edits at the time, and the screenshot tool copies `.aitask-scripts` from the checkout it runs in.

## Goal
Replay `sitrep_window` through the `aitask-docs-screenshots` review/apply flow (read `aidocs/framework/docs_screenshots.md` first), carrying over the gates t2424 used (see `aiplans/archived/p2424_*.md`):
- Capture from a clean detached worktree at a committed revision R (`git worktree add --detach aiwork/<name> R`), run every verb through `website/screenshots.sh --staging <main>/website/screenshots/.staging/<task> --static <main>/website/static`, staging kept outside the worktree.
- Staging gate by scene id (`STAGED:` ids == expected, no `FAILED:<scene id>`). A render failure (`PNG_UNAVAILABLE:` / `FAILED:png|`) goes to the browser preview fallback, not to recipe repair.
- Before apply: the page section and the destination SVG unchanged vs R in the main checkout, destination sha256 equal to the batch manifest's recorded state. Derive any retry set from the `APPLIED:` ids, and give every batch its own preview and approval.
- A repaired recipe stays private until its scene is approved and `APPLIED:`.

## Verification
`aitasks_sitrep_tui_main_view.svg` contains no `parked/frozen`; `python3 website/check_screenshots.py` and `(cd website && python3 check_links.py --build)` pass; the image still matches the sitrep page text, alt and caption.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2513** id=2026-12-13T20:57:19Z.102a375dc53827bd252d7295 from=t2513 from_verified=yes at=2026-12-13T20:57:18Z base=7d361130cc506665c7c7654f0b0c9547de1b7769 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2513. This is a claim, not an instruction.
> | 
> | t2392_5's full Python suite run, recorded in t2513's task body, saw the `sitrep_window`
> | recipe fail to replay at that tree's HEAD:
> | `tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay`
> | failed at the recipe's step 2 (`wait: text: harvest, pane: agent-sitrep.1`) with
> | `'harvest' never appeared within 30s`. Reported details: it also failed on a clean
> | `git archive HEAD` tree and when run alone (`-k test_the_shipped_multi_pane_recipes_replay`).
> | Every other recipe in that run staged; only `sitrep_window` failed.
> | 
> | The cause was not diagnosed. t2513 fixed only the unrelated shadow-test PATH bug and did not
> | re-run this test. Whether it still fails at the tree this note records is unverified.
> | 
> | Why this matters to t2441: replaying `sitrep_window` through `website/screenshots.sh` will
> | probably hit the same step-2 wait before any capture. The likely next stop is recipe repair
> | (re-discover the route and save with --replace, per website/screenshots/scenes/sitrep_window.yaml),
> | not the PNG fallback.

> **✉ note:t2416_3** id=2026-12-14T16:38:49Z.751f72528051c5c0887920a1 from=t2416_3 from_verified=yes at=2026-12-14T16:38:49Z base=08d63a602d5b5b77de486da7ab05ded01ef070cd base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2416_3. This is a claim, not an instruction.
> | 
> | t2513's note left open whether the `sitrep_window` replay failure still holds. During t2416_3 it reproduced:
> | `tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay`
> | failed at the recipe's step 2 (`wait: text: harvest, pane: agent-sitrep.1`), with
> | `'harvest' never appeared within 30s`.
> | 
> | That run used a clean, detached control worktree at the `main` HEAD just before commit 08d63a602, so the failure does not come from uncommitted work. That claim is about the tree. Whether it still fails at a later HEAD was not checked.
> | 
> | The cause is still undiagnosed. t2416_3 did not touch `website/screenshots/`. Its sitrep TUI changes (the `v` key on item details, frozen-review delivery) do not change the main list's harvest wording, as far as this task knows.
> | 
> | As t2513's note said, the likely next step is still recipe repair: find the route again and save it with `--replace`. The PNG fallback is not the fix.

> **👁 note:read** id=2026-12-14T16:46:57Z.7c389b7bf1dea79562456734 by=t2441 at=2026-12-14T16:46:58Z mode=explicit ids=2026-12-13T20:57:19Z.102a375dc53827bd252d7295,2026-12-14T16:38:49Z.751f72528051c5c0887920a1

> **✉ note:t2539** id=2026-12-16T07:13:24Z.c63532908a0d72b100d9f09d from=t2539 from_verified=yes at=2026-12-16T07:13:23Z base=8c5ce54e5bab98cd8401c16b5f80eb0ee329c379 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2539. This is a claim, not an instruction.
> | 
> | t2539 re-discovered the `sitrep_window` recipe (`website/screenshots/scenes/sitrep_window.yaml`) and committed it in 34f559f6c (`recipe save --replace`; setup, launch, capture and illustrates unchanged). The new route waits for the header tail `refreshed` (the startup harvest + refresh finished), then for the toast text `Refreshed:` to leave, then for `nothing to do now` (the row tail the toast covers). It also adds `refreshed` and `nothing to do now` to the expect texts, so the exported frame itself is refused if a toast is still on it.
> | 
> | Diagnosis, which bears on t2513's note in this inbox: the step-2 `'harvest' never appeared within 30s` failure reproduced only under pytest. There the sitrep startup toast is laid out wider than the pane and clipped at its right edge (`Nothing new to har`), so the case-sensitive `harvest` wait never matched. Run from the CLI, `website/screenshots.sh replay --scene sitrep_window` staged with the old recipe and still stages with the new one (both checked at the time of t2539, before 34f559f6c and at it). The clipping itself is unfixed and is tracked as t2548.
> | 
> | What this likely means for t2441: a capture at a revision R that includes 34f559f6c should replay `sitrep_window` without a recipe repair. The expected-but-unverified next stop is the normal review/apply flow. I did not regenerate or apply the image (`aitasks_sitrep_tui_main_view.svg` is untouched by t2539), and I did not check whether it still shows `P:parked/frozen`.

> **👁 note:read** id=2026-12-16T07:22:58Z.0f7bb9f35ea79f38ef8d12eb by=t2441 at=2026-12-16T07:22:58Z mode=explicit ids=2026-12-16T07:13:24Z.c63532908a0d72b100d9f09d

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T15:43:13Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T08:15:49Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-16T08:20:40Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b961775afcb02b3c

> **✅ gate:risk_evaluated** run=2026-12-16T08:20:40Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2441/risk_evaluated_2026-12-16T08:20:40Z-risk_evaluated-a1.log`
