---
Task: t2568_shadow_ct_remove_decline_step_show_selection_mode.md
Base branch: main
Output branch: main
---

# t2568 — `>ct`: remove the decline step, show the selection mode

## Context

The shadow's cost-benefit triage (`>ct`, `.claude/skills/aitask-shadow/concern-triage.md`)
has two problems:

1. **Step 7 ("Record what the user declines")** is a second, non-skippable way to
   reject things. It overlaps the concern picker's `r` (reject) / `t` (spin off),
   adds a remedy-only concept (`Declined remedy only:` entries, `--producer triage`)
   and interrupts nearly every triage to get "Record nothing". The user decided to
   remove the concept entirely: after this task `>ct` writes nothing to the
   rejection store; rows are settled only with picker `r` / `t`.
2. **Selection is invisible.** Users can't see how `>ct` chose what to triage, so
   they can't learn to steer it. The prose must open with the mode that applied,
   the ids it selected, and a short cheat sheet, including when nothing was selected.

**Old store entries (decided):** a scan of every registered project's
`.aitask-shadow/*/rejected.md` found one store, holding one `picker` entry and no
`Declined remedy only:` entry. Stores are local, git-ignored and pruned at
archival. So no special case is kept: an entry written earlier is self-describing
and producers match by meaning, so it would still read as remedy-only. Documented
in `shadow_agent.md`.

`aitask_shadow_rejected.sh`'s `--producer` flag stays (picker / spinoff use it).
`SKILL.md.j2`'s `>ct` entry never mentions step 7 or remedies, so it stays as is,
and no goldens need regenerating (there is no concern-triage golden).

## Implementation steps

### 1. `.claude/skills/aitask-shadow/concern-triage.md`

- **Intro** (after the "Advisory-only" paragraph): add one sentence: `>ct` writes
  nothing to the rejection store; the user settles rows in the concern picker
  (`r` rejects a whole concern, `t` spins it off).
- **Step 2:**
  - Delete the `Declined remedy only:` bullet. The remaining "rejected or
    spun-off concern" bullet becomes the only rule (keep its text).
  - In "put shared rows right", delete the two bullets "Only an original's remedy
    was declined…" and "The shared row's own remedy was declined…". Keep
    "Coverage follows the problem, not the row" and the "A covered concern was
    rejected or spun off" bullet unchanged.
- **Step 3:**
  - Delete "An original whose row left because only its remedy was declined still
    exists: `>ct 2` then selects …".
  - "When nothing was selected, skip steps 4, 5 and 7" → "skip steps 4 and 5".
    The paragraph itself states that the selection statement and cheat sheet
    (fixed phrase: "still open with the selection statement and the cheat
    sheet") come first in both of its branches. Both conditional block rules stay
    verbatim: no block when step 2 removed nothing, and a block when it removed
    a row. Drop the clause "when settled families remain, that line adds that
    `>ct <n>` reopens one", because the cheat sheet now always says it. Keep "when
    step 2 changed a shared row, it says which row and why".
  - Add a new subsection **`### Say how the selection was made`** (before "When
    the block is already a triage"). It says that the prose answer opens with the
    following, before the per-concern triage and never after the block, and also
    in the nothing-selected case:
    - **the mode, why, and the effective selection**: one of
      - named ids: "you named 2 and 5 → triaging those families (an
        alternative id like `3a` selects its whole family)";
      - bare, first triage: "no ids → the costly concerns: Effort medium or
        higher, or Worsens: simplicity medium or higher; an unstated cost counts
        as costly";
      - bare, triaged block: "no ids, block already triaged → the families still
        open (`ask`, or costly with no tag); settled families pass through".
      Then **`Selected: <families>`**: the families actually triaged, after
      step 2's suppression and after the shared-remedy expansion (step 4, "One
      remedy for several concerns": triaging any family a shared row covers
      triages all of them together). When that differs from what was asked for
      or what the mode alone would pick, say why for each difference, e.g.
      "5 added: 2a covers 2 and 5", "4 left: rejected in the picker", "7: no
      such id (ids: 1-5, 2a)". The existing shared-remedy behaviour is unchanged;
      only its effect is now stated. (Corrects the earlier draft's "exactly those
      families" wording, which contradicted that rule.)
    - **a cheat sheet** of at most five short lines, as a plain bullet list (no
      fenced block: `tests/test_concern_parser.py::_example_item_lines` reads the
      file's first fence as the worked example). Leave out the line for the mode
      just used:
      - `>ct 2 5`: those families (plus any a shared row ties to them), settled
        ones included, which is how to reopen one;
      - `>ct 3a`: an alternative's id selects its whole family;
      - `>ct` on a block not yet triaged: the costly concerns;
      - `>ct` on a triaged block: only the families still open;
      - always: in the concern picker, `r` rejects a whole concern (problem
        included) and `t` spins it off; to pass on an expensive remedy, forward
        the cheaper row instead.
- **Step 6:**
  - "First the prose." → first the selection statement and cheat sheet (step 3),
    then the `Suppressed N …` line when step 2 removed rows, then the per-concern
    triage.
  - "Then the block. Only step 7's sentence and question may follow it." →
    "Then the block. Nothing follows it."
  - Delete "Here step 7 offers both 2 and 5 as "Decline only remedy"." (the
    worked example fence itself is unchanged).
- **Delete section `## 7. Record what the user declines`** in full.

### 2. `.claude/skills/aitask-shadow/concern-format.md` (~585-596)

Replace the "**Remedy-only entries.**" paragraph with one short paragraph: the
cost-benefit triage writes nothing to the store, and its rows are settled with
the picker like any other. To pass on only an expensive remedy, forward the
cheaper alternative row. Nothing records a declined remedy.

### 3. `aidocs/framework/shadow_agent.md` ("Cost-benefit triage", ~1568-1606)

- Replace the "`Declined remedy only:` entries" bullet with **"Rows are settled
  only in the picker."** The bullet says the triage writes nothing to the store.
  It explains why the in-procedure decline question and the remedy-only entries
  (`--producer triage`) were removed: they overlapped `r`/`t`, and the
  non-skippable question interrupted most triages to get "record nothing". It
  covers the old-entry decision above (none found; self-describing, matched by
  meaning, no special case kept) and says the protection on `r` for a `swap` row
  is still wording only.
- Add a bullet **"The selection is stated."** It records the mode line and the
  cheat sheet, and why (step 3's rules are otherwise invisible).
- **Another session has uncommitted hunks in this file (~line 1908+).** Commit only
  my hunks (see step 6).

### 4. `website/content/docs/skills/aitask-shadow.md`

- "Cost-benefit triage" section: add a paragraph saying `>ct` opens its answer by
  stating how it chose (named ids / costly concerns / families still open), which
  concerns it selected, and a few lines on the other ways to call it. This also
  happens when nothing is left to triage.
- Line ~250: "`>ct 2 5` takes exactly those two" → "`>ct 2 5` takes those two,
  plus any concern a shared remedy links them to (if `2a` covers 2 and 5, `>ct 2`
  takes 5 as well)", consistent with the procedure's `Selected:` rule.
- Replace the "**Declining a remedy is different …**" paragraph with: to settle a
  row use the picker (**r** rejects the whole concern, problem included; **t**
  spins it off); to pass on an expensive remedy, forward the cheaper row instead.
- Line ~303: "with three exceptions: …, and `>ct`, which prints a block of its
  own, may ask what to record as declined" → two exceptions (`>d`'s question,
  the `>ct` offer line). Add a sentence that `>ct` prints a block of its own and
  nothing follows that either.
- "Rejection suppression": delete the "A declined remedy suppresses only that
  remedy" bullet.

### 5. Tests: `tests/test_skill_render_aitask_shadow.sh` Test 2c

- Remove from `TRIAGE_RULES` the rules for deleted text: `that original row goes
  and \`covers\` is unchanged`, `` `r` in the concern picker rejects the whole
  concern, problem included `` (re-added below with the new wording if it
  survives verbatim), `still exists: \`>ct 2\` then selects`, `Nothing is written
  to the rejection store without an explicit answer`, the NON-SKIPPABLE line, `The
  only valid skip is the user having said in chat what to record`, `must make sense
  on its own`, `the problem, the remedy being declined, …`, `Make further calls
  until every original was offered`, `"Record nothing" speaks only for its own
  question`, `write them once, after the last answer`, `pass every original as one
  option list`, `` `Declined remedy only:` ``, `--producer triage`.
- Add rules for the new text: the `### Say how the selection was made` heading,
  the "never after the block" placement, the three mode phrases, the picker
  `r`/`t` cheat-sheet line, "Then the block. Nothing follows it.", and the
  writes-nothing-to-the-store sentence.
- Add a `REMOVED_TRIAGE_TEXT` loop of `assert_not_contains`: `Declined remedy
  only`, `--producer triage`, `Decline only remedy`, `## 7.`, `Record nothing`,
  `NON-SKIPPABLE`.
- Add an ordering assertion (same `line_of` style as the existing one): the
  `Say how the selection was made` heading comes before `## 4. Judge`.
- **Empty-selection branch assertion.** Extract the "**When nothing was
  selected**" paragraph from the source file (awk from that marker to the next
  blank line, whitespace-collapsed). Assert it contains, all inside that one
  paragraph: the selection-statement phrase ("still open with the selection
  statement and the cheat sheet"), `If nothing was selected **and** step 2
  removed nothing` together with "emit no block", and the step-2-removed-a-row
  block emission ("emit the block as step 6 describes"). A move of the requirement
  out of the branch, or the loss of the conditional block behaviour, then fails.
- **Shared-expansion assertion.** `TRIAGE_RULES` gains the `Selected:` rule text
  "after the shared-remedy expansion" and the example "5 added: 2a covers 2 and 5".
  The existing `Triaging any family it covers triages all of them together`
  sentence is added to `TRIAGE_RULES` too, so the behaviour the line reports on
  is pinned as well.
- `tests/test_concern_parser.py::TestTriageBlockConventions`: no change expected
  (the worked example is kept). Run it to confirm.

### 6. Commit (current branch `main`, shared dirty worktree)

`shadow_agent.md` carries another session's uncommitted hunks. So the commit is
built in a temporary index and never touches their work:
```bash
export GIT_INDEX_FILE=<scratch>/idx; git read-tree HEAD
git update-index --add <concern-triage.md concern-format.md website page test file>
# shadow_agent.md: HEAD blob + only my edits, applied by a small python replace
blob=$(... | git hash-object -w --stdin)
git update-index --cacheinfo 100644,$blob,aidocs/framework/shadow_agent.md
git commit -m "enhancement: Remove >ct decline step, show its selection mode (t2568)"
unset GIT_INDEX_FILE; git reset -q -- <my paths>
```
Then confirm that `git diff HEAD -- aidocs/framework/shadow_agent.md` shows only the
other session's hunks, and that `git show --stat HEAD` lists only my 5 files.

## Verification

- `bash tests/test_skill_render_aitask_shadow.sh`: all PASS.
- `python3 -m pytest tests/test_concern_parser.py -k Triage -q` (or the unittest
  equivalent).
- `bash tests/test_shadow_phase_advisory.sh`, `bash tests/test_shadow_rejected.sh`.
- `./.aitask-scripts/aitask_skill_verify.sh`.
- `cd website && python3 check_links.py --build`.
- `grep -rn 'Declined remedy\|producer triage\|Decline only' .claude/skills/aitask-shadow aidocs website/content`
  → only the historical mention in `shadow_agent.md`.

## Step 9

Post-implementation: archival via the task-workflow Step 9 (current-branch mode,
no merge).

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Implementation progress

- [x] 1. concern-triage.md — intro sentence, step 2/3/6 edits, step 7 deleted, new
  "Say how the selection was made" subsection. Also qualified step 3's "triage exactly
  those families" to "plus any family a shared row ties to them (step 4)".
- [x] 2. concern-format.md — remedy-only paragraph replaced.
- [x] 3. shadow_agent.md — bullet replaced + "The selection is stated." bullet (own hunk only).
- [x] 4. website aitask-shadow.md — `>ct 2 5` sentence qualified, selection paragraph
  added, decline paragraph replaced, exceptions list and suppression bullet fixed.
- [x] 5. tests/test_skill_render_aitask_shadow.sh — rules updated, REMOVED_TRIAGE_TEXT
  loop, ordering and empty-selection paragraph assertions. Negative control: mutating
  the empty-selection paragraph and the "Nothing follows it" line fails 4 assertions.

**Deviation / finding:** `.claude/skills/aitask-shadow/plan-targeted.md` (untracked,
in-flight work of t2567) still applies the removed `Declined remedy only:` meaning by
reference to §2. Not edited (another session's file); note
2026-12-17T12:54:24Z.1ac5ecd9b08ff970bb42c910 sent to t2567 (durable + live queued).

## Final Implementation Notes
- **Actual work done:** `concern-triage.md`: step 7 deleted, and the remedy-only rules removed from steps 2, 3 and 6. A one-line "writes nothing to the store" statement was added, plus a new `### Say how the selection was made` subsection (the mode statement, `Selected:` after suppression and shared-remedy expansion with a reason for each difference, and the cheat sheet). The empty-selection paragraph now requires both. `concern-format.md` remedy-only paragraph replaced. `shadow_agent.md`: the decline bullet replaced (rationale plus the old-entry decision) and a "selection is stated" bullet added. Website `skills/aitask-shadow.md` updated as planned. Test 2c rules were updated, with removed-text, ordering, empty-selection-paragraph and shared-expansion assertions.
- **Deviations from plan:** (1) Two more website pages described the removed question and were fixed: `workflows/shadow-agent.md:78` and `tuis/minimonitor/how-to.md:101` (the task listed only the skills page). (2) Step 3's "triage exactly those families" was qualified to include families a shared row ties in. (3) Plan-review rounds added the shared-expansion `Selected:` rule, the empty-selection paragraph assertion and the website `>ct 2 5` qualification.
- **Issues encountered:** Another session (t2567, `>pt`) had uncommitted hunks in four of the same files (`shadow_agent.md`, `skills/aitask-shadow.md`, `workflows/shadow-agent.md`, `test_skill_render_aitask_shadow.sh`). The commit was built in a temporary index from HEAD plus only this task's hunks. t2567's untracked `plan-targeted.md` applied the removed `Declined remedy only:` meaning; note 2026-12-17T12:54:24Z.1ac5ecd9b08ff970bb42c910 was sent to t2567, and its session confirmed it is dropping the clause.
- **Key decisions:** Old store entries: no `Declined remedy only:` entry existed in any registered project's store, so no special case is kept (such entries are self-describing). `SKILL.md.j2` was unchanged, so no goldens were regenerated. The cheat sheet is a bullet list, not a fence, so `_example_item_lines` still finds the worked example as the first fence.
- **Documentation review:** skills/aitask-shadow.md: level=ok prose=ok reader=not-run(not-beginner) claims=ok. workflows/shadow-agent.md: level=ok prose=ok reader=not-run(not-beginner) claims=ok. tuis/minimonitor/how-to.md: level=ok prose=ok reader=not-run(not-beginner) claims=ok. aidocs/framework/shadow_agent.md: level=findings:1 (no `depth` field; left as is, since aidocs design docs carry none) prose=ok reader=not-run(untagged) claims=ok.
- **Upstream defects identified:** None
