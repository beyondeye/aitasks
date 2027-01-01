---
priority: low
priority_changed_at: 1798798399618-76f30a72
priority_reasons: [edge_case, correctness_risk]
priority_explanation: "Needs a project whose setup finds no record of the shipped files, plus a hand-edited Codex mapping doc. On 2027-01-01, 7 of 8 registered projects had the record, the 8th (release 0.31.0) gets it at its next upgrade, and none had an edited doc."
priority_verified_at: 2027-01-01 12:13
effort: low
depends: []
issue_type: bug
status: Ready
labels: [skills, codex, setup]
gates: [risk_evaluated]
anchor: 2365
followup_kind: upstream_defect
created_at: 2027-01-01 07:39
updated_at: 2027-01-01 12:13
---

## Origin

Spawned from t2381 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_setup.sh:5658-5664 — setup_codex_cli copies codex_tool_mapping.md with a plain cp when no headless manifest is stored (rc 1), overwriting a local edit; same shape as the OpenCode mapping copy t2381 guarded`

## Diagnostic context

t2381 made the OpenCode mapping docs (`.opencode/skills/opencode_tool_mapping.md`,
`opencode_planmode_prereqs.md`) manifest extras owned by the headless sync. For the
cases the sync does not cover (no stored manifest, or a trusted manifest from an older
release that does not list the doc), `setup_opencode` now goes through the guarded
`_setup_copy_opencode_doc`: it classifies the destination against a one-line manifest
built from the staging file's hash in the snapshot's mode, publishes only a clean or
absent destination through the no-follow publish helper, and otherwise leaves the file
byte-unchanged, reports `<path> (<reason>)` and unions it into
`AIT_SETUP_DIRTY_BASELINE`. It defaults to `unverified` and checks its `mktemp` and
printf.

`setup_codex_cli` still copies `.agents/skills/codex_tool_mapping.md` with a plain
`cp` when `ait_headless_stored_manifest` returns 1 (staging from before t2365, no
manifest stored). A locally edited mapping is overwritten, and in bootstrap mode the
commit-all can then sweep the overwritten file.

## Suggested fix

Generalise `_setup_copy_opencode_doc` into a root-parameterised guarded copy and use it
for the Codex mapping in the rc 1 case (and in the trusted-but-unlisted case, if that
can occur for Codex). Cover a tracked local edit, a clean stale copy and an absent doc,
as OC1 (d) does for OpenCode in `tests/test_headless_prerender_delivery.sh`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2381** id=2027-01-01T10:13:45Z.cfec226af70a65d9eea44793 from=t2381 at=2027-01-01T10:13:45Z base=b2ba9815b0c5cecf83b99d9daab9afb19ad84b55 base_branch=main dirty=yes host=omg16
>
> | Which projects can actually reach the "no stored manifest" copy (checked
> | 2027-01-01 during priority assessment; a moment-relative reading of the other
> | checkouts, not dated by this note's commit):
> | 
> | - Of the 8 registered sibling projects, 7 (release 0.43.0 or 0.46.0) have
> |   aitasks/metadata/headless_prerenders.txt, so ait_headless_stored_manifest
> |   returns 0 there and setup_codex_cli never takes the plain-cp branch.
> | - timexchange runs release 0.31.0 with no stored manifest. Its installed setup
> |   script predates this branch (it copies the doc unconditionally), and its next
> |   `ait upgrade` stores the manifest through install.sh, so it does not reach
> |   the new code in the rc 1 state either.
> | - None of the 8 had a local change to .agents/skills/codex_tool_mapping.md.
> | - This repository has no aitasks/metadata/codex_skills/ staging, so the copy
> |   loop finds no file and writes nothing here.
> | 
> | So the rc 1 path seems reachable only when install.sh's manifest store failed or
> | was skipped, or when newer framework scripts arrive without an upgrade (e.g. a
> | pulled framework commit with old staging). Worth confirming when planning, and
> | a regression case for that state may be what pins the fix. Priority was
> | confirmed low on this basis.
