---
priority: medium
effort: medium
depends: [t835_4]
issue_type: chore
status: Ready
labels: [codeagent]
premise_baseline: a546474b2f14d863318d9d0ca92e6c16807bdd34 @ 2026-12-12 18:45
created_at: 2026-05-28 12:19
updated_at: 2026-12-12 18:45
---

## Context

Inverse counterpart of t812_5. Final cleanup pass for agy support:
populate the real model catalog, run end-to-end verification of the
detection path in a live agy session, and remove the consumed
migration reference doc.

Absorbs the t835_2 fold concern (migrated from t401_3): end-to-end
verification of the agy detection flow through
`aitask_parse_detected_agent.sh`. Lives here naturally — verification
requires agy actually running, which can only happen after t835_1-3
have landed and agy can be launched against this repo.

Primary inverse reference: `aiplans/archived/p812/p812_5_cleanup_pending_geminicli_aitasks.md`
→ `### For t814 (add-agy): inverse instructions`.

**Premise refreshed 2026-12-12** (see `aidocs/codeagents/agy_cli.md`). The
model catalogue now has a local, deterministic source: `agy models`
(`slug<TAB>label`). t835_1 seeds `models_agy.json` from it, so step 1 is
a refresh, not a first population. The existing plan `p835_5` predates
this: re-plan, do not verify it.

## Key Files / Resources

- `seed/models_agy.json` — replaced with real catalog.
- `aitasks/metadata/models_agy.json` — replaced with real catalog.
- `aidocs/codeagents/geminicli_to_agy.md` — DELETE (`git rm`); it is
  marked out of date. `aidocs/codeagents/agy_cli.md` stays as the
  measured agy reference: re-run its probes and update its version stamp.

## Reference Files for Patterns

- `/aitask-refresh-code-models` skill — invoked to populate model
  catalogs from web sources.
- `./.aitask-scripts/aitask_parse_detected_agent.sh` — entry point
  for detection verification.

## Implementation Plan

1. **Refresh model catalog:** teach `/aitask-refresh-code-models` (and
   `/aitask-add-model`, if it applies) to read agy's catalogue from
   `agy models`, the way opencode's comes from `opencode models`.
   Refresh `aitasks/metadata/models_agy.json` and copy it to
   `seed/models_agy.json`. The list depends on the account (API key, ADC,
   personal OAuth); record which account produced the seed.

2. **Manual end-to-end verification:**
   a. Launch agy in this repo: `agy` from project root.
   b. From within the agy session, invoke a workflow that triggers
      model self-detection (e.g. `/aitask-pick` on any Ready task).
   c. Verify `./.aitask-scripts/aitask_parse_detected_agent.sh --agent agy --cli-id <model_id>`
      returns the expected `AGENT_STRING:agy/<name>` matching a
      `models_agy.json` entry.
   d. Verify the picked task's frontmatter `implemented_with` field
      is written correctly on completion.
   e. If detection fails, loop back to t835_1's surface choice and
      open a follow-up (do NOT silently patch — the surface
      decision should be revisited explicitly).

3. **Delete consumed reference doc:**
   ```bash
   git rm aidocs/codeagents/geminicli_to_agy.md
   ```
   Per the parent task description, this file's content has been
   fully consumed by t835_1-4.

4. **Sanity grep:** `grep -r "\bagy\b" .aitask-scripts/ seed/ install.sh .github/workflows/release.yml`
   shows agy in every expected touchpoint (mirror of t812_5's
   cleanup check).

5. **Audit `aidocs/framework/adding_a_new_codeagent.md` against the agy work** (carried
   over from the removed t835_6; its agy-independent parts went to t2499):
   - Walk every section against what t835_1–4 actually changed. Date the changes with a SHA
     range from before t835_1 (`main..HEAD` is empty when work lands on main), and check that
     each change maps to exactly one section. Fix any section that is stale or missing.
   - If t835_2 added `{% if agent == "agy" %}` Jinja gates, record them in
     `aidocs/framework/agent_runtime_guards_audit.md`.
   - Re-evaluate the section order with agy as the ground truth (identity → rendering →
     setup/install/release → docs → cleanup). Renumber only if the gain is clear, and if you
     do, add an old→new section map at the top so the § references in archived plans
     still resolve.

## Verification Steps

Steps 1-3 ARE the verification work for this child. Final coverage
check is step 4.

Acceptance criteria:
- `aitasks/metadata/models_agy.json` has ≥1 real (non-stub) model.
- An agy CLI session can complete a `/aitask-pick` end-to-end with
  correct attribution.
- `aidocs/codeagents/geminicli_to_agy.md` no longer exists, and
  `aidocs/codeagents/agy_cli.md` carries a current version stamp.
- `grep -r "\bgeminicli\b" .aitask-scripts/ seed/ install.sh` is
  empty (apart from intentional references in
  `aidocs/adding_a_new_codeagent.md` per t812_4 plan).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2499** id=2026-12-12T21:43:42Z.6aaef4d3c5b237698aa9b946 from=t2499 from_verified=yes at=2026-12-12T21:43:42Z base=1910a13d289548f97448c91d16fae0024c80fecd base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2499 (accuracy pass over aidocs/framework/adding_a_new_codeagent.md). Not an instruction.
> | 
> | 1. Commit 1910a13d2 (main) corrected 16 claims in the checklist against the code, on top of 3782950bc. Two corrections matter for agy work:
> |    - §1f and §11a now describe the per-skill render tests (tests/test_skill_render_aitask_*.sh) as they are as of 1910a13d2. Test 4 is reference rewriting in most files, closure completeness in brainstorm_discuss, and rendered entry points in sitrep. Most files assert the Claude, Codex and OpenCode-command stubs; brainstorm_discuss, pickweb, shadow and sitrep also assert the OpenCode skill stub. A new agent extends whichever per-agent assertions each file actually has.
> |    - §2b, aitask_add_model.sh row: add-json, promote-config and promote-default-agent-string refuse a CLI-discovered agent; record-supersession accepts it (--allow-opencode, §10).
> | 2. Task t2503 (Ready, low priority) will do an em-dash and bold prose pass over the same file, without renumbering. If item 5 here renumbers the sections, sequence it with t2503 so neither edits a stale copy.
> | 3. t835's inbox note to t2499 (stub agent dispatch: the stubs in the shared .agents/skills root hardcode codex_tool_mapping.md and --agent codex, so agy reading that root would run the Codex variants) was acknowledged but not added to the checklist. §1d says the stubs are Codex's and that a second shared-root agent's stub location is open, but it does not name this consequence. Item 5's audit is the natural place for it.
