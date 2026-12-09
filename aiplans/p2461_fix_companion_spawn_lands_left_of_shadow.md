---
Task: t2461_fix_companion_spawn_lands_left_of_shadow.md
Base branch: main
Output branch: main
---

# t2461 — Companion minimonitor lands left of an existing shadow

## Context

When a companion minimonitor is added to an agent window that already holds a
bound helper pane (shadow or scratchpad), `_companion_check_and_split`
(`.aitask-scripts/lib/agent_launch_utils.py:3040`) runs
`split-window -h … -t <agent_pane>` without `-f`. tmux splits only the agent's
own cell, so the companion lands between the agent and the helper:
`[agent | minimonitor | shadow]`. The usual order (companion first, then
shadow) gives `[agent | shadow | minimonitor]`. `ait minimonitor --respawn-all`
(t2460) fill-in triggers the reverse order, and so do the TUI switcher's
companion key and any `maybe_spawn_minimonitor` call after a shadow opened.

### Review findings, each reproduced on a private tmux 3.8 server

1. **`-f` alone drifts.** At 160 columns, `kill-pane <companion>` (fleet
   despawn) + full-height `-l 40` split (fill-in), repeated, moved the agent
   58 → 43 → 31 → 23 → 17. `kill-pane` hands the companion's columns to the
   shadow, and `-f` shrinks existing columns proportionally.
2. **Full height beside a stacked helper** must be proven live (a pad under
   the agent + `-f`: full height, stable).
3. **Narrow windows drift if correction is skipped** (W=120: 38 → 6, W=100:
   23 → 2).
4. **Pane title rows**: with `pane-border-status top` a full-height pane is
   `top=1, height=34` of 35 rows; with `bottom`, `top=0, height=34`.
5. **Zero shadow width**: `split -l 0` gives a 1-column shadow, and reserving
   0 for it squeezed the companion (118/1/39).
6. **Pane scrollbars** (tmux ≥ 3.6): `#{pane_width}` is content width (cell −
   scrollbar width − pad), while `split -l` / `resize-pane -x` size the
   **cell**. A left scrollbar shifts `#{pane_left}` by width+pad, but only on
   panes wide enough to draw one: a tiny shadow draws no scrollbar, so it
   reports content 1 and an unshifted left. Cell widths therefore cannot be
   recovered from pane lefts or widths in general.
7. **Narrow floor**: a `min(20, avail//2)` fallback turned a valid 19/1/40
   (W=62, 1-column shadow) into 10/10/40, so the fallback must be a floor.
8. **Launch scope**: `shadow_pane_width: 0` launches a 1-column shadow today.
   That launch is kept; only the restore maps 0 to the effective 1 column (a
   negative value makes the shadow split itself fail: "invalid tiled geometry
   too small").
9. **Minimum cells**: with scrollbars, tmux's minimum pane cell is overhead+1
   (overhead = scrollbar width + pad). Zero-width shadow, W=160, left
   scrollbars width=3/pad=1: an agent target of 117 left 117/5/36, the shadow's
   minimum taken from the companion. Bounding the target by overhead+1 gives
   113/5/40.
10. **tmux 3.3a** (also exercised by this repo) has no scrollbar options, so
    the live suite must probe them and skip only those scenarios. A probe
    `show -gv <option>` returns rc 1 "invalid option" for an unknown option.
11. **Mixed per-pane scrollbar settings**: W=50, agent and shadow with left
    scrollbars `width=5,pad=1` (`set -p`), companion `width=1,pad=0`. After the
    split the cells are 2/6/40. With the overhead taken from the companion
    (1), the agent resize gave 6/6/36, and `resize-pane -t C -x 40` returned rc
    0 but left 36. The three settings can be read per pane through formats:
    `#{pane-scrollbars}`, `#{pane-scrollbars-position}` and
    `#{pane-scrollbars-style}` printed `on/left/width=5,pad=1` for agent and
    shadow and `on/left/width=1,pad=0` for the companion. Without the
    scrollbar feature (tmux 3.3a), every pane expands them to the same empty
    value. So the guard requires identical scrollbar settings on every pane of
    the row, and a mixed row is left exactly as the split made it (companion
    cell 40).

### Final rule, prototyped on the same server

```
after: split-window -h -f -l <width> -t <agent>      (companion C)
read:  one list-panes over the window (ids, lefts, tops, widths, heights,
       window_width, shadow target)
guard: ordinary layout (see §4) — ordering + vertical extents only
ovh    = width − C.content_width                    (C is wide: draws its bar)
mc     = ovh + 1                                    (tmux minimum cell)
avail  = window_width − width − 2                   (agent cell + shadow cell)
lo, hi = mc, avail − mc          → skip when hi < lo (both minima cannot fit)
base   = max(avail − Sw, max(1, min(20, avail // 2)))   (Sw = max(1, setting))
target = min(hi, max(lo, base))
resize-pane -t <agent> -x target                    (cell units)
```

One resize is enough. Re-running the whole table below without a follow-up
companion resize gave identical cells, and the companion stayed 40 in every
accepted case. The only case where a follow-up resize was ever needed (mixed
per-pane scrollbars, finding 11) is refused by the guard, and there the
follow-up returned rc 0 without restoring anything. Results over 4 kill+fill
cycles, cells agent/shadow/companion, identical from the first fill on:

| case | cells |
|---|---|
| W=160 Sw=60, plain / titles top | 58/60/40 |
| W=160 Sw=60, scrollbars right | 58/60/40 (content 57/59/39) |
| W=160 Sw=60, scrollbars left width=3,pad=1 | 58/60/40 (content 54/56/36) |
| W=160 Sw=0, scrollbars left width=3,pad=1 | 113/5/40 |
| W=160 Sw=0, plain | 117/1/40 |
| W=120 Sw=60, scrollbars right | 20/58/40 |
| W=100 Sw=60 | 20/38/40 |
| W=62 / W=63, Sw=1 | 19/1/40 / 20/1/40 |
| W=52 Sw=1, scrollbars left 3+1 | 5/5/40 |
| W=51 Sw=1, scrollbars left 3+1 | skipped (hi < lo) |

A stacked pad moves with the agent. Resizing the shadow instead grows the
companion, so the agent is the pane to resize.

## Implementation

### 1. One reader for `shadow_pane_width`, launch behaviour unchanged

In `agent_launch_utils.py`:

```python
DEFAULT_SHADOW_PANE_WIDTH = 60

def shadow_pane_width_setting(tmux_cfg) -> int:
    """`tmux.shadow_pane_width` exactly as the shadow launch reads it:
    `int(value)`, or the default on TypeError/ValueError. No range check."""

def shadow_pane_effective_width(tmux_cfg) -> int:
    """Columns a launched shadow actually gets (t2461): tmux clamps
    `split-window -l 0` to one column, so values < 1 count as 1."""
    return max(1, shadow_pane_width_setting(tmux_cfg))
```

`monitor_core.spawn_shadow` (`monitor_core.py:5272-5275`) replaces its inline
`int(...)`/except with `shadow_pane_width_setting(tmux_cfg)`, which gives
identical results for every input (`"wide"` → 60, `0` → 0, `True` → 1). It
comes through the existing `from agent_launch_utils import (…)` block.

### 2. `_CompanionScan.has_helper` + `_scan_companion_window`

Add `has_helper: bool = False`. In the scan, change the helper branch to `if
is_bound_helper(*helper_targets): has_helper = True` / `else: real_panes += 1`,
and return it. Frozen stand-ins (checked first) and monitor/companion panes
never set it.

### 3. `_companion_check_and_split`: split and row restore

- New kwarg `shadow_width: int = DEFAULT_SHADOW_PANE_WIDTH`.
  `beside_helper = scan.has_helper` inside the `rc == 0` block (default False).
- `if full_height or beside_helper: split_argv.append("-f")`, with the comment
  extended (t2461).
- After a successful split, when `beside_helper` and a companion id was
  printed, call `_normalize_companion_row(agent_pane, companion_pane, width,
  shadow_width)` while still under the spawn lock. It never changes the return
  value.

`maybe_spawn_minimonitor` passes `shadow_width=shadow_pane_effective_width(tmux)`
from the `tmux` block it already parses. It defaults when the config is
missing or unreadable.

### 4. Row restore: pure functions + one read + at most two resizes

- `_companion_row_target(avail, overhead, shadow_width) -> int | None` (pure):
  `sw = max(1, shadow_width)`, `mc = max(0, overhead) + 1`, `lo, hi = mc,
  avail − mc`. It returns None if `hi < lo`, else `min(hi, max(lo, max(avail −
  sw, max(1, min(_COMPANION_ROW_MIN_AGENT_COLS, avail // 2)))))`, with
  `_COMPANION_ROW_MIN_AGENT_COLS = 20`. Invariant when not None: `mc ≤ target ≤
  avail − mc`.
- `_companion_row_layout(rows, agent, companion) -> bool` (pure; `rows` maps
  pane id → `(left, top, width, height, shadow_target, scrollbars)`, where
  `scrollbars` is the raw `pane-scrollbars|position|style` triple). True only
  for the
  ordinary layout `[agent column | one shadow | companion]`. It uses **ordering
  and vertical extents only**, never width arithmetic, since per-pane
  scrollbar suppression makes widths and lefts unreliable as cell measures:
  - agent and companion listed; exactly one pane (S) with a non-empty shadow
    target;
  - `agent.left < S.left < C.left`, and no pane has `left > C.left` (C is the
    right-most column);
  - every pane other than S and C has `left == agent.left` and `width ==
    agent.width` (the agent's column, e.g. a stacked pad; same-width cells draw
    the same scrollbar). No pane has `left < agent.left`;
  - vertical: the companion's `[ctop, ctop+cheight)` is the full-height
    reference (title rows included, `window_height` never compared). S has
    exactly that extent, and the agent column's min top / max bottom equal it;
  - scrollbars: every pane of the window reports the same `scrollbars` triple.
    That is what makes the companion's overhead the minimum cell for the agent
    column and the shadow too. A mixed row is refused (finding 11).
- `_normalize_companion_row(agent, companion, width, shadow_width) -> bool`.
  One `list-panes -t <agent> -F
  '#{pane_id}|#{pane_left}|#{pane_top}|#{pane_width}|#{pane_height}|#{window_width}|#{<SHADOW_TARGET_OPTION>}|#{pane-scrollbars}|#{pane-scrollbars-position}|#{pane-scrollbars-style}'`
  read (shadow option name from `helper_panes`; the style value holds commas
  but never `|`, and is last, so a partition from the left keeps it whole). rc ≠ 0, a non-int field or a False
  layout → False. Then `overhead = width − C.width`, and it gives up (False)
  when `overhead < 0`, i.e. the content is wider than the requested cell.
  `avail = window_width − width − 2`, and the target comes from
  `_companion_row_target` (None → False). It runs one `resize-pane -t <agent>
  -x <target>` and returns `rc == 0`. The agent's current cell width is not
  measurable from content widths, so the call is not skipped when the row is
  already right: a resize to the current size is a tmux no-op (the
  "unchanged" rows of the live table prove it).
- Docstring limits: a hand-widened shadow is reset on the next fill-in. A
  vertical shadow (`default_split: vertical`) sits in the agent's column and
  fails the layout test (`-f` alone is stable there). When both minimum cells
  cannot fit, nothing is resized. Sitrep (`full_height=True`, no helper) never
  reaches this code.

### 5. Unit tests — `tests/test_helper_panes.py`, beside `OccupancyCheckTests`

`_OccupancyTmux` renders any requested `#{…}` from per-pane dicts. Add a
`resize-pane` recorder (rc 0) and geometry keys to the fixtures. New
`CompanionGeometryTests`:
- split argv: a shadow → the exact `-h -f` argv; a scratchpad → `-f`; agent
  alone / agent + an ordinary pane → the exact default argv and no geometry
  read; a frozen pane with a retained target → no `-f`; `full_height=True` + a
  helper → one `-f`;
- `has_helper` True/False from `_scan_companion_window`;
- `_companion_row_target(avail, overhead, sw)` table: (118,0,60)→58,
  (78,0,60)→20, (58,0,60)→20, (20,0,1)→19, (21,0,1)→20, (118,0,0)→117,
  (118,4,0)→113, (118,1,60)→58, (78,1,60)→20, (10,4,1)→5, (9,4,1)→None,
  (1,0,60)→None. The invariant holds over a sweep of avail 2..300 × overhead
  0..6 × sw in {−3,0,1,30,60,200};
- `_companion_row_layout`: plain row → True; titles top (all top 1, height 34)
  → True; a stacked pad → True; scrollbar-left lefts with a tiny unshifted
  shadow (lefts 4/118/124, content 110/1/36, as measured post-split) → True;
  all-empty scrollbar triples (tmux 3.3a) → True; a mixed triple (agent and
  shadow `on|left|width=5,pad=1`, companion `on|left|width=1,pad=0`) → False;
  an extra pane in another column → False; a vertical shadow → False; two shadows → False; a pane right
  of the companion → False; the shadow with a shorter extent → False;
- normaliser I/O: drifted plain row (W=160, width 40, C content 40) → exactly
  one call, `[resize-pane -t %1 -x 58]`, and no resize of the companion;
  scrollbar-left zero-shadow row (C content 36, sw 1) → `-x 113`; hi < lo → no
  resize; `C.width > width` → no resize; non-int geometry → no resize; a failed
  read → no resize, while the split still returns `(True, "%99", "%1")`;
- readers: `shadow_pane_width_setting` — `{}` → 60, `"wide"` → 60, `0` → 0,
  `-3` → −3, `"45"` → 45, `True` → 1; `shadow_pane_effective_width` — `0` → 1,
  `-3` → 1, `{}` → 60.

Suites that must stay green unchanged: `test_sitrep_window.py`,
`test_minimonitor_fleet.py`, `test_minimonitor_instance_guard.py`,
`test_tui_switcher_companion_spawn.py` (their gateways render geometry as "",
so the restore skips), and `test_monitor_shadow_pick.py`.

### 6. Live geometry check — new `tests/test_companion_geometry_live.sh`

It runs on a private `tmux -L ait_t2461_$$ -f /dev/null` socket (trap
cleanup; TMPDIR via `tests/lib/run_tmpdir.sh`). The whole file skips only when
tmux is missing. It drives the real `_companion_check_and_split` through a
Python driver, with `AITASKS_TMUX_SOCKET` pointing at the socket and
`_COMPANION_ARGV` patched to `sleep 9999`. Helpers carry the real target
options, and the shadow is created with `split-window -h -l <Sw>`, like
`spawn_shadow`. **Cell** widths are read from `#{window_layout}` by a test-only
parser that accepts both the classic `WxH,x,y` cell grammar (tmux ≤ 3.7, e.g.
3.3a) and the 3.8 JSON form (`"w":…,"x":…`). Every scenario runs 4 cycles of
`kill-pane <companion>` + spawn, asserting all three cells on every cycle:

- core (any tmux): A W=160 `[agent | shadow 60]` → 58/60/40 from the first
  fill; B the normal 58/60/40 start → unchanged; C a stacked pad, no shadow →
  companion right-most, cell 40, vertical extent = the agent column's; D agent
  + stacked pad + shadow → 58/60/40; E W=120 → 20/58/40, W=100 → 20/38/40;
  F `pane-border-status top`, H=35 → 58/60/40, companion top 1 / height 34;
  H W=160 Sw=0 → 117/1/40, W=62 Sw=1 → 19/1/40, W=63 Sw=1 → 20/1/40;
- scrollbars (only when `show -gv pane-scrollbars` and `show -gv
  pane-scrollbars-style` both succeed; otherwise print `SKIP: scrollbar
  scenarios (tmux <version> has no pane-scrollbars)` and keep the core
  results): G1 scrollbars right, W=160 Sw=60 → 58/60/40; G2 left `width=3,pad=1`
  → 58/60/40; G3 left 3+1, Sw=0 → 113/5/40; G4 W=52 Sw=1 → 5/5/40; G5 W=51
  Sw=1 → no resize issued, companion cell 40; G6 mixed per-pane settings
  (W=50, global style `width=1,pad=0`, which the new companion inherits, and
  `set -p` overrides `width=5,pad=1` on the agent and the shadow, Sw=6) → on
  every refill: no restore resize issued (the driver wraps the gateway and
  records `resize-pane` calls), and the companion is the right-most cell, 40
  wide. Exact cells are asserted only on the first fill (2/6/40). Later fills
  measured 1/7/40, which is tmux's own result for an untouched mixed row, not
  something this code guarantees;
- pre-fix control: A with `_normalize_companion_row` patched to a no-op →
  agent cell < 58 after cycle 1, so the check can fail.

### Post-phase (risk mitigations)

1. [companion_geometry_doc] In `aidocs/framework/shadow_agent.md`, add
   `### Rule: a companion added beside a helper is a full-height right column`
   right before `## Feedback freshness`. Current state only: the `-f` rule; the
   row restore (ordering/extent guard with the companion's extent as the
   full-height reference; overhead measured from the companion; the
   minimum-cell bounds and skip; the identical-scrollbar-settings
   requirement; the target formula and its 20-column floor; the single agent
   resize in cell units); the two
   width readers (launch value unchanged, effective width ≥ 1 for the
   restore); the limits. It names `CompanionGeometryTests` and
   `tests/test_companion_geometry_live.sh` as the proofs. Verify with
   `grep -n "full-height right column" aidocs/framework/shadow_agent.md`.

## Verification

```bash
python3 tests/test_helper_panes.py
python3 tests/test_sitrep_window.py
python3 tests/test_minimonitor_fleet.py
python3 tests/test_minimonitor_instance_guard.py
python3 tests/test_tui_switcher_companion_spawn.py
python3 tests/test_monitor_shadow_pick.py
bash tests/test_companion_geometry_live.sh
bash tests/test_no_raw_tmux.sh
```

## Step 9 (Post-Implementation)

Current-branch mode: commit code + tests + doc (`bug: … (t2461)`), commit the
plan via `./.aitask-scripts/aitask_task_commit.sh`, record the
`risk_evaluated` gate, and archive per the workflow.

## Risk

### Code-health risk: low
- A geometry read plus at most one `resize-pane` call now run on every
  helper-window companion spawn. They change the layout callers such as the
  switcher and respawn-all produce, and `spawn_shadow`'s width read moves to a
  shared helper with identical results. This is bounded by a narrow
  precondition and covered by unit and live tests · severity: low (residual:
  the behaviour and its limits are documented by inline post-phase
  companion_geometry_doc) · → mitigation: inline post-phase companion_geometry_doc

### Goal-achievement risk: low
- Layouts outside the precondition (e.g. two agents plus one shadow, or a hand-
  arranged window) still get only `-f`, so they can still drift across fleet
  cycles. That is intentional, to avoid fighting a user's arrangement, but it
  does not fix every layout · severity: low · → mitigation: companion_layout_drift_other_layouts

### Planned mitigations
- timing: post-phase | name: companion_geometry_doc | type: documentation | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: code-health (layout change and its limits not discoverable) | desc: Document the -f + row-restore rule, its precondition and limits in aidocs/framework/shadow_agent.md
- timing: after | name: companion_layout_drift_other_layouts | type: enhancement | priority: low | effort: medium | inline_risk: low | added_complexity: medium | addresses: goal-achievement (layouts outside the restore precondition can still drift) | desc: Measure fleet despawn/fill-in drift on an isolated tmux server for layouts outside the t2461 precondition (two agents + one shadow, vertical shadow + horizontal pad, hand-arranged rows) and decide whether to widen _normalize_companion_row | created: t2479

## Final Implementation Notes

- **Actual work done:** as planned. `agent_launch_utils.py` gains
  `DEFAULT_SHADOW_PANE_WIDTH`, `shadow_pane_width_setting`,
  `shadow_pane_effective_width`, `_CompanionScan.has_helper`,
  `_COMPANION_ROW_FORMAT`, `_RowPane`, `_companion_row_target`,
  `_companion_row_layout` and `_normalize_companion_row`.
  `_companion_check_and_split` adds `-f` beside a helper and calls the restore
  under the spawn lock. `maybe_spawn_minimonitor` passes `shadow_width`.
  `monitor_core.spawn_shadow` reads its width through
  `shadow_pane_width_setting` (identical results). Post-phase doc rule added
  to `aidocs/framework/shadow_agent.md`.
- **Deviations from plan:** in the live test, (1) scenario F asserts the
  companion's own `#{pane_top}`/`#{pane_height}` (1/34). Layout cells include
  the title row (y 0, h 35), so cell geometry cannot show it. (2) The pre-fix
  control X starts from B's normal 58/60/40 layout, because a first fill from
  `[99 | 60]` lands at 74/45/40 without the restore, above 58, so it proves
  nothing. With the restore patched out, cycle 1 then drifts below 58.
- **Issues encountered:** the live driver's companion sleeper first shared its
  command line with the agent and shadow sleepers, and the scan correctly read
  those panes as an already-booting companion and refused the split. The
  companion now runs `sleep 8888`. A per-scenario counter inside `$( )` never
  advanced, so the socket name is now `<prefix>_$BASHPID`.
- **Key decisions:** the restore's guard uses ordering and vertical extents
  only, plus identical per-pane scrollbar settings. Per-pane scrollbar
  suppression makes widths and lefts unreliable as cell measures.
- **Verification:** `test_helper_panes.py` (56 tests),
  `test_sitrep_window.py`, `test_minimonitor_fleet.py`,
  `test_minimonitor_instance_guard.py`, `test_tui_switcher_companion_spawn.py`,
  `test_monitor_shadow_pick.py` and `test_no_raw_tmux.sh` all pass.
  `test_companion_geometry_live.sh`: 194/194 on tmux 3.8. With a shim that
  rejects the scrollbar options the way tmux 3.3a does, the scrollbar block is
  skipped and 135/135 core assertions pass. In-process mutants: the restore
  patched out turns 2 tests red, and the helper detection patched out turns 6
  red. Final figures after the three post-review change requests below:
  test_helper_panes 64 OK, live 249/249, all other suites listed above green.
- **Documentation review:** `aidocs/framework/shadow_agent.md`: level=findings:1,
  prose=ok, reader=not-run(untagged), claims=ok. The one finding (no `depth`
  frontmatter) is left as it is: aidocs pages are contributor engineering docs
  and carry no frontmatter. Prose fixes made during review: present tense in
  place of "shrank", no bold for emphasis, and the launch/restore width readers
  reworded into two sentences. Claims were checked against
  agent_launch_utils.py, monitor_core.py, helper_panes.py and both test files.
  The vertical-shadow "`-f` alone is stable" claim was measured on tmux
  (119/40 over 5 cycles), and `join-pane` keeping `@aitask_shadow_target` was
  measured too.
- **Upstream defects identified:** None

## Post-Review Changes

### Change Request 1 (2026-12-09)
- **Requested by user:** three review concerns. (1) YAML
  `shadow_pane_width: .inf` makes `int()` raise OverflowError in the new
  reader, which `maybe_spawn_minimonitor`'s broad catch turned into skipping
  every minimonitor setting (`auto_spawn: false` ignored, width back to 40).
  (2) The layout guard accepted any same-width pane stacked in the agent
  column, so two stacked agents beside a shadow were resized to 58 although
  the plan leaves two-agent layouts alone. (3) Live G5 lacked the 40-column
  companion assertion.
- **Changes made:** (1) `shadow_pane_width_setting` also catches
  OverflowError, so `inf`/`-inf` → 60 for the launch too. The shadow-width
  read moved to the end of the `tmux` block, so it cannot mask the
  minimonitor or monitor settings. (2) `_COMPANION_ROW_FORMAT` reads
  `@aitask_scratchpad_target`, and `_RowPane.pad_target` was added. The guard
  requires every non-agent pane in the agent column to be a scratchpad bound
  to that agent. (3) The driver prints `cw=<companion cell>`, and G5, G6 and
  the new scenario S assert `cw=40`.
- **Tests:** unit cases for an unmarked stacked pane, a pad bound to another
  agent (with a positive control) and two stacked agents end to end, plus
  `inf`/`-inf`/`nan` reader rows and a public-entry fixture
  (`maybe_spawn_minimonitor` + YAML `.inf`: `auto_spawn: false` refuses and an
  explicit spawn splits at 73). New live scenario S (an unmarked pane under
  the agent + shadow → no restore resize, companion 40, full height). Each
  mutant goes red:
  - both concern-1 fixes reverted → the fixture and the `inf` rows fail;
  - pad check removed → the 3 new layout and restore cases fail;
  - pad check removed, live S → `58/60/40 resizes=1`.

  With the fixes: test_helper_panes 59 OK, the live test 219/219, the other
  suites unchanged and green.
- **Found while fixing (2):** the row guard read raw helper targets with no
  `@aitask_frozen` check. A frozen stand-in that retained a shadow or pad target
  would have counted as a helper, breaking the frozen-first rule every helper
  filter follows. The geometry read now includes `@aitask_frozen`, and
  `_RowPane.helper_target()` returns "" for a frozen pane. Unit cases: layout
  (frozen pad, frozen shadow, each with an unfrozen positive control) and end
  to end through the read. Mutant (frozen ignored) → both fail. test_helper_panes
  61 OK, live 219/219.
- **Files affected:** `.aitask-scripts/lib/agent_launch_utils.py`,
  `tests/test_helper_panes.py`, `tests/test_companion_geometry_live.sh`,
  `aidocs/framework/shadow_agent.md`.
- **Concern resolutions:** none of the three items concerned documentation.
  The doc's guard bullet now states the bound-scratchpad rule the code
  enforces (`aidocs/framework/shadow_agent.md`, row-restore bullet).

### Change Request 2 (2026-12-09)
- **Requested by user:** the layout guard took any pane with a non-empty
  shadow target as the row's shadow, without checking it is bound to the
  selected agent. A shadow moved in with `join-pane` keeps its binding to an
  agent in another window. On it, `-f` alone gave 54/64/40, but the restore
  resized that hand-arranged row to 58/60/40.
- **Changes made:** `_companion_row_layout` requires the one (non-frozen)
  shadow to be bound to the agent. The scan is unchanged, so the split stays
  full height beside any bound helper.
- **Tests:**
  - Unit: a layout refuse case ("shadow bound to another agent"), and an end
    to end case asserting `-f` in the split plus no resize, with a positive
    control bound to `%1`.
  - Live: new scenario M, a shadow bound to a pane in another window: no
    restore resize, companion right-most, 40, full height.
  - Mutant with the binding check removed: both unit cases fail, and live M
    gives `58/60/40 resizes=1` (fixed: 73/45/40 then 54/64/40, resizes 0).
  - Verified on tmux that `join-pane` keeps `@aitask_shadow_target`.
  - Results: test_helper_panes 62 OK, live 240/240, other suites green.
- **Files affected:** `.aitask-scripts/lib/agent_launch_utils.py`,
  `tests/test_helper_panes.py`, `tests/test_companion_geometry_live.sh`,
  `aidocs/framework/shadow_agent.md`.
- **Concern resolutions:** not a documentation item. The doc's row-restore
  bullet now states the binding rule the code enforces.

### Change Request 3 (2026-12-09)
- **Requested by user:** the guard compared raw shadow and scratchpad
  targets with the agent id. `monitor_core.normalize_shadow_target` and the
  `helper_panes` readers strip whitespace, so a padded binding to the agent
  (valid everywhere else) got no restore (54/64/40 instead of 58/60/40).
- **Changes made:** `_RowPane.helper_target()` strips the binding and tests
  frozen with `frozen.strip()`. That is the same rule as
  `helper_panes.is_bound_helper`, `helpers_bound_to` and the frozen check
  there. A blank target or frozen value counts as unset.
- **Tests:**
  - Unit: a layout table (padded shadow and pad bindings to `%1` bind; padded
    `%7` does not; a blank frozen value is not frozen; a blank shadow target
    is no shadow), plus an end to end case (` %1 ` gets `-x 58`).
  - Live: scenario P, a padded binding, gives 58/60/40.
  - Mutant with a raw comparison: the 4 padded and blank-frozen cases fail,
    and live P gives 54/64/40.
  - Results: test_helper_panes 64 OK, live 249/249, other suites green.
- **Files affected:** `.aitask-scripts/lib/agent_launch_utils.py`,
  `tests/test_helper_panes.py`, `tests/test_companion_geometry_live.sh`,
  `aidocs/framework/shadow_agent.md`.
- **Concern resolutions:** not a documentation item. The row-restore bullet
  now says bindings are read whitespace-stripped.
