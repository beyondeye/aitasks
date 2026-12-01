---
Task: t2258_13_audit_workflows_screen_recordings.md
Parent Task: aitasks/t2258_doc_audience_levels_and_readable_prose.md
Sibling Tasks: aitasks/t2258/t2258_*_*.md
Archived Sibling Plans: aiplans/archived/p2258/p2258_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-11-30 17:33
---

# t2258_13: Workflows audit, Screen Recordings group

## Context

This child was split from t2258_4 at its planning (2026-11-12). It audits the
nine pages of `website/content/docs/workflows/screen-recordings/` (755 lines)
against the level model in `aitasks/metadata/doc_update_guide.md`, and reviews
them with `aitask-docs-review`. The binding method is the task body's "Method
(binding)". It is the **last workflows child**, so it also owns the
section-wide `depth:` check (t2258_4 plan, P4:155-157).

The plan reuses the t2258_11/12 machinery: change units behind a per-file
snapshot gate, restructure agents on disjoint file sets working from one brief,
an independent review, and a claim-level survival check with frozen-origin
claim ids. The scratchpad tools from t2258_12's session
(`/tmp/claude-1000/-home-ddt-Work-aitasks/dea7e28b-e112-4dbb-bf97-6c6bcfe26f16/scratchpad/`:
`gate.sh`, `removed_blocks.py`, `revalidate_verdicts.py`, `coverage.py`) are
copied into this session's scratchpad at Step 1. If they are gone, rebuild them
from the descriptions in `p2258_11` (post-phase a–f) and `p2258_12` Step 1.

## Verification of the existing plan (verify path, 2026-11-30, main @ 30ebd1ec8)

The pending plan was a skeleton (right steps, no inventory or design).
Checked against the tree:

- **Shared-file gate at planning.** All nine pages,
  `skills/aitask-screen-recording.md`, `workflows/_index.md` and the guide are
  clean (`git status --short`, `./ait git status --short`). The only dirty
  files in the worktree are `.codex/config.toml`, `CLAUDE.md` and `.mark`,
  none of them in scope. The gate runs again before every unit.
- **The skill page already states most of the mechanism.**
  `skills/aitask-screen-recording.md` (479 lines) carries every flag with its
  default, the image-folder rules, the output layout, `frames.tsv`,
  `tiles.tsv`, the time-basis table, the `pick` copy-block semantics and a
  65-row warnings table. Most behaviour detail on the workflow pages is
  therefore **already-stated** and can simply be cut. A few facts exist only
  on the workflow pages and must move first (the U-S list below).
- **Level of the destination (plan review 2026-11-30, concern 1).** The skill
  page is `intermediate` (`:7`). The guide keeps status vocabularies, output
  forms and outcome tables off `intermediate` pages (`doc_update_guide.md:74-84`),
  and a helper's printed output that the site tells readers to read is public
  architecture for an `advanced` page (`:176-183`). Facts of that kind that
  exist only on the workflow pages (the printed pick reasons, the triage
  detector settings and output forms, the `anim` geometry-kind outcome table,
  the duration definitions and the time-basis worked example with its
  `fit.json` fields) therefore get a new focused `advanced` page,
  `development/screen-recording-analysis.md` (guide `:168-171`), and not the
  skill page. Only `intermediate`-level facts (the `pick` keys, the
  status-bar share, the `creation_time` caveat) go on the skill page. The skill
  page's existing `advanced` material is t2258_6's (Step 8 note).
- **Reverse dependency.** The skill page's time-basis section ends "The
  animation walkthrough has a worked example" (`:361`). The guide says a
  reference page links to a how-to for steps, never for its own rules. The
  worked example moves next to the rule.
- **Inbound anchors** (grep of `website/content aidocs .claude/skills`):
  `animation#slowed-capture` (from the skill page `:361` and
  `recording-tips.md:39`), `bug-report#6-audio-and-logs`
  (`recording-tips.md:46`), and `exact-frames#3-check-the-cost-before-reading`
  (`hand-edited-images.md:70`). Each source and its linking page have the same
  owner below, so a renamed heading is retargeted in the same unit. Re-grep
  before any heading rename.
- **No main-concept page.** Every page stays `intermediate`, so `--budget 0`.
- **Section-wide depth check (run at planning).** Every leaf page under
  `workflows/` (43) has `depth:`. So do both `_index.md` pages that carry
  content of their own (`screen-recordings/_index.md`,
  `contribute-and-manage/_index.md`). `workflows/_index.md` has none, which is
  allowed: it is a list of links with one-line group intros, and the guide says
  such an index may leave `depth` out. t2258_7 owns that page and the
  depth-required check. The check runs again at close-out.
- **Guide fact error.** "Known footgun: the workflows `_index.md` body list"
  (`doc_update_guide.md:313-314`) names four groups ("Tasks / Parallel /
  Review & Quality / Git"). The index has seven: those four plus Screen
  Recordings, Reporting and Maintenance. In the index the HTML comment at
  `workflows/_index.md:10` says "six groupings". That page is t2258_7's, so
  this child sends a note there and does not edit it.
- **Index links.** Four bullets in the Screen Recordings group of
  `workflows/_index.md` (`:57,58,60,65`) use relative links. They become
  `relref` (CLAUDE.md prefers it).

### Plan review by the user (2026-11-30), four concerns, all confirmed

1. **Reference placement (blocking).** Confirmed: the skill page is
   `intermediate`, and the guide keeps printed vocabularies, output forms and
   outcome tables off that level. Fixed: a new `advanced`
   `development/screen-recording-analysis.md` (U-N) holds them; the skill
   page gets only `intermediate` facts and links to U-N; each walkthrough
   links the U-N section in the same edit as the cut (Step 1 conditional-cut
   rule).
2. **Late destination fallback (blocking).** Confirmed: a late U-S run would
   add the destination text without reopening the dependent cuts. Fixed: the
   retained-passage ledger (`retained.tsv`, `check_retained.py`), and a Step 7
   rule that a late destination reopens its dependent source cuts, or carries
   them into the deferred child.
3. **Partial unit claims (blocking).** Confirmed in `gate.sh`: `claim` writes
   `base`/`last` at once, and nothing marks whether `record` ever ran. Fixed:
   `probe` (read-only) before any claim, all-or-nothing unit start, a
   `written` marker set by `record`, and `refresh` for never-written claims
   only; written files keep the divergence stop.
4. **Parent index audit (blocking).** Confirmed: Step 4's set left out
   `workflows/_index.md`. Fixed: it is reviewed when U-D changes it, scoped
   to the Screen Recordings bullets.

### Plan review by the user (2026-11-30), round 2, three concerns, all confirmed

5. **Existing advanced facts (blocking).** Confirmed: the exact-frames and
   pick-frames designs cut `advanced` facts that the skill page already
   states (the image-tier limits, `OPEN:` / `PAGE:`, and others), while the
   cut rule required a U-N link for every `advanced` fact. Fixed: the Step 1
   **fact classes** table. A fact the skill page already states cites that
   section as its owner (class A, `already-stated`, with the level owed to
   t2258_6). Only facts stated nowhere else move to U-N (class B) or U-S
   (class C). The class-A list is enumerated per page, and the Step 8 note
   hands it to t2258_6 so that a later move retargets the links.
6. **Worked-example link (blocking).** Confirmed: the skill page's links to
   U-N lived inside U-S, so a deferred U-S failed the Verification, and a
   late U-N never reopened them. Fixed: a separate link unit **U-L**, which
   runs only when U-N has landed and the skill page passes its gate. It is
   tracked in `retained.tsv` as `link` rows and reopened in Step 7 whenever
   U-N or the skill page becomes available. The Verification accepts a
   recorded `deferred` outcome. The walkthrough's worked example is cut only
   after U-L has retargeted `:361`, which promises it.
7. **New-page claim retry (blocking).** Confirmed: `refresh` needs HEAD
   content, and an `expect-absent` path that is still absent has none. Fixed:
   `refresh` takes only `existing` unwritten claims. An `expect-absent` claim
   is kept while its path stays absent and untracked. A path that another
   session has created stops for an ownership decision (Step 7 table), and is
   never adopted automatically.

### Plan review by the user (2026-11-30), round 3, three concerns, all confirmed

8. **First-pass link gate (blocking).** Confirmed: on the normal path U-L
   starts on the skill page U-S has just edited, so a HEAD `probe` fails and
   U-L would defer itself. Fixed: every unit start, the first pass included,
   evaluates each file by its gate state (Step 7's revalidation table), and a
   file this task already wrote is checked against `last`, never against
   HEAD.
9. **Committed link targets (blocking).** Confirmed: quotes and anchors were
   checked against the live skill page, which could carry another session's
   uncommitted text. Fixed: each cut is checked against the destination's
   **shipping version** (this task's `last` if it commits the file, else
   `HEAD`) with `check_citations.py`; a missing fact or anchor keeps the
   passage pending. When a destination is dirty from another session at
   commit time, the link check also runs on a scratch copy of the shipping
   tree.
10. **Link review scope (blocking).** Confirmed: Step 4 reviewed only U-S's
    regions. Fixed: it covers every region U-S or U-L changed, whichever
    landed, including when one lands late.

### Plan review by the user (2026-11-30), round 4, one concern, confirmed

11. **Citation section match (blocking).** Confirmed: the check accepted the
    quote anywhere in the destination and the anchor separately, so a review
    edit that moved the quote to another section would pass both this check
    and the Hugo link sweep. Fixed: `check_citations.py` reads the link's
    actual fragment from the walkthrough's shipping version and requires the
    quote to lie inside the section that fragment names, in the destination's
    shipping version. It runs after every fix pass (Step 4 and the survival
    loop), not only before the cuts and at the commit gate.

## Inventory (measured at 30ebd1ec8, before any edit)

rows/em/bold/### = table rows, em dashes, bold spans, `###` headings. AP =
Diátaxis anti-pattern. "skill" = `skills/aitask-screen-recording.md`.

| Page | Lines | rows/em/bold/### | depth | Type | Verdict | Violations |
|---|---|---|---|---|---|---|
| `animation` | 138 | 21/9/19/0 | intermediate (kept) | how-to | **restructure** | AP2/AP5. "How it measures" explains the analysis steps (mechanism). The geometry-kind table is an outcome table, not on the skill page. "Isolate one element" is a symptom→fix table that repeats the skill's warnings and known limits. The worked example is a 5-row time-basis table that restates the skill's table. "Precision" repeats the skill's known limits. "Before you start" repeats recording-tips. Prose: "differ on purpose", bold for emphasis ("**Implement the fitted duration.**"), em dashes. |
| `bug-report` | 93 | 14/14/11/0 | intermediate (kept) | how-to | **restructure** | The pick-reason table is a vocabulary of printed tokens, and not on the skill page. The `timeline.tsv` column list is already on the skill page. "Narrow a noisy run" is a symptom→fix table (guide's how-to growth sign); the status-bar "3–4 %" fact is only here. `creation_time` reliability is only here. Prose: "**These are often the bug — look at them**", em dashes. Keeps: the report procedure, log alignment (decisions), and the bug-inside-an-animation hand-off. |
| `pick-frames` | 89 | 9/0/11/0 | intermediate (kept) | how-to | **restructure** | The key table is a full keyboard reference, which the skill page lacks (it moves there; the how-to keeps the keys its steps use). The snapshot/hash detail and the region-mapping rules are already on the skill page. "No display" uses status lines (`OPEN: not opened:`, `PAGE:`), which are already on the skill page. Keeps: the viewing range versus measurement decision. |
| `hand-edited-images` | 83 | 0/0/11/0 | intermediate (kept) | how-to | **restructure** (condense) | The name-suffix grammar, label anatomy, output files, cell layout and the "What the summary warns about" list are all already on the skill page (`sheet`, `tiles.tsv`, warnings). Keeps: extract, edit (keep the time at the start of the name), build sheets, hand back. |
| `image-sequences` | 81 | 0/0/11/0 | intermediate (kept) | how-to | **restructure** (condense) | "How the timing is derived", the gap warning string, the uncertainty rules and "Mixed sizes and formats" are already on the skill page (Image folder input, warnings). The summary's `input:` line example is only here. Keeps: when to use it, extract and curate, run, and what to do about a gap or an unreliable fit. |
| `exact-frames` | 72 | 5/0/1/0 | intermediate (kept) | how-to | **restructure** (condense) | `--at` / `--range` semantics, pts rounding, the token-tier table, the `frames.tsv` columns, cap continuation and frame-size changes are all already on the skill page. Keeps: find the moment, extract, budget before reading (one sentence plus a link), map a region back, continue past the cap. |
| `hang-black-silence` | 71 | 5/5/8/0 | intermediate (kept) | how-to | **restructure** | The detector-settings table (noise floors, `pic_th`/`pix_th`) is an outcome table, and the values are not on the skill page. "Ends that were not observed" lists output formats and `run.json` fields; the summary's `≥ … (span ended)` form and the analysed-span rule are only here. "Why every black interval is represented" is behaviour detail, mostly already-stated. Keeps: the freeze-versus-hang judgement, the dark-screen caveat, variable frame rate and narrowing with `--range`. |
| `_index` | 64 | 9/12/4/0 | intermediate (kept) | overview | **minor** (condense) | Every page is linked twice: once in the mode table, again in "Walkthroughs". Hang and Recording Tips are missing from the table. "Read the results in order" repeats the skill's Step-by-Step. "More use cases: Further walkthroughs are added here as the skill grows" writes about the page. Em dashes. |
| `recording-tips` | 64 | 0/1/14/0 | intermediate (kept) | how-to | **minor** | The opening "A good recording beats any amount of analysis" is a saying that sounds deep. The log-alignment caveat duplicates bug-report. The `animator_duration_scale` block duplicates animation#slowed-capture; this page keeps the capture side and links the analysis side. Bold run-in labels on every bullet: keep (they are labels of a tip list) but drop decorative bold. |

**Retags:** none. The reader of every page has used aitasks and now hands the
agent a recording, which is the `intermediate` persona. No page carries
`advanced` detail once the moves below land. The new
`development/screen-recording-analysis.md` is `advanced`.

## Steps

### Step 1: Shared-file gate and tools

Copy the four tools into this session's scratchpad and check that each runs
(`--help`, or a dry `status`). The guide goes through `./ait git`
(task-data context).

**Gate extensions (plan review 2026-11-30, concern 3).** The copied `gate.sh`
writes a claim's `base` and `last` at once and records nothing about whether
the file was ever written. A unit that claims its first file and then finds a
later file dirty would leave a claim on a file it never wrote. At close-out a
fresh `claim` returns `already-claimed`, and `check` against the old snapshot
calls a clean commit by another session a divergence. Three changes to the
scratchpad copy, before first use:
- **`probe <file>` / `probe-new <file>`**: read-only, no state written.
  `probe` prints `GATE_OK:probe` when the file exists and is clean at HEAD
  (the same test as `claim`: `diff --quiet HEAD` and an empty
  `status --short`), else `GATE_FAIL:dirty-at-head` / `GATE_FAIL:missing`.
  `probe-new` prints `GATE_OK:probe-new` when the path is absent and
  untracked (the `claim-new` test), else `GATE_FAIL:exists`.
- **`record` also writes a `written` marker** in the claim directory. The
  marker is never removed. `status` prints `written` / `unwritten` as a
  fourth column.
- **`refresh <file>`**: only for a claim in state **`existing`** and
  **without** the `written` marker. It requires the file to pass `probe`
  now, then replaces `base` and `last` with the current HEAD content and
  prints `GATE_OK:refreshed`. It refuses a `written` claim
  (`GATE_FAIL:written:<file>`): a file this task wrote keeps the divergence
  stop, and `check` against its `last` stays the only test. It also refuses
  any `expect-absent` / `created` claim (`GATE_FAIL:not-existing:<file>`);
  those follow the Step 7 new-path table, never `refresh`.
- **`release-unused <file>`** (from t2258_12's Step 7): removes only an
  `expect-absent` claim with no `written` marker, no `base` / `last`, whose
  path is not in this task's commit pathspec and is not the target of a link
  this task added. Anything else prints `GATE_FAIL:not-unused`. It never
  touches the file at that path.

**Unit start, all or nothing, state-aware (plan review round 3, concern 8).**
Every unit start, on the first pass and at the Step 7 close-out alike, uses
the **revalidation table** in Step 7. It runs in two phases:
1. **Evaluate (read-only).** For every file the unit will write, take the
   row that matches its `gate.sh status` entry: `probe` / `probe-new` for a
   file with no entry or an unwritten claim; `check` against `last` for a file
   this task already wrote (`written`). A file this task already wrote is
   therefore never tested against HEAD. On the normal path, U-L starts on the
   skill page that U-S has just edited, so its row is `check`, which passes.
2. **Apply.** Only when every file's evaluation passes does the unit run the
   table's actions (`claim`, `claim-new`, `refresh`, or nothing for a
   `written` file). If any evaluation fails, the unit claims and refreshes
   nothing, applies its fallback and enters the skipped-page ledger. A
   `written` file that fails its `check` stops for the user, as in the table.

After that, `check` runs before every write and `record` after it.

| Unit | Owner | Files | Content | Fallback when a probe fails |
|---|---|---|---|---|
| U-N | agent S (first) | new `development/screen-recording-analysis.md` | **destination only:** the `advanced` facts (Step 2a, part 1), each checked in code with file:line | the page is not created; every source keeps its U-N-dependent passages (retained-passage ledger below) |
| U-S | agent S (after U-N reports) | `skills/aitask-screen-recording.md` | **destination only:** the class-C (`intermediate`) facts (Step 2a, part 2) | nothing moves to the skill page; the sources keep their U-S-dependent passages |
| U-L | agent S (after U-N and U-S report) | `skills/aitask-screen-recording.md` | **link updates only**, run only when U-N has landed and the skill page passes its gate: links from the owning skill sections to U-N's sections, and the `:361` sentence retargeted to U-N's worked example (Step 2a, part 3) | not run; each link is a `link` row in `retained.tsv` (`retained`, or `deferred:<reason>`), and the walkthrough keeps the worked example that `:361` promises |
| U-A | agent A | `bug-report.md`, `hang-black-silence.md`, `recording-tips.md`, `screen-recordings/_index.md` | how-to rewrites (designs below); each cut is conditional on its destination | the unit is `deferred` and recorded in the ledger |
| U-B | agent B | `animation.md`, `exact-frames.md`, `hand-edited-images.md`, `image-sequences.md`, `pick-frames.md` | how-to rewrites (designs below); each cut is conditional on its destination | same |
| U-D | me | `workflows/_index.md` | Screen Recordings bullets: relref for the four relative links; text changes only where a page's description changes | leave the bullets |
| U-G | me | `aitasks/metadata/doc_update_guide.md` | correct the footgun group list; Step 3 lessons | the lessons go to Final Implementation Notes for t2258_8 |

**One writer per file.** U-N, U-S and U-L land (or report their fallbacks)
before A and B start; agent S runs them in that order and is the only writer
of the skill page and the new page. Then A and B run in parallel on disjoint file lists, which I
assert before launching. A and B read the destinations but never write them.
If a rewrite needs a destination fact that U-N or U-S did not add, the agent
leaves that passage in place and reports it. I then add the fact in a
follow-up pass on the destination (gate `check`, then a `preP` snapshot)
before the passage is cut.

**Fact classes (plan review round 2, concern 5).** Every fact a walkthrough
cuts falls into exactly one class, recorded in its moved-fact row:

| Class | The fact is… | Owner it cites | Cut requires |
|---|---|---|---|
| A | already stated on the skill page, at any level | that skill section, `already-stated (owner: skill#section)`; if the fact is above `intermediate`, the row adds `level owed: t2258_6` | the quoted skill sentence, and a link from the walkthrough to that skill section |
| B | stated nowhere else, and `advanced` (a printed token, an output form, an outcome table, an output-file field) | the U-N section | U-N landed, the quoted U-N sentence, and a link from the walkthrough to that U-N section in the same edit |
| C | stated nowhere else, and `intermediate` | the skill section U-S added it to | U-S landed, the quoted skill sentence, and a link to that section |

Class A is the existing owner by the guide's rule that a skill's own rules go
on its skill page (`doc_update_guide.md:198-199`). This task does not re-level
that page (t2258_6 does), and adds no `advanced` text to it. U-N holds only
class B, so it never duplicates the skill page. The class-A facts the designs
cut are listed here, so the cut rule and the designs agree (each is checked
against the skill page at edit time; a fact the skill page turns out not to
state becomes class B or C):

| Walkthrough | Class-A facts cut (skill section) |
|---|---|
| `exact-frames` | `--at` / `--range` semantics, pts × time base selection and the rounded names (`### frames`); the image-tier limits and token cost (warnings table, "Image budgets"); the `frames.tsv` columns and mapping formula (`### frames.tsv`); the cap and its continuation, `cap_hit` / `omitted` (warnings table, Output layout → `frames`); frame-size changes (Output layout) |
| `pick-frames` | the snapshot into `src/` and hashing, the region SHA-256 rule, the copy-block line semantics, the remembered selection (`### pick`); `OPEN:` / `PAGE:` and the openers (`### No display`, warnings table) |
| `hand-edited-images` | the name-suffix grammar, label anatomy, layout and Gaps (`### sheet`); `tiles.tsv` and output files (`### tiles.tsv`, Output layout → `sheet`); the summary warnings (warnings table) |
| `image-sequences` | the timing rules, the gap heuristic and its uncertainty, `fits_reliable`, mixed sizes and pixel formats (Image folder input, warnings table) |
| `bug-report` | the `timeline.tsv` columns (Output layout → `bug`); the crop, `--roi`, `--decimate`, `--range` and `--max-frames` options (Options) |
| `hang-black-silence` | the cap warning text, `cap_hit` / `black_images_omitted`, the black-frame ranking and `shown_for_s` of a dropped black frame (Options → `bug`, Output layout → `bug`, warnings table) |
| `animation` | `--signal` and the `p_edge` / `p_blend` columns (Options → `anim`); the `--time-scale` field list (Time basis table); travel spread, full-screen push, tiny motion and fade-with-move (warnings table, Other known limits); the ±1 frame precision (Other known limits) |

**Shipping version of a destination (plan review round 3, concern 9).**
Every quote and anchor a cut relies on is checked against the version of the
destination that will ship with the walkthroughs, never against the live
file:
- a destination this task wrote and will commit (gate state `written`, and
  `check` passes) ships as this task's recorded `last`, the version Step 4
  reviewed;
- any other destination (never written by this task, or left out of the
  commit because another session has it dirty) ships as `git show
  HEAD:<path>` (the committed version), whatever the working tree shows.

A scratchpad `check_citations.py` reads `cuts.tsv` (one row per cut fact:
source file, class, destination path, the quoted destination sentence, and
the text of the walkthrough link that cites it). For each row it uses the
shipping versions of **both** files, chosen as above (it reads `gate.sh
status` and the gate's `last`; the walkthrough's shipping version is its
`last`):
1. it finds the cited link in the walkthrough's shipping text by its link
   text and takes the link's **actual** target page and `#fragment` (never a
   value recorded earlier). A class-A or class-B citation must carry a
   fragment;
2. it splits the destination's shipping text into sections: each heading
   (`##` to `####`) owns the lines up to the next heading of the same or a
   higher level, and its anchor is Hugo's slug of the heading text (the same
   slug rule the existing links use);
3. it asserts that the fragment names a section and that the quoted sentence
   lies **inside that section** (plan review round 4, concern 11). A quote
   found only in another section fails, naming the section that does hold it. When the shipping version lacks the
fact or the anchor, the cut is not made: the passage stays, as a `passage`
row in `retained.tsv` waiting on that destination (or, if the cut was
already made, it is restored from the source's `last`-before-cut snapshot in
the same pass). `check_citations.py` runs before each agent's cuts are
accepted, after every Step 4 and survival fix pass (a review edit can move a
sentence or rename a heading on either side), and again at the commit gate,
and must exit 0.

**Cuts are conditional on their destination, and on the link to it.** A
source passage is cut only when the requirements of its class are met (table
above), checked against the shipping version, and, as in t2258_12, every
inbound link whose text promises that passage has been retargeted. The one such link in this group is the skill
page's `:361`, which promises the walkthrough's worked example: that example
is cut only after U-L has retargeted `:361`.

**Retained-passage ledger (plan review 2026-11-30, concern 2).** Every
passage that a source keeps only because its destination unit fell back gets
a row in `scratchpad/retained.tsv`: kind (`passage` / `link`), unit, file,
row id, a distinctive sentence (recorded at edit time: the passage's for a
`passage` row; the link text to add or the `:361` sentence for a `link`
row), the units it waits for (`U-N`, `U-S`, `U-L`), and a status (`retained`
/ `cut` (passage) or `linked` (link) / `deferred:<reason>` /
`deferred:t2258_<n>`). A scratchpad `check_retained.py` asserts each row
against the files:
- `retained`: a passage's sentence is still in the source; a link is not
  yet on the skill page (and, for `:361`, the walkthrough still has the
  worked example);
- `cut`: the sentence is gone from the source, the destination contains the
  quoted fact sentence, and the source links the destination section;
- `linked`: the skill page carries the link to the U-N section (for `:361`,
  the sentence targets U-N's worked example and no longer names the
  walkthrough);
- `deferred:…`: the passage is still in the source or the link is still
  missing, and the reason (the dirty file and the state seen) or the named
  child's task file is recorded.
The commit gate requires it to exit 0, and Final Implementation Notes list
every row that is not `cut`. I also keep `scratchpad/unit_outcomes.tsv`
(unit → `landed` / `fallback` / `deferred`), which the Verification reads;
no check infers a unit's outcome from the files.

### Step 2a: U-N and U-S — destinations (agent S)

Source of truth: `.aitask-scripts/screen_recording/video_prep.py`,
`vp_core.py`, `vp_pick.py`, `pick_ui.js`, `pick_logic.js`, and the helper's
`<mode> --help`. Each fact is checked in code before it is written, and a
wrong one is recorded `corrected`.

**Part 1 — U-N: new `development/screen-recording-analysis.md`** (class B
facts only; for anything the skill page already states, U-N links the skill
section instead of restating it).
Frontmatter: title "Screen Recording Analysis Reference", linkTitle "Screen
Recording Analysis", a weight free between the existing pages (for example
`68`), a one-sentence `description`, `depth: [advanced]`. Shaped like
`development/contribution-check.md`: an opening paragraph that says what the
page covers and links the skill page (options, output layout, warnings) and
the Screen Recordings workflows (steps). One `##` section per subject, so
each walkthrough can link its own section:

1. `## Bug mode: pick reasons` (from bug-report step 2): `start`/`end`,
   `state` (`--min-dwell`), `motion` (one per `--interval`; an ordinary short
   transition is not sampled), `brief` (`--brief-max`), `black` (the first
   frame of a blackdetect interval), and what "shown for" measures. The
   `timeline.tsv` `why` column carries these tokens.
2. `## Bug mode: freeze, black and silence detection` (from
   hang-black-silence): freezedetect with a −60 dB noise floor and
   `--freeze-min`; blackdetect with `pic_th` 0.98 and `pix_th` 0.10, every
   run (`--black-min 0`); silencedetect at −60 dB for at least 2 s, checked
   only when there is an audio stream (`silence not checked (no audio
   stream)`). The detectors look at the same region as change detection. The
   summary's `- triage: N freeze, M black, K silence` line. An end that was
   not observed shows in the summary as `≥ <t> s (span ended)` (the
   `timeline.tsv` and `run.json` forms are on the skill page: link them). The
   analysed span is the video stream or `--range`, and the audio track for
   silence; a longer audio track never stretches a black or frozen screen
   past the video's end. The black-frame guarantees the skill page already
   states (row kept, frame from inside the interval, ranking) are linked, not
   restated.
3. `## Anim mode: how a motion is measured` (from animation steps 2–4):
   motion segments split by `--gap`, single-frame changes listed as cuts,
   re-decoding at the native rate with `--pad`, progress from 0 to 1 with
   overshoot above 1, the three fit families; the geometry kinds as a table
   (`edge+` / `edge-`, `grow` / `shrink`, `fade/blend`, `returns`, and
   `still` if the code has it) with what moves and how exact each is; the
   definitions of visible duration (first changed frame to settled frame,
   ± one frame, short on slow tails) and fitted duration.
4. `## Anim mode: a worked example of --time-scale` (from
   animation#slowed-capture): the 300 ms ease-out recorded at scale 5, the
   five-row table, and the `curve.tsv` extent note (about −233 to +1717 ms;
   the extent is not the motion's duration). It links the skill's
   "Time basis under `--time-scale`" table for the full field list.
5. `## Image folders: the summary's input line` (from image-sequences), only
   if the code prints the line as the page shows it; otherwise the fact is
   recorded `corrected` or `dropped(reason)`.

**Part 2 — U-S: `skills/aitask-screen-recording.md`** (region-limited, at the
page's `intermediate` level):

1. **`pick` keys** (from pick-frames step 2): select (click, Space),
   shift-click and Shift+arrows, arrow keys / Home / End, `s` / `e` / `x`,
   drag and Esc, the note field, Copy and `c`; the thumbnail labels. Checked
   in `pick_ui.js`. Placed under `### pick`.
2. **Small facts:** the Android status bar is about 3–4 % of the screen
   height (beside `--crop-top`); `creation_time` marks the start or the end
   of the recording depending on the recorder, so it is a poor reference for
   aligning logs (beside `info`, or in Other known limits).
**Part 3 — U-L: skill page links to U-N** (a separate unit, run only when
U-N has landed and the skill page passes its gate; `link` rows in
`retained.tsv` from the start):

1. One sentence each in the skill sections that own the subject, linking the
   U-N section: Output layout → `bug` (pick reasons; detection), the anim
   options or Output layout → `anim` (measurement), the time-basis section
   (worked example), and Image folder input (input line, if U-N section 5
   exists).
2. **`:361`**: "The animation walkthrough has a worked example" becomes a
   link to U-N's worked-example section.

If U-L cannot run (U-N fell back, or the skill page is dirty), the `:361`
sentence stays as it is, and so does the walkthrough's worked example (a
`passage` row waiting for U-L). If U-S landed but U-L is still pending, U-S's
own additions are unaffected; only the link rows wait.

### Step 2b: U-A and U-B — rewrites (agents A and B, in parallel)

A scratchpad `restructure_brief.md`, adapted from t2258_12's brief, carries:
- the `intermediate` level contract: flags, files the user reads, timing the
  user sees and, in prose, the failure cases a user can run into. No status
  lines (`SUMMARY:`, `OPEN:`, `PAGE:`), no exact warning strings, no
  `run.json` field names and no outcome tables. The skill page is linked for
  those;
- the how-to shape: a one-sentence goal, then one numbered procedure per job
  with the example inside it, then the outcome. Keep the decisions the reader
  makes. Link the skill page section for each rule that is cut;
- keep `## Slowed capture` (inbound anchor). Any other renamed heading has its
  inbound link retargeted in the same unit;
- U-N's, U-S's and U-L's outcomes and section anchors as they landed; the
  fact-class table and the class-A list; the conditional-cut rule and the
  retained-passage ledger (a passage whose destination or promising link is
  not in place stays, and gets a `retained.tsv` row);
- the moved-fact table format (source#section → fact → destination#anchor →
  `moved` / `already-stated` / `corrected` / `dropped(reason)`), with the
  skill-page sentence quoted for each `already-stated` row and file:line code
  evidence for each `corrected` row;
- links: `relref`, with the `#fragment` outside the shortcode;
- prose: the guide's rules and avoid list; current state only; generic
  example names (the existing `repro.mp4` / `prototype.mp4` stay); the
  framework's own helper path stays, because the site tells readers to run it;
- write files directly, never through `tee | head`; gate `check` before and
  `record` after every write.

**Agent A designs (U-A):**
- **`bug-report`**: the goal; "Before you start" (one sentence, links
  recording-tips); `## 1. Run bug mode` (the command, `--out` outside the
  repository); `## 2. Read the results` (summary first, sheets, single frames
  when needed, `timeline.tsv` for exact values; each pick is labelled with
  why it was picked, and `brief` picks are often the glitch; link U-N's
  "Bug mode: pick reasons" for the full list, and the hang page for the
  freeze, black and silence rows);
  `## 3. Write the report` (unchanged procedure and example, the
  visible-versus-inferred rule, explore/create); `## 4. Narrow a noisy run`
  (prose: crop the status bar, `--range` around the moment, `--roi` for one
  area, a more sensitive `--decimate` for a small change; link the skill's
  options and warnings for the rest); `## 5. Audio and logs` (audio is
  reported and not transcribed, `--extract-audio`; approximate log alignment
  on Android with the anchor-on-a-visible-event advice; exact alignment needs
  a verified shared reference); `## 6. A bug inside an animation`.
  Renumbered headings change the `#6-audio-and-logs` anchor: retarget
  `recording-tips.md:46`.
- **`hang-black-silence`**: the goal; `## 1. Run bug mode` (nothing extra to
  switch on; crop a ticking clock); `## 2. Read the rows` (one sentence on
  what each kind means in plain words; link U-N's "Bug mode: freeze, black
  and silence detection" for the detector settings and the output forms);
  then the judgements: a freeze is a hang
  only when the frames show the user acting and nothing answering; a dark
  screen can count as black, so look at the frame; a variable frame rate
  still works; an interval still going at the end of the span is shown with
  a lower bound; `## 3. More black intervals than images` (narrow with
  `--range` rather than raising `--max-frames`).
- **`recording-tips`**: a plain opening sentence; the log-alignment bullet
  keeps the command and links bug-report's audio-and-logs section for why it
  is approximate; the slowed-animation bullet keeps the capture commands and
  links `animation#slowed-capture` for the analysis. Otherwise prose fixes
  only.
- **`screen-recordings/_index`** (overview): the opening paragraph (prose
  fixes), the diagram; `## Choose a walkthrough`: one table with a row for
  every page, the two missing pages included, so each page is linked once;
  `## Read the results` as two sentences (summary first, then sheets, single
  frames and data only when needed) with a link to the skill's
  Step-by-Step; Privacy; Requirements. The duplicate "Walkthroughs" list and
  "More use cases" are removed. `depth: [intermediate]` stays.

**Agent B designs (U-B):**
- **`animation`**: the goal; `## Before you start` (measure from source when
  you can; one motion per recording, 60 fps or slowed; link recording-tips);
  `## 1. Run anim mode`; `## 2. Check the segment` (look at its contact
  sheet; read its geometry line and act on any warning, with links to U-N's
  "Anim mode: how a motion is measured" for the geometry kinds and to the
  skill's warnings table); `## 3. Read the duration`
  (implement the fitted duration, and why in one sentence; report "about
  300 ms"; snap to a token only within one frame); `## 4. Choose a curve`
  (the three decision rules, kept as they are, after checking them in code);
  `## 5. Translate it to code` (unchanged); `## 6. When the fit looks wrong`
  (prose: `--roi` around one element; `--window` for an exact span, still
  before and after; `--range` to choose among several; link the skill's known
  limits for fades with moves, tiny motion and full-screen slides);
  `## Slowed capture` (record slowed, analyse with `--time-scale`; implement
  the converted numbers and pass recording-time seconds back; the one-line
  example "a 300 ms ease-out recorded at scale 5: implement about 300 ms, and
  re-measure with `--window 0.3-2.3`"; the sanity checks; link the skill's
  time-basis table and U-N's worked example); "Precision" becomes one sentence in
  the procedure (about one frame; re-record rather than trust noisy data).
- **`exact-frames`**: the goal; `## 1. Find the moment`; `## 2. Extract`
  (`--at` and `--range` commands, one sentence each, the crop flags, the
  naming, and the tip "give a time clearly inside the frame's interval"; link
  the skill's `frames` section); `## 3. Check the cost before reading`
  (heading kept for the inbound anchor: a full frame costs several sheets;
  read only what you need; crop with `--roi`; link the skill's image
  budgets); `## 4. Map a region back` (one sentence on `frames.tsv` and the
  formula, the unedited-only rule, a link to the hand-edited page);
  `## 5. Past the cap` (run the continuation the summary gives, rather than
  raising the cap). The frame-size change becomes one sentence linking the
  skill.
- **`hand-edited-images`**: the goal and diagram; `## 1. Extract`;
  `## 2. Edit` (crop, annotate, delete; keep the time at the start of the
  name, with one example of an allowed suffix; leave `frames.tsv`);
  `## 3. Build the sheets` (the command; needs ImageMagick 7);
  `## 4. Read the labels` (one example label, and one sentence each on the
  step, `edited` and Gaps; link the skill's `sheet` section and `tiles.tsv`);
  `## 5. Hand it to the agent`. "What the summary warns about" is cut; it is
  already on the skill page.
- **`image-sequences`**: the goal and diagram; "Use it when" kept;
  `## 1. Extract and curate` (raise `--max-frames` for long spans; keep the
  time in the names; `--fps` for screenshots without times);
  `## 2. Run bug or anim on the folder`; `## 3. Gaps and unreliable fits` (a
  gap is deleted frames or a still screen; when the summary marks the fit
  unreliable, use the visible duration and its ±, or extract again without
  deleting there; `anim` needs one image size). Link the skill's Image folder
  input for the timing rules and the rest, and U-N's input-line section if
  it exists.
- **`pick-frames`**: the goal and diagram; nothing is uploaded;
  `## 1. Extract, then let the agent ask`; `## 2. Choose on the page` (click,
  shift-click, `s` / `e` to mark a span, drag for a region, Copy; link the
  skill for every key); `## 3. Paste the block` (the example block kept);
  `## A selection is a viewing range, not a measurement` (condensed: mark a
  start and an end frame only when you mean to measure; the agent then checks
  the window with `anim`); `## When the region stays in image pixels` (one
  sentence: only an unedited frame maps to the recording; draw on an
  unedited frame or use `frames --roi`); `## No display` (one sentence: the
  page is still written and the agent chooses the frames itself).

Each agent returns the files it changed, its moved-fact rows, its
code-verified corrections and its open points. I review every diff before
Step 3.

### Step 2c: U-D — `workflows/_index.md` (me)

Screen Recordings bullets only: relref for `:57,58,60,65`, and a new bullet
text only where a page's description changes. Keep positions; there is no
`**Next:**` change. If a page's frontmatter `description` changes, the bullet
follows it.

### Step 3: U-G — feed lessons into the guide (last planned guide change)

- Correct the footgun's group list to the seven groups (a fact fix).
- Add lessons only if this group showed something the guide does not already
  cover. Candidates, to be judged against the existing text after Step 2:
  (a) a worked example of a reference rule goes beside the rule on the
  reference page, and the how-to keeps the one number the reader acts on;
  (b) when the skill page already states every rule, a workflow page keeps
  only the decisions and links the skill sections, which is the strongest
  form of the existing "table … a skill reference page already lists" sign.
  Skip any lesson the existing text already covers.

`gate.sh claim` the guide (task-data context) before the edit and `record`
after it. Keep the `## Reader levels` interface lines byte-identical and each
prose-rule bullet on one line. Run `bash tests/test_docs_review_contract.sh`.
Commit by path with `aitask_task_commit.sh`.

### Step 4: Review under the final guide

An independent agent runs `/aitask-docs-review <every site page this task
edited or created> --caller audit --budget 0`. The set is the nine pages,
`development/screen-recording-analysis.md` (if U-N landed),
`skills/aitask-screen-recording.md` (every region U-S **or** U-L changed,
whichever of them landed, and again whenever one lands late in Step 7; plan
review round 3, concern 10) and
`workflows/_index.md` when U-D changed it (plan review 2026-11-30, concern 4;
only the Screen Recordings bullets are in scope there). Fix findings on lines
this task wrote, within the skill's invariants; a cut fact gets a moved-fact
row. Re-review each page a fix changed. Record `level=… prose=… reader=…` and
the unresolved findings per page. Pre-existing findings go to their owners in
notes, not into this diff: the skill page's to t2258_6, and the rest of
`workflows/_index.md` to t2258_7.

### Step 5: depth

- `grep -L '^depth:'` over the nine pages and the new development page is
  empty (the new page is `advanced`).
- Section-wide: `grep -L '^depth:' $(find website/content/docs/workflows -name '*.md' ! -name _index.md)`
  is empty, and every `_index.md` under `workflows/` with content of its own
  has `depth:`. Record the result in Final Implementation Notes. A gap on an
  earlier child's page gets a note to its archived owner or a follow-up child
  of t2258.

### Step 6: Links

- `cd website && python3 check_links.py --build` exits 0.
- `python3 check_link_relevance.py`: open every reported target this child
  added or retargeted, and record a verdict for each.
- `bash tests/test_website_doc_lists.sh` (a page is added) and
  `bash tests/test_docs_vocabulary_coverage.sh`.
- The new page appears in the built `development/` section list (the index
  lists its pages automatically; check the built HTML).
- Re-grep inbound anchors to the group: each one resolves (also covered by
  `check_links.py`).

### Post-phase (risk mitigations)

1. [moved_fact_survival_check] The claim-level survival check before the
   commit (method step 8), run as t2258_12's post-phase (a)–(f) with the
   copied tools:
   a. `removed_blocks.py removed` against each file's frozen `base` (the
      gate's recorded edits), plus the created list
      (`development/screen-recording-analysis.md`, whose content the agents
      check as a destination). Cross-check the list of edited files against
      `git status --porcelain` and `./ait git status --porcelain`, and
      investigate any mismatch.
   b. One fresh sub-agent per file set (S: skill page + new development
      page; A; B; mine: index + guide),
      never the editor. It gets the removed blocks verbatim and the full
      current text of its set, with the skill page and the new development
      page included for A and B. It
      classifies every claim `preserved` (quote + file#section) / `weakened` /
      `missing`.
   c. Fix every `weakened` / `missing` claim, or record it `corrected` (with
      code evidence) or `dropped(reason)`.
   d. Recompute against `base`. The input is the fixed claims, the newly
      removed blocks, and each edited block's earlier text.
   e. A page changed by a fix goes back through Steps 4 and 6. Recompute until
      no new removed block appears.
   f. Frozen-origin claim ids (`<file>@<origin>#<ordinal>` with a content
      hash; `removed_blocks.py snap P` takes a `preP` snapshot before **every**
      edit pass); the verdict ledger `survival/verdicts.jsonl`, where only the
      newest record per `claim_id` counts; `revalidate_verdicts.py`
      (integrity, quotes still present, no newest weakened or missing record)
      and `coverage.py` (every block removed from `base` or any `preP` has a
      verdict, directly or by same-file hash equivalence). The commit runs
      only when both exit 0 and the recompute adds nothing.

### Step 7: Ledger close-out and commit gate

Re-check each skipped-page ledger entry as a whole unit with the Step 1 gate:
- **Revalidate first (concerns 3 and 7).** For every file of the unit, read
  its `gate.sh status` entry and follow this table:

  | Gate entry | Path now | Action |
  |---|---|---|
  | none | existing file | `probe`, then `claim` (all-or-nothing, as at unit start) |
  | none | new page | `probe-new`, then `claim-new` |
  | `existing`, `unwritten` | `probe` passes | `refresh` (a clean commit by another session in between is accepted, because this task never wrote the file) |
  | `existing`, `written` | — | `check` against `last`; a divergence → **stop and ask the user** (this task's own edit may have been overwritten) |
  | `expect-absent` (unused) | still absent and untracked (`probe-new` passes) | **keep the reservation**: `check` passes, and the unit writes the page as a fresh creation (`record` → `created`) |
  | `expect-absent` (unused) | exists now (another session created it, committed or not) | **stop and re-evaluate ownership.** Show the user `git status --short` and `git log -1 -- <path>` and the file's subject. Do not refresh, adopt or overwrite it. The user decides between: adopt it as an existing destination (only once it is committed and clean: `release-unused`, then `claim`, and the unit runs as an edit of that page), use another path for U-N (`release-unused`, then `probe-new` / `claim-new` on the new path), or defer the unit (the deferred child records the conflict) |
  | `created` / `existing`, `written` for the new page | — | `check` against `last`, as for any written file |
  | any | probe still fails | the file is still dirty (last bullet) |
- every file passes → run the unit here through the full late loop (gate,
  edits, Steps 4–6, post-phase runs with a new `preP` snapshot);
- **a destination or link unit that becomes possible late reopens its
  dependent work (concerns 2 and 6).** Order: U-N, then U-S, then U-L, then
  the `passage` rows. When U-N lands late, or the skill page becomes clean
  after U-L was deferred, run U-L (revalidate the skill page as above, add
  the links, set its `link` rows to `linked`, then Steps 4 and 6 and a
  survival run on the skill page). Then, for every `passage` row whose units
  are now all landed (the worked example also needs U-L's `:361` row
  `linked`): revalidate the source as above, cut the passage under the Step 1
  class rule, set the row to `cut`, and take the source through Steps 4 and
  6 and a survival run. A file that still cannot be edited keeps the passage
  or the missing link, and its row becomes `deferred:t2258_<n>` in the
  deferred child (last bullet);
- a file is still dirty → create a child of t2258 with `--no-sibling-dep`
  named `audit_deferred_pages_workflows_screen_recordings`, listing the
  pages, violations, the inventory row and the design, **and every
  `retained.tsv` row still owed** (source, passage sentence, destination,
  the missing link).

**Commit gate:** `gate.sh check` passes for every edited file; each unit is
fully applied or fully in fallback; `check_retained.py` and
`check_citations.py` exit 0. If, at commit time, a destination's working file
differs from its shipping version (another session has it dirty), the live
`check_links.py` run does not prove the shipped links: build a scratch copy
of the shipping tree in the scratchpad (`git archive HEAD` extracted there,
this task's committed files copied in at their `last` versions, and
`website/node_modules` symlinked) and run `check_links.py --build` in it.
Then commit by path only (`git commit --
<site files>` for the code branch, `aitask_task_commit.sh` for the guide and
plan). Never `git restore` in this shared worktree. Final Implementation Notes
record each ledger entry's outcome (`audited` / `follow-up t2258_<n>`), or
"ledger empty".

### Step 8: Notes to other tasks (after the commit)

Use `./ait note --from 2258_13` (the `/aitask-note` skill):
- **t2258_6** (skills): what U-S added and the new
  `development/screen-recording-analysis.md` (`advanced`). The skill page is
  `intermediate`, but its existing text carries status lines, a 65-row
  warnings table, `run.json` field lists and outcome tables, which the level
  contract reserves for `advanced`; the new page is a ready home for them.
  The class-A rows marked `level owed: t2258_6`, with the walkthrough links
  that now point at those skill sections, so that a move retargets them. Any
  open pre-existing review findings on the skill page.
- **t2258_7** (entry pages and depth check): the section-wide depth result;
  `workflows/_index.md:10`'s HTML comment says "six groupings" while the page
  has seven; the guide's footgun list now names all seven; the new
  `development/screen-recording-analysis.md`; any pre-existing review
  finding on `workflows/_index.md` outside the Screen Recordings bullets.

## Skipped-page ledger

| Unit | Files | Dirty file(s) and reason | Dirty state seen | Fallback applied |
|---|---|---|---|---|
| (none at planning) | | | | |

**Close-out (Step 7):** ledger empty. Every unit's start evaluated clean and
claimed all its files (U-N, U-S, U-L, U-A, U-B, U-D, U-G); no gate check
failed; no unit fell back, so `retained.tsv` holds only the five U-L `link`
rows (all `linked`) and no `passage` row. Another session edited unrelated
files during the run (`.agents/…`, `aitask_codeagent.sh`, `aidocs/framework/sitrep.md`,
`skills/aitask-sitrep.md`, `workflows/sitrep.md`, tests); none is in this
task's pathspec.

## Moved-fact table (condensed; the per-claim record is the survival ledger)

Every move was checked in code by the agent that made it; `corrected` rows
carry their evidence. Class A = already on the skill page (cited there),
B = moved to the new `development/screen-recording-analysis.md`, C = added
to the skill page.

| source#section | fact | destination | outcome |
|---|---|---|---|
| bug-report #2 (pick-reason table) | `start`/`end`, `state`, `motion`, `brief`, `black` reasons, flags, "shown for" forms, label form | dev #bug-mode-pick-reasons (B) | moved; corrected: a transition longer than `--brief-max` and shorter than `--interval` gets no pick (vp_core.py:665-672), not "an ordinary 300 ms transition"; sheets hold up to eight frames (video_prep.py:616-621) |
| bug-report #3, #5 | `timeline.tsv` columns, `SUMMARY:` line, crop/roi/decimate/range/max-frames rules | skill #output-layout, #shared-by-bug-and-anim, #warnings-and-limits (A) | already-stated; symptom table rewritten as prose |
| bug-report #5, #6 | Android status bar ~3–4 %; `creation_time` start-or-end | skill #shared-by-bug-and-anim, #warnings-and-limits (C) | moved |
| hang-black-silence #2–#5 | detector settings, `- triage:` line, `≥ <t> s (span ended)`, `end not observed`, analysed span, audio never stretches video, `black_images_omitted` count, warning is the summary's last line | dev #bug-mode-freeze-black-and-silence-detection (B); skill #output-layout, #warnings-and-limits (A) | moved / already-stated; `pix_th` printed `0.1`; image-folder end `end of the analysed span assumed (not proven)` added (video_prep.py:1548-1553) |
| animation #2–#4 | segmentation, cuts, re-decode, progress, fits, geometry kinds, visible/fitted duration, vsync exactness | dev #anim-mode-how-a-motion-is-measured (B) | moved; corrected: cut = fewer than `--min-frames` changed frames (video_prep.py:1719-1729), overshoot >1 only for `p_edge` (vp_core.py:794-806), kinds carry an axis suffix, grow/shrink need no centring (vp_core.py:808-827), visible duration starts one frame interval before the first change (vp_core.py:1185), `still` kind added; dropped: "Exact for fades" (unsupported) |
| animation #slowed-capture | worked example table, `curve.tsv` extent | dev #anim-mode-a-worked-example-of---time-scale (B); skill time-basis now links it (U-L) | moved |
| animation #7, #precision | travel spread, fade+move, tiny motion, full-screen push, ±1 frame | skill #warnings-and-limits (A); kept as prose steps | already-stated |
| exact-frames #2–#5, size change | `--at`/`--range` semantics, pts naming, tier table, `frames.tsv` columns, cap continuation | skill #frames, #framestsv, #warnings-and-limits, #output-layout (A) | already-stated; the 33 ms worked example moved beside its rule on skill #frames; naming-from-own-timestamp sentence added to skill #output-layout |
| hand-edited-images #2–#4, warnings | suffix grammar, label anatomy, `tiles.tsv`, summary warnings | skill #sheet, #tilestsv, #warnings-and-limits (A) | already-stated; `first`/`no time in name` replacement and name-keyed `edited` lookup made explicit on skill #sheet (video_prep.py:2210-2225) |
| image-sequences #timing, #gaps, #sizes | timing rules, gaps, uncertainty, mixed sizes, formats | skill #image-folder-input, #warnings-and-limits (A) | already-stated; input-line example → dev #image-folders-the-summarys-input-line (B), corrected: it is the line under the title (video_prep.py:1527-1529); gap-warning example string dropped (exact string; template on skill) |
| pick-frames #2, #no-display, #region | key table; `OPEN:`/`PAGE:`; snapshot/hash; SHA-256 region rule | skill #pick "On the page" (C); skill #pick, #no-display, #warnings-and-limits (A) | moved / already-stated; corrected: the agent asks once unless you already said which frames matter (SKILL.md:306-308); no endpoint-diagnostics check exists (video_prep.py:1746-1770), the rule is still-before/still-after |
| _index | duplicate Walkthroughs list, "More use cases", reading order | _index "Choose a walkthrough" table, skill #step-by-step | dropped (duplicate / writes about the page); already-stated |

## Step results

- **Step 1 (gate):** `gate.sh` extended with `probe`, `probe-new`, the
  `written` marker, `refresh` and `release-unused` (self-tested on a scratch
  repo; the test caught a `pipefail` exit in `release-unused`, fixed).
  `check_citations.py` (shipping versions, quote inside the linked section)
  and `check_retained.py` written and tested with negative controls. 13
  files claimed, two-phase unit starts, no GATE_FAIL.
- **Step 2a:** U-N created `development/screen-recording-analysis.md`
  (`advanced`, 113 lines, five sections); U-S added the `pick` keys, the
  status-bar hint and the `creation_time` limit; U-L added five links to the
  new page and retargeted the time-basis sentence (`:361`) to its worked
  example.
- **Step 2b:** lines 755 → 583 across the group: animation 138 → 100,
  bug-report 93 → 76, pick-frames 89 → 73, hand-edited-images 83 → 66,
  image-sequences 81 → 61, exact-frames 72 → 55, hang-black-silence 71 → 42,
  _index 64 → 46, recording-tips 64 → 64. 116 citation rows
  (`check_citations.py`: failed=0).
- **Step 2c (U-D):** four Screen Recordings bullets in `workflows/_index.md`
  converted to relref; the overview bullet says "choosing a walkthrough".
- **Step 3 (guide):** the footgun group list now names all seven groups; one
  lesson added under "How a subject spans levels" (an `intermediate` skill
  page's printed lines, output tokens and outcome tables go to a focused
  `advanced` `development/` page; a worked example goes beside its rule on the
  reference page). `test_docs_review_contract.sh` 87/87.
- **Step 4 (review):** independent `/aitask-docs-review --caller audit
  --budget 0` over the nine pages, the new page, the skill page's changed
  regions and the index group: 22 findings, all fixed (pass 1); re-review: 9
  new findings on fixed lines, all fixed (pass 2); re-review: 1 wording
  finding, fixed (pass 3); final check in run 4. No beginner page, so no
  fresh-reader run.
- **Step 5 (depth):** every page of the group and the new page carry
  `depth:`. Section-wide: all 41 leaf pages under `workflows/` have `depth:`,
  and so do both content-bearing `_index.md` pages (`screen-recordings`,
  `contribute-and-manage`); `workflows/_index.md` has none and is a list of
  links, which the guide allows (t2258_7 owns it). No gap on an earlier
  child's page.
- **Step 6 (links):** `check_links.py --build` SWEEP PASSED after every
  pass; `check_link_relevance.py` reports nothing in this task's files (9
  pre-existing reports elsewhere); `test_website_doc_lists.sh` 64/64;
  `test_docs_vocabulary_coverage.sh` 32/32.
- **Post-phase (moved_fact_survival_check):** frozen-origin claim ids
  (`base`, `pre1`, `pre2`, `pre3`); run 1: 526 claims over 257 removed blocks
  (3 independent agents) → 14 weakened/missing, all restored in pass 1; run 2:
  158 records (41 changed blocks + 26 open) → 0 weakened/missing; run 3: 61
  records → 0; run 4: 8 records → 0; runs 5–7 (fix passes 4–6, after the
  formal evidence rounds): 27, 20 and 18 records → 0 open; runs 8–12
  (Change Requests 1–2, fix passes 7–11): 33, 15, 31, 23 and 43 records → 0
  open.
  Final ledger (newest record per claim): 883 claims, 776 preserved, 53
  corrected (each with code evidence or a measured run), 54 dropped (headings, structural
  table rows, rhetoric, the unsupported "Exact for fades", a contributor-only
  optimizer detail, the exact gap-warning example string); integrity errors
  0, reopened 0, unresolved 0; coverage 447 removed blocks (base +
  pre1…pre11), 0 uncovered (112 by same-file hash equivalence). The recompute
  after the last pass adds no unclassified block.

## Post-Review Changes

### Change Request 1 (2026-12-01 09:00)
- **Requested by user:** four concerns (verify, then address): (1) exact-frames "Past the cap" promised a continuation `--range` for any capped run; (2) pick-frames said any two marks add `--window`; (3) exact-frames said any request including a later frame is refused; (4) the dev page said a segment starting at the first frame is always measured.
- **Verified:** all four confirmed in code. (1) `video_prep.py:1312-1329`: a capped `--at` run reports the latest requested times to request in a second run; a capped `--range` gets a continuation only when a boundary decimal exists, otherwise "raise `--max-frames`". (2) `vp_pick.py:215-234`: no window with one mark, the same frame, untimed marks or an end not later than the start; the block says why. (3) `video_prep.py:1254-1262`: the size check runs on the frames left after the `--max-frames` cut, against the stream's reported size. (4) `video_prep.py:1719` exempts the opening segment from the cut rule, but `:1757` still skips a window with fewer than 3 decoded frames.
- **Changes made:** fix pass 7 (`pre7` snapshot). exact-frames §2 (size refusal in terms of the frames it would write) and §5 (separate `--range` and `--at` cap guidance); pick-frames (the window conditions and what the block does otherwise); dev page measurement step 1 (both conditions); skill page: the `frames --max-frames` option row, the size-change sentence in Output layout, and a warnings-table row for the `--at` cap warning (string checked at `video_prep.py:1326-1329`).
- **Re-check of the pass:** the formal re-stamp found the skill page's Step-by-Step item 5 and "Image budgets" bullet still stating that a single frame costs about as much as a sheet and that sheets stay under the standard limits, contradicting the corrected walkthroughs (measurement `dr6/`; `video_prep.py:47`, `vp_core.py:26`). Fix pass 8 corrected both. Its re-stamp then found the new sentence too absolute: saved frames are only ever downscaled (`video_prep.py:434-436`, `min(1.0, …)`), so their long edge is at most 1000/800 px; fix pass 9 states that on the skill page and makes exact-frames' comparison conditional ("can cost several times", with the measured 3354 vs 612 tokens). The next re-stamp found that only the `bug` and `sheet` summaries print a sheet token estimate (`video_prep.py:1570,2323`; an `anim` summary prints none); fix pass 10 says so in the skill page's Step-by-Step items 4–5 and the Image budgets bullet. Survival runs 9–11 and re-stamps followed.
- **Files affected:** website/content/docs/workflows/screen-recordings/exact-frames.md, website/content/docs/workflows/screen-recordings/pick-frames.md, website/content/docs/development/screen-recording-analysis.md, website/content/docs/skills/aitask-screen-recording.md.
- **Concern resolutions:** (1) fixed: exact-frames#5-past-the-cap and skill #frames / #warnings-and-limits; (2) fixed: pick-frames#mark-a-span-only-when-you-mean-to-measure-it; (3) fixed: exact-frames#2-extract and skill #output-layout; (4) fixed: dev #anim-mode-how-a-motion-is-measured.

### Change Request 2 (2026-12-01 11:00)
- **Requested by user:** three concerns (verify, then address): (1) the `--at` cap counts distinct frames, and the omitted times are marked in the summary's requested-times table; (2) 1000/800 px are adjustable `--view-size` defaults, so the saved-frame vs sheet cost comparison must be conditional; (3) the verbatim `--at` cap warning row added to the skill page's warnings table is exact helper output on an `intermediate` page.
- **Verified:** all three confirmed. (1) `video_prep.py:1251-1256` deduplicates `--at` times by frame pts before the cap; `:1338-1345` writes `not written: --max-frames N reached` per requested time. (2) `--view-size` is an option (Options tables); a `--view-size 1920 --per-sheet 1` run gives a saved frame costlier than its sheet. (3) guide `doc_update_guide.md:199-205`.
- **Changes made:** fix pass 11 (`pre11` snapshot). Skill page: the `frames --max-frames` row explains the distinct-frame cap and the requested-times table; the verbatim `--at` warning row removed; the Image budgets bullet gives `--view-size` with its defaults and makes the cost comparison depend on the two images' sizes. exact-frames: §3 names `--view-size` and its defaults; §5's `--at` guidance matches the code.
- **Files affected:** website/content/docs/skills/aitask-screen-recording.md, website/content/docs/workflows/screen-recordings/exact-frames.md.
- **Concern resolutions:** (1) fixed: skill #frames, exact-frames#5-past-the-cap; (2) fixed: skill #warnings-and-limits (Image budgets), exact-frames#3-check-the-cost-before-reading; (3) fixed: row removed from skill #warnings-and-limits (its content is in the `--max-frames` option row).

## Final Implementation Notes
- **Actual work done:** Audited and restructured the nine Screen Recordings
  workflow pages (755 → 583 lines) as `intermediate` how-tos: one goal
  sentence, numbered procedures, the reader's decisions kept, behaviour
  detail linked. A new `advanced` page,
  `website/content/docs/development/screen-recording-analysis.md`, holds the
  facts that existed only on the walkthroughs and are above `intermediate`
  (pick reasons and label forms, the freeze/black/silence detectors and their
  summary forms, how `anim` measures a motion with its `motion` kinds and the
  two durations, the `--time-scale` worked example, the image-folder input
  line). The skill page gained the `pick` keys, the status-bar hint, the
  `creation_time` limit, the 33 ms selection example, label and naming
  clarifications, and links to the new page; its time-basis sentence now
  points to the worked example on the reference page instead of the
  walkthrough. `workflows/_index.md`: relref for the group's four relative
  links. Guide: footgun group list fixed (seven groups), one lesson added.
- **Deviations from plan:** none in the unit design (every unit landed on
  the first pass; no fallback, retained passage or deferral). Six fix passes
  instead of one (three from the audit reviews, three from the formal
  evidence rounds); one optional wording polish from the last check
  ("gives it as" → "gives it with") was not applied. The plan's leaf-page
  count for `workflows/` (43) was wrong; the correct count is 41.
- **Issues encountered:** the walkthroughs carried several facts the code
  contradicts (11 corrected claims: single-frame cuts, overshoot for every
  signal, centred grow/shrink, the visible-duration start, kind tokens, the
  300 ms sampling rule, the input-line position, the pick endpoint
  diagnostics and offer, `pix_th`, the image-folder end condition; and,
  found only by the formal evidence round with a reproduction run through
  `tests/screen_recording_synth.py`, the worked example's best-fit name —
  the custom cubic-bezier converges on CSS ease-out and sorts first — and a
  stdout "total" that only `summary.md` prints; and, from a measured run,
  two cost claims carried over from the original pages: a full-resolution
  frame costs about 1.2 times a contact sheet, not "several times", and a
  saved frame costs about a fifth of a sheet, not "about as much"). The
  `gate.sh` extension had a `pipefail` bug in `release-unused`, caught by its
  self-test before use. Another session edited unrelated files during the
  run (sitrep, codeagent, tests); not in this task's pathspec.
- **Key decisions:** `advanced` facts with no other home went to a new
  `development/` page rather than the `intermediate` skill page (plan review
  concern 1); facts the skill page already stated stay there as class-A
  citations, with their level owed to t2258_6; every cut is backed by a
  `check_citations.py` row that proves the walkthrough link lands in the
  section holding the quote, in the version that ships.
- **Documentation review:** independent `/aitask-docs-review --caller audit
  --budget 0` over the nine pages, the new page, the skill page's changed
  regions and the index group (22 findings, fixed), then re-reviews of each
  fix pass (9 findings, then 1, then resolved). Then the formal Step 8
  evidence rounds (doc-review.md, frozen guide and procedure, key
  `3723a662…f3ee`, budget 0, no beginner page) over the 12-page set (the
  nine group pages, `workflows/_index.md`, the development page and the skill
  page; four pages edited by another session — `aidocs/framework/sitrep.md`,
  `commands/codeagent.md`, `skills/aitask-sitrep.md`, `workflows/sitrep.md` —
  excluded by user decision). Round 1 stamped 10 pages and held back two for
  wrong claims (the worked example's best-fit cell, the frames stdout total);
  fix pass 4 corrected them; round 2 stamped the three changed pages; fix
  pass 5 tightened three exact-frames sentences (the size-change refusal, the
  cost sentence, the hash in `frames.tsv`), re-stamped in round 3. Final:
  every page `current`, `OPEN_FINDINGS:0`. Unresolved findings carry
  dispositions: exact-frames, skill page and animation nits "left as is";
  pre-existing skill-page findings (status lines, warnings table, json field
  lists, implementation detail, em dashes, "two use cases") deferred to
  t2258_6; pre-existing `workflows/_index.md` findings (no `depth`, `:8`
  writes about the page, em dashes, stale "six groupings" comment) deferred
  to t2258_7.
- **Upstream defects identified:**
  - `.claude/skills/aitask-screen-recording/SKILL.md:134-159` — still states
    the facts the code contradicts: "Single-frame changes are listed as
    cuts", "Overshoot reads above 1" for any signal, grow/shrink as "centred
    scaling", fade/blend "Exact for fades", and visible duration "from the
    first changed frame to the settled frame" (code: vp_core.py:794-827,1185;
    video_prep.py:1719-1729). The Codex/OpenCode ports carry the same text.
  - `.aitask-scripts/screen_recording/video_prep.py:47` — `SHEET_MAX_EDGE = 1600`
    is commented "keeps a sheet under Claude's per-image downscale limit",
    but the standard tier's limit is 1568 px / 1568 tokens
    (`vp_core.py:26`): a measured `bug` sheet of a 1080×2400 recording was
    1376×1600 ≈ 2900 tokens, so it is downscaled on the standard tier. The
    skill page (`skills/aitask-screen-recording.md:40` "each costs about as
    much as a whole sheet", `:465` "Contact sheets are sized to stay under the
    standard limits" and "A `bug` or `anim` frame costs about as much as a
    sheet") and the skill source repeat it; a saved `bug` frame measured
    450×1000 ≈ 612 tokens (measurement in the session scratchpad, `dr6/`).
    The two skill-page sentences were corrected in this task (Change
    Request 1, fix pass 8); the skill source
    (`.claude/skills/aitask-screen-recording/SKILL.md`, "sized to stay under
    the image downscale limit", "Each costs roughly as much as a sheet", and a
    sheet token estimate it attributes to every summary while `anim` prints
    none) and the code comment remain.
  - `website/content/docs/skills/aitask-screen-recording.md:137,432` (pre-existing) —
    untimed images are "labelled by index only", while line two of their
    label reads `no time in name` (video_prep.py:2221).
- **Notes for sibling tasks:**
  - t2258_6 (skills): the skill page is `intermediate` but still carries
    status lines (`OPEN:`, `SUMMARY:`), `run.json`/`fit.json` field lists and
    the warning-strings table; the new development page is a ready home.
    Walkthrough links that cite those sections (class A, `cuts.tsv`) need
    retargeting when they move. The `:137/:432` label mismatch.
  - t2258_7 (entry pages, depth check): section-wide depth result (41/41
    leaves, both content `_index` pages; `workflows/_index.md` is a link
    list); the HTML comment at `workflows/_index.md:10` says "six groupings"
    (seven exist); pre-existing review findings on `workflows/_index.md`
    (`:6` writes about the page; other groups' relative links).
  - t2258_8 (retrospective): method — fact classes with a shipping-version
    citation check worked well; most survival losses were label/format
    details, and each review fix pass reopened a handful of quotes.
- **Ledger outcome:** ledger empty.

## Verification

- This plan holds the inventory, the moved-fact table, the survival counts
  and the ledger outcomes.
- `check_links.py --build` exits 0; `test_docs_review_contract.sh` and
  `test_docs_vocabulary_coverage.sh` pass.
- Every page in the group has `depth:`, and the section-wide check result is
  recorded.
- No group page carries a status line, an exact warning string, a `run.json`
  field list or an outcome table, except passages in a `retained` /
  `deferred` row of `retained.tsv`.
- Checked against the recorded outcome of each unit (`unit_outcomes.tsv`:
  U-N, U-S, U-L `landed` / `fallback` / `deferred:<reason>`), never inferred
  from the files:
  - U-N landed → `development/screen-recording-analysis.md` exists at
    `advanced`, is listed in the built development section, and is reviewed
    and survival-checked. Every walkthrough that cut a class-B fact links the
    U-N section holding it.
  - U-N fell back → the path is not in the commit pathspec, no link this task
    added targets it, and its dependent passages are `retained` (or
    `deferred`) rows.
  - U-S landed → every cut class-C fact is quoted from the skill page in its
    moved-fact row. U-S fell back → its dependent passages are `retained`
    rows.
  - U-L landed → the skill page links U-N's sections, and its `:361`
    sentence links U-N's worked example, not the walkthrough. U-L `deferred`
    (U-N fell back, or the skill page was dirty, with the reason recorded) →
    the `:361` sentence is unchanged, the walkthrough still holds the worked
    example, and its `link` rows are `retained` / `deferred`. Both are
    accepted.
  - Every cut class-A fact cites a skill section that states it (quoted), and
    the walkthrough links that section. `check_citations.py` confirms, for
    every cut row, that the walkthrough's shipping link points to the
    section of the destination's shipping version (this task's `last`, or
    `HEAD` for a destination it does not commit) that contains the quote.
  - Every class-B fact this task moved sits on the new page, never on an
    `intermediate` page; this task adds no `advanced` text to the skill
    page.
- `check_retained.py` exits 0, and every gate claim on a file this task never
  wrote is either refreshed against the current HEAD or unused at commit time
  (not in the pathspec).
- The recompute adds nothing after the last edit, and `revalidate_verdicts.py`
  and `coverage.py` exit 0.

## Post-implementation

Step 9: review; commit the site files as
`documentation: Audit and restructure the screen recording workflow pages (t2258_13)`;
commit the guide and plan by path; archive; then the Step 8 notes.

## Risk

### Code-health risk: medium
- Restructuring could lose a rule, condition or exception while about 400 lines are cut from nine pages, about five groups of facts move to a new `advanced` development page and a few go to the skill page · severity: low (residual, addressed by inline post-phase moved_fact_survival_check) · → mitigation: inline post-phase moved_fact_survival_check
- A survival or review fix could remove or weaken another passage. Covered by the recompute loop and frozen-origin revalidation · severity: low (residual, addressed by inline post-phase moved_fact_survival_check) · → mitigation: inline post-phase moved_fact_survival_check
- An inbound anchor breaks when a numbered heading is renamed (`#6-audio-and-logs`, `#3-check-the-cost-before-reading`, `#slowed-capture`). Bounded by the keep-or-retarget rule (same owner for both ends) and `check_links.py` · severity: low · → mitigation: none
- Edits land on `skills/aitask-screen-recording.md`, which t2258_6 audits later. Bounded by region-limited additions and the Step 8 note · severity: low · → mitigation: none
- A page could turn dirty from another session mid-run, or a destination could fall back after its sources were planned around it. Bounded by the all-or-nothing unit start (`probe` before `claim`), `refresh` for never-written claims, the retained-passage ledger with `check_retained.py`, and the Step 7 reopen rule · severity: low · → mitigation: none

### Goal-achievement risk: medium
- Facts moved to the skill page (detector thresholds, geometry kinds, pick reasons, keys, the status-bar share, `creation_time`) may be wrong, and copying them onto a reference page makes them look authoritative. Each fact is checked in code and recorded `corrected` when wrong · severity: medium (residual: the survival check confirms preservation; only the per-fact code check confirms correctness) · → mitigation: inline post-phase moved_fact_survival_check
- The skill page is tagged `intermediate` but its existing text already holds `advanced` material (status lines, outcome tables, `run.json` fields). This task adds none of that there (new `advanced` facts go to the new development page), but the existing mismatch remains until t2258_6 moves it · severity: low · → mitigation: none (Step 8 note to t2258_6)

Reassessment after the inline post-phase: both levels stay **medium**. Code health stays there because of the number of cut claims, and goal achievement because correctness rests on the per-fact code checks.

### Planned mitigations
- timing: post-phase | name: moved_fact_survival_check | type: test | priority: medium | effort: medium | inline_risk: low | added_complexity: low | addresses: code-health fact loss in the cuts and fix passes; goal-achievement stale moved facts | desc: claim-level comparison of every removed block (sources and the edited skill page) with the current file set by an independent sub-agent, before commit
