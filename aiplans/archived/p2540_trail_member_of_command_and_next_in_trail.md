---
Task: t2540_trail_member_of_command_and_next_in_trail.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2540: `ait trail member-of`, trail skill membership check, "next in trail" after archival

## Context

`aitask_trail_gather.sh membership` can already say which implementation trails a
task is in, but only sitrep knows the verb exists. Agents either grep every trail
artifact or misuse `/aitask-trail <id>`, which creates a duplicate trail. This task
gives the answer a public command, teaches the `aitask-trail` skill to use it, and
makes the task workflow print what comes next in a trail when a member is archived.

Facts established during planning:

- `critical-path --highlight <archived id>` **cannot** answer "what is next": a
  landed task has no path, so it prints no `NEXT:` (verified live on
  `art:trail-sitrep-followups`). `SUMMARY … released=` counts gate-released
  prerequisites, not tasks unblocked by the highlight, as the task text assumed.
  Task rule 1 covers this case: extend the shared verb.
- Harvest keeps a handle found **inside** the passage (closing message + banner) as
  a `trail:` source of the triage item. `>t` then proposes one watch per
  `BATCH_TRAIL_UNWATCHED:` and nothing for `TRAIL_WATCHED:`.
- An unknown line inside the Complete banner is read as a continuation of the
  previous field, so the block must stay out of the banner.
- `ait` prints update notices on stdout for commands not on its skip list, which
  would corrupt a line protocol.
- `critical_path` sorts by (wave, task id) and drops the entry `position` that the
  schema enforces and the board shows. Live wave 4 stores t2525_1…t2525_4 **before**
  t2525, so the id order is wrong for "the trail's order".
- The membership name is the artifact label. The current document title is already in
  `trail_links.build_export` (`title`), but `trail_membership` drops it.
- Archival happens in Step 9 of task-workflow but in **Step 10** of `aitask-pickrem`
  (its Step 9 is Auto-Commit). `aitask_archive.sh` exits non-zero when a gate blocks.
- t2470 and t2525_2 are both `Ready` (not in flight). t2525_2 does not change trail
  handle detection.
- The archived member itself makes the trail drift (`task_completed`), so the block
  will normally say STALE. The reason codes are printed so this is readable.

**Decided with the user:** the block goes between the work summary and the
completion banner. The banner stays the last output, and neither the rule nor the
harvest parser changes.

**Also decided by the user at approval (do not reopen):**
- The block shows the first five unfinished members in stored trail order, whatever the
  archived task's position. Earlier unfinished work is relevant, and this is simpler.
- The existing cross-repository probe behavior is accepted. Latency work waits for
  evidence of a practical problem.

## Steps

### Pre-phase (risk mitigations)

- **help_covers_sitrep_lines**: before editing the sitrep skill, list every line prefix
  and meaning its `>d` step 2 states today. Add a contract test that
  `aitask_trail.sh --help` covers each one. The sitrep text is removed (step 5) only
  once that test passes against the new help.

### 1. Extend the shared verb (`.aitask-scripts/lib/trail_gather.py`)

- `critical-path`: add `--open-members`, in a required mutually exclusive group with
  `--highlight`. In `cmd_critical_path`:
  1. Use every member from `trail_critical_path.waves_by_ref` as the highlight,
     and resolve states and remote probes once.
  2. Run `critical_path(...)`, keep the `highlighted` nodes whose state is not
     `done`, and run the pure function again over those refs.

  The `HIGHLIGHT:` lines are then the not-landed members with live status and
  readiness. The readiness rule is unchanged. If everything has landed: `TRAIL:`,
  `TITLE:`, `FRESHNESS:` and `SUMMARY:highlighted=0…`.
- **Stored order, `--open-members` only.** A pure `stored_order(doc)` in
  `trail_critical_path.py` ranks each member by (wave ordinal, entry position), a
  repeated member by its first occurrence. `critical_path_lines` takes it as an
  optional order and applies it to `HIGHLIGHT`, `NEXT`, `IN_PROGRESS`, `ON_HOLD` and
  `BLOCKER`. Without it (`--highlight`, used by sitrep and the TUI overlay) the output
  stays byte-identical.
- **Current title.** `--open-members` also prints `TITLE:<document title>` after
  `TRAIL:`. `--highlight` output gets no new line.
- `membership`: add `--format lines|human` (default `lines`, output unchanged).
  `human` is a pure `membership_table(...)` over the same `Membership.lookup`:
  columns TASK, TRAIL, WAVE, TITLE. TITLE is the **document title**: `TrailRef` gains
  a trailing `title: str = ""`, filled from the export and falling back to `name`. The
  `IN_TRAIL:` line and the sitrep TUI keep using `name`; syncing the label to the title
  stays a separate task. A task in no trail shows `(no trail)`, an unknown
  one shows `unknown: <reason>`, and a partial or failed scan adds a closing note.
- Move the docstring's CRITICAL PATH and MEMBERSHIP sections into one constant,
  `READER_PROTOCOL`, printed by a new `protocol` verb. The docstring points to it.
  Add the line meanings only sitrep states today (`PATH`, `ADVISORY`, `LANDED`,
  `SUPERSEDED`, and the up-to-10-seconds-per-cross-repo-probe note).
- Update the header of `aitask_trail_gather.sh` (new flags and verb; "reached
  through `ait trail`" replaces "deliberately NOT wired").

### 2. Public command (`.aitask-scripts/aitask_trail.sh`, new; `ait`)

A thin wrapper that execs the sibling `aitask_trail_gather.sh`:

| Command | Delegates to |
|---|---|
| `ait trail member-of <id>… [--format lines\|human]` | `membership --tasks <csv>` |
| `ait trail next <handle>` | `critical-path --trail <h> --open-members` |
| `ait trail drift <handle>` | `drift --trail <h>` |
| `ait trail --help` | usage, then `protocol` |

- Ids are passed through for the gatherer to validate (`2523`, `t2523`, `2525_1`,
  `proj#42`). `trail-x` is normalized to `art:trail-x`. No ids, an unknown verb or an
  unknown flag: usage on stderr, exit 2.
- `drift` is exposed because it is the natural next question. `next` is exposed
  because it answers the question that prompted this task.
- `ait`: add the `trail)` route, a help line under Task Management, and `trail` on
  the update-check skip list.
- Allowlists: add `aitask_trail.sh` to the 5 touchpoints
  (`aitask_audit_wrappers.sh apply-helper-whitelist`), plus `./ait trail` beside the
  existing `./ait git` entries where the file has them.

### 3. `aitask-trail` skill

- `aitask_trail_depth.sh`: a bare token that is neither a handle nor a task id
  (`N`, `tN`, `N_M`, `proj#N`) gives `ERROR:not_a_task_id:<token>`. `show` and
  `refresh` therefore stop instead of becoming create targets. Document it in the header.
- `SKILL.md.j2`:
  - New short section "Which trails is a task in / what is next": use
    `./.aitask-scripts/aitask_trail.sh member-of|next|drift`; line meanings are in
    `--help`.
  - Step 0: on `not_a_task_id:show|refresh`, ask for the handle and re-run the
    resolver with `--show` / `--refresh`. Any other token is reported and the run stops.
  - Step 2a, `<task_id>`: run `member-of` first (lines for the decision,
    `--format human` for the titles shown). Branch on the number of **distinct handles**:
    - **One:** ask Show / Refresh / Create a new trail, naming handle, wave and title in
      the question text.
    - **Two or more:** first ask **which trail**, one option per handle plus "Create a
      new trail" (paginated when they exceed 4 options). Then ask Show / Refresh for the
      chosen handle. Never pick a handle for the user, and never dispatch before one is
      selected.
    - **Show / Refresh** replaces the task id with `--show <handle>` or
      `--refresh <handle>`, keeps the original depth flags, re-runs the resolver and uses
      the second run's values (the existing ambiguous-handle rule).
    - **`UNKNOWN:`:** say membership is unknown and continue. A partial scan that did
      find trails says the list may be short.
    - **Headless:** report the memberships in the printed proposal; no question.

### 4. Workflow block (`.claude/skills/task-workflow/workflow-end.md`)

New section `## Next in trail (Complete only)`, run before the prior-session leak
check and the harvest so both see the block. `SKILL.md` Step 10 gets a one-line pointer.

- **Condition, stated without step numbers:** this run executed `aitask_archive.sh` for
  the task and it exited 0 (so no `GATE_PENDING:`). That covers task-workflow Step 9 and
  `aitask-pickrem` Step 10 alike. Never for `## Stopped`, and never for pickweb's
  alternate outcome, which runs no archive script.
- `aitask_trail.sh member-of <task_id>`, plus the parent id when `PARENT_ARCHIVED:`
  was printed. For each distinct handle, `aitask_trail.sh next <handle>`.
- Append to the end of the closing message, after the work summary:

  ```text
  Next in trail art:trail-x — <TITLE: value> (this task: wave 3)
    - t2541 · wave 4 · Ready · next
    - t2542 · wave 4 · Ready · blocked
    drift: STALE (task_completed) — refresh with /aitask-trail --refresh art:trail-x
  ```

  Members are the first 5 `HIGHLIGHT:` lines in printed order, then "+N more". With
  `highlighted=0`: "every member has landed".
- The drift line renders the three `FRESHNESS:` values, independently of the members:

  | `FRESHNESS:` | Drift line |
  |---|---|
  | `current\|-` | `drift: CURRENT` |
  | `stale\|<codes>` | `drift: STALE (<codes>) — refresh with /aitask-trail --refresh <handle>` |
  | `unknown\|<reason>` | `drift: unknown (<reason>) — could not check whether this trail is current` |

  `unknown` is a successful call whose drift check gave no verdict (`drift_unavailable`,
  `no_verdict`, `unresolved_project`, …). The title and member lines are still printed.
  It is never shown as CURRENT or STALE and gets no refresh suggestion.
- All `NO_TRAIL:` → print nothing. A membership `UNKNOWN:`, an `ERROR:` line or a
  non-zero exit (no member lines to show) → one line,
  "trail membership (or next members) unknown: <reason>". It never blocks the ending.
- Read-only: no refresh, no trail write, no sitrep write, and no ordering or drift
  computed by the agent.

`aitask-pickrem` Step 10's "Workflow end" paragraph gets the same one-line pointer as
task-workflow Step 10, so the remote path does not rely on inference. `aitask-pickweb`'s
paragraph says the section does not apply. Regenerate both skills' goldens.

### 5. One protocol owner (sitrep side, settles t2470 item 6)

- `aitask-sitrep/SKILL.md.j2`, `>d` step 2: replace the field-by-field protocol copy
  with "read `aitask_trail.sh --help` before the trail evidence, unless its text is still in
  your context (a compacted session reads it again)". Keep the two command lines and sitrep's own judgement rules:
  quote the trail's freshness with a `NEXT:` claim, an `OUTSIDE` ref is never pick
  advice, `ADVISORY` is never a blocker, and warn before slow cross-repo probes.
- `aidocs/framework/sitrep.md`: point at the owner; add `aitask_trail.sh` to Permissions.
- After landing, `./ait note 2470 --from 2540`: item 6 is done here, and which
  `aitask-trail` sections moved.

### 6. Docs and generated files

- Website: `skills/aitask-trail.md` (membership check, the `show` error), a short
  `ait trail` entry in the commands docs, and one line on the trail block in
  `workflows/implementation-trails.md`.
- Regenerate the affected goldens (`aitask-trail`, `aitask-sitrep`, task-workflow, pickrem, pickweb)
  and the tracked `remote` prerenders in `.claude`, `.agents` and `.opencode`.
- The tree holds other sessions' uncommitted edits: stage only this task's paths.

### Post-phase (risk mitigations)

- **live_closing_block_check**: follow the new `workflow-end.md` section literally for
  an already archived trail member (2523) and for a task in no trail (2540). Compare
  the first with the template and confirm the second prints nothing. Third case: a
  fixture trail whose drift check cannot run (a member of an unregistered project) must
  show its members and `drift: unknown (<reason>)`. Fix the wording
  wherever it left room for a different layout.

## Tests

| File | Adds |
|---|---|
| `tests/test_trail_command.sh` (new) | Wrapper copied beside a stub gatherer: argument forms, passthrough argv, usage exits. Through `./ait trail`: first stdout line is protocol, no update notice |
| `tests/test_trail_membership.py` | Human table: in, none, unknown, partial. With `name` ≠ `title`: the table shows the title, `IN_TRAIL:` still shows the name, and an empty title falls back to the name |
| `tests/test_trail_gather.py` | `--open-members`: a fixture whose stored order differs from id order (children before their parent, a high id first) prints in stored order, while `--highlight` on the same fixture is byte-identical to today; `TITLE:` only under `--open-members`; an undecidable drift gives `FRESHNESS:unknown\|<reason>` with `TITLE:` and every `HIGHLIGHT:` line intact; landed excluded, all landed, exclusive with `--highlight`; `protocol` names every emitted prefix |
| `tests/test_trail_depth_resolve.sh` | `show`, `refresh`, `foo` rejected; `t42`, `16_2`, `proj#42` accepted |
| `tests/test_trail_skill_contract.sh` | Membership before create; command documented; two-handle case: handle selection comes before Show / Refresh, and the original depth flags are kept |
| `tests/test_workflow_end_banner_contract.sh` | Section exists, Complete only, ordered before the harvest; condition names the archive script's success and no step number; task-workflow Step 10 and pickrem Step 10 both point to it after their archive call; pickweb excludes it; all three freshness values are rendered, and `unknown` keeps the members and carries no refresh suggestion |
| `tests/test_sitrep_harvest.py` | Closing message with the block: banner fields unchanged; the triage item carries the `trail:` source; an already watched handle adds no watch item |
| `tests/test_sitrep_skill_contract.sh` | `check_verbs` covers `aitask_trail.sh`; permission set updated |

## Verification

1. Run the files above, plus `test_touchpoint_count_contract.sh` and
   `test_headless_prerender_delivery.sh`; `shellcheck` on the changed scripts;
   `aitask_skill_verify.sh`; `python3 check_links.py --build` in `website/`.
2. Live: `ait trail member-of 2523` gives wave 3 of `art:trail-sitrep-followups` in
   both formats, `ait trail member-of 2540` gives `NO_TRAIL:`, and
   `ait trail next art:trail-sitrep-followups` lists the open members with t2525_1…_4
   before t2525 and prints the current document title. The rendered `fast` and `remote`
   skills both reach the block after archival.
3. Pipe a closing message containing the block through the harvest against a scratch
   store: once with the trail unwatched, once watched.

Then Step 9 (Post-Implementation): commit, archive, push. Suggest Codex / OpenCode
port tasks. Check whether the stale trail label should follow the title, and file it
separately if so.

## Out of scope

CLAUDE.md, AGENTS.md and seed agent instructions; Codex / OpenCode ports; the other
t2470 items.

## Risk

### Code-health risk: medium
- Replacing sitrep's inline protocol copy with a pointer to the command help may make the `>d` flow misread a line if the agent skips the help · severity: medium · → mitigation: inline pre-phase help_covers_sitrep_lines
- The change touches skills rendered for several profiles and agents, with goldens and tracked prerenders, in a tree with other sessions' edits · severity: low · → mitigation: none needed (path-only staging, verify scripts)

### Goal-achievement risk: low
- The workflow block is composed by the agent from protocol lines, so its layout may vary between runs · severity: low · → mitigation: inline post-phase live_closing_block_check

### Planned mitigations
- timing: pre-phase | name: help_covers_sitrep_lines | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: sitrep misreading protocol lines after its copy is removed | desc: Contract test that the command help covers every line meaning the sitrep skill states today
- timing: post-phase | name: live_closing_block_check | type: test | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: layout variation of the agent-composed block | desc: Follow the new closing-block section for a member and a non-member and compare with the template

## Post-Review Changes

### Change Request 1 (2026-12-15 20:10)
- **Requested by user:** six review concerns, verified and fixed: (1) the
  resolver's task-id grammar disagreed with `lib/cross_repo_notation.py` and a
  `trail-ui#42` ref was read as a handle; (2) headless Step 2a fell through to
  the attended questions; (3) the closing block attributed a parent's trail wave
  to the child; (4) the help overstated the unset-`project.name` behaviour;
  (5) the human-format membership lookup ran even with no `IN_TRAIL:` line;
  (6) `--help | head -1` in the test raised broken-pipe errors.
- **Changes made:** canonical `[a-z0-9_-]+#` grammar and task-id-before-handle
  order in `aitask_trail_depth.sh`, with a ref-by-ref parity loop against the
  gatherer; self-contained headless branch (no questions, scope fixed to task
  only, never show/refresh); the block groups by handle but lists each archived
  id with its own wave (`archived: t<id> wave N`); exit-3 rule in
  `READER_PROTOCOL` plus a test; human lookup only after an `IN_TRAIL:` line,
  titles matched by handle; help output captured whole in the test.
- **Files affected:** `.aitask-scripts/aitask_trail_depth.sh`,
  `.aitask-scripts/lib/trail_gather.py`, `.claude/skills/aitask-trail/SKILL.md.j2`,
  `.claude/skills/task-workflow/workflow-end.md` (+ remote prerenders),
  `website/content/docs/commands/trail.md`, tests and goldens.
- **Concern resolutions:** (4) fixed on `commands/trail.md` Details and in
  `READER_PROTOCOL`.

### Change Request 2 (2026-12-16 09:00)
- **Requested by user:** (1) the exit-3 wording overgeneralized to every verb:
  `next`/`drift` fetch the trail before the config check; (2) the partial-scan
  disclosure existed only in the attended branch.
- **Changes made:** help and docs now say `member-of` checks the config first
  while `next`/`drift` fetch the trail first (runtime unchanged; a test pins
  `ERROR:artifact_unresolved` exit 0 for both); the partial-scan rule moved
  before the headless/attended split, pinned for all three profiles.
- **Files affected:** `.aitask-scripts/lib/trail_gather.py`,
  `.claude/skills/aitask-trail/SKILL.md.j2`, `website/content/docs/commands/trail.md`,
  `tests/test_trail_membership.py`, `tests/test_trail_skill_contract.sh`, goldens.
- **Concern resolutions:** (1) fixed on `commands/trail.md` Details.

## Final Implementation Notes
- **Actual work done:** as planned. `critical-path --open-members` (stored
  order via the pure `trail_critical_path.stored_order`, `TITLE:` line,
  `--highlight` output byte-identical); `membership --format human` with
  `TrailRef.title`; the reader protocol moved out of the module docstring into
  `READER_PROTOCOL`, printed by the new `protocol` verb and by `ait trail --help`
  (the single owner; sitrep `>d` now points to it). New `aitask_trail.sh`
  (`member-of` / `next` / `drift` / `--help`), routed as `ait trail`, on the
  update-check skip list, allow-listed at all five touchpoints plus `./ait trail`.
  `aitask_trail_depth.sh` refuses non-id bare tokens (`ERROR:not_a_task_id`).
  The aitask-trail skill checks membership before creating. `workflow-end.md`
  gained `## Next in trail (Complete only)`, pointed to from task-workflow
  Step 10 and pickrem Step 10, excluded by pickweb. Website: new
  `commands/trail.md`, updates to the command index, the skill page and the
  implementation-trails workflow.
- **Deviations from plan:** the schema already requires entry positions to rise
  in document order, so the stored-order fixture stores 102, 101, 100 instead
  of shuffling positions. Review rounds changed the block header to
  `archived: t<id> wave N` and made headless Step 2a self-contained (above).
- **Issues encountered:** the first full Python run lost its private TMPDIR
  mid-run (every later test failed with `FileNotFoundError`); the re-run gave
  14,891 passed and 9 failed, and those 9 (monitor shared-option stream and a
  sitrep-focus timing control) pass when run alone, next to another session's
  uncommitted monitor edits. I skipped the doc-review `--mark-presented` step
  once and re-issued the approval prompt after recording it.
- **Key decisions:** the user chose the first five unfinished members in stored
  order regardless of the archived task's position; existing cross-repo probe
  timing accepted; latency work deferred; two shadow concerns declined. t2470
  item 6 is settled here: `ait trail --help` is the protocol owner.
- **Documentation review:** commands/trail.md level=ok prose=ok
  reader=not-run(not-beginner) claims=ok; commands/_index.md level=findings:1
  (no `depth`, pre-existing, left as is) prose=ok reader=not-run(untagged)
  claims=ok; skills/aitask-trail.md and workflows/implementation-trails.md
  level=ok prose=ok reader=not-run(not-beginner) claims=ok;
  aidocs/framework/sitrep.md level=findings:1 (aidocs carry no reader level,
  left as is) prose=ok reader=not-run(untagged) claims=ok.
- **Upstream defects identified:**
  - `.claude/skills/aitask-trail/SKILL.md.j2:360 — the "Bare invocation" bullet of Step 2a asks "What should this trail cover?" with AskUserQuestion under the headless (remote) profile too; only the task-id bullet was made headless-safe here`
  - `tests/run_all_python_tests.sh — a full-suite run's private TMPDIR (/tmp/ait_pyrun__*) disappeared mid-run on 2026-12-15, failing every later test with FileNotFoundError; cause not established (possibly a concurrent guarded run reclaiming it via tests/lib/tmpdir_guard.sh)`
