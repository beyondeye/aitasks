---
Task: t2391_sitrep_next_action_advisor.md
Base branch: main
Output branch: main
---

# t2391 — sitrep next-action advisor (`>n`, "what now")

## Context

The sitrep agent (`.claude/skills/aitask-sitrep/SKILL.md.j2`) has many codes
(`>t`, `>w`, `>d`, `>q`, `>tr`, `>p`, `>c`), but nothing tells the user which
one to run *now*. Step 0's greet prints counts only; `>p` answers only "which
task to pick"; the TUI's "What to do" column is per item. This adds a
list-level advisor: `>n` reads the current state and returns a short ranked
list of next sitrep actions, each with a one-line evidence-based reason and the
exact code/key. It runs none of them — except that when the list is **clean**
(defined once, below) it continues straight into `>p`'s read-only pick advice,
per the user's request ("n itself resolves to pick advice if the queue is
empty").

Rebased on HEAD 517c66544 (t2335_5 landed: `AgentRequest.bare`, the
`request_directions` row on `D`, `DIRECTION_REQUESTS`, the Directions tab, two
`>d` request lines; its two notes were acknowledged by the user — advisory).

## Decisions

- **Token `>n`**, heading `### \`>n\` — what to do now`.
- **TUI keys (user's choice):** `n` → **What now** (`>n`); Pick advice (`>p`)
  moves from `n` to **`N`** (free in every sitrep scope). `p` stays Pick.
  Saved shortcut overrides keep working (Implementation §3).
- **Fixed documented precedence of tiers, agent judgement inside a tier**
  (the shape of `>p`'s crash tiers): each tier's work produces the input of the
  next (triage writes the items directions group; a direction's summary is what
  its situation text must agree with).
- **No new helper.** Signals come from reads the skill already uses (`list`,
  `directions`, `read todo`) plus the existing `aitask_sitrep.sh case list
  --pending`; the ordering and reasons are the agent's. Allow-lists unchanged.
- **Only claims the evidence supports.** No "new wave" claim (refresh stores no
  previous wave), no age claim for triage questions (harvest adds them with
  `checked_at` `never` and refresh never re-checks them), no priority claim
  without reading the task.
- **Advisory-only:** `>n` writes nothing (no `qa` log), runs nothing but the
  `>p` fall-through, and never presents `unknown` evidence as an all-clear.

## Implementation

### 0. Note receipt (deferred out of plan mode)

The user acknowledged t2335_5's two notes during planning; record it:
`./.aitask-scripts/aitask_note.sh read 2391 --by t2391 --ids 2026-11-29T11:21:25Z.2639236b661263fcc1051c67,2026-11-29T15:36:16Z.21e942b7c81e88086a2331ad --mode explicit`.

**Shared-file gate:** re-check `git diff --quiet HEAD -- <file>` right before
the first edit of each shared sitrep file (skill template, TUI requests /
actions / app modules, `aidocs/framework/sitrep.md`, the website sitrep pages);
if another session has uncommitted hunks there, stop and ask the user.

### 1. Skill template — `.claude/skills/aitask-sitrep/SKILL.md.j2`

a) **Step 0, item 2 (Read):** add `./.aitask-scripts/aitask_sitrep.sh case list
   --pending` to the reads (cheap: the corpus index), so the greet and `>n`
   share one evidence set. Its failure is reported like any failed read.

b) **Step 0, item 3 (Greet):** end with one **Recommended next:** line — run
   `>n`'s steps 1–4 on the reads of item 2 (plus its one `read context` when
   step 1 calls for it) and print **exactly the first entry** step 4 would
   print, whatever it is (`r`, `>q c<N>`, "check the holder", a tier code, or
   the failed read). The one difference from `>n`: the greet never runs `>p`'s
   procedure — when the list is clean the line reads "nothing to tidy — `>n`
   gives the pick advice". Keep the MAINTAINER comment.

c) **New section `### \`>n\` — what to do now`**, after `>p`, before `>c`:

   1. **Read fresh** — code, not judgement: `list`, `directions`, `read todo`,
      `case list --pending`. A **failed read** is: any of the four exiting
      non-zero (exit 4: the store is unusable — the TUI's `R`); or one of the
      three structured reads printing none of its own lines (`list`: `ITEM:` /
      `NO_ITEMS`; `directions`: `DIRECTION:` / `NO_DIRECTIONS`, then
      `UNASSIGNED:`; `case list`: `CASE:` / `NO_CASES`). `read todo` is free
      text: exit 0 with empty output is a successful read of a store with no
      situation text (a first launch prints exactly that, beside `NO_ITEMS`,
      `NO_DIRECTIONS` and `NO_CASES`). A failed read is named, and it alone
      keeps the list from being clean.
      **Watch contexts, in one read.** A watch is a refresh target only when
      its own CURRENT context has a `trail:` source, which `list` does not
      show. When any open or unknown watch exists, run
      `./.aitask-scripts/aitask_sitrep_todo.sh read context` ONCE (every
      context entry, Part 2) and classify EVERY such watch from its own entry:
      a `trail:` line under its `sources:` → trail watch; none, or no entry →
      manual watch. A stored `drift …` outcome is never the classification: a
      watch keeps its last outcome and `checked_at` after its `trail:` source
      is removed, and refresh then no longer checks it. That outcome is read
      as check evidence only for a watch the context confirms. A non-zero exit
      of that read is a failed read. No cap, no per-item calls, so no watch is
      left unclassified.
      **Naming Refresh.** Every "`r`" entry below means: "the Refresh action of
      the sitrep TUI's main list (`r` by default)" — it is hidden on some
      details screens, and its key is customizable.
   2. **Freshness preface (not a tier).**
      - Items in state `unknown`: one that refresh re-checks (a `t<N>` task
        ref, a resolved `<project>#<N>` ref, a `push:` action, a watch with a
        `trail:` source) → the sitrep TUI's Refresh key `r`; one refresh cannot
        verify (an unresolved `<project>#<N>`, or an item with none of those
        anchors) → `>q c<N>`, to check its sources by hand. Recovery items
        `unknown` → "unverified — check the holder" (as **The list** says).
      - Refresh targets (the same anchors) that are `open` with `checked_at`
        `never` or older than one hour → `r`. Triage questions and recovery
        items are excluded: refresh never re-checks the first, and the second's
        `checked_at` is evidence age. A watch with no `trail:` source (a
        manual watch) is not a refresh target: it gets no freshness entry, and
        is the user's to follow.
   3. **Tiers, in this fixed order** (skip an empty tier):
      1. *Crashed work* — open `recover:` items: `crashed` / `orphan` → `>p`
         (its resume order); `stale_lock` → `ait lock --unlock <N>` for the
         user, after checking who holds it (never proof nobody does).
      2. *Triage* — open triage items (`kind=question derived=script` titled
         `Triage wrap-up of …` or `Analyze unparsed agent output`). Each
         unparsed-output review → `>t c<N>`. Wrap-ups → bare `>t`, one batch,
         by default. Single out a `>t c<N>` first only on evidence read in this
         turn: the task its title names is the ref of a member of a ranked
         direction (`DIRECTION_MEMBER:` lines of `directions`; name the
         direction and rank). When a task's priority would change which comes
         first, read that item's `context c<N>` and the task file it points at
         before saying so. Never claim an age for a triage item. `case list`
         rows with status `incomplete` (a harvest that never wrote the review
         item) → `r` (the next harvest completes them), then `>c`.
      3. *Directions* — `NO_DIRECTIONS` while pending items exist, or
         `UNASSIGNED:<n>` with n > 0 → bare `>d`. A direction other than
         `crashed-agents` reading `stale`; or `unknown` with `DIRECTION_DRIFT:`
         lines or a `checked_at` other than `never`; or rev `-` with pending
         members → `>d <direction>`, quoting its drift codes; three or more, or
         any together with unassigned items → one bare `>d`. A direction reading
         `unknown` with `checked_at` `never` and no drift was not checked since
         its last change → `r` first, not `>d`.
      4. *Situation text* — a direction not already in tier 3 with pending
         members and no situation text in `read todo`; `crashed-agents` while an
         open or unknown `recover:` item exists and it has no text; a direction
         whose text names an item `list` shows done or dismissed, or that has
         text but no pending member (removal) → `>w <direction>` (bare `>w` when
         several).
      5. *Trails* — an open trail watch (a `trail:` source, established as in
         step 1) whose outcome reads
         `drift STALE (<n>)` → `>tr c<N>` (it offers the trail refresh); one
         reading `drift unavailable` or `drift error`, or in state `unknown`,
         → `r`, and `>tr c<N>` if it stays so. A `next wave …` outcome with
         `drift CURRENT` is a healthy watch: no entry. Never call a wave new.
   4. **Present** at most five numbered entries — the preface's entries first,
      then the tiers in order — as `<code or key> — <reason naming ids /
      counts>`, `(unverified)` on any entry resting on `unknown` evidence; more
      → "and N more: <codes>". Close with: these are suggestions — type the
      code, or press its TUI key. Write nothing.
   5. **Clean, and only then `>p`.** The list is **clean** when every read of
      step 1 succeeded, step 2 produced no entry, and every tier is empty. Then
      say so in one line and continue with `>p`'s procedure in this same turn,
      exactly as if the user had typed `>p`. Anything else — a failed read, a
      preface entry alone, any tier entry — is not clean: print the entries and
      stop; never run `>p` then.

d) **Requests from the sitrep TUI:** append `- \`>n\` — what to do now
   (\`>n\`).` after the two `>d` lines (the line before it ends in `;`). The
   contract test's stale-code mutant is anchored on "- `>d` — propose the
   directions (`>d`)." — re-anchor it on the new last line in
   `tests/test_sitrep_skill_contract.sh`. "Read fresh first": add "for `>n`,
   the reads of its step 1"; the check list ends "a bare `>d` and `>n` need no
   check".

e) **Guardrail:** unchanged; `check_advisory` must still pass.

### 2. TUI — `.aitask-scripts/sitrep_tui/`

- `sitrep_tui_requests.py` `AGENT_REQUESTS`: `request_pick_advice` key
  `"n"` → `"N"` in place; append a LAST row
  `AgentRequest("request_what_now", "n", "What now", ">n")` (after
  `request_directions`). Store-wide: not in `ITEM_REQUESTS` /
  `DIRECTION_REQUESTS`, so it shows wherever pick advice shows.
- `sitrep_tui_actions.py`: `action_request_what_now` →
  `self._start_request("request_what_now")`.

### 3. Saved shortcuts keep working after the default-key move — sitrep TUI only

Problem (verified): `keybinding_registry.register_app_bindings` applies a
saved override with no collision check, and
`ShortcutsMixin._relink_live_bindings` appends it to the target key's bucket,
where the default binding already sitting there fires first. A saved
`sitrep_tui.request_pick_advice: n` leaves `n` firing What now and `N` firing
nothing; with `toggle_situation: N` saved as well, `N` fires Situation. The
editor blocks such collisions at edit time, so they arise only when a default
changes — here, this task's two new defaults. The fix stays in the sitrep TUI
(the cross-TUI registry is not in scope):

**Rule: a saved binding always wins its key.** After `ShortcutsMixin.__init__`
has built the live map (`SitrepTuiApp.__init__`, right after `super().__init__`),
`SitrepActionsMixin._settle_displaced_defaults()`:
- pairs the class defaults (`type(self).BINDINGS`) with the effective list the
  mixin installed (`self.BINDINGS`, same order): a binding is **remapped** when
  its effective key differs from its default. That covers every scope the
  registry resolved — `sitrep_tui` overrides AND the `shared` ones (the
  `j` switcher, the `?` editor), which reach this app's live map too;
- for each binding that is **not** remapped whose default key is the
  effective key of a remapped one, removes it from that key's live bucket
  (so only the saved binding fires there), and
- moves it to the remapping binding's own default key when that key has no
  binding left in the live map (`key_to_bindings`, so Textual's own bindings
  count as taken); otherwise leaves it **unbound**.
- records the result in `self._displaced = {action: new key or ""}`, which
  `key_for` / `action_keys` consult before `resolve_key`, so footer labels and
  How texts name the key that really fires (an unbound placeholder action
  renders as "unbound — `?` to bind").
- for an unbound request, shows one startup notice naming the saved shortcut
  that took its key and the route: type its code (`>n`, `>p`) in the agent, or
  bind it with `?`.

The shortcut editor still shows the registry's view (the colliding pair is
highlighted there, which is how the user fixes it for good); this is stated in
`aidocs/framework/sitrep.md` "Actions". Read `aidocs/framework/tui_conventions.md`
(shortcut sections) before the edit.

### 4. Tests

- `tests/test_sitrep_tui_requests.py`: `build_request` for `>n`; the matrix
  asserts `request_what_now` shown on main, details and the Directions tab /
  direction details (like pick advice), hidden on viewer screens; footer keys
  include `n` and `N`; `SendTests` presses `N` → `>p` and `n` → `>n`.
- **Saved-override tests** (new class in `tests/test_sitrep_tui_requests.py`,
  scratch userconfig, pattern of `tests/test_shortcuts_mixin_live_remap.py`),
  real key presses through the delivery stub:
  - no override: `n` → `>n`, `N` → `>p`;
  - `request_pick_advice: n`: `n` → `>p`, `N` → `>n`, `key_for("request_what_now")`
    is `N`, the footer names it;
  - `request_pick_advice: n` + `toggle_situation: N`: `n` → `>p`, `N` toggles
    the situation (both saved bindings fire), What now is unbound,
    `key_for` returns "" and the startup notice names `>n`;
  - `shared: {tui_switcher: N}`: `N` opens the switcher, Pick advice moves to
    `j` (the switcher's freed default) and `j` sends `>p`; `n` → `>n`;
  - `shared: {tui_switcher: n}`: `n` opens the switcher, What now moves to `j`;
  - control: a saved override equal to the default changes nothing.
  Run the shortcut suites too (`tests/test_shortcuts_mixin_live_remap.py`,
  `tests/test_shortcut_overrides_survive.py`, `bash tests/test_keybinding_registry.sh`)
  — unchanged code, run as a guard.
- `tests/test_skill_render_aitask_sitrep.sh` Test 2s: add `'### \`>n\`'` to
  `SHORTCODES` (plus the post-phase rules below).
- `tests/test_sitrep_skill_contract.sh`: re-anchor the mutant (§1d); parity (r)
  covers `>n` through `AGENT_REQUESTS`; verbs (b) cover `case list`.
- Regenerate the 3 goldens `tests/golden/skills/aitask-sitrep/SKILL-*-claude.md`
  (command in `aidocs/framework/skill_authoring_conventions.md`), review the
  diff is only the intended text, run `./.aitask-scripts/aitask_skill_verify.sh`.

### 5. Docs

- `website/content/docs/skills/aitask-sitrep.md`: Capabilities row for `>n`;
  Step 2/3 (the corpus read, the recommended-next line); Requests (`n` what
  now, `N` pick advice, the `>n` line).
- `website/content/docs/tuis/sitrep/reference.md`: key table (`n` What now →
  `>n`, `N` Pick advice → `>p`), details row, Requests table.
- `website/content/docs/tuis/sitrep/how-to.md`: request-key list and the
  resume-order line (`n` → `N`).
- `website/content/docs/workflows/sitrep.md`: one sentence in step 2 that `>n`
  (TUI `n`) says what to do next.
- `aidocs/framework/sitrep.md`: intro key list, "Requests into the agent"
  table, "The skill" codes list, a `>n` bullet (tiers, clean rule, evidence
  limits, no helper), the request-lines count.
- `cd website && python3 check_links.py --build`.

### Post-phase (risk mitigations)

- **pin_n_rules_in_render_test** — in `tests/test_skill_render_aitask_sitrep.sh`
  Test 2s, add the load-bearing `>n` sentences to `SHORTCODE_RULES` (short exact
  substrings of the final text): the fixed tier order, the clean definition,
  "never run `>p` then", "exit 0 with empty output is a successful read", the
  watch-context rule ("its own CURRENT context has a `trail:` source", "run
  `./.aitask-scripts/aitask_sitrep_todo.sh read context` ONCE", "A stored
  `drift …` outcome is never the classification"), the Refresh naming ("the
  Refresh action of the sitrep TUI's main list"), the greet's "exactly the
  first entry", "Never call a
  wave new", "Never claim an age for a triage item", and "Write nothing". Show it red against a copy of the render
  with one sentence removed, then green.

## Verification

- `bash tests/test_skill_render_aitask_sitrep.sh`, `bash tests/test_sitrep_skill_contract.sh`
- Python: `tests/test_sitrep_tui_requests.py`, `tests/test_sitrep_tui_app.py`,
  `tests/test_sitrep_tui_actions.py`, the new saved-override test and the
  shortcut suites listed in §4 (`bash tests/run_all_python_tests.sh --test-dir`
  on a scratch dir holding them, or pytest directly); `bash tests/test_keybinding_registry.sh`.
- `./.aitask-scripts/aitask_skill_verify.sh`; `cd website && python3 check_links.py --build`.
- **Scenario walk of `>n` (manual, recorded in the plan's final notes)** on
  scratch stores built with `tests/fixtures/sitrep/build_store.sh` / the writer:
  (0) a never-created store (`NO_ITEMS`, empty `read todo`, `NO_DIRECTIONS`,
  `NO_CASES`) → clean → `>p`; (a) a healthy trail watch (`next wave 2/3 …`,
  `drift CURRENT`) and nothing else → clean → `>p`; (b) a corpus with only an
  `incomplete` case → greet and `>n` name `r` then `>c`, no `>p`; (c) only stale
  `checked_at` on a task item → `r`, not clean, no `>p`; (d) an `unknown`
  unresolved cross-repo item → `>q c<N>`; (e) triage wrap-ups with
  `checked_at never` → bare `>t`, no age; (f) two open watches with the same
  empty outcome and `checked_at never`, one with a `trail:` source and one
  without → the context read tells them apart: `r` for the trail watch, no
  entry for the manual one; (g) an otherwise clean store with 11 manual watches
  (`checked_at never`, empty outcome) → one `read context`, all manual, clean →
  `>p`; (h) the same plus a real trail watch as the 12th → `r` for it;
  (i) an otherwise tidy store whose only signal is an `unknown` unresolved
  cross-repo item → the greet's Recommended next and `>n`'s first entry are
  the same `>q c<N>` (and likewise "check the holder" for an `unknown`
  recovery item); (j) a watch whose `trail:` source was removed with the real
  writer (`upsert-context`) after a refresh — `list` still shows `drift
  CURRENT` and an old `checked_at` → classified manual from the context, no
  `r` entry, clean → `>p`; (k) `>n` sent from a direction-details screen →
  its Refresh entries name the main list's Refresh action.

## Risk

### Code-health risk: low
- The sitrep-local live-map adjustment (§3) touches Textual's per-key binding buckets after the mixin's relink · severity: low · → mitigation: confined to the sitrep app, real-key-press tests for each override case in §4, the shortcut suites re-run unchanged
- Pick advice moves from `n` to `N` — a habit break; saved overrides survive (§3) · severity: low · → mitigation: none (documented)
- The sitrep files are a hot spot for concurrent sessions · severity: low · → mitigation: the pre-edit shared-file gate (§0)

### Goal-achievement risk: medium
- `>n` is a prose procedure: the agent may mis-tier, miscount, or overstate evidence; no automated test exercises its judgement, and a later edit could drop a rule · severity: medium · → mitigation: inline post-phase pin_n_rules_in_render_test, plus the scenario walk

### Planned mitigations
- timing: post-phase | name: pin_n_rules_in_render_test | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — load-bearing `>n` rules dropped by a later edit | desc: pin the `>n` tier-order, clean-rule, evidence-limit and write-nothing sentences in the render test's SHORTCODE_RULES

## Follow-up

- t2199 (port sitrep to Codex/OpenCode) is Implementing: `./ait note` it after
  the commit, naming `>n`, the `n`/`N` keys and the greet's corpus read.

## Step 9 (Post-Implementation)

Current-branch mode: code + goldens + docs in one `feature: … (t2391)` commit
by path, the plan via `./ait git`, then archival per task-workflow Step 9.

## Post-Review Changes

### Change Request 1 (2026-11-29 18:00)
- **Requested by user:** four forwarded review concerns, each verified before editing: (1) the saved-shortcut settling touched every binding (with `shared.tui_switcher: r` + `toggle_situation: j`, Refresh lost its key); (2) a direction with no record (rev `-`) also matched the "unknown, never checked, no drift → Refresh first" rule, and Refresh cannot change a direction with no record; (3) `case list --pending` printed `NO_CASES` (exit 0) for an unreadable corpus, because `scan_cases` swallowed every listing error; (4) `>n` itself had not been run end to end.
- **Changes made:** (1) settling is restricted to `MOVED_DEFAULT_ACTIONS` (`request_what_now`, `request_pick_advice`); new regression test `test_an_unmoved_default_is_left_as_the_mixin_built_it` (fails against an unrestricted settle). (2) the `>n` directions tier gives a direction with no record precedence → `>d <direction>`, whatever its freshness reads; the Refresh-first rule applies only to a direction with a record; the rule is pinned in the render test. (3) `sitrep_corpus.scan_cases_checked` returns `(cases, errors)`: a missing `cases/` is still an empty corpus, while any other listing error or unreadable case file is reported. `case list` prints `CASES_UNREADABLE:<what>|<error>` and exits 1; `scan_cases` keeps its contract. The skill names `CASES_UNREADABLE:` as a failed read. Tests: `tests/test_sitrep_corpus.py` (checked scan: missing / not a directory / unreadable file) and `tests/test_sitrep_corpus.sh` section 10 (CLI exit and output); the old code returns `{}` for the not-a-directory case. (4) a fresh agent ran `>n` from the rendered skill text only, read-only, on three scratch stores. Results: **empty** store → clean, then `>p`; **norecord** (one action in direction `alpha`, no record) → `1. >d alpha`, not clean; **failread** (`cases` is a file) → `1. Failed read — case list …`, `2. >d beta`, not clean, no `>p`. Its three ambiguity notes were fixed in the skill text: failed reads are listed first and have a fixed entry form (Restore only for exit 4), and a no-record direction entry carries no `(unverified)` mark.
- **Files affected:** `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`, `.aitask-scripts/lib/sitrep_corpus.py`, `.claude/skills/aitask-sitrep/SKILL.md.j2` + 3 goldens, `aidocs/framework/sitrep.md`, `tests/test_sitrep_tui_requests.py`, `tests/test_skill_render_aitask_sitrep.sh`, `tests/test_sitrep_corpus.py`, `tests/test_sitrep_corpus.sh`.
- **Concern resolutions:** (1) fixed (sitrep_tui_actions.py, regression test); (2) fixed (skill `>n` tier 3, aidocs `>n` bullet); (3) fixed (sitrep_corpus.py, skill step 1 + Step 0, aidocs corpus section and `>n` bullet); (4) fixed (end-to-end run recorded above).

### Change Request 2 (2026-11-29 18:20)
- **Requested by user:** forwarded concern: the TUI reference page and `aidocs/framework/sitrep.md` still described a saved shortcut displacing any colliding sitrep default, while the code (after Change Request 1) settles only What now and Pick advice.
- **Changes made:** both descriptions are narrowed to the two moved defaults (`n`, `N`). The typed fallback (`>n`, `>p`, or bind with `?`) stays. The aidocs text names `MOVED_DEFAULT_ACTIONS` and states that every other collision is left as the mixin built it (for example Refresh stays on `r`, as the regression test asserts).
- **Files affected:** `website/content/docs/tuis/sitrep/reference.md`, `aidocs/framework/sitrep.md`.
- **Concern resolutions:** fixed: reference.md "Shortcuts" paragraph; aidocs "Requests into the agent" paragraph.

## Final Implementation Notes
- **Actual work done:** `>n` ("what to do now") capability in `.claude/skills/aitask-sitrep/SKILL.md.j2`. It reads `list`, `directions`, `read todo` and `case list --pending`, plus one `read context` when any open or unknown watch exists, then emits failed-read entries, then freshness entries, then the fixed tiers (crashed work, triage, directions, situation text, trails), at most five. It writes nothing, and only a clean list continues into `>p`. Step 0 also reads the corpus and ends the greet with a "Recommended next" line (the first `>n` entry, never the `>p` run). The Requests section gains `>n`. TUI: `n` → What now (`>n`), Pick advice moved to `N`. `_settle_displaced_defaults` (sitrep-local) keeps a saved shortcut on its key, but only for the two moved defaults (`MOVED_DEFAULT_ACTIONS`); an unbound request gets a startup notice naming its typed code. `sitrep_corpus.scan_cases_checked`: `case list` prints `CASES_UNREADABLE:` and exits 1 for a corpus it cannot read, while a missing `cases/` is still `NO_CASES`. Docs: skill, TUI reference/how-to, workflow page, `aidocs/framework/sitrep.md`.
- **Deviations from plan:** §3 changed during planning review from a generic `keybinding_registry` swap to a sitrep-local settle step. Review then narrowed it to the two moved defaults. Not planned, added from review: the corpus read-failure fix (Change Request 1, item 3) and the no-record precedence in the directions tier. While editing the lists, I also completed the website skill page's request list (t2335_5 had not added `D` / `>d` there) and the stale "five request lines" bullet in aidocs.
- **Issues encountered:** another session's dirty pages kept appearing in the change surface (excluded three times at the user's choice). The doc guide changed mid-review, so the pages were re-reviewed under the new key.
- **Key decisions:** no new helper (the reads already exist; the agent judges ordering). Fixed tier precedence with judgement inside a tier. Evidence limits stated in the skill: no age for triage items, no "new wave", a watch is classified only by its current `trail:` source, and refresh entries name the main list's Refresh action. Verification: a fresh agent ran `>n` from the rendered skill on three scratch stores: empty → clean → `>p`; no-record direction → `>d alpha`; unreadable corpus → `Failed read …`, `>d beta`, no `>p` (Change Request 1). Built-store probes: 12 watches classified in one `read context`; a watch whose `trail:` source was removed keeps `drift CURRENT` in `list` but `select_targets` returns nothing for it.
- **Documentation review:** `skills/aitask-sitrep.md`, `tuis/sitrep/how-to.md`, `tuis/sitrep/reference.md`, `workflows/sitrep.md`: level=ok prose=ok reader=not-run(not-beginner) claims=ok (one claim corrected during review: the shortcut editor flags a collision only within one scope). `aidocs/framework/sitrep.md`: level=findings:1 (no `depth` field; left as is, since aidocs design docs sit outside the site's level model; pre-existing) prose=ok reader=not-run(untagged) claims=ok. Excluded at the user's choice (other sessions' edits): `workflows/freeze-and-restore-agents.md`, `skills/aitask-docs-gap.md`, and the release/contribution/PR pages listed in the second scope question.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/shortcuts_mixin.py:101-144 — _relink_live_bindings appends a saved override after a default binding already on that key (and register_app_bindings applies overrides with no collision check), so the default fires and the saved shortcut is dead in every TUI whenever a default key moves onto a saved one; t2391 works around it only inside the sitrep TUI`
- **Notes for sibling tasks:** t2199 (Codex/OpenCode port of the sitrep skill) should pick up `>n`, the `n`/`N` keys and the greet's corpus read (note sent after commit).
