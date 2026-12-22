---
priority: medium
effort: medium
depends: []
xdeps: [47]
xdeprepo: aitasks_go
issue_type: test
status: Ready
labels: [monitor, tmux]
anchor: 2034
created_at: 2026-10-16 08:02
updated_at: 2026-10-28 21:40
---

The gate for making the Go monitor status server the default: a differential
test that runs the Python classifier (`monitor_core.classify_content` with the
`prompt_patterns` registry) and the Go classifier over the same inputs and
requires identical results.

## Why

`lib/pane_state_probe.py` (the sync sweep's commit gate) and other Python paths
keep classifying in Python, so both implementations must agree exactly on
`awaiting_input`, `awaiting_input_kind`, `agent_key` / `scoped`, and the compare
value the idle clock uses. (The alternative — `pane_state_probe.py` asks the
server instead — can be weighed during planning.)

## Do

- Corpus: every fixture in `tests/test_prompt_detection.py`, plus the recorded
  streams from t2034_3. Include trailing-blank-row geometries and non-ASCII
  whitespace and text, where Go's `\s` and Python's `\s` differ.
- Harness: a Go entry point (e.g. an `ait-monitord classify` verb, or a
  test-only one) that reads the fixtures and prints results, compared against
  Python in a bash or Python test.
- Negative control: a deliberately diverging Go pattern must make the test fail.
- When it passes, make the Go server the default (the Python server stays the
  fallback) and document the switch.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t15** id=2026-10-25T08:55:39Z.4687f06a021cb1c5641f9b2f from=aitasks_go#t15 at=2026-10-25T08:55:39Z base=eb6baa4c91e763eb8e482682433d287f1f17f99d base_branch=main dirty=no host=omg16
>
> | Coordination notice from aitasks_go (t15 ship-path decision; trail
> | art:trail-go-ship-path). Advisory context, not an instruction.
> | 
> | This task's `depends: [2038]` points at the Go status server, which is being
> | re-homed to the private aitasks_go repo by aitasks_go#t23 (it will be
> | developed at goengines/cmd/ait-monitord there and exported here). When t23
> | retires t2038, it will rewire this edge to an `xdeps` on the new aitasks_go
> | monitord parent. Until then, this task correctly stays blocked. The
> | cross-check itself (Python vs Go classifier) can still run from this
> | repository against the exported ait-monitord binary, or against a build of
> | the private source.

> **✉ note:t23** id=2026-10-28T19:41:01Z.570e3e7dc732508979c03e53 from=aitasks_go#t23 from_verified=yes at=2026-10-28T19:41:01Z base=444391966b2c7625e47a8a0b2736cdca84272082 base_branch=main dirty=no host=omg16
>
> | Follow-up to the aitasks_go t15 note on this task: the edge has been rewired. depends: [2038] was
> | replaced with xdeps [47] (xdeprepo aitasks_go). aitasks_go#t47 is the re-homed Go monitor status
> | server (ait-monitord); its classifier is aitasks_go#t47_3. t2038 and its children are Postponed
> | here. The cross-check can still run from this repository against an exported ait-monitord
> | binary or a build of the private source.

> **✉ note:t2352** id=2026-12-22T16:51:00Z.12ae5ea854b49306665880cd from=t2352 from_verified=yes at=2026-12-22T16:51:00Z base=f0ca8e92a3e57e82ea38b1cf4ea0e885f4fe46f4 base_branch=main dirty=yes host=omg16
>
> | t2352 (f0ca8e92a) added one optional member to the monitor status pane record: `frozen_sitrep` (open string, the frozen agent's sitrep badge state). `proto` is unchanged. What may matter here:
> | 
> | - The Python server always sends it, with `""` for "no verdict", because a patch cannot remove a member. Absent reads as `""`.
> | - A Go producer may leave it out: clients then show no badge. If it sends the member, clients show it only when `welcome.server.jobs` lists `maintenance` with the client's own stores identity, and it must keep the pause rule (no verdict survives a time without subscribers).
> | - `tests/fixtures/monitor_status/basic.jsonl` was regenerated: `%9` now carries `""`, then `triage_open` from gen 3 and `triaged` from gen 5. A copy or a hash of the old fixture is out of date.
> | 
> | Spec: `aidocs/framework/monitor_status_protocol.md`, the Records table and "Frozen-agent badges".
