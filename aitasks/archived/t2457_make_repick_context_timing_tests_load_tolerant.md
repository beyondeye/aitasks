---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [frozen_agents, session_persistence]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
folded_tasks: [2643]
assigned_to: dario-e@beyond-eye.com
anchor: 2392
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-08 11:01
updated_at: 2026-12-28 11:24
completed_at: 2026-12-28 11:24
archival_id: arc_976d294e51ae1fe3
---

## Origin
Spawned from t2392_2 during Step 8b review.

## Upstream defect
- `tests/test_repick_context.py:697` — `CleanupTokenTests::test_collision_during_publish_stall`
  waits a fixed `wait_for(mark.exists, 4.0)` wall clock for the publish child to
  reach its stall, under the same short `BUDGET` the build itself runs in.
- `tests/test_repick_context.py:1050` — `SweepTests::test_failed_rollback_leaves_the_entry_ineligible`
  is time-sensitive in the same way.

Both are t2392_1's tests. Under the Python runner's default parallel lane
(`-n 4 --dist loadfile`) each failed intermittently (about one run in five in
the t2392_2 session: `1 failed, 865 passed`), while `tests/test_repick_context.py`
alone passed 57/57 in five consecutive isolated runs.

## Diagnostic context
From the t2392_2 plan (`aiplans/archived/p2392/p2392_2_*.md`, Final Implementation
Notes → Issues encountered):
- Neither `.aitask-scripts/lib/repick_context.py` nor `tests/test_repick_context.py`
  was modified by t2392_2; the failures reproduce only under parallel load.
- Earlier in the same session the SweepTests failure also showed up in a single
  checkout because of a stale `__pycache__/repick_context.cpython-314.pyc`
  (same-second mtime as the source). That cause was ruled out for the later
  failures — the cache had been deleted — so these are load-dependent timing.

## Suggested fix
Make the waits load-tolerant: derive stall/marker deadlines from the test's
seam delays (e.g. wait as long as the injected delay allows, not a fixed 4 s),
widen `BUDGET` where the test only needs "the child reached the stall", and
assert ordering through markers rather than elapsed time. Verify with several
runs of `bash tests/run_all_python_tests.sh` under the default 4-worker lane.

## Merged from t2643: fix repick context test stray git flake


## Origin

Spawned from t2584_3 during Step 8b review.

## Upstream defect

- `tests/test_repick_context.py:807 — a test can fail with store_in_repo when a .git entry briefly exists in the suite's shared temp directory or a parent of it (seen once in two full runs with 10 workers; passes alone 4 of 4; what creates the entry was not found)`

## Diagnostic context

- The failure was `PrepareContextTests::test_stalled_build_publishes_capture_then_discards`: expected `(True, "capture")`, got `(False, "store_in_repo")`.
- `.aitask-scripts/lib/repick_context.py` (near line 229) walks from the store's real path up to `/` and returns `store_in_repo` when any ancestor holds a `.git` entry. That refusal is correct for the product.
- The fixture's store appears to live under the suite's shared `TMPDIR`, so another test or process that briefly creates a `.git` in that directory or in `/tmp` would trigger the refusal. This is inferred from the code: the `.git` entry itself was not observed.
- One full run passed with 6 workers; the failing one used 10. The new tests of t2584_3 were checked with inotify and create no such entry.

## Suggested fix

Find the test that creates `.git` directly in the shared temp root (an inotify watch on `$TMPDIR` and `/tmp` during a full run shows it) and give it its own directory. Do not weaken the `store_in_repo` check.

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t2643** (`t2643_fix_repick_context_test_stray_git_flake.md`)

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2524_4** id=2026-12-23T06:43:11Z.57492725fbcfc31974c2a946 from=t2524_4 from_verified=yes at=2026-12-23T06:43:11Z base=5f6709d50a758aee8698409b30d72d582356fa7e base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2524_4, which did not touch the repick code. `CleanupTokenTests::test_after_rename_timeout_removes_this_attempts_handoff` also failed intermittently on 2026-12-22, in two ways:
> | - in a full 4-worker run: `prepare_context` returned `store_in_repo` instead of `publish_timeout`;
> | - run alone while that suite was still going: the 6 s `wait_for` for the handoff cleanup ran out.
> | Afterwards it passed 3 of 3 on that tree and 9 of 9 on a clean HEAD checkout.
> | 
> | For `store_in_repo`: a `/tmp/.git` was seen to exist and was gone moments later. The store check refuses any ancestor with a `.git`, so something briefly creating one in /tmp would explain it. That is a guess: I did not find what creates it, and longer timeouts would not fix that case.

> **👁 note:read** id=2026-12-27T08:22:29Z.b9296e4250c9c6686e574625 by=t2457 at=2026-12-27T08:22:29Z mode=explicit ids=2026-12-23T06:43:11Z.57492725fbcfc31974c2a946

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-27T10:48:09Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-27T12:30:19Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T09:10:11Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T09:24:49Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:892507e1a981ee06

> **✅ gate:risk_evaluated** run=2026-12-28T09:24:49Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2457/risk_evaluated_2026-12-28T09:24:49Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T09:25:15Z status=pass attempt=1 type=human
>
> Note: archival:arc_976d294e51ae1fe3
