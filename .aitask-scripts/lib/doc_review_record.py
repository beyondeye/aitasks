#!/usr/bin/env python3
"""doc_review_record.py - the documentation review record (t2369).

Binds each documentation review result to the bytes that were reviewed, the
guide they were reviewed against and the implementation files the checked
claims rest on, so task-workflow Step 8 can tell whether the documentation it
is about to commit is the revision that was reviewed.

CLI: .aitask-scripts/aitask_doc_review.sh. Design record (states, key inputs,
refusals): aidocs/framework/doc_review_record.md.

State lives under <root>/<task_id>/doc_review/ (root: $AIT_DOC_REVIEW_DIR, else
.aitask-gates in the current directory):

    record.json         the record (format 1), rewritten atomically under a lock
    snapshots/<sha256>  frozen, content-addressed copies of reviewed text, of
                        the guide and of the review procedure

Pages and the record are relative to the CURRENT directory (the work tree). The
guide and the review procedure are resolved against the repository this script
lives in, so a linked worktree runs the main checkout's copy.

Every verb prints `KEY:value` lines and exits 0, except `guard`, the one
decision verb: it exits 0 only for GUARD:clean. Field text is percent-encoded
(%25, %0D, %0A, %7C).
"""
from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atomic_write import atomic_write_text  # noqa: E402

FORMAT = 1
DEFAULT_BUDGET = 3
GUIDE_KEY = "doc_update.guide"
GUIDE_DEFAULT = "aitasks/metadata/doc_update_guide.md"
PROCEDURE_REL = ".claude/skills/aitask-docs-review/SKILL.md"
GATE_TIMEOUT_S = 60

_FINDINGS = r"findings:[0-9]+"
LEVEL_RE = re.compile(rf"^(ok|{_FINDINGS}|not-run\(no-level-model\))$")
PROSE_RE = re.compile(rf"^(ok|{_FINDINGS})$")
CLAIMS_RE = re.compile(rf"^(ok|{_FINDINGS}|not-run)$")
READER_VALUES = (
    "subagent", "self-review", "not-run(not-beginner)", "not-run(untagged)",
    "not-run(cap)", "not-run(no-level-model)",
)
SOURCE_RE = re.compile(r"^(step8|gate:[A-Za-z0-9._:+-]+)$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
TASK_RE = re.compile(r"^[0-9]+(_[0-9]+)?$")
RECEIPT_RE = re.compile(r"^[^:\s|]+:[^\s|]+$")


class Refused(Exception):
    """A verb's documented refusal: printed as its refusal line, exit 0."""


# --- encoding ---------------------------------------------------------------

def enc(text) -> str:
    return (str(text).replace("%", "%25").replace("\r", "%0D")
            .replace("\n", "%0A").replace("|", "%7C"))


def out(line: str) -> None:
    sys.stdout.write(line + "\n")


# --- hashing ----------------------------------------------------------------

def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_state(path: str):
    """('absent', None) | ('unreadable', None) | ('file', sha256).

    A symbolic link is 'unreadable', whatever it points at: git commits the
    link, not the bytes behind it, so hashing through it would let a link
    redirected to a file with the same text keep its review.
    """
    if not os.path.lexists(path):
        return "absent", None
    if os.path.islink(path) or not os.path.isfile(path):
        return "unreadable", None
    try:
        with open(path, "rb") as fh:
            return "file", sha_bytes(fh.read())
    except OSError:
        return "unreadable", None


def safe_path(path: str):
    """The normalized repo-relative path, or None when it is not one."""
    if not path or path.startswith("/"):
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        return None
    if ".." in path.split("/"):
        return None
    norm = posixpath.normpath(path)
    if norm in (".", "") or norm.startswith("../") or norm.startswith("/"):
        return None
    return norm


def unique(paths):
    seen, ordered = set(), []
    for p in paths:
        if p not in seen:
            seen.add(p)
            ordered.append(p)
    return ordered


# --- guide and key ----------------------------------------------------------

class Guide:
    """The effective guide: tri-state, never "empty means none or failed"."""

    def __init__(self, state, rel=None, path=None, data=None, reason=None):
        self.state = state      # ok | none | error
        self.rel = rel
        self.path = path
        self.data = data
        self.reason = reason

    def line(self) -> str:
        if self.state == "ok":
            return "GUIDE:ok|" + enc(self.path)
        if self.state == "none":
            return "GUIDE:none"
        return "GUIDE:error|" + enc(self.reason)

    def sha(self):
        return sha_bytes(self.data) if self.state == "ok" else "none"


def guide_root(args) -> Path:
    raw = getattr(args, "guide_root", None) or os.environ.get("AIT_DOC_REVIEW_GUIDE_ROOT")
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parents[2]


def resolve_guide(root: Path) -> Guide:
    """Resolve `doc_update.guide` with the seeded default, strictly.

    Same candidate order as config_utils.resolve_config_path (configured value,
    then the default), but a config that cannot be read or parsed is an error
    here, never an empty answer.
    """
    cfg_path = root / "aitasks" / "metadata" / "project_config.yaml"
    cfg = {}
    if cfg_path.exists():
        try:
            import yaml
        except ImportError:
            return Guide("error", reason="pyyaml_missing")
        try:
            loaded = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        except OSError:
            return Guide("error", reason="config_unreadable")
        except Exception:  # yaml.YAMLError, UnicodeDecodeError
            return Guide("error", reason="config_unparseable")
        if loaded is None:
            loaded = {}
        if not isinstance(loaded, dict):
            return Guide("error", reason="config_not_a_mapping")
        cfg = loaded
    val = cfg
    for part in GUIDE_KEY.split("."):
        val = val.get(part) if isinstance(val, dict) else None
    configured = val.strip() if isinstance(val, str) and val.strip() else None
    for candidate in (configured, GUIDE_DEFAULT):
        if not candidate:
            continue
        full = root / candidate
        if not full.is_file():
            continue
        try:
            data = full.read_bytes()
        except OSError:
            return Guide("error", reason="guide_unreadable:" + candidate)
        shown = candidate if _same_dir(root, Path.cwd()) else str(full)
        return Guide("ok", rel=candidate, path=shown, data=data)
    return Guide("none")


def _same_dir(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False


def read_procedure(root: Path):
    try:
        return (root / PROCEDURE_REL).read_bytes()
    except OSError:
        return None


def make_key(guide_sha: str, procedure_sha: str) -> str:
    text = f"doc-review-key/v1\nguide:{guide_sha}\nprocedure:{procedure_sha}\n"
    return sha_bytes(text.encode("utf-8"))


def effective_key(root: Path):
    """(guide, key) for the guide and procedure as they are now; key is None
    when the guide could not be resolved."""
    guide = resolve_guide(root)
    if guide.state == "error":
        return guide, None
    proc = read_procedure(root)
    return guide, make_key(guide.sha(), sha_bytes(proc) if proc is not None else "missing")


# --- record -----------------------------------------------------------------

class Store:
    def __init__(self, task_id: str):
        task = task_id[1:] if task_id.startswith("t") else task_id
        if not TASK_RE.match(task):
            raise SystemExit(f"doc_review: invalid task id: {task_id}")
        self.task = task
        base = os.environ.get("AIT_DOC_REVIEW_DIR") or ".aitask-gates"
        self.dir = Path(base) / task / "doc_review"
        self.record_path = self.dir / "record.json"
        self.snap_dir = self.dir / "snapshots"
        self.state = "missing"     # ok | missing | unreadable
        self.data = self._empty()
        self._lock_fh = None

    @staticmethod
    def _empty():
        return {"format": FORMAT, "entries": {}, "keys": {}, "page_snapshots": {}}

    def load(self):
        try:
            raw = self.record_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            self.state, self.data = "missing", self._empty()
            return self
        except OSError:
            self.state, self.data = "unreadable", self._empty()
            return self
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get("format") != FORMAT:
                raise ValueError("format")
            for field in ("entries", "keys", "page_snapshots"):
                if not isinstance(data.setdefault(field, {}), dict):
                    raise ValueError(field)
            for entry in data["entries"].values():
                if not isinstance(entry, dict) or entry.get("kind") not in ("page", "deleted"):
                    raise ValueError("entry")
        except (ValueError, TypeError):
            self.state, self.data = "unreadable", self._empty()
            return self
        self.state, self.data = "ok", data
        return self

    def lock(self):
        """Take the writer lock, then (re)load: every write is a locked
        read-modify-write, since the atomic rename alone serializes nothing."""
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock_fh = open(self.dir / "record.lock", "w")
        fcntl.flock(self._lock_fh, fcntl.LOCK_EX)
        return self.load()

    def save(self):
        atomic_write_text(str(self.record_path),
                          json.dumps(self.data, indent=1, sort_keys=True) + "\n")
        self.state = "ok"

    def writable(self):
        if self.state == "unreadable":
            raise Refused("record_unreadable")

    def budget(self) -> int:
        val = self.data.get("reader_budget_left")
        return val if isinstance(val, int) and val >= 0 else DEFAULT_BUDGET

    def snapshot_file(self, sha: str) -> Path:
        return self.snap_dir / sha

    def freeze(self, data: bytes) -> str:
        """Store `data` content-addressed; returns its sha256."""
        sha = sha_bytes(data)
        target = self.snapshot_file(sha)
        if file_state(str(target)) == ("file", sha):
            return sha
        self.snap_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.snap_dir), prefix="." + sha[:12] + ".",
                                   suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.chmod(tmp, 0o444)
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return sha


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- page states ------------------------------------------------------------

def basis_states(entry):
    rows = []
    for item in entry.get("basis") or []:
        state, sha = file_state(item.get("path", ""))
        if state == "file" and sha == item.get("sha256"):
            rows.append((item.get("path", ""), "same"))
        elif state == "file":
            rows.append((item.get("path", ""), "changed"))
        else:
            rows.append((item.get("path", ""), "missing"))
    return rows


def page_state(store: Store, key, raw_path: str):
    """(state, normalized path or the raw one when unsafe)."""
    path = safe_path(raw_path)
    if path is None:
        return "unreadable", raw_path
    state, sha = file_state(path)
    entry = store.data["entries"].get(path)
    if state == "unreadable":
        return "unreadable", path
    if state == "absent":
        if (entry and entry["kind"] == "deleted" and key and entry.get("review_key") == key
                and prior_of(store, path)[1] == entry.get("prior")):
            return "deleted_current", path
        return "deleted_unreviewed", path
    if not entry or entry["kind"] != "page":
        return "unreviewed", path
    if entry.get("page_sha256") != sha:
        return "changed", path
    if not key or entry.get("review_key") != key:
        return "rekeyed", path
    if entry.get("claims") == "not-run" or any(s != "same" for _, s in basis_states(entry)):
        return "claims_pending", path
    return "current", path


class Evaluation:
    """Everything `status` and `guard` derive from the record and the tree."""

    def __init__(self, store: Store, root: Path, raw_paths):
        self.store = store
        self.guide, self.key = effective_key(root)
        self.pages = [page_state(store, self.key, p) for p in unique(raw_paths)]
        self.states = {path: state for state, path in self.pages}
        self.paths = sorted(self.states)
        entries = store.data["entries"]
        self.open_findings = sum(
            1 for path, state in self.states.items()
            if state in ("current", "claims_pending")
            for item in all_findings(entries[path])
            if item.get("disposition") == "open")
        self.dropped = sorted(p for p in entries if p not in self.states)
        if (store.state == "unreadable" or self.guide.state == "error"
                or "unreadable" in self.states.values()):
            self.set = "unverifiable"
        elif not self.pages:
            self.set = "empty"
        elif all(s in ("current", "deleted_current") for s in self.states.values()):
            self.set = "current"
        else:
            self.set = "stale"

    def scope(self) -> str:
        presented = self.store.data.get("presented")
        if not isinstance(presented, dict):
            return "never_presented"
        if (self.guide.state == "error" or presented.get("guide_state") != self.guide.state
                or presented.get("review_key") != self.key
                or presented.get("paths") != self.paths):
            return "changed"
        return "same"

    def emit(self, with_scope: bool):
        store = self.store
        entries = store.data["entries"]
        out("RECORD:" + store.state)
        out(self.guide.line())
        out("REVIEW_KEY:" + (self.key or "-"))
        for state, path in self.pages:
            out(f"PAGE:{state}|{enc(path)}")
        for state, path in self.pages:
            entry = entries.get(path)
            if state in ("current", "claims_pending"):
                unresolved = all_findings(entry)
                out("RESULT:" + "|".join([
                    enc(path), "level=" + enc(entry.get("level", "")),
                    "prose=" + enc(entry.get("prose", "")),
                    "reader=" + enc(entry.get("reader", "")),
                    "claims=" + enc(entry.get("claims", "")),
                    f"unresolved={len(unresolved)}",
                    "source=" + enc(entry.get("source", "")),
                    "evidence=" + enc(entry.get("page_sha256", "")),
                ]))
                for item in unresolved:
                    out(f"FINDING:{enc(path)}|{enc(item.get('disposition', ''))}"
                        f"|{enc(item.get('finding', ''))}")
                for bpath, bstate in basis_states(entry):
                    out(f"BASIS:{enc(path)}|{bstate}|{enc(bpath)}")
            elif state == "deleted_current":
                for item in entry.get("facts") or []:
                    out(f"FACT:{enc(path)}|{enc(item.get('disposition', ''))}"
                        f"|{enc(item.get('fact', ''))}")
        for path in self.dropped:
            out("DROPPED:" + enc(path))
        out(f"OPEN_FINDINGS:{self.open_findings}")
        out(f"BUDGET_LEFT:{store.budget()}")
        if with_scope:
            out("SCOPE:" + self.scope())
        out("SET:" + self.set)


# --- verification shared by the stamping verbs ------------------------------

def verify_issued_key(store: Store, root: Path, key: str):
    """`stamp` / `stamp-deleted`: the key must be one `begin` issued, its frozen
    copies must still be what was read, and the guide must still be that one."""
    issued = store.data["keys"].get(key)
    if not isinstance(issued, dict):
        raise Refused("unknown_key")
    for sha in (issued.get("guide_sha"), issued.get("procedure_sha")):
        if sha in ("none", None):
            continue
        state, actual = file_state(str(store.snapshot_file(sha)))
        if state != "file":
            raise Refused("key_copy_missing")
        if actual != sha:
            raise Refused("key_copy_tampered")
    _guide, now = effective_key(root)
    if now != key:
        raise Refused("guide_changed")


def parse_basis(specs):
    basis = []
    for spec in specs or []:
        sha, sep, path = spec.partition(":")
        norm = safe_path(path) if sep else None
        if not SHA_RE.match(sha) or norm is None:
            raise Refused("invalid_basis")
        state, actual = file_state(norm)
        if state != "file" or actual != sha:
            raise Refused("basis_changed|" + enc(norm))
        basis.append({"path": norm, "sha256": sha})
    return basis


def read_items(path, text_field, reason):
    """A JSON list of {<text_field>, disposition}, both non-empty strings."""
    if not path:
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        raise Refused(reason)
    if not isinstance(data, list):
        raise Refused(reason)
    items = []
    for item in data:
        if not isinstance(item, dict):
            raise Refused(reason)
        text, disposition = item.get(text_field), item.get("disposition")
        if not (isinstance(text, str) and text.strip()
                and isinstance(disposition, str) and disposition.strip()):
            raise Refused(reason)
        items.append({text_field: text, "disposition": disposition})
    return items


def all_findings(entry):
    return (entry.get("unresolved") or []) + (entry.get("claim_findings") or [])


def claim_findings(claims: str, path):
    """The findings behind a `claims=findings:N` result: exactly N of them, each
    with a disposition. `ok` and `not-run` take none."""
    if not CLAIMS_RE.match(claims):
        raise Refused("invalid_value")
    items = read_items(path, "finding", "invalid_claim_findings")
    want = int(claims.split(":")[1]) if claims.startswith("findings:") else 0
    if claims == "findings:0" or len(items) != want:
        raise Refused("claim_findings_mismatch")
    return items


def need_path(raw: str) -> str:
    path = safe_path(raw)
    if path is None:
        raise Refused("unsafe_path")
    return path


def live_entry(store: Store, root: Path, path: str):
    """`stamp-claims` / `dispose`: an existing page entry that still describes
    the live page under the guide as it is now. Reads nothing from snapshots/."""
    entry = store.data["entries"].get(path)
    if not entry or entry["kind"] != "page":
        raise Refused("no_entry")
    state, sha = file_state(path)
    if state != "file" or sha != entry.get("page_sha256"):
        raise Refused("page_changed")
    _guide, key = effective_key(root)
    if not key or key != entry.get("review_key"):
        raise Refused("guide_changed")
    return entry


# --- prior version of a removed page ----------------------------------------

def _git(*argv):
    try:
        return subprocess.run(["git", *argv], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None


def prior_of(store: Store, path: str):
    """(kind, spec, readable ref, deleting commit line or None).

    kind: head | commit_parent | snapshot | none. The spec names the CONTENT
    that was read, not where it was found: `blob:<git blob id>` for both git
    kinds, `snapshot:<sha256>`, or `none`. A HEAD that moves to another version
    of the page therefore changes the spec, while committing the deletion (the
    same blob, now reached through the deleting commit's parent) does not.
    """
    def ok(proc):
        return proc is not None and proc.returncode == 0

    prefix = _git("rev-parse", "--show-prefix")
    if ok(prefix):
        in_repo = os.fsdecode(prefix.stdout).strip() + path
        blob = _git("rev-parse", "--verify", "--quiet", f"HEAD:{in_repo}")
        if ok(blob) and blob.stdout.strip():
            return ("head", "blob:" + os.fsdecode(blob.stdout).strip(),
                    f"HEAD:{in_repo}", None)
        log = _git("log", "-1", "--format=%H%x09%s", "--diff-filter=D", "--no-renames",
                   "--", path)
        if ok(log) and log.stdout.strip():
            sha, _, subject = os.fsdecode(log.stdout).strip().partition("\t")
            blob = _git("rev-parse", "--verify", "--quiet", f"{sha}^:{in_repo}")
            if re.match(r"^[0-9a-f]{40,64}$", sha) and ok(blob) and blob.stdout.strip():
                return ("commit_parent", "blob:" + os.fsdecode(blob.stdout).strip(),
                        f"{sha}^:{in_repo}", f"{sha}|{enc(subject)}")
    snap = store.data["page_snapshots"].get(path)
    if isinstance(snap, str) and file_state(str(store.snapshot_file(snap))) == ("file", snap):
        return "snapshot", f"snapshot:{snap}", str(store.snapshot_file(snap)), None
    return "none", "none", None, None


# --- verbs ------------------------------------------------------------------

def cmd_status(args):
    store = Store(args.task_id)
    if args.mark_presented:
        store.lock()
    else:
        store.load()
    ev = Evaluation(store, guide_root(args), args.paths)
    ev.emit(with_scope=args.against_presented)
    if args.mark_presented:
        if store.state != "unreadable" and ev.set in ("current", "empty"):
            store.data["presented"] = {
                "guide_state": ev.guide.state, "review_key": ev.key,
                "paths": ev.paths, "at": now_iso()}
            store.save()
            out("PRESENTED:stored")
        else:
            out("PRESENTED:not_stored|" + ev.set)
    return 0


def cmd_begin(args):
    store = Store(args.task_id).lock()
    root = guide_root(args)
    guide = resolve_guide(root)
    out(guide.line())
    if guide.state == "error":
        out("BEGIN_REFUSED:" + enc(guide.reason))
        return 0
    if store.state == "unreadable":
        out("BEGIN_REFUSED:record_unreadable")
        return 0
    proc = read_procedure(root)
    if proc is None:
        out("BEGIN_REFUSED:procedure_unreadable")
        return 0
    # The key is computed from the very bytes frozen here, so the copies the
    # reviewer reads and the key it stamps with cannot describe two guides.
    guide_sha = store.freeze(guide.data) if guide.state == "ok" else "none"
    proc_sha = store.freeze(proc)
    key = make_key(guide_sha, proc_sha)
    store.data["keys"][key] = {"guide_sha": guide_sha, "procedure_sha": proc_sha,
                               "at": now_iso()}
    store.save()
    if guide.state == "ok":
        out("GUIDE_COPY:" + enc(store.snapshot_file(guide_sha)))
    out("PROCEDURE_COPY:" + enc(store.snapshot_file(proc_sha)))
    out("REVIEW_KEY:" + key)
    return 0


def cmd_snapshot(args):
    raw = args.paths[0]
    try:
        path = need_path(raw)
        source = args.source_file or path
        state, _sha = file_state(source)
        if state != "file":
            raise Refused("source_" + state)
        store = Store(args.task_id).lock()
        store.writable()
        with open(source, "rb") as fh:
            sha = store.freeze(fh.read())
        store.data["page_snapshots"][path] = sha
        store.save()
    except Refused as exc:
        out(f"SNAPSHOT_REFUSED:{exc}|{enc(raw)}")
        return 0
    out(f"SNAPSHOT:{sha}|{enc(store.snapshot_file(sha))}|{enc(path)}")
    return 0


def cmd_digest(args):
    # The same path check `parse_basis` applies to `--basis`: a hash handed out
    # here for a path the stamp refuses (`invalid_basis`) could never be used.
    for path in args.paths:
        norm = safe_path(path)
        if norm is None:
            out(f"DIGEST_FAILED:invalid_path|{enc(path)}")
            continue
        state, sha = file_state(norm)
        if state == "file":
            out(f"SHA:{sha}|{enc(path)}")
        else:
            out(f"DIGEST_FAILED:{state}|{enc(path)}")
    return 0


def _stamping(args, body):
    """Run a stamping verb's `body(store, root, path)` under the writer lock."""
    raw = args.paths[0]
    try:
        path = need_path(raw)
        store = Store(args.task_id).lock()
        store.writable()
        body(store, guide_root(args), path)
        store.save()
    except Refused as exc:
        reason = str(exc)
        out(f"STAMP_REFUSED:{reason}" + ("" if "|" in reason else f"|{enc(raw)}"))
        return 0
    out("STAMPED:" + enc(path))
    return 0


def cmd_stamp(args):
    def body(store, root, path):
        verify_issued_key(store, root, args.review_key)
        if not SHA_RE.match(args.snapshot):
            raise Refused("snapshot_missing")
        state, actual = file_state(str(store.snapshot_file(args.snapshot)))
        if state != "file":
            raise Refused("snapshot_missing")
        if actual != args.snapshot:
            raise Refused("snapshot_tampered")
        if not (LEVEL_RE.match(args.level) and PROSE_RE.match(args.prose)
                and args.reader in READER_VALUES and SOURCE_RE.match(args.source)):
            raise Refused("invalid_value")
        found = claim_findings(args.claims, args.claim_findings_file)
        store.data["entries"][path] = {
            "kind": "page", "page_sha256": args.snapshot, "review_key": args.review_key,
            "level": args.level, "prose": args.prose, "reader": args.reader,
            "claims": args.claims, "claim_findings": found,
            "basis": parse_basis(args.basis),
            "unresolved": read_items(args.unresolved_file, "finding", "invalid_unresolved"),
            "source": args.source, "reviewed_at": now_iso()}
    return _stamping(args, body)


def cmd_stamp_claims(args):
    def body(store, root, path):
        entry = live_entry(store, root, path)
        found = claim_findings(args.claims, args.claim_findings_file)
        entry["claims"] = args.claims
        entry["basis"] = parse_basis(args.basis)
        entry["claim_findings"] = found
        entry["claims_checked_at"] = now_iso()
    return _stamping(args, body)


def cmd_dispose(args):
    def body(store, root, path):
        entry = live_entry(store, root, path)
        items = read_items(args.unresolved_file, "finding", "invalid_unresolved")
        before = [i.get("finding") for i in all_findings(entry)]
        if [i["finding"] for i in items] != before:
            raise Refused("findings_mismatch")
        split = len(entry.get("unresolved") or [])
        entry["unresolved"], entry["claim_findings"] = items[:split], items[split:]
    return _stamping(args, body)


def cmd_prior(args):
    raw = args.paths[0]
    path = safe_path(raw)
    if path is None:
        out("PRIOR_REFUSED:unsafe_path|" + enc(raw))
        return 0
    store = Store(args.task_id).load()
    kind, spec, ref, deleted_by = prior_of(store, path)
    out(f"PRIOR:{kind}" + (f"|{enc(ref)}" if ref else ""))
    if deleted_by:
        out("DELETED_BY:" + deleted_by)
    out("PRIOR_SPEC:" + spec)
    return 0


def cmd_since_task_commit(args):
    """Has a COMMITTED: path changed since this task last committed it?

    `aitask_change_surface.sh` labels a path COMMITTED: for any earlier commit
    tagged (t<id>), whatever happened to the path afterwards - a later commit by
    another task, or an uncommitted edit. This reports, per path:

      SINCE:same|<commit>|<path>      the working tree holds what that revision
                                      held (absent in both counts as same)
      SINCE:changed|<commit>|<path>   it differs (later commits and/or edits);
                                      followed by LATER_COMMIT:<sha>|<subject>
                                      for each later commit that touched it
      SINCE:no_task_commit|-|<path>   no commit tagged with this task touched it
      SINCE:unknown|-|<path>          git could not answer - not "same"
    """
    task = Store(args.task_id).task
    for raw in args.paths:
        path = safe_path(raw)
        if path is None:
            out(f"SINCE:unknown|-|{enc(raw)}")
            continue
        log = _git("log", "-1", "--format=%H", "--fixed-strings", f"--grep=(t{task})",
                   "--", path)
        if log is None or log.returncode != 0:
            out(f"SINCE:unknown|-|{enc(path)}")
            continue
        sha = os.fsdecode(log.stdout).strip()
        if not sha:
            out(f"SINCE:no_task_commit|-|{enc(path)}")
            continue
        # Compare CONTENT, not `git diff`: a diff ignores untracked files, so a
        # page the task's commit deleted and another task recreated (untracked)
        # would read as unchanged.
        prefix = _git("rev-parse", "--show-prefix")
        if prefix is None or prefix.returncode != 0:
            out(f"SINCE:unknown|-|{enc(path)}")
            continue
        in_repo = os.fsdecode(prefix.stdout).strip() + path
        then = _git("rev-parse", "--verify", "--quiet", f"{sha}:{in_repo}")
        then_blob = os.fsdecode(then.stdout).strip() if then is not None and then.returncode == 0 else ""
        if not os.path.lexists(path):
            now_blob = ""
        elif os.path.islink(path) or not os.path.isfile(path):
            out(f"SINCE:unknown|-|{enc(path)}")
            continue
        else:
            hashed = _git("hash-object", "--", path)
            if hashed is None or hashed.returncode != 0:
                out(f"SINCE:unknown|-|{enc(path)}")
                continue
            now_blob = os.fsdecode(hashed.stdout).strip()
        if then_blob == now_blob:
            out(f"SINCE:same|{sha}|{enc(path)}")
            continue
        out(f"SINCE:changed|{sha}|{enc(path)}")
        later = _git("log", "--format=%H%x09%s", f"{sha}..HEAD", "--", path)
        if later is not None and later.returncode == 0:
            for line in os.fsdecode(later.stdout).splitlines():
                lsha, _, subject = line.partition("\t")
                out(f"LATER_COMMIT:{lsha}|{enc(subject)}")
    return 0


def cmd_stamp_deleted(args):
    def body(store, root, path):
        verify_issued_key(store, root, args.review_key)
        if os.path.lexists(path):
            raise Refused("still_exists")
        if prior_of(store, path)[1] != args.prior:
            raise Refused("prior_mismatch")
        facts = read_items(args.facts_file, "fact", "invalid_facts")
        if not facts:
            raise Refused("invalid_facts")
        store.data["entries"][path] = {
            "kind": "deleted", "review_key": args.review_key, "prior": args.prior,
            "facts": facts, "reviewed_at": now_iso()}
    return _stamping(args, body)


def cmd_budget(args):
    store = Store(args.task_id)
    if args.spend is None and args.grant is None:
        store.load()
        out(f"BUDGET_LEFT:{store.budget()}")
        return 0
    store.lock()
    if store.state == "unreadable":
        out("BUDGET_REFUSED:record_unreadable")
        return 0
    left = store.budget()
    if args.spend is not None:
        if args.spend < 0 or args.spend > left:
            out(f"BUDGET_REFUSED:{left}")
            return 0
        left -= args.spend
    else:
        if args.grant < 0:
            out(f"BUDGET_REFUSED:{left}")
            return 0
        left += args.grant
    store.data["reader_budget_left"] = left
    store.save()
    out(f"BUDGET_LEFT:{left}")
    return 0


def receipt_outcome(task: str, receipt: str):
    """Ask the receipt store whether this receipt already has a review commit.

    ('applied'|'prepared'|'none'|'unknown', detail). Read-only; anything that is
    not a recognised answer is 'unknown'.
    """
    cmd = os.environ.get("AIT_DOC_REVIEW_GATE_CMD") or str(
        Path(__file__).resolve().parents[1] / "aitask_gate.sh")
    try:
        proc = subprocess.run([cmd, "commit-outcome", task, receipt], capture_output=True,
                              timeout=GATE_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return "unknown", "commit_outcome_not_run"
    if proc.returncode != 0:
        return "unknown", f"commit_outcome_exit_{proc.returncode}"
    lines = [ln for ln in os.fsdecode(proc.stdout).splitlines()
             if ln.startswith("COMMIT_OUTCOME:")]
    if len(lines) != 1:
        return "unknown", "commit_outcome_unparsed"
    kind, _, detail = lines[0][len("COMMIT_OUTCOME:"):].partition("|")
    if kind in ("applied", "prepared") and re.match(r"^[0-9a-f]{7,64}$", detail):
        return kind, detail
    if kind == "none" and not detail:
        return "none", ""
    if kind == "other":
        return "none", "other:" + detail
    return "unknown", "commit_outcome_unparsed"


def cmd_guard(args):
    store = Store(args.task_id).load()
    if args.receipt is not None:
        if not RECEIPT_RE.match(args.receipt):
            out("RECEIPT_OUTCOME:unknown|invalid_receipt")
        else:
            kind, detail = receipt_outcome(store.task, args.receipt)
            out("RECEIPT_OUTCOME:" + kind + (f"|{enc(detail)}" if detail else ""))
            if kind == "applied":
                # A commit for this receipt is already on its branch: nothing
                # new can land, so there is nothing for the guard to judge.
                out("GUARD:clean|existing_commit")
                return 0
    ev = Evaluation(store, guide_root(args), args.paths)
    ev.emit(with_scope=True)
    presented = store.data.get("presented")
    presented_paths = set(presented.get("paths") or []) if isinstance(presented, dict) else set()
    reasons = []
    if store.state == "unreadable":
        reasons.append("record_unreadable")
    if ev.guide.state == "error":
        reasons.append("guide_error")
    for state, path in ev.pages:
        if state == "unreadable":
            reasons.append("page_unreadable:" + enc(path))
    scope = ev.scope()
    if scope != "same":
        reasons.append("scope_" + scope)
    if ev.set == "stale":
        state, path = next((s, p) for s, p in ev.pages
                           if s not in ("current", "deleted_current"))
        reasons.append(f"set_stale:{state}:{enc(path)}")
    if ev.open_findings:
        reasons.append(f"open_findings:{ev.open_findings}")
    key = ev.key
    for raw, want in ([(p, "current") for p in args.committing]
                      + [(p, "deleted_current") for p in args.committing_deleted]):
        state, path = page_state(store, key, raw)
        if state == "unreadable":
            verdict = "unpresented" if safe_path(raw) is None else "mismatch"
        elif path not in presented_paths:
            verdict = "unpresented"
        elif (want == "current") == state.startswith("deleted_"):
            verdict = "mismatch"
        elif state != want:
            # Presented under the right flag but not current: the set verdict
            # already names it; here it is still a path that may not land.
            verdict = "presented"
            if not any(r.startswith("set_stale") for r in reasons):
                reasons.append(f"commit_path_stale:{state}:{enc(path)}")
        else:
            verdict = "presented"
        out(f"COMMIT_PATH:{verdict}|{enc(path)}")
        if verdict != "presented":
            reasons.append(f"commit_path_{verdict}:{enc(path)}")
    if reasons:
        out("GUARD:blocked|" + reasons[0])
        return 1
    out("GUARD:clean")
    return 0


# --- CLI --------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(prog="aitask_doc_review.sh")
    sub = parser.add_subparsers(dest="verb", required=True)

    def verb(name, func, task=True, paths="+"):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        p.add_argument("--guide-root", default=None,
                       help="resolve the guide and the review procedure here (test seam)")
        if task:
            p.add_argument("task_id")
        if paths:
            p.add_argument("paths", nargs=paths)
        return p

    p = verb("status", cmd_status, paths="*")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--mark-presented", action="store_true")
    mode.add_argument("--against-presented", action="store_true")

    verb("begin", cmd_begin, paths=None)

    p = verb("snapshot", cmd_snapshot)
    p.add_argument("--from", dest="source_file", default=None)

    verb("digest", cmd_digest, task=False)

    p = verb("stamp", cmd_stamp)
    p.add_argument("--review-key", required=True)
    p.add_argument("--snapshot", required=True)
    p.add_argument("--level", required=True)
    p.add_argument("--prose", required=True)
    p.add_argument("--reader", required=True)
    p.add_argument("--claims", required=True)
    p.add_argument("--basis", action="append", default=[])
    p.add_argument("--unresolved-file", default=None)
    p.add_argument("--claim-findings-file", default=None)
    p.add_argument("--source", default="step8")

    p = verb("stamp-claims", cmd_stamp_claims)
    p.add_argument("--claims", required=True)
    p.add_argument("--basis", action="append", default=[])
    p.add_argument("--claim-findings-file", default=None)

    p = verb("dispose", cmd_dispose)
    p.add_argument("--unresolved-file", required=True)

    verb("prior", cmd_prior)
    verb("since-task-commit", cmd_since_task_commit)

    p = verb("stamp-deleted", cmd_stamp_deleted)
    p.add_argument("--review-key", required=True)
    p.add_argument("--prior", required=True)
    p.add_argument("--facts-file", required=True)

    p = verb("budget", cmd_budget, paths=None)
    change = p.add_mutually_exclusive_group()
    change.add_argument("--spend", type=int, default=None)
    change.add_argument("--grant", type=int, default=None)

    p = verb("guard", cmd_guard, paths="*")
    p.add_argument("--committing", action="append", default=[])
    p.add_argument("--committing-deleted", action="append", default=[])
    p.add_argument("--receipt", default=None)
    return parser


def main(argv=None):
    sys.stdout.reconfigure(errors="surrogateescape")
    args = build_parser().parse_args(argv)
    if args.verb in ("snapshot", "stamp", "stamp-claims", "dispose", "prior",
                     "stamp-deleted") and len(args.paths) != 1:
        raise SystemExit(f"doc_review: {args.verb} takes exactly one path")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
