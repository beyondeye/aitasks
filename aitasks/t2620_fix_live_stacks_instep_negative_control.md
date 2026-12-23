---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor, performance]
gates: [risk_evaluated]
anchor: 2352
followup_kind: upstream_defect
created_at: 2026-12-23 09:36
updated_at: 2026-12-23 09:36
---

## Origin

Spawned from t2610 during Step 8b review.

## Upstream defect

- `aidocs/benchmarks/monitor_cpu/live_stacks.py:3326 — the in-step negative control ("without jitter the true CPU falls outside the bounds") caught 0 of 4 processes in 2 of 2 full "--selftest --quick" runs (load about 5 rising to 18), so the self-test still ends in SELFTEST FAILED; run alone with the same arguments it caught 4 of 4 in 7 of 7 runs (load 11-16), also right after the hidden-work fixture. Cause unknown; the full-length self-test was not run`

## Diagnostic context

t2610 fixed the stale root-refusal check, which had been one cause of `SELFTEST FAILED`. This control is a second, separate one, in code t2610 did not touch.

The control needs the sampler, with jitter off, to misjudge CPU badly enough that the true value falls outside the reported bounds.

- In the failing runs the four stream shares were 72.0-74.1% (true 71.4-73.0%) and 81.3-85.6% (true 71.7-72.6%), all inside the bounds. The bias was nearly absent in the first run and present but too small in the second.
- Run alone (`run_fixture("instep", 0, 4, 10.0, "mid", work, jitter=False, cell=0.0005)`, and once with 30 s), the true stream CPU was always below the lower bound, for example 152.1 ms against [182.6, 213.6].

Host: 24 CPUs, 2026-12-23. The runs were not compared with an earlier revision.

## Suggested fix

First find what differs between the full run and the control alone (the phase of the 0.5 ms read slot against the fixture grid is one untested candidate). Then make the control reach its failure state reliably. Do not just loosen or drop it: it shows that jitter is needed. Also run the full-length self-test.
