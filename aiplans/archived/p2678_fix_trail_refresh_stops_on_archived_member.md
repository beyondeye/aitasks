---
Task: t2678_fix_trail_refresh_stops_on_archived_member.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2678 — A trail refresh continues when a stored member is archived

## Context

`/aitask-trail --refresh` on a `task` or `ad_hoc` trail replays the stored `generation.inputs`
with `aitask_trail_gather.sh snapshot --scope task <ids>`. The gatherer looks ids up among active
tasks only, so one archived member gives `ERROR:unknown_task` and no snapshot. Agents work around it
by dropping the archived ids by hand, each in a different way: some trails keep the finished entries,
others lose them.

Checked on 2026-12-30 over the 25 live trails:

- 12 `ad_hoc` trails have archived members. All are `Done`; one also has `archived_reason: obsolete`.
- One stored member exists nowhere: `t835_6` in `trail-website-docs-backlog` (merged into t2499, deleted).
- Topic scopes already work with an archived root while the topic has an active member. They fail the
  same way when nothing in a topic is active any more.

**Constraints that shape the fix** (each reproduced in a throwaway fixture):

- `drift` recomputes an archived input as `exists: false`. An archived ref in `generation.inputs` would
  make the refreshed trail STALE at once, for good. So finished members stay as wave entries but leave
  the inputs and the digest.
- `drift` is not proof of deletion. With a corrupt archive bundle it reports `task_deleted`, and a trail
  written without that member then passes as `CURRENT`.
- One task file with an invalid UTF-8 byte crashes every `drift` and `snapshot` with a traceback.
- A topic root is a key, not only a member. With root 600 deleted and 601 still active in its topic,
  `drift` reports 600 as `task_deleted` while the topic still has work.
- An active member can leave its topic without being touched. Child 600_1 inherits anchor 500 from its
  parent 600; once 600 is archived, 600_1 counts as topic 600, and topic 500 looks empty.
- The topics of a hand-picked trail only describe its members. Widening one with `multi_topic` over those
  topics pulls in tasks that the user left out.
- `drift` flags every live task of a `scope.topics` topic that the trail does not hold. So adding only 701 of
  topic 700 and listing 700 gives a trail that is STALE at once, and `lite` has no exclusions to prevent
  it. Hand-picked trails already avoid this by hand: some keep `scope.topics` narrower than their members'
  topics, or empty.
- Leaving out an active member does not last: a `depends` edge makes `drift` flag it, and a parent in a
  task scope pulls its child back in.
- Topic scope and task scope select different children. Parent 500 with a child anchored to topic 900: the
  topic holds only 500, a task scope holds both. A trail that changes from one to the other would gain that
  child silently at the next refresh.
- An added task can expose the next one. With 701 verifying 500 and 702 depending on 701, the draft with 701
  is STALE because of 702, although nothing in the repository changed.
- No active member does not mean nothing to do. An archived last member can have an active verifier,
  which `drift` reports as `new_related_task`.

**Outcome.** The refresh continues, each finished member is reported with what became of it, no active
member is lost, and the skill has one rule for each case. `snapshot` keeps
answering `unknown_task` for ids it cannot find.

## Design: a `replay` verb

```
aitask_trail_gather.sh replay --trail <path-or-art:handle>
                       [--add <ids>] [--add-topics <roots>]
```

The gatherer reads the stored trail and works out the membership. The skill no longer builds id lists,
neither for the replay nor for a widening, so all of this can be tested. `replay` prints the normal
`snapshot` protocol over the live members, plus these lines:

| Line | Meaning |
|---|---|
| `ARCHIVED:<ref>\|<landed\|dropped\|folded\|not_done>\|<status>\|<detail or ->` | stored member, found in the archive |
| `DELETED:<ref>` | stored member, confirmed absent from the active tree and the archive |
| `LEFT_TOPIC:<ref>\|<its topic now>` | stored member, still active, no longer in a topic this trail follows |
| `CHILD_JOINED:<ref>\|<parent ref>` | member only because its parent is one: not stored, not named in `--add`, not in a followed or added topic |

**Membership**

- `task` / `ad_hoc`: the stored task inputs that are active, with active children of a parent, as today.
- `topic` / `multi_topic`: every live member of every `scope.topics` root (roots are never filtered),
  **plus every stored active input outside those topics**. The latter stay members by default and are
  disclosed with `LEFT_TOPIC:`.
- `--add`: single tasks the user confirmed (a parent brings its active children). Their topics are **not**
  added to the followed topics.
- `--add-topics`: a whole new local topic, with all its live members.
- **Children follow the resulting scope.** When the `SCOPE:` kind is `task`, the active children of *every*
  member are included in this run, also of members that came from a topic. So the next replay gives the same
  members, and `CHILD_JOINED:` names the ones that nobody chose.

**`SCOPE:` line**

- Kind: `topic` / `multi_topic` only for a topic trail without `--add`, otherwise `task`. A hand-picked
  selection never turns into whole topics.
- Topics: the stored `scope.topics` plus `--add-topics`, not recomputed from the members. This is the list
  of topics that `drift` watches. So a partial addition stays `CURRENT`, at `lite` too, and a trail whose
  author narrowed that list keeps it.

**Finished members.** Every stored *task input* with no active task, for all scope kinds. After the refresh
it is no longer an input, so it is reported once.

- `folded`: `folded_into` or status `Folded`; detail = target ref
- `not_done`: status is not `Done`, or the archived file does not parse
- `dropped`: `archived_reason` set; detail = the reason
- `landed`: everything else. Same definition as `aidocs/framework/task_relations.md`; first match wins

**Checked absence.** `ERROR:member_unverifiable:<ref>`, alone and with a diagnostic on stderr, when the
archive could not be read, or an active file for the id exists but cannot be read, decoded or parsed. A
board-only stub counts as absent, as everywhere else in this module. `drift` uses the same check, so it
gives this error instead of a false `task_deleted`. Its callers already treat any `ERROR:` as "unknown".

**Owner.** The stored `owner`, with an archived one accepted, under the existing owner rule.

Nothing active left is a normal answer: the lines above and no `MEMBER:`.

`snapshot` keeps its arguments, output and errors.

## Implementation steps

1. **`.aitask-scripts/lib/trail_gather.py`**
   - `_load_row`: also catch `UnicodeDecodeError`. Such a file is absent from the universe, like a
     malformed one, with one stderr warning per file.
   - Add `_missing_member(tree, bare)`: active-file check with `checked_glob`, then
     `find_archived_markdown_by_id(errors=…)`. It returns the archived metadata, "absent" or
     "unverifiable". Add `_archived_outcome(meta, project)`.
   - `drift`: `_existence_reason` uses `_missing_member`; "unverifiable" stages the error, emitted alone.
   - Move the body of `cmd_snapshot` into a shared core that takes a function computing the members of one
     scan, plus the owner options. `cmd_snapshot` keeps today's behaviour.
   - In `scan()`, return ids without an active task as data. After the stable scan is accepted, resolve them
     once, next to the owner rule: `snapshot` → `unknown_task`, `replay` → a line or
     `member_unverifiable`. Errors stay staged together, as today.
   - `cmd_replay`: load with `_load_stored_trail`, take the refs from `_classify_stored_inputs`, apply the
     membership rules above, call the core. An empty id list is valid here.
   - Print the new lines sorted by ref, between `MEMBER_EXT:` and `INPUT:`. They never reach
     `build_input_records` or the digest.
   - Update the module docstring: verb, lines, order, error vocabulary, why finished members are no inputs.
2. **`.aitask-scripts/aitask_trail_gather.sh`**: add `replay` to the verbs that resolve an `art:` handle,
   and to the usage comment.
3. **`.claude/skills/aitask-trail/SKILL.md.j2`**
   - Pinned contract: the `replay` verb, its options and lines, the outcomes and the new errors.
   - Step 3.3: run `replay --trail <tmpfile>` on the file loaded in step 1. This replaces the owner and
     "Id list by `scope.kind`" instructions. Any `ERROR:` stops the refresh.
   - Rules per line, replacing the "move to a landed presentation" bullet:
     - `landed`: the entry **stays in its wave and position**. Set `snapshot.status` from the line and keep
       the other stored snapshot fields.
     - Landed entries from earlier versions are no longer inputs and carry over unchanged.
     - `dropped`, `folded`, `not_done`, `DELETED:`: not landed. Say what happened, and propose removing the
       entry or replacing it with the task that took over the work.
     - `LEFT_TOPIC:`: the task stays a member. Say in the summary that it is still open but its topic
       changed, and offer to follow the new topic too (`--add-topics`). Do not offer to remove it.
   - **Every confirmed addition is one more `replay`** of the same file, with all confirmed `--add` and
     `--add-topics` ids together. The last run is the one to author from.
   - A new topic is added whole or not at all. If the user wants only some of its tasks, pass those with
     `--add`, and say that later tasks in that topic will not be reported unless one is linked to a member.
   - `CHILD_JOINED:`: name these children, with their parent, in the proposal that the user confirms.
   - Copy `scope.topics` from the `SCOPE:` line, except for a topic that the user stops following (below).
   - `SCOPE:task` for a trail that was a topic trail, or was widened → `scope.kind: "ad_hoc"` with a
     `selection_note`, as in 2c.
   - Related work comes before any decision to stop: evaluate the `new_related_task` reasons (and the
     `--deep` sweep) also when there is no `MEMBER:` line. Still none after that → every member is finished.
     Tell the user and write nothing (the schema needs at least one input).
   - Step 4 summary: finished members by outcome; deleted, moved and joined ones by name.
   - Step 5, draft validation. The refresh gets its own rule for `STALE` instead of the create rule in 2e.3,
     and never goes back to `snapshot`:
     - Run `replay` again with all additions confirmed so far. New related tasks go through the proposal of
       step 3; any other reason means that the repository changed, so update the affected parts. Both can
       apply at once.
     - **Whatever the reason, a proposal that changed after the user confirmed it goes back through the step 4
       summary and confirmation**, with the choices made so far kept. Then validate the new draft.
     - The user declines a related task:
       - `--deep`, any scope kind: record it as an exclusion.
       - `lite`, any scope kind: explain that a `lite` trail cannot record the refusal, and offer to add the
         task, to refresh with `--deep`, or to stop without writing.
       - One more choice, only for `lite` **and** a hand-picked trail: stop following the task's topic. Offer it
         only after a trial on the scratch draft: leave the topic out of `scope.topics` and check that `drift`
         no longer names the task. The reason shown cannot tell, because `drift` prints one reason per task and
         the topic hides a `depends`, `verifies` or mitigation link. A topic trail never drops its own topic.
     - Write only a version for which `drift` says `CURRENT`.
   - Authoring rules: `inputs` holds `INPUT:` refs only.
4. **Goldens**: regenerate the three `tests/golden/skills/aitask-trail/SKILL-*-claude.md`, following
   "Regenerate goldens" in `aidocs/framework/skill_authoring_conventions.md`.
5. **Tests**
   - `tests/test_trail_gather.py`, new class `ReplayTests`. A helper authors the
     refreshed document from the replay output, with landed entries kept. Every case that yields a document
     also passes it through `drift`, which must say `CURRENT` (except the drafts named `STALE` below), and through a second `replay`, which must give
     the same members:
     - archived member, `ad_hoc` and `task`: members and digest equal a snapshot of the active ids
     - one case per outcome, an unparseable archived file, a member found only in a bundle
     - **unverifiable**: corrupt bundle, malformed frontmatter, invalid UTF-8 byte, unreadable active file.
       `drift` and `replay` both give only `ERROR:member_unverifiable`
     - an invalid byte in a task outside the trail: both verbs still answer, with a warning on stderr
     - board-only stub next to an archived copy → `ARCHIVED:`
     - confirmed deleted → `DELETED:`, and the rest continues; `drift` still says `task_deleted`
     - **deleted topic root with a live member**: 601 is a member, 600 is `DELETED:`. Same in a
       `multi_topic` trail with a live, a deleted-root and an empty topic: no live group is lost
     - **inherited anchor**: 600 anchored to 500 is archived; 600_1 stays a member with
       `LEFT_TOPIC:…#600_1|…#600`, 600 is `ARCHIVED:`. Also with 600_1 depending
       on a member, and with `--add-topics 600`
     - **partial selection**: `ad_hoc` trail with only 601 of topic 600, plus `--add-topics 700`: 600 and 602
       are not pulled in, and the stored topics stay as they were. The same with a stored topic of another
       project, and with an empty `scope.topics`
     - **partial addition**: `--add 701` of topic 700, on an `ad_hoc` and on a topic trail: 700 is not in
       `SCOPE:`, the `lite` document is `CURRENT`. Control: with 700 listed it is `STALE`
     - **cross-topic child**: 500 with child 500_1 anchored to 900. A topic trail with `--add 700`, and an
       `ad_hoc` trail with `--add-topics 500`: 500_1 is a member at once, with `CHILD_JOINED:`. A topic trail
       without `--add` does not pull it in
     - **two hops**: 701 verifies 500, 702 depends on 701. `--add 701` gives a draft that `drift` calls `STALE`
       with only `new_related_task` for 702; `--add 701,702` gives `CURRENT`. A `--deep` document with 702
       excluded is `CURRENT` too
     - an `ad_hoc` document that stops following a topic: `CURRENT`, same members at the next replay. Control:
       701 anchored to 700 and depending on member 500 is still flagged after 700 is left out
     - **declined task on a topic trail**: active 500, landed entry 501, outside task 701 verifying 501. The
       `lite` topic document is `STALE` for 701; with `--add 701`, or `--deep` with 701 excluded, it is `CURRENT`
     - topic trail with `--add` → `SCOPE:task`; `--add` of an archived or missing id → error
     - **last member archived with an active verifier**: `drift` gives `new_related_task`, `replay` gives no
       error, and `replay --add` gives a valid document
     - **all members deleted**: exit 0, `DELETED:` lines, no `MEMBER:`
     - owner archived, deleted, foreign, and unverifiable; a member of another project; archived parent with
       an active child
     - round trip: refreshed trail with the landed entry outside the inputs is `CURRENT`. Control: the
       same trail with the archived ref in the inputs is `STALE`
   - `snapshot` on an archived or missing id is still `unknown_task`. The `art:` handle works through the
     wrapper.
   - Correct the `entry_only_member_trail` docstring.
   - `tests/test_trail_skill_contract.sh` and `tests/test_skill_render_aitask_trail.sh`: replace the pins for
     the removed id-list and owner text. Pin `replay --trail`, "stays in its wave", the `LEFT_TOPIC:`
     rule, one more `replay` per confirmed addition, the whole-topic rule, related work
     before the nothing-left stop, the refresh
     rule for a `STALE` draft, the `lite` choices for every scope kind, the trial before the stop-following offer, and the repeated confirmation. Check
     that create (2b) does not use `replay`.
6. **Docs**
   - `aidocs/implementation_trail_design.md`: §8.2 (`member_unverifiable`), §8.3 (replay, finished members stay as
     entries and leave the inputs, and why; members that left their topic) and the "Member task archived/deleted/folded" row.
   - `website/content/docs/skills/aitask-trail.md`: two or three sentences in the refresh paragraph.

### Post-phase (risk mitigations)

1. [refresh_trial] After the skill text is final, give two fresh agents the rendered refresh flow:
   `trail-docs-improvement` at `lite` (13 landed members, many new tasks in its topics) and
   `trail-website-docs-backlog` at `--deep` (landed, dropped and deleted members, one new verifier).
   - Each works through Step 3 **up to and including step 5** (draft validation), and stops before step 6. The
     draft JSON goes to the scratchpad only. No `aitask_artifact.sh create` / `update`, no change to any task.
   - I give fixed answers for the user's decisions: decline all new related tasks, accept the removal or
     replacement proposed for tasks that did not land, accept to stop following a topic when it is offered,
     confirm the step 4 summary each time.
   - Check for each draft: landed entries kept in place, no archived ref in `inputs`, the dropped and
     deleted members named, schema valid, `drift` on the draft is `CURRENT`.
   - If an agent goes wrong because of the wording, fix the text, regenerate the goldens and repeat that
     trial on the new text.

## Not in this task

- Entries that earlier refreshes already dropped are not restored.
- **Removing an active member** during a refresh. Neither `drift` nor the next replay would respect it today.

## Files to change

- `.aitask-scripts/lib/trail_gather.py`
- `.aitask-scripts/aitask_trail_gather.sh`
- `.claude/skills/aitask-trail/SKILL.md.j2`
- `tests/golden/skills/aitask-trail/SKILL-default-claude.md`
- `tests/golden/skills/aitask-trail/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-trail/SKILL-remote-claude.md`
- `tests/test_trail_gather.py`
- `tests/test_trail_skill_contract.sh`
- `tests/test_skill_render_aitask_trail.sh`
- `aidocs/implementation_trail_design.md`
- `website/content/docs/skills/aitask-trail.md`

## Verification

- `python -m pytest tests/test_trail_gather.py tests/test_implementation_trail_design.py` (venv Python),
  then the other `tests/test_trail*.py`, `tests/test_roadmap_*.py`, `tests/test_board_bytrail_view.py`,
  `tests/test_board_trail_view.py` and `tests/test_sitrep_tui_trails*.py`.
- `bash tests/test_trail_skill_contract.sh`, `bash tests/test_skill_render_aitask_trail.sh`,
  `bash tests/test_trail_command.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.
- `shellcheck .aitask-scripts/aitask_trail_gather.sh`; `python3 check_links.py --build` in `website/`.
- Real data, read-only: `replay` on all 25 trails. None gives an `ERROR:`, and only `t835_6` is `DELETED:`.
  For trails without archived members, the output equals today's `snapshot` with the stored scope and owner,
  apart from the topics on the `SCOPE:` line.
  `drift` gives the same answer as before the change on all 25.
- Then **Step 9 (Post-Implementation)** of the task workflow: gates, cleanup and archival. The work is on
  the current branch, so there is nothing to merge.

## Risk

### Code-health risk: low
- `drift` is shared with the board, `ait trails` and sitrep: an unreadable archive or task file now gives an error where it gave `task_deleted` or crashed. Checked in Verification by the before/after comparison on the 25 live trails and the existing consumer tests · severity: low · → mitigation: none

### Goal-achievement risk: low
- What to do with each finished entry, and related work before stopping, is skill wording: tests pin that the rules are there, not that agents apply them the same way · severity: low (residual — addressed by inline post-phase refresh_trial) · → mitigation: inline post-phase refresh_trial

### Planned mitigations
- timing: post-phase | name: refresh_trial | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — skill wording applied inconsistently | desc: Two fresh agents follow the final refresh text on two real trails, including draft validation, stopping before the write, and their drafts are checked

## Post-Review Changes

### Change Request 1 (2026-12-31)
- **Requested by user:** the stop for an empty membership came before the `--deep` sweep; falsey frontmatter (`[]`, `null`, …) of an active file was reported as deleted; `ARCHIVED:` lines were not sorted by ref; no test kept a landed entry between two open ones.
- **Changes made:** the stop moved below both halves of the sweep, with an order check in the contract test; the checked lookup uses `require_mapping=True` and also refuses an empty block (`{}`, comments only); the lines keep the sorted traversal; three new gatherer tests.
- **Files affected:** `trail_gather.py`, `SKILL.md.j2` and goldens, `test_trail_gather.py`, `test_trail_skill_contract.sh`.

### Change Request 2 (2026-12-31)
- **Requested by user:** an archived follow-up found by the sweep was proposed as an addition, which `replay --add` refuses; both trials had to be repeated on the final text.
- **Changes made:** the sweep result is split into active (proposed) and archived (named in the summary, never added). Both trials repeated with fresh agents on the frozen text.
- **Files affected:** `SKILL.md.j2` and goldens, both test files, `aidocs/implementation_trail_design.md`.
- **Concern resolutions:** fixed in the design document §8.3 (archived follow-ups); the site page needed no change.

### Change Request 3 (2026-12-31)
- **Requested by user:** advisory note to t2470 about verifiers that exist only in archive bundles.
- **Changes made:** note sent. No code change.

### Change Request 4 (2026-12-31)
- **Requested by user:** `_gather` loads each task tree once more than needed (later cleanup).
- **Changes made:** confirmed, older than this task, also in `cmd_drift`. Follow-up task t2697 created. No code change.

## Final Implementation Notes
- **Actual work done:** As planned: `replay` verb, checked absence (`member_unverifiable`) in `drift` and `replay`, undecodable task files skipped with one warning, new refresh rules in the skill, tests and docs.
- **Deviations from plan:** An empty frontmatter block is unverifiable too, not a board stub. The skill also says what the offer to stop following a topic costs, and separates archived follow-ups from additions. Both came from the review and the trials.
- **Files added during implementation:** None
- **Issues encountered:** The first `lite` trial proposed the same declined tasks twice and did not know what the topic offer costs; the wording was corrected and the trial repeated. The contract test reads the goldens, so a check of the skill text by mutation must regenerate them first.
- **Key decisions:** Finished members never enter `generation.inputs`, because `drift` recomputes an archived input as absent. `scope.topics` is carried over, not recomputed. An active member is never offered for removal.
- **Verification:** 281 gatherer and design-document tests, 546 contract checks. The trail, roadmap, board and sitrep suites (1406 tests) passed after change request 1; later changes touched only skill text, tests and docs. `drift` gives the same answer as before on all 25 live trails, and `replay` gives no error. Final trials: docs-improvement (`lite`): 13 landed members in place, draft valid and `CURRENT` after one topic offer. website-docs-backlog (`--deep`): 7 landed in place, t1535 (dropped) and t835_6 (deleted) named and removed, draft valid and `CURRENT`. The `--deep` path after a `STALE` draft was not exercised.
- **Trial observations, not changed:** the refresh text has no rule for `DRIFT:other`, for old observations whose subject has landed, or for grouping a long list of related tasks. The agents handled each sensibly.
- **Documentation review:** `website/content/docs/skills/aitask-trail.md`: level=ok, prose=1 finding, reader=not-run(not-beginner), claims=ok. `aidocs/implementation_trail_design.md`: level=ok, prose=1 finding, reader=not-run(untagged), claims=ok. Both findings (em dashes, contrast phrases, bold) are about older text that this task did not write; left as it is.
- **Upstream defects identified:**
  - `.claude/skills/aitask-trail/SKILL.md.j2:482 — Create flow copies every topic of the SCOPE line, so a new lite trail of hand-picked tasks that cover a topic only partly is STALE at once; authors narrow scope.topics by hand` (owned by t1793, note sent; needs no new task)
  - `.claude/skills/aitask-trail/SKILL.md.j2:799 — Deep follow-up sweep reads loose task files only and misses tasks packed in archive bundles` (owned by t2470, note sent; needs no new task)
