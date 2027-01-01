---
priority: low
priority_changed_at: 1798798399993-5739784a
priority_reasons: [edge_case, user_facing]
priority_explanation: "The too-high skill count is only a wrong number in setup's output. The halfway stop needs a stored OpenCode copy missing its skills folder, which releases always ship, so only a damaged copy triggers it."
priority_verified_at: 2027-01-01 12:13
effort: low
depends: []
issue_type: bug
status: Ready
labels: [skills, opencode, setup]
gates: [risk_evaluated]
anchor: 2365
followup_kind: upstream_defect
created_at: 2027-01-01 07:40
updated_at: 2027-01-01 12:13
---

## Origin

Spawned from t2381 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_setup.sh:5855 — setup_opencode's "Found N OpenCode skill wrappers" count runs find over every staged SKILL.md, rendered and closure dirs included, so it overstates what the wrapper loop installs (review concern 6, follow-up disposition); with only aitasks/metadata/opencode_commands/ staged and no opencode_skills/, that find fails under set -e/pipefail and setup exits before the OpenCode delivery: count eligible wrappers only, and only when their staging dir exists`

## Diagnostic context

t2381 made the wrapper loop in `setup_opencode` skip rendered `*-` dirs (the headless
sync delivers those whole), so the count printed before the loop and the number of
wrappers actually installed now differ by the rendered and closure dirs. Review of
t2381 also found that the `find "$staging_skills" ... | wc -l` pipeline runs
unconditionally; when the release staged `opencode_commands/` but no
`opencode_skills/`, `find` exits non-zero, and under `set -euo pipefail` setup stops
inside `setup_opencode`. `setup_opencode_agent` then never reaches
`_setup_deliver_headless_prerenders opencode`.

## Suggested fix

Count with the same filter as the install loop (`aitask-*`, not `*-`), and only when
the staging dir exists (otherwise report zero or skip the message). Add a test with
`opencode_commands/` staged and `opencode_skills/` absent that asserts setup reaches
the OpenCode delivery, and that the printed count equals the wrappers installed.
