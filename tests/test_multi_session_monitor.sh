#!/usr/bin/env bash
# test_multi_session_monitor.sh - Verify the multi-session extensions to
# TmuxMonitor and MonitorApp added in t634_2.
#
# Covers:
#   * TmuxPaneInfo.session_name field (added, default "")
#   * TmuxMonitor(all_sessions=True/False) discovery paths
#   * switch_to_pane cross-session vs same-session branching
#   * kill_agent_pane_smart uses pane.session_name (not self.session)
#   * _is_companion_process filtering still applies in multi mode
#   * the own pane is the client's to drop (t2034_2): the producer keeps it,
#     client_view_snapshots filters it
#   * MonitorApp M binding + action_toggle_multi_session behavior
#   * Real tmux: two fake aitasks sessions aggregated in one list
#
# Run: bash tests/test_multi_session_monitor.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# Shared assertion helpers (see tests/lib/asserts.sh).
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
LIB_DIR="$PROJECT_DIR/.aitask-scripts/lib"
MONITOR_DIR="$PROJECT_DIR/.aitask-scripts/monitor"
BOARD_DIR="$PROJECT_DIR/.aitask-scripts/board"
PYPATH="$LIB_DIR:$MONITOR_DIR:$BOARD_DIR:$PROJECT_DIR/.aitask-scripts"

# shellcheck source=lib/venv_python.sh
. "$SCRIPT_DIR/lib/venv_python.sh"
# shellcheck source=lib/tmux_isolation.sh
. "$SCRIPT_DIR/lib/tmux_isolation.sh"
require_isolated_tmux

PASS=0
FAIL=0
TOTAL=0

# --- Tier 1: Python dataclass + TmuxMonitor (mock-based, always run) ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" -c "
from dataclasses import fields
import monitor.monitor_core as tm

names = {f.name for f in fields(tm.TmuxPaneInfo)}
print('HAS_SESSION_NAME:' + str('session_name' in names))

defaults = {f.name: f.default for f in fields(tm.TmuxPaneInfo)}
print('DEFAULT_SESSION_NAME:' + repr(defaults.get('session_name')))
")
mapfile -t lines <<<"$out"
assert_eq "TmuxPaneInfo has session_name field" "HAS_SESSION_NAME:True" "${lines[0]:-}"
assert_eq "TmuxPaneInfo.session_name default is ''" "DEFAULT_SESSION_NAME:''" "${lines[1]:-}"

# --- Tier 1b: discover_panes aggregates across sessions (mock-based) ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch
import monitor.monitor_core as tm
from agent_launch_utils import AitasksSession
from pathlib import Path

# Fake two aitasks sessions.
fake_sessions = [
    AitasksSession(session="sessA", project_root=Path("/tmp/projA"), project_name="projA"),
    AitasksSession(session="sessB", project_root=Path("/tmp/projB"), project_name="projB"),
]

# Build a synthetic list-panes stdout (one agent pane per session).
def make_row(widx, wname, pidx, pane_id, pid):
    # `_LIST_PANES_FORMAT` order, 15 fields (t1705_4 appended the frozen block).
    # Kept at the CURRENT arity: the legacy ones still parse, so a stale builder
    # would pass while exercising a shape production no longer emits.
    parts = [widx, wname, pidx, pane_id, str(pid), "bash", "80", "24", "", "0", "",
             "", "", "", "0"]
    return "\t".join(parts)

rows_a = make_row("1", "agent-t42-claudecode", "0", "%1", 1001) + "\n"
rows_b = make_row("1", "agent-t43-claudecode", "0", "%2", 1002) + "\n"

def fake_tmux_run(cmd, *args, **kwargs):
    # list-panes -s -t =sessA or =sessB
    if len(cmd) >= 6 and cmd[0] == "list-panes":
        target = cmd[cmd.index("-t") + 1] if "-t" in cmd else ""
        if "sessA" in target:
            return 0, rows_a
        elif "sessB" in target:
            return 0, rows_b
    return 0, ""

# _is_companion_process must return False so panes aren't filtered out.
with patch.object(tm, "discover_aitasks_sessions", return_value=fake_sessions), \
     patch.object(tm, "_is_companion_process", return_value=False), \
     patch.object(tm.TmuxMonitor, "tmux_run", side_effect=fake_tmux_run):
    mon = tm.TmuxMonitor(session="ignored", all_sessions=True)
    panes = mon.discover_panes()

print("COUNT:" + str(len(panes)))
for p in panes:
    print("PANE:" + p.session_name + ":" + p.pane_id + ":" + p.window_name)
PY
)
mapfile -t lines <<<"$out"
assert_eq "multi-session discover_panes aggregates both sessions" "COUNT:2" "${lines[0]:-}"
assert_contains "panes from sessA are tagged" "PANE:sessA:%1:agent-t42-claudecode" "$out"
assert_contains "panes from sessB are tagged" "PANE:sessB:%2:agent-t43-claudecode" "$out"

# Sort order: sessA < sessB lexicographically.
assert_contains "sessA panes come first after sort" "PANE:sessA:%1" "${lines[1]:-}"

# --- Tier 1c: single-session mode still issues exactly one list-panes call ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch
import monitor.monitor_core as tm

calls = []

def fake_tmux_run(cmd, *args, **kwargs):
    calls.append(list(cmd))
    return 0, ""

with patch.object(tm, "_is_companion_process", return_value=False), \
     patch.object(tm.TmuxMonitor, "tmux_run", side_effect=fake_tmux_run):
    mon = tm.TmuxMonitor(session="solo", all_sessions=False)
    mon.discover_panes()

list_pane_calls = [c for c in calls if c and c[0] == "list-panes"]
print("LP_CALLS:" + str(len(list_pane_calls)))
if list_pane_calls:
    target = list_pane_calls[0]
    # -t =solo should appear
    has_solo = any("=solo" in part for part in target)
    print("TARGETS_SOLO:" + str(has_solo))
PY
)
assert_contains "single-session mode issues exactly one list-panes call" \
    "LP_CALLS:1" "$out"
assert_contains "single-session mode targets self.session" \
    "TARGETS_SOLO:True" "$out"

# --- Tier 1d: switch_to_pane cross-session routes through switch_to_pane_anywhere ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch
import monitor.monitor_core as tm
from monitor.monitor_core import TmuxPaneInfo, PaneCategory

pane = TmuxPaneInfo(
    window_index="1", window_name="agent-t42-cc", pane_index="0",
    pane_id="%7", pane_pid=999, current_command="claude",
    width=80, height=24, category=PaneCategory.AGENT,
    session_name="other_sess",
)

switch_calls = []

def fake_switch_anywhere(pane_id):
    switch_calls.append(pane_id)
    return True

direct_tmux_calls = []

def fake_tmux_run(cmd, *args, **kwargs):
    direct_tmux_calls.append(list(cmd))
    return 0, ""

with patch.object(tm, "switch_to_pane_anywhere", side_effect=fake_switch_anywhere), \
     patch.object(tm.TmuxMonitor, "tmux_run", side_effect=fake_tmux_run):
    mon = tm.TmuxMonitor(session="self_sess", all_sessions=True)
    mon._pane_cache["%7"] = pane
    ok = mon.switch_to_pane("%7")

print("OK:" + str(ok))
print("TELEPORT_CALLS:" + str(len(switch_calls)))
print("TELEPORT_PANE:" + (switch_calls[0] if switch_calls else ""))
# Direct tmux select-window / select-pane MUST NOT have fired in cross-session path.
select_window = [c for c in direct_tmux_calls if c and c[0] == "select-window"]
print("DIRECT_SELECT_WINDOW:" + str(len(select_window)))
PY
)
assert_contains "cross-session switch returns True" "OK:True" "$out"
assert_contains "cross-session switch calls switch_to_pane_anywhere once" \
    "TELEPORT_CALLS:1" "$out"
assert_contains "cross-session switch targets correct pane id" \
    "TELEPORT_PANE:%7" "$out"
assert_contains "cross-session switch does NOT call select-window directly" \
    "DIRECT_SELECT_WINDOW:0" "$out"

# --- Tier 1e: switch_to_pane same-session uses existing path ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch
import monitor.monitor_core as tm
from monitor.monitor_core import TmuxPaneInfo, PaneCategory

pane = TmuxPaneInfo(
    window_index="2", window_name="agent-t42-cc", pane_index="0",
    pane_id="%8", pane_pid=999, current_command="claude",
    width=80, height=24, category=PaneCategory.AGENT,
    session_name="self_sess",  # same session
)

teleport_calls = []

def fake_switch_anywhere(pane_id):
    teleport_calls.append(pane_id)
    return True

direct_calls = []

def fake_tmux_run(cmd, *args, **kwargs):
    direct_calls.append(list(cmd))
    return 0, ""

with patch.object(tm, "switch_to_pane_anywhere", side_effect=fake_switch_anywhere), \
     patch.object(tm.TmuxMonitor, "tmux_run", side_effect=fake_tmux_run):
    mon = tm.TmuxMonitor(session="self_sess", all_sessions=True)
    mon._pane_cache["%8"] = pane
    ok = mon.switch_to_pane("%8")

print("OK:" + str(ok))
print("TELEPORT_CALLS:" + str(len(teleport_calls)))
# select-window should have been called for same-session.
select_window = [c for c in direct_calls if c and c[0] == "select-window"]
print("DIRECT_SELECT_WINDOW:" + str(len(select_window)))
PY
)
assert_contains "same-session switch returns True" "OK:True" "$out"
assert_contains "same-session switch does NOT teleport" \
    "TELEPORT_CALLS:0" "$out"
assert_contains "same-session switch DOES call select-window directly" \
    "DIRECT_SELECT_WINDOW:1" "$out"

# --- Tier 1f: kill_agent_pane_smart uses pane.session_name ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch
import monitor.monitor_core as tm
from monitor.monitor_core import TmuxPaneInfo, PaneCategory

pane = TmuxPaneInfo(
    window_index="3", window_name="agent-t42-cc", pane_index="0",
    pane_id="%9", pane_pid=999, current_command="claude",
    width=80, height=24, category=PaneCategory.AGENT,
    session_name="other_sess",
)

captured_targets = []
killed = []

def fake_tmux_run(cmd, *args, **kwargs):
    # Capture the list-panes -t target argument.
    if len(cmd) > 3 and cmd[0] == "list-panes" and "-t" in cmd:
        idx = cmd.index("-t")
        captured_targets.append(cmd[idx + 1])
        # Simulate one sibling agent pane so we go through kill_pane path
        # (not kill_window). Rows are full FROZEN_AWARE_PANE_FORMAT records,
        # rendered from the format itself: `classify_window_panes` drops a
        # short row, and the old 3-field rows were silently dropped — so the
        # sibling never counted (and a hand-counted row broke again when
        # t2211_2 appended a field).
        return 0, ("\t".join({"#{pane_id}": '%99', "#{pane_pid}": '1234', "#{pane_dead}": "0"}.get(s, "") for s in tm.FROZEN_AWARE_PANE_FORMAT.split("\t")) + "\n"
                   + "\t".join({"#{pane_id}": '%9', "#{pane_pid}": '999', "#{pane_dead}": "0"}.get(s, "") for s in tm.FROZEN_AWARE_PANE_FORMAT.split("\t")) + "\n")
    killed.append(list(cmd))
    return 0, ""

with patch.object(tm, "_is_companion_process", return_value=False), \
     patch.object(tm.TmuxMonitor, "tmux_run", side_effect=fake_tmux_run):
    mon = tm.TmuxMonitor(session="self_sess", all_sessions=True)
    mon._pane_cache["%9"] = pane
    mon.kill_agent_pane_smart("%9")

# The window listing targets the PANE ID (t2227): tmux resolves it to the
# window the pane is in now, inside its own session — so a cross-session kill
# can never list `self_sess`, and a renumber cannot redirect it to the
# neighbouring window the way the cached `=other_sess:3` index could.
for t in captured_targets:
    print("TARGET:" + t)
print("KILL_PANE:" + str(["kill-pane", "-t", "%9"] in killed))
print("NO_KILL_WINDOW:" + str(not any(c[0] == "kill-window" for c in killed)))
PY
)
assert_contains "kill_agent_pane_smart lists the pane's own window by pane id" \
    "TARGET:%9" "$out"
assert_not_contains "kill_agent_pane_smart never lists the caller's session" \
    "TARGET:=self_sess" "$out"
assert_contains "a sibling agent keeps the kill to the one pane" \
    "KILL_PANE:True" "$out"
assert_contains "a sibling agent never collapses the window" \
    "NO_KILL_WINDOW:True" "$out"
assert_not_contains "kill_agent_pane_smart does NOT use self.session" \
    "=self_sess:3" "$out"

# --- Tier 1g: _is_companion_process filter still applies in multi mode ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch
import monitor.monitor_core as tm
from agent_launch_utils import AitasksSession
from pathlib import Path

fake_sessions = [
    AitasksSession(session="sessX", project_root=Path("/tmp/x"), project_name="x"),
]

def make_row(widx, wname, pidx, pane_id, pid):
    # 11 fields: …\t<shadow_target>\t<history_size>\t<monitor_kind>  (t1686)
    return "\t".join([widx, wname, pidx, pane_id, str(pid), "python3", "80", "24", "", "0", ""])

# Two agent panes, one is a companion (minimonitor).
stdout = make_row("1", "agent-t1", "0", "%1", 1001) + "\n" + \
         make_row("1", "agent-t1", "1", "%2", 1002) + "\n"

def fake_tmux_run(cmd, *args, **kwargs):
    return 0, stdout if cmd and cmd[0] == "list-panes" else ""

# Mark PID 1002 as a companion.
def fake_companion(pid):
    return pid == 1002

with patch.object(tm, "discover_aitasks_sessions", return_value=fake_sessions), \
     patch.object(tm, "_is_companion_process", side_effect=fake_companion), \
     patch.object(tm.TmuxMonitor, "tmux_run", side_effect=fake_tmux_run):
    mon = tm.TmuxMonitor(session="sessX", all_sessions=True)
    panes = mon.discover_panes()

print("COUNT:" + str(len(panes)))
for p in panes:
    print("PANE:" + p.pane_id)
PY
)
assert_contains "companion filter still excludes companions in multi mode" \
    "COUNT:1" "$out"
assert_contains "non-companion pane survives" "PANE:%1" "$out"
assert_not_contains "companion pane is filtered out" "PANE:%2" "$out"

# --- Tier 1h: own-pane exclusion is client-side (t2034_2) ---
# The producer no longer reads $TMUX_PANE: with it pointing at a listed
# (non-companion) pane, discovery KEEPS that pane, and the client view drops it.

out=$(TMUX_PANE="%exclude_me" PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch
import monitor.monitor_core as tm
from agent_launch_utils import AitasksSession
from pathlib import Path

fake_sessions = [
    AitasksSession(session="sessY", project_root=Path("/tmp/y"), project_name="y"),
]

def make_row(widx, wname, pidx, pane_id, pid):
    # 11 fields: …\t<shadow_target>\t<history_size>\t<monitor_kind>  (t1686)
    return "\t".join([widx, wname, pidx, pane_id, str(pid), "bash", "80", "24", "", "0", ""])

stdout = make_row("1", "agent-t1", "0", "%exclude_me", 1001) + "\n" + \
         make_row("1", "agent-t2", "0", "%keep_me", 1002) + "\n"

def fake_tmux_run(cmd, *args, **kwargs):
    return 0, stdout if cmd and cmd[0] == "list-panes" else ""

with patch.object(tm, "discover_aitasks_sessions", return_value=fake_sessions), \
     patch.object(tm, "_is_companion_process", return_value=False), \
     patch.object(tm.TmuxMonitor, "tmux_run", side_effect=fake_tmux_run):
    mon = tm.TmuxMonitor(session="sessY")
    panes = mon.discover_panes()

print("PRODUCER_COUNT:" + str(len(panes)))
snaps = {
    p.pane_id: tm.PaneSnapshot(pane=p, content="", timestamp=0.0,
                               idle_seconds=0.0, is_idle=False)
    for p in panes
}
view = tm.client_view_snapshots(snaps, own_pane="%exclude_me",
                                home_session="sessY", multi_session=True)
print("VIEW_COUNT:" + str(len(view)))
for pid in view:
    print("PANE:" + pid)
PY
)
assert_contains "producer keeps the client's own pane" "PRODUCER_COUNT:2" "$out"
assert_contains "client view drops exactly one pane" "VIEW_COUNT:1" "$out"
assert_not_contains "own pane is gone from the view" "PANE:%exclude_me" "$out"
assert_contains "other pane survives" "PANE:%keep_me" "$out"

# --- Tier 1i: MonitorApp M binding + action_toggle_multi_session ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from monitor import monitor_app as mon_app

# Ensure M is present in BINDINGS.
keys = []
for b in mon_app.MonitorApp.BINDINGS:
    # Binding may be a tuple or a Binding instance depending on Textual version.
    key = getattr(b, "key", None) or (b[0] if isinstance(b, tuple) else None)
    if key:
        keys.append(key)
print("M_IN_BINDINGS:" + str("M" in keys))
print("HAS_ACTION:" + str(hasattr(mon_app.MonitorApp, "action_toggle_multi_session")))
PY
)
assert_contains "MonitorApp has M binding registered" "M_IN_BINDINGS:True" "$out"
assert_contains "MonitorApp has action_toggle_multi_session handler" \
    "HAS_ACTION:True" "$out"

# --- Tier 1j: TaskInfoCache resolves task from per-session project root ---

PROJ_A=$(mktemp -d "${TMPDIR:-/tmp}/ait_taskinfo_pa_XXXXXX")
PROJ_B=$(mktemp -d "${TMPDIR:-/tmp}/ait_taskinfo_pb_XXXXXX")
mkdir -p "$PROJ_A/aitasks" "$PROJ_B/aitasks"
cat > "$PROJ_A/aitasks/t42_alpha.md" <<'EOF'
---
priority: high
effort: low
status: Ready
issue_type: bug
---

# Title from project A
EOF
cat > "$PROJ_B/aitasks/t42_beta.md" <<'EOF'
---
priority: low
effort: high
status: Ready
issue_type: feature
---

# Title from project B
EOF

# Register a temp cleanup. If Tier 2 (real tmux) runs later it will replace
# this trap with a consolidated one that cleans PROJ_A/PROJ_B too.
# shellcheck disable=SC2329  # invoked via trap
taskinfo_cleanup() {
    rm -rf "$PROJ_A" "$PROJ_B"
}
trap taskinfo_cleanup EXIT

out=$(PROJ_A="$PROJ_A" PROJ_B="$PROJ_B" \
    PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
import os
from pathlib import Path
from monitor.monitor_core import TaskInfoCache

a = Path(os.environ["PROJ_A"])
b = Path(os.environ["PROJ_B"])
cache = TaskInfoCache(project_root=a, session_to_project={"sessA": a, "sessB": b})
info_a = cache.get_task_info("42", "sessA")
info_b = cache.get_task_info("42", "sessB")
print("A_TITLE:" + (info_a.title if info_a else "NONE"))
print("B_TITLE:" + (info_b.title if info_b else "NONE"))
PY
)
assert_contains "TaskInfoCache resolves project A task via sessA" \
    "A_TITLE:Title from project A" "$out"
assert_contains "TaskInfoCache resolves project B task via sessB" \
    "B_TITLE:Title from project B" "$out"

# --- Tier 1k: find_next_sibling searches the right project ---

mkdir -p "$PROJ_A/aitasks/t10" "$PROJ_B/aitasks/t10"
cat > "$PROJ_A/aitasks/t10/t10_2_a_sib.md" <<'EOF'
---
status: Ready
priority: medium
effort: medium
---

# Sibling in project A
EOF
cat > "$PROJ_B/aitasks/t10/t10_3_b_sib.md" <<'EOF'
---
status: Ready
priority: medium
effort: medium
---

# Sibling in project B
EOF

out=$(PROJ_A="$PROJ_A" PROJ_B="$PROJ_B" \
    PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
import os
from pathlib import Path
from monitor.monitor_core import TaskInfoCache

a = Path(os.environ["PROJ_A"])
b = Path(os.environ["PROJ_B"])
cache = TaskInfoCache(project_root=a, session_to_project={"sessA": a, "sessB": b})
sib_a = cache.find_next_sibling("10_1", "sessA")
sib_b = cache.find_next_sibling("10_1", "sessB")
print("SIB_A:" + (sib_a[0] if sib_a else "NONE"))
print("SIB_B:" + (sib_b[0] if sib_b else "NONE"))
PY
)
assert_contains "find_next_sibling resolves sessA sibling" "SIB_A:10_2" "$out"
assert_contains "find_next_sibling resolves sessB sibling" "SIB_B:10_3" "$out"

# --- Tier 1l: empty session_name falls back to local project_root ---

out=$(PROJ_A="$PROJ_A" PROJ_B="$PROJ_B" \
    PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
import os
from pathlib import Path
from monitor.monitor_core import TaskInfoCache

a = Path(os.environ["PROJ_A"])
b = Path(os.environ["PROJ_B"])
# project_root=a as the local fallback; mapping known but session_name is empty
cache = TaskInfoCache(project_root=a, session_to_project={"sessB": b})
info_default = cache.get_task_info("42")
info_empty = cache.get_task_info("42", "")
info_unknown = cache.get_task_info("42", "no_such_session")
print("DEFAULT:" + (info_default.title if info_default else "NONE"))
print("EMPTY:" + (info_empty.title if info_empty else "NONE"))
print("UNKNOWN:" + (info_unknown.title if info_unknown else "NONE"))
PY
)
assert_contains "no session_name falls back to local project" \
    "DEFAULT:Title from project A" "$out"
assert_contains "empty session_name falls back to local project" \
    "EMPTY:Title from project A" "$out"
assert_contains "unknown session_name falls back to local project" \
    "UNKNOWN:Title from project A" "$out"

# --- Tier 1m: update_session_mapping is picked up on subsequent calls ---

out=$(PROJ_A="$PROJ_A" PROJ_B="$PROJ_B" \
    PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
import os
from pathlib import Path
from monitor.monitor_core import TaskInfoCache

a = Path(os.environ["PROJ_A"])
b = Path(os.environ["PROJ_B"])
# Start with empty mapping so sessB resolves to local (project A).
cache = TaskInfoCache(project_root=a, session_to_project={})
before = cache.get_task_info("42", "sessB")
print("BEFORE:" + (before.title if before else "NONE"))
cache.update_session_mapping({"sessB": b})
after = cache.get_task_info("42", "sessB")
print("AFTER:" + (after.title if after else "NONE"))
PY
)
# Before mapping update: empty mapping → fallback to local (project A).
assert_contains "before update_session_mapping resolves via fallback" \
    "BEFORE:Title from project A" "$out"
assert_contains "after update_session_mapping resolves via sessB → project B" \
    "AFTER:Title from project B" "$out"

# --- Tier 1n: TmuxMonitor.get_session_to_project_mapping() returns dict ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch
import monitor.monitor_core as tm
from agent_launch_utils import AitasksSession
from pathlib import Path

fake_sessions = [
    AitasksSession(session="s1", project_root=Path("/tmp/p1"), project_name="p1"),
    AitasksSession(session="s2", project_root=Path("/tmp/p2"), project_name="p2"),
]
with patch.object(tm, "discover_aitasks_sessions", return_value=fake_sessions):
    mon = tm.TmuxMonitor(session="s1", all_sessions=True)
    mapping = mon.get_session_to_project_mapping()

print("KEYS:" + ",".join(sorted(mapping.keys())))
print("S1:" + str(mapping.get("s1")))
print("S2:" + str(mapping.get("s2")))
PY
)
assert_contains "get_session_to_project_mapping returns both sessions" \
    "KEYS:s1,s2" "$out"
assert_contains "mapping resolves s1 to project_root /tmp/p1" \
    "S1:/tmp/p1" "$out"
assert_contains "mapping resolves s2 to project_root /tmp/p2" \
    "S2:/tmp/p2" "$out"

# --- Tier 1o: launch_in_tmux passes -c <cwd> when TmuxLaunchConfig.cwd set ---
# Required for cross-session "n" pick: the new agent pane must run in the
# target project's root, not the monitor's cwd.

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from unittest.mock import patch, MagicMock
import agent_launch_utils as alu

captured = []

def fake_popen(cmd, *args, **kwargs):
    captured.append(cmd)
    proc = MagicMock()
    proc.wait = MagicMock(return_value=None)
    proc.returncode = 0
    proc.stderr = None
    return proc

class _FakeRun:
    def __init__(self, cmd):
        self.args = cmd
        self.returncode = 0
        self.stdout = "0\n"  # benign pid placeholder
        self.stderr = ""

def fake_run(cmd, *args, **kwargs):
    captured.append(cmd)
    return _FakeRun(cmd)

# new_window + cwd (post-t675 uses subprocess.run for new-window)
with patch.object(alu.subprocess, "Popen", side_effect=fake_popen), \
     patch.object(alu.subprocess, "run", side_effect=fake_run):
    cfg = alu.TmuxLaunchConfig(
        session="s", window="w", new_session=False, new_window=True,
        cwd="/tmp/projB",
    )
    alu.launch_in_tmux("claude", cfg)
nw = next((c for c in captured if c[1:3] == ["-u", "new-window"]), None)
print("NW_HAS_C:" + str(nw is not None and "-c" in nw and "/tmp/projB" in nw))

# split-window + cwd (post-t675 uses subprocess.run for split-window)
captured.clear()
with patch.object(alu.subprocess, "Popen", side_effect=fake_popen), \
     patch.object(alu.subprocess, "run", side_effect=fake_run):
    cfg = alu.TmuxLaunchConfig(
        session="s", window="w", new_session=False, new_window=False,
        cwd="/tmp/projC",
    )
    alu.launch_in_tmux("claude", cfg)
sw = next((c for c in captured if c[1:3] == ["-u", "split-window"]), None)
print("SW_HAS_C:" + str(sw is not None and "-c" in sw and "/tmp/projC" in sw))

# cwd=None → no -c
captured.clear()
with patch.object(alu.subprocess, "Popen", side_effect=fake_popen), \
     patch.object(alu.subprocess, "run", side_effect=fake_run):
    cfg = alu.TmuxLaunchConfig(
        session="s", window="w", new_session=False, new_window=True,
    )
    alu.launch_in_tmux("claude", cfg)
nw_default = next((c for c in captured if c[1:3] == ["-u", "new-window"]), None)
print("DEFAULT_NO_C:" + str(nw_default is not None and "-c" not in nw_default))
PY
)
assert_contains "new-window passes -c <cwd>" "NW_HAS_C:True" "$out"
assert_contains "split-window passes -c <cwd>" "SW_HAS_C:True" "$out"
assert_contains "cwd=None omits -c (back-compat)" "DEFAULT_NO_C:True" "$out"

# --- Tier 1p: AgentCommandScreen.build_config populates cwd from project_root ---

out=$(PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
from pathlib import Path
import inspect
from agent_command_screen import AgentCommandScreen

# build_config reads form widgets — instead of a full Textual run, inspect the
# constructor to confirm project_root is stored, and the source of build_config
# to confirm cwd=str(self._project_root) is wired.
src = inspect.getsource(AgentCommandScreen)
print("HAS_CWD_WIRE:" + str("cwd=str(self._project_root)" in src))
PY
)
assert_contains "AgentCommandScreen.build_config wires project_root → cwd" \
    "HAS_CWD_WIRE:True" "$out"

# --- Tier 2: Real tmux — two fake aitasks sessions aggregated ---

if ! command -v tmux >/dev/null 2>&1; then
    echo "SKIP: tmux not installed — skipping Tier 2 runtime assertions"
else
    TEST_TMUX_DIR=$(mktemp -d "${TMPDIR:-/tmp}/ait_multisess_mon_XXXXXX")
    export TMUX_TMPDIR="$TEST_TMUX_DIR"
    unset TMUX

    FAKE_A=$(mktemp -d "${TMPDIR:-/tmp}/ait_fake_ma_XXXXXX")
    FAKE_B=$(mktemp -d "${TMPDIR:-/tmp}/ait_fake_mb_XXXXXX")
    mkdir -p "$FAKE_A/aitasks/metadata" "$FAKE_B/aitasks/metadata"
    : > "$FAKE_A/aitasks/metadata/project_config.yaml"
    : > "$FAKE_B/aitasks/metadata/project_config.yaml"

    SA="aitmon_${$}_a"
    SB="aitmon_${$}_b"

    # shellcheck disable=SC2329  # invoked via trap
    cleanup() {
        tmux kill-server 2>/dev/null || true
        rm -rf "$TEST_TMUX_DIR" "$FAKE_A" "$FAKE_B" "$PROJ_A" "$PROJ_B"
    }
    trap cleanup EXIT

    if ! tmux new-session -d -s "$SA" -c "$FAKE_A" -n agent-t1 'sleep 300' 2>/dev/null; then
        echo "SKIP: could not start test tmux session"
    else
        tmux new-session -d -s "$SB" -c "$FAKE_B" -n agent-t2 'sleep 300'

        out=$(TMUX_TMPDIR="$TEST_TMUX_DIR" PYTHONPATH="$PYPATH" "$AITASK_PYTHON" -c "
import monitor.monitor_core as tm
mon = tm.TmuxMonitor(session='$SA', all_sessions=True)
panes = mon.discover_panes()
print('COUNT:' + str(len(panes)))
for p in panes:
    print('PANE:' + p.session_name + ':' + p.window_name)
")
        # At least one agent pane per session (agent- prefix + sleep window).
        # The default classify path treats 'agent-t1' / 'agent-t2' as AGENT.
        assert_contains "real tmux: sessA pane discovered" \
            "PANE:${SA}:agent-t1" "$out"
        assert_contains "real tmux: sessB pane discovered" \
            "PANE:${SB}:agent-t2" "$out"
    fi
fi

# --- Tier 1: cross-repo mark isolation (t1326) ---
# The minimonitor has the same assertion, but this is NOT redundant: the two
# apps have independent row builders and root-resolution paths (the minimonitor
# resolves the session->root mapping synchronously, the full monitor also has an
# async variant), so covering one does not cover the other. Two sessions map to
# two DIFFERENT roots while running an identically-named window — the collision
# an unconfigured repo produces, since its session name falls back to the
# literal "aitasks".

MARKS_TMP="$(mktemp -d "${TMPDIR:-/tmp}/ait_mon_marks_XXXXXX")"
mkdir -p "$MARKS_TMP/repoA" "$MARKS_TMP/repoB"
out=$(AITASKS_AGENT_MARKS_FILE="$MARKS_TMP/marks.json" \
      MARKS_ROOT_A="$MARKS_TMP/repoA" MARKS_ROOT_B="$MARKS_TMP/repoB" \
      PYTHONPATH="$PYPATH" "$AITASK_PYTHON" <<'PY'
import os
from pathlib import Path
from types import SimpleNamespace
from rich.text import Text
from monitor import monitor_app as ma
from monitor.monitor_shared import MARK_GLYPH, MARK_EMPTY_GLYPH
import agent_marks

ROOT_A = os.environ["MARKS_ROOT_A"]
ROOT_B = os.environ["MARKS_ROOT_B"]
STORE = os.environ["AITASKS_AGENT_MARKS_FILE"]

mf = agent_marks.load(STORE)
agent_marks.cycle(mf, ROOT_A, "agent-pick-42")
agent_marks.dump(mf, STORE)

def mk_snap(sess, name):
    pane = SimpleNamespace(
        category=ma.PaneCategory.AGENT, session_name=sess,
        window_index="1", pane_index="0", pane_id="%" + sess,
        window_name=name,
    )
    # The real PaneSnapshot, not a SimpleNamespace double: fields the renderer
    # grows later (`parked` t1685, `frozen` t1705_7) default instead of
    # crashing a stale hand-built snapshot (t1880).
    return ma.PaneSnapshot(pane=pane, content="", timestamp=0.0,
                           idle_seconds=0.0, is_idle=False)

app = ma.MonitorApp.__new__(ma.MonitorApp)
app._task_cache = SimpleNamespace(
    get_task_id_for_pane=lambda p: None, get_task_info=lambda t, s=None: None
)
app._multi_session = True
app._monitor = SimpleNamespace(
    get_compare_mode=lambda pid: "stripped",
    is_compare_mode_overridden=lambda pid: False,
    get_shadow_snapshot=lambda pid: None,
    get_session_to_project_mapping=lambda: {"sA": Path(ROOT_A), "sB": Path(ROOT_B)},
)
app._completed_pane_ids = frozenset()
app._pane_completion = {}
app._gate_cache = SimpleNamespace(summary_for=lambda i: None, clear=lambda: None)
app._has_fresh_concerns = lambda pid: False
app._init_agent_marks()
app._set_session_root_map(app._monitor.get_session_to_project_mapping())
app._refresh_marks()

a = Text.from_markup(app._format_agent_card_text(mk_snap("sA", "agent-pick-42"))).plain
b = Text.from_markup(app._format_agent_card_text(mk_snap("sB", "agent-pick-42"))).plain
c = Text.from_markup(app._format_agent_card_text(mk_snap("sZ", "agent-pick-42"))).plain
print("A_MARKED:" + str(MARK_GLYPH in a))
print("B_MARKED:" + str(MARK_GLYPH in b))
print("B_SHOWS_EMPTY:" + str(MARK_EMPTY_GLYPH in b))
print("UNMAPPED_MARKED:" + str(MARK_GLYPH in c))
PY
)
rm -rf "$MARKS_TMP"
assert_contains "monitor: mark renders in the repo it was set in" \
    "A_MARKED:True" "$out"
assert_contains "monitor: same window name in another repo is NOT marked" \
    "B_MARKED:False" "$out"
assert_contains "monitor: unmarked row still shows the hollow glyph" \
    "B_SHOWS_EMPTY:True" "$out"
assert_contains "monitor: unmapped session never inherits a mark" \
    "UNMAPPED_MARKED:False" "$out"

echo
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
if [[ $FAIL -eq 0 ]]; then
    exit 0
else
    exit 1
fi
