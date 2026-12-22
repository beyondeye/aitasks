"""archive_iter.py - Python archive iteration for numbered archive scheme.

Provides iterator functions that yield (filename, text_content) tuples from
numbered _bN/oldM.tar.zst archives, legacy old.tar.zst, and loose markdown files.

Usage:
    from archive_iter import iter_all_archived_markdown
    for name, content in iter_all_archived_markdown(Path("aitasks/archived")):
        process(name, content)

Failure reporting is opt-in. By default every reader is best-effort: a
directory that cannot be listed, an unreadable loose file, a corrupt or
truncated bundle, a missing ``zstd`` binary and an unparseable frontmatter are
skipped without a trace, so "no record" and "could not read" look alike. A
caller that must tell them apart (a scan that reports itself complete, t1957_3)
passes a list as the keyword-only ``errors`` argument; every failure that could
hide a record is then appended to it as ``"<path>: <reason>"``. Leaving
``errors`` unset keeps every reader best-effort.

``find_archived_markdown_by_id`` reads a loose archived file first and a bundle
second, and its result does not say which. A caller for which the SOURCE of the
copy matters (``trail_task_states``: a task known only from a bundle is treated
differently from a loose one) uses ``find_bundled_markdown_by_id``, which reads
bundles only.

The archive read rule is the one ``lib/archive_utils.sh`` implements for the
shell readers. Every archive that exists is read: each numbered
``_bD/oldN.tar.zst`` with its ``_bD/oldN.tar.gz`` twin, then ``old.tar.zst``
and ``old.tar.gz``.

- A lookup returns the first match in that order, so the ``.tar.zst`` copy of
  a file wins when both twins hold it.
- An iteration reads both twins, but skips a ``.tar.gz`` member that the
  ``.tar.zst`` twin also holds. The comparison key is the member name with
  every leading ``./`` stripped (``_member_key``).
- A ``.tar.zst`` member hides its ``.tar.gz`` copy only when the ``.tar.zst``
  copy was read in full (a "delivered" key). A truncated or unreadable member,
  or an unreadable ``.tar.zst`` twin, hides nothing. A failed read therefore
  never hides a readable ``.tar.gz`` copy, and it is still reported through
  ``errors``. (A consumer of ``archived_markdown_sources`` units that reads a
  ``.tar.gz`` unit without the exclusion, as trail discovery does for a twin it
  cannot vouch for, can see a file twice, never lose it.)

The iterators deduplicate by member key, exactly like the shell
``iter_all_archived_files``. A renamed record (one task id under different
filenames in the two twins) is yielded once per filename. A consumer that
counts TASKS rather than files applies ``first_per_task_id``.
"""

import fnmatch
import os
import re
import subprocess
import tarfile
import zlib
from pathlib import Path
from typing import Iterable, NamedTuple, Tuple

#: A task file name (``t42_x.md``, ``t42_3_x.md``) — only these are reported
#: when their frontmatter does not parse; any other ``.md`` is not a task.
_TASK_NAME_RE = re.compile(r"t\d+(?:_\d+)?_")

#: The task id of a task file name: ``t42_x.md`` -> ``42``, ``t42_3_x.md`` ->
#: ``42_3``.
_TASK_ID_RE = re.compile(r"t(\d+(?:_\d+)?)_")


def archived_task_id(name: str) -> str | None:
    """The task id of a task file name (``"200"``, ``"200_1"``), or ``None``
    for a name that is not a task file. Only the basename is read."""
    m = _TASK_ID_RE.match(os.path.basename(name))
    return m.group(1) if m else None


def first_per_task_id(entries: Iterable[Tuple[str, object]]):
    """Yield ``(name, payload)`` from ``entries``, keeping only the FIRST entry
    for each task id (``archived_task_id``). A name that is not a task file is
    passed through unchanged. Lazy, and it keeps only the ids it has seen.

    For a consumer that counts tasks rather than files. Over
    ``iter_all_archived_markdown`` — loose files, then the numbered
    ``.tar.zst`` bundles, then the ``.tar.gz`` ones — the first entry is the
    copy ``find_archived_markdown_by_id`` reads, for every record held in its
    own bundle (``archive_path_for_id``), which is the only place a writer puts
    one. A copy held in another task's bundle can come first; no writer
    produces one. Identity is the id in the name, never the text."""
    seen: set = set()
    for name, payload in entries:
        tid = archived_task_id(name)
        if tid is not None:
            if tid in seen:
                continue
            seen.add(tid)
        yield name, payload


def _member_key(name: str) -> str:
    """The comparison key of a tar member: its name with every leading ``./``
    stripped — the key of the shell ``_archive_members_unique``."""
    while name.startswith("./"):
        name = name[2:]
    return name


def twin_of(archive: Path) -> Path | None:
    """The ``.tar.zst`` at the same path as a ``.tar.gz`` bundle, else ``None``.
    Existence is not checked."""
    if archive.name.endswith(".tar.gz"):
        return archive.with_name(archive.name[:-len(".tar.gz")] + ".tar.zst")
    return None


def _decode_replace(data: bytes) -> str:
    """The readers' default decoding: best-effort, never raises."""
    return data.decode("utf-8", errors="replace")


def _keep_bytes(data: bytes) -> bytes:
    """``raw=True``: hand the caller the bytes, to decode as strictly as it
    needs — only for the one file it asked for, so a badly encoded NEIGHBOUR
    in the same bundle can never fail its lookup."""
    return data


def _note(errors, path, reason) -> None:
    """Record one read failure when the caller asked for them (once: several
    globs list the same directory)."""
    if errors is not None:
        entry = f"{path}: {reason}"
        if entry not in errors:
            errors.append(entry)


def _scan_dir(directory: Path, errors) -> list:
    """The entries of ``directory``: ``[]`` when it does not exist, reported
    when it exists but cannot be listed."""
    try:
        with os.scandir(directory) as entries:
            return list(entries)
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError as exc:
        _note(errors, directory, exc)
        return []


def _entry_is_dir(entry, errors) -> bool:
    try:
        return entry.is_dir()
    except OSError as exc:
        _note(errors, entry.path, exc)
        return False


def checked_glob(directory: Path, pattern: str,
                 errors: list | None = None) -> list:
    """``sorted(directory.glob(pattern))`` for a ``<file>`` or
    ``<dir>/<file>`` pattern.

    ``Path.glob`` swallows a ``PermissionError``, so a directory that exists
    but cannot be listed matches nothing — exactly like an empty one. With
    ``errors``, every directory the pattern has to enter is listed explicitly
    and one that cannot be listed is reported; an absent directory is still
    just empty. Without ``errors`` this IS ``Path.glob``."""
    if errors is None:
        return sorted(directory.glob(pattern))
    dir_pattern, _, file_pattern = pattern.rpartition("/")
    parents = [directory]
    if dir_pattern:
        parents = [Path(entry.path) for entry in _scan_dir(directory, errors)
                   if fnmatch.fnmatchcase(entry.name, dir_pattern)
                   and _entry_is_dir(entry, errors)]
    matches = []
    for parent in parents:
        matches.extend(Path(entry.path) for entry in _scan_dir(parent, errors)
                       if fnmatch.fnmatchcase(entry.name, file_pattern))
    return sorted(matches)


def _checked_exists(path: Path, errors) -> bool:
    """``path.exists()``; with ``errors``, a path whose existence cannot be
    determined (an unsearchable parent directory) is reported, not absent."""
    if errors is None:
        return path.exists()
    try:
        os.stat(path)
        return True
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as exc:
        _note(errors, path, exc)
        return False


def archive_path_for_id(task_id: int, archived_dir: Path) -> Path:
    """Compute the numbered archive path for a given task ID."""
    bundle = task_id // 100
    dir_num = bundle // 10
    return archived_dir / f"_b{dir_num}" / f"old{bundle}.tar.zst"


def find_archived_markdown_by_id(
    task_id: str,
    archived_dir: Path,
    *,
    errors: list | None = None,
    raw: bool = False,
) -> Tuple[str, str] | None:
    """Return ``(filename, text)`` for one archived task ID, if present.

    The text is decoded with ``errors="replace"`` (a loose file's newlines
    normalized too, as text-mode reading does). With ``raw=True`` it is the
    file's undecoded, byte-exact ``bytes`` instead, for a caller that must tell
    a badly encoded file from a good one; everything else is unchanged.

    The lookup mirrors the shell resolver's precedence: loose archived files,
    then the numbered bundle for the parent ID, then legacy ``old.tar.*``. It
    avoids scanning every numbered bundle for each lookup.

    ``None`` with ``errors`` still empty means the task is not archived; with
    ``errors`` non-empty it means the lookup could not rule that out.
    """
    normalized = str(task_id).lstrip("t")
    match = re.fullmatch(r"(\d+)(?:_(\d+))?", normalized)
    if not match:
        return None
    parent_id = int(match.group(1))

    if errors is not None or archived_dir.exists():
        if match.group(2):
            child_dir = archived_dir / f"t{match.group(1)}"
            loose = checked_glob(child_dir, f"t{normalized}_*.md", errors)
        else:
            loose = [
                path for path in checked_glob(archived_dir,
                                              f"t{normalized}_*.md", errors)
                if not _is_child_filename(path.name)
            ]
        for path in loose:
            try:
                if raw:
                    return path.name, path.read_bytes()
                # Text mode on purpose: it normalizes CRLF / CR newlines, which
                # every text consumer (frontmatter parsing) relies on.
                return path.name, path.read_text(encoding="utf-8",
                                                 errors="replace")
            except OSError as exc:
                _note(errors, path, exc)
                continue

    return find_bundled_markdown_by_id(normalized, archived_dir, errors=errors,
                                       raw=raw)


def find_bundled_markdown_by_id(
    task_id: str,
    archived_dir: Path,
    *,
    errors: list | None = None,
    raw: bool = False,
) -> Tuple[str, str] | None:
    """Return ``(filename, text)`` for one task ID found in an archive BUNDLE.

    The bundle half of :func:`find_archived_markdown_by_id`, and nothing else.
    It searches, one archive at a time and first match wins: the numbered
    bundle for the parent ID (``.tar.zst``, then the ``.tar.gz`` at the same
    path), then the legacy ``old.tar.zst``, then ``old.tar.gz``. It never reads
    a loose file, so a hit is a bundle hit by construction — which the combined
    lookup cannot say, because it returns the same ``(basename, text)`` shape
    for a loose copy and a bundled one.

    Same ``errors`` contract: ``None`` with ``errors`` still empty means the
    task is in no bundle; with ``errors`` non-empty the lookup could not rule
    that out. Same ``raw`` contract: the matched file's bytes, undecoded.
    """
    normalized = str(task_id).lstrip("t")
    match = re.fullmatch(r"(\d+)(?:_(\d+))?", normalized)
    if not match:
        return None
    parent_id = int(match.group(1))

    decode = _keep_bytes if raw else _decode_replace
    zst_path = archive_path_for_id(parent_id, archived_dir)
    # The twin read rule's exclusion is a no-op for a lookup: an id still
    # unfound after its .tar.zst was read has no member there whose key a
    # .tar.gz member matching that id could share. So each archive is read
    # plainly, in order.
    archive_paths = [zst_path, zst_path.with_suffix("").with_suffix(".tar.gz"),
                     *_legacy_archive_paths(archived_dir)]
    for archive_path in archive_paths:
        if not _checked_exists(archive_path, errors):
            continue
        found = _find_in_archive_iter(
            normalized, _iter_single_archive(archive_path, errors=errors,
                                             decode=decode))
        if found:
            return found
    return None


class BundledLookup(NamedTuple):
    """:func:`find_bundled_markdown_by_ids`' answer, per requested id."""
    #: ``{id: (filename, text or bytes)}`` — the ids some bundle holds.
    found: dict
    #: ``{id: [failure, ...]}`` — failures at locations searched for that id
    #: BEFORE its hit (or in place of one). An id with failures and no hit
    #: could not be ruled out; one with failures AND a hit has a hit that a
    #: higher-priority location might have overridden.
    errors: dict


def find_bundled_markdown_by_ids(
    task_ids: Iterable[str],
    archived_dir: Path,
    *,
    raw: bool = False,
) -> BundledLookup:
    """:func:`find_bundled_markdown_by_id` for many ids, each bundle read once.

    Same per-id answer and precedence — the numbered bundle of the id's parent
    (``.tar.zst``, then ``.tar.gz`` for an id the ``.tar.zst`` lacked), then
    ``old.tar.zst``, then ``old.tar.gz`` — but ids that share a bundle share one
    read, which stops as soon as all of them are found. A failure is charged to
    the ids still unfound when it happened, so one bad bundle never taints an
    id another bundle answered. Every archive is its own source for that
    reason: a failure of a preferred archive stays charged to an id that a
    later one then answers, exactly as the single lookup reports it.
    """
    decode = _keep_bytes if raw else _decode_replace
    found: dict = {}
    errors: dict = {}
    groups: dict = {}
    for tid in dict.fromkeys(str(t).lstrip("t") for t in task_ids):
        match = re.fullmatch(r"(\d+)(?:_(\d+))?", tid)
        if match:
            zst = archive_path_for_id(int(match.group(1)), archived_dir)
            groups.setdefault(zst, []).append(tid)
            errors[tid] = []

    def scan(source: Iterable[Tuple[str, str]], wanted: list) -> list:
        """Read ``source`` once for ``wanted``; returns what is still unfound
        and charges the source's failures to it."""
        remaining = list(wanted)
        failures: list = []
        if remaining:
            entries = source(failures)
            try:
                for name, data in entries:
                    for tid in remaining:
                        if _filename_matches_task_id(name, tid):
                            found[tid] = (name, data)
                            remaining.remove(tid)
                            break
                    if not remaining:
                        break
            finally:
                # Stopping early: close the reader now (its `zstd` pipe),
                # not whenever the generator is collected.
                close = getattr(entries, "close", None)
                if close is not None:
                    close()
        for tid in remaining:
            errors[tid].extend(failures)
        return remaining

    def single(path: Path):
        def source(failures):
            if not _checked_exists(path, failures):
                return iter(())
            return _iter_single_archive(path, errors=failures, decode=decode)
        return source

    unfound: list = []
    for zst, wanted in groups.items():
        remaining = scan(single(zst), wanted)
        remaining = scan(single(zst.with_suffix("").with_suffix(".tar.gz")),
                         remaining)
        unfound += remaining
    for legacy in _legacy_archive_paths(archived_dir):
        unfound = scan(single(legacy), unfound)
    return BundledLookup(found, {t: e for t, e in errors.items() if e})


def _numbered_archive_paths(archived_dir: Path, errors) -> list:
    """The numbered bundles in read order: every ``.tar.zst``, then every
    ``.tar.gz``, a ``.tar.gz`` twin included (the numbered order of the shell
    ``_all_archive_paths``)."""
    return (checked_glob(archived_dir, "_b*/old*.tar.zst", errors)
            + checked_glob(archived_dir, "_b*/old*.tar.gz", errors))


def _legacy_archive_paths(archived_dir: Path) -> list:
    """The legacy archives in read order. Paths only: each caller checks
    existence with ``_checked_exists``."""
    return [archived_dir / "old.tar.zst", archived_dir / "old.tar.gz"]


class _TwinReader:
    """Reads a sequence of bundles by the twin read rule (module docstring).

    ``held`` maps each ``.tar.zst`` read so far to the member keys it
    DELIVERED (read in full). A ``.tar.gz`` is read excluding exactly those
    keys of its twin. The twin is never read a second time, so a twin replaced
    after its read cannot hide a member this scan did not deliver. A twin that
    exists but was not read here (it appeared after the listing) hides nothing,
    and is reported."""

    def __init__(self, errors):
        self.errors = errors
        self.held: dict = {}

    def read(self, archive: Path) -> Iterable[Tuple[str, str]]:
        if archive.name.endswith(".tar.zst"):
            delivered: set = set()
            self.held[archive] = delivered
            yield from _iter_single_archive(archive, errors=self.errors,
                                            delivered=delivered)
            return
        twin = twin_of(archive)
        exclude = None
        if twin is not None:
            if twin in self.held:
                exclude = self.held[twin]
            elif _checked_exists(twin, self.errors):
                _note(self.errors, twin,
                      f"appeared during the scan; {archive.name} read "
                      "without exclusion")
        yield from _iter_single_archive(archive, errors=self.errors,
                                        exclude=exclude)


def _read_bundles(archives: Iterable[Path],
                  errors) -> Iterable[Tuple[str, str]]:
    """Yield the ``.md`` files of ``archives``, in order, by the twin read
    rule (see ``_TwinReader``)."""
    reader = _TwinReader(errors)
    for archive in archives:
        yield from reader.read(archive)


def iter_numbered_archives(
    archived_dir: Path,
    *,
    errors: list | None = None,
) -> Iterable[Tuple[str, str]]:
    """Yield (filename, text_content) from all numbered archives, by the twin
    read rule: every ``.tar.zst``, then every ``.tar.gz`` without the members
    its ``.tar.zst`` twin delivered."""
    yield from _read_bundles(_numbered_archive_paths(archived_dir, errors),
                             errors)


def iter_legacy_archive(
    archived_dir: Path,
    *,
    errors: list | None = None,
) -> Iterable[Tuple[str, str]]:
    """Yield (filename, text_content) from the legacy ``old.tar.zst`` and
    ``old.tar.gz``, those that exist, by the twin read rule: an ``old.tar.gz``
    member that ``old.tar.zst`` delivered is skipped."""
    archives = [path for path in _legacy_archive_paths(archived_dir)
                if _checked_exists(path, errors)]
    yield from _read_bundles(archives, errors)


def iter_all_archived_tar_files(
    archived_dir: Path,
) -> Iterable[Tuple[str, str]]:
    """Yield (filename, text_content) from all archives (numbered + legacy).

    This is the direct replacement for the ARCHIVE_TAR block in
    aitask_stats.py iter_archived_markdown_files().
    """
    yield from iter_numbered_archives(archived_dir)
    yield from iter_legacy_archive(archived_dir)


def archived_markdown_sources(
    archived_dir: Path,
    *,
    errors: list | None = None,
) -> Iterable[Tuple[str, Path]]:
    """Yield the read units of ``iter_all_archived_markdown``, in its order.

    Each unit is ``("loose", <file>)`` or ``("bundle", <archive>)``: loose
    parent files (child names at the top level are skipped), loose child files
    in subdirectories, then the numbered bundles (``_numbered_archive_paths``:
    every ``.tar.zst``, then every ``.tar.gz``, twins included). The legacy
    ``old.tar.*`` is not a unit. Lazy on purpose: each directory is listed only
    when the previous units have been consumed, so a consumer that reads every
    unit as it arrives reports listing and read failures in the same
    interleaving as the reader itself.

    A consumer reads a ``"loose"`` unit with ``read_loose_markdown`` and a
    ``"bundle"`` unit with ``iter_archive_file``. Trail discovery reads them one
    at a time so it can key a cache on each unit's bytes (t2173_1). A
    ``.tar.gz`` unit whose ``twin_of`` exists can hold copies its twin also
    holds, so its consumer applies the exclusion rule itself (trail discovery,
    through ``iter_archive_file``'s ``exclude``) or ranks the copies
    (sitrep)."""
    if errors is not None or archived_dir.exists():
        # Loose parent tasks
        for path in checked_glob(archived_dir, "t*_*.md", errors):
            if not _is_child_filename(path.name):
                yield "loose", path
        # Loose child tasks in subdirectories
        for path in checked_glob(archived_dir, "t*/t*_*_*.md", errors):
            yield "loose", path
    # Numbered archives only (no legacy)
    for archive in _numbered_archive_paths(archived_dir, errors):
        yield "bundle", archive


def read_loose_markdown(path: Path, errors: list | None = None) -> str | None:
    """The text of one loose archived file (``errors="replace"``), or ``None``
    (reported) when it cannot be read."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        _note(errors, path, exc)
        return None


def iter_all_archived_markdown(
    archived_dir: Path,
    *,
    errors: list | None = None,
) -> Iterable[Tuple[str, str]]:
    """Yield (filename, text_content) from loose files + numbered archives.

    Scans in order: loose parent files, loose child files (in subdirs), then
    the numbered bundles by the twin read rule (as ``iter_numbered_archives``).
    Does NOT scan the legacy ``old.tar.*``.
    """
    reader = _TwinReader(errors)
    for kind, path in archived_markdown_sources(archived_dir, errors=errors):
        if kind == "bundle":
            yield from reader.read(path)
            continue
        text = read_loose_markdown(path, errors)
        if text is not None:
            yield path.name, text


def parse_archived_frontmatter(name: str, text: str, parse_fn, *,
                               errors: list | None = None):
    """The per-file step of ``iter_archived_frontmatter``: ``parse_fn(text)``,
    or ``None`` when it raises. With ``errors``, a task-named file whose result
    is not a dict is reported (a non-dict that is not ``None`` is still
    returned, and still yielded by the iterator)."""
    try:
        metadata = parse_fn(text)
    except Exception:
        metadata = None
    if not isinstance(metadata, dict) and _TASK_NAME_RE.match(name):
        _note(errors, name, "unparseable frontmatter")
    return metadata


def iter_archived_frontmatter(
    archived_dir: Path,
    parse_fn,
    *,
    errors: list | None = None,
) -> Iterable[Tuple[str, dict]]:
    """Yield (filename, metadata_dict) using parse_fn on frontmatter only.

    parse_fn should accept a string (full file text) and return a dict
    of metadata (the YAML frontmatter). This avoids loading full body content.

    With ``errors``, a task-named file whose ``parse_fn`` raises or returns
    anything but a dict is reported (a non-dict that is not ``None`` is still
    yielded, as before).
    """
    for name, text in iter_all_archived_markdown(archived_dir, errors=errors):
        metadata = parse_archived_frontmatter(name, text, parse_fn,
                                              errors=errors)
        if metadata is not None:
            yield name, metadata


def _is_child_filename(name: str) -> bool:
    """Check if filename matches child task pattern t<N>_<M>_*.md."""
    return bool(re.match(r"t\d+_\d+_", name))


def _filename_matches_task_id(name: str, task_id: str) -> bool:
    if "_" in task_id:
        return bool(re.match(rf"^t{re.escape(task_id)}_", name))
    return (
        bool(re.match(rf"^t{re.escape(task_id)}_", name))
        and not _is_child_filename(name)
    )


def _find_in_archive_iter(
    task_id: str,
    entries: Iterable[Tuple[str, str]],
) -> Tuple[str, str] | None:
    for filename, text in entries:
        if _filename_matches_task_id(filename, task_id):
            return filename, text
    return None


def iter_archive_file(
    archive_path: Path,
    fileobj=None,
    *,
    errors: list | None = None,
    exclude=None,
) -> Iterable[Tuple[str, str]]:
    """Yield (filename, text_content) for the .md files of one bundle.

    ``fileobj`` is an already-open binary file of ``archive_path``, positioned
    at its start; it is read instead of re-opening the path, so a caller that
    hashed those same bytes reads exactly what it hashed (a rename-replacement
    of the path in between cannot slip in). ``archive_path`` still selects the
    format by suffix and names the bundle in every ``errors`` note. Same
    failure contract as the readers above.

    ``exclude`` is a set of member keys (``_member_key``) to skip: for a
    ``.tar.gz`` twin unit, the keys its ``.tar.zst`` twin delivered
    (``delivered_member_keys``)."""
    return _iter_single_archive(archive_path, errors=errors, fileobj=fileobj,
                                exclude=exclude)


def delivered_member_keys(
    archive_path: Path,
    fileobj=None,
    *,
    errors: list | None = None,
) -> set:
    """The member keys (``_member_key``) of the ``.md`` files of one bundle
    that were READ IN FULL — the keys that may hide a ``.tar.gz`` twin's copy.
    A member whose read failed is not in the set. Same ``fileobj`` and failure
    contract as ``iter_archive_file``."""
    delivered: set = set()
    for _entry in _iter_single_archive(archive_path, errors=errors,
                                       fileobj=fileobj, delivered=delivered):
        pass
    return delivered


def _iter_single_archive(
    archive_path: Path,
    *,
    errors: list | None = None,
    fileobj=None,
    decode=_decode_replace,
    exclude=None,
    delivered=None,
) -> Iterable[Tuple[str, str]]:
    """Yield (filename, text_content) for .md files in a single archive.

    ``decode`` turns each member's bytes into what is yielded (default:
    best-effort UTF-8; ``_keep_bytes`` for the ``raw=True`` lookups).

    ``exclude`` (a set of ``_member_key`` keys) skips those members unread.
    ``delivered``, when a set, receives the key of every member whose body was
    read in full — added only AFTER the read succeeded, so a member cut short
    by a truncated stream is never a delivered key.

    With ``errors``, a failure to open or read the archive is reported, and so
    is a non-zero ``zstd`` exit after a complete read: a truncated stream can
    end on a tar block boundary, which tarfile takes for a clean end of archive.
    The exit status is checked only when the read ran to completion — a caller
    that stops early (``find_archived_markdown_by_id``) closes the pipe on a
    still-running ``zstd``, and the SIGPIPE that follows is not a failure.

    ``fileobj`` (see ``iter_archive_file``) replaces opening ``archive_path``:
    it becomes ``zstd``'s stdin, or the gzip stream ``tarfile`` reads.
    """
    try:
        if archive_path.name.endswith(".tar.zst"):
            if fileobj is None:
                argv, stdin = ["zstd", "-dc", str(archive_path)], None
            else:
                argv, stdin = ["zstd", "-dc"], fileobj
            proc = subprocess.Popen(
                argv,
                stdin=stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            completed = False
            try:
                with tarfile.open(fileobj=proc.stdout, mode="r|") as tf:
                    for member in tf:
                        if not member.isfile() or not member.name.endswith(".md"):
                            continue
                        key = _member_key(member.name)
                        if exclude is not None and key in exclude:
                            continue
                        extracted = tf.extractfile(member)
                        if extracted is None:
                            continue
                        text = decode(extracted.read())
                        if delivered is not None:
                            delivered.add(key)
                        yield os.path.basename(member.name), text
                completed = True
            finally:
                if completed and errors is not None:
                    # Drain the tar padding: closing the pipe on a zstd that is
                    # still writing it would fail a clean read with EPIPE.
                    try:
                        while proc.stdout.read(65536):
                            pass
                    except OSError:
                        pass
                proc.stdout.close()
                returncode = proc.wait()
                if completed and returncode != 0:
                    _note(errors, archive_path, f"zstd exited {returncode}")
        else:
            if fileobj is None:
                opened = tarfile.open(archive_path, "r:gz")
            else:
                opened = tarfile.open(fileobj=fileobj, mode="r:gz")
            with opened as tf:
                for member in tf.getmembers():
                    if not member.isfile() or not member.name.endswith(".md"):
                        continue
                    key = _member_key(member.name)
                    if exclude is not None and key in exclude:
                        continue
                    extracted = tf.extractfile(member)
                    if extracted is None:
                        continue
                    text = decode(extracted.read())
                    if delivered is not None:
                        delivered.add(key)
                    yield os.path.basename(member.name), text
                if errors is not None:
                    # The gz twin of the zstd exit check: tarfile takes the
                    # first garbage header after the start for the end of the
                    # archive, so damaged data can read as a SHORTER clean
                    # bundle. Reading the gzip stream to its end makes gzip
                    # verify its CRC and length, which reports that damage.
                    # Only after a complete read — a caller that stopped early
                    # found what it wanted.
                    while tf.fileobj.read(65536):
                        pass
    except (tarfile.TarError, OSError, subprocess.SubprocessError,
            EOFError, zlib.error) as exc:
        # EOFError: a truncated .tar.gz — gzip raises it and tarfile does not
        # convert it to a TarError. zlib.error: invalid deflate data — a
        # newer tarfile wraps it in a ReadError while scanning headers, but
        # Python 3.11 (the board's PyPy) does not, and no version wraps it
        # in a member read or in the drain above.
        _note(errors, archive_path, exc)
        return
