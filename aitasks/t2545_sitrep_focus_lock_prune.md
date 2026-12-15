---
priority: low
effort: low
depends: []
issue_type: enhancement
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
followup_kind: risk_mitigation
created_at: 2026-12-15 12:10
updated_at: 2026-12-15 12:10
---

## Origin

Risk-mitigation ("after") follow-up for t2520_1, created at Step 8d after implementation landed.

## Risk addressed

code-health — focus lock files under <frozen root>/.focus-locks/ are never removed, one empty file per reviewed record

- Focus lock files are keyed by record id under `<frozen root>/.focus-locks/` and are never removed (removing a held lock would reopen the restore + re-freeze hole), so one empty 0600 file stays per record that was ever reviewed, also after the record is dropped or purged · severity: low

## Goal

Remove a record's focus lock file (`<frozen root>/.focus-locks/<id>.lock`, created by `_focus_lock` in `.aitask-scripts/lib/sitrep_focus.py`) when the record itself is deleted: the drop and purge routes in `.aitask-scripts/lib/agent_sessions.py`.

- Never remove it on restore, re-freeze or freeze-abort. Those routes also call `remove_captures`, so the removal must not go inside that function.
- Show why a lock that is still held at that moment cannot let a writer replace newer coverage: the record is gone, so the binding check under the lock fails with `record_gone`. Test it with a writer paused inside the lock (`AITASK_SITREP_FOCUS_PAUSE_FIFO`).
- Do not follow a symlinked `.focus-locks` directory; `_focus_lock` shows the descriptor-relative form.
- Update the lock bullet in `aidocs/framework/sitrep.md`, "Focused review of one frozen agent".

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2520_1** id=2026-12-15T10:32:42Z.982c846cf465d080c4f10bd5 from=t2520_1 at=2026-12-15T10:32:42Z base=45c4c73721a9ff8cea27d06e9e5f9ff77b02c9f6 base_branch=main dirty=yes host=omg16
>
> | t2544 may make `focus complete` take the same focus lock that `note` and `read`
> | take. If it has landed when this task starts, the argument that removing a
> | held lock file is safe must cover `complete`'s marker write too. No dependency
> | was added: either order works. Advisory.
