"""The monitor/ alias shims hand back the lib/ module object itself.

`lib/agent_prompt_patterns.py` and `lib/ansi_strip.py` are the real modules;
`monitor/prompt_patterns.py` and `monitor/ansi_utils.py` replace their own
`sys.modules` entry with them. If an alias ever became a copy or an
`import *` re-export instead, the importers would get two module objects. A
pattern edited, or monkeypatched, through one would then silently miss the
other, and the private names would disappear (`import *` skips them).

Every check runs in a FRESH interpreter, so `sys.modules` starts empty and the
import form under test is the first to load the module. Inside one process, the
first import would decide what every later one sees.

A negative control proves the identity checks can fail. It uses a copy of the
shim with its `sys.modules` line removed, which must yield a different object.

Run:
  python3 tests/test_monitor_lib_alias_shims.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / ".aitask-scripts"
LIB = SCRIPTS / "lib"
MONITOR = SCRIPTS / "monitor"


def _run(code: str, *path_entries: Path) -> str:
    """Run CODE in a fresh interpreter with PATH_ENTRIES prepended; return stdout."""
    prelude = "import sys\n" + "".join(
        f"sys.path.insert(0, {str(p)!r})\n" for p in reversed(path_entries))
    proc = subprocess.run(
        [sys.executable, "-c", prelude + textwrap.dedent(code)],
        capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"subprocess failed ({proc.returncode}):\n{proc.stderr}")
    return proc.stdout.strip()


class PromptPatternsAlias(unittest.TestCase):
    def test_package_form_is_the_lib_module(self):
        out = _run("""
            import monitor.prompt_patterns as alias
            import agent_prompt_patterns as real
            print(alias is real, sys.modules["monitor.prompt_patterns"] is real)
        """, SCRIPTS, LIB)
        self.assertEqual(out, "True True")

    def test_flat_form_is_the_lib_module(self):
        # Tests put only monitor/ on sys.path; the shim must find lib/ itself.
        out = _run("""
            import prompt_patterns as alias
            import agent_prompt_patterns as real
            print(alias is real, alias.__name__)
        """, MONITOR)
        self.assertEqual(out, "True agent_prompt_patterns")

    def test_monitor_core_relative_import_shares_the_object(self):
        out = _run("""
            import monitor.monitor_core as mc
            import agent_prompt_patterns as real
            print(mc.all_patterns is real.all_patterns,
                  mc.PromptPattern is real.PromptPattern)
        """, SCRIPTS, LIB)
        self.assertEqual(out, "True True")

    def test_private_names_reach_through(self):
        # test_review_loop.py reads pp._CLAUDE_PROCEED_HEADER through the alias.
        out = _run("""
            import prompt_patterns as alias
            import agent_prompt_patterns as real
            print(alias._CLAUDE_PROCEED_HEADER is real._CLAUDE_PROCEED_HEADER)
        """, MONITOR)
        self.assertEqual(out, "True")


class AnsiUtilsAlias(unittest.TestCase):
    def test_package_form_is_the_lib_module(self):
        out = _run("""
            import monitor.ansi_utils as alias
            import ansi_strip as real
            print(alias is real, alias.strip_ansi is real.strip_ansi)
        """, SCRIPTS, LIB)
        self.assertEqual(out, "True True")

    def test_flat_form_is_the_lib_module(self):
        out = _run("""
            import ansi_utils as alias
            import ansi_strip as real
            print(alias is real, alias.ANSI_OSC_RE is real.ANSI_OSC_RE)
        """, MONITOR)
        self.assertEqual(out, "True True")

    def test_monitor_core_relative_import_shares_the_function(self):
        out = _run("""
            import monitor.monitor_core as mc
            import ansi_strip as real
            print(mc.strip_ansi is real.strip_ansi)
        """, SCRIPTS, LIB)
        self.assertEqual(out, "True")


class NegativeControl(unittest.TestCase):
    """Without its sys.modules line, a shim yields a second module object."""

    def test_shim_without_alias_line_breaks_identity(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            fake_scripts = tmp / "scripts"
            (fake_scripts / "monitor").mkdir(parents=True)
            (fake_scripts / "lib").mkdir()
            # Only what the registry imports: itself and its one lib sibling.
            for name in ("agent_prompt_patterns.py", "agent_keys.py"):
                shutil.copy2(LIB / name, fake_scripts / "lib" / name)
            shim = (MONITOR / "prompt_patterns.py").read_text(encoding="utf-8")
            alias_line = "sys.modules[__name__] = _impl\n"
            self.assertEqual(shim.count(alias_line), 1,
                             "the real shim no longer has its alias line")
            (fake_scripts / "monitor" / "prompt_patterns.py").write_text(
                shim.replace(alias_line, "from agent_prompt_patterns import *  # noqa\n"),
                encoding="utf-8")
            out = _run("""
                import prompt_patterns as alias
                import agent_prompt_patterns as real
                print(alias is real, hasattr(alias, "_CLAUDE_PROCEED_HEADER"))
            """, fake_scripts / "monitor")
            self.assertEqual(out, "False False")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
