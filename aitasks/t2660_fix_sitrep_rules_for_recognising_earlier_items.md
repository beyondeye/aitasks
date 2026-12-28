---
priority: low
priority_changed_at: 1798466477250-156a0253
priority_reasons: [edge_case, cleanup]
priority_explanation: "Only affects wording and the review's saved record. The entries concerned are follow-up tasks, which never keep a frozen agent unfinished. No lost entry is known."
priority_verified_at: 2026-12-28 16:01
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2525
followup_kind: upstream_defect
created_at: 2026-12-28 15:16
updated_at: 2026-12-28 16:01
---

## Origin

Spawned from t2525_2 during Step 8b review.

## Upstream defects

- `.claude/skills/aitask-sitrep/SKILL.md.j2:643 — the ">a" step 5 rule for items recovered from an interrupted review also matches follow-up items the harvest itself wrote`
- `.claude/skills/aitask-sitrep/SKILL.md.j2:754 — the explanation of "found=0" is wrong for identity files`

Both are about recognising an item that is already in the list by its passage.

## Diagnostic context

- **Recovered items.** An item counts as written by an earlier, interrupted attempt when its origin
  names the agent's task, it has a `capture:` pointer and `focus locate` finds every one. The
  follow-up items that the harvest of step 2 wrote a moment before meet all three. The prescribed
  wording "already written by an earlier attempt" is then false, and the review record lists them as
  its own items. Seen in several live trials.
- **`found=0`.** The text says it means "another capture's text". The files a harvest keeps to
  identify a run (`BANNER:` / `KEY:`) are not text of the capture either, and give the same answer.

## Suggested fix

Tell harvest items from review items by who wrote them (`derived=script` against `derived=agent`),
and describe `found=0` as "not in this capture". Regenerate the sitrep goldens.
