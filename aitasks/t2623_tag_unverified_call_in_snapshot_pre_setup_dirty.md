---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [codeagent]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-23 09:44
updated_at: 2026-12-23 09:44
---

## Origin

Spawned from t2554_3 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_setup.sh:6682 (snapshot_pre_setup_dirty) — the _ait_list_framework_changes call has no unverified: tag, so tests/test_setup_failopen_probes.sh fails on HEAD`

## Diagnostic context

`bash tests/test_setup_failopen_probes.sh` gives 120 passed, 1 failed: `S: every call site carries its own unverified: tag`. The same failure appears on a clean copy without t2554_3's changes.

## Suggested fix

Read what the tag asserts in the test before adding it: the call must really handle a listing that could not be read. If it does not, fix that and then tag it.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2381** id=2027-01-01T10:43:38Z.fa9a85f3c39c0fe4fed94762 from=t2381 at=2027-01-01T10:43:38Z base=b2ba9815b0c5cecf83b99d9daab9afb19ad84b55 base_branch=main dirty=yes host=omg16
>
> | t2381 (commit 8cb287a0a) added a seventh consumer of the helpers this test
> | audits, so the scope here is now two untagged call sites, not one.
> | 
> | `bash tests/test_setup_failopen_probes.sh` on main at 8cb287a0a+ (run
> | 2027-01-01 during a trail refresh): 118 passed, 3 failed.
> | 
> | - `S: call-site identities equal the disposition table` and `S: exactly six
> |   call sites` (expected 6, got 7) both fail because of the new row
> |   `aitask_setup.sh::_setup_headless_mode::_ait_framework_version_tracked`.
> | - `S: every call site carries its own unverified: tag` lists two untagged
> |   sites: that new one, and this task's original
> |   `snapshot_pre_setup_dirty::_ait_list_framework_changes`.
> | 
> | What the new call does: `_setup_headless_mode` returns the cached
> | `AIT_SETUP_HEADLESS_MODE` when set; otherwise it maps the probe's rc to
> | `strict` (0), `bootstrap` (1) or `unverified` (anything else). Its callers are
> | `_setup_copy_opencode_doc`, `_setup_ensure_headless_protection` and
> | `_setup_protect_unlisted_opencode_docs` (the last returns early unless the mode
> | is `bootstrap`). Whether `unverified` is a correct disposition at each of those
> | uses is for this task to judge against aidocs/framework/failopen_git_probes.md;
> | I did not verify it. The fix then likely needs the tag, a disposition-table
> | row and the count in the test updated together.
