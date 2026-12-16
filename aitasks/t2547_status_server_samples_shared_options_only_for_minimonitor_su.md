---
priority: low
effort: low
depends: []
issue_type: performance
status: Ready
labels: [minimonitor, performance]
gates: [risk_evaluated]
anchor: 2034
followup_kind: review_finding
created_at: 2026-12-15 19:28
updated_at: 2026-12-16 09:28
---

## Context

t2522 made the status server read the two shared minimonitor options
(`@aitask_minimonitor_filter`, `@aitask_minimonitor_key_hints`) once per full
tick, via `StatusServer._read_server_options` in
`.aitask-scripts/monitor/status_server.py`. The result goes out as the stream's
`options` member, so subscribed minimonitors stop forking `show-options` on
every tick.

Every full tick now launches those two reads, even when no minimonitor is
subscribed and only the full monitor or applink is listening. Only minimonitor
uses the sample to skip work, so those deployments pay a recurring cost
(2 forks per server tick) with no client-side saving. A plan reviewer raised
this during t2522 (severity low, disposition follow-up).

## Goal

Read the options only while at least one subscriber uses them. Skip the reads
otherwise, and publish no sample: `_read_server_options` returns `(None, None)`,
which the server already handles as "no sample".

## Notes

- The `subscribe` request carries no client kind today (`"subscribe"` in
  `.aitask-scripts/monitor/status_protocol.py`: `id`, `content`,
  `include_shadows`, `pins`). The server therefore cannot tell a minimonitor
  apart. A small optional opt-in field is needed, for example
  `want_options: true` on `subscribe`, honoured per connection. Update the
  spec tables in `aidocs/framework/monitor_status_protocol.md`, and the
  fixture if a scenario uses the field.
- A minimonitor that subscribes while no sample exists must keep reading on
  its own timer until a tick publishes one. This already happens, because the
  client treats a missing sample as unknown.
- Measure with the t2522 bench rounds (`aidocs/benchmarks/monitor_cpu/rounds_t2522.json`,
  `r1` vs impl) on a monitor-only arm to quantify the saving.
