"""Observed edits: which agent session changed a file, seen as it happened.

Two entry points share this module, so they cannot disagree about a path:

    capture  run by aitask_edit_hook.sh after a finished edit in Claude Code
             (Edit, Write) or Codex (apply_patch)
    lookup   run by aitask_who_edits.sh (`ait who-edits`), read-only

Records live in the claim store (file_claims.py), one file per session and
checkout, named `observed-...json`. The record and the naming rules are
documented in aidocs/framework/file_claims.md, "Observed edits".

Everything here is advisory. A missing task name is acceptable; a wrong
`confirmed` one is not, so every doubtful case names less.
"""

import datetime
import functools
import hashlib
import json
import os
import re
import signal
import subprocess
import sys

_LIB_DIR = os.path.dirname(os.path.abspath(__file__))
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)

import claude_edit_hook                       # noqa: E402
import file_claims as fc                      # noqa: E402

SCHEMA = 1
KIND = "observed"
PREFIX = "observed-"
AGENT, CODEX = "claudecode", "codex"
#: The tools each supported agent reports.
TOOLS = {AGENT: ("Edit", "Write"), CODEX: ("apply_patch",)}
NAMES = {AGENT: "Claude Code", CODEX: "Codex"}
LOCK_BRANCH = "refs/heads/aitask-locks"
LOCK_REF = "refs/remotes/origin/aitask-locks"
STORE_TIMEOUT_S = 1
GIT_TIMEOUT_S = 3
FETCH_TIMEOUT_S = 5
RECORDED_ROLES = ("main", "integration")
LOCK_STATES = ("read", "several", "no_ref", "unreadable", "host_unknown",
               "no_agent", "shared_service", "delivery_unverified")

_TASK_RE = re.compile(r"\d+(?:_\d+)?")
_TASK_BRANCH_RE = re.compile(r"refs/heads/aitask/t(\d+(?:_\d+)?)_")


class Usage(Exception):
    """The question cannot be asked about this path (exit 2)."""


# --- git ----------------------------------------------------------------------

#: Every Git process, and every helper script that starts one, inherits these.
#: The empty protocol list stops Git versions that do not know NO_LAZY_FETCH.
OFFLINE = {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "",
           "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
_REDIRECTS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
              "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
              "GIT_NAMESPACE", "GIT_PREFIX")


#: The caller's environment, kept because main() makes this process offline.
_CALLER_ENV = dict(os.environ)


def offline_env():
    env = {k: v for k, v in os.environ.items() if k not in _REDIRECTS}
    env.update(OFFLINE)
    return env


def _online_env():
    env = {k: v for k, v in _CALLER_ENV.items() if k not in _REDIRECTS}
    # Nobody answers a credential prompt here. ssh asks on the terminal, which
    # the new session in _run takes away.
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
                "GIT_ASKPASS": "false", "SSH_ASKPASS_REQUIRE": "never",
                "GCM_INTERACTIVE": "never"})
    return env


def _run(argv, cwd, env, stdin=None, timeout=GIT_TIMEOUT_S):
    """stdout as bytes, or None for any failure. A timeout stops the children too."""
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                stdin=subprocess.PIPE if stdin is not None
                                else subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
    except (OSError, ValueError):
        return None
    try:
        out, _ = proc.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.communicate()
        return None
    return out if proc.returncode == 0 else None


def git(cwd, *args, stdin=None, online=False, timeout=GIT_TIMEOUT_S):
    """The one way this module runs Git. None means unavailable, never "no"."""
    env = _online_env() if online else offline_env()
    return _run(["git", "--no-optional-locks", "--literal-pathspecs",
                 "-c", "core.fsmonitor=false", *args], str(cwd), env, stdin, timeout)


def _line(raw):
    return None if raw is None else os.fsdecode(raw).rstrip("\n")


# --- where a path is ------------------------------------------------------------


def _existing_dir(path):
    cur = os.path.dirname(path)
    while cur != "/" and not os.path.isdir(cur):
        cur = os.path.dirname(cur)
    return cur


def _helper(main, *argv):
    """First output line of a framework helper, offline. "" when it failed."""
    out = _run([os.path.join(main, ".aitask-scripts", argv[0]), *argv[1:]],
               main, offline_env())
    return (_line(out) or "").split("\n")[0]


def _is_integration(main, top, branch, parent):
    line = _helper(main, "aitask_integration.sh", "resolve", parent)
    if not line.startswith("INTEGRATION:"):
        return False
    head, *rest = line[len("INTEGRATION:"):].split("|")
    fields = dict(f.split("=", 1) for f in rest if "=" in f)
    return (head == branch and fields.get("wt") == "USABLE"
            and os.path.realpath(os.path.join(main, fields.get("worktree", ""))) == top)


def checkout_role(main, top):
    """main | integration | dedicated | unknown. Asked, never guessed."""
    if top == main:
        return "main"
    branch = _line(git(top, "symbolic-ref", "--short", "-q", "HEAD")) or ""
    if branch.startswith("aitask/"):
        state, _, where = _helper(main, "aitask_task_worktree.sh", "resolve",
                                  branch[len("aitask/"):]).partition(" ")
        if state == "USABLE" and os.path.realpath(where) == top:
            m = re.match(r"aitask/t(\d+)_(?!\d+_)", branch)
            if m and _is_integration(main, top, branch, m.group(1)):
                return "integration"
            return "dedicated"
        return "unknown"
    m = re.match(r"t(\d+)_", os.path.basename(top))
    if m and _is_integration(main, top, branch, m.group(1)):
        return "integration"
    return "unknown"


def _place(main, parent):
    """(role, checkout) of a directory: `outside`, `internal`, or "" with a checkout."""
    out = _line(git(parent, "rev-parse", "--path-format=absolute",
                    "--git-common-dir", "--is-inside-work-tree"))
    common, _, inside = (out or "").rpartition("\n")
    if not common or os.path.realpath(common) != os.path.realpath(
            _line(git(main, "rev-parse", "--path-format=absolute", "--git-common-dir")) or ""):
        return "outside", ""
    if inside != "true":
        return "internal", ""
    return "", os.path.realpath(_line(git(parent, "rev-parse", "--show-toplevel")) or "/")


def resolve_destination(main, path, known=None):
    """Where an absolute path really is, whatever directory the agent is in.

    `role` is a checkout role, `outside` (not this repository) or `internal`
    (Git's own files, the claim store, task data). `known` is a dict that one
    caller keeps for the paths of one event, so that each directory and each
    checkout is asked about only once.
    """
    known = {} if known is None else known
    real = os.path.realpath(path)
    dest = {"main": main, "checkout": "", "path": "", "role": "outside", "real": real}
    parent = _existing_dir(real)
    if ("dir", parent) not in known:
        known["dir", parent] = _place(main, parent)
    place, top = known["dir", parent]
    if place:
        return {**dest, "role": place}
    if top == "/" or not real.startswith(top + "/"):
        return {**dest, "role": "internal"}
    rel = real[len(top) + 1:]
    first = rel.split("/")[0]
    if first in (".git", fc.GATES_DIR) or top == os.path.join(main, ".aitask-data") \
            or (top == main and first in ("aitasks", "aiplans", ".aitask-data")):
        return {**dest, "role": "internal"}
    if ("role", top) not in known:
        known["role", top] = checkout_role(main, top)
    return {**dest, "checkout": top, "path": rel, "role": known["role", top]}


# --- who is running ---------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def this_host():
    """The name aitask_lock.sh records, from the same command. "" when unknown."""
    name = (_line(_run(["hostname"], "/", dict(os.environ))) or "").strip()
    return "" if name == "unknown" else name


def _proc_stat(pid):
    """(ppid, start time) or None. A command name may contain spaces or ')'."""
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as fh:
            fields = fh.read().rsplit(")", 1)[1].split()
        return int(fields[1]), fields[19]
    except (OSError, IndexError, ValueError):
        return None


def _agent_kind(pid):
    """The agent a process is, from its executable only: a shell whose arguments
    name an agent is not one."""
    try:
        exe = os.readlink("/proc/%d/exe" % pid)
    except OSError:
        return ""
    exe = exe[:-len(" (deleted)")] if exe.endswith(" (deleted)") else exe
    base = os.path.basename(exe)
    # The native installer names the executable after its version.
    if base == "claude" or re.search(r"/claude/versions/[\d.]+$", exe):
        return AGENT
    return base if base in ("codex", "opencode") else ""


def _is_shared_service(pid):
    """Is this Codex process its app-server? One such process can serve the
    sessions of several panes, so its lock would say nothing about the edit."""
    try:
        exe = os.readlink("/proc/%d/exe" % pid)
        with open("/proc/%d/cmdline" % pid, "rb") as fh:
            argv = fh.read().split(b"\0")
    except OSError:
        return True  # not provably an agent with its own session
    return "/app-server-daemon/" in exe or argv[1:2] == [b"app-server"]


def acting_agent(expected=AGENT, pid=None):
    """{pid, start} of the nearest agent above this process, if it is the expected
    one. `shared` is added when that process serves several sessions.

    Nearest, so a nested agent never answers for the one that started it.
    """
    pid = os.getppid() if pid is None else pid
    for _ in range(25):
        stat = _proc_stat(pid) if pid > 1 else None
        if stat is None:
            return None
        kind = _agent_kind(pid)
        if kind:
            if kind != expected:
                return None
            shared = kind == CODEX and _is_shared_service(pid)
            return {"pid": pid, "start": stat[1], **({"shared": True} if shared else {})}
        pid = stat[0]
    return None


def session_task(main, session):
    """The task of the one stored session with this id in this project, or ""."""
    import agent_sessions
    try:
        store = agent_sessions.load()
    except (agent_sessions.MalformedSessionsError, OSError):
        return ""
    hits = [r for r in store.sessions if r.codeagent_session_id == session]
    if len(hits) != 1 or not _TASK_RE.fullmatch(hits[0].task_id or ""):
        return ""
    root = os.path.realpath(hits[0].root)
    if root != main:
        # An agent started inside a task worktree is recorded with that root.
        try:
            if fc.resolve_root(root) != main:
                return ""
        except fc.ClaimStoreError:
            return ""
    return hits[0].task_id


# --- locks ------------------------------------------------------------------------


def _parse_batch(out, count):
    """Bodies from `cat-file --batch`; None when one object is not there."""
    bodies, pos = [], 0
    for _ in range(count):
        end = out.find(b"\n", pos)
        head = out[pos:end].split() if end >= 0 else []
        if len(head) != 3 or head[1] != b"blob":
            return None
        size = int(head[2])
        bodies.append(out[end + 1:end + 1 + size])
        if len(bodies[-1]) != size:
            return None
        pos = end + 1 + size + 1
    return bodies


def locks_at(root, commit, online=False):
    """Every lock in one commit of the lock branch, or None when unavailable."""
    timeout = FETCH_TIMEOUT_S if online else GIT_TIMEOUT_S
    tree = git(root, "ls-tree", "-z", commit, online=online, timeout=timeout)
    if tree is None:
        return None
    ids = []
    for row in tree.split(b"\0"):
        meta, _, name = row.partition(b"\t")
        if name.endswith(b"_lock.yaml"):
            ids.append(meta.split()[2])
    if not ids:
        return []
    out = git(root, "cat-file", "--batch", stdin=b"\n".join(ids) + b"\n",
              online=online, timeout=timeout)
    bodies = _parse_batch(out, len(ids)) if out is not None else None
    if bodies is None:
        return None
    locks = []
    for body in bodies:
        row = dict(re.findall(r"^(\w+): *(.*?)\s*$", body.decode("utf-8", "replace"), re.M))
        locks.append({"task": row.get("task_id", ""), "host": row.get("hostname", ""),
                      "pid": row.get("pid", ""), "start": row.get("pid_starttime", ""),
                      "kind": row.get("pid_starttime_kind", "")})
    return locks


def held_by(locks, holder):
    """Tasks locked by exactly this process. Pids and start times repeat across
    machines, so the host must match as well."""
    return sorted(k["task"] for k in locks
                  if k["kind"] == "proc" and holder["host"] and holder["start"]
                  and k["host"] == holder["host"] and k["pid"] == str(holder["pid"])
                  and k["start"] == holder["start"])


class LockHistory:
    """What one named commit of the lock branch says about the past.

    The commit is always given: there is no default ref, so evidence from the
    remote can never silently come from the local tracking ref.
    """

    def __init__(self, root, commit, online=False):
        self.root, self.commit, self.online = root, commit, online
        self._rows, self._locks = None, {}

    def _log(self):
        if self._rows is None:
            out = git(self.root, "log", "--first-parent", "--format=%H %ct", self.commit)
            try:
                self._rows = [(a, int(b)) for a, b in
                              (x.split() for x in out.decode().splitlines())] if out else []
            except ValueError:
                self._rows = []
        return self._rows

    def tasks(self, holder, when):
        """(state, tasks) at a past second.

        Each commit carries the clock of the machine that made it, so commit
        order and time order can disagree. An answer needs every commit on one
        side of the second to be later and every one on the other side earlier.
        """
        rows = self._log()
        if not rows:
            return "unreadable", []
        older = next((i for i, (_, t) in enumerate(rows) if t <= when), None)
        if older is None:
            return "before_history", []
        if any(t == when for _, t in rows):
            return "same_second", []
        if any(t > when for _, t in rows[older:]):
            return "unordered", []
        sha = rows[older][0]
        if sha not in self._locks:
            self._locks[sha] = locks_at(self.root, sha, self.online)
        if self._locks[sha] is None:
            return "unreadable", []
        return "read", held_by(self._locks[sha], holder)


def tracking_commit(root):
    return _line(git(root, "rev-parse", "--verify", "-q", LOCK_REF)) or ""


def _has_commit(root, commit):
    return git(root, "cat-file", "-e", commit + "^{commit}") is not None


def fetch_lock_commit(root):
    """(commit, "") for the remote's lock branch, or ("", reason). Moves no ref."""
    out = _line(git(root, "ls-remote", "origin", LOCK_BRANCH, online=True,
                    timeout=FETCH_TIMEOUT_S))
    if out is None:
        return "", "the remote could not be read"
    commit = out.split("\t")[0].strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        return "", "the remote has no lock branch"
    if not _has_commit(root, commit):
        git(root, "-c", "gc.auto=0", "-c", "maintenance.auto=false",
            "-c", "fetch.writeCommitGraph=false",
            "-c", "remote.origin.followRemoteHEAD=never",
            "fetch", "-q", "--refmap=", "--no-write-fetch-head", "--no-tags",
            "--no-prune", "--no-recurse-submodules", "origin", LOCK_BRANCH,
            online=True, timeout=FETCH_TIMEOUT_S)
        if not _has_commit(root, commit):
            return "", "the remote locks could not be fetched"
    return commit, ""


# --- the record -------------------------------------------------------------------


def _hex12(*parts):
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:12]


def record_name(agent, session, checkout):
    return "%s%s-%s.json" % (PREFIX, _hex12(agent, session), _hex12(checkout))


_ENTRY_TYPES = {"at": str, "tool": str, "host": str, "pid": int, "start": str,
                "start_kind": str, "session_task": str, "lock_task": str,
                "lock_state": str}


def _process_ok(entry):
    """Host and process as identity() writes them: all known, or no process.
    They reach a shell command, so nothing else may pass."""
    if not (entry["host"] == "" or entry["host"].isprintable()):
        return False
    if entry["start_kind"] == "proc":
        return 0 < entry["pid"] < 2 ** 31 and re.fullmatch(r"[0-9]+", entry["start"]) is not None
    return (entry["start_kind"], entry["pid"], entry["start"]) == ("", 0, "")


def record_problem(owner, name, data):
    """Why a stored record cannot be used, or None. It is judged as a whole.

    Only what capture() can have written passes. A record is a file that anybody
    may have edited, and one bad record must not break the whole answer.
    """
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("kind") != KIND:
        return "schema"
    agent, session, checkout = (data.get(k) for k in ("agent", "session", "checkout"))
    if not all(isinstance(v, str) and v for v in (agent, session, checkout)):
        return "identity"
    # isprintable() also rejects NUL and unpaired surrogates.
    if agent not in TOOLS or not session.isprintable():
        return "identity"
    try:
        checkout.encode("utf-8")
    except UnicodeEncodeError:
        return "identity"
    if record_name(agent, session, checkout) != name:
        return "name"
    if not isinstance(data.get("paths"), dict) or not data["paths"]:
        return "paths"
    for path, entry in data["paths"].items():
        if not path or not isinstance(entry, dict) or set(entry) != set(_ENTRY_TYPES) \
                or any(type(entry[k]) is not t for k, t in _ENTRY_TYPES.items()):
            return "entry"
        try:
            _epoch(entry["at"])  # the shape alone would accept 30 February
        except ValueError:
            return "entry"
        if not fc.valid_ts(entry["at"]) or entry["lock_state"] not in LOCK_STATES:
            return "entry"
        if entry["tool"] not in TOOLS[agent] or not _process_ok(entry):
            return "entry"
        if any(entry[k] and not _TASK_RE.fullmatch(entry[k])
               for k in ("session_task", "lock_task")):
            return "entry"
        if (entry["lock_task"] or fc.UNTASKED) != owner:
            return "owner"
    return None


def merge(old, session, checkout, paths, entry, name, agent=AGENT):
    """Replace the whole entry of each path of one edit, and only with a later one.

    All paths at once: each check reads the whole record, which can hold
    thousands of paths, and the hook has a few seconds.
    """
    if old is None:
        old = {"schema": SCHEMA, "kind": KIND, "agent": agent, "session": session,
               "checkout": checkout, "paths": {}}
    else:
        problem = record_problem(entry["lock_task"] or fc.UNTASKED, name, old)
        if problem:
            raise fc.ClaimStoreUnreadable("invalid_record:%s" % problem)
    for path in paths:
        have = old["paths"].get(path)
        if have is None or entry["at"] > have["at"]:
            old["paths"][path] = dict(entry)
    problem = record_problem(entry["lock_task"] or fc.UNTASKED, name, old)
    if problem:  # never store what a reader would refuse
        raise ValueError("unusable %s" % problem)
    return old


# --- capture ----------------------------------------------------------------------


def _installed(kind, project):
    """Is this agent's hook entry exactly the shipped one? The Codex helper is
    loaded only here: without it, lookups and Claude Code capture still work."""
    if kind == CODEX:
        import codex_edit_hook as helper
    else:
        helper = claude_edit_hook
    return helper.status(project) == "installed"


def identity(main, session, project, kind=AGENT):
    """The identity fields of one edit, read now."""
    entry = {"host": this_host(), "pid": 0, "start": "", "start_kind": "",
             "session_task": session_task(main, session), "lock_task": ""}
    agent = acting_agent(kind)
    shared = bool(agent and agent.get("shared"))
    if agent and not shared:
        entry.update(pid=agent["pid"], start=agent["start"], start_kind="proc")
    # A name needs the exact synchronous entry: an asynchronous callback can
    # arrive after the session has moved on to another task.
    if not _installed(kind, project):
        return {**entry, "lock_state": "delivery_unverified"}
    if shared:
        return {**entry, "lock_state": "shared_service"}
    if not agent:
        return {**entry, "lock_state": "no_agent"}
    if not entry["host"]:
        return {**entry, "lock_state": "host_unknown"}
    commit = tracking_commit(main)
    if not commit:
        return {**entry, "lock_state": "no_ref"}
    locks = locks_at(main, commit)
    if locks is None:
        return {**entry, "lock_state": "unreadable"}
    tasks = held_by(locks, entry)
    if len(tasks) > 1:
        return {**entry, "lock_state": "several"}
    if tasks and _TASK_RE.fullmatch(tasks[0]):
        entry["lock_task"] = tasks[0]
    return {**entry, "lock_state": "read"}


_PATCH_FILE = re.compile(r"\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)")
_PATCH_DONE = re.compile(r"(?m)^Success\. Updated the following files:$")


def patch_paths(text):
    """The paths a Codex patch names, both ends of a move included.

    Only the marker lines are read. Content lines start with a space, `+`, `-`
    or `@`, so they can never be taken for one. ValueError for anything else.
    """
    lines = [line.rstrip() for line in text.strip().split("\n")]
    if len(lines) < 3 or lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
        raise ValueError("not a complete patch")
    found = []
    for line in lines[1:-1]:
        m = _PATCH_FILE.fullmatch(line)
        if m:
            found.append(m.group(1))
        elif line.startswith("***") and line != "*** End of File":
            raise ValueError("an unknown line in the patch")
    if not found:
        raise ValueError("the patch names no file")
    return list(dict.fromkeys(found))


def edited_paths(payload, kind):
    """The absolute paths one finished edit changed. [] when it does not apply."""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return []
    if kind == AGENT:
        target = tool_input.get("file_path")
        return [target] if isinstance(target, str) and os.path.isabs(target) \
            and "\0" not in target else []
    text, cwd, response = (tool_input.get("command"), payload.get("cwd"),
                           payload.get("tool_response"))
    if payload.get("tool_target_is_remote") or not isinstance(text, str) \
            or not isinstance(response, str) or not _PATCH_DONE.search(response):
        return []
    paths = patch_paths(text)
    if not (isinstance(cwd, str) and os.path.isabs(cwd)):
        return [p for p in paths if os.path.isabs(p)]
    return [os.path.join(cwd, p) for p in paths]


def _not_recorded(exc, where=""):
    sys.stderr.write("aitask_edit_hook: this edit was not recorded%s (%s: %s)\n"
                     % (" for " + shown(where) if where else "",
                        type(exc).__name__, shown(exc)))


def capture(raw, project, epoch=None, kind=AGENT):
    """Record one finished edit. Returns the owner, or "" when nothing was stored."""
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PostToolUse" \
            or payload.get("tool_name") not in TOOLS[kind]:
        return ""
    session = payload.get("session_id")
    if not isinstance(session, str) or not session:
        return ""
    targets = edited_paths(payload, kind)
    if not targets:
        return ""
    main = fc.resolve_root(project)
    known, checkouts = {}, {}
    for target in targets:
        # One path that cannot be stored must not cost the others.
        try:
            dest = resolve_destination(main, target, known)
            dest["path"].encode("utf-8")
        except (OSError, ValueError) as exc:
            _not_recorded(exc, target)
            continue
        if dest["role"] in RECORDED_ROLES:
            checkouts.setdefault(dest["checkout"], []).append(dest["path"])
    if not checkouts:
        return ""
    entry = {"at": fc.now_ts(epoch), "tool": payload["tool_name"],
             **identity(main, session, project, kind)}
    owner, stored = entry["lock_task"] or fc.UNTASKED, False
    for checkout, paths in checkouts.items():
        name = record_name(kind, session, checkout)

        def add(old, checkout=checkout, paths=paths, name=name):
            return merge(old, session, checkout, paths, entry, name, kind)
        # A record that is busy or damaged must not cost the other checkout's.
        try:
            fc.update_json(main, owner, name, add, timeout_s=STORE_TIMEOUT_S)
            stored = True
        except (fc.ClaimStoreError, OSError) as exc:
            _not_recorded(exc, checkout)
    return owner if stored else ""


# --- lookup: observed edits -----------------------------------------------------------


def observations_for_path(root, checkout, path):
    """(rows, gaps). A damaged record is a gap as a whole."""
    records, gaps = fc.list_records(root, prefix=PREFIX)
    rows = []
    for rec in records:
        problem = record_problem(rec["owner"], rec["name"], rec["data"])
        if problem:
            gaps.append({"owner": rec["owner"], "name": rec["name"],
                         "reason": "invalid_record:%s" % problem})
        elif rec["checkout"] == checkout and path in rec["data"]["paths"]:
            rows.append({**rec["data"]["paths"][path], "agent": rec["data"]["agent"],
                         "session": rec["data"]["session"]})
    return sorted(rows, key=lambda r: r["at"], reverse=True), gaps


def _epoch(ts):
    return datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(
        tzinfo=datetime.timezone.utc).timestamp()


_NO_ANSWER = {
    "same_second": "a lock changed in the same second",
    "unordered": "the lock history is not in time order",
    "before_history": "the lock history does not go back that far",
    "unreadable": "the lock history could not be read",
    "no_ref": "there is no lock history here",
}
_NO_LOCK = {
    "delivery_unverified": "the edit hook was not installed exactly as shipped",
    "no_agent": "the agent's process could not be identified",
    "shared_service": "the session runs in a shared Codex service, not in its own process",
    "host_unknown": "this machine's name is unknown",
}


def name_task(obs, offline, fetched, fetch_problem=None):
    """(level, task, reason) for one observation.

    `offline` and `fetched` are LockHistory objects or None. `fetch_problem` is
    None when no fetch was asked for. Levels: confirmed, probably, "".
    """
    if obs["lock_state"] in _NO_LOCK or obs["start_kind"] != "proc":
        return "", "", _NO_LOCK.get(obs["lock_state"], _NO_LOCK["no_agent"])
    when = int(_epoch(obs["at"]))
    state, tasks, source = "no_ref", [], None
    if fetched is not None:
        state, tasks = fetched.tasks(obs, when)
        source = "remote"
        if state == "unreadable":
            fetch_problem, source = "the remote lock history could not be read", None
    if source is None and offline is not None:
        state, tasks = offline.tasks(obs, when)
        source = "local"
    if state != "read":
        why = _NO_ANSWER[state] + ("; " + fetch_problem if fetch_problem else "")
        if not obs["lock_task"]:
            return "", "", why + "; no single lock was seen at the edit"
        return "probably", obs["lock_task"], why + "; this is the lock seen at the edit"
    if len(tasks) != 1 or not _TASK_RE.fullmatch(tasks[0]):
        return "", "", "it held several task locks" if len(tasks) > 1 \
            else "it held no task lock at the time"
    task = tasks[0]
    if source != "remote":
        return "probably", task, "remote locks not checked (use --fetch)" \
            if fetch_problem is None else fetch_problem
    if obs["lock_task"] != task:
        return "probably", task, "this checkout did not show that lock at the edit"
    if obs["session_task"] != task:
        return "probably", task, "the session record names t%s" % obs["session_task"] \
            if obs["session_task"] else "no session record names the task"
    return "confirmed", task, ""


def liveness(obs):
    if not obs["pid"] or not obs["host"] or obs["host"] != this_host():
        return "not known if still running"
    import parallel_admission_collect as pac
    return {"alive": "still running", "dead": "ended"}.get(
        pac.lock_holder_liveness(obs["pid"], obs["start"], obs["start_kind"] or "proc"),
        "not known if still running")


# --- lookup: declarations, Git ----------------------------------------------------------


def declared_text(row):
    """The strength of one declaration in words. Only `approved` is a target."""
    if row["state"] == "approved":
        return "approved target"
    reason = row["reason"] or ""
    if row["origin"] == "runtime":
        why = "added while working, not in the plan"
    elif reason == "plan_missing":
        why = "its plan file is gone"
    elif reason == "section_changed":
        why = "the plan's file list has changed since"
    elif "approval_unverified" in reason:
        why = "was approved, but the plan has changed since" if row["approved_at"] \
            else "never approved"
    else:
        why = reason or "not approved"
    return "proposed: " + why


def git_state(checkout, path):
    """What Git says about one exact file now, or None when Git cannot say."""
    out = git(checkout, "status", "--porcelain=v1", "-z", "--no-renames",
              "--untracked-files=all", "--ignore-submodules=all", "--", path)
    if out is None:
        return None
    # One path can have two records: removed from the index, but still on disk.
    states = [row[:2].decode("ascii", "replace") for row in out.split(b"\0")
              if row[3:] == os.fsencode(path)]
    if out and not states:
        return "a directory now"
    if states:
        untracked = "??" in states
        states = [xy for xy in states if xy != "??"]
        if not states:
            return "new, not tracked"
        xy = states[0]
        if untracked:
            return "deletion staged, but the file is still there, not tracked"
        if "U" in xy or xy in ("AA", "DD"):
            return "in conflict"
        words = {"M": "modified", "A": "added", "D": "deleted", "T": "type changed"}
        staged, tree = words.get(xy[0]), words.get(xy[1])
        if staged and tree:
            return "%s and staged, then %s again" % (staged, tree)
        return "%s, staged" % staged if staged else "%s, not staged" % (tree or "changed")
    tracked = git(checkout, "ls-files", "-z", "--", path)
    if tracked is None:
        return None
    if tracked:
        return "no uncommitted change"
    return "ignored by Git" if os.path.lexists(os.path.join(checkout, path)) \
        else "does not exist"


def _worktrees(main):
    out = git(main, "worktree", "list", "--porcelain", "-z")
    if out is not None:
        blocks = [b.split(b"\0") for b in out.split(b"\0\0")]
    else:  # Git before 2.36 has no -z here
        out = git(main, "worktree", "list", "--porcelain")
        if out is None:
            return None
        blocks = [b.split(b"\n") for b in out.split(b"\n\n")]
    rows = []
    for block in blocks:
        got = {k: v for k, _, v in (os.fsdecode(x).partition(" ") for x in block if x)}
        if "worktree" in got:
            rows.append((got["worktree"], got.get("branch", "")))
    return rows


def _tree_task(main, top, branch):
    """The task a worktree belongs to, or "". A folder name alone proves nothing:
    the framework's own resolvers must confirm branch and location."""
    role = checkout_role(main, top)
    m = _TASK_BRANCH_RE.match(branch) if role in ("dedicated", "integration") else None
    if role == "integration" and not m:
        m = re.match(r"t(\d+)_", os.path.basename(top))
    return "t" + m.group(1) if m else ""


def overlap(main, checkout, path):
    """[(task or "?", text)] for other task worktrees where this path differs."""
    trees = _worktrees(main)
    if trees is None:
        return [("?", "the list of worktrees could not be read")]
    head = _line(git(checkout, "rev-parse", "HEAD"))
    rows = []
    for where, branch in trees:
        real = os.path.realpath(where)
        if real in (main, checkout):
            continue
        if not branch.startswith("refs/heads/aitask/") \
                and not real.startswith(os.path.join(main, "aiwork") + "/"):
            continue
        shown = os.path.relpath(real, main) if real.startswith(main + "/") else real
        top = _line(git(real, "rev-parse", "--show-toplevel")) if os.path.isdir(real) else None
        dirty = git_state(real, path) if top and os.path.realpath(top) == real else None
        base = _line(git(main, "merge-base", head, branch)) if head and branch else None
        diff = git(main, "diff-tree", "-r", "-z", "--name-only", "--no-renames",
                   base, branch, "--", path) if base else None
        found = []
        if dirty not in (None, "no uncommitted change", "ignored by Git", "does not exist"):
            found.append("uncommitted change")
        if diff:
            found.append("changed")
        if not found and dirty is not None and diff is not None:
            continue
        who = _tree_task(main, real, branch) or "?"
        doubt = "; its task could not be confirmed" if who == "?" else ""
        if found:
            rows.append((who, "%s in %s (from Git, not an observed edit%s)"
                         % (" and ".join(sorted(found)), shown, doubt)))
        if dirty is None or diff is None:
            rows.append((who, "unknown: %s could not be fully read%s" % (shown, doubt)))
    return rows


# --- lookup: the answer --------------------------------------------------------------------


def shown(text):
    """File and session names are data: escape anything a terminal would act on."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii")
                   for c in str(text))


def session_label(agent, session):
    """Eight characters that tell sessions apart. A Codex id starts with the time,
    so two sessions started within a minute share its first eight."""
    return "…" + session[-8:] if agent == CODEX and len(session) > 8 else session[:8]


def ago(ts, now):
    try:
        s = int(now - _epoch(ts))
    except (TypeError, ValueError):
        return "at an unknown time"
    if s < 0:
        return "at a time in the future"
    for size, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if s >= size:
            return "%d %s ago" % (s // size, unit)
    return "less than a minute ago"


def lookup(project, cwd, path, fetch=False):
    """The lines `ait who-edits` prints. Writes nothing."""
    main = fc.resolve_root(project)
    if not path or "\0" in path:
        raise Usage("a file path is needed")
    target = os.path.join(cwd, path)
    if path.endswith("/") or os.path.isdir(target):
        raise Usage("%s is a directory; ask about one file" % shown(path))
    dest = resolve_destination(main, target)
    if dest["role"] == "outside":
        raise Usage("%s is not in this repository" % shown(path))
    if dest["role"] == "internal":
        raise Usage("%s belongs to Git or to the task data, which this does not cover"
                    % shown(path))
    checkout, rel = dest["checkout"], dest["path"]
    now = fc._now()
    out = ["%s   (checkout %s)" % (shown(rel), shown(checkout)),
           "Git now:  %s" % (git_state(checkout, rel) or "unknown (Git could not be read)"),
           "", "Observed edits"]

    rows, gaps = observations_for_path(main, checkout, rel)
    offline = fetched = problem = None
    if fetch:
        commit, problem = fetch_lock_commit(main)
        if commit:
            fetched = LockHistory(main, commit, online=True)
    commit = tracking_commit(main) if rows else ""
    if commit:
        offline = LockHistory(main, commit)
    for obs in rows:
        level, task, reason = name_task(obs, offline, fetched, problem if fetch else None)
        out.append("  %-6s %-10s %s, session %s, %s, %s" % (
            "t" + task if task else "no task", level, NAMES[obs["agent"]],
            shown(session_label(obs["agent"], obs["session"])), ago(obs["at"], now),
            liveness(obs)))
        if reason:
            out.append("         reason: %s" % reason)
    if not rows:
        out.append("  none recorded")
    if dest["role"] == "dedicated":
        out.append("  (edits in a task's own worktree are not recorded)")
    elif dest["role"] == "unknown":
        out.append("  (edits in this worktree are not recorded: its role is unknown)")

    out.append("Declared in plans")
    try:
        declared, d_gaps = fc.claims_for_path(main, rel)
    except ValueError:
        out.append("  cannot be checked: a plan cannot list this file name")
    else:
        for row in declared:
            text = declared_text(row)
            if row["entry_kind"] == "subtree":
                text += " (covers %s)" % shown(row["path"])
            if row["checkout"] != "unknown":
                text += " (checkout %s)" % shown(row["checkout"])
            out.append("  %-6s %s, declared %s" % ("t" + row["task"], text,
                                                   ago(row["declared_at"], now)))
        if any(r["checkout"] == "unknown" for r in declared):
            out.append("  (declarations do not record which checkout they mean)")
        if not declared:
            out.append("  none found")
        gaps += [{"owner": g["owner"], "name": g["record"], "reason": g["reason"]}
                 for g in d_gaps]

    out.append("Possible merge overlap")
    trees = overlap(main, checkout, rel)
    out += ["  %-6s %s" % (shown(who), shown(text)) for who, text in trees] or ["  none found"]

    unread = sorted({(g["owner"], g["name"], g["reason"]) for g in gaps})
    if unread:
        out.append("Could not be read")
        out += ["  %s/%s: %s" % tuple(map(shown, g)) for g in unread]
    out += ["", "Not covered: shell edits, other agents, sessions without the hook.",
            "No entry here does not mean the file is free. A commit of this file",
            "includes every session's changes in it."]
    return out


# --- entry points ------------------------------------------------------------------------------

WHO_USAGE = """Usage: ait who-edits [--fetch] -- <path>

Show who has been changing one file: edits seen by the opt-in hooks for Claude
Code (ait setup --with-edit-capture) and Codex (--with-codex-edit-capture), plan
declarations, its Git state, and other task worktrees that change it too.
Advisory and read-only.

  --fetch   also read the task locks on the remote (needed for "confirmed").
            Moves no ref. Without it nothing uses the network.
"""


def main_capture(project, kind):
    """Always 0 and silent on stdout: an edit must never fail because of this."""
    try:
        stamp = os.environ.get("AIT_EDIT_HOOK_AT", "").replace(",", ".")
        epoch = float(stamp) if re.fullmatch(r"\d+\.\d+", stamp) else None
        capture(sys.stdin.buffer.read(), project, epoch, kind)
    except Exception as exc:  # noqa: BLE001
        _not_recorded(exc)
    return 0


def main_lookup(project, cwd, argv):
    fetch, paths, literal = False, [], False
    for arg in argv:
        if literal or not arg.startswith("-"):
            paths.append(arg)
        elif arg == "--":
            literal = True
        elif arg == "--fetch":
            fetch = True
        elif arg in ("-h", "--help"):
            print(WHO_USAGE, end="")
            return 0
        else:
            sys.stderr.write("unknown option: %s\n%s" % (shown(arg), WHO_USAGE))
            return 2
    if len(paths) != 1:
        sys.stderr.write(WHO_USAGE)
        return 2
    try:
        lines = lookup(project, cwd, paths[0], fetch)
    except Usage as exc:
        sys.stderr.write("ait who-edits: %s\n" % exc)
        return 2
    except fc.ClaimStoreError as exc:
        sys.stderr.write("ait who-edits: %s\n" % shown(exc))
        return 1
    print("\n".join(lines))
    return 0


def main(argv):
    # From here on every child is offline, the shared helpers' own ones included.
    env = offline_env()
    os.environ.clear()
    os.environ.update(env)
    if len(argv) == 3 and argv[0] == "capture" and argv[2] in TOOLS:
        return main_capture(argv[1], argv[2])
    if len(argv) >= 3 and argv[0] == "lookup":
        return main_lookup(argv[1], argv[2], argv[3:])
    sys.stderr.write("usage: edit_observations.py capture <project> <agent> | "
                     "lookup <project> <cwd> [--fetch] -- <path>\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
