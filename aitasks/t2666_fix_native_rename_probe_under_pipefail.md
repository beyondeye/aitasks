---
priority: low
priority_changed_at: 1798491457747-02397e9e
priority_reasons: [edge_case]
priority_explanation: "Under load the check for `mv -T` is sometimes wrong and the fallback is used. It writes ordinary files correctly and only refuses a link to a folder. Known cost: probably one false alarm in test_aitasks_home (2026-12-28)."
priority_verified_at: 2026-12-28 22:57
effort: low
depends: []
issue_type: bug
status: Ready
labels: [shell, concurrency]
gates: [risk_evaluated]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-28 21:47
updated_at: 2026-12-28 22:57
---

## Origin

Spawned from t2657 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/atomic_write.sh:303 — ait_atomic_nofollow_native pipes "mv --help" into "grep -q"; under pipefail an early close by grep makes the probe fail now and then under load, so the writer takes the portable fallback at random`

## Diagnostic context

`grep -q` exits at the first match. When `mv` is still writing, it gets SIGPIPE, and with `set -o pipefail` the whole pipeline counts as failed. The probe then answers "no native `mv -T`" on a system that has it.

Measured on the library before t2657, with 400 calls per loop: 0 wrong answers in one loop alone, 15 to 26 wrong answers per loop with 8 loops at once, and 0 without `pipefail` (4 loops at once).

Two callers use the answer: the no-follow writer in the same file and `lib/headless_prerenders.sh:465`. `tests/test_aitasks_home.sh` failed its case "H34 default(native) dirlink" once in a parallel run and passed on a rerun. That test probes on its own and expects the writer to agree, so a wrong answer explains the failure, but the link was not proven on the failing run itself.

## Suggested fix

Let the reader take the whole output: capture `mv --help` in a variable and match it with `[[ … == *--no-target-directory* ]]`. Test it with a fake `mv` that keeps writing after the matching line.
