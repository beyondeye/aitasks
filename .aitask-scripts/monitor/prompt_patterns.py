"""Alias of `lib/agent_prompt_patterns.py` — the prompt-pattern registry moved
down into `lib/`, the shared base layer, so lib modules can use it without
reaching up into this TUI package.

Existing importers — `from .prompt_patterns import …` in monitor_core /
review_loop, `monitor.prompt_patterns` and flat `prompt_patterns` in tests — get
the lib module object itself: this module replaces its own `sys.modules` entry,
so identity, private names and any later attribute reads all go to the one real
module. Edit `lib/agent_prompt_patterns.py`, never this file.
"""
import os
import sys

_LIB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)
import agent_prompt_patterns as _impl  # noqa: E402

sys.modules[__name__] = _impl
