"""Alias of `lib/ansi_strip.py` — the ANSI stripper moved down into `lib/`, the
shared base layer, so lib modules can use it without reaching up into this TUI
package.

Existing importers — `from .ansi_utils import strip_ansi` in monitor_core /
review_loop / concern_parser, `monitor.ansi_utils` in monitor_shared and the
frozen-agent TUI, flat `ansi_utils` in tests — get the lib module object itself:
this module replaces its own `sys.modules` entry. Edit `lib/ansi_strip.py`,
never this file.
"""
import os
import sys

_LIB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)
import ansi_strip as _impl  # noqa: E402

sys.modules[__name__] = _impl
