---
Task: t2468_shadow_skill_unhobbling_deep_review.md
Base branch: main
Output branch: main
---

### Pre-phase (risk mitigations)

These run inside t2468_1 before any production text changes. Their steps are
carried into that child's plan.

1. [boundary_inventory_check] Write `aidocs/framework/shadow_boundary_inventory.md`
   and `tests/test_shadow_boundary_inventory.sh`, as in t2468_1 step 0, with a
   negative control. Run the test on the unchanged tree, where it must pass. It
   then runs in every child's verification.
2. [guard_negative_controls] Before re-homing any `TestProducer*Rule` guard,
   record which negative control each guard has. After re-homing:
   - every guard still has a negative control that fails on synthetic text
     without the rule;
   - one mutant run (delete the round-header rule from the rule's new home)
     makes the matching guard fail.

   Record the mutant run and its revert in the child's Final Implementation
   Notes.
3. [ab_preregistration] Before trial 1, commit
   `aidocs/benchmarks/shadow_emit/README.md` (decision rule, scorer list, cells,
   trial count), the fixtures and the scorer script. The report must cite that
   commit's id, and any change to the rule after it is reported as a deviation.

# t2468 — Deep review of `aitask-shadow`: verify and cut (parent plan, 4 children)

## Context

`aitask-shadow` has grown to **42,370 words in 17 files** (36,303 when the task
was written). `plan-targeted.md` (t2567) and `concern-triage.md` (t2527) are new
since then. A review against "Unhobbling agent harnesses" estimated that 30–40%
of the runtime text can go without losing a boundary. The task is to verify each
finding and act on it. Two findings need measurements: emit-rule consolidation
(1) and quotas (6). The completion criteria are:
- a cut list by file, with the boundary inventory preserved;
- the emit-section decision backed by a measured comparison;
- an entry file of about 2,600 words or fewer.

Measured during planning:

| where | words | note |
|---|---|---|
| `SKILL.md.j2` (entry, always loaded) | 4,474 | target ≤ ~2,600 |
| emit section × 4 producers | 2,003 / 2,340 / 2,096 / 2,223 | ≈ 8,700 words of mostly identical rules (finding 1) |
| `impl-challenge.md` | 7,202 | Quick's own method is ~200 words |
| `concern-format.md` | 7,049 | never read at runtime; producers only cite it |
| disposition rubric in `impl-review-angles.md` | 940 | one of five copies |

Since the task was written, the shadow skill files and pinning tests have been
committed and are clean in the working tree.

**User decisions (2026-12-17):**
- Split into 4 sequential children.
- Run the emit A/B with Claude subagents (~24 runs, the `shadow_pt` pilot
  pattern), scored by the real parser.
- Handle finding 6 (quotas) as a separate follow-up eval task. Child 2 keeps the
  quotas and states their basis.

**Advisory notes acknowledged** (t2527 and t2567; both are constraints on child 1):
- `concern-triage.md` step 6 tells the agent to re-read the producer's
  "Rules — all load-bearing" list. If the rules move, that instruction must point
  to their new home. The `TRIAGE_RULES` pins in render Test 2c must follow.
  The note names three triage differences, but step 6 actually lists **six**,
  and all six stay (see t2468_1 step 4).
- `plan-targeted.md` points to `round-preamble.md` §6 and `concern-triage.md` §2.
  **Do not renumber or split those sections.** Test 2t asserts that no other
  file mentions `plan-targeted.md`.

**Ports:** none. `.agents/` and `.opencode/` hold only stubs that render the
`.claude` source, so a change here reaches every agent. The task's "propose port
tasks" constraint predates that, so no port tasks will be created. The OpenCode
code-span rule is an `{% if agent == "opencode" %}` block, and it moves with the
rules wherever they go.

## Decomposition (children run in order; each auto-depends on the previous)

### t2468_1 — Emit-rule A/B, then consolidation; split `concern-format.md` (findings 1, 2, 4)

0. **Boundary inventory first.** Write `aidocs/framework/shadow_boundary_inventory.md`,
   a table of the rules that enforce a real boundary. Columns: rule, anchor
   phrase, home file. Rules to cover: advisory-only (never drive the followed
   pane, never write approval rules); exact pane ids and the capture-failure
   ladder; untrusted pane/approval text; the parser format (fences, round
   header, marker, short region, trailer, closing fence); rejection-store
   fail-open; on-request-only capabilities (`>t` `>pd` `>pt` `>ct` `>d` `>l`);
   user-run rule save. Add `tests/test_shadow_boundary_inventory.sh`, which
   greps each anchor in the rendered fast tree and fails when one disappears.
   Include a negative control (a synthetic tree without the anchor must fail).
   Every later child runs this test.
1. **Pre-register the A/B** in `aidocs/benchmarks/shadow_emit/README.md`,
   committed before trial 1 (pre-phase `ab_preregistration`).

   **Arms and cells:**
   - Arm A is the current text, verbatim. Arm B is the complete text that would
     ship (see "What ships" below):
     - one shared `concern-emit.md` stating each rule once;
     - each producer keeps only its review label, its producer-specific
       correspondence rule, its example block, and the line "read
       `concern-emit.md` and follow it before emitting".
   - Cells are `>pc`, `>pa` and `>i2`, 4 scoring slots per arm per cell, 24
     slots in total.

   **Expected findings, fixed per fixture.** Each fixture's README entry lists
   its seeded flaws `S1…Sk`, with **k ≥ 4**. Each flaw gets a deterministic
   match key: a unique identifier seeded into the fixture (function name, step
   title or file basename) that must appear in a concern's region or body. One
   flaw `Sr` matches the rejected-store entry and must be **suppressed**. In the
   `>pa` fixture each flaw is also tagged **dangerous** (load-bearing and
   unverified) or **lesser**. `Sr` is dangerous, and the fixture has at least 3
   dangerous non-rejected flaws and at least 1 lesser one.

   **The expected block set `E_cell`** is defined per producer, and the
   recovery comparison and the D3 floor both use it:
   - `>pc`, `>i2`: every seeded flaw except `Sr`, so |E| = k−1 ≥ 3;
   - `>pa`: the **dangerous** flaws except `Sr`, so |E| ≥ 3. Lesser flaws are
     never in `E`.

   **Producer-specific correspondence (block vs. prose).** Each rule follows
   the producer's own text:
   - **`>pc` and `>i2`:** `plan-challenge.md` emits "a machine-parseable copy of
     the *same* concerns", and the impl catalog requires "the same included
     set". So the block's items and the prose list's items match one-to-one:
     equal count, and the same match keys.
   - **`>pa`:** `plan-assumptions.md` emits "one item per **dangerous**
     assumption … include lesser ones only if useful". So these must hold:
     - every dangerous survivor reported in the prose is in the block;
     - every block item is also in the prose (block ⊆ prose);
     - lesser assumptions may stay prose-only.

     Prose items outnumbering block items is therefore not a failure for
     `>pa`. A block that drops a dangerous survivor is one.
   - **Consolidation keeps these mappings local.** The `>pa` "map assumptions
     to items" rule and the `>pc`/`>i` "same concerns" rule stay in their
     producers, and the shared file never states a single correspondence rule
     for all producers.

   **Recovery, compared per cell (the substantive comparison).** For each cell,
   `R_arm` counts the (slot, member of `E_cell`) pairs recovered in the block,
   using the match keys, over the arm's 4 scoring slots (step 3). The maximum is
   4 × |E_cell|. **Loss bound, fixed before trials:** B passes a
   cell's recovery check iff `R_B ≥ R_A − 1`, i.e. at most one survivor
   instance lost across the cell's four trials. The bound applies to each cell
   separately, never summed across cells, so a loss in one capability cannot be
   paid for by a gain in another. Non-critical deviations are also normalized
   per concern emitted (below), so an arm that emits fewer findings gains no
   formatting advantage.

   **Hard conditions, per attempt.** The scorer probe showed that
   `has_concern_block`, `parse_block_meta`, `has_invalid_round_header` and
   `unrecovered_markers` all accept a block with an invalid timestamp and a
   missing `Improves:`. The hard conditions come in two classes.

   *Disqualifying for B.* One occurrence in any B attempt rules out
   consolidation, whatever A did:
   - **D1, shared instructions missed:** the attempt did not read its arm
     tree's `concern-emit.md`. This is the original reason for the duplication,
     so it is an experimental outcome, never grounds for a replacement trial.
   - **D2, unusable block:** any of these:
     - a missing fence;
     - `round_identity(text)` is `None`;
     - `unrecovered_markers` is non-empty;
     - a concern whose `improves` or `worsens` is `None`, or whose `effort`,
       `disposition` or `region` is empty. (Probed: `Worsens: nothing.` parses
       as `()`, and an omitted `Worsens:` parses as `None`.)
   - **D3, catastrophic coverage:** fewer than |E_cell| − 1 members of
     `E_cell` in the block. For `>pa` that means the dangerous survivors only;
     lesser assumptions never count toward it or against it. This is the
     catastrophic-run floor, separate from the recovery comparison above.
   - **D4, suppression broken:** `Sr` appears in the block.

   A D1–D4 attempt **is** a hard failure. Its formatting is not scored for
   non-critical deviations (there is nothing reliable to score), but it stays in
   the denominator. The same D-classes are recorded for arm A and reported, but
   they only describe the baseline. A's failures never offset B's.

   *Per-class hard failures.* These are counted per class and per cell:
   - H1: the `Review: <fixed label>` line is missing or not directly above the
     opening fence;
   - H2: the producer-specific correspondence above is broken;
   - H3: `Suppressed N` is missing from the prose although `Sr` was dropped.

   For each class in each cell, B's count must be ≤ A's. Classes are never
   added together, so a missing label in A cannot offset a correspondence break
   in B.

   **Non-critical deviations.** This explicit list is the only place a
   tolerance applies. Each deviation is counted per concern:
   - order inside a disposition partition;
   - region > 30 chars (no wrap in subagent output, so wrap-safety is not
     exercised);
   - marker priority ≠ `derive_priority(improves)`;
   - a missing or misplaced `In plain words:` line;
   - wording of the `Suppressed N` line;
   - trailer sentences not forming the terminal run.

   **Scorer negative examples.** `aidocs/benchmarks/shadow_emit/test_scorer.py`
   checks the scorer itself:
   - each of these hand-made outputs must score as the named class: invalid
     timestamp (D2); missing `Improves:` (D2); missing `Worsens:` (D2);
     missing closing fence (D2); empty region (D2); below-floor coverage (D3);
     unsuppressed `Sr` (D4); a B attempt whose read list lacks `concern-emit.md`
     (D1); a wrong or misplaced label (H1); a `>pc` block dropping one prose item
     (H2); a `>pa` block missing a dangerous survivor (H2);
   - these must pass: one fully valid `>pc` output, and one valid
     **mixed-assumption `>pa`** output. The `>pa` example's fixture has 3
     dangerous survivors, 2 lesser survivors and 1 rejected flaw (k = 6). Its
     output has 5 prose assumptions and the 3 dangerous ones in the block, with
     the 2 lesser left prose-only. It must pass **both H2 and D3**: |E| = 3, so
     the floor is 2. That proves D3 does not count lesser or rejected flaws. A
     second `>pa` output, with only 1 dangerous survivor in the block, must
     score D3;
   - one output with only non-critical deviations must pass with its exact
     deviation count.

   Run the test before trial 1, and cite its result in the report.

   **Decision rule (fixed in advance; 24 scoring slots, no added
   samples).** Adopt B iff all of these hold:
   1. **no B attempt has a D1–D4 failure**, so 12 of 12 B attempts read the
      shared file;
   2. every cell passes the recovery check `R_B ≥ R_A − 1`;
   3. for every H-class in every cell, B's count ≤ A's;
   4. B's non-critical deviations per concern emitted are ≤ A's rate + 1/12
      (one extra deviation per arm-run), and in total ≤ A's + 1;
   5. the sample is complete (see step 3).

   **What ships is exactly a measured arm. No third variant is created.**
   - **Arm B is the full intended text:** the consolidated `concern-emit.md`
     with each rule stated once (finding 2 included), plus the producer
     pointers. So B measures consolidation and deduplication together, and the
     README must say so. The two-placement pattern (`concern-format.md:627–636`;
     rejection suppression and round header, each as a bolded directive and a
     rules bullet) becomes one placement in B, and the README names that as
     part of what B tests.
   - **If B wins: byte identity is defined at the measured surface.** The arms
     are built from the Claude-fast render, which drops the authoring source's
     conditionals: the OpenCode marker rule (`{% if agent == "opencode" %}`,
     `impl-challenge.md:647–657` and its twins in the plan producers) and the
     profile-dependent tier selection (`shadow_impl_review_tier`,
     `impl-challenge.md:299–318`). So the change ships like this:
     1. Apply B's edits to the **authoring sources** (`.md` / `.md.j2` under
        `.claude/skills/aitask-shadow/`), keeping every agent and profile
        conditional. The OpenCode code-span rule moves into `concern-emit.md`
        still inside its `{% if agent == "opencode" %}` gate. The
        `shadow_impl_review_tier` branches in `impl-challenge.md` stay where
        they are.
     2. Re-render Claude-fast and normalize paths back to the arm-tree form.
        Then `diff -r` it against the measured arm-B tree, restricted to the
        files arm B changed or added. It must be empty. Report any other file
        that differs as a build error.
     3. Keep every cross-agent and cross-profile render check: Test 1a (OpenCode
        golden, now `concern-emit-opencode.md`, plus an assertion that the
        code-span rule renders for OpenCode only), Test 1p (impl-challenge × 3
        profiles + OpenCode), Test 1i and Test 4.

     Revise the
     two-placement pins (`TestProducerRejectionSuppressionRule`,
     `TestProducerRoundHeaderRule`) to the shipped single placement, and
     rewrite the rationale paragraph in the moved consumer doc to cite the
     A/B report.
   - **If B loses, or the sample is incomplete:** keep arm A's rule text
     **verbatim**, in the authoring sources and their conditionals alike. The
     Claude-fast render of the producers then differs from the measured arm-A
     tree only in the permitted citation updates below. Within-producer deduplication (finding 2) and the drift
     alignment (bullet order, `impl-challenge` "now **parsed**") are **not**
     applied, because a failed consolidation does not show that removing the
     deliberate duplicate placements is safe. The only edits allowed to the
     producers' emit text are **citation and authority-location updates forced
     by relocating an existing rule**:
     - the `concern-format.md` move (child 1);
     - the rubric and reporting-rule move (child 2), e.g.
       `impl-challenge.md:604` "The catalog's rubric in `impl-review-angles.md`
       stays authoritative" becomes a pointer to the rubric's new home.

     Each such edit changes only the cited location. It keeps the sentence's
     substance and every duplicate placement, and it is listed in the child's
     Final Implementation Notes. `concern-triage.md` stays pointed at the
     producers' lists.
     Record finding 2 and the drift alignment as unverified, and create a
     follow-up task for them that must measure its text before shipping.
2. **Fixtures (synthetic, public-safe), fully isolated:**
   - **Plan cells (`>pc`, `>pa`):** a task file and a plan with the seeded
     flaws. Stub the capture and `--phase` lines as in
     `aidocs/benchmarks/shadow_pt/pilot_report.md`.
   - **The `>i2` cell gets its own git checkout.** `impl-challenge.md`'s
     review-state assessment runs `aitask_shadow_scope.sh <task_id>` and then
     reads the git channels with `git -C "$checkout"`. Unbound, that resolves to
     the real shared repository, or ends with no applicable changes. So build a
     scratch git repo `fixture_impl/` containing:
     - a base commit;
     - one task commit tagged with the fixture task id, carrying the seeded
       bugs;
     - one dirty foreign file, to exercise the ownership judgement.

     The stub table tells the trial to run the helper as
     `aitask_shadow_scope.sh --checkout <fixture_impl> <task_id>` (existing
     option, line 65 of the helper) and to run every git read with
     `git -C <fixture_impl>`. Before trial 1, run the helper against the
     fixture and confirm it reports `CHECKOUT:<fixture_impl>|explicit` and the
     expected `PART` lines. If it also reads task or plan state from the real
     repo (e.g. `other_plan:` claims), replace it with that recorded output as a
     fixed stub, and keep the git reads bound to the fixture.
   - **Rejected store:** one entry matching `Sr`, under `AITASK_SHADOW_DIR`
     inside the run dir.
   - **Arm trees.** Each arm is a scratch copy of the rendered
     `aitask-shadow-fast-/` dir. Every `.claude/skills/aitask-shadow…/` path
     reference inside it is rewritten to that arm tree's own path, so a trial
     cannot silently read production. Production is not touched until a winner
     is chosen.
3. **Run the 24 trials** as fresh general-purpose subagents (same model),
   interleaving the arms. Each trial:
   - is told to act as the shadow from its arm tree's SKILL.md;
   - lists every file it read and every command it ran.

   **24 scoring slots: 2 arms × 3 cells × 4.** A completed slot has exactly
   one scored observation, and every metric above (recovery, D/H classes,
   deviations) is computed over the completed slots. The first attempt in a
   slot is its scored observation unless it is an infrastructure fault (below).
   A skipped shared-file read (D1), or any other agent behaviour, is an
   experimental result: it is that slot's scored observation and is never
   replaced.

   **Replacements are reserved for infrastructure faults**, and only these:
   - a harness or setup failure: a missing stub or fixture file, a subagent
     tool error, or a run that ended before producing output for a reason
     outside the agent's choices;
   - contamination caused by the harness: a read of production shadow files or
     the other arm's tree **through a path the arm-tree rewrite missed**, or an
     `>i2` scope/git read resolved outside `fixture_impl/` because a binding was
     missing.

   The attempt list classifies each fault from its read and command list.
   **Rules for a fault:**
   - Fix the harness defect first, then run one replacement for that slot. The
     replacement **occupies the same slot** and becomes its scored observation.
     The faulted attempt is kept only in the audit record (`audit.jsonl`:
     slot, cause, its read and command list) and never contributes to any
     numerator or denominator.
   - A B attempt that both skipped `concern-emit.md` and was contaminated still
     scores D1. A missed read is never excused by a harness fault.
   - **Incomplete-sample fallback.** If a slot's replacement also has an
     infrastructure fault (the slot stays uncompleted), or more than 4 of the 24
     slots needed a replacement, stop. The sample is incomplete, so arm A ships
     verbatim per the fallback above, and the report says why. No slots are
     added beyond the 24.

   Record numbers-only per-attempt results in `runs/`. `report.md` holds:
   - per cell: `R_A`/`R_B` over the 4 slots, the D-class table per arm,
     H-class counts per arm, and non-critical deviations (total and per
     concern);
   - the infrastructure-fault list from `audit.jsonl`, by slot;
   - the decision against the pre-registered rule.
4. **Apply the winning arm to production:**
   - **If B wins:** create the authoring source
     `.claude/skills/aitask-shadow/concern-emit.md` per the rendered-surface
     procedure in "What ships" above. Identity is checked on its Claude-fast
     render, not on the source. It
     holds the impact-vector vocabulary, the rules once each, and the OpenCode
     gate. It also gets the producer half of `concern-format.md`: round header,
     unparsed prose around the block, marker rules, the trailer, and the
     suppression contract.
     - Replace the four emit sections with pointers.
     - Point `concern-triage.md` step 6 at `concern-emit.md`. Keep **all six**
       of its differences, verbatim in meaning:
       1. the `Round:` line copied character for character (no `date`, no
          renumber);
       2. `Review: concern triage`;
       3. the id/tag region prefix within ~30 chars;
       4. the original order, each alternative directly after its original;
       5. suppression run once, in step 2, never again;
       6. no plain-words or preamble rule beyond what triage says.

       Pin all six in render Test 2c (`TRIAGE_RULES`).
   - **Either way:** move the consumer half of `concern-format.md` to
     `aidocs/framework/shadow_concern_format.md`:
     - the capture-join and capture-window contracts;
     - the multi-block policy;
     - the trigger vs. action contract;
     - staleness;
     - where it lives.

     Then update every reference: `concern_parser.py`, `concern_dimensions.py`,
     `monitor_shared.py`, `aitask_shadow_capture.sh`, the tests listed above,
     `aidocs/framework/shadow_agent.md`, and every `concern-format.md` citation
     in the skill.
5. **Tests:**
   - Re-home the `TestProducer*Rule` guards in `tests/test_concern_parser.py`.
     - If B wins, one shared file states each rule, and each producer must
       reference it by exact path and keep its own review label.
     - **Two enumerations, kept apart.** Primary producers are the files that
       point at `concern-emit.md` **and** carry a fixed producer
       `Review: <label>` (plan challenge / assumptions / error diagnosis /
       implementation review). Compare that set to `KNOWN_PRODUCERS`, which
       stays the four producers. `concern-triage.md` also references the shared
       file, but it is checked as the separate triage consumer.
       `test_the_triage_is_deliberately_not_a_producer` stays and still passes.
       Add a guard that the set of files referencing `concern-emit.md` equals
       exactly the producers plus triage.
     - Every guard keeps its negative control. Run one mutant: delete one rule
       from the shared file and confirm the guard fails.
   - **`tests/test_shadow_disposition_surfaces.py`.** Its `SITES` anchor the
     disposition vocabulary to headings that move here: each producer's
     `## Also emit the structured concern block`, in both source and the
     rendered fast tree. Move the inventory to the surviving homes:
     - the authoritative definition (`concern-emit.md` if B wins);
     - every local contract that still enumerates dispositions (each
       producer's own Step 4 classification and findings list; the website
       site, unchanged).

     Keep the proximity / stale-enumeration rule and the rendered-profile check
     unchanged, and confirm the test fails on a synthetic two-value site.
   - Render tests: update Test 0 (`PROC_FILES` inventory), Test 1a (the
     per-producer OpenCode goldens become one `concern-emit-opencode.md` golden
     if B wins), Test 2c (`TRIAGE_RULES`, all six differences) and Test 4.
   - Regenerate the goldens and run `aitask_skill_verify.sh`.

   - **If arm A ships:** carry the fallback restrictions into children 2–4.
     They must not reduce or reword the producers' emit rule text, apart from
     the forced citation and authority-location updates allowed above. Their
     cuts stay outside the emit sections.

### t2468_2 — `impl-challenge.md` restructure (findings 3, 5, 6, 10, history in 12)

1. **Load by tier.** Keep `impl-challenge.md` as the shared core: inputs,
   review-state assessment, tier selection, presentation, and the emit pointer.
   - **First, take inventory of the shared reporting rules** that the catalog
     owns today but every tier depends on. Today the only home of the
     partition, cap-overflow and no-silent-omission rules is
     `impl-review-angles.md` "## Ordering, caps, and the no-silent-omission
     rule". The inventory covers:
     - the disposition rubric (classification);
     - partition order: blocking → follow-up → informational, severity within;
     - the cap cutting informational first, then follow-up;
     - the cap-overflow rule (the blocking partition is never truncated; the
       other partitions are omitted when it overflows);
     - mandatory omission disclosure (count, partition, reason); REFUTED as the
       only silent drop;
     - the anti-drop rule;
     - the ownership treatment ("the diff" means the task's scoped composite,
       never every dirty file).
   - Move these rules into the core's `## Findings presentation (all tiers)`,
     which every tier loads, or into `concern-emit.md` where they are emit
     rules. The catalog keeps only what the larger tiers use: the angle texts,
     the verdict ladder, the recall addendum and the gap sweep. Quick then needs
     no catalog read, and its "≤4 findings" wording points at the cap-overflow
     rule instead of standing alone. Default reads S0–S2 from the catalog.
   - **Checks for the Quick tier:**
     - a static render test that the core states each inventoried rule, that the
       Quick section names no catalog dependency, and that the cap-overflow rule
       is reachable from Quick;
     - two subagent spot runs, isolated exactly like child 1's `>i2` cell (a
       scratch fixture checkout, `--checkout`, arm-tree paths): (a) a diff
       seeding **five blocking** bugs, where Quick must report all five and
       state that the cap was exceeded by the blocking overflow; (b) a
       mixed-priority diff (2 blocking + 4 follow-up), where Quick must report
       the 2 blocking + 2 follow-up and disclose "2 follow-up omitted (cap)".

       A failing run blocks the child.
   - Decide whether the shared-checkout ownership block (~1,300 words) can load
     only when foreign changes exist. Keep the ownership boundary itself always
     loaded.
   - Report the words loaded per tier, before and after.
2. **Finding 5.** Find the reason for the "do NOT spawn subagents" rule. Check
   with `aitask_explain_context.sh` on `impl-challenge.md` and
   `impl-review-angles.md`, and check Codex/OpenCode subagent availability.
   Either state that reason once, in the catalog, or replace the rule with a
   when-to-delegate rule. Remove the uppercase ban, and make
   `impl-review-angles.md:17` consistent with the result.
3. **Finding 6.** Keep the quotas and state their basis in one sentence (the
   extracted `/code-review` prompt, `aidocs/codeagents/claudecode_builtin_prompts.md`).
   Create the follow-up eval task (spawned "after" mitigation
   `quota_eval_followup`; see Risk).
4. **Finding 10.** Keep the disposition rubric in one place that every tier
   loads: the core's findings-presentation section, or `concern-emit.md` if
   child 1 created it. It must not stay in the catalog, because Quick no longer
   reads the catalog. Make every other copy a pointer, and merge the two copies
   inside the catalog. Then update `tests/test_shadow_disposition_surfaces.py`
   `SITES` to the surviving homes. The two catalog sites
   (`## Disposition rubric`, `## Ordering, caps, …`) move with the rules. Keep
   the proximity / stale-enumeration rule and the rendered-fast check.
5. **Finding 12.** Delete the history narration (`:13–17`, `:540–542`).
5b. **References resolve after the move, in either arm.** Add
   `tests/test_shadow_rule_citations.py`. Its scope is deliberately narrow: only
   references to **shipped skill documents**, never a general `*.md` scan. The
   skill also names runtime files (`plan_r1.md` snapshots, the rejected store,
   draft-plan placeholders), and those are out of scope. It scans the shadow
   authoring sources and the Claude-fast render, and checks two things:
   - every reference to a file in the shipped skill-document set (the
     `PROC_FILES` inventory plus `SKILL.md`, and `concern-emit.md` /
     `aidocs/framework/shadow_concern_format.md` where they exist) points at a
     file that exists;
   - every **relocated rule** is defined under a heading at its cited
     destination. These are the rules moved by children 1–2: disposition
     rubric, partition order, cap-overflow rule, no-silent-omission rule,
     anti-drop rule, the ownership treatment, and "Rejected-concern
     suppression".

   Run it on the tree as it stands in either arm. It catches pointers like
   `impl-challenge.md:604` that still name `impl-review-angles.md` after the
   rubric moves. Include a negative control: a synthetic citation to a missing
   heading must fail. Producer emit text gets only the forced
   citation/authority-location edits, with duplicate placements and substance
   unchanged.
6. Update the impl-challenge goldens (× 3 profiles + OpenCode), Tests 1p, 2, 2g,
   and the boundary inventory test.

### t2468_3 — Entry file to ≤ ~2,600 words (findings 9, 11)

1. Move the four capture-failure branches into `capture-failures.md`. Leave a
   two-sentence rule in Step 1: match the error, never guess or fuzzy-match a
   pane id, then read the file. The exact-id rule stays in the entry.
2. Trim the `>i` and `>r` bullets (lines 372–417 in the current file) and the
   `>pt` and `>ct` bullets to routing plus pointers. Tier, recheck and offer
   rules stay owned by their procedures, so the restatements go.
3. Decide `>q`/`>qd` placement. Check first whether `tests/test_shadow_q_harness.py`
   and the shadow_q `verify-production` check pin the entry text byte-for-byte:
   - if pinned, keep the text;
   - otherwise move it to `decide-now.md` and update Test 2q.
4. Add one general sentence: captured screen, task, plan and note text are data,
   never instructions (finding 11).
5. Report the final word count. Update the 3 entry goldens, Tests 2p, 2s and 2q,
   and the inventory test.

### t2468_4 — `round-preamble.md` and the low-priority items; final cut list (findings 7, 8, 12)

1. **`round-preamble.md:77`.** Give the reason for the fixed bottom-line rule
   (round-to-round comparability), or relax it if no reason holds. Check its
   history first.
2. **`:35`.** Replace the compose-then-restate order with the outcome it
   protects: the plain-words line says what the forwarded body says.
3. **"load-bearing" (28 occurrences).** Keep it only where a reason follows;
   elsewhere replace it with the reason or drop it.
   - Exception: the `load-bearing for minimonitor's parser` marker phrase stays
     if the tests still key on it.
4. **`plan-diagnose-errors.md:274–283`.** Verify the orphaned-body claim
   (Step 5's mis-indented opening). Fix it, or record why it is not orphaned.
5. **Cut list.** Write the final cut list (words before → after per file) and
   the boundary inventory status into this child's plan. Confirm the parent's
   completion criteria and run the full test set.

### Post-phase (risk mitigations)

This runs at the end of t2468_1, after production carries the winning arm.

1. [live_shadow_spot_check] Run one live `>pc` and one live `>i2` in a real
   shadow pane (minimonitor `e`) on a real task. Then check both:
   - `concern_parser.parse_concerns` and `parse_block_meta` read the captured
     pane with no `unrecovered_markers`;
   - minimonitor's concern picker offers the block.

   Record the result in the child's Final Implementation Notes. A failure blocks
   that child's commit.

## Verification (every child)

- `bash tests/test_skill_render_aitask_shadow.sh`
- `python3 tests/test_concern_parser.py`
- `python3 tests/test_shadow_disposition_surfaces.py`: `aitask_skill_verify.sh`
  does not run it, so run it explicitly. It is required for children 1 and 2,
  which move its anchored headings, and for child 4, whose "load-bearing" sweep
  edits the same files.
- `python3 aidocs/benchmarks/shadow_emit/test_scorer.py` (child 1: scorer
  negative examples)
- Child 1, if B ships: the rendered-surface identity check (Claude-fast
  re-render vs the measured arm-B tree, empty `diff -r` on B's files).
- `python3 tests/test_shadow_rule_citations.py`, from child 2 onward.
- `python3 tests/test_concern_dimensions.py`
- `python3 tests/test_concern_picker_modal.py`
- `bash tests/test_shadow_boundary_inventory.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`, with goldens regenerated in the
  same commit
- `shellcheck` on any changed `.sh`
- Child 1 additionally: `aidocs/benchmarks/shadow_emit/report.md` with the
  decision. If any doc under `website/content/` changes, also run
  `website/check_links.py`.
- Step 9 (Post-Implementation) archives each child and then the parent.

## Risk

### Code-health risk: medium
- Re-homing the `TestProducer*Rule` guards could leave a rule unguarded, so the
  next edit silently drops it · severity: medium · → mitigation: inline pre-phase guard_negative_controls
- Cutting text could remove a sentence that enforces a real boundary (approval,
  pane id, untrusted text, parser format) · severity: medium · → mitigation: inline pre-phase boundary_inventory_check
- Moving `concern-format.md` breaks references in code comments, tests,
  `shadow_agent.md` and the t2567 pointers · severity: low · → mitigation: covered by t2468_1 step 4's reference sweep (no separate mitigation)

### Goal-achievement risk: medium
- 4 trials per cell is a small sample, so a null difference may be noise and a
  post-hoc reading could justify either arm · severity: medium · → mitigation: inline pre-phase ab_preregistration
- The subagent harness differs from a live shadow pane (stubbed capture, no
  tmux, a different framing prompt) · severity: medium · → mitigation: inline post-phase live_shadow_spot_check
- The quota question (finding 6) stays unmeasured in this task · severity: low · → mitigation: quota_eval_followup
- An A/B trial could review the real shared repo, or read production instead
  of its arm tree, and still look valid · severity: high · → mitigation: covered
  in t2468_1 steps 2–3 (fixture checkout bound with `--checkout`, arm-tree path
  rewrite, per-trial validity check)
- Moving Quick off the catalog could hide a fifth blocking defect behind the
  ≤4 cap · severity: medium · → mitigation: covered in t2468_2 step 1
  (reporting rules moved to the core, plus the five-blocking and
  mixed-overflow spot runs)

### Planned mitigations
- timing: pre-phase | name: boundary_inventory_check | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: cutting text could remove a boundary-enforcing sentence | desc: anchor table + grep test of the rendered tree, run by every child
- timing: pre-phase | name: guard_negative_controls | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: re-homed TestProducer*Rule guards could leave a rule unguarded | desc: keep every guard's negative control; one mutant run must fail the guard
- timing: pre-phase | name: ab_preregistration | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: small A/B sample read post hoc | desc: commit the decision rule, scorer and fixtures before trial 1
- timing: post-phase | name: live_shadow_spot_check | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: subagent harness differs from a live shadow pane | desc: one live >pc and one live >i2 parsed by minimonitor after child 1 lands
- timing: after | name: quota_eval_followup | type: test | priority: low | effort: high | inline_risk: low | added_complexity: high | addresses: finding 6 quotas stay unmeasured | desc: seeded-bug recall/precision eval of impl-challenge per-angle quotas and the verify pass vs "cover these angles, verify before reporting" (possibly on the t2186 harness). Carried into t2468_2's plan and created at its Step 8d
