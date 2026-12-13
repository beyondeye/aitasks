---
Task: t2505_document_model_supersession_in_add_codeagent_guide.md
Base branch: main
Output branch: main
---

# t2505: Document the model supersession registry in the add-a-code-agent guide

## Context

`aidocs/framework/adding_a_new_codeagent.md` mentions the supersession registry
(`lib/model_supersessions.json` / `lib/model_supersession.py`) only in a §3
bullet, §10's `--allow-opencode` note, the skill-file list and the removal
residue list. Someone adding an agent cannot tell from it that they must decide
how the agent's model names split into lines and variants (`STRICT_AGENTS`
membership), nor which files to touch. t835_1 (agy) has that decision pending.
Goal: one dedicated subsection that explains the mechanism, the seed invariant,
the naming decision (with measured values) and every touchpoint, plus pointers to
it from the existing mentions. Documentation only.

## Coordination with t2503 (live, same file)

t2503 (`Implementing`, live session pid 2544902) has an uncommitted prose pass
over the whole guide (152+/151- lines). Rules (my memory
`feedback_shared_file_gate_before_edit_not_commit`):

- Do **not** edit `aidocs/framework/adding_a_new_codeagent.md` until t2503's
  hunks are committed. The gate is the pre-phase step `t2503_handover_gate`
  below (handover via `task-status 2503` = `STATUS:Done` or explicit user
  confirmation, plus quiet index-vs-HEAD and worktree-vs-index diffs). A clean
  diff alone is not a handover.
- If the gate fails at the Checkpoint, the expected choice is "Approve and stop
  here" (plan committed, task back to Ready, re-pick after t2503 lands).
- Write the new text under t2503's prose rules (doc_update_guide "Prose rules"):
  no em dashes as connectors, no bold for emphasis, current state only. Do not
  renumber sections (t2503 checks `grep -c '^## '` = 25; a `###` subsection
  keeps that true).
- After the gate passes, re-read the landed §3, §10, §23d and §24 text, since t2503
  reworded them; apply the edits below on top of that text.

## Facts the section states (all measured in this session against HEAD cbfc9ec8f)

- Table: `version` 1, `agents` = claudecode (14 edges), codex (12), opencode (64).
  Edge entry `{"by", "source"[, "variant_change"]}`. Example real edge:
  codex `gpt5_6_sol -> gpt6_sol`. (The task body's `gpt_5_5_sol -> gpt_5_6_sol`
  does not exist; it will not be used.)
- Semantics (module docstring, `lib/model_supersession.py`): global per agent,
  same agent only; chain followed to the furthest successor registered and not
  `status: unavailable` (`offer_target`); a cycle gets no offer; `_1m` siblings
  derived by `sibling_eligibility` (suffix `SIBLING_SUFFIX = "_1m"` only).
- Consumers are agent-agnostic: `load_registries` globs every
  `models_<agent>.json`; `install.sh` `check_superseded_model_defaults`,
  `ait codeagent check-superseded`, settings TUI Agent Defaults tab.
- Seed invariant: `ShippedTableTests.test_seed_invariant_and_sibling_completeness`
  (`seed_violations`, `missing_sibling_edges`, `find_offers` over the seed all
  empty). Kept true by `_declare` / `plan_promotion`: `BLOCKED:partial`
  (promote-config, replaced model still another op's seed default),
  `BLOCKED:in_seed` (record-supersession), `BLOCKED:seed_invariant` (both).
- Contract: `test_every_edge_meets_the_contract` runs `edge_contract_problems`
  against `seed/models_*.json` names (not `aitasks/metadata/`). It flags
  `family:` for **every** agent, while the recorder only `WARN:family`s a
  cross-line edge for a non-strict agent (blocks it for a strict one), so for a
  non-strict agent the test is the real gate.
- Naming, measured with `family()` / `variant()`:

  | name | default rule | `STRICT_AGENTS` rule |
  |---|---|---|
  | `claude_opus_5_5_high` | `claude`, `""` | `claude_opus`, `high` |
  | `claude_sonnet_5_5_low` | `claude`, `""` | `claude_sonnet`, `low` |
  | `gemini_4_hydrogen_high` | `gemini`, `""` | `gemini`, `hydrogen_high` |
  | `gpt5_6_sol` (codex) | `gpt`, `""` | `gpt5`, `sol` |
  | `gpt6_sol` (codex) | `gpt`, `""` | `gpt6_sol`, `""` |
  | `gpt6_1_sol` (codex) | `gpt`, `""` | `gpt6`, `sol` |
  | `gemini_3_pro_256k` | `gemini`, `""` | `gemini`, `pro` |

  Every cell re-measured with the pair probe below (an earlier draft
  extrapolated the `gpt6_sol` cell from `gpt6_1_sol`; it was wrong).

  What the strict rule does to names without a provider prefix (measured over the
  shipped table's claudecode and codex edges): it treats the first `_` token as
  the provider, so the result depends on the token shape, not on "version bump"
  as such.
  - A bump within one major version survives: `gpt5_5_sol -> gpt5_6_sol` is
    (`gpt5`, `sol`) on both sides.
  - A major bump breaks the line: `opus4_8 -> opus5` is `opus4` -> `opus5`
    (4 of 14 claudecode edges break this way).
  - Whether a minor-version token is present changes the split itself:
    `gpt6_sol` -> (`gpt6_sol`, `""`) but `gpt6_1_sol` -> (`gpt6`, `sol`), so
    `gpt6_sol -> gpt6_1_sol` breaks (7 of 12 codex edges break; some, such as
    `gpt5_5 -> gpt5_6_sol`, are intended tier changes that would need a recorded
    `variant_change`).
  - Digit-bearing suffix tokens are dropped from the variant (`256k` in
    `gemini_3_pro_256k`), so two names that differ only in such a token share a
    line and variant.

  So the guide does not state a shape rule. It tells the author to list the
  agent's intended predecessor pairs from the real catalogue, and the pairs that
  must never be recorded (cross-vendor, cross-line, cross-tier, different
  context size), and to run the naming check under both rules. The check only
  compares how the parser splits two names. It does not run the recorder or the
  contract test, and it cannot see what the parser drops. Measured:
  `gemini_3_pro_256k` and `gemini_3_pro_1m` split identically under both rules
  (`gemini`/`""` default, `gemini`/`pro` strict). The guide therefore separates
  three outcomes for a pair the check calls "line differs" or "variant differs":
  - Recorder, strict agent: refused (`BLOCKED:family`, or `BLOCKED:variant`
    unless a reason is recorded).
  - Recorder, non-strict agent: a line change is recorded with `WARN:family`;
    variant is always `""`, so a tier change is invisible.
  - Contract test (`edge_contract_problems` via
    `test_every_edge_meets_the_contract`): rejects a line change for every agent,
    and a variant change without `variant_change` (which can only occur for a
    strict agent). So a non-strict edge written with `WARN:family` fails the
    shipped-table test.

  Choose the rule under which every intended pair reads `ok` (or differs only in
  a tier change you mean to record) and every forbidden pair reads as differing.
  When neither rule can express a required distinction (a forbidden pair reads
  `ok` under both, as with the `256k`/`1m` example), do not record the affected
  edges until the naming or the parser is fixed. Rename the registry names, or
  open a task to extend `_split_prefixed` / `family()`. The `_1m` sibling
  mechanism covers only the literal `_1m` suffix.
- `agents.<agent>` needs no seeding: `_declare` does `setdefault`. Key = the
  agent-string name (`^[a-z]+$`), same as `models_<agent>.json`.
- `validate_agent --allow-opencode` is hard-coded to the literal `opencode`.
- `aitask-add-model` skill's Lineage question proposes candidates by leading
  letters (the default rule), regardless of `STRICT_AGENTS`.
- Supersession tests: `test_model_supersession.py` (ShippedTableTests is generic;
  `FamilyTests` holds opencode-only cases), `test_add_model.sh` (claudecode
  fixtures plus Test 15 for opencode's record-supersession),
  `test_install_superseded_models.sh`, `test_install_superseded_prompt_pty.py`,
  `test_settings_superseded_models.py` (claudecode/opencode fixtures; mechanism
  tests, no per-agent list).

## Implementation (file: `aidocs/framework/adding_a_new_codeagent.md` only)

### Pre-phase (risk mitigations)

1. [t2503_handover_gate] Immediately before the first edit of the guide,
   require both:
   - handover: `./.aitask-scripts/aitask_query_files.sh task-status 2503`
     prints `STATUS:Done` (it looks in the archive too, unlike `resolve`, whose
     `NOT_FOUND` only means "not among active tasks"), or the user confirms the
     handover explicitly in chat;
   - clean file, both layers checked separately:
     `git diff --cached --quiet HEAD -- aidocs/framework/adding_a_new_codeagent.md`
     (index vs HEAD) and
     `git diff --quiet -- aidocs/framework/adding_a_new_codeagent.md`
     (working tree vs index) both exit 0. `git diff --quiet HEAD` alone is not
     enough: a staged edit followed by an unstaged reversal makes it pass while
     both layers hold changes (verified in a scratch repo).

   If either fails, do not edit: stop and ask the user whether to wait or to
   take "Approve and stop here".

   Once t2505 has written to the file, a clean diff is no longer the test (my own
   hunks are there). Before each later write and before the commit, run
   `git diff HEAD -- aidocs/framework/adding_a_new_codeagent.md` and confirm
   that every hunk is one of this plan's intended edits (the §3a insert, the §3
   pointer, and the §10 / §23d / §24 pointers). I never stage this file before
   the path-scoped commit, so `git diff --cached --quiet HEAD -- <file>` must
   still exit 0 there: a staged change is another session's. Any foreign hunk
   in either layer means stop and ask.

### Main steps

1. Re-read §3, §10, §23d, the §23g residue list and §24 as t2503 landed them.

2. Add `### 3a. Model supersession registry` at the end of §3 (before its
   `---`). Content, in this order, prose rules applied:
   - What it is for: one paragraph + the four semantics bullets above; link to
     the module docstring of `.aitask-scripts/lib/model_supersession.py` as the
     source of truth ("summarised here; the docstring is authoritative"). Say the
     table is framework-owned, replaced on upgrade, and written only in the
     framework repo by `promote-config` / `record-supersession` through the one
     guarded edge-adder `_declare`.
   - The seed invariant: the test that enforces it and how the recorder keeps it
     true (the three `BLOCKED:` reasons).
   - Deciding how the agent's names split into lines: the two rules
     (`_FAMILY_RE` leading letters vs `_split_prefixed`), the measured table
     and the strict-rule behaviour list above, and the decision procedure (list
     the intended predecessor pairs from the real catalogue, plus pairs that
     must never be recorded; run the probe; pick the rule that accepts the first
     set and refuses the second), the three-outcome distinction (recorder strict /
     recorder non-strict / contract test), and the "neither rule fits → fix
     naming or parser before recording" instruction. The guide labels this a
     naming check (parser split only, not a recorder or contract run) and carries it
     verbatim (run from the repo root; it was executed as written in this
     session):
     ```bash
     printf '%s\n' "gpt5_5_sol gpt5_6_sol" "gpt5_6_sol gpt6_sol" "gpt5_5 gpt5_6_sol" |
     PYTHONPATH=.aitask-scripts/lib python3 -c '
     import sys, model_supersession as m
     for line in sys.stdin:
         old, new = line.split()
         for rule, a in (("default", None), ("strict", "opencode")):
             lo, ln = m.family(old, a), m.family(new, a)
             vo, vn = m.variant(old, a), m.variant(new, a)
             verdict = "ok" if lo == ln and vo == vn else ("line differs" if lo != ln else "variant differs")
             print(f"{old} -> {new} [{rule}]: ({lo},{vo!r}) -> ({ln},{vn!r}) {verdict}")
     '
     ```
     with a note that passing `"opencode"` previews the strict rule because the
     functions only test `STRICT_AGENTS` membership, and that the example
     pairs are codex's, to be replaced by the new agent's.
   - Consequences of membership: a strict agent's recorder refuses
     `BLOCKED:family` and `BLOCKED:unlisted_old`, and `BLOCKED:variant` unless a
     reason is recorded; a non-strict agent gets `WARN:family` only, and the
     shipped-table contract test is the gate.
   - Tier changes for a strict agent. Only `record-supersession` accepts
     `--variant-change "<reason>"` (stored as `variant_change`);
     `promote-config` has no such flag, so a promotion whose implied edge
     changes tier is refused with `BLOCKED:variant`. The route: move the seed
     defaults with `promote-config --no-supersession`, then, once the
     predecessor is no longer any seed default (otherwise `BLOCKED:in_seed`),
     record the edge with
     `record-supersession --agent <a> --old <old> --new <new> --variant-change "<reason>"`.
     This matters only for a manually registered strict agent; opencode, the
     one strict agent today, has no promotion path.
   - Touchpoints table (site → what to do), each checked above:
     `STRICT_AGENTS` (+ docstring and its comment, which name opencode);
     `lib/model_supersessions.json` (nothing to seed; key naming);
     `seed/models_<new>.json` (both ends of every edge listed, any status);
     `aitask_add_model.sh` (manual agent: `SUPPORTED_AGENTS`, §10; CLI-discovered:
     the `--allow-opencode` carve-out is literal and must be widened);
     `supersession-lineages.md` step 1 (candidate rule row for the agent);
     `aitask-add-model` SKILL.md Lineage candidates (leading letters; revisit for
     a strict, manually registered agent);
     tests (what is generic, what to add: a `FamilyTests`-style case for a strict
     agent or a `test_other_agents_keep_leading_letters_and_no_variant` assertion
     for a default one; a Test-15-style case in `test_add_model.sh` for a
     CLI-discovered agent); the offer path (nothing to change, and why).
   - Model-id shape changes on an existing agent: re-run the probe on the new
     names, check existing edges still meet the contract, and cross-reference
     §24 (OpenCode 2.x, t2498).

3. Replace the §3 item-2 bullet about `lib/model_supersessions.json` /
   `lib/model_supersession.py` with a one-line pointer to §3a (keep that it reads
   the registry for offers).

4. Small pointers elsewhere (no other rewording):
   - §10: after the `--allow-opencode` bullet, add "(see §3a)" or equivalent.
   - §23d skill-file list: `supersession-lineages.md` entry → "per-agent lineage
     rules: add the new agent's candidate rule to step 1 (§3a)".
   - §24 table, row "Model discovery and id format": add §3a to the Section
     column and "the line/variant split of model names" to Sites.
   - Index: add no entry (it lists `##` sections only).

5. Website page `website/content/docs/development/adding-a-new-code-agent.md`:
   no edit. It is a pointer page that names "its model registry" and links
   `/aitask-add-model`, whose page already explains supersession for users; the
   naming decision is contributor detail that belongs in `aidocs/`.

6. Follow-ups (not code changes here): none found as defects. The literal
   `--allow-opencode` carve-out and the leading-letter candidates in the
   add-model skill are documented as touchpoints for a future agent, not bugs.

### Post-phase (risk mitigations)

1. [claim_probe] After writing, extract every identifier the new §3a cites
   (functions, constants, test classes and methods, `BLOCKED:`/`WARN:` reasons,
   file paths) and `grep -n` each one in `.aitask-scripts/lib/model_supersession.py`,
   `.aitask-scripts/aitask_add_model.sh`, `.aitask-scripts/aitask_model_supersession.py`
   and `tests/`, and `ls` each path. Copy the pair probe out of the written
   guide text exactly as it stands there and run it. Then run it with every name
   in §3a's table (as self-pairs, e.g. `"gpt6_sol gpt6_sol"`) and compare the
   output cell by cell against the table, and run `"gemini_3_pro_256k gemini_3_pro_1m"`
   to confirm the collision example still reads `ok` under both rules. Re-run the shipped-edge counts (4/14
   claudecode, 7/12 codex break under strict) if the guide quotes them. Fix
   every mismatch in the doc before committing.

## Verification

- `grep -c '^## ' aidocs/framework/adding_a_new_codeagent.md` prints 25.
- Run the pair probe copied from the guide's text (see claim_probe) and compare
  with the table in §3a.
- `PYTHONPATH=.aitask-scripts/lib python3 -m unittest tests.test_model_supersession -k ShippedTable -k Family`
  (or the file directly) still passes. It is unchanged code, but this confirms the test names
  the doc cites exist and are green.
- `grep -n 'test_seed_invariant_and_sibling_completeness\|test_every_edge_meets_the_contract\|_declare\|sibling_eligibility\|SIBLING_SUFFIX' tests/test_model_supersession.py .aitask-scripts/lib/model_supersession.py`
  confirms every identifier the section cites.
- No em dash used as a connector, and no bold emphasis, in the new text:
  `git diff -U0 -- aidocs/framework/adding_a_new_codeagent.md | grep '^+' | grep -n '—\|\*\*'`.
- Commit only this path, after confirming `git diff HEAD` on it contains only my hunks:
  `git commit -m "documentation: Document the model supersession registry in the add-a-code-agent guide (t2505)" -- aidocs/framework/adding_a_new_codeagent.md`.

Step 9 (Post-Implementation): archive t2505 and its plan via the standard workflow.

## Risk

### Code-health risk: low
- The guide has uncommitted hunks from the live t2503 session. An edit made before its commit lands would either be swept into t2503's whole-file commit or clobber its prose pass · severity: low (residual: addressed by inline pre-phase t2503_handover_gate) · → mitigation: inline pre-phase t2503_handover_gate

### Goal-achievement risk: low
- A claim in the new section (a test name, a `BLOCKED:` reason, a measured split) could be misstated or go stale against the code. A future agent author would then make the naming decision on wrong facts · severity: low (residual: addressed by inline post-phase claim_probe) · → mitigation: inline post-phase claim_probe

### Planned mitigations
- timing: pre-phase | name: t2503_handover_gate | type: chore | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health risk (shared file with live t2503) | desc: before the first write, require a t2503 handover (STATUS:Done or explicit user confirmation) plus a quiet index-vs-HEAD and worktree-vs-index diff; before later writes and the commit, require that the diff holds only t2505's intended hunks and nothing staged
- timing: post-phase | name: claim_probe | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement risk (misstated claims) | desc: grep every cited identifier and re-run the family/variant probe before committing

## Post-Review Changes

### Change Request 1 (2026-12-13 09:55)
- **Requested by user:** six review concerns on the written §3a: (1) the renamed-edge advice was wrong (re-recording a renamed successor gives `BLOCKED:conflict`; dropping an old name gives `unlisted_new`); (2) the "neither rule fits" fallback covered only a pair both rules accept; (3) the strict-split summary omitted the compact-token branch (`opencode_qwen3_5_plus`); (4) `_1m` siblings must be offerable, not merely registered; (5) `promote-config --no-supersession` skips the seed-invariant checks; (6) link the module docstring.
- **Changes made:** all six verified against the code (scratch `plan_explicit` runs for 1 and 4, probe for 2 and 3, code read for 5) and fixed in §3a: the rename subsection now separates `cli_id`-only changes from registry renames (opencode derives names via `convert_to_model_name`), gives the hand-edit route and the `old -> new` chaining route, keeps old names listed, and ends with the test run; step 4 applies whenever neither rule satisfies both lists, with the `gpt5_6_sol -> gpt6_sol` / `gpt5_5 -> gpt5_6_sol` example; the strict rule gains the compact-token sentence; the sibling bullet says offerable and names `SKIPPED:sibling_unregistered`; the seed-invariant subsection and the tier-change paragraph qualify `--no-supersession`; the docstring is a relative link.
- **Files affected:** aidocs/framework/adding_a_new_codeagent.md
- **Concern resolutions:** 1 fixed (§3a "When an existing agent changes its model-id format"); 2 fixed (§3a step 4); 3 fixed (§3a strict-rule bullet); 4 fixed (§3a sibling bullet); 5 fixed (§3a seed invariant + tier-change paragraph); 6 fixed (§3a docstring link).

### Change Request 2 (2026-12-13 10:20)
- **Requested by user:** the rename procedure's append route conflicts when the old name already has a successor, and a hand key swap passes the contract but drops the offer for projects still on the old name.
- **Changes made:** verified both with scratch `plan_explicit` / `offer_target` runs, plus a working migration: keep old keys (old names unavailable), move seed defaults first (`BLOCKED:in_seed` otherwise), record `old -> new` only for chain ends, mirror the lineage among new names; every old name then offers the renamed chain end and `edge_contract_problems` is empty. A rename across lines cannot be an edge (`BLOCKED:family` under strict; contract `family:` for all), so the guide says to open a task (extend the split or migrate defaults explicitly) before such a rename ships. Rewrote the rename steps in §3a as an 8-step procedure ending with an `offer_target` check.
- **Files affected:** aidocs/framework/adding_a_new_codeagent.md
- **Concern resolutions:** fixed (§3a "When an existing agent changes its model-id format", steps 2-8).

## Final Implementation Notes
- **Actual work done:** Added `### 3a. Model supersession registry` to `aidocs/framework/adding_a_new_codeagent.md`: purpose and semantics (linked to the `lib/model_supersession.py` docstring), the seed invariant with its enforcing test and recorder refusals (qualified for `--no-supersession`), the line/variant naming decision with a measured split table, a verbatim naming check, the decision steps and fallback, the three gates a differing pair meets (strict recorder, non-strict recorder, contract test), tier changes for a strict agent, a touchpoints table, and an 8-step rename procedure for model-id format changes. Turned the §3 bullet into a pointer; added §3a pointers in §10, §23d and the §24 table. No website edit, no code change.
- **Deviations from plan:** the plan's touchpoint and rename text grew through two review rounds (see Post-Review Changes): renamed-model handling became a tested 8-step migration, the fallback covers "neither rule satisfies both lists", plus the compact-token strict branch, offerable `_1m` siblings, the `--no-supersession` caveat and a docstring link. The written-text correction found by claim_probe: `promote-config` without the seed config records nothing (`SKIPPED:no_seed`) rather than refusing.
- **Issues encountered:** t2503 held uncommitted edits to the same guide; the pre-phase gate waited for its `STATUS:Done` and clean index/worktree before the first write. Plan review caught an extrapolated table cell (`gpt6_sol` strict split) and a gate that used `resolve`'s NOT_FOUND and a single `git diff --quiet HEAD`; all fixed before implementation.
- **Key decisions:** §3a is a `###` subsection, so the 25 `##` sections and their numbers are unchanged; the guide states no name-shape rule for strict membership and instead makes the author run the naming check on real predecessor pairs, because the strict split depends on token shape (4/14 claudecode and 7/12 codex shipped edges would break under it).
- **Documentation review:** `aidocs/framework/adding_a_new_codeagent.md` — level=findings:1 (no `depth`; left as it is: aidocs/ engineering docs carry no frontmatter, same call as t2503), prose=ok, reader=not-run(untagged), claims=ok against 11 source files.
- **Upstream defects identified:** None
