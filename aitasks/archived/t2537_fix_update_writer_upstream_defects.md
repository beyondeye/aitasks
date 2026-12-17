---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [task-workflow, git]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-14 18:08
updated_at: 2026-12-17 22:38
completed_at: 2026-12-17 22:38
---

## Origin

Spawned from t2510_1 during Step 8b review.

## Upstream defect

- .aitask-scripts/aitask_update.sh:2599 — normalize_premise_baseline checks git cat-file -e <oid>^{commit}, which peels an annotated tag object id and accepts it as a commit, and also accepts a 40-digit prefix of a 64-digit commit id in a SHA-256 repository (no exact full-id match)
- .aitask-scripts/aitask_update.sh:2396 — the followup_kind / manual_verification invariant runs after add_labels_csv_to_file (2319), so a call it refuses has already modified labels.txt
- tests/test_verification_stale.sh:406 — assert_not_contains "997" fails whenever a generated commit sha happens to contain 997 (sha-dependent flake, seen once in the sweep, passes on rerun)
- .aitask-scripts/aitask_update.sh:510 — the line-oriented parse_yaml_frontmatter skips quoted or escaped keys, so write_task_file silently drops them on any rewrite, for every field

(Line numbers are as of the t2510_1 commit; re-locate before editing.)

## Diagnostic context

t2510_1 added four integration_* frontmatter fields to aitask_update.sh and had
to harden its own paths against each of these:

- Landing SHA validation: `git cat-file -e <oid>^{commit}` accepts an annotated
  tag's object id (it peels), and `cat-file -t` accepts an abbreviated name. The
  integration helper `integration_commit_exists` (lib/integration_fields.sh) now
  resolves `rev-parse --verify --quiet "<oid>^{object}"`, requires the result to
  equal the input, then requires `cat-file -t` = commit. normalize_premise_baseline
  still has both holes (proved in scratch repos, SHA-1 and SHA-256).
- Ordering: integration stage B validation was placed before label registration
  so a refusal writes nothing; the existing followup_kind invariant was not
  moved, so a refused call still adds labels to labels.txt.
- Quoted keys: the line parser does not see `"priority": x` or
  `"integration\x5fbranch": x`; YAML does. For integration_* fields t2510_1 added
  an agreement preflight (lib/integration_fields.sh `integration_preflight`)
  that refuses a rewrite when YAML and the writer disagree; every other field
  still silently drops a quoted key on rewrite.
- The 997 flake: the assertion checks that a neighbour commit's id is absent
  from the output by a short literal that a random sha can contain.

## Suggested fix

Reuse `integration_commit_exists`'s exact-match rule in
normalize_premise_baseline; move the followup_kind invariant above
add_labels_csv_to_file; make the test assert against the neighbour's full sha;
for quoted keys, consider extending the agreement preflight to all modeled
fields (or refusing any frontmatter the line parser cannot fully model).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T17:03:35Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-17T20:31:34Z status=pass attempt=1 type=human
>
> Note: recorded-late-at-commit

> **✅ gate:review_approved** run=2026-12-17T20:31:40Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T20:38:05Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ba8c0fcae6f24eac

> **✅ gate:risk_evaluated** run=2026-12-17T20:38:05Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2537/risk_evaluated_2026-12-17T20:38:05Z-risk_evaluated-a1.log`
