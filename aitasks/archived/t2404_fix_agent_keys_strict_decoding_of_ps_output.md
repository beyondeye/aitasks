---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [monitor]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-11-30 15:38
updated_at: 2026-12-03 12:55
completed_at: 2026-12-03 12:55
---

## Origin

Spawned from aitasks_go#t47_3 (the Go port of the monitor classifier and of
`lib/agent_keys.py`) during its Step 8b review. Verified by execution at aitasks
commit `72bdd15db100fcb8a344f167ac12e23363e47589`; `lib/agent_keys.py` is unchanged
from that commit to `3f3727f75`.

## Upstream defect

- `.aitask-scripts/lib/agent_keys.py:104 — _own_command (and _child_commands, line 135) run ps / pgrep with text=True, which decodes the output strictly; a command name that is not valid UTF-8 raises UnicodeDecodeError, which their "except (OSError, subprocess.SubprocessError)" does not catch. agent_key_from_pane is evaluated as an argument of _classify_one in monitor_core._classify_batch, outside its try, so the error leaves the batch and fails the whole tick`

## Diagnostic context

- Both functions document that every failure returns `""` / `[]` ("the caller treats
  it as try the next rung" / "unresolved"). A decoding error is the one failure that
  does not: `UnicodeDecodeError` is a `ValueError`, neither an `OSError` nor a
  `subprocess.SubprocessError`.
- Reproduction (one stand-in `ps` on `PATH` that prints the byte `FF` and a newline):
  - `agent_keys._own_command(1)` raises `UnicodeDecodeError: 'utf-8' codec can't decode
    byte 0xff in position 0`.
  - `agent_keys.agent_key_from_pane("node", 1, "%1")` raises the same.
  - `monitor_core._classify_batch([(pane, "x", "stripped")], [])` raises the same: in
    `_classify_batch` (line 446) the `agent_key_from_pane(...)` call is an argument of
    `_classify_one`, so it runs before `_classify_one`'s own `try`. "One malformed pane
    degrades to raw content instead of dropping the whole refresh" does not hold for
    this failure: one pane whose process (or child process) has such a name fails the
    whole classified capture, on every tick for which its lookup is due.
- A process name is arbitrary bytes on Linux (`prctl(PR_SET_NAME)`, or an executable
  whose file name is not UTF-8), so `ps -o comm=` can print such a name. Whether
  `ps` escapes it depends on the procps version and the locale; this was not surveyed.
- The Go port reads the output as bytes, so it answers "unresolved" there. That
  difference is listed as a residual in
  `aitasks_go:goengines/internal/monitord/agentkeys/doc.go`.

## Suggested fix

Decode leniently in the three `subprocess.run` calls (`errors="replace"` or
`"surrogateescape"`), or catch `ValueError` beside the two exception types, so an
undecodable name is "unresolved" like every other failure. Add a test with a stand-in
`ps` that prints an invalid byte, at the `_own_command`, `_child_commands` and
`_classify_batch` levels.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-03T07:54:34Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-03T10:32:57Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-03T10:55:03Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:569ad59532d7dc23

> **✅ gate:risk_evaluated** run=2026-12-03T10:55:03Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2404/risk_evaluated_2026-12-03T10:55:03Z-risk_evaluated-a1.log`
