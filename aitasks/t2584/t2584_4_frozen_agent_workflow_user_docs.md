---
priority: medium
effort: medium
depends: [t2584_3, t2584_2]
issue_type: documentation
status: Ready
labels: [sitrep, frozen_agents, documentation]
gates: [risk_evaluated]
anchor: 2584
created_at: 2026-12-21 22:52
updated_at: 2026-12-21 22:52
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
