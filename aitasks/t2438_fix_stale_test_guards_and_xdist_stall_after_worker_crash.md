---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [monitor, task_workflow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2414
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 09:17
updated_at: 2026-12-07 21:53
---

## Origin

Spawned from t2426 during Step 8b review.

## Upstream defect

- `tests/test_shadow_disposition_surfaces.py` SITES — the anchor `### Review the implementation` in `website/content/docs/workflows/shadow-agent.md` matches 0 lines after a heading rename. The test fails on HEAD.
- `.aitask-scripts/monitor/minimonitor_app.py:4085` — `_publish_filter_loop` runs `set-option -s` with no `-t`, which `tests/test_control_routed_explicit_targets.py` flags. It fails on HEAD and was not in t2426's diff.
- `.aitask-scripts/lib/doc_review_record.py` (and `aitask_skill_verify.sh`, which another session had dirty) — they write under `aitasks/metadata` but are not classified in `tests/test_metadata_writer_inventory.py`. The test fails on HEAD.
- `tests/run_all_python_tests.sh` (pytest-xdist lane) — after worker gw0 crashed ("node down: Not properly terminated" during `test_sitrep_request_delivery.py::PrecheckTests`), the run stalled at 99% for over an hour with idle workers and never reached the serial carve-out. Observed once, under load.

Line numbers and the dirty-file reading are as of 2026-12-06 (commit a52f4176b). Re-check each one before acting; another task may already have fixed it.

## Diagnostic context

t2426's full Python suite (`bash tests/run_all_python_tests.sh`, after its Change Request 2) reported 7 failures, none in t2426's change:

- 3 still fail on HEAD and are reproducible alone: `test_shadow_disposition_surfaces` ×2 (assertion text: "heading anchor '### Review the implementation' matched 0 lines (expected exactly 1). A heading was renamed, removed, or duplicated — update SITES"), `test_control_routed_explicit_targets` (`('untargeted', 'monitor/minimonitor_app.py', 4085, "_publish_filter_loop: no -t in ['set-option', '-s', MINIMONITOR_FILTER_OPTION, value]")`) and `test_metadata_writer_inventory` (`['.aitask-scripts/aitask_skill_verify.sh', '.aitask-scripts/lib/doc_review_record.py']` unclassified).
- 3 sitrep tests failed only under load and pass alone (12 OK): `test_sitrep_request_delivery.py::PrecheckTests::test_a_write_during_readiness_is_caught_with_the_real_store` and `test_sitrep_tui_requests.py::SavedShortcutTests` ×2. The PrecheckTests failure is the one that crashed worker gw0.
- After the crash, xdist printed "replacing crashed worker gw0". The two remaining workers then sat at 0% CPU, with every started test reported. The run never finished, and the serial carve-out (6 live modules) never ran. It had to be stopped. The modules it never reached all passed when run alone.

## Suggested fix

- Update the SITES anchor to the renamed heading in `shadow-agent.md`.
- Give `_publish_filter_loop`'s `set-option -s` an explicit target, or allowlist it in the routed-targets test with a reason (`-s` is server-scoped).
- Classify `doc_review_record.py` (and `aitask_skill_verify.sh`, once its owner lands) in the metadata writer inventory.
- For the stall: reproduce with a worker crash under `-n 4 --dist loadfile`. Consider a per-test timeout, or a runner watchdog that fails the lane instead of hanging.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T19:53:18Z status=pass attempt=1 type=human
