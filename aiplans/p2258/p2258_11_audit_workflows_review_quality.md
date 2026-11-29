---
Task: t2258_11_audit_workflows_review_quality.md
Parent Task: aitasks/t2258_doc_audience_levels_and_readable_prose.md
Sibling Tasks: aitasks/t2258/t2258_*_*.md
Archived Sibling Plans: aiplans/archived/p2258/p2258_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-11-29 09:49
---

# t2258_11: Workflows audit, Review & Quality group

## Context

Split from t2258_4 at its planning (2026-11-12). This child audits the seven
pages of the Review & Quality group in `website/content/docs/workflows/`
(1055 lines, all `intermediate`) against the level model in
`aitasks/metadata/doc_update_guide.md`, and reviews them with
`aitask-docs-review`. The binding method is the task body's "Method
(binding)". This plan reuses the t2258_9 / t2258_10 machinery: change units
with a per-file snapshot gate, three parallel restructure agents on disjoint
file sets working from one brief, an independent review, and per-file-set
survival agents.

## Verification of the existing plan (verify path, 2026-11-28, main @ ea8484647)

The pending plan was a skeleton with the right steps and no inventory or
design. Checked against the tree:

- **Shared-file gate at planning.** All seven sources and every candidate
  destination are clean. Dirty from other sessions:
  `commands/task-management.md`, `skills/aitask-pickweb.md`,
  `skills/aitask-web-merge.md`, `workflows/claude-web.md` (in-flight t2370)
  and `aidocs/framework/{cross_repo_references,sitrep}.md`. Only
  `commands/task-management.md` is a candidate destination here (`ait update
  --verifies`), so it is excluded up front and the fallback below applies.
  The gate runs again before every unit.
- **Coordination: shadow work.** The shadow work in flight at t2258_4's
  planning has landed (t2309 recheck guard, t2368 `>q`/`>qd` split). The page
  already reflects `>q`/`>qd`. `aidocs/framework/shadow_agent.md` and
  `.aitask-scripts/monitor/*` shadow files are clean; no in-flight task edits
  them (t1576 is a manual-verification run and edits no docs).
- **Note from t2258_4 (acknowledged, advisory), checked:**
  `upstream-defect-followup.md` uses internal step numbers ("Step 8b/8c") and
  relative links (confirmed). `manual-verification.md` has the heading
  "Post-Implementation Follow-up (Step 8c)", and `workflows/follow-up-tasks.md:55`
  links `#post-implementation-follow-up-step-8c` (confirmed; rename + retarget
  in one unit). `check_link_relevance.py` flags `risk-evaluation.md:38`
  (`tuis/board/reference#task-metadata-fields`); handled in U-C1.
- **Fact error, risk-evaluation (major).** The page says risk evaluation runs
  only when a profile sets `risk_evaluation: true`. That toggle is retired
  (`.claude/skills/task-workflow/profiles.md:161-166`,
  `lib/profile_editor.py:217-232`). The planning step runs when the task's
  enforced gate set contains `risk_evaluated` (`planning.md` terminal step:
  `aitask_gate.sh active <id> risk_evaluated`), which comes from the task's
  `gates:` field or the profile's `default_gates` (shipped `fast` sets
  `default_gates: [risk_evaluated]`). The settings TUI edits it in the
  Profiles tab "Gates" group. `skills/aitask-pick/execution-profiles.md:46`
  documents the retired key and has no `default_gates` / `rendered_gates`
  rows: a destination fact fix (U-C1).
- **Fact error, manual-verification.** "Steps 4 (ownership lock) and 5
  (worktree) still run first": Step 5 only resolves the branch; the fork is
  in Step 7, which a manual-verification run skips, so it always runs on the
  current branch (`task-workflow/SKILL.md` Step 3 Check 3).
- **Missing facts, upstream-defect.** The follow-up carries
  `followup_kind: upstream_defect` and `followup_of: <origin>`, so it groups
  with its origin in the board's By-Topic view; the prompt is never skipped
  by a profile or auto mode (`upstream-followup.md`).
- **Guide violations on the walkthroughs.** `qa-testing` (`ait lock`,
  `aitask_lock.sh`, `task_utils.sh`), `explain` (`lib/task_utils.sh`),
  `code-review` (`.aitask-scripts/`) and `upstream-defect-followup`
  (`aitask_brainstorm_delete.sh`, `lib/task_utils.sh`, t660/t687) use the
  framework's own scripts as the reader's code. The guide forbids this.
- **No owner pages for two blocks of detail.** There is no
  `skills/aitask-shadow.md` (the shadow is a skill; its shortcodes, review
  tiers, finding format and concern block have no reference page) and no
  `tuis/minimonitor/reference.md`. Manual verification has no reference page;
  t2258_4 set the precedent of a focused `development/` page for a
  `/aitask-pick` sub-feature (`development/premise-staleness.md`).
- **Inbound anchors** (break silently on rename):
  - `shadow-agent#review-the-implementation`: `skills/aitask-pick/execution-profiles:41`,
    `tuis/settings/reference:166`;
  - `shadow-agent#read-the-trade-profile`: `tuis/minimonitor/how-to:223`,
    `tuis/monitor/how-to:194`;
  - `shadow-agent#see-the-whole-impact-vector`: `tuis/minimonitor/how-to:225`,
    `tuis/monitor/how-to:194`;
  - `shadow-agent#reject-a-concern-so-it-does-not-come-back`:
    `tuis/minimonitor/how-to:227`, `tuis/minimonitor/_index:86`,
    `tuis/monitor/how-to:200`;
  - `manual-verification#autonomous-verification`:
    `skills/aitask-pick/execution-profiles:43` (canonical heading, kept);
  - `manual-verification#post-implementation-follow-up-step-8c`:
    `workflows/follow-up-tasks:55` (renamed and retargeted);
  - page-level links (no anchor) from ~40 pages: unaffected.

  **Rule:** keep each heading, or retarget every inbound link in the same
  unit. Re-grep `website/content aidocs` for `<page>[^)]*#<anchor>` right
  before any rename or removal.
- **No fresh-reader runs.** No page is or becomes `main-concept`, so
  `--budget 0`.

### Plan review by the user (2026-11-28), four concerns, all confirmed

1. **Parallel ownership:** U-A3 and U-C1 both wrote
   `skills/aitask-pick/execution-profiles.md` under a whole-file snapshot.
   Fixed: single-owner file lists (Step 1) and the sequenced U-A3b handoff;
   the conditional retarget and its fallback are kept.
2. **Risk setup:** `compute_active_gates` (`lib/gate_ledger.py:851-884`)
   intersects the resolved set with `rendered_gates` (default
   `default_gates`). Shipped `default` has no `default_gates` and `remote` has
   `rendered_gates: []`, so a task-level declaration alone is not enough.
   Fixed: U-C1's setup section states both conditions and links the profile
   reference.
3. **Survival rerun scope:** run 2 now recomputes the removed blocks and
   includes newly removed and edited passages, and a pre-commit recompute
   loop catches later fixes.
4. **Follow-up link and skip conditions:** `follow-up-tasks.md:55` promises
   candidate discovery and the seeded checklist, which move to the reference.
   Fixed: U-B2 links each promise to its material, and the workflow keeps the
   three skip conditions from `manual-verification-followup.md` §2 plus the
   `never` key.

### Plan review by the user, round 2 (2026-11-29), three concerns, all confirmed

5. **Checklist link fallback:** with U-B1 landed and U-B2 fallen back, the
   old link would have resolved to a section emptied of its material. Fixed:
   U-B1 always leaves a direct pointer to the seeding section inside that
   section, under whichever heading it has.
6. **Final fact check:** the recompute-only loop could not see a late fix
   that removed the passage an earlier `preserved` verdict quoted, especially
   on a created page with no `base` blocks. Fixed: post-phase step (f) saves
   every verdict's quote and reopens any whose quote is gone from the final
   text.
7. **Shadow review anchor:** Agent A's outline now keeps
   `## Review the implementation` unconditionally, matching the unit table.

### Plan review by the user, round 3 (2026-11-29), two concerns, both confirmed

8. **Final review termination:** with every verdict kept, a superseded quote
   would fail forever. Fixed: claims carry a stable `claim_id`, and only the
   newest record per claim (including `corrected` / `dropped`) is checked.
9. **Shadow review anchor:** the round-2 edit to Agent A's outline had not
   applied (string mismatch). The stale "unless U-A3 retargets" is now
   removed, and the heading is kept unconditionally in every instruction.

### Plan review by the user, round 4 (2026-11-29), one concern, confirmed

10. **Claim identity:** an index into the recomputed removed-block list shifts
    when a later run removes an earlier block, so two claims could share an
    id and the newest-per-id rule could hide an unresolved one. Fixed: block
    ids are `<file>@<origin>#<ordinal>` in a frozen origin (`base`, or a
    snapshot taken when the block was first classified), stored with a
    content hash. Claim ids are carried verbatim through reclassification,
    and an integrity check runs before the final verdict check.

### Plan review by the user, round 5 (2026-11-29), one concern, confirmed

11. **Snapshot timing:** freezing a working-only passage when a run first
    classifies it is too late if a fix removed it first: the live file no
    longer holds it, and no `base` does either. Fixed: a `preP` snapshot of
    every edited or created file is taken before each edit pass. Working-only
    removals and edits get ids `<file>@preP#<ordinal>` from the snapshot of
    the pass that changed them, and run 2 compares edited passages with that
    snapshot.

## Inventory (measured at ea8484647, before any edit)

rows/em/bold/### = table rows, em dashes, bold spans, `###` headings. Every
page is a how-to (under `workflows/`). AP = Diátaxis anti-pattern.

| Page | Lines | rows/em/bold/### | depth | Verdict | Violations |
|---|---|---|---|---|---|
| `shadow-agent` | 256 | 17/91/85/13 | intermediate (kept) | **restructure** | AP5: the 15-row shortcode table and recognition rules; the four review tiers with caps, angles and CONFIRMED/PLAUSIBLE/REFUTED verdicts; the impact-vector vocabulary, dispositions, ordering and cap rules; the change-union sources and "pending narration"; the "Where this is heading" preamble rules and per-round copies; the concern-block marker format; the trade-profile glyph/colour/`+N` encoding, the detail panel's degradation rules, the `≠` badge, the decision reminder and its size; the rejection store and suppression message. All of this is reference material for a skill page that does not exist, and for the concern picker, a TUI screen. AP2: an explanation of "why the worsen side is mandatory" inside a how-to. 13 `###` fragment the page; the picker sections repeat the TUI how-tos. Level: `===AITASK-CONCERNS===`, verdict tokens, `Suppressed N…` message. Prose: 91 em dashes, 85 bold spans, "deliberately", "on purpose", "the entire point", "the core contract", staged contrasts ("not a refutation", "instructed, not sandboxed"), relative links. |
| `manual-verification` | 256 | 20/47/47/7 | intermediate (kept) | **restructure** | AP5: the line-format state table, parser subcommand list, `convert` stderr/exit behaviour, the four candidate sources, the per-choice outcome table and batch parsing rules, the `manual_verification_mode` value table, the Fail helper's five steps (`ORIGIN_AMBIGUOUS:` exit 2, `FOLLOWUP_CREATED:`, `git log --grep`), the run-record path, `--with-deferred-carryover`, gate stripping at creation. AP1: the end-to-end example repeats the loop already described. Internal step numbers (Step 3 Check 3, Step 1.5, Steps 4–9, Step 8c). Fact error: Step 5 "worktree" (see above). Inbound anchor `#post-implementation-follow-up-step-8c`. Level: status lines, internal paths, outcome tables. Prose: em-dash connectors, "intentionally", "genuinely". |
| `upstream-defect-followup` | 133 | 0/27/14/0 | intermediate (kept) | **restructure** (condense) | Internal step numbers (Step 8, 8b, 8c); fast/sanity-check parsing modes and the seeded task body template are mechanism (→ a closing `## Details` section, per the guide); framework scripts and real task ids (t660, t687) as examples; the end-to-end example repeats the steps; Tips repeat the body. Missing: `followup_kind` / By-Topic grouping, never-skipped prompt. Relative links. Prose: "routinely", "Without a structured nudge…", closing "Without Step 8b…" restatement, em dashes. |
| `qa-testing` | 119 | 5/25/28/2 | intermediate (kept) | **minor** (rewrite walkthrough into the procedure) | AP1: the walkthrough repeats the five cycle steps; framework scripts as the reader's code (`ait lock`, `aitask_lock.sh`, `task_utils.sh`). Tier table duplicates `skills/aitask-qa#three-tiers` (keep one sentence + link; times checked). Profile keys block duplicates execution-profiles (keep, link). Opening argues for the feature with a list. "When to Run QA" and Tips repeat the tier rule of thumb. Facts to check: tier steps, health score, `qa_mode` values, follow-up labels/`depends`, auto-detect patterns. Relative links. |
| `explain` | 104 | 0/16/22/0 | intermediate (kept) | **restructure** (moderate) | AP2: the cognitive-debt essay, bold "key insight", "Cognitive Debt vs Technical Debt" section argue for the feature. AP5: "How It Works" (script pipeline diagram, `reference.yaml`, run-dir naming, cleanup) is reference for `skills/aitask-explain` / `commands/explain`. Framework script as the reader's code (`lib/task_utils.sh`, `resolve_task_file`). Tips call `./.aitask-scripts/aitask_explain_runs.sh` where `ait explain-runs` exists. Relative links. |
| `risk-evaluation` | 99 | 0/24/12/3 | intermediate (kept) | **restructure** (fact rewrite) | Fact error: the retired `risk_evaluation` toggle (see above); "Enabling Risk Evaluation" and "The `risk_evaluated` Gate" must merge into one correct section. Level: `blocked: no verifier configured (deferred)` status text (→ already on `commands/gates`). "When to inline" metric rules are mechanism; keep the plain rule. Relevance flag at L38. Relative links. Prose: "**opt-in and off by default**", em dashes, "This keeps the plan honest…". |
| `code-review` | 88 | 0/23/20/0 | intermediate (kept) | **minor** | AP1: walkthrough repeats the cycle; framework scripts as the reader's code (`.aitask-scripts/`, `aitask_sync.sh`). Opening "philosophy" argues for the feature; `concepts/review-guides` exists (link it). Facts to check: auto-detection scores, task-creation options, `review_default_modes`, `.reviewguidesignore`. Relative links. |

**Retags:** none. Every page stays `intermediate`, which matches
`concepts/shadow-agent` (`intermediate`) and the reader who has taken a task
from pick to archive. The new reference pages are `advanced`.

## Steps

### Step 1: Shared-file gate, by change unit, against a per-file baseline

Re-create `scratchpad/gate.sh` from t2258_10's Step 1 (`claim` /
`claim-new` / `check` / `record`; per-file `base` + `last` under
`scratchpad/gate/`; task-data files through `./ait git`). Before a unit
starts, `claim` / `claim-new` (first touch) or `check` (later touch) runs on
every file of the unit; `record` after each edit. A failing unit applies its
fallback and enters the skipped-page ledger.

| Unit | Files | Content | Fallback when a file fails the gate |
|---|---|---|---|
| U-A1 | new `skills/aitask-shadow.md`, `skills/_index.md`, `workflows/shadow-agent.md` | create the shadow skill reference (below) and add its row/bullet to `skills/_index.md`; move the skill-side reference out of the workflow page | the page is not created; the reference stays on the workflow page |
| U-A2 | `tuis/monitor/reference.md`, `workflows/shadow-agent.md`, `tuis/minimonitor/how-to.md`, `tuis/minimonitor/_index.md`, `tuis/monitor/how-to.md` | new `### The shadow concern picker` section on the monitor reference (shared by both TUIs): trade-profile key, colours, `▲–`/`+N`, degradation, detail panel, `≠` badge, decision reminder and its size, dispositions, `R` list, staging; retarget the six how-to/`_index` links (`#read-the-trade-profile`, `#see-the-whole-impact-vector`, `#reject-…`) to the reference or skill page that now owns their rule | the picker sections stay on the workflow page with their headings, and the inbound links stay |
| U-A3 | `tuis/settings/reference.md` (L166 link only), `workflows/shadow-agent.md` | retarget the settings `#review-the-implementation` link to `skills/aitask-shadow#…` if its text promises tier detail; the `## Review the implementation` heading stays on the workflow page in every case (U-A3b still links it) | keep the settings link on the workflow heading |
| U-A3b (me, sequenced) | `skills/aitask-pick/execution-profiles.md` (row 41 link only) | **runs after Agent C has finished all its edits to this file and recorded them, and after Agent A reports whether U-A1 landed.** If U-A1 landed and the row's text ("pre-selects the effort tier…") promises tier detail, retarget row 41 to the skill page's tier anchor; otherwise leave it on `workflows/shadow-agent#review-the-implementation` | row 41 keeps its current link (the heading is kept, so it resolves) |
| U-A4 | `workflows/shadow-agent.md` | the how-to rewrite (last) | — |
| U-B1 | new `development/manual-verification.md`, `development/_index.md`, `workflows/manual-verification.md` | create the manual-verification reference (below), add it to the development index; move the reference out; leave a direct pointer to the reference's seeding section inside the workflow's post-commit-offer section (whatever its heading), so `follow-up-tasks.md:55` keeps reaching that material even if U-B2 falls back | the page is not created; the reference stays on the workflow page |
| U-B2 | `workflows/manual-verification.md`, `workflows/follow-up-tasks.md` (L55 paragraph only) | rename "Post-Implementation Follow-up (Step 8c)" → "After a task is committed" (or similar, no step number). Rewrite the `follow-up-tasks.md:55` link so each promise reaches its material: the offer itself → the renamed workflow heading; "candidate discovery and seeded checklist" → `development/manual-verification#<seeding anchor>` (only if U-B1 landed; otherwise the workflow heading, which then still holds that material) | keep the old heading text and the old link |
| U-B3 | `workflows/manual-verification.md` | the how-to rewrite (last) | — |
| U-B4 | `workflows/upstream-defect-followup.md` | condense into one procedure plus a closing `## Details` section | — |
| U-C1 | `workflows/risk-evaluation.md`, `skills/aitask-pick/execution-profiles.md` (rows 46-47 region), `tuis/board/reference.md` (only if a field fact is missing) | fact rewrite of risk-evaluation; replace the retired `risk_evaluation` row with `default_gates` / `rendered_gates` rows checked against `profiles.md` and `profile_editor.py`; fix the L38 relevance flag | execution-profiles fails → rewrite the workflow page anyway; record the stale row in the ledger for t2258_6 |
| U-C2 | `workflows/qa-testing.md`, `skills/aitask-qa.md` (only facts the workflow drops that the skill page lacks) | condense | the facts stay on the workflow page |
| U-C3 | `workflows/explain.md`, `skills/aitask-explain.md`, `commands/explain.md` | move "How It Works" detail; condense the opening | the section stays |
| U-C4 | `workflows/code-review.md`, `skills/aitask-review.md` (facts only) | condense | the facts stay |
| U-D | `workflows/_index.md` | Review & Quality bullets, only where a page's description changes | leave the bullet; update frontmatter `description` anyway |
| U-G | `aitasks/metadata/doc_update_guide.md` (task-data context) | the Step 3 lesson | the lesson goes to Final Implementation Notes for t2258_8 |

`commands/task-management.md` (dirty, t2370) is excluded from every unit: the
`ait update --verifies` examples are replaced by a link to its existing
`ait update` section if it documents `--verifies`; otherwise one plain
example stays on the workflow page and the ledger records the missing
reference rows for t2258_6.

**One writer per file at a time.** The gate snapshots whole files, so two
editors that both pass `check` before either writes would mask each other's
work. Every file therefore has exactly one owner during Step 2:
Agent A — `workflows/shadow-agent.md`, `skills/aitask-shadow.md`,
`skills/_index.md`, `tuis/monitor/reference.md`, `tuis/monitor/how-to.md`,
`tuis/minimonitor/how-to.md`, `tuis/minimonitor/_index.md`,
`tuis/settings/reference.md`; Agent B — `workflows/manual-verification.md`,
`workflows/upstream-defect-followup.md`, `workflows/follow-up-tasks.md`,
`development/manual-verification.md`, `development/_index.md`; Agent C —
`workflows/{risk-evaluation,qa-testing,explain,code-review}.md`,
`skills/aitask-pick/execution-profiles.md`, `tuis/board/reference.md`,
`skills/{aitask-qa,aitask-explain,aitask-review}.md`, `commands/explain.md`;
me — `workflows/_index.md`, the guide. A file another owner needs is
edited only in a sequenced unit after its owner's last `record` (U-A3b),
starting with a fresh `check`. Before launching, I assert that the three
lists are disjoint.

**Links into another unit's output are conditional.** A link to a page or
anchor a unit creates is written only once that unit has landed; otherwise
the link points where the content still is. Each agent runs its units in
table order and its how-to rewrite last.

### Step 2: Restructure (three parallel agents on disjoint file sets, one brief)

A scratchpad `restructure_brief.md` carries: the level contracts
(`intermediate` sources, `advanced` new pages); how-to shape (goal, one
numbered procedure per job with the example inside, outcome); the
moved-fact table format (source#section → fact → destination#anchor →
`moved` / `already-stated` / `corrected` / `dropped(reason)`); check every
moved fact in code with file:line; `relref` for new and touched links, with
the `#fragment` **outside** the shortcode (`aidocs/framework/documentation_conventions.md:69-72`);
keep the inbound-anchor headings unless the unit retargets them; no internal
step numbers ("Step 8b") in user prose, describe the moment instead ("after
you approve Commit changes"); generic example names (frontend / backend / the
docs site) and never framework scripts as the reader's code; no table rows in
`development/task-format.md`; status lines and exact tokens only on
`advanced` pages or in a closing `## Details` section; current-state only;
"Autonomous" not "auto-execution"; write files directly, never through
`tee | head`; gate `check` before and `record` after every write.

Each agent returns files changed, moved-fact rows, code-verified corrections
and open points. I review every diff before Step 3.

**Agent A: `shadow-agent.md`** (U-A1 → U-A2 → U-A3 → U-A4). Source of truth:
`.claude/skills/aitask-shadow/` (SKILL.md and its procedure files),
`aidocs/framework/shadow_agent.md`, the picker code under
`.aitask-scripts/monitor/` (concern parsing, trade-profile rendering,
rejection store).
- **New `skills/aitask-shadow.md`** (`depth: [advanced]`, shape of
  `skills/aitask-qa.md`/`aitask-explain.md`: intro, Usage, sections, Workflows
  link): shortcodes (full table + recognition rules); what each capability
  does in detail (explain, `>q`/`>qd`, `>t`, the five plan interrogations,
  error diagnosis → `/aitask-explore` offer, `>l` learner window); the
  implementation review (change sources, the four tiers with caps, angles and
  verdicts, tier selection incl. `shadow_impl_review_tier` and announcement,
  pending narration, the never-hidden rule); the finding format (impact vector
  vocabulary, mandatory worsen side, dispositions, ordering, cap order);
  recheck rounds and "Where this is heading" (preamble content, the fixed
  bottom-line rule, per-round copies and where they live); the concern block
  (markers, item syntax, trailer); rejection suppression (match rule,
  reported message, failure behaviour); profile selection
  (`default_profiles.shadow`). Each fact checked in the skill files.
- **Monitor reference `### The shadow concern picker`**: the picker rules
  listed in U-A2, checked in the picker code. Both TUI how-tos keep their
  steps and link here for the rules.
- **`shadow-agent.md` keeps** (how-to, `intermediate`): a short intro (goal;
  advisory, you answer prompts; link concept page); `## Launching a shadow`
  (`e` / `E`, from minimonitor or monitor, placement, one per agent, closes
  with its agent; relref links to both how-tos); `## Ask for what you need`
  (one bulleted list of jobs in plain words, each with its shortcode;
  re-read with `>f`, recheck with `>r`, minimonitor's `L` auto-loop; link the
  skill page for the full list and rules); `## Review the implementation`
  (heading kept **unconditionally**, with its text unchanged so the anchor
  `#review-the-implementation` stays; `execution-profiles.md` row 41 may still
  link it after U-A3b): when to use, pick a tier in one
  sentence each, the profile tier; `## Forward or reject the shadow's
  concerns` (press `c`, mark Space / `r` / `t`, confirm; rejected concerns
  stop coming back; link both how-tos and the picker reference);
  `## Advisory only` (kept, condensed, no staged contrast);
  `## Configuration` (three settings, the `default_profiles` example and the
  shipped `fast` value, checked); `**Next:**` footer kept.

**Agent B: `manual-verification.md` + `upstream-defect-followup.md`**
(U-B1 → U-B2 → U-B3, then U-B4). Source of truth:
`.claude/skills/task-workflow/{manual-verification,manual-verification-followup,auto-verification,upstream-followup}.md`,
`task-workflow/SKILL.md` Steps 3/8/9 and the planning child-creation text,
`aitask_verification_parse.sh`, `aitask_create_manual_verification.sh`,
`aitask_verification_followup.sh`, `aitask_archive.sh`
(`--with-deferred-carryover`), `aitask_create.sh` (gate stripping).
- **New `development/manual-verification.md`** (`depth: [advanced]`, shape of
  `development/premise-staleness.md`): the checklist section and line format
  with states; the parser subcommands and `convert`/`seed` refusal rules;
  where checklists are seeded (aggregate sibling, post-commit follow-up, the
  four candidate sources, the stub); the loop's batch-entry grammar and
  error rules; `manual_verification_mode` values; the run-record plan path
  and its two writing modes; the Fail helper (origin resolution order,
  `ORIGIN_AMBIGUOUS:` / exit 2, commit and file collection, the created
  task's fields, back-reference, `FOLLOWUP_CREATED:`); `verifies:`
  semantics; gates a manual-verification task can carry and why; archival
  with deferred items and the carry-over task. Checked in the scripts.
- **`manual-verification.md` keeps** (how-to, `intermediate`): intro (what it
  is for, link `/aitask-qa` for script-testable checks); `## Write a
  checklist` (the `## Verification Checklist` example with `- [ ]` items; a
  plain-bullet list is offered for conversion when picked; link the
  reference for the line format); `## Where checklists come from` (the two
  offers in plain words: when you split a parent into children, and after a
  task is committed, under the renamed heading. The workflow copy keeps the
  real skip conditions of the second offer (`manual-verification-followup.md`
  §2): it is not offered for a child task (the parent's split offer covers
  children), for a manual-verification task, or when an aggregate
  verification task was already created for the work in the same session; and
  `manual_verification_followup_mode: never` turns it off. The four candidate
  sources go to the reference. **Whenever U-B1 lands, this section, under
  whichever heading it has (the renamed one, or the old "Post-Implementation
  Follow-up (Step 8c)" text when U-B2 fell back), keeps a direct sentence
  link to the reference's seeding section** ("Which items the offer proposes
  and how the checklist is seeded: …"). So the old `follow-up-tasks.md:55`
  link still reaches the promised material in one step when U-B2 cannot run.
  If U-B1 falls back, the material stays in this section); `## Run a manual-verification task` (one numbered procedure: pick
  it; it runs on the current branch with no plan; answer the autonomous offer;
  work the items with Pass/Fail/Skip/Defer or type a batch such as
  `3 pass, 4 fail`; what Fail creates, in words; finish: all done → archived,
  deferred left → carry-over or stop and re-pick); `## Autonomous
  verification` (canonical heading kept; whole-list offer, per-item `auto`,
  the profile key in one sentence with link); See also. The end-to-end
  example is folded into the procedure; Tips that repeat steps are dropped.
- **`upstream-defect-followup.md`** (U-B4): intro (goal: a defect found in
  other code while fixing a bug becomes its own task); `## Record the defect
  in the plan` (the canonical bullet with a generic example such as
  `src/sync/queue.py:88 — retry counter never resets`, and `None`; what does
  not belong); `## Answer the offer` (after you approve "Commit changes",
  before the manual-verification offer; the prompt in plain words; never
  skipped by a profile; Yes creates a `bug` task grouped with its origin on
  the board, No leaves it in the archived plan); `## Details` (advanced: the
  missing/`None` re-read path, the seeded task's fields incl.
  `followup_kind: upstream_defect` / `followup_of`, and its body sections).
  Drops t660/t687 and the framework-script examples.

**Agent C: `risk-evaluation`, `qa-testing`, `explain`, `code-review`**
(U-C1 → U-C4). Source of truth:
`.claude/skills/task-workflow/{risk-evaluation,risk-mitigation-followup,planning,profiles}.md`,
`aitask_gate.sh`, `aitasks/metadata/gates.yaml`, `lib/profile_editor.py`,
`seed/profiles/*.yaml`; `.claude/skills/aitask-qa/`, `aitask-explain/`,
`aitask-review/` SKILL files and the explain scripts.
- **risk-evaluation**: intro (goal, two dimensions); `## Turn it on`, which
  states **both conditions together** (`lib/gate_ledger.py`
  `compute_active_gates` L851-884: active = the task's own `gates:`, else the
  profile's `default_gates`, intersected with the profile's `rendered_gates`,
  which defaults to `default_gates`):
  (1) the task declares `risk_evaluated`, either in its own `gates:` field or,
  when it has none, through the profile's `default_gates`; **and** (2) the
  profile you pick it with allows the gate, by listing it in `default_gates`
  (or in `rendered_gates` when the profile sets that key). In plain words, a
  task that declares the gate gets no risk evaluation under a profile that
  does not allow it, which is the case for the shipped `default` profile (no
  `default_gates`) and `remote` (`rendered_gates: []`) — checked against
  `seed/profiles/*.yaml` at edit time. The shipped `fast` profile meets both
  conditions for new tasks. Then: the Settings TUI Profiles tab "Gates" group;
  the gate also blocks archival until the plan has `## Risk` and both levels
  are set; a missing-verifier warning → `ait gates sync-registry`, status text
  left to `commands/gates`. Link `skills/aitask-pick/execution-profiles` for the
  configuration detail. The new `default_gates` / `rendered_gates` rows there
  state the intersection rule exactly; keep
  "The two risk dimensions", "The `## Risk` plan section" (fix the board
  link: point at the field's actual anchor), "Mitigations" (spawn before /
  spawn after / inline, propose-and-confirm, the plain inline rule), "Force
  re-verification"; See also with relref links. Destination: the
  execution-profiles rows (U-C1).
- **qa-testing**: intro without the argument list; one numbered procedure
  with a generic example (a `frontend` feature) inside it; tiers in one
  sentence each + link `skills/aitask-qa#three-tiers`; configuration kept
  short with links; "When to run" merged with Tips.
- **explain**: intro with the goal (cognitive debt in one sentence with the
  citation kept); one numbered procedure with a generic file
  (`src/billing/invoice.py`); "How It Works" → `skills/aitask-explain`
  (already-stated or moved) with run-dir rules → `commands/explain`;
  codebrowser section kept short; Tips use `ait explain-runs`.
- **code-review**: intro linking `concepts/review-guides`; one numbered
  procedure with a generic example (a `backend/` directory); guide
  management kept; Tips trimmed.

**Me: `workflows/_index.md`** (U-D), only where a description changes, and
each changed page's frontmatter `description`.

### Step 3: Feed lessons into the guide (last planned guide change)

Short additions to existing sections, only for what this group showed.
Candidates:
- in "Page types" (how-to growth signs): internal step numbers of a skill's
  procedure ("Step 8b") do not belong in user prose; name the moment the
  reader sees instead.
- in "How a subject spans levels": a skill's capability rules and output
  format go on that skill's `skills/` page (create it when missing); a TUI
  screen's rules shared by two TUIs go on the one reference page that owns
  the screen, and both how-tos link there.

U-G: `gate.sh claim` the guide (task-data context) before the edit,
`record` after. Keep the `## Reader levels` interface lines byte-identical
and each prose-rule bullet on one line. Run
`bash tests/test_docs_review_contract.sh`. Commit by path with
`aitask_task_commit.sh`.

### Step 4: Review under the final guide

An independent agent runs `/aitask-docs-review <every edited or created
page> --caller audit --budget 0` (seven sources, two new pages, changed
regions of each destination). Fix findings within the skill's invariants; a
cut fact gets a moved-fact row. Re-review each page a fix changed (no
link-check-only round). Record `level=… prose=… reader=…` and unresolved
findings per page.

### Step 5: depth

`grep -L '^depth:' website/content/docs/workflows/{manual-verification,shadow-agent,upstream-defect-followup,qa-testing,explain,risk-evaluation,code-review}.md`
is empty; the two new pages are `advanced`; destination depths unchanged.

### Step 6: Links

- `cd website && python3 check_links.py --build` exits 0.
- `python3 check_link_relevance.py`: open every reported target this child
  added or retargeted, plus `risk-evaluation.md:38`; record a verdict each.
- `bash tests/test_website_doc_lists.sh` (two new pages) and
  `bash tests/test_docs_vocabulary_coverage.sh`.
- Grep confirms each inbound anchor above still resolves or was retargeted.

### Post-phase (risk mitigations)

1. [moved_fact_survival_check] The claim-level survival check before the
   commit (method step 8), as in t2258_10:
   a. Re-create `scratchpad/removed_blocks.py` (block splitter, whitespace-
      collapsed exact match against each file's stored `base`). The file list
      is the gate's recorded edits (`last` ≠ `base`), plus a separate
      **created** list (state `created`). Cross-check against
      `git status --porcelain` and `./ait git status --porcelain`: a unit path
      git shows changed without a recorded edit, or a recorded edit git does
      not show, is investigated before continuing.
   b. One fresh sub-agent per file set (A, B, C, plus mine: index + guide),
      never the editor. Each gets the removed blocks of every file in its set
      verbatim, and the full current text of every file in the set. It
      classifies every claim as `preserved` (quote + page#section),
      `weakened` or `missing`.
   c. Fix every `weakened` / `missing` claim, or record it `corrected` (code
      evidence) or `dropped(reason)`.
   d. Run 2, after the fixes: **recompute** `removed_blocks.py` against each
      file's stored `base` (and the created list) for every file in the
      recorded-edit list. The run-2 input is (i) the claims fixed in (c) and
      (ii) every block that appears in the recomputed list but not in run 1's
      list (a passage a fix newly removed), plus (iii) for each block a fix
      edited, its run-1 text, so a weakened passage is compared with its
      original. A fresh independent agent per file set classifies them as in
      (b). Record per file: claims, preserved, fixed, corrected, dropped, and
      the run-2 counts (fixed-claim checks, newly removed blocks checked).
   e. A page changed in (c) or by run 2's fixes goes back through Steps 4 and
      6. **Before the commit, recompute once more**: any removed block absent
      from every earlier run's list (e.g. from a Step 4 re-review fix) gets a
      run-3 classification by a fresh agent, and the loop repeats until the
      recompute adds nothing new.
   f. **Re-validate earlier verdicts against the final text.**
      **Claim identity comes from frozen text, never from a recomputed list.**
      - A block's id is `<file>@<origin>#<ordinal>`, where `<ordinal>` is the
        block's position in the splitter's output for the frozen `<origin>`
        text, and the id is stored with the block's content hash. `<origin>`
        is `base` for blocks of the stored `base` blob, which is frozen at
        `claim` time and never rewritten. For a passage that exists only in
        working text (any block of a created page, or a block an earlier
        pass wrote), `<origin>` is a **pre-pass snapshot** `preP`.
      - **Pre-pass snapshots are taken before every edit pass, not at
        classification time.** Immediately before pass P starts writing (the
        survival fix pass (c), each Step 4 fix pass, each run-2/run-3 fix,
        and any later fix), copy the current working text of every file in
        the recorded-edit and created lists to
        `scratchpad/survival/snap/<file>.preP` (never rewritten), and record
        P in `snap/passes.log`. The first snapshot, `pre1`, is taken before
        the first fix pass. It is exactly the text run 1 reviewed, so a
        created page's run-1 passages have a frozen source.
      - After pass P, the splitter also diffs each `preP` snapshot against
        the current text. A block present in `preP` and missing or changed
        now is a working-only removal or edit with id
        `<file>@preP#<ordinal>`, even when no run has classified it yet. The
        comparison text for run 2's item (iii) ("its run-1 text") is that
        block in `preP`. A later removal elsewhere never changes an existing
        id, because ordinals refer to the frozen origin, not to the list of
        removals.
      - A claim's id is `<block id>/c<k>`, where `k` is assigned once, when
        the claim is first classified, and stored with the claim's text.
      - Reclassification hands each agent the claim ids and texts verbatim.
        The agent returns them unchanged and never mints a new id for an
        already-classified claim. New ids are minted only for blocks never
        classified before.
      - `revalidate_verdicts.py` first checks integrity: every block id
        resolves in its frozen origin, and its content hash matches. Two
        different claim texts under one id stop the run. A mismatch is a
        defect to fix before any verdict is trusted.

      Every verdict is appended to
      `scratchpad/survival/verdicts.jsonl` as `{claim_id, run, verdict,
      destination file#section, verbatim quote}`, where `verdict` is one of
      `preserved` / `weakened` / `missing` / `corrected` / `dropped`, and
      `corrected` / `dropped` carry their evidence or reason instead of a
      quote. **For the final check only the newest record per `claim_id`
      counts** (highest `run`, then latest line); earlier records are history
      and are never re-checked. Before the commit (after the last edit to any
      file, including created pages), a scratchpad `revalidate_verdicts.py`
      takes that newest-per-claim set:
      - newest `preserved` → its quote must still occur (whitespace-collapsed)
        in the final text of its destination file; otherwise the claim is
        **reopened**, wherever its destination is (source, edited destination
        or created page);
      - newest `corrected` / `dropped` → final; not re-checked by quote;
      - newest `weakened` / `missing` → an unresolved claim; the commit is
        blocked until a later record resolves it.
      A fresh independent agent reclassifies each reopened claim against the
      final text of the whole file set, and its new record supersedes the old
      one under the same `claim_id`. Weakened or missing → fix, then repeat
      (d)–(f) for that fix. The commit runs only when the recompute adds
      nothing, no newest record is reopened and none is `weakened` /
      `missing`. Record the reopened count per file.

### Step 7: Ledger close-out

Re-check each ledger entry as a whole unit with the Step 1 gate. Every file
passes → run the unit here through the full late loop (gate, edits incl.
held-back renames/retargets, Step 4 review, Step 5, Step 6, post-phase runs).
A file this task edited diverged from `last` → stop and ask the user. Still
dirty → create a child of t2258 with `--no-sibling-dep` named
`audit_deferred_pages_workflows_review_quality` carrying each pending unit
(files, the dirty file, the owed cut, renames/retargets, the inventory row
and design).

**Commit gate:** for every edited or created file, `gate.sh check` passes;
the diff against `base` shows each unit fully applied or fully in fallback;
commit by path only (`git commit -- <site files>` for the code branch,
`aitask_task_commit.sh` for the guide and plan). Never `git restore` in this
shared worktree.

Final Implementation Notes record each ledger entry's outcome (`audited` /
`follow-up t2258_<n>`) or "ledger empty".

## Skipped-page ledger

| Unit | Files | Dirty file(s) and reason | Dirty state seen | Fallback applied |
|---|---|---|---|---|
| (none at planning; `commands/task-management.md` is excluded from every unit, dirty from t2370) | | | | |

## Moved-fact table

(source#section → fact → destination#anchor → outcome; filled from the
agents' reports and the survival check.)

## Verification

- This plan holds the inventory, the moved-fact table, the survival counts
  and the ledger outcomes.
- `check_links.py --build` exits 0; `test_docs_review_contract.sh`,
  `test_website_doc_lists.sh`, `test_docs_vocabulary_coverage.sh` pass.
- Every leaf page in the group has `depth:`.
- Every inbound anchor listed above resolves, or its links were retargeted in
  the same unit; `follow-up-tasks.md:55` reaches both the renamed heading
  (the offer) and the page that now holds candidate discovery and seeding.
- `risk-evaluation.md` states both conditions (task declaration and profile
  allowance) in its setup section; `manual-verification.md` keeps the three
  structural skip conditions and the `never` key.
- Every survival-recompute after the last edit adds no unclassified removed
  block, and `revalidate_verdicts.py` reopens no verdict against the final
  text.
- If U-B2 fell back, the old manual-verification heading still holds a direct
  link to the reference's seeding section.
- `workflows/shadow-agent.md#review-the-implementation` resolves.
- No file was written by two owners in Step 2 (the ownership lists are
  disjoint; U-A3b ran after Agent C's last `record`).
- No group page uses internal step numbers, framework scripts as example
  code, or the retired `risk_evaluation` key; `execution-profiles.md`
  documents `default_gates` instead of it (or the ledger says why not).
- Each new page exists at `advanced`, is listed in its section index, and was
  reviewed, link-checked and survival-checked; if its unit fell back, no page
  links to it.

## Post-implementation

Step 9: review; commit the site files as
`documentation: Audit and restructure the review and quality workflow pages (t2258_11)`;
commit the guide and plan by path; archive.

Step 8e notes, if the facts still hold: t2258_5 (the new monitor-reference
picker section and the retargeted TUI how-to links), t2258_6 (new
`skills/aitask-shadow.md`, the execution-profiles row fix, any
`--verifies` gap on `commands/task-management.md`), t2258_7 (new
`development/manual-verification.md`).

## Risk

### Code-health risk: medium
- Restructuring could lose a rule, condition or exception while about 500
  lines of detail move onto two new pages and about ten destinations ·
  severity: low (residual, addressed by inline post-phase
  moved_fact_survival_check) · → mitigation: inline post-phase
  moved_fact_survival_check
- A renamed heading breaks an inbound anchor silently (11 anchored inbound
  links). Bounded by the keep-or-retarget rule, the pre-rename grep and the
  link check · severity: low · → mitigation: none
- A unit could land half-applied when one of its files is dirty from another
  session (t2370 already holds `commands/task-management.md`). Bounded by the
  per-unit gate, the defined fallbacks and the whole-unit commit gate ·
  severity: low · → mitigation: none
- Two of this task's own editors could write one file and mask each other
  through the whole-file snapshot. Bounded by single-owner file lists and the
  sequenced U-A3b handoff · severity: low · → mitigation: none
- A survival fix could remove or weaken another passage. Covered by the
  run-2 recompute and the pre-commit recompute loop · severity: low
  (residual, addressed by inline post-phase moved_fact_survival_check) ·
  → mitigation: inline post-phase moved_fact_survival_check
- Edits land on pages later siblings own (t2258_5 TUIs, t2258_6 skills,
  t2258_7 development). Bounded by region-limited edit permissions and the
  Step 8e notes · severity: low · → mitigation: none

### Goal-achievement risk: medium
- Moved facts may be stale (two fact errors already found: the retired
  `risk_evaluation` toggle and the manual-verification "worktree" step).
  Copying a wrong fact onto an `advanced` reference page makes it look
  authoritative. Each moved fact is checked in code and recorded `corrected`
  when wrong · severity: medium (residual: the survival check confirms
  preservation; only the per-fact code check confirms correctness) ·
  → mitigation: inline post-phase moved_fact_survival_check
- Where the shadow picker rules land (the monitor reference, shared by both
  TUIs, since minimonitor has no reference page) and the two new pages are
  judgement calls the user reviews at plan approval · severity: low ·
  → mitigation: none

Reassessment after the inline post-phase: both levels stay **medium**. Code
health stays there because of its blast radius, and goal achievement because
correctness rests on the per-fact code checks.

### Planned mitigations
- timing: post-phase | name: moved_fact_survival_check | type: test | priority: medium | effort: medium | inline_risk: low | added_complexity: low | addresses: code-health restructure fact loss (sources and destination consolidations); goal-achievement stale moved facts | desc: claim-level comparison of every removed block (sources and edited destinations) with the current file set by an independent sub-agent, before commit
