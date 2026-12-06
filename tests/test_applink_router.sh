#!/usr/bin/env bash
# test_applink_router.sh — unit tests for the applink JSON control plane (t822_7).
#
# Drives the pure router (frame parsing, pairing, auth, profile gating, the
# pull-model confirm handshake, key translation, deferred verbs) against a stub
# monitor — no sockets, no tmux, no TLS handshake — plus a TLS fingerprint
# determinism check. Run: bash tests/test_applink_router.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# shellcheck source=../.aitask-scripts/lib/python_resolve.sh
source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"

PYTHON="$(require_ait_python)"

# pyyaml backs ProfileGate.load against the real profile YAMLs; skip the suite
# on a fresh clone that has not run `ait setup`.
if ! "$PYTHON" -c "import yaml" 2>/dev/null; then
    echo "SKIP: pyyaml not installed (run 'ait setup' first)"
    exit 0
fi

"$PYTHON" - "$PROJECT_DIR" <<'PYEOF'
import logging
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

root = Path(sys.argv[1])
sys.path.insert(0, str(root / ".aitask-scripts"))
sys.path.insert(0, str(root / ".aitask-scripts" / "applink"))

import sessions as S
import profiles as P
from monitor.monitor_core import translate_key
from router import FrameRouter, ConnState, KNOWN_VERBS

PASS = 0
def check(label, cond):
    global PASS
    assert cond, f"FAIL: {label}"
    PASS += 1
    print(f"ok - {label}")


class StubMonitor:
    """Records dispatch calls; returns canned successes.

    For the t822_11 handshakes it also fakes pane metadata: ``panes`` maps
    pane_id -> (window_name, session_name) and ``idle`` maps
    pane_id -> (is_idle, idle_seconds). ``get_pane`` returns cached metadata
    (no subprocess); ``capture_pane`` returns a live-style snapshot.
    """
    def __init__(self):
        self.calls = []
        self.panes = {}   # pane_id -> (window_name, session_name)
        self.idle = {}    # pane_id -> (is_idle, idle_seconds)
        self.discoverable = []   # pane_ids returned by discover_panes()
        # The kill guard's two reads (t2065): the live `@aitask_frozen` option
        # (absent => a VERIFIED unset option, i.e. live) and the discovery
        # cache's `frozen_record` (absent => "").
        self.frozen = {}         # pane_id -> (ok, value)
        self.cached_frozen = {}  # pane_id -> frozen_record
        self.option_reads = []
    def discover_panes(self):
        # Mirrors TmuxMonitor.discover_panes(): returns pane objects with .pane_id.
        self.calls.append(("discover_panes",))
        return [SimpleNamespace(pane_id=p) for p in self.discoverable]
    def send_enter(self, p):
        self.calls.append(("send_enter", p)); return True
    def send_keys(self, p, k, literal=False):
        self.calls.append(("send_keys", p, k, literal)); return True
    def forward_key(self, p, key, character=None):
        self.calls.append(("forward_key", p, key)); return True
    def switch_to_pane(self, p, prefer_companion=False):
        self.calls.append(("focus", p, prefer_companion)); return True
    def cycle_compare_mode(self, p):
        self.calls.append(("cycle", p)); return ("raw", False)
    def kill_agent_pane_smart(self, p):
        self.calls.append(("kill_pane", p)); return (True, True)
    def kill_window(self, p):
        self.calls.append(("kill_window", p)); return True
    def spawn_tui(self, n):
        self.calls.append(("spawn_tui", n)); return True
    def get_pane(self, p):
        meta = self.panes.get(p)
        if meta is None:
            return None
        window_name, session_name = meta
        return SimpleNamespace(pane_id=p, window_name=window_name, session_name=session_name,
                               frozen_record=self.cached_frozen.get(p, ""))
    def get_pane_option_sync(self, p, option, timeout=2.0):
        self.option_reads.append((p, option))
        return self.frozen.get(p, (True, ""))
    def capture_pane(self, p):
        meta = self.panes.get(p)
        if meta is None:
            return None
        window_name, session_name = meta
        is_idle, idle_seconds = self.idle.get(p, (True, 99.0))
        pane = SimpleNamespace(pane_id=p, window_name=window_name, session_name=session_name)
        return SimpleNamespace(pane=pane, is_idle=is_idle, idle_seconds=idle_seconds)


class StubTasks:
    """Stub TaskInfoCache: maps window_name -> task_id and records the
    ``session_name`` each call receives (guards cross-project resolution)."""
    def __init__(self):
        self.task_for_window = {}   # window_name -> task_id
        self.calls = []             # (method, task_id, session_name)
    def get_task_id_for_pane(self, pane):
        return self.task_for_window.get(getattr(pane, "window_name", ""))
    def get_parent_id(self, task_id):
        return task_id.split("_", 1)[0] if "_" in task_id else None
    def invalidate(self, task_id, session_name=""):
        self.calls.append(("invalidate", task_id, session_name))
    def get_task_info(self, task_id, session_name=""):
        self.calls.append(("get_task_info", task_id, session_name))
        return SimpleNamespace(title=f"title-{task_id}", status="Ready")
    def find_next_sibling(self, task_id, session_name=""):
        self.calls.append(("find_next_sibling", task_id, session_name))
        return ("823_2", "second sibling", "risk_mitigation")
    def find_ready_siblings(self, task_id, session_name=""):
        self.calls.append(("find_ready_siblings", task_id, session_name))
        return [("823_2", "second sibling", [], "risk_mitigation"),
                ("823_3", "third sibling", ["823_2"], "")]


def req(verb, payload=None, auth=None, mid="m1"):
    return {"v": 1, "id": mid, "kind": "req", "verb": verb,
            "payload": payload or {}, "auth": auth}


# --- key translation -------------------------------------------------------
check("translate_key special", translate_key("up") == ("Up", False))
check("translate_key ctrl", translate_key("ctrl+c") == ("C-c", False))
check("translate_key char", translate_key("a") == ("a", True))
check("translate_key glyph via character", translate_key("exclamation_mark", "!") == ("!", True))
check("translate_key unmappable", translate_key("supercalifragilistic") is None)

# --- router fixtures -------------------------------------------------------
profiles_dir = root / "aitasks" / "metadata" / "applink_profiles"
gate = P.ProfileGate.load(profiles_dir)
check("profiles load (read_only/monitor_control/full)",
      {"read_only", "monitor_control", "full"} <= set(gate.names()))

mon = StubMonitor()
st = S.SessionTable(Path("/tmp/applink_router_test"), persist=False)
router = FrameRouter(st, gate, mon, pair_profile="monitor_control")

# --- pairing ---------------------------------------------------------------
conn = ConnState()
r = router.handle(req("pair", {"token": "wrong"}), conn)
check("pair bad token -> AUTH_FAILED", r["kind"] == "err" and r["payload"]["code"] == "AUTH_FAILED")
check("pair bad token requests close", conn.close_requested is True)

tok = st.mint_pairing_token()
conn = ConnState()
r = router.handle(req("pair", {"token": tok, "device": {"name": "Pixel 8", "platform": "android"}}), conn)
check("pair ok -> res", r["kind"] == "res" and r["payload"]["profile"] == "monitor_control")
check("pair ok -> bearer issued", isinstance(r["payload"]["bearer"], str) and r["payload"]["bearer"])
check("pair ok -> expires_at iso", r["payload"]["expires_at"].endswith("Z"))
check("pair ok -> state Connected", conn.state == "Connected")
bearer = r["payload"]["bearer"]

r = router.handle(req("pair", {"token": tok}), ConnState())
check("pairing token is single-use (replay -> AUTH_FAILED)", r["payload"]["code"] == "AUTH_FAILED")

# optional additive device fields (location) are captured; last_seen initialized
tok2 = st.mint_pairing_token()
router.handle(req("pair", {"token": tok2, "device": {"name": "iPad", "location": "Berlin, DE"}}), ConnState())
ipad = [s for s in st.active_sessions() if s.device_name == "iPad"][0]
check("device.location captured on pair", ipad.location == "Berlin, DE")
check("last_seen initialized on pair", ipad.last_seen > 0)
prev_seen = ipad.last_seen
st.touch(ipad.bearer)
check("touch advances last_seen (>=)", ipad.last_seen >= prev_seen)

# --- auth ------------------------------------------------------------------
r = router.handle(req("send_keys", {"pane_id": "%1", "keys": "hi"}, auth=None), ConnState())
check("command without bearer -> AUTH_FAILED", r["payload"]["code"] == "AUTH_FAILED")
r = router.handle(req("send_keys", {"pane_id": "%1", "keys": "hi"}, auth="nope"), ConnState())
check("command with bad bearer -> AUTH_FAILED", r["payload"]["code"] == "AUTH_FAILED")

# --- allowed dispatch ------------------------------------------------------
mon.calls.clear()
r = router.handle(req("send_keys", {"pane_id": "%1", "keys": "hi", "literal": True}, auth=bearer), ConnState())
check("send_keys allowed -> res ok", r["kind"] == "res" and r["payload"]["ok"] is True)
check("send_keys reached monitor literally", ("send_keys", "%1", "hi", True) in mon.calls)
r = router.handle(req("forward_key", {"pane_id": "%1", "key": "up"}, auth=bearer), ConnState())
check("forward_key allowed -> res ok", r["payload"]["ok"] is True)
check("forward_key reached monitor", ("forward_key", "%1", "up") in mon.calls)
r = router.handle(req("send_keys", {"pane_id": "%1"}, auth=bearer), ConnState())
check("send_keys missing keys -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

# --- gating ----------------------------------------------------------------
ro = st.issue_bearer("read_only")
r = router.handle(req("send_keys", {"pane_id": "%1", "keys": "x"}, auth=ro.bearer), ConnState())
check("read_only send_keys -> PERMISSION_DENIED", r["payload"]["code"] == "PERMISSION_DENIED")
check("PERMISSION_DENIED names required_profile",
      r["payload"]["detail"]["required_profile"] == "monitor_control")
r = router.handle(req("task_detail", {"task_id": "1"}, auth=ro.bearer), ConnState())
check("read_only task_detail allowed (not PERMISSION_DENIED)",
      r["payload"].get("code") != "PERMISSION_DENIED")

# --- confirm pull-model ----------------------------------------------------
full = st.issue_bearer("full")
mon.calls.clear()
r = router.handle(req("kill_pane", {"pane_id": "%2"}, auth=full.bearer), ConnState())
check("kill_pane unconfirmed -> confirm_required", r["payload"].get("confirm_required") is True)
check("kill_pane unconfirmed does NOT execute", not any(c[0] == "kill_pane" for c in mon.calls))
r = router.handle(req("kill_pane", {"pane_id": "%2", "confirmed": True}, auth=full.bearer), ConnState())
check("kill_pane confirmed -> executes", ("kill_pane", "%2") in mon.calls and r["payload"]["ok"] is True)
check("kill_pane guard reads @aitask_frozen", ("%2", "@aitask_frozen") in mon.option_reads)

# --- kill_pane refuses a pane not proven live (t2065) ------------------------
def kill_reason(r):
    p = r["payload"]
    return p.get("code"), (p.get("detail") or {}).get("reason")

mon.calls.clear()
mon.frozen = {"%2": (True, "rec-1")}
r = router.handle(req("kill_pane", {"pane_id": "%2"}, auth=full.bearer), ConnState())
check("kill_pane frozen (unconfirmed) -> BAD_PAYLOAD frozen",
      kill_reason(r) == ("BAD_PAYLOAD", "frozen"))
r = router.handle(req("kill_pane", {"pane_id": "%2", "confirmed": True}, auth=full.bearer), ConnState())
check("kill_pane frozen (confirmed) -> BAD_PAYLOAD frozen, no kill",
      kill_reason(r) == ("BAD_PAYLOAD", "frozen")
      and not any(c[0] == "kill_pane" for c in mon.calls))

# Phase 1 saw a live pane; it was frozen before the confirmation arrived.
mon.frozen = {}
r = router.handle(req("kill_pane", {"pane_id": "%2"}, auth=full.bearer), ConnState())
check("kill_pane live phase 1 -> confirm_required", r["payload"].get("confirm_required") is True)
mon.frozen = {"%2": (True, "rec-1")}
r = router.handle(req("kill_pane", {"pane_id": "%2", "confirmed": True}, auth=full.bearer), ConnState())
check("kill_pane frozen between phases -> refused at execution, no kill",
      kill_reason(r) == ("BAD_PAYLOAD", "frozen")
      and not any(c[0] == "kill_pane" for c in mon.calls))

mon.frozen = {"%2": (False, "")}
r = router.handle(req("kill_pane", {"pane_id": "%2", "confirmed": True}, auth=full.bearer), ConnState())
check("kill_pane unreadable option -> BAD_PAYLOAD unverified, no kill",
      kill_reason(r) == ("BAD_PAYLOAD", "unverified")
      and not any(c[0] == "kill_pane" for c in mon.calls))

# A restore cleared the live stamp; discovery still caches the record — which
# is what the smart kill would drop.
mon.frozen = {}
mon.panes["%2"] = ("agent-t1-x", "projA")
mon.cached_frozen = {"%2": "rec-1"}
r = router.handle(req("kill_pane", {"pane_id": "%2", "confirmed": True}, auth=full.bearer), ConnState())
check("kill_pane cached frozen record + empty live stamp -> refused, no kill",
      kill_reason(r) == ("BAD_PAYLOAD", "frozen")
      and not any(c[0] == "kill_pane" for c in mon.calls))
mon.cached_frozen = {}
del mon.panes["%2"]

# The same disagreement against the REAL TmuxMonitor: its own get_pane,
# get_pane_option_sync and kill_agent_pane_smart over a scripted tmux_run.
from monitor import monitor_core as mc
real = mc.TmuxMonitor.__new__(mc.TmuxMonitor)
real.session = "s1"
real._pane_cache = {"%2": mc.TmuxPaneInfo(
    window_index="1", window_name="agent-t1-x", pane_index="0", pane_id="%2",
    pane_pid=1, current_command="claude", width=80, height=24,
    category=mc.PaneCategory.AGENT, session_name="s1", frozen_record="rec-1")}
real._last_content, real._last_change_time = {}, {}
real_calls, real_dropped = [], []
def _real_tmux(args, timeout=5.0):
    real_calls.append(list(args))
    if args[0] == "display-message":
        return (0, "%2")
    if args[0] == "list-panes":
        # `%2` alone in its window (no other agent). The listing must name the
        # pane itself, or the collapse decision is undecidable (t2227).
        # Rendered from FROZEN_AWARE_PANE_FORMAT itself, so an appended field
        # cannot drop the row (t2211_2).
        return (0, "\t".join({"#{pane_id}": '%2', "#{pane_pid}": '1', "#{pane_dead}": "0"}.get(s, "") for s in mc.FROZEN_AWARE_PANE_FORMAT.split("\t")) + "\n")
    return (0, "")   # empty option
real.tmux_run = _real_tmux
real._drop_session_record = lambda rid: real_dropped.append(rid) or True
real_router = FrameRouter(st, gate, real, pair_profile="monitor_control")
r = real_router.handle(req("kill_pane", {"pane_id": "%2", "confirmed": True}, auth=full.bearer), ConnState())
check("real monitor: cached record + empty live stamp -> refused",
      kill_reason(r) == ("BAD_PAYLOAD", "frozen"))
check("real monitor: no record drop and no kill reached tmux",
      real_dropped == [] and not any(c[0] in ("kill-pane", "kill-window") for c in real_calls))
real._pane_cache["%2"].frozen_record = ""
r = real_router.handle(req("kill_pane", {"pane_id": "%2", "confirmed": True}, auth=full.bearer), ConnState())
check("real monitor control: live pane is killed, nothing dropped",
      r["payload"].get("ok") is True and real_dropped == []
      and ["kill-window", "-t", "%2"] in real_calls)
mon.frozen = {}

# --- deferred + unknown verbs ----------------------------------------------
r = router.handle(req("snapshot", {}, auth=full.bearer), ConnState())
check("snapshot -> UNKNOWN_VERB(deferred)",
      r["payload"]["code"] == "UNKNOWN_VERB" and r["payload"]["detail"]["reason"] == "deferred")
r = router.handle(req("frobnicate", {}, auth=full.bearer), ConnState())
check("unknown verb -> UNKNOWN_VERB", r["payload"]["code"] == "UNKNOWN_VERB")

# --- modal-dialog handshakes (t822_11) -------------------------------------
# A second router wired with a task resolver + pane metadata, exercising the
# kill-target enrichment, the idle-gated restart confirm, and the sibling
# suggest/choose round-trip (execution deferred).
tasks = StubTasks()
mon.panes = {
    "%9": ("agent-t823_1-foo", "projA"),   # idle pane, resolves to task 823_1
    "%8": ("agent-t823_1-busy", "projA"),  # busy pane (not idle)
    "%7": ("shell-no-task", "projA"),       # idle pane, window has no task id
}
mon.idle = {"%9": (True, 42.0), "%8": (False, 1.0), "%7": (True, 10.0)}
tasks.task_for_window = {"agent-t823_1-foo": "823_1", "agent-t823_1-busy": "823_1"}
rt = FrameRouter(st, gate, mon, pair_profile="monitor_control", task_resolver=tasks)

# kill_pane confirm target now carries window_name + task (degrades when absent)
r = rt.handle(req("kill_pane", {"pane_id": "%9"}, auth=full.bearer), ConnState())
tgt = r["payload"]["target"]
check("kill_pane target enriched with window_name", tgt.get("window_name") == "agent-t823_1-foo")
check("kill_pane target enriched with task", tgt.get("task") == "823_1")
r = rt.handle(req("kill_pane", {"pane_id": "%404"}, auth=full.bearer), ConnState())
check("kill_pane target degrades to pane_id when pane unknown",
      r["payload"]["target"] == {"pane_id": "%404"})

# restart_task: idle pane -> confirm details; confirmed -> NOT_IMPLEMENTED(deferred)
r = rt.handle(req("restart_task", {"pane_id": "%9"}, auth=full.bearer), ConnState())
check("restart_task idle -> confirm_required", r["payload"].get("confirm_required") is True)
check("restart_task confirm details carry task/idle",
      r["payload"]["task_id"] == "823_1" and r["payload"]["status"] == "Ready"
      and r["payload"]["idle_seconds"] == 42.0)
r = rt.handle(req("restart_task", {"pane_id": "%9", "confirmed": True}, auth=full.bearer), ConnState())
check("restart_task confirmed -> NOT_IMPLEMENTED(deferred)",
      r["payload"]["code"] == "NOT_IMPLEMENTED" and r["payload"]["detail"]["reason"] == "deferred")
r = rt.handle(req("restart_task", {"pane_id": "%8"}, auth=full.bearer), ConnState())
check("restart_task busy pane -> BAD_PAYLOAD not_idle",
      r["payload"]["code"] == "BAD_PAYLOAD" and r["payload"]["detail"]["reason"] == "not_idle")
r = rt.handle(req("restart_task", {"pane_id": "%7"}, auth=full.bearer), ConnState())
check("restart_task pane with no task id -> BAD_PAYLOAD no_task",
      r["payload"]["code"] == "BAD_PAYLOAD" and r["payload"]["detail"]["reason"] == "no_task")
r = rt.handle(req("restart_task", {"pane_id": "%404"}, auth=full.bearer), ConnState())
check("restart_task unknown pane -> BAD_PAYLOAD not_found",
      r["payload"]["code"] == "BAD_PAYLOAD" and r["payload"]["detail"]["reason"] == "not_found")

# pick_next_sibling: suggest phase -> res; choose phase -> deferred
tasks.calls.clear()
r = rt.handle(req("pick_next_sibling", {"pane_id": "%9"}, auth=full.bearer), ConnState())
p = r["payload"]
check("pick_next_sibling suggest -> res", r["kind"] == "res")
check("pick_next_sibling suggested", p["suggested"] == {
      "id": "823_2", "title": "second sibling", "followup_kind": "risk_mitigation"})
check("pick_next_sibling current", p["current"]["id"] == "823_1" and p["current"]["status"] == "Ready")
check("pick_next_sibling parent_id", p["parent_id"] == "823")
check("pick_next_sibling ready_siblings carries blocked_by",
      p["ready_siblings"][1] == {"id": "823_3", "title": "third sibling",
                                 "blocked_by": ["823_2"], "followup_kind": None})
check("pick_next_sibling ready_siblings carries followup_kind",
      p["ready_siblings"][0] == {"id": "823_2", "title": "second sibling",
                                 "blocked_by": [], "followup_kind": "risk_mitigation"})
# session_name threaded into the task-cache calls (cross-project resolution)
check("pick_next_sibling threads pane.session_name to task cache",
      all(s == "projA" for (_m, _t, s) in tasks.calls)
      and ("find_next_sibling", "823_1", "projA") in tasks.calls)
r = rt.handle(req("pick_next_sibling", {"pane_id": "%9", "sibling_id": "823_2"}, auth=full.bearer), ConnState())
check("pick_next_sibling choose -> NOT_IMPLEMENTED(deferred)",
      r["payload"]["code"] == "NOT_IMPLEMENTED" and r["payload"]["detail"]["reason"] == "deferred")
r = rt.handle(req("pick_next_sibling", {"pane_id": "%7"}, auth=full.bearer), ConnState())
check("pick_next_sibling no task id -> BAD_PAYLOAD no_task",
      r["payload"]["code"] == "BAD_PAYLOAD" and r["payload"]["detail"]["reason"] == "no_task")

# A corrupt CURRENT task file, through the real TaskInfoCache (t2426): the
# suggest phase still answers, with current.status "Unreadable" (never "Done",
# which a client would read as finished), and a corrupt sibling is left out.
import tempfile
from monitor.monitor_core import TaskInfoCache
with tempfile.TemporaryDirectory(prefix="t2426_router_") as _d:
    _root = Path(_d)
    _kids = _root / "aitasks" / "t7"
    _kids.mkdir(parents=True)
    (_root / "aiplans").mkdir()
    (_kids / "t7_1_one.md").write_bytes(b"---\nstatus: [unclosed\n---\n# One\n")
    (_kids / "t7_2_two.md").write_text("---\nstatus: Ready\n---\n\n# Two\n")
    (_kids / "t7_3_bin.md").write_bytes(b"---\nstatus: Ready\n---\n# \xff\n")
    mon.panes["%6"] = ("agent-pick-7_1", "")
    rt_real = FrameRouter(st, gate, mon, pair_profile="monitor_control",
                          task_resolver=TaskInfoCache(_root))
    r = rt_real.handle(req("pick_next_sibling", {"pane_id": "%6"}, auth=full.bearer), ConnState())
    del mon.panes["%6"]
    check("pick_next_sibling corrupt current task -> res", r["kind"] == "res")
    check("pick_next_sibling corrupt current task -> status Unreadable",
          r["payload"]["current"]["status"] == "Unreadable")
    check("pick_next_sibling corrupt current task -> suggestion kept",
          r["payload"]["suggested"]["id"] == "7_2"
          and [s["id"] for s in r["payload"]["ready_siblings"]] == ["7_2"])

# gating: pick_next_sibling/restart_task are full-only
mc = st.issue_bearer("monitor_control")
r = rt.handle(req("restart_task", {"pane_id": "%9"}, auth=mc.bearer), ConnState())
check("restart_task under monitor_control -> PERMISSION_DENIED",
      r["payload"]["code"] == "PERMISSION_DENIED" and r["payload"]["detail"]["required_profile"] == "full")
r = rt.handle(req("pick_next_sibling", {"pane_id": "%9"}, auth=mc.bearer), ConnState())
check("pick_next_sibling under monitor_control -> PERMISSION_DENIED",
      r["payload"]["code"] == "PERMISSION_DENIED")

# fallback built-in defaults permit the new verbs under `full`
_missing = root / "aitasks" / "metadata" / "applink_profiles_does_not_exist"
gate_default = P.ProfileGate.load(_missing)
check("fallback DEFAULT_ALLOWED[full] permits pick_next_sibling",
      gate_default.is_allowed("full", "pick_next_sibling"))
check("fallback DEFAULT_ALLOWED[full] permits restart_task",
      gate_default.is_allowed("full", "restart_task"))
check("fallback DEFAULT_ALLOWED[read_only] permits pause (t1055)",
      gate_default.is_allowed("read_only", "pause"))

# --- data-plane control verbs (subscribe / focus / request_keyframe) -------
dconn = ConnState()
r = router.handle(req("subscribe", {"panes": ["%1", "%2"], "cadence_idle_ms": 100}, auth=bearer), dconn)
check("subscribe -> res ok (no longer UNKNOWN_VERB)", r["kind"] == "res" and r["payload"]["ok"] is True)
check("subscribe populates subscription panes", dconn.subscription is not None and dconn.subscription.panes == {"%1", "%2"})
check("subscribe seeds force set (initial keyframes)", dconn.subscription.force == {"%1", "%2"})
check("subscribe clamps cadence to policy floor", dconn.subscription.cadence_idle_ms >= 500)

# empty/absent `panes` == "all currently-discovered panes" (t1044): the mobile
# client sends panes:[] meaning "all"; the router expands via discover_panes().
mon.discoverable = ["%7", "%8"]
econn = ConnState()
r = router.handle(req("subscribe", {"panes": []}, auth=bearer), econn)
check("empty subscribe -> res ok (not BAD_PAYLOAD)", r["kind"] == "res" and r["payload"]["ok"] is True)
check("empty subscribe expands to all discovered panes",
      econn.subscription is not None and econn.subscription.panes == {"%7", "%8"})
check("empty subscribe echoes discovered roster in response",
      r["payload"]["panes"] == ["%7", "%8"])
check("empty subscribe seeds force set with discovered panes",
      econn.subscription.force == {"%7", "%8"})

aconn = ConnState()
r = router.handle(req("subscribe", {}, auth=bearer), aconn)  # absent `panes` key
check("absent panes subscribe also expands to all discovered",
      r["kind"] == "res" and aconn.subscription is not None
      and aconn.subscription.panes == {"%7", "%8"})

# A present-but-non-list `panes` is still a hard BAD_PAYLOAD (not "all panes").
r = router.handle(req("subscribe", {"panes": "%1"}, auth=bearer), ConnState())
check("non-list panes -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

# No discoverable panes -> empty subscribe yields an empty set (no crash, old
# subscribe-to-nothing behavior preserved when nothing is discovered).
mon.discoverable = []
zconn = ConnState()
r = router.handle(req("subscribe", {"panes": []}, auth=bearer), zconn)
check("empty subscribe with nothing discovered -> empty panes (no crash)",
      r["kind"] == "res" and zconn.subscription.panes == set())

# --- content split (t1045): content_panes selects which panes stream binary ----
spconn = ConnState()
r = router.handle(req("subscribe", {"panes": ["%1", "%2"], "content_panes": ["%2"]}, auth=bearer), spconn)
check("content_panes subscribe -> res ok", r["kind"] == "res" and r["payload"]["ok"] is True)
check("content_panes splits roster (panes) vs content (content_panes)",
      spconn.subscription.panes == {"%1", "%2"}
      and spconn.subscription.content_all is False
      and spconn.subscription.content_panes == {"%2"})
check("content_panes echoed in res", r["payload"].get("content_panes") == ["%2"])
# entries outside the roster are dropped (model intersects with panes)
r = router.handle(req("subscribe", {"panes": ["%1"], "content_panes": ["%1", "%9"]}, auth=bearer), ConnState())
check("content_panes entry outside roster dropped", r["payload"].get("content_panes") == ["%1"])
# absent content_panes -> legacy all-content; res shape unchanged (no content_panes key)
r = router.handle(req("subscribe", {"panes": ["%1", "%2"]}, auth=bearer), ConnState())
check("absent content_panes -> legacy res (no content_panes key)", "content_panes" not in r["payload"])
# non-list / over-long content_panes -> BAD_PAYLOAD (bounded like `panes`)
r = router.handle(req("subscribe", {"panes": ["%1"], "content_panes": "%1"}, auth=bearer), ConnState())
check("non-list content_panes -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle(req("subscribe", {"panes": ["%1"], "content_panes": ["%1"] * 300}, auth=bearer), ConnState())
check("over-long content_panes -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

# request_keyframe (t1045): valid only for an effective content pane. dconn is a
# legacy (content_all) subscription over {%1,%2}, so %1 IS a content pane.
r = router.handle(req("request_keyframe", {"pane_id": "%1"}, auth=bearer), dconn)
check("request_keyframe content pane -> res ok", r["payload"]["ok"] is True)
check("request_keyframe adds content pane to force set", "%1" in dconn.subscription.force)
# A pane outside the content set (here unsubscribed %3) is rejected — the old
# lenient any-pane behavior is tightened into one coherent rule.
r = router.handle(req("request_keyframe", {"pane_id": "%3"}, auth=bearer), dconn)
check("request_keyframe non-content pane -> BAD_PAYLOAD reason=not_content_pane",
      r["payload"]["code"] == "BAD_PAYLOAD"
      and r["payload"].get("detail", {}).get("reason") == "not_content_pane")
check("request_keyframe rejection seeds no force", "%3" not in dconn.subscription.force)
# A subscribed-but-status-only pane is likewise rejected (split-mode case).
skconn = ConnState()
router.handle(req("subscribe", {"panes": ["%1", "%2"], "content_panes": ["%2"]}, auth=bearer), skconn)
r = router.handle(req("request_keyframe", {"pane_id": "%1"}, auth=bearer), skconn)
check("request_keyframe status-only pane -> not_content_pane",
      r["payload"]["code"] == "BAD_PAYLOAD"
      and r["payload"].get("detail", {}).get("reason") == "not_content_pane")
r = router.handle(req("request_keyframe", {}, auth=bearer), dconn)
check("request_keyframe missing pane_id -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

mon.calls.clear()
r = router.handle(req("focus", {"pane_id": "%1"}, auth=bearer), dconn)
check("focus -> switch_to_pane reached monitor", ("focus", "%1", False) in mon.calls)
check("focus sets subscription focused_pane (cadence)", dconn.subscription.focused_pane == "%1")

# --- history (scrollback pull, Stage 5 / t1057) ----------------------------
# dconn is subscribed to {%1, %2}. History requires the pane to be in the active
# subscription; the res returns an acceptance token (not a delivery guarantee).
check("history in KNOWN_VERBS", "history" in KNOWN_VERBS)
r = router.handle(req("history", {"pane_id": "%1", "before_line": 0, "count": 100}, auth=bearer), dconn)
check("history -> res ok with token (no longer UNKNOWN_VERB)",
      r["kind"] == "res" and r["payload"]["ok"] is True and bool(r["payload"].get("token")))
check("history queues onto subscription", dconn.subscription.has_pending_history() is True)
_hp = dconn.subscription._pending_history[-1]
check("history pending entry matches request", _hp[0] == "%1" and _hp[1] == 0 and _hp[2] == 100)

# not_subscribed: a pane outside the subscription is rejected (no token / queue)
hconn = ConnState()
router.handle(req("subscribe", {"panes": ["%1"]}, auth=bearer), hconn)
r = router.handle(req("history", {"pane_id": "%9", "before_line": 0, "count": 10}, auth=bearer), hconn)
check("history unsubscribed pane -> BAD_PAYLOAD reason=not_subscribed",
      r["payload"]["code"] == "BAD_PAYLOAD"
      and r["payload"].get("detail", {}).get("reason") == "not_subscribed")
check("history not_subscribed queues nothing", hconn.subscription.has_pending_history() is False)
r = router.handle(req("history", {"pane_id": "%1", "before_line": 0, "count": 10}, auth=bearer), ConnState())
check("history with no subscription -> not_subscribed",
      r["payload"]["code"] == "BAD_PAYLOAD"
      and r["payload"].get("detail", {}).get("reason") == "not_subscribed")

# validation (bad pane_id / before_line / count); dconn keeps %1 subscribed
r = router.handle(req("history", {"before_line": 0, "count": 10}, auth=bearer), dconn)
check("history missing pane_id -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle(req("history", {"pane_id": "%1", "before_line": "x", "count": 10}, auth=bearer), dconn)
check("history non-int before_line -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle(req("history", {"pane_id": "%1", "before_line": 0, "count": 0}, auth=bearer), dconn)
check("history count<1 -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle(req("history", {"pane_id": "%1", "before_line": 0, "count": 10**9}, auth=bearer), dconn)
check("history count>max -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle(req("history", {"pane_id": "%1", "before_line": 0, "count": True}, auth=bearer), dconn)
check("history bool count rejected -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

# coalescing: two history for the same pane -> one pending entry, latest wins
dconn.subscription.take_pending_history()  # clear queue
r1 = router.handle(req("history", {"pane_id": "%1", "before_line": 0, "count": 5}, auth=bearer), dconn)
r2 = router.handle(req("history", {"pane_id": "%1", "before_line": -5, "count": 7}, auth=bearer), dconn)
_hp = dconn.subscription._pending_history
check("history coalesces same-pane requests to one pending entry",
      len([p for p in _hp if p[0] == "%1"]) == 1 and _hp[-1][1] == -5 and _hp[-1][2] == 7)
check("history coalesce returns distinct tokens",
      r1["payload"]["token"] != r2["payload"]["token"])

# read_only: history is allowed (gated like subscribe); needs a subscription
roh = ConnState()
router.handle(req("subscribe", {"panes": ["%1"]}, auth=ro.bearer), roh)
r = router.handle(req("history", {"pane_id": "%1", "before_line": 0, "count": 10}, auth=ro.bearer), roh)
check("read_only history allowed (not PERMISSION_DENIED)",
      r["kind"] == "res" and r["payload"].get("code") != "PERMISSION_DENIED")

# read_only: subscribe is allowed (gated like snapshot); focus stays denied.
r = router.handle(req("subscribe", {"panes": ["%1"]}, auth=ro.bearer), ConnState())
check("read_only subscribe allowed (not PERMISSION_DENIED)",
      r["kind"] == "res" and r["payload"].get("code") != "PERMISSION_DENIED")
r = router.handle(req("focus", {"pane_id": "%1"}, auth=ro.bearer), ConnState())
check("read_only focus -> PERMISSION_DENIED (monitor_control+ only)",
      r["payload"]["code"] == "PERMISSION_DENIED")

# --- pause / resume self-throttle (t1055) ----------------------------------
# `pause` is a read_only-gated command verb (allowed in every profile, like
# subscribe); `resume` (session verb) doubles as the un-pause. The flag halts
# the per-connection PushScheduler (covered behaviorally in test_applink_pusher).
check("pause in KNOWN_VERBS", "pause" in KNOWN_VERBS)
pconn = ConnState()
check("fresh conn not paused", pconn.paused is False)
r = router.handle(req("pause", auth=ro.bearer), pconn)
check("read_only pause allowed -> res ok (not PERMISSION_DENIED)",
      r["kind"] == "res" and r["payload"]["ok"] is True)
check("pause sets conn.paused True", pconn.paused is True)
r = router.handle(req("resume", auth=ro.bearer), pconn)
check("resume on paused conn -> res ok", r["kind"] == "res")
check("resume clears conn.paused (un-pause)", pconn.paused is False)

# --- session verbs ---------------------------------------------------------
conn = ConnState()
r = router.handle(req("bye", auth=full.bearer), conn)
check("bye -> ok + close", r["payload"]["ok"] is True and conn.close_requested is True)
r = router.handle(req("send_enter", {"pane_id": "%1"}, auth=full.bearer), ConnState())
check("revoked bearer (post-bye) -> AUTH_FAILED", r["payload"]["code"] == "AUTH_FAILED")

# --- input-validation hardening (t985) -------------------------------------
import router as R

# Fresh bearers: the bye test below revokes earlier ones, and `full`/`ro` from
# the gating section are reused — issue our own so this block is self-contained.
vfull = st.issue_bearer("full").bearer
vro = st.issue_bearer("read_only").bearer

# spawn_tui: shell-command-execution sink — only canonical registry names pass.
mon.calls.clear()
r = router.handle(req("spawn_tui", {"tui_name": "board"}, auth=vfull), ConnState())
check("spawn_tui valid registry name -> reaches monitor", ("spawn_tui", "board") in mon.calls)
for evil in ("board; rm -rf ~", "$(touch /tmp/pwned)", "a|b", "x`id`", "../../bin"):
    mon.calls.clear()
    r = router.handle(req("spawn_tui", {"tui_name": evil}, auth=vfull), ConnState())
    check(f"spawn_tui rejects {evil!r} -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
    check(f"spawn_tui {evil!r} never reaches monitor", not any(c[0] == "spawn_tui" for c in mon.calls))

# pane_id must be a real tmux pane id (%N): the rich target-spec surface is rejected.
for bad in ("{mouse}", "=sess:win.pane", "top", "-R", "%1; kill", "% 1", ""):
    r = router.handle(req("send_keys", {"pane_id": bad, "keys": "x"}, auth=vfull), ConnState())
    check(f"send_keys bad pane_id {bad!r} -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle(req("send_keys", {"pane_id": "%9", "keys": "ok"}, auth=vfull), ConnState())
check("send_keys valid pane_id %9 -> res ok", r["kind"] == "res")

# the validator is applied to EVERY pane/window verb, incl. the deferred ones.
for verb in ("send_enter", "forward_key", "focus", "cycle_compare_mode",
             "request_keyframe", "kill_pane", "restart_task", "pick_next_sibling"):
    pl = {"pane_id": "nonsense"}
    if verb == "forward_key":
        pl["key"] = "up"
    r = router.handle(req(verb, pl, auth=vfull), ConnState())
    check(f"{verb} bad pane_id -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

# kill_window validates window_id (@N).
r = router.handle(req("kill_window", {"window_id": "win5"}, auth=vfull), ConnState())
check("kill_window bad window_id -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle(req("kill_window", {"window_id": "@5"}, auth=vfull), ConnState())
check("kill_window valid window_id -> confirm_required", r["payload"].get("confirm_required") is True)

# subscribe: per-entry %N enforcement, over-long list rejected (not truncated).
sc = ConnState()
r = router.handle(req("subscribe", {"panes": ["%1", "junk", "%2", "{mouse}"]}, auth=vfull), sc)
check("subscribe keeps only valid %N entries", sc.subscription.panes == {"%1", "%2"})
sc2 = ConnState()
r = router.handle(req("subscribe", {"panes": ["junk", "{mouse}"]}, auth=vfull), sc2)
check("subscribe all-invalid explicit list -> subscribes to nothing (not 'all')",
      sc2.subscription.panes == set())
big = ["%%%d" % i for i in range(R._MAX_PANES + 1)]
r = router.handle(req("subscribe", {"panes": big}, auth=vfull), ConnState())
check("subscribe over-long pane list -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

# oversized string fields are rejected.
r = router.handle(req("send_keys", {"pane_id": "%1", "keys": "x" * (R._MAX_STR + 1)}, auth=vfull), ConnState())
check("oversized keys -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle(req("z" * (R._MAX_STR + 1), {}, auth=vfull), ConnState())
check("oversized verb -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

# t1007: a successfully-decoded but non-object envelope (e.g. JSON [], 123, "x")
# is BAD_PAYLOAD, not an AttributeError / connection drop — handle's first-line
# isinstance(env, dict) guard. Locks the malformed-input behavior.
for bad_env in ([], "x", 123, None):
    r = router.handle(bad_env, ConnState())
    check("non-object envelope %r -> BAD_PAYLOAD" % (bad_env,),
          r["kind"] == "err" and r["payload"]["code"] == "BAD_PAYLOAD")

# --- audit logging (t985) --------------------------------------------------
class _CapHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []
    def emit(self, record):
        self.msgs.append(record.getMessage())

caplog = logging.getLogger("applink.audit.test985")
caplog.handlers.clear()
caplog.setLevel(logging.INFO)
_cap = _CapHandler()
caplog.addHandler(_cap)
arouter = FrameRouter(st, gate, mon, pair_profile="monitor_control", audit=caplog)
arouter.handle(req("send_keys", {"pane_id": "%1", "keys": "x"}, auth="bad-bearer"), ConnState())
check("audit records AUTH_FAILED", any("AUTH_FAILED" in m for m in _cap.msgs))
arouter.handle(req("send_keys", {"pane_id": "%1", "keys": "x"}, auth=vro), ConnState())
check("audit records PERMISSION_DENIED", any("PERMISSION_DENIED" in m for m in _cap.msgs))
arouter.handle(req("spawn_tui", {"tui_name": "board; rm -rf ~"}, auth=vfull), ConnState())
check("audit records SPAWN_TUI_REJECTED", any("SPAWN_TUI_REJECTED" in m for m in _cap.msgs))
check("audit never logs a full bearer", all("bad-bearer" not in m for m in _cap.msgs))

# --- malformed envelopes ---------------------------------------------------
r = router.handle("not-an-object", ConnState())
check("non-object frame -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")
r = router.handle({"v": 1, "id": "x", "kind": "push", "verb": "pair"}, ConnState())
check("non-req kind -> BAD_PAYLOAD", r["payload"]["code"] == "BAD_PAYLOAD")

# --- verb registry covers every profile verb -------------------------------
for name in gate.names():
    for v in gate.get(name).allowed_verbs:
        check(f"profile verb '{v}' is registered", v in KNOWN_VERBS)

# --- TLS fingerprint determinism (skipped if openssl absent) ---------------
if shutil.which("openssl"):
    import tempfile
    import tls
    with tempfile.TemporaryDirectory() as d:
        cm = tls.CertManager(Path(d))
        fp1 = cm.fingerprint()
        fp2 = tls.CertManager(Path(d)).fingerprint()  # reuses the same cert
        check("tls fingerprint deterministic + unpadded", fp1 == fp2 and "=" not in fp1 and len(fp1) > 20)
else:
    print("ok - tls fingerprint check skipped (openssl not found)")

print(f"\nALL PASSED ({PASS} checks)")
PYEOF