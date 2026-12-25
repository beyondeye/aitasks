"""Module fixture: a session registry that is never the user's own.

A dialog that shows a frozen agent's processing line reads the session registry
as soon as it is mounted. A test module that mounts one imports both names:

    from scratch_registry import setUpModule, tearDownModule  # noqa: E402,F401

The registry file does not exist, so every record reads as unreadable; a test
that needs records writes its own store and overrides the variable itself.
"""

from __future__ import annotations

import os
import tempfile
from unittest import mock

#: One entry per module that is set up and not yet torn down.
_active: list = []


def setUpModule() -> None:
    tmp = tempfile.TemporaryDirectory()
    env = mock.patch.dict(os.environ, {
        "AITASKS_AGENT_SESSIONS_FILE": os.path.join(tmp.name, "s.json")})
    env.start()
    _active.append((env, tmp))


def tearDownModule() -> None:
    env, tmp = _active.pop()
    env.stop()
    tmp.cleanup()
