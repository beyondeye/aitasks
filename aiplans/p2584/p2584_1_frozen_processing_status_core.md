---
Task: t2584_1_frozen_processing_status_core.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Sibling Tasks: aitasks/t2584/t2584_2_sitrep_tui_frozen_tab_and_agent_details.md, aitasks/t2584/t2584_3_frozen_drop_surfaces_processing_line.md, aitasks/t2584/t2584_4_frozen_agent_workflow_user_docs.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_*_*.md
Base branch: main
Output branch: main
---

# t2584_1 — Status core: `frozen_processing` + focus extraction

The spec is the parent plan, `aiplans/p2584_sitrep_guided_frozen_agent_workflow.md`
("Architecture": the status model, empty vs missing, attribution, current vs
candidate, the finished rule, the next-action order, discipline). This plan
lists the steps.

## Files to change

- `.aitask-scripts/lib/sitrep_focus.py`
- `.aitask-scripts/lib/frozen_processing.py` (new)
- `aidocs/framework/sitrep.md`
- `tests/test_sitrep_focus.py`
- `tests/test_frozen_processing.py` (new)

## Step 0 — Gate

`git status --short .aitask-scripts/lib/sitrep_focus.py tests/test_sitrep_focus.py`.
If t2544's uncommitted edits are still there, stop and wait for them to land,
then re-read the file. Never edit it with another session's changes in the
tree.

### Pre-phase (risk mitigations)

1. [characterize_focus_show] Add `ShowGoldenTests` to `tests/test_sitrep_focus.py`.
   Build real records (the existing fixture helpers) for each route and pin the
   exact `focus show` stdout:
   - capture present, empty and missing;
   - HARVEST `certified|linked`, `certified|unlinked`, `uncertified` and
     `receipt_unreadable`;
   - REVIEWED `done`, `no`, `stale|digest` and `stale|instance`;
   - NOTED counted and `unreadable`;
   - one `LINK:triage` plus one `LINK:review`.

   Run it against the unmodified file: it must pass.

## Steps

1. **`sitrep_focus.show_status`**. Add a frozen `ShowStatus` dataclass:
   - `record`, `task` (the `t<N>|-` form), `instance`, `digest`, `bytes`,
     `lines`, `kind`;
   - `harvest` (one of `not_needed`, `receipt_unreadable`, `certified_linked`,
     `certified_unlinked`, `uncertified`);
   - `badge_state`, `badge_reason`, `links` (a tuple of `(link, cid, state)`);
   - `covered`, `eof`;
   - `noted` (`None` when unreadable), `through`;
   - `reviewed` (`done` / `no` / `stale` / `unreadable`) plus `reviewed_fields`.

   Add `show_status(snap) -> ShowStatus` and make `cmd_show` render from it.
   The golden tests must still pass.
2. **`record_matches(rec, arg)`**. Extract the predicate from `resolve()`
   (`rec.id == arg or rec.window == arg or _task_matches(arg, rec.task_id)`)
   and have `resolve()` use it.
3. **`lib/frozen_processing.py`**:
   - dataclasses `Field(value, reason="")`, `NextAction(code, target, reason)`
     and `AgentStatus` (the parent-plan fields, plus `candidates`);
   - `list_records(root)`: `agent_sessions.load_safe()`, keeping records in a
     frozen or transitional state. Leave out `live`, and leave out
     `sitrep_harvest.is_sitrep_window(rec.window)`. Keep only records where
     `canonical_root(rec.root)[0] == root`, memoised per scan, with
     `HarvestFailure` meaning the record is not local;
   - `status(record_id, root, store_dir)`:
     1. read the record; if it is unsettled, return a `wait` status
        (`unknown(in_flight)` fields, plus the record fields);
     2. `before = _tokens(rec, store_dir)`: `fs.record_version(rec)` plus
        `fs.stat_version` of the capture, the receipt, `todo.md`,
        `.reviewing`, `.findings` and `.reviewed`. A missing file gets a
        stable `("absent",)` token;
     3. `snap = sitrep_focus.snapshot(...)`; `ss = show_status(snap)`; map
        `Refused` / `Stale` / `Failed` to unknown reasons;
     4. drop eligibility: an empty or missing capture is `eligible`;
        otherwise use `fs.read_versioned(receipt)` (version == the before
        token), then `agent_sessions.receipt_certifies(lines, snap.data)`;
     5. read `todo.md` once (`sitrep_todo` parse), then build the confirmed
        set (`LINK` cids, the marker items of a `done` marker, items
        `related:` to those) and the candidate set (origin `task=` / `agent=`
        matches outside the confirmed set);
     6. derive `review`, `triage`, `outstanding`, `candidates`, `tracked`,
        `finished` and `next` by the parent-plan rules;
     7. `after = _tokens(...)`; if `after != before` →
        `unknown(changed_during_read)`, uncached.
   - `FrozenProcessingTracker`: a `{record_id: (tokens, status)}` cache. Use
     the cached status only when the fresh `before` tokens equal its tokens;
     never cache an unknown. `scan(root)` runs over `list_records`, never
     raises, and returns a per-record unknown on errors;
   - `status_for(rec)` (the record's own root and store; `root_unresolved`);
   - `matches(status, query)` calls `sitrep_focus.record_matches`;
   - text: `UNKNOWN_TEXT`, `RECOVERY`, `ELIGIBILITY_TEXT`, `NEXT_LABELS`,
     `row_text(status) -> (line1, line2)` with key placeholders, and
     `drop_confirm_lines(status)` (at most 3 lines);
   - a test seam: `AITASK_FROZEN_PROCESSING_PAUSE_FIFO` (pause between the
     snapshot and the after-tokens), mirroring the focus pause seam.
4. **Docs**: in `aidocs/framework/sitrep.md`, add the section "Processing
   status of a frozen agent" and a pointer from "Focused review".

## Verification

- `python3 tests/test_sitrep_focus.py` (golden unchanged) and
  `python3 tests/test_frozen_processing.py`. Cases:
  - every field value and every unknown reason;
  - `wait`; re-freeze;
  - missing vs empty capture;
  - task items and watches handled; an open action outstanding; dismissed
    decided;
  - the next-action order;
  - a cache hit and invalidation;
  - the version guard (todo.md written for an unlinked agent mid-derivation;
    a `.reviewed` marker written mid-derivation);
  - the decision guard (a reused task/window candidate beside a confirmed
    item);
  - the drop rule (reordered receipt, no `store=` line, malformed links that
    still certify).
- `bash tests/test_no_lib_to_tui_import.sh`;
  `bash tests/test_sitrep_skill_contract.sh`.

## Risk

### Code-health risk: medium
- The `cmd_show` extraction could drift the `>a` CLI · severity: low (residual — addressed by inline pre-phase characterize_focus_show) · → mitigation: inline pre-phase characterize_focus_show
- t2544's uncommitted edits in `sitrep_focus.py` · severity: medium · → mitigation: none (Step 0 gate)

### Goal-achievement risk: medium
- Inferred attribution · severity: low (residual — the confirmed/candidate split; unknown when unattributable) · → mitigation: none (designed in)

### Planned mitigations
- timing: pre-phase | name: characterize_focus_show | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Code-health — cmd_show extraction output drift | desc: golden-pin every `focus show` route before extracting show_status

## Step 9

Commit `feature: Add frozen-agent processing status core (t2584_1)`, then
archive via the shared workflow's Step 9.
