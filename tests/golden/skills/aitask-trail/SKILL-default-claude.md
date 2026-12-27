---
name: aitask-trail-default
description: Create, refresh, or show an implementation trail — a durable, wave-structured, evidence-backed task-sequencing artifact stored via ait artifact.
---

## Overview

An **implementation trail** records the preferred landing order for a set of
tasks as ordered waves with narrative rationale, observations, and exclusions
(design: `aidocs/implementation_trail_design.md`). The trail is a versioned
JSON artifact owned by a task; this skill derives it (create), updates it
(refresh), or displays it (show). Analysis is read-only; the only write is a
single confirmed `aitask_artifact.sh create`/`update` call.

**Hard invariants (apply to every flow, every path):**

- Never mutate task metadata (`depends`, `priority`, `boardidx`, `anchor`,
  status, labels — nothing). The trail is an advisory projection; converting
  its ordering into real DAG/board changes is a separate user-driven flow
  this skill does not perform.
- At most ONE artifact write per flow, and only after the user explicitly
  confirms the fully rendered proposal. Show performs zero writes.
- **Depth changes how much is analyzed, never whether the write is
  confirmed.** Lite (the default) and `--deep` share every invariant in this
  list, the non-skippable confirmations, the pre-write validation and the
  refresh stale-base guard.
- The trail JSON never contains an `anchor` key anywhere (the validator
  rejects it).
- `./.aitask-scripts/aitask_artifact.sh` is the only write path — never
  touch `artifacts/` manifests or blobs directly.
- Anti-fabrication: no time estimates, no progress claims, no commitments;
  every observation cites evidence; `narrative.method_note` states what was
  NOT verified.
- **Latency rule:** perform no I/O before the first `AskUserQuestion` beyond
  what the opening question itself needs (for a task id, the membership check
  in Step 2a is what that question needs).


## Which trails is a task in / what is next

To answer "which trail is task N in?" or "what is next in this trail?", do
**not** grep trail artifacts and do **not** run this skill's create flow — use
the read-only command:

```bash
./.aitask-scripts/aitask_trail.sh member-of <id> [<id>...]   # IN_TRAIL / NO_TRAIL / UNKNOWN lines
./.aitask-scripts/aitask_trail.sh member-of <id> --format human   # a table with each trail's current title
./.aitask-scripts/aitask_trail.sh next <handle>      # members still to land, in the trail's order
./.aitask-scripts/aitask_trail.sh drift <handle>     # CURRENT, or STALE with the reasons
```

(`ait trail …` is the same command.) What every line means is printed by
`./.aitask-scripts/aitask_trail.sh --help`; read it before interpreting the
lines unless its text is already in your context. `NO_TRAIL:` is the only
"in no trail" answer — an `UNKNOWN:` line means membership could not be
established, never that the task is in no trail.

## Gatherer output contract (PINNED)

All repository state comes from the deterministic gatherer — do not
free-read the board or scan task files to build membership. Both verbs exit
0 for every validation outcome (including `ERROR:` lines), 2 on usage, 3 on
infrastructure failure. `ERROR:` outputs are emitted alone (no partial
snapshot/verdict): surface the error to the user and stop the flow — the one
exception is the create flow's owner recovery (Step 2b).

`./.aitask-scripts/aitask_trail_gather.sh snapshot --scope task|topic|multi_topic [--owner <id> | --no-owner] [--allow-archived-owner] <ids...>`:

```
SCOPE:<kind>|<topics csv>
OWNER:<ref | none>
MEMBER:<ref>|<status>|<priority>|<effort>|<boardcol>|<labels csv>|<followup_kind>|<path>
MEMBER_EXT:<ref>|<created_at>|<anchor>|<verifies csv>|<risk_code_health>|<risk_goal_achievement>
INPUT:task_file|<exists>|<status>|<depends csv>|<gates csv>|<ref>
INPUT:plan_file|<exists>|<content_hash>|<ref>
DIGEST:<hex>
ERROR:<kind>:<id>
```

**Owner rule.** The owner candidate is `--owner`, else the single scope id,
else none (`OWNER:none`). The same rule validates both, and a failure is an
`ERROR:` line naming the candidate: another repository's task →
`foreign_owner` (a trail is owned by a task in this repository); a task only
in the archive → `archived_owner` (a new trail must attach to a live task);
an archive that could not be read → `owner_unverifiable`; no such task →
`unknown_task`. `--allow-archived-owner` accepts an archive-only owner and is
for the refresh flow (Step 3) only. `--no-owner` skips the owner and prints
`OWNER:none` with the full membership; it is only for the owner-recovery
candidate run (Step 2b). The owner is not a digest input.

Adding `--with-inflight` emits four further prefixes:

```
INFLIGHT_SOURCE:<gate|lock|tracked>|<ok|degraded|unavailable|not_consulted>|<age_seconds|->|<reason|->
INFLIGHT:<ref>|<gate|lock|both>|<PLAN|IMPLEMENT|POSTIMPL|->|<archive_status>
INFLIGHT_PATH:<ref>|<tracked|planned_new|phantom|malformed|no_tokens|unreadable|no_plan|unclassified|task_declared>|<path|->
INFLIGHT_SCAN:<n_tasks>|<corpus_status>|<source_status>
```

**All five new prefixes are digest-excluded**, but they differ in
availability: `MEMBER_EXT:` is always emitted, while the four `INFLIGHT*`
lines appear **only** under `--with-inflight`. The compatibility guarantee
is therefore *digest* identity, **not** whole-output identity — a default
snapshot is not byte-identical to one from before these lines existed, but
its `DIGEST:` is, so every stored trail stays comparable.

`INFLIGHT:`'s fourth field is the **archive status**, republished from the
producer: `NO_GATES` / `ALL_PASS` / `BLOCKED:<csv>`, plus `unknown` for a
lock-only task. It is *not* a gate state, and the `unknown` sentinel is
part of the enum.

`task_declared` in `INFLIGHT_PATH:` is a **provenance marker**, not a path
class and not a sentinel: `INFLIGHT_PATH:<ref>|task_declared|-` precedes the
classified records of an in-flight task that has **no plan** but whose
description names paths (read up to its first `## Inbox` / `## Gate Runs`). A
description that names nothing still yields `no_plan`. A marked surface is
description-derived — coarser than a plan's — so the parallel-admission checker
reports overlaps with it but never grades them a conflict, and `corpus_status`
still counts the task among the plan-less ones.

`INFLIGHT_SOURCE:tracked` reports the **classification evidence**
(`git ls-files`) and is **always emitted** — with `not_consulted` when
there was no in-flight task to classify, because absence is never the
signal in this contract. When it is `unavailable`, every task gets an
`unclassified` sentinel and `corpus_status` is `unclassifiable`.
Never synthesise a classification from absent git evidence:
every path would read `phantom`, and the result would look both
complete and healthy while resting on nothing.

`source_status` covers **only the two enumeration probes** (`gate`,
`lock`) — the ones answering *which tasks are in flight*. It says
nothing about `tracked`, which answers a different question, so
`both_enumeration_ok` can accompany a failed `tracked` source. Read the
two axes separately; never take `source_status` alone as a clean bill of
health.

**A healthy probe is not a complete one.** `source_status`
(`both_enumeration_ok` / `one_enumeration_ok` / `no_enumeration`) reports **only which
probes ran cleanly**. The gated source requires a `## Gate Runs` ledger and
the lock source tracks locks rather than execution, so neither — nor their
union — enumerates every running task. Never read `both_enumeration_ok` as
"nothing else is in flight".

**Path evidence covers only `.sh .py .md .yaml .yml .json .toml`.** A plan
written in any other language contributes no paths, and its absence of
overlap is **not** evidence of safety; that case is reported on the
`corpus_status` axis (`no_extractable_paths`), which is independent of
probe health. `corpus_status` also carries `unread_io` (plans exist, none
readable), `no_plans`, `not_scanned` (**no task enumerated at all**),
`unclassifiable` (**tasks enumerated, but the git evidence to classify
them was unavailable**) and `truncated` (a budget expired).
`not_scanned` and `unclassifiable` are opposites and must never be
conflated: `not_scanned` means there is no in-flight work at all, while
`unclassifiable` means there IS and its surface is unknown.
Evaluate the field as reported, never inferred from the absence of
`INFLIGHT_PATH:` lines.

`INFLIGHT_SOURCE:`'s age is **integer seconds** since this clone last
updated the ref, or `-` when it cannot be established (`no_reflog`,
`clock_skew`).
An unknown age is never rendered as `0` — `-` is the only sentinel.

`<reason>` is a **closed vocabulary**. It is `-` when the source is
`ok`; otherwise exactly one of:

| reason | source | meaning |
|---|---|---|
| `no_local_ref` | lock | no cached `origin/aitask-locks` — this clone has never fetched it |
| `unreadable_tree` | lock | the ref resolves but its tree could not be listed |
| `no_reflog` | lock | no reflog entry, so the cache age cannot be established |
| `clock_skew` | lock | the ref's recorded update time is in the future |
| `timeout` | gate, lock, tracked | the probe exceeded its budget |
| `scan_error` | gate, tracked | the probe ran and failed |
| `no_tasks` | tracked | no in-flight task, so classification was `not_consulted` |

Branch on these, not on the status alone: `no_local_ref` is a
never-fetched clone while `timeout` is a transient operator problem, and
`--lock-freshness` depends on telling them apart.

**`planned_new` means "a plausibly-createable location", not "confirmed new
work".** A file that MOVED away lands there too, and a genuine planned
top-level file classifies `phantom` rather than `planned_new`.

`./.aitask-scripts/aitask_trail_gather.sh drift --trail <path-or-art:handle>`:

```
CURRENT | STALE
DRIFT:<code>|<task_ref or ->|<detail>
DIGEST:<hex>
ERROR:<kind>:<id>
```

Split on `|` with maxsplit = field-count − 1 (the free-ish field is last).
Refs are canonical `<project>#<id>` — copy them into the trail JSON EXACTLY
as emitted, never re-spell (digest provenance depends on it). The helper
never emits `premise_invalidated`: a disproved premise is something YOU find
during refresh, and Step 3.3 says where it goes.

## Workflow

### Step 0: Parse Arguments

**Do not apply the grammar below by hand — run the resolver.** Forward this
invocation's arguments verbatim:

```bash
./.aitask-scripts/aitask_trail_depth.sh resolve -- <the invocation's arguments>
```

Parse its stdout (`MODE:`, `DEPTH:`, optional `HANDLE:` / `TOPICS:` /
`TARGET:` / `NOTE:`) and use those values for the rest of the run. Exit 1 with
a single `ERROR:<kind>` line is a grammar violation — surface it verbatim and
stop; exit 2 is a usage error in your own call.

**`ERROR:not_a_task_id:<token>`** — a bare token that is neither a trail handle
nor a task id. It is never a create target. When the token is `show` or
`refresh` (the dash-less spelling of a mode), ask for the trail handle
(`AskUserQuestion`, free text; in a headless session report the error and stop
instead), then re-run the resolver with `--show <handle>` or
`--refresh <handle>` **replacing** the token and the original depth flags kept,
and use that run's values. Any other token: report the error and stop.

**`MODE:ambiguous_handle` is not a runnable mode — it comes back with
`DEPTH:unresolved`.** A bare `trail-*` token was given, so ask show-or-refresh
(as described below), and then **re-run the resolver** on a rewritten argument
list: **replace** the bare handle token with `--show <handle>` or
`--refresh <handle>`, and preserve the original depth flags. Nothing else
carries over — the bare token is *consumed* by the rewrite, not kept alongside
it:

```bash
./.aitask-scripts/aitask_trail_depth.sh resolve -- --show <handle> <original depth flags>
# or
./.aitask-scripts/aitask_trail_depth.sh resolve -- --refresh <handle> <original depth flags>
```

So `trail-x --deep` becomes `--show trail-x --deep`, **not**
`--show trail-x trail-x --deep` — that would keep the bare token as a second
mode selector and the resolver rejects it with
`ERROR:conflicting_modes:--show,trail-x`.

Use the **second** run's `MODE:` / `DEPTH:` / `NOTE:` for the rest of the flow.
Do not carry the first run's values forward: the first call could not know
whether depth applies, and reusing it is how a supplied `--deep` reaches a
`--show` the user only chose afterwards — the case the re-resolve exists to
prevent. The resolver withholds a usable depth here so this cannot be skipped
by accident.

**`DEPTH:` is the AUTHORING depth for this run** — on create and refresh,
write it into `rendering_hints.depth` and pass the same value to
`--expect-depth` at pre-write validation. Do not re-derive it, and do not
substitute your own reading of the arguments: deciding the depth yourself and
then asserting that same decision is a claim with only one source, which is
what the resolver exists to remove.

On `MODE:show` the resolver emits **`DEPTH:n/a`** — show authors nothing, so
there is no authoring depth. Report the artifact's **stored**
`rendering_hints.depth` instead (`unrecorded` when it carries none). A
`NOTE:depth_ignored_for_show` line means a depth flag was supplied and
dropped; say so, and never echo it back as the artifact's depth.

The grammar it implements, for reference (the resolver is the authority; this
table documents it and `tests/test_trail_depth_resolve.sh` pins it):

Arguments carry **two independent axes** — the mode, and the depth. Depth is
never a mode, and a mode selector never consumes a depth flag.

**Axis 1 — mode.** Recognize, in order:

- `--refresh <handle>` → **Refresh flow** (Step 3).
- `--show <handle>` → **Show flow** (Step 1).
- `--topics <r1>,<r2>[,...]` → **Create flow** (Step 2) with multi-topic
  scope (the csv are topic root ids).
- A bare task id (`42`, `16_2`, `t42`, or a cross-repo ref like `proj#42`)
  → **Create flow** (Step 2) with single-task entry (J2).
- No arguments → **Create flow** (Step 2), interactive scope selection.

Mode selectors are **mutually exclusive**: a repeated one, or two different
ones (`--refresh X --show Y`), is a usage error — stop and say so.

**Axis 2 — depth.** Recognize anywhere in the argument list, before or after
the mode selector and its operand:

- `--deep` → the full analysis (Step 2c / Step 3 in their entirety).
- `--lite` → the default, stated explicitly.
- Neither → **lite**. **Absence means lite**, for create and refresh alike,
  including the board's `R` refresh key.

Accepted grammar:

| Invocation | Mode | Depth |
|---|---|---|
| `--refresh <handle> --deep` | refresh | deep |
| `--deep --refresh <handle>` | refresh | deep |
| `--refresh <handle>` | refresh | **lite** |
| `<task_id> --deep` / `--deep <task_id>` | create (task) | deep |
| `--topics <csv> --deep` (either order) | create (multi-topic) | deep |
| `--deep` alone | create (interactive scope) | deep |
| no arguments | create (interactive scope) | **lite** |
| `--show <handle>` | show | n/a — reports the **stored** depth |

- A depth flag is **never** consumed as a mode operand: `--refresh --deep`
  with no handle is a usage error, not a refresh of a handle named `--deep`.
- **`--deep` and `--lite` together is an error — stop and say so.** Do not
  silently prefer one and do not prefer the last occurrence: the flag exists
  precisely so the user's intent about cost is explicit, and guessing it
  defeats the purpose.
- **`--show` with a depth flag:** show is strictly read-only and authors
  nothing, so depth does not apply. Do NOT silently ignore it — print a
  one-line note that depth flags do not apply to `--show`, then continue the
  read-only flow and report the artifact's **stored** depth.

Record the resolved depth in the document as `rendering_hints`:
`{"depth": "lite"}` or `{"depth": "deep"}` — **exactly those two lowercase
strings**, on every create and every refresh, at both depths. Any other value
is silently unrecognised by the board's depth label and states nothing.

Auto-detect free text: a token matching `art:trail-*` or `trail-*` is a
handle — ask whether the user wants show or refresh (one question, no other
I/O first). Handles may be given with or without the `art:` prefix;
normalize to `art:<trail-id>`. A depth flag alongside it applies if the user
picks refresh, and falls under the `--show` note above if they pick show.

### Step 1: Show Flow (`--show <handle>`)

`--show` is strictly read-only: zero writes, no confirmation prompts.

1. `./.aitask-scripts/aitask_artifact.sh get <handle> --out <tmpfile>`
   (use a scratch path outside the repo). A failure (missing handle, corrupt
   manifest, missing blob) → surface the error and stop; never auto-heal.
2. Read the JSON and render it human-readable: title, owner, scope kind +
   topics, freshness state + checked_at, then each wave (`ordinal`, title,
   purpose, why_now) with its entries (position, task, classification,
   rationale, confidence, snapshot status), then observations (with
   evidence), exclusions, and document-level narrative/caveats.
3. Run `./.aitask-scripts/aitask_trail_gather.sh drift --trail <handle>`
   and report the live verdict: `CURRENT`, or `STALE` with the named
   `DRIFT:` reasons, or the `ERROR:` outcome verbatim. On `STALE`, suggest
   `/aitask-trail --refresh <handle>`.
4. **Print the run summary** — see **Run summary print** below. Show prints
   **parts 1 and 3 only** (the depth and summary core, then the board pointer);
   part 2, the structural recap, is skipped because step 2 above already
   rendered the whole document in full. Show states the artifact's **stored**
   depth (a document with no `rendering_hints.depth` states "unrecorded", never
   "deep").
5. Stop. Do not offer to write anything from the show flow.

### Step 2: Create Flow

#### 2a: Resolve scope

- **Bare invocation:** `AskUserQuestion` — "What should this trail cover?"
  with options: "A single task (+ its children)" / "A topic" /
  "Multiple topics" / "An ad-hoc set of tasks" (ids collected via the
  question's free-text or a follow-up). No repository I/O before this
  question.
- **`<task_id>` argument (J2):** **first check whether the task is already
  in a trail** — creating a second trail for it is usually the wrong answer:

  ```bash
  ./.aitask-scripts/aitask_trail.sh member-of <id>
  ```

  Decide on these lines. Only when they include at least one `IN_TRAIL:` line,
  fetch the trails' current titles for display, and match each title to its
  `IN_TRAIL:` line **by handle** (the table's TRAIL column):

  ```bash
  ./.aitask-scripts/aitask_trail.sh member-of <id> --format human
  ```

  **A partial scan** (`MEMBERSHIP:…|scan=partial|…`, a trail that did not load)
  keeps the `IN_TRAIL:` lines it found but may have missed others: wherever you
  report or offer the memberships, say that the list may be short.

  Count the **distinct handles** on `IN_TRAIL:` lines:

  - **None (`NO_TRAIL:`)** → continue with the scope question below.
  - **One handle** → `AskUserQuestion`: "t<id> is already in <handle> —
    <title> (wave <N>). What do you want to do?" Options: "Show that trail" /
    "Refresh that trail" / "Create a new trail".
  - **Two or more handles** → first `AskUserQuestion` **which trail**: one
    option per handle (label = handle, description = title and wave) plus
    "Create a new trail"; with more than 3 handles, paginate (3 handles + "More
    trails" per page, then the last page's handles + "Create a new trail").
    Then ask Show / Refresh for the **chosen** handle only. Never pick a handle
    for the user, and never show or refresh before one is selected.
  - **Show / Refresh chosen** → re-run the resolver with the task id
    **replaced** by `--show <handle>` or `--refresh <handle>`, keeping the
    original depth flags, and use the **second** run's `MODE:` / `DEPTH:` /
    `NOTE:` — the same rewrite as for `MODE:ambiguous_handle` in Step 0. Then
    go to Step 1 or Step 3.
  - **`UNKNOWN:` for the task** → say "trail membership of t<id> is unknown:
    <reason>" and continue with the scope question. With `scan=partial` and
    `IN_TRAIL:` lines, branch as above (the partial-scan rule applies).
  - **Create a new trail** → continue with the scope question below.

  Then read that task file only, and `AskUserQuestion` — "Trail for the task
  itself (t<id> + its children), or for its whole topic <topic-root>?"
  Options: "Task only" / "Whole topic". Task only → `--scope task <id>`,
  trail `scope.kind: "task"`. Whole topic → `--scope topic <root>`,
  `scope.kind: "topic"`.
- **`--topics <csv>`:** `--scope multi_topic <r1> <r2> ...`,
  `scope.kind: "multi_topic"`.
- **Ad-hoc selection:** the gatherer has no ad_hoc mode — map it to task
  scope: `--scope task <selected ids...>`. Disclose before gathering: "a
  parent id also pulls its active children into the trail; list child ids
  directly for an exact set". The trail JSON records
  `scope.kind: "ad_hoc"` plus a `scope.selection_note` describing how the
  set was chosen.

#### 2b: Gather

Run the snapshot:

```bash
./.aitask-scripts/aitask_trail_gather.sh snapshot --scope <kind> [--owner <id>] <ids...>
```

- Any `ERROR:` line → report it (e.g. `unknown_task`,
  `cross_repo_topic_unsupported`, `unstable_repository_state`) and stop —
  unless it qualifies for **owner recovery** below.
- Nonzero exit → infrastructure failure; diagnose, do not proceed.
- Parse SCOPE / OWNER / MEMBER / INPUT / DIGEST and keep the raw lines —
  the trail's `generation.inputs` and `input_digest` are copied from them.

**Owner recovery.** The single scope id is the default owner, and it can
fail the owner rule: an archived topic root, a topic root that no longer
exists, or a single task from another repository. A chosen `--owner` can fail
it too. An `ERROR:` run carries no MEMBER lines to choose from, so recover in
this order:

1. **Classify.** Recover only when **every** `ERROR:` line is an owner error
   (`archived_owner`, `foreign_owner`, `owner_unverifiable` or `unknown_task`)
   naming the owner candidate: the `--owner` value, or the single scope id
   when no `--owner` was passed. Anything else stops the flow: a nonzero exit,
   any other error kind, or an `unknown_task` naming a different id.
2. **Candidate run.** Re-run the same scope and ids with `--no-owner` (and
   no `--owner`). If it exits nonzero or prints any `ERROR:` line, stop — the
   scope itself is invalid (for example, a topic with no members). Otherwise
   its MEMBER lines are complete; the candidates are the members whose ref is
   in this repository (members are active by construction). Never analyze or
   write from this run.
3. **Choose.** Go to Owner resolution (J4) below with those candidates.

**Owner resolution (J4):** if the output says `OWNER:none` (multi-topic or
multi-id ad-hoc scope), or owner recovery reached this step, an explicit
owner choice is REQUIRED before any create — the artifact substrate only
supports task-owned handles. Use `AskUserQuestion`: "Which task should own
this trail artifact?" with up to three local candidates as options (free text
via "Other"). With **no** local candidates (e.g. a scope made only of another
repository's tasks), ask for an explicit local task id instead, with options
"Enter a local task id" / "Cancel trail creation". The owner must be a live
(active) task in this repository — never archived, never another
repository's.

Then **re-run the snapshot with `--owner <choice>`** (never with
`--allow-archived-owner`). Continue to 2c only if that run exits 0, prints
no `ERROR:` line, and echoes `OWNER:<this repository>#<choice>`; only this
run's SCOPE / MEMBER / INPUT / DIGEST lines feed the analysis and the trail
document. An owner error naming the choice → say why and ask again; any
other error → stop.

#### 2c: Analyze

**Depth decides how much is analyzed — never whether the write is
confirmed.** Every invariant in the Overview, the non-skippable confirmation
in 2d, the pre-write validation in 2e.3, and the complete-snapshot rules in
the authoring section apply identically at both depths.

**At lite depth (the default), do this and stop:**

- Classify every member (the five values are listed first in the deep contract
  below) and form ordered waves per **Wave placement** — each wave
  with `title` + `purpose`, each entry with `classification`, `confidence`, a
  **complete `snapshot`** (including `followup_kind` whenever the MEMBER
  record reports one) and a short `rationale`.
- Author `narrative.problem_statement`, `recommendation_summary`,
  **`overview`** and `method_note`.
- `evidence` = **exactly** the one gatherer-snapshot record.
- **OMIT `observations`, `relations`, `exclusions` and per-entry
  `evidence_refs` entirely.** Omit means the key is absent — an empty list is
  not omission, and the validator rejects one (`lite_shape`).
- **SKIP**: the evidence-record-per-rationale requirement; the
  belt-and-braces `verifies` / `risk_mitigation_tasks` sweep (Step 3, deep
  only); and propose-and-confirm scope expansion — at lite depth, name
  out-of-scope prerequisite work **in the `overview` prose** instead of
  restarting the analysis over a new snapshot.

Everything from here to the end of 2c is the **deep** contract (`--deep`).

Using ONLY the gathered lines plus targeted reads of the member task/plan
files they name (for rationale, not membership):

- Classify every member: `hard_prerequisite` | `preferred_predecessor` |
  `core` | `coordination_only` | `optional`. Hard `depends` edges (from the
  INPUT depends csv) are facts and constrain ordering topologically;
  advisory preference is layered on top.
- Form ordered waves per **Wave placement** below. Every wave needs `purpose` (and `why_now` /
  `consequence_of_delay` where meaningful); every entry needs `rationale`
  (motivation, not a title restatement) and `confidence`. The trail must
  never be a bare ranked list — a proposal without wave narrative and
  per-entry rationale is incomplete; do not present it.
- Record tasks deliberately left out as `exclusions` with a `reason_code`
  and reason.
- Record discovered risks (red baselines, in-flight conflicts, stale
  premises, shared-surface collisions, external dependencies) as
  `observations` — each MUST cite `evidence_refs` into the `evidence`
  array. No evidence, no observation.
- **Scope expansion is propose-and-confirm, never silent:** if the analysis
  finds prerequisite or blocking work outside the gathered scope, ask —
  "Include as an observation only" / "Expand the scope to include it" /
  "Ignore". Expansion re-runs Step 2b and the analysis restarts over the
  new snapshot. The executable re-gather depends on what was added:
  - Adding another TOPIC → `--scope multi_topic <all roots...>`; the trail
    records `scope.kind: "multi_topic"`.
  - Adding individual TASKS to a task/topic trail → the gatherer cannot mix
    scopes, so switch to `--scope task <all member ids...>` (previous
    members + the new ids) and record `scope.kind: "ad_hoc"` with a
    `selection_note` naming the original scope and the expansion ("widened
    from topic <root> with tN, tM"). Membership is then pinned by
    `generation.inputs`, which is exactly what refresh replays (Step 3.3)
    — an approved expansion member can never silently vanish on refresh.

#### 2d: Review and confirm

Render the FULL proposed trail in your reply: every wave with purpose and
entries (classification, rationale, confidence), observations with their
evidence, exclusions, and the document narrative
(problem_statement, recommendation_summary, overview, method_note). At lite
depth there are no observations or exclusions to render — the waves, entries
and narrative are the whole proposal.

Then state the **placement summary**: how many follow-ups are in side work, and
each follow-up placed before new work with its reason in one line, so the user
can object to a placement.

**⚠️ NON-SKIPPABLE — the write below requires this explicit confirmation;
no profile, auto mode, or prior instruction bypasses it.**

`AskUserQuestion` — "Create this trail as a versioned artifact?" In the same
question text, add "<n> of <m> follow-ups are in side work." Options:
"Create it" / "Revise the analysis" (ask what to change, update, re-present
this step; record a placement the user asks for as a `Placed by user` caveat,
see **Wave placement**) / "Discard" (stop; nothing was written).

#### 2e: Slug and single write

1. Propose a slug: `trail-<short-kebab-name>` derived from the owner/topic
   (must match `^trail-[a-z0-9][a-z0-9_-]{2,63}$`); let the user override
   via the question's free text. Handle = `art:<trail_id>`; `trail_id` in
   the JSON mirrors the handle minus `art:`.
2. Author the trail JSON with the Write tool at a scratch path per **Trail
   JSON authoring rules** below.
3. **Pre-write validation (mandatory) — two commands, both required.**

   First, **assert the depth this run actually resolved in Step 0** (not the
   one you believe you wrote):

   ```bash
   ./.aitask-scripts/aitask_trail_depth.sh validate <tmpfile> \
     --expect-depth lite|deep
   ```

   Pass the depth from Step 0's argument parsing. Exit 0 and `VALID:<trail_id>`
   → proceed. Exit 1 → one `INVALID:<path>|<rule>|<message>` line per problem;
   fix the file and re-run. Two rules matter here:
   - `depth_marker` — the document does not record the depth this run
     authored. Write `rendering_hints.depth` accordingly.
   - `lite_shape` — a lite run kept a section the lite contract omits.

   **This flag is not optional and not a formality.** `rendering_hints.depth`
   is authored by you, so a rule that only reads the marker is one you can
   silently opt out of by omitting it — a lite run that forgets the marker
   would keep every heavy section and still validate. `--expect-depth` is the
   run asserting its own mode from the parsed arguments, which is the only
   side of this the document cannot restate.

   Then run the drift/digest check:

   ```bash
   ./.aitask-scripts/aitask_trail_gather.sh drift --trail <tmpfile>
   ```

   and branch on the first stdout token:
   - `CURRENT` → the JSON is schema-valid and its digest matches live
     state; proceed.
   - `ERROR:invalid_trail:<n>` → you authored invalid JSON; read the
     `INVALID:` details on stderr, fix the file, re-validate.
   - `STALE` → the repository changed under the analysis; inform the user,
     re-run Step 2b (fresh snapshot) and update the affected parts before
     re-presenting Step 2d.
   - Any other `ERROR:` → surface and stop.
4. The single write (owner id = the local task id from the `OWNER:` ref,
   e.g. `aitasks#1210_3` → `1210_3`). Stripping is safe only here: the
   owner rule guarantees a create-time `OWNER:` names a live task in this
   repository. Never strip another repository's prefix into a bare id:

   ```bash
   ./.aitask-scripts/aitask_artifact.sh create <owner_id> <tmpfile> \
     --kind implementation_trail --handle art:<trail_id> --name "<title>"
   ```

   Parse the `HANDLE:<handle>` stdout line and report it to the user
   (`ait artifact ls <owner_id>` now lists it). If the command fails with
   "handle … already exists", the slug is taken: re-prompt for a new slug
   (step 1 above) and retry — never overwrite an existing trail from the
   create flow. If it fails because a path "has uncommitted changes", tell
   the user to commit or revert **the path the error names** (the message
   also prints the commit command), then retry. Usually that is the owner
   task's file — creating a trail writes it, so `ait artifact create`
   refuses while it has uncommitted changes — but create also checks the
   trail's manifest, so the error can name that instead. Refreshing a trail
   only rewrites the manifest, so the refresh flow (Step 3) is unaffected by
   uncommitted owner-task edits; a dirty manifest still blocks it. Any other
   failure → surface and stop.

5. **Print the run summary** after the `HANDLE:` line — see **Run summary
   print** below, **all three parts**. This is what removes the board
   round-trip from the loop.

### Step 3: Refresh Flow (`--refresh <handle>`)

1. **Load the current version and record the base:**

   ```bash
   ./.aitask-scripts/aitask_artifact.sh get <handle> --out <tmpfile>
   ./.aitask-scripts/aitask_artifact.sh versions <handle>
   ```

   Remember the `* sha256:<hash>` line (the current version) as
   `<base_version>`. A `get`/`versions` failure → surface and stop.

2. **Drift check:** `./.aitask-scripts/aitask_trail_gather.sh drift
   --trail <handle>`. Branch:
   - `ERROR:*` → surface verbatim (e.g. `undriftable_input`,
     `unresolved_project`, `invalid_trail`) and stop — never refresh over
     state that could not be honestly compared.
   - `CURRENT` → tell the user the trail matches live state.
     `AskUserQuestion`: "Refresh anyway? This also re-checks the wave order and
     changed priorities." — "Yes, re-analyze" (you judged something the digest
     cannot see, e.g. an invalidated premise, or the order needs a re-check) /
     "No, exit" (stop; nothing written). The placement rule alone never makes a
     trail stale.
   - `STALE` → list the named `DRIFT:` reasons; continue.

   In both the `CURRENT` and the `STALE` case, first list every
   `premise_invalidated` record in the loaded trail's `freshness.drift_reasons`.
   The drift command recomputes its reasons and never reports these stored ones.

3. **Targeted re-analysis (what changed, plus every placement):** re-run the snapshot for
   the stored scope to get fresh records and digest. The re-snapshot MUST
   preserve the loaded trail's membership and ownership:
   - **Always pass `--owner <owner> --allow-archived-owner`**, where
     `<owner>` is the loaded trail's `owner` field verbatim — the full
     `<project>#<id>` ref, e.g. `--owner aitasks#1210`. Never strip the
     prefix: a stripped owner from another repository silently names an
     unrelated local task. The gatherer re-validates the owner and echoes
     `OWNER:<ref>`, and a multi-topic or multi-id re-snapshot never falls to
     `OWNER:none`. A trail outlives its owner (a topic root is usually
     archived before its topic finishes), which is what
     `--allow-archived-owner` accepts. Any owner `ERROR:` stops the refresh
     — refresh never re-opens ownership, so there is no owner recovery
     here. `foreign_owner` means the stored owner is another repository's
     task (a trail written before owners were checked): tell the user the
     trail's owner is invalid and that it must be recreated under a local
     owner. The new version's `owner` field is copied unchanged from the
     loaded trail.
   - Id list by `scope.kind`: `task` and `ad_hoc` → the stored
     `generation.inputs` task_file refs with `--scope task` — the complete
     recorded member set, NEVER just the initiating task (create-time
     scope expansion may have widened membership beyond it);
     `topic`/`multi_topic` → the `scope.topics` roots with
     `--scope topic` / `--scope multi_topic` (topic membership is
     recomputed live, so new topic members join).
   Then:
   - Entries whose tasks completed/archived move to a landed presentation
     (refreshed snapshot records the completion); their waves' narrative is
     updated, not rewritten.
   - New related tasks (from `new_related_task` reasons) are evaluated for
     membership — adding one that widens the scope is propose-and-confirm,
     as in Step 2c.
   - **Belt-and-braces follow-up sweep — `--deep` only.** Skip this entire
     sweep at lite depth (the default); it is one of the two costs the lite
     contract exists to remove. For every member that completed or
     was archived since the loaded version, run BOTH halves — the two
     post-landing relations point in opposite directions, so one re-read
     cannot find both:
     - *Outgoing* (`risk_mitigation_tasks`) — read that member's own task
       file (active tree or `aitasks/archived/`) and take the ids its
       `risk_mitigation_tasks:` list names.
     - *Incoming* (`verifies`) — the member does NOT record who verifies it,
       so re-reading the member can never surface this edge. Look on the
       other side, with an over-inclusive prefilter confirmed by reading:
       ```bash
       { grep -rl --include='t*.md' '^verifies:' aitasks || [ "$?" = 1 ]; } |
         { rc=0
           while IFS= read -r f; do
             grep_rc=0
             grep -q -- '<member bare id>' "$f" || grep_rc=$?
             case "$grep_rc" in
               0) printf '%s\n' "$f" ;;                            # candidate
               1) ;;                                  # no match: expected, ok
               *) printf 'sweep: cannot read %s\n' "$f" >&2; rc=2 ;;
             esac
           done
           exit "$rc"; }
       ```
       A nonzero exit means the sweep is INCOMPLETE — re-run it before
       trusting the candidate list, and never treat that run as "no
       candidates found".

       Four exit-status properties, all load-bearing — do not "simplify"
       them back:
       - **No `xargs -r`.** BSD/macOS `xargs` has no `-r` and exits with an
         error, aborting the whole sweep and silently dropping every
         candidate. It also already skips empty input, so the loop is the
         portable form of both behaviours.
       - **`grep`'s no-match exit 1 is normalized to success.** Finding no
         verifier is the common, expected outcome; left as-is it returns 1 and
         (under `pipefail`, or any runner that treats nonzero as failure)
         looks like a broken command and invites a spurious retry.
       - **A per-file read failure propagates.** If a file vanishes or turns
         unreadable between the prefilter and the confirmation scan, that
         candidate is silently omitted — the exact loss this sweep exists to
         prevent. Reporting it on stderr is not enough, because the loop's
         own status would still be 0; `rc=2` plus the trailing `exit "$rc"`
         is what makes the omission visible to the caller.
       - **The confirmation `grep`'s status is captured with `|| grep_rc=$?`,
         never read as a bare `$?` on the next line.** No-match (exit 1) is the
         *common* outcome here, so under `set -e` a bare `grep -q …` aborts the
         loop before the `case` can reach its `1)` arm — the whole classifier
         becomes unreachable and the sweep silently returns nothing. The `||`
         suspends errexit; `build-verification.md` records the same rule for
         command-substitution captures (t1621).
       Then open each hit and keep only those whose `verifies:` list really
       names the member. Confirming by reading is required, not optional:
       the field is spelled `[1039]`, `['1074_2']` and `[t1018_1, t1018_2]`
       in practice, so no single regex decides membership, and the id can
       also occur in body prose.

     Feed whatever survives into the same propose-and-confirm path as the
     `new_related_task` reasons. This does not reopen the PINNED "don't scan
     task files to build membership" rule: the sweep is a bounded lookup of
     two named relations against an already-fixed member list, and nothing it
     finds joins the trail without the user's confirmation. The gatherer
     reports both edges too — this is the backstop for what its scan
     deliberately skips (a follow-up that is itself archived, a target in an
     unscoped project), not a replacement for it.
   - **A premise you can show is no longer true** re-opens ONLY the affected
     wave's reasoning. It is a `premise_invalidated` drift reason that this
     refresh consumes. **State what is true now and what shows it** (the file, task
     or commit) in the new version's text, in the first of these that is still there:
     1. the text that relied on it: the wave's `purpose`, `why_now` or
        `consequence_of_delay`, or the entry's `rationale` or `why_order_matters`;
     2. the task's exclusion `reason` (`--deep` only), when its entry became one;
     3. `narrative.overview`, when the entry or wave is gone, or the premise was
        about something outside the trail.

     Do not write it to `freshness.drift_reasons`: the new version has none.
     At `--deep`, **a corrected premise needs no observation of its own**. A risk
     that remains, affects the order and has evidence still gets one, as in Step 2c.
   - **Settle every stored `premise_invalidated` record** listed in step 2 before
     the new version drops it. Check it against the live files:
     - still disproved: keep it as above;
     - true again: say so in the summary and do not keep it;
     - cannot tell: keep it in the same place, but as an open question. Say what the
       record claimed, that this refresh **could not confirm it**, and why. Do not
       write the claim as a fact, and do not state what is true now.
   - **Re-check the placement of every member that is not landed or in
     progress, with or without a drift reason**, per **Wave placement** below.
     Use the live priorities from the new `MEMBER:` lines, for new work and
     follow-ups alike. A stored wave order is not a reason to keep it.
   - **Rewrite the text whose placement reasoning changed**, also for entries
     without drift: the entry's `rationale` and `why_order_matters`; the
     `title`, `purpose`, `why_now` and `consequence_of_delay` of the waves it left
     and joined; and `narrative.overview`, `recommendation_summary` and `method_note`.
     A follow-up that stays early on an old reason that is not enough gets a real
     one, or it moves.
   - Correct any other statement you find to be no longer true.
   - All other text and membership with no drift reason carries over unchanged,
     except for refreshed `snapshot` fields.

4. **Diff-style summary, then confirm.** Present what changed: waves/
   entries added, retired, re-ordered, reclassified; drift reasons
   consumed; narrative updates. List **each disproved premise** with what shows it
   and where the new version states it, and the outcome of each stored
   `premise_invalidated` record. For placement, state:
   - **how many follow-ups this refresh moves to side work**, zero included: those
     that were not in side work before, new members included. Add how many of the
     trail's open follow-ups are there afterwards;
   - every move with its reason, and the old and new priority where both are
     valid and differ;
   - each follow-up that stays before new work, with its reason in one line;
   - each placement kept because the user chose it.

   **Downgrade preflight — when this run is lite and the loaded trail is
   not.** Refresh defaults to lite, so the flag-free path is the one that
   discards content. Before the confirmation below, enumerate **every**
   dimension being discarded, each with its count from the loaded document:

   - `observations` — N records dropped
   - `relations` — N records dropped
   - `exclusions` — N records dropped
   - `evidence` — N records reduced to 1 (state the number being discarded,
     not just the survivor)
   - per-entry `evidence_refs` — N citations across M entries, all removed

   Then state that the prior version stays recoverable:
   `./.aitask-scripts/aitask_artifact.sh versions <handle>` lists it and
   `get --version sha256:<hash>` retrieves it. The counts and the recovery
   route are what make the confirmation informed consent rather than a
   surprise — a bare "some sections will be dropped" hides the two largest
   losses, which are the evidence records and their citations.

   A loaded trail with **no** `rendering_hints.depth` is treated as deep for
   this preflight: an absent marker means the document predates the hint, not
   that it is already lite.

   Re-run with `--deep` is the way to keep everything; say so.

   **⚠️ NON-SKIPPABLE — the write below requires this explicit
   confirmation; no profile, auto mode, or prior instruction bypasses it.**

   `AskUserQuestion` — "Write this refresh as a new trail version?" In the same
   question text, add "It moves <n> follow-up(s) to side work; <k> of <m> are there
   afterwards."
   Options: "Write new version" / "Revise" (ask what to change, update, re-present
   this step; a move the user declines is recorded as a `Placed by user` caveat,
   see **Wave placement**) / "Discard".

5. **Author + validate the new version:** same authoring rules as create
   (`trail_id` and handle unchanged; fresh `generation` block from the new
   snapshot; `freshness.state: "current"` and no `drift_reasons`: this refresh
   consumed them all, and step 3 put each disproved premise in the text).
   Validate with **both** commands of Step 2e.3 — the
   `--expect-depth <this run's depth>` assertion first, then
   `./.aitask-scripts/aitask_trail_gather.sh drift --trail <tmpfile>`.
   Refresh is the path where the depth assertion matters most: it is the flow
   whose default silently downgrades an existing deep trail, so the run must
   prove it wrote the depth it claims.

6. **Stale-base re-read guard, then the single write:** the artifact CLI
   has no compare-and-swap, so immediately before writing, re-run
   `./.aitask-scripts/aitask_artifact.sh versions <handle>` and compare the
   `* sha256:` line against `<base_version>`. If it moved, someone else
   wrote a version during this analysis — `AskUserQuestion`: "Re-load and
   re-analyze from the new current" / "Overwrite anyway (their version
   stays recoverable in history)" / "Abort". Only then:

   ```bash
   ./.aitask-scripts/aitask_artifact.sh update <handle> <tmpfile>
   ```

   "already current (…) — nothing to do" is a clean no-op (identical
   bytes). Refresh never creates a new handle and never mutates in place —
   every write is an appended immutable version; prior versions stay
   comparable via `versions` / `get --version sha256:<hash>`.

7. **Print the run summary** after the write — see **Run summary print**
   below. Refresh prints it exactly as create does, **all three parts**
   included: step 4 above showed only what *changed*, so this is the run's only
   picture of the resulting trail.

## Wave placement

How create (2c) and refresh (3.3) order the waves, at both depths. The aim is a
sequence the user would agree with, not a rule that has been satisfied: a trail
is only useful when what it puts first is worth doing first.

**What decides, in this order:** hard dependencies; then placements the user
chose; then the reasoning below.

**Parent completion is part of a hard dependency.** A parent task lands only
after its remaining children, so a member that depends on a parent also waits for
every unfinished child of it. No gatherer line states this link. Recognize it by
id: `N_M` is a child of `N`. Then look for members whose `depends` lists `N`, and
follow further parents and dependents the same way. When the chain reaches later
new work, the child is a real prerequisite: place it and its parent before that
work, and name the chain in its rationale. Example: `50_3` is the last unfinished
child of `50`, and `61` depends on `50`, so `50_3` comes before `61` even when it
is a verification follow-up.

**Follow-ups need a reason to go before new work.** A follow-up is a member whose
`MEMBER:` line has a real `followup_kind`; `unknown` there means ordinary new work.
It was usually created automatically at the end of another task, and nobody has
decided that it matters now. For each one you want to place in an earlier wave than
new work, ask:

> If this waited until after the new work, what would go wrong, and for which
> member?

Place it early only when the answer is concrete: it unblocks that member, it
prevents rework in it, or it makes its checks trustworthy. The harm must fall on the
later member, not on the follow-up itself. To answer, read the task file of every
follow-up that is not landed or in progress, and the later member's as far as needed
to know that the effect is real: it must happen in the normal use of what that member
builds, not only in an optional or rare case. This applies at lite depth too. When
the file shows that the work is already done or no longer needed, say so.

Write the answer in the entry's `rationale`: name the later member and say what
happens to it.

- Enough: "`61` reports the state of every project from the check this fixes, and the
  check misses half of the rules in all of them. Built first, its reports are wrong."
- Not enough: "Ordering bug in setup; small and local."
- Not enough: "`61` moves the file this edits." A small fix nobody has written yet
  costs about the same after the move, and `61` does not suffer.

These are not reasons by themselves: it is small, cheap or independent; it touches
the same files or area; it is easiest to do together with another task; it lets
its own parent close while no later work waits for that parent. One sentence for a
whole wave is not a reason either: when a wave's `why_now` says that its members
avoid rework, check that for each follow-up in it.

**Early means just before the first member it helps**, in the same wave or the one
before, not automatically in the first wave. Classify it `preferred_predecessor`, or
`hard_prerequisite` when a recorded dependency or a parent chain requires it.

**Do not stretch a reason to keep a follow-up early.** With no convincing answer it
goes into one final side-work wave; at `--deep` it may be an exclusion with a reason
instead. Inside that wave, order by what the task is worth, not by a default
priority: a real defect comes before a missing test or a typo. Classify a real
defect as `core` and the rest as `optional`. Side work is not a verdict that the
task is unimportant, only that nothing in this trail waits for it. A member that is
not a follow-up may share this wave only when priority and contribution put it last,
or when it waits for a child there, never because of the kind of work it is.

A follow-up may be early without such a reason only when it is already
`Implementing`, when the user placed it there, or when its priority was changed on
purpose (below).

**Priority** orders the members that dependencies leave free to move: higher goes
earlier. A lower-priority member goes before a higher-priority one only for the
same kind of concrete reason. At equal priority, put first what contributes most to
the trail's goal and to later members. This covers every member that is not a
follow-up, whatever kind of work it is. Waves stay coherent units of work; this does
not mean one wave per priority level. A follow-up's priority is a creation default,
not evidence, so it does not earn an early wave.

**Priority changed on purpose (refresh only).** When a follow-up's live priority
differs from its stored `snapshot.priority`, somebody changed it. Its new level
then counts like that of new work. Record it as an entry caveat, because the next
refresh sees two equal levels and would otherwise demote the task again:
`Priority changed (<YYYY-MM-DD>): <old> -> <new>`. Do this only when **both**
values are one of `high`, `medium-high`, `medium`, `medium-low`, `low`. A missing
stored priority, or a live `unknown` or `invalid`, is not evidence of a change:
write no caveat and keep treating the level as a default. When the live level is
`high` or `medium-high` and the entry has no `Priority changed` caveat, mention it in
the summary, so the user can say that it was meant.

**A placement the user chose** is recorded as an entry caveat in the user's terms:
`Placed by user (<YYYY-MM-DD>): <what they asked for>`, quoting them where you can.
It covers both a placement asked for during a review and a proposed move they
declined. Refresh keeps it and does not propose the move again. It ends only when
the user changes it or a hard dependency contradicts it: then place the task by the
other rules and say in the summary that the placement ended and why.

An older trail may claim only in its prose that the user chose an order. That is not
a recorded placement: re-check the order, and point the claim out in the summary. A
task's board column is not a placement either; mention it when it suggests that the
user wants the task soon.

**On every refresh, copy each of these caveats verbatim while it still applies.** They
are the trail's only memory of those decisions. A newer change of the same kind
replaces the older line. **Remove the line of a placement that has ended**, so that it
cannot return when the dependency that ended it goes away.

**Out of scope:** a trail made by `aitask-backlog-roadmap` (`generation.generator.skill`,
or the trail id `trail-backlog-roadmap`) ranks follow-ups on purpose. Keep its order.

## Run summary print

Printed at the end of **every** flow — create (2e.5), refresh (3.7) and show
(1.4) — so the user can decide what to pick next without opening the board.
It has **three parts, printed in this order**:

| Part | Printed by | Content |
|---|---|---|
| 1. Core | all three flows | the depth line, then the summary line |
| 2. Structural recap | create and refresh only | waves, entries, relations |
| 3. Board pointer | all three flows, always last | the `ait board` line |

Part 3 is its own part, **not** a trailing item of part 2: show omits the recap
and still prints the pointer, which is the whole point of telling a show user
the artifact has a board view.

Everything below is read back from the trail JSON this run already has on disk
— the authored tmpfile on create and refresh, the `get --out` tmpfile on show.
No flow gains a new command, and the anti-fabrication invariant applies
unchanged: print what the document records, never a re-derivation or an
embellishment.

### Part 1 — Core (all three flows)

Two lines, in this order:

1. **The depth**, stated plainly (`lite` / `deep`; `unrecorded` when the
   document carries no `rendering_hints.depth`), so a lite artifact is never
   mistaken for a deep one.
2. **The summary**: `narrative.overview`, falling back to
   `narrative.recommendation_summary` when `overview` is absent or holds only
   whitespace, printed with **surrounding whitespace stripped** and interior
   formatting preserved. Print nothing for this line if neither field carries
   text.

That resolution order and that stripping are not a local choice — they are
exactly what the board's `trail_summary_text()` does for the By-Trail summary
pane. The two surfaces read the same field on the same artifact, so they must
render it identically; do not print the raw value, and do not reorder the
fallback. Parts 2 and 3 are printed **around** this line, never folded into it.

### Part 2 — Structural recap (create and refresh only)

1. **`Waves (<N>):`** then one block per wave in `ordinal` order —
   `W<ordinal> · <title>` followed by that wave's entries in `position` order
   as `<position>. <task>`. The wave's `title` only: `purpose`, `why_now` and
   `consequence_of_delay` belong to the full render, not to a recap.
2. **`Relations (<N>):`** — first a per-type count line for the types present,
   then the endpoint pairs `<from> → <to>` for **every** type present, one
   labelled group per `(type, provenance)` pair headed `<type> · <provenance>:`,
   in schema order (`hard_depends`, `advisory_precedes`, `coordinates_with`,
   `verifies`, `informs`) with `fact` before `advisory` inside a type. Pairs
   wrap within their group rather than taking a line each.

   **No type is reduced to a count alone.** A `verifies` or `informs` edge is
   as much a recorded relation as a `hard_depends` one — `verifies` is how a
   manual-verification task's coverage is recorded — and a reader cannot see
   the affected tasks of a group that was collapsed to a number.

   **`provenance` is read from the record, never inferred from the type.** It
   is required on every relation, and only two of the five types have it pinned
   by the authoring rules above (`hard_depends` → `fact`, `advisory_precedes` →
   `advisory`); `coordinates_with`, `verifies` and `informs` each carry either
   in practice, and a single document can hold both for one type. Printing type
   and endpoints alone would let a reader take the trail's own recommendation
   for a recorded constraint — exactly what anti-fabrication forbids. Label
   every group, including the two the rules pin, so there is no conditional to
   get wrong.

   Two degradations, which state **different** things and must not share
   wording:
   - **the `relations` key is absent** →
     `Relations: none recorded at this depth (lite trails omit them).`
     A lite trail is *required* to omit the key (rule `lite_shape`), so absence
     means this depth carries none — never that the members are independent of
     one another.
   - **the key is present and empty** (possible only at deep) →
     `Relations (0): none recorded.`

   Never print a bare `Relations (0):` heading for a lite trail, and never let
   either wording imply the other.

**Refs are printed exactly as stored** — `aitasks#635_27`, never `635_27`. A
task ref is an identity key (`<project>#<id>`); dropping the project segment
collides a cross-repo member with a local one.

**The recap carries wave titles and task refs — not classification, confidence,
status or drift.** Those are per-card board material, shown all at once by the
By-Trail view, and on create they were rendered in full at 2d moments earlier;
repeating them would make the recap the size of the proposal it recaps. The
classification glyph vocabulary in particular is owned by the board — restating
it here would be a second copy that drifts.

**Why create and refresh, and not show.** Show's Step 1.2 already renders every
wave, entry, observation, exclusion and the document narrative in full; a recap
after it would print the same structure twice in one reply. Create and refresh
need it for the opposite reason: create's 2d render is of the *proposal*, and
refresh's 3.4 summary is a **diff** of what changed. Neither is a picture of the
artifact as it now stands on disk.

**Headless needs no rule here.** Create and refresh STOP before their write in a
headless session (see the headless guard in the Overview), so neither ever
reaches this recap; `--show` runs normally headless and prints parts 1 and 3 as
it does attended. The recap is interactive-only by construction — do not add a
profile check for it.

### Part 3 — Board pointer (all three flows, always last)

Print this line verbatim:

```
Also viewable in `ait board`: press z (By-Trail), s (choose trail), v (full summary), Enter (member detail).
```

These are the live By-Trail bindings: `z` enters the view, `s` chooses which
trail is shown, `v` opens the full summary (offered only while the trail has
one), and `Enter` opens the focused member's detail.

## Trail JSON authoring rules

Authored with the Write tool at a scratch path; validated before every
write (Step 2e.3 / Step 3.5). Requirements beyond the schema
(`.aitask-scripts/lib/implementation_trail.schema.json` is the validator's
copy):

- `schema_version`: `"1.1.0"`. `trail_id`: handle minus `art:`.
- All task refs (`owner`, `scope.topics`, entry `task`/`topic`, relations,
  exclusions, observation `affects`, `generation.inputs` refs) are copied
  EXACTLY as the gatherer emitted them.
- `generation`: `generated_at` = now, UTC ISO-8601 (`date -u
  +%Y-%m-%dT%H:%M:%SZ`); `generator.agent_string` = `$AITASK_AGENT_STRING`
  when set (code-agent launch), else self-detect per
  `.claude/skills/task-workflow/model-self-detection.md`;
  `generator.skill: "aitask-trail"`; `inputs` = the INPUT lines' (kind,
  ref) pairs, one object each; `input_digest` = the `DIGEST:` hex.
- Entry `snapshot`s populate `status`, `depends`, `gates_pending` from the
  INPUT task_file line and `priority`, `effort`, `boardcol`, `followup_kind`
  from the MEMBER line — complete snapshots are the drift anchor; incomplete
  ones degrade future drift attribution.
- **OMIT any optional `snapshot` field whose MEMBER value is `unknown` or
  `invalid`.** Those two are transport sentinels, not values: `unknown` means
  the task had no such field and `invalid` means it could not be transported.
  Writing either into a schema-`enum` property (`priority`, `effort`,
  `followup_kind`) fails validation and invalidates the WHOLE document. For
  `followup_kind` this is the common path — most tasks are genuine new work
  and carry no kind — so a stored `unknown` would break every ordinary trail.
- `relations` with `type: hard_depends` MUST have `provenance: "fact"` and
  mirror a recorded `depends` edge (prerequisite `from` → dependent `to`);
  advisory ordering uses `advisory_precedes` with `provenance: "advisory"`.
- `evidence` (required, ≥1): include at least the gatherer snapshot run
  (`source_type: "command_output"`, ref = the command line, `observed_at`,
  summary), plus one entry per task/plan file a rationale or observation
  leans on (`ref` is a locator, never copied content).
- Entry `caveats` carry the `Placed by user (…)` and `Priority changed (…)` lines of
  **Wave placement**; allowed at both depths, copied verbatim while they apply.
- `freshness`: `{"state": "current", "checked_at": <now>}` at write time.
- `rendering_hints`: `{"depth": "lite"}` or `{"depth": "deep"}` per Step 0 —
  written on every create and refresh, at both depths.
- `narrative.overview` is authored at **both** depths. It is the prose answer
  the user actually reads: which tasks to pick next and why, what blocks
  what, what is in flight, what changed since last time — **not** a
  restatement of the wave table. The anti-fabrication rules still apply: no
  time estimates, no progress claims, no commitments. A **whitespace-only
  `overview` is a hard validation failure** (`pattern: "\\S"`), not a
  silently-ignored value — omit the key rather than write a blank one.
- **At `depth: "lite"` the shape is enforced, not merely requested.** The
  validator rejects `observations`, `relations`, `exclusions` or a per-entry
  `evidence_refs` key (present at all, even empty), and any `evidence` length
  other than 1, with rule `lite_shape`. Omit the keys. Under
  `--expect-depth lite` that rejection applies **whether or not you wrote the
  depth marker**, so omitting the marker is not an escape from the lite
  contract — it is its own `depth_marker` failure.

## Notes

- The gatherer and validator live in `.aitask-scripts/lib/trail_gather.py`
  and `lib/trail_schema.py`; their line protocols and the input-record
  contract are pinned in those module docstrings.
- Board integration (By-Trail view, refresh launch key) is a separate
  surface; this skill is also its dispatch target via
  `ait codeagent invoke trail <args>`.
- The run summary's board pointer (part 3) names the live By-Trail bindings —
  the `view_bytrail`, `trail_select`, `trail_summary_expand` and `view_details`
  actions declared in the board's App-level `BINDINGS` and scoped by its
  `check_action`. A test asserts the prose and those bindings agree, so a
  rebound key fails rather than silently making this line wrong.
- One trail per handle; a task may own several trails under distinct slugs.
- Cross-repo members are supported through the gatherer (`proj#id` refs);
  cross-repo TOPIC roots are not (`ERROR:cross_repo_topic_unsupported`).
