---
Task: t2351_frozen_badge_doc_gaps.md
Base branch: main
Output branch: main
---

# t2351 — Close the frozen-agent sitrep badge doc gaps

## Context

The frozen-agent sitrep badge (t2337) is documented for users in
`website/content/docs/workflows/freeze-and-restore-agents.md` step 6, and
`website/content/docs/workflows/sitrep.md` step 7 points there. A review found
three gaps: `triaged` has no meaning, `triage`/`review` don't say where to act,
and `drop ok, triage` reads as "don't drop yet". t2354 has since reworded both
passages (the badge now replaces the word `frozen`), so the edits target the
current wording, not the task's quoted lines.

Ground truth (checked): `aidocs/framework/sitrep.md` "Frozen-agent badge" table
(~line 1178) and the `lib/frozen_sitrep.py` docstring:
- `triaged` = every triage question **linked to this record's receipt**
  (`triage=c<N>`) is `done`. That scope is narrower than "every wrap-up".
- `closed` = all closed, but a triage question was dismissed or only a review
  was linked (current gloss "dismissed or otherwise closed" is adequate, keep).
- Safety comes only from the receipt, and triage state never implies it.
  Triage reads retained passages (`sources/<hex>.txt`) and review reads kept raw
  output (`raw/<hex>.txt`), both in the sitrep store, not the capture. So a drop
  never loses what an open triage/review item needs, and the "never blocks a
  drop" claim holds.

Anchors (headings in sitrep.md): `#keeping-the-list` (step 4 "Triage the
wrap-ups" is a list item with no anchor of its own) and
`#output-the-harvest-could-not-read`.

## Change — `website/content/docs/workflows/freeze-and-restore-agents.md` (step 6, `drop ok` bullet only)

Replace the whole `drop ok` bullet with:

```markdown
   - `drop ok`: sitrep has processed the agent's current output, or the agent
     left no output to save, and the sitrep list holds whatever was worth
     keeping. A drop deletes the capture itself; the items saved from it, and
     what you need to act on them, stay in sitrep. A word after it says where the follow-ups linked
     to this agent stand: `triage` (a wrap-up from this agent is still to
     triage; see step 4 of
     [Keeping the list]({{< relref "/docs/workflows/sitrep" >}}#keeping-the-list)),
     `triaged` (every wrap-up linked to this agent has been triaged; other
     agents' wrap-ups may still be open), `closed` (dismissed or otherwise
     closed), `review` (output the harvest could not read is waiting for a
     review; see
     [Output the harvest could not read]({{< relref "/docs/workflows/sitrep" >}}#output-the-harvest-could-not-read)),
     or `?` (not known yet; the monitors fill it in within about 10 minutes).
     The word never holds back a drop: an open triage or review item stays in
     the sitrep list after the agent is dropped, and you act on it there.
```

The old wording "so dropping loses nothing" goes away. When the output held
nothing worth keeping (`nothing_found`), the harvest still certifies it and saves
no output, so the badge reads `drop ok` and Drop deletes the only copy of the
capture (`lib/sitrep_harvest.py` `cmd_plan`, the `needs_apply` branch). An empty or
missing capture also reads `drop ok` with no receipt at all
(`agent_sessions.capture_harvested`: "no text to lose"), which is why the text
says "processed … or left no output to save" and not "the harvest has read it".
The new text promises only what is true: the capture is deleted, and the saved
items and their material stay.

Everything else in step 6 (`unharvested`, `sitrep ?`, "Until the state has been
read…", the "only a hint" line) stays unchanged.

## sitrep.md

No edit needed. Step 7 already lists the words and points to
freeze-and-restore-agents for their meaning, and the gaps live on that page.
(Line ~41's wording is current per t2354.)

## Premise review

- `CHANGED: website/content/docs/workflows/freeze-and-restore-agents.md` (33ffb187c, t2354): reworded "after the word frozen" → "in place of the word frozen" and moved the "until read" line. The state list is unchanged and all three gaps still exist in the current text. Plan targets the new wording.
- `CHANGED: website/content/docs/workflows/sitrep.md` (33ffb187c t2354, 1b7644efb t2364, b625ddd28 t2335_4): t2354 updated the step-7 badge summary; t2364/t2335_4 added the work-directions section and the `>d` code, which this task doesn't touch. Both target anchors still exist and are unchanged. Premise holds.

Evidence rows reviewed: 2

## Verification

```bash
cd website && hugo build --gc --minify && python3 check_links.py --build
```
Then re-read the rendered bullet for user-level wording (no derivation rules,
no task ids, current-state only).

## Step 9

Standard post-implementation: commit `documentation: … (t2351)`, archive via
Step 9 of the shared workflow.

## Risk

### Code-health risk: low
None identified. One bullet in one doc page. Both relrefs are build-checked, and
check_links.py checks the anchors.

### Goal-achievement risk: low
None identified. All three gaps map to explicit sentences, and the "never blocks
a drop" claim was checked against the aidocs/frozen_sitrep.py ground truth
(retained passages and raw output live in the sitrep store, not the capture).

## Post-Review Changes

### Change Request 1 (2026-11-29 17:05)
- **Requested by user:** remove "the sitrep list holds whatever was worth keeping" from the `drop ok` bullet. A mid-work capture with useful free text (e.g. a build error) can take the `nothing_found` branch, which certifies it and saves no output.
- **Changes made:** dropped the clause. The bullet now says sitrep has processed the output (or there was none), that a drop deletes the capture, and that the items already saved, plus the material needed to act on them, stay in the sitrep list.
- **Files affected:** website/content/docs/workflows/freeze-and-restore-agents.md
- **Concern resolutions:** fixed (freeze-and-restore-agents.md step 6, `drop ok` bullet). Verified: `sitrep_harvest.needs_apply` → `classify(...)[0] != "empty"`; an "empty" classification (no items, no confidence reason) writes only a receipt (`cmd_plan`, `nothing_found`).

## Final Implementation Notes
- **Actual work done:** Rewrote the `drop ok` bullet in step 6 of `website/content/docs/workflows/freeze-and-restore-agents.md`. It adds a gloss for `triaged` scoped to the wrap-ups linked to this agent, relref pointers from `triage` (sitrep page, step 4 of "Keeping the list") and `review` ("Output the harvest could not read"), and a statement that the follow-up word never holds back a drop because open triage/review items stay in the sitrep list. sitrep.md needed no edit.
- **Deviations from plan:** Three review rounds tightened the `drop ok` wording. (1) "dropping loses nothing" was dropped, because a `nothing_found` harvest certifies a capture and saves no output. (2) "the harvest has read" became "sitrep has processed … or the agent left no output to save", because an empty or missing capture reads `drop ok` with no receipt. (3) "the sitrep list holds whatever was worth keeping" was removed (Change Request 1), because free text such as a build error is not retained. The doc review also changed "stay in sitrep" to "stay in the sitrep list" (one term per thing).
- **Issues encountered:** The guarded claim was refused (`STATUS_UNVERIFIED:dirty_worktree`) while other sessions had uncommitted task-data edits (the case t2378 covers). Retries succeeded once they committed. The first commit check came back `rekeyed` because another session changed `doc_update_guide.md` while the approval prompt was open. I re-reviewed under the new key; the new rules did not apply.
- **Key decisions:** The step-4 triage target has no anchor of its own, so the link goes to `#keeping-the-list` and names "step 4". All derivation rules stay in aidocs.
- **Documentation review:** freeze-and-restore-agents.md: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok (bases: lib/agent_sessions.py, lib/sitrep_harvest.py, lib/frozen_sitrep.py, lib/agent_freeze.py); 0 unresolved; no deleted/renamed pages.
- **Upstream defects identified:** None
