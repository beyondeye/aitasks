---
Task: t2584_4_frozen_agent_workflow_user_docs.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Sibling Tasks: aitasks/t2584/t2584_5_manual_verification_sitrep_guided_frozen_agent_workflow.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_1_frozen_processing_status_core.md, aiplans/archived/p2584/p2584_2_sitrep_tui_frozen_tab_and_agent_details.md, aiplans/archived/p2584/p2584_3_frozen_drop_surfaces_processing_line.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-28 13:00
---

# t2584_4 — User docs for the guided frozen-agent workflow

## Context

t2584_2 added a **Frozen** tab and frozen-agent details to the sitrep TUI, with
independent statuses, one Next action and a guided drop. t2584_3 added a
processing line to every drop dialog. The website documents none of it, and some
pages now say things that are false, for example "The sitrep TUI never drops
anything itself" and "a **Sitrep** line saying whether it is safe to drop".

Outcome: a reader can take one frozen agent from finding it to dropping it, and
no page contradicts the shipped behaviour or reads "eligible" as "finished".

## Verified against the current code (2026-12-27, tree rechecked 2026-12-28)

**The gate is not clear.** t2525_2 (priority questions, `>i`) is in progress in a
live session, waiting for its review. It has uncommitted edits in four of this
task's pages: `skills/aitask-sitrep.md`, `tuis/sitrep/how-to.md`,
`tuis/sitrep/reference.md` and `workflows/sitrep.md`. It rewrites the same
approval paragraphs, and changes code this task documents. See step 0.

Differences from the earlier plan:

- **The sitrep TUI now drops too.** `k` on the Frozen tab or an agent's details,
  or Enter on a "Ready to drop" Next row, but only for an agent that is eligible
  and finished. Unfinished agents are discarded from the monitors or
  `ait frozenagent`.
- **Three more pages are stale**, so they join the scope: `tuis/sitrep/_index.md`
  ("The last tab lists the work directions"), `skills/aitask-sitrep.md` (where
  `t` and `v` are pressed) and `workflows/freeze-and-restore-agents.md` (says to
  type `>a` to check the output first).
- **`workflows/sitrep.md` has two stale places**, not one: the `h` paragraph and
  the "type `>a` yourself" step of "Review a frozen agent before dropping it".
- **The `F` dialog** also shows the processing line, in a row's `Enter` details.
- **"Eligible" has two causes** (`_drop`): a harvest receipt covers the output,
  or there is no saved text (`eligible_no_text`), because the output is empty or
  missing. The `drop ok` badge covers the same two (`derive`: no text →
  `NOTHING`). A missing output is eligible while its review is unavailable and
  its processing unknown. Neither cause means processed or preserved.
- **The steps are not a fixed sequence.** The approved review batch closes the
  linked triage items itself, so what follows can be Harvest, Triage, Inspect,
  Decide or Ready to drop (`_next`).
- **Only `v`, `t`, `r` and `k` stay live with a suffix** in a frozen view
  (`FROZEN_VIEW_ACTIONS`). The other keys there are shown or hidden.
- **`>a` writes before its proposal.** `focus harvest` runs first and can add
  linked triage or review items, so "nothing is written until you say yes" holds
  only for the proposed batch. Three existing sentences promise more than that:
  `sitrep/how-to.md` (request keys), `workflows/sitrep.md` (review, step 2) and
  `skills/aitask-sitrep.md` (requests from the TUI).
- **Existing blanket visibility claims become false.** With a frozen agent
  selected, `v` and `t` stay live and read `(offline)`, also outside tmux, and
  `r` reads `(running)`. The other request keys and `A` keep today's rule. The
  sentences to qualify (line numbers before editing):
  - `sitrep/_index.md:40`: request keys hidden outside tmux.
  - `sitrep/how-to.md:43` (`r` greyed out), `:83` (request keys only while the
    agent runs), `:120` (request keys hidden when its state is unknown).
  - `sitrep/reference.md:16-19` (the general rule), `:33` (`r` greyed out),
    `:52-54` (`t` hidden while `todo.md` cannot be read; all request keys hidden
    outside tmux), `:289` (request keys appear only once the agent runs), `:444`
    (`v` appears only on a linked item) and `:649-650` (outside tmux).
- **Resuming needs saved progress** (`_review`): `partial` requires progress on a
  present output. Without it Next is Start the review; Review again appears only
  after a finished review whose output or freeze has changed.
- **The reviewing agent names only `h` in the monitors and `k` in the viewer**
  (`aitask-sitrep/SKILL.md.j2`, the verdict step), not the TUI's `k`.

## Files to change

- `website/content/docs/tuis/sitrep/how-to.md`
- `website/content/docs/tuis/sitrep/reference.md`
- `website/content/docs/tuis/sitrep/_index.md`
- `website/content/docs/workflows/sitrep.md`
- `website/content/docs/workflows/freeze-and-restore-agents.md`
- `website/content/docs/skills/aitask-sitrep.md`
- `website/content/docs/tuis/frozenagent/how-to.md`
- `website/content/docs/tuis/frozenagent/reference.md`
- `website/content/docs/tuis/monitor/reference.md`
- `website/content/docs/tuis/minimonitor/reference.md`

## Who owns what

Each fact is written once; the other pages link to it.

| Fact | Owner |
|---|---|
| The steps, start to end | `sitrep/how-to.md`, the new section |
| Statuses, Next actions, keys, `?` reasons | `sitrep/reference.md`, "The Frozen tab" |
| The processing line's texts in the drop dialogs | `frozenagent/reference.md`, "Drop confirmation" |

Wording comes from the code, not from the plans: `lib/frozen_processing.py`
(`UNKNOWN_TEXT`, `ELIGIBILITY_TEXT`, `NEXT_LABELS`, `_next`, `_finish`,
`drop_confirm_lines`), `sitrep_tui/sitrep_tui_frozen.py` (`body_fields`,
`link_rows`, `drop_refusal`), `sitrep_tui_actions.py` (`frozen_availability`,
`_drop_flow`) and `lib/frozen_drop_line.py`.

## Steps

0. **Ownership gate, before any edit.**
   - Run `git status --short` on the ten pages and on the code files named above,
     and `./ait who-edits` on each modified one. Do this again just before the
     first edit of each page.
   - If any of them has another session's edits, **edit none of the ten pages**.
     The overlap is inside the same paragraphs, so it cannot be split by hunk,
     and the free pages would link to sections that do not exist yet. Wait until
     t2525_2 is committed. If it has not landed when this plan is approved, stop
     with the plan saved, and pick the task again after it lands.
   - After it lands, re-read the four pages, `frozen_processing.py`, the sitrep
     TUI modules and the `>a` / `>i` sections of the skill. Line numbers in this
     plan are then out of date: find each sentence by its text.
   - Never stash, restore or rewrite another session's edits.
   - Text to reconcile with t2525_2 (as its uncommitted edits read now; use what
     lands):
     - **Approval:** three writes differ. A proposed batch waits for your yes.
       The harvest that `>a` runs first adds items without asking. Priority
       recommendations go into the list without asking and change no task. A
       priority you confirm is saved in the task and committed. Keep its
       exception and add the harvest next to it, in one statement per page.
     - **After a review:** `>a` ends by assessing the run's follow-up tasks. The
       priority questions it adds are **Tracked elsewhere**: they never block
       Finished or Ready to drop. Say so in the how-to and in the Tracked row of
       the reference.
     - **Keys:** `i` joins the request keys that stay hidden while the agent is
       not running. The Frozen exception covers only `v`, `t`, `r` and `k`.
     - **Shortcuts:** its text on saved shortcuts for `n`, `N` and `i` stays; add
       `sitrep_tui.frozen` and `k` around it.

1. **`sitrep/how-to.md`** (intermediate: prose and steps, no outcome tables).
   Add "How to Process a Frozen Agent End to End" after "How to Follow Work
   Directions":
   1. Find it: the **Frozen** tab lists every frozen agent of the repository,
      with its task. `f` finds by exact window name, record id or task; `F`
      clears.
   2. Open it with Enter and read Harvest, Review, Triage and Decisions, each
      with its own value, then `Drop` and `Processing`. Explain both eligible
      cases: the harvest covers the output, or there is no saved text to lose.
      Say that eligible means only that the drop is allowed. It does not mean
      that the output was reviewed, or that it is kept somewhere else.
   3. Do what **Next** says, with Enter or its key, then look at Next again. This
      is a loop, not a list of stages: after each step the agent is checked
      again, and Next can skip a step. The steps it can name:
      - **Review** (`v`): the request goes to the sitrep agent, which reads the
        output and shows one proposal. Answer it in the agent's pane. The review
        harvests the agent first, which can add a wrap-up question or a review
        case to the list without asking. Your yes covers the proposed batch:
        nothing in it is written or closed before that. **Not now** drops the
        batch and leaves the items the harvest added. The approved batch can
        also close the linked triage items, so Triage may never come up. A
        review that was declined or interrupted continues from its saved
        progress, when there is any for this output. Otherwise it starts over:
        Next then reads Start the review, or Review again when the output changed
        after a finished review. Follow what Next says.
      - **Triage** (`t`): only when a linked wrap-up question or review case is
        still open.
      - **Decide** or **Inspect**: opens the item. `a` asks the agent, `x`
        records the decision as the reason. Escape or a finished `x` returns to
        the same agent.
      - **Harvest** or **Refresh** (`r`): when no receipt covers the output, or
        the receipt cannot be read.
   4. Drop it when Next says **Ready to drop**: `k` or Enter here, `h` or `k` in
      the monitors, or `k` in the frozen-agent viewer. The monitors and the
      viewer also drop an unfinished agent, so read their processing line first.
   - Then two short paragraphs. What `?` means and how to recover. An empty
     output (nothing to harvest, can still be reviewed) versus a missing one
     (eligible, but it cannot be reviewed and its processing stays unknown, so
     the tab's `k` refuses; drop it from the monitors or the viewer).
   - Also: name the Frozen tab in "How to Show One Kind of Item" (Directions is
     no longer last), and link the new section from the `v` / `t` list. Limit
     "still asks you before it writes anything" to what the agent proposes, and
     name the harvest that `v` runs first.

2. **`sitrep/reference.md`** (advanced).
   - Main-list table, one visibility rule per group, never one for all keys:
     - `v`, `t`, `r`, `k` with an agent selected: always shown, with a suffix
       when they cannot run, and the key press says why. `v` / `t`: `offline`,
       `busy`, `checking`, `n/a`. `r`: only `running`. `k`: `dropping`,
       `checking`, `harvest first`, `not finished`, `n/a`.
     - `Enter`: shown when an agent row is highlighted.
     - `f`: shown as **Find agent**. `F`: shown as **Clear find**, only while a
       search is active.
     - `d` and `s`: hidden on the tab.
     - Outside the frozen views, `t`, `v` and `r` keep their own rules and `k`
       does not exist.
   - State the exception once, in the general rule at the top of "Keybindings":
     with a frozen agent selected, `v`, `t`, `r` and `k` stay shown and live, and
     a suffix says why one cannot run. Qualify the other sentences listed above
     in a few words and link there. Do the same in `how-to.md` and `_index.md`.
   - New "Frozen agent details" key table; "Find agent" and "Drop" rows in the
     dialogs table.
   - Shortcut scope: `sitrep_tui.frozen`; how a saved shortcut on `v` or `k` is
     settled (`k` is unbound, never moved; Enter on Next still drops).
   - Tabs: the Frozen row, its count, what `!` means, the `F` short label; fix
     "last" and the narrow-pane example after checking the real strip.
   - New "The Frozen tab" section: row lines, details fields, then three tables:
     statuses and their values, Next actions in order, and unknown reasons with
     their recovery. Plus the item groups (Linked by the harvest, Needs a
     decision, May belong to this agent, Tracked elsewhere), the 5-second check
     and `checking…`, and the drop's re-check of the output it showed.
   - Item details, **Frozen** line: replace "never drops anything itself" and
     link the tab. Requests table and prose: `t` and `v` also act on a frozen
     agent. Replace the "type `>a` yourself" sentence with the Frozen tab.

   - The statuses table gives both eligible texts, each with what it does not
     prove, and the case of a missing output: Drop eligible, Review unavailable,
     Processing unknown.

3. **`sitrep/_index.md`**: the tabs sentence, the list of things done in the TUI,
   and "What it never does" (it never drops an unfinished agent, and never
   without a confirmation).

4. **`workflows/sitrep.md`**: rewrite the `h` paragraph around the processing
   line (checking, both eligible cases versus finished, unknown). In the review
   section, start from the Frozen tab with `v`, keep `>a` as the typed form, and
   add the TUI's `k`, for a finished agent, as one more way to drop. In step 2,
   limit "nothing is written" to the proposed batch and say that declining keeps
   the items the harvest added.

5. **`workflows/freeze-and-restore-agents.md`** (drop step): align `drop ok` with
   the eligible wording. It means that the harvest covers the current output, or
   that there is no saved text (an empty output, or one whose file is gone). It
   does not say that the output was reviewed or is preserved. Fix the later
   "`drop ok` says only that the harvest has run", which is wrong for the second
   case. Point at the Frozen tab for a full review, and say that the confirm
   names what is still open.

6. **`skills/aitask-sitrep.md`**: `t` and `v` also come from the Frozen tab. The
   verdict step keeps naming only the routes the agent names. After it, a
   separate sentence says that the sitrep TUI's Frozen tab also drops a finished
   agent with `k`, as the interface's own route. Correct "Every write still waits
   for your confirmation": it covers proposed writes, not the harvest of `>a`.
   Check the skill for any other write it makes without asking, such as the Q&A
   log entry, before wording it.

7. **`frozenagent/`**:
   - `reference.md`: new "Drop confirmation" section with the line's texts:
     checking, the drop fact, the processing fact, Next, unknown. It is advisory:
     the buttons work before it fills in, and after 5 seconds it reads unknown.
     The focus starts on Cancel. Link from the `k` row.
   - `how-to.md`, "Drop a frozen record": read the line first, with a link to
     the sitrep how-to.

8. **`monitor/reference.md` and `minimonitor/reference.md`**: the `k` row (focus
   on Cancel, the line, plus the badge when the drop is eligible and nothing is
   unknown), the `h` dialog's line instead of `Sitrep:` "within 3 seconds", and
   the `Processing` field in the `F` details. Both link to "Drop confirmation".

9. **Claim check.** Compare every quoted string, key, order and timing in the
   changed text with the code named above.
   - Key visibility: against `check_action`, `frozen_availability` and
     `tests/test_sitrep_tui_frozen_tab.py` (`test_find`,
     `test_the_key_exists_only_in_a_frozen_view`,
     `test_the_item_details_still_hide_the_keys`,
     `test_nothing_is_offered_while_checking` and the unavailable-action cases);
     run that file.
   - Unchanged prose: sweep the three sitrep TUI pages, `workflows/sitrep.md` and
     `skills/aitask-sitrep.md` for `hidden`, `greyed`, `shown only`, `appear`,
     `only while the agent`, `outside tmux` and `The agent runs`. No remaining
     sentence may contradict the new key table. The offline cases in the test file
     are the reference.
   - Priority questions: against the landed `_attribute` and
     `priority-questions.md`.
   - Review: the approval boundary and the resume conditions, against the `>a`
     section of `aitask-sitrep/SKILL.md.j2` and `_review` / `_next`.
   - Eligibility: every passage with "eligible" or `drop ok` allows for the
     no-text case.
   - Drive the tab once in a scratch sample project (or through the test
     fixtures) to confirm that the strip, the rows and the details read as
     documented.

Follow `aidocs/framework/documentation_conventions.md` (current state only,
`relref` links) and `aitasks/metadata/doc_update_guide.md`.

## Out of scope

`website/static/imgs/aitasks_sitrep_tui_main_view.svg` predates the Frozen tab.
It has no screenshot marker, so it needs a new capture; I will offer that as a
follow-up task. The sitrep skill's own verdict text does not change here.

## Verification

- `cd website && python3 check_links.py --build` (mandatory), then
  `hugo build --gc --minify --destination <scratch dir>`.
- `python3 check_link_relevance.py`: offered, because links are added.
- `python3 check_screenshots.py`, since pages with images change.
- `grep -rn 'safe to drop' website/content/docs` finds nothing, and neither do
  `never drops anything itself` and `The last tab lists the work directions`.
- No test reads these pages, so the claim check in step 9 is what guards their
  accuracy.
- Directly before the commit, run `git diff HEAD -- <the ten pages>`. It must hold
  only this task's hunks. Plain `git diff` is not enough: it hides staged changes,
  while `git commit -- <paths>` commits the whole working-tree content of each
  path, staged or not. If there is a foreign hunk, stop and wait for its owner.
- Commit those pages by path (`git commit -- <paths>`), never the index. Then
  check with `git show` that the commit holds the same hunks.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Step 9 (Post-Implementation)

Work is on the current branch, so there is nothing to merge. Commit
`documentation: Document the guided frozen-agent workflow (t2584_4)`, then run
the gates and archive through the shared workflow's Step 9.

## Post-Review Changes

### Change Request 1 (2026-12-28 16:40)
- **Requested by user:** six review concerns about wrong or incomplete claims in the new text.
- **Changes made:** all six were checked against the code, confirmed and fixed. One related gap was fixed too: "Needs a decision" also holds items whose state is unknown.
- **Files affected:** `tuis/sitrep/how-to.md`, `tuis/sitrep/reference.md`, `tuis/frozenagent/reference.md`, `workflows/sitrep.md`
- **Concern resolutions:**
  - Retention: fixed in the sitrep how-to. A confirmed restore or re-pick deletes the output too; links the viewer's guidance on copying it out.
  - Next-step order: fixed in the sitrep reference. Inspect is split into linked items (before Decide) and session items (after it), as in `_next`; Triage needs an item that is still the harvest's own.
  - Finished rule: fixed. The full rule of `_finish` is in the sitrep reference under "When an agent is finished"; the how-to, workflow and frozenagent summaries agree with it.
  - Dialog staleness: fixed in "Drop confirmation". The state is read once and does not follow later changes.
  - Unknown reasons: fixed. The sitrep table gained the registry, instance-changed, failed-check and sitrep-session reasons; the two dialog-only ones (timeout, no record id) are under "Drop confirmation".
  - `checking` row: fixed. Another word may take its place once the check ends.

### Change Request 2 (2026-12-28 16:55)
- **Requested by user:** two concerns about guarantees that were too broad in the sitrep reference.
- **Changes made:** both were checked against the code, confirmed and fixed. The general sentence "Every key re-checks the item first" was narrowed for the same reason.
- **Files affected:** `tuis/sitrep/reference.md`
- **Concern resolutions:**
  - Drop re-check: fixed. It names the five facts `drop_facts` compares and says that a changed task title or status does not stop the drop.
  - `v` / `t` re-checks: fixed. A table separates `v` on an item's details, `v` on a frozen agent and `t` on a frozen agent.

### Change Request 3 (2026-12-28 17:05)
- **Requested by user:** one concern about the wording for a target that changes before a retried Enter.
- **Changes made:** checked against `agent_request_delivery.py` and its tests, confirmed and fixed.
- **Files affected:** `tuis/sitrep/reference.md`
- **Concern resolutions:**
  - Retry after an earlier Enter: fixed. The column is "What stops the request", the text says no further Enter is pressed, and the `unknown` result sends the reader to the agent's conversation first.

## Final Implementation Notes
- **Actual work done:** all ten pages were edited as planned. Eight are committed: the sitrep overview, how-to and reference, the frozenagent how-to and reference, the sitrep and freeze-and-restore workflows, and the aitask-sitrep skill page.
- **Still open:** `tuis/monitor/reference.md` and `tuis/minimonitor/reference.md` are edited but not committed, because t2651 has uncommitted edits in both. This task's part is: the `k` row, the frozen-agent sentence under "Harvest (h)" and the `Enter` row of the `F` dialog in the monitor page, and the `k` row in the minimonitor page. Each links to "Drop confirmation". Once t2651 has landed, check whether its commit already took these lines along; commit what is left, then finish the task. `review_approved` is deliberately not recorded yet, so that a resumed session does not archive the task without them.
- **Deviations from plan:** the skill page lists every write the sitrep agent makes without asking (`>a` harvest, `>w`, `>ns`, the Q&A log, priority recommendations), because the old sentence was wrong for more than the harvest.
- **Files added during implementation:** None
- **Issues encountered:** three review rounds found guarantees that were wider than the code. See "Post-Review Changes".
- **Key decisions:** the full "finished" rule is in the sitrep reference only; other pages summarise and link. The two unknown reasons that only a dialog shows are in the frozenagent reference.
- **Documentation review:** the eight committed pages: level=ok, prose=ok, claims=ok, reader=not-run(not-beginner), no unresolved findings. The two monitor pages had the same results before t2651 changed them, and need a new review before their commit.
- **Upstream defects identified:** None
- **Notes for sibling tasks:** a "nothing happens when X changed" sentence must name exactly what the code compares (`drop_facts`, `changed_since`), and a claim about a check must say when it runs.
