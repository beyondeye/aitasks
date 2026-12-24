"""Publishes this minimonitor's auto-recheck loop state on the shadow pane.

The value is a tmux pane option (``monitor_core.SHADOW_LOOP_OPTION``) every
producer already lists, so all minimonitors can show the loop. The option is a
display copy: ``ReviewLoopController`` stays the only authority.

A write is an ``if-shell`` guarded on the shadow's binding, and ``if-shell``
answers 0 whether or not its branch ran. The publisher therefore trusts only what
it reads back from the pane, and keeps comparing the producer's published state
with the one it wants.

When two live minimonitors have a loop on one shadow, the last real state change
is shown. Only a real change may replace a live foreign value; a retry or repair
never does, so the two cannot overwrite each other in turns.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from typing import NamedTuple

from monitor.monitor_core import (
    clear_shadow_loop_state_async,
    read_shadow_loop_state_async,
    write_shadow_loop_state_async,
)
from monitor.shadow_status import (
    format_loop_state,
    live_loop_value,
    own_loop_owner,
    parse_loop_state,
)

#: Consecutive ticks the producer must disagree before the pane is re-read. One
#: is normal: the published state can be a tick older than our write.
MISMATCH_TICKS = 2
CLOSE_TIMEOUT = 1.0

UNCONFIRMED = "unconfirmed"
CONFIRMED = "confirmed"
#: Another live minimonitor's state is on the pane; ours waits for it to go.
YIELDED = "yielded"


class LoopTarget(NamedTuple):
    shadow: str
    followed: str
    status: str


class LoopStatePublisher:
    """``monitor`` is a getter (the app may replace its monitor); ``spawn`` runs
    a coroutine in the background and may refuse by raising."""

    def __init__(self, monitor: Callable, spawn: Callable, owner: str = "") -> None:
        self._monitor = monitor
        self._spawn = spawn
        self.owner = owner or own_loop_owner()
        self.state = UNCONFIRMED
        self._want: LoopTarget | None = None
        self._transition = False
        #: Panes that may carry our value, recorded BEFORE each write.
        self._held: set[str] = set()
        self._mismatches = 0
        self._work = False
        self._lock = asyncio.Lock()
        self._closed = False

    def want(self, target: "LoopTarget | None") -> None:
        """Set the state to publish (``None``: none). Costs nothing when it is
        unchanged."""
        if self._closed or target == self._want:
            return
        self._want = target
        self._transition = target is not None
        self.state = UNCONFIRMED
        self._mismatches = 0
        self._kick()

    def tick(self, observed: "str | None") -> None:
        """Once per refresh: retry what is unconfirmed, and notice a published
        state that disagrees. ``observed`` is the producer's ``shadow_loop`` for
        the wanted shadow; ``None`` (unknown) is no evidence."""
        if self._closed:
            return
        want = self._want
        if want is not None and self.state != UNCONFIRMED:
            if observed is None:
                pass
            elif observed == want.status:
                self._mismatches = 0
            else:
                self._mismatches += 1
                if self._mismatches >= MISMATCH_TICKS:
                    self._mismatches = 0
                    self.state = UNCONFIRMED
        if self._pending():
            self._kick()

    def _pending(self) -> bool:
        want = self._want
        others = self._held - ({want.shadow} if want is not None else set())
        return bool(others) or (want is not None and self.state == UNCONFIRMED)

    def _kick(self) -> None:
        self._work = True
        coro = self._flush()
        try:
            self._spawn(coro)
        except Exception:
            coro.close()    # no running app; the next tick tries again

    async def _flush(self) -> None:
        async with self._lock:
            while self._work:
                self._work = False
                want = self._want
                keep = want.shadow if want is not None else ""
                for pane in [p for p in self._held if p != keep]:
                    await self._clear(pane)
                if want is not None and self.state == UNCONFIRMED:
                    await self._publish(want)

    async def _clear(self, pane: str) -> None:
        monitor = self._monitor()
        await clear_shadow_loop_state_async(monitor, pane, self.owner)
        seen = await read_shadow_loop_state_async(monitor, pane)
        if seen is None:
            return          # unreadable: still held, retried next tick
        parsed = parse_loop_state(seen.value)
        if seen.vanished or parsed is None or parsed.owner != self.owner:
            self._held.discard(pane)

    async def _publish(self, want: LoopTarget) -> None:
        monitor = self._monitor()
        value = format_loop_state(want.status, want.followed, self.owner)
        replacing = None
        if self._transition:
            self._transition = False
        else:
            seen = await read_shadow_loop_state_async(monitor, want.shadow)
            if self._settled(want, value, seen):
                return
            if seen is None or seen.vanished or seen.bound_to != want.followed:
                return      # nothing can land now; retried next tick
            replacing = seen.value
        self._held.add(want.shadow)
        await write_shadow_loop_state_async(
            monitor, want.shadow, want.followed, value, replacing=replacing)
        self._settled(
            want, value, await read_shadow_loop_state_async(monitor, want.shadow))

    def _settled(self, want: LoopTarget, value: str, seen) -> bool:
        """Record what a read-back proves. True when there is nothing to write."""
        if want != self._want:
            return True     # superseded while awaiting; the next pass publishes
        if seen is None or seen.vanished:
            return False
        if seen.value == value:
            self._held.add(want.shadow)
            self.state = CONFIRMED
            return True
        other = live_loop_value(seen.value, seen.bound_to)
        if other is not None and other.owner != self.owner:
            self.state = YIELDED
            return True
        return False

    async def close(self) -> None:
        """Remove our value, bounded. If it cannot be removed, the producer drops
        it as soon as this process is gone."""
        self._closed = True
        self._want = None
        self._work = True
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self._flush(), CLOSE_TIMEOUT)
