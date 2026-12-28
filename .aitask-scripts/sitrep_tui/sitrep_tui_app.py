#!/usr/bin/env python3
"""`ait sitrep tui` — the sitrep store in readable form (t2211_1).

The repository's persisted todo list grouped Now / Next / Waiting (Recently
done and Dismissed on `d`), the situation text per direction, an item's details
with its context map, read-only pointer following, and the Q&A log. The
deterministic actions -- harvest + refresh, dismiss, restore, the agent
respawn and the pick / board / trails / push launches -- live in
``sitrep_tui_actions`` (t2211_3), with the agent requests (t2211_4: keys that
type a request into the sitrep agent, ``sitrep_tui_requests.AGENT_REQUESTS``,
delivered by ``monitor/agent_request_delivery.py``). A task item's
details also list the trails its task is in (``sitrep_tui_trails``, t2211_10):
a ``Trails`` line, and one links row per trail that Enter opens in
``ait trails`` with the task's card focused. A question item's details say
when its source agent is still frozen -- a ``Frozen`` line naming how to drop
it (``frozen_sitrep.FrozenSourceIndex``, t2350); its ``v`` key (t2416_3) asks the
sitrep agent to review that agent first (``>a <record id>``), with a picker when
there are several, re-proved right before it is typed. A one-row tab strip above the list
(t2334, ``sitrep_tui_widgets.ItemTabStrip``) shows one item type at a time --
All / Triage / Tasks / Recovery / Watches (``sitrep_tui_model.LIST_TABS``) --
switched with left / right or a click; the grouping, ``d`` and the label filter
compose with it. The **Directions** tab (t2335_5,
``sitrep_tui_directions``), lists the store's work directions instead of items:
two lines per direction (rank, freshness, age, open items, next step, title;
then the summary or the first drift reason), an "N items in no direction" line
that opens the All tab filtered to those items, a details screen per direction
(``DirectionDetailScreen``), ``z`` for its tasks highlighted in ``ait trails``
and ``D`` to ask the agent for ``>d``. The last tab, **Frozen**
(``sitrep_tui_frozen``), lists every frozen agent of the repository, linked to
an item or not: what it is, whether it may be dropped and whether it is
finished; its task's title and status, when it has one; then what it still
needs and the next action. Its
details (``FrozenAgentScreen``) show each status on its own and one Next row
that Enter starts. Opening an item from there and closing it comes back to the
same agent, checked again. `k` drops one, after a confirmation, through the
framework's own guarded drop.

Rules this module keeps:

* **Reads lock-free; writes only through the writer.** The store is read the
  way the store's own read verbs read it (the writer's atomic rename gives a
  whole-old-or-whole-new view); every write is an `aitask_sitrep_todo.sh`
  verb (``sitrep_tui_actions``).
* **Store text is untrusted.** Every store string reaches the screen as plain
  text (``rich.text.Text`` option prompts, ``Static(Content(...))``,
  ``TextArea``), never parsed as markup (t2017), and every pointer is
  re-validated by ``sitrep_tui_model.follow_pointer`` before it is followed.
* **Readable, not internal.** Rows and details say what to do about an item
  and how (``sitrep_tui_model.NEXT_STEPS``, the one mapping), never the
  store's kind/state words; sources carry plain labels, KEY receipts hidden.
  A click only selects a row; Enter opens it (``SelectOnClickList``).
* **Reload by content.** An interval timer hashes ``todo.md`` / ``qa.md`` off
  the event loop; only a changed digest reparses. An unchanged tick still
  refreshes the time-dependent age labels, without reparsing. A store that
  stops parsing keeps the last good view under a banner. Every reload --
  the tick and the on-demand one (``_reload_now``) -- reads AND applies under
  one lock, so applies happen in read order and an older read never
  overwrites a newer store.

The store is ``<canonical root>/.aitask-sitrep`` (see ``sitrep_tui_model``).
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import datetime as _dt
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SCRIPTS_DIR = _HERE.parent
for _p in (str(_SCRIPTS_DIR), str(_SCRIPTS_DIR / "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from rich.text import Text  # noqa: E402
from textual.app import App, ComposeResult, ScreenStackError  # noqa: E402
from textual.binding import Binding  # noqa: E402
from textual.containers import VerticalScroll  # noqa: E402
from textual.content import Content  # noqa: E402
from textual.reactive import reactive  # noqa: E402
from textual.screen import Screen  # noqa: E402
from textual.widgets import Markdown, OptionList, Static, TextArea  # noqa: E402
from textual.widgets.option_list import Option  # noqa: E402

import frozen_processing as fp  # noqa: E402
import frozen_sitrep  # noqa: E402
import sitrep_cli  # noqa: E402
import sitrep_harvest as sh  # noqa: E402
import sitrep_todo as st  # noqa: E402
from guarded_dismiss import GuardedDismissMixin, is_active_screen  # noqa: E402
from multirow_footer import MultiRowFooter  # noqa: E402
from shortcuts_mixin import ShortcutsMixin  # noqa: E402
from sitrep_tui import sitrep_tui_model as model  # noqa: E402
from sitrep_tui import sitrep_tui_actions as actions  # noqa: E402
from sitrep_tui import sitrep_tui_directions as dirs  # noqa: E402
from sitrep_tui import sitrep_tui_frozen as frozen  # noqa: E402
# The one request table (t2211_4); re-exported so `sitrep_tui_app.AGENT_REQUESTS`
# names the same object the sitrep skill's parity test reads.
from sitrep_tui.sitrep_tui_requests import AGENT_REQUESTS  # noqa: E402,F401
from sitrep_tui import sitrep_tui_trails as trails_model  # noqa: E402
# Moved to sitrep_tui_widgets (t2211_10); the name stays importable from here.
from sitrep_tui.sitrep_tui_widgets import SelectOnClickList  # noqa: E402,F401
from sitrep_tui.sitrep_tui_widgets import ItemTabStrip  # noqa: E402
from tui_switcher import TuiSwitcherMixin  # noqa: E402

#: Seconds between store polls (a hash of two small files, off the event loop).
RELOAD_INTERVAL = 2.0

#: Main-list actions that act on the listed items; hidden on the Directions tab.
_ITEM_VIEW_ACTIONS = frozenset({"toggle_closed", "filter_labels", "clear_label_filter",
                                "toggle_situation"})

#: Of those, the ones that mean nothing on the Frozen tab either; there the
#: filter keys find an agent and clear that search.
_LIST_VIEW_ACTIONS = frozenset({"toggle_closed", "toggle_situation"})

#: Main-screen actions; hidden (and inert) while a sub-screen is on top.
_MAIN_ACTIONS = frozenset({"open_item", "toggle_closed", "qa_log", "toggle_situation",
                           "filter_labels", "clear_label_filter",
                           "prev_tab", "next_tab",
                           *actions.MAIN_ACTIONS})

#: The `d` footer label by state (closed groups shown?) -- t2211_9.
_CLOSED_LABELS = {False: "Show done", True: "Hide done"}
#: The footer labels of the filter keys, and what they do on the Frozen tab.
_FILTER_LABELS = {"filter_labels": "Labels", "clear_label_filter": "Clear filter"}
_FIND_LABELS = {"filter_labels": "Find agent", "clear_label_filter": "Clear find"}
#: The footer labels of the keys that act on a frozen agent.
_FROZEN_KEY_LABELS = {action: label for action, _key, label in actions.ACTION_BINDINGS
                      if action in actions.FROZEN_VIEW_ACTIONS}
#: The closed groups, in list order: where `d`'s "show" moves the highlight.
_CLOSED_SLOTS = ("done", "dismissed")


def _footer() -> MultiRowFooter:
    footer = MultiRowFooter(hint_action="open_shortcuts_editor")
    footer.can_focus = False
    return footer


def _row(label: str) -> Text:
    """A list row as plain text (the one-line cut is `#st-list`'s CSS)."""
    return Text(label)


def _text(value: str) -> Content:
    """Plain store text as a Static renderable — never parsed as markup."""
    return Content(value)


#: Width of a details label column ("What to do  ").
_LABEL_W = 12


def _section(name: str) -> Content:
    return Content.assemble((name, "bold underline"))


def _field(label: str, value: str, indent: str = "") -> Content:
    """``label`` styled, ``value`` plain: store text is a plain-text part of
    ``Content.assemble``, never markup (t2017).

    At least one space always separates label and value: a label that fills
    the column (12 cells or more, indent included) would otherwise run straight
    into its value. Shorter labels pad to ``_LABEL_W`` exactly as before."""
    if not value:
        return Content.assemble((f"{indent}{label}", "bold"))
    return Content.assemble((f"{indent}{label}".ljust(_LABEL_W - 1) + " ", "bold"), value)


#: The browsing screens' Enter. `priority`: the focused list's own `enter`
#: (action `select`, hidden) would otherwise shadow it in the footer. Active only
#: while the links list has focus and a selectable option -- elsewhere it falls
#: through untouched -- and it fires the list's own `select`, so the screen's
#: OptionSelected handler stays the one path.
_OPEN_BINDING = Binding("enter", "open_link", "Open", priority=True)

_SPLIT_BINDINGS = [
    _OPEN_BINDING,
    Binding("escape", "close", "Back"),
    Binding("tab", "app.focus_next", "Text/links"),
    Binding("shift+tab", "app.focus_previous", "", show=False),
]

_SPLIT_CSS = """
{cls} .sp-title {{ background: $boost; padding: 0 1; height: auto; }}
{cls} .sp-text {{ height: 1fr; padding: 0 1; }}
{cls} .sp-text:focus {{ background: $boost 40%; }}
{cls} .sp-links {{ height: auto; max-height: 50%; }}
"""


class _RefreshProgress(Static):
    DEFAULT_CSS = """
    #refresh-progress {
        display: none; height: 1; padding: 0 1;
        background: $boost; color: $accent; text-style: bold;
        text-wrap: nowrap; text-overflow: ellipsis;
    }
    """

    def on_mount(self) -> None:
        self.show_progress(self.app.harvest_progress)

    def show_progress(self, label: str) -> None:
        self.update(_text(label))
        self.display = bool(label)


class _OpenLinkMixin:
    """A footer-visible Enter over the screen's links list (see _OPEN_BINDING)."""

    _links_id = ""

    def _links(self) -> OptionList:
        return self.query_one(f"#{self._links_id}", OptionList)

    def _link_ready(self) -> bool:
        try:
            ol = self._links()
        except Exception:  # noqa: BLE001 - not composed yet / closing
            return False
        opt = ol.highlighted_option
        return self.app.focused is ol and opt is not None and not opt.disabled

    def check_action(self, action: str, parameters: tuple) -> "bool | None":
        if action == "open_link":
            return self._link_ready()
        return super().check_action(action, parameters)

    def action_open_link(self) -> None:
        if self._link_ready():
            self._links().action_select()

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self.refresh_bindings()

    def on_descendant_focus(self, event) -> None:
        self.refresh_bindings()


# -- the item details ------------------------------------------------------------

class ItemDetailScreen(_OpenLinkMixin, ShortcutsMixin, GuardedDismissMixin, Screen):
    """One item: fields, outcome age, context map, and its sources and links.

    Split layout: the text scrolls in its own focusable pane above the links
    list, so a long context never hides the links and focusing the list never
    scrolls the text away (`tab` moves between them). The screen shows the
    snapshot taken when it opened; only the age line follows the clock.
    """

    _shortcuts_scope = "sitrep_tui.detail"
    _links_id = "sd-links"
    DEFAULT_CSS = _SPLIT_CSS.format(cls="ItemDetailScreen")
    BINDINGS = list(_SPLIT_BINDINGS)

    def __init__(self, store: st.TodoStore, qa: "st.QaLog | None", num: int,
                 root: str, store_dir: str, refresh_check: "str | None" = None,
                 keys: "dict | None" = None,
                 task_meta: "model.TaskMeta | None | bool" = None,
                 trails: "trails_model.TaskTrails | None" = None,
                 frozen_wanted: bool = False) -> None:
        super().__init__()
        #: t2350: does this item show its still-frozen source agents? (a
        #: question item with a scanner). The sources come from scans started
        #: at or after the latest activation (`frozen_min_seq`, set by
        #: `on_screen_resume` -- None until the first one, so nothing shows).
        self._frozen_wanted = frozen_wanted
        self._frozen: tuple = ()
        self.frozen_min_seq: "int | None" = None
        #: The review-case line as last read. Every ordinary rebuild (open, the
        #: age tick, a trails update) re-reads it, so a case file that becomes
        #: readable later shows up without reopening; only a frozen-source
        #: redraw (t2350) reuses it, so a scan landing does not add case-record
        #: reads on the UI thread.
        self._review_line: "str | None" = None
        #: The referenced task's metadata, read when the details opened.
        self._task_meta = task_meta
        #: The task's trail membership (t2211_10). Unlike the item snapshot it
        #: follows the background scan (`set_trails`); None: not a task item.
        self._trails = trails
        self._store = store
        self._qa = qa
        self._num = num
        self._root = root
        self._store_dir = store_dir
        self._item = store.items[num]
        self._ctx = store.contexts.get(num)
        # The app's refresh-check map of the SAME store generation (both are
        # set together in `_apply`), passed in rather than re-scanned per open.
        self._step = model.next_step(self._item, refresh_check, keys)

    # The snapshot's identity: the item actions re-resolve `item_num` against
    # the CURRENT store and compare `item_rev` (t2211_3).
    @property
    def item_num(self) -> int:
        return self._num

    @property
    def item_rev(self) -> int:
        return self._item.rev

    @property
    def task_id(self) -> "str | None":
        """The local task this item names (the trail rows' task), or None."""
        return model.task_ref_id(self._item)

    @property
    def wants_frozen_sources(self) -> bool:
        return self._frozen_wanted

    @property
    def frozen_sources(self) -> tuple:
        """The frozen sources the Frozen lines show now (t2416_3's `v` key)."""
        return self._frozen

    # composition -----------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Static(_text(f"{self._item.cid} · {self._item.title}"),
                     classes="sp-title", id="sd-title")
        yield _RefreshProgress(id="refresh-progress")
        with VerticalScroll(classes="sp-text", id="sd-text"):
            yield Static(self.body_content(model.resolve_now()), id="sd-body")
        yield SelectOnClickList(*self._link_options(), classes="sp-links", id="sd-links")
        yield _footer()

    def on_mount(self) -> None:
        self.query_one("#sd-links", OptionList).focus()

    def body_content(self, now: _dt.datetime, reuse_review: bool = False) -> Content:
        """The item in labelled sections: styled labels, plain values.
        ``reuse_review``: keep the last-read review-case line (the frozen-source
        redraw only); every other caller reads it fresh."""
        it, step = self._item, self._step
        lines = [_section("Item"),
                 _field("What to do", step.what),
                 _field("How", step.how)]
        about = model.about_text(it.ref)
        if about:
            lines.append(_field("About", about))
        for src in self._frozen:
            lines.append(_field("Frozen", fp.describe_source(src)))
        meta = self._task_meta
        if meta is False:
            lines.append(_field("Task", "task file not found"))
        elif meta is not None:
            # One line (t2211_9): both labels styled, both values plain parts.
            lines.append(Content.assemble(("Priority".ljust(_LABEL_W), "bold"),
                                          meta.priority or "?", " · ",
                                          ("effort ", "bold"), meta.effort or "?"))
            lines.append(_field("Task status", (meta.status or "?")
                                + (" (archived)" if meta.archived else "")))
            lines.append(_field("Created", model.created_text(meta)))
        trails_line = self._trails_text()
        if trails_line:
            lines.append(_field("Trails", trails_line))
        lines.append(_field("Checked", "never" if it.checked_at in ("", "never") else
                            f"{it.checked_at} ({model.age_text(it.checked_at, now)})"))
        lines.append(_field("Outcome", it.outcome or "—"))
        lines.append(Content(""))
        ctx = self._ctx
        if ctx is None:
            lines.append(Content("No context entry."))
        else:
            lines.append(_section("Context"))
            lines.append(_field("Background", ctx.background or "—"))
            if ctx.origin:
                lines.append(_field("Origin", ""))
                for key, value in ctx.origin:
                    lines.append(_field(model.ORIGIN_LABELS.get(key, key), value, "  "))
            if ctx.direction:
                lines.append(_field("Direction", ctx.direction))
            if not reuse_review or self._review_line is None:
                self._review_line = model.review_line(self._store_dir, ctx)
            review = self._review_line
            if review:
                lines.append(Content(review))
        return Content("\n").join(lines)

    def body_text(self, now: _dt.datetime) -> str:
        return self.body_content(now).plain

    def _link_options(self) -> list:
        opts = []
        meta = self._task_meta
        if meta:
            opts.append(Option(Text(f"Task description: t{meta.task_id} ({meta.path})"),
                               id="taskdesc"))
        opts.extend(self._trail_options())
        ctx = self._ctx
        if ctx is not None:
            for i, (stype, ptr) in enumerate(ctx.sources):
                label = model.source_label(self._store_dir, stype, ptr)
                if label is None:   # a KEY receipt: store bookkeeping, hidden
                    continue
                opts.append(Option(Text(label), id=f"src:{i}"))
                if stype == "capture" and model.case_extras(self._store_dir, ptr):
                    opts.append(Option(Text("  Raw input (review case)"), id=f"raw:{i}"))
            for n in ctx.related:
                other = self._store.items.get(n)
                if other is None:
                    opts.append(Option(Text(f"Related: item c{n} (no longer in the store)"),
                                       id=f"relx:{n}", disabled=True))
                else:
                    opts.append(Option(Text(f"Related: item c{n} — {other.title}"),
                                       id=f"rel:{n}"))
        for n in model.referenced_by(self._store, self._num):
            opts.append(Option(Text(f"Mentioned by item c{n} — {self._store.items[n].title}"),
                               id=f"ref:{n}"))
        for idx, entry in model.qa_backlinks(self._qa, self._num):
            opts.append(Option(Text(f"Q&A entry {entry.ts}"), id=f"qa:{idx}"))
        if not opts:
            opts.append(Option(Text("No sources or links"), id="none", disabled=True))
        return opts

    # trails (t2211_10) -----------------------------------------------------

    def _trails_text(self) -> str:
        tt = self._trails
        if tt is None or tt.state == trails_model.OFF:
            return ""
        if tt.state == trails_model.IN:
            return ", ".join(t.short() for t in tt.trails)
        if tt.state == trails_model.NONE:
            return "none"
        if tt.state == trails_model.LOOKING:
            return "looking…"
        return f"unknown ({tt.reason})" if tt.reason else "unknown"

    def _trail_options(self) -> list:
        """One row per trail, keyed by its HANDLE (the row's stable identity:
        a refresh that moves or removes other trails never re-points it)."""
        tt = self._trails
        if tt is None or tt.state in (trails_model.OFF, trails_model.NONE):
            return []
        if tt.state == trails_model.LOOKING:
            return [Option(Text("Trails: looking…"), id="trailx", disabled=True)]
        if tt.state == trails_model.UNKNOWN:
            label = f"Trails: unknown ({tt.reason})" if tt.reason else "Trails: unknown"
            return [Option(Text(label), id="trailx", disabled=True)]
        opts = [Option(Text(t.label()), id=f"trail:{t.handle}") for t in tt.trails]
        if tt.reason:
            opts.append(Option(Text(f"Trails: some trails could not be read ({tt.reason})"),
                               id="trailx", disabled=True))
        return opts

    def set_trails(self, trails: "trails_model.TaskTrails") -> None:
        """A new scan result for this item's task: update the body line and
        the trail rows, keeping the highlighted row BY ID. A highlighted trail
        that is gone clears the highlight -- never a neighbouring row, which
        Enter would then open."""
        if self._trails is None or trails == self._trails:
            return
        previous, self._trails = self._trails, trails
        try:
            self.query_one("#sd-body", Static).update(self.body_content(model.resolve_now()))
            ol = self.query_one("#sd-links", OptionList)
        except Exception:  # noqa: BLE001 - not composed yet / closing
            return
        old = ol.highlighted_option
        old_id = old.id if old is not None else None
        ol.clear_options()
        ol.add_options(self._link_options())
        if old_id is None:
            return
        try:
            ol.highlighted = ol.get_option_index(old_id)
        except Exception:  # noqa: BLE001 - OptionDoesNotExist: the row is gone
            ol.highlighted = None
            if old_id.startswith("trail:"):
                handle = old_id[len("trail:"):]
                gone = previous.find(handle)
                self.app.notify(f"{gone.name if gone else handle} no longer lists "
                                f"t{self.task_id} — selection cleared",
                                severity="warning", markup=False)
        self.app.refresh_bindings()

    def highlighted_trail(self) -> "str | None":
        """The handle of the highlighted trail row, or None."""
        try:
            opt = self.query_one("#sd-links", OptionList).highlighted_option
        except Exception:  # noqa: BLE001
            return None
        oid = opt.id if opt is not None else ""
        return oid[len("trail:"):] if oid and oid.startswith("trail:") else None

    # frozen sources (t2350) -----------------------------------------------

    def set_frozen_sources(self, sources: tuple) -> None:
        """A scan result for this item: re-render the body on a change."""
        sources = tuple(sources)
        if sources == self._frozen:
            return
        self._frozen = sources
        try:
            self.query_one("#sd-body", Static).update(
                self.body_content(model.resolve_now(), reuse_review=True))
        except Exception:  # noqa: BLE001 - not composed yet / closing
            pass
        try:
            # t2416_3: the review key comes and goes with the Frozen lines.
            self.app.refresh_bindings()
        except Exception:  # noqa: BLE001 - no app yet / closing
            pass

    def on_screen_resume(self) -> None:
        # Covered by another screen when a scan landed: catch up now.
        if self._trails is not None:
            self.set_trails(self.app.trails_for(self.task_id))
        # The ONE request path for the frozen-source line, on the first
        # activation (Textual posts ScreenResume on the initial push) and on
        # every return: withhold what was shown -- the agent may have been
        # dropped while this screen was covered and not polling -- and accept
        # only a scan started from now on.
        if self._frozen_wanted:
            self.set_frozen_sources(())
            self.frozen_min_seq = self.app.request_frozen_sources()
        # Opened over a frozen agent's details: its key labels end here.
        self.app.refresh_bindings()

    # behaviour -------------------------------------------------------------

    def refresh_ages(self, now: _dt.datetime) -> None:
        """The clock moved: re-render the age line (the snapshot is unchanged)."""
        self.query_one("#sd-body", Static).update(self.body_content(now))

    def action_close(self) -> None:
        self.dismiss()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        kind, _, arg = (event.option.id or "").partition(":")
        app = self.app
        if kind == "taskdesc" and self._task_meta:
            path = self._task_meta.path
            self._follow(lambda: model.follow_pointer(self._root, self._store_dir,
                                                      "task", path))
        elif kind == "src":
            stype, ptr = self._ctx.sources[int(arg)]
            self._follow(lambda: model.follow_pointer(self._root, self._store_dir,
                                                      stype, ptr))
        elif kind == "raw":
            _stype, ptr = self._ctx.sources[int(arg)]
            extras = model.case_extras(self._store_dir, ptr)
            if extras:
                rel, sha = extras
                self._follow(lambda: model.follow_raw(self._store_dir, rel, sha))
        elif kind == "trail":
            # The selected row's OWN handle (its id), re-validated by the app.
            app.open_trail_from_details(self, arg)
        elif kind in ("rel", "ref"):
            app.open_item(int(arg))
        elif kind == "qa":
            # The entry THIS screen listed (its own snapshot), never a position
            # re-read from the current log: a restore + append reuses positions.
            app.open_qa_entry(self._qa.entries[int(arg)])

    def _follow(self, fn) -> None:
        self.run_worker(self._follow_worker(fn), group="pointer", exclusive=True)

    async def _follow_worker(self, fn) -> None:
        try:
            view = await asyncio.to_thread(fn)
        except Exception as e:  # noqa: BLE001 - follow_* never raise; belt and braces
            view = model.PointerView("pointer", error=f"Could not follow: {e}")
        if is_active_screen(self):
            self.app.push_screen(PointerViewerScreen(view))


# -- a direction's details (t2335_5) -------------------------------------------------

class DirectionDetailScreen(_OpenLinkMixin, ShortcutsMixin, GuardedDismissMixin, Screen):
    """One direction: its record, summary, drift reasons and situation text,
    then its open items grouped Now / Next / Waiting (Enter opens the item's
    details) and one row per linked trail (Enter shows the direction's tasks
    in it, like ``z``).

    A snapshot of the store generation it opened from; only the age line
    follows the clock. ``direction_rev`` is the rev it showed: ``D`` compares
    it with the store so a direction that changed since sends nothing."""

    _shortcuts_scope = "sitrep_tui.direction"
    _links_id = "dd-links"
    DEFAULT_CSS = _SPLIT_CSS.format(cls="DirectionDetailScreen")
    BINDINGS = list(_SPLIT_BINDINGS)

    def __init__(self, view: "dirs.DirectionView", store: st.TodoStore,
                 keys: "dict | None" = None) -> None:
        super().__init__()
        self._view = view
        self._store = store
        self._keys = keys or dict(model.DEFAULT_KEYS)

    @property
    def direction_slug(self) -> str:
        return self._view.slug

    @property
    def direction_rev(self) -> int:
        return self._view.rev

    def compose(self) -> ComposeResult:
        v = self._view
        yield Static(_text(f"Direction: {v.title} ({v.slug})"), classes="sp-title",
                     id="dd-title")
        with VerticalScroll(classes="sp-text", id="dd-text"):
            yield Static(self.body_content(model.resolve_now()), id="dd-body")
        yield SelectOnClickList(*self._link_options(), classes="sp-links", id="dd-links")
        yield _footer()

    def on_mount(self) -> None:
        self.query_one("#dd-links", OptionList).focus()

    def body_content(self, now: _dt.datetime) -> Content:
        v = self._view
        checked = ("never checked" if v.checked_at in ("", "never") else
                   f"checked {v.checked_at} ({model.age_text(v.checked_at, now)})")
        lines = [_section("Direction"),
                 _field("Rank", str(v.rank) if v.rank else "unranked"),
                 _field("Freshness", f"{dirs.freshness_word(v.freshness)} · {checked}"),
                 _field("Next", v.next or "—"),
                 _field("Items", f"{len(v.pending)} open, {len(v.members)} in all"),
                 _field("Trails", f"{len(v.trails)} linked" if v.trails else "none linked")]
        if not v.has_record:
            lines.append(_field("Record", "none yet — the agent has not summarised it"))
        lines.append(Content(""))
        lines.append(_section("Summary"))
        lines.append(Content(v.summary or "No summary yet."))
        if v.drift:
            lines.append(Content(""))
            lines.append(_section("Drift"))
            lines.extend(Content(f"- {dirs.reason_text(r)}") for r in v.drift)
        lines.append(Content(""))
        lines.append(_section("Situation"))
        lines.extend(Content(line) for line in v.situation)
        if not v.situation:
            lines.append(Content("No situation text."))
        return Content("\n").join(lines)

    def body_text(self, now: _dt.datetime) -> str:
        return self.body_content(now).plain

    def _link_options(self) -> list:
        v = self._view
        opts = []
        items = self._store.items if self._store is not None else {}
        pending = [n for n in v.pending if n in items]
        for slot, heading in st.SLOTS:
            members = [n for n in pending if st._slot_of(items[n]) == slot]
            if not members:
                continue
            opts.append(Option(Text(f"{model.group_label(slot, heading)} ({len(members)})",
                                    style="bold"), id=f"hdr:{slot}", disabled=True))
            for n in members:
                opts.append(Option(Text(f"c{n} — {items[n].title}"), id=f"item:{n}"))
        for handle in v.trails:
            opts.append(Option(Text(f"Trail: {handle}"), id=f"trail:{handle}"))
        if not v.trails:
            key = self._keys.get("k_directions", model.DEFAULT_KEYS["k_directions"])
            opts.append(Option(Text(f"No linked trail — {key} asks the agent to "
                                    f"re-summarise (>d {v.slug})"),
                               id="trailnone", disabled=True))
        if not pending and not v.trails:
            opts.append(Option(Text("No open items or trails"), id="none", disabled=True))
        return opts

    def highlighted_trail(self) -> "str | None":
        """The handle of the highlighted trail row, or None."""
        try:
            opt = self.query_one("#dd-links", OptionList).highlighted_option
        except Exception:  # noqa: BLE001
            return None
        oid = opt.id if opt is not None else ""
        return oid[len("trail:"):] if oid and oid.startswith("trail:") else None

    def refresh_ages(self, now: _dt.datetime) -> None:
        """The clock moved: re-render the age line (the snapshot is unchanged)."""
        self.query_one("#dd-body", Static).update(self.body_content(now))

    def action_close(self) -> None:
        self.dismiss()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        kind, _, arg = (event.option.id or "").partition(":")
        if kind == "item":
            self.app.open_item(int(arg))
        elif kind == "trail":
            # The selected row's OWN handle, re-validated by the app.
            self.app.open_direction_trail(self, arg)


# -- a frozen agent's details ---------------------------------------------------------

class FrozenAgentScreen(_OpenLinkMixin, ShortcutsMixin, GuardedDismissMixin, Screen):
    """One frozen agent: its statuses, each on its own line, then the one Next
    action and the items that belong, or may belong, to it.

    Unlike an item's details it is live: it shows the last scan, and says
    ``checking…`` from each activation until a scan started since then lands.
    It has no ``item_num``: the item keys (dismiss, ask, pick ...) work on an
    item's own details, which Enter on its row opens."""

    _shortcuts_scope = "sitrep_tui.frozen"
    _links_id = "fa-links"
    DEFAULT_CSS = _SPLIT_CSS.format(cls="FrozenAgentScreen")
    BINDINGS = list(_SPLIT_BINDINGS)

    def __init__(self, record_id: str) -> None:
        super().__init__()
        self.frozen_record_id = record_id
        #: The status as drawn: what the keys act on. None until one is known.
        self.status = None
        self._task_text = ""
        self._rows: list = []

    def compose(self) -> ComposeResult:
        yield Static(_text(f"Frozen agent: {self.frozen_record_id}"),
                     classes="sp-title", id="fa-title")
        yield _RefreshProgress(id="refresh-progress")
        with VerticalScroll(classes="sp-text", id="fa-text"):
            yield Static(_text("Checking this agent…"), id="fa-body")
        yield SelectOnClickList(classes="sp-links", id="fa-links")
        yield _footer()

    def on_mount(self) -> None:
        self.set_status(self.app.frozen_status_of(self.frozen_record_id))
        self.query_one("#fa-links", OptionList).focus()

    def on_screen_resume(self) -> None:
        self.app.frozen_view_resumed()

    def highlighted_row(self) -> str:
        """The highlighted row's id; the Next row when none is."""
        opt = self._links().highlighted_option
        return opt.id if opt is not None and opt.id else frozen.NEXT_ROW

    def body_text(self) -> str:
        return self.query_one("#fa-body", Static).content.plain

    def set_status(self, status) -> None:
        """Draw ``status``; None (not known yet) keeps what is shown."""
        task = self.app.frozen_task_text(self.frozen_record_id) or self._task_text
        if status is not None and (status, task) != (self.status, self._task_text):
            self.status, self._task_text = status, task
            self.query_one("#fa-title", Static).update(_text(frozen.title_text(status)))
            self.query_one("#fa-body", Static).update(Content("\n").join(
                [_field(label, value) for label, value in frozen.body_fields(status, task)]))
        self.sync_rows()

    def sync_rows(self) -> None:
        """Redraw the rows that changed, in place while the rows are the same
        ones: the highlight then never moves. A highlighted item that left the
        list hands it to the Next row, never to a neighbouring item."""
        app = self.app
        suffix, _why = app.frozen_next_availability(self.status)
        rows = [(frozen.NEXT_ROW, frozen.next_text(self.status, suffix, app.drop_key()),
                 "dim" if suffix else "bold", False)]
        if self.status is not None:
            rows += [(rid, text, "bold" if heading else "", heading) for rid, text, heading
                     in frozen.link_rows(self.status, app.item_titles())]
        if rows == self._rows:
            return
        ol = self._links()
        old, self._rows = self._rows, rows
        if [r[0] for r in old] == [r[0] for r in rows]:
            for was, row in zip(old, rows):
                if was != row:
                    ol.replace_option_prompt(row[0], Text(row[1], style=row[2]))
            return
        keep = self.highlighted_row()
        ol.clear_options()
        ol.add_options([Option(Text(text, style=style), id=rid, disabled=heading)
                        for rid, text, style, heading in rows])
        ids = [r[0] for r in rows]
        ol.highlighted = ids.index(keep) if keep in ids else 0

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        super().on_option_list_option_highlighted(event)
        # What `t` acts on moved with the highlight, and the labels are the
        # app's: refreshing this screen alone leaves the previous row's.
        self.app.refresh_bindings()

    def action_close(self) -> None:
        self.dismiss()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        cid = frozen.row_cid(event.option.id)
        if cid:
            self.app.open_item(int(cid[1:]))
        elif event.option.id == frozen.NEXT_ROW:
            self.app.start_frozen_next(self.status)


# -- the pointer viewer ----------------------------------------------------------

class PointerViewerScreen(ShortcutsMixin, GuardedDismissMixin, Screen):
    """What one pointer resolved to: read-only text with line numbers, or --
    for task / plan files and `.md` file pointers -- rendered Markdown, with
    `m` switching to the raw text. A pointer with a `#L` line starts raw (the
    line is what it points at). Markdown links are never opened."""

    _shortcuts_scope = "sitrep_tui.viewer"
    DEFAULT_CSS = """
    PointerViewerScreen #pv-title { background: $boost; padding: 0 1; height: auto; }
    PointerViewerScreen #pv-note { padding: 0 1; height: auto; color: $warning; }
    PointerViewerScreen #pv-note.hidden { display: none; }
    PointerViewerScreen #pv-text { height: 1fr; }
    PointerViewerScreen #pv-md { height: 1fr; padding: 0 1; }
    PointerViewerScreen #pv-md:focus { background: $boost 40%; }
    """
    BINDINGS = [Binding("escape", "close", "Back"),
                Binding("m", "toggle_markdown", "Rendered/raw")]

    def __init__(self, view: model.PointerView) -> None:
        super().__init__()
        self.view = view
        #: Showing the rendered Markdown (only possible for a markdown view).
        self.rendered = bool(view.markdown and not view.error and not view.focus_line)

    def compose(self) -> ComposeResult:
        yield Static(_text(self.view.title), id="pv-title")
        note = "\n".join(x for x in (self.view.error, self.view.note) if x)
        yield Static(_text(note), id="pv-note", classes="" if note else "hidden")
        if self._has_markdown():
            with VerticalScroll(id="pv-md"):
                # open_links=False: a link in a repo file is shown, never opened.
                yield Markdown(model.markdown_source(self.view.text), open_links=False)
        yield TextArea(self.view.text, read_only=True, show_line_numbers=True,
                       line_number_start=max(1, self.view.first_line), id="pv-text")
        yield _footer()

    def _has_markdown(self) -> bool:
        return bool(self.view.markdown and not self.view.error)

    def on_mount(self) -> None:
        area = self.query_one("#pv-text", TextArea)
        if self.view.focus_line:
            row = min(max(0, self.view.focus_line - self.view.first_line),
                      max(0, area.document.line_count - 1))
            area.move_cursor((row, 0), center=True)
        self._show()

    def _show(self) -> None:
        area = self.query_one("#pv-text", TextArea)
        if self._has_markdown():
            md = self.query_one("#pv-md", VerticalScroll)
            md.display = self.rendered
            area.display = not self.rendered
            (md if self.rendered else area).focus()
        else:
            area.focus()

    def check_action(self, action: str, parameters: tuple) -> "bool | None":
        if action == "toggle_markdown":
            return self._has_markdown()
        return super().check_action(action, parameters)

    def action_toggle_markdown(self) -> None:
        if self._has_markdown():
            self.rendered = not self.rendered
            self._show()

    def action_close(self) -> None:
        self.dismiss()


# -- the Q&A log -----------------------------------------------------------------

class QaLogScreen(_OpenLinkMixin, ShortcutsMixin, GuardedDismissMixin, Screen):
    """The Q&A log, newest entry first (the snapshot taken when it opened)."""

    _shortcuts_scope = "sitrep_tui.qa"
    _links_id = "ql-list"
    DEFAULT_CSS = """
    QaLogScreen #ql-title { background: $boost; padding: 0 1; height: auto; }
    QaLogScreen #ql-list { height: 1fr; }
    """
    BINDINGS = [_OPEN_BINDING, Binding("escape", "close", "Back")]

    def __init__(self, qa: "st.QaLog | None", qa_error: str) -> None:
        super().__init__()
        self._qa = qa
        self._qa_error = qa_error

    def compose(self) -> ComposeResult:
        entries = model.qa_newest_first(self._qa)
        title = f"Q&A log — {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}"
        if self._qa_error:
            title += f"\nQ&A log unusable: {self._qa_error}"
            if self._qa is not None:
                title += " — showing the last good log"
        yield Static(_text(title), id="ql-title")
        opts = []
        for idx, entry in entries:
            cids = ",".join(f"c{n}" for n in entry.items) or "-"
            opts.append(Option(Text(f"{entry.ts}  items: {cids} — "
                                    f"{model.qa_first_line(entry)}"), id=f"qa:{idx}"))
        if not opts:
            opts.append(Option(Text("No Q&A entries"), id="none", disabled=True))
        yield SelectOnClickList(*opts, id="ql-list")
        yield _footer()

    def on_mount(self) -> None:
        self.query_one("#ql-list", OptionList).focus()

    def action_close(self) -> None:
        self.dismiss()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        kind, _, arg = (event.option.id or "").partition(":")
        if kind == "qa":
            self.app.open_qa_entry(self._qa.entries[int(arg)])


class QaEntryScreen(_OpenLinkMixin, ShortcutsMixin, GuardedDismissMixin, Screen):
    """One Q&A entry: its body (scrollable) above links to the items it names.

    Shows the entry object it was given -- the one the user selected -- and
    says so when that entry is no longer in the current log."""

    _shortcuts_scope = "sitrep_tui.qa_entry"
    _links_id = "qe-links"
    DEFAULT_CSS = _SPLIT_CSS.format(cls="QaEntryScreen")
    BINDINGS = list(_SPLIT_BINDINGS)

    def __init__(self, entry: st.QaEntry, store: "st.TodoStore | None",
                 in_current_log: bool = True) -> None:
        super().__init__()
        self._entry = entry
        self._store = store
        self._in_current_log = in_current_log

    def compose(self) -> ComposeResult:
        title = f"Q&A {self._entry.ts}"
        if not self._in_current_log:
            title += " — no longer in the current log (the store changed since it was listed)"
        yield Static(_text(title), classes="sp-title", id="qe-title")
        with VerticalScroll(classes="sp-text", id="qe-text"):
            yield Static(_text("\n".join(self._entry.body) or "(empty)"), id="qe-body")
        opts = []
        items = self._store.items if self._store is not None else {}
        for n in self._entry.items:
            if n in items:
                opts.append(Option(Text(f"c{n}: {items[n].title}"), id=f"item:{n}"))
            else:
                opts.append(Option(Text(f"c{n} (not in store)"), id=f"itemx:{n}",
                                   disabled=True))
        if not opts:
            opts.append(Option(Text("This entry names no items"), id="none", disabled=True))
        yield SelectOnClickList(*opts, classes="sp-links", id="qe-links")
        yield _footer()

    def on_mount(self) -> None:
        self.query_one("#qe-links", OptionList).focus()

    def action_close(self) -> None:
        self.dismiss()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        kind, _, arg = (event.option.id or "").partition(":")
        if kind == "item":
            self.app.open_item(int(arg))


# -- the app ---------------------------------------------------------------------

class _SitrepScreen(Screen):
    """The default screen. ``AUTO_FOCUS = ""``: startup focus is claimed
    explicitly (`tui_conventions.md`, "Startup focus")."""

    AUTO_FOCUS = ""

    def on_screen_resume(self) -> None:
        self.app.frozen_view_resumed()


class SitrepTuiApp(actions.SitrepActionsMixin, TuiSwitcherMixin, ShortcutsMixin, App):
    """The repository's sitrep store, and the deterministic actions on it."""

    _shortcuts_scope = "sitrep_tui"
    TITLE = "ait sitrep tui"
    #: The Item details scope a DETAIL_ONLY_ACTIONS binding is settled against
    #: (t2416_3, ``_settle_detail_scope``).
    DETAIL_SCOPE = (ItemDetailScreen._shortcuts_scope, tuple(ItemDetailScreen.BINDINGS))
    #: The other details screen that binding works on (``_settle_frozen_scope``).
    FROZEN_SCOPE = (FrozenAgentScreen._shortcuts_scope, tuple(FrozenAgentScreen.BINDINGS))
    harvest_progress = reactive("", init=False)

    def get_driver_class(self):
        driver_class = super().get_driver_class()
        if os.name != "posix":
            return driver_class

        from textual.drivers.linux_driver import LinuxDriver

        if driver_class is not LinuxDriver:
            return driver_class

        class SitrepDriver(LinuxDriver):
            def _get_terminal_size(self) -> tuple[int, int]:
                # Textual uses this hook at startup and on SIGWINCH. Its
                # default shutil.get_terminal_size() prefers exported sizes
                # and falls back to stdout, which may be redirected. The
                # Linux driver draws on stderr and reads keys from stdin.
                for fd in (2, 0):
                    try:
                        width, height = os.get_terminal_size(fd)
                    except OSError:
                        continue
                    if width > 0 and height > 0:
                        return width, height
                return super()._get_terminal_size()

        return SitrepDriver

    CSS = """
    /* Title, status and situation each look different. Title and status are
       one row each, cut with an ellipsis: the status puts actionable states
       (agent not running, refresh errors) first so the cut never hides them. */
    #st-title { height: 1; padding: 0 1; background: $accent 30%; text-style: bold;
                text-wrap: nowrap; text-overflow: ellipsis; }
    #st-status { height: 1; padding: 0 1; background: $boost; color: $text-muted;
                 text-wrap: nowrap; text-overflow: ellipsis; }
    #st-status.alert { color: $text-warning; text-style: bold; }
    /* The status row's tooltip carries its full text: Textual's default
       40-cell cap would overflow a narrower pane and clip every line. */
    Tooltip { max-width: 100%; }
    #st-banner { background: $error 30%; padding: 0 1; height: auto; display: none; }
    #st-banner.visible { display: block; }
    /* max-height includes the titled top rule (border-box): 5 text rows. */
    #st-situation { height: auto; max-height: 6; padding: 0 1;
                    border-top: solid $accent 50%; border-title-color: $accent;
                    border-title-style: bold; border-title-align: left; }
    #st-situation.hidden { display: none; }
    /* The column header: outside the list so it never scrolls; the left inset
       is the list's border + padding, so its columns sit over the rows'. */
    #st-columns { height: 1; padding: 0 1 0 2; text-style: bold; text-wrap: nowrap;
                  text-overflow: ellipsis; }
    /* One line per row, cut with an ellipsis (OptionList wraps by default and
       ignores Text.no_wrap): a short pane shows twice the rows. */
    #st-list { height: 1fr; text-wrap: nowrap; text-overflow: ellipsis; }
    """

    BINDINGS = [
        *TuiSwitcherMixin.SWITCHER_BINDINGS,
        *ShortcutsMixin.SHORTCUTS_MIXIN_BINDINGS,
        Binding("q", "quit", "Quit"),
        # `priority`: the focused list's own hidden `enter` would otherwise
        # shadow this one in the footer. Inert (falls through) on sub-screens
        # and with no item highlighted -- see check_action.
        Binding("enter", "open_item", "Details", priority=True),
        # The label follows the state ("Show done" / "Hide done", t2211_9):
        # `_set_binding_label` swaps it in the live keymap.
        Binding("d", "toggle_closed", _CLOSED_LABELS[False]),
        Binding("l", "qa_log", "Q&A log"),
        Binding("s", "toggle_situation", "Situation"),
        # t2211_9: filter the list by task labels; `F` only while filtered.
        # On the Frozen tab they find an agent, and their labels say so.
        Binding("f", "filter_labels", _FILTER_LABELS["filter_labels"]),
        Binding("F", "clear_label_filter", _FILTER_LABELS["clear_label_filter"]),
        # t2334: the item-type tabs. `priority`, because the focused list owns
        # bindings for these keys too: without it the footer resolves `right`
        # to the list's hidden scroll_right (no "Next tab" shown), and a remap
        # onto a key the list claims (`down`) runs the list's action instead.
        # Off the main screen check_action returns False (_MAIN_ACTIONS), so
        # run_action declines and the key falls through to the sub-screen's
        # widgets -- a TextArea keeps its cursor keys.
        Binding("left", "prev_tab", "Prev tab", show=False, priority=True),
        Binding("right", "next_tab", "Next tab", priority=True),
        # t2211_3: shown only where they apply (check_action).
        *(Binding(key, action, label) for action, key, label in actions.ACTION_BINDINGS),
    ]

    def __init__(self, root: str, store_dir: str,
                 reload_interval: float = RELOAD_INTERVAL, *, runner=None,
                 roles_probe=None, own_session=None,
                 startup_harvest: bool = False, trails_scan=None,
                 deliver=None, frozen_scan=None, frozen_verify=None,
                 frozen_status=None, initial_tab: str = "") -> None:
        super().__init__()
        self._init_actions(runner=runner, roles_probe=roles_probe,
                           own_session=own_session, startup_harvest=startup_harvest,
                           trails_scan=trails_scan, deliver=deliver,
                           frozen_scan=frozen_scan, frozen_verify=frozen_verify,
                           frozen_status=frozen_status)
        self.current_tui_name = "sitrep_tui"
        self.root = root
        self.store_dir = store_dir
        self._reload_interval = reload_interval
        #: The last GOOD parse of each file; kept when a later read fails.
        self.store: "st.TodoStore | None" = None
        self.qa: "st.QaLog | None" = None
        self.todo_error = ""
        self.qa_error = ""
        self._digest = None
        self._show_closed = False
        #: The label filter (t2211_9): per-session UI state, never written.
        self._label_filter: frozenset = frozenset()
        #: The active item-type tab (t2334): per-session UI state, never written.
        #: ``initial_tab``: a tab id; an unknown or empty one is All.
        self._tab = model.tab_by_id(initial_tab).id
        #: The Frozen tab's search, apart from the label filter; kept while the
        #: TUI runs. ``_frozen_select``: an agent to highlight once it is listed.
        self._find_agent = ""
        self._frozen_select = ""
        #: The status scan that must have landed before it is given up as absent.
        self._frozen_select_seq = 0
        #: What the rows were last drawn from (``_frozen_draw_state``).
        self._frozen_drawn: "tuple | None" = None
        #: The Frozen tab's rows as drawn: ``[(option id, text, selectable)]``.
        self._frozen_rows: list = []
        self._show_situation = True
        self._loaded_at = ""
        #: Visible item cids in list order, and the label each row shows.
        self._order: list = []
        self._row_labels: dict = {}
        #: Width of the Item column, and refresh's per-item checks (the
        #: "What to do" guidance follows what refresh really re-checks).
        self._cid_w = model.COLUMNS[0][1]
        self._checks: dict = {}
        #: Each task item's TaskMeta (or False: file not found), per store
        #: generation -- set in `_apply` with the store.
        self._metas: dict = {}
        #: The directions (t2335_5) and the items in no direction, per store
        #: generation (set in `_apply`).
        self._dir_views: list = []
        self._unassigned: frozenset = frozenset()
        #: The All tab's "in no direction" filter (Enter on that line):
        #: per-session UI state, cleared by `F` and by any tab switch.
        self._unassigned_only = False
        #: The Directions tab as last drawn: each direction's rev (what `D`
        #: compares) and each row's text (what the age tick compares).
        self._dir_revs: dict = {}
        self._dir_labels: dict = {}
        #: One reload at a time: read AND apply under it (see `_reload_now`).
        self._reload_lock = asyncio.Lock()
        #: The last reload attempt's unexpected error ("" when it completed):
        #: a TRANSIENT failure, unlike `todo_error` (a diagnosed store problem
        #: that Restore answers).
        self._reload_error = ""

    # composition -----------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Static("", id="st-title")
        yield Static("", id="st-status")
        yield _RefreshProgress(id="refresh-progress")
        yield Static("", id="st-banner")
        with VerticalScroll(id="st-situation"):
            yield Static("", id="st-situation-text")
        yield ItemTabStrip(id="st-tabs")
        yield Static(_text(model.header_text()), id="st-columns")
        yield SelectOnClickList(id="st-list")
        yield _footer()

    def get_default_screen(self) -> Screen:
        return _SitrepScreen()

    def on_mount(self) -> None:
        # One small synchronous read so the first frame already shows the store.
        self._apply(model.load_snapshot(self.store_dir))
        self.set_interval(self._reload_interval, self._poll_store)
        self.call_after_refresh(self._claim_startup_focus)
        self._start_actions()

    def watch_harvest_progress(self, label: str) -> None:
        for screen in self.screen_stack:
            for progress in screen.query(_RefreshProgress):
                progress.show_progress(label)

    def _claim_startup_focus(self) -> None:
        try:
            self._list().focus()
        except Exception:  # noqa: BLE001 - the app may already be closing
            pass

    def _main(self) -> Screen:
        return self.screen_stack[0]

    def _is_main_screen(self, screen) -> bool:
        return isinstance(screen, _SitrepScreen)

    def _list(self) -> OptionList:
        return self._main().query_one("#st-list", OptionList)

    # data ------------------------------------------------------------------

    async def _poll_store(self) -> None:
        """One reload tick. Never raises (a raising timer callback would end the
        app): a read failure is reported by the snapshot, anything else skips
        this tick. The read and its apply run under ``_reload_lock``, so two
        reloads (the tick and ``_reload_now``) apply in the order they read."""
        await self._reload_once()

    async def _reload_once(self) -> bool:
        """One locked read + apply. Never raises. True only when THIS attempt
        read the store and it is usable afterwards: an attempt that failed
        (an unexpected error, logged) proves nothing, and neither does a parse
        failure, which keeps the LAST GOOD store with ``todo_error`` set. An
        unchanged digest is a successful read of the store already applied.

        A failed attempt forgets the digest, so the next one parses and applies
        the same bytes again rather than skipping them as already applied
        (``_apply`` commits a whole generation or none of it, but a render
        after the commit may be what failed). Its error is kept in
        ``_reload_error``: transient, not a store problem (``todo_error``)."""
        async with self._reload_lock:
            try:
                snap = await asyncio.to_thread(model.load_snapshot, self.store_dir,
                                               self._digest)
                if snap is None:
                    self._refresh_ages()
                else:
                    self._apply(snap)
            except Exception as e:  # noqa: BLE001
                self.log.error(f"sitrep tui: reload tick failed: {e}")
                self._digest = None
                self._reload_error = str(e) or type(e).__name__
                return False
            self._reload_error = ""
            return self.store is not None and not self.todo_error

    async def _reload_now(self) -> bool:
        """A reload now, through the one ordered path; its own attempt's result
        (see ``_reload_once``). The timer path (``_poll_store``) stays
        non-raising and ignores it."""
        return await self._reload_once()

    def _apply(self, snap: model.Snapshot) -> None:
        """Apply one snapshot. Everything derived from the store is computed
        FIRST and committed together with it, the digest last: a failure while
        deriving leaves the previous generation whole (store, views, digest),
        never a new store beside old views."""
        store = snap.store if snap.store is not None else self.store
        checks = model.refresh_checks(store)
        metas = model.task_metas(self.root, store)
        views = dirs.direction_views(store)
        unassigned = (frozenset(st.unassigned_items(store))
                      if store is not None else frozenset())
        self.store = store
        if snap.qa is not None:
            self.qa = snap.qa
        self.todo_error = snap.todo_error
        self.qa_error = snap.qa_error
        self._checks = checks
        self._metas = metas
        self._dir_views = views
        self._unassigned = unassigned
        self._digest = snap.digest
        # A new store generation may name new tasks: rescan their trails.
        self._kick_trails_scan()
        # It may also have triaged or decided a frozen agent's item.
        self._agent_scan_tick()
        self._loaded_at = _dt.datetime.now().strftime("%H:%M:%S")
        self._render_header()
        self._render_banner()
        self._render_situation()
        self._rebuild_list()

    def _render_header(self) -> None:
        main = self._main()
        main.query_one("#st-title", Static).update(_text(f"Sitrep · {self.root}"))
        alerts, rest = self._status_parts()
        # One plain Content for both: a str tooltip would be parsed as markup,
        # and the status carries label names from the repository.
        status = _text(" · ".join(alerts + rest))
        widget = main.query_one("#st-status", Static)
        widget.update(status)
        widget.tooltip = status
        widget.set_class(bool(alerts), "alert")

    def _status_parts(self) -> tuple:
        """The status row as ``(alerts, rest)``. Alerts -- states the user can
        act on -- lead the row, so its one-line cut reaches them last."""
        if self.store is None:
            state = "store unusable"
        elif not self.store.items:
            state = "no items yet"
        else:
            now = sum(1 for it in self.store.items.values()
                      if it.group == "now" and it.state == "open")
            n = len(self.store.items)
            state = (f"{n} item{'s' if n != 1 else ''} · {now} open in "
                     f"{model.group_label('now')}")
            state += self._visibility_note()
        alerts, rest = [], [state, f"read {self._loaded_at}"]
        (rest if self.agent_state == "running" else alerts).append(self.agent_header())
        if self._last_refresh is not None:
            at, ok = self._last_refresh
            if ok:
                rest.append(f"refreshed {at} ok")
            else:
                alerts.append(f"refreshed {at} with errors")
        return alerts, rest

    def _render_banner(self) -> None:
        lines = []
        if self.todo_error:
            lines.append(f"Store unusable: {self.todo_error}")
            if self.store is not None:
                lines.append("Showing the last good view.")
        if self.qa_error:
            lines.append(f"Q&A log unusable: {self.qa_error}")
        if lines:
            lines.append(f"Press {self.key_for('restore_store')} to restore the last "
                         "good generation.")
        banner = self._main().query_one("#st-banner", Static)
        banner.update(_text("\n".join(lines)))
        banner.set_class(bool(lines), "visible")

    def _render_situation(self) -> None:
        # The situation TEXT per direction. A direction's record (title, rank,
        # freshness ...) is not shown here, and a block with no text adds no
        # heading. The slug is a styled heading; store text stays plain.
        directions = self.store.directions if self.store is not None else {}
        lines = []
        shown = 0
        for slug in sorted(directions):
            if directions[slug].situation:
                shown += 1
                lines.append(_section(slug))
                lines.extend(Content(line) for line in directions[slug].situation)
        pane = self._main().query_one("#st-situation", VerticalScroll)
        pane.border_title = f"Situation · {shown} direction{'s' if shown != 1 else ''}"
        self._main().query_one("#st-situation-text", Static).update(
            Content("\n").join(lines))
        # The Directions tab hides it: its rows are the directions, and each
        # direction's details show its situation text (t2335_5).
        pane.set_class(not (lines and self._show_situation)
                       or self._on_directions_tab() or self._on_frozen_tab(), "hidden")

    def _on_directions_tab(self) -> bool:
        return model.tab_by_id(self._tab).kind == model.DIRECTIONS_KIND

    def _on_frozen_tab(self) -> bool:
        return model.tab_by_id(self._tab).kind == model.FROZEN_KIND

    def _selected_row_id(self) -> "str | None":
        """The highlighted main-list row's id (any kind), or None."""
        try:
            opt = self._list().highlighted_option
        except Exception:  # noqa: BLE001
            return None
        if opt is None or opt.disabled:
            return None
        return opt.id

    def _direction_in_view(self) -> "tuple | None":
        """The direction a direction key acts on (t2335_5): ``(slug, the rev
        the user saw)`` -- a direction's details (the rev as opened) or a
        highlighted row of the Directions tab (as drawn); ``("", None)`` on
        that tab with no direction highlighted (the store-wide target); None
        anywhere else."""
        top = self._top_screen()
        if isinstance(top, DirectionDetailScreen):
            return (top.direction_slug, top.direction_rev)
        if isinstance(top, _SitrepScreen) and self._on_directions_tab():
            oid = self._selected_row_id()
            if oid and oid.startswith("dir:"):
                slug = oid[len("dir:"):]
                return (slug, self._dir_revs.get(slug, 0))
            return ("", None)
        return None

    def _selected_cid(self) -> "str | None":
        try:
            opt = self._list().highlighted_option
        except Exception:  # noqa: BLE001
            return None
        if opt is None or not (opt.id or "").startswith("c"):
            return None
        return opt.id

    def _in_tab(self, item: st.Item) -> bool:
        """Whether the active tab shows ``item`` (t2334)."""
        return model.tab_by_id(self._tab).holds(item, self._checks.get(item.num))

    def _label_ok(self, item: st.Item) -> bool:
        """Whether the label filter lets ``item`` through (t2211_9)."""
        return model.filter_match(self._metas.get(item.num), self._label_filter)

    def _passes(self, item: st.Item) -> bool:
        return (self._in_tab(item) and self._label_ok(item)
                and (not self._unassigned_only or item.num in self._unassigned))

    def _visibility_note(self) -> str:
        """What the list is NOT showing, for the header (t2211_9): the closed
        items `d` would reveal (those passing the label filter) while they are
        hidden, and the active label filter with the items it hides from the
        groups on show. Both count only items of the active tab (t2334)."""
        note = ""
        if self.store is None or self._on_frozen_tab():
            return note
        if not self._show_closed:
            parts = []
            for slot, word in (("done", "done"), ("dismissed", "dismissed")):
                n = sum(1 for it in self.store.items.values()
                        if st._slot_of(it) == slot and self._passes(it))
                if n:
                    parts.append(f"{n} {word}")
            if parts:
                note += f" · {', '.join(parts)} hidden"
        if self._label_filter:
            hidden = sum(len([it for it in items
                              if self._in_tab(it) and not self._label_ok(it)])
                         for _slot, _h, items in model.group_items(self.store,
                                                                    self._show_closed))
            shown = ", ".join(model.label_display(label, model.LABEL_DISPLAY_MAX)
                              for label in sorted(self._label_filter))
            note += (f" · filtered by: {shown}"
                     f" · {hidden} hidden ({self._app_key('clear_label_filter', 'F')}"
                     " clears)")
        if self._unassigned_only:
            note += (" · in no direction "
                     f"({self._app_key('clear_label_filter', 'F')} clears)")
        return note

    def _app_key(self, action: str, default: str) -> str:
        """The effective key of one of this app's own bindings (overrides
        included)."""
        try:
            import keybinding_registry
            return keybinding_registry.resolve_key(self._shortcuts_scope, action,
                                                   default) or default
        except Exception:  # noqa: BLE001 - a hint, never fatal
            return default

    def _rebuild_list(self, focus_closed: bool = False,
                      tab_switched: bool = False) -> None:
        """Re-render the rows, keeping the highlighted item by cid. A highlighted
        item that vanished (or that the closed toggle or the label filter hid)
        hands the highlight to the item now at its position, clamped to the last
        row. ``focus_closed`` (the closed toggle turning ON, t2211_9) moves the
        highlight to the first visible item of the first non-empty closed group
        instead, which also scrolls it into view: those groups are appended at
        the BOTTOM, off-screen in a short pane. ``tab_switched`` (t2334): an
        item the new tab does not show hands the highlight to its FIRST row --
        a position in another tab's list means nothing here. A type tab with no
        row shows one disabled empty-state line, and nothing is highlighted.
        The Directions and Frozen tabs draw their own rows
        (``_rebuild_directions``, ``_rebuild_frozen``)."""
        if self._on_directions_tab():
            self._rebuild_directions(tab_switched)
            return
        if self._on_frozen_tab():
            self._rebuild_frozen(tab_switched)
            self._render_tabs()
            self.refresh_bindings()
            return
        ol = self._list()
        prev = self._selected_cid()
        prev_pos = self._order.index(prev) if prev in self._order else None
        now = model.resolve_now()
        options, order, labels = [], [], {}
        first_closed = None
        self._cid_w = model.cid_width(self.store)
        self._main().query_one("#st-columns", Static).update(
            _text(model.header_text(self._cid_w)))
        if self.store is not None:
            for slot, heading, items in model.group_items(self.store, self._show_closed):
                shown = [it for it in items if self._passes(it)]
                options.append(Option(Text(f"{heading} ({len(shown)})", style="bold"),
                                      id=f"hdr:{slot}", disabled=True))
                if slot in _CLOSED_SLOTS and shown and first_closed is None:
                    first_closed = shown[0].cid
                for it in shown:
                    label = model.row_text(it, now, self._cid_w, self._checks.get(it.num),
                                           self._metas.get(it.num))
                    options.append(Option(_row(label), id=it.cid))
                    order.append(it.cid)
                    labels[it.cid] = label
        tab = model.tab_by_id(self._tab)
        if tab.item_type is not None and not order:
            options = [Option(Text(f"Nothing in {tab.label}.", style="dim"),
                              id="empty", disabled=True)]
        ol.clear_options()
        ol.add_options(options)
        self._order, self._row_labels = order, labels
        target = None
        if focus_closed and first_closed is not None:
            target = first_closed
        elif prev in order:
            target = prev
        elif order:
            target = order[0] if tab_switched else order[min(prev_pos or 0,
                                                             len(order) - 1)]
        if target is not None:
            ol.highlighted = ol.get_option_index(target)
        self._render_tabs()
        self.refresh_bindings()

    def _rebuild_directions(self, tab_switched: bool = False) -> None:
        """The Directions tab's rows (t2335_5): two lines per direction in the
        store's order, an empty state when there is none, then the "N items in
        no direction" line. The highlight is kept by row id, else at its
        position; a tab switch starts at the first selectable row. Row ids
        never start with ``c``, so no item action ever sees one."""
        ol = self._list()
        prev = self._selected_row_id()
        prev_ids = [ol.get_option_at_index(i).id for i in range(ol.option_count)]
        prev_pos = prev_ids.index(prev) if prev in prev_ids else None
        now = model.resolve_now()
        options, revs, labels = [], {}, {}
        rank_w = dirs.rank_width(self._dir_views)
        for view in self._dir_views:
            label = dirs.direction_row_text(view, now, rank_w)
            oid = f"dir:{view.slug}"
            options.append(Option(_row(label), id=oid))
            revs[view.slug] = view.rev
            labels[oid] = label
        if not self._dir_views:
            options.append(Option(Text(
                f"No directions yet — press {self.key_for('request_directions')} to ask "
                "the agent to propose them (>d).", style="dim"),
                id="dirnone", disabled=True))
        n = len(self._unassigned)
        options.append(Option(Text(dirs.unassigned_text(n), style="" if n else "dim"),
                              id="unassigned", disabled=not n))
        self._main().query_one("#st-columns", Static).update(
            _text(dirs.direction_header_text(rank_w)))
        ol.clear_options()
        ol.add_options(options)
        self._order, self._row_labels = [], {}
        self._dir_revs, self._dir_labels = revs, labels
        ids = [o.id for o in options]
        selectable = [o.id for o in options if not o.disabled]
        target = None
        if not tab_switched and prev in selectable:
            target = prev
        elif selectable:
            if tab_switched or prev_pos is None:
                target = selectable[0]
            else:
                after = [i for i in ids[min(prev_pos, len(ids) - 1):] if i in selectable]
                target = after[0] if after else selectable[-1]
        if target is not None:
            ol.highlighted = ol.get_option_index(target)
        self._render_tabs()
        self.refresh_bindings()

    # the Frozen tab ----------------------------------------------------------

    def _rebuild_frozen(self, tab_switched: bool = False) -> None:
        """The Frozen tab's rows: two or three lines per agent, or one line saying why
        there is none. Only what changed is redrawn, so a rescan moves neither
        the highlight nor the scroll position. The highlight is kept by record
        id, else it goes to the row now nearest. Row ids start with ``frz:``,
        so no item action ever sees one."""
        source_on = self._frozen_status is not None
        scanned = self._agents is not None
        agents = self._agents or {}
        shown = frozen.find(agents, self._find_agent)
        self._frozen_drawn = self._frozen_draw_state()
        keys = {action: self.key_for(action)
                for action in {frozen.NEXT_ACTIONS.get(s.next.code) for s in shown} if action}
        rows = [(frozen.ROW_PREFIX + s.record.id, self._frozen_row_text(s, keys), True)
                for s in shown]
        if not rows:
            text = (frozen.empty_text(scanned, self._agents_problem, self._find_agent,
                                      self._app_key("clear_label_filter", "F"))
                    if source_on else "Frozen agents are not checked here.")
            rows = [("frznone", text, False)]
        self._main().query_one("#st-columns", Static).update(_text(frozen.column_text(
            len(agents) if scanned else self._agent_count, len(shown), self._find_agent,
            source_on and not self.frozen_fresh(), self._agents_problem)))
        ol = self._list()
        # The rows really in the list: another tab may have drawn it since.
        drawn = [ol.get_option_at_index(i).id for i in range(ol.option_count)]
        old, self._frozen_rows = self._frozen_rows, rows
        ids = [r[0] for r in rows]
        if drawn == ids and [r[0] for r in old] == ids and not tab_switched:
            for was, row in zip(old, rows):
                if was != row:
                    ol.replace_option_prompt(row[0], _row(row[1]))
        else:
            prev = self._selected_row_id()
            prev_pos = drawn.index(prev) if prev in drawn else 0
            ol.clear_options()
            ol.add_options([Option(Text(text, style="" if ok else "dim"), id=rid,
                                   disabled=not ok) for rid, text, ok in rows])
            self._order, self._row_labels = [], {}
            if rows[0][2]:
                if prev in ids and not tab_switched:
                    ol.highlighted = ids.index(prev)
                else:
                    ol.highlighted = 0 if tab_switched else min(prev_pos, len(ids) - 1)
        want = frozen.ROW_PREFIX + self._frozen_select
        if self._frozen_select and want in ids:
            ol.highlighted = ids.index(want)
            self._frozen_select = ""
        elif self._agents_seq >= self._frozen_select_seq:
            self._frozen_select = ""        # a scan since the request has no such agent

    def _frozen_draw_state(self) -> tuple:
        """All that the rows depend on besides the search: while it is the same,
        moving the highlight redraws none of them."""
        return (self._agents_seq, self.frozen_fresh(), self.request_available(),
                self._request_inflight, bool(self.harvest_progress), self._dropping)

    def _frozen_row_text(self, status, keys: dict) -> str:
        """One agent's row; its key hint speaks for ITS next action. ``keys``:
        the effective key of each action the drawn rows recommend."""
        suffix, _why = self.frozen_next_availability(status)
        action = frozen.NEXT_ACTIONS.get(status.next.code)
        key = keys.get(action, "")
        return frozen.agent_row(status, frozen.key_hint(key, suffix),
                                self.frozen_task_text(status.record.id))

    def frozen_task_text(self, record_id: str) -> str:
        """What the agent's task is, or "" when it has none (or is not listed)."""
        return self._agent_tasks.get(record_id, "")

    def _frozen_view_active(self) -> bool:
        """Is a frozen view in front of the user?"""
        top = self._top_screen()
        return (isinstance(top, FrozenAgentScreen)
                or (isinstance(top, _SitrepScreen) and self._on_frozen_tab()))

    def _frozen_context(self) -> "tuple | None":
        """``(the status as drawn, the row the keys act from)``: the open
        agent's highlighted row, or the tab's selected agent and its next
        action. None when no agent is in view."""
        top = self._top_screen()
        if isinstance(top, FrozenAgentScreen):
            return (top.status, top.highlighted_row()) if top.status is not None else None
        if isinstance(top, _SitrepScreen) and self._on_frozen_tab():
            oid = self._selected_row_id() or ""
            if oid.startswith(frozen.ROW_PREFIX):
                status = (self._agents or {}).get(oid[len(frozen.ROW_PREFIX):])
                return (status, frozen.NEXT_ROW) if status is not None else None
        return None

    def frozen_status_of(self, record_id: str):
        """What the last scan says about an agent; None while that is not known
        (no scan yet, or it is missing from one that is too old to say so)."""
        got = (self._agents or {}).get(record_id)
        if got is not None or not self.frozen_fresh():
            return got
        top = self._top_screen()
        known = getattr(top, "status", None)
        record = (known.record if known is not None
                  else frozen.fp.RecordInfo(record_id))
        return frozen.fp.unknown_status(record, self._agents_problem or "record_gone")

    def item_titles(self) -> dict:
        items = self.store.items.values() if self.store is not None else ()
        return {it.cid: it.title for it in items}

    def _draw_frozen_view(self) -> None:
        """Draw the last scan in the frozen view in front of the user."""
        top = self._top_screen()
        if isinstance(top, FrozenAgentScreen):
            top.set_status(self.frozen_status_of(top.frozen_record_id))
        elif isinstance(top, _SitrepScreen) and self._on_frozen_tab():
            self._rebuild_frozen()

    def frozen_view_resumed(self) -> None:
        """A screen came to the front (Textual also says so when it is first
        shown). In a frozen view everything may have changed meanwhile: check
        again before any action is offered."""
        if self._frozen_view_active():
            if not self._frozen_facts_moved():
                self._draw_frozen_view()
        self.refresh_bindings()

    def open_frozen_agent(self, record_id: str) -> None:
        self.push_screen(FrozenAgentScreen(record_id))

    def show_frozen_agent(self, record_id: "str | None" = None,
                          open_details: bool = False) -> bool:
        """Show the Frozen tab, with ``record_id`` highlighted and, when asked,
        its details open. For callers outside this TUI's own keys: it acts only
        while the main screen is in front (True), so it never takes the user
        out of a dialog or details (False)."""
        if not isinstance(self._top_screen(), _SitrepScreen):
            return False
        if record_id:
            self._find_agent = ""
            self._frozen_select = record_id
            self._frozen_select_seq = self._agent_scan_seq + 1
        self._select_tab("frozen")
        if record_id and open_details:
            self.open_frozen_agent(record_id)
        return True

    def refresh_bindings(self) -> None:
        self._sync_frozen_labels()
        super().refresh_bindings()

    def _sync_frozen_labels(self) -> None:
        """Bring every label that depends on the frozen view up to date: the
        key labels carry why a key cannot run now, the Next row and the tab's
        rows likewise. Everywhere else the keys have their plain labels."""
        top = self._top_screen()
        if top is None or not self.is_running:
            return
        on_tab = isinstance(top, _SitrepScreen) and self._on_frozen_tab()
        for action, label in (_FIND_LABELS if on_tab else _FILTER_LABELS).items():
            self._write_binding_label(action, label)
        in_view = self._frozen_context()
        for action, label in _FROZEN_KEY_LABELS.items():
            suffix = self.frozen_availability(action, *in_view)[0] if in_view else ""
            self._write_binding_label(action, f"{label} ({suffix})" if suffix else label)
        if in_view is None or not top.is_mounted:
            return
        if not on_tab:
            top.sync_rows()
        elif self._frozen_drawn != self._frozen_draw_state():
            self._rebuild_frozen()

    def _render_tabs(self) -> None:
        """Redraw the tab strip: each tab's open count (the label filter NOT
        applied) and the active one; the Directions tab counts directions and
        carries ``!`` while one is not current. The Frozen tab counts agents
        and carries ``!`` while one is not finished, or they cannot be listed.
        A store that never parsed counts 0."""
        counts = model.tab_counts(self.store, self._checks)
        flags = {model.DIRECTIONS_KIND: dirs.needs_attention(self._dir_views),
                 model.FROZEN_KIND: (not self._agent_count_ok or frozen.needs_attention(
                     self._agents or {}, self._agents_problem))}
        counts["frozen"] = self._agent_count
        self._main().query_one("#st-tabs", ItemTabStrip).set_tabs(
            [(t.id, t.label, t.short, t.mark, counts.get(t.id, 0), t.id == self._tab,
              "!" if flags.get(t.kind) else "")
             for t in model.LIST_TABS])

    def _refresh_ages(self) -> None:
        """The files did not change but the clock did: relabel only the rows
        whose age text changed (no reparse, no rebuild, highlight kept), and let
        any open details screen re-render its age line."""
        if self.store is None:
            return
        now = model.resolve_now()
        ol = self._list()
        if self._on_directions_tab():
            rank_w = dirs.rank_width(self._dir_views)
            for view in self._dir_views:
                oid = f"dir:{view.slug}"
                label = dirs.direction_row_text(view, now, rank_w)
                if oid in self._dir_labels and label != self._dir_labels[oid]:
                    ol.replace_option_prompt(oid, _row(label))
                    self._dir_labels[oid] = label
        for cid in self._order:
            item = self.store.items.get(int(cid[1:]))
            if item is None:
                continue
            label = model.row_text(item, now, self._cid_w, self._checks.get(item.num),
                                   self._metas.get(item.num))
            if label != self._row_labels.get(cid):
                ol.replace_option_prompt(cid, _row(label))
                self._row_labels[cid] = label
        for screen in self.screen_stack:
            hook = getattr(screen, "refresh_ages", None)
            if callable(hook):
                hook(now)

    # navigation ------------------------------------------------------------

    def open_item(self, num: int) -> None:
        """Item ids are never reused, not even across a restore (the writer's
        rule), so resolving one against the current store is identity-safe."""
        if self.store is None or num not in self.store.items:
            self.notify(f"c{num} is not in the store", severity="warning", markup=False)
            return
        item = self.store.items[num]
        task_id = model.task_ref_id(item)
        self.push_screen(ItemDetailScreen(self.store, self.qa, num, self.root,
                                          self.store_dir, self._checks.get(num),
                                          self.action_keys(),
                                          # Read fresh: the task file may have
                                          # changed since the list was built.
                                          model.task_meta(self.root, task_id),
                                          trails=(self.trails_for(task_id)
                                                  if task_id else None),
                                          # t2350: the screen requests its own
                                          # scan on activation; nothing here.
                                          frozen_wanted=(self._frozen_scan is not None
                                                         and self._item_action_ok(
                                                             "request_frozen_review", item))))
        if task_id:
            # The details show the last scan; a fresh one updates them.
            self._kick_trails_scan()

    def open_qa_entry(self, entry: st.QaEntry) -> None:
        """Open the entry the user SELECTED -- the object from the listing
        screen's snapshot. Q&A entries have no id and a restore + append reuses
        positions, so a position is never re-resolved against the current log;
        whether the entry is still there is reported (exact field equality)."""
        current = self.qa.entries if self.qa is not None else []
        self.push_screen(QaEntryScreen(entry, self.store,
                                       in_current_log=entry in current))

    def open_direction(self, slug: str) -> None:
        """A direction's details, from the CURRENT store (t2335_5)."""
        view = dirs.find_view(self._dir_views, slug) if self.store is not None else None
        if view is None:
            self.notify(f"{slug} is no longer a direction", severity="warning",
                        markup=False)
            return
        self.push_screen(DirectionDetailScreen(view, self.store, self.action_keys()))

    def _open_row(self, oid: str) -> None:
        """Open the main-list row ``oid``: an item, a direction, or the "in no
        direction" line (the All tab, filtered to those items)."""
        if oid.startswith("dir:"):
            self.open_direction(oid[len("dir:"):])
        elif oid.startswith(frozen.ROW_PREFIX):
            self.open_frozen_agent(oid[len(frozen.ROW_PREFIX):])
        elif oid == "unassigned":
            self._tab = model.LIST_TABS[0].id
            self._unassigned_only = True
            self._render_situation()
            self._rebuild_list(tab_switched=True)
            self._render_header()
        elif oid.startswith("c"):
            self.open_item(int(oid[1:]))

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id != "st-list":
            return
        event.stop()
        self._open_row(event.option.id or "")

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        # A rebuild right before exit posts this after the screen stack emptied.
        if event.option_list.id == "st-list" and self._top_screen() is not None:
            self.refresh_bindings()

    def _top_screen(self) -> "Screen | None":
        """The active screen, or None while the stack is empty (startup /
        shutdown: `refresh_bindings` can still run then)."""
        try:
            return self.screen
        except ScreenStackError:
            return None

    def check_action(self, action: str, parameters: tuple) -> "bool | None":
        top = self._top_screen()
        if top is None:
            return False
        if action in _MAIN_ACTIONS and not isinstance(top, _SitrepScreen):
            return False
        if action == "open_item":
            oid = self._selected_row_id() if isinstance(top, _SitrepScreen) else None
            if not oid or not (oid.startswith(("c", "dir:", frozen.ROW_PREFIX))
                               or oid == "unassigned"):
                return False
        if (action in _ITEM_VIEW_ACTIONS and isinstance(top, _SitrepScreen)
                and self._on_directions_tab()):
            # The Directions tab lists no items: these do nothing there.
            return False
        if (action in _LIST_VIEW_ACTIONS and isinstance(top, _SitrepScreen)
                and self._on_frozen_tab()):
            return False
        if action in actions.FROZEN_VIEW_ACTIONS and self._frozen_context() is not None:
            # Live even when it cannot run: a disabled key could not say why.
            # Its label already does (`_sync_frozen_labels`).
            return True
        if action == frozen.DROP:
            return False                # nothing but a frozen agent to drop
        if action in actions.REQUEST_ACTIONS:
            # t2211_4: only where an item or the store is in view, only while
            # the agent runs, only for an item the request fits; disabled while
            # one is being delivered. The action re-checks all of it.
            if not isinstance(top, (_SitrepScreen, ItemDetailScreen,
                                    DirectionDetailScreen)):
                return False
            if not self.request_available():
                return False
            if action in actions.FROZEN_ACTIONS:
                # t2416_3: only on an item's details that show a frozen
                # source, with a verifier to re-prove it before typing.
                if not (isinstance(top, ItemDetailScreen) and top.frozen_sources
                        and self._frozen_verify is not None
                        and self._item_action_ok(action, self._current_action_item())):
                    return False
                return None if self._request_inflight else True
            if (action in actions.ITEM_ACTIONS
                    and not self._item_action_ok(action, self._current_action_item())):
                return False
            if action in actions.DIRECTION_ACTIONS and (
                    self._direction_in_view() is None
                    or self.store is None or self.todo_error):
                return False
            return None if self._request_inflight else True
        if action == "open_in_trails":
            # t2335_5: on a direction, `z` shows its tasks in its trail; one
            # with no trail says so when pressed.
            target = self._direction_in_view()
            if target is not None:
                return bool(target[0]) and self.store is not None and not self.todo_error
        if action in actions.ITEM_ACTIONS:
            if not isinstance(top, (_SitrepScreen, ItemDetailScreen)):
                return False
            return self._item_action_ok(action, self._current_action_item())
        if action in actions.LIST_OR_DETAIL_ACTIONS:
            if not isinstance(top, (_SitrepScreen, ItemDetailScreen)):
                return False
            if self.harvest_progress:
                return None                  # shown, disabled while a run is in flight
        if action == "restore_store" and not (self.todo_error or self.qa_error):
            return False
        if action == "respawn_agent" and self.agent_state != "absent":
            return False
        if action == "filter_labels" and not self._can_filter():
            return False
        if action == "clear_label_filter" and not self._any_filter():
            return False
        return super().check_action(action, parameters)

    def action_open_item(self) -> None:
        oid = self._selected_row_id()
        if oid is not None and isinstance(self.screen, _SitrepScreen):
            self._open_row(oid)

    def action_toggle_closed(self) -> None:
        """Show / hide the Recently done and Dismissed groups. A view toggle --
        nothing in the store changes. The footer label and the header say which
        state is on, and showing jumps to the first closed item (t2211_9)."""
        self._show_closed = not self._show_closed
        self._set_binding_label("toggle_closed", _CLOSED_LABELS[self._show_closed])
        self._rebuild_list(focus_closed=self._show_closed)
        self._render_header()

    def _set_binding_label(self, action: str, text: str) -> None:
        self._write_binding_label(action, text)
        self.refresh_bindings()

    def _write_binding_label(self, action: str, text: str) -> None:
        """Give ``action``'s binding a new footer label in the LIVE keymap.

        Matched by action, so a remapped key keeps working. Every touched key
        gets a NEW list: ``BindingsMap.copy()`` is shallow, so the per-key list
        here may be the class-level ``_merged_bindings`` one, and changing it in
        place would leak the label into every later instance (t2014)."""
        live = getattr(self, "_bindings", None)
        if live is None:
            return
        mapping = live.key_to_bindings
        for key, bucket in list(mapping.items()):
            if any(getattr(b, "action", None) == action and b.description != text
                   for b in bucket):
                mapping[key] = [dataclasses.replace(b, description=text)
                                if getattr(b, "action", None) == action else b
                                for b in bucket]

    # the item-type tabs (t2334) -----------------------------------------------

    def _select_tab(self, tab_id: str) -> None:
        """Show ``tab_id``'s items. Main screen only (a click cannot reach the
        strip under a pushed screen, but the actions re-check)."""
        if not isinstance(self.screen, _SitrepScreen):
            return
        self._tab = model.tab_by_id(tab_id).id
        # The "in no direction" view belongs to the All tab it opened.
        self._unassigned_only = False
        self._render_situation()
        self._rebuild_list(tab_switched=True)
        self._render_header()
        self._frozen_facts_moved()

    def _step_tab(self, step: int) -> None:
        ids = [t.id for t in model.LIST_TABS]
        idx = ids.index(self._tab) if self._tab in ids else 0
        self._select_tab(ids[(idx + step) % len(ids)])

    def action_next_tab(self) -> None:
        self._step_tab(1)

    def action_prev_tab(self) -> None:
        self._step_tab(-1)

    def on_item_tab_strip_selected(self, event: ItemTabStrip.Selected) -> None:
        event.stop()
        self._select_tab(event.tab_id)

    # the label filter (t2211_9) ------------------------------------------------

    def _can_filter(self) -> bool:
        if self._on_frozen_tab():
            return self._frozen_status is not None
        return bool(self._label_filter) or bool(model.label_counts(self.store, self._metas))

    def _any_filter(self) -> bool:
        if self._on_frozen_tab():
            return bool(self._find_agent)
        return bool(self._label_filter) or self._unassigned_only

    def action_filter_labels(self) -> None:
        if not isinstance(self.screen, _SitrepScreen) or not self._can_filter():
            return
        if self._on_frozen_tab():
            self.push_screen(actions.FindAgentDialog(self._find_agent), self._apply_find)
            return
        self.push_screen(actions.LabelFilterDialog(
            model.label_counts(self.store, self._metas), self._label_filter),
            self._apply_label_filter)

    def _apply_label_filter(self, chosen: "list | None") -> None:
        if chosen is None:
            return
        self._label_filter = frozenset(chosen)
        self._rebuild_list()
        self._render_header()

    def _apply_find(self, query: "str | None") -> None:
        if query is None:
            return
        self._find_agent = query
        self._rebuild_list()

    def action_clear_label_filter(self) -> None:
        """Clear every list filter: the label filter and the "in no
        direction" view (t2335_5). On the Frozen tab, clear its search."""
        if not self._any_filter():
            return
        if self._on_frozen_tab():
            self._apply_find("")
            return
        self._unassigned_only = False
        self._apply_label_filter([])

    def action_toggle_situation(self) -> None:
        self._show_situation = not self._show_situation
        self._render_situation()

    def action_qa_log(self) -> None:
        self.push_screen(QaLogScreen(self.qa, self.qa_error))


def main(argv: "list | None" = None) -> int:
    ap = argparse.ArgumentParser(
        prog="ait sitrep tui", allow_abbrev=False,
        description="The repository's sitrep store: grouped items, details and the "
                    "Q&A log, plus harvest + refresh (also at startup), dismiss and "
                    "restore through the store writer, agent respawn and pick / board "
                    "launches.")
    ap.add_argument("--root", default=".", type=sitrep_cli.root_arg,
                    help="project root (a linked aiwork/ worktree maps to the "
                         "main worktree)")
    args = ap.parse_args(argv)
    try:
        root, _ = sh.canonical_root(os.path.abspath(args.root))
    except sh.HarvestFailure as e:
        print(f"ROOT_FAILED:{e}", file=sys.stderr)
        return 1
    # Project-relative config reads (shortcut overrides, tmux defaults).
    os.chdir(root)
    probe, own_session, deliver = _tmux_seams(root, os.environ.get("TMUX_PANE", ""),
                                              os.environ.get("TMUX", ""))
    SitrepTuiApp(root, os.path.join(root, sh.STORE_NAME), roles_probe=probe,
                 own_session=own_session, startup_harvest=True,
                 trails_scan=trails_model.scan_membership, deliver=deliver,
                 frozen_scan=frozen_sitrep.FrozenSourceIndex().scan,
                 frozen_verify=frozen_sitrep.verify_source,
                 frozen_status=frozen.StatusSource()).run()
    return 0


def _tmux_seams(root: str, pane: str, tmux_env: str) -> tuple:
    """``(roles_probe, own_session, deliver)`` for a TUI running in a pane of
    the gateway tmux server, else ``(None, None, None)`` (agent status
    "unknown", no respawn key, no request keys). ``$TMUX_PANE`` / ``$TMUX`` are
    read in ``main`` only, so a test App never probes the terminal running the
    suite. One gateway serves the probe and the deliveries; it holds no pane."""
    import agent_launch_utils as alu
    if not pane or not alu.pane_on_gateway_server(pane, tmux_env):
        return None, None, None

    gateway = []

    def _gw():
        from sitrep_tui.sitrep_tui_requests import TmuxGateway
        if not gateway:                      # built once, on first use
            gateway.append(TmuxGateway())
        return gateway[0]

    def probe():
        from monitor import monitor_core
        return monitor_core.find_sitrep_roles(_gw(), root)

    async def deliver(line: str, precheck=None, enter_check=None):
        from monitor import agent_request_delivery
        return await agent_request_delivery.deliver_sitrep_request(
            _gw(), root, line, precheck=precheck, enter_check=enter_check)

    return probe, (lambda: alu.pane_session(pane)), deliver


if __name__ == "__main__":
    sys.exit(main())
