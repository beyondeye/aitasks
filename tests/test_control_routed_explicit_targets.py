"""Every tmux command routed through the control client names its target (t2051).

The monitor's control client lives in the framework's helper session
(`_ait_control`), not in the project session. A command sent through it that
relies on "the current session" therefore acts on the helper: `display-message
-p '#S'` answers the helper's name, `run-shell` starts in the helper's cwd
(`/`). Two such calls existed when the client moved; both got an explicit `-t`.
This test is that audit made permanent, so the next one cannot slip in quietly.

It walks the AST of every Python file under `.aitask-scripts/` for calls that
hand an argv to the control route, and fails on:

- **untargeted** — an argv written as a list literal (directly, or assigned to a
  local name in the same function) that names no target tmux would parse, and
  is not one of the target-free commands allowlisted below, each with its
  reason. "Names a target" means: the verb's flag grammar is in
  ``VALUE_FLAGS``, no starred expansion sits in flag position, and the **last**
  ``t`` flag (``-t`` alone, or ending/inside a combined word such as
  ``-pt%3``) read before ``--`` and the first operand carries a non-empty
  value. Membership is not enough: ``['send-keys', '--', '-t', p]`` sends the
  key ``-t`` to the current pane, ``display -p -F -t --`` uses ``-t`` as the
  format, and ``-t ''`` resolves like no target at all (all checked on tmux
  3.8, t2442);
- **unreviewed** — an argv built some other way (a helper call, a parameter)
  at a site that is not in the reviewed list. A static scan cannot see inside
  those, so each one is pinned by file, function and expression after a human
  (or agent) looked at what it builds. A new site fails until it is added here.

Self-control: the same scanner is run over synthetic sources and must flag an
untargeted literal and an unreviewed builder, and pass a targeted one.

Run:
  python3 tests/test_control_routed_explicit_targets.py
"""
from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / ".aitask-scripts"

#: Callables that send an argv down the control route, and the position of the
#: argv among their positional arguments.
ROUTED = {
    "tmux_run": 0,
    "tmux_run_async": 0,
    "_tmux_async": 0,
    "request_sync": 0,
    "request_async": 0,
    "run_via_control": 1,          # (backend, args)
    "run_async_via_control": 1,
}
#: The parameter every routed callable names its argv.
ARGV_KEYWORD = "args"

#: `TmuxControlClient.request` — the client's own queries. The bare name is too
#: common to scan for everywhere, so it is scanned only where the client lives.
CLIENT_REQUEST_FILE = "monitor/monitor_core.py"

#: Commands that need no target: ``verb -> (required flag or None, reason)``.
TARGET_FREE = {
    "list-sessions": (None, "server-wide: lists every session"),
    "list-panes": ("-a", "server-wide with -a: lists every pane of every session"),
    "list-clients": (None, "server-wide: lists every client"),
    "delete-buffer": ("-b", "names a paste buffer, which belongs to the server"),
}

#: Server-option forms: ``verb -> the flag word that must come right after the
#: verb``. A server option (`-s`) lives in the server's own table, so the helper
#: session the control client sits in is irrelevant and there is no session to
#: name. Only these exact positions count: tmux stops reading flags at `--` or
#: at the first operand, so a `-s` anywhere later is an option name or a value
#: (``['set-option', '--', '@x', '-s']`` writes ``-s`` to a SESSION option).
#: The minimonitor's shared filter and key-hint mode (t2418, t2432). The same
#: position rule governs `-t` and the `TARGET_FREE` flags (`_flag_letters`).
SERVER_OPTION_FORMS = {
    "set-option": "-s",
    "show-options": "-sqv",
}

#: Flag grammar: ``verb -> the letters of its flags that take a value`` (``t``
#: always does, so it is implied). Taken from the ``[-x value]`` forms in
#: ``tmux list-commands`` (tmux 3.8) for every verb the routed sites use. A verb
#: NOT listed here — an alias such as ``display`` included — gets no flag credit
#: at all: without its grammar the scanner cannot tell a flag from a flag's
#: value (``display -p -F -t --`` uses ``-t`` as the format). Add a verb, with
#: its value letters from ``tmux list-commands``, when a routed site needs it.
#: Residual: a letter wrongly omitted here reads that flag's value as flags.
VALUE_FLAGS = {
    "capture-pane": "bES",
    "delete-buffer": "b",
    "display-message": "cdF",
    "has-session": "",
    "if-shell": "",
    "join-pane": "ls",
    "kill-pane": "f",
    "kill-window": "f",
    "list-clients": "FfO",
    "list-panes": "FfO",
    "list-sessions": "FfO",
    "list-windows": "FfO",
    "new-window": "ceFn",
    "resize-pane": "DLRUxy",
    "run-shell": "cd",
    "select-pane": "T",
    "select-window": "",
    "send-keys": "cN",
    "set-environment": "",
    "set-option": "",
    "show-environment": "",
    "show-options": "F",
}

#: Functions whose target-free commands are deliberate: they ask the control
#: client about the session IT is in. ``(file, function) -> reason``.
SELF_QUERIES = {
    ("monitor/monitor_core.py", "_verify_attach"):
        "post-attach check: where is this client, and is that session's own "
        "marker ours — the helper is the subject, so there is no target to name",
}

#: Reviewed sites whose argv is not a literal: ``(file, function, expression)``.
#: Each was read to confirm what it builds carries a target (or is target-free
#: by the table above). Add a site only after doing the same.
REVIEWED = {
    # The dispatchers themselves: they forward a caller's argv unchanged.
    ("lib/tmux_exec.py", "run_via_control", "args"),
    ("lib/tmux_exec.py", "run_async_via_control", "args"),
    ("monitor/monitor_core.py", "tmux_run", "args"),
    ("monitor/monitor_core.py", "_tmux_async", "args"),
    ("monitor/monitor_core.py", "tmux_run_async", "args"),
    ("monitor/monitor_core.py", "request_sync", "args"),
    ("monitor/monitor_core.py", "request_async", "args"),
    # `list-panes -a` builders (server-wide).
    ("monitor/monitor_core.py", "find_shadow_pane_status", "shadow_query_args()"),
    ("monitor/monitor_core.py", "find_shadow_pane_info_async", "shadow_query_args()"),
    ("monitor/monitor_core.py", "find_scratchpad_pane_status", "scratchpad_query_args()"),
    ("monitor/monitor_core.py", "find_sitrep_roles", "sitrep_query_args()"),
    # `capture-pane ... -t <pane>` builder (`_capture_args`).
    ("monitor/monitor_core.py", "capture_pane",
     "self._capture_args(pane_id, capture_lines, pane.session_name)"),
    ("monitor/monitor_core.py", "capture_pane_async",
     "self._capture_args(pane_id, capture_lines, pane.session_name)"),
    ("monitor/monitor_core.py", "capture_pane_content_async",
     "self._capture_args(pane_id, capture_lines, pane.session_name)"),
    # `set-option -p -t <pane>` builder (`_shadow_phase_stamp_args`).
    ("monitor/monitor_core.py", "refresh_shadow_phase_stamp", "args"),
    ("monitor/monitor_core.py", "refresh_shadow_phase_stamp_async", "args"),
    # The loop state's guarded write and clear: both argvs start
    # `if-shell -F -t <shadow pane>` and their branch names `-t` again.
    ("monitor/monitor_core.py", "_dispatched", "args"),
    # The two calls t2051 gave an explicit target, now behind builders.
    ("monitor/monitor_app.py", "_read_attached_session",
     "self._attached_session_args()"),
    ("monitor/monitor_shared.py", "_run_frozen_detached",
     "self._frozen_detached_args(argv)"),
    # The F dialog's batch (t2462_3): the same `frozen_detached_batch_args`
    # builder, so the same `run-shell -b -t =<session>:` target. Both detached
    # dispatches are sent through the async gateway (`tmux_run_async`); the
    # scanner pins the argv whichever routed callable carries it.
    ("monitor/monitor_shared.py", "_run_frozen_detached_batch",
     "self._frozen_detached_batch_args(argvs)"),
    # The client's own project check is a literal; nothing to pin for it.
}


def _is_str(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


class _Unverifiable(Exception):
    """A starred expansion sits where tmux may still be reading flags."""


def _flag_letters(node: ast.List) -> set[str] | None:
    """The flag letters tmux would credit for this argv, or None when the verb's
    grammar is unknown.

    Walks the elements after the verb the way tmux's argument parser does: flags
    end at ``--``, a bare ``-``, the first operand (a string not starting with
    ``-``) or any computed element in flag position. Letters are read one by one,
    so a combined word (``-pt%3``, ``-as``) counts. A value-taking letter is
    credited only when its value is present and is not the literal ``''`` (tmux
    resolves ``-t ''`` like no target), and its LAST occurrence decides (tmux
    keeps the last ``-t``). Raises ``_Unverifiable`` on a starred expansion in
    flag or value position: it can supply any number of elements, including a
    later ``-t ''``, so no credit — earlier or later — can be trusted.

    Static boundary: a computed element (a name, call or f-string) in flag
    position is read as the first operand, so the walk stops there and earlier
    credit stands. If that element evaluates to a flag at run time, tmux keeps
    reading flags: ``['display-message', '-p', '-t', pane, flag, '', fmt]``
    passes this audit, yet with ``flag == '-t'`` tmux takes the later empty
    target and falls back to the helper session. Real callers put computed
    operands there (``option``, a format), so treating every computed element
    as a possible flag would flag them all; the residual is accepted and is
    the reviewer's to catch.
    """
    elts = node.elts
    if not elts or not _is_str(elts[0]) or elts[0].value not in VALUE_FLAGS:
        return None
    takes_value = set(VALUE_FLAGS[elts[0].value]) | {"t"}
    plain: set[str] = set()
    valued: dict[str, bool] = {}
    i = 1
    while i < len(elts):
        e = elts[i]
        if isinstance(e, ast.Starred):
            raise _Unverifiable
        if not _is_str(e):
            break
        word = e.value
        if word in ("--", "-") or not word.startswith("-"):
            break
        for j, letter in enumerate(word[1:], start=1):
            if letter not in takes_value:
                plain.add(letter)
                continue
            if j < len(word) - 1:                 # value attached: -t%3, -pt%3
                valued[letter] = True
            elif i + 1 < len(elts):               # value is the next element
                value = elts[i + 1]
                if isinstance(value, ast.Starred):
                    raise _Unverifiable
                valued[letter] = not (_is_str(value) and value.value == "")
                i += 1
            else:                                 # no value: tmux rejects it
                valued[letter] = False
            break
        i += 1
    return plain | {letter for letter, ok in valued.items() if ok}


def _literal_problem(node: ast.List) -> str | None:
    """Why this argv literal is untargeted, or None when it is fine."""
    elts = node.elts
    if not elts or not _is_str(elts[0]):
        # The command is the FIRST element; never fall back to a later string.
        return f"command is not a literal string in {ast.unparse(node)}"
    verb = elts[0].value
    try:
        letters = _flag_letters(node)
    except _Unverifiable:
        return f"starred expansion in flag position in {ast.unparse(node)}"
    if letters is None:
        return f"no grammar for {verb!r} in VALUE_FLAGS: {ast.unparse(node)}"
    if "t" in letters:
        return None
    if (verb in SERVER_OPTION_FORMS and len(elts) > 1
            and isinstance(elts[0], ast.Constant) and elts[0].value == verb
            and isinstance(elts[1], ast.Constant)
            and elts[1].value == SERVER_OPTION_FORMS[verb]):
        return None
    if verb in TARGET_FREE:
        flag, _reason = TARGET_FREE[verb]
        if flag is None or flag[1:] in letters:
            return None
    return f"no -t in {ast.unparse(node)}"


class _Scanner(ast.NodeVisitor):
    def __init__(self, rel: str, scan_request: bool):
        self.rel = rel
        self.scan_request = scan_request
        self.stack: list[ast.AST] = []
        self.findings: list[tuple[str, str, int, str]] = []

    def _visit_function(self, node):
        self.stack.append(node)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def _function(self):
        return self.stack[-1] if self.stack else None

    def _local_literals(self, name: str) -> list[ast.List]:
        """List literals assigned to ``name`` in the enclosing function."""
        func = self._function()
        if func is None:
            return []
        found = []
        for node in ast.walk(func):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.List):
                if any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
                    found.append(node.value)
        return found

    def visit_Call(self, node: ast.Call):
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        index = ROUTED.get(name)
        if index is None and name == "request" and self.scan_request:
            index = 0
        if index is not None:
            # The argv may be passed by keyword. Every routed callable names
            # that parameter `args`; a call that passes it neither way is not
            # sending an argv this scanner can see.
            by_keyword = [k.value for k in node.keywords if k.arg == ARGV_KEYWORD]
            if len(node.args) > index:
                self._check(node, node.args[index])
            elif by_keyword:
                self._check(node, by_keyword[0])
        self.generic_visit(node)

    def _check(self, call: ast.Call, argv: ast.AST):
        func = self._function()
        func_name = func.name if func is not None else "<module>"
        literals = [argv] if isinstance(argv, ast.List) else []
        if not literals and isinstance(argv, ast.Name):
            literals = self._local_literals(argv.id)
        if (self.rel, func_name) in SELF_QUERIES:
            return
        if literals:
            for lit in literals:
                problem = _literal_problem(lit)
                if problem:
                    self.findings.append(("untargeted", self.rel, call.lineno,
                                          f"{func_name}: {problem}"))
            return
        site = (self.rel, func_name, ast.unparse(argv))
        if site not in REVIEWED:
            self.findings.append(("unreviewed", self.rel, call.lineno,
                                  f"{func_name}: argv is {site[2]!r}"))


def scan(root: Path) -> list[tuple[str, str, int, str]]:
    findings = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(), filename=str(path))
        scanner = _Scanner(rel, scan_request=(rel == CLIENT_REQUEST_FILE))
        scanner.visit(tree)
        findings += scanner.findings
    return findings


def reviewed_sites_present(root: Path) -> set[tuple[str, str, str]]:
    """The REVIEWED entries that still match a real call site."""
    present = set()
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(), filename=str(path))

        class Collect(_Scanner):
            def _check(inner, call, argv):  # noqa: N805
                func = inner._function()
                name = func.name if func is not None else "<module>"
                present.add((inner.rel, name, ast.unparse(argv)))

        Collect(rel, scan_request=(rel == CLIENT_REQUEST_FILE)).visit(tree)
    return present


class ControlRoutedTargetsTest(unittest.TestCase):

    def test_every_control_routed_command_names_its_target(self):
        findings = scan(SCRIPTS)
        self.assertEqual(
            findings, [],
            "control-routed tmux commands without an explicit target, or built "
            "at a site nobody reviewed:\n" + "\n".join(
                f"  [{kind}] {rel}:{line}  {what}" for kind, rel, line, what in findings))

    def test_reviewed_list_has_no_dead_entries(self):
        # A stale entry would silently pre-approve a future site that happens
        # to reuse the same function name and expression.
        dead = REVIEWED - reviewed_sites_present(SCRIPTS)
        self.assertEqual(dead, set(), f"REVIEWED entries matching no call site: {dead}")

    def test_scan_covers_the_known_sites(self):
        # The scanner must actually be looking at the files that matter.
        present = reviewed_sites_present(SCRIPTS)
        files = {rel for rel, _, _ in present}
        for rel in ("monitor/monitor_core.py", "monitor/monitor_app.py",
                    "monitor/monitor_shared.py", "lib/tmux_exec.py"):
            self.assertIn(rel, files)
        self.assertGreater(len(present), 40)


class ScannerSelfControlTest(unittest.TestCase):
    """The scanner flags what it should, on planted sources."""

    def run_on(self, source: str, rel: str = "planted.py"):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source)
            return [(kind, what) for kind, _, _, what in scan(Path(tmp))]

    def test_untargeted_literal_is_flagged(self):
        found = self.run_on(
            "def f(m):\n    return m.tmux_run(['display-message', '-p', '#S'])\n")
        self.assertEqual([k for k, _ in found], ["untargeted"])
        self.assertIn("display-message", found[0][1])

    def test_untargeted_local_assignment_is_flagged(self):
        found = self.run_on(
            "async def f(m):\n    cmd = ['run-shell', '-b', 'x']\n"
            "    return await m.tmux_run_async(cmd)\n")
        self.assertEqual([k for k, _ in found], ["untargeted"])

    def test_backend_argv_position(self):
        found = self.run_on(
            "def f(t, b):\n    return t.run_via_control(b, ['kill-pane'])\n")
        self.assertEqual([k for k, _ in found], ["untargeted"])

    def test_keyword_argv_is_scanned_like_a_positional_one(self):
        cases = {
            "def f(m):\n    return m.tmux_run(args=['display-message', '-p', '#S'])\n":
                ["untargeted"],
            "def f(m):\n    return m.tmux_run(timeout=2, args=['kill-pane'])\n":
                ["untargeted"],
            # the gateway wrapper: backend positional, argv by keyword
            "def f(t, b):\n    return t.run_via_control(b, args=['kill-pane'])\n":
                ["untargeted"],
            "def f(t, b):\n    return t.run_via_control(backend=b, args=['kill-pane'])\n":
                ["untargeted"],
            "def f(m):\n    return m.request_sync(args=build())\n": ["unreviewed"],
            "def f(m, p):\n    return m.tmux_run(args=['kill-pane', '-t', p])\n": [],
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual([k for k, _ in self.run_on(source)], expected)

    def test_unreviewed_builder_is_flagged(self):
        found = self.run_on("def f(m):\n    return m.tmux_run(build_it())\n")
        self.assertEqual([k for k, _ in found], ["unreviewed"])

    def test_targeted_and_target_free_pass(self):
        found = self.run_on(
            "def f(m, p):\n"
            "    m.tmux_run(['send-keys', '-t', p, '--', 'Enter'])\n"
            "    m.tmux_run(['list-panes', '-a', '-F', '#{pane_id}'])\n"
            "    m.tmux_run(['delete-buffer', '-b', 'x'])\n"
            "    m.request_sync(['list-sessions', '-F', '#S'])\n")
        self.assertEqual(found, [])

    def test_server_options_pass_and_session_options_are_flagged(self):
        found = self.run_on(
            "def f(m, v):\n"
            "    m.tmux_run(['set-option', '-s', '@x', v])\n"
            "    m.tmux_run(['show-options', '-sqv', '@x'])\n")
        self.assertEqual(found, [])
        found = self.run_on(
            "def f(m, v):\n"
            "    m.tmux_run(['set-option', '-g', '@x', v])\n"
            "    m.tmux_run(['show-options', '-gqv', '@x'])\n")
        self.assertEqual([k for k, _ in found], ["untargeted", "untargeted"])

    def test_a_server_flag_outside_the_flag_position_is_flagged(self):
        """`-s` after `--` or after an operand is a name or a value, not the
        server flag: each of these acts on a session option."""
        for argv in ("['set-option', '--', '@x', '-s']",
                     "['set-option', '@x', '-s']",
                     "['set-option', '-g', '@x', '-s']",
                     "['show-options', '-q', '@x', '-sqv']",
                     "['show-options', '--', '-sqv']"):
            with self.subTest(argv=argv):
                found = self.run_on(f"def f(m):\n    m.tmux_run({argv})\n")
                self.assertEqual([k for k, _ in found], ["untargeted"])

    def test_a_target_flag_tmux_would_not_credit_is_flagged(self):
        """Each argv carries a `-t` word, yet tmux 3.8 resolves none of them to
        an explicit target (t2442). The old `"-t" in consts` passed all but the
        combined empty-value case."""
        for argv in (
            "['send-keys', '--', '-t', p]",                  # a key after --
            "['set-option', '--', '@x', '-t']",              # an option value
            "['display-message', '-p', '#S', '-t', p]",      # after an operand
            "['kill-pane', '-t']",                           # no value
            "['display-message', '-p', '-t', '', '#{session_name}']",  # empty
            "['display-message', '-pt', '', '#S']",          # combined, empty
            "['join-pane', '-s', '-t', p]",                  # -s's value
            "['display-message', '-p', '-F', '-t', '--']",   # -F's value
            "['display', '-p', '-F', '-t', '--']",           # alias: no grammar
            "['frobnicate', '-t', p]",                       # unknown verb
            "['display-message', '-p', '-t', p, '-t', '', '#S']",  # last wins
            "['display-message', '-t', p, '-pt', '', '#S']",       # last wins
            "['kill-pane', '-t', p, '-t']",                  # last has no value
            "['send-keys', '-t', p, *keys]",                 # could add -t ''
            "['kill-pane', *extra, '-t', p]",                # positions shift
            "['join-pane', '-s', *src, '-t', p]",            # starred value
            "['kill-pane', '-t', *tgt]",                     # starred target
            "['list-panes', '--', '-a']",                    # TARGET_FREE flag
        ):
            with self.subTest(argv=argv):
                found = self.run_on(f"def f(m, p, keys, extra, src, tgt):\n"
                                    f"    m.tmux_run({argv})\n")
                self.assertEqual([k for k, _ in found], ["untargeted"])

    def test_target_flags_tmux_credits_pass(self):
        for argv in (
            "['display-message', '-pt%553', '#{pane_id}']",  # combined, attached
            "['display-message', '-pt', p, '#S']",           # combined, next
            "['join-pane', '-d', '-v', '-l', size, '-s', a, '-t', b]",
            "['set-option', '-pu', '-t', p, '@x']",
            "['list-panes', '-s', '-t', s, '-F', f]",
            "['send-keys', '-t', p, '--', 'Enter']",
            "['display-message', '-p', '-t', '', '-t', p, '#S']",  # last wins
            "['send-keys', '-t', p, '--', *keys]",           # operands only
            "['list-panes', '-F', 'x', '-a']",               # -a after a value
            "['list-panes', '-as', '-F', 'x']",              # combined -a
            "['capture-pane', '-p', '-J', '-t', p, '-S', f'-{n}']",
        ):
            with self.subTest(argv=argv):
                found = self.run_on(f"def f(m, p, keys, size, a, b, s, f, n):\n"
                                    f"    m.tmux_run({argv})\n")
                self.assertEqual(found, [])

    def test_a_computed_command_is_named_as_such(self):
        # The command is the first element; a later '-t' is not a verb.
        found = self.run_on("def f(m, verb, p):\n    m.tmux_run([verb, '-t', p])\n")
        self.assertEqual([k for k, _ in found], ["untargeted"])
        self.assertIn("command is not a literal string", found[0][1])

    def test_every_exempt_verb_has_a_grammar(self):
        # An exemption for a verb with no grammar could never be granted.
        missing = (set(TARGET_FREE) | set(SERVER_OPTION_FORMS)) - set(VALUE_FLAGS)
        self.assertEqual(missing, set())

    def test_list_panes_without_dash_a_is_flagged(self):
        found = self.run_on("def f(m):\n    m.tmux_run(['list-panes', '-F', 'x'])\n")
        self.assertEqual([k for k, _ in found], ["untargeted"])

    def test_bare_request_is_scanned_only_in_the_client_file(self):
        src = "def f(c):\n    return c.request(['display-message', '-p', '#S'])\n"
        self.assertEqual(self.run_on(src), [])
        self.assertEqual([k for k, _ in self.run_on(src, CLIENT_REQUEST_FILE)],
                         ["untargeted"])


if __name__ == "__main__":
    unittest.main()
