---
Task: t2524_5_manual_verification_cached_plain_words_task_description.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Worktree: (none — current branch)
Branch: main
Base branch: main
---

# Auto-verification of t2524_5 (autonomous)

Run on 2026-12-23 against c495e8bc8 plus other sessions' uncommitted
changes in the shared worktree. No real task, plan or description store was
touched: every write went to scratch projects.

## How each group was checked

- **Automated suites (1-6, 21, 22, 24-27, 32)** — run directly. The board, trail
  and trails suites were first cut off by a 560 s limit with no failure shown,
  then rerun split and all passed.
- **CLI scenarios (8-20)** — a script drove `aitask_plain_words.sh` (the verbs the
  shadow calls) in one scratch project per item; 15 scenarios, all passed.
- **Real TUIs (23, 28-31)** — a `website/screenshots.sh` session (sample project,
  private tmux socket): `ait board` task detail, `ait trails` entry detail and
  minimonitor `w`, compared when fresh, after a task edit, after an observed
  draft, and after `aitask_archive.sh`. The description was saved through the
  shadow's helper verbs, not by a live agent.
- **Live shadows (7, 8, 9, 12, 14, 16, 18, 19, 20)** — interactive Claude
  (sonnet5_6) and Codex (gpt6_3_astra) shadows bound to a followed pane showing
  a prepared plan screen, on a private tmux server. 13 and the partial-capture
  part of 14 were checked on the CLI only.

## Failed: item 7 (deferred by the run, then marked Fail by the user; follow-up t2626)

Store behaviour is right under both agents. In one Codex session every answer
after a save was reworded: the first `>t` still named the source, but all three
`>tr` answers read "Description refreshed and saved. Up to date as of ..." with
no plan-source line. A fresh Codex session printed all lines verbatim on both
`>t` and `>tr`, so it did not reproduce across sessions. `task-summarize.md`
step 7 says to print "the SAY lines, decoded, in order" but does not say
"verbatim" for them, as it does for the saved text.

## Execution Log

### Item 1
- Item text and note: [t2524_1] `python3 -m pytest tests/test_plain_words_store.py`, which covers the cases listed under child 1 — PASS 2026-12-23 10:13 auto: test_plain_words_store.py green (with flow, display and minimonitor suites: 214 passed)
- Verdict: pass

### Item 2
- Item text and note: [t2524_1] `bash tests/test_archive_plain_words_prune.sh` — PASS 2026-12-23 10:13 auto: 66 passed, 0 failed
- Verdict: pass

### Item 3
- Item text and note: [t2524_1] `bash tests/test_setup_git.sh` — PASS 2026-12-23 10:13 auto: 783 passed, 0 failed
- Verdict: pass

### Item 4
- Item text and note: [t2524_1] shellcheck — PASS 2026-12-23 10:13 auto: aitask_plain_words.sh has no warnings; aitask_archive.sh and aitask_setup.sh have the same warning counts as before the feature (3 and 11)
- Verdict: pass

### Item 5
- Item text and note: [t2524_1] the allowlist audit — PASS 2026-12-23 10:13 auto: no MISSING touchpoint for aitask_plain_words.sh; a made-up helper reports 5 (control)
- Verdict: pass

### Item 6
- Item text and note: [t2524_2] `aitask_skill_verify.sh` and the regenerated goldens for all three agents — PASS 2026-12-23 10:13 auto: skill_verify OK for 15 templates across 3 agents; shadow render/goldens test 1528 passed
- Verdict: pass

### Item 7
- Item text and note: [t2524_2] the live runs under Codex (`e`) and Claude (`E`) described in child 2 — DEFER 2026-12-23 10:13 auto: Claude (sonnet5_6) run fully matches. Codex (gpt6_3_astra) saves, reuses and refreshes correctly, but one of two sessions reworded the saved/state lines and left out the plan-source line on all 3 of its refreshes; a fresh session printed them verbatim. Needs a human call
- Verdict: fail (user decision after the automated defer)

### Item 8
- Item text and note: [t2524_2] a no-plan record, then a draft appears on the followed screen, then `>t` reports it out of date and `aitask_plain_words.sh show <id>` returns `stale` with `plan_appeared`. This checks the shared reader verdict, not a TUI — PASS 2026-12-23 10:13 auto: live Claude shadow: stale / plan_appeared printed and returned by show
- Verdict: pass

### Item 9
- Item text and note: [t2524_2] a followed agent whose plan exists only on screen: `>tr` saves a description whose approach paragraph reflects that plan, with `PLAN_SOURCE:capture`. Then revise one step of that on-screen plan; the next `>t` reports `plan_changed`, and `show` agrees — PASS 2026-12-23 10:13 auto: live Claude and Codex shadows: saved from capture, revised step gives plan_changed, show agrees
- Verdict: pass

### Item 10
- Item text and note: [t2524_2] **readback agreement:** — edit the task file between `inputs` and `save` during a `>tr`: the shadow prints the saved text as out of date (`task_changed`), and `show` reports the same — PASS 2026-12-23 10:13 auto: CLI scenario: finish prints out of date (task_changed), show agrees
- Verdict: pass

### Item 11
- Item text and note: [t2524_2] **readback agreement:** — change the record between the shadow's `show` and its `observe` (another writer saves first): the shadow reports `OBSERVE_SKIPPED` and prints the other writer's state, not "a plan appeared". Fixture-driven: two sequential CLI calls, no live race needed — PASS 2026-12-23 10:13 auto: CLI scenario: OBSERVE_SKIPPED:record_changed, other writer's record shown, bytes unchanged
- Verdict: pass

### Item 12
- Item text and note: [t2524_2] **first-save failure:** on a task with no entry, hold the per-task lock (`flock .aitask-plainwords/.locks/<id>.lock sleep 60` in another pane) during `>t`. The shadow prints the explanation labelled "Not saved — lock busy", and a following `>t` without the lock saves it. Repeat with the store dir made read-only (`chmod a-w`): the label reads "write error" — PASS 2026-12-23 10:13 auto: live Claude shadow: Not saved - lock busy, then write error on a read-only store, then saved
- Verdict: pass

### Item 13
- Item text and note: [t2524_2] **refusal respected:** a `>tr` on a task archived between `inputs` and `save` prints the archived message and no generated text — PASS 2026-12-23 10:13 auto: CLI scenario of the shadow's own verbs: stop with the archived message, no text returned or stored
- Verdict: pass

### Item 14
- Item text and note: [t2524_2] **capture recovery end to end through ordinary `>t` requests:** a followed agent with a screen-only plan: 1. `>tr` saves it as a complete capture, then `show` returns `fresh`. 2. Revise one step on screen, then `>t` returns `stale` / `plan_changed`. 3. Restore the original plan text on screen, then `>t` reports `OBSERVE_CONFIRMED`, and `show` returns `fresh`. Repeat with step 2 producing a partial capture (shrink the scroll window so the heading check fails): `unknown` / `plan_unverifiable`, then step 3 recovers to `fresh` — PASS 2026-12-23 10:13 auto: live Claude: fresh, plan_changed, restored to fresh; OBSERVE_CONFIRMED and the partial-capture recovery checked on the CLI
- Verdict: pass

### Item 15
- Item text and note: [t2524_2] **revised capture refresh:** after step 2 above (`stale` / `plan_changed`), `>tr` with the revised plan on screen saves from it. `show` returns `fresh`, with no leftover observation — PASS 2026-12-23 10:13 auto: CLI scenario: SAVED, fresh, no observation left
- Verdict: pass

### Item 16
- Item text and note: [t2524_2] **direct capture refresh (no intervening `>t`):** 1. `>tr` saves a screen-only plan C1, and `show` returns `fresh`. 2. Revise one step on screen (C2). 3. Immediately `>tr`, with no `>t` in between. The shadow observes C2 first, then saves. The new description reflects C2, and `show` returns `fresh`, with no leftover observation and no `KEPT_NEWER` — PASS 2026-12-23 10:13 auto: live Claude shadow: revised step reflected, SAVED, fresh, no observation left
- Verdict: pass

### Item 17
- Item text and note: [t2524_2] **another writer wins during a direct refresh** (fixture-driven: sequential CLI calls standing in for the two writers, no live race needed): 1. a fresh C1 record exists; 2. the shadow's `>tr` reads `show` (record token T0 of the C1 record) and captures C2; 3. another writer then follows the same direct-refresh path: it runs `observe` C3 with T0, then saves a C3-based record. The fixture asserts `show` returns `fresh` with basis C3 before going on. Without that observe, the C3 save would itself get `KEPT_NEWER`; 4. the shadow's `observe` C2 `--expect-record` T0 gets `OBSERVE_SKIPPED:record_changed`. The shadow runs no further `observe`, `inputs` or `save`. It prints the C3 record. `show` returns the C3 record, byte-identical and `fresh`, with no C2 observation on it — PASS 2026-12-23 10:13 auto: CLI scenario: C3 record kept byte-identical and fresh, no C2 observation
- Verdict: pass

### Item 18
- Item text and note: [t2524_2] **revision drafted after plan approval:** with a saved plan and a description saved from it, the followed agent revises its plan (a differing draft on screen). `>t` prints the saved description under the source `show` reports, plus a separate "a revised plan is being drafted; refresh is deferred until it is saved" warning; `>tr` saves nothing (`show` byte-identical). After the revised plan is externalized, `>tr` saves from it and `show` returns `fresh` — PASS 2026-12-23 10:13 auto: live Claude: deferral warning on show and refresh, record byte-identical; save after externalizing checked on the CLI
- Verdict: pass

### Item 19
- Item text and note: [t2524_2] **scrolled-out plan:** after step 1 above, scroll the plan out of the capture window (enough later output), then `>tr`. The ladder finds nothing, and `inputs` reports `KNOWN_PLAN_UNAVAILABLE:capture`. The shadow keeps the saved description, prints it with the "not visible from here" line, and saves nothing. `show` still returns `fresh`, with the record byte-identical — PASS 2026-12-23 10:13 auto: live Claude shadow: kept with the not-visible line, record byte-identical, fresh; KNOWN_PLAN_UNAVAILABLE:capture on the CLI
- Verdict: pass

### Item 20
- Item text and note: [t2524_2] **missing draft through the shadow entry point:** 1. a draft-based record; 2. the draft file is deleted; 3. a `none` save through the CLI, standing in for sitrep, carries it; 4. `>t` prints the text as `unknown` / `plan_source_gone`; 5. `>tr` with no plan on screen keeps it, with `KNOWN_PLAN_UNAVAILABLE`; 6. `>tr` with a new draft on screen saves from that draft, and `show` returns `fresh`. No abandonment question is asked at any step — PASS 2026-12-23 10:13 auto: live Claude shadow: plan_source_gone, kept on refresh, saved from the new draft, no abandonment question
- Verdict: pass

### Item 21
- Item text and note: [t2524_3] the board and trails tests — PASS 2026-12-23 10:13 auto: board detail 144, trail view 235, trails app 174 passed
- Verdict: pass

### Item 22
- Item text and note: [t2524_3] `check_links.py --build` after the docs edits — PASS 2026-12-23 10:13 auto: link sweep passed
- Verdict: pass

### Item 23
- Item text and note: [t2524_3] a fixture record whose `show` verdict is `stale` / `plan_appeared` renders the "out of date" mark in the board section and the trails block — PASS 2026-12-23 10:13 auto: real board and trails show the out of date mark for plan_appeared; display tests green
- Verdict: pass

### Item 24
- Item text and note: [t2524_3] New tests listed in the task description (present/absent per state, order before `#md_view`, literal `[bold]`, trails block after the header, body not inlined) — PASS 2026-12-23 10:13 auto: tests/test_plain_words_display.py covers them, green
- Verdict: pass

### Item 25
- Item text and note: [t2524_4] `tests/test_minimonitor_key_hints_modes.py` — PASS 2026-12-23 10:13 auto: green (104 passed with the other minimonitor files)
- Verdict: pass

### Item 26
- Item text and note: [t2524_4] the row-budget tests — PASS 2026-12-23 10:13 auto: test_minimonitor_row_budget.py and top-chrome tests green
- Verdict: pass

### Item 27
- Item text and note: [t2524_4] `check_links.py --build` after the docs edits — PASS 2026-12-23 10:13 auto: link sweep passed (same run as the board/trails docs item)
- Verdict: pass

### Item 28
- Item text and note: [t2524_4] End to end — one `>t`, then board, trails and minimonitor show the text — PASS 2026-12-23 10:13 auto: real board, trails and minimonitor (w) in an isolated sample project all show the saved text; saved through the shadow's helper verbs
- Verdict: pass

### Item 29
- Item text and note: [t2524_4] End to end — editing the task body shows "out of date" on all three — PASS 2026-12-23 10:13 auto: all three real TUIs show out of date after a task body edit
- Verdict: pass

### Item 30
- Item text and note: [t2524_4] End to end — a draft appearing and being observed shows "out of date" on all three — PASS 2026-12-23 10:13 auto: all three real TUIs show out of date (a plan has appeared) after the draft is observed
- Verdict: pass

### Item 31
- Item text and note: [t2524_4] End to end — archiving removes the store entry — PASS 2026-12-23 10:13 auto: aitask_archive.sh in the sample project removed the entry; w then says no longer an active task
- Verdict: pass

### Item 32
- Item text and note: [t2524_4] New tests listed in the task description (modal with text and stale mark from a fixture store under an explicit root; literal bracket; no entry → notify; root from `_root_for_snap`) — PASS 2026-12-23 10:13 auto: tests/test_minimonitor_plain_words.py green; root now comes from _strict_root_for_snap, which declines an unknown project
- Verdict: pass

## Cleanup

- Private tmux servers (sample-project session and live-shadow server) killed.
- Scratch projects and the temporary draft in `~/.claude/plans` removed.
- The Codex trust entry for the scratch folder removed from `~/.codex/config.toml`.
- Left in place: the Claude trust entry for the (deleted) scratch folder in
  `~/.claude.json`, which running sessions also write.

## Final Implementation Notes

- **Actual work done:** all 32 checklist items verified: 31 pass, 1 fail. No
  source code changed.
- **Issues encountered:** a board check first read the wrong card because a
  refresh moves focus back to the first one; select the card after refreshing.
- **Follow-up:** t2626 (low priority) - Codex sometimes condenses the shadow's
  status lines and drops the plan-source sentence.
