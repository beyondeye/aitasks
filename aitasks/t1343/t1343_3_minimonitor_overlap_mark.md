---
priority: high
effort: medium
depends: [t1343_1]
issue_type: feature
status: Implementing
labels: [aitask_monitormini]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
created_at: 2026-12-18 12:45
updated_at: 2026-12-23 18:44
---

## Context

Many agents edit one shared checkout. `git status` shows that a file is dirty, never which task dirtied it. Parent t1343 adds an advisory signal: each running task declares the files it will edit, a scan compares the declarations, and minimonitor shows the result. Nothing in this feature blocks, sends keys or stops an agent.

The approved parent design is `aiplans/p1343_parallel_agent_file_conflict_advisory.md`. Read it first: it holds the measurements, the user decisions and the review concerns this child must honour. Decisions that bind every child:

- Declarations come only from a `## Files to change` list in the plan. Plan prose never creates a claim (measured: t1925's plan resolved 5 of 51 prose path tokens).
- Claims live in a separate, gitignored store under `.aitask-gates/<task_id>/claims/` in the main checkout.
- The warning before implementation belongs to t1719, not to this parent.
- No claim before plan approval, no LLM adjudication, no widening from `git status`.
- The scan must not call the slow probes: the gate probe took 5.0 s and the git history map 6.7 s, while locks, status and liveness took about 0.25 s together. About 90 minimonitor processes run on one machine, so they share one scan snapshot.

### This child

This child shows the scan result where the user already watches agents: a mark on each minimonitor row, a counter in the session bar, and a detail view. It depends only on child 1 (`ait claims scan --max-age`, the snapshot file `.aitask-gates/.claims-scan`, and its `TASK:` / `PAIR:` / `SCAN:` lines). Read child 1's archived plan and `aidocs/framework/file_claims.md` for the delivered output contract before planning. It is independent of child 2, but until child 2 lands almost every row will show `~`.

## Key Files to Modify

- `.aitask-scripts/monitor/claims_summary.py` (new): async cached reader.
- `.aitask-scripts/monitor/minimonitor_app.py`: row mark, session bar counter, detail view, budget comment.
- `.aitask-scripts/monitor/minimonitor_keys.py`, `monitor_shared.py`: the `w` key and its help text.
- `tests/test_minimonitor_claims_mark.py` (new), `tests/test_minimonitor_row_budget.py`.
- `website/content/docs/tuis/minimonitor/how-to.md`, `reference.md`.

## Reference Files for Patterns

- `.aitask-scripts/monitor/desync_summary.py`: the 30 s cached subprocess reader to model on.
- `GateSummaryCache` in `.aitask-scripts/monitor/monitor_core.py`.
- `minimonitor_app.py`: the row width budget block (`_MIN_NAME_CELLS = 12`, `PANE_STATUS_MAX_CELLS = 11`, `_name_room`), `_agent_card_text`, `_rebuild_session_bar`.
- `aidocs/framework/tui_conventions.md`, `aidocs/framework/tmux_gateway.md`, `aidocs/framework/testing_conventions.md` (`App.run_test` and `@work` workers).
- Bound minimonitor keys seen on 2026-12-17: tab, enter, k, n, p, e, E, o, c, j, q, s, i, I, m, M, d, space, L, f, Z, F, h, S, x, H and shift+arrows. `w` was free. Recheck.
- Other sessions had uncommitted changes in `minimonitor_app.py`, `minimonitor_keys.py` and `monitor_shared.py` on 2026-12-17. Check `git status` and the in-flight tasks before the first edit, and wait or ask if they are still dirty.

## Implementation Plan

**Files**
- `.aitask-scripts/monitor/claims_summary.py` (new), modelled on `desync_summary.py`
- `.aitask-scripts/monitor/minimonitor_app.py`, `minimonitor_keys.py`, `monitor_shared.py`
- `tests/test_minimonitor_claims_mark.py` (new), `tests/test_minimonitor_row_budget.py`
- `website/content/docs/tuis/minimonitor/how-to.md`, `reference.md`

**Steps**
1. Reader: async only, one entry per project root. Read the snapshot file directly and start `ait claims scan --max-age 30` only when it is old. Keep the snapshot's generation time with the cached value and judge expiry from it at render time, so a row turns `~` when the data passes 30 s even if no refresh arrives. Errors, timeouts and `SCAN:expired` give `unknown` for every row.
2. Row mark after the compare-mode glyph, always present on live agent rows: `⇄` red for overlap, `·` green for clear, `~` dim for unknown. Shapes differ, so colour is not needed. Parked and frozen rows get none.
3. Width: the mark costs 2 cells. The widest prefix goes from 9 to 11, which leaves exactly the 12-cell name floor at width 40. Update the budget comment. If the prefix has grown by then, follow the recorded rule and shorten the status, never add a row.
4. Session bar: `N⇄` when N is above zero, counted from the same data as the rows.
5. Key `w` opens a detail view for the followed agent: shared paths with each task's phase and liveness, possible overlaps, and peers that declared nothing. `w` was free on 2026-12-17. Recheck.
6. Wording: "no declared overlap", never "safe". Nothing here changes a task, sends keys or stops an agent.

**Tests**: rendered text (`widget.render().plain`) for all three states; a planning agent without a claim is `~`, never `·`; two projects do not mix; a slow or failing scan does not block the refresh; a row shown as `·` turns `~` once its snapshot expires with the refresh lock held elsewhere, while a new overlap exists; name floor at width 40; counter matches rows.

## Limits to state in the docs

- The signal starts mostly `unknown`. Today's plans have no list, and one undeclared live peer is enough to prevent `clear`.
- It shows intent, not edits. A file edited without the list or `add` is invisible until t2554_3.
- Until t1719 lands, nothing warns before implementation. `fast` keeps the preflight off until t1719 decides otherwise.
- Approval follows the plan text. Appended progress or closing notes turn a task's rows `unknown` until its next approval.
- It covers tasks on this machine's checkout. Claims made elsewhere are not visible.

## Verification Steps

- `bash tests/run_all_python_tests.sh --test-dir tests` (or the two test modules directly), including the row budget test at width 40.
- In `website/`: `python3 check_links.py --build`. Consider whether a docs screenshot marker is needed (`aidocs/framework/docs_screenshots.md`).
- By hand: with two live tasks approved on the same file, both rows show `⇄`, the bar shows `2⇄`, and `w` names the file.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1343_1** id=2026-12-22T06:58:22Z.29d8667d8dd9445f8ca6df66 from=t1343_1 from_verified=yes at=2026-12-22T06:58:22Z base=6a80d78ab57eb477cb73a49eac0e8435847e2021 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t1343_1, which landed as 6a80d78ab. The contract is in aidocs/framework/file_claims.md ("The snapshot" and "Output"). These are claims about that commit; check them before relying on them.
> | 
> | - Poll with `ait claims scan --max-age N [--wait S] [--refresh-timeout T]`. It prints a shared snapshot (`.aitask-gates/.claims-scan` in the main checkout) when one is fresh (0 <= age < N; an age of exactly N is expired), otherwise one caller refreshes under a lock and the rest wait up to S seconds (default 2). A refresh is bounded by T (default 8 s) plus the bounded_run kill grace (5 s by default). Choose N above the usual refresh time, which is about 0.6 s on the aitasks repository as of today.
> | - Trust verdicts only from `SCAN:ok|<generated>|-`. `SCAN:degraded` (a probe failed) and `SCAN:expired|<generated or ->|<reason>` (stale snapshot, refresh timeout/failure, store unavailable) carry every TASK line as `unknown` and no PAIR line, so never show `clear` or `overlap` from them.
> | - Line shapes (fields percent-encoded with `%` and `|` escaped): `TASK:<id>|<verdict>|<phase>|<claim state>|<liveness>|<planned worktree or ->|<reason>`, `PAIR:<a>|<b>|<approved|proposed>|<path>`, `UNCLAIMED:<path>`, `UNCLAIMED_UNKNOWN:<reason>[|<count>]`, `SCAN:` always last. Verdicts are `overlap`, `clear` or `unknown`. `clear` means "no known overlap at scan time", never "safe to edit".
> | - A published snapshot is capped at 8 MiB. When the output is larger, UNCLAIMED lines are dropped from the end and `UNCLAIMED_UNKNOWN:truncated|<omitted>` says how many. TASK and PAIR lines are never dropped.
> | - Timing flags must be finite (`--max-age` and `--refresh-timeout` > 0, `--wait` >= 0); anything else exits 2. Store errors print `CLAIMS_ERROR:<reason>` and exit 1.

> **👁 note:read** id=2026-12-23T16:44:26Z.0ff1f44b46c7fa800bc58f0c by=t1343_3 at=2026-12-23T16:44:26Z mode=explicit ids=2026-12-22T06:58:22Z.29d8667d8dd9445f8ca6df66
