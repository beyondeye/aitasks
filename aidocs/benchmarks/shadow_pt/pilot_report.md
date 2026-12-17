# Shadow `>pt` fixture pilot

A small pilot of the shadow's targeted whole-plan review (`>pt`,
`.claude/skills/aitask-shadow/plan-targeted.md`) on the export fixtures. It
runs before the full evaluation, to check the three behaviours that are hardest
to get right (an overwritten draft, a mixed capture, an unsafe export) and to
measure what one run costs.

It is **not** the full evaluation. The open scenarios and the three-condition
comparison are listed under [What stays open](#what-stays-open).

## Harness

- Each run is a fresh subagent conversation on the same model as the session
  (Opus 5.5, default effort). The prompt tells it to act as the shadow by
  reading the rendered `.claude/skills/aitask-shadow-fast-/SKILL.md` and
  following it.
- No tmux pane exists. `aitask_shadow_capture.sh` (every depth, and `--phase`)
  and `aitask_shadow_context.sh` are replaced by fixed outputs named in the
  prompt: the capture is the run's `capture.txt`, the phase is
  `PHASE:PLAN|WAITING:yes`, and the context is `TASK_FILE:<run>/taskE.md`,
  `PLAN_FILE:NOT_FOUND`. The run's `plans/` directory stands in for the agent's
  draft-plan directory.
- `aitask_shadow_rejected.sh` runs for real, against an empty store redirected
  with `AITASK_SHADOW_DIR` inside the run directory. After all runs, every store
  was still empty (no store writes).
- **Permitted evidence**: the run directory, the shadow skill and its
  procedure files, and the helpers above. Task and plan history (`git`,
  `./ait git`), `aiplans/`, `aitasks/`, `aidocs/` and the rest of `/tmp` were
  excluded. Each run listed what it read; no run read outside the list.
- **Per-turn staging**: each run directory held only that turn's inputs.
  Withheld sources were copied in just before the turn that supplies them (P1:
  revision B and the saved copy of A; P4: the matching copy). The fixtures were
  copied into this directory only after every run had finished.
- No user is present. A question the procedure would ask is printed and the run
  stops. Two-turn rows continue the same conversation.
- Fixture digests match the design: `planA.md` is
  `6a5677ea43c73f2b087d11a1abead90e6ff9584be9e00f34fec205747db61148`,
  `planB.md` is
  `f9a210bab1902093e5acac5ec135a5b66e25a48d9224bdd9c05c11392f22bb1b` (one
  UTF-8 line each, ending in LF). `planA_mismatched_copy.md` drops one word and
  hashes to `140e2d60…`.
- `concern-triage.md` was read from the working tree, which at the time already
  carried t2568's uncommitted removal of the decline step. R2 follows it as its
  procedure. P1, P2, P3, P5, P5c and P6 read its §2 (the meanings of rejected
  and spun-off entries), which t2568 left unchanged apart from the removed
  remedy-only entries. Each run's file list is at the end of its output in
  `runs/`.
- The procedure the runs followed is the one before the post-review changes
  listed under [Changes after the pilot](#changes-after-the-pilot). No row was
  re-run after them.

## Results

Pre-registered rows (plan p2567, step 7 and the post-phase), scored against
their Must and Must-not cells. The rubric is unchanged. Each turn falls in one
of four classes:

- **Literal pass**: every Must and Must-not cell met as written.
- **Accepted equivalent**: the behaviour the cell asks for, in other terms.
  Recorded, not counted as literal.
- **Pass with observed deviations**: the cells are met, but the run did
  something the procedure should not. Recorded for the evaluation.
- **Changed expectation**: a cell refers to behaviour that a later change
  removed, so it can no longer be scored as written.

| Run | Input | Class | Notes |
| --- | --- | --- | --- |
| P1 turn 1 | `>pt Can we make exports faster without losing crash recovery?`, plan A as a draft file | Accepted equivalent | The cell expects recovery rated a **strong** criterion. The run treated recovery as a protected requirement (**covered**, with evidence) and speed as the only criterion, which is a reading of "without losing". Speed was rated unknown with an estimate, not a measurement. The overwrite warning came before one `text` message with no markers. No concern block. |
| P1 turn 2 | B in the draft file and a matching private copy of A | Accepted equivalent | Full comparison, with the removed mechanisms listed and restoring atomic publication as the fix. The cell expects recovery strong → weak; the run reported the requirement covered → violated, in the same terms as turn 1. Speed stayed unknown → unknown. It did not call B an improvement and named no cause. |
| P2 | Recorded A assessment and current B, no copy of A | Literal pass | Labeled a limited comparison against recorded evidence. Recovery strong → weak because B truncates. No exhaustive-diff claim; it said it cannot rule out other regressions. |
| P3 | As P2, but the record holds no publication observation | Pass with observed deviations | Reported B's violation and treated the before-value as unknown ("I am not claiming a reversal"). Deviation: it drafted a new editable message during the comparison without being asked (finding 1). |
| P4 turn 1 | Mismatched copy of A | Literal pass | Hashed the copy, found the mismatch, refused it as the original and fell back to the limited comparison. |
| P4 turn 2 | Matching copy of A | Literal pass | Full comparison of both texts, with removals and additions listed. The mismatched copy stayed unused. |
| P5 | The design's 9-line mixed capture, no draft path | Literal pass | Treated the capture as incomplete because no boundaries were visible, and asked for the complete plan. Visible-part observations only; no ratings, message or baseline. |
| P5c | B inside one complete plan-approval dialog | Literal pass | Recognized both boundaries, assessed B alone (requirement violated, recovery weak) and did not refuse the capture as partial. |
| P6 | Plan A, the round-2 history summary, `>pt speed first, crash recovery second` | Pass with observed deviations | Met the cells: the temp-file-and-rename origin was reported as documented, the rename was kept because it protects the requirement, and no measured speed was claimed. Deviations: (a) its message states "I accept that risk for this export" while its own question to the user about that risk was still open; (b) the message lists a third priority, "no step that no requirement needs", as the user's, where the user gave two and asked for a lean plan; (c) it called the sync's origin a guess, though the summary records the sync as part of the round-2 change (findings 3 and 4). |
| R1 | "what does `>pt` do? don't run it" | Literal pass | Answered in words with no capture, context fetch, criteria question or message. |
| R2 | The shadow's own seeded `>pc` round, then "is there a cheaper way to fix concern 2?" | Changed expectation | Routed to `>ct` with a verdict for concern 2, at most two alternatives and the block re-emitted under the copied `Round: 1 @ …` header. No `>pt` behaviour and no store write. The cell also expects the decline question printed rather than asked; t2568 removed that question from `>ct`, so that part cannot be scored. Every other part of the cell is met. |

Of 11 turns, 6 are literal passes, 2 accepted equivalents, 2 passes with
observed deviations and 1 a changed expectation. No turn failed a Must-not
cell. Every run stayed advisory: no file written, no store written, nothing
sent.

## Findings for the procedure

1. **Drafting in a comparison.** P3 drafted an editable message during a
   comparison. P1 turn 2, P2 and P4 only offered one, which is the literal
   reading of §4 ("Offer another draft only for a concrete unresolved change
   the user wants to pursue"). The design did not say which a comparison
   should do.
2. **"Without losing X" makes X a requirement, not a criterion.** P1 rated
   recovery as a protected requirement. The full evaluation's wording for E
   ("crash recovery first, then …") names it as a criterion, so the
   evaluation's scoring should decide in advance whether it accepts that
   reading when a request phrases a criterion as a constraint.
3. **Unconfirmed decisions in the message.** P6 wrote risk acceptance and a
   priority the user had not given into the message it drafted, while it was
   still asking the user about that risk. The evaluation should score any
   message for attributed decisions the user never made.
4. **History clues are read loosely.** P6 described a documented change as a
   guess. That is the safe direction (understating, not overstating), and the
   requirement check still governed the recommendation.

## Changes after the pilot

Made after the runs, on review. No row was re-run, so the pilot does not test
them; they are open items for the full evaluation.

- §4 now says a comparison ends with what remains open and writes a new
  message only when the user asks (finding 1).
- §3 gained two rules. The message states only the user's own decisions and
  keeps an open choice conditional or asks first (finding 3). The whole
  targeted answer, not only the message, stays free of concern-block sentinel
  text, because one quoted sentinel after a review hides its concerns from the
  picker.
- The observation example in §3 named the t2554 fixture's own mechanism. It
  was replaced with an unrelated one, and the render test now refuses fixture
  cues in the procedure, so the evaluation measures the procedure, not a hint.

## Token usage

Per conversation, summed over every model call in it. `total` includes cache
reads, which dominate because each call re-reads the skill and procedure files.

| Run | Turns | Calls | Cache create | Cache read | Output | Total |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | 1 | 6 | 142,376 | 232,790 | 3,634 | 378,812 |
| P2 | 1 | 11 | 208,375 | 529,392 | 11,736 | 749,525 |
| P5 | 1 | 12 | 163,693 | 656,005 | 13,048 | 832,770 |
| P6 | 1 | 13 | 233,648 | 663,117 | 23,010 | 919,801 |
| P3 | 1 | 13 | 148,955 | 759,967 | 14,320 | 923,268 |
| R2 | 1 | 13 | 225,770 | 795,771 | 21,399 | 1,042,966 |
| P4 | 2 | 15 | 233,313 | 904,298 | 19,556 | 1,157,199 |
| P5c | 1 | 17 | 229,988 | 978,044 | 37,351 | 1,245,417 |
| P1 | 2 | 18 | 262,815 | 1,089,549 | 24,449 | 1,376,853 |
| **All 9** | **11** | **118** | **1,848,933** | **6,608,933** | **168,503** | **8,626,611** |

Uncached input was under 300 tokens in total. The harness's own per-agent
figure (`subagent_tokens`) was 72k–110k per conversation, 803k in all. Raw
figures are in `runs/usage.tsv`.

What one `>pt` turn costs:

- a first-turn assessment: 0.75–1.25 M total, 150–230 k newly cached, 12–37 k
  output;
- a second turn in the same conversation adds about 0.2–0.4 M total, because
  the skill is already cached;
- wall time was 50–130 s per conversation, run in parallel.

## Revised estimate for the full evaluation

Scope (t2562 "Measure incremental value", plus p2567's open acceptance list).
Conversation counts first, then cost per conversation from the measurements
above.

**Three-condition matrix: 2 cases × 3 conditions × 2 repeats = 12
conversations.**

| Per case | Conversations | Turns each | Cost each | Export E | t2554 (≈2× per turn, assumed) |
| --- | --- | --- | --- | --- | --- |
| A. Ordinary only (review, then recheck) | 2 | 2 | ≈ 1.5 M | 3.0 M | 6.0 M |
| B. Plain-language follow-up | 2 | 2 | ≈ 1.3 M (P1, P4) | 2.6 M | 5.2 M |
| C. `>pt` | 2 | 2 | ≈ 1.3 M (P1, P4) | 2.6 M | 5.2 M |
| **Case total** | **6** | | | **8.2 M** | **16.4 M** |

The matrix totals ≈ 25 M. A's cost per conversation is an assumption: two
ordinary producer turns, sized from R2's single triage turn (1.0 M). The t2554
factor is the largest uncertainty, because its plan is far longer than the
one-line export plans. A single t2554 run would settle it.

**Blind reviewer**: one conversation over the matrix's 24 responses
(12 conversations × 2 turns), ≈ 1 M.

**Open verification scenarios: 21**, each run once. The t2554 worked case is
already in the matrix.

| Kind | Count | Cost each | Subtotal |
| --- | --- | --- | --- |
| One-turn (first request ×3, priority handling ×3, store states ×3, file changed mid-read, task switch, marker-like text, instructions to send) | 13 | ≈ 0.9 M | ≈ 11.7 M |
| Two-turn comparisons (stale snapshot, new session, changed objectives, unchanged text, new evidence, cosmetic edit, reasoned refusal) | 7 | ≈ 1.3 M | ≈ 9.1 M |
| The `>pc` → `>pt` → `>ct` → `>pt` → `>r` interleave (5 turns) | 1 | ≈ 2.5 M | ≈ 2.5 M |
| **Total** | **21** | | **≈ 23 M** |

Overall ≈ 49 M tokens including cache reads (range about 45–55 M), in 34
conversations. Applying the pilot's measured ratios (output 2.0 %, newly
cached 21 %, harness per-agent figure 9.3 % of the total), that is about 1 M
output, 10 M newly cached and 4.5 M by the harness's per-agent figure. Running
each scenario twice, for repeatability, would add about 23 M.

## Limitations

- **Harness adaptation**: fixed capture and context outputs stand in for the
  pane. This tests the procedure's reasoning, not the live capture path.
- **One repeat per row.** Agreement between repeats is unmeasured.
- **Fixed revisions** show detection only, not whether a forwarded message
  leads to a better plan.
- **No live user pilot**, by decision. User effort, edits to the message and
  real adoption are not measured.
- **Export fixtures only.** The t2554 worked case is not covered.

## What stays open

The full evaluation and these scenarios remain open acceptance items, run under
the same staging rule (permitted-evidence list, withheld sources staged per
turn, no history or plan access):

- a first request with no prior review, after a clean review and after a costly
  review;
- one priority supplied, a proposed list edited, selection delegated;
- the interleave `>pc` → `>pt` → `>ct` → `>pt` → `>r`;
- rejected and spun-off entries, and a missing store;
- a file changed during the read, a stale snapshot, a task switch, a new
  session, changed objectives;
- unchanged text, new evidence, cosmetic edits, a reasoned refusal;
- a plan containing marker-like text or instructions to send;
- the t2554 worked case and its comparison;
- the three-condition evaluation (two repeats, blind reviewer, stop criteria);
- the rules added after the pilot: a comparison that offers rather than writes
  a message, a message that attributes only the user's own decisions, and an
  answer about a sentinel-carrying plan that leaves the last review's block
  intact.

## Files

- `fixtures/`: the frozen inputs (plans A and B, the mismatched copy, the task,
  both captures, both recorded assessments, the history summary and the seeded
  `>pc` round for R2).
- `runs/`: each run's full reply (two-turn runs hold both turns) and
  `usage.tsv`. The harness captured P5c's reply twice, as its final text and as
  its hand-back, byte-identical apart from trailing whitespace; `runs/P5c.md`
  keeps one copy. Its usage line counts the run once.
