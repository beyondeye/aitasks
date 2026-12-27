---
Task: t2638_trail_refresh_premise_invalidated_has_no_home.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2638: give a disproved premise a home in the trail refresh

## Context

The `aitask-trail` refresh flow contradicts itself. Step 3.3 tells the agent to
record a disproved premise as a `premise_invalidated` entry in
`freshness.drift_reasons`. Step 3.5 then writes `freshness.state: "current"` with
the consumed reasons removed, the authoring rules write only
`{"state": "current", "checked_at": <now>}`, and the schema says the list is empty
when the state is current. An agent that follows every step drops the evidence.

Two related gaps, both confirmed in the code:

- **The wave or entry that relied on the premise may not be in the new version.** A
  deep refresh can turn a follow-up into an exclusion, an emptied wave disappears, and
  a premise can concern a task that only the overview mentions. Lite trails may not
  have `exclusions` at all (`_check_lite_shape` in `trail_schema.py`). Two past
  refreshes had to improvise a place (`refresh_recommended_because`, `method_note`).
- **A `premise_invalidated` record already stored in the loaded trail is never
  mentioned.** `drift_for_doc` recomputes reasons from live inputs and does not read
  the stored list, so a refresh would clear such a record silently. No stored trail
  version has one today, but the schema allows it.

**Decision:** a disproved premise, newly found or already stored, is consumed by the
refresh. It appears in the step 4 summary with its evidence, and it is kept in the
text of the new version, in the first of these that exists there:

1. the text that relied on it: wave `purpose` / `why_now` / `consequence_of_delay`, or
   entry `rationale` / `why_order_matters`;
2. the task's exclusion `reason` (`--deep` only);
3. `narrative.overview`, which exists at both depths.

It is never left in `freshness.drift_reasons`. No new caveat form, no schema change, no
code change. The enum value stays, so a stored trail that carries it remains valid.

What this gives up: the overview is rewritten often, so a fact kept only there lasts
until a later refresh finds that it no longer matters.

## Files to change

- `.claude/skills/aitask-trail/SKILL.md.j2`
- `tests/golden/skills/aitask-trail/SKILL-default-claude.md`
- `tests/golden/skills/aitask-trail/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-trail/SKILL-remote-claude.md`
- `tests/test_trail_skill_contract.sh`
- `aidocs/implementation_trail_design.md`

## Steps

1. **`SKILL.md.j2`, gatherer protocol note (line ~204).** Replace "that drift reason is
   authored by YOU during refresh when the evidence supports it" with: a disproved
   premise is something YOU find during refresh, handled in Step 3.3.

2. **`SKILL.md.j2`, Step 3.2 (drift check).** Add, for `CURRENT` and `STALE` alike: also
   list every `premise_invalidated` record in the loaded trail's
   `freshness.drift_reasons`. The drift command recomputes its reasons and never
   reports these.

3. **`SKILL.md.j2`, Step 3.3 bullet (line ~799).** Replace with:

   ```
   - **A premise you can show is no longer true** re-opens ONLY the affected
     wave's reasoning. It is a `premise_invalidated` drift reason that this
     refresh consumes. **State what is true now and what shows it** (the file, task
     or commit) in the new version's text, in the first of these that is still there:
     1. the text that relied on it: the wave's `purpose`, `why_now` or
        `consequence_of_delay`, or the entry's `rationale` or `why_order_matters`;
     2. the task's exclusion `reason` (`--deep` only), when its entry became one;
     3. `narrative.overview`, when the entry or wave is gone, or the premise was
        about something outside the trail.
     Do not write it to `freshness.drift_reasons`: the new version has none.
   - **Settle every stored `premise_invalidated` record** listed in step 2 before
     the new version drops it. Check it against the live files. Still
     disproved: keep it as above. True again: say so in the summary and do not keep
     it. Cannot tell: keep it in the same place, but as an open question: what the
     record claimed, that this refresh **could not confirm it**, and why. Do not
     write the claim as a fact, and do not state what is true now.
   ```

4. **`SKILL.md.j2`, Steps 4 and 5.**
   - Step 4: after "drift reasons consumed", add each disproved premise with its
     evidence and where the new version states it, and the outcome of each stored record.
   - Step 5: replace "`freshness.state: "current"` with the consumed reasons removed"
     with "`freshness.state: "current"` and no `drift_reasons`: this refresh consumed them
     all, and each disproved premise is stated in the text (step 3)".

5. **`aidocs/implementation_trail_design.md`.**
   - §8.2: remove `premise_invalidated` from the list of reasons that come from the
     per-input comparison, and state separately that the refresh agent finds it, the
     check never emits it, and the refresh that finds it consumes it.
   - §8.3: extend "invalidated premises re-open the affected wave's reasoning" with
     the three places in order, and the settling of stored records.

6. **`tests/test_trail_skill_contract.sh`,** next to the other `$refresh` assertions,
   for all three profiles:
   - "State what is true now and what shows it" and the three places are present;
   - the sentence that forbids `freshness.drift_reasons` is present;
   - step 2 lists stored `premise_invalidated` records, and step 3 settles them,
     including the "could not confirm it" case;
   - the step 4 summary names disproved premises;
   - the old text "record it as a `premise_invalidated` entry in" is absent.

   Keep each asserted phrase on one line in the template.

7. **Regenerate the three goldens** with the loop in
   `aidocs/framework/skill_authoring_conventions.md` ("Regenerate goldens after any
   `.md.j2` or closure edit"). Check that the golden diff has only the edits above.

Codex and OpenCode render the same template on demand, so nothing is ported. The
website page describes refresh without this detail and needs no change.

## Verification

- `bash tests/test_trail_skill_contract.sh` and
  `bash tests/test_skill_render_aitask_trail.sh` pass (baseline: 426 and 59 passed).
- Negative control: render the committed (pre-change) template to the scratchpad and
  confirm that each new assertion would fail against it.
- `python3 -m pytest tests/test_implementation_trail_design.py tests/test_trail_schema.py`
  (or the `unittest` equivalent) passes.
- `./.aitask-scripts/aitask_skill_verify.sh` passes. The main checkout has other
  sessions' uncommitted edits, so any failure is attributed before it is acted on.
- **Trials on the final wording.** Fresh agents follow rendered Steps 3.2 to 3.5 on
  scratch fixture trails and write only a scratch JSON file, never an artifact. Two
  scenarios, two runs each:
  - *Deep, entry gone:* the disproved premise belongs to the only entry of a wave; the
    task becomes an exclusion and the wave disappears. The loaded trail also has two
    stored `premise_invalidated` records: one still disproved, and one whose original
    evidence can no longer be checked.
  - *Lite, outside the trail:* the premise is about a prerequisite that only the
    overview mentions. The loaded trail also has a stored record that is true again.

  Check each output: `aitask_trail_depth.sh validate --expect-depth` says `VALID`,
  `freshness` has no `drift_reasons`, each still-disproved fact with its evidence is in a
  field that exists in the new version, and the summary reports each stored record's
  outcome. For the record that cannot be checked, both the saved text and the summary say
  that it is unconfirmed, and neither presents it as a verified fact. If the wording changes after a trial, repeat the trials.

The commit names only the six paths above, because the worktree has unrelated
uncommitted changes. Then Step 9 (Post-Implementation) of the task workflow handles
gates, archival and push; there is no branch to merge.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-27 10:48)
- **Requested by user:** say whether a disproved premise also needs an observation at deep depth. Step 2c lists stale premises among the risks recorded as observations, Step 3.3 did not mention observations, and both deep trial agents asked about it.
- **Changes made:** Step 3.3 now says that a corrected premise needs no observation of its own at `--deep`, and that a remaining risk with evidence that affects the order still gets one, as in Step 2c. Added one contract assertion, regenerated the goldens, and repeated the trials on the new wording with a third fixture that has such a remaining risk.
- **Files affected:** `.claude/skills/aitask-trail/SKILL.md.j2`, the three goldens, `tests/test_trail_skill_contract.sh`, `aidocs/implementation_trail_design.md`
- **Concern resolutions:** 1: fixed in Step 3.3 of the template and in §8.3 of the design doc.

## Final Implementation Notes

- **Actual work done:** The refresh flow of `aitask-trail` now has one place for a disproved premise. Step 3.2 lists the stored `premise_invalidated` records, Step 3.3 names where a disproved premise is kept (the text that relied on it, else the exclusion `reason`, else `narrative.overview`) and settles each stored record, Step 4 reports them, and Step 5 writes no `drift_reasons`. The design doc (§8.2, §8.3), the contract test and the three goldens match.
- **Deviations from plan:** One sentence was added in review: at `--deep` a corrected premise needs no observation of its own (Change Request 1). The new text in the design doc uses lists instead of one long paragraph.
- **Files added during implementation:** None
- **Issues encountered:** The live gatherer could not run on the scratch trial projects, so the trials used recorded drift and snapshot output. The second validation command (`aitask_trail_gather.sh drift --trail`) was therefore not exercised by the trials.
- **Key decisions:** The enum value `premise_invalidated` stays in the schema, so stored trails that carry it remain valid. No new caveat form and no code change. The trials ran twice, four fresh agents each time, the second time on the final wording. All eight outputs validated and kept each fact in the right place, including the record that could not be checked.
- **Documentation review:** `aidocs/implementation_trail_design.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. The finding is the missing `depth` field, left as it is because the aidocs design docs do not carry that field.
- **Upstream defects identified:** None
