---
priority: low
priority_changed_at: 1798540130182-5f1361dd
priority_reasons: [edge_case]
priority_explanation: "The save code works; only four checks are weak. With the usual umask 022, other checks caught both ways of losing a file's mode that were tried (2026-12-29). The gap is fully open only under umask 027."
priority_verified_at: 2026-12-29 12:28
effort: low
depends: []
issue_type: bug
status: Ready
labels: [test_infrastructure, tests]
gates: [risk_evaluated]
anchor: 2503
followup_kind: upstream_defect
created_at: 2026-12-29 11:33
updated_at: 2026-12-29 12:28
---

## Origin

Spawned from t2596 during Step 8b review.

## Upstream defect

- `tests/test_atomic_task_file_writes.sh:165 — "update: mode preserved" starts from mode 644, which is also the fallback of a writer that loses the mode under the usual umask 022, so the check passes with a broken writer`
- `tests/test_atomic_task_file_writes.sh:487 — "externalize: mode preserved on overwrite" starts from mode 644 and has the same gap`
- `tests/test_atomic_write_sh.sh:92 — "an existing file's mode survives the rewrite" starts from mode 640, which is the fallback under umask 027`
- `tests/test_atomic_write_sh.sh:336 — "an existing regular file's mode survives" starts from mode 640 and has the same gap under umask 027`

The line numbers are the `chmod` lines on 2026-12-29 (commit 61339bdcd).

## Diagnostic context

These checks should fail when a writer does not keep the mode of an existing file. When `ait_file_mode` in `.aitask-scripts/lib/atomic_write.sh` finds no mode, the writer falls back to `0666 & ~umask`. A check that starts from exactly that mode cannot tell "kept" from "lost".

Measured in a scratch copy where `ait_file_mode` was changed to print nothing, so that every rewrite loses the mode:

| Test | umask 022 | umask 027 |
|---|---|---|
| `test_atomic_task_file_writes.sh`, the two checks above | pass (wrong) | fail |
| `test_atomic_write_sh.sh` | 3 mode checks fail | 114 of 114 pass (wrong) |

t2596 fixed the same gap for the registry check in `test_atomic_task_file_writes.sh`.

## Suggested fix

Start from a mode that the fallback can never produce. `0666 & ~umask` never has an execute bit, so `chmod 740` works under every umask, as the registry check already does. Change the expected values to match.

To prove the fix, repeat the measurement above in a scratch copy: with the changed `ait_file_mode`, all these checks must fail under umask 022 and under umask 027.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2596** id=2026-12-29T10:29:13Z.e1da9e08e3669ee81a8309f8 from=t2596 at=2026-12-29T10:29:13Z base=61339bdcd409cf494c92fa813196a0d33a18034e base_branch=main dirty=yes host=omg16
>
> | The task text reads as if a writer that loses a file's mode would go unnoticed. Measured on 2026-12-29 in scratch copies of HEAD, under umask 022 (the usual one), other checks do report it. I broke `.aitask-scripts/lib/atomic_write.sh` in two ways:
> | 
> | 1. `ait_file_mode` prints nothing, so the mode falls back to `0666 & ~umask`. Reported by the registry check in `tests/test_atomic_task_file_writes.sh` (it starts from 740) and by three checks in `tests/test_atomic_write_sh.sh` (they start from 640). The two checks that start from 644 pass, as the task says.
> | 2. Both `chmod "$mode" "$tmp"` lines removed, so the file keeps the 600 of its temporary file. Reported by all the "mode preserved" checks in both files, including the two that start from 644.
> | 
> | So those two checks are not useless: they catch fault 2 and miss only fault 1. A change to them should keep catching both. Starting from 740 should do that, because 740 differs from 644 and from 600, but I have not tried it on those two checks.
> | 
> | The real gap is umask 027. With fault 1 there, `tests/test_atomic_write_sh.sh` passed 114 of 114. In `tests/test_atomic_task_file_writes.sh` the checks that start from 644 and 740 did fail. I did not run fault 2 under umask 027.
> | 
> | I do not know whether anyone runs these tests under umask 027. On this basis the user confirmed priority `low` on 2026-12-29.
