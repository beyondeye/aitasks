#!/usr/bin/env python3
"""plain_words_store.py - the cached plain-words task description store.

One record per task: the shadow's (or sitrep's) plain-words description of the
task, plus what it was written from, so a reader can tell by code whether it is
still current. Design record (contract, lifecycle, the known-evidence rule, the
staleness table): aidocs/framework/plain_words_store.md. CLI wrapper:
.aitask-scripts/aitask_plain_words.sh.

Layout (local, git-ignored, never committed; pruned at archival):

    <root>/.aitask-plainwords/<task_id>/record.json   the record (format 1)
    <root>/.aitask-plainwords/.locks/<task_id>.lock    per-task fcntl lock

`<root>` is the project root (the CLI runs from it; TUIs pass it explicitly:
bare task ids collide across projects). The task file is looked up under
`<root>/aitasks`, the plan under `<root>/aiplans` (active files only).

Every verb prints `KEY:value` lines. Field text is percent-encoded (%25 %0D
%0A %7C). Exit codes: 0 normally (refusals included), 2 usage error, 3 lock
busy, 4 write error.
"""
from __future__ import annotations

import argparse
import errno
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import sys
import time
from collections import namedtuple
from datetime import datetime
from pathlib import Path

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from archive_iter import checked_glob  # noqa: E402
from atomic_write import atomic_write_text  # noqa: E402
from plan_paths import task_body_text  # noqa: E402
from topic_semantics import task_id_for_file  # noqa: E402,F401  (re-exported)

FORMAT = 1
STORE_DIRNAME = ".aitask-plainwords"
RECORD_NAME = "record.json"
TASK_DIRNAME = "aitasks"
PLAN_DIRNAME = "aiplans"
MAX_TEXT_BYTES = 16 * 1024
LOCK_WAIT_S = 2.0
LOCK_STEP_S = 0.05

BASIS_PREFIX = "pw1"
RECORD_PREFIX = "pwr1"
TASK_PREFIX = "pwt1"
PLAN_KINDS = ("file", "draft", "capture", "none")
PRODUCERS = ("shadow", "sitrep", "priority")

EXIT_USAGE = 2
EXIT_BUSY = 3
EXIT_WRITE = 4

TASK_ID_RE = re.compile(r"^[0-9]+(_[0-9]+)?$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
REV_RE = re.compile(r"^[0-9a-f]{32}$")
CHECKBOX_RE = re.compile(r"^(\s*[-*+]\s+)\[[ xX]\]", re.MULTILINE)
BOX_DRAWING_RE = re.compile("[─-╿]")
WS_RE = re.compile(r"\s+")
HEADING_RE = re.compile(r"^ {0,3}#{1,6} ", re.MULTILINE)
FENCE_RE = re.compile(r"^ {0,3}(```|~~~)", re.MULTILINE)

UNKNOWN_REASONS = ("task_unreadable", "plan_source_gone", "plan_unverifiable",
                   "read_error", "record_unreadable")
STALE_REASONS = ("task_changed", "plan_changed", "plan_removed", "plan_appeared")

Entry = namedtuple("Entry", "state reasons text generated_at producer plan_source")


class UsageError(Exception):
    """A malformed invocation: exit 2."""


class LockBusy(Exception):
    """The per-task lock is held by another process: exit 3."""


class WriteError(Exception):
    """The store could not be written or pruned: exit 4."""


class ReadFailure(Exception):
    """A read the answer depends on failed: `READ_ERROR:<message>`, exit 0,
    nothing written. A failed read is never taken as an absence."""


# --- encoding / output --------------------------------------------------------

def enc(text) -> str:
    return (str(text).replace("%", "%25").replace("\r", "%0D")
            .replace("\n", "%0A").replace("|", "%7C"))


def dec(text: str) -> str:
    return (text.replace("%7C", "|").replace("%0A", "\n")
            .replace("%0D", "\r").replace("%25", "%"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- cache-specific normalizers -------------------------------------------------
# These are owned by this module and deliberately differ from
# relations_schema.normalize_plan (relations semantics stay untouched). The task
# body reuses plan_paths.task_body_text on purpose -- the same "declared text"
# every other consumer reads -- and tests/test_plain_words_store.py's digest
# coupling table pins both normalizers (what stays fresh, what goes stale).

def normalize_checkboxes(text: str) -> str:
    """`- [x]`, `- [X]`, `- [ ]` (and `*`/`+`/indented variants) -> `[ ]`."""
    return CHECKBOX_RE.sub(lambda m: m.group(1) + "[ ]", text)


def _edge_trim(text: str) -> str:
    # CRLF folded, edge blank lines dropped: cutting a framework section
    # (## Inbox, ## Gate Runs) leaves the blank line that separated it, which
    # is not a change to the description. Same rule as relations' body digest.
    return text.replace("\r\n", "\n").strip("\n") + "\n"


def normalize_task(raw: str) -> str:
    return normalize_checkboxes(_edge_trim(task_body_text(raw.replace("\r\n", "\n"))))


def strip_yaml_header(raw: str) -> str:
    """Drop a YAML front-matter block: a first line that is exactly `---` and
    the next line that is exactly `---` (trailing blanks allowed). A Markdown
    rule of four or more dashes is content, never a delimiter."""
    lines = raw.split("\n")
    if lines[0].rstrip() != "---":
        return raw
    for i in range(1, len(lines)):
        if lines[i].rstrip() == "---":
            return "\n".join(lines[i + 1:])
    return raw


def normalize_plan(raw: str) -> str:
    """Drop the YAML header, normalize checkboxes, keep everything else
    (Post-Review Changes and Final Implementation Notes count as changes)."""
    return normalize_checkboxes(_edge_trim(strip_yaml_header(raw.replace("\r\n", "\n"))))


def normalize_capture(raw: str) -> str:
    """A terminal rendering: box-drawing characters removed, checkboxes
    normalized, every whitespace run (newlines included) collapsed to one space,
    so a re-wrap at another pane width hashes equal."""
    text = BOX_DRAWING_RE.sub("", raw)
    text = normalize_checkboxes(text)
    return WS_RE.sub(" ", text).strip()


# --- tokens -------------------------------------------------------------------

def encode_basis(task_id, created_at, body_sha, plan) -> str:
    fields = [BASIS_PREFIX, task_id, created_at, body_sha, plan["kind"],
              plan.get("sha256") or "-", plan.get("path") or "-",
              plan.get("capture") or "-"]
    return "|".join(enc(f) for f in fields)


def parse_basis(token: str):
    """Return (task_id, created_at, basis dict) or None when malformed."""
    parts = token.split("|")
    if len(parts) != 8 or parts[0] != BASIS_PREFIX:
        return None
    tid, created, body, kind, sha, path, cap = (dec(p) for p in parts[1:])
    if not TASK_ID_RE.match(tid) or not SHA_RE.match(body) or kind not in PLAN_KINDS:
        return None
    plan = {"kind": kind, "sha256": None, "path": None, "capture": None}
    if kind == "none":
        if (sha, path, cap) != ("-", "-", "-"):
            return None
    else:
        if not SHA_RE.match(sha):
            return None
        plan["sha256"] = sha
        if kind == "draft":
            if path == "-" or not os.path.isabs(path):
                return None
            plan["path"] = path
        elif path != "-":
            return None
        if kind == "capture":
            if cap not in ("complete", "partial"):
                return None
            plan["capture"] = cap
        elif cap != "-":
            return None
    return tid, created, {"task_id": tid, "body_sha256": body, "plan": plan}


def encode_record_token(task_id, created_at, revision) -> str:
    return "|".join(enc(f) for f in (RECORD_PREFIX, task_id, created_at, revision))


def parse_record_token(token: str):
    parts = token.split("|")
    if len(parts) != 4 or parts[0] != RECORD_PREFIX:
        return None
    tid, created, rev = (dec(p) for p in parts[1:])
    if not TASK_ID_RE.match(tid) or not REV_RE.match(rev):
        return None
    return tid, created, rev


def encode_task_token(task_id, created_at) -> str:
    """The task's incarnation, `(task_id, task_created_at)`: what the producer
    flow carries from `begin` to the later verbs, so a reused child number
    (same id, a new created_at) reads as another task."""
    return "|".join(enc(f) for f in (TASK_PREFIX, task_id, created_at))


def parse_task_token(token: str):
    """(task_id, created_at) or None when malformed."""
    parts = token.split("|")
    if len(parts) != 3 or parts[0] != TASK_PREFIX:
        return None
    tid, created = (dec(p) for p in parts[1:])
    if not TASK_ID_RE.match(tid):
        return None
    return tid, created


# --- wording --------------------------------------------------------------------
# The fixed user-facing wording of an entry's state, reasons and plan source.
# One copy, shared by the producer flow (plain_words_flow.py) and the displays
# (board, trails, minimonitor), so every surface says the same thing.

STATE_LABELS = {
    "fresh": "up to date",
    "stale": "out of date",
    "unknown": "cannot be checked",
    "absent": "none saved",
}

REASON_TEXT = {
    "task_changed": "the task description changed since it was written",
    "plan_changed": "the plan changed since it was written",
    "plan_removed": "the saved plan file it was written from was removed",
    "plan_appeared": "a plan has appeared since",
    "plan_source_gone": "the plan it was written from no longer exists",
    "plan_unverifiable": "the plan is only partly visible, so it cannot be compared",
    "plan_partial": "it was written from a partly visible plan",
    "task_unreadable": "the task file is gone",
    "read_error": "a file it depends on could not be read",
    "record_unreadable": "the saved record could not be read",
    "other_incarnation": "the saved one belongs to an earlier task with the same number",
}


def describe_reason(reason: str) -> str:
    return REASON_TEXT.get(reason, reason.replace("_", " "))


def describe_state(state: str, reasons=()) -> str:
    """One sentence: the state, then why. `fresh` with `plan_partial` stays
    up to date and says what it was written from."""
    why = "; ".join(describe_reason(r) for r in reasons)
    if state == "fresh":
        return f"It is up to date, but {why}." if why else "It is up to date."
    if state == "stale":
        return f"It is out of date: {why}." if why else "It is out of date."
    if state == "unknown":
        return (f"Whether it is still current cannot be checked: {why}." if why
                else "Whether it is still current cannot be checked.")
    return "No description is saved yet."


def describe_source(kind: str, capture=None) -> str:
    """What a description was (or is being) written from, as a noun phrase."""
    if kind == "file":
        return "the saved plan file"
    if kind == "draft":
        return "the plan draft the agent is writing"
    if kind == "capture":
        if capture == "partial":
            return "the plan as shown on the followed screen (only partly visible)"
        return "the plan as shown on the followed screen"
    return "the task description alone"


# What a display surface shows for an entry. The refresh route names the
# shadow's `>tr`; a read error is not fixed by regenerating, so it says that
# instead.

def refresh_hint(shadow_key: str = "e") -> str:
    """How to refresh, naming the key that launches a shadow. A surface that
    owns that key passes the one actually bound; the default is the shipped key."""
    return ("To refresh it, open a shadow on the agent working this task "
            f"({shadow_key}) and type >tr.")


REFRESH_HINT = refresh_hint()
READ_ERROR_HINT = "Refreshing will not help until that file can be read again."

Display = namedtuple("Display", "state label mark text")


def display_entry(entry, *, shadow_key="e"):
    """What a surface shows for an `Entry`, or None (show nothing).

    `absent` (including `other_incarnation`) shows nothing. `fresh` carries a
    mark only for an advisory reason (`plan_partial`). `stale` / `unknown`
    always carry one: the state, the reasons, then how to refresh. `text` is
    None when no text could be read (an unreadable record): the mark alone.
    `shadow_key` is the key the refresh hint names."""
    if entry is None or entry.state == "absent":
        return None
    label = STATE_LABELS.get(entry.state, entry.state)
    if entry.state == "fresh":
        mark = describe_state("fresh", entry.reasons) if entry.reasons else None
    else:
        hint = (READ_ERROR_HINT if "read_error" in entry.reasons
                else refresh_hint(shadow_key))
        mark = f"{describe_state(entry.state, entry.reasons)} {hint}"
    return Display(entry.state, label, mark, entry.text or None)


# --- live inputs ----------------------------------------------------------------

def canonical_id(raw: str) -> str:
    tid = raw[1:] if raw.startswith("t") else raw
    if not TASK_ID_RE.match(tid):
        raise UsageError(f"malformed task id: {raw!r}")
    return tid


# Active files only. Children live in their parent's directory
# (aitasks/t<P>/t<P>_<C>_*.md, aiplans/p<P>/p<P>_<C>_*.md), so every top-level
# t<N>_*.md / p<N>_*.md is a parent, whatever follows the id: t42_2026_release.md
# is task 42. (relations_store._find_plan needs a child-number exclusion only
# because archive bundles hold parents and children flat.)
#
# Both lookups go through archive_iter.checked_glob, which reports a directory
# that exists but cannot be listed: glob would answer "no match" for it, and a
# missed plan would turn `plan_appeared` into `fresh`. A failed scan is an
# error, never an absence.

def _candidates(root, dirname, prefix, tid):
    """(paths, errors) for t/p<tid>_*.md under <root>/<dirname>."""
    errors = []
    base = Path(root) / dirname
    if "_" in tid:
        p, c = tid.split("_", 1)
        hits = checked_glob(base, f"{prefix}{p}/{prefix}{p}_{c}_*.md", errors)
    else:
        hits = checked_glob(base, f"{prefix}{tid}_*.md", errors)
    return [str(h) for h in hits], errors


def find_task(root, tid):
    """("ok", path) | ("missing", None) | ("error", reason)."""
    hits, errors = _candidates(root, TASK_DIRNAME, "t", tid)
    if errors:
        return "error", "; ".join(errors)
    if not hits:
        return "missing", None
    if len(hits) > 1:
        return "error", f"several task files for t{tid}"
    return "ok", hits[0]


def find_plan(root, tid):
    """("ok", path) | ("absent", None) | ("error", reason): the externalized
    ACTIVE plan. Archived plans are never read (an archived task is refused by
    `save` and pruned)."""
    hits, errors = _candidates(root, PLAN_DIRNAME, "p", tid)
    if errors:
        return "error", "; ".join(errors)
    return ("ok", hits[0]) if hits else ("absent", None)


def _read_text(path) -> str:
    """UTF-8 text of a regular file, newlines read as text mode reads them
    (CRLF and a lone CR become LF). Opened non-blocking and checked on the
    descriptor, so a FIFO (or device) put where a file is expected fails at
    once instead of blocking the caller (and archival behind it).

    The newline translation matters: the frontmatter parser expects LF
    delimiters, so a CRLF task would otherwise read an empty `created_at`
    and lose its incarnation."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", path)
        chunks = []
        while True:
            chunk = os.read(fd, 1 << 16)
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(fd)
    text = b"".join(chunks).decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Live:
    """The live inputs of one task, read once.

    `task_state`: "ok" | "missing" | "error". `plan_state`: "ok" | "absent" |
    "error" (the externalized plan only)."""

    def __init__(self, root, tid):
        self.root, self.tid = root, tid
        self.task_path = None
        self.task_raw = None
        self.created_at = None
        self.body_text = None
        self.body_sha = None
        self.plan_path = None
        self.plan_text = None
        self.plan_sha = None
        self.task_error = None
        self.plan_error = None
        found, where = find_task(root, tid)
        if found != "ok":
            self.task_state = found
            self.task_error = where
        else:
            self.task_path = where
            try:
                self.task_raw = _read_text(self.task_path)
                self.created_at = _created_at(self.task_raw)
                self.body_text = task_body_text(self.task_raw)
                self.body_sha = sha256_text(normalize_task(self.task_raw))
                self.task_state = "ok"
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                self.task_state = "error"
                self.task_error = f"cannot read {self.task_path}: {exc}"
        found, where = find_plan(root, tid)
        if found == "absent":
            self.plan_state = "absent"
        elif found == "error":
            self.plan_state = "error"
            self.plan_error = where
        else:
            self.plan_path = where
            try:
                raw = _read_text(self.plan_path)
                self.plan_text = strip_yaml_header(raw)
                self.plan_sha = sha256_text(normalize_plan(raw))
                self.plan_state = "ok"
            except (OSError, UnicodeDecodeError) as exc:
                self.plan_state = "error"
                self.plan_error = f"cannot read {self.plan_path}: {exc}"


def _created_at(raw: str) -> str:
    from task_yaml import parse_frontmatter  # PyYAML: imported only when needed
    try:
        parsed = parse_frontmatter(raw)
    except Exception as exc:  # malformed YAML is an unreadable task
        raise ValueError(str(exc)) from exc
    return created_at_of(parsed[0] if parsed else None)


def created_at_of(meta) -> str:
    """The incarnation half of `(task_id, task_created_at)` from parsed
    frontmatter. The one convention shared by the store (`_created_at`) and the
    TUIs, which pass the displayed task object's metadata."""
    created = meta.get("created_at") if isinstance(meta, dict) else None
    return "" if created is None else str(created)


# A draft plan file lives outside the store and outside git, so reaching it can
# fail for reasons that say nothing about whether it still exists (a directory
# without search permission, a file that is not UTF-8). Only a lookup that
# positively finds nothing (ENOENT / ENOTDIR, or a path that is no longer a
# regular file) counts as "gone"; any other failure is "error", which never
# clears evidence and reads `unknown` / `read_error`.

def draft_state(path) -> str:
    """"exists" | "gone" | "error"."""
    try:
        st = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return "gone"
    except (OSError, ValueError):
        return "error"
    return "exists" if stat.S_ISREG(st.st_mode) else "gone"


def read_draft(path):
    """(state, raw text) with state "ok" | "gone" | "error"."""
    state = draft_state(path)
    if state != "exists":
        return state, None
    try:
        return "ok", _read_text(path)
    except (FileNotFoundError, NotADirectoryError):
        return "gone", None
    except (OSError, UnicodeDecodeError):
        return "error", None


def draft_digest(path):
    """(state, plan-normalized sha) with state "ok" | "gone" | "error"."""
    state, raw = read_draft(path)
    return state, (sha256_text(normalize_plan(raw)) if state == "ok" else None)


# --- record ---------------------------------------------------------------------

def store_dir(root):
    return os.path.join(root, STORE_DIRNAME)


def record_path(root, tid):
    return os.path.join(store_dir(root), tid, RECORD_NAME)


def _valid_item(item, kind):
    if not isinstance(item, dict) or item.get("kind") != kind:
        return False
    if not isinstance(item.get("sha256"), str) or not SHA_RE.match(item["sha256"]):
        return False
    if kind == "draft":
        return isinstance(item.get("path"), str) and os.path.isabs(item["path"])
    return item.get("capture") in ("complete", "partial")


def _valid_plan(plan):
    if not isinstance(plan, dict) or plan.get("kind") not in PLAN_KINDS:
        return False
    kind = plan["kind"]
    if kind == "none":
        return plan.get("sha256") is None and plan.get("path") is None \
            and plan.get("capture") is None
    if not isinstance(plan.get("sha256"), str) or not SHA_RE.match(plan["sha256"]):
        return False
    if kind == "draft":
        ok_path = isinstance(plan.get("path"), str) and os.path.isabs(plan["path"])
    else:
        ok_path = plan.get("path") is None
    if kind == "capture":
        ok_cap = plan.get("capture") in ("complete", "partial")
    else:
        ok_cap = plan.get("capture") is None
    return ok_path and ok_cap


def validate_record(obj, tid) -> bool:
    try:
        if not isinstance(obj, dict) or obj.get("format") != FORMAT:
            return False
        if obj.get("task_id") != tid or not isinstance(obj.get("task_created_at"), str):
            return False
        if not isinstance(obj.get("revision"), str) or not REV_RE.match(obj["revision"]):
            return False
        if not isinstance(obj.get("generated_at"), str) or obj.get("producer") not in PRODUCERS:
            return False
        if obj.get("agent") is not None and not isinstance(obj["agent"], str):
            return False
        basis = obj.get("basis")
        if not isinstance(basis, dict) or basis.get("task_id") != tid:
            return False
        if not isinstance(basis.get("body_sha256"), str) or not SHA_RE.match(basis["body_sha256"]):
            return False
        if not _valid_plan(basis.get("plan")):
            return False
        obs = obj.get("observations")
        if not isinstance(obs, dict) or set(obs) != {"draft", "capture"}:
            return False
        for kind in ("draft", "capture"):
            if obs[kind] is not None and not _valid_item(obs[kind], kind):
                return False
        text = obj.get("text")
        return isinstance(text, str) and text.strip() != "" \
            and len(text.encode("utf-8")) <= MAX_TEXT_BYTES
    except Exception:
        return False


def load_record(root, tid):
    """("absent", None) | ("error", message) | ("unreadable", None) | ("ok", record).

    "absent" only when the lookup positively finds nothing (ENOENT/ENOTDIR).
    "error" when the record could not be reached or read (a store directory
    without search permission, an unreadable file): its evidence is unknown,
    so no caller treats it as absent. "unreadable" when it was read and is not
    a valid record (or is a symlink / not a regular file): that is the state a
    save replaces."""
    path = record_path(root, tid)
    try:
        st = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return "absent", None
    except OSError as exc:
        return "error", f"cannot reach {path}: {exc}"
    if not stat.S_ISREG(st.st_mode):
        return "unreadable", None
    try:
        raw = _read_text(path)
    except UnicodeDecodeError:
        return "unreadable", None
    except OSError as exc:
        return "error", f"cannot read {path}: {exc}"
    try:
        obj = json.loads(raw)
    except ValueError:
        return "unreadable", None
    return ("ok", obj) if validate_record(obj, tid) else ("unreadable", None)


def live_record(root, tid, live):
    """The record of the LIVE incarnation, or None. A record of another
    incarnation, or one that fails validation, is never "the existing record".
    A record that cannot be read raises ReadFailure: its evidence is unknown."""
    state, rec = load_record(root, tid)
    if state == "error":
        raise ReadFailure(rec)
    if state != "ok" or live.task_state != "ok":
        return None
    return rec if rec["task_created_at"] == live.created_at else None


def require_readable(live):
    """ReadFailure when the task or the externalized plan could not be read."""
    if live.task_state == "error":
        raise ReadFailure(live.task_error or f"cannot read the task file of t{live.tid}")
    if live.plan_state == "error":
        raise ReadFailure(live.plan_error or f"cannot read the plan of t{live.tid}")


# --- the known-evidence rule (K, accounting rules a/b/c, U) -------------------

def _basis_item(plan):
    if plan["kind"] == "draft":
        return {"kind": "draft", "path": plan["path"], "sha256": plan["sha256"]}
    if plan["kind"] == "capture":
        return {"kind": "capture", "sha256": plan["sha256"], "capture": plan["capture"]}
    return None


def known_and_unaccounted(record, incoming_basis=None):
    """The ONE function behind `save`, `observe` and `inputs`.

    Returns (K, U). K holds at most one item per kind, the latest: the record's
    stored observation of that kind, else the record's own basis plan when it is
    of that kind. An item is accounted for by the incoming basis B only when:
      (a) B.plan is `file` (the externalized plan is authoritative);
      (b) B.plan is a `draft` whose file exists, and the item is a draft with
          the same path, a draft whose file is confirmed gone (a failed lookup
          is not "gone", see draft_state), or a capture;
      (c) the item is a capture and B.plan is a capture with the same sha.
    Nothing else clears evidence: no failed lookup, time order or statement.
    U is K minus the accounted items (empty K when there is no record)."""
    known = {}
    if record is not None:
        own = _basis_item(record["basis"]["plan"])
        for kind in ("draft", "capture"):
            obs = record["observations"].get(kind)
            if obs is not None:
                known[kind] = obs
            elif own is not None and own["kind"] == kind:
                known[kind] = own
    if incoming_basis is None:
        return known, dict(known)
    plan = incoming_basis["plan"]
    unaccounted = {}
    for kind, item in known.items():
        if plan["kind"] == "file":
            continue
        if plan["kind"] == "draft" and draft_state(plan["path"]) == "exists":
            if kind == "capture" or item["path"] == plan["path"] \
                    or draft_state(item["path"]) == "gone":
                continue
        if kind == "capture" and plan["kind"] == "capture" \
                and plan["sha256"] == item["sha256"]:
            continue
        unaccounted[kind] = item
    return known, unaccounted


# --- the verdict table -----------------------------------------------------------

def evaluate(basis, observations, live):
    """(state, reasons) of a basis plus its observations against live inputs.
    Incarnation is checked by the caller (a mismatch reads `absent`)."""
    reasons = []

    def add(code):
        if code not in reasons:
            reasons.append(code)

    if live.task_state == "missing":
        add("task_unreadable")
    elif live.task_state == "error":
        add("read_error")
    elif live.body_sha != basis["body_sha256"]:
        add("task_changed")

    plan = basis["plan"]
    kind = plan["kind"]
    if live.plan_state == "error":
        add("read_error")
    ext = live.plan_state == "ok"
    obs_draft = observations.get("draft")
    obs_capture = observations.get("capture")

    if kind == "file":
        if live.plan_state == "absent":
            add("plan_removed")
        elif ext and live.plan_sha != plan["sha256"]:
            add("plan_changed")
    elif kind == "draft":
        if ext:
            if live.plan_sha != plan["sha256"]:
                add("plan_changed")
        elif live.plan_state == "absent":
            state, sha = draft_digest(plan["path"])
            if state == "ok":
                if sha != plan["sha256"]:
                    add("plan_changed")
            elif state == "gone":
                add("plan_source_gone")
            else:
                add("read_error")
        if obs_draft is not None and obs_draft["path"] != plan["path"]:
            add("plan_changed")
    else:  # capture or none
        if ext:
            add("plan_appeared")
        # With an externalized plan, plan_appeared is already established, so
        # the observed draft is not looked up at all.
        obs_draft_exists = (not ext and obs_draft is not None
                            and draft_state(obs_draft["path"]) == "exists")
        if kind == "none" and (obs_capture is not None or obs_draft_exists):
            add("plan_appeared")
        if kind == "capture":
            if obs_draft_exists:
                add("plan_appeared")
            if obs_capture is not None:
                if plan["capture"] == "partial" or obs_capture["capture"] == "partial":
                    add("plan_unverifiable")
                elif obs_capture["sha256"] != plan["sha256"]:
                    add("plan_changed")

    # An observed draft is consulted only while no plan is externalized: once
    # one is, the file is authoritative (rule (a)) and the observation is not
    # an input of the verdict. Until then, whatever the basis kind, a draft
    # item in K that is confirmed gone means the source can no longer be
    # checked, and one that cannot be reached or re-read is a read error
    # (`inputs` reports it unavailable). Reasons found above are kept.
    if live.plan_state == "absent" and obs_draft is not None:
        state, _raw = read_draft(obs_draft["path"])
        if state == "gone":
            add("plan_source_gone")
        elif state == "error":
            add("read_error")

    if kind == "capture" and plan["capture"] == "partial" and not any(
            r in reasons for r in ("plan_appeared", "plan_changed", "plan_unverifiable")):
        add("plan_partial")

    if any(r in UNKNOWN_REASONS for r in reasons):
        state = "unknown"
    elif any(r in STALE_REASONS for r in reasons):
        state = "stale"
    else:
        state = "fresh"
    return state, reasons


def record_verdict(root, tid, live=None):
    """(state, reasons, record) for `show` / `read_entry`. The task and plan
    are read only when there is a record to judge (a caller-supplied `live` is
    used as given)."""
    state, rec = load_record(root, tid)
    if state == "absent":
        return "absent", [], None
    if state == "error":
        return "unknown", ["read_error"], None
    if state == "unreadable":
        return "unknown", ["record_unreadable"], None
    if live is None:
        live = Live(root, tid)
    if live.task_state == "ok" and rec["task_created_at"] != live.created_at:
        return "absent", ["other_incarnation"], None
    verdict, reasons = evaluate(rec["basis"], rec["observations"], live)
    return verdict, reasons, rec


# --- lock -------------------------------------------------------------------------

class TaskLock:
    """fcntl lock at <root>/.aitask-plainwords/.locks/<id>.lock (outside the
    store dir, so prune can remove the whole store while holding it). Taken
    non-blocking with a short bounded retry: a busy lock is exit 3, never a
    wait."""

    def __init__(self, root, tid):
        self.root = root
        self.path = os.path.join(store_dir(root), ".locks", f"{tid}.lock")
        self.fh = None

    def __enter__(self):
        # Nothing is created until the store root and the lock dir are known
        # to be real directories of this root: a symlinked root (or .locks)
        # would otherwise receive the lock file before write_record refuses.
        _check_store_path(self.root)
        locks = os.path.dirname(self.path)
        try:
            for d in (store_dir(self.root), locks):
                try:
                    os.mkdir(d)
                except FileExistsError:
                    pass
                if os.path.islink(d) or not os.path.isdir(d):
                    raise WriteError(f"refusing to lock: {d} is not a directory")
            # O_NONBLOCK: a FIFO at the lock path would otherwise block the
            # open itself, before the bounded retry below ever starts.
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND
                         | os.O_NOFOLLOW | os.O_NONBLOCK, 0o644)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise WriteError(f"refusing to lock: {self.path} is not a regular file")
            self.fh = os.fdopen(fd, "a")
        except OSError as exc:
            raise WriteError(f"cannot open lock {self.path}: {exc}") from exc
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
                    self.fh.close()
                    raise WriteError(f"cannot lock {self.path}: {exc}") from exc
                if time.monotonic() >= deadline:
                    self.fh.close()
                    raise LockBusy()
                time.sleep(LOCK_STEP_S)

    def __exit__(self, *exc):
        try:
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        finally:
            self.fh.close()
        return False


def _check_store_path(root):
    """Refuse a store root that is a symlink or not a directory (WriteError)."""
    base = store_dir(root)
    if os.path.islink(base) or (os.path.lexists(base) and not os.path.isdir(base)):
        raise WriteError(f"refusing to use {base}: not a directory of this root")


def write_record(root, tid, record):
    sdir = os.path.join(store_dir(root), tid)
    path = os.path.join(sdir, RECORD_NAME)
    if os.path.islink(store_dir(root)) or os.path.islink(sdir) or os.path.islink(path):
        raise WriteError(f"refusing to write through a symlink under {store_dir(root)}")
    try:
        os.makedirs(sdir, exist_ok=True)
        atomic_write_text(path, json.dumps(record, indent=2, sort_keys=True) + "\n")
    except OSError as exc:
        raise WriteError(f"cannot write {path}: {exc}") from exc


def new_revision() -> str:
    return secrets.token_hex(16)


def now_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


# --- verbs ------------------------------------------------------------------------

def _out(lines):
    sys.stdout.write("".join(line + "\n" for line in lines))


def _read_stdin_text():
    data = sys.stdin.buffer.read()
    try:
        return data.decode("utf-8"), len(data)
    except UnicodeDecodeError:
        return None, len(data)


def _resolve_draft_arg(path):
    """The absolute draft path. A malformed argument (not .md, a symlink, no
    such regular file) is a usage error; a draft that cannot be reached (a
    directory without search permission) is a read failure, answered as
    READ_ERROR by the verb."""
    full = os.path.abspath(os.path.expanduser(path))
    if not full.endswith(".md"):
        raise UsageError(f"--plan-draft must be a regular .md file: {path}")
    try:
        if stat.S_ISLNK(os.lstat(full).st_mode):
            raise UsageError(f"--plan-draft must be a regular .md file: {path}")
    except (FileNotFoundError, NotADirectoryError):
        raise UsageError(f"--plan-draft must be a regular .md file: {path}") from None
    except OSError as exc:
        raise ReadFailure(f"cannot read draft {full}: {exc}") from exc
    state = draft_state(full)
    if state == "gone":
        raise UsageError(f"--plan-draft must be a regular .md file: {path}")
    if state == "error":
        raise ReadFailure(f"cannot read draft {full}")
    return full


def _record_token_line(rec):
    if rec is None:
        return "RECORD:-"
    return "RECORD:" + encode_record_token(rec["task_id"], rec["task_created_at"],
                                           rec["revision"])


# Each verb is a core that takes its stdin text as a parameter, returns its
# output lines and raises the store's exceptions, plus a thin `cmd_*` wrapper
# that reads stdin and prints. The producer flow (plain_words_flow.py)
# composes the cores; the CLI output of every verb is the wrapper's.

def _inputs_lines(root, tid, draft_path=None, capture=False, capture_text=None,
                  partial=False):
    """`draft_path` is already resolved (_resolve_draft_arg); `capture_text`
    is the decoded capture (None when it was not valid UTF-8)."""
    if capture and (capture_text is None or capture_text.strip() == ""):
        return ["NO_CAPTURE"]
    live = Live(root, tid)
    if live.task_state == "missing":
        return ["NO_TASK"]
    require_readable(live)
    # The draft named on the command line is read once, here. It must be
    # readable whichever source wins: with an externalized plan it is the
    # DRAFT_STATUS comparison, and an unreadable draft compared as "differs"
    # would report a revision that may not exist.
    draft_raw = None
    if draft_path:
        state, draft_raw = read_draft(draft_path)
        if state != "ok":
            raise ReadFailure(f"cannot read draft {draft_path}")
    rec = live_record(root, tid, live)
    known, _u = known_and_unaccounted(rec)

    lines = []
    known_draft = None
    plan = {"kind": "none", "sha256": None, "path": None, "capture": None}
    plan_text = None
    known_used = False
    if live.plan_state == "ok":
        plan = {"kind": "file", "sha256": live.plan_sha, "path": None, "capture": None}
        plan_text = live.plan_text
        if draft_path:
            same = sha256_text(normalize_plan(draft_raw)) == live.plan_sha
            lines.append("DRAFT_STATUS:" + ("same" if same else "differs"))
    elif draft_path:
        plan = {"kind": "draft", "sha256": sha256_text(normalize_plan(draft_raw)),
                "path": draft_path, "capture": None}
        plan_text = strip_yaml_header(draft_raw)
    else:
        # Neither the file nor an explicit draft won, so only now is a known
        # draft read. It is reused only when it can be re-read; otherwise it
        # is reported below as KNOWN_PLAN_UNAVAILABLE (gone or unreadable).
        if "draft" in known:
            state, raw = read_draft(known["draft"]["path"])
            if state == "ok":
                known_draft = (known["draft"]["path"], raw)
        if known_draft is not None:
            path, raw = known_draft
            plan = {"kind": "draft", "sha256": sha256_text(normalize_plan(raw)),
                    "path": path, "capture": None}
            plan_text = strip_yaml_header(raw)
            known_used = True
        elif capture:
            plan = {"kind": "capture",
                    "sha256": sha256_text(normalize_capture(capture_text)),
                    "path": None, "capture": "partial" if partial else "complete"}
            plan_text = capture_text
    basis = encode_basis(tid, live.created_at, live.body_sha, plan)
    head = ["BASIS:" + basis, _record_token_line(rec), "PLAN_SOURCE:" + plan["kind"]]
    if plan["kind"] == "draft":
        head.append("PLAN_PATH:" + enc(plan["path"]))
        head.append("PLAN_KNOWN:" + ("yes" if known_used else "no"))
    if plan["kind"] == "capture":
        head.append("PLAN_CAPTURE:" + plan["capture"])
    if plan["kind"] == "none":
        for kind in ("draft", "capture"):
            item = known.get(kind)
            if item is not None and (kind == "capture" or known_draft is None):
                head.append("KNOWN_PLAN_UNAVAILABLE:" + kind)
    nonce = secrets.token_hex(8)
    body = ["TASK_TEXT_BEGIN:" + nonce, live.body_text.rstrip("\n"),
            "TASK_TEXT_END:" + nonce]
    if plan_text is not None:
        body += ["PLAN_TEXT_BEGIN:" + nonce, plan_text.rstrip("\n"),
                 "PLAN_TEXT_END:" + nonce]
    return head + lines + body


def cmd_inputs(root, tid, draft=None, capture=False, partial=False):
    if partial and not capture:
        raise UsageError("--partial requires --plan-capture")
    if draft and capture:
        raise UsageError("--plan-draft and --plan-capture are exclusive")
    draft_path = _resolve_draft_arg(draft) if draft else None
    capture_text = _read_stdin_text()[0] if capture else None
    _out(_inputs_lines(root, tid, draft_path, capture, capture_text, partial))
    return 0


def check_text(text):
    """The save refusal for EMPTY / TOO_LARGE / BAD_TEXT, or None."""
    if text is None:
        return "BAD_TEXT:encoding"
    if text.strip() == "":
        return "EMPTY"
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        return "TOO_LARGE"
    if HEADING_RE.search(text):
        return "BAD_TEXT:heading"
    if FENCE_RE.search(text):
        return "BAD_TEXT:fence"
    return None


def _check_producer(producer, agent):
    if producer not in PRODUCERS:
        raise UsageError(f"--producer must be one of {', '.join(PRODUCERS)}")
    if agent is not None and ("\n" in agent or "\r" in agent):
        raise UsageError("--agent must be one line")


def _save_lines(root, tid, basis_token, producer, agent, text):
    """`text` is the decoded text to save (None when it was not valid UTF-8)."""
    _check_producer(producer, agent)
    with TaskLock(root, tid):
        live = Live(root, tid)
        if live.task_state == "missing":
            return ["ARCHIVED"]
        require_readable(live)
        refusal = check_text(text)
        if refusal:
            return [refusal]
        parsed = parse_basis(basis_token)
        if parsed is None:
            return ["BAD_BASIS:grammar"]
        b_tid, b_created, basis = parsed
        if b_tid != tid:
            return ["BAD_BASIS:task"]
        if live.task_state != "ok" or b_created != live.created_at:
            return ["BAD_BASIS:incarnation"]
        rec = live_record(root, tid, live)
        incoming_plan = basis["plan"]
        if rec is not None and incoming_plan["kind"] == "capture" \
                and incoming_plan["capture"] == "partial":
            own = rec["basis"]["plan"]
            if own["kind"] in ("file", "draft") or \
                    (own["kind"] == "capture" and own["capture"] == "complete"):
                return ["KEPT_COMPLETE"]
        _k, unaccounted = known_and_unaccounted(rec, basis)
        # Every read the decision depends on must have succeeded. A failed one
        # (an unreadable draft behind the existing or the incoming verdict)
        # would make a fresh record look replaceable, so the save is refused
        # and nothing is written.
        incoming_state, incoming_reasons = evaluate(basis, {}, live)
        if "read_error" in incoming_reasons:
            raise ReadFailure("a draft the incoming basis names cannot be read")
        if rec is not None:
            existing_state, existing_reasons = evaluate(rec["basis"], rec["observations"], live)
            if "read_error" in existing_reasons:
                raise ReadFailure("plan evidence of the existing record cannot be read")
            if existing_state == "fresh" and (incoming_state != "fresh" or unaccounted):
                return ["KEPT_NEWER"]
        record = {
            "format": FORMAT,
            "task_id": tid,
            "task_created_at": live.created_at,
            "revision": new_revision(),
            "generated_at": now_stamp(),
            "producer": producer,
            "agent": agent,
            "basis": basis,
            "observations": {"draft": unaccounted.get("draft"),
                             "capture": unaccounted.get("capture")},
            "text": text,
        }
        write_record(root, tid, record)
    return [f"SAVED:{len(text.encode('utf-8'))}"]


def cmd_save(root, tid, basis_token, producer, agent=None):
    _check_producer(producer, agent)
    text, _n = _read_stdin_text()
    _out(_save_lines(root, tid, basis_token, producer, agent, text))
    return 0


def _observe_lines(root, tid, expect_token, draft_path=None, capture=False,
                   capture_text=None, partial=False):
    """Exactly one of `draft_path` (resolved) / `capture` is given."""
    if capture and (capture_text is None or capture_text.strip() == ""):
        return ["NO_CAPTURE"]
    parsed = parse_record_token(expect_token)
    if parsed is None:
        return ["BAD_RECORD:grammar"]
    t_tid, t_created, t_rev = parsed
    if t_tid != tid:
        return ["BAD_RECORD:task"]
    with TaskLock(root, tid):
        live = Live(root, tid)
        require_readable(live)
        if live.task_state != "ok" or t_created != live.created_at:
            return ["BAD_RECORD:incarnation"]
        rec = live_record(root, tid, live)
        if rec is None:
            return ["OBSERVE_SKIPPED:no_record"]
        if rec["revision"] != t_rev:
            return ["OBSERVE_SKIPPED:record_changed"]
        plan = rec["basis"]["plan"]
        if draft_path:
            if plan["kind"] == "draft" and plan["path"] == draft_path:
                return ["OBSERVE_UNCHANGED"]
            state, sha = draft_digest(draft_path)
            if state != "ok":
                raise ReadFailure(f"cannot read draft {draft_path}")
            rec["observations"]["draft"] = {"kind": "draft", "path": draft_path,
                                            "sha256": sha}
            result = "OBSERVED:draft"
        else:
            sha = sha256_text(normalize_capture(capture_text))
            cap = "partial" if partial else "complete"
            if cap == "complete" and plan["kind"] == "capture" \
                    and plan["capture"] == "complete" and plan["sha256"] == sha:
                # A confirmation is new evidence even with nothing to clear:
                # the revision rotates, so a capture taken before it can no
                # longer pass an observe with the older token.
                rec["observations"]["capture"] = None
                result = "OBSERVE_CONFIRMED"
            else:
                rec["observations"]["capture"] = {"kind": "capture", "sha256": sha,
                                                  "capture": cap}
                result = "OBSERVED:capture"
        rec["revision"] = new_revision()
        write_record(root, tid, rec)
    return [result]


def cmd_observe(root, tid, expect_token, draft=None, capture=False, partial=False):
    if partial and not capture:
        raise UsageError("--partial requires --plan-capture")
    if bool(draft) == bool(capture):
        raise UsageError("observe needs exactly one of --plan-draft / --plan-capture")
    draft_path = _resolve_draft_arg(draft) if draft else None
    capture_text = _read_stdin_text()[0] if capture else None
    _out(_observe_lines(root, tid, expect_token, draft_path, capture, capture_text,
                        partial))
    return 0


def _show_lines(root, tid):
    state, reasons, rec = record_verdict(root, tid)
    lines = ["STATE:" + state] + ["REASON:" + r for r in reasons]
    if rec is not None:
        b = rec["basis"]
        lines += [
            "GENERATED_AT:" + enc(rec["generated_at"]),
            "PRODUCER:" + rec["producer"],
            "PLAN_SOURCE:" + b["plan"]["kind"],
            "BASIS:" + encode_basis(rec["task_id"], rec["task_created_at"],
                                    b["body_sha256"], b["plan"]),
            _record_token_line(rec),
        ]
        lines += ["TEXT:" + enc(line) for line in rec["text"].rstrip("\n").split("\n")]
    else:
        lines.append("RECORD:-")
    return lines


def cmd_show(root, tid):
    _out(_show_lines(root, tid))
    return 0


def cmd_prune(root, tid):
    base = store_dir(root)
    if not os.path.lexists(base):  # the only pre-lock exit: no store root at all
        _out(["PRUNED:absent"])
        return 0
    with TaskLock(root, tid):  # refuses a symlinked or non-directory root
        sdir = os.path.join(base, tid)
        if os.path.islink(sdir):
            raise WriteError(f"refusing to prune {sdir}: it is a symlink")
        if not os.path.isdir(sdir):
            _out(["PRUNED:absent"])
            return 0
        # Only ever delete under our own root.
        canonical = os.path.realpath(sdir)
        if canonical != os.path.join(os.path.realpath(base), tid):
            raise WriteError(f"refusing to prune {sdir}: it resolves outside {base}")
        try:
            for name in os.listdir(sdir):
                path = os.path.join(sdir, name)
                if os.path.isfile(path) and not os.path.islink(path):
                    os.unlink(path)
            os.rmdir(sdir)  # fails, and is reported, if anything else is left
        except OSError as exc:
            raise WriteError(f"cannot prune {sdir}: {exc}") from exc
    _out([f"PRUNED:{tid}"])
    return 0


# --- library API for the TUIs -----------------------------------------------------

def read_entry(root, task_id) -> Entry:
    """The entry for one task, for display. Never raises: any exception reads
    as `unknown` with `read_error`. `root` is always explicit (bare ids collide
    across projects)."""
    try:
        tid = canonical_id(str(task_id))
        return _entry_from(*record_verdict(str(root), tid))
    except Exception:
        return _UNKNOWN_ENTRY


_UNKNOWN_ENTRY = Entry("unknown", ("read_error",), None, None, None, None)


def _entry_from(state, reasons, rec) -> Entry:
    if rec is None:
        return Entry(state, tuple(reasons), None, None, None, None)
    return Entry(state, tuple(reasons), rec["text"], rec["generated_at"],
                 rec["producer"], rec["basis"]["plan"]["kind"])




def display_for_task_file(root, task_path, created_at):
    """The `Display` for the task a surface SHOWS, or None. Never raises.

    `task_path` is the displayed task's file and `created_at` its incarnation
    (`created_at_of` over the displayed object's metadata).

    - Absent first, like `read_entry` / `show`: with no record nothing else is
      read, so a task-lookup error never shows a section for a task that has
      no record.
    - `task_path` must be the active file the store resolves for its id, so an
      archived copy or a foreign file shows nothing.
    - The displayed object's incarnation must be the live file's and the
      record's: a task object loaded before its file was deleted and
      recreated at the same path shows nothing.
    - A failed lookup while a record exists reads `unknown`, never absent."""
    try:
        tid = task_id_for_file(task_path)
        if tid is None:
            return None
        root = str(root)
        if load_record(root, tid)[0] == "absent":
            return None
        live = Live(root, tid)
        if live.task_state == "missing":
            return None
        if live.task_path is None:  # the lookup failed: identity unknown
            return display_entry(_UNKNOWN_ENTRY)
        if not os.path.samefile(live.task_path, task_path):
            return None
        if live.task_state == "ok" and live.created_at != created_at:
            return None  # the displayed object is another incarnation
        state, reasons, rec = record_verdict(root, tid, live)
        if rec is not None and rec["task_created_at"] != created_at:
            return None  # also covers a task file that could not be read
        return display_entry(_entry_from(state, reasons, rec))
    except Exception:
        return display_entry(_UNKNOWN_ENTRY)


# --- CLI ------------------------------------------------------------------------

def build_parser():
    ap = argparse.ArgumentParser(
        prog="aitask_plain_words.sh", add_help=True,
        epilog="Producer flow verbs (begin, prepare, finish, readback): "
               "aitask_plain_words.sh <verb> --help.")
    sub = ap.add_subparsers(dest="verb", required=True)
    p = sub.add_parser("inputs")
    p.add_argument("task_id")
    p.add_argument("--plan-draft")
    p.add_argument("--plan-capture", action="store_true")
    p.add_argument("--partial", action="store_true")
    p = sub.add_parser("save")
    p.add_argument("task_id")
    p.add_argument("--basis", required=True)
    p.add_argument("--producer", required=True)
    p.add_argument("--agent")
    p = sub.add_parser("observe")
    p.add_argument("task_id")
    p.add_argument("--expect-record", required=True)
    p.add_argument("--plan-draft")
    p.add_argument("--plan-capture", action="store_true")
    p.add_argument("--partial", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("task_id")
    p = sub.add_parser("prune")
    p.add_argument("task_id")
    return ap


FLOW_VERBS = ("begin", "prepare", "finish", "readback")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] in FLOW_VERBS:
        # The producer flow composes this module's cores; imported only for its
        # verbs, so a TUI importing the store never loads it.
        import plain_words_flow
        return plain_words_flow.main(argv)
    ap = build_parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else 0
    root = os.getcwd()
    try:
        tid = canonical_id(args.task_id)
        if args.verb == "inputs":
            return cmd_inputs(root, tid, args.plan_draft, args.plan_capture, args.partial)
        if args.verb == "save":
            return cmd_save(root, tid, args.basis, args.producer, args.agent)
        if args.verb == "observe":
            return cmd_observe(root, tid, args.expect_record, args.plan_draft,
                               args.plan_capture, args.partial)
        if args.verb == "show":
            return cmd_show(root, tid)
        return cmd_prune(root, tid)
    except UsageError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return EXIT_USAGE
    except ReadFailure as exc:
        _out(["READ_ERROR:" + enc(exc)])
        return 0
    except LockBusy:
        _out(["LOCK_BUSY"])
        return EXIT_BUSY
    except WriteError as exc:
        _out(["WRITE_ERROR:" + enc(exc)])
        return EXIT_WRITE


if __name__ == "__main__":
    sys.exit(main())
