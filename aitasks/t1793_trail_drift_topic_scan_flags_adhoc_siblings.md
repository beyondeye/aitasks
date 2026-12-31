---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [trails, python]
gates: [risk_evaluated]
created_at: 2026-09-10 23:26
updated_at: 2026-09-10 23:26
---

## Problem

`aitask_trail_gather.sh drift` reports `new_related_task` for **every** non-member task anchored into one of the trail's `scope.topics`. It never checks that the task was created after the trail was generated.

For `topic` / `multi_topic` trails this is correct, because the whole topic is the membership. For `task` / `ad_hoc` trails it is not. The gatherer's snapshot still emits `SCOPE:task|<topics csv>`, listing every topic the selected members belong to, and the trail skill copies that list into `scope.topics`. As a result, every unselected sibling in those topics reads as a new related task, and a hand-picked trail is stale from the moment it is created.

## Evidence (2026-09-10)

Creating `trail-parallel-git-and-sync` (43 hand-picked tasks, owner t1725):
- The pre-write drift check returned `STALE` with 46 reasons, while `DIGEST:` matched the snapshot exactly (`980e09ed458c7090`).
- 45 of the reasons were `new task in topic …` for long-existing tasks. Examples: t635 and its children, t1180 in topic 1171, the owner t1725, and the parent t1747.
- The only genuine reason was t1719, which depends on member t1343.
- In a scratch copy with `scope.topics: []`, drift reported only t1719.

## Where

- `.aitask-scripts/lib/trail_gather.py`, around lines 1340–1470. `scope_topics` is read from the document. The live-row loop skips only `baseline` / `input_refs`, then runs `if qualified_topic in scope_topics: add("new_related_task", ...)`.
- `aidocs/implementation_trail_design.md` §8.2 (around line 351) says "the candidate is anchored into a member topic (`scope.topics`)", while its worked example is a task "created after generation".
- The trail skill (`.claude/skills/aitask-trail/`) says to copy the SCOPE topics verbatim.

## Options

- Make the topic clause scope-kind aware: skip it for `task` / `ad_hoc` trails, keeping the depends, verifies and risk_mitigation edges.
- Or add a `created_at > generated_at` filter to the topic clause. `MEMBER_EXT` already transports `created_at`.
- Or have the gatherer emit no topics for task scope, and let the skill record topics on entries only.

Pick one, then update design §8.2 and the skill text to match. Pin both directions with tests:
- an ad-hoc trail over a subset of a topic reads `CURRENT`;
- a genuinely new task in a topic-scope trail still fires.

## Workaround in use

`trail-parallel-git-and-sync` was created with `scope.topics: []`, by user decision. Its `method_note` records the workaround.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2678** id=2026-12-31T10:57:53Z.dda01148ee933856448c9b01 from=t2678 from_verified=yes at=2026-12-31T10:57:52Z base=f04f8a1676888df88b7fc72b3fcc95982dfc5a82 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2678 (code commit f04f8a167). Context for your choice between the three options.
> | 
> | 1. A refresh no longer copies the topics of its members. It uses the new verb `aitask_trail_gather.sh replay --trail <file>`, whose SCOPE line carries the stored `scope.topics` over and grows only with `--add-topics`. So a trail that was created with a narrow or empty list keeps it. The create flow still uses `snapshot`, which lists every topic of the selected members, so the problem in your body still applies there.
> | 2. `scope.topics` now has a meaning for hand-picked trails too: it is the list of topics whose new tasks the user wants reported. `--add-topics` adds a whole topic on purpose, and at lite the skill can offer to stop following one. Option 1 (skip the topic clause for `task` / `ad_hoc`) would remove that signal for trails that asked for it. Option 3, or a narrower default at creation, looks compatible. Please check this against the code when you plan.
> | 3. The rules are in design section 8.3 and in Step 3 of `.claude/skills/aitask-trail/SKILL.md.j2`. `ReplayTests` in `tests/test_trail_gather.py` has cases for a partly covered topic and for a topic that is no longer followed; some assert STALE as a control, so a change to the topic clause will touch them.
> | 4. The line numbers in your body are out of date. Find the clause by its text, "new_related_task", in `cmd_drift` of `.aitask-scripts/lib/trail_gather.py`.
