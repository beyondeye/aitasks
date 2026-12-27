# Load of the status server's file-overlap job

What the overlap job (`monitor_status_protocol.md`, "File overlaps") costs a
status server with 1, 30 and 90 subscribers, and what 90 clients cost when no
server covers them.

**Result.** The work does not grow with the number of subscribers. Whether the
95th percentile of the refresh time stays within the limit of 10 ms is
unresolved at 30 and 90 subscribers: the acceptance measurement neither shows nor
excludes a larger increase. The first measurement missed the limit at 30
subscribers.

## Method

- **Harness:** `overlap_load.py run`, four runs of 900 s per server arm, each
  after 30 s of warm-up. Each run is a real `StatusServer` with a real
  `TmuxMonitor`, its own tmux server and its own scratch project.
- **Fixture:** 20 `Implementing` tasks in ten pairs. Each pair shares one
  declared file, so every subscriber must hold 20 results of level `low`.
- **Valid arms:** every map is checked when it arrives and must hold exactly the
  fixture's project and results. Every scan must be `SCAN:ok`. Without a server, a
  scan may also find the lock held. All arms were valid.
- **Rule for the refresh limit,** fixed before the measurement: a 95 % interval of the p95
  difference, from resampling paired blocks of 15 s. The limit is met when the
  whole interval is at most 10 ms, missed when all of it is above, and unresolved
  otherwise.
- **Code:** HEAD `6b9dc18ef` with this job added in the working tree.
- **Host:** 24 CPUs in normal use. The 1-minute load was 4.3 before the
  measurement and 4.6 after it. All arms ran side by side.
- **Not measured:** dense overlap patterns, more than one project per server,
  and agent panes with changing content.

## Acceptance measurement

"on" and "off" say whether the subscribers asked for overlaps. "own" is the
server process, "children" the processes it starts, scans included.

| Arm | Refreshes | p50 / p95 / max ms, pooled | p95 of the single runs | Scans per run | Seconds between scans | Parses per run | Lookups per run | CPU own + children, % of a core | RSS MB | Bytes/s per subscriber | of it overlaps |
|---|---|---|---|---|---|---|---|---|---|---|---|
| s1_off | 1163 | 88.5 / 132.9 / 859.0 | 125.3 to 137.8 | 0 | - | 0 | 0 | 0.9 + 0.7 to 0.8 | 54 | 256 to 257 | 0 |
| s1_on | 1164 | 86.5 / 119.5 / 767.8 | 111.5 to 122.3 | 56 to 57 | 15.9 to 16.1 | 56 to 57 | 1 | 0.9 + 1.3 to 1.4 | 54 | 318 to 319 | 62 |
| s30_off | 1163 | 87.1 / 125.3 / 843.9 | 115.8 to 134.4 | 0 | - | 0 | 0 | 0.9 + 0.7 to 0.8 | 54 to 55 | 256 to 257 | 0 |
| s30_on | 1162 | 87.4 / 126.0 / 882.8 | 111.5 to 139.9 | 56 | 15.8 to 16.2 | 56 | 1 | 0.9 to 1.0 + 1.3 to 1.4 | 55 | 318 to 319 | 62 |
| s90_off | 1164 | 86.7 / 122.1 / 820.4 | 113.0 to 135.8 | 0 | - | 0 | 0 | 0.9 to 1.0 + 0.7 to 0.8 | 55 to 56 | 257 | 0 |
| s90_on | 1164 | 87.4 / 125.7 / 798.1 | 122.4 to 138.9 | 56 | 15.9 to 16.1 | 56 | 1 | 0.9 to 1.0 + 1.3 to 1.4 | 56 | 319 | 62 |
| fallback | - | - | - | 57 | 15.2 to 16.2 | 5457 | 90 | 0.4 + 0.6 | 37 | - | - |

| Limit | Outcome |
|---|---|
| Scans, parses and lookups the same at 1, 30 and 90 subscribers | Met: 56 to 57, 56 to 57 and 1 in every run |
| One scan per checkout every 15 to 20 s | Met: 15.8 to 16.2 s |
| p95 of the refresh time at most 10 ms higher | Met at 1 subscriber, unresolved at 30 and 90 |
| CPU does not grow with subscribers | Met: about 0.6 % of a core for scans at every count |
| About 70 bytes/s per subscriber | 62 |

## Refresh time

| Subscribers | Median, on minus off | p95, on minus off | 95 % interval of the p95 difference | Limit, 10 ms |
|---|---|---|---|---|
| 1 | -2.0 ms | -13.4 ms | -20.4 to -7.1 ms | met |
| 30 | +0.3 ms | +0.7 ms | -7.0 to +11.3 ms | unresolved |
| 90 | +0.7 ms | +3.6 ms | -2.9 to +14.0 ms | unresolved |
| All counts together | -0.1 ms | -3.4 ms | -7.1 to +2.2 ms | for information |

- **The last row does not decide.** The limit applies to each count, and the row
  gains from the large negative difference at 1 subscriber. Overlaps cannot make
  refreshes faster, so that difference shows how far this host's own variation
  can move a p95, beyond what the interval covers.
- **Few refreshes meet a scan.** This was looked at afterwards. A scan takes
  about 0.1 s (at most 0.3 s) in a process of its own, and 57 of 3,490 refreshes
  (1.6 %) ran during one. Their median was 94 ms, against 87 ms for the others.
  That share alone does not settle the limit: if all of them had been the slowest
  refreshes, the p95 could have risen by 9.5 ms (1 subscriber), 11.0 ms (30) and
  6.0 ms (90).

## All measurements

p95 of the refresh time, on minus off:

| Measurement | Refreshes per count and side | 1 | 30 | 90 |
|---|---|---|---|---|
| First: 1 x 180 s | about 60 | -7.1 ms | +11.9 ms, missed | -7.3 ms |
| Second: 4 x 180 s | 232 | +1.7 ms | -9.0 ms | +5.9 ms |
| Acceptance: 4 x 900 s | 1,162 to 1,164 | -13.4 ms | +0.7 ms | +3.6 ms |

- **First.** Its limit was judged on the difference itself, and 30 subscribers
  missed it. The harness was changed to repeat each arm after that miss was seen.
- **Second.** The differences were below 10 ms, but their 95 % intervals, from
  resampling single refreshes, reached +17, +30 and +26 ms. That led to the
  interval rule and the longer runs.
- **Before the acceptance measurement** the job changed too: one thread per
  scan instead of a pool, and a last check of the demand right before a process
  starts.
- **One more was stopped** after 11 minutes, because the code and the validity
  check changed. Its data was deleted without being looked at.

## Without a server

The `fallback` row is 90 `OverlapService` instances in one process, as 90
separate clients would run them. They share the snapshot file, so the checkout is
still scanned about once per 16 s. Each instance looks its checkout up once and
parses new scans itself. Real clients are separate processes, so their memory and
interpreter costs are not in the row.
