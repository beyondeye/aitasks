"""Measure whether an awaited piece of work keeps the asyncio event loop free.

`heartbeat_lateness(make_work)` schedules a 20 ms heartbeat, awaits
``make_work()`` and returns how late (seconds after the start) the heartbeat
actually fired: about 0.02 s when the work yields the loop, about the stall when
it blocks it. Callers pair a "responsive" assertion with a control whose fake
blocks (``time.sleep``), so the harness is shown to detect a stalled loop.

Shared by `tests/test_frozen_fleet_dialog.py` (the F dialog's batch dispatch)
and `tests/test_pick_frozen_drop.py` (the drop dispatch).
"""
from __future__ import annotations

import asyncio

HEARTBEAT_S = 0.02
#: Time left after the work for a heartbeat that a block held back to fire.
SETTLE_S = 0.05


def heartbeat_lateness(make_work) -> float:
    """When a 20 ms heartbeat scheduled before ``make_work()`` actually fired."""
    async def run() -> float:
        loop = asyncio.get_running_loop()
        start = loop.time()
        fired: list[float] = []
        loop.call_later(HEARTBEAT_S, lambda: fired.append(loop.time() - start))
        await make_work()
        await asyncio.sleep(SETTLE_S)
        return fired[0]

    return asyncio.run(run())
