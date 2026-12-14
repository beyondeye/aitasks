---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [task_workflow, claudeskills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2392
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-13 12:53
updated_at: 2026-12-14 17:42
completed_at: 2026-12-14 17:42
---

## Origin

Spawned from t2493 during Step 8b review.

## Upstream defect

- `tests/lib/headless_release_fixture.sh:29 — hr_build_release_checkout runs git -C "$out" add -A (and commit) with inherited git repository selectors (GIT_INDEX_FILE, GIT_DIR, ...) left in place, so a caller with GIT_INDEX_FILE set gets its own index overwritten (reproduced: exit 0, a caller-only staged entry removed); its other user, tests/test_headless_prerender_delivery.sh, does not clear them`

## Diagnostic context

During t2493's review, the user reproduced the hazard in a two-repository setup.
I reproduced it again: with `GIT_INDEX_FILE` pointing at another repository's
index, `hr_build_release_checkout "$PWD" <scratch>` exited 0. Afterwards that
repository's index no longer held its staged-only entry, because the fixture's
`git -C <scratch> add -A` and commit wrote to the inherited index, not the
scratch checkout's own.

`enter_scratch_cwd` (`tests/lib/scratch_cwd.sh`) does not catch this. Its
`git -C <dir> rev-parse --git-dir` check passes when only `GIT_INDEX_FILE` is
set. With an inherited absolute `GIT_DIR` the check sees a repository, so the
test exits there instead.

t2493 fixed only its own new test, `tests/test_remote_rerender_prerender_clean.sh`.
Before any git call, including `enter_scratch_cwd`, it unsets every name that
`git rev-parse --local-env-vars` lists, and refuses to run if that listing fails
or is empty. Verified with a hostile `GIT_INDEX_FILE` and with an absolute
`GIT_DIR` pointing at a disposable repo: 50/50 pass, and the caller repo is
byte-identical afterwards. The shared helper and
`tests/test_headless_prerender_delivery.sh` are unchanged.

## Suggested fix

Clear the selectors inside `hr_build_release_checkout` itself (run its git calls
under `env -u` for each `git rev-parse --local-env-vars` name, or unset them in
a subshell), or have the helper refuse to run when any are set. Then add the same
clearing before `enter_scratch_cwd` in `tests/test_headless_prerender_delivery.sh`.
Also consider whether `enter_scratch_cwd` should do it for every test. Add a
regression: set `GIT_INDEX_FILE` to a disposable repo's index, run the helper,
and assert that index is unchanged.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T20:44:39Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-14T14:15:33Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-14T15:42:47Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:1cd5fb8c23106106

> **✅ gate:risk_evaluated** run=2026-12-14T15:42:47Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2511/risk_evaluated_2026-12-14T15:42:47Z-risk_evaluated-a1.log`
