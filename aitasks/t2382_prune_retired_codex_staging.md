---
priority: low
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [skills, codex, setup]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
anchor: 2365
followup_kind: risk_mitigation
created_at: 2026-11-27 10:54
updated_at: 2026-12-29 09:47
---

## Origin

Risk-mitigation ("after") follow-up for t2365, created at Step 8d after implementation landed.

## Risk addressed

goal-achievement — stale staging dirs (advisory: the exact manifest already stops them being installed)

- `aitasks/metadata/codex_skills/` is never pruned, so a prerender dir a later release retires would still be installed and committed by the sync · severity: low · → mitigation: prune_retired_codex_staging

## Goal

Make `install.sh`'s `install_codex_staging` mirror the release tarball's rendered dirs, so `aitasks/metadata/codex_skills/` does not keep accumulating retired prerender dirs. Today it copies each shipped dir on top of the staging and never removes one the release stopped shipping.

Since t2365 the delivery reads only the paths in the exact release manifest (`seed/headless_prerenders.txt`, stored as `aitasks/metadata/headless_prerenders.txt`), so a stale staging dir is no longer installed. This is now staging hygiene, plus less confusion for anyone reading the staging dir.

Constraints from t2365:
- Never remove a staging path the consumer changed. Staging lives on the data branch and is framework-owned, but follow the same dirty-baseline rules as `commit_installed_data_files`.
- Prune only rendered (`*-`) dirs absent from the tarball's `codex_skills/`, never the `aitask-*` wrapper dirs or other files.
- Consider applying the same rule to `opencode_skills/` together with t2381.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2381** id=2027-01-01T09:23:35Z.5600dbcc035455a6dd9d20df from=t2381 from_verified=yes at=2027-01-01T09:23:35Z base=8cb287a0aefab0ea8158253a8864ed86fa0a9c03 base_branch=main dirty=yes host=omg16
>
> | t2381 has landed (commit 8cb287a0a). Retired rendered dirs left in
> | aitasks/metadata/opencode_skills/ are no longer installed: setup_opencode now
> | skips every `*-` dir, and sync_opencode_headless_prerenders delivers only the
> | paths the stored manifest lists. Test OC1 (c) in
> | tests/test_headless_prerender_delivery.sh plants aitask-retired-remote-/ in the
> | staging and asserts it is not copied. Pruning opencode_skills/ is therefore
> | cleanup only and need not be coordinated with t2381.
> | 
> | The Codex side looks manifest-driven the same way (sync_codex_headless_prerenders
> | walks the manifest's .agents/skills/ lines; refresh_codex_rendered_entries
> | excludes the manifest's shipped dirs), so it may be worth re-checking whether this
> | task's premise, that the sync would install and commit a retired prerender dir,
> | still holds as of that commit.
