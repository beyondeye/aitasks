#!/usr/bin/env python3
"""frozen_sitrep_pass.py - the frozen-agent badge's background pass.

One :class:`FrozenSitrepPass` belongs to one status producer (a
``monitor_core.TmuxMonitor``): the shared status server's, or a TUI's
in-process one while it has no server. The producer KICKS it with the frozen
records of each committed tick and STAMPS its snapshots from
:meth:`FrozenSitrepPass.state_for`. Neither call waits, so a slow ``todo.md``
read or a first capture hash never delays a tick or holds a producer lock: a
finished pass is seen by the next tick.

One pass runs at a time. A kick while one runs records only the newest ids,
and that one queued pass runs when the current one ends. Everything except the
derivation itself (``frozen_sitrep.FrozenSitrepTracker.states``, on a worker
thread) runs on the event loop.

BINDING. ``state_for`` answers only when the verdict was settled against the
very stand-in asked about: ``(record id, pane id, stand-in pid)``. A restore +
re-freeze keeps the record id and replaces the stand-in, so a verdict from an
earlier freeze is withheld until a pass settles against the new one.

PAUSE. While nobody consumes the producer's ticks no pass refreshes the
verdicts, so none may be shown later as if current. :meth:`pause` drops them,
refuses kicks, and moves the epoch, so a pass begun before it cannot publish.
It never cancels: the tracker keeps caches and is not thread-safe, so a second
pass must not start while an abandoned thread still uses it.

Stdlib only; no monitor or Textual import.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import frozen_sitrep  # noqa: E402


class FrozenSitrepPass:
    def __init__(self, tracker=None) -> None:
        #: Built on the worker thread at the first pass, so constructing a
        #: monitor never touches the session store.
        self._tracker = tracker
        #: record id -> FrozenSitrepState. Rebound, never mutated.
        self._results: dict = {}
        self._task: "asyncio.Task | None" = None
        self._pending: "tuple | None" = None
        self._epoch = 0
        self._paused = False
        self._closed = False

    def state_for(self, record_id: str, pane_id: str, pane_pid) -> str:
        """The badge state for this frozen instance, ``""`` for no verdict."""
        st = self._results.get(record_id)
        if st is None or st.instance != (record_id, pane_id, pane_pid):
            return ""
        return st.state

    def kick(self, record_ids) -> None:
        """Start, or queue, a pass over ``record_ids``. Never waits."""
        if self._closed or self._paused:
            return
        ids = tuple(dict.fromkeys(record_ids))
        if self._task is not None and not self._task.done():
            self._pending = ids
            return
        if not ids:
            self._results = {}
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return   # a synchronous caller: no loop to run a pass on
        # The epoch is the kick's, not the task's first turn's: a pause may land
        # in between.
        self._task = loop.create_task(self._run(ids, self._epoch),
                                      name="frozen-sitrep")

    def pause(self) -> None:
        """Drop every verdict and refuse kicks until :meth:`resume`."""
        self._paused = True
        self._epoch += 1
        self._results = {}
        self._pending = None

    def resume(self, record_ids=()) -> None:
        """Accept kicks again, and start with ``record_ids`` when given."""
        self._paused = False
        ids = tuple(record_ids)
        if ids:
            self.kick(ids)

    async def close(self) -> None:
        """Permanent: no pass starts afterwards, whatever is still pending."""
        self._closed = True
        self.pause()
        task = self._task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    def _derive(self, ids: tuple) -> dict:
        if self._tracker is None:
            self._tracker = frozen_sitrep.FrozenSitrepTracker()
        return self._tracker.states(ids)

    async def _run(self, ids: tuple, epoch: int) -> None:
        # No await between the last `_pending` check and the return, so a kick
        # either lands in `_pending` in time or sees this task as done.
        while True:
            results: dict = {}
            if ids and epoch == self._epoch:
                try:
                    got = await asyncio.to_thread(self._derive, ids)
                    results = {rid: got[rid] for rid in ids if rid in got}
                except Exception:  # noqa: BLE001 - no badge, never a stale safe one
                    results = {}
            if epoch == self._epoch:
                self._results = results
            if self._pending is None:
                return
            # A pause clears `_pending`, so what is here is current.
            ids, self._pending = self._pending, None
            epoch = self._epoch
