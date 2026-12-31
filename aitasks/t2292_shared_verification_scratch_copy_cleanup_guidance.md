---
priority: medium
effort: medium
depends: []
issue_type: enhancement
status: Implementing
labels: [skills, tmp_cleanup]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
created_at: 2026-11-13 01:27
updated_at: 2026-12-31 08:47
---

## Problem

Generalize the prevention work from **aitasks_go task t126** into the aitasks framework so every installed project receives consistent guidance for temporary repository copies used during planning and verification.

In aitasks_go, agents exported/cloned repositories into session scratchpads and left them there after verification. The task records approximately 6.2GB and 520k inodes of leftovers on 2026-11-13. These copies were created by ad-hoc agent commands in plans rather than by the framework's normal task-worktree lifecycle. A project-local CLAUDE.md rule will not protect other repositories or other agents.

A read-only spot check during this discussion found that thinking_app and thinking_backend both use the framework's task-worktree helper and completion procedure. The helper already uses targeted teardown, refuses ambiguous/dirty worktrees, and explicitly forbids repository-wide pruning. As of that check, neither repository's worktree list reported stale registrations. This is evidence of a shared prevention gap for ad-hoc verification copies, not proof that all normal task worktrees leak. The same repositories' plans also contain ad-hoc git archive/worktree recipes outside the normal task-worktree path.

## Scope and order (agreed with the user, 2026-12-31)

**Keep this task small, and do t2291 first.** t2291 removes finished sessions'
folders whatever is in them; it does not depend on agents following guidance. This
task only limits how much builds up while sessions are still open.

Start from the wording aitasks_go already uses (`CLAUDE.md`, "Scratch copies of a
repository (verification)", its t126) and carry it into the shared instructions. Do
not design a new convention. Correct one sentence on the way: Claude Code does
delete a scratchpad, but only with its transcript, 30 days later by default.

Evidence that the wording helps (2026-12-31, session folders of `Done` tasks whose
session is not running, all from 2026-12-12 or later):

| repository | folders | total | over 100 MB |
|---|---|---|---|
| aitasks | 134 | 6.05 GiB | 13 |
| animeless | 16 | 1.57 GiB | 6 |
| thinking_app | 15 | 1.56 GiB | 4 |
| thinking_backend | 12 | 0.21 GiB | 1 |
| aitasks_go (has the rule since 2026-11-13) | 21 | ~0 (208 inodes) | 0 |

It is not proof: the repositories do different work. Guidance also cannot help when
a session is killed, and it covers only repository copies, not logs, APKs or
screenshots.

## Requested change

1. Add a shared convention to the canonical planning/verification instructions that generate these recipes. Audit the relevant creation paths and propagate the convention through the framework's installed/generated agent skills using its normal source-of-truth and rendering process. Avoid relying on an aitasks_go-only instruction or Claude-only auto-memory.
2. Require verification steps to copy only the paths needed. Prefer path-limited git archive when Git metadata is unnecessary. Where Git metadata is required, document an appropriate short-lived worktree or shared sparse clone, including configuring sparse checkout before materializing the checkout. A shared clone alone does not narrow the working tree.
3. Make each recipe identify its owned temporary paths and cleanup, on successful and failed checks. Record durable evidence before removal. Use type-appropriate cleanup: directories for archives/clones; targeted Git worktree teardown for linked worktrees, including registrations. Register cleanup early enough to cover partial setup failures. Do not recommend repository-wide git worktree prune as per-session cleanup.
4. Reuse a suitable copy of the same revision within a verification sequence when possible, then remove it when that sequence finishes. Preserve the distinction between temporary verification copies and framework-managed implementation worktrees: active/in-flight task worktrees, other sessions' work, and .aitask-data must retain their existing lifecycle and protections.
5. Validate representative final recipes for archive, metadata-bearing copy, and linked worktree on both pass and intentional failure. Confirm owned temporary directories and registrations are gone, unrelated worktrees are untouched, and the copied paths are sufficient for the actual check. Keep validation proportionate; do not deliberately damage the shared repository to demonstrate Git behavior.

## Acceptance criteria

- The shared instructions consistently prescribe narrow copies, durable evidence, and cleanup on both outcomes across the affected installed agent variants.
- A representative verification run follows the documented final recipe and leaves no owned temporary repository copy or worktree registration behind.
- Existing framework task-worktree cleanup, dirty-work preservation, and in-flight resume behavior remain intact.
- Guidance is portable: it does not bake this machine's tmpfs size, user paths, or Claude-specific scratch directory layout into general framework policy.

## Related work and scope

- aitasks_go t126: immediate project-local scratch-copy prevention; coordinate with its final convention rather than duplicating divergent rules.
- t2290: fixes actual leaks in framework tests/helpers and their per-run temporary directories. This task covers agent-generated planning/verification recipes.
- t2291: automatic and on-request removal of leftovers from finished sessions. It comes first. This task covers distributed prevention, not a cleanup sweep.

Do not remove existing leftovers, introduce a background sweeper, or change normal task-worktree retention as part of this task. No hard dependency on t2290/t2291 is required.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t624_10** id=2026-12-31T06:44:15Z.8a2e50d88065cfb5852adab7 from=thinking_app#t624_10 from_verified=yes at=2026-12-31T06:44:15Z base=d5349de87cca619be86fc4fe8259b012402c8663 base_branch=main dirty=yes host=omg16
>
> | New evidence, measured on host omg16 on 2026-12-31, read-only; the figures are as of that moment. The user wants /tmp cleanup automated and asked whether t2291 alone would be enough, so the scope and priority of this task are open.
> | 
> | DOES THE CONVENTION WORK? aitasks_go adopted it on 2026-11-13 (its t126, commit 9ecdc661). Session folders of Done tasks with no running session, all from 2026-12-12 or later:
> | 
> | | repo | folders | total | over 100 MB |
> | |---|---|---|---|
> | | aitasks | 134 | 6.05 GiB | 13 |
> | | animeless | 16 | 1.57 GiB | 6 |
> | | thinking_app | 15 | 1.56 GiB | 4 |
> | | thinking_backend | 12 | 0.21 GiB | 1 |
> | | aitasks_go (has the rule) | 21 | 0.00 GiB, 208 inodes | 0 |
> | 
> | This fits the rule working, but it is not proof: the repos do different work, and /tmp also removes files unused for 10 days.
> | 
> | WHERE THE SPACE IS: 24 of 198 finished folders are over 100 MB each. The ones I opened held repository copies: two full copies of animeless `htmlpuzzles` in one session (1 GiB each).
> | 
> | LIMITS: guidance depends on every agent following it, and cannot help when a session is killed. It also covers only repository copies, not logs, APKs or screenshots. So it reduces leftovers but does not remove the need for t2291.
> | 
> | SUGGESTION (not decided): do t2291 first, and keep this task small by carrying the aitasks_go wording into the shared instructions.
> | 
> | STATUS: this task is Implementing and locked since 2026-11-13. I did not find a plan or branch for it, and no running session names it. The lock looks stale; please check before relying on that.
