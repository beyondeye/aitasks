---
Task: t2584_4_frozen_agent_workflow_user_docs.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Sibling Tasks: aitasks/t2584/t2584_1_frozen_processing_status_core.md, aitasks/t2584/t2584_2_sitrep_tui_frozen_tab_and_agent_details.md, aitasks/t2584/t2584_3_frozen_drop_surfaces_processing_line.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_*_*.md
Base branch: main
Output branch: main
---

# t2584_4 — User docs for the guided frozen-agent workflow

Document what t2584_2 and t2584_3 shipped: read their archived plans first,
and describe the behaviour as it landed, not as it was planned.

## Files to change

- `website/content/docs/tuis/sitrep/how-to.md`
- `website/content/docs/tuis/sitrep/reference.md`
- `website/content/docs/workflows/sitrep.md`
- `website/content/docs/tuis/frozenagent/how-to.md`
- `website/content/docs/tuis/frozenagent/reference.md`
- `website/content/docs/tuis/monitor/reference.md`
- `website/content/docs/tuis/minimonitor/reference.md`

## Step 0 — Gate

`git status --short` on the files above. The frozenagent, monitor and
minimonitor pages carried foreign edits at planning time; wait for them and
re-read.

## Steps

1. `sitrep/how-to.md`: add the section "Process a Frozen Agent End to End".
   It covers:
   - find (the Frozen tab; `f`);
   - the four statuses;
   - eligible ≠ finished;
   - Next: review `v` (resume after an interruption), triage `t`, decide
     (open the item; `a` to ask; `x` plus a reason to record the decision);
   - drop via `h` / `k`;
   - `?` with its recovery;
   - empty vs missing capture.
2. `sitrep/reference.md`: the Frozen tab, the agent details, the keys on the
   tab, the status, next-action and decision tables, and the scope
   `sitrep_tui.frozen`. Replace the "type `>a` yourself" sentence (around
   lines 425–427) with the Frozen tab route.
3. `workflows/sitrep.md` (around line 43): describe the processing line
   instead of "safe to drop".
4. `frozenagent/how-to.md` and `reference.md`: the drop confirm's processing
   line (checking…, eligible vs finished, Cancel focused), plus `{{< relref >}}`
   links to the sitrep how-to.
5. `monitor/reference.md` and `minimonitor/reference.md`: the `k` drop
   confirm line and the `h` processing line.

Follow `aidocs/framework/documentation_conventions.md` (current state only)
and `aitasks/metadata/doc_update_guide.md`.

## Verification

- `cd website && python3 check_links.py --build` (mandatory);
  `hugo build --gc --minify`; offer `python3 check_link_relevance.py`.
- `grep -rn 'safe to drop' website/content` should be empty.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- Docs drifting from the shipped behaviour · severity: low · → mitigation: none (written from the archived sibling plans, plus the link check)

## Step 9

Commit `documentation: Document the guided frozen-agent workflow (t2584_4)`,
then archive via the shared workflow's Step 9.
