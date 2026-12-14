---
Task: t2416_3_sitrep_tui_request_frozen_agent_review.md
Parent Task: aitasks/t2416_sitrep_focused_frozen_agent_review.md
Sibling Tasks: aitasks/t2416/t2416_*_*.md
Archived Sibling Plans: aiplans/archived/p2416/p2416_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-14 16:01
---

# t2416_3: a sitrep TUI key that requests `>a <record id>` for a frozen source

## Context

An item's details in the sitrep TUI show a **Frozen** line for each frozen agent
linked to that item (`frozen_sitrep.FrozenSourceIndex`, t2350). Today the line
can only be read. t2416_2 added `>a <agent>` to the sitrep skill: a focused
review of one frozen agent before it is dropped. This child adds a key on the
details screen that types `>a <record id>` for the source the user chose. It
uses the existing request table (`AGENT_REQUESTS`) and the existing guarded
delivery (`monitor/agent_request_delivery.py`).

## Verified premises (verify pass, 2026-12-14)

- **Where the Frozen line appears.** It is on `ItemDetailScreen` only, for
  `question` items (wrap-up triage questions and review cases), when a frozen
  scanner is wired (`frozen_wanted`, `sitrep_tui_app.py` `open_item`). The
  sources are `screen._frozen`. They come only from a scan started at or after
  the screen's latest activation (`frozen_min_seq`).
- **Request plumbing.** The app's bindings, `REQUEST_ACTIONS` and the skill's
  parity check (r) are all built from `AGENT_REQUESTS`. `_send_request` already
  accepts a `precheck`, which runs as the delivery's last step before the
  paste, and an `on_stale` callback (t2335_5). `FakeDeliver` in
  `tests/test_sitrep_tui_requests.py` imitates that behaviour.
- **Unsupported agents.** These are already refused before anything is typed
  (`not_ready:unknown`, detail `agent:<key>`). That covers agents with no
  readiness detector or payload grammar. Missing and busy panes are refused the
  same way (`no_agent`, `frozen`, `not_ready:*`). Every non-`submitted` outcome
  opens `ResultDialog`.
- **Plan correction: all three supported agents, not only Claude.** The
  original plan said to document Claude as the first supported agent.
  t2416_2's verified premise says otherwise: the `SKILL.md.j2` template is
  agent-invariant. The Codex and OpenCode renders already contain the `>a`
  section (`.agents/skills/aitask-sitrep-fast-codex-/SKILL.md:352`,
  `.opencode/skills/aitask-sitrep-fast-/SKILL.md:348`). The reference page
  already says the request keys support Claude Code, Codex CLI and OpenCode.
  The docs will therefore not single out Claude. Live verification still runs
  on a Claude sitrep pane.
- **Record ids** are 8 lowercase hex characters (`agent_sessions.valid_id`).
  `focus show <agent>` takes the union of three matches: record id, window
  name and task id. An 8-digit task id, or a window with that name, can make
  it ambiguous. `focus show --id` is the exact form (t2416_1's note).
- **Free key.** `v` is not bound anywhere in the sitrep TUI or its mixins. `h`
  is avoided because it means Harvest/Drop in the monitors, and `k` because it
  means drop in the viewer.
- **Overlapping task.** t2520 is still `Implementing`, and it edits
  `SKILL.md.j2` and its goldens. Our skill edit is two lines in a different
  section. Regenerate the goldens against what `main` holds at commit time.
- **The stale-target wording is direction-specific.**
  `delivery._REFUSALS[R_STALE_TARGET]` says "the direction changed…". No test
  asserts that text (`PrecheckTests` checks only "changed since the key was
  pressed"). The reference page quotes it.

## Implementation

### Pre-phase (risk mitigations)

1. [gate_shared_skill_edit] Before the first edit to `.claude/skills/aitask-sitrep/SKILL.md.j2`:
   - Re-read t2520's status (`grep ^status aitasks/t2520_*.md`).
   - Run `git status --short` and `git diff --stat` on the template and on
     `tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`.
   - If any of them has uncommitted edits from another session, stop and ask
     the user before editing.
   - At commit time, regenerate the three goldens from the template as it
     stands on disk, run `./.aitask-scripts/aitask_skill_verify.sh`, and commit
     only the named paths.

### 1. `.aitask-scripts/lib/frozen_sitrep.py`: one-record verification

- `FrozenSourceIndex.scan(store_dir, record_ids=None)`, passed through to
  `_scan`. When `record_ids` is set, filter `recs` to those ids before any
  verdict is derived. The default path does not change.
- A new `verify_source(store_dir, num, record_id, instance, sessions_path=None) -> str`:
  - It builds a **fresh** `FrozenSourceIndex(sessions_path)`, so it never shares
    the TUI scanner's tracker or cache across threads. It then runs
    `.scan(store_dir, record_ids={record_id})`.
  - It returns `""` when item `num` still lists a source with that
    `record_id` whose `state.instance == instance`.
  - Otherwise it returns a reason: `not_frozen_or_unlinked` or
    `instance_changed`. Any exception returns `verify_error`. It never raises,
    and every failure is a refusal.
- Add a module-doc line under REVERSE INDEX: the TUI's `>a` key re-proves its
  chosen source through `verify_source`, right before the paste.

### 2. `.aitask-scripts/sitrep_tui/sitrep_tui_requests.py`

- Add `AgentRequest("request_frozen_review", "v", "Review frozen", ">a {record}")`
  to `AGENT_REQUESTS`.
- Add `FROZEN_REQUESTS = frozenset({"request_frozen_review"})`, documented as
  "on an item's details only, for a frozen source the details show". It is
  **not** added to `ITEM_REQUESTS`, so it never appears on the main list.
- `build_request(..., record: str = "")` gains a `record` field. When the
  template has `{record}` and `agent_sessions.valid_id(record)` is false, the
  function returns `""`. This is the template-level validation; only a
  canonical 8-hex id is ever typed.

### 3. `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`

- `ItemDetailScreen.frozen_sources` property: the shown sources (`self._frozen`).
- `set_frozen_sources`: after a change, call `self.app.refresh_bindings()`, so
  the `v` key appears and disappears with the line.
- `SitrepTuiApp.check_action`, inside the `REQUEST_ACTIONS` branch, before the
  item and direction checks. When `action in actions.FROZEN_ACTIONS`, all of
  these must hold, otherwise return False:
  - the top screen is an `ItemDetailScreen`;
  - the screen shows at least one frozen source;
  - `self._frozen_verify` is set;
  - the store is usable and the item still exists.
  When all hold, return `None` if a request is in flight, else `True`.
- `__init__(..., frozen_verify=None)` is forwarded to `_init_actions`. `main()`
  passes `frozen_verify=frozen_sitrep.verify_source`. With no verifier the key
  is hidden, so test apps stay unchanged.
- Update the module docstring's Frozen sentence ("display only" → `v` requests
  a review).

### 4. `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`

- `FROZEN_ACTIONS = reqs.FROZEN_REQUESTS`. Add `_ACTION_LABEL["request_frozen_review"]`.
  `_item_action_ok("request_frozen_review", item)` returns
  `item.kind == "question"`. That is the same condition that makes the details
  scan for frozen sources at all.
- `action_request_frozen_review` → `_start_request`, which routes
  `FROZEN_REQUESTS` to `_start_frozen_review(req, screen)`:
  1. The screen must be an item's details. Run `_request_ok_now()`, then
     `_resolve_action_item(action)`. That reuses the existing behaviour: a
     missing item closes the details, and a moved rev refreshes them and says
     to press the key again.
  2. Take `sources = screen.frozen_sources`, the latest fresh scan as drawn.
     With none, show a toast and stop.
  3. With one source, use it. With more than one, push a new
     `FrozenSourceDialog(sources)` (geometry copied from `TrailPickerDialog`).
     Each row reads `<window or record id> (t<task>, frozen <at>) — record <id>`.
     The dialog returns the chosen `FrozenSource` object from its own snapshot,
     or `None` on cancel, in which case nothing is sent.
  4. **Fast checks after the choice** (review finding 3). The screen's
     `frozen_sources` is **not** consulted after the modal. While the modal
     covers the details, scans update only the active screen, and resume
     clears the sources and waits for a new scan. A membership check would
     therefore be vacuous before resume and would wrongly refuse after it.
     These checks all run against the polled store:
     - the details are still the screen the key was pressed on;
     - the item still has the rev `seen_rev` that the details show;
     - the request keys still apply.
     If any fails, show a toast "… — not sent" and stop. The source itself is
     proved only by the fresh precheck below.
  5. `_send_request(req, None, "", record=src.record_id, precheck=…, on_stale=…)`:
     - **The precheck is the one authority** (review finding 2):
       `_frozen_review_precheck(num, seen_rev, rid, instance)`. It runs as the
       delivery's last step before the paste and follows
       `_direction_precheck`:
       1. Read the store fresh with `model.load_snapshot` in a thread, never
          the polled copy. An unusable store returns
          `store_unreadable:<err>`. A missing item returns `item_gone`. A
          different rev returns `item_rev_moved:<seen>-><now>`. An item that
          is no longer a question returns `item_kind_changed`.
       2. Then run `self._frozen_verify(store_dir, num, rid, instance)` in a
          thread. A non-empty reason is returned as is.
       The snapshot is never applied.
     - So a dropped, restored, re-frozen or unlinked source types nothing. So
       does a change to the item or its context during the readiness drain,
       even when the record and its link are unchanged. The result is
       `refused:stale_target`.
     - `on_stale` runs only while those details are still the active screen.
       It reloads through `_reload_now()`. If the item is gone or its rev
       moved, it closes or replaces the details, as `_resolve_action_item`
       does. Otherwise it withholds the Frozen line and asks for a fresh scan,
       as `on_screen_resume` does: `set_frozen_sources(())`, then
       `frozen_min_seq = request_frozen_sources()`.
- **Saved-shortcut collision** (review finding 1):
  - Generalize `MOVED_DEFAULT_ACTIONS` to `CHANGED_DEFAULT_ACTIONS`: the
    actions whose default key was **moved or introduced** after users could
    save shortcuts. Add `request_frozen_review`. Keep `MOVED_DEFAULT_ACTIONS`
    as an alias, because tests and aidocs name it.
  - `_settle_displaced_defaults` then treats a saved `sitrep_tui` or `shared`
    override on `v` as the winner. `v` moves to the winner's freed default
    key, or stays unbound with the startup notice "… Type >a in the sitrep
    agent …". A bare `>a` makes the skill ask which agent, so the notice
    stays true.
  - **The details scope, for `request_frozen_review` only** (second-round
    finding 1). `v` acts only on an item's details, and the editor blocks
    clashes only within one scope. A saved `sitrep_tui.detail` override on
    `v` (for example `close: v`) would therefore shadow the app binding
    silently.
    - A separate step after the existing app/shared settlement handles this
      one action, `DETAIL_ONLY_ACTIONS = {"request_frozen_review"}`.
    - The step resolves `ItemDetailScreen.BINDINGS` through
      `keybinding_registry.resolve_key` under
      `ItemDetailScreen._shortcuts_scope`.
    - When a remapped details binding holds this action's current key, the
      action moves to that binding's freed default key. The key must be free
      both in the app mapping and among the details' effective keys.
      Otherwise the action is unbound, with the same startup notice.
  - **`n` and `N` are untouched.** What now and Pick advice stay with exactly
    the existing app/shared algorithm and never consult the details scope.
    They are global keys that also act on the main list, so a details-only
    customization must not move them.
  - Only `CHANGED_DEFAULT_ACTIONS` are ever displaced, so every older
    collision stays as the mixin built it.
  - `key_for("request_frozen_review")` and the footer report the settled key.
- `_send_request(..., record="")` is forwarded to `build_request`. The
  can't-build toast names the record when there is one.

### 5. `.aitask-scripts/monitor/agent_request_delivery.py`

- Make `_REFUSALS[R_STALE_TARGET]` generic: "the request's target changed since
  the key was pressed — nothing typed". `D` and `v` both use it.

### 6. Skill: `.claude/skills/aitask-sitrep/SKILL.md.j2` (same commit as step 2, for parity check r)

- In **Requests from the sitrep TUI**:
  - add `- \`>a <record id>\` — review that frozen agent before it is dropped (\`>a\`);`
  - add a check line: `>a <record id>` — the TUI always types an 8-hex record
    id. Resolve it with `focus show --id <record id>` (step 1's exact form),
    never the union match, which could also find a window or task with the
    same name.
- Regenerate the goldens `tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`
  against what `main` holds at commit time (t2520 overlap). Then run
  `./.aitask-scripts/aitask_skill_verify.sh`.

### 7. Docs

- `website/content/docs/tuis/sitrep/reference.md`:
  - **Item details** key table: a `v` row, "Review frozen", request
    `>a <record id>`. It is shown when the agent runs and the details show a
    Frozen line.
  - **Item details → Frozen**: replace "display only" with how `v` chooses a
    source. With one source, `v` sends it. With several, a picker opens.
  - **Requests** table: a `v` row.
  - **Re-check paragraph**: `v` re-checks the chosen agent right before it
    types. When the agent was dropped, restored or re-frozen meanwhile, nothing
    is typed and the line is checked again.
  - The `stale_target` row uses the generic message and names both `D` and `v`.
  - The key appears only on an item linked to the agent. An agent with no
    linked item (frozen mid-work, no wrap-up) is reviewed by typing `>a` to
    the agent.
- `website/content/docs/tuis/sitrep/reference.md`, **Shortcut scope**
  paragraph (second-round finding 2):
  - Replace "No other key moves this way" with the actual rule.
  - **Review frozen** on `v` moves the same way as `n` and `N` when a saved
    shortcut in `sitrep_tui` or `shared` takes `v`.
  - It also moves when a saved **Item details** shortcut (`sitrep_tui.detail`)
    takes `v`. It then goes to that action's default key, for example Escape
    after `close: v`.
  - When that key is in use too, it has no key: a startup notice says so, and
    you type `>a` in the agent.
  - Only these three keys move.
- `aidocs/framework/sitrep.md`, **Saved shortcuts win their key** paragraph
  (finding 2):
  - `CHANGED_DEFAULT_ACTIONS` covers defaults that were moved *or
    introduced*, with `MOVED_DEFAULT_ACTIONS` kept as its alias. It now holds
    `request_frozen_review` too.
  - The separate details-scope step applies to `DETAIL_ONLY_ACTIONS` only,
    and explains why `n` and `N` never consult that scope.
  - The fallback, the unbound notice (`>a`) and the new `SavedShortcutTests`
    cases are listed.
- `website/content/docs/skills/aitask-sitrep.md`, **Requests from the sitrep
  TUI**: add `>a <record id>` and the `v` key to the intro sentence.
- `website/content/docs/workflows/sitrep.md`, "Review a frozen agent before
  dropping it", step 1: add the TUI alternative (open a linked item's details,
  press `v`), with the "linked item only" limit.
- `aidocs/framework/sitrep.md`: the key list on line 8 (`… D v`), and a sentence
  in the `AGENT_REQUESTS` section on `v`'s precheck.
- Run `python3 check_links.py --build` in `website/`.

### 8. Tests

- `tests/test_frozen_sitrep.py`, a new `VerifySourceTests(_TrackerCase)` on
  real records:
  - a linked source verifies `""`;
  - a wrong instance gives `instance_changed`;
  - an unlinked item, or a record that was dropped or unsettled, gives
    `not_frozen_or_unlinked`;
  - another store gives a refusal;
  - `scan(record_ids=…)` derives only the named record (`tracker.derives`).
- `tests/test_sitrep_tui_requests.py`:
  - `BuildRequestTests`: `>a 0123abcd` builds. The bad ids `""`, `0123ABCD`,
    `0123abc`, `0123abcd9` and `0123abcd x` build nothing.
  - `BindingTests`: `request_frozen_review` is never shown on the main list.
  - A new `FrozenReviewTests`. It combines `_ReqCase` with the `Scan`/`source`
    helpers from `test_sitrep_tui_frozen_source.py` and a recording
    `frozen_verify`. That verifier reads a mutable set of live
    `(record, instance)` pairs, the stand-in for the backing registry.
    **Assertions use `deliver.typed`**, the lines that got past the precheck.
    `deliver.lines` records every attempt before the precheck runs. The
    cases:
    - **single source:** `v` is shown and pressing it types exactly
      `>a 0123abcd`. The verifier is called once with
      `(store_dir, num, "0123abcd", instance)`.
    - **multiple sources:** the real `FrozenSourceDialog` opens. Choosing the
      second row types that row's id. Cancel attempts nothing.
    - **source removed while the modal covers the details** (finding 3):
      - Open the real picker. Remove the chosen record from the backing set,
        and make the next `Scan` result drop it. Then select it.
      - The fresh precheck refuses: `deliver.typed == []`, the result is
        `refused:stale_target` with detail `not_frozen_or_unlinked`, and a
        rescan is requested.
      - A companion delivery-level test with `FakeMon`, below, proves that
        no paste and no Enter are issued for that refusal.
    - **valid selection with a delayed resume scan** (finding 3):
      - Gate the resume scan with `Scan.gates` (an Event left unset), then
        select a still-live record.
      - Its line is typed while the scan is still gated, so the screen's
        cleared tuple does not block it.
      - Then release the gate.
    - **item rev moved during readiness** (finding 2):
      - `FakeDeliver.during_readiness` writes to the item through the real
        writer: a `set-state`, or a context edit that moves its rev.
      - The record and its instance stay live, so the verifier would pass.
      - Nothing is typed, the result is `refused:stale_target` with detail
        `item_rev_moved:…`, and the details are replaced.
    - **stale at delivery:** the verifier returns `instance_changed`.
      `deliver.typed` stays empty, the result is `refused:stale_target`, and a
      rescan is requested.
    - **missing / busy sitrep pane:** `FakeDeliver(code="refused:no_agent")`
      and `refused:not_ready:working` open the result panel and say "Not sent".
    - **hidden cases:** no source, an unlinked question, the agent not
      running, no verifier, and the main list.
    - **moved item rev:** nothing is sent and the details are refreshed.
    - **regression:** `a` (ask) still sends `>q c<N> …` on a details screen
      that shows a Frozen line.
  - `SavedShortcutTests` (finding 1), with real key presses and the
    overrides stubbed through `load_user_overrides`, as the existing cases
    do:
    - **no override:** `v` reviews on the details screen.
    - **`sitrep_tui: {request_ask: v}`:**
      - `v` fires Ask (the ask dialog opens) and `_displaced` is
        `{"request_frozen_review": "a"}`.
      - `a` types `>a <id>` on the details screen, and
        `key_for("request_frozen_review") == "a"`.
      - The details footer (`screen.active_bindings`) shows Review frozen
        on `a`.
    - **`shared: {tui_switcher: v}`:** review moves to `j`.
    - **`sitrep_tui.detail: {close: v}`:** `v` closes the details, and
      review moves to `escape`, the freed default of the winning binding.
    - **occupied fallback:** `{request_ask: v, toggle_situation: a}` leaves
      review unbound (`_displaced == {"request_frozen_review": ""}`). The
      startup notice says "Type >a in the sitrep agent", and nothing reviews.
    - **older collisions untouched:** the existing
      `test_an_unmoved_default_is_left_as_the_mixin_built_it` still passes.
    - **details-only override on `n` is no displacement** (second-round
      finding 1):
      - `{"sitrep_tui.detail": {"close": "n"}}` gives `_displaced == {}`.
      - On the main list, `n` types `>n` and `N` types `>p`.
      - `key_for("request_what_now") == "n"`, and no "taken by your saved
        shortcut" notice appears.
      - `v` still reviews on the details screen.
- `tests/test_sitrep_tui_frozen_source.py`: `test_no_binding_is_added` keeps its
  claim for apps with no verifier or no running agent; its docstring says so.
  The module doc's "Display only: no key" changes accordingly.
- `tests/test_sitrep_request_delivery.py`, with the fake tmux gateway
  (`FakeMon`):
  - `>a 0123abcd` with a precheck that returns `instance_changed` produces no
    `load-buffer`, `paste` or `enter`;
  - with an unsupported agent (`agent="gemini"`), the result is
    `refused:not_ready:unknown` and the only event is `identity`;
  - the TUI's real `_frozen_review_precheck` over a real store copy (the
    `_DirFixture` template, as `test_a_write_during_readiness_is_caught_with_the_real_store`
    does), with a verifier that passes:
    - the item's rev is moved at the `after_readiness` pause;
    - the result is `refused:stale_target` / `item_rev_moved:…`;
    - `mon.stdin == []`, and there is no `paste` or `enter` event;
    - without the write, the request is submitted;
  - a supported agent with a passing precheck submits `>a 0123abcd`.
- `tests/test_sitrep_skill_contract.sh` (r) passes, because the code and the
  documented line land together.

### Post-phase (risk mitigations)

1. [frozen_scan_default_path_pin]
   - In `tests/test_frozen_sitrep.py` `ReverseIndexTests`, add a case with two
     linked records (`_add_frozen`). It asserts that `scan(store)` with no
     filter returns both records' sources unchanged, and that
     `scan(store, record_ids={rid})` returns only the named one.
   - Then run `grep -rn "the direction changed since the key" .aitask-scripts tests website/content aidocs`.
     It must return nothing.

## Verification

- `python3 tests/test_sitrep_tui_requests.py`, `tests/test_sitrep_tui_frozen_source.py`,
  `tests/test_frozen_sitrep.py`, `tests/test_sitrep_request_delivery.py`,
  `tests/test_sitrep_tui_app.py`
- `bash tests/test_sitrep_skill_contract.sh`, `bash tests/test_skill_render_aitask_sitrep.sh`,
  `./.aitask-scripts/aitask_skill_verify.sh`
- `bash tests/run_all_python_tests.sh --test-dir tests`: read the last line
  only.
- `cd website && python3 check_links.py --build`
- **Live check (Step 8, user-assisted):**
  - Open a linked item's details in `ait sitrep tui` beside a Claude sitrep
    agent and press `v`.
  - Confirm that the agent receives exactly `>a <record id>` and that the
    source stays frozen; the key never drops anything.
  - Check that the reference page's key matches the footer.

## Out of scope

- The optional "Review in sitrep" button in the monitor/minimonitor `h` dialog
  stays out, pending coordination with t2415.
- Reviewing an agent with no linked item from the TUI.

## Risk

### Code-health risk: low
- `SKILL.md.j2` and its three goldens are shared with t2520, which is still
  Implementing. Concurrent edits could produce stale goldens or overwrite
  another session's uncommitted work · severity: low (residual — addressed by
  inline pre-phase gate_shared_skill_edit) · → mitigation: inline pre-phase gate_shared_skill_edit
- The `stale_target` refusal message is shared with `D`. Making it generic
  changes `D`'s user-facing text, and every place that quotes it must move
  together · severity: low (residual — addressed by inline post-phase
  frozen_scan_default_path_pin) · → mitigation: inline post-phase frozen_scan_default_path_pin
- `FrozenSourceIndex.scan` gains a `record_ids` filter on the TUI's live
  scanner path. If the default path changed, the Frozen line could regress
  · severity: low (residual — addressed by inline post-phase
  frozen_scan_default_path_pin) · → mitigation: inline post-phase frozen_scan_default_path_pin

### Goal-achievement risk: low
- The sitrep agent might use the union match for `focus show <id>` instead of
  `--id`. A window or 8-digit task id with the same name would then trigger an
  ambiguity question instead of an exact resolve. This is bounded by the new
  check line, and the failure is a question, never a wrong record
  · severity: low · → mitigation: TBD
- The key only reaches agents linked to an item. An agent frozen mid-work with
  no wrap-up, which is the main case the workflow page describes, still needs
  `>a` typed by hand. This is the task's stated scope and is documented as a
  limit · severity: low · → mitigation: none

### Planned mitigations
- timing: pre-phase | name: gate_shared_skill_edit | type: chore | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: t2520 shared SKILL.md.j2/goldens overlap | desc: gate the skill edit on t2520/git state; regenerate goldens at commit time
- timing: post-phase | name: frozen_scan_default_path_pin | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: scan() default path regression and the shared stale_target wording | desc: pin unfiltered scan output with two records; grep that the old direction-only wording is gone

## Step 9 (Post-Implementation)

Record the reviewed change and the verification outcome. Then follow Step 9 to
clean up and archive the child and, when eligible, the parent t2416.

## Final Implementation Notes

- **Actual work done:** All plan steps 1–8 and both inline mitigations landed as planned.
  - `frozen_sitrep.scan(record_ids=)` and `verify_source`.
  - The `>a {record}` request with 8-hex validation.
  - The `v` key on item details (`check_action` `FROZEN_ACTIONS` branch).
  - `FrozenSourceDialog` (the picker).
  - `_frozen_review_precheck`: a fresh store read, then the verifier.
  - `_after_frozen_refusal`.
  - `CHANGED_DEFAULT_ACTIONS` (with the `MOVED_DEFAULT_ACTIONS` alias), plus `_settle_detail_scope` for `DETAIL_ONLY_ACTIONS` only.
  - The generic `stale_target` message.
  - The skill request section and its goldens.
  - Docs: reference, skill page, workflow page, aidocs.
- **Deviations from plan:**
  - The TUI review tests live in a new module, `tests/test_sitrep_tui_frozen_review.py`, which also holds the `v` saved-shortcut cases. They were not added to `test_sitrep_tui_requests.py`, which only gained the `BuildRequestTests` and `BindingTests` additions.
  - `tests/test_sitrep_skill_contract.sh`: the `STALE_DOC_CODE` mutant anchored on the old last list line, `>n … (>n).`. Since `>a` is now the last line, the anchor was retargeted to `>n … (>n);`.
  - The details-scope step also skips a binding the user remapped themselves, mirroring the app/shared rule.
- **Issues encountered:**
  - The delivery-level submit tests need a composer capture that shows the `>a` line. They build it as `SHORT.replace(REQ, LINE)`.
- **Review rounds 2 and 3 (see Post-Review Changes):** the plan's single pre-paste proof was widened to a re-proof before every Enter.
  - `deliver_sitrep_request(enter_check=)` stops the submit loop at its synchronous `pre_enter` checkpoint.
  - The new result is `typed_not_submitted:stale_target`. It is claimed only when that attempt's read proved the composer holds exactly the request: `agent_submit.Observation.payload_matches` is computed before the checkpoint, with no await.
  - Without that proof the result is `typed_not_submitted` (`composer_changed:stale_target:<reason>`) on attempt 0, and `unknown` (`stale_target_after_enter:<reason>`) after an Enter.
  - `is_stale_result` runs the TUI's stale refresh for all three. `agent_submit.py` is therefore touched too. Its other caller, the minimonitor, behaves the same: `test_minimonitor_concern_action.py` (275 tests) and `test_submit_labels_pinned.py` pass.
- **Key decisions:**
  - `verify_source` builds a fresh index on every call, so it never shares the scanner's tracker across threads.
  - The precheck checks the item rev before the verifier, so a rewritten item refuses without a registry read.
- **Mutation checks:** each one was caught by the new TUI tests:
  - no details-scope step;
  - no rev check;
  - a precheck that ignores the verifier;
  - review missing from the changed defaults.
- **Full-suite run:** `PYTHON SUITE: FAILED` with four failures. One was mine and is fixed; three are not this task's:
  - **`test_sitrep_tui_frozen_review.py::SavedShortcutTests::test_shared_switcher_on_v_moves_review_to_j`** (fixed).
    - Cause: the test depended on test order. `test_settings_shortcuts_tab.py` calls `keybinding_registry._reset_for_tests()`, which drops the `("shared", "tui_switcher")` registration that `tui_switcher` makes at import. Without it, a `shared` override is never applied.
    - Fix: both saved-shortcut helpers (`with_overrides` here, `make_app_with` in `test_sitrep_tui_requests.py`) now re-register `TuiSwitcherMixin.SWITCHER_BINDINGS` under `shared`. This also hardens the existing `test_shared_switcher_on_N…` cases, which had the same latent dependency.
    - Verified by running `test_settings_shortcuts_tab.py` first in the same process.
  - **`test_board_fixture_harness.py`**: the sweep flags the untracked `tests/test_board_priority_cycle.py`, which is another session's in-flight t2523 work.
  - **`test_sitrep_focus.py::…naive_runner_orphan_writes`**: a timing flake; the file passes alone (65 passed).
  - **`test_screenshots_session_live.py` `sitrep_window`**: also fails at HEAD in a detached control worktree, so it predates this change (see below).
- **Documentation review:** reader tests did not run on any page: none of the four is at the beginner level, and the aidocs page has no level.

  | Page | level | prose | reader | claims |
  |---|---|---|---|---|
  | `aidocs/framework/sitrep.md` | findings:1 | ok | not-run(untagged) | ok |
  | `website/content/docs/skills/aitask-sitrep.md` | ok | ok | not-run(not-beginner) | ok |
  | `website/content/docs/tuis/sitrep/reference.md` | ok | ok | not-run(not-beginner) | ok |
  | `website/content/docs/workflows/sitrep.md` | ok | ok | not-run(not-beginner) | ok |

  - The rows above are the final review, after rounds 2 and 3. The aidocs and reference pages were re-reviewed in each round, and the workflow page's claims were re-stamped.
  - The one aidocs level finding (no `depth`) was left as it is: aidocs pages carry no `depth`.
  - Two wording fixes were applied: "the frozen agent" in the reference Frozen bullet, and "press `v` while they show the agent's Frozen line" in the workflow.
  - `reference.md` also holds a t2523 hunk (the Pri/Eff row). It is not part of this task and is committed apart from this task's hunks.
- **Upstream defects identified:**
  - `website/screenshots/scenes/sitrep_window.yaml:22-24 — the recipe's step 2 waits for 'harvest' in the sitrep TUI pane, and it never appears within 30s; this fails at HEAD too (tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay)`

## Post-Review Changes

### Change Request 1 (2026-12-14 15:40)
- **Requested by user:** three review concerns, all verified as valid.
  1. **(blocking)** The app/shared fallback key was checked only against the app's key map. With `sitrep_tui: open_item: v`, review moved to `enter`, which the details' unchanged priority `open_link` owns. The footer showed Open, and Enter never reviewed.
  2. **(blocking)** The aidocs settle paragraph still said "Only the two moved defaults".
  3. **(follow-up)** `FrozenSourceDialog._fit_list` duplicated `TrailPickerDialog._fit_list`.
- **Changes made:**
  1. Added `_detail_bindings()` and `_detail_keys()`: every Item details binding, saved overrides resolved and unchanged defaults included. The app/shared step now places a `DETAIL_ONLY_ACTIONS` action on its fallback key only when that key is also free among the details' keys; otherwise the action is unbound with the `>a` notice. `_settle_detail_scope` reuses `_detail_bindings()`. A real-key regression test covers `open_item: v`: review is unbound, the notice is shown, and neither Enter nor `v` reviews. It failed with the new check disabled.
  2. Rewrote the aidocs paragraph: the three changed defaults, and the details-key condition on the fallback. Also added the case to the reference page's Shortcut scope paragraph ("in the TUI or on the item details (`Enter` there is **Open**)").
  3. Extracted `fit_picker_list(screen, list_selector)` into `sitrep_tui_widgets.py`; both pickers call it. Added `PickerTests` for the frozen picker: rows and Enter, click selects only, Esc and Cancel, short-pane fit at 10/12/16/30 rows. The trail picker tests still pass.
- **Files affected:**
  - `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`
  - `.aitask-scripts/sitrep_tui/sitrep_tui_widgets.py`
  - `.aitask-scripts/sitrep_tui/sitrep_tui_trails.py`
  - `tests/test_sitrep_tui_frozen_review.py`
  - `aidocs/framework/sitrep.md`
  - `website/content/docs/tuis/sitrep/reference.md`
- **Concern resolutions:**
  - aidocs paragraph: fixed (`aidocs/framework/sitrep.md` "Saved shortcuts win their key").
  - Reference shortcut wording: fixed (Shortcut scope paragraph).
  - Docs re-reviewed: `SET:current`, `OPEN_FINDINGS:0`; `check_links.py` passed.

### Change Request 2 (2026-12-14 16:20)
- **Requested by user:** (blocking) the selected source was proven only before the paste. A source replaced after the paste, or before a retried Enter, was still submitted. Revalidate before each Enter for frozen reviews, keep the typed-but-unsent outcome, and warn when validation fails.
- **Changes made:**
  - **Delivery.** `deliver_sitrep_request(..., enter_check=None)` takes the same contract as `precheck`. It is awaited after the `after_paste` pause and in `before_retry`, so it runs ahead of each attempt's drain and reads. The verdict feeds `agent_submit`'s synchronous `pre_enter` checkpoint, preserving its rule that nothing is awaited between the last read and the Enter.
  - **New outcome.** A reason, or a raise (`precheck_error`), stops the loop before any Enter: `TYPED_STALE` = `typed_not_submitted:stale_target`, with a warning message saying the request waits in the composer. The mapping is `STOPPED` on attempt 0, or on a retry whose composer still reads BUSY; anything else is `unknown` with detail `stale_target_after_enter:<reason>`.
  - **TUI.** `v` passes `_frozen_review_precheck` as both `precheck` and `enter_check`. The deliver seam forwards it, and `on_stale` also runs for `TYPED_STALE` (`STALE_CODES`). `report_request` shows it as a warning and opens the result panel.
  - **Docs.** Reference: the re-check paragraph and a result-table row. Aidocs: the `v` paragraph, submission step 3 and the result table.
- **Tests:**
  - Delivery (`FakeMon`):
    - stale after the paste → no Enter, checked right after the paste;
    - stale before the retry → exactly one Enter;
    - a raising check fails closed;
    - a passing check submits with exactly one check;
    - the real store with the TUI's own precheck, item rewritten at `after_paste` → `TYPED_STALE`, no Enter.
  - TUI: a source dropped after the paste → `typed` but not `submitted`, a warning toast, the result panel and a rescan. `FakeDeliver` gained `enter_check`, `during_submit` and `submitted`.
  - Mutation checks: removing the TUI's `enter_check`, or the delivery's checkpoint, makes the tests fail.
  - The live tmux delivery test, `test_submit_labels_pinned.py` and the agent_submit tests pass.
- **Files affected:**
  - `.aitask-scripts/monitor/agent_request_delivery.py`
  - `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`
  - `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`
  - `tests/test_sitrep_request_delivery.py`
  - `tests/test_sitrep_tui_requests.py`
  - `tests/test_sitrep_tui_frozen_review.py`
  - `website/content/docs/tuis/sitrep/reference.md`
  - `aidocs/framework/sitrep.md`
- **Concern resolutions:**
  - The reference and aidocs pages now describe the re-check before every Enter and the new result. Fixed: re-reviewed, `SET:current`, `check_links.py` passed.
  - The remaining window is the few tmux calls between a check and the Enter it guards (the drain and the reads). It is stated in aidocs.

### Change Request 3 (2026-12-14 16:50)
- **Requested by user:** (blocking) a `STOPPED` on a retry was mapped to `TYPED_STALE` whenever the composer read BUSY, without proving it held the request. A new draft (`claude_history_draft`) after a swallowed Enter would be reported as "the request is waiting". Keep `UNKNOWN` after a prior Enter unless the payload matches exactly, do not claim the request waits when the composer changed (attempt 0 included), and add regression coverage and docs.
- **Changes made:**
  - **`agent_submit.Observation.payload_matches`** (new, default `None`). It is computed before the checkpoint from the attempt's own reads, with no await, so agent_submit's ordering invariant holds. Non-stopping callers behave the same: the same reads and the same proof, reused.
  - **Delivery `STOPPED` mapping:**
    - payload proven → `TYPED_STALE`;
    - attempt 0, not proven → `typed_not_submitted` with detail `composer_changed:stale_target:<reason>`;
    - after an Enter, not proven → `unknown` with detail `stale_target_after_enter:<reason>`.
  - **TUI.** `is_stale_result` runs `on_stale` for all three.
  - **Docs.** The reference re-check paragraph and result row, the aidocs submission step and the result table.
- **Tests:**
  - A regression test covers the user's words appended on attempt 0 → `typed_not_submitted` with `composer_changed:stale_target:…` and no Enter.
  - It also covers a `claude_history_draft` on the retry after a swallowed Enter → `unknown`, `stale_target_after_enter:…`, exactly one Enter.
  - Pre-fix control: the old BUSY-is-enough mapping fails the test.
  - `test_minimonitor_concern_action.py` (275), the agent_submit tests and the label-pinning tests pass.
- **Files affected:**
  - `.aitask-scripts/monitor/agent_submit.py`
  - `.aitask-scripts/monitor/agent_request_delivery.py`
  - `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`
  - `tests/test_sitrep_request_delivery.py`
  - `website/content/docs/tuis/sitrep/reference.md`
  - `aidocs/framework/sitrep.md`
- **Concern resolutions:** fixed in the reference result row and re-check paragraph, and in aidocs submission step 3 and the result table. The pages were re-reviewed (`SET:current`) and `check_links.py` passed.
