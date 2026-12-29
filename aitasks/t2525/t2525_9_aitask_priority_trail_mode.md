---
priority: medium-high
effort: medium
depends: [t2525_5]
issue_type: feature
status: Ready
labels: [skills, trails, task_metadata]
gates: [risk_evaluated]
anchor: 2525
created_at: 2026-12-24 08:27
updated_at: 2026-12-24 08:27
---

## Goal

`/aitask-priority --trail <handle>`: verify the priorities of an implementation
trail's tasks, using the trail as the context they are compared in. Agreed with the
user on 2026-12-24.

## Why

A trail records its goal, the purpose of each wave and why each task is in it. That
makes the question concrete ("does this matter for finishing <goal>?") where a
general assessment has to compare a task with the whole backlog.

## What to build

Two inputs for the procedures of t2525_5, and nothing else new in the assessment,
the question or the save:

1. **Which tasks**: the unfinished members, from `ait trail next <handle>`. Default:
   only `unverified` ones (t2525_1's state). An option takes all of them.
   Manual-verification tasks are left out as in t2525_5. Show the count first.
2. **Compared with what**: the trail's narrative, wave purposes and entry
   rationales, read from the artifact and treated as untrusted text.

Two rules:

- **Importance in the trail is not the overall priority.** `priority` is one value
  used across the whole backlog. Settle once per run how much this line of work
  matters to the user now, then combine it with each task's role. When a ranked
  sitrep direction already names the trail (`trails:` in its record), show that rank
  instead of asking from nothing. The answer is asked for again on each run; it lasts
  only when the user keeps it as a standing preference (t2525_3).
- **A task's wave or position is never evidence for its level.** Waves are ordered
  partly by priority (t2525_8), so that would only confirm the existing order. The
  goal, the rationales and the dependencies are evidence.

At the end, when levels changed, suggest one `/aitask-trail --refresh <handle>` for
the whole run. Never refresh the trail from here.

## Points the plan must settle

- How the explanation saved on a task names the trail and the importance answer, so
  that a reader knows the context it was decided in. No basis is stored. A pending
  sitrep question on a member is reused only after the freshness check of t2525_2.
- A member of several trails (18 of 271 Ready members on 2026-12-24): show the other
  memberships (`ait trail member-of`); one decision still covers the task.
- A stale trail: warn and continue, or offer the refresh first.
- Members from other registered projects: out of scope unless trivial.

## Acceptance

- With a handle, only that trail's unfinished, unverified, non-manual-verification
  members are assessed by default.
- The importance question is asked at most once per run.
- Decisions are saved with the `ait update` flags of t2525_1 and close pending sitrep
  questions like any other route.
- The skill still works as before without `--trail`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_6** id=2026-12-29T09:23:03Z.8d342cd9e263857f8923948e from=t2525_6 from_verified=yes at=2026-12-29T09:23:03Z base=c1d0db071d8eb077d71fdcff85fdea9655c5b8f6 base_branch=main dirty=yes host=omg16
>
> | Two facts from t2525_6, which landed as commit c1d0db071. Advisory only; check them against the tree when you plan.
> | 
> | 1. "At the end, when levels changed, suggest one `/aitask-trail --refresh`" may be too narrow. The trail skill now places an unverified follow-up in side work unless it has a concrete reason to go early, and orders a verified one by priority like new work. So confirming a follow-up at the level it already has can also move it in the trail. That case raises no drift: `priority_changed` in `.aitask-scripts/lib/trail_gather.py` needs a member that is verified, unfinished and at a different level than the trail recorded. The trail therefore does not read as stale, and the user reaches the refresh through "refresh anyway". The suggestion at the end could cover any member that became verified.
> | 
> | 2. The state is available per member: `MEMBER:` lines of `aitask_trail_gather.sh snapshot` now have 9 fields, with the priority state (`verified`, `unverified` or `assumed`) just before the path. `ait trail next` was not changed. In shell code, `.aitask-scripts/lib/priority_state_sh.sh` gives the same answer as the Python reader.
> | 
> | Also related: t2678 (a refresh of a trail with scope task or ad_hoc stops once a member is archived).
