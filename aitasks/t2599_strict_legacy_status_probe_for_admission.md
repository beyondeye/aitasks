---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task_workflow, bash_scripts]
gates: [risk_evaluated]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-22 08:47
updated_at: 2026-12-22 08:47
---

## Origin

Spawned from t1343_1 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/parallel_admission_collect.py:188,298` — the default (non-strict) `probe_status_source`, which parallel admission reaches through `_STATUS_PROBE`, reports `status=ok` while silently leaving out task files it cannot read: `_read_frontmatter` swallows `OSError` and returns `{}`, and the `os.walk` at line 188 has no `onerror`, so an unreadable directory is skipped too. It also reads `status:` by splitting each line on `:` instead of parsing YAML, so a quoted (`"Implementing"`) or commented (`Implementing  # note`) status does not count as Implementing. Either way an in-flight task can be missing from the admission population, and the probe still says `ok`.

## Diagnostic context

While verifying t1343_1's plan (claims scan population), this was reproduced in a scratch tree: an unreadable `status: Implementing` task file and an unreadable child directory were both silently omitted while the probe reported `ok`. A later review showed the quoted and commented YAML forms. t1343_1 deliberately left the default mode byte-identical for existing callers and added an opt-in `probe_status_source(root, strict=True)` for the claims scan. It walks with `onerror`, parses frontmatter with `task_yaml.parse_frontmatter(require_mapping=True)`, and makes the whole probe `unavailable` (`incomplete:<n>`, failing paths in `last_status_failures`) on any read, traversal or status failure. Tests are in `tests/test_file_claims.py` (`StrictEnumerationTests`, `StrictStatusScalarTests`). Those tests also pin the legacy results, one fixture at a time, as negative controls. A fix here must update those controls deliberately.

## Suggested fix

Decide whether admission should take the strict reader, or a YAML-correct reader that still fails closed for the admission verdict (an unavailable status source should lower the verdict, not drop the task). Then update the legacy-result controls in `tests/test_file_claims.py` and the `tests/test_parallel_admission*.py` expectations together.
