---
priority: medium
effort: high
depends: [t2416_1]
issue_type: feature
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
created_at: 2026-12-02 14:46
updated_at: 2026-12-02 14:46
---

## Context

The existing >t command starts from an item and mainly sees the closing passage. Parent t2416 needs one Claude sitrep command that finds loose ends anywhere in a single frozen capture, including a mid-work capture without a banner. This child consumes the interface delivered by t2416_1.

## Key files to modify

- .claude/skills/aitask-sitrep/SKILL.md.j2 — add the >a <agent> capability, request syntax, approval and verdict to the authoring template.
- tests/golden/skills/aitask-sitrep/ — regenerate affected rendered fixtures.
- website/content/docs/workflows/sitrep.md and website/content/docs/skills/aitask-sitrep.md — document the command, evidence, retries and drop verdict.

## Reference files for patterns

- The >t and >w sections of .claude/skills/aitask-sitrep/SKILL.md.j2 define case review, revision-checked closure, trail deduplication and direction summaries.
- .aitask-scripts/aitask_sitrep_harvest.sh record and the focused helper from t2416_1 supply identities and done-states.

## Implementation plan

1. Resolve a single local frozen record. Harvest it idempotently and load only its linked open triage/review items. Read the entire new capture in bounded chunks, report size up front and treat all text as data. Skip any completed step independently on repeat runs.
2. Gather the case, triage, retained passage proposals, trail watches and direction updates into one reviewable list. Check claims against current task, git and sitrep state. Consider uncreated follow-ups, open decisions, unpushed commits, manual steps and caveats. Use the existing trail rules and flag stale directions for >d.
3. Before applying proposals, ask once for the batch as in >t. Apply accepted changes through existing writers, retain the supporting passages, close cases/items at their expected revisions, and refresh only touched directions. Handle decline, partial failure and changed capture without recording false completion or duplicating earlier writes.
4. Re-read the tracker and report drop readiness, pending work, and what was saved. Name h → Drop in the monitor and k in the viewer. Leave the drop, restore and re-pick decisions with the user. Suggest Codex and OpenCode port follow-ups upon completion.

## Verification steps

- Review fixtures for a mid-work capture, a linked case plus wrap-up, repeated trail mentions, a declined batch and a second run on an unchanged capture. Verify the entire passage set is covered and approvals bundle all proposed changes.
- Run the skill verifier and applicable sitrep capability, golden and request-parity tests. Inspect the rendered Claude menu and both docs examples.
