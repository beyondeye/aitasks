# Implementation Trails — durable "what lands next, and why" (design RFC)

Status: **shipped** (t1210). This document describes the implemented system and the
reasoning behind it. The schema library and validator, the gatherer and drift
helper, the `/aitask-trail` skill, the board By-Trail view, and the By-Trail
move-to-column commands are all in the tree — §14 maps each component to its files.
User-facing documentation lives at `website/content/docs/workflows/implementation-trails.md`.

Companion artifacts:

- `aidocs/implementation_trail.schema.json` — versioned JSON Schema (v1 contract)
- `aidocs/implementation_trail_examples/` — three representative fixtures
- `tests/test_implementation_trail_design.py` — executable design-contract test

---

## 1. Problem statement

During complex multi-task efforts, the highest-value planning output is not the
task DAG or the board order — it is the *explained sequence*: **which tasks
should land next, in what waves, and why.** Two recent manual analyses showed
the shape of this output:

- A **shadow review-loop** analysis recommended `t1208 → t1187 → t1053 → t1159`,
  distinguishing a true parser blocker, a cheap destructive-verification bug, a
  live foundation check, a coordination-only overlap with a neighboring topic's
  child, and unrelated tasks that should not block.
- A **gate-framework** analysis produced waves — clear dirty/in-flight
  conflicts, fix baseline failures, prove the engine, land procedure gates,
  serialize colliding UI surfaces, then the long tail — and discovered blockers
  *outside* the nominal topic: a red Python suite, stale task premises,
  shared skill-file collision surfaces, and missing model defaults.

That information is expensive to reconstruct and currently ephemeral (it lives
in a terminal scrollback). This RFC designs a durable, machine-readable,
refreshable **Implementation Trail**: a versioned artifact that captures the
recommended landing order *with its reasoning*, plus the skill that generates
and refreshes it and the board view that displays and acts on it.

## 2. Goals, non-goals, terminology

**Goals**

1. Persist the wave-ordered recommendation *and its narrative rationale* as a
   single machine-readable source of truth with deterministic human renderings.
2. Keep trails **dynamic**: detect when reality drifts from the recorded
   analysis (tasks completed, follow-ups created, premises invalidated) and
   support a targeted refresh that produces a new artifact version.
3. First-class board support: a dedicated **By-Trail view** that renders waves
   and lets the user act (open, refresh, move tasks/waves to board columns).
4. Passive manager-report integration: trails feed reports **only** through
   ordinary board columns (see §10) — t1162's contract is untouched.

**Non-goals**

- Changing `anchor` semantics or any task's canonical topic membership.
- Letting the *analysis* mutate `depends`, `priority`, `boardidx`, or `anchor`.
- Implicitly turning work reports into durable artifacts.
- A general project-management Gantt/estimate system: trails record ordering
  rationale and evidence, never invented estimates, progress, or commitments.

**Terminology**

| Term | Meaning |
|---|---|
| Topic | Canonical board grouping keyed by `anchor` resolution (`topic_key()`); each task has exactly one topic. |
| Dependency DAG | Hard `depends:` edges recorded in task frontmatter. |
| Board priority | `boardcol`/`boardidx` layout the user maintains on `ait board`. |
| **Implementation Trail** | A durable, versioned, explained recommendation of landing order across tasks; advisory by construction. |
| Wave | An ordered group of trail entries that lands as a unit before the next wave. |
| Observation | An evidence-backed fact that shapes ordering but is not a trail member (e.g. red baseline suite). |
| Recommendation | Agent judgment recorded in narrative fields; always distinguishable from observations. |
| Evidence | A locator + summary of where a fact was observed; never a copy of task/plan bodies. |

The name **Implementation Trail** was chosen (over roadmap / execution plan /
priority waves) because it is distinct from `aiplan` files, avoids the
umbrella-roadmap-task connotation, and reads naturally as "the trail we follow
to land this effort".

## 3. User journeys and invocation matrix

| # | Entry point | Scope | Owner resolution |
|---|---|---|---|
| J1 | `/aitask-trail` (interactive) | User picks task / topic / multi-topic / ad-hoc | Initiating task, or explicit pick for ad-hoc |
| J2 | `/aitask-trail <task_id>` | Single task; skill offers task-only vs the task's canonical topic | The task (or its topic root, user choice) |
| J3 | Board, By-Topic lane focused → trail action | The focused lane's topic root | Topic root task |
| J4 | `/aitask-trail --topics <r1>,<r2>` or interactive expansion | Multi-topic / ad-hoc | **Explicitly user-selected owner task** (substrate requires a task-owned handle) |
| J5 | Board, By-Trail view → `r` on a selected trail | Existing trail handle | Unchanged |
| J6 | `/aitask-trail --refresh <handle>` | Existing trail | Unchanged |
| J7 | Board, By-Trail view → open/inspect/compare versions | Existing trail | n/a (read-only) |

A new trail's owner must be a live (active) task in this repository. When the
J2/J3 default owner is archived, missing, or another repository's task, the
owner is chosen as in J4. An existing trail keeps its stored owner after that
task is archived. Refresh (J5/J6) passes the stored owner verbatim and accepts
an archived one.

Journey shapes:

- **Create** (J1–J4): resolve scope → read-only analysis → present the proposed
  trail (waves, rationale, observations, exclusions) → user confirms → **one
  write**: `ait artifact create <owner> <trail.json> --kind implementation_trail
  --handle art:<trail-id>` (emits `HANDLE:`) → print the run summary.
- **Refresh** (J5–J6): recompute drift (§8) → targeted re-analysis driven by
  the named drift reasons → present a diff-style summary (what changed, which
  waves/entries were added/retired) → user confirms → **one write**:
  `ait artifact update <handle> <trail.json>` (new immutable version; manifest
  `current` repoints; previous versions remain comparable via
  `ait artifact versions` / `get --version`) → print the run summary.
- **Inspect** (J7): pure reads (`ait artifact get`), no confirmation needed;
  prints the run summary from the stored document.

**Depth axis (orthogonal to the journey).** Create and refresh accept `--deep`
for the full analysis and `--lite` for the default; **absence means lite**,
including the board's `R` refresh key. Lite omits `observations`, `relations`,
`exclusions` and per-entry `evidence_refs` entirely, carries exactly the one
gatherer evidence record, and skips both the evidence-record-per-rationale
requirement and the refresh follow-up sweep (§8). A lite trail is a first-class
trail — every section it drops is optional in the schema and none of them feed
lane construction. Depth is recorded as `rendering_hints.depth`
(`"lite"` / `"deep"`) and is enforced: a document declaring lite that carries
any of those keys is rejected by the validator's `lite_shape` rule. Depth
changes how much is analyzed, never whether the write is confirmed.

**How depth is resolved, and how far it is trusted.** The Step 0 grammar (two
orthogonal axes, position-independent depth flags, mutually exclusive mode
selectors, `--deep --lite` failing closed) is implemented by
`.aitask-scripts/aitask_trail_depth.sh`, not applied by the model: the skill
forwards its arguments and copies the resolved `DEPTH:` line into both
`rendering_hints.depth` and `trail_schema.py --expect-depth`. The grammar is
pinned executably by `tests/test_trail_depth_resolve.sh`.

That gives three progressively weaker guarantees, and the difference matters:

1. A lite document that keeps a heavy section is rejected outright
   (`lite_shape`) — enforced by the validator against the document alone.
2. A run that omits or misspells the depth marker cannot thereby escape the
   lite shape (`depth_marker` + the caller-asserted depth) — enforced because
   the asserted depth comes from parsed arguments rather than the document.
3. A run that **declines to call the resolver** and asserts a depth
   inconsistent with its actual invocation is **not** caught. Every side of
   that claim would come from the same model, and the skill is prose a model
   executes, so no artifact-side check can distinguish it. The resolver
   narrows this by removing the interpretation step — the place a
   wrong-but-self-consistent depth actually comes from — but it does not
   eliminate model mediation. Closing (3) entirely would require binding the
   invocation's depth outside the prompt (e.g. the codeagent launch layer
   passing it through a channel the skill body cannot restate), which is a
   larger change than the depth feature itself and is deliberately not
   attempted here.

**Run summary print.** Every flow ends by printing the resolved depth and the
document's `narrative.overview` (falling back to `recommendation_summary`,
whitespace-stripped — the same resolution the By-Trail summary pane uses), so
deciding what to pick next needs no board round-trip.

Mid-analysis discoveries outside the initiating scope (J2/J3) do not silently
expand scope: the skill proposes the expansion ("the red suite blocks this
topic — include it as an observation / include topic X?") and the user decides.

## 4. Domain model and invariants

1. **`anchor` stays the one topic-group key.** The board's topic bucketing
   (`topic_key()`, `_build_topic_lanes()` in
   `.aitask-scripts/board/aitask_board.py`) is untouched. A trail records each
   entry's canonical `topic` *as observed*, for projection only. Trail
   documents contain no `anchor` field anywhere (pinned by
   `test_no_anchor_encoding`).
2. **Trail membership is many-to-many and lives only in trail content.** A
   task may be referenced by any number of trails; referencing a task never
   writes anything to that task's file. Only the *owner* task carries the
   handle in its `artifacts:` frontmatter list.
3. **One owner handle.** The artifact substrate supports only task-owned
   artifacts (`ait artifact create` requires a task). Single-task/topic trails
   default ownership to the initiating task or topic root; multi-topic/ad-hoc
   trails require an explicit owner choice at creation (J4). A dedicated
   planning-container task is *not* created implicitly (board clutter; see
   §13-A4).
4. **Facts and recommendations never blur.** Hard `depends` mirrored into a
   trail carry `provenance: fact`; recommended orderings carry
   `provenance: advisory`. Observations require evidence references. The
   analysis records what it did *not* verify (`narrative.method_note`).
5. **Advisory ordering never impersonates the DAG.** Nothing in a trail is
   read by gate enforcement, `depends` resolution, or archival guards.
   Converting advisory order into real `depends`/priority/board changes is a
   separate, per-change, user-confirmed flow — deferred (§13-D4). The one v1
   mutation path is the explicit **move-to-column** board command (§9.4),
   which is a user action on the board, not an analysis output.

## 5. Artifact representation

**Decision: one canonical JSON document per trail, stored as a versioned
artifact (`kind: implementation_trail`), with narrative rationale first-class
in the schema. Markdown and TUI renderings are deterministic projections and
are never persisted as a second source of truth.** (User decision; alternatives
in §13-A2.)

The trail must not degenerate into a bare ranked task list: `narrative.*`,
`waves[].purpose`, `waves[].why_now`, `waves[].consequence_of_delay`,
`entries[].rationale`, `entries[].expected_outcome`,
`entries[].why_order_matters`, `entries[].caveats`, and per-entry
`confidence` carry the prose that made the manual analyses valuable, and
renderers present them as prose, not as tooltip metadata. The design-contract
test pins non-empty narrative at document and wave level.

**Substrate mapping** (all shipped, verified against
`.aitask-scripts/aitask_artifact.sh` and `lib/artifact_manifest.py`):

| Concern | Mechanism |
|---|---|
| Handle | `art:trail-<slug>` (fits `^art:[a-z0-9][a-z0-9._-]{0,127}$`). Always passed explicitly via `--handle` — the default owner+kind derivation would collide when one task owns two trails. `trail_id` in the document mirrors the handle minus `art:`. |
| Kind | `implementation_trail` (valid: `^[a-z][a-z0-9_]{0,31}$`; the kind set is open — no registry change needed). |
| Owner linkage | The owner task's frontmatter `artifacts:` entry (stable fields only: handle/kind/name). |
| Versions | Immutable content-addressed blobs; `update` appends and repoints `current`; identical bytes are an idempotent no-op. Compare versions via `versions` + `get --version sha256:<hash>`. |
| Size | Trails are small JSON (KBs); the 25 MB `artifact_max_size_mb` default is irrelevant headroom. |
| Discovery | "All trails" = scan task frontmatter (active + archived) for `artifacts:` entries with `kind: implementation_trail`. The manifest does not store kind, so discovery is frontmatter-driven; the board loader already parses every task file. |

**Create/update behavior**: create fails if the chosen handle already exists
(collision rule: pick a new slug); refresh always targets an existing handle
and never creates. Missing blobs/corrupt manifests are surfaced as an error
state, never auto-healed (§11, §12).

## 6. Schema walkthrough

`aidocs/implementation_trail.schema.json` (Draft 2020-12, root
`additionalProperties: false`, `schema_version` const `1.1.0`). The schema is
deliberately **single-version**: the loader reads exactly one `const`, so a
document stored under an earlier version is rejected as `ERROR:invalid_trail`
rather than read — never a false `STALE`. Field groups, tied to the fixtures:

- **Identity** — `schema_version`, `trail_id`, `title`, `owner`, `scope`
  (`kind: task|topic|multi_topic|ad_hoc`, canonical `topics`, optional
  `initiating_task`, narrative `selection_note`). All task references use the
  cross-repo notation `<project>#<id>` (`aidocs/framework/cross_repo_references.md`),
  bare-id canonical form — the same shape covers local and registered
  cross-repo tasks (fixtures use `aitasks#1208` etc.).
- **Generation/provenance** — `generated_at`, `generator` (agent string +
  skill), `project_revision`, **`input_digest`**, and presence-tracked
  `inputs` (so a deleted input is itself detectable drift). This follows the
  derived-state-needs-provenance rule: the artifact always records *which
  inputs produced it*.
- **Freshness** — `state: current|stale|unknown`, `checked_at`, structured
  `drift_reasons` (closed enum of codes + per-reason task + detail), and the
  narrative `refresh_recommended_because`. See §8. The `gate_framework.json`
  fixture demonstrates the stale state with `task_completed` and
  `new_related_task` reasons.
- **Narrative** — required `problem_statement` and `recommendation_summary`,
  plus `method_note` (what was and was not verified), global `caveats`, and the
  optional `overview`. `overview` is a free-form prose summary of the findings
  and the motivation for the proposed wave/task order, and it is **advisory and
  non-binding**: renderers display it, but no consumer may derive membership,
  ordering or classification from it — waves and entries remain the binding
  structure. The skill authors it at **both** depths (§3), and the end-of-run
  summary print reads it. It is what the By-Trail summary pane prefers over
  `recommendation_summary` (§9). What is displayed is its *content*, not a
  verbatim byte string: surrounding whitespace is not significant (the pane
  strips it), and a value carrying no non-whitespace character is rejected by
  the schema — which declares `"pattern": "\\S"`, the JSON-escaped spelling of
  the regex `\S` (a single backslash there is not a legal JSON escape) — rather
  than rendered blank; otherwise the pane would silently fall back while the
  detail modal printed an empty labelled line. Being optional, it needs no
  `schema_version` bump and every pre-existing document stays valid.
- **Waves and entries** — strictly increasing `ordinal`/`position`;
  per-entry `classification` (`hard_prerequisite`, `preferred_predecessor`,
  `core`, `coordination_only`, `optional`), point-in-time `snapshot`
  (status/priority/effort/depends/gates_pending — display convenience and
  drift anchor, never a source of truth), required narrative `rationale`,
  and `confidence` + `caveats` + `evidence_refs`.
- **Relations** — typed edges (`hard_depends`, `advisory_precedes`,
  `coordinates_with`, `verifies`, `informs`) with mandatory
  `provenance: fact|advisory`. `hard_depends` must be facts (pinned by test).
- **Observations** — non-member findings (`baseline_risk`,
  `in_flight_conflict`, `stale_premise`, `shared_surface_collision`,
  `external_dependency`, `environment`), each requiring evidence.
- **Exclusions** — considered-and-rejected work with reason codes; prevents
  re-litigating candidates on every refresh.
- **Evidence** — locator + observed-at + concise summary. Identifiers and
  digests only; task/plan bodies are never copied into the artifact.
- **rendering_hints** — presentation preferences, ignorable **except for one
  reserved key**. `depth` records the authoring depth as `"lite"` or `"deep"`
  (§3) and is **reserved semantic metadata, not an advisory hint**: the
  validator's `lite_shape` rule reads it to enforce the lite shape, and the
  `depth_marker` rule requires it to match the depth a run asserts. Producers
  must write it on every create and refresh; consumers must not strip or
  rewrite it. The board's banner labels a trail from it and renders nothing
  when it is absent or unrecognised, so a trail predating the marker is never
  labelled and an absent value is never defaulted to `"deep"`. The rest of
  `rendering_hints` remains freely ignorable.

  *Placement note:* `depth` sits inside `rendering_hints` because that is the
  one open extension slot in the pinned schema
  (`additionalProperties: {string|number|boolean}`), so the marker needed no
  schema change and no `schema_version` bump — and because the board's depth
  label (t1505_1) already reads it there. The cost is that a key with
  validation semantics lives under a container documented as advisory, which
  the description above now carves out explicitly. Promoting `depth` to a
  top-level property would be cleaner and remains open as a future additive
  change; it would touch the schema, `_trail_depth_note()` and its tests.

  `observations`, `relations`, `exclusions` and per-entry `evidence_refs` are
  all optional precisely so a lite trail can omit them and still be a
  first-class trail.

## 7. Analysis / gathering algorithm

The generating skill is split into a deterministic **gatherer** (a
whitelistable helper script + Python lib, mirroring the t1162 gatherer
pattern) and the agent-side **reasoning** step:

1. **Resolve scope and owner** (J1–J4): normalize task ids, resolve canonical
   topics via the same anchor-resolution rules the board uses, resolve
   cross-repo references through `ait projects resolve` when present.
2. **Gather (deterministic, read-only)**: member/candidate task frontmatter
   (status, depends, gates + pending state, labels, boardcol), plan-file
   existence and identity, in-flight/lock state, archived-sibling landscape,
   and the normalized input snapshot + `input_digest` (§8). Output is a
   line-protocol dump the skill consumes — no agent free-reading of the whole
   board.
3. **Expand with evidence only**: candidates outside the nominal scope
   (baseline suite state, colliding in-flight work, stale premises,
   external/cross-repo dependencies) enter only as evidence-backed
   observations or as user-confirmed scope expansions — never silently.
4. **Classify and order**: hard `depends` edges are respected topologically
   (facts); advisory waves are formed on top and each boundary must carry a
   narrative `purpose`/`why_now`. Every entry gets
   `classification`, `rationale`, `confidence`. Placement follows the skill's
   "Wave placement" section, at both depths:
   - Order of authority: hard dependencies, then placements the user chose, then
     reasoning. A dependency on a parent task includes that parent's unfinished
     children.
   - A follow-up (`followup_kind` set) goes before new work only when its
     `rationale` names the later member that would suffer and how: it is blocked,
     it is reworked, or its checks cannot be trusted. It then sits just before that
     member. A later member that merely moves the code a follow-up edits does not
     suffer from the wait. The rest form one final side-work wave.
   - Among members that dependencies leave free, higher priority goes earlier. A
     follow-up's priority is a creation default and does not count; every other
     member's does, verification tasks included.
   - Trails written by `aitask-backlog-roadmap` rank follow-ups on purpose and are
     exempt.
5. **Anti-fabrication rules**: no estimates, progress claims, or commitments;
   every observation cites evidence; `method_note` states what was *not*
   verified; snapshots are labeled as point-in-time copies.
6. **Review, then one write**: the full proposed trail is rendered for the
   user; only after confirmation does the skill perform the single
   create/update call (§3).

Rerun triggers (task completion, new risk-mitigation or follow-up tasks,
design changes, manual-verification outcomes, board moves the user considers
semantic) all route through the refresh journey — the analysis itself never
watches the board.

## 8. Freshness and refresh (dynamic trails)

Trails are **living documents** — this is a core requirement, not an
afterthought. The mechanism has three parts:

**8.1 Input digest.** At generation time the gatherer canonicalizes, per input
task: existence, `status`, sorted `depends`, pending gate set, and the
plan-file content hash; plus the presence-tracked input list. `boardidx` and
timestamps are deliberately excluded — board repaints and cosmetic moves are
not semantic drift. The canonical JSON is hashed (sha256, truncated hex) into
`generation.input_digest`. The normalization procedure is versioned with the
schema so digests are only compared within a schema version.

**8.2 Drift detection.** A cheap `trail-drift` check (same gatherer lib)
recomputes the digest and produces *named* reasons. Most come from the
per-input comparison and only when the digest differs: `task_completed`,
`task_archived`, `task_deleted`, `task_folded`, `status_changed`,
`dependency_changed`, `gate_state_changed`, `plan_changed`, `input_missing`.
The check never emits `premise_invalidated`: only the agent that refreshes the trail
can find such a premise, and that same refresh consumes it (§8.3).
`new_related_task` is deliberately **digest-independent**: a task that is not a
member contributes no input record, so it can never move the digest and must be
*scanned* for rather than digested. It fires on three relations —

- the candidate is anchored into a member topic (`scope.topics`);
- the candidate's `depends` **or** `verifies` intersects the member set
  (`verifies` is the manual-verification back-reference, written on the
  verifying task);
- a member's own `risk_mitigation_tasks` names the candidate. This edge runs
  the *other* way: the Step 8d follow-up carries no back-reference, and the
  member that names it is usually archived by then, so it is read from the
  member's own frontmatter — active tree or archive — and only targets that
  are still live and active are reported.

Consumers (the board, the skill) run it on demand — opening the By-Trail view,
or explicitly — and update only the trail's *rendered* badge; polling never
rewrites the artifact (passive observation must not refresh state stamps).

**8.3 Targeted refresh (subskill).** `/aitask-trail --refresh <handle>` (or
`r` in the By-Trail view) loads the current version, consumes the drift
reasons, and re-analyzes **only what changed**: completed entries are moved to
an honored/landed presentation (their wave records the completion via the
refreshed snapshot), newly created follow-up tasks are evaluated for
membership, invalidated premises re-open the affected wave's reasoning.

**Where an invalidated premise is kept.** The new version has no `drift_reasons`, so
the refresh states what is true now, and what shows it, in the first of these that
the new version still has:

1. the wave or entry text that relied on the premise;
2. the task's exclusion `reason` (`--deep` only);
3. `narrative.overview`.

The confirmation summary lists it too. At `--deep` the corrected premise gets no
observation of its own; a risk that remains, affects the order and has evidence still
gets one.

The loaded trail can also hold a `premise_invalidated` record from an earlier
version. The drift check never reports these records, so the refresh lists each one
and checks it against the live files:

- when the premise is still false, the refresh keeps it as above;
- when the premise is true again, only the summary says so;
- when the refresh cannot tell, it keeps the record's claim in the same place, as an
  open question that it could not confirm.

**Placement is the exception to "only what changed".** Every member that is not
landed or in progress has its place re-checked against §7, with its live priority,
whether or not it has a drift reason. Priority is outside the digest, so a priority
change alone never makes a trail stale; the user reaches this re-check through
"Refresh anyway". Text that states a changed placement is rewritten with it. Two
entry `caveats` carry decisions from one version to the next, copied verbatim while they apply:
`Placed by user (<date>): …` keeps a placement the user asked for or a move they
declined (the line is removed when a hard dependency ends the placement, so it cannot
come back later), and `Priority changed (<date>): <old> -> <new>` keeps the evidence that a
follow-up's level was changed on purpose, which the next refresh could no longer see
by comparing levels. The confirmation states how many follow-ups move to side work.

Follow-up membership is not left to the scan alone **at `--deep`**: for every
member that landed since the loaded version the skill also sweeps both
post-landing relations by hand — the member's own `risk_mitigation_tasks`
(outgoing) and any active task whose `verifies` names it (incoming, so
unreachable by re-reading the member). That backstop covers what §8.2's scan
deliberately skips: a follow-up that is itself already archived, or one in an
unscoped project. **A lite refresh skips the hand sweep** (the gatherer's own
reporting of both edges still applies) — it is one of the two costs the lite
contract removes.
The result is a new artifact version after user confirmation — never an
in-place mutation — so `ait artifact versions` is the trail's history and
"compare versions" (J7) is a projection diff of two immutable blobs.

**Refresh depth, and the downgrade it can perform.** Refresh follows the same
default as create: absence of a flag means lite. Refreshing a deep trail
without `--deep` therefore writes a lite version, discarding its
`observations`, `relations`, `exclusions`, per-entry `evidence_refs` and all
but one `evidence` record. Because that is the *flag-free* path, the skill's
confirmation enumerates every discarded dimension with its count and names the
recovery route (`ait artifact versions` / `get --version sha256:<hash>`) before
the write — the prior version is immutable and stays retrievable, so the
downgrade is recoverable, but it must be consented to rather than discovered.
A loaded trail carrying no `rendering_hints.depth` is treated as deep for that
warning: an absent marker means the document predates the marker, not that it
is already lite.

**Concurrency.** The artifact CLI has **no public compare-and-swap**: updates
are serialized by the global attach lock, but a stale-base refresh (two
sessions refreshing the same trail from different read states) would
last-write-win. v1 accepts this with a guard: the refresh flow re-reads the
manifest's `current` immediately before writing and warns if it moved since
analysis started (lost-update window shrinks to seconds; all versions remain
recoverable). A real `update --expect-current sha256:<hash>` CLI extension does
not exist — see the compare-and-swap limitation in §14.

## 9. Board integration — the By-Trail view

A dedicated By-Trail view ships as its own base filter (the overlay-only
alternative is recorded in §13-A5). Views are branches of `refresh_board()` keyed
off the `base_filter` radio (`all|locked|free|inflight|bytopic|bytrail`), with
widget models `TopicColumn`/`InFlightColumn`/`TrailColumn` and footer gating via
`check_action()`.

**9.1 Structure.** The `base_filter` value `bytrail`, bound to `z` in the shortcut
manifest:

- **Trail selection**: entering the view with no active trail (or pressing the
  selection key) opens a modal listing discovered trails — title, owner task,
  scope kind, freshness badge, last updated. Selection is remembered for the
  session; **exactly one trail is active at a time** (a task referenced by
  several trails shows the active trail's wave/order only).
- **Waves as columns**: each wave renders as a column (modeled on
  `TopicColumn`: a non-reorderable `VerticalScroll` + `ColumnHeader`), header
  `W<ordinal> · <title>` with the wave's narrative available in the detail
  modal. Entries render as ordinary `TaskCard`s in `position` order with
  badges: classification glyph, confidence, and completion strike-through when
  the live task is Done/archived (live state read from the loaded task set,
  drift check on entry to the view).
- **Summary pane** (bottom, always visible in this view): a fixed six-row,
  scrollable pane carrying the trail's free-form summary — `narrative.overview`
  when present, otherwise the required `narrative.recommendation_summary`. `v`
  expands it into a modal. It is a normal flow child, never docked (see the
  same-edge collision note in §11), and it hides when the summary is empty or
  the view is left. The trail's depth (`rendering_hints.depth`) is stated on the
  banner when the artifact records one, so a lite trail is never mistaken for a
  deep one; an absent hint renders nothing rather than defaulting.
- **Detail modal** (`enter`): an **entry-first projection**, not a dump of the
  document. In order: the focused entry (classification, confidence, rationale,
  expected outcome, why-order-matters, caveats); its wave
  (purpose/why-now/consequence-of-delay); the drift affecting it; the trail
  narrative; the observations affecting it; the evidence backing everything
  shown; exclusions. It closes with an always-rendered `Trail totals:` line and
  a mode line, so an absent section and a failed render never look alike.
  `a` reveals what was withheld and toggles back.

  **Only material owned by another entry is ever withheld. Unowned trail-level
  facts stay on every card** — a trail-level drift reason (`task_ref` `-`), a
  reason naming a non-member (`new_related_task`), an observation affecting no
  member, and an evidence record nothing cites. Those have no owning card, so
  withholding them would make them reachable from *nowhere* in the default view
  rather than merely repeating them. Displayed evidence is the union of the
  entry's own `evidence_refs` and those of every displayed observation: an
  observation's claim rendered without its supporting record is an unsupported
  claim in an evidence-backed artifact. Uncited records are always shown, which
  is what makes a lite trail — whose single gatherer record is cited by nobody —
  read as complete rather than scoped.

  This projection exists because rendering the whole document per card made two
  cards ~95% identical (19 observations, 56 evidence lines on the live
  gate-framework trail) and pushed the distinguishing part off the top.
- **Non-board entries**: archived/missing/cross-repo member tasks render as
  read-only ghost cards (no move actions).

**9.2 State matrix.**

| State | Rendering |
|---|---|
| No trails exist | Empty-state hint: create via task/topic action or `/aitask-trail` |
| Trail current | Normal wave columns |
| Trail stale | Header badge `⚠ stale: <n> reasons`; the detail modal lists the focused entry's reasons plus the unowned trail-level ones, with reasons owned by other entries counted and revealed by `a`; `r` offers refresh |
| Owner archived | Trail remains selectable (frontmatter scan includes archived); badge notes archived owner |
| Missing blob / corrupt manifest | Error card in place of waves; read path fails closed, offers `versions` fallback |
| Member task deleted/folded | Ghost card + drift reason; refresh re-evaluates membership |
| Multiple trails referencing focused task | Selection modal indicates "also in: <other trails>" |
| Singleton/Ungrouped topics | Irrelevant to trails (membership is explicit, not lane-derived) |

**9.3 Launch seams.** Trail creation/refresh from the board reuses the
existing agent-launch pattern (`resolve_dry_run_command(Path("."), "trail",
<args>)` → `AgentCommandScreen(..., operation="trail", operation_args=[...],
skill_name="trail", default_window_name="agent-trail-<id>")`), exactly as
Pick/Work-Report do. Contextual entry points:

- Task card → "Create/refresh trail" → `/aitask-trail <task_id>` (J2).
- By-Topic lane header → same action with the lane's root (J3).
- By-Trail view → `r` → `/aitask-trail --refresh <handle>` (J5).

Read-only parts of the flow (view, detail, compare, drift check) run inside
the board process; **every artifact write happens in the launched agent skill
after its own confirmation** — the board itself never writes trail content.

**9.4 Move-to-column commands (the passive report bridge).** In the By-Trail
view (user decision):

- `m` — move the focused entry's task to a chosen board column.
- `M` — move the focused wave's tasks (in `position` order) to a chosen column.

Both reuse the existing mutators (`TaskManager.move_task_to_column` for a
single task, `move_tasks_to_column` for a wave — both append past the
destination column's maximum index, preserving input order in one pass with no
follow-up renumber), so a wave moved into an empty column lands in wave order. This is an explicit, user-invoked
board mutation with the same semantics as a hand move — the trail artifact is
not consulted by anything downstream and records nothing about the move.
Cross-repo/archived entries are excluded (ghost cards).

## 10. Manager-report integration (t1162) — passive contract

**Decision: passive integration only** (user decision). The bridge is the
board column, not an API:

1. The user moves selected tasks or whole waves into a column from the
   By-Trail view (§9.4).
2. The t1162 Work Report flow reads that column exactly as designed — its
   gatherer's exact-membership + `boardidx`-ordering guarantee, ephemeral
   output, `--columns/--tasks` launch contract, and its `check_action`
   visibility rules are all untouched. No shared code, no new flags, no
   coupling to its in-flight children.

Consequences, stated explicitly:

- A report never gains or reorders tasks because a trail exists; trail
  influence reaches a report only through user-performed column moves the
  user can see on the board before launching the report.
- Trails remain durable artifacts; reports remain ephemeral drafts. Neither
  implies the other.
- There is no explicit "report from trail" mode. Were one ever added, it would
  have to be a separate user-selected mode naming the trail as its
  membership/order source, leaving column mode byte-identical. The passive
  bridge covers the practiced workflow without it.
- Coordination note (historical): the only surface shared with t1162 is the
  board binding/action region — both add bindings and `check_action` gates — so
  the By-Trail work was sequenced after t1162's board child rather than run
  alongside it.

## 11. Lifecycle and concurrency analysis

| Event | Behavior (grounded in shipped substrate) |
|---|---|
| Create | `ait artifact create <owner> trail.json --kind implementation_trail --handle art:trail-<slug>` under the attach lock; frontmatter gains the stable `artifacts:` entry; `HANDLE:` line parsed by the skill. Handle collision → error, pick a new slug. |
| Refresh | `ait artifact update <handle> trail.json`; append-only version, `current` repoints; same-bytes no-op. Stale-base guard per §8.3. |
| Inspect / compare | `get` (current) / `get --version` / `versions`; read-only, lock-free safe (writes are atomic). |
| Owner folded | The `artifacts:` entry (handle) transfers to the fold primary automatically — the trail survives with a new owner. |
| Owner archived | Archival never decrefs artifacts; the trail stays resolvable and the board's frontmatter scan includes archived tasks. Expect staleness. |
| Owner hard delete | The delete guard refuses while the task still lists the artifact — the user must `ait artifact rm` (or the flow must transfer the handle) first. The board delete flow surfaces this instead of failing opaquely. |
| `ait artifact rm` | Manifest deleted, orphan blobs swept unless referenced elsewhere; recoverable from data-branch git history. |
| Member task archived/deleted/folded | Nothing happens to the artifact (membership is content, not reference). The change surfaces as drift (§8.2) and is resolved by refresh. |
| Missing blob / corrupt manifest | Manifest schema is validated on every load; reads fail closed. Board shows the error state (§9.2); older versions may still resolve via `get --version`. |
| Concurrent create (same slug) | Second create fails on handle collision (attach-lock serialized). |
| Concurrent refresh | Serialized by the attach lock; stale-base last-write-wins bounded by the §8.3 pre-write re-read guard; all versions retained. CAS extension deferred (conditional). |
| Cross-repo members | Task *references* work (notation + resolver); the artifact itself is not cross-repo addressable (no project-qualified handles in the substrate) — a trail is owned and stored in one project. Documented limit. |

## 12. Security and failure model

- **Bounded reads**: the gatherer reads task/plan frontmatter and named files
  under the repo's task directories only; it never shells out per candidate.
- **Validation**: trail JSON is validated against the schema before every
  write and after every read; unknown root keys, bad refs, or ordinal
  violations fail closed (no partial render, no partial write).
- **Path/handle validation**: handles must match the substrate regex; task
  refs must match the cross-repo notation; file paths in evidence are
  locators, never opened by renderers.
- **No secrets**: evidence records are identifiers + summaries; command
  outputs are summarized, not embedded.
- **Atomicity**: all writes go through the artifact CLI's transactional path
  (temp file + rename, path-scoped commit, rollback on failure); the skill
  never edits manifests or blobs directly.
- **Confirmation**: every artifact write and every task-metadata mutation
  (column moves) is explicit and user-visible before it happens; analysis and
  rendering are read-only.

## 13. Alternatives considered and decisions

**A. Decided (D = user decision in the t1210 design session):**

| # | Decision | Alternatives rejected — why |
|---|---|---|
| A1 (D) | Name: **Implementation Trail** | "Roadmap" (umbrella-task/product connotations), "Execution plan" (collides with aiplan), "Priority waves" (names the structure, not the capability) |
| A2 (D) | **JSON canonical + narrative-first schema**, deterministic renderings | Structured Markdown + parser (validation fragility, prose/structure drift); paired JSON+MD artifacts (two sources of truth) |
| A3 (D) | Explicit owner task for cross-topic/ad-hoc | Auto-picked owner (surprising lifecycle coupling); unowned artifacts (unsupported by substrate) |
| A4 | No implicit planning-container tasks | Container-per-trail adds board clutter without lifecycle benefit; revisit only if ownerless trails become a real need |
| A5 (D) | **Dedicated By-Trail view in v1** | Overlay-badges-in-By-Topic first (weaker wave visibility; the wave structure *is* the product); detail-modal-only (no in-context ordering at all) |
| A6 (D) | Many trails per task; **one active trail** in the UI | Unique membership (forbids legitimate overlap — see the release-hardening fixture); showing all trails' badges at once (unreadable, ambiguous ordering) |
| A7 (D) | Read-only analysis; single confirmed write; column moves are explicit user commands | Analysis auto-writing artifacts (removes review); analysis mutating depends/priority (advisory would impersonate the DAG) |
| A8 (D) | **Passive t1162 bridge via column moves** | Report enrichment mode (couples to in-flight t1162 internals); trail-driven report membership (violates exact-membership contract) |
| A9 (D) | Input digest + named drift reasons + targeted refresh subskill | TTL staleness (noisy both directions); manual-only (defeats the dynamic-trail requirement); every-board-change invalidation (repaints are not drift) |
| A10 | Duplicating cards across topic lanes — rejected outright | Reintroduces the ambiguity `anchor` exists to prevent; trails project ordering in their own view instead |
| A11 (D) | Follow-up placement is **skill guidance judged on real trails**, with its reason in `rationale` and user decisions in `caveats` | A checker plus a structured "helps" field (shows that a reason was given, not that it is a good one; revisit for failures the guidance cannot fix); ordering by priority alone (a follow-up's level is a creation default) |

**B. Excluded from the shipped scope.** Three of those exclusions are still
observable as behavior and are recorded as current limitations in §14: no
compare-and-swap on artifact writes, no conversion of trail ordering into task
metadata, and refresh proposing follow-ups rather than creating them. The rest —
By-Topic overlay badges, an explicit `--trail` report mode, and project-qualified
cross-repo handles — are covered by A5, §10 and §11 respectively.

## 14. Shipped components

Each design element below names the files that implement it. Coordination note kept
for the record: the board work was sequenced after t1162's board child because both
edit the bindings / `check_action` surface.

- **Trail schema library and validator** — `.aitask-scripts/lib/trail_schema.py`,
  with the runtime schema copy `.aitask-scripts/lib/implementation_trail.schema.json`
  (byte-identical to the `aidocs/` twin, pinned by a test, because `aidocs/` does not
  ship to installed projects). Tests: `tests/test_trail_schema.py`. Validation is
  fail-closed and the canonical normalization is versioned with the schema.
- **Gatherer + digest/drift helper** — `.aitask-scripts/aitask_trail_gather.sh` over
  `.aitask-scripts/lib/trail_gather.py`, with the board seam in
  `.aitask-scripts/lib/topic_semantics.py`. Verbs `snapshot` and `drift`, line-protocol
  output, staged `ERROR:` lines. Tests: `tests/test_trail_gather.py`. Deliberately not
  wired into the `ait` dispatcher — it is a skill helper, not a user command.
- **`/aitask-trail` skill** — `.claude/skills/aitask-trail/SKILL.md.j2` plus the
  per-agent stubs, and the `trail` codeagent operation with its `.defaults` entries in
  seed and live config. Create, refresh and show flows; read-only analysis followed by
  at most one confirmed write.
- **Depth resolver** — `.aitask-scripts/aitask_trail_depth.sh` owns the argument
  grammar (mode × depth), pinned by `tests/test_trail_depth_resolve.sh`.
- **Board By-Trail view** — the `bytrail` base filter, trail discovery, selection and
  detail modals, wave columns, ghost cards and the summary pane. The projection
  model, cards, columns and modals are in `.aitask-scripts/board/board_trail_view.py`;
  the view state, workers, trail actions and the `/aitask-trail` launch in
  `TrailScreenMixin` (`.aitask-scripts/board/board_trail_screen.py`), which the board
  mixes in; the view switch, footer gating (`check_action`) and the `T` target policy
  stay in `.aitask-scripts/board/aitask_board.py`; discovery in
  `.aitask-scripts/lib/trail_discovery.py`. Tests: `tests/test_board_bytrail_view.py`,
  `tests/test_board_trail_view.py`, `tests/test_trail_screen_host_protocol.py`.
- **Move-to-column commands** — `m` (focused entry) and `M` (focused wave) in the
  By-Trail view, over `move_task_to_column` / `move_tasks_to_column`; wave moves
  preserve `position` order and ghost members are excluded. Tests:
  `tests/test_board_move_command.py`.
- **Documentation** — `website/content/docs/workflows/implementation-trails.md`,
  `website/content/docs/skills/aitask-trail.md`, and the By-Trail sections of the
  board reference and how-to pages.

**Current limitations:**

| Limitation | Detail |
|---|---|
| No compare-and-swap on artifact writes | The artifact CLI has no `--expect-current`. Concurrent refreshes of one trail are serialized by the attach lock and bounded by the §8.3 pre-write re-read guard; all versions are retained. |
| Trail ordering is never converted into task metadata | Nothing turns advisory order into `depends`, `priority`, `boardidx` or `anchor`. Acting on a trail means moving cards or editing tasks yourself. |
| Refresh proposes, never creates | A refresh may surface candidate follow-up tasks; creating them stays a user-confirmed action inside the skill session. |

## 15. Wireframes (compact)

By-Trail view (waves as columns; active trail in header):

```
┌ ait board — By-Trail: "Gate framework landing order" (⚠ stale: 2) ─────────┐
│ W1 · Clear conflicts   W2 · Fix baseline   W3 · Prove engine   W4 · Gates  │
│ ┌───────────────────┐ ┌────────────────┐ ┌────────────────┐ ┌───────────┐ │
│ │ ✔ t1147 (landed)  │ │ ◆ t1183       │ │ ● t635_29      │ │ ● t635_33 │ │
│ │   hard prereq     │ │   hard prereq │ │   core · med   │ │   core    │ │
│ └───────────────────┘ │   conf: high  │ │   ⚑ premise    │ │ ● t1181   │ │
│                       └────────────────┘ │     re-checked │ └───────────┘ │
│                                          └────────────────┘               │
├─ summary ─────────────────────────────────────────────────────────────────┤
│ Clear the dirty/in-flight conflicts first so no wave lands on uncommitted ▲│
│ foreign work, then fix the red baseline — proving the engine against a     │
│ failing suite proves nothing. …                                           ▼│
│ [enter] details  [r] refresh  [m] move task  [M] move wave  [s] select     │
│ [v] summary                                                                │
└────────────────────────────────────────────────────────────────────────────┘
```

Trail selection modal:

```
┌ Select trail ───────────────────────────────────────────────┐
│ ▸ Gate framework landing order   owner t635    ⚠ stale (2)  │
│   Shadow review-loop order       owner t1208   ✓ current    │
│   Release hardening (x-topic)    owner t1187   ✓ current    │
│     └ also references: t1187 (Shadow review-loop order)     │
└─────────────────────────────────────────────────────────────┘
```

Detail modal (entry focus — entry-first, document bulk behind `a`):

```
┌ t635_29 — W3 · Prove the orchestrator engine ───────────────────────┐
│ classification: core · confidence: medium                            │
│ Why here: verdict semantics are the contract every wave-4 gate       │
│ implements against. …                                                │
│ Expected: demonstrated engine run with recorded ledger …             │
│ Caveat: premise re-verified against current source.                  │
│                                                                      │
│ Drift affecting this entry (2)                                       │
│ • status_changed aitasks#635_29: Ready -> Implementing               │
│ • input_missing: board scan unavailable  [trail-level]               │
│ … 1 more reason for other entries                                    │
│                                                                      │
│ Trail: Gate framework landing order                                  │
│ problem: … recommendation: … method note: …                          │
│                                                                      │
│ Observation: baseline_risk                                           │
│ statement: The Python suite is red for causes outside the topic. …   │
│ Observation: environment [trail-level]                               │
│ … 1 more observation not affecting this entry                        │
│                                                                      │
│ Evidence                                                             │
│ • ev-premise-check (task_file): premises re-verified …               │
│ • ev-red-suite (test_run): suite red … — cited by obs-red-suite      │
│ … 4 more evidence records                                            │
│                                                                      │
│ Exclusions                                                           │
│ • aitasks#635_31 [non_blocking] consumes rather than gates the core  │
│                                                                      │
│ Trail totals: 4 observations · 3 exclusions · 7 evidence · 3 drift   │
│ Showing what concerns this entry — press a for the full document.    │
└──────────────────────────────────────────────────────────────────────┘
```

Stale banner + refresh confirmation (in the launched skill):

```
Trail "gate-framework-landing" is stale (2 reasons):
  • task_completed: t1147 archived 2026-07-11 — wave 1 partially satisfied
  • new_related_task: t1181 created after generation
Refresh will re-evaluate waves 1 and 4 only. Proceed? [review diff / write v3 / cancel]
```

## 16. Verification traceability (performed for this RFC)

- Artifact claims (§5, §11) walked against `aitask_artifact.sh` verb surface,
  `artifact_manifest.py` schema/locking, and the CLI pinning tests — including
  the no-CAS finding, fold handle transfer, hard-delete guard, and orphan
  sweep behavior.
- Board claims (§9) walked against `refresh_board()`'s per-`base_filter`
  branches, `TopicColumn`/`InFlightColumn` widget models, `check_action`
  gating, `move_task_to_column`/`move_tasks_to_column`, and the
  Pick/Work-Report launch patterns.
- t1162 claims (§10) walked against its plan: gatherer protocol,
  exact-membership/ordering guarantee, ephemeral output, and the `w` binding's
  per-view visibility rules.
- Schema and fixtures validated by `tests/test_implementation_trail_design.py`
  (23 checks, including the cross-topic/multiple-trail and no-anchor pins),
  with a verified failing negative control.
