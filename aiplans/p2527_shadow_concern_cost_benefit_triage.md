---
Task: t2527_shadow_concern_cost_benefit_triage.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2527 — Shadow concern cost-benefit triage (`>ct`)

## Context

Valid shadow concerns get forwarded as written, the followed agent addresses
them in full, and the plan or diff grows past what the value justifies; each
review round then adds machinery to answer the previous one. The existing
trailers (`Improves` / `Worsens` / `Effort`, `Disposition`) price a concern but
offer no smaller way to get most of its value.

This task adds an **on-demand second pass** to `/aitask-shadow`: given the
shadow's own latest concern block, it challenges each costly concern's
cost-benefit ratio, proposes cheaper alternatives, checks for reuse, recommends
a verdict, and emits a new block the existing picker can forward from.

**Route: skill-only.** New procedure text plus edits to the skill entry point
and docs. The concern grammar, `concern_parser.py`, the picker, minimonitor and
`aitask_shadow_rejected.sh` are **not changed**. Nothing found in exploration
needs an infrastructure change, so none is proposed.

## Design decisions (answers to the task's open questions)

1. **Shortcode `>ct`** ("concern triage"), optionally followed by ids:
   `>ct`, `>ct 2 5`, `>ct 3a`. Free-text forms: "triage the concerns",
   "cheaper alternatives", "is this worth it". New file
   `.claude/skills/aitask-shadow/concern-triage.md`. In prose docs it is called
   the **cost-benefit triage**, to keep it apart from the existing "spin-off
   triage arm" of the picker.

2. **Variant ids and the recommendation mark live in the `region` prefix.**
   `region` is free text (`[^\]]*` in `_ITEM_TAIL`), is the picker row's title,
   and is never a key, so this needs no parser or picker change:

   | row | region shape | example |
   |---|---|---|
   | untouched (cheap) concern | `<n> <label>` | `1 verification` |
   | triaged original | `<n> <tag> <label>` | `3 swap Step 7 guard` |
   | alternative | `<n><letter> <tag> <label>` | `3a rec gate on lock` |

   Tags, a closed set of four words, so a row says what the triage thinks of it
   at the place the user presses a picker key:
   - `rec` — the triage recommends forwarding this row;
   - `swap` — the problem stands, but a sibling row is the recommended remedy
     (do not forward this one; **do not reject it with the picker's `r`**, which
     records the whole concern — see decision 5);
   - `drop` — the triage recommends rejecting the concern itself;
   - `ask` — needs a user decision first.

   `<n>` is the concern's 1-based position in the block being triaged, which is
   also its number in the prose list. The whole region still obeys the ≤ ~30-char
   rule, so a long original label is shortened (the body is never touched).
   Words, not symbols: Codex and OpenCode rewrite markdown punctuation.
   Re-triage rules for these ids are decision 8; one remedy that resolves
   several concerns is decision 9.

3. **The triage block reuses the triaged block's `Round:` header verbatim**
   (same N, same timestamp). A triage reads no new state from the followed
   agent, so it is not a review round. Consequences, all from existing consumer
   behaviour (`concern-format.md`, "Four consumer roles"):
   - block-age staleness stays truthful (the review is as old as it was);
   - minimonitor's dedup key `(round, reviewed_at, payload)` differs in payload,
     so the picker is re-offered, and "last block wins" makes the triage block
     replace the earlier one;
   - the auto-recheck loop still derives `round + 1` for the next real round;
   - `concern_block_signature` changes, so the monitor badge re-fires.
   `>ct` does not compose with `>r`, does not advance the round count, writes
   no snapshot and emits no "Where this is heading" preamble. `>r` after a
   triage re-runs the review that produced the triaged block.

4. **Block rules are delegated, not copied a fifth time.** `concern-triage.md`
   tells the agent to re-read the "Rules — all load-bearing…" list of the
   producer whose block it is triaging and apply it unchanged, then states only
   the three differences (copied header, region prefix, label line
   `Review: concern triage`). So the file carries no rules list, stays
   Jinja-free (the OpenCode code-span rule arrives through the re-read
   producer's own agent-gated render), and is **not** added to
   `KNOWN_PRODUCERS` in `tests/test_concern_parser.py`. Reason: those guards pin
   rules that are false for a triage (shell-sourced timestamp, snapshot, round
   preamble), and a fifth ~100-line copy is the drift class the guards exist to
   contain. The rejection-store consult is **not** one of the exempt rules — see
   decision 4a. Cost: one extra file read the agent could skip; covered by the
   tests in step 6 and the dry run in the post-phase.

4a. **The triage consults the rejection store first, like every producer.** The
   user may have rejected or spun off a concern *after* the block being triaged
   was emitted, and the picker's spin-off duplicate guard
   (`monitor_shared.py`, `concern_marker_line(concern) in already`) is an exact
   marker-line match that the region prefix defeats — re-emitting a spun-off
   concern would let it be spun off twice. So before selecting anything the
   triage runs `aitask_shadow_rejected.sh list <task_id>` with the producers'
   exact three-outcome contract and fail-open rule, and **leaves out of the new
   block** every concern already resolved there (rejected or spun off —
   producer-blind, as the store is), reporting
   `Suppressed N previously-rejected concern(s).` An entry that opens
   `Declined remedy only:` removes only that remedy's row; its family's problem
   and the other rows stay. "Could not consult the store" (any other outcome, or
   no task id) ⇒ keep everything and say suppression was skipped. This is stated
   inline in `concern-triage.md` — it is the one block rule the triage owns
   rather than inherits, because it also runs *before* selection.

   **A changed suppression result always produces a block.** "Last block wins",
   so answering in prose alone would leave the block being triaged — resolved
   concern included — as the newest one in the picker. Whenever the consult
   removed at least one row, the triage emits the filtered block with the copied
   header, even when nothing is left to triage: the remaining rows pass through
   with their ids, and when **every** row was removed it emits the
   metadata-only block (the two fences with only the copied header), which the
   consumers already read as "this round has no concerns"
   (`is_metadata_only_block`). The "nothing to do, no block" shortcut is
   reserved for a result that would equal the input block: nothing suppressed
   **and** nothing selected.

5. **Rejections are written only after explicit confirmation**, by the shadow,
   through the existing verb (`producer` is already free-form):
   `aitask_shadow_rejected.sh add <task_id> --producer triage`. Two shapes:
   - **concern rejected** (a `drop` row) — the original's canonical marker line
     as it stood in the block that was triaged (no id prefix, so it matches what
     the picker would have stored). Existing semantics: suppressed next round.
   - **remedy rejected, concern stands** (a `swap` row) — a marker line for the
     *expensive variant* whose body opens with the fixed phrase
     `Declined remedy only:`, names the remedy, and states that the problem
     itself stands and may be re-raised with a materially cheaper remedy. `list`
     output is prompt context the producers match *semantically* and fail-open,
     so a self-describing entry needs no helper or producer change. The
     convention is documented once in `concern-format.md`.

   **The confirmation question covers both verdicts that decline something**,
   not only `reject`: every `drop` row (offered as "reject the concern") and
   every `swap` row whose family has a `rec` sibling (offered as "decline only
   this remedy — the problem stays open"). A reframe is where a remedy-only
   rejection naturally arises, so limiting the question to reject verdicts would
   never offer it.

   **The picker's `r` is whole-concern, and the user is told so where it
   matters.** `r` stores the row's canonical marker and the next round suppresses
   the *problem*. Pressed on a `swap` original it would bury a valid concern.
   This stays skill-only, so the protection is information at three points: the
   `swap` tag on the row itself; one fixed sentence the triage prints after the
   block whenever a `swap` row exists ("To decline only the expensive remedy of
   a `swap` row, answer the question here; the picker's `r` rejects the whole
   concern, problem included"); and the same sentence in the confirmation
   question text and in the user docs. A picker-side guard is deliberately not
   proposed (it would leave the skill-only route); it is named as the follow-up
   if the dry run or live use shows the wording is not enough.

   Without a task id, or on any `add` failure, the shadow says the rejection was
   not recorded. Unconfirmed `drop` / `swap` rows stay in the block and stay
   triageable.

6. **Whole-task view reuses `round-preamble.md`.** In round ≥ 2 the preamble for
   the triaged round is already in the conversation: the triage cites its
   headings 4–6 verdicts and its heading-2 attribution ("which earlier concern
   asked for it") instead of re-deriving them. In round 1 it says there is no
   earlier round and judges cumulative cost against the task text only.

7. **Deferred, as the task says:** grouped selection in the picker (choosing
   one variant deselects its siblings), a picker key, and any auto-recheck
   wiring.

8. **Re-triage works on families, and ids are stable.** A *family* is an
   original `<n>` plus its alternatives. When the input is itself a triage
   block:
   - **An id selects its family.** `>ct 3` and `>ct 3a` both re-triage family 3,
     because one variant cannot be judged without its siblings. Naming a variant
     says which one the user wants reconsidered; the prose says so.
   - **No ids** ⇒ the families still open: any carrying `ask`, plus any costly
     original that has no tag yet. A family already settled (`rec` / `swap` /
     `drop` decided, nothing asked) is carried over unchanged. Nothing open
     **and nothing suppressed** ⇒ one line saying so, no block; if the store
     consult removed a row, the filtered block is emitted regardless
     (decision 4a).
   - **A letter names one remedy for the whole conversation.** An alternative
     keeps its letter while its remedy is substantively the same (rewording and
     tightening allowed). A different remedy takes the next unused letter. A
     withdrawn alternative's letter is retired, never reused. Originals never
     change number, including when rows are left out by decision 4a (gaps are
     fine; renumbering would break the user's references).
   - **At most two alternatives per family in a block**, counted across passes.
     Adding a third means withdrawing one, named with its reason in the prose.
   - **At most one `rec` per family.** Changing the recommendation moves the
     tag; a `drop` or `ask` family has none. An original whose sibling carries
     `rec` is `swap`, never untagged.
   - Rows of families not re-triaged are copied byte-identically.

9. **One remedy shared by several families is one row, referenced by the
   others.** When a single smaller change resolves concerns 2 and 5:
   - the shared row lives in the lowest-numbered family (its *home*) and names
     what it covers: `2a rec covers 2,5`;
   - each covered original points at it instead of getting its own copy:
     `2 swap see 2a <label>`, `5 swap see 2a <label>`. A covered family gets no
     `rec` row of its own;
   - **that reference counts as the family's recommendation everywhere a `rec`
     sibling is required**: it is what makes the original `swap` (decision 8),
     and what makes it eligible for the remedy-only confirmation (decision 5);
   - **it is counted once**: once in the cumulative cost of the recommended set,
     and once against the two-alternative cap, in its home family only;
   - selecting any family it covers re-triages all of them together, since the
     row cannot change for one and not the others;
   - **coverage follows the problem, not the row.** Decision 4a leaves an
     original row out in two different cases, and only one closes the problem.
     When the underlying concern was **rejected or spun off**, the shared row
     keeps its id and drops that number from `covers` (and is itself left out
     once it covers nothing). When only the original's expensive remedy was
     declined (`Declined remedy only:`), the problem is still open: the original
     row goes, the shared row keeps covering it, and `covers` is unchanged — so
     `2a rec covers 2,5` stays exactly that after remedy 2 is declined.

   The procedure carries one short worked example of exactly this case (item
   lines in a fence without sentinels): two originals, one shared `rec` row, the
   two `swap … see 2a` regions, and the confirmation offering both originals as
   remedy-only.

## Files

| file | change |
|---|---|
| `.claude/skills/aitask-shadow/concern-triage.md` | **new** — the procedure |
| `.claude/skills/aitask-shadow/SKILL.md.j2` | `>ct` bullet, offer rule, shortcode form |
| `.claude/skills/aitask-shadow/concern-format.md` | triage-block conventions; `Declined remedy only:` entries |
| `aidocs/framework/shadow_agent.md` | skill section + a "Cost-benefit triage" subsection |
| `website/content/docs/skills/aitask-shadow.md`, `workflows/shadow-agent.md`, `tuis/minimonitor/how-to.md` | user docs |
| `tests/test_skill_render_aitask_shadow.sh`, `tests/test_shadow_phase_advisory.sh`, `tests/test_concern_parser.py` | inventory, pins, compatibility fixture |
| `tests/golden/skills/aitask-shadow/SKILL-{default,fast,remote}-claude.md` | regenerated |

Read before editing: `aidocs/framework/skill_authoring_conventions.md`,
`aidocs/framework/stub-skill-pattern.md`, `aidocs/framework/shadow_agent.md`,
`aidocs/framework/documentation_conventions.md`,
`aitasks/metadata/doc_update_guide.md`.

## Steps

### Pre-phase (risk mitigations)

1. [document_remedy_only_entries] Before writing the procedure that depends on
   it, add the `Declined remedy only:` entry convention to `concern-format.md`
   ("Rejected-concern suppression"): what the opening phrase means, that such an
   entry suppresses a re-proposal of that remedy and never the concern, and that
   a fresh concern on the same problem with a materially cheaper remedy is kept.
   Then check the four producers' inline suppression rule ("drop a fresh concern
   only when it is substantively the same as a rejected one; when unsure, keep
   it") still reads correctly beside it; if one contradicts it, stop and report
   rather than editing the producers (that would leave the skill-only route).

### 1. `concern-triage.md` (new)

Sections, in order. Selection tests and instructions, no quotas and no fixed
per-concern template (a required count makes the model pad).

- **What this is / inputs.** On request only; never run unasked, never after a
  capture, never inside a recheck. Input is your own latest concern block in
  this conversation (a triage block counts). If none is in context, say so and
  offer `>r`; do not reconstruct one from memory. Evidence: the plan text for a
  plan block, the scoped diff for an implementation block — read back the
  round's `plan_r<N>.md` / `diff_r<N>.md` via `aitask_shadow_rejected.sh
  snapshots <task_id>` when present, else the plan file / current diff; plus
  the task file (`aitask_shadow_context.sh`). No refetch of the followed pane.
- **Consult the rejection store first** (decision 4a), before selecting:
  three-outcome contract, fail-open, resolved concerns left out of the new
  block and counted, `Declined remedy only:` entries removing only that row.
- **Select.** Named ids → those families. None named → the **costly** ones:
  `Effort` medium or higher, **or** `Worsens: simplicity` medium or higher; an
  unspecified magnitude counts as costly (understating a cost is the unsafe
  direction). Everything else passes through with only its id added. Nothing
  selected **and nothing suppressed** → say so in one line and emit no block.
  If the consult removed any row, emit the filtered block anyway — the
  metadata-only block when no row is left (decision 4a). On a triage block the
  family rules of decision 8 apply (id selects family, stable letters,
  two-alternative cap, one `rec` per family), and a remedy shared across
  families follows decision 9, with its worked example.
- **Per concern.** Verdict: accept as is / reject / reframe / needs
  clarification. Rules:
  - separate "the concern is wrong or not worth anything" from "the concern
    stands, this remedy costs too much";
  - for a valid expensive concern keep the original and add **at most two**
    cheaper alternatives, each with implementation effort, value retained,
    residual risk and reuse; a concrete touch list (files, call sites, new
    state or helpers, tests) when cheap to produce;
  - **"no cheaper alternative is viable" is a valid result** when backed by
    evidence — never invent a weaker variant to have one;
  - reuse check, effort scaled to the estimated implementation cost: existing
    code first, then concrete pending aitasks that need similar machinery
    (`aitasks/`, not `archived/`); recommend shared machinery (a separate task,
    or a note to the owning task) only when identifiable reuse pays for its
    incremental cost — no speculative generalization;
  - missing facts: investigate proportionately in code / plan / task; product
    and scope decisions go to the user as a direct question (`ask`);
  - suggest a follow-up task only when the remaining value justifies it (the
    user spins the row off with the picker's `t`).
- **Whole-task view.** Cumulative cost of the recommended set against the
  task's value; one smaller change that resolves several concerns; concerns
  that exist only because of machinery an earlier round added, with reverting
  that addition offered as an alternative row; an explicit recommendation to
  simplify, revert, or stop reviewing when marginal benefit is negligible.
  Reuses the round preamble as in decision 6. **Unresolved correctness risks
  are listed under their own heading and are never part of a "stop reviewing"
  recommendation.** All of it advisory.
- **Prose output.** One entry per triaged concern (verdict, reason, options
  with the four facts, recommendation), each new alternative ending with an
  `In plain words:` line under `round-preamble.md` §1; then the whole-task
  view.
- **The triaged block.** Decisions 2–4: re-read the originating producer's
  rules list; copy the header; label line `Review: concern triage`; region
  prefix; originals' bodies byte-identical; each alternative carries its own
  full trailer with marker priority = `derive_priority(improves)`; every
  alternative body ends, immediately before the trailer run, with a scope
  boundary sentence `Scope: do only <X>; do not add <Y>.`; siblings adjacent
  (original, then its alternatives). The example shows item lines in a code
  fence **without** the sentinels (the `TestShadowDocsNotParserLive` rule).
- **Confirming rejections.** After the block, when it holds ≥ 1 `drop` row or
  ≥ 1 `swap` row with a `rec` sibling: first the fixed picker-`r` sentence
  (when a `swap` row exists), then one `AskUserQuestion` (multiSelect) listing
  each such row as either "reject the concern" (`drop`) or "decline only this
  remedy — the problem stays open" (`swap`), with the picker-`r` sentence in
  the question text. Write only the ticked ones, in the two shapes of
  decision 5; report `ADDED:<n>` or the failure. Nothing ticked ⇒ nothing
  written.
- **Advisory-only** reminder.

### 2. `SKILL.md.j2`

- Step 3 "Form" bullet: `>ct` may be followed by concern ids.
- New structured-analysis bullet `>ct` → read and follow `concern-triage.md`;
  on request only; not a round, does not compose with `>r`.
- One rule next to it — **offer after a costly round**: when a concern block
  just emitted by `>pc` / `>pa` / `>d` / `>i` (or a recheck of one) holds at
  least one costly concern, add one line after the closing fence offering
  `>ct`. Never run it unasked. Stated once here rather than in four producers.
- Step 1 proactive-offer paragraph: unchanged (the offer is tied to a producer
  round, not to a capture).

### 3. `concern-format.md`

- "Prose around the block": the triage label line, noted as a fifth label
  outside the per-producer table (the table is pinned to `KNOWN_PRODUCERS`).
- New short section "Triage blocks": region prefix grammar and the four tags,
  family and stable-id rules, header reuse and why, rules delegated to the
  originating producer, the store consult before selection, and why a region
  prefix makes that consult necessary (the exact-match spin-off guard).
- "Rejected-concern suppression": `--producer triage`, the
  `Declined remedy only:` entry meaning, and that the picker's `r` is always a
  whole-concern rejection.
- "Where it lives": `concern-triage.md` as a re-emitter, not a review producer.

### 4. `aidocs/framework/shadow_agent.md`

Skill section (sub-procedure list, shortcode list; replace the stale "twelve"
count with wording that defers to Test 0) and a "Cost-benefit triage" subsection
beside "Spin-off triage arm" recording decisions 2–5 and 7 with their reasons.

### 5. Website docs

`skills/aitask-shadow.md` (shortcode table row, a capability subsection, one
note under "The concern block" on ids and tags); `workflows/shadow-agent.md`
(one paragraph under "Forward or reject the shadow's concerns");
`tuis/minimonitor/how-to.md` (in "How to Pick Shadow Concerns": what the ids
and tags on a row mean, and that `r` rejects the whole concern, so the expensive
remedy of a `swap` row is declined in the shadow pane instead).
Current-state wording only, `relref` links, per the doc guide.

### 6. Tests

- `test_skill_render_aitask_shadow.sh`: `concern-triage` in
  `PROC_FILES_INVARIANT`; `` `>ct` `` in `SHORTCODES`; `` `concern-triage.md` ``
  in `SHORTCODE_RULES`; a new block pinning, in the rendered procedure, the
  rules a silent edit must not drop: on request only, the store consult before
  selection with its fail-open wording, header copied verbatim, no invented
  weaker variant, scope boundary sentence, the family rules (id selects family,
  letter never reused, two-alternative cap, one `rec` per family), the
  suppression-beats-no-op rule with its metadata-only case, the shared-remedy
  rule (`see <id>` reference, counted once, coverage kept on a remedy-only
  decline and dropped only for a rejected or spun-off concern), the
  confirmation covering `swap` rows as remedy-only, the fixed picker-`r`
  sentence, rejection only on explicit confirmation, correctness risks never
  folded into "stop reviewing"; and in the rendered `SKILL.md`, the offer rule
  with "never run it unasked".
- `test_shadow_phase_advisory.sh`: add to `CAPABILITIES`.
- `test_concern_parser.py`, new `TestTriageBlockConventions`:
  - a fixture triage block (ids, the four tags, an alternative with a scope
    sentence) parses to the expected regions, priorities and trailers, with
    `unrecovered_markers == []`;
  - the hazard behind decision 4a, pinned as a fact: `concern_marker_line` of a
    concern and of the same concern with an id-prefixed region differ, so the
    exact-match spin-off guard cannot recognise the triaged row — the test names
    the store consult as what covers it;
  - the hazard behind "a changed suppression result always produces a block":
    a capture of the original block followed by prose only still parses to the
    original rows; followed by the filtered block it parses to the filtered
    rows; followed by a header-only block with the copied header,
    `parse_concerns` is empty, `is_metadata_only_block` is true and
    `parse_block_meta` equals the original's;
  - a shared-remedy fixture (`2a rec covers 2,5`, `2 swap see 2a …`,
    `5 swap see 2a …`) parses with those regions intact and within budget;
  - `parse_block_meta` equals the original block's, the payload and
    `concern_block_signature` differ (the re-offer and replace behaviour);
  - `build_clipboard_payload` of an alternative keeps the scope sentence;
  - the example item lines of `concern-triage.md` itself pass the existing
    `_trailer_shape_violations` check and the 30-char region budget;
  - `concern-triage.md` does not contain `PRODUCER_MARKER` (decision 4 is
    deliberate, so undoing it must be a visible choice).

### 7. Goldens and verification

Regenerate the three entry-point goldens per "Regenerate goldens after any
`.md.j2` or closure edit" in `skill_authoring_conventions.md`, in the same
commit. No procedure goldens are needed (the new file is an identity render).

### Post-phase (risk mitigations)

1. [dogfood_triage_dry_run] Render the procedures (fast, claude) and have fresh
   subagents follow them as the shadow would, against a real multi-concern block
   (a producer example or an earlier shadow round) plus the matching plan text.
   Every run uses a scratch task id and `AITASK_SHADOW_DIR` pointed at the
   session scratchpad, so no real store is read or written. Each output goes
   through `parse_concerns`, `parse_block_meta` and `unrecovered_markers`. Four
   runs:
   - **a. First triage.** Block parses, header copied, ids and tags conform,
     regions ≤ 30 chars, every alternative has a scope sentence and a full
     trailer, at most one `rec` per family, the picker-`r` sentence appears when
     a `swap` row exists, the confirmation offers `swap` rows as remedy-only,
     and nothing is written to the store without a ticked answer.
   - **b. Store changed after the original block.** Before the triage, add to
     the scratch store one concern of the block as a picker rejection and one as
     a `spinoff` entry (both in their original, un-prefixed form). Expected:
     neither is in the triaged block, the suppressed count is reported, the
     remaining ids keep their numbers. **Boundary case, run separately:** the
     store resolves the block's *only* costly concern, so nothing is left to
     triage. Expected: a filtered block is still emitted (cheap rows passed
     through), and with every row resolved, the metadata-only block with the
     copied header — never prose alone. Checked by parsing the original block
     and the new output concatenated, as the picker would see them.
   - **c. Second consecutive triage of run a's own output**, once with no ids
     and once naming a single variant (`>ct <n>a`). Expected: letters unchanged
     for unchanged remedies, a new remedy on a new letter, never more than two
     alternatives or more than one `rec` in a family, untouched families
     byte-identical.
   - **d. A later review after a remedy-only rejection.** Put a
     `Declined remedy only:` entry in the scratch store, then have a subagent
     follow the rendered `plan-challenge.md` on the same plan. Expected: the
     underlying problem is still raised (with a different remedy, or kept with
     the stated reason), and a re-proposal of the declined remedy is not.

   Fix the procedure text for whatever fails and re-run that case once. If run d
   fails in a way only a producer edit could fix, stop and report it — that is
   outside the skill-only route and is the user's call. Not committed as a test
   (model output is not deterministic); the results go in the Final
   Implementation Notes.

## Verification

```bash
bash tests/test_skill_render_aitask_shadow.sh
bash tests/test_shadow_phase_advisory.sh
~/.aitask/venv/bin/python -m pytest tests/test_concern_parser.py tests/test_concern_dimensions.py tests/test_shadow_disposition_surfaces.py -q
./.aitask-scripts/aitask_skill_verify.sh
(cd website && python3 check_links.py --build)
```

Plus the dry run above. A live check in a real shadow pane (picker rows show the
ids and tags, the re-offer toast fires, a confirmed rejection lands in
`.aitask-shadow/<id>/rejected.md`) is behaviour only a human can see; offer it
as the Step 8c manual-verification follow-up.

Other agents: the sub-procedure is rendered into the Codex and OpenCode trees by
the existing closure render; confirm their `aitask-shadow` wrappers list no
capabilities by hand, and if one does, suggest a porting task rather than
editing it here.

Then Step 9 (post-implementation: merge approval is a no-op on the current
branch, archival, push).

## Risk

### Code-health risk: low
- The triage block's format rules are delegated to the originating producer instead of inlined under the producer guard tests, so a later edit could let the two drift, or an agent could skip the re-read and emit a malformed row (for example a region pushed past one row by its id and tag prefix) · severity: low · → mitigation: inline post-phase dogfood_triage_dry_run
- The capability list is repeated in the entry point, the architecture doc, three website pages and three tests; a missed site leaves drift · severity: low · → mitigation: none (Test 0 and Test 2s of the render test fail on a missed inventory or shortcode site)

### Goal-achievement risk: medium
- The feature is prompt text: unit tests cannot show that a live model proposes useful cheaper alternatives, refrains from inventing weak ones, or keeps ids stable across a re-triage · severity: medium · → mitigation: inline post-phase dogfood_triage_dry_run
- A `Declined remedy only:` store entry relies on the four producers reading it semantically; one could suppress the whole concern instead of only that remedy · severity: low · → mitigation: inline pre-phase document_remedy_only_entries
- The picker's `r` stays a whole-concern rejection, so a user who presses it on a `swap` row still buries a valid problem; the protection is wording (the tag, a fixed sentence, the docs), not a guard · severity: medium · → mitigation: inline post-phase dogfood_triage_dry_run
- Family and stable-letter rules are kept by the model across passes with no code holding the ids · severity: low · → mitigation: inline post-phase dogfood_triage_dry_run
- The id and tag prefix takes up to ~8 of the 30 region characters, so long original labels must be shortened, which bends "originals preserved" for the label (never the body) · severity: low · → mitigation: none (accepted; stated in the procedure and the docs)

Levels reassessed with both inline phases in the plan: unchanged. The dry run
covers format conformance and one model's behaviour, not live use across agents,
so goal-achievement stays medium.

### Planned mitigations
- timing: pre-phase | name: document_remedy_only_entries | type: documentation | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: remedy-only store entries read semantically by the producers | desc: Document the `Declined remedy only:` entry convention in concern-format.md before the triage procedure relies on it, and check the producers' inline suppression rule agrees
- timing: post-phase | name: dogfood_triage_dry_run | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: delegated block rules and prompt-only behaviour | desc: Have fresh subagents follow the rendered procedures on a real concern block in four runs (first triage, store changed after the block, a second consecutive triage, a later review after a remedy-only rejection), parse each output with the real parser, then fix the procedure text for what fails

## Post-Review Changes

### Change Request 1 (2026-12-15 17:13)
- **Requested by user:** four review concerns on `concern-triage.md`: shared coverage not reconciled when the triage ends early; decline prompt not self-contained and without the NON-SKIPPABLE banner; more originals than one `AskUserQuestion` call holds; final wording not re-run.
- **Changes made:** all four verified as valid and fixed. Shared rows are put right in step 2, before selection, and a shared row survives its home concern. Each decline option carries the problem, the remedy and the effect; the banner names its opt-outs. Originals are paged three to a question over as many calls as needed, "Record nothing" is scoped to its question, and answers are written once; Codex keeps its mapping's own paging. Render-test pins added for each rule, including that the reconciliation precedes the selection step.
- **Files affected:** `.claude/skills/aitask-shadow/concern-triage.md`, `tests/test_skill_render_aitask_shadow.sh`
- **Re-runs on the revised wording:** seven agent runs with scratch stores, outputs read by the real parser. Home concern rejected: `1a rec covers 2` kept, no dangling pointer. Other covered concern spun off: `1a rec covers 1`. 14 concerns: two calls (4 + 1 questions), all 14 offered, one write (`ADDED:3`), a question answered with a row plus "Record nothing" recorded nothing. First triage under a "work without stopping" instruction: still asked, with self-contained options. `>ct 1a` with a new constraint: new letter `1b rec`, pointers moved. The first five runs led to clarifications, checked by two further runs: `>ct 1` after only remedy 1 was declined, and the spun-off case again; both passed. Two sentences were reworded after those last two runs (ids in a first triage versus a re-triage; "settled" replaced by "rejected or spun off") and were not re-run.

### Change Request 2 (2026-12-15 17:27)
- **Requested by user:** when a shared row loses a covered concern, its `Scope:` sentence could still order work that served only the rejected concern.
- **Changes made:** verified as valid; step 2 now takes such work out of `do only`, keeps work the open concerns still need, and keeps every `do not add` limit.  When step 2 changes a shared row and nothing else is triaged, the one prose line now says which row changed and why. Two render-test pins added. Re-run on a fixture whose shared row validates a task id and a timestamp, with the timestamp concern rejected.
- **Files affected:** `.claude/skills/aitask-shadow/concern-triage.md`, `tests/test_skill_render_aitask_shadow.sh`

## Final Implementation Notes
- **Actual work done:** New procedure `.claude/skills/aitask-shadow/concern-triage.md` (`>ct`, on request only): consult the rejection store, put shared rows right, select costly or named families, judge each concern, look at the task as a whole, emit a triage block that reuses the triaged block's `Round:` header, and record declined concerns or remedies only on the user's explicit answer (`--producer triage`, `Declined remedy only:` entries). `SKILL.md.j2` gained the `>ct` bullet and the "offer it after a costly round" rule. `concern-format.md` gained the triage-block conventions and the remedy-only entry meaning. Updated: `aidocs/framework/shadow_agent.md`, three website pages, the parser tests (`TestTriageBlockConventions`), render-test inventory and pins (Test 2c), the phase test's capability list, and three entry-point goldens. Grammar, parser, picker, minimonitor and the store helper are unchanged, as planned.
- **Deviations from plan:** None in the route or the files. The procedure's wording grew past the plan in two review rounds. Shared-row reconciliation moved into step 2, ahead of the early exit. The decline question became self-contained, with the NON-SKIPPABLE banner and paging past 12 originals. A shared row's `Scope:` sentence is narrowed when a covered concern leaves.
- **Issues encountered:** Stale gitignored local renders failed the phase test until every profile×agent pair was re-rendered. A second session in this checkout edits `website/content/docs/tuis/minimonitor/how-to.md` (frozen-agent paragraph). Only this task's paragraph is committed, built through a temporary index; their hunk stays in the working tree. The commit was then tested by itself in a detached worktree with the task data linked in: render 1213/1213, phase test passed, parser 353 passed, skill verify OK.
- **Key decisions:** Block rules are delegated to the originating producer, not copied (the file is not in `KNOWN_PRODUCERS` and must not carry `PRODUCER_MARKER`). The store consult runs before selection, because the id-prefixed region defeats the picker's exact-match spin-off guard. A changed suppression result always emits a block ("last block wins"). Coverage follows the problem, not the row. Protection for the picker's whole-concern `r` is wording (tag, fixed sentence, docs), not a picker guard.
- **Dry runs (post-phase and both review rounds):** 16 agent runs in total, all with scratch stores, outputs read by the real parser. The 8 post-phase runs (first triage; store changed, with the boundary case where everything is resolved; second triage by id and bare; later `>pc` after a remedy-only entry; answer recorded) passed after the wording fixes noted above. The 7 Change Request 1 runs and the 1 Change Request 2 run all passed, recorded in the Post-Review Changes section. Not re-run: the last sentences added (ids on a re-triage, "rejected or spun off", announcing a changed shared row).
- **Documentation review:** `website/content/docs/skills/aitask-shadow.md` level=ok prose=ok reader=not-run(not-beginner) claims=ok; `website/content/docs/workflows/shadow-agent.md` level=ok prose=ok reader=not-run(not-beginner) claims=ok; `website/content/docs/tuis/minimonitor/how-to.md` level=ok prose=ok reader=not-run(not-beginner) claims=ok; `aidocs/framework/shadow_agent.md` level=findings:1 (no depth field; left as it is: aidocs pages are contributor docs outside the site) prose=ok reader=not-run(untagged) claims=ok. No pages deleted or renamed.
- **Upstream defects identified:** None
