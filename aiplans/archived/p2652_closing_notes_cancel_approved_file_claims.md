---
Task: t2652_closing_notes_cancel_approved_file_claims.md
Base branch: main
Output branch: main
plan_verified: []
---

# Keep a file claim approved when only the closing sections were added (t2652)

## Context

In Step 8 the workflow writes `## Post-Review Changes` and `## Final Implementation Notes` into the plan. `read_claim` compares a digest of the whole plan with the digest stored at approval, so any added text ends the approval. Two tasks that both plan to edit a file then drop from `⇄` to `?` in minimonitor while both are in review, just before they commit it.

Goal: a claim stays approved when the plan is the approved plan (checkboxes aside), followed only by those closing sections. Every other change still ends the approval.

## Approach

The rule exists: `plan_closed(approved, live)` in `.aitask-scripts/aitask_questions/projection.py`. It needs the approved text, and a claim record holds only its digest. The digest is enough to recover the text:

1. The approved text is a prefix of the current plan that ends just before a closing heading.
2. Cut the current plan before each closing heading, and hash the part before the cut.
3. The part whose hash equals the stored digest is the approved text, byte for byte. Hand it to `plan_closed`, which decides.

- No new record field, so **records written before the fix work too**. No second list of headings, and no second rule.
- Read-only prototype on 2026-12-28: it recovered the approved text for t2457, t2525_2, t2554_5 and t2644, the four tasks of the report, and `plan_closed` accepted all four.
- The file list is read from the recovered text too when needed. If the list is the plan's last section, the notes change the blank lines at its end, and the section digest no longer matches although the list is the same.
- It only affects how a stored claim is read. What `declare`, `restamp` and `approval-check` write or grant does not change.

**Plan approved again after it already had closing sections (test 4).** Same rule, no special case. A new closing *section* after the approved text keeps the approval. Text added inside a section that was part of the approved text ends it, because it changes an approved section.

**What we give up**
- If blank lines at the end of the approved plan are *removed* when the notes are added, its text cannot be recovered from the digest, and the claim reads unapproved, as today. This needs a plan that ends in two or more line breaks: 11 of 773 plans in `aiplans/` do.
- If the file list is the plan's last section, a plain `declare` runs after the notes were added, and the blank lines before the notes then change again, the claim reads `stale` (`section_changed`). Another plain `ait claims declare <id>` restores it and keeps the approval time, digest and entries (reproduced). Documented only: no extra digest matching, no change to what `declare` writes, no looser record check.

## Files to change

- `.aitask-scripts/aitask_questions/projection.py`
- `.aitask-scripts/lib/file_claims.py`
- `.aitask-scripts/monitor/claims_dialog.py`
- `tests/test_file_claims.py`
- `aidocs/framework/file_claims.md`
- `website/content/docs/commands/claims.md`
- `website/content/docs/tuis/minimonitor/how-to.md`
- `website/content/docs/tuis/minimonitor/reference.md`

## Implementation

1. **`projection.py`**: add `closed_plan_approved_text(approved_digest, live)` after `plan_closed`. `plan_closed` itself does not change.

   ```python
   _CLOSING_RE = re.compile("|".join(re.escape(h) for h in CLOSING_HEADINGS))

   def closed_plan_approved_text(approved_digest, live):
       """The approved text (normalized bytes) that `live` continues with closing
       sections only, for a caller that kept just its digest (sha256 of
       normalize_bookkeeping(approved)); None when plan_closed does not hold."""
       data = normalize_bookkeeping(live)
       text = data.decode("utf-8", "surrogateescape")
       hasher, done = hashlib.sha256(), 0
       for match in _CLOSING_RE.finditer(text):
           part = text[done:match.start()]
           body = part.rstrip()      # the blanks plan_closed skips, Unicode ones included
           hasher.update(body.encode("utf-8", "surrogateescape"))
           # The approved text may end anywhere in the blank run before the heading.
           for at in range(len(body), len(part) + 1):
               if at > len(body):
                   hasher.update(part[at - 1].encode("utf-8", "surrogateescape"))
               if hasher.hexdigest() == approved_digest:
                   approved = text[:done + at].encode("utf-8", "surrogateescape")
                   return approved if plan_closed(approved, data) else None
           done = match.start()
       return None
   ```

   One pass over the plan, so the scan stays fast. It works on decoded text because `plan_closed` skips blank lines by `str.strip()`: a line holding only U+00A0 or U+2028 is blank there, but not for a byte-level `rstrip()`. The regex only proposes cuts; a heading inside a fence or in prose is a harmless extra candidate. In the module docstring's `plan-closing-notes/v1` entry, add that declared claims read an existing approval through this shape and that it grants none.

2. **`file_claims.py`**: one helper that both `read_claim` and `_damage` call, so writers keep refusing exactly the records that `read_claim` calls damaged.

   ```python
   def _plan_view(rec, buf):
       """(section, matches, approval_ok) of a record against its plan's bytes."""
       sec = parse_files_section(buf.decode("utf-8", errors="replace"))
       matches = section_digest(sec) == rec.get("section_digest")
       digest = rec.get("approved_plan_digest")
       if not digest:
           return sec, matches, False
       if digest == plan_digest(buf):
           return sec, matches, True
       approved = closed_plan_approved_text(digest, buf)
       if approved is None:
           return sec, matches, False
       if not matches:
           # A list that ends the approved plan: the notes changed only the blank
           # lines after it. Same list, so the approved section is the one to check.
           old = parse_files_section(approved.decode("utf-8", errors="replace"))
           if section_digest(old) == rec.get("section_digest") and all(
                   old[k] == sec[k] for k in ("state", "reason", "entries")):
               sec, matches = old, True
       return sec, matches, True
   ```

   The current plan is always parsed, and its state, reason and entries must equal the approved ones. So a changed list or a second `## Files to change` in the notes still reads `stale`. A claim with no approval behaves as today. `read_claim` and `_damage` replace their own parse and digest lines with this call; `_plan_consistency_problem` still runs whenever the section matches. Update the `read_claim` docstring.

3. **`claims_dialog.py`**: correct the comment that lists the causes of `approval_unverified`: a plan never approved, or one changed in more than checkboxes and closing sections. The dialog text stays true and does not change.

4. **Tests**: new class `ClosingNotesTests` in `tests/test_file_claims.py`, using the existing `Repo` and `SeamMixin`.

   | # | Test |
   |---|---|
   | 1 | Regression: tasks `2554_5` and `2644` with approved plans that list `tests/test_who_edits.sh`. One gets both closing sections, the other `## Post-Review Changes` with several `### Change Request` entries. Both read `overlap`, with `PAIR:2554_5\|2644\|approved\|tests/test_who_edits.sh`. |
   | 2 | The same scan lines through `claims_overlap.parse` and `summarize` (what minimonitor shows): each task names the other, and neither is unknown. |
   | 3 | Still not approved, one subtest each: text changed before the notes, text added before them, another `##` section after them, text glued to the last approved line, changed file list (also when it is the last section), second file list inside the notes, never approved. Each asserts its exact state and reason. |
   | 4 | Approved again with notes present: a new closing section keeps the approval, text added inside the approved notes ends it. |
   | 5 | A closing heading inside fenced code of the approved plan: approved with real notes added; not approved when the plan is changed after that fence. |
   | 6 | A runtime entry: the claim stays unapproved (`runtime_proposed`), and its approved entries still give an `approved` pair. |
   | 7 | `clear`: a peer with only closing sections does not prevent it. A peer whose plan changed otherwise does (`peer_unapproved`). |
   | 8 | Nothing is granted: with notes added, `restamp` (verdict `NOTES`, and `FRESH` with a mismatching snapshot) returns not approved and leaves `approved_plan_digest` and `approved_at` as they were. The same holds for a plain `declare`. |
   | 9 | File list as the last section: every combination of approved ending (none, LF, two LF, CRLF) and separator before the notes (one, two and three LF, two CRLF) reads `declared` and approved, 16 subtests. Then a plain `declare` with the notes present, and it still reads approved. |
   | 10 | The same layout with a damaged record: `read_claim` reads `unreadable`, and `declare` and `add` refuse it with the same reason. |
   | 11 | `claims_for_path` rows read `approved`; `ait who-edits` takes its wording from that state. |
   | 12 | In `ProjectionEquivalenceTests`, over the plan corpus: the new function returns the approved text exactly when `plan_closed` holds, whenever the live plan starts with the approved bytes, and never returns text when it does not hold. Includes ticked checkboxes, CRLF plans, and blank lines before the heading that hold U+00A0, U+2028, U+0085, U+001C or U+3000. |

5. **Docs** (current state only; read `aitasks/metadata/doc_update_guide.md` first)
   - `aidocs/framework/file_claims.md`, "Reading": entries also read `approved` when the plan is the approved text followed only by closing sections, how the digest shows it, and that this never grants an approval. "Limits": other progress notes still end the approval, closing sections do not. Add both limits from "What we give up", the second with its recovery: run a plain `ait claims declare <id>` again, which keeps the approval.
   - `commands/claims.md`: closing notes and ticked checkboxes do not count as a change.
   - minimonitor `how-to.md` and `reference.md`: `?` returns when an approved plan is changed, not when the closing notes are added. Keep the text about `ait claims add`: arrows stay, and an empty mark becomes `?`.

6. **Shared file.** On 2026-12-28 t2554_5 has uncommitted edits in `aidocs/framework/file_claims.md`, in "Observed edits"; mine are in "Reading" and "Limits". Edit this file last, after a fresh `git status` and diff. If their edits are still uncommitted at commit time, commit only my hunks through a private index, then refresh the shared index entries for the paths I committed. Check with `git show` that the commit holds none of their lines and with `git diff` that their edits are still in the worktree. `lib/edit_observations.py` needs no change.

7. **Notes after landing**, with `./ait note`: t1343_6 and t1719 (closing sections no longer make a task `unknown`, other plan changes and runtime entries still do), and t2650 (this cause is fixed, so its measurements can check it).

Then Step 9 (Post-Implementation) for cleanup and archival. The work is on the current branch, so there is no merge.

## Verification

- `python3 -m unittest tests.test_file_claims tests.test_claims_overlap tests.test_minimonitor_claims_mark`
- **The regression test must fail before the fix:** run the new test file against a scratch export of `HEAD`'s `.aitask-scripts`. Tests 1, 2, 7 and 9 must fail there on their assertions, not on a missing import.
- `bash tests/test_claims_cli.sh`, `bash tests/test_claims_workflow.sh`, `bash tests/test_who_edits.sh`, and the Python tests of the question store that cover the `NOTES` verdict.
- Live and read-only: `ait claims scan` shows `PAIR:2554_5|2644|approved|tests/test_who_edits.sh` if both tasks still run, and t2457 and t2525_2 read `own_runtime_proposed`.
- `python3 check_links.py --build` in `website/`.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-28 13:43)
- **Requested by user:** (1) `plan_closed` can take a new section for sample code or prose: a heading between two nested code examples, and a heading indented by two spaces. Check the added text once more in `file_claims.py` with the existing fence and heading logic, without changing the shared rule. (2) Document the formatting cases in which an intact approval still reads `approval_unverified`.
- **Changes made:** Both were reproduced first. (1) `_adds_a_section` in `file_claims.py`, called by `_plan_view` after `closed_plan_approved_text`, ends the approval when the added text holds a first- or second-level heading outside a real fence that is not in `projection.CLOSING_HEADINGS`; up to three spaces of indentation count. Tests for five such sections, for five headings that are no new section (a genuine fenced one among them), and for notes that add a file to a list at the end of the plan. None of the 501 plans in `aiplans/` whose closing sections the rule accepts is newly rejected. (2) "Limits" of `file_claims.md` lists the cases.
- **Files affected:** `.aitask-scripts/lib/file_claims.py`, `tests/test_file_claims.py`, `aidocs/framework/file_claims.md`
- **Concern resolutions:** (1) fixed in `file_claims.py`; "Reading" of `file_claims.md` describes it. (2) fixed in "Limits" of `file_claims.md`. While checking (1), two kinds of new section turned up that are still not noticed: a heading underlined with `---` or `===`, and a heading between two lines that start with one-line code in three backticks. They need more Markdown parsing, which the request ruled out, and are documented in the same place.

### Change Request 2 (2026-12-28 15:06)
- **Requested by user:** A second file list in the closing notes, between two lines of inline code in three backticks, still passed as approved, and both tasks read `clear`. Correct the fence opener rule narrowly, add regressions for a normal requirement and for a second file list, and update the documented limitation.
- **Changes made:** Reproduced first. `_FENCE_RE` no longer takes a backtick line with a further backtick for a fence opener; none of the 777 plans in `aiplans/` reads differently. A comparison with `markdown-it` on 300000 random closing sections then showed one more way to hide a second list, a code block opened on a bullet's own line, so `_adds_a_section` now ends the approval for any second file-list heading, inside a fence too. After that, no second list passed in 84178 approved samples, and none of the 503 plans whose closing sections the rule accepts is newly rejected. Tests cover both regressions, the bullet case in a two-task scan, and samples that must stay approved.
- **Files affected:** `.aitask-scripts/lib/file_claims.py`, `tests/test_file_claims.py`, `aidocs/framework/file_claims.md`
- **Concern resolutions:** fixed in `file_claims.py`. "Limits" of `file_claims.md` no longer lists inline code. It lists what remains: underlined headings, other headings after a code block in a list item or quote that opens on the bullet's line or is never closed, and the new rejection of a quoted file-list heading.

### Change Request 3 (2026-12-28 16:00)
- **Requested by user:** The corrected fence opener can expose a file that an old declaration left out, which then reads `invalid_record:entry_missing` with an unchanged plan. Document the recovery only: no legacy parsing, migration, new fields or weaker checks, and no automatic approval of the file.
- **Changes made:** Reproduced with a declaration written by the code before this task, for a plan whose file list is its last section: `declare` and `add` refuse it. Rewriting the line, a plain `declare` and a normal approval restore both files, and the runtime entry stays `proposed`. "Limits" of `file_claims.md` describes these steps.
- **Files affected:** `aidocs/framework/file_claims.md`
- **Concern resolutions:** fixed in "Limits" of `file_claims.md`.

## Final Implementation Notes
- **Actual work done:** A file claim keeps its approval when the plan is the approved plan, ticked checkboxes aside, followed only by the workflow's closing sections. `closed_plan_approved_text` in `projection.py` finds the approved text again from the digest in the claim record, and `plan_closed` decides. `_plan_view` in `file_claims.py` is the one view of a record against its plan for `read_claim` and `_damage`, and also handles a file list that ends the plan. Records written before the change work without migration. Nothing grants or renews an approval because of it.
- **Deviations from plan:** Three additions from the review rounds. `_adds_a_section` checks the added text again, because `plan_closed` can take a new section for sample code or prose. `_FENCE_RE` no longer takes a line that starts with inline code in three backticks for a fence opener. A second file-list heading in the added text ends the approval even inside a fence. Test 9 kept its 16 combinations with no ending, LF, two LF and CRLF. The live pair of 2554_5 and 2644 could not be checked at the end, because both tasks had left the scan.
- **Files added during implementation:** None
- **Issues encountered:** One deliberate breakage of the list comparison in `_plan_view` passed the first tests; a case for it was added. Comparing the check with `markdown-it` on random closing sections found a way to hide a second file list that no hand-written case had shown.
- **Key decisions:** No new record field and no second list of headings. The versioned `plan-closing-notes/v1` rule and the archival decision that uses it did not change; the stricter check belongs to claims only. The formatting cases that remain are documented in "Limits" of `aidocs/framework/file_claims.md`, with the recovery for each `stale` or `invalid_record` case.
- **Documentation review:** `aidocs/framework/file_claims.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok; the finding is that the page sets no depth level, left as it is because aidocs pages do not normally carry one. `website/content/docs/commands/claims.md`, `website/content/docs/tuis/minimonitor/how-to.md` and `website/content/docs/tuis/minimonitor/reference.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_questions/projection.py:234 — plan_closed ends a fence at any fence marker and sees no heading indented by one to three spaces, so a new plan section after the closing notes can pass as closing notes and the archival check accepts the plan (verdict NOTES)`
