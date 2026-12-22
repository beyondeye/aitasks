---
Task: t2584_1_frozen_processing_status_core.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Sibling Tasks: aitasks/t2584/t2584_2_sitrep_tui_frozen_tab_and_agent_details.md, aitasks/t2584/t2584_3_frozen_drop_surfaces_processing_line.md, aitasks/t2584/t2584_4_frozen_agent_workflow_user_docs.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-22 15:02
---

### Pre-phase (risk mitigations)

1. [characterize_focus_show] Add `ShowGoldenTests` to `tests/test_sitrep_focus.py`,
   on real records, pinning the exact full `focus show` stdout per route:
   - capture present, empty and missing;
   - HARVEST `certified|linked`, `certified|unlinked`, `uncertified`,
     `receipt_unreadable`;
   - REVIEWED `done`, `no`, `stale|digest`, `stale|instance`;
   - NOTED counted and `unreadable`;
   - one `LINK:triage` plus one `LINK:review`.

   Run it against the unmodified `sitrep_focus.py`: it must pass before any
   edit there, and pass unchanged afterwards.

# t2584_1 — Status core: `frozen_processing` + focus extraction

## Context

Drop eligibility, review state and triage state of a frozen agent live in three
places, and an unharvested or unlinked agent is invisible in the sitrep TUI.
Nothing separates "eligible to drop" from "finished processing". This child
adds the one derivation in `lib/` that t2584_2 (Frozen tab) and t2584_3 (drop
dialogs) consume. The model is specified in the parent plan
(`aiplans/p2584_sitrep_guided_frozen_agent_workflow.md`, "Architecture" and
"The decision loop"); this plan lists the steps.

## Files to change

- `.aitask-scripts/lib/sitrep_focus.py`
- `.aitask-scripts/lib/frozen_processing.py` (new)
- `aidocs/framework/sitrep.md`
- `tests/test_sitrep_focus.py`
- `tests/test_frozen_processing.py` (new)
- `aiplans/p2584_sitrep_guided_frozen_agent_workflow.md`

## Verified against the current code (2026-12-22)

The approach holds. t2544 has landed (48a646522) and the files to change are
clean, so the old gate is met; re-check `git status --short` on them just
before the first edit. The check led to these refinements:

- **An unreadable registry must not look like "no frozen agents".**
  `load_safe()` turns a malformed registry into an empty list. `list_records`
  therefore uses `agent_sessions.load()` and raises; `scan` still never raises,
  returns `{}` and sets `tracker.problem = "registry_unreadable"` (`""` on
  success) for the caller to show.
- **Cache tokens**: `record_version` leaves out `root`, `window` and `task_id`,
  which attribution consumes. The tokens add them, plus the asking root and
  store.
- **More reasons reach the snapshot** than the parent's list names:
  `capture_unreadable`, `foreign_store`, `receipt_malformed`, `receipt_store`,
  `record_gone`, `sitrep_agent`. Each gets an `UNKNOWN_TEXT` entry, and an
  unmapped reason falls back to `error`.
- **`r` repairs most receipts, not all** (measured). For a capture with
  something to extract, the maintenance harvest skips a receipt whose ordered
  base is valid *and* that has the current `links=1` line (`receipt_state` →
  valid, linked). `cmd_plan` tests `needs_apply` first, so a capture with
  nothing to extract gets its receipt rewritten whatever the links say.
  - `refresh` works for `receipt_unreadable`, `foreign_store`, a receipt that is
    not the strict base, `links=2`, and link ids with no `links=` line.
  - It may do nothing for a valid base with `links=1` and a bad id
    (`triage=3`): the stopped-banner capture gives `already_harvested` and stays
    malformed. That receipt gets the reason `receipt_links_damaged`
    (`receipt_malformed` with `snap.linked` true) with **no** recommended
    recovery. Its text: "the receipt's item links are damaged; Refresh may skip
    this receipt, because it still certifies the capture. If the damage stays,
    `aitask_sitrep_harvest.sh record <id> --force` rewrites it". There is no
    further split by capture content.
- **An item in state `unknown` cannot be triaged.** `sitrep_tui_model.classify`
  gives `unknown_manual`, `_item_action_ok` refuses `request_triage`, and `>t`
  stops unless the item is `open`. Asking about it and dismissing it do work.
  See `inspect` in step 3.
- **`related:` alone does not prove ownership** (reproduced). `Harvest.wrapup`
  relates every new triage question to earlier runs with the same canonical
  banner, so one record's harvest can point at another record's question. The
  passage is no proof for these either: with identical prose it is found in both
  captures. See the confirmed rule in step 3.
- **A missing `todo.md` is not always "no items"**: in an established store it
  is damage (`sitrep_todo.load_todo_for_read`). See step 3.
- **Test seam**: a `seam(point, record_id)` callable, as in
  `FrozenSitrepTracker`, instead of a FIFO environment variable. The tests run
  in process, and no production environment switch is added.

Known boundary (a t2590 inbox note, advisory): t2525_2 plans deferred priority
questions about follow-up tasks. Their shape is not decided, so nothing marks
them yet, and one that is attributed here counts like any other question. The
doc section says so, and t2525_2 gets a note naming where to add the exemption.

## Steps

1. **`sitrep_focus.show_status(snap) -> ShowStatus`** (frozen dataclass):
   `record`, `task` (`t<N>` or `-`), `instance`, `digest`, `bytes`, `lines`,
   `kind`, `harvest` (`not_needed` / `receipt_unreadable` / `certified_linked` /
   `certified_unlinked` / `uncertified`), `badge_state`, `badge_reason`, `links`
   (`(link, cid, state)`), `covered`, `eof`, `noted` (`None` when unreadable),
   `through`, `reviewed`, `reviewed_fields`. `cmd_show` prints from it.
   Also extract the pointer check of `cmd_locate` (retained file, bounds,
   `locate_passage`) into one function that both `cmd_locate` and step 3 use.
   The existing `locate` tests cover its output.
2. **`sitrep_focus.record_matches(rec, arg)`**: the id / window / `_task_matches`
   union, extracted from `resolve()`, which then uses it.
3. **`lib/frozen_processing.py`** (stdlib + lib; the module docstring is the
   contract):
   - Types `Field(value, reason="")`, `NextAction(code, target, reason)` and
     `AgentStatus` with the parent plan's fields plus `candidates`.
   - `list_records(root)`: every non-`live` record whose
     `canonical_root(rec.root)` is `root`, memoised per distinct `rec.root`;
     sitrep windows are left out, and `HarvestFailure` means not local.
   - `status(record_id, root, store_dir, *, seam=None)`:
     1. read the record; an unsettled one returns `wait` with
        `unknown(in_flight)` fields;
     2. take the *before* tokens: the record and `stat_version` of the capture,
        receipt, `todo.md`, `.reviewing`, `.findings`, `.reviewed`. Absent is a
        stable token, and a stat error is `("err", errno)`;
     3. one `sitrep_focus.snapshot()`, then `show_status`. `Refused`, `Stale`
        and `Failed` map to unknown reasons;
     4. **drop**: empty or missing capture → `eligible`; otherwise
        `receipt_certifies(lines, snap.data)` on the receipt read with
        `read_versioned` at its *before* version, split with `splitlines()` as
        the gate does. Never `snap.valid`;
     5. read `todo.md` once with `load_todo_for_read`'s rule: absent in a
        never-initialized store = no items; absent in an established store →
        `unknown(store_damaged)`, whose text names
        `aitask_sitrep_todo.sh restore todo`; unparseable → `store_unreadable`.
        When `todo.md` is absent, the tokens also carry
        `sitrep_todo.store_state(store_dir)`, so a store that becomes
        established fails the after-check and misses the cache;
     6. attribute the items. **Confirmed**:
        - the receipt's `LINK` items;
        - the items of a `done` marker (one that is gone → `item_missing`);
        - an item whose `related:` names one of those (one hop) **and** that
          has independent evidence: it is not a harvest-written question
          (`kind=question`, `derived=script`; a receipt `LINK` is the only owner
          of those), and it has at least one `capture:` pointer, all of which
          are located in **this** capture by `focus locate`'s rule.

        **Candidates**: every other item found by `related:`, or by an origin
        with a matching `task=` or `agent=<usable window>`. A related item that
        fails the evidence test is therefore listed, never dropped. The
        retained files read as evidence are versioned and re-checked with the
        tokens and on a cache hit;
     7. derive `review`, `triage`, `outstanding`, `tracked`, `finished` and
        `next` by the parent plan's rules. Only `done` and `dismissed` are
        decided, so state `unknown` keeps `finished` at `no`. In `next`:
        - `triage c<N>` only for a link whose state is `open`, and
          `decide c<N>` only for a confirmed outstanding item that is `open`;
        - new code `inspect c<N>` for a link or confirmed outstanding item whose
          state is `unknown`, reason "its state is unknown, so it cannot be
          triaged or decided yet; open it to check its sources, ask the sitrep
          agent, or dismiss it with a reason";
        - order: open link → unknown link → open outstanding → unknown
          outstanding;
     8. take the *after* tokens; a difference → `unknown(changed_during_read)`.
   - `FrozenProcessingTracker(*, seam=None)`: `scan(root)`, `problem`, and a
     cache used only when the fresh tokens match. A status with any unknown is
     never cached, and one record's error never affects the others.
   - `status_for(rec)`: resolves the record's own root and store, or
     `root_unresolved`.
   - `matches(status, query)` through `record_matches`; `UNKNOWN_TEXT`,
     `RECOVERY`, `ELIGIBILITY_TEXT`, `NEXT_LABELS`; `row_text(status)` (two
     lines, with key placeholders) and `drop_confirm_lines(status)` (at most 3
     lines). No text says "safe to drop".
4. **Parent plan**: replace the "items whose `related:` names one of those"
   rule in "Attribution" and "Current vs candidate" with the confirmed rule
   above; add `store_damaged` and `receipt_links_damaged` to its reason list; and
   add `inspect c<N>` to its next-action order and decision-loop table (started
   with Enter → the item's existing details, which offer ask and dismiss for
   this state). t2584_2 and t2584_3 then build on the corrected rules. Commit it
   with `aitask_task_commit.sh`.
5. **Docs**: in `aidocs/framework/sitrep.md`, a section "Processing status of a
   frozen agent" after "Focused review of one frozen agent", and a pointer from
   that section.

## Verification

- `tests/test_sitrep_focus.py`: goldens unchanged. The file takes about 150 s in
  one process, so run its test classes in a few parallel processes.
- `tests/test_frozen_processing.py`, on real records, receipts and stores
  (fixtures from `test_sitrep_focus.FocusCase`):
  - every field value and every unknown reason; an unreadable registry sets
    `problem`;
  - `wait`; a re-freeze hides the old marker; missing vs empty capture;
  - tasks and watches handled, an open action outstanding, dismissed decided;
  - the next-action order;
  - cache hit equals a fresh derivation; each input, and a changed window or
    task, invalidates it;
  - version guard: `todo.md` or `.reviewed` written at the seam gives an
    uncached `changed_during_read`, and the next scan sees the new state;
  - decision guard: an open candidate beside a confirmed item is never the
    `decide` target and keeps `finished` unknown;
  - **two frozen records with matching banners**, once with different prose and
    once with identical prose, both harvested for real. With A reviewed and
    its own question dismissed, neither `triage` nor `decide` names B's
    question, which is listed as a candidate and keeps `finished` unknown; the
    same the other way round. A control shows B really is `related:` to A;
  - related-item evidence: an action written from A's triage with a passage of
    A's capture is confirmed; the same action with another capture's passage,
    an unreadable pointer or no pointer is a candidate;
  - missing `todo.md`: never-initialized store → no items, `finished` can be
    `yes`; established store that lost it → uncached `store_damaged`, never
    `yes`. A store established after a cached absence is not served from the
    cache;
  - unknown item state: a linked triage item and a linked review item in state
    `unknown` → `finished` is `no`, `next` is `inspect`, never `triage`; beside
    an open link, `triage` names the open one, and `inspect` follows once that
    is closed; the same for an outstanding item and `decide`;
  - receipt recovery: `links=1` with a bad id → `receipt_links_damaged`, no
    `refresh`; `links=2` and missing `links=` → `refresh`. Each is checked
    against a real `--backfill-links` run, and drop stays `eligible` throughout.
    The bad id is run on both a stopped-banner capture (still damaged, then
    repaired by `--force`) and ordinary text with nothing to extract (repaired
    by the plain run), with the same reason and text beforehand;
  - drop rule, compared with `agent_sessions.capture_harvested` each time:
    reordered receipt, no `store=` line, malformed links that still certify.
- `bash tests/test_no_lib_to_tui_import.sh`,
  `bash tests/test_sitrep_skill_contract.sh`, `tests/test_frozen_sitrep.py`.

## Risk

### Code-health risk: low
- The `cmd_show` extraction could drift the output the `>a` skill parses · severity: low (residual — addressed by inline pre-phase characterize_focus_show) · → mitigation: inline pre-phase characterize_focus_show

### Goal-achievement risk: medium
- Attribution of items to a freeze is inferred from origin and `related:` · severity: low (residual — a related item needs passage evidence, harvest questions need a receipt link, the rest stay candidates; unknown when unattributable) · → mitigation: none (designed in)
- Deferred priority questions (t2525_2) could keep an agent unfinished once they exist · severity: medium · → mitigation: none (their shape is undecided; documented, and t2525_2 is notified)

### Planned mitigations
- timing: pre-phase | name: characterize_focus_show | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Code-health — cmd_show extraction output drift | desc: golden-pin every `focus show` route before extracting show_status

## Step 9 (Post-Implementation)

Commit `feature: Add frozen-agent processing status core (t2584_1)`, then
archive through the shared workflow's Step 9.

## Post-Review Changes

### Change Request 1 (2026-12-22 17:00)
- **Requested by user:** four blocking concerns, each verified against the code first; all four were valid.
- **Changes made:**
  1. *Stale cache hit during a scan.* `scan` reads the registry once, so a cached status could outlive a lease taken while an earlier record was derived. A scan-local `agent_sessions.SessionsView` now re-checks the record (settled, same id / root / window / task / version) just before a cached status is returned; a mismatch goes through the guarded derivation. The strict first read and `registry_unreadable` are unchanged.
  2. *Unknown drop ignored.* A failed second receipt read gave `drop=unknown` with `finished=yes` and `drop_ready`. `drop` now feeds both `_finish` and `_next` (recovery `refresh`).
  3. *Marker claimed another record's question.* `focus complete --items` accepts any existing id, so a harvest-written question or action (`derived=script`, whatever its kind now) is confirmed only by a receipt link. In a marker alone it is a candidate, and it no longer vouches for related items.
  4. *Triage offered for a renamed or retyped link.* `triage` needs the titles and types the TUI's Triage key accepts (`sitrep_cli.is_triage`, `REVIEW_TITLE_PREFIX`, `TRIAGE_TITLE_PREFIX`). Any other open link gets `inspect` with its own reason, after the links that can be triaged.
- **Files affected:** `lib/frozen_processing.py`, `tests/test_frozen_processing.py`, `aidocs/framework/sitrep.md`, the parent plan (same rules).
- **Concern resolutions:** all fixed; the documented rules in `aidocs/framework/sitrep.md` were corrected with them.

### Change Request 2 (2026-12-22)
- **Requested by user:** three blocking concerns; all verified and valid.
- **Changes made:**
  1. *Items lost from discovery.* Change request 1 narrowed one set that served two purposes, so an action related only to another record's question in the marker vanished and `finished` was `yes`. `_attribute` now separates `known` (linked or marked: what a `related:` may name for the item to be found) from `owned` (what can confirm it).
  2. *Triage offered for an agent-written review title.* Both title prefixes now require `sitrep_cli.is_triage`, as the real `triage` verb does.
  3. *"Needs triage c1" beside "Next: Inspect c1".* The pending wording uses the same split as the next action. The same mismatch for an outstanding item in state `unknown` ("decision" beside "Inspect") was fixed with it.
- **Files affected:** `lib/frozen_processing.py`, `tests/test_frozen_processing.py`, `aidocs/framework/sitrep.md`, the parent plan.
- **Concern resolutions:** all fixed; the rules in `aidocs/framework/sitrep.md` were updated with them.

### Change Request 3 (2026-12-22)
- **Requested by user:** two blocking concerns; both verified and valid.
- **Changes made:**
  1. *Provenance lost on retyping.* `_harvest_written` still required kind question or action, so another record's question retyped to watch or task could confirm a related action. It now checks `derived == "script"` alone. Task and watch items are still only tracked. The regression covers all four kinds.
  2. *Inspect text claimed an edit.* The reason for an open link that cannot be triaged now states only that it is not a harvest wrap-up question or review case.
- **Files affected:** `lib/frozen_processing.py`, `tests/test_frozen_processing.py`, `aidocs/framework/sitrep.md`, the parent plan.
- **Concern resolutions:** both fixed; the ownership rule in `aidocs/framework/sitrep.md` was updated.

## Final Implementation Notes
- **Actual work done:** `lib/frozen_processing.py` (new) derives capture, harvest, review, triage, decisions, drop, finished and the next action for one frozen agent, with the wording tables and the two renderers. `sitrep_focus.py` gained `ShowStatus` / `show_status`, `record_matches`, `task_matches` (was `_task_matches`) and `locate_pointer`; `focus show` and `focus locate` print from them unchanged. `aidocs/framework/sitrep.md` has a new section, "Processing status of a frozen agent". Tests: 7 golden tests for `focus show` and 49 in `tests/test_frozen_processing.py`.
- **Deviations from plan:** three review rounds tightened the approved rules (see "Post-Review Changes"): a harvest-written item (`derived=script`, whatever its kind now) is owned only through a receipt link; discovery of related items is wider than confirmation; `triage` requires what the real verb accepts; an unknown drop makes `finished` unknown; a cached status is re-checked against the registry during a scan. `row_text` takes an optional `keys` map (next-action code -> key) instead of key placeholders in the text.
- **Issues encountered:** none left open. Another session was editing `frozen_sitrep.py` (a docstring) at commit time; the tests were run on a clean export of the committed tree as well as on the live tree.
- **Key decisions:** an unknown is never cached and never reads as "nothing"; `triage` and the "Needs" text share one split, so they cannot disagree; the triage title prefix is a local constant compared with the TUI's by a test, because `lib/` must not import the TUI.
- **Documentation review:** `aidocs/framework/sitrep.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. Finding: the page sets no `depth`; left as it is, because no page under `aidocs/framework` sets one.
- **Upstream defects identified:** None
- **Notes for sibling tasks:**
  - Use `FrozenProcessingTracker.scan(root)` with an absolute repository root, one tracker per thread, off the UI thread (32 agents: about 0.5-1.3 s cold, under 0.1 s warm on this machine). Show `tracker.problem` when it is set: an empty result then does not mean "no frozen agents".
  - Drop dialogs use `status_for(rec)` (the record's own repository and store) and `drop_confirm_lines(status)`. Never word a drop as "safe".
  - Compare `status.record.instance` with the current record before acting on a status.
  - `row_text(status, keys)` and `drop_confirm_lines` return plain data: a window name can hold markup or braces, so escape it for Textual.
  - `next.target` is set for `triage`, `decide` and `inspect`. `inspect` opens the item's details; never send `>t` for it.
  - `instance_changed` and `timeout` have wording in `UNKNOWN_TEXT` for callers but are not produced here.
