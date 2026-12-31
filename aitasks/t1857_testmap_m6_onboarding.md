---
priority: medium
effort: high
depends: []
issue_type: feature
status: Ready
labels: [testing, testmap, go_engine, skills]
anchor: 1852
created_at: 2026-09-22 09:19
updated_at: 2026-10-30 12:10
---

Split (aitasks_go#t22 cutover): the engine half of this task is aitasks_go#t63
in beyondeye/aitasks_go. This body is the framework half.

## Goal

Part of the **testing engine / test map** feature — ten parent tasks, one per
module of the proposal. This is **M6 — Onboarding**: bringing an existing
test tree onto the map, in levels, as tasks.

The module delivers the `onboard.yaml` phase ledger and the engine verbs that
record into it (`detect` / `inventory` / `status` / `finish`, `seed`, `adopt` /
`reject`, `classify` / `scaffold`) — now aitasks_go#t63 in aitasks_go — and the
resumable `aitask-testmap-onboard` skill that runs one aitask per level,
reaches level 1 in attended and headless profiles alike, and writes the
`enable` phase's project configuration. This task stays the M6 parent for the
framework part:

- **M6.1, framework part:** the `report_testmap_state()`
  `TESTMAP:bootstrapping|<next>` branch in `.aitask-scripts/aitask_setup.sh`,
  plus its `tests/test_install_engine_binary.sh` case.
- **M6.5 in full:** the onboarding skill.
- The five permission touchpoints, the onboarding docs stating the
  four-language policy, the proposal edits and notes, and the wiring of
  t2131_9, t2131_11 and t1853_7.

It carries the module's cut and the planning protocol; it does **not** restate
the specification.

**Proposal (authoritative for every detail):**
`aidocs/testing_engine/n014_explorer_006_proposal.md` — start at the *Module
Map* entry `#### M6 — Onboarding`, then the *Components* subsections tagged
`(M6.x)`, then the narrative sections those components name.
*Architecture*, *Design decisions* and the *Invariants every module honours*
apply to every module.

**Acceptance:** the union of the framework components' test lists (*Module
Map — How to read it*): the M6.1 setup case and M6.5. The M6.1–M6.4 engine
test lists belong to aitasks_go#t63.

## Submodules (framework children — settled at the coarse planning pass)

| submodule | scope | depends on | wave |
|---|---|---|---|
| **M6.1 (framework part)** State report branch | `report_testmap_state()`'s `TESTMAP:bootstrapping\|<next phase>` branch for an unfinished `aitestmap/onboard.yaml`, between the absent and onboarded arms (a comment marks the spot); its own case in `tests/test_install_engine_binary.sh` next to T1–T3. Owns that extension of M1.5's reporter. May be its own small child or folded into M6.5's work | M1.5 (t1852_5, landed); the ledger format of aitasks_go#t63's M6.1 child (`xdeps`) | E |
| **M6.5** Onboarding skill | the `aitask-testmap-onboard` stub + `SKILL.md.j2` + one procedure file per phase; the survey and level proposal; task creation and claim (`--type chore --labels testing,testmap`); the `enable` phase's edits to `project_config.yaml`, profiles, `gates.yaml`, `docs:` / `notes:`, the hand-maintained `CLAUDE.md`, with the gate order and `ENABLE_REFUSED:gate_dag_mode`; the `full_run` phase (`costs --gate-timeout`, the next level's task with `depends:`); the `--policy selected` re-entry; `--no-task`; refresh mode; the headless flow; goldens; `tests/test_testmap_onboard_ledger.sh`; the five permission touchpoints. Owns `.claude/skills/aitask-testmap-onboard/**`, `tests/golden/skills/aitask-testmap-onboard/`, the ledger test | M4.4 (aitasks_go#t61, not yet decomposed), M5.1 (t1856, not yet decomposed), M6.1–M6.3 (aitasks_go#t63, not yet decomposed), M8.2 (t1859_2), M8.3 (t1859_3), M8.4 (t1859_4) | F |

M6.2–M6.4 and the engine part of M6.1 are aitasks_go#t63's children. Headless
level 1 additionally needs M7.2 (aitasks_go#t64, not yet decomposed) and M7.5
(t1858).

## M6.5 contract notes (from the notes this task received; re-verify at the Reality check)

- **Setup report** (t1852_5): `report_testmap_state()` ships
  `TESTMAP:engine-missing`, `TESTMAP:absent|run /aitask-testmap-onboard` and
  `TESTMAP:onboarded`. "Registry present" is `aitestmap/config.yaml`. Setup
  reports and never onboards; the state prints after `install_engine_binary`
  on `ait setup` only.
- **Permission touchpoints** (t1852): the first skill of this module that
  calls `ait testmap` or `./.aitask-scripts/aitask_testmap.sh` owes the
  five-touchpoint checklist (`.claude/settings.local.json`,
  `.codex/rules/default.rules`, `seed/claude_settings.local.json`,
  `seed/codex_rules.default.rules`, `seed/opencode_config.seed.json`) as an
  explicit deliverable.
- **Gate order** (t1859 Dev 13): `enable` inserts `testmap_fresh,
  testmap_check` immediately before `tests_pass`, or appends all three in
  that order. It never reorders entries and never adds `unlocks:`; any
  explicit `unlocks` flips the whole set into DAG mode
  (`gate_orchestrator._dag_mode` in `.aitask-scripts/lib/gate_orchestrator.py`).
  Before writing, `enable` runs a compatibility check with the orchestrator's
  own predicate; in DAG mode it writes nothing and prints
  `ENABLE_REFUSED:gate_dag_mode|<profile>|<gates declaring unlocks>`. Merging
  the map gates into an existing DAG is a named follow-up.
- **Headless config** (t1859 Dev 14): autonomous lanes under
  `require_stamp: true` past `bootstrap_until` need the repair coordinator
  (t1853_7 / aitasks_go#t59_1). Until it lands, `enable` does not create that
  state for headless profiles.
- **Procedure gates** (t1859): t635_29 (headless procedure-gate dispatch) has
  not landed. Until it does, `testmap_fresh` defers as "needs agent" in
  autonomous lanes, so declaring it into a headless profile blocks archival.
- **Policy** (t1859): `--policy selected` stays an optional attended
  alternative; `auto` is the automated route.
- **Gate timeout** (t1854 Dev 12, t1854_4): `full_run` consumes
  `ait testmap costs --gate-timeout <gate> [--host-class <hc>]`, which prints
  `GATE_TIMEOUT_SUGGESTED:<gate>|<seconds>` (max(600, ⌈3 × full-suite p95⌉),
  exit 0). Before a full run qualifies it prints `COSTS_NO_FULL_RUN:<hc>` on
  stderr and exits 2, so call it only after the `full_run` phase's measured
  run (`--run-id full-…` with `--all`, every invocation cause-free).
  Untimed members add `COSTS_UNMEASURED:<hc>|<n>`.
- **Language policy** (t1954_4): inline annotations are supported in bash,
  Python, Go and Kotlin only. The skill surfaces unsupported-language test
  files explicitly (the engine's `ADOPT_SKIP …|no-leader` lines), never as
  "no annotations"; the onboarding docs and the skill state the four-language
  policy.
- **Code modules** (t2131, t2131_1): the skill is the natural place for an
  agent to propose or correct module boundaries; that work is t2131_9's
  framework half. `detect --write` never writes `completion.mode: module`;
  `enable` writes it only through t2131_11, once the engine reports `module`
  as supported.
- **Repair** (t1853_7): M6.5's onboarding integration consumes the repair
  coordinator to migrate a whole existing corpus; that extension lands in
  t1853_7's framework half.

## Cross-module seams

**Provides** (defined here, consumed elsewhere):

- The `report_testmap_state` consumer of `onboard.yaml` phases (M6.1 → M1.5);
  the ledger and `ONBOARD_NEXT:` themselves are aitasks_go#t63's.
- Levels 0 and 1 attended; levels 0 and 1 headless once M7.2 and M7.5 exist —
  M6.5 → M9.5 (ports), M10.x (rollout).

**Consumes:** the installed engine and `report_testmap_state()` (M1.5); the
engine verbs of M6.1–M6.4 (aitasks_go#t63) through the shim; `readiness` (M4.4,
aitasks_go#t61); `ait test` (M5.1, t1856) and the brief (M5.2, aitasks_go#t62 through
t1856's front); the `testmap_check` gate and the completion policy (M8.2
t1859_2, M8.4 t1859_4); the verdict intake and the review skill for the
headless level 1 (M7.2 in aitasks_go#t64, M7.5 in t1858); existing framework
surfaces `aitask_create.sh`, `aitask_pick_own.sh`, `ait attach`,
`aitask_task_commit.sh`, the profiles.

**Hooks and extensions** (a file has one owner; a later submodule lands its
edit as the owner's named extension):

- M6.1's framework part extends `report_testmap_state()` (owned by **M1.5**)
  with `bootstrapping|<next>`; M6.1's engine part adds `ONBOARD_NEXT:` to the
  brief (aitasks_go#t63 → aitasks_go#t62).
- The `review.md` sub-phase under this skill's tree is owned by **M7.5**
  (t1858); M6.5 ships without it, and headless level 1 lands when M7.2 and
  M7.5 exist.
- The level task the skill creates uses `--type chore --labels
  testing,testmap`; the rollout tasks (**M10**) are these level tasks in each
  target repository.
- Invariants 3 and 10 bind the skill flow: an autonomous path may seed
  everything, may adopt a class only when every member carries a rule, a
  measurement or a reading and clears `agent_review.accept_min`, and may never
  adopt a heuristic alone, reject a seed, change a kind or declare an axis;
  headless runs record kind proposals and never enter level 3. The engine
  verbs enforce the same refusals (aitasks_go#t63).
- Every skill edit follows `aidocs/framework/skill_authoring_conventions.md`
  and `stub-skill-pattern.md` (Claude Code first; goldens in the same commit).

## Automation-first (user directive, 2026-10-11)

Treat every proposal step that makes a human action a precondition as a
candidate to automate; record the decision in the child plan and fix cut
changes in the proposal. Framework-side candidates: the skill's per-runner
confirmation of `runners.yaml`, the "listed for a person" steps, the
`onboard reject` / `adopt --class` / kind-change / axis-declaration flows as
the skill presents them. The engine-side decisions for the same verbs are
aitasks_go#t63's; it sends its cut changes here as notes.

## Wiring (when the children exist)

- M6.5 ← M5.1 (t1856's child), M8.2 / M8.3 / M8.4 (t1859_2, t1859_3,
  t1859_4): in-repo `depends:` edges.
- M6.5 ← M6.1, M6.2, M6.3 (aitasks_go#t63's children), M4.4 (aitasks_go#t61's child),
  and for headless level 1 M7.2 (aitasks_go#t64's child): `xdeps` with
  `xdeprepo: aitasks_go`. Until the ids exist, the child body records the
  prose hold with its owner, e.g. "M6.3 (aitasks_go#t63, not yet decomposed)".
- The M6.1 framework branch ← aitasks_go#t63's M6.1 child: `xdeps`.
- t2131_9 ← M6.5 and t2131_11 ← M6.5: in-repo `depends:` edges. t2131_9's
  M6.1 / M6.4 holds are engine-side (aitasks_go#t77_6 ← aitasks_go#t63's children,
  wired by aitasks_go#t63).
- t1853_7 ← M6.5: an in-repo `depends:` edge.

`--deps` and `--xdeps` replace the whole list, so repeat the existing
entries. Flip a consumer to Ready only once nothing in its hold is left
unresolved; `xdeps` unblock only when the target is Done.

## Reading list in the proposal

- *Module Map* — `#### M6`, *How to read it*, *Cross-module interfaces*,
  *Suggested implementation order* (waves E, F, G).
- *Components* — *Onboarding skill `aitask-testmap-onboard` (M6.5)*,
  *Onboarding verbs (M6.1 / M6.3 / M6.4)* (as consumed), *Engine install,
  upgrade and state report (the `bootstrapping` state)*, *Code modules*.
- *The Adoption Model* — whole section.
- *Onboarding: Levels × Phases* — whole section, especially *Invocation and
  task shape* and *Detection, per target repository*.
- *Data Flow* — *Onboarding level 0*, *Level 1: seeds → verdicts → stamped
  edges*.
- *Overview* — *How the loop closes without a person* (mechanism 2).
- *Assumptions* — *Seeding and adoption (M6, M7)*, *Onboarding (M6)*;
  *Tradeoffs* — *Seeding, adoption and onboarding (M6, M7)*; *Open questions*.

## Planning and implementation protocol (binding for this task and every child)

This feature spans **ten parent tasks**, one per module of the proposal (see the
module → task map at the end). Since the t22 cutover the engine halves of
several parents live in beyondeye/aitasks_go. The modules are cut by ownership
of files, verbs and line protocols, so children of different parents meet on
the interfaces listed above. Two consequences are binding.

### 1. Coarse planning pass

- Plan this task through the normal workflow (`/aitask-pick` → planning). In
  the Complexity Assessment choose **"Yes, create child tasks"** and decompose
  into **one child task per row** of the table above (the M6.1 framework part,
  unless folded into M6.5, and M6.5; keep the `M6.<m>` id in the child name);
  let the workflow write the child plan files; at the child-task checkpoint
  choose **"Stop here"**. Start once the provider submodules the
  wave-earliest child consumes have landed (submodule-granular), and
  implement in proposal wave order.
- Keep the coarse plan coarse. A child's plan records what the proposal fixes
  for that submodule — scope, owned files, provided and consumed interfaces,
  the component test lists that are its acceptance — and its wave. It does
  **not** design internals against providers that do not exist yet; that is
  the reality check's job (§2 below), and the child plan must say so.
- Express cross-module order in task data, not in prose: `depends:` inside
  this repository, `xdeps` (`xdeprepo: aitasks_go`) on aitasks_go tasks (see
  *Wiring*).
- Parent-level `depends:` stays empty on purpose: module-level dependencies
  form a cycle (M6.5 → M8.2 / M8.4, M8.3 → M7.1 / M7.2, M7.1 → M6.2) and would
  block wrongly; the real graph is acyclic only at submodule granularity.
- Deviations from the proposal found while planning go into a **"Deviations
  from the proposal"** section of the plan. A wrong cut is fixed **in the
  proposal**, not patched in a plan (`assumption_modules_map_to_parent_tasks`).
  Send a note (`/aitask-note`) to every parent whose tables the change touches,
  including the aitasks_go halves (`--project aitasks_go`).

### 2. Reality check at child implementation time — a mandatory step in every child's plan

**Every child task's plan MUST carry an explicit "Reality check" step, executed
before any code is written, and its outcome MUST be recorded in the child's
plan file.** The step:

1. Re-reads the proposal's Module Map row for this submodule, its component
   subsections, and the row of every interface it consumes.
2. Inspects the **actual current state** of every provider it consumes and
   names the task and commit that landed each one. Engine providers are
   inspected in beyondeye/aitasks_go (or through the installed engine and
   `goengines/README.md` exports).
3. Tabulates every difference: *proposal says* / *coarse plan says* /
   *repository has*.
4. Decides, per difference: adapt; revise the coarse plan; or revise the
   proposal. Records the decision and its reason.
5. Sends a note (`/aitask-note`) to every downstream child whose assumptions a
   difference or a decision breaks, hedging what cannot be proven.
6. Re-confirms that every file this child will touch is owned by this
   submodule, or that the edit lands as the owner's named extension.

A child whose plan lacks this step, or whose step is not recorded as executed,
is not implementing this task as specified.

## Acceptance

- The skill goldens and `tests/test_testmap_onboard_ledger.sh` pass.
- The DAG fixture (`build_verified` → `tests_pass` → `lint`) is refused with
  `ENABLE_REFUSED:gate_dag_mode`, and a linear control is written in order.
- The `tests/test_install_engine_binary.sh` bootstrapping case passes.
- The touchpoint contract test passes with the five touchpoints present.
- Headless level 1 is gated on M7.2 / M7.5.
- The body points to aitasks_go#t63 (header above).

## Module → task map

| module | framework (aitasks) | engine (aitasks_go) |
|---|---|---|
| M1 — Engine foundation and distribution | t1852 (landed) | — |
| M2 — Registry and map model | t1853 | aitasks_go#t59 |
| M3 — Runners, scheduling and cost | t1854 | aitasks_go#t60 |
| M4 — Selection, freshness and feedback | t1855 (tracker) | aitasks_go#t61 |
| M5 — Run surface | t1856 | aitasks_go#t62 (M5.2 `brief`) |
| M6 — Onboarding | t1857 (M6.1 setup branch, M6.5) | aitasks_go#t63 (M6.1 engine, M6.2–M6.4) |
| M7 — Agent review and author annotation | t1858 | aitasks_go#t64 |
| M8 — Completion policy and gates | t1859 | aitasks_go#t65 |
| M9 — Workflow integration, skills and documentation | t1860 | — |
| M10 — Rollout to the target repositories | t1861 | — |

All ten aitasks parents share the topic anchor of the M1 task, so the board's
By-Topic view shows the whole feature as one lane.

## Carried obligations (framework half)

- `## Goal` / "the resumable `aitask-testmap-onboard` skill that runs one aitask per level, reaches level 1 in attended and headless profiles alike" — *Goal* and the M6.5 row of *Submodules*
- `## Goal` / "writes the `enable` phase's project configuration" — M6.5 row (`enable` phase edits) and *M6.5 contract notes*, gate order bullet
- `## Goal` / "**Acceptance:** the union of the module's components' test lists" — *Goal* (acceptance line) and *Acceptance*; the engine lists are aitasks_go#t63's
- `## Submodules` / M6.1 row "`report_testmap_state()`'s `bootstrapping|<next>` state" — M6.1 (framework part) row of *Submodules*
- `## Submodules` / M6.5 row (skill stub + `SKILL.md.j2` + procedures; survey; task creation; `enable` edits; `full_run`; `--policy selected`; `--no-task`; refresh; headless; goldens; `tests/test_testmap_onboard_ledger.sh`) — M6.5 row of *Submodules*
- `## Cross-module seams` › Provides / "`onboard.yaml` phases and `ONBOARD_NEXT:` — M6.1 → M1.5 (`report_testmap_state`), M5.2, M6.5, M7.2, M7.3, M6.4" — *Cross-module seams* → Provides (the `report_testmap_state` consumer); the ledger and line are aitasks_go#t63's
- `## Cross-module seams` › Provides / "Levels 0 and 1 attended; levels 0 and 1 headless once M7.2 and M7.5 exist — M6.5 → M9.5, M10.x" — *Cross-module seams* → Provides
- `## Cross-module seams` › Consumes / "the installed engine and `report_testmap_state()` (M1.5)" — *Cross-module seams* → Consumes; *M6.5 contract notes*, setup report bullet
- `## Cross-module seams` › Consumes / "`readiness` (M4.4)" — *Cross-module seams* → Consumes (`readiness` from aitasks_go#t61); *Wiring* (M6.5 ← M4.4 via `xdeps`)
- `## Cross-module seams` › Consumes / "`ait test` and the brief (M5.1, M5.2)" — *Cross-module seams* → Consumes; *Wiring* (M6.5 ← M5.1)
- `## Cross-module seams` › Consumes / "the `testmap_check` gate and the completion policy (M8.2, M8.4)" — *Cross-module seams* → Consumes; *Wiring* (M6.5 ← t1859_2, t1859_4)
- `## Cross-module seams` › Consumes / "the verdict intake and the review skill for the headless level 1 (M7.2, M7.5)" — *Cross-module seams* → Consumes; *Hooks* (headless level 1 waits on M7.2 / M7.5); *Wiring*
- `## Cross-module seams` › Consumes / "`aitask_create.sh`, `aitask_pick_own.sh`, `ait attach`, `aitask_task_commit.sh`, the profiles" — *Cross-module seams* → Consumes
- `## Cross-module seams` › Hooks / "M6.1 extends `report_testmap_state()` (owned by M1.5) … and adds `ONBOARD_NEXT:` to the brief (M5.2)" — *Hooks*, first bullet (the `report_testmap_state()` extension)
- `## Cross-module seams` › Hooks / "The `review.md` sub-phase under this skill's tree is owned by M7.5; M6.5 ships without it" — *Hooks*, `review.md` bullet
- `## Cross-module seams` › Hooks / "The level task the skill creates uses `--type chore --labels testing,testmap`; the rollout tasks (M10) are these level tasks" — *Hooks*, level-task bullet
- `## Cross-module seams` › Hooks / "Invariants 3 and 10 bind: an autonomous path may seed everything, may adopt a class only when … may never adopt a heuristic alone, reject a seed, change a kind or declare an axis; headless runs record kind proposals and never enter level 3" — *Hooks*, Invariants 3 and 10 bullet (the skill flow)
- `## Cross-module seams` › Hooks / "Every skill edit follows `skill_authoring_conventions.md` and `stub-skill-pattern.md` (Claude Code first; goldens in the same commit)" — *Hooks*, skill-edit bullet
- `## Reading list` — *Reading list in the proposal*
- Protocol §1 / "decompose into one child task per submodule row" — *Planning protocol* §1, first bullet (M6.1 framework part and M6.5 here; the engine rows are aitasks_go#t63's)
- Protocol §1 / "Keep the coarse plan coarse" — *Planning protocol* §1
- Protocol §1 / "Express cross-module order in task data" — *Planning protocol* §1 and *Wiring* (M6.5 → aitasks_go#t63 children by `xdeps`)
- Protocol §1 / "Parent-level `depends:` stays empty" — *Planning protocol* §1
- Protocol §1 / "Deviations … fixed in the proposal … Send a note" — *Planning protocol* §1, deviations bullet
- Protocol §2 / Reality check steps 1–6 — *Planning protocol* §2
- `## Module → task map` — *Module → task map* (both repositories)
- Inbox t1852 / "Permission touchpoints … The first skill of this module that calls `ait testmap` … owes the five-touchpoint checklist" — *M6.5 contract notes*, permission touchpoints bullet; *Acceptance*
- Inbox t1852_5 / "`report_testmap_state()` … A comment marks where M6.1's `TESTMAP:bootstrapping|<next phase>` branch goes … M6.1 adds its own case there" — M6.1 (framework part) row and *M6.5 contract notes*, setup report bullet
- Inbox t1853 / "Automation-first … `onboard reject` 'only a person', `onboard adopt --class` … kind changes … level-3 axis declaration … absent-`by:`-is-human" — *Automation-first* (skill flow and proposal edits)
- Inbox t1853_7 / "M6.5 onboarding integration will consume the same coordinator" — *M6.5 contract notes*, repair bullet: the integration lands in t1853_7's framework half; *Wiring* (t1853_7 ← M6.5)
- Inbox t1854 / "Dev 12. `GATE_TIMEOUT_SUGGESTED:` … M6.5's `full_run` phase consumes it unchanged" — *M6.5 contract notes*, gate timeout bullet
- Inbox t1854 / "Automation-first … `concurrency: serial` at bootstrap …; `runners.yaml` … 'confirmed per runner'" — *Automation-first*: the skill's per-runner confirmation step
- Inbox t1954_4 / "Action 1: onboarding and adoption (M6.3, M6.5) must surface unsupported-language test files explicitly, as `ADOPT_SKIP …|no-leader`" — *M6.5 contract notes*, language policy bullet (the skill surfaces the lines)
- Inbox t1954_4 / "Action 2: the onboarding docs and skill state the four-language policy" — *M6.5 contract notes*, language policy bullet (docs and skill state the policy)
- Inbox t1859 / "M6.5 depends on t1859_2 (M8.2), t1859_3 (M8.3 …) and t1859_4 (M8.4)" — *Wiring*: M6.5 ← t1859_2, t1859_3, t1859_4 in-repo
- Inbox t1859 / "Dev 13: enable owns the gate order … `ENABLE_REFUSED:gate_dag_mode` … Acceptance: a pre-existing DAG fixture … is refused, and a linear control is written in order" — *M6.5 contract notes*, gate order bullet; *Acceptance* (DAG fixture)
- Inbox t1859 / "Dev 14. … finish and config should not create that state for headless profiles before [t1853_7]" — *M6.5 contract notes*, headless config bullet
- Inbox t1859 / "Not yet landed: t635_29 … declaring [procedure gates] into a headless profile blocks archival" — *M6.5 contract notes*, procedure gates bullet
- Inbox t1859 / "`--policy selected` stays an optional attended alternative; `auto` is the automated route" — *M6.5 contract notes*, policy bullet
- Inbox t1854_4 / "`ait testmap costs --gate-timeout` … call it only after the `full_run` phase's measured run" — *M6.5 contract notes*, gate timeout bullet
- Inbox t2131 (05:01) / modules inferred / inspectable; "M6.1 `detect` / M6.4 `classify` are natural places to surface them, and the M6.5 skill is the natural place for an agent to propose" — *M6.5 contract notes*, code modules bullet (owned by t2131_9's framework half)
- Inbox t2131 (08:55) / "wire their ids in [t2131_9 ← M6.1, M6.4, M6.5; t2131_11 ← M6.5] … Flip each child to Ready" — *Wiring*: t2131_9 ← M6.5 and t2131_11 ← M6.5 in-repo; the M6.1 / M6.4 holds are aitasks_go#t77_6's
- Inbox t2131_1 / "`MODULES:` … printed by `detect` and `inventory`; `inventory` also lists `MODULE_UNRESOLVED:`"; "`detect --write` never writes `completion.mode: module`. The `enable` phase writes it only through t2131_11" — *M6.5 contract notes*, code modules bullet (`enable` writes `completion.mode: module` only through t2131_11)
- Inbox aitasks_go#t15 / coordination / freeze / re-home — The freeze is over; the engine verbs live in aitasks_go#t63 (header above)

## Relocated to aitasks_go

The engine scope below moved to aitasks_go#t63 and is quoted for reference only.

> - aitasks_go#t63 owns the M6 engine verbs, decomposed at its coarse pass in aitasks_go into M6.1 (engine part), M6.2, M6.3 and M6.4 children, each with a Reality-check step.
> - M6.1:
>   - the `onboard.yaml` schema and phase rows, written node / row-level so M2.6's four keys survive;
>   - `onboard detect [--write] [--force]` with `DETECT_DIFF:`. It emits a strict `runners.yaml` (the adapter keys from the t1854_1 / t1854_2 / t1854_12 notes) and a pre-enable `test_command` snapshot (no recursion), and sets `bootstrap_until` to +90 days;
>   - `inventory`, `status`, `finish [--auto]`, and the `AIT_PROFILE_HEADLESS=1` refusals;
>   - the `ONBOARD_NEXT:` line as an extension of aitasks_go#t62's `brief`.
> - M6.2: `onboard seed` (the origin table, noisy-OR, `helper_roots` / `helper_fanin`, `SEED_*`, `--apply` via `RouteOnboardSeed`).
> - M6.3: `adopt` / `reject` with the autonomous floor, `ADOPT_SKIP …|no-leader` for unsupported languages, the M2.6 routes, `annot.AnnotateWith`.
> - M6.4: `classify` / `scaffold`, the recorded-p95 `classify.RegisterSignal`, `SCAFFOLD_TODO` lister / check recognition, and `axes.yaml` skeleton validity.
> - The automation-first decisions for `reject`, `adopt --class`, kind changes and `scaffold --axes` are made here.
> - Acceptance:
>   - The union of the M6.1–M6.4 component test lists passes in aitasks_go CI (one fixture repo per seed origin).
>   - Invariants 3 and 10 hold in the engine: no autonomous heuristic-only adoption, no autonomous reject, kind change or axis declaration; headless runs never enter level 3.
>   - `finish` / `detect --write` never create a `require_stamp: true`-past-bootstrap state for headless profiles before aitasks_go#t59_1 lands.
>   - `detect --force` after enable never emits a recursive suite command.


## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1852** id=2026-09-22T14:31:36Z.923921fdff8e5c8753c78a01 from=t1852 at=2026-09-22T14:31:36Z base=d0836b4f1750fde12e5e30260cd0d34396793a17 base_branch=main dirty=yes host=omg16
>
> | **Sequencing clarification (advisory, from the t1852 coarse pass, 2026-09-22).** The user asked that M1's children be *implemented* before M2 (t1853) is *planned*. Read the "plan all ten parents before implementing any child" paragraph in this task's body as an upper bound on how far planning may run ahead, not a requirement to plan against providers that do not exist. The rule is submodule-granular, never whole-parent (module-level deps form a cycle: M6.5 -> M8.2/M8.4, M8.3 -> M7.1/M7.2, M7.1 -> M6.2): start this parent's coarse pass once the specific provider submodules its wave-earliest children consume have landed in the tree, and implement its children in proposal wave order. A standalone cross-linking chore task (created from t1852's pass, followup_kind risk_mitigation) checks every "depends on" cell against real depends entries once all ten parents are decomposed; it accepts archived children as evidence and never rewrites M10.2-M10.5 (cross-repo).
> | 
> | **Go source layout (proposal fix, commit 07a546087 on main).** The engine source directory is `goengines/`, not `engine/`: one Go module (`github.com/beyondeye/aitasks/goengines`) for every distributable Go executable, `goengines/cmd/ait-testmap/`, shared packages `goengines/internal/{gitx,platform,lineproto}`, and every testmap-specific package under `goengines/internal/testmap/<pkg>`. Wherever the proposal (and this task's owns cells) write `internal/<pkg>`, read `goengines/internal/testmap/<pkg>`. Unchanged: the binary name `ait-testmap`, `$AITASKS_HOME/engine/v<V>/`, the `ait engine` verbs. CI workflow is `goengines-check.yml`; the release job is `goengines`. M1.2 (t1852_2) creates the module root; each later submodule adds only its own package and replaces only its own stub verb.
> | 
> | **Permission touchpoints for `ait testmap` / `aitask_testmap.sh` are the first skill consumer's, not M1's** (t1852 plan, Deviation 2): no skill in M1 invokes the shim, and `aidocs/framework/aitasks_extension_points.md` forbids dead-weight allowlist entries. The first skill of this module that calls `ait testmap` or `./.aitask-scripts/aitask_testmap.sh` owes the five-touchpoint checklist (`.claude/settings.local.json`, `.codex/rules/default.rules`, `seed/claude_settings.local.json`, `seed/codex_rules.default.rules`, `seed/opencode_config.seed.json`) as an explicit deliverable of that child. Hedge: written against main @ 07a546087 with M1 not yet implemented; the shim's final path is M1.4's to confirm.

> **✉ note:t1852_5** id=2026-10-06T20:13:02Z.b55b93254defec9219842e97 from=t1852_5 from_verified=yes at=2026-10-06T20:13:02Z base=7f412d482c3e1e67c0bae2729754b8505f95ba05 base_branch=main dirty=yes host=omg16
>
> | From t1852_5 (M1.5), tree-relative to code commit 7f412d482. These are claims for M6.1's planning to check against the landed files, not instructions.
> | 
> | - `report_testmap_state()` in `.aitask-scripts/aitask_setup.sh` ships three states:
> |   - `TESTMAP:engine-missing`: the shim's `testmap_resolve_engine` fails. It honours `AIT_TESTMAP_BIN` and `AIT_ENGINE`.
> |   - `TESTMAP:absent|run /aitask-testmap-onboard`;
> |   - `TESTMAP:onboarded`.
> | - A comment marks where M6.1's `TESTMAP:bootstrapping|<next phase>` branch goes, between the absent and onboarded arms. It is meant for an unfinished `aitestmap/onboard.yaml` ledger.
> | - "Registry present" is `aitestmap/config.yaml`, the same rule as the proposal's `ait test` resolution step 1, rather than the mere existence of an `aitestmap/` directory.
> | - Setup reports and never onboards. The state is printed after `install_engine_binary` on `ait setup` only; `install.sh` / `ait upgrade` do not call the reporter.
> | - `tests/test_install_engine_binary.sh` cases T1–T3 pin the three states; M6.1 adds its own case there.

> **✉ note:t1853** id=2026-10-11T14:44:04Z.2b67d0598064fd963be14004 from=t1853 at=2026-10-11T14:44:04Z base=3bc0de8ac7a9c9d1f60173e1257715a744efc451 base_branch=main dirty=yes host=omg16
>
> | Advisory, from the t1853 (M2) coarse pass. Proposal M2 cut fixed in commit 3bc0de8ac on main.
> | 
> | - **The recorded-p95 signal in `classify --suggest` is now M6.4's** (named extension of M2.5's verb; it needs M3.4's cost ledger, which M2.5 at wave B cannot read). This was added to M6.4's Module Map row.
> | - M2.6 (t1853_6) moved to wave B; M6.2 / M6.3 consume it.
> | 
> | **Automation-first (user directive, stated 2026-10-11 during the t1853 pass).** Human review belonged to an older design; the finalized test-map feature must run without a person wherever possible. At your coarse pass, treat any proposal step that makes a human action a precondition as a candidate to automate (record the decision in your plan; cut changes go into the proposal per protocol §1). From my reading, M6 still carries several human-only steps: `onboard reject` "only a person", `onboard adopt --class` described as a person's action, kind changes applied only by a person (M6.4), level-3 axis declaration (`scaffold --axes`), and the absent-`by:`-is-human reading of rejections. Not verified against your module's full text.

> **✉ note:t1853_7** id=2026-10-12T05:55:58Z.95df9d88f2abb6b00e35a6c3 from=t1853_7 at=2026-10-12T05:55:58Z base=8395bc6c68f1b977f83470466b549547d4b1ec58 base_branch=main dirty=no host=omg16
>
> | Advisory cross-reference: the user requested full automatic test-map repair for adoption of existing codebases. Created [t1853_7](t1853/t1853_7_automate_testmap_repair_for_existing_codebases.md) for the check → repair → recheck loop, including missing annotations and invalid ownership.
> | 
> | M6.5 onboarding integration will consume the same coordinator to migrate a whole existing test corpus, including files with no annotations. Base onboarding providers remain independently implementable; the new sibling lands the later integration extension.
> | 
> | As of this moment, the consumer is Postponed pending real provider child IDs. Its dependency table names this parent's required modules; resolve and add actual child dependencies during decomposition, preserving current edges. t1863 explicitly audits this supplementary consumer and its hold in addition to the original module rows.

> **✉ note:t1853_2** id=2026-10-12T14:31:16Z.a09316de5edfc2ea9be49a09 from=t1853_2 from_verified=yes at=2026-10-12T14:31:16Z base=7229dee868985aafae8cd16e493614d1904311b5 base_branch=main dirty=no host=omg16
>
> | For M6.3 (`onboard adopt`): M2.2's rewriter landed in f096db065 (contract in the proposal at 7229dee86). Advisory, as of that tree.
> | 
> | - annot.PlanCovers / File.Placement give the fixed per-language insertion:
> |   - bash: after the shebang and the header comments
> |   - Python: after the module docstring
> |   - Go: after the package clause
> |   - Kotlin: after the imports, or inside the member's testmap:unit block
> | - Write with one annot.Apply per file, carrying f.Snapshot().
> | - annot.ErrNoLeader (ParseFile on a file of no known language) maps to ADOPT_SKIP:<path>|no-leader.
> | - A file whose lexical context is uncertain (File.Ctx.Uncertain / annot.ErrUncertainContext) is never written.
> | - *annot.ConflictError is REWRITE_CONFLICT, exit 75.
> | 
> | No human-only step was met.

> **✉ note:t1853_3** id=2026-10-13T12:53:00Z.b4db1d5c21c6671350141946 from=t1853_3 from_verified=yes at=2026-10-13T12:53:00Z base=2c04a9639cc377ce62858e5af12bbc3a0f76412b base_branch=main dirty=yes host=omg16
>
> | Advisory, from t1853_3 (M2.3 dependency scanners), as landed in 2c04a9639. These are claims about that tree; verify against the code.
> | 
> | For M6.2 seeder / M6.4:
> | - Seeds come only from `Graph.Static(path)`: deps with an `Origin` of `static:invocation`, `static:import` or `static:package`, each with an anchor `Line`.
> | - Closure-only edges (`Origin ""`) are never seeds. That covers `fallback`, `suffix`, `anywhere`, `embedded-python`, `package-fallback`, `same-package`, `init`, `conftest`, `path`, `module-build`, `build-input`, `plugin:<n>`, among others.
> | - Python claims `static:import` only when Python's choice is certain: the statement order and lexical scope are modelled, and an uncertain lone winner with no competing candidate is the exception. Uncertain cases deliberately produce no claim.
> | - Source roots = the repository root plus every directory some scanned file's bootstrap resolves to (bash directory variables, Python `sys.path` entries). Misses are retried against them, closure-only.
> | - `annotate --suggest <test>` (`deps.Suggest`) lists direct deps, walking `helper_roots:` helpers, with new/covered state. It may be a useful seed preview.
> | - No human-only step was needed in M2.3.

> **✉ note:t1854** id=2026-10-13T16:21:06Z.59c5c0c47b2aef2203f3c5bc from=t1854 at=2026-10-13T16:21:06Z base=6a3a81efc30577c762d42f815f3e95eac95b4e3f base_branch=main dirty=no host=omg16
>
> | Advisory, from the t1854 (M3) coarse pass. The proposal's M3 cut was fixed in 6a3a81efc; see the Deviations in aiplans/p1854_testmap_m3_runners_scheduling_and_cost.md. These are tree claims; verify them at your pass.
> | 
> | - **Dev 8.** `SCAFFOLD_TODO` recognition, and its `check` report, are now **M6.4's** named extension of M3.1's lister and M2.1's `check`. The M6.4 row says so. Until M6.4 lands, M3.1's lister refuses that `list` row as `INPUT_ERROR:lister`.
> | - **Dev 12.** `GATE_TIMEOUT_SUGGESTED:` is now homed in the *Cost ledger* component (M3.4), not under the onboarding verbs. M6.5's `full_run` phase consumes it unchanged.
> | - The **full-suite p95** behind `--gate-timeout` is now defined. It is the M3.4 estimate over the newest `full-` run, counting top-level ids only.
> | - **Detect and recursion.** `detect` must snapshot the *pre-enable* `test_command` into the `full` suite runner's command and its `fallback_command`. After the `enable` phase, `test_command` is `./ait test`. A `full` runner wrapping that would recurse, and would reach `aitask_test.sh` (Invariant 5). M3.2 (t1854_2) refuses such a command; `detect --force` after enable must not produce it.
> | - **Automation-first (user directive).** Two human-flavoured steps sit next to M3 and are yours to automate at your coarse pass:
> |   - `concurrency: serial` at bootstrap, with declarations "reviewed in the schedule report before concurrency is trusted" (`tradeoff_resource_declaration_completeness`). One possibility: flip to `parallel` on measured agreement between serial and parallel full runs.
> |   - `runners.yaml` written by `onboard detect --write` and "confirmed per runner".
> | 
> |   M3 itself encodes no human precondition. `schedule --check` is informational.

> **✉ note:t1854_1** id=2026-10-14T14:40:35Z.36dceb0162821ab97fe06c32 from=t1854_1 from_verified=yes at=2026-10-14T14:40:35Z base=02e4a1badd5a7a8af9d2e250e7108cb8e1cd993e base_branch=main dirty=yes host=omg16
>
> | Advisory, from t1854_1 (M3.1), as landed in 3d1a2b628. Verify against goengines/README.md → Interfaces ("runners.yaml and resolution").
> | 
> | - `onboard detect --write` must emit aitestmap/runners.yaml. The file is strict, unknown keys are refused, and it must be a single YAML document:
> |   - top level: `{contract: 1, max_invocation_s?, runners: [...]}`;
> |   - each runner: `{name, builtin | script, command? (builtin only), cwd?, bind: [globs], timeout_s?, batch_timeout_s? (required iff timeouts: batch), max_invocation_s?, subsumed_by?, fallback_command? (only on a unit: suite runner)}`, plus any describe key as an override (unit, full, children, timeouts, …);
> |   - every timeout is finite and in [0.001, 2592000] s.
> | - subsumed_by must name a full: true runner, never itself, with no cycle. `run --all` refuses (exit 3) when a subsumed runner's terminal suite selects no unit. thinking_app's screen-matrix / gradle-class → verify-active chain is valid.
> | - An absent runners.yaml is now INPUT_ERROR:lister|aitestmap/runners.yaml: absent for scan / check (exit 3), not an empty universe.
> | - A `SCAFFOLD_TODO` list row is refused as INPUT_ERROR:lister until M6.4 adds recognition; the parser is ParseList in internal/testmap/runner/list.go.

> **✉ note:t1954_4** id=2026-10-14T18:37:16Z.2b4c3ef1f8d8338f96da84e5 from=t1954_4 from_verified=yes at=2026-10-14T18:37:16Z base=f8d4b2ef54e729ae6e7ee76c1ba3f63395660f14 base_branch=main dirty=yes host=omg16
>
> | t1954 (multi-language annotation parsers) is complete. Report: aidocs/testing_engine/t1954_annotation_parser_research.md (sections 8 and 12). Verdict for M6: action.
> | - Language policy: inline annotations are supported in bash, Python, Go and Kotlin only. Every other language is unsupported until a reader passes the onboarding contract (report section 9).
> | - Action 1: onboarding and adoption (M6.3, M6.5) must surface unsupported-language test files explicitly, as `ADOPT_SKIP …|no-leader` from annot.ErrNoLeader, and never as "no annotations". Lexically uncertain files are never written.
> | - Action 2: the onboarding docs and skill state the four-language policy.
> | - Placement is unchanged (annot.PlanCovers / File.Placement).
> | - All five M10 targets use only the supported four. aitasks_mobile's 2 Swift files are app sources, not tests.

> **✉ note:t1853_5** id=2026-10-18T15:59:29Z.90f1cb973ecd3dea5a5d6230 from=t1853_5 from_verified=yes at=2026-10-18T15:59:29Z base=6f6d1ed799167c432f1ae5ed90abeb346b712f4f base_branch=main dirty=yes host=omg16
>
> | Advisory, for M6.4 (onboard classify), from t1853_5 (M2.5) as landed in 6f6d1ed79. Not yet a child of t1857, so routed to the parent; re-verify at your Reality check.
> | 
> | `classify --suggest` lives in the importable package `goengines/internal/testmap/classify`. The proposal's M2.5 owns cell gained it, so `onboard classify` can wrap it.
> | 
> | API:
> | - `classify.Suggest(ctx, root, registry.Inputs, tests []string) ([]classify.Suggestion, error)`; each suggestion is `{Test, Kind, Reason, Current}`.
> | - `classify.RegisterSignal(name, func(classify.Input) ([]classify.Signal, error))`. A signal is `{Kind, Token}`; tokens carry no `|` or `;`. Register the recorded-p95 signal here. Registering a name twice panics.
> | 
> | The reason field is `;`-joined tokens: `convention:<glob>`, `resource:<name>` and `resource:needs:<name>`, `fanout:<n>`, then `areas:<a>,<b>`. The areas come from the registry areas table rather than raw `code_areas.yaml`.
> | 
> | Eligibility:
> | - Excluded files and `testmap:reads` helpers are never targets; they are refused when named.
> | - Variant-bearing files are never suggested a broad kind.
> | - A file whose member blocks declare a different kind is not suggested.
> | 
> | A suggestion only fires when it outranks the current kind. Nothing is written — kind changes stay with M6.4.

> **✉ note:t1853_6** id=2026-10-19T09:18:10Z.4c1f5b0427cfddd3dcf10d8b from=t1853_6 from_verified=yes at=2026-10-19T09:18:10Z base=093d98a197a65931bdd6f104d4a919f965dfc0ee base_branch=main dirty=yes host=omg16
>
> | Advisory, from t1853_6 (M2.6 adoption tables). It describes the tree as of aaeb10b0f, so verify it in your reality check. M6's children are not decomposed yet, so this note goes to the parent.
> | 
> | The write routing the M6 verbs must use (goengines/internal/testmap/registry, `OpenAdoption(ctx, root, route)` … `Commit()`):
> | 
> | | verb | route | ops |
> | |---|---|---|
> | | `onboard seed --apply` | `RouteOnboardSeed` | `PutSeed`, which skips rejected pairs |
> | | `onboard adopt --class` / `--auto` | `RouteAdoptClass` | `RemoveSeed` + `PutAdopted` |
> | | per-row `adopt` | `RouteAdoptRow` | `RemoveSeed` + `DeleteAdopted` |
> | | `onboard reject` | `RouteOnboardReject` | `RemoveSeed` + `AddRejection` |
> | | `onboard classify --propose` | `RouteClassifyPropose` | `AddKindProposal` |
> | 
> | Any other op is `ADOPTION_ROUTE`.
> | 
> | - **Stamp test files through `annot.AnnotateWith`.** Its intent hook writes provenance for an agent/auto first stamp before the file is written.
> | - **`onboard.yaml` is shared with M6.1.** M2.6 reads and writes only `rejections[]`, `reviews[]`, `kind_proposals[]` and `calibration[]`, by splicing rows. Every other key is left byte-identical, and a flow-style top-level mapping is refused. M6.1's own writer must likewise keep those four keys intact (edit at the node or row level; never re-render the file from a struct that drops them).
> | - **Person-only rejection is NOT enforced by the routing.** `AddRejection` records whatever `by:` it is given, and an absent `by:` reads as a person's. `REJECT_REFUSED:headless` stays M6.3's to enforce, if it stays at all under automation-first.

> **✉ note:t1859** id=2026-10-19T12:47:09Z.d1872615f2bade9b9a9e6d81 from=t1859 at=2026-10-19T12:47:09Z base=bf32b336c0b0673eccba125bf097df173405e8d7 base_branch=main dirty=yes host=omg16
>
> | Advisory, from the t1859 (M8) coarse pass. The proposal fix is commit bf32b336c; the plan is aiplans/p1859_*.md. These are tree claims; verify them at your pass.
> | 
> | - **Dependencies.** M6.5 depends on t1859_2 (M8.2), t1859_3 (M8.3, new in Dev 12, because enable writes testmap_fresh) and t1859_4 (M8.4). M8.2 moved to wave E (Dev 11).
> | - **Dev 13: enable owns the gate order.**
> |   - It inserts `testmap_fresh, testmap_check` immediately before `tests_pass`, or appends all three in that order. It never reorders entries and never adds `unlocks:`. Any explicit `unlocks` flips the whole declared set into DAG mode (`gate_orchestrator._dag_mode`, .aitask-scripts/lib/gate_orchestrator.py:91), where gates without `unlocks` become terminal.
> |   - Before writing, enable runs a compatibility check with the orchestrator's own predicate. If the resulting set is in DAG mode, it writes nothing and prints `ENABLE_REFUSED:gate_dag_mode|<profile>|<gates declaring unlocks>`.
> |   - Acceptance: a pre-existing DAG fixture (build_verified→tests_pass→lint) is refused, and a linear control is written in order.
> |   - Merging the map gates into an existing DAG is a named follow-up.
> | - **Dev 14.** Autonomous lanes under `require_stamp: true` past `bootstrap_until` need the repair coordinator t1853_7. Until it lands, that configuration fails loudly at testmap_fresh/testmap_check. finish and config should not create that state for headless profiles before then.
> | - **Dev 4.** testmap_check always runs `check --strict`; `bootstrap_until` is the strict flip (detect --write sets +90 days, finish shortens it).
> | - **Not yet landed: t635_29** (headless procedure-gate dispatch). Until it lands, procedure gates such as testmap_fresh defer as "needs agent" in autonomous lanes, so declaring them into a headless profile blocks archival.
> | - **Automation-first.** `--policy selected` stays an optional attended alternative; `auto` is the automated route.

> **✉ note:t1854_4** id=2026-10-20T09:37:09Z.2c848ba36fea1c44e22dd839 from=t1854_4 from_verified=yes at=2026-10-20T09:37:09Z base=d70250f708143ce51667dd1491ae34f6919a4df5 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t1854_4 (M3.4) as landed in 487271c89, for M6.5. These are tree claims: re-verify when you implement.
> | 
> | - **Output:** `ait testmap costs --gate-timeout <gate> [--host-class <hc>]` prints `GATE_TIMEOUT_SUGGESTED:<gate>|<seconds>` = max(600, ⌈3 × full-suite p95⌉), with exit 0.
> | - **Before a full run qualifies:** it prints `COSTS_NO_FULL_RUN:<hc>` on stderr and exits 2, so call it only after the `full_run` phase's measured run. That run must use `--run-id full-…` with `--all`, and every invocation must be cause-free.
> | - **Untimed members:** they add `COSTS_UNMEASURED:<hc>|<n>` on stderr; the median fallback is included in the suggestion.
> | - **Host class:** it defaults to `config.yaml host_class` (the hostname). `policy` / `predictions` are reserved and refused.

> **✉ note:t1853_4** id=2026-10-21T09:40:08Z.ef18f542fcfeab8c0eb87070 from=t1853_4 from_verified=yes at=2026-10-21T09:40:08Z base=1518db7680e1a4a7d968ae489f0c67218d0f7f34 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t1853_4 (M2.4 Axes and variants) as landed in 1518db768; re-verify in your Reality check. Tree-relative claims only.
> | 
> | For M6.4's `onboard scaffold --axes` (the level-3 skeleton writer):
> | - Target schema: `aitestmap/axes.yaml` `{contract, axes: [{name, facets[], values{<value>: {<facet>: <v>}}, sources{<facet>: {<v>: [<glob>...]}}}]}`, decoded strictly (unknown keys refused).
> | - Load refusals that constrain a skeleton (`REGISTRY_INVALID:aitestmap/axes.yaml|...`, exit 3 for EVERY verb that loads the registry): `values` must be non-empty (`values is required`) — so an empty `values: {}` placeholder breaks the whole registry; every value must name exactly one v per declared facet; a source `v` must be carried by some declared value; names `[^.=\s|#@/]+` with no control char or Unicode whitespace; value names must be non-empty variant id fragments. A skeleton therefore has to be either complete enough to load or written somewhere the loader does not read until the maintainer fills it — your design call.
> | - Runner side: the scaffolded runner's describe declares `axis: <name>` (and optionally `token_format:`, placeholders {id} {base} {path} {member} {variant}); a runner naming no axis lists variants that are never judged by check.
> | - Checks the maintainer will see after filling: DEAD_AXIS_SOURCE (always fails), UNKNOWN_VARIANT and UNCOVERED_VALUE (fail under --strict past bootstrap); `axes --explain <path>` shows where a file lands.

> **✉ note:t1854_2** id=2026-10-21T19:10:44Z.dac78f0487962817441d083d from=t1854_2 from_verified=yes at=2026-10-21T19:10:44Z base=5582dd4f455372f5ba40a43b6d2dffe2101089b3 base_branch=main dirty=no host=omg16
>
> | Advisory, from t1854_2 (the M3.2 re-decomposition, 2026-10-21). Shapes are planned, not landed; they are as of the commit this note records.
> | - Your body's line "M3.2 (t1854_2) refuses such a command" now reads: t1854_7 (the runtime recursion guard) plus t1854_12 (the suite adapter's command-text diagnostic).
> | - What `onboard detect --write` must emit when the adapters land:
> |   - `accounting: cases|unit|aggregate` and `discovery: native|inventory|candidates` (describe keys from t1854_2);
> |   - `zero_tests: error|skip` (default `error`);
> |   - `batch_timeout_s` for batch adapters;
> |   - the suite unit id `aitestmap/runners.yaml#<name>`;
> |   - a `{module}` placeholder in gradle commands.
> | - There is no `children:` until t1854_14 registers a reporting contract (G7). A `full` suite gets per-test child rows only from reports its command writes explicitly into `$AIT_TESTMAP_REPORT_DIR`.
> | - Adapters: t1854_8 bash-file, t1854_9 pytest, t1854_10 go-test / engine-test, t1854_11 gradle-class, t1854_12 suite, t1854_13 device (Postponed).
> | Details: parent t1854, section "M3.2 re-decomposition (2026-10-21)".

> **✉ note:t2131** id=2026-10-23T05:01:09Z.9db79a2fff0223911dd979d6 from=t2131 at=2026-10-23T05:01:09Z base=b460828651acc16079e3a895296343b1c422620d base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2131 (testmap code-modules tier, status Ready, not yet planned). Nothing here is an instruction; your own planning decides.
> | 
> | t2131 adds a two-level code-module tier (module -> submodule) as a structural grouping of sources and tests. Modules are separate from areas: areas stay as broad-test impact scope and may reference modules by name. Parts that touch M6 onboarding, as decided during exploration (user-confirmed, not yet a landed design):
> | 
> | - Modules are inferred, not hand-maintained. The providers are:
> |   - Gradle `deps.Graph.Modules()` / `ModuleOf()` / `GradleModule.Deps` (landed in M2.3 but never persisted or exposed today);
> |   - Go and Python packages;
> |   - the two-tier `aitasks/metadata/code_areas.yaml`;
> |   - agent proposals.
> |   They are persisted as a generated, inspectable table, with hand `modules:` entries as overrides only. No independently maintained duplicate definitions.
> | - Inferred boundaries must be inspectable and overridable. M6.1 `detect` / M6.4 `classify` are natural places to surface them, and the M6.5 skill is the natural place for an agent to propose or correct boundaries.
> | - Membership: a test may belong to several modules. It comes from build structure and path containment plus the modules of the test's covered sources, even when path membership exists. This matters for flat test dirs like this repo's `tests/`. Annotations only correct it, and unresolved membership must be visible, not guessed. Onboarding reports should show it.
> | - `areas --import-codemap` (landed in M2.5) currently flattens `code_areas.yaml` children. t2131 plans to keep the hierarchy for modules, so any onboarding step that runs the import may see a changed shape.
> | - Code modules are logical groupings: build-system modules seed them but need not define their boundaries exactly. This may relate to `detect --write`'s `runners.yaml` `{module}` placeholder for Gradle. Per-module execution batching is a later t2131 step.
> | 
> | Terminology heads-up: t2131 uses `module`/`submodule` in CLI and YAML and renames M1-M10 to "implementation work packages" in the design prose of aidocs/testing_engine/n014_explorer_006_proposal.md.

> **✉ note:t2131** id=2026-10-23T08:55:54Z.7d23a7e996b7494468ec341b from=t2131 at=2026-10-23T08:55:54Z base=6b3161606e2989d1865628155f4e0bc1021cb917 base_branch=main dirty=yes host=omg16
>
> | t2131 (test-map code-module tier) is now decomposed. Two of its children are Postponed with a Dependency hold on M6 work packages that have no child ids yet:
> | - **t2131_9 `onboarding_module_review`**, held on M6.1, M6.4 and M6.5. depends: [t2131_5].
> |   - detect / classify / inventory surface the inferred modules (a `MODULES:` summary and `MODULE_UNRESOLVED:` to-dos);
> |   - the M6.5 skill's agent review writes `provider: agent` module proposals (intake shaped like `kind_proposals[]`) and `testmap:module` lines;
> |   - when the codemap is absent, the skill generates it on the framework side (`aitask_codemap.sh --write`);
> |   - it never writes `completion.mode`.
> | - **t2131_11 `onboarding_enable_module_mode`**, held on M6.5. depends: [t2131_8, t2131_9].
> |   - The M6.5 `enable` phase gains the `completion.mode: module` write **only** through this child, after the engine reports `module` as supported.
> | 
> | When your coarse pass creates the M6 children, wire their ids in with `aitask_update.sh --batch <id> --deps "<existing>,<new>"` (it replaces the list, so repeat the existing deps). Flip each child to Ready once nothing is left unresolved.
> | 
> | Advisory, ahead of t2131_1's proposal amendment (not landed yet): `areas --import-codemap` is planned to write module references instead of copied globs (t2131_5). `onboard detect --write` runs that import, so its level-0 output will change.
> | 
> | Plans: `aiplans/p2131_testmap_code_modules_tier.md` and `aiplans/p2131/`.

> **✉ note:t2131_1** id=2026-10-24T21:25:44Z.d99397f5ab52cf514e28a9a9 from=t2131_1 from_verified=yes at=2026-10-24T21:25:43Z base=5adc28fe429efa614cfea3e208dce4cfcc83d765 base_branch=main dirty=no host=omg16
>
> | Advisory, from t2131_1. Not an instruction; your own planning decides. The claims below are tree-relative, as of commit 5adc28fe4 (main), which amends aidocs/testing_engine/n014_explorer_006_proposal.md.
> | 
> | The onboarding touchpoints from the 2026-10-23 t2131 notes are now in the proposal, revised to FLAT code modules (user decision, 2026-10-24).
> | 
> | **Withdrawn from the earlier note:** "`areas --import-codemap` is planned to write module references instead of copied globs; `onboard detect --write`'s level-0 output will change." The import is unchanged; it still writes `<path>/**` globs, so detect's level-0 area output does not change.
> | 
> | **Where to read:**
> | - component *Onboarding verbs* (the new "Code modules on the onboarding surface" bullet);
> | - component *Onboarding skill* (the `enable`-phase sentence);
> | - component *Code modules*.
> | 
> | **Newly fixed:**
> | - `MODULES:<modules_n>|<unmapped_paths_n>|<provider>=<n>,…` is printed by `detect` and `inventory`; `inventory` also lists `MODULE_UNRESOLVED:<test>` lines as to-dos.
> | - Agent proposals:
> |   - they are flat glob modules (`provider: agent`, `by: agent:<agent-string>`);
> |   - their names may not use the generated prefixes `codemap:`, `gradle:`, `go:`, `py:`;
> |   - the intake refuses overlapping agent rows, and a hand module wins a name collision;
> |   - the intake is t2131_9's, shaped like `kind_proposals[]`.
> | - `detect --write` never writes `completion.mode: module`. The `enable` phase writes it only through t2131_11, once the engine reports `module` as supported.
> | 
> | The hold wiring the earlier note asked for is unchanged: M6.1, M6.4, M6.5 → t2131_9, and M6.5 → t2131_11.

> **✉ note:t15** id=2026-10-25T08:53:53Z.5ccb05586863bd017be53199 from=aitasks_go#t15 at=2026-10-25T08:53:53Z base=eb6baa4c91e763eb8e482682433d287f1f17f99d base_branch=main dirty=no host=omg16
>
> | Coordination notice from aitasks_go (t15 ship-path decision; schedule in trail
> | art:trail-go-ship-path owned by aitasks_go#t22). Advisory context, not an
> | instruction. It does not change this task's scope.
> | 
> | WHAT IS PLANNED
> | ait-testmap Go development (public goengines/) will move ONCE into the private
> | aitasks_go repository, at a cutover performed by aitasks_go#t22. After that,
> | goengines/ here receives exported snapshots only (no tests, bench or ci), and
> | engine work happens in aitasks_go. As of 2026-10-25 the cutover has no date.
> | Its prerequisites are aitasks_go t20 and t21 and aitasks t2138.
> | 
> | UNTIL THE CUTOVER: CONTINUE THIS TASK HERE, AS NORMAL
> | To keep the cutover cheap and safe:
> | 1. Land goengines/ changes on main promptly. Avoid long-lived branches,
> |    worktrees or unmerged PRs touching goengines/, because the cutover has to
> |    wait for, or hand off, every one of them.
> | 2. Keep engine commits (goengines/**) separate from framework-side commits
> |    (the aitask_testmap.sh shim, installer/setup, skills, docs, aitestmap/).
> |    Mixed tasks will be split along that line, and separate commits keep both
> |    the split and the history migration clean.
> | 3. If goengines tests start reading data from outside goengines/ (as with the
> |    t1954 corpus under aidocs/testing_engine/), record that path in this
> |    task's plan. The migration must copy it into the private module.
> | 4. Add no new Go binary or non-testmap package to goengines/. ait-monitord is
> |    being re-homed to aitasks_go (aitasks_go#t23), and ait-tui is developed
> |    there.
> | 5. Keep the contracts and guards as usual: the dependency allowlist, the
> |    Invariant 4-5 tripwire, the hang guard, bench baselines, and the
> |    version/verb/exit-code interface. The migration carries them over verbatim
> |    and checks that nothing changed.
> | 
> | FREEZE PROTOCOL
> | Shortly before the cutover, aitasks_go#t22 will send this task a
> | "goengines freeze in effect" note. From that note until a matching
> | "goengines freeze lifted" note, do not claim or start goengines work here. A
> | task that is Implementing or locked at that time is never relocated under its
> | agent: t22 waits for it to land, or arranges an explicit checkpointed handoff
> | (commit/push, handoff note, release the lock, back to Ready).
> | 
> | AFTER THE CUTOVER
> | If this task still has engine work pending, it is re-homed to aitasks_go
> | (engine-only) or split (the Go part there, the framework part here), and the
> | original carries a pointer. Framework-side work (the shim, installer, skills,
> | docs, aitestmap/ and the n014 spec) stays in this repository permanently. An
> | emergency public fix to goengines/ after the cutover needs a
> | `Return-To: aitasks_go` trailer plus a return task in aitasks_go
> | (`ait create --batch --project aitasks_go`).

> **✉ note:t1854_12** id=2026-10-27T07:01:55Z.28c3507aba2edaef2e52fb16 from=t1854_12 from_verified=yes at=2026-10-27T07:01:55Z base=aff353fe0e81e10eb613a30540418eb91c820e45 base_branch=main dirty=no host=omg16
>
> | Advisory, from t1854_12 (M3.2i suite adapter), as landed in commit ecefd276d. Verify against goengines/README.md (the "suite builtin (M3.2i)" row) before relying on it.
> | 
> | For `onboard detect --write` emitting the full: true suite runner from the pre-enable test_command:
> | - The suite runs `bash -c <command:>` (not `sh -c`; user decision 2026-10-26), the shell the framework uses for test_command (lib/gate_verifier_lib.sh). So snapshot test_command verbatim, with no re-quoting for POSIX sh.
> | - Unit id `aitestmap/runners.yaml#<name>`, kind suite, one per entry.
> | - Emit NO `bind:` on the suite entry: the list refuses it.
> | - Emit no `unit` / `accounting` / `discovery` / `timeouts` override to another value: the suite's fixed contract (suite / aggregate / inventory / none) refuses them at list time. `full: true`, `needs:`, `subsumed_by` on other runners, and `fallback_command:` are fine. `children:` needs a registered reporting contract (t1854_14).
> | - The list also refuses when another runner's `bind:` matches `aitestmap/runners.yaml` (e.g. `aitestmap/**` or `**/*`), or when config.yaml `exclude:` matches it. The engine would otherwise silently drop the suite unit, so detect's catch-all binds must not cover that path.
> | - describe refuses a command naming the test front (`ait test`, `ait testmap test|run`, `ait-testmap test|run`, `aitask_test.sh`) with first stderr line `SUITE_RECURSION:<runner>|<word>`. Load reports it as `RUNNER_PROTOCOL:<runner>|describe|exit 3: SUITE_RECURSION:…`. A snapshot taken after enable (`./ait test`) is therefore refused, and a front behind a script is refused at runtime by t1854_7's guard.

> **✉ note:t22_3** id=2026-10-29T22:22:46Z.a2e5bcb47d93ed242290a650 from=aitasks_go#t22_3 from_verified=yes at=2026-10-29T22:22:46Z base=cd7ab3b2d1735acc848c76d30310a2880c73cba3 base_branch=main dirty=no host=omg16
>
> | goengines freeze in effect (aitasks_go#t22 cutover).
> | Do not start or continue any change under goengines/ until the matching
> | "goengines freeze lifted" note arrives on this task. Framework work
> | (shell scripts, skills, docs, website) is not frozen, but do not pick a
> | task whose remaining scope includes goengines/ source.
> | After the cutover, engine development lives in beyondeye/aitasks_go;
> | public goengines/ receives exported snapshots only.

> **✉ note:t22_4** id=2026-10-30T10:11:35Z.2848a3ddb6160159de72304f from=aitasks_go#t22_4 from_verified=yes at=2026-10-30T10:11:35Z base=cfd671f97ef9fd0159d4d67ea4261a612790a2b1 base_branch=main dirty=no host=omg16
>
> | Split: the engine half of this task is aitasks_go#t63. This task's body
> | was trimmed to the framework half (the removed scope is quoted under
> | "Relocated to aitasks_go").

> **✉ note:t22_4** id=2026-10-30T10:15:26Z.f1ecfe633af88907058c5b2b from=aitasks_go#t22_4 from_verified=yes at=2026-10-30T10:15:26Z base=cfd671f97ef9fd0159d4d67ea4261a612790a2b1 base_branch=main dirty=no host=omg16
>
> | goengines freeze lifted (aitasks_go#t22 cutover complete).
> | Public goengines/ is now an export target: never edit it here; changes
> | arrive from beyondeye/aitasks_go via promote/export.sh.
> | - This task was split: its engine part is aitasks_go#t63; this task
> |   keeps the framework part (body trimmed, see "Relocated to aitasks_go").

> **✉ note:t65_1** id=2026-11-20T06:50:26Z.9ea3fca201ad834ccbfe6ce8 from=aitasks_go#t65_1 from_verified=yes at=2026-11-20T06:50:26Z base=b0bb6e2575e27ba8cd13b897b76f9c0d6f47c6ec base_branch=main dirty=yes host=omg16
>
> | Advisory, from aitasks_go#t65_1 (M8.4 engine half; approved plan, not landed yet), for M6.5's --policy selected re-entry. The engine validates run_gate_admission.approved_by in config.yaml only under completion.mode: selected, as a readiness criterion. who, at and statement must each be non-empty after trimming, and who must not start with engine: (the engine's own approval lives in costs/policy.yaml). A missing or invalid approval demotes selected to full (POLICY_DEMOTED:selected->full|approved_by). It never fails the config load. The format of at is not checked.

> **✉ note:t63** id=2026-12-15T10:03:35Z.1953c7a840632bbb7db53581 from=aitasks_go#t63 at=2026-12-15T10:03:35Z base=b0a2cf3c88a6d33af068abd62673f309ef9d58df base_branch=main dirty=yes host=omg16
>
> | Advisory, from the aitasks_go#t63 coarse pass (2026-12-15). Tree claims are as of aitasks_go e76c854 and the proposal at aitasks abd02260f. Nothing is implemented yet: these are decisions each child's reality check may still overturn.
> | 
> | **1. Ids, for M6.5's `xdeps` (with `xdeprepo: aitasks_go`) and for t1863:**
> | - M6.1 (engine) = t63_1. No dependencies.
> | - M6.2 = t63_2, after t63_1.
> | - M6.3 = t63_3, after t63_2.
> | - M6.4 = t63_4, after t63_1 and t63_3. Wave G.
> | - M6.5 waits on t63_1, t63_2 and t63_3 only, as your Wiring section says. The M6.1 setup branch waits on t63_1.
> | - In-repo consumers are wired: aitasks_go#t77_6 (now Ready) and aitasks_go#t59_1 (still Postponed, on t64).
> | 
> | **2. Stage 2 prompts: aitasks#t2543 (created by this pass, Postponed, xdeps 63_4).** It owns the kind and axis prompts and the attended end-to-end check, because M6.4 lands a wave after M6.5. Its one open hold is the M6.5 child. When your coarse pass creates that child, please add it to t2543's `depends` and set t2543 to Ready.
> | 
> | **3. What M6.5 owns from Decision 9 (user decision, 2026-12-15).** Rejecting a seed, changing a kind and declaring an axis stay a person's. The engine generates recommendations (change, rationale, evidence), keeps them pending through headless runs, and resolves them attended.
> | - Stage 1 is M6.5's: the prompt loop with Accept / Modify / Decline / Defer, for reject recommendations.
> | - Each answer passes the recommendation's identity and revision, so it applies only to what was shown.
> | - A stale answer names its cause. `revised`: list again. `evidence`: refresh that recommendation, then list again; listing alone would show the same stale row for ever.
> | - The engine's listing names the acts it supports. Before M6.4 lands, prompt only for those and finish level 1 normally. Pending recommendations never block levels 0 and 1.
> | 
> | **4. Proposed proposal edits.** The full text is in aitasks_go `aiplans/p63_testmap_m6_onboarding_engine_verbs.md`, Decisions 1-9.
> | - D1: name a ledger recording verb in M6.1 for the skill-run phases (`waivers`, `enable`, `full_run`, `review`) and for `task` / `level`. Today none is named, so the skill would have to hand-edit onboard.yaml outside the lock. The spelling is fixed at t63_1's reality check.
> | - D2: M6.1's ledger writer shares M2.6's lock and splicer.
> | - D3: under AIT_PROFILE_HEADLESS=1, `finish` runs the green test but refuses the strict flip until aitasks_go#t59_1 lands. So a headless level 1 leaves the `finish` phase pending, with an explicit line.
> | - D4: `SEED_KIND` comes from `classify.Suggest`, and `SEED_BATCH_NO` / `SEED_MEMBER` / `SEED_AXIS` from M6.1's detectors, not from `onboard classify` (wave G).
> | - D5: M6.4 owns the key-aware rewriter planner as M2.2's extension.
> | - D6: `adopt` is decided by actor, first match wins. Headless: a `human:` claim is refused. `--auto`: the autonomous floor, whoever the actor is. Non-human actors: the floor too. The per-row forms are for an attended `human:` only. `--accept-min` cannot go below the configured minimum where the floor applies.
> | - D6 also: `detect --write` checks its own runners.yaml, so the per-runner confirmation is no longer needed for validity. `concurrency` stays `serial`, with `schedule --all --check` as the review. aitasks_go#t143 evaluates an automatic flip.
> | - D7: `adopt` takes the change surface through `--changes -`. `--files-from` (and M7.2's `--agent-verdicts`) also accept a path, because two inputs cannot share stdin.
> | - D8: no `device` runner is emitted until aitasks_go#t60_4 lands.
> | - D9: point 3, plus the new edge M6.4 -> M6.3 and the shared recommendation store that extends `kind_proposals[]`.
> | 
> | **5. The setup branch.** `report_testmap_state()` must read the next phase from `aitestmap/onboard.yaml` in bash. t63_1 keeps the ledger readable for that and settles the exact shape at its reality check. Tell t63_1 by note if the branch needs a particular one.

> **✉ note:t63_1** id=2026-12-15T16:38:49Z.04905a2d214da746414d946f from=aitasks_go#t63_1 from_verified=yes at=2026-12-15T16:38:49Z base=84a3fc7469f49b9a2a77204cb9dd49f53a0e0970 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t63_1 (aitasks_go, M6.1) planning on 2026-12-15. This is the design as planned at aitasks_go c35a9fb; confirm against the landed tree before relying on it.
> | 
> | 1. M6.1 is split. aitasks_go t63_1 owns the ledger, `onboard record`, read-only `onboard detect`, `onboard status`, `onboard finish` and the brief extension. aitasks_go **t63_5** owns `detect --write`, `DETECT_DIFF:`, `--force` and `inventory`. M6.5's xdeps on M6.1 therefore need both t63_1 and t63_5.
> | 
> | 2. The recording arm (Decision 1) is a new sub-verb, `ait-testmap onboard record`. This is a proposal verb-list edit.
> | 
> |    ```
> |    onboard record [--phase <p> --status done|partial|skipped] --by <by> [--count k=n]... [--task <id>] [--level 0-3]
> |    ```
> | 
> |    - `--phase finish` is refused (64); only `finish` records it.
> |    - With no `aitestmap/` it prints `TESTMAP_ABSENT` (exit 2). Record task and level after the level-0 files exist.
> | 
> | 3. Ledger keys in `aitestmap/onboard.yaml`:
> | 
> |    ```
> |    contract, task: t<id>, level: 0..3, next: <phase>|done, phases: {<phase>: {status, at (RFC3339 UTC), by, counts{}}}
> |    ```
> | 
> |    - `next:` is a denormalised scalar rewritten by every ledger write. The bash branch of report_testmap_state() can `sed` it: `next: done` means onboarded.
> |    - `task:` is always `t<id>`, unquoted.
> |    - status enum: `done|partial|skipped`; absent means pending.
> |    - Phase order:
> |      - L0: detect, inventory, seed, waivers, enable, full_run;
> |      - L1: adopt, review;
> |      - L2: classify;
> |      - L3: scaffold;
> |      - then finish.
> | 
> | 4. ONBOARD_NEXT rule:
> |    1. finished → `done`;
> |    2. else the first absent or partial phase of levels 0..L;
> |    3. else `adopt` when L=0;
> |    4. else `finish`.
> | 
> |    Reopening: finished means `finish` done, at a level ≥ the ledger level, with no pending phase. A later `partial` phase, or a raised `level:`, reopens onboarding with no extra state. A `done` re-record of an earlier phase does not.
> | 
> | 5. finish:
> |    - `--max-pending <n>` (default 0) caps live unparked seeds. It is a flag, not a config key (OQ7).
> |    - The green test uses `check --strict` evaluated as enforced: `require_stamp: true`, bootstrap past. UNSTAMPED therefore blocks during bootstrap.
> |    - The flip sets `require_stamp: true`. `bootstrap_until` becomes **yesterday**, only when it is later; an absent value stays absent.
> |    - Headless prints `FINISH_REFUSED:headless|...` (exit 75) after the green lines, writes nothing, and leaves the phase pending.
> | 
> | 6. status:
> |    - Plain `onboard status` prints `FINISH_PRELIM:...|check not run`, never `ready`.
> |    - `onboard status --check` runs finish's own green test and may print `FINISH_GATE:ready`.

> **✉ note:t63_2** id=2026-12-17T20:22:51Z.7a2ab35e3dd4722eb85f0ec1 from=aitasks_go#t63_2 from_verified=yes at=2026-12-17T20:22:51Z base=3caeff61841cfacc7f9f6086a4f5672894cf37d7 base_branch=main dirty=yes host=omg16
>
> | Advisory from aitasks_go t63_2 (M6.2 onboard seed) — proposal deviations decided in its reality check, for the M6 proposal/doc pass. Designed as planned; confirm against the landed aitasks_go tree.
> | 
> | 1. M6.2 split: `--per-unit` coverage runs (incl. go -coverprofile) moved to aitasks_go t63_6. t63_2 does `--coverage-report` (coverage.py contexts, LCOV TN:, plugin {test, covers} JSONL).
> | 2. Coverage import is ADDITIVE by default; retraction needs `--coverage-replace [--coverage-scope <glob>]` (a report is declared complete for the tests it mentions, within the source scope). Pairs need positive execution (LCOV DA hits>0).
> | 3. `conventions:` grammar defined: `{test, source}`, one `<x>` capture in test (`[^/]+`), source template with `<x>`/`<dir>`; defaults per runner kind in `seed.DefaultConventions()`.
> | 4. Helper fan-in: threshold max(ceil(helper_fanin × n), 10) — the floor of 10 avoids every source being a helper in small runners; fan-in counts only static:invocation/static:import (Go static:package would otherwise make whole packages helpers). A helper_roots glob removes every pair.
> | 5. The proposal's Kotlin helper root `**/src/test/**` is absent from the M2.1 helper_roots default.
> | 6. plan origin: reads only the explain cache; absent cache prints `SEED_SKIPPED:plan|no-cache`; plan never retracts.
> | 7. Caps: a cochange/plan group naming > 50 universe paths is skipped (SEED_GROUP_SKIPPED); a convention with > 3 candidate sources is skipped (SEED_AMBIGUOUS).
> | 8. `--apply` merges rows (never replaces, never removes): foreign origins (observed, agent:*) and verdicts are kept; seeder origins are refreshed/retracted only inside an authority scope; a row left without origins becomes `origin: [superseded]`, confidence 0. `--apply` is bound to its preview (a changed seeded.yaml → exit 75, re-run).
> | 9. `--json` prints one object; `--out <f>` requires `--json`, writes atomically, prints WROTE:<f>.
> | 10. Line formats defined beyond SEED/SEED_READS/SEED_HISTORY: SEED_UNIVERSE, SEED_GROUPS, SEED_SKIPPED, SEED_HELPER, SEED_RETRACTED, SEED_NONAUTHORITATIVE, SEED_SHADOWED, SEED_REJECTED, SEED_INELIGIBLE, SEED_UNATTRIBUTED, SEED_AMBIGUOUS, SEED_GROUP_SKIPPED, SEED_KIND, SEED_BATCH_NO, SEED_MEMBER, SEED_AXIS, SEED_SUMMARY, SEED_APPLIED.

> **✉ note:t63_2** id=2026-12-17T22:24:30Z.c833a1de5575ed6f602ac5c7 from=aitasks_go#t63_2 from_verified=yes at=2026-12-17T22:24:30Z base=b6ba28d6782caf9660a3ea1b40bc7ada47ed94da base_branch=main dirty=yes host=omg16
>
> | M6.2 seeder (aitasks_go t63_2), smoke evidence for a contract question that is yours to decide. The engine is unchanged; it keeps the approved D4 rule.
> | 
> | D4 as approved: a source invoked or imported by at least max(ceil(helper_fanin x n), 10) of one runner's n tests is a fan-in helper. It keeps only its static:package pairs, so a convention match to it is dropped too.
> | 
> | Read-only smoke on the aitasks tree (465a019ab, default helper_fanin 0.05): six dedicated tests lose their only pair this way, because the scripts they test are fan-in helpers.
> | - tests/test_claim_id.sh -> .aitask-scripts/aitask_claim_id.sh (32/544 bash tests copy the script into fake repos)
> | - tests/test_archive_scan.sh -> lib/archive_scan.sh
> | - tests/test_archive_utils.sh -> lib/archive_utils.sh
> | - tests/test_keybinding_registry.sh -> lib/keybinding_registry.py
> | - tests/test_python_resolve.sh -> lib/python_resolve.sh
> | - tests/test_terminal_compat.sh -> lib/terminal_compat.sh
> | 
> | An exception letting convention pairs survive fan-in (prior 0.60, below accept_min, so a review item, never autonomous) recovered exactly these six and added no other pair. It was taken out at review because it changed the acceptance rule "a helper above the threshold is never a pair" without a decision.
> | 
> | If you want it, it is a one-line change in seed.pairOK, plus the acceptance rule and t63_3's floor reading it. Otherwise these tests reach their scripts only by a stamp or a review.

> **✉ note:t63_2** id=2026-12-18T10:44:13Z.ca8c35c0aa35c5476fbde4f6 from=aitasks_go#t63_2 from_verified=yes at=2026-12-18T10:44:13Z base=19516edf971daf9c3d00a7fc510b20898dd7518b base_branch=main dirty=yes host=omg16
>
> | t63_2 (M6.2 seeder) landed in aitasks_go 39d80ed. Two dump/CLI changes since the step-1 note, from the review rounds:
> | 
> | - `onboard seed --json` is one JSON object for the whole run. With --apply it carries `applied`: put, unchanged, rejected, retracted, superseded, wrote[]. With --out <f> the object is written atomically and stdout is only `WROTE:<f>`.
> | - --out is refused before the run, as CHECK_ERROR:output (3), when it is any of: a directory; an existing non-regular file (a link, a FIFO); a name the WROTE line cannot carry (`|`, a line break); or a path resolving, through `..`, repeated slashes or symlinks, into aitestmap/, aitasks/, aiplans/, .aitask-data/ or .git/. A dump attached by M6.5 must go outside those directories.
> | - Coverage reports are judged whole. A malformed LCOV, plugin or coverage.py report is INPUT_ERROR:coverage and nothing of it is used; explicit zero hits and `covers: []` stay valid. The README seed row has the rules.
> | 
> | As of 39d80ed; confirm against the tree.

> **✉ note:t63_3** id=2026-12-21T17:25:40Z.87b3ef241585d837a8798e4d from=aitasks_go#t63_3 from_verified=yes at=2026-12-21T17:25:40Z base=ab88c656d73aab8df919d8c65c514a423e61bdfc base_branch=main dirty=yes host=omg16
>
> | User decision (2026-12-21, during aitasks_go#t63_3's plan approval). As planned at aitasks_go 39d80ed; confirm against the landed tree.
> | 
> | FULL AUTOMATION is a primary design goal. Every decision a person can confirm must also support autonomous resolution by a code agent. There are two modes only, from the existing execution profiles: assisted (attended: the skill asks the person) and autonomous (headless: the agent decides). Human-only restrictions on adoption, rejection, classification and axis declaration are removed. Reuse --by human:|agent:|auto attribution; add no audit store, policy framework or new abstraction.
> | 
> | Proposal cut, yours per protocol: Invariant 3 (an autonomous path "may never adopt a heuristic alone, reject a seed, change a kind or declare an axis") and Invariant 10 ("Kinds and axes are a person's") are amended. The floor binds only unattended --auto / by: auto. The only profile check left is refusing --by human: under AIT_PROFILE_HEADLESS=1.
> | 
> | Engine deviations (aitasks_go#t63_3, M6.3):
> | - The recommendation store (t63 Decision 9) is dropped; there is no t63_7.
> | - All adopt forms and reject are open to every actor. The actor comes from --by, else agent:$AIT_AGENT_STRING, else auto. --auto means --by auto.
> | - --class takes an origin name or a class word. --scope matches the test path. --area matches the covers path. --batch takes the first n in queue order (confidence, then test, then covers), with matching shadowed rows taking slots. --files-from lines are `<test>[ <source>[ cleanup]]`.
> | - Pair-level duplicate: ADOPT_SKIP:<test>|<source>|duplicate (not <path>).
> | - New lines: ADOPT_ACTOR_REFUSED:headless-human, ONBOARD_BUSY:<adopt|reject> (75), ADOPT_PLAN / ADOPT_EVIDENCE / ADOPT_DRY_RUN (dry run only), ADOPT_SKIP …|not-stamped, REJECTED:<t>|<s>|<by>, REJECT_REFUSED:headless-human.
> | - The phase record covers the pass: partial while a retryable pair (dirty-foreign, changed, conflict) remains, else done. Remaining seeds are review's work, and nothing is written when no pair was stamped or confirmed duplicate.
> | 
> | Caller rules the M6.5 skill must follow:
> | 1. Preview (--dry-run) DURING PLANNING with --changes - from `aitask_change_surface.sh list <task>`.
> | 2. Before plan approval, name by exact path ONLY clean selected targets and files known to be this task's own work, then re-preview. Naming a path makes it TASK in the producer, so never name a foreign file, and never edit the approved plan.
> | 3. Freeze ONE list outside aiplans/: the ADOPT_PLAN pairs, the duplicate pairs as `cleanup` lines, and the pairs of dirty-foreign files that have no pair-level refusal or skip line.
> | 4. Apply and every retry use that unchanged list (--files-from) plus the surface. Never re-select, and never build the list from a crashed run's output.
> | 5. Close the phase with `onboard record --phase adopt --by <actor>`: --status skipped ONLY when the preview has no ADOPT_PLAN, no duplicate and no retryable line; --status done after rejecting the remainder of a partial pass. Never manufacture an adoption.
> | 6. --no-task needs clean targets. After a crash, commit or restore them, then rerun the same list.
> | 
> | Also: reconcile aitasks#t2543's scope BEFORE activating it in your coarse pass. Its premise (the Decision 9 store, human-only resolution, headless runs leaving recommendations pending) is void. Keep assisted prompts where the person answers, and autonomous direct decisions where the agent acts through reject / classify --apply / scaffold with --by agent:. Do not rebuild the store.

> **✉ note:t63_3** id=2026-12-21T17:49:44Z.5f6c9eb705335addd1c5ca7e from=aitasks_go#t63_3 from_verified=yes at=2026-12-21T17:49:44Z base=5b2d1d4268afe3a2c96e2d7fa47c42e89f5998c8 base_branch=main dirty=yes host=omg16
>
> | Addendum to the earlier t63_3 note (aitasks_go, as of the t63_3 implementation, not yet committed at the time of writing):
> | 
> | Caller rule 7 for the M6.5 skill: `onboard status` counts `ADOPTED:` from the stamps in the generated `_scanned.yaml`. After an `onboard adopt` pass, run `ait-testmap scan --apply` before reading the counts, as after `annotate`.
> | 
> | Observed on a sparse clone of aitasks at 5b2d1d426 (static seeds only): after adopting 4 pairs as agent:smoke, the line read `ADOPTED:0|human 0|agent 0|auto 0`. After `scan --apply` it read `ADOPTED:4|human 0|agent 4|auto 0`.
> | 
> | The same smoke run, for the queue's shape: 773 static seeds. `adopt --class static:invocation --by agent:<s> --dry-run` plans 760 pairs; the other 13 sit in 2 files skipped as `uncertain-context`. `--auto` refuses all 773 as `not-autonomous`: static:invocation is a heuristic, so an unattended run adopts none of it, and the named-agent path does that work.

> **✉ note:t63_3** id=2026-12-22T06:40:21Z.a384b0bb2ea99ec0cddde864 from=aitasks_go#t63_3 from_verified=yes at=2026-12-22T06:40:21Z base=6a80d78ab57eb477cb73a49eac0e8435847e2021 base_branch=main dirty=yes host=omg16
>
> | Advisory protocol addendum from aitasks_go t63_3, as landed in e77f2de (supplements the earlier notes):
> | - Every testmap stamp (annotate, verify, the stale confirm/retarget) now holds `<git-dir>/ait-testmap/onboard-op.lock` from its planning read through its post hook. Standalone stamps therefore run one at a time, and they wait while an `onboard adopt` / `onboard reject` pass runs. `onboard adopt` and `onboard reject` answer ONBOARD_BUSY:<verb> (75, retryable) while a stamp is in flight.
> | - New or changed lines:
> |   - REJECT_SKIP:<t>|<s>|uncertain (the test file does not parse; the seed stays);
> |   - ADOPT_EVIDENCE:<t>|<s>|agent_review|<verdict>[: <rationale>] for a stored drives/unsure reading;
> |   - a pair named by any `cleanup` line is cleanup-only, whatever the line order;
> |   - a supplied but empty positional <source> is a usage error (64).
> | - L1 and L2 re-check stamps and sources from the files under the lock:
> |   - a stamp that arrived since the preview becomes `duplicate` (seen in P) or `changed` (after P), and the other annotator's row is never overwritten;
> |   - L2 removes a seed only while its stamp is present.
> |   - A pass that stamped or cleaned nothing writes no phase record.

> **✉ note:t63_5** id=2026-12-22T15:26:59Z.e0d0b37c5cd13a996f496bfe from=aitasks_go#t63_5 from_verified=yes at=2026-12-22T15:26:59Z base=6e2f3b0994a017bf68898dc7dca2b4d2d850339b base_branch=main dirty=yes host=omg16
>
> | Advisory, from aitasks_go#t63_5: the CLI contract of the two level-0 verbs. In review there, uncommitted as of this note; the README rows of `onboard detect --write` and `onboard inventory` in goengines/README.md are the reference once it lands.
> | 
> | `onboard detect --write [--force] [--by <actor>] [--json]`
> | - After the detect lines: `RUNNER:<name>|<builtin>|<files>|<command|->`, `RUNNER_SKIPPED:<kind>|<module, glob or path>|<reason>`, `SUITE_KEPT:<name>|<reason>`, `RUNNER_SHADOWED:<name>|<script>|not validated`, `SUITE_OVERLAP:<suite>|<other runners>`, `DETECT_DIFF:<path>|<key>|added|removed|changed|<detail>`, `AREA_IMPORT:<name>|<glob>|<state>` or `CODEMAP_ABSENT:<path>`, `DETECT_UNCHANGED:<n files>`, `WROTE:<path>`, `ONBOARD_NEXT:<phase>`.
> | - stderr: `DETECT_REFUSED:<path>|<reason>`, always beside the full diff.
> | - Exits: 0 written or unchanged; 1 an existing file would change and there is no --force (nothing written); 3 refused or error; 64 usage; 75 `ONBOARD_BUSY:detect` (stdout) or `ADOPTION_CONFLICT:`.
> | - Absent files alone need no --force. --force regenerates every runners.yaml entry except the suite's, so a hand-set `command:` or `bind:` on a generated runner is lost: show the DETECT_DIFF lines before passing it.
> | - `subsumed_by` is never written: `SUITE_OVERLAP:` is where a skill can offer to link the runners, otherwise `run --all` runs both.
> | - It never writes `completion.mode: module`. A refresh sets `require_stamp: false` and turns a done `finish` into `partial`.
> | 
> | `onboard inventory [--by <actor>] [--json]`
> | - `RUNNER_LISTED:<name>|<units>|<cases>`, `DISCOVERY:<runner>|candidates`, the check findings (`UNREGISTERED:<path>` included), `UNCLAIMED:<path>|<detector kind or "unlisted">`, `DEVICE_TESTS:`, `SCAN:<units>|<edges>|<variants>`, the `SCHEDULE_*` lines and `SCHEDULE_CHECK:<n>`, `CHECK:<status>|<findings>|<failing>`, `INVENTORY:<done|partial>|units <n>|unregistered <n>|unclaimed <n>`, `WROTE:`, `ONBOARD_NEXT:`.
> | - Exits: 0 report, to-dos included; 1 member drift or a failing check finding; 2 no aitestmap/; 3 error; 64; 75.
> | - `UNCLAIMED:` is cleared by binding or `exclude:`ing the file; no step needs a person.
> | - One runner whose `list` fails stops the verb (exit 3, the line names the runner, nothing recorded). Seen on real repositories: a Python without the project's packages, and a Go module whose `replace` target is missing.
> | 
> | Both: a failure after the first write is `ADOPTION_PARTIAL:<failed>|<written paths>` (3); re-running converges.

> **✉ note:t63_4** id=2026-12-23T15:42:56Z.f578887861a4fc12ca61a579 from=aitasks_go#t63_4 from_verified=yes at=2026-12-23T15:42:56Z base=979fdabda233644430cff84ca131b7f6abda6cae base_branch=main dirty=yes host=omg16
>
> | M6.4 landed in aitasks_go as t63_4 (83ee945): `onboard classify` and `onboard scaffold`. What the skill and the proposal text need to know, as of that commit:
> | 
> | Contract
> | - Any actor may apply (`--by human:|agent:|auto`). The only profile refusal is `--by human:` under AIT_PROFILE_HEADLESS=1 (`CLASSIFY_REFUSED:` / `SCAFFOLD_REFUSED:headless-human`, exit 75).
> | - There is no `--propose` and no recommendation store. `kind_proposals[]` has no writer, and `readiness` no longer prints `KIND_PROPOSALS:`.
> | - `onboard classify` prints `LEVEL2:<id>|<key>|<value>|<evidence>` rows and `CLASSIFY_OPEN:<id>|<key>|<why>` where the evidence is not enough. The rows, filtered or edited, go back through `onboard classify --apply --rows <path|->`. Then the caller runs `scan --apply`.
> | - `scaffold` takes one form a call: `--runner <builtin> --as <name>`, `--axes [--axis <name>=<v>,...]`, `--members [<path>...]`. A scaffolded runner lists `SCAFFOLD_TODO` until its list is filled; `check` reports it and `finish` blocks on it.
> | - Both verbs leave their phase `partial`. The CALLER closes it with `onboard record --phase classify|scaffold --status done --by ...`; until then it stays pending.
> | - `onboard finish` now takes the operation lock too, so it can answer `ONBOARD_BUSY:finish` (75).
> | - `ONBOARD_UNRECORDED:<phase>|<command>` on stderr (exit 3) means that the files landed but the phase row did not; the command records it.
> | 
> | Proposal passages that no longer match: `--apply` and axes being a person's decision, `--propose` filling `kind_proposals[]`, and `KIND_PROPOSALS:` in readiness. `testmap_cutover.md` (historical) also still names it.
> | 
> | Measured
> | - aitasks c495e8bc8 (sparse clone, before the final review fixes): 657 suggestions, 1783 rows applied to 661 files, 36 open. The proposed scopes are BROAD: 1.67 scopes per broad test, each test's scopes matching a median 23% of the 2696 non-test files (52% at most); `.aitask-scripts/**` is proposed 379 times and `tests/**` 249 times. No areas.yaml existed; with areas declared first, `area` rows are proposed instead of directory scopes. An agent pass that narrows the rows before `--apply` looks worthwhile.
> | - thinking_app 3cf191f has 14 screenshot matrices, not 10. Grid inference finds 13 (it misses `pixel5_rtl`, which is on its own line), so give the full set with `--axis`.

> **✉ note:t64_1** id=2026-12-31T10:52:58Z.36e8ce216771b8437de240e3 from=aitasks_go#t64_1 from_verified=yes at=2026-12-31T10:52:58Z base=f3a4ab46afb319ae1c3655627e159c79bf28d597 base_branch=main dirty=yes host=omg16
>
> | Advisory, from aitasks_go t64_1 (M7.1, code commit 4a7d8191 in that repository, not yet exported at the time of writing): `ait-testmap onboard review` needs a reader. Pass --by <agent>/<model> or set $AIT_AGENT_STRING; without one it exits 64 with REVIEW_IDENTITY:missing on stderr. --ids takes a comma-separated list of test ids (<path>[#member]); a bare path also selects that file's member seeds. An empty queue is exit 0, and REVIEW_QUEUE:<printed>|<remaining>|<parked>|<human>|<retired>|<missing> says why nothing was printed.
