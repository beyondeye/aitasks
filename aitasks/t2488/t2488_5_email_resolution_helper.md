---
priority: low
effort: low
depends: []
issue_type: refactor
status: Ready
labels: [task-workflow, skills]
gates: [risk_evaluated]
anchor: 2464
created_at: 2026-12-10 10:09
updated_at: 2026-12-10 10:09
---

## Goal

Move SKILL.md Step 4 email resolution (~55 lines, including Jinja branches for
`default_email`) into a helper. Estimated saving ~40 procedure lines.

## Behaviour to preserve

Order: task `assigned_to`, then `userconfig.yaml` `email:`, mismatch → ask;
then profile `default_email` (`userconfig` → userconfig, else first of
`emails.txt`; `first` → first of `emails.txt`; literal address); otherwise
ask with the `emails.txt` list. Then the userconfig sync check and its skip
conditions.

## Output

`EMAIL:<e>|<source>`, `ASK_MISMATCH:<assigned>|<userconfig>`,
`ASK_CHOOSE:<comma list>`, plus `USERCONFIG_SYNC:offer|skip`. The prompts stay
in SKILL.md. A helper verb writes userconfig on "Yes".

## Verification

One test per branch, with and without each file; profile values `userconfig`,
`first`, literal, absent.
