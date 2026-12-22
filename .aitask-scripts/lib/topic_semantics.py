"""topic_semantics.py - the board's by-topic (group-by-anchor) key semantics.

Extracted verbatim from board/aitask_board.py (t1210_2; ``_task_id_sort_key``
followed in t1647_1) so non-board consumers (lib/trail_gather.py,
lib/trail_discovery.py) can resolve topic membership without importing the
Textual board. The board imports these functions back and remains the SEMANTIC
OWNER of the by-topic rules: any future change here must keep
tests/test_board_topic_group.py AND the trail_gather matrix-A parity fixtures
green in the same commit.

Functions are duck-typed over task objects exposing ``.filename`` (the
task file's basename) and ``.metadata`` (parsed frontmatter dict) — the
board's ``Task`` and trail_gather's row type both qualify.
"""

import re
from pathlib import Path


def parse_task_filename(filename):
    """Parse task filenames into (task_num, task_name).
    Child: 't47_1_desc.md' -> ('t47_1', 'desc')
    Parent: 't47_playlists_support.md' -> ('t47', 'playlists support')
    """
    name = filename.removesuffix(".md")
    # Try child pattern first (more specific: second segment is pure digits)
    m = re.match(r'^(t\d+_\d+)_(.+)$', name)
    if m:
        return m.group(1), m.group(2).replace("_", " ")
    # Fall back to parent pattern
    m = re.match(r'^(t\d+)_(.+)$', name)
    if m:
        return m.group(1), m.group(2).replace("_", " ")
    return "", name.replace("_", " ")



_CHILD_DIR_RE = re.compile(r"^t([0-9]+)$")
_CHILD_FILE_RE = re.compile(r"^t([0-9]+)_([0-9]+)_.*\.md$")
_PARENT_FILE_RE = re.compile(r"^t([0-9]+)_.*\.md$")


def task_id_for_file(path):
    """The bare task id from a task file's LOCATION, or None.

    A child lives in `t<P>/` as `t<P>_<C>_*.md`; every other `t<N>_*.md` is
    parent N, so `t42_2026_release.md` is task 42, which `parse_task_filename`
    reads as child 42_2026. The plain-words store resolves task files by the
    same rule."""
    p = Path(path)
    in_child_dir = _CHILD_DIR_RE.match(p.parent.name)
    m = _CHILD_FILE_RE.match(p.name)
    if in_child_dir and m and m.group(1) == in_child_dir.group(1):
        return f"{m.group(1)}_{m.group(2)}"
    m = _PARENT_FILE_RE.match(p.name)
    return m.group(1) if m and not in_child_dir else None


def task_location_id(task):
    """Bare own id of a task object, from where its file lives (`.filepath`).

    Falls back to `task_own_id` (the filename parser) for an object with no
    path, or a file whose location gives no id."""
    path = getattr(task, "filepath", None)
    if path:
        tid = task_id_for_file(path)
        if tid:
            return tid
    return task_own_id(task)


def task_location_parts(task):
    """`(task_num, task_name)` like `parse_task_filename`, with the number from
    where the file lives: `t42_2026_release.md` is `('t42', '2026 release')`,
    not `('t42_2026', 'release')`. Falls back to the filename parser when the
    location gives no id."""
    path = getattr(task, "filepath", None)
    tid = task_id_for_file(path) if path else None
    if not tid:
        return parse_task_filename(task.filename)
    name = task.filename.removesuffix(".md")
    prefix = f"t{tid}_"
    rest = name[len(prefix):] if name.startswith(prefix) else name
    return f"t{tid}", rest.replace("_", " ")


def _task_id_sort_key(task_id: str):
    """Natural sort key for a task id: 't47_10' -> [47, 10], so children order
    numerically rather than lexically. Non-numeric segments compare as strings."""
    parts = str(task_id).lstrip("t").split("_")
    key = []
    for part in parts:
        key.append(int(part) if part.isdigit() else part)
    return key


def _bare_topic_id(value):
    """Canonicalize a task-id / anchor value to bare string form (leading 't'
    stripped). Returns None for empty/None so 'no anchor' reads uniformly."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    return s.lstrip("t")


def task_own_id(task):
    """Bare own id from a task's filename ('1016' or '1016_4'); '' if unparseable."""
    num, _ = parse_task_filename(task.filename)
    return num.lstrip("t")


def task_anchor_id(task):
    """Bare anchor id of a task, or None when the task is its own topic root."""
    return _bare_topic_id(task.metadata.get("anchor"))


def topic_key(task, tasks_by_id):
    """Topic-group key for a task.

    ``anchor`` if set; elif the task is a child → its parent's topic key
    (parent.anchor or parent id) as a *display-time* fallback so legacy
    parent+children trees cluster with no file migration; else the task's
    own id. ``tasks_by_id`` maps bare own id → Task (for the parent lookup).
    """
    anchor = task_anchor_id(task)
    if anchor:
        return anchor
    own = task_own_id(task)
    if own and "_" in own:
        parent = own.split("_", 1)[0]
        parent_task = tasks_by_id.get(parent)
        if parent_task is not None:
            return task_anchor_id(parent_task) or parent
        return parent  # parent not loaded → still cluster under its id
    return own
