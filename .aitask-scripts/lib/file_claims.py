"""Declared file claims: list parser, claim store, read API and overlap scan.

An ADVISORY signal for agents sharing one checkout. Each running task declares
the files it will edit (a ``## Files to change`` list in its plan, plus runtime
``add``); ``scan`` compares the declarations of every live task and prints one
verdict per task. Nothing here blocks, sends keys or stops an agent.

The full contract -- list grammar, canonical paths, store layout, the generic
registry rules other features build on, the verdict table and the snapshot
rules -- lives in ``aidocs/framework/file_claims.md``. Keep the two in step.

Store: ``<main checkout>/.aitask-gates/<owner>/claims/<name>.json`` (gitignored).
``declared.json`` is this module's record; every other name belongs to whichever
feature writes it, through ``update_json``. This module never reads, rewrites or
deletes a record it does not own, except to list it (``list_records``).

Seams for tests: ``_now``, ``_GIT_STATUS``, ``_refresh_cmd``; liveness and host
come from ``parallel_admission_collect._LIVENESS`` / ``_LOCAL_HOST``.
"""

import argparse
import copy
import datetime
import math
import stat
import errno
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

_LIB_DIR = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS_DIR = os.path.dirname(_LIB_DIR)
for _p in (_LIB_DIR, _SCRIPTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bounded_run                                       # noqa: E402
import parallel_admission as pa                          # noqa: E402
import parallel_admission_collect as pac                 # noqa: E402
import workflow_phase                                    # noqa: E402
from parallel_admission_vocab import encode_path         # noqa: E402
from aitask_questions.projection import (                # noqa: E402
    CLOSING_HEADINGS, closed_plan_approved_text, normalize_bookkeeping)

SCHEMA = 1
DECLARED = "declared.json"
UNTASKED = "_untasked"
GATES_DIR = ".aitask-gates"
SNAPSHOT_NAME = ".claims-scan"
DEFAULT_REFRESH_TIMEOUT_S = 8
DEFAULT_WAIT_S = 2
_GIT_STATUS_TIMEOUT_S = 5

_OWNER_RE = re.compile(r"^(?:\d+(?:_\d+)?|_untasked)$")
_TASK_ID_RE = re.compile(r"^\d+(?:_\d+)?$")
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]*\.json$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")

_now = time.time


class ClaimStoreError(Exception):
    """Base class; ``reason`` is the CLAIMS_ERROR token."""
    reason = "store_error"


class ClaimStoreRefused(ClaimStoreError):
    reason = "refused"


class ClaimStoreBusy(ClaimStoreError):
    reason = "busy"


class ClaimStoreUnreadable(ClaimStoreError):
    reason = "unreadable"


class ClaimStoreConflict(ClaimStoreError):
    reason = "checkout_conflict"


class ClaimsUsage(Exception):
    """CLI misuse (exit 2)."""


# --- timestamps ---------------------------------------------------------------


def now_ts(epoch=None):
    """Fixed-width ISO-8601 UTC, so string order is time order."""
    t = _now() if epoch is None else epoch
    dt = datetime.datetime.fromtimestamp(t, datetime.timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def valid_ts(value):
    return isinstance(value, str) and bool(_TS_RE.match(value))


# --- canonical paths ----------------------------------------------------------


def _path_problem(p):
    if not p:
        return "empty"
    if p != p.strip():
        return "outer_whitespace"
    if _CTRL_RE.search(p):
        return "control_char"
    if p.startswith("/"):
        return "absolute"
    if ".." in p.split("/"):
        return "traversal"
    return None


def canonical_path(raw):
    """``(path, kind)`` with ``kind`` in ``file|subtree``; ``ValueError(reason)``.

    Validate, record the subtree marker, normalize lexically (no filesystem
    access), then validate the RESULT again with the same checks -- dropping a
    leading ``./`` can expose interior whitespace at an edge -- so every accepted
    path is accepted unchanged on a second pass.
    """
    if not isinstance(raw, str):
        raise ValueError("not_text")
    problem = _path_problem(raw)
    if problem:
        raise ValueError(problem)
    kind = "subtree" if raw.endswith("/") else "file"
    path = "/".join(s for s in raw.split("/") if s not in ("", "."))
    if not path:
        raise ValueError("whole_repository")
    problem = _path_problem(path)
    if problem:
        raise ValueError(problem)
    return path, kind


def display_path(path, kind):
    """The canonical spelling of an entry: a subtree keeps its trailing ``/``."""
    return path + "/" if kind == "subtree" else path


def _under(path, tree):
    return path == tree or path.startswith(tree + "/")


def intersection(a, b):
    """Overlap of two ``(path, kind)`` entries as ``(path, kind)``, or None."""
    (pa_, ka), (pb, kb) = a, b
    if ka == "file" and kb == "file":
        return a if pa_ == pb else None
    if ka == "file":
        return a if _under(pa_, pb) else None
    if kb == "file":
        return b if _under(pb, pa_) else None
    if _under(pa_, pb):
        return a
    if _under(pb, pa_):
        return b
    return None


# --- the list in a plan -------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})(?:[ \t]+(.*?))?[ \t]*#*[ \t]*$")
# No backtick may follow a backtick fence on its line: "```x```" is inline code.
_FENCE_RE = re.compile(r"^ {0,3}(`{3,}(?!.*`)|~{3,})")
_BULLET_RE = re.compile(r"^[ \t]*[-*][ \t]+(.*?)[ \t]*$")
_SPAN_RE = re.compile(r"(`+)(.+?)(?<!`)\1(?!`)")
_SECTION_TITLE = "Files to change"


def _lf(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _lines_outside_fences(text):
    """Yield ``(index, line, in_fence)`` for every line."""
    fence = None
    for i, line in enumerate(text.split("\n")):
        m = _FENCE_RE.match(line)
        if fence is None:
            if m:
                fence = (m.group(1)[0], len(m.group(1)))
                yield i, line, True
                continue
            yield i, line, False
        else:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] \
                    and line.strip() == m.group(1):
                fence = None
            yield i, line, True


def _is_section_heading(line):
    return re.match(r"^##[ \t]+Files to change[ \t]*$", line) is not None


def _ends_section(line):
    m = _HEADING_RE.match(line)
    return bool(m) and len(m.group(1)) <= 2


def parse_files_section(text):
    """Parse the ``## Files to change`` list.

    Returns ``{state, reason, entries, section_text}`` where ``state`` is
    ``absent|declared|malformed`` and each entry is ``{path, kind, new}``.
    Only a section whose sole bullet is ``none`` declares zero entries; any
    other section with zero recognised entries is ``malformed``/``empty_section``.

    Line endings are normalized first (CRLF and lone CR become LF), so a CRLF
    or mixed-ending plan has the same structure as its LF spelling. Only the
    structural parse sees this; the approval digest is over the plan's bytes.
    """
    text = _lf(text)
    lines = text.split("\n")
    starts = [i for i, line, fenced in _lines_outside_fences(text)
              if not fenced and _is_section_heading(line)]
    if not starts:
        return {"state": "absent", "reason": None, "entries": [], "section_text": None}
    if len(starts) > 1:
        return {"state": "malformed", "reason": "two_sections", "entries": [],
                "section_text": None}
    start = starts[0]
    end = len(lines)
    for i, line, fenced in _lines_outside_fences(text):
        if i > start and not fenced and _ends_section(line):
            end = i
            break
    section_lines = lines[start:end]
    section_text = "\n".join(section_lines)

    entries = {}
    order = []
    nones = 0
    others = 0
    rejected = []
    body = "\n".join(section_lines[1:])
    for _i, line, fenced in _lines_outside_fences(body):
        if fenced:
            continue
        m = _BULLET_RE.match(line)
        if not m:
            continue
        content = m.group(1)
        if content.lower() == "none":
            nones += 1
            continue
        others += 1
        span = _SPAN_RE.search(content)
        if not span:
            rejected.append("bullet_without_path")
            continue
        try:
            path, kind = canonical_path(span.group(2))
        except ValueError as exc:
            rejected.append("bad_path:%s" % exc)
            continue
        new = re.search(r"\(new\)", content[span.end():], re.I) is not None
        prev = entries.get(path)
        if prev is None:
            entries[path] = {"path": path, "kind": kind, "new": new}
            order.append(path)
        else:
            if kind == "subtree":
                prev["kind"] = "subtree"
            prev["new"] = prev["new"] or new

    def out(state, reason, ents):
        return {"state": state, "reason": reason, "entries": ents,
                "section_text": section_text}

    if nones and others:
        return out("malformed", "none_with_entries", [])
    if nones > 1:
        return out("malformed", "none_twice", [])
    if nones == 1:
        return out("declared", None, [])
    if not order:
        return out("malformed", "empty_section", [])
    if rejected:
        return out("malformed", rejected[0], [entries[p] for p in order])
    return out("declared", None, [entries[p] for p in order])


def planned_worktree(text):
    """The plan header's ``Worktree:`` value (intent only), or None."""
    lines = _lf(text).split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            return None
        if line.startswith("Worktree:"):
            value = line[len("Worktree:"):].strip()
            return value or None
    return None


def _sha(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def plan_digest(plan_bytes):
    return _sha(normalize_bookkeeping(plan_bytes))


def section_digest(sec):
    """Digest of the section text under the same bookkeeping rule as approval,
    so ticking a checkbox bullet in the list never makes a claim stale."""
    if sec["section_text"] is None:
        return None
    return _sha(normalize_bookkeeping(sec["section_text"].encode("utf-8")))


# --- the store ----------------------------------------------------------------


def resolve_root(start=".", *, timeout=None, cancelled=None, grace=None, may_start=None):
    """The main checkout of the repository holding ``start``, or raise.

    With any of the optional arguments the lookup is one killable process group
    (bounded_run): at most ``timeout`` s, stopped early once ``cancelled()``, and
    killed within ``grace`` s. A cancelled lookup raises like a failed one.
    ``may_start`` is asked once, right before the process starts; when it says no,
    the refusal is ``not_started``.
    """
    script = os.path.join(_LIB_DIR, "data_symlinks.sh")
    cmd = 'source "$1" && ait_main_worktree_root "$2" --same-repo && printf %s "$AIT_WT_MAIN_ROOT"'
    argv = ["bash", "-c", cmd, "_", script, start]
    try:
        if timeout is None and cancelled is None and grace is None and may_start is None:
            p = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        elif cancelled is not None and cancelled():
            raise ClaimStoreRefused("no_main_root")
        else:
            p = bounded_run.run_bounded(argv, 10 if timeout is None else timeout,
                                        cancelled=cancelled, grace=grace,
                                        may_start=may_start, decode_errors="surrogateescape")
            p.stdout.encode("utf-8")   # refuses a path that is not UTF-8
    except bounded_run.NotStarted:
        raise ClaimStoreRefused("not_started")
    except (OSError, subprocess.TimeoutExpired, bounded_run.Cancelled, UnicodeEncodeError):
        raise ClaimStoreRefused("no_main_root")
    if p.returncode != 0 or not p.stdout:
        raise ClaimStoreRefused("no_main_root")
    return p.stdout


def _check_component(path):
    """Refuse a symlink at ``path``; return True when it exists.

    Only a missing path is "absent". Any other failure to look (a directory
    above it that cannot be searched, say) is ``ClaimStoreUnreadable``: an
    inaccessible store must never read as an empty one.
    """
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    except NotADirectoryError:
        raise ClaimStoreRefused("not_a_directory:%s" % os.path.basename(path))
    except OSError as exc:
        raise ClaimStoreUnreadable("inaccessible:%s:%s" % (os.path.basename(path),
                                                           type(exc).__name__))
    import stat as _stat
    if _stat.S_ISLNK(st.st_mode):
        raise ClaimStoreRefused("symlink:%s" % os.path.basename(path))
    return True


def _check_owner(owner):
    if not isinstance(owner, str) or not _OWNER_RE.match(owner):
        raise ClaimStoreRefused("bad_owner")


def _check_name(name):
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ClaimStoreRefused("bad_name")


def _gates_dir(root, create):
    path = os.path.join(str(root), GATES_DIR)
    if not _check_component(path):
        if not create:
            return None
        try:
            os.mkdir(path)
        except FileExistsError:
            pass
        except OSError as exc:
            raise ClaimStoreUnreadable("store_uncreatable:%s" % type(exc).__name__)
        _check_component(path)
    return path


def claims_dir(root, owner, create=False):
    """``<root>/.aitask-gates/<owner>/claims``; None when absent and not created."""
    _check_owner(owner)
    cur = _gates_dir(root, create)
    if cur is None:
        return None
    for part in (owner, "claims"):
        cur = os.path.join(cur, part)
        if not _check_component(cur):
            if not create:
                return None
            try:
                os.mkdir(cur)
            except FileExistsError:
                pass
            _check_component(cur)
    return cur


def validate_checkout(value):
    """True for the literal ``unknown`` or an absolute, normalized path."""
    if value == "unknown":
        return True
    if not isinstance(value, str) or not value or _CTRL_RE.search(value):
        return False
    if not value.startswith("/") or ".." in value.split("/"):
        return False
    return os.path.normpath(value) == value


def _open_lock(path):
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    try:
        return os.open(path, flags, 0o644)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ClaimStoreRefused("symlink:%s" % os.path.basename(path))
        raise ClaimStoreRefused("lock_unavailable")


def _acquire(fd, timeout_s):
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise ClaimStoreBusy("busy")
            time.sleep(0.02)


class _NotRegular(Exception):
    """The path is not a regular file, or is larger than the caller's cap."""


def _read_regular(path, max_bytes):
    """Bytes of the regular file at ``path``, read without following a final
    symlink and without blocking. Raises ``FileNotFoundError`` when absent,
    ``_NotRegular`` for a FIFO, device, directory or an over-cap file, and
    ``OSError`` for any other failure. Shared by record and snapshot reads."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise _NotRegular("symlink")
        raise
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise _NotRegular("not_regular_file")
        chunks, size = [], 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                return b"".join(chunks)
            size += len(chunk)
            if size > max_bytes:
                raise _NotRegular("too_large")
            chunks.append(chunk)
    finally:
        os.close(fd)


_RECORD_MAX_BYTES = 16 * 1024 * 1024


def _read_json_file(path):
    """``(exists, value)``; raises ClaimStoreUnreadable on unreadable/invalid."""
    if not _check_component(path):
        return False, None
    try:
        raw = _read_regular(path, _RECORD_MAX_BYTES)
    except FileNotFoundError:
        return False, None
    except _NotRegular as exc:
        if str(exc) == "symlink":
            raise ClaimStoreRefused("symlink:%s" % os.path.basename(path))
        raise ClaimStoreUnreadable(str(exc))
    except OSError:
        raise ClaimStoreUnreadable("unreadable")
    try:
        return True, json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ClaimStoreUnreadable("invalid_json")


def _atomic_write(directory, target, data):
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _dump(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def update_json(root, owner, name, fn, timeout_s=5):
    """Locked read-modify-write of one record file; returns the new value.

    ``fn(old) -> new``: ``old`` is None for a missing file; returning None
    removes the file. ``new`` must be a JSON object with a valid top-level
    ``checkout``, and an existing record's checkout can never change
    (``ClaimStoreConflict``): one record file holds exactly one checkout key.
    Touches only the one named file and its lock. A value whose serialized
    form exceeds the reader's limit (16 MiB) is refused (``too_large``).
    """
    _check_name(name)
    d = claims_dir(root, owner, create=True)
    target = os.path.join(d, name)
    fd = _open_lock(os.path.join(d, ".%s.lock" % name))
    try:
        _acquire(fd, timeout_s)
        exists, old = _read_json_file(target)
        if exists and not isinstance(old, dict):
            # ``fn`` receives None only for a missing file: a stored ``null`` or
            # list is a damaged record, kept as it is.
            raise ClaimStoreUnreadable("invalid_record:not_object")
        # The key is captured before fn runs and fn gets its own copy, so a
        # callback that edits ``old`` in place cannot move the record.
        orig_key = old.get("checkout") if isinstance(old, dict) else None
        new = fn(copy.deepcopy(old))
        if new is None:
            if exists:
                os.unlink(target)
            return None
        if not isinstance(new, dict) or not validate_checkout(new.get("checkout")):
            raise ClaimStoreRefused("bad_checkout")
        if validate_checkout(orig_key) and orig_key != new["checkout"]:
            raise ClaimStoreConflict("checkout_conflict")
        data = _dump(new)
        if len(data) > _RECORD_MAX_BYTES:
            # The reader refuses anything larger, so writing it would make the
            # record unreadable (and every later update fail). Existing bytes stay.
            raise ClaimStoreRefused("too_large")
        _atomic_write(d, target, data)
        return new
    finally:
        os.close(fd)


def _list_owners(root):
    """``(owner names, gap reason or None)``. A missing store is empty; an
    unreadable one is a gap, never an empty listing."""
    base = os.path.join(str(root), GATES_DIR)
    try:
        if not _check_component(base):
            return [], None
    except ClaimStoreError as exc:
        return [], str(exc)
    try:
        return sorted(os.listdir(base)), None
    except FileNotFoundError:
        return [], None
    except OSError as exc:
        return [], "unreadable_store:%s" % type(exc).__name__


def list_records(root, owner=None, checkout=None, prefix=None):
    """``(records, gaps)`` over every record file; never writes.

    Records are ``{owner, name, checkout, data}`` with ``data`` verbatim. Given
    ``checkout``, only records keyed by it or by ``unknown`` are returned.
    """
    records, gaps = [], []
    owners, store_gap = _list_owners(root)
    if store_gap:
        gaps.append({"owner": "-", "name": "-", "reason": store_gap})
    for own in owners:
        if not _OWNER_RE.match(own) or (owner is not None and own != owner):
            continue
        try:
            d = claims_dir(root, own)
        except ClaimStoreError as exc:
            gaps.append({"owner": own, "name": "-", "reason": str(exc)})
            continue
        if d is None:
            continue
        try:
            names = sorted(os.listdir(d))
        except OSError:
            gaps.append({"owner": own, "name": "-", "reason": "unreadable_dir"})
            continue
        for name in names:
            if not _NAME_RE.match(name) or (prefix and not name.startswith(prefix)):
                continue
            try:
                _exists, data = _read_json_file(os.path.join(d, name))
            except ClaimStoreError as exc:
                gaps.append({"owner": own, "name": name, "reason": str(exc)})
                continue
            if not isinstance(data, dict) or not validate_checkout(data.get("checkout")):
                gaps.append({"owner": own, "name": name, "reason": "no_checkout"})
                continue
            if checkout is not None and data["checkout"] not in (checkout, "unknown"):
                continue
            records.append({"owner": own, "name": name, "checkout": data["checkout"],
                            "data": data})
    return records, gaps


# --- declarations ---------------------------------------------------------------


def _check_task_id(task_id):
    if not isinstance(task_id, str) or not _TASK_ID_RE.match(task_id):
        raise ClaimsUsage("bad_task_id")


def _plan_for(root, task_id):
    path = pac.plan_path_for(root, task_id)
    if path is None:
        raise ClaimsUsage("no_plan")
    return path


def _resolver(root):
    try:
        tracked, dirs, records = pac.resolve_corpora(root)
    except Exception:
        return set(), set()
    return tracked, dirs


def _resolved(entry, tracked, dirs):
    if entry["new"]:
        return True
    if entry["kind"] == "file":
        return entry["path"] in tracked
    return entry["path"] in dirs


def _resolve_section(sec, tracked, dirs):
    """``(entries with resolved, state, reason)`` for a parsed section.

    The one rule shared by ``declare`` and ``candidate_intent``: an entry
    resolves when it is tracked (a tracked dir for a subtree) or marked
    ``(new)``; one unresolved entry turns a ``declared`` section ``partial``.
    """
    out, unresolved = [], 0
    for e in sec["entries"]:
        ok = _resolved(e, tracked, dirs)
        unresolved += 0 if ok else 1
        out.append(dict(e, resolved=ok))
    if sec["state"] == "declared":
        if unresolved:
            return out, "partial", "unresolved:%d" % unresolved
        return out, "declared", None
    return out, sec["state"], sec["reason"]


def declare(root, task_id, approved=False, plan_bytes=None, plan_path=None):
    """Write ``declared.json`` from the plan list; returns the record.

    The plan is read ONCE (or taken from ``plan_bytes``); that one buffer is
    parsed and digested. Without ``approved`` the approval fields are never
    touched: already-approved entries the plan still lists stay approved,
    new ones are proposed. With ``approved`` every plan entry becomes approved
    and the approval digest is stamped from the same buffer.

    A runtime entry (from ``add``) stays ``origin: runtime`` until an approved
    declare lists it. A plain declare of a draft that lists it leaves it
    runtime, so reverting the draft never drops it.
    """
    _check_task_id(task_id)
    if plan_path is None:
        plan_path = _plan_for(root, task_id)
    if plan_bytes is None:
        try:
            with open(plan_path, "rb") as fh:
                plan_bytes = fh.read()
        except OSError:
            raise ClaimsUsage("plan_unreadable")
    text = plan_bytes.decode("utf-8", errors="replace")
    sec = parse_files_section(text)
    tracked, dirs = _resolver(root)
    resolved_entries, sec_state, sec_reason = _resolve_section(sec, tracked, dirs)
    stamp = now_ts()
    rel_plan = os.path.relpath(os.path.abspath(plan_path), os.path.abspath(str(root)))

    def fn(old):
        _require_valid(root, old, task_id, rel_plan, plan_bytes)
        old = old if isinstance(old, dict) else {}
        old_entries = {e.get("path"): e for e in old.get("entries") or []
                       if isinstance(e, dict)}
        entries, listed = [], set()
        for e in resolved_entries:
            prev = old_entries.get(e["path"]) or {}
            if prev.get("origin") == "runtime" and prev.get("kind") != e["kind"]:
                # A runtime entry and the plan name the same path with different
                # scopes. Neither may silently replace the other: a draft must
                # not change runtime scope, and an approval must not drop the
                # file it lists. Refused under the lock; the record is unchanged.
                raise ClaimStoreRefused("kind_conflict:%s" % e["path"])
            runtime = prev.get("origin") == "runtime" and not approved
            if runtime:
                state = "proposed"
            elif approved:
                state = "approved"
            else:
                state = "approved" if prev.get("state") == "approved" else "proposed"
            kind = e["kind"]
            entries.append({
                "path": e["path"], "kind": kind, "state": state,
                "origin": "runtime" if runtime else "plan",
                "resolved": e["resolved"], "new": e["new"],
                "declared_at": prev.get("declared_at") if valid_ts(prev.get("declared_at")) else stamp,
            })
            listed.add(e["path"])
        for path, prev in old_entries.items():
            if path not in listed and prev.get("origin") == "runtime":
                entries.append(prev)
        state, reason = sec_state, sec_reason
        rec = {
            "schema": SCHEMA, "kind": "declared", "task": task_id, "plan": rel_plan,
            "section_digest": section_digest(sec),
            "planned_worktree": planned_worktree(text),
            "written_at": stamp,
            "approved_at": old.get("approved_at"),
            "approved_plan_digest": old.get("approved_plan_digest"),
            "checkout": "unknown", "state": state, "reason": reason, "entries": entries,
        }
        if approved:
            rec["approved_at"] = stamp
            rec["approved_plan_digest"] = plan_digest(plan_bytes)
        return rec

    return update_json(root, task_id, DECLARED, fn)


def add(root, task_id, paths):
    """Add runtime entries (``proposed``/``runtime``). Never edits the plan."""
    _check_task_id(task_id)
    canon = []
    for raw in paths:
        try:
            canon.append(canonical_path(raw))
        except ValueError as exc:
            raise ClaimsUsage("bad_path:%s" % exc)
    if not canon:
        raise ClaimsUsage("no_paths")
    stamp = now_ts()

    def fn(old):
        _require_valid(root, old, task_id)
        if not isinstance(old, dict):
            old = {"schema": SCHEMA, "kind": "declared", "task": task_id, "plan": None,
                   "section_digest": None, "planned_worktree": None,
                   "approved_at": None, "approved_plan_digest": None,
                   "checkout": "unknown", "state": "absent", "reason": None,
                   "entries": []}
        entries = [e for e in old.get("entries") or [] if isinstance(e, dict)]
        by_path = {e.get("path"): e for e in entries}
        for path, kind in canon:
            prev = by_path.get(path)
            if prev is not None:
                if kind == "subtree" and prev.get("kind") != "subtree":
                    if prev.get("origin") == "plan":
                        # The plan's file entry (possibly approved) is kept as it
                        # is: a broader scope needs a revised plan, never a
                        # runtime entry that would lower its confirmed overlaps.
                        raise ClaimsUsage("widens_plan_entry:%s" % path)
                    prev["kind"] = "subtree"
                continue
            e = {"path": path, "kind": kind, "state": "proposed", "origin": "runtime",
                 "resolved": True, "new": False, "declared_at": stamp}
            entries.append(e)
            by_path[path] = e
        old["entries"] = entries
        old["written_at"] = stamp
        return old

    update_json(root, task_id, DECLARED, fn)
    return [display_path(p, k) for p, k in canon]


def clear(root, task_id, timeout_s=5):
    """Remove ``declared.json`` under its own lock and nothing else."""
    _check_task_id(task_id)
    d = claims_dir(root, task_id)
    if d is None:
        return "absent"
    fd = _open_lock(os.path.join(d, ".%s.lock" % DECLARED))
    try:
        _acquire(fd, timeout_s)
        target = os.path.join(d, DECLARED)
        if not _check_component(target):
            return "absent"
        os.unlink(target)
        return "removed"
    finally:
        os.close(fd)


# --- reading ----------------------------------------------------------------------


def _claim(task_id, state, reason=None, record=None, entries=(), approved=False):
    rec = record or {}
    return {
        "task": task_id, "state": state, "reason": reason, "entries": list(entries),
        "approved": approved, "record": record,
        "approved_at": rec.get("approved_at"), "written_at": rec.get("written_at"),
        "checkout": rec.get("checkout", "unknown"),
        "planned_worktree": rec.get("planned_worktree"),
    }


_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_ENTRY_KEYS = {"path", "kind", "state", "origin", "resolved", "new", "declared_at"}


def _plan_rel_ok(value):
    if not isinstance(value, str) or not value or value.startswith("/") \
            or _CTRL_RE.search(value):
        return False
    return ".." not in value.split("/")


def _record_problem(rec, task_id):
    """Why a ``declared.json`` value is not a well-formed declaration, or None.

    Every field the readers rely on is checked for presence and type; one bad
    entry makes the whole record invalid rather than being skipped, so a
    damaged record can never read as a smaller (or empty) declaration.
    """
    if not isinstance(rec, dict):
        return "not_object"
    if rec.get("kind") != "declared" or rec.get("schema") != SCHEMA:
        return "bad_kind"
    if rec.get("task") != task_id:
        return "bad_task"
    if rec.get("checkout") != "unknown":
        return "bad_checkout"
    plan = rec.get("plan")
    if plan is not None and not _plan_rel_ok(plan):
        return "bad_plan"
    for key in ("section_digest", "approved_plan_digest"):
        v = rec.get(key)
        if v is not None and not (isinstance(v, str) and _HEX64_RE.match(v)):
            return "bad_%s" % key
    for key in ("approved_at", "written_at"):
        v = rec.get(key)
        if v is not None and not valid_ts(v):
            return "bad_%s" % key
    if rec.get("planned_worktree") is not None and not isinstance(rec["planned_worktree"], str):
        return "bad_planned_worktree"
    if rec.get("state") not in ("declared", "partial", "malformed", "absent"):
        return "bad_state"
    if rec.get("reason") is not None and not isinstance(rec["reason"], str):
        return "bad_reason"
    if plan is None and (rec["state"] != "absent" or rec.get("section_digest") is not None):
        return "no_plan_but_declared"
    entries = rec.get("entries")
    if not isinstance(entries, list):
        return "bad_entries"
    seen = set()
    for e in entries:
        if not isinstance(e, dict) or not _ENTRY_KEYS <= set(e):
            return "bad_entry"
        if e["kind"] not in ("file", "subtree") or not isinstance(e["path"], str):
            return "bad_entry"
        try:
            if canonical_path(display_path(e["path"], e["kind"])) != (e["path"], e["kind"]):
                return "bad_entry_path"
        except ValueError:
            return "bad_entry_path"
        if e["state"] not in ("approved", "proposed") \
                or e["origin"] not in ("plan", "runtime") \
                or not isinstance(e["resolved"], bool) or not isinstance(e["new"], bool) \
                or not valid_ts(e["declared_at"]):
            return "bad_entry"
        if e["origin"] == "runtime" and e["state"] != "proposed":
            return "approved_runtime_entry"
        if plan is None and e["origin"] != "runtime":
            return "plan_entry_without_plan"
        if e["path"] in seen:
            return "duplicate_entry"
        seen.add(e["path"])
    return None


def _adds_a_section(suffix):
    """Does the text after the approved plan hold a first- or second-level
    heading, outside real fences, that is not one of the closing ones?

    plan_closed ends a fence at any marker and sees no indented heading, so it
    can take such a section for sample code or prose. A second file list counts
    inside a fence too: a fence in a list item can be misread here as well.
    """
    for _i, line, fenced in _lines_outside_fences(_lf(suffix)):
        heading = re.sub(r"^ {1,3}", "", line)
        if _is_section_heading(heading):
            return True
        if not fenced and _ends_section(heading) \
                and heading.rstrip() not in CLOSING_HEADINGS:
            return True
    return False


def _plan_view(rec, buf):
    """``(section, matches, approval_ok)`` of a record against its plan's bytes.

    ``matches``: the plan still has the section the record was declared from.
    ``approval_ok``: the plan is the approved one, ticked checkboxes aside,
    followed at most by the workflow's closing sections. This reads an approval
    that is already recorded; it never makes one.
    """
    sec = parse_files_section(buf.decode("utf-8", errors="replace"))
    matches = section_digest(sec) == rec.get("section_digest")
    digest = rec.get("approved_plan_digest")
    if not digest:
        return sec, matches, False
    if digest == plan_digest(buf):
        return sec, matches, True
    approved = closed_plan_approved_text(digest, buf)
    if approved is None or _adds_a_section(
            normalize_bookkeeping(buf)[len(approved):].decode("utf-8", errors="replace")):
        return sec, matches, False
    if not matches:
        # When the list ends the approved plan, the closing sections change the
        # blank lines after it. The list itself must still be the same one.
        old = parse_files_section(approved.decode("utf-8", errors="replace"))
        if section_digest(old) == rec.get("section_digest") and all(
                old[key] == sec[key] for key in ("state", "reason", "entries")):
            sec, matches = old, True
    return sec, matches, True


def _damage(root, rec, task_id, plan_rel=None, plan_bytes=None):
    """Why ``rec`` is damaged, by the rule ``read_claim`` applies, or None.

    Structure first; then, when the recorded plan still has the recorded
    section digest, agreement with that section. A plan whose section has
    changed (or is gone) is a stale claim, not damage, so redeclaring it is
    allowed. A plan that exists but cannot be read gives
    ``plan_unreadable:<Type>`` (reported separately, not as damage).
    """
    problem = _record_problem(rec, task_id)
    if problem:
        return problem, None
    recorded = rec.get("plan")
    if not recorded:
        return None, None
    if plan_bytes is not None and plan_rel == recorded:
        buf = plan_bytes  # the writer's own buffer of the same plan: no reread
    else:
        try:
            with open(os.path.join(str(root), recorded), "rb") as fh:
                buf = fh.read()
        except FileNotFoundError:
            return None, None
        except OSError as exc:
            return None, "plan_unreadable:%s" % type(exc).__name__
    sec, matches, _ = _plan_view(rec, buf)
    if not matches:
        return None, None
    return _plan_consistency_problem(rec, sec), None


def _require_valid(root, old, task_id, plan_rel=None, plan_bytes=None):
    """Inside a writer's lock: refuse to rewrite a damaged declaration. The
    file is left byte-identical; ``clear`` stays available to recover."""
    if old is None:
        return
    problem, _ = _damage(root, old, task_id, plan_rel, plan_bytes)
    if problem:
        raise ClaimStoreUnreadable("invalid_record:%s" % problem)


def _plan_consistency_problem(rec, sec):
    """Why a record whose section digest matches the plan disagrees with the
    section it was declared from, or None. Checked only on a digest match."""
    want_state = {"declared": ("declared", "partial"), "malformed": ("malformed",),
                  "absent": ("absent",)}[sec["state"]]
    if rec["state"] not in want_state:
        return "state_mismatch"
    by_path = {e["path"]: e for e in rec["entries"]}
    listed = {e["path"] for e in sec["entries"]}
    unresolved = 0
    for e in sec["entries"]:
        got = by_path.get(e["path"])
        if got is None:
            return "entry_missing"
        if got["origin"] == "plan" and got["kind"] != e["kind"]:
            return "entry_kind_mismatch"
        if got["new"] != e["new"]:
            return "entry_new_mismatch"
        unresolved += 0 if got["resolved"] else 1
    if sec["state"] == "declared":
        # The stored state must follow the stored resolution flags; resolution
        # itself is not re-run on a read.
        if rec["state"] != ("partial" if unresolved else "declared"):
            return "resolution_state_mismatch"
    for e in rec["entries"]:
        if e["origin"] == "plan" and e["path"] not in listed:
            return "entry_not_in_plan"
    return None


def read_claim(root, task_id):
    """The effective claim of one task; never writes.

    ``state``: ``declared|partial|absent|stale|malformed|unreadable``. Entries
    read ``approved`` only while the plan is still the approved one: its
    normalized digest equals the approval digest, or only the workflow's closing
    sections follow the text that has it (``_plan_view``). Otherwise they all
    read ``proposed`` (``approval_unverified``).
    ``approved`` is True only for a ``declared`` claim whose every entry reads
    approved (a sole ``none`` counts).
    """
    try:
        d = claims_dir(root, task_id)
        if d is None:
            return _claim(task_id, "absent", "no_declaration")
        exists, rec = _read_json_file(os.path.join(d, DECLARED))
    except ClaimStoreError as exc:
        return _claim(task_id, "unreadable", str(exc))
    if not exists:
        return _claim(task_id, "absent", "no_declaration")
    problem = _record_problem(rec, task_id)
    if problem:
        return _claim(task_id, "unreadable", "invalid_record:%s" % problem)
    entries = [dict(e) for e in rec["entries"]]
    state = rec["state"]
    reason = rec.get("reason")
    approval_ok = False
    plan_rel = rec.get("plan")
    if plan_rel:
        try:
            with open(os.path.join(str(root), plan_rel), "rb") as fh:
                buf = fh.read()
        except FileNotFoundError:
            buf = None
        except OSError as exc:
            return _claim(task_id, "unreadable",
                          "plan_unreadable:%s" % type(exc).__name__, rec)
        if buf is None:
            state, reason = "stale", "plan_missing"
        else:
            sec, matches, approval_ok = _plan_view(rec, buf)
            if not matches:
                state, reason = "stale", "section_changed"
            else:
                problem = _plan_consistency_problem(rec, sec)
                if problem:
                    return _claim(task_id, "unreadable",
                                  "invalid_record:%s" % problem, rec)
    if state in ("stale", "malformed", "absent") or not approval_ok:
        for e in entries:
            e["state"] = "proposed"
        if state in ("declared", "partial") and not approval_ok:
            reason = reason or "approval_unverified"
            if reason != "approval_unverified":
                reason = "%s;approval_unverified" % reason
    approved = state == "declared" and approval_ok and all(
        e.get("state") == "approved" for e in entries)
    if state == "declared" and approval_ok and not approved:
        reason = reason or "runtime_proposed"
    return _claim(task_id, state, reason, rec, entries, approved)


def candidate_intent(root, plan_file, task_id=None):
    """A plan's list as ``proposed``/``plan`` entries, for a pre-implementation
    check; with ``task_id`` that task's runtime entries are merged as proposed.

    Plan entries are parsed and resolved exactly as ``declare`` does
    (``_resolve_section``), so ``state`` and each entry's ``resolved`` agree with
    what a declaration of the same plan would record; they never depend on the
    store. ``runtime_gap`` is the reason the task's runtime entries could not be
    read (an unreadable declaration), else None.

    A runtime entry on a path the plan lists with a different kind (file vs
    subtree) never changes the plan entry: it is returned as its own
    ``origin: runtime`` entry, and the pair is listed in ``kind_conflicts`` as
    ``{path, plan_kind, runtime_kind}`` (the same case ``declare`` refuses as
    ``kind_conflict``).
    """
    with open(plan_file, "rb") as fh:
        text = fh.read().decode("utf-8", errors="replace")
    sec = parse_files_section(text)
    tracked, dirs = _resolver(root)
    resolved, state, reason = _resolve_section(sec, tracked, dirs)
    entries = [{"path": e["path"], "kind": e["kind"], "state": "proposed",
                "origin": "plan", "resolved": e["resolved"], "new": e["new"]}
               for e in resolved]
    runtime_gap = None
    kind_conflicts = []
    if task_id is not None:
        by_path = {e["path"]: e for e in entries}
        claim = read_claim(root, task_id)
        if claim["state"] == "unreadable":
            runtime_gap = claim["reason"]
        for e in claim["entries"] if claim["state"] != "unreadable" else []:
            if e["origin"] != "runtime":
                continue
            listed = by_path.get(e["path"])
            if listed is not None:
                if listed["kind"] == e["kind"]:
                    continue  # the plan entry already states this scope
                kind_conflicts.append({"path": e["path"], "plan_kind": listed["kind"],
                                       "runtime_kind": e["kind"]})
            entries.append({"path": e["path"], "kind": e["kind"], "state": "proposed",
                            "origin": "runtime", "resolved": e["resolved"],
                            "new": e["new"]})
    return {"state": state, "reason": reason, "entries": entries,
            "runtime_gap": runtime_gap, "kind_conflicts": kind_conflicts}


def _declaring_owners(root):
    """``(task-id owners, gap reason or None)``."""
    names, gap = _list_owners(root)
    return [n for n in names if _TASK_ID_RE.match(n)], gap


def claims_for_path(root, path, checkout=None):
    """``(rows, gaps)``: every declared entry intersecting ``path``. Never writes.

    Declaration rows only (``kind: declared``); other record kinds are read
    through ``list_records`` by the features that own them.
    """
    query = canonical_path(path)
    rows, gaps = [], []
    owners, store_gap = _declaring_owners(root)
    if store_gap:
        gaps.append({"owner": "-", "record": "-", "reason": store_gap})
    for owner in owners:
        claim = read_claim(root, owner)
        if claim["state"] == "unreadable":
            gaps.append({"owner": owner, "record": DECLARED, "reason": claim["reason"]})
            continue
        if claim["state"] == "absent" and claim["record"] is None:
            continue
        if checkout is not None and claim["checkout"] not in (checkout, "unknown"):
            continue
        for e in claim["entries"]:
            if intersection((e["path"], e["kind"]), query) is None:
                continue
            rows.append({
                "kind": "declared", "owner": owner, "task": owner,
                "path": display_path(e["path"], e["kind"]), "entry_kind": e["kind"],
                "state": e.get("state"), "origin": e.get("origin"),
                "checkout": claim["checkout"], "declared_at": e.get("declared_at"),
                "approved_at": claim["approved_at"], "written_at": claim["written_at"],
                "claim_state": claim["state"], "reason": claim["reason"],
            })
    return rows, gaps


# --- scan ---------------------------------------------------------------------------


def _git_status(root):
    """``(paths, unsupported, reason)`` from a bytes-mode porcelain -z status."""
    try:
        p = subprocess.run(["git", "-C", str(root), "status", "--porcelain=v1", "-z",
                            "--untracked-files=all"],
                           capture_output=True, timeout=_GIT_STATUS_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return [], 0, "git_timeout"
    except OSError:
        return [], 0, "git_unavailable"
    if p.returncode != 0:
        return [], 0, "git_failed"
    recs = p.stdout.split(b"\0")
    paths, unsupported = [], 0
    i = 0
    while i < len(recs):
        rec = recs[i]
        i += 1
        if len(rec) < 4:
            continue
        code, raw = rec[:2], [rec[3:]]
        if code[:1] in (b"R", b"C") or code[1:2] in (b"R", b"C"):
            if i < len(recs):
                raw.append(recs[i])
                i += 1
        for r in raw:
            try:
                s = r.decode("utf-8")
            except UnicodeDecodeError:
                unsupported += 1
                continue
            if _CTRL_RE.search(s):
                unsupported += 1
                continue
            paths.append(s)
    return paths, unsupported, None


_GIT_STATUS = _git_status


def _population(root, now):
    """``(tasks, degraded_reason)``; ``tasks`` maps id -> info dict."""
    reasons = []
    try:
        lock_ev, locks = pac.probe_lock_source(root)
    except Exception:
        lock_ev, locks = pa.SourceEvidence("lock", "unavailable", None, "exception"), {}
    try:
        status_ev, status = pac.probe_status_source(root, strict=True)
    except Exception:
        status_ev, status = pa.SourceEvidence("status", "unavailable", None, "exception"), {}
    for ev in (lock_ev, status_ev):
        if ev.status != "ok":
            reasons.append("probe_failed:%s%s" % (ev.name, ":%s" % ev.reason if ev.reason else ""))
    host = pac._local_host()
    ids = set(k[1:] if k.startswith("t") else k for k in locks) | set(status)
    tasks = {}
    for tid in sorted(ids):
        meta = locks.get(tid) or locks.get("t" + tid) or {}
        is_impl = tid in status
        liveness, _same = pac.classify_liveness(meta, is_impl, host)
        if meta:
            at, why = pac.parse_ts(meta.get("locked_at"))
        else:
            at, why = pac.parse_ts((status.get(tid) or {}).get("updated_at"))
        claim = pa.InflightClaim(ref=tid, liveness=liveness, claim_at_s=at,
                                 claim_age_reason=None if at is not None else why)
        t = pa.tier(claim, pa.MAX_CLAIM_AGE_S, int(now))
        if t == "excluded":
            continue
        tasks[tid] = {"liveness": liveness, "tier": t}
    return tasks, (";".join(reasons) if reasons else None)


def _phase(root, tid):
    path = pac.task_file_for(root, tid)
    if path is None:
        return workflow_phase.UNKNOWN_PHASE
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return workflow_phase.UNKNOWN_PHASE
    try:
        return workflow_phase.phase_from_ledger_text(text)[0]
    except Exception:
        return workflow_phase.UNKNOWN_PHASE


def _fmt_epoch(t):
    return "%.3f" % t


def compute_verdicts(claims, tiers):
    """Pure verdict logic over effective claims.

    ``claims``: id -> claim (``read_claim`` shape); ``tiers``: id -> tier.
    Returns ``(verdicts, pairs)``: id -> ``(verdict, reason)``, and sorted
    ``(a, b, approved|proposed, display path)`` tuples.
    """
    ids = sorted(claims)
    pairs = []
    approved_hit, any_hit = {i: [] for i in ids}, {i: [] for i in ids}
    for x in range(len(ids)):
        for y in range(x + 1, len(ids)):
            a, b = ids[x], ids[y]
            seen = {}
            for ea in claims[a]["entries"]:
                for eb in claims[b]["entries"]:
                    hit = intersection((ea["path"], ea["kind"]), (eb["path"], eb["kind"]))
                    if hit is None:
                        continue
                    ok = (ea.get("state") == "approved" and eb.get("state") == "approved"
                          and tiers[a] == "blocking" and tiers[b] == "blocking")
                    key = display_path(*hit)
                    seen[key] = seen.get(key, False) or ok
            for key in sorted(seen):
                level = "approved" if seen[key] else "proposed"
                pairs.append((a, b, level, key))
                any_hit[a].append(b)
                any_hit[b].append(a)
                if seen[key]:
                    approved_hit[a].append(b)
                    approved_hit[b].append(a)
    verdicts = {}
    for t in ids:
        c = claims[t]
        if approved_hit[t]:
            verdicts[t] = ("overlap", "approved_overlap:" + ",".join(sorted(set(approved_hit[t]))))
            continue
        if not c["approved"]:
            verdicts[t] = ("unknown", "own_%s" % (c["reason"] or c["state"]))
            continue
        undeclared = sorted(p for p in ids if p != t and tiers[p] == "blocking"
                            and not claims[p]["approved"])
        if undeclared:
            verdicts[t] = ("unknown", "peer_unapproved:" + ",".join(undeclared))
            continue
        if any_hit[t]:
            verdicts[t] = ("unknown", "proposed_overlap:" + ",".join(sorted(set(any_hit[t]))))
            continue
        verdicts[t] = ("clear", "-")
    return verdicts, sorted(pairs)


def scan(root, now=None):
    """One fresh scan; returns the protocol lines (``SCAN:`` last)."""
    generated = _now() if now is None else now
    tasks, degraded = _population(root, generated)
    claims = {t: read_claim(root, t) for t in tasks}
    tiers = {t: tasks[t]["tier"] for t in tasks}
    lines = []
    if degraded:
        for t in sorted(tasks):
            c = claims[t]
            lines.append(_task_line(root, t, "unknown", c, tasks[t]["liveness"], degraded))
        lines.append("UNCLAIMED_UNKNOWN:population_incomplete")
        lines.append("SCAN:degraded|%s|%s" % (_fmt_epoch(generated), degraded))
        return lines
    verdicts, pairs = compute_verdicts(claims, tiers)
    for t in sorted(tasks):
        verdict, reason = verdicts[t]
        lines.append(_task_line(root, t, verdict, claims[t], tasks[t]["liveness"], reason))
    for a, b, level, path in pairs:
        lines.append("PAIR:%s|%s|%s|%s" % (a, b, level, encode_path(path)))
    lines.extend(_unclaimed_lines(root, claims))
    lines.append("SCAN:ok|%s|-" % _fmt_epoch(generated))
    return lines


def _task_line(root, tid, verdict, claim, liveness, reason):
    wt = claim.get("planned_worktree") or "-"
    return "TASK:%s|%s|%s|%s|%s|%s|%s" % (
        tid, verdict, _phase(root, tid), claim["state"], liveness,
        encode_path(wt), encode_path(reason or "-"))


def _unclaimed_lines(root, claims):
    try:
        paths, unsupported, reason = _GIT_STATUS(root)
    except Exception:
        return ["UNCLAIMED_UNKNOWN:git_failed"]
    if reason:
        return ["UNCLAIMED_UNKNOWN:%s" % reason]
    entries = [(e["path"], e["kind"]) for c in claims.values() for e in c["entries"]]
    out = []
    for p in sorted(set(paths)):
        try:
            q = canonical_path(p)
        except ValueError:
            unsupported += 1
            continue
        if any(intersection(e, q) is not None for e in entries):
            continue
        out.append("UNCLAIMED:%s" % encode_path(display_path(*q)))
    if unsupported:
        out.append("UNCLAIMED_UNKNOWN:unsupported_names|%d" % unsupported)
    return out


# --- snapshot ---------------------------------------------------------------------

_LINE_RE = re.compile(
    r"^(?:TASK:[^|]+(?:\|[^|]*){6}"
    r"|PAIR:[^|]+\|[^|]+\|(?:approved|proposed)\|[^|]+"
    r"|UNCLAIMED:[^|]+"
    r"|UNCLAIMED_UNKNOWN:[^|]+(?:\|\d+)?"
    r"|SCAN:(?:ok|degraded)\|\d+(?:\.\d+)?\|[^|]*)$")


def is_fresh(generated, now, max_age):
    """The one freshness predicate: an age of exactly ``max_age`` is expired."""
    if generated is None:
        return False
    return 0 <= now - generated < max_age


def _snapshot_path(root):
    return os.path.join(str(root), GATES_DIR, SNAPSHOT_NAME)


def _scan_generated(lines):
    if not lines or not lines[-1].startswith("SCAN:"):
        return None
    try:
        return float(lines[-1].split("|")[1])
    except (IndexError, ValueError):
        return None


def complete_output(text):
    """The protocol lines of a complete scan, or None."""
    lines = [l for l in text.split("\n") if l != ""]
    if not lines or not all(_LINE_RE.match(l) for l in lines):
        return None
    if sum(1 for l in lines if l.startswith("SCAN:")) != 1 or not lines[-1].startswith("SCAN:"):
        return None
    return lines


_SNAPSHOT_MAX_BYTES = 8 * 1024 * 1024


def read_snapshot(root):
    """``(generated, lines)`` or None (no usable snapshot).

    The store components are checked first, and the file is opened with
    ``O_NOFOLLOW|O_NONBLOCK`` and must be a regular file, so a symlink or a FIFO
    planted at the snapshot path is never followed or waited on. A snapshot is
    usable only when its ``GENERATED`` equals the timestamp on its own final
    ``SCAN:`` line and that line is ``ok`` or ``degraded`` (what a scan prints).
    """
    try:
        if _gates_dir(root, create=False) is None:
            return None
    except ClaimStoreError:
        return None
    try:
        raw = _read_regular(_snapshot_path(root), _SNAPSHOT_MAX_BYTES)
    except (OSError, _NotRegular):
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    head, _, rest = text.partition("\n")
    if not head.startswith("GENERATED:"):
        return None
    stamp = head[len("GENERATED:"):]
    try:
        generated = float(stamp)
    except ValueError:
        return None
    if not math.isfinite(generated):
        return None
    lines = complete_output(rest)
    if lines is None:
        return None
    fields = lines[-1].split("|")
    if fields[0] not in ("SCAN:ok", "SCAN:degraded") or len(fields) < 2 \
            or fields[1] != stamp:
        return None
    return generated, lines


def _encode_snapshot(generated, lines):
    return ("GENERATED:%s\n" % _fmt_epoch(generated) + "\n".join(lines) + "\n").encode("utf-8")


def fit_snapshot(generated, lines, max_bytes=None):
    """The lines to publish so the snapshot fits the size ``read_snapshot``
    accepts, or None when even the verdicts do not fit.

    Every ``TASK:`` and ``PAIR:`` line and the ``SCAN:`` line are always kept.
    When the whole output is too large, ``UNCLAIMED:`` lines are dropped from
    the end and one ``UNCLAIMED_UNKNOWN:truncated|<omitted>`` line says how many.
    """
    cap = _SNAPSHOT_MAX_BYTES if max_bytes is None else max_bytes
    if len(_encode_snapshot(generated, lines)) <= cap:
        return list(lines)
    head = [l for l in lines if not l.startswith(("UNCLAIMED:", "UNCLAIMED_UNKNOWN:"))
            or l.startswith("SCAN:")]
    scan_line = head.pop()
    unclaimed = [l for l in lines if l.startswith("UNCLAIMED:")]
    unknown = [l for l in lines if l.startswith("UNCLAIMED_UNKNOWN:")]
    fixed = len(_encode_snapshot(generated, head + unknown + [scan_line]))
    marker_max = len("UNCLAIMED_UNKNOWN:truncated|%d\n" % len(unclaimed))
    budget = cap - fixed - marker_max
    if budget < 0:
        return None
    kept, used = [], 0
    for l in unclaimed:
        size = len(l.encode("utf-8")) + 1
        if used + size > budget:
            break
        kept.append(l)
        used += size
    omitted = len(unclaimed) - len(kept)
    return head + kept + unknown + ["UNCLAIMED_UNKNOWN:truncated|%d" % omitted, scan_line]


def _publish(root, generated, lines):
    """Publish ``lines`` (fitted to the size cap); returns the published lines,
    or None when nothing could be published."""
    fitted = fit_snapshot(generated, lines)
    if fitted is None:
        return None
    gates = _gates_dir(root, create=True)
    _atomic_write(gates, _snapshot_path(root), _encode_snapshot(generated, fitted))
    return fitted


def expired_form(snapshot, reason):
    """Old TASK lines turned ``unknown``; no PAIR lines; never clear/overlap."""
    if snapshot is None:
        return ["SCAN:expired|-|%s" % reason]
    generated, lines = snapshot
    out = []
    for line in lines:
        if line.startswith("TASK:"):
            f = line[len("TASK:"):].split("|")
            f[1] = "unknown"
            f[6] = "snapshot_expired"
            out.append("TASK:" + "|".join(f))
    out.append("SCAN:expired|%s|%s" % (_fmt_epoch(generated), reason))
    return out


def _refresh_cmd(root):
    return [sys.executable, os.path.abspath(__file__), "--root", str(root), "scan"]


# --- a refresh lock kept past its call ---
#
# A killed scan's process group can outlive the kill for a moment, and stuck in
# the kernel for much longer. The refresh lock must not be free while it exists,
# or a second scan would run beside it. When the group is still there after
# _GROUP_GONE_WAIT_S, the call returns and the descriptor stays open here; one
# daemon thread, alive only while something is kept, closes it once the group is
# gone. It needs no further scan in this process, which may never run one (its
# service was paused, or a status server took over).

_GROUP_GONE_WAIT_S = 0.5
_RELEASE_POLL_S = 0.25

_kept_mutex = threading.Lock()  # guards the two below
_kept = []                      # [(lock fd, process group)]
_releaser = None


def _release_gone_locked():
    """Close every kept descriptor whose group has ended. Mutex held."""
    still = []
    for fd, pgid in _kept:
        if bounded_run.wait_group_gone(pgid, 0):
            os.close(fd)
        else:
            still.append((fd, pgid))
    _kept[:] = still


def _release_kept():
    global _releaser
    while True:
        with _kept_mutex:
            _release_gone_locked()
            if not _kept:
                _releaser = None
                return
        time.sleep(_RELEASE_POLL_S)


def _ensure_releaser_locked():
    """Whether the releasing thread runs, starting it if needed. Mutex held, so
    no descriptor is added between its last look and its end."""
    global _releaser
    if _releaser is not None:
        return True
    thread = threading.Thread(target=_release_kept, name="claims-lock-release", daemon=True)
    try:
        thread.start()
    except (RuntimeError, MemoryError):  # out of threads
        return False
    _releaser = thread
    return True


def _keep_lock(fd, pgid):
    """Take over ``fd`` until ``pgid`` is gone. False: nothing will release it
    before the next cached_scan call in this process, or the process's end."""
    with _kept_mutex:
        _kept.append((fd, pgid))
        return _ensure_releaser_locked()


def _retry_kept():
    """Second chance for a descriptor whose thread could not be started."""
    with _kept_mutex:
        if _kept and _releaser is None:
            _release_gone_locked()
            if _kept:
                _ensure_releaser_locked()


def _refresh(root, timeout_s, cancelled=None, grace=None, leftover=None, may_start=None):
    """``(snapshot or None, reason)`` from a bounded child scan.

    With an optional argument, a killed child's process group is confirmed gone
    before this returns. When that cannot be done in time its id is appended to
    ``leftover``: the caller must keep the refresh lock held for it.
    """
    if cancelled is None and grace is None and may_start is None:
        run = lambda: bounded_run.run_bounded(_refresh_cmd(root), timeout_s)  # noqa: E731
        started = None
    else:
        if cancelled is not None and cancelled():
            return None, "cancelled"
        started = []
        run = lambda: bounded_run.run_bounded(                                # noqa: E731
            _refresh_cmd(root), timeout_s, cancelled=cancelled, grace=grace, may_start=may_start,
            on_start=lambda proc: started.append(proc.pid))
    try:
        res = run()
    except bounded_run.NotStarted:
        return None, "not_started"
    except Exception as exc:
        if started and not bounded_run.wait_group_gone(started[0], _GROUP_GONE_WAIT_S):
            leftover.append(started[0])
        if isinstance(exc, subprocess.TimeoutExpired):
            return None, "refresh_timeout"
        if isinstance(exc, bounded_run.Cancelled):
            return None, "cancelled"
        return None, "refresh_failed"
    if res.returncode != 0:
        return None, "refresh_failed"
    lines = complete_output(res.stdout or "")
    if lines is None:
        return None, "refresh_incomplete"
    generated = _scan_generated(lines)
    if generated is None:
        return None, "refresh_incomplete"
    return (generated, lines), None


def cached_scan(root, max_age, wait=DEFAULT_WAIT_S, refresh_timeout=DEFAULT_REFRESH_TIMEOUT_S,
                cancelled=None, grace=None, may_start=None):
    """Snapshot-backed scan. Prints verdicts only from a result that passes
    ``is_fresh`` at the moment it is about to be printed.

    ``cancelled`` (polled) stops a running refresh; the answer is then the
    expired form with reason ``cancelled`` and nothing is published. ``grace`` is
    the kill grace of that child. ``may_start`` is asked once, right before the
    child would start, and does not touch a running one; when it says no, the
    answer is the expired form with reason ``not_started``. With any of the three,
    the refresh lock is released only once a killed child's process group is gone
    -- after this returns, if need be. ``lock_cleanup_failed`` says that nothing is
    left to release it.
    """
    _retry_kept()
    snap = read_snapshot(root)
    if snap is not None and is_fresh(snap[0], _now(), max_age):
        return snap[1]
    try:
        gates = _gates_dir(root, create=True)
        fd = _open_lock(os.path.join(gates, SNAPSHOT_NAME + ".lock"))
    except ClaimStoreError as exc:
        # No refresh lock means no refresh: answer with the expired form,
        # never with the old snapshot's verdicts.
        return expired_form(snap, "store_unavailable:%s" % exc)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except BlockingIOError:
            locked = False
        if locked:
            snap = read_snapshot(root)
            if snap is not None and is_fresh(snap[0], _now(), max_age):
                return snap[1]
            leftover = []
            if cancelled is None and grace is None and may_start is None:
                fresh, reason = _refresh(root, refresh_timeout)
            else:
                fresh, reason = _refresh(root, refresh_timeout, cancelled=cancelled,
                                         grace=grace, leftover=leftover, may_start=may_start)
            if fresh is None:
                if leftover:
                    kept_fd, fd = fd, None
                    if not _keep_lock(kept_fd, leftover[0]):
                        reason = "lock_cleanup_failed"
                return expired_form(snap, reason)
            try:
                published = _publish(root, fresh[0], fresh[1])
            except (OSError, ClaimStoreError):
                published = None
            if published is not None:
                # Print what later callers will read, so two calls within the
                # freshness window agree.
                fresh = (fresh[0], published)
            if is_fresh(fresh[0], _now(), max_age):
                return fresh[1]
            return expired_form(fresh, "refresh_too_slow")
        deadline = time.monotonic() + wait
        while True:
            snap = read_snapshot(root)
            if snap is not None and is_fresh(snap[0], _now(), max_age):
                return snap[1]
            if time.monotonic() >= deadline:
                return expired_form(snap, "snapshot_expired")
            time.sleep(0.05)
    finally:
        if fd is not None:
            os.close(fd)


# --- restamp ------------------------------------------------------------------------

_APPROVAL_RE = re.compile(r"^APPROVAL:([A-Z]+)\|([^|]*)\|")


def restamp(root, task_id, approval_line, questions_project, questions_state):
    """Re-declare, stamping approval only when the plan equals the approved snapshot.

    Returns ``(approved, detail)``. Any doubt falls back to a plain ``declare``,
    which keeps the recorded digest and grants no new approval.
    """
    _check_task_id(task_id)
    plan_path = _plan_for(root, task_id)
    try:
        with open(plan_path, "rb") as fh:
            buf = fh.read()
    except OSError:
        raise ClaimsUsage("plan_unreadable")
    m = _APPROVAL_RE.match((approval_line or "").strip())
    verdict = m.group(1) if m else None
    occ = m.group(2) if m else None
    ok, detail = False, verdict or "no_verdict"
    if verdict in ("FRESH", "BOOKKEEPING") and occ and occ != "-":
        state_dir = os.path.abspath(questions_state or "")
        if questions_state and questions_project \
                and os.path.isfile(os.path.join(state_dir, "questions.sqlite3")):
            try:
                from pathlib import Path
                from aitask_questions.store import Store
                store = Store(Path(state_dir), Path(questions_project))
                rel = os.path.relpath(
                    os.path.join(os.path.realpath(str(root)),
                                 os.path.relpath(os.path.abspath(plan_path), os.path.abspath(str(root)))),
                    os.path.realpath(questions_project))
                snap = store.snapshot(occ, rel)
                if normalize_bookkeeping(snap) == normalize_bookkeeping(buf):
                    ok = True
                else:
                    detail = "snapshot_mismatch"
            except Exception as exc:  # QuestionError and anything else: no approval
                detail = "snapshot_unavailable" if type(exc).__name__ == "QuestionError" \
                    else "snapshot_error"
        else:
            detail = "no_state_db"
    declare(root, task_id, approved=ok, plan_bytes=buf, plan_path=plan_path)
    return ok, detail


_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


def declare_expected(root, task_id, expected_sha256):
    """An approved ``declare`` bound to the plan bytes the user approved.

    ``expected_sha256`` is the raw SHA-256 the attended approval recorded for the
    plan file. The plan is read once: the buffer that is compared is the one that
    is declared. A plan that changed since is declared without any approval.
    Returns ``(record, approved)``.
    """
    _check_task_id(task_id)
    if not _SHA256_RE.match(expected_sha256):
        raise ClaimsUsage("bad_plan_sha256")
    plan_path = _plan_for(root, task_id)
    try:
        with open(plan_path, "rb") as fh:
            buf = fh.read()
    except OSError:
        raise ClaimsUsage("plan_unreadable")
    ok = hashlib.sha256(buf).hexdigest() == expected_sha256
    return declare(root, task_id, approved=ok, plan_bytes=buf, plan_path=plan_path), ok


# --- CLI ------------------------------------------------------------------------------


def _counts(rec):
    ents = (rec or {}).get("entries") or []
    return (sum(1 for e in ents if e.get("state") == "approved"),
            sum(1 for e in ents if e.get("state") != "approved"))


def _parse_args(argv):
    ap = argparse.ArgumentParser(prog="ait claims", add_help=True)
    ap.add_argument("--root")
    sub = ap.add_subparsers(dest="verb")
    d = sub.add_parser("declare")
    d.add_argument("task")
    d.add_argument("--approved", action="store_true")
    d.add_argument("--expect-plan-sha256")
    a = sub.add_parser("add")
    a.add_argument("task")
    a.add_argument("paths", nargs="+")
    c = sub.add_parser("clear")
    c.add_argument("task")
    s = sub.add_parser("show")
    s.add_argument("task")
    p = sub.add_parser("path")
    p.add_argument("path")
    p.add_argument("--checkout")
    sc = sub.add_parser("scan")
    sc.add_argument("--max-age", type=float)
    sc.add_argument("--wait", type=float, default=DEFAULT_WAIT_S)
    sc.add_argument("--refresh-timeout", type=float, default=DEFAULT_REFRESH_TIMEOUT_S)
    r = sub.add_parser("restamp")
    r.add_argument("task")
    r.add_argument("--approval-line", default="")
    r.add_argument("--questions-project", default="")
    r.add_argument("--questions-state", default="")
    try:
        opts = ap.parse_args(argv)
    except SystemExit as exc:
        raise ClaimsUsage("usage") if exc.code else exc
    if not opts.verb:
        raise ClaimsUsage("no_verb")
    if opts.verb == "declare" and opts.expect_plan_sha256 is not None and not opts.approved:
        raise ClaimsUsage("expect_plan_sha256_needs_approved")
    if opts.verb == "scan":
        if opts.max_age is not None and not (math.isfinite(opts.max_age) and opts.max_age > 0):
            raise ClaimsUsage("bad_max_age")
        if not (math.isfinite(opts.wait) and opts.wait >= 0):
            raise ClaimsUsage("bad_wait")
        if not (math.isfinite(opts.refresh_timeout) and opts.refresh_timeout > 0):
            raise ClaimsUsage("bad_refresh_timeout")
    return opts


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        opts = _parse_args(argv)
        root = opts.root or resolve_root(".")
        if opts.verb == "declare":
            matched = True
            if opts.expect_plan_sha256 is not None:
                rec, matched = declare_expected(root, opts.task, opts.expect_plan_sha256)
            else:
                rec = declare(root, opts.task, approved=opts.approved)
            print("DECLARED:%s|%s|%d|%d" % ((opts.task, rec["state"]) + _counts(rec)))
            if not matched:
                print("APPROVAL_SKIPPED:%s|plan_changed" % opts.task)
        elif opts.verb == "add":
            for p in add(root, opts.task, opts.paths):
                print("ADDED:%s|%s" % (opts.task, encode_path(p)))
        elif opts.verb == "clear":
            print("CLEARED:%s|%s" % (opts.task, clear(root, opts.task)))
        elif opts.verb == "show":
            _check_task_id(opts.task)
            c = read_claim(root, opts.task)
            print("CLAIM:%s|%s|%s" % (opts.task, c["state"], encode_path(c["reason"] or "-")))
            for e in c["entries"]:
                print("ENTRY:%s|%s|%s|%s" % (encode_path(display_path(e["path"], e["kind"])),
                                             e.get("state"), e.get("origin"),
                                             e.get("declared_at") or "-"))
        elif opts.verb == "path":
            try:
                rows, gaps = claims_for_path(root, opts.path, opts.checkout)
            except ValueError as exc:
                raise ClaimsUsage("bad_path:%s" % exc)
            for r in rows:
                print("ROW:declared|%s|%s|%s|%s|%s|%s" % (
                    r["owner"], encode_path(r["path"]), r["state"], encode_path(r["checkout"]),
                    r["declared_at"] or "-", r["approved_at"] or "-"))
            for g in gaps:
                print("GAP:%s|%s|%s" % (g["owner"], g["record"], encode_path(g["reason"] or "-")))
            if not rows and not gaps:
                print("PATH_EMPTY:")
        elif opts.verb == "scan":
            if opts.max_age is None:
                lines = scan(root)
            else:
                lines = cached_scan(root, opts.max_age, opts.wait, opts.refresh_timeout)
            for line in lines:
                print(line)
        elif opts.verb == "restamp":
            ok, detail = restamp(root, opts.task, opts.approval_line,
                                 opts.questions_project, opts.questions_state)
            print("RESTAMPED:%s|%s|%s" % (opts.task, "approved" if ok else "unverified",
                                          encode_path(detail)))
        return 0
    except ClaimsUsage as exc:
        print("CLAIMS_USAGE:%s" % exc, file=sys.stderr)
        return 2
    except ClaimStoreError as exc:
        print("CLAIMS_ERROR:%s" % (str(exc) or exc.reason))
        return 1
    except OSError as exc:
        print("CLAIMS_ERROR:os_error:%s" % type(exc).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
