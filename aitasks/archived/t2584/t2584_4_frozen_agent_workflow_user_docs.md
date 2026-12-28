---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2584_3, t2584_2]
issue_type: documentation
status: Done
labels: [sitrep, frozen_agents, documentation]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2584
implemented_with: claudecode/opus5_6
created_at: 2026-12-21 22:52
updated_at: 2026-12-28 22:06
completed_at: 2026-12-28 22:06
archival_id: arc_5a11234312194ee8
---

## Context

Part of t2584 (gap G6). It documents the guided frozen-agent workflow that
t2584_2 (the sitrep TUI Frozen tab and `FrozenAgentScreen`) and t2584_3 (the
drop-surface processing line and one eligibility wording) shipped. Read their
archived plans and the parent plan
`aiplans/p2584_sitrep_guided_frozen_agent_workflow.md` for what landed,
especially the status model, the next-action order and the decision loop.

## Key files to modify

- `website/content/docs/tuis/sitrep/how-to.md`: a new section "Process a
  Frozen Agent End to End". It covers:
  - finding the agent on the Frozen tab (`f` to find by id, window or task);
  - reading the four independent statuses;
  - that drop eligible is not the same as finished;
  - following Next: review (`v`, which resumes after an interruption) →
    triage (`t`) → decide (open the item, optionally `a` to ask, then record
    the decision with `x` and a reason) → drop from the monitor (`h`) or the
    frozen-agent viewer (`k`);
  - what `?` means and its recovery;
  - empty vs missing capture.
- `website/content/docs/tuis/sitrep/reference.md`: the Frozen tab and agent
  details, keys on the tab (`f` / `F` / `v` / `t` / `r` / `x` / Enter), the
  status, next-action and decision tables, and the scope name. Replace "To
  review an agent that has no such item (for example one frozen in the middle
  of its work), type `>a` in the sitrep agent yourself" (around lines
  425–427) with the Frozen tab route.
- `website/content/docs/workflows/sitrep.md` (around line 43): reword the `h`
  Sitrep-line paragraph. There is no "safe to drop" any more; describe the
  processing line (checking…, eligible vs finished, unknown).
- `website/content/docs/tuis/frozenagent/how-to.md` and `reference.md`: the
  drop confirm's processing line, with Cancel focused, and cross-links to the
  sitrep how-to section.
- `website/content/docs/tuis/monitor/reference.md` and
  `tuis/minimonitor/reference.md`: the `k` drop confirm's processing line.

**Gate:** the frozenagent, monitor and minimonitor docs pages have uncommitted
edits by another session. Check `git status --short <file>` before editing.

## Reference

- `aidocs/framework/documentation_conventions.md`: current-state only, no
  version history, `{{< relref >}}` for internal links;
- `aitasks/metadata/doc_update_guide.md`: reader levels and page types.

## Verification

- `cd website && python3 check_links.py --build` (mandatory);
- offer `python3 check_link_relevance.py`;
- `hugo build --gc --minify` in `website/`;
- `grep -rn 'safe to drop' website/content` should be empty.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2584_2** id=2026-12-23T17:13:40Z.b3f3080594651930c87da4ee from=t2584_2 from_verified=yes at=2026-12-23T17:13:40Z base=f32d9debacff60e5b7ce2c1303a93649027455aa base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2584_2 (landed on main): what the user docs need beyond the original plan.
> | - Each row on the Frozen tab also shows the agent's task, when it has one.
> | - `f` finds an agent by window, record id or task; `F` clears the search.
> | - `k` drops the selected agent, after a dialog, only when it is harvested and finished. An unfinished agent is discarded from the monitor or `ait frozenagent` instead.
> | - The Next row names the key that really works, so saved shortcuts can change it.

> **👁 note:read** id=2026-12-27T07:10:48Z.69160d84bc5534f127496fc7 by=t2584_4 at=2026-12-27T07:10:48Z mode=explicit ids=2026-12-23T17:13:40Z.b3f3080594651930c87da4ee

> **✉ note:t2525_2** id=2026-12-28T13:17:04Z.1cf2e89ddc11f66cc997d8a5 from=t2525_2 from_verified=yes at=2026-12-28T13:17:04Z base=0f5d47278df55e7a5269e2b5221c00cbe950ec12 base_branch=main dirty=yes host=omg16
>
> | Context from t2525_2, landed as 0f5d47278 (advisory; check against the pages).
> | 
> | - It edited two pages you own, `website/content/docs/tuis/sitrep/how-to.md` and `reference.md`: the
> |   `i` key, the priority question as an item, and the Triage tab text. It also changed
> |   `skills/aitask-sitrep.md` and `workflows/sitrep.md`. Line numbers you noted earlier may be off.
> | - An open priority question never keeps a frozen agent unfinished. The agent can be dropped with all
> |   of them open, because they live in the list. `>a` assesses only after its verdict.
> | - "The sitrep agent never commits" now has one exception: a priority the user just confirmed.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T11:00:11Z status=pass attempt=1 type=human
>
> Note: deferred

> **✅ gate:plan_approved** run=2026-12-28T14:12:24Z status=pass attempt=2 type=human

> **✅ gate:review_requested** run=2026-12-28T14:24:14Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T20:06:03Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T20:06:05Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:9a4a72add7ed2ff9

> **✅ gate:risk_evaluated** run=2026-12-28T20:06:05Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2584_4/risk_evaluated_2026-12-28T20:06:05Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T20:16:51Z status=pass attempt=1 type=human
>
> Note: archival:arc_5a11234312194ee8
