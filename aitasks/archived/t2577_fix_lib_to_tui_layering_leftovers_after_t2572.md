---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2528
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-17 23:49
updated_at: 2026-12-21 10:48
completed_at: 2026-12-21 10:48
archival_id: arc_34637f4a194f2b61
---

## Origin

Spawned from t2572 during Step 8b review.

## Upstream defect

- `.aitask-scripts/monitor/frozen_fleet_dialog.py:64 — style token "bold bright_blue" is unparsable by Textual, so tests/test_textual_markup_colours.py fails at HEAD (committed in 7fb93df56, t2570; unrelated to t2572)`
- `.aitask-scripts/lib/agent_restore.py:179 — lib/ modules import TUI packages in package form (also agent_freeze.py:78,98, agent_frozen_ops.py:80, agent_reopen.py:131, pane_state_probe.py:58 → monitor.monitor_core; section_viewer.py:33 → brainstorm), layer inversions invisible to scan_dir in tests/test_no_lib_to_tui_import.sh`
- `aidocs/framework/monitor_idle_and_prompt_detection.md:9 — still points at monitor/prompt_patterns.py / monitor/ansi_utils.py, now alias shims (also :41, :189; shadow_agent.md:294, :2015; lib/workflow_phase.py:260; monitor/monitor_core.py:272); skipped because other sessions hold uncommitted edits there, to be repointed to lib/agent_prompt_patterns.py / lib/ansi_strip.py once they commit`

Line numbers are as of commit 8aa0e8148. Re-check them before editing, because the
files in the third bullet had uncommitted edits from other sessions at that time.

## Diagnostic context

t2572 moved `monitor/prompt_patterns.py` → `lib/agent_prompt_patterns.py` and
`monitor/ansi_utils.py` → `lib/ansi_strip.py`. The old paths remain as
`sys.modules` alias shims, so every importer gets the same module object. This
repaid the `lib/shadow_approval.py` → `monitor/` sys.path inversion that made
`tests/test_no_lib_to_tui_import.sh` fail. The task surfaced three leftovers:

1. **Markup token.** The full Python suite failed
   `tests/test_textual_markup_colours.py::MarkupColourScanTests::test_no_unparsable_style_token_outside_the_waivers`
   on `frozen_fleet_dialog.py:64` (`"gone": "bold bright_blue"`). Textual's
   markup parser does not accept `bright_blue`, so the span is silently inert.
   The failure is not caused by t2572. It reproduces when the test runs alone.
2. **Package-form reach-ups.** The guard's `scan_dir` detects only `sys.path`
   manipulation naming a TUI directory. A package-form
   `from monitor.monitor_core import …` needs only the scripts root on the path,
   so these lib modules still depend on monitor/brainstorm undetected. t2572 added
   a narrow AST guard (Test 8) scoped only to its own three repaid files, so these
   are documented as out of scope in the test header.
3. **Stale pointers.** Four files on t2572's pointer sweep were dirty with other
   sessions' uncommitted work and were skipped, so path-scoped commits would not
   publish that work. Their mentions still resolve, since the old paths now hold
   the shims, but they name the alias rather than the canonical file.

## Suggested fix

1. Change the token to one Textual parses (for example `bold blue` or a `$accent`-style
   variable), matching the dialog's other states. Then re-run the markup colour test.
2. Decide per module whether to move the depended-on monitor_core pieces down into
   lib/ (the t1217/t1235/t2572 pattern) or allowlist them explicitly. Then widen the
   Test 8 AST guard lib-wide, keeping a negative control and the scanner-exit-status
   check.
3. Once those files are clean, repoint the mentions to `lib/agent_prompt_patterns.py` /
   `lib/ansi_strip.py`. Verify with
   `git grep -nE 'monitor/(prompt_patterns|ansi_utils)\.py' -- . ':!aitasks' ':!aiplans'`.
   The only hits that should remain are the shim docstrings, the shim test, and
   historical mentions.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-18T10:59:09Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-18T11:35:42Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T07:33:22Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T08:48:06Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:08686dc5c8ff8bf6

> **✅ gate:risk_evaluated** run=2026-12-21T08:48:06Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2577/risk_evaluated_2026-12-21T08:48:06Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T08:48:45Z status=pass attempt=1 type=human
>
> Note: archival:arc_34637f4a194f2b61
