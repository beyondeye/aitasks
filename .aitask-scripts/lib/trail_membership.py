"""trail_membership - which implementation trails a task of this project is in
(t2211_10; moved out of the sitrep TUI in t2335_4 so the TUI and the
``aitask_trail_gather.sh membership`` verb share one derivation).

The membership comes from ``trail_links.export_project(root)``: one
``trail_links.py export`` subprocess with cwd = the project root, i.e. the same
frontmatter-driven discovery and content-keyed cache the board and ``ait trails``
use (trail discovery is cwd-relative, while a caller's root is an argument). A
member is this project's task when its canonical ``<project>#<id>`` ref names
``project.name`` -- the board's ``trail_ref_to_local_id`` rule. Only the trails
this project owns are scanned: a task of another project is never looked up
here.

Fail-closed states per task (``TaskTrails.state``):

* ``in`` -- in one or more trails. ``reason`` carries a partial-scan note when
  some trail or task file could not be read: the trails that WERE read are
  still positive evidence, so they are shown and usable;
* ``none`` -- a complete scan found it in no trail;
* ``unknown`` -- the export failed, ``project.name`` is not set, or the scan
  was partial and found nothing for it ("unknown", never "in no trail");
* ``looking`` -- no scan result yet (TUI only);
* ``off`` -- no scanner configured (test apps), nothing is shown.

Base-layer module: it imports nothing from a TUI directory
(``tests/test_no_lib_to_tui_import.sh``). Trail text (names, handles) is
untrusted: a consumer renders it as plain text.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from cross_repo_notation import parse_ref

IN, NONE, UNKNOWN, LOOKING, OFF = "in", "none", "unknown", "looking", "off"


@dataclass(frozen=True)
class TrailRef:
    """One trail a task is in: its handle, display name and wave ordinals.

    ``name`` is the label the trail was registered with -- what the sitrep TUI
    and the ``IN_TRAIL:`` line show. ``title`` is the trail document's CURRENT
    title, which a refresh that widens the scope can change while the label
    stays; :meth:`current_title` falls back to the name when there is none."""
    handle: str
    name: str
    waves: tuple = ()
    title: str = ""

    def current_title(self) -> str:
        return self.title or self.name

    def _wave_text(self, prefix: str) -> str:
        return ", ".join(f"{prefix}{w}" for w in self.waves)

    def label(self) -> str:
        """The details / picker row: ``Name (art:handle) — wave 1``."""
        text = f"In trail: {self.name} ({self.handle})"
        if self.waves:
            word = "wave" if len(self.waves) == 1 else "waves"
            text += f" — {word} {self._wave_text('')}"
        return text

    def short(self) -> str:
        """The body line's part: ``Name (w1)``."""
        return f"{self.name} ({self._wave_text('w')})" if self.waves else self.name


@dataclass(frozen=True)
class TaskTrails:
    state: str
    trails: tuple = ()
    reason: str = ""

    def handles(self) -> tuple:
        return tuple(t.handle for t in self.trails)

    def find(self, handle: str) -> "TrailRef | None":
        return next((t for t in self.trails if t.handle == handle), None)


TASK_TRAILS_OFF = TaskTrails(OFF)
TASK_TRAILS_LOOKING = TaskTrails(LOOKING)


@dataclass(frozen=True)
class Membership:
    """One scan's result. ``ok`` False: no usable export (``reason`` says why)."""
    ok: bool
    reason: str = ""
    partial: str = ""
    by_task: dict = field(default_factory=dict)

    def lookup(self, task_id: "str | None") -> TaskTrails:
        if not task_id:
            return TaskTrails(UNKNOWN, reason="no local task")
        if not self.ok:
            return TaskTrails(UNKNOWN, reason=self.reason)
        found = self.by_task.get(task_id, ())
        if found:
            return TaskTrails(IN, tuple(found), self.partial)
        if self.partial:
            return TaskTrails(UNKNOWN, reason=self.partial)
        return TaskTrails(NONE)


def _ordinals(value) -> tuple:
    if not isinstance(value, list):
        return ()
    return tuple(v for v in value if isinstance(v, int) and not isinstance(v, bool))


def membership_from_export(data, errors) -> Membership:
    """``trail_links.export_project``'s ``(export, errors)`` -> a Membership.

    Pure. ``data`` is the export dict (or None); ``errors`` the typed
    ``ProjectScanError`` rows (``.kind`` / ``.detail``)."""
    details = "; ".join(str(getattr(e, "detail", "") or getattr(e, "kind", ""))
                        for e in errors or [])
    if not isinstance(data, dict):
        return Membership(False, details or "the trail scan printed no result")
    local = str(data.get("local_project") or "")
    if not local:
        return Membership(False, "project.name is not set — trail members "
                                 "cannot be matched to this project's tasks")
    by_task: dict = {}
    partial = []
    for trail in data.get("trails") or []:
        if not isinstance(trail, dict) or not isinstance(trail.get("handle"), str):
            continue
        handle = trail["handle"]
        if trail.get("load_error"):
            partial.append(f"{handle} did not load")
            continue
        name = str(trail.get("name") or handle)
        title = str(trail.get("title") or "")
        waves = trail.get("waves") if isinstance(trail.get("waves"), dict) else {}
        per_task: dict = {}
        for ref in trail.get("members") or []:
            parsed = parse_ref(str(ref or ""))
            if not parsed or parsed[0] != local:
                continue
            ords = per_task.setdefault(parsed[1], [])
            for o in _ordinals(waves.get(ref)):
                if o not in ords:
                    ords.append(o)
        for task_id, ords in per_task.items():
            by_task.setdefault(task_id, []).append(
                TrailRef(handle, name, tuple(sorted(ords)), title))
    if data.get("unreadable") or data.get("scan_errors"):
        partial.append("some task files could not be read")
    # A PARTIAL error row restates the per-trail failures above in its own
    # words; keep one note per cause.
    note = "; ".join(dict.fromkeys(partial))
    if errors and not note:
        note = details
    return Membership(True, partial=note,
                      by_task={k: tuple(sorted(v, key=lambda t: (t.name, t.handle)))
                               for k, v in by_task.items()})


def scan_membership(root: str) -> Membership:
    """The membership of every local task of ``root``. Blocking (one export
    subprocess): thread workers and CLI verbs only. Never raises."""
    try:
        import trail_links
        export, errors = trail_links.export_project(str(root))
        return membership_from_export(export.data if export else None, errors)
    except Exception as e:  # noqa: BLE001 - a scan failure is "unknown", never fatal
        return Membership(False, f"trail scan failed: {e}")
