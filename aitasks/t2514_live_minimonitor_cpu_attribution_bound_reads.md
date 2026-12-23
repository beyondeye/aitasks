---
priority: medium
effort: high
depends: []
issue_type: performance
status: Ready
labels: [minimonitor, monitor, performance]
gates: [risk_evaluated]
anchor: 2034
followup_kind: carry_over
created_at: 2026-12-13 15:48
updated_at: 2026-12-13 15:48
---

## Origin

Carry-over from t2484, which was closed as partial on 2026-12-13. Its method, self-test and isolated benchmark are complete and committed (commit 89cd85c6a, `aidocs/benchmarks/monitor_cpu/`); no live window was captured. Read `aidocs/benchmarks/monitor_cpu/results_t2484.md`, section "Open before any live capture", first.

## Context

A subscribed minimonitor used about 1.5% of a core on 2026-12-07/09 (77-90 instances, 1-minute load 14-36). The synthetic workload reproduces 0.34-0.68%. On 2026-12-13 the live monitors used 0.40% each in a quiet state. What the live CPU is spent on is still unmeasured.

t2484's privileged sampler (`live_capture.py`) refuses live mode. Its stack reads use the standard library's `_remote_debugging.RemoteUnwinder`, which reads the target's memory by pid number, when it is constructed and in every read. Handle checks and a pid-cursor guard narrow the window in which a reused pid number could be read, but nothing binds the read to the selected process. Five review rounds on patches did not settle this; it is a design question.

## Acceptance criterion

**The first memory read and every later one are bound to the selected process.** No memory of any process is read through a pid number.

## Order of work

1. **Design first, reviewed before any sampler code is written.** State how the reads are bound and what remains unbound, if anything. Known facts from t2484:
   - A descriptor on `/proc/<pid>/mem` opened through a held `/proc/<pid>` directory handle (`openat`) is bound by the kernel to that process.
   - A seccomp filter in the sampler that makes `process_vm_readv` answer ENOSYS makes the system unwinder (CPython 3.14.10) open `/proc/<pid>/mem` once and read through that descriptor (probed on a throwaway child: 2000 of 2000 reads, 0.005 ms each). This does **not** meet the criterion: the unwinder opens the descriptor and reads debug data by pid number at construction.
   - A reader that takes the descriptor from the handle would meet it. None exists in the standard library; writing one means reading interpreter, thread, frame and asyncio task structures from the debug offsets.
   - Consider whether stack reads are needed at all: burst CPU per thread from `schedstat` is measured through the handle and needs no memory read.
2. Only after the design is accepted: change the sampler, repeat the self-test and the isolated benchmark on the final bytes, and have the root-run file reviewed.
3. Live windows, read-only on the host, as planned in t2484 (archived plan, steps 5-7): thinking_backend, then thinking_app, then this checkout once its monitors run one proven code revision.

## Also open

- `live_series.py sizes` counts a project's monitors over all code revisions and can list a window that `assign` refuses; `assign` picks the revision with the largest group before counting the monitors still unsampled there, so it can refuse when a smaller revision is feasible. Both need one feasibility rule per revision.
- The self-test's accounting tolerance (1% or 3 ms against the fixture's own clock) is close to the fixture clock's noise: one miss in 96 process-levels in one full run.

## Constraints

- Read-only on the live host: never restart or signal the user's monitors or status servers without asking.
- Nothing runs as root except a reviewed, root-owned copy of the capture file, run by the user.
- State every figure with its window, instance count and load; say which causes were not separated.
- Findings go to the owning tasks (t2421, t2445, t2224, t2352, t2485, t2223) as notes.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2610** id=2026-12-23T07:33:04Z.79f835b5ee539e27325a3ec9 from=t2610 from_verified=yes at=2026-12-23T07:33:04Z base=5289fda0537e60fdd75be91799fa3e1938713004 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2610 (commit 5289fda05), about the self-test in aidocs/benchmarks/monitor_cpu/live_stacks.py:
> | 
> | - admission_cases, "the script itself refuses live mode without root", now accepts either refusal at the start of stderr ("live_capture: live mode is on hold" or "live_capture: live mode runs only as root"). It needs no edit when the hold is lifted.
> | - capture_unit_cases, "live mode (no --bench, no --fixture) is refused outright: on hold", still pins the hold on purpose. It will fail once the hold is lifted and has to change with it.
> | - "--selftest --quick" still ended in SELFTEST FAILED in 2 of 2 runs on 2026-12-23: the in-step negative control ("without jitter the true CPU falls outside the bounds") caught 0 of 4 processes. Run alone it caught 4 of 4 in 7 of 7 runs. Cause unknown; the full-length self-test was not run.
