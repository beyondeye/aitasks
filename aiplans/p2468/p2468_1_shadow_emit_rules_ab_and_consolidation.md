---
Task: t2468_1_shadow_emit_rules_ab_and_consolidation.md
Parent Task: aitasks/t2468_shadow_skill_unhobbling_deep_review.md
Sibling Tasks: aitasks/t2468/t2468_1_*.md, aitasks/t2468/t2468_2_*.md, aitasks/t2468/t2468_3_*.md, aitasks/t2468/t2468_4_*.md
Archived Sibling Plans: aiplans/archived/p2468/p2468_*_*.md
Base branch: main
Output branch: main
---

## Context

Child of t2468, the deep review of `aitask-shadow` (42,370 words in 17 files).
The parent plan `aiplans/p2468_shadow_skill_unhobbling_deep_review.md` was
approved after five review rounds (2026-12-17/18), and this child's steps are
copied from it verbatim. Read the archived plans of earlier siblings first:
t2468_1's decision (arm A or arm B) constrains every later child.

**Advisory notes acknowledged** (t2527 and t2567; both are constraints on child 1):
- `concern-triage.md` step 6 tells the agent to re-read the producer's
  "Rules — all load-bearing" list. If the rules move, that instruction must point
  to their new home. The `TRIAGE_RULES` pins in render Test 2c must follow.
  The note names three triage differences, but step 6 actually lists **six**,
  and all six stay (see t2468_1 step 4).
- `plan-targeted.md` points to `round-preamble.md` §6 and `concern-triage.md` §2.
  **Do not renumber or split those sections.** Test 2t asserts that no other
  file mentions `plan-targeted.md`.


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


## Steps — t2468_1: Emit-rule A/B, then consolidation; split `concern-format.md` (findings 1, 2, 4)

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


Step 9 (Post-Implementation) archives this child.

## Risk

### Code-health risk: medium
- Re-homing the `TestProducer*Rule` guards could leave a rule unguarded · severity: medium · → mitigation: inline pre-phase guard_negative_controls
- Cutting text could remove a boundary-enforcing sentence · severity: medium · → mitigation: inline pre-phase boundary_inventory_check
- Moving `concern-format.md` breaks references in code comments, tests, `shadow_agent.md` and the t2567 pointers · severity: low · → mitigation: covered by step 4's reference sweep

### Goal-achievement risk: medium
- 4 slots per cell is a small sample, open to a post-hoc reading · severity: medium · → mitigation: inline pre-phase ab_preregistration
- The subagent harness differs from a live shadow pane · severity: medium · → mitigation: inline post-phase live_shadow_spot_check
- A trial could review the real shared repo, or read production instead of its arm tree · severity: high · → mitigation: covered in steps 2–3 (fixture checkout, path rewrite, fault classification)

### Planned mitigations
- timing: pre-phase | name: boundary_inventory_check | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: cutting text could remove a boundary-enforcing sentence | desc: anchor table + grep test of the rendered tree, run by every child
- timing: pre-phase | name: guard_negative_controls | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: re-homed TestProducer*Rule guards could leave a rule unguarded | desc: keep every guard's negative control; one mutant run must fail the guard
- timing: pre-phase | name: ab_preregistration | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: small A/B sample read post hoc | desc: commit the decision rule, scorer and fixtures before trial 1
- timing: post-phase | name: live_shadow_spot_check | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: subagent harness differs from a live shadow pane | desc: one live >pc and one live >i2 parsed by minimonitor after this child lands
