---
Task: t2690_fix_mm_probe_stale_completed_panes_site.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2690: Repair the benchmark probe after the completion rename

## Context

`aidocs/benchmarks/monitor_cpu/mm_probe.py` resolves all its patch sites at start and exits on a missing one. Commit b6ba28d67 (2026-12-18) replaced `MiniMonitorApp._compute_completed_panes` (a frozenset of pane ids) with `_compute_completion` (a dict, pane id to state), so every benchmark arm with a probe launch exits at start. This blocks the re-measurement in t2552.

Checked on current code:

- `MM_PROBE_CHECK=1` against this checkout exits 3 with `patch site missing: MiniMonitorApp._compute_completed_panes`.
- The 11 server patch sites in `srv_probe.py` all resolve.
- The old method is the only function name in the `live_stacks.py` tables that no longer exists.
- The server's `completed` set holds only panes in state DONE. The client's dict also holds ARCH (archived without a recorded end).
- The benchmark project's finished tasks have no `archival_id` and no `workflow_done` record. All of them are ARCH, so the server's set is empty in every benchmark arm.
- Each full server tick publishes a freshly dated `options` sample, so every such delta has a top-level member. The probe then never sees an idle-only delta, and `a5a` and `a5b` do not act. Seven encoder updates gave seven `options` deltas with samples and none without. The `r1` switch stops the samples.
- Stored t2484 captures carry the old function name.

Outcome: probe launches start again, `a1` and `a5a` work with the new type, older recordings still compare correctly, and a test catches the next rename.

## Implementation steps

1. **`mm_probe.py`**
   - `APP_SITES`: `_compute_completed_panes` becomes `_compute_completion`.
   - `a5a` loop: the same rename. It stores and returns the method's previous result, so the type does not matter. The app reads the dict and never changes it. The eligibility rule stays as it is.
   - `a1`: keep it, with a value of the new type. Move the replacement out of `main()` into a module-level factory, so that a test can call it:
     ```python
     def server_completion(orig, done_state):
         """The a1 replacement for MiniMonitorApp._compute_completion. The server
         publishes DONE panes only, so ARCH ones are absent from its answer."""
         def completion(self):
             state = getattr(self._monitor, "_state", None)
             try:
                 if state is not None and state.subscribed:
                     done = dict.fromkeys(state.completed, done_state)
                     P.bump("a1_server_set_used")
                     return done
             except Exception as exc:  # noqa: BLE001 - e.g. nothing held yet
                 P.n["a1_error"] = repr(exc)[:200]
             P.bump("a1_fallback_local")
             return orig(self)
         return completion
     ```
     In `main()`: `App._compute_completion = server_completion(App._compute_completion, msh.COMPLETION_DONE)`.
   - Add `(msh, "COMPLETION_DONE")` to `sites`, because `a1` now depends on it.

2. **`srv_probe.py`**: honour `MM_PROBE_CHECK=1`. After its patch-site loop, print `OK <n> patch sites resolved` and return 0 before anything is patched or served. Put the site tuple in a variable so that it can be counted. This is a small addition to the task: a renamed server method would break the benchmark in the same way.

3. **`live_stacks.py`**
   - `COUNTER_SITES`: rename the label and the function suffix, since the label must equal the probe's counter name.
   - `LIVE_ROWS`: add `_compute_completion` → "completed set" and keep the old name. Older captures have it, and so do minimonitors that still run older code.
   - `compare`: add `LEGACY_SITES = {"_compute_completion": "_compute_completed_panes"}`, new label to old name. `compare_counters` uses it on both sides:
     - the timer is read under the new label, else under the old one, else 0 as today;
     - a sampled frame counts for the site when it matches the new or the old suffix.

     The row is printed under the current label. Without this, an older recording would show 0 ms on both sides, which looks like perfect agreement.

4. **New test `tests/test_monitor_cpu_probe_sites.py`** (unittest; subprocesses run with `sys.executable`, inherited `MM_*` variables removed)
   - **Patch sites**
     - `mm_probe.py` with `MM_PROBE_CHECK=1` and `MM_PROBE_PROJ=<repo>` exits 0 and prints `OK`.
     - Negative control: the same with `MM_PROBE_EXTRA_SITE=_no_such_method` exits 3 and names the site.
     - `srv_probe.py` with `MM_PROBE_CHECK=1` exits 0 and prints `OK`.
   - **Tables**
     - The application entries of `live_stacks.COUNTER_SITES` (labels without a dot) equal `mm_probe.APP_SITES`, in name and async flag.
     - `live_stacks` maps both the new and the old method name to "completed set".
   - **`a1` behaviour**, with one DONE pane and one archived-only pane in the same snapshots:
     - the real `StatusServer._completed`, on a stub, returns only the DONE pane;
     - the real `MiniMonitorApp._compute_completion` returns `{done: DONE, archived: ARCH}`;
     - the `a1` replacement, given the server's non-empty set, returns exactly `{done: DONE}`;
     - when the client is not subscribed, it returns the local result.
   - **`compare` on older data**: a small synthetic capture and probe file with known non-zero CPU on both sides, once with the old name and once with the new one. Both give the same non-zero `counter_ms` and `reads_ms` for the site.

5. **Docs**
   - `README.md` in the benchmark directory:
     - `MM_PROBE_CHECK=1` works for both probes.
     - `a1` row: an archived task without a recorded end shows as live. In the benchmark project that is every finished task, so the server's set is empty there.
     - `a5a` and `a5b` rows, plus a short note: while the server publishes `options` samples, these switches may act on no tick at all. Check `ticks_eligible` before using their figures. `r1,a5a` is the combination that lets the reuse run.
   - `aidocs/framework/monitor_status_protocol.md`, the `completed` entry (about line 477): it names the removed `_compute_completed_panes` and `is_task_completed`, and says "Done or already archived". Correct it to the server's rule: panes whose run recorded its end (`task_completion` is `COMPLETION_DONE`), without archived-only ones.
   - The dated `results_*.md` files stay as they are. They record past runs.

Not in scope: comparing option samples in the probe, changing the eligibility rule, and changing the benchmark's fixture tasks.

After review: Step 9 (Post-Implementation) for merge, gates and archival. Then tell t2552 with `ait note` that its blocker is gone.

## Files to change

- `aidocs/benchmarks/monitor_cpu/mm_probe.py`
- `aidocs/benchmarks/monitor_cpu/srv_probe.py`
- `aidocs/benchmarks/monitor_cpu/live_stacks.py`
- `aidocs/benchmarks/monitor_cpu/README.md`
- `aidocs/framework/monitor_status_protocol.md`
- `tests/test_monitor_cpu_probe_sites.py` (new)

## Verification

1. `~/.aitask/venv/bin/python -m unittest tests.test_monitor_cpu_probe_sites` passes. Controls on scratch copies:
   - with the unfixed `mm_probe.py` and `live_stacks.py`, the site check and the table check fail;
   - with an `a1` replacement that always returns `{}`, the `a1` check fails;
   - without the `LEGACY_SITES` lookup, the older-data check fails.
2. `tests/test_monitor_status_protocol.py` passes, because it reads the protocol document.
3. Real benchmark arms on a scratch base. They use their own tmux socket, and the probe comes from the working tree. Short windows, 4 clients, quiet panes, `--launch probe1`:

   | Arm | Must show |
   |---|---|
   | no ablation | clients start; `_compute_completion` counter above 0 |
   | `--abl a1` | `a1_server_set_used` above 0, no `a1_error` (the mapping itself is proven by the unit test) |
   | `--abl r1,a5a` | `a5a_reused_compute_completion` above 0 |
   | `--abl a5a` | diagnostic only: `ticks_eligible` is reported and may be 0 |
   | `probe0`, no ablation | clients start (t2552 uses this launch) |

   These runs check function only. Their CPU figures are not used or recorded.
4. The full `live_stacks.py --selftest` is not used as a pass criterion: it has a known unrelated failure (t2620).

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
