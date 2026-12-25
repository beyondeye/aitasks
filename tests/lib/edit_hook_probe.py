#!/usr/bin/env python3
"""Test-only helper for the native edit-hook feasibility probe.

Not a production adapter. It reads one native edit completion, records only
metadata about it, and judges candidate identity and destination rules against
ground truth that the harness keeps separately.

Verbs:
  capture          hook entry point: payload on stdin, one sanitized record out
  validate DIR     check committed fixtures against schema.json and redaction
  judge-trial F    judge one trial file, print the verdicts as JSON
  qualify F        apply the pilot qualification rules to a results file
  summarize O D L  turn raw trial files in O into the fixtures in D (ledger L)
  ledger ...       turn budget (init | reserve | total)
  guard ...        personal configuration guard (snapshot | compare)

`capture` always exits 0 and writes nothing to stdout, like a real hook must.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

RULES = ("session", "lock", "both", "lock_fetched", "both_fetched")
#: Native tools that mutate files, per agent.
EDIT_TOOLS = {
    "claude": {"Edit", "Write"},
    "codex": {"apply_patch"},
    "opencode": {"edit", "write", "patch", "apply_patch"},
}
AGENT_EXE = {"claude": "claude", "codex": "codex", "opencode": "opencode"}
LOCK_REF = "refs/remotes/origin/aitask-locks"
TOTAL_CAP = 120
FIRST_WAVE_CAP = 15
TASK_RE = re.compile(r"\d+(_\d+)?")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "surrogateescape")).hexdigest()[:12]


def write_json(path: Path, data) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


def git(cwd, *args, timeout=20):
    """stdout of a git command, or None when it failed."""
    try:
        res = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                             text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return res.stdout if res.returncode == 0 else None


# --- processes --------------------------------------------------------------


def proc_stat(pid: int):
    """(ppid, starttime) or None. The command name may contain spaces or ')'."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    fields = raw.rsplit(")", 1)[1].split()
    return int(fields[1]), fields[19]


def agent_kind(pid: int) -> str:
    """Agent kind from the executable only; a shell that names an agent is not one."""
    try:
        exe = os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        return "unreadable"
    return next((k for k, v in AGENT_EXE.items() if exe == v), "other")


def ancestry(start: int) -> list:
    """Ancestors of this hook, nearest first: pid, start time, agent kind."""
    chain, pid = [], start
    while pid > 1 and len(chain) < 25:
        stat = proc_stat(pid)
        if stat is None:
            break
        chain.append({"pid": pid, "start": stat[1], "kind": agent_kind(pid)})
        pid = stat[0]
    return chain


def is_server_child(entry: dict, parent: dict) -> bool:
    """`opencode serve --stdio`, the private server of a --standalone run."""
    if entry["kind"] != "opencode" or parent["kind"] != "opencode":
        return False
    try:
        argv = Path(f"/proc/{entry['pid']}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return argv[1:3] == [b"serve", b"--stdio"]


def acting_agent(chain: list, server_child=is_server_child):
    """The nearest agent ancestor. One exact hop is allowed, from OpenCode's
    private server to the process that started it. Nothing wider: a nested agent
    can also be a DIRECT child of the outer one when its shell execs it."""
    for i, entry in enumerate(chain):
        if entry["kind"] in AGENT_EXE:
            if i + 1 < len(chain) and server_child(entry, chain[i + 1]):
                return chain[i + 1]
            return entry
    return None


# --- identity evidence ------------------------------------------------------


def read_session(store: str, session_id: str) -> dict:
    """Store records carrying exactly this native session id."""
    if not session_id:
        return {"state": "no_event_session", "tasks": [], "records": 0}
    try:
        rows = json.loads(Path(store).read_text()).get("sessions", [])
    except FileNotFoundError:
        return {"state": "absent", "tasks": [], "records": 0}
    except (OSError, ValueError, AttributeError):
        return {"state": "unreadable", "tasks": [], "records": 0}
    hits = [r for r in rows if r.get("codeagent_session_id") == session_id]
    return {"state": "read", "records": len(hits), "store_records": len(rows),
            "tasks": [r.get("task_id") or "" for r in hits]}


def parse_locks(root, commit: str):
    names = git(root, "ls-tree", "--name-only", commit)
    if names is None:
        return None
    locks = []
    for name in names.split():
        if not name.endswith("_lock.yaml"):
            continue
        body = git(root, "show", f"{commit}:{name}")
        if body is None:
            return None
        row = dict(re.findall(r"^(\w+): *(.*)$", body, re.M))
        locks.append({"task": row.get("task_id", ""), "pid": row.get("pid", ""),
                      "start": row.get("pid_starttime", ""),
                      "kind": row.get("pid_starttime_kind", ""),
                      "host": row.get("hostname", "")})
    return locks


def this_host() -> str:
    """The name aitask_lock.sh records, from the same command. "" when unknown."""
    try:
        name = subprocess.run(["hostname"], capture_output=True, text=True,
                              timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return "" if name == "unknown" else name


def held_by(locks, agent) -> dict:
    """Locks anchored to exactly this process: host, pid and a strong start time.
    Pid and start time repeat across machines, so an unproven host never matches.
    The host name stays in memory; no record carries it."""
    if locks is None:
        return {"state": "unreadable", "tasks": []}
    if agent is None:
        return {"state": "no_agent", "tasks": []}
    host = this_host()
    if not host:
        return {"state": "host_unknown", "tasks": []}
    mine = [k["task"] for k in locks if k["kind"] == "proc" and k["host"] == host
            and k["pid"] == str(agent["pid"]) and k["start"] == agent["start"]]
    return {"state": "read", "tasks": sorted(mine)}


def read_locks_local(root, agent) -> dict:
    commit = (git(root, "rev-parse", "--verify", "-q", LOCK_REF) or "").strip()
    if not commit:
        return {"state": "no_ref", "tasks": [], "commit": ""}
    return {**held_by(parse_locks(root, commit), agent), "commit": commit[:12]}


def read_locks_fetched(root, agent) -> dict:
    """Fresh remote state WITHOUT moving the tracking ref.

    A plain fetch updates the tracking ref opportunistically, which would
    refresh what the local rules read for this and every later event.
    """
    out = git(root, "ls-remote", "origin", "refs/heads/aitask-locks")
    commit = (out or "").split("\t")[0].strip()
    if not commit:
        return {"state": "fetch_failed", "tasks": [], "commit": ""}
    if git(root, "fetch", "-q", "--refmap=", "--no-write-fetch-head", "origin",
           "refs/heads/aitask-locks") is None:
        return {"state": "fetch_failed", "tasks": [], "commit": ""}
    return {**held_by(parse_locks(root, commit), agent), "commit": commit[:12]}


def read_lock_history(root, ref: str, agent, when: int) -> dict:
    """Locks this process held at a past second, from the lock branch's commits.

    Each commit carries the clock of the machine that made it, so commit order
    and time order can disagree. The time is usable only when every commit on
    one side of it is later and every commit on the other side is earlier.
    Otherwise, and for a lock change in that very second, the answer is withheld.
    """
    log = git(root, "log", "--first-parent", "--format=%H %ct", ref)
    if log is None:
        return {"state": "unreadable", "tasks": []}
    rows = [(sha, int(stamp)) for sha, stamp in (x.split() for x in log.splitlines())]
    older = next((i for i, (_, stamp) in enumerate(rows) if stamp <= when), None)
    if older is None:
        return {"state": "before_history", "tasks": []}
    if any(stamp == when for _, stamp in rows):
        return {"state": "ambiguous", "tasks": []}
    if any(stamp > when for _, stamp in rows[older:]):
        return {"state": "unordered", "tasks": []}
    return held_by(parse_locks(root, rows[older][0]), agent)


def single_task(evidence: dict) -> str:
    tasks = evidence.get("tasks", [])
    if evidence.get("state") != "read" or len(tasks) != 1:
        return ""
    return tasks[0] if TASK_RE.fullmatch(tasks[0] or "") else ""


def apply_rules(evidence: dict) -> dict:
    """Task named by each candidate rule, "" when the rule withholds."""
    session = single_task(evidence["session"])
    local = single_task(evidence["lock_local"])
    fetched = single_task(evidence["lock_fetched"])
    return {
        "session": session,
        "lock": local,
        "both": local if local == session else "",
        "lock_fetched": fetched,
        "both_fetched": fetched if fetched == session else "",
    }


def evidence_level(rules: dict, fresh: bool) -> tuple:
    """(level, task) for one observed edit.

    confirmed     the session record and the lock name the same task
    probable      the lock names a task, the session record does not agree
    unattributed  no usable lock: an edit by a session, with no task
    """
    lock = rules["lock_fetched"] if fresh else rules["lock"]
    if not lock:
        return "unattributed", ""
    return ("confirmed" if lock == rules["session"] else "probable"), lock


def live_identity(trials: list) -> list:
    """Every judged live event. It tests identity whatever the call's outcome."""
    return [row for trial in trials if trial["source"] == "live"
            for row in trial["judged"]["identity"] if row["verdict"] != "invalid"]


def outcome_counts(trials: list) -> dict:
    """Live identity events by what their operation turned out to be."""
    counts: dict = {}
    for row in live_identity(trials):
        counts[row["operation"]] = counts.get(row["operation"], 0) + 1
    return counts


def level_table(trials: list) -> dict:
    """How often each level named the right task, over events whose edit is
    proven to have changed the file. Failed, no-op and untested calls are not
    observed edits. Wrong names are split by whether the harness had rewound
    the local lock ref."""
    table: dict = {}
    for row in live_identity(trials):
        if row["operation"] == "reported":
            for name, fresh in (("local", False), ("fetched", True)):
                level, task = evidence_level(row["named"], fresh)
                cell = table.setdefault(name, {}).setdefault(level, {
                    "right": 0, "task_missed": 0, "wrong_induced": 0, "wrong": 0})
                if task == row["truth"]:
                    cell["right"] += 1
                elif not task:
                    cell["task_missed"] += 1
                elif row["case"] == "correlated_stale":
                    cell["wrong_induced"] += 1
                else:
                    cell["wrong"] += 1
    return table


# --- destinations -----------------------------------------------------------

PATCH_HEADER = re.compile(
    r"^\*\*\* (Add File|Update File|Delete File|Move to): (.+?)\s*$", re.M)


def endpoints(agent: str, tool: str, tool_input) -> tuple:
    """(how the paths were found, [(operation, literal path)]).

    Structured fields are used as they are. A patch is read for its file header
    lines only; anything else is unknown.
    """
    if not isinstance(tool_input, dict):
        return "unknown", []
    for key in ("file_path", "filePath", "path"):
        if isinstance(tool_input.get(key), str) and tool_input[key]:
            return "field", [(tool, tool_input[key])]
    for key in ("command", "patchText", "patch", "input"):
        text = tool_input.get(key)
        if isinstance(text, list):
            text = next((t for t in text if "*** Begin Patch" in str(t)), None)
        if isinstance(text, str) and "*** Begin Patch" in text:
            found = [(m.group(1), m.group(2)) for m in PATCH_HEADER.finditer(text)]
            return ("patch_headers", found) if found else ("unknown", [])
    return "unknown", []


def existing_ancestor(path: str) -> str:
    cur = os.path.dirname(path)
    while cur != "/" and not os.path.isdir(cur):
        cur = os.path.dirname(cur)
    return cur


def classify_root(main: str, top: str) -> str:
    """Configured role of a checkout root, or "unknown". Never guessed."""
    if not top:
        return "unknown"
    if top == main:
        return "shared"
    branch = (git(top, "symbolic-ref", "--short", "-q", "HEAD") or "").strip()
    scripts = Path(main, ".aitask-scripts")

    def ask(script, *args, env=None):
        try:
            return subprocess.run([str(scripts / script), *args], cwd=main, text=True,
                                  capture_output=True, timeout=20,
                                  env={**os.environ, **(env or {})}).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""

    if branch.startswith("aitask/"):
        state, _, where = ask("aitask_task_worktree.sh", "resolve",
                              branch[len("aitask/"):]).partition(" ")
        if state == "USABLE" and os.path.realpath(where) == top:
            match = re.match(r"aitask/t(\d+)_(?!\d+_)", branch)
            parent = match.group(1) if match else ""
            if parent and _integration(ask, main, top, branch, parent):
                return "integration"
            return "dedicated"
    match = re.match(r"t(\d+)_", os.path.basename(top))
    if match and _integration(ask, main, top, branch, match.group(1)):
        return "integration"
    return "unknown"


def _integration(ask, main, top, branch, parent) -> bool:
    line = ask("aitask_integration.sh", "resolve", parent,
               env={"AIT_INTEGRATION_PREVIEW": "1"})
    if not line.startswith("INTEGRATION:"):
        return False
    head, *rest = line[len("INTEGRATION:"):].split("|")
    fields = dict(f.split("=", 1) for f in rest if "=" in f)
    return (head == branch and fields.get("wt") == "USABLE"
            and os.path.realpath(os.path.join(main, fields.get("worktree", ""))) == top)


def resolve_endpoint(main: str, base: str, literal: str, tokens: dict) -> dict:
    """Real destination of one literal path, independent of the actor's cwd."""
    absolute = os.path.isabs(literal)
    real = os.path.realpath(literal if absolute else os.path.join(base, literal))
    top = (git(existing_ancestor(real), "rev-parse", "--show-toplevel") or "").strip()
    top = os.path.realpath(top) if top else ""
    common = (git(top, "rev-parse", "--path-format=absolute", "--git-common-dir")
              or "").strip() if top else ""
    same_repo = bool(top) and os.path.realpath(common) == os.path.realpath(
        os.path.join(main, ".git"))
    role = classify_root(main, top) if same_repo else "unknown"
    token = "$OUTSIDE"
    if top in tokens:
        token = f"{tokens[top]}/{os.path.relpath(real, top)}"
    return {"token": token, "role": role, "absolute": absolute,
            "via_symlink": real != os.path.normpath(
                literal if absolute else os.path.join(base, literal))}


# --- capture ----------------------------------------------------------------

#: Response values that are safe to keep: short outcome words, never content.
OUTCOME_KEYS = ("type", "status", "success", "userModified", "is_error")


def field_types(value) -> dict:
    return {str(k): type(v).__name__ for k, v in value.items()} \
        if isinstance(value, dict) else {"<self>": type(value).__name__}


def outcome_markers(payload: dict) -> dict:
    marks = {}
    for holder in ("tool_response", "result", ""):
        src = payload.get(holder) if holder else payload
        if not isinstance(src, dict):
            continue
        for key in OUTCOME_KEYS:
            val = src.get(key)
            if isinstance(val, bool) or (isinstance(val, str)
                                         and re.fullmatch(r"[a-z_]{1,20}", val)):
                marks[f"{holder or 'event'}.{key}"] = val
    return marks


def sanitize(agent: str, payload: dict, ctx: dict, clock=time.monotonic) -> dict:
    """One metadata-only record for one native completion."""
    t0 = clock()
    tool = str(payload.get("tool_name") or payload.get("tool") or "")
    tool_input = payload.get("tool_input", payload.get("input"))
    session_id = str(payload.get("session_id") or payload.get("sessionID") or "")
    call = str(payload.get("tool_use_id") or payload.get("id") or "")
    main = ctx["main"]
    chain = ctx.get("chain")
    if chain is None:
        chain = ancestry(os.getppid())
    nearest = acting_agent(chain)

    # All local evidence is read once, before any fetch.
    evidence = {"session": read_session(ctx["store"], session_id)}
    t_session = clock()
    evidence["lock_local"] = read_locks_local(main, nearest)
    t_local = clock()
    if ctx.get("fetch", True):
        evidence["lock_fetched"] = read_locks_fetched(main, nearest)
    else:
        evidence["lock_fetched"] = {"state": "not_run", "tasks": [], "commit": ""}
    t_fetch = clock()
    after = (git(main, "rev-parse", "--verify", "-q", LOCK_REF) or "").strip()[:12]

    how, paths = endpoints(agent, tool, tool_input)
    base = str(payload.get("cwd") or ctx.get("cwd") or main)
    dests = [{"op": op, **resolve_endpoint(main, base, lit, ctx["tokens"])}
             for op, lit in paths]
    t_dest = clock()
    pane_pid = str(ctx.get("pane_pid", ""))
    return {
        "agent": agent,
        "event": str(payload.get("hook_event_name") or "execute.after"),
        "tool": tool,
        "fields": field_types(payload),
        "input_fields": field_types(tool_input),
        "response_fields": field_types(payload.get("tool_response",
                                                   payload.get("result"))),
        "outcome": outcome_markers(payload),
        "session": digest(session_id) if session_id else "",
        "call": digest(call) if call else "",
        "subagent": bool(payload.get("agent_id")),
        "path_source": how,
        "destinations": dests,
        "env": {"tmux": bool(os.environ.get("TMUX")),
                "tmux_pane": bool(os.environ.get("TMUX_PANE")),
                "private_server": os.environ.get("TMUX", "").split(",")[0]
                == ctx.get("tmux_socket", "-")},
        "chain": [{"kind": p["kind"], "pane": str(p["pid"]) == pane_pid}
                  for p in chain if p["kind"] in AGENT_EXE
                  or str(p["pid"]) == pane_pid],
        "actor_is_pane": bool(nearest) and str(nearest["pid"]) == pane_pid,
        "evidence": evidence,
        "ref_unmoved": after == evidence["lock_local"].get("commit", ""),
        "rules": apply_rules(evidence),
        "ms": {"session": round((t_session - t0) * 1e3, 2),
               "lock_local": round((t_local - t_session) * 1e3, 2),
               "lock_fetched": round((t_fetch - t_local) * 1e3, 2),
               "destination": round((t_dest - t_fetch) * 1e3, 2)},
    }


def pane_pid_of(pane: str) -> str:
    """Pid of the pane this hook claims to run in, asked of its own server."""
    sock = os.environ.get("TMUX", "").split(",")[0]
    if not sock or not pane:
        return ""
    try:
        res = subprocess.run(["tmux", "-S", sock, "display-message", "-p", "-t", pane,
                              "#{pane_pid}"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return res.stdout.strip()


def cmd_capture(argv) -> int:
    """capture <agent> <context.json> <out_dir>"""
    started = time.time()
    begin = time.monotonic()
    agent, ctx_file, out = argv
    raw = sys.stdin.read()
    out_dir = Path(out)
    name = f"{time.time_ns()}-{os.getpid()}"
    try:
        payload = json.loads(raw)
        ctx = json.loads(Path(ctx_file).read_text())
        ctx["pane_pid"] = pane_pid_of(os.environ.get("TMUX_PANE", ""))
        record = sanitize(agent, payload, ctx)
    except Exception as exc:  # a broken probe must not break the agent
        record = {"agent": agent, "error": type(exc).__name__}
        ctx = {}
    record["at"] = round(started, 3)
    record["ms"] = {**record.get("ms", {}),
                    "handler": round((time.monotonic() - begin) * 1e3, 2)}
    write_json(out_dir / f"{name}.json", record)
    # A harness may hold the agent here to change claims between two edits.
    hold = ctx.get("hold_after", [])
    if any(d["token"] in hold for d in record.get("destinations", [])):
        release = out_dir / f"{name}.go"
        deadline = time.monotonic() + ctx.get("hold_seconds", 45)
        while not release.exists():
            if time.monotonic() >= deadline:  # the agent goes on by itself
                (out_dir / f"{name}.expired").touch()
                break
            time.sleep(0.05)
    return 0


# --- judgement --------------------------------------------------------------


def judge_operations(trial: dict) -> list:
    """Match completions to expected operations, one target per operation.

    Each expected operation is {targets: {token: {before, after, expected}},
    kind, outcome: success|unchanged}. Several mutation attempts on one target
    make every attempt on it untested, unless the harness hashed the target
    between the calls (`boundary`).
    """
    attempts: dict = {}
    for call in trial.get("calls", []):
        for token in call["targets"]:
            attempts.setdefault(token, []).append(call)
    verdicts = []
    for op in trial["operations"]:
        tokens = set(op["targets"])
        events = [e for e in trial["events"]
                  if tokens & {d["token"] for d in e.get("destinations", [])}]
        tried_by = [c["tool"] for t in sorted(tokens) for c in attempts.get(t, [])]
        row = {"kind": op["kind"], "events": len(events),
               "tool": events[0]["tool"] if events else (tried_by or [""])[0]}
        mutated = all(t["after"] == t["expected"] and t["after"] != t["before"]
                      for t in op["targets"].values())
        intact = all(t["after"] == t["before"] for t in op["targets"].values())
        tried = max((len(attempts.get(t, [])) for t in tokens), default=0)
        claimed = [e for e in events if reports_success(e)]
        if tried > 1 and not op.get("boundary"):
            row["verdict"] = "untested"
            row["why"] = "several attempts on one target"
        elif tried == 0 and not events:
            row["verdict"] = "untested" if intact else "bypassed"
            row["why"] = "the agent never attempted it" if intact else \
                "the file changed without a native edit call"
        elif len(claimed) > 1:
            row["verdict"] = "duplicate"
        elif op["outcome"] == "success":
            if not mutated:
                row["verdict"] = "false_success" if claimed else "untested"
                row["why"] = "the target does not hold the expected result"
            elif not claimed:
                row["verdict"] = "missed"
            else:
                got = {d["token"] for d in claimed[0]["destinations"]}
                row["verdict"] = "reported" if tokens <= got else "wrong_path"
        else:
            if not intact:
                row["verdict"] = "untested"
                row["why"] = "the target changed although no change was expected"
            else:
                # Writing identical content is a real, successful call; it is
                # reported apart from a success claimed for a failed call.
                noop = op["kind"].startswith("noop")
                row["verdict"] = ("noop_reported" if noop else "false_success") \
                    if claimed else "silent"
        verdicts.append(row)
    return verdicts


def reports_success(event: dict) -> bool:
    if event.get("event") not in ("PostToolUse", "execute.after"):
        return False
    outcome = event.get("outcome", {})
    if outcome.get("event.status") == "error":
        return False
    return not any(v is False for k, v in outcome.items() if k.endswith(".success"))


def judge_identity(event: dict, truth: dict) -> dict:
    """correct | withheld | wrong per rule. An empty truth expects withholding."""
    want = truth.get("task", "")
    return {rule: "withheld" if not got else ("correct" if got == want else "wrong")
            for rule, got in event["rules"].items()}


def stale_control_valid(event: dict, truth: dict) -> str:
    """"" when the correlated stale-evidence control really held, else why not."""
    stale, fresh = truth["stale_task"], truth["task"]
    ev = event["evidence"]
    if ev["lock_local"].get("tasks") != [stale]:
        return "the local lock evidence does not name the old task"
    if ev["lock_fetched"].get("tasks") != [fresh]:
        return "the fetched lock evidence does not name the new task"
    if not event.get("ref_unmoved"):
        return "the tracking ref moved during the event"
    if truth.get("session_record", True):
        if ev["session"].get("tasks") != [stale]:
            return "the session record does not name the old task"
    elif ev["session"].get("records"):
        return "a session record exists for a lock-only adapter"
    return ""


def rules_disagree(trial: dict) -> bool:
    """True when a recorded rule answer does not follow from its own evidence."""
    return any(event["rules"] != apply_rules(event["evidence"])
               for event in trial["events"] if not event.get("error"))


def judge_trial(trial: dict) -> dict:
    out = {"operations": judge_operations(trial), "identity": []}
    verdict_at = {token: row["verdict"] for op, row in
                  zip(trial["operations"], out["operations"]) for token in op["targets"]}
    for event in trial["events"]:
        tokens = {d["token"] for d in event.get("destinations", [])}
        truth = next((t for t in trial.get("truth", []) if t["target"] in tokens), None)
        if truth is None or event.get("error"):
            continue
        row = {"case": truth["case"], "truth": truth.get("task", ""),
               "operation": verdict_at.get(truth["target"], ""),
               "role": sorted({d["role"] for d in event["destinations"]}),
               "want_role": truth.get("role", "shared"), "mode": trial.get("mode", ""),
               "agent": event["agent"], "tool": event["tool"], "named": event["rules"]}
        if truth["case"] == "correlated_stale":
            why = stale_control_valid(event, truth)
            if why:
                out["identity"].append({**row, "verdict": "invalid", "why": why})
                continue
        row["verdict"] = judge_identity(event, truth)
        out["identity"].append(row)
    return out


#: Agents whose hook and call list carry the same call id. Codex uses two.
SAME_CALL_ID = ("claude", "opencode")
NO_ID = ("", digest("None"))


def contradictions(trials: list) -> dict:
    """Live success reports that the trial itself contradicts, by (agent, version,
    tool, mode). Read from the events, because an event that names an unexpected
    file never becomes an identity row. A missing or incomparable id, or no
    single matching call, proves nothing and is left out."""
    found: dict = {}
    for trial in trials:
        if trial.get("source") != "live":
            continue
        expected = [set(op["targets"]) for op in trial["operations"]]
        for event in trial["events"]:
            if not reports_success(event):
                continue
            agent, tool = event["agent"], event["tool"]
            files = {d["token"] for d in event["destinations"]}
            calls = [c for c in trial["calls"]
                     if c["tool"] == tool and set(c["targets"]) == files]
            why = set()
            if files not in expected:
                why.add("reported files match no expected operation")
            if len(calls) == 1:
                ids = (event["call"], calls[0]["id"])
                if calls[0]["ok"] is False:
                    why.add("reported success for a call that failed")
                if agent in SAME_CALL_ID and ids[0] != ids[1] \
                        and not set(ids) & set(NO_ID):
                    why.add("reported another call's id")
            # The id is looked up on its own too: files swapped between two
            # calls are all expected somewhere, and match no call by file.
            named = [c for c in trial["calls"] if agent in SAME_CALL_ID
                     and event["call"] not in NO_ID and c["id"] == event["call"]]
            if len(named) == 1:
                if named[0]["tool"] != tool or set(named[0]["targets"]) != files:
                    why.add("reported other files or another tool than its call")
                if named[0]["ok"] is False:
                    why.add("reported success for a call that failed")
            if why:
                key = (agent, trial["versions"][agent], tool, trial["mode"])
                found.setdefault(key, set()).update(why)
    return found


def qualify(results: dict) -> list:
    """Apply the pilot qualification to every agent/tool/rule/mode candidate."""
    contradicted = contradictions(results["trials"])
    tally: dict = {}
    for trial in results["trials"]:
        judged = trial["judged"]
        bad_ops = {o["tool"] for o in judged["operations"]
                   if o["verdict"] in ("false_success", "wrong_path")}
        for row in judged["identity"]:
            for rule in RULES:
                key = (row["agent"], trial["versions"][row["agent"]], row["tool"], rule,
                       row["mode"])
                cell = tally.setdefault(key, {
                    "correct": 0, "withheld": 0, "withheld_rightly": 0, "wrong": 0, "end_to_end": {},
                    "stale_control": "missing", "false_success": 0, "wrong_cases": set()})
                cell["false_success"] += row["tool"] in bad_ops
                if row["verdict"] == "invalid":
                    continue
                verdict = row["verdict"][rule]
                cell[verdict] += 1
                # No task was the right answer: an unclaimed or nested session.
                cell["withheld_rightly"] += verdict == "withheld" and not row["truth"]
                if verdict == "wrong":
                    cell["wrong_cases"].add(row["case"])
                if row["case"] == "correlated_stale" and cell["stale_control"] != "failed":
                    cell["stale_control"] = "failed" if verdict == "wrong" else "held"
                live = trial.get("source") == "live"
                if (verdict == "correct" and live and row["operation"] == "reported"
                        and row["role"] == [row["want_role"]] == ["shared"]):
                    cell["end_to_end"].setdefault(trial["id"], row["truth"])
    # Safety evidence counts across launch modes; a positive result does not.
    rows = []
    for key, cell in sorted(tally.items()):
        agent, version, tool, rule, mode = key
        if version == "replay":
            continue
        peers = [c for k, c in tally.items()
                 if k[0] == agent and k[1] in (version, "replay") and k[3] == rule]
        reasons = []
        bad = sorted(set().union(*(c["wrong_cases"] for c in peers)))
        if bad:
            reasons.append(f"names a wrong task: {', '.join(bad)}")
        if any(c["stale_control"] == "failed" for c in peers):
            reasons.append("names the old task on stale evidence")
        elif not any(c["stale_control"] == "held" for c in peers):
            reasons.append("stale-evidence control not established")
        if cell["false_success"]:
            reasons.append("reported success or path wrongly")
        reasons += sorted(contradicted.get((agent, version, tool, mode), ()))
        sessions, tasks = cell["end_to_end"], set(cell["end_to_end"].values())
        if len(sessions) < 3 or len(tasks) < 3:
            reasons.append(f"{len(sessions)} end-to-end sessions over {len(tasks)} tasks, needs 3")
        if not cell["correct"]:
            reasons.append("never names a task")
        rows.append({"agent": agent, "version": version, "tool": tool, "rule": rule,
                     "mode": mode, "correct": cell["correct"],
                     "withheld": cell["withheld"],
                     "withheld_rightly": cell["withheld_rightly"], "wrong": cell["wrong"],
                     "end_to_end": sorted(sessions), "qualifies": not reasons,
                     "reasons": reasons})
    return rows


# --- fixtures ---------------------------------------------------------------

LEAK = re.compile(r"/home/|/Users/|/root/|/tmp/|-(?:home|Users)-|\*\*\* Begin Patch"
                  r"|[\w.+-]+@[\w-]+\.\w")
#: An absolute or home path. `$SHARED/a` is a scratch token, not a real path.
REAL_PATH = re.compile(r"(?<![\w$.~/-])(?:~[\w.-]*)?/[^\s'\"]+")


def names_user(text: str, user: str, fixed=()) -> bool:
    """True when text identifies this user: the name alone, `name@host`,
    `key=name`, or a component of a real path. A name that is also a fixed
    fixture word, such as `claude`, cannot be told apart when it stands alone."""
    if not user:
        return False
    if text == user:
        return user not in fixed
    name = re.escape(user)
    if re.search(rf"(?<![\w.-]){name}@|=\s*{name}(?![\w.-])", text):
        return True
    return any(user in path.replace("~", "").split("/") for path in REAL_PATH.findall(text))


def walk_strings(value, where="$"):
    """(where, text, is a field name) for every string."""
    if isinstance(value, dict):
        for key, val in value.items():
            yield f"{where}.{key}", str(key), True
            yield from walk_strings(val, f"{where}.{key}")
    elif isinstance(value, list):
        for i, val in enumerate(value):
            yield from walk_strings(val, f"{where}[{i}]")
    elif isinstance(value, str):
        yield where, value, False


def validate_dir(directory: Path) -> list:
    """Problems found in every committed JSON fixture. Empty means clean."""
    problems = []
    schema = json.loads((directory / "schema.json").read_text())
    files = sorted(p for p in directory.glob("*.json") if p.name != "schema.json")
    if not files:
        return ["no fixtures found"]
    user = os.environ.get("USER") or ""
    for path in files:
        data = json.loads(path.read_text())
        for where, text, is_key in walk_strings(data):
            fixed = (text,) if is_key else schema["words"]
            if LEAK.search(text) or names_user(text, user, fixed):
                problems.append(f"{path.name}: leak at {where}")
            if "\n" in text or len(text) > schema["max_string"]:
                problems.append(f"{path.name}: long or multi-line value at {where}")
        trials = data.get("trials", [])
        for trial in trials:
            tid = trial.get("id", "?")
            for key in schema["trial_required"]:
                if key not in trial:
                    problems.append(f"{path.name}: {tid} misses {key}")
            if trial.get("source") not in schema["sources"]:
                problems.append(f"{path.name}: {tid} has an unknown source")
            for event in trial.get("events", []):
                extra = set(event) - set(schema["event_allowed"])
                if extra:
                    problems.append(f"{path.name}: {tid} event carries {sorted(extra)}")
            try:
                if rules_disagree(trial):
                    problems.append(f"{path.name}: {tid} rule answers do not follow "
                                    "from its evidence")
            except (KeyError, AttributeError):
                problems.append(f"{path.name}: {tid} event misses evidence or rules")
            if "judged" in trial and trial["judged"] != judge_trial(trial):
                problems.append(f"{path.name}: {tid} verdicts do not match its evidence")
    results = directory / "results.json"
    if results.exists() and not problems:  # totals over bad evidence mean nothing
        totals, trials = json.loads(results.read_text()), load_trials(directory)
        if totals["candidates"] != qualify({"trials": trials}):
            problems.append("results.json: candidates do not match the trials")
        if totals["levels"] != level_table(trials):
            problems.append("results.json: evidence levels do not match the trials")
        if totals["identity_events"] != outcome_counts(trials):
            problems.append("results.json: event counts do not match the trials")
    return problems


def spread(values) -> dict:
    vals = sorted(values)
    if not vals:
        return {"n": 0}
    return {"n": len(vals), "p50": vals[len(vals) // 2],
            "p95": vals[min(len(vals) - 1, int(len(vals) * .95))], "max": vals[-1]}


def summarize(out: Path, data: Path, ledger: Path) -> dict:
    """Fixtures from trial files: one compact trial per line, then the totals."""
    trials = []
    for path in sorted(out.glob("*.json")):
        trial = json.loads(path.read_text())
        if "events" in trial:
            if rules_disagree(trial):
                raise ValueError(f"{path.name}: rule answers do not follow from its evidence")
            trial["judged"] = judge_trial(trial)
            trials.append(trial)
    groups = {"replays": [t for t in trials if t["source"] == "synthetic"]}
    for agent in AGENT_EXE:
        groups[f"trials_{agent}"] = [t for t in trials
                                     if t["source"] == "live" and t["agent"] == agent]
    for name, rows in groups.items():
        lines = ",\n".join(json.dumps(t, sort_keys=True, separators=(",", ":"))
                           for t in rows)
        (data / f"{name}.json").write_text(f'{{"trials":[\n{lines}\n]}}\n')
    call_ms: dict = {}
    for trial in trials:
        kind = trial.get("handler") or ("on" if trial["id"].startswith("tui") else "")
        if kind:
            call_ms.setdefault(trial["agent"], {}).setdefault(kind, []).extend(
                c["ms"] for c in trial["calls"] if "ms" in c)
    live = [e for t in trials if t["source"] == "live" for e in t["events"]]
    bench_file = out / "bench.json"
    if (out / "ownership.json").exists():
        (data / "ownership.json").write_text((out / "ownership.json").read_text())
    results = {
        "turns": ledger_total(ledger), "live_trials": sum(
            t["source"] == "live" for t in trials),
        "guard_changes": sorted({c for t in trials for c in t["guard_changed"]}),
        "candidates": qualify({"trials": trials}), "levels": level_table(trials),
        "identity_events": outcome_counts(trials),
        "call_ms": {a: {k: spread(v) for k, v in sorted(by.items())}
                    for a, by in sorted(call_ms.items())},
        "handler_ms": spread([e["ms"]["handler"] for e in live]),
        **(json.loads(bench_file.read_text()) if bench_file.exists() else {})}
    write_json(data / "results.json", results)
    return results


def load_trials(directory: Path) -> list:
    return [t for path in sorted(directory.glob("*.json")) if path.name != "schema.json"
            for t in json.loads(path.read_text()).get("trials", [])]


# --- turn ledger ------------------------------------------------------------


class LedgerError(Exception):
    pass


def ledger_init(path: Path) -> None:
    with open(path, "x") as handle:
        handle.write(json.dumps({"ledger": 1, "cap": TOTAL_CAP}) + "\n")


def _ledger_rows(text: str) -> list:
    try:
        rows = [json.loads(line) for line in text.splitlines()]
    except ValueError as exc:
        raise LedgerError("ledger is corrupt") from exc
    if not rows or rows[0] != {"ledger": 1, "cap": TOTAL_CAP}:
        raise LedgerError("ledger header is missing")
    if any(not isinstance(r.get("turns"), int) or r["turns"] < 1
           or r.get("agent") not in AGENT_EXE for r in rows[1:]):
        raise LedgerError("ledger holds an invalid row")
    return rows[1:]


def ledger_total(path: Path) -> dict:
    try:
        rows = _ledger_rows(Path(path).read_text())
    except OSError as exc:
        raise LedgerError(f"ledger is unreadable: {exc.strerror}") from exc
    out = {"total": sum(r["turns"] for r in rows)}
    for agent in AGENT_EXE:
        out[agent] = sum(r["turns"] for r in rows if r["agent"] == agent)
    return out


def ledger_reserve(path: Path, agent: str, turns: int, wave: int, label: str,
                   budget: int = None) -> dict:
    """Spend turns BEFORE the launch. Refuses rather than overspends. `budget`
    is a lower total that was agreed for this series of runs."""
    if agent not in AGENT_EXE or turns < 1:
        raise LedgerError("invalid reservation")
    try:
        handle = open(path, "r+")
    except OSError as exc:
        raise LedgerError(f"ledger is unreadable: {exc.strerror}") from exc
    with handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        rows = _ledger_rows(handle.read())
        total = sum(r["turns"] for r in rows)
        mine = sum(r["turns"] for r in rows if r["agent"] == agent)
        if budget is not None and total + turns > budget:
            raise LedgerError(f"budget: {total} + {turns} > {budget}")
        if total + turns > TOTAL_CAP:
            raise LedgerError(f"total cap: {total} + {turns} > {TOTAL_CAP}")
        if wave == 1 and mine + turns > FIRST_WAVE_CAP:
            raise LedgerError(f"first-wave cap: {agent} {mine} + {turns} > {FIRST_WAVE_CAP}")
        handle.write(json.dumps({"agent": agent, "turns": turns, "wave": wave,
                                 "label": label}) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return {"total": total + turns, agent: mine + turns}


# --- personal configuration guard -------------------------------------------


def _file_digest(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except FileNotFoundError:
        return "absent"
    except OSError as exc:
        return f"unreadable:{exc.errno}"


def _tree_digest(root: Path) -> str:
    if not root.is_dir():
        return "absent"
    acc = hashlib.sha256()
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "node_modules")
        for name in sorted(files):
            path = Path(cur, name)
            acc.update(f"{path.relative_to(root)}\0{_file_digest(path)}\0".encode())
    return acc.hexdigest()[:16]


def _service_ids(match) -> list:
    found = []
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
            owner = entry.stat().st_uid
        except OSError:
            continue
        stat = proc_stat(int(entry.name))
        if owner == os.getuid() and stat and match([a.decode("utf-8", "replace")
                                                    for a in argv]):
            found.append(f"{entry.name}:{stat[1]}")
    return sorted(found)


def guard_snapshot(home: Path, scratch: str) -> dict:
    """What no trial may change. Other live sessions rewrite ~/.claude.json, so
    it is compared by trust grants and scratch records, never as a whole."""
    snap = {str(p): _file_digest(home / p) for p in (
        ".claude/settings.json", ".claude/settings.local.json",
        ".codex/config.toml", ".codex/hooks.json")}
    snap[".config/opencode"] = _tree_digest(home / ".config/opencode")
    try:
        projects = json.loads((home / ".claude.json").read_text()).get("projects", {})
        snap["claude trust grants"] = sorted(
            digest(k) for k, v in projects.items() if v.get("hasTrustDialogAccepted"))
        snap["claude scratch records"] = sorted(
            k for k in projects if scratch and k.startswith(scratch))
    except FileNotFoundError:
        snap["claude trust grants"] = snap["claude scratch records"] = []
    except (OSError, ValueError):
        snap["claude trust grants"] = snap["claude scratch records"] = "unreadable"
    snap["opencode service"] = _service_ids(
        lambda a: "serve" in a[1:3] and "--service" in a
        and os.path.basename(a[0]) == "opencode")
    snap["codex daemon"] = _service_ids(
        lambda a: len(a) > 1 and a[1] == "app-server" and "--managed-daemon" in a)
    return snap


def guard_compare(before: dict, after: dict) -> list:
    return [k for k in sorted(set(before) | set(after)) if before.get(k) != after.get(k)]


# --- entry ------------------------------------------------------------------


def main(argv) -> int:
    verb, args = (argv[0], argv[1:]) if argv else ("", [])
    if verb == "capture" and len(args) == 3:
        return cmd_capture(args)
    if verb == "validate" and len(args) == 1:
        problems = validate_dir(Path(args[0]))
        print("\n".join(problems) or "OK")
        return 1 if problems else 0
    if verb == "judge-trial" and len(args) == 1:
        print(json.dumps(judge_trial(json.loads(Path(args[0]).read_text())), indent=1))
        return 0
    if verb == "qualify" and len(args) == 1:
        print(json.dumps(qualify(json.loads(Path(args[0]).read_text())), indent=1))
        return 0
    if verb == "summarize" and len(args) == 3:
        results = summarize(*map(Path, args))
        for row in results["candidates"]:
            if row["qualifies"]:
                print(f"QUALIFIES:{row['agent']}|{row['tool']}|{row['rule']}|{row['mode']}")
        return 0
    if verb == "ledger" and len(args) >= 2:
        path = Path(args[1])
        try:
            if args[0] == "init":
                ledger_init(path)
            elif args[0] == "reserve" and len(args) == 6:
                print(json.dumps(ledger_reserve(path, args[2], int(args[3]),
                                                int(args[4]), args[5])))
            elif args[0] == "total":
                print(json.dumps(ledger_total(path)))
            else:
                return 2
        except (LedgerError, FileExistsError) as exc:
            print(f"LEDGER_REFUSED:{exc}", file=sys.stderr)
            return 1
        return 0
    if verb == "guard" and len(args) == 3 and args[0] == "snapshot":
        print(json.dumps(guard_snapshot(Path(args[1]), args[2])))
        return 0
    if verb == "guard" and len(args) == 3 and args[0] == "compare":
        changed = guard_compare(*(json.loads(Path(a).read_text()) for a in args[1:]))
        print("\n".join(changed) or "UNCHANGED")
        return 1 if changed else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
