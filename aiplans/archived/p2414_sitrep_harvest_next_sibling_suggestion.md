---
Task: t2414_sitrep_harvest_next_sibling_suggestion.md
Base branch: main
Output branch: main
---

# t2414 — Sitrep keeps a next-sibling record per parent

## Context

When a child task `t<P>_<N>` finishes, the "which sibling next?" suggestion lives
only in the monitor (`n` / `pick_next_for_own`) and is computed live from the
followed pane, so closing the finished or frozen agent's window loses it. Sitrep
exists so those windows can be closed without losing follow-up information.

Agreed shape (user decisions):
- **One record per parent**, written whenever the parent still has pending
  children — **including when no pick is available** ("none available").
- The record holds the **initial recommendation with its source, reason and
  evaluation time**: the implementing agent's own suggestion (a new optional
  Complete-banner line) first, else a mechanical pick (status + sibling
  dependencies, like the monitor's).
- **Harvest writes it once per run** (only for a new, unmatched wrap-up).
- An **on-demand sitrep agent action** ("Refresh next sibling for t123", `>ns`)
  re-reads the current children and blockers and **updates the same record**
  with a recommendation or "none available" and a fresh timestamp.
- The **original wrap-up and the initial recommendation stay as history** in the
  record's context.

## Design decisions

- **The record lives on the item whose ref is the parent, `t<P>`** (`kind=task`).
  No store-format change. Refresh already re-checks `t<N>` task items: it stays
  `open` while the parent is Ready and goes `done` when the parent is archived,
  which is exactly the record's lifecycle. `p` in the TUI launches
  `/aitask-pick <P>`, which opens the child picker. A **dismissed** or **done**
  `t<P>` item is never touched (dismissal sticks).
- **Attaching to an existing `t<P>` item preserves its intent (concern 3).**
  When the item pre-exists (a split parent's "run stopped (split)" item, a
  `Created:` / follow-up item, or a reminder the user or agent wrote), its
  **background, group, origin and sources stay as they are**. Its title is kept as
  the **base title**, and the recommendation is attached as a suffix. Only the
  record's own sources are added. **An item with no record evidence yet is not
  an initialized record**: the first wrap-up or refresh **always attaches**, and
  no order check applies (concern 6). The order rule below applies only once
  the item carries record evidence.
- **Base title: the recorded value, unless someone renamed the item
  (concern 8).** Each evidence passage records `base_title=` and the exact
  `title=` this write puts on the item. A rebuild reads the **current** item
  under the harvest mutex, and again after every `STALE` reload:
  - current title **byte-equal** to the latest evidence's `title=` → base = its
    `base_title=`;
  - otherwise the title was edited after the last attachment → base = the part
    before the last ` ⟶ next: ` (the separator the record alone writes), or the
    whole current title when the separator is absent.
  The same rule covers a missing evidence pointer. No text normalization: only
  byte equality and the fixed separator.
  For an item the record creates, the base is `t<P> <name>`, the background is
  the record's fixed text, and the group follows the recommendation. A
  pre-existing item's group is never changed.
- **Title bound (concern 5).** `title = fit(base, suffix)` ≤ `st.MAX_TITLE`
  (200). The suffix is ` ⟶ next: <rec> (<source>[; <detail>]; <YYYY-MM-DD HH:MMZ>)`.
  The time segment is **always reserved**. The fit is shortened in a fixed order
  until it fits: the detail list (blockers / pending children, ending
  `+<n> more`), then the child's name, then the base title (ending `…`). The full
  detail is always in the evidence passage. Example titles:
  `t5 example ⟶ next: t5_3 add_x (agent; 2026-12-02 10:00Z)`,
  `… ⟶ next: t5_4 y (mechanical; blocked by t9, xproj#12; 2026-12-02 10:00Z)`,
  `… ⟶ next: none available (2 pending: t5_3 Implementing, t5_4 Postponed; 2026-12-02 10:00Z)`,
  `… ⟶ next: unverified (t5_4 unreadable; 2026-12-02 10:00Z)`.
- **Where each value lives.** The context is a map of pointers, never status or
  summaries (writer contract), so:
  - **title** = base title + current recommendation, source and evaluation time;
  - **group** (record-created items only) = `now` for an eligible agent pick,
    `next` for an eligible mechanical pick, `waiting` for blocked, unverified or
    none available;
  - **evidence passage** (retained, immutable), first line
    `sitrep next sibling v1`, then `parent=`, `evaluated_at=`,
    `trigger=wrap-up t<P>_<N> | refresh`, `commit=` (wrap-up),
    `observed_head=` (refresh), `wrapup=<capture ptr or ->`, `triage=c<N> | -`,
    `base_title=`,
    `title=` (the exact title this write sets), `scan=complete | incomplete`,
    `skipped=<path>:<reason>…`,
    `recommendation=t<P>_<M> | none | unverified`, `eligibility=eligible |
    blocked | unverified | unchecked | -`, `determined=yes | no`,
    `undetermined=<reasons or ->`, `incomplete=<ids or ->`,
    `source=agent | mechanical | -`,
    `reason=`, `agent_suggestion=t<P>_<M> | none | -`, `agent_reason=`,
    `agent_from=t<P>_<N> | -`, `agent_check=ok | not_sibling | not_found |
    not_ready:<status> | not_ready:archived | blocked | unverified | unchecked | -`,
    `blockers=`, and one `child=<id>|<status>|<eligibility>|<blockers or ->` per
    pending child;
  - **context**: a fixed background ("Next-sibling record of parent t<P>; the
    title is the current recommendation, the latest `sitrep next sibling v1`
    passage its source, reason and time; the first such passage is the initial
    recommendation, with the wrap-up it came from"), origin, sources, related.
- **History rule.** Sources = the item's pre-existing sources (kept as found),
  `task: <parent file>`, then the **initial** evidence passage with its wrap-up
  banner pointer and commit, then the **latest** evidence with its wrap-up
  pointer and commit (when the latest came from a wrap-up). Evidence passages in
  between are dropped from the context (their retained files stay). Which
  pointer belongs to which evidence is read from the evidence's own `wrapup=` /
  `commit=` lines, never guessed. **`related` (concern 12)**: each evidence
  records the triage id of its wrap-up (`triage=c<N>`, `-` for a refresh). On a
  rewrite, the *owned* links are the `triage=` ids of the evidence passages
  still in the current context, which are the initial and the previous latest.
  New `related` = (existing related − owned) ∪ {initial triage, new latest
  triage}. Pre-existing and user links stay; an intermediate wrap-up's link
  leaves together with its evidence, so the list stays bounded however many
  siblings finish. Size bound
  (`st.MAX_CONTEXT_BYTES`): drop the latest's wrap-up/commit pointers, then the
  initial's commit pointer. The pre-existing sources and both evidence passages
  are never dropped. If it still does not fit, write nothing and warn
  `next_sibling_context_full:t<P>`.
- **Atomic update.** The writer's `update` gains `--context-file -` so title,
  group and context change in one rev-guarded write (`--expect-rev`); two writes
  could leave a title that disagrees with its context.
- **Eligibility uses the picker's dependency rules, not the monitor's hint
  (concern 1).** A Ready child is **eligible** only when *every* `depends:`
  entry is satisfied, using the full `dep_resolution` verdict over all tokens
  (any parent, gate release included, `malformed` passed), **and** every
  cross-repo `xdeps` entry (`xdeprepo` + `xdeps`) probes `Done`. These are the
  same rules `aitask_ls.sh` applies. A dependency that is verifiably unfinished
  makes the child **blocked**. Any dependency that cannot be verified makes it
  **unverified**, never eligible: an `UNRESOLVABLE` local id, a malformed
  `depends:`, or an unreachable / failed xdep probe (`""` / `NOT_FOUND`). Only an
  eligible child can be recommended as pickable or put in `now`. The monitor's
  `find_ready_siblings` keeps its sibling-only hint unchanged
  (`blocking_siblings`).
- **Agent suggestion validity** = a sibling under the same parent, not the task
  itself, an active file, status `Ready`, and **eligible**. Otherwise
  `HARVEST_WARN:<src>|next_sibling_invalid:t<tok>:<why>` (`why` in
  `not_sibling | not_found | not_ready:<status> | not_ready:archived | blocked |
  unverified`) and the mechanical pick is used. An explicit `none` is respected
  (recommendation none, source agent). **Refresh** re-checks a carried agent
  pick under the same rule and keeps it (source `agent, re-checked`) while it
  is valid. An agent `none` is not carried.
- **`unchecked` is not `unverified` (concern 13).** A dependency check that did
  not finish is **unchecked**: an xdep probe skipped because the shared budget
  ran out, or one that timed out (the probe is called so that a timeout is told
  apart from an `""` answer). That differs from **unverified**, which means the
  picker's own fail-closed data errors: `UNRESOLVABLE`, malformed, or an
  unreachable project / `NOT_FOUND`. The picker blocks those too, so they can
  never make a child pickable. An unchecked child could turn out eligible, so it
  can change the answer.
- **Mechanical pick** = the lowest-numbered eligible Ready sibling. The record
  is advisory, so a **confirmed candidate is always shown** (concern 14). If an
  unchecked or skipped child is numbered below it, the pick still stands and
  carries a `check incomplete` note that names those children (in the title
  detail and in the evidence as `incomplete=`). A valid agent pick is a
  confirmed candidate in the same way. The answer is **undetermined** only when
  no candidate is confirmed and a gap could change that: no eligible child,
  while at least one Ready child is unchecked or a child file was skipped.
  An agent pick that is itself unchecked is not valid (`agent_check=unchecked`),
  so the mechanical rule decides. When the answer is determined and no child is
  eligible while Ready siblings exist, the recommendation is `none available`:
  the detail names the Ready siblings with their blockers or unverified
  dependencies, and the group is `waiting`. When nothing is Ready, the
  recommendation is `none available` with the pending children's statuses.
  "Pending" = active child files whose status is not Done / Folded.
- **Undetermined answers never pass for a result (concerns 2 and 13).**
  `scan_children` reports every child file it could not use (unlistable
  directory, `OSError`, unparseable frontmatter) as `skipped`, so the scan is
  `complete` or `incomplete`. An evaluation is **undetermined** when no
  candidate is confirmed and the scan is incomplete or a Ready child is
  unchecked (above). A partial set never yields "none available" or "no
  children". A confirmed candidate is a positive result: it is written with its
  `check incomplete` note and may replace a saved recommendation. An
  undetermined evaluation:
  - **never replaces** an existing record's recommendation, its time or its
    evidence. The harvest emits
    `HARVEST_WARN:<src>|next_sibling_unverified:<reasons>`; the verb prints
    `NEXT_SIBLING_UNVERIFIED:t<P>|c<N>|<reasons>` and writes nothing. The
    reasons name the skipped files and the unchecked checks, e.g.
    `skipped:t5_4:unparseable,unchecked:t5_3:xdep xproj#12 budget`;
  - with **no record yet**, still creates one, so the parent is never omitted:
    the recommendation is `unverified (<short reason>)` and the group is
    `waiting`.
  The monitor ignores `skipped`, so its behaviour is unchanged.
- **What authorizes a wrap-up to supersede an initialized record (concerns 4
  and 9).** Order comes from **task-data git history**, never from clocks. The
  *task-data repo* is `<root>/.aitask-data` when it is a git worktree (branch
  mode), else `<root>`. The latest evidence carries its order key:
  - a wrap-up's key is its archival `commit=`;
  - a refresh's key is `observed_head=`, the task-data repo's `HEAD` read while
    the refresh evaluated.

  A new wrap-up (archival commit `C`, found in the task-data repo) replaces the
  recommendation only when it is **provably newer**:
  - over a wrap-up `R`: `git merge-base --is-ancestor R C` holds and `R != C`;
  - over a refresh `H`: `git merge-base --is-ancestor H C` holds and `H != C`,
    so `C` strictly descends from the history the refresh saw. An archive that
    was already visible at the refresh (`C` is `H` or an ancestor of it) never
    supersedes it, whatever its timestamp. A diverged or unrelated `C` does not
    supersede it either, because its order is unknown (concern 10).

  Everything else counts as not newer and **preserves** the current
  recommendation, its time and its evidence: an older commit, diverged
  histories, a commit not found in the task-data repo, a git error, or a missing
  key. The harvest then reports the item as `exists` and warns
  `next_sibling_not_newer:t<P>`. An explicit `>ns` refresh is always authorized.
  It carries only the agent pick of the latest evidence, which was itself
  authorized, so an older suggestion can never come back through a refresh.
- **Bounded eligibility work (concerns 7 and 11).** Cross-repo xdep probes run
  under **one `ProbeBudget` per locked apply**, `NEXT_SIBLING_PROBE_BUDGET` = 3 s
  (monotonic clock; env override for tests). `Harvest` creates it once and
  passes it to every next-sibling evaluation of that run, so a capture holding
  several child wrap-ups shares the same 3 s. The `>ns` verb gets its own budget
  for its single evaluation. Each probe's timeout is `min(remaining, 3 s)`.
  Results are cached per `(repo, id)` for the whole run, and children are
  checked in ascending order. A probe that is not run, or not finished, before
  the deadline reads **unchecked**, which can make the answer undetermined
  (above). The rest of
  the evaluation (local file scan, `dep_resolution`) is local I/O only.
  Wrap-ups are harvested in order, and their triage, follow-up and created items
  never wait on this budget. The feature therefore adds at most ~3 s per lock
  hold, well inside the 20 s lock wait and every caller's harvest timeout.
  `harvest all` runs one apply per record, each with its own lock hold and its
  own budget.
- **Banner field in the canonical banner, no header bump**: a banner without
  the line renders byte-identically to today; no harvested wrap-up can contain
  the line. `PARSER_REV` 2 → 3.
- **pickweb** does not carry the line and the harvest ignores non-archived
  (pickweb) banners; **pickrem** carries it. **Stopped `split`** writes no record
  (its `next:` already names `<parent>_1`; the first child's wrap-up creates it).
- A provably newer harvest of another child of the same parent updates the
  record (evaluated against the current state); the initial evidence stays.
- **Failure isolation**: any exception while building the record emits
  `HARVEST_WARN:<src>|next_sibling_failed:<ExcType>`; the harvest goes on.
- The shared sibling scan moves to `lib/task_siblings.py` (monitor and sitrep
  both use it). Skill rendering covers every agent from the `.claude` sources,
  so no port tasks.

## Implementation

### Pre-phase (risk mitigations)

1. [characterize_monitor_siblings] **Before touching `monitor_core.py`**, add
   `tests/test_monitor_sibling_characterization.py`: a scratch project
   (`aitasks/t5/`: `t5_1` Ready with a `# Heading`, `t5_2` Ready without one
   (stem title), `t5_3` Implementing, `t5_9` and `t5_10` Ready (numeric order),
   `t5_4` without frontmatter, `t5_6` unreadable (chmod 000; skipped as root),
   `t5_7` Ready `depends: [t5_3, 5_8]`, `t5_8` archived Done under
   `aitasks/archived/t5/`, one `followup_kind:` row), driving the real
   `TaskInfoCache` as `tests/test_task_info_cache_followup_kind.py` does. Pin the
   exact return values of `find_next_sibling("5_1")`, `find_next_sibling("5")`,
   `find_ready_siblings("5_1")` and `find_ready_siblings("5")` as literals. Run it
   **green against the unmodified code**; keep it unchanged through Step 2.

### Step 1 — Shared sibling scan: new `.aitask-scripts/lib/task_siblings.py`

Imports only lib modules (`task_yaml.parse_frontmatter`, `dep_resolution`,
`followup_kinds.normalize_followup_kind`; `tests/test_no_lib_to_tui_import.sh`).

```python
@dataclass(frozen=True)
class SiblingRow:
    num: int; task_id: str; title: str; status: str
    depends: tuple          # str(d).lstrip("t") over read_depends tokens (monitor's hint)
    dep_tokens: tuple; dep_malformed: bool   # raw read_depends result (picker rules)
    xdeprepo: str; xdeps: tuple              # cross-repo deps, as written
    followup_kind: str; path: Path

@dataclass(frozen=True)
class Scan:
    rows: list              # usable rows, stable-sorted by num
    skipped: list           # [(path or dir, reason)] — OSError / unparseable / unlistable
    complete: bool          # no skip and the directory was listed

def scan_children(tasks_dir, parent) -> Scan
    # sorted(glob t<P>_*_*.md), ^t<P>_(\d+)_; a dir that cannot be listed is
    # incomplete; an absent dir is complete-and-empty. Title rule as today.
def ready_siblings(tasks_dir, task_id) -> list[SiblingRow]   # monitor semantics (ignores skipped)
def make_resolver(tasks_dir)       # gates.yaml registry if present (monitor's rule)
def blocking_siblings(resolver, parent, row) -> list[str]   # monitor's sibling-only hint, as today
def eligibility(resolver, row, *, probe=None) -> tuple      # picker rules (concern 1):
    # resolver.classify_tokens(row.dep_tokens, malformed=row.dep_malformed);
    # UNRESOLVABLE or malformed -> unverified; other blocking -> blocked;
    # xdeps via cross_repo_deps.xdep_ref_pairs + probe (default probe_xdep_status
    # with an absolute script path + cwd=root, added as optional params):
    # Done ok, ""/NOT_FOUND -> unverified, other -> blocked; a probe skipped
    # by the shared ProbeBudget or timed out -> unchecked (timeout told apart
    # from "" by calling with an explicit timeout and catching it).
    # Returns ("eligible"|"blocked"|"unverified"|"unchecked", [display strings]).
```

### Step 2 — Monitor delegates (byte-identical)

`monitor_core.py`: `import task_siblings`. `find_next_sibling` → first of
`ready_siblings(root / "aitasks", task_id)` (skipped files ignored, as today);
`find_ready_siblings` → same rows,
`resolver = self.dep_resolver(session_name)`, `resolver.invalidate_all()`,
`blocking_siblings(...)` per row. Docstrings point at the helper.

### Step 3 — Writer: `update --context-file -`

- `.aitask-scripts/aitask_sitrep_todo.sh` `cmd_update`: accept
  `--context-file -` (same parsing as `cmd_add`), pass `--input -`; header verb
  docs updated.
- `lib/sitrep_todo.py` `op_update`: `mk("update", op_update, True, True)`; when
  `args.input`, `validate_context_input`, `_check_context_values`,
  `_check_related`; refuse on a `recover:` item (exit 2, recovery-apply owns
  those); apply title/group/… and the context in ONE commit with ONE fresh rev;
  output unchanged (`UPDATED:c<N>|<rev>` / `STALE:`).
- Tests in the writer's existing test file (find it via `grep -l 'cmd_update\|update c'
  tests/test_sitrep_todo*`): atomic title+context, one rev, `STALE` writes
  nothing, recover: refused, unchanged context + same title = no new rev.

### Step 4 — Banner grammar (`lib/sitrep_harvest.py`)

- `FIELD_LABELS = ("outcome", "follow-ups created", "next sibling", "reason", "next")`;
  `FIELD_RE` alternation gains `next sibling` (before `next`);
  `JOINED_LABELS[COMPLETE_KIND]` gains `"next sibling"` (optional trailing label).
- `NEXT_SIBLING_RE = ^(?:(?P<none>none)|t?(?P<task>TASK_ID))(?:\s+[—–-]+\s+(?P<reason>\S.*))?$`.
- `Banner` gains `next_sibling`, `next_sibling_reason`, `bad_next_sibling`,
  `parent_archived`. `_interpret` (Complete only) fills them; `complete_fields`
  does not require the field; Stopped ignores it.
- `REASON_CODES += ("bad_next_sibling",)`; `assess` adds it per banner;
  `Harvest.run` emits `HARVEST_WARN:<src>|bad_next_sibling:<val>`.
- `PARSER_REV = 3`; module docstring extended.

### Step 5 — Record logic: new `lib/sitrep_next_sibling.py`

Used by the harvest (lazy import) and the new verb. Functions:
- `evaluate(tasks_dir, parent, *, finished=None, agent=None, probe=None) -> Evaluation`
  (scan completeness + skipped, recommendation `t<P>_<M> | none | unverified`,
  eligibility, source, reason, blockers, agent_check, per-child rows with
  eligibility, `determined` + reasons, `incomplete` ids). Undetermined (no
  confirmed candidate) → `unverified`; a confirmed candidate with gaps carries
  its `incomplete` ids.
- `evidence_text(ev, *, now, trigger, commit, observed_head, wrapup, agent_from,
  base_title, title)` / `parse_evidence(text)` (strict `key=value` lines under
  the header; an unknown or malformed evidence file is ignored as evidence).
- `fit_title(base, ev, now) -> str` (concern 5; ≤ `st.MAX_TITLE`, time reserved).
- `task_data_repo(root)`; `observed_head(repo)`; `supersedes(repo, latest,
  commit) -> bool` (concerns 4/9; anything unprovable → `False`).
- `base_title_of(item, latest) -> str` (concern 8).
- `apply_record(store, roots, parent, ev, *, trigger, wrapup, commit,
  observed_head, triage, origin) -> (num, action)`. Under the harvest mutex it
  reads the `t<P>` item, then:
  - dismissed / done → `kept_<state>`, nothing written;
  - absent → `store.add(kind=task, ref=t<P>, title=fit(t<P> <name>, …), group,
    state=open|unknown, checked_now=True, context)`;
  - present **without record evidence** → first attachment, no order check;
  - present **with record evidence**: a wrap-up trigger needs `supersedes`
    (else `kept_not_newer`), and an undetermined `ev` → `unverified`, nothing
    written.

  On every write path: `base_title_of`, `fit_title`, retain the evidence (it
  records `base_title=` and `title=`), rebuild the sources by the history rule,
  then `store.update(num, title, [group only when the record created the item],
  context, expect_rev)`. On `STALE`: reload, **recompute everything from the
  reloaded item** (base title, order check, sources), retry once, else report
  `stale`.
- `Store` (in `sitrep_harvest.py`) gains `update(...)` (writer `update
  --context-file -`) and `context_of(num)`; `sitrep_corpus.DryStore` gains the
  same so `case replay` simulates it (`REPLAY_ITEM:task|t<P>|updated`).

Harvest hook (`Harvest.wrapup`): after the follow-ups loop, when
`kind == complete`, `complete_fields`, `commit` (archived), **not matched**, the
task is a child and not `parent_archived`: evaluate (agent suggestion from the
banner). Write when pending children exist **or the evaluation is
undetermined** (the parent is never omitted). Retain the evidence,
`apply_record` (trigger = wrap-up, with the archival commit), then
`self.item(num, new, "task", "t<P>")`. The
`kept_*`, `unverified` and `stale` actions report the item as `exists`, with
their warn line. The whole hook is wrapped in `try/except`, which emits
`next_sibling_failed`.

### Step 6 — On-demand refresh verb

- `aitask_sitrep_harvest.sh next-sibling --parent <P> [--root <abs>]`
  (`t<P>` or `<P>`; a child id is exit 2): lock-free plan (canonical root), then
  apply under `with_harvest_lock`. Reads the record's latest evidence for a
  carried agent pick, reads `observed_head` of the task-data repo, then
  evaluates now (the same probe budget applies), retains new evidence
  (`trigger=refresh`), and updates or creates the record. Wire lines (header + aidocs):
  `NEXT_SIBLING:t<P>|c<N>|added|updated|<recommendation>|<eligibility>|<source>|<evaluated_at>`,
  `NEXT_SIBLING_KEPT:t<P>|c<N>|dismissed|done`,
  `NEXT_SIBLING_UNVERIFIED:t<P>|c<N or ->|<reasons>` (undetermined over an
  existing record: nothing written, the prior recommendation and time stay;
  with no record the verb creates the `unverified` record like the harvest),
  `NEXT_SIBLING_NONE:t<P>|no_children|not_found` (no record, a **complete**
  scan with nothing pending / no parent file — nothing written),
  `NEXT_SIBLING_FAILED:<reason>` (exit 1). A record whose complete scan finds no
  pending child left is updated to "none available".
- `aitask_sitrep.sh`: `next-sibling <id> [--root]` routes to it (already on
  every code agent's allow-list; header updated).

### Step 7 — Sitrep skill `>ns`

`.claude/skills/aitask-sitrep/SKILL.md.j2`: new capability
`### \`>ns <t<N>|c<N>>\` — refresh a parent's next-sibling record`: resolve
`c<N>` to its `t<P>` ref via `list` (refuse a non-parent ref), run
`./.aitask-scripts/aitask_sitrep.sh next-sibling <P>`, report the line in words
(recommendation, source, time; "none available" with the pending children),
never pick. Plain-word requests ("refresh next sibling for t123") map to it.
Add a short paragraph after the crash-recovery items describing next-sibling
records (title = current recommendation; first evidence = initial; advisory,
never evidence for `>p`), list `>ns` in the menu, and note in **Writing** that
the record is written only by the helper. Regenerate
`tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`, run
`tests/test_sitrep_skill_contract.sh`.

### Step 8 — Banner spec + workflow call sites

- `.claude/skills/task-workflow/workflow-end.md` `## Complete`: `next_sibling`
  input row; template line `  next sibling: <next_sibling>`; a **Next sibling**
  paragraph: only for a child task whose archive printed no `PARENT_ARCHIVED:`
  (omit for parents and in pickweb's outcome); list siblings with
  `./.aitask-scripts/aitask_ls.sh -v --children <P> 99`; name the Ready,
  unblocked sibling this run's work best sets up as
  `t<P>_<M> — <one-line reason>`, or `none` (with an optional reason); say the
  harvest records it on the parent's sitrep record and falls back to a
  mechanical pick. Update the paragraph naming the harvest as the one reader.
- `task-workflow/SKILL.md` Step 10 and `aitask-pickrem/SKILL.md.j2` (≈L546):
  pass `next_sibling` per that rule.
- Regenerate `tests/golden/procs/task-workflow/SKILL-{default,fast,remote}.md`
  and `tests/golden/skills/aitask-pickrem/SKILL-remote-claude.md`; review the
  diff; `./.aitask-scripts/aitask_skill_verify.sh`.

### Step 9 — Tests

- `tests/test_sitrep_harvest.py`: grammar (multi-line, `none`, `none — r`, no
  reason, parent-form token, garbage → `bad_next_sibling` from `assess`, joined
  form, Stopped ignores, `parent_archived`); contract round-trip with
  `SUBST["<next_sibling>"]`; canonical pin for a banner without the line.
- New `tests/test_task_siblings.py`: scan, order, exclusion, titles,
  `skipped` + `complete` (unreadable, unparseable, unlistable directory, absent
  directory = complete and empty), `blocking_siblings` unchanged, and
  `eligibility`:
  - a Ready child with an unfinished **non-sibling** local dependency → blocked
    (while `blocking_siblings` still reports `[]`, the monitor's hint);
  - an `UNRESOLVABLE` id or a malformed `depends:` → unverified;
  - xdeps through a stub probe: `Done` → eligible, `Implementing` → blocked,
    `""` / `NOT_FOUND` → unverified;
  - a gate-released dependency → satisfied.
- New `tests/test_sitrep_next_sibling.py`:
  - `evaluate`: agent valid / every invalid reason / blocked / unverified /
    unchecked /
    `none`; mechanical eligible; Ready siblings exist but none eligible → none
    available, waiting, blockers in the detail; nothing Ready → statuses;
  - **the sole Ready child's xdep check times out / is skipped by the budget**
    → undetermined (never "none available"), both with no saved record
    (`unverified` recommendation) and with one (prior recommendation and time
    kept, reasons reported); an unchecked or skipped child numbered below an
    eligible one (`t5_2` times out, `t5_3` passes) → `t5_3` is recommended
    with a `check incomplete` note naming `t5_2`, and it replaces a saved
    recommendation; an unverified (data-error) child below an eligible one →
    the eligible one is recommended with no note;
  - **only pending child unreadable or unparseable** → undetermined, never "no
    children" and never "none available";
  - evidence round-trip; a malformed evidence file is ignored;
  - `fit_title`: a title past 200 characters fits, keeps the time segment,
    shortens the detail before the base, and the full detail stays in the
    evidence;
  - `supersedes` in a scratch git repo:
    - over a wrap-up: older, newer, the same commit, diverged, and an unknown
      sha;
    - over a refresh: a commit **already visible at the refresh but carrying a
      later committer timestamp** (`GIT_COMMITTER_DATE` in the future) does not
      supersede; a commit made after the refresh (a descendant of `H`) does; a
      **diverged** commit (a side branch off an ancestor of `H`) does not;
    - over a wrap-up: a **diverged** archive does not supersede;
    - `.aitask-data` branch-mode resolution;
  - probe budget with a stub probe that sleeps: the deadline yields
    unchecked, the total time stays within budget plus slack, results are
    cached per `(repo, id)`, and **one budget shared by several evaluations**
    is spent only once;
  - `related` ownership: **successive wrap-ups (4) over a context already
    holding user links and sources** keep the user links plus only the initial
    and latest triage ids, the context stays under `st.MAX_CONTEXT_BYTES`, and a
    following refresh is still accepted;
  - `base_title_of`: an unchanged title uses `base_title=`; a **rename between
    two updates** (base part edited, suffix kept) keeps the new base; the suffix
    removed → the whole title is the base; no evidence → separator fallback;
  - history rule: initial kept, middle dropped, pre-existing sources kept,
    `wrapup=` / `commit=` ownership, context-size fallback;
  - base-title rebuild from `base_title=` and the ` ⟶ next: ` fallback (no
    doubled suffix).
- `tests/test_sitrep_harvest.sh` case 22 (repo with `aitasks/t50/` children,
  archived `t50_1`): pipe `banner --task 50_2` with an agent pick → record
  `|t50|` group now, evidence `source=agent`;
  - invalid pick → warn + mechanical;
  - a pick blocked by a **non-sibling** task (`t60` Ready) → `next_sibling_invalid:…:blocked`;
  - `none` → "none available" record;
  - Ready siblings all blocked → none available, blockers named, group waiting;
  - nothing Ready → waiting;
  - `parent archived` / non-child / pickweb → no record;
  - an existing **split item** `t50` (no record evidence): the **first**
    wrap-up attaches with no refresh in between; it keeps its background,
    group and sources, and its title becomes `<old title> ⟶ next: …`;
  - an existing **reminder** `t50` with a meaningful title and background: the
    first wrap-up attaches and keeps both; a second write does not double the
    suffix; a title renamed in the store between two writes keeps the
    rename;
  - dismissed `t50` → untouched;
  - capture after pipe (matched) → record not rewritten;
  - a provably newer second child's wrap-up updates the record and keeps the
    initial evidence;
  - **an old capture arriving after a newer run and after an explicit refresh**
    (archival commits made in the scratch repo's git history, so the order is
    real) → `next_sibling_not_newer`, recommendation and time unchanged;
  - an xdep child with a probe that is too slow
    (`NEXT_SIBLING_PROBE_BUDGET=1`, stub project) → harvest finishes,
    `unverified`;
  - **one capture holding several child wrap-ups** (different parents, all
    with slow xdep children) → every wrap-up's triage item is written, the
    whole apply stays within the shared budget plus slack, and the later
    evaluations are undetermined (`unverified` records);
  - **the only pending child unreadable** (chmod 000, skipped as root) with no
    record → `unverified` record; with a record → `next_sibling_unverified`,
    record byte-identical.

  Case 23, the `next-sibling --parent 50` verb:
  - creates / updates with a fresh `evaluated_at` (`AITASK_SITREP_NOW`);
  - re-checks the carried agent pick;
  - `NEXT_SIBLING_UNVERIFIED` on an incomplete scan and on a sole Ready child
    whose check times out (`NEXT_SIBLING_PROBE_BUDGET=1`), prior record
    unchanged and the failed checks named;
  - `NEXT_SIBLING_KEPT` for dismissed;
  - `NEXT_SIBLING_NONE` with no children;
  - exit 2 for a child id;
  - `ait sitrep next-sibling` routing.

  Update the header case list.
- `tests/test_sitrep_corpus.sh` case 8: `PARSER_REV = 3` in the old-copy
  `sed`/grep, `parser=3` where it means the current parser.

### Step 10 — Docs

- `aidocs/framework/sitrep.md`: Components row; new **Next-sibling records**
  section (banner field, validity, mechanical pick, record shape, history rule,
  once-per-run, `>ns` verb + wire lines, shared `lib/task_siblings.py`); reason
  table `bad_next_sibling`; writer `update --context-file`; `PARSER_REV` note;
  Tests list.
- `website/content/docs/workflows/sitrep.md`: step 4 sentence on the parent's
  next-sibling record, and how to refresh it (`>ns`, or ask in words).
- `website/content/docs/skills/aitask-sitrep.md`: `>ns` row.
- `website/content/docs/tuis/sitrep/reference.md`: `bad_next_sibling` row.
- `cd website && python3 check_links.py --build`.

### Step 11 — Post-implementation

Step 9 (Post-Implementation) of the task workflow. Then a note to t2182
(`/aitask-note`): the Complete banner gained an optional `next sibling:` line
its capture heuristics must cover.

## Verification

```bash
python3 -m unittest tests.test_monitor_sibling_characterization   # green before AND after Step 2
python3 -m unittest tests.test_task_siblings tests.test_sitrep_next_sibling tests.test_sitrep_harvest
bash tests/test_sitrep_harvest.sh; bash tests/test_sitrep_corpus.sh
python3 -m unittest tests.test_sitrep_corpus tests.test_sitrep_corpus_fixtures
bash tests/test_sitrep_todo*.sh           # writer tests (whichever exist)
python3 -m unittest tests.test_task_info_cache_followup_kind tests.test_local_dep_parity
bash tests/test_multi_session_monitor.sh; bash tests/test_applink_router.sh
bash tests/test_sitrep_skill_contract.sh; bash tests/test_no_lib_to_tui_import.sh
./.aitask-scripts/aitask_skill_verify.sh
shellcheck .aitask-scripts/aitask_sitrep_harvest.sh .aitask-scripts/aitask_sitrep_todo.sh .aitask-scripts/aitask_sitrep.sh
bash tests/run_all_python_tests.sh   # read the last line
```

## Risk

### Code-health risk: medium
- Extracting the sibling scan out of `monitor_core` could subtly change `find_next_sibling` / `find_ready_siblings` (ordering, exclusion, title fallback, unreadable-file handling) used by the monitor, minimonitor and applink router · severity: low (residual — addressed by inline pre-phase characterize_monitor_siblings) · → mitigation: inline pre-phase characterize_monitor_siblings
- The store writer's `update` gains a context path; a mistake there affects every caller of the one store writer · severity: medium (rev-guarded, refused on recover: items, covered by writer tests) · → mitigation: none
- The record attaches to an existing `t<P>` item; a wrong rebuild could alter its title or drop earlier sources · severity: medium (background/group/sources untouched; base title rebuilt from recorded `base_title=`; tested with split + reminder items) · → mitigation: none
- Picker-rule eligibility adds xdep status probes (subprocesses) inside the locked harvest · severity: low (one shared 3 s budget per locked apply, cached, deadline → unchecked → undetermined, never a negative result) · → mitigation: none
- The grammar change (field label, `PARSER_REV`, canonical banner) could shift identity/linking of already-harvested wrap-ups · severity: low (canonical unchanged without the line; pinned) · → mitigation: none
- The workflow-end pipe gains a scan + dependency resolution; a failure must not fail the harvest · severity: low (wrapped, warn-only) · → mitigation: none

### Goal-achievement risk: medium
- Agents may omit or mis-format the banner line, so "agent suggestion first" holds only as far as prompt compliance goes · severity: medium (mechanical fallback still records; malformed is a review reason) · → mitigation: none
- Order proof can be unknown (commit not in the task-data repo, diverged history), so a genuinely newer wrap-up may be kept out · severity: low (fail-safe direction; `>ns` re-evaluates on demand) · → mitigation: none
- An undetermined evaluation (unreadable child file, unchecked dependency) blocks updates until the cause clears · severity: low (reported as `next_sibling_unverified` / `NEXT_SIBLING_UNVERIFIED` naming the file or check) · → mitigation: none

### Planned mitigations
- timing: pre-phase | name: characterize_monitor_siblings | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — monitor sibling-scan extraction could change behaviour | desc: pin find_next_sibling/find_ready_siblings outputs on an edge-case fixture, green before the extraction

## Final Implementation Notes

- **Actual work done:** all of Steps 1–10 as planned.
  - The pre-phase characterization pin stayed green through the monitor's switch
    to `lib/task_siblings.py`.
  - The writer's `update` takes `--context-file -` (one commit, one fresh rev).
  - The banner field `next sibling:` (`PARSER_REV` 3, reason `bad_next_sibling`).
  - New `lib/sitrep_next_sibling.py` (evaluation, evidence `sitrep next sibling
    v1`, title fit, git-order rule, record writes, refresh), with a hook in
    `Harvest.wrapup` that shares one `ProbeBudget` per apply.
  - The `next-sibling --parent <P>` verb (routed as `ait sitrep next-sibling <P>`).
  - The `>ns` skill capability.
  - `next_sibling` at the Step 10 and pickrem call sites.
  - Docs in aidocs and on the website.
- **Deviations from plan:**
  - The cross-repo probe has a bounded variant,
    `cross_repo_deps.probe_xdep_status_bounded` (it returns `None` on timeout).
    The existing `probe_xdep_status` is unchanged, because tests patch it by
    name.
  - `ProbeBudget.probe` takes the probe as `probe(repo, id, timeout)`.
  - `apply_record` returns a `Result(num, action, warns)` object. A wrap-up
    whose evaluation is determined with no pending children writes nothing
    (`record_wrapup` → action `none`).
  - A refresh over a `t<P>` item that carries no record evidence yet still
    attaches the `unverified` record. Only an initialized record keeps its
    recommendation.
  - Evidence files are classified as capture kind `evidence`, labelled
    `EVIDENCE` in `ait sitrep triage` and "Next-sibling evaluation" in the TUI.
- **Issues encountered:**
  - `test_sitrep_todo.sh` Test 3b first assumed the fresh rev is the item's rev
    + 1. It is the store-wide `next_rev`, so the assertions now read that file.
  - Case 22's shared-budget check compares against a budget-0 control run
    rather than a fixed wall-clock bound, because writer calls dominate the
    absolute time.
  - The full Python suite (`run_all_python_tests.sh`) ended
    `PYTHON SUITE: FAILED`. Six failures, none in a file this task touches,
    all from other sessions' uncommitted work in the shared tree:
    `test_sitrep_tui_requests` ×2, `test_shadow_disposition_surfaces` ×2,
    `test_control_routed_explicit_targets`, `test_metadata_writer_inventory`.
    Every suite this task affects passes: record 40/40, task_siblings,
    the characterization pin, harvest.sh 209/209, corpus.sh 226/226,
    sitrep_todo.sh 745/745, harvest/corpus Python, skill contract 139/139,
    render goldens, skill_verify, multi-session monitor 51/51, link check.
- **Key decisions:** all follow the plan's Design decisions (concerns 1–14).
  The review rounds below refined four rules: an agent `none` stands only on a
  complete scan; a `t<P>` ref held by another item kind is never written; the
  generated title suffix is recorded by length; and evidence passages are
  bounded and count what they omit.
- **Documentation review:**
  - `aidocs/framework/sitrep.md`: level findings:1, left as is (aidocs design
    docs sit outside the site's reader-level model); prose ok; reader not run
    (untagged); claims ok.
  - `website/content/docs/tuis/sitrep/reference.md`: level ok, prose ok,
    reader not run (not beginner), claims ok.
  - `website/content/docs/workflows/sitrep.md` and
    `website/content/docs/skills/aitask-sitrep.md`: level ok, prose ok,
    reader not run (not beginner), claims re-checked ok after each round.
  - No pages were deleted or renamed. 0 open findings.
- **Upstream defects identified:** None.
- **Notes for sibling tasks:** the Complete banner gained an optional
  `next sibling:` line. t2182 (harvesting other agents' captures) gets a note
  saying so.

## Post-Review Changes

### Change Request 1 (2026-12-02)
- **Requested by user:** five blocking concerns ("please verify them and if
  valid please address them"). All five were confirmed and fixed:

1. **Agent `none` over an incomplete scan** returned determined/none, so a wrap-up
   wrote nothing. Fixed: `none` stands only on a complete scan; otherwise the
   answer is undetermined (`unverified` record, warning).
   Test: `test_wrapup_agent_none_with_a_skipped_child_keeps_the_parent`,
   `test_agent_none_over_an_incomplete_scan_is_undetermined`.
2. **Invalid UTF-8** raised out of the tolerant scan (CLI traceback), and the
   monitor's `find_next_sibling` read the calling child it used to skip unread.
   - Fixed: the sitrep scan classifies `undecodable` as a skip.
   - `ready_siblings(..., exclude_before_read=True)` keeps `find_next_sibling`'s
     early exclusion. `find_ready_siblings` keeps its read-then-exclude order,
     because that is the old behaviour.
   - The `next-sibling` verb turns any exception into one `NEXT_SIBLING_FAILED:`
     line.
   - The characterization pin gained `test_the_calling_child_is_never_opened`,
     green against both the HEAD monitor and the new one.
   - Shell case 23 got the CLI case.
3. **A `t<P>` ref owned by another kind** (action/question/watch) was rewritten.
   Fixed: left untouched. The harvest warns
   `next_sibling_ref_taken:t<P>:c<N>:<kind>` and the verb prints
   `NEXT_SIBLING_KEPT:t<P>|c<N>|kind:<kind>`.
   Test: `test_an_owner_of_another_kind_is_left_alone`.
4. **The dry replay lost its own evidence** (DryStore.retain kept no bytes), so
   a second wrap-up skipped the order check. Fixed: `evidence_of` reads through
   `store.read_retained`, and DryStore serves the bytes it retained.
   - Test: `test_dry_replay_matches_apply_for_out_of_order_wrapups`, which
     compares dry and real Harvest output.
   - Pre-fix control: with the disk-only read the test is red (it misses
     `next_sibling_not_newer`).
5. **A valid agent pick dropped the `check incomplete` note.** Fixed: both
   positive results go through `_note_gaps_below`. The refresh line gained a
   9th field, `<incomplete ids or ->`, which the skill reports.
   Test: `test_valid_agent_pick_carries_the_incomplete_note`,
   `test_refresh_line_names_the_incomplete_checks`.

Also: a skipped directory gap is no longer named `tt<P>`, and an empty origin
falls back to `date=`.

- **Files affected:** `lib/sitrep_next_sibling.py`, `lib/task_siblings.py`,
  `monitor/monitor_core.py`, `lib/sitrep_harvest.py`, `lib/sitrep_corpus.py`,
  `aitask_sitrep_harvest.sh`, `aitask-sitrep/SKILL.md.j2` + goldens, the
  record, scan, characterization and harvest.sh tests, aidocs, TUI reference.
- **Concern resolutions:** all five fixed (aidocs next-sibling section,
  reference page, harvest wire header).

### Change Request 2 (2026-12-02)
- **Requested by user:** three blocking concerns. All three were confirmed and
  fixed:

1. **Agent `none` over an incomplete scan** went straight to undetermined, even
   with a confirmed eligible child. Fixed: the agent's `none` stands only on a
   complete scan. Otherwise the normal mechanical rule runs, so a confirmed
   candidate is shown with its `check incomplete` note, and the answer is
   undetermined only when there is none.
   Tests: `test_agent_none_over_an_incomplete_scan_falls_back` (mixed case) and
   `test_wrapup_agent_none_with_a_skipped_child_keeps_the_parent` (sole child).
2. **First attachment split a user's title on ` ⟶ next: `.** Fixed:
   `base_title_of` keeps the whole title when there is no evidence. Later, an
   edited title keeps what precedes the exact suffix the record last generated
   (`title=` minus `base_title=`). Any other edit makes the whole title the base.
   Tests: `test_first_attachment_keeps_a_separator_the_user_wrote` (two
   refreshes, no erosion) and the extended `base_title_of` unit test.
3. **Unbounded evidence** could exceed the writer's 64 KiB retain limit.
   Fixed: each value is capped at 500 characters and each list at 50 items
   (`+<k> more`). Whole `child=` lines are dropped from the end to keep the
   passage ≤32 KiB. The passage counts what it left out (`skipped_omitted=`,
   `child_omitted=`, `abbreviated=yes|no`). The recommendation and time are
   always written. Warn and wire lists are capped at 20.
   Test: `test_a_huge_evaluation_is_bounded_and_still_written` (401 children
   with 60 dependencies each, using the real writer).

- **Files affected:** `lib/sitrep_next_sibling.py`, the record tests, aidocs.
- **Concern resolutions:** all three fixed (aidocs rules and evidence
  paragraphs).

### Change Request 3 (2026-12-03)
- **Requested by user:** one blocking concern, confirmed and fixed:

- **Rename recovery found the old suffix with `rfind(SEPARATOR)`.** A child
  heading containing ` ⟶ next: ` split the suffix, and refresh then duplicated
  part of the recommendation.
- **Fix.** `fit_title_parts` returns the generated suffix's length. The evidence
  records it as `suffix_chars=`, and `base_title_of` removes the last N
  characters of the recorded `title=` as a unit. With no recorded length, the
  whole title is the base.
- **Tests.** `test_rename_with_a_separator_in_the_child_heading` (real writer:
  refresh, parent rename, refresh) and the `base_title_of` unit cases.
- **Pre-fix control.** Under the old rule the record test is red, with the
  duplicated `t5_2 Deploy ⟶ next:`.
- **Files affected:** `lib/sitrep_next_sibling.py`, the record tests, aidocs.
- **Concern resolutions:** fixed (aidocs base-title sentence).
