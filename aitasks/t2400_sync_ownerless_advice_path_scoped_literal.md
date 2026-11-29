---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sync, robustness]
gates: [risk_evaluated]
anchor: 2378
followup_kind: review_finding
created_at: 2026-11-29 18:34
updated_at: 2026-11-29 18:34
---

## Origin

Split out of t2378 at the user's request. t2378 explains guarded-claim
refusals only and leaves `ait sync`'s sweep behaviour and messages unchanged.

## Problem

When the sync sweep skips a dirty task-data file that has no owning task, it
prints this advice (`.aitask-scripts/aitask_sync.sh`, the `_protect "ownerless"`
call in the sweep):

    Clear it with: ./.aitask-scripts/aitask_metadata_commit.sh '<path>'
      (or, for a path outside aitasks/metadata/, ./ait git add '<path>' &&
       ./ait git commit -m '<msg>')   (or re-run with --commit-unowned)

The second form ends in a `./ait git commit` with **no pathspec**. That commits
the whole shared `.aitask-data` index, including anything another session has
staged at that moment (see CLAUDE.md, "Always name the paths"). The path is
also quoted with `'…'` (which breaks on a path containing a quote) and passed
as a glob pathspec, so `*`, `?` or `[` in the name match other files too.

## Reusable pieces (from t2378)

`lib/task_utils.sh` now has `ait_ownerless_recovery_hint <path>`. It returns a
path-scoped, `%q`-quoted, `GIT_LITERAL_PATHSPECS=1` command for one ownerless
file. The guarded claim's refusal report uses it, and only for an **unstaged
edit** (state ` M`), which is the state its commands were verified on;
`tests/test_pick_own_expect_status.sh` case 9b runs each form and checks that it
commits exactly the named path. The commit helpers refuse a staged deletion, so
other states need their own handling, or a "review manually" message, before
the sweep can use the helper for them.

## Suggested fix

Build the sweep's ownerless message from `ait_ownerless_recovery_hint`, for the
states where its commands are verified, and give other states a manual-review
message. Update `tests/test_sync_auto_commit_scoping.sh` Test 7, which pins the
current `./ait git add` text.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2378** id=2026-11-29T16:41:33Z.2b534e27be8b78306a7a32ec from=t2378 from_verified=yes at=2026-11-29T16:41:33Z base=517c66544a26e474968c73b3ee8355c203c09287 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2378's review, which deferred this item here because it touches aitask_sync.sh. Tree-relative to t2378's branch aitask/t2378_guarded_claim_blocked_by_live_session_dirty_data_worktree. Check main before relying on it.
> | 
> | The guarded claim's refusal report (aitask_pick_own.sh `_pct_field`) and the sync sweep (aitask_sync.sh `_pct_encode`) percent-encode the same characters (%25 %7C %0A %0D) in two separate implementations. While you change the sweep's ownerless message, consider moving one encoder into lib/task_utils.sh and using it from both, so that a change to the field convention cannot reach only one of them.
> | 
> | Also relevant: in t2378, `ait_ownerless_recovery_hint` no longer appends the `--commit-unowned` alternative. It is strictly per-file. If the sweep's message keeps that bulk option, it must add it itself.
