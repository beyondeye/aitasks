---
priority: medium
effort: medium
depends: [t2524_2, t2524_3, t2524_4]
issue_type: manual_verification
status: Done
labels: [verification, manual]
active_gates: []
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.08c6f06389cd
verifies: [t2524_1, t2524_2, t2524_3, t2524_4]
premise_baseline: 77a2e57aad4cb36a179cc212451b7af8944e8eaf @ 2026-12-17 10:03
assigned_to: dario-e@beyond-eye.com
anchor: 2524
followup_kind: manual_verification
created_at: 2026-12-17 10:03
updated_at: 2026-12-23 11:40
completed_at: 2026-12-23 11:40
archival_id: arc_01c497495686d966
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [x] [t2524_1] `python3 -m pytest tests/test_plain_words_store.py`, which covers the cases listed under child 1 — PASS 2026-12-23 10:13 auto: test_plain_words_store.py green (with flow, display and minimonitor suites: 214 passed)
- [x] [t2524_1] `bash tests/test_archive_plain_words_prune.sh` — PASS 2026-12-23 10:13 auto: 66 passed, 0 failed
- [x] [t2524_1] `bash tests/test_setup_git.sh` — PASS 2026-12-23 10:13 auto: 783 passed, 0 failed
- [x] [t2524_1] shellcheck — PASS 2026-12-23 10:13 auto: aitask_plain_words.sh has no warnings; aitask_archive.sh and aitask_setup.sh have the same warning counts as before the feature (3 and 11)
- [x] [t2524_1] the allowlist audit — PASS 2026-12-23 10:13 auto: no MISSING touchpoint for aitask_plain_words.sh; a made-up helper reports 5 (control)
- [x] [t2524_2] `aitask_skill_verify.sh` and the regenerated goldens for all three agents — PASS 2026-12-23 10:13 auto: skill_verify OK for 15 templates across 3 agents; shadow render/goldens test 1528 passed
- [fail] [t2524_2] the live runs under Codex (`e`) and Claude (`E`) described in child 2 — FAIL 2026-12-23 11:39 follow-up t2626
- [x] [t2524_2] a no-plan record, then a draft appears on the followed screen, then `>t` reports it out of date and `aitask_plain_words.sh show <id>` returns `stale` with `plan_appeared`. This checks the shared reader verdict, not a TUI — PASS 2026-12-23 10:13 auto: live Claude shadow: stale / plan_appeared printed and returned by show
- [x] [t2524_2] a followed agent whose plan exists only on screen: `>tr` saves a description whose approach paragraph reflects that plan, with `PLAN_SOURCE:capture`. Then revise one step of that on-screen plan; the next `>t` reports `plan_changed`, and `show` agrees — PASS 2026-12-23 10:13 auto: live Claude and Codex shadows: saved from capture, revised step gives plan_changed, show agrees
- [x] [t2524_2] **readback agreement:** — edit the task file between `inputs` and `save` during a `>tr`: the shadow prints the saved text as out of date (`task_changed`), and `show` reports the same — PASS 2026-12-23 10:13 auto: CLI scenario: finish prints out of date (task_changed), show agrees
- [x] [t2524_2] **readback agreement:** — change the record between the shadow's `show` and its `observe` (another writer saves first): the shadow reports `OBSERVE_SKIPPED` and prints the other writer's state, not "a plan appeared". Fixture-driven: two sequential CLI calls, no live race needed — PASS 2026-12-23 10:13 auto: CLI scenario: OBSERVE_SKIPPED:record_changed, other writer's record shown, bytes unchanged
- [x] [t2524_2] **first-save failure:** on a task with no entry, hold the per-task lock (`flock .aitask-plainwords/.locks/<id>.lock sleep 60` in another pane) during `>t`. The shadow prints the explanation labelled "Not saved — lock busy", and a following `>t` without the lock saves it. Repeat with the store dir made read-only (`chmod a-w`): the label reads "write error" — PASS 2026-12-23 10:13 auto: live Claude shadow: Not saved - lock busy, then write error on a read-only store, then saved
- [x] [t2524_2] **refusal respected:** a `>tr` on a task archived between `inputs` and `save` prints the archived message and no generated text — PASS 2026-12-23 10:13 auto: CLI scenario of the shadow's own verbs: stop with the archived message, no text returned or stored
- [x] [t2524_2] **capture recovery end to end through ordinary `>t` requests:** a followed agent with a screen-only plan: 1. `>tr` saves it as a complete capture, then `show` returns `fresh`. 2. Revise one step on screen, then `>t` returns `stale` / `plan_changed`. 3. Restore the original plan text on screen, then `>t` reports `OBSERVE_CONFIRMED`, and `show` returns `fresh`. Repeat with step 2 producing a partial capture (shrink the scroll window so the heading check fails): `unknown` / `plan_unverifiable`, then step 3 recovers to `fresh` — PASS 2026-12-23 10:13 auto: live Claude: fresh, plan_changed, restored to fresh; OBSERVE_CONFIRMED and the partial-capture recovery checked on the CLI
- [x] [t2524_2] **revised capture refresh:** after step 2 above (`stale` / `plan_changed`), `>tr` with the revised plan on screen saves from it. `show` returns `fresh`, with no leftover observation — PASS 2026-12-23 10:13 auto: CLI scenario: SAVED, fresh, no observation left
- [x] [t2524_2] **direct capture refresh (no intervening `>t`):** 1. `>tr` saves a screen-only plan C1, and `show` returns `fresh`. 2. Revise one step on screen (C2). 3. Immediately `>tr`, with no `>t` in between. The shadow observes C2 first, then saves. The new description reflects C2, and `show` returns `fresh`, with no leftover observation and no `KEPT_NEWER` — PASS 2026-12-23 10:13 auto: live Claude shadow: revised step reflected, SAVED, fresh, no observation left
- [x] [t2524_2] **another writer wins during a direct refresh** (fixture-driven: sequential CLI calls standing in for the two writers, no live race needed): 1. a fresh C1 record exists; 2. the shadow's `>tr` reads `show` (record token T0 of the C1 record) and captures C2; 3. another writer then follows the same direct-refresh path: it runs `observe` C3 with T0, then saves a C3-based record. The fixture asserts `show` returns `fresh` with basis C3 before going on. Without that observe, the C3 save would itself get `KEPT_NEWER`; 4. the shadow's `observe` C2 `--expect-record` T0 gets `OBSERVE_SKIPPED:record_changed`. The shadow runs no further `observe`, `inputs` or `save`. It prints the C3 record. `show` returns the C3 record, byte-identical and `fresh`, with no C2 observation on it — PASS 2026-12-23 10:13 auto: CLI scenario: C3 record kept byte-identical and fresh, no C2 observation
- [x] [t2524_2] **revision drafted after plan approval:** with a saved plan and a description saved from it, the followed agent revises its plan (a differing draft on screen). `>t` prints the saved description under the source `show` reports, plus a separate "a revised plan is being drafted; refresh is deferred until it is saved" warning; `>tr` saves nothing (`show` byte-identical). After the revised plan is externalized, `>tr` saves from it and `show` returns `fresh` — PASS 2026-12-23 10:13 auto: live Claude: deferral warning on show and refresh, record byte-identical; save after externalizing checked on the CLI
- [x] [t2524_2] **scrolled-out plan:** after step 1 above, scroll the plan out of the capture window (enough later output), then `>tr`. The ladder finds nothing, and `inputs` reports `KNOWN_PLAN_UNAVAILABLE:capture`. The shadow keeps the saved description, prints it with the "not visible from here" line, and saves nothing. `show` still returns `fresh`, with the record byte-identical — PASS 2026-12-23 10:13 auto: live Claude shadow: kept with the not-visible line, record byte-identical, fresh; KNOWN_PLAN_UNAVAILABLE:capture on the CLI
- [x] [t2524_2] **missing draft through the shadow entry point:** 1. a draft-based record; 2. the draft file is deleted; 3. a `none` save through the CLI, standing in for sitrep, carries it; 4. `>t` prints the text as `unknown` / `plan_source_gone`; 5. `>tr` with no plan on screen keeps it, with `KNOWN_PLAN_UNAVAILABLE`; 6. `>tr` with a new draft on screen saves from that draft, and `show` returns `fresh`. No abandonment question is asked at any step — PASS 2026-12-23 10:13 auto: live Claude shadow: plan_source_gone, kept on refresh, saved from the new draft, no abandonment question
- [x] [t2524_3] the board and trails tests — PASS 2026-12-23 10:13 auto: board detail 144, trail view 235, trails app 174 passed
- [x] [t2524_3] `check_links.py --build` after the docs edits — PASS 2026-12-23 10:13 auto: link sweep passed
- [x] [t2524_3] a fixture record whose `show` verdict is `stale` / `plan_appeared` renders the "out of date" mark in the board section and the trails block — PASS 2026-12-23 10:13 auto: real board and trails show the out of date mark for plan_appeared; display tests green
- [x] [t2524_3] New tests listed in the task description (present/absent per state, order before `#md_view`, literal `[bold]`, trails block after the header, body not inlined) — PASS 2026-12-23 10:13 auto: tests/test_plain_words_display.py covers them, green
- [x] [t2524_4] `tests/test_minimonitor_key_hints_modes.py` — PASS 2026-12-23 10:13 auto: green (104 passed with the other minimonitor files)
- [x] [t2524_4] the row-budget tests — PASS 2026-12-23 10:13 auto: test_minimonitor_row_budget.py and top-chrome tests green
- [x] [t2524_4] `check_links.py --build` after the docs edits — PASS 2026-12-23 10:13 auto: link sweep passed (same run as the board/trails docs item)
- [x] [t2524_4] End to end — one `>t`, then board, trails and minimonitor show the text — PASS 2026-12-23 10:13 auto: real board, trails and minimonitor (w) in an isolated sample project all show the saved text; saved through the shadow's helper verbs
- [x] [t2524_4] End to end — editing the task body shows "out of date" on all three — PASS 2026-12-23 10:13 auto: all three real TUIs show out of date after a task body edit
- [x] [t2524_4] End to end — a draft appearing and being observed shows "out of date" on all three — PASS 2026-12-23 10:13 auto: all three real TUIs show out of date (a plan has appeared) after the draft is observed
- [x] [t2524_4] End to end — archiving removes the store entry — PASS 2026-12-23 10:13 auto: aitask_archive.sh in the sample project removed the entry; w then says no longer an active task
- [x] [t2524_4] New tests listed in the task description (modal with text and stale mark from a fixture store under an explicit root; literal bracket; no entry → notify; root from `_root_for_snap`) — PASS 2026-12-23 10:13 auto: tests/test_minimonitor_plain_words.py green; root now comes from _strict_root_for_snap, which declines an unknown project

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2524_2** id=2026-12-21T17:33:30Z.14223977023fb3cc4ab87226 from=t2524_2 from_verified=yes at=2026-12-21T17:33:30Z base=5b2d1d4268afe3a2c96e2d7fa47c42e89f5998c8 base_branch=main dirty=yes host=omg16
>
> | t2524_2 (commit 5b2d1d426): the fixture-driven t2524_2 items of this checklist are now automated in `tests/test_plain_words_flow.py` (51 cases: identity/reused child, capture refresh and races, prepare and finish failures, drafting, keeps, lost answers, progress marks). Live-only items still need agents: the Claude (`E`) run; a draft appearing on a real followed screen; a screen-only plan saved, revised and restored through a real capture; a scrolled-out plan; held-lock / read-only-store runs as seen through the shadow's printed answer; and `Progress:` after the followed agent advances on a cached draft-based entry. Already observed live (advisory, as of this commit): a Codex shadow (GPT-6.3-Astra) on an externalized-plan task saved on the first `>t` (SAVED:838), wrote nothing on the second `>t` (record byte-identical, no finish call), and saved again on `>tr` (SAVED:777, fresh). That run predates the review fixes in the same commit (PROGRESS_MARKS lines, stop-on-unread readback).

> **✉ note:t2524_4** id=2026-12-23T06:43:08Z.1b9b24e9f2edc0cc83702023 from=t2524_4 from_verified=yes at=2026-12-23T06:43:08Z base=5f6709d50a758aee8698409b30d72d582356fa7e base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2524_4 (commit 5f6709d50). The last checklist item says "root from `_root_for_snap`". The approved plan changed that: `w` uses `_strict_root_for_snap` and, when the session has no known project, declines with "Cannot tell which project this agent belongs to" instead of falling back to the minimonitor's own project.
> | 
> | Also: the hint reads `w:gist`; archiving a task makes `w` say "no longer an active task"; if nothing is saved and the task file cannot be looked up, `w` says "Cannot check t<id>: <reason>". New tests are in tests/test_minimonitor_plain_words.py.

> **👁 note:read** id=2026-12-23T07:34:27Z.53fc68f9d3d72c1c4a41f81c by=t2524_5 at=2026-12-23T07:34:27Z mode=explicit ids=2026-12-21T17:33:30Z.14223977023fb3cc4ab87226,2026-12-23T06:43:08Z.1b9b24e9f2edc0cc83702023

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:workflow_done** run=2026-12-23T09:40:58Z status=pass attempt=1 type=human
>
> Note: archival:arc_01c497495686d966
