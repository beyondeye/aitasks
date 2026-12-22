---
Task: t2598_add_claude_opus5_6_sonnet5_6_models.md
Base branch: main
Output branch: main
---

# t2598 — Register Opus 5.6 / Sonnet 5.6 (+ `[1m]` spellings) and promote to default

## Context

Claude Opus 5.6 (`claude-opus-5-6`) and Sonnet 5.6 (`claude-sonnet-5-6`) are out.
The framework should register them, make them the default in place of
`opus5_5` / `sonnet5_5`, record the supersession so `ait upgrade` offers the
switch, and fix the leftover hardcoded references. This follows the t1865 /
t1886 pattern. Per the user's answer during planning, the settings screenshots
that show the old defaults are re-captured in this task too.

**Facts established while planning:**
- Official specs (claude-api skill, cached 2026-12-10): both models have 1M
  context and 128K output; thinking cannot be turned off (adaptive, always on);
  effort defaults to `medium`. This is the same shape as the 5.5 notes.
- The `[1m]` spellings are the same model (t1918). Register them only so a
  `[1m]` session id self-detects to a real entry.
- `aitask_model_supersession.py record` derives the `_1m` sibling edge
  (`RECORDED_SIBLING:`) whenever both `_1m` names are registered. So all four
  `add-json` calls must run **before** `promote-config`.
- Supersession chains are followed to the furthest registered node
  (`model_supersession.offer_target`). A project on `opus5` will therefore be
  offered `opus5_6`. That turns `tests/test_install_superseded_models.sh` red:
  it pins `opus5_5` / `sonnet5_5`.
- `tests/test_setup_relations.sh` R3 pins `claudecode/sonnet5_5`, the seed
  `relations` default. It turns red too.
- `lib/roadmap_run.py` hardcodes `claudecode/opus5_5` twice, and
  `aitask_backlog_roadmap.sh` never passes `--agent-string`. So the trail's
  `generator.agent_string` is always that literal.
- `lib/python_resolve.sh:69`: `$AIT_PYTHON` is the first interpreter
  candidate, used if it is executable, with no probe. A test can therefore
  observe the wrapper's real argv through a stub interpreter.
- Planning-time op lists. These are a **cross-check only**; step 3a
  re-enumerates from the live files:
  - metadata, opus5_5 (10): pick, explore, learn, brainstorm-explorer,
    brainstorm-synthesizer, brainstorm-module_decomposer,
    brainstorm-module_merger, brainstorm-module_syncer, trail, sitrep.
  - metadata, sonnet5_5 (9): explain, batch-review, qa, raw,
    brainstorm-comparator, brainstorm-initializer, work-report, relations,
    obsolescence.
  - seed, opus5_5 (5): pick, explore, learn, trail, sitrep.
  - seed, sonnet5_5 (7): explain, work-report, batch-review, qa, raw,
    relations, obsolescence.
  - `shadow` / `discuss` stay on `codex/gpt6_2_sol`.
  - No op is on an `_1m` predecessor.
- None of the target paths is in the current dirty set from concurrent
  sessions. Re-check right before writing.

## Implementation

### 1. Barrier
`git status --porcelain -- <main paths below>` and
`./ait git status --porcelain -- aitasks/metadata/models_claudecode.json aitasks/metadata/codeagent_config.json`
must both be empty. Stop if either is not. The barrier only sees uncommitted
edits; committed config changes since planning are caught by 3a.

### 2. Register four entries (dry-run each, then apply)
`A=./.aitask-scripts/aitask_add_model.sh`. Each call writes both the metadata
and the seed registry.
```bash
$A add-json --agent claudecode --name opus5_6 --cli-id claude-opus-5-6 \
  --notes "Most capable Opus model for long-running agentic coding, 1M context, 128K output, adaptive thinking always on"
$A add-json --agent claudecode --name opus5_6_1m --cli-id 'claude-opus-5-6[1m]' \
  --notes "Opus 5.6 — same model, explicit [1m] spelling, 1M context, 128K output, adaptive thinking always on"
$A add-json --agent claudecode --name sonnet5_6 --cli-id claude-sonnet-5-6 \
  --notes "Best speed/intelligence balance, 1M context, 128K output, adaptive thinking always on"
$A add-json --agent claudecode --name sonnet5_6_1m --cli-id 'claude-sonnet-5-6[1m]' \
  --notes "Sonnet 5.6 — same model, explicit [1m] spelling, 1M context, 128K output, adaptive thinking always on"
```
Each dry-run must show exactly one appended entry per file. The predecessors
stay registered.

### 3. Promote (after step 2, so no `--assume-registered`)

**3a. Re-enumerate the ops from the live files immediately before
promoting.** Each op list is the union over both files:
```bash
ops_for() {  # ops on claudecode/<model> in the metadata OR the seed config
  { jq -r --arg v "claudecode/$1" '.defaults|to_entries[]|select(.value==$v)|.key' aitasks/metadata/codeagent_config.json
    jq -r --arg v "claudecode/$1" '.defaults|to_entries[]|select(.value==$v)|.key' seed/codeagent_config.json
  } | sort -u | paste -sd, -
}
OPUS_OPS=$(ops_for opus5_5); SONNET_OPS=$(ops_for sonnet5_5)
ops_for opus5_5_1m; ops_for sonnet5_5_1m      # expected: empty
```
- Report any difference from the planning-time lists.
- If an `_1m` predecessor is a default anywhere, stop and ask.

**3b. Dry-run, review, then apply:**
```bash
$A promote-config --agent claudecode --name opus5_6   --ops "$OPUS_OPS"
$A promote-config --agent claudecode --name sonnet5_6 --ops "$SONNET_OPS"
$A promote-default-agent-string --agent claudecode --name opus5_6
```
- The dry-runs must show one value change per enumerated op present in each
  file, every one from a 5.5 model.
- They must print `RECORDED:claudecode/opus5_5->claudecode/opus5_6`,
  `RECORDED_SIBLING:…opus5_5_1m->…opus5_6_1m` and the two sonnet equivalents.
- Stop and ask on any `BLOCKED:` or `WARN:family`.
- If a sibling edge is missing (a `SKIPPED:sibling_*`), add it with
  `$A record-supersession --agent claudecode --old <x>_1m --new <y>_1m`.
- `promote-default-agent-string` patches `lib/agent_string.sh:27` and the
  `aitask_codeagent.sh` "4. Hardcoded default" note.

**3c. Post-promotion sweep (must print nothing):** no default in either file
may still point at any 5.5 predecessor.
```bash
for f in aitasks/metadata/codeagent_config.json seed/codeagent_config.json; do
  jq -r --arg f "$f" '.defaults|to_entries[]
    |select(.value|test("^claudecode/(opus|sonnet)5_5(_1m)?$"))|"\($f): \(.key)=\(.value)"' "$f"
done
```

### 4. Hand edits
- `.aitask-scripts/lib/agent_string.sh:10`: the comment
  `(claudecode/opus5_5 at time of writing)` becomes
  `(hardcoded fallback; value below)`, so the next bump cannot leave it stale.
- **Roadmap default derived from the shared default:**
  - `.aitask-scripts/aitask_backlog_roadmap.sh`: source `lib/agent_string.sh`,
    then
    `exec "$PYTHON" "$SCRIPT_DIR/lib/roadmap_run.py" --agent-string "$DEFAULT_AGENT_STRING" "$@"`.
    The injected value comes first, and argparse takes the last value, so a
    caller's own `--agent-string` still wins. This injects by composition;
    nothing parses the shell file.
  - `.aitask-scripts/lib/roadmap_run.py`: drop both literals.
    `--agent-string` becomes `required=True` (help: provenance label, the
    wrapper passes the framework default).
    `run(root, narrative_path, owner, out_path, *, agent_string, title=…, cap=…, now=None)`
    becomes a required keyword. `main` already passes everything by keyword.
- `website/content/docs/commands/codeagent.md`:
  - defaults table: every `opus5_5` row → `opus5_6`, every `sonnet5_5` row →
    `sonnet5_6` (`explore-relay` has no config key and falls back to
    `DEFAULT_AGENT_STRING`, so it becomes `opus5_6`).
  - resolve example: `opus5_6` / `claude-opus-5-6`.
  - "Hardcoded default" line and the example project JSON.
  - supersession example sentence: `… claudecode/opus5, which is superseded by claudecode/opus5_6` (chains resolve to the end, so this is what a user now sees).
- `website/content/docs/tuis/codebrowser/how-to.md:122` → `claudecode/sonnet5_6`.
- `website/content/docs/tuis/syncer/_index.md:218-220`: all three cells →
  `opus5_6`. The `(default)` row states the built-in fallback, and the other
  two stay consistent with it.
- `aidocs/codeagents/claudecode_tools.md:5` →
  `Claude Opus 5.6 (claude-opus-5-6)`.
- `aidocs/framework/task_relations.md:783` → seed default `claudecode/sonnet5_6`.
- `aidocs/framework/model_reference_locations.md:95`: update the quoted
  how-to text to `sonnet5_6`.
- **Left as examples, unchanged:** `settings/_index.md:53` (the note format),
  `skills/aitask-pickweb.md:89` (`implemented_with` sample),
  `screenshots/sample_project.py:376` (sample trail data), blog posts,
  benchmark records, and the test fixtures that pin 5.5 as data.

### 5. Tests
- `tests/test_resolve_detected_agent.sh`: after the `opus5_5[1m]` case, add
  verbatim exact-match cases. `claude-opus-5-6` → `opus5_6`,
  `claude-opus-5-6[1m]` → `opus5_6_1m`, `claude-sonnet-5-6` → `sonnet5_6`,
  `claude-sonnet-5-6[1m]` → `sonnet5_6_1m`.
- `tests/test_codeagent.sh` (coauthor block ~l.672): add
  `opus5_6_1m` → `Claude Code/Opus 5.6` and `sonnet5_6_1m` →
  `Claude Code/Sonnet 5.6`.
- `tests/test_install_superseded_models.sh:146-149` (integration,
  version-independent): replace the pinned targets with values derived from
  the delivered table.
  - A `chain_end <model>` helper follows `.agents.claudecode[$m].by` in
    `$PROJECT/.aitask-scripts/lib/model_supersessions.json` with jq to its end.
  - Assert the derived target is non-empty and differs from the start model.
  - Then `assert_contains "claudecode/opus5 (pick) — superseded by claudecode/$(chain_end opus5)"`,
    and the same for sonnet5.
  - This only proves that upgrade reports whatever the chain ends at. It
    **cannot** prove the new edges exist: drop `opus5_5→opus5_6`, and both the
    expectation and the offer fall back to 5.5. The proof is the next bullet
    plus the fixed-expectation acceptance check in Verification.
- `tests/test_model_supersession.py`: add
  `test_shipped_table_records_5_6_lineage`.
  - It loads the real `.aitask-scripts/lib/model_supersessions.json`.
  - It asserts four edges with **literal, fixed** expectations
    (`ms.successor(table, "claudecode", X) == Y`): `opus5_5→opus5_6`,
    `opus5_5_1m→opus5_6_1m`, `sonnet5_5→sonnet5_6` and
    `sonnet5_5_1m→sonnet5_6_1m`.
  - Edges are lineage history. A later bump adds `5_6→5_7` and never rewrites
    these, so the literals do not rot. That is unlike the offer target, which
    moves with each bump and is therefore only checked at acceptance time.
- `tests/test_setup_relations.sh` R3: source `tests/lib/codeagent_defaults.sh`.
  Derive `rel=$(codeagent_config_default relations "$PROJECT_DIR/seed/codeagent_config.json")`
  (`new_project` copies exactly that file), assert it is non-empty, and expect
  `RELATIONS:enabled($rel, cap 7/day)`.
- `tests/test_roadmap_run.py`:
  - the existing `rr.run(...)` call gains `agent_string="claudecode/test"`.
  - add `test_agent_string_required_and_last_wins`. `build_parser()` refuses
    argv with no `--agent-string` (`SystemExit`). With two values, the last one
    wins.
- **New `tests/test_backlog_roadmap_wrapper.sh`**, which runs the real wrapper
  `aitask_backlog_roadmap.sh`. The parser test alone cannot catch a wrapper
  that forgets the injection or puts it after the caller's override.
  - The test sets `AIT_PYTHON` to a stub written in its own `mktemp -d` dir and
    removed by a trap.
  - The stub passes any `-c …` call straight to the real interpreter.
    Otherwise it execs the real interpreter on a snippet that loads the
    `roadmap_run.py` path it received as argv[1], with its directory on
    `sys.path`. The snippet runs `build_parser().parse_args(argv[2:])` and
    prints `AGENT_STRING:<value>`.
  - So the asserted value is the provenance the wrapper's **actual argv**
    yields under the **real parser**.
  - Dummy `--narrative/--owner/--out` values are passed; `parse_args` opens
    nothing.
  - Cases:
    - (a) `DEFAULT_AGENT_STRING=claudecode/sentinel_x`, no `--agent-string` →
      `claudecode/sentinel_x`. Proves injection from the shared default.
    - (b) the same env plus `--agent-string claudecode/override_y` →
      `claudecode/override_y`. Proves the injection precedes the caller's
      override.
    - (c) `DEFAULT_AGENT_STRING` unset → equals
      `bash -c 'source .aitask-scripts/lib/agent_string.sh; printf %s "$DEFAULT_AGENT_STRING"'`.
      Derived, never pinned.
  - Pre-fix control: run it against the current wrapper, where (a) must be red
    (the old literal yields `claudecode/opus5_5`).
  - A mutant control places the injection after `"$@"`; (b) must then be red.
  - It uses `tests/lib/asserts.sh` and only `$( … )` captures, with no test
    bodies in `( … )`, so no file-backed counters are needed.

### 6. Screenshots (after steps 2–5 are applied, before Step 8)
Run the `aitask-docs-screenshots` skill on exactly
`home_settings settings_models_tab settings_select_model_step1 settings_select_model_step2`.
These are the four images that show 5.5 defaults or model lists. Its
`settings` dataset is built from `seed/` (`sample_project.py:231/636`), so the
captures pick up the new defaults.
- `home_settings` fails on its pinned `expect`. Repair it by rediscovering the
  route and running `recipe save --replace`; the recipe is never edited by
  hand.
- The other three are repair-checked: they pass, but their model lists
  changed.
- Preview the batch, look at every rendering, then the user approves `apply`.
- Stop all sessions with `session stop --all`.
- The skill's "never commit" rule holds. These files go through the Step 8
  review and are then committed with the rest.

### 7. Link check
`cd website && python3 check_links.py --build`, then
`python3 check_screenshots.py`.

## Verification
- Bash: `test_codeagent.sh`, `test_resolve_detected_agent.sh`,
  `test_install_superseded_models.sh`, `test_setup_relations.sh`,
  `test_backlog_roadmap_wrapper.sh` (with its two controls above),
  `test_add_model.sh`, `test_codeagent_work_report.sh`,
  `test_codeagent_discuss.sh`, `test_codeagent_trail.sh`,
  `test_shadow_spawn_learner.sh`, `test_codeagent_relations.sh`.
- Python: `bash tests/run_all_python_tests.sh` (last-line verdict only, with
  `pipefail`). It covers `test_model_supersession.py`,
  `test_settings_superseded_models.py` and `test_roadmap_*.py`.
- Behaviour:
  - `aitask_codeagent.sh resolve pick` gives `opus5_6` / `claude-opus-5-6`.
  - `resolve explain` gives `sonnet5_6`.
  - `resolve shadow` is still `codex/gpt6_2_sol`.
  - `jq -S .defaults` diff against HEAD (metadata via `./ait git show`, seed
    via `git show`) contains exactly the keys 3a enumerated, and the 3c sweep
    is empty.
- **Acceptance: the four new edges and their offers, against fixed
  expectations.** These literals are written here and never derived from the
  table under test.
  1. **Edges**, with jq on the live `.aitask-scripts/lib/model_supersessions.json`:
     - `.agents.claudecode.opus5_5.by == "opus5_6"`
     - `.agents.claudecode.opus5_5_1m.by == "opus5_6_1m"`
     - `.agents.claudecode.sonnet5_5.by == "sonnet5_6"`
     - `.agents.claudecode.sonnet5_5_1m.by == "sonnet5_6_1m"`
  2. **Offers.** Use a scratch git project (installed framework copy) whose
     project config sets
     `{pick: claudecode/opus5_5, explore: claudecode/opus5_5_1m, explain: claudecode/sonnet5_5, qa: claudecode/sonnet5_5_1m}`.
     Run `ait codeagent check-superseded </dev/null`, which lists offers
     without a tty and changes nothing. Equivalently, call
     `model_supersession.find_offers` directly; pick the exact entry point at
     implementation time. Expected: exactly the four offers
     - `opus5_5 → opus5_6` (pick)
     - `opus5_5_1m → opus5_6_1m` (explore)
     - `sonnet5_5 → sonnet5_6` (explain)
     - `sonnet5_5_1m → sonnet5_6_1m` (qa)

     The config is confirmed unchanged afterwards.
  3. **Negative control, with the expectation held fixed:**
     - In a scratch copy of the table, delete `opus5_5 → opus5_6` and re-run
       1 and 2 against that copy with the **same literal expectations**. The
       edge check and the pick offer must both go red: the offer becomes
       absent, since `opus5_5` then has no successor.
     - Repeat with the sibling edge `sonnet5_5_1m → sonnet5_6_1m` deleted.
     - Only scratch copies are mutated.
  4. Record the outputs of 1–3 in Final Implementation Notes as closure
     evidence.
- Other negative control: point the R3 derivation at an op with no key, and
  the R3 test goes red.

## Commit layout (path-scoped only)
1. **Data branch:**
   `./.aitask-scripts/aitask_task_commit.sh -m "ait: Register opus5_6/sonnet5_6 (+_1m) and promote to default (t2598)" aitasks/metadata/models_claudecode.json aitasks/metadata/codeagent_config.json`
2. **main:**
   `git commit -m "feature: Register Opus 5.6/Sonnet 5.6 and promote to default (t2598)" -- <explicit paths>`.
   - Paths: seed registry and config, `model_supersessions.json`,
     `agent_string.sh`, `aitask_codeagent.sh`, `roadmap_run.py`,
     `aitask_backlog_roadmap.sh`, the docs and aidocs files above, and the
     tests above, including the new wrapper test.
   - The body states the seed behaviour change: freshly seeded projects now
     default the opus ops to `opus5_6` and the sonnet ops to `sonnet5_6`, and
     `ait upgrade` offers existing 5.5 projects the switch.
3. **main:**
   `git commit -m "documentation: Refresh settings screenshots for the 5.6 defaults (t2598)" -- <the 4 SVGs + repaired recipe(s)>`.

Then Step 9 (Post-Implementation): archival via the task-workflow.

## Out of scope
- OpenCode catalogs.
- Haiku / Fable.
- "(1M)" labels (t1918).
- The stale "distinct registry entry" paragraph in
  `model_reference_locations.md` §1.

## Risk

### Code-health risk: low
None identified. Registry, config and supersession writes go through the
existing atomic helper. The hand edits are docs, two converted test assertions
(to the derive idiom), small test additions, one new wrapper test, and a
two-file roadmap change whose only callers are the wrapper and one test, both
updated.

### Goal-achievement risk: low
None identified. The CLI ids and specs come from the official model table.
The op lists are re-enumerated from the live configs at promotion time and
swept afterwards. The four new edges and their offers are checked against fixed
expectations, with a negative control that holds the expectation fixed. The
tests that pinned the old defaults are converted rather than bumped.
