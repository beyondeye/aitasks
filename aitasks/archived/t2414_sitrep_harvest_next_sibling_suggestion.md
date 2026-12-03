---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: []
issue_type: feature
status: Done
labels: [sitrep, task_workflow, monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 11:21
updated_at: 2026-12-03 09:06
completed_at: 2026-12-03 09:06
---

## Goal

When sitrep harvests the wrap-up of a **child task** (`t<P>_<N>`), record which
sibling should be picked next as a sitrep item. The wrap-up arrives either as a
frozen agent's capture (`harvest record`, reached by the monitor's `h`) or as
the workflow-end pipe (`harvest banner`). Today the "Next Sibling" suggestion
lives only in the monitor (`n` in `ait monitor`, `pick_next_for_own` in
minimonitor). It is computed live from the followed pane, so closing a finished
or frozen agent's window loses it. Sitrep exists so those windows can be closed
without losing their follow-up information, and the next sibling is part of it.

**Source priority (user decision):** the suggestion is the **implementing
agent's own suggestion** when one is available. The "mechanical" pick, computed
from task status and hard dependencies like the monitor's, is used only when no
agent suggestion is available.

## Current state (explored)

- `lib/sitrep_harvest.py` `Harvest.wrapup()`: a Complete banner adds one
  `kind=task` item per follow-up token (`followup()`, group `next`). A Stopped
  banner with outcome `in-flight` / `ready` / `split` adds an item for the task
  itself (`stopped_self()`). `created()` adds items for `Created:` lines. Nothing
  looks at siblings.
- The banner grammar (`FIELD_LABELS`, `JOINED_LABELS`, `FIRST_RE`/field regexes,
  `parse_banners`, `_interpret`, `assess`) is pinned against
  `.claude/skills/task-workflow/workflow-end.md` by `tests/test_sitrep_harvest.py`,
  so a banner change fails that test until both sides agree.
- The mechanical next-sibling logic exists only in `monitor/monitor_core.py`:
  `find_next_sibling` (the lowest-numbered Ready sibling, excluding the current
  one) and `find_ready_siblings` (Ready siblings + blocking sibling ids, decided
  by the shared `lib/dep_resolution` core). `lib/` must never import the monitor
  package (see `aidocs/framework/sitrep.md`, Components).
- Refresh (`lib/sitrep_refresh.py`) already re-checks every `kind=task` item with
  ref `t<N>_<M>`. It stays `open` with the live status while the task is Ready or
  Implementing, and goes `done` on Done, archived or Folded. A next-sibling item
  therefore needs **no new refresh rule**. Writer-side dedup by ref
  (`Store.add` → `EXISTS:`, `Harvest._known`) prevents a duplicate when the
  sibling already has an item.
- The sitrep skill's `>p` eligibility rule treats stored groups and items as
  advisory, never as evidence. The new item is advisory in the same way.

## Proposed design

1. **Agent suggestion: a new optional Complete banner line.** In
   `.claude/skills/task-workflow/workflow-end.md` (Complete section), for a child
   task whose parent still has pending children, the agent adds
   `  next sibling: t<P>_<M> — <one-line reason>`. It chooses with what it just
   learned (its plan's "Notes for sibling tasks", the shared code it created,
   which sibling the work unblocks). When nothing sensible is left it writes
   `none`. The line is omitted for parent tasks and when the archive printed
   `PARENT_ARCHIVED:`. Decide during planning whether the pickweb alternate
   outcome carries it too.
2. **Harvest parses it** as a new banner field: `FIELD_LABELS`,
   `JOINED_LABELS[COMPLETE_KIND]`, the field regex, `_interpret`, and `assess`.
   Under the per-occurrence pairing rule, a present but malformed
   `next sibling:` token is a review reason. Decide whether the field takes part
   in the canonical banner (`Banner.canonical`, `sitrep banner v1`). That
   canonical hex links related triage items and checks marker consistency, so
   adding a field must not break matching of already-harvested runs. If it
   does, version the header.
3. **Validate the agent's suggestion** at harvest: it must be a sibling under
   the same parent (`t<P>_<M>`, `M != N`), its task file must exist, and its
   status must be `Ready`. If the check fails, emit
   `HARVEST_WARN:<src>|next_sibling_invalid:<token>` and fall back to (3a).
   An explicit `none` is respected (no fallback).
   3a. **Mechanical fallback.** Extract the sibling scan from `monitor_core`
   into a shared `lib/` helper (e.g. `lib/task_siblings.py`) that the monitor
   and harvest both call. The monitor's current behaviour stays byte-identical,
   proven by its existing tests. Harvest prefers the lowest-numbered Ready
   sibling with no blocking dependency. When every Ready sibling is blocked, it
   takes the lowest-numbered one and names its blockers.
4. **The item.** Write it through `Store.add`: `kind=task`, ref `t<P>_<M>`,
   `state=open`, `checked_now=True`. Its title is like
   `t<P>_<M> <name> — next sibling after t<P>_<N>`, plus a `(suggested by
   agent)` or `(mechanical pick)` suffix, and the blockers when there are any.
   Its context background states the provenance and the agent's reason. Its
   sources are the task file, the banner passage pointer and the commit, and it
   relates to the triage question. Decide the group during planning: `now` for
   an unblocked agent pick, otherwise `next`.
5. **Nothing is added** when the parent was archived, when no Ready sibling is
   left, or for a non-child task. A Stopped `split` (a parent that was just
   decomposed) could suggest its first child the same way. This is optional:
   decide during planning, since `split`'s `next:` line already names
   `/aitask-pick <parent>_1`.

## Touchpoints

- `.claude/skills/task-workflow/workflow-end.md` (+ the `.md.j2` sources if it
  is templated; regenerate goldens per
  `aidocs/framework/skill_authoring_conventions.md`; run
  `./.aitask-scripts/aitask_skill_verify.sh`).
- `.aitask-scripts/lib/sitrep_harvest.py` (grammar, validation, item).
- New `.aitask-scripts/lib/task_siblings.py` (or similar) +
  `.aitask-scripts/monitor/monitor_core.py` (delegate to it).
- Tests: `tests/test_sitrep_harvest.py` (grammar pin, agent pick, invalid pick
  → warn + fallback, `none`, parent archived, non-child, dedup with an existing
  follow-up item), `tests/test_sitrep_harvest.sh`, plus the monitor's
  next-sibling tests unchanged.
- Docs: `aidocs/framework/sitrep.md` (harvest items, the banner field),
  `website/content/docs/workflows/sitrep.md` and the sitrep TUI/skill pages.
- The sitrep skill (`.claude/skills/aitask-sitrep/SKILL.md.j2`) may mention that
  next-sibling items carry their provenance. Suggest port tasks for the other
  agents' skill trees if a skill changes.

## Related

- t2182 (harvest other agents' captures): adding a banner field widens the
  grammar its heuristics must cover. Send it a note once this lands.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-02T17:02:32Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-03T06:58:33Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-03T07:06:56Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:c42158a2feca4dd1

> **✅ gate:risk_evaluated** run=2026-12-03T07:06:56Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2414/risk_evaluated_2026-12-03T07:06:56Z-risk_evaluated-a1.log`
